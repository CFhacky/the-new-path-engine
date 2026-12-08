"""A small NWScript reader: tokenizer and recursive-descent parser.

It parses the subset of NWScript that the PRC8 spell scripts and their
includes use (declarations, functions, structs, the C statement forms and the
C expression grammar) into plain tuples. It does not type-check and does not
compile; scripts/importers/prc8_spells_lib/interp.py walks the tuples.

AST nodes
  expressions: ("num", v) ("str", s) ("id", name) ("call", name, [args])
               ("bin", op, a, b) ("un", op, a) ("assign", op, target, value)
               ("tern", c, a, b) ("member", obj, name) ("post", op, t)
               ("pre", op, t) ("vec", [x, y, z])
  statements:  ("block", [..]) ("decl", type, [(name, init)]) ("expr", e)
               ("if", c, then, else) ("while", c, body) ("do", body, c)
               ("for", init, cond, step, body) ("switch", e, [stmts])
               ("case", e) ("default",) ("break",) ("continue",)
               ("return", e)
"""

import re

TYPES = {
    "int", "float", "string", "object", "effect", "location", "void", "vector",
    "itemproperty", "talent", "event", "action", "json", "sqlquery", "cassowary",
}

TOKEN = re.compile(
    r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<pre>\#[^\n]*)
  | (?P<num>0[xX][0-9a-fA-F]+|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?[fF]?)
  | (?P<str>"(?:[^"\\\n]|\\.)*")
  | (?P<id>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<op>>>>=|>>=|<<=|>>>|&&|\|\||==|!=|<=|>=|<<|>>|\+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=|[-+*/%&|^!~<>=?:;,.(){}\[\]])
    """,
    re.S | re.X,
)
INCLUDE = re.compile(r'^\s*#include\s+"([^"]+)"', re.M)


class ParseError(ValueError):
    pass


def tokens(text):
    out = []
    pos = 0
    n = len(text)
    while pos < n:
        m = TOKEN.match(text, pos)
        if not m:
            # Stray bytes (a byte-order mark, a backtick) carry no syntax.
            pos += 1
            continue
        pos = m.end()
        kind = m.lastgroup
        if kind in ("ws", "pre"):
            continue
        val = m.group(kind)
        if kind == "num":
            if val.lower().startswith("0x"):
                val = int(val, 16)
                out.append((kind, val))
                continue
            raw = val.rstrip("fF")
            if any(c in raw for c in ".eE"):
                val = float(raw)
            else:
                val = int(raw)
        elif kind == "str":
            val = val[1:-1]
        out.append((kind, val))
    out.append(("eof", None))
    return out


def includes(text):
    return INCLUDE.findall(text)


BINARY = [
    ("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="),
    ("<", ">", "<=", ">="), ("<<", ">>", ">>>"), ("+", "-"), ("*", "/", "%"),
]
ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>="}


class Parser:
    def __init__(self, text):
        self.t = tokens(text)
        self.i = 0
        self.structs = set()

    # -- helpers -----------------------------------------------------------
    def peek(self, k=0):
        return self.t[self.i + k]

    def next(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def at(self, val, k=0):
        tok = self.t[self.i + k]
        return tok[0] in ("op", "id") and tok[1] == val

    def expect(self, val):
        tok = self.next()
        if tok[1] != val or tok[0] not in ("op", "id"):
            raise ParseError(f"expected {val!r}, got {tok[1]!r} at token {self.i}")
        return tok

    def ident(self):
        tok = self.next()
        if tok[0] != "id":
            raise ParseError(f"expected identifier, got {tok[1]!r}")
        return tok[1]

    def is_type(self, k=0):
        tok = self.peek(k)
        if tok[0] != "id":
            return False
        if tok[1] in TYPES:
            return True
        if tok[1] == "struct":
            return True
        if tok[1] == "const":
            return True
        return False

    def parse_type(self):
        if self.at("const"):
            self.next()
        if self.at("struct"):
            self.next()
            return "struct " + self.ident()
        return self.ident()

    # -- top level ---------------------------------------------------------
    def unit(self):
        """Returns (functions, globals): functions name -> (params, body);
        globals name -> init expression."""
        funcs, glob = {}, {}
        while self.peek()[0] != "eof":
            if self.at(";"):
                self.next()
                continue
            if self.at("struct") and self.peek(2)[1] == "{":
                self.next()
                name = self.ident()
                self.structs.add(name)
                self.skip_braces()
                self.expect(";")
                continue
            typ = self.parse_type()
            name = self.ident()
            if self.at("("):
                params = self.params()
                if self.at(";"):
                    self.next()
                    continue
                body = self.block()
                funcs[name] = (params, body)
                continue
            while True:
                init = None
                if self.at("="):
                    self.next()
                    init = self.expr()
                glob[name] = init
                if self.at(","):
                    self.next()
                    name = self.ident()
                    continue
                break
            self.expect(";")
        return funcs, glob

    def skip_braces(self):
        self.expect("{")
        depth = 1
        while depth:
            tok = self.next()
            if tok[0] == "eof":
                raise ParseError("unbalanced braces")
            if tok[0] == "op" and tok[1] == "{":
                depth += 1
            elif tok[0] == "op" and tok[1] == "}":
                depth -= 1

    def params(self):
        self.expect("(")
        out = []
        while not self.at(")"):
            typ = self.parse_type()
            name = self.ident()
            default = None
            if self.at("="):
                self.next()
                default = self.expr()
            out.append((name, default))
            if self.at(","):
                self.next()
        self.expect(")")
        return out

    # -- statements --------------------------------------------------------
    def block(self):
        self.expect("{")
        body = []
        while not self.at("}"):
            if self.peek()[0] == "eof":
                raise ParseError("unterminated block")
            body.append(self.statement())
        self.expect("}")
        return ("block", body)

    def statement(self):
        tok = self.peek()
        if tok[0] == "op" and tok[1] == "{":
            return self.block()
        if tok[0] == "op" and tok[1] == ";":
            self.next()
            return ("block", [])
        if tok[0] == "id":
            word = tok[1]
            if word == "if":
                self.next()
                self.expect("(")
                c = self.expr()
                self.expect(")")
                then = self.statement()
                other = None
                if self.at("else"):
                    self.next()
                    other = self.statement()
                return ("if", c, then, other)
            if word == "while":
                self.next()
                self.expect("(")
                c = self.expr()
                self.expect(")")
                return ("while", c, self.statement())
            if word == "do":
                self.next()
                body = self.statement()
                self.expect("while")
                self.expect("(")
                c = self.expr()
                self.expect(")")
                self.expect(";")
                return ("do", body, c)
            if word == "for":
                self.next()
                self.expect("(")
                init = None if self.at(";") else self.expr_list()
                self.expect(";")
                cond = None if self.at(";") else self.expr()
                self.expect(";")
                step = None if self.at(")") else self.expr_list()
                self.expect(")")
                return ("for", init, cond, step, self.statement())
            if word == "switch":
                self.next()
                self.expect("(")
                e = self.expr()
                self.expect(")")
                body = self.block()[1]
                return ("switch", e, body)
            if word == "case":
                self.next()
                e = self.expr()
                self.expect(":")
                return ("case", e)
            if word == "default":
                self.next()
                self.expect(":")
                return ("default",)
            if word == "break":
                self.next()
                self.expect(";")
                return ("break",)
            if word == "continue":
                self.next()
                self.expect(";")
                return ("continue",)
            if word == "return":
                self.next()
                e = None if self.at(";") else self.expr()
                self.expect(";")
                return ("return", e)
            if self.is_type() and (self.peek(1)[0] == "id" or word == "struct"):
                typ = self.parse_type()
                decls = []
                while True:
                    name = self.ident()
                    init = None
                    if self.at("="):
                        self.next()
                        init = self.expr()
                    decls.append((name, init))
                    if self.at(","):
                        self.next()
                        continue
                    break
                self.expect(";")
                return ("decl", typ, decls)
        e = self.expr_list()
        self.expect(";")
        return ("expr", e)

    def expr_list(self):
        e = self.expr()
        if self.at(","):
            items = [e]
            while self.at(","):
                self.next()
                items.append(self.expr())
            return ("seq", items)
        return e

    # -- expressions -------------------------------------------------------
    def expr(self):
        left = self.ternary()
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ASSIGN:
            self.next()
            return ("assign", tok[1], left, self.expr())
        return left

    def ternary(self):
        c = self.binary(0)
        if self.at("?"):
            self.next()
            a = self.expr()
            self.expect(":")
            b = self.expr()
            return ("tern", c, a, b)
        return c

    def binary(self, level):
        if level == len(BINARY):
            return self.unary()
        left = self.binary(level + 1)
        while True:
            tok = self.peek()
            if tok[0] == "op" and tok[1] in BINARY[level]:
                self.next()
                left = ("bin", tok[1], left, self.binary(level + 1))
            else:
                return left

    def unary(self):
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ("!", "~", "-", "+"):
            self.next()
            return ("un", tok[1], self.unary())
        if tok[0] == "op" and tok[1] in ("++", "--"):
            self.next()
            return ("pre", tok[1], self.unary())
        return self.postfix()

    def postfix(self):
        e = self.primary()
        while True:
            if self.at("."):
                self.next()
                e = ("member", e, self.ident())
            elif self.at("++") or self.at("--"):
                e = ("post", self.next()[1], e)
            else:
                return e

    def primary(self):
        tok = self.next()
        kind, val = tok
        if kind == "num":
            return ("num", val)
        if kind == "str":
            return ("str", val)
        if kind == "id":
            if self.at("("):
                self.next()
                args = []
                while not self.at(")"):
                    args.append(self.expr())
                    if self.at(","):
                        self.next()
                self.expect(")")
                return ("call", val, args)
            return ("id", val)
        if kind == "op" and val == "(":
            e = self.expr_list()
            self.expect(")")
            return e
        if kind == "op" and val == "[":
            items = []
            while not self.at("]"):
                items.append(self.expr())
                if self.at(","):
                    self.next()
            self.expect("]")
            return ("vec", items)
        raise ParseError(f"unexpected {val!r}")


def parse(text):
    return Parser(text).unit()
