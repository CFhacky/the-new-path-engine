"""Deterministic import of the vendored Foundry D35E packs into engine rules.

vendor/d35e holds the D35E system's packs/*.db (NeDB JSON lines) at the
pinned upstream commit in vendor/d35e/UPSTREAM.json. This module reads those
records and maps their structured fields (roll formulas, damage parts, save
text, measured templates, range units, durations, buff ``changes``) onto the
engine's existing effect operations in scripts/abilities.py. No prose is
interpreted: an entry whose effect lives only in its description is reported
as such, and an entry whose structured effect has no engine operation is
reported with the missing primitive.

Usage:
    python scripts/d35e_import.py [--pack spells] [--json]
"""

import argparse
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

try:
    from . import pcgen_lst, skill_check as skills
    from .importers import _alignment as alignments
except ImportError:
    import pcgen_lst
    import skill_check as skills
    sys.path.append(str(Path(__file__).resolve().parent / "importers"))
    import _alignment as alignments

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "d35e-community"
SOURCE = "vendor/d35e-community/packs/"
PACKS = VENDOR / "packs"


class Unsupported(ValueError):
    """A structured D35E field with no engine primitive. ``tag`` names it."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


# Entries whose effect is only in prose. Not an engine gap: the source has no
# structured payload to convert.
PROSE = "source: effect only in description"


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


@lru_cache(maxsize=None)
def pack(name):
    """The pack's records, verified against the pinned upstream digest."""
    meta = upstream()["packs"][name + ".db"]
    path = PACKS / meta["stored"]
    data = path.read_bytes()
    if path.suffix == ".gz":
        data = gzip.decompress(data)
    if hashlib.sha256(data).hexdigest() != meta["sha256"]:
        raise ValueError("vendored pack changed: " + name)
    rows = [json.loads(line) for line in data.decode("utf8").splitlines() if line.strip()]
    return tuple(rows)


def record_digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# --------------------------------------------------------------------------
# Roll formulas
# --------------------------------------------------------------------------
#
# D35E roll formulas are Foundry roll strings with @-variables and Math
# functions: "(min(10, @cl))d6", "4d8+min(20,@cl)", "(@cl*2)d6",
# "1d8+(min(@cl, 5))*@critMult". A value is a dice pool: {sides: count} plus
# a constant. Dice may be added and scaled by constants; any other operation on
# dice is refused.

TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|(@?[A-Za-z_][A-Za-z_0-9.]*)|(\*\*|[-+*/(),d]))")
FUNCTIONS = {
    "min": min,
    "max": max,
    "floor": lambda x: int(x // 1),
    "ceil": lambda x: -int(-x // 1),
    "round": lambda x: int(x + 0.5),
    "abs": abs,
    "sizeRoll": None,
    "sizeNaturalRoll": None,
}


class FormulaError(ValueError):
    pass


# D35E module/config.js D35E.sizeDie and module/lib.js sizeDie/sizeNaturalDie
# at the pinned commit, ported for size-scaled weapon and natural damage.
SIZE_DIE = ["1", "1d2", "1d3", "1d4", "1d6", "1d8", "1d10", "2d6", "2d8", "3d6", "3d8", "4d6",
            "4d8", "6d6", "6d8", "8d6", "8d8", "12d6", "12d8", "16d6", "16d8"]
SIZE_ORDER = ["fine", "dim", "tiny", "sm", "med", "lg", "huge", "grg", "col"]
NATURAL_DAMAGE = [
    ["0", "1", "1", "1d3", "1d4", "1d6", "1d8", "2d6", "2d8"],
    ["1", "1d2", "1d3", "1d4", "1d6", "1d8", "2d6", "2d8", "4d6"],
    ["0", "1", "1d2", "1d3", "1d4", "1d6", "1d8", "2d6", "2d8"],
    ["0", "1", "1d2", "1d4", "1d6", "1d8", "2d6", "2d8", "4d6"],
]


def _target_size(offset):
    return max(0, min(len(SIZE_ORDER) - 1, SIZE_ORDER.index("med") + int(offset)))


def size_die(count, sides, offset):
    """lib.js sizeDie for a numeric @size (offset from Medium), crit 1."""
    target = _target_size(offset)
    chart = list(SIZE_DIE)
    medium = f"{count}d{sides}"
    if medium not in chart:
        top = count * sides
        chart = [medium if re.fullmatch(r"\d+d\d+", d) and
                 int(d.split("d")[0]) * int(d.split("d")[1]) == top else d for d in chart]
    if medium not in chart:
        return medium
    index = chart.index(medium)
    d6 = chart.index("1d6")
    d8 = chart.index("1d8") if "1d8" in chart else chart.index("2d4")
    size = 4
    while size > target:
        index -= 1 if (size <= 4 or index <= d8) else 2
        size -= 1
    while size < target:
        index += 1 if (size <= 3 or index <= d6) else 2
        size += 1
    return chart[max(0, min(len(chart) - 1, index))]


def size_natural_die(block, offset):
    return NATURAL_DAMAGE[int(block)][_target_size(offset) + 1]


def _dice_pool(text):
    if re.fullmatch(r"\d+", text):
        return int(text)
    n, s = text.split("d")
    return ("dice", int(s), int(n))


def tokens(text):
    out, pos = [], 0
    text = text.strip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise FormulaError("cannot read formula at " + repr(text[pos:]))
        pos = m.end()
        number, name, sym = m.groups()
        if number is not None:
            out.append(("num", float(number) if "." in number else int(number)))
        elif name is not None:
            # "2d6" lexes as number 2 then name "d6": split the dice letter.
            if re.fullmatch(r"d\d+", name) and out and out[-1][0] in ("num", ")"):
                out += [("d", "d"), ("num", int(name[1:]))]
            elif name == "d":
                out.append(("d", "d"))
            else:
                out.append(("name", name))
        else:
            out.append((sym if sym in "(),d" else "op", sym))
    return out


class Pool:
    """Dice and a constant: {sides: count}, const."""

    __slots__ = ("dice", "const")

    def __init__(self, const=0, dice=None):
        self.dice = dict(dice or {})
        self.const = const

    def scalar(self):
        if self.dice:
            raise FormulaError("dice used as a number")
        return self.const

    def __add__(self, o):
        dice = dict(self.dice)
        for s, n in o.dice.items():
            dice[s] = dice.get(s, 0) + n
        return Pool(self.const + o.const, {s: n for s, n in dice.items() if n})

    def scale(self, k):
        if k != int(k):
            raise FormulaError("fractional dice multiplier")
        return Pool(self.const * k, {s: n * int(k) for s, n in self.dice.items()})

    def engine(self):
        """The engine's dice grammar: an int, or NdS with an optional +K."""
        const = self.const
        if const != int(const):
            raise FormulaError("fractional constant")
        const = int(const)
        if not self.dice:
            return const
        if len(self.dice) > 1:
            raise Unsupported("mixed dice pool", repr(self.dice))
        (sides, count), = self.dice.items()
        if count < 1:
            raise FormulaError("no dice")
        if count > 99 or sides > 9999:
            raise FormulaError("dice outside the engine grammar")
        text = f"{count}d{sides}"
        if const:
            text += f"{const:+d}"
        return text


class Parser:
    def __init__(self, text, env):
        self.toks = tokens(text)
        self.i = 0
        self.env = env

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self, kind=None, value=None):
        tok = self.peek()
        if tok[0] is None or (kind and tok[0] != kind) or (value and tok[1] != value):
            raise FormulaError(f"expected {value or kind}, found {tok[1]!r}")
        self.i += 1
        return tok

    def parse(self):
        value = self.expr()
        if self.i != len(self.toks):
            raise FormulaError("trailing input " + repr(self.peek()[1]))
        return value

    def expr(self):
        value = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            rhs = self.term()
            value = value + (rhs if op == "+" else rhs.scale(-1))
        return value

    def term(self):
        value = self.dice()
        while self.peek() in (("op", "*"), ("op", "/")):
            op = self.take()[1]
            rhs = self.dice()
            if op == "*":
                if value.dice and rhs.dice:
                    raise FormulaError("dice times dice")
                value = value.scale(rhs.scalar()) if not rhs.dice else rhs.scale(value.scalar())
            else:
                value = Pool(value.scalar() / rhs.scalar())
        return value

    def dice(self):
        value = self.unary()
        while self.peek()[0] == "d":
            self.take("d")
            sides = self.unary().scalar()
            count = value.scalar()
            if count != int(count) or sides != int(sides) or sides < 1:
                raise FormulaError("invalid dice")
            # A negative count ("-1d6" lexes as unary minus on the count) is a
            # subtracted die, kept as such so it is never read as zero.
            value = Pool(0, {int(sides): int(count)}) if count else Pool(0)
        return value

    def unary(self):
        if self.peek() == ("op", "-"):
            self.take()
            return self.unary().scale(-1)
        if self.peek() == ("op", "+"):
            self.take()
        return self.atom()

    def atom(self):
        kind, value = self.peek()
        if kind == "num":
            self.take()
            return Pool(value)
        if kind == "(":
            self.take()
            inner = self.expr()
            self.take(")")
            return inner
        if kind == "d":  # "d6" alone means 1d6
            self.take()
            return Pool(0, {int(self.unary().scalar()): 1})
        if kind == "name":
            self.take()
            name = value
            if self.peek()[0] == "(":
                fn = name.split(".")[-1]
                if name.startswith("@") or fn not in FUNCTIONS:
                    raise FormulaError("unknown function " + name)
                self.take("(")
                args = [self.expr().scalar()]
                while self.peek()[0] == ",":
                    self.take(",")
                    args.append(self.expr().scalar())
                self.take(")")
                if fn in ("sizeRoll", "sizeNaturalRoll"):
                    if args[-1] != 1:
                        raise FormulaError("critical multiplier inside a size roll")
                    die = (size_die(int(args[0]), int(args[1]), args[2]) if fn == "sizeRoll"
                           else size_natural_die(args[0], args[1]))
                    rolled = _dice_pool(die)
                    if isinstance(rolled, int):
                        return Pool(rolled)
                    return Pool(0, {rolled[1]: rolled[2]})
                return Pool(FUNCTIONS[fn](*args))
            key = name.lstrip("@")
            if key not in self.env:
                raise Unsupported("formula variable @" + key)
            return Pool(self.env[key])
        raise FormulaError("unexpected " + repr(value))


def evaluate(text, env):
    """A D35E roll formula as engine dice text or an int."""
    return Parser(str(text), env).parse().engine()


def environment(level, *, spell_level=0, extra=None):
    """Values a cast supplies. ``critMult`` is 1 on an ordinary hit; the
    critical multiplier is applied by the engine's own critical resolution."""
    env = {"cl": level, "sl": spell_level, "critMult": 1, "item.level": level}
    env.update(extra or {})
    return env


# --------------------------------------------------------------------------
# Spell fields
# --------------------------------------------------------------------------

ENERGY = {"acid", "cold", "electricity", "fire", "force", "sonic"}
SAVE = re.compile(r"^\s*(Fortitude|Reflex|Will)\s+(half|negates|partial)\b", re.I)
SAVES = {"fortitude": "fort", "reflex": "ref", "will": "will"}


KIND_ALIASES = {"negative": "negative energy", "positive": "positive energy", "electric": "electricity"}
# Records whose structured damage is complete only up to a caster level: the
# description adds further rays beyond it. Casts above the limit are refused.
COMPLETE_TO_LEVEL = {"Scorching Ray": 6}


def damage_kind(raw):
    kind = (raw or "").strip().casefold()
    kind = KIND_ALIASES.get(kind, kind)
    if kind in ENERGY:
        return kind
    if kind in ("", "none"):
        raise Unsupported("untyped damage")
    if kind.startswith("damage-"):
        raise Unsupported("physical damage from a spell")
    if kind == "on successful save":
        raise Unsupported("source: damage part labelled with save text")
    raise Unsupported("damage type " + kind)


def spell_range(data, level):
    """The range in feet for the cast, or None when the target is touched."""
    units = data["range"]["units"]
    if units == "close":
        return 25 + 5 * (level // 2)
    if units == "medium":
        return 100 + 10 * level
    if units == "long":
        return 400 + 40 * level
    if units == "ft":
        value = data["range"].get("value")
        try:
            return int(evaluate(value, environment(level)))
        except (FormulaError, TypeError):
            raise Unsupported("range formula", str(value))
    if units in ("touch", "personal"):
        return None
    raise Unsupported("range units " + str(units))


def save_of(data):
    text = (data.get("save") or {}).get("description") or ""
    m = SAVE.match(text)
    if not m:
        return None
    kind = m[2].casefold()
    if kind == "partial":
        raise Unsupported("partial save", text.strip())
    return SAVES[m[1].casefold()], kind == "half", "harmless" in text.casefold()


DURATION = re.compile(
    r"^\s*(\d+)\s*(round|min\.|minute|hour|10 min\.)s?(?:/(level|lvl))?\s*(\(D\))?\s*$", re.I
)
PER_ROUND = {"round": 1, "min.": 10, "minute": 10, "hour": 600}


def duration_rounds(text, level):
    raw = (text or "").strip()
    folded = raw.casefold()
    if folded in ("instantaneous",):
        return 0
    m = re.fullmatch(r"(\d+)\s*(rounds?|min\.|minutes?|hours?)(?:\s*/\s*(?:level|lvl)\.?)?\s*(\(d\))?",
                     folded)
    if not m and "until discharged" in folded:
        raise Unsupported("duration ending on first use")
    if not m:
        raise Unsupported("duration " + (raw or "blank"))
    unit = m[2].rstrip("s") if m[2] != "min." else "min."
    rounds = int(m[1]) * PER_ROUND[unit]
    if "/" in folded:
        rounds *= level
    return rounds


def casting_rule(data, cost):
    act = data["activation"]
    rule = dict(manual=True, cost=dict(cost))
    if act["type"] == "standard" and act.get("cost", 1) == 1:
        rule["time"] = "main"
        rule["provokes"] = "cast a spell (1 action casting time)"
    elif act["type"] == "round" and act.get("cost") == 1:
        rule["time"] = "main"
        rule["full_round"] = True
        rule["provokes"] = "cast a spell (1 action casting time)"
    elif act["type"] in ("swift", "free"):
        raise Unsupported("casting time " + act["type"])
    else:
        raise Unsupported("casting time " + f"{act.get('cost')} {act['type']}")
    components = data.get("components") or {}
    if components.get("verbal"):
        rule["verbal"] = True
    return rule


BUFF_ACTION = re.compile(r'Create unique "([^"]+)" from "?D35E\.commonbuffs"? on (target|self)')
LEVEL_ACTION = re.compile(r'Set buff "[^"]+" field data\.level to ([^;]+) on (?:target|self)')


def damage_effects(entry, level, dc):
    data = entry["data"]
    parts = data["damage"]["parts"]
    env = environment(level, spell_level=data.get("level", 0))
    if len(parts) != 1:
        raise Unsupported("multiple damage parts")
    formula, kind_raw = part_formula(parts[0]), part_kind(parts[0])
    value = evaluate(formula, env)
    action = data["actionType"]
    reach = spell_range(data, level)
    template = data.get("measureTemplate") or {}
    shape, size = template.get("type") or "", template.get("size")
    sr = bool(data.get("sr"))
    limit = COMPLETE_TO_LEVEL.get(entry["name"])
    if limit is not None and level > limit:
        raise ValueError(f"the D35E record covers {entry['name']} only to caster level {limit}")
    if duration_rounds_or_none(data.get("spellDuration"), level) != 0:
        raise Unsupported("damage over a duration")
    if action == "heal":
        kind = (kind_raw or "").strip().casefold()
        kind = KIND_ALIASES.get(kind, kind)
        if kind not in ("", "positive energy", "healing"):
            raise Unsupported("healing type " + kind)
        if shape:
            raise Unsupported("area healing of allies")
        return [dict(op="heal", value=value)], dict(living_self=True), "willing living caster only"
    kind = damage_kind(kind_raw)
    if action in ("rsak", "msak"):
        if shape:
            raise Unsupported("attack roll with an area")
        effect = dict(op="profile", accuracy="$attack", dice=value if isinstance(value, str)
                      else None, damage_kind=kind, touch=True, fury=False)
        if not isinstance(value, str):
            raise Unsupported("flat touch damage")
        if action == "rsak":
            if reach is None:
                raise Unsupported("ranged touch without range")
            effect.update(ranged=True, max_range=reach, shoot_into_melee=True)
            if sr:
                effect["ray_cl"] = level
            return [effect], {}, "single enemy ranged touch"
        if sr:
            raise Unsupported("spell resistance on a melee touch attack")
        return [effect], {}, "single enemy melee touch"
    if action == "other" and not shape:
        # D35E marks multi-missile, chaining and repeating spells "other": the
        # delivery is in the description, not in a template or attack roll.
        raise Unsupported("source: delivery only in description")
    if action not in ("spellsave", "other"):
        raise Unsupported("damage action " + action)
    if shape and not size:
        raise Unsupported("source: template without size")
    save = save_of(data)
    effect = dict(op="energy", value=value, kind=kind, target="other")
    if sr:
        effect.update(sr=True, cl=level)
    if save:
        if dc is None:
            raise ValueError("saving throw spell requires an explicit save DC")
        effect.update(save=save[0], dc=dc)
        if save[1]:
            effect["half"] = True
    rule = dict(needs_sight=True)
    if shape == "cone":
        effect["cone"] = int(size)
        return [effect], rule, "visible aim anchor, three-dimensional cone"
    if shape == "circle":
        if reach is None:
            effect["radius"] = int(size)
            return [effect], rule, "burst centred on the caster"
        effect.update(radius=int(size), center="other", max_range=reach)
        return [effect], rule, "burst centred on a visible enemy in range"
    if shape:
        raise Unsupported("area template " + shape)
    if reach is None:
        raise Unsupported("touch spell with a save and no attack roll")
    effect["max_range"] = reach
    return [effect], rule, "single visible enemy in range"


def part_formula(part):
    return part[0]


def part_kind(part):
    """The damage type: the label, else the newer "energy-<type>" id."""
    label = (part[1] if len(part) > 1 else None) or ""
    if not label.strip() and len(part) > 2 and isinstance(part[2], str):
        label = part[2].removeprefix("energy-")
    return label


def duration_rounds_or_none(text, level):
    try:
        return duration_rounds(text, level)
    except Unsupported:
        return None


# D35E change targets -> engine modifier stats. Ability scores map to the
# ability modifiers (abilities.ABILITIES, see ability_change); speed and hit
# points have no engine modifier: they are reported. Skills and ability checks
# are resolved by change_stats.
CHANGE_STATS = {
    ("attack", "attack"): ["accuracy"],
    ("attack", "mattack"): ["accuracy"],
    ("damage", "damage"): ["bonus"],
    ("damage", "wdamage"): ["bonus"],
    ("ac", "ac"): ["ac"],
    ("ac", "aac"): ["ac"],
    ("ac", "sac"): ["ac"],
    ("ac", "nac"): ["ac"],
    ("savingThrows", "allSavingThrows"): ["fort", "ref", "will"],
    ("savingThrows", "fort"): ["fort"],
    ("savingThrows", "ref"): ["ref"],
    ("savingThrows", "will"): ["will"],
    # Damage reduction with no bypass (pcgen_lst TARGETS BONUS:DR|-|N).
    ("damageReduction", "-"): ["dr"],
}
CHANGE_GAPS = {
    ("misc", "init"): "initiative modifier",
    ("misc", "mhp"): "hit point modifier",
    ("misc", "spellResistance"): "spell resistance modifier",
    ("misc", "fastHeal"): "fast healing",
    ("misc", "cmb"): "grapple modifier",
    ("misc", "turnUndead"): "turn undead",
    ("psionic", "powerPoints"): "power points",
    "ability": "ability score modifier",
    "speed": "speed modifier",
    "misc": "hit point or miscellaneous modifier",
}


# D35E skill groups (module/actor/entity.js:454-580, module/config.js:1074-1087):
# "skills" is every skill; "<ability>Skills" the skills whose key ability is
# that ability (template.json:608, skills.SKILL_ABILITY); perf, craft, prof
# and know the Perform, Craft, Profession and Knowledge skills (the knowSkills
# key set at entity.js:573).
KNOW_SKILLS = ("kna", "kno", "kpl", "kre", "klo", "khi", "kge", "ken", "kdu", "kar", "kps")
SKILL_GROUPS = {
    "perfSkills": ["perform"],
    "craftSkills": ["craft"],
    "profSkills": ["profession"],
    "knowSkills": [skills.D35E_SKILL_KEYS[k] for k in KNOW_SKILLS],
}
SKILL_GROUPS.update({
    ability + "Skills": [name for name, of in skills.SKILL_ABILITY.items() if of == ability]
    for ability in skills.ABILITIES
})


# D35E's bonus types that add (_parseChange, entity.js:340 and 344).
STACKING = ("untyped", "dodge", "penalty")
# Change subtargets that are the whole of one engine stat. Any other subtarget
# reaching a stat (mattack, aac, allSavingThrows, dexSkills, ...) is
# consolidated by D35E on its own and added (entity.js:1788-1810), so its
# bonus type names it as a pool ("morale/dexSkills").
WHOLE_SUBTARGETS = {"attack", "damage", "ac", "fort", "ref", "will", "skills", "allChecks"}


def change_bonus(category, sub, kind):
    """The engine bonus type of one D35E change (abilities.mod_total), None
    for a type that adds."""
    if kind in STACKING:
        return None
    if category == "ability" and kind == "replace":
        # A score replacement keeps the highest (abilities.effective_score).
        return None
    if not re.fullmatch(r"[a-z][a-zA-Z_]*", kind):
        raise Unsupported("bonus type", kind)
    whole = (sub in WHOLE_SUBTARGETS or sub.startswith("skill.") or category == "ability"
             or (category == "abilityChecks" and sub.endswith("Checks")))
    return kind if whole else f"{kind}/{sub}"


def change_stats(category, sub):
    """Engine modifier stats of one D35E change target (category, subTarget).
    Skills and ability checks: entity.js:454-598, 673-683."""
    stats = CHANGE_STATS.get((category, sub))
    if stats is not None:
        return stats
    if category == "skill":
        if not sub:
            raise Unsupported("source: skill change without a target")
        key = sub[len("skill."):] if sub.startswith("skill.") else None
        if key not in skills.D35E_SKILL_KEYS:
            raise Unsupported("unknown skill", sub)
        return ["skill." + skills.D35E_SKILL_KEYS[key]]
    if category == "skills":
        if sub == "skills":
            return ["skill.*"]
        if sub in SKILL_GROUPS:
            return ["skill." + name for name in SKILL_GROUPS[sub]]
        raise Unsupported("unknown skill", sub)
    if category == "abilityChecks":
        if sub == "allChecks":
            return ["check.*"]
        if sub.endswith("Checks") and sub[: -len("Checks")] in skills.ABILITIES:
            return ["check." + sub[: -len("Checks")]]
    raise Unsupported(CHANGE_GAPS.get((category, sub))
                      or CHANGE_GAPS.get(category, "modifier " + category + "." + sub))
ABILITY_KEYS = ("str", "dex", "con", "int", "wis", "cha")


def ability_change(kind, value):
    """One D35E ability change as an ability-modifier value. A penalty goes
    to abilities.X.penalty and lowers the modifier by its absolute value
    (module/actor/entity.js:389-409, 2989); a replace sets the score
    (:2990-2992; abilities.py ``<ability>_set``); every other type adds to
    the total."""
    if kind == "penalty":
        return -abs(value)
    if kind == "replace" and value < 0:
        raise Unsupported("negative ability score replacement")
    return value


@lru_cache(maxsize=1)
def buffs():
    return {row["name"]: row for row in pack("commonbuffs")}


def buff_effects(name, level, rounds, *, target, level_formula=None, row=None):
    """Mod effects for one commonbuffs record's ``changes``. ``rounds`` None
    lasts the encounter."""
    row = row or buffs().get(name)
    if row is None:
        raise Unsupported("missing common buff", name)
    if name in condition_names():
        # A commonbuff named after a D35E condition (Dazzled, Blinded,
        # Stunned, ...) carries only part of the condition in its changes
        # (Dazzled: the Search and Spot penalties, not the -1 on attack rolls
        # its own description states). The condition is one card: it compiles
        # the way convert_conditions compiles it, or is refused with the same
        # reason.
        return condition_buff(name, rounds, target)
    env = environment(level)
    if level_formula:
        env["item.level"] = evaluate(level_formula, environment(level))
    if not isinstance(env["item.level"], int):
        raise Unsupported("buff level formula")
    effects = []
    group = "d35e." + rule_key(name)
    # One subtarget's changes of one bonus type consolidate first, the way
    # D35E's _addDefaultChanges does (module/actor/entity.js:338-346): untyped,
    # dodge and penalty values add; any other type keeps its highest bonus and
    # its lowest penalty (Prayer lists "+1 attack, luck" twice: +1).
    consolidated = {}
    for change in row["data"].get("changes") or []:
        formula, category, sub = change[0], change[1], change[2]
        kind = change[3] if len(change) > 3 and change[3] else "untyped"
        if category == "ability" and sub in ABILITY_KEYS:
            stats = [sub + "_set" if kind == "replace" else sub]
        else:
            stats = change_stats(category, sub)
        pool = Parser(str(formula), env).parse()
        if pool.dice:  # "1d6" and "-1d6" alike: a rolled modifier, not a value
            raise Unsupported("dice modifier")
        value = pool.engine()
        if category == "ability":
            value = ability_change(kind, value)
        pos, neg = consolidated.setdefault((category, sub, kind), [stats, 0, 0])[1:]
        if kind in STACKING:
            pos, neg = pos + max(value, 0), neg + min(value, 0)
        else:
            pos, neg = max(pos, value), min(neg, value)
        consolidated[(category, sub, kind)][1:] = [pos, neg]
    # Across sources the engine consolidates the same way (abilities.mod_total)
    # from each modifier's "bonus": a typed change carries its D35E type, and
    # its best bonus and worst penalty stay apart as D35E keeps them.
    entries = []
    for (category, sub, kind), (stats, pos, neg) in consolidated.items():
        bonus = change_bonus(category, sub, kind)
        values = [pos + neg] if kind in STACKING else [pos, neg]
        for value in values:
            if value:
                entries += [(stat, bonus, value) for stat in stats]
    for stat, bonus, value in entries:
        same = [x for x in effects if x["stat"] == stat]
        if bonus is None and stat.startswith(("skill.", "check.")):
            # Different D35E subtargets add into one skill's changeBonus
            # (entity.js:3058-3059): untyped "skills" +2 and "skill.lis" +2
            # both apply, so an untyped skill or check named twice keeps one
            # summed mod.
            plain = [x for x in same if "bonus" not in x]
            if plain:
                plain[0]["value"] += value
                continue
        # One group per modifier: a second modifier to the same stat (another
        # bonus type) must not replace the first when the rule applies.
        effect = dict(op="mod", stat=stat, value=value,
                      group=f"{group}.{stat}" + (f".{len(same) + 1}" if same else ""))
        if bonus is not None:
            effect["bonus"] = bonus
        if rounds is None:
            effect["until"] = "encounter"
        else:
            effect.update(until="end", turns=rounds)
        if target == "other":
            effect["target"] = "other"
        effects.append(effect)
    if not effects:
        raise Unsupported("buff without changes")
    return effects


@lru_cache(maxsize=1)
def condition_names():
    return frozenset(row["name"] for row in pack("conditions"))


def condition_buff(name, rounds, target):
    """A buff that is a D35E condition: the condition's own modifiers
    (compile_condition), lasting as the buff lasts."""
    if name in CONDITION_STATES:
        raise Unsupported("source: condition bound to engine state", name)
    rule, _ = compile_condition(name)
    effects = []
    for e in rule["effects"]:
        effect = dict(op="mod", stat=e["stat"], value=e["value"],
                      group=f"d35e.{rule_key(name)}.{e['stat']}")
        if rounds is None:
            effect["until"] = "encounter"
        else:
            effect.update(until="end", turns=rounds)
        if target == "other":
            effect["target"] = "other"
        effects.append(effect)
    return effects


def pcgen_changes(kind, name):
    """D35E-style changes from the vendored PCGen rsrd record of the same
    name, None when PCGen has no typed bonus for it."""
    try:
        return (pcgen_lst.spell_changes if kind == "spells" else pcgen_lst.feat_changes)(name)
    except pcgen_lst.Gap as exc:
        raise Unsupported(exc.tag, exc.detail) from None


def rule_key(name):
    return " ".join(name.casefold().split())


def classify_spell(entry):
    """The failure tag for an entry that cannot convert at any caster level,
    else None. Conversion itself still checks the remaining fields."""
    data = entry["data"]
    if data["damage"]["parts"] or BUFF_ACTION.search(_actions(data)):
        return None
    if data.get("actionType") == "summon":
        return summon_gap(entry)
    if pcgen_lst.by_key("spells").get(pcgen_lst.key(entry["name"])) and any(
        k == "TEMPBONUS" for k, _ in pcgen_lst.by_key("spells")[pcgen_lst.key(entry["name"])]
    ):
        return None
    return PROSE


def summon_tables(entry):
    """(own, lower) of a summoning record's ``data.summon`` roll tables
    (packs/summoning-roll-tables.db): the table named for the spell itself
    with its count formula, and the others as (name, formula)."""
    rows = [(x.get("name"), x.get("formula")) for x in entry["data"].get("summon") or []]
    own = [f for n, f in rows if n == entry["name"]]
    return (own[0] if own else None), [(n, f) for n, f in rows if n != entry["name"]]


def summon_gap(entry):
    """The tag a summoning record (actionType "summon") cannot convert with,
    else None. The engine summons one creature the encounter declares
    (abilities "summon"), so the record must summon one from its own table."""
    own, _ = summon_tables(entry)
    if own is None:
        return "source: summoning record without its own roll table"
    if own != "1":
        return "summon count " + (own or "blank")
    return None


def _actions(data):
    return ";".join(a.get("action", "") for a in data.get("specialActions") or [])


@lru_cache(maxsize=None)
def records(pack_name):
    """A pack's records by name; the first of any duplicate name wins."""
    out = {}
    for row in pack(pack_name):
        out.setdefault(rule_key(row["name"]), row)
    return out


def spells():
    return records("spells")


# Packs whose records are cast like spells.
SPELL_PACKS = ("spells", "spell-like-abilities", "powers")


def compile_spell(name, level, *, spell_level, concentration, cost, attack=None, dc=None,
                  pack_name="spells", summon_from=None):
    """Same contract as scripts/combat_spells.compile_spell, from the vendored
    D35E record. Raises Unsupported with a primitive tag for gaps.

    ``summon_from`` names one of a summoning record's lower-level roll tables
    (its ``data.summon`` rows): the rule then summons that table's count
    formula of creatures (SUMMON_COUNT) instead of one from its own table."""
    entry = records(pack_name).get(rule_key(name))
    if entry is None:
        raise KeyError(f"no D35E {pack_name} entry {name}")
    if entry.get("type") != "spell":
        raise KeyError(f"{name} is not a spell record")
    data = entry["data"]
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(spell_level) is not int or not 0 <= spell_level <= 9:
        raise ValueError("invalid effective spell level")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if not isinstance(cost, dict) or not cost or any(
        type(n) is not int or n < 1 for n in cost.values()
    ):
        raise ValueError("explicit positive casting cost required")
    tag = classify_spell(entry)
    if tag:
        raise Unsupported(tag)
    rule = casting_rule(data, cost)
    rounds = 0
    pcgen = None
    actions = _actions(data)
    omitted = []
    if data.get("actionType") == "summon" and not data["damage"]["parts"]:
        # One creature from the record's own roll table for spellDuration;
        # the creature itself is declared by the encounter (summoned_by).
        # A 1-round casting (activation "round") arrives at the start of the
        # caster's next turn (roster Turn.summon / complete_summons).
        if attack is not None or dc is not None:
            raise ValueError("a summoning spell takes no attack bonus or save DC")
        if "no control over its target" in (data.get("description") or {}).get("value", ""):
            # Summon Swarm (packs/spells.db): "The caster has no control over
            # its target or direction of travel"; the engine's summoned
            # creature fights for its caster's side.
            raise Unsupported("summon: the caster has no control over the summoned swarm")
        rounds = duration_rounds(data.get("spellDuration"), level)
        if rounds < 1:
            # Summon Monster II-IX (packs/spells.db:577-584) read
            # "instantaneous" with blank components and a touch range.
            raise Unsupported("source: summoning record reads instantaneous",
                              data.get("spellDuration") or "")
        if not any((data.get("components") or {}).get(k)
                   for k in ("verbal", "somatic", "material", "focus", "divineFocus")):
            raise Unsupported("source: summoning record lists no components")
        effects, extra = [dict(op="summon", duration=rounds)], {}
        scope = "one creature the encounter declares from the spell's own roll table"
        lower = summon_tables(entry)[1]
        if summon_from is not None:
            formulas = dict(lower)
            if summon_from not in formulas:
                raise ValueError(f"{entry['name']} has no {summon_from} roll table")
            count = formulas[summon_from]
            if not count or not re.fullmatch(r"[1-9][0-9]?d[1-9][0-9]{0,3}([+-][0-9]{1,5})?|[1-9]",
                                             count):
                raise Unsupported("summon count " + (count or "blank"))
            effects[0]["count"] = int(count) if count.isdigit() else count
            scope = (f"{count} creatures of one kind the encounter declares"
                     f" from the {summon_from} table")
            lower = [(entry["name"], "1")] + [x for x in lower if x[0] != summon_from]
        omitted = [f"{formula or 'blank'} creatures from the {name} table"
                   for name, formula in lower]
    elif summon_from is not None:
        raise ValueError("summon_from needs a summoning spell")
    elif data["damage"]["parts"]:
        effects, extra, scope = damage_effects(entry, level, dc)
        uses_attack = any(e["op"] == "profile" for e in effects)
        if uses_attack:
            if type(attack) is not int:
                raise ValueError("explicit touch attack bonus required")
            for e in effects:
                if e.get("accuracy") == "$attack":
                    e["accuracy"] = attack
        elif attack is not None:
            raise ValueError("this spell does not use an attack bonus")
        if not any("save" in e for e in effects) and dc is not None:
            raise ValueError("this spell does not accept a save DC")
        if any(e["op"] == "heal" for e in effects) and data["range"]["units"] not in (
            "touch", "personal"
        ):
            raise Unsupported("ranged healing of allies")
    else:
        m = BUFF_ACTION.search(actions)
        if attack is not None or dc is not None:
            raise ValueError("a buff spell takes no attack bonus or save DC")
        if data["range"]["units"] not in ("personal", "touch"):
            raise Unsupported("buff on an ally at range")
        if data.get("measureTemplate", {}).get("type"):
            raise Unsupported("area buff of allies")
        rounds = duration_rounds(data.get("spellDuration"), level)
        if rounds < 1:
            raise Unsupported("instantaneous buff")
        level_formula = LEVEL_ACTION.search(actions)
        linked = buffs().get(m[1]) if m else None
        if linked is None or not linked["data"].get("changes"):
            # D35E links no buff with changes: take PCGen's typed bonuses.
            rows = pcgen_changes("spells", entry["name"])
            if rows is not None:
                linked = dict(name=entry["name"], data=dict(changes=rows))
                pcgen = pcgen_lst.receipt("spells", entry["name"])
        if linked is None and m is None:
            raise Unsupported(PROSE)
        effects = buff_effects(m[1] if m and not pcgen else entry["name"], level, rounds,
                               target="self",
                               level_formula=level_formula[1] if level_formula else None,
                               row=linked)
        extra = {}
        scope = "caster only (touch buffs applied to the caster)"
    rule.update(extra)
    rule["effects"] = effects
    receipt = dict(
        name=entry["name"],
        level=level,
        rounds=rounds,
        source=SOURCE + f"{pack_name}.db@" + upstream()["commit"][:12],
        sha256=record_digest(entry),
        activation="spell",
        spell_level=spell_level,
        concentration=concentration,
        scope=scope,
    )
    if pcgen:
        receipt.update(pcgen)
    if omitted:
        receipt["omitted"] = omitted
    return rule, receipt


def sample_params(entry, level=None):
    """Representative cast parameters used by the converter's own checks:
    the lowest caster level that can cast it (at least 5 so caps show), a slot
    cost, and a DC of 10 + spell level + 3."""
    data = entry["data"]
    spell_level = int(data.get("level") or 0)
    level = level or max(5, 2 * spell_level - 1)
    params = dict(level=level, spell_level=spell_level, concentration=level + 3,
                  cost={"slot1": 1})
    parts = data["damage"]["parts"]
    if parts and data["actionType"] in ("rsak", "msak"):
        params["attack"] = level // 2 + 2
    if parts and data["actionType"] in ("spellsave", "other"):
        try:
            if save_of(data):
                params["dc"] = 13 + spell_level
        except Unsupported:
            pass
    return params


def convert_spells(level=None, pack_name="spells"):
    """Every spell record of a pack: converted, or tagged with its gap."""
    if __package__:
        from .abilities import validate_effect
    else:
        from abilities import validate_effect

    out = []
    seen = set()
    for entry in pack(pack_name):
        name = entry["name"]
        if rule_key(name) in seen:
            out.append(dict(name=name, status="unsupported", tag="source: duplicate name",
                            detail=""))
            continue
        seen.add(rule_key(name))
        if entry.get("type") != "spell":
            out.append(_route(pack_name, entry))
            continue
        try:
            params = sample_params(entry, level)
            rule, receipt = compile_spell(name, pack_name=pack_name, **params)
            for e in rule["effects"]:
                validate_effect(e, {"slot1"})
            out.append(dict(name=name, status="converted", kind="spell", params=params,
                            rule=rule, receipt=receipt))
        except Unsupported as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail))
        except FormulaError as exc:
            out.append(dict(name=name, status="unsupported", tag="formula syntax",
                            detail=str(exc)))
    return out


@lru_cache(maxsize=1)
def converted_spells():
    """Rule keys of the spells.db entries that convert at their sample cast."""
    return frozenset(rule_key(x["name"]) for x in convert_spells() if x["status"] == "converted")


@lru_cache(maxsize=1)
def converted_feats():
    return frozenset(rule_key(x["name"]) for x in convert_feats() if x["status"] == "converted")


# Codex families and books a converted D35E entry stands for. D35E carries the
# SRD, including the epic SRD.
CODEX_MATCH = {
    "spell": ("spells", {"SRD 3.5"}),
    "feat": ("feats", {"SRD 3.5"}),
    "epic_feat": ("feats", {"Epic Level Handbook"}),
    "creature": ("bestiary", {"MM1", "Epic_Level_Handbook"}),
    "epic_monster": ("bestiary", {"Epic Level Handbook"}),
}


@lru_cache(maxsize=1)
def converted_creatures():
    return frozenset(rule_key(x["name"]) for pack_name in CREATURE_PACKS
                     for x in convert_bestiary(pack_name) if x["status"] == "converted")


def codex_converted(family, book, name):
    """Whether a D&D 3.5 Codex row is executable through a converted D35E entry."""
    match = CODEX_MATCH.get(family)
    if not match or book not in match[1]:
        return False
    converted = {"spells": converted_spells, "feats": converted_feats,
                 "bestiary": converted_creatures}[match[0]]()
    return rule_key(name) in converted


def spell_evidence(name):
    entry = spells()[rule_key(name)]
    return record_digest(entry)


# --------------------------------------------------------------------------
# Feats and common buffs: passive or already-active modifiers
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def feats():
    return {rule_key(row["name"]): row for row in pack("feats")}


def compile_modifier(pack_name, name, *, level=1):
    """An ``initial`` rule holding a feat's or an active buff's ``changes`` as
    encounter-long modifiers. ``level`` is the buff's caster level, used by
    formulas that read ``@item.level``."""
    entry = records(pack_name).get(rule_key(name))
    if entry is None:
        raise KeyError(f"no D35E {pack_name} entry {name}")
    if type(level) is not int or level < 1:
        raise ValueError("invalid level")
    data = entry["data"]
    row, pcgen = entry, None
    if not data.get("changes"):
        # D35E has no changes: take PCGen's typed bonuses for a feat.
        rows = pcgen_changes("feats", name) if pack_name == "feats" else None
        if rows is None:
            raise Unsupported(PROSE)
        row = dict(name=entry["name"], data=dict(changes=rows))
        pcgen = pcgen_lst.receipt("feats", name)
    elif (data.get("changeFlags") or {}).get("firstChangeTargetSelectableOnDescription"):
        raise Unsupported("source: target chosen in description")
    effects = buff_effects(entry["name"], level, None, target="self", row=row)
    rule = dict(time="initial", effects=effects)
    receipt = dict(
        name=entry["name"],
        level=level,
        rounds=0,
        source=SOURCE + f"{pack_name}.db@" + upstream()["commit"][:12],
        sha256=record_digest(entry),
        activation="active buff" if entry.get("type") == "buff" else "passive",
        scope="modifiers for the whole encounter",
    )
    if pcgen:
        receipt.update(pcgen)
    return rule, receipt


def _validate(rule):
    if __package__:
        from .abilities import validate_effect
    else:
        from abilities import validate_effect
    for e in rule["effects"]:
        validate_effect(e, {"slot1"})


def _modifier_result(pack_name, entry):
    name = entry["name"]
    raw = (entry.get("data") or {}).get("level")
    level = int(raw) if str(raw or "").isdigit() and int(raw) > 0 else 1
    rule, receipt = compile_modifier(pack_name, name, level=level)
    _validate(rule)
    return dict(name=name, status="converted", kind="modifier", params=dict(level=level),
                rule=rule, receipt=receipt)


def _convert_modifiers(pack_name):
    out = []
    seen = set()
    for entry in pack(pack_name):
        if rule_key(entry["name"]) in seen:
            out.append(dict(name=entry["name"], status="unsupported", tag="source: duplicate name",
                            detail="the first record of this name is the one compiled"))
            continue
        seen.add(rule_key(entry["name"]))
        try:
            out.append(_modifier_result(pack_name, entry))
        except Unsupported as exc:
            out.append(dict(name=entry["name"], status="unsupported", tag=exc.tag,
                            detail=exc.detail))
        except FormulaError as exc:
            out.append(dict(name=entry["name"], status="unsupported", tag="formula syntax",
                            detail=str(exc)))
    return out


def convert_feats():
    return _convert_modifiers("feats")


def convert_buffs():
    return _convert_modifiers("commonbuffs")


# --------------------------------------------------------------------------
# Conditions: journal entries with no structured payload. Bound by name to the
# engine state that already represents them; the rest are reported.
# --------------------------------------------------------------------------

CONDITION_STATES = {
    "Flat-Footed": "flat_footed",
    "Prone": "prone",
    "Staggered": "staggered",
    "Stunned": "stun",
    "Unconscious": "unconscious",
    "Invisible": "invisible",
    "Grappling": "hold",
    "Entangled": "entangled",
}


# severeon/arcanum-srd-3.5e codes 36 of the 38 SRD conditions as operation
# lists ({op, path, value}). They are the condition set; a condition the engine
# has no state for converts to encounter modifiers when every operation maps to
# an engine stat and each value is confirmed by the SRD text in D35E's
# condition journal (arcanum's lists were partly machine-written and carry
# errors, e.g. Sickened as -2 AC). Anything else is tagged by its first
# unmapped operation.
ARCANUM = ROOT / "vendor" / "arcanum-srd"
ARCANUM_STATS = {
    "combat.ac": (["ac"], r"\bAC\b|Armor Class"),
    "combat.attack_roll": (["accuracy"], r"attack rolls?"),
    "saving_throw.all": (["fort", "ref", "will"], r"saving throws|saves\b"),
    "saving_throw.fortitude": (["fort"], r"Fortitude"),
    "saving_throw.reflex": (["ref"], r"Reflex"),
    "saving_throw.will": (["will"], r"Will"),
    # Skills and ability checks (abilities.MODS): every skill, every ability
    # check, and the skills keyed to Strength or Dexterity
    # (skill_check.SKILL_ABILITY, D35E template.json:608).
    "skills.*.check": (["skill.*"], r"skill checks"),
    "abilities.*.check": (["check.*"], r"ability checks"),
    "skills.*.str_based.check": (
        ["skill." + n for n, a in skills.SKILL_ABILITY.items() if a == "str"], r"Strength-(?: and \w+-)?based"),
    "skills.*.dex_based.check": (
        ["skill." + n for n, a in skills.SKILL_ABILITY.items() if a == "dex"], r"Dexterity-based"),
}
# arcanum ability paths -> the engine's ability modifier and the SRD word.
ARCANUM_ABILITIES = {
    "abilities." + name.casefold() + ".score": (key, name)
    for key, name in (("str", "Strength"), ("dex", "Dexterity"), ("con", "Constitution"),
                      ("int", "Intelligence"), ("wis", "Wisdom"), ("cha", "Charisma"))
}
# A score set to 0 means a state the engine does not have (SRD Ability
# Scores: Strength or Dexterity 0 is helpless, Constitution 0 is dead).
ARCANUM_ZERO_STATES = {"str": "helpless state", "dex": "helpless state", "con": "dead state"}
ARCANUM_GAPS = (
    ("abilities.", "ability score modifier"),
    ("movement.", "speed modifier"),
    ("action_restriction", "action restriction"),
    ("combat.ac.dex_bonus", "loses Dexterity bonus to AC"),
    ("combat.ac.", "AC against melee or ranged only"),
    ("combat.attack_roll.", "attack penalty for melee or ranged only"),
    ("combat.miss_chance", "miss chance"),
    ("combat.charge", "no charging"),
    ("spellcasting.", "spellcasting restriction"),
)


@lru_cache(maxsize=1)
def arcanum_conditions():
    return json.loads((ARCANUM / "conditions.json").read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def arcanum_commit():
    return json.loads((ARCANUM / "UPSTREAM.json").read_text(encoding="utf8"))["commit"]


def arcanum_stats(path):
    """(stats, SRD wording) of an arcanum path, or None. "skills.<name>.check"
    names one skill (skill_check.SKILL_NAMES)."""
    if path in ARCANUM_STATS:
        return ARCANUM_STATS[path]
    parts = path.split(".")
    if len(parts) == 3 and parts[0] == "skills" and parts[2] == "check" and parts[1] in skills.SKILL_NAMES:
        return ["skill." + parts[1]], rf"\b{re.escape(skills.SKILL_NAMES[parts[1]])} checks"
    return None


def _arcanum_gap(op):
    path = op["path"]
    if op["op"] not in ("Add",) and arcanum_stats(path):
        return f"{op['op'].casefold()} of {path}"
    if path.startswith("skills."):
        return "unknown skill"
    for prefix, tag in ARCANUM_GAPS:
        if path.startswith(prefix):
            return tag
    return "condition flag " + path


def compile_condition(name):
    """An initial rule of encounter modifiers for a condition from its
    arcanum operation list. Raises Unsupported for gaps."""
    props = arcanum_conditions().get(name)
    if props is None:
        raise Unsupported("source: no arcanum condition")
    ops = props.get("modifiers") or []
    if not ops:
        raise Unsupported("source: arcanum condition without operations",
                          props.get("parse_failure_reason", ""))
    journal = {row["name"]: row for row in pack("conditions")}.get(name)
    text = re.sub(r"<[^>]+>", " ", (journal or {}).get("content") or "").replace("&ndash;", "-").replace("\u2013", "-")
    effects = []
    group = "arcanum." + rule_key(name)
    for op in ops:
        ability = ARCANUM_ABILITIES.get(op["path"])
        if ability and op["op"] in ("Add", "Set") and type(op.get("value")) is int:
            key, word = ability
            value = op["value"]
            if op["op"] == "Set" and value == 0 and key in ARCANUM_ZERO_STATES:
                # The score change maps (``<ability>_set``); the state it
                # implies does not, so the condition is refused.
                raise Unsupported(ARCANUM_ZERO_STATES[key], f"{op['op']} {op['path']} {value}")
            # The signed value and the score in one SRD sentence ("a -6
            # penalty to Strength"); a bare number elsewhere is not enough.
            sign = "-" if value < 0 else r"\+"
            if not re.search(rf"{sign}\s?{abs(value)}\b[^.]*\b{word}\b", text):
                raise Unsupported("source: arcanum disagrees with SRD text", f"{op['path']} {value}")
            stat = key + "_set" if op["op"] == "Set" else key
            effects.append(dict(op="mod", stat=stat, value=value, group=f"{group}.{stat}",
                                until="encounter"))
            continue
        if (op["op"], op["path"], op.get("value")) == ("Set", "action_restriction", "none") and (
            re.search(r"can take no actions", text) and re.search(r"no penalty to AC", text)
        ):
            # arcanum sets "no actions" for Dazed, Petrified, Cowering,
            # Stunned and Unconscious alike; only the journal's "no penalty
            # to AC" (D35E conditions.db Dazed) makes it the engine's dazed
            # modifier (abilities.py DAZED: no actions, defenses kept).
            effects.append(dict(op="mod", stat="dazed", value=1, group=f"{group}.dazed",
                                until="encounter"))
            continue
        mapped = arcanum_stats(op["path"]) if op["op"] == "Add" else None
        if mapped is None or type(op.get("value")) is not int:
            raise Unsupported(_arcanum_gap(op), f"{op['op']} {op['path']} {op.get('value')}")
        stats, words = mapped
        value = op["value"]
        if not (re.search(words, text) and re.search(rf"[-+]?\s?{abs(value)}\b", text)):
            raise Unsupported("source: arcanum disagrees with SRD text",
                              f"{op['path']} {value}")
        effects += [dict(op="mod", stat=stat, value=value, group=f"{group}.{stat}",
                         until="encounter") for stat in stats]
    rule = dict(time="initial", effects=effects)
    receipt = dict(name=name, source="vendor/arcanum-srd/" + props["file"] + "@"
                   + arcanum_commit()[:12], srd_text=record_digest(journal) if journal else None)
    return rule, receipt


def convert_conditions():
    out = []
    for entry in pack("conditions"):
        name = entry["name"]
        state = CONDITION_STATES.get(name)
        if state:
            out.append(dict(name=name, status="converted", params={}, rule=None,
                            receipt=dict(name=name, engine_state=state,
                                         sha256=record_digest(entry))))
            continue
        try:
            rule, receipt = compile_condition(name)
            _validate(rule)
            out.append(dict(name=name, status="converted", kind="modifier", params={},
                            rule=rule, receipt=receipt))
        except Unsupported as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail))
    return out


# --------------------------------------------------------------------------
# Bestiary: D35E stores each creature's computed totals (AC, saves, BAB,
# initiative, HP) and its attacks as items. A creature converts to an engine
# sheet card when at least one melee attack maps to a profile. Features the
# engine has no field for are listed under "omitted" (the control-sheet
# convention) and counted in the report.
# --------------------------------------------------------------------------

SIZE_ATTACK = {"fine": 8, "dim": 4, "tiny": 2, "sm": 1, "med": 0, "lg": -1, "huge": -2,
               "grg": -4, "col": -8}
ENERGY_IDS = {"energy-fire": "fire", "energy-cold": "cold", "energy-acid": "acid",
              "energy-electric": "electricity", "energy-sonic": "sonic", "energy-force": "force"}
PHYSICAL = re.compile(r"^(damage-|[PSB]$|[PSB] (and|or) [PSB]$)")


# Packs of creature actors: the bestiary, and the summon pack (summoned and
# templated creatures, many not in the bestiary).
CREATURE_PACKS = ("bestiary", "summon")


@lru_cache(maxsize=None)
def creatures(pack_name="bestiary"):
    return {rule_key(row["name"]): row for row in pack(pack_name)}


def _mod(data, ability):
    return int(data["abilities"][ability]["mod"]) if ability else 0


def attack_profile(creature, item, *, primary=None, offsets=None):
    """One melee attack item as a profile effect, following D35E's
    rollAttack/rollDamage (module/item/entity.js) for an NPC: ability
    modifier, size, attack bonus formula, general and melee bonuses, BAB,
    enhancement, energy drain, non-proficiency, masterwork, the secondary
    natural attack penalty, and the damage ability multiplier."""
    data, x = creature["data"], item["data"]
    attrs = data["attributes"]
    parts0 = x["damage"]["parts"][:1]
    if x.get("actionType") == "other" and parts0 and (parts0[0][1] or "") == "Swarm":
        raise Unsupported("swarm damage")
    if x.get("actionType") != "mwak":
        raise Unsupported({"rwak": "ranged weapon attack", "save": "save-based special attack",
                           "rsak": "ranged touch special attack"}.get(
                               x.get("actionType"), "attack action " + str(x.get("actionType"))))
    kind_of_attack = x.get("attackType")
    if kind_of_attack not in ("natural", "weapon"):
        raise Unsupported("attack type " + str(kind_of_attack))
    parts = x["damage"]["parts"]
    if not parts:
        raise Unsupported("source: attack without damage")
    ability = x["ability"]
    if primary is None:
        primary = x.get("primaryAttack") is not False
    size = data["traits"].get("actualSize") or data["traits"]["size"]
    env = environment(1, extra={"attributes.hd.total": attrs["hd"]["total"],
                                "size": SIZE_ORDER.index(size) - 4})
    enh = int(x.get("enh") or 0)
    accuracy = (attrs["bab"]["total"] + _mod(data, ability.get("attack"))
                + SIZE_ATTACK[size] + attrs["attack"]["general"]
                + attrs["attack"]["melee"] + enh - abs(int(attrs.get("energyDrain") or 0)))
    if x.get("attackBonus"):
        accuracy += int(evaluate(x["attackBonus"], env))
    if not x.get("proficient"):
        accuracy -= 4
    if x.get("masterwork") is True and enh < 1:
        accuracy += 1
    feats = [i for i in creature["items"] if i["type"] == "feat"]
    multiattack = any(i["name"] == "Multiattack"
                      or (i["data"].get("changeFlags") or {}).get("multiAttack") for i in feats)
    if not primary:
        accuracy -= 2 if multiattack else 5
    # rollDamage starts from 1 (module/item/entity.js:2601) and takes the
    # item's damageMult only through the attack dialog's multiplier field
    # (:1563-1566, :2604), which the dialog omits for natural attacks
    # (templates/apps/attack-roll-dialog.html:299 {{#unless isNaturalAttack}}).
    # The -1 natural attacks carry is read only by rollEffect (:2550).
    mult = 1.0 if kind_of_attack == "natural" else float(ability.get("damageMult") or 1)
    if not primary and mult > 0:
        mult = 0.5
    naturals = sum(1 for i in creature["items"]
                   if i["type"] == "attack" and i["data"].get("attackType") == "natural")
    if kind_of_attack == "natural" and primary and naturals == 1:
        mult = 1.5
    strength = _mod(data, ability.get("damage")) if ability.get("damage") else 0
    bonus = int(strength * mult // 1) if strength >= 0 else strength
    bonus += enh + attrs["damage"]["general"] + attrs["damage"]["weapon"]
    dice = evaluate(part_formula(parts[0]), env)
    if not isinstance(dice, str):
        raise Unsupported("flat attack damage")
    m = DICE_TEXT.fullmatch(dice)
    if m and m[2]:
        bonus += int(m[2])
        dice = m[1]
    effect = dict(op="profile", accuracy=accuracy, dice=dice, bonus=bonus,
                  critical=int(ability.get("critRange") or 20),
                  multiplier=int(ability.get("critMult") or 2))
    # The abilities and multiplier the totals above fused, so an ability
    # modifier moves them by its delta (abilities.Turn.ability_attack and
    # ability_damage; module/item/entity.js:2445-2450, 2616-2619).
    effect["ability_terms"] = dict(attack=ability.get("attack") or None,
                                   damage=ability.get("damage") or None,
                                   halves=int(mult * 2))
    label = (parts[0][2] if len(parts[0]) > 2 and parts[0][2] else "") or (parts[0][1] or "")
    if label in ENERGY_IDS:
        effect["damage_kind"] = ENERGY_IDS[label]
    elif label != "Touch" and not PHYSICAL.match(label or "damage-"):
        # "Touch": an incorporeal touch's own damage, untyped (Monster Manual
        # wraith "incorporeal touch +5 melee (1d4 plus 1d6 Constitution drain)").
        raise Unsupported("attack damage type " + label)
    riders = []
    for extra in parts[1:]:
        kind = ENERGY_IDS.get(extra[2] if len(extra) > 2 else None) or damage_kind(
            extra[1] if len(extra) > 1 else "")
        value = evaluate(part_formula(extra), env)
        riders.append(dict(kind=kind, value=value))
    if riders:
        effect["riders"] = riders
    if x.get("vsTouchAc") or ability.get("vsTouchAc"):
        effect["touch"] = True
    if kind_of_attack == "natural":
        effect["power_category"] = "natural"
    else:
        effect["power_category"] = "two_hand" if mult >= 1.5 else "one_hand"
    if offsets is not None:
        effect["offsets"] = offsets
    return effect


def full_attack(creature, item):
    """A D35E full-attack item as one full-round rule: each listed attack,
    ``count`` times, each with the swings [0] + its attackParts bonuses."""
    by_id = {i["_id"]: i for i in creature["items"] if i["type"] == "attack"}
    size = creature["data"]["traits"].get("actualSize") or creature["data"]["traits"]["size"]
    env = environment(1, extra={"size": SIZE_ORDER.index(size) - 4})
    effects = []
    for slot in (item["data"].get("attacks") or {}).values():
        if not slot.get("id") or not slot.get("count"):
            continue
        attack = by_id.get(slot["id"])
        if attack is None:
            raise Unsupported("source: full attack names a missing attack")
        swings = [0] + [int(evaluate(p[0], env)) for p in attack["data"].get("attackParts") or []]
        if len(swings) * int(slot["count"]) > 64:
            raise Unsupported("more than 64 swings with one profile")
        effect = attack_profile(creature, attack, offsets=swings * int(slot["count"]))
        effects.append(effect)
    if not effects:
        raise Unsupported("source: empty full attack")
    return dict(time="main", full_round=True, effects=effects)


DICE_TEXT = re.compile(r"(\d+d\d+)([+-]\d+)?")


def rsrd_natural_attacks(creature):
    """Attack and full-attack items for a D35E creature whose record has
    none, from the same monster's NATURALATTACKS line in the vendored PCGen
    RSRD races file (vendor/pcgen-rsrd/monsters/rsrd_races.lst): each melee
    natural attack with dice, the first listed primary (Monster Manual), in
    the shape of the pack's own attack items so attack_profile reads them."""
    if __package__:
        from . import pcgen_lst
    else:
        import pcgen_lst
    races = {pcgen_lst.key(n): t for n, t in
             pcgen_lst.parse([pcgen_lst._read("monsters/rsrd_races.lst")]).items()}
    tokens = races.get(pcgen_lst.key(creature["name"]))
    line = next((v for k, v in tokens or [] if k == "NATURALATTACKS"), None)
    if not line:
        return []
    finesse = any(i["type"] == "feat" and i["name"] == "Weapon Finesse" for i in creature["items"])
    attacks, slots = [], {}
    for n, part in enumerate(line.split("|")):
        name, kinds, count, dice = [x.strip() for x in part.split(",")]
        kinds = kinds.split(".")
        if "Melee" not in kinds or not DICE_TEXT.fullmatch(dice) or "Touch" in kinds:
            continue
        ident = f"rsrd-{rule_key(creature['name'])}-{n}"
        attacks.append({"_id": ident, "name": name, "type": "attack", "data": {
            "actionType": "mwak", "attackType": "natural", "proficient": True, "attackParts": [],
            "primaryAttack": not attacks, "damage": {"parts": [[dice, None, ""]]},
            "ability": {"attack": "dex" if finesse and "Finesseable" in kinds else "str",
                        "damage": "str", "damageMult": -1, "critRange": 20, "critMult": 2}}})
        slots[f"attack{len(attacks)}"] = {"id": ident, "count": int(count.lstrip("*") or 1),
                                          "name": name, "primary": len(attacks) == 1}
    if not attacks:
        return []
    return attacks + [{"_id": f"rsrd-{rule_key(creature['name'])}-full", "name": "Full Attack",
                       "type": "full-attack", "data": {"attacks": slots}}]


TERNARY = re.compile(r"\(?\s*(\d+)\s*(<=|>=|<|>)\s*(\d+)\s*\?\s*(\d+)\s*:\s*(\d+)\s*\)?")


def ternary(text):
    """The integer a D35E template formula of nested number comparisons
    ("3 < 4 ? 0 : (3 < 12 ? 5 : 10)") works out to, else None. The innermost
    comparison is settled first."""
    import operator
    ops = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge}
    text = text.strip()
    for _ in range(8):
        if re.fullmatch(r"\(?\s*\d+\s*\)?", text):
            return int(text.strip("() "))
        found = list(TERNARY.finditer(text))
        if not found:
            return None
        m = found[-1]
        value = m[4] if ops[m[2]](int(m[1]), int(m[3])) else m[5]
        text = text[:m.start()] + value + text[m.end():]
    return None


# D35E damageReduction bypass ids that differ from abilities DR_BYPASS labels.
DR_LABELS = {"any": "—", "coldiron": "cold iron"}


def creature_card(name, *, defense, pack_name="bestiary"):
    """An engine sheet card for a D35E creature.

    ``defense`` is the hybrid Parry the engine requires. D35E has none and no
    general 3.5 conversion is approved (GM_RULINGS_REQUIRED.md), so the caller
    supplies a sourced value or a labelled fixture. ``reviewed`` stays false:
    the card's coverage needs a human review before campaign use."""
    creature = creatures(pack_name).get(rule_key(name))
    if creature is None:
        raise KeyError("no D35E creature " + name)
    if type(defense) is not int:
        raise ValueError("explicit hybrid defense required")
    data = creature["data"]
    attrs = data["attributes"]
    abilities, omitted, gaps, attack_gaps = {}, [], Counter(), Counter()
    full_rules = {}
    items = creature["items"]
    template = re.match(r"(Celestial|Fiendish) (.+)", creature["name"])
    if template and not any(i["type"] == "attack" for i in items):
        # The summon packs list a celestial or fiendish animal with its
        # template items only; the template (Monster Manual) keeps the base
        # creature's attacks, so they are read from the base creature.
        base = next((creatures(p)[rule_key(template[2])] for p in CREATURE_PACKS
                     if rule_key(template[2]) in creatures(p)), None)
        if base is not None:
            have = {i["name"] for i in items}
            items = items + [i for i in base["items"] if i["name"] not in have
                             and i["type"] in ("attack", "full-attack", "feat")]
            creature = dict(creature, items=items)
    if not any(i["type"] == "attack" for i in items):
        extra = rsrd_natural_attacks(creature)
        if extra:
            items = items + extra
            creature = dict(creature, items=items)
    for item in items:
        if item["type"] == "attack":
            try:
                effect = attack_profile(creature, item)
            except Unsupported as exc:
                gaps[exc.tag] += 1
                attack_gaps[exc.tag] += 1
                omitted.append(f"{item['name']}: {exc}")
                continue
            except FormulaError as exc:
                gaps["formula syntax"] += 1
                attack_gaps["formula syntax"] += 1
                omitted.append(f"{item['name']}: formula {exc}")
                continue
            label = item["name"]
            while label in abilities:
                label += " (again)"
            abilities[label] = dict(time="main", effects=[effect])
        elif item["type"] == "full-attack":
            try:
                rule = full_attack(creature, item)
            except Unsupported as exc:
                gaps["full attack: " + exc.tag] += 1
                omitted.append(f"{item['name']}: {exc}")
                continue
            except FormulaError as exc:
                gaps["formula syntax"] += 1
                omitted.append(f"{item['name']}: formula {exc}")
                continue
            label = item["name"]
            while label in abilities or label in full_rules:
                label += " (again)"
            full_rules[label] = rule
        elif item["type"] == "spell":
            gaps["spells and spell-like abilities"] += 1
            omitted.append(item["name"] + ": spell or spell-like ability")
        elif item["type"] == "weapon":
            gaps["carried weapon item"] += 1
            omitted.append(item["name"] + ": carried weapon item")
    if abilities:
        abilities.update(full_rules)
    if not abilities:
        if attack_gaps:
            tag = sorted(attack_gaps.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        elif gaps["carried weapon item"]:
            tag = "carried weapon item"
        else:
            tag = "source: no attack items"
        raise Unsupported(tag, ", ".join(sorted(gaps)))
    resistance, immunities = {}, []
    for res in data.get("combinedResistances") or []:
        kind = ENERGY_IDS.get(res.get("uid"))
        if kind is None:
            gaps["resistance " + str(res.get("uid"))] += 1
            omitted.append("resistance " + str(res.get("uid")))
        elif res.get("immunity"):
            resistance[kind] = "immune"
        elif res.get("vulnerable"):
            gaps["energy vulnerability"] += 1
            omitted.append(kind + " vulnerability")
        elif res.get("value"):
            resistance[kind] = int(res["value"])
    def dr_amount(item, text):
        """A DR amount; a template's formula ("@levels < 4 ? 0 : ...") is
        worked out at the item's levels, else the creature's Hit Dice."""
        text = str(text).strip()
        if text.isdigit() or "@" not in text:
            return text
        levels = item["data"].get("levels") or (attrs.get("hd") or {}).get("total") or 1
        value = ternary(text.replace("@levels", str(int(levels))))
        return text if value is None else str(value)

    entries = sorted({
        (amount, str(entry[1] or "-").strip())
        for item in items
        for entry in (item["data"].get("damageReduction") or [])
        for amount in [dr_amount(item, entry[0])]
        if amount not in ("", "0")
    })
    card_dr = None
    if len(entries) == 1 and entries[0][0].isdigit():
        # One 3.5 DR entry goes on the card with its bypass label (abilities
        # DR_BYPASS, owner ruling 2026-12-09): D35E's "any" is DR X/— and
        # "coldiron" cold iron.
        if __package__:
            from . import abilities as engine
        else:
            import abilities as engine
        amount, bypass = int(entries[0][0]), DR_LABELS.get(entries[0][1], entries[0][1])
        try:
            engine.dr_label(bypass)
        except ValueError:
            pass
        else:
            card_dr = (amount, bypass)
    if entries and card_dr is None:
        # Several entries: D35E lists "cold iron and good" and "cold iron or
        # evil" alike as separate entries, so the label is not recorded.
        gaps["damage reduction"] += 1
        omitted.append(", ".join(f"DR {n}/{b}" for n, b in entries)
                       + (" (several D35E entries: 'and' or 'or' is not recorded)"
                          if len(entries) > 1 else " (bypass not in the DR vocabulary)"))
    traits = data["traits"]
    for key, tag in (("regenTotal", "regeneration"), ("fastHealingTotal", "fast healing")):
        if traits.get(key):
            gaps[tag] += 1
            omitted.append(tag)
    speeds = attrs.get("speed", {})
    for mode in ("fly", "swim", "burrow", "climb"):
        if (speeds.get(mode) or {}).get("total"):
            gaps["movement mode " + mode] += 1
            omitted.append(mode + " speed")
    saves = attrs["savingThrows"]
    for field, value in (("touch AC", attrs["ac"]["touch"]["total"]),
                         ("spell resistance", attrs["sr"].get("total") or 0),
                         ("hit points", attrs["hp"]["max"] - 1)):
        if int(value) < 0:
            raise Unsupported("source: negative " + field)
    card = {
        "name": creature["name"],
        "system": "35",
        "status": "D35E bestiary conversion",
        "source": SOURCE + pack_name + ".db@" + upstream()["commit"][:12]
        + " sha256 " + record_digest(creature),
        "scope": "D35E stored totals and melee attack items only; everything else is listed "
        "under omitted.",
        "reviewed": False,
        "hp": int(attrs["hp"]["max"]),
        "ac": int(attrs["ac"]["normal"]["total"]),
        "touch": int(attrs["ac"]["touch"]["total"]),
        "dr": card_dr[0] if card_dr else 0,
        **({"dr_bypass": card_dr[1]} if card_dr else {}),
        "sr": int(attrs["sr"].get("total") or 0),
        "defense": defense,
        "initiative": int(attrs["init"]["total"]),
        "bab": int(attrs["bab"]["total"]),
        "saves": {k: int(saves[k]["total"]) for k in ("fort", "ref", "will")},
        # D35E stored score totals, in the sheet's own attributes field. D35E
        # stores a nonability ("—") as 0; it is left out and listed below, so
        # nothing derives a modifier from it.
        "attributes": {k: int(v["total"]) for k, v in sorted(creature["data"]["abilities"].items())
                       if int(v["total"])},
        "hd": int(attrs["hd"]["total"]),
        **({"max_dex": int(attrs["maxDexBonus"])}
           if isinstance(attrs.get("maxDexBonus"), (int, float)) and attrs["maxDexBonus"] < 999 else {}),
        "abilities": abilities,
        "omitted": omitted,
    }
    card["omitted"] += ["no " + k.capitalize() + " score (nonability)"
                        for k in sorted(creature["data"]["abilities"]) if k not in card["attributes"]]
    kind, why = creature_type(data)
    if kind:
        card["type"] = kind
        if "elf" in kind["subtypes"]:
            # Monster Manual ghoul: "Elves have immunity to this paralysis."
            card.setdefault("effect_immunities", []).append("ghoul_paralysis")
    else:
        gaps[why] += 1
        card["omitted"].append(why)
    # data.details.alignment is the stat block's alignment line, as text
    # ("Always chaotic evil"); one that names no single alignment ("None",
    # "Any", "Usually evil (any)") leaves the card without one.
    alignment = alignments.from_text(data.get("details", {}).get("alignment"))
    if alignment:
        card["alignment"] = alignment
    else:
        card["omitted"].append("alignment: the record names no single alignment")
    if resistance:
        card["resistance"] = resistance
    if immunities:
        card["effect_immunities"] = sorted(set(immunities))
    # Paralysis (ghoul, ghast): "Those hit by a ghoul's bite or claw attack
    # must succeed on a DC 12 Fortitude save or be paralyzed for 1d4+1
    # rounds." A hit's rider on every melee natural attack; the engine takes
    # a fixed number of turns, so the dice's average (rounded down) is used.
    for item in items:
        text = re.sub(r"<[^>]+>|\[\[/r |\]\]", "", str((item["data"].get("description") or {}).get("value") or ""))
        m = item["name"] == "Paralysis" and re.search(
            r"DC (\d+) Fortitude save or be paralyzed for (\d+)d(\d+)(?:\s*\+\s*(\d+))? rounds", text)
        if m:
            turns = (int(m[2]) * (int(m[3]) + 1)) // 2 + int(m[4] or 0)
            dc = int(m[1])
            if "Charisma-based" in text:
                # The pack shares one Paralysis item between ghoul and ghast:
                # the DC is worked out as the text says (10 + half Hit Dice +
                # Charisma modifier: ghoul 12, ghast 15).
                dc = 10 + int((attrs.get("hd") or {}).get("total") or 0) // 2 + _mod(data, "cha")
            rider = dict(op="mod", target="other", stat="skip", value=1, turns=turns,
                         save="fort", dc=dc)
            if "lves have immunity" in text:
                # "Elves have immunity to this paralysis": a condition an elf
                # card lists under effect_immunities (creature_card gives it
                # to every card of the elf subtype).
                rider["condition"] = "ghoul_paralysis"
            for rule in abilities.values():
                for e in rule["effects"]:
                    if e.get("op") == "profile" and e.get("power_category") == "natural" \
                            and not e.get("ranged"):
                        e.setdefault("on_hit", []).append(dict(rider))
    # Ability drain or damage on a hit (wraith, spectre, shadow...): "Living
    # creatures hit by a wraith's incorporeal touch attack must succeed on a
    # DC 14 Fortitude save or take 1d6 points of Constitution drain ... the
    # wraith gains 5 temporary hit points." The pack lists every variant's
    # item on each record; the one naming this creature is used.
    scores = {"strength": "str", "dexterity": "dex", "constitution": "con",
              "intelligence": "int", "wisdom": "wis", "charisma": "cha"}
    for item in items:
        text = re.sub(r"<[^>]+>|\[\[/r |\]\]", "", str((item["data"].get("description") or {}).get("value") or ""))
        m = item["type"] == "feat" and re.search(
            r"hit by an? ([^.]*?)'s? ([\w -]+?) attack must succeed on a DC (\d+) Fortitude save or take "
            r"(\d+d\d+) points? of (\w+) (drain|damage)", text)
        if not m or m[5].lower() not in scores or m[1].casefold() != creature["name"].casefold():
            continue
        subs = [dict(op="ability_damage", target="other", ability=scores[m[5].lower()], value=m[4],
                     drain=m[6] == "drain", save="fort", dc=int(m[3]))]
        if "Living creatures" in text:
            # "Living": not undead or constructs (Monster Manual glossary).
            subs[0]["living"] = True
        gain = re.search(r"gains (\d+) temporary hit points", text)
        if gain:
            subs.append(dict(op="mod", target="self", stat="temp_hp", value=int(gain[1]), turns=600,
                             group="d35e." + rule_key(item["name"])))
        for label, rule in abilities.items():
            for e in rule["effects"]:
                if e.get("op") == "profile" and (m[2].casefold() in label.casefold()
                                                 or rule.get("full_round")):
                    e.setdefault("on_hit", []).extend(dict(x) for x in subs)
    # Smite Evil / Smite Good (Monster Manual, celestial and fiendish
    # templates): once a day one normal melee attack deals extra damage equal
    # to the creature's Hit Dice (at most +20) against a foe of that alignment.
    for item in items:
        m = re.fullmatch(r"Smite (Evil|Good)", item["name"])
        first = next((k for k, r in abilities.items() if not r.get("full_round")
                      and r["effects"] and r["effects"][0].get("op") == "profile"
                      and not r["effects"][0].get("ranged")), None)
        if m and first and item["name"] not in abilities:
            dice = int(min(20, max(1, (attrs.get("hd") or {}).get("total") or 1)))
            effect = dict(abilities[first]["effects"][0])
            effect["aligned_dice"] = [dict(alignments=[m[1].lower()], value=f"{dice}d1")]
            abilities[item["name"]] = dict(time="main", cost={item["name"]: 1}, effects=[effect])
            card.setdefault("pools", {})[item["name"]] = {"max": 1, "reset": "day"}
    return card, gaps


# D35E.creatureTypes (Rughalt/D35E@54b36da4 module/config.js:1225-1241) to
# OpenTemple's MonsterCategory names (vendor/opentemple/Core/Systems/D20/
# MonsterCategory.cs:3-20), the engine's card "type" vocabulary.
CREATURE_TYPES = {
    "aberration": "aberration", "animal": "animal", "construct": "construct", "dragon": "dragon",
    "fey": "fey", "humanoid": "humanoid", "magicalBeast": "magical_beast",
    "monstrousHumanoid": "monstrous_humanoid", "ooze": "ooze", "outsider": "outsider",
    "plant": "plant", "undead": "undead", "vermin": "vermin", "giant": "giant",
    "elemental": "elemental",
}


def creature_type(data):
    """The card's {"type", "subtypes"} from D35E's stored totals, or (None, gap).

    data.attributes.creatureType is the actor's resolved type: race item,
    then racial-HD class, then template-HD class (module/actor/entity.js:2257,
    2272, 2276). Upstream defaults a race without one to "humanoid" (2257);
    that default is not copied: a record without a type has none. Subtypes are
    data.details.type, a comma list ("Chaotic, Extraplanar, Good"; "None" for
    none). A token that is not one word ("Evil Chaotic or Lawful", "Augmented
    Magical Beast") is not split into guesses."""
    stored = data["attributes"].get("creatureType")
    if stored not in CREATURE_TYPES:
        return None, "creature type " + str(stored)
    text = str(data.get("details", {}).get("type") or "").strip()
    subtypes = []
    for token in text.split(","):
        token = token.strip()
        if not token or token == "None":
            continue
        if not token.isalpha():
            return None, "creature subtype " + token
        if token.lower() not in subtypes:
            subtypes.append(token.lower())
    return {"type": CREATURE_TYPES[stored], "subtypes": subtypes}, None


def creature_report(name, *, defense, reviewed=False, pack_name="bestiary"):
    """Compile a bestiary creature the way characters.compile_files compiles
    a sheet. defense (hybrid Parry) has no sourced 3.5 conversion, so the
    caller names it; reviewed=True marks the card as accepted as converted
    (its `omitted` list still says what it leaves out). Raises
    Unsupported when the creature does not convert."""
    import tempfile
    import characters

    card, _ = creature_card(name, defense=defense, pack_name=pack_name)
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "d35e-creature.json"
        path.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([path])


def convert_bestiary(pack_name="bestiary"):
    if __package__:
        from .abilities import validate_effect
    else:
        from abilities import validate_effect
    out = []
    seen = set()
    for creature in pack(pack_name):
        name = creature["name"]
        if rule_key(name) in seen:
            out.append(dict(name=name, status="unsupported", tag="source: duplicate name",
                            detail="the first record of this name is converted"))
            continue
        seen.add(rule_key(name))
        try:
            card, gaps = creature_card(name, defense=10, pack_name=pack_name)
            for rule in card["abilities"].values():
                for e in rule["effects"]:
                    validate_effect(e, set())
            out.append(dict(name=name, status="converted", params={}, rule=None,
                            receipt=dict(name=name, sha256=record_digest(creature)),
                            omitted=dict(gaps)))
        except Unsupported as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail))
        except FormulaError as exc:
            out.append(dict(name=name, status="unsupported", tag="formula syntax",
                            detail=str(exc)))
    return out


# --------------------------------------------------------------------------
# Attack and weapon records outside a creature: a profile for a wielder whose
# attack total and damage bonus the sheet supplies, like the control sheets'
# weapons. Damage dice are the record's Medium dice.
# --------------------------------------------------------------------------

WEAPON_CATEGORY = {"light": "light", "1h": "one_hand", "2h": "two_hand"}


def compile_attack(pack_name, name, *, attack, damage_bonus):
    entry = records(pack_name).get(rule_key(name))
    if entry is None:
        raise KeyError(f"no D35E {pack_name} entry {name}")
    if type(attack) is not int or type(damage_bonus) is not int:
        raise ValueError("explicit attack total and damage bonus required")
    data = entry["data"]
    env = environment(1, extra={"size": 0})
    if entry["type"] == "weapon":
        weapon = data.get("weaponData") or {}
        if data.get("weaponSubtype") == "ranged" or weapon.get("range"):
            raise Unsupported("ranged weapon attack")
        if not weapon.get("damageRoll"):
            raise Unsupported("source: weapon without damage")
        dice = evaluate(weapon["damageRoll"], env)
        category = WEAPON_CATEGORY.get(data.get("weaponSubtype"))
        if category is None:
            raise Unsupported("weapon subtype " + str(data.get("weaponSubtype")))
        effect = dict(op="profile", accuracy=attack, dice=dice, bonus=damage_bonus,
                      critical=int(weapon.get("critRange") or 20),
                      multiplier=int(weapon.get("critMult") or 2), power_category=category)
        if (data.get("enh") or 0) or (data.get("damage") or {}).get("parts"):
            raise Unsupported("weapon enhancement or extra damage")
    elif entry["type"] == "attack":
        if data.get("actionType") != "mwak":
            raise Unsupported({"rwak": "ranged weapon attack",
                               "save": "save-based special attack"}.get(
                                   data.get("actionType"),
                                   "attack action " + str(data.get("actionType"))))
        parts = data["damage"]["parts"]
        if not parts:
            raise Unsupported("source: attack without damage")
        if len(parts) > 1:
            raise Unsupported("multiple damage parts")
        dice = evaluate(part_formula(parts[0]), env)
        effect = dict(op="profile", accuracy=attack, dice=dice, bonus=damage_bonus,
                      critical=int(data["ability"].get("critRange") or 20),
                      multiplier=int(data["ability"].get("critMult") or 2),
                      power_category="natural" if data.get("attackType") == "natural"
                      else "one_hand")
        label = part_kind(parts[0])
        if label in ENERGY_IDS:
            effect["damage_kind"] = ENERGY_IDS[label]
        elif not PHYSICAL.match(label or "damage-"):
            raise Unsupported("attack damage type " + label)
    else:
        raise KeyError(f"{name} is not an attack or weapon record")
    if not isinstance(effect["dice"], str):
        raise Unsupported("flat attack damage")
    m = DICE_TEXT.fullmatch(effect["dice"])
    if m and m[2]:
        effect["dice"], effect["bonus"] = m[1], effect["bonus"] + int(m[2])
    rule = dict(time="main", effects=[effect])
    receipt = dict(name=entry["name"], level=1, rounds=0,
                   source=SOURCE + f"{pack_name}.db@" + upstream()["commit"][:12],
                   sha256=record_digest(entry), activation="attack",
                   scope="sheet supplies the attack total and damage bonus")
    return rule, receipt


# Record types that hold no combat rule: tables, journals, loot, scenes.
NOT_RULES = {"loot": "loot", "material": "material", "damage-type": "damage type definition",
             "script": "macro", "trap": "trap", "consumable": "consumable",
             "class": "class or race progression", "race": "class or race progression",
             "npc": "creature"}


def _route(pack_name, entry):
    """One record of any pack, by its structured content."""
    name = entry.get("name", "?")
    kind = entry.get("type")
    data = entry.get("data") or {}
    try:
        if kind is None or "content" in entry and not data:
            raise Unsupported("source: not a rules record (journal, table or scene)")
        if data.get("changes"):
            return _modifier_result(pack_name, entry)
        if kind in ("attack", "weapon"):
            params = dict(attack=5, damage_bonus=2)
            rule, receipt = compile_attack(pack_name, name, **params)
            _validate(rule)
            return dict(name=name, status="converted", kind="attack", params=params,
                        rule=rule, receipt=receipt)
        if kind == "equipment" and (data.get("armor") or {}).get("value"):
            raise Unsupported("armor item (max Dex and check penalty)")
        if kind in NOT_RULES:
            raise Unsupported("source: not a combat rule (" + NOT_RULES[kind] + ")")
        raise Unsupported(PROSE)
    except Unsupported as exc:
        return dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail)
    except FormulaError as exc:
        return dict(name=name, status="unsupported", tag="formula syntax", detail=str(exc))


def convert_pack(pack_name):
    if pack_name in SPELL_PACKS:
        return convert_spells(pack_name=pack_name)
    return [_route(pack_name, entry) for entry in pack(pack_name)]


def compile_entry(pack_name, name, **params):
    """A sheet's {"d35e": name, "pack": pack_name, "params": ...} request.
    Returns the rule, its receipt and the casting record for spells."""
    entry = records(pack_name).get(rule_key(name))
    if entry is None:
        raise KeyError(f"no D35E {pack_name} entry {name}")
    if entry.get("type") == "spell":
        rule, receipt = compile_spell(name, pack_name=pack_name, **params)
        return rule, receipt, dict(level=receipt["spell_level"],
                                   concentration=receipt["concentration"])
    if (entry.get("data") or {}).get("changes") or (
            pack_name == "feats" and pcgen_changes("feats", name) is not None):
        # A feat with no D35E changes compiles from PCGen's typed bonuses,
        # the same route convert_feats takes (compile_modifier).
        rule, receipt = compile_modifier(pack_name, name, **params)
        return rule, receipt, None
    if entry.get("type") in ("attack", "weapon"):
        rule, receipt = compile_attack(pack_name, name, **params)
        return rule, receipt, None
    raise Unsupported(PROSE)


CONVERTERS = {
    "spells": convert_spells,
    "feats": convert_feats,
    "commonbuffs": convert_buffs,
    "conditions": convert_conditions,
    "bestiary": convert_bestiary,
    "summon": lambda: convert_bestiary("summon"),
}
for _name in sorted(json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))["packs"]):
    CONVERTERS.setdefault(_name[:-3], lambda _p=_name[:-3]: convert_pack(_p))


def summary(results):
    tags = Counter(r["tag"] for r in results if r["status"] != "converted")
    return dict(
        total=len(results),
        converted=sum(r["status"] == "converted" for r in results),
        failures=dict(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))),
    )


def markdown(all_results):
    """Generated tables for migration/D35E_IMPORT.md."""
    lines = ["| Pack | Entries | Converted | Source gap | Engine gap |", "|---|---:|---:|---:|---:|"]
    engine = Counter()
    examples = {}
    for pack_name, results in all_results.items():
        s = summary(results)
        source = sum(n for t, n in s["failures"].items() if t.startswith("source:"))
        gap = s["total"] - s["converted"] - source
        lines.append(f"| {pack_name} | {s['total']} | {s['converted']} | {source} | {gap} |")
        for r in results:
            if r["status"] != "converted" and not r["tag"].startswith("source:"):
                engine[r["tag"]] += 1
                examples.setdefault(r["tag"], []).append(r["name"])
    lines += ["", "| Rank | Missing primitive | Entries blocked | Examples |", "|---:|---|---:|---|"]
    ranked = sorted(engine.items(), key=lambda kv: (-kv[1], kv[0]))
    for k, (tag, n) in enumerate(ranked, 1):
        shown = "; ".join(sorted(examples[tag])[:4])
        lines.append(f"| {k} | {tag} | {n} | {shown} |")
    omitted = Counter()
    for results in all_results.values():
        for r in results:
            for tag in r.get("omitted", {}):
                if "source:" not in tag:
                    omitted[tag] += 1
    if omitted:
        lines += ["", "Features left out of converted creatures (each creature counted once per "
                  "feature, listed in its card's `omitted`):", "",
                  "| Rank | Missing primitive | Creatures |", "|---:|---|---:|"]
        ranked = sorted(omitted.items(), key=lambda kv: (-kv[1], kv[0]))
        for k, (tag, n) in enumerate(ranked, 1):
            lines.append(f"| {k} | {tag} | {n} |")
    for pack_name, results in all_results.items():
        names = sorted(r["name"] for r in results if r["status"] == "converted")
        if pack_name in CREATURE_PACKS:
            lines += ["", f"Converted {pack_name}: {len(names)} creatures (see `--json`)."]
            continue
        if pack_name == "conditions":
            missing = sorted(f"{r['name']} ({r['tag']})" for r in results
                             if r["status"] != "converted")
            bound = sorted(r["name"] for r in results if r["status"] == "converted" and not r["rule"])
            modifiers = sorted(r["name"] for r in results if r["status"] == "converted" and r["rule"])
            lines += ["", "Conditions bound to engine state: " + ", ".join(bound) + ".",
                      "", "Conditions converted to encounter modifiers: " + (", ".join(modifiers) or "none") + ".",
                      "", "Conditions not executable, with the first arcanum operation the "
                      "engine lacks: " + "; ".join(missing) + "."]
        else:
            lines += ["", f"Converted {pack_name}: " + (", ".join(names) or "none") + "."]
    return chr(10).join(lines)


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", choices=sorted(CONVERTERS))
    parser.add_argument("--json", action="store_true", help="every entry's result")
    parser.add_argument("--markdown", action="store_true", help="tables for D35E_IMPORT.md")
    args = parser.parse_args()
    names = [args.pack] if args.pack else sorted(CONVERTERS)
    results = {name: CONVERTERS[name]() for name in names}
    if args.json:
        print(json.dumps(results, indent=1))
    elif args.markdown:
        print(markdown(results))
    else:
        print(json.dumps({name: summary(r) for name, r in results.items()}, indent=2))


if __name__ == "__main__":
    main()
