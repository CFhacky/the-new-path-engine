"""Call the campaign's existing resolvers and return a replayable dice receipt."""

import re
from random import Random
from secrets import randbelow

from .gm_evidence import notion_id

CHECK_KEYS = {
    "check_35e": "dc",
    "check_gurps": "skill",
}
ENGINE_RULES = "https://app.notion.com/p/37ce821484b081d3ab92fb245a10f9a1"


def rule_request(operation, reason, **extra):
    return {"status": "ruling_required", "question": f"{operation}: {reason}"} | extra


def resolve_rule(call, operation, arguments, sheets, costs=None, replay_seed=None):
    from .gm_tools import ProviderError

    if operation not in {*CHECK_KEYS, "fused_round"}:
        return rule_request(operation, "Which ratified resolver governs this action?",
                            supported=[*CHECK_KEYS, "fused_round"])
    if not isinstance(arguments, dict) or not isinstance(sheets, dict) or not sheets or len(sheets) > 16:
        return rule_request(operation, "Which current Notion sheets govern the actors and values?")
    for name, reference in sheets.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(reference, str) or not notion_id(reference):
            return rule_request(operation, "Supply each participant's governing Notion sheet")
    costs = [] if costs is None else costs
    if not isinstance(costs, list) or len(costs) > 20 or any(not isinstance(cost, dict) or set(cost) != {"actor", "resource", "amount", "source"} or
           not isinstance(cost["actor"], str) or cost["actor"] not in sheets or not isinstance(cost["resource"], str) or not cost["resource"] or type(cost["amount"]) is not int or
           cost["amount"] < 0 or not isinstance(cost["source"], str) or not notion_id(cost["source"]) for cost in costs):
        return rule_request(operation, "Supply each resource cost, actor, integer amount and governing source")
    if replay_seed is not None and type(replay_seed) is not int:
        return rule_request(operation, "Replay seed must be an integer")
    dice = []
    random = Random(replay_seed).randint if replay_seed is not None else None

    def draw(sides):
        if len(dice) >= 400 or not 1 <= sides <= 1000:
            raise ValueError("Dice expression exceeds the adapter's supported bounds")
        value = random(1, sides) if random else randbelow(sides) + 1
        dice.append({"sides": sides, "result": value})
        return value

    try:
        if operation in CHECK_KEYS:
            resolver, actor_names = check_resolver(operation, arguments)
        else:
            resolver, actor_names = combat_resolver(arguments)
        if actor_names - sheets.keys():
            return rule_request(operation, f"Missing sheets for {', '.join(sorted(actor_names - sheets.keys()))}")
        sheet_sources = {}
        for name, reference in sheets.items():
            page = call(f"/pages/{notion_id(reference)}")
            if page.get("archived") or page.get("in_trash"):
                raise ValueError(f"Archived sheet for {name}")
            sheet_sources[name] = {"url": page["url"], "last_edited_time": page["last_edited_time"]}
        resolved = resolver(draw)
        changes = combat_changes(arguments, resolved) if operation == "fused_round" else {}
    except ProviderError as exc:
        return {"status": "source_unavailable", "error": str(exc), "dice": dice}
    except (AttributeError, ValueError, TypeError, KeyError, ImportError) as exc:
        return rule_request(operation, str(exc), dice=dice)
    return {
        "status": "replay" if replay_seed is not None else "resolved",
        "operation": operation, "sheets": sheet_sources, "inputs": arguments,
        "dice": dice, "costs_proposed": costs, "result": resolved, "state_changes": changes,
        "application": "proposed_change", "rule_source": ENGINE_RULES if operation == "fused_round" else None,
        "mechanical_values": "caller supplied from the cited sheet",
    }


def check_resolver(operation, args):
    from .. import skill_check

    base = CHECK_KEYS[operation]
    required = {"actor", "label", base}
    if not required <= args.keys() or set(args) - required - {"modifiers"}:
        raise ValueError(f"Supply actor, label, {base} and optional named modifiers")
    if not all(isinstance(args[key], str) and args[key].strip() for key in ("actor", "label")):
        raise ValueError("Actor and label must be nonempty text")
    if type(args[base]) is not int:
        raise ValueError(f"{base} must be an integer")
    modifiers = args.get("modifiers", {})
    if not isinstance(modifiers, dict) or any(type(value) is not int for value in modifiers.values()):
        raise ValueError("Modifiers must be named integer amounts")

    def run(draw):
        with skill_check.using_dice(draw):
            return getattr(skill_check, operation)(args["label"], args[base], sum(modifiers.values()))

    return run, {args["actor"]}


def combat_resolver(args):
    from .. import fused_round

    if set(args) - {"round_number", "location", "attacker", "targets", "attacker_state"}:
        raise ValueError("Unsupported combat field; use the existing fused-round schema")
    attacker = args["attacker"]
    targets = args["targets"]
    if not 1 <= len(targets) <= 12:
        raise ValueError("Supply one to twelve target states")
    if set(attacker) - {"name", "bab", "attack_bonus", "stance", "haste", "whirlwind", "weapon", "talents", "strikes"}:
        raise ValueError("Unsupported attacker field; which resolver governs that mechanic?")
    if not {"name", "bab", "attack_bonus", "stance", "weapon"} <= attacker.keys():
        raise ValueError("Supply explicit BAB, attack bonus, stance and weapon from the sheet")
    if type(attacker["bab"]) is not int or not 0 <= attacker["bab"] <= 100:
        raise ValueError("The adapter supports BAB from 0 to 100")
    if attacker.get("strikes") and len(attacker["strikes"]) > 20:
        raise ValueError("Supply no more than twenty explicit strikes")
    if "attacker_state" not in args:
        raise ValueError("Supply attacker_state to account for lost turns and active defenses")
    names = {attacker["name"]}
    supported_talents = {value for key, value in vars(fused_round).items()
                         if key.startswith("TALENT_") and isinstance(value, str)}
    for talent in attacker.get("talents", []):
        if talent not in supported_talents:
            raise ValueError(f"Which handler governs {talent}? This adapter cannot apply that talent")
    for state in [args["attacker_state"], *targets]:
        if not {"name", "ac", "dr", "hp", "max_hp", "defense_value", "defense_skill"} <= state.keys():
            raise ValueError("Supply AC, DR, HP, maximum HP and the active-defense values")
        names.add(state["name"])
    weapon = attacker["weapon"]
    if not {"name", "dice", "bonus", "threat_range", "crit_mult", "dmg_type"} <= weapon.keys():
        raise ValueError("Supply damage dice, damage bonus, critical range/multiplier and damage type")
    expression = re.fullmatch(r"\s*(\d{1,3})d(\d{1,4})(\s*[+-]\s*\d{1,5})?\s*", weapon["dice"], re.I)
    if not expression or not 1 <= int(expression[1]) <= 40 or not 1 <= int(expression[2]) <= 1000:
        raise ValueError("Use a weapon damage expression of 1–40 dice with at most 1000 sides")

    def run(draw):
        with fused_round.using_dice(draw):
            return fused_round.resolve_round(args)

    return run, names

def combat_changes(arguments, resolved):
    states = [arguments["attacker_state"], *arguments["targets"]]
    after = resolved["defenders"] | {resolved["attacker_name"]: resolved["attacker_state"]}
    observable = ("hp", "incapacitated", "crippled", "burning", "conditions", "all_out", "lost_turn")
    return {
        state["name"]: {
            key: {"before": state.get(key), "after": after[state["name"]][key]}
            for key in observable if key in after[state["name"]] and key in state
            and state[key] != after[state["name"]][key]
        }
        for state in states
    }
