"""Inspect advancement and compare hypothetical alternatives against a frozen record."""

from collections import Counter

from .gm_table_agency import check_player_knowledge, gate_player_declaration
from .gm_table_audit import _replay_check
from .gm_table_dispatch import cited, scope, timeline
from .gm_table_equipment import preflight_turn_budget
from .gm_table_evidence import evidence_digest, integer, object_fields, require, text, validate_context
from .gm_table_forecast import forecast_cross_lane_clocks
from .gm_table_treasury import audit_treasury_commitments


_READ_ONLY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False}
_STAGES = {"earned": None, "awarded": "earned", "applied": "awarded"}
_EVENT_FIELDS = {"id", "grant_id", "actor", "clock", "at", "order", "status", "unit", "amount", "source"}


def _report(body):
    body = body | _READ_ONLY
    return body | {"receipt_sha256": evidence_digest(body)}


def _opening_grants(opening, actor, clock, at, sources, context):
    object_fields(opening, {"source", "revision", "actor", "clock", "at", "balances", "included_grants"})
    require((opening["actor"], opening["clock"]) == (actor, clock) and integer(opening["at"]) and
            opening["at"] <= at and text(opening["revision"]), "opening sheet must identify this actor, clock and revision")
    balances = opening["balances"]
    require(isinstance(balances, dict) and balances and all(text(k) and integer(v) for k, v in balances.items()),
            "opening balances must name their units and recorded integer totals")
    ids = opening["included_grants"]
    require(isinstance(ids, list) and all(text(i) for i in ids) and len(ids) == len(set(ids)),
            "opening sheet must enumerate its included grant IDs without duplicates")
    ref = cited(sources, opening["source"], context)
    require(ref["kind"] in {"ratified_sheet", "sheet", "checkpoint"}, "cite the original ratified opening sheet")
    return balances, set(ids), ref


def _grant_coverage(coverage, opening_at, actor, clock, at, sources, context):
    if coverage is None:
        return None
    object_fields(coverage, {"source", "actor", "clock", "start", "through", "complete"})
    require((coverage["actor"], coverage["clock"]) == (actor, clock) and integer(coverage["start"]) and
            integer(coverage["through"], coverage["start"]) and type(coverage["complete"]) is bool,
            "grant ledger coverage must identify this actor and clock")
    proof = cited(sources, coverage["source"], context)
    return proof if coverage["complete"] and coverage["start"] <= opening_at <= at <= coverage["through"] else None


def inspect_advancement(request: dict) -> dict:
    """Reconcile earned, awarded and applied grants against a ratified sheet and grant ledger."""
    try:
        object_fields(request, {"context", "actor", "clock", "at", "sources", "opening", "entries"}, {"coverage"})
        context, clock, at, sources = scope(request)
        actor, opening, entries = request["actor"], request["opening"], request["entries"]
        require(text(actor) and isinstance(entries, list), "supply a stable actor and ordered grant events")
        balances, included, opening_ref = _opening_grants(opening, actor, clock, at, sources, context)
        coverage = _grant_coverage(request.get("coverage"), opening["at"], actor, clock, at, sources, context)
        for row in entries:
            object_fields(row, _EVENT_FIELDS, {"receipt_id", "close_id", "effect_id"})
            require(text(row["id"]) and text(row["grant_id"]) and integer(row["at"]) and integer(row["order"]) and
                    row["unit"] in balances and integer(row["amount"], 1) and
                    row["status"] in _STAGES and (row["actor"], row["clock"]) == (actor, clock),
                    "grant event must identify a supported stage, actor, clock, unit and positive amount")
            cited(sources, row["source"], context)
            if row["status"] in {"awarded", "applied"}:
                require(text(row.get("receipt_id")), "award or application needs the original receipt ID")
            if row["status"] == "applied":
                require(text(row.get("effect_id")), "application needs the original effect ID")
        grants, application_receipts, applied_in_window = {}, set(), Counter()
        for row, ref in timeline(entries, context, clock, at, sources):
            grant_id, unit, amount, stage = (row[k] for k in ("grant_id", "unit", "amount", "status"))
            current = grants.setdefault(grant_id, {"id": grant_id, "unit": unit, "amount": amount,
                                                   "status": None, "history": []})
            require((current["unit"], current["amount"], current["status"]) == (unit, amount, _STAGES[stage]),
                    f"grant {grant_id} has inconsistent value, unit or transition")
            if stage == "applied":
                effect_id = row["effect_id"]
                require(effect_id not in application_receipts, "application effect reused by another grant")
                application_receipts.add(effect_id)
                if row["at"] > opening["at"]:
                    require(grant_id not in included, "application repeats a grant already included on the sheet")
                    applied_in_window[unit] += amount
                else:
                    require(grant_id in included, "an older application is missing from the ratified sheet coverage")
            current["status"] = stage
            current["history"].append(row | {"source": ref})
        return _report({
            "status": "verified" if coverage else "partial", "context": context, "actor": actor,
            "clock": clock, "as_of": at, "opening_source": opening_ref, "coverage_source": coverage,
            "opening_revision": opening["revision"], "opening_totals": balances,
            "projected_sheet_totals": {unit: value + applied_in_window[unit] for unit, value in balances.items()}
            if coverage else None,
            "applied_since_opening": dict(applied_in_window), "grants": list(grants.values()),
            "pending_formal_award": [key for key, grant in grants.items() if grant["status"] == "earned"],
            "formally_awarded_unapplied": [key for key, grant in grants.items() if grant["status"] == "awarded"],
            "beyond_checkpoint": sorted({row["id"] for row in entries if integer(row.get("at"), at + 1)}),
        })
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        return _report({"status": "invalid_request", "reason": str(error)})


def _shared_snapshot(snapshot, context, sources):
    object_fields(snapshot, {"source", "record"})
    record = snapshot["record"]
    object_fields(record, {"id", "clock", "at", "revision"}, {"declaration_evidence", "turn", "clocks", "treasury", "knowledge"})
    require(record["id"] == context["id"] and text(record["clock"]) and integer(record["at"]) and
            text(record["revision"]), "the exact frozen checkpoint and its revision are required")
    ref = cited(sources, snapshot["source"], context)
    require(ref["context"] == context and ref["kind"] == "checkpoint", "the comparison must cite its exact frozen checkpoint")
    require(sources[snapshot["source"]].get("sha256") == evidence_digest(record), "checkpoint readback digest mismatch")
    return record, ref


def _branch(branch, record, context, sources, dice):
    object_fields(branch, {"id", "declaration", "source"}, {"stop_after", "turn_steps", "advance", "entries", "draft", "check"})
    branch_id = branch["id"]
    require(text(branch_id) and text(branch["declaration"]), "branch needs a stable ID and a literal hypothetical declaration")
    ref = cited(sources, branch["source"], context)
    require(ref["context"] == context and ref["kind"] == "player_message",
            "the hypothetical option must identify its source at the frozen checkpoint")
    common = {"context": context, "sources": sources}
    gate_request = common | {"declaration": branch["declaration"], "declaration_id": branch_id,
                             "declaration_source": branch["source"], "at": record["at"],
                             "evidence": record.get("declaration_evidence", [])}
    if "stop_after" in branch:
        gate_request["stop_after"] = branch["stop_after"]
    gate = gate_player_declaration(gate_request)
    checks = {"declaration": gate}
    result = {"id": branch_id, "source": ref, "checks": checks, "status": "held"}
    if gate["status"] != "ready":
        return result
    if "turn_steps" in branch:
        require(isinstance(record.get("turn"), dict), "the frozen checkpoint lacks the turn budget and abilities")
        checks["turn"] = preflight_turn_budget(record["turn"] | common | {
            "declaration": branch["turn_steps"], "player_declaration": gate_request})
        if checks["turn"]["status"] != "eligible":
            return result
    if "advance" in branch:
        clocks = record.get("clocks")
        require(isinstance(clocks, dict) and branch["advance"].get("clock") == record["clock"] and
                clocks.get("clocks", {}).get(record["clock"], {}).get("now") == record["at"],
                "hypothetical elapsed time must start at the frozen checkpoint's clock")
        checks["clock"] = forecast_cross_lane_clocks(clocks | common | {"advance": branch["advance"]})
    if "entries" in branch:
        treasury = record.get("treasury")
        require(isinstance(treasury, dict) and isinstance(branch["entries"], list) and
                isinstance(treasury.get("entries"), list), "the frozen checkpoint lacks the treasury")
        checks["treasury"] = audit_treasury_commitments(treasury | common | {
            "entries": treasury["entries"] + branch["entries"]})
    if "draft" in branch:
        knowledge = record.get("knowledge")
        require(isinstance(knowledge, dict), "the frozen checkpoint lacks established character knowledge")
        checks["disclosure"] = check_player_knowledge(knowledge | common | {"at": record["at"], "draft": branch["draft"]})
    if "check" in branch:
        check = branch["check"]
        object_fields(check, {"source", "arguments"})
        require(dice is not None and isinstance(check["arguments"], dict), "both alternatives need the same recorded dice")
        rule = cited(sources, check["source"], context)
        require(rule["kind"] in {"ruling", "rule", "ratified_sheet", "sheet"} and
                sources[check["source"]].get("sha256") == evidence_digest(check["arguments"]),
                "branch check arguments must match their sourced rules and sheet binding")
        checks["captured_dice_replay"] = _replay_check(dice["operation"], check["arguments"], dice["values"]) | {"source": rule}
    result["status"] = "review" if any(check.get("status") in {"invalid_request", "partial", "unverified",
        "needs_reconciliation", "revise_draft"} for check in checks.values()) else "previewed"
    return result


def compare_hypothetical_branches(request: dict) -> dict:
    """Compare two hypothetical options using one pinned snapshot and optionally one captured dice receipt."""
    try:
        object_fields(request, {"context", "sources", "snapshot", "branches"}, {"dice"})
        context, sources = validate_context(request["context"]), request["sources"]
        record, ref = _shared_snapshot(request["snapshot"], context, sources)
        branches, dice = request["branches"], request.get("dice")
        require(isinstance(branches, list) and len(branches) == 2 and all(isinstance(b, dict) for b in branches) and
                branches[0]["id"] != branches[1]["id"], "compare two different named alternatives")
        checked = ["check" in option for option in branches]
        require(all(checked) if dice is not None else not any(checked), "both branches must share one captured dice input")
        dice_ref = None
        if dice is not None:
            object_fields(dice, {"source", "operation", "values"})
            require(dice["operation"] in {"check_35e", "check_gurps"}, "a supported 3.5e or GURPS check is required")
            dice_ref = cited(sources, dice["source"], context)
            require(dice_ref["context"] == context and dice_ref["kind"] == "dice_receipt" and
                    sources[dice["source"]].get("sha256") == evidence_digest(dice["values"]),
                    "captured dice must match the checkpoint's original receipt")
        outcomes = [_branch(option, record, context, sources, dice) for option in branches]
        names = sorted(set(outcomes[0]["checks"]) | set(outcomes[1]["checks"]))
        differences = [name for name in names if outcomes[0]["checks"].get(name) != outcomes[1]["checks"].get(name)]
        return _report({"status": "prepared" if all(branch["status"] == "previewed" for branch in outcomes) else "hold",
                        "context": context, "mode": "hypothetical", "as_of": record["at"], "clock": record["clock"],
                        "checkpoint_source": ref, "checkpoint_sha256": evidence_digest(record),
                        "captured_dice_source": dice_ref, "branches": outcomes, "checks_with_differences": differences})
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, StopIteration) as error:
        return _report({"status": "invalid_request", "reason": str(error)})
