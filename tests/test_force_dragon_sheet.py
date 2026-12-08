"""The published adult force dragon compiles and plays a first roster turn
(Milestone 4: the dragon encounters without their historical controllers)."""

import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests")]
from test_native_translation import PathChecks  # noqa: E402


class ForceDragonSheet(PathChecks, unittest.TestCase):
    sources = ("force-dragon.json",)
    systems = ("35",)

    def test_srd_values_and_receipts(self):
        card = self.compiled["card"]
        self.assertEqual(
            {k: card[k] for k in ("hp", "ac", "touch", "dr", "sr", "bab", "defense", "dodge")},
            dict(hp=877, ac=64, touch=20, dr=15, sr=39, bab=45, defense=17, dodge=13),
        )
        for digest in (
            "14f7b1aa0e6790500d25c569a00951fe8d196c0598a2bcec38cf4c15f75f84e6",
            "4ca81f6f19aa9c97f22dc09f1a82043d9c41c01863a48f2ac48b851ac3f974af",
        ):
            self.assertIn(digest, card["source"])
        routine = self.compiled["rules"]["Full attack"]["effects"]
        self.assertEqual([e["accuracy"] for e in routine], [61, 56, 56, 56, 56, 56])


if __name__ == "__main__":
    unittest.main()
