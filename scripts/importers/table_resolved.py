"""Converter of last resort: a table-resolved record for every Codex row the
engine cannot automate yet.

The fight converters automate a row when the engine has the primitive its
text needs; the non-combat converter records rows with no fight rule. Every
other row (a missing primitive, a combat re-check, a damaged source) becomes
a table-resolved record: the non-combat record of scripts/noncombat.py with
category "table_resolved". It carries what the row states and the engine can
track (timing cells, uses, charges, stated check modifiers) and, as its
verdict, each converter's reason it could not automate the row (the missing
primitive). A row the non-combat keyword screen held and two readers then
re-read in full (scripts/importers/data/noncombat_reviewed.json) carries
their line instead of the keyword tag: "noncombat: re-read: fight effect:
<what the text does> (needs primitive: <mechanic>)". The effect itself is
applied by the GM at the table: fight.py
lists a fighter's table-resolved records before the fight, and the turn
engines (Python and Rust) validate and echo them without compiling a rule.

Owner ruling (2026-12-09): every remaining row converts this way in one
pass; table-resolved rows are counted apart from automated ("_converted")
and non-combat ("_noncombat") rows, status "<module>_table".

Rows left as gaps: a row without text in the private export. (The rows that
waited on the DR-bypass ruling were translated after the owner's ruling of
2026-12-09, "each system's own rule": abilities DR_BYPASS.) No book text is
written: the record points at the text by sha256.

Usage:
    python scripts/importers/table_resolved.py              # counts by family and reason
    python scripts/importers/table_resolved.py --show NAME  # the record(s)
"""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
import re
import sys
from pathlib import Path

from . import noncombat as nc_import

NAME = "table_resolved"
SECONDARY = True
ROOT = Path(__file__).resolve().parents[2]
CATEGORY = "table_resolved"


def _module_label(gap):
    return gap.split(":", 1)[0] if ":" in gap else ""


@lru_cache(maxsize=None)
def verdict(edition, family, book, name):
    """(reasons, home module, None) for a table-resolved row, else (None, None, why)."""
    from . import converters

    reasons, home = [], None
    for module in converters():
        if module.NAME == NAME:
            continue
        if module.codex_converted(edition, family, book, name):
            return None, None, module.NAME + " converts the row"
        gap = getattr(module, "codex_gap", None)
        for part in nc_import._parts(gap(edition, family, book, name) if gap else None):
            if not nc_import.NEUTRAL.match(part):
                reasons.append(f"{module.NAME}: {part}"[:400])
                home = home or module.NAME
    rows = (nc_import.index() or {}).get((family, nc_import.fold(book), nc_import.fold(name)), [])
    if not rows or not all(r.get("full") for r in rows):
        return None, None, "table_resolved: no text in the export"
    if not reasons:
        reasons = ["no converter recognises the row"]
    if home is None:
        home = "codex"
    return reasons[:16], home, None


def record(row, reasons):
    item = nc_import.record(row, reasons)
    item["category"] = CATEGORY
    return item


@lru_cache(maxsize=None)
def _records(edition, family, book, name):
    reasons, _, _ = verdict(edition, family, book, name)
    if not reasons:
        return None
    sys.path.insert(0, str(ROOT / "scripts"))
    import noncombat as nc

    out = []
    for row in nc_import.index()[family, nc_import.fold(book), nc_import.fold(name)]:
        item = record(row, reasons)
        try:
            nc.validate_record(item, row["name"])
        except ValueError:
            item["effects"] = []
            nc.validate_record(item, row["name"])
        out.append(item)
    return tuple(json.dumps(x, sort_keys=True) for x in out)


# Plug-in contract (scripts/importers/__init__.py)

def codex_converted(edition, family, book, name):
    if not nc_import.available():
        return False
    return _records(edition, family, book, name) is not None


def codex_status(edition, family, book, name):
    _, home, _ = verdict(edition, family, book, name)
    return f"{home}_table" if home else None


def codex_gap(edition, family, book, name):
    if not nc_import.available():
        return None
    _, _, why = verdict(edition, family, book, name)
    return why if why and why.startswith("table_resolved:") else None


def records(edition, family, book, name):
    found = _records(edition, family, book, name)
    if found is None:
        raise LookupError("not a table-resolved record: " + str(name))
    return [json.loads(x) for x in found]


def report():
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    families, reasons, gaps = Counter(), Counter(), Counter()
    for (family, _, _), rows in sorted((nc_import.index() or {}).items()):
        row = rows[0]
        edition = rule_sources.edition(row["sys"])
        if codex_converted(edition, family, row.get("book"), row["name"]):
            families[family] += len(rows)
            first = verdict(edition, family, row.get("book"), row["name"])[0][0]
            reasons[re.sub(r"\d+", "N", first.split(": ", 1)[-1])[:70]] += len(rows)
        else:
            why = codex_gap(edition, family, row.get("book"), row["name"])
            if why:
                gaps[why] += len(rows)
    return families, reasons, gaps


def show(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    found = False
    for (family, _, key), rows in sorted(nc_import.index().items()):
        if key != nc_import.fold(name):
            continue
        found = True
        row = rows[0]
        edition = rule_sources.edition(row["sys"])
        if codex_converted(edition, family, row.get("book"), row["name"]):
            for item in records(edition, family, row.get("book"), row["name"]):
                print(json.dumps(item, indent=2, ensure_ascii=False))
        else:
            why = verdict(edition, family, row.get("book"), row["name"])[2]
            print(f"{family} / {row.get('book')} / {row['name']}: not table-resolved ({why})")
    return 0 if found else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--show", metavar="NAME")
    args = parser.parse_args(argv)
    if not nc_import.available():
        print(f"no rows: private export missing at {nc_import.export_path()}")
        return 1
    if args.show:
        return show(args.show)
    families, reasons, gaps = report()
    print(json.dumps(dict(total=sum(families.values()), families=dict(families.most_common()),
                          gaps=dict(gaps), top_reasons=dict(reasons.most_common(40))), indent=2))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from scripts.importers import table_resolved as _module

    sys.exit(_module.main())
