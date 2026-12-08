"""Designated Dodge, adjudicated flanking and labelled Dodge overrides on the kernel turn.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical. Declarations
the reference refuses are refused the same way and spend nothing.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, lost_turn, opening, refusal  # noqa: E402

DODGE = {"name": "Dodge", "status": "pass", "sha256": "ab" * 32}
OVERRIDE = {"value": 0, "label": "test: no Dodge"}


def duel(seed, change=None, plans=(), trace_choices=True):
    """A duel opening changed by ``change``, with the dice of its fight under ``plans``."""
    state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices))
    if change:
        change(state)
    sim, dice, plans = copy.deepcopy(state), [], list(plans)
    while sim["winner"] is None:
        sim, log = r.step(sim, plans.pop(0) if plans else {})
        dice += log["dice"]
    state["tape"], state["cursor"] = [list(f) for f in dice], 0
    return state


def actor(state):
    return state["order"][state["index"] % len(state["order"])]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelDodge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def fights(self, state, plans=()):
        """Both resolvers to the end: the reference's logs."""
        a, b, logs = copy.deepcopy(state), copy.deepcopy(state), []
        plans = list(plans)
        with bridge.native(self.exe, "replay"):
            while a["winner"] is None:
                plan = plans.pop(0) if plans else {}
                a, la = r.step(a, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a), dumps(b))
                logs.append(la)
        self.assertEqual(b["cursor"], len(state["tape"]))
        return logs

    def test_refused_designations_spend_nothing(self):
        state = opening(0)
        me = state["actors"][actor(state)]["id"]
        other = state["actors"][1 - actor(state)]["id"]
        plans = [({"dodge_target": "Nobody"}, "unknown designated opponent"),
                 ({"dodge_target": 5}, "unknown designated opponent"),
                 ({"flanking": [other]}, "unknown designated opponent"),
                 ({"flanking": me}, "unavailable designated opponent"),
                 ({"dodge_target": me}, "unavailable designated opponent"),
                 ({"dodge_target": other}, "requires qualified Dodge")]
        for plan, reason in plans:
            expected = refusal(r.step, state, plan)
            with bridge.native(self.exe, "replay"):
                actual = refusal(bridge.turn, state, plan)
            self.assertEqual(expected, (reason, True), plan)
            self.assertEqual(actual, expected, plan)

    def test_lost_turn_ignores_designations(self):
        state = lost_turn(opening(0, trace_choices=True))
        for plan in ({"dodge_target": "Nobody"}, {"flanking": 5}):
            a = r.step(copy.deepcopy(state), plan)
            with bridge.native(self.exe, "replay"):
                b = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(a), dumps(b), plan)

    def test_designated_dodge(self):
        def qualified(state):
            for sheet in state["sheets"]:
                sheet["feat_checks"] = [dict(DODGE)]

        designated = 0
        for seed in range(6):
            for source in ("ab" * 32, ""):
                with self.subTest(seed=seed, source=source):
                    probe = cl.duel_state(dict(seed=seed))
                    other = probe["actors"][1 - probe["order"][0]]["id"]
                    plans = [{"dodge_target": other}]

                    def change(state):
                        qualified(state)
                        for sheet in state["sheets"]:
                            sheet["feat_checks"][0]["sha256"] = source

                    logs = self.fights(duel(seed, change, plans), plans)
                    self.assertIn({"actor": probe["order"][0], "dodge_target": other, "source": source},
                                  logs[0]["events"])
                    designated += '"designated_dodge": 1' in json.dumps(logs)
        self.assertGreater(designated, 0)

    def test_feat_receipt_without_a_hash(self):
        state = opening(0)
        for sheet in state["sheets"]:
            sheet["feat_checks"] = [{"name": "Dodge", "status": "pass"}]
        other = state["actors"][1 - actor(state)]["id"]
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, {"dodge_target": other})
        self.assertEqual(str(caught.exception), "feat receipt without a hash")

    def test_adjudicated_flank(self):
        def cunning(state):
            for sheet in state["sheets"]:
                sheet["card"].update(warblade_features=["Battle Cunning"], attributes={"int": 16})

        flanked = 0
        for seed in range(8):
            with self.subTest(seed=seed):
                probe = cl.duel_state(dict(seed=seed))
                first = probe["order"][0]
                other = probe["actors"][1 - first]["id"]
                plans = [{"flanking": other}]
                logs = self.fights(duel(seed, cunning, plans), plans)
                self.assertIn({"actor": first, "adjudicated_flank": other}, logs[0]["events"])
                # Battle Cunning on the declarer's strikes this turn only.
                strikes = [e for e in logs[0]["events"] if e.get("battle_cunning")]
                flanked += bool(strikes)
                self.assertTrue(all(e["battle_cunning"] == 3 for e in strikes))
                later = [e for log in logs[1:] for e in log["events"] if e.get("battle_cunning")]
                self.assertFalse(later)
        self.assertGreater(flanked, 0)

    def test_labelled_dodge_override(self):
        def override(state):
            for k in (0, 1):
                state["actors"][k]["dodge_override"] = dict(OVERRIDE)
                state["units"][k]["dodge_override"] = dict(OVERRIDE)

        shown = 0
        for seed in range(8):
            with self.subTest(seed=seed):
                state = duel(seed, override)
                logs = self.fights(state)
                options = [e["defense_options"] for log in logs for e in log["events"] if "defense_options" in e]
                for o in options:
                    self.assertEqual(list(o), ["dodge", "parry", "prior_parries", "dodge_basis"])
                    self.assertEqual(o["dodge_basis"], "fixture override: test: no Dodge")
                # The rendered log prints the basis last, as the reference does.
                with bridge.native(self.exe, "replay"):
                    trace, _, _ = cl.record(copy.deepcopy(state), cl.duel_planner, setup=dict(seed=seed),
                                            step=bridge.turn, retained=True)
                text = cl.markdown(trace, "override", "test")
                shown += "'prior_parries': 0, 'dodge_basis': 'fixture override: test: no Dodge'}" in text
        self.assertGreater(shown, 0)

    def test_bad_override_and_sheet_key(self):
        state = opening(0)
        bad = copy.deepcopy(state)
        bad["units"][0]["dodge_override"] = {"value": -1, "label": "x"}
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(bad, {})
        self.assertEqual(str(caught.exception), "dodge override")
        # The roster's sheet path is carried unchanged; no turn reads it.
        for k in (0, 1):
            state["actors"][k]["sheet"] = "hobgoblin-warrior.json"
        self.fights(state)


if __name__ == "__main__":
    unittest.main()
