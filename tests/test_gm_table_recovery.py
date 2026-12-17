"""Saved-turn and resource proofs can be used again without writes or new rolls."""

from copy import deepcopy
import unittest

from scripts import combat_log, encounter, initiative, roster
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_table_recovery import PAUSE_FORMAT, audit_resource_recovery, resume_paused_encounter

CONTEXT = {"universe": "Universe 2", "lane": "training-desk", "id": "demo-17"}
REVISION = "a" * 40


def evidence(key):
    return {"kind": "fixture", "url": "fixture:gm-recovery/" + key,
            "locator": key, "context": deepcopy(CONTEXT)}


def pause_request(state, driver="ordered_turns", pending=None):
    packet = {"schema": PAUSE_FORMAT, "context": deepcopy(CONTEXT), "encounter": "training-pit",
              "driver": driver, "engine_revision": REVISION, "state": state, "pending": pending,
              "banked_dice": [{"id": "roll-14", "dice": [[20, 13]], "source": "roll"}]}
    source = dict(evidence("pause"), sha256=evidence_digest(packet), encounter="training-pit")
    return {"context": deepcopy(CONTEXT), "packet": packet, "source": "pause",
            "sources": {"pause": source, "roll": evidence("roll"), "choice": evidence("choice")},
            "runtime_revision": REVISION}


def audit_request():
    return {"context": deepcopy(CONTEXT), "actor": "Test Fencer", "clock": "Road hours",
            "start": 0, "at": 12, "sources": {key: evidence(key) for key in (
                "opening", "rule", "coverage", "spend", "rest", "interrupt", "balance")},
            "coverage": {"clock": "Road hours", "start": 0, "through": 12, "source": "coverage"},
            "pools": {"ki": {"max": 9, "current": 7, "cadence": "day", "source": "opening",
                              "recovery": {"kind": "rest", "duration": 8, "source": "rule"}}},
            "events": [], "windows": []}


def operation(key, at, kind, amount, source="spend", **extra):
    return {"id": key, "pool": "ki", "clock": "Road hours", "at": at, "kind": kind,
            "amount": amount, "source": source, **extra}


def window(key="rest-1", start=1, end=10, **extra):
    return {"id": key, "clock": "Road hours", "pool": "ki", "start": start,
            "end": end, "source": "rest", **extra}


class PausedEncounter(unittest.TestCase):
    def setUp(self):
        self.opening = {
            "seed": 1701,
            "state": [
                {"name": "A", "hp": 29, "max_hp": 40, "nonlethal": 0, "ac": 17,
                 "defense_value": 12},
                {"name": "B", "hp": 34, "max_hp": 34, "nonlethal": 0, "ac": 18,
                 "defense_value": 11},
            ],
        }
        self.turns = [
            {"round_number": 1, "attacker": {"name": "A", "bab": 6}, "targets": ["B"]},
            {"round_number": 1, "attacker": {"name": "B", "bab": 5}, "targets": ["A"]},
        ]
        self.paused = encounter.resolve_encounter(
            self.opening | {"turns": self.turns[:1]}, python=True)

    def test_actual_ordered_result_can_continue_on_the_original_stream(self):
        request = pause_request(self.paused)
        original = deepcopy(request)
        report = resume_paused_encounter(request)
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["cursor"], 1)
        self.assertEqual(report["banked_dice"][0]["dice"], [[20, 13]])
        self.assertEqual(report["writes"], 0)
        self.assertEqual(report, resume_paused_encounter(request))
        self.assertEqual(request, original)

        continued = encounter.resolve_encounter(
            report["continuation"] | {"turns": self.turns[1:]}, python=True)
        uninterrupted = encounter.resolve_encounter(self.opening | {"turns": self.turns}, python=True)
        self.assertEqual(continued["events"], uninterrupted["events"][1:])
        self.assertEqual(continued["state"], uninterrupted["state"])

    def test_prepare_and_read_back_from_an_actual_ordered_result(self):
        prepared = resume_paused_encounter({
            "operation": "prepare", "context": CONTEXT, "encounter": "training-pit",
            "driver": "ordered_turns", "engine_revision": REVISION, "state": self.paused,
            "source": "runner", "sources": {"runner": evidence("runner")},
        })
        self.assertEqual(prepared["status"], "prepared")
        self.assertEqual(prepared["packet"]["state"], self.paused)
        self.assertEqual(prepared["packet"]["capture_source"]["url"], evidence("runner")["url"])
        self.assertTrue(prepared["requires_saved_source"])
        self.assertEqual(prepared["writes"], 0)
        self.assertNotIn("continuation", prepared)

        opened = {
            "operation": "resume", "context": CONTEXT, "packet": prepared["packet"],
            "runtime_revision": REVISION, "source": "saved",
            "sources": {"saved": dict(evidence("saved"), encounter="training-pit",
                                      sha256=prepared["packet_sha256"])},
        }
        recovered = resume_paused_encounter(opened)
        self.assertEqual(recovered["status"], "ready")
        self.assertEqual(recovered["continuation"]["state"], self.paused["state"])
        self.assertEqual(recovered["continuation"]["offset"], self.paused["offset"])
        opened["packet"]["state"]["seed"] += 1
        self.assertEqual(resume_paused_encounter(opened)["status"], "conflict")

    def test_prepare_keeps_the_exact_final_state_of_a_roster_run(self):
        state = combat_log.pit_state(combat_log.SAMPLE)
        final, log = roster.step(state, {})
        request = {
            "operation": "prepare", "context": CONTEXT, "encounter": "training-pit",
            "driver": "roster", "engine_revision": REVISION,
            "state": {"events": [log], "final": final}, "source": "runner",
            "sources": {"runner": evidence("runner")},
        }
        prepared = resume_paused_encounter(request)
        self.assertEqual(prepared["status"], "prepared")
        self.assertEqual(prepared["packet"]["state"], final)
        self.assertEqual(prepared["cursor"], final["index"])
        request["sources"]["runner"]["encounter"] = "other-pit"
        self.assertEqual(resume_paused_encounter(request)["status"], "invalid_request")

    def test_pending_interrupt_recovers_exact_choices_but_without_a_turn_to_run(self):
        pending = {"kind": "interrupt", "id": "ready-1", "at": 1, "actor": "B",
                   "source": "choice", "choices": ["commit", "pass"]}
        report = resume_paused_encounter(pause_request(self.paused, pending=pending))
        self.assertEqual(report["status"], "awaiting_decision")
        self.assertEqual(report["next_input"]["choice_ids"], ["commit", "pass"])
        self.assertEqual(report["paused_state"]["seed"], 1701)
        self.assertIsNone(report["continuation"])

    def test_changed_source_or_runtime_cannot_supply_a_continuation(self):
        request = pause_request(deepcopy(self.paused))
        request["packet"]["state"]["seed"] += 1
        self.assertEqual(resume_paused_encounter(request)["status"], "conflict")
        request = pause_request(deepcopy(self.paused))
        request["sources"]["pause"]["encounter"] = "other-pit"
        self.assertEqual(resume_paused_encounter(request)["status"], "conflict")
        request = pause_request(deepcopy(self.paused))
        request["runtime_revision"] = "b" * 40
        self.assertEqual(resume_paused_encounter(request)["status"], "unverified")
        request = pause_request(deepcopy(self.paused))
        request["sources"]["pause"]["context"]["lane"] = "wrong-lane"
        self.assertEqual(resume_paused_encounter(request)["status"], "invalid_request")

    def test_missing_digest_returns_computed_hash_without_resuming(self):
        request = pause_request(self.paused)
        request["sources"]["pause"].pop("sha256")
        result = resume_paused_encounter(request)
        self.assertEqual(result["status"], "unverified")
        self.assertEqual(result["packet_sha256"], evidence_digest(request["packet"]))
        self.assertNotIn("continuation", result)

    def test_roster_retains_ready_resources_and_cursor(self):
        state = combat_log.pit_state(combat_log.SAMPLE)
        order = [state["actors"][index]["id"] for index in state["order"]]
        timeline = initiative.start(order)
        actor, other = order
        initiative.begin(timeline)
        initiative.finish(timeline, "@move")
        state.update(timeline=timeline, held={
            actor: {"against": other, "when": "@move", "action": "Single"},
        }, tape=[[6, 3], [20, 13]], cursor=1, index=1)
        result = resume_paused_encounter(pause_request(state, driver="roster"))
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["next_input"]["actor"], roster.upcoming(state)[1])
        self.assertEqual(result["held_ready"][0]["action"], "Single")
        self.assertEqual(result["continuation"]["tape"], state["tape"])
        self.assertEqual(result["continuation"]["cursor"], 1)
        self.assertEqual(result["continuation"]["units"], state["units"])


class ResourceAudit(unittest.TestCase):
    def test_only_one_spend_and_only_one_eligible_rest_recovery(self):
        request = audit_request()
        spend = operation("debit-9", 1, "spend", 2)
        rest = window()
        request.update(events=[spend, deepcopy(spend)], windows=[rest, deepcopy(rest)])
        original = deepcopy(request)
        result = audit_resource_recovery(request)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["pools"]["ki"]["spent"], 2)
        self.assertEqual(result["pools"]["ki"]["recovered"], 4)
        self.assertEqual(result["pools"]["ki"]["balance"], 9)
        self.assertEqual(result["duplicate_ids"], ["debit-9", "rest-1"])
        self.assertEqual(result["writes"], 0)
        self.assertEqual(audit_resource_recovery(request), result)
        self.assertEqual(request, original)

    def test_interruption_restarts_rest_instead_of_combining_segments(self):
        request = audit_request()
        request["windows"] = [window(interruptions=[{"at": 8, "source": "interrupt"}])]
        result = audit_resource_recovery(request)
        self.assertEqual(result["pools"]["ki"]["balance"], 7)
        self.assertEqual(result["pools"]["ki"]["recovered"], 0)

    def test_passive_recovery_before_after_spend_and_at_cap(self):
        request = audit_request()
        request["pools"]["ki"]["current"] = 8
        request["pools"]["ki"]["recovery"] = {"kind": "passive", "period": 2, "amount": 1,
                                              "source": "rule"}
        request["events"] = [operation("debit-3", 5, "spend", 4)]
        request["windows"] = [window(start=0, end=12, interruptions=[{"at": 7, "source": "interrupt"}])]
        result = audit_resource_recovery(request)
        self.assertEqual(result["pools"]["ki"]["balance"], 8)
        self.assertEqual(result["pools"]["ki"]["spent"], 4)
        self.assertEqual(result["pools"]["ki"]["recovered"], 4)

    def test_coverage_and_unknown_anchor_remain_explicit(self):
        request = audit_request()
        request["coverage"] = None
        request["windows"] = [window()]
        self.assertEqual(audit_resource_recovery(request)["pools"]["ki"]["balance"], None)
        request = audit_request()
        request["pools"]["ki"]["current"] = None
        self.assertEqual(audit_resource_recovery(request)["status"], "partial")
        request["windows"] = [window()]
        result = audit_resource_recovery(request)
        self.assertEqual(result["pools"]["ki"]["balance"], 9)
        self.assertIsNone(result["pools"]["ki"]["recovered"])

    def test_same_tick_requires_evidence_order_and_overdraw_is_not_clipped(self):
        request = audit_request()
        request["events"] = [operation("large-spend", 4, "spend", 8)]
        result = audit_resource_recovery(request)
        self.assertEqual(result["status"], "partial")
        self.assertIn("exceeds", result["pools"]["ki"]["unknown_reason"])
        request["events"] = [operation("deduct", 4, "spend", 1),
                             operation("restore", 4, "recover", 1)]
        self.assertIn("order", audit_resource_recovery(request)["pools"]["ki"]["unknown_reason"])
        request["events"][1]["order"] = 1
        self.assertEqual(audit_resource_recovery(request)["pools"]["ki"]["balance"], 7)

    def test_same_tick_recovery_collision_and_duplicate_drift_are_refused(self):
        request = audit_request()
        request["windows"] = [window()]
        request["events"] = [operation("debit", 9, "spend", 1)]
        self.assertIn("unsettled tick", audit_resource_recovery(request)["pools"]["ki"]["unknown_reason"])
        request["events"].append(operation("debit", 9, "spend", 2))
        self.assertEqual(audit_resource_recovery(request)["status"], "invalid_request")

    def test_cross_clock_and_unsupported_encounter_cadences_fail_closed(self):
        request = audit_request()
        request["events"] = [operation("debit", 9, "spend", 1) | {"clock": "another clock"}]
        self.assertEqual(audit_resource_recovery(request)["status"], "invalid_request")
        request["events"] = []
        request["pools"]["ki"]["cadence"] = "round"
        self.assertEqual(audit_resource_recovery(request)["status"], "invalid_request")

    def test_earlier_same_lane_receipt_can_anchor_a_later_checkpoint(self):
        request = audit_request()
        opening = request["sources"]["opening"]["context"]
        opening["id"] = "demo-16"
        result = audit_resource_recovery(request)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["pools"]["ki"]["opening"]["source"]["context"]["id"], "demo-16")
        opening["lane"] = "another-lane"
        self.assertEqual(audit_resource_recovery(request)["status"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
