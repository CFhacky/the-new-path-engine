"""Verify 12 40K psychic utility, divination, and telepathy powers (ranks 33-46)."""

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
    ("Rogue Trader — Core Rulebook (WH40K Roleplay)", "Astral Telepathy"),
    ("Deathwatch — Core Rulebook (WH40K Roleplay)", "Astrotelepathy"),
    ("Deathwatch — Core Rulebook (WH40K Roleplay)", "Augury"),
    ("Rogue Trader — Core Rulebook (WH40K Roleplay)", "Augury"),
    ("Rogue Trader — Into the Storm (WH40K Roleplay)", "Auto-séance"),
    ("Dark Heresy — Core Rulebook (WH40K Roleplay)", "Awareness"),
    ("Dark Heresy — Ascension (WH40K Roleplay)", "Banishment"),
    ("Rogue Trader — Into the Storm (WH40K Roleplay)", "Banishment"),
    ("Dark Heresy — Ascension (WH40K Roleplay)", "Barrier"),
    ("Rogue Trader — The Navis Primer (WH40K Roleplay)", "Bastion of the Imperium"),
    ("Dark Heresy — Core Rulebook (WH40K Roleplay)", "Beastmaster"),
    ("Rogue Trader — Core Rulebook (WH40K Roleplay)", "Beastmaster"),
)


class PsychicUtilityDivinationReceipts(unittest.TestCase):
    def test_all_twelve_receipts_validate_and_match_export(self):
        self.assertEqual(len(EXPECTED), 12)
        for book, name in EXPECTED:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_psychic", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_noncombat_psychic_powers_attach_to_cards(self):
        bar, _ = fight.sheet("hobgoblin+tr-barrier", {})
        self.assertTrue(bar["card"]["noncombat"]["Barrier"]["fields"]["immune_solid_projectiles"])
        self.assertEqual(bar["card"]["noncombat"]["Barrier"]["fields"]["threshold"], 22)

        ban, _ = fight.sheet("hobgoblin+tr-banishment-from-dark-heresy-ascension-wh40k-roleplay-wh40krp-psychic", {})
        self.assertEqual(ban["card"]["noncombat"]["Banishment"]["fields"]["banish_at_dos"], 5)


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class PsychicAwarenessRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_awareness_power_matches_between_python_and_rust(self):
        state, _ = fight.build(["hobgoblin+tr-awareness"], ["troll"], 1)
        state.update(order=[0, 1])
        plan = {"main": "Awareness"}
        ref = fight.r.step(copy.deepcopy(state), plan)
        nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(nat, ref)
        mods = {(m["stat"], m["value"]) for m in ref[0]["units"][0]["mods"]}
        self.assertTrue({("skill.spot", 4), ("skill.listen", 4)} <= mods)


if __name__ == "__main__":
    unittest.main()
