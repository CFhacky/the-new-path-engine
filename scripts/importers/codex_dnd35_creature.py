"""3.5 creatures from the owner's Codex export, as fight cards.

The Codex export (private/codex-build/engine_data.json, read with
scripts/rule_sources.exported) carries the full text of every creature row in
the D&D 3.5 families "creature" and "epic_monster". That text is private and
never committed. ``build`` runs the deterministic stat-block parser
(codex_dnd35_creature_lib/statblock.py) over every row and commits only its
result: for each row that yields a fight card, the card (engine rules: printed
totals and attack profiles) and the sha256 of the row's full text, in
data/codex_dnd35_creature/rules.json; for every other row the reason, in
gaps.json. Rows the D35E import already makes executable stay with it
(scripts/d35e_import.codex_converted) and are left out of both tables.

Without the export everything here runs from the committed tables. With it,
``verify`` checks each committed card's sha256 against the row's current text.

Each converted creature fights in fight.py under ``<slug>-cx`` (a slug that two
rows share takes the book after it): ``python fight.py arik hezrou-cx``.
3.5 creatures have no hybrid Parry and no approved conversion
(migration/GM_RULINGS_REQUIRED.md), so like D35E creatures they fight with
active defense 0 (AC only).

    python scripts/importers/codex_dnd35_creature.py build --export PATH
    python scripts/importers/codex_dnd35_creature.py verify --export PATH
    python scripts/importers/codex_dnd35_creature.py            # counts and gaps
"""

import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import importlib
import json
from pathlib import Path
import re
import sys
import tempfile

if __package__:
    from . import codex_dnd35_creature_lib as lib
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1]),
                    str(Path(__file__).resolve().parents[2])]
    import codex_dnd35_creature_lib as lib

NAME = "codex_dnd35_creature"
EDITION = "35"
FAMILIES = ("creature", "epic_monster")
DATA = Path(__file__).resolve().parent / "data" / "codex_dnd35_creature"
RULES = DATA / "rules.json"
GAPS = DATA / "gaps.json"
SOURCE = "private Codex export (private/codex-build/engine_data.json)"
DEFENSE = 0
Unsupported = lib.Unsupported


def _scripts(name):
    """A module of scripts/, under whichever name this module was loaded with."""
    if __package__ and __package__.startswith("scripts."):
        return importlib.import_module("scripts." + name)
    return importlib.import_module(name)


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


def base_key(key):
    """A table key without its "#n" suffix. The export has rows that share a
    family, book and name but not their text (MM4/FC2 blocks named by their
    alignment line); the second and later are keyed "<key>#2", "<key>#3"."""
    return re.sub(r"#\d+$", "", key)


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


@lru_cache(maxsize=1)
def table():
    """{row key: {"sha256", "rule": card, "actor", "params", "fighter"}}."""
    return json.loads(RULES.read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def gaps():
    """{row key: gap tag} for the rows that do not convert."""
    return json.loads(GAPS.read_text(encoding="utf8"))


def _d35e_has(family, book, name):
    return _scripts("d35e_import").codex_converted(family, book, name)


@lru_cache(maxsize=1)
def _partial():
    """Base keys with at least one same-named row that does not convert."""
    return frozenset(base_key(k) for k in gaps())


def codex_converted(edition, family, book, name):
    """True when every Codex row of this family, book and name converts."""
    if edition != EDITION or family not in FAMILIES:
        return False
    key = row_key(family, book, name)
    if key not in table() or key in _partial():
        return False
    return not _d35e_has(family, book, name)


def codex_gap(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return None
    key = row_key(family, book, name)
    if key in gaps():
        return gaps()[key]
    for k, tag in gaps().items():
        if base_key(k) == key:
            return "a same-named row does not convert: " + tag
    return None


# --------------------------------------------------------------------------
# Cards, reports and fighters
# --------------------------------------------------------------------------

def card(key):
    """The full sheet card for a committed row key."""
    entry = table()[key]
    family, book, name = base_key(key).split("|", 2)
    out = dict(copy.deepcopy(entry["rule"]))
    head = {
        "name": out.pop("name"),
        "system": out.pop("system"),
        "status": "Codex stat-block conversion (" + family + ", " + book + ")",
        "source": f"{SOURCE} row {key}, full-text sha256 {entry['sha256']}; parsed by "
        "scripts/importers/codex_dnd35_creature_lib/statblock.py",
        "scope": "Printed stat-block totals, melee attacks and cone breath weapons only; "
        "everything else is listed under omitted.",
        "reviewed": False,
    }
    head.update(out)
    return head


def creature_report(key, *, reviewed=True):
    """Compile a committed row the way characters.compile_files compiles a sheet."""
    characters = _scripts("characters")
    sheet = card(key)
    sheet["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "codex-creature.json"
        path.write_text(json.dumps(sheet), encoding="utf8")
        return characters.compile_files([path])


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def fighter_slugs(keys):
    """{fighter name: row key}: the name's slug plus -cx; a slug two rows share
    takes the book's slug before -cx."""
    counts = Counter(slug(base_key(k).split("|", 2)[2]) for k in keys)
    out = {}
    for k in sorted(keys):
        _, book, name = base_key(k).split("|", 2)
        base = slug(name) or "creature"
        label = base + "-cx" if counts[base] == 1 else f"{base}-{slug(book)}-cx"
        n = 2
        while label in out:
            label = f"{base}-{slug(book)}-{n}-cx"
            n += 1
        out[label] = k
    return out


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: row key} for every converted row (D35E rows excluded)."""
    return {f: k for f, k in fighter_slugs(table()).items()
            if not _d35e_has(*base_key(k).split("|", 2))}


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a fighter name, or None."""
    key = creature_names().get(name)
    if key is None:
        return None
    report = creature_report(key)
    if not report["ready"]:
        raise SystemExit(f"Codex {key}: {report['errors']}")
    notes = ["no hybrid parry (3.5 creature: AC only)"]
    notes += ["left out: " + x for x in report["card"].get("omitted", [])]
    return report, copy.deepcopy(table()[key]["actor"]), notes


# --------------------------------------------------------------------------
# Build and verify against the private export
# --------------------------------------------------------------------------

def _validate(sheet):
    abilities = _scripts("abilities")
    pools = set(sheet.get("pools", {}))
    for rule in sheet["abilities"].values():
        for e in rule["effects"]:
            abilities.validate_effect(e, pools)


@lru_cache(maxsize=1)
def weapon_ranges():
    """{weapon name: (range increment, thrown)} from the vendored D35E SRD
    weapon records, for ranged attacks a stat block names by weapon."""
    out = {}
    for rec in _scripts("d35e_import").pack("weapons-and-ammo"):
        data = rec["data"]
        increment = (data.get("weaponData") or {}).get("range")
        if increment:
            name = re.sub(r"\s*\(\+\d\)$", "", rec["name"]).lower()
            out.setdefault(name, (int(increment), bool((data.get("properties") or {}).get("thr"))))
    return out


def convert_row(row):
    """(entry, None) or (None, gap tag) for one export row."""
    full = row.get("full")
    try:
        sheet, actor, _ = lib.statblock.parse(full, row["name"],
                                              dnd5e=_scripts("importers.dnd5e"),
                                              ranges=weapon_ranges())
        _validate(sheet)
    except Unsupported as exc:
        return None, exc.tag
    except ValueError as exc:
        return None, "rule does not validate: " + str(exc)[:60]
    entry = dict(sha256=digest(full), rule=sheet, actor=actor, params=[])
    return entry, None


def build(export):
    rule_sources = _scripts("rule_sources")
    rules, missing = {}, {}
    for key, row in _keyed(rule_sources.exported(export)):
        if _d35e_has(row["fam"], row.get("book"), row["name"]):
            continue
        entry, gap = convert_row(row)
        if entry is not None:
            rules[key] = entry
            continue
        missing[key] = gap
    # Every committed card must compile as a sheet.
    _write(rules, missing)
    for key in list(rules):
        report = creature_report(key)
        if not report["ready"]:
            missing[key] = "card does not compile: " + str(report["errors"])[:60]
            del rules[key]
    _write(rules, missing)
    return rules, missing


def _write(rules, missing):
    DATA.mkdir(parents=True, exist_ok=True)
    RULES.write_text(json.dumps(dict(sorted(rules.items())), indent=1, ensure_ascii=False)
                     + "\n", encoding="utf8")
    GAPS.write_text(json.dumps(dict(sorted(missing.items())), indent=1, ensure_ascii=False)
                    + "\n", encoding="utf8")
    table.cache_clear()
    gaps.cache_clear()
    _partial.cache_clear()
    creature_names.cache_clear()


def _keyed(rows):
    """(table key, row) for every 3.5 creature row, numbering same-named rows."""
    rule_sources = _scripts("rule_sources")
    seen = Counter()
    for row in rows:
        if rule_sources.edition(row["sys"]) != EDITION or row["fam"] not in FAMILIES:
            continue
        key = row_key(row["fam"], row.get("book"), row["name"])
        seen[key] += 1
        yield (key if seen[key] == 1 else f"{key}#{seen[key]}"), row


def verify(export):
    """Row keys whose committed sha256 no longer matches the export's text."""
    rule_sources = _scripts("rule_sources")
    current = {k: digest(row.get("full") or "") for k, row in _keyed(rule_sources.exported(export))}
    return sorted(k for k, v in table().items() if current.get(k) != v["sha256"])


def summary():
    tags = Counter(gaps().values())
    return dict(converted=len(table()), gaps=len(gaps()),
                failures=dict(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", nargs="?", choices=("build", "verify", "summary"),
                   default="summary")
    p.add_argument("--export", type=Path)
    args = p.parse_args(argv)
    if args.command in ("build", "verify") and not args.export:
        p.error("--export is required")
    if args.command == "build":
        rules, missing = build(args.export)
        print(json.dumps(dict(converted=len(rules), gaps=len(missing)), indent=2))
    elif args.command == "verify":
        bad = verify(args.export)
        print(json.dumps(dict(checked=len(table()), mismatched=bad), indent=2))
        return 1 if bad else 0
    else:
        print(json.dumps(summary(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
