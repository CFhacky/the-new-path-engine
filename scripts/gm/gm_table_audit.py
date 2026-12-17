"""Read-only audit of campaign closes, prospective rulings, and cross-GM receipts."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import zlib

from .gm_evidence import CHANGE_LOG
from .gm_milestone_view import verify_milestone
from .gm_notion import page_id, properties
from .gm_ordinary_writer import field, key, page_md, plan_gm_record
from .gm_recorder import canonical, normalize_event
from .gm_rules import CHECK_KEYS, check_resolver
from .gm_shared_close import state as shared_close_state
from .gm_table_evidence import evidence_digest, require as _need, source_reference, validate_context


ACCEPTED_CLOSE = {"closed", "already_closed"}
HANDOFF_CONTRACT = "new-path.gm-handoff"
HANDOFF_VERSION = "1.0.0"
RULE_AUTHORITIES = {"RAW", "HOUSE", "ADJUDICATED"}
ROOT = Path(__file__).resolve().parents[2]
AUDIT_ERRORS = (AttributeError, IndexError, KeyError, OSError, OverflowError, TypeError, ValueError, zlib.error)


def _text(value, label):
    _need(isinstance(value, str) and bool(value.strip()) and value == value.strip(),
          f"Supply exact {label}")
    return value


def _digest_text(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _digest_matches(value, expected, label):
    _need(isinstance(expected, str) and re.fullmatch(r"[a-f0-9]{64}", expected)
          and value == expected, f"{label} does not match the independent SHA-256")


def _invalid(exc):
    return {"status": "invalid_request", "reason": str(exc), "writes": 0}


def _complete_page(request, context):
    sources, source_id = request["sources"], request["source"]
    ref = source_reference(sources, source_id, context, require_context=True)
    markdown = page_md(ref["url"], request["readback"])
    digest = _digest_text(markdown)
    _digest_matches(digest, sources[source_id]["sha256"], "Page readback")
    return ref, markdown, digest


def _verified_close(receipt, ref, rows):
    _need(receipt["status"] in ACCEPTED_CLOSE, "Use the accepted close receipt")
    session = _text(receipt["session"], "close session ID")
    ordinal = receipt["ordinal"]
    _need(type(ordinal) is int and 0 < ordinal <= len(rows), "Close ordinal is absent from the register")
    _need(rows[ordinal - 1][0] == session, "Session does not match the close register ordinal")
    reference = receipt.get("register_url", receipt.get("url"))
    _need(key(reference) == key(ref["url"]), "Close receipt points at a different register")
    milestone = f"U2-window-{ordinal // 5}" if not ordinal % 5 else None
    _need(receipt.get("milestone_id") == milestone, "Literal milestone does not match the close ordinal")
    replay = receipt.get("replay_writes", receipt.get("writes"))
    if receipt["status"] == "already_closed":
        _need(type(replay) is int and replay == 0, "The receipt does not prove a zero-write readback")
    return {"session": session, "ordinal": ordinal, "milestone_id": milestone,
            "record": rows[ordinal - 1][1]}


def _changed_values(before, after, field):
    old = {evidence_digest(item) for item in before[field]}
    return [item for item in after[field] if evidence_digest(item) not in old]


def _different_excerpts(before, after):
    def signature(item):
        return evidence_digest([item["status"], item["area"], item["excerpt"]])
    earlier = {signature(item) for item in before}
    return [item for item in after if signature(item) not in earlier]


def compare_campaign_checkpoints(request: dict) -> dict:
    """Compare two accepted close receipts against one complete, cited native register readback.

    Supply context, sources, source, readback, before and after. The source
    carries the SHA-256 of the exact register body. The before and after
    descriptors include the original session ID, ordinal, and close receipt status.
    """
    try:
        context = validate_context(request["context"])
        ref, markdown, digest = _complete_page(request, context)
        _, rows = shared_close_state(markdown)
        before, after = (_verified_close(request[name], ref, rows) for name in ("before", "after"))
        _need(after["session"] == context["id"], "Newer close must be the requested checkpoint")
        _need(before["ordinal"] <= after["ordinal"], "Checkpoint receipts are out of chronological order")
        old, new = before.pop("record"), after.pop("record")
        before["fingerprint"], after["fingerprint"] = old["fingerprint"], new["fingerprint"]
        # A different line number in the newer source does not make a repeated fact new.
        additions = _different_excerpts(old["entries"], new["entries"])
        return {
            "status": "compared", "context": context, "source": ref, "readback_sha256": digest,
            "before": before, "after": after,
            "confirmed_excerpts": [item for item in additions if item["status"] == "confirmed"],
            "planning_excerpts": [item for item in additions if item["status"] == "plan"],
            "earlier_appearances": _different_excerpts(new["entries"], old["entries"]),
            "chronology_added": _changed_values(old, new, "chronology"),
            "tags_added": _changed_values(old, new, "tags"),
            "effect_ids_added": _changed_values(old, new, "effect_ids"),
            "session_sources": [old["source"], new["source"]],
            "other_close_count": max(0, after["ordinal"] - before["ordinal"] - 1),
            "comparison_scope": "two accepted close entries", "writes": 0,
        }
    except AUDIT_ERRORS as exc:
        return _invalid(exc)


def _rule(rule, sources, context, field):
    base = rule.get(field)
    _need(type(base) is int, f"Rule must contain the governing integer {field}")
    _need(rule.get("authority") in RULE_AUTHORITIES, "Use RAW, HOUSE, or ADJUDICATED authority")
    return {field: base, "authority": rule["authority"],
            "source": source_reference(sources, rule["source"], context, require_context=True),
            "version": _text(rule["version"], "rule version")}


def _replay_check(operation, arguments, dice):
    sides, count = (20, 1) if operation == "check_35e" else (6, 3)
    _need(isinstance(dice, list) and len(dice) == count and
          all(type(value) is int and 1 <= value <= sides for value in dice),
          f"Supply {count} explicitly sourced d{sides} result(s)")
    values = iter(dice)

    def draw(requested):
        _need(requested == sides, "Captured dice do not match the resolver")
        return next(values)

    run, _ = check_resolver(operation, arguments)
    result = run(draw)
    _need(next(values, None) is None, "Captured dice were not all consumed")
    return result


def preview_ruling_change(request: dict) -> dict:
    """Preview a new check threshold using the same sourced candidate dice for each rule.

    Supply context, sources, operation, current, proposed, clock, effective_at and
    cases. D&D 3.5e comparisons change dc; GURPS comparisons change skill. Final
    receipts are checked for identity and left outside the hypothetical replay.
    """
    try:
        context = validate_context(request["context"])
        sources, operation = request["sources"], request["operation"]
        field_name = CHECK_KEYS[operation]
        old, new = (_rule(request[name], sources, context, field_name) for name in ("current", "proposed"))
        _need(old["version"] != new["version"], "A proposal needs its own rule version")
        clock = _text(request["clock"], "effective clock")
        effective = request["effective_at"]
        _need(type(effective) is int and effective >= 0, "Supply the exact effective tick on the same clock")
        cases, results, seen = request["cases"], [], set()
        _need(isinstance(cases, list), "Supply the candidate cases as a list")
        for case in cases:
            case_id = _text(case["id"], "case ID")
            _need(case_id not in seen, "A case ID appears more than once")
            seen.add(case_id)
            at = case["at"]
            _need(case.get("clock") == clock and type(at) is int and at >= 0,
                  "Candidate is not on the named effective clock")
            ref = source_reference(sources, case["source"], context, require_context=True)
            row = {"id": case_id, "source": ref, "at": at}
            lifecycle = case["lifecycle"]
            if lifecycle in {"archived", "resolved"}:
                receipt = case["receipt"]
                _need(isinstance(receipt, dict) and receipt.get("status") in
                      {"resolved", "closed", "already_closed", "recorded", "already_recorded"},
                      "Archived or resolved case needs its original final receipt")
                original_id = next((receipt[name] for name in ("id", "session", "event_id", "roll_id")
                                    if name in receipt), None)
                _need(_text(original_id, "original receipt identity") == case.get("receipt_id", case_id),
                      "Original receipt belongs to a different case")
                receipt_digest = evidence_digest(receipt)
                _digest_matches(receipt_digest, sources[case["source"]]["sha256"], "Final receipt")
                row.update(status="preserved", receipt_sha256=receipt_digest)
            elif lifecycle in {"prospective", "pending"}:
                if at < effective:
                    row.update(status="before_effective_boundary")
                else:
                    arguments = case["arguments"]
                    _need(isinstance(arguments, dict) and field_name not in arguments,
                          "Take the changing threshold from the two cited rules")
                    before = _replay_check(operation, arguments | {field_name: old[field_name]}, case["dice"])
                    after = _replay_check(operation, arguments | {field_name: new[field_name]}, case["dice"])
                    row.update(status="compared", before=before, after=after,
                               success_changed=before["success"] != after["success"],
                               dice=case["dice"])
            else:
                raise ValueError("Unsupported case lifecycle")
            results.append(row)
        return {"status": "preview", "context": context, "operation": operation, "clock": clock,
                "effective_at": effective, "current": old, "proposed": new,
                "cases": results, "ratification_required": True, "new_dice": 0, "writes": 0}
    except AUDIT_ERRORS as exc:
        return _invalid(exc)


def _delivery_status(receipt):
    status = receipt["status"]
    attempts = receipt.get("write_attempts", 0)
    _need(type(attempts) is int and attempts in {0, 1}, "Invalid original delivery attempt count")
    if status in {"already_closed", "already_recorded"} and attempts == 0:
        return "verified_replay"
    return "verified"


def _close_proof(request, context, ref):
    receipt = request["receipt"]
    _need(receipt["session"] == context["id"], "Close session does not match the checkpoint")
    _need(key(receipt.get("register_url", receipt.get("url"))) == key(ref["url"]),
          "Close receipt points at a different register")
    if receipt["status"] in {"pending", "not_closed", "shared_edit_ready"}:
        return {"status": "pending", "session": receipt["session"]}
    _, markdown, digest = _complete_page(request, context)
    _, rows = shared_close_state(markdown)
    verified = _verified_close(receipt, ref, rows)
    verified["fingerprint"] = verified.pop("record")["fingerprint"]
    ordinal = verified["ordinal"]
    if not ordinal % 5:
        from .gm_close import milestone
        expected = milestone(ordinal // 5, rows[ordinal - 5:ordinal])
        verify_milestone(markdown, expected, ordinal)
        if "milestone_sha256" in receipt:
            _digest_matches(_digest_text(expected), receipt["milestone_sha256"], "Milestone")
        verified["milestone_sha256"] = _digest_text(expected)
    return {"status": _delivery_status(receipt), "readback_sha256": digest} | verified


def _change_proof(request, context, ref):
    event = normalize_event(request["event"])
    receipt = request["receipt"]
    _need((event["universe"], event["lane"], event["session"]) ==
          (context["universe"], context["lane"], context["id"]), "Event belongs to a different checkpoint")
    _need(receipt["event_id"] == event["event_id"], "Receipt belongs to a different event")
    digest = _digest_text(canonical(event))
    _digest_matches(digest, request["confirmation"], "Original recorder confirmation")
    if receipt["status"] in {"preview", "writer_waiting", "incomplete", "pending"}:
        return {"status": "pending", "event_id": event["event_id"], "confirmation": digest}

    _need(receipt["status"] in {"recorded", "already_recorded"}, "Use the private recorder's result")
    _need(key(receipt["url"]) == key(ref["url"]), "Recorder URL does not match the cited receipt")
    page = request["readback"]
    _need(page["object"] == "page" and page_id(page["id"]) == key(ref["url"])
          and key(page["url"]) == key(ref["url"]) and
          page.get("archived") is not True and page.get("in_trash") is not True,
          "Use the current canonical Notion receipt page")
    _need(page["parent"]["type"] == "data_source_id"
          and page_id(page["parent"]["data_source_id"]) == CHANGE_LOG,
          "Receipt is outside the designated Canon Change Log")
    props = properties(page)
    _need(props["Change"] == f"GM event · {event['event_id']}"
          and props["Summary"] == f"GM receipt {digest}\n{event['summary']}"
          and props["Session"] == context["id"] and key(props["Page URL"]) == key(event["source"]),
          "Saved title, fingerprint, or played-source identity differs from the original event")
    expected = {effect["effect_id"]: "applied" if "page_id" in effect else "journaled"
                for effect in event["effects"]}
    on_receipt = receipt.get("writes")
    if on_receipt is None:
        return {"status": "pending", "event_id": event["event_id"], "confirmation": digest,
                "reason": "Canonical page found. Recover the original per-effect recorder receipt."}
    _need(isinstance(on_receipt, list) and len(on_receipt) == len(expected) and
          {row["effect_id"]: row["state"] for row in on_receipt} == expected,
          "Recorder result lacks one exact applied or journaled row per effect")
    return {"status": _delivery_status(receipt), "event_id": event["event_id"],
            "confirmation": digest, "effect_ids": list(expected), "effect_states": expected}


def _ordinary_proof(request, context, ref):
    _, _, digest = _complete_page(request, context)
    original, receipt = request["filing"], request["receipt"]
    result = plan_gm_record(ref["url"], request["readback"], original)
    _need(result["status"] not in {"conflict", "invalid_record"}, "Ordinary filing does not match the saved record")
    recorded_id, checkpoint_id = result["record_id"], context["id"]
    if recorded_id.startswith("https://") and checkpoint_id.startswith("https://"):
        recorded_id, checkpoint_id = key(recorded_id), key(checkpoint_id)
    _need(recorded_id == checkpoint_id, "Ordinary record identity does not match the requested checkpoint")
    _need(key(receipt["page_url"]) == key(ref["url"]) and receipt["record_id"] == result["record_id"]
          and receipt["operation_id"] == result["operation_id"],
          "Ordinary receipt points at a different record or filing")
    if result["status"] == "edit_ready" and receipt["status"] == "edit_ready":
        return {"status": "pending", "record_id": result["record_id"],
                "operation_id": result["operation_id"], "readback_sha256": digest}
    _need(result["status"] == receipt["status"] == "already_recorded"
          and receipt["applied_revision"] == result["applied_revision"],
          "Saved filing does not agree with the delivered revision")
    recovered = plan_gm_record(ref["url"], request["readback"],
                               {"record_id": result["record_id"], "action": "recover"})
    scope = field(recovered["note_markdown"], "Universe / lane / branch").split(" / ", maxsplit=2)
    aliases = {"u2": "universe 2", "u1": "universe 1"}
    written, requested = scope[0].casefold(), context["universe"].casefold()
    _need(len(scope) == 3 and aliases.get(written, written) == aliases.get(requested, requested)
          and scope[1] == context["lane"], "Ordinary filing belongs to a different lane")
    return {"status": _delivery_status(receipt), "record_id": result["record_id"],
            "operation_id": result["operation_id"], "applied_revision": result["applied_revision"],
            "current_revision": result["revision"], "readback_sha256": digest}


def _handoff_contract(packet):
    configured = os.getenv("GM_HANDOFF_BIN")
    executable = "gm-handoff.exe" if os.name == "nt" else "gm-handoff"
    paths = [Path(configured)] if configured else [
        ROOT / "native" / "target" / profile / executable for profile in ("release", "debug")]
    native = next((path for path in paths if path.is_file()), None)
    if native is not None:
        try:
            result = subprocess.run([str(native.resolve()), "-"], input=canonical(packet),
                                    capture_output=True, encoding="utf-8", timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Configured handoff validator could not complete") from exc
        report = json.loads(result.stdout)
        _need(result.returncode == 0 and report.get("status") == "valid" and
              report.get("handoff_id") == packet["handoff_id"],
              "Native handoff contract failed: " + report.get("error", "unexpected result"))
        return "native"
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        return None
    schema = json.loads((ROOT / "schemas" / "gm-handoff" / "v1.schema.json").read_text(encoding="utf-8"))
    error = next(Draft202012Validator(schema).iter_errors(packet), None)
    _need(error is None, f"Handoff contract failed at {error.json_path if error else '$'}")
    return "schema"


def _handoff_proof(request, context, _ref):
    packet = request["receipt"]
    _need((packet["contract"], packet["version"]) == (HANDOFF_CONTRACT, HANDOFF_VERSION),
          "Unknown handoff contract or version")
    campaign = packet["campaign"]
    _need((campaign["universe"], campaign["lane"], packet["session_id"]) ==
          (context["universe"], context["lane"], context["id"]), "Handoff is for a different checkpoint")
    digest = evidence_digest(packet)
    _digest_matches(digest, request["sources"][request["source"]]["sha256"], "Handoff")
    validator = _handoff_contract(packet)
    result = {"status": "pending", "handoff_id": packet["handoff_id"],
              "packet_sha256": digest, "validator": validator}
    if validator is None:
        return result | {"reason": "Handoff contract validator unavailable"}

    refs = {row["id"]: row["ref"] for row in packet["sources"]}
    _need(len(refs) == len(packet["sources"]), "Duplicate handoff source identity")
    for row in packet["sources"]:
        reference = _text(row["ref"], "handoff source reference")
        if "://" in reference or reference.startswith("fixture:"):
            source_reference({row["id"]: {"kind": "handoff_source", "url": reference,
                                          "locator": row["locator"]}}, row["id"], context)
    scoped = packet["confirmed"] + packet["plans"] + packet["custody"] + packet["knowledge"]
    scoped += packet["rolls"] + packet["effects"]
    scoped += [row for row in (packet["clock"], packet["close"])
               if row and ("status" not in row or row["status"] != "open")]
    scoped += [row["balance"] for row in packet["effects"] if "balance" in row]
    _need(all(row["source"] in refs for row in scoped), "Handoff refers to an unknown source")
    _need(campaign["mode"] == "synthetic" or not any(ref.startswith("fixture:") for ref in refs.values()),
          "Live handoff cites a synthetic source")
    roll_ids = {row["roll_id"] for row in packet["rolls"]}
    effect_ids = {row["effect_id"] for row in packet["effects"]}
    _need(len(roll_ids) == len(packet["rolls"]) and len(effect_ids) == len(packet["effects"]) and
          all("roll_id" not in row or row["roll_id"] in roll_ids for row in packet["effects"]),
          "Handoff has duplicate IDs or an effect with an unknown roll")

    close = packet["close"]
    pending = []
    if close["status"] == "verified":
        _need(close["session"] == packet["session_id"], "Handoff close is for a different session")
        proof_request = request.get("close_proof")
        if proof_request is None:
            pending.append("close readback")
        else:
            _need(proof_request.get("format") == "session_close", "Supply an independent close proof")
            proof = verify_cross_gm_receipt(proof_request)
            _need(proof.get("status") in {"verified", "verified_replay"}
                  and proof["context"] == context and proof["format"] == "session_close"
                  and key(proof["source"]["url"]) == key(refs[close["source"]])
                  and proof["ordinal"] == close["ordinal"] and proof["milestone_id"] == close["milestone_id"],
                  "Handoff's close differs from the verified close receipt")
    elif close["status"] == "pending":
        pending.append("pending close")

    proofs = request.get("effect_proofs", {})
    for row in packet["effects"]:
        effect_id = row["effect_id"]
        if row["status"] == "pending":
            pending.append(effect_id)
        if row["status"] != "applied":
            continue
        receipt = row["receipt"]
        _need(receipt["event_id"] == row["event_id"] and receipt["url"] == refs[row["source"]]
              and [item["state"] for item in receipt["writes"] if item["effect_id"] == effect_id] == ["applied"],
              "Handoff's applied effect is missing its matching recorder receipt")
        proof_request = proofs.get(effect_id)
        if proof_request is None:
            pending.append(effect_id)
            continue
        _need(proof_request.get("format") == "campaign_change", "Supply an independent recorder proof")
        proof = verify_cross_gm_receipt(proof_request)
        _need(proof.get("status") in {"verified", "verified_replay"}
              and proof["context"] == context and proof["format"] == "campaign_change"
              and key(proof["source"]["url"]) == key(receipt["url"]) and proof["event_id"] == row["event_id"]
              and proof["effect_states"].get(effect_id) == "applied",
              "Handoff's applied effect differs from the verified recorder receipt")
    if not pending:
        result["status"] = "verified"
    return result | {"pending": pending, "scope": "handoff contract and supplied settlement evidence"}


def verify_cross_gm_receipt(request: dict) -> dict:
    """Verify a close, campaign change, ordinary filing, or handoff from cited readback.

    Supply context, sources, source, format, and the actual receipt. Each format
    accepts its native evidence. The outcome distinguishes initial delivery,
    a readback replay, pending proof, and a conflicting or malformed request.
    """
    try:
        context = validate_context(request["context"])
        ref = source_reference(request["sources"], request["source"], context, require_context=True)
        name = request["format"]
        verify = {
            "session_close": _close_proof, "campaign_change": _change_proof,
            "ordinary_record": _ordinary_proof, "handoff": _handoff_proof,
        }.get(name)
        _need(verify is not None, "Unsupported cross-GM receipt format")
        report = verify(request, context, ref)
        return report | {"format": name, "context": context, "source": ref, "writes": 0}
    except AUDIT_ERRORS as exc:
        return _invalid(exc)
