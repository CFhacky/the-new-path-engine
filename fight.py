#!/usr/bin/env python3
"""Run a fight and read it.

    python fight.py arik rilvyr
    python fight.py arik hobgoblin --seed 7
    python fight.py rilvyr vs hobgoblin dire-rat --count 20

Names before ``vs`` fight names after it. Without ``vs`` the first name fights
the rest. ``arik+codex-spell-haste`` gives a fighter any converted Codex
spell, power, maneuver or metamagic feat (several with more ``+``);
``ogre-wfrp+mutation-vile`` gives it a converted WFRP mutation.
``+mutation-crown-of-flesh=10`` resolves a recorded crown roll.
``+mutation-rearranged-face=eye:2/7,nose:10`` records independent facial rolls.
``+mutation-limb-transference=2:31/11,45/88`` uses an established count and roll pairs.
``python fight.py --list`` shows every name, including every creature the
D35E import converts (``python fight.py arik owlbear``). Arik against Rilvyr is
the dated measured pit with its scripted choices; every other pairing uses
each sheet's own policy. Turns run on the Rust kernel; a state the kernel
refuses runs on the Python reference instead, and the output says so.

Ratified owner terms apply automatically (Death Throes at DC 26). An effect
that still needs a ruling is left out of the fight and listed on an
"unresolved, skipped:" line.

One fight prints a round-by-round log and the winner (``--markdown`` gives the
full combat-log page with dice breakdowns). ``--count N`` runs seeds
``seed`` to ``seed + N - 1`` and prints a win table with timing.

``python fight.py --export-fighters`` writes every fighter in ``--list`` as a
file (private/fighters). With those files the Rust command
``native/target/release/new-path-fight A B --seed N`` runs the same fight and
prints the same text with no Python, ``+`` additions, ``@`` summons,
``--list``, ``--markdown``, ``--gm`` and the scripted Arik against Rilvyr pit
included. A sheet .json file fights there once
``python fight.py --export-fighters --sheet PATH`` has written it.
"""

import argparse
import contextlib
import copy
import hashlib
import io
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for extra in (ROOT / "scripts", ROOT / "examples" / "characters", ROOT / "examples" / "roster"):
    sys.path.insert(0, str(extra))

import characters  # noqa: E402
import combat_log  # noqa: E402
import conversion  # noqa: E402
import d35e_import  # noqa: E402
from importers import dnd5e, gcs_gurps  # noqa: E402
from importers import codex_gurps4  # noqa: E402
from importers import codex_warhammer_other  # noqa: E402
from importers import recovered_gurps  # noqa: E402
from importers import codex_dnd35_subsystems  # noqa: E402
from importers import codex_gurps3e  # noqa: E402
from importers import codex_wh40krp  # noqa: E402
from importers import codex_dnd35_creature  # noqa: E402
from importers import codex_other_editions  # noqa: E402
from importers import codex_recovered_other  # noqa: E402
from importers import translated  # noqa: E402
from importers import _codex_fighters  # noqa: E402
import resource_state  # noqa: E402
import kernel_bridge  # noqa: E402
import pit  # noqa: E402
import retsu_fresh  # noqa: E402
import translator_scores  # noqa: E402
import roster as r  # noqa: E402

EX = ROOT / "examples" / "characters"
CAMPAIGN = ("arik", "rilvyr", "arik-tempest")
# name: (sheet files, actor settings). The campaign settings are the ones the
# fresh encounter reproductions use (migration/encounter_repro.py).
FILES = {
    "hobgoblin": ([EX / "controls" / "hobgoblin-warrior.json"], {}),
    "dire-rat": ([EX / "controls" / "dire-rat.json"], {}),
    "evoker": ([EX / "controls" / "evoker.json"], {}),
    "retsu": ([EX / "retsu.json"], dict(living=True, speed=40, regeneration=20, regen_start=2)),
    "force-dragon": ([EX / "force-dragon.json"], dict(living=True, speed=60, reach=15)),
    "arauthator": ([EX / "arauthator.json"], dict(living=True, speed=60, reach=10)),
    # The Ironhall waking module (CFhacky/campaign-development-vault, odin-two-beings,
    # IRONHALL_01_STAT_BLOCKS.md): the watch, the kennel, Ruin, and Lirien.
    "winter-wolf": ([EX / "ironhall" / "winter-wolf.json"], dict(living=True, speed=40)),
    "winter-wolf-blood-claw": ([EX / "ironhall" / "winter-wolf-blood-claw.json"], dict(living=True, speed=40)),
    "dark-angel-watch": ([EX / "ironhall" / "dark-angel-watch.json"], dict(living=True, speed=40)),
    "rune-priest-gunnlaug": ([EX / "ironhall" / "rune-priest-gunnlaug.json"], dict(living=True, speed=20)),
    "wolf-priest": ([EX / "ironhall" / "wolf-priest.json"], dict(living=True, speed=40)),
    "long-fang-haldor": ([EX / "ironhall" / "long-fang-haldor.json"], dict(living=True, speed=40)),
    "iron-priest": ([EX / "ironhall" / "iron-priest.json"], dict(living=True, speed=40)),
    "ruin-dreadnought": ([EX / "ironhall" / "ruin-dreadnought.json"], dict(living=True, speed=30, reach=15)),
    "lirien": ([EX / "ironhall" / "lirien.json"], dict(living=True, speed=30)),
    "fenrisian-wolf": ([EX / "ironhall" / "fenrisian-wolf.json"], dict(living=True, speed=60)),
    "thunderwolf": ([EX / "ironhall" / "thunderwolf.json"], dict(living=True, speed=60, reach=10)),
}
EDITIONS = {
    "pf1-hobgoblin": ("editions/pf1-hobgoblin.json", "editions/pf1-hobgoblin.overlay.json", "editions/pf1-statblock.layout.json"),
    "5e-hobgoblin": ("editions/srd51-hobgoblin.json", "editions/srd51-hobgoblin.overlay.json", "editions/srd51-creature.layout.json"),
    "pf2-hobgoblin-soldier": ("editions/pf2-hobgoblin-soldier.json", "editions/pf2-hobgoblin-soldier.overlay.json", "editions/pf2-foundry-npc.layout.json"),
}
# Owner-ratified scene terms, applied when a sheet carries the trigger unbound.
RATIFIED = {"Death Throes": pit.ratified_death_throes}
UNRESOLVED = re.compile(r"lethal trigger requires (?:spatial )?scene binding: (.+)")
# Any creature the D35E import converts (bestiary first, then summon) fights
# under its name in lower case with hyphens: owlbear, bear-brown, dire-rat-d35e
# when a name above already takes it. D35E has no hybrid Parry and no sourced
# 3.5 conversion is approved (GM_RULINGS_REQUIRED.md). A 3.5 creature defends
# with its AC alone, so it gets no active defense (0: no parry roll succeeds),
# and the fight prints that with the features the card leaves out.
D35E_DEFENSE = 0
D35E_NOTES = {}
# Note keys that already name their source (printed without "D35E ").
OWN_SOURCE_NOTES = ("Codex ", "40K ")
NO_DODGE = set()


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def d35e_names():
    """{fighter name: (pack, D35E name)} for every converted D35E creature."""
    taken = {*CAMPAIGN, *FILES, *EDITIONS}
    out = {}
    for pack in d35e_import.CREATURE_PACKS:
        for item in d35e_import.convert_bestiary(pack):
            if item["status"] != "converted":
                continue
            key = slug(item["name"])
            key = key + "-d35e" if key in taken else key
            out.setdefault(key, (pack, item["name"]))
    return out


def d35e_lookup(name):
    """(pack, D35E name) for a fighter name, without converting every creature."""
    base = name[: -len("-d35e")] if name.endswith("-d35e") else name
    for pack in d35e_import.CREATURE_PACKS:
        for row in d35e_import.creatures(pack).values():
            if slug(row["name"]) == base:
                return pack, row["name"]
    return None


def d35e_sheet(pack, name):
    try:
        report = d35e_import.creature_report(name, defense=D35E_DEFENSE, reviewed=True,
                                             pack_name=pack)
    except d35e_import.Unsupported as exc:
        raise SystemExit(f"D35E {name} does not convert: {exc}") from None
    speed = d35e_import.creatures(pack)[d35e_import.rule_key(name)]["data"]["attributes"]["speed"]
    land = int((speed.get("land") or {}).get("total") or 0)
    notes = ["no hybrid parry (3.5 creature: AC only)"]
    # A nonability ("no Con score") is the creature's own stat block, applied
    # by the engine (abilities, ability-score state), not something left out.
    notes += [item.replace(" (nonability)", "") if item.endswith("(nonability)") else f"left out: {item}"
              for item in report["card"].get("omitted", [])]
    return report, dict(speed=land or 30), notes


def print_d35e_notes(state=None):
    # A --count run builds the fighters once a seed: each note prints once.
    for note in dict.fromkeys(TRANSLATION_NOTES):
        print("Translated source: " + note)
    if state is not None:
        for actor, sheet in zip(state["actors"], state["sheets"]):
            for label, record in sheet["card"].get("noncombat", {}).items():
                fields = record["fields"]
                if fields.get("appearance_rolls"):
                    print(f"{actor['id']} recorded {label} appearance as {fields['appearance']}")
    for note in dict.fromkeys(TABLE_NOTES):
        print("GM applies at the table: " + note)
    for name, notes in sorted(D35E_NOTES.items()):
        # A Codex or 40K card names its own source: it is not a D35E import.
        prefix = "" if name.startswith(OWN_SOURCE_NOTES) else "D35E "
        print(f"{prefix}{name}: " + "; ".join(notes))
    for note in dict.fromkeys(LEFT_OUT):
        print("Left out: " + note)
    if NO_DODGE:
        print("AC only against ranged attacks (no Dodge score): " + ", ".join(sorted(NO_DODGE)))


def names():
    return sorted([*CAMPAIGN, *FILES, *EDITIONS])


def campaign():
    reports = pit.prepare("measured", "default")
    people = pit.actors(reports, 5)
    # Arik as he goes to war: the same level-20 card, Tempest drawn from the
    # first round (the pit duel's "measured" opening with Narrow Measure is
    # for the Rilvyr reproductions only).
    tempest = copy.deepcopy(reports[0])
    tempest["card"]["initial_form"] = "tempest"
    tempest["card"]["forms"]["narrow"].pop("auto", None)
    tempest["card"]["forms"]["narrow"].pop("switch_hp", None)
    return {"arik": (reports[0], people[0]), "rilvyr": (reports[1], people[1]),
            "arik-tempest": (tempest, copy.deepcopy(people[0]))}


_CONTROL = None


def _control_card():
    """The compiled hobgoblin control every Codex spell, feat and power
    fighter is built on; what a donor has beyond it is what it adds."""
    global _CONTROL
    if _CONTROL is None:
        _CONTROL = _codex_fighters._report(codex_dnd35_subsystems.control_sheet({}))
    return _CONTROL


# Spells, powers and maneuvers the other converters compile whole, with their
# own test settings (caster level, DC, attack bonus) already in the rule:
# fighter+prc8-heal, +templeplus-<name>, +psionic-<name>, +tob-<name>,
# +5e-spell-<name>. (prefix, --list title, () -> converter results)
ADDABLE = [
    ("prc8-", "PRC8 spells", lambda: _prc8_spells().convert_codex().values()),
    ("templeplus-", "Temple+ spells", lambda: _importer("templeplus").convert_spells()),
    ("psionic-", "PRC8 psionic powers", lambda: _importer("prc8_psionics").convert_all()),
    ("tob-", "Tome of Battle maneuvers", lambda: _importer("prc8_tob").convert_all()),
    ("5e-spell-", "5e spells", lambda: _importer("dnd5e").convert_spells()),
    ("tr-", "Translated talents, items, powers and mutations", lambda: translated.convert_rules()),
]
_ADDABLE = {}


def _importer(name):
    import importlib
    return importlib.import_module("importers." + name)


def _prc8_spells():
    # Its Codex matcher reads rule_sources through the scripts package.
    if str(ROOT) not in sys.path:
        sys.path.append(str(ROOT))
    import importlib
    return importlib.import_module("scripts.importers.prc8_spells")


def addable(prefix):
    """{name: converted result} for one ADDABLE converter (cached)."""
    if prefix not in _ADDABLE:
        rows = [row for row in next(fn for p, _t, fn in ADDABLE if p == prefix)()
                if isinstance(row, dict) and row.get("status") == "converted"
                and (row.get("rule") or row.get("table") or row.get("armour"))]
        counts = Counter(slug(row["name"]) for row in rows)
        _ADDABLE[prefix] = {}
        for row in rows:
            name = slug(row["name"])
            if row.get("qualifier") and counts[name] > 1:
                name += "-from-" + slug(row["qualifier"])
            _ADDABLE[prefix].setdefault(prefix + name, row)
    return _ADDABLE[prefix]


SCORES = ("str", "dex", "con", "int", "wis", "cha")
LEFT_OUT = []


def first_or_last(policy, added, rules):
    """Added abilities go first in the fighter's order, except ones that
    take more than a round to cast (Abyssal Army: ten minutes), which go
    last so the fighter does not stand concentrating through the fight."""
    slow = [k for k in added if (rules.get(k) or {}).get("seconds", 1) > 1]
    return [k for k in added if k not in slow] + list(policy) + slow


def _casting(receipt):
    """The casting record of a converted spell or power, from its receipt."""
    receipt = receipt or {}
    level = receipt.get("spell_level", receipt.get("power_level"))  # psionic powers
    if level is not None and "concentration" in receipt:
        info = dict(level=level, concentration=receipt["concentration"])
        if "armor_casting" in receipt:
            info["armor_casting"] = receipt["armor_casting"]
        return info
    return None


def _add_rule(report, label, rule, receipt):
    """Put one compiled rule on a fighter, first in its policy, with a pool
    for each cost it names (30 a day when the sheet has none) and its
    casting record when it is a spell."""
    card = report["card"]
    if label in card["abilities"]:
        raise SystemExit(f"{card['name']} already has an ability named {label}")
    rule = copy.deepcopy(rule)
    if any(e.get("stat") == "force_field" for e in rule["effects"]) and any(
        e.get("stat") == "force_field"
        for other in report.get("rules", {}).values()
        for e in other.get("effects", [])
    ):
        raise SystemExit(f"{card['name']} already has a force field. Equip one field per fight.")
    # Every score change is applied: a sheet with its six scores gets each
    # attack's score written (3.5e rules) so a Strength change reaches it.
    translator_scores.sheet_terms(report)
    if rule.get("manual"):
        # Converters mark spells manual (cast only when chosen); like the
        # Codex spell converter, let the fighter's own tactics choose it.
        rule.setdefault("adaptive_use", True)
    pools = dict(card.get("pools") or {})
    declared_pools = (receipt or {}).get("pools", {})
    for pool, spec in declared_pools.items():
        if pool in pools and resource_state.definition(pools[pool]) != resource_state.definition(spec):
            raise SystemExit(f"{label} conflicts with the existing pool {pool}")
        pools.setdefault(pool, copy.deepcopy(spec))
    for pool in (rule.get("cost") or {}):
        pools.setdefault(pool, {"max": 30, "reset": "day"})
    card["abilities"] = {label: copy.deepcopy(rule), **card["abilities"]}
    report["rules"] = {label: copy.deepcopy(rule), **report.get("rules", {})}
    card["pools"] = pools
    casting = _casting(receipt)
    if casting:
        report.setdefault("castings", {})[label] = casting
    card["policy"] = first_or_last(card.get("policy") or [], [label], report["rules"])


def configure_rebreather(report, label, *, system, quality, spares, air_remaining):
    """Bind played replacement actions to the stock on a compiled fight card."""
    from scripts.exposure_gear import QUALITIES, SYSTEM_ACTION_SECONDS, canister_profile

    record = (report["card"].get("noncombat") or {}).get(label, {})
    profile = record.get("fields", {})
    if profile.get("respiratory_mode") != "supply":
        raise ValueError("A source-qualified rebreather is required")
    if system not in SYSTEM_ACTION_SECONDS or quality not in QUALITIES:
        raise ValueError("Use 3.5e or GURPS and a recorded craftsmanship grade")

    capacity, turns = canister_profile(profile, quality)
    if type(spares) is not int or spares < 0:
        raise ValueError("Supply the number of available spare canisters")
    if type(air_remaining) is not int or not 0 <= air_remaining <= capacity:
        raise ValueError("Supply the actual remaining air in seconds")

    air_pool = "rebreather.air"
    spare_pool = "rebreather.spares"
    current = report["card"].get("pools") or {}
    if air_pool in current or spare_pool in current:
        raise ValueError("A rebreather is already configured on this report")
    source = {"name": f"{record['book']}, canister replacement", "sha256": record["text"]["sha256"]}
    pools = {
        air_pool: {"max": capacity, "current": air_remaining, "reset": "manual", "reset_source": source},
        spare_pool: {"max": spares, "current": spares, "reset": "manual", "reset_source": source},
    }
    rule = dict(time="main", manual=True, adaptive_use=False, cost={spare_pool: 1},
                effects=[dict(op="restore", pool=air_pool, value=capacity)])
    if system == "3.5e":
        rule["full_round"] = True
    if turns > 1:
        rule.update(seconds=turns, ready_time=True)
    action = "Replace Canister"
    _add_rule(report, action, rule, {"pools": pools})
    return action


TABLE_NOTES = []
TRANSLATION_NOTES = []


def note_translation(name, receipt):
    if receipt and receipt.get("source"):
        TRANSLATION_NOTES.append(receipt["source"])
        LEFT_OUT.extend(f"{name}: {gap}" for gap in receipt.get("omitted", ()))


def table_entries(want=None):
    """{slug: (record, note text after the fighter's name)} for the
    table-resolved Codex entries (scripts/importers/table_resolved.py): the
    first converted row of each name, or only the one named ``want``."""
    from importers import noncombat as nc_import, table_resolved
    import rule_sources

    out = {}
    for (family, _book, _name), rows in sorted((nc_import.index() or {}).items()):
        row = rows[0]
        key = slug(row["name"])
        if key in out or (want is not None and key != want):
            continue
        edition = rule_sources.edition(row["sys"])
        if not table_resolved.codex_converted(edition, family, row.get("book"), row["name"]):
            continue
        item = table_resolved.records(edition, family, row.get("book"), row["name"])[0]
        # A row two readers re-read (importers/noncombat.py): their line says
        # what the text does and the mechanic it needs, so show it whole.
        reread = [v.split(nc_import.REREAD, 1)[1] for v in item["verdict"]
                  if v.startswith("noncombat: " + nc_import.GAPS[1])]
        why = reread[0] if reread else "; ".join(item["verdict"])[:200]
        timing = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in item["timing"].items())
        out[key] = (item, f": {item['name']} ({item['edition']} {family}"
                    + (f"; {timing}" if timing else "") + f"). Engine cannot apply it: {why}")
        if want is not None:
            break
    return out


def graft_table(report, donor_name):
    """Give a fighter a table-resolved Codex entry (``arik+table-fear-aura``):
    a row the engine cannot automate yet (scripts/importers/table_resolved.py).
    The record goes on the card under ``noncombat`` (both engines validate and
    echo it); the GM applies its effect, listed before the fight."""
    want = donor_name[len("table-"):]
    found = table_entries(want).get(want)
    if not found:
        raise SystemExit(f"no table-resolved Codex entry named {want!r}")
    item, note = found
    card = report["card"]
    card["noncombat"] = {**(card.get("noncombat") or {}), item["name"]: item}
    TABLE_NOTES.append(card["name"] + note)
    return [item["name"]]


def graft_mutation(report, donor_name, *, actor=None, base_fighter=None):
    """Give a fighter a converted WFRP mutation (``ogre-wfrp+mutation-vile``,
    scripts/importers/codex_recovered_warhammer.py): its card fragment joins
    the card (apply_fragment), so Fear points add to the fighter's total and
    the talent the total grants replaces the one it held. A mutation with a
    natural attack or a rolled characteristic change needs the fighter's own
    values and is refused here (give it in a sheet file)."""
    from importers import codex_recovered_warhammer as wfrp

    want, declaration, rolls = donor_name[len("mutation-"):].partition("=")
    rows = [r for r in wfrp.rows() if r["fam"] == "wfrp_mutation" and slug(r["name"]) == want]
    if not rows:
        raise SystemExit(f"no WFRP mutation named {want!r}")
    row = rows[0]
    card = report["card"]
    try:
        fear = wfrp.fear_points(row)
        review = translated.mutation_review(row, fear)
    except ValueError as exc:
        raise SystemExit(f"{row['name']}: {exc}") from exc
    movement = review[0]["fields"].get("movement_increase") if review else None
    if movement is None:
        try:
            parsed = wfrp.mutation_parsed(row)
            if parsed["attack"] or any(c["least"] != c["most"] for c in parsed["characteristics"]):
                raise SystemExit(f"{row['name']} needs the fighter's attack or a rolled characteristic; "
                                 "give it in a sheet file")
            fragment, receipt = wfrp.compile_row(row)
        except wfrp.Unsupported as exc:
            raise SystemExit(f"{row['name']} does not convert: {exc.tag}")
    else:
        fragment = {"fear_points": fear}
    if review:
        record, source = review
        held = card.get("noncombat", {})
        name = record["name"]
        if name in held and record["fields"]["occurrence"] == "single":
            raise SystemExit(f"{name} can occur only once")
        record = copy.deepcopy(record)
        if declaration:
            try:
                appearance = translated.mutation_appearance(record, rolls)
            except ValueError as exc:
                raise SystemExit(f"{name}: {exc}") from exc
            record["fields"].update(appearance=appearance, appearance_rolls=rolls)
        if movement is not None:
            from importers.codex_warhammer_other_lib.statblock import speed_ft

            gurps_move = card.get("system") == "gurps4"
            if gurps_move:
                previous_fear = sum(int(matched[1]) for label in card.get("abilities", {})
                                    if (matched := wfrp.FEAR_LABEL.match(label)))
                if previous_fear + fear >= 2:
                    raise SystemExit(f"{name} still needs GURPS Unsettling combat resistance")
                if actor is None or (before_m := card.get("basic_move")) is None:
                    raise SystemExit(f"{name} needs the GURPS sheet's Basic Move")
                speed_before = 3 * before_m
                record["fields"]["movement_system"] = "gurps4"
            else:
                base_m = codex_warhammer_other.retained_movement(base_fighter)
                if actor is None or base_m is None:
                    raise SystemExit(f"{name} needs a source-pinned WFRP fighter Movement characteristic")
                prior = sum(r["fields"].get("movement_increase", 0) for r in held.values()
                            if r["family"] == "wfrp_mutation")
                before_m = base_m + prior
                speed_before = speed_ft(before_m)
            if actor.get("speed") != speed_before:
                raise SystemExit(f"{name} cannot reconcile the fighter's current ground speed")
            after_m = before_m + movement
            record["fields"].update(movement_before=before_m, movement_after=after_m)
    elif declaration:
        raise SystemExit(f"{rows[0]['name']} has no reviewed appearance chart")
    before = set(card.get("abilities", {}))
    card["abilities"] = dict(card.get("abilities", {}))
    wfrp.apply_fragment(card, fragment)
    gone = before - set(card["abilities"])
    added = [k for k in card["abilities"] if k not in before]
    report["rules"] = {**{k: copy.deepcopy(card["abilities"][k]) for k in added},
                       **{k: v for k, v in report.get("rules", {}).items() if k not in gone}}
    policy = [k for k in card.get("policy") or [] if k not in gone]
    card["policy"] = first_or_last(policy, added, report["rules"])
    card["name"] = f"{card['name']} with {rows[0]['name']}"
    if review:
        label, number = name, 1
        while label in held:
            number += 1
            label = f"{name} ({number})"
        card.setdefault("noncombat", {})[label] = record
        if movement is not None:
            if gurps_move:
                card["basic_move"] = after_m
                actor["speed"] = 3 * after_m
            else:
                actor["speed"] = speed_ft(after_m)
        note_translation(name, source)
    else:
        LEFT_OUT.extend(f"{rows[0]['name']}: {x}" for x in receipt.get("omitted", []))
    return added


def graft(report, donor_name, *, actor=None, base_fighter=None):
    if donor_name.startswith("table-"):
        return graft_table(report, donor_name)
    if donor_name.startswith("mutation-"):
        return graft_mutation(report, donor_name, actor=actor, base_fighter=base_fighter)
    selector, service_declared, minutes = donor_name.partition("=") if donor_name.startswith("tr-") else (donor_name, "", "")
    for prefix, _title, _fn in ADDABLE:
        if selector.startswith(prefix):
            choices = addable(prefix)
            row = choices.get(selector)
            if row is None:
                if prefix == "tr-":
                    variants = [name for name in choices if name.startswith(selector + "-from-")]
                    if variants:
                        raise SystemExit(f"{selector} has multiple source entries; choose {', '.join(variants)}")
                continue
            if service_declared:
                if "armour_service_bonus" not in row.get("table", {}).get("fields", {}):
                    raise SystemExit(f"{row['name']} does not take armour service minutes")
                try:
                    service_minutes = int(minutes) if minutes.isascii() and minutes.isdecimal() else -1
                except ValueError:
                    service_minutes = -1
                if service_minutes < 0:
                    raise SystemExit(f"{row['name']} needs whole, nonnegative service minutes for today")
            if row.get("table"):
                card = report["card"]
                records = card.setdefault("noncombat", {})
                if row["name"] in records:
                    raise SystemExit(f"{card['name']} already has a record named {row['name']}")
                records[row["name"]] = copy.deepcopy(row["table"])
                if service_declared:
                    records[row["name"]]["fields"]["service_minutes"] = service_minutes
                else:
                    TABLE_NOTES.append(card["name"] + ": " + row["note"])
                if prefix == "tr-":
                    note_translation(row["name"], row.get("receipt"))
                return [row["name"]]
            if row.get("weapon"):
                # A translated weapon: the fighter swings it with its own best
                # attack total and Strength bonus (when its card has a score).
                card = report["card"]
                use_melee_profile = "usage" in row["weapon"]["gurps"]
                if use_melee_profile and card.get("system") == "gurps4":
                    raise SystemExit(f"{row['name']} uses translated_gurps_weapon on a GURPS sheet")
                best = max((e["accuracy"] for r in report.get("rules", {}).values() if isinstance(r, dict)
                            for e in r.get("effects", [])
                            if e.get("op") == "profile" and type(e.get("accuracy")) is int
                            and (not use_melee_profile or not e.get("ranged"))),
                           default=card.get("bab", 0))
                strength = (card.get("attributes") or {}).get("str")
                bonus = (strength - 10) // 2 if type(strength) is int else 0
                if type(strength) is not int:
                    LEFT_OUT.append(f"{row['name']}: Strength bonus to damage ({card['name']} has no Strength score)")
                row = dict(row, rule=translated.weapon_rule(row["weapon"], attack=best, strength_bonus=bonus))
            if "armour" in row:
                try:
                    translated.equip_armour(report["card"], row["name"], row["armour"])
                except ValueError as exc:
                    raise SystemExit(str(exc)) from exc
            if row["rule"] is not None:
                _add_rule(report, row["name"], row["rule"], row.get("receipt"))
            if row.get("side_rule") is not None:
                _add_rule(report, f"{row['name']} (passive)", row["side_rule"], row.get("receipt"))
            if prefix == "tr-":
                note_translation(row["name"], row.get("receipt"))
            report["card"]["name"] = f"{report['card']['name']} with {row['name']}"
            return [row["name"]]
    return graft_codex(report, donor_name)


def _adds(donor_report):
    """The abilities a Codex donor has beyond the hobgoblin control."""
    control = _control_card()["card"]["abilities"]
    return [k for k in donor_report["card"]["abilities"] if k not in control]


def graft_codex(report, donor_name):
    """Give a fighter the abilities a Codex spell, power, maneuver or
    metamagic feat fighter adds (``arik+codex-spell-haste``): the donor is
    built on the hobgoblin control, so its abilities that the control lacks
    are the converted entry, compiled at its fixture parameters (caster
    level and DC as the converter sets them). They go first in the policy,
    with the pools they spend. A feat that only changes the control's own
    attacks adds no ability and is refused, since it would not carry over."""
    found = None
    for _prefix, lookup, _title, _names in CONVERTED_FIGHTERS:
        if lookup in (_codex_fighters.fight_sheet, codex_dnd35_subsystems.fight_sheet):
            found = lookup(donor_name)
            if found:
                break
    if not found:
        raise SystemExit(f"cannot give {donor_name!r}: add a name from the spell, power and maneuver "
                         "lists in fight.py --list (codex-spell-*, codex-feat-*, prc8-*, templeplus-*, "
                         "psionic-*, tob-*, 5e-spell-*)")
    donor_report = found[0]
    donor = donor_report["card"]
    added = {k: donor["abilities"][k] for k in _adds(donor_report)}
    if not added:
        raise SystemExit(f"{donor_name} changes the hobgoblin's own attacks and adds no ability "
                         "of its own, so it cannot be given to another fighter")
    card = report["card"]
    taken = [k for k in added if k in card["abilities"]]
    if taken:
        raise SystemExit(f"{card['name']} already has an ability named {', '.join(taken)}")
    card["abilities"] = {**added, **card["abilities"]}
    report["rules"] = {**{k: donor_report["rules"][k] for k in added if k in donor_report["rules"]},
                       **report.get("rules", {})}
    for k in added:
        if k in (donor_report.get("castings") or {}):
            report.setdefault("castings", {})[k] = donor_report["castings"][k]
    report["spell_sources"] = list(report.get("spell_sources") or []) + [
        x for x in donor_report.get("spell_sources") or [] if x.get("name") in added]
    pools = dict(card.get("pools") or {})
    for pool, spec in (donor.get("pools") or {}).items():
        pools.setdefault(pool, copy.deepcopy(spec))
    card["pools"] = pools
    card["policy"] = first_or_last(card.get("policy") or [], list(added), report["rules"])
    card["name"] = f"{card['name']} with {', '.join(added)}"
    return list(added)


def sheet(name, pit_cards):
    """(compiled report, actor template) for a fighter name; ``base+extra``
    gives the base fighter each extra Codex entry (see graft)."""
    if "+" in name and not name.endswith(".json"):
        base, *extras = name.split("+")
        report, actor = sheet(base, pit_cards)
        for extra in extras:
            graft(report, extra, actor=actor, base_fighter=base)
        translated.apply_armour_service(report["card"])
        return report, actor
    if name in CAMPAIGN:
        report, actor = copy.deepcopy(pit_cards[name])
        translator_scores.sheet_terms(report)
        return report, actor
    if name in FILES:
        files, settings = FILES[name]
        actor = copy.deepcopy(settings)
        if name == "retsu":
            # Her ruled spiritual sense for fresh runs (7 December 2026).
            actor["senses"] = retsu_fresh.spiritual_sense()
        report = characters.compile_files(files)
        translator_scores.apply(report)
        return report, actor
    if name in EDITIONS:
        source, overlay, layout = (EX / p for p in EDITIONS[name])
        return characters.compile_files([source], overlay, layout), {}
    if name.endswith(".json"):
        # Any sheet file. Its abilities may name any converter in
        # scripts/importers/ ({"prc8_spell": ...}, {"psionic": ...}, ...).
        path = Path(name)
        if not path.is_file():
            raise SystemExit(f"no sheet file {name}")
        source, stamp = characters.sheets.read(path)
        if "sources" in source:
            report = characters.load(path)
            report["inputs"] = [stamp]
        else:
            report = characters.compile_files([path])
        if report.get("errors"):
            raise SystemExit(f"{name}: " + "; ".join(map(str, report["errors"])))
        card = report["card"]
        move = card.get("basic_move") if card.get("system") == "gurps4" else None
        return report, {} if move is None else {"speed": 3 * move}
    found = d35e_lookup(name)
    if found:
        report, actor, notes = d35e_sheet(*found)
        D35E_NOTES[report["card"]["name"]] = notes
        return report, actor
    five = dnd5e_names().get(name)
    if five:
        try:
            report = dnd5e.creature_report(five, reviewed=True)
            actor = dnd5e.creature_overlay(five, reviewed=True)[3]
        except dnd5e.Unsupported as exc:
            raise SystemExit(f"5e {five} does not convert: {exc}") from None
        if not report["ready"]:
            raise SystemExit(f"5e {five}: {report['errors']}")
        D35E_NOTES["5e " + five] = [f"left out: {x}" for x in report["card"].get("omitted", [])]
        return report, actor
    # Every converted creature source, in lookup order. Add a converter by
    # adding one row to CONVERTED_FIGHTERS below, not another if-block here.
    for prefix, lookup, _title, _names in CONVERTED_FIGHTERS:
        found = lookup(name)
        if not found:
            continue
        SERVED[name] = lookup
        # The score behind each attack, and the control sheets' scores.
        translator_scores.apply(found[0])
        if len(found) == 2:
            return found
        report, actor, notes = found
        D35E_NOTES[prefix + report["card"]["name"]] = notes
        return report, actor
    # A 40K tabletop unit no FFG roleplay book states: its reason, never its
    # tabletop profile.
    why = codex_wh40krp.tabletop_gap(name) if codex_wh40krp.is_tabletop_name(name) else None
    if why:
        raise SystemExit(f"no fighter {name!r}: {why}")
    raise SystemExit(f"unknown fighter {name!r}; try: {', '.join(names())}, "
                     "any creature from python fight.py --list, or a sheet .json file")


# (note prefix, name -> (report, actor[, notes]) or None, --list title,
# () -> fighter names). One row per converter: adding a source is one line.
CONVERTED_FIGHTERS = [
    ("GURPS ", gcs_gurps.fight_sheet, "GURPS creatures", gcs_gurps.creature_names),
    ("GURPS 4e ", codex_gurps4.fight_sheet, "GURPS 4e Codex creatures", codex_gurps4.creature_names),
    ("Warhammer ", codex_warhammer_other.fight_sheet, "Warhammer creatures and units",
     codex_warhammer_other.creature_names),
    ("GURPS ", recovered_gurps.fight_sheet, "Recovered-text GURPS creatures", recovered_gurps.creature_names),
    # Any converted Codex 3.5 power, maneuver, mystery, utterance, soulmeld or
    # vestige fights as codex-<name> on the hobgoblin warrior control.
    ("", codex_dnd35_subsystems.fight_sheet, "Codex 3.5 subsystems", codex_dnd35_subsystems.fighter_index),
    ("GURPS 3e ", codex_gurps3e.fight_sheet, "GURPS 3e creatures", codex_gurps3e.creature_names),
    # A 40K tabletop unit name (Ork, Termagant, Great Harlequin) is the FFG
    # stat block of the same unit: codex_wh40krp_lib/tabletop.py.
    ("40K ", lambda name: codex_wh40krp.fight_sheet(name)
     if name.endswith("-40k") or codex_wh40krp.is_tabletop_name(name) else None,
     "40K Roleplay adversaries and vehicles", codex_wh40krp.fighter_names),
    ("Codex ", codex_dnd35_creature.fight_sheet, "Codex 3.5 creatures", codex_dnd35_creature.creature_names),
    ("", codex_other_editions.fighter, "5e Codex creatures", codex_other_editions.fighter_names),
    ("Codex ", codex_recovered_other.fight_sheet, "Codex AD&D 2e monsters and Warhammer units",
     codex_recovered_other.creature_names),
    # Other-system rows the translator skills turned into 3.5e stat blocks.
    ("Translated ", translated.fight_sheet, "Translated to 3.5e (Warhammer, 40K, 5e, AD&D)",
     translated.creature_names),
    # Any converted Codex 3.5 spell (codex-spell-<name>) or feat
    # (codex-feat-<name>; metamagic feats on a sample spell) on the hobgoblin.
    ("Codex ", _codex_fighters.fight_sheet, "Codex 3.5 spells and feats", _codex_fighters.names),
]


# fighter name: the CONVERTED_FIGHTERS lookup that built it (for the export).
SERVED = {}
_DND5E = None


def dnd5e_names():
    """{fighter name: 5e SRD monster}: '5e-' plus its slug, for every monster
    that converts. A name fight.py already knows keeps its meaning."""
    global _DND5E
    if _DND5E is None:
        _DND5E = {}
        for item in dnd5e.convert_monsters():
            key = "5e-" + slug(item["name"])
            if item["status"] == "converted" and key not in EDITIONS:
                _DND5E[key] = item["name"]
    return _DND5E


def no_dodge(name, report):
    """An imported creature with no Dodge score defends against a ranged
    attack the way it defends against melee here: with its AC alone, so its
    Dodge is D35E_DEFENSE (0: no active defense roll succeeds). Without it
    the engine refuses every ranged attack on the creature. The campaign
    sheets, controls and edition samples keep what their files say."""
    base = name.split("+")[0]
    card = report["card"]
    # The three control sheets are Monster Manual creatures and a constructed
    # wizard with no Dodge on file: they defend as the imported creatures do.
    control = any(str(card.get("source") or "").startswith(c[0]) for c in translator_scores.CONTROLS)
    if "dodge" in card or (not control and (
            base in CAMPAIGN or base in FILES or base in EDITIONS or base.endswith(".json"))):
        return
    card["dodge"] = D35E_DEFENSE
    NO_DODGE.add(card["name"])


def summon_list(report, called):
    """The creatures a fighter's summoning spells bring: the names after
    ``@`` (``arik+codex-spell-summon-undead-i@skeleton-human``), else, for a
    spell whose name names a known creature (Summon Hound Archon), that
    creature. A spell with a fixed count (Spider Plague: 5) declares that
    many of each named creature. A summoning spell with no creature to
    bring is refused with the way to name one."""
    spells = {name: e for name, rule in report["rules"].items()
              for e in rule.get("effects", []) if e.get("op") == "summon"}
    if not spells:
        if called:
            raise SystemExit(f"{report['card']['name']} has no summoning spell for {', '.join(called)}")
        return []
    count = max((e["count"] for e in spells.values() if isinstance(e.get("count"), int)), default=1)
    if not called:
        for name in spells:
            words = slug(name).split("-")
            if words[0] == "summon":
                words = words[1:]
            for k in range(len(words), 0, -1):
                guess = "-".join(words[:k])
                try:
                    with contextlib.redirect_stdout(_Quiet()):
                        sheet(guess, {})
                except (SystemExit, KeyError):
                    continue
                called.append(guess)
                break
        if not called:
            raise SystemExit(f"say what {', '.join(spells)} brings: add @<creature> after the name, "
                             f"for example <fighter>+<spell>@dire-rat (any name from fight.py --list)")
    # Each summoning spell can be cast as many times as there are groups to
    # bring; the cast spends a "summons" pool, so once every declared
    # creature is called the spell is unaffordable and the policy moves on.
    casts = len(called)
    for name in spells:
        rule = report["rules"][name]
        rule["cost"] = dict(rule.get("cost") or {}, **{"summons": 1})
        ability = report["card"]["abilities"].get(name)
        if isinstance(ability, dict) and "effects" in ability:
            ability["cost"] = dict(rule["cost"])
    report["card"]["pools"] = dict(report["card"].get("pools") or {},
                                   summons={"max": casts, "reset": "day"})
    return [c for c in called for _ in range(count)]


def teams(fighters):
    if "vs" in fighters:
        k = fighters.index("vs")
        a, b = fighters[:k], fighters[k + 1:]
    else:
        a, b = fighters[:1], fighters[1:]
    if not a or not b:
        raise SystemExit("name at least one fighter on each side")
    return a, b


def build(side_a, side_b, seed, gap=5):
    """The opening state, and the effects left out for want of a ruling."""
    pit_cards = campaign() if {n.split("+")[0].split("@")[0] for n in side_a + side_b} & set(CAMPAIGN) else {}
    reports, people, seen = [], [], Counter()
    for team, side, x in (("a", side_a, 0), ("b", side_b, gap)):
        row = 0
        for spec in side:
            name, *called = spec.split("@")
            report, actor = sheet(name, pit_cards)
            called = summon_list(report, called)
            entries = [(name, report, actor, None)]
            for creature in called:
                entries.append((creature, *sheet(creature, pit_cards), True))
            caster = None
            for who, report, actor, summoned in entries:
                no_dodge(who, report)
                base = report["card"]["name"]
                seen[base] += 1
                label = base + (f" {seen[base]}" if seen[base] > 1 else "")
                actor.update(id=label, team=team, position=[x, 5 * row, 0])
                actor.pop("dodge_target", None)  # the pit names its opponent
                actor.setdefault("speed", 30)
                if summoned:
                    # Waits off the field until its caster's summoning brings it.
                    actor["summoned_by"] = caster
                else:
                    caster = label
                row += 1
                reports.append(report)
                people.append(actor)
    skipped = []
    for report, actor in zip(reports, people):
        bound = actor.setdefault("lethal_bindings", {})
        omitted = actor.setdefault("omitted_lethal_triggers", {})
        for trigger in report["card"].get("lethal_triggers", {}):
            if trigger in bound or trigger in omitted:
                continue
            if trigger in RATIFIED:
                bound[trigger] = RATIFIED[trigger](report)
            else:
                omitted[trigger] = "needs an owner ruling"
                skipped.append(f"{actor['id']}: {trigger}")
    while True:
        try:
            state = r.start(copy.deepcopy(reports), copy.deepcopy(people), seed, True)
            # The pit's adaptive policy (revision 2) for every fighter.
            pit.settings(state, True, 2, None, None, None)
            return state, skipped
        except ValueError as exc:
            m = UNRESOLVED.search(str(exc))
            if not m:
                raise
            for trigger in m.group(1).split(", "):
                for i, report in enumerate(reports):
                    if trigger in report["card"].get("lethal_triggers", {}):
                        people[i].setdefault("omitted_lethal_triggers", {})[trigger] = "needs an owner ruling"
                        skipped.append(f"{people[i]['id']}: {trigger}")


def approach(state, history):
    """Each sheet's own policy, after stepping toward the nearest enemy it can see."""
    t = r.Turn(copy.deepcopy(state))
    i, people = t.i, t.people
    if not t.present(i):
        return [{}]  # a creature waiting to be summoned has no turn yet
    here = people[i]["position"]
    # 40K Shock Table 131-140: a creature attacking wildly goes for the
    # nearest creature of either side (abilities.Turn.shock_row).
    wild = t.mod(i, "wild_attack") > 0
    enemies = [
        j for j in range(len(people))
        if j != i and (wild or people[j]["team"] != people[i]["team"]) and t.present(j)
        and t.sees(i, j)
    ]
    standing = [j for j in enemies if not t.disabled(j)] or enemies
    if not standing:
        return [{}]
    j = min(standing, key=lambda k: math.dist(here, people[k]["position"]))
    there, reach = people[j]["position"], people[i].get("reach", 5)
    target = dict(target=people[j]["id"])
    gap = math.dist(here, there)
    if gap <= reach + 1e-3:
        return [target, {}]
    speed = people[i].get("speed", 30)
    # Stop a hair inside reach so rounding never leaves the fighter short.
    # The land speed after speed modifiers and haste (abilities SPEED_MOD).
    speed = r.a.land_speed(t.travel(i).get("speed", people[i].get("speed", 30)), t.u[i]["mods"])
    travel = min(gap - reach + 0.01, speed)
    dest = [round(a + (b - a) * travel / gap, 3) for a, b in zip(here, there)]
    options = [dict(target, move=dest), dict(move=dest), {}]
    # A fighter with a charge bonus (Berserk Charge's accuracy, Brutal
    # Charge's damage) charges when the distance allows it.
    if (t.mod(i, "charge_accuracy") > 0 or t.mod(i, "charge_damage") > 0) \
            and 10 <= gap - reach <= 2 * speed:
        policy = t.c[i].get("policy", t.rules[i])
        main = next((name for name in policy if t.charge_rule(i, name)), None)
        if main:
            travel = min(gap - reach + 1e-7, 2 * speed)
            end = [a + (b - a) * travel / gap for a, b in zip(here, there)]
            options.insert(0, dict(target, move=end, main=main, charge=True))
    return options


def pit_pair(side_a, side_b):
    return sorted(side_a + side_b) == ["arik", "rilvyr"] and side_a[0] == "arik"


def run(side_a, side_b, seed, python=False, *, gap=5):
    """(trace, final state, unresolved list, engine used)."""
    if gap == 5 and pit_pair(side_a, side_b):
        setup = dict(combat_log.SAMPLE, seed=seed)
        state, skipped = combat_log.pit_state(setup), []
        planner = combat_log.pit_planner(setup["mode"], 200)
    else:
        setup = None
        state, skipped = build(side_a, side_b, seed, gap=gap)
        planner = approach
    try:
        if python:
            trace, final, _ = combat_log.record(state, planner, setup=setup, step=r.step)
            return trace, final, skipped, "Python reference"
        try:
            trace, final, _ = combat_log.record(copy.deepcopy(state), planner, setup=setup)
            return trace, final, skipped, "Rust kernel"
        except kernel_bridge.Unsupported as exc:
            trace, final, _ = combat_log.record(state, planner, setup=setup, step=r.step)
            return trace, final, skipped, f"Python reference (the kernel refused: {exc})"
    except combat_log.Rejected as exc:
        # A turn with no legal declaration: stop with the rules' reasons
        # (new-path-fight stops with the same line), not a traceback.
        raise SystemExit(str(exc)) from None


def winner(trace, final):
    team = trace["winner"]
    if team is None:
        return "no winner (turn limit)"
    alive = [a["id"] for a, u in zip(final["actors"], final["units"]) if a["team"] == team]
    return team if team not in ("a", "b") else " and ".join(alive)


def prose(trace):
    lines = []
    for a in trace["attempts"]:
        if a["kind"] == "rejected":
            continue
        for action in combat_log.actions(trace, a):
            lines.append(f"Round {a['round']}, {a['actor']}: {action['text']}")
    return "\n".join(lines)


FIGHTER_FORMAT = "new-path-fighter/1"


def fighters_dir():
    """Where the exported fighter files live: ``private/fighters`` beside the
    private Codex build (this checkout's, else the folder above a worktree),
    outside Git because many fighters derive from the private Codex."""
    for base in (ROOT, ROOT.parent):
        if (base / "private").is_dir():
            return base / "private" / "fighters"
    return ROOT / "private" / "fighters"


def every_name():
    """Every fighter name ``--list`` prints (not the ``+`` additions)."""
    found = [*names(), *sorted(d35e_names()), *sorted(dnd5e_names())]
    for _prefix, _lookup, _title, listing in CONVERTED_FIGHTERS:
        found += sorted(listing())
    return list(dict.fromkeys(found))


class _Quiet(io.StringIO):
    """Captured output. scripts/skill_check.py reconfigures sys.stdout when
    it is first imported, which a plain StringIO does not have."""

    def reconfigure(self, **_settings):
        pass


def fighter_record(name, pit_cards):
    """What ``new-path-fight`` needs to field one fighter with no Python:
    exactly what ``sheet`` returns, and what ``build`` computes per fighter
    (the printed notes, the missing-Dodge rule, the ratified lethal bindings
    and the creatures its summoning spells bring). A Codex spell, power,
    maneuver or feat fighter also lists the abilities it gives with ``+``."""
    D35E_NOTES.clear()
    SERVED.pop(name, None)
    said = _Quiet()
    with contextlib.redirect_stdout(said):
        report, actor = sheet(name, pit_cards)
    # ``printed`` is what building the sheet prints (the 5e Codex fixture line).
    record = dict(format=FIGHTER_FORMAT, name=name, report=copy.deepcopy(report),
                  actor=copy.deepcopy(actor), notes=dict(D35E_NOTES), printed=said.getvalue())
    card = report["card"]
    control = any(str(card.get("source") or "").startswith(c[0]) for c in translator_scores.CONTROLS)
    record["no_dodge"] = "dodge" not in card and (control or not (
        name in CAMPAIGN or name in FILES or name in EDITIONS or name.endswith(".json")))
    record["lethal_bindings"] = {trigger: RATIFIED[trigger](report)
                                 for trigger in card.get("lethal_triggers", {}) if trigger in RATIFIED}
    if SERVED.get(name) in (_codex_fighters.fight_sheet, codex_dnd35_subsystems.fight_sheet):
        # What graft_codex takes from it (``other+<this name>``).
        record["adds"] = _adds(report)
    # As a named fighter its summoning spells take a "summons" pool and bring
    # the creatures their names say; as a summoned creature it keeps ``report``.
    lead = copy.deepcopy(report)
    try:
        with contextlib.redirect_stdout(_Quiet()):
            called = summon_list(lead, [])
    except SystemExit as exc:
        record["summons_error"] = str(exc)
    else:
        if called:
            record["summons"] = dict(creatures=called, report=lead)
    return record


ADDITIONS = "add"


def addition_records(names=None):
    """{name: record} for what ``+`` can add besides a Codex fighter's
    abilities: every ADDABLE rule (with its casting record) and every
    table-resolved entry (with its note), or only those in ``names``."""
    out = {}
    for prefix, _title, _fn in ADDABLE:
        if names is not None and not any(n.startswith(prefix) for n in names):
            continue
        for name, row in addable(prefix).items():
            if names is None or name in names:
                record = dict(format=FIGHTER_FORMAT, name=row["name"])
                receipt = row.get("receipt") or {}
                fields = ("source", "omitted", "pools") if prefix == "tr-" else ("pools",)
                for field in fields:
                    if receipt.get(field):
                        record[field] = receipt[field]
                if row.get("table"):
                    out[name] = dict(record, table=row["table"], note=": " + row["note"])
                    continue
                if row.get("weapon"):
                    record["weapon"] = row["weapon"]["weapon"]
                elif row.get("armour"):
                    record["armour"] = row["armour"]
                    if row["rule"] is not None:
                        record["rule"] = row["rule"]
                else:
                    record["rule"] = row["rule"]
                casting = _casting(row.get("receipt"))
                if casting:
                    record["casting"] = casting
                out[name] = record
    if names is None:
        tables = table_entries()
    else:
        tables = {}
        for name in names:
            if name.startswith("table-"):
                tables.update(table_entries(name[len("table-"):]))
    for key, (item, note) in tables.items():
        out["table-" + key] = dict(format=FIGHTER_FORMAT, name=item["name"], table=item, note=note)
    return out


SHEETS = "sheets"


def unlisted():
    """(names ``sheet`` accepts that ``--list`` does not print, {alias: the
    listed name that is the same fighter}). A 40K tabletop unit name
    (``termagant``, ``great-harlequin-wh40k``) is one of the names: the FFG
    roleplay fighter of the same unit. ``d35e_lookup`` takes any D35E
    creature with or without ``-d35e`` (``--list`` prints one of the two), and
    looks through every D35E creature, converted or not: a creature the import
    does not convert stops fight.py with the reason, under both names."""
    listed = d35e_names()
    taken = {*CAMPAIGN, *FILES, *EDITIONS}
    names, aliases = [], {}
    for pack in d35e_import.CREATURE_PACKS:
        for row in d35e_import.creatures(pack).values():
            base = slug(row["name"])
            if not base:
                continue
            for name in (base, base + "-d35e"):
                if name in taken or name in listed or name in aliases or name in names:
                    continue
                # d35e_lookup(base) and d35e_lookup(base-d35e) find the same row.
                other = base if name != base else base + "-d35e"
                if other in listed and other not in taken:
                    aliases[name] = other
                else:
                    names.append(name)
    # A 40K tabletop unit name fights as the -40k fighter of the same unit and
    # says so in its notes, so it is a fighter file of its own (a name with a
    # space or a tilde is fight.py's only: it is no file name).
    for name in codex_wh40krp.tabletop_aliases():
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) and not (
                name in taken or name in listed or name in aliases or name in names):
            names.append(name)
    return names, aliases


def export_sheets(directory, paths):
    """One fighter file per sheet .json path, under ``sheets/`` and named by
    the SHA-256 of the sheet file's bytes: ``new-path-fight PATH ...`` hashes
    the file it is given and reads that fighter, so a sheet edited since is
    refused by name, never fought as it was. Returns the files written."""
    import json
    directory = Path(directory)
    (directory / SHEETS).mkdir(parents=True, exist_ok=True)
    written = []
    for name in paths:
        record = fighter_record(name, {})
        record["sheet_sha256"] = hashlib.sha256(Path(name).read_bytes()).hexdigest()
        file = directory / SHEETS / (record["sheet_sha256"] + ".json")
        file.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n",
                        encoding="utf8", newline="\n")
        written.append(file)
    return written


def export_fighters(directory, only=None):
    """One JSON file per fighter name (every name ``--list`` prints, and
    every other name ``sheet`` accepts: ``unlisted``) and per ``+`` addition
    (under ``add/``), and ``index.json`` with the ``--list`` text and the
    aliases. With ``only`` (fight names, ``+`` and ``@`` allowed) just the
    files those fights read. A fighter that does not build is listed in the
    index with its error."""
    import json
    directory = Path(directory)
    (directory / ADDITIONS).mkdir(parents=True, exist_ok=True)
    pit_cards = campaign()
    index = dict(format=FIGHTER_FORMAT, fighters={}, additions={}, aliases={}, failed={}, python_only=(
        "--python, and fights the kernel refuses: use "
        "python fight.py. A sheet .json path: python fight.py --export-fighters --sheet PATH first"))
    extra, aliases = unlisted()
    if only is None:
        fighters, wanted = every_name() + extra, None
    else:
        fighters, wanted = [], set()
        for spec in only:
            for part in spec.split("@"):
                base, *extras = part.split("+")
                fighters.append(base)
                wanted.update(extras)
    try:
        additions = addition_records(wanted)
    except (SystemExit, Exception) as exc:  # a converter whose source is absent
        additions = {}
        index["failed"]["+"] = f"{type(exc).__name__}: {exc}"
    # A + name that is no rule or table entry is a Codex fighter's abilities.
    fighters += sorted((wanted or set()) - set(additions))

    def write(name, folder, build):
        file = folder + name + ".json"
        try:
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name):
                raise ValueError("the name is not a plain file name")
            text = json.dumps(build(), ensure_ascii=False, allow_nan=False)
        except (SystemExit, Exception) as exc:  # listed, not fatal
            index["failed"][name] = f"{type(exc).__name__}: {exc}"
            return None
        (directory / file).write_text(text + "\n", encoding="utf8", newline="\n")
        return file

    for name in dict.fromkeys(fighters):
        file = write(name, "", lambda: fighter_record(name, pit_cards))
        if file:
            index["fighters"][name] = file
    # A second name of an exported fighter reads that fighter's file.
    index["aliases"] = {a: n for a, n in aliases.items()
                        if n in index["fighters"] and a not in index["fighters"]}
    for name, record in additions.items():
        file = write(name, ADDITIONS + "/", lambda: record)
        if file:
            index["additions"][name] = file
    for notes in (D35E_NOTES, NO_DODGE, LEFT_OUT, TABLE_NOTES, TRANSLATION_NOTES):
        notes.clear()
    index["list"] = list_text()
    (directory / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")
    return index


def list_text():
    """What ``--list`` prints."""
    lines = ["Fighters: " + ", ".join(names())]
    d35e = sorted(d35e_names())
    lines.append(f"\nD35E creatures ({len(d35e)}): " + ", ".join(d35e))
    five = sorted(dnd5e_names())
    lines.append(f"\n5e SRD monsters ({len(five)}): " + ", ".join(five))
    for _prefix, _lookup, title, listing in CONVERTED_FIGHTERS:
        found = sorted(listing())
        lines.append(f"\n{title} ({len(found)}): " + ", ".join(found))
    for prefix, title, _fn in ADDABLE:
        found = sorted(addable(prefix))
        lines.append(f"\n{title} to add with + ({len(found)}): " + ", ".join(found))
    lines.append("\nOr give the path to any sheet .json file.")
    return "\n".join(lines) + "\n"


def _effect_tag(effect):
    op = effect.get("op", "?")
    if op == "mod":
        return f"mod:{effect.get('stat', '?')}={effect.get('value', '?')}"
    if op == "energy":
        return f"energy:{effect.get('kind', '?')}({effect.get('value', '?')})"
    if op == "test":
        return f"test:{effect.get('stat', '?')}"
    return op


def _rule_summary(rule):
    if not isinstance(rule, dict):
        return ""
    if rule == {"weapon": True}:
        return "weapon"
    effects = ", ".join(_effect_tag(e) for e in rule.get("effects", []) if isinstance(e, dict))
    parts = [f"time={rule.get('time', '?')}"]
    if effects:
        parts.append(f"[{effects}]")
    if rule.get("cost"):
        parts.append("cost=" + ",".join(f"{k}:{v}" for k, v in rule["cost"].items()))
    return " ".join(parts)


def _row_summary(row):
    parts = []
    if row.get("weapon"):
        w = row["weapon"].get("weapon") or {}
        bonus = w.get("bonus", 0)
        q = [f"{w.get('dice', '?')}{bonus:+d}" if type(bonus) is int else str(w.get("dice", "?"))]
        for key in ("pen", "proven", "drop_lowest", "snare"):
            if key in w:
                q.append(f"{key}={w[key]}")
        if w.get("primitive"):
            q.append("primitive")
        if "stun_test" in w:
            q.append(f"stun_test({w['stun_test'].get('kind', '?')})")
        if w.get("overcomes"):
            q.append("overcomes=" + "/".join(w["overcomes"]))
        parts.append("weapon " + ", ".join(q))
        if row.get("side_rule"):
            parts.append("side: " + _rule_summary(row["side_rule"]))
    elif "armour" in row:
        arm = row["armour"]
        parts.append(f"armour AC={arm.get('ac', '?')} ({arm.get('category', 'armour')}, acp={arm.get('check_penalty', 0)})")
        if row.get("rule"):
            parts.append(_rule_summary(row["rule"]))
    elif row.get("table"):
        rec = row["table"]
        ops = [e.get("op", "?") for e in rec.get("effects", []) if isinstance(e, dict)]
        parts.append(f"noncombat:{rec.get('category', '?')} ({', '.join(ops) or 'inert'})")
    elif row.get("rule"):
        parts.append(_rule_summary(row["rule"]))
    receipt = row.get("receipt") or {}
    if receipt.get("source"):
        omitted = receipt.get("omitted") or []
        parts.append("bound" if not omitted else f"open-mechanics ({len(omitted)} omitted)")
    return " | ".join(p for p in parts if p)


def _row_haystack(selector, row):
    chunks = [selector, row.get("name", ""), row.get("qualifier", ""), _row_summary(row)]
    receipt = row.get("receipt") or {}
    if receipt.get("source"):
        chunks.append(str(receipt["source"]))
    if receipt.get("omitted"):
        chunks.append(" ".join(map(str, receipt["omitted"])))
    for field in ("rule", "side_rule", "table", "armour"):
        if field in row and row[field] is not None:
            chunks.append(json.dumps(row[field], sort_keys=True, ensure_ascii=False))
    if row.get("weapon"):
        chunks.append(json.dumps(row["weapon"].get("weapon") or {}, sort_keys=True, ensure_ascii=False))
    return " ".join(str(c) for c in chunks if c).casefold()


def _translated_creature_matches(q):
    table = translated.table()
    matches = []
    for selector, key in sorted(translated.creature_names().items()):
        written, entry = table[key]
        sheet_data = entry.get("sheet") or {}
        abilities = list((sheet_data.get("abilities") or {}).keys())
        omitted = entry.get("omitted") or []
        haystack = " ".join([selector, written, " ".join(abilities), " ".join(map(str, omitted))]).casefold()
        if q in haystack:
            status = "bound" if not omitted else f"open-mechanics ({len(omitted)} omitted)"
            summary = f"tier {entry.get('tier', '?')} HP {sheet_data.get('hp', '?')} | {status}"
            matches.append(("fighter", selector, written.split("|", 2)[2], summary))
    return matches


def search_text(term, *, source="all", limit=30):
    """Search fighters and + add-ons matching ``term``."""
    q = term.strip().casefold()
    if not q:
        return "Provide a non-empty search term.\n"
    matches = []
    if source in ("all", "tr", "addable"):
        prefixes = [("tr-", "Translated")] if source == "tr" else [
            (p, t) for p, t, _ in ADDABLE
        ]
        # List tr- results first so translated discoveries surface cleanly.
        ordered = sorted(prefixes, key=lambda item: 0 if item[0] == "tr-" else 1)
        for prefix, _title in ordered:
            for selector, row in sorted(addable(prefix).items()):
                if q in _row_haystack(selector, row):
                    matches.append(("add-on", selector, row.get("name", selector), _row_summary(row)))
    if source in ("all", "tr", "fighters"):
        matches.extend(_translated_creature_matches(q))
    if source in ("all", "fighters"):
        for name in names():
            if q in name.casefold():
                matches.append(("fighter", name, name, "built-in control/campaign/edition fighter"))
        for name, (_pack, raw_name) in sorted(d35e_names().items()):
            if q in name.casefold() or q in raw_name.casefold():
                matches.append(("fighter", name, raw_name, "D35E creature"))
        for name, raw_name in sorted(dnd5e_names().items()):
            if q in name.casefold() or q in raw_name.casefold():
                matches.append(("fighter", name, raw_name, "5e SRD monster"))
        for prefix_note, lookup, title, listing in CONVERTED_FIGHTERS:
            if listing is translated.creature_names:
                continue
            label = title.rstrip("s") if title.endswith("s") else title
            for name in sorted(listing()):
                if q in name.casefold():
                    matches.append(("fighter", name, name, prefix_note.strip() or label))
    if not matches:
        return f"No matches for {term!r} (source={source}).\n"
    total = len(matches)
    shown = matches[:limit] if limit and total > limit else matches
    lines = [f"Matches for {term!r} (source={source}): showing {len(shown)} of {total}"]
    for kind, selector, label, summary in shown:
        line = f"  [{kind}] {selector} -- {label}"
        if summary:
            line += f" | {summary}"
        lines.append(line)
    if limit and total > limit:
        lines.append(f"  ... {total - limit} more; re-run with --limit 0 or narrow with --source tr")
    lines.append("Inspect any entry with: python fight.py --inspect <selector>")
    return "\n".join(lines) + "\n"


def _inspect_addon(selector):
    for prefix, title, _fn in ADDABLE:
        if not selector.startswith(prefix):
            continue
        choices = addable(prefix)
        row = choices.get(selector)
        if row is None:
            if prefix == "tr-":
                variants = sorted(k for k in choices if k.startswith(selector + "-from-"))
                if variants:
                    lines = [f"{selector} matches multiple translated entries:"]
                    for v in variants:
                        r = choices[v]
                        receipt = r.get("receipt") or {}
                        status = "bound" if not receipt.get("omitted") else f"open-mechanics ({len(receipt['omitted'])} omitted)"
                        lines.append(f"  {v} ({receipt.get('source', r.get('qualifier', ''))}) [{status}]")
                    lines.append("Run: python fight.py --inspect <variant>")
                    return "\n".join(lines) + "\n"
            continue
        receipt = row.get("receipt") or {}
        lines = [
            f"Selector: {selector}",
            f"Name: {row.get('name', selector)}",
            f"Catalog: {title}",
        ]
        if row.get("qualifier"):
            lines.append(f"Qualifier: {row['qualifier']}")
        if receipt.get("source"):
            omitted = receipt.get("omitted") or []
            lines.append(f"Source: {receipt['source']}")
            lines.append("Status: " + ("bound" if not omitted else f"open-mechanics ({len(omitted)} omitted)"))
        if receipt.get("pools"):
            lines.append("Pools: " + json.dumps(receipt["pools"], sort_keys=True, ensure_ascii=False))
        if row.get("weapon"):
            lines.append("Weapon (3.5e): " + json.dumps(row["weapon"].get("weapon") or {}, indent=2, ensure_ascii=False))
            if row["weapon"].get("gurps"):
                lines.append("GURPS: " + json.dumps(row["weapon"]["gurps"], sort_keys=True, ensure_ascii=False))
        if "armour" in row:
            lines.append("Armour: " + json.dumps(row["armour"], indent=2, ensure_ascii=False))
        if row.get("rule") and row["rule"] != {"weapon": True}:
            lines.append("Rule: " + json.dumps(row["rule"], indent=2, ensure_ascii=False))
        if row.get("side_rule"):
            lines.append("Side rule (passive): " + json.dumps(row["side_rule"], indent=2, ensure_ascii=False))
        if row.get("table"):
            lines.append("Non-combat record: " + json.dumps(row["table"], indent=2, ensure_ascii=False))
        if receipt.get("omitted"):
            lines.append("Omitted:")
            lines.extend(f"  - {item}" for item in receipt["omitted"])
        return "\n".join(lines) + "\n"
    return None


def _normalize_selector(name):
    base, separator, additions = name.partition("+")
    if name.endswith(".json"):
        return name
    if base.endswith(".json"):
        return base + separator + additions.lower()
    return name.lower()


def inspect_text(selector):
    """Inspect a single + add-on or a compiled fighter/combo."""
    norm = _normalize_selector(selector)
    if "+" not in norm and not norm.endswith(".json"):
        addon = _inspect_addon(norm)
        if addon is not None:
            return addon
    pit_cards = campaign() if norm.split("+")[0] in CAMPAIGN else {}
    report, actor = sheet(norm, pit_cards)
    card = report["card"]
    lines = [
        f"Fighter: {card.get('name', norm)}",
        f"System: {card.get('system', '?')}",
        f"HP: {card.get('hp', '?')}  AC: {card.get('ac', '?')}  DR: {card.get('dr', 0)}  "
        f"SR: {card.get('sr', 0)}  Defense: {card.get('defense', '?')}  BAB: {card.get('bab', '?')}",
    ]
    if card.get("saves"):
        lines.append("Saves: " + json.dumps(card["saves"], sort_keys=True))
    for key in ("characteristics", "resistance", "immune", "half_damage", "equipped_armour"):
        if card.get(key):
            lines.append(f"{key}: " + json.dumps(card[key], sort_keys=True, ensure_ascii=False))
    if actor:
        lines.append("Actor template: " + json.dumps(actor, sort_keys=True, ensure_ascii=False))
    if card.get("pools"):
        lines.append("Pools: " + json.dumps(card["pools"], sort_keys=True, ensure_ascii=False))
    if card.get("policy"):
        lines.append("Policy: " + ", ".join(card["policy"]))
    if report.get("rules"):
        lines.append("Rules: " + json.dumps(report["rules"], indent=2, ensure_ascii=False))
    if card.get("noncombat"):
        lines.append("Non-combat records: " + json.dumps(card["noncombat"], indent=2, ensure_ascii=False))
    for note in dict.fromkeys(TRANSLATION_NOTES):
        lines.append("Translated source: " + note)
    for fname, fnotes in sorted(D35E_NOTES.items()):
        lines.append(f"{fname}: " + "; ".join(fnotes))
    for note in dict.fromkeys(TABLE_NOTES):
        lines.append("Table-resolved: " + note)
    for note in dict.fromkeys(LEFT_OUT):
        lines.append("Left out: " + note)
    return "\n".join(lines) + "\n"


def main(argv=None):
    # Notes from an earlier call in the same process (tests) are not this run's.
    for notes in (D35E_NOTES, NO_DODGE, LEFT_OUT, TABLE_NOTES, TRANSLATION_NOTES):
        notes.clear()
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("fighters", nargs="*")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--markdown", action="store_true", help="the full combat-log page")
    p.add_argument("--python", action="store_true", help="the Python reference instead of the kernel")
    p.add_argument("--list", action="store_true")
    p.add_argument("--search", metavar="TERM",
                   help="search fighters and + add-ons matching TERM (case-insensitive)")
    p.add_argument("--source", choices=("all", "tr", "fighters", "addable"), default="all",
                   help="scope --search to all, tr (translated), fighters, or addable")
    p.add_argument("--limit", type=int, default=30, metavar="N",
                   help="max matches shown by --search (0 for unlimited, default: 30)")
    p.add_argument("--inspect", metavar="SELECTOR",
                   help="inspect one + add-on, fighter, or fighter+add-on selector")
    p.add_argument("--export-fighters", nargs="?", const="", metavar="DIR",
                   help="write every fighter as a file for the Rust fight command "
                        "(native/target/release/new-path-fight); DIR defaults to private/fighters")
    p.add_argument("--sheet", action="append", metavar="PATH",
                   help="with --export-fighters: write only this sheet .json file's fighter, so "
                        "new-path-fight PATH ... runs it (repeat for more sheets)")
    p.add_argument("--gm", action="store_true",
                   help="pause before the fight so the GM can apply table-resolved effects")
    p.add_argument("--gap", type=int, default=5, metavar="FEET",
                   help="opening distance between the sides (default 5: adjacent)")
    args = p.parse_args(argv)
    if args.gap < 1:
        p.error("--gap must be positive")
    if args.limit < 0:
        p.error("--limit must be non-negative")
    if args.sheet and args.export_fighters is None:
        p.error("--sheet goes with --export-fighters")
    # Each run prints only its own notes (the tests call main() repeatedly).
    for notes in (D35E_NOTES, NO_DODGE, LEFT_OUT, TABLE_NOTES, TRANSLATION_NOTES):
        notes.clear()
    if args.export_fighters is not None:
        directory = Path(args.export_fighters) if args.export_fighters else fighters_dir()
        if args.sheet:
            for file in export_sheets(directory, args.sheet):
                print(f"written: {file}")
            print("new-path-fight now takes " + ", ".join(args.sheet) + " as a fighter name "
                  "(export again after editing a sheet)")
            return 0
        index = export_fighters(directory)
        print(f"{len(index['fighters'])} fighters and {len(index['additions'])} + additions written to "
              f"{directory}, {len(index['failed'])} failed "
              f"(listed with the reason in {directory / 'index.json'})")
        return 0
    if args.search is not None:
        print(search_text(args.search, source=args.source, limit=args.limit), end="")
        return 0
    if args.inspect is not None:
        print(inspect_text(args.inspect), end="")
        return 0
    if args.list or not args.fighters:
        print(list_text(), end="")
        return 0
    fighters = [_normalize_selector(name) for name in args.fighters]
    side_a, side_b = teams(fighters)
    title = " and ".join(side_a) + " vs " + " and ".join(side_b)
    if args.count == 1:
        trace, final, skipped, engine = run(side_a, side_b, args.seed, args.python, gap=args.gap)
        if skipped:
            print("unresolved, skipped: " + "; ".join(skipped))
        print_d35e_notes(final)
        if args.gm and TABLE_NOTES:
            input("Apply the table-resolved effects above, then press Enter for the fight log. ")
        print(f"{title}, seed {args.seed}, on the {engine}\n")
        print(combat_log.markdown(trace, f"{title}, seed {args.seed}") if args.markdown else prose(trace))
        print(f"\nWinner: {winner(trace, final)}")
        return 0
    wins, seconds, engines, skipped = Counter(), [], Counter(), set()
    final = None
    for seed in range(args.seed, args.seed + args.count):
        start = time.perf_counter()
        trace, final, unresolved, engine = run(side_a, side_b, seed, args.python, gap=args.gap)
        seconds.append(time.perf_counter() - start)
        wins[winner(trace, final)] += 1
        engines[engine.split(" (")[0]] += 1
        skipped.update(unresolved)
    if skipped:
        print("unresolved, skipped: " + "; ".join(sorted(skipped)))
    print_d35e_notes(final)
    print(f"{title}, seeds {args.seed}-{args.seed + args.count - 1}\n")
    print("| Winner | Fights | Share |\n|---|---:|---:|")
    for name, n in wins.most_common():
        print(f"| {name} | {n} | {100 * n / args.count:.0f}% |")
    print(f"\nEngine: {', '.join(f'{k} {n}' for k, n in engines.items())}. "
          f"Time: {sum(seconds):.1f} s total, {1000 * sum(seconds) / len(seconds):.0f} ms per fight.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
