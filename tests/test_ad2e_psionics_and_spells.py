"""Verify all 116 AD&D 2e psionic powers and 51 remaining AD&D 2e spells."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from scripts.importers import translated

FILES = (
    ROOT / "scripts/importers/data/translated/ad2e-psionics.json",
    ROOT / "scripts/importers/data/translated/ad2e-spells-batch2.json",
)


class Ad2ePsionicsAndSpells(unittest.TestCase):
    def test_all_167_receipts_validate_and_match_export(self):
        total = 0
        for path in FILES:
            entries = json.loads(path.read_text(encoding="utf8"))
            total += len(entries)
            for written in entries:
                fam, book, name = written.split("|", 2)
                with self.subTest(fam=fam, book=book, name=name):
                    key = translated.row_key(fam, book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))
        self.assertEqual(total, 167)

    def test_sample_psionic_and_spell_attach_to_cards(self):
        ac, _ = fight.sheet("hobgoblin+tr-adrenaline-control", {})
        self.assertEqual(ac["card"]["noncombat"]["Adrenaline Control"]["fields"]["pp_cost_35e"], 4)

        ca, _ = fight.sheet("hobgoblin+tr-celestial-army", {})
        self.assertIn("High Magic", ca["card"]["noncombat"]["Celestial Army"]["fields"]["school_2e"])


if __name__ == "__main__":
    unittest.main()
