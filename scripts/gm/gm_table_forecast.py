"""Read-only forecasts for sourced clocks, project dependencies, and world moves."""

from collections import defaultdict, deque
from fractions import Fraction

from .gm_table_evidence import (
    evidence_digest, integer, object_fields, require, source_reference, text, unique_text_list, validate_context,
)


def _scope(sources, key, context, *, same_checkpoint=True):
    reference = sources.get(key) if isinstance(sources, dict) and text(key) else None
    require(isinstance(reference, dict), "a cited source is missing")
    recorded = validate_context(reference.get("context"))
    require(recorded["universe"] == context["universe"], "source belongs to a different universe")
    if same_checkpoint:
        require(recorded == context, "source does not support this checkpoint")
    return source_reference(sources, key, recorded, require_context=True) | {"context": recorded}


def _rows(items, label):
    require(isinstance(items, list), label + " must be a list")
    seen = set()
    for item in items:
        require(isinstance(item, dict) and text(item.get("id")) and item["id"] not in seen,
                label + " requires distinct stable IDs")
        seen.add(item["id"])
        yield item


def _clock_time(value):
    if value is None or value.denominator == 1:
        return None if value is None else int(value)
    return {"numerator": value.numerator, "denominator": value.denominator}


def _receipt(request, context, report):
    result = {"context": context, "scope": "preview", "writes": 0,
              "input_sha256": evidence_digest(request)} | report
    return result | {"receipt_sha256": evidence_digest(result)}


def _failure(error):
    return {"status": "invalid_request", "scope": "preview", "writes": 0, "reason": str(error)}


def _project_clocks(request, context):
    sources = request["sources"]
    advance = request["advance"]
    object_fields(advance, {"clock", "kind", "ticks", "source"}, {"destination_clock"})
    require(advance["kind"] in ("wait", "rest", "crossing") and integer(advance["ticks"]),
            "advance requires a wait, rest, or crossing and nonnegative whole local ticks")
    advance_source = _scope(sources, advance["source"], context)
    clocks = request["clocks"]
    origin = advance["clock"]
    require(isinstance(clocks, dict) and text(origin) and origin in clocks,
            "the advance clock must have an attested opening")
    if "destination_clock" in advance:
        require(advance["kind"] == "crossing" and advance["destination_clock"] in clocks
                and advance["destination_clock"] != origin,
                "a crossing destination must name a distinct supplied clock")
    openings = {}
    for name, record in clocks.items():
        object_fields(record, {"now", "source"})
        require(text(name) and integer(record["now"]), "clock opening requires a named nonnegative tick")
        opening = _scope(sources, record["source"], context, same_checkpoint=name == origin)
        openings[name] = {"from": record["now"], "source": opening}

    routes, invalid = defaultdict(list), defaultdict(list)
    for conversion in _rows(request.get("conversions", []), "conversions"):
        object_fields(conversion, {"id", "from", "to", "from_at", "to_at", "ratio", "source"}, {"kinds"})
        left, right, ratio = conversion["from"], conversion["to"], conversion["ratio"]
        require(left in openings and right in openings and left != right,
                "a conversion must bind two distinct supplied clocks")
        require(isinstance(ratio, list) and len(ratio) == 2 and integer(ratio[0]) and integer(ratio[1], 1)
                and integer(conversion["from_at"]) and integer(conversion["to_at"]),
                "clock conversion requires opening anchors and an exact nonnegative ratio")
        kinds = conversion.get("kinds", ["wait", "rest", "crossing"])
        require(unique_text_list(kinds) and bool(kinds) and set(kinds) <= {"wait", "rest", "crossing"},
                "conversion kinds must be wait, rest or crossing")
        receipt = _scope(sources, conversion["source"], context)
        if advance["kind"] not in kinds:
            continue
        identifier = conversion["id"]
        edge = (identifier, right, Fraction(*ratio), receipt)
        if conversion["from_at"] == openings[left]["from"] and conversion["to_at"] == openings[right]["from"]:
            routes[left].append(edge)
        else:
            invalid[left].append(edge)

    rates, paths = {origin: Fraction(1)}, {origin: []}
    conflicts = defaultdict(list)
    queue = deque([origin])
    while queue:
        left = queue.popleft()
        for identifier, right, _, receipt in invalid[left]:
            conflicts[right if right != origin else left].append({
                "conversion": identifier, "source": receipt, "reason": "opening anchors do not match"})
        for identifier, right, rate, receipt in routes[left]:
            candidate = rates[left] * rate
            if right not in rates:
                rates[right] = candidate
                paths[right] = paths[left] + [{"id": identifier, "source": receipt}]
                queue.append(right)
            elif candidate != rates[right]:
                conflicts[right if right != origin else left].append({
                    "conversion": identifier, "source": receipt, "reason": "incompatible attested rates"})

    # Any dependent projection could inherit a disputed conversion, even if a second path exists.
    unsettled = set(conflicts)
    queue = deque(conflicts)
    while queue:
        left = queue.popleft()
        for _, right, _, _ in routes[left]:
            if right != origin and right not in unsettled:
                conflicts[right] = [{"reason": "upstream clock conversion is disputed", "clock": left}]
                unsettled.add(right)
                queue.append(right)

    windows = {}
    for name, opening in openings.items():
        rate = rates.get(name) if name not in unsettled else None
        windows[name] = opening | {
            "to": None if rate is None else opening["from"] + rate * advance["ticks"],
            "rate": rate,
            "status": "conflict" if name in unsettled else "forecast" if rate is not None else "unknown",
            "path": paths.get(name, []), "conflicts": conflicts.get(name, []),
        }
    return advance | {"source": advance_source}, windows


def _event_status(at, window, state):
    if state != "pending":
        return state
    if at < window["from"]:
        return "overdue"
    if at == window["from"]:
        return "due_now"
    if window["to"] is None:
        return "unknown"
    return "crossed" if at <= window["to"] else "future"


def _public_clocks(windows):
    return {name: item | {"to": _clock_time(item["to"]), "rate": _clock_time(item["rate"])}
            for name, item in windows.items()}


def forecast_cross_lane_clocks(request: dict) -> dict:
    """Preview a wait, rest, or crossing against separately sourced lane clocks and due events.

    Provide context, sources, advance, clocks, and optional conversions and events.
    Conversions are directional fixed ratios with two matching opening anchors.
    """
    try:
        object_fields(request, {"context", "sources", "advance", "clocks"}, {"conversions", "events"})
        context = validate_context(request["context"])
        advance, windows = _project_clocks(request, context)
        events = []
        for event in _rows(request.get("events", []), "clock events"):
            object_fields(event, {"id", "clock", "at", "source"}, {"state"})
            require(event["clock"] in windows and integer(event["at"]), "event needs its own named clock and tick")
            window = windows[event["clock"]]
            receipt = _scope(request["sources"], event["source"], window["source"]["context"])
            state = event.get("state", "pending")
            require(state in ("pending", "resolved", "cancelled"), "invalid event state")
            events.append(event | {"source": receipt, "status": _event_status(event["at"], window, state)})
        return _receipt(request, context, {
            "status": "partial" if any(item["status"] != "forecast" for item in windows.values()) else "forecast",
            "advance": advance, "clocks": _public_clocks(windows), "events": events,
        })
    except (KeyError, TypeError, ValueError) as error:
        return _failure(error)


def _task_data(request, context):
    sources = request["sources"]
    now = request["now"]
    tasks = {}
    for task in _rows(request["tasks"], "project tasks"):
        object_fields(task, {"id", "state", "depends_on", "source"},
                      {"completed_at", "remaining", "not_before", "gates", "duration_source"})
        state = task["state"]
        require(state in ("pending", "in_progress", "complete") and unique_text_list(task["depends_on"]),
                "task state and distinct prerequisite IDs are required")
        receipt = _scope(sources, task["source"], context)
        duration = task.get("remaining")
        require(duration is None or integer(duration), "remaining duration must be a nonnegative whole tick")
        if state == "complete":
            require(integer(task.get("completed_at")) and task["completed_at"] <= now and duration in (None, 0),
                    "completed task needs a recorded completion at or before the checkpoint")
        else:
            require("completed_at" not in task, "unfinished task cannot report a completed tick")
        require("not_before" not in task or integer(task["not_before"]), "invalid not-before boundary")
        duration_source = (_scope(sources, task["duration_source"], context) if "duration_source" in task
                           else receipt if duration is not None else None)
        gates = []
        for gate in _rows(task.get("gates", []), "task gates"):
            object_fields(gate, {"id", "state", "source"}, {"opens_at"})
            require(gate["state"] in ("open", "closed", "unknown"), "invalid gate state")
            require("opens_at" not in gate or (gate["state"] == "closed"
                    and integer(gate["opens_at"], now + 1)), "a closed gate needs a future recorded opening")
            gates.append(gate | {"source": _scope(sources, gate["source"], context)})
        tasks[task["id"]] = task | {"source": receipt, "duration_source": duration_source,
                                   "gates": gates, "remaining": duration}
    require(bool(tasks), "project needs at least one task")
    return tasks


def _schedule_task(task, schedule, tasks, now):
    dependencies = task["depends_on"]
    known = [schedule[name] for name in dependencies if name in tasks]
    immediate = [{"id": name, "reason": "prerequisite record missing"} for name in dependencies if name not in tasks]
    blocking = [record for record in known if record["finish"] is None]
    roots = [blocker for record in blocking for blocker in record["root_blockers"]]
    if task["state"] == "complete":
        contradictions = [record["id"] for record in known if record["status"] != "complete"
                          or record["finish"] > task["completed_at"]]
        immediate += [{"id": name, "reason": "does not precede the recorded completion"} for name in contradictions]
        if task.get("not_before", 0) > task["completed_at"]:
            immediate.append({"id": task["id"], "reason": "recorded completion precedes the not-before boundary"})
        finish = task["completed_at"] if not immediate else None
        return task | {"status": "complete" if finish is not None else "conflict", "start": None,
                       "finish": finish, "blockers": immediate, "root_blockers": immediate,
                       "critical_dependencies": [], "binding_constraints": []}
    roots += immediate
    immediate += [{"id": record["id"], "reason": "prerequisite finish unresolved"} for record in blocking]
    for gate in task["gates"]:
        if gate["state"] != "open" and "opens_at" not in gate:
            blocker = {"id": gate["id"], "reason": "gate " + gate["state"], "source": gate["source"]}
            immediate.append(blocker)
            roots.append(blocker)
    if task["remaining"] is None:
        blocker = {"id": task["id"], "reason": "remaining duration missing", "source": task["source"]}
        immediate.append(blocker)
        roots.append(blocker)
    if immediate:
        return task | {"status": "blocked", "start": None, "finish": None, "blockers": immediate,
                       "root_blockers": roots, "critical_dependencies": [], "binding_constraints": []}
    candidates = [(now, "checkpoint", None)]
    candidates += [(record["finish"], "prerequisite", record["id"]) for record in known]
    if "not_before" in task:
        candidates.append((task["not_before"], "not_before", task["id"]))
    candidates += [(gate["opens_at"], "gate", gate["id"]) for gate in task["gates"] if "opens_at" in gate]
    start = max(at for at, _, _ in candidates)
    critical = [name for at, kind, name in candidates if at == start and kind == "prerequisite"]
    constraints = [{"kind": kind, "id": name, "at": at} for at, kind, name in candidates if at == start]
    return task | {"status": "forecast", "start": start, "finish": start + task["remaining"],
                   "blockers": [], "root_blockers": [], "critical_dependencies": critical,
                   "binding_constraints": constraints}


def _project_schedule(tasks, now):
    successors, pending = defaultdict(list), {}
    for name, task in tasks.items():
        known = [dependency for dependency in task["depends_on"] if dependency in tasks]
        for dependency in known:
            successors[dependency].append(name)
        pending[name] = len(known)
    queue = deque(name for name, count in pending.items() if not count)
    schedule = {}
    while queue:
        name = queue.popleft()
        schedule[name] = _schedule_task(tasks[name], schedule, tasks, now)
        for successor in successors[name]:
            pending[successor] -= 1
            if pending[successor] == 0:
                queue.append(successor)
    # Every unscheduled task in a finite graph depends on a cycle. Name the cycle's entry, not a zero duration.
    for name, task in tasks.items():
        if name in schedule:
            continue
        roots = [{"id": dependency, "reason": "circular dependency or depends on a cycle"}
                 for dependency in task["depends_on"] if pending.get(dependency, 0) > 0]
        roots += [{"id": dependency, "reason": "prerequisite record missing"}
                  for dependency in task["depends_on"] if dependency not in tasks]
        schedule[name] = task | {"status": "blocked", "start": None, "finish": None, "blockers": roots,
                                 "root_blockers": roots, "critical_dependencies": [], "binding_constraints": []}
    return schedule, [name for name in tasks if not successors[name]]


def forecast_project_critical_path(request: dict) -> dict:
    """Find the earliest supported finish on one project clock, with binding and missing prerequisites.

    Provide context, sources, project, clock, now, source and tasks; optionally select targets.
    Each task carries a state, source, dependencies, and any attested duration or gate.
    """
    try:
        object_fields(request, {"context", "sources", "project", "clock", "now", "source", "tasks"}, {"targets"})
        context = validate_context(request["context"])
        require(text(request["project"]) and text(request["clock"]) and integer(request["now"]),
                "project, project clock and recorded opening tick are required")
        source = _scope(request["sources"], request["source"], context)
        tasks = _task_data(request, context)
        schedule, leaves = _project_schedule(tasks, request["now"])
        # Without explicit outputs, every supplied task contributes, including disconnected cycles.
        targets = request.get("targets", list(tasks))
        require(unique_text_list(targets) and bool(targets) and set(targets) <= tasks.keys(),
                "project targets must be distinct supplied tasks")
        complete_forecast = all(schedule[name]["finish"] is not None for name in targets)
        finish = max(schedule[name]["finish"] for name in targets) if complete_forecast else None
        critical = [name for name in targets if finish is not None and schedule[name]["finish"] == finish]
        roots = {}
        for name in targets:
            for item in schedule[name]["root_blockers"]:
                roots.setdefault((item["id"], item["reason"]), item)
        critical_tasks = set()
        walk = critical[:]
        while walk:
            name = walk.pop()
            if name not in critical_tasks:
                critical_tasks.add(name)
                walk.extend(schedule[name]["critical_dependencies"])
        return _receipt(request, context, {
            "status": "forecast" if complete_forecast else "partial", "project": request["project"],
            "clock": request["clock"], "now": request["now"], "source": source, "targets": targets,
            "terminal_tasks": leaves, "earliest_finish": finish, "critical_targets": critical,
            "critical_tasks": [name for name in schedule if name in critical_tasks],
            "blockers": list(roots.values()), "tasks": schedule,
            "basis": "Earliest finish under supplied durations and constraints; include shared staff, facilities, and funding as gates or dependencies.",
        })
    except (KeyError, TypeError, ValueError) as error:
        return _failure(error)


def _world_requirements(move, source, sources, window):
    requirements = []
    for item in _rows(move["prerequisites"], "move prerequisites"):
        object_fields(item, {"id", "state", "at", "source"}, {"valid_through"})
        require(item["state"] in ("met", "blocked", "unknown") and integer(item["at"]),
                "move prerequisite requires a state and a local tick")
        require("valid_through" not in item or integer(item["valid_through"], item["at"]),
                "prerequisite validity cannot end before its recorded tick")
        receipt = _scope(sources, item["source"], source["context"])
        earliest_action = max(window["from"], move["at"])
        current = item["at"] <= window["from"] and item.get("valid_through", earliest_action) >= earliest_action
        status = item["state"] if current else "unknown"
        requirements.append(item | {"status": status, "source": receipt})
    return requirements


def _relative_tick(window, tick):
    if tick == window["from"]:
        return Fraction(0)
    rate = window["rate"]
    return (tick - window["from"]) / rate if rate else None


def _ordered_arrival(move, move_window, arrival, view_window):
    if move["state"] == "resolved":
        action_at = move.get("resolved_at")
        if action_at is None:
            return None
    else:
        action_at = max(move["at"], move_window["from"])
    if move["clock"] == arrival["clock"]:
        return arrival["at"] >= action_at
    if action_at < move_window["from"] or arrival["at"] < view_window["from"]:
        # The proposed conversion describes the preview interval, not prior rates.
        if move_window["rate"] is None or view_window["rate"] is None:
            return None
        if action_at <= move_window["from"] and arrival["at"] >= view_window["from"]:
            return True
        if action_at >= move_window["from"] and arrival["at"] < view_window["from"]:
            return False
        return None
    departure, received = _relative_tick(move_window, action_at), _relative_tick(view_window, arrival["at"])
    return None if departure is None or received is None else received >= departure


def _world_delivery(move, delivery, outcome, viewpoint, windows, sources):
    object_fields(delivery, {"id", "recipient", "clock", "channel", "state", "source"}, {"at", "wording"})
    require(text(delivery["recipient"]) and delivery["clock"] in windows and text(delivery["channel"])
            and delivery["state"] in ("scheduled", "confirmed", "blocked")
            and ("at" not in delivery or integer(delivery["at"]))
            and ("wording" not in delivery or text(delivery["wording"])),
            "invalid scoped delivery route")
    view_window = windows[delivery["clock"]]
    receipt = _scope(sources, delivery["source"], view_window["source"]["context"])
    if delivery["recipient"] != viewpoint["id"]:
        return None
    detail = {key: delivery[key] for key in ("id", "clock", "channel")}
    detail = detail | {"at": delivery.get("at"), "source": receipt}
    if delivery["state"] == "blocked":
        return detail | {"status": "blocked"}
    if delivery["clock"] != viewpoint["clock"] or "at" not in delivery:
        return detail | {"status": "unknown", "reason": "arrival is not dated on the viewpoint clock"}
    order = _ordered_arrival(move, windows[move["clock"]], delivery, view_window)
    if order is not True:
        return detail | {"status": "conflict" if order is False else "unknown",
                         "reason": "arrival cannot be placed at or after the move"}
    if delivery["state"] == "confirmed":
        if outcome != "resolved" or delivery["at"] > view_window["from"]:
            return detail | {"status": "conflict", "reason": "confirmed knowledge requires a played move and actual arrival"}
        return detail | {"status": "known"} | ({"wording": delivery["wording"]} if "wording" in delivery else {})
    if outcome not in ("eligible", "resolved"):
        return detail | {"status": "conditional", "reason": "the original move has no eligible occurrence"}
    if delivery["at"] <= view_window["from"] and outcome == "resolved":
        return detail | {"status": "unconfirmed", "reason": "scheduled delivery has no witnessed readback"}
    if view_window["to"] is None:
        return detail | {"status": "unknown", "reason": "viewpoint horizon is unavailable"}
    return detail | {"status": "could_learn" if delivery["at"] <= view_window["to"] else "after_wait"}


def preview_world_moves_while_waiting(request: dict) -> dict:
    """Preview sourced world moves and separately check who could learn them during a proposed wait.

    Use the forecast fields advance, clocks and conversions, then supply viewpoint,
    moves, and each move's current prerequisites plus any sourced delivery routes.
    """
    try:
        object_fields(request, {"context", "sources", "advance", "clocks", "viewpoint", "moves"}, {"conversions"})
        context = validate_context(request["context"])
        sources = request["sources"]
        advance, windows = _project_clocks(request, context)
        viewpoint = request["viewpoint"]
        object_fields(viewpoint, {"id", "clock", "source"})
        require(text(viewpoint["id"]) and viewpoint["clock"] in windows, "viewpoint needs its identity and clock")
        viewer_source = _scope(sources, viewpoint["source"], windows[viewpoint["clock"]]["source"]["context"])
        moves = []
        for move in _rows(request["moves"], "world moves"):
            object_fields(move, {"id", "actor", "kind", "clock", "at", "source", "prerequisites"},
                          {"state", "resolved_at", "deliveries", "description"})
            state = move.get("state", "pending")
            require(text(move["actor"]) and move["kind"] in ("npc", "faction") and move["clock"] in windows
                    and integer(move["at"]) and state in ("pending", "resolved", "cancelled")
                    and ("description" not in move or text(move["description"])),
                    "world move needs an actor, local due tick, kind and valid state")
            window = windows[move["clock"]]
            source = _scope(sources, move["source"], window["source"]["context"])
            require("resolved_at" not in move or (state == "resolved" and integer(move["resolved_at"])
                    and move["resolved_at"] <= window["from"]), "resolved move requires an actual local tick")
            requirements = _world_requirements(move, source, sources, window)
            timing = _event_status(move["at"], window, state)
            outcome = timing
            if timing in ("overdue", "due_now", "crossed"):
                states = {record["status"] for record in requirements}
                outcome = "blocked" if "blocked" in states else "unknown" if "unknown" in states else "eligible"
            deliveries = []
            for route in _rows(move.get("deliveries", []), "move deliveries"):
                result = _world_delivery(move | {"state": state}, route, outcome, viewpoint, windows, sources)
                if result is not None:
                    deliveries.append(result)
            moves.append({key: move[key] for key in ("id", "actor", "kind", "clock", "at", "description")
                          if key in move} | {
                "source": source, "timing": timing, "status": outcome, "prerequisites": requirements,
                "deliveries": deliveries, "fired_by_preview": False,
            })
        partial = any(row["status"] != "forecast" for row in windows.values()) or any(
            move["status"] == "unknown" or any(route["status"] in ("unknown", "conflict")
                                               for route in move["deliveries"]) for move in moves)
        return _receipt(request, context, {
            "status": "partial" if partial else "forecast", "advance": advance,
            "clocks": _public_clocks(windows), "viewpoint": viewpoint | {"source": viewer_source},
            "moves": moves,
            "known": [route | {"move": move["id"]} for move in moves for route in move["deliveries"]
                      if route["status"] == "known"],
            "opportunities": [route | {"move": move["id"]} for move in moves for route in move["deliveries"]
                              if route["status"] == "could_learn"],
        })
    except (KeyError, TypeError, ValueError) as error:
        return _failure(error)
