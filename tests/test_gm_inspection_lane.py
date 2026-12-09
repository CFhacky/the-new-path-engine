import copy
import json
import unittest
from pathlib import Path

from scripts.gm_inspection_lane import (
    attest_lane_inputs, inspect_deferred_check_queue, inspect_interrupted_handoff, inspect_multi_lane_resume,
    preview_debrief_delivery, resolve_live_resume_context,
)
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_workflow_sources import PAGES, notion, read_workflow_sources


CONTEXT = {"universe": "Universe 2", "lane": "Arik–Span", "id": "S180"}
CLOCK = "Span hour"


def ref(name, context=CONTEXT):
    return {"kind": "fixture", "url": f"fixture:{name}", "locator": name, "context": context}


def span_readbacks():
    card = notion("a" * 32)
    event = notion("b" * 32)
    ruling = notion("c" * 32)
    pages = {PAGES[role]: {"text": f"# {role}", "title": role, "complete": True}
             for role in (*("campaign_router", "lane_router", "resume_router", "play_contract",
                           "session_operations", "recordkeeping"), "handoff_format")}
    pages[PAGES["lane_router"]]["text"] = (
        f'| <b>Span / ROC</b> (isolated lane) | Day 2 · summer window, no calendar day. Dawn; closed 12 Oct (S180). '
        f'Isolated lane; <mention url="{ruling}">RULINGS</mention>; '
        f'<mention url="{event}">Span lane: owner calls at S181 open</mention>; '
        f'<mention url="{card}">S180 — Test close (Arik, Span lane)</mention> |')
    pages[card] = {"title": "S180 — Test close (Arik, Span lane)", "complete": True,
                   "text": "- <b>When:</b> Summer window.\n## Scene log\nT27 — Close. Lio stood lookout.\n"
                           "## Active clocks\nEast gate HELD · Travel undecided",
                   "native_properties": {"Global Seq": "S180", "NPCs Involved": "Lio (lookout)",
                                         "Next Session Hooks": "1 Take the road or wait; weather not fixed."}}
    pages[event] = {"title": "Owner calls", "complete": True, "text": "# Properties",
                    "native_properties": {"Arc": ["Arik–Span"], "Trigger": "Owner calls", "Status": "Fired",
                                          "Fires When": "Next open", "Check At": ["Session open"],
                                          "userDefined:ID": "TR-900"}}
    pages[ruling] = {"title": "Rulings", "complete": True, "text": "# R1"}
    return pages, read_workflow_sources(CONTEXT, "resume", source_reads=pages)


class LaneInspections(unittest.TestCase):
    def assert_read_only(self, result):
        self.assertEqual(result["writes"], 0)
        self.assertEqual(result["rolls"], 0)
        self.assertFalse(result["time_advanced"])
        self.assertFalse(result["played"])
        self.assertFalse(result["writes_authorized"])
        self.assertEqual(result["receipt_sha256"], evidence_digest({k: v for k, v in result.items()
                                                                   if k != "receipt_sha256"}))

    def test_span_route_uses_accepted_close_not_next_open(self):
        pages, authority = span_readbacks()
        self.assertEqual(resolve_live_resume_context("Arik–Span", authority, pages), CONTEXT)
        result = inspect_multi_lane_resume({"context": CONTEXT}, authority=authority, pages=pages,
                                           skill_manifest=[{"skill": "campaign-session-protocol"}])
        self.assertEqual(result["status"], "resume_ready", result)
        self.assertEqual(result["checkpoint_state"], "accepted_close")
        self.assertEqual(result["roles"][0]["record"], "Lio (lookout)")
        self.assertEqual(result["roles"][0]["role_evidence"][0]["record"], "Lio stood lookout.")
        self.assertEqual(result["linked_triggers"][0]["recorded_status"], "Fired")
        self.assertEqual(result["held_events"][0]["record"], "East gate HELD")
        self.assert_read_only(result)
        wrong = inspect_multi_lane_resume({"context": CONTEXT | {"id": "S181"}}, authority=authority,
                                          pages=pages, skill_manifest=[])
        self.assertEqual(wrong["status"], "checkpoint_mismatch")
        self.assertEqual(wrong["controlling_checkpoint"], "S180")
        pages[PAGES["lane_router"]]["text"] += "changed after reading"
        self.assertIsNone(resolve_live_resume_context("Arik–Span", authority, pages))

    def test_deferred_phase_cutoff_and_existing_roll(self):
        entry = {"id": "roll-1", "actor": "Lio", "clock": CLOCK, "phases": ["Session open"], "source": "row",
                 "trigger": {"id": "gate-1", "condition": "verified gate", "source": "gate",
                             "eligibility": {"status": "met", "clock": CLOCK, "at": 4, "source": "gate"}},
                 "earliest": 4, "expires": 8, "original_roll": {"receipt_id": "captured-1", "result": 3,
                                                                 "source": "die"}}
        request = {"context": CONTEXT, "clock": CLOCK, "at": 5, "phase": "Session open",
                   "sources": {name: ref(name) for name in ("row", "gate", "die", "resolution")},
                   "records": [entry, entry | {"id": "awaiting-phase", "phases": ["Session close"]},
                               entry | {"id": "past-window", "expires": 4},
                               entry | {"id": "done", "resolved": {"at": 5, "clock": CLOCK,
                                                                   "receipt_id": "confirmed", "source": "resolution"}}]}
        result = inspect_deferred_check_queue(request)
        self.assertEqual([row["status"] for row in result["checks"]], ["due", "held", "stale", "resolved"])
        self.assertEqual(result["checks"][0]["original_roll"]["result"], 3)
        self.assert_read_only(result)
        previous = copy.deepcopy(request)
        previous["sources"]["gate"]["context"] = CONTEXT | {"id": "S179"}
        self.assertEqual(inspect_deferred_check_queue(previous)["checks"][0]["status"], "held")

    def test_interrupted_handoff_selects_next_decision_and_pending_effect(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "gm_tools" / "gm-handoff-v1.json"
        packet = json.loads(path.read_text(encoding="utf-8"))
        campaign = packet["campaign"]
        context = {"universe": campaign["universe"], "lane": campaign["lane"], "id": packet["session_id"]}
        accepted = {"branch": campaign["branch"], "ordinal": 5, "status": "accepted", "source": "register",
                    "proof": {"format": "handoff", "source": "packet", "context": context,
                              "sources": {"packet": ref("packet", context) | {"sha256": evidence_digest(packet)}},
                              "receipt": packet}}
        request = {"context": context, "branch": campaign["branch"], "sources": {"register": ref("register", context)},
                   "handoffs": [accepted, accepted | {"ordinal": 10, "branch": "other branch"},
                                accepted | {"ordinal": 20, "status": "draft"}]}
        result = inspect_interrupted_handoff(request)
        self.assertEqual(result["status"], "cursor_recovered", result)
        self.assertEqual(result["ordinal"], 5)
        self.assertEqual(result["next_decision"], packet["next_decision"])
        self.assertEqual(result["pending"][0]["effect_id"], packet["effects"][0]["effect_id"])
        self.assert_read_only(result)
        invalid = copy.deepcopy(accepted)
        invalid["ordinal"] += 1
        invalid["proof"]["receipt"]["next_decision"] = "fabricated next decision"
        blocked = inspect_interrupted_handoff(request | {"handoffs": [accepted, invalid]})
        self.assertEqual(blocked["status"], "evidence_required")
        self.assertEqual(blocked["ordinal"], 6)
        self.assertNotIn("next_decision", blocked)

    def test_debrief_disclosure_needs_exact_spoken_fact_or_document_read(self):
        fact = "the gate was barred"
        report = {"id": "heard", "speaker": "Lio", "topic": "gate", "fact": fact, "source": "witness",
                  "delivery": {"id": "speech", "clock": CLOCK, "at": 4, "listener": "Arik", "speaker": "Lio",
                               "topic": "gate", "fact": fact, "source": "speech"}}
        private = {"id": "private", "speaker": "Lio", "topic": "assignment", "fact": "the secret is underneath",
                   "source": "witness", "interrupt": "Ask Lio to continue"}
        letter = {"id": "letter", "speaker": "Lio", "source": "witness", "dispatch": {
            "packet": {"id": "packet", "sender": "Lio", "recipient": "Arik", "sealed": False,
                       "source": "letters", "content": "the impounded ledger"},
            "events": [{"id": "dispatch", "kind": "dispatched", "at": 2, "actor": "Lio", "source": "letters"},
                       {"id": "custody", "kind": "custody", "at": 3, "actor": "Lio", "to": "Arik", "source": "letters"},
                       {"id": "receipt", "kind": "received", "at": 4, "actor": "Arik", "source": "letters"},
                       {"id": "read", "kind": "read", "at": 6, "actor": "Arik", "source": "letters"}]}}
        request = {"context": CONTEXT, "clock": CLOCK, "at": 5, "listener": "Arik", "items": [report, private, letter],
                   "sources": {name: ref(name) for name in ("witness", "speech", "letters")}}
        result = preview_debrief_delivery(request)
        self.assertEqual([row["text"] for row in result["player_projection"]], ["Lio told Arik that the gate was barred."])
        self.assertEqual(result["next_interruption"]["stage"], "private")
        self.assertNotIn(private["fact"], json.dumps(result))
        self.assertNotIn(letter["dispatch"]["packet"]["content"], json.dumps(result))
        self.assert_read_only(result)
        after = preview_debrief_delivery(request | {"at": 6})
        self.assertEqual(after["player_projection"][1]["text"], "the impounded ledger")
        report["delivery"]["listener"] = "someone else"
        self.assertEqual(preview_debrief_delivery(request)["player_projection"], [])

    def test_live_binding_rejects_witness_fact_as_proof_of_delivery(self):
        report = {"id": "heard", "speaker": "Lio", "topic": "gate", "fact": "the gate was barred", "source": "witness",
                  "delivery": {"id": "speech-8", "clock": CLOCK, "at": 4, "listener": "Arik", "speaker": "Lio",
                               "topic": "gate", "fact": "the gate was barred", "source": "speech"}}
        request = {"context": CONTEXT, "clock": CLOCK, "at": 5, "listener": "Arik", "items": [report]}
        bindings = {"witness": "Lio observed the gate was barred.",
                    "speech": "speech-8 · Span hour 4. Arik had not yet heard that Lio found the gate was barred."}
        self.assertEqual([row["source_id"] for row in attest_lane_inputs("preview_debrief_delivery", request, bindings)],
                         ["speech"])
        bindings["speech"] = "speech-8 · Span hour 4. Lio told Arik that the gate was barred."
        self.assertEqual(attest_lane_inputs("preview_debrief_delivery", request, bindings), [])
