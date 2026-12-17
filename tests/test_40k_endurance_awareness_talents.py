"""Verify Hardy, Paranoia, Light Sleeper, and Jaded across Python and Rust."""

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
from scripts import abilities
from scripts.importers import translated

FIVE_BOOKS = (
    "Black Crusade Core Rulebook",
    "Dark Heresy Core Rulebook",
    "Deathwatch Core Rulebook",
    "Only War Core Rulebook",
    "Rogue Trader Core Rulebook",
)


class EnduranceAwarenessReceipts(unittest.TestCase):
    def test_all_seventeen_receipts_validate_and_match_export(self):
        expected = [
            *[(book, "Hardy") for book in FIVE_BOOKS],
            *[(book, "Light Sleeper") for book in FIVE_BOOKS],
            ("Black Crusade Core Rulebook", "Paranoia"),
            ("Only War Core Rulebook", "Paranoia"),
            ("Rogue Trader Core Rulebook", "Paranoia"),
            ("Black Crusade Core Rulebook", "Jaded"),
            ("Dark Heresy Core Rulebook", "Jaded"),
            ("Only War Core Rulebook", "Jaded"),
            ("Rogue Trader Core Rulebook", "Jaded"),
        ]
        for book, name in expected:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_talent", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_awareness_and_jaded_attach_to_cards(self):
        ls, _ = fight.sheet("hobgoblin+tr-light-sleeper-from-only-war-core-rulebook-wh40krp-talent", {})
        self.assertTrue(ls["card"]["noncombat"]["Light Sleeper"]["fields"]["awake_while_asleep"])
        jd, _ = fight.sheet("hobgoblin+tr-jaded-from-black-crusade-core-rulebook-wh40krp-talent", {})
        self.assertTrue(jd["card"]["noncombat"]["Jaded"]["fields"]["mundane_horror_immune"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class EnduranceAwarenessRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(cls.exe))

    def test_paranoia_adds_two_to_initiative_in_python_and_rust(self):
        for book_slug in ("black-crusade-core-rulebook", "only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(book=book_slug):
                sel = f"hobgoblin+tr-paranoia-from-{book_slug}-wh40krp-talent"
                state, _ = fight.build([sel], ["hobgoblin"], 5)
                base, _ = fight.build(["hobgoblin"], ["hobgoblin"], 5)
                self.assertEqual(abilities.initiative(state["sheets"][0], state["units"][0]),
                                 abilities.initiative(base["sheets"][0], base["units"][0]) + 2)
                request = dict(version=1, scope="simulation", start=dict(
                    reports=state["sheets"], actors=state["actors"], seed=5, scoped=True))
                response = subprocess.run([str(self.exe)], input=json.dumps(request) + "\n",
                                          text=True, encoding="utf8", capture_output=True, check=True)
                rust_state = json.loads(response.stdout)["state"]
                self.assertEqual(rust_state["order"], state["order"])

    def test_hardy_applies_natural_healing_rate_mod(self):
        for book_slug in ("black-crusade-core-rulebook", "dark-heresy-core-rulebook",
                          "deathwatch-core-rulebook", "only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(book=book_slug):
                sel = f"hobgoblin+tr-hardy-from-{book_slug}-wh40krp-talent"
                state, _ = fight.build([sel], ["hobgoblin"], 0)
                mods = state["units"][0]["mods"]
                self.assertTrue(any(m["stat"] == "natural_healing_rate" and m["value"] == 2 for m in mods))


if __name__ == "__main__":
    unittest.main()
