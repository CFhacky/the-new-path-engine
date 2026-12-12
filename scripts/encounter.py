"""Ordered turns and resumable state for Talent Catalog 37ce821484b081d3ab92fb245a10f9a1.
The caller supplies decisions. No live session state is stored in the repository.

Every declared turn runs on the shared roster and the Rust kernel turn (owner
ruling, 8 December 2026: no combat path stays on Python-only orchestration).
The acting participant and the participant it strikes become a two-actor
roster scene (``roster.start``) whose unit records are the participants'
fused records, and the declaration becomes the actor's strike profile. The
turn runs on the kernel (``kernel_bridge.turn``) by default, failing closed
with ``kernel_bridge.KernelMissing`` when there is no kernel executable.
``--python`` (``python=True``) is the explicit rollback to the Python roster
reference (``roster.step``); nothing falls back silently.

Declarations the roster turn does not cover raise ``kernel_bridge.Unsupported``
with the named reason, on either path: a stance other than Guarded, the
mechanized strike talents, targeted strikes, ignores_armor weapons, strikes
against several participants in one turn, mixed Deceptive Attack spends,
a Block defense, a due mob morale test, a participant already down and
Python StrikeHooks callbacks. The roster's own rules apply inside the turn:
an iterative routine stops once the struck participant is down, and the
strike entries carry no iterative labels.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
import secrets

if __package__:
    from . import characters, fused_round as combat, kernel_bridge, roster, sheets
else:
    import characters
    import fused_round as combat
    import kernel_bridge
    import roster
    import sheets

Unsupported = kernel_bridge.Unsupported

ATTACKER_KEYS = {"name", "bab", "attack_bonus", "stance", "haste", "whirlwind", "weapon",
                 "talents", "strikes"}
TURN_KEYS = {"attacker", "targets", "round_number", "location"}
# The talents fused_round.resolve_strike mechanizes. The roster's strike
# profile has none of them (MECHANICS_INVENTORY: the kernel hardcodes
# strike_to_injure_bonus 0). Other talent names had no effect in
# fused_round either; they stay narrative.
STRIKE_TALENTS = (combat.TALENT_STRIKE_MIGHTY_BLOW, combat.TALENT_STRIKE_TO_INJURE,
                  combat.TALENT_BLOOD_RITE_FURY)


def refuse(reason):
    raise Unsupported(f"encounter turn: {reason}")


def scene_seed(seed, index):
    """The roster seed of turn ``index``: one deterministic stream per turn.

    The first 48 bits of SHA-256 over ``"{seed}/{index}"``, an integer the
    kernel and the Python roster both seed from."""
    digest = hashlib.sha256(f"{seed}/{index}".encode("utf8")).digest()
    return int.from_bytes(digest[:6], "big")


def declaration(turn):
    """``(profile, struck, weapon name, bab)`` for a declared turn, or a refusal."""
    attacker = turn["attacker"]
    if not isinstance(attacker, dict) or set(attacker) - ATTACKER_KEYS:
        raise ValueError("unknown attacker field " + str(sorted(set(attacker) - ATTACKER_KEYS)))
    weapon = combat.Weapon(**attacker.get("weapon", {}))
    strikes = attacker.get("strikes")
    declared = combat.Attacker(
        name=attacker["name"],
        bab=attacker.get("bab", 1),
        attack_bonus=attacker.get("attack_bonus", 0),
        stance=attacker.get("stance", "Guarded"),
        haste=attacker.get("haste", False),
        whirlwind=attacker.get("whirlwind", False),
        weapon=weapon,
        talents=list(attacker.get("talents", [])),
        strikes=[combat.Strike(**s) for s in strikes] if strikes else None,
    )
    if declared.stance not in combat.STANCES:
        raise ValueError(f"Unknown stance {declared.stance!r}; valid: {list(combat.STANCES)}")
    if declared.stance != "Guarded":
        refuse(f"stance {declared.stance}: the roster turn carries and unwinds a fused stance "
               "but has no stance declaration")
    for talent in STRIKE_TALENTS:
        if talent in declared.talents:
            refuse(f"talent {talent}: the roster strike profile does not mechanize it")
    if weapon.ignores_armor:
        refuse("ignores_armor: the roster profile skips DR only for typed energy or rays")
    plan = combat.build_strikes(declared, turn["targets"][0])
    struck = {s.target for s in plan}
    if not struck <= set(turn["targets"]):
        raise ValueError("A strike names a participant outside the turn's targets")
    if len(struck) > 1:
        refuse("strikes against several participants in one turn: the roster turn strikes "
               "one opponent")
    if any(s.targeted for s in plan):
        refuse("targeted strikes (vitals, neck, limb): the roster profile has no hit location "
               "declaration")
    spends = {s.deceptive for s in plan}
    if len(spends) > 1:
        refuse("mixed Deceptive Attack spends: the roster profile spends one per routine")
    deceptive = spends.pop()
    if deceptive % 4 != 0 or deceptive > 0:
        raise ValueError("deceptive must be a negative multiple of 4, e.g. -4, -8")
    base = plan[0].iterative_bonus
    # fused_round: to-hit = attack_bonus + iterative bonus + deceptive (Guarded
    # adds 0). The roster profile: accuracy + slot offset, then the spend.
    profile = dict(
        op="profile",
        accuracy=declared.attack_bonus + base,
        dice=weapon.dice,
        bonus=weapon.bonus,
        critical=weapon.threat_range,
        multiplier=weapon.crit_mult,
        offsets=[s.iterative_bonus - base for s in plan],
    )
    if deceptive:
        profile["deceptive"] = deceptive
    return profile, struck.pop(), weapon.name, declared.bab


def card(record, profile, bab):
    """A compiled roster sheet for one participant's fused record.

    The record supplies the ratings; the unit's native record is replaced by
    the fused record itself after ``roster.start``."""
    if record["defense_skill"] not in ("Dodge", "Parry"):
        refuse(f"defense {record['defense_skill']}: the roster turn defends with Dodge or Parry")
    if profile is None:
        # Never executed: the scene runs the actor's turn alone. A roster sheet
        # needs an executable main action; this is fused_round's default
        # declaration (Attacker bab 1 with the default Weapon).
        default = combat.Weapon()
        profile = dict(op="profile", accuracy=1, dice=default.dice, critical=default.threat_range,
                       multiplier=default.crit_mult)
    sheet = dict(
        name=record["name"], system="35", reviewed=True,
        scope="encounter.py participant (fused record)",
        hp=record["max_hp"], max_hp=record["max_hp"], ac=record["ac"],
        defense=record["defense_value"], dr=record["dr"], initiative=0, bab=bab,
        abilities={"strike": dict(time="main", effects=[profile])},
    )
    if record["defense_skill"] == "Dodge":
        # select_defense keeps Dodge on a tie with the Parry rating.
        sheet["dodge"] = record["defense_value"]
    report = characters.engine.validate(sheets.compile_sheet(sheet))
    if not report["ready"]:
        raise ValueError(f"{record['name']}: {report['errors']}")
    return report


def scene(actor, target, profile, bab, seed):
    """The roster state of one declared turn: ``actor`` acts first."""
    state = roster.start(
        [card(actor, profile, bab), card(target, None, 1)],
        [dict(id=actor["name"], team="actor", position=[0, 0, 0]),
         dict(id=target["name"], team="target", position=[5, 0, 0])],
        seed,
        scoped=True,
    )
    # Adjacent: the roster's top-level profiles reach five feet (ROSTER.md).
    # The caller declares who acts (the referee's turn order), not initiative.
    state["order"] = [0, 1]
    state["units"][0]["native"] = deepcopy(actor)
    state["units"][1]["native"] = deepcopy(target)
    return state


def resolve_encounter(data, *, hooks=None, python=False):
    """One deterministic stream per turn. Resume by passing state, seed and offset.

    Runs on the kernel turn (fails closed without a kernel); ``python=True``
    is the explicit rollback to ``roster.step``."""
    if hooks is not None:
        refuse("hooks: Python StrikeHooks callbacks cannot cross into the roster turn; "
               "declare the rule as sheet data")
    if python:
        return _resolve(data, roster.step)
    with kernel_bridge.session():
        return _resolve(data, kernel_bridge.turn)


def _resolve(data, step):
    seed = data.get("seed")
    if seed is None:
        seed = secrets.randbits(53)
    offset = data.get("offset", 0)
    records = {}
    for item in data["state"]:
        unit = combat.Defender(**item)
        if unit.name in records:
            raise ValueError("Duplicate participant: " + unit.name)
        records[unit.name] = asdict(unit)
    events = []
    for index, turn in enumerate(data["turns"], offset):
        if "seed" in turn or "attacker_state" in turn:
            raise ValueError("Seed and participant state belong to the encounter")
        if set(turn) - TURN_KEYS:
            raise ValueError("unknown turn field " + str(sorted(set(turn) - TURN_KEYS)))
        actor = turn["attacker"]["name"]
        names = turn["targets"]
        if not names or len(set(names)) != len(names) or actor in names:
            raise ValueError("Supply distinct targets separate from the actor")
        if actor not in records or any(n not in records for n in names):
            raise ValueError("Unknown participant")
        event = _turn(turn, records, step, scene_seed(seed, index))
        events.append(dict(event, index=index))
    return dict(seed=seed, offset=offset + len(events), state=list(records.values()),
                events=events)


def check_turn_declaration(turn, records):
    """Run the ordered encounter's pre-roll declaration and state checks."""
    actor = turn["attacker"]["name"]
    profile, struck, weapon, bab = declaration(turn)
    for name in turn["targets"]:
        due = combat.morale_trigger(combat.Defender(**records[name]))
        if due:
            refuse(f"morale ({name}, {due}): fused_round.check_morale has no roster or "
                   "kernel step")
    for name in (actor, struck):
        unit = combat.Defender(**records[name])
        if unit.hp <= 0 or unit.nonlethal_condition() == "unconscious":
            refuse(f"{name} is down (0 HP or below, or unconscious): the roster turn ends the "
                   "encounter when a side is down")
    if combat.Defender(**records[actor]).nonlethal_condition() == "staggered":
        # The roster lets a staggered actor take one standard action (3.5e PH
        # p. 146, nonlethal damage); the declaration compiles a full-attack routine,
        # and whether it becomes a single standard-action strike is the
        # owner's call (GM_RULINGS_REQUIRED.md, 8 December 2026).
        refuse(f"{actor} is staggered: the roster turn allows one standard action and the "
               "scene declares a full routine")
    return profile, struck, weapon, bab


def _turn(turn, records, step, seed):
    actor = turn["attacker"]["name"]
    profile, struck, weapon, bab = check_turn_declaration(turn, records)
    state = scene(records[actor], records[struck], profile, bab, seed)
    after, log = step(state, dict(target=struck, main="strike"))
    records[actor] = after["units"][0]["native"]
    records[struck] = after["units"][1]["native"]
    return dict(
        round_number=turn.get("round_number", 1),
        location=turn.get("location", ""),
        attacker_state=records[actor],
        turn_skipped=log["skipped"],
        attacker_name=actor,
        attacker_stance="Guarded",
        stance_note=None,
        weapon=weapon,
        strike_log=[e for e in log["events"] if "attacker" in e and "result" in e],
        defenders={name: records[name] for name in turn["targets"]},
        morale_log=[],
        dice=log["dice"],
        roster=log,
    )


def resolve_round(data, *, python=False):
    """One fused round (``fused_round.py``'s single-round input) as one roster turn.

    ``attacker_state`` is the actor's record when supplied, else a fresh
    ``Defender`` that is not returned. ``seed`` fixes the stream; otherwise
    the turn draws a fresh seed."""
    if data.get("attacker_state") and data["attacker_state"].get("name") != data["attacker"]["name"]:
        raise ValueError("attacker_state must name the actor, separate from targets")
    actor = data.get("attacker_state") or asdict(combat.Defender(data["attacker"]["name"]))
    turn = {k: data[k] for k in ("round_number", "location") if k in data}
    turn.update(attacker=data["attacker"], targets=[t["name"] for t in data["targets"]])
    result = resolve_encounter(
        dict(seed=data.get("seed"), state=[actor, *data["targets"]], turns=[turn]),
        python=python,
    )
    event = result["events"][0]
    if not data.get("attacker_state"):
        event["attacker_state"] = None
    if data.get("seed") is not None:
        event["seed"] = data["seed"]
    return event


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path")
    parser.add_argument("--python", action="store_true",
                        help="rollback: the Python roster resolver instead of the kernel turn")
    args = parser.parse_args(argv)
    with open(args.path, encoding="utf8") as source:
        data = json.load(source)
    # Fails closed (KernelMissing) before anything is printed.
    print(json.dumps(resolve_encounter(data, python=args.python), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
