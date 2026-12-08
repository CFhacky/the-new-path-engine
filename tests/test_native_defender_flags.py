"""Defender flags and a carried stance on the kernel turn.

``fused_round.Defender`` carries all_out, is_mob, no_head, no_neck, no_brain
and leader_down, and the stance price of ``declare_stance`` (stance and
stance_defense_delta, already folded into defense_value). The kernel turn
accepts them as booleans / a stance name and an integer delta, and each
duel variant here replays turn by turn against ``roster.step`` on the same
retained dice: events, dice, costs, next state and cursor.
"""

import collections
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "migration"), str(ROOT)]
import combat_log as cl, fused_round as f, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import SEEDS, defender_skips, drive, dumps, taped  # noqa: E402

LIMIT = 30


def flagged(**native):
    """Every duel unit carries the given native fields."""
    def variant(s):
        for k in range(2):
            s["units"][k]["native"].update(copy.deepcopy(native))
    return variant


def stance(name, k=1):
    """Unit ``k`` opens with the stance ``declare_stance`` would leave on it."""
    def variant(s):
        d = f.Defender(**s["units"][k]["native"])
        d.declare_stance(name)
        s["units"][k]["native"].update(
            stance=d.stance, stance_defense_delta=d.stance_defense_delta,
            defense_value=d.defense_value, all_out=d.all_out)
    return variant


def frail(s):
    # Low HP so the critical table (where the anatomy flags act) comes up often.
    for k in range(2):
        s["units"][k]["native"].update(hp=6, max_hp=6)


VARIANTS = {
    "all-out": flagged(all_out=True),
    "stance-all-out": stance("All-Out"),
    "stance-defensive": stance("Defensive"),
    "stance-aggressive": stance("Aggressive"),
    "no-head-neck": lambda s: (frail(s), flagged(no_head=True, no_neck=True)(s)),
    "no-brain": lambda s: (frail(s), flagged(no_brain=True)(s)),
    "stunned": defender_skips,
    "mob": flagged(is_mob=True, mob_count=9, mob_starting_count=20, leader_down=True),
}


def opening(variant, seed, trace_choices=False):
    state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices))
    VARIANTS[variant](state)
    return taped(state, lambda s, done: {}, LIMIT)


def strikes(log):
    return [e for e in log["events"] if "attacker" in e]


def tables(log):
    for e in log["events"]:
        if "crit_table" in e:
            yield e["crit_table"]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelDefenderFlags(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.fights = {}
        cls.counts = collections.Counter()

    def parity(self, state):
        choose = lambda s, done: {}  # noqa: E731
        reference = drive(r.step, copy.deepcopy(state), choose, LIMIT)
        with bridge.native(self.exe, "replay"):
            played = drive(lambda s, p: bridge.turn(s, p, self.counts), copy.deepcopy(state), choose, LIMIT)
        self.assertEqual(len(reference), len(played))
        for (a, la), (b, lb) in zip(reference, played):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(played[-1][0]["cursor"], len(state["tape"]))
        return played

    def run_variant(self, variant, seeds=SEEDS):
        out = []
        for seed in seeds:
            for trace_choices in (False, True):
                with self.subTest(variant=variant, seed=seed, trace_choices=trace_choices):
                    state = opening(variant, seed, trace_choices)
                    out.append((state, self.parity(state)))
        self.assertTrue(out)
        return out

    def test_all_out_defender(self):
        # The opening All-Out closes the gate until the unit's own turn begins.
        for variant in ("all-out", "stance-all-out"):
            fights = self.run_variant(variant)
            notes = [e.get("defense_note", "") for _, fight in fights for _, log in fight for e in strikes(log)]
            self.assertTrue(any("All-Out this round" in n for n in notes), variant)
            for _, fight in fights:
                for s, _ in fight:
                    for k in range(2):
                        if s["units"][k]["native"]["own_turns_completed"] or s["units"][k]["native"]["own_turn_active"]:
                            self.assertIs(s["units"][k]["native"]["all_out"], False)
                            self.assertIsNone(s["units"][k]["native"]["stance"])

    def test_stunned_all_out_is_transient(self):
        # A skipped defender is All-Out for the strike only (abilities.Turn
        # profile): the saved native all_out stays false.
        fights = self.run_variant("stunned")
        # Unit 1 skips every turn, so every strike is unit 0's on it.
        notes = [e["defense_note"] for _, fight in fights for _, log in fight for e in strikes(log)
                 if "defense_note" in e and not e["confirmed_crit"]]
        self.assertTrue(notes)
        self.assertTrue(all("All-Out this round" in n for n in notes), notes)
        for _, fight in fights:
            for s, _ in fight:
                self.assertIs(s["units"][1]["native"]["all_out"], False)

    def test_carried_stance_is_unwound(self):
        for name in ("Defensive", "Aggressive"):
            variant = "stance-" + name.lower()
            delta = f.STANCES[name]["defense_delta"]
            fights = self.run_variant(variant)
            for opening_state, fight in fights:
                start = opening_state["units"][1]["native"]
                self.assertEqual((start["stance"], start["stance_defense_delta"]), (name, delta))
                # After unit 1's own turn begins the price is gone.
                for s, _ in fight:
                    native = s["units"][1]["native"]
                    if native["own_turns_completed"] or native["own_turn_active"]:
                        self.assertEqual(native["stance_defense_delta"], 0)
                        self.assertEqual(native["defense_value"], start["defense_value"] - delta)

    def test_absent_anatomy_rerolls_location(self):
        fights = self.run_variant("no-head-neck")
        drawn = [t for _, fight in fights for _, log in fight for t in tables(log)]
        self.assertTrue(drawn)
        self.assertFalse(any(t["location"] in ("Head", "Neck") for t in drawn))
        self.assertTrue(any(len(t["location_rolls_d10"]) > 1 for t in drawn))
        self.assertGreater(self.counts["location"], 0)

    def test_no_brain_voids_head_result(self):
        # Seeds 21 and 61 draw a head Critical of severity 5 and 6.
        fights = self.run_variant("no-brain", [*SEEDS, 21, 61])
        drawn = [t for _, fight in fights for _, log in fight for t in tables(log)]
        self.assertTrue(any(t["location"] == "Head" and t["consequence"]["effect"] == "none" for t in drawn))
        for t in drawn:
            if t["location"] == "Head" and t["severity_total"] in (5, 6):
                self.assertEqual(t["consequence"]["effect"], "none")

    def test_mob_flags_are_carried(self):
        # roster.step never calls fused_round.check_morale: is_mob and
        # leader_down ride along unchanged (no morale test in the turn).
        fights = self.run_variant("mob")
        for _, fight in fights:
            for s, log in fight:
                self.assertNotIn("morale", json.dumps(log["events"]))
                for k in range(2):
                    native = s["units"][k]["native"]
                    self.assertEqual((native["is_mob"], native["leader_down"], native["mob_count"]),
                                     (True, True, 9))

    def test_malformed_flags_stay_unsupported(self):
        state = opening("all-out", 0)
        cases = [
            (dict(all_out=1), "defender all_out"),
            (dict(no_brain="yes"), "defender no_brain"),
            (dict(is_mob=None), "defender is_mob"),
            (dict(stance=3), "stance"),
            (dict(stance_defense_delta=1.5), "stance"),
        ]
        with bridge.native(self.exe, "replay"):
            for fields, why in cases:
                s = copy.deepcopy(state)
                s["units"][1]["native"].update(fields)
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(s, {})
                self.assertIn(why, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
