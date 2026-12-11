"""Read the accepted evidence for objects, bargains, and attributed claims."""

from subprocess import SubprocessError

from .gm_scene import engine as scene_engine
from .gm_table_dispatch import SCOPE_FIELDS, cited, scope, timeline
from .gm_table_evidence import evidence_digest, integer, object_fields, require, text, unique_text_list


def _receipt(**result):
    answer = {**result, "writes": 0, "rolls": 0, "time_advanced": False}
    return answer | {"receipt_sha256": evidence_digest(answer)}


def _coverage(request, context, at, sources, start):
    coverage = request.get("coverage")
    if coverage is None:
        return None
    object_fields(coverage, {"from", "through", "source"})
    require(integer(coverage["from"]) and integer(coverage["through"])
            and coverage["from"] <= start <= at <= coverage["through"],
            "coverage must span the opening and requested cutoff")
    return {**coverage, "source": cited(sources, coverage["source"], context)}


def _optional_text(row, keys):
    return all(row.get(key) is None or text(row[key]) for key in keys)


_CUSTODY_OPERATIONS = {
    "assign": {"to"},
    "transfer": {"from", "to"},
    "ownership": {"from", "to"},
    "loan": {"from", "to", "due_at"},
    "return": {"from", "to", "loan_id"},
    "arrive": {"actor", "place"},
    "stow": {"actor", "container", "sealed"},
    "open": {"actor", "container"},
    "retrieve": {"actor", "container"},
    "attune": {"actor"},
    "detach": {"actor"},
    "equip": {"actor"},
    "unequip": {"actor"},
    "alter": {"actor", "before", "after"},
}


def _custody_event(event, state):
    kind = event["kind"]
    if kind == "assign":
        state["assigned_to"] = event["to"]
    elif kind == "ownership":
        require(state["owner"] == event["from"] and event["from"] != event["to"],
                "ownership change must start with the recorded owner and name a new owner")
        state["owner"] = event["to"]
    elif kind in {"transfer", "loan", "return"}:
        require(state["holder"] == event["from"] and event["from"] != event["to"],
                "transfer requires the recorded holder and a distinct recipient")
        require(state["container"] == event.get("container"),
                "transfer must identify the exact recorded container or follow a retrieval")
        if kind == "loan":
            require(state["loan"] is None and state["owner"] == event["from"],
                    "loan requires the recorded owner in possession and no open loan")
            state["loan"] = {key: event[key] for key in ("id", "from", "to", "due_at")}
        elif kind == "return":
            loan = state["loan"]
            require(loan is not None and event["loan_id"] == loan["id"]
                    and event["from"] == loan["to"] and event["to"] == loan["from"],
                    "return must match the recorded open loan and parties")
            state["loan"] = None
        else:
            require(state["loan"] is None, "open loan requires an explicit return before transfer")
        state.update(holder=event["to"], equipped_to=None, place=None)
    else:
        actor = event["actor"]
        require(state["holder"] == actor, "artifact operation requires its recorded holder")
        if kind == "arrive":
            state["place"] = event["place"]
        elif kind == "stow":
            require(state["container"] is None, "artifact is already contained")
            state.update(container=event["container"], sealed=event["sealed"], equipped_to=None, containment_known=True)
        elif kind in {"open", "retrieve"}:
            require(state["container"] == event["container"], "container does not match the recorded artifact state")
            if kind == "open":
                require(state["sealed"] is True, "opening requires a recorded sealed container")
                state["sealed"] = False
            else:
                require(state["sealed"] is False, "retrieve requires a recorded open container")
                state.update(container=None, sealed=None, containment_known=True)
        elif kind == "detach":
            require(state["attuned_to"] == actor, "detachment requires the recorded attuned actor")
            state.update(attuned_to=None, attunement_known=True)
        elif kind == "unequip":
            require(state["equipped_to"] == actor, "unequip requires the recorded equipped actor")
            state["equipped_to"] = None
        else:
            require(state["container"] is None, "artifact must first be retrieved")
            if kind == "attune":
                require(state["attuned_to"] in (None, actor), "a prior attunement needs a recorded end")
                state.update(attuned_to=actor, attunement_known=True)
            elif kind == "equip":
                state["equipped_to"] = actor
            elif kind == "alter":
                require(state["revision"] == event["before"] and event["before"] != event["after"],
                        "alteration must identify the controlling and replacement versions")
                state["revision"] = event["after"]


def inspect_artifact_custody(request: dict) -> dict:
    """Reconstruct one artifact's accepted custody, use and recorded version at a cutoff."""
    try:
        object_fields(request, SCOPE_FIELDS | {"artifact", "events"}, {"actor", "coverage"})
        context, clock, at, sources = scope(request)
        artifact = request["artifact"]
        states = {"owner", "holder", "assigned_to", "attuned_to", "equipped_to", "container", "place", "revision"}
        opening = {"id", "at", "source", "attunement_required"}
        object_fields(artifact, opening, states | {"sealed", "loan"})
        require(text(artifact["id"]) and integer(artifact["at"]) and artifact["at"] <= at
                and _optional_text(artifact, states), "artifact needs a stable identity and sourced opening at the cutoff")
        actor, attunement = request.get("actor"), artifact["attunement_required"]
        require(type(attunement) is bool or attunement is None, "attunement requirement is true, false, or unknown")
        require(actor is None or text(actor), "an artifact user must be an exact actor ID")
        opening_loan = artifact.get("loan")
        if opening_loan is not None:
            object_fields(opening_loan, {"id", "from", "to", "due_at"})
            require(text(opening_loan["id"]) and opening_loan["from"] == artifact.get("owner")
                    and opening_loan["to"] == artifact.get("holder") and text(opening_loan["from"])
                    and text(opening_loan["to"]) and opening_loan["from"] != opening_loan["to"]
                    and integer(opening_loan["due_at"]), "opening loan needs distinct recorded owner and holder")
        state = {key: artifact.get(key) for key in sorted(states)} | {
            "sealed": artifact.get("sealed"), "loan": dict(opening_loan) if opening_loan is not None else None,
            "containment_known": "container" in artifact, "attunement_known": "attuned_to" in artifact,
        }
        require((state["container"] is None and state["sealed"] is None)
                or (state["container"] is not None and type(state["sealed"]) is bool),
                "a recorded container needs its seal state")
        require(state["equipped_to"] is None or (state["equipped_to"] == state["holder"] and state["container"] is None),
                "equipped evidence requires custody and access")
        origin = cited(sources, artifact["source"], context)
        coverage = _coverage(request, context, at, sources, artifact["at"])
        observations, pending = [], []
        for event, ref in timeline(request["events"], context, clock, at, sources):
            kind = event.get("kind")
            require(isinstance(kind, str) and kind in _CUSTODY_OPERATIONS, "unknown custody event")
            details = _CUSTODY_OPERATIONS[kind]
            optional = {"clock", "order"}
            if kind in {"transfer", "loan", "return"}:
                optional.add("container")
            object_fields(event, {"id", "at", "artifact", "kind", "source", "status"} | details, optional)
            require(event["artifact"] == artifact["id"] and event["at"] >= artifact["at"]
                    and event["status"] in ("accepted", "reported", "proposed"),
                    "custody evidence must match the artifact, opening, and recorded status")
            require(all(text(event[key]) for key in details - {"due_at", "sealed"}), "use exact artifact and actor IDs")
            require("container" not in event or text(event["container"]), "use the exact container ID")
            require("sealed" not in event or type(event["sealed"]) is bool, "seal state requires a boolean")
            require("due_at" not in event or (integer(event["due_at"]) and event["due_at"] >= event["at"]),
                    "loan due tick must follow the loan record")
            row = {**event, "source": ref}
            if event["status"] != "accepted":
                pending.append(row)
                continue
            _custody_event(event, state)
            observations.append(row)
        can_use, blocker = None, None
        if actor is not None and coverage is not None:
            if state["holder"] is not None and state["holder"] != actor:
                can_use, blocker = False, "held_by_another"
            elif state["holder"] == actor and state["container"] is not None:
                can_use, blocker = False, "requires_retrieval"
            elif state["holder"] == actor and state["containment_known"] and attunement is True:
                if state["attunement_known"]:
                    can_use = state["attuned_to"] == actor
                    if not can_use:
                        blocker = "attuned_to_another" if state["attuned_to"] else "attunement_required"
            elif state["holder"] == actor and state["containment_known"] and attunement is False:
                can_use = True
        if state["loan"] is not None:
            state["loan"]["overdue"] = at > state["loan"]["due_at"]
        return _receipt(status="verified" if coverage is not None else "partial_evidence", context=context,
                        clock=clock, at=at, artifact=artifact["id"], opening_source=origin, coverage=coverage,
                        last_confirmed=state, accepted=observations, pending=pending, actor=actor,
                        custody_and_attunement_permit_use=can_use, blocker=blocker)
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt(status="invalid_request", reason=str(exc))


def inspect_intelligent_item(request: dict, *, evaluator=None) -> dict:
    """Evaluate an exact, sourced action using the existing item-conflict procedure."""
    try:
        object_fields(request, SCOPE_FIELDS | {"item", "action", "outcomes"}, {"coverage"})
        context, clock, at, sources = scope(request)
        item, action = request["item"], request["action"]
        mechanics = {"wielder_test", "item_test", "duration_rule"}
        object_fields(item, {"id", "revision", "ratified", "effective_at", "triggers", "source"} | mechanics,
                      {"superseded_at", "outcomes_from"})
        object_fields(action, {"id", "actor", "wording", "source", "perceived"},
                      {"perception_source", "trigger", "trigger_source"})
        require(all(text(item[key]) for key in {"id", "revision"} | mechanics)
                and unique_text_list(item["triggers"]) and item["triggers"], "item needs versioned mechanics and exact triggers")
        require(integer(item["effective_at"]) and item["effective_at"] <= at
                and ("superseded_at" not in item or (integer(item["superseded_at"]) and at < item["superseded_at"])),
                "item version must govern at the requested cutoff")
        require(item["ratified"] is True, "the exact item version must be ratified")
        require(all(text(action[key]) for key in ("id", "actor", "wording"))
                and (type(action["perceived"]) is bool or action["perceived"] is None),
                "use the exact actor, action, and perception status")
        rule, declaration = (cited(sources, row["source"], context) for row in (item, action))
        trigger = action.get("trigger", action["wording"])
        trigger_source = None
        if "trigger" in action:
            require(text(trigger) and trigger in item["triggers"], "bind the action to an exact ratified trigger")
            trigger_source = cited(sources, action.get("trigger_source"), context)
        else:
            require("trigger_source" not in action, "supply the explicit trigger for this applicability source")
        perception = None
        if action["perceived"] is not None:
            perception = cited(sources, action.get("perception_source"), context)
        history_from = item.get("outcomes_from", 0)
        require(integer(history_from) and history_from <= at,
                "prior outcome coverage starts at an exact sourced tick")
        coverage = _coverage(request, context, at, sources, history_from)
        log, active = [], []
        for event, ref in timeline(request["outcomes"], context, clock, at, sources):
            object_fields(event, {"id", "at", "until", "source", "item", "wielder", "outcome", "revision", "status"},
                          {"clock", "order"})
            require(event["item"] == item["id"] and event["wielder"] == action["actor"]
                    and integer(event["until"]) and event["until"] > event["at"] and text(event["outcome"])
                    and text(event["revision"]) and event["status"] in ("accepted", "reported", "proposed"),
                    "conflict outcome must match the exact item and actor, with a valid binding interval")
            if event["status"] == "accepted":
                require((event["revision"] == item["revision"]) == (event["at"] >= item["effective_at"]),
                        "each accepted outcome must retain the item revision governing when it was decided")
                log.append({"kind": "item_outcome", **event})
                if at < event["until"]:
                    active.append({**event, "source": ref})
        require(len(active) <= 1, "overlapping active item outcomes need a controlling ruling")
        finding = {"context": context, "clock": clock, "at": at, "item": item["id"], "revision": item["revision"],
                   "action": action["id"], "rule": rule, "declaration": declaration, "perception": perception,
                   "declared_wording": action["wording"], "trigger": trigger if trigger in item["triggers"] else None,
                   "trigger_source": trigger_source,
                   "coverage": coverage, "binding_outcome": active[0] if active else None}
        if not active and action["perceived"] is None:
            return _receipt(status="perception_required", **finding)
        if not active and coverage is None and action["perceived"] and trigger in item["triggers"]:
            return _receipt(status="outcome_history_required", **finding)
        facts = {"item": item["id"], "wielder": action["actor"], "action": trigger,
                 "source": rule["url"], "perceived": action["perceived"] is True,
                 **{key: item[key] for key in mechanics | {"triggers"}}}
        adjudicate = scene_engine if evaluator is None else evaluator
        try:
            evaluated = adjudicate("item_conflict", at=at, facts=facts, episodes=log)
        except (OSError, SubprocessError, ValueError) as exc:
            return _receipt(status="procedure_unavailable", reason=str(exc), **finding)
        require(isinstance(evaluated, dict) and evaluated.get("status") in ("bound outcome", "inactive", "contest due"),
                "the existing item-conflict evaluator did not produce a supported result")
        return _receipt(status=evaluated["status"], **finding, procedure="item_conflict", finding=evaluated)
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt(status="invalid_request", reason=str(exc))


def inspect_oath_bargain(request: dict) -> dict:
    """Show which exact clauses an act touches and which outcomes were recorded."""
    try:
        object_fields(request, SCOPE_FIELDS | {"agreement", "events"}, {"coverage", "proposed"})
        context, clock, at, sources = scope(request)
        agreement = request["agreement"]
        object_fields(agreement, {"id", "parties", "accepted_at", "ratified", "source", "clauses"},
                      {"expires_at", "adjudicators"})
        require(text(agreement["id"]) and unique_text_list(agreement["parties"]) and len(agreement["parties"]) >= 2
                and integer(agreement["accepted_at"]) and type(agreement["ratified"]) is bool,
                "agreement needs a stable ID, parties, and recorded ratification status")
        signers, adjudicators = agreement["parties"], agreement.get("adjudicators", [])
        starts, expires = agreement["accepted_at"], agreement.get("expires_at")
        require(unique_text_list(adjudicators) and (expires is None or (integer(expires) and starts < expires)),
                "expiry must follow acceptance, and adjudicators need exact IDs")
        origin = cited(sources, agreement["source"], context)
        if not agreement["ratified"] or starts > at:
            return _receipt(status="not_binding_at_cutoff", agreement=agreement["id"], source=origin, at=at)
        coverage = _coverage(request, context, at, sources, starts)
        require(isinstance(agreement["clauses"], list) and agreement["clauses"], "supply the original scoped clauses")
        clauses = {}
        for clause in agreement["clauses"]:
            object_fields(clause, {"id", "text", "actor", "beneficiary", "action", "target", "effect", "source"},
                          {"due_at", "exceptions"})
            require(all(text(clause[key]) for key in ("id", "text", "action", "target"))
                    and clause["id"] not in clauses and clause["actor"] in signers and clause["beneficiary"] in signers
                    and clause["actor"] != clause["beneficiary"]
                    and clause["effect"] in ("required", "prohibited", "permitted"), "clause needs exact scope and parties")
            deadline = clause.get("due_at")
            require(deadline is None or (integer(deadline) and starts <= deadline and (expires is None or deadline <= expires)),
                    "clause deadline must fall in the agreement interval")
            exceptions = clause.get("exceptions", {})
            require(isinstance(exceptions, dict) and all(text(key) and text(value) for key, value in exceptions.items()),
                    "exact exception IDs and text are required")
            clauses[clause["id"]] = {**clause, "source": cited(sources, clause["source"], context)}
        outcomes, pending = {}, []
        for event, ref in timeline(request["events"], context, clock, at, sources):
            object_fields(event, {"id", "at", "source", "agreement", "clause", "actor", "status", "kind"}, {"clock", "order"})
            require(event["agreement"] == agreement["id"] and event["clause"] in clauses and starts <= event["at"]
                    and event["status"] in ("accepted", "reported", "proposed"), "agreement event falls outside its scope")
            row = {**event, "source": ref}
            if event["status"] != "accepted":
                pending.append(row)
                continue
            clause = clauses[event["clause"]]
            allowed = {"fulfilled": [clause["actor"]], "waived": [clause["beneficiary"]], "breach_recorded": adjudicators}
            require(event["kind"] in allowed and event["actor"] in allowed[event["kind"]],
                    "a recorded outcome needs the authorized signatory or adjudicator")
            require(event["clause"] not in outcomes, "multiple outcomes require an explicit superseding agreement receipt")
            outcomes[event["clause"]] = row
        proposal = request.get("proposed")
        touched, proposal_source = [], None
        if proposal is not None:
            object_fields(proposal, {"actor", "action", "target", "source"}, {"exceptions"})
            require(all(text(proposal[key]) for key in ("actor", "action", "target")), "proposed act needs exact scope")
            proposal_source = cited(sources, proposal["source"], context)
            exceptions = proposal.get("exceptions", {})
            require(isinstance(exceptions, dict), "exception evidence must be keyed by exact exception ID")
            matching = [term for term in clauses.values() if all(term[key] == proposal[key]
                                                                for key in ("actor", "action", "target"))]
            admissible = {key for term in matching for key in term.get("exceptions", {})}
            require(exceptions.keys() <= admissible, "an exception must come from an exact matching clause")
            for term in matching:
                support = [{"id": key, "text": term["exceptions"][key], "source": cited(sources, source, context)}
                           for key, source in exceptions.items() if key in term.get("exceptions", {})]
                touched.append({**term, "exception_evidence": support})
        statuses = {}
        for key, term in clauses.items():
            if key in outcomes:
                statuses[key] = outcomes[key]["kind"]
            elif expires is not None and at >= expires:
                statuses[key] = "term_expired"
            elif term.get("due_at") is not None and at >= term["due_at"]:
                statuses[key] = "deadline_reached"
            else:
                statuses[key] = "open_in_supplied_record" if coverage else "coverage_required"
        return _receipt(status="expired" if expires is not None and at >= expires else "inspected",
                        context=context, clock=clock, at=at, agreement=agreement["id"], source=origin,
                        coverage=coverage, clause_status=statuses, recorded_outcomes=outcomes,
                        touched_clauses=touched, pending=pending, proposed_action_held=proposal is not None,
                        proposal_source=proposal_source)
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt(status="invalid_request", reason=str(exc))


def inspect_attribution(request: dict) -> dict:
    """Distinguish a faction's recorded credit or blame from a delivered claim and from canon."""
    try:
        object_fields(request, SCOPE_FIELDS | {"incident", "claims", "deliveries"}, {"audience"})
        context, clock, at, sources = scope(request)
        incident, audience = request["incident"], request.get("audience")
        object_fields(incident, {"id", "at", "source"})
        require(text(incident["id"]) and integer(incident["at"]) and incident["at"] <= at
                and (audience is None or text(audience)), "an incident needs a stable ID, past tick and exact audience if supplied")
        origin = cited(sources, incident["source"], context)
        claims, by_receiver = {}, {}
        for claim, ref in timeline(request["claims"], context, clock, at, sources):
            object_fields(claim, {"id", "at", "incident", "speaker", "subject", "kind", "basis", "statement", "source"},
                          {"clock", "order"})
            require(claim["incident"] == incident["id"] and claim["at"] >= incident["at"]
                    and all(text(claim[key]) for key in ("speaker", "subject", "statement"))
                    and claim["kind"] in ("credit", "blame", "dispute")
                    and claim["basis"] in ("firsthand", "report", "inference", "official_record"),
                    "claim needs exact incident, attribution, wording, and evidence basis")
            claims[claim["id"]] = {**claim, "source": ref}
        for row, ref in timeline(request["deliveries"], context, clock, at, sources):
            object_fields(row, {"id", "at", "claim", "receiver", "method", "source"},
                          {"clock", "order", "recorded_effect", "accuracy", "received_statement",
                           "reported_speaker", "reported_subject"})
            claim_id, recipient = row["claim"], row["receiver"]
            require(text(recipient) and text(claim_id) and claim_id in claims and row["at"] >= claims[claim_id]["at"],
                    "receipt must match a claim already made and its recorded receiver")
            method = row["method"]
            require(method in ("dispatch_only", "heard", "read", "recorded_belief"), "unknown attribution delivery method")
            require("recorded_effect" not in row or (method == "recorded_belief" and text(row["recorded_effect"])),
                    "only a recorded faction belief can attest a reputational effect")
            accuracy = row.get("accuracy", "exact")
            require(accuracy in ("exact", "partial", "distorted", "false"), "unknown recorded information accuracy")
            if accuracy != "exact":
                require(method != "dispatch_only" and text(row.get("received_statement"))
                        and _optional_text(row, {"reported_speaker", "reported_subject"}),
                        "distorted or partial delivery needs the exact received wording and attributed names if recorded")
            else:
                require(not {"received_statement", "reported_speaker", "reported_subject"} & row.keys(),
                        "exact receipt already inherits the recorded claim wording and attributions")
            if method != "dispatch_only" and audience in (None, recipient):
                visible_claim = claims[claim_id]
                if audience is not None and accuracy != "exact":
                    visible_claim = {"id": claim_id, "statement": row["received_statement"],
                                     "speaker": row.get("reported_speaker"), "subject": row.get("reported_subject")}
                by_receiver.setdefault(recipient, []).append({"receipt": {**row, "source": ref},
                                                              "claim": visible_claim, "accuracy": accuracy,
                                                              "recorded_belief": method == "recorded_belief"})
        return _receipt(status="inspected", context=context, clock=clock, at=at, incident=incident["id"],
                        incident_source=origin if audience is None else None, audience=audience,
                        claims=list(claims.values()) if audience is None else None, received=by_receiver)
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt(status="invalid_request", reason=str(exc))
