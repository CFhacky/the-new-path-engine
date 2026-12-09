"""Expanded, explicitly scoped pit comparisons using the shared roster."""

import argparse, json, sys, math
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy as cp
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import roster as r, abilities as a, sheets, transcribed, qualification, racial_traits
import kernel_bridge
from surface import arik_resets, bind_resets, build, rule, mod, profile

MANEUVERS = {
    "W": "Wall of Blades",
    "F": "Iron Heart Focus",
    "G": "Greater Insightful Strike",
    "S": "Iron Heart Surge",
    "M": "Moment of Perfect Mind",
    "Q": "Quicksilver Motion",
    "I": "Insightful Strike",
}
SETS = {"default": "P-WFGS", "mind": "P-WGSM", "mobile": "P-WGMQ", "punishing": "D-WFGI"}

ARIK_SHEET = "https://app.notion.com/p/2fbe821484b081a79c20db298627cd04"
ITEM_SOURCES = {
    "Narrow Measure": {
        "name": "Arik level-20 sheet: Narrow Measure always carried",
        "url": ARIK_SHEET,
        "sha256": "048499f26ff92c4cfa4e49ff2293695860e58eedf047c057eee39a4b64c7ea05",
    },
    "Tempest": {
        "name": "Arik level-20 sheet: Tempest real held weapon",
        "url": ARIK_SHEET,
        "sha256": "ae1c3dfaf424d57d74eef8b88514c400bad9154d711d0e445e7cd84ddc80d32e",
    },
}


def held_item(item):
    """Attach independent ownership and action receipts to a held weapon form."""
    quick = qualification.feat_evidence("Quick Draw")
    return {
        "item": item,
        "item_source": dict(ITEM_SOURCES[item]),
        "draw_action": "move",
        "draw_source": quick,
        "stow_action": "move",
        "stow_source": a.action_evidence("sheathe a weapon"),
    }


def prepare(mode, school, source=None, single_check=False, native_patient=False, *, weapon_disarm=False):
    if weapon_disarm and source:
        raise ValueError("weapon disarm requires the dated repository pit sheets")
    carrier = mode == "bound"
    base = "sovereignty" if carrier else "open"
    if source:
        pair = [
            json.loads((source / base / (name + ".json")).read_text(encoding="utf8"))
            for name in ("arik", "rilvyr")
        ]
        cards = [cp(x["overlay"]) for x in pair]
        sources = [x["sources"] for x in pair]
    else:
        folder = Path(__file__).parent
        read = lambda n: json.loads((folder / (n + ".json")).read_text())
        cards = build(read("arik"), read("rilvyr"), base)
        sources = [[cards[0]], [cards[1], read("rilvyr-native")]]
    ar, ri = cards
    if not source:
        ri["training"] = read("rilvyr-training")
        ri["proficiencies"] = {"primary": "Proposed Fighter training in the December pit dossier"}
        ri["feat_selections"] = [
            dict(name=name, choice="primary")
            for name in (
                "Weapon Focus",
                "Weapon Specialization",
                "Greater Weapon Focus",
                "Improved Critical",
                "Greater Weapon Specialization",
            )
        ] + [dict(name="Skill Focus", choice="Concentration")]
        ri["fighter_first_selections"] = [
            dict(level=level, **entry)
            for level, entry in zip((1, 4, 8, 10, 12), ri["feat_selections"][:5])
        ]
        ri["fighter_first_selections"].insert(
            1, dict(level=2, name="Combat Expertise", choice=None)
        )
        ri["fighter_first_selections"].insert(3, dict(level=6, name="Improved Disarm", choice=None))
        ar["proficiencies"] = {"Tempest": "Artifact bond on dated level-20 sheet"}
        ar["feat_selections"] = [
            dict(name=name, choice=choice)
            for name, choice in [
                ("Exotic Weapon Proficiency", "bastard sword"),
                ("Weapon Focus", "bastard sword"),
                ("Weapon Focus", "Tempest"),
                ("Improved Critical", "Tempest"),
            ]
        ]
        # The dossier's duel totals include designated Dodge and active Battle Clarity.
        ri["ac"] -= 1
        ri["touch"] -= 1
        ri["saves"]["ref"] -= 3
        ri.update(warblade_features=["Battle Clarity", "Battle Cunning"], stunned_dex_loss=7)
        ri["passive_feats"] = {"Iron Will": "included"}
        ri["audit_feats"] = [
            "Improved Initiative",
            "Dodge",
            "Mobility",
            "Improved Unarmed Strike",
            "Blind-Fight",
            "Iron Will",
            "Combat Expertise",
            "Improved Disarm",
            "Combat Reflexes",
        ]
        ar.update(per_swing_power_cap=5, slow_fall_ft=50)
        ar["audit_feats"] = [
            "Quick Draw",
            "Improved Unarmed Strike",
            "Improved Grapple",
            "Power Attack",
            "Cleave",
            "Great Cleave",
            "Improved Initiative",
            "Combat Reflexes",
            "Blind-Fight",
            "Point Blank Shot",
            "Precise Shot",
            "Two-Weapon Fighting",
            "Improved Two-Weapon Fighting",
            "Greater Two-Weapon Fighting",
        ]
        ar["passive_feats"] = {"Improved Initiative": "included"}
        ar["effect_immunities"] = sorted(set(ar.get("effect_immunities", [])) | {"poison"})
    for c in cards:
        c.update(scope="Proposed pit trial. See PIT.md for limits.", natural_limits=True)
    ar["omitted"] = [
        "Untranslated spells, artifact triggers, summons, wider grapple options, social reactions and persistent costs"
    ]
    ri["omitted"] = [
        "Partial racial utility effects, social consequences and unmodelled feat contingencies"
    ]
    ar.update(reactions=4)
    aa, rr = ar["abilities"], ri["abilities"]
    if native_patient:
        aa["Patient Defense"] = rule("swift", mod("dodge", 4, until="start"), cost={"ki": 1})
    forms = ar["forms"]
    public = mode in (
        "unarmed",
        "talons",
        "measured",
        "quiet",
        "reveal",
        "recover",
        "lapse",
        "escalate",
        "control",
    )
    if public:
        ar["initial_form"] = "narrow"
    forms["monk"].update(
        choices=["talons", "tempest", "storm"], auto="talons" if mode == "reveal" else "monk"
    )
    if mode not in ("reveal", "lapse", "escalate", "measured"):
        forms["monk"].pop("auto", None)
    elif mode == "escalate":
        forms["monk"]["auto"] = "storm"
    else:
        forms["monk"]["auto"] = "talons"
    if mode == "lapse":
        ar["contests"]["disarmed"].pop("reroll_pool", None)
    if mode in ("unarmed", "talons"):
        ar["initial_form"] = "monk" if mode == "unarmed" else "talons"
    if mode == "control":
        ar["initial_form"] = "talons"
    forms["talons"]["protected"] = ["disarmed"]
    forms["monk"]["protected"] = ["disarmed"]
    forms["narrow"]["choices"] = ["talons", "tempest", "storm"]
    if mode == "layered":
        ar["initial_form"] = "narrow"
        forms["monk"]["auto"] = "storm"
        forms["narrow"].update(auto="storm", switch_hp=174)
    if mode == "measured":
        forms["narrow"].update(auto="talons", switch_hp=116)
    aa["Legendary Resistance"] = dict(template="Legendary Resistance", free=True)
    aa["Afterimage"] = dict(template="Afterimage", additional=True)
    aa["Deflect"] = transcribed.deflect_arrows(ar, monk_bonus=True)
    forms["monk"]["free_hand"] = True
    deflect_source = transcribed.evidence("Deflect Arrows")
    ar["pools"]["deflect"] = {
        "max": 1,
        "reset": "round",
        "reset_source": {
            "name": deflect_source["name"],
            "sha256": deflect_source["sha256"],
        },
    }
    ar["pools"]["command"] = {"max": 3}
    command = mod(
        "skip", 1, group="cosmic-halt", target="other", until="end", turns=10, save="will", dc=20
    )
    aa["Assertion"] = rule(
        "opponent_end", command, cost={"command": 1, "sovereign": 2}, fatigue=1, manual=public
    )
    if mode == "layered":
        # Owner ruling 2026-12-08: Assertion comes from the body, not the blade.
        aa["Assertion"]["forms"] = ["storm", "tempest", "storm talons"]
    aa["Halt"] = rule("main", command, cost={"command": 1}, fatigue=1, manual=True)
    ar["pools"]["pact"] = {"max": 2}
    aa["Rebuke"] = aa.pop(
        "Hellish Rebuke",
        rule(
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
            ),
            cost={"pact": 1},
            manual=True,
        ),
    )
    if not source:
        aa["Rebuke"]["effects"][0].update(dc=16, contexts=["spell_or_effect"])
        aa["Rebuke"]["verbal"] = True
        aa["Pale Rebuke"] = rule("targeted", dict(op="reflect"))
        aa["Insightful Manipulator"] = rule(
            "swift", dict(op="inspect_resistance", target="other"), manual=True, adaptive_use=True
        )
        aa["Pact Command halt"] = rule(
            "main",
            mod(
                "forgo_turn",
                1,
                group="command-halt",
                target="other",
                until="end",
                save="will",
                dc=16,
                sr=True,
                cl=2,
                condition="mind_affecting",
                reflect_tag="command",
                contexts=["enchantment", "spell_or_effect"],
            ),
            cost={"pact": 1},
            manual=True,
            verbal=True,
            spoken_command=True,
        )
        for name, uses in [("Balor wings", 3), ("Pauldron wings", 1)]:
            ar["pools"][name] = {"max": uses}
            aa[name] = rule(
                "main",
                mod("flight", 60, group="wings", until="end", turns=100),
                cost={name: 1},
                manual=True,
                unless_effect="wings",
            )
        aa["Eldritch Blast"] = rule(
            "main",
            profile(
                22,
                "1d6",
                0,
                touch=True,
                ranged=True,
                max_range=60,
                point_blank=True,
                ray_cl=2,
                fury=False,
                # Owner ruling 2026-12-07: Precise Shot binds to the blast,
                # removing only the -4 for firing into melee.
                shoot_into_melee=True,
            ),
            manual=public,
        )
        # The Node pays ki. Timing still consumes the swift action.
        patient = (
            cp(a.BUILTINS["Patient Defense"])
            if isinstance(aa["Patient Defense"], str)
            else aa["Patient Defense"]
        )
        patient["cost"] = {}
        aa["Patient Defense"] = patient
    for form in forms:
        hit = aa[form + " response"]["effects"][0]
        single = cp(hit)
        aa[form + " single"] = rule("main", single, forms=[form])
        aa[form + " response"]["melee_trigger"] = True
        hit.update(best_pair=True, precision="4d6")
        for name in (
            form + " routine",
            form + " response",
            form + " Sovereign",
            form + " single",
            form + " Balor",
        ):
            for e in aa.get(name, {}).get("effects", []):
                e["bypass_electric"] = True
    aa["Lightning Arsenal at 30 ft"]["effects"][0]["bypass_electric"] = True
    aa["Lightning Arsenal at 30 ft"]["effects"][0]["close_range"] = 30
    ar["effect_immunities"] = sorted(set(ar.get("effect_immunities", [])) | {"trip"})
    ar["grapple"] = 28
    ri["grapple"] = 25
    for ability in aa.values():
        if not isinstance(ability, dict):
            continue
        for e in ability.get("effects", []):
            if e.get("primary"):
                e["contact"] = [
                    dict(
                        op="energy",
                        kind="electricity",
                        value="1d6",
                        radius=10,
                        target="other",
                        ignore_immunity=True,
                    ),
                    dict(
                        op="energy",
                        kind="electricity",
                        value="13d6",
                        secondary="6d6",
                        radius=30,
                        center="other",
                        limit=14,
                        target="other",
                        ignore_immunity=True,
                        sr=True,
                        cl=13,
                        save="ref",
                        dc=28,
                        half=True,
                    ),
                ]
    aa["Detonation on conductive ground"]["effects"][0].update(radius=20, ignore_immunity=True)
    attack = cp(aa["talons single"]["effects"][0])
    grasp = dict(
        op="hold",
        target="other",
        bonus=23,
        escape=18,
        recharge="1d4",
        pulse=dict(
            op="energy", target="other", kind="electricity", value="2d6", ignore_immunity=True
        ),
    )
    aa["Grasp"] = rule(
        "main",
        dict(attack, contact=[grasp]),
        forms=["talons"],
        requires_free=True,
        manual=mode != "control",
        provokes="grapple foe (grab, grapple, damage, or pin)",
        opportunity_exemption="Improved Grapple",
    )
    ar["pools"]["rend"] = {"max": 1}
    aa["Rend"] = rule(
        "main",
        dict(op="energy", target="other", kind="physical", value="4d8"),
        dict(op="energy", target="other", kind="electricity", value="4d8", ignore_immunity=True),
        mod("skip", 1, target="other", until="end", save="fort", dc=22),
        holding=True,
        cost={"rend": 1},
        forms=["talons"],
    )
    aa["Trip"] = rule(
        "main",
        profile(
            28,
            "1d1",
            -1,
            touch=True,
            fury=False,
            contact=[dict(op="trip", target="other", bonus=8, follow=attack)],
        ),
        forms=["talons"],
        manual=True,
    )
    aa["Paired Narrow"] = rule(
        "main",
        profile(29, "1d10", 7, 19, offsets="iterative"),
        dict(attack, accuracy=28, bonus=15, offsets=[0, -5, -10]),
        forms=["narrow"],
        manual=True,
    )
    aa["Kicks and Talons"] = rule(
        "main",
        dict(cp(aa["monk single"]["effects"][0]), offsets="iterative", extra_slots=1),
        dict(attack, offsets=[0, 0]),
        dict(attack, accuracy=28, bonus=15, offsets=[0, 0, 0]),
        cost={"sovereign": 1},
        forms=["talons"],
        manual=True,
    )
    aa["Shadow Arts darkness"] = rule(
        "main", dict(op="mod", stat="ac", value=0, group="shadow-field", until="end"), manual=True
    )
    # Keep a body transformation separate from possession of the actual artifact.
    for form in ("tempest", "storm"):
        forms[form].update(held_item("Tempest"))
    forms["storm"]["lost"]["disarmed"] = "storm talons"
    forms["storm talons"] = dict(
        defense=14,
        phase=50,
        critical_immune=True,
        limb="Arm/Weapon Hand",
        lost=dict(impaired="monk"),
        protected=["disarmed"],
        choices=["talons"],
    )
    for suffix in ("routine", "single", "response", "Sovereign", "Perfect Parry"):
        copy = cp(aa["talons " + suffix])
        copy["forms"] = ["storm talons"]
        for e in copy["effects"]:
            hit = e.get("reply", e)
            hit["touch"] = True
            hit.setdefault("riders", []).append(dict(kind="electricity", value="6d6"))
        aa["storm talons " + suffix] = copy
    if public:
        for n in ("Lightning Arsenal at 30 ft", "Detonation on conductive ground"):
            aa[n]["manual"] = True
        aa["Afterimage"] = dict(template="Afterimage", manual=True)
    for form in ("monk", "talons", "storm talons"):
        aa[form + " routine"]["effects"][0]["flurry_slots"] = [0, 1]
    for suffix in ("routine", "single"):
        aa["monk " + suffix].update(
            provokes="attack (unarmed)",
            opportunity_exemption="Improved Unarmed Strike",
        )
    for form in ("tempest", "storm"):
        aa[form + " routine"]["effects"][1]["flurry_slots"] = [0, 1]
    aa["Kicks and Talons"]["effects"][1]["flurry_slots"] = [0, 1]
    if not source:
        for idx, label, name, level, rounds in [
            (0, "Shadow Arts darkness", "Darkness", 11, 110),
            (0, "Shadow Arts silence", "Silence", 11, None),
            (0, "Shadow Arts passage", "Pass without Trace", 11, None),
            (0, "Darkness invocation", "Darkness", 2, None),
            (1, "Drow darkness", "Darkness", 20, None),
            (1, "Dancing Lights", "Dancing Lights", 20, None),
            (1, "Faerie Fire", "Faerie Fire", 20, None),
        ]:
            cost = {}
            if idx:
                cards[idx].setdefault("pools", {})[label] = racial_traits.daily_pool(
                    "drow", name
                )
                cost = {label: 1}
            activation = {}
            if idx:
                activation = dict(
                    activation="spell_like",
                    spell_level={"Darkness": 2, "Dancing Lights": 0, "Faerie Fire": 1}[name],
                )
            cards[idx]["abilities"][label] = dict(
                transcription=name,
                params=dict(level=level, cost=cost, rounds=rounds, **activation),
            )
        if carrier:
            _, derived_stun = transcribed.stunning_fist(ar, monk_bonus=True)
            for rule_spec in aa.values():
                if not isinstance(rule_spec, dict):
                    continue
                for effect in rule_spec.get("effects", []):
                    if effect.get("declare", {}).get("name") == "Stunning Fist":
                        effect["declare"]["dc"] = derived_stun["dc"]
    # Prioritize the eligible counter before Afterimage. Prefer full routines when adjacent.
    if not source:
        for label, spec in aa.items():
            category = {"monk": "unarmed", "narrow": "one_hand"}.get(label.split()[0])
            if label.split()[0] in ("tempest", "storm"):
                for effect in spec.get("effects", []):
                    if effect.get("op") == "profile" and effect.get("primary"):
                        effect["power_category"] = "two_hand"
            if category:
                for effect in spec.get("effects", []):
                    if effect["op"] == "profile" and not effect.get("ranged"):
                        effect["power_category"] = category
        aa["Paired Narrow"]["effects"][0]["power_category"] = "one_hand"
        aa["Kicks and Talons"]["effects"][0]["power_category"] = "unarmed"
        narrow = forms["narrow"]
        narrow.update(held_item("Narrow Measure"))
        both = cp(narrow)
        both.update(defense=14, unbalanced=False, free_hand=False)
        forms["Narrow both"] = both
        narrow["choices"].append("Narrow both")
        both["choices"].append("narrow")
        narrow["grips"] = ["Narrow both"]
        both["grips"] = ["narrow"]
        for suffix in ("routine", "single", "response", "Sovereign"):
            variant = cp(aa["narrow " + suffix])
            variant["forms"] = ["Narrow both"]
            for effect in variant["effects"]:
                if effect.get("op") == "profile":
                    effect["bonus"] += 2
                    effect["power_category"] = "two_hand"
            aa["Narrow both " + suffix] = variant
    bind_resets(ar, arik_resets())
    first = [
        n
        for n in (
            "Abyssal Sovereignty",
            "Assertion",
            "Wholeness",
            "Dream Knowledge",
            "Rend",
            "Grasp",
        )
        if n in aa
    ]
    first += [
        k for k in aa if k.endswith(" response") or k.endswith(" Balor") or k.endswith(" routine")
    ]
    ar["policy"] = first + [k for k in aa if k not in first]
    if source:
        rr["Pearl of Black Doubt"] = dict(template="Pearl of Black Doubt")
        rr["Wall of Blades"]["when"] = "would_hit"
    rr["Escape"] = rule("main", dict(op="release"), held=True)
    rr["Single"] = rule("main", profile(30, "1d8", 12, 17, confirm=3, power_category="one_hand"))
    rr["Reserve"] = rule(
        "main", profile(27, "1d6", 7, confirm=3, offsets="iterative", power_category="light"), manual=True
    )
    for label in ("Ordinary", "Single", "Reserve"):
        rr[label]["melee_attack_action"] = True
    stance, chosen = SETS.get(school, school).split("-")
    if (
        stance not in ("P", "D")
        or len(chosen) != 4
        or len(set(chosen)) != 4
        or not set(chosen) <= MANEUVERS.keys()
    ):
        raise ValueError("invalid preparation")
    if source:
        rr["Iron Heart Surge"] = transcribed.maneuver("Iron Heart Surge")
        rr["Moment of Perfect Mind"] = transcribed.maneuver("Moment of Perfect Mind", concentration=31)
        rr["Quicksilver Motion"] = transcribed.maneuver("Quicksilver Motion")
        rr["Insightful Strike"] = transcribed.maneuver(
            "Insightful Strike", attack=30, concentration=31, critical=17, confirm=3
        )
        for key, name in MANEUVERS.items():
            if key not in chosen:
                del rr[name]
        if stance == "D":
            del rr["Pearl of Black Doubt"]
            rr["Punishing Stance"] = transcribed.maneuver("Punishing Stance")
    else:
        selection = read("rilvyr-preparation")["warblade_preparation"]
        selection["readied"] = [MANEUVERS[key] for key in chosen]
        selection["stance"] = "Punishing Stance" if stance == "D" else "Pearl of Black Doubt"
        qualification.prepare_repertoire(ri, selection)
    first = [
        k
        for k in (
            "Escape",
            "Iron Heart Surge",
            "Combat Familiarity",
            "Greater Insightful Strike",
            "Insightful Strike",
            "Ordinary",
        )
        if k in rr
    ]
    if single_check:
        for key in ("Insightful Strike", "Greater Insightful Strike"):
            if key in rr:
                rr[key]["effects"][0]["multiplier"] = 1
    if weapon_disarm:
        ri["initial_form"] = "widow"
        ri["forms"] = {
            "widow": {
                "item": "Widow's Allowance", "lost": {"disarmed": "empty", "impaired": "empty"},
                "limb": "Arm/Weapon Hand",
            },
            "empty": {"defense": 0, "choices": ["reserve_sword"]},
            "reserve_sword": {
                "item": "The Second Solicitor", "defense": 13,
                "lost": {"disarmed": "empty", "impaired": "empty"},
                "limb": "Arm/Weapon Hand", "draw_action": "move",
                "draw_source": a.action_evidence("draw a weapon"),
            },
        }
        # The proposed primary attack totals are for the longsword in one hand.
        # Do not retain an executable weapon attack after the sword is dropped.
        for label, spec in rr.items():
            if label in {"Wall of Blades", "Combat Familiarity"} or (
                isinstance(spec, dict) and any(e["op"] == "profile" for e in spec.get("effects", []))
            ):
                spec["forms"] = ["widow"]
        rr["Reserve"].update(forms=["reserve_sword"], manual=False)
        rr["Reserve single"] = rule(
            "main", dict(rr["Reserve"]["effects"][0], offsets=[0]), forms=["reserve_sword"]
        )
        rr["Unarmed strike (lethal)"] = rule(
            "main", profile(25, "1d3", 5, power_category="unarmed"),
            forms=["empty"], manual=True, melee_attack_action=True,
            provokes="attack (unarmed)", opportunity_exemption="Improved Unarmed Strike",
        )
        rr["Unarmed strike (restrained)"] = cp(rr["Unarmed strike (lethal)"])
        rr["Unarmed strike (restrained)"]["manual"] = False
        rr["Unarmed strike (restrained)"]["effects"][0]["nonlethal_packets"] = ["base", "fury"]
        rr["Weapon Disarm"] = rule(
            "main", dict(op="disarm", target="other"), manual=True, forms=["widow"]
        )
    ri["policy"] = first + [k for k in rr if k not in first]
    if not source:
        # Preserve provenance for composed rules and scenario overrides on reload.
        ar["reference_pins"] = {
            n: transcribed.evidence(n)["sha256"] for n in ("Stunning Fist", "Deflect Arrows")
        }
        ri["reference_pins"] = {
            n: transcribed.evidence(n)["sha256"]
            for n in [*rr, "Punishing Stance"]
            if n in transcribed.sources()
        }
    reports = [
        a.validate(sheets.compile_sheet(src, c if source else None))
        for src, c in zip(sources, cards)
    ]
    for rep in reports:
        if not rep["ready"]:
            raise ValueError(rep["errors"])
    return reports


RATIFIED_DEATH_THROES_RULING = "GM_RULINGS_REQUIRED Death Throes scene terms, ratified 7 December 2026"
OMITTED_DEATH_THROES = "comparison run: Death Throes left unresolved (--omit-death-throes)"


# The owner ruled Con 22 (the bound card's) for the DC on 7 December 2026.
RULED_DEATH_THROES_CON = 22


def ratified_death_throes(report):
    """The owner's ruled Death Throes terms (7 December 2026): a Reflex save
    against 10 + half Hit Dice + Con modifier by every creature in the burst,
    half on a success, the odd point to fire. HD 20 and the ruled Con 22 give
    DC 26 on every pit card."""
    card = report["card"]
    dc = 10 + sum(card["classes"].values()) // 2 + (RULED_DEATH_THROES_CON - 10) // 2
    return dict(save="ref", dc=dc, targets="burst", success="half", odd_to="fire")


def actors(reports, gap, death_throes=None, omit_death_throes=False):
    people = [
        dict(
            id="Arik",
            team="Arik",
            living=True,
            languages=["Undercommon"],
            position=[0, 0, 0],
            speed=70,
            mobility={"storm": {"fly": 120}, "storm talons": {"fly": 120}},
            darkvision=120,
            shadow_step=90,
            fields=reports[0].get(
                "fields", {"Shadow Arts darkness": dict(half=[20] * 3, tags=["dark"], rounds=110)}
            ),
            standard=[
                n
                for n in reports[0]["rules"]
                if n.endswith(" single")
                or n
                in (
                    "Shadow Arts darkness",
                    "Shadow Arts silence",
                    "Shadow Arts passage",
                    "Eldritch Blast",
                    "Pact Command halt",
                    "Darkness invocation",
                    "Balor wings",
                    "Pauldron wings",
                    "Wholeness",
                    "Halt",
                    "Detonation on conductive ground",
                    "Rend",
                    "Trip",
                    "Grasp",
                    "storm Wave (one action)",
                    "tempest Wave (one action)",
                    "storm talons Wave (one action)",
                )
            ],
            opportunity={
                "narrow": "narrow single",
                "Narrow both": "Narrow both single",
                "monk": "monk single",
                "talons": "talons single",
                "tempest": "tempest single",
                "storm": "storm single",
                "storm talons": "storm talons single",
            },
            ranges={
                **({"Pact Command halt": 30} if "Pact Command halt" in reports[0]["rules"] else {}),
                "Rebuke": 60,
                "Rend": 5,
                "Assertion": 60,
                "Halt": 60,
                "Detonation on conductive ground": 20,
            },
            requires_ground={"Detonation on conductive ground": "conductive"},
            omitted_lethal_triggers={},
        ),
        dict(
            id="Rilvyr",
            team="Rilvyr",
            **({"dodge_target": "Arik"} if reports[1]["card"].get("warblade_features") else {}),
            living=True,
            languages=["Undercommon"],
            position=[gap, 0, 0],
            speed=30,
            fields=reports[1].get("fields", {}),
            spells={
                label: dict(level=level, concentration=reports[1]["card"]["skills"]["Concentration"])
                for label, level in (
                    ("Drow darkness", 2),
                    ("Dancing Lights", 0),
                    ("Faerie Fire", 1),
                )
                if label in reports[1]["rules"]
            },
            ranges={"Faerie Fire": 1200} if "Faerie Fire" in reports[1]["rules"] else {},
            darkvision=120,
            standard=[
                n
                for n in (
                    "Drow darkness",
                    "Dancing Lights",
                    "Faerie Fire",
                    "Single",
                    "Greater Insightful Strike",
                    "Insightful Strike",
                    "Iron Heart Surge",
                )
                if n in reports[1]["rules"]
            ],
            opportunity="Single",
        ),
    ]
    if "Weapon Disarm" in reports[1]["rules"]:
        grips = {"one_hand", "two_hand", "light"}
        arik = reports[0]
        profiles = {}
        for form, spec in arik["card"].get("forms", {}).items():
            effects = arik["rules"].get(form + " single", {}).get("effects", [])
            if not spec.get("item") or "disarmed" not in spec.get("lost", {}) or not effects:
                continue
            profile = effects[0]
            if profile.get("power_category") in grips:
                profiles[form] = dict(attack=profile["accuracy"], grip=profile["power_category"])
        people[0].update(disarm_size=0, disarm_profiles=profiles)
        primary = reports[1]["rules"]["Single"]["effects"][0]
        reserve = reports[1]["rules"]["Reserve single"]["effects"][0]
        people[1].update(
            disarm_size=0,
            disarm_profiles={
                "widow": dict(attack=primary["accuracy"], grip="one_hand"),
                "reserve_sword": dict(attack=reserve["accuracy"], grip="light"),
            },
            opportunity={"widow": "Single", "reserve_sword": "Reserve single",
                         "empty": "Unarmed strike (restrained)"},
        )
        people[1]["standard"].extend(["Reserve single", "Unarmed strike (lethal)", "Unarmed strike (restrained)"])
    if "Death Throes" in reports[0]["card"].get("lethal_triggers", {}):
        if omit_death_throes:
            people[0]["omitted_lethal_triggers"]["Death Throes"] = OMITTED_DEATH_THROES
        else:
            binding = ratified_death_throes(reports[0]) if death_throes is None else death_throes
            people[0]["lethal_bindings"] = {"Death Throes": cp(binding)}
    return people


# Skill tiers (owner ruling, 7 December 2026): novice plays sheet order,
# middle is the plain adaptive ranking, veteran the cautious ranking.
TIERS = {"novice": None, "middle": 1, "veteran": 2}


def settings(s, adaptive, revision, caution, familiar, skill):
    """Per-fighter policy settings, written only when given.

    ``revision`` is 1, 2 or a mapping of actor IDs to 1 or 2; ``caution`` maps
    actor IDs to 0 (neutral) or -1 (slightly lower); ``familiar`` maps an actor
    ID to the opponents it already knows; ``skill`` maps every actor ID to a
    tier and replaces ``adaptive`` and ``revision``.
    """
    if skill is not None:
        ids = [x["id"] for x in s["actors"]]
        if set(skill) != set(ids) or not set(skill.values()) <= set(TIERS):
            raise ValueError("a skill tier for every fighter")
        adaptive = [k for k, x in enumerate(ids) if TIERS[skill[x]]]
        revision = {x: TIERS[t] or 1 for x, t in skill.items()}
    if adaptive or skill is not None:
        s.update(adaptive=adaptive, tactics_revision=r.per_actor(
            revision, s["actors"], (1, 2), 1, "unsupported tactical revision"))
    if caution is not None:
        s["caution"] = r.per_actor(caution, s["actors"], (-1, 0), 0, "unsupported caution")
    if familiar is not None:
        r.familiarize(s, familiar)


def fight(
    reports,
    mode,
    school,
    gap,
    seed,
    *,
    adaptive=False,
    trace=False,
    zones=None,
    revision=1,
    delay_stun=False,
    reserve_save=False,
    stun_duration="next_target_end",
    death_throes=None,
    omit_death_throes=False,
    kernel=True,
    caution=None,
    familiar=None,
    skill=None,
):
    """A scripted pit fight: (final state, turn logs).

    By default every turn runs on the Rust kernel turn (``kernel_bridge.turn``
    in a ``kernel_bridge.session``: the open kernel, else the release build),
    rolling the reference's seeded dice: the same fight, data for data, with
    no Python fallback. A missing kernel raises
    ``kernel_bridge.KernelMissing``. The kernel keeps the compiled sheets
    between turns, and the returned mappings keep the kernel's key order.
    ``kernel=False`` is the explicit rollback to the Python roster resolver.
    """
    s = r.start(reports, actors(reports, gap, death_throes, omit_death_throes), seed, True, zones=zones)
    if stun_duration not in ("current", "next_target_end"):
        raise ValueError("unknown stun duration")
    if stun_duration == "current":
        # The ruled default (7 December 2026) is next_target_end; the key is
        # written only for the paired comparison.
        s["stun_duration"] = stun_duration
    if reserve_save:
        s["reserve_save"] = [1]
    if delay_stun:
        s["delay_stun"] = [0]
    settings(s, adaptive, revision, caution, familiar, skill)
    if trace:
        s["trace_choices"] = True
    logs = []
    with kernel_bridge.session() if kernel else nullcontext():
        while not s["winner"] and s["index"] < 120:
            t = r.Turn(s)
            plan = choose(t, mode, logs)
            if kernel:
                s, log = kernel_bridge.turn(s, plan, shared_sheets=True, ordered=False)
            else:
                log = t.run(plan)
            logs.append(log)
    return s, logs


def setup(
    reports,
    gap,
    seed,
    *,
    adaptive=False,
    trace=False,
    zones=None,
    revision=1,
    death_throes=None,
    omit_death_throes=False,
    caution=None,
    familiar=None,
    skill=None,
):
    """The opening state of ``fight``, for callers that step it themselves."""
    s = r.start(reports, actors(reports, gap, death_throes, omit_death_throes), seed, True, zones=zones)
    settings(s, adaptive, revision, caution, familiar, skill)
    if trace:
        s["trace_choices"] = True
    return s


def choose(t, mode, logs):
    """The pit's scripted declaration for the turn ``t`` is about to run."""
    s = t.s
    i = t.i
    x = t.people[i]["position"][0]
    y = t.people[1 - i]["position"][0] if t.sees(i, 1 - i) else x
    plan = {}
    if (
        abs(x - y) > 5
        and not t.u[i].get("prone")
        and "held_by" not in t.u[i]
        and "holding" not in t.u[i]
    ):
        travel = min(abs(x - y) - 5, 60 if i else 70)
        plan["move"] = [x + int(math.copysign(travel, y - x)), 0, 0]
        if (
            i
            and "Quicksilver Motion" in t.rules[i]
            and not t.u[i]["swift_debt"]
            and "Quicksilver Motion" not in t.u[i]["spent"]
        ):
            plan["stride"] = "Quicksilver Motion"
    if (
        not i
        and mode == "recover"
        and "narrow" in s.get("dropped", {}).get("Arik", {})
        and not t.d[i].crippled
    ):
        plan = dict(retrieve="narrow")
    if (
        not i
        and "storm" in s.get("dropped", {}).get("Arik", {})
        and not t.d[i].crippled
        and not plan
        and math.dist(t.people[i]["position"], s["dropped"]["Arik"]["storm"]) <= 5
    ):
        plan = dict(retrieve="storm", main="storm single")
    if t.adaptive(i) and "move" in plan and not t.u[i]["swift_debt"] and t.sees(i, 1 - i):
        origin = t.people[i]["position"]
        dest = plan["move"]
        if (
            0 < math.dist(origin, dest) <= t.people[i].get("shadow_step", 0)
            and all("dark" in r.terrain.tags(t.zones, p) for p in (origin, dest))
            and not r.terrain.tags(t.zones, dest).intersection({"solid", "barrier"})
            and r.terrain.clear(t.zones, origin, dest, {"no_teleport"})
        ):
            plan = dict(shadow=dest)
    if (
        i == 1 and not plan and "Reserve single" in t.rules[i]
        and t.u[i].get("form") == "empty"
        and t.sees(i, 0)
        and math.dist(t.people[i]["position"], t.people[0]["position"])
            <= t.people[i].get("reach", 5)
        and "Arm/Weapon Hand" not in t.d[i].crippled
        and "reserve_sword" not in s.get("dropped", {}).get("Rilvyr", {})
    ):
        main = "pass" if t.d[i].nonlethal_condition() == "staggered" else "Reserve single"
        plan = dict(form="reserve_sword", main=main, target="Arik")
    if (
        i == 1 and not plan and "Weapon Disarm" in t.rules[i]
        and t.u[i]["form"] in t.rules[i]["Weapon Disarm"]["forms"]
        and t.disarm_available(i, 0)
        and not any(
            e.get("ability") == "Weapon Disarm"
            for turn in logs for e in turn["events"]
        )
    ):
        plan = dict(main="Weapon Disarm", target="Arik")
    return plan


def monk_audit(logs):
    tally = Counter()
    for turn in logs:
        for e in turn["events"]:
            method = e.get("active_defense")
            if method and e.get("target") == "Arik":
                tally[method] += 1
                if e.get("defended"):
                    tally[method + " success"] += 1
            if e.get("flurry") and e.get("attacker") == "Arik":
                tally["Flurry attacks"] += 1
                if e.get("damage_dealt"):
                    tally["Flurry damaging"] += 1
            if e.get("ability") == "Stunning Fist":
                tally["Stunning Fist"] += 1
                tally["Stun " + e["result"]] += 1
            if e.get("ability") == "Patient Defense":
                tally["Patient Defense"] += 1
    return dict(tally)


def batch(
    mode,
    school,
    gap,
    count,
    seed,
    source,
    out,
    single_check=False,
    native_patient=False,
    *,
    death_throes=None,
    omit_death_throes=False,
    adaptive_v2=False,
    weapon_disarm=False,
    kernel=True,
):
    """``count`` pit fights from ``seed``, written to ``out``; the summary.

    The fights run on the kernel turn in one kernel session (fail closed);
    ``kernel=False`` is the explicit Python rollback."""
    reports = prepare(mode, school, source, single_check, native_patient, weapon_disarm=weapon_disarm)
    with kernel_bridge.session() if kernel else nullcontext():
        return _batch(reports, mode, school, gap, count, seed, out, single_check, native_patient,
                      death_throes, omit_death_throes, adaptive_v2, weapon_disarm, kernel)


def _batch(reports, mode, school, gap, count, seed, out, single_check, native_patient,
           death_throes, omit_death_throes, adaptive_v2, weapon_disarm, kernel):
    records = []
    results = Counter()
    scoped = Counter()
    omissions = Counter()
    monk = Counter()
    triggers = Counter()
    weapon_contests = Counter()
    examples = {}
    for n in range(seed, seed + count):
        state, logs = fight(
            reports,
            mode,
            school,
            gap,
            n,
            death_throes=death_throes,
            omit_death_throes=omit_death_throes,
            adaptive=adaptive_v2,
            revision=2 if adaptive_v2 else 1,
            kernel=kernel,
        )
        winner = state["winner"] or "unresolved"
        results[winner] += 1
        disarmed = False
        used = set()
        for turn in logs:
            for e in turn["events"]:
                if e.get("changed") and e.get("opening") == "disarmed":
                    disarmed = True
                if e.get("disarm") in ("attempt", "counter", "interrupted"):
                    weapon_contests[e["disarm"]] += 1
                    if e.get("success"):
                        weapon_contests["success"] += 1
                if "ability" in e:
                    used.add(e["ability"])
                if "lethal_trigger" in e:
                    used.add(e["lethal_trigger"])
                if "survival" in e:
                    used.add(e["survival"])
                if "transition" in e:
                    used.add("to " + e["transition"])
                if "damage_pairs" in e:
                    used.add("Ruffian roll")
        missing = sorted(
            {
                e["lethal_trigger_omitted"]
                for t in logs
                for e in t["events"]
                if "lethal_trigger_omitted" in e
            }
        )
        omissions.update(missing)
        outcome = "pending_lethal_resolution" if missing else winner
        scoped[outcome] += 1
        tally = monk_audit(logs)
        monk.update(tally)
        triggers.update(sorted(used))
        if disarmed:
            results["disarmed_then_" + winner] += 1
        records.append(
            dict(
                seed=n,
                winner=winner,
                scoped_outcome=outcome,
                omitted_lethal_triggers=missing,
                round=logs[-1]["round"],
                hp=[u["native"]["hp"] for u in state["units"]],
                disarmed=disarmed,
                monk=tally,
                used=sorted(used),
            )
        )
        key = winner + ("-disarmed" if disarmed else "")
        if key not in examples:
            examples[key] = dict(seed=n, logs=logs)
    label = f"{mode}-{school}-{gap}"
    (out / (label + ".json")).write_text(
        json.dumps(
            dict(
                sheets=reports,
                actors=actors(reports, gap, death_throes, omit_death_throes),
                adaptive_v2=adaptive_v2,
                weapon_disarm=weapon_disarm,
                examples=examples,
                records=records,
            ),
            indent=2,
        )
    )
    return dict(
        native_patient=native_patient,
        single_check=single_check,
        mode=mode,
        school=school,
        gap=gap,
        count=count,
        seed=seed,
        results=dict(results),
        outcomes_accounting_for_omissions=dict(scoped),
        bouts_with_omission=dict(omissions),
        monk=dict(monk),
        adaptive_v2=adaptive_v2,
        weapon_disarm=weapon_disarm,
        weapon_contests=dict(weapon_contests),
        death_throes=None if omit_death_throes else (
            ratified_death_throes(reports[0]) if death_throes is None else death_throes
        ),
        used=dict(triggers),
    )


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--python", action="store_true",
                   help="rollback: run the Python roster resolver instead of the kernel turn")
    p.add_argument("--source", type=Path)
    p.add_argument(
        "--native-patient",
        action="store_true",
        help="Test Patient Defense on native Dodge instead of AC",
    )
    p.add_argument(
        "--single-check",
        action="store_true",
        help="No outcome change: substituted damage applies once on a critical by owner ruling (7 December 2026)",
    )
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--count", type=int, default=100)
    p.add_argument(
        "--cases",
        nargs="+",
        default=[
            "quiet:default:5",
            "reveal:default:5",
            "recover:default:5",
            "open:default:5",
            "open:mind:5",
            "bound:mind:5",
            "open:mobile:30",
            "quiet:punishing:5",
            "lapse:default:5",
            "escalate:default:5",
            "control:default:5",
            "measured:default:5",
            "bound:default:5",
            "layered:default:5",
        ],
    )
    p.add_argument("--adaptive-v2", action="store_true", help="Use revision 2 for both actors")
    p.add_argument("--weapon-disarm", action="store_true", help="Use the proposed dated weapon disarm fixture")
    p.add_argument("--death-throes", type=Path, help="Private JSON scene binding overriding the ratified terms")
    p.add_argument(
        "--omit-death-throes",
        action="store_true",
        help="Leave Death Throes unresolved, as before the 7 December 2026 ruling",
    )
    args = p.parse_args(argv)
    if args.death_throes and args.omit_death_throes:
        p.error("--death-throes and --omit-death-throes conflict")
    binding = None
    if args.death_throes:
        binding = sheets.decode(args.death_throes.read_text(encoding="utf8"))
        if not isinstance(binding, dict):
            p.error("Death Throes requires a scene binding object")
    if args.count < 1:
        p.error("count must be positive")
    if not args.python:
        kernel_bridge.executable()  # fail closed before writing anything
    args.out.mkdir()
    with (args.out / "summary.jsonl").open("w") as stream:
        for case in args.cases:
            m, k, g = case.split(":")
            if m not in (
                "layered",
                "measured",
                "quiet",
                "reveal",
                "recover",
                "open",
                "bound",
                "lapse",
                "escalate",
                "control",
                "unarmed",
                "talons",
            ):
                raise ValueError(case)
            from itertools import combinations

            schools = (
                [
                    st + "-" + "".join(keys)
                    for st in ("P", "D")
                    for keys in combinations(MANEUVERS, 4)
                ]
                if k == "all"
                else [k]
            )
            for choice in schools:
                result = batch(
                    m,
                    choice,
                    int(g),
                    args.count,
                    args.seed,
                    args.source,
                    args.out,
                    args.single_check,
                    args.native_patient,
                    death_throes=binding,
                    omit_death_throes=args.omit_death_throes,
                    adaptive_v2=args.adaptive_v2,
                    weapon_disarm=args.weapon_disarm,
                    kernel=not args.python,
                )
                print(json.dumps(result), file=stream, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
