"""A reader for the subset of NWScript (Neverwinter Nights script) that PRC8's
power scripts use: a lexer, a recursive-descent parser to a tuple AST, and the
include-wide constant table. It never executes anything; see interp.py."""

import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TRUNK = ROOT / "vendor" / "prc8" / "nwn" / "nwnprc" / "trunk"


class ParseError(ValueError):
    pass


COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
TOKEN = re.compile(
    r"""\s*(?:
        (?P<num>0[xX][0-9a-fA-F]+|\d+\.\d*[fF]?|\.\d+[fF]?|\d+[fF]|\d+)
      | (?P<str>"(?:[^"\\\n]|\\.)*")
      | (?P<id>[A-Za-z_][A-Za-z_0-9]*)
      | (?P<op><<=|>>=|>>>|==|!=|<=|>=|&&|\|\||\+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<|>>|[-+*/%<>=!~&|^?:;,.(){}\[\]])
    )""",
    re.X,
)
TYPES = {"int", "float", "string", "object", "effect", "location", "itemproperty", "event",
         "talent", "vector", "void", "action", "json", "sqlquery", "cassowary"}


def strip(text):
    text = COMMENT.sub(lambda m: " " if m[0].startswith("//") else "\n" * m[0].count("\n") + " ",
                       text)
    return re.sub(r"^\s*#[^\n]*", "", text, flags=re.M)


def lex(text):
    out, pos = [], 0
    text = strip(text)
    while True:
        m = TOKEN.match(text, pos)
        if not m:
            if text[pos:].strip():
                raise ParseError("lex at " + repr(text[pos:pos + 30]))
            break
        pos = m.end()
        kind = m.lastgroup
        value = m[kind]
        if kind == "num":
            if value.lower().startswith("0x"):
                value = int(value, 16)
            elif "." in value or value[-1] in "fF":
                value = float(value.rstrip("fF"))
            else:
                value = int(value)
        elif kind == "str":
            value = bytes(value[1:-1], "latin-1").decode("unicode_escape")
        out.append((kind, value))
    out.append(("eof", None))
    return out


BINARY = [
    ("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", ">", "<=", ">="),
    ("<<", ">>", ">>>"), ("+", "-"), ("*", "/", "%"),
]
ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}


class Parser:
    def __init__(self, tokens):
        self.t = tokens
        self.i = 0

    def peek(self, k=0):
        return self.t[self.i + k]

    def next(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def at(self, value, k=0):
        tok = self.t[self.i + k]
        return tok[0] in ("op", "id") and tok[1] == value

    def expect(self, value):
        tok = self.next()
        if tok[1] != value:
            raise ParseError(f"expected {value!r}, got {tok[1]!r}")
        return tok

    def ident(self):
        tok = self.next()
        if tok[0] != "id":
            raise ParseError("expected identifier, got " + repr(tok[1]))
        return tok[1]

    # -- top level ---------------------------------------------------------
    def program(self):
        functions, consts, globals_ = {}, {}, []
        while self.peek()[0] != "eof":
            if self.at(";"):
                self.next()
                continue
            if self.at("struct") and self.peek(2)[1] == "{":
                self.next(), self.next()
                depth = 0
                while True:
                    tok = self.next()
                    if tok[1] == "{":
                        depth += 1
                    elif tok[1] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                self.expect(";")
                continue
            const = False
            if self.at("const"):
                self.next()
                const = True
            rtype = self.type_name()
            name = self.ident()
            if self.at("("):
                params = self.params()
                if self.at(";"):
                    self.next()
                    continue
                body = self.block()
                functions[name] = (rtype, params, body)
                continue
            decls = [(name, self.expr() if self.at("=") and self.next() else None)]
            while self.at(","):
                self.next()
                n = self.ident()
                decls.append((n, self.expr() if self.at("=") and self.next() else None))
            self.expect(";")
            for n, e in decls:
                if const:
                    consts[n] = e
                else:
                    globals_.append((n, rtype, e))
        return dict(functions=functions, consts=consts, globals=globals_)

    def type_name(self):
        if self.at("struct"):
            self.next()
            return ("struct", self.ident())
        name = self.ident()
        if name not in TYPES:
            raise ParseError("unknown type " + name)
        return name

    def is_decl(self):
        tok = self.peek()
        if tok[0] != "id":
            return False
        if tok[1] == "struct":
            return True
        if tok[1] == "const":
            return True
        return tok[1] in TYPES and self.peek(1)[0] == "id"

    def params(self):
        self.expect("(")
        out = []
        while not self.at(")"):
            if self.at("const"):
                self.next()
            ptype = self.type_name()
            name = self.ident()
            default = None
            if self.at("="):
                self.next()
                default = self.expr()
            out.append((name, ptype, default))
            if self.at(","):
                self.next()
        self.expect(")")
        return out

    # -- statements --------------------------------------------------------
    def block(self):
        self.expect("{")
        body = []
        while not self.at("}"):
            body.append(self.statement())
        self.expect("}")
        return ("block", body)

    def statement(self):
        if self.at("{"):
            return self.block()
        if self.at(";"):
            self.next()
            return ("block", [])
        if self.at("if"):
            self.next(), self.expect("(")
            cond = self.expr()
            self.expect(")")
            then = self.statement()
            other = None
            if self.at("else"):
                self.next()
                other = self.statement()
            return ("if", cond, then, other)
        if self.at("while"):
            self.next(), self.expect("(")
            cond = self.expr()
            self.expect(")")
            return ("while", cond, self.statement())
        if self.at("do"):
            self.next()
            body = self.statement()
            self.expect("while"), self.expect("(")
            cond = self.expr()
            self.expect(")"), self.expect(";")
            return ("do", body, cond)
        if self.at("for"):
            self.next(), self.expect("(")
            init = None
            if not self.at(";"):
                init = self.declaration(False) if self.is_decl() else ("expr", self.expr())
            self.expect(";")
            cond = None if self.at(";") else self.expr()
            self.expect(";")
            step = None if self.at(")") else self.expr_list()
            self.expect(")")
            return ("for", init, cond, step, self.statement())
        if self.at("switch"):
            self.next(), self.expect("(")
            value = self.expr()
            self.expect(")"), self.expect("{")
            cases = []
            while not self.at("}"):
                if self.at("case"):
                    self.next()
                    label = self.expr()
                    self.expect(":")
                    cases.append([label, []])
                elif self.at("default"):
                    self.next(), self.expect(":")
                    cases.append(["default", []])
                else:
                    if not cases:
                        raise ParseError("statement before case")
                    cases[-1][1].append(self.statement())
            self.expect("}")
            return ("switch", value, cases)
        if self.at("return"):
            self.next()
            value = None if self.at(";") else self.expr()
            self.expect(";")
            return ("return", value)
        if self.at("break"):
            self.next(), self.expect(";")
            return ("break",)
        if self.at("continue"):
            self.next(), self.expect(";")
            return ("continue",)
        if self.is_decl():
            decl = self.declaration(True)
            return decl
        e = self.expr_list()
        self.expect(";")
        return ("expr", e)

    def declaration(self, terminated):
        if self.at("const"):
            self.next()
        dtype = self.type_name()
        items = []
        while True:
            name = self.ident()
            init = None
            if self.at("="):
                self.next()
                init = self.expr()
            items.append((name, init))
            if not self.at(","):
                break
            self.next()
        if terminated:
            self.expect(";")
        return ("decl", dtype, items)

    # -- expressions -------------------------------------------------------
    def expr_list(self):
        e = self.expr()
        while self.at(","):
            self.next()
            e = ("comma", e, self.expr())
        return e

    def expr(self):
        left = self.ternary()
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ASSIGN:
            self.next()
            return ("assign", tok[1], left, self.expr())
        return left

    def ternary(self):
        cond = self.binary(0)
        if self.at("?"):
            self.next()
            a = self.expr()
            self.expect(":")
            b = self.ternary()
            return ("cond", cond, a, b)
        return cond

    def binary(self, level):
        if level == len(BINARY):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek()[0] == "op" and self.peek()[1] in BINARY[level]:
            op = self.next()[1]
            left = ("bin", op, left, self.binary(level + 1))
        return left

    def unary(self):
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ("!", "-", "~", "+"):
            self.next()
            return ("un", tok[1], self.unary())
        if tok[0] == "op" and tok[1] in ("++", "--"):
            self.next()
            return ("pre", tok[1], self.unary())
        return self.postfix()

    def postfix(self):
        e = self.primary()
        while True:
            if self.at("("):
                self.next()
                args = []
                while not self.at(")"):
                    args.append(self.expr())
                    if self.at(","):
                        self.next()
                self.expect(")")
                if e[0] != "name":
                    raise ParseError("call of non-name")
                e = ("call", e[1], args)
            elif self.at("."):
                self.next()
                e = ("member", e, self.ident())
            elif self.at("++") or self.at("--"):
                e = ("post", self.next()[1], e)
            elif self.at("["):
                self.next()
                idx = self.expr()
                self.expect("]")
                e = ("index", e, idx)
            else:
                return e

    def primary(self):
        tok = self.next()
        if tok[0] == "num" or tok[0] == "str":
            return ("lit", tok[1])
        if tok[0] == "id":
            return ("name", tok[1])
        if tok[1] == "(":
            e = self.expr_list()
            self.expect(")")
            return e
        if tok[1] == "[":
            items = []
            while not self.at("]"):
                items.append(self.expr())
                if self.at(","):
                    self.next()
            self.expect("]")
            return ("vector", items)
        raise ParseError("unexpected " + repr(tok[1]))


def parse(text):
    return Parser(lex(text)).program()


@lru_cache(maxsize=None)
def parse_file(path):
    return parse(Path(path).read_text(encoding="latin-1"))


CONST = re.compile(r"^\s*const\s+(int|float|string)\s+([A-Za-z_][A-Za-z_0-9]*)\s*=\s*([^;]+);",
                   re.M)


@lru_cache(maxsize=1)
def include_constants():
    """Every `const` declared in the vendored include directory, as unparsed
    expression text. Later files do not override earlier ones."""
    out = {}
    for path in sorted((TRUNK / "include").glob("*.nss")):
        text = strip(path.read_text(encoding="latin-1"))
        for m in CONST.finditer(text):
            out.setdefault(m[2], m[3].strip())
    return out


@lru_cache(maxsize=None)
def include_function(name, file_name):
    """One function definition from a named include file."""
    program = parse_file(TRUNK / "include" / file_name)
    return program["functions"].get(name)
