"""Concealment and miss chance from areas and effects, on the reference turn
and the kernel turn.

A cloud is an ``area`` with no effects (abilities.validate_area): a zone of
its tags only. An "obscuring" zone (Fog Cloud, Obscuring Mist, Solid Fog)
blocks sight through it beyond 5 feet, so a creature there has total
concealment and cannot be targeted by sight; within 5 feet it is seen with
concealment, a 20% miss chance rolled per strike (OpenTemple
SpellEffectCallbacks2.cs:707-722 and 1534-1549). A "solid_fog" zone holds a
creature moving from inside it to 5 feet of speed (OpenTemple
SpellEffectCallbacks.cs:4293-4301). A "concealment" modifier is a miss chance
on its holder (Blur 20, Displacement 50: SpellEffects.cs:362 and 1607 with
SpellEffectCallbacks2.cs:3776-3783); the highest concealment applies
(TemplePlus to_hit_processing.py:120-123), and true sight in range or
blindsight ignores fog and modifiers (D20CombatSystem.cs:1107-1110).

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical, key order
included.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, kernel_bridge as bridge, roster as r, terrain  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal, turns, with_tape  # noqa: E402
from test_persistent_area import events, scene  # noqa: E402

SEEDS = range(10)


def cloud(tags=("obscuring",), radius=20, rounds=3, center="self"):
    return dict(op="area", target="other", radius=radius, rounds=rounds, center=center, effects=[],
                tags=list(tags))


def veil(value, group):
    return dict(op="mod", target="self", stat="concealment", value=value, group=group,
                until="start", turns=3)


def chances(logs, actor=None):
    return [e["concealment"] for e in events(logs) if "concealment" in e
            and (actor is None or e["actor"] == actor)]


def strikes(logs, attacker="Hobgoblin Warrior"):
    return [e for e in events(logs) if e.get("attacker") == attacker]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Concealment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = with_tape(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a_, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a_), dumps(b))
            self.assertEqual(json.dumps(a_), json.dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def refused(self, state, prefix, plan):
        """The refusal of ``plan`` after the reference ran ``prefix``, on both engines."""
        state = with_tape(state, prefix)
        for p in prefix:
            state, _ = r.step(state, p)
        expected = refusal(r.step, copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, copy.deepcopy(state), plan)
        self.assertEqual(actual, expected)
        return expected

    def test_fog_cloud(self):
        """Fog on the evoker: the adjacent hobgoblin strikes at a 20% miss
        chance; the one 15 feet away never perceives the evoker."""
        seen = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, cloud()), [{"main": "Fog"}, {}, {}] * 3)
                created = [e["created"] for e in events(logs) if "created" in e][0]
                self.assertEqual(created, dict(min=[-20, -20, -20], max=[20, 20, 20], tags=["obscuring"],
                                               start=1, end=3, radius=20))
                self.assertTrue(set(chances(logs)) <= {20})
                self.assertEqual(len(chances(logs)), sum(e["hit_chassis"] for e in strikes(logs)))
                self.assertFalse([e for _, log in logs if log["actor"] == 2 for e in log["events"]
                                  if "attacker" in e])
                seen += len(chances(logs))
        self.assertGreater(seen, 0)

    def test_total_concealment_blocks_targeting(self):
        expected = self.refused(scene(1, cloud()), [{"main": "Fog"}, {}], {"main": "Longsword"})
        self.assertEqual(expected[1], True)
        self.assertEqual(expected[0], "illegal main action Longsword (requires opponent)")

    def test_blur_and_displacement(self):
        """Blur and Displacement on the evoker: the highest, 50%, applies."""
        rule = veil(20, "blur")
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                state = scene(seed, rule, hobs=([5, 0, 0],))
                state["sheets"][0]["rules"]["Fog"]["effects"].append(veil(50, "displacement"))
                logs = self.parity(state, [{"main": "Fog"}, {}] * 3)
                self.assertTrue(set(chances(logs)) <= {50})
                seen += chances(logs)
                rolled = [e for e in events(logs) if "concealment" in e]
                misses = [e for e in strikes(logs) if e.get("result") == "phase"]
                self.assertEqual(len(misses), sum(e["rolls"][-1] <= 50 for e in rolled))
        self.assertTrue(seen)

    def test_blur_alone(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, veil(20, "blur"), hobs=([5, 0, 0],)), [{"main": "Fog"}, {}] * 3)
                self.assertTrue(set(chances(logs)) <= {20})
                seen += chances(logs)
        self.assertTrue(seen)

    def test_true_sight_ignores_fog_and_displacement(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                state = scene(seed, cloud(), hobs=([5, 0, 0], [15, 0, 0]))
                state["sheets"][0]["rules"]["Fog"]["effects"].append(veil(50, "displacement"))
                for x in state["actors"][1:]:
                    x["true_sight"] = 60
                logs = self.parity(state, [{"main": "Fog"}, {}, {}] * 2)
                self.assertEqual(chances(logs), [])

    def test_solid_fog_speed(self):
        """Solid fog: 5 feet of movement from inside it, refused beyond; a
        hobgoblin outside moves at full speed."""
        rule = cloud(tags=("obscuring", "solid_fog"), radius=10)
        state = scene(1, rule, hobs=([5, 0, 0], [30, 0, 0]))
        expected = self.refused(state, [{"main": "Fog"}], {"main": "pass", "move": [20, 0, 0]})
        self.assertEqual(expected, ("movement exceeds speed", True))
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([5, 0, 0], [30, 0, 0])),
                                   [{"main": "Fog"}, {"main": "pass", "move": [10, 0, 0]},
                                    {"main": "pass", "move": [60, 0, 0]}])
                self.assertEqual(logs[-1][0]["actors"][1]["position"], [10, 0, 0])
                self.assertEqual(logs[-1][0]["actors"][2]["position"], [60, 0, 0])


class Validation(unittest.TestCase):
    def test_shapes(self):
        pools = {}
        a.validate_effect(cloud(), pools)
        a.validate_effect(veil(50, "displacement"), pools)
        bad = [
            dict(cloud(), tags=[]),
            dict(cloud(), pulse="occupant"),
            veil(0, "x"),
            veil(101, "x"),
            veil("1d4", "x"),
        ]
        for e in bad:
            with self.subTest(e=e), self.assertRaises(ValueError):
                a.validate_effect(e, pools)

    def test_sight_through_obscuring(self):
        zone = dict(min=[-20, -20, -20], max=[20, 20, 20], tags=["obscuring"], radius=20)
        terrain.validate([zone])
        x = dict(position=[0, 0, 0])
        self.assertTrue(terrain.visible([zone], x, dict(position=[5, 0, 0])))
        self.assertFalse(terrain.visible([zone], x, dict(position=[10, 0, 0])))
        self.assertTrue(terrain.visible([zone], dict(x, true_sight=30), dict(position=[10, 0, 0])))


if __name__ == "__main__":
    unittest.main()
