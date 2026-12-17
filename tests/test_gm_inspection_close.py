"""Exercise the read-only replay of a synthetic, interrupted close."""

import copy
import json
import unittest
from unittest.mock import patch

from scripts.gm_close import digest, reconcile_session_close
from scripts.gm_evidence import CHANGE_LOG
from scripts.gm_inspection_close import PROSE_SCENES, SESSION_LOGS, attest_partial_close_inputs, inspect_partial_close
from scripts.gm_ordinary_writer import key, normalized, plan_gm_record
from scripts.gm_recorder import normalize_event
from scripts.gm_shared_close import plan
from scripts.gm_table_evidence import evidence_digest


CONTEXT = {"universe": "Universe 2", "lane": "Paper harbor", "id": "S005"}
MASTER, REGISTER, NOTE = ["https://app.notion.com/p/" + letter * 32 for letter in "abc"]
LOG, PROSE, CHANGE = ["https://app.notion.com/p/" + letter * 32 for letter in "def"]
HEADINGS = [f"Session S{index:03d} — Paper harbor" for index in range(1, 6)]
MASTER_TEXT = "\n\n".join(f"## {heading}\n### Character\n- The clerk examined slip {index}."
                           for index, heading in enumerate(HEADINGS, 1)) + "\n"
NOTE_TEXT = f"""## Scope and source
Record ID: PAPER-HARBOR-NOTE
Universe / lane / branch: Universe 2 / Paper harbor / synthetic
As of: 11:00
Source: {MASTER}, lines 17–19
## Confirmed in play
- The clerk examined slip 5.
## Pending and proposed
None
## Authority and corrections
Controlling record: PAPER-HARBOR-NOTE
Effect receipt: None
Supersedes: None
Superseded by: None"""


def _source(kind, url, locator, sha256):
    return {"kind": kind, "url": url, "locator": locator, "context": CONTEXT, "sha256": sha256}


def _page(url, markdown):
    return {"id": url.rsplit("/", 1)[1], "markdown": markdown, "truncated": False, "unknown_block_ids": []}


def _close_request(index):
    return {"session": f"S{index:03d}", "heading": HEADINGS[index - 1], "source": MASTER,
            "master_markdown": MASTER_TEXT, "played": True, "reviewed": True, "register_url": REGISTER}


def _register(count):
    markdown = "U2 CLOSE CURSOR 000000"
    for index in range(1, count + 1):
        checked = reconcile_session_close(**_close_request(index), save=False)
        update = plan(REGISTER, markdown, checked["session"], checked["record"])["content_update"]
        markdown = markdown.replace(update["old_str"], update["new_str"])
    return markdown


def partial_close_request(*, close_filed=True, note_filed=False):
    """Return an entirely synthetic close request usable in hosted acceptance checks."""
    register = _register(5 if close_filed else 4)
    filing = {"action": "file", "record_id": "PAPER-HARBOR-NOTE", "operation_id": "PAPER-FILE-005",
              "note_markdown": NOTE_TEXT}
    doc = _page(NOTE, "New Path ordinary record awaiting filing.")
    if note_filed:
        doc["markdown"] = plan_gm_record(NOTE, doc, filing)["content_update"]["new_str"]
    packet = {"context": CONTEXT, "close": _close_request(5), "destinations": [
        {"id": "master", "kind": "master_log", "source": "master"},
        {"id": "register", "kind": "shared_register", "source": "register"},
        {"id": "note", "kind": "ordinary_record", "source": "note", "filing": filing},
    ]}
    return copy.deepcopy({"context": CONTEXT, "review": {"source": "review", "packet": packet}, "sources": {
        "review": _source("reviewed_close", "fixture:reviewed-paper-close", "Original review", evidence_digest(packet)),
        "master": _source("master_log", MASTER, HEADINGS[-1], digest(MASTER_TEXT)),
        "register": _source("notion_page", REGISTER, "Shared close receipt journal", digest(register)),
        "note": _source("notion_page", NOTE, "Originally assigned ordinary slot", digest(doc["markdown"])),
    }, "readbacks": {"master": {"url": MASTER, "markdown": MASTER_TEXT, "complete": True},
                     "register": _page(REGISTER, register), "note": doc}})


def _rehash_review(request):
    request["sources"]["review"]["sha256"] = evidence_digest(request["review"]["packet"])


def _text_property(kind, value):
    return {"type": kind, kind: [{"plain_text": value}]}


def _add_native(request, destination_id, url, kind, collection, fields, before, after_text, **extra):
    target = {"id": destination_id, "kind": kind, "source": destination_id, "page_url": url,
              "before_markdown_sha256": digest(normalized(before)), "markdown_sha256": digest(normalized(after_text)),
              **extra}
    readback = {"page": {"object": "page", "archived": False, "in_trash": False, "id": key(url),
                         "parent": {"type": "data_source_id", "data_source_id": collection}, "properties": fields},
                "body": _page(url, before)}
    request["review"]["packet"]["destinations"].append(target)
    request["sources"][destination_id] = _source("notion_page", url, destination_id, evidence_digest(readback))
    request["readbacks"][destination_id] = readback
    _rehash_review(request)


class PartialCloseTests(unittest.TestCase):
    def test_existing_fifth_close_and_missing_filing(self):
        request = partial_close_request()
        original = copy.deepcopy(request)
        with patch("scripts.gm_close.save_close", side_effect=AssertionError("write")):
            result = inspect_partial_close(request)
        self.assertEqual(request, original)
        self.assertEqual(result["status"], "resume_ready", result)
        self.assertEqual((result["writes"], result["rolls"], result["time_advance"]), (0, 0, 0))
        self.assertEqual([(row["destination_id"], row["status"]) for row in result["destinations"]],
                         [("master", "verified"), ("register", "verified"), ("note", "missing")])
        register = result["destinations"][1]
        self.assertEqual((register["ordinal"], register["milestone_id"]), (5, "U2-window-1"))
        self.assertEqual(result["resume_plan"][0]["operation_id"], "PAPER-FILE-005")
        self.assertNotIn("content_update", str(result))

    def test_resume_plan_only_contains_missing_register_then_replay(self):
        result = inspect_partial_close(partial_close_request(close_filed=False, note_filed=True))
        self.assertEqual(result["status"], "resume_ready", result)
        self.assertEqual([row["destination_id"] for row in result["resume_plan"]], ["register"])
        self.assertTrue(result["destinations"][1]["ordinal_is_provisional"])
        request = partial_close_request(note_filed=True)
        result = inspect_partial_close(request)
        self.assertEqual(result["status"], "verified_complete", result)
        self.assertEqual(result["resume_plan"], [])
        self.assertEqual(inspect_partial_close(request), result)

    def test_known_missing_plus_unknown_coverage_never_offers_resume(self):
        request = partial_close_request(close_filed=False)
        del request["readbacks"]["note"]
        result = inspect_partial_close(request)
        self.assertEqual(result["status"], "coverage_needed", result)
        self.assertEqual(result["resume_plan"], [])
        self.assertEqual(result["destinations"][2]["reason"], "Read the exact original destination")

    def test_fifth_milestone_damage_is_a_conflict_even_on_freshly_hashed_readback(self):
        request = partial_close_request()
        document = request["readbacks"]["register"]
        document["markdown"] = document["markdown"].replace("## Five-session milestone 1", "## Lost index")
        request["sources"]["register"]["sha256"] = digest(document["markdown"])
        result = inspect_partial_close(request)
        self.assertEqual(result["status"], "needs_reconciliation", result)
        self.assertEqual(result["resume_plan"], [])

    def test_changed_original_review_and_future_plan_are_rejected(self):
        request = partial_close_request()
        request["review"]["packet"]["destinations"][2]["filing"]["operation_id"] = "DIFFERENT-ATTEMPT"
        self.assertEqual(inspect_partial_close(request)["status"], "invalid_request")
        request = partial_close_request()
        close = request["review"]["packet"]["close"]
        close["played"] = False
        _rehash_review(request)
        self.assertEqual(inspect_partial_close(request)["status"], "invalid_request")
        close["played"], close["save"] = True, True
        _rehash_review(request)
        self.assertEqual(inspect_partial_close(request)["status"], "invalid_request")

    def test_wrong_register_and_truncated_readback_are_conflicts(self):
        for amendment in ({"id": "d" * 32}, {"truncated": True, "unknown_block_ids": ["block"]}):
            request = partial_close_request()
            request["readbacks"]["register"].update(amendment)
            result = inspect_partial_close(request)
            self.assertEqual(result["status"], "needs_reconciliation", result)
            self.assertEqual(result["resume_plan"], [])

    def test_preassigned_native_session_and_dependent_prose_resume_only_at_exact_reviewed_state(self):
        request = partial_close_request(note_filed=True)
        _add_native(request, "session-row", LOG, "session_log", SESSION_LOGS,
                    {"Global Seq": _text_property("rich_text", "S005")}, "Draft session", "Reviewed session")
        _add_native(request, "prose-row", PROSE, "prose_scene", PROSE_SCENES,
                    {"Session": _text_property("rich_text", "S005"),
                     "Session Log": {"type": "relation", "relation": [{"id": key(LOG)}]}},
                    "Draft prose", "Reviewed prose", session_log_url=LOG, after=["session-row"])
        result = inspect_partial_close(request)
        self.assertEqual([row["destination_id"] for row in result["resume_plan"]], ["session-row", "prose-row"], result)
        request["readbacks"]["session-row"]["body"]["markdown"] = "Reviewed session"
        request["sources"]["session-row"]["sha256"] = evidence_digest(request["readbacks"]["session-row"])
        result = inspect_partial_close(request)
        self.assertEqual([row["destination_id"] for row in result["resume_plan"]], ["prose-row"], result)
        request["readbacks"]["prose-row"]["body"]["markdown"] = "Unreviewed intervening edit"
        request["sources"]["prose-row"]["sha256"] = evidence_digest(request["readbacks"]["prose-row"])
        self.assertEqual(inspect_partial_close(request)["status"], "needs_reconciliation")

    def test_lost_recorder_ack_holds_and_exact_native_receipt_replays(self):
        request = partial_close_request()
        event = {"event_id": "PAPER-EVENT-005", "universe": "Universe 2", "arc": "System", "lane": CONTEXT["lane"],
                 "session": CONTEXT["id"], "in_world_date": "Paper Day 5", "source": MASTER, "played": True,
                 "summary": "The clerk acknowledged the receipt.", "effects": [
                     {"effect_id": "PAPER-EFFECT-005", "kind": "STATE", "description": "Receipt acknowledged."}]}
        request["review"]["packet"]["destinations"].append({
            "id": "change", "kind": "campaign_change", "source": "change", "event": event})
        change_sha = evidence_digest(normalize_event(event))
        page = {"object": "page", "id": key(CHANGE), "url": CHANGE,
                "parent": {"type": "data_source_id", "data_source_id": CHANGE_LOG}, "properties": {
                    "Change": _text_property("title", f"GM event · {event['event_id']}"),
                    "Summary": _text_property("rich_text", f"GM receipt {change_sha}\n{event['summary']}"),
                    "Session": _text_property("rich_text", CONTEXT["id"]),
                    "Page URL": {"type": "url", "url": MASTER},
                }}
        receipt = {"status": "already_recorded", "event_id": event["event_id"], "url": CHANGE,
                   "writes": [{"effect_id": "PAPER-EFFECT-005", "state": "journaled"}]}
        readback = {"page": page, "receipt": receipt}
        request["sources"]["change"] = _source("notion_page", CHANGE, "Recorder event", evidence_digest(readback))
        _rehash_review(request)
        request["readbacks"]["change"] = {"page": page}
        result = inspect_partial_close(request)
        self.assertEqual(result["status"], "coverage_needed", result)
        self.assertEqual(result["resume_plan"], [])
        request["readbacks"]["change"] = readback
        result = inspect_partial_close(request)
        self.assertEqual(result["status"], "resume_ready", result)
        verified = next(row for row in result["destinations"] if row["destination_id"] == "change")
        self.assertEqual((verified["status"], verified["effect_ids"]), ("verified", ["PAPER-EFFECT-005"]))
        self.assertEqual([row["destination_id"] for row in result["resume_plan"]], ["note"])

    def test_host_must_open_exact_review_and_destinations(self):
        request = partial_close_request()
        review_url = "https://app.notion.com/p/" + "0" * 32
        request["sources"]["review"]["url"] = review_url
        original = "```json\n" + json.dumps(request["review"]["packet"]) + "\n```"
        pages = {review_url: {"text": original, "complete": True}}
        pages.update({request["sources"][identity]["url"]: {"text": readback["markdown"], "complete": True}
                      for identity, readback in request["readbacks"].items()})
        attest_partial_close_inputs(request, pages, {"review": original})
        altered = copy.deepcopy(request)
        altered["review"]["packet"]["destinations"][2]["filing"]["operation_id"] = "RETRY-WRONG"
        _rehash_review(altered)
        with self.assertRaisesRegex(ValueError, "reviewed close JSON"):
            attest_partial_close_inputs(altered, pages, {"review": original})
        pages[REGISTER]["text"] = _register(4)
        with self.assertRaisesRegex(ValueError, "register: complete readback"):
            attest_partial_close_inputs(request, pages, {"review": original})


if __name__ == "__main__":
    unittest.main()
