"""Verify 15 40K gear and bionic implant conversions across Python and Rust."""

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


class GearAndBionicsReceipts(unittest.TestCase):
    def test_all_fifteen_receipts_validate_and_match_export(self):
        expected = [
            ("Dark Heresy — Core Rulebook", "Amasec"),
            ("Rogue Trader — Core Rulebook", "Amasec"),
            ("Deathwatch — Core Rulebook", "Bionic Heart"),
            ("Only War — Core Rulebook", "Bionic Heart"),
            ("Rogue Trader — Core Rulebook", "Bionic Heart"),
            ("Black Crusade — Core Rulebook", "Cameleoline Cloak"),
            ("Dark Heresy — Core Rulebook", "Cameleoline Cloak"),
            ("Rogue Trader — Core Rulebook", "Cameleoline Cloak"),
            ("Black Crusade — Core Rulebook", "Cranial Armour"),
            ("Only War — Core Rulebook", "Cranial Armour"),
            ("Rogue Trader — Core Rulebook", "Cranial Armour"),
            ("Black Crusade — Core Rulebook", "Multikey"),
            ("Deathwatch — Core Rulebook", "Multikey"),
            ("Only War — Core Rulebook", "Subskin Armour"),
            ("Rogue Trader — Core Rulebook", "Subskin Armour"),
        ]
        for book, name in expected:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_gear", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_multikey_edition_bonuses_are_distinct(self):
        bc = translated.table()[translated.row_key("wh40krp_gear", "Black Crusade — Core Rulebook", "Multikey")][1]
        dw = translated.table()[translated.row_key("wh40krp_gear", "Deathwatch — Core Rulebook", "Multikey")][1]
        self.assertEqual(bc["record"]["effects"][0]["value"], 4)
        self.assertEqual(dw["record"]["effects"][0]["value"], 6)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class GearAndBionicsRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_bionic_heart_and_subskin_armour_reduce_damage_in_both_engines(self):
        for selector, expected_dr in (
            ("bionic-heart-from-only-war-core-rulebook-wh40krp-gear", 1),
            ("subskin-armour-from-only-war-core-rulebook-wh40krp-gear", 2),
        ):
            with self.subTest(selector=selector):
                state, _ = fight.build(["hobgoblin"], [f"troll+tr-{selector}"], 0)
                state.update(order=[0, 1], tape=[[20, 17], [6, 6], [6, 6], [6, 6], [8, 5]], cursor=0)
                plan = {"main": "Longsword"}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                hit = next(e for e in ref[1]["events"] if "dr_applied" in e)
                self.assertEqual(hit["dr_applied"], expected_dr)

    def test_cameleoline_cloak_attaches_hide_modifier(self):
        state, _ = fight.build(["hobgoblin+tr-cameleoline-cloak-from-black-crusade-core-rulebook-wh40krp-gear"],
                               ["troll"], 0)
        self.assertTrue(any(m["stat"] == "skill.hide" and m["value"] == 4 for m in state["units"][0]["mods"]))


if __name__ == "__main__":
    unittest.main()
