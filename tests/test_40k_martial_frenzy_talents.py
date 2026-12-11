"""Verify Ambidextrous, Frenzy, Battle Rage, Blademaster, Hatred, Rapid Reaction, Sprint, and True Grit."""

import copy
import os
from pathlib import Path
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


class MartialFrenzyReceipts(unittest.TestCase):
    def test_all_thirty_eight_receipts_validate_and_match_export(self):
        expected = [
            ("Black Crusade Core Rulebook", "Ambidextrous"),
            ("Only War Core Rulebook", "Ambidextrous"),
            ("Rogue Trader Core Rulebook", "Ambidextrous"),
            *[
                (book, name)
                for name in (
                    "Frenzy",
                    "Battle Rage",
                    "Blademaster",
                    "Hatred",
                    "Rapid Reaction",
                    "Sprint",
                    "True Grit",
                )
                for book in FIVE_BOOKS
            ],
        ]
        self.assertEqual(len(expected), 38)
        for book, name in expected:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_talent", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_edition_specific_noncombat_fields_attach_to_cards(self):
        amb, _ = fight.sheet("hobgoblin+tr-ambidextrous-from-black-crusade-core-rulebook-wh40krp-talent", {})
        self.assertEqual(amb["card"]["noncombat"]["Ambidextrous"]["fields"]["two_weapon_penalty_pct"], -10)

        br_ow, _ = fight.sheet("hobgoblin+tr-battle-rage-from-only-war-core-rulebook-wh40krp-talent", {})
        self.assertTrue(br_ow["card"]["noncombat"]["Battle Rage"]["fields"]["frenzy_control_reroll"])
        br_rt, _ = fight.sheet("hobgoblin+tr-battle-rage-from-rogue-trader-core-rulebook-wh40krp-talent", {})
        self.assertFalse(br_rt["card"]["noncombat"]["Battle Rage"]["fields"]["frenzy_control_reroll"])

        hat_bc, _ = fight.sheet("hobgoblin+tr-hatred-from-black-crusade-core-rulebook-wh40krp-talent", {})
        self.assertTrue(hat_bc["card"]["noncombat"]["Hatred"]["fields"]["requires_wp_to_retreat"])
        hat_rt, _ = fight.sheet("hobgoblin+tr-hatred-from-rogue-trader-core-rulebook-wh40krp-talent", {})
        self.assertFalse(hat_rt["card"]["noncombat"]["Hatred"]["fields"]["requires_wp_to_retreat"])

        tg_ow, _ = fight.sheet("hobgoblin+tr-true-grit-from-only-war-core-rulebook-wh40krp-talent", {})
        self.assertEqual(tg_ow["card"]["noncombat"]["True Grit"]["fields"]["critical_damage_reduction"], "subtract_tb_min_1")
        tg_rt, _ = fight.sheet("hobgoblin+tr-true-grit-from-rogue-trader-core-rulebook-wh40krp-talent", {})
        self.assertEqual(tg_rt["card"]["noncombat"]["True Grit"]["fields"]["critical_damage_reduction"], "halve_round_up")


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class MartialFrenzyRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(cls.exe))

    def test_frenzy_activation_matches_between_python_and_rust(self):
        for book_slug in FIVE_SLUGS:
            with self.subTest(book=book_slug):
                sel = f"hobgoblin+tr-frenzy-from-{book_slug}-wh40krp-talent"
                state, _ = fight.build([sel], ["troll"], 1)
                state.update(order=[0, 1])
                plan = {"main": "Frenzy"}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                py_mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
                self.assertTrue(
                    {
                        ("accuracy", 2),
                        ("bonus", 2),
                        ("fort", 2),
                        ("will", 2),
                        ("test_pass.fear", 1),
                    }
                    <= py_mods
                )


if __name__ == "__main__":
    unittest.main()
