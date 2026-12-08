"""Kernel turns that used to differ from the reference without saying so.

Each case replays a Python sequence on the kernel turn with the reference's
dice retained, and the kernel must equal ``roster.step`` in state and log:

- a Ready that fires inside a turn whose swift Recover has locked the window;
- fractional positions, whose sums and parsed floats must match CPython's;
- a full-round main declared with ``stride``.
"""

import copy
import json
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402


def dumps(x):
    return json.dumps(x, sort_keys=True)


def current(s):
    return s["actors"][s["order"][s["index"] % len(s["order"])]]["id"]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParityFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.sheets = pit.prepare("measured", "default")

    def replay(self, start, plans):
        """Python steps ``plans`` from ``start``; the kernel replays them on its dice."""
        python, logs, dice = copy.deepcopy(start), [], []
        for plan in plans:
            python, log = r.step(python, plan)
            logs.append(log)
            dice += log["dice"]
        taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
        native, kernel_logs = copy.deepcopy(taped), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                native, log = bridge.turn(native, plan)
                kernel_logs.append(log)
        reference, reference_logs = copy.deepcopy(taped), []
        for plan in plans:
            reference, log = r.step(reference, plan)
            reference_logs.append(log)
        self.assertEqual(dumps(reference_logs), dumps(kernel_logs))
        self.assertEqual(dumps(reference), dumps(native))
        return reference_logs

    def test_ready_fires_under_a_recovery_lock(self):
        script = {
            "Rilvyr": [{"main": "Greater Insightful Strike"}, {"swift": "Recover", "main": "Ordinary"}],
            "Arik": [{"ready": {"against": "Rilvyr", "when": "Ordinary", "action": "narrow single"}}],
        }
        for seed in (3, 4):
            with self.subTest(seed=seed):
                s = r.start(self.sheets, pit.actors(self.sheets, 5, None, False), seed, True)
                plans, used, walk = [], dict.fromkeys(script, 0), copy.deepcopy(s)
                for _ in range(3):
                    who = current(walk)
                    plan = script[who][used[who]] if used[who] < len(script[who]) else {}
                    used[who] += 1
                    plans.append(plan)
                    walk, _ = r.step(walk, plan)
                logs = self.replay(s, plans)
                fired = [e.get("ability") for e in logs[2]["events"]]
                self.assertIn("narrow single", fired)
                self.assertIn("Pearl of Black Doubt", fired)

    def test_fractional_positions(self):
        rng = random.Random(11)
        for seed in range(4):
            with self.subTest(seed=seed):
                s = pit.setup(self.sheets, 5, seed)
                for a in s["actors"]:
                    a["position"][0] += rng.random()
                plans, walk = [], copy.deepcopy(s)
                while not walk["winner"] and len(plans) < 8:
                    t = r.Turn(copy.deepcopy(walk))
                    plan = pit.choose(t, "measured", [])
                    plans.append(copy.deepcopy(plan))
                    walk, _ = r.step(walk, plan)
                self.replay(s, plans)

    def test_full_round_main_with_stride(self):
        s = r.start(self.sheets, pit.actors(self.sheets, 5, None, False), 3, True)
        s.update(tape=[], cursor=0)
        i = s["order"][s["index"] % len(s["order"])]
        s["sheets"][i]["rules"]["Greater Insightful Strike"]["full_round"] = True
        plan = {"main": "Greater Insightful Strike", "stride": True}
        with self.assertRaisesRegex(ValueError, "full-round casting excludes movement"):
            r.step(copy.deepcopy(s), plan)
        with bridge.native(self.exe), self.assertRaisesRegex(ValueError, "full-round casting excludes movement"):
            bridge.turn(copy.deepcopy(s), plan)

    def test_rejection_reprs(self):
        s = r.start(self.sheets, pit.actors(self.sheets, 5, None, False), 3, True)
        s.update(tape=[], cursor=0)
        values = [1e-05, 2.5, 0.0001, 1e16, 1e15 + 0.5, 1.5e22, -0.0, 3.0, 0.1 + 0.2, "x'y", 'a"b\'c', "t\tab", [1.0, {"k": 1e-07}]]
        with bridge.native(self.exe):
            for value in values:
                plan = {"main": "Ordinary", "expertise": value}
                with self.subTest(value=value):
                    with self.assertRaises(ValueError) as python:
                        r.step(copy.deepcopy(s), plan)
                    with self.assertRaises(ValueError) as native:
                        bridge.turn(copy.deepcopy(s), plan)
                    self.assertIn("expected integer", str(python.exception))
                    self.assertEqual(str(python.exception), str(native.exception))

    def cleave_state(self, seed, second_hp=1):
        """test_qualification_tactics.cleave_fixture, with a tougher second victim."""
        cards = copy.deepcopy(self.sheets)
        actors = pit.actors(cards, 5)
        victim = cards[1]
        victim["card"].update(ac=1, dr=0, hp=1, max_hp=1, policy=[])
        actors[1]["position"] = [5, 0, 0]
        for name, pos, hp in [("second", [0, 5, 0], second_hp), ("third", [-5, 0, 0], 1)]:
            card = copy.deepcopy(victim)
            card["card"].update(hp=hp, max_hp=hp)
            cards.append(card)
            actors.append(dict(actors[1], id=name, position=pos))
        state = r.start(cards, actors, seed, True)
        state["order"] = [0, 1, 2, 3]
        return state

    def test_cleave_is_one_swing(self):
        # Cleave from an iterative routine swings once at the next target.
        plan = dict(target="Rilvyr", main="narrow routine", swift="pass")
        cleaved = 0
        for seed in range(12):
            with self.subTest(seed=seed):
                events = self.replay(self.cleave_state(seed, second_hp=500), [plan])[0]["events"]
                marks = [k for k, e in enumerate(events) if e.get("cleave") == "cleave"]
                if marks:
                    cleaved += 1
                    after = [e for e in events[marks[0]:] if e.get("attacker") == "Arik"]
                    self.assertEqual(len(after), 1)
        self.assertGreater(cleaved, 0)

    def test_cleave_skip_reads_truthiness(self):
        # An empty contact list is false in Python: the swing still cleaves.
        state = self.cleave_state(9)
        for effect in state["sheets"][0]["rules"]["narrow routine"]["effects"]:
            if effect["op"] == "profile":
                effect["contact"] = []
        logs = self.replay(state, [dict(target="Rilvyr", main="narrow routine", swift="pass")])
        self.assertFalse(any("cleave_skipped" in e for e in logs[0]["events"]))
        self.assertTrue(any("cleave" in e for e in logs[0]["events"]))


if __name__ == "__main__":
    unittest.main()
