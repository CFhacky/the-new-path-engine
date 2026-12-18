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
    from . import _source_repair
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1]),
                    str(Path(__file__).resolve().parents[2])]
    import codex_dnd35_creature_lib as lib
    import _source_repair

NAME = "codex_dnd35_creature"
EDITION = "35"
FAMILIES = ("creature", "epic_monster")
DATA = Path(__file__).resolve().parent / "data" / "codex_dnd35_creature"
RULES = DATA / "rules.json"
GAPS = DATA / "gaps.json"
# Hand-reviewed gap reasons for rows no repair can convert: header or
# template fragments the Codex split as creatures, rows that need an engine
# primitive. {row key: {"sha256": row text digest, "gap": reason}}; an entry
# applies only while the row's text still hashes to it.
HAND_GAPS = DATA / "hand_gaps.json"
# Hand corrections (a clean reading of a damaged block, made by hand against
# the row's other scans and the book's PDF) live in the private repair store
# beside the found scans; their source names begins with this.
HAND = "hand correction"
# A hand correction may carry four more things (private store fields):
# "creature", the name the page prints for a row the Codex named by a stray
# line ("(Fire, Extraplanar)" is the Large fire elemental): the card and the
# fighter take that name; "confirmed", plausibility guards the reader checked
# on the page (statblock.CONFIRMABLE); "base_attack", the base attack the
# reader worked out from the page for a 3.0 block that prints none and whose
# Hit Dice are class levels (MM2's sample half-golems are 1st-level fighters:
# +1; the type table would give a 1 HD construct +0); and "row", on an entry keyed
# by its own "<family>|<book>|<name>": another creature printed in the same
# table as that row, which the Codex gave no row of its own (MM2 prints the
# Gray Linnorm beside the Dread Linnorm). Such an entry becomes a card of its
# own, tied to the row's text by the row's sha256.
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
    if "row" in entry:
        origin = (f" from a hand reading of a creature printed in the same table "
                  f"({entry['repair']['source']}, sha256 {entry['repair']['sha256']}; the Codex "
                  "has no row for it)")
    elif "repair" in entry:
        origin = (f" from a clean scan of the same block ({entry['repair']['source']}, sha256 "
                  f"{entry['repair']['sha256']}; the row's own text is OCR-damaged)")
    else:
        origin = ""
    head = {
        "name": out.pop("name"),
        "system": out.pop("system"),
        "status": "Codex stat-block conversion (" + family + ", " + book + ")",
        "source": f"{SOURCE} row {entry.get('row', key)}, full-text sha256 {entry['sha256']}; "
        "parsed by scripts/importers/codex_dnd35_creature_lib/statblock.py" + origin,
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
    takes the book's slug before -cx. ``keys`` is the table or a list of row
    keys; a table entry's card name (the name a hand correction read from the
    page) is used in place of the row's."""
    def named(k):
        _, book, name = base_key(k).split("|", 2)
        if isinstance(keys, dict):
            name = keys[k]["rule"]["name"]
        return book, name

    counts = Counter(slug(named(k)[1]) for k in keys)
    out = {}
    for k in sorted(keys):
        book, name = named(k)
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


@lru_cache(maxsize=1)
def _d35e_slugs():
    """Slugs of every creature the D35E import turns into a fighter."""
    return frozenset(slug(x) for x in _scripts("d35e_import").converted_creatures())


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


def _parse_text(text, name, confirmed=(), base_attack=None):
    try:
        sheet, actor, _ = lib.statblock.parse(text, name, dnd5e=_scripts("importers.dnd5e"),
                                              ranges=weapon_ranges(), confirmed=confirmed,
                                              base_attack=base_attack)
        _validate(sheet)
    except Unsupported as exc:
        return None, exc.tag
    except ValueError as exc:
        return None, "rule does not validate: " + str(exc)[:60]
    return (sheet, actor), None


def convert_row(row, repair=None):
    """(entry, None) or (None, gap tag) for one export row. ``repair`` is a
    private source-repair entry (scripts/importers/_source_repair.py): clean
    text of the same block, used only when the row's own text fails on a
    source defect."""
    full = row.get("full")
    parsed, gap = _parse_text(full, row["name"])
    receipt = None
    if repair and repair.get("row"):
        repair = None  # another creature of the row's table (build adds it)
    # A found scan replaces only text that failed on a source defect; a hand
    # correction (a reviewed reading of the printed page) replaces the row's
    # own text whenever it was made for this text.
    hand = bool(repair) and repair.get("source", "").startswith(HAND)
    if (hand or parsed is None and gap.startswith("source:")
            or parsed is not None and _damaged(parsed[0])) and _source_repair.applies(repair, full):
        # A hand correction may also confirm a printed value that a
        # plausibility guard takes for a misread (statblock.CONFIRMABLE), or
        # state the base attack of a 3.0 block of class Hit Dice.
        confirmed, base_attack = _hand_answers(repair) if hand else ((), None)
        name = hand and repair.get("creature") or row["name"]
        fixed, why = _parse_text(repair["text"], name, confirmed, base_attack)
        if fixed is not None and not _damaged(fixed[0]):
            parsed, receipt = fixed, _hand_receipt(repair, confirmed, base_attack)
        elif fixed is None and hand and parsed is None:
            gap = why  # what stops the clean reading, not what the damage hid
    if parsed is None:
        return None, gap
    sheet, actor = parsed
    entry = dict(sha256=digest(full or ""), rule=sheet, actor=actor, params=[])
    if receipt:
        entry["repair"] = receipt
    return entry, None


# --------------------------------------------------------------------------
# Source repair: a clean scan of the same block in the owner's sourcebooks
# --------------------------------------------------------------------------

DAMAGED = ("OCR sign misread fixed", "stat-block labels restored by position")


def _hand_answers(item):
    """(confirmed guards, stated base attack) of a hand correction."""
    return tuple(item.get("confirmed", ())), item.get("base_attack")


def _hand_receipt(item, confirmed, base_attack):
    """The committed receipt of a repair, with what the reader answered."""
    receipt = _source_repair.receipt(item)
    if confirmed:
        receipt["confirmed"] = sorted(confirmed)
    if base_attack is not None:
        receipt["base_attack"] = base_attack
    return receipt


def _damaged(sheet):
    """True when a card was read from damaged text (lost labels, sign misreads):
    a clean scan of the same block, when one exists, is preferred to it (a
    misread that is not a sign, "2d4+4" for "2d4+1", is only caught there)."""
    return any(o.startswith(DAMAGED) for o in sheet.get("omitted", []))

REPAIR_FOLDERS = ("_text/D&D 3.5e", "_text/D&D 3.0", "_md/D&D 3.5e", "_md/_bestiary",
                  "_text/Forgotten Realms", "_text/Dragon Magazine")
_HD = re.compile(r"(\d+d\d+(?:\s*[+-]\s*\d+)?(?:\s+plus\s+\d+d\d+(?:\s*[+-]\s*\d+)?)*)"
                 r"\s*\(\s*(\d+)\s*hp\)")
_HP_NEW = re.compile(r"(?m)^\s*hp\s+(\d+)\s*\((\d+)\s*HD\)")


def _hd_key(hd, hp):
    return re.sub(r"\s+", "", hd) + "|" + hp


def _name_key(text):
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


@lru_cache(maxsize=1)
def _repair_index():
    """{anchor: [(file, offset)]} over every Hit Dice / hp line in the sourcebooks."""
    norm = lib.statblock.normalise
    corpus = _source_repair.corpus(REPAIR_FOLDERS, norm)
    index = {}
    for file, text in corpus.items():
        for m in re.finditer(r"Hit Dice:?\s*" + _HD.pattern, text):
            index.setdefault(_hd_key(m[1], m[2]), []).append((file, m.start()))
        for m in _HP_NEW.finditer(text):
            index.setdefault("hp|" + m[1] + "|" + m[2], []).append((file, m.start()))
    return corpus, index


def _block(text, offset, names):
    """The block around an anchor: from the heading line naming the row (up
    to ten lines back), or four lines back when none does, for 4200 chars."""
    lines_start = offset
    starts = []
    for _ in range(10):
        prev = text.rfind("\n", 0, max(0, lines_start - 1))
        if prev < 0:
            break
        lines_start = prev
        starts.append(prev + 1)
    for s in starts:
        line = text[s:text.find("\n", s)]
        if _name_key(line) in names:
            return text[s:s + 4200], True
    s = starts[min(3, len(starts) - 1)] if starts else offset
    return text[s:s + 4200], False


def find_repair(row):
    """A private repair entry for a row whose text fails, or None."""
    full = row.get("full") or ""
    norm = lib.statblock.normalise(full)
    corpus, index = _repair_index()
    first = next((ln for ln in norm.split("\n") if ln.strip()), "")
    names = {k for k in (_name_key(row["name"]), _name_key(first)) if k}
    anchors = [(_hd_key(m[1], m[2]), int(m[2])) for m in _HD.finditer(norm)][:1]
    anchors += [("hp|" + m[1] + "|" + m[2], int(m[1])) for m in _HP_NEW.finditer(norm)][:1]
    for anchor, hp in anchors:
        for file, offset in index.get(anchor, []):
            text = corpus[file]
            block, named = _block(text, offset, names)
            if not named:
                continue
            parsed, _ = _parse_text(block, row["name"])
            if parsed is None or _damaged(parsed[0]):
                continue
            sheet = parsed[0]
            # The same creature: same hit points, the AC total printed in the row.
            if sheet["hp"] != hp or not re.search(rf"(?<!\d){sheet['ac']}(?!\d)", norm):
                continue
            where = f"{_source_repair.relative(file)} line {_source_repair.line_of(text, offset)}"
            return _source_repair.entry(full, block, where)
    return None


@lru_cache(maxsize=1)
def hand_gaps():
    """{row key: {"sha256", "gap"}} of hand-reviewed gap reasons."""
    if not HAND_GAPS.exists():
        return {}
    return json.loads(HAND_GAPS.read_text(encoding="utf8"))


def repair(export):
    """Find clean sourcebook text for every source-gapped row; write the private
    store. Hand corrections already in the store are kept."""
    rule_sources = _scripts("rule_sources")
    found = {k: v for k, v in _source_repair.load(NAME).items()
             if v.get("source", "").startswith(HAND)}
    for key, row in _keyed(rule_sources.exported(export)):
        if _d35e_has(row["fam"], row.get("book"), row["name"]):
            continue
        parsed, gap = _parse_text(row.get("full"), row["name"])
        if parsed is not None and not _damaged(parsed[0]):
            continue
        if parsed is None and not gap.startswith("source:") or key in found:
            continue
        item = find_repair(row)
        if item:
            found[key] = item
    _source_repair.save(NAME, found)
    return found


def build(export):
    rule_sources = _scripts("rule_sources")
    rules, missing = {}, {}
    repairs = _source_repair.load(NAME)
    for key, row in _keyed(rule_sources.exported(export)):
        if _d35e_has(row["fam"], row.get("book"), row["name"]):
            continue
        entry, gap = convert_row(row, repairs.get(key))
        if entry is not None:
            rules[key] = entry
            continue
        hand = hand_gaps().get(key)
        if hand and hand["sha256"] == digest(row.get("full") or ""):
            gap = hand["gap"]
        missing[key] = gap
    extras = _extras(rule_sources.exported(export), repairs, set(rules) | set(missing))
    rules.update(extras)
    # Every committed card must compile as a sheet.
    _write(rules, missing)
    for key in list(rules):
        report = creature_report(key)
        if not report["ready"]:
            if key not in extras:
                missing[key] = "card does not compile: " + str(report["errors"])[:60]
            del rules[key]
    _write(rules, missing)
    return rules, missing


def _extras(rows, repairs, taken):
    """{key: entry} for the hand-read creatures that share a row's table and
    have no row of their own (store entries with "row"). One whose name the
    Codex or the D35E import already has is left to it."""
    by_key = dict(_keyed(rows))
    names = {slug(base_key(k).split("|", 2)[2]) for k in by_key}
    out = {}
    for key, item in sorted(repairs.items()):
        row = by_key.get(item.get("row"))
        full = row and (row.get("full") or "")
        if (row is None or not item.get("source", "").startswith(HAND)
                or not _source_repair.applies(item, full)):
            continue
        name = key.split("|", 2)[2]
        if key in taken or slug(name) in names or slug(name) in _d35e_slugs():
            continue
        confirmed, base_attack = _hand_answers(item)
        parsed, _ = _parse_text(item["text"], name, confirmed, base_attack)
        if parsed is None:
            continue
        sheet, actor = parsed
        out[key] = dict(sha256=digest(full), rule=sheet, actor=actor, params=[],
                        repair=_hand_receipt(item, confirmed, base_attack), row=item["row"])
    return out


def _write(rules, missing):
    DATA.mkdir(parents=True, exist_ok=True)
    RULES.write_text(json.dumps(dict(sorted(rules.items())), indent=1, ensure_ascii=False)
                     + "\n", encoding="utf8")
    GAPS.write_text(json.dumps(dict(sorted(missing.items())), indent=1, ensure_ascii=False)
                    + "\n", encoding="utf8")
    table.cache_clear()
    gaps.cache_clear()
    hand_gaps.cache_clear()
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
    repairs = _source_repair.load(NAME)
    bad = []
    for k, v in table().items():
        if current.get(v.get("row", k)) != v["sha256"]:
            bad.append(k)
        elif "repair" in v and repairs and (
                k not in repairs or _source_repair.digest(repairs[k]["text"]) != v["repair"]["sha256"]):
            bad.append(k)
    return sorted(bad)


def summary():
    tags = Counter(gaps().values())
    return dict(converted=len(table()), gaps=len(gaps()),
                failures=dict(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", nargs="?", choices=("build", "verify", "summary", "repair"),
                   default="summary")
    p.add_argument("--export", type=Path)
    args = p.parse_args(argv)
    if args.command in ("build", "verify", "repair") and not args.export:
        p.error("--export is required")
    if args.command == "repair":
        found = repair(args.export)
        print(json.dumps(dict(repaired=len(found), store=str(_source_repair.path(NAME))), indent=2))
    elif args.command == "build":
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
