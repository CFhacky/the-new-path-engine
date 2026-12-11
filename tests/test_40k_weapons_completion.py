"""Verify all 441 remaining 40K weapons (completes 2,762/2,762 real corpus entries)."""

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

FILES = (
    ROOT / "scripts/importers/data/translated/40k-weapons-batch1.json",
    ROOT / "scripts/importers/data/translated/40k-weapons-batch2.json",
)


class WeaponsCompletionReceipts(unittest.TestCase):
    def test_all_441_receipts_validate_and_match_export(self):
        total = 0
        for path in FILES:
            entries = json.loads(path.read_text(encoding="utf8"))
            total += len(entries)
            for written in entries:
                fam, book, name = written.split("|", 2)
                with self.subTest(book=book, name=name):
                    key = translated.row_key(fam, book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))
        self.assertEqual(total, 441)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class WeaponsCompletionRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_melee_and_ranged_weapons_match_between_python_and_rust(self):
        for sel, action, dice_tape in (
            ("hobgoblin+tr-armoured-gauntlet", "Armoured Gauntlet", [[6, 4]]),
            ("hobgoblin+tr-assault-flamer", "Assault Flamer", [[10, 6]]),
        ):
            with self.subTest(action=action):
                state, _ = fight.build([sel], ["troll"], 1)
                state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], *dice_tape], cursor=0)
                plan = {"main": action}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)


if __name__ == "__main__":
    unittest.main()
