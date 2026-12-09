"""5e and AD&D 2e Codex entries as engine rules: creatures, spells, items, psionics.

The owner's Codex export (private/codex-build/engine_data.json) carries the
rules text of 5e creatures, spells and magic items and of AD&D 2e spells and
psionic powers from books outside the SRD. This converter makes those rows
executable without committing any of that text:

* 5e creatures are read from the row's stat block by a deterministic parser
  (codex_other_editions_lib/statblock5e.py) into a record shaped like a
  vendor/5e-database monster, then compiled through the same overlay path as
  scripts/importers/dnd5e.py (attack_profile, save_action, multiattack, the
  srd51 creature layout). Only numbers and action names are committed, in
  data/codex_other_editions/creatures.json.
* Spells, items and psionic powers are hand translations into
  scripts/abilities.py rules, in data/codex_other_editions/rules.json. Each
  entry names the inputs the sheet supplies (save DC, attack total, caster
  level, slot level, power score) and lists the rules text it leaves out.
* Rows that do not convert carry the reason in data/codex_other_editions/
  gaps.json ("needs primitive: X" for a missing engine primitive, "source: X"
  when the row itself lacks what a rule needs).

Every committed row carries the sha256 of the export's full text as its
receipt; --check verifies them against an export. Rows that an earlier
converter already makes executable (the SRD 5.1 creatures dnd5e.py matches)
are left to it.

    python scripts/importers/codex_other_editions.py fight 5e-merregon vs 5e-hobgoblin
    python scripts/importers/codex_other_editions.py --list
    python scripts/importers/codex_other_editions.py --check --export private/codex-build/engine_data.json
    python scripts/importers/codex_other_editions.py --build --export private/codex-build/engine_data.json
"""

import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "scripts", ROOT):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

if __package__:
    from . import _source_repair, dnd5e as d
    from .codex_other_editions_lib import creatures, statblock5e
else:
    from scripts.importers import _source_repair, dnd5e as d
    from scripts.importers.codex_other_editions_lib import creatures, statblock5e

NAME = "codex_other_editions"
DATA = Path(__file__).resolve().parent / "data" / "codex_other_editions"
EXPORT = ROOT.parent / "private" / "codex-build" / "engine_data.json"
EDITION = {"dnd5e_creature": "5e", "dnd5e_spell": "5e", "dnd5e_item": "5e",
           "ad2e_psionic": "ad&d 2e", "ad2e_spell": "ad&d 2e", "dnd4e_creature": "4e"}
NO_TEXT_4E = "source: no rules text in the Codex (index only)"
# Sample sheet inputs: what codex_converted compiles each rule with.
SAMPLE = dict(level=10, dc=15, attack=7, damage_bonus=3, mod=4, power_score=12)
LIMITS = dict(level=(1, 20), slot_level=(0, 9), dc=(1, 40), attack=(-5, 40),
              damage_bonus=(-5, 30), mod=(-5, 10), power_score=(1, 25))


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


@lru_cache(maxsize=None)
def table(name):
    path = DATA / (name + ".json")
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


# --------------------------------------------------------------------------
# Spells, items and psionic powers
# --------------------------------------------------------------------------

def param_value(spec, given):
    x = given[spec["input"]]
    if "steps" in spec:
        n = (spec.get("plus", 0) + sum(x >= s for s in spec["steps"])) * spec.get("scale", 1)
    else:
        n = x * spec.get("times", 1) + spec.get("plus", 0)
    if "dice" in spec:
        if n < 1:
            raise ValueError(f"{spec['name']}: no dice at {spec['input']} {x}")
        return d.dice_value(f"{n}{spec['dice']}", given[spec["bonus_input"]]
                            if "bonus_input" in spec else 0)
    return n


def compile_entry(family, book, name, *, cost=None, **given):
    """(rule, receipt) for a translated row. ``given`` supplies the sheet
    inputs the entry names (dc, attack, damage_bonus, level, slot_level, mod,
    power_score); missing ones take SAMPLE. Spells need an explicit casting
    ``cost`` ({pool: n}); items and powers carry their own."""
    entry = table("rules").get(row_key(family, book, name))
    if entry is None:
        raise KeyError(f"no translated Codex row {family} {book} {name}")
    inputs = dict(SAMPLE)
    base = entry.get("spell_level")
    if base is not None:
        inputs["slot_level"] = max(base, 1)
    for k, v in given.items():
        if k not in LIMITS:
            raise ValueError("unknown input " + k)
        lo, hi = LIMITS[k]
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError(f"invalid {k} {v!r}")
        inputs[k] = v
    if base is not None and not max(base, 1) <= inputs["slot_level"] <= 9:
        raise ValueError("slot level below the spell's level")
    params = {p["name"]: param_value(p, inputs) for p in entry["params"]}
    from abilities import bind

    rule = bind(copy.deepcopy(entry["rule"]), params)
    if entry.get("needs_cost"):
        if not isinstance(cost, dict) or not cost or any(
                type(n) is not int or n < 1 for n in cost.values()):
            raise ValueError("explicit positive casting cost required")
        rule["cost"] = dict(cost)
    elif cost is not None:
        raise ValueError(name + " carries its own cost")
    used = sorted({p["input"] for p in entry["params"]}
                  | ({"slot_level"} if base is not None else set()))
    receipt = dict(name=name, book=book, family=family, sha256=entry["sha256"],
                   source="owner Codex export row (private); rule hand-translated in "
                   "scripts/importers/data/codex_other_editions/rules.json",
                   activation=entry["activation"], scope=entry["scope"],
                   inputs={k: inputs[k] for k in used}, omitted=list(entry["omitted"]))
    if entry.get("base"):
        receipt["base_weapon"] = entry["base"]
    return rule, receipt


def pools_for(family, book, name, cost=None):
    """{pool: {max, reset}} a sheet needs to carry the entry."""
    entry = table("rules")[row_key(family, book, name)]
    pools = copy.deepcopy(entry.get("pools", {}))
    for pool in cost or {}:
        pools.setdefault(pool, dict(max=4, reset="day"))
    return pools


def validate_rule(rule, pools):
    from abilities import KEYS, validate_effect

    unknown = set(rule) - KEYS
    if unknown:
        raise ValueError("unknown ability field " + str(unknown))
    for e in rule["effects"]:
        validate_effect(e, set(pools))


@lru_cache(maxsize=None)
def _entry_valid(key):
    family, book, name = key.split("|", 2)
    entry = table("rules")[key]
    cost = {"slot": 1} if entry.get("needs_cost") else None
    try:
        rule, _ = compile_entry(family, book, name, cost=cost)
        validate_rule(rule, pools_for(family, book, name, cost))
    except (ValueError, KeyError, TypeError) as exc:
        return "rule does not validate: " + str(exc)
    return None


# --------------------------------------------------------------------------
# Creatures
# --------------------------------------------------------------------------

def creature_report(book, name):
    """(compiled report, actor template) for a converted 5e Codex creature."""
    entry = table("creatures").get(row_key("dnd5e_creature", book, name))
    if entry is None or "record" not in entry:
        raise KeyError(f"no converted 5e Codex creature {book} {name}")
    record = dict(entry["record"], name=name)
    report, actor = creatures.report(record, f"{name} ({book})")
    return report, actor


@lru_cache(maxsize=None)
def _creature_valid(key):
    _, book, name = key.split("|", 2)
    try:
        report, _ = creature_report(book, name)
    except d.Unsupported as exc:
        return exc.tag
    return None if report["ready"] else "compile error: " + "; ".join(report["errors"])[:200]


def fighter_names():
    """{fighter name: (book, name)} for every converted 5e Codex creature."""
    return {e["fighter"]: tuple(k.split("|", 2)[1:]) for k, e in table("creatures").items()
            if "record" in e}


def fighter(name):
    """(report, actor) for a fight.py fighter name, or None."""
    found = fighter_names().get(name)
    if not found:
        return None
    report, actor = creature_report(*found)
    if not report["ready"]:
        raise SystemExit(f"5e Codex {found[1]}: {report['errors']}")
    print(f"5e Codex {found[1]} ({found[0]}): hybrid defense {creatures.DEFENSE} (fixture); "
          "left out: " + "; ".join(report["card"].get("omitted", [])))
    return report, actor


# --------------------------------------------------------------------------
# Importer contract
# --------------------------------------------------------------------------

def _result(edition, family, book, name):
    if EDITION.get(family) != edition:
        return False, None
    if family == "dnd4e_creature":
        return False, NO_TEXT_4E
    key = row_key(family, book, name)
    if family == "dnd5e_creature":
        entry = table("creatures").get(key)
        if entry is None:
            return False, None
        if "gap" in entry:
            return False, entry["gap"]
        gap = _creature_valid(key)
        return (False, gap) if gap else (True, None)
    if key in table("rules"):
        gap = _entry_valid(key)
        return (False, gap) if gap else (True, None)
    if key in table("gaps"):
        return False, table("gaps")[key]["gap"]
    return False, None


def codex_converted(edition, family, book, name):
    return _result(edition, family, book, name)[0]


def codex_gap(edition, family, book, name):
    return _result(edition, family, book, name)[1]


# --------------------------------------------------------------------------
# Receipts and the build from an export
# --------------------------------------------------------------------------

def export_rows(path):
    from scripts import rule_sources

    return [r for r in rule_sources.exported(path) if r["fam"] in EDITION and r.get("full")]


def check(path):
    """Committed rows whose sha256 differs from the export's full text, and
    committed rows the export no longer has."""
    seen, changed = set(), []
    for r in export_rows(path):
        key = row_key(r["fam"], r["book"], r["name"])
        for name in ("rules", "gaps", "creatures"):
            entry = table(name).get(key)
            if entry is not None and key not in seen:
                if entry["sha256"] != digest(r["full"]):
                    changed.append(key)
                seen.add(key)
    missing = sorted({k for n in ("rules", "gaps", "creatures") for k in table(n)} - seen)
    return changed, missing


def build_creatures(path):
    """Regenerate creatures.json from an export: parse each 5e stat block the
    SRD importer does not already convert. Writes numbers and names only. A
    row with an entry in the private source-repair store
    (scripts/importers/_source_repair.py: the block reassembled from the
    sourcebook OCR, or its misread digits corrected and checked against the
    row's own totals) is parsed from that copy; the table keeps only its
    sha256 and where it came from."""
    import fight

    rows = [r for r in export_rows(path) if r["fam"] == "dnd5e_creature"]
    taken = {*fight.CAMPAIGN, *fight.FILES, *fight.EDITIONS, *d.fighter_names()}
    repairs = _source_repair.load(NAME)
    kept = {k: e["fighter"] for k, e in table("creatures").items() if "fighter" in e}
    held = set(kept.values())
    out = {}
    for r in sorted(rows, key=lambda r: (r["book"], r["name"])):
        key = row_key(r["fam"], r["book"], r["name"])
        if key in out:
            continue  # a repeated row in one book: the first one stands
        if d.codex_converted("5e", r["fam"], r["book"], r["name"]):
            continue  # dnd5e.py converts it from the SRD record
        entry = dict(sha256=digest(r["full"]))
        fields, text = r["f"], r["full"]
        repair = repairs.get(key)
        if _source_repair.applies(repair, r["full"]):
            # A private clean copy of the same stat block (OCR-damaged or
            # truncated row text): parsed instead, receipted by hash only.
            fields = dict(fields, **repair.get("fields", {}))
            text = repair["text"]
            entry["repair"] = _source_repair.receipt(repair)
        record, notes = statblock5e.parse(fields, text)
        if "repair" in entry:
            notes = notes + list(repair.get("omitted", []))
        if record is None:
            entry["gap"] = notes[0]
        else:
            record.pop("name", None)
            record["_omitted"] = notes
            try:
                report, _ = creatures.report(dict(record, name=r["name"]), r["name"])
            except d.Unsupported as exc:
                entry["gap"] = exc.tag
            else:
                if not report["ready"]:
                    entry["gap"] = "compile error"
                else:
                    entry["record"] = record
                    slug = fight.slug(r["name"])
                    # A creature keeps the fighter name it already has; a new
                    # one takes the first name no other fighter holds.
                    for n, candidate in enumerate([kept.get(key), "5e-" + slug, slug + "-5ex"] + [
                            f"{slug}-5ex-{k}" for k in range(2, 20)]):
                        if candidate and candidate not in taken and (
                                candidate == kept.get(key) or candidate not in held):
                            break
                    taken.add(candidate)
                    entry["fighter"] = candidate
        out[key] = entry
    (DATA / "creatures.json").write_text(
        json.dumps(dict(sorted(out.items())), indent=1, ensure_ascii=False) + "\n",
        encoding="utf8")
    table.cache_clear()
    return out


def summary():
    rows = Counter()
    for name in ("rules", "gaps", "creatures"):
        for key, entry in table(name).items():
            family = key.split("|", 1)[0]
            ok = name == "rules" or "record" in entry
            rows[family, ok] += 1
    return {f: dict(converted=rows[f, True], gaps=rows[f, False])
            for f in sorted({f for f, _ in rows})}


def gap_counts():
    tags = Counter()
    for name in ("gaps", "creatures"):
        for entry in table(name).values():
            if "gap" in entry:
                tags[entry["gap"]] += 1
    return tags


def rule_slugs():
    """{slug of the row name: row key} for every translated spell, item and power."""
    import fight

    return {fight.slug(k.split("|", 2)[2]): k for k in table("rules")}


def armed(name):
    """(report, actor) for '<control>+<row>[+<row>...]': a fight.py control
    sheet (hobgoblin, evoker, dire-rat) carrying translated Codex rows. A
    weapon takes the sheet's own first attack total and damage bonus; spells
    and powers take the SAMPLE inputs and a 'codex slot' pool of 4."""
    import characters
    import fight
    import tempfile

    base, *rows = name.split("+")
    if base not in fight.FILES or len(fight.FILES[base][0]) != 1:
        raise SystemExit(f"{base!r}: arm a one-file control sheet ({', '.join(fight.FILES)})")
    files, settings = fight.FILES[base]
    sheet = json.loads(files[0].read_text(encoding="utf8"))
    slugs = rule_slugs()
    own = next((e for rule in sheet.get("abilities", {}).values() if isinstance(rule, dict)
                for e in rule.get("effects", []) if e.get("op") == "profile"
                and type(e.get("accuracy")) is int and type(e.get("bonus")) is int), None)
    notes = []
    for s in rows:
        key = slugs.get(s)
        if key is None:
            raise SystemExit(f"no translated Codex spell, item or power {s!r} "
                             "(python scripts/importers/codex_other_editions.py --rules)")
        family, book, row = key.split("|", 2)
        entry = table("rules")[key]
        given = {}
        if entry["activation"] == "attack" and own:
            given = dict(attack=own["accuracy"], damage_bonus=own["bonus"])
        cost = {"codex slot": 1} if entry.get("needs_cost") else None
        rule, receipt = compile_entry(family, book, row, cost=cost, **given)
        if rule.get("manual"):
            rule["adaptive_use"] = True  # the pit's adaptive policy may choose it
        sheet["abilities"]["Codex " + row] = rule
        pools = pools_for(family, book, row, cost)
        if cost:
            pools["codex slot"] = dict(max=4, reset="day")
        sheet.setdefault("pools", {}).update(pools)
        notes.append(f"Codex {row} ({book}), inputs {receipt['inputs']}; left out: "
                     + ("; ".join(receipt["omitted"]) or "nothing"))
    # Sheet order is the policy's priority: the carried rows come first.
    abilities = sheet["abilities"]
    sheet["abilities"] = {**{k: v for k, v in abilities.items() if k.startswith("Codex ")},
                          **{k: v for k, v in abilities.items() if not k.startswith("Codex ")}}
    sheet["name"] = sheet.get("name", base) + " (" + ", ".join(rows) + ")"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / (base + ".json")
        path.write_text(json.dumps(sheet), encoding="utf8")
        report = characters.compile_files([path])
    if not report["ready"]:
        raise SystemExit(f"{name}: {report['errors']}")
    for note in notes:
        print(note)
    return report, copy.deepcopy(settings)


def fight_main(argv):
    """fight.py with every converted 5e Codex creature as a fighter and any
    control sheet armed with translated rows ('evoker+abyssal-burst')."""
    import fight

    original = fight.sheet

    def sheet(name, pit_cards):
        if "+" in name:
            return armed(name)
        return original(name, pit_cards)

    fight.sheet = sheet
    if "--rules" in argv:
        print("\n".join(sorted(rule_slugs())))
        return 0
    if "--list" in argv:
        print("5e Codex creatures: " + ", ".join(sorted(fighter_names())))
    return fight.main(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["fight"]:
        return fight_main(argv[1:])
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--export", type=Path, default=EXPORT)
    p.add_argument("--check", action="store_true", help="verify receipts against the export")
    p.add_argument("--build", action="store_true", help="regenerate creatures.json")
    p.add_argument("--list", action="store_true", help="fighter names")
    p.add_argument("--gaps", action="store_true", help="gap reasons with counts")
    p.add_argument("--rules", action="store_true", help="names to arm a control sheet with")
    args = p.parse_args(argv)
    if args.build:
        build_creatures(args.export)
    if args.check or args.build:
        changed, missing = check(args.export)
        print(json.dumps(dict(changed=changed, missing=missing), indent=1))
    if args.list:
        print("\n".join(sorted(fighter_names())))
    elif args.rules:
        print("\n".join(sorted(rule_slugs())))
    elif args.gaps:
        for tag, n in gap_counts().most_common():
            print(f"{n:5d}  {tag}")
    else:
        print(json.dumps(summary(), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
