"""d100 tests: the test and power_roll effects on the reference turn and the kernel turn.

``{"op": "test", "target": "self"|"other", "stat": k, ...}`` is a WFRP 2e /
40K Roleplay percentile test against the tester's own characteristic
(abilities.D100_TEST): d100 equal to or under the characteristic plus its
modifiers succeeds, with Degrees of Success counted the Dark Heresy way
("tens") or the Only War way ("plus_one"); a failed test is re-rolled once by
a talent or a Fate point; an opposed test compares both parties' Degrees.
``{"op": "power_roll", ...}`` is the Dark Heresy Power Roll with Overbleed
(abilities.POWER_ROLL). No d20 is rolled and no d20 skill read.

Every scene is stepped with ``roster.step`` and replayed on the kernel turn
with the reference's dice retained: logs and states must be identical.
"""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters"),
                str(ROOT)]
import abilities as a, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SLOW = {"op": "mod", "target": "other", "stat": "accuracy", "value": -2, "until": "encounter",
        "group": "d100.slow"}
HASTE = {"op": "mod", "stat": "accuracy", "value": 1, "until": "encounter", "group": "d100.fail"}
PLAN = {"main": "T", "swift": "pass"}
CASTER = dict(ws=40, bs=35, s=30, t=35, ag=40, int=30, per=30, wp=45, fel=30)
SUBJECT = dict(ws=35, bs=30, s=40, t=40, ag=30, int=20, per=25, wp=30, fel=20)


def test(**extra):
    return {**dict(op="test", target="other", stat="t", kind="stun", fail=[copy.deepcopy(SLOW)]), **extra}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def scene(effect, seed=0, caster=None, subject=None, mods=(), fate=None):
    """Rilvyr uses the rule "T" on Arik; both cards carry characteristics."""
    sheets = pit.prepare("measured", "default")
    state = r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)
    state["order"] = [1, 0]
    state["sheets"][1]["rules"]["T"] = {"time": "main", "effects": [copy.deepcopy(effect)]}
    state["sheets"][1]["card"]["policy"].append("T")
    state["sheets"][1]["card"]["characteristics"] = dict(caster or CASTER)
    state["sheets"][0]["card"]["characteristics"] = dict(subject or SUBJECT)
    if fate is not None:
        state["sheets"][0]["card"]["fate"] = fate
    for k, m in mods:
        state["units"][k]["mods"].append(dict(m))
    state["units"][0]["native"].update(hp=999, ac=1, defense_value=0)
    return state


def scripted_dice(state, faces, sides=100):
    queue = list(faces)
    plain = a.Turn.die

    def die(self, n):
        if queue and n == sides:
            x = queue.pop(0)
            self.dice.append([n, x])
            return x
        return plain(self, n)

    with mock.patch.object(a.Turn, "die", die):
        _, log = r.step(copy.deepcopy(state), PLAN)
    assert not queue, "scripted dice left over"
    return log["dice"]


def tests_of(log):
    return [e for e in log["events"] if "test" in e or "power_roll" in e]


def mod(stat, value, group=None):
    return dict(stat=stat, value=value, group=group or stat, until="encounter", expiry=1)


class Validation(unittest.TestCase):
    def test_shapes(self):
        a.validate_effect(test(), {})
        a.validate_effect(test(modifier=-20, dos="plus_one",
                               fail_degrees=[{"min": 2, "effects": [copy.deepcopy(SLOW)]}]), {})
        a.validate_effect(dict(op="test", stat="wp", kind="focus_power", effects=[copy.deepcopy(SLOW)],
                               opposed={"stat": "wp"}), {})
        a.validate_effect(dict(op="power_roll", dice="2d10", bonus=4, threshold=9, step=5,
                               effects=[copy.deepcopy(SLOW)],
                               degrees=[{"min": 1, "effects": [copy.deepcopy(HASTE)]}]), {})
        for stat in ("test.fear", "test.ws", "test.all", "test_reroll.pinning", "test_pass.fear",
                     "fate", "insanity", "corruption", "char.per"):
            a.validate_effect(dict(op="mod", stat=stat, value=1, until="encounter"), {})
        bad = [test(stat="str"), test(kind="ws"), test(kind="all"), test(kind="Fear"),
               test(dos="dh"), test(modifier="10"), test(fail_on=1), test(save="will", dc=10),
               dict(op="test", target="other", stat="t"),
               test(degrees=[{"min": -1, "effects": [SLOW]}]),
               test(degrees=[{"min": 2, "effects": [SLOW]}, {"min": 1, "effects": [SLOW]}]),
               dict(test(), opposed={"stat": "wp"}),
               dict(op="power_roll", dice="2d10+1", threshold=9, effects=[SLOW]),
               dict(op="power_roll", dice="2d10", threshold=9, degrees=[{"min": 1, "effects": [SLOW]}]),
               dict(op="power_roll", target="other", dice="2d10", threshold=9, effects=[SLOW])]
        for effect in bad:
            with self.subTest(effect=effect), self.assertRaises((ValueError, KeyError)):
                a.validate_effect(effect, {})

    def test_degrees(self):
        self.assertEqual(a.degrees_of("tens", 45, 23), (True, 2))
        self.assertEqual(a.degrees_of("tens", 45, 45), (True, 0))
        self.assertEqual(a.degrees_of("tens", 45, 46), (False, 0))
        self.assertEqual(a.degrees_of("plus_one", 45, 45), (True, 1))
        self.assertEqual(a.degrees_of("plus_one", 45, 23), (True, 3))
        self.assertEqual(a.degrees_of("plus_one", 45, 66), (False, 3))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class D100Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same(self, state, dice):
        taped = dict(copy.deepcopy(state), tape=[list(d) for d in dice], cursor=0)
        python, log = r.step(copy.deepcopy(taped), PLAN)
        with bridge.native(self.exe, "replay"):
            native, other = bridge.turn(copy.deepcopy(taped), PLAN)
        self.assertEqual(dumps(log), dumps(other))
        self.assertEqual(dumps(python), dumps(native))
        return log, python

    def run_scene(self, effect, faces, sides=100, **kw):
        state = scene(effect, **kw)
        log, after = self.same(state, scripted_dice(state, faces, sides))
        groups = {m["group"] for u in after["units"] for m in u["mods"]}
        return tests_of(log), groups, after

    def test_failure_applies_fail_effects(self):
        (e,), groups, _ = self.run_scene(test(modifier=-10), [55])
        self.assertEqual((e["target_number"], e["roll"], e["result"], e["degrees"]), (30, 55, "failure", 2))
        self.assertIn("d100.slow", groups)
        (e,), groups, _ = self.run_scene(test(modifier=-10), [30])
        self.assertEqual((e["result"], e["degrees"]), ("success", 0))
        self.assertNotIn("d100.slow", groups)

    def test_modifiers_and_tiers(self):
        effect = test(fail_degrees=[{"min": 2, "effects": [dict(SLOW, group="d100.deep")]}])
        mods = [(0, mod("test.stun", 10)), (0, mod("test.all", -5)), (0, mod("char.t", 5))]
        (e,), groups, _ = self.run_scene(effect, [72], mods=mods)
        self.assertEqual((e["characteristic"], e["target_number"], e["degrees"]), (45, 50, 2))
        self.assertTrue({"d100.slow", "d100.deep"} <= groups)
        (e,), groups, _ = self.run_scene(effect, [55], mods=mods)
        self.assertEqual(e["degrees"], 0)
        self.assertNotIn("d100.deep", groups)

    def test_plus_one_style(self):
        effect = test(dos="plus_one", fail_degrees=[{"min": 2, "effects": [dict(SLOW, group="d100.deep")]}])
        (e,), groups, _ = self.run_scene(effect, [55])
        self.assertEqual(e["degrees"], 2)
        self.assertIn("d100.deep", groups)

    def test_rerolls(self):
        (e,), groups, after = self.run_scene(test(), [90, 12], fate=1)
        self.assertEqual((e["first_roll"], e["reroll"], e["roll"], e["result"]), (90, "fate", 12, "success"))
        self.assertEqual(after["units"][0]["fate_spent"], 1)
        (e,), _, after = self.run_scene(test(), [90, 12], fate=1, mods=[(0, mod("test_reroll.stun", 1))])
        self.assertEqual(e["reroll"], "talent")
        self.assertNotIn("fate_spent", after["units"][0])
        (e,), groups, _ = self.run_scene(test(), [], mods=[(0, mod("test_pass.stun", 1))])
        self.assertEqual(e["result"], "passed")
        self.assertNotIn("roll", e)

    def test_opposed(self):
        effect = dict(op="test", stat="wp", kind="focus_power", effects=[copy.deepcopy(SLOW)],
                      opposed={"stat": "wp"}, target="self")
        # Caster WP 45 rolls 20 (2 DoS); Arik WP 30 rolls 10 (2 DoS): tie on
        # Degrees, the caster's higher bonus (4 against 3) wins.
        (e,), groups, _ = self.run_scene(effect, [20, 10])
        self.assertEqual((e["degrees"], e["opposed_degrees"], e["winner"]), (2, 2, 1))
        self.assertIn("d100.slow", groups)
        (e,), groups, _ = self.run_scene(effect, [40, 5])
        self.assertEqual(e["winner"], 0)
        self.assertNotIn("d100.slow", groups)
        (e,), groups, _ = self.run_scene(effect, [90, 95])
        self.assertIsNone(e["winner"])

    def test_fail_on(self):
        # Target 140, but a roll of 91-00 always fails (Deathwatch Focus Power).
        (e,), groups, _ = self.run_scene(test(modifier=100, fail_on=91), [93])
        self.assertEqual((e["target_number"], e["result"], e["degrees"]), (140, "failure", 0))
        self.assertIn("d100.slow", groups)

    def test_power_roll_overbleed(self):
        effect = dict(op="power_roll", dice="2d10", bonus=4, threshold=9, step=5, effects=[copy.deepcopy(SLOW)],
                      degrees=[{"min": 1, "effects": [copy.deepcopy(HASTE)]},
                               {"min": 2, "effects": [dict(HASTE, group="d100.more")]}])
        (e,), groups, _ = self.run_scene(effect, [10, 6], sides=10)
        self.assertEqual((e["total"], e["overbleed"], e["result"]), (20, 2, "manifested"))
        self.assertIn("d100.more", groups)
        self.assertNotIn("d100.fail", groups)
        (e,), groups, _ = self.run_scene(effect, [2, 1], sides=10)
        self.assertEqual(e["result"], "failed")
        self.assertNotIn("d100.slow", groups)

    def test_missing_characteristic_refused_alike(self):
        state = dict(scene(test()), tape=[], cursor=0)
        del state["sheets"][0]["card"]["characteristics"]
        with bridge.native(self.exe):
            with self.assertRaises(ValueError) as python:
                r.step(copy.deepcopy(state), PLAN)
            with self.assertRaises(ValueError) as native:
                bridge.turn(copy.deepcopy(state), PLAN)
        self.assertEqual(str(python.exception), str(native.exception))

    def test_kernel_refuses_bad_shapes(self):
        for effect in (test(stat="str"), test(kind="ws"), dict(test(), opposed={"stat": "wp"}),
                       test(degrees=[{"min": -1, "effects": [SLOW]}]), test(dos="dh")):
            with self.subTest(effect=effect):
                state = dict(scene(effect), tape=[], cursor=0)
                with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(state, PLAN)
                self.assertEqual(str(caught.exception), "test record on T")

    def test_random_tests_match(self):
        seen = set()
        effects = [test(modifier=m, dos=d, fail_degrees=[{"min": 1, "effects": [dict(SLOW, group="d100.deep")]}])
                   for m in (-20, 0, 20) for d in ("tens", "plus_one")]
        for n, effect in enumerate(effects):
            for seed in range(6):
                with self.subTest(n=n, seed=seed):
                    state = scene(effect, seed=seed, fate=seed % 2)
                    _, log = r.step(copy.deepcopy(state), PLAN)
                    log, _ = self.same(state, log["dice"])
                    seen.update(e["result"] for e in tests_of(log))
        self.assertEqual(seen, {"success", "failure"})


if __name__ == "__main__":
    unittest.main()
