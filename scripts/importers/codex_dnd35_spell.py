"""Codex D&D 3.5 spells and epic spells as executable engine rules.

Source: the owner's private full-text Codex export (engine_data.json, rows
with fam "spell" or "epic_spell" and sys "D&D 3.5e"). Spell entries are prose,
so they are not parsed at run time. Each row was translated by hand, in
batches, into the scripts/abilities.py vocabulary and stored as a committed
table (data/codex_dnd35_spell/rules.json):

    {"<family>|<book>|<name>": {"sha256": <sha256 of the row's full text>,
                                "spell_level": <lowest listed level>,
                                "rule": <rule template>, "params": [...]}}

A row whose casting time is longer than a standard action carries
"cast_rounds": N (SRD 3.5 "Casting Time": 1 round, N rounds, 1 minute = 10
rounds, 10 minutes = 100, 1 hour = 600). One round is a full-round action
(the rule's "full_round"); two or more are the engine's multi-round casting
(abilities.validate_seconds: "seconds" N with "cast_concentration", the
caster's Concentration bonus and the spell level, for the SRD 3.5
Concentration check on damage while casting).

A translated row may list under "omitted" what its text offers that the rule
leaves out (a summoning spell's lower-level options: its rule summons one
creature the encounter declares); the receipt carries it.

A row whose text needs a mechanic the engine lacks carries "gap" instead of
"rule" (for example "needs primitive: one save for several effects"). The
table holds engine rules and a digest of each source text, never the text.

Rule templates are ordinary rules with cast-time placeholders:

    "$level" "$dc" "$attack"           the cast parameters
    "$energy"                          an energy type the caster picks from
                                       the entry's "choices" (energy vortex)
    "overcome.$alignment"              a stat naming the alignment the caster
                                       picks from the entry's "choices"
                                       (align weapon: the weapon overcomes
                                       DR of that alignment, abilities
                                       DR_BYPASS)
    "$ability"                         an ability score the caster picks from
                                       the entry's "choices" (lesser
                                       restoration: the score it heals)
    {"$per": {"per": 1, "every": 2, "max": 5, "min": 1, "base": 0, "shift": 0}}
        -> clamp(base + per * ((level - shift) // every), min, max)
    {"$dice": {"n": <int or $per>, "d": 6, "plus": <int or $per>}}
        -> "NdS+P" (an integer when no dice remain)
    {"$range": "close" | "medium" | "long" | <feet>}
        -> feet at the caster level (SRD 3.5 range categories)
    {"$turns": {<$per fields>, "unit": 1 | 10 | 600}}
        -> rounds: 1 a round, 10 a minute, 600 an hour
    {"$offsets": <int or $per>}
        -> that many attacks at the full bonus (one per ray)

Casts use the contract of scripts/d35e_import.compile_spell: explicit caster
level, effective spell level, Concentration bonus, a positive slot cost, and
an attack bonus or save DC only when the rule uses one.

    rule, receipt = codex_dnd35_spell.compile_entry(
        "Ice Dagger", 9, spell_level=1, concentration=12,
        cost={"slot1": 1}, attack=6)

A sheet opts in with {"codex_spell": "<name>", "params": {...}} once the
sheet registry (scripts/importers/__init__.py SHEET_KEYS) lists "codex_spell";
until then ``--sheet`` writes a sheet with the compiled rules inlined.

    python scripts/importers/codex_dnd35_spell.py                 # summary
    python scripts/importers/codex_dnd35_spell.py --check EXPORT  # digests
    python scripts/importers/codex_dnd35_spell.py --sheet "Incendiary Surge,Deific Vengeance" \
        --level 9 --out my-caster.json

The written sheet inlines compiled rules, so it carries no ``castings``
(Concentration data), which a cast needs; a fight that casts from it needs
the "codex_spell" sheet key route (#225), which supplies them.
"""

import argparse
import copy
import hashlib
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
    __package__ = "scripts.importers"

NAME = "codex_dnd35_spell"
FAMILIES = ("spell", "epic_spell")
EDITION = "35"
DATA = Path(__file__).resolve().parent / "data" / "codex_dnd35_spell"
RULES = DATA / "rules.json"
EPIC_LEVEL = 21
PARAMS = ("level", "spell_level", "concentration", "cost", "attack", "dc", "energy", "alignment",
          "ability")


class Unsupported(ValueError):
    pass


def key(name):
    return " ".join(str(name).casefold().split())


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


@lru_cache(maxsize=1)
def table():
    return json.loads(RULES.read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def by_name():
    out = {}
    for k in table():
        family, book, name = k.split("|", 2)
        out.setdefault(key(name), []).append(k)
    return out


# --- templates ----------------------------------------------------------------


def _per(spec, level):
    unknown = set(spec) - {"per", "every", "max", "min", "base", "shift"}
    if unknown:
        raise ValueError("unknown $per fields " + str(sorted(unknown)))
    steps = max(0, level - spec.get("shift", 0)) // spec.get("every", 1)
    value = spec.get("base", 0) + spec.get("per", 1) * steps
    value = max(spec.get("min", 1), value)
    if "max" in spec:
        value = min(spec["max"], value)
    return value


def range_feet(code, level):
    if isinstance(code, int):
        return code
    if code == "close":
        return 25 + 5 * (level // 2)
    if code == "medium":
        return 100 + 10 * level
    if code == "long":
        return 400 + 40 * level
    raise ValueError("unknown range " + str(code))


def resolve(x, env):
    """Evaluate a rule template at a cast's parameters."""
    level = env["level"]
    if isinstance(x, str) and x.startswith("$"):
        name = x[1:]
        if env.get(name) is None:
            raise ValueError(f"this spell needs an explicit {name}")
        return env[name]
    if isinstance(x, str) and ".$" in x:
        head, _, name = x.partition(".$")
        if env.get(name) is None:
            raise ValueError(f"this spell needs an explicit {name}")
        return f"{head}.{env[name]}"
    if isinstance(x, list):
        return [resolve(v, env) for v in x]
    if not isinstance(x, dict):
        return x
    if len(x) == 1:
        (k, v), = x.items()
        if k == "$per":
            return _per(v, level)
        if k == "$range":
            return range_feet(v, level)
        if k == "$turns":
            v = dict(v)
            unit = v.pop("unit", 1)
            return _per(v, level) * unit
        if k == "$offsets":
            return [0] * resolve(v, env)
        if k == "$dice":
            n = resolve(v["n"], env)
            plus = resolve(v.get("plus", 0), env)
            if n < 1:
                return plus
            return f"{n}d{v['d']}" + (f"+{plus}" if plus else "")
    return {k: resolve(v, env) for k, v in x.items()}


def _uses(x, name):
    if isinstance(x, str):
        return x == "$" + name or x.endswith(".$" + name)
    if isinstance(x, list):
        return any(_uses(v, name) for v in x)
    if isinstance(x, dict):
        return any(_uses(v, name) for v in x.values())
    return False


# --- validation ---------------------------------------------------------------


def validate_rule(rule, pools):
    from abilities import KEYS, TIMES, validate_effect, validate_seconds

    if "seconds" in rule:
        validate_seconds(rule)

    unknown = set(rule) - KEYS
    if unknown:
        raise ValueError("unknown rule keys " + str(sorted(unknown)))
    if rule.get("time") not in TIMES:
        raise ValueError("invalid time " + str(rule.get("time")))
    if not rule.get("effects"):
        raise ValueError("rule without effects")
    for e in rule["effects"]:
        validate_effect(e, set(pools))


def scope_of(rule):
    parts = []
    for e in rule["effects"]:
        who = "enemy" if e.get("target") == "other" else "caster"
        if e["op"] == "summon":
            n = e.get("count", 1)
            parts.append(("one creature" if n == 1 else f"{n} creatures") + " the encounter declares"
                         + (" while the caster concentrates" if "concentration" in e else ""))
        elif e["op"] == "profile":
            n = len(e.get("offsets", [0]))
            kind = "ranged touch" if e.get("ranged") else "melee touch"
            parts.append(f"{kind} attack" + (f" x{n}" if n > 1 else ""))
        elif e["op"] == "area":
            # abilities.validate_area: what it lays, when it acts, how it moves.
            kind = "area" if e["effects"] else "cloud (" + ", ".join(e["tags"]) + ")"
            ops = ", ".join(dict.fromkeys(x["op"] for x in e["effects"]))
            when = ("on each enemy that starts its turn inside" if e.get("pulse") == "occupant"
                    else "on each enemy inside when cast and at each of the caster's turn starts")
            if e.get("enter"):
                when += ", and on each enemy that enters it"
            moves = (f"; drifts {e['drift']} ft. a round" if "drift" in e
                     else f"; moves {e['seek']} ft. a round toward the nearest living creature"
                     if "seek" in e else "")
            parts.append(f"{e['radius']}-ft.-radius {kind} on the "
                         + ("enemy" if e.get("center") == "other" else "caster")
                         + (f" ({ops})" if ops else "")
                         + (f" for {e['rounds']} rounds" if "rounds" in e else "")
                         + (", " + when + moves if ops else ""))
        elif "cone" in e:
            parts.append(f"{e['cone']}-ft. cone")
        elif "line" in e:
            parts.append(f"{e['line']}-ft. line")
        elif "radius" in e:
            parts.append(f"{e['radius']}-ft. burst on the "
                         + ("enemy" if e.get("center") == "other" else "caster"))
        else:
            parts.append(f"{e['op']} on the {who}")
    return "; ".join(dict.fromkeys(parts))


# --- entries ------------------------------------------------------------------


def find(name, book=None, family=None):
    """The table key for a spell name (and optional book or family)."""
    keys = by_name().get(key(name), [])
    if book is not None:
        keys = [k for k in keys if k.split("|", 2)[1] == book]
    if family is not None:
        keys = [k for k in keys if k.split("|", 2)[0] == family]
    ruled = [k for k in keys if "rule" in table()[k]]
    if ruled:
        return ruled[0]
    if keys:
        return keys[0]
    raise KeyError(f"no Codex 3.5 spell {name}" + (f" in {book}" if book else ""))


TRADITIONS = ("arcane", "divine")


def tag_effects(effects, tags):
    """Mark the effects a spellcasting modifier reads (a save DC, spell
    resistance or a ray's caster level check) with the spell's tags."""
    for e in effects:
        if {"dc", "sr", "ray_cl"} & set(e):
            e["spell"] = list(tags)
        for k in ("on_hit", "contact"):
            if isinstance(e.get(k), list):
                tag_effects(e[k], tags)


def lasting(e):
    """An effect's duration in rounds: its ``turns``; an entanglement's
    ``rounds``; a persistent area's ``rounds``, or longer when an effect it
    lays outlasts it (Shadow Binding: a one-round burst whose entanglement
    lasts 1 round/level)."""
    if e["op"] == "area":
        return max([e.get("rounds", 0)] + [lasting(x) for x in e["effects"]])
    if e["op"] == "entangle":
        return e.get("rounds", 0)
    return e.get("turns", 0)


def compile_entry(name, level, *, spell_level, concentration, cost, attack=None, dc=None,
                  energy=None, book=None, family=None, tradition=None, alignment=None,
                  ability=None):
    """Compile one translated row at a caster level. Returns (rule, receipt).
    ``tradition`` (arcane or divine: the casting class) joins the row's
    school and descriptor tags on the effects spellcasting modifiers read."""
    if tradition is not None and tradition not in TRADITIONS:
        raise ValueError("tradition must be arcane or divine")
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(spell_level) is not int or not 0 <= spell_level <= 10:
        raise ValueError("invalid effective spell level")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if not isinstance(cost, dict) or not cost or any(
        type(n) is not int or n < 1 for n in cost.values()
    ):
        raise ValueError("explicit positive casting cost required")
    k = find(name, book, family)
    entry = table()[k]
    if "rule" not in entry:
        raise Unsupported(entry.get("gap", "not translated"))
    template = entry["rule"]
    for p, value in (("attack", attack), ("dc", dc)):
        if _uses(template, p):
            if type(value) is not int:
                raise ValueError(f"explicit {'touch attack bonus' if p == 'attack' else 'save DC'} required")
        elif value is not None:
            raise ValueError(f"this spell does not use {'an attack bonus' if p == 'attack' else 'a save DC'}")
    choices = entry.get("choices", {}).get("energy")
    if choices:
        if energy not in choices:
            raise ValueError("choose an energy type: " + ", ".join(choices))
    elif energy is not None:
        raise ValueError("this spell has no energy choice")
    aligned = entry.get("choices", {}).get("alignment")
    if aligned:
        if alignment not in aligned:
            raise ValueError("choose an alignment: " + ", ".join(aligned))
    elif alignment is not None:
        raise ValueError("this spell has no alignment choice")
    scores = entry.get("choices", {}).get("ability")
    if scores:
        if ability not in scores:
            raise ValueError("choose an ability score: " + ", ".join(scores))
    elif ability is not None:
        raise ValueError("this spell has no ability score choice")
    env = dict(level=level, attack=attack, dc=dc, energy=energy, alignment=alignment,
               ability=ability)
    rule = resolve(copy.deepcopy(template), env)
    rule["manual"] = True
    rule["cost"] = dict(cost)
    if rule.get("time") == "main":
        rule["provokes"] = "cast a spell (1 action casting time)"
    rounds_cast = entry.get("cast_rounds")
    if rounds_cast is not None:
        if rule.get("time") != "main" or type(rounds_cast) is not int or rounds_cast < 1:
            raise ValueError("cast_rounds needs a main-action rule and a positive round count")
        if rounds_cast == 1:
            rule["full_round"] = True
        else:
            rule.pop("full_round", None)
            rule["seconds"] = rounds_cast
            rule["cast_concentration"] = dict(bonus=concentration, spell_level=spell_level)
    tags = ([tradition] if tradition else []) + entry.get("tags", [])
    if energy and entry.get("choices", {}).get("energy"):
        tags = [t for t in tags if t not in entry["choices"]["energy"]] + [energy]
    if alignment and aligned:
        tags = [t for t in tags if t not in aligned] + [alignment]
    tag_effects(rule["effects"], tags)
    validate_rule(rule, cost)
    family_, book_, name_ = k.split("|", 2)
    rounds = max([lasting(e) for e in rule["effects"]] + [0])
    receipt = dict(
        name=name_,
        book=book_,
        family=family_,
        level=level,
        rounds=rounds,
        source="Codex export row (private full text); rule table "
               "scripts/importers/data/codex_dnd35_spell/rules.json",
        sha256=entry["sha256"],
        activation="spell",
        spell_level=spell_level,
        concentration=concentration,
        scope=scope_of(rule),
        converter="codex_spell",
    )
    if rounds_cast is not None:
        receipt["casting_rounds"] = rounds_cast
    if entry.get("omitted"):
        receipt["omitted"] = list(entry["omitted"])
    return rule, receipt


def casting(receipt):
    return dict(level=receipt["spell_level"], concentration=receipt["concentration"])


def sample_params(k):
    """A representative cast: the lowest caster level for the spell's level
    (2 x level - 1, 21 for epic spells), DC 13 + spell level, touch attack
    level // 2 + 3."""
    entry = table()[k]
    family = k.split("|", 1)[0]
    sl = entry.get("spell_level", 1)
    level = EPIC_LEVEL if family == "epic_spell" else max(1, 2 * sl - 1)
    params = dict(level=level, spell_level=min(sl, 10), concentration=level + 3,
                  cost={"slot": 1})
    rule = entry.get("rule", {})
    if _uses(rule, "dc"):
        params["dc"] = 13 + sl
    if _uses(rule, "attack"):
        params["attack"] = level // 2 + 3
    if entry.get("choices", {}).get("energy"):
        params["energy"] = entry["choices"]["energy"][0]
    if entry.get("choices", {}).get("alignment"):
        params["alignment"] = entry["choices"]["alignment"][0]
    if entry.get("choices", {}).get("ability"):
        params["ability"] = entry["choices"]["ability"][0]
    return params


@lru_cache(maxsize=None)
def result(k):
    """("converted", None) or ("gap", reason) for one table key."""
    entry = table()[k]
    if "rule" not in entry:
        return "gap", entry.get("gap", "not translated")
    family, book, name = k.split("|", 2)
    try:
        compile_entry(name, book=book, family=family, **sample_params(k))
    except (Unsupported, ValueError, KeyError) as exc:
        return "gap", "rule does not compile: " + str(exc)
    return "converted", None


# --- codex plug-in ------------------------------------------------------------


@lru_cache(maxsize=None)
def covered_elsewhere(family, book, name):
    """Rows another converter makes executable stay with it."""
    from scripts import d35e_import
    from . import converters

    if d35e_import.codex_converted(family, book, name):
        return True
    for module in converters():
        if module.NAME == NAME or getattr(module, "SECONDARY", False):
            continue
        if module.codex_converted(EDITION, family, book, name):
            return True
    return False


def codex_converted(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return False
    k = row_key(family, book, name)
    if k not in table() or result(k)[0] != "converted":
        return False
    return not covered_elsewhere(family, book, name)


def codex_gap(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return None
    k = row_key(family, book, name)
    if k not in table():
        return None
    status, gap = result(k)
    return gap if status == "gap" else None


# --- export check, report, sheets ---------------------------------------------


def check(export):
    """Compare the table's digests with a Codex export. Returns (matched,
    differing keys, keys missing from the export)."""
    from scripts import rule_sources

    seen = {}
    for row in rule_sources.exported(export):
        if row.get("fam") in FAMILIES and rule_sources.edition(row.get("sys", "")) == EDITION:
            if row.get("full"):
                seen[row_key(row["fam"], row.get("book"), row["name"])] = hashlib.sha256(
                    row["full"].encode()).hexdigest()
    differ = sorted(k for k, e in table().items() if k in seen and seen[k] != e["sha256"])
    missing = sorted(k for k in table() if k not in seen)
    return len(table()) - len(differ) - len(missing), differ, missing


def summary():
    counts = Counter()
    gaps = Counter()
    kinds = Counter()
    for k in table():
        status, gap = result(k)
        counts[k.split("|", 1)[0], status] += 1
        if gap:
            gaps[gap] += 1
        else:
            for e in table()[k]["rule"]["effects"]:
                kinds[effect_kind(e)] += 1
    return dict(
        rows=len(table()),
        converted={f: counts[f, "converted"] for f in FAMILIES},
        gaps={f: counts[f, "gap"] for f in FAMILIES},
        effect_kinds=dict(kinds.most_common()),
        top_gaps=dict(gaps.most_common(25)),
    )


def effect_kind(e):
    if e["op"] == "profile":
        return "ray" if e.get("ranged") else "melee touch"
    if e["op"] == "energy":
        if "cone" in e:
            return "energy cone"
        if "line" in e:
            return "energy line"
        if "radius" in e:
            return "energy burst"
        return "energy single"
    if e["op"] == "mod":
        return "debuff" if e.get("target") == "other" else "buff"
    return e["op"]


def markdown():
    s = summary()
    lines = ["| Family | Rows | Converted | Gap |", "|---|---:|---:|---:|"]
    for f in FAMILIES:
        lines.append(f"| {f} | {s['converted'][f] + s['gaps'][f]} | {s['converted'][f]} | {s['gaps'][f]} |")
    lines += ["", "| Effect kind | Effects |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in s["effect_kinds"].items()]
    lines += ["", "| Gap | Rows |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in s["top_gaps"].items()]
    return "\n".join(lines)


def sheet(names, level, base=ROOT / "examples" / "characters" / "controls" / "evoker.json"):
    """An evoker sheet raised to ``level`` with the named spells inlined as
    compiled rules (one slot pool per spell level)."""
    out = json.loads(Path(base).read_text(encoding="utf8"))
    out["name"] = "Codex caster"
    out["status"] = "Codex spell test sheet (constructed)"
    staff = out["abilities"]["Quarterstaff"]
    out["abilities"] = {}
    out["pools"] = {}
    receipts = []
    for name in names:
        k = find(name)
        params = sample_params(k)
        sl = params["spell_level"]
        params.update(level=max(level, params["level"]), concentration=max(level, params["level"]) + 3,
                      cost={f"slot{sl}": 1})
        if "dc" in params:
            params["dc"] = 13 + sl
        if "attack" in params:
            params["attack"] = params["level"] // 2 + 3
        rule, receipt = compile_entry(k.split("|", 2)[2], book=k.split("|", 2)[1],
                                      family=k.split("|", 1)[0], **params)
        rule["adaptive_use"] = True
        out["abilities"][receipt["name"]] = rule
        out["pools"].setdefault(f"slot{sl}", {"max": 3, "reset": "day"})
        receipts.append(receipt)
    # The automatic fighter tries abilities in sheet order, so the staff goes
    # last: listed first, it would be swung every round and no spell cast.
    out["abilities"]["Quarterstaff"] = staff
    out["codex_receipts"] = receipts
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", type=Path, help="Codex export to compare digests against")
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--sheet", help="comma-separated spell names for a test sheet")
    ap.add_argument("--level", type=int, default=9)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.check:
        ok, differ, missing = check(args.check)
        print(json.dumps(dict(matched=ok, differ=differ, missing=missing), indent=2))
        return 1 if differ else 0
    if args.sheet:
        out = sheet([n.strip() for n in args.sheet.split(",") if n.strip()], args.level)
        out.pop("codex_receipts")
        text = json.dumps(out, indent=2)
        if args.out:
            args.out.write_text(text, encoding="utf8")
        else:
            print(text)
        return 0
    print(markdown() if args.markdown else json.dumps(summary(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
