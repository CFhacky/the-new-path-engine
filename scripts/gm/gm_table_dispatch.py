"""Read-only courier evidence, office authority, and delegated-order previews."""

from .gm_table_evidence import (
    evidence_digest, integer as tick, object_fields as fields, require, source_reference, text,
    unique_text_list as names, validate_context,
)


SCOPE_FIELDS = {"context", "clock", "at", "sources"}
EVENT_FIELDS = {"id", "kind", "actor", "at", "source"}
ORDER_FIELDS = {"id", "issuer", "subordinate", "objective", "starts_at", "deadline", "required",
                "discretionary", "constraints", "source"}


def scope(request):
    context = validate_context(request["context"])
    require(tick(request["at"]) and text(request["clock"]) and isinstance(request["sources"], dict),
            "supply a named clock, nonnegative integer cutoff, and keyed sources")
    return context, request["clock"], request["at"], request["sources"]


def cited(sources, key, context):
    # Earlier exact records may be attached to the current checkpoint on the same lane.
    require(text(key) and key in sources and isinstance(sources[key], dict), "a cited source is missing")
    recorded = validate_context(sources[key].get("context"))
    require((recorded["universe"], recorded["lane"]) == (context["universe"], context["lane"]),
            "evidence belongs to a different universe or lane")
    return {**source_reference(sources, key, recorded, require_context=True), "context": recorded}


def timeline(events, context, clock, at, sources):
    require(isinstance(events, list), "events must be a list")
    seen, rows, ordering = {}, [], set()
    for event in events:
        require(isinstance(event, dict) and tick(event.get("at")), "an event needs an exact clock tick")
        if event["at"] > at:
            continue
        require(event.get("clock", clock) == clock, "event clock does not match the cutoff clock")
        record_id, order = event.get("id"), event.get("order", 0)
        require(text(record_id) and tick(order), "an event needs a stable ID and a nonnegative order")
        if record_id in seen:
            require(seen[record_id] == event, "conflicting contents for event " + record_id)
            continue
        position = (event["at"], order)
        require(position not in ordering, "supply explicit order for distinct events at the same tick")
        ordering.add(position)
        seen[record_id] = event
        rows.append((position, event, cited(sources, event.get("source"), context)))
    return [(event, receipt) for _, event, receipt in sorted(rows)]


def receipt(result):
    body = {**result, "writes": 0}
    return {**body, "receipt_sha256": evidence_digest(body)}


def invalid(exc):
    return {"status": "invalid_request", "error": str(exc), "writes": 0}


def trace_dispatch_delivery(request: dict) -> dict:
    """Reconstruct one dispatch's sourced custody and delivery. A viewer can see only their own evidence."""
    try:
        fields(request, SCOPE_FIELDS | {"dispatch", "events"}, {"viewer"})
        context, clock, at, sources = scope(request)
        packet = request["dispatch"]
        fields(packet, {"id", "sender", "recipient", "sealed", "source"}, {"content", "destination", "document_id"})
        require(all(text(packet[key]) for key in ("id", "sender", "recipient"))
                and type(packet["sealed"]) is bool, "dispatch identity and sealed status are required")
        require(all(text(packet[key]) for key in ("content", "destination", "document_id") if key in packet),
                "dispatch content, destination and document ID must be nonempty text when supplied")
        viewer = request.get("viewer")
        require(viewer is None or text(viewer), "viewer must be an exact actor ID")
        origin = cited(sources, packet["source"], context)
        history, milestones, readership = [], {}, {}
        holder, location, dispatched, delivered = None, None, False, False
        for event, link in timeline(request["events"], context, clock, at, sources):
            fields(event, EVENT_FIELDS, {"clock", "order", "to", "place", "witnesses", "dispatch"})
            kind, actor = event["kind"], event["actor"]
            witnesses = event.get("witnesses", [])
            require(text(actor) and names(witnesses) and event.get("dispatch", packet["id"]) == packet["id"],
                    "an event must identify the correct dispatch, actor, and witness IDs")
            require(("to" in event) == (kind == "custody") and ("place" in event) == (kind in ("arrived", "departed")),
                    "only custody can transfer a packet, and arrival or departure records its place")
            if kind == "dispatched":
                require(not dispatched and actor == packet["sender"], "duplicate dispatch or wrong sender")
                dispatched, holder = True, actor
            else:
                require(dispatched, "dispatch receipt is missing before the next milestone")
            if kind == "custody":
                require(holder == actor and text(event["to"]) and event["to"] != actor,
                        "custody transfer requires the current holder and a distinct recipient")
                holder = event["to"]
            elif kind == "arrived":
                require(holder == actor and text(event["place"]), "arrival requires the current holder and place")
                location = event["place"]
            elif kind == "departed":
                require(holder == actor and location == event["place"] and text(event["place"]),
                        "departure must agree with the holder and last recorded arrival")
                location = None
            elif kind == "opened":
                require(holder == actor and packet["sealed"] and "opened" not in milestones,
                        "opening a sealed dispatch requires its current holder and an intact seal")
            elif kind == "read":
                require(holder == actor and (not packet["sealed"] or "opened" in milestones),
                        "reading requires custody and access to the contents")
                readership.setdefault(actor, {"at": event["at"], "source": link})
            elif kind == "received":
                require(actor == holder == packet["recipient"], "receipt requires possession by the stated recipient")
                require("destination" not in packet or location == packet["destination"],
                        "receipt does not match the recorded delivery destination")
            elif kind == "acknowledged":
                require(actor == packet["recipient"] and delivered,
                        "acknowledgment requires a prior delivery to the stated recipient")
            else:
                require(kind == "dispatched", "unknown dispatch event kind")
            row = {"id": event["id"], "kind": kind, "actor": actor, "at": event["at"], "source": link}
            row |= {key: event[key] for key in ("to", "place") if key in event}
            milestones[kind] = row
            if not delivered and (kind == "received" or (holder == packet["recipient"] and "custody" in milestones
                    and location is not None and location == packet.get("destination"))):
                delivered = True
                milestones["delivered"] = row
            if viewer is None or viewer in [actor, event.get("to"), *witnesses]:
                history.append(row)
        if viewer is not None:
            accessed = viewer in readership
            knowledge = {"read": accessed, "observations": history}
            if accessed:
                knowledge["read_receipt"] = readership[viewer]
                if "content" in packet:
                    knowledge["content"] = packet["content"]
            return receipt({"status": "traced", "context": context, "clock": clock, "at": at,
                            "dispatch": packet["id"], "viewer": viewer, "knowledge": knowledge})
        return receipt({"status": "traced" if dispatched else "unverified", "context": context,
                        "clock": clock, "at": at, "dispatch": packet["id"], "source": origin,
                        "custodian": holder, "confirmed_place": location, "delivered": delivered,
                        "opened": "opened" in milestones, "readers": readership,
                        "acknowledged": "acknowledged" in milestones, "milestones": milestones,
                        "history": history})
    except (KeyError, TypeError, ValueError) as exc:
        return invalid(exc)


def procedures(steps):
    require(isinstance(steps, list), "procedure steps must be a list")
    ordered = {}
    for step in steps:
        fields(step, {"id", "actors"}, {"quorum"})
        quorum = step.get("quorum", 1)
        require(text(step["id"]) and step["id"] not in ordered and names(step["actors"])
                and tick(quorum) and 0 < quorum <= len(step["actors"]),
                "each procedure step needs a unique ID, permitted actors, and valid quorum")
        ordered[step["id"]] = (set(step["actors"]), quorum)
    return ordered


def advance(proceeding, event, order, link):
    require(event["outcome"] in ("passed", "failed") and names(event["actors"]),
            "record the actual outcome and distinct participating actor IDs")
    expected = next((step for step in order if step not in proceeding["completed"]), None)
    require(text(event["step"]) and event["step"] == expected and proceeding["failure"] is None,
            "procedure step is not the next open step in its proceeding")
    allowed, quorum = order[expected]
    require(set(event["actors"]) <= allowed, "unauthorized actor for procedure step " + expected)
    finding = {"id": event["id"], "step": expected, "at": event["at"], "actors": event["actors"], "source": link}
    if event["outcome"] == "failed":
        proceeding["failure"] = finding
    elif len(event["actors"]) < quorum:
        raise ValueError("passed outcome lacks the required quorum for " + expected)
    else:
        proceeding["completed"][expected] = finding


def new_proceeding():
    return {"completed": {}, "failure": None}


def active_holder(holder, at):
    if holder is not None and holder.get("ends_at") is not None and at >= holder["ends_at"]:
        return None
    return holder


def matching_power(rule, action, target):
    require(isinstance(rule["powers"], list), "office powers must be a list")
    found = []
    for power in rule["powers"]:
        fields(power, {"action", "targets", "steps", "delegable"})
        require(text(power["action"]) and names(power["targets"]) and power["targets"]
                and type(power["delegable"]) is bool, "power needs an exact action, target IDs and delegability")
        if (action == power["action"] and target in power["targets"]):
            found.append(power)
    require(len(found) <= 1, "overlapping office powers need a controlling ruling")
    return found[0] if found else None


def check_office_mandate(request: dict) -> dict:
    """Check a held office, recorded procedure, and exact authority for one action on one target."""
    try:
        fields(request, SCOPE_FIELDS | {"office", "actor", "action", "target", "rule", "events"},
               {"initial", "proceeding"})
        context, clock, at, sources = scope(request)
        office, actor, action, target = (request[key] for key in ("office", "actor", "action", "target"))
        proceeding_id = request.get("proceeding")
        require(all(text(value) for value in (office, actor, action, target))
                and (proceeding_id is None or text(proceeding_id)), "office, actor, action, and target IDs are required")
        rule = request["rule"]
        fields(rule, {"source", "appointment_steps", "powers"})
        authority = cited(sources, rule["source"], context)
        appointment_steps = procedures(rule["appointment_steps"])
        power = matching_power(rule, action, target)
        steps = procedures(power["steps"]) if power else {}
        holder, initial_at = None, 0
        if "initial" in request:
            initial = request["initial"]
            fields(initial, {"actor", "at", "source"}, {"ends_at", "suspended"})
            require(text(initial["actor"]) and tick(initial["at"]) and initial["at"] <= at
                    and type(initial.get("suspended", False)) is bool, "invalid initial office state")
            require("ends_at" not in initial or (tick(initial["ends_at"]) and initial["ends_at"] > initial["at"]),
                    "invalid term expiration")
            initial_at = initial["at"]
            holder = {**initial, "suspended": initial.get("suspended", False),
                      "source": cited(sources, initial["source"], context), "term": "initial"}
        appointments, exercises = {}, {}
        for event, link in timeline(request["events"], context, clock, at, sources):
            common_optional = {"clock", "order", "office"}
            require(event.get("office", office) == office and event["at"] >= initial_at,
                    "event contradicts the named office or initial state")
            holder = active_holder(holder, event["at"])
            kind = event.get("kind")
            if kind == "appointment_step":
                fields(event, EVENT_FIELDS | {"proceeding", "step", "actors", "outcome"},
                       common_optional | {"ends_at"})
                applicant, proceeding = event["actor"], event["proceeding"]
                require(text(applicant) and text(proceeding), "appointment requires a candidate and proceeding")
                candidate = appointments.setdefault(proceeding, {"actor": applicant, **new_proceeding()})
                require(candidate["actor"] == applicant, "appointment proceeding changed candidates")
                advance(candidate, event, appointment_steps, link)
                if len(candidate["completed"]) == len(appointment_steps):
                    require(holder is None, "an existing holder must be removed before appointing a successor")
                    expires = event.get("ends_at")
                    require(expires is None or (tick(expires) and expires > event["at"]), "invalid term expiration")
                    holder = {"actor": applicant, "at": event["at"], "source": link, "suspended": False,
                              "ends_at": expires, "proceeding": proceeding, "term": "appointment:" + event["id"]}
                else:
                    require("ends_at" not in event, "term expiration belongs on the completed appointment")
            elif kind == "action_step":
                fields(event, EVENT_FIELDS | {"proceeding", "step", "actors", "outcome", "action", "target"},
                       common_optional)
                require(all(text(event[key]) for key in ("actor", "action", "target", "proceeding")),
                        "office action step needs named participants, power target, and proceeding")
                if (event["actor"], event["action"], event["target"], event["proceeding"]) == (
                        actor, action, target, proceeding_id):
                    require(holder is not None and holder["actor"] == actor and not holder["suspended"],
                            "this proceeding needs an active holder at every action step")
                    advance(exercises.setdefault((proceeding_id, holder["term"]), new_proceeding()), event, steps, link)
            else:
                fields(event, EVENT_FIELDS, common_optional)
                require(holder is not None and event["actor"] == holder["actor"],
                        "status change requires the recorded holder")
                if kind == "vacated":
                    holder = None
                elif kind in ("suspended", "reinstated"):
                    require(holder["suspended"] == (kind == "reinstated"), "contradictory office status change")
                    holder = {**holder, "suspended": kind == "suspended",
                              "status_receipt": {"id": event["id"], "at": event["at"], "source": link}}
                else:
                    raise ValueError("unknown office event kind")
        holder = active_holder(holder, at)
        action_progress = exercises.get((proceeding_id, holder["term"]), new_proceeding()) if holder else new_proceeding()
        pending = [key for key in steps if key not in action_progress["completed"]]
        if holder is None:
            status, reason = "unverified", "no acting holder is established at the cutoff"
        elif holder["actor"] != actor or holder["suspended"]:
            status, reason = "not_authorized", "the actor does not hold an active mandate"
        elif power is None:
            status, reason = "not_authorized", "the rule does not grant this action on this target"
        elif action_progress["failure"]:
            status, reason = "not_authorized", "the required procedure failed"
        elif pending:
            status, reason = "procedure_pending", "required steps remain open for this action"
        else:
            status, reason = "authorized", "the active mandate and exact procedure support the action"
        for candidate in appointments.values():
            candidate["pending"] = [key for key in appointment_steps if key not in candidate["completed"]]
        return receipt({"status": status, "reason": reason, "context": context, "clock": clock, "at": at,
                        "source": authority, "office": office, "actor": actor, "holder": holder,
                        "action": action, "target": target, "appointment_proceedings": appointments,
                        "action_proceeding": action_progress, "pending_steps": pending,
                        "delegable": status == "authorized" and power["delegable"]})
    except (KeyError, TypeError, ValueError) as exc:
        return invalid(exc)


def permissions(items):
    require(isinstance(items, list), "grant permissions must be a list")
    keys = set()
    for item in items:
        fields(item, {"action", "target"})
        pair = (item["action"], item["target"])
        require(all(text(value) for value in pair) and pair not in keys, "permissions need distinct exact action and target IDs")
        keys.add(pair)
    return keys


def preview_delegated_order(request: dict) -> dict:
    """Build a nonexecuting task brief and show which decisions belong to its designated subordinate."""
    return _preview_delegated_order(request, check_office_mandate, trace_dispatch_delivery)


def _preview_delegated_order(request, run_mandate, run_delivery):
    try:
        fields(request, SCOPE_FIELDS | {"order", "grant"}, {"mandate", "delivery"})
        context, clock, at, sources = scope(request)
        order, grant = request["order"], request["grant"]
        fields(order, ORDER_FIELDS, {"dispatch_id"})
        fields(grant, {"id", "issuer", "subordinate", "starts_at", "ends_at", "allowed", "reserved", "source"})
        require(all(text(order[key]) for key in ("id", "issuer", "subordinate", "objective"))
                and order["issuer"] != order["subordinate"] and names(order["constraints"]),
                "order needs distinct issuer and subordinate, an objective, and explicit constraints")
        require((grant["issuer"], grant["subordinate"]) == (order["issuer"], order["subordinate"])
                and text(grant["id"]), "grant must name the exact issuer and subordinate")
        opens, closes = order["starts_at"], order["deadline"]
        grant_opens, grant_closes = grant["starts_at"], grant["ends_at"]
        require(all(tick(value) for value in (opens, closes, grant_opens, grant_closes))
                and opens < closes and grant_opens < grant_closes, "order and grant need valid windows")
        order_source, grant_source = (cited(sources, item["source"], context) for item in (order, grant))
        allowed, reserved = permissions(grant["allowed"]), permissions(grant["reserved"])
        require(not allowed & reserved, "authority cannot both grant and reserve the same decision")
        mandate = request.get("mandate")
        if mandate is not None:
            fields(mandate, {"office", "rule", "events"}, {"initial", "proceeding"})
        require(isinstance(order["required"], list) and bool(order["required"])
                and isinstance(order["discretionary"], list), "order must name required and discretionary decisions")
        shares, steps, step_ids = {}, {}, set()
        for level in ("required", "discretionary"):
            steps[level] = []
            for step in order[level]:
                fields(step, {"id", "action", "target", "instruction"})
                require(all(text(step[key]) for key in step) and step["id"] not in step_ids,
                        "each order step requires a unique ID and precise action, target, and instruction")
                step_ids.add(step["id"])
                pair = (step["action"], step["target"])
                if pair in reserved:
                    reason = "decision reserved to the principal"
                elif pair not in allowed:
                    reason = "the grant does not include this exact decision"
                elif not grant_opens <= opens < closes <= grant_closes:
                    reason = "the grant does not span the full order window"
                elif mandate is not None:
                    mandate_result = run_mandate({**{key: request[key] for key in SCOPE_FIELDS}, **mandate,
                        "actor": order["issuer"], "action": pair[0], "target": pair[1]})
                    require(mandate_result["status"] != "invalid_request", mandate_result.get("error", "invalid mandate"))
                    shares[step["id"]] = mandate_result
                    reason = None if mandate_result["delegable"] else "issuer lacks attested delegable office authority"
                else:
                    reason = None
                steps[level].append({**step, "authorized": reason is None, "reason": reason})
        delivery, delivery_state, delivery_receipt = request.get("delivery"), "unrequested", None
        if "dispatch_id" in order:
            require(text(order["dispatch_id"]), "dispatch ID must be exact text")
            delivery_state = "unverified"
            if delivery is not None:
                fields(delivery, {"dispatch", "events"})
                packet = delivery["dispatch"]
                require((packet.get("id"), packet.get("sender"), packet.get("recipient"), packet.get("document_id")) == (
                    order["dispatch_id"], order["issuer"], order["subordinate"], order["id"]),
                    "order delivery must identify the matching dispatch, document, sender and receipt holder")
                checked = run_delivery({**{key: request[key] for key in SCOPE_FIELDS}, **delivery})
                require(checked["status"] != "invalid_request", checked.get("error", "invalid delivery ledger"))
                delivery_state = "read" if checked.get("delivered") and order["subordinate"] in checked.get("readers", {}) else "unverified"
                delivery_receipt = checked["receipt_sha256"]
        else:
            require(delivery is None, "order must identify a tracked dispatch before attaching its ledger")
        if at >= closes:
            status = "expired"
        elif not all(step["authorized"] for step in steps["required"]):
            status = "escalation_required"
        elif delivery_state == "unverified":
            status = "awaiting_delivery"
        elif at < opens:
            status = "awaiting_start"
        else:
            status = "ready"
        brief = {"order": order["id"], "issuer": order["issuer"], "subordinate": order["subordinate"],
                 "objective": order["objective"], "starts_at": opens, "deadline": closes,
                 "constraints": order["constraints"]}
        authorized_brief = {**brief, **{level: [item for item in steps[level] if item["authorized"]]
                                      for level in steps}}
        return receipt({"status": status, "context": context, "clock": clock, "at": at, "preview": True,
                        **brief, "source": order_source, "grant_source": grant_source,
                        "brief": None if status in ("escalation_required", "expired") else authorized_brief,
                        "required": steps["required"], "discretionary": steps["discretionary"],
                        "delegable_power_receipts": shares, "delivery": delivery_state,
                        "delivery_receipt_sha256": delivery_receipt})
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        return invalid(exc)
