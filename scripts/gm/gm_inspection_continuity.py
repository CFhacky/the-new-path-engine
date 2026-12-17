"""Bounded, read-only comparisons over the GM's existing continuity and adventure routes."""

from collections import defaultdict, deque
from itertools import combinations
import json
import re

from .gm_impact import STEPPED
from .gm_planning import check_adventure_branch, check_continuity
from .gm_table_evidence import evidence_digest, integer, object_fields, require, text, unique_text_list, validate_context
from .gm_table_forecast import _clock_time, _project_clocks, _public_clocks, _relative_tick, _scope
from .gm_workflow_sources import _page_key, notion


BOUNDARY = {"writes": 0, "rolls": 0, "played": False, "time_advanced": False}
ERRORS = (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError)


def _list(value, label, maximum):
    require(isinstance(value, list) and len(value) <= maximum, f"Supply at most {maximum} {label}")
    return value


def _by_id(rows, label, maximum):
    indexed = {}
    for row in _list(rows, label, maximum):
        require(isinstance(row, dict) and text(row.get("id")) and row["id"] not in indexed,
                f"{label} need distinct stable IDs")
        indexed[row["id"]] = row
    return indexed


def _result(request, context, report):
    result = {"context": context, "scope": "preview", "input_sha256": evidence_digest(request)} | report | BOUNDARY
    return result | {"receipt_sha256": evidence_digest(result)}


def _invalid(error):
    return {"status": "invalid_request", "reason": str(error), **BOUNDARY}


def _excerpt(raw, source, field="excerpt"):
    excerpt = raw[field]
    require(text(excerpt) and len(excerpt) <= 12000, "Cite a bounded exact excerpt")
    if "text" in source:
        require(isinstance(source["text"], str) and excerpt in source["text"],
                "Excerpt differs from the supplied source text")
    return excerpt


def _event(row, windows, context, sources):
    object_fields(row, ("id", "clock", "start", "end", "state", "source", "resources"))
    require(row["clock"] in windows and integer(row["start"]) and integer(row["end"], row["start"] + 1),
            "An event needs a nonempty, half-open interval on a supplied native clock")
    require(row["state"] in {"confirmed", "pending", "held", "proposed", "resolved", "cancelled"},
            "Unknown event state")
    reference = _scope(sources, row["source"], context, same_checkpoint=False)
    clock_scope = windows[row["clock"]]["source"]["context"]
    require(reference["context"]["lane"] == clock_scope["lane"], "Event source does not bind its clock's lane")
    resources = {}
    for item in _list(row["resources"], "event resources", 32):
        object_fields(item, ("kind", "id", "mode"), ("place",))
        require(item["kind"] in {"actor", "site", "segment", "anchor"} and text(item["id"])
                and item["mode"] in {"shared", "exclusive"}, "Identify the resource and its reservation mode")
        require("place" not in item or (item["kind"] == "actor" and text(item["place"])),
                "Only actor reservations accept an exact place")
        key = item["kind"], item["id"]
        require(key not in resources, "Duplicate event reservation")
        resources[key] = item
    require(resources, "Identify at least one event reservation")
    return row | {"source": reference, "reservations": resources}


def _travel_routes(value, windows, context, sources):
    routes = []
    for row in _list(value, "travel routes", 128):
        object_fields(row, ("from", "to", "clock", "minimum", "source"))
        require(text(row["from"]) and text(row["to"]) and row["from"] != row["to"]
                and row["clock"] in windows and integer(row["minimum"]), "Supply an exact directional travel minimum")
        reference = _scope(sources, row["source"], context, same_checkpoint=False)
        require(reference["context"]["lane"] == windows[row["clock"]]["source"]["context"]["lane"],
                "Travel route does not bind its clock's lane")
        routes.append(row | {"status": "confirmed", "source": reference["id"]})
    return routes


def _event_interval(row, windows, shared_clock):
    if shared_clock:
        return row["start"], row["end"]
    window = windows[row["clock"]]
    if window["rate"] is None or window["rate"] <= 0:
        return None
    return _relative_tick(window, row["start"]), _relative_tick(window, row["end"])


def _insufficient_travel(origin_event, destination_event, actor, places, routes, sources, clock):
    origin, destination = places
    if clock is None:
        return {"reason": "no_travel_binding_on_shared_clock", "from": origin, "to": destination}
    same_route = [row for row in routes if (row["from"], row["to"], row["clock"]) == (origin, destination, clock)]
    model = {"scope": "supplied event reservations", "sources": sources, "routes": same_route,
             "continuity": [{"kind": "presence", "entity": actor, "place": origin, "clock": clock,
                             "start": origin_event["start"], "end": origin_event["end"], "status": "confirmed",
                             "source": origin_event["source"]["id"]}]}
    result = check_continuity(actor, destination, destination_event["start"], destination_event["end"],
                              clock, destination_event["source"]["context"]["lane"], model=model)
    if result["conflicts"]:
        collision = result["conflicts"][0]
        return {"reason": "insufficient_travel", "from": origin, "to": destination,
                "gap": collision["time_available"], "minimum": collision["minimum"],
                "route": _scope(sources, min(same_route, key=lambda row: row["minimum"])["source"],
                                origin_event["source"]["context"], same_checkpoint=False)}
    if result["unknown"]:
        return {"reason": "no_sourced_travel_time", "from": origin, "to": destination}
    return None


def inspect_event_collisions(request: dict) -> dict:
    """Compare cited event reservations using the existing clock and travel rules.

    Forecast uses advance {clock,kind,ticks,source}, clocks {clock:{now,source}},
    optional conversions {id,from,to,from_at,to_at,ratio,source,kinds?}. Event rows
    carry id, clock, start, end, state, source and resources [{kind,id,mode,place?}].
    Resource mode is shared or exclusive; actor resources may name their place.
    Directional routes use from, to, clock, minimum, source. Preserve event states.
    """
    try:
        object_fields(request, ("context", "sources", "forecast", "events"), ("routes",))
        context, sources, forecast = validate_context(request["context"]), request["sources"], request["forecast"]
        object_fields(forecast, ("advance", "clocks"), ("conversions",))
        require(isinstance(forecast["clocks"], dict) and len(forecast["clocks"]) <= 24, "Supply at most 24 clocks")
        _list(forecast.get("conversions", []), "clock conversions", 128)
        advance, windows = _project_clocks(forecast | {"sources": sources}, context)
        events = [_event(row, windows, context, sources)
                  for row in _by_id(request["events"], "events", 64).values()]
        routes = _travel_routes(request.get("routes", []), windows, context, sources)
        findings = []
        active = [row for row in events if row["state"] not in {"resolved", "cancelled"}]
        for left, right in combinations(active, 2):
            clock = left["clock"] if left["clock"] == right["clock"] else None
            a, b = (_event_interval(row, windows, clock) for row in (left, right))
            for key in sorted(left["reservations"].keys() & right["reservations"].keys()):
                first, second = left["reservations"][key], right["reservations"][key]
                places = first.get("place"), second.get("place")
                different_places = all(places) and places[0] != places[1]
                exclusive = first["mode"] == "exclusive" or second["mode"] == "exclusive"
                if not (exclusive or different_places):
                    continue
                item = {"events": [left["id"], right["id"]], "states": [left["state"], right["state"]],
                        "resource": {"kind": key[0], "id": key[1]}, "sources": [left["source"], right["source"]]}
                if a is None or b is None:
                    findings.append(item | {"reason": "clock_order_unverified", "clocks": [left["clock"], right["clock"]]})
                elif max(a[0], b[0]) < min(a[1], b[1]):
                    findings.append(item | {"reason": "overlap", "basis": clock or advance["clock"],
                                           "basis_is_elapsed": clock is None,
                                           "interval": [_clock_time(max(a[0], b[0])), _clock_time(min(a[1], b[1]))]})
                elif different_places:
                    if b[1] <= a[0]:
                        travel = _insufficient_travel(right, left, key[1], tuple(reversed(places)), routes, sources, clock)
                    else:
                        travel = _insufficient_travel(left, right, key[1], places, routes, sources, clock)
                    if travel:
                        findings.append(item | travel)
        confirmed = {"confirmed", "pending"}
        collisions = [item for item in findings if item["reason"] in {"overlap", "insufficient_travel"}
                      and set(item["states"]) <= confirmed]
        return _result(request, context, {"status": "collision" if collisions else "review_required" if findings
                                         else "no_collision_found" if active else "no_active_events",
                                         "findings": findings, "active_events": len(active),
                                         "coverage": "Only the supplied event intervals, reservations and routes",
                                         "excluded_events": [row["id"] for row in events if row not in active],
                                         "clocks": _public_clocks(windows)})
    except ERRORS as exc:
        return _invalid(exc)


def _claim(raw, sources, context):
    object_fields(raw, ("id", "subject", "field", "value", "excerpt", "version", "authority", "source"),
                  ("clock", "at", "affected"))
    require(all(text(raw[key]) for key in ("subject", "field", "version", "authority"))
            and raw["value"] is not None, "Pin the claim subject, field, literal value, version and authority")
    require(("clock" in raw) == ("at" in raw), "A dated claim needs both clock and tick")
    if "at" in raw:
        require(text(raw["clock"]) and integer(raw["at"]), "Use an exact native clock tick for a dated claim")
    affected = _list(raw.get("affected", []), "affected records", 64)
    require(unique_text_list(affected), "Identify affected records by stable ID")
    reference = _scope(sources, raw["source"], context)
    _excerpt(raw, sources[raw["source"]])
    return raw | {"source": reference, "affected": affected}


def _claim_key(claim):
    return claim["subject"], claim["field"], claim.get("clock"), claim.get("at")


def _precedence(rows, claims, sources, context):
    graph = defaultdict(set)
    rules = []
    for row in _list(rows, "precedence rules", 128):
        object_fields(row, ("higher", "lower", "source", "excerpt"))
        higher, lower = row["higher"], row["lower"]
        require(higher in claims and lower in claims and higher != lower and lower not in graph[higher],
                "A precedence rule must identify two distinct supplied competing claims")
        require(_claim_key(claims[higher]) == _claim_key(claims[lower]),
                "Precedence requires claims about the same field and checkpoint")
        reference = _scope(sources, row["source"], context)
        require(reference["kind"] in {"fixture", "rule", "ruling", "receipt", "checkpoint", "authority"},
                "Precedence requires a cited authority rule, ruling or receipt")
        _excerpt(row, sources[row["source"]])
        graph[higher].add(lower)
        rules.append(row | {"source": reference})
    return graph, rules


def _reachable(graph, identifier):
    reached, todo = set(), deque(graph.get(identifier, ()))
    while todo:
        current = todo.popleft()
        if current not in reached:
            reached.add(current)
            todo.extend(graph.get(current, ()))
    return reached


def inspect_authority_discrepancies(request: dict) -> dict:
    """Compare exact claims about the same subject, field and checkpoint.

    Claim rows use id, subject, field, value, excerpt, version, authority, source,
    and optional clock + at, affected IDs. Precedence rows use higher and lower
    claim IDs, source and exact excerpt for the rule. Leave authority unresolved
    when the opened sources do not decide it. Only cite exact values and wording.
    """
    try:
        object_fields(request, ("context", "sources", "claims"), ("precedence",))
        context, sources = validate_context(request["context"]), request["sources"]
        claims = {identifier: _claim(row, sources, context)
                  for identifier, row in _by_id(request["claims"], "claims", 128).items()}
        graph, precedence = _precedence(request.get("precedence", []), claims, sources, context)
        groups = defaultdict(list)
        for row in claims.values():
            groups[_claim_key(row)].append(row)
        differences = []
        for (subject, field, clock, at), rows in groups.items():
            values = {row["id"]: evidence_digest(row["value"]) for row in rows}
            if len(set(values.values())) <= 1:
                continue
            reachable = {identifier: _reachable(graph, identifier) for identifier in values}
            cyclic = any(identifier in targets for identifier, targets in reachable.items())
            dominated = set().union(*reachable.values())
            leaders = [identifier for identifier in values if identifier not in dominated]
            resolved = not cyclic and len({values[identifier] for identifier in leaders}) == 1
            differences.append({"subject": subject, "field": field, "clock": clock, "at": at, "claims": rows,
                                "status": "disputed_precedence" if cyclic else "controlling_claim_identified" if resolved
                                else "authority_unresolved", "controlling_claims": leaders if resolved else [],
                                "precedence": [rule for rule in precedence if rule["higher"] in values],
                                "affected": sorted({identifier for row in rows for identifier in row["affected"]})})
        return _result(request, context, {"status": "discrepancies" if differences else "no_discrepancy_found" if claims
                                         else "no_claims", "discrepancies": differences, "claims_read": len(claims)})
    except ERRORS as exc:
        return _invalid(exc)


def inspect_retcon_impacts(request: dict) -> dict:
    """Trace dependencies for a proposed correction without applying it.

    Correction uses id, source, old and new exact wording. Records use id, kind,
    source, excerpt, optional depends_on IDs. Existing links are followed only
    when they resolve to a named record. An exact literal mention is a review lead.
    Optional coverage uses source and record_ids; never assume complete coverage.
    """
    try:
        object_fields(request, ("context", "sources", "correction", "records"), ("coverage",))
        context, sources = validate_context(request["context"]), request["sources"]
        correction = request["correction"]
        object_fields(correction, ("id", "source", "old", "new"))
        require(all(text(correction[key]) for key in ("id", "old", "new")) and correction["old"] != correction["new"]
                and max(len(correction["old"]), len(correction["new"])) <= 12000,
                "Supply distinct exact old and proposed wording")
        root = _scope(sources, correction["source"], context)
        _excerpt(correction, sources[correction["source"]], "old")
        records, aliases, reverse, mentions, missing = {}, defaultdict(set), defaultdict(list), [], defaultdict(list)
        aliases[correction["id"]].add(correction["id"])
        aliases[root["url"]].add(correction["id"])
        for identifier, raw in _by_id(request["records"], "records", 256).items():
            object_fields(raw, ("id", "kind", "source", "excerpt"), ("depends_on",))
            require(identifier != correction["id"] and text(raw["kind"]), "Supply a distinct dependent record and kind")
            dependencies = _list(raw.get("depends_on", []), "dependencies per record", 32)
            require(unique_text_list(dependencies) and identifier not in dependencies, "Invalid dependency IDs")
            reference = _scope(sources, raw["source"], context, same_checkpoint=False)
            _excerpt(raw, sources[raw["source"]])
            if correction["old"] in raw["excerpt"]:
                mentions.append(identifier)
            records[identifier] = raw | {"source": reference, "depends_on": dependencies}
            aliases[reference["url"]].add(identifier)
            aliases[identifier].add(identifier)
        for identifier, row in records.items():
            for target in row["depends_on"]:
                if target in records or target == correction["id"]:
                    reverse[target].append((identifier, "cited_dependency"))
                else:
                    missing[identifier].append(target)
            for match in STEPPED.finditer(row["excerpt"]):
                target = match[1] or match[2]
                matches = aliases.get(target, set())
                if len(matches) == 1 and identifier not in matches:
                    reverse[next(iter(matches))].append((identifier, "source_link"))
                elif len(matches) > 1:
                    missing[identifier].append(target)
        discovered = {correction["id"]: []}
        pending = deque(discovered)
        while pending:
            target = pending.popleft()
            for dependent, basis in reverse[target]:
                if dependent not in discovered:
                    discovered[dependent] = discovered[target] + [{"from": target, "to": dependent, "basis": basis}]
                    pending.append(dependent)
        impacts = [records[identifier] | {"path": path, "contains_old_wording": identifier in mentions}
                   for identifier, path in discovered.items() if path]
        unresolved = [{"id": identifier, "references": sorted(set(targets))} for identifier, targets in missing.items()]
        coverage = request.get("coverage")
        if coverage is not None:
            object_fields(coverage, ("source", "record_ids"))
            require(unique_text_list(coverage["record_ids"]) and set(coverage["record_ids"]) == records.keys(),
                    "Coverage must name every supplied record exactly")
            coverage = coverage | {"source": _scope(sources, coverage["source"], context)}
        return _result(request, context, {"status": "review_required" if impacts or mentions or unresolved else "bounded_clear",
                                         "correction": correction | {"source": root}, "impacts": impacts,
                                         "wording_matches": [records[identifier] for identifier in mentions
                                                             if identifier not in discovered],
                                         "unresolved_references": unresolved, "records_read": len(records),
                                         "coverage": coverage})
    except ERRORS as exc:
        return _invalid(exc)


def _leg_source(sources, key, context, lane, *, same_checkpoint=False):
    reference = _scope(sources, key, context, same_checkpoint=same_checkpoint)
    require(reference["context"]["lane"] == lane, "Source does not bind this route leg's lane")
    return reference


def _adventure_gate(gate, sources, context, lane):
    object_fields(gate, ("adventure", "source"), ("clock", "at", "at_source", "opens", "expires", "reveal"))
    require(text(gate["adventure"]), "Identify the exact indexed adventure title")
    proof = _leg_source(sources, gate["source"], context, lane)
    timing_fields = {"clock", "at", "at_source", "opens", "expires"} & gate.keys()
    time_status, timing_proof = "unverified", None
    if timing_fields:
        require(text(gate.get("clock")) and integer(gate.get("at")) and "at_source" in gate
                and bool({"opens", "expires"} & gate.keys()), "Bind the window and the leg's reading of its native clock")
        require(all(integer(gate[key]) for key in {"opens", "expires"} & gate.keys())
                and ("opens" not in gate or "expires" not in gate or gate["opens"] < gate["expires"]),
                "Supply a nonempty availability window with exact bounds")
        timing_proof = _leg_source(sources, gate["at_source"], context, lane, same_checkpoint=True)
        if "opens" in gate and gate["at"] < gate["opens"]:
            time_status = "not_open"
        elif "expires" in gate and gate["at"] >= gate["expires"]:
            time_status = "expired"
        else:
            time_status = "within_attested_bounds"
    reveal = gate.get("reveal")
    if reveal is not None:
        object_fields(reveal, ("state", "source"))
        require(reveal["state"] in {"revealed", "held", "public"}, "Reveal status must be sourced and explicit")
        reveal = reveal | {"source": _leg_source(sources, reveal["source"], context, lane, same_checkpoint=True)}
    return {"source": proof, "timing": time_status, "reveal": reveal, "native_clock": gate.get("clock"),
            "reading": gate.get("at"), "timing_source": timing_proof,
            "bounds": {field: gate[field] for field in ("opens", "expires") if field in gate}}


def _itinerary_read_packets(raw, sources, context):
    require(isinstance(raw, dict) and len(raw) <= 128, "Supply at most 128 governing source reads")
    packets, characters = {}, 0
    for url, packet in raw.items():
        object_fields(packet, ("source", "text", "complete"))
        ref = _scope(sources, packet["source"], context, same_checkpoint=False)
        require(url == ref["url"] and isinstance(packet["text"], str) and packet["text"].strip()
                and len(packet["text"]) <= 320000
                and type(packet["complete"]) is bool, "Bind each exact governing source read to its stable URL")
        if "text" in sources[packet["source"]]:
            require(packet["text"] == sources[packet["source"]]["text"], "Governing source read disagrees with its receipt")
        characters += len(packet["text"])
        require(characters <= 1_048_576, "Governing reads exceed the itinerary capacity")
        packets[url] = packet
    return packets


def _itinerary_leg(leg, sources, context, packets, view):
    object_fields(leg, ("id", "lane", "location", "clock", "source"), ("facts", "reviews", "gates"))
    lane, location = leg["lane"], leg["location"]
    require(text(lane) and text(location), "Supply the exact route lane and place for this leg")
    proof = _leg_source(sources, leg["source"], context, lane)
    context = proof["context"]
    facts, reviews, gates = {}, {}, {}
    raw_facts = leg.get("facts", {})
    raw_reviews = leg.get("reviews", {})
    require(isinstance(raw_facts, dict) and isinstance(raw_reviews, dict)
            and len(raw_facts) <= 64 and len(raw_reviews) <= 64, "Supply bounded leg facts and gate reviews")
    for name, item in raw_facts.items():
        object_fields(item, ("value", "source"))
        require(text(name) and type(item["value"]) is bool, "A route fact needs an exact Boolean value")
        facts[name] = {"value": item["value"], "source": _leg_source(sources, item["source"], context, lane, same_checkpoint=True)}
    for title, review in raw_reviews.items():
        object_fields(review, ("source", "quote", "state_evidence", "state_source", "status", "checked_all_gates"))
        require(text(title) and text(review["quote"]) and text(review["state_evidence"])
                and review["status"] in {"available", "blocked", "uncertain"} and review["checked_all_gates"] is True,
                "Cite the source wording and recorded leg state for a complete gate review")
        ref = _scope(sources, review["source"], context, same_checkpoint=False)
        state = _leg_source(sources, review["state_source"], context, lane, same_checkpoint=True)
        _excerpt(review, sources[review["state_source"]], "state_evidence")
        reviews[title] = {"source": ref["url"], "quote": review["quote"], "state_evidence": review["state_evidence"],
                          "status": review["status"], "checked_all_gates": True, "state_source": state}
    for gate in _list(leg.get("gates", []), "supplemental gates per leg", 64):
        detail = _adventure_gate(gate, sources, context, lane)
        title = gate["adventure"]
        require(title not in gates, "Duplicate supplemental gate for a leg")
        gates[title] = detail
    route = check_adventure_branch(lane=lane, location=location, clock=leg["clock"],
                                   route_facts={key: fact["value"] for key, fact in facts.items()},
                                   source_reads=packets, gate_reviews=reviews, load_skills=view == "gm")
    header = {"id": leg["id"], "lane": lane, "location": location, "clock": leg["clock"]}
    if "matches" not in route:
        return header | {"status": route.get("status", "route_unavailable"),
                         **({"required": route.get("required", []), "source": proof} if view == "gm" else {})}
    matches = []
    for candidate in route["matches"]:
        title = candidate["title"]
        gate = gates.get(title)
        reveal = gate["reveal"] if gate else None
        available = candidate["status"] == "available"
        if gate:
            status = (gate["timing"] if gate["timing"] in {"expired", "not_open"}
                      else "reveal_held" if reveal and reveal["state"] == "held" else candidate["status"])
        else:
            status = candidate["status"]
        if view == "player":
            if available and status == "available" and reveal and reveal["state"] in {"revealed", "public"}:
                matches.append({"title": title, "status": status})
        else:
            matches.append(candidate | {"indexed_status": candidate["status"], "status": status,
                                        "supplemental_gate": gate, "review": reviews.get(title)})
    if view == "player":
        return header | {"status": "previewed", "matches": matches}
    matched = {candidate["title"] for candidate in matches}
    return header | {"status": "previewed", "source": proof, "matches": matches, "index_entries": route["index_entries"],
                     "unmatched_gates": sorted(gates.keys() - matched), "facts": facts,
                     "sources_to_open": route["sources_to_open"], "unmapped_entries": route["unmapped_entries"],
                     "unplaced_in_lane": route["unplaced_in_lane"], "next_skills": route["next_skills"],
                     "skills_opened": route.get("skills_opened", {})}


def inspect_adventure_itinerary(request: dict) -> dict:
    """Run the installed adventure index independently at every sourced route stop.

    Leg rows contain id, lane, location, clock {domain?,year?,month?,day?,night?},
    and source. Optional leg facts map name to {value,source}; reviews map exact
    title to {source,quote,state_evidence,state_source,status,checked_all_gates}.
    Optional gates use adventure title, source, optional clock + at + at_source
    and opens/expiry bounds (keys opens, expires), plus reveal {state,source}.
    Governing source_reads map URL to {source}; the hosted route uses its opened
    originals. A direct local packet can provide {source,text,complete} instead.
    View gm includes private gates. View player requires an explicit visible reveal.
    """
    try:
        object_fields(request, ("context", "sources", "legs"), ("view", "source_reads"))
        context, sources = validate_context(request["context"]), request["sources"]
        view = request.get("view", "gm")
        require(view in {"gm", "player"}, "view must be gm or player")
        packets = _itinerary_read_packets(request.get("source_reads", {}), sources, context)
        legs = [_itinerary_leg(leg, sources, context, packets, view)
                for leg in _by_id(request["legs"], "itinerary legs", 20).values()]
        require(legs, "Supply at least one independently timed route leg")
        return _result(request, context, {"status": "previewed" if all(leg["status"] == "previewed" for leg in legs)
                                         else "route_binding_required", "view": view, "legs": legs})
    except ERRORS as exc:
        return _invalid(exc)


def _token_text(value):
    if isinstance(value, (dict, list, bool)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return " ".join(re.sub(r"(?<=\d),(?=\d)", "", str(value)).casefold().split())


def _token_pattern(value):
    term = _token_text(value)
    if not term:
        return r"(?!)"
    prefix = r"(?<!\w)" if term[0].isalnum() else ""
    suffix = r"(?!\w)" if term[-1].isalnum() else ""
    return prefix + re.escape(term) + suffix


def _matching_token(opened, token):
    return re.search(_token_pattern(token), _token_text(opened)) is not None


def _precedence_explicit(excerpt, higher, lower):
    def names(row):
        return "(?:" + "|".join(_token_pattern(row[field]) for field in ("id", "version", "authority")) + ")"

    first, second = names(higher), names(lower)
    words = r"[^;.!?]{0,50}"
    relations = (
        first + words + r"\b(?:outranks?|supersedes?|overrides?|takes precedence over|wins over|prevails over|controls over)\b"
        + words + second,
        second + words + r"\b(?:is superseded by|is overridden by|defers to|is subordinate to)\b" + words + first,
        r"\b(?:use|follow|apply)\b" + words + first + words + r"\b(?:instead of|rather than|over)\b" + words + second,
    )
    return any(re.search(relation, _token_text(excerpt)) for relation in relations)


def attest_continuity_inputs(name, request, opened_bindings, opened_pages=None):
    """Bind the typed hosted inputs to the excerpt and original already reopened for each source."""
    sources = request["sources"]
    pages = opened_pages or {}

    def opened(source):
        identifier = _page_key(sources[source]["url"])
        return pages.get(notion(identifier), {}) if identifier else {}

    def mark(source, label, *tokens):
        binding = opened_bindings[source]
        require(all(_matching_token(binding, token) for token in tokens),
                "Opened source does not bind " + label + ". Use exact recorded values and names.")

    def quote(source, excerpt):
        require(text(excerpt) and excerpt in opened_bindings[source],
                "The exact quote must be present in its opened source binding.")

    if name == "inspect_event_collisions":
        forecast = request["forecast"]
        for clock, row in forecast["clocks"].items():
            mark(row["source"], "the native clock opening", clock, row["now"])
        for row in forecast.get("conversions", []):
            mark(row["source"], "clock conversion anchors and ratio", row["from"], row["to"],
                 row["from_at"], row["to_at"], *row["ratio"])
        for row in request["events"]:
            mark(row["source"], "the event interval and status", row["id"], row["clock"], row["start"], row["end"], row["state"])
            for resource in row["resources"]:
                tokens = [resource["id"], *([resource["place"]] if "place" in resource else [])]
                if resource["mode"] == "exclusive":
                    tokens.append("exclusive")
                mark(row["source"], "the event reservation", *tokens)
        for row in request.get("routes", []):
            mark(row["source"], "the directional travel minimum", row["from"], row["to"], row["clock"], row["minimum"])
    elif name == "inspect_authority_discrepancies":
        claims = {row["id"]: row for row in request["claims"]}
        for row in claims.values():
            source = row["source"]
            quote(source, row["excerpt"])
            require(_matching_token(row["excerpt"], row["value"]), "The quoted claim does not contain the asserted value.")
            metadata = "\n".join((opened(source).get("title", ""), opened_bindings[source]))
            require(all(_matching_token(metadata, row[field]) for field in ("subject", "field", "version", "authority")),
                    "Opened source does not bind the claimed subject, field, version and authority.")
            if "at" in row:
                mark(source, "the claim's native clock reading", row["clock"], row["at"])
            for target in row.get("affected", []):
                mark(source, "a claimed affected record", target)
        for row in request.get("precedence", []):
            quote(row["source"], row["excerpt"])
            require(_precedence_explicit(row["excerpt"], claims[row["higher"]], claims[row["lower"]]),
                    "Precedence text must state which named authority controls.")
    elif name == "inspect_retcon_impacts":
        correction = request["correction"]
        quote(correction["source"], correction["old"])
        for row in request["records"]:
            quote(row["source"], row["excerpt"])
            for target in row.get("depends_on", []):
                require(_matching_token(row["excerpt"], target), "The dependent record does not cite that dependency.")
        if "coverage" in request:
            coverage = request["coverage"]
            mark(coverage["source"], "bounded coverage membership", *coverage["record_ids"])
            require(re.search(r"\b(?:complete|entire|exhaustive|all)\b", opened_bindings[coverage["source"]].casefold()),
                    "Coverage requires a source that identifies the bounded collection as complete.")
    elif name == "inspect_adventure_itinerary":
        for leg in request["legs"]:
            mark(leg["source"], "the stop and its native clock", leg["lane"], leg["location"], *leg["clock"].values())
            for key, item in leg.get("facts", {}).items():
                mark(item["source"], "the route fact", key, item["value"])
            for review in leg.get("reviews", {}).values():
                quote(review["source"], review["quote"])
                quote(review["state_source"], review["state_evidence"])
            for gate in leg.get("gates", []):
                mark(gate["source"], "the adventure gate", gate["adventure"],
                     *[gate[key] for key in ("clock", "opens", "expires") if key in gate])
                if "at" in gate:
                    mark(gate["at_source"], "the leg's gate clock reading", gate["clock"], gate["at"])
                if "reveal" in gate:
                    reveal = gate["reveal"]
                    mark(reveal["source"], "the recorded reveal state", gate["adventure"], reveal["state"])
        reads = {}
        for url, packet in request.get("source_reads", {}).items():
            object_fields(packet, ("source",), ("text", "complete"))
            source = packet["source"]
            original = opened(source)
            require(_page_key(url) is not None and _page_key(url) == _page_key(sources[source]["url"])
                    and original.get("complete") is True and isinstance(original.get("text"), str),
                    "Use the opened page for each indexed governing source read.")
            require("text" not in packet or packet["text"] == original["text"],
                    "Governing source text must be identical to its opened original.")
            reads[url] = {"source": source, "text": original["text"], "complete": True}
        if reads:
            request = request | {"source_reads": reads}
    return request


def inspect_s076_authority_discrepancies(readbacks, source_urls):
    """Check the exact S076 opening XP and level using the historical four-source binding."""
    from .gm_inspection_historical import (
        S076_CONTEXT, _notion_excerpt, _one_row, _one_value, inspect_s076_historical_state,
    )

    historical = inspect_s076_historical_state(readbacks, source_urls)
    if historical["status"] != "partial":
        return historical
    try:
        card = _notion_excerpt(readbacks["resume_card"], source_urls["resume_card"])
        router = _notion_excerpt(readbacks["lane_router"], source_urls["lane_router"])
        position = _one_row(card, lambda line: line.startswith("Position.") and "Day 7 Hammer 1495 DR" in line,
                            "S076 Avernus card Position")
        wording = (r"R1 \(([^)]+)\) puts the Span on the surface after the Black Sluice, in the 1496 window, "
                   r"so a session dated before it, the Hell Day 7, Hammer 1495 main lane included, "
                   r"plays Arik at level (\d+) and ([\d,]+) XP\.")
        rule_row = _one_row(router, lambda line: re.search(wording, line), "owner R1 pre-Span scope ruling")
        directive = re.search(wording, rule_row)
        sheet = historical["state"]["sheet"]
        require(sheet["xp"]["value"] == int(directive[3].replace(",", ""))
                and sheet["level"]["value"] == int(directive[2]), "Owner R1 does not match the scoped sheet and lane")
        rules = {"xp": r"\b([\d,]+)\s+XP\b", "level": r"\bis Level\s+(\d+)\s*/\s*Monk"}
        card_revision = _one_row(card, lambda line: "Snapshot reconciled" in line and "Snapshot authority." in line,
                                 "Avernus card snapshot version")
        card_version = re.search(r"Snapshot reconciled ([^.]+) from", card_revision)
        require(card_version is not None, "The resume card does not identify its snapshot date")
        locators = {"resume_card": ("checkpoint", "Position · Day 7 Hammer 1495 DR"),
                    "sheet": ("sheet", sheet["xp"]["proof"][0]["locator"]),
                    "lane_router": ("ruling", "The Lanes · Span / ROC · owner R1 scope")}
        sources = {role: {"kind": kind, "url": source_urls[role], "locator": locator, "context": S076_CONTEXT}
                   for role, (kind, locator) in locators.items()}
        claims, precedence = [], []
        for field, pattern in rules.items():
            scope = {"subject": historical["actor"], "field": field, "clock": historical["clock"], "at": historical["day"],
                     "affected": ["S076 opening " + field, "S076 advancement reconciliation"]}
            old_value = _one_value(pattern, position)
            value = sheet[field]["value"]
            claims.extend([scope | {"id": "resume_" + field, "value": old_value, "excerpt": position,
                                    "authority": "Avernus resume card position summary", "version": card_version[1],
                                    "source": "resume_card"},
                           scope | {"id": "sheet_" + field, "value": value, "excerpt": sheet[field]["proof"][0]["excerpt"],
                                    "authority": "ratified character sheet for the pre-Span opening", "version": directive[1],
                                    "source": "sheet"},
                           scope | {"id": "R1_" + field, "value": value, "excerpt": directive[0],
                                    "authority": "owner ruling in the Campaign Lane Router", "version": "R1 · " + directive[1],
                                    "source": "lane_router"}])
            precedence.extend({"higher": identifier + field, "lower": "resume_" + field,
                               "source": "lane_router", "excerpt": directive[0]} for identifier in ("sheet_", "R1_"))
        request = {"context": S076_CONTEXT, "sources": sources, "claims": claims, "precedence": precedence}
        result = inspect_authority_discrepancies(request)
        if result["status"] == "invalid_request":
            return result | {"status": "source_required"}
        result.pop("receipt_sha256")
        summary = {"level": sheet["level"]["value"], "xp": sheet["xp"]["value"]}
        result.update(checkpoint=historical["checkpoint"], controlling_opening=summary,
                      opening_freeze=historical["freeze_proof"],
                      coverage="S076 opening level and XP only. Other claims require their original governing records.")
        return result | {"receipt_sha256": evidence_digest(result)}
    except ERRORS as exc:
        return {"status": "source_required", "reason": str(exc), **BOUNDARY}
