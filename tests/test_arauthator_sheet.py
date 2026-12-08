"""Arauthator's archived test reconstruction compiles and plays a first roster
turn (Milestone 4: the Intervention without its historical controller)."""

import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests")]
from test_native_translation import PathChecks  # noqa: E402


class ArauthatorSheet(PathChecks, unittest.TestCase):
    sources = ("arauthator.json",)
    systems = ("35",)

    def test_profile_values_and_receipts(self):
        card = self.compiled["card"]
        self.assertIn("not canonical", card["status"])
        self.assertEqual(
            {k: card[k] for k in ("hp", "ac", "touch", "dr", "sr", "bab", "defense", "dodge")},
            dict(hp=313, ac=31, touch=8, dr=10, sr=21, bab=26, defense=11, dodge=9),
        )
        for digest in (
            "4c11229a14f98a79cf01a5f12c835fe9e2cca11c8a51af7c3725c3262c32a118",
            "6ca32ea94b5a6407c3afb3c7f8ec3bae19baa6254dc2cdee51b75423dee8c97e",
        ):
            self.assertIn(digest, card["source"])


if __name__ == "__main__":
    unittest.main()
