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
    return {**dict(fixture="pit", mode="measured", school="default", gap=5, seed=seed, adaptive=True,
                   trace=True), **extra}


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
                trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 12, {}), setup=options, step=cl.r.step)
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
                trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 12, {}), setup=options, step=cl.r.step)
                self.replays(trace, state)

    def test_warblade_preparation_is_carried(self):
        options = setup(5000)
        state = cl.pit_state(options)
        state["sheets"][1]["card"]["warblade_preparation"] = {"readied": [], "stance": "", "parameters": {}}
        trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 4, {}), setup=options, step=cl.r.step)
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

    def policy_trace(self, seed, key, value, turns=200, falsy_free=False, **extra):
        options = setup(seed, **extra)
        state = cl.pit_state(options)
        state[key] = value
        if falsy_free:
            # A falsy free key, as Python reads it, is not free.
            for sheet in state["sheets"]:
                for rule in sheet["rules"].values():
                    if rule["time"] == "before" and not rule.get("free"):
                        rule["free"] = 0
        trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", turns, {}), setup=options, step=cl.r.step)
        self.replays(trace, state)
        return json.dumps(trace)

    def test_delay_stun(self):
        # Arik holds Stunning Fist for a later comparable attack.
        text = self.policy_trace(81000, "delay_stun", [0], revision=2)
        self.assertIn("later comparable attack", text)
        self.assertIn('"ability": "Stunning Fist"', text)

    def test_reserve_save(self):
        # Rilvyr keeps his last reaction for a save reroll.
        for falsy_free in (False, True):
            seen = 0
            for seed in (5208, 5220):
                with self.subTest(seed=seed, falsy_free=falsy_free):
                    text = self.policy_trace(seed, "reserve_save", [1], falsy_free=falsy_free)
                    seen += "reserve last reaction for a save reroll" in text
            self.assertGreater(seen, 0)

    def test_decline_cleave(self):
        import test_native_turn as scenes

        plans = [[{"main": "Summon Monster I"}]] + [[{}]] * 30
        cleaved = 0
        for seed in range(16):
            options = dict(cl.SUMMON, gap=5, hob_feats=["Cleave"], seed=seed)
            for declined in (False, True):
                state = scenes.build(options)
                if declined:
                    state["decline_cleave"] = ["Hob"]
                trace, _, _ = cl.record(copy.deepcopy(state), scenes.planner(plans), setup=options, step=cl.r.step)
                text = json.dumps(trace)
                with self.subTest(seed=seed, declined=declined):
                    try:
                        self.replays(trace, state)
                    except bridge.Unsupported as exc:
                        self.assertIn(str(exc), scenes.OPEN)
                        continue
                    if declined:
                        self.assertNotIn('"cleave"', text)
                    else:
                        cleaved += '"cleave": "cleave"' in text
        self.assertGreater(cleaved, 0)

    def test_policy_shapes_refused(self):
        for key, value, reason in [("delay_stun", ["Arik"], "delay_stun actors"),
                                   ("reserve_save", [5], "reserve_save actors"),
                                   ("decline_cleave", [0], "decline_cleave actors")]:
            state = dict(cl.pit_state(setup(5000)), tape=[], cursor=0)
            state[key] = value
            with self.subTest(key=key), bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                bridge.turn(state, {})
            self.assertEqual(str(caught.exception), reason)

    def inspection(self, change=None):
        # At 30 feet with an open first turn, revision-2 Arik spends the
        # swift action on Insightful Manipulator before closing.
        options = setup(5001, gap=30, revision=2)
        state = cl.pit_state(options)
        if change:
            change(state)
        planner = cl.pit_planner("measured", 40, {0: [{}], 2: [{}]})
        trace, _, _ = cl.record(copy.deepcopy(state), planner, setup=options, step=cl.r.step)
        self.replays(trace, state)
        return [e["event"] for a in trace["attempts"] for e in a["events"] if "event" in e]

    def test_inspect_resistance(self):
        events = self.inspection()
        assessed = [e for e in events if "assessed" in e]
        self.assertEqual(assessed, [{"actor": 0, "assessed": 1, "private_to": 0, "knowledge": {
            "resistance": {}, "immunities": [], "sr": 31, "critical": False, "sovereignty": False}}])
        self.assertIn("inspection unavailable by policy or already complete", json.dumps(events))

    def test_assessed_withholds_stun(self):
        def immune(state):
            state["sheets"][1]["card"]["effect_immunities"] = ["stun"]

        def critical(state):
            state["sheets"][1]["card"].setdefault("forms", {})["stone"] = {"critical_immune": True}
            state["units"][1]["form"] = "stone"

        for change in (immune, critical):
            with self.subTest(change=change.__name__):
                events = self.inspection(change)
                withheld = [e for e in events if e.get("reason") == "known immunity on this target"]
                self.assertTrue(withheld)
                # Withheld from knowledge alone, before any stun is tried.
                self.assertFalse(any(e.get("ability") == "Stunning Fist" for e in events))

    def test_observed_spell_resistance(self):
        def blast(state):
            state["sheets"][0]["rules"]["Eldritch Blast"]["adaptive_use"] = True

        text = json.dumps(self.inspection(blast))
        self.assertIn("observed spell resistance exceeds maximum check", text)

    def test_assessed_shapes_refused(self):
        good = {"resistance": {}, "immunities": [], "sr": 0, "critical": False, "sovereignty": False}
        for assessed in [{"01": good}, {"x": good}, {"1": dict(good, sr="31")},
                         {"1": dict(good, extra=1)}, {"1": dict(good, critical=1)}, []]:
            state = dict(cl.pit_state(setup(5000)), tape=[], cursor=0)
            state["units"][0]["assessed"] = assessed
            with self.subTest(assessed=assessed), bridge.native(self.exe), \
                    self.assertRaises(bridge.Unsupported) as caught:
                bridge.turn(state, {})
            self.assertEqual(str(caught.exception), "assessed resistances")


if __name__ == "__main__":
    unittest.main()
