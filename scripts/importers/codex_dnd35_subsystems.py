"""Codex 3.5 subsystem entries made executable: psionic powers, Tome of
Battle maneuvers, shadow mysteries, truename utterances, Incarnum soulmelds
and Pact Magic vestiges.

These are prose rows of the owner's Codex build. Prose does not parse
reliably, so each row was translated by hand into the effect vocabulary of
scripts/abilities.py (codex_dnd35_subsystems_lib/<family>.py) and the result
is committed as a data table:

    scripts/importers/data/codex_dnd35_subsystems/rules.json
        {"<family>|<book>|<name>": {"sha256": <sha256 of the row's full text>,
                                    "rule": {...}, "params": [...],
                                    "omits": [...]}}
    scripts/importers/data/codex_dnd35_subsystems/gaps.json
        {"<family>|<book>|<name>": {"sha256": ..., "gap": "needs primitive: ..."}}

The table holds engine rules and a receipt hash, never source text. With the
private export (--export), every row's text is hashed and compared to the
receipt, so a changed row is refused rather than silently reused. Without it
the committed table is used as is.

A rule's numbers may be templates over the sheet's parameters ("{attack}",
"{13+str}", "{dice(1,6,level)}"); compile_entry evaluates them. Rows the
PRC8 converters already make executable stay with them.

Usage:
    python scripts/importers/codex_dnd35_subsystems.py                 # counts
    python scripts/importers/codex_dnd35_subsystems.py --markdown
    python scripts/importers/codex_dnd35_subsystems.py --build --export PATH
    python scripts/importers/codex_dnd35_subsystems.py --sheet power "Energy Ray" > s.json
"""

import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from .codex_dnd35_subsystems_lib import expr, translations
else:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from codex_dnd35_subsystems_lib import expr, translations

NAME = "codex_dnd35_subsystems"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "codex_dnd35_subsystems"
RULES = DATA / "rules.json"
GAPS = DATA / "gaps.json"
FAMILIES = translations.BOOKS
PP = "pp"
MYSTERY_POOL = "mystery"
ABILITY_CHOICES = ("str", "dex", "con", "int", "wis", "cha")
CONTROL = ROOT / "examples" / "characters" / "controls" / "hobgoblin-warrior.json"


class SourceChanged(ValueError):
    pass


def engine_module(name):
    import importlib
    if __package__ and __package__.startswith("scripts."):
        return importlib.import_module("scripts." + name)
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    return importlib.import_module(name)


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------- table


@lru_cache(maxsize=1)
def table():
    return json.loads(RULES.read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def gaps():
    return json.loads(GAPS.read_text(encoding="utf8"))


def export_rows(path):
    rule_sources = engine_module("rule_sources")
    for row in rule_sources.exported(path):
        if rule_sources.edition(row["sys"]) == "35" and row["fam"] in FAMILIES \
                and translations.book_ok(row["fam"], row.get("book")):
            yield row


def verify(path):
    """Refuse any table entry whose Codex row text changed. Returns the
    number of entries checked."""
    seen = {}
    for row in export_rows(path):
        if row.get("full"):
            seen[row_key(row["fam"], row["book"], row["name"])] = digest(row["full"])
    checked = 0
    for source in (table(), gaps()):
        for key, entry in source.items():
            if key not in seen:
                raise SourceChanged("row no longer in the export: " + key)
            if seen[key] != entry["sha256"]:
                raise SourceChanged("row text changed: " + key)
            checked += 1
    return checked


def build(path):
    """Write rules.json and gaps.json from the hand translations, hashing
    each row's text in the export. Rows the PRC8 converters own are left out."""
    rules, missing = {}, {}
    found = set()
    for row in export_rows(path):
        if not row.get("full"):
            continue
        key = row_key(row["fam"], row["book"], row["name"])
        if prc8_owned("35", row["fam"], row["book"], row["name"]):
            continue
        value = translations.lookup(row["fam"], row["name"])
        if value is None:
            continue
        found.add((row["fam"], translations.norm(row["name"])))
        sha = digest(row["full"])
        rule, omits = value
        if isinstance(rule, str):
            missing[key] = dict(sha256=sha, gap=str(rule))
            continue
        rule = copy.deepcopy(rule)
        level = rule.pop("__level__", None)
        for sub in ([] if "effects" in rule else rule.values()):
            level = sub.pop("__level__", level)
        entry = dict(sha256=sha, rule=rule, params=sorted(expr.used(rule)))
        if level is not None:
            entry["spell_level"] = level
        if omits:
            entry["omits"] = list(omits)
        try:
            check_entry(row["fam"], entry)
        except (ValueError, KeyError, TypeError) as exc:
            missing[key] = dict(sha256=sha, gap="engine validation: " + str(exc))
            continue
        if row["fam"] == "power":
            # A power's discipline and descriptors (compile_entry's "spell"
            # tags): a rebuild writes them, so it never drops them.
            named = _sibling("_spell_tags").tags(row["full"], row["name"])
            if named:
                entry["tags"] = named
        rules[key] = entry
    unused = {(f, n) for f, n in translations.names() if (f, translations.norm(n)) not in found}
    RULES.write_text(json.dumps(rules, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                     encoding="utf8")
    GAPS.write_text(json.dumps(missing, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                    encoding="utf8")
    table.cache_clear()
    gaps.cache_clear()
    return rules, missing, unused


# ---------------------------------------------------------------- ownership


def _sibling(name):
    import importlib
    if __package__:
        return importlib.import_module(f"{__package__}.{name}")
    return importlib.import_module(name)


def prc8_owned(edition, family, book, name):
    """True when a PRC8 converter already makes this row executable, or a
    transcribed adapter covers it: those rows stay with them."""
    prc8_psionics, prc8_tob, prc8_othersystems = (
        _sibling(n) for n in ("prc8_psionics", "prc8_tob", "prc8_othersystems"))
    for module in (prc8_psionics, prc8_tob, prc8_othersystems):
        if module.codex_converted(edition, family, book, name):
            return True
    if family == "maneuver" and prc8_tob.norm(name) in prc8_tob.adapted():
        return True
    return False


# ---------------------------------------------------------------- compile


def family_of(key):
    return key.split("|", 1)[0]


def find(family, name, book=None):
    """(table key, entry or None). The book is optional: a name is unique
    within a family's book, and sheets may spell apostrophes straight."""
    want = translations.norm(name)
    hits = [(k, v) for k, v in sorted(table().items())
            if k.split("|", 1)[0] == family and translations.norm(k.split("|", 2)[2]) == want
            and (book is None or k.split("|", 2)[1] == book)]
    if hits:
        return hits[0]
    misses = [k for k in sorted(gaps()) if k.split("|", 1)[0] == family
              and translations.norm(k.split("|", 2)[2]) == want]
    return (misses[0] if misses else row_key(family, book, name)), None


def compile_entry(family, name, **params):
    """(rule, receipt, casting) for one translated row at a sheet's
    parameters. A vestige compiles to {ability label: rule} (several
    granted abilities). Raises KeyError for unknown rows and for missing
    parameters, ValueError for invalid ones."""
    if family not in FAMILIES:
        raise KeyError("not a converted family: " + family)
    key, entry = find(family, name)
    if entry is None:
        reason = gaps().get(key, {}).get("gap", "no translation")
        raise KeyError(f"{family} {name}: {reason}")
    need = set(entry["params"])
    missing = need - set(params)
    if missing:
        raise KeyError("missing parameters " + ", ".join(sorted(missing)))
    extra = set(params) - need - {"concentration", "pool"}
    if extra:
        raise ValueError("unexpected parameters " + ", ".join(sorted(extra)))
    for k, v in params.items():
        if k == "dice":
            if not isinstance(v, str):
                raise ValueError("dice is a dice expression such as 1d8")
        elif k == "pool":
            if not isinstance(v, str) or not v:
                raise ValueError("pool names a pool")
        elif k == "ability":
            # The score a power lets its manifester choose (Animal Affinity).
            if v not in ABILITY_CHOICES:
                raise ValueError("ability is one of " + ", ".join(ABILITY_CHOICES))
        elif type(v) is not int:
            raise ValueError(f"parameter {k} must be an integer")
    rule = expr.render(copy.deepcopy(entry["rule"]), params)
    if family == "power":
        # Spellcasting modifiers read the power's tags (abilities.SPELL_TAGS):
        # psionic, its discipline and descriptors (scripts/importers/_spell_tags.py).
        from .codex_dnd35_spell import tag_effects
        tag_effects(rule["effects"] if "effects" in rule else
                    [e for sub in rule.values() for e in sub["effects"]],
                    ["psionic"] + entry.get("tags", []))
    casting = None
    if "level" in params and params["level"] < 1:
        raise ValueError("level must be at least 1")
    rules = rule if "effects" not in rule else None
    for sub in (rules.values() if rules else [rule]):
        if "cost" in sub and "pool" in params:
            sub["cost"] = {params["pool"]: n for n, in [tuple(sub["cost"].values())]}
        if sub.get("provokes"):
            if "concentration" not in params:
                raise KeyError("missing parameters concentration")
            casting = dict(level=entry.get("spell_level", 1), concentration=params["concentration"])
    receipt = dict(source="Codex " + entry_book(key), name=key.split("|", 2)[2], family=family,
                   sha256=entry["sha256"], converter=NAME,
                   omits=list(entry.get("omits", [])))
    if "spell_level" in entry:
        receipt["spell_level"] = entry["spell_level"]
    return rule, receipt, casting


def entry_book(key):
    return key.split("|", 2)[1]


# ---------------------------------------------------------------- validation


def sample_params(family, entry):
    """Fixture parameters: the hobgoblin control's longsword and a mid-level
    user of the subsystem."""
    level = max(2 * entry.get("spell_level", 1) - 1, 5)
    base = dict(attack=2, dice="1d8", bonus=1, critical=19, multiplier=2, level=level,
                str=1, dex=0, con=1, int=0, wis=0, cha=-1, ranged=2, jump=5, sense_motive=5,
                concentration=level + 3, essentia=1, key=3, truespeak=level + 10, dc=13, speed=30,
                ability="str", hd=level)
    return {k: base[k] for k in entry["params"] + ["concentration"] if k in base}


def control_sheet(rules, pools=None):
    card = json.loads(CONTROL.read_text(encoding="utf8"))
    card["pools"] = dict(pools or {})
    for label, rule in rules.items():
        card["abilities"][label] = copy.deepcopy(rule)
        for pool, n in rule.get("cost", {}).items():
            card["pools"].setdefault(pool, {"max": max(n, 30), "reset": "day"})
    return card


def check_entry(family, entry):
    """Compile an entry at fixture parameters onto the hobgoblin control and
    run the engine's validator. Raises ValueError on any error."""
    abilities, sheets = engine_module("abilities"), engine_module("sheets")
    params = sample_params(family, entry)
    rule = expr.render(copy.deepcopy(entry["rule"]), params)
    rules = {"Codex " + k: v for k, v in rule.items()} if "effects" not in rule \
        else {"Codex entry": rule}
    report = abilities.validate(sheets.compile_sheet([control_sheet(rules)], {}))
    if not report["ready"]:
        raise ValueError("; ".join(report["errors"]))
    return report


# ---------------------------------------------------------------- plug-in


def _ours(edition, family, book):
    return edition == "35" and family in FAMILIES and translations.book_ok(family, book)


def codex_converted(edition, family, book, name):
    if not _ours(edition, family, book):
        return False
    return row_key(family, book, name) in table() and not prc8_owned(edition, family, book, name)


def codex_gap(edition, family, book, name):
    if not _ours(edition, family, book):
        return None
    key = row_key(family, book, name)
    if key in table():
        return None
    entry = gaps().get(key)
    return entry["gap"] if entry else None


# ---------------------------------------------------------------- fights


def fight_name(family, name):
    return "codex-" + re.sub(r"[^a-z0-9]+", "-", translations.norm_text(name)).strip("-")


@lru_cache(maxsize=1)
def fighter_index():
    """{fight.py name: table key} for every converted row."""
    out = {}
    for key in sorted(table()):
        family, _, name = key.split("|", 2)
        out.setdefault(fight_name(family, name), key)
    return out


def fighter_sheet(key, level=None):
    """A ready sheet: the hobgoblin warrior control (longsword) given one
    converted Codex entry at fixture parameters for its family."""
    family, book, name = key.split("|", 2)
    entry = table()[key]
    params = sample_params(family, entry)
    if level:
        params["level"] = level
    rule, receipt, casting = compile_entry(family, name, **params)
    rules = {name + ": " + k: v for k, v in rule.items()} if "effects" not in rule else {name: rule}
    for r in rules.values():
        if r.get("manual"):
            r["adaptive_use"] = True
    card = control_sheet(rules)
    card["name"] = f"Hobgoblin Warrior with {name}"
    card["scope"] = (card["scope"] + f" Given the Codex {family} {name} ({book}) at fixture "
                     "parameters " + json.dumps(params, sort_keys=True) + ".")
    # Use the converted ability first, then the longsword.
    card["policy"] = list(rules) + [k for k in card["abilities"] if k not in rules]
    castings = {label: casting for label, r in rules.items() if r.get("provokes")} if casting else {}
    return card, receipt, castings


def fight_sheet(name):
    """(report, actor settings, notes) for fight.py, or None."""
    key = fighter_index().get(name)
    if key is None:
        return None
    characters = engine_module("characters")
    card, receipt, castings = fighter_sheet(key)
    tmp = json.dumps(card)
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sheet.json"
        path.write_text(tmp, encoding="utf8")
        report = characters.compile_files([path])
    if castings:
        report.setdefault("castings", {}).update(castings)
    notes = [f"Codex {receipt['family']} {receipt['name']} on the hobgoblin control"]
    notes += ["left out: " + x for x in receipt["omits"]]
    return report, {}, notes


# ---------------------------------------------------------------- report


def summary():
    keys = set(table()) | set(gaps())
    by_family = Counter()
    for key in keys:
        family = family_of(key)
        by_family[family, "converted" if key in table() else "gap"] += 1
    tags = Counter(v["gap"] for v in gaps().values())
    return by_family, tags


def markdown():
    by_family, tags = summary()
    lines = ["| Family | Converted | Gap recorded |", "|---|---:|---:|"]
    for family in FAMILIES:
        lines.append(f"| {family} | {by_family[family, 'converted']} | {by_family[family, 'gap']} |")
    lines += ["", "| Gap | Rows |", "|---|---:|"]
    for tag, n in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {tag} | {n} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--sheet", nargs=2, metavar=("FAMILY", "NAME"))
    args = parser.parse_args()
    if args.build:
        if not args.export:
            parser.error("--build needs --export")
        rules, missing, unused = build(args.export)
        print(json.dumps(dict(converted=len(rules), gaps=len(missing),
                              unused_translations=sorted(map(list, unused))), indent=1))
        return
    if args.export:
        print("verified", verify(args.export), "entries against the export")
    if args.sheet:
        key, entry = find(*args.sheet)
        if entry is None:
            raise SystemExit(f"no converted {args.sheet[0]} {args.sheet[1]}")
        card, _, castings = fighter_sheet(key)
        print(json.dumps(card, indent=1, ensure_ascii=False))
        return
    if args.markdown:
        print(markdown())
        return
    by_family, tags = summary()
    print(json.dumps({f"{k[0]} {k[1]}": n for k, n in sorted(by_family.items())}, indent=1))
    print(json.dumps(tags.most_common(), indent=1))


if __name__ == "__main__":
    main()
