"""Energy resistance modifiers (abilities ENERGY_RESIST_MOD), on both engines.

An ``{op: "mod", stat: "resist.<energy>", value: N}`` effect gives its holder
energy resistance N against one of the five SRD energy types for its
duration. Energy resistance does not stack: the holder's resistance is the
highest of its card's entry and its live modifiers (SRD Resist Energy and
Protection from Energy overlap; Energy Adaptation "does not stack with other
forms of energy resistance"). It reduces an ``energy`` effect of that type, a
weapon's energy riders and a typed base packet alike.

Each scene plays two D35E bestiary Owlbears through ``roster.step`` and the
kernel turn on one retained tape and compares logs and states.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, kernel_bridge as bridge, roster as r  # noqa: E402
from test_ability_scores import owlbear, rename, scene, taped  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps  # noqa: E402

SEEDS = range(8)
WARD = {"time": "initial", "effects": [
    {"op": "mod", "stat": "resist.fire", "value": 10, "group": "ward", "until": "encounter"}]}
RING = {"time": "initial", "effects": [
    {"op": "mod", "stat": "resist.fire", "value": 5, "group": "ring", "until": "encounter"}]}
BOLT = {"time": "main", "effects": [
    {"op": "energy", "kind": "fire", "value": "3d6", "target": "other"}]}


def flaming(card):
    rename(card)
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            if e.get("op") == "profile":
                e["riders"] = [dict(kind="fire", value="1d6")]


class Shape(unittest.TestCase):
    def test_validation(self):
        for kind in a.RESIST_ENERGIES:
            a.validate_effect({"op": "mod", "stat": "resist." + kind, "value": 10,
                               "until": "encounter"}, {})
        with self.assertRaisesRegex(ValueError, "unknown modifier"):
            a.validate_effect({"op": "mod", "stat": "resist.physical", "value": 5}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "resist.fire", "value": -5}, {})

    def test_highest_applies(self):
        state = scene(0, owlbear({"Ward": WARD, "Ring": RING}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        self.assertEqual(turn.resistance(0, "fire"), 10)
        self.assertEqual(turn.resistance(0, "cold"), 0)
        self.assertEqual(turn.resistance(1, "fire"), 0)
        turn.c[0]["resistance"] = {"fire": 20}
        self.assertEqual(turn.resistance(0, "fire"), 20)
        turn.c[0]["resistance"] = {"fire": "immune"}
        self.assertEqual(turn.resistance(0, "fire"), "immune")


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelResist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        a_, b, out = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a_["winner"] is not None:
                    break
                a_, la = r.step(a_, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b))
                out.append((a_, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return out

    def test_energy_effect_reduced(self):
        warded, open_ = [], []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Bolt"}] * 8 + [{}] * 10
                first = owlbear({"Ward": WARD, "Ring": RING, "Bolt": BOLT})
                second = owlbear({"Bolt": BOLT}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    for e in log["events"]:
                        if e.get("effect") == "energy":
                            (warded if e["target"] == 0 else open_).append(e["value"])
        # 3d6 fire less resistance 10 (the higher of 10 and 5) is at most 8.
        self.assertTrue(warded and open_)
        self.assertLessEqual(max(warded), 8)
        self.assertGreater(max(open_), 8)

    def test_riders_reduced(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{}] * 30
                state = taped(scene(seed, owlbear({"Ward": WARD, "Ring": RING}), owlbear(change=flaming)), plans)
                for _, log in self.parity(state, plans):
                    for e in log["events"]:
                        if e.get("target") == "Owlbear":
                            seen += e.get("riders", [])
        fire = [x for x in seen if x["kind"] == "fire"]
        self.assertTrue(fire)
        self.assertTrue(all(x["applied"] == max(0, x["raw"] - 10) for x in fire), fire)


if __name__ == "__main__":
    unittest.main()
