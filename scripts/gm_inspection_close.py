"""Inspect the original scope of a partially filed close without calling writers."""

import json
import re
from .gm_close import digest, reconcile_session_close, session_section
from .gm_milestone_view import verify_milestone
from .gm_ordinary_writer import field, key, normalized, page_md, plan_gm_record
from .gm_recorder import normalize_event
from .gm_shared_close import plan as plan_shared_close
from .gm_table_audit import AUDIT_ERRORS, verify_cross_gm_receipt
from .gm_table_evidence import evidence_digest, object_fields, require, source_reference, text, validate_context
from .gm_workflow_sources import _page_key, notion


REVIEW_KEYS = {"session", "heading", "source", "master_markdown", "register_url", "played", "reviewed"}
REVIEW_OPTIONAL_KEYS = {"claims", "changes", "rolls", "universe", "source_first_line", "clock_metadata_version"}
DESTINATIONS = {
    "master_log": set(), "shared_register": set(), "ordinary_record": {"filing"},
    "campaign_change": {"event"}, "session_log": {"page_url", "markdown_sha256"},
    "prose_scene": {"page_url", "session_log_url", "markdown_sha256"},
}
SESSION_LOGS = "a5071385-7349-4405-a749-197f9a616d7d"
PROSE_SCENES = "cc6940d9-8ccd-42f0-b71e-b8c593c5b035"
BOUNDARY = {"writes": 0, "rolls": 0, "time_advance": 0}


def _match_digest(actual, expected, label):
    require(isinstance(expected, str) and re.fullmatch(r"[a-f0-9]{64}", expected) and actual == expected,
            f"{label} differs from its cited SHA-256")


def _notion_markdown(ref, readback):
    if ref["kind"] == "notion_page":
        markdown = page_md(ref["url"], readback)
    else:
        object_fields(readback, {"url", "markdown", "complete"})
        require(readback["url"] == ref["url"] and readback["complete"] is True,
                "Read the entire named master log at its original locator")
        markdown = readback["markdown"]
    require(isinstance(markdown, str), "The cited source needs its exact Markdown readback")
    return markdown


def _reviewed_close(packet, context):
    require(validate_context(packet["context"]) == context, "Reviewed package belongs to another checkpoint")
    close = packet["close"]
    object_fields(close, REVIEW_KEYS, REVIEW_OPTIONAL_KEYS)
    require(close["played"] is True and close["reviewed"] is True
            and isinstance(close["master_markdown"], str) and close["master_markdown"].strip(),
            "Recover the exact original reviewed, played close and its captured master text")
    require(context["universe"] == close.get("universe", "Universe 2") == "Universe 2",
            "The shared close register is only for Universe 2")
    first = close.get("source_first_line", 1)
    version = close.get("clock_metadata_version", 0)
    require(type(first) is int and 1 <= first <= 1_000_000, "The original source locator must be a valid line number")
    require(type(version) is int and version in {0, 1}, "Unknown portable close clock format")
    native = {k: v for k, v in close.items() if k not in {"source_first_line", "clock_metadata_version"}}
    if first > 1:
        native["master_markdown"] = "\n" * (first - 1) + native["master_markdown"]
    checked = reconcile_session_close(**native, save=False)
    require(checked.get("session") == context["id"], "Original session ID differs from the checkpoint")
    require(checked["status"] == "preview", "The original close cannot be independently reconciled")
    _, section = session_section(close["master_markdown"], close["heading"])
    require(len(section) > 1 and not re.search(
        r"\b(?:prep|preparation|unplayed|hypothetical|rehearsal)\b", section[0], re.I
    ), "The selected heading is unplayed or empty")
    return close, checked["record"], section


def _destination_order(destinations):
    require(isinstance(destinations, list) and 2 <= len(destinations) <= 40,
            "Supply the original inventory of two to forty close destinations")
    by_id, kinds, dependencies = {}, {}, {}
    for target in destinations:
        require(isinstance(target, dict) and target.get("kind") in DESTINATIONS,
                "A reviewed destination needs a supported native format")
        kind, name = target["kind"], target["id"]
        optional = {"after", "before_markdown_sha256"} if kind in {"session_log", "prose_scene"} else {"after"}
        object_fields(target, {"id", "kind", "source"} | DESTINATIONS[kind], optional)
        require(text(name) and name not in by_id, "Destination IDs must be stable and distinct")
        after = target.get("after", [])
        require(isinstance(after, list) and all(text(prior) for prior in after) and len(set(after)) == len(after),
                "Each dependencies list must contain only original destination IDs")
        by_id[name], dependencies[name] = target, set(after)
        kinds.setdefault(kind, []).append(name)
    for kind in ("master_log", "shared_register"):
        require(len(kinds.get(kind, [])) == 1, f"Supply exactly one reviewed {kind} destination")
    master, register = kinds["master_log"][0], kinds["shared_register"][0]
    for name, after in dependencies.items():
        require(after <= by_id.keys() and name not in after, "A destination depends on an unknown or identical ID")
        if name != master:
            after.add(master)
    dependencies[register].update(kinds.get("campaign_change", []))
    identities = []
    for target in by_id.values():
        kind = target["kind"]
        if kind == "ordinary_record":
            identities.append((kind, target["filing"]["operation_id"]))
        elif kind == "campaign_change":
            identities.append((kind, target["event"]["event_id"]))
            identities.extend(("effect", effect["effect_id"]) for effect in target["event"]["effects"])
        elif kind in {"session_log", "prose_scene"}:
            identities.append(("native_page", key(target["page_url"])))
    require(len(identities) == len(set(identities)), "The original destination list repeats a native operation or effect")
    ordered, seen = [], set()
    while len(ordered) < len(by_id):
        name = next((name for name, after in dependencies.items() if name not in seen and after <= seen), None)
        require(name is not None, "The original destination dependencies contain a cycle")
        ordered.append(by_id[name])
        seen.add(name)
    return ordered


def _register_row(ref, source, readback, context, close, record):
    require(ref["kind"] == "notion_page" and key(ref["url"]) == key(close["register_url"]),
            "Use the exact original shared close register")
    markdown = _notion_markdown(ref, readback)
    read_digest = digest(markdown)
    _match_digest(read_digest, source["sha256"], "Shared register readback")
    native = plan_shared_close(close["register_url"], markdown, context["id"], record)
    status = native["status"]
    details = {"native_status": status, "record_id": context["id"], "readback_sha256": read_digest}
    if status == "shared_edit_ready":
        details.update(ordinal=native["ordinal"], milestone_id=native["milestone_id"],
                       next_tool="reconcile_session_close")
        return details | {"status": "missing", "ordinal_is_provisional": True}
    if status != "already_closed":
        return details | {"status": "conflict", "reason": native.get("error", "The native close does not replay")}
    details.update(ordinal=native["ordinal"], milestone_id=native.get("milestone_id"))
    if details["milestone_id"]:
        verify_milestone(markdown, native["milestone_markdown"], native["ordinal"])
        details["milestone_sha256"] = digest(native["milestone_markdown"])
    return details | {"status": "verified"}


def _ordinary_row(target, ref, source, readback, context):
    require(ref["kind"] == "notion_page", "An ordinary record needs its assigned Notion page")
    md = _notion_markdown(ref, readback)
    _match_digest(digest(md), source["sha256"], "Ordinary record readback")
    filing = target["filing"]
    require(filing["action"] in {"file", "amend", "adopt"}, "Use the original ordinary filing action")
    note = filing.get("note_markdown")
    if filing["action"] == "adopt":
        note = plan_gm_record(ref["url"], readback, {"record_id": filing["record_id"], "action": "recover"}).get("note_markdown")
    require(isinstance(note, str) and note, "Recover the exact reviewed ordinary note")
    scope = field(note, "Universe / lane / branch").split(" / ", 2)
    require(len(scope) == 3 and scope[0].casefold() in {"u2", "universe 2"} and scope[1] == context["lane"],
            "Ordinary filing belongs to a different universe or lane")
    result = plan_gm_record(ref["url"], readback, filing)
    native = result["status"]
    row = {"native_status": native, "record_id": result.get("record_id"),
           "operation_id": result.get("operation_id"), "readback_sha256": digest(md)}
    if native == "edit_ready":
        return row | {"status": "missing", "next_tool": "plan_gm_record"}
    if native == "already_recorded":
        return row | {"status": "verified", "applied_revision": result["applied_revision"]}
    return row | {"status": "conflict", "reason": result.get("reason", "Use the original planned filing")}


def _recorder_row(target, ref, source, readback, context):
    event = normalize_event(target["event"])
    require((event["universe"], event["lane"], event["session"]) ==
            (context["universe"], context["lane"], context["id"]), "Recorder event is for a different checkpoint")
    # Only the recorder has enough durable state to distinguish a failed write
    # from a lost acknowledgement or a later change to the same property.
    if "page" not in readback or "receipt" not in readback:
        return {"status": "coverage_needed", "record_id": event["event_id"],
                "reason": "Recover the original recorder receipt and its canonical Notion page"}
    object_fields(readback, {"page", "receipt"})
    page = readback["page"]
    read_digest = evidence_digest(readback)
    _match_digest(read_digest, source["sha256"], "Recorder page and original receipt readback")
    verified = verify_cross_gm_receipt({
        "format": "campaign_change", "context": context, "sources": {target["source"]: source},
        "source": target["source"], "readback": page, "receipt": readback["receipt"],
        "event": event, "confirmation": evidence_digest(event),
    })
    row = {"record_id": event["event_id"], "readback_sha256": read_digest, "native_status": verified["status"]}
    if verified["status"] in {"verified", "verified_replay"}:
        return row | {"status": "verified", "effect_ids": verified["effect_ids"]}
    if verified["status"] == "pending":
        return row | {"status": "coverage_needed", "reason": "The native recorder has not verified settlement"}
    return row | {"status": "conflict", "reason": verified.get("reason", "Original effect proof differs")}


def _native_log_row(target, ref, source, readback, context):
    from .gm_notion import page_id, properties

    require(ref["kind"] == "notion_page" and key(ref["url"]) == key(target["page_url"]),
            "Use the originally assigned native page")
    object_fields(readback, {"page", "body"})
    page = readback["page"]
    _match_digest(evidence_digest(readback), source["sha256"], "Native log page and Markdown readback")
    kind = target["kind"]
    collection = SESSION_LOGS if kind == "session_log" else PROSE_SCENES
    require(page_id(page["id"]) == key(ref["url"]) and page.get("object") == "page"
            and page.get("archived") is False and page.get("in_trash") is False
            and page["parent"]["type"] == "data_source_id" and page_id(page["parent"]["data_source_id"]) == collection,
            "Native page identity, active state, or parent data source differs")
    fields = properties(page)
    if kind == "session_log":
        require(fields["Global Seq"] == context["id"], "Native Global Seq belongs to another session")
    else:
        require(fields["Session"] == context["id"] and fields["Session Log"] == {
            "page_ids": [key(target["session_log_url"])], "has_more": False,
        }, "Prose scene does not link the original session log")
    markdown = _notion_markdown(ref, readback["body"])
    actual = digest(normalized(markdown))
    expected = target["markdown_sha256"]
    require(isinstance(expected, str) and re.fullmatch(r"[a-f0-9]{64}", expected),
            "Reviewed native Markdown needs its exact SHA-256")
    details = {"record_id": ref["url"], "readback_sha256": source["sha256"]}
    if actual == expected:
        return details | {"status": "verified"}
    if actual == target.get("before_markdown_sha256"):
        return details | {"status": "missing", "next_tool": "Session-End Protocol v3, exact original page"}
    return details | {"status": "conflict", "reason": "Native content differs from both reviewed revisions"}


def _inspect_readback(target, context, sources, readbacks, close, record, section):
    source = sources[target["source"]]
    ref = source_reference(sources, target["source"], context, require_context=True)
    row = {"destination_id": target["id"], "kind": target["kind"], "source": ref}
    readback = readbacks.get(target["id"])
    if readback is None:
        return row | {"status": "coverage_needed", "reason": "Read the exact original destination"}
    try:
        kind = target["kind"]
        if kind == "master_log":
            require(close["source"] in {ref["url"], ref["locator"]}, "Different master source than the reviewed close")
            markdown = _notion_markdown(ref, readback)
            read_digest = digest(markdown)
            _match_digest(read_digest, source["sha256"], "Master log readback")
            first, actual = session_section(markdown, close["heading"])
            require(actual == section and first + 1 == record["range"][0],
                    "Exact reviewed master-log section or locator has changed")
            result = {"status": "verified", "record_id": context["id"], "readback_sha256": read_digest}
        elif kind == "shared_register":
            result = _register_row(ref, source, readback, context, close, record)
        elif kind == "ordinary_record":
            result = _ordinary_row(target, ref, source, readback, context)
        elif kind == "campaign_change":
            result = _recorder_row(target, ref, source, readback, context)
        else:
            result = _native_log_row(target, ref, source, readback, context)
        return row | result
    except AUDIT_ERRORS as exc:
        return row | {"status": "conflict", "reason": str(exc)}


def inspect_partial_close(request: dict) -> dict:
    """Verify an interrupted close's original native destinations and list safe next steps.

    Use the original reviewed close, stable IDs, exact readbacks and their digests.
    Keep uncertain deliveries on hold. This operation never applies any edit.
    """
    try:
        object_fields(request, {"context", "sources", "review", "readbacks"})
        context, sources, review = validate_context(request["context"]), request["sources"], request["review"]
        object_fields(review, {"source", "packet"})
        ref = source_reference(sources, review["source"], context, require_context=True)
        packet = review["packet"]
        object_fields(packet, {"context", "close", "destinations"})
        review_sha = evidence_digest(packet)
        _match_digest(review_sha, sources[review["source"]]["sha256"], "Original reviewed package")
        close, record, section = _reviewed_close(packet, context)
        ordered, readbacks = _destination_order(packet["destinations"]), request["readbacks"]
        require(isinstance(readbacks, dict) and readbacks.keys() <= {target["id"] for target in ordered},
                "Readbacks must belong to original reviewed destinations")
        rows = [_inspect_readback(target, context, sources, readbacks, close, record, section) for target in ordered]
        states = {row["status"] for row in rows}
        status = ("needs_reconciliation" if "conflict" in states else "coverage_needed" if "coverage_needed" in states
                  else "resume_ready" if "missing" in states else "verified_complete")
        resume = [{k: row[k] for k in ("destination_id", "record_id", "source", "next_tool")}
                  | ({"operation_id": row["operation_id"]} if "operation_id" in row else {})
                  for row in rows if row["status"] == "missing"] if status == "resume_ready" else []
        return {"status": status, "context": context, "review_source": ref, "review_sha256": review_sha,
                "close_fingerprint": record["fingerprint"], "destinations": rows,
                "resume_plan": resume, "authorization": "read_only", **BOUNDARY}
    except AUDIT_ERRORS as exc:
        return {"status": "invalid_request", "reason": str(exc), "resume_plan": [], **BOUNDARY}


def _native_properties(raw):
    if not isinstance(raw, str):
        return {}
    try:
        properties = json.loads(raw)
    except ValueError:
        return {}
    return properties if isinstance(properties, dict) else {}


def hosted_close_coverage(request, opened, bindings, native_properties=None):
    """Check the exact original review and destination readback against host-opened text.

    ``opened`` maps source IDs to authenticated page Markdown. ``bindings`` is
    the router's independently confirmed verbatim source excerpt for each ID.
    An original review can appear as JSON or a standalone JSON code block.
    """
    review = request.get("review")
    if not isinstance(review, dict) or not isinstance(review.get("packet"), dict):
        return ["Recover the original reviewed close packet"]
    packet = review["packet"]
    packet_text = bindings.get(review.get("source"), "")
    fenced = re.fullmatch(r"(?:```|~~~)(?:json)?\s*\n([\s\S]*?)\n(?:```|~~~)", packet_text.strip(), re.IGNORECASE)
    try:
        original = json.loads(fenced[1] if fenced else packet_text)
    except (ValueError, TypeError):
        original = None
    if not isinstance(original, dict) or evidence_digest(original) != evidence_digest(packet):
        return ["Original reviewed close JSON did not match its authenticated source"]
    holds, native_properties = [], native_properties or {}
    try:
        for target in _destination_order(packet["destinations"]):
            identifier, source_id = target["id"], target["source"]
            readback = request["readbacks"].get(identifier)
            if readback is None:
                continue
            kind = target["kind"]
            source = request["sources"][source_id]
            original_properties = _native_properties(native_properties.get(source_id))
            if kind == "campaign_change":
                if "receipt" in readback and "page" in readback:
                    event = normalize_event(target["event"])
                    summary = f"GM receipt {evidence_digest(event)}\n{event['summary']}"
                    if (normalized(original_properties.get("Summary", "")) != normalized(summary)
                            or original_properties.get("Change") != f"GM event · {event['event_id']}"
                            or original_properties.get("Session") != event["session"]):
                        holds.append(f"{identifier}: canonical event properties differ from the original recorder proof")
            else:
                candidate = readback["body"] if kind in {"session_log", "prose_scene"} else readback
                if _notion_markdown(source, candidate) != opened[source_id]:
                    holds.append(f"{identifier}: complete readback differs from the opened destination")
                if kind in {"session_log", "prose_scene"}:
                    session_field = "Global Seq" if kind == "session_log" else "Session"
                    if original_properties.get(session_field) != request["context"]["id"]:
                        holds.append(f"{identifier}: original native session identifier differs")
    except AUDIT_ERRORS:
        holds.append("One or more destination readbacks could not be bound to an opened original")
    return holds


def attest_partial_close_inputs(inputs, pages, bindings):
    """Reject a hosted packet that substitutes typed evidence for opened originals."""
    opened, native_props = {}, {}
    for source_id, source in inputs["sources"].items():
        identifier = _page_key(source["url"])
        require(identifier is not None, "Hosted partial-close evidence requires its exact Notion source page")
        page = pages.get(notion(identifier), {})
        require(page.get("complete") is True and isinstance(page.get("text"), str),
                "Read the complete original close source and destinations")
        opened[source_id] = page["text"]
        native_props[source_id] = page.get("native_properties")
    holds = hosted_close_coverage(inputs, opened, bindings, native_props)
    require(not holds, holds[0] if holds else "Close readbacks verified")
