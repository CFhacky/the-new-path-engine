"""Verify Enemy, Meditation, and Prosanguine noncombat talent receipts."""

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated


class DowntimeSocialTalents(unittest.TestCase):
    def test_all_thirteen_receipts_validate_and_match_export(self):
        expected = [
            ("Black Crusade Core Rulebook", "Enemy"),
            ("Deathwatch Core Rulebook", "Enemy"),
            ("Only War Core Rulebook", "Enemy"),
            ("Rogue Trader Core Rulebook", "Enemy"),
            ("Black Crusade Core Rulebook", "Meditation"),
            ("Dark Heresy Core Rulebook", "Meditation"),
            ("Deathwatch Core Rulebook", "Meditation"),
            ("Only War Core Rulebook", "Meditation"),
            ("Black Crusade Core Rulebook", "Prosanguine"),
            ("Dark Heresy Core Rulebook", "Prosanguine"),
            ("Deathwatch Core Rulebook", "Prosanguine"),
            ("Only War Core Rulebook", "Prosanguine"),
            ("Rogue Trader Core Rulebook", "Prosanguine"),
        ]
        for book, name in expected:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_talent", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    @unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
    def test_noncombat_records_attach_and_preserve_rust_fight_parity(self):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
        base_trace, _, _, _ = fight.run(["hobgoblin"], ["troll"], 2)
        with_records, _, _, engine = fight.run(
            ["hobgoblin+tr-enemy-from-black-crusade-core-rulebook-wh40krp-talent"
             "+tr-meditation-from-only-war-core-rulebook-wh40krp-talent"
             "+tr-prosanguine-from-black-crusade-core-rulebook-wh40krp-talent"],
            ["troll"],
            2,
        )
        self.assertEqual(engine, "Rust kernel")
        self.assertEqual(with_records["tape"], base_trace["tape"])


if __name__ == "__main__":
    unittest.main()
