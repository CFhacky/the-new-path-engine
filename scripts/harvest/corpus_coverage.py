"""Inventory source and executable coverage across the Engine or a Codex export."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

if __package__:
    from .. import combat_spells, d35e_import, field_spells, importers, rule_sources, transcribed
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts import combat_spells, d35e_import, field_spells, importers, rule_sources, transcribed


def coverage(rows):
    spell_text = {}
    for name in combat_spells.SUPPORTED:
        spell_text[rule_sources.key(name)] = combat_spells.evidence(name)
    for name in field_spells.SUPPORTED:
        spell_text[rule_sources.key(name)] = hashlib.sha256(
            field_spells.records()[name.casefold()]["text"].encode()
        ).hexdigest()
    pinned = {
        (row["fam"], rule_sources.key(name)): row
        for name, row in transcribed.sources().items()
    }

    counts = defaultdict(Counter)
    results = []
    for row in rows:
        edition = rule_sources.edition(row["sys"])
        family = row["fam"]
        name = row["name"]
        full = row.get("full")
        identity = rule_sources.key(name)
        source = pinned.get((family, identity)) if edition == "35" else None
        expected = spell_text.get(identity) if (
            edition == "35" and family == "spell" and row.get("book") == "SRD 3.5"
        ) else None
        same_source = source is not None and (row.get("book"), str(row.get("page") or "")) == (
            source.get("book"), str(source.get("page") or "")
        )
        ocr_pin = transcribed.maneuver_text_pins().get(name) if same_source else None
        indexed_only = same_source and not source.get("full") and not ocr_pin
        if same_source and not indexed_only:
            expected = ocr_pin or hashlib.sha256(source["full"].encode()).hexdigest()
        if indexed_only:
            status = "metadata_match_with_new_text" if full else "metadata_matches_adapter"
        elif not full:
            status = "metadata_matches_adapter" if same_source else "missing_full_text"
        elif expected is None:
            status = "needs_adapter"
        else:
            actual = hashlib.sha256(full.encode()).hexdigest()
            status = "source_matches_adapter" if actual == expected else "source_differs_from_adapter"
        if (
            status in ("needs_adapter", "missing_full_text")
            and edition == "35"
            and d35e_import.codex_converted(family, row.get("book"), name)
        ):
            # Executable through the vendored D35E record (scripts/d35e_import.py).
            status = "d35e_converted"
        gap = None
        if status in ("needs_adapter", "missing_full_text"):
            # Converters in scripts/importers/ (PRC8, TemplePlus, GCS, ...).
            converted, gap = importers.status(edition, family, row.get("book"), name)
            status = converted or status
        counts[edition, family][status] += 1
        entry = dict(edition=edition, family=family, name=name,
                     book=row.get("book"), page=row.get("page"), status=status)
        if gap:
            entry["gap"] = gap
        results.append(entry)
    return [
        dict(edition=edition, family=family, **counts[edition, family])
        for edition, family in sorted(counts)
    ], results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--entries", type=Path, help="Write source identities and status. Keep local.")
    args = parser.parse_args()
    rows = rule_sources.exported(args.export) if args.export else rule_sources.registry()
    counts, entries = coverage(rows)
    if args.entries:
        with args.entries.open("w", encoding="utf8") as stream:
            for entry in entries:
                print(json.dumps(entry, ensure_ascii=False), file=stream)
    print(json.dumps(dict(total=len(entries), families=counts), indent=2))


if __name__ == "__main__":
    main()
