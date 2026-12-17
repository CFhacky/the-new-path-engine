"""Spell resistance modifiers, SR on melee touch spells and temporary hit
points (abilities SR_MOD and TEMP_HP), on both engines.

An ``{op: "mod", stat: "sr", value: N}`` effect gives its holder spell
resistance N; SR does not stack, so the holder's SR is the highest of its
card's and its live modifiers'. Every caster level check reads it: an
effect's ``sr``, a ray's and a melee touch spell's ``ray_cl``.

An ``{op: "mod", stat: "temp_hp", value: N}`` effect gives its holder a pool
of temporary hit points that takes lethal damage before its hit points
(OpenTemple Temporary_Hit_Points); pools do not stack (the highest
holds), and a spent pool is removed.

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
MANTLE = {"time": "initial", "effects": [
    {"op": "mod", "stat": "sr", "value": 25, "group": "mantle", "until": "encounter"}]}
SALVE = {"time": "initial", "effects": [
    {"op": "mod", "stat": "sr", "value": 13, "group": "salve", "until": "encounter"}]}
BOLT = {"time": "main", "effects": [
    {"op": "energy", "kind": "fire", "value": "3d6", "target": "other", "sr": True, "cl": 5}]}
GRASP = {"time": "main", "effects": [
    {"op": "profile", "dice": "5d6", "accuracy": 6, "touch": True, "damage_kind": "electricity",
     "ray_cl": 5}]}
VIGOR = {"time": "initial", "effects": [
    {"op": "mod", "stat": "temp_hp", "value": 20, "group": "vigor", "until": "encounter"}]}
AID = {"time": "main", "effects": [
    {"op": "mod", "stat": "temp_hp", "value": "1d8+5", "group": "aid", "until": "encounter"}]}


class Shape(unittest.TestCase):
    def test_validation(self):
        a.validate_effect({"op": "mod", "stat": "sr", "value": 20, "until": "encounter"}, {})
        a.validate_effect({"op": "mod", "stat": "temp_hp", "value": "1d10+5", "until": "encounter"}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "sr", "value": -5}, {})
        for bad in (0, -3, "-1d4"):
            with self.assertRaises(ValueError):
                a.validate_effect({"op": "mod", "stat": "temp_hp", "value": bad}, {})
        a.validate_effect(GRASP["effects"][0], {})
        with self.assertRaises(ValueError):
            a.validate_effect(dict(GRASP["effects"][0], touch=False), {})

    def test_highest_sr_applies(self):
        state = scene(0, owlbear({"Mantle": MANTLE, "Salve": SALVE}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        self.assertEqual(turn.sr(0), 25)
        self.assertEqual(turn.sr(1), 0)
        turn.c[0]["sr"] = 30
        self.assertEqual(turn.sr(0), 30)

    def test_pools_do_not_stack(self):
        state = scene(0, owlbear({"Vigor": VIGOR, "Aid": dict(AID, time="initial", effects=[
            dict(AID["effects"][0], value=6)])}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        # They do not stack: 20 and 6 hold 20, and each pool loses what is taken.
        self.assertEqual(turn.absorb(0, 15), 0)
        self.assertEqual([m["value"] for m in turn.u[0]["mods"] if m["stat"] == "temp_hp"], [5])
        self.assertEqual(turn.absorb(0, 14), 9)
        self.assertFalse([m for m in turn.u[0]["mods"] if m["stat"] == "temp_hp"])
        self.assertEqual(turn.absorb(0, 4), 4)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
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

    def test_sr_modifier_checked(self):
        checks = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Bolt"}, {"main": "Bolt"}] * 4 + [{}] * 6
                first = owlbear({"Mantle": MANTLE, "Salve": SALVE, "Bolt": BOLT})
                second = owlbear({"Bolt": BOLT}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    checks += [e for e in log["events"] if "sr" in e and "roll" in e]
        warded = [e["sr"] for e in checks]
        self.assertIn(25, warded)
        self.assertNotIn(13, warded)

    def test_melee_touch_spell_checks_sr(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Grasp"}, {}] * 6
                first = owlbear({"Grasp": GRASP})
                second = owlbear({"Mantle": MANTLE}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    seen += [e for e in log["events"] if e.get("ray") is False]
        self.assertTrue(seen)
        self.assertTrue(all(e["sr"] == 25 for e in seen))
        self.assertTrue(any(e["resisted"] for e in seen))

    def test_temporary_hit_points_absorb(self):
        absorbed = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Aid"}] + [{}] * 30
                first = owlbear({"Vigor": VIGOR, "Aid": AID})
                state = taped(scene(seed, first, owlbear(change=rename)), plans)
                for _, log in self.parity(state, plans):
                    absorbed += [e["temp_hp_absorbed"] for e in log["events"] if "temp_hp_absorbed" in e]
        self.assertTrue(absorbed)
        # The higher of 20 and 1d8+5 at most per packet.
        self.assertLessEqual(max(absorbed), 20)


if __name__ == "__main__":
    unittest.main()
