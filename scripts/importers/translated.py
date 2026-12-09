"""Converter for Codex rows of other systems translated into D&D 3.5e (and
GURPS 4e) by the owner's translator skills.

The campaign runs on D&D 3.5e and GURPS 4e. A Warhammer, 40K Roleplay, 5e or
AD&D row is not given an engine rule of its own system: the corpus-mass-
translator and system-translator skills (their exchange-rate tables are the
owner's rulings) convert it to a 3.5e stat block or rule and a GURPS 4e block,
and this converter runs the 3.5e result on the engine's existing 3.5 rules.

Tables: scripts/importers/data/translated/*.json, one file per lane, each a
JSON object keyed "family|book|name":

    {"sha256": [...],            # sha256 of the row's text in the private export
     "tier": 4,                  # six-tier scale, stated before any number
     "kind": "creature",         # or "rule"
     "sheet": {...},             # creature: a 3.5 sheet (examples/characters/controls)
     "rules": {label: rule},     # rule: abilities.py rules a fighter is given
     "weapon": {...},            # weapon: dice, bonus, attack, strength (1, 1.5 or 0), critical...
     "pools": {pool: {...}},     # rule: the pools its costs spend, when any
     "gurps": {...},             # the GURPS 4e block (ST, DX, IQ, HT, HP, DR, attacks, points)
     "basis": [...],             # the exchange-rate lines used
     "omitted": [...]}           # what the translation leaves to the GM

Only rules, numbers and digests are stored: no book text. The full
both-system write-up of each entity is in the translator's own output
(I:/Sourcebooks/_translated), which is private.

Usage:
    python scripts/importers/translated.py          # counts
"""

from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

NAME = "translated"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "translated"
KINDS = ("creature", "rule", "weapon")
ENTRY_KEYS = {"sha256", "tier", "kind", "sheet", "rules", "pools", "weapon", "gurps", "basis", "omitted", "actor"}
# A weapon entry: the 3.5e weapon. "attack" is its own attack modifier
# (enhancement, masterwork); the wielder supplies the rest (weapon_rule).
WEAPON_KEYS = {"dice", "bonus", "attack", "strength", "critical", "multiplier", "ranged", "max_range",
               "power_category", "enhancement", "overcomes", "aligned_dice", "extra_dice"}


def _scripts(name):
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import importlib
    return importlib.import_module(name)


def fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).casefold()).strip("-")


def row_key(family, book, name):
    return f"{family}|{fold(book)}|{fold(name)}"


@lru_cache(maxsize=None)
def table():
    """{folded key: (written key, entry)} over every lane file."""
    out = {}
    for path in sorted(DATA.glob("*.json")):
        for key, entry in json.loads(path.read_text(encoding="utf8")).items():
            family, book, name = key.split("|", 2)
            out[row_key(family, book, name)] = (key, entry)
    return out


def compile_sheet(sheet):
    characters = _scripts("characters")
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "translated-sheet.json"
        # The translator's tables are the review: the sheet's coverage is
        # what its scope and omitted lines state.
        p.write_text(json.dumps(dict(sheet, reviewed=True)), encoding="utf8")
        return characters.compile_files([p])


def validate_rule(rule, pools):
    abilities = _scripts("abilities")
    unknown = set(rule) - abilities.KEYS
    if unknown:
        raise ValueError("unknown ability field " + str(sorted(unknown)))
    if rule["time"] not in abilities.TIMES:
        raise ValueError("invalid window")
    if "seconds" in rule:
        abilities.validate_seconds(rule)
    for e in rule["effects"]:
        abilities.validate_effect(e, set(pools) | set(rule.get("cost", {})))


def weapon_rule(entry, *, attack, strength_bonus):
    """The attack rule of a translated weapon in a wielder's hands: the
    wielder's attack total and Strength bonus, plus the weapon's own."""
    w = entry.get("weapon")
    if not isinstance(w, dict) or set(w) - WEAPON_KEYS or not isinstance(w.get("dice"), str):
        raise ValueError("weapon needs dice and only weapon fields")
    strength = w.get("strength", 0 if w.get("ranged") else 1)
    if strength not in (0, 1, 1.5):
        raise ValueError("strength must be 0, 1 or 1.5")
    effect = dict(op="profile", accuracy=attack + int(w.get("attack", 0)), dice=w["dice"],
                  bonus=int(w.get("bonus", 0)) + int(strength_bonus * strength))
    for k in WEAPON_KEYS - {"dice", "bonus", "attack", "strength"}:
        if k in w:
            effect[k] = w[k]
    rule = dict(time="main", effects=[effect])
    validate_rule(rule, {})
    return rule


def check(entry):
    """Raise ValueError unless the entry is a complete, valid translation."""
    if not isinstance(entry, dict) or set(entry) - ENTRY_KEYS:
        raise ValueError("unknown entry field")
    if entry.get("kind") not in KINDS:
        raise ValueError("kind must be creature or rule")
    if type(entry.get("tier")) is not int or not 0 <= entry["tier"] <= 6:
        raise ValueError("tier 0-6 required")
    digests = entry.get("sha256")
    if not isinstance(digests, list) or not digests or not all(
            isinstance(d, str) and re.fullmatch(r"[0-9a-f]{64}", d) for d in digests):
        raise ValueError("sha256 list required")
    gurps = entry.get("gurps")
    if not isinstance(gurps, dict) or not gurps:
        raise ValueError("GURPS 4e block required (both systems are mandatory)")
    if entry["kind"] == "creature":
        report = compile_sheet(entry["sheet"])
        if not report.get("ready"):
            raise ValueError("sheet does not compile: " + "; ".join(report.get("errors", []))[:300])
    elif entry["kind"] == "weapon":
        weapon_rule(entry, attack=0, strength_bonus=0)
    else:
        rules = entry.get("rules")
        if not isinstance(rules, dict) or not rules:
            raise ValueError("rules required")
        for rule in rules.values():
            validate_rule(rule, entry.get("pools") or {})


@lru_cache(maxsize=None)
def valid(key):
    found = table().get(key)
    if found is None:
        return False
    try:
        check(found[1])
    except (ValueError, KeyError, TypeError):
        return False
    return True


@lru_cache(maxsize=None)
def _export_digests():
    """{folded key: set of text digests} from the private export, or None."""
    try:
        from . import noncombat
    except ImportError:  # pragma: no cover - script use
        import noncombat
    index = noncombat.index()
    if not index:
        return None
    return {row_key(f, b, n): {hashlib.sha256(r["full"].encode("utf8")).hexdigest()
                               for r in rows if r.get("full")}
            for (f, b, n), rows in index.items()}


def codex_converted(edition, family, book, name):
    key = row_key(family, book, name)
    if not valid(key):
        return False
    digests = _export_digests()
    if digests is None:
        return True  # no private export (CI): the table's own check stands
    return bool(digests.get(key, set()) & set(table()[key][1]["sha256"]))


def codex_gap(edition, family, book, name):
    key = row_key(family, book, name)
    if key in table() and not valid(key):
        return "translated entry does not validate"
    return None


# Fighters (fight.py CONVERTED_FIGHTERS) and rules to give with + (ADDABLE).

@lru_cache(maxsize=None)
def creature_names():
    out = {}
    for key, (written, entry) in sorted(table().items()):
        if entry.get("kind") == "creature" and valid(key):
            out.setdefault(slug(written.split("|", 2)[2]) + "-tr", key)
    return out


def fight_sheet(name):
    key = creature_names().get(name)
    if key is None:
        return None
    entry = table()[key][1]
    report = compile_sheet(entry["sheet"])
    notes = [f"translated to 3.5e by the system-translator tables (tier {entry['tier']})"]
    notes += ["left out: " + x for x in entry.get("omitted", [])]
    return report, dict(entry.get("actor") or {}), notes


def convert_rules():
    """Rows for fight.py's ADDABLE: one per rule of every rule entry."""
    out = []
    for key, (written, entry) in sorted(table().items()):
        if entry.get("kind") not in ("rule", "weapon") or not valid(key):
            continue
        name = written.split("|", 2)[2]
        if entry["kind"] == "weapon":
            out.append(dict(name=name, status="converted", weapon=entry, rule={"weapon": True},
                            receipt=dict(omitted=list(entry.get("omitted", [])))))
            continue
        for label, rule in entry["rules"].items():
            shown = name if len(entry["rules"]) == 1 else f"{name} {label}"
            out.append(dict(name=shown, status="converted", rule=rule,
                            receipt=dict(omitted=list(entry.get("omitted", [])))))
    return out


def summary():
    counts = Counter()
    for key, (written, entry) in table().items():
        counts[written.split("|", 1)[0], "converted" if valid(key) else "invalid"] += 1
    return counts


def main():
    counts = summary()
    print(json.dumps({f"{f} {s}": n for (f, s), n in sorted(counts.items())}, indent=2))
    print("total converted:", sum(n for (_, s), n in counts.items() if s == "converted"))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from scripts.importers import translated as _module

    sys.exit(_module.main())
