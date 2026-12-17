"""Read-only recovery, deferred checks, and disclosure at an exact GM checkpoint."""

import hashlib
import html
import json
import re

from .gm_catalog import _markdown_link_labels, norm
from .gm_s076_router import _freeze, _roles
from .gm_s076_sources import _project_page
from .gm_table_agency import check_player_knowledge
from .gm_table_audit import verify_cross_gm_receipt
from .gm_table_dispatch import SCOPE_FIELDS, cited, scope, trace_dispatch_delivery
from .gm_table_evidence import (
    evidence_digest, integer, object_fields as fields, require, source_reference, text,
    unique_text_list, validate_context,
)
from .gm_workflow_sources import PAGES, _exact_lane, _page_key, _span_row, notion, workflow_lane


EFFECTS = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False,
           "writes_authorized": False}
SESSION = re.compile(r"\bS\d{3,}\b", re.I)
HTML = re.compile(r"<[^>]+>")
NATIVE_DAY = re.compile(r"\bday (\d+)(?: (\d+ [a-z]+ \d+ dr))?\b")
S076_LANDING_TRIGGER = notion("413e821484b08144a42bcd42360e376f")
JORMUN_PARLEY_RULING = notion("3c9e821484b081a6a337f2b348d339b9")
JORMUN_PARLEY_STATE = notion("34ce821484b081b4b88cdbf89c96c6c2")
JORMUN_RED_SEASON_STATE = notion("42ce821484b081499860d6144c2ddf82")


def _result(status, **result):
    body = {"status": status, **result, **EFFECTS}
    return body | {"receipt_sha256": evidence_digest(body)}


def _plain(value):
    return html.unescape(HTML.sub("", value or "")).strip()


def _read_page(read, pages):
    packet = pages[read["url"]]
    require(read.get("complete") is True and packet.get("complete") is True
            and hashlib.sha256(packet["text"].encode()).hexdigest() == read.get("sha256"),
            "Governing page does not match its complete read receipt")
    return packet


def _properties(packet):
    raw = packet.get("native_properties", {})
    values = json.loads(raw) if isinstance(raw, str) else raw
    require(isinstance(values, dict), "Native Notion properties must be a complete object")
    return values


def _resume_pointer(context, authority, pages):
    lane_key = workflow_lane(context["lane"])
    reads = {row["role"]: row for row in authority["reads"] if row.get("complete") is True}
    read = reads["lane"]
    labels = {}
    for name in ("lane_router", "resume_router"):
        require(reads[name]["url"] == PAGES[name], "Wrong governing router identity")
        router = _read_page(reads[name], pages)
        labels[name] = [row | {"id": identifier} for row in _markdown_link_labels(router["text"])
                        if (identifier := _page_key(row["url"]))]
    index, matches = _exact_lane(lane_key, labels)
    require(matches == {_page_key(read["url"])}, "The live router does not identify this exact lane card")
    index_ref = reads[index]
    card = _read_page(read, pages)
    return lane_key, reads, index_ref, read, card, labels[index]


def resume_extra_sources(context, authority, pages):
    """Identify fixed live readers only after confirming their governing lane card."""
    try:
        lane, _, _, _, card, _ = _resume_pointer(context, authority, pages)
        original = norm(card["text"])
        if lane == "arik hell" and "post s076 recovery boot" in original and "gorge team landing" in original:
            return {"s076_landing_trigger": S076_LANDING_TRIGGER}
        if lane == "jormun" and "3c9e8214 84b0 81a6" in original and "restaged parley authority" in original:
            links = {_page_key(ref["url"]) for ref in _markdown_link_labels(card["text"])}
            result = {"jormun_parley_ruling": JORMUN_PARLEY_RULING,
                      "jormun_parley_state": JORMUN_PARLEY_STATE}
            if _page_key(JORMUN_RED_SEASON_STATE) in links:
                result["jormun_red_season_state"] = JORMUN_RED_SEASON_STATE
            return result
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        pass
    return {}


def _linked_trigger(source, doc, lane):
    fields = _properties(doc)
    if not all(fields.get(name) for name in ("Trigger", "Status", "userDefined:ID")):
        return None
    require(any(norm(arc) == lane for arc in fields.get("Arc", [])),
            "The linked trigger is not scoped to the governing lane")
    return {"id": fields["userDefined:ID"], "title": _plain(fields["Trigger"]),
            "recorded_status": fields["Status"], "clock": fields.get("Clock"),
            "check_at": fields.get("Check At", []), "condition": _plain(fields.get("Fires When")),
            "ruling_notes": _plain(fields.get("Notes")), "recorded_fired_log": _plain(fields.get("Fired log")),
            "source": source["url"], "properties_sha256": evidence_digest(fields)}


def _trigger_coverage(links):
    return {"status": "linked_records_only" if links else "unread", "linked_record_count": len(links),
            "full_trigger_register_checked": False, "full_deferred_dice_checked": False,
            "interpretation": "Recorded trigger state only. Each due check needs the lane's own query and exact phase."}


def _span_resume(index, read, card, links, snapshots):
    span_links = [row for row in links if row["id"] == _page_key(read["url"]) and _span_row(row)]
    require(len(span_links) == 1, "The Span router must expose one exact checkpoint row")
    line = _plain(span_links[0]["line"])
    anchored = re.search(r"\bclosed\s+[^.|]+?\(\s*(S\d{3,})\s*\)", line, re.I)
    title = SESSION.match(card.get("title", ""))
    require(anchored and title and anchored[1].upper() == title[0].upper(),
            "The Span router and log disagree on the accepted close")
    properties = _properties(card)
    require(properties.get("Global Seq", title[0]).upper() == title[0].upper(),
            "The Span log's session property conflicts with the accepted close")
    position = line.strip("|").split("|")[1].strip()
    boundary = position.split(". Isolated lane;", maxsplit=1)[0]
    scene_lines = [_plain(row) for row in card["text"].splitlines() if row.strip()]
    active_index = next((i for i, row in enumerate(scene_lines) if norm(row) == "active clocks"), None)
    held = []
    if active_index is not None:
        for row in scene_lines[active_index + 1:]:
            if row.startswith("#"):
                break
            held.extend({"record": part.strip(), "source": read["url"], "locator": "Active clocks"}
                        for part in row.split("·") if re.search(r"\b(?:held|undecided|not yet told)\b", part, re.I))
    calls = [trigger for source, doc in snapshots if (trigger := _linked_trigger(source, doc, "arik span"))]
    roster = _plain(properties.get("NPCs Involved"))
    first_reference = roster.partition("Referenced:")
    scene_roles = [(row.split(".", 1)[0], re.split(r"(?<=[.;])\s+", row)) for row in scene_lines
                   if re.match(r"^T\d+\s+—", row) and not re.search(r"\bSTRUCK\b", row)]
    actors = []
    for label, group in (("involved", first_reference[0]), ("referenced", first_reference[2])):
        for row in group.strip().rstrip(".").split(";"):
            name = row.strip()
            if not name:
                continue
            alias = norm(re.split(r"\s|/", name, maxsplit=1)[0])
            evidence = [{"record": segment, "source": read["url"], "locator": heading}
                        for heading, segments in scene_roles for segment in segments[1:]
                        if alias and alias != "the" and alias in norm(segment).split()][:2]
            actors.append({"record": name, "scope": label, "source": read["url"],
                           "locator": "NPCs Involved", "role_evidence": evidence})
    # The current router and ruled callout supersede the original session log's legacy date and XP.
    ruled = [row for row in scene_lines if re.match(r"^- (?:XP:|Fatigue\b|The lair\b|Tempest\b|Empyrean:|When:)", row)]
    opening = _plain(properties.get("Next Session Hooks"))
    return {"checkpoint_id": title[0].upper(), "checkpoint_state": "accepted_close", "boundary": boundary,
            "boundary_source": index["url"], "roles": actors, "held_events": held, "linked_triggers": calls,
            "rulings": [{"record": row, "source": read["url"], "locator": "Ruled callout"} for row in ruled],
            "next_decision": {"first_recorded_choice": opening.split(";", 1)[0],
                              "recorded_hooks": opening, "source": read["url"],
                              "authority": "Apply the ruled callout to legacy hooks.",
                              "locator": "Next Session Hooks"} if opening else None,
            "missing": [label for label, available in (("scoped trigger properties", calls),
                        ("recorded roles", actors), ("held events", held),
                        ("recorded next-decision hooks", opening)) if not available]}


def _other_resume(lane, index, read, card, snapshots):
    if lane == "arik hell" and any("recovered canon close" in norm(doc.get("title", "")) for _, doc in snapshots):
        def recovered(item, data):
            return _project_page(item["url"], {"url": item["url"], "title": data["title"],
                                                "text": data["text"], "complete_section": True})

        pages = {item["url"]: recovered(item, data) for item, data in snapshots}
        pages["lane"] = recovered(read, card)
        frozen, _, closing = _freeze({"pages": pages})
        closing_page = pages[frozen["sources"]["recovered_close"]]
        marker = SESSION.search(closing_page["title"])
        require(marker, "Recoverable freeze is missing an exact session identity")
        roles = _roles(closing)
        return {"checkpoint_id": marker[0].upper(), "checkpoint_state": "frozen_opening",
                "boundary": frozen["at"], "boundary_source": frozen["sources"]["recovered_close"],
                "roles": roles, "next_decision": {"recorded_opening": frozen["opening_state"],
                                                 "source": frozen["sources"]["recovered_close"]},
                "held_events": [{"record": row, "source": frozen["sources"]["recovery_boot"]}
                                for row in frozen["boundary"]],
                "missing": ["full S076 trigger and deferred-dice readbacks through the dedicated recovery route"]}
    title = SESSION.search(card.get("title", ""))
    boundary_lines = [row for raw in card["text"].splitlines() if (row := _plain(raw))
                      and re.match(r"(?:[#* ]*)exact (?:live freeze|resume point|scene boundary)\b", row, re.I)]
    markers = {match[0].upper() for line in boundary_lines for match in SESSION.finditer(line)}
    if title:
        markers.add(title[0].upper())
    require(len(markers) == 1 and len(boundary_lines) == 1, "Current lane lacks one explicit resume checkpoint")
    return {"checkpoint_id": next(iter(markers)), "checkpoint_state": "recorded_boundary",
            "boundary": boundary_lines[0], "boundary_source": read["url"], "roles": [], "held_events": [],
            "next_decision": None, "missing": ["recorded roles", "held events", "verified next decision"]}


def _phase_zero_rolls(lines, source):
    start = next((i for i, line in enumerate(lines) if norm(line) == "triggered deferred dice"), None)
    if start is None:
        return []
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("#"):
            break
        columns = [part.strip() for part in line.strip("|").split("|", maxsplit=2)]
        if line.startswith("|") and len(columns) == 3 and re.fullmatch(r"\d+(?:\s*[,=+]\s*\d+)*", columns[1]):
            rows.append({"check": columns[0], "recorded_roll": columns[1], "recorded_result": columns[2],
                         "source": source, "locator": "Triggered Deferred Dice"})
    return rows


def _shivan_resume(card, reads, pages):
    read = reads["shivan_phase_zero"]
    original = _read_page(read, pages)
    native = _properties(original)
    session = SESSION.match(original.get("title", ""))
    require(session and native.get("Global Seq") == session[0].upper()
            and norm(native.get("Lane", "")) == "shivan" and native.get("Status") == "In Progress",
            "The linked Phase 0 has no matching in-progress Shi’van session identity")
    require(_page_key(PAGES["session_logs"]) in original.get("ancestor_page_ids", []),
            "Use the authenticated original Phase 0 from the session logs")
    day = NATIVE_DAY.search(norm(native.get("In-Game Date", "")))
    card_day = NATIVE_DAY.search(norm(card.get("title", "")))
    require(day and card_day and day.groups() == card_day.groups() and "nethpranter" in norm(original["title"]),
            "The linked Phase 0 does not agree with the governed cellar and native clock")
    lines = [_plain(line) for line in original["text"].splitlines()]
    freeze = [line for line in lines if "scene frozen at her decision point" in norm(line)
              and "not resolved" in norm(line)]
    no_reroll = [line for line in lines if "logged at roll time" in norm(line) and "no rerolls" in norm(line)]
    require(len(freeze) == len(no_reroll) == 1, "The original does not establish a single still-frozen Phase 0 decision")
    owed = [line for line in lines if norm(line).startswith("still owed at this open ")]
    held = [{"record": line, "source": read["url"], "locator": "Recorded Phase 0 duties"} for line in owed]
    roles = [{"record": item.strip(), "source": read["url"], "locator": "NPCs Involved"}
             for item in _plain(native.get("NPCs Involved")).split(",") if item.strip()]
    require(roles and text(native.get("Next Session Hooks")), "The current Phase 0 lacks the exact roles or decision slate")
    return {"checkpoint_id": session[0].upper(), "checkpoint_state": "frozen_phase_zero",
            "boundary": native["In-Game Date"] + " · Nethpranter holding cellar", "boundary_source": read["url"],
            "roles": roles, "held_events": held, "next_decision": {"recorded_opening": freeze[0],
            "recorded_hooks": _plain(native["Next Session Hooks"]), "source": read["url"]},
            "phase_zero_readback": {"recorded": True, "reroll_allowed": False, "record": no_reroll[0],
                                    "recorded_rolls": _phase_zero_rolls(lines, read["url"]),
                                    "source": read["url"], "earlier_pointer_source": reads["lane"]["url"]},
            "missing": ["full Shi’van trigger and deferred-dice register readbacks"]}


def _jormun_resume(read, card, reads, pages):
    require({"jormun_parley_ruling", "jormun_parley_state"} <= reads.keys(),
            "Open the exact owner ruling and restaged parley authority named by the lane card")
    ruling = reads["jormun_parley_ruling"]
    original = _properties(_read_page(ruling, pages))
    require(ruling["url"] == JORMUN_PARLEY_RULING and original.get("Entry ID") == "LOG-767"
            and original.get("Author") == "Chad" and not original.get("Superseded By")
            and "replayed" in norm(original.get("Summary", "")), "The opened entry is not the controlling owner replay ruling")
    opening = reads["jormun_parley_state"]
    parley = _read_page(opening, pages)
    require(opening["url"] == JORMUN_PARLEY_STATE and "replayed fresh" in norm(parley["text"]),
            "The restaged parley does not corroborate the owner ruling")
    boundaries = [_plain(line) for line in card["text"].splitlines()
                  if norm(_plain(line)).startswith("exact resume point replay session 16 ")]
    require(len(boundaries) == 1, "The current Jörmun card must identify one exact local replay boundary")
    held = [{"record": _plain(line), "source": opening["url"], "locator": "Still unplayed"}
            for line in parley["text"].splitlines() if norm(_plain(line)).startswith("still unplayed ")]
    if "jormun_red_season_state" in reads:
        red = reads["jormun_red_season_state"]
        state = [_plain(line) for line in _read_page(red, pages)["text"].splitlines()
                 if norm(_plain(line)).startswith("gate disposition ")]
        if (red["url"] == JORMUN_RED_SEASON_STATE and len(state) == 1 and "not fired" in norm(state[0])):
            held.append({"record": state[0], "source": red["url"], "locator": "Gate disposition"})
    return {"checkpoint_id": None, "checkpoint_state": "local_replay_only", "local_session": "Session 16",
            "boundary": boundaries[0], "boundary_source": read["url"], "roles": [], "held_events": held,
            "next_decision": {"recorded_opening": boundaries[0], "source": read["url"]},
            "rulings": [{"record": _plain(original["Summary"]), "source": ruling["url"], "locator": "LOG-767"}],
            "missing": ["accepted global session checkpoint", "governed Jörmun skill bundle and live register readbacks"]}


def inspect_multi_lane_resume(request, *, authority=None, pages=None, skill_manifest=None):
    """Resolve the controlling cursor with its exact lane, checkpoint, and pinned resume sources."""
    try:
        context = validate_context(request["context"])
        if authority is None or pages is None or skill_manifest is None:
            return _result("evidence_required", context=context,
                           missing=["live lane router and linked checkpoint", "pinned resume skill files"])
        cursor, index, reads = _resume_cursor(context, authority, pages)
        if cursor["checkpoint_id"] is not None and cursor["checkpoint_id"] != context["id"].upper():
            return _result("checkpoint_mismatch", context=context, controlling_checkpoint=cursor["checkpoint_id"],
                           source=index["url"])
        missing = cursor["missing"] + [row["reason"] for row in authority.get("errors", [])]
        return _result("resume_ready" if not missing else "partial_coverage", context=context,
                       **(cursor | {"missing": missing}), reads=list(reads.values()), skills=skill_manifest,
                       write_boundary={"current_phase": "inspection", "authorized_next_step": "prepare only"})
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        return _result("evidence_required", reason=str(exc), missing=["one complete routed checkpoint and its authorities"])


def _resume_cursor(context, authority, pages):
    lane, reads, index, read, card, links = _resume_pointer(context, authority, pages)
    snapshots = [(row, _read_page(row, pages)) for role, row in reads.items()
                 if role.startswith("snapshot_authority_")]
    if lane == "arik span":
        cursor = _span_resume(index, read, card, links, snapshots)
    elif lane == "shivan" and "shivan_phase_zero" in reads:
        cursor = _shivan_resume(card, reads, pages)
    elif lane == "jormun":
        cursor = _jormun_resume(read, card, reads, pages)
    else:
        cursor = _other_resume(lane, index, read, card, snapshots)
    triggers = cursor.get("linked_triggers", [])
    if lane == "arik hell" and "s076_landing_trigger" in reads:
        trigger = reads["s076_landing_trigger"]
        linked = _linked_trigger(trigger, _read_page(trigger, pages), "arik hell")
        require(trigger["url"] == S076_LANDING_TRIGGER and linked and linked["id"] == "TR-17",
                "Use the original scoped TR-17 Trigger Register row")
        triggers = [linked]
    return cursor | {"linked_triggers": triggers, "trigger_coverage": _trigger_coverage(triggers)}, index, reads


def resolve_live_resume_context(lane, authority, pages):
    """Supply the exact cursor ID for a natural-language request naming the lane only."""
    context = {"universe": "Universe 2", "lane": lane, "id": "awaiting-live-readback"}
    try:
        cursor, _, _ = _resume_cursor(validate_context(context), authority, pages)
        return context | {"id": cursor["checkpoint_id"]} if cursor["checkpoint_id"] else None
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return None


def _resolution(record, sources, context, clock, at):
    row = record.get("resolved")
    if row is None:
        return None
    fields(row, {"at", "clock", "source", "receipt_id"})
    require(integer(row["at"]) and text(row["receipt_id"]), "Resolution needs an exact tick and receipt ID")
    proof = cited(sources, row["source"], context)
    if row["clock"] == clock and row["at"] <= at:
        return row | {"source": proof}
    return None


def _pending_check(record, context, clock, at, phase, sources):
    fields(record, {"id", "actor", "clock", "trigger", "phases", "source"},
           {"earliest", "expires", "original_roll", "resolved"})
    require(all(text(record[key]) for key in ("id", "actor", "clock"))
            and unique_text_list(record["phases"]) and record["phases"],
            "A deferred check needs an ID, actor, clock and lawful phases")
    origin = cited(sources, record["source"], context)
    trigger = record["trigger"]
    fields(trigger, {"id", "condition", "source"}, {"eligibility"})
    require(text(trigger["id"]) and text(trigger["condition"]), "A deferred check needs its recorded trigger")
    trigger_source = cited(sources, trigger["source"], context)
    condition = trigger.get("eligibility")
    proven = False
    if condition is not None:
        fields(condition, {"status", "clock", "at", "source"})
        require(condition["status"] in {"met", "pending", "blocked", "unknown"} and integer(condition["at"]),
                "Eligibility needs a sourced status on an exact tick")
        proof = cited(sources, condition["source"], context)
        proven = (proof["context"] == context and condition["status"] == "met"
                  and condition["clock"] == clock and condition["at"] <= at)
    earliest, expires = record.get("earliest"), record.get("expires")
    require(all(value is None or integer(value) for value in (earliest, expires))
            and (earliest is None or expires is None or earliest <= expires), "Invalid eligibility window")
    original = record.get("original_roll")
    if original is not None:
        fields(original, {"receipt_id", "result", "source"})
        require(text(original["receipt_id"]) and (text(original["result"]) or type(original["result"]) is int),
                "A recorded roll needs its receipt identity and original result")
        original = original | {"source": cited(sources, original["source"], context)}
    resolved = _resolution(record, sources, context, clock, at)
    if record["clock"] != clock:
        status, reason = "held", "different clock"
    elif resolved:
        status, reason = "resolved", "recorded resolution"
    elif expires is not None and at > expires:
        status, reason = "stale", "eligibility window closed"
    elif (earliest is not None and at < earliest) or phase not in record["phases"]:
        status, reason = "held", "awaiting permitted phase or clock tick"
    elif not proven:
        status, reason = "held", "trigger eligibility unconfirmed at this checkpoint"
    else:
        status, reason = "due", "trigger, clock and phase verified"
    return {"id": record["id"], "actor": record["actor"], "status": status, "reason": reason,
            "source": origin, "trigger": {"id": trigger["id"], "condition": trigger["condition"], "source": trigger_source},
            "phase_window": record["phases"], "clock": record["clock"], "earliest": earliest, "expires": expires,
            "original_roll": original, "resolution": resolved}


def inspect_deferred_check_queue(request):
    """Classify the recorded queue without rolling or advancing.

    Supply context, clock, integer cutoff `at`, phase, sources, and `records`.
    Every record cites its id, actor, clock, source, `phases`, and a `trigger`
    with id, condition and source. Attach sourced `eligibility` (status, clock,
    at, source) to prove due. Preserve optional earliest/expires cutoffs,
    `original_roll` (receipt_id, result, source) and `resolved` (at, clock,
    source, receipt_id) exactly as recorded.
    """
    try:
        fields(request, SCOPE_FIELDS | {"phase", "records"})
        context, clock, at, sources = scope(request)
        phase, records = request["phase"], request["records"]
        require(text(phase) and isinstance(records, list), "Supply a phase and recorded deferred checks")
        if not records:
            return _result("evidence_required", context=context, clock=clock, at=at, phase=phase,
                           missing=["complete deferred-check register or its sourced empty-register record"])
        checks = [_pending_check(row, context, clock, at, phase, sources) for row in records]
        require(unique_text_list([row["id"] for row in checks]), "Deferred checks must have unique stable IDs")
        return _result("queue_inspected", context=context, clock=clock, at=at, phase=phase,
                       checks=checks, counts={state: sum(row["status"] == state for row in checks)
                                              for state in ("due", "held", "stale", "resolved")})
    except (KeyError, TypeError, ValueError) as exc:
        return _result("invalid_request", error=str(exc))


def inspect_interrupted_handoff(request):
    """Recover a same-branch accepted handoff without replaying effects.

    Supply context, branch, sources, and `handoffs` from the complete branch
    acceptance register. Each row carries branch, positive ordinal, status,
    source, and the original `proof` accepted by `verify_cross_gm_receipt` in
    handoff format, including exact independent receipt readbacks as needed.
    """
    try:
        fields(request, {"context", "branch", "handoffs", "sources"})
        context = validate_context(request["context"])
        branch, ledger, sources = request["branch"], request["handoffs"], request["sources"]
        require(text(branch) and isinstance(ledger, list) and isinstance(sources, dict),
                "Supply an exact branch and its handoff acceptance register")
        accepted = []
        for row in ledger:
            fields(row, {"branch", "ordinal", "status", "source", "proof"})
            require(text(row["branch"]) and integer(row["ordinal"], 1)
                    and row["status"] in {"accepted", "draft", "superseded"},
                    "Handoff register requires stable branch, acceptance and positive ordinal")
            if row["branch"] == branch and row["status"] == "accepted":
                proof = cited(sources, row["source"], context)
                accepted.append((row["ordinal"], row, proof))
        require(len({ordinal for ordinal, _, _ in accepted}) == len(accepted), "Conflicting same-branch acceptance ordinal")
        if not accepted:
            return _result("evidence_required", context=context, branch=branch, missing=["accepted same-branch handoff"])
        ordinal, record, acceptance = max(accepted, key=lambda entry: entry[0])
        proof = record["proof"]
        packet = proof["receipt"]
        packet_context = validate_context(proof["context"])
        require((packet_context["universe"], packet_context["lane"]) == (context["universe"], context["lane"])
                and packet["campaign"]["branch"] == branch and proof["format"] == "handoff",
                "Latest accepted handoff proof belongs to a different branch or lane")
        audit = verify_cross_gm_receipt(proof)
        effects = packet.get("effects", [])
        pending = [row["effect_id"] for row in effects if row.get("status") == "pending"]
        if packet.get("close", {}).get("status") == "pending":
            pending.append("pending close")
        if (audit.get("status") not in {"verified", "pending"} or not audit.get("validator")
                or not set(audit.get("pending", [])) <= set(pending)):
            return _result("evidence_required", context=context, branch=branch, ordinal=ordinal, acceptance=acceptance,
                           handoff=packet.get("handoff_id"), proof=audit,
                           missing=["latest accepted handoff contract and independent committed-effect/close readbacks"])
        return _result("cursor_recovered", context=context, branch=branch, ordinal=ordinal, acceptance=acceptance,
                       handoff=packet["handoff_id"], checkpoint=packet_context, clock=packet["clock"],
                       next_decision=packet["next_decision"], proof=audit,
                       pending=[row for row in effects if row["status"] == "pending"],
                       committed=[row for row in effects if row["status"] == "applied"],
                       prior_rolls=packet["rolls"], close=packet["close"], replay_writes=0)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return _result("invalid_request", error=str(exc))


def _debrief_item(item, context, clock, at, sources, listener):
    fields(item, {"id", "speaker", "source"}, {"topic", "fact", "delivery", "dispatch", "interrupt"})
    require(text(item["id"]) and text(item["speaker"]), "Debrief needs stable stage and speaker IDs")
    require(("dispatch" in item) != ("fact" in item), "Use one recorded spoken report or dispatch per stage")
    source = cited(sources, item["source"], context)
    interruption = item.get("interrupt")
    require(interruption is None or text(interruption), "An interruption needs a recorded next choice")
    stage = {"id": item["id"], "speaker": item["speaker"], "listener": listener, "source": source,
             "interruption": interruption, "delivery": "unconfirmed"}
    if "dispatch" in item:
        fields(item["dispatch"], {"packet", "events"})
        packet = item["dispatch"]["packet"]
        require(packet["sender"] == item["speaker"] and packet["recipient"] == listener,
                "Dispatch sender and recipient must match the staged speaker and listener")
        read = trace_dispatch_delivery({"context": context, "clock": clock, "at": at, "sources": sources,
                                        "viewer": listener, "dispatch": packet, "events": item["dispatch"]["events"]})
        stage.update(medium="dispatch", dispatch=packet["id"], dispatch_receipt=read.get("receipt_sha256"))
        if read.get("status") == "invalid_request":
            stage["missing"] = read["error"]
        knowledge = read.get("knowledge", {})
        if knowledge.get("read") and "content" in knowledge:
            stage["delivery"] = "read"
            return stage, {"mode": "dispatch", "text": knowledge["content"], "source": knowledge["read_receipt"]}, None
        return stage, None, None
    require(text(item.get("topic")) and text(item["fact"]), "Spoken debrief requires an exact proposition and topic")
    stage["medium"] = "spoken"
    delivery = item.get("delivery")
    if delivery is None:
        return stage, None, None
    fields(delivery, {"id", "listener", "speaker", "clock", "at", "topic", "fact", "source"})
    require(integer(delivery["at"]) and text(delivery["id"]), "Spoken delivery needs an exact event and tick")
    if (delivery["listener"], delivery["speaker"], delivery["clock"], delivery["topic"], delivery["fact"]) != (
            listener, item["speaker"], clock, item["topic"], item["fact"]) or delivery["at"] > at:
        return stage, None, None
    link = source_reference(sources, delivery["source"], context, require_context=True)
    stage.update(delivery="heard", delivery_receipt={"id": delivery["id"], "at": delivery["at"], "source": link})
    wording = f"{item['speaker']} told {listener} that {item['fact']}."
    evidence = {"id": delivery["id"], "actor": listener, "acquired_at": delivery["at"], "context": context,
                "source": delivery["source"], "topic": item["topic"], "fact": item["fact"], "basis": "report",
                "informant": item["speaker"]}
    return stage, {"mode": "spoken", "text": wording, "source": link}, evidence


def preview_debrief_delivery(request):
    """Stage a private debrief and expose only historically delivered claims.

    Supply context, clock, cutoff `at`, listener, sources, and ordered `items`.
    Each item carries id, speaker, and source; supply a recorded topic/fact
    and its optional delivery (id, listener, speaker, clock, at, topic, fact,
    source), or a dispatch (packet and events from trace_dispatch_delivery).
    Include `interrupt` only for an actual pending choice in the source.
    """
    try:
        fields(request, SCOPE_FIELDS | {"listener", "items"})
        context, clock, at, sources = scope(request)
        listener, items = request["listener"], request["items"]
        require(text(listener) and isinstance(items, list) and items, "Supply a listener and ordered debrief stages")
        rows = [_debrief_item(item, context, clock, at, sources, listener) for item in items]
        require(unique_text_list([stage["id"] for stage, _, _ in rows]), "Debrief stage IDs must be unique")
        evidence = [report for _, _, report in rows if report is not None]
        projection, stages, next_interrupt = [], [], None
        for stage, item, _ in rows:
            if item is not None and item["mode"] == "spoken":
                audit = check_player_knowledge({"context": context, "at": at, "actor": listener, "draft": item["text"],
                                                "sources": sources, "evidence": evidence})
                if audit.get("status") != "supported":
                    stage["delivery"] = "withheld"
                    item = None
                else:
                    item["disputed"] = any(span.get("disputed") for span in audit["coverage"])
            stages.append(stage)
            if item is not None:
                projection.append({"stage": stage["id"], **item})
            if next_interrupt is None and (item is None or stage["interruption"]):
                next_interrupt = {"stage": stage["id"], "at": "before disclosure" if item is None else "after disclosure",
                                  "decision": stage["interruption"]}
        return _result("previewed", context=context, clock=clock, at=at, listener=listener,
                       private_stages=stages, player_projection=projection, next_interruption=next_interrupt)
    except (KeyError, TypeError, ValueError) as exc:
        return _result("invalid_request", error=str(exc))


def attest_lane_inputs(name, inputs, bindings):
    """Require typed details to appear in their exact authenticated source excerpts."""
    missing = []

    def held(key, label):
        item = {"source_id": key, "binding": label}
        if item not in missing:
            missing.append(item)

    def fold(value):
        return " ".join(_plain(str(value)).casefold().split())

    def mark(key, label, *tokens, pattern=None, rejects=None):
        excerpt = fold(bindings.get(key, ""))
        probes = [fold(token) for token in tokens]
        if (not all(probe and re.search(r"(?<!\w)" + re.escape(probe) + r"(?!\w)", excerpt) for probe in probes)
                or pattern and not re.search(pattern, excerpt)
                or rejects and re.search(rejects, excerpt)):
            held(key, label)

    def bound_proof(proof):
        key = proof["source"]
        origin = proof["sources"][key]
        attached = inputs["sources"].get(key, {})
        raw = bindings.get(key, "").strip()
        if raw.startswith("```json\n") and raw.endswith("\n```"):
            raw = raw[8:-4]
        try:
            saved = json.loads(raw)
        except (ValueError, TypeError):
            saved = None
        if (not _page_key(origin.get("url")) or _page_key(origin.get("url")) != _page_key(attached.get("url"))
                or saved not in (proof["receipt"], proof)):
            held(key, "exact recorded handoff packet or settlement proof")

    if name == "inspect_deferred_check_queue":
        for row in inputs["records"]:
            mark(row["source"], "recorded actor and lawful phase window", row["id"], row["actor"], row["clock"],
                 *row["phases"], *[row[key] for key in ("earliest", "expires") if row.get(key) is not None])
            trigger = row["trigger"]
            mark(trigger["source"], "exact deferred trigger", trigger["id"], trigger["condition"])
            if trigger.get("eligibility"):
                decision = trigger["eligibility"]
                mark(decision["source"], "trigger eligibility at the recorded tick", trigger["id"], decision["clock"],
                     decision["at"], inputs["context"]["id"], decision["status"],
                     rejects=r"\b(?:not|never) (?:yet )?met\b" if decision["status"] == "met" else None)
            if row.get("original_roll"):
                roll = row["original_roll"]
                mark(roll["source"], "exact original result and roll receipt", row["id"], roll["receipt_id"], roll["result"])
            if row.get("resolved"):
                resolved = row["resolved"]
                mark(resolved["source"], "exact resolution receipt", row["id"], resolved["receipt_id"],
                     resolved["clock"], resolved["at"], pattern=r"\b(?:resolved|settled|closed)\b",
                     rejects=r"\b(?:not|never) (?:yet )?(?:resolved|settled|closed)\b")
    elif name == "inspect_interrupted_handoff":
        accepted = [row for row in inputs["handoffs"] if row["branch"] == inputs["branch"]
                    and row["status"] == "accepted"]
        latest = max(accepted, key=lambda entry: entry["ordinal"], default=None)
        for row in accepted:
            proof = row["proof"]
            mark(row["source"], "same-branch accepted handoff ordinal", row["branch"], row["ordinal"],
                 proof["receipt"]["handoff_id"], pattern=r"\baccepted\b",
                 rejects=r"\b(?:not|never) (?:yet )?accepted\b")
            if row is latest:
                mark(row["source"], "current accepted handoff pointer", inputs["context"]["id"],
                     pattern=r"\b(?:current|latest|last) accepted\b")
                if proof["receipt"]["campaign"]["mode"] != "live":
                    held(proof["source"], "live campaign handoff")
            bound_proof(proof)
            for child in proof.get("effect_proofs", {}).values():
                bound_proof(child)
            if "close_proof" in proof:
                bound_proof(proof["close_proof"])
    elif name == "preview_debrief_delivery":
        for row in inputs["items"]:
            if "dispatch" in row:
                packet = row["dispatch"]["packet"]
                mark(packet["source"], "recorded dispatch identity and content", packet["id"], packet["sender"],
                     packet["recipient"], *[packet[key] for key in ("content", "document_id", "destination") if key in packet])
                for event in row["dispatch"]["events"]:
                    if event["at"] <= inputs["at"]:
                        mark(event["source"], "recorded dispatch milestone", packet["id"], event["id"], event["kind"],
                             event["actor"], event["at"], *[event[key] for key in ("to", "place", "order") if key in event])
            else:
                mark(row["source"], "witness attribution and exact reported proposition", row["speaker"], row["fact"])
                if row.get("delivery"):
                    event = row["delivery"]
                    mark(event["source"], "actual spoken disclosure to the named listener", event["id"], event["speaker"],
                         event["listener"], event["fact"], event["clock"], event["at"],
                         pattern=r"\b(?:told|heard|reported to|disclosed to)\b",
                         rejects=r"\b(?:not|never) (?:yet )?(?:hear(?:d)?|told|tell|reported|disclosed)\b")
            if row.get("interrupt"):
                mark(row["source"], "recorded interruption or player choice", row["interrupt"])
    return missing
