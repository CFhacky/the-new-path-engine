"""Compose the existing read-only evaluators at one GM checkpoint."""

from subprocess import SubprocessError

from .gm_catalog import norm
from .gm_scene import decide_engaged_npc, engage_npc
from .gm_table_dispatch import _preview_delegated_order
from .gm_table_equipment import _preflight_turn_budget
from .gm_table_evidence import evidence_digest, object_fields, require, validate_context
from .gm_table_tools import TABLE_TOOLS
from .gm_workflow_sources import workflow_lane


_TOOL = {tool.__name__: tool for tool in TABLE_TOOLS}
_ORDERS = {
    "encounter": ("preflight_turn_budget", "review_unsupported_action"),
    "resume": ("resume_paused_encounter", "audit_resource_recovery"),
    "npc_scene": ("engage_npc", "decide_npc", "check_player_knowledge"),
    "investigation": ("build_investigation_evidence_board", "check_player_knowledge"),
    "dispatch": ("trace_dispatch_delivery", "check_office_mandate"),
    "delegation": ("preview_delegated_order", "check_crew_availability", "forecast_route_supply",
                   "audit_treasury_commitments"),
    "downtime": ("forecast_cross_lane_clocks", "preview_world_moves_while_waiting"),
    "logistics": ("check_crew_availability", "forecast_route_supply"),
    "treasury": ("audit_treasury_commitments",),
    "project": ("forecast_project_critical_path",),
    "ruling": ("preview_ruling_change",),
    "handoff": ("verify_cross_gm_receipt", "compare_campaign_checkpoints"),
}
_ANY_PRIMARY = {"resume", "npc_scene", "downtime", "logistics"}
_ACCEPTED = {
    "gate_player_declaration": {"ready"},
    "resume_paused_encounter": {"ready", "prepared"},
    "project_paper_doll": {"projected"},
    "preflight_turn_budget": {"eligible"},
    "audit_resource_recovery": {"verified"},
    "review_unsupported_action": {"no_static_refusal"},
    "engage_npc": {"engaged"},
    "decide_npc": {"decided"},
    "check_player_knowledge": {"supported"},
    "trace_dispatch_delivery": {"traced"},
    "forecast_cross_lane_clocks": {"forecast"},
    "check_office_mandate": {"authorized"},
    "check_crew_availability": {"available"},
    "forecast_route_supply": {"feasible"},
    "audit_treasury_commitments": {"verified"},
    "forecast_project_critical_path": {"forecast"},
    "preview_delegated_order": {"ready"},
    "preview_world_moves_while_waiting": {"forecast"},
    "compare_campaign_checkpoints": {"compared"},
    "build_investigation_evidence_board": {"assembled"},
    "preview_ruling_change": {"preview"},
    "verify_cross_gm_receipt": {"verified", "verified_replay"},
}
_ENCOUNTER_SUPPORT = {"gate_player_declaration": "player_declaration", "project_paper_doll": "paper_doll"}


class _Held(Exception):
    """Stop before running the parent evaluator's downstream stage."""

    def __init__(self, tool, status):
        self.tool, self.status = tool, status


def _packets(workflow, context, inputs):
    require(isinstance(workflow, str) and workflow in _ORDERS, "unknown GM workflow")
    order = _ORDERS[workflow]
    extras = _ENCOUNTER_SUPPORT.keys() if workflow == "encounter" else ()
    object_fields(inputs, set(), {*order, *extras})
    selected = [name for name in order if name in inputs]
    missing = [] if selected and (workflow in _ANY_PRIMARY or order[0] in selected) else [order[0]]
    if workflow == "downtime":
        require(len(selected) <= 1, "choose one clock forecast, or the world-move forecast that includes clocks")
    if workflow == "npc_scene" and "decide_npc" in selected and "engage_npc" not in selected:
        missing.append("engage_npc")
    packets = {}
    for name, request in inputs.items():
        require(isinstance(request, dict) and validate_context(request.get("context")) == context,
                f"{name} must use the exact workflow checkpoint")
        packets[name] = dict(request)
    if workflow == "encounter" and "preflight_turn_budget" in packets:
        budget = packets["preflight_turn_budget"]
        for name, slot in _ENCOUNTER_SUPPORT.items():
            if name in packets:
                require(slot not in budget or budget[slot] == packets[name], f"conflicting {slot} evidence")
                budget[slot] = packets.pop(name)
            if slot in budget:
                require(isinstance(budget[slot], dict) and validate_context(budget[slot].get("context")) == context,
                        f"{slot} must use the exact workflow checkpoint")
        if "player_declaration" not in budget:
            missing.append("gate_player_declaration")
    return selected, packets, missing


def _engage_npc(request):
    object_fields(request, {"context", "lane", "subject", "at"}, {"role", "area", "area_key"})
    arguments = {key: value for key, value in request.items() if key != "context"}
    result = engage_npc(**arguments)
    if "error" in result:
        return result | {"status": "blocked", "writes": 0}
    require(isinstance(result.get("profile"), dict), "NPC engagement did not return a profile")
    return result | {"status": "engaged", "writes": 0}


def _decide_npc(request, profile):
    object_fields(request, {"context", "lane", "subject", "at", "ask"})
    require(isinstance(request["ask"], dict), "NPC decision requires the original request as a typed ask")
    result = decide_engaged_npc(request["lane"], request["subject"], request["at"], profile, request["ask"])
    require(result.get("committed") is not True, "a scene workflow is read-only")
    status = result.get("status", "unresolved" if result.get("ruling_required") else "decided")
    return result | {"status": status, "writes": 0}


def _verify_journal_lane(context, lane):
    def universe(value):
        scoped = norm(value)
        return "u2" if scoped in {"u2", "universe 2", "the new path universe 2"} else scoped

    require(isinstance(lane, str), "Supply a journal key with universe, exact lane and clock")
    parts = [part.strip() for part in lane.split("/")]
    require(len(parts) in {3, 4} and all(norm(part) for part in parts),
            "Supply a journal key with universe, exact lane and clock")
    require(universe(parts[0]) == universe(context["universe"])
            and workflow_lane(" ".join(parts[1:-1])) == workflow_lane(context["lane"]),
            "The scene journal key is outside this workflow's universe or lane")


def _verify_companion(workflow, context, packets):
    if workflow == "npc_scene" and "engage_npc" in packets:
        _verify_journal_lane(context, packets["engage_npc"].get("lane"))
    if workflow == "npc_scene" and "decide_npc" in packets:
        engaged, decision = (packets[name] for name in ("engage_npc", "decide_npc"))
        require(all(engaged.get(key) == decision.get(key) for key in ("lane", "subject", "at")),
                "NPC profile and decision must use the same journal lane, identity and cutoff")
    if workflow == "investigation" and "check_player_knowledge" in packets:
        board = packets["build_investigation_evidence_board"]
        knowledge = packets["check_player_knowledge"]
        require(board.get("viewer") == knowledge.get("actor") and board.get("at") == knowledge.get("at"),
                "evidence board and knowledge check must use the same viewer and cutoff")
    if workflow == "dispatch" and "check_office_mandate" in packets:
        delivery, office = (packets[name] for name in ("trace_dispatch_delivery", "check_office_mandate"))
        require(delivery.get("at") == office.get("at") and delivery.get("clock") == office.get("clock"),
                "dispatch and mandate must use the same clock and cutoff")


def run_workflow_steps(workflow: str, context: dict, inputs: dict) -> dict:
    """Run an ordered task preview using the actual local evaluators and exact input receipts."""
    report = {"workflow": workflow, "context": context, "steps": [], "results": {}, "writes": 0}
    try:
        context = validate_context(context)
        selected, packets, missing = _packets(workflow, context, inputs)
        if missing:
            return report | {"status": "needs_input", "required_inputs": missing}
        _verify_companion(workflow, context, packets)
    except (KeyError, TypeError, ValueError) as exc:
        return report | {"status": "invalid_request", "reason": str(exc)}

    def invoke(name, packet, *, parent=None, stop_child=False):
        input_sha = None
        try:
            require(validate_context(packet.get("context")) == context,
                    f"{name} must use the exact workflow checkpoint")
            input_sha = evidence_digest(packet)
            if name == "preflight_turn_budget":
                outcome = _preflight_turn_budget(packet, child(name, "gate_player_declaration", True),
                                                 child(name, "project_paper_doll", True))
            elif name == "preview_delegated_order":
                outcome = _preview_delegated_order(packet, child(name, "check_office_mandate"),
                                                   child(name, "trace_dispatch_delivery"))
            elif name == "engage_npc":
                outcome = _engage_npc(packet)
            elif name == "decide_npc":
                outcome = _decide_npc(packet, report["results"]["engage_npc"]["profile"])
            else:
                outcome = _TOOL[name](packet)
        except (KeyError, OSError, SubprocessError, TypeError, ValueError) as exc:
            # Missing native evaluator or unsupported typed input is visible as a stopped route.
            outcome = {"status": "blocked", "reason": str(exc), "writes": 0}
        status = outcome["status"]
        result_sha = evidence_digest(outcome)
        step = {"tool": name, "status": status, "input_sha256": input_sha, "result_sha256": result_sha}
        if parent is not None:
            step["within"] = parent
        report["steps"].append(step)
        if name in report["results"]:
            report.setdefault("earlier_results", {}).setdefault(name, []).append(report["results"][name])
        report["results"][name] = outcome
        if stop_child and status not in _ACCEPTED[name]:
            raise _Held(name, status)
        return outcome

    def child(parent, name, stop=False):
        return lambda packet: invoke(name, packet, parent=parent, stop_child=stop)

    for index, name in enumerate(selected):
        try:
            packet = packets[name]
            if name == "decide_npc" and isinstance(packet.get("ask"), dict) and "responses" in packet["ask"]:
                original = packet | {"ask": {key: value for key, value in packet["ask"].items() if key != "responses"}}
                outcome = invoke(name, original)
                if outcome["status"] == "consider_responses":
                    outcome = invoke(name, packet)
            else:
                outcome = invoke(name, packet)
        except _Held as stop:
            return report | {"status": "blocked", "blocked_at": stop.tool, "tool_status": stop.status,
                             "remaining": selected[index:]}
        status = outcome["status"]
        if name == "decide_npc" and status == "consider_responses":
            return report | {"status": "needs_input", "blocked_at": name, "tool_status": status,
                             "required_inputs": ["decide_npc.ask.responses"], "remaining": selected[index:]}
        if status not in _ACCEPTED[name]:
            remaining = selected[index + 1:]
            if name == "preflight_turn_budget" and status == "blocked" and "review_unsupported_action" in remaining:
                # A diagnosis of the refusal is allowed; it cannot restore permission to proceed.
                invoke("review_unsupported_action", packets["review_unsupported_action"])
                remaining = []
            return report | {"status": "blocked", "blocked_at": name, "tool_status": status, "remaining": remaining}
    return report | {"status": "completed"}
