"""Sustained spells (actor ``sustain``, unit ``ongoing``) on the kernel turn.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical (the cast's
spell resistance roll, the queued rounds, their resumption at the caster's
turn start, out-of-range rounds that still bind and spend a round).
Declarations the reference refuses are refused the same way and spend
nothing, and malformed sustain or ongoing records stay unsupported.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import event_trace, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal  # noqa: E402
from test_roster import setup  # noqa: E402

PASS = {"main": "pass"}


def sustained(**spec):
    """test_scene.test_sustained's opening, with the pulse sustained by ``spec``."""
    s = setup()
    base = dict(rounds=2, range=10, cl=20, effects=[dict(op="energy", target="other", kind="force", value=4)])
    base.update(spec)
    s["actors"][0]["sustain"] = {"pulse": {k: v for k, v in base.items() if v is not None}}
    return s


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSustain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def replay(self, start, plans):
        """Python steps ``plans`` from ``start``; the kernel replays them on its dice."""
        python, dice = copy.deepcopy(start), []
        for plan in plans:
            python, log = r.step(python, plan)
            dice += log["dice"]
        taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
        native, kernel_logs = copy.deepcopy(taped), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                native, log = bridge.turn(native, plan)
                kernel_logs.append(log)
        reference, reference_logs, states = copy.deepcopy(taped), [], []
        for plan in plans:
            reference, log = r.step(reference, plan)
            reference_logs.append(log)
            states.append(reference)
        self.assertEqual(dumps(reference_logs), dumps(kernel_logs))
        self.assertEqual(dumps(reference), dumps(native))
        # Key order too: the bridge restores roster's insertion order.
        self.assertEqual(json.dumps(reference), json.dumps(native))
        return reference_logs, states

    def events(self, logs, key):
        return [e for log in logs for e in log["events"] if key in e]

    def test_sustained_scene(self):
        logs, states = self.replay(sustained(), [{"main": "pulse"}, PASS, PASS, PASS])
        self.assertEqual(len(logs[0]["dice"]), 1)
        end = states[-1]
        self.assertEqual(end["units"][2]["native"]["hp"], 29)
        self.assertEqual(end["units"][0]["left"]["daily"], 1)
        self.assertFalse(logs[-1]["dice"])
        self.assertNotIn("ongoing", end["units"][0])
        self.assertEqual(len(self.events(logs, "ongoing")), 1)
        self.assertEqual(self.events(logs, "spell")[0]["spell"], "pulse")

    def test_three_rounds_requeue(self):
        plans = [{"main": "pulse"}] + [PASS] * 6
        logs, states = self.replay(sustained(rounds=3), plans)
        self.assertEqual(len(self.events(logs, "ongoing")), 2)
        self.assertEqual(states[3]["units"][0]["ongoing"], [dict(name="pulse", target=2, left=1)])
        self.assertNotIn("ongoing", states[-1]["units"][0])

    def test_failed_spell_resistance(self):
        s = sustained(cl=0)
        s["sheets"][2]["card"]["sr"] = 50
        logs, states = self.replay(s, [{"main": "pulse"}, PASS, PASS, PASS])
        self.assertEqual(len(self.events(logs, "spell")), 1)
        self.assertFalse(self.events(logs, "ongoing"))
        self.assertEqual(states[0]["units"][2]["native"]["hp"], 40)
        self.assertEqual(states[0]["units"][0]["left"]["daily"], 1)
        self.assertNotIn("ongoing", states[0]["units"][0])

    def test_sovereignty_rolls_twice(self):
        s = sustained()
        s["units"][0]["mods"].append(dict(stat="sovereignty", value=1, group="test", until="encounter", expiry=0))
        logs, _ = self.replay(s, [{"main": "pulse"}, PASS, PASS, PASS])
        self.assertEqual(len(logs[0]["dice"]), 2)

    def test_without_caster_level(self):
        logs, _ = self.replay(sustained(cl=None), [{"main": "pulse"}, PASS, PASS, PASS])
        self.assertFalse(logs[0]["dice"])
        self.assertFalse(self.events(logs, "spell"))
        self.assertEqual(len(self.events(logs, "ongoing")), 1)

    def test_out_of_range_round_binds_and_spends(self):
        s = sustained(rounds=3)
        order = s["order"]
        plans = []
        for k in order:
            plans.append({"main": "pulse"} if k == 0 else ({"move": [0, 0, 20]} if k == 2 else PASS))
        plans += [PASS] * len(order)
        logs, states = self.replay(s, plans)
        self.assertFalse(self.events(logs, "ongoing"))
        end = states[-1]
        self.assertIn(s["actors"][2]["id"], end["units"][0]["dreams"])
        self.assertIn(s["actors"][0]["id"], end["units"][2]["dreams"])
        self.assertEqual(end["units"][0]["ongoing"], [dict(name="pulse", target=2, left=1)])

    def test_sustain_range_refused(self):
        s = sustained(range=4)
        s["tape"], s["cursor"] = [], 0
        with bridge.native(self.exe, "replay"):
            kernel_reason, untouched = refusal(bridge.turn, copy.deepcopy(s), {"main": "pulse"})
        reference_reason, _ = refusal(r.step, copy.deepcopy(s), {"main": "pulse"})
        self.assertEqual(kernel_reason, reference_reason)
        self.assertIn("sustain range", kernel_reason)
        self.assertTrue(untouched)

    def test_sustain_range_before_terrain(self):
        # roster.Turn.eligible checks the sustain range before requires_ground.
        for reach, reason in ((4, "sustain range"), (10, "terrain")):
            s = sustained(range=reach)
            s["actors"][0]["requires_ground"] = {"pulse": "stone"}
            s["tape"], s["cursor"] = [], 0
            with bridge.native(self.exe, "replay"):
                kernel_reason, untouched = refusal(bridge.turn, copy.deepcopy(s), {"main": "pulse"})
            reference_reason, _ = refusal(r.step, copy.deepcopy(s), {"main": "pulse"})
            with self.subTest(reach=reach):
                self.assertEqual(kernel_reason, reference_reason)
                self.assertIn(reason, kernel_reason)
                self.assertTrue(untouched)

    def test_sustain_range_traced(self):
        s = sustained(range=4)
        s["trace_choices"] = True
        python, plog = r.step(copy.deepcopy(s), {})
        s["tape"], s["cursor"] = [list(d) for d in plog["dice"]], 0
        with bridge.native(self.exe, "replay"):
            native, klog = bridge.turn(copy.deepcopy(s), {})
        reference, rlog = r.step(copy.deepcopy(s), {})
        self.assertEqual(dumps(rlog), dumps(klog))
        self.assertEqual(dumps(reference), dumps(native))
        self.assertIn("sustain range", dumps(klog))

    def test_malformed_records_are_unsupported(self):
        cases = {
            "sustain record": [
                lambda s: s["actors"][0]["sustain"]["pulse"].update(rounds=0),
                lambda s: s["actors"][0]["sustain"]["pulse"].update(range=-1),
                lambda s: s["actors"][0]["sustain"]["pulse"].update(rounds=True),
                lambda s: s["actors"][0]["sustain"]["pulse"].update(cl="x"),
                lambda s: s["actors"][0]["sustain"]["pulse"].pop("effects"),
                lambda s: s["actors"][0].update(sustain={"nonesuch": s["actors"][0]["sustain"]["pulse"]}),
                lambda s: s["actors"][0].update(sustain=[]),
            ],
            "ongoing record": [
                lambda s: s["units"][0].update(ongoing=[dict(name="pulse", target=2, left=0)]),
                lambda s: s["units"][0].update(ongoing=[dict(name="pulse", target=9, left=1)]),
                lambda s: s["units"][0].update(ongoing=[dict(name="other", target=2, left=1)]),
                lambda s: s["units"][0].update(ongoing=[dict(name="pulse", target=2)]),
                lambda s: s["units"][1].update(ongoing=[dict(name="pulse", target=2, left=1)]),
                lambda s: s["units"][0].update(ongoing={}),
            ],
            "effect on pulse": [
                lambda s: s["actors"][0]["sustain"]["pulse"].update(effects=[1]),
            ],
        }
        with bridge.native(self.exe, "replay"):
            for reason, changes in cases.items():
                for change in changes:
                    s = sustained()
                    s["tape"], s["cursor"] = [], 0
                    change(s)
                    with self.subTest(reason=reason, case=dumps(s["actors"][0].get("sustain"))):
                        with self.assertRaises(bridge.Unsupported) as caught:
                            bridge.turn(s, {"main": "pulse"})
                        self.assertIn(reason, str(caught.exception))

    def test_sustain_bounds_follow_sheets_integer(self):
        # roster.start reads rounds, range and cl with sheets.integer (high
        # bound 100000): above it the reference refuses the state, so the
        # kernel must not run it.
        for field, value in (("rounds", 200000), ("range", 150000), ("cl", 100001)):
            s = sustained(**{field: value})
            s["tape"], s["cursor"] = [], 0
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    r.step(copy.deepcopy(s), {"main": "pulse"})
                with bridge.native(self.exe, "replay"):
                    with self.assertRaises(bridge.Unsupported) as caught:
                        bridge.turn(copy.deepcopy(s), {"main": "pulse"})
                self.assertIn("sustain record", str(caught.exception))
        # The bound itself is still in the slice.
        self.replay(sustained(rounds=100000, range=100000, cl=100000), [{"main": "pulse"}, PASS, PASS, PASS])

    def traced(self, s, plan):
        """One turn traced on the reference and on the kernel (same dice)."""
        with event_trace.capture() as python:
            _, log = r.step(copy.deepcopy(s), plan)
        taped = dict(copy.deepcopy(s), tape=[list(d) for d in log["dice"]], cursor=0)
        with event_trace.capture() as reference:
            after, rlog = r.step(copy.deepcopy(taped), plan)
        with bridge.native(self.exe, "replay"), event_trace.capture() as native:
            kafter, klog = bridge.turn(copy.deepcopy(taped), plan)
        self.assertEqual(json.dumps(after), json.dumps(kafter))
        self.assertEqual([c["kind"] for c in reference["checkpoints"]],
                         [c["kind"] for c in native["checkpoints"]])
        for ref, nat in zip(reference["checkpoints"], native["checkpoints"]):
            self.assertEqual(json.dumps(ref["state"]), json.dumps(nat["state"]))
        return after, rlog

    def test_ongoing_key_order_kept_when_start_effects_do_not_run(self):
        # An absent caster returns before roster.Turn.start_effects, so its
        # ongoing key keeps its place; a present one keeps it until then.
        s = sustained(rounds=3)
        unit = s["units"][0]
        s["units"][0] = dict(ongoing=[dict(name="pulse", target=2, left=2)], **unit)
        self.assertNotEqual(list(s["units"][0])[-1], "ongoing")
        absent = copy.deepcopy(s)
        absent["actors"][0]["arrival"] = 5
        after, log = self.traced(absent, {})
        self.assertTrue(log.get("absent"))
        self.assertEqual(list(after["units"][0])[0], "ongoing")
        after, log = self.traced(s, PASS)
        self.assertFalse(log.get("absent"))
        self.assertEqual(list(after["units"][0])[-1], "ongoing")

    def test_solid_or_barrier_line_suppresses_ongoing_round(self):
        # roster's sustained round needs terrain.clear(..., {"solid",
        # "barrier"}) from the caster to the target; other tags do not block.
        # The zone rises after the cast (start=2) between the caster at the
        # origin and the target at [0, 0, 5].
        plans = [{"main": "pulse"}, PASS, PASS, PASS]
        for tag in ("solid", "barrier", "rough"):
            with self.subTest(tag=tag):
                s = sustained()
                s["zones"] = [dict(min=[-1, -1, 2], max=[1, 1, 3], tags=[tag], start=2)]
                logs, _ = self.replay(s, plans)
                self.assertEqual(len(self.events(logs, "spell")), 1)
                self.assertEqual(len(self.events(logs, "ongoing")), 1 if tag == "rough" else 0)

    def test_carried_ongoing_resumes(self):
        s = sustained(rounds=3)
        s["units"][0]["ongoing"] = [dict(name="pulse", target=2, left=2)]
        logs, states = self.replay(s, [PASS] * 6)
        self.assertEqual(len(self.events(logs, "ongoing")), 2)


if __name__ == "__main__":
    unittest.main()
