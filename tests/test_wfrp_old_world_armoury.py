"""Verify all 53 WFRP Old World Armoury gear entries (weapons, armour, siege/snare)."""

import copy
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated

DATA_PATH = ROOT / "scripts/importers/data/translated/wfrp-old-world-armoury.json"


class OldWorldArmouryReceipts(unittest.TestCase):
    def test_all_fifty_three_receipts_validate_and_match_export(self):
        entries = json.loads(DATA_PATH.read_text(encoding="utf8"))
        self.assertEqual(len(entries), 53)
        for written in entries:
            fam, book, name = written.split("|", 2)
            with self.subTest(book=book, name=name):
                key = translated.row_key(fam, book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_hide_armour_and_noncombat_siege_gear_attach(self):
        hide, _ = fight.sheet("examples/characters/controls/armour-wearer.json+tr-hide-armour", {})
        self.assertEqual(hide["card"]["armor_check_penalty"], -3)
        self.assertEqual(hide["card"]["armor_spell_failure"], 20)

        bt, _ = fight.sheet("hobgoblin+tr-bolt-thrower-from-old-world-armoury-wfrp-gear", {})
        self.assertEqual(bt["card"]["noncombat"]["Bolt Thrower"]["fields"]["crew"], 8)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class OldWorldArmouryRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_claymore_and_hochland_rifle_match_between_python_and_rust(self):
        for sel, action, sides in (
            ("hobgoblin+tr-claymore", "Claymore", 10),
            ("hobgoblin+tr-hochland-long-rifle", "Hochland Long Rifle", 12),
        ):
            with self.subTest(action=action):
                state, _ = fight.build([sel], ["troll"], 1)
                state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [sides, 6], [sides, 4]], cursor=0)
                plan = {"main": action}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)


if __name__ == "__main__":
    unittest.main()
