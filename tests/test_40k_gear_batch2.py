"""Verify 46 40K gear entries (Gear Batch 2: ranks 1-99)."""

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

DATA_PATH = ROOT / "scripts/importers/data/translated/40k-gear-batch2.json"


class GearBatch2Receipts(unittest.TestCase):
    def test_all_forty_six_receipts_validate_and_match_export(self):
        entries = json.loads(DATA_PATH.read_text(encoding="utf8"))
        self.assertEqual(len(entries), 46)
        for written in entries:
            fam, book, name = written.split("|", 2)
            with self.subTest(book=book, name=name):
                key = translated.row_key(fam, book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_gear_batch2_attaches(self):
        fs, _ = fight.sheet("hobgoblin+tr-field-suture", {})
        self.assertEqual(fs["card"]["noncombat"]["Field Suture"]["fields"]["stop_bleeding_bonus_pct"], 30)

        df, _ = fight.sheet("hobgoblin+tr-dilation-field", {})
        self.assertTrue(df["card"]["noncombat"]["Dilation Field"]["fields"]["temporal_field"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class GearBatch2Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_live_rules_apply_start_mods(self):
        s1, _ = fight.build(["hobgoblin+tr-autosanguine-from-only-war-core-rulebook-wh40krp-gear"], ["hobgoblin"], 0)
        self.assertTrue(("natural_healing_rate", 2) in {(m["stat"], m["value"]) for m in s1["units"][0]["mods"]})

        s2, _ = fight.build(["hobgoblin+tr-black-blood"], ["hobgoblin"], 0)
        self.assertTrue(("natural_healing_rate", 2) in {(m["stat"], m["value"]) for m in s2["units"][0]["mods"]})

        s3, _ = fight.build(["hobgoblin+tr-augmented-senses"], ["hobgoblin"], 0)
        mods3 = {(m["stat"], m["value"]) for m in s3["units"][0]["mods"]}
        self.assertTrue({("skill.spot", 2), ("skill.listen", 2)} <= mods3)

        s4, _ = fight.build(["hobgoblin+tr-dialogous-staff"], ["hobgoblin"], 0)
        self.assertTrue(("skill.listen", 2) in {(m["stat"], m["value"]) for m in s4["units"][0]["mods"]})


if __name__ == "__main__":
    unittest.main()
