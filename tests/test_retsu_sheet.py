"""Retsu's sheet compiles from her campaign page and plays a first roster turn
(Milestone 4: the full Retsu encounter without its historical controller).

The historical rehearsals carried Retsu as a neutral card whose scripted
bundles replayed the journal. This sheet is her own: Key 2 from the NPC page,
with each value the page marks pending used as written and the sheet's status
saying so. Every mechanic the roster does not run is listed as omitted.
"""

import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests")]
from test_native_translation import EX, PathChecks  # noqa: E402


class RetsuSheet(PathChecks, unittest.TestCase):
    sources = ("retsu.json",)
    systems = ("35",)

    def test_source_receipts_and_pending_status(self):
        card = self.compiled["card"]
        self.assertIn("pending owner sign-off", card["status"])
        for digest in (
            "81d1db5a456dedd5a961af47aa999d6fc1824cacecdfd7ca5fbefa04e74d340d",
            "f5c86bffaffd44e918ad2f8fe285b38ac3b72234ff34216d27606821420a6d3f",
        ):
            self.assertIn(digest, card["source"])

    def test_key_two_values_from_the_page(self):
        card = self.compiled["card"]
        self.assertEqual(
            {k: card[k] for k in ("hp", "ac", "touch", "dr", "sr", "defense", "dodge", "initiative", "bab")},
            dict(hp=295, ac=30, touch=30, dr=15, sr=31, defense=19, dodge=12, initiative=12, bab=20),
        )
        routine = self.compiled["rules"]["Minazuki"]["effects"]
        self.assertEqual([e["accuracy"] for e in routine], [39, 34, 29, 24])
        self.assertEqual({(e["dice"], e["bonus"], e["critical"]) for e in routine}, {("1d10", 21, 19)})

    def test_heal_spends_a_sixth_level_slot(self):
        heal = self.compiled["rules"]["Kaido heal"]
        self.assertEqual(heal["effects"], [dict(op="heal", value=150)])
        self.assertEqual(heal["cost"], {"slot6": 1})


if __name__ == "__main__":
    unittest.main()
