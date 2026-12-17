"""Verify all 185 remaining WFRP Chaos mutations and Gifts (batches 2 and 3, completing wfrp_mutation)."""

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from scripts.importers import translated

BATCH_FILES = (
    ROOT / "scripts/importers/data/translated/wfrp-chaos-mutations-batch2.json",
    ROOT / "scripts/importers/data/translated/wfrp-chaos-mutations-batch3.json",
)


class WfrpChaosMutationsBatch2And3(unittest.TestCase):
    def test_all_185_receipts_validate_and_match_export(self):
        total = 0
        for path in BATCH_FILES:
            entries = json.loads(path.read_text(encoding="utf8"))
            total += len(entries)
            for written in entries:
                fam, book, name = written.split("|", 2)
                with self.subTest(book=book, name=name):
                    key = translated.row_key(fam, book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))
        self.assertEqual(total, 185)

    def test_mutation_review_and_noncombat_gifts(self):
        export_path = os.environ.get("NEW_PATH_CODEX_EXPORT")
        rows_by_key = {}
        if export_path and Path(export_path).exists():
            for r in json.loads(Path(export_path).read_text(encoding="utf8")):
                if r.get("fam") == "wfrp_mutation":
                    rows_by_key.setdefault(translated.row_key(r["fam"], r["book"], r["name"]), []).append(r)

        for path in BATCH_FILES:
            for written, entry in json.loads(path.read_text(encoding="utf8")).items():
                fam, book, name = written.split("|", 2)
                key = translated.row_key(fam, book, name)
                if entry["kind"] == "mutation":
                    fear = entry["record"]["fields"]["fear_points"]
                    for row in rows_by_key.get(key, ()):
                        rec, receipt = translated.mutation_review(row, fear)
                        self.assertEqual(rec["fields"]["fear_points"], fear)
                        self.assertTrue(receipt["sha256"])

        cb, _ = fight.sheet("hobgoblin+tr-cross-breed", {})
        self.assertEqual(cb["card"]["noncombat"]["Cross-Breed"]["fields"]["source_tables"], 4)


if __name__ == "__main__":
    unittest.main()
