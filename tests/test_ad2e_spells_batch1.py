"""Verify 10 AD&D 2e spells from Other-editions queue (ranks 146-160)."""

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
    ("Menzoberranzan Boxed Set (2e)", "Air Tread"),
    ("FOR7 Giantcraft (2e)", "Berserk Fury"),
    ("Menzoberranzan Boxed Set (2e)", "Blessing of Vhaeraun"),
    ("Menzoberranzan Boxed Set (2e)", "Cling"),
    ("Menzoberranzan Boxed Set (2e)", "Cloak of Dark Power"),
    ("Menzoberranzan Boxed Set (2e)", "Cloak of Gaer"),
    ("Menzoberranzan Boxed Set (2e)", "Cloak of Insanity"),
    ("Menzoberranzan Boxed Set (2e)", "Conceal Item"),
    ("FOR2 Drow of the Underdark (2e)", "Continual Faerie Fire"),
    ("Ravenloft Campaign Setting (2e)", "Corpse Whisper"),
)


class Ad2eSpellsBatch1(unittest.TestCase):
    def test_all_ten_receipts_validate_and_match_export(self):
        self.assertEqual(len(EXPECTED), 10)
        for book, name in EXPECTED:
            with self.subTest(book=book, name=name):
                key = translated.row_key("ad2e_spell", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_ad2e_spells_attach_to_cards(self):
        bv, _ = fight.sheet("hobgoblin+tr-blessing-of-vhaeraun", {})
        self.assertEqual(bv["card"]["noncombat"]["Blessing of Vhaeraun"]["fields"]["attack_bonus"], 5)

        cw, _ = fight.sheet("hobgoblin+tr-corpse-whisper", {})
        self.assertEqual(cw["card"]["noncombat"]["Corpse Whisper"]["fields"]["spell_level"], 3)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class CloakOfInsanityRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_cloak_of_insanity_matches_between_python_and_rust(self):
        state, _ = fight.build(["hobgoblin+tr-cloak-of-insanity"], ["troll"], 1)
        state.update(order=[0, 1])
        plan = {"main": "Cloak of Insanity"}
        ref = fight.r.step(copy.deepcopy(state), plan)
        nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(nat, ref)
        mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
        self.assertTrue({("test_pass.fear", 1), ("test_pass.psychic_mind", 1)} <= mods)
        self.assertEqual(ref[0]["units"][0]["left"]["cloak_of_insanity_slots"], 0)


if __name__ == "__main__":
    unittest.main()
