"""Read-only recovery of a paused turn and audit of resource balances."""

from collections import defaultdict
from copy import deepcopy
import re

from . import roster
from .fused_round import Defender
from .gm_table_evidence import evidence_digest, source_reference, validate_context
from .resource_state import ENCOUNTER_CADENCES

PAUSE_FORMAT = "new-path-paused-encounter/1"
_REVISION = re.compile(r"^[0-9a-f]{40}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def text(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def object_fields(value, required, optional=()):
    require(isinstance(value, dict) and set(required) <= value.keys()
            and value.keys() <= set(required) | set(optional),
            "expected fields " + ", ".join(sorted(required)))


def unique_text_list(values):
    return (isinstance(values, list) and all(text(item) for item in values)
            and len(values) == len(set(values)))


def body(raw, *, pending_turn=False):
    require(isinstance(raw, dict) and text(raw.get("name")), "participant lacks an ID")
    require(type(raw.get("hp")) is int and integer(raw.get("max_hp"), 1)
            and integer(raw.get("nonlethal")), "participant HP, maximum and nonlethal are required")
    require(not raw.get("own_turn_active") or pending_turn,
            "open participant turn requires a pending interrupt or decision")
    unit = Defender(**raw)
    return {
        "id": unit.name,
        "hp": unit.hp,
        "max_hp": unit.max_hp,
        "nonlethal": unit.nonlethal,
        "nonlethal_condition": unit.nonlethal_condition(),
        "crippled": deepcopy(unit.crippled),
        "next_turn_suppressed": unit.incapacitated,
        "own_turns_completed": unit.own_turns_completed,
        "suppression_expires": unit.critical_expires_after_own_turn,
    }


def validate_faces(dice):
    require(isinstance(dice, list) and all(
        isinstance(roll, (list, tuple)) and len(roll) == 2 and integer(roll[0], 1)
        and integer(roll[1], 1) and roll[1] <= roll[0] for roll in dice),
        "invalid recorded dice")


def timeline_reference(sources, key, context):
    """Accept earlier anchors on the same lane with their original checkpoint IDs."""
    require(isinstance(sources, dict) and isinstance(key, str) and key in sources
            and isinstance(sources[key], dict), "a cited source is missing")
    recorded = validate_context(sources[key].get("context"))
    require(recorded["universe"] == context["universe"] and recorded["lane"] == context["lane"],
            "resource evidence is from a different universe or lane")
    return {**source_reference(sources, key, recorded, require_context=True), "context": recorded}


def ordered_boundary(state, paused):
    object_fields(state, {"seed", "offset", "state"}, {"events"})
    require(integer(state["seed"]) and integer(state["offset"]), "invalid seed or turn offset")
    require(isinstance(state["state"], list) and state["state"], "participant records required")
    people = [body(item, pending_turn=paused) for item in state["state"]]
    ids = [item["id"] for item in people]
    require(len(ids) == len(set(ids)), "duplicate participant ID")
    if "events" in state:
        events = state["events"]
        require(isinstance(events, list) and len(events) <= state["offset"],
                "events exceed committed turn count")
        for i, event in enumerate(events, state["offset"] - len(events)):
            require(isinstance(event, dict) and event.get("index") == i,
                    "committed event indices do not match the turn offset")
            validate_faces(event.get("dice"))
    continuation = {key: deepcopy(state[key]) for key in ("seed", "offset", "state")}
    return state["offset"], ids, people, continuation, {
        "turn_offset": state["offset"],
        "actor": None,
        "candidate_actors": [item["id"] for item in people
                             if item["hp"] > 0 and not item["nonlethal_condition"]],
        "candidate_targets": [item["id"] for item in people
                              if item["hp"] > 0 and item["nonlethal_condition"] != "unconscious"],
        "required": ["attacker", "targets"],
        "validator": "scripts.encounter.declaration",
        "requires_declared_turn": True,
    }, []


def roster_boundary(state, paused):
    require(isinstance(state, dict) and integer(state.get("seed")) and integer(state.get("index")),
            "invalid roster seed or turn index")
    actors, units, sheets = state.get("actors"), state.get("units"), state.get("sheets")
    require(isinstance(actors, list) and isinstance(units, list) and isinstance(sheets, list)
            and len(actors) == len(units) == len(sheets) and bool(actors),
            "roster actors, units and sheets must correspond")
    require(all(isinstance(actor, dict) for actor in actors), "invalid roster actor")
    ids = [actor.get("id") for actor in actors]
    require(unique_text_list(ids), "invalid roster actor IDs")
    order = state.get("order")
    require(isinstance(order, list) and all(integer(index) for index in order)
            and len(order) == len(ids) and set(order) == set(range(len(ids))),
            "invalid roster order")
    people = []
    for actor, unit in zip(ids, units):
        require(isinstance(unit, dict), "invalid roster unit")
        person = body(unit.get("native"), pending_turn=paused)
        require(person["id"] == actor, "participant record does not match the roster actor")
        person.update({key: deepcopy(unit[key]) for key in (
            "left", "statuses", "mods", "ongoing", "opportunity_left", "form") if key in unit})
        people.append(person)
    timeline = state.get("timeline")
    held = state.get("held", {})
    require(isinstance(held, dict) and set(held) <= set(ids), "invalid held Ready actor")
    if timeline is not None:
        object_fields(timeline, {"order", "pending", "round", "ready", "opened"})
        pending = timeline["pending"]
        require(unique_text_list(timeline["order"]) and timeline["order"] == [ids[i] for i in order]
                and unique_text_list(pending) and bool(pending) and set(pending) <= set(ids)
                and pending == [name for name in timeline["order"] if name in pending]
                and integer(timeline["round"], 1) and type(timeline["opened"]) is bool
                and isinstance(timeline["ready"], dict)
                and set(held) == set(timeline["ready"]), "invalid roster Ready timeline")
        require(not timeline["opened"] or paused, "open roster turn requires a pending decision")
        for name, item in held.items():
            object_fields(item, {"against", "when", "action"}, {"within"})
            require(item["against"] in ids and item["against"] != name
                    and text(item["action"]) and text(item["when"])
                    and item["when"] == timeline["ready"][name]
                    and ("within" not in item or integer(item["within"])),
                    "held Ready does not match the roster timeline")
    else:
        require(not held, "held Ready requires its roster timeline")
    if "tape" in state:
        validate_faces(state["tape"])
        require(integer(state.get("cursor")) and state["cursor"] <= len(state["tape"]),
                "invalid retained dice cursor")
    else:
        require("cursor" not in state, "retained dice cursor requires its tape")
    rnd, actor = roster.upcoming(state)
    return state["index"], ids, people, deepcopy(state), {
        "round": rnd,
        "actor": actor,
        "turn_index": state["index"],
        "validator": "scripts.kernel_bridge.turn",
        "requires_declared_turn": True,
        "winner": state.get("winner"),
    }, [{"actor": actor, **deepcopy(item)} for actor, item in held.items()]


def inspect_pause(packet, context, sources, link, sha):
    pending = packet["pending"]
    driver = packet["driver"]
    require(driver in ("ordered_turns", "roster"), "unknown encounter driver")
    inspect_boundary = roster_boundary if driver == "roster" else ordered_boundary
    cursor, ids, participants, continuation, constraints, held = inspect_boundary(
        packet["state"], pending is not None)
    banked = []
    seen = set()
    require(isinstance(packet["banked_dice"], list), "banked dice must be a list")
    for roll in packet["banked_dice"]:
        object_fields(roll, {"id", "dice", "source"})
        require(text(roll["id"]) and roll["id"] not in seen, "duplicate or missing roll ID")
        validate_faces(roll["dice"])
        require(bool(roll["dice"]), "banked roll has no dice")
        seen.add(roll["id"])
        banked.append({**deepcopy(roll), "source": source_reference(
            sources, roll["source"], context, require_context=True)})
    boundary = None
    if pending is not None:
        object_fields(pending, {"id", "at", "kind", "actor", "choices", "source"})
        require(text(pending["id"]) and pending["kind"] in ("interrupt", "decision")
                and type(pending["at"]) is int and pending["at"] == cursor
                and pending["actor"] in ids and unique_text_list(pending["choices"])
                and bool(pending["choices"]), "invalid pending choice at encounter cursor")
        boundary = {**deepcopy(pending), "source": source_reference(
            sources, pending["source"], context, require_context=True)}
        require(constraints.get("winner") is None, "closed encounter has a pending decision")
    if boundary:
        status = "awaiting_decision"
        constraints = {"choice_ids": boundary["choices"], "actor": boundary["actor"],
                       "requires_reviewed_continuation": True}
    elif constraints.get("winner") is not None:
        status, constraints = "complete", {"winner": constraints["winner"]}
    else:
        status = "ready"
    return {
        "status": status, "context": context, "encounter": packet["encounter"], "driver": driver,
        "packet_sha256": sha, "source": link, "engine_revision": packet["engine_revision"],
        "cursor": cursor, "participants": participants, "held_ready": held, "banked_dice": banked,
        "decision": boundary, "next_input": constraints,
        "continuation": continuation if status == "ready" else None,
        "paused_state": continuation if boundary else None, "writes": 0,
    }


def prepare_pause(request):
    object_fields(request, {"operation", "context", "encounter", "driver", "engine_revision",
                            "state", "sources", "source"}, {"banked_dice", "pending"})
    context = validate_context(request["context"])
    require(text(request["encounter"]) and isinstance(request["engine_revision"], str)
            and _REVISION.fullmatch(request["engine_revision"]) is not None,
            "exact encounter ID and source engine revision are required")
    sources = request["sources"]
    link = source_reference(sources, request["source"], context, require_context=True)
    require(sources[request["source"]].get("encounter", request["encounter"]) == request["encounter"],
            "capture source belongs to a different encounter")
    state = request["state"]
    if (request["driver"] == "roster" and isinstance(state, dict)
            and set(state) == {"events", "final"}):
        require(isinstance(state["events"], list), "invalid roster run history")
        state = state["final"]
    packet = {
        "schema": PAUSE_FORMAT, "context": context, "encounter": request["encounter"],
        "driver": request["driver"], "engine_revision": request["engine_revision"],
        "state": deepcopy(state), "banked_dice": deepcopy(request.get("banked_dice", [])),
        "pending": deepcopy(request.get("pending")), "capture_source": {**link, "context": context},
    }
    sha = evidence_digest(packet)
    boundary = inspect_pause(packet, context, sources, link, sha)
    return {"status": "prepared", "packet": packet, "packet_sha256": sha,
            "cursor": boundary["cursor"], "prepared_boundary": boundary["status"],
            "requires_saved_source": True, "writes": 0}


def resume_paused_encounter(request: dict) -> dict:
    """Prepare or verify a paused encounter checkpoint, without rolling.

    Operation prepare seals a concrete runner result or roster state. To resume,
    supply the saved packet, keyed sources, saved source key and intended runtime
    revision. The cited saved source carries the readback packet SHA-256.
    """
    try:
        if isinstance(request, dict) and request.get("operation") == "prepare":
            return prepare_pause(request)
        object_fields(request, {"context", "packet", "source", "sources", "runtime_revision"},
                      {"operation"})
        require(request.get("operation", "resume") == "resume", "unsupported pause operation")
        context = validate_context(request["context"])
        sources = request["sources"]
        link = source_reference(sources, request["source"], context, require_context=True)
        checkpoint = sources[request["source"]]
        packet = request["packet"]
        object_fields(packet, {"schema", "context", "encounter", "driver", "engine_revision",
                               "state", "banked_dice", "pending"}, {"capture_source"})
        require(packet["schema"] == PAUSE_FORMAT and validate_context(packet["context"]) == context
                and text(packet["encounter"]), "packet does not identify this encounter checkpoint")
        require(isinstance(packet["engine_revision"], str)
                and _REVISION.fullmatch(packet["engine_revision"]) is not None
                and isinstance(request["runtime_revision"], str)
                and _REVISION.fullmatch(request["runtime_revision"]) is not None,
                "exact saved and runtime engine revisions are required")
        if "capture_source" in packet:
            source_reference({"capture": packet["capture_source"]}, "capture", context,
                             require_context=True)
        sha = evidence_digest(packet)
        expected = checkpoint.get("sha256")
        if not isinstance(expected, str) or _DIGEST.fullmatch(expected) is None:
            return {"status": "unverified", "reason": "saved packet digest unavailable",
                    "packet_sha256": sha, "source": link, "writes": 0}
        if expected != sha or checkpoint.get("encounter") != packet["encounter"]:
            return {"status": "conflict", "reason": "saved packet or encounter identity changed",
                    "packet_sha256": sha, "source": link, "writes": 0}
        if request["runtime_revision"] != packet["engine_revision"]:
            return {"status": "unverified", "reason": "saved engine revision differs from runtime",
                    "engine_revision": packet["engine_revision"], "writes": 0}
        return inspect_pause(packet, context, sources, link, sha)
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_request", "reason": str(exc), "writes": 0}


def unique_operations(items, seen, duplicate_ids):
    require(isinstance(items, list), "operations must be a list")
    for item in items:
        require(isinstance(item, dict) and text(item.get("id")), "operation requires a stable ID")
        key, digest = item["id"], evidence_digest(item)
        if key in seen:
            require(digest == seen[key], "conflicting operation with ID " + key)
            duplicate_ids.add(key)
        else:
            seen[key] = digest
            yield item


def recovery_rule(pool, sources, context):
    rule = pool["recovery"]
    require(isinstance(rule, dict), "invalid recovery rule")
    kind = rule.get("kind")
    if kind == "manual":
        object_fields(rule, {"kind"}, {"source"})
    elif kind == "rest":
        object_fields(rule, {"kind", "duration", "source"})
        require(integer(rule["duration"], 1), "rest threshold must use positive clock ticks")
    elif kind == "passive":
        object_fields(rule, {"kind", "period", "amount", "source"})
        require(integer(rule["period"], 1) and integer(rule["amount"], 1),
                "passive recovery requires positive period and amount")
    else:
        raise ValueError("unknown resource recovery rule")
    binding = source_reference(sources, rule["source"], context) if "source" in rule else None
    return dict(rule, source=binding)


def split_windows(windows, rule, start, end, sources, context, clock):
    intervals = []
    refs = []
    for entry in sorted(windows, key=lambda entry: entry["start"]):
        object_fields(entry, {"id", "pool", "clock", "start", "end", "source"}, {"interruptions"})
        left, right = entry["start"], entry["end"]
        require(entry["clock"] == clock and integer(left) and integer(right)
                and start <= left < right <= end, "recovery interval outside audited clock range")
        if intervals and left < intervals[-1][1]:
            raise ValueError("overlapping recovery windows for one pool")
        cuts = []
        proofs = []
        for cut in entry.get("interruptions", []):
            object_fields(cut, {"at", "source"})
            require(integer(cut["at"]) and left < cut["at"] < right,
                    "interruption outside the recovery window")
            proofs.append(timeline_reference(sources, cut["source"], context))
            cuts.append(cut["at"])
        require(len(cuts) == len(set(cuts)), "duplicate interruption boundary")
        edges = [left, *sorted(cuts), right]
        intervals.extend(zip(edges, edges[1:]))
        refs.append({"id": entry["id"], "source": timeline_reference(
            sources, entry["source"], context), "interruptions": proofs})
    require(not intervals or rule["kind"] != "manual", "manual resource has no automatic recovery")
    return intervals, refs


def automatic_between(intervals, rule, left, right):
    if rule["kind"] == "rest":
        return sum(1 for start, end in intervals
                   if left < start + rule["duration"] <= min(end, right))
    if rule["kind"] == "passive":
        ticks = 0
        for start, end in intervals:
            upper = min(right, end)
            lower = max(left, start)
            if upper > lower:
                ticks += (upper - start) // rule["period"] - (lower - start) // rule["period"]
        return ticks * rule["amount"]
    return 0


def reconcile_pool(opening, events, intervals, rule, start, end):
    """Apply known events in order. Unknown amounts stay unknown until a verified anchor."""
    maximum, current = opening["max"], opening["current"]
    previous = start
    spent = recovered = 0
    ledger = []
    def automatic(left, at):
        nonlocal current, recovered
        amount = automatic_between(intervals, rule, left, at)
        if not amount:
            return
        prior = current
        if rule["kind"] == "rest":
            current = maximum
        elif current is not None and maximum is not None:
            current = min(maximum, current + amount)
        else:
            current = None
        delta = current - prior if current is not None and prior is not None else None
        recovered = recovered + delta if recovered is not None and delta is not None else None
        ledger.append({"kind": rule["kind"], "through": at, "before": prior, "after": current})

    try:
        for when, group in sorted(events.items()):
            # An automatic recovery on the same tick as a manual event could
            # change the result after caps. Keep that collision for adjudication.
            require(not automatic_between(intervals, rule, when - 1, when),
                    "manual event and automatic recovery share an unsettled tick")
            automatic(previous, when)
            previous = when
            require(len({event["order"] for event in group}) == len(group),
                    "same-tick manual events require distinct order")
            for event in sorted(group, key=lambda item: item["order"]):
                prior = current
                kind, amount = event["kind"], event["amount"]
                if kind == "balance":
                    require(maximum is None or amount <= maximum, "recorded balance exceeds maximum")
                    current = amount
                elif kind == "spend":
                    require(current is None or amount <= current, "recorded expenditure exceeds balance")
                    current = current - amount if current is not None else None
                    spent += amount
                elif current is not None and maximum is not None:
                    current = min(maximum, current + amount)
                    recovered = recovered + current - prior if recovered is not None else None
                else:
                    current = recovered = None
                ledger.append({**event, "before": prior, "after": current})
        automatic(previous, end)
    except ValueError as exc:
        return None, None, None, ledger, str(exc)
    return current, spent, recovered, ledger, None


def audit_resource_recovery(request: dict) -> dict:
    """Reconcile exact balances, played operations and sourced eligible recovery spans.

    The coverage receipt declares the interval complete. Windows are contiguous
    eligible time in one named clock. A sourced interruption resets the partial
    period within its window. Replaying an identical operation ID adds no debit.
    """
    try:
        object_fields(request, {"context", "actor", "clock", "start", "at", "pools",
                                "sources", "events", "windows"}, {"coverage"})
        context = validate_context(request["context"])
        sources, actor, clock = request["sources"], request["actor"], request["clock"]
        start, end = request["start"], request["at"]
        require(text(actor) and text(clock) and integer(start) and integer(end, start),
                "actor and ordered ticks on one named clock are required")
        openings, rules = {}, {}
        pools = request["pools"]
        require(isinstance(pools, dict) and pools and all(text(name) for name in pools),
                "named resource pools are required")
        for name, opening in pools.items():
            object_fields(opening, {"max", "current", "source", "recovery"}, {"cadence"})
            maximum, current = opening["max"], opening["current"]
            require((maximum is None or integer(maximum)) and (current is None or integer(current))
                    and (current is None or maximum is None or current <= maximum),
                    "invalid opening balance or maximum for " + name)
            require(opening.get("cadence") not in ENCOUNTER_CADENCES,
                    "turn, round and encounter cadence belongs to the active encounter")
            openings[name] = {"max": maximum, "current": current, "source": timeline_reference(
                sources, opening["source"], context)}
            rules[name] = recovery_rule(opening, sources, context)
        coverage = request.get("coverage")
        if coverage is not None:
            object_fields(coverage, {"clock", "start", "through", "source"})
            require(coverage["clock"] == clock and type(coverage["start"]) is int
                    and type(coverage["through"]) is int
                    and coverage["start"] == start and coverage["through"] == end,
                    "coverage must bind the exact audit interval")
            coverage = {**coverage, "source": source_reference(
                sources, coverage["source"], context, require_context=True)}
        seen, duplicates = {}, set()
        events, windows = defaultdict(lambda: defaultdict(list)), defaultdict(list)
        for event in unique_operations(request["events"], seen, duplicates):
            object_fields(event, {"id", "pool", "at", "kind", "amount", "source", "clock"}, {"order"})
            when, pool = event["at"], event["pool"]
            require(event["clock"] == clock and integer(when, start + 1) and when <= end
                    and pool in pools and event["kind"] in ("spend", "recover", "balance")
                    and integer(event["amount"], 0 if event["kind"] == "balance" else 1)
                    and integer(event.get("order", 0)), "invalid resource operation")
            events[pool][when].append({**event, "order": event.get("order", 0),
                "source": timeline_reference(sources, event["source"], context)})
        for entry in unique_operations(request["windows"], seen, duplicates):
            require(entry.get("pool") in pools and integer(entry.get("start")),
                    "invalid recovery window")
            windows[entry["pool"]].append(entry)
        results = {}
        for pool, opening in openings.items():
            rule = rules[pool]
            intervals, window_refs = split_windows(
                windows[pool], rule, start, end, sources, context, clock)
            if coverage is None and end != start:
                current = spent = recovered = None
                ledger = []
                reason = "no source establishes complete operation coverage"
            else:
                current, spent, recovered, ledger, reason = reconcile_pool(
                    opening, events[pool], intervals, rule, start, end)
            results[pool] = {"opening": opening, "balance": current, "spent": spent,
                             "recovered": recovered, "basis": rule, "ledger": ledger,
                             "windows": window_refs, "unknown_reason": (
                                 reason or ("balance remains unknown" if current is None else None))}
        return {"status": ("verified" if all(p["balance"] is not None for p in results.values())
                           else "partial"),
                "context": context, "actor": actor, "clock": clock, "through": end,
                "coverage": coverage, "pools": results, "duplicate_ids": sorted(duplicates), "writes": 0}
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_request", "reason": str(exc), "writes": 0}
