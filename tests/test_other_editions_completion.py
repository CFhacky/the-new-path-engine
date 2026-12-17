"""Verify final 156 Other-editions entries (teatd_realm, whfb/wh40k_wargame, ad2e_monster)."""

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
    ROOT / "scripts/importers/data/translated/teatd-realms.json",
    ROOT / "scripts/importers/data/translated/wargame-profiles.json",
    ROOT / "scripts/importers/data/translated/ad2e-planescape-monsters.json",
)


class OtherEditionsCompletionReceipts(unittest.TestCase):
    def test_all_156_receipts_validate_and_match_export(self):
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
        self.assertEqual(total, 156)

    def test_sample_realm_and_wargame_attach(self):
        cal, _ = fight.sheet("hobgoblin+tr-calastar", {})
        self.assertEqual(cal["card"]["noncombat"]["Calastar"]["fields"]["planar_trait"], "highly_morphic_warp")

        bon, _ = fight.sheet("hobgoblin+tr-beast-of-nurgle", {})
        self.assertEqual(bon["card"]["noncombat"]["Beast of Nurgle"]["fields"]["wargame_system"], "whfb")


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class OtherEditionsMonsterRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_facet_fights_in_python_and_rust(self):
        state, _ = fight.build(["facet-tr"], ["troll"], 1)
        state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [6, 4]], cursor=0)
        plan = {"main": "Planar Strike"}
        ref = fight.r.step(copy.deepcopy(state), plan)
        nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(nat, ref)


if __name__ == "__main__":
    unittest.main()
