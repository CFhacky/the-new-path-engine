"""Verify Strong Minded, Sound Constitution, Iron Jaw, Iron Discipline, and Into the Jaws of Hell."""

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

FIVE_BOOKS = (
    "Black Crusade Core Rulebook",
    "Dark Heresy Core Rulebook",
    "Deathwatch Core Rulebook",
    "Only War Core Rulebook",
    "Rogue Trader Core Rulebook",
)

FIVE_SLUGS = (
    "black-crusade-core-rulebook",
    "dark-heresy-core-rulebook",
    "deathwatch-core-rulebook",
    "only-war-core-rulebook",
    "rogue-trader-core-rulebook",
)


class FortitudeResolveReceipts(unittest.TestCase):
    def test_all_twenty_five_receipts_validate_and_match_export(self):
        names = (
            "Strong Minded",
            "Sound Constitution",
            "Iron Jaw",
            "Iron Discipline",
            "Into the Jaws of Hell",
        )
        for name in names:
            for book in FIVE_BOOKS:
                with self.subTest(book=book, name=name):
                    key = translated.row_key("wh40krp_talent", book, name)
                    self.assertTrue(translated.valid(key))
                    self.assertTrue(translated.source_matches(key))

    def test_noncombat_fortitude_and_command_talents_attach_to_cards(self):
        sc, _ = fight.sheet("hobgoblin+tr-sound-constitution-from-only-war-core-rulebook-wh40krp-talent", {})
        self.assertEqual(sc["card"]["noncombat"]["Sound Constitution"]["fields"]["hp_bonus_per_rank"], 5)
        self.assertEqual(sc["card"]["noncombat"]["Sound Constitution"]["fields"]["stack_cap"], "twice_toughness_bonus")

        ij, _ = fight.sheet("hobgoblin+tr-iron-jaw-from-black-crusade-core-rulebook-wh40krp-talent", {})
        self.assertEqual(ij["card"]["noncombat"]["Iron Jaw"]["fields"]["negates"], "stunned")

        id_ow, _ = fight.sheet("hobgoblin+tr-iron-discipline-from-only-war-core-rulebook-wh40krp-talent", {})
        self.assertEqual(id_ow["card"]["noncombat"]["Iron Discipline"]["fields"]["mechanic"], "fail_only_on_double")

        id_rt, _ = fight.sheet("hobgoblin+tr-iron-discipline-from-rogue-trader-core-rulebook-wh40krp-talent", {})
        self.assertEqual(id_rt["card"]["noncombat"]["Iron Discipline"]["fields"]["boarding_command_bonus_pct"], 10)

        ijh_ow, _ = fight.sheet("hobgoblin+tr-into-the-jaws-of-hell-from-only-war-core-rulebook-wh40krp-talent", {})
        self.assertEqual(ijh_ow["card"]["noncombat"]["Into the Jaws of Hell"]["fields"]["radius_feet"], 35)

        ijh_rt, _ = fight.sheet("hobgoblin+tr-into-the-jaws-of-hell-from-rogue-trader-core-rulebook-wh40krp-talent", {})
        self.assertEqual(ijh_rt["card"]["noncombat"]["Into the Jaws of Hell"]["fields"]["ship_morale_bonus"], 5)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class FortitudeResolveRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(cls.exe))

    def test_strong_minded_applies_psychic_mind_reroll_in_python_and_rust(self):
        for book_slug in FIVE_SLUGS:
            with self.subTest(book=book_slug):
                sel = f"hobgoblin+tr-strong-minded-from-{book_slug}-wh40krp-talent"
                state, _ = fight.build([sel], ["hobgoblin"], 3)
                mods = state["units"][0]["mods"]
                self.assertTrue(
                    any(m["stat"] == "test_reroll.psychic_mind" and m["value"] == 1 for m in mods)
                )
                request = dict(
                    version=1,
                    scope="simulation",
                    start=dict(reports=state["sheets"], actors=state["actors"], seed=3, scoped=True),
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
                self.assertTrue(
                    any(m["stat"] == "test_reroll.psychic_mind" and m["value"] == 1 for m in rust_mods)
                )
                self.assertEqual(rust_state["order"], state["order"])


if __name__ == "__main__":
    unittest.main()
