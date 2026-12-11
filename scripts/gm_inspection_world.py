"""Read-only views of campaign effects, keyed expeditions, and access."""

from collections import defaultdict
from fractions import Fraction

from .gm_table_dispatch import SCOPE_FIELDS, check_office_mandate, cited, scope, timeline
from .gm_table_evidence import (
    evidence_digest, integer, object_fields, require, source_reference, text, unique_text_list, validate_context,
)
from .gm_table_forecast import forecast_cross_lane_clocks


NO_EFFECTS = {"writes": 0, "rolls": 0, "time_advanced": False, "scope": "preview"}


def _report(**result):
    body = result | NO_EFFECTS
    return body | {"receipt_sha256": evidence_digest(body)}


def _invalid(error):
    return _report(status="invalid_request", reason=str(error))


def _keyed(rows, label):
    require(isinstance(rows, list), f"{label} needs a list")
    result = {}
    for row in rows:
        require(isinstance(row, dict) and text(row.get("id")) and row["id"] not in result,
                f"{label} needs distinct stable IDs")
        result[row["id"]] = row
    return result


def _exact(value):
    q = Fraction(value)
    return int(q) if q.denominator == 1 else {"numerator": q.numerator, "denominator": q.denominator}


def _expiry(duration, start, end, elapsed, paused, ended):
    if end < start:
        return {"status": "not_started", "expires_at": None, "remaining": None}
    if ended is not None:
        return {"status": "ended", "expires_at": ended, "remaining": None}
    status = "suspended" if paused else "active"
    if duration is None:
        return {"status": status, "expires_at": None, "remaining": None}
    remaining = max(Fraction(0), duration - elapsed)
    expires = None if paused else _exact(end + duration - elapsed)
    return {"status": "expired" if remaining == 0 else status,
            "expires_at": expires, "remaining": _exact(remaining)}


def _effect_at(record, observations, cutoff):
    duration = record["duration"].get("ticks")
    start = last = record["starts_at"]
    elapsed, paused, suppressed, ended = 0, False, False, None
    for entry, _ in observations:
        at, kind = entry["at"], entry["kind"]
        require(start <= at <= cutoff and ended is None, "effect transition is outside its applied lifetime")
        if not paused:
            elapsed += at - last
        require(duration is None or elapsed < duration, "effect transition follows its fixed expiry")
        if kind in {"suspend", "resume"}:
            require(record["duration"].get("allows_suspension") is True and paused == (kind == "resume"),
                    "the duration rule and exact preceding state must permit suspension or resumption")
            paused = kind == "suspend"
        elif kind in {"suppress", "restore"}:
            require(suppressed == (kind == "restore"), "suppression transition contradicts previous state")
            suppressed = kind == "suppress"
        else:
            require(kind == "remove" or (kind == "concentration_lost"
                    and record["duration"]["kind"] == "concentration"), "unsupported effect transition")
            ended = at
        last = at
    result = _expiry(duration, start, cutoff, elapsed + (0 if paused else cutoff - last), paused, ended)
    if result["status"] == "active" and suppressed:
        result["status"] = "suppressed"
    return result


def _effect_projection(record, observations, until):
    if until is None:
        return {"status": "unverified_clock"}
    result = _effect_at(record, observations, until)
    return result | {"condition": "No further effect transitions occur during this hypothetical interval."}


def _stack_effects(effects, view):
    groups = defaultdict(list)
    for effect in effects:
        if effect["stack"] is not None:
            groups[effect["stack"]["group"]].append(effect)
    for group in groups.values():
        policies = {effect["stack"]["policy"] for effect in group}
        require(len(policies) == 1, "stack group lacks one controlling policy")
        policy = next(iter(policies))
        active = [effect for effect in group if effect[view]["status"] == "active"]
        unknown = any(effect[view]["status"] in {"unverified", "unverified_clock"} for effect in group)
        if not active or policy == "cumulative":
            continue
        if policy == "exclusive":
            ranked = active
        else:
            maximum = max(effect["stack"]["rank"] for effect in active)
            ranked = [effect for effect in active if effect["stack"]["rank"] == maximum]
        if len(ranked) > 1 or unknown:
            for effect in active:
                effect[view]["status"] = "unverified_stacking"
        else:
            for effect in active:
                if effect is not ranked[0]:
                    effect[view]["status"] = "suppressed_by_stack"
                    effect[view]["stack_winner"] = ranked[0]["id"]


def _effect_record(effect, actor, context, sources, clocks, projection):
    object_fields(effect, {"id", "actor", "clock", "starts_at", "duration", "coverage", "source", "events"}, {"stack"})
    clock = effect["clock"]
    require(effect["actor"] == actor and clock in clocks and integer(effect["starts_at"]),
            "effect must bind the requested actor, start tick, and clock")
    origin = cited(sources, effect["source"], context)
    now = clocks[clock]["now"]
    duration, coverage = effect["duration"], effect["coverage"]
    object_fields(duration, {"kind", "source"}, {"ticks", "allows_suspension"})
    require(duration["kind"] in {"fixed", "concentration", "indefinite"}
            and (integer(duration.get("ticks"), 1) if duration["kind"] == "fixed" else "ticks" not in duration)
            and type(duration.get("allows_suspension", False)) is bool, "unsupported duration rule")
    object_fields(coverage, {"through", "source"})
    require(integer(coverage["through"]) and coverage["through"] <= now,
            "effect coverage must report an observed cutoff at or before the requested tick")
    duration_source, coverage_source = [cited(sources, row["source"], context) for row in (duration, coverage)]
    stack = effect.get("stack")
    if stack is not None:
        object_fields(stack, {"group", "policy", "source"}, {"rank"})
        require(text(stack["group"]) and stack["policy"] in {"cumulative", "highest", "exclusive"}
                and ((stack["policy"] == "highest" and type(stack.get("rank")) is int)
                     or (stack["policy"] != "highest" and "rank" not in stack)), "invalid stack rule")
        stack = stack | {"source": cited(sources, stack["source"], context)}
    observations = timeline(effect["events"], context, clock, coverage["through"], sources)
    for event, _ in observations:
        object_fields(event, {"id", "effect", "kind", "at", "source"}, {"clock", "order"})
        require(event["effect"] == effect["id"], "transition cites a different effect")
    observed = _effect_at(effect, observations, coverage["through"])
    current = observed if now == coverage["through"] else {
        "status": "unverified", "covered_through": coverage["through"], "last_observed": observed}
    item = {"id": effect["id"], "clock": clock, "source": origin,
            "duration": duration | {"source": duration_source}, "coverage": coverage | {"source": coverage_source},
            "events": [row | {"source": link} for row, link in observations], "stack": stack, "current": current}
    if projection is not None:
        until = projection["clocks"][clock]["to"]
        if isinstance(until, dict):
            until = Fraction(until["numerator"], until["denominator"])
        item["projection"] = (_effect_projection(effect, observations, until) if current["status"] != "unverified"
                              else {"status": "unverified"})
    return item


def inspect_persistent_effects(request: dict) -> dict:
    """Inspect confirmed effects and optionally preview a separately sourced clock conversion."""
    try:
        object_fields(request, {"context", "sources", "actor", "clocks", "effects"}, {"advance", "conversions"})
        context, sources, actor = validate_context(request["context"]), request["sources"], request["actor"]
        clocks = request["clocks"]
        require(text(actor) and isinstance(clocks, dict) and clocks and isinstance(sources, dict),
                "a named actor and sourced clocks are required")
        clock_sources = {}
        for clock, opening in clocks.items():
            object_fields(opening, {"now", "source"})
            require(text(clock) and integer(opening["now"]), "each clock needs an exact opening tick")
            source_id = opening["source"]
            require(text(source_id) and isinstance(sources.get(source_id), dict), "clock opening needs a cited source")
            recorded = validate_context(sources[source_id].get("context"))
            require(recorded["universe"] == context["universe"], "opening clock belongs to a different universe")
            clock_sources[clock] = opening | {"source": source_reference(sources, source_id, recorded, require_context=True)}
        projection = None
        if "advance" in request:
            projection = forecast_cross_lane_clocks({key: request[key] for key in
                ("context", "sources", "advance", "clocks", "conversions") if key in request})
            require(projection["status"] in {"forecast", "partial"}, projection.get("reason", "clock forecast unavailable"))
        else:
            require("conversions" not in request, "clock conversions require a concrete hypothetical interval")
        effects = [_effect_record(effect, actor, context, sources, clocks, projection)
                   for effect in _keyed(request["effects"], "effects").values()]
        _stack_effects(effects, "current")
        if projection is not None:
            _stack_effects(effects, "projection")
        unresolved = any(effect[view]["status"].startswith("unverified") for effect in effects
                         for view in ("current", "projection") if view in effect)
        return _report(status="partial" if unresolved else "inspected", context=context, actor=actor,
                       clocks=clock_sources, effects=effects, clock_projection=projection)
    except (KeyError, TypeError, ValueError) as error:
        return _invalid(error)


def _supplies(rows):
    for row in _keyed(rows, "supplies").values():
        object_fields(row, {"id", "quantity", "unit"})
        require(integer(row["quantity"]) and text(row["unit"]), "supply quantity needs a nonnegative count and unit")
    return rows


def _layout(key):
    rooms = _keyed(key["rooms"], "keyed rooms")
    passages = _keyed(key["passages"], "keyed passages")
    require(bool(rooms), "a keyed layout must establish at least one room")
    for room in rooms.values():
        object_fields(room, {"id", "label"})
        require(text(room["label"]), "a keyed room needs a label")
    for passage in passages.values():
        object_fields(passage, {"id", "from", "to"})
        require(passage["from"] in rooms and passage["to"] in rooms and passage["from"] != passage["to"],
                "a keyed passage must connect distinct keyed rooms")
    return rooms, passages


def _site_snapshot(state, rooms, passages):
    room_states, passage_states = state["rooms"], state["passages"]
    require(isinstance(room_states, dict) and room_states.keys() <= rooms.keys()
            and set(room_states.values()) <= {"cleared", "occupied", "unentered", "unknown"}
            and isinstance(passage_states, dict) and passage_states.keys() <= passages.keys()
            and set(passage_states.values()) <= {"open", "blocked", "closed", "locked", "unknown"},
            "site status conflicts with its key")
    for alarm in _keyed(state["alarms"], "site alarms").values():
        object_fields(alarm, {"id", "state"}, {"room"})
        require(alarm["state"] in {"quiet", "raised", "cleared", "unknown"}
                and alarm.get("room") in {None, *rooms}, "an alarm needs a recorded state and keyed location")
    for occupant in _keyed(state["occupants"], "site occupants").values():
        object_fields(occupant, {"id", "room", "status"})
        require(occupant["room"] in {None, *rooms} and text(occupant["status"]),
                "an occupant needs observed status and a keyed location when known")
    _supplies(state["supplies"])


def _expedition_view(expedition, rooms, passages, sources, context, at, view):
    require(expedition["room"] is None or expedition["room"] in rooms, "party location is outside the key")
    for name, eligible in (("known_rooms", rooms), ("known_passages", passages)):
        require(unique_text_list(expedition[name]) and set(expedition[name]) <= eligible.keys(),
                "revealed layout contains an unkeyed or repeated identity")
    known = set(expedition["known_rooms"])
    require(all({passages[edge]["from"], passages[edge]["to"]} <= known for edge in expedition["known_passages"])
            and (expedition["room"] is None or expedition["room"] in known), "revealed layout is inconsistent")
    require(unique_text_list(expedition["members"]) and bool(expedition["members"]), "expedition needs a sourced roster")
    revealed_labels = expedition.get("revealed_room_labels", {})
    require(isinstance(revealed_labels, dict) and revealed_labels.keys() <= known
            and all(text(label) for label in revealed_labels.values()), "room labels must come from the revealed layout")
    observations = []
    for observation in _keyed(expedition.get("observations", []), "party observations").values():
        object_fields(observation, {"id", "at", "description", "source"})
        require(integer(observation["at"]) and observation["at"] <= at and text(observation["description"]),
                "party observation needs a supported description at or before the checkpoint")
        receipt = cited(sources, observation["source"], context)
        observations.append(observation | {"source": receipt} if view == "gm" else
                            {key: observation[key] for key in ("id", "at", "description")})
    revealed_rooms = [{"id": room, **({"label": revealed_labels[room]} if room in revealed_labels else {})}
                      for room in expedition["known_rooms"]]
    return {"room": expedition["room"], "members": expedition["members"], "supplies": _supplies(expedition["supplies"]),
            "rooms": revealed_rooms,
            "passages": [passages[edge] for edge in expedition["known_passages"]], "observations": observations}


def inspect_expedition_site(request: dict) -> dict:
    """Read a keyed site and its expedition's exact checkpoint, preserving revealed layout."""
    try:
        object_fields(request, SCOPE_FIELDS | {"site", "party", "key", "state", "expedition"}, {"view"})
        context, clock, at, sources = scope(request)
        site, party, view = request["site"], request["party"], request.get("view", "gm")
        require(text(site) and text(party) and view in {"gm", "party"}, "exact site, party and supported view are required")
        key, state, expedition = (request[name] for name in ("key", "state", "expedition"))
        object_fields(key, {"site", "source", "rooms", "passages"}, {"wandering_source"})
        object_fields(state, {"site", "at", "clock", "source", "rooms", "passages", "alarms", "occupants", "supplies", "complete"})
        object_fields(expedition, {"site", "party", "at", "clock", "room", "members", "supplies", "roster_source",
                                   "ledger_source", "revealed_source", "known_rooms", "known_passages"},
                      {"observations", "hireling_source", "revealed_room_labels"})
        require(key["site"] == state["site"] == expedition["site"] == site and expedition["party"] == party
                and all((row["clock"], row["at"]) == (clock, at) for row in (state, expedition))
                and type(state["complete"]) is bool, "party, site and exact checkpoint must agree")
        rooms, passages = _layout(key)
        _site_snapshot(state, rooms, passages)
        links = {name: source_reference(sources, expedition[name], context, require_context=True) for name in
                 ("roster_source", "ledger_source", "revealed_source", "hireling_source") if name in expedition}
        key_link = cited(sources, key["source"], context)
        state_link = source_reference(sources, state["source"], context, require_context=True)
        if "wandering_source" in key:
            links["wandering_source"] = cited(sources, key["wandering_source"], context)
        party_view = _expedition_view(expedition, rooms, passages, sources, context, at, view)
        common = {"context": context, "site": site, "party": party, "clock": clock, "at": at,
                  "view": view, "expedition": party_view}
        if view == "party":
            return _report(status="inspected", **common)
        layout = {"rooms": [row | {"state": state["rooms"].get(row["id"], "unknown")} for row in rooms.values()],
                  "passages": [row | {"state": state["passages"].get(row["id"], "unknown")} for row in passages.values()]}
        complete = (state["complete"] and set(state["rooms"]) == set(rooms) and set(state["passages"]) == set(passages)
                    and "unknown" not in {*state["rooms"].values(), *state["passages"].values()})
        return _report(status="inspected" if complete else "partial", **common,
                       site_state=layout | {name: state[name] for name in ("alarms", "occupants", "supplies")},
                       source_receipts=links | {"key": key_link, "state": state_link})
    except (KeyError, TypeError, ValueError) as error:
        return _invalid(error)


def _credential_state(row, at):
    if at < row["starts_at"]:
        return "future"
    if row["ends_at"] is not None and at >= row["ends_at"]:
        return "expired"
    return row["state"]


def _access_clause(clause, credentials, mandates, mandate_request):
    object_fields(clause, {"kind", "method"}, {"via"})
    kind, method, via = clause["kind"], clause["method"], clause.get("via", "credential")
    require(kind in {"authority", "means"} and text(method) and via in {"credential", "office"}
            and (via != "office" or kind == "authority"), "invalid access requirement")
    result = {"kind": kind, "method": method, "via": via}
    if via == "office":
        check = mandates.get(method)
        if check is None:
            return result | {"status": "unverified", "reason": "the exact office proceeding was not supplied"}
        object_fields(check, {"office", "rule", "events"}, {"initial", "proceeding"})
        require(check["office"] == method, "office mandate does not match the required office")
        receipt = check_office_mandate(check | mandate_request)
        outcome = {"authorized": "satisfied", "not_authorized": "blocked"}.get(receipt["status"], "unverified")
        return result | {"status": outcome, "office_check": receipt}
    matched = credentials.get((kind, method), [])
    states = {item["state"] for item in matched}
    status = "satisfied" if "confirmed" in states else (
        "unverified" if not states or "pending" in states else "blocked")
    return result | {"status": status, "evidence": matched}


def _access_credentials(evidence, context, actor, destination, purpose, clock, at, sources):
    credentials = defaultdict(list)
    for row in _keyed(evidence, "access evidence").values():
        object_fields(row, {"id", "actor", "destination", "purpose", "clock", "at", "kind", "method",
                            "state", "starts_at", "ends_at", "source"})
        require((row["actor"], row["destination"], row["purpose"], row["clock"], row["at"])
                == (actor, destination, purpose, clock, at), "access evidence must bind the exact subject and checkpoint")
        require(row["kind"] in {"authority", "means"} and text(row["method"])
                and row["state"] in {"confirmed", "revoked", "denied", "pending"}
                and integer(row["starts_at"]) and (row["ends_at"] is None
                or integer(row["ends_at"], row["starts_at"] + 1)), "credential needs a method, state and effective interval")
        observed = source_reference(sources, row["source"], context, require_context=True)
        credentials[row["kind"], row["method"]].append(row | {"state": _credential_state(row, at), "source": observed})
    return credentials


def inspect_access_permissions(request: dict) -> dict:
    """Check an explicit access policy's alternatives with independent authority and means."""
    try:
        object_fields(request, SCOPE_FIELDS | {"actor", "destination", "purpose", "policy", "evidence"}, {"office_checks"})
        context, clock, at, sources = scope(request)
        actor, destination, purpose = (request[name] for name in ("actor", "destination", "purpose"))
        require(all(text(value) for value in (actor, destination, purpose)), "exact actor, destination and purpose are required")
        policy, mandates = request["policy"], request.get("office_checks", {})
        object_fields(policy, {"destination", "purpose", "source", "alternatives"})
        require((policy["destination"], policy["purpose"]) == (destination, purpose) and isinstance(mandates, dict),
                "policy or office checks do not match this request")
        authority = cited(sources, policy["source"], context)
        credentials = _access_credentials(request["evidence"], context, actor, destination, purpose, clock, at, sources)
        mandate_request = {**{key: request[key] for key in SCOPE_FIELDS}, "actor": actor, "action": purpose, "target": destination}
        alternatives = []
        for route in _keyed(policy["alternatives"], "access alternatives").values():
            object_fields(route, {"id", "requirements"})
            require(isinstance(route["requirements"], list) and bool(route["requirements"]),
                    "access route needs explicit requirements")
            checks = [_access_clause(clause, credentials, mandates, mandate_request) for clause in route["requirements"]]
            require({check["kind"] for check in checks} == {"authority", "means"},
                    "each access route must establish authority and physical means")
            require(len({(check["kind"], check["method"], check["via"]) for check in checks}) == len(checks),
                    "an access route repeats a requirement")
            states = {check["status"] for check in checks}
            outcome = "blocked" if "blocked" in states else "unverified" if "unverified" in states else "eligible"
            alternatives.append({"id": route["id"], "status": outcome, "checks": checks})
        require(bool(alternatives), "access policy must specify at least one route")
        statuses = {item["status"] for item in alternatives}
        status = "eligible" if "eligible" in statuses else "unverified" if "unverified" in statuses else "blocked"
        return _report(status=status, context=context, clock=clock, at=at, actor=actor, destination=destination,
                       purpose=purpose, policy_source=authority, alternatives=alternatives)
    except (KeyError, TypeError, ValueError) as error:
        return _invalid(error)
