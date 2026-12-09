"""Shared pieces of the GURPS 4e Codex converter (scripts/importers/codex_gurps4.py).

The committed tables under scripts/importers/data/codex_gurps4/ hold engine
rules only, each with the sha256 of the Codex row's full text as its receipt:

* rules.json     - prose rows (spells, traits, gear, techniques) translated by
                   hand into scripts/abilities.py rules with parameters;
* creatures.json - statblock rows parsed into fight cards (statblock.py);
* gaps.json      - the named reason every other row of the families does not
                   compile.

A rule template is ordinary rule JSON in which a string may hold ``{expr}``
placeholders over the entry's parameters (``"{energy}d6"``, ``"{2*energy}"``).
A string that is exactly one placeholder becomes an integer. Expressions allow
integers, parameter names, + - * // and min/max, nothing else.
"""

import ast
import hashlib
import json
import operator
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "codex_gurps4"
RULES = DATA / "rules.json"
CREATURES = DATA / "creatures.json"
GAPS = DATA / "gaps.json"
FAMILIES = ("gurps_trait", "gurps_spell", "gurps_creature", "gurps_skill", "gurps_technique",
            "gurps_gear")
EDITION = "gurps4"

PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.FloorDiv: operator.floordiv}


class Unsupported(ValueError):
    def __init__(self, tag, detail=None):
        super().__init__(tag if detail is None else f"{tag}: {detail}")
        self.tag = tag
        self.detail = detail


def key(family, book, name):
    return f"{family}|{book or ''}|{name}"


def text_digest(full):
    return hashlib.sha256((full or "").encode()).hexdigest()


def _eval(node, env):
    if isinstance(node, ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ValueError("missing parameter " + node.id)
        value = env[node.id]
        if type(value) is not int:
            raise ValueError(f"parameter {node.id} must be an integer")
        return value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand, env)
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_eval(node.left, env), _eval(node.right, env))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in ("min", "max") and not node.keywords):
        return {"min": min, "max": max}[node.func.id](*(_eval(a, env) for a in node.args))
    raise ValueError("unsupported template expression")


def evaluate(expr, env):
    return _eval(ast.parse(expr.strip(), mode="eval"), env)


def expand(value, env):
    """The template with every placeholder evaluated against env."""
    if isinstance(value, dict):
        return {k: expand(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, env) for v in value]
    if isinstance(value, str) and "{" in value:
        whole = PLACEHOLDER.fullmatch(value)
        if whole:
            return evaluate(whole[1], env)
        out = PLACEHOLDER.sub(lambda m: str(evaluate(m[1], env)), value)
        # "1d6+-2" from a negative add: normalise to "1d6-2".
        return out.replace("+-", "-")
    return value


def derived(params):
    """Parameters every template may use besides the caller's: GURPS basic
    thrust and swing damage at ``st`` (gcs_gurps_lib.basic_damage)."""
    env = dict(params)
    if "st" in env:
        from ..gcs_gurps_lib import basic_damage
        env["thr_n"], env["thr_adds"] = basic_damage(env["st"], "thr")
        env["sw_n"], env["sw_adds"] = basic_damage(env["st"], "sw")
    return env


def _load(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def rules_table():
    return _load(RULES)


@lru_cache(maxsize=1)
def creatures_table():
    return _load(CREATURES)


@lru_cache(maxsize=1)
def gaps_table():
    return _load(GAPS)
