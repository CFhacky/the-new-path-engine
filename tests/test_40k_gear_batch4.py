"""Verify final 46 40K gear entries (Gear Batch 4: ranks 206-275, completes 275/275 gear queue)."""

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

DATA_PATH = ROOT / "scripts/importers/data/translated/40k-gear-batch4.json"


class GearBatch4Receipts(unittest.TestCase):
    def test_all_forty_six_receipts_validate_and_match_export(self):
        entries = json.loads(DATA_PATH.read_text(encoding="utf8"))
        self.assertEqual(len(entries), 46)
        for written in entries:
            fam, book, name = written.split("|", 2)
            with self.subTest(book=book, name=name):
                key = translated.row_key(fam, book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_gear_batch4_attaches(self):
        wc, _ = fight.sheet("hobgoblin+tr-witch-cage", {})
        self.assertTrue(wc["card"]["noncombat"]["Witch Cage"]["fields"]["anti_psyker_restraint"])

        up, _ = fight.sheet("hobgoblin+tr-uplifting-primer", {})
        self.assertTrue(up["card"]["noncombat"]["Uplifting Primer"]["fields"]["mandatory_manual"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class GearBatch4Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_sentinel_array_and_vindicare_gear_apply_start_mods(self):
        s1, _ = fight.build(["hobgoblin+tr-sentinel-array"], ["hobgoblin"], 0)
        mods1 = {(m["stat"], m["value"]) for m in s1["units"][0]["mods"]}
        self.assertTrue({("optical_infravision", 1), ("skill.spot", 4), ("skill.listen", 4)} <= mods1)

        s2, _ = fight.build(["hobgoblin+tr-vindicare-spy-mask"], ["hobgoblin"], 0)
        mods2 = {(m["stat"], m["value"]) for m in s2["units"][0]["mods"]}
        self.assertTrue({("optical_darkvision", 1), ("optical_infravision", 1), ("skill.spot", 4)} <= mods2)

        s3, _ = fight.build(["hobgoblin+tr-vindicare-stealth-suit"], ["hobgoblin"], 0)
        mods3 = {(m["stat"], m["value"]) for m in s3["units"][0]["mods"]}
        self.assertTrue({("skill.hide", 6), ("skill.move_silently", 6)} <= mods3)


if __name__ == "__main__":
    unittest.main()
