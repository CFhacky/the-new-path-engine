"""Dated level-20 regression configurations. See CHARACTERS.md for assumptions."""

import json, argparse
from pathlib import Path
from copy import deepcopy as cp
from exhibition import configure

MODES = [
    "control",
    "hold",
    "luck",
    "monk",
    "reveal",
    "tempest",
    "storm",
    "dream",
    "command",
    "open",
    "pressure",
    "early",
    "twohand",
    "spare",
    "carrier",
    "sovereignty",
]
LIMB = "Arm/Weapon Hand"


def mod(stat, value, **kw):
    return dict(op="mod", stat=stat, value=value, **kw)


def lightning(value):
    return dict(kind="electricity", value=value)


def profile(acc, dice, bonus, critical=20, **kw):
    return dict(op="profile", accuracy=acc, dice=dice, bonus=bonus, critical=critical, **kw)


def rule(time, *effects, **kw):
    return dict(time=time, effects=list(effects), **kw)


def bind_resets(card, table):
    """Attach sourced cadences to the pools the card actually has. A conflict fails."""
    for name, spec in table["pools"].items():
        pool = card.get("pools", {}).get(name)
        if pool is None:
            continue
        if pool.get("reset", spec["reset"]) != spec["reset"]:
            raise ValueError(f"pool {name} declares {pool['reset']}, source says {spec['reset']}")
        pool.update(reset=spec["reset"], reset_source=dict(spec["reset_source"]))


def arik_resets():
    return json.loads((Path(__file__).parent / "arik-reset-sources.json").read_text(encoding="utf8"))


# Owner-supplied value, ruling of 7 December 2026 (GM_RULINGS_REQUIRED.md,
# "Native unarmed Parry"): Arik's unarmed skill is Karate 26.
ARIK_UNARMED_SKILL = 26


def unarmed_parry(skill):
    """Native unarmed Parry: skill / 2 + 3, rounded down (ruled 7 December 2026)."""
    return skill // 2 + 3


def build(arik, rilvyr, mode):
    carrier = mode in ("carrier", "sovereignty")
    sovereign = mode == "sovereignty"
    label = mode
    if carrier:
        mode = "open"
    a, r = configure(arik, rilvyr, "monk" if mode not in ("control", "hold", "luck") else mode)
    for c in (a, r):
        c["scope"] = (
            "Level 20 surface rehearsal / " + label + ". Restricted policy. See exclusions."
        )
    a["natural_limits"] = r["natural_limits"] = True
    a["fatigue_attack_ladder"] = [0, 1, 3]
    # Warblade Uncanny Dodge retains Dex. No Retsu-specific AC is imported.
    r["dex_denial_loss"] = 0
    a.pop("dodge", None)
    a.update(
        native_attributes=dict(dx=17, ht=13),
        # Karate 26: owner ruling, 7 December 2026 (native unarmed Parry 16).
        native_skills={"Karate": 26, "Broadsword": 21, "Two-Handed Sword": 22, "Talons": 22},
        combat_reflexes=0,
    )
    a["notes"] = [
        "Surface sheet 2fbe821484b081a79c20db298627cd04, November level-20 table. Attack totals already include applicable modifiers. Stormheart adds a slot only. Native DX 17 and HT 13 converted from 24 and 16. No extra native Combat Reflexes purchase inferred. Dodge 10 assumes normal speed and no encumbrance.",
        "Parry 13U uses Dodge after commitment. Monk uses native unarmed Parry 16 (Karate 26, owner ruling 7 December 2026); revealed profiles use 14. Reuse penalty four. Switching after loss waits until the next available own turn. No automatic identity inference.",
    ]
    if carrier:
        a["effect_immunities"] = ["magical_paralysis"]
        a.update(
            hp=312,
            max_hp=312,
            ac=35,
            touch=34,
            saves=dict(fort=17, ref=19, will=17),
            attributes=dict(str=32, dex=24, con=22, int=28, wis=22, cha=30),
        )
        a["native_attributes"]["ht"] = 16
        a["notes"].append(
            "Conditional Dark Prince profile overrides base attributes. Converted HT 16, Dodge 11. Assumes carrier bonuses persist for this encounter. No automatic application to the surface profile."
        )
    a["omitted"] = [
        "Movement, grapples, trip, recovery of lost equipment and environmental actions",
        "Other spells, summons, runes, social reactions and contingent immunities",
        "Full reaction priorities, alternative Luck triggers, conditional Sneak Attack and complex artifact riders",
        "Other preparations and persistent campaign costs",
    ]
    a["resistance"].update(fire=30)
    forms = a["forms"] = {
        "narrow": dict(
            defense=13, unbalanced=True, limb=LIMB, lost=dict(disarmed="monk", impaired="monk")
        ),
        "monk": dict(defense=unarmed_parry(ARIK_UNARMED_SKILL)),
        "talons": dict(defense=14, limb=LIMB, lost=dict(impaired="monk")),
        "tempest": dict(
            defense=14,
            limb=LIMB,
            recovery=5,
            lost=dict(impaired="monk", disarmed="monk"),
            choices=["storm"],
        ),
        "storm": dict(
            defense=14,
            limb=LIMB,
            recovery=5,
            phase=50,
            critical_immune=True,
            # Owner ruling 2026-12-07: Storm Form (from the Stormheart Node)
            # persists through a disarm; only Tempest drops.
            lost=dict(impaired="monk", disarmed="storm talons"),
            choices=["tempest"],
        ),
        "storm talons": dict(
            defense=14,
            limb=LIMB,
            phase=50,
            critical_immune=True,
            lost=dict(impaired="monk"),
            choices=["talons"],
        ),
    }
    a["initial_form"] = "narrow"
    if mode in ("reveal", "tempest", "storm", "dream", "command"):
        target = "talons" if mode == "reveal" else "tempest"
        forms["monk"].update(choices=[target], auto=target)
        if mode in ("storm", "dream", "command"):
            forms["tempest"].update(auto="storm")
    if mode in ("storm", "dream", "command"):
        forms["monk"].update(choices=["tempest", "storm"], auto="storm")
    if mode == "open":
        a["initial_form"] = "storm"
        a["contests"]["disarmed"]["defense"] = 31
        forms["monk"].update(choices=["talons"], auto="talons")
    if mode in ("pressure", "early"):
        forms["narrow"].update(
            choices=["talons"],
            auto="talons",
            switch_hp=232 if mode == "early" else 116,
            switch_main=True,
        )
        forms["monk"].update(choices=["talons"], auto="talons")
        for key in ("monk", "talons"):
            forms[key]["protected"] = ["disarmed"]
    if mode == "twohand":
        forms["narrow"].update(defense=14, unbalanced=False)
        a["notes"].append(
            "Two-handed Narrow profile replaces the one-handed assumption. Base Parry 14 and damage bonus 9."
        )
    if mode == "spare":
        forms["narrow"]["spare_defense"] = 14
    old = a["abilities"]
    p = a["pools"]
    decl = old["Monk Ordinary"]["effects"][0].get("declare")
    p["healing"] = {"max": 22}
    rules = a["abilities"] = {}
    if sovereign:
        p["authority"] = {"max": 1}
        rules["Abyssal Sovereignty"] = rule(
            "main",
            mod("sovereignty", 1, until="end", turns=100),
            cost={"authority": 1},
            forms=["storm", "tempest"],
        )
    rules["Stormheart"] = rule("initial", mod("extra", 1, until="encounter"))
    rules["Improved Evasion"] = "Improved Evasion"
    rules["Wholeness"] = rule(
        "main", dict(op="heal", value=22, from_pool="healing"), when="injured", max_current_hp=22
    )
    if mode in ("dream", "command", "open"):
        p.update(souls={"max": 3}, calls={"max": 3}, balor={"max": 1})
        rules["Dream Knowledge"] = rule(
            "swift",
            dict(op="dream_call", target="other"),
            cost=dict(souls=1, calls=1),
            forms=["tempest", "storm"],
        )
    rules["Patient Defense"] = old["Patient Defense"]
    rules["Afterimage"] = old["Afterimage"]
    rules["Legendary Resistance"] = old["Legendary Resistance"]
    if "Good Fortune" in old:
        rules["Good Fortune"] = old["Good Fortune"]
    if mode == "command":
        p["command"] = {"max": 3}
        rules["Cosmic Assertion"] = dict(
            template="Cosmic Assertion",
            fatigue=1,
            # Owner ruling 2026-12-08: Assertion comes from the body, not the
            # blade; a disarm that leaves Storm Form keeps it.
            forms=["tempest", "storm", "storm talons"],
            effects=[
                mod(
                    "skip",
                    1,
                    group="cosmic-halt",
                    target="other",
                    until="end",
                    turns=10,
                    save="will",
                    dc=20,
                )
            ],
        )
    for name in forms:
        storm = name in ("storm", "storm talons")

        def packet(attack):
            x = cp(attack)
            if storm:
                x["touch"] = True
                x.setdefault("riders", []).append(lightning("6d6"))
            return x

        # Owner ruling 2026-12-07 (GM_RULINGS_REQUIRED.md): the Talons are
        # magical, not natural weapons, and take one-handed Power Attack (1:1).
        claw = profile(30, "2d6", 17, riders=[lightning("1d6")], requires_limb=LIMB, power_category="one_hand")
        if decl:
            claw["declare"] = decl
        secondary = dict(claw, accuracy=28, bonus=15, offsets=[0] * 3)
        main = {
            "narrow": profile(31, "1d10", 7, 19, requires_limb=LIMB),
            "monk": profile(24, "1d10", 4),
            "talons": claw,
            "storm talons": claw,
        }.get(
            name,
            profile(
                31, "2d6", 25, 17, riders=[lightning("2d6"), lightning("1d8")], requires_limb=LIMB
            ),
        )
        if name == "narrow" and mode == "twohand":
            main["bonus"] = 9
        if name in ("tempest", "storm"):
            main["primary"] = True
        if carrier:
            if decl:
                decl["dc"] = 26
            claw["bonus"] = 24
            secondary["bonus"] = 18
            if name in ("tempest", "storm"):
                main["bonus"] = 35
            if name == "monk":
                main.update(accuracy=31, bonus=11)
        if name == "monk" and decl:
            main["declare"] = decl
        routine = dict(main, offsets="iterative")
        if name in ("monk", "talons", "storm talons"):
            routine["extra_slots"] = 2
        effects = [routine]
        # Owner ruling 2026-12-08: storm Balor comes from Arik's body, not the
        # blade, so Storm Form keeps it through a disarm with the Talons.
        if name in ("storm", "tempest", "storm talons"):
            if mode in ("dream", "command", "open"):
                rules[name + " Balor"] = rule(
                    "main",
                    packet(dict(main, offsets=[0, -5, -10, -15, 0, 0] * 2)),
                    packet(secondary),
                    forms=[name],
                    requires_effect="dream",
                    cost=dict(balor=1, sovereign=1),
                    fatigue=1,
                )
        if name in ("storm", "tempest"):
            effects = [
                dict(main, offsets=[0, -5, -10, -15]),
                dict(claw, offsets=[0, 0]),
                dict(main, offsets=[0, 0]),
                secondary,
            ]
        rules[name + " routine"] = rule(
            "main",
            *map(packet, effects),
            forms=[name],
            cost={"sovereign": 1} if name in ("storm", "tempest") else {}
        )
        if name in ("talons", "tempest", "storm", "storm talons"):
            rules[name + " Perfect Parry"] = rule(
                "before", dict(op="guard", value=4, reply=packet(claw)), forms=[name]
            )
        rules[name + " response"] = rule("hurt", packet(main), forms=[name], cost={"return": 1})
        rules[name + " Sovereign"] = rule(
            "opponent_end", packet(main), forms=[name], cost={"sovereign": 1}
        )
    rules["Lightning Arsenal at 30 ft"] = rule(
        "main",
        profile(
            28,
            "1d1",
            -1,
            touch=True,
            ranged=True,
            fury=False,
            offsets=[0] * 3,
            riders=[lightning("8d6+6")],
            fatigue_exempt=True,
            max_range=160,
            close_range=30,
            # Owner ruling 2026-12-07: firing into melee costs -4, and
            # Precise Shot does not apply to Lightning Arsenal.
            shoot_into_melee=True,
            precise_shot=False,
        ),
    )
    p["burst"] = {"max": 1}
    rules["Detonation on conductive ground"] = rule(
        "main",
        dict(
            op="energy",
            kind="electricity",
            value="12d6",
            target="other",
            save="ref",
            dc=22,
            half=True,
        ),
        forms=["narrow", "monk", "talons", "tempest"],
        cost={"burst": 1},
    )
    if carrier:
        p["pact"] = {"max": 2}
        rules["Command (halt)"] = rule(
            "main",
            mod(
                "skip",
                1,
                target="other",
                until="end",
                save="will",
                dc=21,
                sr=True,
                cl=2,
                contexts=["spell_or_sla", "enchantment"],
            ),
            cost={"pact": 1},
            manual=True,
        )
        rules["Hellish Rebuke"] = rule(
            "hurt",
            dict(
                op="energy",
                kind="fire",
                target="other",
                value="2d10",
                save="ref",
                dc=21,
                half=True,
                sr=True,
                cl=2,
                contexts=["spell_or_effect"],
            ),
            cost={"pact": 1},
        )
        # Owner ruling 2026-12-08: storm Wave comes from the body, so
        # Storm Form keeps it through a disarm with the Talons.
        for name in ("tempest", "storm", "storm talons"):
            wave = cp(rules[name + " response"]["effects"][0])
            wave["offsets"] = [0] * 6
            rules[name + " Wave (one action)"] = rule("main", wave, forms=[name], manual=True)
    a["policy"] = list(rules)
    bind_resets(a, arik_resets())
    return a, r


def write(folder, mode):
    manifest = json.loads((folder / "party.json").read_text(encoding="utf8"))
    items = manifest["characters"]
    cards = [
        json.loads((folder / x.get("overlay", x["sources"][0])).read_text(encoding="utf8"))
        for x in items
    ]
    out = {}
    for item, card in zip(items, build(*cards, mode)):
        name = "surface-" + mode + "-" + item["id"] + ".json"
        if "overlay" in item:
            item["overlay"] = name
        else:
            item["sources"][0] = name
        out[name] = card
    out["surface-" + mode + ".json"] = manifest
    for name, data in out.items():
        with (folder / name).open("x", encoding="utf8") as stream:
            json.dump(data, stream, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("mode", choices=MODES)
    args = parser.parse_args()
    write(args.folder, args.mode)
