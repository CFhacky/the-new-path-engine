"""Verify Frenzon, Slaught, Stimm, Obscura, Spook, Jump Pack, Grav Chute, MIU, Cortex Implants, and Cybernetic Senses."""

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


EXPECTED = (
    ("Dark Heresy — Core Rulebook", "Frenzon"),
    ("Only War — Core Rulebook", "Frenzon"),
    ("Rogue Trader — Core Rulebook", "Frenzon"),
    ("Dark Heresy — Core Rulebook", "Slaught"),
    ("Only War — Core Rulebook", "Slaught"),
    ("Rogue Trader — Core Rulebook", "Slaught"),
    ("Dark Heresy — Core Rulebook", "Stimm"),
    ("Only War — Core Rulebook", "Stimm"),
    ("Rogue Trader — Core Rulebook", "Stimm"),
    ("Dark Heresy — Core Rulebook", "Obscura"),
    ("Only War — Core Rulebook", "Obscura"),
    ("Rogue Trader — Core Rulebook", "Obscura"),
    ("Dark Heresy — Core Rulebook", "Spook"),
    ("Only War — Core Rulebook", "Spook"),
    ("Black Crusade — Core Rulebook", "Jump Pack"),
    ("Dark Heresy — The Inquisitor's Handbook", "Jump Pack"),
    ("Black Crusade — Core Rulebook", "Grav Chute"),
    ("Only War — Core Rulebook", "Grav Chute"),
    ("Rogue Trader — Core Rulebook", "Grav Chute"),
    ("Dark Heresy — Core Rulebook", "Mind Impulse Unit"),
    ("Only War — Core Rulebook", "Mind Impulse Unit"),
    ("Rogue Trader — Core Rulebook", "Mind Impulse Unit"),
    ("Dark Heresy — Core Rulebook", "Cortex Implants"),
    ("Rogue Trader — Core Rulebook", "Cortex Implants"),
    ("Black Crusade — Core Rulebook", "Cybernetic Senses"),
    ("Dark Heresy — Core Rulebook", "Cybernetic Senses"),
    ("Deathwatch — Core Rulebook", "Cybernetic Senses"),
    ("Only War — Core Rulebook", "Cybernetic Senses"),
)


class DrugsAndCyberneticsReceipts(unittest.TestCase):
    def test_all_twenty_eight_receipts_validate_and_match_export(self):
        self.assertEqual(len(EXPECTED), 28)
        for book, name in EXPECTED:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_gear", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_gear_attaches_to_cards(self):
        jp, _ = fight.sheet("hobgoblin+tr-jump-pack-from-black-crusade-core-rulebook-wh40krp-gear", {})
        self.assertEqual(jp["card"]["noncombat"]["Jump Pack"]["fields"]["weight_kg"], 25)
        self.assertEqual(jp["card"]["noncombat"]["Jump Pack"]["fields"]["required_skill"], "Operate (Aeronautica)")

        gc_rt, _ = fight.sheet("hobgoblin+tr-grav-chute-from-rogue-trader-core-rulebook-wh40krp-gear", {})
        self.assertFalse(gc_rt["card"]["noncombat"]["Grav Chute"]["fields"]["requires_control_test"])

        miu_ow, _ = fight.sheet("hobgoblin+tr-mind-impulse-unit-from-only-war-core-rulebook-wh40krp-gear", {})
        self.assertEqual(miu_ow["card"]["noncombat"]["Mind Impulse Unit"]["fields"]["linked_skill_bonus_35e"], 2)

        st, _ = fight.sheet("hobgoblin+tr-stimm-from-dark-heresy-core-rulebook-wh40krp-gear", {})
        self.assertTrue(st["card"]["noncombat"]["Stimm"]["fields"]["immune_to_stunned"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class DrugsAndCyberneticsRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_frenzon_and_slaught_match_between_python_and_rust(self):
        for book_slug in ("dark-heresy-core-rulebook", "only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(drug="Frenzon", book=book_slug):
                sel = f"hobgoblin+tr-frenzon-from-{book_slug}-wh40krp-gear"
                state, _ = fight.build([sel], ["troll"], 1)
                state.update(order=[0, 1])
                plan = {"main": "Frenzon"}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
                self.assertTrue({("accuracy", 2), ("bonus", 2), ("fort", 2), ("will", 2), ("test_pass.fear", 1)} <= mods)
                self.assertEqual(ref[0]["units"][0]["left"]["frenzon_doses"], 0)

            with self.subTest(drug="Slaught", book=book_slug):
                sel = f"hobgoblin+tr-slaught-from-{book_slug}-wh40krp-gear"
                state, _ = fight.build([sel], ["troll"], 1)
                state.update(order=[0, 1])
                plan = {"main": "Slaught"}
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
                self.assertTrue({("ref", 3), ("skill.spot", 3), ("skill.listen", 3)} <= mods)
                self.assertEqual(ref[0]["units"][0]["left"]["slaught_doses"], 0)


if __name__ == "__main__":
    unittest.main()
