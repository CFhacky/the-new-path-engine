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
        cases = [
            (state, {"move": [5, 0, 0]}, "declaration move"),
            (dict(state, zones=[]), {}, "state key zones"),
            ({k: v for k, v in state.items() if k not in ("tape", "cursor")}, {},
             "dice without a retained tape"),
        ]
        # An independent control fixture outside the slice: the evoker roster.
        evoker = cl.control_state(dict(seed=7))
        evoker["tape"], evoker["cursor"] = [], 0
        cases.append((evoker, {}, ""))
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))
        # The Python resolver refuses the move; the kernel does not pretend to.
        self.assertEqual(refusal(r.step, state, {"move": [5, 0, 0]})[0], "unavailable movement")


if __name__ == "__main__":
    unittest.main()
