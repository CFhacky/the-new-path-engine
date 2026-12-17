import copy
import hashlib
import json
from pathlib import Path
import unittest

from scripts.gm_close import milestone
from scripts.gm_evidence import CHANGE_LOG
from scripts.gm_ordinary_writer import plan_gm_record
from scripts.gm_recorder import canonical, normalize_event
from scripts.gm_shared_close import state as shared_close_state
from scripts.gm_table_audit import (
    compare_campaign_checkpoints, preview_ruling_change, verify_cross_gm_receipt,
)
from scripts.gm_table_evidence import evidence_digest


LANE = "Paper road"
CONTEXT = {"universe": "Universe 2", "lane": LANE, "id": "PAPER-02"}
REGISTER = "https://app.notion.com/p/" + "a" * 32
MASTER = "https://app.notion.com/p/" + "b" * 32
RECEIPT = "https://app.notion.com/p/" + "c" * 32
NOTE = "https://app.notion.com/p/" + "d" * 32


def source(kind, url, locator, context=CONTEXT, **extra):
    return dict(kind=kind, url=url, locator=locator, context=context, **extra)


def page(url, markdown):
    return {"id": url.rsplit("/", 1)[1], "markdown": markdown, "truncated": False,
            "unknown_block_ids": []}


def portable_close(session, confirmed, pending):
    heading = f"Session {session}"
    md = f"## {heading}\nDay: paper test\n### Character\n- {confirmed}\n### Plans\n- {pending}"
    return {"session": session, "heading": heading, "source": MASTER, "master_markdown": md,
            "claims": [{"excerpt": confirmed, "area": "Character", "status": "confirmed"},
                       {"excerpt": pending, "area": "Other", "status": "plan"}],
            "universe": "Universe 2", "played": True, "reviewed": True}


def checkpoint_request():
    before = portable_close("paper-01", "The harness arrived.", "A spare harness may come.")
    after = portable_close("paper-02", "The barrier opened.", "The courier might need a spare.")
    body = (f"U2J 000001 {json.dumps(before)}\nU2J 000002 {json.dumps(after)}\n"
            "U2 CLOSE CURSOR 000002")
    def receipt(session, ordinal):
        return {"status": "already_closed", "session": session, "ordinal": ordinal,
                "register_url": REGISTER, "replay_writes": 0}
    context = CONTEXT | {"id": "paper-02"}
    return {
        "context": context, "source": "register",
        "sources": {"register": source("close_register", REGISTER, "Close register", context,
                                        sha256=hashlib.sha256(body.encode()).hexdigest())},
        "readback": page(REGISTER, body), "before": receipt("paper-01", 1),
        "after": receipt("paper-02", 2),
    }


def ruling_request():
    old = {"dc": 10, "source": "old", "version": "old-v1", "authority": "HOUSE"}
    new = {"dc": 12, "source": "new", "version": "draft-v2", "authority": "ADJUDICATED"}
    sample = {"id": "crossing", "source": "case", "lifecycle": "prospective", "at": 10,
              "clock": "Paper road clock", "dice": [11],
              "arguments": {"actor": "Oriel", "label": "Synthetic rope crossing"}}
    original = {"status": "resolved", "id": "archived", "result": {"success": True}}
    return {"context": CONTEXT, "operation": "check_35e", "clock": "Paper road clock",
            "effective_at": 10, "current": old, "proposed": new,
            "cases": [sample, {"id": "archived", "source": "archive", "lifecycle": "archived",
                               "at": 9, "clock": "Paper road clock", "receipt": original}],
            "sources": {"old": source("ruling", "fixture:old-rule", "Current test ruling"),
                        "new": source("proposal", "fixture:new-rule", "Proposed test ruling"),
                        "case": source("case", "fixture:crossing", "Counterfactual comparison"),
                        "archive": source("receipt", "fixture:archived", "Original final receipt",
                                          sha256=evidence_digest(original))}}


def change_request():
    event = {"event_id": "TEST-CHARGE", "universe": "Universe 2", "arc": "System", "lane": LANE,
             "session": CONTEXT["id"], "in_world_date": "Paper Day 2", "source": MASTER, "played": True,
             "summary": "The courier carried one test gauge.",
             "effects": [{"effect_id": "TEST-CHARGE:e1", "kind": "STATE",
                          "description": "Courier took receipt of the gauge."}]}
    confirmation = hashlib.sha256(canonical(normalize_event(event)).encode()).hexdigest()

    def text_prop(kind, value):
        return {"type": kind, kind: [{"plain_text": value}]}

    doc = {"object": "page", "url": RECEIPT, "id": RECEIPT.rsplit("/", 1)[1],
           "parent": {"type": "data_source_id", "data_source_id": CHANGE_LOG},
           "properties": {"Change": text_prop("title", "GM event · TEST-CHARGE"),
                          "Summary": text_prop("rich_text", f"GM receipt {confirmation}\n{event['summary']}"),
                          "Session": text_prop("rich_text", CONTEXT["id"]),
                          "Page URL": {"type": "url", "url": MASTER}}}
    return {"format": "campaign_change", "context": CONTEXT, "source": "receipt",
            "sources": {"receipt": source("receipt", RECEIPT, "Original effect receipt")},
            "event": event, "confirmation": confirmation, "readback": doc,
            "receipt": {"status": "already_recorded", "event_id": "TEST-CHARGE", "url": RECEIPT,
                        "writes": [{"effect_id": "TEST-CHARGE:e1", "state": "journaled"}]}}


class CheckpointDifferenceTests(unittest.TestCase):
    def test_only_accepted_checkpoint_facts_are_compared(self):
        request = checkpoint_request()
        result = compare_campaign_checkpoints(request)
        self.assertEqual(result["status"], "compared", result)
        self.assertEqual(result["writes"], 0)
        self.assertEqual(result["before"]["ordinal"], 1)
        self.assertEqual(result["after"]["ordinal"], 2)
        self.assertEqual([row["excerpt"] for row in result["confirmed_excerpts"]], ["The barrier opened."])
        self.assertEqual([row["excerpt"] for row in result["planning_excerpts"]],
                         ["The courier might need a spare."])
        self.assertEqual([row["excerpt"] for row in result["earlier_appearances"]],
                         ["The harness arrived.", "A spare harness may come."])

    def test_rejects_mismatched_readback_and_wrong_ordinal(self):
        request = checkpoint_request()
        request["readback"]["markdown"] += " "
        self.assertEqual(compare_campaign_checkpoints(request)["status"], "invalid_request")
        request = checkpoint_request()
        request["after"]["ordinal"] = 1
        self.assertEqual(compare_campaign_checkpoints(request)["status"], "invalid_request")


class RulingChangeTests(unittest.TestCase):
    def test_only_explicit_future_case_is_replayed_under_both_rules(self):
        request = ruling_request()
        result = preview_ruling_change(request)
        self.assertEqual((result["status"], result["writes"], result["new_dice"]), ("preview", 0, 0), result)
        candidate, archive = result["cases"]
        self.assertTrue(candidate["before"]["success"])
        self.assertFalse(candidate["after"]["success"])
        self.assertEqual(archive["status"], "preserved")
        self.assertNotIn("after", archive)

    def test_different_clock_or_changed_stamp_is_rejected(self):
        request = ruling_request()
        request["cases"][1]["receipt"]["result"]["success"] = False
        self.assertEqual(preview_ruling_change(request)["status"], "invalid_request")
        request = ruling_request()
        request["cases"][0]["clock"] = "Rival clock"
        self.assertEqual(preview_ruling_change(request)["status"], "invalid_request")
        request = ruling_request()
        receipt = request["cases"][1]["receipt"]
        receipt.pop("id")
        request["sources"]["archive"]["sha256"] = evidence_digest(receipt)
        self.assertEqual(preview_ruling_change(request)["status"], "invalid_request")

    def test_proposal_never_rewrites_earlier_or_rolls_missing_dice(self):
        request = ruling_request()
        request["cases"][0]["at"] = 9
        del request["cases"][0]["dice"]
        self.assertEqual(preview_ruling_change(request)["cases"][0]["status"],
                         "before_effective_boundary")
        request["cases"][0]["at"] = 10
        self.assertEqual(preview_ruling_change(request)["status"], "invalid_request")


class CrossGMReceiptTests(unittest.TestCase):
    def test_opened_register_proves_close_replay(self):
        request = checkpoint_request()
        request["format"] = "session_close"
        request["context"] = request["context"] | {"id": "paper-02"}
        request["sources"]["register"]["context"] = request["context"]
        request["receipt"] = request["after"]
        result = verify_cross_gm_receipt(request)
        self.assertEqual((result["status"], result["ordinal"], result["writes"]), ("verified_replay", 2, 0), result)

    def test_fifth_readback_validates_native_id_and_visible_milestone(self):
        rows = []
        for ordinal in range(1, 6):
            req = portable_close(f"paper-{ordinal:02}", f"Parcel {ordinal} arrived.", "Another may come.")
            rows.append(f"U2J {ordinal:06} " + json.dumps(req))
        body = "\n".join(rows + ["U2 CLOSE CURSOR 000005"])
        _, close_rows = shared_close_state(body)
        visible = milestone(1, close_rows)
        cite = "\n".join("> " + line for line in visible.splitlines())
        ctx = CONTEXT | {"id": "paper-05"}
        request = {"format": "session_close", "context": ctx, "source": "register",
                   "sources": {"register": source("close_register", REGISTER, "Register and milestone", ctx)},
                   "receipt": {"status": "already_closed", "session": ctx["id"], "ordinal": 5,
                               "register_url": REGISTER, "replay_writes": 0, "write_attempts": 1,
                               "milestone_id": "U2-window-1",
                               "milestone_sha256": hashlib.sha256(visible.encode()).hexdigest()}}

        def run(milestone_text):
            readback = "\n".join(rows + ["## Five-session milestone 1", milestone_text, "U2 CLOSE CURSOR 000005"])
            request["readback"] = page(REGISTER, readback)
            request["sources"]["register"]["sha256"] = hashlib.sha256(readback.encode()).hexdigest()
            return verify_cross_gm_receipt(request)

        self.assertEqual(run(cite)["status"], "verified")
        self.assertEqual(run(cite.replace("Parcel 1 arrived.", "Parcel 1 vanished."))["status"],
                         "invalid_request")

    def test_change_requires_canonical_readback_and_effect_proof(self):
        request = change_request()
        result = verify_cross_gm_receipt(request)
        self.assertEqual((result["status"], result["effect_ids"], result["writes"]),
                         ("verified_replay", ["TEST-CHARGE:e1"], 0), result)
        request["receipt"]["status"] = "recorded"
        self.assertEqual(verify_cross_gm_receipt(request)["status"], "verified")
        request["receipt"]["status"] = "already_recorded"
        request["receipt"].pop("writes")
        self.assertEqual(verify_cross_gm_receipt(request)["status"], "pending")
        request["readback"]["parent"]["data_source_id"] = "e" * 32
        self.assertEqual(verify_cross_gm_receipt(request)["status"], "invalid_request")

    def test_ordinary_filing_replays_existing_receipt_and_preserves_current_revision(self):
        note = (f"## Scope and source\nRecord ID: TEST-NOTE\nUniverse / lane / branch: Universe 2 / {LANE} / synthetic\n"
                f"As of: Unknown\nSource: {MASTER}, lines 1–2\n## Confirmed in play\n"
                "- Test courier asked for a blank slip.\n## Pending and proposed\nNone\n"
                "## Authority and corrections\nControlling record: TEST-NOTE\nEffect receipt: None\n"
                "Supersedes: None\nSuperseded by: None")
        draft = page(NOTE, "New Path ordinary record awaiting filing.")
        original = {"record_id": "TEST-NOTE", "operation_id": "TEST-NOTE-1", "action": "file",
                    "note_markdown": note}
        recorded = plan_gm_record(NOTE, draft, original)
        doc = page(NOTE, recorded["content_update"]["new_str"])
        receipt = plan_gm_record(NOTE, doc, original)
        ctx = CONTEXT | {"id": "TEST-NOTE"}
        request = {"context": ctx, "format": "ordinary_record", "source": "note", "filing": original,
                   "readback": doc, "receipt": receipt,
                   "sources": {"note": source("ordinary_record", NOTE, "Recorded note", ctx,
                                              sha256=hashlib.sha256(doc["markdown"].encode()).hexdigest())}}
        result = verify_cross_gm_receipt(request)
        self.assertEqual(result["status"], "verified_replay", result)
        self.assertEqual(result["applied_revision"], result["current_revision"])
        amendment = {"record_id": "TEST-NOTE", "operation_id": "TEST-NOTE-2", "action": "amend",
                     "expected_revision": result["current_revision"], "correction": "Correct courier wording.",
                     "correction_source": MASTER,
                     "note_markdown": note.replace("asked for a blank slip", "asked for two blank slips") +
                     f"\nCorrect courier wording. Source {MASTER}"}
        changed = plan_gm_record(NOTE, doc, amendment)
        updated = page(NOTE, changed["content_update"]["new_str"])
        request["readback"] = updated
        request["sources"]["note"]["sha256"] = hashlib.sha256(updated["markdown"].encode()).hexdigest()
        retried = verify_cross_gm_receipt(request)
        self.assertEqual(retried["status"], "verified_replay", retried)
        self.assertNotEqual(retried["applied_revision"], retried["current_revision"])
        gone = copy.deepcopy(request)
        gone["receipt"]["applied_revision"] = "a"*64
        self.assertEqual(verify_cross_gm_receipt(gone)["status"], "invalid_request")
        wrong = copy.deepcopy(request)
        wrong["context"]["id"] = "TEST-NOTE-OTHER"
        self.assertEqual(verify_cross_gm_receipt(wrong)["status"], "invalid_request")

    def test_handoff_keeps_a_pending_effect_pending(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "gm_tools" / "gm-handoff-v1.json"
        packet = json.loads(path.read_text(encoding="utf-8"))
        packet["campaign"]["lane"] = LANE
        packet["session_id"] = CONTEXT["id"]
        request = {"context": CONTEXT, "format": "handoff", "source": "handoff", "receipt": packet,
                   "sources": {"handoff": source("handoff", "fixture:handoff-receipt", "Read-back",
                                                 sha256=evidence_digest(packet))}}
        result = verify_cross_gm_receipt(request)
        if result.get("validator") is None:
            self.skipTest("Handoff validator unavailable")
        self.assertEqual((result["status"], result["pending"], result["writes"]),
                         ("pending", ["PF-INSPECT:seal"], 0), result)
        request["receipt"]["session_id"] = "elsewhere"
        self.assertEqual(verify_cross_gm_receipt(request)["status"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
