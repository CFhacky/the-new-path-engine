"""The Ironhall waking module's fighters build, and carry the module's numbers.

Source of the numbers: CFhacky/campaign-development-vault, branch
claude/odin-two-beings, projects/in-progress/odin-two-beings/IRONHALL_01_STAT_BLOCKS.md
(Lirien from IRONHALL_00_SCOPE_AND_SHEETS.md).
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fight  # noqa: E402

EXPECTED = {
    "winter-wolf": (138, 28, 10),
    "winter-wolf-blood-claw": (126, 28, 10),
    "dark-angel-watch": (138, 28, 10),
    "rune-priest-gunnlaug": (138, 28, 10),
    "wolf-priest": (138, 28, 10),
    "long-fang-haldor": (138, 28, 10),
    "iron-priest": (138, 28, 10),
    "ruin-dreadnought": (210, 26, 20),
    "lirien": (126, 22, 7),
    "fenrisian-wolf": (76, 20, 0),
    "thunderwolf": (138, 24, 5),
}


class IronhallFighters(unittest.TestCase):
    def test_each_builds_with_its_numbers(self):
        for name, (hp, ac, dr) in EXPECTED.items():
            with self.subTest(name=name):
                report, actor = fight.sheet(name, {})
                card = report["card"]
                self.assertEqual((card["hp"], card["ac"], card.get("dr", 0)), (hp, ac, dr))
                self.assertTrue(actor["living"])

    def test_lirien_carries_nightwind_the_bastard_sword(self):
        effects = fight.sheet("lirien", {})[0]["rules"]["Nightwind"]["effects"]
        self.assertEqual([(e["accuracy"], e["dice"], e["bonus"], e["critical"]) for e in effects],
                         [(18, "1d10", 5, 18), (13, "1d10", 5, 18), (8, "1d10", 5, 18)])
        self.assertTrue(all(e["riders"] == [{"kind": "negative", "value": "2d6"}] for e in effects))

    def test_arik_tempest_opens_with_tempest(self):
        cards = fight.campaign()
        self.assertEqual(cards["arik-tempest"][0]["card"]["initial_form"], "tempest")
        self.assertNotEqual(cards["arik"][0]["card"].get("initial_form"), "tempest")

    def test_lirien_sr_and_thunderwolf_immunity(self):
        self.assertEqual(fight.sheet("lirien", {})[0]["card"]["sr"], 29)
        self.assertEqual(fight.sheet("thunderwolf", {})[0]["card"]["resistance"]["electricity"], "immune")


if __name__ == "__main__":
    unittest.main()
