"""Verify the five converted Power and Terminator Armour suits in Python and Rust."""

import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated
from test_characters import card

ARMOUR_WEARER = str(ROOT / "examples" / "characters" / "controls" / "armour-wearer.json")
CASES = (
    ("Mantle of Hate", "Black Crusade — Tome of Blood", "mantle-of-hate", 8, 1, -6, 35, 4),
    ("Power Armour", "Black Crusade — Core Rulebook", "power-armour-from-black-crusade-core-rulebook-wh40krp-armour", 8, 1, -6, 35, 4),
    ("Power Armour", "Dark Heresy — Core Rulebook", "power-armour-from-dark-heresy-core-rulebook-wh40krp-armour", 8, 1, -6, 35, 4),
    ("Power Armour", "Rogue Trader — Core Rulebook", "power-armour-from-rogue-trader-core-rulebook-wh40krp-armour", 8, 1, -6, 35, 4),
    ("Terminator Armour", "Black Crusade — Core Rulebook", "terminator-armour", 14, 0, -8, 45, 6),
)


class PowerArmourReceipts(unittest.TestCase):
    def test_source_digests_and_chassis_replacement(self):
        sword = dict(time="main", effects=[dict(op="profile", accuracy=3, dice="1d8", bonus=2,
                                                ability_terms=dict(attack="str", damage="str", halves=2))])
        for name, book, selector, ap, max_dex, acp, asf, str_bonus in CASES:
            with self.subTest(name=name, book=book):
                key = translated.row_key("wh40krp_armour", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))
                wearer = card("Wearer", hp=60, ac=14, touch=12, armor_bonus=2, armor_check_penalty=0,
                              attributes={"str": 14, "dex": 14}, skills={"Swim": 4, "Climb": 4},
                              abilities={"Longsword": sword})
                fight.graft(wearer, "tr-" + selector)
                # Dex 14 (+2) drops to max_dex (+1 or 0); AC changes by (ap - 2) + (max_dex - 2).
                self.assertEqual(wearer["card"]["ac"], 14 + (ap - 2) + (max_dex - 2))
                self.assertEqual(wearer["card"]["touch"], 12 + (max_dex - 2))
                self.assertEqual(wearer["card"]["armor_check_penalty"], acp)
                self.assertEqual(wearer["card"]["armor_spell_failure"], asf)
                self.assertEqual(wearer["card"]["skills"]["Climb"], 4 + acp)
                self.assertEqual(wearer["card"]["skills"]["Swim"], 4 + 2 * acp)
                rule = wearer["rules"][name]
                self.assertEqual(rule["effects"][0]["stat"], "str")
                self.assertEqual(rule["effects"][0]["value"], str_bonus)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class PowerArmourFight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_strength_bonus_and_parity_in_both_engines(self):
        for name, _book, selector, _ap, _max_dex, _acp, _asf, str_bonus in CASES:
            with self.subTest(name=name):
                state, _ = fight.build([f"{ARMOUR_WEARER}+tr-{selector}"], ["troll"], 0)
                state.update(order=[0, 1], tape=[[20, 15], [6, 6], [6, 6], [6, 6], [8, 4]], cursor=0)
                plan = {"main": "Longsword"}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                mods = ref[0]["units"][0]["mods"]
                self.assertTrue(any(m["stat"] == "str" and m["value"] == str_bonus for m in mods))
                strike = next(e for e in ref[1]["events"] if "raw_damage_before_dr" in e)
                # Base Longsword bonus 2 + (str_bonus // 2) from powered Strength augmentation.
                self.assertEqual(strike["raw_damage_before_dr"], 4 + 2 + str_bonus // 2)


if __name__ == "__main__":
    unittest.main()
