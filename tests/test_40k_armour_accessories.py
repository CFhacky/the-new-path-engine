"""Verify the final 6 wh40krp_armour entries (Advanced Helmet Systems, Diagnostor Helmet, Masking Screen, Mantles, Slither Boots)."""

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

EXPECTED = (
    ("Rogue Trader — Core Rulebook", "Advanced Helmet Systems"),
    ("Deathwatch — Core Rulebook", "Diagnostor Helmet"),
    ("Deathwatch — First Founding", "Mantle of the Fallen Wolf"),
    ("Deathwatch — Core Rulebook", "Masking Screen"),
    ("Deathwatch — First Founding", "Salamanders’ Mantle"),
    ("Dark Heresy — The Inquisitor's Handbook", "Slither Boots"),
)


class ArmourAccessoriesReceipts(unittest.TestCase):
    def test_all_six_receipts_validate_and_match_export(self):
        for book, name in EXPECTED:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_armour", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_mantles_and_slither_boots_attach(self):
        wolf, _ = fight.sheet("hobgoblin+tr-mantle-of-the-fallen-wolf", {})
        self.assertEqual(wolf["card"]["noncombat"]["Mantle of the Fallen Wolf"]["fields"]["renown_reduction"], 10)

        sal, _ = fight.sheet("hobgoblin+tr-salamanders-mantle", {})
        self.assertTrue(sal["card"]["noncombat"]["Salamanders’ Mantle"]["fields"]["immune_to_ignition"])

        boots, _ = fight.sheet("hobgoblin+tr-slither-boots", {})
        self.assertEqual(boots["card"]["noncombat"]["Slither Boots"]["fields"]["corrosive_ap"], 6)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class ArmourAccessoriesRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_masking_screen_activation_matches_python_and_rust(self):
        state, _ = fight.build(["hobgoblin+tr-masking-screen"], ["troll"], 1)
        state.update(order=[0, 1])
        plan = {"main": "Masking Screen"}
        ref = fight.r.step(copy.deepcopy(state), plan)
        nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(nat, ref)
        mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
        self.assertTrue(
            {
                ("skill.hide", 6),
                ("skill.move_silently", 6),
                ("skill.spot", -2),
                ("skill.listen", -2),
                ("concealment", 20),
            }
            <= mods
        )

    def test_helmet_optical_mods_apply_in_start_state(self):
        s1, _ = fight.build(["hobgoblin+tr-advanced-helmet-systems"], ["hobgoblin"], 0)
        mods1 = {(m["stat"], m["value"]) for m in s1["units"][0]["mods"]}
        self.assertTrue({("skill.spot", 2), ("optical_darkvision", 1)} <= mods1)

        s2, _ = fight.build(["hobgoblin+tr-diagnostor-helmet"], ["hobgoblin"], 0)
        mods2 = {(m["stat"], m["value"]) for m in s2["units"][0]["mods"]}
        self.assertTrue(("optical_darkvision", 1) in mods2)


if __name__ == "__main__":
    unittest.main()
