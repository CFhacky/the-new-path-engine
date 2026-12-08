"""A parser for the subset of NWScript the PRC8 Tome of Battle scripts use.

It turns source text into plain tuples. It never runs anything: the
interpreter in ``interpret.py`` walks the tree symbolically.

Expressions:  ("num", v) ("str", s) ("name", n) ("call", name, [args])
              ("member", expr, field) ("unary", op, expr) ("post", op, expr)
              ("bin", op, a, b) ("assign", op, target, value) ("cond", c, a, b)
              ("vec", [x, y, z])
Statements:   ("block", [stmts]) ("decl", type, [(name, expr|None)])
              ("expr", expr) ("if", cond, then, else|None) ("while", cond, body)
              ("do", body, cond) ("for", init, cond, step, body)
              ("switch", expr, [(label|None, [stmts])]) ("return", expr|None)
              ("break",) ("continue",) ("empty",)
"""

import re

TYPES = {"int", "float", "string", "object", "effect", "location", "itemproperty",
         "vector", "void", "talent", "event", "action", "struct", "sqlquery", "json",
         "cassowary"}

TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<num>0x[0-9a-fA-F]+|\d+\.\d*f?|\.\d+f?|\d+f?)
  | (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<name>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<op>>>>=|<<=|>>=|>>>|\+\+|--|&&|\|\||==|!=|<=|>=|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<|>>|[-+*/%!~<>=&|^?:;,.(){}\[\]])
""", re.S | re.X)


class ParseError(ValueError):
    pass


def tokenize(text):
    out, pos = [], 0
    text = re.sub(r"^\s*#[^\n]*", "", text, flags=re.M)
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise ParseError(f"unexpected character {text[pos]!r}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        value = m.group()
        if kind == "num":
            v = value.rstrip("f")
            value = int(v, 16) if v.startswith("0x") else float(v) if "." in v else int(v)
        elif kind == "str":
            value = bytes(value[1:-1], "latin-1").decode("unicode_escape")
        out.append((kind, value))
    out.append(("eof", None))
    return out


BINARY = [
    ("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", ">", "<=", ">="),
    ("<<", ">>", ">>>"), ("+", "-"), ("*", "/", "%"),
]
PRECEDENCE = {op: i for i, ops in enumerate(BINARY) for op in ops}
ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}


class Parser:
    def __init__(self, text):
        self.t = tokenize(text)
        self.i = 0

    def peek(self, k=0):
        return self.t[self.i + k]

    def next(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def at(self, value, k=0):
        tok = self.peek(k)
        return tok[0] in ("op", "name") and tok[1] == value

    def expect(self, value):
        tok = self.next()
        if tok[1] != value:
            raise ParseError(f"expected {value!r}, got {tok[1]!r}")
        return tok

    # ------------------------------------------------------------ top level
    def program(self):
        functions, constants, structs = {}, {}, set()
        while self.peek()[0] != "eof":
            if self.at("struct") and self.peek(2)[1] == "{":
                self.next()
                structs.add(self.next()[1])
                self.skip_braces()
                self.expect(";")
                continue
            if self.at("const"):
                self.next()
                self.type_name()
                name = self.next()[1]
                self.expect("=")
                constants[name] = self.expression()
                self.expect(";")
                continue
            ret = self.type_name()
            name = self.next()[1]
            if self.at("("):
                params = self.parameters()
                if self.at(";"):
                    self.next()
                    continue
                functions[name] = dict(ret=ret, params=params, body=self.block())
                continue
            # global variable
            declared = [(name, self.optional_init())]
            while self.at(","):
                self.next()
                declared.append((self.next()[1], self.optional_init()))
            self.expect(";")
            for n, e in declared:
                constants[n] = e
        return dict(functions=functions, constants=constants, structs=structs)

    def skip_braces(self):
        self.expect("{")
        depth = 1
        while depth:
            tok = self.next()
            if tok[0] == "eof":
                raise ParseError("unbalanced braces")
            depth += {"{": 1, "}": -1}.get(tok[1], 0) if tok[0] == "op" else 0

    def type_name(self):
        tok = self.next()
        if tok[1] == "struct":
            return "struct " + self.next()[1]
        if tok[0] != "name":
            raise ParseError(f"expected type, got {tok[1]!r}")
        return tok[1]

    def parameters(self):
        self.expect("(")
        params = []
        while not self.at(")"):
            if self.at("const"):
                self.next()
            ptype = self.type_name()
            pname = self.next()[1]
            default = None
            if self.at("="):
                self.next()
                default = self.expression()
            params.append((ptype, pname, default))
            if self.at(","):
                self.next()
        self.expect(")")
        return params

    def optional_init(self):
        if self.at("="):
            self.next()
            return self.expression()
        return None

    # ------------------------------------------------------------ statements
    def block(self):
        self.expect("{")
        stmts = []
        while not self.at("}"):
            stmts.append(self.statement())
        self.expect("}")
        return ("block", stmts)

    def is_declaration(self):
        tok = self.peek()
        if tok[0] != "name":
            return False
        if tok[1] == "const":
            return True
        if tok[1] == "struct":
            return self.peek(2)[0] == "name"
        return tok[1] in TYPES and self.peek(1)[0] == "name"

    def statement(self):
        tok = self.peek()
        if tok == ("op", "{"):
            return self.block()
        if tok == ("op", ";"):
            self.next()
            return ("empty",)
        if tok[0] == "name":
            word = tok[1]
            if word == "if":
                self.next()
                self.expect("(")
                cond = self.expression()
                self.expect(")")
                then = self.statement()
                other = None
                if self.at("else"):
                    self.next()
                    other = self.statement()
                return ("if", cond, then, other)
            if word == "while":
                self.next()
                self.expect("(")
                cond = self.expression()
                self.expect(")")
                return ("while", cond, self.statement())
            if word == "do":
                self.next()
                body = self.statement()
                self.expect("while")
                self.expect("(")
                cond = self.expression()
                self.expect(")")
                self.expect(";")
                return ("do", body, cond)
            if word == "for":
                self.next()
                self.expect("(")
                init = None if self.at(";") else (
                    self.declaration() if self.is_declaration() else ("expr", self.expression()))
                if init is None or init[0] == "expr":
                    self.expect(";")
                cond = None if self.at(";") else self.expression()
                self.expect(";")
                step = None if self.at(")") else self.expression()
                self.expect(")")
                return ("for", init, cond, step, self.statement())
            if word == "switch":
                self.next()
                self.expect("(")
                subject = self.expression()
                self.expect(")")
                self.expect("{")
                cases = []
                while not self.at("}"):
                    if self.at("case"):
                        self.next()
                        label = self.expression()
                        self.expect(":")
                        cases.append((label, []))
                    elif self.at("default"):
                        self.next()
                        self.expect(":")
                        cases.append((None, []))
                    else:
                        if not cases:
                            raise ParseError("statement before case")
                        cases[-1][1].append(self.statement())
                self.expect("}")
                return ("switch", subject, cases)
            if word == "return":
                self.next()
                value = None if self.at(";") else self.expression()
                self.expect(";")
                return ("return", value)
            if word in ("break", "continue"):
                self.next()
                self.expect(";")
                return (word,)
            if self.is_declaration():
                return self.declaration()
        expr = self.expression()
        self.expect(";")
        return ("expr", expr)

    def declaration(self):
        if self.at("const"):
            self.next()
        vtype = self.type_name()
        declared = [(self.next()[1], self.optional_init())]
        while self.at(","):
            self.next()
            declared.append((self.next()[1], self.optional_init()))
        self.expect(";")
        return ("decl", vtype, declared)

    # ------------------------------------------------------------ expressions
    def expression(self):
        left = self.conditional()
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ASSIGN:
            self.next()
            return ("assign", tok[1], left, self.expression())
        return left

    def conditional(self):
        cond = self.binary(0)
        if self.at("?"):
            self.next()
            a = self.expression()
            self.expect(":")
            b = self.conditional()
            return ("cond", cond, a, b)
        return cond

    def binary(self, level):
        if level == len(BINARY):
            return self.unary()
        left = self.binary(level + 1)
        while True:
            tok = self.peek()
            if tok[0] == "op" and PRECEDENCE.get(tok[1]) == level:
                self.next()
                left = ("bin", tok[1], left, self.binary(level + 1))
            else:
                return left

    def unary(self):
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ("!", "-", "~", "+", "++", "--"):
            self.next()
            return ("unary", tok[1], self.unary())
        return self.postfix(self.primary())

    def postfix(self, expr):
        while True:
            if self.at("."):
                self.next()
                expr = ("member", expr, self.next()[1])
            elif self.at("++") or self.at("--"):
                expr = ("post", self.next()[1], expr)
            else:
                return expr

    def primary(self):
        tok = self.next()
        if tok[0] == "num":
            return ("num", tok[1])
        if tok[0] == "str":
            return ("str", tok[1])
        if tok == ("op", "("):
            e = self.expression()
            self.expect(")")
            return e
        if tok == ("op", "["):
            parts = []
            while not self.at("]"):
                parts.append(self.expression())
                if self.at(","):
                    self.next()
            self.expect("]")
            return ("vec", parts)
        if tok[0] == "name":
            if self.at("("):
                self.next()
                args = []
                while not self.at(")"):
                    args.append(self.expression())
                    if self.at(","):
                        self.next()
                self.expect(")")
                return ("call", tok[1], args)
            return ("name", tok[1])
        raise ParseError(f"unexpected token {tok[1]!r}")


def parse(text):
    return Parser(text).program()
