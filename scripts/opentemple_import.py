"""Deterministic import of the vendored OpenTemple spell code into engine rules.

vendor/opentemple holds, unmodified, OpenTemple's Co8 spell scripts
(Scripts/Spells/*.cs, one ``[SpellScript(id)]`` class per spell) and the
``sp-*`` ConditionSpecs those scripts attach (Core/Systems/D20/Conditions),
at the commit pinned in vendor/opentemple/UPSTREAM.json. This module reads the
C# source itself: a small lexer and statement parser walk each script's
OnSpellEffect and OnEndProjectile bodies, track dice through local variables
(``Dice.D6.WithCount(Math.Min(10, spell.casterLevel))``), follow the branches
that matter (friendly or hostile target, living or undead, saving throw,
touch attack) and skip the Co8 module hacks (map, name-id, global-flag and
NPC-AI branches take their default arm). The ConditionSpecs are parsed into
their dispatcher handlers; bonus handlers resolve through a table of the
callbacks' own semantics, each pinned to its source text.

OpenTemple carries no spell rules data (level, range, area, spell resistance
live in ToEE's .dat archives, not in the repository), so those come from the
vendored D35E record of the same spell, joined by name. Nothing is guessed:
anything the engine cannot represent is a tagged gap, and a conversion that
leaves part of the source out lists it under ``omitted``.

Usage:
    python scripts/opentemple_import.py [--pack spells|conditions] [--json|--markdown]
"""

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys

try:
    from . import d35e_import
    from .importers import _skill_ids as skill_ids
except ImportError:
    import d35e_import
    sys.path.insert(0, str(Path(__file__).resolve().parent / "importers"))
    import _skill_ids as skill_ids

Unsupported = d35e_import.Unsupported

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "opentemple"
SOURCE = "vendor/opentemple/"
SCRIPTS = "Scripts/Spells/"
CONDITION_FILES = (
    "Core/Systems/D20/Conditions/SpellEffects.cs",
    "Core/Systems/D20/Conditions/SpellEffectCallbacks.cs",
    "Core/Systems/D20/Conditions/SpellEffectCallbacks2.cs",
    "Core/Systems/D20/Conditions/CommonConditionCallbacks.cs",
    "Core/Systems/D20/Conditions/TemplePlus/TemplePlusSpellConditions.cs",
)

# Source gaps: the OpenTemple record cannot be converted for a reason that is
# not a missing engine primitive.
NO_METADATA = "source: no rules metadata"
NO_EFFECT = "source: no effect in the spell script"


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


@lru_cache(maxsize=None)
def read(rel):
    """A vendored file's text, verified against the pinned digest."""
    expected = upstream()["files"].get(rel)
    if expected is None:
        raise KeyError("not vendored: " + rel)
    data = (VENDOR / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("vendored file changed: " + rel)
    return data.decode("utf-8-sig")


def rule_key(name):
    return " ".join(name.casefold().split())


# --------------------------------------------------------------------------
# C# lexer and statement parser
# --------------------------------------------------------------------------

OPERATORS = ("<<=", ">>=", "??=", "&&", "||", "==", "!=", "<=", ">=", "=>", "++", "--", "+=",
             "-=", "*=", "/=", "%=", "&=", "|=", "^=", "??", "?.", "::", "<<")
LEX = re.compile(
    r"""(?P<ws>\s+)
    |(?P<comment>//[^\n]*|/\*.*?\*/)
    |(?P<str>\$?@"(?:[^"]|"")*"|\$?"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\])+')
    |(?P<num>0[xX][0-9a-fA-F]+[uUlL]*|\d+(?:\.\d+)?[fFdDmMuUlL]*)
    |(?P<id>@?[A-Za-z_][A-Za-z_0-9]*)
    |(?P<op>""" + "|".join(re.escape(o) for o in OPERATORS) + r"""|[^\s])""",
    re.S | re.X,
)


def lex(text, positions=False):
    out = []
    for m in LEX.finditer(text):
        kind = m.lastgroup
        if kind in ("ws", "comment"):
            continue
        out.append((m.group(), m.start()) if positions else m.group())
    return out


OPEN = {"(": ")", "[": "]", "{": "}"}


def close(tokens, i):
    """Index just past the bracket that matches tokens[i]."""
    stack = []
    for j in range(i, len(tokens)):
        t = tokens[j]
        if t in OPEN:
            stack.append(OPEN[t])
        elif stack and t == stack[-1]:
            stack.pop()
            if not stack:
                return j + 1
    raise ValueError("unbalanced brackets")


def split_args(tokens):
    """Comma-separated arguments at bracket depth 0."""
    out, cur, depth = [], [], 0
    for t in tokens:
        if t in OPEN:
            depth += 1
        elif t in (")", "]", "}"):
            depth -= 1
        if t == "," and depth == 0:
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        out.append(cur)
    return out


def parse_block(tokens, i):
    """Statements of the block opened at tokens[i] == '{'."""
    end = close(tokens, i) - 1
    stmts, j = [], i + 1
    while j < end:
        node, j = parse_stmt(tokens, j)
        if node:
            stmts.append(node)
    return stmts, end + 1


def parse_stmt(tokens, i):
    t = tokens[i]
    if t == "{":
        body, j = parse_block(tokens, i)
        return ("block", body), j
    if t == ";":
        return None, i + 1
    if t == "if":
        k = close(tokens, i + 1)
        cond = tokens[i + 2:k - 1]
        then, j = parse_stmt(tokens, k)
        other = None
        if j < len(tokens) and tokens[j] == "else":
            other, j = parse_stmt(tokens, j + 1)
        return ("if", cond, then, other), j
    if t in ("foreach", "for", "while", "using", "lock", "fixed"):
        k = close(tokens, i + 1)
        body, j = parse_stmt(tokens, k)
        return ("loop", tokens[i:k], body), j
    if t == "do":
        body, j = parse_stmt(tokens, i + 1)
        k = close(tokens, j + 1)
        return ("loop", tokens[j:k], body), k + 1
    if t == "switch":
        k = close(tokens, i + 1)
        j = close(tokens, k)
        return ("opaque", tokens[i:j]), j
    if t == "try":
        body, j = parse_stmt(tokens, i + 1)
        while j < len(tokens) and tokens[j] in ("catch", "finally"):
            j += 1
            if tokens[j] == "(":
                j = close(tokens, j)
            _, j = parse_stmt(tokens, j)
        return body, j
    j = i
    while tokens[j] != ";":
        j = close(tokens, j) if tokens[j] in OPEN else j + 1
    return ("stmt", tokens[i:j]), j + 1


def method_bodies(tokens, names):
    """Parsed bodies of the overridden methods ``names``, in source order."""
    out = []
    for i, t in enumerate(tokens):
        if t in names and i > 1 and tokens[i - 1] == "void" and tokens[i + 1] == "(":
            k = close(tokens, i + 1)
            if tokens[k] == "{":
                out.append((t, parse_block(tokens, k)[0]))
    return out


def callback_bodies(text):
    """``static void Name(...)`` bodies of a C# file, as source text."""
    tokens = lex(text)
    out = {}
    for i, t in enumerate(tokens):
        if t == "void" and tokens[i - 1] == "static" and i + 2 < len(tokens) \
                and tokens[i + 2] == "(":
            k = close(tokens, i + 2)
            if k < len(tokens) and tokens[k] == "{":
                out.setdefault(tokens[i + 1], tokens[k:close(tokens, k)])
    return out


# --------------------------------------------------------------------------
# Values: integers as expressions of the caster level, and dice
# --------------------------------------------------------------------------
#
# An int is an AST: ("k", n), ("cl",), (op, a, b) for min/max/add/sub/mul/div,
# ("neg", a). Dice are ("dice", count, sides, modifier). A value the converter
# refuses is ("gap", tag, detail); anything else is ("sym", text).


class Gap(Exception):
    def __init__(self, tag, detail=""):
        super().__init__(tag)
        self.tag, self.detail = tag, detail


def k(n):
    return ("k", n)


def is_int(v):
    return isinstance(v, tuple) and v[0] in ("k", "cl", "min", "max", "add", "sub", "mul", "div",
                                             "neg", "sel")


COMPARE = {">=": lambda a, b: a >= b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b,
           "<": lambda a, b: a < b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b}


def uses_level(ast):
    return isinstance(ast, tuple) and (ast == ("cl",) or any(uses_level(x) for x in ast[1:]))


def ival(ast, cl):
    op = ast[0]
    if op == "k":
        return ast[1]
    if op == "cl":
        return cl
    if op == "neg":
        return -ival(ast[1], cl)
    if op == "sel":
        # ("sel", ((cmp, lhs, rhs), ...), then, else): one rung of a caster
        # level ladder; the comparisons are joined by &&
        hold = all(COMPARE[cmp](ival(lhs, cl), ival(rhs, cl)) for cmp, lhs, rhs in ast[1])
        return ival(ast[2] if hold else ast[3], cl)
    a, b = ival(ast[1], cl), ival(ast[2], cl)
    if op == "min":
        return min(a, b)
    if op == "max":
        return max(a, b)
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "mul":
        return a * b
    if op == "div":
        q = abs(a) // abs(b)
        return q if (a >= 0) == (b >= 0) else -q
    raise ValueError(op)


def text_of(ast):
    """C#-like text of an int AST, for reports."""
    op = ast[0]
    if op == "k":
        return str(ast[1])
    if op == "cl":
        return "CL"
    if op == "neg":
        return "-" + text_of(ast[1])
    if op == "sel":
        test = " && ".join(f"{text_of(lhs)} {cmp} {text_of(rhs)}" for cmp, lhs, rhs in ast[1])
        return f"({test} ? {text_of(ast[2])} : {text_of(ast[3])})"
    if op in ("min", "max"):
        return f"{op}({text_of(ast[1])}, {text_of(ast[2])})"
    sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}[op]
    return f"({text_of(ast[1])} {sym} {text_of(ast[2])})"


def dice_text(dice, cl):
    """Engine dice text (or int) of a dice value at caster level ``cl``."""
    count, sides, mod = (ival(x, cl) for x in dice[1:])
    if count <= 0 or sides <= 0:
        return mod
    if sides == 1:
        return count + mod
    if count > 99:
        raise Unsupported("more than 99 dice")
    return f"{count}d{sides}" + (f"{mod:+d}" if mod else "")


DICE_PARSE = re.compile(r"^(\d+)d(\d+)([+-]\d+)?$")


@lru_cache(maxsize=1)
def script_constants():
    """``public const int`` values of ScriptUtilities (damage reduction)."""
    text = read("Core/Systems/Script/ScriptUtilities.cs")
    return {m[1]: int(m[2]) for m in re.finditer(r"public const int (\w+) = (-?\d+);", text)}


ROLLS = ("RandomRange", "Roll", "random", "RandomIntRange")


class Expr:
    """Recursive-descent evaluation of a C# expression's tokens."""

    def __init__(self, tokens, env):
        self.t, self.i, self.env = tokens, 0, env

    def peek(self, n=0):
        return self.t[self.i + n] if self.i + n < len(self.t) else None

    def take(self):
        self.i += 1
        return self.t[self.i - 1]

    def parse(self):
        v = self.ternary()
        if self.i != len(self.t):
            return ("sym", " ".join(self.t))
        return v

    def ternary(self):
        v = self.binary(0)
        if self.peek() == "?":
            return ("gap", "conditional expression", " ".join(self.t))
        return v

    LEVELS = (("||",), ("&&",), ("|",), ("&",), ("==", "!="), ("<", ">", "<=", ">="),
              ("+", "-"), ("*", "/", "%"))

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.unary()
        v = self.binary(level + 1)
        while self.peek() in self.LEVELS[level]:
            op = self.take()
            w = self.binary(level + 1)
            v = arith(op, v, w)
        return v

    def unary(self):
        t = self.peek()
        if t == "-":
            self.take()
            v = self.unary()
            return ("neg", v) if is_int(v) else gap_of(v) or ("sym", "-")
        if t in ("!", "~", "+"):
            self.take()
            return self.unary()
        if t == "(" and self.peek(1) in ("int", "float", "double", "long") and self.peek(2) == ")":
            self.i += 3
            return self.unary()
        return self.postfix()

    def postfix(self):
        t = self.take()
        if t is None:
            return ("sym", "")
        if t == "(":
            v = self.ternary()
            if self.peek() == ")":
                self.take()
            return v
        if re.fullmatch(r"\d+", t):
            return k(int(t))
        if t.startswith('"'):
            return ("str", t[1:-1])
        if t == "new":
            name = self.take()
            if self.peek() == "(":
                args = self.args()
                if name == "Dice" and len(args) == 3:
                    return ("dice", *args)
            return ("sym", "new " + name)
        if not re.fullmatch(r"@?[A-Za-z_]\w*", t):
            return ("sym", t)
        name = t
        value = None
        while True:
            if self.peek() == "(":
                args = self.args()
                value = self.call(name, value, args)
                name = None
            elif self.peek() in (".", "?.") and self.peek(1) and re.fullmatch(r"\w+", self.peek(1)):
                self.take()
                member = self.take()
                if value is None:
                    name = name + "." + member
                elif self.peek() == "(":
                    args = self.args()
                    value = self.method(value, member, args)
                else:
                    value = self.prop(value, member)
            elif self.peek() == "[":
                self.i = close(self.t, self.i)
                value = ("sym", "index")
                name = None
            else:
                break
        if name is not None:
            value = self.name(name)
        return value

    def args(self):
        j = close(self.t, self.i)
        inner = self.t[self.i + 1:j - 1]
        self.i = j
        return [Expr(a, self.env).parse() for a in split_args(inner)]

    def name(self, name):
        env = self.env
        if name in env:
            return env[name]
        if name == "spell.casterLevel":
            return ("cl",)
        if name in ("spell.spellKnownSlotLevel", "spell.spellKnownSlotLevel"):
            return ("gap", "scaling on spell slot level", name)
        m = re.fullmatch(r"Dice\.D(\d+)", name)
        if m:
            return ("dice", k(1), k(int(m[1])), k(0))
        if name in script_constants():
            return k(script_constants()[name])
        return ("sym", name)

    def call(self, name, receiver, args):
        last = name.split(".")[-1] if name else ""
        if name in ("Math.Min", "Math.Max") and len(args) == 2:
            return arith("min" if name == "Math.Min" else "max", *args)
        if name == "Dice.Parse" and args and args[0][0] == "str":
            m = DICE_PARSE.match(args[0][1].replace(" ", ""))
            if not m:
                return ("gap", "dice text", args[0][1])
            return ("dice", k(int(m[1])), k(int(m[2])), k(int(m[3] or 0)))
        if name == "Dice.Constant" and args:
            return ("dice", k(0), k(1), args[0])
        if last in ROLLS:
            return ("gap", "script-side roll", name)
        if name and "." in name:
            receiver = self.name(name.rsplit(".", 1)[0])
            if receiver[0] == "dice":
                return self.method(receiver, last, args)
        return ("call", name, args)

    def method(self, value, member, args):
        if value[0] == "dice":
            arg = args[0] if args else ("sym", "")
            if member == "WithCount":
                return ("dice", arg, value[2], value[3]) if is_int(arg) else gap_of(arg) or (
                    "gap", "dice count", str(arg))
            if member == "WithSides":
                return ("dice", value[1], arg, value[3]) if is_int(arg) else gap_of(arg) or (
                    "gap", "dice sides", str(arg))
            if member == "WithModifier":
                return ("dice", value[1], value[2], arg) if is_int(arg) else gap_of(arg) or (
                    "gap", "dice modifier", str(arg))
            if member in ROLLS:
                return ("gap", "script-side roll", member)
        if member in ROLLS:
            return ("gap", "script-side roll", member)
        return ("call", member, args)

    def prop(self, value, member):
        if value[0] == "dice":
            index = {"Count": 1, "Sides": 2, "Modifier": 3}.get(member)
            if index:
                return value[index]
        return ("sym", member)


def gap_of(v):
    return v if isinstance(v, tuple) and v and v[0] == "gap" else None


def arith(op, a, b):
    for v in (a, b):
        if gap_of(v):
            return v
    names = {"+": "add", "-": "sub", "*": "mul", "/": "div"}
    op = names.get(op, op)
    if op in ("add", "sub", "mul", "div", "min", "max") and is_int(a) and is_int(b):
        if a[0] == "k" and b[0] == "k":
            return k(ival((op, a, b), 0))
        return (op, a, b)
    return ("sym", op)


# --------------------------------------------------------------------------
# Walking a spell script
# --------------------------------------------------------------------------

# Calls that change the game state. Anything else (particles, floats, sounds,
# target-list bookkeeping) has no combat effect.
ACTIONS = {
    "ReflexSaveAndDamage", "DealSpellDamage", "DealReducedSpellDamage", "HealFromSpell",
    "HealSubdual", "Heal", "AddCondition", "AddConditionToItem", "Kill", "KillWithDeathEffect",
    "SummonMonsters", "AddAIFollower", "CreateObject", "Damage", "SetHpDamage", "AddToInitiative",
    "SpellDamageFull", "Dominate", "ConditionAddWithArgs", "SetStat", "Destroy", "Fade",
    "Resurrect", "ResurrectNoPenalty", "SpellHeal",
}
# Co8 module hacks: a condition mentioning any of these takes its default arm.
HACKS = {
    "GetMap", "GetNameId", "Co8Settings", "GetGlobalFlag", "GetGlobalVar", "SetGlobalFlag",
    "GetQuest", "PartyLeader", "SelectedPartyLeader", "party_closest", "GetInt", "GetScriptId",
    "GetPartyMembers", "IsInParty", "ProtoId", "GetLocation", "Location", "aoeCenter",
    "FindItemByName",
}
CASTER_IN_PARTY = r"\( GameSystems \. Party \. PartyMembers \) \. Contains \( spell \. caster \)"
# The caster is a party member in combat: the NPC-AI and out-of-combat
# branches are false.
CASTER_ATOMS = [
    (re.compile(r"^\w+ \. type != ObjectType \. pc$"), False),
    (re.compile(r"^\w+ \. type == ObjectType \. pc$"), True),
    (re.compile(r"^\w+ \. GetLeader \( \) == null$"), True),
    (re.compile(r"^\w+ \. GetLeader \( \) != null$"), False),
    (re.compile(r"^! GameSystems \. Combat \. IsCombatActive \( \)$"), False),
    (re.compile(r"^GameSystems \. Combat \. IsCombatActive \( \)$"), True),
    (re.compile(r"^spell \. casterLevel <= 0$"), False),
    (re.compile(rf"^! \( {CASTER_IN_PARTY} \)$"), False),
    (re.compile(rf"^{CASTER_IN_PARTY}$"), True),
]


def split_top(tokens, op):
    out, cur, depth = [], [], 0
    for t in tokens:
        if t in OPEN:
            depth += 1
        elif t in (")", "]", "}"):
            depth -= 1
        if t == op and depth == 0:
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    out.append(cur)
    return out


# Game-world state the engine has no counterpart for. The condition takes the
# stated arm and the receipt lists what the other arm would have done.
ENVIRONMENT_ATOMS = [
    (re.compile(r"^GameSystems \. Map \. IsCurrentMapOutdoors \( \)$"), False,
     "outdoor arm (engine has no map or weather state; indoor arm used)"),
]


def environment_truth(tokens):
    """(value, note) for a condition on game-world state, else None."""
    negated = tokens[:1] == ["!"]
    if negated:
        tokens = tokens[1:]
    while tokens and tokens[0] == "(" and close(tokens, 0) == len(tokens):
        tokens = tokens[1:-1]
    text = " ".join(tokens)
    for pattern, value, note in ENVIRONMENT_ATOMS:
        if pattern.match(text):
            return (not value if negated else value), note
    return None


MISSING = ("missing",)


TARGET_IS_CREATURE = re.compile(
    r"^\(? ?([\w .]+?) \. type == ObjectType \. pc \)? \|\| \(? ?\1 \. type == ObjectType \. npc \)?$")


def unwrap(tokens):
    while tokens and tokens[0] == "(" and close(tokens, 0) == len(tokens):
        tokens = tokens[1:-1]
    return tokens


def caster_truth(tokens):
    """True/False for a condition made only of caster atoms, else None."""
    if TARGET_IS_CREATURE.match(" ".join(tokens)):
        return True
    while tokens and tokens[0] == "(" and close(tokens, 0) == len(tokens):
        tokens = tokens[1:-1]
    ors = split_top(tokens, "||")
    if len(ors) > 1:
        vals = [caster_truth(x) for x in ors]
        if True in vals:
            return True
        return None if None in vals else False
    ands = split_top(tokens, "&&")
    if len(ands) > 1:
        vals = [caster_truth(x) for x in ands]
        if False in vals:
            return False
        return None if None in vals else True
    text = " ".join(tokens)
    for pattern, value in CASTER_ATOMS:
        if pattern.match(text):
            return value
    return None


class Walk:
    """Abstract execution of a spell script's effect methods."""

    def __init__(self):
        self.env = {}
        self.actions = []
        self.opaque = []
        self.notes = []

    def run(self, stmts, path=()):
        for s in stmts:
            self.node(s, path)

    def node(self, s, path):
        if s is None:
            return
        kind = s[0]
        if kind == "block":
            self.run(s[1], path)
        elif kind == "stmt":
            self.stmt(s[1], path)
        elif kind == "if":
            self.branch(s[1], s[2], s[3], path)
        elif kind == "loop":
            header = " ".join(s[1])
            label = None if ("spell . Targets" in header or "remove_list" in header) else (
                "loop", header)
            self.node(s[2], path + ((label, True),) if label else path)
        elif kind == "opaque":
            if any(t in ACTIONS for t in s[1]):
                self.opaque.append((" ".join(s[1][:6]), path))

    def stmt(self, tokens, path):
        if not tokens or tokens[0] in ("return", "continue", "break", "throw"):
            return
        # assignment: the identifier (or dotted member) before the first '='
        depth = 0
        for i, t in enumerate(tokens):
            if t in OPEN:
                depth += 1
            elif t in (")", "]", "}"):
                depth -= 1
            elif depth == 0 and t in ("=", "+=", "-=", "*=", "/="):
                target = tokens[:i]
                rhs = tokens[i + 1:]
                self.actions_in(rhs, path)
                if target and target[-1] != ")":
                    name = "".join(target) if "." in target else target[-1]
                    value = self.eval(rhs)
                    if t != "=":
                        value = arith(t[0], self.env.get(name, ("sym", name)), value)
                    if "PerformTouchAttack" in rhs:
                        value = ("touch",)
                    if any(x in HACKS for x in rhs):
                        value = ("hack",)
                    self.env[name] = value
                return
        self.actions_in(tokens, path)

    def eval(self, tokens):
        return Expr(tokens, self.env).parse()

    def actions_in(self, tokens, path):
        for i, t in enumerate(tokens):
            if t in ACTIONS and i + 1 < len(tokens) and tokens[i + 1] == "(" and (
                    i == 0 or tokens[i - 1] in (".", "?.")):
                j = close(tokens, i + 1)
                raw = split_args(tokens[i + 2:j - 1])
                args = [self.eval(a) for a in raw]
                self.actions.append(dict(name=t, args=args, raw=[" ".join(a) for a in raw],
                                         path=path))

    def branch(self, cond, then, other, path):
        text = " ".join(cond)
        self.actions_in(cond, path)
        truth = caster_truth(cond)
        if truth is None:
            world = environment_truth(cond)
            if world:
                truth = world[0]
                self.notes.append(world[1])
        if truth is None and any(t in HACKS or self.env.get(t) == ("hack",) for t in cond):
            truth = False
        if truth is not None:
            arm = then if truth else other
            if arm:
                self.node(arm, path)
            return
        label = self.classify(cond, text)
        selector = self.level_test(cond)
        # Each arm runs on its own copy of the variables; afterwards a variable
        # the arms disagree on is a caster-level ladder when the condition
        # compares the caster level, else a gap. Never the last arm's value.
        base, ends = self.env, []
        for arm, value in ((then, True), (other, False)):
            self.env = dict(base)
            if arm:
                self.node(arm, path + ((label, value if label[0] != "neg" else not value),))
            ends.append(self.env)
        self.env = dict(base)
        for name in set(ends[0]) | set(ends[1]):
            a, b = ends[0].get(name, MISSING), ends[1].get(name, MISSING)
            self.env[name] = a if a == b else self.join(a, b, selector, label, text)

    def level_test(self, cond):
        """The comparisons of a caster-level condition (``CL >= 9``, or
        several joined by ``&&``), else None."""
        tests = []
        for part in split_top(unwrap(list(cond)), "&&"):
            tokens = unwrap(part)
            if any(t in ("||", "?", "!") for t in tokens):
                return None
            ops = [(i, t) for i, t in enumerate(tokens) if t in COMPARE]
            if len(ops) != 1:
                return None
            i, op = ops[0]
            lhs = Expr(tokens[:i], self.env).parse()
            rhs = Expr(tokens[i + 1:], self.env).parse()
            if not (is_int(lhs) and is_int(rhs) and (uses_level(lhs) or uses_level(rhs))):
                return None
            tests.append((op, lhs, rhs))
        return tuple(tests) or None

    def join(self, a, b, selector, label, text):
        if selector and is_int(a) and is_int(b):
            return ("sel", selector, a, b)
        if selector and a[0] == "dice" and b[0] == "dice":
            parts = [x if x == y else self.join(x, y, selector, label, text)
                     for x, y in zip(a[1:], b[1:])]
            if all(is_int(x) for x in parts):
                return ("dice", *parts)
        tag = "creature type condition" if norm_label(label)[0] == "category" else (
            "branch-dependent value")
        return ("gap", tag, text[:80])

    def classify(self, cond, text):
        negated = cond[:1] == ["!"]
        if "ReflexSaveAndDamage" in cond:
            return ("rsad",)
        if "IsFriendly" in cond:
            return ("friendly",) if not negated else ("neg", "friendly")
        aligned = re.fullmatch(ALIGNMENT_TEST, text)
        if aligned:
            # alignment.IsGood() and kin (AlignmentExtensions.cs:33-51) on the
            # target's GetAlignment(): HolySmite.cs:43-46.
            label = ("alignment", aligned[1].casefold())
            return label if not negated else ("neg",) + label
        if "IsMonsterCategory" in cond:
            found = re.findall(r"MonsterCategory \. (\w+)", text)
            label = ("category", "/".join(dict.fromkeys(found)) if found else text)
            return label if not negated else ("neg",) + label
        if "SavingThrowSpell" in cond or "SavingThrow" in cond:
            m = re.search(r"SavingThrowType \. (\w+)", text)
            label = ("save", m[1].casefold() if m else "?")
            return label if not negated else ("neg",) + label
        if "PerformTouchAttack" in cond or any(self.env.get(t) == ("touch",) for t in cond):
            if "D20CAF . HIT" in text and "!= D20CAF . NONE" in text:
                return ("touch",)
            if "D20CAF . HIT" in text and "== D20CAF . NONE" in text:
                return ("neg", "touch")
            return ("touch-other", text)
        return ("cond", text)


# A condition that is one alignment flag test of the target's alignment.
ALIGNMENT_TEST = r"[!( ]*alignment \. Is(Good|Evil|Lawful|Chaotic) \( \)[) ]*"


def norm_label(label):
    if label and label[0] == "neg":
        return label[1:]
    return label


def walk_script(rel):
    tokens = lex(read(rel))
    w = Walk()
    for _, body in method_bodies(tokens, {"OnSpellEffect", "OnEndProjectile"}):
        w.run(body)
    for a in w.actions:
        a["path"] = tuple((norm_label(lab), v) for lab, v in a["path"])
    w.notes = sorted(set(w.notes))
    return w


# --------------------------------------------------------------------------
# Spell index: ids, names, D35E rules metadata
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def well_known():
    text = read("Core/Systems/Spells/WellKnownSpells.cs")
    out = {}
    for m in re.finditer(r"public const int (\w+) = (\d+);", text):
        out.setdefault(int(m[2]), m[1])
    return out


ROMAN = {"Ii": "II", "Iii": "III", "Iv": "IV", "Vi": "VI", "Vii": "VII", "Viii": "VIII",
         "Ix": "IX", "I": "I", "V": "V"}
CLASS_FIXUPS = {"NatureSAlly": "Nature's Ally", "MelfSAcidArrow": "Melf's Acid Arrow"}


def split_camel(name):
    if name in CLASS_FIXUPS:
        return CLASS_FIXUPS[name]
    words = re.findall(r"[A-Z][a-z]*|[a-z]+|\d+", name)
    return " ".join(ROMAN.get(w, w) if i else w for i, w in enumerate(words))


@lru_cache(maxsize=1)
def scripts():
    """Spell scripts by rule key: id, name, file, class and base class."""
    out = {}
    for rel in sorted(upstream()["files"]):
        if not (rel.startswith(SCRIPTS) and rel.endswith(".cs")):
            continue
        text = read(rel)
        m = re.search(r"\[SpellScript\((\d+)\)\]\s*public class (\w+)\s*:\s*(\w+)", text)
        if not m:
            continue
        sid, cls, base = int(m[1]), m[2], m[3]
        known = well_known().get(sid)
        name = split_camel(known or cls)
        out.setdefault(rule_key(name), dict(id=sid, name=name, file=rel, cls=cls, base=base))
    return out


POSSESSIVES = ("Melf", "Otiluke", "Tasha", "Tenser", "Mordenkainen", "Bigby", "Leomund", "Evard",
               "Rary", "Drawmij", "Nystul")
RENAMES = {
    "endurance": "Bear's Endurance",
    "enlarge": "Enlarge Person",
    "reduce": "Reduce Person",
    "resist elements": "Resist Energy",
    "protection from elements": "Protection from Energy",
    "healing circle": "Cure Light Wounds, Mass",
    "circle of doom": "Inflict Light Wounds, Mass",
    "minor globe of invulnerability": "Globe of Invulnerability, Lesser",
    "greater dispelling": "Dispel Magic, Greater",
    "improved invisibility": "Invisibility, Greater",
    "mass charm": "Charm Monster, Mass",
    "tensers transformation": "Transformation",
}


def join_key(name):
    return re.sub(r"[^a-z0-9]", "", name.casefold())


@lru_cache(maxsize=1)
def d35e_by_key():
    return {join_key(row["name"]): row for row in d35e_import.records("spells").values()}


def candidates(name):
    out = [name]
    if rule_key(name) in RENAMES:
        out.append(RENAMES[rule_key(name)])
    first, _, rest = name.partition(" ")
    if rest and re.sub(r"'?s$", "", first) in POSSESSIVES:
        out.append(rest)
    m = re.match(r"^(Greater|Lesser|Mass) (.+)$", name)
    if m:
        out.append(f"{m[2]}, {m[1]}")
    return out


@lru_cache(maxsize=None)
def metadata(name):
    """The D35E spells.db record standing for an OpenTemple spell, or None."""
    for c in candidates(name):
        row = d35e_by_key().get(join_key(c))
        if row is not None:
            return row
    return None


# --------------------------------------------------------------------------
# ConditionSpecs and their callbacks
# --------------------------------------------------------------------------

BUILDER = ("AddHandler", "AddQueryHandler", "AddSignalHandler", "SetQueryResult", "Prevents",
           "PreventsWithSameArg1", "RemovedBy", "AddSkillLevelHandler", "RemoveOnSignal",
           "AddUniqueTooltip", "SupportHasConditionQuery", "AddSpellCountdownStandardHook",
           "AddAoESpellEndStandardHook", "AddSpellDismissStandardHook")


@lru_cache(maxsize=1)
def specs():
    """sp-* ConditionSpecs of SpellEffects.cs by name: line, text, handlers."""
    rel = CONDITION_FILES[0]
    text = read(rel)
    lexed = lex(text, positions=True)
    all_tokens = [t for t, _ in lexed]
    out = {}
    for i in range(len(all_tokens) - 5):
        if all_tokens[i:i + 4] != ["public", "static", "readonly", "ConditionSpec"]                 or all_tokens[i + 5] != "=":
            continue
        j = i + 6
        while all_tokens[j] != ";":
            j = close(all_tokens, j) if all_tokens[j] in OPEN else j + 1
        tokens = all_tokens[i + 6:j]
        name_m = re.match(r'(?:CreateSpellEffect|ConditionSpec \. Create) \( "([^"]+)"',
                          " ".join(tokens))
        if not name_m or not name_m[1].startswith("sp-"):
            continue
        handlers = []
        for n, t in enumerate(tokens):
            if t in BUILDER and tokens[n - 1] == "." and tokens[n + 1] in ("(", "<"):
                p = n + 1
                if tokens[p] == "<":
                    while tokens[p] != "(":
                        p += 1
                q = close(tokens, p)
                handlers.append((t, ["".join(a) for a in split_args(tokens[p + 1:q - 1])]))
        start, end = lexed[i][1], lexed[j][1] + 1
        out.setdefault(name_m[1], dict(var=all_tokens[i + 4], line=text.count(chr(10), 0, start) + 1,
                                       handlers=handlers, source=text[start:end], file=rel))
    return out


@lru_cache(maxsize=1)
def callbacks():
    out = {}
    for rel in CONDITION_FILES:
        for name, body in callback_bodies(read(rel)).items():
            out.setdefault(name, dict(file=rel, tokens=body, text=" ".join(body)))
    return out


def callback(name):
    return callbacks().get(name.split(".")[-1])


# Bonus callbacks, read from their bodies (file:line in the vendored source):
# the engine stat each bonus lands on, the bonus type passed to AddBonus, where
# the value comes from (data1 = the handler's constant, arg3/arg4 = the
# condition argument the script supplies) and, by the handler's bonus.mes line
# (data2), the lines whose value is negated and the lines whose bonus depends
# on something the engine does not track. ``type`` None reads it from data1.
CALM = "suppressed by Calm Emotions"
ALIGN = "applies only against attackers of an alignment"
MONSTER = "applies only against a creature type"
UNARMED = "natural or unarmed attacks only"
WEAPON = "the enchanted weapon only"
BONUS_CALLBACKS = {
    "EmotionToHitBonus2": dict(stats="attack", type=13, value="data1",
                               negate={152, 169, 172, 259},
                               gates={172: CALM, 259: CALM, 142: CALM, 252: CALM, 260: CALM,
                                      298: CALM, 299: CALM}),
    "SavingThrowModifierCallback": dict(stats="save", type=13, value="data1",
                                        negate={152, 169, 172}, always="fear saves only"),
    "SavingThrowEmotionModifierCallback": dict(stats="save", type=13, value="data1",
                                               negate={259},
                                               gates={259: CALM, 260: CALM, 298: CALM,
                                                      299: CALM}),
    "EmotionDamageBonus": dict(stats="damage", type=13, value="data1", negate={169, 172, 259},
                               gates={172: CALM, 259: CALM}),
    "SavingThrowPenaltyCallback": dict(stats="save", type=0, value="data1", negate={169}),
    "SpellArmorBonus": dict(stats="ac", type=None, value="arg3", negate={173, 264},
                            arg4={213}, gates={205: ALIGN, 206: ALIGN, 207: ALIGN,
                                               264: MONSTER}),
    "DivineFavorToHitBonus2": dict(stats="attack", type=14, value="data1", arg3={170}),
    "sub_100C4AF0": dict(stats="damage", type=14, value="arg3"),
    "SavingThrowSpellResistanceBonusCallback": dict(
        stats="save", type=13, value="data1",
        gates={205: ALIGN, 206: ALIGN, 207: ALIGN, 264: MONSTER}),
    "AddBonusType13": dict(stats="save", type=13, value="data1"),
    "sub_100C8780": dict(stats="ref", type=8, value="data1"),
    "sub_100C58A0": dict(stats="attack", type=0, value="data1", negate={0xAB, 0xDF, 0x102, 0xAD},
                         gates={0xAD: "unless the bearer has Freedom of Movement"}),
    "sub_100C4850": dict(stats="attack", type=12, value="data1", arg3={0xD2}, arg4={0xD4},
                         gates={0xD2: UNARMED, 0xD1: UNARMED, 0xD4: WEAPON, 0xD0: WEAPON}),
    "sub_100C4970": dict(stats="damage", type=12, value="data1", arg3={0xD2}, arg4={0xD4},
                         gates={0xD2: UNARMED, 0xD1: UNARMED, 0xD4: WEAPON, 0xD0: WEAPON}),
}
BONUS_TYPES = {0: "untyped", 8: "dodge", 9: "natural armor", 10: "natural armor enhancement",
               11: "deflection", 12: "enhancement", 13: "morale", 14: "luck", 15: "resistance",
               17: "sacred", 18: "insight", 20: "size", 21: "circumstance", 28: "armor",
               29: "shield", 31: "racial", 33: "shield enhancement", 34: "competence",
               19: "concealment"}
STACKING = {0, 8, 21}
SAVE_KEYS = {"D20DispatcherKey.SAVE_FORTITUDE": "fort", "D20DispatcherKey.SAVE_REFLEX": "ref",
             "D20DispatcherKey.SAVE_WILL": "will"}
DISPATCH_STAT = {"ToHitBonus2": "attack", "GetAC": "ac", "SaveThrowLevel": "save",
                 "DealingDamage": "damage"}
ENGINE_STATS = {"attack": ["accuracy"], "damage": ["bonus"], "ac": ["ac"],
                "save": ["fort", "ref", "will"], "fort": ["fort"], "ref": ["ref"],
                "will": ["will"], **{k: [k] for k in ("str", "dex", "con", "int", "wis", "cha")}}
# AbilityScoreLevel callbacks whose bonus is a plain term on one score
# (abilities.py ability modifiers), read from their bodies:
# StatLevel_callback_SpellModifier SpellEffectCallbacks.cs:400-441 (type 12,
# condArg3; line 198 Ray of Enfeeblement keeps the score at 1 or more, and
# lines 292/549/550 skip one kind of query); ReduceAbilityModifier :942-962
# and EnlargeStatLevelGet SpellEffectCallbacks2.cs:4214-4240 (size type 20);
# EntangleAttributeMalus SpellEffectCallbacks.cs:2086 (-4 untyped);
# sub_100C9760 :1787 (type 13, data1); sub_100D2AC0 :4377 (type 12, condArg2).
ABILITY_STATS = {"Stat.strength": "str", "Stat.dexterity": "dex", "Stat.constitution": "con",
                 "Stat.intelligence": "int", "Stat.wisdom": "wis", "Stat.charisma": "cha",
                 "D20DispatcherKey.STAT_STRENGTH": "str", "D20DispatcherKey.STAT_DEXTERITY": "dex",
                 "D20DispatcherKey.STAT_CONSTITUTION": "con",
                 "D20DispatcherKey.STAT_INTELLIGENCE": "int",
                 "D20DispatcherKey.STAT_WISDOM": "wis", "D20DispatcherKey.STAT_CHARISMA": "cha"}
ABILITY_CALLBACKS = {
    "StatLevel_callback_SpellModifier": dict(
        type=12, source="arg3",
        gates={198: "ability score floor of 1", 292: "skipped for some ability queries",
               549: "skipped for some ability queries", 550: "skipped for some ability queries"}),
    "ReduceAbilityModifier": dict(type=20, constant={"str": -2, "dex": 2}),
    "EnlargeStatLevelGet": dict(type=20, constant={"str": 2, "dex": -2}),
    "EntangleAttributeMalus": dict(type=0, constant=-4),
    "sub_100C9760": dict(type=13, source="data1"),
    "sub_100D2AC0": dict(type=12, source="arg2"),
}
# Skill and ability-check callbacks, read from their bodies like
# BONUS_CALLBACKS. A SkillLevel handler with no key is every skill
# (ConditionSpec.cs:209-228; skill_ids), AddSkillLevelHandler(SkillId.x, ...)
# one skill (DispatcherExtensions.cs:232-248); an AbilityCheckModifier handler
# with no key is every ability check. ``stat`` fixes the engine stat when the
# body reads only one dispatcher key; ``const`` is a constant the body adds;
# ``negative`` a body that always subtracts its value.
SKILL_CALLBACKS = {
    # SpellEffectCallbacks2.cs:4863-4900
    "EmotionSkillBonus": dict(type=13, value="data1", negate={169, 172, 259},
                              gates={172: CALM, 259: CALM, 260: CALM, 298: CALM, 299: CALM}),
    # SpellEffectCallbacks.cs:2099-2135
    "AbilityCheckModifierEmotion": dict(type=13, value="data1", negate={169, 172, 259},
                                        gates={172: CALM, 259: CALM, 260: CALM}),
    # SpellEffectCallbacks2.cs:482-493
    "sub_100C5A30": dict(type=0, value="data1", negate={223}),
    # SpellEffectCallbacks2.cs:4809-4816: Wisdom checks only.
    "sub_100C9060": dict(type=34, value="data1", negative=True, stat="check.wis"),
    # SpellEffectCallbacks2.cs:4821-4829: only while taking a double move.
    "sub_100C8530": dict(type=0, value="data1", negative=True, always="applies only to a double move"),
    # SpellEffectCallbacks.cs:1775-1782: outside combat only.
    "GlibnessSkillLevel": dict(type=0, value="data1", always="applies outside combat only"),
    # SpellEffectCallbacks2.cs:3767-3771
    "PotionOfHidingSneaking": dict(type=21, value="const", const=10),
    # SpellEffectCallbacks.cs:3370-3374
    "PotionOfGlibnessSkillLevel": dict(type=0, value="const", const=30),
    # SpellEffectCallbacks.cs:3506-3511
    "PotionOfHeroismSkillBonus": dict(type=34, value="data1"),
    # SpellEffectCallbacks2.cs:2285-2299: the sign comes from the condition argument.
    "SkillLevelPrayer": dict(type=14, value="data1", always="sign set by a condition argument"),
    # SpellEffectCallbacks.cs:1942-1952: spent on one check.
    "GuidanceSkillLevel": dict(type=34, value="data1", always="bonus spent on one check"),
}
# GetDefenderConcealmentMissChance callbacks that are a plain miss chance on
# the bearer, the engine's "concealment" modifier (abilities.CONCEALMENT_MOD):
# sub_100C5BE0 SpellEffectCallbacks2.cs:3776-3783 adds data1 as type 19
# unless the attacker has true seeing (Blur 20, SpellEffects.cs:362;
# Displacement 50, :1607). sub_100C7A00 :4848-4856 (Entropic Shield) adds it
# against ranged attacks only. FogCloudConcealmentMissChance :707-722,
# ObscuringMist_Concealment_Callback :1534-1549 and sub_100CA920 :2919-2934
# (Solid Fog, 50 and 100) sit on the "Hit" condition of a creature inside the
# fog and read the attacker's distance: the engine carries fog as a cloud zone
# (terrain.OBSCURING, abilities.validate_area), not as a condition.
CONCEALMENT_CALLBACKS = {"sub_100C5BE0"}
FOG = "fog concealment as a condition (the engine's fog is a cloud zone)"
CONCEALMENT_GAPS = {"sub_100C7A00": "miss chance against ranged attacks only",
                    "FogCloudConcealmentMissChance": FOG,
                    "ObscuringMist_Concealment_Callback": FOG, "sub_100CA920": FOG}
DISPATCH_GAPS = {
    "AbilityScoreLevel": "ability score modifier",
    "GetMoveSpeed": "speed modifier",
    "GetMoveSpeedBase": "speed modifier",
    "GetDefenderConcealmentMissChance": "concealment",
    "GetAttackerConcealmentMissChance": "concealment",
    "TakingDamage": "damage reduction or absorption",
    "TakingDamage2": "damage reduction or absorption",
    "TurnBasedStatusInit": "action limit",
    "ToHitBonusFromDefenderCondition": "attacker-conditional modifier",
    "AcModifyByAttacker": "attacker-conditional modifier",
    "InitiativeMod": "initiative modifier",
    "ObjectEvent": "persistent area",
    "GetBonusAttacks": "extra attack",
    "GetCriticalHitRange": "critical range modifier",
    "GetSizeCategory": "size change",
    "GetModelScale": None,
    "MaxHP": "hit point modifier",
    "GetSpellResistanceMod": "spell resistance modifier",
    "SpellResistanceMod": "spell resistance modifier",
    "ImmunityCheck": "spell immunity",
    "SpellImmunityCheck": "spell immunity",
}
# Handler types with no combat meaning: dispel and immunity bookkeeping,
# tooltips, radial menus, the duration countdown and non-stacking checks.
BOILERPLATE = {"DispelCheck", "ImmunityTrigger", "Tooltip", "EffectTooltip", "RadialMenuEntry",
               "ConditionAddPre", "ConditionRemove", "ConditionRemove2", "DispelCheck2",
               "GetModelScale", "D20Query", "Unused63"}
COUNTDOWNS = {"SpellModCountdownRemove", "CommonConditionCallbacks.ConditionDurationTicker",
              "ConditionDurationTicker"}
SIGNAL_BOILERPLATE = {"SIG_Teleport_Prepare", "SIG_Teleport_Reconnect", "SIG_Killed",
                      "SIG_Spell_End", "SIG_Dismiss_Spells", "SIG_Concentration_Broken",
                      "SIG_Combat_End", "SIG_Sequence", "SIG_Spell_Cast", "SIG_Action_Recipient",
                      "SIG_Remove_Concentration", "SIG_Critter_Killed", "SIG_Dismiss_Spell",
                      "SIG_Pack", "SIG_Unpack", "SIG_Update_Encumbrance", "SIG_EffectTooltip"}
# Queries a ConditionSpec answers that change what its bearer can do.
CONTROL_QUERY = re.compile(
    r"Held|Charmed|Afraid|Confused|Stunned|Helpless|Paralyzed|Nauseated|Dazed|Prone|Grappl|"
    r"Cannot|Is_Invisible|Is_Blind|Deafened|Sleeping|Unconscious|Can_Be_Dominated|Polymorphed|"
    r"Is_Ethereal|AOO|HoldingCharge|Moved|SpellInterrupted|IsFallenPaladin|Will_Save|Turned|"
    r"Commanded|Rebuked|Dominated|Has_Freedom")
COSMETIC_CALLS = {"FloatSpellLine", "Info", "Debug", "Warn", "PlayFizzle", "FloatMesFileLine",
                  "CreateAtObj", "TryGetActiveSpell", "GetConditionArg1", "GetConditionArg2",
                  "GetConditionArg3", "GetConditionArg4", "PlaySound", "Format", "End",
                  "AttachParticles", "GetSpellName", "UpdatePartyUi", "Remove", "Add"}
DISMISS = {"SpellAddDismissCondition"}


# What a ConditionAdd callback does, by the first marker found in its body.
ON_ADD = (
    ('"Temporary_Hit_Points"', "temporary hit points"),
    ('"Charmed"', "status: charmed"),
    ('"Held"', "status: held"),
    ('"Invisible"', "status: invisible"),
    ('"Sleeping"', "status: asleep"),
    ('"Grappled"', "status: grappled"),
    ('"sp-Concentrating"', "concentration duration"),
    ("AddSpellObject", "persistent area"),
    ("UpdateSpellPacket", "persistent area"),
    ("AddEvent", "persistent area"),
    ("curSeqGetTurnBasedStatus", "held touch charge"),
    ("SpellDamageFull", "damage on add"),
    ("AddFollower", "summon"),
    ("AddConditionToItem", "item condition"),
    ("ApplyModelScale", "size change"),
    ("FleeFrom", "status: fleeing"),
)


def on_add_side_effect(name):
    """None when a ConditionAdd callback only floats text or logs, else
    (tag, calls) for what it does."""
    if name in DISMISS or name == "EmptyFunction":
        return None
    cb = callback(name)
    if cb is None:
        return ("on-add side effect", "unread callback " + name)
    calls = {cb["tokens"][i] for i in range(1, len(cb["tokens"]) - 1)
             if cb["tokens"][i + 1] == "(" and re.fullmatch(r"\w+", cb["tokens"][i])}
    calls -= COSMETIC_CALLS | {"if", "while", "for", "foreach", "switch", "return", "out"}
    if not calls:
        return None
    tag = next((t for marker, t in ON_ADD if marker in cb["text"]), "on-add side effect")
    return tag, ",".join(sorted(calls))


ASSIGN = {"=", "+=", "-=", "*=", "/=", "|=", "&=", "++", "--"}


def cosmetic_callback(name):
    """True when a handler's callback body only floats text, logs or plays
    particles (sp-Shield's TakingDamage sub_100CA4A0 spawns 'sp-Shield-hit'):
    no call outside COSMETIC_CALLS and no assignment."""
    cb = callback(name)
    if cb is None:
        return False
    tokens = cb["tokens"]
    calls = {tokens[i] for i in range(1, len(tokens) - 1)
             if tokens[i + 1] == "(" and re.fullmatch(r"\w+", tokens[i])}
    calls -= {"if", "while", "for", "foreach", "switch", "return"}
    return not (calls - COSMETIC_CALLS) and not any(t in ASSIGN for t in tokens)


def handler_parts(kind, args):
    """(dispatcher type, key, callback, data args) of an AddHandler."""
    dtype = args[0].removeprefix("DispatcherType.")
    rest = args[1:]
    key = None
    if rest and rest[0].startswith("D20DispatcherKey."):
        key, rest = rest[0], rest[1:]
    cb = rest[0] if rest else ""
    return dtype, key, cb, rest[1:]


def data_int(text):
    text = text.replace(" ", "")
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", text):
        return int(text, 16)
    return None


def skill_term(cb, data, stat):
    """A bonus term of a skill or ability-check handler (SKILL_CALLBACKS), or
    a (tag, detail) gap."""
    short = cb.split(".")[-1]
    table = SKILL_CALLBACKS.get(short)
    if table is None:
        return ("unmapped skill callback", short)
    d1 = data_int(data[0]) if data else None
    d2 = data_int(data[1]) if len(data) > 1 else None
    value = table["const"] if table["value"] == "const" else d1
    return dict(stat=table.get("stat", stat), type=table["type"], source="data1", value=value,
                sign=-1 if table.get("negative") or d2 in table.get("negate", ()) else 1,
                gate=table.get("always") or table.get("gates", {}).get(d2), callback=short, line=d2)


def spec_analysis(name):
    """The engine reading of an sp-* ConditionSpec: bonus terms (stat, bonus
    type, value source, value) and the tagged parts the engine lacks."""
    spec = specs().get(name)
    if spec is None:
        raise Unsupported("missing condition", name)
    terms, gaps = [], []
    for kind, args in spec["handlers"]:
        if kind in ("Prevents", "PreventsWithSameArg1", "RemovedBy", "AddUniqueTooltip",
                    "SupportHasConditionQuery", "AddSpellCountdownStandardHook",
                    "AddAoESpellEndStandardHook", "AddSpellDismissStandardHook"):
            if kind == "AddAoESpellEndStandardHook":
                gaps.append(("persistent area", kind))
            continue
        if kind in ("AddQueryHandler", "SetQueryResult"):
            key = args[0].removeprefix("D20DispatcherKey.").strip('"')
            if CONTROL_QUERY.search(key):
                gaps.append(("status query", key))
            continue
        if kind in ("AddSignalHandler", "RemoveOnSignal"):
            key = args[0].removeprefix("D20DispatcherKey.")
            if key not in SIGNAL_BOILERPLATE:
                gaps.append(("signal handler", key))
            continue
        if kind == "AddSkillLevelHandler":
            try:
                stat = skill_ids.stat(skill_ids.opentemple(args[0].removeprefix("SkillId.")))
            except skill_ids.UnknownSkill as exc:
                gaps.append((exc.tag, args[0]))
                continue
            term = skill_term(args[1] if len(args) > 1 else "", args[2:], stat)
            (terms if isinstance(term, dict) else gaps).append(term)
            continue
        dtype, key, cb, data = handler_parts(kind, args)
        if dtype in ("SkillLevel", "AbilityCheckModifier"):
            if key is not None:
                gaps.append(("unmapped skill callback", f"{dtype} {key} {cb.split('.')[-1]}"))
                continue
            term = skill_term(cb, data, "skill.*" if dtype == "SkillLevel" else "check.*")
            (terms if isinstance(term, dict) else gaps).append(term)
            continue
        short = cb.split(".")[-1]
        if dtype == "BeginRound":
            if cb not in COUNTDOWNS:
                gaps.append(("per-round effect", short))
            continue
        if dtype == "ConditionAdd":
            effect = on_add_side_effect(short)
            if effect:
                gaps.append((effect[0], f"{short} ({effect[1]})"))
            continue
        if dtype in BOILERPLATE:
            continue
        if dtype in DISPATCH_STAT:
            table = BONUS_CALLBACKS.get(short)
            if short == "TrueStrikeAttackBonus":
                gaps.append(("bonus spent on one attack", short))
                continue
            if table is None:
                gaps.append(("unmapped bonus callback", f"{dtype} {short}"))
                continue
            d1 = data_int(data[0]) if data else None
            d2 = data_int(data[1]) if len(data) > 1 else None
            if table["stats"] != DISPATCH_STAT[dtype] and not (
                    table["stats"] == "ref" and dtype == "SaveThrowLevel"):
                gaps.append(("unmapped bonus callback", f"{dtype} {short}"))
                continue
            stat = table["stats"]
            if stat == "save" and key in SAVE_KEYS:
                stat = SAVE_KEYS[key]
            gate = table.get("always") or table.get("gates", {}).get(d2)
            source = table["value"]
            if d2 in table.get("arg3", ()):
                source = "arg3"
            if d2 in table.get("arg4", ()):
                source = "arg4"
            btype = table["type"] if table["type"] is not None else d1
            terms.append(dict(stat=stat, type=btype, source=source,
                              value=d1 if source == "data1" else None,
                              sign=-1 if d2 in table.get("negate", ()) else 1,
                              gate=gate, callback=short, line=d2))
            continue
        if dtype == "AbilityScoreLevel" and short in ABILITY_CALLBACKS:
            table = ABILITY_CALLBACKS[short]
            stat = ABILITY_STATS.get(key) if key else ABILITY_STATS.get((data or [""])[0].strip())
            line = data_int(data[-1]) if data else None
            constant = table.get("constant")
            if isinstance(constant, dict):
                constant = constant.get(stat)
            if stat is None or ("constant" in table and constant is None):
                gaps.append(("ability score modifier", short))
                continue
            source = "data1" if "constant" in table else table["source"]
            value = constant if "constant" in table else (
                data_int(data[0]) if source == "data1" and data else None)
            terms.append(dict(stat=stat, type=table["type"], source=source, value=value, sign=1,
                              gate=table.get("gates", {}).get(line), callback=short, line=line))
            continue
        if dtype == "GetDefenderConcealmentMissChance" and short in CONCEALMENT_CALLBACKS:
            d1 = data_int(data[0]) if data else None
            terms.append(dict(stat="concealment", type=19, source="data1", value=d1, sign=1,
                              gate=None, callback=short,
                              line=data_int(data[1]) if len(data) > 1 else None))
            continue
        if dtype == "GetDefenderConcealmentMissChance" and short in CONCEALMENT_GAPS:
            gaps.append((CONCEALMENT_GAPS[short], short))
            continue
        tag = DISPATCH_GAPS.get(dtype, "dispatcher " + dtype)
        if tag and not cosmetic_callback(short):
            gaps.append((tag, short))
    return dict(terms=terms, gaps=gaps, spec=spec)


def spec_digest(names):
    h = hashlib.sha256()
    for n in names:
        h.update(specs()[n]["source"].encode())
    return h.hexdigest()


# --------------------------------------------------------------------------
# Spell analysis
# --------------------------------------------------------------------------

DAMAGE_TYPES = {"Fire": "fire", "Cold": "cold", "Electricity": "electricity", "Acid": "acid",
                "Sonic": "sonic", "Force": "force",
                # Core/Systems/D20/DamageType.cs:22,25: the engine's
                # "positive" and "negative" energy kinds.
                "PositiveEnergy": "positive", "NegativeEnergy": "negative"}
SAVE_TYPES = {"reflex": "ref", "fortitude": "fort", "will": "will"}
DAMAGE_ACTIONS = {"ReflexSaveAndDamage", "DealSpellDamage", "DealReducedSpellDamage"}


def damage_kind(sym):
    text = sym[1] if sym and sym[0] == "sym" else str(sym)
    name = text.removeprefix("DamageType.")
    if name in DAMAGE_TYPES:
        return DAMAGE_TYPES[name]
    if name == "Unspecified":
        raise Unsupported("untyped damage")
    if name in ("Bludgeoning", "Piercing", "Slashing", "BloodLoss"):
        raise Unsupported("physical damage from a spell")
    raise Unsupported("damage type " + re.sub(r"(?<!^)([A-Z])", r" \1", name).casefold())


def dice_arg(args):
    found = [a for a in args if isinstance(a, tuple) and a and a[0] in ("dice", "gap")]
    if not found:
        raise Unsupported("dice not traced", str(args))
    if found[0][0] == "gap":
        raise Unsupported(found[0][1], found[0][2] if len(found[0]) > 2 else "")
    return found[0]


def kind_arg(args):
    for a in args:
        if a and a[0] == "sym" and str(a[1]).startswith("DamageType."):
            return a
    raise Unsupported("damage type not traced")


def path_has(path, label, value=None):
    return any(lab[0] == label and (value is None or v == value) for lab, v in path)


def view(actions, friendly):
    """Actions on a living target that is an ally (friendly) or an enemy."""
    out = []
    for a in actions:
        if any(lab == ("friendly",) and v != friendly for lab, v in a["path"]):
            continue
        out.append(a)
    return out


@lru_cache(maxsize=None)
def analyse(key):
    """Level-independent reading of a spell script: what it does, with which
    dice, and what it omits. Raises Unsupported for gaps."""
    info = scripts()[key]
    if info["base"] == "SummonMonsterBase":
        return summon_plan(info)
    w = walk_script(info["file"])
    omitted = list(w.notes)
    acts = [a for a in w.actions if not (
        a["name"] == "Damage" and any("1d1" in r for r in a["raw"]))]
    if w.opaque:
        raise Unsupported("script branch", w.opaque[0][0])
    names = {a["name"] for a in acts}
    if "SummonMonsters" in names or {"AddAIFollower", "CreateObject"} <= names:
        # Script-specific summons (Co8 items, monster powers, Planar Ally,
        # Spiritual Weapon's object): no SummonMonsterBase reading.
        raise Unsupported("summon outside SummonMonsterBase")
    if "AddAIFollower" in names:
        raise Unsupported("status: charmed")
    if names & {"Kill", "KillWithDeathEffect"}:
        raise Unsupported("death effect")
    if not acts:
        raise Unsupported(NO_EFFECT)
    if any(lab[0] == "alignment" for a in acts for lab, _ in a["path"]):
        # The engine gates by alignment (only / except / by_type
        # "alignments", migration/ALIGNMENT.md). Every script that branches
        # on one alignment flag (HolySmite.cs, OrdersWrath.cs, ChaosHammer.cs,
        # UnholyBlight.cs) deals DamageType.Magic, which has no engine kind,
        # and quarter damage on a neutral target's save; those are reported
        # first, before any join of the alignment arms.
        for a in acts:
            if a["name"] in DAMAGE_ACTIONS:
                damage_kind(kind_arg(a["args"]))
        if any(x[1] == script_constants()["DAMAGE_REDUCTION_QUARTER"] for a in acts
               for x in a["args"] if x[0] == "k"):
            raise Unsupported("quarter damage on a save")
        raise Unsupported("alignment branches not joined")
    kinds = []
    for a in acts:
        for lab, _ in a["path"]:
            if lab[0] == "category":
                kinds += [k for k in lab[1].split("/") if k not in kinds]
    if not kinds:
        return analyse_acts(acts, w, omitted)
    # IsMonsterCategory (ScriptExtensions.cs:1048-1058) is an exact match of
    # the creature's category; "undead/plant/ooze" is any of them (Sunburst.cs:60).
    # Each named category, and every other one, is read on its own; the
    # engine's only / except / by_type join them (compile_spell).
    # The reading before the engine had creature types: the undead branches
    # left out (listed under omitted), any other category a gap. It stands
    # when the branches cannot be joined (plan), so nothing converted before
    # is lost: Cure Light Wounds heals the caster and harms an undead target.
    kept = [a for a in acts if not any(lab[0] == "category" and "undead" in lab[1].split("/")
                                       and v for lab, v in a["path"])]
    notes = [next(lab[1] for lab, v in a["path"] if lab[0] == "category" and v).replace("/", " or ")
             + " branch" for a in acts if a not in kept]
    try:
        for a in kept:
            for lab, _ in a["path"]:
                if lab[0] == "category" and "undead" not in lab[1].split("/"):
                    raise Unsupported("creature type condition", lab[1])
        if not kept:
            raise Unsupported(NO_EFFECT)
        legacy = analyse_acts([dict(a, path=[(lab, v) for lab, v in a["path"] if lab[0] != "category"])
                               for a in kept], w, list(omitted) + notes)
    except Unsupported as exc:
        legacy = exc
    plans = []
    for kind in kinds + [None]:
        sub = [dict(a, path=[(lab, v) for lab, v in a["path"] if lab[0] != "category"])
               for a in acts
               if all((kind in lab[1].split("/")) == v for lab, v in a["path"] if lab[0] == "category")]
        try:
            plans.append((kind, analyse_acts(sub, w, list(omitted)) if sub else None))
        except Unsupported as exc:
            plans.append((kind, exc))
    return dict(kind="by_type", plans=plans, omitted=sorted(set(omitted)), legacy=legacy)


SUMMON_BASE = "Scripts/Spells/SummonMonsterBase.cs"
# SummonMonsterBase.OnSpellEffect (SummonMonsterBase.cs:29-49): the duration
# is one round per caster level (:32); one creature, the radial menu's choice
# or a random one of the spell's options (:34-40), is summoned (:44) and its
# initiative set just after the caster's (:47).
SUMMON_STEPS = (
    r"spell\.duration = 1 \* spell\.casterLevel;",
    r"var protoId = spell\.GetMenuArg\(RadialMenuParam\.MinSetting\);",
    r"spell\.SummonMonsters\(true, protoId\);",
    r"SummonMonsterTools\.SummonMonster_Rectify_Initiative\(spell, protoId\);",
)
# What a SummonMonsterBase subclass may override: its name, particles and
# radial options key (SummonMonsterI.cs:26-30).
SUMMON_OVERRIDES = {"SpellName", "ParticleSystemId", "SpellOptionsKey"}


def summon_plan(info):
    """A SummonMonsterBase spell: one creature for one round per caster
    level. A subclass overriding anything else is a gap."""
    base = read(SUMMON_BASE)
    if not all(re.search(step, base) for step in SUMMON_STEPS):
        raise Unsupported("summon", "SummonMonsterBase changed upstream")
    overrides = set(re.findall(r"\boverride\s+[\w<>]+\s+(\w+)", read(info["file"])))
    if overrides - SUMMON_OVERRIDES:
        raise Unsupported("summon", "overrides " + ", ".join(sorted(overrides - SUMMON_OVERRIDES)))
    omitted = [
        "creature initiative set just after the caster's (SummonMonsterBase.cs:47); "
        "the engine's creature arrives at the start of the caster's next turn",
    ]
    return dict(kind="summon", rounds_per_level=1, omitted=omitted)


def analyse_acts(acts, w, omitted):
    """analyse for the actions on one path of the creature type branches."""
    names = {a["name"] for a in acts}
    for a in acts:
        for lab, _ in a["path"]:
            if lab[0] in ("cond", "loop", "touch-other"):
                raise Unsupported("script loop" if lab[0] == "loop" else "script branch",
                                  " ".join(map(str, lab[1:]))[:80])
    hostile, friendly = view(acts, False), view(acts, True)
    damage = [a for a in hostile if a["name"] in DAMAGE_ACTIONS]
    if damage:
        result = damage_analysis(damage)
        extra = [a for a in hostile if a["name"] not in DAMAGE_ACTIONS]
        for a in extra:
            omitted.append(rider(a))
        result["omitted"] = sorted(set(omitted + result.get("omitted", [])))
        return result
    heals = [a for a in friendly if a["name"] in ("HealFromSpell", "Heal", "SpellHeal")]
    if heals:
        if any(a["name"] != "HealFromSpell" for a in heals):
            raise Unsupported("healing outside the spell damage system")
        dice = {repr(dice_arg(a["args"])) for a in heals}
        if len(dice) != 1:
            raise Unsupported("multiple healing amounts")
        extra = [a for a in friendly if a["name"] not in ("HealFromSpell", "HealSubdual")]
        for a in extra:
            omitted.append(rider(a))
        return dict(kind="heal", dice=dice_arg(heals[0]["args"]), omitted=sorted(set(omitted)))
    if "CreateObject" in names:
        raise Unsupported("persistent area")
    if "AddConditionToItem" in names:
        raise Unsupported("item condition")
    conds = [a for a in acts if a["name"] == "AddCondition"]
    if not conds:
        raise Unsupported("script action " + sorted(names)[0])
    buffs = [a for a in conds if not any(
        (lab[0] == "save" and v is False) or lab[0] == "touch" or lab == ("friendly",) and not v
        for lab, v in a["path"])]
    if not buffs:
        return debuff(conds)
    names = []
    for a in buffs:
        n = cond_name(a)
        if n not in names:
            names.append(n)
    others = [a for a in acts if a["name"] != "AddCondition"]
    for a in others:
        omitted.append(rider(a))
    return dict(kind="buff", conditions=[(n, next(a for a in buffs if cond_name(a) == n))
                                         for n in names],
                duration=w.env.get("spell.duration"), omitted=sorted(set(omitted)))


def cond_name(action):
    arg = action["args"][0] if action["args"] else None
    if not arg or arg[0] != "str":
        raise Unsupported("condition name not literal")
    return arg[1]


def rider(action):
    if action["name"] == "AddCondition":
        return "rider condition " + cond_name(action)
    return "rider " + action["name"]


def debuff(conds):
    name = cond_name(conds[0])
    if name not in specs():
        raise Unsupported("missing condition", name)
    a = spec_analysis(name)
    if a["gaps"] and not a["terms"]:
        raise Unsupported(a["gaps"][0][0], f"{name}: {a['gaps'][0][1]}")
    raise Unsupported("modifier on an enemy", name)


def damage_analysis(damage):
    rsad = [a for a in damage if a["name"] == "ReflexSaveAndDamage"]
    if rsad and any(path_has(a["path"], "touch") for a in damage):
        # Sunbeam, Meteor Swarm: the save-for-half damage only on a touch hit
        raise Unsupported("touch attack with a saving throw")
    if rsad:
        forms = set()
        for a in rsad:
            reduction = next((x[1] for x in a["args"] if x[0] == "sym"
                              and str(x[1]).startswith("D20SavingThrowReduction.")), None)
            forms.add((repr(dice_arg(a["args"])), kind_arg(a["args"])[1], reduction))
        if len(forms) != 1 or len(rsad) != len(damage):
            raise Unsupported("multiple damage effects")
        reduction = next(iter(forms))[2]
        if reduction == "D20SavingThrowReduction.Quarter":
            raise Unsupported("quarter damage on a save")
        return dict(kind="energy", dice=dice_arg(rsad[0]["args"]),
                    damage_type=kind_arg(rsad[0]["args"]), save="ref",
                    half=reduction == "D20SavingThrowReduction.Half")
    saves = {lab[1] for a in damage for lab, _ in a["path"] if lab[0] == "save"}
    touch = any(path_has(a["path"], "touch") for a in damage)
    if len(saves) > 1:
        raise Unsupported("multiple saving throws")
    forms = {(repr(dice_arg(a["args"])), kind_arg(a["args"])[1]) for a in damage}
    if len(forms) != 1:
        raise Unsupported("multiple damage effects")
    dice, dtype = dice_arg(damage[0]["args"]), kind_arg(damage[0]["args"])
    if touch:
        if saves:
            raise Unsupported("touch attack with a saving throw")
        if any(path_has(a["path"], "touch", False) for a in damage):
            raise Unsupported("damage on a missed touch attack")
        return dict(kind="touch", dice=dice, damage_type=dtype)
    if not saves:
        if any(a["name"] == "DealReducedSpellDamage" for a in damage):
            raise Unsupported("reduced damage without a save")
        return dict(kind="energy", dice=dice, damage_type=dtype, save=None, half=False)
    save = next(iter(saves))
    if save not in SAVE_TYPES:
        raise Unsupported("saving throw type " + save)
    saved = [a for a in damage if path_has(a["path"], "save", True)]
    failed = [a for a in damage if path_has(a["path"], "save", False)]
    if not failed or any(a["name"] != "DealSpellDamage" for a in failed):
        raise Unsupported("damage only on a successful save")
    if not saved:
        return dict(kind="energy", dice=dice, damage_type=dtype, save=SAVE_TYPES[save],
                    half=False)
    if any(a["name"] != "DealReducedSpellDamage" for a in saved):
        raise Unsupported("full damage on a successful save")
    reductions = {x[1] for a in saved for x in a["args"] if x[0] == "k"}
    if reductions != {script_constants()["DAMAGE_REDUCTION_HALF"]}:
        raise Unsupported("quarter damage on a save")
    return dict(kind="energy", dice=dice, damage_type=dtype, save=SAVE_TYPES[save], half=True)


# --------------------------------------------------------------------------
# Damage carried by a condition: Magic Missile
# --------------------------------------------------------------------------


def condition_damage(spec_name):
    """Dice and type of a ConditionSpec whose only effect is damage on add
    (MagicMissileOnAdd: ``new Dice(1, 4, 1)`` Force), else None."""
    a = spec_analysis(spec_name)
    if a["terms"] or len(a["gaps"]) != 1 or a["gaps"][0][0] != "damage on add":
        return None
    cb = callback(a["gaps"][0][1].split(" ")[0])
    tokens = cb["tokens"]
    if "SpellDamageFull" not in tokens or "SavingThrowSpell" in tokens:
        return None
    text = cb["text"]
    m = re.search(r"new Dice \( (\d+) , (\d+) , (-?\d+) \)", text)
    t = re.search(r"DamageType \. (\w+)", text)
    if not (m and t):
        return None
    immune = re.search(r"WellKnownSpells \. (\w+)", text)
    return dict(dice=("dice", k(int(m[1])), k(int(m[2])), k(int(m[3]))),
                damage_type=("sym", "DamageType." + t[1]),
                blocked_by=split_camel(immune[1]) if immune else None)


@lru_cache(maxsize=None)
def rules_override(sid):
    """Key/value lines of a vendored Data/rules/spells override, or {}."""
    for rel in upstream()["files"]:
        if rel.startswith("Data/rules/spells/") and rel.split("/")[-1].startswith(f"{sid:03d} "):
            out = {}
            for line in read(rel).splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    out.setdefault(key.strip(), value.strip())
            return out
    return {}


def max_targets(encoded, level):
    """SpellSystem.PickerArgsFromSpellEntry's decoding of a negative
    max_Target: (c + CL - offset) / (b + 1), capped."""
    n = -encoded
    offset, n = n // 10000, n % 10000
    cap, rem = n // 100, n % 100
    b, c = rem // 10, rem % 10
    count = (c + level - offset) // (b + 1)
    return min(count, cap) if cap else count


# --------------------------------------------------------------------------
# Compiling a spell at a caster level
# --------------------------------------------------------------------------


def check_contract(level, spell_level, concentration, cost):
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(spell_level) is not int or not 0 <= spell_level <= 9:
        raise ValueError("invalid effective spell level")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if not isinstance(cost, dict) or not cost or any(
            type(n) is not int or n < 1 for n in cost.values()):
        raise ValueError("explicit positive casting cost required")


def lookup(name):
    info = scripts().get(rule_key(name))
    if info is None:
        raise KeyError(f"no OpenTemple spell script {name}")
    return info


def volley(result):
    if result["kind"] == "buff" and len(result["conditions"]) == 1:
        damage = condition_damage(result["conditions"][0][0])
        if damage:
            return dict(kind="volley", omitted=result["omitted"],
                        source_conditions=result["conditions"], **damage)
    return result


def plan(name):
    """The analysis joined with its D35E rules record; raises Unsupported."""
    info = lookup(name)
    result = dict(analyse(rule_key(info["name"])))
    if result["kind"] == "by_type":
        result["plans"] = [(k, volley(p) if isinstance(p, dict) else p) for k, p in result["plans"]]
    else:
        result = volley(result)
    meta = metadata(info["name"])
    if meta is None:
        raise Unsupported(NO_METADATA, "no SRD record for " + info["name"])
    if result["kind"] == "by_type":
        # Joined at the sample cast (sample_params); a branch that does not
        # convert, or does not join, leaves the earlier reading with the
        # reason listed under omitted.
        level = max(5, 2 * int(meta["data"].get("level") or 0) - 1)
        uses_attack, uses_dc = plan_needs(result)
        try:
            by_type_effects(info, result, meta, {}, level, attack=0 if uses_attack else None,
                            dc=10 if uses_dc else None)
        except Unsupported as exc:
            legacy = result["legacy"]
            if isinstance(legacy, Unsupported):
                raise exc from None
            result = volley(dict(legacy, omitted=sorted(set(
                legacy.get("omitted", []) + ["creature type branches not joined (" + exc.tag + ")"]))))
    return info, result, meta


def compile_spell(name, level, *, spell_level, concentration, cost, attack=None, dc=None):
    """Same contract as scripts/combat_spells.compile_spell, from the vendored
    OpenTemple script. Raises Unsupported with a primitive tag for gaps."""
    info, p, meta = plan(name)
    check_contract(level, spell_level, concentration, cost)
    rule = d35e_import.casting_rule(meta["data"], cost)
    if p["kind"] == "by_type":
        effects, scope, rounds, used_specs, omitted = by_type_effects(
            info, p, meta, rule, level, attack=attack, dc=dc)
    else:
        effects, scope, rounds, used_specs, omitted = encode(info, p, meta, rule, level,
                                                             attack=attack, dc=dc)
    rule["effects"] = effects
    receipt = dict(
        name=info["name"],
        level=level,
        rounds=rounds,
        source=SOURCE + info["file"] + "@" + upstream()["commit"][:12],
        sha256=script_digest(info, used_specs),
        activation="spell",
        spell_level=spell_level,
        concentration=concentration,
        scope=scope,
        spell_id=info["id"],
        rules=dict(source=d35e_import.SOURCE + "spells.db@" + d35e_import.upstream()["commit"][:12],
                   name=meta["name"], sha256=d35e_import.record_digest(meta)),
    )
    if used_specs:
        receipt["conditions"] = [f"{n} ({specs()[n]['file']}:{specs()[n]['line']})"
                                 for n in used_specs]
    if omitted:
        receipt["omitted"] = sorted(set(omitted))
    return rule, receipt


# Keys an area carries that a by_type branch, which replaces the effect on one
# target already chosen, does not (abilities.validate_type_filters).
PLACEMENT = ("radius", "center", "secondary", "limit")


def plan_needs(p):
    """(uses an attack bonus, uses a save DC) of one analysis."""
    if p["kind"] == "by_type":
        parts = [plan_needs(x) for _, x in p["plans"] if isinstance(x, dict)]
        return any(a for a, _ in parts), any(d for _, d in parts)
    return p["kind"] == "touch", p["kind"] == "energy" and bool(p["save"])


def by_type_effects(info, p, meta, rule, level, *, attack, dc):
    """One effect joining the creature type branches: the branch for every
    other type is the effect, a named type that does nothing is ``except``,
    one that does something else is a ``by_type`` replacement; with nothing
    for other types, ``only`` the named types are affected."""
    uses_attack, uses_dc = plan_needs(p)
    if attack is not None and not uses_attack:
        raise ValueError("this spell does not use an attack bonus")
    if dc is not None and not uses_dc:
        raise ValueError("this spell does not accept a save DC")
    out, omitted, used = {}, list(p["omitted"]), []
    rounds, scope, extras = 0, None, {}
    for kind, sub in p["plans"]:
        if isinstance(sub, Unsupported):
            raise sub
        if sub is None:
            out[kind] = []
            continue
        local = {}
        a, d = plan_needs(sub)
        effects, sc, r, specs_, om = encode(info, sub, meta, local, level,
                                            attack=attack if a else None, dc=dc if d else None)
        out[kind] = effects
        used += [n for n in specs_ if n not in used]
        omitted += om
        rounds = max(rounds, r)
        extras[kind] = (local, sc)
    base = out[None]
    names = [k for k, _ in p["plans"] if k is not None]
    branches, excluded = [], []
    for kind in names:
        if out[kind] == base:
            continue
        if not out[kind]:
            excluded.append(kind)
        else:
            branches.append((kind, out[kind]))
    for effects in [base] + [e for _, e in branches]:
        if len(effects) > 1:
            raise Unsupported("several effects under a creature type branch")
    if base:
        effect = dict(base[0])
        local, scope = extras[None]
        if excluded:
            effect["except"] = dict(types=sorted(set(excluded)))
    else:
        if not branches:
            raise Unsupported(NO_EFFECT)
        first, effects = branches.pop(0)
        effect = dict(effects[0])
        local, scope = extras[first]
        effect["only"] = dict(types=sorted({first} | {k for k, _ in branches}))
        branches = [(k, e) for k, e in branches if e[0] != effects[0]]
    alts = []
    for kind, effects in branches:
        alt = dict(effects[0])
        if (alt["op"] == "profile") != (effect["op"] == "profile") or (
                alt.get("target") != effect.get("target")):
            raise Unsupported("creature type branch between unlike effects", kind)
        if "cone" in effect:
            raise Unsupported("creature type branch on a cone")
        for k in PLACEMENT:
            alt.pop(k, None)
        alts.append(dict(types=[kind], effect=alt))
    if alts:
        effect["by_type"] = alts
    rule.update(local)
    return [effect], scope + " (by creature type)", rounds, used, omitted


def encode(info, p, meta, rule, level, *, attack, dc):
    """Effects for one analysis: (effects, scope, rounds, condition specs
    used, omitted)."""
    data = meta["data"]
    template = data.get("measureTemplate") or {}
    shape, size = template.get("type") or "", template.get("size")
    reach = d35e_import.spell_range(data, level)
    sr = bool(data.get("sr"))
    rounds = 0
    used_specs = []
    omitted = list(p.get("omitted", []))
    kind = p["kind"]
    if kind != "touch" and attack is not None:
        raise ValueError("this spell does not use an attack bonus")
    if kind == "summon":
        if dc is not None:
            raise ValueError("this spell does not accept a save DC")
        if not rule.get("full_round"):
            raise Unsupported("summon casting time", str(data["activation"]))
        if not any((data.get("components") or {}).get(c)
                   for c in ("verbal", "somatic", "material", "focus", "divineFocus")):
            # The joined D35E records of Summon Monster II-IX
            # (packs/spells.db:577-584) leave every component blank.
            raise Unsupported("source: joined rules record lists no components")
        rounds = p["rounds_per_level"] * level
        return ([dict(op="summon", duration=rounds)], "one creature the encounter declares",
                rounds, [], omitted)
    if kind == "energy":
        effect = dict(op="energy", value=dice_text(p["dice"], level),
                      kind=damage_kind(p["damage_type"]), target="other")
        if sr:
            effect.update(sr=True, cl=level)
        if p["save"]:
            if dc is None:
                raise ValueError("saving throw spell requires an explicit save DC")
            effect.update(save=p["save"], dc=dc)
            if p["half"]:
                effect["half"] = True
        elif dc is not None:
            raise ValueError("this spell does not accept a save DC")
        rule["needs_sight"] = True
        if shape == "cone":
            effect["cone"] = int(size)
            scope = "visible aim anchor, three-dimensional cone"
        elif shape == "circle":
            if reach is None:
                effect["radius"] = int(size)
                scope = "burst centred on the caster"
            else:
                effect.update(radius=int(size), center="other", max_range=reach)
                scope = "burst centred on a visible enemy in range"
        elif shape:
            raise Unsupported("area template " + shape)
        elif reach is None:
            raise Unsupported("touch spell with a save and no attack roll")
        else:
            effect["max_range"] = reach
            scope = "single visible enemy in range"
        effects = [effect]
    elif kind == "touch":
        if dc is not None:
            raise ValueError("this spell does not accept a save DC")
        if type(attack) is not int:
            raise ValueError("explicit touch attack bonus required")
        if shape:
            raise Unsupported("attack roll with an area")
        dice = dice_text(p["dice"], level)
        if not isinstance(dice, str):
            raise Unsupported("flat touch damage")
        effect = dict(op="profile", accuracy=attack, dice=dice,
                      damage_kind=damage_kind(p["damage_type"]), touch=True, fury=False)
        if reach is not None:
            effect.update(ranged=True, max_range=reach, shoot_into_melee=True)
            if sr:
                effect["ray_cl"] = level
            scope = "single enemy ranged touch"
        else:
            if sr:
                raise Unsupported("spell resistance on a melee touch attack")
            scope = "single enemy melee touch"
        effects = [effect]
    elif kind == "volley":
        if dc is not None:
            raise ValueError("this spell does not accept a save DC")
        encoded = rules_override(info["id"]).get("max_Target")
        if encoded is None or not encoded.lstrip("-").isdigit():
            raise Unsupported("source: missile count only in rules data")
        encoded = int(encoded)
        packets = max_targets(encoded, level) if encoded <= 0 else encoded
        if reach is None:
            raise Unsupported("touch spell without an attack roll")
        effect = dict(op="energy", value=dice_text(p["dice"], level), packets=packets,
                      max_range=reach, target="other", kind=damage_kind(p["damage_type"]))
        if sr:
            effect.update(cl=level, sr=True)
        if p.get("blocked_by"):
            effect["condition"] = rule_key(info["name"])
        rule["needs_sight"] = True
        scope = "all missiles to one visible enemy"
        effects = [effect]
        used_specs = [n for n, _ in p["source_conditions"]]
    elif kind == "heal":
        if dc is not None:
            raise ValueError("this spell does not accept a save DC")
        if shape:
            raise Unsupported("area healing of allies")
        if data["range"]["units"] not in ("touch", "personal"):
            raise Unsupported("ranged healing of allies")
        effects = [dict(op="heal", value=dice_text(p["dice"], level))]
        rule["living_self"] = True
        scope = "willing living caster only"
    else:
        if dc is not None:
            raise ValueError("a buff spell takes no attack bonus or save DC")
        duration = p["duration"]
        if duration is None or gap_of(duration) or not is_int(duration):
            raise Unsupported("buff duration not traced", str(duration))
        rounds = ival(duration, level)
        effects, more, used_specs = buff_effects(p["conditions"], level, max(rounds, 1))
        if data["range"]["units"] not in ("personal", "touch"):
            raise Unsupported("buff on an ally at range")
        if shape:
            raise Unsupported("area buff of allies")
        if rounds < 1:
            raise Unsupported("instantaneous buff")
        omitted += more
        scope = "caster only (touch buffs applied to the caster)"
    return effects, scope, rounds, used_specs, omitted


def script_digest(info, spec_names=()):
    h = hashlib.sha256(read(info["file"]).encode())
    if spec_names:
        h.update(spec_digest(spec_names).encode())
    return h.hexdigest()


def cond_value(term, action, level, env_args=None):
    """The value of one bonus term for a condition added with ``action``."""
    if term["source"] == "data1":
        value = term["value"]
        if value is None:
            raise Unsupported("bonus value not a constant")
        return value
    index = {"arg2": 2, "arg3": 3, "arg4": 4}[term["source"]]
    args = action["args"]
    if index >= len(args):
        raise Unsupported("condition argument missing", term["source"])
    arg = args[index]
    if gap_of(arg):
        raise Unsupported(arg[1], arg[2] if len(arg) > 2 else "")
    if not is_int(arg):
        raise Unsupported("condition argument not traced", action["raw"][index])
    return ival(arg, level)


def mod_terms(spec_name, action, level):
    """Engine (stat -> value, bonus types) for one condition, plus omissions."""
    a = spec_analysis(spec_name)
    omitted = [f"{tag} ({spec_name})" for tag, _ in a["gaps"]]
    per = {}
    for term in a["terms"]:
        if term["gate"] == CALM:
            # A conditional modifier: OpenTemple drops it while the bearer is
            # under Calm Emotions, which no engine effect applies.
            omitted.append(f"{CALM}: not modelled ({spec_name})")
        elif term["gate"]:
            omitted.append(f"{term['gate']} ({spec_name})")
            continue
        if term["type"] not in BONUS_TYPES:
            omitted.append(f"unknown bonus type {term['type']} ({spec_name})")
            continue
        value = term["sign"] * cond_value(term, action, level)
        for stat in ENGINE_STATS.get(term["stat"], [term["stat"]]):
            per.setdefault(stat, []).append((term["type"], value))
    stats = {}
    for stat, items in per.items():
        # same-type bonuses do not stack (BonusList.cs): the best of each
        # type, except types 0 (untyped), 8 (dodge) and 21 (circumstance)
        best = {}
        total = 0
        for btype, value in items:
            if btype in STACKING:
                total += value
            elif btype not in best or abs(value) > abs(best[btype]):
                best[btype] = value
        total += sum(best.values())
        stats[stat] = (total, sorted({BONUS_TYPES[t] for t, _ in items}))
    return stats, omitted, a


def engine_order(stats):
    """Engine stats in effect order: the combat stats, the ability scores,
    then skills and checks."""
    fixed = ("accuracy", "bonus", "ac", "fort", "ref", "will", "str", "dex", "con", "int", "wis", "cha",
             "concealment")
    return [s for s in fixed if s in stats] + sorted(s for s in stats if s.startswith(("skill.", "check.")))


def buff_effects(conditions, level, rounds):
    effects, omitted, used = [], [], []
    for spec_name, action in conditions:
        if spec_name not in specs():
            raise Unsupported("missing condition", spec_name)
        stats, more, a = mod_terms(spec_name, action, level)
        used.append(spec_name)
        if not stats:
            tag = a["gaps"][0] if a["gaps"] else ("source: no combat handler", spec_name)
            if not a["gaps"] and more:
                raise Unsupported(more[0].split(" (")[0], spec_name)
            raise Unsupported(tag[0], f"{spec_name}: {tag[1]}")
        omitted += more
        group = "opentemple." + rule_key(spec_name.removeprefix("sp-"))
        for stat in engine_order(stats):
            if stats[stat][0]:
                effects.append(dict(op="mod", stat=stat, value=stats[stat][0],
                                    group=f"{group}.{stat}", until="end", turns=rounds))
    if not effects:
        raise Unsupported("bonus of zero")
    return effects, omitted, used


def sample_params(name, level=None):
    """Representative cast parameters, as d35e_import.sample_params."""
    info, p, meta = plan(name)
    spell_level = int(meta["data"].get("level") or 0)
    level = level or max(5, 2 * spell_level - 1)
    params = dict(level=level, spell_level=spell_level, concentration=level + 3,
                  cost={"slot1": 1})
    uses_attack, uses_dc = plan_needs(p)
    if uses_attack:
        params["attack"] = level // 2 + 2
    if uses_dc:
        params["dc"] = 13 + spell_level
    return params


def convert_spells(level=None):
    """Every OpenTemple spell script: converted, partial (converted with
    ``omitted`` parts), or tagged with its gap."""
    if __package__:
        from .abilities import validate_effect
    else:
        from abilities import validate_effect
    out = []
    for key, info in sorted(scripts().items(), key=lambda kv: kv[1]["id"]):
        name = info["name"]
        meta = metadata(name)
        base = dict(name=name, id=info["id"], rules=meta["name"] if meta else None)
        try:
            params = sample_params(name, level)
            rule, receipt = compile_spell(name, **params)
            for e in rule["effects"]:
                validate_effect(e, {"slot1"})
            status = "partial" if receipt.get("omitted") else "converted"
            out.append(dict(base, status=status, kind="spell", params=params, rule=rule,
                            receipt=receipt))
        except Unsupported as exc:
            out.append(dict(base, status="unsupported", tag=exc.tag, detail=exc.detail))
    return out


# --------------------------------------------------------------------------
# ConditionSpecs as modifiers
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def condition_sources():
    """For each sp-* condition, the first spell script (by id) that adds it."""
    out = {}
    for key, info in sorted(scripts().items(), key=lambda kv: kv[1]["id"]):
        try:
            w = walk_script(info["file"])
        except ValueError:
            continue
        for a in w.actions:
            if a["name"] == "AddCondition" and a["args"] and a["args"][0][0] == "str":
                out.setdefault(a["args"][0][1], (info, a))
    return out


def compile_condition(name, *, level=1):
    """An ``initial`` rule holding an sp-* ConditionSpec's bonuses as
    encounter-long modifiers, its condition arguments taken from the spell
    script that adds it, at caster level ``level``."""
    if name not in specs():
        raise KeyError("no OpenTemple condition " + name)
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    a = spec_analysis(name)
    if not a["terms"]:
        if a["gaps"]:
            raise Unsupported(a["gaps"][0][0], f"{name}: {a['gaps'][0][1]}")
        raise Unsupported("source: no combat handler")
    source = condition_sources().get(name)
    needs_args = any(t["source"] != "data1" and t["gate"] in (None, CALM) for t in a["terms"])
    if needs_args and source is None:
        raise Unsupported("source: no script supplies the condition arguments")
    action = source[1] if source else dict(args=[], raw=[])
    stats, omitted, _ = mod_terms(name, action, level)
    if not stats:
        raise Unsupported(omitted[0].split(" (")[0] if omitted else "bonus of zero", name)
    group = "opentemple." + rule_key(name.removeprefix("sp-"))
    effects = [dict(op="mod", stat=stat, value=stats[stat][0], group=f"{group}.{stat}",
                    until="encounter")
               for stat in engine_order(stats) if stats[stat][0]]
    if not effects:
        raise Unsupported("bonus of zero")
    spec = specs()[name]
    receipt = dict(
        name=name,
        level=level,
        rounds=0,
        source=f"{SOURCE}{spec['file']}:{spec['line']}@" + upstream()["commit"][:12],
        sha256=spec_digest([name]),
        activation="active buff",
        scope="modifiers for the whole encounter",
        bonus_types={stat: v[1] for stat, v in stats.items()},
    )
    if source and needs_args:
        receipt["arguments"] = SOURCE + source[0]["file"]
    if omitted:
        receipt["omitted"] = sorted(set(omitted))
    return dict(time="initial", effects=effects), receipt


def convert_conditions(level=5):
    if __package__:
        from .abilities import validate_effect
    else:
        from abilities import validate_effect
    out = []
    for name in sorted(specs(), key=lambda n: specs()[n]["line"]):
        try:
            rule, receipt = compile_condition(name, level=level)
            for e in rule["effects"]:
                validate_effect(e, set())
            status = "partial" if receipt.get("omitted") else "converted"
            out.append(dict(name=name, status=status, kind="modifier",
                            params=dict(level=level), rule=rule, receipt=receipt))
        except Unsupported as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail))
    return out


def compile_entry(name, **params):
    """A sheet's {"opentemple": name, "params": ...} request: a spell script
    by spell name, or an sp-* condition by its condition name. Returns the
    rule, its receipt and the casting record for spells."""
    if name.startswith("sp-"):
        rule, receipt = compile_condition(name, **params)
        return rule, receipt, None
    rule, receipt = compile_spell(name, **params)
    return rule, receipt, dict(level=receipt["spell_level"],
                               concentration=receipt["concentration"])


CONVERTERS = {"spells": convert_spells, "conditions": convert_conditions}


# --------------------------------------------------------------------------
# Cross-check against the existing adapters
# --------------------------------------------------------------------------

CROSS_CHECK = ("Fireball", "Burning Hands", "Cure Light Wounds", "Magic Missile", "Ray of Frost",
               "Cone of Cold")
CROSS_LEVELS = (3, 9, 17)
# Fields OpenTemple's script decides (dice, damage type, save and its
# reduction, delivery). Range, area size and spell resistance come from the
# D35E record joined by name, so they agree with D35E by construction and are
# compared only with combat_spells.
OWN_FIELDS = ("op", "value", "kind", "save", "half", "dice", "damage_kind", "touch", "ranged",
              "packets")
JOINED_FIELDS = ("cone", "radius", "center", "max_range", "sr", "cl", "ray_cl")


def npc_cone(name):
    """The cone length the script's NPC-AI branch passes to ObjList.ListCone."""
    text = read(lookup(name)["file"])
    m = re.search(r"var range = (\d+);\s*var target_list = ObjList\.ListCone\([^,]+, [^,]+, "
                  r"range, (-?\d+), (\d+)\)", text)
    return (int(m[1]), int(m[3])) if m else None


def cross_check():
    """Field disagreements between this conversion, the D35E conversion and
    scripts/combat_spells for the spells all three cover. Findings, not
    verdicts: none of the three is taken as right."""
    if __package__:
        from . import combat_spells
    else:
        import combat_spells
    findings = []
    for name in CROSS_CHECK:
        meta = metadata(name)
        for level in CROSS_LEVELS:
            params = dict(level=level, spell_level=int(meta["data"]["level"]),
                          concentration=level + 3, cost={"slot1": 1})
            ours_kind = plan(name)[1]["kind"]
            if ours_kind == "touch":
                params["attack"] = 5
            if ours_kind == "energy" and plan(name)[1]["save"]:
                params["dc"] = 15
            ours = compile_spell(name, **params)[0]["effects"][0]
            others = {}
            try:
                others["D35E"] = d35e_import.compile_spell(name, **params)[0]["effects"][0]
            except Unsupported as exc:
                findings.append(f"{name} CL{level}: D35E refuses ({exc.tag}); OpenTemple converts")
            if name in combat_spells.SUPPORTED:
                theirs = dict(params)
                if name not in combat_spells.CONES:
                    theirs.pop("dc", None)
                others["combat_spells"] = combat_spells.compile_spell(name, **theirs)[0][
                    "effects"][0]
            for source, effect in others.items():
                fields = OWN_FIELDS + (JOINED_FIELDS if source == "combat_spells" else ())
                for key in fields:
                    if ours.get(key) != effect.get(key):
                        findings.append(f"{name} CL{level} {key}: OpenTemple {ours.get(key)!r}, "
                                        f"{source} {effect.get(key)!r}")
        cone = npc_cone(name)
        if cone:
            effect = compile_spell(name, **sample_params(name))[0]["effects"][0]
            if effect.get("cone") != cone[0]:
                findings.append(f"{name}: OpenTemple's NPC branch lists a {cone[0]} ft cone, the "
                                f"converted cone (D35E template) is {effect.get('cone')} ft")
            if cone[1] > 90:
                findings.append(f"{name}: OpenTemple's NPC branch sweeps a {cone[1]} degree arc, "
                                f"wider than a 90 degree cone")
    return findings


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def summary(results):
    tags = Counter(r["tag"] for r in results if r["status"] == "unsupported")
    return dict(
        total=len(results),
        converted=sum(r["status"] == "converted" for r in results),
        partial=sum(r["status"] == "partial" for r in results),
        failures=dict(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))),
    )


def omission_tag(text):
    return re.sub(r" \([^)]*\)$", "", text)


def markdown(all_results):
    """Generated tables for migration/OPENTEMPLE_IMPORT.md."""
    lines = ["| Source | Entries | Converted | Partial | Source gap | Engine gap |",
             "|---|---:|---:|---:|---:|---:|"]
    engine, examples = Counter(), {}
    omitted, omitted_examples = Counter(), {}
    for pack_name, results in all_results.items():
        s = summary(results)
        source = sum(n for t, n in s["failures"].items() if t.startswith("source:"))
        gap = s["total"] - s["converted"] - s["partial"] - source
        lines.append(f"| {pack_name} | {s['total']} | {s['converted']} | {s['partial']} | "
                     f"{source} | {gap} |")
        for r in results:
            if r["status"] == "unsupported" and not r["tag"].startswith("source:"):
                engine[r["tag"]] += 1
                examples.setdefault(r["tag"], []).append(r["name"])
            for o in sorted({omission_tag(x) for x in r.get("receipt", {}).get("omitted", [])}):
                omitted[o] += 1
                omitted_examples.setdefault(o, []).append(r["name"])
    lines += ["", "| Rank | Missing primitive | Entries blocked | Examples |",
              "|---:|---|---:|---|"]
    for n, (tag, count) in enumerate(sorted(engine.items(), key=lambda kv: (-kv[1], kv[0])), 1):
        lines.append(f"| {n} | {tag} | {count} | {'; '.join(sorted(examples[tag])[:4])} |")
    lines += ["", "Parts left out of partial conversions (each entry counted once per part, "
              "listed in its receipt's `omitted`):", "",
              "| Rank | Omitted part | Entries | Examples |", "|---:|---|---:|---|"]
    for n, (tag, count) in enumerate(sorted(omitted.items(), key=lambda kv: (-kv[1], kv[0])), 1):
        lines.append(f"| {n} | {tag} | {count} | "
                     f"{'; '.join(sorted(omitted_examples[tag])[:4])} |")
    sources = Counter()
    for results in all_results.values():
        for r in results:
            if r["status"] == "unsupported" and r["tag"].startswith("source:"):
                sources[r["tag"]] += 1
    lines += ["", "| Source gap | Entries |", "|---|---:|"]
    for tag, count in sorted(sources.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {tag.removeprefix('source: ')} | {count} |")
    spells = all_results.get("spells", [])
    if spells:
        joined = sum(1 for r in spells if r["rules"])
        lines += ["", f"Spell scripts joined by name to a D35E rules record: {joined} of "
                  f"{len(spells)}; {len(spells) - joined} have none."]
    lines += ["", "Cross-check with the D35E conversion and scripts/combat_spells "
              f"(caster levels {', '.join(map(str, CROSS_LEVELS))}):", ""]
    lines += [f"- {f}" for f in cross_check()] or ["- no disagreement"]
    for pack_name, results in all_results.items():
        for status in ("converted", "partial"):
            names = sorted(r["name"] for r in results if r["status"] == status)
            lines += ["", f"{status.capitalize()} {pack_name}: " + (", ".join(names) or "none")
                      + "."]
    return chr(10).join(lines)


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", choices=sorted(CONVERTERS))
    parser.add_argument("--json", action="store_true", help="every entry's result")
    parser.add_argument("--markdown", action="store_true", help="tables for OPENTEMPLE_IMPORT.md")
    args = parser.parse_args()
    names = [args.pack] if args.pack else sorted(CONVERTERS)
    results = {name: CONVERTERS[name]() for name in names}
    if args.json:
        print(json.dumps(results, indent=1, default=str))
    elif args.markdown:
        print(markdown(results))
    else:
        print(json.dumps({name: summary(r) for name, r in results.items()}, indent=2))


if __name__ == "__main__":
    main()
