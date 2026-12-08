"""Check, native_check, opposed and adapt effects on the kernel turn.

Rilvyr is given rules that use each op and the pit fight is stepped with
``roster.step`` and replayed on the kernel turn with the reference's dice
retained: events, dice, state and cursor must be identical. Shapes the
reference's validator refuses are refused by the kernel, never run.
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

BOOST = {"op": "mod", "stat": "ac", "value": 2, "group": "test.check"}
RULES = {
    "Opp": [{"op": "opposed", "opponent": 5, "modifier": 3, "effects": [BOOST]}],
    "Chk": [{"op": "check", "dc": 12, "effects": [
        {"op": "energy", "target": "other", "kind": "acid", "value": "1d6"},
        {"op": "profile", "accuracy": 10, "dice": "1d6"}]}],
    "Nat": [{"op": "native_check", "skill": 11, "modifier": -1, "effects": [{"op": "heal", "value": 1}]}],
    # A check inside a check, and a check on a hit.
    "Deep": [{"op": "check", "dc": 8, "effects": [{"op": "native_check", "skill": 12, "effects": [BOOST]}]}],
    "Rider": [{"op": "profile", "accuracy": 30, "dice": "1d4",
               "on_hit": [{"op": "check", "dc": 10, "modifier": 2, "effects": [BOOST]}]}],
    "Read": [{"op": "adapt", "target": "other", "save": "will", "dc": 25, "group": "read.foe"}],
}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def scene(seed, rules=RULES, bare_saves=False):
    sheets = pit.prepare("measured", "default")
    state = r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)
    state["order"] = [1, 0]
    for name, effects in rules.items():
        state["sheets"][1]["rules"][name] = {"time": "main", "effects": copy.deepcopy(effects)}
        state["sheets"][1]["card"]["policy"].append(name)
    # Arik is easy to hit and hard to drop, so every scene runs its course.
    state["units"][0]["native"].update(hp=999, ac=1, defense_value=0)
    if bare_saves:
        # Without save reactions, Arik's own save decides the read.
        card, rules = state["sheets"][0]["card"], state["sheets"][0]["rules"]
        for name in [n for n, rule in rules.items() if rule["time"] == "save"]:
            del rules[name]
            card["policy"] = [n for n in card["policy"] if n != name]
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same(self, state, plans):
        """Python's logs, with both resolvers stepped on the same dice."""
        walk, dice = copy.deepcopy(state), []
        for plan in plans:
            walk, log = r.step(walk, plan)
            dice += log["dice"]
        taped = dict(copy.deepcopy(state), tape=[list(d) for d in dice], cursor=0)
        python, native, logs = copy.deepcopy(taped), copy.deepcopy(taped), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                python, a = r.step(python, plan)
                native, b = bridge.turn(native, plan)
                self.assertEqual(dumps(a), dumps(b), plan)
                self.assertEqual(dumps(python), dumps(native), plan)
                logs.append(a)
        return logs, python

    def test_checks_match_the_reference(self):
        outcomes = {}
        for name in ("Opp", "Chk", "Nat", "Deep", "Rider"):
            for seed in range(10):
                with self.subTest(rule=name, seed=seed):
                    plans = [{"main": name, "swift": "pass"}, {}, {"main": name, "swift": "pass"}]
                    logs, _ = self.same(scene(seed), plans)
                    for log in logs:
                        for e in log["events"]:
                            if e.get("mode") == "check":
                                outcomes.setdefault((name, e["system"]), set()).add(e["success"])
        # Each kind of check both passed and failed somewhere.
        for key in [("Opp", "3.5e"), ("Chk", "3.5e"), ("Nat", "GURPS"), ("Deep", "3.5e"), ("Deep", "GURPS")]:
            self.assertEqual(outcomes.get(key), {True, False}, key)
        # A check on a hit runs when the strike lands.
        self.assertTrue(outcomes.get(("Rider", "3.5e")))

    def test_check_events(self):
        logs, _ = self.same(scene(0), [{"main": "Nat", "swift": "pass"}])
        event = next(e for e in logs[0]["events"] if e.get("mode") == "check")
        rolls = event["rolls"]
        self.assertEqual(event["header"], (
            "═══ SKILL CHECK: ability (GURPS) ═══\n"
            f"3d6 roll: {rolls} = {sum(rolls)}  vs target 10 (skill -1 applied)\n"
            f"RESULT: {'SUCCESS' if event['success'] else 'FAILURE'}"))

    def test_adapt_matches_the_reference(self):
        adapted = set()
        for seed in range(12):
            with self.subTest(seed=seed):
                plans = [{"main": "Read", "swift": "pass"}, {}, {"main": "Read", "swift": "pass"}, {}]
                logs, after = self.same(scene(seed, bare_saves=True), plans)
                reads = [e["adapted"] for log in logs for e in log["events"] if "adapted" in e]
                adapted.update(reads)
                mods = [m for m in after["units"][1]["mods"] if m["group"] == "read.foe"]
                # Stacked, one per successful save, on the reader only.
                self.assertEqual(len(mods), reads.count(True))
                self.assertFalse([m for m in after["units"][0]["mods"] if m["group"] == "read.foe"])
        self.assertEqual(adapted, {True, False})

    def test_refused_shapes(self):
        cases = [
            ({"op": "check", "dc": "12", "effects": []}, "check record on Bad"),
            ({"op": "opposed", "effects": []}, "opposed record on Bad"),
            ({"op": "native_check", "skill": 11, "modifier": 1.5, "effects": []}, "native_check record on Bad"),
            ({"op": "check", "dc": 10, "target": "other", "effects": []}, "check record on Bad"),
            ({"op": "check", "dc": 10, "effects": {}}, "check record on Bad"),
            ({"op": "check", "dc": 10, "effects": [{"op": "profile", "accuracy": 1, "dice": "1d4", "zap": 1}]},
             "profile key zap on Bad"),
            ({"op": "check", "dc": 10, "effects": [{"op": "pass"}]}, "nested pass on Bad"),
        ]
        deep = {"op": "check", "dc": 1, "effects": [BOOST]}
        for _ in range(5):
            deep = {"op": "check", "dc": 1, "effects": [deep]}
        cases.append((deep, "effects nested too deeply on Bad"))
        for effect, reason in cases:
            with self.subTest(reason=reason):
                s = dict(scene(0, {"Bad": [effect]}), tape=[], cursor=0)
                with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(s, {"main": "Bad"})
                self.assertEqual(str(caught.exception), reason)


if __name__ == "__main__":
    unittest.main()
