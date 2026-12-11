"""Verify 10 D&D 5e wondrous items converted per 5e-conversion-dictionary.md."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated

EXPECTED = (
    ("Diabolical Designs (5e, 3pp)", "Abyssal Band"),
    ("Diabolical Designs (5e, 3pp)", "Abyssal Bone Ring"),
    ("Diabolical Designs (5e, 3pp)", "Abyssal Ink"),
    ("Diabolical Designs (5e, 3pp)", "Abyssal Tattoo Ink"),
    ("Tasha's Cauldron of Everything (5e)", "ALL-PURPOSE TOOL"),
    ("Chains of Asmodeus (5e, 3pp)", "Amulet of Appearance"),
    ("Chains of Asmodeus (5e, 3pp)", "Amulet of Betrayal"),
    ("Chains of Asmodeus (5e, 3pp)", "Amulet of Duplicity"),
    ("Tasha's Cauldron of Everything (5e)", "AMULET OF THE DEVOUT"),
    ("Treasures of Avernus (5e, 3pp)", "Amulet of the Yugoloths"),
)


class FiveEWondrousItemsBatch1(unittest.TestCase):
    def test_all_ten_receipts_validate_and_match_export(self):
        self.assertEqual(len(EXPECTED), 10)
        for book, name in EXPECTED:
            with self.subTest(book=book, name=name):
                key = translated.row_key("dnd5e_item", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_items_attach_without_5e_vocabulary(self):
        ring, _ = fight.sheet("hobgoblin+tr-abyssal-bone-ring", {})
        rec = ring["card"]["noncombat"]["Abyssal Bone Ring"]
        self.assertTrue(rec["fields"]["fear_save_roll_twice_higher"])
        self.assertNotIn("advantage", rec["verdict"][0].lower())

        betrayal, _ = fight.sheet("hobgoblin+tr-amulet-of-betrayal", {})
        self.assertEqual(betrayal["card"]["noncombat"]["Amulet of Betrayal"]["fields"]["action"], "swift")

        tool, _ = fight.sheet("hobgoblin+tr-all-purpose-tool", {})
        self.assertEqual(tool["card"]["noncombat"]["ALL-PURPOSE TOOL"]["fields"]["masterwork_craft_bonus"], 2)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class AmuletOfAppearanceRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(cls.exe))

    def test_amulet_of_appearance_grants_fear_immunity_in_python_and_rust(self):
        state, _ = fight.build(["hobgoblin+tr-amulet-of-appearance"], ["hobgoblin"], 2)
        mods = state["units"][0]["mods"]
        self.assertTrue(any(m["stat"] == "test_pass.fear" and m["value"] == 1 for m in mods))
        request = dict(
            version=1,
            scope="simulation",
            start=dict(reports=state["sheets"], actors=state["actors"], seed=2, scoped=True),
        )
        response = subprocess.run(
            [str(self.exe)],
            input=json.dumps(request) + "\n",
            text=True,
            encoding="utf8",
            capture_output=True,
            check=True,
        )
        rust_state = json.loads(response.stdout)["state"]
        rust_mods = rust_state["units"][0]["mods"]
        self.assertTrue(any(m["stat"] == "test_pass.fear" and m["value"] == 1 for m in rust_mods))
        self.assertEqual(rust_state["order"], state["order"])


if __name__ == "__main__":
    unittest.main()
