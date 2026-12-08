"""Kernel-turn families ported from refusals: each replays a Python recording.

A pit trace is recorded with ``roster.step`` and replayed on the kernel turn;
every attempt must match in events, dice, costs, next state and cursor.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402


def setup(seed, **extra):
    return dict(fixture="pit", mode="measured", school="default", gap=5, seed=seed, adaptive=True,
                trace=True, **extra)


@unittest.skipUnless(NATIVE, "native kernel not built")
class KernelFamilies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def replays(self, trace, state):
        with bridge.native(self.exe, "replay"):
            result = cl.replay(trace, state, step=bridge.turn)
        self.assertFalse(result["diverged"], result)
        return result

    def test_observed_immunity(self):
        # Rilvyr is immune to stun: Arik's Stunning Fist is found immune once,
        # remembered in observed_immunity and withheld afterwards.
        seen = 0
        for seed in range(5000, 5006):
            with self.subTest(seed=seed):
                options = setup(seed)
                state = cl.pit_state(options)
                state["sheets"][1]["card"]["effect_immunities"] = ["stun"]
                trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 12, {}), setup=options)
                if "known immunity on this target" in json.dumps(trace):
                    seen += 1
                self.replays(trace, state)
        self.assertGreater(seen, 0)

    def test_card_free_hand(self):
        # A form without free_hand falls back to the card's, for Deflect.
        for seed in range(5000, 5004):
            with self.subTest(seed=seed):
                options = setup(seed)
                state = cl.pit_state(options)
                for sheet in state["sheets"]:
                    sheet["card"]["free_hand"] = True
                    for form in sheet["card"].get("forms", {}).values():
                        form.pop("free_hand", None)
                trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 12, {}), setup=options)
                self.replays(trace, state)

    def test_warblade_preparation_is_carried(self):
        options = setup(5000)
        state = cl.pit_state(options)
        state["sheets"][1]["card"]["warblade_preparation"] = {"readied": [], "stance": "", "parameters": {}}
        trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 4, {}), setup=options)
        self.replays(trace, state)

    def surge_state(self, seed):
        sheets = pit.prepare("measured", "default")
        state = r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)
        state["order"] = [1, 0]
        for group in ("slow", "blind"):
            state["units"][1]["mods"].append(dict(stat="ac", value=-1, group=group, until="end", expiry=5))
        return state

    def taped(self, state, plans):
        """``state`` with the dice ``plans`` draw in Python retained."""
        walk, dice = copy.deepcopy(state), []
        for plan in plans:
            try:
                walk, log = r.step(walk, plan)
            except ValueError:
                continue
            dice += log["dice"]
        return dict(copy.deepcopy(state), tape=[list(d) for d in dice], cursor=0)

    def same(self, state, plans):
        python, native = copy.deepcopy(state), copy.deepcopy(state)
        removed = []
        for plan in plans:
            with self.subTest(plan=plan):
                try:
                    python, a = r.step(python, plan)
                except ValueError as exc:
                    with bridge.native(self.exe, "replay"), self.assertRaises(ValueError) as caught:
                        bridge.turn(copy.deepcopy(native), plan)
                    self.assertEqual(str(caught.exception), str(exc))
                    continue
                with bridge.native(self.exe, "replay"):
                    native, b = bridge.turn(native, plan)
                self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
                self.assertEqual(json.dumps(python, sort_keys=True), json.dumps(native, sort_keys=True))
                removed += [e["removed"] for e in a["events"] if "removed" in e]
        return python, removed

    def test_purge_group(self):
        surge = {"main": "Iron Heart Surge", "swift": "pass"}
        rest = [{}, {"main": "pass", "swift": "pass"}, {}, {"main": "pass", "swift": "pass"}]
        for seed in range(3):
            plans = [dict(surge, purge_group="blind")] + rest
            after, removed = self.same(self.taped(self.surge_state(seed), plans), plans)
            self.assertEqual(removed, ["blind"])
            self.assertEqual([m["group"] for m in after["units"][1]["mods"] if m["group"] in ("slow", "blind")], ["slow"])
            # Without a choice the policy order removes slow first.
            plans = [surge] + rest
            _, removed = self.same(self.taped(self.surge_state(seed), plans), plans)
            self.assertEqual(removed, ["slow"])
        refusals = [
            dict(surge, purge_group="silenced"),
            dict(surge, purge_group="stun.skip"),
            {"main": "auto", "purge_group": "blind"},
            {"purge_group": "blind"},
            dict(surge, purge_group=5),
        ]
        for plan in refusals:
            state = self.taped(self.surge_state(0), [])
            with self.assertRaises(ValueError):
                r.step(copy.deepcopy(state), plan)
            self.same(state, [plan])


if __name__ == "__main__":
    unittest.main()
