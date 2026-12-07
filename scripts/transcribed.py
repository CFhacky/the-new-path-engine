"""Reviewed 3.5 adapters. Call only for abilities already granted on a sheet."""

from functools import lru_cache
import json, hashlib
from pathlib import Path

if __package__:
    from .rule_sources import registry
else:
    from rule_sources import registry

PINS = Path(__file__).with_name("transcribed_sources.json")


def digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@lru_cache(maxsize=1)
def sources():
    pins = json.loads(PINS.read_text(encoding="utf8"))
    found = {}
    for row in registry():
        name = row["name"]
        if name not in pins or row["sys"] != "D&D 3.5e" or row["fam"] not in ("feat", "maneuver"):
            continue
        if name in found or digest(row) != pins[name]:
            raise ValueError("ambiguous or changed transcription: " + name)
        found[name] = row
    if found.keys() != pins.keys():
        raise ValueError("missing transcriptions " + str(pins.keys() - found.keys()))
    return found


@lru_cache(maxsize=1)
def maneuver_text_pins():
    return json.loads(PINS.with_name("maneuver_text_pins.json").read_text(encoding="utf8"))


def evidence(name):
    row = sources()[name]
    record = row["record"]
    receipt = dict(
        name=name,
        system=row["sys"],
        book=row["book"],
        page=row["page"],
        sha256=digest(row),
        prerequisite=record.get("prerequisite"),
        timing=record.get("initiation_action"),
        basis=(
            "SRD text with hybrid effects"
            if row["full"]
            else "indexed timing and campaign effect mapping"
        ),
    )

    if name in maneuver_text_pins():
        receipt["ocr_sha256"] = maneuver_text_pins()[name]
        receipt["basis"] = "reviewed OCR and pinned maneuver metadata"
    return receipt


def number(x):
    if type(x) != int:
        raise ValueError("expected integer")
    return x


def stunning_fist(card, *, monk_bonus):
    source = evidence("Stunning Fist")
    classes = card["classes"]
    if type(monk_bonus) != bool or any(number(v) < 0 for v in classes.values()):
        raise ValueError("invalid class levels or grant")
    level = sum(classes.values())
    if card.get("level", level) != level:
        raise ValueError("class levels disagree with total")
    monk = classes.get("monk", 0) if monk_bonus else 0
    if monk_bonus and not monk:
        raise ValueError("missing monk grant")
    wis = number(card["attributes"]["wis"])
    if not monk_bonus and (
        wis < 13
        or number(card["attributes"]["dex"]) < 13
        or number(card["bab"]) < 8
        or "Improved Unarmed Strike" not in card.get("features", [])
    ):
        raise ValueError("Stunning Fist prerequisites unresolved")
    uses = monk + (level - monk) // 4
    if not uses:
        raise ValueError("no daily uses")
    reset_source = {"name": source["name"], "sha256": source["sha256"]}
    pools = dict(
        stun_daily={"max": uses, "reset": "day", "reset_source": reset_source},
        stun_round={"max": 1, "reset": "round", "reset_source": reset_source},
    )
    declaration = dict(
        name="Stunning Fist",
        cost=dict(stun_daily=1, stun_round=1),
        save="fort",
        dc=10 + level // 2 + (wis - 10) // 2,
        immunity="stun",
        effects=[
            dict(op="mod", target="other", stat=k, value=v, until="end", group="stun." + k)
            for k, v in (("skip", 1), ("ac", -2))
        ],
    )
    return pools, declaration


NIGHTMARE_STRIKES = {
    "Sapphire Nightmare Blade": 1,
    "Ruby Nightmare Blade": 2,
    "Diamond Nightmare Blade": 4,
}
WEAPON_STRIKES = frozenset({"Emerald Razor", *NIGHTMARE_STRIKES})


def maneuver(
    name,
    *,
    attack=None,
    concentration=None,
    critical=20,
    confirm=0,
    initiator_level=None,
    dice=None,
    bonus=0,
    multiplier=2,
    power_category=None,
):
    rec = sources()[name]["record"]
    action = rec["initiation_action"]
    if name in WEAPON_STRIKES and action == "1 standard action":
        effect = dict(
            op="profile",
            accuracy=number(attack),
            dice=dice,
            bonus=number(bonus),
            critical=number(critical),
            confirm=number(confirm),
            multiplier=number(multiplier),
        )
        if not isinstance(dice, str) or not dice:
            raise ValueError("strike requires declared weapon damage dice")
        if power_category is not None:
            effect["power_category"] = power_category
        if name == "Emerald Razor":
            effect["touch"] = True
        else:
            effect["nightmare"] = dict(
                concentration=number(concentration), multiplier=NIGHTMARE_STRIKES[name]
            )
        return dict(time="main", prepared=True, effects=[effect])
    if name == "Iron Heart Surge" and action == "1 standard action":
        return dict(
            time="main",
            prepared=True,
            effects=[
                dict(op="purge", groups=["slow", "blind", "silenced", "weakened"]),
                dict(op="mod", stat="accuracy", value=2, until="end", turns=2, group="surge"),
            ],
        )
    if name == "Quicksilver Motion" and action == "1 swift action":
        return dict(
            time="swift",
            prepared=True,
            manual=True,
            stride=True,
            effects=[dict(op="mod", stat="ac", value=0, group="extra-move", until="end")],
        )
    if name == "Punishing Stance" and rec["duration"] == "Stance":
        return dict(
            time="initial",
            effects=[dict(op="mod", stat="ac", value=-2, group="punishing", until="encounter")],
        )
    if action == "1 immediate action":
        if name == "Zephyr Dance":
            return dict(
                time="before", when="would_hit", prepared=True,
                effects=[dict(op="dodge_ac", value=4)],
            )
        if name == "Iron Heart Focus":
            return dict(time="save", prepared=True, effects=[dict(op="reroll")])
        if name == "Moment of Perfect Mind":
            return dict(
                time="pre_save",
                prepared=True,
                will_only=True,
                effects=[dict(op="substitute", value=number(concentration))],
            )
        if name in ("Action Before Thought", "Mind Over Body"):
            return dict(
                time="pre_save", prepared=True,
                save_only={"Action Before Thought": "ref", "Mind Over Body": "fort"}[name],
                effects=[dict(op="substitute", value=number(concentration))],
            )
        if name == "Diamond Defense":
            if number(initiator_level) < 15:
                raise ValueError("Diamond Defense requires initiator level 15")
            return dict(time="pre_save", prepared=True,
                        effects=[dict(op="save_bonus", value=initiator_level)])
        if name == "Wall of Blades":
            return dict(
                time="before",
                when="would_hit",
                prepared=True,
                weapon_counter=True,
                effects=[dict(op="replace_ac", value=f"1d20{number(attack):+d}")],
            )
    if action == "1 standard action" and name in ("Insightful Strike", "Greater Insightful Strike"):
        effect = dict(
            op="profile",
            accuracy=number(attack),
            dice="1d20",
            check_bonus=number(concentration),
            critical=number(critical),
            confirm=number(confirm),
            fury=False,
        )
        if name.startswith("Greater"):
            effect["scale"] = 2
        else:
            effect["bonus"] = 0
        return dict(time="main", prepared=True, effects=[effect])
    if name == "Pearl of Black Doubt" and rec["duration"] == "Stance":
        return dict(
            time="miss",
            free=True,
            melee_trigger="any_reach",
            effects=[dict(op="mod", stat="ac", value=2, until="start", stack=True, group="pearl")],
        )
    raise ValueError("unsupported mapping " + name)


def expand(card):
    """Expand explicit sheet recipes atomically. Never infer grants from a name."""
    from copy import deepcopy

    abilities = card.get("abilities", {})
    if not isinstance(abilities, dict):
        return []
    pending = {}
    pools = deepcopy(card.get("pools", {}))
    used = {}
    for label, raw in abilities.items():
        if not isinstance(raw, dict):
            continue
        if "transcription" in raw:
            if set(raw) - {"transcription", "params"}:
                raise ValueError("unexpected maneuver override")
            name = raw["transcription"]
            if name == "Deflect Arrows":
                pending[label] = deflect_arrows(card, **raw.get("params", {}))
                source = evidence(name)
                expected = dict(
                    max=1,
                    reset="round",
                    reset_source={"name": source["name"], "sha256": source["sha256"]},
                )
                pool = pools.setdefault("deflect", expected)
                if {k: v for k, v in pool.items() if k != "current"} != expected:
                    raise ValueError("invalid Deflect Arrows pool")
            else:
                pending[label] = maneuver(name, **raw.get("params", {}))
            used[name] = evidence(name)
            continue
        for i, e in enumerate(raw.get("effects", []) or []):
            if not isinstance(e, dict):
                continue
            d = e.get("declare")
            if not isinstance(d, dict) or "transcription" not in d:
                continue
            if (
                set(d) != {"transcription", "monk_bonus"}
                or d["transcription"] != "Stunning Fist"
                or e.get("op") != "profile"
                or e.get("ranged")
            ):
                raise ValueError("invalid declaration binding")
            limits, decl = stunning_fist(card, monk_bonus=d["monk_bonus"])
            for k, v in limits.items():
                existing = pools.setdefault(k, v)
                if {a: b for a, b in existing.items() if a != "current"} != v:
                    raise ValueError("conflicting pool " + k)
            pending.setdefault(label, deepcopy(raw))["effects"][i]["declare"] = decl
            used["Stunning Fist"] = evidence("Stunning Fist")
    if pending and card.get("system") not in ("35", "hybrid"):
        raise ValueError("3.5 transcription requires an explicit 35 or hybrid target")
    if pending:
        abilities.update(pending)
        card["pools"] = pools
    return list(used.values())


def deflect_arrows(card, monk_bonus=False):
    sources()["Deflect Arrows"]
    if monk_bonus:
        if card.get("classes", {}).get("monk", 0) < 2:
            raise ValueError("Deflect Arrows monk grant requires Monk 2")
    elif card.get("attributes", {}).get("dex", 0) < 13 or "Improved Unarmed Strike" not in card.get(
        "features", []
    ):
        raise ValueError("Deflect Arrows prerequisites")
    return dict(
        time="before",
        effects=[dict(op="cancel")],
        when="would_hit",
        ranged_trigger=True,
        deflect=True,
        free=True,
        cost={"deflect": 1},
    )


def stance_options(rules):
    """Install mutually exclusive swift changes for a character trained in both stances."""
    pearl = maneuver("Pearl of Black Doubt")
    pearl["unless_effect"] = "punishing"
    rules["Pearl of Black Doubt"] = pearl
    rules["Enter Punishing"] = dict(
        time="swift",
        stance_change="press",
        unless_effect="punishing",
        effects=[dict(op="remove", group="pearl"), *maneuver("Punishing Stance")["effects"]],
    )
    rules["Enter Pearl"] = dict(
        time="swift",
        stance_change="guard",
        requires_effect="punishing",
        effects=[dict(op="remove", group="punishing")],
    )
