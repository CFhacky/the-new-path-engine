"""Converter for gear with no combat rule: an inert item record a sheet carries.

A Codex row converts here when the family converters that read it agree it
holds no combat rule, none of them names a primitive it lacks, and its own
text describes the item (more than its table cells) and names no combat
term (COMBAT_TEXT: the converters' tags are triage, and several are
fallbacks that also cover combat items). It becomes a possession record,
not a rule: name, family, edition, book and page, the
cost, weight, availability and encumbrance cells, every structured field the
export gives the row (``fields``), and a pointer to its text in the private
export (``text``: export, family, book, name and the sha256 of the text). No
book text is written anywhere: ``text(record)`` reads it from the export at
run time and checks the digest.

This is the shape D35E gives mundane gear. Its ``loot`` items (vendor/d35e/
packs/items.db:1, "Case, map or scroll"; 124 loot records in that pack) carry
name, quantity, weight, price, ``carried`` and ``equipped``, with empty
``changes``, ``damage.parts`` and ``attack.parts``: the item is owned and
weighed but changes nothing in a fight, and scripts/d35e_import.py
(NOT_RULES) already routes ``loot`` as a record with no combat rule. GCS
does the same for GURPS equipment with no weapons or features
(vendor/gcs-library/Library/Basic Set/Basic Set Equipment.eqp:2224-2231,
"Backpack, Small": description, reference, tech level, tags, base_value,
base_weight). codex_dnd35_items has no mundane-gear record (it leaves such
rows as "source: no combat effect found"), so the record is new here.

A sheet carries the record in its ``inventory`` (abilities.validate_inventory,
the possession object of migration/CARRIED_ITEMS.md): ``carry(sheet,
record)`` adds ``{"state", "location", "item"}``. Possession compiles no rule
and no pool, so the reference turn and the kernel turn run a fight with
carried inert items exactly as without them (tests/test_inert_items.py).

Not carried into the fight: the weight and encumbrance cells are recorded,
not summed. A load or encumbrance penalty (D35E's carried-weight speed and
check penalties, OpenTemple's EncumbranceSkillLevel,
Core/Systems/D20/Conditions/CommonConditionCallbacks.cs:913) is a combat rule
the engine does not yet have, and the cells are in the source's own units
(kg, lb, WFRP encumbrance points), which no ratified rate converts.

Usage:
    python scripts/importers/inert_items.py              # counts per family
"""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sys

NAME = "inert_items"
ROOT = Path(__file__).resolve().parents[2]
ENV = "NEW_PATH_CODEX_EXPORT"
DEFAULT_EXPORT = ROOT.parent / "private" / "codex-build" / "engine_data.json"
EXPORT_LABEL = "codex"

# Family -> the editions (rule_sources.edition) whose rows may be inert gear.
FAMILIES = {
    "wh40krp_gear": {"wh40k roleplay"},
    "wfrp_gear": {"wfrp"},
    "gurps3e_item": {"gurps 3e"},
    "dnd5e_item": {"5e"},
    "terms_and_affixes": {"35", "gurps4"},
}

# A converter's verdict that the row holds no combat rule.
NO_COMBAT = re.compile(
    r"^(?:source: no combat rule in the text\b"      # codex_gurps3e, dnd5e_recovered
    r"|source: no combat effect$"                     # codex_other_editions
    r"|source: no combat rule \("                     # dnd5e_recovered, named non-combat use
    r"|no combat rule: inert item\b)")                # codex_recovered_warhammer
# A verdict that says only that a converter has no record of the row: it
# neither finds nor rules out a combat rule.
NO_RECORD = re.compile(
    r"^source: (?:no structured public record\b"      # other_editions
    r"|not in SRD 5\.1 \(no coded 5e record\)$"        # dnd5e
    r"|variant or hypothetical component spell$"       # recovered_gurps
    r"|component spells unknown or secret$"
    r"|no component spells listed$)")

# The converters' verdicts above are triage, not review: codex_gurps3e tags
# every item it has no hand entry for "no combat rule in the text (utility or
# plot item)" (codex_gurps3e_lib/translate.py item_gap), dnd5e_recovered's tag
# means only that a short keyword list is absent (it misses "Your Strength
# score is 20"), and the reviewed 5e and Warhammer tags miss ability scores,
# granted resistances, summoned or raised creatures and stun attacks. So the
# row's own text must name no combat term either. The list is deliberately
# wide: a row it refuses stays a gap, which is safe; a combat item converted
# as inert would silently drop its rule.
COMBAT_TEXT = re.compile(
    r"\b\d*d\d+\b|(?<![\w.])[+−–-]\s?\d"            # dice, modifiers
    r"|\bdamag|\battack|\bweapon|\barmou?r|\bAC\b|\bhit points\b|\bHP\b|\bhits?\b"
    r"|\bwound|\binjur|\bheal|\bcur(?:e|es|ed|ing)\b|\bsaving throw|\bsaves?\b|\bDC\b"
    r"|\bresist|\bimmun|\bvulnerab|advantage|\bbonus|\bpenalt|\bmodif"
    r"|\bstrength|\bDexterity\b|\bConstitution\b|\bIntelligence\b|\bWisdom\b"
    r"|\bCharisma\b|\bability scores?\b|\bToughness|\bAgility|\bBallistic|\bWillpower"
    r"|\bPerception|\bFellowship|\bST\b|\bDX\b|\bIQ\b|\bHT\b|\bPD\b|\bDR\b|\bfatigue"
    r"|\bskill|\btests?\b|\brolls?\b|\bluck"
    r"|\bstun|\bparaly|\bfrighten|\bfear|\bterror|\bcharm|\bunconscious|\bincapacitat"
    r"|\bpoison|\btoxi|\bdisease|\bblind|\bdeaf|\bsleep|\bgrappl|\brestrain|\bprone\b"
    r"|\bcast(?:s|ing)?\b|\bspell\b(?!s?:)|\bpower\b|\bmana\b"
    r"|\baction\b|\breaction\b|\bspeed\b|\binitiative|\bmove\b|\bmovement\b"
    r"|\bfly|\bflight|\blevitat|\bteleport"
    r"|\bcreatures?\b|\bzombie|\bundead|\bsummon|\bcontrol|\bcommand"
    r"|\bobscur|\binvisib|\bdarkvision|\btruesight|\bkill|\bdeath|\bslay|\bdestroy"
    r"|\bexplo|\bfire\b|\bflame|\bburn|\bacid|\blightning|\bthunder|\bcold\b|\bfreez"
    r"|\bfight|\bcombat|\bbattle|\benem|\bfoe|\bdefen|\bprotect|\bshield|\bblock"
    r"|\bparry|\bdodge|\bevade|\bslime|\bhazard|\btrap\b|\baim\b|\btarget"
    r"|\bcasters?\b|\brolling\b|\bammunition|\bammo\b",
    re.I)
SCREEN_GAP = "source: text names a combat term"
# A row whose text is only its table row (name and cells, no description)
# says nothing either way: the item's rule, if any, is elsewhere in the book.
PROSE_WORDS = 8
NO_PROSE_GAP = "source: no description in the row (table cells only)"


def flat(text):
    """Text with OCR line-end hyphenation joined ("sum- mon") and whitespace
    folded, for the combat-term screen."""
    joined = re.sub(r"(\w)[-­‐‑]\s+(\w)", r"\1\2", text)
    return " ".join(joined.split())


def prose(text):
    """The row's description: the text after its last table cell ("|")."""
    return flat(text or "").rsplit("|", 1)[-1]


def combat_terms(text):
    """The combat terms the screen finds in a row's text (lower-cased)."""
    return sorted({m.group(0).casefold() for m in COMBAT_TEXT.finditer(flat(text or ""))})


# Record cells, from the export's field names (40K Roleplay: weight, cost;
# WFRP: encumbrance, price; GURPS 3e Magic Items: asking_price).
CELLS = {
    "cost": ("cost", "price", "asking_price"),
    "weight": ("weight",),
    "encumbrance": ("encumbrance",),
    "availability": ("availability",),
}
RECORD_KEYS = {"name", "family", "edition", "book", "page", "cost", "weight", "availability",
               "encumbrance", "fields", "text"}
TEXT_KEYS = {"export", "family", "book", "name", "sha256"}


def fold(text):
    """Identity of a book or name: case-folded alphanumerics only."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def clean(value):
    """A field value as the record keeps it: strings with dashes and OCR
    spacing folded (codex_recovered_warhammer.clean), other JSON scalars as
    they are."""
    if isinstance(value, str):
        text = value.replace("–", "-").replace("—", "-").replace("−", "-").replace("×", "x")
        return " ".join(text.split())
    return value


# --------------------------------------------------------------------------
# The private export
# --------------------------------------------------------------------------


def export_path():
    named = os.environ.get(ENV)
    return Path(named) if named else DEFAULT_EXPORT


@lru_cache(maxsize=None)
def _index(path):
    if not path.is_file():
        return None
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    index = defaultdict(list)
    for row in rule_sources.exported(path):
        if row.get("fam") in FAMILIES:
            index[row["fam"], fold(row.get("book")), fold(row["name"])].append(row)
    return dict(index)


def index():
    """{(family, book, name): [rows]} of the in-scope families, or None when
    the private export is absent (CI)."""
    return _index(export_path())


def available():
    return bool(index())


# --------------------------------------------------------------------------
# The record
# --------------------------------------------------------------------------


def record(row):
    """The inert item record of one export row (it must have text)."""
    if not row.get("full"):
        raise ValueError("inert item needs the row's text in the export: " + row["name"])
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    f = row.get("f") or {}
    cell = {}
    for key, names in CELLS.items():
        cell[key] = next((clean(f[k]) for k in names if f.get(k) not in (None, "")), None)
    page = row.get("page")
    return dict(
        name=row["name"], family=row["fam"], edition=rule_sources.edition(row["sys"]),
        book=row.get("book"), page=None if page in (None, "") else str(page), **cell,
        fields={k: clean(v) for k, v in f.items()},
        text=dict(export=EXPORT_LABEL, family=row["fam"], book=row.get("book"),
                  name=row["name"], sha256=digest(row["full"])),
    )


def carries_all(row, item):
    """True when the record keeps every structured field of the row: each
    field in ``fields`` and each named cell from its first non-empty field."""
    f = row.get("f") or {}
    if item["fields"] != {k: clean(v) for k, v in f.items()}:
        return False
    for key, names in CELLS.items():
        present = [k for k in names if f.get(k) not in (None, "")]
        if (item[key] is None) != (not present):
            return False
        if present and item[key] != clean(f[present[0]]):
            return False
    return True


def text(item):
    """The row's text, read from the private export at run time. Raises
    LookupError when the export is absent or no row has that digest."""
    pointer = item["text"]
    rows = (index() or {}).get((pointer["family"], fold(pointer["book"]), fold(pointer["name"])), [])
    for row in rows:
        if row.get("full") and digest(row["full"]) == pointer["sha256"]:
            return row["full"]
    raise LookupError("text not in the private export: " + pointer["name"])


def carry(sheet, item, *, state="carried", location="pack"):
    """Add an inert item record to a sheet's inventory under its name."""
    inventory = sheet.setdefault("inventory", {})
    label = item["name"]
    if label in inventory:
        raise ValueError("inventory already holds " + label)
    inventory[label] = dict(state=state, location=location, item=item)
    return sheet


# --------------------------------------------------------------------------
# Plug-in contract (scripts/importers/__init__.py)
# --------------------------------------------------------------------------


def _parts(gap):
    return [p for p in str(gap or "").split("; ") if p]


def verdict(edition, family, book, name):
    """('inert', None) when every other converter that reads the row finds no
    combat rule and the row's text describes it (PROSE_WORDS) without naming
    a combat term (COMBAT_TEXT), else (None, why). Rows another converter
    compiles are left to it."""
    from . import converters

    no_combat = False
    for module in converters():
        if module.NAME == NAME or getattr(module, "SECONDARY", False):
            continue
        if module.codex_converted(edition, family, book, name):
            return None, module.NAME + " converts the row"
        gap = getattr(module, "codex_gap", None)
        for part in _parts(gap(edition, family, book, name) if gap else None):
            if NO_COMBAT.match(part):
                no_combat = True
            elif not NO_RECORD.match(part):
                return None, f"{module.NAME}: {part}"
    if not no_combat:
        return None, "no converter finds the row free of combat rules"
    rows = (index() or {}).get((family, fold(book), fold(name)), [])
    if any(len(prose(r.get("full")).split()) < PROSE_WORDS for r in rows):
        return None, f"{NAME}: {NO_PROSE_GAP}"
    terms = sorted({t for r in rows for t in combat_terms(r.get("full"))})
    if terms:
        return None, f"{NAME}: {SCREEN_GAP} ({', '.join(terms[:3])})"
    return "inert", None


@lru_cache(maxsize=None)
def _status(edition, family, book, name):
    if edition not in FAMILIES.get(family, ()):
        return False
    rows = (index() or {}).get((family, fold(book), fold(name)))
    if not rows or not all(r.get("full") for r in rows):
        return False
    if verdict(edition, family, book, name)[0] != "inert":
        return False
    return all(carries_all(r, record(r)) for r in rows)


def codex_converted(edition, family, book, name):
    return _status(edition, family, book, name)


def records(edition, family, book, name):
    """The inert item records of a converted row (one per export row)."""
    if not codex_converted(edition, family, book, name):
        raise LookupError("not an inert item: " + str(name))
    return [record(r) for r in index()[family, fold(book), fold(name)]]


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def report():
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    counts = defaultdict(Counter)
    for (family, _, _), rows in sorted((index() or {}).items()):
        for row in rows:
            edition = rule_sources.edition(row["sys"])
            ok = codex_converted(edition, family, row.get("book"), row["name"])
            counts[family]["converted" if ok else "not inert"] += 1
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.parse_args(argv)
    if not available():
        print(f"no rows: private export missing at {export_path()}")
        return 1
    print(json.dumps({f: dict(c) for f, c in sorted(report().items())}, indent=2))
    return 0


if __name__ == "__main__":
    # verdict() imports the registry relatively, so run as the package module.
    sys.path.insert(0, str(ROOT))
    from scripts.importers import inert_items as _module

    sys.exit(_module.main())
