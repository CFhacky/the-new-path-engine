"""Inventory source and executable coverage across the Engine or a Codex export."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

if __package__:
    from . import combat_spells, field_spells, rule_sources, transcribed
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts import combat_spells, field_spells, rule_sources, transcribed


def coverage(rows):
    adapters = {}
    for name in combat_spells.SUPPORTED:
        adapters[("35", "spell", rule_sources.key(name))] = combat_spells.evidence(name)
    for name in field_spells.SUPPORTED:
        adapters[("35", "spell", rule_sources.key(name))] = hashlib.sha256(
            field_spells.records()[name.casefold()]["text"].encode()
        ).hexdigest()
    for name, row in transcribed.sources().items():
        adapters[("35", row["fam"], rule_sources.key(name))] = transcribed.digest(row)

    counts = defaultdict(Counter)
    results = []
    for row in rows:
        edition = rule_sources.edition(row["sys"])
        family = row["fam"]
        name = row["name"]
        full = row.get("full")
        digest = adapters.get((edition, family, rule_sources.key(name)))
        if digest and digest == transcribed.digest(row):
            status = "source_matches_adapter" if full else "metadata_matches_adapter"
        elif digest and full:
            actual = hashlib.sha256(full.encode()).hexdigest()
            status = "source_matches_adapter" if actual == digest else "source_differs_from_adapter"
        elif not full:
            status = "missing_full_text"
        else:
            status = "needs_adapter"
        counts[edition, family][status] += 1
        results.append(dict(edition=edition, family=family, name=name,
                            book=row.get("book"), page=row.get("page"), status=status))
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
