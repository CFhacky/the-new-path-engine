"""Refusals of the kernel turn that the reference resolves, now resolved.

Three kernel refusals were rules ``roster.step`` already settles:

- a rule whose ``provokes`` names no provoking row of the action table: the
  reference refuses the declaration with "unverified provoking action" and
  spends nothing (roster.Turn.provoke_threats). The kernel stopped with
  ``Unsupported("provoking action ...")``; it now refuses the same way.
- a declared target on another plane, pinpointed by a fix: the reference
  binds it and logs the distance as ``math.inf`` (roster.Turn.distance), then
  runs the turn. The kernel stopped with ``Unsupported("infinite distance in
  event")``; it now logs the same event and runs the same turn.

- a typed strike whose damage roll is negative (1d4-3 acid rolling -2): the
  reference lands 0 (fused_round.typed_damage, ``max(0, raw - resistance)``).
  The kernel turn rejected the declaration with "invalid typed damage", so a
  fighter with only that attack stopped the fight with "every declaration
  was rejected"; it now lands the same 0.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs, states and refusals must be identical.
"""

import copy
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import kernel_bridge as bridge, roster as r, skill_check  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_plane import banishment  # noqa: E402
from test_native_turn import at_cast, dumps, refusal, retained, turns  # noqa: E402

# Rows of the action table that do not provoke, and a name that is no row.
NOT_PROVOKING = ["load a crossbow", "aid another", "sunder an object (attack)", "attack (melee)", "5-foot step"]
# The banisher's own actions against a target on another plane.
STRIKE = dict(time="main", effects=[dict(op="energy", target="other", kind="force", value=3)])
RANGED = dict(time="main", effects=[dict(op="energy", target="other", kind="force", value=3, max_range=30)])

# A typed strike that can roll below zero.
NICK = dict(time="main", effects=[dict(op="profile", accuracy=30, dice="1d4", bonus=-3, damage_kind="acid")])

def apart(extra=None):
    """The banisher to act, Arik sent to the abyss and pinpointed there by a fix."""
    state = banishment(dict({"Force Tap": STRIKE, "Force Dart": RANGED}, **(extra or {})))
    state = retained(state, [{"target": "arik", "main": "Dark Prince Mass Teleport"}, {}])
    for plan in ({"target": "arik", "main": "Dark Prince Mass Teleport"}, {}):
        state, _ = r.step(state, plan)
    state.pop("tape"), state.pop("cursor")
    state["fixes"] = {"banisher": {"arik": list(state["actors"][1]["position"])}}
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelRefusalPorts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = retained(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return native

    def test_an_unverified_provoking_action_is_refused_as_the_reference_refuses_it(self):
        table = skill_check.ACTIONS_TABLE
        for name in NOT_PROVOKING:
            self.assertFalse(isinstance(table.get(name), dict) and table[name]["provokes_aoo"] is True, name)
            state = at_cast(7)
            state["sheets"][0]["rules"]["Magic Missile"]["provokes"] = name
            with self.subTest(provokes=name):
                expected = refusal(r.step, copy.deepcopy(state), {"main": "Magic Missile"})
                with bridge.native(self.exe, "replay"):
                    actual = refusal(bridge.turn, copy.deepcopy(state), {"main": "Magic Missile"})
                self.assertEqual(expected, ("unverified provoking action", True))
                self.assertEqual(actual, expected)

    def test_a_varies_row_provokes_only_with_an_exemption_the_actor_lacks(self):
        # "varies" rows provoke as a conditional action (a rule that names an
        # opportunity exemption); without one the reference refuses.
        row = "grapple foe (grab, grapple, damage, or pin)"
        self.assertEqual(skill_check.ACTIONS_TABLE[row]["provokes_aoo"], "varies")
        state = at_cast(7)
        state["sheets"][0]["rules"]["Magic Missile"]["provokes"] = row
        expected = refusal(r.step, copy.deepcopy(state), {"main": "Magic Missile"})
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, copy.deepcopy(state), {"main": "Magic Missile"})
        self.assertEqual(expected, ("unverified provoking action", True))
        self.assertEqual(actual, expected)

    def test_an_empty_provoking_name_provokes_nothing(self):
        # `if reason:` in roster.Turn.before_action: the cast goes ahead with
        # no opportunity, exactly as a rule with no "provokes" at all.
        state = at_cast(7)
        state.pop("tape"), state.pop("cursor")
        plain = copy.deepcopy(state)
        plain["sheets"][0]["rules"]["Magic Missile"].pop("provokes")
        state["sheets"][0]["rules"]["Magic Missile"]["provokes"] = ""
        out = self.parity(state, [{"main": "Magic Missile"}])
        self.assertEqual(dumps(out[0][1]), dumps(self.parity(plain, [{"main": "Magic Missile"}])[0][1]))
        self.assertTrue(any(e.get("ability") == "Magic Missile" or "Magic Missile" in dumps(e) for e in out[0][1]["events"]))

    def test_the_action_table_citation_is_no_provoking_row(self):
        # skill_check.ACTIONS_TABLE["_source"] is a string: the reference
        # stops with a TypeError, so the kernel refuses to resolve the turn.
        self.assertIsInstance(skill_check.ACTIONS_TABLE["_source"], str)
        self.assertEqual([k for k, v in skill_check.ACTIONS_TABLE.items() if not isinstance(v, dict)], ["_source"])
        state = at_cast(7)
        state["sheets"][0]["rules"]["Magic Missile"]["provokes"] = "_source"
        with self.assertRaises(TypeError):
            r.step(copy.deepcopy(state), {"main": "Magic Missile"})
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as stopped:
            bridge.turn(copy.deepcopy(state), {"main": "Magic Missile"})
        self.assertIn("provoking action without a table row", str(stopped.exception))

    def test_a_pinpointed_target_on_another_plane_is_bound_at_infinite_distance(self):
        cases = [
            [{"target": "arik", "main": "pass"}],
            [{"target": "arik", "main": "Force Tap"}],
            [{"target": "arik", "main": "Force Tap"}, {}, {"target": "arik", "main": "Force Tap"}],
        ]
        logged = 0
        for plans in cases:
            with self.subTest(plans=plans):
                out = self.parity(apart(), plans)
                bound = [e for _, log in out for e in log["events"] if e.get("target_id") == "arik"]
                self.assertTrue(bound)
                self.assertEqual({e["distance"] for e in bound}, {math.inf})
                logged += len(bound)
        self.assertEqual(logged, 4)

    def test_a_typed_strike_that_rolls_negative_damage_lands_nothing(self):
        packets = []
        for seed in range(12):
            with self.subTest(seed=seed):
                state = banishment({"Acid Nick": NICK})
                state["seed"] = seed
                out = self.parity(state, [{"target": "arik", "main": "Acid Nick"}])
                packets += [e["base_packet"] for _, log in out for e in log["events"] if "base_packet" in e]
        negative = [p for p in packets if p["raw"] < 0]
        self.assertTrue(negative)
        self.assertEqual({p["applied"] for p in negative}, {0})

    def test_declarations_the_reference_refuses_across_planes_are_refused_the_same(self):
        # Out of range at an infinite distance; without the fix the target
        # is not available at all;
        state = apart()
        # the automatic main action is a transit that crosses no boundary.
        for plan in ({"target": "arik", "main": "Force Dart"}, {"target": "arik"}):
            with self.subTest(plan=plan):
                expected = refusal(r.step, copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    actual = refusal(bridge.turn, copy.deepcopy(state), plan)
                self.assertIsNotNone(expected[0])
                self.assertEqual(actual, expected)
        unseen = apart()
        unseen.pop("fixes")
        expected = refusal(r.step, copy.deepcopy(unseen), {"target": "arik"})
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, copy.deepcopy(unseen), {"target": "arik"})
        self.assertEqual(expected, ("target unavailable", True))
        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
