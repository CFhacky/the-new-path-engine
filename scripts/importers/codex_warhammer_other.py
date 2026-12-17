"""Codex converter: WFRP 2e creatures and Warhammer wargame unit profiles as
fight cards.

Families (Codex export, I:/repos/New-Path_Engine/private/codex-build):

* ``wfrp_creature`` (WFRP 2e Old World Bestiary, Tome of Corruption, Old World
  Armoury, Renegade Crowns, The Thousand Thrones). Each stat block's
  characteristics, Wounds, Attacks, weapons, talents and Armour Points become
  a fight card ``<slug>-wfrp``. Weapon damage comes from the vendored WFRP 2e
  weapon table (vendor/wfrp2e-foundry, read through other_editions.wfrp2e()).
* ``whfb_wargame`` (Warhammer Fantasy Battle 8th edition army books) and
  ``wh40k_wargame`` (40K codexes): the unit profile (M WS BS S T W I A Ld Sv)
  becomes a fight card ``<slug>-whfb`` / ``<slug>-wh40k``.

The d20 values are labelled fixtures (codex_warhammer_other_lib.statblock
FIXTURE_WFRP and FIXTURE_TABLETOP), recorded on every card. Prose special
rules are translated by hand into data/codex_warhammer_other/prose.json, each
entry pinned to the sha256 of the row's full text; a rule the engine lacks is
recorded as a gap instead.

The Codex text is private. The committed table
(data/codex_warhammer_other/rules.json) holds only engine cards and the sha256
receipts of each row's full text and structured profile. It is regenerated
from the export with

    python scripts/importers/codex_warhammer_other.py --build --export PATH

and checked against an export with ``--check --export PATH``. Without the
export, everything runs from the committed table.
"""

import argparse
import hashlib
import importlib
import json
import re
import sys
import tempfile
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import codex_warhammer_other_lib as lib
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1]),
                    str(Path(__file__).resolve().parents[2])]
    import codex_warhammer_other_lib as lib

NAME = "codex_warhammer_other"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "codex_warhammer_other"
TABLE = DATA / "rules.json"
PROSE = DATA / "prose.json"
EXPORT = ROOT.parent / "private" / "codex-build" / "engine_data.json"
# family -> (edition label from rule_sources.edition, fighter suffix, system)
FAMILIES = {
    "wfrp_creature": ("wfrp", "wfrp", "wfrp"),
    "whfb_wargame": ("whfb", "whfb", "whfb"),
    "wh40k_wargame": ("wh40k", "wh40k", "wh40k"),
}
Unsupported = lib.Unsupported


def _scripts(name):
    if __package__ and __package__.startswith("scripts."):
        return importlib.import_module("scripts." + name)
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    return importlib.import_module(name)


def _other_editions():
    if __package__:
        return importlib.import_module(__package__ + ".other_editions")
    return importlib.import_module("other_editions")


def sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest() if text else None


def profile_sha(fields):
    return sha(json.dumps(fields, sort_keys=True, ensure_ascii=False))


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


# --------------------------------------------------------------------------
# Building the table from the private export
# --------------------------------------------------------------------------


def export_rows(path):
    rule_sources = _scripts("rule_sources")
    for row in rule_sources.exported(path):
        if row.get("fam") in FAMILIES:
            yield row


def keyed(rows):
    """[(table key, row)]; a repeated (family, book, name) gets '#2', '#3'."""
    seen = Counter()
    out = []
    for row in rows:
        base = row_key(row["fam"], row.get("book"), row["name"])
        seen[base] += 1
        out.append((base if seen[base] == 1 else f"{base}#{seen[base]}", row))
    return out


@lru_cache(maxsize=1)
def prose():
    if not PROSE.exists():
        return {}
    return json.loads(PROSE.read_text(encoding="utf8"))


def prose_entry(key, row):
    """The hand translation pinned to this row's full text, or None."""
    entry = prose().get(key)
    if entry and entry["sha256"] == sha(row.get("full")):
        return entry
    return None


def apply_prose(entry, card, gaps):
    """Card-level parts of a translation: resistances, a stated damage kind or
    armour bypass on every carded melee attack, and the recorded gaps."""
    if entry.get("resistance"):
        card.setdefault("resistance", {}).update(entry["resistance"])
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            if e.get("op") != "profile" or e.get("ranged"):
                continue
            if entry.get("melee_kind"):
                e["damage_kind"] = entry["melee_kind"]
            if entry.get("melee_touch"):
                e["touch"] = True
    for tag in entry.get("gaps", []):
        gaps[tag] = gaps.get(tag, 0) + 1
        card["omitted"].append("text: " + tag)
    done = [k for k in ("attacks", "impact", "poison", "ap", "resistance", "melee_kind",
                        "melee_touch") if entry.get(k)]
    card["notes"].append("translated from the text: " + (", ".join(done) or "gaps only"))


def convert(row, index):
    """(entry for the table) for one export row."""
    family = row["fam"]
    _, suffix, system = FAMILIES[family]
    entry = dict(sha256=sha(row.get("full")), profile_sha256=profile_sha(row.get("f")))
    key = row_key(family, row.get("book"), row["name"])
    translated = prose_entry(key, row)
    if prose().get(key) and not translated:
        entry["stale_translation"] = True
    try:
        if family == "wfrp_creature":
            card, gaps, actor = lib.wfrp_card(row, index, translated)
            params, label = "FIXTURE_WFRP", lib.FIXTURE_WFRP_LABEL
        else:
            card, gaps, actor = lib.tabletop_card(row, system)
            params, label = "FIXTURE_TABLETOP", lib.FIXTURE_TABLETOP_LABEL
    except Unsupported as exc:
        entry.update(rule=None, gap=exc.tag)
        return entry
    card["name"] = row["name"]
    card["source"] = (f"Codex {family} {row.get('book')} p.{row.get('page')}; profile sha256 "
                      f"{entry['profile_sha256']}" + (f"; text sha256 {entry['sha256']}"
                                                       if entry["sha256"] else ""))
    card["notes"].insert(0, label)
    if translated:
        apply_prose(translated, card, gaps)
    entry.update(rule=card, actor=actor, params=[params], omitted=dict(sorted(gaps.items())))
    return entry


def compile_card(card, reviewed=False):
    characters = _scripts("characters")
    card = dict(card, reviewed=reviewed)
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "warhammer-card.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


def build(path):
    index = _other_editions().wfrp2e()
    table = {}
    for key, row in keyed(export_rows(path)):
        entry = convert(row, index)
        if entry.get("rule"):
            report = compile_card(entry["rule"], reviewed=True)
            if not report["ready"] or report["errors"]:
                entry = dict(entry, rule=None, gap="card does not compile: "
                             + "; ".join(map(str, report["errors"]))[:200])
                entry.pop("actor", None)
                entry.pop("params", None)
                entry.pop("omitted", None)
        table[key] = entry
    names, taken = {}, set()
    for key, entry in table.items():
        if entry.get("rule"):
            family = key.split("|", 1)[0]
            base = slug(entry["rule"]["name"]) + "-" + FAMILIES[family][1]
            fighter, n = base, 1
            while fighter in taken:
                n += 1
                fighter = f"{base[: -len(FAMILIES[family][1]) - 1]}-{n}-{FAMILIES[family][1]}"
            taken.add(fighter)
            entry["fighter"] = fighter
    DATA.mkdir(parents=True, exist_ok=True)
    TABLE.write_text(json.dumps(table, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                     encoding="utf8")
    table_cache.cache_clear()
    return table


def check(path):
    """[(key, problem)] where the export and the committed table disagree."""
    problems = []
    table = table_cache()
    seen = set()
    for key, row in keyed(export_rows(path)):
        seen.add(key)
        entry = table.get(key)
        if entry is None:
            problems.append((key, "row missing from the table"))
        elif entry["sha256"] != sha(row.get("full")):
            problems.append((key, "full text sha256 differs"))
    for key in set(table) - seen:
        problems.append((key, "table row not in the export"))
    return problems


# --------------------------------------------------------------------------
# The committed table
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def table_cache():
    if not TABLE.exists():
        return {}
    return json.loads(TABLE.read_text(encoding="utf8"))


def entry(family, book, name):
    return table_cache().get(row_key(family, book, name))


@lru_cache(maxsize=None)
def valid(key):
    """True when every ability of the row's card validates in abilities.py."""
    e = table_cache().get(key)
    if not e or not e.get("rule"):
        return False
    validate_effect = _scripts("abilities").validate_effect
    try:
        for rule in e["rule"]["abilities"].values():
            for effect in rule["effects"]:
                validate_effect(effect, set())
    except (ValueError, KeyError, TypeError):
        return False
    return bool(e["rule"]["abilities"])


# --------------------------------------------------------------------------
# Plug-in contract (scripts/importers/__init__.py)
# --------------------------------------------------------------------------


def _ours(edition, family):
    return family in FAMILIES and edition == FAMILIES[family][0]


def codex_converted(edition, family, book, name):
    return _ours(edition, family) and valid(row_key(family, book, name))


def codex_gap(edition, family, book, name):
    if not _ours(edition, family):
        return None
    e = entry(family, book, name)
    if e is None:
        return "row not in the committed table (rebuild from the export)"
    if valid(row_key(family, book, name)):
        return None
    return e.get("gap") or "card does not validate"


# --------------------------------------------------------------------------
# Fights
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: table key} for every converted row."""
    return {e["fighter"]: k for k, e in sorted(table_cache().items())
            if e.get("rule") and e.get("fighter") and valid(k)}


def creature_report(key, reviewed=False):
    e = table_cache()[key]
    return compile_card(e["rule"], reviewed=reviewed), dict(e.get("actor") or {})


def retained_movement(name):
    """Return a selected WFRP fighter's printed ordinary ground Movement."""
    key = creature_names().get(name)
    if key is None or not key.startswith("wfrp_creature|"):
        return None
    if __package__:
        from . import noncombat
    else:  # pragma: no cover - script use
        import noncombat
    family, book, title = key.split("|", 2)
    title = re.sub(r"#\d+$", "", title)
    entry = table_cache()[key]
    rows = (noncombat.index() or {}).get((family, noncombat.fold(book), noncombat.fold(title)), ())
    for row in rows:
        f = row.get("f") or {}
        if sha(row.get("full")) != entry["sha256"] or profile_sha(f) != entry["profile_sha256"]:
            continue
        stat = f.get("m") or f.get("movement") or lib.statblock.secondary_profile(row.get("full")).get("m")
        if re.fullmatch(r"[0-9]+", str(stat)):
            return int(stat)
    return None


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a fighter name from
    creature_names(), or None."""
    key = creature_names().get(name)
    if key is None:
        return None
    report, actor = creature_report(key, reviewed=True)
    card = report["card"]
    notes = [card["notes"][0]] + ["left out: " + x for x in card.get("omitted", [])]
    return report, actor, notes


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def summary():
    counts, gaps, omitted = {}, Counter(), Counter()
    for key, e in table_cache().items():
        family = key.split("|", 1)[0]
        c = counts.setdefault(family, Counter())
        c["rows"] += 1
        c["with_text"] += bool(e.get("sha256"))
        if valid(key):
            c["converted"] += 1
            omitted.update(e.get("omitted", {}))
        else:
            gaps[e.get("gap") or "card does not validate"] += 1
    return counts, gaps, omitted


def markdown():
    counts, gaps, omitted = summary()
    lines = ["| Family | Rows | With text | Converted |", "|---|---:|---:|---:|"]
    for family in FAMILIES:
        c = counts.get(family, Counter())
        lines.append(f"| {family} | {c['rows']} | {c['with_text']} | {c['converted']} |")
    lines += ["", "| Row gap (not converted) | Rows |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in gaps.most_common()]
    lines += ["", "| Feature left out of converted cards | Cards |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in omitted.most_common(30)]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--export", type=Path, default=None)
    p.add_argument("--build", action="store_true", help="regenerate the committed table")
    p.add_argument("--check", action="store_true", help="compare the table with an export")
    p.add_argument("--markdown", action="store_true")
    args = p.parse_args(argv)
    if args.build:
        build(args.export or EXPORT)
    if args.check:
        problems = check(args.export or EXPORT)
        for key, problem in problems:
            print(f"{problem}: {key}")
        if problems:
            return 1
    if args.markdown:
        print(markdown())
    else:
        counts, gaps, omitted = summary()
        print(json.dumps(dict(counts={k: dict(v) for k, v in counts.items()},
                              gaps=dict(gaps.most_common()), omitted=dict(omitted.most_common(15)),
                              fighters=len(creature_names())), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
