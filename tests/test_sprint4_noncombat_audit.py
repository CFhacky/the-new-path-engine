"""Verify Sprint 4 typed noncombat effects, proficiencies, senses, and honest bound receipts."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight  # noqa: E402
import noncombat  # noqa: E402
from scripts.importers import translated  # noqa: E402


class Sprint4NoncombatTests(unittest.TestCase):
    def test_promoted_proficiencies_and_mundane_noncombat_are_bound_and_attach(self):
        cases = (
            ("hobgoblin+tr-basic-weapon-training", "Basic Weapon Training", "proficiency"),
            ("hobgoblin+tr-weapon-training-from-black-crusade-core-rulebook-wh40krp-talent", "Weapon Training", "proficiency"),
            ("hobgoblin+tr-data-slate", "Data-slate", "information"),
            ("hobgoblin+tr-uplifting-primer", "Uplifting Primer", "information"),
            ("hobgoblin+tr-abyssal-ink", "Abyssal Ink", "uses"),
            ("hobgoblin+tr-curtain-of-spying", "Curtain of Spying", "information"),
        )
        for sel, label, op in cases:
            with self.subTest(sel=sel):
                rep, _ = fight.sheet(sel, {})
                rec = rep["card"]["noncombat"][label]
                self.assertEqual(rec["effects"][0]["op"], op)

    def test_noncombat_check_mod_and_sense_effects_sum_cleanly(self):
        rep, _ = fight.sheet(
            "hobgoblin+tr-utility-mechadendrite-from-black-crusade-core-rulebook-wh40krp-gear"
            "+tr-master-chirurgeon-from-black-crusade-core-rulebook-wh40krp-talent",
            {},
        )
        mod_tech, src_tech = noncombat.modifier(rep["card"], "Tech-Use", "3.5e")
        self.assertEqual(mod_tech, 2)
        self.assertEqual(src_tech, ["Utility Mechadendrite"])

        mod_heal, src_heal = noncombat.modifier(rep["card"], "heal", "3.5e")
        self.assertEqual(mod_heal, 2)
        self.assertEqual(src_heal, ["Master Chirurgeon"])

        eye, _ = fight.sheet("hobgoblin+tr-eyepatch-of-sight", {})
        eff = eye["card"]["noncombat"]["Eyepatch of Sight"]["effects"]
        self.assertEqual(eff[0], {"op": "sense", "sense": "true seeing", "range_ft": 60})
        self.assertEqual(eff[1], {"op": "uses", "count": 1, "per": "day"})

    def test_laud_hailer_and_proficiencies_match_export(self):
        for fam, book, name in (
            ("wh40krp_gear", "Only War — Core Rulebook", "Laud Hailer"),
            ("wh40krp_talent", "Rogue Trader Core Rulebook", "Heavy Weapon Training"),
            ("dnd5e_item", "Diabolical Designs (5e, 3pp)", "Abyssal Ink"),
        ):
            key = translated.row_key(fam, book, name)
            self.assertTrue(translated.valid(key))
            self.assertTrue(translated.source_matches(key))


if __name__ == "__main__":
    unittest.main()
