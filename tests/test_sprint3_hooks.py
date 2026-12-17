"""Verify Sprint 3 per-round hooks (Blademaster) and fear save reroll (Abyssal Bone Ring) in Python & Rust."""

import copy
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class Sprint3HookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_blademaster_rerolls_melee_miss_once_per_round_and_resets(self):
        sel = "hobgoblin+tr-blademaster-from-dark-heresy-core-rulebook-wh40krp-talent"
        state, _ = fight.build([sel], ["troll"], 1)
        self.assertTrue(any(m["stat"] == "reroll_miss_per_round" for m in state["units"][0]["mods"]))

        # Two melee swings in the same action (`offsets: [0, 0]`):
        # Swing 1: d20=2 misses -> rerolls d20=18 (hits), 3d6=[6,6,6], 1d8=5 -> 6 dmg.
        # Swing 2 (same turn/round): d20=2 misses -> NO reroll (already used this round).
        two_swings = {
            "time": "main",
            "effects": [
                {"op": "profile", "accuracy": 2, "dice": "1d8", "bonus": 1, "critical": 19, "offsets": [0, 0]}
            ],
        }
        s1 = copy.deepcopy(state)
        s1["sheets"][0]["card"]["abilities"]["Twin Swing"] = two_swings
        s1["sheets"][0]["rules"]["Twin Swing"] = two_swings
        s1["sheets"][0]["card"]["policy"].insert(0, "Twin Swing")
        s1.update(order=[0, 1], tape=[[20, 2], [20, 18], [6, 6], [6, 6], [6, 6], [8, 5], [20, 2]], cursor=0)
        ref1, log1 = fight.r.step(copy.deepcopy(s1), {"main": "Twin Swing"})
        nat1, nlog1 = fight.kernel_bridge.default_step(copy.deepcopy(s1), {"main": "Twin Swing"})
        self.assertEqual((nat1, nlog1), (ref1, log1))
        self.assertEqual(ref1["units"][1]["native"]["hp"], 57)
        self.assertTrue(ref1["units"][0].get("miss_reroll_used"))

        # Next own turn upkeep resets miss_reroll_used cleanly so reroll works again.
        s2 = copy.deepcopy(ref1)
        s2.update(index=0, order=[0, 1], tape=[[20, 3], [20, 18], [6, 6], [6, 6], [6, 6], [8, 4], [20, 2]], cursor=0)
        ref2, log2 = fight.r.step(copy.deepcopy(s2), {"main": "Twin Swing"})
        nat2, nlog2 = fight.kernel_bridge.default_step(copy.deepcopy(s2), {"main": "Twin Swing"})
        self.assertEqual((nat2, nlog2), (ref2, log2))
        self.assertEqual(ref2["units"][1]["native"]["hp"], 52)

    def test_abyssal_bone_ring_rolls_twice_against_fear_in_python_and_rust(self):
        # Frighten effect against caster's target with Abyssal Bone Ring (hobgoblin will +0 vs DC 15):
        # First d20=4 fails, second d20=17 succeeds!
        state, _ = fight.build(["hobgoblin+tr-abyssal-bone-ring"], ["hobgoblin"], 1)
        fear_rule = {
            "time": "main",
            "effects": [
                {"op": "energy", "target": "other", "kind": "negative", "value": "1d6", "save": "will", "dc": 15, "contexts": ["fear"]}
            ],
        }
        state["sheets"][1]["card"]["abilities"]["Fear Spell"] = fear_rule
        state["sheets"][1]["rules"]["Fear Spell"] = fear_rule
        state["sheets"][1]["card"]["policy"].insert(0, "Fear Spell")
        state.update(index=1, order=[0, 1], tape=[[20, 4], [20, 17], [6, 5]], cursor=0)
        ref, log = fight.r.step(copy.deepcopy(state), {"main": "Fear Spell"})
        nat, nlog = fight.kernel_bridge.default_step(copy.deepcopy(state), {"main": "Fear Spell"})
        self.assertEqual((nat, nlog), (ref, log))
        self.assertEqual(ref["units"][0]["native"]["hp"], 6)

    def test_blademaster_fight_cli(self):
        res = subprocess.run(
            [
                sys.executable,
                "fight.py",
                "hobgoblin+tr-blademaster-from-dark-heresy-core-rulebook-wh40krp-talent",
                "hobgoblin",
                "--seed",
                "0",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Blademaster", res.stdout)


if __name__ == "__main__":
    unittest.main()
