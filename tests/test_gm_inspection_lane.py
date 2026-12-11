import copy
import hashlib
import json
import unittest
from pathlib import Path

from scripts.gm_inspection_lane import (
    JORMUN_PARLEY_RULING, JORMUN_PARLEY_STATE,
    attest_lane_inputs, inspect_deferred_check_queue, inspect_interrupted_handoff, inspect_multi_lane_resume,
    preview_debrief_delivery, resolve_live_resume_context, resume_extra_sources,
)
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_workflow_sources import PAGES, notion, read_workflow_sources


CONTEXT = {"universe": "Universe 2", "lane": "Arik–Span", "id": "S180"}
CLOCK = "Span hour"


def ref(name, context=CONTEXT):
    return {"kind": "fixture", "url": f"fixture:{name}", "locator": name, "context": context}


def resume_pages():
    return {PAGES[role]: {"text": f"# {role}", "title": role, "complete": True}
            for role in ("campaign_router", "lane_router", "resume_router", "play_contract",
                         "session_operations", "recordkeeping", "handoff_format")}


def span_readbacks():
    card = notion("a" * 32)
    event = notion("b" * 32)
    ruling = notion("c" * 32)
    pages = resume_pages()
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
        self.assertEqual(result["trigger_coverage"]["status"], "linked_records_only")
        self.assertFalse(result["trigger_coverage"]["full_trigger_register_checked"])
        self.assertEqual(result["held_events"][0]["record"], "East gate HELD")
        self.assert_read_only(result)
        wrong = inspect_multi_lane_resume({"context": CONTEXT | {"id": "S181"}}, authority=authority,
                                          pages=pages, skill_manifest=[])
        self.assertEqual(wrong["status"], "checkpoint_mismatch")
        self.assertEqual(wrong["controlling_checkpoint"], "S180")
        pages[PAGES["lane_router"]]["text"] += "changed after reading"
        self.assertIsNone(resolve_live_resume_context("Arik–Span", authority, pages))

    def test_shivan_later_phase_zero_binds_decision_without_reopening_rolls(self):
        pages = resume_pages()
        checkpoint = {"universe": "Universe 2", "lane": "Shi’van Waterdeep", "id": "S232"}
        card = notion("a" * 32)
        phase = notion("b" * 32)
        pages[PAGES["resume_router"]]["text"] = f'<page url="{card}">\nShi’van — Waterdeep\n</page>'
        pages[card] = {"title": "Shi’van — Waterdeep, Day 911", "complete": True,
                       "text": "Snapshot authority. Read the old prompt.\nExact resume point. Open the cellar."}
        pages[PAGES["session_operations"]]["text"] = f'[Universe 2 GM desk]({PAGES["gm_desk"]})'
        pages[PAGES["gm_desk"]] = {"title": "GM Desk", "complete": True,
                                    "text": f'<page url="{PAGES["shivan_adventure_index"]}">\nWaterdeep\n</page>'}
        title = "S232 — Phase 0 (Day 911, the Nethpranter cellar) [IN PROGRESS]"
        pages[PAGES["shivan_adventure_index"]] = {"title": "Adventure index", "complete": True,
            "text": f'## Nethpranter holding cellar\nResume from binding S232 Phase 0. <mention url="{phase}">{title}</mention>.'}
        pages[phase] = {"title": title, "complete": True,
                        "text": "Logged at roll time. Binding. No rerolls.\n## Triggered Deferred Dice\n"
                                "| Check | Roll | Result |\n| A prior check | 3 | An existing result |\n"
                                "Still owed at this open: check later.\n"
                                "Six options presented. Scene frozen at her decision point — not resolved.",
                        "ancestor_page_ids": [PAGES["session_logs"].rsplit("/", 1)[-1]],
                        "native_properties": {"Global Seq": "S232", "Status": "In Progress", "Lane": "Shi’van",
                                              "In-Game Date": "Day 911 · dawn", "NPCs Involved": "Vantry, Callum",
                                              "Next Session Hooks": "The player chooses before either witness acts."}}
        authority = read_workflow_sources(checkpoint, "resume", source_reads=pages)
        self.assertFalse(authority["complete"])
        self.assertEqual(resolve_live_resume_context(checkpoint["lane"], authority, pages), checkpoint)
        result = inspect_multi_lane_resume({"context": checkpoint}, authority=authority, pages=pages, skill_manifest=[])
        self.assertEqual(result["status"], "partial_coverage")
        self.assertEqual(result["checkpoint_state"], "frozen_phase_zero")
        self.assertEqual(result["boundary_source"], phase)
        self.assertFalse(result["phase_zero_readback"]["reroll_allowed"])
        self.assertEqual(result["phase_zero_readback"]["recorded_rolls"][0]["recorded_roll"], "3")
        self.assertEqual(result["trigger_coverage"]["status"], "unread")
        self.assert_read_only(result)
        pages[phase]["native_properties"]["In-Game Date"] = "Day 91 · dawn"
        self.assertIsNone(resolve_live_resume_context(checkpoint["lane"], authority, pages))
        pages[phase]["native_properties"]["In-Game Date"] = "Day 911 · dawn"
        pages[phase]["native_properties"]["Lane"] = "Arik"
        self.assertIsNone(resolve_live_resume_context(checkpoint["lane"], authority, pages))

    def test_jormun_replay_proof_never_creates_a_global_session_id(self):
        pages = resume_pages()
        context = {"universe": "Universe 2", "lane": "Jörmun", "id": "not-yet-bound"}
        card = notion("d" * 32)
        pages[PAGES["resume_router"]]["text"] = f'<page url="{card}">\nJörmun — Eastern Anauroch\n</page>'
        pages[card] = {"title": "Jörmun — Eastern Anauroch", "complete": True,
                       "text": "Ruling: Canon Change Log 3c9e8214-84b0-81a6.\n"
                               "Snapshot authority. Read the restaged parley authority.\n"
                               "Exact resume point. Replay Session 16 — the Thayan Parley — fresh."}
        pages[JORMUN_PARLEY_RULING] = {"title": "Owner ruling", "complete": True, "text": "Owner ruling",
                                    "native_properties": {"Entry ID": "LOG-767", "Author": "Chad",
                                                          "Summary": "Session 16 is to be replayed fresh."}}
        pages[JORMUN_PARLEY_STATE] = {"title": "Thayan Parley — Session 16 Opening", "complete": True,
                                   "text": "Session 16 is to be replayed fresh.\nStill unplayed: the negotiation."}
        authority = read_workflow_sources(context, "resume", source_reads=pages)
        sources = resume_extra_sources(context, authority, pages)
        self.assertEqual(sources, {"jormun_parley_ruling": JORMUN_PARLEY_RULING, "jormun_parley_state": JORMUN_PARLEY_STATE})
        authority["reads"].extend({"role": role, "url": url, "complete": True,
                                   "sha256": hashlib.sha256(pages[url]["text"].encode()).hexdigest()}
                                  for role, url in sources.items())
        result = inspect_multi_lane_resume({"context": context}, authority=authority, pages=pages, skill_manifest=[])
        self.assertEqual(result["status"], "partial_coverage")
        self.assertEqual(result["local_session"], "Session 16")
        self.assertIsNone(result["checkpoint_id"])
        self.assertEqual(result["rulings"][0]["locator"], "LOG-767")
        self.assertIsNone(resolve_live_resume_context("Jörmun", authority, pages))
        self.assert_read_only(result)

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
