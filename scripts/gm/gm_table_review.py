"""Review an ordered encounter refusal without resolving or changing a turn."""

from .. import encounter
from .gm_table_evidence import evidence_digest, source_reference, validate_context


ENGINE = "https://github.com/CFhacky/the-new-path-engine/blob/cdab1404456608db74525e59e01d675a5b8440f2/"
AUTHORITY = {
    "engine": ENGINE + "COMBAT.md#running-future-fights",
    "open_rulings": ENGINE + "migration/GM_RULINGS_REQUIRED.md#legacy-combat-runners-on-the-roster-8-december-2026",
}
SUPPORTED_REVIEW_HINTS = {
    "strikes against several participants": (
        "several_targets", "Consider a newly declared routine against one of the named targets."
    ),
    "mixed Deceptive Attack spends": (
        "mixed_spends", "Consider one uniform Deceptive Attack spend for the routine."
    ),
    "targeted strikes": (
        "hit_location", "An untargeted strike is a different declaration and requires the player's choice."
    ),
    "stance ": ("stance", "A Guarded declaration can be reviewed separately if the player chooses it."),
    "talent ": ("strike_talent", "A different routine needs an explicit player declaration."),
    "ignores_armor": ("armor_bypass", "Keep the stated armor property pending a supported ruling."),
    "defense ": ("defense_mode", "The existing defense must remain in the record while the ruling is pending."),
    "morale (": ("mob_morale", "The due morale decision needs its governing ruling before play proceeds."),
}
REQUIRED_ATTACKER = {"name", "bab", "attack_bonus", "stance", "weapon"}
REQUIRED_WEAPON = {"name", "dice", "bonus", "threat_range", "crit_mult", "dmg_type"}
REQUIRED_PARTICIPANT = {"name", "hp", "max_hp", "ac", "dr", "defense_value", "defense_skill", "nonlethal"}


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be nonempty text")
    return value


def _records(raw):
    if not isinstance(raw, list) or not 2 <= len(raw) <= 32:
        raise ValueError("supply between two and 32 checkpoint participant records")
    result = {}
    for participant in raw:
        if not isinstance(participant, dict) or not REQUIRED_PARTICIPANT <= participant.keys():
            raise ValueError("participant state requires actual HP, defenses, and nonlethal damage")
        name = _text(participant["name"], "participant name")
        for field in ("hp", "max_hp", "ac", "dr", "defense_value", "nonlethal"):
            if type(participant[field]) is not int:
                raise ValueError(f"participant {field} must be supplied as an integer")
        if name in result or not 0 < participant["max_hp"] or participant["nonlethal"] < 0:
            raise ValueError("participant names must be unique and health bounds must be valid")
        encounter.combat.Defender(**participant)
        result[name] = participant
    return result


def _check(turn, records):
    if not isinstance(turn, dict) or set(turn) - encounter.TURN_KEYS:
        raise ValueError("supply an ordered encounter turn")
    attacker, targets = turn["attacker"], turn["targets"]
    if not isinstance(attacker, dict) or not REQUIRED_ATTACKER <= attacker.keys():
        raise ValueError("attacker requires sourced name, BAB, attack bonus, stance and weapon")
    if not isinstance(attacker["weapon"], dict) or not REQUIRED_WEAPON <= attacker["weapon"].keys():
        raise ValueError("weapon requires its full sourced stats")
    if any(type(attacker[key]) is not int for key in ("bab", "attack_bonus")):
        raise ValueError("BAB and attack bonus must be supplied as integers")
    actor = _text(attacker["name"], "attacker name")
    if (not isinstance(targets, list) or not targets or len(targets) != len(set(targets))
            or actor in targets or actor not in records or not set(targets) <= records.keys()):
        raise ValueError("the actor and distinct targets must exist in the same checkpoint")
    if attacker.get("whirlwind") and len(targets) > 1 and not attacker.get("strikes"):
        raise ValueError("supply explicit strikes for the declared multi-target Whirlwind")
    try:
        profile, struck, _weapon, bab = encounter.check_turn_declaration(turn, records)
        encounter.card(records[actor], profile, bab)
        encounter.card(records[struck], None, 1)
    except encounter.Unsupported as exc:
        return {"status": "unsupported", "reason": str(exc)}
    return {"status": "declaration_supported", "actor": actor, "target": struck}


def _route(reason):
    detail = reason.removeprefix("encounter turn: ")
    for prefix, route in SUPPORTED_REVIEW_HINTS.items():
        if detail.startswith(prefix):
            return route
    if " is staggered:" in detail:
        return "staggered", "A single standard strike conversion remains an open owner ruling."
    if " is down " in detail:
        return "participant_down", "Pause resolution at the recorded participant state."
    return "unsupported", "Keep the original action pending a sourced ruling."


def review_unsupported_action(request: dict) -> dict:
    """Run the ordered encounter's pre-roll checks on a sourced blocked turn and explicit alternatives.

    Supply context, source, sources, objective, turn and state. Optional alternatives
    carry an ID, the same objective, a source ID and a full proposed turn. The
    report identifies the actual refusal and choices that passed static checks.
    It never picks a target, runs a turn, rolls dice, or replaces a ruling.
    """
    try:
        context = validate_context(request["context"])
        sources = request["sources"]
        receipt = source_reference(sources, request["source"], context, require_context=True)
        objective = _text(request["objective"], "objective")
        records = _records(request["state"])
        turn = request["turn"]
        outcome = _check(turn, records)
        result = {"objective": objective, "context": context, "source": receipt,
                  "input_sha256": evidence_digest(request), "original": outcome,
                  "mode": "read_only_preflight", "writes": 0}
        if outcome["status"] != "unsupported":
            return result | {"status": "no_static_refusal", "alternatives": []}
        code, hint = _route(outcome["reason"])
        candidates = request.get("alternatives", [])
        if not isinstance(candidates, list) or len(candidates) > 8:
            raise ValueError("review at most eight explicit alternatives")
        alternatives = {}
        for candidate in candidates:
            cid = _text(candidate["id"], "alternative id")
            if cid in alternatives or candidate["objective"] != objective:
                raise ValueError("each alternative needs a unique id and the original objective")
            option = candidate["turn"]
            if (option["attacker"]["name"] != turn["attacker"]["name"]
                    or not set(option["targets"]) <= set(turn["targets"])
                    or option.get("round_number") != turn.get("round_number")
                    or option.get("location") != turn.get("location")):
                raise ValueError("alternatives must keep the original actor, targets, round and location")
            authority = source_reference(sources, candidate["source"], context)
            alternatives[cid] = {"id": cid, "source": authority, "turn": option,
                                 **_check(option, records)}
        options = list(alternatives.values())
        available = any(option["status"] == "declaration_supported" for option in options)
        return result | {"status": "needs_player_choice" if available else "ruling_required",
                         "blocker": code, "next_check": hint, "authority": dict(AUTHORITY),
                         "alternatives": options}
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_request", "error": str(exc), "writes": 0}
