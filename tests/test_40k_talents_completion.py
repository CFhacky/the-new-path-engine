"""Verify all 415 remaining 40K talents (completes 549/549 tr-40k-talents-queue.json)."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from scripts.importers import translated

FILES = (
    ROOT / "scripts/importers/data/translated/40k-talents-batch1.json",
    ROOT / "scripts/importers/data/translated/40k-talents-batch2.json",
)


class TalentsCompletionReceipts(unittest.TestCase):
    def test_all_415_receipts_validate_and_match_export(self):
        total = 0
        for path in FILES:
            entries = json.loads(path.read_text(encoding="utf8"))
            total += len(entries)
            for written in entries:
                fam, book, name = written.split("|", 2)
                with self.subTest(book=book, name=name):
                    key = translated.row_key(fam, book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))
        self.assertEqual(total, 415)

    def test_sample_talents_attach_to_cards(self):
        ab, _ = fight.sheet("hobgoblin+tr-abhor-the-witch", {})
        self.assertIn("Abhor the Witch", ab["card"]["noncombat"])

        mg, _ = fight.sheet("hobgoblin+tr-maglev-grace", {})
        self.assertIn("Maglev Grace", mg["card"]["noncombat"])


if __name__ == "__main__":
    unittest.main()
