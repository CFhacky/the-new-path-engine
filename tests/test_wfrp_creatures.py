"""Verify all 27 remaining WFRP creatures (completes 296/296 tr-wfrp-queue.json)."""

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

DATA_PATH = ROOT / "scripts/importers/data/translated/wfrp-creatures.json"


class WfrpCreaturesReceipts(unittest.TestCase):
    def test_all_twenty_seven_creatures_validate_and_match_export(self):
        entries = json.loads(DATA_PATH.read_text(encoding="utf8"))
        self.assertEqual(len(entries), 27)
        for written in entries:
            fam, book, name = written.split("|", 2)
            with self.subTest(book=book, name=name):
                key = translated.row_key(fam, book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class WfrpCreaturesRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_squig_and_wight_fight_in_python_and_rust(self):
        for fighter, action in (("squig-tr", "Massive Jaws"), ("wight-tr", "Wight Blade")):
            with self.subTest(fighter=fighter):
                state, _ = fight.build([fighter], ["troll"], 1)
                state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [8, 5]], cursor=0)
                plan = {"main": action}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)


if __name__ == "__main__":
    unittest.main()
