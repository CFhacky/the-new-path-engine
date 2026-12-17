"""Verify 15 WFRP Tome of Corruption Chaos mutations (ranks 82-100)."""

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from scripts.importers import translated

BOOK = "WFRP: Tome of Corruption"

MUTATIONS = (
    ("Acid Excretion", 1),
    ("Addiction", 0),
    ("Additional Eye", 1),
    ("Atrophy", 0),
    ("Beak", 1),
    ("Beast with a Thousand…", 3),
    ("Bestial Appearance", 2),
    ("Beweaponed Extremities", 1),
    ("Bird’s Leg", 0),
    ("Blood Lust", 0),
    ("Blood Substitution", 3),
    ("Breathe Fire", 1),
    ("Burning Body", 3),
    ("Centauroid", 2),
)


class WfrpChaosMutationsBatch1(unittest.TestCase):
    def test_all_fifteen_receipts_validate_and_match_export(self):
        all_names = [name for name, _ in MUTATIONS] + ["Boneless"]
        self.assertEqual(len(all_names), 15)
        for name in all_names:
            with self.subTest(name=name):
                key = translated.row_key("wfrp_mutation", BOOK, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_fourteen_mutation_records_pass_mutation_review(self):
        export_path = os.environ.get("NEW_PATH_CODEX_EXPORT")
        rows_by_key = {}
        if export_path and Path(export_path).exists():
            for r in json.loads(Path(export_path).read_text(encoding="utf8")):
                if r.get("fam") == "wfrp_mutation":
                    rows_by_key.setdefault(translated.row_key(r["fam"], r["book"], r["name"]), []).append(r)
        for name, fear in MUTATIONS:
            with self.subTest(name=name, fear=fear):
                key = translated.row_key("wfrp_mutation", BOOK, name)
                _, entry = translated.table()[key]
                self.assertEqual(entry["record"]["fields"]["fear_points"], fear)
                for row in rows_by_key.get(key, ()):
                    rec, receipt = translated.mutation_review(row, fear)
                    self.assertEqual(rec["fields"]["fear_points"], fear)
                    self.assertTrue(receipt["sha256"])

    def test_boneless_attaches_to_fight_card(self):
        bn, _ = fight.sheet("hobgoblin+tr-boneless", {})
        self.assertEqual(bn["card"]["noncombat"]["Boneless"]["fields"]["fear_points"], 5)
        self.assertEqual(bn["card"]["noncombat"]["Boneless"]["fields"]["wounds_bonus"], 6)


if __name__ == "__main__":
    unittest.main()
