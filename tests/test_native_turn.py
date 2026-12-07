"""One complete control turn owned by the Rust kernel.

The kernel receives the encounter state (compiled sheets included), the
declaration and a retained dice tape. It runs the whole turn itself: upkeep,
declaration checks, target choice, eligibility, the window sequence, costs,
the strike and its active defense (Parry), injury, the critical table, expiry
and the end of the turn. Python only supplies the state and renders the log.

Each test compares the kernel turn with the Python reference resolver on the
same dice: the ordered events, dice, costs, next state and cursor of accepted
turns; the reason, untouched state and cursor of refused declarations; and the
readable combat log built from the kernel's own events. A state or declaration
outside the kernel's slice must raise ``Unsupported``, never fall back.
"""

import collections
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "migration"), str(ROOT)]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from divergence import difference  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SEEDS = range(12)


def dumps(x):
    return json.dumps(x, sort_keys=True)


def opening(seed, trace_choices=False):
    """A duel opening state and the dice of its scripted fight."""
    state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices))
    sim, dice = copy.deepcopy(state), []
    while sim["winner"] is None:
        sim, log = r.step(sim, {})
        dice += log["dice"]
    state["tape"], state["cursor"] = [list(f) for f in dice], 0
    return state


def fight(state, step, plans=()):
    """Every turn to the end: [(next state, log)]."""
    out, plans = [], list(plans)
    while state["winner"] is None:
        state, log = step(state, plans.pop(0) if plans else {})
        out.append((state, log))
    return out


def refusal(step, state, plan):
    before, cursor = dumps(state), state.get("cursor")
    try:
        step(state, plan)
    except ValueError as exc:
        reason = str(exc)
    else:
        reason = None
    return reason, dumps(state) == before and state.get("cursor") == cursor


# Declarations the rules refuse at the opening turn, with the reference reason.
REFUSED = [
    {"bogus": 1},
    {"main": "Javelin"},
    {"main": 5},
    {"main": True},
    {"swift": "Longsword"},
    {"target": "H9"},
    {"power_attack": 1},
    {"power_attack": 2},
    {"power_attack": True},
    {"power_attack": [1]},
    {"expertise": 1},
    {"expertise": "x"},
    # Movement and Ready: the duel hobgoblins have no speed or standard action.
    {"move": [5, 0, 0]},
    {"move": [True, 0, 0]},
    {"path": []},
    {"path": "x"},
    {"move": [5, 0, 0], "path": [[5, 0, 0]]},
    {"ready": 5},
    {"ready": {"against": "Nobody", "when": "Longsword", "action": "Longsword"}},
    {"ready": {"against": "H2", "when": "Longsword", "action": "Longsword"}, "main": "Longsword"},
]


def lost_turn(state):
    """The same state with the acting hobgoblin losing this turn to a Critical."""
    s = copy.deepcopy(state)
    i = s["order"][s["index"] % len(s["order"])]
    native = s["units"][i]["native"]
    native["incapacitated"] = True
    native["critical_expires_after_own_turn"] = native["own_turns_completed"] + 1
    return s


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelTurn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def test_accepted_turns_match_the_reference(self):
        counts = collections.Counter()
        turns = 0
        for seed in SEEDS:
            for trace_choices in (False, True):
                state = opening(seed, trace_choices)
                reference = fight(copy.deepcopy(state), r.step)
                with self.native():
                    native = fight(copy.deepcopy(state),
                                   lambda s, p: bridge.turn(s, p, counts))
                with self.subTest(seed=seed, trace_choices=trace_choices):
                    self.assertEqual(len(reference), len(native))
                    for (a, la), (b, lb) in zip(reference, native):
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                    self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
                turns += len(native)
        self.assertGreater(turns, 100)
        for op in ("round_upkeep", "turn_upkeep", "finish", "window_choices", "action_window",
                   "attack_roll", "d20_check", "gate", "target", "contest", "armor_damage",
                   "injury_packet", "location", "critical", "save_outcome", "halve",
                   "hurt_split", "damage"):
            self.assertGreater(counts[op], 0, op)

    def test_lost_turn_matches_the_reference(self):
        # A Critical-suppressed turn runs upkeep and expiry but no windows, so
        # declarations for its windows are not examined.
        state = lost_turn(opening(0, trace_choices=True))
        for plan in ({}, {"main": "Javelin"}, {"target": "H9"}):
            a = r.step(copy.deepcopy(state), plan)
            with self.native():
                b = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(a), dumps(b), plan)
            self.assertTrue(b[1]["skipped"])
            self.assertFalse(b[0]["units"][b[1]["actor"]]["native"]["incapacitated"])
        expected = refusal(r.step, state, {"power_attack": 1})
        with self.native():
            self.assertEqual(refusal(bridge.turn, state, {"power_attack": 1}), expected)
        self.assertEqual(expected, ("cannot declare Power Attack on a lost turn", True))

    def test_refused_declarations_spend_nothing(self):
        state = opening(0)
        actor = state["actors"][state["order"][0]]["id"]
        plans = REFUSED + [{"target": actor}]
        expected = [refusal(r.step, state, plan) for plan in plans]
        with self.native():
            actual = [refusal(bridge.turn, state, plan) for plan in plans]
        for plan, a, b in zip(plans, expected, actual):
            self.assertIsNotNone(a[0], plan)
            self.assertEqual(a, b, plan)
            self.assertTrue(b[1], plan)
        # The recorded attempts agree too: no dice, no changes kept.
        for plan in plans:
            a, _ = cl.attempt(copy.deepcopy(state), plan, 0)
            with self.native():
                b, _ = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
            self.assertIsNone(difference(a, b), plan)
            self.assertEqual((b["kind"], b["dice_consumed"]), ("rejected", 0))
            self.assertTrue(b["committed_state_unchanged"])
        # A decided encounter refuses further turns the same way.
        done = fight(copy.deepcopy(state), r.step)[-1][0]
        for plan in ({}, {"main": "Longsword"}):
            expected = refusal(r.step, done, plan)
            with self.native():
                self.assertEqual(refusal(bridge.turn, done, plan), expected, plan)

    def test_combat_log_comes_from_kernel_events(self):
        title = cl.SAMPLES["duel-0"][0]
        path = ROOT / "migration" / "combat_log" / "duel-0.trace.json"
        committed = json.loads(path.read_text(encoding="utf8"))
        # The kernel draws only from a retained tape, so it records the duel
        # against the committed dice; the digests then omit the tape itself.
        state = cl.duel_state(committed["setup"])
        state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
        with self.native():
            trace, final, initial = cl.record(state, cl.duel_planner, setup=dict(committed["setup"]),
                                              step=bridge.turn, retained=True)
            check = cl.replay(committed, cl.duel_state(committed["setup"]), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        self.assertEqual(final["cursor"], len(committed["tape"]))
        strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
        trace["initial_sha256"] = cl.digest(strip(initial))
        trace["final_sha256"] = cl.digest(strip(final))
        # Raw file hashes depend on the checkout's line endings; replay reports
        # them and never compares them, so neither does this.
        trace["provenance"] = committed["provenance"]
        self.assertIsNone(difference(committed, trace))
        kinds = collections.Counter(a["kind"] for a in trace["attempts"])
        self.assertEqual(kinds["rejected"], 3)
        command = "python scripts/combat_log.py verify migration/combat_log/duel-0.trace.json"
        rendered = cl.markdown(trace, title, command)
        self.assertEqual(rendered, (ROOT / "migration" / "combat_log" / "duel-0.md")
                         .read_text(encoding="utf8"))
        # The log explains the turn: what was legal, which defense was open,
        # and that a refused declaration drew and spent nothing.
        self.assertIn("Legal at this window: Longsword", rendered)
        self.assertIn("Defenses available: {'dodge': 'unresolved', 'parry': 10", rendered)
        self.assertIn("Dice consumed from the tape: 0", rendered)

    def test_unsupported_steps_are_explicit(self):
        state = opening(0)
        reach = cl.control_state(dict(seed=7))
        reach["tape"], reach["cursor"] = [], 0
        reach["actors"][1]["reach"] = 10
        cases = [
            (state, {"tumble": True, "move": [5, 0, 0]}, "declaration tumble"),
            # The reference refuses with an interpreter-specific message.
            (state, {"move": [5, 0]}, "route point other than three numbers"),
            (dict(state, zones=[]), {}, "state key zones"),
            ({k: v for k, v in state.items() if k not in ("tape", "cursor")}, {},
             "dice without a retained tape"),
            (reach, {}, "actor key reach"),
        ]
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))
        self.assertIsNotNone(refusal(r.step, state, {"move": [5, 0]})[0])


def planner(plans):
    def choose(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return plans[done] if done < len(plans) else None

    return choose


def ready(when, within=5, action="Longsword"):
    return {"ready": {"against": "Evoker", "when": when, "action": action, "within": within}}


# Scenes on the independent evoker and hobgoblin control fixtures. The first
# two are the committed samples' scripts; the rest vary the route, the range
# and the readied trigger.
SCENES = {
    "interrupt": (cl.INTERRUPT, cl.INTERRUPT_PLANS),
    "passing": (cl.PASSING, cl.PASSING_PLANS),
    "passing-wide": (cl.PASSING, [[ready("@move", 10)], [{"move": [20, 4, 0]}]]),
    "path": (cl.PASSING, [[ready("@move")], [{"path": [[5, 4, 0], [20, 4, 0]]}]]),
    "through": (cl.PASSING, [[ready("@move")], [{"move": [25, 0, 0]}]]),
    "retreat": (cl.INTERRUPT, [[ready("Magic Missile")], [{"move": [-20, 0, 0]}], [{}]]),
    "ray": (cl.INTERRUPT, [
        [ready("Ray of Frost")],
        [{"main": "Ray of Frost", "move": [5, 0, 0]}, {"main": "Quarterstaff", "move": [5, 0, 0]}],
        [{}],
    ]),
}
CAST = [{"main": "Magic Missile"}, {"main": "Quarterstaff"}, {}]
SCENES["missile"] = (cl.INTERRUPT, [[{}], CAST] * 4)
SCENES["missile-melee"] = (dict(cl.INTERRUPT, hob=[5, 0, 0]), [[{}], CAST] * 12)
# What a scene may reach that the kernel turn does not resolve yet.
OPEN = set()


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelInterrupt(unittest.TestCase):
    """Ready, movement, spell interruption and Concentration on the kernel turn."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def test_samples_come_from_kernel_events(self):
        for name in ("interrupt-7", "passing-0"):
            title = cl.SAMPLES[name][0]
            path = ROOT / "migration" / "combat_log" / f"{name}.trace.json"
            committed = json.loads(path.read_text(encoding="utf8"))
            plans = cl.INTERRUPT_PLANS if name.startswith("interrupt") else cl.PASSING_PLANS
            state = cl.control_state(committed["setup"])
            state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
            counts = collections.Counter()
            with self.native():
                trace, final, initial = cl.record(
                    state, planner(plans), setup=dict(committed["setup"]),
                    step=lambda s, p: bridge.turn(s, p, counts), retained=True)
                check = cl.replay(committed, cl.control_state(committed["setup"]), step=bridge.turn)
            with self.subTest(sample=name):
                self.assertFalse(check["diverged"], check)
                strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
                trace["initial_sha256"] = cl.digest(strip(initial))
                trace["final_sha256"] = cl.digest(strip(final))
                trace["provenance"] = committed["provenance"]
                self.assertIsNone(difference(committed, trace))
                command = f"python scripts/combat_log.py verify migration/combat_log/{name}.trace.json"
                rendered = cl.markdown(trace, title, command)
                self.assertEqual(rendered, (ROOT / "migration" / "combat_log" / f"{name}.md")
                                 .read_text(encoding="utf8"))
                self.assertGreater(counts["clock"], 0)
                self.assertGreater(counts["attack_roll"], 0)

    def test_scenes_replay_on_the_kernel(self):
        reached = collections.Counter()
        replayed = collections.Counter()
        for scene, (setup, plans) in SCENES.items():
            for seed in range(16):
                setup_seed = dict(setup, seed=seed)
                trace, _, _ = cl.record(cl.control_state(setup_seed), planner(plans),
                                        setup=setup_seed)
                with self.subTest(scene=scene, seed=seed), self.native():
                    try:
                        check = cl.replay(trace, cl.control_state(setup_seed), step=bridge.turn)
                    except bridge.Unsupported as exc:
                        self.assertIn(str(exc), OPEN)
                        reached[str(exc)] += 1
                        continue
                    self.assertFalse(check["diverged"], check)
                    replayed[scene] += 1
        # Every scene replays in full on some seeds; the rest stop only at a
        # named step the kernel does not resolve yet.
        for scene in SCENES:
            self.assertGreater(replayed[scene], 0, (scene, reached))

    def test_refused_declarations_spend_nothing(self):
        opening = cl.control_state(dict(cl.INTERRUPT, seed=3))
        opening["tape"], opening["cursor"] = [], 0
        held = copy.deepcopy(opening)
        held, _ = r.step(held, ready("Magic Missile"))
        held["cursor"] = 0
        cases = [
            (opening, {"ready": 5}),
            (opening, dict(ready("Magic Missile"), main="Longsword")),
            (opening, {"ready": {"against": "Nobody", "when": "Magic Missile", "action": "Longsword"}}),
            (opening, {"ready": {"against": "Hob", "when": "Magic Missile", "action": "Longsword"}}),
            (opening, ready("Fireball")),
            (opening, ready(5)),
            (opening, ready("Quarterstaff", action="Javelin")),
            (opening, ready("@move", -1)),
            (opening, ready("@move", True)),
            (opening, {"path": []}),
            (opening, {"move": [5, 0, 0], "path": [[5, 0, 0]]}),
            (opening, {"move": [True, 0, 0]}),
            (held, {"main": "Summon Monster I", "move": [5, 0, 0]}),
            (held, {"main": "Magic Missile", "move": [60, 0, 0]}),
            (held, {"main": "Magic Missile", "move": [20, 0, 0]}),
            (held, {"main": "Quarterstaff"}),
            (held, {"ready": {"against": "Hob", "when": "Longsword", "action": "Quarterstaff"}}),
        ]
        for state, plan in cases:
            expected = refusal(r.step, state, plan)
            with self.native():
                actual = refusal(bridge.turn, state, plan)
            with self.subTest(plan=plan):
                self.assertIsNotNone(expected[0])
                self.assertEqual(expected, actual)
                self.assertTrue(actual[1])


if __name__ == "__main__":
    unittest.main()
