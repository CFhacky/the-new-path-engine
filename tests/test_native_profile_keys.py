"""Profile keys on the kernel turn: paid_slot, on_hit, once and deflectable.

Each scene is stepped with ``roster.step`` and replayed on the kernel turn
with the reference's dice retained; state and logs must be identical. Shapes
the reference's validator refuses are refused by the kernel, never ignored.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

MARK = {"op": "mod", "stat": "ac", "value": -1, "group": "test mark", "target": "other", "until": "end"}


def dumps(x):
    return json.dumps(x, sort_keys=True)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelProfileKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.sheets = pit.prepare("measured", "default")

    def opening(self, seed, first=0):
        s = r.start(copy.deepcopy(self.sheets), pit.actors(self.sheets, 5, None, False), seed, True)
        s["order"] = [first, 1 - first]
        # Rilvyr is easy to hit and hard to drop, so a routine lands hits.
        s["units"][1]["native"].update(hp=999, ac=1, defense_value=0)
        return s

    def routine(self, s):
        return s["sheets"][0]["rules"]["narrow routine"]["effects"][0]

    def replay(self, start, plans):
        python, logs, dice = copy.deepcopy(start), [], []
        for plan in plans:
            python, log = r.step(python, plan)
            logs.append(log)
            dice += log["dice"]
        taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
        reference, native = copy.deepcopy(taped), copy.deepcopy(taped)
        expected, actual = [], []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                reference, a = r.step(reference, plan)
                native, b = bridge.turn(native, plan)
                expected.append(a)
                actual.append(b)
        self.assertEqual(dumps(expected), dumps(actual))
        self.assertEqual(dumps(reference), dumps(native))
        return expected, reference

    def test_paid_slot(self):
        # Sovereign refills each round: the paid swing spends one point.
        plan = {"main": "narrow routine", "swift": "pass"}
        for seed in range(4):
            with self.subTest(seed=seed):
                s = self.opening(seed)
                self.routine(s)["paid_slot"] = "sovereign"
                logs, after = self.replay(s, [plan])
                paid = [e for e in logs[0]["events"] if "paid_slot" in e]
                self.assertEqual(paid, [{"actor": 0, "paid_slot": "sovereign"}])
                self.assertEqual(after["units"][0]["left"]["sovereign"], 3)

    def test_on_hit_and_once(self):
        plan = {"main": "narrow routine", "swift": "pass"}
        marks = {}
        for once in (None, True, 1, 0, ""):
            for seed in range(4):
                with self.subTest(once=once, seed=seed):
                    s = self.opening(seed)
                    self.routine(s)["on_hit"] = [MARK]
                    if once is not None:
                        self.routine(s)["once"] = once
                    logs, _ = self.replay(s, [plan])
                    count = sum(1 for e in logs[0]["events"] if e.get("effect") == "mod" and e.get("value") == -1)
                    marks.setdefault(once, []).append(count)
        self.assertTrue(all(n <= 1 for n in marks[True] + marks[1]))
        self.assertGreater(max(marks[None]), 1)
        self.assertEqual(marks[0], marks[None])
        self.assertEqual(marks[""], marks[None])

    def test_deflectable_ranged_profile(self):
        # Arik in the monk form has a free hand and Deflect against a
        # deflectable ranged profile.
        name = next(n for n, rule in self.sheets[1]["rules"].items()
                    if rule["time"] == "main" and rule["effects"][0]["op"] == "profile"
                    and not rule.get("forms") and not rule.get("cost"))
        fired = 0
        for seed in range(6):
            with self.subTest(seed=seed):
                s = self.opening(seed, first=1)
                s["units"][1]["native"]["hp"] = s["sheets"][1]["card"]["hp"]
                s["units"][0]["form"] = "monk"
                e = s["sheets"][1]["rules"][name]["effects"][0]
                e.update(ranged=True, deflectable=True, max_range=60)
                logs, _ = self.replay(s, [{"main": name}])
                fired += any(ev.get("ability") == "Deflect" for ev in logs[0]["events"])
        self.assertGreater(fired, 0)

    def test_refused_shapes(self):
        cases = [
            (lambda e: e.update(deflectable=False), "deflectable on narrow routine"),
            (lambda e: e.update(deflectable=True, ranged=True, ray_cl=10), "deflectable on narrow routine"),
            (lambda e: e.update(contact={"op": "mod"}), "contact on narrow routine"),
            (lambda e: e.update(on_hit=[{"op": "profile", "accuracy": 1, "dice": "1d4", "zap": 1}]),
             "profile key zap on narrow routine"),
            (lambda e: e.update(paid_slot="nothing"), "paid slot on narrow routine"),
            (lambda e: e.update(paid_slot="sovereign", offsets=[0]), "paid slot on narrow routine"),
        ]
        for change, reason in cases:
            with self.subTest(reason=reason):
                s = dict(self.opening(0), tape=[], cursor=0)
                change(self.routine(s))
                with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(s, {"main": "narrow routine"})
                self.assertEqual(str(caught.exception), reason)


if __name__ == "__main__":
    unittest.main()
