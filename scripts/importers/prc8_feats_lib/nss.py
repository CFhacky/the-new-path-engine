"""A small NWScript reader: enough syntax to find what a feat script does.

It splits a script into functions and statements (if/else, blocks, loops,
switches and simple statements), and reads call expressions. It does not run
anything. Unknown syntax is kept as an opaque statement so the converter can
name it as a gap instead of guessing.
"""

from functools import lru_cache
import re

from . import source


def strip_comments(text):
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _match(text, i, open_c, close_c):
    """Index just past the bracket closing the one at text[i]."""
    depth, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced " + open_c)


def _skip_ws(text, i):
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def _simple_end(text, i):
    """Index just past the ';' ending a simple statement at i."""
    n = len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i = text.index('"', i + 1) + 1
            continue
        if c in "([":
            i = _match(text, i, c, ")" if c == "(" else "]")
            continue
        if c == ";":
            return i + 1
        if c == "}":
            return i
        i += 1
    return n


_KEYWORD = re.compile(r"(if|else|while|for|switch|do|return|break|continue)\b")


def statements(text, i=0, end=None):
    """Parse statements in text[i:end] into tuples:
    ("if", cond, then, else), ("block", body), ("loop", head, body),
    ("simple", text)."""
    end = len(text) if end is None else end
    out = []
    while True:
        i = _skip_ws(text, i)
        if i >= end:
            return out
        stmt, i = _statement(text, i, end)
        if stmt is not None:
            out.append(stmt)


def _statement(text, i, end):
    if text[i] == "{":
        j = _match(text, i, "{", "}")
        return ("block", statements(text, i + 1, j - 1)), j
    if text[i] in ";}":
        return None, i + 1
    m = _KEYWORD.match(text, i)
    if m and m[1] == "if":
        p = _skip_ws(text, m.end())
        q = _match(text, p, "(", ")")
        cond = text[p + 1:q - 1]
        then, k = _statement(text, _skip_ws(text, q), end)
        k2 = _skip_ws(text, k)
        other = None
        if text.startswith("else", k2) and not (text[k2 + 4:k2 + 5].isalnum() or text[k2 + 4:k2 + 5] == "_"):
            other, k = _statement(text, _skip_ws(text, k2 + 4), end)
        return ("if", " ".join(cond.split()), _as_list(then), _as_list(other)), k
    if m and m[1] in ("while", "for", "switch"):
        p = _skip_ws(text, m.end())
        q = _match(text, p, "(", ")")
        body, k = _statement(text, _skip_ws(text, q), end)
        return ("loop", m[1] + " " + " ".join(text[p + 1:q - 1].split()), _as_list(body)), k
    if m and m[1] == "do":
        body, k = _statement(text, _skip_ws(text, m.end()), end)
        k = _simple_end(text, _skip_ws(text, k))
        return ("loop", "do", _as_list(body)), k
    j = _simple_end(text, i)
    if j == i:
        return None, i + 1
    return ("simple", " ".join(text[i:j].rstrip(";").split())), j


def _as_list(stmt):
    if stmt is None:
        return []
    if stmt[0] == "block":
        return stmt[1]
    return [stmt]


_FUNC = re.compile(r"(?:^|\n)\s*(?:void|int|float|string|object|effect|itemproperty|location|"
                   r"vector|struct\s+\w+|talent|event)\s+(\w+)\s*\(([^)]*)\)\s*\{")


@lru_cache(maxsize=None)
def functions(rel):
    """{name: [statements]} for every function defined in a vendored script."""
    text = strip_comments(source.script(rel))
    out = {}
    for m in _FUNC.finditer(text):
        start = m.end() - 1
        try:
            stop = _match(text, start, "{", "}")
        except ValueError:
            continue
        out.setdefault(m[1], statements(text, start + 1, stop - 1))
    return out


# --------------------------------------------------------------------------
# Expressions
# --------------------------------------------------------------------------


def split_args(text):
    args, depth, cur, i = [], 0, [], 0
    while i < len(text):
        c = text[i]
        if c == '"':
            j = text.index('"', i + 1)
            cur.append(text[i:j + 1])
            i = j + 1
            continue
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if c == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    if "".join(cur).strip():
        args.append("".join(cur).strip())
    return args


_CALL = re.compile(r"^\s*(\w+)\s*\(")


def call(expr):
    """(name, [args]) when expr is exactly one call, else None."""
    expr = expr.strip()
    m = _CALL.match(expr)
    if not m:
        return None
    p = m.end() - 1
    try:
        q = _match(expr, p, "(", ")")
    except ValueError:
        return None
    if expr[q:].strip():
        return None
    return m[1], split_args(expr[p + 1:q - 1])


def calls_in(expr):
    return re.findall(r"\b([A-Za-z_]\w*)\s*\(", expr)


def strip_parens(expr):
    expr = expr.strip()
    while expr.startswith("("):
        try:
            if _match(expr, 0, "(", ")") != len(expr):
                break
        except ValueError:
            break
        expr = expr[1:-1].strip()
    return expr
