"""Read-only staffing and route-supply forecasts on an attested campaign clock."""

from collections import defaultdict

from .gm_table_evidence import (
    evidence_digest, integer, object_fields, require, source_reference, text,
    unique_text_list, validate_context,
)


def _scope(request):
    context = validate_context(request["context"])
    require(text(request["clock"]), "a named clock is required")
    require(isinstance(request["sources"], dict), "a keyed source map is required")
    return context, request["clock"]


def _source(request, context, row):
    require(row["clock"] == request["clock"], "record uses a different clock")
    return source_reference(request["sources"], row["source"], context, require_context=True)


def _receipt(result):
    result["writes"] = 0
    return result | {"receipt_sha256": evidence_digest(result)}


def _error(exc):
    return _receipt({"status": "invalid_request", "reason": str(exc)})


def _members(request, context):
    raw_members = request["members"]
    require(isinstance(raw_members, list), "members must be a roster list")
    members = {}
    for row in raw_members:
        object_fields(row, {"id", "unit", "roles", "location", "ready_at", "clock", "source"})
        require(text(row["id"]) and text(row["unit"]) and unique_text_list(row["roles"])
                and (text(row["location"]) or row["location"] is None)
                and (integer(row["ready_at"]) or row["ready_at"] is None), "invalid roster member")
        require(row["id"] not in members, f"duplicate member {row['id']}")
        members[row["id"]] = row | {"source": _source(request, context, row)}
    return members


def _commitments(request, context, members):
    raw_commitments = request["commitments"]
    require(isinstance(raw_commitments, list), "commitments must be a list")
    schedule, ids, reliefs = defaultdict(list), set(), []
    for row in raw_commitments:
        object_fields(row, {"id", "member", "location", "start", "end", "clock", "source"}, {"relief"})
        require(all(text(row[key]) for key in ("id", "location", "member"))
                and row["member"] in members and integer(row["start"])
                and (row["end"] is None or integer(row["end"], row["start"] + 1)),
                "commitment requires a roster member and a valid interval")
        require(row["id"] not in ids, f"duplicate commitment {row['id']}")
        ids.add(row["id"])
        commitment = row | {"source": _source(request, context, row)}
        schedule[row["member"]].append(commitment)
        if "relief" not in row:
            continue
        relief = row["relief"]
        object_fields(relief, {"member", "at", "until", "accepted", "clock", "source"})
        require(text(relief["member"]) and relief["member"] in members
                and relief["member"] != row["member"] and integer(relief["at"], row["start"])
                and type(relief["accepted"]) is bool
                and (relief["until"] is None or integer(relief["until"], relief["at"] + 1))
                and (row["end"] is None or relief["at"] < row["end"]),
                "relief requires a different roster member and a valid handoff window")
        commitment["relief"] = relief | {"source": _source(request, context, relief)}
        reliefs.append(commitment)
    return schedule, reliefs


def _travel(request, context):
    rows = request["travel"]
    require(isinstance(rows, list), "travel must be a list of cited routes")
    routes = {}
    for row in rows:
        object_fields(row, {"from", "to", "duration", "clock", "source"})
        require(text(row["from"]) and text(row["to"]) and row["from"] != row["to"]
                and integer(row["duration"], 1), "travel needs two places and a positive duration")
        key = row["from"], row["to"]
        require(key not in routes, f"ambiguous travel from {key[0]} to {key[1]}")
        routes[key] = row | {"source": _source(request, context, row)}
    return routes


def _travel_window(routes, origin, destination, start, end):
    if origin == destination:
        return {"status": "verified", "from": origin, "to": destination, "time": end - start}
    route = routes.get((origin, destination))
    if route is None:
        return {"status": "unverified", "from": origin, "to": destination,
                "reason": "no sourced travel duration"}
    return {"status": "verified" if route["duration"] <= end - start else "unavailable",
            "from": origin, "to": destination, "time": end - start,
            "required_time": route["duration"], "source": route["source"]}


def _member_availability(member, commitments, demand, at, routes):
    result = {"id": member["id"], "unit": member["unit"], "source": member["source"]}
    start, end, location = demand["start"], demand["end"], demand["location"]
    # Empty shifts can result from an exact handoff at the moment a commitment starts.
    active = sorted((row for row in commitments if row["end"] != row["start"]
                     and (row["end"] is None or row["end"] > at)),
                    key=lambda row: (row["start"], row["id"]))
    overlap = next((row for row in active
                    if row["start"] < end and (row["end"] is None or start < row["end"])), None)
    if overlap is not None:
        return result | {"status": "unavailable", "reason": "commitment overlaps requested watch",
                         "commitment": overlap}
    if member["location"] is None or member["ready_at"] is None:
        return result | {"status": "unverified", "reason": "missing member location or ready time"}
    if member["ready_at"] > start:
        return result | {"status": "unavailable", "reason": "member is not ready at start",
                         "ready_at": member["ready_at"]}

    # Review the sourced itinerary through the nearest duty after the proposed watch.
    origin, freed = member["location"], max(at, member["ready_at"])
    proof = []
    previous = None
    for row in active:
        if row["start"] >= end:
            break
        if previous is not None and row["start"] < previous["end"]:
            return result | {"status": "unverified", "reason": "recorded itinerary overlaps",
                             "commitment": row}
        if row["start"] <= at:
            if row["location"] != origin:
                return result | {"status": "unverified", "reason": "checkpoint contradicts current duty",
                                 "commitment": row}
        elif row["start"] < freed:
            return result | {"status": "unverified", "reason": "recorded itinerary overlaps",
                             "commitment": row}
        else:
            journey = _travel_window(routes, origin, row["location"], freed, row["start"])
            if journey["status"] != "verified":
                return result | {"status": "unverified", "reason": "cannot verify recorded itinerary",
                                 "commitment": row, "travel": journey}
            proof.append(journey)
        origin, freed = row["location"], max(row["end"], freed)
        proof.append({"commitment": row})
        previous = row

    inbound = _travel_window(routes, origin, location, freed, start)
    if inbound["status"] != "verified":
        return result | {"status": inbound["status"], "reason": "cannot verify arrival for requested watch",
                         "travel": proof + [inbound]}
    proof.append(inbound)
    after = next((row for row in active if row["start"] >= end), None)
    if after is not None:
        outbound = _travel_window(routes, location, after["location"], end, after["start"])
        if outbound["status"] != "verified":
            return result | {"status": outbound["status"], "reason": "cannot verify travel to next commitment",
                             "commitment": after, "travel": proof + [outbound]}
        proof.extend([outbound, {"commitment": after}])
    return result | {"status": "available", "evidence": proof}


def _relief_availability(member, schedule, replacement, at, routes):
    start, end = max(at, replacement["start"]), replacement["end"]
    if end is not None and end <= at:
        return {"status": "available", "reason": "cited relief completed before checkpoint"}
    if end is None:
        later = next((row for row in schedule
                      if row["start"] >= start and row["end"] != row["start"]), None)
        if later is not None:
            return {"status": "unavailable", "reason": "open relief conflicts with a later duty",
                    "commitment": later}
        end = start + 1
    demand = {"start": start, "end": end, "location": replacement["location"]}
    return _member_availability(member, schedule, demand, at, routes)


def _apply_reliefs(schedule, reliefs, members, at, routes):
    reviews, unresolved = [], set()
    for duty in sorted(reliefs, key=lambda row: (row["relief"]["at"], row["id"])):
        relief = duty["relief"]
        review = {"commitment": duty["id"], "from_member": duty["member"],
                  "to_member": relief["member"], "at": relief["at"], "source": relief["source"]}
        if not relief["accepted"]:
            reviews.append(review | {"status": "unaccepted"})
            continue
        replacement = {
            "id": duty["id"], "member": relief["member"], "location": duty["location"],
            "start": relief["at"], "end": relief["until"], "source": relief["source"],
            "relieves": duty["member"],
        }
        availability = _relief_availability(members[relief["member"]], schedule[relief["member"]],
                                            replacement, at, routes)
        if relief["member"] in unresolved:
            availability = {"status": "unverified", "reason": "earlier relief is unresolved"}
        reviews.append(review | {"status": availability["status"], "verification": availability})
        if availability["status"] == "unverified":
            unresolved.update((relief["member"], duty["member"]))
        if availability["status"] == "available":
            duty["end"] = relief["at"]
            schedule[relief["member"]].append(replacement)
    return reviews, unresolved


def check_crew_availability(request: dict) -> dict:
    """Preview staffing for a location and half-open watch on one campaign clock.

    Supply the scoped roster, the complete commitment schedule for the watch,
    accepted relief intervals, and sourced directional travel times. Counts are
    reported for the named unit or role when specified. No person is assigned.
    """
    try:
        object_fields(request, {"context", "sources", "clock", "at", "request",
                                "members", "commitments", "travel"}, {"coverage"})
        context, clock = _scope(request)
        demand, at = request["request"], request["at"]
        object_fields(demand, {"location", "start", "end", "minimum"}, {"role", "unit"})
        require(integer(at) and integer(demand["start"], at)
                and integer(demand["end"], demand["start"] + 1)
                and text(demand["location"]) and integer(demand["minimum"], 1)
                and all(text(demand[key]) for key in ("unit", "role") if key in demand),
                "request needs an in-scope watch and a positive headcount")
        members = _members(request, context)
        schedule, reliefs = _commitments(request, context, members)
        routes = _travel(request, context)
        reviews, unresolved = _apply_reliefs(schedule, reliefs, members, at, routes)
        coverage = request.get("coverage")
        proof = None
        if coverage is not None:
            object_fields(coverage, {"start", "through", "clock", "source"})
            require(integer(coverage["start"]) and coverage["start"] == at
                    and integer(coverage["through"], demand["end"]),
                    "coverage must run from the checkpoint through the requested watch")
            proof = coverage | {"source": _source(request, context, coverage)}
        matches = [_member_availability(member, schedule[member["id"]], demand, at, routes)
                   for member in sorted(members.values(), key=lambda person: person["id"])
                   if ("unit" not in demand or demand["unit"] == member["unit"])
                   and ("role" not in demand or demand["role"] in member["roles"])]
        for person in matches:
            if person["id"] in unresolved:
                person["baseline_status"] = person["status"]
                person.update(status="unverified", reason="accepted relief has an unresolved itinerary")
        known = sum(member["status"] == "available" for member in matches)
        unknown = sum(member["status"] == "unverified" for member in matches)
        minimum = demand["minimum"]
        reason = None
        if proof is None:
            status, reason = "needs_evidence", "no complete roster and commitment coverage for this watch"
        elif known >= minimum:
            status = "available"
        elif known + unknown < minimum:
            status = "shortfall"
        else:
            status, reason = "needs_evidence", "unresolved members could change the staffing result"
        return _receipt({
            "status": status, "reason": reason, "context": context, "clock": clock, "at": at,
            "request": dict(demand), "coverage": proof, "members": matches, "relief_reviews": reviews,
            "available_count": known if proof is not None and not unknown else None,
            "available_lower_bound": known if proof is not None else None,
            "unresolved_count": unknown,
            "shortfall": minimum - known - unknown if status == "shortfall" else None,
        })
    except (KeyError, TypeError, ValueError) as exc:
        return _error(exc)


def _supplies(request, context):
    raw = request["stock"]
    require(isinstance(raw, dict) and raw, "at least one supply stock is required")
    stock = {}
    for supply, row in sorted(raw.items()):
        object_fields(row, {"quantity", "unit", "load_each", "use_per_tick", "clock", "source"}, {"reserve"})
        require(text(supply) and text(row["unit"]) and all(
                integer(row[key]) or row[key] is None
                for key in ("quantity", "load_each", "use_per_tick")), "invalid supply stock")
        reserve = row.get("reserve", 0)
        require(integer(reserve), "reserve must be an exact nonnegative quantity")
        stock[supply] = row | {"source": _source(request, context, row), "reserve": reserve}
    return stock


def _carrier(request, context):
    row = request["carrier"]
    object_fields(row, {"capacity", "load_unit", "clock", "source"})
    require(row["load_unit"] == request["load_unit"]
            and (integer(row["capacity"]) or row["capacity"] is None), "invalid carrier load capacity")
    return row | {"source": _source(request, context, row)}


def _legs(request, context):
    raw = request["legs"]
    require(isinstance(raw, list) and raw, "supply forecast needs a nonempty itinerary")
    legs, ids = [], set()
    for row in raw:
        object_fields(row, {"id", "from", "to", "duration", "capacity", "load_unit", "clock", "source"})
        require(all(text(row[key]) for key in ("id", "from", "to"))
                and (integer(row["duration"], 1) or row["duration"] is None)
                and (integer(row["capacity"]) or row["capacity"] is None)
                and row["load_unit"] == request["load_unit"], "invalid route leg")
        require(row["id"] not in ids, f"duplicate leg {row['id']}")
        require(not legs or legs[-1]["to"] == row["from"], "route legs must meet at the same place")
        ids.add(row["id"])
        legs.append(row | {"source": _source(request, context, row)})
    return legs


def _resupplies(request, context, stock):
    raw = request["resupplies"]
    require(isinstance(raw, list), "resupplies must be a list")
    at_stop = defaultdict(list)
    ids = set()
    for row in raw:
        object_fields(row, {"id", "location", "at", "supply", "amount", "available", "unit",
                            "clock", "source"})
        require(all(text(row[key]) for key in ("id", "location", "supply")) and row["supply"] in stock
                and integer(row["at"], request["start"]) and integer(row["amount"], 1)
                and (integer(row["available"]) or row["available"] is None)
                and row["unit"] == stock[row["supply"]]["unit"], "invalid resupply draw")
        require(row["id"] not in ids, f"resupply lot {row['id']} is already used")
        ids.add(row["id"])
        at_stop[(row["location"], row["at"])].append(row | {"source": _source(request, context, row)})
    return at_stop


def _load(stock, quantities):
    return sum(row["load_each"] * quantities[supply] for supply, row in stock.items())


def _apply_resupply(plans, stock, quantities, capacity):
    """Return an all-or-nothing preview for the requested draw at one stop."""
    for plan in plans:
        if plan["available"] is None:
            return None, {"reason": "stock at resupply stop is unverified", "resupply": plan,
                          "status": "needs_evidence"}
        if plan["available"] < plan["amount"]:
            return None, {"reason": "resupply draw exceeds sourced stock", "resupply": plan,
                          "status": "blocked"}
    loaded = dict(quantities)
    for plan in plans:
        loaded[plan["supply"]] += plan["amount"]
    required = _load(stock, loaded)
    if required > capacity:
        return None, {"reason": "resupply would exceed carrier capacity", "required_load": required,
                      "capacity": capacity, "status": "blocked"}
    return loaded, None


def _traverse(leg, at, stock, quantities, load):
    if leg["capacity"] is None or leg["duration"] is None:
        return None, {"reason": "leg duration or capacity is unverified", "leg": leg,
                      "status": "needs_evidence"}
    if load > leg["capacity"]:
        return None, {"reason": "load exceeds capacity on this leg", "leg": leg,
                      "required_load": load, "status": "blocked"}
    after, shortages = {}, []
    for supply, row in stock.items():
        rate = row["use_per_tick"]
        remaining = quantities[supply] - rate * leg["duration"]
        if remaining < row["reserve"]:
            shortage = {"supply": supply, "unit": row["unit"],
                        "needed": row["reserve"] - remaining, "source": row["source"]}
            if rate > 0 and quantities[supply] >= row["reserve"]:
                shortage["first_unfunded_tick"] = at + (quantities[supply] - row["reserve"]) // rate + 1
            shortages.append(shortage)
        after[supply] = remaining
    if shortages:
        return None, {"reason": "insufficient supply to finish this leg with reserve", "leg": leg,
                      "shortages": shortages, "status": "blocked"}
    return after, None


def _route_projection(result, stock, carrier, legs, resupplies):
    result["carrier"] = carrier
    result["stock"] = stock
    quantities = {key: row["quantity"] for key, row in stock.items()}
    result["remaining"] = quantities
    unverified = sorted(key for key, row in stock.items() if any(
        row[field] is None for field in ("quantity", "load_each", "use_per_tick")))
    if unverified or carrier["capacity"] is None:
        return result | {"status": "needs_evidence", "blocker": {
            "reason": "opening stock, consumption, load or carrier capacity is unverified",
            "supplies": unverified,
        }}
    loaded = _load(stock, quantities)
    capacity = carrier["capacity"]
    if loaded > capacity:
        return result | {"status": "blocked", "blocker": {"reason": "opening stock exceeds carrier capacity",
                                                         "required_load": loaded, "capacity": capacity}}
    at = result["start"]
    visited = set()
    blocker = None
    for position in range(len(legs) + 1):
        location = legs[position]["from"] if position < len(legs) else legs[-1]["to"]
        stop = location, at
        if stop in resupplies:
            visited.add(stop)
            plans = resupplies[stop]
            offered, blocker = _apply_resupply(plans, stock, quantities, capacity)
            if blocker:
                break
            quantities = offered
            loaded = _load(stock, quantities)
            result["resupplied"].extend(plans)
            result["remaining"] = quantities
        if position == len(legs):
            break
        leg = legs[position]
        after, blocker = _traverse(leg, at, stock, quantities, loaded)
        if blocker:
            break
        arrival = at + leg["duration"]
        result["legs"].append({
            "id": leg["id"], "from": leg["from"], "to": leg["to"],
            "depart": at, "arrive": arrival, "departure_load": loaded,
            "capacity": min(capacity, leg["capacity"]),
            "remaining": after, "source": leg["source"],
        })
        at, quantities = arrival, after
        loaded = _load(stock, quantities)
        result["last_reached"] = {"location": leg["to"], "at": at}
        result["remaining"] = quantities

    unvisited = [row for stop, rows in resupplies.items() if stop not in visited for row in rows]
    result["unvisited_resupply"] = unvisited
    if blocker is None and unvisited:
        blocker = {"reason": "the itinerary does not reach the cited resupply stop at its time",
                   "status": "blocked"}
    if blocker is not None:
        return result | {"status": blocker["status"], "blocker": blocker}
    return result | {"status": "feasible", "arrival": result["last_reached"]}


def forecast_route_supply(request: dict) -> dict:
    """Preview load limits, transit consumption and finite resupply on a cited route.

    Use one named clock and load unit. Stock quantities, carried load and rates
    are explicit per supply. Resupply draws bind one stock lot and exact stop
    time. The forecast ends at the first unsupported or infeasible departure.
    """
    try:
        object_fields(request, {"context", "sources", "clock", "start", "load_unit",
                                "carrier", "stock", "legs", "resupplies"})
        context, clock = _scope(request)
        require(integer(request["start"]) and text(request["load_unit"]),
                "route needs an exact start and named load unit")
        stock = _supplies(request, context)
        carrier = _carrier(request, context)
        legs = _legs(request, context)
        resupplies = _resupplies(request, context, stock)
        result = {"context": context, "clock": clock, "start": request["start"],
                  "load_unit": request["load_unit"], "legs": [], "resupplied": [],
                  "unvisited_resupply": [],
                  "last_reached": {"location": legs[0]["from"], "at": request["start"]}}
        return _receipt(_route_projection(result, stock, carrier, legs, resupplies))
    except (KeyError, TypeError, ValueError) as exc:
        return _error(exc)
