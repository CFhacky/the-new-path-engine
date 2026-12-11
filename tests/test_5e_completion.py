"""Verify all 403 remaining D&D 5e entries (completes 423/423 tr-5e-queue.json) and enforce 5e-conversion-dictionary vocabulary."""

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
    ROOT / "scripts/importers/data/translated/5e-creatures.json",
    ROOT / "scripts/importers/data/translated/5e-spells.json",
    ROOT / "scripts/importers/data/translated/5e-items-batch2.json",
    ROOT / "scripts/importers/data/translated/5e-items-batch3.json",
)

BANNED_5E_TERMS = (
    "proficiency bonus",
    "advantage",
    "disadvantage",
    "bonus action",
    "short rest",
    "requires attunement",
)


class FiveECompletionReceipts(unittest.TestCase):
    def test_all_403_receipts_validate_match_export_and_ban_5e_jargon(self):
        total = 0
        for path in FILES:
            entries = json.loads(path.read_text(encoding="utf8"))
            total += len(entries)
            for written, entry in entries.items():
                fam, book, name = written.split("|", 2)
                with self.subTest(fam=fam, book=book, name=name):
                    key = translated.row_key(fam, book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))
                    verdict_blob = " ".join(entry.get("record", {}).get("verdict", [])).lower()
                    scope_blob = entry.get("sheet", {}).get("scope", "").lower()
                    for term in BANNED_5E_TERMS:
                        self.assertNotIn(term, verdict_blob)
                        self.assertNotIn(term, scope_blob)
        self.assertEqual(total, 403)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class FiveECreatureRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_abyssal_sorcerer_fights_in_python_and_rust(self):
        state, _ = fight.build(["abyssal-sorcerer-tr"], ["troll"], 1)
        state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [12, 5], [12, 4]], cursor=0)
        plan = {"main": "Necrotic Touch"}
        ref = fight.r.step(copy.deepcopy(state), plan)
        nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(nat, ref)


if __name__ == "__main__":
    unittest.main()
