"""Toward and Shadow Step declarations on the kernel turn.

``toward`` is the straight-line, zone-free advance (terrain.advance over no
zones) that becomes the route of the move block; ``shadow`` is Shadow Step,
which without zones always ends at "requires darkness". Each case runs on
``roster.step`` and on the kernel turn with the reference's dice retained;
logs, checkpoints and states must be identical.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, drive, moving, scripted, taped  # noqa: E402


def hasted(state):
    state["units"][0]["mods"].append(
        dict(stat="extra", value=1, group="haste.extra", until="end", expiry=99))
    return state


def shadowy(state, step=90):
    state["actors"][0]["shadow_step"] = step
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelToward(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def parity(self, state, plans, limit=4):
        choose = scripted(plans)
        state = taped(state, choose, limit)
        reference = drive(r.step, copy.deepcopy(state), choose, limit)
        with self.native():
            played = drive(bridge.turn, copy.deepcopy(state), choose, limit)
        self.assertEqual(len(reference), len(played))
        for (a, la), (b, lb) in zip(reference, played):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(played[-1][0]["cursor"], len(state["tape"]))
        return reference

    def attempt(self, state, plan):
        """One declaration on both resolvers: the reference's entry."""
        expected = cl.attempt(copy.deepcopy(state), plan, 0, r.step)
        with self.native():
            actual = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
        self.assertEqual(dumps(expected[0]), dumps(actual[0]))
        self.assertEqual(dumps(expected[1]), dumps(actual[1]))
        return expected

    def moves(self, logs):
        return [e for e in logs[0][1]["events"] if "move" in e and "origin" in e]

    def test_reached_toward_matches_move(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                toward = self.parity(moving(seed), [{"toward": [-20, 0, 0]}])
                move = self.parity(moving(seed), [{"move": [-20, 0, 0]}])
                self.assertEqual(dumps(toward[0]), dumps(move[0]))
                if toward[0][0]["actors"][0]["position"] == [-20, 0, 0]:
                    self.assertEqual(self.moves(toward)[0]["feet"], 20.0)

    def test_partial_advance_bisects(self):
        seen = False
        for seed in range(6):
            with self.subTest(seed=seed):
                logs = self.parity(moving(seed), [{"toward": [-50, 0, 0]}])
                for e in self.moves(logs):
                    seen = True
                    self.assertIsInstance(e["move"][0], float)
                    self.assertAlmostEqual(e["move"][0], -30.0, places=6)
                    self.assertEqual(e["move"][1:], [0.0, 0.0])
        self.assertTrue(seen)

    def test_withdrawal_toward(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                self.parity(moving(seed), [{"toward": [-20, 0, 0], "withdraw": True}])
                self.parity(moving(seed), [{"toward": [-10, 0, 0], "withdraw": True}])

    def test_haste_reaches_double(self):
        logs = self.parity(hasted(moving(2)), [{"toward": [-60, 0, 0]}])
        self.assertEqual(self.moves(logs)[0]["move"], [-60, 0, 0])

    def test_toward_with_retrieve(self):
        state = moving(2)
        self.attempt(state, {"toward": [-20, 0, 0], "retrieve": "Longsword"})

    def test_prone_toward_and_shadow_stand_first(self):
        outcomes = set()
        for seed in range(12):
            for plan in ({"toward": [-20, 0, 0]}, {"shadow": [20, 0, 0]}):
                with self.subTest(seed=seed, plan=plan):
                    state = shadowy(moving(seed))
                    state["units"][0]["prone"] = True
                    state = taped(state, scripted([{}]), 1)
                    entry, new = self.attempt(state, plan)
                    outcomes.add(entry.get("reason") or "accepted")
                    if new is not None and "toward" in plan:
                        self.assertIn({"actor": 0, "cancelled": "stand up from prone"},
                                      [e.get("event") for e in entry["events"]])
        self.assertIn("movement unavailable", outcomes)
        self.assertIn("requires darkness", outcomes)
        self.assertIn("accepted", outcomes)

    def test_toward_refusals(self):
        no_speed = cl.duel_state(dict(seed=2, opportunity="auto"))
        no_speed["order"] = [0, 1]
        held = moving(2)
        held["units"][0]["held_by"] = 1
        cases = [
            (moving(2), {"toward": [0, 0, 10]}, "no route on supplied graph"),
            (moving(2), {"toward": [-20, 0, 0], "move": [-5, 0, 0]}, "choose one route"),
            (moving(2), {"toward": [-20, 0, 0], "stride": None}, "choose one route"),
            (moving(2), {"toward": [-20, 0, 0], "path": []}, "choose one route"),
            (moving(2), {"toward": [1, 2]}, "expected finite [x,y,z]"),
            (moving(2), {"toward": [True, 0, 0]}, "expected finite [x,y,z]"),
            (moving(2), {"toward": [True, 0, 10]}, "expected finite [x,y,z]"),
            (moving(2), {"toward": None}, "expected finite [x,y,z]"),
            (no_speed, {"toward": [-20, 0, 0]}, "movement mode unavailable"),
            (moving(2), {"toward": [-5, 0, 0], "tumble": True, "accelerated_tumble": True},
             "acceleration requires a tumbling route"),
            (moving(2), {"toward": [-1e-15, 0, 0], "main": "pass"}, None),
            (held, {"toward": [-20, 0, 0]}, "movement unavailable"),
        ]
        for state, plan, why in cases:
            with self.subTest(plan=plan):
                state = taped(state, scripted([{}]), 1)
                entry, _ = self.attempt(state, plan)
                if why:
                    self.assertEqual(entry.get("reason"), why)

    def test_shadow_refusals(self):
        held = shadowy(moving(2))
        held["units"][0]["held_by"] = 1
        cases = [
            (shadowy(moving(2)), {"shadow": [20, 0, 0]}, "requires darkness"),
            (shadowy(moving(2)), {"shadow": [-20, 0, 0], "swift": "pass"}, "requires darkness"),
            (shadowy(moving(2)), {"shadow": [100, 0, 0]}, "shadow distance"),
            (moving(2), {"shadow": [20, 0, 0]}, "swift unavailable"),
            (shadowy(moving(2)), {"shadow": [20, 0, 0], "swift": "auto"}, "swift unavailable"),
            (shadowy(moving(2)), {"shadow": [20, 0, 0], "swift": None}, "swift unavailable"),
            (shadowy(moving(2)), {"shadow": [1, 2]}, "expected finite [x,y,z]"),
            (shadowy(moving(2)), {"shadow": [False, 0, 0]}, "expected finite [x,y,z]"),
            (shadowy(moving(2)), {"shadow": [20, 0, 0], "toward": [-20, 0, 0]}, "choose one route"),
            (shadowy(moving(2)), {"shadow": [20, 0, 0], "stride": "x"},
             "extra move requires movement or retrieval"),
            (held, {"shadow": [20, 0, 0]}, "held movement"),
        ]
        for state, plan, why in cases:
            with self.subTest(plan=plan):
                entry, new = self.attempt(state, plan)
                self.assertIsNone(new)
                self.assertEqual(entry.get("reason"), why)

    def test_full_round_main_excludes_toward(self):
        state = moving(2)
        rule = next(iter(state["sheets"][0]["rules"]))
        state["sheets"][0]["rules"][rule]["full_round"] = True
        for plan in ({"toward": [-20, 0, 0], "main": rule}, {"shadow": [20, 0, 0], "main": rule}):
            with self.subTest(plan=plan):
                entry, _ = self.attempt(state, plan)
                self.assertEqual(entry.get("reason"), "full-round casting excludes movement")


if __name__ == "__main__":
    unittest.main()
