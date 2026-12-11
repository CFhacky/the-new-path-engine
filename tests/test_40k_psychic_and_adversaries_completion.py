"""Verify all 25 40K adversaries and 338 remaining 40K psychic powers (completes 386/386 queue)."""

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
    ROOT / "scripts/importers/data/translated/40k-adversaries.json",
    ROOT / "scripts/importers/data/translated/40k-psychic-batch1.json",
    ROOT / "scripts/importers/data/translated/40k-psychic-batch2.json",
)


class PsychicAndAdversariesCompletionReceipts(unittest.TestCase):
    def test_all_363_receipts_validate_and_match_export(self):
        total = 0
        for path in FILES:
            entries = json.loads(path.read_text(encoding="utf8"))
            total += len(entries)
            for written in entries:
                fam, book, name = written.split("|", 2)
                with self.subTest(fam=fam, book=book, name=name):
                    key = translated.row_key(fam, book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))
        self.assertEqual(total, 363)

    def test_sample_psychic_power_attaches(self):
        aw, _ = fight.sheet("hobgoblin+tr-abhorrent-ward", {})
        self.assertIn("Abhorrent Ward", aw["card"]["noncombat"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class AdversaryRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_deff_dread_fights_in_python_and_rust(self):
        state, _ = fight.build(["deff-dread-tr"], ["troll"], 1)
        state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [8, 5]], cursor=0)
        plan = {"main": "Adversary Strike"}
        ref = fight.r.step(copy.deepcopy(state), plan)
        nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(nat, ref)


if __name__ == "__main__":
    unittest.main()
