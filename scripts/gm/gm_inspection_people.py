"""Source-grounded NPC identity, staffing and disclosure inspections."""

from collections import defaultdict
from functools import wraps
import json
import re
from unicodedata import normalize
from urllib.parse import urlsplit

from .gm_catalog import norm
from .gm_evidence import notion_id
from .gm_planning import npc_decision_brief
from .gm_table_agency import check_player_knowledge
from .gm_table_dispatch import (
    SCOPE_FIELDS, check_office_mandate, cited, scope, timeline, trace_dispatch_delivery,
)
from .gm_table_evidence import (
    evidence_digest, integer, object_fields, require, source_reference, text,
    unique_text_list, validate_context,
)
from .gm_table_logistics import check_crew_availability
from .gm_workflow_sources import PAGES, _page_key, notion


BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False,
            "writes_authorized": False}
IDENTIFIERS = ("roster_id", "nemesis_save_id")
SOURCE_FIELDS = {"roster_id": "roster_source", "nemesis_save_id": "nemesis_source"}
UNDISCLOSED = (r"\b(gm[ _-]only|unplayed|not played|hypothetical|rehearsal|unread|unheard|"
               r"not (yet )?(read|heard|told|played|observed|delivered)|"
               r"never (read|heard|told|played|observed|delivered))\b")
S076_DORN_NPC_PAGE = notion("377e821484b081d9bc3dff9a53d944ce")


def _receipt(result):
    result = {**result, **BOUNDARY}
    return {**result, "receipt_sha256": evidence_digest(result)}


def read_only(evaluator):
    @wraps(evaluator)
    def run(request):
        try:
            result = evaluator(request)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            result = {"status": "invalid_request", "reason": str(exc)}
        return _receipt(result)

    return run


def _rows(value):
    require(isinstance(value, list) and all(isinstance(row, dict) for row in value),
            "supply a list of exact source records")
    return value


def _same_lane(left, right):
    return all(left[key] == right[key] for key in ("universe", "lane"))


def _canonical_page_id(value):
    return notion_id(value) if text(value) else None


@read_only
def inspect_npc_identity(request):
    """Provide query and records with canonical_page_id, name, aliases, context, source.

    Bind roster_id with roster_source. Bind nemesis_save_id (NPC key) with
    nemesis_source and nemesis_campaign_id (the save's exact stable key).
    Optional coverage needs {source, complete: true, page_ids} for the lane.
    Coverage is needed to declare a name or secondary ID unique.
    """
    object_fields(request, {"context", "sources", "query", "records"}, {"coverage"})
    context = validate_context(request["context"])
    sources, query = request["sources"], request["query"]
    require(isinstance(sources, dict) and text(query), "supply an exact name, alias or stable ID")
    pages = defaultdict(list)
    owners = {kind: defaultdict(set) for kind in IDENTIFIERS}
    for row in _rows(request["records"]):
        object_fields(row, {"canonical_page_id", "name", "aliases", "context", "source"},
                      set(IDENTIFIERS) | set(SOURCE_FIELDS.values()) | {"nemesis_campaign_id"})
        observed = validate_context(row["context"])
        if not _same_lane(observed, context):
            continue
        page = _canonical_page_id(row["canonical_page_id"])
        require(page is not None and text(row["name"]) and unique_text_list(row["aliases"]),
                "each identity needs a canonical Notion page ID, name and exact aliases")
        proof = source_reference(sources, row["source"], observed, require_context=True)
        require(urlsplit(proof["url"]).scheme == "fixture" or notion_id(proof["url"]) == page,
                "the canonical page ID must match the opened NPC page")
        matched = {"canonical_page_id": page, "name": row["name"],
                   "aliases": row["aliases"], "source": proof, "context": observed}
        require(("nemesis_campaign_id" in row) == ("nemesis_save_id" in row),
                "Nemesis evidence must identify both the campaign save and the NPC in it")
        for kind, source_key in SOURCE_FIELDS.items():
            require((kind in row) == (source_key in row), "each secondary ID needs its own source")
            if kind in row:
                require(text(row[kind]), "secondary identity is an exact nonempty ID")
                identity = row[kind]
                if kind == "nemesis_save_id":
                    campaign = row["nemesis_campaign_id"]
                    require(text(campaign) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", campaign),
                            "a Nemesis campaign needs the exact save key")
                    matched["nemesis_campaign_id"] = campaign
                    identity = (campaign, identity)
                matched[kind] = identity
                matched[source_key] = source_reference(sources, row[source_key], observed, require_context=True)
                owners[kind][identity].add(page)
        if matched not in pages[page]:
            pages[page].append(matched)

    coverage = request.get("coverage")
    proof = None
    if coverage is not None:
        object_fields(coverage, {"source", "complete", "page_ids"})
        require(coverage["complete"] is True and unique_text_list(coverage["page_ids"])
                and sorted(_canonical_page_id(page) or "" for page in coverage["page_ids"]) == sorted(pages),
                "registry coverage must name the exact complete set of canonical pages supplied")
        proof = source_reference(sources, coverage["source"], context, require_context=True)
    exact_page = _canonical_page_id(query)
    folded = query.casefold()
    matches = {page: rows for page, rows in pages.items() if page == exact_page or any(
        folded in {label.casefold() for label in [row["name"], *row["aliases"]]}
        or row.get("roster_id") == query
        or ("nemesis_save_id" in row and query in (row["nemesis_save_id"][1], ":".join(row["nemesis_save_id"])))
        for row in rows)}
    base = {"context": context, "coverage": proof, "matched_page_ids": sorted(matches)}
    if len(matches) != 1:
        status = "ambiguous" if matches else "not_found" if proof else "needs_evidence"
        return {**base, "status": status, "candidates": [row for group in matches.values() for row in group]}

    page, rows = next(iter(matches.items()))
    values = {kind: {row[kind] for row in rows if kind in row} for kind in IDENTIFIERS}
    conflicts = [kind for kind, ids in values.items()
                 if len(ids) > 1 or any(len(owners[kind][identity]) > 1 for identity in ids)]
    if len({row["name"] for row in rows}) > 1:
        conflicts.append("canonical_name")
    if conflicts:
        return {**base, "status": "conflicting_bindings", "conflicts": conflicts, "candidates": rows}
    missing = [kind for kind, ids in values.items() if not ids]
    links = {}
    for kind, ids in values.items():
        if not ids:
            continue
        identity = next(iter(ids))
        link = {"id": identity, "sources": [row[SOURCE_FIELDS[kind]] for row in rows if kind in row]}
        if kind == "nemesis_save_id":
            link.update(campaign_id=identity[0], id=identity[1])
        links[kind] = link
    return {**base, "status": "resolved" if proof or exact_page == page else "needs_evidence",
            "identity": {"canonical_page_id": page, "name": rows[0]["name"],
                         "aliases": sorted({alias for row in rows for alias in row["aliases"]}),
                         "sources": [row["source"] for row in rows], "links": links},
            "missing_bindings": missing}


def _s076_dorn_lane_binding(context, request, authority, pages):
    wording = norm(request)
    if (norm(context["lane"]) not in {"arik hell", "arik avernus"} or context["id"].upper() != "S076"
            or not re.search(r"\bdorn\b", wording) or re.search(r"\bdorn\s+(ironlock|hearthmantle)\b", wording)):
        return None
    if not authority["complete"] or not any(row["role"] == "npc_register" and row["url"] == PAGES["npc_register"]
                                             for row in authority["destinations"]):
        return None
    title = "arik session s076 recovered canon close"
    recoveries = [row for row in authority["reads"] if row["role"].startswith("snapshot_authority_")
                  and row["complete"] and norm(pages[row["url"]]["title"]) == title]
    if len(recoveries) != 1:
        return None
    source = recoveries[0]
    matching = [line for line in pages[source["url"]]["text"].splitlines()
                if re.fullmatch(r"#{2,5}\s+dorn\s+il[-‐‑–]khan\s*", line.strip(), re.I)]
    if len(matching) != 1:
        return None
    return {"kind": "notion_page", "url": source["url"], "locator": matching[0].strip(),
            "source_sha256": source["sha256"], "context": context}


def s076_dorn_identity_source(context, request, authority, pages):
    """Request the verified registry page only when the live lane record names its Dorn."""
    if _s076_dorn_lane_binding(context, request, authority, pages):
        return S076_DORN_NPC_PAGE
    return None


def resolve_s076_dorn_identity(context, request, authority, pages):
    """Resolve the S076 participant from the close and its complete registered NPC page."""
    binding = _s076_dorn_lane_binding(context, request, authority, pages)
    if binding is None:
        return None
    candidate = pages.get(S076_DORN_NPC_PAGE)
    result = {"context": context, "lane_binding": binding, "status": "needs_evidence",
              "missing_bindings": ["canonical_page_id", "roster_id", "nemesis_save_id"]}
    if not candidate or candidate.get("complete") is not True:
        return _receipt(result | {"reason": "The registered canonical NPC page needs a complete original Notion read."})
    try:
        native = json.loads(candidate.get("native_properties", ""))
        name, aliases = native["Name"], native["Aliases"]
        require(text(name) and name == candidate["title"] and isinstance(aliases, str),
                "Canonical NPC title and alias properties are needed.")
        require(norm(name.split(",", 1)[0]) == norm(binding["locator"]),
                "The registered NPC title no longer matches the exact recovered participant heading.")
        require(_page_key(native.get("url")) == _page_key(S076_DORN_NPC_PAGE),
                "The row's canonical property URL must match its original identity.")
        if "ancestor_page_ids" in candidate:
            require(_page_key(PAGES["npc_register"]) in candidate["ancestor_page_ids"],
                    "The original NPC page must belong to the authorized NPC register.")
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt(result | {"reason": str(exc)})
    page = S076_DORN_NPC_PAGE
    source = {"kind": "notion_page", "url": page, "locator": "Native NPC register Name and Aliases", "context": context}
    identity = inspect_npc_identity({
        "context": context,
        "sources": {"canonical_npc": source},
        "query": page,
        "records": [{"canonical_page_id": page, "name": name, "aliases": [part.strip() for part in aliases.split(";")
                                                                          if part.strip()],
                     "source": "canonical_npc", "context": context}],
    })
    return _receipt({key: value for key, value in identity.items() if key != "receipt_sha256"} | {
        "lane_binding": binding, "match_scope": "S076 recovered participant",
        "binding_holds": {"roster_id": "The opened sources do not bind an exact roster ID for this participant.",
                          "nemesis_save_id": "The opened sources do not bind the exact Nemesis campaign and NPC keys."},
    })


def _decision(candidate, context, sources):
    profile, facts = candidate["profile"], candidate["facts"]
    object_fields(profile, {"constraints", "moves"}, {"beliefs"})
    require(isinstance(facts, dict) and isinstance(profile["constraints"], dict)
            and isinstance(profile.get("beliefs", {}), dict), "supply keyed decision facts and profile records")
    # A source on the aggregate profile does not substitute for each belief, constraint or move.
    keys = set()
    for row in [*facts.values(), *profile["constraints"].values(), *profile.get("beliefs", {}).values(),
                *_rows(profile["moves"])]:
        if row is None:
            continue
        require(isinstance(row, dict) and text(row.get("source")), "each decision record needs source evidence")
        keys.add(row["source"])
    operational_facts = {name: fact | {"status": "unknown"} if fact["status"] == "locked_prep" else fact
                         for name, fact in facts.items()}
    model = {"scope": context, "facts": operational_facts, "npcs": {candidate["id"]: profile},
             "sources": {key: cited(sources, key, context) for key in keys}}
    return npc_decision_brief(candidate["id"], model=model)


@read_only
def inspect_npc_substitutions(request):
    """Provide crew availability's request, members, commitments, travel and coverage as crew.

    Candidates need an exact roster id, profile, facts, and a named move from the
    profile. Optional mandate supplies check_office_mandate fields and must bind
    the same candidate and move. Office-gated candidates need office_required.
    """
    object_fields(request, SCOPE_FIELDS | {"crew", "candidates"})
    context, clock, at, sources = scope(request)
    common = {key: request[key] for key in SCOPE_FIELDS}
    crew = request["crew"]
    object_fields(crew, {"request", "members", "commitments", "travel"}, {"coverage"})
    availability = check_crew_availability(common | crew)
    require(availability["status"] != "invalid_request", availability.get("reason") or "invalid crew evidence")
    roster, seen, findings = {row["id"]: row for row in availability["members"]}, set(), []
    for candidate in _rows(request["candidates"]):
        object_fields(candidate, {"id", "profile", "facts", "move", "office_required"}, {"mandate"})
        actor, move = candidate["id"], candidate["move"]
        require(text(actor) and actor not in seen and text(move) and type(candidate["office_required"]) is bool,
                "each candidate needs a distinct exact roster ID and an exact decision move")
        seen.add(actor)
        require(actor in roster, "substitute must be an exact roster member matching the requested unit and role")
        decision = _decision(candidate, context, sources)
        options = [option for option in decision["options"] if option["move"] == move]
        require(len(options) == 1, "the requested substitution move needs one exact named decision option")
        mandate = candidate.get("mandate")
        authority = None
        if mandate is not None:
            object_fields(mandate, {"office", "actor", "action", "target", "rule", "events"}, {"initial", "proceeding"})
            require(mandate["actor"] == actor and mandate["action"] == move and mandate["target"] == crew["request"]["location"],
                    "office authority must cover the exact substitute, move and watch location")
            authority = check_office_mandate(common | mandate)
            require(authority["status"] != "invalid_request", authority.get("error", "invalid mandate evidence"))
        staff, option = roster[actor], options[0]
        held_authority = (candidate["office_required"] and authority is None) or (
            authority is not None and authority["status"] in {"unverified", "procedure_pending"})
        if staff["status"] == "unavailable" or option["status"] == "blocked" or (
                authority and authority["status"] == "not_authorized"):
            state = "blocked"
        elif availability["coverage"] is None or staff["status"] != "available" or (
                option["status"] != "available" or held_authority):
            state = "needs_evidence"
        else:
            state = "viable"
        findings.append({"id": actor, "status": state, "staffing": staff, "decision_option": option,
                         "constraints": decision["constraints"], "beliefs": decision["beliefs"],
                         "mandate": authority})
    unreviewed = sorted(set(roster) - seen)
    viable = [row["id"] for row in findings if row["status"] == "viable"]
    status = "preview" if availability["coverage"] is not None and not unreviewed and all(
        row["status"] != "needs_evidence" for row in findings) else "needs_evidence"
    return {"status": status, "context": context, "clock": clock, "at": at,
            "crew_status": availability["status"], "crew_receipt": availability["receipt_sha256"],
            "viable": viable, "unreviewed": unreviewed, "findings": findings}


def _dispatch_index(value):
    packets = {}
    for row in _rows(value):
        object_fields(row, {"dispatch", "events"})
        packet = row["dispatch"]
        object_fields(packet, {"id", "sender", "recipient", "sealed", "source"},
                      {"content", "destination", "document_id"})
        require(text(packet["id"]) and packet["id"] not in packets, "dispatch IDs must be exact and unique")
        packets[packet["id"]] = row
    return packets


def _delivered_report(common, packet, actor, speaker, fact):
    dispatch = packet["dispatch"]
    require(dispatch["recipient"] == actor and dispatch["sender"] == speaker
            and dispatch.get("content") == fact, "dispatch must bind the exact recipient, speaker and proposition")
    traced = trace_dispatch_delivery(common | packet | {"viewer": actor})
    require(traced["status"] == "traced", traced.get("error", "dispatch evidence cannot be traced"))
    if not traced["knowledge"]["read"]:
        return None
    context, clock, at, sources = scope(common)
    read_receipt = traced["knowledge"]["read_receipt"]
    event = next(row for row, proof in timeline(packet["events"], context, clock, at, sources)
                 if row["kind"] == "read" and row["actor"] == actor and proof == read_receipt["source"]
                 and row["at"] == read_receipt["at"])
    return {"id": event["id"], "dispatch_id": dispatch["id"], "at": event["at"],
            "order": event.get("order"), "source": read_receipt["source"],
            "dispatch_receipt": traced["receipt_sha256"]}


def _draft_line(row):
    return (f"{row['actor']} observed {row['fact']}." if row["basis"] == "firsthand"
            else f"{row['informant']} told {row['actor']} that {row['fact']}.")


def _knowledge_audit(context, sources, actor, at, draft, records):
    # The knowledge evaluator takes one checkpoint. Cite each original acquisition
    # in the output, but adapt exact same-lane earlier records for this view of it.
    original = {row["source"]: cited(sources, row["source"], context) for row in records}
    adapted = {key: source | {"context": context} for key, source in original.items()}
    rows = [row | {"context": context} for row in records]
    return check_player_knowledge({"context": context, "sources": adapted, "actor": actor,
                                   "at": at, "draft": draft, "evidence": rows})


@read_only
def build_redacted_player_recap(request):
    """Provide entries with id, context, source, played, at, visibility, fact, knowledge_id.

    Evidence uses check_player_knowledge records. Optional dispatch_id links a report
    entry to an exact {dispatch, events} packet in dispatches. Play evidence and the
    separate acquisition record are mandatory. Read only the player field aloud.
    """
    object_fields(request, SCOPE_FIELDS | {"actor", "entries", "evidence"}, {"dispatches"})
    context, clock, at, sources = scope(request)
    common = {key: request[key] for key in SCOPE_FIELDS}
    actor = request["actor"]
    require(text(actor), "supply the exact player character viewpoint")
    packets = _dispatch_index(request.get("dispatches", []))
    knowledge, seen, ready, withheld = {}, set(), [], []
    for row in _rows(request["evidence"]):
        object_fields(row, {"id", "context", "source", "acquired_at", "actor", "topic", "basis", "fact"}, {"informant"})
        require(text(row["id"]), "knowledge records need stable IDs")
        require(row["id"] not in knowledge or row == knowledge[row["id"]], "conflicting knowledge record ID")
        knowledge[row["id"]] = row
    for entry in _rows(request["entries"]):
        object_fields(entry, {"id", "context", "source", "played", "at", "visibility", "fact", "knowledge_id"},
                      {"dispatch_id"})
        identity = entry["id"]
        require(text(identity) and identity not in seen and type(entry["played"]) is bool
                and integer(entry["at"]) and entry["visibility"] in {"player", "gm_only"}
                and text(entry["fact"]) and text(entry["knowledge_id"]), "entries need exact played canon and visibility fields")
        seen.add(identity)
        observed = validate_context(entry["context"])
        record = knowledge.get(entry["knowledge_id"])
        reason = None
        if entry["visibility"] == "gm_only":
            reason = "gm_only"
        elif not _same_lane(observed, context) or entry["at"] > at or not entry["played"]:
            reason = "out_of_scope_or_unplayed"
        elif (record is None or record["actor"] != actor or record["fact"] != entry["fact"]
              or record["basis"] not in {"firsthand", "report"} or not integer(record["acquired_at"], entry["at"])
              or record["acquired_at"] > at or not _same_lane(validate_context(record["context"]), context)):
            reason = "no_matching_player_acquisition"
        else:
            canon = source_reference(sources, entry["source"], observed, require_context=True)
            acquisition = source_reference(sources, record["source"], record["context"], require_context=True)
            require(entry["source"] != record["source"] and (canon["url"], canon["locator"]) != (
                acquisition["url"], acquisition["locator"]), "cite the distinct played event and acquisition record")
            delivered = None
            if "dispatch_id" in entry:
                require(record["basis"] == "report" and entry["dispatch_id"] in packets,
                        "a dispatch entry requires sourced report evidence and the exact dispatch packet")
                delivered = _delivered_report(common, packets[entry["dispatch_id"]], actor,
                                              record.get("informant"), record["fact"])
                if (delivered is None or delivered["at"] != record["acquired_at"] or (
                        acquisition["url"], acquisition["locator"]) != (
                            delivered["source"]["url"], delivered["source"]["locator"])):
                    reason = "missing_matching_read_receipt"
            if reason is None:
                ready.append((record, {"id": identity, "played_source": canon, "knowledge_source": acquisition,
                                       "dispatch_read": delivered}))
        if reason is not None:
            withheld.append({"id": identity, "reason": reason})

    verified, seen_words, player_receipts = [], set(), []
    evidence = [row for row, _ in ready]
    for record, proof in sorted(ready, key=lambda paired: (paired[0]["acquired_at"], paired[1]["id"])):
        line = _draft_line(record)
        audit = _knowledge_audit(context, sources, actor, at, line, evidence)
        if audit["status"] != "supported":
            withheld.append({"id": proof["id"], "reason": "knowledge_wording_conflict_or_unsupported"})
            continue
        if line not in seen_words:
            verified.append(line)
            seen_words.add(line)
        player_receipts.append(proof)
    return {"status": "preview" if verified else "needs_evidence", "context": context, "clock": clock, "at": at,
            "player": {"actor": actor, "recap": "\n".join(verified)},
            "private_receipt": {"withheld": withheld, "included": player_receipts}}


def _position(record):
    return record["at"], record.get("order") if record.get("order") is not None else 0


def _strictly_after(following, earlier):
    if following["at"] != earlier["at"]:
        return following["at"] > earlier["at"]
    require(following.get("order") is not None and earlier.get("order") is not None
            and following["order"] != earlier["order"], "same-tick transitions need distinct sourced orders")
    return following["order"] > earlier["order"]


@read_only
def replay_npc_belief_corrections(request):
    """Provide actors, topic, claims, and dispatches ({dispatch, events}).

    Claims need id, topic, kind (rumor/correction), fact, speaker, source and
    dispatch_ids. Corrections name replaces. Optional beliefs are actual adopted
    claims ({id, actor, claim_id, at, source, order?}), separate from disclosures.
    """
    object_fields(request, SCOPE_FIELDS | {"actors", "topic", "dispatches", "claims"}, {"beliefs"})
    context, clock, at, sources = scope(request)
    common = {key: request[key] for key in SCOPE_FIELDS}
    actors, topic = request["actors"], request["topic"]
    require(unique_text_list(actors) and actors and text(topic), "supply distinct exact actors and one topic")
    packets = _dispatch_index(request["dispatches"])
    claims, used_packets = {}, set()
    for claim in _rows(request["claims"]):
        object_fields(claim, {"id", "topic", "kind", "fact", "speaker", "source", "dispatch_ids"}, {"replaces"})
        identity = claim["id"]
        require(all(text(claim[key]) for key in ("id", "fact", "speaker")) and identity not in claims
                and claim["topic"] == topic and claim["kind"] in {"rumor", "correction"},
                "each claim needs one exact ID, topic, proposition, speaker and kind")
        require((claim["kind"] == "correction") == ("replaces" in claim), "only a correction names the earlier claim")
        ids = claim["dispatch_ids"]
        require(unique_text_list(ids) and set(ids) <= packets.keys() and not set(ids) & used_packets,
                "each dispatch may substantiate one exact claim")
        used_packets.update(ids)
        claims[identity] = claim | {"claim_source": cited(sources, claim["source"], context)}
    for claim in claims.values():
        if claim["kind"] == "correction":
            require(text(claim["replaces"]) and claim["replaces"] in claims and claim["replaces"] != claim["id"]
                    and claim["fact"] != claims[claim["replaces"]]["fact"], "unbound or identical corrected claim")
            visited, cursor = {claim["id"]}, claim
            while cursor["kind"] == "correction":
                parent = cursor["replaces"]
                require(parent in claims and parent not in visited, "correction chain is cyclic or incomplete")
                visited.add(parent)
                cursor = claims[parent]

    receipts, held = defaultdict(list), defaultdict(list)
    for claim in claims.values():
        for identity in claim["dispatch_ids"]:
            packet = packets[identity]
            recipient = packet["dispatch"]["recipient"]
            if recipient not in actors:
                continue
            delivery = _delivered_report(common, packet, recipient, claim["speaker"], claim["fact"])
            if delivery is None:
                held[recipient].append({"claim_id": claim["id"], "reason": "no_recorded_read"})
                continue
            proof = {"id": delivery["id"], "source": delivery["source"]["id"], "context": delivery["source"]["context"],
                     "actor": recipient, "topic": topic, "basis": "report", "acquired_at": delivery["at"],
                     "fact": claim["fact"], "informant": claim["speaker"]}
            audit = _knowledge_audit(context, sources, recipient, at, _draft_line(proof), [proof])
            require(audit["status"] == "supported", "delivery lacks exact attributed knowledge wording")
            receipts[recipient].append(delivery | {"claim_id": claim["id"], "kind": claim["kind"], "report": _draft_line(proof),
                                                   "claim_source": claim["claim_source"]})

    accepted, belief_ids = defaultdict(list), set()
    for row in _rows(request.get("beliefs", [])):
        object_fields(row, {"id", "actor", "claim_id", "at", "source"}, {"order"})
        require(text(row["id"]) and row["id"] not in belief_ids and row["actor"] in actors
                and row["claim_id"] in claims and integer(row["at"]) and integer(row.get("order", 0)),
                "a recorded belief needs a distinct ID, exact actor, claim and clock position")
        belief_ids.add(row["id"])
        if row["at"] <= at:
            accepted[row["actor"]].append(row | {"source": cited(sources, row["source"], context)})

    findings = []
    for actor in actors:
        reports = sorted(receipts[actor], key=_position)
        for earlier, later in zip(reports, reports[1:]):
            _strictly_after(later, earlier)
        heard, understood, correction_state = {}, {}, []
        for report in reports:
            identity = report["claim_id"]
            heard.setdefault(identity, report)
            prior = claims[identity].get("replaces")
            if prior and prior not in understood:
                correction_state.append({"claim_id": identity, "status": "heard_without_prior_report"})
            else:
                understood.setdefault(identity, report)
                if prior:
                    correction_state.append({"claim_id": identity, "replaces": prior, "status": "correction_heard"})
        beliefs = sorted(accepted[actor], key=_position)
        for earlier, later in zip(beliefs, beliefs[1:]):
            _strictly_after(later, earlier)
        for belief in beliefs:
            heard_claim = heard.get(belief["claim_id"])
            require(heard_claim and _strictly_after(belief, heard_claim), "belief record must follow a recorded acquisition")
        findings.append({"actor": actor, "reports": reports, "corrections": correction_state,
                         "heard_claim_ids": list(heard), "held": held[actor],
                         "current_recorded_belief": beliefs[-1] if beliefs else None,
                         "belief_status": "changed" if len(beliefs) > 1 and beliefs[0]["claim_id"] != beliefs[-1]["claim_id"]
                         else "last_recorded_unchanged" if beliefs else "unverified"})
    return {"status": "inspected" if any(receipts.values()) else "needs_evidence", "context": context,
            "clock": clock, "at": at, "topic": topic, "findings": findings}


def attest_people_inputs(name, inputs, bindings):
    """Check whether each claimed binding identifies its records, beyond a page match.

    The router separately confirms each excerpt occurred in the opened source.
    Incomplete or differently documented records produce a hold.
    """
    def folded(value):
        return " ".join(normalize("NFKC", str(value)).casefold().split())

    def has(excerpt, token):
        probe = folded(token)
        if not probe:
            return False
        pattern = re.escape(probe)
        if probe[0].isalnum():
            pattern = r"(?<!\w)" + pattern
        if probe[-1].isalnum():
            pattern += r"(?!\w)"
        return re.search(pattern, folded(excerpt)) is not None

    checks = []

    def mark(key, label, *tokens, pattern=None, reject=None):
        excerpt = bindings.get(key, "")
        normalized = folded(excerpt)
        if (not all(has(excerpt, token) for token in tokens) or (pattern and not re.search(pattern, normalized))
                or (reject and re.search(reject, normalized))):
            finding = {"source_id": key, "binding": label}
            if finding not in checks:
                checks.append(finding)

    def dispatches(rows):
        for row in rows:
            packet = row["dispatch"]
            mark(packet["source"], "exact dispatch", packet["id"], packet["sender"], packet["recipient"],
                 *([packet["content"]] if "content" in packet else []))
            for event in row["events"]:
                if event["at"] <= inputs["at"]:
                    mark(event["source"], "dispatch milestone", event["id"], event["actor"], event["kind"], event["at"],
                         *[event[key] for key in ("to", "place", "order") if key in event])

    context = validate_context(inputs["context"])
    if name == "inspect_npc_identity":
        for row in inputs["records"]:
            if not _same_lane(validate_context(row["context"]), context):
                continue
            mark(row["source"], "canonical NPC name and aliases", row["name"], *row["aliases"])
            for kind, source_key in SOURCE_FIELDS.items():
                if kind in row:
                    mark(row[source_key], "NPC identity crosswalk", row["name"], row[kind],
                         *([row["nemesis_campaign_id"]] if kind == "nemesis_save_id" else []))
        if inputs.get("coverage"):
            coverage = inputs["coverage"]
            mark(coverage["source"], "complete registry membership", *coverage["page_ids"],
                 pattern=r"\b(completeness|complete|entire roster|all (known )?(members|npcs))\b")

    elif name == "inspect_npc_substitutions":
        crew = inputs["crew"]
        for row in crew["members"]:
            mark(row["source"], "roster member", row["id"], row["unit"], *row["roles"],
                 *[row[key] for key in ("location", "ready_at") if row[key] is not None])
        for row in crew["commitments"]:
            mark(row["source"], "existing commitment", row["id"], row["member"], row["location"], row["start"],
                 *([row["end"]] if row["end"] is not None else []))
            if "relief" in row:
                relief = row["relief"]
                mark(relief["source"], "recorded relief", row["id"], relief["member"], relief["at"],
                     pattern=r"\b(accepted|agreed|confirmed)\b" if relief["accepted"] else r"\b(pending|unaccepted|declined)\b")
        for row in crew["travel"]:
            mark(row["source"], "directional travel", row["from"], row["to"], row["duration"])
        if "coverage" in crew:
            row = crew["coverage"]
            mark(row["source"], "complete watch coverage", row["start"], row["through"],
                 pattern=r"\b(complete|entire watch|full coverage)\b")
        for candidate in inputs["candidates"]:
            actor, profile = candidate["id"], candidate["profile"]
            for move in profile["moves"]:
                mark(move["source"], "sourced candidate decision", actor, move["move"], move["basis"],
                     move["cost"], move["abandon_if"], *move.get("requires", {}), *move.get("believes", {}))
            for group in (candidate["facts"], profile["constraints"], profile.get("beliefs", {})):
                for key, row in group.items():
                    if row is not None:
                        mark(row["source"], "decision dependency", actor, key,
                             *[value for field, value in row.items() if field != "source" and type(value) in {str, int, bool}])
            if "mandate" in candidate:
                mandate = candidate["mandate"]
                mark(mandate["rule"]["source"], "scope of office power", mandate["office"], mandate["action"], mandate["target"])
                if "initial" in mandate:
                    row = mandate["initial"]
                    mark(row["source"], "recorded office holder", mandate["office"], row["actor"], row["at"])
                for row in mandate["events"]:
                    if row["at"] <= inputs["at"]:
                        mark(row["source"], "actual office event", row["id"], row["actor"], row["kind"], row["at"])

    elif name == "build_redacted_player_recap":
        actor, at = inputs["actor"], inputs["at"]
        eligible = set()
        for row in inputs["entries"]:
            if row["visibility"] != "player" or row["played"] is not True or row["at"] > at or (
                    not _same_lane(validate_context(row["context"]), context)):
                continue
            eligible.add(row["knowledge_id"])
            mark(row["source"], "played canon and disclosure status", row["id"], row["fact"],
                 pattern=r'(?<!un)\b(?:played[" ]*[:=] ?true|played canon|confirmed played event)\b',
                 reject=UNDISCLOSED)
        for row in inputs["evidence"]:
            if row["id"] not in eligible or row["actor"] != actor or row["basis"] == "gm_only" or row["acquired_at"] > at:
                continue
            viewpoint = re.escape(folded(row["actor"]))
            if row["basis"] == "firsthand":
                pattern = rf'\b{viewpoint} (observed|witnessed)\b|\bbasis[" ]*[:=] ?"?firsthand\b'
            else:
                informant = re.escape(folded(row.get("informant", "")))
                pattern = (rf'\b{informant} (told|informed) {viewpoint}\b|\b{viewpoint} (read|heard)\b'
                           r'|\b(?:actual|confirmed) (?:disclosure|delivery|reading)\b')
            mark(row["source"], "actual player acquisition", row["id"], row["actor"], row["fact"],
                 *([row["informant"]] if "informant" in row else []), pattern=pattern, reject=UNDISCLOSED)
        dispatches(inputs.get("dispatches", []))

    elif name == "replay_npc_belief_corrections":
        for claim in inputs["claims"]:
            mark(claim["source"], "precise rumor or correction", claim["id"], claim["speaker"], claim["kind"], claim["fact"],
                 *([claim["replaces"]] if "replaces" in claim else []))
        for row in inputs.get("beliefs", []):
            if row["at"] <= inputs["at"]:
                mark(row["source"], "recorded belief adoption", row["id"], row["actor"], row["claim_id"], row["at"],
                     pattern=r"\b(believes|belief|accepted|adopted)\b")
        dispatches(inputs["dispatches"])

    return checks
