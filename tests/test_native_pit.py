"""The Arik and Rilvyr pit on the kernel turn: a ratchet.

The committed pit trace replays on the kernel up to the first step it does
not resolve yet. Every attempt before that step must match the reference in
events, dice, costs, next state and cursor, and the step must stop with the
named unsupported reason pinned here. Widening the kernel moves the pin
forward; a regression moves it back and fails.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

TRACE = ROOT / "migration" / "combat_log" / "pit-5001.trace.json"
# (attempts matched before the first unsupported step, its reason), or None
# once the whole pit replays on the kernel.
PIN = None


def prefix(trace, state):
    """Replay on the kernel. Return (attempts matched, unsupported reason or None, result)."""
    calls = []

    def step(s, plan):
        calls.append(plan)
        return bridge.turn(s, plan)

    try:
        result = cl.replay(trace, state, step=step)
    except bridge.Unsupported as exc:
        return len(calls) - 1, str(exc), None
    return len(calls), None, result


@unittest.skipUnless(NATIVE, "native kernel not built")
class KernelPit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_pit_replays_to_the_pinned_step(self):
        trace = json.loads(TRACE.read_text(encoding="utf-8"))
        with bridge.native(self.exe, "replay"):
            matched, reason, result = prefix(trace, cl.pit_state(trace["setup"]))
        if PIN is None:
            self.assertIsNone(reason, f"attempt {matched}")
        if reason is None:
            self.assertFalse(result["diverged"], result)
            self.assertEqual(matched, len(trace["attempts"]))
        else:
            self.assertEqual((matched, reason), PIN)

    def test_declared_combat_options_replay(self):
        """Arik's per-swing Power Attack and Rilvyr's Combat Expertise.

        Every turn first tries declarations the reference refuses (a
        per-swing amount above the sheet's cap, Combat Expertise on an
        action that is not a named melee attack), then the legal ones; the
        recorded fight, refusals included, replays on the kernel."""
        tries = [
            {"power_attack": [6]},
            {"main": "Wholeness", "expertise": 2},
            {"power_attack": [2, 0, 5, 1]},
            {"main": "Ordinary", "expertise": 3},
        ]
        for seed in (0, 5001):
            setup = dict(cl.SAMPLE, seed=seed)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner(setup["mode"], 8, {k: tries for k in range(8)}),
                                    setup=setup, step=cl.r.step)
            kinds = [(a["kind"], a.get("reason")) for a in trace["attempts"]]
            self.assertIn(("turn", None), kinds)
            with self.subTest(seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
            events = json.dumps([a.get("events") for a in trace["attempts"]])
            self.assertIn("power_attack_declaration", events)
            self.assertIn("expertise_declaration", events)


    def test_dropped_items_replay(self):
        """Arik drops Narrow Measure (or a disarm knocks it loose), then picks it up.

        Switching back while it lies on the ground is refused, a retrieval
        alongside an attack spends the move it needs, and the pickup provokes
        before the form returns."""
        drop = [{"form": "talons", "drop_item": True}]
        later = [{"form": "narrow"}, {"retrieve": "Spear"}, {"retrieve": "narrow", "main": "Ordinary"},
                 {"retrieve": "narrow"}]
        scenes = [
            ("layered", 0, {0: drop, 1: drop, **{k: later for k in range(2, 6)}}, 6),
            ("measured", 5, {k: later for k in range(4, 6)}, 6),
        ]
        for mode, seed, extra, turns in scenes:
            setup = dict(fixture="pit", mode=mode, school="default", gap=5, seed=seed, adaptive=True, trace=True)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner(mode, turns, extra), setup=setup, step=cl.r.step)
            with self.subTest(mode=mode, seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
            reasons = {a.get("reason") for a in trace["attempts"]}
            self.assertIn("retrieve dropped form first", reasons)
            events = json.dumps([a.get("events") for a in trace["attempts"]])
            self.assertIn('"provoked_by_action": "pick up an item"', events)
            self.assertIn('"reason": "retrieved"', events)


    def test_precise_shot_replay(self):
        """Owner ruling 2026-12-07: Arik's Eldritch Blast fired at a foe he
        threatens in melee takes no -4, and the event cites his Precise Shot
        receipt."""
        setup = dict(fixture="pit", mode="measured", school="default", gap=5, seed=3, adaptive=True, trace=True)
        tries = {k: [{"main": "Eldritch Blast"}] for k in range(4)}
        trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner("measured", 4, tries), setup=setup, step=cl.r.step)
        with bridge.native(self.exe, "replay"):
            matched, reason, result = prefix(trace, cl.pit_state(setup))
            self.assertIsNone(reason, f"attempt {matched}")
            self.assertFalse(result["diverged"], result)
        shots = [e["event"]["firing_into_melee"] for a in trace["attempts"] for e in a.get("events") or []
                 if "firing_into_melee" in e.get("event", {})]
        self.assertTrue(shots)
        for shot in shots:
            self.assertEqual(shot["penalty"], 0)
            self.assertRegex(shot["precise_shot"], "^[0-9a-f]{64}$")


    def test_mid_turn_stun_duration_replays(self):
        """Owner ruling 2026-12-07: Arik's Stunning Fist landing during
        Rilvyr's own turn lasts through Rilvyr's next turn; "current" ends it
        with the turn. Both replay on the kernel through the application."""
        expiry = {}
        for duration in ("next_target_end", "current"):
            setup = dict(fixture="pit", mode="measured", school="default", gap=5, seed=5052, adaptive=True,
                         trace=True, revision=2, stun_duration=duration)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner("measured", 60), setup=setup, step=cl.r.step)
            applied = next(n for n, a in enumerate(trace["attempts"]) for e in a.get("events") or []
                           if "Rilvyr.mods.stun.skip" in e.get("changes", {}))
            self.assertEqual(trace["attempts"][applied]["actor"], "Rilvyr")
            expiry[duration] = next(e["changes"]["Rilvyr.mods.stun.skip"][1] for e in trace["attempts"][applied]["events"]
                                    if "Rilvyr.mods.stun.skip" in e.get("changes", {}))
            with self.subTest(duration=duration), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertGreater(matched, applied)
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
        self.assertNotEqual(expiry["next_target_end"], expiry["current"])

    def test_turn_starting_stunned_replays(self):
        """A turn that opens with a Stunning Fist skip on the actor (or on the
        defender it faces) replays on the kernel: the lost turn, the AC −2 and
        the stunned defender's lost Dex and dodge bonuses all match."""
        for mode, seed in (("quiet", 2), ("control", 3), ("unarmed", 10)):
            setup = dict(fixture="pit", mode=mode, school="default", gap=5, seed=seed, adaptive=True, trace=True)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner(mode, 200), setup=setup, step=cl.r.step)
            applied = next(n for n, a in enumerate(trace["attempts"]) for e in a.get("events") or []
                           if any(k.endswith(".mods.stun.skip") for k in e.get("changes", {})))
            self.assertLess(applied + 1, len(trace["attempts"]), (mode, seed))
            with self.subTest(mode=mode, seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertEqual(matched, len(trace["attempts"]))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)

    def test_stride_replays(self):
        """The mobile school's stride: a swift maneuver that pays for an extra
        move, fired against the chosen opponent before the route."""
        for mode, gap, seed, adaptive, extra in (("lapse", 10, 7027, False, dict(revision=2, weapon_disarm=True)),
                                                  ("layered", 10, 7028, False, {}),
                                                  ("recover", 30, 7032, [0], {})):
            setup = dict(fixture="pit", mode=mode, school="mobile", gap=gap, seed=seed, adaptive=adaptive,
                         trace=True, **extra)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner(mode, 200), setup=setup, step=cl.r.step)
            self.assertTrue(any("stride" in (a.get("plan") or {}) for a in trace["attempts"]), (mode, seed))
            with self.subTest(mode=mode, seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertEqual(matched, len(trace["attempts"]))
                self.assertFalse(result["diverged"], result)

    def test_stride_refusals_match_the_reference(self):
        """Rilvyr opens (mobile school): stride declarations the reference
        refuses are refused by the kernel with the same reason, spending nothing."""
        from test_native_turn import refusal
        setup = dict(fixture="pit", mode="layered", school="mobile", gap=10, seed=7028, adaptive=False, trace=True)
        state = cl.pit_state(setup)
        state["tape"], state["cursor"] = [], 0
        q = "Quicksilver Motion"
        cases = [
            {"stride": q},
            {"stride": "Insightful Strike", "move": [20, 0, 0]},
            {"stride": q, "move": [20, 0, 0], "swift": q},
            {"stride": q, "move": [20, 0, 0], "withdraw": True},
            {"stride": q, "move": [-60, 0, 0]},
        ]
        for plan in cases:
            with self.subTest(plan=plan):
                expected, _ = refusal(cl.r.step, copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    actual, unchanged = refusal(bridge.turn, copy.deepcopy(state), plan)
                self.assertIsNotNone(expected)
                self.assertEqual(actual, expected)
                self.assertTrue(unchanged)

    def test_death_throes_replays(self):
        """Owner ruling 2026-12-07: Arik's Death Throes resolves by default as
        a Reflex save (DC 26: 10 + half of 20 Hit Dice + the ruled Con 22) for every creature in the
        burst but him, half on a success, the odd point to fire."""
        for seed in (8, 19):
            setup = dict(fixture="pit", mode="measured", school="default", gap=5, seed=seed, adaptive=True,
                         trace=True)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner("measured", 200), setup=setup, step=cl.r.step)
            fired = [e["event"] for a in trace["attempts"] for e in a.get("events") or []
                     if "lethal_trigger" in e.get("event", {})]
            self.assertEqual([(e["save"], e["dc"], e["affected"]) for e in fired], [("ref", 26, ["Rilvyr"])])
            self.assertLess(next(n for n, a in enumerate(trace["attempts"]) if "lethal_trigger" in json.dumps(a)),
                            len(trace["attempts"]) - 1)
            with self.subTest(seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)

    def test_grapple_hold_replays(self):
        """Arik's Grasp holds Rilvyr: the hold contest and its recharge, the
        turn-start pulse, Rend on the held foe, and Rilvyr's escape checks
        until one breaks the hold."""
        seen = ""
        for seed in (29, 30):
            setup = dict(fixture="pit", mode="control", school="default", gap=5, seed=seed, adaptive=True,
                         trace=True)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner("control", 200), setup=setup, step=cl.r.step)
            with self.subTest(seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
            seen += json.dumps([a.get("events") for a in trace["attempts"]])
        for text in ('"contest": "hold"', '"escape"', '"released"', '"Rend"'):
            self.assertIn(text, seen)


    def test_trip_and_prone_replay(self):
        """Arik's Trip in talons form: the trip contest, the follow-up attack
        against a prone Rilvyr (-4 AC in melee), and Rilvyr standing up, which
        spends his move and provokes. A Power Attack on Trip is refused first:
        the trip touch attack is not a Talon swing and has no melee category."""
        tries = [{"main": "Trip", "power_attack": 2}, {"main": "Trip"}]
        seen = ""
        for seed in (1, 6, 8):
            setup = dict(fixture="pit", mode="talons", school="default", gap=5, seed=seed, adaptive=True, trace=True)
            trace, _, _ = cl.record(cl.pit_state(setup), cl.pit_planner("talons", 10, {k: tries for k in range(10)}),
                                    setup=setup, step=cl.r.step)
            with self.subTest(seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
            seen += json.dumps([a.get("events") for a in trace["attempts"]])
        for text in ('"contest": "trip"', '"stood": true', '"provoked_by_action": "stand up from prone"'):
            self.assertIn(text, seen)


    def test_weapon_disarm_replays(self):
        """Rilvyr's Weapon Disarm against Arik's held weapon.

        With Improved Disarm the contest runs at +4 without provoking.
        Without the feat it provokes Arik first (an interrupted attempt
        never rolls), and a failure lets Arik counter-disarm when his sheet
        allows. Drawing a profiled weapon ends one disarmed status."""
        def plain(state):
            state["sheets"][1]["feat_checks"] = [
                r for r in state["sheets"][1]["feat_checks"] if r["name"].lower() != "improved disarm"]
            state["actors"][0]["counter_disarm"] = True
            return state

        seen = ""
        for seed, edit in ((5, lambda s: s), (6, plain), (9, plain), (12, plain)):
            setup = dict(fixture="pit", mode="measured", school="default", gap=5, seed=seed, adaptive=True,
                         trace=True, weapon_disarm=True)
            trace, _, _ = cl.record(edit(cl.pit_state(setup)), cl.pit_planner("measured", 200), setup=setup, step=cl.r.step)
            with self.subTest(seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, edit(cl.pit_state(setup)))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
            seen += json.dumps([a.get("events") for a in trace["attempts"]])
        for text in ('"disarm": "attempt"', '"disarm": "counter"', '"disarm": "interrupted"',
                     '"provoked_by_action": "disarm foe"', '"improved_disarm": null', '"reason": "disarmed"'):
            self.assertIn(text, seen)


if __name__ == "__main__":
    unittest.main()
