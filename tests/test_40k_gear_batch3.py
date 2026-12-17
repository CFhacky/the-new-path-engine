"""Verify 46 40K gear entries (Gear Batch 3: ranks 100-205)."""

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

DATA_PATH = ROOT / "scripts/importers/data/translated/40k-gear-batch3.json"


class GearBatch3Receipts(unittest.TestCase):
    def test_all_forty_six_receipts_validate_and_match_export(self):
        entries = json.loads(DATA_PATH.read_text(encoding="utf8"))
        self.assertEqual(len(entries), 46)
        for written in entries:
            fam, book, name = written.split("|", 2)
            with self.subTest(book=book, name=name):
                key = translated.row_key(fam, book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_gear_batch3_attaches(self):
        nr, _ = fight.sheet("hobgoblin+tr-null-rod", {})
        self.assertTrue(nr["card"]["noncombat"]["Null Rod"]["fields"]["anti_psychic_rod"])

        rx, _ = fight.sheet("hobgoblin+tr-resuscitex", {})
        self.assertTrue(rx["card"]["noncombat"]["Resuscitex"]["fields"]["revives_unconscious"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class GearBatch3Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_night_cloak_and_interkeratic_implants_apply_start_mods(self):
        s1, _ = fight.build(["hobgoblin+tr-night-cloak"], ["hobgoblin"], 0)
        self.assertTrue(("skill.hide", 4) in {(m["stat"], m["value"]) for m in s1["units"][0]["mods"]})

        s2, _ = fight.build(["hobgoblin+tr-interkeratic-implants"], ["hobgoblin"], 0)
        self.assertTrue(("photon_flash_immune", 1) in {(m["stat"], m["value"]) for m in s2["units"][0]["mods"]})


if __name__ == "__main__":
    unittest.main()
