"""Preview the first sourced interrupt at an unresolved combat event."""

from ..fused_round import defense_gate
from .gm_table_agency import gate_player_declaration
from .gm_table_equipment import RULE_SOURCES, STATE_SOURCES, preflight_turn_budget
from .gm_table_evidence import (evidence_digest, integer, object_fields, require,
                                source_reference, text, unique_text_list, validate_context)


KINDS = {"ready", "immediate", "defense", "counter"}
PHASES = {"before_action", "movement_crossing", "before_resolution", "active_defense", "after_resolution"}
ALLOWED_PAYMENTS = {"ready": {"ready_release"}, "immediate": {"immediate"},
                    "counter": {"immediate", "reaction", "ready_release"}}
BOUNDARY = {"scope": "gm_only", "writes": 0, "rolls": 0, "time_advanced": False, "played": False}


def _proof(request, key, kinds, *, checkpoint=False):
    result = source_reference(request["sources"], key, request["context"], require_context=checkpoint)
    require(result["kind"] in kinds, f"Use controlling evidence for {key}")
    return result


def _receipt(result):
    result = result | BOUNDARY
    return result | {"receipt_sha256": evidence_digest(result)}


def _event(request):
    event = request["event"]
    object_fields(event, {"id", "actor", "kind", "phase", "turn_index", "status", "source"},
                  {"at", "step_id", "action", "target"})
    require(all(text(event[key]) for key in ("id", "actor", "kind", "phase"))
            and event["phase"] in PHASES and integer(event["turn_index"])
            and event["status"] in ("pending", "resolved", "cancelled"),
            "Identify the event, actor, resolution status, phase and exact turn")
    require(event["phase"] != "active_defense" or text(event.get("target")),
            "Bind an active-defense event to the exact strike target")
    return event, _proof(request, event["source"], STATE_SOURCES, checkpoint=True)


def _order(request):
    order = request["order"]
    object_fields(order, {"source", "groups"}, {"initiative", "initiative_source"})
    rule = _proof(request, order["source"], RULE_SOURCES)
    groups = order["groups"]
    require(isinstance(groups, list) and 1 <= len(groups) <= len(KINDS)
            and all(unique_text_list(group) and group for group in groups),
            "Supply a sourced sequence of nonempty priority groups")
    ranks = {kind: index for index, group in enumerate(groups) for kind in group}
    require(ranks.keys() <= KINDS and len(ranks) == sum(map(len, groups)),
            "Each supported window kind can occur in only one priority group")
    initiative = order.get("initiative", [])
    require(unique_text_list(initiative) and len(initiative) <= 100, "Use unique sourced initiative actors")
    require(bool(initiative) == ("initiative_source" in order), "Initiative order needs a checkpoint citation")
    initiative_proof = (_proof(request, order["initiative_source"], STATE_SOURCES, checkpoint=True)
                        if initiative else None)
    return ranks, initiative, rule, initiative_proof


def _declared_event(request, event):
    if "player_declaration" not in request:
        return None, True
    declaration = request["player_declaration"]
    require(isinstance(declaration, dict) and declaration.get("context") == request["context"]
            and integer(event.get("at")) and declaration.get("at") == event["at"],
            "The original player declaration must use the same checkpoint and event clock")
    require(text(event.get("step_id")) and text(event.get("action")),
            "Bind the event to the original declaration step and literal action")
    result = gate_player_declaration(declaration)
    if result["status"] == "invalid_request":
        raise ValueError(result["error"])
    step = next((row for row in result["steps"] if row["id"] == event["step_id"]), None)
    authorized = bool(step and step.get("action") == event["action"] and (
        step["status"] == "explicit" or step.get("finding") == "condition_met"))
    return {"status": result["status"], "receipt_sha256": result["receipt_sha256"],
            "stop_reason": result["stop_reason"], "step_id": event["step_id"],
            "tool": "gate_player_declaration"}, authorized


def _defense(request, window):
    state = window.get("defense")
    if state is None:
        return {"status": "unresolved", "reason": "active_defense_evidence_missing"}
    object_fields(state, {"source", "would_hit", "confirmed_critical", "suppressed", "all_out", "options"})
    proof = _proof(request, state["source"], STATE_SOURCES, checkpoint=True)
    flags = ("would_hit", "confirmed_critical", "suppressed", "all_out")
    require(all(type(state[key]) is bool for key in flags), "Active defense needs exact hit and defense gates")
    require(state["would_hit"] or not state["confirmed_critical"], "A miss cannot be a confirmed critical")
    if not state["would_hit"]:
        return {"status": "closed", "reason": "attack_missed", "state_source": proof}
    gate = defense_gate(state["confirmed_critical"], state["suppressed"], state["all_out"])
    receipt = {"tool": "defense_gate", "state_source": proof}
    if gate != "roll":
        return receipt | {"status": "closed", "reason": gate}
    options = state["options"]
    require(isinstance(options, list) and len(options) <= 3, "Supply the available Dodge, Parry or Block options")
    supported = {}
    for option in options:
        object_fields(option, {"kind", "status", "source"})
        require(isinstance(option["kind"], str) and option["kind"] in {"dodge", "parry", "block"}
                and option["kind"] not in supported and option["status"] in ("available", "blocked", "unknown"),
                "Active defense options need unique known kinds and exact availability")
        supported[option["kind"]] = {"kind": option["kind"], "status": option["status"],
                                      "source": _proof(request, option["source"], STATE_SOURCES, checkpoint=True)}
    if not supported or any(option["status"] == "unknown" for option in supported.values()):
        return receipt | {"status": "unresolved", "reason": "defense_options_unverified"}
    available = [option for option in supported.values() if option["status"] == "available"]
    return receipt | {"status": "eligible" if available else "closed", "options": available}


def _turn_check(request, window, event):
    packet = window.get("preflight")
    ability = window.get("ability")
    if packet is None or ability is None:
        return {"status": "unresolved", "reason": "turn_preflight_unavailable"}
    require(isinstance(packet, dict) and text(ability) and packet.get("context") == request["context"]
            and packet.get("actor") == window["actor"],
            "Use a single turn preflight for this actor, ability and checkpoint")
    budget = packet.get("budget")
    ability_data = packet.get("abilities", {}).get(ability)
    declaration = packet.get("declaration")
    require(isinstance(budget, dict) and budget.get("turn_index") == event["turn_index"]
            and budget.get("own_turn") is (window["actor"] == event["actor"]),
            "Reaction budget needs the event turn and the correct own-turn state")
    require(isinstance(ability_data, dict) and ability_data.get("kind") in ALLOWED_PAYMENTS[window["kind"]]
            and ability_data.get("trigger_kind") == event["kind"],
            "Bind the reaction to its actual ability and source-matching trigger")
    require(isinstance(declaration, list) and len(declaration) == 1 and isinstance(declaration[0], dict)
            and declaration[0].get("ability") == ability and declaration[0].get("trigger") == event["id"],
            "Preflight must cover only this reaction and the original event")
    result = preflight_turn_budget(packet)
    receipt = {"tool": "preflight_turn_budget", "ability": ability}
    if result["status"] == "invalid_request":
        return receipt | {"status": "unresolved", "reason": result["error"]}
    receipt["preflight_receipt_sha256"] = result["receipt_sha256"]
    step = result["steps"][0]
    if step["status"] != "eligible":
        reason = step["reason"]
        unverified = ("Unverified", "No attested", "A matching", "Form ", "Condition ", "Trigger kind")
        return receipt | {"status": "unresolved" if reason.startswith(unverified) else "closed", "reason": reason}
    return receipt | {"status": "eligible", "projected_pool_costs": step["pool_costs"]}


def _inspect_window(request, window, event):
    object_fields(window, {"id", "actor", "kind", "phase", "trigger_kind", "control", "source", "condition"},
                  {"preflight", "ability", "defense"})
    require(all(text(window[key]) for key in ("id", "actor", "kind", "phase", "trigger_kind"))
            and window["kind"] in KINDS and window["phase"] in PHASES and window["control"] in ("player", "gm"),
            "Each window needs exact identity, mechanism, phase and decision owner")
    if window["kind"] == "defense":
        require(window["phase"] == "active_defense" and {"preflight", "ability"}.isdisjoint(window),
                "Fused active defenses use the defense phase and defense evidence")
    else:
        require("defense" not in window, "Reaction abilities use their own attested preflight")
    if window["kind"] == "ready":
        require(window["phase"] in {"before_action", "movement_crossing"},
                "Ready responds before another actor's action or at a movement crossing")
    condition = window["condition"]
    readiness = {"perceives_trigger", "in_range", "present"}
    object_fields(condition, {"status", "source"}, readiness)
    require(condition["status"] in ("met", "unmet", "unknown"), "Give the sourced trigger condition status")
    row = {key: window[key] for key in ("id", "actor", "kind", "phase", "control")}
    row |= {"source": _proof(request, window["source"], RULE_SOURCES),
            "condition_source": _proof(request, condition["source"], STATE_SOURCES, checkpoint=True)}
    if window["trigger_kind"] != event["kind"] or window["phase"] != event["phase"]:
        return row | {"status": "closed", "reason": "different_trigger_or_phase"}
    if window["kind"] == "defense" and window["actor"] != event["target"]:
        return row | {"status": "closed", "reason": "not_the_strike_target"}
    if window["kind"] == "ready" and window["actor"] == event["actor"]:
        return row | {"status": "closed", "reason": "ready_requires_another_actor"}
    if condition["status"] == "unmet":
        return row | {"status": "closed", "reason": "trigger_condition_unmet"}
    if condition["status"] == "unknown":
        return row | {"status": "unresolved", "reason": "trigger_condition_unverified"}
    packet = window.get("preflight")
    ability = window.get("ability")
    abilities = packet.get("abilities", {}) if isinstance(packet, dict) else {}
    payment = abilities.get(ability, {}) if isinstance(abilities, dict) and text(ability) else {}
    if window["kind"] == "ready" or (isinstance(payment, dict) and payment.get("kind") == "ready_release"):
        require(all(condition.get(key) is None or type(condition[key]) is bool for key in readiness),
                "Ready perception, range and presence must be explicit or unknown")
        if any(condition.get(key) is False for key in readiness):
            return row | {"status": "closed", "reason": "ready_perception_range_or_presence_failed"}
        if any(condition.get(key) is None for key in readiness):
            return row | {"status": "unresolved", "reason": "ready_perception_range_or_presence_unverified"}
    if window["kind"] == "defense":
        return row | _defense(request, window)
    return row | _turn_check(request, window, event)


def _select(rows, ranks, initiative):
    pending = [row for row in rows if row["status"] in {"eligible", "unresolved"}]
    if not pending:
        return "no_open_window", [], None
    unranked = [row for row in pending if row["kind"] not in ranks]
    if unranked:
        return "ruling_required", unranked, "priority_source_omits_a_matching_window"
    earliest = min(ranks[row["kind"]] for row in pending)
    first = [row for row in pending if ranks[row["kind"]] == earliest]
    if len(first) > 1:
        # The roster orders simultaneous Ready responders by initiative. Other
        # mixed windows need an explicit ordering rule before either is chosen.
        if all(row["kind"] == "ready" and row["actor"] in initiative for row in first) \
                and len({row["actor"] for row in first}) == len(first):
            first = [min(first, key=lambda row: initiative.index(row["actor"]))]
        else:
            return "ruling_required", first, "overlapping_windows_need_order"
    decision = first[0]
    if decision["status"] == "unresolved":
        return "evidence_required", first, decision["reason"]
    return ("player_choice" if decision["control"] == "player" else "gm_window"), first, None


def inspect_reaction_windows(request: dict) -> dict:
    """Inspect the first Ready, immediate, defense or counter window without playing any action.

    Supply context, sources, event, order, windows and the current candidate
    coverage from the encounter. An incomplete list cannot establish priority.
    Bind a player-originating event to its exact declaration step when supplied.
    Use the ratified rule for order and the checkpoint for trigger evidence,
    budget, Ready reservation and initiative. Keep the whole result GM-only.
    """
    try:
        object_fields(request, {"context", "sources", "event", "order", "windows", "coverage"},
                      {"player_declaration"})
        context = validate_context(request["context"])
        event, event_proof = _event(request)
        summary = {"context": context, "event_id": event["id"], "event_source": event_proof,
                   "parent_action": event["status"]}
        if event["status"] != "pending":
            return _receipt(summary | {"status": "event_already_closed", "windows": [], "next_windows": []})
        ranks, initiative, rule, initiative_proof = _order(request)
        declaration, authorized = _declared_event(request, event)
        coverage = request["coverage"]
        object_fields(coverage, {"complete", "source"})
        require(type(coverage["complete"]) is bool, "Candidate-window coverage needs explicit completeness")
        summary |= {"order_source": rule, "initiative_source": initiative_proof, "declaration": declaration,
                    "coverage": {"complete": coverage["complete"], "source":
                                 _proof(request, coverage["source"], STATE_SOURCES, checkpoint=True)}}
        if not authorized:
            return _receipt(summary | {"status": "player_declaration_held", "windows": [], "next_windows": []})
        require(isinstance(request["windows"], list) and len(request["windows"]) <= 100,
                "Use a bounded list of attested candidate windows")
        rows = [_inspect_window(request, row, event) for row in request["windows"]]
        require(len({row["id"] for row in rows}) == len(rows), "Each window needs a unique ID")
        if not coverage["complete"]:
            return _receipt(summary | {"status": "evidence_required", "windows": rows, "next_windows": [],
                                       "reason": "candidate_window_coverage_incomplete"})
        status, first, reason = _select(rows, ranks, initiative)
        return _receipt(summary | {"status": status, "windows": rows, "next_windows": first, "reason": reason})
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return _receipt({"status": "invalid_request", "reason": str(error), "next_windows": []})
