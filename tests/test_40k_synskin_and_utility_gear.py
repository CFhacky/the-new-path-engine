"""Verify 16 Synskin and 40K utility gear entries across Python and Rust."""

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

ARMOUR_WEARER = str(ROOT / "examples" / "characters" / "controls" / "armour-wearer.json")


class SynskinAndUtilityGear(unittest.TestCase):
    def test_all_sixteen_receipts_validate_and_match_export(self):
        expected = [
            ("Black Crusade — Core Rulebook", "Synskin"),
            ("Dark Heresy — Core Rulebook", "Synskin"),
            ("Only War — Core Rulebook", "Synskin"),
            ("Rogue Trader — Core Rulebook", "Synskin"),
            ("Black Crusade — Core Rulebook", "Bionic Arm"),
            ("Dark Heresy — Core Rulebook", "Bionic Arm"),
            ("Only War — Core Rulebook", "Bionic Arm"),
            ("Dark Heresy — Core Rulebook", "De-Tox"),
            ("Deathwatch — Core Rulebook", "De-Tox"),
            ("Only War — Core Rulebook", "De-Tox"),
            ("Black Crusade — Core Rulebook", "Internal Reservoir"),
            ("Only War — Core Rulebook", "Internal Reservoir"),
            ("Only War — Core Rulebook", "Recoil Gloves"),
            ("Rogue Trader — Core Rulebook", "Recoil Gloves"),
            ("Only War — Core Rulebook", "Sacred Unguents"),
            ("Rogue Trader — Core Rulebook", "Sacred Unguents"),
        ]
        for book, name in expected:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_gear", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    @unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
    def test_synskin_replaces_chassis_and_adds_stealth_mods_in_both_engines(self):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
        for book_slug in ("black-crusade-core-rulebook", "dark-heresy-core-rulebook",
                          "only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(book=book_slug):
                sel = f"{ARMOUR_WEARER}+tr-synskin-from-{book_slug}-wh40krp-gear"
                state, _ = fight.build([sel], ["troll"], 0)
                # Chain shirt (+4 AC, ACP -2) replaced by Synskin (+2 AC, ACP 0): AC 19 -> 17.
                self.assertEqual(state["sheets"][0]["card"]["ac"], 17)
                self.assertEqual(state["sheets"][0]["card"]["armor_check_penalty"], 0)
                mods = state["units"][0]["mods"]
                self.assertTrue(any(m["stat"] == "skill.hide" and m["value"] == 2 for m in mods))
                self.assertTrue(any(m["stat"] == "skill.move_silently" and m["value"] == 2 for m in mods))
                state.update(order=[0, 1], tape=[[20, 15], [6, 6], [6, 6], [6, 6], [8, 4]], cursor=0)
                plan = {"main": "Longsword"}
                self.assertEqual(fight.kernel_bridge.default_step(copy.deepcopy(state), plan),
                                 fight.r.step(copy.deepcopy(state), plan))


if __name__ == "__main__":
    unittest.main()
