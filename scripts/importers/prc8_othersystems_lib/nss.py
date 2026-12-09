"""A small NWScript lexer and parser (C-like grammar of .nss files).

Produces plain tuples so the abstract interpreter in trace.py can walk them.
Only the grammar is handled here; no meaning is given to any call.
"""

import re
from functools import lru_cache

from . import source


class ParseError(ValueError):
    pass


TOKEN = re.compile(
    r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<pre>\#[^\n]*)
  | (?P<str>"(?:[^"\\\n]|\\.)*")
  | (?P<num>0[xX][0-9a-fA-F]+|\d+\.\d*f?|\.\d+f?|\d+f|\d+)
  | (?P<id>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<op>>>>=|<<=|>>=|>>>|\+\+|--|&&|\|\||==|!=|<=|>=|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<|>>|[-+*/%<>=!~&|^?:;,.(){}\[\]])
    """,
    re.S | re.X,
)

TYPES = {"int", "float", "string", "object", "effect", "location", "vector", "itemproperty",
         "void", "talent", "event", "action", "struct", "json", "sqlquery", "cassowary"}


def lex(text):
    out = []
    pos = 0
    n = len(text)
    while pos < n:
        m = TOKEN.match(text, pos)
        if not m:
            # Stray byte (for example an unterminated quote in a comment).
            pos += 1
            continue
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        value = m.group(kind)
        if kind == "pre":
            inc = re.match(r'#include\s+"([^"]+)"', value)
            if inc:
                out.append(("include", inc[1]))
            elif value.startswith("#define"):
                parts = value.split(None, 2)
                if len(parts) == 3:
                    out.append(("define", (parts[1], parts[2].strip())))
            continue
        if kind == "num":
            raw = value.rstrip("f")
            if raw.lower().startswith("0x"):
                value = int(raw, 16)
            elif "." in raw:
                value = float(raw)
            else:
                value = int(raw)
        elif kind == "str":
            value = value[1:-1]
        out.append((kind, value))
    out.append(("eof", None))
    return out


class Parser:
    def __init__(self, tokens):
        self.t = tokens
        self.i = 0

    # -- token helpers
    def peek(self, k=0):
        return self.t[min(self.i + k, len(self.t) - 1)]

    def next(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def at(self, value, k=0):
        kind, v = self.peek(k)
        return kind in ("op", "id") and v == value

    def expect(self, value):
        kind, v = self.next()
        if v != value:
            raise ParseError(f"expected {value!r} got {v!r} at token {self.i}")

    # -- top level
    def unit(self):
        functions, consts, includes, structs = {}, {}, [], {}
        while self.peek()[0] != "eof":
            kind, value = self.peek()
            if kind == "include":
                includes.append(value)
                self.next()
                continue
            if kind == "define":
                self.next()
                consts.setdefault(value[0], ("raw", value[1]))
                continue
            if self.at(";"):
                self.next()
                continue
            if self.at("struct") and self.peek(1)[0] == "id" and self.at("{", 2):
                self.next()
                name = self.next()[1]
                self.skip_braces()
                structs[name] = True
                self.expect(";")
                continue
            start = self.i
            try:
                self.top_decl(functions, consts)
            except ParseError:
                # Skip to the next top-level ';' or balanced '}'.
                self.i = start
                self.recover()
        return dict(functions=functions, consts=consts, includes=includes)

    def recover(self):
        depth = 0
        while self.peek()[0] != "eof":
            kind, v = self.next()
            if v == "{":
                depth += 1
            elif v == "}":
                depth -= 1
                if depth <= 0:
                    return
            elif v == ";" and depth == 0:
                return

    def skip_braces(self):
        self.expect("{")
        depth = 1
        while depth:
            kind, v = self.next()
            if kind == "eof":
                raise ParseError("unbalanced braces")
            if v == "{":
                depth += 1
            elif v == "}":
                depth -= 1

    def type_name(self):
        const = False
        if self.at("const"):
            self.next()
            const = True
        kind, v = self.next()
        if v == "struct":
            v = "struct " + self.next()[1]
        elif kind != "id":
            raise ParseError("type expected")
        return v, const

    def top_decl(self, functions, consts):
        typ, const = self.type_name()
        kind, name = self.next()
        if kind != "id":
            raise ParseError("name expected")
        if self.at("("):
            params = self.params()
            if self.at(";"):
                self.next()
                return
            body = self.block()
            functions[name] = dict(params=params, body=body, type=typ)
            return
        # global variable(s) / constant(s)
        while True:
            init = None
            if self.at("="):
                self.next()
                init = self.expr()
            if const or init is not None:
                consts.setdefault(name, init)
            if self.at(","):
                self.next()
                name = self.next()[1]
                continue
            self.expect(";")
            return

    def params(self):
        self.expect("(")
        out = []
        while not self.at(")"):
            typ, _ = self.type_name()
            name = self.next()[1]
            default = None
            if self.at("="):
                self.next()
                default = self.expr()
            out.append((name, default))
            if self.at(","):
                self.next()
        self.expect(")")
        return out

    # -- statements
    def block(self):
        self.expect("{")
        out = []
        while not self.at("}"):
            if self.peek()[0] == "eof":
                raise ParseError("unterminated block")
            out.append(self.statement())
        self.expect("}")
        return ("block", out)

    def is_decl(self):
        kind, v = self.peek()
        if kind != "id":
            return False
        if v == "const":
            return True
        if v == "struct":
            return self.peek(1)[0] == "id" and self.peek(2)[0] == "id"
        return v in TYPES and self.peek(1)[0] == "id"

    def declaration(self):
        typ, _ = self.type_name()
        items = []
        while True:
            name = self.next()[1]
            init = None
            if self.at("="):
                self.next()
                init = self.expr()
            items.append((name, init, typ))
            if self.at(","):
                self.next()
                continue
            break
        return ("decl", items)

    def statement(self):
        kind, v = self.peek()
        if v == "{" and kind == "op":
            return self.block()
        if v == ";" and kind == "op":
            self.next()
            return ("block", [])
        if kind == "id":
            if v == "if":
                self.next()
                self.expect("(")
                cond = self.expr()
                self.expect(")")
                then = self.statement()
                other = None
                if self.at("else"):
                    self.next()
                    other = self.statement()
                return ("if", cond, then, other)
            if v == "while":
                self.next()
                self.expect("(")
                cond = self.expr()
                self.expect(")")
                return ("while", cond, self.statement())
            if v == "do":
                self.next()
                body = self.statement()
                self.expect("while")
                self.expect("(")
                cond = self.expr()
                self.expect(")")
                self.expect(";")
                return ("do", body, cond)
            if v == "for":
                self.next()
                self.expect("(")
                init = None if self.at(";") else (
                    self.declaration() if self.is_decl() else ("expr", self.expr()))
                self.expect(";")
                cond = None if self.at(";") else self.expr()
                self.expect(";")
                step = None if self.at(")") else self.expr()
                self.expect(")")
                return ("for", init, cond, step, self.statement())
            if v == "switch":
                self.next()
                self.expect("(")
                subject = self.expr()
                self.expect(")")
                self.expect("{")
                cases = []
                while not self.at("}"):
                    if self.at("case"):
                        self.next()
                        label = self.expr()
                        self.expect(":")
                        cases.append([label, []])
                    elif self.at("default"):
                        self.next()
                        self.expect(":")
                        cases.append(["default", []])
                    else:
                        if not cases:
                            raise ParseError("statement before case")
                        cases[-1][1].append(self.statement())
                self.expect("}")
                return ("switch", subject, cases)
            if v == "return":
                self.next()
                value = None if self.at(";") else self.expr()
                self.expect(";")
                return ("return", value)
            if v in ("break", "continue"):
                self.next()
                self.expect(";")
                return (v,)
            if self.is_decl():
                d = self.declaration()
                self.expect(";")
                return d
        e = self.expr()
        self.expect(";")
        return ("expr", e)

    # -- expressions (precedence climbing)
    BINARY = [
        ("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="),
        ("<", ">", "<=", ">="), ("<<", ">>", ">>>"), ("+", "-"), ("*", "/", "%"),
    ]
    ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}

    def expr(self):
        left = self.ternary()
        kind, v = self.peek()
        if kind == "op" and v in self.ASSIGN:
            self.next()
            right = self.expr()
            return ("assign", v, left, right)
        return left

    def ternary(self):
        cond = self.binary(0)
        if self.at("?"):
            self.next()
            a = self.expr()
            self.expect(":")
            b = self.expr()
            return ("cond", cond, a, b)
        return cond

    def binary(self, level):
        if level == len(self.BINARY):
            return self.unary()
        left = self.binary(level + 1)
        while True:
            kind, v = self.peek()
            if kind == "op" and v in self.BINARY[level]:
                self.next()
                right = self.binary(level + 1)
                left = ("bin", v, left, right)
            else:
                return left

    def unary(self):
        kind, v = self.peek()
        if kind == "op" and v in ("!", "-", "~", "+"):
            self.next()
            return ("un", v, self.unary())
        if kind == "op" and v in ("++", "--"):
            self.next()
            target = self.unary()
            return ("assign", "+=" if v == "++" else "-=", target, ("num", 1))
        return self.postfix(self.primary())

    def postfix(self, node):
        while True:
            if self.at("."):
                self.next()
                node = ("member", node, self.next()[1])
            elif self.at("++") or self.at("--"):
                v = self.next()[1]
                node = ("post", "+=" if v == "++" else "-=", node)
            else:
                return node

    def primary(self):
        kind, v = self.next()
        if kind == "num":
            return ("num", v)
        if kind == "str":
            return ("str", v)
        if kind == "op" and v == "(":
            e = self.expr()
            self.expect(")")
            return e
        if kind == "op" and v == "[":
            # vector literal [x, y, z]
            items = []
            while not self.at("]"):
                items.append(self.expr())
                if self.at(","):
                    self.next()
            self.expect("]")
            return ("vector", items)
        if kind == "id":
            if self.at("("):
                self.next()
                args = []
                while not self.at(")"):
                    args.append(self.expr())
                    if self.at(","):
                        self.next()
                self.expect(")")
                return ("call", v, args)
            return ("name", v)
        raise ParseError(f"unexpected {v!r}")


@lru_cache(maxsize=None)
def parse_file(rel):
    return Parser(lex(source.read_text(rel))).unit()


@lru_cache(maxsize=None)
def include_path(name):
    rel = source.script(name)
    return rel


@lru_cache(maxsize=None)
def program(rel):
    """Functions and constants visible from a script: its own and those of
    every file it includes, transitively. Own definitions win."""
    functions, consts = {}, {}
    seen = set()
    order = []

    def visit(path):
        if path in seen:
            return
        seen.add(path)
        unit = parse_file(path)
        order.append((path, unit))
        for inc in unit["includes"]:
            p = include_path(inc)
            if p:
                visit(p)

    visit(rel)
    for path, unit in order:
        for name, fn in unit["functions"].items():
            functions.setdefault(name, dict(fn, file=path))
        for name, value in unit["consts"].items():
            consts.setdefault(name, value)
    return functions, consts
