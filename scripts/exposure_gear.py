"""Apply a translated respiratory gear profile to scheduled exposure checks."""

from . import fused_round, noncombat, skill_check


ROUTES = {
    "inhaled_gas", "airborne_contaminant", "submersion", "contact", "injury", "ingested",
    "respiratory_failure", "armour_air_failure",
}
MODES = {"filter", "supply", "resist", "bionic"}
QUALITIES = {"common", "poor", "good", "best", "exceptional"}
WINDOW_FIELDS = {"worn_from", "worn_until", "prior_use_seconds", "reload_starts", "spares"}
CHECK_FIELDS = {"target", "base", "resolve_key", "use_reroll"}
FIELDS = WINDOW_FIELDS | CHECK_FIELDS | {"card", "gear", "route", "system", "quality", "rated_depth"}
HOMUNCULUS_FIELDS = {"card", "gear", "route", "medium", "active_from", "active_until"}
HOMUNCULUS_ROUTES = {"breather": "breathing", "skin": "elemental_damage"}
SYSTEM_ACTION_SECONDS = {"3.5e": 6, "GURPS": 1}


def _integer(value, label, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer of at least {minimum}")
    return value


def _record(params):
    card, label = params.get("card"), params.get("gear")
    if not isinstance(card, dict) or not isinstance(label, str):
        raise ValueError("Supply the actor's card and equipped gear label")
    record = (card.get("noncombat") or {}).get(label)
    noncombat.validate_record(record, label)
    return record


def _protect(facts, windows):
    if not isinstance(facts.get("protected"), list):
        raise ValueError("Supply the exposure's protected windows")
    return {**facts, "protected": facts["protected"] + windows}


def homunculus_schedule(facts, now):
    """Use the observed interval during which the living gear is held or worn."""
    params = facts["elemental_homunculus"]
    if not isinstance(params, dict) or set(params) - HOMUNCULUS_FIELDS:
        raise ValueError("Invalid elemental homunculus exposure fields")
    route, medium = params.get("route"), params.get("medium")
    if route not in HOMUNCULUS_ROUTES.values() or not isinstance(medium, str) or not medium.strip():
        raise ValueError("Supply the elemental exposure route and medium")
    medium = medium.strip().casefold()
    record = _record(params)
    profile = record["fields"]
    kind, keyed = profile.get("elemental_homunculus"), profile.get("keyed_medium")
    if kind not in HOMUNCULUS_ROUTES or not isinstance(keyed, str) or not keyed:
        raise ValueError("Equipped item has no elemental homunculus profile")
    start = _integer(params.get("active_from"), "active_from")
    stop = _integer(params.get("active_until", now + 1), "active_until", start)
    matching = route == HOMUNCULUS_ROUTES[kind] and medium == keyed
    windows = [{"from": start, "until": stop}] if matching and start < stop else []
    scheduler_facts = {key: value for key, value in facts.items() if key != "elemental_homunculus"}
    if windows:
        scheduler_facts = _protect(scheduler_facts, windows)
    return scheduler_facts, {"record": record["text"], "route": route, "medium": medium, "windows": windows}


def canister_profile(profile, quality):
    air = profile["air_seconds"]
    if quality == "good":
        air = profile.get("good_air_seconds", air)
    actions = profile.get("poor_reload_actions", 1) if quality == "poor" else 1
    return air, actions


def _windows(params, profile, quality, system, now):
    start = _integer(params.get("worn_from"), "worn_from")
    stop = _integer(params.get("worn_until", now + 1), "worn_until", start + 1)
    spent = _integer(params.get("prior_use_seconds", 0), "prior_use_seconds")
    reloads = params.get("reload_starts", [])
    spares = _integer(params.get("spares", 0), "spares")
    if not isinstance(reloads, list) or len(reloads) > spares:
        raise ValueError("Each reload needs a spare canister")
    mode = profile["respiratory_mode"]
    if mode != "supply":
        if reloads or spares:
            raise ValueError("Only a rebreather can use spare canisters")
        limit = profile.get("poor_use_seconds") if quality == "poor" else None
        end = min(stop, start + max(0, limit - spent)) if limit is not None else stop
        return ([(start, end)] if end > start else []), []

    air, actions = canister_profile(profile, quality)
    duration = actions * SYSTEM_ACTION_SECONDS[system]
    until = start + max(0, air - spent)
    windows, replacements = [], []
    for begin in reloads:
        _integer(begin, "reload start", start)
        if begin >= min(stop, now + 1):
            raise ValueError("A reload must start during actual use")
        if start < min(until, begin):
            windows.append((start, min(until, begin)))
        start = begin + duration
        until = start + air
        replacements.append({"start": begin, "ready_at": start, "actions": actions})
    if start < min(stop, until):
        windows.append((start, min(stop, until)))
    return windows, replacements


def schedule(facts, now):
    """Use second ticks and the gear carried by a normal compiled card."""
    params = facts["respiratory"]
    if not isinstance(params, dict) or set(params) - FIELDS:
        raise ValueError("Invalid respiratory exposure fields")
    route, system = params.get("route"), params.get("system")
    if route not in ROUTES or system not in SYSTEM_ACTION_SECONDS:
        raise ValueError("Supply the exposure route and 3.5e or GURPS rules")
    target = _integer(params.get("target"), "resistance target", 0)
    base = params.get("base", 0)
    use_reroll = params.get("use_reroll", True)
    if type(base) is not int or type(use_reroll) is not bool:
        raise ValueError("Supply an integer base bonus and a boolean reroll choice")
    record = _record(params)
    profile = record["fields"]
    mode = profile.get("respiratory_mode")
    if mode not in MODES:
        raise ValueError("Equipped item has no translated respiratory profile")
    quality = params.get("quality", "common")
    if quality not in QUALITIES:
        raise ValueError("Unknown craftsmanship")

    windows, replacements = _windows(params, profile, quality, system, now)
    protects = mode in ("filter", "supply") and route in ("inhaled_gas", "airborne_contaminant")
    life_support = mode == "bionic" and quality == profile.get("life_support_quality")
    if life_support and route in ("respiratory_failure", "armour_air_failure"):
        protects = route == "respiratory_failure" or profile.get("armour_air_backup", False)
    if mode == "supply" and route == "submersion":
        rated = params.get("rated_depth")
        if profile.get("depth_limited") and type(rated) is not bool:
            raise ValueError("Supply the GM's depth ruling for this rebreather")
        protects = rated is not False
    # Resistances modify a gas check. Immunities instead use the scheduler's
    # ordinary half-open protection windows and consume no dice.
    stat = "fort" if system == "3.5e" else "ht"
    bonus = profile.get(f"gas_{stat}_bonus", 0)
    if quality == "good":
        bonus += profile.get(f"good_{stat}_bonus", 0)
    reroll = bool(profile.get("gas_reroll"))
    resistible = route == "inhaled_gas" or (mode == "bionic" and route == "airborne_contaminant")
    if not resistible or life_support:
        bonus, reroll = 0, False
    scheduler_facts = {key: value for key, value in facts.items() if key != "respiratory"}
    if protects:
        scheduler_facts = _protect(scheduler_facts, [{"from": start, "until": end} for start, end in windows])
    equipment = {
        "record": record["text"],
        "route": route,
        "system": system,
        "quality": quality,
        "windows": [{"from": start, "until": end} for start, end in windows],
        "immune_during_windows": protects,
        "replacements": replacements,
        "spares_remaining": params.get("spares", 0) - len(replacements),
    }
    return scheduler_facts, (equipment, windows, bonus, reroll, target, base, use_reroll)


def apply_checks(result, params, scheduled):
    if "error" in result:
        return
    equipment, windows, bonus, reroll, target, base, use_reroll = scheduled
    result["respiratory"] = equipment
    for check in result["due"]:
        active = any(start <= check["at"] < end for start, end in windows)
        check["resistance_bonus"] = bonus if active else 0
        check["may_reroll"] = reroll and active

    key = params.get("resolve_key")
    if key is None:
        return
    check = next((due for due in result["due"] if due["key"] == key), None)
    if check is None:
        raise ValueError("Exposure key is no longer due")

    def roll():
        modifier = check["resistance_bonus"]
        if equipment["system"] == "GURPS":
            attempt = skill_check.check_gurps(check["rule"], target, modifier)
            # Rolls of 17 and 18 fail even if effective HT is high enough.
            attempt["success"] = attempt["roll_3d6"] < 17 and (
                attempt["success"] or attempt["critical_success"]
            )
        else:
            attempt = skill_check.check_35e(check["rule"], target, base + modifier)
            attempt["success"] = fused_round.d20_success(attempt["roll_d20"], attempt["total"], target, True)
        # The generic skill-check header uses ordinary checks without the saving
        # throw's natural-roll overrides. The trace here carries the adjudicated result.
        attempt.pop("header")
        return attempt

    attempts = [roll()]
    if not attempts[0]["success"] and check["may_reroll"] and use_reroll:
        attempts.append(roll())
    result["resolved_check"] = {"key": key, "attempts": attempts, "success": attempts[-1]["success"]}
    result["rolls_made"] = len(attempts)
