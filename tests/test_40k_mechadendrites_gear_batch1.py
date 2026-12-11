"""Verify 54 40K mechadendrites and multi-book gear entries (Gear Batch 1)."""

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

DATA_PATH = ROOT / "scripts/importers/data/translated/40k-mechadendrites-and-gear-batch1.json"


class MechadendritesGearBatch1Receipts(unittest.TestCase):
    def test_all_fifty_four_receipts_validate_and_match_export(self):
        entries = json.loads(DATA_PATH.read_text(encoding="utf8"))
        self.assertEqual(len(entries), 54)
        for written in entries:
            fam, book, name = written.split("|", 2)
            with self.subTest(book=book, name=name):
                key = translated.row_key(fam, book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_mechadendrites_and_gear_attach(self):
        bm, _ = fight.sheet("hobgoblin+tr-ballistic-mechadendrite-from-black-crusade-core-rulebook-wh40krp-gear", {})
        self.assertEqual(bm["card"]["noncombat"]["Ballistic Mechadendrite"]["fields"]["limb_length_m"], 2)

        ph, _ = fight.sheet("hobgoblin+tr-astartes-psychic-hood", {})
        self.assertTrue(ph["card"]["noncombat"]["Astartes Psychic Hood"]["fields"]["nullifies_enemy_psychic"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class MechadendritesGearBatch1Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_barrage_drug_matches_between_python_and_rust(self):
        for book_slug in ("black-crusade-tome-of-excess", "rogue-trader-hostile-acquisitions"):
            with self.subTest(book=book_slug):
                sel = f"hobgoblin+tr-barrage-from-{book_slug}-wh40krp-gear"
                state, _ = fight.build([sel], ["troll"], 1)
                state.update(order=[0, 1])
                plan = {"main": "Barrage"}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
                self.assertTrue({("accuracy", 4), ("bonus", 4), ("fort", 4)} <= mods)
                self.assertEqual(ref[0]["units"][0]["left"]["barrage_doses"], 0)

    def test_optical_mechadendrite_chameleoline_and_synthmuscle_apply_start_mods(self):
        s1, _ = fight.build(["hobgoblin+tr-optical-mechadendrite-from-black-crusade-core-rulebook-wh40krp-gear"], ["hobgoblin"], 0)
        mods1 = {(m["stat"], m["value"]) for m in s1["units"][0]["mods"]}
        self.assertTrue({("skill.spot", 2), ("skill.listen", 2), ("optical_infravision", 1)} <= mods1)

        s2, _ = fight.build(["hobgoblin+tr-chameleoline-cloak"], ["hobgoblin"], 0)
        self.assertTrue(("skill.hide", 4) in {(m["stat"], m["value"]) for m in s2["units"][0]["mods"]})

        s3, _ = fight.build(["examples/characters/controls/armour-wearer.json+tr-synthmuscle-from-black-crusade-core-rulebook-wh40krp-gear"], ["hobgoblin"], 0)
        self.assertTrue(("str", 2) in {(m["stat"], m["value"]) for m in s3["units"][0]["mods"]})


if __name__ == "__main__":
    unittest.main()
