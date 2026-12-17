"""Inspect exact combat, Atlas and equipment evidence without participating in play."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

from .. import abilities, fused_round, initiative, kernel_bridge, roster, sensing, sheets, terrain
from .gm_paper_doll_view import render_paper_doll
from .gm_table_equipment import ACTIVE_STATES, ITEM_STATES, preflight_turn_budget, project_paper_doll
from .gm_table_evidence import evidence_digest, integer, object_fields, require, source_reference, text, validate_context


BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False,
            "writes_authorized": False}
RATIFIED = {"sheet", "ratified_sheet"}
STATE = {"checkpoint", "receipt", "played_record"}
RULE = {"rule", "ruling", "sheet", "engine_manifest"}
ITEM_RULE = RULE | {"item_rule", "artifact"}
ACCEPTED = {"ratified", "accepted"}
GEOMETRY = {"atlas", "map_revision", "checkpoint"}
MAX_ENTRIES = 256
_MISSING = object()


def _receipt(result):
    result = result | BOUNDARY
    return result | {"receipt_sha256": evidence_digest(result)}


def _invalid(error):
    return _receipt({"status": "invalid_request", "reason": str(error)})


def _context(request):
    context = validate_context(request["context"])
    sources = request["sources"]
    require(isinstance(sources, dict), "Supply scoped source references")
    return context, sources


def _proof(packet, context, sources, kinds):
    object_fields(packet, {"source", "record"})
    body = packet["record"]
    require(isinstance(body, dict), "A source binding requires its original record")
    ref = source_reference(sources, packet["source"], context, require_context=True)
    test_scope = context["universe"] in {"demo", "fixture", "test"}
    require(test_scope or not ref["url"].startswith("fixture:"), "Live evidence cannot use test fixtures")
    require(ref["kind"] in kinds or (ref["kind"] == "fixture" and test_scope), f"Wrong authority for {ref['id']}")
    digest = evidence_digest(body)
    require(sources[ref["id"]].get("sha256") == digest, f"Recorded value differs from {ref['id']}")
    return body, ref | {"sha256": digest}


def _unique_json(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "An original record cannot repeat field names")
    return obj


def _original_record(excerpt, digest):
    if not isinstance(excerpt, str):
        return False
    stripped = excerpt.strip()
    block = re.fullmatch(r"```(?:json)?\s*\n(.*)\n```", stripped, flags=re.I | re.S)
    if block:
        stripped = block[1]
    try:
        value = json.loads(stripped, object_pairs_hook=_unique_json)
        if isinstance(value, dict):
            if set(value) == {"source", "record"}:
                value = value["record"]
            if evidence_digest(value) == digest:
                return True
    except (TypeError, ValueError):
        pass
    sha = rf"(?:record[_ -]?sha256|evidence[_ -]?sha256|sha256)\s*[:=]\s*`?{digest}`?"
    return re.fullmatch(sha, stripped, flags=re.I) is not None


def attest_combat_inputs(name, inputs, opened_bindings):
    """Bind each typed record to an opened literal original JSON record or recorded digest."""
    holds = []
    sources = inputs.get("sources", {})
    seen = set()

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if set(value) == {"source", "record"} and isinstance(value["record"], dict):
                source = value["source"]
                if not isinstance(source, str):
                    holds.append({"source": None, "reason": "An evidence packet has no source ID"})
                    return
                digest = evidence_digest(value["record"])
                if (source, digest) not in seen:
                    seen.add((source, digest))
                    ref = sources.get(source, {})
                    if (not isinstance(ref, dict) or ref.get("sha256") != digest or
                            not _original_record(opened_bindings.get(source), digest)):
                        holds.append({"source": source, "reason": (
                            f"{name} needs the exact original typed record or its recorded canonical SHA-256")})
            for item in value.values():
                visit(item)

    for key, value in inputs.items():
        if key not in {"context", "sources"}:
            visit(value)
    return holds

def _rows(entries):
    require(isinstance(entries, list) and len(entries) <= MAX_ENTRIES, "Supply a bounded list of records")
    return entries


def _row_ids(entries):
    result = {}
    for row in _rows(entries):
        require(isinstance(row, dict) and text(row.get("id")) and row["id"] not in result,
                "Each record requires a distinct stable ID")
        result[row["id"]] = row
    return result


def _actor_record(packet, actor, context, sources, kinds):
    record, ref = _proof(packet, context, sources, kinds)
    require(text(record.get("revision")) and record.get("actor") == actor,
            f"{ref['id']} must identify the actor and exact revision")
    if kinds == RATIFIED:
        require(record.get("status") in ACCEPTED, "The sheet lacks acceptance or ratification")
    return record, ref


def _module_hash(*modules):
    return evidence_digest({module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest()
                            for module in modules})


def _projection_sources(context, *refs):
    projection = {ref["id"]: ref | {"context": context} for ref in refs}
    types = {"ratified_sheet": "sheet", "engine_manifest": "rule", "item_rule": "rule",
             "artifact": "rule", "conditions": "checkpoint", "inventory": "checkpoint",
             "loadout": "checkpoint"}
    for ref in projection.values():
        ref["kind"] = types.get(ref["kind"], ref["kind"])
    return projection


def _revision():
    from . import gm_table_equipment
    return _module_hash(abilities, sheets, gm_table_equipment, roster, sensing, terrain)


def _engine_eligibility(engine, engine_rule, compiled_rule, actor, budget):
    object_fields(engine, {"state", "target", "window", "lock", "moved"})
    require(isinstance(engine["state"], dict) and isinstance(engine["window"], dict) and
            all(type(engine[key]) is bool for key in ("lock", "moved")) and text(engine["target"]),
            "Engine eligibility needs the original state, target and window flags")
    probe = roster.Turn(deepcopy(engine["state"]))
    require(actor in probe.ids and engine["target"] in probe.ids, "Engine state does not include the actor and target")
    actor_index, target_index = map(probe.ids.index, (actor, engine["target"]))
    require((actor_index == probe.i) == budget["own_turn"], "Turn and engine state disagree on the acting window")
    require(probe.rules[actor_index].get(engine_rule) == compiled_rule,
            "The current encounter's compiled rule differs from the ratified binding")
    require(all(probe.u[actor_index]["left"].get(pool) == balance for pool, balance in budget["pools"].items()),
            "Turn and engine state disagree on an available pool")
    probe.window = deepcopy(engine["window"])
    probe.lock, probe.moved = engine["lock"], engine["moved"]
    probe.swift = budget["windows"]["swift"]

    def refuse_die(_sides):
        raise ValueError("Eligibility cannot generate dice")

    probe.die = refuse_die
    with probe.paired(actor_index, target_index):
        eligible = probe.eligible(actor_index, engine_rule)
    return eligible, None if eligible else probe.rejection


def _preflight(packet, actor, context, sources, action, binding, compiled, binding_ref):
    turn, turn_ref = _actor_record(packet, actor, context, sources, STATE)
    object_fields(turn, {"actor", "revision", "budget", "action"}, {"triggers", "ready", "engine"})
    require(isinstance(turn["action"], dict) and turn["action"].get("action") == action["text"] and
            turn["action"].get("ability") == action["trait"], "Turn evidence must bind the exact requested action")
    action_rule = binding["actions"][action["text"]]
    kind = action_rule.get("kind")
    compiled_rule = compiled["rules"][binding["engine_rule"]]
    expected_window = "full_round" if compiled_rule.get("full_round") else compiled_rule["time"]
    costs_agree = action_rule.get("pools", {}) == compiled_rule.get("cost", {})
    window_agrees = (kind not in {"main", "full_round", "swift"} or kind == expected_window)
    if not (costs_agree and window_agrees):
        return {"status": "held", "reason": "Turn-budget binding disagrees with compiled action timing or costs",
                "source": binding_ref}
    request = {"context": context, "actor": actor, "sources": _projection_sources(context, turn_ref, binding_ref),
               "budget": turn["budget"] | {"source": turn_ref["id"]},
               "abilities": {action["trait"]: action_rule | {"source": binding_ref["id"]}},
               "declaration": [turn["action"]]}
    for field in ("triggers", "ready"):
        if field in turn:
            request[field] = {key: row | {"source": turn_ref["id"]} for key, row in turn[field].items()}
    result = preflight_turn_budget(request)
    if result["status"] == "invalid_request":
        return {"status": "held", "reason": result["error"], "source": turn_ref}
    finding = result["steps"][0] | {"projected_receipt": result["receipt_sha256"], "turn_source": turn_ref}
    if finding["status"] == "blocked":
        return finding | {"budget_eligible": False}
    if "engine" not in turn:
        return finding | {"budget_eligible": True, "status": "held",
                          "reason": "The exact engine actor, target and encounter window are missing"}
    eligible, blocker = _engine_eligibility(turn["engine"], binding["engine_rule"], compiled_rule, actor, turn["budget"])
    return finding | {"budget_eligible": True, "status": "eligible" if eligible else "blocked", "reason": blocker}

def inspect_ability_bindings(request: dict) -> dict:
    """Recompile a ratified sheet and check exact trait bindings and current action eligibility.

    Supply actor, action {trait,text}, sheet and bindings. Each evidence packet is
    {source,record} with the original record's canonical SHA-256 on the cited source.
    Sheet record has actor, revision, status, portable compiler input and an ordered
    traits list of {id,name}. Binding record has revision, sheet_revision,
    engine_revision, traits keyed by ID with {engine_rule,actions}, and optional overlay.
    Actions are literal declaration text keyed to existing turn-budget rules.
    An optional turn packet supplies the fixed budget, action and trigger/Ready evidence.
    Its engine record pins state, target, window, lock and moved for full eligibility.
    """
    try:
        object_fields(request, {"context", "sources", "actor", "action", "sheet", "bindings"}, {"turn"})
        context, sources = _context(request)
        actor, action = request["actor"], request["action"]
        object_fields(action, {"trait", "text"})
        require(text(actor) and text(action["trait"]) and text(action["text"]),
                "Name the actor, stable trait ID and literal action")
        sheet, sheet_ref = _actor_record(request["sheet"], actor, context, sources, RATIFIED)
        object_fields(sheet, {"actor", "revision", "status", "portable", "traits"})
        traits = _row_ids(sheet["traits"])
        for trait in traits.values():
            object_fields(trait, {"id", "name"})
            require(text(trait["name"]), "Each trait needs its ratified name")
        current = _revision()
        binding_packet = request["bindings"]
        bound, binding_ref = {}, None
        if binding_packet is not None:
            bound, binding_ref = _proof(binding_packet, context, sources, RULE)
            object_fields(bound, {"revision", "sheet_revision", "engine_revision", "traits"}, {"overlay"})
            require(text(bound["revision"]) and text(bound["engine_revision"]) and
                    bound["sheet_revision"] == sheet["revision"], "Ability bindings must pin this exact sheet revision")
            require(isinstance(bound["traits"], dict) and bound["traits"].keys() <= traits.keys(),
                    "Bind only traits listed on the ratified sheet")
            for row in bound["traits"].values():
                object_fields(row, {"engine_rule", "actions"})
                require(text(row["engine_rule"]) and isinstance(row["actions"], dict) and
                        all(text(key) and isinstance(value, dict) for key, value in row["actions"].items()),
                        "Each binding needs an engine rule and literal, typed action rules")
        compiled = abilities.validate(sheets.compile_sheet(deepcopy(sheet["portable"]), deepcopy(bound.get("overlay"))))
        reports = []
        for identifier, row in traits.items():
            binding = bound.get("traits", {}).get(identifier)
            rule = compiled["rules"].get(binding["engine_rule"]) if binding else None
            report = row | {"translated": rule is not None,
                            "executable": bool(rule is not None and compiled["ready"] and
                                               bound["engine_revision"] == current),
                            "supported_by_current_engine": bool(rule is not None and bound["engine_revision"] == current),
                            "eligible": None, "sheet_source": sheet_ref,
                            "binding_source": binding_ref if binding else None}
            if binding:
                report["engine_rule"] = binding["engine_rule"]
            if identifier == action["trait"]:
                if not binding:
                    gap = "Exact trait-to-engine binding is missing"
                elif not report["translated"]:
                    gap = "The current compiler did not produce the bound engine rule"
                elif not report["supported_by_current_engine"]:
                    gap = "Binding was ratified against a different engine revision"
                elif not report["executable"]:
                    gap = "The ratified sheet does not compile without errors"
                elif action["text"] not in binding["actions"]:
                    gap = "No compiled ability binding covers this literal action"
                elif request.get("turn") is None:
                    gap = "The exact turn windows, pools and relevant triggers have not been read"
                else:
                    result = _preflight(request["turn"], actor, context, sources, action,
                                        binding, compiled, binding_ref)
                    report["eligibility"] = result
                    report["eligible"] = (result["status"] == "eligible") if result["status"] != "held" else None
                    gap = result.get("reason")
                report["gap"] = gap
            reports.append(report)
        selected = next((row for row in reports if row["id"] == action["trait"]), None)
        return _receipt({"status": "verified" if selected and selected["eligible"] is True else
                         "blocked" if selected and selected["eligible"] is False else "evidence_required",
                         "context": context, "actor": actor, "action": action, "traits": reports,
                         "first_gap": selected.get("gap") if selected else "Trait is absent from the ratified sheet",
                         "compiler_errors": compiled["errors"], "engine_revision": current,
                         "bound_engine_revision": bound.get("engine_revision"),
                         "sheet": sheet_ref, "bindings": binding_ref})
    except (KeyError, TypeError, ValueError, OSError, AttributeError, OverflowError) as error:
        return _invalid(error)


def _tape(value):
    require(isinstance(value, list) and len(value) <= 4096, "Supply a bounded retained dice tape")
    for die in value:
        require(isinstance(die, list) and len(die) == 2 and integer(die[0], 1) and
                integer(die[1], 1) and die[1] <= die[0] < 2**64, "Every die needs its retained sides and face")
    return value


def _replay(record, step):
    state = deepcopy(record["state"])
    state["tape"], state["cursor"] = deepcopy(record["dice"]), record["cursor"]
    turns = []
    for turn in record["turns"]:
        cursor = state["cursor"]
        try:
            state, log = step(state, deepcopy(turn["plan"]))
        except ValueError as error:
            # Tape and input-shape errors are failed evidence, rather than a ruling.
            if str(error).startswith(("retained die", "retained dice", "invalid cursor")):
                raise
            turns.append({"id": turn["id"], "kind": "refused", "reason": str(error),
                          "cursor_before": cursor, "cursor_after": state["cursor"], "dice": [], "events": [],
                          "log_sha256": None, "state_sha256": evidence_digest(state)})
            continue
        turns.append({"id": turn["id"], "kind": "accepted", "cursor_before": cursor,
                      "cursor_after": state["cursor"], "dice": log["dice"], "events": log["events"],
                      "log_sha256": evidence_digest(log), "state_sha256": evidence_digest(state)})
    require(state["cursor"] == len(record["dice"]), f"Retained dice remain after the last ledger turn at {state['cursor']}")
    return turns


def _check_replay_rows(turns, ledger):
    require(len(_rows(turns)) == len(ledger["turns"]), "Engine capture must include every ledger turn")
    cursor = ledger["cursor"]
    for turn, expected in zip(turns, ledger["turns"], strict=True):
        object_fields(turn, {"id", "kind", "cursor_before", "cursor_after", "dice", "events",
                             "log_sha256", "state_sha256"}, {"reason"})
        end = turn["cursor_after"]
        require(turn["id"] == expected["id"] and turn["kind"] in {"accepted", "refused"} and
                integer(turn["cursor_before"]) and turn["cursor_before"] == cursor and
                integer(end, cursor) and end <= len(ledger["dice"]) and
                _tape(turn["dice"]) == ledger["dice"][cursor:end],
                "Engine capture diverges from the pinned ledger turn or retained dice")
        _rows(turn["events"])
        require(_hash(turn["state_sha256"]), "Each replay turn requires its final state hash")
        if turn["kind"] == "refused":
            require(end == cursor and turn["events"] == [] and turn["log_sha256"] is None and
                    text(turn.get("reason")), "A refused declaration must leave the cursor and event list alone")
        else:
            require(_hash(turn["log_sha256"]) and "reason" not in turn,
                    "An accepted turn requires its original log hash")
        cursor = end
    require(cursor == len(ledger["dice"]), "Engine capture did not use the full pinned dice span")


def _hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _difference(left, right, path=()):
    if type(left) != type(right):
        return path, left, right
    if isinstance(left, dict):
        for key in dict.fromkeys([*left, *right]):
            if key not in left or key not in right:
                return path + (key,), left.get(key, _MISSING), right.get(key, _MISSING)
            result = _difference(left[key], right[key], path + (key,))
            if result is not None:
                return result
    elif isinstance(left, list):
        for index, (a, b) in enumerate(zip(left, right)):
            result = _difference(a, b, path + (index,))
            if result is not None:
                return result
        if len(left) != len(right):
            index = min(len(left), len(right))
            return path + (index,), next(iter(left[index:]), _MISSING), next(iter(right[index:]), _MISSING)
    elif left != right:
        return path, left, right
    return None


def compare_combat_parity(request: dict) -> dict:
    """Replay one original ledger on the Python and Rust turn engines with the same retained dice.

    Ledger is {source,record} with id, revision, initial state, cursor, dice and
    ordered turns with stable id and exact plan. A turn can cite an exact ruling.
    Optional traces is keyed by python/rust and links original receipt records
    with engine, revision, ledger_sha256 and normalized turns. If a kernel
    cannot execute, a sealed trace is compared as a capture and identified as
    such. No RNG, campaign writes or time advancement occurs.
    """
    try:
        object_fields(request, {"context", "sources", "ledger", "traces"})
        context, sources = _context(request)
        ledger, ledger_ref = _proof(request["ledger"], context, sources, STATE | {"combat_ledger"})
        object_fields(ledger, {"id", "revision", "state", "cursor", "dice", "turns"})
        require(ledger["id"] == context["id"] and text(ledger["revision"]) and
                isinstance(ledger["state"], dict) and integer(ledger["cursor"]) and
                ledger["cursor"] <= len(_tape(ledger["dice"])) and _row_ids(ledger["turns"]),
                "Replay needs the exact checkpoint, an initial cursor and ordered ledger turns")
        initial = ledger["state"]
        require(initial.get("tape", ledger["dice"]) == ledger["dice"] and
                initial.get("cursor", ledger["cursor"]) == ledger["cursor"],
                "Original ledger state and recorded dice tape disagree")
        rulings = {}
        for turn in ledger["turns"]:
            object_fields(turn, {"id", "plan"}, {"ruling"})
            require(isinstance(turn["plan"], dict), "Each turn requires its original plan")
            if "ruling" in turn:
                _, rulings[turn["id"]] = _proof(turn["ruling"], context, sources, RULE)
        supplied = request["traces"]
        require(isinstance(supplied, dict) and supplied.keys() <= {"python", "rust"},
                "Use traces keyed by python or rust")
        all_turns, receipts = {}, {}
        for engine, packet in supplied.items():
            capture, ref = _proof(packet, context, sources, {"receipt", "combat_trace"})
            object_fields(capture, {"engine", "revision", "ledger_sha256", "turns"})
            require(capture["engine"] == engine and text(capture["revision"]) and
                    capture["ledger_sha256"] == ledger_ref["sha256"],
                    "Capture must pin its engine revision and this exact ledger")
            _check_replay_rows(capture["turns"], ledger)
            all_turns[engine] = capture["turns"]
            receipts[engine] = {"mode": "sealed_capture", "engine_revision": capture["revision"], "source": ref}
        failures = {}
        for engine in ("python", "rust"):
            if engine in all_turns:
                continue
            try:
                if engine == "python":
                    revision = _module_hash(roster, abilities, kernel_bridge, sheets, fused_round, initiative, sensing, terrain)
                    observed = _replay(ledger, roster.step)
                else:
                    executable = kernel_bridge.executable()
                    revision = sha256(executable.read_bytes()).hexdigest()
                    with kernel_bridge.native(executable, "replay"):
                        observed = _replay(ledger, kernel_bridge.turn)
                _check_replay_rows(observed, ledger)
                all_turns[engine] = observed
                receipts[engine] = {"mode": "executed_with_retained_dice", "engine_revision": revision}
            except (kernel_bridge.KernelMissing, kernel_bridge.Unsupported, RuntimeError, OSError,
                    KeyError, TypeError, ValueError, AttributeError) as error:
                failures[engine] = ("Installed Rust combat kernel unavailable" if
                                    isinstance(error, kernel_bridge.KernelMissing) else str(error))
        result = {"context": context, "ledger": ledger_ref, "engine_receipts": receipts,
                  "engine_holds": failures, "turn_count": len(ledger["turns"]),
                  "initial_cursor": ledger["cursor"], "retained_faces": len(ledger["dice"]) - ledger["cursor"]}
        if failures:
            return _receipt(result | {"status": "evidence_required", "first_divergence": None})
        # Compare original event order first; identify costs and injuries by their
        # actual engine event payload before falling back to cursor or state hashes.
        fields = ("kind", "events", "reason", "dice", "cursor_before", "cursor_after",
                  "log_sha256", "state_sha256")
        for a, b in zip(all_turns["python"], all_turns["rust"], strict=True):
            for field in fields:
                left, right = a.get(field), b.get(field)
                found = _difference(left, right, (field,))
                if found is not None:
                    path, python, rust = found
                    return _receipt(result | {"status": "diverged", "first_divergence": {
                        "turn_id": a["id"], "path": list(path),
                        "python": python if python is not _MISSING else None,
                        "rust": rust if rust is not _MISSING else None,
                        "python_present": python is not _MISSING, "rust_present": rust is not _MISSING,
                        "python_cursor": a["cursor_before"], "rust_cursor": b["cursor_before"],
                        "ruling": rulings.get(a["id"])}})
        return _receipt(result | {"status": "matched", "first_divergence": None})
    except (KeyError, TypeError, ValueError, OSError, AttributeError, OverflowError) as error:
        return _invalid(error)


def _atlas_basis(check, atlas):
    return tuple(check[key] for key in ("map_id", "revision", "frame", "unit")) == tuple(
        atlas[key] for key in ("id", "revision", "frame", "unit"))


def _atlas_distance(check, atlas):
    positions = atlas.get("positions", {})
    require(isinstance(positions, dict), "Supply positions keyed by stable point ID")
    start, end = (positions.get(check[key]) for key in ("from", "to"))
    if start is None or end is None:
        return None
    start, end = terrain.point(start), terrain.point(end)
    return start, end, sum((a - b) ** 2 for a, b in zip(start, end, strict=True))


def _atlas_travel(check, atlas):
    legs = check.get("legs")
    if not isinstance(legs, list) or not legs:
        return {"status": "evidence_required", "first_gap": "Specify the ordered recorded travel link IDs"}
    require(len(legs) <= MAX_ENTRIES and all(text(key) for key in legs), "Use a bounded list of travel link IDs")
    by_id = _row_ids(atlas.get("links", []))
    origin, total, distances = check["from"], 0, []
    for identifier in legs:
        leg = by_id.get(identifier)
        if leg is None:
            return {"status": "evidence_required", "first_gap": f"Missing Atlas travel link {identifier}"}
        object_fields(leg, {"id", "from", "to", "distance", "status"})
        require(text(leg["from"]) and text(leg["to"]) and leg["status"] in {"open", "closed", "unknown"} and
                (leg["distance"] is None or integer(leg["distance"])), "Travel links need exact endpoints and recorded status")
        require(leg["from"] == origin, "Travel links are not ordered in the recorded direction")
        if leg["status"] != "open" or leg["distance"] is None:
            return {"status": "blocked" if leg["status"] == "closed" else "evidence_required",
                    "first_gap": f"Travel link {identifier} is {leg['status']}" if leg["status"] != "open" else
                    f"Travel link {identifier} has no distance", "confirmed_legs": distances}
        total += leg["distance"]
        origin = leg["to"]
        distances.append(leg)
    require(origin == check["to"], "Travel links do not end at the requested point")
    return {"status": "verified", "route_legs": distances, "distance": total}


def _atlas_visibility(check, atlas, sources, context):
    distance = _atlas_distance(check, atlas)
    if distance is None:
        return {"status": "evidence_required", "first_gap": "No exact positions for both endpoints on this map revision"}
    start, end, squared = distance
    response = {"distance_squared": squared}
    if "limit" in check:
        require(integer(check["limit"]), "Supply an exact nonnegative range in this map unit")
        response["range_limit"] = check["limit"]
        response["within_range"] = squared <= check["limit"] ** 2
    if check["operation"] == "range":
        return response | {"status": "verified"}
    obstructions = atlas.get("obstructions")
    if obstructions is None:
        return response | {"status": "evidence_required", "first_gap": "Occlusion coverage for this map revision is missing"}
    object_fields(obstructions, {"complete", "zones"})
    require(type(obstructions["complete"]) is bool, "Indicate whether obstruction coverage is complete")
    zones = _rows(obstructions["zones"])
    terrain.validate(zones)
    require(not any({"start", "end", "effects", "owner"} & row.keys() for row in zones),
            "Atlas obstructions must be the fixed geometry of this checkpoint")
    blockers = {"solid", "opaque"}
    blocked = not terrain.clear(zones, start, end, blockers)
    if blocked:
        response["geometric_line_of_sight"] = False
        response["obstruction_indices"] = [i for i, zone in enumerate(zones)
                                          if blockers.intersection(zone["tags"]) and terrain.interval(start, end, zone)]
    elif not obstructions["complete"]:
        return response | {"status": "evidence_required", "first_gap": "Occlusion coverage is incomplete"}
    else:
        response["geometric_line_of_sight"] = True
    if check["operation"] == "visibility":
        return response | {"status": "verified", "visibility_type": "geometric_line_of_sight"}
    response["witness_geometrically_possible"] = (
        response["geometric_line_of_sight"] and response["within_range"]
        if "within_range" in response else False if blocked else None
    )
    if check.get("witness") is None:
        return response | {"status": "evidence_required", "observed": None,
                           "first_gap": "An exact witness record is required to establish what was perceived"}
    witness, ref = _proof(check["witness"], context, sources, STATE | {"witness"})
    object_fields(witness, {"id", "map_id", "revision", "frame", "unit", "from", "to", "observed"})
    require(_atlas_basis(witness, atlas) and text(witness["id"]) and
            (witness["from"], witness["to"]) == (check["from"], check["to"]) and
            type(witness["observed"]) is bool, "Witness record must identify the same map revision and endpoints")
    status = "conflict" if witness["observed"] and not response["geometric_line_of_sight"] else "verified"
    return response | {"status": status, "observed": witness["observed"], "witness_source": ref}


def inspect_atlas_geometry(request: dict) -> dict:
    """Bind travel, range, geometric visibility or witness evidence to the exact Atlas revision.

    Atlas is a {source,record} packet with id, revision, frame, unit and any exact
    positions ([x,y,z] in that unit), ordered travel link definitions or fixed
    obstruction zones. Check selects operation, map_id, revision, frame, unit,
    from and to. Travel needs the ordered leg IDs. Range and witness may include
    an exact range limit; witness can also bind its own original receipt.
    """
    try:
        object_fields(request, {"context", "sources", "atlas", "check"})
        context, sources = _context(request)
        atlas, ref = _proof(request["atlas"], context, sources, GEOMETRY)
        object_fields(atlas, {"id", "revision", "frame", "unit"}, {"positions", "links", "obstructions"})
        require(all(text(atlas[key]) for key in ("id", "revision", "frame", "unit")),
                "Exact Atlas map, revision, coordinate frame and unit are required")
        check = request["check"]
        object_fields(check, {"operation", "map_id", "revision", "frame", "unit", "from", "to"},
                      {"legs", "limit", "witness"})
        require(all(text(check[key]) for key in ("map_id", "revision", "frame", "unit", "from", "to")) and
                check["operation"] in {"travel", "range", "visibility", "witness"}, "Use a supported, exact map check")
        result = {"context": context, "source": ref, "operation": check["operation"],
                  "map": {key: atlas[key] for key in ("id", "revision", "frame", "unit")},
                  "from": check["from"], "to": check["to"]}
        if not _atlas_basis(check, atlas):
            return _receipt(result | {"status": "evidence_required",
                                      "first_gap": "The opened map does not match the requested revision, frame and unit"})
        if check["operation"] == "travel":
            result |= _atlas_travel(check, atlas)
        else:
            result |= _atlas_visibility(check, atlas, sources, context)
        return _receipt(result)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
        return _invalid(error)


def _loadout_items(actor, inventory, loadout, context, sources, inventory_ref, loadout_ref):
    carried = _row_ids(inventory["items"])
    present = _row_ids(loadout["items"])
    items, joins, conflicts, rule_refs, holds = [], {}, [], [], []
    for identifier in dict.fromkeys([*carried, *present]):
        stored = carried.get(identifier)
        worn = present.get(identifier)
        section = {"inventory": inventory_ref if stored else None,
                   "loadout": loadout_ref if worn else None, "rules": None}
        if stored:
            object_fields(stored, {"id", "name", "state"}, {"holder", "rules"})
            require(text(stored["name"]) and stored["state"] in {"present", "absent", "unknown"} and
                    ("holder" not in stored or text(stored["holder"])), "Inventory entries need an exact name and presence")
        if worn:
            object_fields(worn, {"id", "state"}, {"slot", "layer", "limbs", "coverage", "durability"})
            require(worn["state"] in ITEM_STATES, "Loadout uses an unsupported equipment state")
        state = worn["state"] if worn else "unknown"
        if stored is None or worn is None:
            holds.append(f"Inventory or checkpoint loadout is missing {identifier}")
            state = "unknown"
        elif stored["state"] == "unknown":
            holds.append(f"Inventory presence is unverified for {identifier}")
            state = "unknown"
        elif state in ACTIVE_STATES | {"carried", "stowed"} and (
                stored["state"] == "absent" or stored.get("holder", actor) != actor):
            conflicts.append({"id": identifier, "inventory_state": stored["state"],
                              "inventory_holder": stored.get("holder"), "loadout_state": state,
                              "inventory_source": inventory_ref, "loadout_source": loadout_ref})
            state = "unknown"
        item = (worn or {}) | {"id": identifier, "name": (stored or {}).get("name", identifier),
                               "state": state, "source": loadout_ref["id"] if worn else inventory_ref["id"]}
        if stored and stored.get("rules") is not None:
            rules, rule_ref = _proof(stored["rules"], context, sources, ITEM_RULE)
            object_fields(rules, {"item", "revision", "status", "effects"})
            require(rules["item"] == identifier and text(rules["revision"]) and rules["status"] in ACCEPTED,
                    "Equipment rules must ratify the exact item")
            item["effects"] = [effect | {"source": rule_ref["id"]} for effect in _rows(rules["effects"])]
            rule_refs.append(rule_ref)
            section["rules"] = rule_ref
        elif state in ACTIVE_STATES:
            holds.append(f"Ratified mechanical effects for {identifier} are missing")
        joins[identifier] = section
        items.append(item)
    return items, joins, conflicts, rule_refs, holds


def inspect_live_loadout(request: dict) -> dict:
    """Project a paper doll from the exact ratified sheet, inventory, loadout and conditions.

    Evidence packets are {source,record}, with actor and revision in each record.
    The ratified sheet can hold base intrinsic defenses and set rules. Inventory
    supplies complete and items [{id,name,state,holder?,rules?}], where state is
    present, absent or unknown. Loadout and conditions supply complete and their
    actual checkpoint items. Item and condition rules can cite their own exact
    ratified packets. Enable render to return the existing paper-doll HTML view.
    """
    try:
        object_fields(request, {"context", "sources", "actor", "sheet", "inventory", "loadout", "conditions"},
                      {"render"})
        context, sources = _context(request)
        actor = request["actor"]
        require(text(actor) and type(request.get("render", False)) is bool,
                "Specify the exact actor and a Boolean render option")
        sheet, sheet_ref = _actor_record(request["sheet"], actor, context, sources, RATIFIED)
        object_fields(sheet, {"actor", "revision", "status"}, {"base", "sets"})
        inventory, inventory_ref = _actor_record(request["inventory"], actor, context, sources, STATE | {"inventory"})
        loadout, loadout_ref = _actor_record(request["loadout"], actor, context, sources, STATE | {"loadout"})
        conditions, conditions_ref = _actor_record(request["conditions"], actor, context, sources, STATE | {"conditions"})
        holds = []
        for label, record in (("inventory", inventory), ("loadout", loadout), ("conditions", conditions)):
            object_fields(record, {"actor", "revision", "complete", "items"})
            require(type(record["complete"]) is bool, f"Scope coverage is required for {label}")
            if not record["complete"]:
                holds.append(f"Recorded {label} are incomplete")
        items, joins, conflicts, rule_refs, inventory_holds = _loadout_items(
            actor, inventory, loadout, context, sources, inventory_ref, loadout_ref)
        holds.extend(inventory_holds)
        base = sheet.get("base")
        if base is not None:
            object_fields(base, set(), {"ac_35e", "intrinsic_dr"})
            require(bool(base), "Specify an actual ratified intrinsic value")
            base = base | {"source": sheet_ref["id"]}
        else:
            holds.append("Ratified intrinsic defenses are missing")
        sets = {name: rule | {"source": sheet_ref["id"]} for name, rule in sheet.get("sets", {}).items()}
        condition_rows, condition_proofs = [], {}
        for row in _row_ids(conditions["items"]).values():
            object_fields(row, {"id", "kind", "state"}, {"name", "rules", "coverage"})
            value = {key: field for key, field in row.items() if key != "rules"}
            value["source"] = conditions_ref["id"]
            if row.get("rules") is not None:
                rules, rule_ref = _proof(row["rules"], context, sources, ITEM_RULE)
                object_fields(rules, {"condition", "status", "revision", "effects"})
                require(rules["condition"] == row["id"] and text(rules["revision"]) and
                        rules["status"] in ACCEPTED, "Condition rules must identify the ratified condition")
                value["effects"] = [effect | {"source": rule_ref["id"]} for effect in _rows(rules["effects"])]
                rule_refs.append(rule_ref)
                condition_proofs[row["id"]] = rule_ref
            elif row["state"] == "active":
                holds.append(f"Ratified mechanical effects for condition {row['id']} are missing")
            condition_rows.append(value)
        projected_sources = _projection_sources(context, sheet_ref, loadout_ref, inventory_ref,
                                                conditions_ref, *rule_refs)
        preview = project_paper_doll({"context": context, "actor": actor, "sources": projected_sources,
                                      "items": items, "base": base, "sets": sets, "conditions": condition_rows})
        require(preview["status"] != "invalid_request", preview.get("error", "Invalid paper-doll input"))
        issues = list(dict.fromkeys([*preview["unknowns"], *holds]))
        if issues or conflicts:
            preview["status"] = "ruling_required"
            preview["unknowns"] = issues + [f"Conflicting inventory and loadout for {row['id']}" for row in conflicts]
            # Keep known individual effects visible without presenting an incomplete
            # aggregate as the actor's exact defense.
            if preview["protection"]:
                protection = preview["protection"]
                if "ac_35e" in protection:
                    protection["ac_35e"] = None
                protection["localized_dr"] = dict.fromkeys(protection["localized_dr"])
            preview = {key: value for key, value in preview.items() if key != "receipt_sha256"}
            preview["receipt_sha256"] = evidence_digest(preview)
        result = {"status": "verified" if preview["status"] == "projected" else "evidence_required",
                  "context": context, "actor": actor, "paper_doll": preview, "item_source_bindings": joins,
                  "condition_rule_bindings": condition_proofs, "conflicts": conflicts,
                  "record_sources": {"sheet": sheet_ref, "inventory": inventory_ref,
                                     "loadout": loadout_ref, "conditions": conditions_ref}}
        if request.get("render"):
            result["html"] = render_paper_doll(preview)
        return _receipt(result)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
        return _invalid(error)
