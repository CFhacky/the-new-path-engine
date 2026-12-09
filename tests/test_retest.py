"""RETEST: a failed d100 test whose penalty holds until the tester passes
it again, rolled at the start of each of its own turns (abilities RETEST;
WFRP 2e Unsettling, "They may test to overcome the effects this talent each
round until they either make it or are out of sight of you").

The penalty is plain grouped encounter modifiers on the tester; the tester
carries a "retests" record; a pass removes the groups. Each scene is stepped
with ``roster.step`` and replayed on the kernel turn with the reference's
dice retained: logs and states must be identical. The WFRP converter's
Fear points (Tome of Corruption p.26) grant Menacing at 1 and Unsettling at
2, whose test is a retest.
"""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters"),
                str(ROOT)]
import abilities as a, combat_log, kernel_bridge as bridge, roster as r  # noqa: E402
from importers import codex_recovered_warhammer as wfrp  # noqa: E402
from test_d100_test import PLAN, SLOW, scene  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

PASS = {"main": "pass", "swift": "pass"}
PENALTY = [dict(SLOW, group="r.acc"), dict(SLOW, stat="char.ws", value=-10, group="r.ws")]


def retest(**extra):
    return {**dict(op="test", target="other", stat="wp", kind="unsettling", retest=True,
                   fail=copy.deepcopy(PENALTY)), **extra}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def scripted(faces):
    queue = list(faces)
    plain = a.Turn.die

    def die(self, n):
        if queue and n == 100:
            x = queue.pop(0)
            self.dice.append([n, x])
            return x
        return plain(self, n)
    return queue, mock.patch.object(a.Turn, "die", die)


class Validation(unittest.TestCase):
    def test_shapes(self):
        a.validate_effect(retest(), {})
        a.validate_effect(retest(target="self", fail=[dict(m, target="self") for m in PENALTY]), {})
        bad = [retest(retest=1), retest(fail=[]), retest(fail=[dict(SLOW, until="end", group="x")]),
               retest(fail=[{k: v for k, v in SLOW.items() if k != "group"}]),
               retest(fail=[dict(SLOW, group="x"), dict(SLOW, group="x")]),
               retest(fail=[dict(SLOW, group="x", target="self")]),
               retest(fail=[dict(op="energy", target="other", kind="fire", value=1)]),
               retest(fail_degrees=[{"min": 1, "effects": [SLOW]}]), retest(fail_on=90),
               dict(retest(target="self", fail=[dict(m, target="self") for m in PENALTY]),
                    opposed={"stat": "wp"})]
        for effect in bad:
            with self.subTest(effect=effect), self.assertRaises((ValueError, KeyError)):
                a.validate_effect(effect, {})

    def test_log_lines(self):
        e = dict(actor=0, tester=1, test="wp", kind="unsettling", roll=42, target_number=46,
                 result="success", retest="r.acc", characteristic=46, degrees=0)
        trace = {"ids": ["A", "B"]}
        self.assertEqual(combat_log.line(trace, {"event": e}), "B retests WP (unsettling) 42 vs 46: succeeds")
        e = dict(e, result="failure", first_roll=99, reroll="fate", roll=80)
        del e["retest"]
        self.assertEqual(combat_log.line(trace, {"event": e}),
                         "B tests WP (unsettling) 80 vs 46 (re-rolled 99, fate): fails")


class FearPoints(unittest.TestCase):
    def test_talent_by_total(self):
        label, rule = wfrp.fear_talent(1)
        self.assertEqual(label, "Fear points 1: Menacing")
        self.assertEqual({e["stat"] for e in rule["effects"]}, {"test.intimidate", "test.torture"})
        for total in (2, 3, 4):
            label, rule = wfrp.fear_talent(total)
            self.assertEqual(label, f"Fear points {total}: Unsettling")
            (test,) = rule["effects"]
            self.assertTrue(test["retest"])
            self.assertEqual({m["stat"]: m["value"] for m in test["fail"]},
                             {"char.ws": -10, "char.bs": -10, "accuracy": -2, "defense": -1})
        for total in (5, 10):
            with self.assertRaises(wfrp.Unsupported):
                wfrp.fear_talent(total)

    def test_points_add_and_the_talent_replaces(self):
        sheet = {"abilities": {"Bite": {}}, "policy": ["Bite"]}
        wfrp.apply_fragment(sheet, {"fear_points": 1})
        self.assertIn("Fear points 1: Menacing", sheet["abilities"])
        wfrp.apply_fragment(sheet, {"fear_points": 2})
        self.assertEqual(sorted(sheet["abilities"]), ["Bite", "Fear points 3: Unsettling"])
        with self.assertRaises(wfrp.Unsupported):
            wfrp.apply_fragment(sheet, {"fear_points": 2})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelRetest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same(self, state, plan, faces):
        queue, patch = scripted(faces)
        with patch:
            _, log = r.step(copy.deepcopy(state), plan)
        self.assertFalse(queue, "scripted dice left over")
        taped = dict(copy.deepcopy(state), tape=[list(d) for d in log["dice"]], cursor=0)
        python, log = r.step(copy.deepcopy(taped), plan)
        with bridge.native(self.exe, "replay"):
            native, other = bridge.turn(copy.deepcopy(taped), plan)
        self.assertEqual(dumps(log), dumps(other))
        self.assertEqual(dumps(python), dumps(native))
        python.pop("tape", None)
        python.pop("cursor", None)
        return log, python

    def groups(self, state):
        return {m["group"] for m in state["units"][0]["mods"]}

    def test_penalty_holds_until_a_pass(self):
        state = scene(retest())
        _, after = self.same(state, PLAN, [80])
        self.assertTrue({"r.acc", "r.ws"} <= self.groups(after))
        (record,) = after["units"][0]["retests"]
        self.assertEqual(record, {"dos": "tens", "groups": ["r.acc", "r.ws"], "kind": "unsettling",
                                  "modifier": 0, "source": 1, "stat": "wp"})
        # Arik's turn: the retest fails (WP 30), the penalty holds.
        log, held = self.same(after, PASS, [95])
        (e,) = [e for e in log["events"] if e.get("retest")]
        self.assertEqual((e["tester"], e["result"], e["retest"]), (0, "failure", "r.acc"))
        self.assertTrue({"r.acc", "r.ws"} <= self.groups(held))
        self.assertIn("retests", held["units"][0])
        # Rilvyr passes its turn; on Arik's next turn the retest passes and
        # the penalty ends.
        _, held = self.same(held, PASS, [])
        log, clear = self.same(held, PASS, [12])
        (e,) = [e for e in log["events"] if e.get("retest")]
        self.assertEqual(e["result"], "success")
        self.assertFalse({"r.acc", "r.ws"} & self.groups(clear))
        self.assertNotIn("retests", clear["units"][0])

    def test_pass_first_time_leaves_no_record(self):
        _, after = self.same(scene(retest()), PLAN, [10])
        self.assertNotIn("retests", after["units"][0])
        self.assertFalse({"r.acc", "r.ws"} & self.groups(after))

    def test_kernel_refuses_bad_shape(self):
        state = dict(scene(retest(fail=[dict(SLOW, group="x", until="end")])), tape=[], cursor=0)
        with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, PLAN)
        self.assertEqual(str(caught.exception), "test record on T")


@unittest.skipUnless(wfrp.available(), "needs the private Codex export")
class FightCommand(unittest.TestCase):
    def test_mutant_unsettles_its_opponent(self):
        out = subprocess.run([sys.executable, str(ROOT / "fight.py"), "bandit-wfrp+mutation-metallic-skin",
                              "bandit-wfrp", "--seed", "7"], capture_output=True, text=True,
                             encoding="utf8", cwd=ROOT, check=True).stdout
        self.assertIn("uses Fear points 2: Unsettling (start)", out)
        self.assertIn("Bandit tests WP (unsettling) 97 vs 46: fails", out)
        self.assertIn("Bandit retests WP (unsettling) 42 vs 46: succeeds", out)


if __name__ == "__main__":
    unittest.main()
