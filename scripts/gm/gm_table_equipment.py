"""Read-only projections of equipment and declared turn payments."""

from collections import defaultdict
from ..abilities import action_window_blocker, pay_action, spend_window
from .gm_table_agency import gate_player_declaration
from .gm_table_evidence import evidence_digest, source_reference, validate_context


STATE_SOURCES = {"checkpoint", "receipt", "played_record", "sheet", "fixture"}
RULE_SOURCES = {"rule", "ruling", "sheet", "fixture"}
ACTIVE_STATES = {"worn", "held", "equipped", "integrated"}
ITEM_STATES = ACTIVE_STATES | {"carried", "stowed", "assigned", "routed", "dropped", "absent", "unknown"}
SYSTEMS = {"3.5e", "gurps", "hybrid"}
ACTION_KINDS = {"main", "move", "full_round", "swift", "immediate", "reaction", "free", "ready", "ready_release"}


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 600


def _map(value):
    if not isinstance(value, dict):
        raise ValueError("Expected an object")
    return value


def _list(value):
    if not isinstance(value, list) or len(value) > 256:
        raise ValueError("Expected a list with at most 256 entries")
    return value


def _names(value):
    values = _list(value)
    if not all(_text(entry) for entry in values) or len(set(values)) != len(values):
        raise ValueError("Expected unique named entries")
    return values


def _integer(value, minimum=0, maximum=10**6):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Expected a bounded integer")
    return value


def _boolean(value):
    if type(value) is not bool:
        raise ValueError("Expected an explicit boolean")
    return value


def _packet(request):
    _map(request)
    context = validate_context(request["context"])
    actor = request["actor"]
    if not _text(actor):
        raise ValueError("Specify the actor")
    return context, actor, _map(request["sources"])


def _source(sources, key, context, kinds, *, checkpoint=False):
    source = source_reference(sources, key, context, require_context=checkpoint)
    if source["kind"] not in kinds:
        raise ValueError(f"Missing typed evidence for {key}")
    return source


def _invalid(exc):
    return {"status": "invalid_request", "writes": 0, "error": str(exc)}


def _projection(items, context, sources, *, sets, base, mode, conditions):
    seen = set()
    occupancy = defaultdict(list)
    hands = {}
    effects = defaultdict(list)
    known_inactive = {}
    questions = []
    projected = []
    used_sources = set()
    integrity_required = {
        member for raw in _map(sets).values() if _map(raw).get("durability_required") is True
        for member in _names(raw["members"])
    }
    for raw in _list(items):
        item = _map(raw)
        identifier, name, state, source = (item[key] for key in ("id", "name", "state", "source"))
        if not _text(identifier) or identifier in seen or not _text(name) or state not in ITEM_STATES:
            raise ValueError("Each item needs a unique ID, name and supported equipment state")
        seen.add(identifier)
        state_source = _source(sources, source, context, STATE_SOURCES, checkpoint=True)
        if mode == "checkpoint" and state_source["kind"] == "sheet":
            raise ValueError("A profile sheet cannot establish what is equipped at a played checkpoint")
        used_sources.add(source)
        slot = item.get("slot")
        layer = item.get("layer")
        if any(value is not None and not _text(value) for value in (slot, layer)):
            raise ValueError("Supply a named slot and layer when attested")
        limbs = _names(item.get("limbs", []))
        coverage = _names(item.get("coverage", []))
        durability = item.get("durability")
        if durability is not None:
            durability = _integer(durability)
        unknown_integrity = state in ACTIVE_STATES and identifier in integrity_required and durability is None
        active = state in ACTIVE_STATES and durability != 0 and not unknown_integrity
        if unknown_integrity:
            questions.append(f"Unverified integrity of {identifier}")
        if state == "unknown":
            questions.append(f"Unknown equipment state for {identifier}")
        projected.append({"id": identifier, "name": name, "state": state, "source": source,
                          "slot": slot, "layer": layer, "limbs": limbs, "coverage": coverage,
                          "durability": durability, "applies": active})
        if state in ACTIVE_STATES:
            if slot:
                occupancy[slot].append((layer, identifier))
            else:
                questions.append(f"Unspecified occupied slot for {identifier}")
            for limb in limbs:
                if limb in hands:
                    questions.append(f"Conflicting occupiers of {limb}")
                else:
                    hands[limb] = identifier
        activity = "active" if active else "unknown" if (
            unknown_integrity or state in {"unknown", "assigned", "routed"}
        ) else "inactive"
        _collect_effects(item.get("effects", []), activity, identifier, coverage, effects,
                         known_inactive, context, sources, used_sources)
    condition_states = _project_conditions(conditions, effects, known_inactive, questions,
                                           context, sources, used_sources)
    conflicted_items = set()
    for slot, entries in occupancy.items():
        layers = [layer for layer, _ in entries]
        if len(entries) > 1 and (None in layers or len(layers) != len(set(layers))):
            questions.append(f"Overlapping or unverified layers in slot {slot}")
            conflicted_items.update(identifier for _, identifier in entries)
    for limb in hands:
        users = [item["id"] for item in projected if item["state"] in ACTIVE_STATES and limb in item["limbs"]]
        if len(users) > 1:
            conflicted_items.update(users)
    set_states = _project_sets(sets, projected, effects, conflicted_items, questions, context, sources, used_sources)
    totals = []
    for (system, target, bonus_type, region, against), entries in (known_inactive | effects).items():
        combinations = {entry["combine"] for entry in entries}
        if all(entry.get("inactive") for entry in entries):
            amount = 0
        elif len(combinations) != 1 or any(
            entry["amount"] is None or entry["item"] in conflicted_items for entry in entries
        ):
            amount = None
        else:
            amounts = [entry["amount"] for entry in entries]
            rule = next(iter(combinations))
            amount = {"sum": sum, "highest": max, "lowest": min}.get(rule, lambda xs: xs[0] if len(xs) == 1 else None)(amounts)
        if amount is None:
            questions.append(f"Unresolved {system} {target} {bonus_type} contribution")
        totals.append({"system": system, "target": target, "type": bonus_type, "region": region,
                       "against": against, "amount": amount, "contributions": entries})
    protection = _protection(base, totals, context, sources, used_sources)
    forms = [condition for condition in condition_states
             if condition["kind"] == "form" and condition["state"] == "active"]
    if len(forms) > 1:
        questions.append("Multiple active forms are claimed")
    return {"items": projected, "sets": set_states, "protection": protection,
            "conditions": condition_states, "active_form": forms[0] if len(forms) == 1 else None,
            "occupied_slots": {slot: [identifier for _, identifier in entries] for slot, entries in occupancy.items()},
            "occupied_limbs": {limb: identifier for limb, identifier in hands.items() if identifier not in conflicted_items},
            "typed_effects": totals, "unknowns": questions,
            "sources": {key: sources[key] for key in sorted(used_sources)}}


def _collect_effects(values, activity, item, coverage, effects, inactive, context, sources,
                     used_sources, *, condition=None):
    for value in _list(values):
        effect = _map(value)
        source = effect["source"]
        _source(sources, source, context, RULE_SOURCES)
        used_sources.add(source)
        system, target, kind, rule = (effect[key] for key in ("system", "target", "type", "combine"))
        if (system not in SYSTEMS or not _text(target) or not _text(kind)
                or rule not in {"sum", "highest", "lowest", "exclusive"}):
            raise ValueError("Each effect needs an explicit supported stacking rule, system, type and target")
        amount = _integer(effect["amount"], -1000, 1000)
        regions = _names(effect.get("regions", []))
        against = effect.get("against")
        if against is not None and not _text(against):
            raise ValueError("Damage type must be explicit when present")
        if regions and (target != "dr" or not set(regions) <= set(coverage)):
            raise ValueError("Localized DR needs an explicit covered region")
        for region in regions or [None]:
            key = (system, target, kind, region, against)
            contributor = {"amount": amount, "combine": rule, "item": item, "source": source}
            if condition is not None:
                contributor["condition"] = condition
            if activity == "inactive":
                inactive.setdefault(key, []).append(contributor | {"amount": 0, "inactive": True})
                continue
            if activity == "unknown":
                continue
            if any(entry["item"] == item and entry.get("condition") == condition for entry in effects[key]):
                raise ValueError(f"Duplicate effect against {target} from {item or condition}")
            effects[key].append(contributor)


def _project_conditions(conditions, effects, inactive, questions, context, sources, used_sources):
    result, seen, pending = [], set(), []
    for raw in _list(conditions):
        condition = _map(raw)
        identifier, kind, state, source = (condition[key] for key in ("id", "kind", "state", "source"))
        if (not _text(identifier) or identifier in seen or kind not in {"condition", "form"}
                or state not in {"active", "inactive", "unknown"}):
            raise ValueError("Condition needs a unique ID, kind and sourced state")
        seen.add(identifier)
        used_sources.add(source)
        _source(sources, source, context, STATE_SOURCES, checkpoint=True)
        name = condition.get("name", identifier)
        if not _text(name):
            raise ValueError("Condition or form name must be text")
        result.append({"id": identifier, "name": name, "kind": kind, "state": state, "source": source})
        if state == "unknown":
            questions.append(f"Unverified condition or form {identifier}")
        pending.append((condition, identifier, kind, state))
    forms = sum(kind == "form" and state == "active" for _, _, kind, state in pending)
    for condition, identifier, kind, state in pending:
        activity = "unknown" if kind == "form" and state == "active" and forms > 1 else state
        _collect_effects(condition.get("effects", []), activity, None, _names(condition.get("coverage", [])),
                         effects, inactive, context, sources, used_sources, condition=identifier)
    return result


def _project_sets(sets, items, effects, conflicts, questions, context, sources, used_sources):
    """Evaluate explicit source-backed thresholds from complete member observations."""
    indexed = {item["id"]: item for item in items}
    result = {}
    for identifier, raw in _map(sets).items():
        armor = _map(raw)
        source = armor["source"]
        _source(sources, source, context, RULE_SOURCES)
        used_sources.add(source)
        members = _names(armor["members"])
        if not _text(identifier) or not members:
            raise ValueError("A named equipment set needs distinct member IDs")
        durability_required = _boolean(armor["durability_required"])
        tiers = {}
        for entry in _list(armor["tiers"]):
            tier = _map(entry)
            count = _integer(tier["pieces"], 0, len(members))
            if count in tiers:
                raise ValueError("Set tiers need distinct piece thresholds")
            tiers[count] = _integer(tier["armor_ac"], 0, 1000)
        if 0 not in tiers:
            raise ValueError("Include the sourced zero-piece set tier")
        unverified, active = [], []
        for member in members:
            item = indexed.get(member)
            if (item is None or member in conflicts or item["state"] in {"unknown", "assigned", "routed"}
                    or item["state"] in ACTIVE_STATES and durability_required and item["durability"] is None):
                unverified.append(member)
            elif item["applies"]:
                active.append(member)
        if unverified:
            questions.append(f"Set {identifier} has unverified pieces")
            amount = None
        else:
            amount = tiers[max(n for n in tiers if n <= len(active))]
        effects[("3.5e", "ac", "armor", None, None)].append({
            "amount": amount, "combine": "highest", "item": None, "set": identifier, "source": source,
        })
        result[identifier] = {"source": source, "active_members": active, "unverified_members": unverified,
                              "armor_ac": amount}
    return result


def _protection(base, effects, context, sources, used_sources):
    if base is None:
        return None
    base = _map(base)
    source = base["source"]
    _source(sources, source, context, RULE_SOURCES)
    used_sources.add(source)
    intrinsic = _integer(base["intrinsic_dr"]) if "intrinsic_dr" in base else None
    result = {"source": source, "intrinsic_dr": intrinsic, "localized_dr": {}}
    if intrinsic is not None:
        parts = defaultdict(list)
        for effect in effects:
            if (effect["system"], effect["target"], effect["against"]) == ("gurps", "dr", None) and effect["region"]:
                parts[effect["region"]].append(effect["amount"])
        for part, contributions in parts.items():
            result["localized_dr"][part] = (intrinsic + sum(contributions)
                                            if None not in contributions else None)
    if "ac_35e" in base:
        ac = _integer(base["ac_35e"])
        contributions = [entry["amount"] for entry in effects
                         if (entry["system"], entry["target"], entry["against"]) == ("3.5e", "ac", None)]
        result.update(base_ac_35e=ac, ac_35e=ac + sum(contributions) if None not in contributions else None)
    return result


def _deltas(before, after):
    def effect_map(projection):
        return {
            (entry["system"], entry["target"], entry["type"], entry["region"], entry["against"]): entry["amount"]
            for entry in projection["typed_effects"]
        }

    one, two = effect_map(before), effect_map(after)
    deltas = []
    for system, target, bonus_type, region, against in dict.fromkeys([*one, *two]):
        key = system, target, bonus_type, region, against
        old, new = one.get(key), two.get(key)
        if old != new:
            deltas.append({"system": system, "target": target, "type": bonus_type, "region": region,
                           "against": against, "before": old, "after": new,
                           "delta": new - old if isinstance(old, int) and isinstance(new, int) else None})
    return deltas


def project_paper_doll(request: dict) -> dict:
    """Display source-linked slots and equipment effects at an exact checkpoint.

    Supply context, actor, sources and items. Optional compare_items is a second
    fully evidenced equipment projection for the same actor and context.
    Totals are equipment contributions per supported typed group, never full
    character statistics. Missing slots or effects are not inferred.
    """
    try:
        context, actor, sources = _packet(request)
        mode = request.get("mode", "checkpoint")
        if mode not in {"checkpoint", "hypothetical"}:
            raise ValueError("Use checkpoint or hypothetical projection mode")
        options = {"sets": request.get("sets", {}), "base": request.get("base"), "mode": mode,
                   "conditions": request.get("conditions", [])}
        initial = _projection(request["items"], context, sources, **options)
        result = {"context": context, "actor": actor, "mode": mode, "writes": 0} | initial
        questions = list(initial["unknowns"])
        if "compare_items" in request:
            comparison_options = options | {"conditions": request.get("compare_conditions", options["conditions"])}
            comparison = _projection(request["compare_items"], context, sources, **comparison_options)
            questions.extend(comparison["unknowns"])
            result["comparison"] = comparison | {"effect_deltas": _deltas(initial, comparison)}
        result["status"] = "ruling_required" if questions else "projected"
        return result | {"receipt_sha256": evidence_digest(result)}
    except (KeyError, TypeError, ValueError) as exc:
        return _invalid(exc)


def _read_budget(budget, sources, context):
    _source(sources, budget["source"], context, STATE_SOURCES, checkpoint=True)
    windows = _map(budget["windows"])
    if set(windows) != {"main", "move", "swift", "swift_debt", "reactions"}:
        raise ValueError("Supply the exact main, move, swift, swift debt and reaction window states")
    state = {key: _boolean(windows[key]) for key in ("main", "move", "swift", "swift_debt")}
    state["reactions"] = _integer(windows["reactions"], 0, 100)
    state["own_turn"] = _boolean(budget["own_turn"])
    state["staggered"] = _boolean(budget["staggered"])
    state["suppressed"] = _boolean(budget["suppressed"])
    state["turn_index"] = _integer(budget["turn_index"])
    state["pools"] = {key: _integer(amount) for key, amount in _map(budget["pools"]).items() if _text(key)}
    if len(state["pools"]) != len(budget["pools"]):
        raise ValueError("Pool names must be explicit")
    state["limbs"] = dict(_map(budget["limbs"]))
    if any(not _text(key) or value not in {"free", "occupied", "disabled", "unknown"}
           for key, value in state["limbs"].items()):
        raise ValueError("Limb state must be free, occupied, disabled or unknown")
    state["used_triggers"] = set(_names(budget.get("used_triggers", [])))
    return state


def _payment(kind, state):
    window = {key: state[key] for key in ("main", "move", "swift", "swift_debt", "reactions")}
    if kind in {"main", "move", "full_round", "swift", "ready"} and not state["own_turn"]:
        return None, "Action needs an own-turn window"
    if kind == "full_round":
        if state["staggered"] or not state["main"] or not state["move"]:
            return None, "Full-round action needs both unspent actions and an eligible actor"
        window.update(main=False, move=False)
    elif kind in {"main", "move", "ready"}:
        try:
            moved, spent = pay_action("main" if kind == "ready" else kind, state["staggered"],
                                       not state["move"], not state["main"])
        except ValueError as exc:
            return None, str(exc)
        window.update(main=not spent, move=not moved)
    elif kind in {"swift", "immediate"}:
        spend = "swift" if kind == "swift" else "before"
        args = state["own_turn"], state["swift"], state["swift_debt"], state["reactions"]
        if blocker := action_window_blocker(spend, False, *args):
            return None, blocker
        window["swift"], window["swift_debt"], window["reactions"] = spend_window(spend, False, *args)
    return window, None


def _trigger(step, rule, triggers, state, context, sources):
    kind = rule["kind"]
    event_id = step.get("trigger")
    if kind in {"immediate", "reaction", "ready_release"} and not _text(rule.get("trigger_kind")):
        raise ValueError("Interruptions require an explicit triggering event kind")
    if not rule.get("trigger_kind"):
        return None, None
    if not _text(event_id) or event_id not in triggers:
        return None, "A matching attested trigger is required"
    event = _map(triggers[event_id])
    _source(sources, event["source"], context, STATE_SOURCES, checkpoint=True)
    if (event.get("kind") != rule["trigger_kind"] or _integer(event["turn_index"]) != state["turn_index"]
            or event.get("status") != "open"):
        return None, "Trigger kind, turn or availability does not match"
    if f"{step['ability']}:{event_id}" in state["used_triggers"]:
        return None, "The trigger for this ability was already used"
    return event_id, None


def _limb_check(requirements, state, equipment):
    for limb, needed in _map(requirements).items():
        if not _text(limb) or not _text(needed):
            raise ValueError("Limb requirement must name a limb and a state or held item ID")
        actual = state["limbs"].get(limb)
        if actual is None or actual == "unknown":
            return f"Unverified state of {limb}"
        if actual == "disabled":
            return f"{limb} is disabled"
        occupant = equipment.get(limb)
        if needed == "free" and (actual != "free" or occupant):
            return f"{limb} is occupied"
        if needed != "free" and (actual != "occupied" or occupant != needed):
            return f"{limb} lacks attested occupancy by {needed}"
    return None


def _ready_check(step, rule, armed, event_id, state, sources, context):
    if rule["kind"] != "ready_release":
        return None
    ready_id = step.get("ready_id")
    if not _text(ready_id) or ready_id not in armed:
        return "No attested Ready reservation"
    ready = _map(armed[ready_id])
    _source(sources, ready["source"], context, STATE_SOURCES, checkpoint=True)
    if (ready["ability"] != step["ability"] or ready.get("trigger_kind") != rule["trigger_kind"]
            or not _integer(ready["armed_turn"]) <= state["turn_index"] <= _integer(ready["expires_after_turn"])
            or ready["status"] != "armed" or event_id is None):
        return "Ready reservation is expired or does not match"
    return None


def _condition_blocker(rule, projection):
    required_form = rule.get("requires_form")
    if required_form is not None:
        if not _text(required_form):
            raise ValueError("Required forms need an explicit ID")
        if (projection.get("active_form") or {}).get("id") != required_form:
            return f"Form {required_form} is not attested as active"
    conditions = {item["id"]: item["state"] for item in projection.get("conditions", [])}
    for identifier, expected in _map(rule.get("condition_states", {})).items():
        if not _text(identifier) or expected not in {"active", "inactive"}:
            raise ValueError("A prerequisite condition must name its required state")
        if conditions.get(identifier) != expected:
            return f"Condition {identifier} is not attested as {expected}"
    return None


def _step(step, rule, state, projection, request, sources, context):
    kind = rule["kind"]
    if kind not in ACTION_KINDS:
        raise ValueError("Unsupported action class")
    _source(sources, rule["source"], context, RULE_SOURCES)
    if state["suppressed"]:
        return {"status": "blocked", "reason": "Current turn or active defenses suppressed"}
    timing = rule.get("timing", "own_turn" if kind == "free" else "either")
    if timing not in {"own_turn", "off_turn", "either"}:
        raise ValueError("Invalid ability timing")
    if (timing == "own_turn" and not state["own_turn"]) or (timing == "off_turn" and state["own_turn"]):
        return {"status": "blocked", "reason": "Ability timing does not match this turn"}
    ready_id = step.get("ready_id")
    armed = _map(request.get("ready", {}))
    event_id, blocker = _trigger(step, rule, _map(request.get("triggers", {})), state, context, sources)
    blocker = blocker or _ready_check(step, rule, armed, event_id, state, sources, context)
    blocker = blocker or _limb_check(rule.get("limbs", {}), state, projection.get("occupied_limbs", {}))
    blocker = blocker or _condition_blocker(rule, projection)
    costs = {key: _integer(amount, 1) for key, amount in _map(rule.get("pools", {})).items()}
    if kind == "reaction" and not costs:
        raise ValueError("Independent reaction needs a named finite pool")
    if blocker is None:
        for key, amount in costs.items():
            if key not in state["pools"]:
                blocker = f"Unverified remaining pool {key}"
                break
            if state["pools"][key] < amount:
                blocker = f"Insufficient pool {key}"
                break
    if kind == "ready":
        grant = _map(step.get("reserve"))
        target = _map(_map(request["abilities"])[grant["ability"]])
        if (target.get("kind") != "ready_release" or not _text(target.get("trigger_kind"))
                or not _text(grant.get("id")) or grant["id"] in armed
                or grant["id"] in state.setdefault("proposed_ready", {})):
            blocker = blocker or "Ready needs a unique reservation and a sourced release with an explicit trigger"
        _source(sources, target["source"], context, RULE_SOURCES)
    if kind == "ready_release" and ready_id in state.setdefault("released_ready", set()):
        blocker = blocker or "This Ready reservation was already used"
    if blocker is None:
        payment, blocker = _payment(kind, state)
    if blocker:
        return {"status": "blocked", "reason": blocker}
    state.update(payment)
    for key, amount in costs.items():
        state["pools"][key] -= amount
    if event_id is not None:
        state["used_triggers"].add(f"{step['ability']}:{event_id}")
    if kind == "ready":
        state["proposed_ready"][grant["id"]] = {"ability": grant["ability"], "trigger_kind": target["trigger_kind"]}
    if kind == "ready_release":
        state["released_ready"].add(ready_id)
    return {"status": "eligible", "window": kind, "pool_costs": costs, "source": rule["source"],
            "trigger": event_id, "remaining": {"windows": payment, "pools": dict(state["pools"])}}


def _declaration_gate(request, context, run_gate):
    if "player_declaration" not in request:
        return None, {}
    supplied = _map(request["player_declaration"])
    if supplied.get("context") != context:
        raise ValueError("Player declaration belongs to a different checkpoint")
    receipt = run_gate(supplied)
    if receipt.get("status") == "invalid_request":
        raise ValueError(f"Player declaration failed validation: {receipt.get('error')}")
    eligible = {
        step["id"]: step for step in receipt["steps"]
        if step["status"] == "explicit"
        or (step["status"] == "conditional" and step.get("finding") == "condition_met")
    }
    return receipt, eligible


def _bind_step(step, rule, eligible, last_end):
    step_id = step.get("step_id")
    if not _text(step_id) or step_id not in eligible:
        raise ValueError("Each action needs an eligible step from the recomputed player declaration")
    action = eligible[step_id]
    if action["start"] < last_end:
        raise ValueError("Player declaration steps cannot be reordered or reused")
    if step.get("action") != action["action"]:
        raise ValueError("Action text must match the literal authorized step")
    if rule is not None and action["action"] not in _names(rule.get("player_actions", [])):
        raise ValueError("Sourced ability must bind the specific declared action text")
    return action


def preflight_turn_budget(request: dict) -> dict:
    """Validate a declaration sequence against evidenced budgets and action rules.

    The request carries context, actor, sources, budget, abilities and declaration.
    Ready requires a paid own-turn reservation. Release requires a previously
    attested reservation and matching trigger. Independent reactions draw their
    named pool. All projected costs are hypothetical. A player_declaration
    gate is recomputed when supplied. Every step needs its eligible step_id,
    matching literal action, and a sourced rule binding that action.
    """
    return _preflight_turn_budget(request, gate_player_declaration, project_paper_doll)


def _preflight_turn_budget(request, run_gate, run_paper_doll):
    try:
        context, actor, sources = _packet(request)
        gate, eligible = _declaration_gate(request, context, run_gate)
        state = _read_budget(_map(request["budget"]), sources, context)
        repertoire = _map(request["abilities"])
        projection = {}
        if "paper_doll" in request:
            paper = _map(request["paper_doll"])
            if paper.get("context") != context or paper.get("actor") != actor or paper.get("mode", "checkpoint") != request.get("mode", "checkpoint"):
                raise ValueError("Paper doll is from a different actor or checkpoint")
            projection = run_paper_doll(paper)
            if projection["status"] != "projected":
                raise ValueError("Use an unambiguous source-backed paper doll")
        steps = []
        last_end = 0
        held = False
        for raw in _list(request["declaration"]):
            step = _map(raw)
            ability = step["ability"]
            if not _text(ability):
                raise ValueError("Name each declared ability")
            rule = _map(repertoire[ability]) if ability in repertoire else None
            binding = {}
            if gate is not None:
                action = _bind_step(step, rule, eligible, last_end)
                last_end = action["end"]
                binding = {"step_id": action["id"], "action": action["action"], "clause": action["clause"]}
            if held:
                outcome = {"status": "blocked", "reason": "Held after an earlier blocked player action"}
            elif rule is None:
                outcome = {"status": "blocked", "reason": "No evidenced ability or action rule"}
            else:
                outcome = _step(step, rule, state, projection, request, sources, context)
            held = gate is not None and outcome["status"] == "blocked"
            steps.append({"ability": ability} | binding | outcome)
        if not steps:
            raise ValueError("Declare at least one action")
        result = {
            "status": "blocked" if any(step["status"] == "blocked" for step in steps) else "eligible",
            "writes": 0, "context": context, "actor": actor, "steps": steps,
            "remaining": {"windows": {key: state[key] for key in ("main", "move", "swift", "swift_debt", "reactions")},
                          "pools": state["pools"]},
            "proposed_ready": state.get("proposed_ready", {}), "sources": sources,
            "routing": "player_declaration" if gate is not None else "inspection_only",
        }
        if projection:
            result["paper_doll_receipt_sha256"] = projection["receipt_sha256"]
        if gate is not None:
            result["player_declaration"] = {
                "text": request["player_declaration"]["declaration"], "receipt": gate,
            }
        return result | {"receipt_sha256": evidence_digest(result)}
    except (KeyError, TypeError, ValueError) as exc:
        return _invalid(exc)
