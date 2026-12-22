"""Declarative tabletop abilities over fused_round. No evaluation of sheet code.
Authority: Talent Catalog 37ce821484b081d3ab92fb245a10f9a1. Definitions are inputs.
"""

import contextlib
from copy import deepcopy
from dataclasses import asdict
import functools
import hashlib
import json
import math
import pathlib
import random
import re
import secrets

if __package__:
    from . import event_trace
    from . import fused_round as f, skill_check, transcribed, qualification, tactics, field_spells, combat_spells
    from . import d35e_import, opentemple_import, importers, noncombat
    from .sheets import integer
else:
    import event_trace
    import fused_round as f
    import skill_check, transcribed, qualification, tactics, field_spells, combat_spells
    import d35e_import, opentemple_import, importers, noncombat
    from sheets import integer

TIMES = {
    "initial",
    "targeted",
    "pre_save",
    "opponent_end",
    "main",
    "swift",
    "start",
    "before",
    "miss",
    "hurt",
    # FOLLOW_UP (40K Furious Assault, owner ruling 2026-12-19 (a)): the
    # attacker's own window after one of its melee hits; its rules are free.
    "hit",
    # PARRIED (40K Counter Attack, same ruling): the defender's own window
    # after it Parried a blow; its rules are free.
    "parried",
    "end",
    "save",
}
# The one legal profile precision_when: SRD 3.5 sneak attack.
PRECISION_WHEN = "denied_or_flanked"
POWER_FACTORS = {"light": 0, "unarmed": 1, "natural": 1, "one_hand": 1, "two_hand": 2}


def action_evidence(name):
    """Return a stable receipt for one row of the pinned 3.5e action table."""
    row = skill_check.ACTIONS_TABLE.get(name)
    if not isinstance(row, dict) or name.startswith("_"):
        raise ValueError("unknown action evidence " + str(name))
    payload = {"name": name, "rule": row, "source": skill_check.ACTIONS_TABLE["_source"]}
    return {
        "name": name,
        "sha256": hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
    }


def availability_blocker(name, rule, unit, card):
    # A recharge-on-roll ability waiting for its roll counts as spent.
    spent = name in unit["spent"] or name in unit.get("recharging", ())
    cooldown = unit["cool"].get(name, 0)
    costs = rule.get("cost", {})
    required = card.get("reactions", 1) if rule.get("lock_prepared") else None
    if not (spent or cooldown or costs or required is not None):
        return None
    backend = f._transition_backend.get()
    if backend:
        return backend(
            "ability_availability", spent=spent, cooldown_until=cooldown,
            turns=unit["turns"], pools=[[unit["left"][k], n] for k, n in costs.items()],
            reactions=unit["reactions"], required_reactions=required,
        )
    if spent or cooldown > unit["turns"]:
        return "spent or cooling down"
    if any(unit["left"][k] < n for k, n in costs.items()):
        return "insufficient resources"
    if required is not None and unit["reactions"] < required:
        return "recovery reaction cost"
    return None


REACTION_WINDOWS = ("before", "miss", "hurt", "save", "pre_save", "targeted")


def action_window_blocker(window, free, own_turn, swift, swift_debt, reactions):
    """Why a swift or reaction window is closed, or None."""
    backend = f._transition_backend.get()
    if backend:
        return backend("action_window", window=window, free=free, own_turn=own_turn,
                       swift=swift, swift_debt=swift_debt, reactions=reactions)
    if window == "swift" and not swift:
        return "swift unavailable"
    if window in REACTION_WINDOWS and not free:
        if swift_debt and reactions == 1:
            return "swift debt"
        if reactions <= 0:
            return "no reactions"
        if own_turn and reactions == 1 and not swift:
            return "own swift spent"
    return None


def spend_window(window, free, own_turn, swift, swift_debt, reactions):
    """(swift, swift debt, reactions) after using a window."""
    backend = f._transition_backend.get()
    if backend:
        return tuple(backend("spend_window", window=window, free=free, own_turn=own_turn,
                             swift=swift, swift_debt=swift_debt, reactions=reactions))
    if window == "swift":
        swift = False
    if window in REACTION_WINDOWS and not free:
        require(reactions > 0, "no reactions")
        reactions -= 1
        if not reactions:
            if own_turn:
                swift = False
            else:
                swift_debt = True
    return swift, swift_debt, reactions


def pay_action(action, staggered, moved, spent_main):
    """(moved, main spent) after paying one move or main action."""
    backend = f._transition_backend.get()
    if backend:
        return tuple(backend("pay_action", action=action, staggered=staggered, moved=moved,
                             spent_main=spent_main))
    if staggered:
        require(not moved and not spent_main, "staggered: equipment action unavailable")
        return True, True
    if action == "main":
        require(not spent_main, "main already spent")
        return moved, True
    require(action == "move", "unsupported transition action")
    if not moved:
        return True, spent_main
    if not spent_main:
        return moved, True
    raise ValueError("transition actions unavailable")


def expiry_mask(at, turns, mods):
    """Which modifiers survive the ``at`` boundary of an actor's turn."""
    pairs = [[m["until"], m["expiry"]] for m in mods]
    backend = f._transition_backend.get()
    if backend and pairs:
        return backend("expire", at=at, turns=turns, mods=pairs)
    return [until != at or expiry > turns for until, expiry in pairs]


def mod_expiry(turns, duration, until, own_turn):
    backend = f._transition_backend.get()
    if backend:
        return backend("mod_expiry", turns=turns, duration=duration, until=until, own_turn=own_turn)
    return turns + duration - int(until == "end" and own_turn)


def turn_upkeep(turns, swift_debt, pools):
    """Start of an own turn: count it, restore swift unless borrowed, refill pools.

    ``pools`` holds (left, max, reset, regen)."""
    backend = f._transition_backend.get()
    if backend:
        return backend("turn_upkeep", turns=turns, swift_debt=swift_debt, pools=pools)
    return dict(turns=turns + 1, swift=not swift_debt, swift_debt=False,
                pools=[m if reset == "turn" else min(m, left + regen)
                       for left, m, reset, regen in pools])


def round_upkeep(reactions, opportunity_max, hp, max_hp, recovery, pools):
    """Round start: reactions and opportunities, form recovery, round pools.

    ``pools`` holds (left, max, reset)."""
    backend = f._transition_backend.get()
    if backend:
        return backend("round_upkeep", reactions=reactions, opportunity_max=opportunity_max,
                       hp=hp, max_hp=max_hp, recovery=recovery, pools=pools)
    return dict(reactions=reactions, opportunity_left=opportunity_max,
                restored=min(recovery, max_hp - hp) if recovery and hp < max_hp else 0,
                pools=[m if reset == "round" else left for left, m, reset in pools])


def save_outcome(saved, half, evasion_window, evasion, improved):
    """negated, evaded, half or full, for an effect with a save.

    ``evasion_window``: a Reflex-for-half energy effect on a creature that can act."""
    backend = f._transition_backend.get()
    if backend:
        return backend("save_outcome", saved=saved, half=half, evasion_window=evasion_window,
                       evasion=evasion, improved=improved)
    if saved and not half:
        return "negated"
    if evasion_window and saved and (improved or evasion):
        return "evaded"
    return "half" if saved or (evasion_window and improved) else "full"


def halve(value, halved):
    backend = f._transition_backend.get()
    if backend:
        return backend("halve", value=value, halve=halved)
    return value // (2 if halved else 1)


def heal_amount(hp, max_hp, value, pool=None):
    """(new HP, pool left) for healing, optionally paid from a pool."""
    backend = f._transition_backend.get()
    if backend:
        return tuple(backend("heal", hp=hp, max_hp=max_hp, value=value, pool=pool))
    if pool is not None:
        value = min(value, max_hp - hp, pool)
        pool -= value
    return min(max_hp, hp + value), pool


def restore_amount(left, maximum, value):
    backend = f._transition_backend.get()
    if backend:
        return backend("restore", left=left, max=maximum, value=value)
    return min(maximum, left + value)


def window_choices(window, entries, chosen=None):
    """Legal and rejected abilities for a window, in policy order.

    ``entries``: [name, rejection or None] for each ability timed to the window.
    ``error`` names why an explicit choice is illegal."""
    backend = f._transition_backend.get()
    if backend:
        out = backend("window_choices", window=window, entries=entries, chosen=chosen)
        return out["legal"], out["rejected"], out["error"]
    legal = [n for n, reason in entries if reason is None]
    rejected = {n: reason for n, reason in entries if reason is not None}
    error = None
    if chosen is not None and chosen not in legal:
        error = f"illegal {window} action {chosen} ({rejected.get(chosen, 'unavailable')})"
    return legal, rejected, error


def hurt_split(choices):
    """The primary hurt reaction and the additional ones that may follow it.

    ``choices``: [name, additional] in preference order."""
    backend = f._transition_backend.get()
    if backend:
        primary, additional = backend("hurt_split", choices=choices)
        return primary, additional
    return (next((n for n, extra in choices if not extra), None),
            [n for n, extra in choices if extra])


def commit_ability(name, rule, unit):
    costs = rule.get("cost", {})
    prepared = bool(rule.get("prepared"))
    cooldown = rule.get("cooldown", 0)
    if not (costs or prepared or cooldown):
        return
    pools = [[unit["left"][key], cost] for key, cost in costs.items()]
    backend = f._transition_backend.get()
    if backend:
        balances, prepared, expiry = backend(
            "commit_ability", turns=unit["turns"], cooldown=cooldown,
            prepared=prepared, pools=pools)
    else:
        require(all(balance >= cost for balance, cost in pools), "insufficient resources")
        balances = [balance - cost for balance, cost in pools]
        expiry = unit["turns"] + cooldown + 1 if cooldown else None
    for key, balance in zip(costs, balances):
        unit["left"][key] = balance
    if prepared:
        unit["spent"].append(name)
    if expiry is not None:
        unit["cool"][name] = expiry


# Recharge (rule key "recharge"), two shapes:
#
# {"roll": "1d6", "min": 5}: 5e "Recharge 5-6". The 5e SRD monster record
# carries it as usage {"type": "recharge on roll", "dice": "1d6",
# "min_value": 5} (vendor/5e-database/src/2014/en/5e-SRD-Monsters.json:794-798).
# Using the ability empties it; at the start of each of the owner's turns
# the dice are rolled for each empty one, and a roll of at least min
# regains it. It starts the encounter charged.
#
# {"rounds": "1d4"}: the 3.5 breath weapon lock. PRC8 rolls the lock's die
# when the breath is used (vendor/prc8/nwn/nwnprc/trunk/include/
# prc_inc_breath.nss:233-243, nBaseRecharge defaults to d4) and lifts it
# that many rounds later (spells/nw_s1_dragfire.nss:94-103, DelayCommand of
# RoundsToSeconds(nRoundsUntilRecharge)): used on the owner's turn t, it is
# usable again from turn t + rolled rounds. D35E's item record carries the
# same formula ({"enabled": true, "formula": "1d4"} on the Dragon Turtle's
# Breath Weapon item, vendor/d35e/packs/bestiary.db.gz line 554).
def validate_recharge(spec):
    r = spec["recharge"]
    require(isinstance(r, dict) and set(r) in ({"roll", "min"}, {"rounds"}), "invalid recharge")
    for k in ("roll", "rounds"):
        if k in r:
            require(isinstance(r[k], str) and DICE.fullmatch(r[k]), "invalid recharge dice")
    if "min" in r:
        integer(r["min"], 1)
    require(not spec.get("cooldown"), "recharge and cooldown together")


def recharge_after_use(i, name, rule, unit, events):
    """Empty a recharge-on-roll ability, or roll a 3.5 lock, after its use."""
    r = rule.get("recharge")
    if not r:
        return
    if "rounds" in r:
        n = roll(r["rounds"])
        unit["cool"][name] = unit["turns"] + n
        events.append(dict(actor=i, recharge=name, rounds=n))
    else:
        unit.setdefault("recharging", []).append(name)


def recharge_rolls(i, rules, unit, events):
    """Start of the owner's turn: one roll per empty recharge-on-roll ability."""
    for name in list(unit.get("recharging", ())):
        r = rules[name]["recharge"]
        value = roll(r["roll"])
        recharged = value >= r["min"]
        events.append(dict(actor=i, recharge=name, roll=value, recharged=recharged))
        if recharged:
            unit["recharging"].remove(name)


def power_exchange(amount, e):
    if not amount or e.get("ranged"):
        return 0, 0
    category = e.get("power_category")
    backend = f._transition_backend.get()
    if backend:
        return tuple(backend("power_attack", amount=amount, category=category))
    require(category in POWER_FACTORS, "Power Attack needs an explicit melee category")
    return amount, amount * POWER_FACTORS[category]


MODS = {
    "frightened_source",
    "charge_accuracy",
    # 40K Brutal Charge (X): damage added to the charge attack (DW core
    # Traits); Sturdy: a bonus to resist being grappled (the defender's
    # grapple check).
    "charge_damage",
    "grapple_defense",
    # 40K Shock Table 131-140: attacks the nearest creature of either side.
    "wild_attack",
    "blind_fighting",
    # 40K Blind: no ranged attacks, -30 Weapon Skill and Parry (BLIND_PENALTY).
    "blinded",
    "catfall",
    "natural_healing_rate",
    "gurps_regeneration_interval",
    "ambush",
    "invisible",
    "trackless",
    "forgo_turn",
    "flight",
    "dodge",
    "sovereignty",
    "silence_reactions",
    "evasion",
    "improved_evasion",
    "ac",
    "defense",
    "accuracy",
    "bonus",
    "confirm",
    "fort",
    "ref",
    "will",
    "skip",
    "dazed",
    "ffg_stunned",
    "phase",
    "extra",
    # Initiative modifiers (Improved Initiative): read once, when the
    # encounter rolls initiative (initiative()); initial effects only.
    "initiative",
    "dr",
    # SR_MOD and TEMP_HP (notes below).
    "sr",
    "temp_hp",
    # DR_BYPASS: the wielder's enhancement for overcoming DR ("overcome.<p>"
    # modifiers are read through modifier_stat).
    "enhancement",
    "concealment",
    "force_field",
    "field_overload",
    "field_ranged_only",
    "cannot_be_flanked",
    "initiative_roll_twice",
    "optical_darkvision",
    "optical_infravision",
    "night_visual_spot",
    "night_visual_vision",
    "sealed_toxin_disease_ht",
    "olfactory_fright_will",
    "night_visual_percentile",
    "photon_flash_immune",
    "max_hp",
    "stun_resist",
    "frenzied_no_parry",
    # FRENZIED (40K Instinctive Behaviour (Feed)): accuracy for melee or for
    # ranged profiles only, and immunity to stunning.
    "accuracy.melee",
    "accuracy.ranged",
    "stun_immune",
    # PINNED (Turn.pin_escape): a 40K Pinning test failed.
    "pinned",
    "battle_rage",
    "reroll_miss_per_round",
    # REROLL_MISSES (note below).
    "reroll_misses",
    "reroll_misses_faster",
    # d100 points (D100_TEST): Fate points to spend on re-rolls, and the
    # Insanity and Corruption points a fight hands out.
    "fate",
    "insanity",
    "corruption",
    # SPEED_MOD: land and fly speed in feet.
    "speed",
    "speed.fly",
}
# DAZED: {op: "mod", stat: "dazed", value: 1} is the SRD dazed condition: its
# holder takes no actions (its own turn, abilities, reactions and attacks of
# opportunity are refused, as under "skip") but keeps its defenses: no All-Out
# (active defense still rolls), no lost Dexterity bonus and evasion still
# applies. OpenTemple's sp-Daze (vendor/opentemple/Core/Systems/D20/Conditions/
# SpellEffects.cs:1046-1063) empties the turn (CommonConditionCallbacks.cs:
# 992-1000 turnBasedStatusInitNoActions), answers QUE_AOOPossible false and
# QUE_CannotCast true, and has no GetAC handler and no QUE_Helpless, where
# Stunned (StatusEffects.cs:559-573) adds Helpless and AcBonusCapper; D35E's
# Dazed journal (vendor/d35e/packs/conditions.db:35) reads "can take no
# actions, but has no penalty to AC". "skip" stays the helpless-style
# suppression (no active defense, no evasion).
# DR_MOD: {op: "mod", stat: "dr", value: N} adds N (an integer, 0 or more) to
# the damage reduction a strike's damage and physical energy meet, for the
# modifier's duration. Several active "dr" modifiers and the card's own DR
# add: OpenTemple keeps every DR entry apart (DamagePacket.AddPhysicalDR and
# AddDR, vendor/opentemple/Core/Systems/D20/Damage.cs:142-171), each reduces
# the damage by its amount (CalcDamageModFromDR, :345-360) and the reductions
# sum (GetOverallDamageByType, :260-297), as GCS sums a sheet's dr_bonus
# features into one DR per location (gcs_gurps). An optional
# "dr_bypass" label names what overcomes it (DR_BYPASS below); the label is
# kept on the unit's modifier record.
# SR_MOD: {op: "mod", stat: "sr", value: N} changes its holder's spell
# resistance for the modifier's duration. A positive N grants SR N (Spell
# Resistance, a mantle of spell resistance). Spell resistance does not stack,
# it overlaps: the holder's SR is the highest of its card's "sr" and its
# positive "sr" modifiers, whatever their bonus types (Epic Level Handbook,
# Greater Spell Resistance: the SR granted "does not stack, but overlaps
# with" other spell resistance; OpenTemple puts every source into one bonus
# list as bonus type 36, where only the highest counts:
# vendor/opentemple/Core/Systems/D20/Conditions/CommonConditionCallbacks.cs
# SpellResistanceMod_Callback, SpellEffectCallbacks2.cs
# SpellResistanceMod_spSpellResistance_Callback). A negative N lowers it
# (Spell Vulnerability, a shattermantle weapon): the reductions add up
# ("stack": true keeps several from one source) and come off that highest
# value, never below 0. Every caster level check against SR (an effect's
# "sr", a touch attack's "ray_cl", a sustained spell) and
# inspect_resistance read it (Turn.sr).
# TEMP_HP: {op: "mod", stat: "temp_hp", value: N or dice} gives its holder N
# temporary hit points for the modifier's duration (False Life, Righteous
# Fury, an amulet of tears). Lethal damage comes off them before hit points:
# OpenTemple's Temporary_Hit_Points condition (vendor/opentemple/Core/
# Systems/D20/Conditions/StatusEffects.cs:240-249, ApplyTemporaryHitpoints
# :3219-3259) takes each packet's final damage off its pool, lowers the pool
# by it and passes on only what the pool could not hold; a spent pool is
# removed (SIG_Temporary_Hit_Points_Removed). Temporary hit points do not
# stack with each other, they overlap (Magic Item Compendium, Mindfeeder:
# "As with temporary hit points, temporary power points do not stack with
# each other; they overlap ... the wielder gains only the higher of the two
# values"): the holder has the highest of its pools, a packet takes up to
# that much, and every pool loses what was taken. A new pool replaces a
# smaller one of its group and leaves a larger one standing. Healing does
# not refill a pool, and a pool that runs out its duration takes no hit
# points with it. Damage a pool takes is still damage dealt (SRD 3.5
# Concentration: "DC 10 + damage dealt"; Disarm: "If the defender's attack of
# opportunity deals any damage, your disarm attempt fails"): the
# Concentration checks (an attack of opportunity or readied action against a
# caster, a multi-round casting, a summoning, a held weapon boon) and an
# interrupted disarm count it (Turn.soaked). A pool is never below 1 point:
# dice whose lowest roll is under 1 ("1d4-6") are refused. Nonlethal damage
# reaches the holder's nonlethal total untouched. Turn.absorb.
# DRAIN_TEMP_HP: a profile's {"drain_temp_hp": {"turns": N, "group": G,
# "over": K}} gives the attacker temporary hit points equal to the hit points
# a damaging strike took from its target, as a TEMP_HP pool of group G for N
# of its turns (SRD 3.5 Vampiric Touch: "You gain temporary hit points equal
# to the damage you deal ... The temporary hit points disappear 1 hour
# later"). "over" caps the gain at the target's hit points before the strike
# plus K ("you can't gain more than the subject's current hit points +10,
# which is enough to kill the subject"). Damage the target's own temporary
# hit points took is damage dealt too, and those points are part of its
# current hit points: the gain is the hit points lost plus the points its
# pools absorbed, at most its hit points and highest pool before the strike
# plus K. (OpenTemple's script, vendor/opentemple/Scripts/Spells/
# VampiricTouch.cs:44-52, compares hit points only, so there a target's
# temporary hit points give the caster nothing; the row's text governs.)
# DR_BYPASS (owner ruling 2026-12-09, "each system's own rule"). D&D 3.5: a
# DR's label is "—" (nothing overcomes it) or alternatives joined by "or",
# each a property or several joined by "and" (SRD 3.5 Damage Reduction:
# "5/silver or magic", "10/cold iron and good"), from DR_PROPERTIES. A strike
# whose properties satisfy one alternative ignores that DR entirely
# (OpenTemple DamagePacket.GetDamageThatReductionAppliesTo,
# vendor/opentemple/Core/Systems/D20/Damage.cs:364-411: a DamageReduction
# whose attackPowerType overlaps the attack's is skipped; D20AttackPower.cs
# lists the same powers). A strike's properties: its profile "overcomes"
# list, its wielder's active "overcome.<property>" modifiers (Align Weapon)
# and its enhancement (the profile's "enhancement", or the wielder's
# "enhancement" modifiers, the higher): +1 counts as magic, +3 as cold iron
# and silver, +4 adamantine, +5 every alignment, +6 epic (SRD 3.5 DR rules;
# ELH epic). The card's own "dr" takes its label from the card's
# "dr_bypass"; each "dr" modifier from its own. Physical energy has no
# properties, so every DR applies to it. GURPS: a profile's "armor_divisor"
# divides the DR the strike meets, rounded down, minimum 0; a fractional
# divisor (0.5, 0.2, 0.1) multiplies it by 2, 5 or 10 and treats DR 0 as 1
# (Basic Set p. B378). No exchange between the two systems.
# REROLL_MISSES: {op: "mod", stat: "reroll_misses", value: 1} re-rolls each of
# its holder's missed melee attack rolls once, for the modifier's duration
# (Warhammer Fantasy Battle 8th edition, Hatred: "re-rolls all misses during
# the first round of combat"). "reroll_misses_faster" does the same only
# while the holder's card initiative is the target's or better and the target
# holds no "reroll_misses_faster" of its own (Always Strikes First: "if the
# model's Initiative is equal to or higher than his enemy's, he can re-roll
# failed misses ... fighting an enemy with the same ability ... neither
# model benefits"). The one re-roll a round of "reroll_miss_per_round" is
# spent first. Each re-roll is a "reroll_miss" event.
# KILLING_BLOW: a profile's "killing_blow" (true, or "heroic") slays the
# target of a melee strike whose attack roll is a natural 20, is confirmed
# as a critical hit and deals damage: its hit points go to 0 (3.5 vorpal:
# "upon a roll of natural 20 (followed by a successful roll to confirm the
# critical hit), the weapon severs the opponent's head"; Warhammer Fantasy
# Battle 8th edition, Killing Blow: "automatically slays his opponent -
# regardless of the number of wounds"). A creature immune to critical hits
# has no critical confirmed against it. A card whose "effect_immunities"
# list "killing_blow" is too large or too many for it ("only effective
# against infantry, cavalry and war beasts"); "heroic" ignores that
# ("works on any creature, regardless of size"). A blow whose damage a ward
# (DR, temporary hit points) stops entirely slays no one ("if passed, the
# ward save prevents all damage from the Killing Blow"). The strike event
# carries "killing_blow": true.
# ARMOUR_PIERCING: a profile's "armour_piercing": N lowers the AC its strike
# meets by N, at most the target card's "armor_bonus" (without one, its AC
# less its touch AC: armour, shield and natural armour): Warhammer Fantasy Battle 8th edition, Armour
# Piercing, "a further -1 armour save modifier". Not on a touch attack.
# SCALE_VS: a profile's "scale_vs": {"immunity": tag, "scale": N} multiplies
# its damage by N (as "scale") against a target whose card's
# "effect_immunities" list the tag: Warhammer Fantasy Battle 8th edition,
# Dragon Slayer, "when attacking monsters, the Slayer's attacks have the
# Multiple Wounds (D3) special rule", with "killing_blow" the tag the
# converter gives every model too large for a Killing Blow.
# DEATHBLOW: a card's "deathblow" names one of its abilities. Reduced to 0
# hit points by a melee strike, or by an "energy" effect whose condition is
# "stomp", the creature at once makes that ability's first profile strike,
# as a single attack, against the creature that struck it, before it falls
# (Warhammer Fantasy Battle 8th edition, Dwarfs, Deathblow: "reduced to 0
# Wounds by close combat Attacks or Stomps (but not Impact Hits) ... he can
# immediately make a single Deathblow attack before he is removed as a
# casualty"). Once a fight; its strike events carry "deathblow": true.
# VULNERABLE: a card's "vulnerable" lists damage kinds whose typed damage
# it takes doubled, after resistance (Warhammer Fantasy Battle 8th edition,
# Flammable: "each unsaved wound is doubled"). REGENERATION_BYPASS: a card's
# "regeneration_bypass" lists damage kinds that stop its actor's
# regeneration: typed damage of such a kind since its last turn began
# (the unit's "hurt_kinds") and it regains nothing at the start of its turn
# (the translator's "Fast healing ... bypassed by fire"; the same book's
# Regeneration: "if a unit is wounded by a Flaming Attack it loses the
# Regeneration rule for the remainder of the phase"). Turn.typed.
# CONCEALMENT_MOD: {op: "mod", stat: "concealment", value: N} gives its holder
# an N% miss chance (1..100) against every strike, rolled per attack after the
# hit like any concealment (Blur 20, Displacement 50). Several do not stack:
# the highest applies (TemplePlus to_hit_processing.py:120-123 takes the
# highest miss chance, and the higher of attacker's and defender's,
# :170-173; OpenTemple D20CombatSystem.cs:1172-1177). The holder's attacker
# ignores it with true sight in range or a seeing sense such as blindsight
# (OpenTemple SpellEffectCallbacks2.cs:3776-3783, Blur and Displacement's
# handler skipped for a true-seeing attacker, SpellEffects.cs:362 and 1607;
# D20CombatSystem.cs:1107-1110 blindsight) and while faerie fire outlines
# the holder (roster.Turn.concealment). A Blind-Fight reroll applies in
# melee (D20CombatSystem.cs:1194-1207).
# Skill and ability-check modifiers: {op: "mod", stat: S, value: N} where S is
# "skill.<name>", "skill.*" (every skill), "check.<ability>" or "check.*" (every
# ability check). The names and each skill's key ability are D35E's
# (Rughalt/D35E@54b36da4: module/config.js:765-815 keys, lang/en.json:227-271
# and 889-892 labels, template.json:608 Actor.templates.common.skills
# abilities; Speak Languages has none). A name is the casefolded label with
# spaces and parentheses as "_". Truespeak and Martial Lore are the PRC8 skills
# with no D35E key (vendor/prc8/nwn/nwnprc/trunk/2das/skills.2da rows 29 and
# 31, tlk/prc8_consortium.tlk.xml). A roll adds the named stat and the "*"
# stat, the way D35E adds every subtarget's consolidated change into one
# changeBonus (module/actor/entity.js:3058-3059, 3100); skill changes never
# reach ability checks and check changes never reach skills (entity.js:5740).
# A mod op may carry a bonus type ("bonus"): active modifiers to one stat
# consolidate by type the way D35E's _parseChange does across every source
# (module/actor/entity.js:338-346, called per subtarget at 1788-1810):
# untyped, dodge and penalty values add; any other type keeps its highest
# bonus and its lowest penalty (mod_total). A modifier without one is untyped,
# so modifiers without bonus types sum as before. "<type>/<pool>" consolidates
# apart from plain "<type>": D35E consolidates each change subtarget on its own
# and adds the subtargets, so a converter names the subtarget as the pool when
# several subtargets reach one engine stat (d35e_import.change_bonus). A
# source replaces its own group.
# The table itself is skill_check.D35E_SKILLS (a leaf module the converters
# import without the engine).
D35E_SKILLS = skill_check.D35E_SKILLS
ABILITIES = skill_check.ABILITIES
SKILL_NAMES = skill_check.SKILL_NAMES
SKILL_ABILITY = skill_check.SKILL_ABILITY
D35E_SKILL_KEYS = skill_check.D35E_SKILL_KEYS
skill_name = skill_check.skill_name
skill_of = skill_check.skill_of


def modifier_stat(stat):
    """Whether a mod op may name this stat."""
    if stat in MODS or stat in SPELL_STATS:
        return True
    head, dot, tail = str(stat).partition(".")
    if not dot:
        return False
    if head == "skill":
        return tail == "*" or tail in SKILL_NAMES
    if head == "check":
        return tail == "*" or tail in ABILITIES
    if head in SPELL_STATS:
        return tail in SPELL_TAGS
    if head == "char":
        return tail in CHARACTERISTICS or tail in CHARACTERISTIC_BONUSES
    if head == "overcome":
        return tail in DR_PROPERTIES
    if head == "resist":
        # ENERGY_RESIST_MOD: energy resistance against one energy type.
        return tail in RESIST_ENERGIES
    if head == "aligned_d6":
        # ALIGNED_DICE granted to every weapon the wielder uses.
        return tail in ALIGNMENT_COMPONENTS
    if head in TEST_STATS:
        return TEST_NAME.fullmatch(tail) is not None
    return False


# ENERGY_RESIST_MOD: {op: "mod", stat: "resist.<energy>", value: N} gives its
# holder energy resistance N (an integer, 0 or more) against one of the five
# SRD energy types for the modifier's duration (Resist Energy, a ring of
# minor fire resistance, Energy Adaptation). Energy resistance does not stack:
# the holder's resistance to a type is the highest of its card's
# "resistance" entry and its active "resist.<type>" modifiers, whatever their
# bonus types (SRD 3.5 Resist Energy and Protection from Energy "overlap and
# do not stack"; Energy Adaptation, "does not stack with other forms of
# energy resistance", vendor/pcgen-rsrd/psionics/rsrd_spells.lst:435), and a
# card's "immune" stays immune. Each damage packet of that type is reduced
# by it, as a card's own resistance reduces it (fused_round.typed_damage;
# OpenTemple ResistElementsDamageResistance, vendor/opentemple/Core/Systems/
# D20/Conditions/SpellEffectCallbacks.cs:3789, reduces each packet of the
# spell's type).
RESIST_ENERGIES = ("acid", "cold", "electricity", "fire", "sonic")


# Spellcasting modifiers (migration/SPELLCASTING.md). A spell's effects carry
# "spell": [tags] (its class of magic, school, subschool and descriptors); a
# caster's "spell_dc" modifiers add to the save DC of any such effect and
# "spell_penetration" modifiers to its caster level check against spell
# resistance (Spell Penetration, SRD 3.5 feats). "spell_dc.<tag>" and
# "spell_penetration.<tag>" apply only to effects that carry the tag (Spell
# Focus names a school, Draconic Power an energy descriptor). Each roll adds
# the plain stat and every matching tagged stat, as skill modifiers add the
# named skill and "skill.*".
SPELL_STATS = ("spell_dc", "spell_penetration")
SPELL_TAGS = frozenset(
    # class of magic
    "arcane divine psionic "
    # schools (SRD 3.5) and psionic disciplines (Expanded Psionics Handbook)
    "abjuration conjuration divination enchantment evocation illusion necromancy transmutation "
    "universal clairsentience metacreativity psychokinesis psychometabolism psychoportation "
    "telepathy "
    # subschools
    "calling creation healing summoning teleportation scrying charm compulsion figment glamer "
    "pattern phantasm shadow "
    # descriptors
    "acid air chaotic cold darkness death earth electricity evil fear fire force good "
    "language_dependent lawful light mind_affecting sonic water".split()
)


# Bonus types that add (D35E _parseChange, entity.js:340 and 344).
STACKING_BONUSES = ("untyped", "dodge", "penalty")
BONUS = re.compile(r"[a-z][a-zA-Z_]*(?:/[A-Za-z][A-Za-z.]*)?")


def mod_concealment(mods):
    """The highest active "concealment" modifier (CONCEALMENT_MOD), else 0."""
    return max((m["value"] for m in mods if m["stat"] == "concealment"), default=0)


# SPEED_MOD: {op: "mod", stat: "speed", value: N} adds N feet (an integer,
# negative for a penalty) to its holder's land speed, "speed.fly" to a fly
# speed it already has (a creature without one gains none). Bonus types
# consolidate like every modifier (mod_total), the way TemplePlus adds each
# move-speed source to one typed BonusList (ET_OnGetMoveSpeedBase and
# ET_OnGetMoveSpeed hooks: vendor/templeplus/tpdatasrc/tpgamefiles/scr/
# tpModifiers/dash.py adds 5 untyped, armor_quickness.py 5 of type 12,
# enhancement). Haste's extra speed (group "haste.extra") counts as its own
# enhancement bonus of up to +30 ft., not more than the base speed (SRD
# Haste; OpenTemple SpellEffectCallbacks.cs:818-826 HasteMoveSpeed adds it
# as bonus type 12), so it does not stack with another enhancement bonus to
# speed. A speed never falls below 0.
def land_speed(speed, mods, haste=True):
    """The land speed after "speed" modifiers and haste (SPEED_MOD)."""
    rows = [m for m in mods if m["stat"] == "speed"]
    if haste and any(m.get("group") == "haste.extra" for m in mods):
        rows.append(dict(stat="speed", value=min(speed, 30), bonus="enhancement"))
    return max(0, speed + mod_total(rows)) if rows else speed


def fly_speed(fly, mods):
    """A fly speed after "speed.fly" modifiers (SPEED_MOD); none stays none."""
    rows = [m for m in mods if m["stat"] == "speed.fly"]
    return max(0, fly + mod_total(rows)) if rows and fly else fly


def mod_total(mods):
    """The value of one stat's active modifiers (MODS, bonus types)."""
    plain, typed = 0, {}
    for m in mods:
        kind = m.get("bonus", "untyped")
        if kind.partition("/")[0] in STACKING_BONUSES:
            plain += m["value"]
        else:
            pos, neg = typed.get(kind, (0, 0))
            typed[kind] = (max(pos, m["value"]), min(neg, m["value"]))
    return plain + sum(pos + neg for pos, neg in typed.values())


# DR_BYPASS vocabulary (see the DR_MOD note).
DR_PROPERTIES = ("magic", "adamantine", "cold_iron", "silver", "good", "evil", "lawful",
                 "chaotic", "epic", "bludgeoning", "piercing", "slashing")
ENHANCEMENT_OVERCOMES = ((1, ("magic",)), (3, ("cold_iron", "silver")), (4, ("adamantine",)),
                         (5, ("good", "evil", "lawful", "chaotic")), (6, ("epic",)))
NO_BYPASS = ("-", "—", "–")
# GURPS armor divisors (Basic Set p. B378): divisor -> DR multiplier for the
# fractional ones.
ARMOR_DIVISORS = {2: None, 3: None, 5: None, 10: None, 100: None, 0.5: 2, 0.2: 5, 0.1: 10}


def dr_token(text):
    word = " ".join(text.replace("-", " ").replace("_", " ").split()).replace(" ", "_")
    require(word in DR_PROPERTIES, "unknown DR bypass " + repr(text))
    return word


def dr_label(label):
    """A DR label as alternatives of property sets; () when nothing overcomes it."""
    require(isinstance(label, str) and bool(label.strip()), "invalid DR bypass label")
    text = label.strip().casefold()
    if text in NO_BYPASS:
        return ()
    return tuple(tuple(dr_token(t) for t in re.split(r"\s+and\s+", alt))
                 for alt in re.split(r"\s+or\s+", text))


def dr_overcome(label, props):
    """Whether a strike with these properties ignores a DR with this label."""
    return any(set(alt) <= set(props) for alt in dr_label(label))


def strike_properties(e, mods):
    """The DR properties of profile e struck by a unit with these modifiers."""
    props = set(e.get("overcomes", ()))
    props |= {m["stat"].partition(".")[2] for m in mods
              if m["stat"].startswith("overcome.") and m["value"] > 0}
    level = max(e.get("enhancement", 0), mod_total([m for m in mods if m["stat"] == "enhancement"]))
    for floor, gained in ENHANCEMENT_OVERCOMES:
        if level >= floor:
            props.update(gained)
    return sorted(props)


# EXTRA_HITS: Twin-linked's extra hit comes at two Degrees of Success, two
# d20 points each (the 40K idiom table: +10 per cent is +2 on a d20).
TWIN_LINKED_MARGIN = 4


def divide_dr(dr, divisor):
    """GURPS armor divisor applied to a DR (Basic Set p. B378)."""
    if divisor is None:
        return dr
    multiplier = ARMOR_DIVISORS[divisor]
    if multiplier is None:
        return max(0, dr // divisor)
    return max(dr, 1) * multiplier


# Ability-score modifiers (migration/D35E_IMPORT.md, "Ability scores"). A
# ``<ability>`` record adds to the score; a ``<ability>_set`` record replaces
# it (D35E change type "replace", module/actor/entity.js:2990-2992 at the
# pinned commit: total = replace + the other changes to the total).
ABILITY_SET = tuple(k + "_set" for k in ABILITIES)
MODS.update(ABILITIES, ABILITY_SET)
# D35E module/config.js:61-65 savingThrowMods.
SAVE_ABILITY = {"fort": "con", "ref": "dex", "will": "wis"}
MISSING_SCORE = "missing base score"


def score_modifier(score):
    """D35E entity.js:2999-3002: floor((total - 10) / 2), never below -5."""
    return max(-5, (score - 10) // 2)


def ability_rows(mods, k):
    return [m for m in mods if m["stat"] in (k, k + "_set")]


def base_score(card, k):
    score = card.get("attributes", {}).get(k)
    require(type(score) is int, MISSING_SCORE)
    return score


def effective_score(card, mods, k):
    """The score under its active modifiers. Several replacements of one
    score keep the highest, as D35E's _parseChange keeps the largest typed
    change (entity.js:323-350); added changes consolidate by bonus type
    (mod_total), so an untyped change adds and two enhancement bonuses keep
    the higher."""
    rows = ability_rows(mods, k)
    base = base_score(card, k)
    sets = [m["value"] for m in rows if m["stat"] == k + "_set"]
    return (max(sets) if sets else base) + mod_total([m for m in rows if m["stat"] == k])


def dex_stand_in(card):
    """The Dexterity modifier a card without a Dexterity score already
    carries: its initiative, the total its Dexterity feeds (SRD Initiative:
    the Dexterity modifier). OpenTemple's entangle penalty is a -4 on the
    creature's Dexterity as its stats derive it (SpellEffectCallbacks.cs:
    2086-2094 EntangleAttributeMalus, AbilityScoreLevel). None when the card
    has a score, or no integer initiative to read."""
    if type(card.get("attributes", {}).get("dex")) is int:
        return None
    x = card.get("initiative")
    return x if type(x) is int else None


# Every combatant's way out of an entanglement: OpenTemple offers Break
# Free (a standard action, D20ActionDef.cs:478-483) to any creature whose
# condition answers QUE_Is_BreakFree_Possible (SpellEffects.cs:1012,
# CommonConditionCallbacks.cs:37-47), which rolls the condition's own check
# (EntangleBreakFree, SpellEffectCallbacks.cs:1424). Here the check is the
# record's ``escape`` spec (Turn.escape); a turn adds this rule for a unit so
# entangled whose sheet has no release rule of its own (with_break_free).
BREAK_FREE = "Break Free"
BREAK_FREE_RULE = dict(time="main", held=True, cost={}, effects=[dict(op="release")])


def with_break_free(rules, unit):
    """``rules`` with BREAK_FREE added when ``unit`` is entangled with a way
    out (an escape spec, or a grapple by an effect), is not held by a
    creature, and has neither a release rule nor a rule of that name."""
    r = unit.get("entangled")
    if (not r or "held_by" in unit or not ("grapple" in r or r.get("escape"))
            or BREAK_FREE in rules
            or any(e["op"] == "release" for x in rules.values() for e in x["effects"])):
        return rules
    return {**rules, BREAK_FREE: BREAK_FREE_RULE}


def score_modifiers(card, mods, k):
    """(base, current) modifier of ability k under its active modifiers. A
    card without a Dexterity score stands in its initiative (dex_stand_in)
    for the base Dexterity modifier; only Dexterity added in even amounts
    moves it there, which changes the modifier by half that amount whatever
    the unknown score. No score is supplied: anything else is refused."""
    if k == "dex" and type(card.get("attributes", {}).get("dex")) is not int:
        base = dex_stand_in(card)
        rows = ability_rows(mods, k)
        total = mod_total([m for m in rows if m["stat"] == k])
        require(base is not None and all(m["stat"] == k for m in rows) and total % 2 == 0,
                MISSING_SCORE)
        return base, max(-5, base + total // 2)
    return score_modifier(base_score(card, k)), score_modifier(effective_score(card, mods, k))


def ability_delta(card, mods, k):
    """D35E entity.js:3004 modDiffs: the change in the ability modifier that
    the derived values (attack, damage, AC, saves, initiative, HP) take as a
    delta of the card's fused totals. Zero, and no base score needed, while
    no modifier to the score is active."""
    if not ability_rows(mods, k):
        return 0
    base, now = score_modifiers(card, mods, k)
    return now - base


def con_hp(card, mods, base_max):
    """D35E entity.js:776-779: Constitution adds con.mod x racial and class
    HD to maximum HP, plus active max_hp bonuses. ``base_max`` is the maximum
    without either. A lowered Constitution never takes the maximum below 1
    hit point per Hit Die (SRD Ability Score Loss: "A hit point score can't
    be reduced by Constitution damage or drain to less than 1 hit point per
    Hit Die"; PHB Constitution: a penalty never drops a Hit Die below 1); a
    maximum already under that takes no further loss."""
    hp_mod = mod_total([m for m in mods if m["stat"] == "max_hp"])
    if not ability_rows(mods, "con"):
        return hp_mod
    hd = card.get("hd")
    require(type(hd) is int and hd >= 0, MISSING_SCORE)
    con = ability_delta(card, mods, "con") * hd
    if con < 0:
        con = max(con, min(0, hd - (base_max + hp_mod)))
    return con + hp_mod


def check_ability_mod(card, stat):
    """An ability modifier needs the base score it changes (and HD for
    Constitution) when it is applied, never a default of 10."""
    k = stat.removesuffix("_set")
    if k in ABILITIES:
        base_score(card, k)
        if k == "con":
            hd = card.get("hd")
            require(type(hd) is int and hd >= 0, MISSING_SCORE)
    k = characteristic_of(stat)
    if k:
        base_characteristic(card, k)


def sync_con_hp(card, unit, d):
    """D35E entity.js:2008-2014: a change of maximum HP moves current HP by
    the same amount, capped by the new maximum. ``con_hp`` records the
    offset applied so far, so an expiry reverses it."""
    have = unit.get("con_hp", 0)
    want = con_hp(card, unit["mods"], d.max_hp - have)
    diff = want - have
    if not diff:
        return
    d.max_hp += diff
    d.hp = min(d.max_hp, d.hp + diff)
    if want:
        unit["con_hp"] = want
    else:
        unit.pop("con_hp", None)


def dex_ac_term(card, modifier, denied):
    """D35E entity.js:1991-2003: Dexterity adds to AC (capped by max_dex)
    unless the defender loses it; a negative modifier always applies."""
    if denied:
        return min(0, modifier)
    cap = card.get("max_dex")
    return modifier if cap is None else min(cap, modifier)


def dex_ac_delta(card, mods, denied):
    if not ability_rows(mods, "dex"):
        return 0
    base, now = score_modifiers(card, mods, "dex")
    return dex_ac_term(card, now, denied) - dex_ac_term(card, base, denied)


# ABILITY_DAMAGE: {op: "ability_damage", ability: <ability>, value: N or
# dice} deals that many points of ability damage to one score ("drain":
# true, ability drain); {op: "ability_heal", ability: <ability> or "all",
# value: N or dice} heals ability damage ("drain": true also restores
# drained points, after the damage), every point when it has no value.
# D35E's conditions "Ability Damaged" and "Ability Drained"
# (vendor/d35e/packs/conditions.db:3, :13): damage returns at 1 point a day,
# drain only by magic, so within an encounter each is one untyped penalty to
# the score that accumulates, kept as the modifier record of group
# "ability_damage.<k>" or "ability_drain.<k>" (until "encounter"); every
# derived value follows it as any ability modifier does (ability_delta,
# con_hp). OpenTemple keeps the loss as a stacking condition on the score
# (StatusEffects.cs:391-412 Temp_Ability_Loss / Damage_Ability_Loss,
# AbilityScoreLevel). A score is never lowered below 0 (the loss is capped at
# the score left). A score that damage or drain has brought to 0 (ABILITY_ZERO,
# conditions.db:13): "Strength 0 falls to the ground and is helpless",
# Dexterity 0 is paralyzed, Intelligence, Wisdom or Charisma 0 unconscious,
# so each of those leaves the creature helpless (Turn.helpless); Constitution
# 0 "is dead" (its HP drop to 0, Turn.sync_scores). The log names the score
# in the event's "stat" (an event's "ability" is the rule a unit used) and
# marks the fall to 0 with an "ability_zero" event. A penalty alone (a
# negative ``mod``) never does this: the 3.5 spells that impose one say the
# score cannot drop below 1 (ray of enfeeblement, touch of idiocy, bestow
# curse). A save halves the points rolled ("half"), rounding down.
#
# ABILITY_IMMUNE (loss_immunity): a target that takes no loss rolls nothing,
# neither spell resistance nor the save, and logs the reason. A construct is
# "not subject to ... ability damage, ability drain" and an undead "not
# subject to ... ability drain" and "immune to damage to its physical ability
# scores (Strength, Dexterity, and Constitution)" (vendor/d35e/packs/
# racial-hd.db:6 and :15), read from the card's "type"; a score the card
# lists as a nonability ("no Con score (nonability)" under "omitted", as
# d35e_import and the Codex creature converter write it) cannot be damaged;
# and a card may list "ability_damage" or "ability_drain" under
# "effect_immunities".
# The creature type gate (only / except / by_type) is read before this, so a
# by_type branch for a type that takes no loss runs in its place.
ABILITY_LOSS = ("ability_damage", "ability_drain")
PHYSICAL_ABILITIES = ("str", "dex", "con")


def loss_immunity(card, k, drain):
    """ABILITY_IMMUNE: why this card takes no damage (or drain) to score k,
    or None."""
    if ABILITY_LOSS[bool(drain)] in card.get("effect_immunities", []):
        return "immune"
    if "no " + k.capitalize() + " score (nonability)" in card.get("omitted", []):
        return "nonability"
    kind = (card.get("type") or {}).get("type")
    if kind == "construct" or kind == "undead" and (drain or k in PHYSICAL_ABILITIES):
        return kind
    return None


def validate_ability_loss(e):
    k = e.get("ability")
    if e["op"] == "ability_heal":
        require(k in ABILITIES or k == "all", "unknown ability")
        require(k != "all" or "value" not in e, "healing every score heals every point")
        if "value" in e:
            amount(e["value"])
    else:
        require(k in ABILITIES, "unknown ability")
        amount(e["value"])
    require(isinstance(e.get("drain", False), bool), "drain is true or false")
    if isinstance(e.get("value"), int):
        integer(e["value"], 0)


def loss_group(k, drain):
    return ("ability_drain." if drain else "ability_damage.") + k


def heals_loss(e, mods):
    """Whether an ability_heal effect has a loss record to heal in ``mods``."""
    names = ABILITIES if e["ability"] == "all" else (e["ability"],)
    groups = {loss_group(k, drain) for k in names
              for drain in ((False, True) if e.get("drain") else (False,))}
    return any(m["group"] in groups for m in mods)


def zero_scores(card, mods):
    """ABILITY_ZERO: the abilities that ability damage or drain has brought
    to 0 (or less, once a bonus that was holding the score up ends),
    Constitution included. A score without a loss record is never 0 here."""
    lost = {m["group"].partition(".")[2] for m in mods
            if m["group"].partition(".")[0] in ABILITY_LOSS}
    return [k for k in ABILITIES if k in lost and effective_score(card, mods, k) <= 0]


def ability_damage(modifier, halves):
    """D35E module/item/entity.js:2616-2619: floor(mod x damageMult); a
    negative modifier is never multiplied."""
    return modifier if modifier < 0 else modifier * halves // 2


# WFRP 2e / 40K Roleplay characteristics (tests/test_wfrp_characteristics.py).
# ``{op: mod, stat: "char.<k>", value: N}`` adds N to the d100 characteristic
# k (a "characteristic" modifier in vendor/deathwatch-foundry, e.g.
# src/packs-source/armor/histories/arm.json:14-17; a talent's "bonus"
# target in vendor/wfrp2e-foundry/packs/talents.db:51, Very Strong +5 S);
# "char.sb" / "char.tb" add to the Strength or Toughness Bonus itself. The
# bonus is the characteristic's tens digit ("a creature with Strength 41
# normally has a 4 Strength Bonus", vendor/deathwatch-foundry/src/
# packs-source/enemies/chaos/apostate-paragon.json:134 and :157). The card
# carries fused totals, as for ability scores: a WFRP profile's damage
# already holds the base Strength Bonus and the card's DR the base Toughness
# Bonus with its Armour Points (Wounds lost are "calculated after any
# deductions for Toughness Bonus or Armour Points", Old World Bestiary p.112,
# Treemen), so each moves by the change of its bonus. The other six change
# only d100 tests (D100_TEST below). Perception ("per") is the 40K
# Roleplay characteristic WFRP 2e folds into Intelligence (Dark Heresy core
# p. 23: WS, BS, S, T, Ag, Int, Per, WP, Fel).
CHARACTERISTICS = ("ws", "bs", "s", "t", "ag", "int", "per", "wp", "fel")
CHARACTERISTIC_BONUSES = ("sb", "tb")
MISSING_CHARACTERISTIC = "missing base characteristic"
# The owner's translator table (system-translator exchange-rates.md, 40K):
# T, Ag and WP feed Fortitude, Reflex and Will through the 3.5 save
# structure; an unmodified (Challenging +0) test is a d20 save against DC 15,
# and a d100 modifier of +10 is +2 on the d20 (codex_wh40krp_lib.idioms
# REFERENCE_DC and D20_PER_10). A creature with no 40K characteristics (a
# D&D, GURPS or Warhammer Fantasy card) answers a 40K test of T, Ag or WP
# that way (TRANSLATED_TEST).
TEST_SAVE = {"t": "fort", "ag": "ref", "wp": "will"}
TEST_SAVE_DC = 15
# PINNED: -20 to Ballistic Skill Tests, on the d20 (two points per 10).
PINNED_ACCURACY = -4


# 40K CRITICAL DAMAGE (Turn.forty_k_critical): the Deathwatch Critical Effect
# tables, by damage type, location and level; a hit location from the 40K
# table ("arms", "legs") reads the arm or leg table; the armour location of
# each table. A d100 test modifier on a d20 attack is 2 per 10.
CRITICAL_TYPES = ("energy", "explosive", "impact", "rending")
CRITICAL_LOCATIONS = {"head": "head", "arms": "arm", "arm": "arm", "body": "body",
                      "legs": "leg", "leg": "leg"}
CRITICAL_ARMOUR = {"head": "head", "arm": "arms", "body": "body", "leg": "legs", "hull": "body"}
CRITICAL_DAMAGE_SCALE = 2


def test_modifier_d20(percent):
    return int(percent) * 2 // 10


# BLIND_PENALTY: Blind is -30 to Weapon Skill Tests, Parry included (DH core
# 40931-40935, RT core 38888-38892, DW core 13486-13490); Blind Fighting
# makes it -15 (BC core 20829-20831). On the 3d6 Parry, -10 is -1, so -30
# is -3 and -15 the nearer whole step, -1.
def blind_penalty(training):
    return -15 if training >= 1 else -30


def blind_parry(training):
    return 1 if training >= 1 else 3


@functools.lru_cache(maxsize=1)
def critical_table():
    path = pathlib.Path(__file__).resolve().parent.parent / "reference" / "wh40k_critical_effects.json"
    return json.loads(path.read_text(encoding="utf8"))["tables"]


# SYNAPSE: the tests a Fearless Tyranid passes unrolled.
SYNAPSE_KINDS = ("fear", "pinning", "pinning_escape")
# FRENZIED (DW core, Frenzy talent): WS +10 (melee accuracy +2), S, T and WP
# +10, BS -20 (ranged accuracy -4), Int -20, no Parry, immune to Fear,
# Pinning and stunning (the Fatigue immunity has nothing to act on).
FRENZIED = (("accuracy.melee", 2), ("char.ws", 10), ("char.s", 10), ("char.t", 10),
            ("char.wp", 10), ("accuracy.ranged", -4), ("char.bs", -20), ("char.int", -20),
            ("frenzied_no_parry", 1), ("test_pass.fear", 1), ("test_pass.pinning", 1),
            ("test_pass.pinning_escape", 1), ("stun_immune", 1))
# MOB_RULE: the Willpower Tests that resist Fear (with Snap Out of It) and
# Pinning.
MOB_KINDS = ("fear", "snap_out", "pinning", "pinning_escape")


def nightmare_bane(e):
    """STUFF_OF_NIGHTMARES: a psychic power's hit (ffg_hit psychic), or a
    force, holy or sanctified weapon (profile daemonic_bane)."""
    return bool(e.get("ffg_hit", {}).get("psychic") or e.get("daemonic_bane"))


def fear_modifier(rating):
    """The Fear Test modifier: Table 9-6 (DEATHWATCH core) 0/-10/-20/-30 for
    Fear 1-4; Fear 5 is -50 (The Jericho Reach, the Hierophant's Fear 5
    (Paralyzing)), and each degree past it 10 more."""
    return {1: 0, 2: -10, 3: -20, 4: -30}.get(rating, -50 - 10 * (rating - 5))


@functools.lru_cache(maxsize=None)
def shock_table():
    """40K Fear: Table 9-7 The Shock Table (reference/wh40k_shock_table.json)."""
    path = pathlib.Path(__file__).resolve().parent.parent / "reference" / "wh40k_shock_table.json"
    return json.loads(path.read_text(encoding="utf8"))["rows"]


@functools.lru_cache(maxsize=None)
def vehicle_critical_table():
    """DEATHWATCH Rites of Battle p. 170, Table 4-2: one row per result 1-10."""
    path = pathlib.Path(__file__).resolve().parent.parent / "reference" / "wh40k_vehicle_critical.json"
    return json.loads(path.read_text(encoding="utf8"))["rows"]


def characteristic_of(stat):
    """The characteristic a "char.<k>" (or "char.sb"/"char.tb") stat changes."""
    head, dot, tail = str(stat).partition(".")
    if head != "char" or not dot:
        return None
    return {"sb": "s", "tb": "t"}.get(tail, tail if tail in CHARACTERISTICS else None)


def base_characteristic(card, k):
    value = card.get("characteristics", {}).get(k)
    require(type(value) is int, MISSING_CHARACTERISTIC)
    return value


def characteristic_bonus_delta(card, mods, k):
    """The change of the Strength (k="s") or Toughness (k="t") Bonus: the
    tens digit of the characteristic under its modifiers plus the modifiers
    to the bonus itself, less the base tens digit. Zero, and no base needed,
    while neither is modified."""
    value = [m for m in mods if m["stat"] == "char." + k]
    bonus = [m for m in mods if m["stat"] == "char." + k + "b"]
    if not value and not bonus:
        return 0
    base = base_characteristic(card, k)
    # A characteristic and its bonus are never below 0 (a percentage and its
    # tens digit); a change that would take either there is refused rather
    # than given a negative bonus the fused DR or damage never held.
    total = base + mod_total(value)
    # UNNATURAL_MULTIPLIERS: an Unnatural Characteristic (xN) multiplies the
    # tens digit (DEATHWATCH core p. 136: "select a Characteristic, and
    # double its bonus"), so a changed characteristic moves its bonus by N
    # per ten; an Unnatural (+N) trait adds a constant and moves nothing.
    times = card.get("unnatural_multipliers", {}).get(k, 1)
    now = total // 10 * times + mod_total(bonus)
    require(total >= 0 and now >= 0, "characteristic below 0")
    return now - base // 10 * times


def sync_tb_dr(card, unit, d):
    """A Toughness Bonus change moves the defender's DR, as a Constitution
    change moves HP (sync_con_hp); ``tb_dr`` records the offset applied so
    an expiry reverses it."""
    want = characteristic_bonus_delta(card, unit["mods"], "t")
    diff = want - unit.get("tb_dr", 0)
    if not diff:
        return
    require(d.dr + diff >= 0, "damage reduction below 0")
    d.dr += diff
    if want:
        unit["tb_dr"] = want
    else:
        unit.pop("tb_dr", None)


DICE = re.compile(r"([1-9][0-9]?)d([1-9][0-9]{0,3})([+-][0-9]{1,5})?")
BUILTINS = {
    # Initial effects represent explicitly active conditions at initiative.
    "Haste (active)": dict(
        time="initial",
        effects=[
            dict(op="mod", stat=k, value=1, group="haste." + k, until="end", turns="$haste_turns")
            for k in ("accuracy", "ac", "ref", "extra")
        ],
    ),
    "Evasion": dict(
        time="initial", effects=[dict(op="mod", stat="evasion", value=1, until="encounter")]
    ),
    "Improved Evasion": dict(
        time="initial",
        effects=[dict(op="mod", stat="improved_evasion", value=1, until="encounter")],
    ),
    "Greater Flurry": dict(
        time="main",
        effects=[
            dict(
                op="profile",
                accuracy="$flurry_accuracy",
                dice="$flurry_dice",
                bonus="$flurry_bonus",
                critical="$flurry_critical",
                offsets="iterative",
                extra_slots=2,
            )
        ],
    ),
    "Wholeness of Body": dict(
        time="main",
        cost={"healing": 1},
        when="injured",
        effects=[dict(op="heal", value="$healing")],
    ),
    "Patient Defense": dict(
        time="swift", cost={"ki": 1}, effects=[dict(op="mod", stat="ac", value=4, until="start")]
    ),
    "Legendary Resistance": dict(time="save", cost={"resistance": 1}, effects=[dict(op="pass")]),
    "Iron Heart Focus": dict(time="save", prepared=True, effects=[dict(op="reroll")]),
    "Wall of Blades": dict(
        time="before", prepared=True, weapon_counter=True,
        effects=[dict(op="replace_ac", value="$opposed_roll")]
    ),
    "Pearl of Black Doubt": dict(
        time="miss",
        free=True,
        melee_trigger="any_reach",
        effects=[dict(op="mod", stat="ac", value=2, until="start", stack=True, group="pearl")],
    ),
    "Afterimage": dict(
        time="hurt",
        cost={"image": 1},
        effects=[dict(op="mod", stat="phase", value=50, until="start")],
    ),
    "Recover": dict(time="swift", when="spent", lock_prepared=True, effects=[dict(op="recover")]),
    "Cosmic Assertion": dict(
        time="opponent_end",
        cost={"sovereign": 2, "command": 1},
        effects=[dict(op="concede", target="other", save="will", dc=20)],
    ),
    "Haste": dict(
        time="swift",
        cost={"haste": 1},
        effects=[
            dict(op="mod", stat=k, group="haste." + k, value=1, until="start")
            for k in ("ac", "accuracy", "ref", "extra")
        ],
    ),
    "Insightful Strike": dict(
        time="main",
        prepared=True,
        effects=[
            dict(
                op="profile",
                accuracy="$accuracy",
                dice="1d20",
                check_bonus="$concentration",
                fury=False,
            )
        ],
    ),
    "Greater Insightful Strike": dict(
        time="main",
        prepared=True,
        effects=[
            dict(
                op="profile",
                accuracy="$accuracy",
                dice="1d20",
                check_bonus="$concentration",
                scale=2,
                fury=False,
            )
        ],
    ),
}
KEYS = {
    "full_round",
    "melee_attack_action",
    "stance_change",
    "deflect",
    "adaptive_use",
    "verbal",
    "living_self",
    "needs_sight",
    "spoken_command",
    "melee_trigger",
    "weapon_counter",
    "uses_weapon",
    "will_only",
    "save_only",
    "stride",
    "additional",
    "ranged_trigger",
    "holding",
    "held",
    "requires_free",
    "manual",
    "forms",
    "unless_effect",
    "fatigue",
    "needs_status",
    "blocked_status",
    "opening",
    "max_current_hp",
    "time",
    "effects",
    "cost",
    "prepared",
    "free",
    "cooldown",
    "recharge",
    "seconds",
    "ready_time",
    "cast_concentration",
    "when",
    "requires",
    "source",
    "group",
    "requires_effect",
    "lock_prepared",
    "provokes",
    "opportunity_exemption",
}
OPS = {
    "frighten",
    "reflect",
    "inspect_resistance",
    "substitute",
    "save_bonus",
    "purge",
    "hold",
    "release",
    "trip",
    "disarm",
    "dream_call",
    "guard",
    "adapt",
    "energy",
    "native_check",
    "quick_contest",
    "opposed",
    "heal",
    "mod",
    "restore",
    "recover",
    "profile",
    "pass",
    "reroll",
    "replace_ac",
    "dodge_ac",
    "concede",
    "check",
    "cancel",
    "remove",
    "relocate",
    "weapon_boon",
    "summon",
    "dismiss",
    "area",
    "dot",
    "entangle",
    "test",
    "power_roll",
    "ability_damage",
    "ability_heal",
}
COMMON = {"reflect_tag", "condition", "contexts", "op", "target", "save", "dc", "half", "sr", "cl",
          "only", "except", "by_type", "spell"}
# Creature types: OpenTemple's MonsterCategory
# (vendor/opentemple/Core/Systems/D20/MonsterCategory.cs:3-20), the enum its
# spell scripts test with IsMonsterCategory (ScriptExtensions.cs:1048-1058).
# "beast" and "shapechanger" are its 3.0 leftovers, kept so its data loads.
CREATURE_TYPES = frozenset(
    "aberration animal beast construct dragon elemental fey giant humanoid magical_beast "
    "monstrous_humanoid ooze outsider plant shapechanger undead vermin".split()
)
# Subtypes are open (OpenTemple MonsterSubtype.cs:6-35 lists 28, the D35E
# bestiary records more: swarm, native, psionic ...): lower-case snake names.
SUBTYPE = re.compile(r"[a-z][a-z_]*")
TYPE_FILTERS = ("only", "except", "by_type")
# Alignments: OpenTemple's Alignment enum (vendor/opentemple/Core/Systems/D20/
# Alignment.cs:14-22), lower-cased, and 5e's "unaligned". A card's
# "alignment" is one of them. A card without one, or "unaligned", sets no
# component flag: neutral on both axes, as true_neutral (the 3.5 alignment
# spells define their neutral arm, HolySmite.cs:44-49; 5e "unaligned" is
# neither good nor evil, lawful nor chaotic).
ALIGNMENTS = ("lawful_good", "neutral_good", "chaotic_good", "lawful_neutral", "true_neutral",
              "chaotic_neutral", "lawful_evil", "neutral_evil", "chaotic_evil", "unaligned")
# What a filter's "alignments" may list: the four flags its spell scripts test
# (AlignmentExtensions.cs:33-51 IsLawful, IsChaotic, IsGood, IsEvil). A neutral
# target has none of a pair; a filter reaches it by its order (HolySmite.cs:44-49
# tests good, then evil, and leaves neutral to the last arm).
ALIGNMENT_COMPONENTS = ("lawful", "chaotic", "good", "evil")


def validate_creature_type(record):
    """A card's "type": {"type": <CREATURE_TYPES>, "subtypes": [names]}."""
    require(
        isinstance(record, dict)
        and set(record) == {"type", "subtypes"}
        and record["type"] in CREATURE_TYPES
        and isinstance(record["subtypes"], list)
        and all(isinstance(x, str) and SUBTYPE.fullmatch(x) for x in record["subtypes"])
        and len(set(record["subtypes"])) == len(record["subtypes"]),
        "invalid creature type",
    )


def validate_armour(card):
    """A card's "armour": {"points": n | {head, arms, body, legs: n},
    "table": "40k" | "wfrp" (with a map), "primitive": bool,
    "warp_warded": bool}. The card's
    "dr" already counts the body's points (fused_round.location_armour);
    a profile's pen and primitive act on them."""
    a = card["armour"]
    require(isinstance(a, dict) and "points" in a
            and set(a) <= {"points", "table", "primitive", "warp_warded"}, "invalid armour record")
    points = a["points"]
    if isinstance(points, dict):
        require(set(points) == set(f.ARMOUR_LOCATIONS), "armour map names head, arms, body, legs")
        for value in points.values():
            integer(value, 0)
        require(a.get("table") in f.HIT_LOCATION_TABLES, "location armour needs a hit location table")
        reference = points["body"]
    else:
        integer(points, 0)
        require("table" not in a, "uniform armour takes no hit location table")
        reference = points
    require(type(a.get("primitive", False)) is bool, "primitive must be boolean")
    require(type(a.get("warp_warded", False)) is bool, "warp_warded must be boolean")
    require(integer(card.get("dr", 0), 0) >= reference, "dr must count the body's Armour Points")


def validate_alignment(value):
    """A card's "alignment": one of ALIGNMENTS."""
    require(isinstance(value, str) and value in ALIGNMENTS, "invalid alignment")


def validate_type_match(m):
    """{"types": [...], "subtypes": [...], "alignments": [...]}: not all empty."""
    require(
        isinstance(m, dict)
        and set(m) <= {"types", "subtypes", "alignments"}
        and all(isinstance(m.get(k, []), list) for k in ("types", "subtypes", "alignments"))
        and (m.get("types") or m.get("subtypes") or m.get("alignments"))
        and all(x in CREATURE_TYPES for x in m.get("types", []))
        and all(isinstance(x, str) and SUBTYPE.fullmatch(x) for x in m.get("subtypes", []))
        and all(x in ALIGNMENT_COMPONENTS for x in m.get("alignments", [])),
        "invalid creature type match",
    )


def type_matches(record, m):
    """spell_utils.checkCategoryType (TemplePlus scr/spell_utils.py:284) is an
    any-of: the type is listed, or any of the creature's subtypes is."""
    return record["type"] in m.get("types", ()) or any(
        x in m.get("subtypes", ()) for x in record["subtypes"]
    )


def alignment_components(alignment):
    """The flags an alignment sets (Alignment.cs:8-12): "lawful_evil" is
    lawful and evil, "true_neutral" none."""
    return [x for x in alignment.split("_") if x in ALIGNMENT_COMPONENTS]


def match_parts(m):
    """(tests the creature type, tests the alignment) of one match."""
    return bool(m.get("types") or m.get("subtypes")), bool(m.get("alignments"))


def target_matches(card, m):
    """A match's parts all hold: the creature type test (any-of, above) and
    the alignment test, any listed flag set (HolySmite.cs:44 alignment.IsGood();
    OpenTemple ItemEffects.cs:1579 alignment & EVIL)."""
    by_type, by_alignment = match_parts(m)
    return (not by_type or type_matches(card["type"], m)) and (
        not by_alignment
        or any(x in m["alignments"] for x in alignment_components(card.get("alignment") or "")))
EXTRA = {
    "frighten": {"radius"},
    "weapon_boon": {"kind", "value", "rounds", "level", "concentration", "hit_effect", "mind_affecting"},
    "summon": {"duration", "count", "concentration"},
    "area": {"radius", "rounds", "center", "effects", "tags", "max_range", "pulse", "enter", "drift",
             "seek"},
    # Damage over time (Turn.afflict, Turn.dot_tick).
    "dot": {"value", "kind", "rounds", "now", "saved_rounds", "ends", "group", "burning"},
    # The entangled condition, or a grapple by an effect (Turn.entangle).
    "entangle": {"rounds", "escape", "anchored", "grapple", "pulse", "partial", "group"},
    "dismiss": {"rule", "range"},
    "hold": {"bonus", "escape", "pulse", "recharge"},
    "trip": {"bonus", "follow"},
    "substitute": {"value"},
    "save_bonus": {"value"},
    "purge": {"groups"},
    "guard": {"value", "reply"},
    "adapt": {"group"},
    "energy": {
        "value",
        "empower",
        "maximize",
        "kind",
        "bypass",
        "radius",
        "secondary",
        "limit",
        "center",
        "ignore_immunity",
        "packets",
        "weapon_blast",
        "ffg_hit",
        "cone",
        "line",
        "line_width",
        "max_range",
        "damaged",
    },
    "native_check": {"skill", "modifier", "effects", "context", "max_range"},
    "quick_contest": {"skill", "modifier", "resist", "resist_modifier", "effects", "max_range", "resisted_ability"},
    "opposed": {"modifier", "opponent", "effects"},
    "heal": {"value", "from_pool", "empower", "maximize", "fate_recovery"},
    "mod": {"stat", "value", "until", "turns", "stack", "group", "bonus", "empower", "maximize",
            "dr_bypass"},
    "restore": {"pool", "value"},
    # ABILITY_DAMAGE (Turn.ability_damage, Turn.ability_heal).
    "ability_damage": {"ability", "value", "drain", "empower", "maximize", "living"},
    "ability_heal": {"ability", "value", "drain"},
    "profile": {
        "ability_terms",
        "sb_damage",
        "contact",
        "flurry_slots",
        "power_category",
        "best_pair",
        "precision",
        "precision_when",
        "bypass_electric",
        "accuracy",
        "dice",
        "bonus",
        "critical",
        "multiplier",
        "offsets",
        "declare",
        "primary",
        "fatigue_exempt",
        "max_range",
        "close_range",
        "riders",
        "crit_riders",
        "aligned_dice",
        "extra_dice",
        "toxic",
        "power_field",
        "ray_cl",
        "drain_temp_hp",
        "damage_kind",
        "cutting_wound",
        "nonlethal_packets",
        "point_blank",
        "shoot_into_melee",
        "precise_shot",
        "deflectable",
        "ranged",
        "paid_slot",
        "extra_slots",
        "deceptive",
        "check_bonus",
        "nightmare",
        "scale",
        "fury",
        "on_hit",
        "touch",
        "confirm",
        "once",
        "requires_limb",
        "pen",
        "primitive",
        "primitive_pen_only",
        # Force, Holy and Sanctified: ignores the target's Daemonic toughness.
        "daemonic_bane",
        # INCORPOREAL: a Force weapon hurts the insubstantial; a "material"
        # attack of an incorporeal creature hurts the solid.
        "force_weapon",
        "material",
        # WARP_WEAPON: physical armour does not count.
        "ignore_armour",
        # 40K CRITICAL DAMAGE: the hit's damage type.
        "damage_type",
        "drop_lowest",
        "proven",
        "die_cap",
        "extra_hits",
        "stun_test",
        "snare",
        "overcomes",
        "enhancement",
        "armor_divisor",
        "killing_blow",
        "armour_piercing",
        "scale_vs",
    },
    "replace_ac": {"value"},
    "dodge_ac": {"value"},
    "check": {"modifier", "effects", "context"},
    "test": {"stat", "modifier", "kind", "dos", "effects", "fail", "degrees", "fail_degrees", "retest",
             "opposed", "fail_on", "max_range"},
    "power_roll": {"dice", "bonus", "threshold", "step", "effects", "fail", "degrees"},
    "remove": {"group"},
    "relocate": {
        "destination",
        "destination_plane",
        "boundary",
        "voluntary",
        "bypass_protection",
    },
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def amount(x, negative=False):
    """An integer or a dice expression; ``negative`` also accepts "-NdS+K"
    (ability damage: a mod that lowers a score by a roll)."""
    if isinstance(x, int):
        return integer(x)
    text = x[1:] if negative and isinstance(x, str) and x.startswith("-") else x
    require(isinstance(text, str) and DICE.fullmatch(text), "invalid dice " + str(x))
    return x


def effect_value(e):
    """The rolled value of an effect: an int as is, else its dice. "-NdS+K"
    rolls NdS+K and negates the total. "empower" adds half the rolled dice
    (not the flat bonus), rounded down: PRC8's PRCMaximizeOrEmpower
    (vendor/prc8/nwn/nwnprc/trunk/include/prc_inc_spells.nss:1918-1933).
    "maximize" with "empower" is the dice maximum plus half the normally
    rolled dice (SRD 3.5 Empower Spell; a maximized spell alone compiles to
    an integer, scripts/metamagic.py)."""
    x = e.get("value", 0)
    if isinstance(x, int):
        return x
    sign = -1 if x.startswith("-") else 1
    total, rolls, flat, sides = f.roll_dice_expr(x.lstrip("-"))
    if e.get("empower"):
        dice = total - flat
        top = len(rolls) * sides if e.get("maximize") else dice
        total = top + dice // 2 + flat
    return sign * total


def validate_type_filters(e, pools, depth):
    """only / except / by_type: the target's creature type decides whether,
    and which, effect lands (see Turn.effect)."""
    require(e["op"] not in ("guard", "summon", "dismiss", "disarm"),
            "creature type filters need a targeted effect")
    profile = e["op"] == "profile"
    for key in ("only", "except"):
        if key in e:
            validate_type_match(e[key])
    if "by_type" in e:
        require("cone" not in e and "line" not in e,
                "by_type cannot ride a cone or line: one roll covers every target")
        branches = e["by_type"]
        require(isinstance(branches, list) and branches, "by_type needs a list of branches")
        for branch in branches:
            require(isinstance(branch, dict) and isinstance(branch.get("effect"), dict),
                    "by_type branch needs an effect")
            validate_type_match({k: v for k, v in branch.items() if k != "effect"})
            alt = branch["effect"]
            require(
                isinstance(alt.get("op"), str)
                and (alt["op"] == "profile") == profile
                and alt["op"] not in ("guard", "summon", "dismiss", "disarm", "dream_call")
                and not set(alt) & {"radius", "cone", "line", "reflect_tag", *TYPE_FILTERS}
                and alt.get("target", "self") == e.get("target", "self"),
                "by_type replaces the effect on the same target",
            )
            validate_effect(alt, pools, depth + 1)


# Effects a persistent area applies to each creature in it each round
# (roster.Turn.area): damage, modifiers and entanglement on that creature.
AREA_EFFECTS = ("energy", "mod", "entangle")


def validate_area(e, pools, depth):
    """A persistent area of effect: a sphere of ``radius`` feet, fixed where
    it is cast (on the caster, or on its target with center "other"), that
    lasts ``rounds`` rounds and applies ``effects`` to each enemy inside it
    when cast and again at each of its caster's turn starts (SRD Acid Fog:
    "each round on your turn, starting when you cast the spell"; the
    heartbeat of NWN areas, vendor/prc8 .../spells/nw_s0_acidfogc.nss).
    With ``pulse: "occupant"`` it acts instead on each enemy that starts
    its own turn inside it while it lasts, never on the cast (the 5e
    "starts its turn in the area"). Saves, spell resistance and type
    filters ride each inner effect.

    ``enter`` also applies the effects to an enemy whose own movement
    carries it into the area from outside: "each" on every entry (the
    OnEnter script of NWN areas, vendor/prc8 .../spells/nw_s0_inccloudA.nss,
    whose OpenTemple twin is the OnEnterAoE event,
    Core/Systems/D20/Conditions/SpellEffectCallbacks2.cs:3399), "turn" on
    its first entry of a turn (5e: "enters the area for the first time on a
    turn").

    An area can move at each of its caster's later turn starts, before it
    acts: ``drift`` feet farther, along the ground, from where its caster
    stood when it was cast (SRD Cloudkill: each round its point of origin
    moves 10 ft. farther from where it was cast, along the ground), or,
    with ``seek``, up to that many feet along the ground toward the nearest
    living creature when none is inside (Spell Compendium Fire Spiders, left
    undirected).

    With no ``effects`` the area is a cloud: a zone of its ``tags`` (at
    least one) with no owner, no pulse and nothing applied, read by sight
    and movement (terrain.OBSCURING, terrain.SOLID_FOG): Fog Cloud and
    Obscuring Mist ["obscuring"], Solid Fog ["obscuring", "solid_fog"],
    Darkness ["dark", "shadowy", "magical_darkness"] (field_spells)."""
    integer(e["radius"], 1)
    integer(e["rounds"], 1)
    require(e.get("target") == "other" and e.get("center", "self") in ("self", "other"),
            "area origin")
    require(not set(e) & (COMMON - {"op", "target"}),
            "put saves, spell resistance and filters on the area's effects")
    if "max_range" in e:
        integer(e["max_range"], 1)
    require(e.get("pulse", "owner") in ("owner", "occupant"), "invalid area pulse")
    require(e.get("enter", "turn") in ("each", "turn"), "invalid area entry")
    for key in ("drift", "seek"):
        if key in e:
            integer(e[key], 1)
    require(not ("drift" in e and "seek" in e), "an area drifts or seeks, not both")
    require("drift" not in e or e.get("center") == "other",
            "a drifting area moves away from its caster")
    tags = e.get("tags", [])
    require(isinstance(tags, list) and all(isinstance(t, str) and t for t in tags),
            "invalid area tags")
    inner = e["effects"]
    require(isinstance(inner, list)
            and (inner or (tags and not set(e) & {"pulse", "enter", "drift", "seek"})),
            "an area needs effects")
    for sub in inner:
        require(
            isinstance(sub, dict) and sub.get("op") in AREA_EFFECTS
            and sub.get("target") == "other"
            and not set(sub) & {"radius", "cone", "line", "packets", "max_range", "reflect_tag"},
            "an area applies damage or modifiers to each creature in it",
        )
        validate_effect(sub, pools, depth + 1)


DOT_SAVES = ("fort", "ref", "will")


def validate_dot(e):
    """Damage over time: ``value`` of ``kind`` dealt at the start of each of
    the target's turns for ``rounds`` turns (PRC8 nw_s0_acidarrow.nss:96-148,
    OpenTemple D20ActionSystem.cs:3505-3510 with SpellEffectCallbacks.cs:4681).
    ``now`` deals one packet on application (OpenTemple SpellEffects.cs:3249,
    AcidDamage at ConditionAdd). ``saved_rounds`` is the duration a successful
    application save leaves (the save is partial, not negating). ``ends``
    {"save", "dc"} is a save each tick, before the damage, that ends the effect
    on a success (pcgen-rsrd psionics/rsrd_spells.lst:378); without ``rounds``
    only that save ends it."""
    amount(e["value"])
    require(isinstance(e.get("kind"), str) and e["kind"], "damage over time requires a type")
    require(e.get("target") == "other", "damage over time requires an opponent")
    require(not e.get("half"), "damage over time cannot be halved")
    require("rounds" in e or "ends" in e or e.get("burning") is True,
            "damage over time requires rounds or an ending save")
    if "burning" in e:
        # ON_FIRE (DEATHWATCH core p. 260): burns until put out (Turn.on_fire).
        require(e["burning"] is True and "rounds" not in e and "ends" not in e
                and "saved_rounds" not in e, "a fire burns until it is put out")
    if "rounds" in e:
        integer(e["rounds"], 0)
    require(type(e.get("now", False)) is bool, "now must be boolean")
    if "saved_rounds" in e:
        require("save" in e and "rounds" in e, "saved_rounds requires a save and rounds")
        integer(e["saved_rounds"], 0, e["rounds"])
    if "ends" in e:
        ends = e["ends"]
        require(isinstance(ends, dict) and set(ends) == {"save", "dc"}
                and ends["save"] in DOT_SAVES, "invalid ending save")
        integer(ends["dc"])
    require(isinstance(e.get("group", "dot"), str) and e.get("group", "dot"), "invalid group")


# The entangled condition and grapples by effects (Turn.entangle). An
# entanglement is escaped by a check against a DC (ESCAPES); a grapple by an
# effect by an opposed grapple check.
ESCAPES = ("str", "escape_artist", "grapple")


def validate_escape(x):
    require(isinstance(x, dict) and x and set(x) <= set(ESCAPES), "invalid escape checks")
    for dc in x.values():
        integer(dc, 1)


def validate_entangle(e, pools, depth):
    """The entangled condition on the target: -2 on attack rolls and -4
    Dexterity while it lasts (OpenTemple sp-Entangle On and sp-Web On,
    vendor/opentemple/Core/Systems/D20/Conditions/SpellEffects.cs:1970-1994
    and 4798-4822: ToHitBonus2 sub_100C6200 with 2, SpellEffectCallbacks2.cs:
    3758-3762; EntangleAttributeMalus, SpellEffectCallbacks.cs:2086-2095), and
    half speed (SRD Entangled), or no movement at all when ``anchored``
    (entangleMoveRestrict caps the move speed at 0, SpellEffectCallbacks2.cs:
    5193-5202; WebOnSpeedNull SpellEffectCallbacks.cs:3902). ``escape`` names
    the checks that end it and their DCs (a Strength check: EntangleBreakFree
    SpellEffectCallbacks.cs:1424-1446 and TurnBasedStatus_web_Callback
    :868-890 roll d20 + Strength modifier against the DC); ``partial`` is
    what a successful save leaves instead of nothing (anchored, escape).
    With ``grapple`` the effect grapples instead: an opposed grapple check on
    application and, with ``pulse``, a grapple check each round that applies
    the pulse when it succeeds (PRC8 Evard's Black Tentacles heartbeat,
    vendor/prc8/nwn/nwnprc/trunk/spells/nw_s0_evardsc.nss:56-72); the
    target cannot move and escapes by an opposed grapple check. ``rounds``
    counts the source's turn starts; without it an entanglement lasts until
    escaped, or while the persistent area that laid it lasts."""
    require(e.get("target") == "other", "entanglement requires an opponent")
    require(not e.get("half"), "entanglement cannot be halved")
    if "rounds" in e:
        integer(e["rounds"], 1)
    require(isinstance(e.get("group", "entangle"), str) and e.get("group", "entangle"),
            "invalid group")
    if "grapple" in e:
        integer(e["grapple"])
        require(not set(e) & {"escape", "anchored", "partial"},
                "a grapple by an effect is escaped by an opposed grapple check")
        if "pulse" in e:
            require(isinstance(e["pulse"], dict), "invalid grapple pulse")
            validate_effect(e["pulse"], pools, depth + 1)
        return
    require("pulse" not in e, "a pulse needs a grapple")
    require(type(e.get("anchored", False)) is bool, "anchored must be boolean")
    if "escape" in e:
        validate_escape(e["escape"])
    if "partial" in e:
        partial = e["partial"]
        require("save" in e and isinstance(partial, dict) and partial
                and set(partial) <= {"anchored", "escape"}, "invalid partial entanglement")
        require(type(partial.get("anchored", False)) is bool, "anchored must be boolean")
        if "escape" in partial:
            validate_escape(partial["escape"])


def grappled(u):
    """Held by a creature or grappled by an effect (Turn.entangle)."""
    return "held_by" in u or "grapple" in (u.get("entangled") or {})


def immobile(u):
    """Held in a grapple, or anchored or grappled by an effect (Turn.entangle)."""
    r = u.get("entangled") or {}
    return "snare" in u or "held_by" in u or bool(r.get("anchored") or "grapple" in r)


# GURPS resisted spells (quick_contest): the caster's spell skill against the
# subject's resisting attribute, read from the card's native_attributes. Will
# is its own score when the card has one, else IQ (GCS Basic Set attribute
# "will" has base "$iq": vendor/gcs-library/Library/Basic Set/Characters/
# C31R07.gcs:252-256; GCS spell rows name the resisting attribute in "resist",
# vendor/gcs-library/Library/Magic/Magic Spells.spl:484).
RESIST = ("st", "dx", "iq", "ht", "will")
QUICK_CONTEST_KEYS = {"op", "target", "skill", "modifier", "resist", "resist_modifier", "effects", "max_range",
                      "resisted_ability"}


def validate_quick_contest(e):
    require(set(e) <= QUICK_CONTEST_KEYS and e.get("target") == "other",
            "a quick contest names only its subject, skill, resistance and effects")
    integer(e["skill"])
    integer(e.get("resist_modifier", 0))
    require(e["resist"] in RESIST, "invalid resisting attribute")
    require(type(e.get("resisted_ability", False)) is bool, "resisted_ability is a boolean")


def gurps_success(total, target):
    """A 3d6 success roll (GURPS Basic Set 3e revised): a roll of 17 or 18
    always fails (p. 45); 3 or 4 is always a critical success, 5 at effective
    skill 15+, 6 at 16+ (p. 86)."""
    success = total <= 4 or (total <= 16 and total <= target)
    critical = total <= 4 or (total == 5 and target >= 15) or (total == 6 and target >= 16)
    return success, critical


# D100_TEST: a WFRP 2e / 40K Roleplay percentile test. ``{op: "test",
# target: "self"|"other", stat: <characteristic>, modifier: N, kind: name,
# dos: "tens"|"plus_one", effects: [...], fail: [...], degrees: [{min, effects}],
# fail_degrees: [{min, effects}], opposed: {stat, modifier, kind}}``.
# The tester is the effect's target: the actor ("self") or its opponent
# ("other"). It rolls d100 against its characteristic under its "char.<k>"
# modifiers, plus the test's modifier and its "test.all", "test.<k>" and
# "test.<kind>" modifiers; a roll equal to or under the total succeeds (Dark
# Heresy core p. 13; Black Crusade core p. 36). The "night_visual_perception"
# kind is a scene declaration for a Per test and can enable thermal optics.
# The test uses its own characteristic and dice. A card without the characteristic is
# refused. Degrees of Success and Failure: "tens" is Dark Heresy, Rogue Trader
# and Deathwatch, one per full 10 points (Deathwatch core p. 18, "for each full
# 10 points ... one Degree of Success"); "plus_one" is Only War and Black
# Crusade, one for the success or failure itself and one more per further 10
# points (Only War core p. 23). A failed test is re-rolled once (a test is
# never re-rolled twice): free when the tester holds a "test_reroll.<k>" or
# "test_reroll.<kind>" modifier (a talent's re-roll), else by spending a Fate
# point (the card's "fate" plus "fate" modifiers, less those spent). A
# "test_pass.<kind>" (or ".<k>") modifier passes the test unrolled with no
# Degrees (immunity: Fearless). An opposed test (Black Crusade core p. 37,
# Opposed Tests) has the other party roll its own characteristic: the tester
# wins when it succeeds and the other fails, or both succeed and it has more
# Degrees of Success; equal Degrees go to the higher Characteristic Bonus,
# then the lower roll; both failing is a stalemate, which the tester does not
# win. ``fail_on``: a roll of that or more always fails, whatever the target
# (Deathwatch core p. 186: "A Focus Power roll of 91-00 always fails").
# Success applies ``effects`` and then the one ``degrees`` tier with the
# highest ``min`` the Degrees reach; failure applies ``fail`` and the one
# ``fail_degrees`` tier. Tiers are alternatives, not cumulative, so a rule
# whose effect grows with Degrees lists each step whole (a tier of min 0 is
# the whole outcome at no Degrees, beside an empty ``effects``).
#
# RETEST (``retest: true``): a failed test's ``fail`` modifiers hold until the
# tester passes the same test again, rolled at the start of each of its own
# turns ("They may test to overcome the effects this talent each round until
# they either make it", WFRP 2e Unsettling, vendor/wfrp2e-foundry/packs/
# talents.db). The fail list is plain modifiers on the tester, each with its
# own group, lasting the encounter; a pass removes those groups. The tester
# carries the pending test as a "retests" record (Turn.retest_tick).
TEST_STATS = ("test", "test_reroll", "test_pass")
TEST_NAME = re.compile(r"[a-z][a-z_]*")
DOS_STYLES = ("tens", "plus_one")
TEST_KEYS = {"op", "target", "stat", "modifier", "kind", "dos", "effects", "fail", "degrees", "max_range",
             "fail_degrees", "opposed", "fail_on", "retest"}


def validate_tiers(tiers, pools, depth):
    require(isinstance(tiers, list) and tiers, "degree tiers are a non-empty list")
    last = -1
    for tier in tiers:
        require(isinstance(tier, dict) and set(tier) == {"min", "effects"}, "a tier is min and effects")
        integer(tier["min"], last + 1, 100)
        last = tier["min"]
        require(isinstance(tier["effects"], list) and tier["effects"], "a tier has effects")
        for sub in tier["effects"]:
            validate_effect(sub, pools, depth + 1)


def validate_test(e, pools, depth):
    require(set(e) <= TEST_KEYS, "a test names its tester, characteristic, modifier and effects")
    require(e["stat"] in CHARACTERISTICS, "a test rolls against a characteristic")
    integer(e.get("modifier", 0), -200, 200)
    if "max_range" in e:
        require(e.get("kind") in ("focus_power", "flame"), "test range requires a Focus Power or Flame test")
        integer(e["max_range"], 1)
    if "kind" in e:
        require(isinstance(e["kind"], str) and TEST_NAME.fullmatch(e["kind"]) is not None
                and e["kind"] not in CHARACTERISTICS and e["kind"] != "all", "invalid test kind")
    require(e.get("dos", "tens") in DOS_STYLES, "invalid Degrees of Success style")
    integer(e.get("fail_on", 100), 2, 100)
    require(any(k in e for k in ("effects", "fail", "degrees", "fail_degrees")), "a test has an outcome")
    for key in ("effects", "fail"):
        require(isinstance(e.get(key, []), list), key + " is a list")
        for sub in e.get(key, []):
            validate_effect(sub, pools, depth + 1)
    for key in ("degrees", "fail_degrees"):
        if key in e:
            validate_tiers(e[key], pools, depth)
    if "retest" in e:
        tester = e.get("target", "self")
        require(
            e["retest"] is True
            and not {"opposed", "fail_degrees", "fail_on"} & set(e)
            and isinstance(e.get("fail"), list) and e["fail"]
            and all(
                isinstance(m, dict) and m.get("op") == "mod" and m.get("until") == "encounter"
                and isinstance(m.get("group"), str) and m["group"]
                and m.get("target", "self") == tester
                and not set(m) - {"op", "target", "stat", "value", "until", "group"}
                for m in e["fail"])
            and len({m["group"] for m in e["fail"]}) == len(e["fail"]),
            "a retest holds plain grouped encounter modifiers on the tester until it passes",
        )
    if "opposed" in e:
        o = e["opposed"]
        require(isinstance(o, dict) and set(o) <= {"stat", "modifier", "kind"} and o.get("stat") in CHARACTERISTICS
                and e.get("target", "self") == "self",
                "an opposed test is the actor's, against the other party's characteristic")
        integer(o.get("modifier", 0), -200, 200)
        if "kind" in o:
            require(isinstance(o["kind"], str) and TEST_NAME.fullmatch(o["kind"]) is not None
                    and o["kind"] not in CHARACTERISTICS and o["kind"] != "all", "invalid test kind")


# POWER_ROLL: the Dark Heresy (1st edition) Power Roll (core p. 158-159):
# the psyker rolls Psy Rating d10 (the rule's "dice") and adds Willpower Bonus
# ("bonus"); a total equal to or over the power's Threshold manifests it.
# Overbleed ("degrees" with "step"): for every full ``step`` points the total
# exceeds the Threshold the power grows; the tier with the highest ``min``
# reached applies, as for a test's Degrees. Native dice only: no d20 check.
def validate_power_roll(e, pools, depth):
    require(set(e) <= {"op", "target", "dice", "bonus", "threshold", "step", "effects", "fail", "degrees"}
            and e.get("target", "self") == "self", "a Power Roll is the psyker's own")
    m = DICE.fullmatch(str(e["dice"]))
    require(m is not None and not m[3], "a Power Roll is plain dice")
    integer(e.get("bonus", 0), 0, 100)
    integer(e["threshold"], 1, 1000)
    require(any(k in e for k in ("effects", "degrees")), "a Power Roll has an outcome")
    for key in ("effects", "fail"):
        require(isinstance(e.get(key, []), list), key + " is a list")
        for sub in e.get(key, []):
            validate_effect(sub, pools, depth + 1)
    require(("degrees" in e) == ("step" in e), "Overbleed tiers need their step")
    if "degrees" in e:
        integer(e["step"], 1, 100)
        validate_tiers(e["degrees"], pools, depth)


def degrees_of(style, target, roll, fail_on=101):
    """(success, degrees) of a d100 roll against a target number (D100_TEST)."""
    success = roll <= target and roll < fail_on
    # An automatic failure under the target (fail_on) has no margin.
    margin = (target - roll) if success else max(0, roll - target)
    degrees = margin // 10
    if style == "plus_one":
        degrees += 1
    return success, degrees


def tier(tiers, degrees):
    """The tier with the highest min the degrees reach, else None."""
    chosen = None
    for t in tiers or ():
        if degrees >= t["min"]:
            chosen = t
    return chosen


# Multi-second casting (rule key "seconds": N >= 2): a GURPS spell that takes
# N seconds to cast is N consecutive Concentrate maneuvers, the skill roll at
# the end of the last (GURPS Basic Set 4e p. B236 "Time Required"; 3e revised
# p. 148). One engine turn of a GURPS fighter is one second, as a one-second
# spell is one main action (gcs_gurps.compile_spell). The first main action
# starts the casting (unit record "casting"), each later own turn's main
# action continues it, and the Nth fires the rule: its costs, fatigue and
# effects are paid only then. Declaring another main action aborts at no
# cost; a passed or lost turn breaks the concentration. Injury, or a rolled
# active defense, while concentrating calls for a Will-3 roll on the next
# second (Concentrate, B366): a failure loses the spell, which must start
# over. Will is the card's native_attributes "will", else IQ. With
# "ready_time": true the seconds are Ready maneuvers, not Concentrate (a GURPS
# 4e attack with Takes Extra Time, p. B117): no Will-3 roll is owed.
#
# A D&D 3.5 spell with a casting time of N rounds (SRD 3.5 "Casting Time":
# 1 minute is 10 rounds) is the same record with "seconds": N, one engine
# turn of a D&D fighter being one round, and "cast_concentration":
# {"bonus": B, "spell_level": L}. The distraction is then the SRD 3.5
# Concentration check for injury while casting ("Concentration", Damage
# During the Action): d20 + B + the caster's Concentration modifiers against
# DC 10 + the damage taken since the last turn + L. A rolled active defense
# is not a distraction. A failure loses the spell: its costs are paid ("you
# lose the spell"), as roster.Turn.concentration_check pays them. As the
# engine's full-round casting does, the effect lands on the main action of
# the last round of casting.
CONCENTRATION_PENALTY = 3


def validate_seconds(spec):
    integer(spec["seconds"], 2, 3600)
    require(spec["time"] == "main" and (not spec.get("full_round") or spec.get("ready_time")),
            "multi-second casting is a main action")
    require(type(spec.get("ready_time", False)) is bool, "ready_time is a flag")
    if "cast_concentration" in spec:
        c = spec["cast_concentration"]
        require(isinstance(c, dict) and set(c) == {"bonus", "spell_level"},
                "cast_concentration names bonus and spell_level")
        integer(c["bonus"])
        integer(c["spell_level"], 0, 10)
        require(not spec.get("ready_time"), "a D&D casting is not a Ready maneuver")


# BLOCKING SPELL: a GURPS Blocking spell (Basic Set 3e revised p. 149; 4e
# p. B241) is cast as a defense against one attack about to land: a "before"
# rule whose only effect is a native_check (the spell roll against skill)
# holding exactly {"op": "cancel"}. On a success the attack misses, as any
# cancel does (the window's "cancel"); on a failure it lands. The rule pays
# its fatigue either way and spends the defender's reaction, so one blocking
# spell answers one attack per turn (Basic Set 3e revised p. 149, "only one
# Blocking spell per turn"). This is the one place a window-only effect may be
# nested: inside the spell roll that gates it.
def blocking_cancel(parent, sub):
    return parent.get("op") == "native_check" and sub == {"op": "cancel"}


def blocking_rule(effects):
    """A before rule's effects are one spell roll gating a cancel."""
    return (len(effects) == 1 and effects[0].get("op") == "native_check"
            and bool(effects[0].get("effects"))
            and all(blocking_cancel(effects[0], s) for s in effects[0]["effects"]))


# BLOCKING SPELL: a GURPS Blocking spell (Basic Set 3e revised p. 149; 4e
# p. B241) is cast as a defense against one attack about to land: a "before"
# rule whose only effect is a native_check (the spell roll against skill)
# holding exactly {"op": "cancel"}. On a success the attack misses, as any
# cancel does (the window's "cancel"); on a failure it lands. The rule pays
# its fatigue either way and spends the defender's reaction, so one blocking
# spell answers one attack per turn (Basic Set 3e revised p. 149, "only one
# Blocking spell per turn"). This is the one place a window-only effect may be
# nested: inside the spell roll that gates it.
def blocking_cancel(parent, sub):
    return parent.get("op") == "native_check" and sub == {"op": "cancel"}


def blocking_rule(effects):
    """A before rule's effects are one spell roll gating a cancel."""
    return (len(effects) == 1 and effects[0].get("op") == "native_check"
            and bool(effects[0].get("effects"))
            and all(blocking_cancel(effects[0], s) for s in effects[0]["effects"]))


# CRIT_RIDERS: a profile's "crit_riders" are typed damage packets that land
# only on a confirmed critical hit, after the profile's other riders: the
# 3.5 burst properties (DMG v3.5 p. 225, Flaming Burst: "+1d10 points of
# bonus fire damage on a successful critical hit. If the weapon's critical
# multiplier is x3, add an extra 2d10 points of fire damage instead, and if
# the multiplier is x4, add an extra 3d10"; Thundering, Icy and Shocking
# Burst the same). ``{kind, value}`` rolls value as written; with
# ``per_multiplier`` the value is plain dice "NdS" rolled (multiplier - 1)
# times N dice, the profile's own critical multiplier (2 when unset). A
# creature immune to critical hits never takes them (no confirmed critical).
# Each packet carries "critical": true in the strike's "riders".
def validate_crit_riders(e):
    riders = e.get("crit_riders", [])
    require(isinstance(riders, list), "crit_riders is a list")
    for rider in riders:
        require(isinstance(rider, dict) and set(rider) in ({"kind", "value"}, {"kind", "value", "per_multiplier"})
                and isinstance(rider["kind"], str) and rider["kind"], "invalid critical rider")
        amount(rider["value"])
        if "per_multiplier" in rider:
            m = DICE.fullmatch(str(rider["value"]))
            require(rider["per_multiplier"] is True and m is not None and not m[3]
                    and e.get("multiplier", 2) >= 2,
                    "a per-multiplier critical rider is plain dice on a multiplier of 2 or more")


# ALIGNED_DICE: a profile's "aligned_dice" are extra weapon damage dice that
# apply only against a target whose alignment sets one of the listed flags
# (target_matches): the 3.5 holy, unholy, axiomatic and anarchic properties
# (DMG v3.5 p. 225, +2d6 against evil, good, chaotic, lawful; OpenTemple
# ItemEffects.cs:1571-1586). Owner ruling 2026-12-09, "added before DR
# (3.5 RAW)": the dice join the weapon's damage and DR subtracts once from
# the total, the DR left after the base damage coming off the dice
# (fused_round extra_weapon_damage). Like other extra dice they are not
# multiplied on a critical hit. A target without an alignment takes none.
# The strike event lists each applied entry with its roll ("aligned_dice").
# A wielder's "aligned_d6.<alignment>" modifiers (Holy Strike: "any weapon
# you wield is treated as a holy weapon") add N d6 against that alignment to
# every weapon profile, N the largest such modifier; they do not stack with a
# profile entry for that alignment alone ("doesn't stack with similar
# abilities"). Entries come in profile order, then lawful, chaotic, good, evil.
def validate_aligned_dice(e):
    dice = e["aligned_dice"]
    require(isinstance(dice, list) and dice, "aligned_dice is a non-empty list")
    for x in dice:
        require(isinstance(x, dict) and set(x) == {"alignments", "value"}
                and isinstance(x["alignments"], list) and x["alignments"]
                and all(a in ALIGNMENT_COMPONENTS for a in x["alignments"])
                and len(set(x["alignments"])) == len(x["alignments"])
                and isinstance(x["value"], str) and DICE.fullmatch(x["value"]) is not None,
                "invalid aligned dice")
    require("ray_cl" not in e and "damage_kind" not in e and "check_bonus" not in e,
            "aligned dice join weapon damage; this profile has none")


# EXTRA_DICE: a profile's "extra_dice" are untyped extra weapon damage dice
# (Vicious +2d6, Vampiric +1d6, Consumptive +1d8, Maiming 1d6 per step of the
# critical multiplier). Owner ruling 2026-12-09, "yes, before DR (3.5 RAW)":
# they join the weapon damage like ALIGNED_DICE, after them, and DR subtracts
# once. Each entry is {"value": dice} with optional flags, each true:
# "living" (only against a living target: one whose card type is not undead
# or construct; a card without a type is living), "per_multiplier" (only on
# a confirmed critical hit, plain dice "NdS" rolled N x (multiplier - 1)
# times, the profile's multiplier, 2 when unset, as CRIT_RIDERS), and
# "drain" (the wielder heals the entry's roll, at most the extra damage that
# got through DR). The strike event lists each rolled entry ("extra_dice").
# Damage to the wielder on a hit (Vicious) is an on_hit energy effect with
# no target, which lands on the wielder. "within": N (feet) rolls the entry
# only while the foes stand at most N feet apart (DEATHWATCH core: Astartes
# melta weapons deal an extra 1d10 Damage at Short Range, half the range).
EXTRA_FLAGS = ("living", "per_multiplier", "drain")


# TOXIC (DEATHWATCH core p. 144, Rogue Trader core): "Anyone that takes Damage
# from a Toxic weapon after reduction for Armour and Toughness Bonus must make
# a Toughness Test with a -5 Penalty for every Point of Damage suffered ...
# Failure deals an immediate 1d10 points of Impact Damage ... with no
# reduction from Armour or Toughness Bonus." A profile's "toxic" is
# {"per_point": -5, "scale": S, "value": dice}: the damage the strike dealt,
# divided by the damage scale S (rounded up), is the 40K points the penalty
# counts; on a failed test "value" lands as untyped "toxic" energy, no DR. A
# creature without characteristics takes the test as a Fortitude save
# (TEST_SAVE); a card listing "poison" under effect_immunities is immune.
# The Toxic trait (DW core 13997-14006, RT core 39262-39270): "a target hit
# by its natural weapons must make a Toughness Test ... 1d10 points of
# damage, ignoring Armour Points": "on_hit" tests every hit, damaging or
# not, and "soak": "tb" lands the value as a 40K hit that ignores armour
# but not Toughness.
def validate_toxic(e):
    t = e["toxic"]
    require(isinstance(t, dict) and {"per_point", "scale", "value"} <= set(t)
            <= {"per_point", "scale", "value", "on_hit", "soak", "airborne"}
            and type(t["per_point"]) is int and -50 <= t["per_point"] <= 0
            and type(t["scale"]) is int and 1 <= t["scale"] <= 10
            and isinstance(t["value"], str) and DICE.fullmatch(t["value"]) is not None
            and t.get("on_hit", True) is True and t.get("soak", "tb") == "tb"
            and t.get("airborne", True) is True,
            "invalid toxic")


def validate_extra_dice(e):
    dice = e["extra_dice"]
    require(isinstance(dice, list) and dice, "extra_dice is a non-empty list")
    for x in dice:
        require(isinstance(x, dict) and "value" in x and set(x) <= {"value", "within", *EXTRA_FLAGS}
                and all(x[k] is True for k in EXTRA_FLAGS if k in x)
                and (type(x.get("within", 1)) is int and x.get("within", 1) >= 1)
                and isinstance(x["value"], str) and DICE.fullmatch(x["value"]) is not None
                and not (x.get("per_multiplier") and DICE.fullmatch(x["value"])[3]),
                "invalid extra dice")
    require("ray_cl" not in e and "damage_kind" not in e and "check_bonus" not in e,
            "extra dice join weapon damage; this profile has none")


def living(card):
    """3.5 "living creature": not undead and not a construct."""
    return not card.get("type") or card["type"]["type"] not in ("undead", "construct")


def suffers(card):
    """POWER THROUGH PAIN's living creature: "things that are not machines,
    daemonic, or otherwise 'non-living'" (a 40K card's non_living flag, a
    3.5 undead or construct)."""
    return living(card) and not card.get("non_living")


def aligned_entries(e, mods):
    """The profile's aligned dice and those its wielder's modifiers grant."""
    entries = list(e.get("aligned_dice", []))
    if "ray_cl" in e or "damage_kind" in e or "check_bonus" in e:
        return entries
    for a in ALIGNMENT_COMPONENTS:
        n = max((m["value"] for m in mods if m["stat"] == "aligned_d6." + a), default=0)
        if n > 0 and not any(x["alignments"] == [a] for x in entries):
            entries.append(dict(alignments=[a], value=f"{n}d6"))
    return entries


def crit_rider_parts(e):
    """The packets a confirmed critical adds (CRIT_RIDERS), in order."""
    parts = []
    for rider in e.get("crit_riders", []):
        value = rider["value"]
        if rider.get("per_multiplier"):
            n, sides = value.split("d")
            value = f"{int(n) * (e.get('multiplier', 2) - 1)}d{sides}"
        parts.append(dict(kind=rider["kind"], value=value, critical=True))
    return parts


def validate_effect(e, pools, depth=0, *, direct_cast=True):
    require(depth < 5, "effects nested too deeply")
    op = e["op"]
    require(op in OPS, "unknown effect " + op)
    unknown = set(e) - COMMON - EXTRA.get(op, set())
    require(not unknown, "unknown effect fields " + str(unknown))
    require(e.get("target", "self") in ("self", "other"), "invalid target")
    if op == "disarm":
        require(e == {"op": "disarm", "target": "other"}, "disarm requires a selected opponent")
    if op == "weapon_boon":
        require(direct_cast and depth == 0, "a weapon boon must be cast directly")
        required = {"op", "kind", "value", "rounds", "level", "concentration"}
        secondary = {"sonic": "push_5", "negative": "max_hp_loss"}
        require(required <= set(e) <= required | {"hit_effect", "mind_affecting"}
                and e["kind"] in ("fire", "cold", "electricity", "force", "negative", "psychic", "sonic")
                and re.fullmatch(r"[1-5]d[68]", e["value"]) is not None
                and ("mind_affecting" not in e or e["kind"] == "psychic" and e["mind_affecting"] is True)
                and ("hit_effect" not in e or e["kind"] in secondary and secondary[e["kind"]] == e["hit_effect"]),
                "invalid typed weapon boon")
        integer(e["rounds"], 1, 10)
        integer(e["level"], 1, 9)
        if e["concentration"] is not None or e["kind"] not in ("fire", "cold", "electricity"):
            integer(e["concentration"])
    if "reflect_tag" in e:
        require(
            e["reflect_tag"] in ("charm", "fear", "command")
            and op == "mod"
            and e.get("target") == "other",
            "reflection requires a single targeted modifier",
        )
    if "contexts" in e:
        require(
            "save" in e
            and isinstance(e["contexts"], list)
            and all(isinstance(x, str) for x in e["contexts"]),
            "contexts require a save and tag list",
        )
    if "save" in e:
        require(e["save"] in ("fort", "ref", "will"), "invalid save")
        integer(e["dc"])
    if op == "frighten":
        require(set(e) == {"op", "target", "radius", "save", "dc"}
                and e["target"] == "other" and e["save"] == "will", "invalid frightened burst")
        integer(e["radius"], 1)
    if op == "summon":
        integer(e["duration"], 1)
        # SUMMON_COUNT: how many declared creatures one casting brings, an
        # int or dice (D35E summoning-roll-tables formulas "1d3", "1d4+1").
        if "count" in e:
            require(type(e["count"]) is not int or e["count"] >= 1, "invalid summon count")
            amount(e["count"])
            if isinstance(e["count"], str):
                # The lowest roll must bring a creature: "1d4-5" could roll
                # nothing (or less), which no summoning table offers.
                n, _, k = DICE.fullmatch(e["count"]).groups()
                require(int(n) + int(k or 0) >= 1, "invalid summon count")
        # SUMMON_CONCENTRATION: rounds the creatures stay once the caster
        # stops concentrating (Turn.release_concentration).
        if "concentration" in e:
            integer(e["concentration"], 0)
    if TYPE_FILTERS[0] in e or TYPE_FILTERS[1] in e or TYPE_FILTERS[2] in e:
        validate_type_filters(e, pools, depth)
    if op == "dismiss":
        require(isinstance(e.get("rule"), str) and e["rule"], "dismissal names its summoning rule")
        integer(e["range"], 0)
    if e.get("sr"):
        integer(e["cl"])
    if "spell" in e:
        require(isinstance(e["spell"], list) and len(set(e["spell"])) == len(e["spell"])
                and all(t in SPELL_TAGS for t in e["spell"]), "invalid spell tags")
    if "empower" in e:
        require(e["empower"] is True and isinstance(e.get("value"), str),
                "empower requires a dice value")
    if "maximize" in e:
        require(e["maximize"] is True and e.get("empower") is True,
                "a maximized value without empower is an integer")
    if e.get("half"):
        require(
            "save" in e and op in ("heal", "mod", "restore", "energy", "ability_damage"),
            "half requires a numeric saved effect",
        )
    if op == "guard":
        require(
            not depth
            and e.get("target", "self") == "self"
            and not set(e) - {"op", "value", "reply"},
            "guard requires a direct reaction",
        )
        integer(e["value"], 0)
        require(e["reply"].get("op") == "profile", "guard reply requires profile")
        validate_effect(e["reply"], pools, depth + 1)
    if depth and op in ("pass", "reroll", "replace_ac", "dodge_ac", "cancel"):
        raise ValueError("window-only effect cannot be nested")
    if op == "profile":
        require(
            not set(e).intersection({"save", "sr", "target"}), "put target saves and SR on a rider"
        )
    if op in (
        "check",
        "native_check",
        "opposed",
        "pass",
        "reroll",
        "replace_ac",
        "dodge_ac",
        "cancel",
        "recover",
    ):
        require(e.get("target", "self") == "self", "self-only operation")
    if op in ("hold", "trip"):
        integer(e["bonus"])
        require(e.get("target") == "other", "opponent required")
        if op == "hold":
            integer(e["escape"], 1)
            amount(e["recharge"])
            validate_effect(e["pulse"], pools, depth + 1)
        else:
            validate_effect(e["follow"], pools, depth + 1)
    if op in ("substitute", "save_bonus"):
        integer(e["value"])
    if op == "purge":
        require(isinstance(e["groups"], list) and e["groups"], "need removable groups")
    if op == "restore":
        require(e.get("target", "self") == "self", "restore only supports own pools")
    if op in ("heal", "mod", "restore", "replace_ac", "dodge_ac", "energy"):
        amount(e["value"], negative=op == "mod")
        # halve() floors: -7 would halve to -4, where 3.5 halves ability damage
        # to 3. Not needed by any converted row, so refused rather than guessed.
        require(not (e.get("half") and isinstance(e["value"], str) and e["value"].startswith("-")),
                "half of a negative dice value (ability damage) is not supported")
    if op == "dodge_ac":
        integer(e["value"], 1)
    if op in ("ability_damage", "ability_heal"):
        validate_ability_loss(e)
    if op == "heal" and "from_pool" in e:
        require(e["from_pool"] in pools, "missing healing pool")
    if op == "heal" and "fate_recovery" in e:
        require(
            e["fate_recovery"] is True and set(e) == {"op", "value", "fate_recovery"}
            and e["value"] == "1d5",
            "invalid Fate recovery",
        )
    if op == "energy":
        require(isinstance(e.get("kind"), str), "energy requires a type")
        if "damaged" in e:
            # DAMAGED: effects that follow only when the packet dealt damage
            # (40K Flame: "If they take damage, they must succeed on a second
            # Agility Test or catch on fire").
            require(isinstance(e["damaged"], list) and e["damaged"] and e.get("target") == "other",
                    "damaged needs effects on the opponent")
            for sub in e["damaged"]:
                validate_effect(sub, pools, depth + 1)
        if "ffg_hit" in e:
            hit = e["ffg_hit"]
            require(isinstance(hit, dict) and {"pen", "location"} <= set(hit) <= {"pen", "location", "fatigue_pen", "knockback", "felling", "snare", "psychic", "ignore_armour", "stun_test"}
                    and hit["location"] in ("body", "head", "rolled") and type(hit.get("fatigue_pen", False)) is bool
                    and ("ignore_armour" not in hit or hit["ignore_armour"] in ("all", "mundane"))
                    and type(hit.get("psychic", False)) is bool
                    and e.get("target") == "other" and e["kind"] in ("impact", "energy", "rending", "explosive"),
                    "invalid 40K focus hit")
            integer(hit["pen"], 0)
            if "stun_test" in hit:
                stun = hit["stun_test"]
                require(isinstance(stun, dict) and set(stun) == {"kind", "modifier"}
                        and stun["kind"] in ("shocking", "concussive", "psychic_scream_stun"), "invalid 40K focus hit")
                integer(stun["modifier"], -200, 0)
            if "felling" in hit:
                integer(hit["felling"], 0)
            if "snare" in hit:
                integer(hit["snare"], 0, 10000)
            if "knockback" in hit:
                move = hit["knockback"]
                require(e["kind"] == "impact" and isinstance(move, dict)
                        and set(move) == {"large_target_exception"} and type(move["large_target_exception"]) is bool,
                        "invalid telekinetic knockback")
        if "weapon_blast" in e:
            require(e["weapon_blast"] in ("individual", "shared") and e.get("center") == "other"
                    and type(e.get("radius")) is int and e["radius"] > 0
                    and not {"secondary", "limit", "packets", "only", "except", "by_type"} & e.keys(),
                    "weapon blast needs a freely affecting radius at the target and its damage rule")
        if "max_range" in e:
            integer(e["max_range"], 1)
        if "cone" in e:
            integer(e["cone"], 1)
            require(e.get("target") == "other" and "radius" not in e and "max_range" not in e,
                    "cone requires an aim target and an independent length")
        # LINE_AREA: {op: "energy", target: "other", line: N} is the SRD 3.5
        # line shape ("A line-shaped spell shoots away from you in a line in
        # the direction you designate", SRD Aiming a Spell; a line breath
        # weapon is 5 feet high and 5 feet wide, SRD Dragon, Breath Weapon):
        # N feet from the user toward its opponent, 5 feet wide unless
        # "line_width" says otherwise (a 5e ancient dragon's "90-foot line
        # that is 10 feet wide", SRD 5.1 Ancient Black Dragon). As a cone,
        # it hits every present creature in it but the user (allies too),
        # with one damage roll for them all (roster.Turn.line_effect,
        # terrain.within_line).
        if "line" in e:
            integer(e["line"], 1)
            require(e.get("target") == "other" and not {"radius", "max_range", "cone"} & e.keys(),
                    "line requires an aim target and an independent length")
        if "line_width" in e:
            require("line" in e, "a line width needs a line")
            integer(e["line_width"], 1)
        if "packets" in e:
            integer(e["packets"], 1, 100)
            require(not ({"radius", "cone", "line", "save"} & e.keys()),
                    "packet volley requires a single target without a save")
        if "radius" in e:
            integer(e["radius"], 0)
            require(
                e.get("center", "self") in ("self", "other") and e.get("target") == "other",
                "area origin",
            )
            integer(e.get("limit", 999), 1)
            if "secondary" in e:
                amount(e["secondary"])
    if op == "area":
        validate_area(e, pools, depth)
    if op == "relocate":
        destination = e.get("destination")
        require(
            isinstance(destination, list)
            and len(destination) == 3
            and all(type(x) in (int, float) and math.isfinite(x) for x in destination),
            "relocation requires a finite destination",
        )
        require(e.get("boundary") == "planar", "unsupported relocation boundary")
        require(
            isinstance(e.get("destination_plane"), str)
            and bool(e["destination_plane"].strip()),
            "relocation requires a destination plane",
        )
        require(type(e.get("voluntary", False)) is bool, "voluntary must be boolean")
        require(
            not e.get("voluntary") or e.get("target", "self") == "self",
            "only self relocation can be voluntary",
        )
        if "bypass_protection" in e:
            require(
                isinstance(e["bypass_protection"], str)
                and bool(e["bypass_protection"].strip()),
                "invalid displacement bypass",
            )
    if op == "restore":
        require(e["pool"] in pools, "missing pool " + e["pool"])
    if op == "inspect_resistance":
        require(e.get("target") == "other", "inspection requires opponent")
    if op == "dream_call":
        require(e.get("target") == "other", "dream needs an opponent")
    if op == "adapt":
        require(
            e.get("target") == "other" and "save" in e and e.get("group"),
            "adapt needs opposed save and group",
        )
    if op == "remove":
        require(bool(e["group"]), "missing group")
    if op == "dot":
        validate_dot(e)
    if op == "entangle":
        validate_entangle(e, pools, depth)
    if op == "mod":
        require(isinstance(e["stat"], str) and modifier_stat(e["stat"]), "unknown modifier")
        if e["stat"] in ABILITY_SET:
            integer(e["value"], 0)
            require(not e.get("half"), "a score replacement cannot be halved")
        if e["stat"] == "dr":
            integer(e["value"], 0)
        if e["stat"] == "gurps_regeneration_interval":
            integer(e["value"], 1)
        if e["stat"] in ("concealment", "force_field", "field_overload"):
            integer(e["value"], 1, 100)
        if e["stat"] in ("speed", "speed.fly"):
            integer(e["value"])
        if e["stat"] in ("field_ranged_only", "cannot_be_flanked", "initiative_roll_twice",
                         "optical_darkvision", "optical_infravision", "night_visual_spot",
                         "sealed_toxin_disease_ht", "olfactory_fright_will",
                         "night_visual_vision", "night_visual_percentile", "photon_flash_immune",
                         "max_hp", "stun_resist", "frenzied_no_parry", "stun_immune", "battle_rage", "pinned",
                         "reroll_miss_per_round", "reroll_misses", "reroll_misses_faster"):
            integer(e["value"], 1)
        if e["stat"] in ("force_field", "field_overload", "field_ranged_only"):
            require(isinstance(e.get("group"), str) and bool(e["group"].strip()),
                    "force field modifiers require a group")
        if e["stat"].startswith("resist."):
            integer(e["value"], 0)
        if e["stat"] == "sr":
            require(integer(e["value"]) != 0, "a spell resistance modifier grants or lowers SR")
        if e["stat"] == "temp_hp":
            # The lowest roll of "NdS+K" is N+K: a pool is at least 1 point.
            pool = e["value"]
            if isinstance(pool, str):
                dice = DICE.fullmatch(pool)
                pool = int(dice[1]) + int(dice[3] or 0) if dice else 0
            require(pool >= 1 and not e.get("stack"), "temporary hit points are a positive pool")
        if "dr_bypass" in e:
            require(e["stat"] == "dr" and isinstance(e["dr_bypass"], str)
                    and bool(e["dr_bypass"].strip()), "invalid DR bypass label")
            dr_label(e["dr_bypass"])
        if e["stat"] == "enhancement" or e["stat"].startswith(("overcome.", "aligned_d6.")):
            integer(e["value"], 0)
        require(e.get("until", "start") in ("start", "end", "encounter"), "invalid expiry")
        integer(e.get("turns", 1), 1)
        require(BONUS.fullmatch(str(e.get("bonus", "untyped"))) is not None
                and isinstance(e.get("bonus", ""), str), "invalid bonus type")
    if op == "quick_contest":
        validate_quick_contest(e)
    if op == "test":
        validate_test(e, pools, depth)
    if op == "power_roll":
        validate_power_roll(e, pools, depth)
    if op in ("check", "opposed", "native_check", "quick_contest"):
        integer(e.get("modifier", 0))
        if "max_range" in e:
            require(direct_cast and depth == 0, "a ranged native check must be cast directly")
            integer(e["max_range"], 0)
        if "context" in e:
            require(e["context"] == "night_visual_perception" or (
                op == "native_check" and e["context"] in (
                    "nonpenetrating_toxin_or_disease", "olfactory_fear", "fettered_focus",
                )
            ), "unknown check context")
        if op == "check":
            integer(e["dc"])
        if op == "opposed":
            integer(e["opponent"])
        if op == "native_check":
            integer(e["skill"])
        for sub in e["effects"]:
            if blocking_cancel(e, sub):
                continue
            validate_effect(sub, pools, depth + 1)
    if op == "profile":
        if "power_category" in e:
            require(
                not e.get("ranged") and e["power_category"] in POWER_FACTORS,
                "invalid Power Attack category",
            )
        if "precision" in e:
            amount(e["precision"])
        require(
            e.get("precision_when", PRECISION_WHEN) == PRECISION_WHEN,
            "precision_when must be " + PRECISION_WHEN,
        )
        integer(e["accuracy"])
        if "ability_terms" in e:
            terms = e["ability_terms"]
            require(
                isinstance(terms, dict)
                and set(terms) <= {"attack", "damage", "halves"}
                and all(terms.get(k) in (None, *ABILITIES) for k in ("attack", "damage"))
                and (terms.get("damage") is None
                     or type(terms.get("halves")) is int and -20 <= terms["halves"] <= 20),
                "ability_terms names an attack and damage ability with whole damage halves",
            )
        require(isinstance(e.get("sb_damage", False), bool),
                "sb_damage says whether damage adds the Strength Bonus")
        amount(e["dice"])
        require(isinstance(e["dice"], str), "profile needs dice")
        integer(e.get("critical", 20), 1, 20)
        integer(e.get("multiplier", 2), 1, 10)
        for k in ("bonus", "confirm", "check_bonus"):
            integer(e.get(k, 0))
        integer(e.get("scale", 1), 1, 10)
        require(e.get("deceptive", 0) <= 0 and e.get("deceptive", 0) % 4 == 0, "invalid exchange")
        offsets = e.get("offsets", [0])
        if "nightmare" in e:
            gate = e["nightmare"]
            require(
                not e.get("ranged")
                and not e.get("touch")
                and offsets == [0]
                and isinstance(gate, dict)
                and set(gate) == {"concentration", "multiplier"}
                and type(gate["multiplier"]) is int
                and gate["multiplier"] in (1, 2, 4),
                "invalid Nightmare Blade profile",
            )
            integer(gate["concentration"])
        for rider in e.get("riders", []):
            require(
                set(rider) == {"kind", "value"} and isinstance(rider["kind"], str), "invalid rider"
            )
            amount(rider["value"])
        validate_crit_riders(e)
        if "max_range" in e:
            integer(e["max_range"], 1)
        if "close_range" in e:
            integer(e["close_range"], 1, e["max_range"])
            require(
                e.get("ranged") and len(e.get("riders", [])) == 1,
                "close-range totals need a single ranged packet",
            )
        if "nonlethal_packets" in e:
            require(e["nonlethal_packets"] in (["base"], ["base", "fury"]),
                    "specify nonlethal base and optional Fury")
        if "drop_lowest" in e:
            # 40K Tearing and WFRP 2e Impact: roll extra damage dice, drop
            # that many of the lowest.
            integer(e["drop_lowest"], 1, 10)
            require("check_bonus" not in e and not e.get("best_pair"),
                    "dropped dice need an ordinary damage roll")
        if "proven" in e:
            integer(e["proven"], 1, 10)
            require("check_bonus" not in e and not e.get("best_pair"),
                    "proven dice need an ordinary damage roll")
        if "die_cap" in e:
            # 40K Primitive (X) (Only War, Black Crusade): each damage die
            # above X counts as X.
            integer(e["die_cap"], 1, 10)
            require("check_bonus" not in e and not e.get("best_pair"),
                    "capped dice need an ordinary damage roll")
        if "extra_hits" in e:
            # EXTRA_HITS (40K Semi-Auto and Full Auto Bursts, Twin-linked,
            # Storm): more damage rolls when the attack beats the AC by a
            # margin, each against the strike's DR.
            hits = e["extra_hits"]
            require(isinstance(hits, dict) and set(hits) == {"per", "max", "twin", "storm"}
                    and type(hits["twin"]) is bool and type(hits["storm"]) is bool,
                    "extra hits need per, max, twin and storm")
            integer(hits["per"], 0, 20)
            integer(hits["max"], 0, 20)
            require(hits["per"] > 0 and hits["max"] > 0 or not hits["per"] and not hits["max"],
                    "extra hits by margin need both a step and a cap")
            require(hits["per"] or hits["twin"] or hits["storm"], "extra hits need a source")
            require("check_bonus" not in e and not e.get("best_pair")
                    and not {"ray_cl", "damage_kind", "touch"} & set(e),
                    "extra hits need an ordinary weapon damage roll")
        if "stun_test" in e:
            stun = e["stun_test"]
            require(
                isinstance(stun, dict)
                and {"kind", "modifier"} <= set(stun) <= {"kind", "modifier", "on_damage"}
                and stun["kind"] in ("shocking", "concussive", "psychic_scream_stun")
                and type(stun.get("on_damage", False)) is bool,
                "invalid stun_test",
            )
            integer(stun["modifier"], -200, 0)
        if "snare" in e:
            integer(e["snare"], 0, 10000)
        if "overcomes" in e:
            # DR_BYPASS: the strike's declared DR properties.
            require(isinstance(e["overcomes"], list) and e["overcomes"]
                    and all(x in DR_PROPERTIES for x in e["overcomes"])
                    and len(set(e["overcomes"])) == len(e["overcomes"]), "invalid DR properties")
        if "enhancement" in e:
            integer(e["enhancement"], 0, 10)
        if "aligned_dice" in e:
            validate_aligned_dice(e)
        if "killing_blow" in e:
            require(e["killing_blow"] is True or e["killing_blow"] == "heroic",
                    "invalid killing blow")
        if "armour_piercing" in e:
            integer(e["armour_piercing"], 1)
        if "scale_vs" in e:
            sv = e["scale_vs"]
            require(isinstance(sv, dict) and set(sv) == {"immunity", "scale"}
                    and isinstance(sv["immunity"], str) and sv["immunity"],
                    "invalid scale against an immunity")
            integer(sv["scale"], 1, 10)
        if "extra_dice" in e:
            validate_extra_dice(e)
        if "toxic" in e:
            validate_toxic(e)
        if "power_field" in e:
            # POWER_FIELD: the weapon has the 40K Power Field quality.
            require(e["power_field"] is True and not e.get("ranged"), "power_field is a melee flag")
        if "armor_divisor" in e:
            d = e["armor_divisor"]
            require((type(d) is int and d in ARMOR_DIVISORS and d > 1)
                    or (type(d) is float and d in (0.5, 0.2, 0.1)), "invalid armor divisor")
            require("ray_cl" not in e and "damage_kind" not in e,
                    "an armor divisor acts on DR; this profile skips it")
        if "damage_type" in e:
            require(e["damage_type"] in CRITICAL_TYPES, "damage_type is energy, explosive, impact or rending")
        for key in ("force_weapon", "material"):
            if key in e:
                require(e[key] is True, f"{key} is true")
        if "ignore_armour" in e:
            require(e["ignore_armour"] == "mundane", "a profile's ignore_armour is mundane")
        if "pen" in e or "primitive" in e or "primitive_pen_only" in e:
            # 40K Roleplay Penetration and the Primitive quality act on the
            # target card's "armour" (validate_armour), so not on a packet
            # that skips armour.
            integer(e.get("pen", 0), 0)
            require(type(e.get("primitive", False)) is bool, "primitive must be boolean")
            if "primitive_pen_only" in e:
                require(e["primitive_pen_only"] is True and e.get("primitive") and e.get("pen", 0) > 0,
                        "Primitive-only Pen needs a Primitive weapon with positive Pen")
            require("ray_cl" not in e and "damage_kind" not in e,
                    "penetration and Primitive act on armour; this profile skips it")
        if "damage_kind" in e:
            # positive / negative: OpenTemple DamageType PositiveEnergy and
            # NegativeEnergy (Core/Systems/D20/DamageType.cs:22,25), the
            # energy op's kinds "positive" and "negative".
            require(e["damage_kind"] in {"acid", "cold", "electricity", "fire", "force", "sonic",
                                         "positive", "negative"},
                    "unsupported attack damage type")
        if "cutting_wound" in e:
            require(e["cutting_wound"] is True and "damage_kind" not in e and "ray_cl" not in e,
                    "cutting wounds require a physical weapon packet")
        if "drain_temp_hp" in e:
            drain = e["drain_temp_hp"]
            require(isinstance(drain, dict) and set(drain) <= {"turns", "group", "over"}
                    and isinstance(drain.get("group"), str) and bool(drain["group"].strip()),
                    "invalid temporary hit point drain")
            integer(drain["turns"], 1)
            integer(drain.get("over", 0), 0)
        if "ray_cl" in e:
            # A touch spell's caster level against the target's SR: a ray
            # (ranged touch) or a melee touch spell (Shocking Grasp).
            integer(e["ray_cl"], 1)
            require(e.get("touch") and not e.get("deflectable"), "a spell's SR check needs a touch attack")
        if "point_blank" in e:
            require(e.get("ranged") and type(e["point_blank"]) is bool, "ranged bonus only")
        if "shoot_into_melee" in e:
            require(
                e.get("ranged") and type(e["shoot_into_melee"]) is bool,
                "firing-into-melee needs a ranged profile",
            )
        if "precise_shot" in e:
            require(
                "shoot_into_melee" in e and e["precise_shot"] is False,
                "precise_shot only withholds Precise Shot from a firing-into-melee profile",
            )
        if "deflectable" in e:
            require(
                type(e["deflectable"]) is bool and e.get("ranged"),
                "deflectable requires ranged profile",
            )
        if "declare" in e:
            d = e["declare"]
            require(
                set(d) - {"immunity"} == {"name", "cost", "save", "dc", "effects"}
                and d.get("immunity") in (None, "stun")
                and isinstance(d["name"], str)
                and d["name"],
                "invalid declaration",
            )
            require(
                d["save"] in ("fort", "ref", "will") and d["cost"] and d["effects"],
                "invalid declaration save or costs",
            )
            integer(d["dc"])
            for key, n in d["cost"].items():
                require(key in pools, "missing declaration pool " + key)
                integer(n, 1, pools[key]["max"])
            for sub in d["effects"]:
                require(
                    sub.get("op") == "mod"
                    and sub.get("target") == "other"
                    and "save" not in sub
                    and not sub.get("sr"),
                    "declaration effects share one save",
                )
                validate_effect(sub, pools, depth + 1)
        if "paid_slot" in e:
            require(
                offsets == "iterative" and e["paid_slot"] in pools,
                "paid slot requires iterative and pool",
            )
        integer(e.get("extra_slots", 0), 0, 16)
        require(
            not e.get("extra_slots") or offsets == "iterative",
            "extra slots require iterative routine",
        )
        if offsets != "iterative":
            require(isinstance(offsets, list) and 0 < len(offsets) <= 64, "invalid slots")
            for n in offsets:
                integer(n)
        for sub in e.get("on_hit", []) + e.get("contact", []):
            validate_effect(sub, pools, depth + 1)


def bind(value, params):
    if isinstance(value, dict):
        return {k: bind(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [bind(v, params) for v in value]
    if isinstance(value, str) and value.startswith("$"):
        return params[value[1:]]
    return value


INERT_ITEM_KEYS = {"name", "family", "edition", "book", "page", "cost", "weight", "availability",
                   "encumbrance", "fields", "text"}
INERT_TEXT_KEYS = {"export", "family", "book", "name", "sha256"}


def validate_inert_item(record, label):
    """An inert item record (scripts/importers/inert_items.py): a converted
    Codex row with no combat rule. It names its source row and points at the
    row's text in the private export by digest; it holds no rule, pool or
    effect, so carrying it changes nothing in a fight (D35E ``loot``)."""
    require(isinstance(record, dict) and set(record) == INERT_ITEM_KEYS,
            "invalid inert item " + label)
    for key in ("name", "family", "edition"):
        require(isinstance(record[key], str) and bool(record[key].strip()),
                "invalid inert item " + key + " " + label)
    for key in ("book", "page", "cost", "weight", "availability", "encumbrance"):
        require(record[key] is None or isinstance(record[key], str),
                "invalid inert item " + key + " " + label)
    fields = record["fields"]
    require(
        isinstance(fields, dict)
        and all(isinstance(k, str) and (v is None or type(v) in (str, bool, int, float))
                for k, v in fields.items()),
        "invalid inert item fields " + label,
    )
    pointer = record["text"]
    require(
        isinstance(pointer, dict)
        and set(pointer) == INERT_TEXT_KEYS
        and pointer["export"] == "codex"
        and (pointer["family"], pointer["book"], pointer["name"])
        == (record["family"], record["book"], record["name"])
        and isinstance(pointer["sha256"], str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", pointer["sha256"])),
        "invalid inert item text pointer " + label,
    )


def validate_inventory(inventory):
    """Validate sourced property without turning it into encounter state."""
    require(isinstance(inventory, dict), "inventory must be a named object")
    for item, record in inventory.items():
        require(isinstance(item, str) and item.strip(), "invalid inventory item name")
        require(
            isinstance(record, dict)
            and not set(record) - {"state", "location", "sources", "counters", "item"},
            "invalid inventory record " + item,
        )
        if "item" in record:
            validate_inert_item(record["item"], item)
        require(
            record.get("state")
            in {"carried", "held", "worn", "integrated", "stored", "lost"},
            "invalid inventory state " + item,
        )
        require(
            isinstance(record.get("location"), str) and bool(record["location"].strip()),
            "inventory location required " + item,
        )
        sources = record.get("sources", [] if "item" in record else None)
        require(
            isinstance(sources, list) and (bool(sources) or "item" in record),
            "inventory sources required " + item,
        )
        for receipt in sources:
            require(
                isinstance(receipt, dict)
                and set(receipt) == {"name", "url", "sha256"}
                and isinstance(receipt["name"], str)
                and bool(receipt["name"].strip())
                and isinstance(receipt["url"], str)
                and receipt["url"].startswith("https://")
                and isinstance(receipt["sha256"], str)
                and bool(re.fullmatch(r"[0-9a-f]{64}", receipt["sha256"])),
                "invalid inventory source " + item,
            )
        counters = record.get("counters", {})
        require(isinstance(counters, dict), "invalid inventory counters " + item)
        for counter, spec in counters.items():
            require(isinstance(counter, str) and counter.strip(), "invalid inventory counter")
            require(
                isinstance(spec, dict)
                and set(spec) == {"current", "max", "protected", "source"},
                "invalid inventory counter " + item + "." + counter,
            )
            integer(spec["max"], 0)
            integer(spec["current"], 0, spec["max"])
            require(type(spec["protected"]) is bool, "protected must be boolean")
            receipt = spec["source"]
            require(
                isinstance(receipt, dict)
                and set(receipt) == {"name", "url", "sha256"}
                and isinstance(receipt["name"], str)
                and bool(receipt["name"].strip())
                and isinstance(receipt["url"], str)
                and receipt["url"].startswith("https://")
                and isinstance(receipt["sha256"], str)
                and bool(re.fullmatch(r"[0-9a-f]{64}", receipt["sha256"])),
                "invalid inventory counter source " + item + "." + counter,
            )


def validate_displacement_protections(card):
    """Bind passive displacement defenses to worn or integrated sourced items."""
    protections = card.get("displacement_protections", [])
    require(isinstance(protections, list), "displacement protections must be a list")
    inventory = card.get("inventory", {})
    for spec in protections:
        require(
            isinstance(spec, dict)
            and set(spec) == {"item", "boundary", "bypass", "source"},
            "invalid displacement protection",
        )
        item = spec["item"]
        require(
            item in inventory and inventory[item]["state"] in {"worn", "integrated"},
            "displacement protection requires worn item " + str(item),
        )
        require(spec["boundary"] == "planar", "unsupported displacement boundary")
        require(
            isinstance(spec["bypass"], list)
            and all(isinstance(x, str) and x.strip() for x in spec["bypass"]),
            "invalid displacement bypass list",
        )
        source = spec["source"]
        require(
            isinstance(source, dict)
            and set(source) == {"name", "url", "sha256"}
            and isinstance(source["name"], str)
            and bool(source["name"].strip())
            and isinstance(source["url"], str)
            and source["url"].startswith("https://")
            and isinstance(source["sha256"], str)
            and bool(re.fullmatch(r"[0-9a-f]{64}", source["sha256"])),
            "invalid displacement protection source",
        )


def validate_attribute_adjustments(card):
    """Bind an effective d20 attribute to an equipped, sourced item."""
    adjustments = card.get("attribute_adjustments", [])
    require(isinstance(adjustments, list), "attribute adjustments must be a list")
    require(
        not adjustments or card.get("system") in {"35", "hybrid"},
        "attribute adjustments require a d20 target",
    )
    inventory = card.get("inventory", {})
    seen = set()
    for spec in adjustments:
        require(
            isinstance(spec, dict)
            and set(spec)
            == {"item", "attribute", "base", "bonus", "effective", "keyed_delta", "source"},
            "invalid attribute adjustment",
        )
        item = spec["item"]
        attribute = spec["attribute"]
        require(
            item in inventory and inventory[item]["state"] in {"worn", "integrated"},
            "attribute adjustment requires worn item " + str(item),
        )
        require(attribute in {"str", "dex", "con", "int", "wis", "cha"}, "unknown attribute")
        require((item, attribute) not in seen, "duplicate attribute adjustment")
        seen.add((item, attribute))
        for field in ("base", "bonus", "effective", "keyed_delta"):
            integer(spec[field])
        require(spec["bonus"] != 0, "attribute adjustment cannot be zero")
        require(
            spec["base"] + spec["bonus"] == spec["effective"],
            "attribute adjustment arithmetic disagrees",
        )
        expected_delta = (spec["effective"] - 10) // 2 - (spec["base"] - 10) // 2
        require(spec["keyed_delta"] == expected_delta, "attribute modifier delta disagrees")
        require(
            card.get("attributes", {}).get(attribute) == spec["effective"],
            "effective attribute is not applied",
        )
        source = spec["source"]
        require(
            isinstance(source, dict)
            and set(source) == {"name", "url", "sha256"}
            and isinstance(source["name"], str)
            and bool(source["name"].strip())
            and isinstance(source["url"], str)
            and source["url"].startswith("https://")
            and isinstance(source["sha256"], str)
            and bool(re.fullmatch(r"[0-9a-f]{64}", source["sha256"])),
            "invalid attribute adjustment source",
        )
        require(
            source in inventory[item].get("sources", []),
            "attribute adjustment source is not attached to item",
        )


def validate_lethal_triggers(card, pools):
    """Validate automatic zero-HP effects without supplying scene rulings."""
    triggers = card.get("lethal_triggers", {})
    require(isinstance(triggers, dict), "lethal triggers must be a named object")
    for name, spec in triggers.items():
        require(isinstance(name, str) and name.strip(), "invalid lethal trigger name")
        require(
            isinstance(spec, dict)
            and set(spec) == {"pool", "radius", "burst", "kinds", "stabilize", "source"},
            "invalid lethal trigger " + str(name),
        )
        pool = spec["pool"]
        require(pool in pools, "missing lethal trigger pool " + str(pool))
        require(
            pools[pool].get("reset") == "day" and pools[pool].get("max") == 1,
            "lethal trigger requires a sourced once-per-day pool",
        )
        integer(spec["radius"], 1)
        integer(spec["stabilize"], 1)
        amount(spec["burst"])
        kinds = spec["kinds"]
        require(
            isinstance(kinds, list) and len(kinds) == 2
            and all(isinstance(k, str) and k.strip() for k in kinds)
            and kinds[0] != kinds[1],
            "split burst needs two distinct damage types",
        )
        source = spec["source"]
        require(
            isinstance(source, dict)
            and set(source) == {"name", "url", "sha256"}
            and isinstance(source["name"], str)
            and bool(source["name"].strip())
            and isinstance(source["url"], str)
            and source["url"].startswith("https://")
            and isinstance(source["sha256"], str)
            and bool(re.fullmatch(r"[0-9a-f]{64}", source["sha256"])),
            "invalid lethal trigger source",
        )
        require(
            pools[pool].get("reset_source", {}).get("sha256") == source["sha256"],
            "lethal trigger cadence and effect sources disagree",
        )


def validate(report):
    c = report["card"]
    errors = report["errors"]
    requested = {}
    try:
        integer(c.get("stunned_dex_loss", 0), 0)
        if "max_dex" in c:
            integer(c["max_dex"], 0)
        if "armor_bonus" in c:
            integer(c["armor_bonus"], 0)
        if "armor_check_penalty" in c:
            integer(c["armor_check_penalty"], high=0)
        if "armor_spell_failure" in c:
            integer(c["armor_spell_failure"], 0, 100)
            require("armor_category" in c, "armour spell failure needs its armour category")
        categories = {"light", "medium", "heavy"}
        if "armor_category" in c:
            require(c["armor_category"] in categories, "invalid armour category")
        if "armor_proficiency" in c:
            proficiencies = c["armor_proficiency"]
            require(isinstance(proficiencies, dict) and not set(proficiencies) - categories,
                    "armour proficiency names light, medium or heavy")
            for record in proficiencies.values():
                require(isinstance(record, dict) and set(record) == {"trained", "source"}
                        and type(record["trained"]) is bool and isinstance(record["source"], str)
                        and bool(record["source"].strip()), "armour proficiency needs explicit sourced status")
        if "armor_nonproficiency" in c:
            integer(c["armor_nonproficiency"])
        if "equipped_armour" in c:
            require(isinstance(c["equipped_armour"], str) and bool(c["equipped_armour"].strip()),
                    "invalid equipped armour")
        if "critical_damage" in c:
            spec = c["critical_damage"]
            require(isinstance(spec, dict) and set(spec) - {"table"} == {"levels", "hp_per_level"}
                    and spec.get("table", "creature") in ("creature", "vehicle")
                    and spec["levels"] == 10 and type(spec["hp_per_level"]) is int
                    and spec["hp_per_level"] >= 1
                    and type(c.get("hp")) is int and c["hp"] > spec["levels"] * spec["hp_per_level"],
                    "critical_damage needs levels 10, hp_per_level, and HP above the critical line")
        if "bestial" in c:
            require(c["bestial"] is True, "bestial is true")
        if "toxic_retaliation" in c:
            t = c["toxic_retaliation"]
            require(isinstance(t, dict) and set(t) == {"modifier", "value"}
                    and type(t["modifier"]) is int and -100 <= t["modifier"] <= 0
                    and isinstance(t["value"], str) and DICE.fullmatch(t["value"]) is not None,
                    "toxic_retaliation is {modifier, value}")
        if "crawler" in c:
            require(c["crawler"] is True, "crawler is true")
        if "hover_ceiling" in c:
            integer(c["hover_ceiling"], 1, 100)
        if "tyranid" in c:
            require(c["tyranid"] is True, "tyranid is true")
        if "synapse" in c:
            require(isinstance(c["synapse"], dict) and set(c["synapse"]) == {"range_ft"}
                    and type(c["synapse"]["range_ft"]) is int, "synapse is {range_ft}")
        if "instinct" in c:
            require(c["instinct"] in ("feed", "lurk"), "instinct is feed or lurk")
        if "incorporeal" in c:
            require(c["incorporeal"] in ("always", "phase"), "incorporeal is always or phase")
        if "warp_creature" in c:
            require(c["warp_creature"] is True, "warp_creature is true")
        if "blood_for_the_blood_god" in c:
            require(c["blood_for_the_blood_god"] in ("gore", "damage"),
                    "blood_for_the_blood_god is gore or damage")
        if "power_through_pain" in c:
            p = c["power_through_pain"]
            require(isinstance(p, dict) and set(p) == {"range_ft"} and type(p["range_ft"]) is int,
                    "power_through_pain is {range_ft}")
        if "non_living" in c:
            require(c["non_living"] is True, "non_living is true")
        if "mob_rule" in c:
            m = c["mob_rule"]
            require(isinstance(m, dict) and set(m) == {"kin", "range_ft", "bonus"}
                    and m["kin"] in ("ork", "gretchin") and type(m["range_ft"]) is int
                    and type(m["bonus"]) is int, "mob_rule is {kin, range_ft, bonus}")
        if "daemonic_presence" in c:
            p = c["daemonic_presence"]
            require(isinstance(p, dict) and set(p) == {"range_ft", "modifier", "tests", "enemies"}
                    and (p["range_ft"] is None or type(p["range_ft"]) is int and p["range_ft"] > 0)
                    and type(p["modifier"]) is int and p["modifier"] < 0
                    and p["tests"] and set(p["tests"]) <= {"wp", "t"} and type(p["enemies"]) is bool,
                    "daemonic_presence is {range_ft, modifier, tests, enemies}")
        if "stuff_of_nightmares" in c:
            require(c["stuff_of_nightmares"] is True, "stuff_of_nightmares is true")
        if "warp_instability" in c:
            require(c["warp_instability"] in ({"dice": "1"}, {"dice": "1d5"}),
                    "warp_instability is {dice: 1 or 1d5}")
        if "fear" in c:
            # 40K Fear (n): Fear Test Difficulties 1-4 (DEATHWATCH core Table 9-6).
            # Table 9-6 stops at 4; a printed Fear 5 (the Hierophant's
            # Paralyzing) is -50 (fear_modifier).
            require(type(c["fear"]) is int and c["fear"] >= 1, "fear is a rating of 1 or more")
        if "battle_brother" in c:
            require(c["battle_brother"] is True, "battle_brother is true")
        if "damage_scale" in c:
            require(type(c["damage_scale"]) is int and c["damage_scale"] >= 1,
                    "damage_scale is an integer of at least 1")
        if "unnatural_multipliers" in c:
            require(isinstance(c["unnatural_multipliers"], dict)
                    and set(c["unnatural_multipliers"]) <= {"s", "t"}
                    and all(type(n) is int and n >= 2 for n in c["unnatural_multipliers"].values()),
                    "unnatural_multipliers maps s or t to an integer of at least 2")
        if "characteristics" in c:
            require(isinstance(c["characteristics"], dict)
                    and set(c["characteristics"]) <= set(CHARACTERISTICS),
                    "characteristics names WS, BS, S, T, Ag, Int, Per, WP and Fel")
            for value in c["characteristics"].values():
                integer(value, 0)
        if "fate" in c:
            # Fate (or Infamy) points (D100_TEST): re-rolls of failed tests.
            integer(c["fate"], 0, 100)
        features = c.get("warblade_features", [])
        require(isinstance(features, list), "expected Warblade feature list")
        for feature in features:
            threshold = {"Battle Clarity": 1, "Battle Cunning": 7}.get(feature)
            require(
                threshold and c.get("classes", {}).get("warblade", 0) >= threshold,
                "unqualified Warblade feature",
            )
            integer(c["attributes"]["int"])
        for field in ("per_swing_power_cap", "slow_fall_ft"):
            if field in c:
                integer(c[field], 1)
        report.pop("fighter_checks", None)
        if "fighter_first_selections" in c:
            report["fighter_checks"] = qualification.fighter_history(c)
        if "audit_feats" in c or "feat_selections" in c:
            report["feat_checks"] = qualification.feat_audit(
                c, c.get("audit_feats", [])
            ) + qualification.selected_feats(c)
            errors.extend(
                "feat " + x["name"] + " " + x["status"]
                for x in report["feat_checks"]
                if x["status"] != "pass"
            )
        repertoire_sources = []
        if "warblade_preparation" in c:
            repertoire_sources = qualification.prepare_repertoire(c, c["warblade_preparation"])
        for label, raw in list(c.get("abilities", {}).items()):
            if isinstance(raw, dict) and "opentemple" in raw:
                require(c.get("system") in ("35", "hybrid"), "3.5 spell requires native target")
                require(not set(raw) - {"opentemple", "params"}, "unexpected OpenTemple override")
                rule, receipt, casting = opentemple_import.compile_entry(
                    raw["opentemple"], **raw.get("params", {})
                )
            elif isinstance(raw, dict) and "d35e" in raw:
                require(c.get("system") in ("35", "hybrid"), "3.5 spell requires native target")
                require(not set(raw) - {"d35e", "pack", "params"}, "unexpected D35E override")
                rule, receipt, casting = d35e_import.compile_entry(
                    raw.get("pack", "spells"), raw["d35e"], **raw.get("params", {})
                )
            elif importers.sheet_key(raw):
                # Converters in scripts/importers/ (PRC8, TemplePlus, 5e, GCS).
                try:
                    rules, receipt, casting = importers.compile_sheet_entry(
                        label, raw, c.get("system"), native_attributes=c.get("native_attributes"),
                    )
                except (KeyError, ValueError) as exc:
                    raise ValueError(f"{label}: {exc}") from None
                # Keep sheet order: it is the automatic fighter's priority.
                c["abilities"] = {
                    k2: v2
                    for k, v in c["abilities"].items()
                    for k2, v2 in (rules.items() if k == label else [(k, v)])
                }
                report.setdefault("spell_sources", []).append(receipt)
                if casting:
                    for name in rules:
                        report.setdefault("castings", {})[name] = casting
                continue
            else:
                continue
            c["abilities"][label] = rule
            report.setdefault("spell_sources", []).append(receipt)
            if casting:
                report.setdefault("castings", {})[label] = casting
        requested = {
            label: rule["transcription"]
            for label, rule in c.get("abilities", {}).items()
            if isinstance(rule, dict) and "transcription" in rule
        }
        for label, name in list(requested.items()):
            if name in combat_spells.DISMISSALS:
                require(c.get("system") in ("35", "hybrid"), "3.5 spell requires native target")
                raw = c["abilities"][label]
                require(not set(raw) - {"transcription", "params"}, "unexpected dismissal override")
                rule, receipt = combat_spells.compile_dismissal(name, **raw.get("params", {}))
                c["abilities"][label] = rule
                report.setdefault("spell_sources", []).append(receipt)
                del requested[label]
                continue
            if name in combat_spells.SUPPORTED:
                require(c.get("system") in ("35", "hybrid"), "3.5 spell requires native target")
                raw = c["abilities"][label]
                require(not set(raw) - {"transcription", "params"}, "unexpected combat spell override")
                rule, receipt = combat_spells.compile_spell(name, **raw.get("params", {}))
                c["abilities"][label] = rule
                report.setdefault("spell_sources", []).append(receipt)
                report.setdefault("castings", {})[label] = dict(
                    level=receipt["spell_level"], concentration=receipt["concentration"],
                )
                if "armor_casting" in receipt:
                    report["castings"][label]["armor_casting"] = receipt["armor_casting"]
                del requested[label]
                continue
            if name not in field_spells.SUPPORTED:
                continue
            require(c.get("system") in ("35", "hybrid"), "3.5 spell requires native target")
            raw = c["abilities"][label]
            require(not set(raw) - {"transcription", "params"}, "unexpected field spell override")
            rule, field, receipt = field_spells.compile_spell(name, **raw.get("params", {}))
            c["abilities"][label] = rule
            report.setdefault("spell_sources", []).append(receipt)
            if field:
                report.setdefault("fields", {})[label] = field
            if "armor_casting" in receipt:
                report.setdefault("castings", {})[label] = dict(
                    level=receipt["spell_level"], concentration=receipt["concentration"],
                    armor_casting=receipt["armor_casting"],
                )
            del requested[label]
        mapped = qualification.passive(c) + transcribed.expand(c) + repertoire_sources
        pins = c.get("reference_pins", {})
        require(isinstance(pins, dict), "expected named source hashes")
        for name, expected in sorted(pins.items()):
            receipt = transcribed.evidence(name)
            require(receipt["sha256"] == expected, "changed source " + name)
            if not any(item["name"] == name for item in mapped):
                mapped.append(receipt)
        if mapped:
            report["transcriptions"] = sorted(mapped, key=lambda item: item["name"])
        if report.get("spell_sources"):
            report["spell_sources"].sort(key=lambda x: (x["name"], x["level"], x["rounds"]))
    except (ValueError, KeyError, TypeError) as exc:
        errors.append("transcription: " + str(exc))
    ladder = c.get("fatigue_attack_ladder", [0])
    require(
        isinstance(ladder, list) and len(ladder) > 0 and ladder[0] == 0,
        "invalid attack fatigue ladder",
    )
    for value in ladder:
        integer(value, 0)
    integer(c.get("dex_denial_loss", 0), 0)
    require(isinstance(c.get("effect_immunities", []), list), "invalid effect immunities")
    if "deathblow" in c:
        # DEATHBLOW: an ability of the card with a melee profile strike.
        blow = c.get("abilities", {}).get(c["deathblow"]) if isinstance(c["deathblow"], str) else None
        require(isinstance(blow, dict) and any(
            x.get("op") == "profile" and not x.get("ranged") for x in blow.get("effects", [])),
                "deathblow names no melee strike of the card")
    if "type" in c:
        validate_creature_type(c["type"])
    if "armour" in c:
        try:
            validate_armour(c)
        except (ValueError, KeyError, TypeError) as exc:
            errors.append("armour: " + str(exc))
    traits = [(name, c[name]) for name in ("unnatural_toughness", "daemonic_toughness") if name in c]
    if traits:
        armour = c.get("armour")
        points = armour.get("points", 0) if isinstance(armour, dict) else 0
        body = points.get("body", 0) if isinstance(points, dict) else points
        try:
            remaining = c.get("dr", 0) - body
            for name, trait in traits:
                require(isinstance(trait, dict) and set(trait) == {"bonus", "source"}
                        and isinstance(trait["source"], str) and bool(trait["source"].strip()),
                        f"{name.replace('_', ' ').title()} needs a sourced contribution to DR")
                remaining -= integer(trait["bonus"], 0, remaining)
        except (ValueError, TypeError) as exc:
            errors.append("Toughness contributions: " + str(exc))
    if "alignment" in c:
        validate_alignment(c["alignment"])
    if "dr_bypass" in c:
        # DR_BYPASS: what overcomes the card's own DR.
        try:
            dr_label(c["dr_bypass"])
            require("armour" not in c, "a DR bypass label needs DR without location armour")
        except (ValueError, KeyError, TypeError) as exc:
            errors.append("dr_bypass: " + str(exc))
    try:
        validate_inventory(c.get("inventory", {}))
    except (ValueError, KeyError, TypeError) as exc:
        errors.append("inventory: " + str(exc))
    if "noncombat" in c:
        # Out-of-fight records (scripts/noncombat.py): validated, never compiled.
        try:
            noncombat.validate_noncombat(c["noncombat"])
        except (ValueError, KeyError, TypeError) as exc:
            errors.append("noncombat: " + str(exc))
    try:
        validate_displacement_protections(c)
    except (ValueError, KeyError, TypeError) as exc:
        errors.append("displacement protection: " + str(exc))
    try:
        validate_attribute_adjustments(c)
    except (ValueError, KeyError, TypeError) as exc:
        errors.append("attribute adjustment: " + str(exc))
    forms = c.get("forms", {})
    require(
        all(type(x.get("free_hand", False)) is bool for x in [c, *forms.values()]),
        "free_hand must be explicit boolean",
    )
    if forms or "initial_form" in c:
        require(c.get("initial_form") in forms, "unknown initial form")
        for label, form in forms.items():
            require(
                not set(form)
                - set(
                    "grips free_hand defense dodge repeat recovery unbalanced lost choices auto phase limb switch_hp switch_main protected spare_defense critical_immune item item_source draw_action draw_source stow_action stow_source".split()
                ),
                "unknown form field",
            )
            for key in ("defense", "dodge", "repeat", "recovery", "phase"):
                if key in form:
                    integer(form[key], 0, 100)
            if "switch_hp" in form:
                integer(form["switch_hp"], 1)
            if "spare_defense" in form:
                integer(form["spare_defense"], 0)
            for name in form.get("choices", []) + list(form.get("lost", {}).values()):
                require(name in forms, "unknown transition")
            for other in form.get("grips", []):
                require(
                    other in form.get("choices", [])
                    and form.get("item")
                    and forms[other].get("item") == form["item"],
                    "grip transition requires the same item",
                )
            for key in ("draw_action", "stow_action"):
                if key in form:
                    require(
                        form.get("item") and form[key] in ("move", "main"),
                        key + " requires an item and supported action",
                    )
            for key in ("item_source", "draw_source", "stow_source"):
                if key not in form:
                    continue
                receipt = form[key]
                allowed = {"name", "sha256", "url"} if key == "item_source" else {"name", "sha256"}
                require(
                    isinstance(receipt, dict)
                    and set(receipt) == allowed
                    and isinstance(receipt["name"], str)
                    and bool(receipt["name"].strip())
                    and isinstance(receipt["sha256"], str)
                    and re.fullmatch(r"[0-9a-f]{64}", receipt["sha256"]),
                    "invalid " + key,
                )
                if key == "item_source":
                    require(
                        form.get("item") and isinstance(receipt["url"], str)
                        and receipt["url"].startswith("https://"),
                        "item_source requires an item and source URL",
                    )
                else:
                    action_key = key.removesuffix("_source") + "_action"
                    require(action_key in form, key + " requires an action")
            if "draw_source" in form:
                source = qualification.feat_evidence("Quick Draw")
                require(
                    form["draw_source"] == source
                    or (
                        form["draw_action"] == "move"
                        and form["draw_source"] == action_evidence("draw a weapon")
                    ),
                    "changed draw action source",
                )
            if "stow_source" in form:
                require(
                    form["stow_source"] == action_evidence("sheathe a weapon"),
                    "changed stow action source",
                )
            if "auto" in form:
                require(form["auto"] in form.get("choices", []), "invalid automatic transition")
    rules = {}
    pools = c.get("pools", {})
    library = {**BUILTINS, **c.get("library", {})}
    if set(BUILTINS) & set(c.get("library", {})):
        errors.append("use distinct names for custom definitions")
    abilities = deepcopy(c.get("abilities", {}))
    for item in c.get("loadout", []):
        kit = c.get("equipment", {}).get(item)
        if not isinstance(kit, dict) or set(kit) - {"abilities", "pools", "source", "slot"}:
            errors.append("unknown or invalid equipment " + item)
            continue
        for dest, group in [(abilities, "abilities"), (pools, "pools")]:
            for key, value in kit.get(group, {}).items():
                if key in dest:
                    errors.append("duplicate equipped " + key)
                else:
                    dest[key] = deepcopy(value)
    c["pools"] = pools
    slots = [
        c["equipment"][k]["slot"]
        for k in c.get("loadout", [])
        if k in c.get("equipment", {}) and "slot" in c["equipment"][k]
    ]
    if len(slots) != len(set(slots)):
        errors.append("conflicting equipment slots")
    names = {}
    for label in library:
        names.setdefault(" ".join(label.casefold().split()), []).append(label)
    for k in c.get("features", []):
        matches = names.get(" ".join(k.casefold().split()), [])
        if (
            k not in library
            and len(matches) == 1
            and k not in c.get("omitted", [])
            and matches[0] not in abilities
            and matches[0] not in c["features"]
        ):
            abilities.setdefault(k, matches[0])
        if k in library and k not in c.get("omitted", []):
            abilities.setdefault(k, k)
    if set(c.get("traits", {})) - {"no_brain", "no_head", "no_neck", "critical_immune"}:
        errors.append("unsupported native traits")
    if any(type(x) is not bool for x in c.get("traits", {}).values()):
        errors.append("trait flags must be boolean")
    for k, p in pools.items():
        try:
            require(
                not set(p) - {"max", "current", "reset", "regen", "reset_source"},
                "unknown pool field",
            )
            integer(p["max"], 0)
            integer(p.get("current", p["max"]), 0, p["max"])
            integer(p.get("regen", 0), 0)
            require(
                p.get("reset", "manual") in ("round", "turn", "encounter", "day", "manual"),
                "unknown reset",
            )
            if "reset_source" in p:
                receipt = p["reset_source"]
                require(
                    "reset" in p
                    and isinstance(receipt, dict)
                    and set(receipt) == {"name", "sha256"}
                    and isinstance(receipt["name"], str)
                    and bool(receipt["name"].strip())
                    and isinstance(receipt["sha256"], str)
                    and re.fullmatch(r"[0-9a-f]{64}", receipt["sha256"]),
                    "invalid reset source",
                )
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"pool {k}: {exc}")
    try:
        validate_lethal_triggers(c, pools)
    except (ValueError, KeyError, TypeError) as exc:
        errors.append("lethal trigger: " + str(exc))
    for name, raw in abilities.items():
        try:
            if isinstance(raw, str):
                raw = {"template": raw}
            spec = deepcopy(library[raw["template"]]) if "template" in raw else {}
            spec.update({k: v for k, v in raw.items() if k not in ("template", "params")})
            spec = bind(spec, {**c.get("parameters", {}), **raw.get("params", {})})
            require(not set(spec) - KEYS, "unknown ability field " + str(set(spec) - KEYS))
            if "forms" in spec:
                require(
                    isinstance(spec["forms"], list)
                    and spec["forms"]
                    and set(spec["forms"]) <= set(forms),
                    "unknown ability form",
                )
            integer(spec.get("fatigue", 0), 0)
            require(spec["time"] in TIMES, "invalid window")
            require(spec["time"] not in ("hit", "parried") or spec.get("free") is True,
                    "a follow-up after a hit or a Parry is free")
            if "melee_trigger" in spec:
                require(
                    type(spec["melee_trigger"]) is bool or spec["melee_trigger"] == "any_reach",
                    "invalid melee trigger",
                )
            if "uses_weapon" in spec:
                # A follow-up strike (Furious Assault, Counter Attack) swings
                # this main-action weapon of the same card.
                require(isinstance(spec["uses_weapon"], str) and spec["time"] in ("hit", "parried"),
                        "uses_weapon names the weapon of a follow-up")
            if "weapon_counter" in spec:
                require(spec["weapon_counter"] is True and spec["time"] == "before",
                        "weapon counter requires an incoming attack window")
            if "save_only" in spec:
                require(spec["time"] == "pre_save" and spec["save_only"] in ("fort", "ref", "will"),
                        "invalid save filter")
            if "provokes" in spec:
                action = skill_check.ACTIONS_TABLE.get(spec["provokes"])
                exemption = spec.get("opportunity_exemption")
                require(
                    action
                    and (
                        action["provokes_aoo"] is True
                        or action["provokes_aoo"] == "varies"
                        and isinstance(exemption, str)
                        and exemption
                    ),
                    "unverified provoking action",
                )
            if "opportunity_exemption" in spec:
                require(
                    isinstance(spec["opportunity_exemption"], str)
                    and spec["opportunity_exemption"]
                    and "provokes" in spec,
                    "invalid opportunity exemption",
                )
            for key in ("needs_status", "blocked_status"):
                if key in spec:
                    require(isinstance(spec[key], str) and spec[key], "invalid status")
            if "opening" in spec:
                o = spec["opening"]
                require(
                    spec["time"] == "main"
                    and len(spec["effects"]) == 1
                    and spec["effects"][0].get("op") == "profile"
                    and spec["effects"][0].get("offsets") == "iterative"
                    and not spec.get("prepared"),
                    "opening replaces an ordinary iterative slot",
                )
                require(
                    set(o) == {"status", "dc", "notice", "contest", "after_rounds"}
                    and isinstance(o["status"], str)
                    and o["status"],
                    "invalid opening",
                )
                for k in ("dc", "notice", "contest"):
                    integer(o[k])
                integer(o["after_rounds"], 0)
            require(
                spec.get("when", "always")
                in ("always", "injured", "critical_hp", "spent", "would_hit", "first_turn"),
                "unknown condition",
            )
            integer(spec.get("cooldown", 0), 0)
            if "recharge" in spec:
                validate_recharge(spec)
            if "seconds" in spec:
                validate_seconds(spec)
            require("ready_time" not in spec or "seconds" in spec, "ready_time needs seconds")
            require("cast_concentration" not in spec or "seconds" in spec,
                    "cast_concentration needs seconds")
            if "max_current_hp" in spec:
                integer(spec["max_current_hp"], 1)
            require(isinstance(spec["effects"], list) and spec["effects"], "empty effects")
            if "melee_attack_action" in spec:
                require(
                    spec["melee_attack_action"] is True
                    and spec["time"] == "main"
                    and not spec.get("prepared")
                    and all(
                        e.get("op") == "profile" and not e.get("ranged") for e in spec["effects"]
                    ),
                    "invalid melee attack action",
                )
            for k, n in spec.get("cost", {}).items():
                require(k in pools, "missing pool " + k)
                integer(n, 1, pools[k]["max"])
            if spec["time"] == "initial":
                require(
                    not set(spec) - {"time", "effects", "source"},
                    "initial effects cannot consume actions or resources",
                )
                for e in spec["effects"]:
                    require(
                        e.get("op") == "mod"
                        and not set(e) - {"op", "stat", "value", "until", "turns", "group", "bonus", "dr_bypass"}
                        and type(e.get("value")) is int
                        and e.get("until") in ("end", "encounter"),
                        "initial effects require fixed self modifiers with explicit expiry",
                    )
            for e in spec["effects"]:
                validate_effect(e, pools)
                if e["op"] == "reflect" or spec["time"] == "targeted":
                    require(
                        spec["time"] == "targeted" and e == {"op": "reflect"},
                        "invalid reflection window",
                    )
                if e["op"] in ("substitute", "save_bonus"):
                    require(spec["time"] == "pre_save", "save modifier must precede the roll")
                if e["op"] == "disarm":
                    require(spec["time"] == "main" and len(spec["effects"]) == 1,
                            "disarm requires its own main action")
                if e["op"] == "recover":
                    require(
                        spec["time"] == "swift" and spec.get("lock_prepared"),
                        "recovery requires swift and preparation lock",
                    )
                if e["op"] in ("pass", "reroll"):
                    require(spec["time"] == "save", "save window required")
                if e["op"] in ("replace_ac", "dodge_ac", "cancel", "guard") or (
                    e["op"] == "native_check"
                    and any(blocking_cancel(e, sub) for sub in e["effects"])
                ):
                    require(spec["time"] == "before", "before window required")
            if (
                spec.get("free")
                and spec.get("time") in ("before", "save", "hurt")
                and not (spec.get("cost") or spec.get("prepared") or spec.get("cooldown")
                         or spec.get("recharge"))
            ):
                raise ValueError("free reactive effects need a limit")
            rules[name] = spec
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"{name}: {exc}")
    for status, defn in c.get("contests", {}).items():
        try:
            require(
                set(defn) in ({"attention", "defense"}, {"attention", "defense", "reroll_pool"}),
                "invalid contest fields",
            )
            integer(defn["attention"])
            integer(defn["defense"])
            if "reroll_pool" in defn:
                require(defn["reroll_pool"] in pools, "missing reroll pool")
        except (ValueError, TypeError, KeyError) as exc:
            errors.append(f"{status}: {exc}")
    for tag, values in c.get("save_context", {}).items():
        require(set(values) <= {"fort", "ref", "will"}, "invalid contextual save")
        for value in values.values():
            integer(value)
    if "training" in c:
        try:
            prepared = [requested.get(n, n) for n, r in rules.items() if r.get("prepared")]
            report["qualification"] = qualification.warblade(
                c["classes"], c["training"], prepared, c["prepared_limit"]
            )
            if any(r.get("stance_change") for r in rules.values()):
                require(
                    set(report["qualification"]["stances"])
                    == {"Pearl of Black Doubt", "Punishing Stance"},
                    "both stances required",
                )
            for stance in ("Pearl of Black Doubt", "Punishing Stance"):
                require(
                    (stance not in rules and stance not in requested.values())
                    or stance in report["qualification"]["stances"],
                    "unlearned stance " + stance,
                )
        except (KeyError, ValueError, TypeError) as exc:
            errors.append("training: " + str(exc))
    elif requested and any(
        r.get("prepared") or requested.get(n) in ("Punishing Stance", "Pearl of Black Doubt")
        for n, r in rules.items()
    ):
        report.setdefault("notes", []).append(
            "Warblade acquisition history absent. Explicit grants only, no training verification."
        )
        report["training_unverified"] = True
    policy = c.get("policy", list(rules))
    if not isinstance(policy, list) or len(policy) != len(set(policy)) or set(policy) != set(rules):
        errors.append("policy must order every enabled ability exactly once")
    for name in (
        set(c.get("features", []))
        - set(rules)
        - set(c.get("omitted", []))
        - set(c.get("passive_feats", {}))
    ):
        errors.append("unmapped ability " + name)
    groups = [
        e.get("group", e["stat"])
        for rule in rules.values()
        if rule["time"] == "initial"
        for e in rule["effects"]
    ]
    if len(groups) != len(set(groups)):
        errors.append("duplicate initial modifier group")
    if set(rules) & set(c.get("omitted", [])):
        errors.append("enabled and excluded overlap")
    for name, a in rules.items():
        if a.get("when") == "would_hit" and a["time"] != "before":
            errors.append("would_hit requires before")
        for dep in a.get("requires", []):
            if dep not in rules:
                errors.append(name + " requires " + dep)
    for name, a in rules.items():
        if a.get("requires") and name in a["requires"]:
            errors.append("self prerequisite " + name)
        if a.get("group"):
            errors.append("use group on modifier effects only")
        if a["time"] == "before" and not blocking_rule(a["effects"]) and any(
            e["op"] not in ("replace_ac", "dodge_ac", "cancel", "guard") for e in a["effects"]
        ):
            errors.append("before window accepts only AC replacement or cancellation")

    def visit(name, seen):
        if name in seen:
            errors.append("cyclic prerequisites " + name)
            return
        for dep in rules.get(name, {}).get("requires", []):
            visit(dep, seen | {name})

    for name in rules:
        visit(name, set())
    if not any(a["time"] == "main" for a in rules.values()):
        errors.append("no executable main action")
    for key, value in c.get("resistance", {}).items():
        if value != "immune":
            integer(value, 0)
    require(c.get("enclosed_armour", True) is True, "enclosed_armour is true or absent")
    require(c.get("power_field_parry", True) is True, "power_field_parry is true or absent")
    half_damage = c.get("half_damage", [])
    require(isinstance(half_damage, list) and all(kind in RESIST_ENERGIES for kind in half_damage)
            and len(half_damage) == len(set(half_damage)), "invalid half-damage energy types")
    for k in ("repeat", "dodge", "touch", "sr", "reactions", "prepared_limit"):
        if k in c:
            integer(c[k], 0)
    if sum(bool(a.get("prepared")) for a in rules.values()) > c.get("prepared_limit", 999):
        errors.append("prepared capacity exceeded")
    if not isinstance(c.get("saves", {}), dict):
        errors.append("invalid saves")
    else:
        for v in c.get("saves", {}).values():
            integer(v)
    if c.get("level", 0) > 20:
        for name, a in rules.items():
            if any(e.get("offsets") == "iterative" for e in a["effects"]):
                errors.append(name + " needs explicit epic slots")
    if c.get("survival_pool") and c["survival_pool"] not in pools:
        errors.append("missing survival pool")
    report.pop("monk_progression", None)
    if isinstance(c.get("classes"), dict) and "monk" in c["classes"] and not errors:
        try:
            report["monk_progression"] = qualification.monk_progression(c["classes"]["monk"], rules)
        except ValueError as exc:
            errors.append(str(exc))
    if "policy" not in c:
        c["policy"] = list(rules)
    report.update(
        rules=rules,
        ready=not errors,
        coverage=(
            "scoped"
            if report.get("spell_sources")
            or report.get("training_unverified")
            or c.get("omitted")
            or c.get("unparsed")
            or c.get("scope")
            else "declared"
        ),
    )
    return report


def knowledge(card, form, critical_immune, sovereignty):
    """What inspect_resistance reveals about a target; also prior familiarity."""
    return dict(
        resistance=deepcopy(card.get("resistance", {})),
        immunities=list(card.get("effect_immunities", [])),
        sr=card.get("sr", 0),
        critical=bool(critical_immune or form.get("critical_immune")),
        sovereignty=bool(sovereignty),
    )


def operational_field_modifiers(mods, balances):
    """Keep a field's linked modifiers only while its carried pool is live."""
    disabled = {m["group"] for m in mods
                if m["stat"] == "force_field" and balances.get(m["group"]) == 0}
    return [m for m in mods if m["group"] not in disabled] if disabled else mods


def initial_modifiers(rules):
    """Collect modifiers supplied by initial rules in source order."""
    return [
        dict(
            stat=e["stat"],
            value=e["value"],
            group=e.get("group", e["stat"]),
            until=e["until"],
            expiry=e.get("turns", 1),
            **({"dr_bypass": e["dr_bypass"]} if "dr_bypass" in e else {}),
        )
        for rule in rules.values()
        if rule["time"] == "initial"
        for e in rule["effects"]
    ]


def restore_field_modifiers(report, unit):
    """Rebuild the opening's force fields from the handoff's manual balances."""
    initial = initial_modifiers(report["rules"])
    groups = {m["group"] for m in initial if m["stat"] == "force_field"}
    if groups:
        active = operational_field_modifiers(initial, unit["left"])
        unit["mods"] = [m for m in unit["mods"] if m["group"] not in groups]
        unit["mods"].extend(m for m in active if m["group"] in groups)


def unit(report):
    require(report["ready"], "unresolved sheet " + str(report["errors"]))
    c = report["card"]
    base = f.Defender(
        c["name"],
        ac=c["ac"],
        hp=c["hp"],
        max_hp=c["max_hp"],
        dr=c["dr"],
        defense_value=c["defense"],
        **c.get("traits", {}),
    )
    reflexes = next(
        (
            row["sha256"]
            for row in report.get("feat_checks", [])
            if row["name"].casefold() == "combat reflexes" and row["status"] == "pass"
        ),
        None,
    )
    mods = initial_modifiers(report["rules"])
    balances = {k: v.get("current", v["max"]) for k, v in c.get("pools", {}).items()}
    mods = operational_field_modifiers(mods, balances)
    for m in mods:
        check_ability_mod(c, m["stat"])
    dexterity = c.get("attributes", {}).get("dex", 10)
    if ability_rows(mods, "dex"):
        dexterity = effective_score(c, mods, "dex")
    opportunity_max = 1 + max(0, (dexterity - 10) // 2) if reflexes else 1
    unit = dict(
        form=c.get("initial_form"),
        fatigue=0,
        committed=False,
        native=asdict(base),
        left=balances,
        spent=[],
        cool={},
        mods=mods,
        swift_debt=False,
        reactions=c.get("reactions", 1),
        opportunity_max=opportunity_max,
        opportunity_left=opportunity_max,
        opportunity_source=reflexes,
        parries=0,
        statuses=[],
        observed=[],
        conceded=False,
        turns=0,
    )
    # An initial Constitution modifier moves HP before the encounter opens,
    # an initial Toughness change DR.
    sync_con_hp(c, unit, base)
    sync_tb_dr(c, unit, base)
    unit["native"] = asdict(base)
    return unit


def initiative(report, unit):
    """The card's fused initiative plus an initial Dexterity change (D35E
    entity.js:3051: init.total += modDiffs.dex) and initial "initiative"
    modifiers (consolidated by bonus type, mod_total)."""
    return (report["card"]["initiative"] + ability_delta(report["card"], unit["mods"], "dex")
            + mod_total([m for m in unit["mods"] if m["stat"] == "initiative"]))


def start(reports, seed=None):
    require(
        not any(r.get("fields") or r.get("spell_sources") for r in reports),
        "use roster for spatial spell effects",
    )
    require(len(reports) == 2, "duel requires two sheets")
    names = [x["card"]["name"] for x in reports]
    require(len(set(names)) == 2, "duplicate participant")
    seed = secrets.randbits(53) if seed is None else seed
    units = [unit(x) for x in reports]
    bonus = [initiative(x, u) for x, u in zip(reports, units)]
    rng = random.Random(f"{seed}/initiative")
    rolls = [rng.randint(1, 20) for _ in reports]
    order = sorted(
        range(2),
        key=lambda i: (
            rolls[i] + bonus[i],
            bonus[i],
            rng.random(),
        ),
        reverse=True,
    )
    return dict(
        seed=seed,
        index=0,
        initiative=rolls,
        order=order,
        units=units,
        sheets=deepcopy(reports),
        score=[0, 0],
        winner=None,
    )


def roll(x):
    return x if isinstance(x, int) else f.roll_dice_expr(x)[0]


class Turn:
    """One own turn. State is JSON-safe at every turn boundary."""

    def __init__(self, state, goal=0):
        self.s = state
        self.goal = goal
        self.i = state["order"][state["index"] % len(state["order"])]
        self.u = state["units"]
        self.c = [x["card"] for x in state["sheets"]]
        self.rules = [with_break_free(x["rules"], u) for x, u in zip(state["sheets"], self.u)]
        self.d = [f.Defender(**x["native"]) for x in self.u]
        self.events = []
        self.dice = []
        # TEMP_HP: the points each unit's temporary hit points absorbed this
        # step, for the measures of damage dealt that compare hit points.
        self.soaked = [0] * len(self.u)
        # WARP_INSTABILITY: hit points at the start of this step.
        self.hp_start = [d.hp for d in self.d]
        self.depth = 0
        self.swift = False
        self.lock = False
        self.pending_recovery = False
        self.window = {}
        self.rng = random.Random(f"{state['seed']}/ability/{state['index']}")

    def die(self, n):
        x = self.rng.randint(1, n)
        self.dice.append([n, x])
        return x

    def mod(self, i, k):
        total = mod_total([m for m in self.u[i]["mods"] if m["stat"] == k])
        if k in ("accuracy", "check.str", "check.dex"):
            total += self.c[i].get("armor_nonproficiency", 0)
        if k in ("accuracy", "fort", "ref", "will", "skill.*", "check.*"):
            if any(m["stat"] == "frightened_source" and not m["group"].startswith("40k.shock")
                   for m in self.u[i]["mods"]):
                total -= 2
        return total

    def best_mod(self, i, stat):
        """One equipment benefit at its highest active value."""
        return max((m["value"] for m in self.u[i]["mods"] if m["stat"] == stat), default=0)

    def sr(self, j):
        """j's spell resistance (SR_MOD): the highest of its card's and its
        positive "sr" modifiers, less its negative ones, never below 0."""
        values = [m["value"] for m in self.u[j]["mods"] if m["stat"] == "sr"]
        best = max([self.c[j].get("sr", 0)] + [v for v in values if v > 0])
        return max(0, best + sum(v for v in values if v < 0))

    def temp_hp(self, j):
        """j's temporary hit points (TEMP_HP): its highest pool."""
        return max([0] + [m["value"] for m in self.u[j]["mods"] if m["stat"] == "temp_hp"])

    def absorb(self, j, amount):
        """Lethal damage to j less what its temporary hit points take
        (TEMP_HP): up to its highest "temp_hp" pool, taken off every pool, a
        spent pool removed. Records the points absorbed as an event and in
        self.soaked; a casting under way counts them as damage dealt to its
        caster."""
        pools = [m for m in self.u[j]["mods"] if m["stat"] == "temp_hp"]
        absorbed = max(0, min([amount, self.temp_hp(j)]))
        for m in pools:
            m["value"] = max(0, m["value"] - absorbed)
        if absorbed:
            self.soaked[j] += absorbed
            self.u[j]["mods"] = [m for m in self.u[j]["mods"] if m["stat"] != "temp_hp" or m["value"] > 0]
            self.events.append(dict(actor=j, temp_hp_absorbed=absorbed))
            if "casting" in self.u[j]:
                self.u[j]["casting"]["hp"] += absorbed
        return amount - absorbed

    def resistance(self, j, kind):
        """j's resistance to one damage kind, plus its sourced half-damage rule."""
        card = self.c[j].get("resistance", {}).get(kind, 0)
        if card == "immune" or kind not in RESIST_ENERGIES:
            return card
        flat = max([card] + [m["value"] for m in self.u[j]["mods"] if m["stat"] == "resist." + kind])
        return {"flat": flat, "half": True} if kind in self.c[j].get("half_damage", ()) else flat

    def typed(self, j, kind, raw, resistance):
        """Typed damage to j after its resistance: doubled for a kind the
        card is VULNERABLE to, and noted when it stops j's regeneration
        (REGENERATION_BYPASS)."""
        applied = f.typed_damage(raw, resistance)
        if kind in self.c[j].get("vulnerable", ()):
            applied *= 2
        if applied > 0 and kind in self.c[j].get("regeneration_bypass", ()):
            kinds = self.u[j].setdefault("hurt_kinds", [])
            if kind not in kinds:
                kinds.append(kind)
        return applied

    def focus_hit_soak(self, i, j, value, effect):
        """Keep AP separate from the target's non-armour DR on a Focus hit."""
        hit = effect["ffg_hit"]
        standing = self.dr(j)
        pen = hit["pen"] + (self.u[j].get("fatigue", 0) if hit.get("fatigue_pen") else 0)
        event = dict(actor=i, target=j, focus_hit=value, pen=pen, kind=effect["kind"])
        armour = self.c[j].get("armour")
        ap = reference = 0
        if hit["location"] == "head":
            event["location"] = "head"
        if armour is None:
            event.update({"armour_unresolved": True} if standing else {"points": 0})
        else:
            points = armour["points"]
            face = lookup = None
            if isinstance(points, dict):
                if hit["location"] == "body" or (hit["location"] == "rolled" and hit.get("ignore_armour") == "all"):
                    points = points["body"]
                elif hit["location"] == "head":
                    lookup = 1
                else:
                    face = lookup = self.die(100)
            location, ap, reference = f.location_armour(
                points, armour.get("table"), lookup, pen, False, bool(armour.get("primitive")))
            mode = hit.get("ignore_armour")
            if mode == "all" or (mode == "mundane" and not armour.get("warp_warded")):
                event["armour_bypassed"] = True
                ap = 0
            loss = self.mod(j, "ap_loss." + (location or "body"))
            if loss:
                ap = max(0, ap - loss)
            event["points"] = ap
            if face is not None:
                event.update(location=location, location_d100=face)
            elif hit["location"] == "body":
                event["location"] = "body"
        self.hit_location = event.get("location")
        other = max(0, standing - reference)
        daemonic = self.c[j].get("daemonic_toughness")
        if hit.get("psychic") and daemonic is not None:
            bypass = min(daemonic["bonus"], other)
            other -= bypass
            event["daemonic_toughness_bypassed"] = bypass
        if "felling" in hit:
            event["felling"] = hit["felling"]
            trait = self.c[j].get("unnatural_toughness")
            if trait is None:
                event["felling_unresolved"] = True
            else:
                reduction = min(hit["felling"], trait["bonus"], other)
                other -= reduction
                event["unnatural_toughness_reduced"] = reduction
        event["dr"] = other + ap
        self.events.append(event)
        return event["dr"]

    def telekinetic_knockback(self, i, j, spec):
        raise ValueError("telekinetic knockback requires the spatial roster")

    def spell_mod(self, i, e, stat):
        """Caster i's spellcasting modifiers (SPELL_STATS) that apply to
        effect e: the plain stat and each of the effect's spell tags."""
        if "spell" not in e:
            return 0
        return self.mod(i, stat) + sum(self.mod(i, f"{stat}.{t}") for t in e["spell"])

    def dr_parts(self, j, props=()):
        """j's damage reduction against a strike with DR properties props:
        the card's plus its active "dr" modifiers (DR_MOD), less each entry
        the properties overcome (DR_BYPASS). Returns (DR, overcome entries)."""
        card, overcome = self.d[j].dr, []
        label = self.c[j].get("dr_bypass")
        if label is not None and card and dr_overcome(label, props):
            overcome.append(dict(dr=card, bypass=label))
            card = 0
        rows = []
        for m in self.u[j]["mods"]:
            if m["stat"] != "dr":
                continue
            if "dr_bypass" in m and m["value"] and dr_overcome(m["dr_bypass"], props):
                overcome.append(dict(dr=m["value"], bypass=m["dr_bypass"]))
                continue
            rows.append(m)
        return card + mod_total(rows), overcome

    def dr(self, j):
        """j's damage reduction against a strike with no DR properties."""
        return self.dr_parts(j)[0]

    def skill_mod(self, i, name):
        """Active modifiers to one skill: its own and every skill's (MODS)."""
        return self.mod(i, "skill." + name) + self.mod(i, "skill.*")

    def check_mod(self, i, ability):
        """Active modifiers to one ability check: its own and every check's."""
        return self.mod(i, "check." + ability) + self.mod(i, "check.*")

    def ability(self, i, k):
        """The change in i's ability modifier k (ability_delta)."""
        return ability_delta(self.c[i], self.u[i]["mods"], k)

    def ability_attack(self, i, e):
        """The attack roll's ability delta: the profile's recorded attack
        ability (D35E item.ability.attack, module/item/entity.js:2445-2450),
        else Strength in melee and Dexterity at range (SRD Attack Bonus)."""
        terms = e.get("ability_terms")
        k = terms.get("attack") if terms is not None else ("dex" if e.get("ranged") else "str")
        return self.ability(i, k) if k else 0

    def ability_damage(self, i, e):
        """The damage bonus's ability delta under the profile's recorded
        damage ability and multiplier (module/item/entity.js:2616-2619).
        A profile without them is refused while Strength is modified."""
        terms = e.get("ability_terms")
        k = terms.get("damage") if terms is not None else "str"
        if not k or not ability_rows(self.u[i]["mods"], k):
            return 0
        require(terms is not None, "missing damage ability")
        base, now = score_modifiers(self.c[i], self.u[i]["mods"], k)
        return ability_damage(now, terms["halves"]) - ability_damage(base, terms["halves"])

    def sync_scores(self, i):
        sync_con_hp(self.c[i], self.u[i], self.d[i])
        sync_tb_dr(self.c[i], self.u[i], self.d[i])
        self.constitution_zero(i)

    def constitution_zero(self, i):
        """ABILITY_ZERO: Constitution 0 kills."""
        if self.d[i].hp > 0 and "con" in zero_scores(self.c[i], self.u[i]["mods"]):
            self.d[i].hp = 0
            self.events.append(dict(actor=i, ability_zero="con", dead=True))

    def ability_loss(self, i, j, e, value):
        """ABILITY_DAMAGE: j loses ``value`` points of one score (at most the
        score left), or heals them (ability_heal)."""
        u = self.u[j]
        if e["op"] == "ability_damage":
            k = e["ability"]
            check_ability_mod(self.c[j], k)
            require(value >= 0, "negative ability damage")
            lost = min(value, max(0, effective_score(self.c[j], u["mods"], k)))
            group = loss_group(k, e.get("drain", False))
            if lost:
                record = next((m for m in u["mods"] if m["group"] == group), None)
                if record is None:
                    expiry = mod_expiry(u["turns"], 1, "encounter", j == self.i)
                    u["mods"].append(dict(stat=k, value=-lost, group=group, until="encounter",
                                          expiry=expiry))
                else:
                    record["value"] -= lost
            now = effective_score(self.c[j], u["mods"], k)
            event = dict(actor=i, target=j, effect="ability_damage", stat=k, value=lost, score=now)
            if e.get("drain"):
                event["drain"] = True
            # Constitution moves hit points before the event, which shows them.
            hp = self.d[j].hp
            sync_con_hp(self.c[j], u, self.d[j])
            sync_tb_dr(self.c[j], u, self.d[j])
            if self.d[j].hp != hp:
                event["hp"] = self.d[j].hp
            self.events.append(event)
            if lost and now <= 0 and k != "con":
                # ABILITY_ZERO: helpless (Constitution 0 is constitution_zero's).
                self.events.append(dict(actor=j, ability_zero=k, helpless=True))
            self.constitution_zero(j)
            return
        left = value if "value" in e else None
        require(left is None or left >= 0, "negative ability healing")
        healed = 0
        names = ABILITIES if e["ability"] == "all" else (e["ability"],)
        for k in names:
            for group in [loss_group(k, False)] + ([loss_group(k, True)] if e.get("drain") else []):
                record = next((m for m in u["mods"] if m["group"] == group), None)
                if record is None or left == 0:
                    continue
                take = -record["value"] if left is None else min(left, -record["value"])
                record["value"] += take
                healed += take
                if left is not None:
                    left -= take
                if record["value"] == 0:
                    u["mods"] = [m for m in u["mods"] if m is not record]
        self.events.append(dict(actor=i, target=j, effect="ability_heal", stat=e["ability"],
                                value=healed))
        self.sync_scores(j)

    def characteristic_damage(self, i, e):
        """The Strength Bonus delta a WFRP profile's damage takes
        (characteristic_bonus_delta). A profile that does not say whether
        it adds the Strength Bonus is refused while Strength is modified."""
        mods = self.u[i]["mods"]
        if not any(m["stat"] in ("char.s", "char.sb") for m in mods):
            return 0
        require("sb_damage" in e, "missing damage characteristic")
        # DAMAGE_SCALE: a card whose damage is on a scale (40K: x2, the
        # translator's DAMAGE_SCALE) moves by the bonus change on that scale.
        scale = self.c[i].get("damage_scale", 1)
        return characteristic_bonus_delta(self.c[i], mods, "s") * scale if e["sb_damage"] else 0

    def disabled(self, i):
        """No actions while helpless, stunned, or dazed."""
        return self.evasion_blocked(i) or self.mod(i, "dazed") > 0

    def evasion_blocked(self, i):
        return self.helpless(i) or self.mod(i, "ffg_stunned") > 0

    def helpless(self, i, *, ignoring_snare=False):
        """Turn suppression that also takes the defenses (evasion)."""
        return (self.d[i].incapacitated or self.mod(i, "skip") > 0
                or self.d[i].nonlethal_condition() == "unconscious"
                or bool(zero_scores(self.c[i], self.u[i]["mods"]))
                or (not ignoring_snare and "snare" in self.u[i]))

    def learned_against(self, i, j, dream):
        return dream.get("engaged") and dream.get("learned")

    def other(self, i):
        return 1 - i

    def enemies(self, i):
        """The pair engine's one foe (roster.Turn.enemies lists every one)."""
        return [1 - i]

    def struck(self, i, j, event, effect):
        """Hook after a strike resolves. The pair engine has no sensing."""

    def rerolls_misses(self, i, j):
        """REROLL_MISSES: whether i re-rolls a missed melee attack on j."""
        if self.mod(i, "reroll_misses") > 0:
            return True
        return (self.mod(i, "reroll_misses_faster") > 0
                and self.mod(j, "reroll_misses_faster") <= 0
                and self.c[i]["initiative"] >= self.c[j]["initiative"])

    def declares_unaware(self, observer, attacker):
        """The pair engine has no directional perception declaration."""
        return False

    def concealment(self, i, j):
        """The pair engine has no sight: only j's concealment modifiers."""
        return mod_concealment(self.u[j]["mods"])

    def force_field_miss(self, i, j, *, ranged=False):
        """Roll for the active field after other miss checks. A low roll
        can stop the current strike and shut the field down on the same hit."""
        mods = self.u[j]["mods"]
        field = next((m for m in mods if m["stat"] == "force_field"), None)
        if field is None:
            return False
        group = field["group"]
        min_range = next((m["value"] for m in mods
                          if m["stat"] == "field_ranged_only" and m["group"] == group), None)
        if min_range is not None and (not ranged or self.pair_distance(i, j) < min_range):
            return False
        protection = field["value"]
        overload = next((m["value"] for m in mods
                         if m["stat"] == "field_overload" and m["group"] == group), 0)
        roll = f.roll_die(100)
        stopped = roll <= protection
        overloaded = roll <= overload
        if overloaded:
            self.u[j]["mods"] = [m for m in mods if m["group"] != group]
            if group in self.u[j]["left"]:
                self.u[j]["left"][group] = 0
        self.events.append(dict(actor=i, target=j, force_field=group, protection=protection,
                                overload=overload, roll=roll, stopped=stopped, overloaded=overloaded))
        return stopped

    def distance(self, i):
        return self.s.get("distance_ft", 0)

    def pair_distance(self, i, j):
        return self.distance(i)

    def target_engaged_in_melee(self, i, j):
        return False

    def present(self, i):
        return True

    def owns_pool(self, i, key):
        return True

    def prepare_action(self, plan):
        return False

    def opposing_windows(self, i):
        self.fire(self.other(i), "opponent_end")

    def done(self):
        for i in range(2):
            if (
                self.d[i].hp <= 0
                or self.d[i].nonlethal_condition() == "unconscious"
                or self.u[i]["conceded"]
                or self.goal
                and self.s["score"][1 - i] >= self.goal
            ):
                self.s["winner"] = 1 - i
                return True
        return False

    def expire(self, i, at):
        u = self.u[i]
        keep = expiry_mask(at, u["turns"], u["mods"])
        for m, kept in zip(u["mods"], keep):
            if m["stat"] == "sovereignty" and not kept:
                u["fatigue"] += 3
        u["mods"] = [m for m, kept in zip(u["mods"], keep) if kept]
        self.sync_scores(i)

    def form(self, i):
        return self.c[i].get("forms", {}).get(self.u[i].get("form"), {})

    def change(self, i, name, reason):
        u = self.u[i]
        if u.get("form") == name:
            return
        self.events.append(dict(actor=i, previous=u.get("form"), transition=name, reason=reason))
        u["form"] = name

    def lost(self, i, status):
        if status in self.form(i).get("lost", {}):
            self.change(i, self.form(i)["lost"][status], status)

    def adaptive(self, i):
        mode = self.s.get("adaptive", False)
        return mode is True or isinstance(mode, list) and i in mode

    def reject(self, reason):
        self.rejection = reason
        return False

    def profile_offsets(self, i, e):
        offsets = e.get("offsets", [0])
        if offsets == "iterative":
            offsets = [0] * e.get("extra_slots", 0) + [
                b - self.c[i]["bab"]
                for b in f.bab_iteratives(self.c[i]["bab"], haste=self.mod(i, "extra") > 0)
            ]
        if e.get("_spent_slot"):
            offsets = offsets[1:]
        return offsets

    def power_blocker(self, i, rule):
        """Preview direct melee slots without spending dice, pools or declarations."""
        amount = self.u[i].get("power_attack", 0)
        if not amount:
            return
        remaining = self.u[i]["left"].copy()
        cursor = 0
        for index, effect in enumerate(rule.get("effects", []), 1):
            if effect["op"] != "profile" or effect.get("ranged"):
                continue
            if effect.get("requires_limb") in self.d[i].crippled:
                continue
            count = len(self.profile_offsets(i, effect))
            paid = effect.get("paid_slot")
            if paid and remaining.get(paid, 0):
                remaining[paid] -= 1
                count += 1
            if effect.get("power_category") not in POWER_FACTORS:
                for slot in range(cursor, cursor + count):
                    if isinstance(amount, list) and (slot >= len(amount) or not amount[slot]):
                        continue
                    return f"Power Attack needs an explicit melee category (effect {index}, swing {slot + 1})"
            cursor += count

    def selected_purge_group(self, i, name):
        selection = getattr(self, "purge_selection", None)
        return selection[2] if selection and selection[:2] == (i, name) else None

    def eligible(self, i, name):
        u = self.u[i]
        a = self.rules[i][name]
        w = a["time"]
        if name in u.get("wrecked", []) or a.get("uses_weapon") in u.get("wrecked", []):
            # POWER_FIELD: a parry with a power weapon destroyed it.
            return self.reject("weapon destroyed")
        if a.get("full_round") and self.mod(i, "pinned") > 0:
            # PINNED: "A Pinned character may only take Half Actions."
            return self.reject("pinned: half actions only")
        if a.get("full_round") and self.mod(i, "half_actions") > 0:
            # 40K CRITICAL DAMAGE: "may only take Half Actions".
            return self.reject("critical injury: half actions only")
        if a.get("full_round") and u.get("phased"):
            # PHASE: turning solid spent a Half Action.
            return self.reject("phasing: half actions only")
        if self.c[i].get("incorporeal") and self.other(i) is not None and any(
                e.get("op") == "profile" and self.passes_through(i, self.other(i), e) == "insubstantial attacker"
                for e in a["effects"]):
            return self.reject("insubstantial: cannot harm the solid")
        if self.mod(i, "blinded") > 0 and any(e.get("op") == "profile" and e.get("ranged")
                                               for e in a["effects"]):
            # Blind: "automatically fails all Ballistic Skill Tests"
            # (DEATHWATCH core p. 260).
            return self.reject("blinded: no ranged attacks")
        if self.mod(i, "weapon_dropped") > 0 and any(
                e.get("requires_limb") == "Arm/Weapon Hand" for e in a["effects"]):
            return self.reject("weapon dropped")
        blocker = self.power_blocker(i, a)
        if blocker:
            return self.reject(blocker)
        if w == "targeted" and not self.window.get("reflect_tag"):
            return self.reject("no qualifying targeted effect")
        if a.get("deflect") and not (
            self.window.get("deflectable")
            and self.window.get("ranged")
            and self.form(i).get("free_hand", self.c[i].get("free_hand", False))
            and not u.get("holding")
            and "held_by" not in u
            and "Arm/Weapon Hand" not in self.d[i].crippled
        ):
            return self.reject("requires ordinary projectile, awareness and free hand")
        if a.get("stance_change") and not (self.adaptive(i) or self.window.get("manual")):
            return self.reject("fixed stance policy")
        if a.get("stance_change") and self.lock:
            return self.reject("recovery lock")
        if a.get("holding") and u.get("holding", {}).get("target") != self.other(i):
            return self.reject("holding target")
        if a.get("held") and not self.escapable(i):
            return self.reject("not held")
        if a.get("requires_free") and (grappled(u) or "holding" in u):
            return self.reject("grapple restriction")
        if a.get("stride") and not getattr(self, "paying_stride", False):
            return self.reject("movement declaration required")
        if a.get("ranged_trigger") and not self.window.get("ranged"):
            return self.reject("not ranged")
        if a.get("melee_trigger") and (
            not self.window.get("melee_contact")
            or (a["melee_trigger"] is True and self.distance(i) > 5)
        ):
            return self.reject("no eligible melee attack")
        if a.get("weapon_counter"):
            if self.window.get("loses_dodge"):
                return self.reject("Dexterity to AC denied")
            if (
                "disarmed" in u.get("statuses", [])
                or "Arm/Weapon Hand" in self.d[i].crippled
            ):
                return self.reject("melee weapon unavailable")
        if self.window.get("loses_dodge") and any(e["op"] == "dodge_ac" for e in a["effects"]):
            return self.reject("dodge bonus unavailable")
        if a.get("will_only") and self.window.get("save_type") != "will":
            return self.reject("not Will")
        if "save_only" in a and self.window.get("save_type") != a["save_only"]:
            return self.reject("wrong save type")
        purge_group = self.selected_purge_group(i, name)
        if any(
            e["op"] == "purge" and not any(
                m["group"] in ([purge_group] if purge_group is not None else e["groups"])
                for m in u["mods"]
            )
            for e in a["effects"]
        ):
            return self.reject("no qualifying condition")
        if self.d[i].nonlethal_condition() == "unconscious":
            return self.reject("unconscious from nonlethal damage")
        if (self.disabled(i) and not (w in ("save", "pre_save") and a.get("free"))) or self.done():
            if self.d[i].incapacitated:
                return self.reject("critical turn suppression")
            if self.mod(i, "skip") or self.mod(i, "dazed") or self.mod(i, "ffg_stunned"):
                return self.reject("turn suppressed by active effect")
            return self.reject("encounter ended")
        if any(e.get("from_pool") and not u["left"][e["from_pool"]] for e in a["effects"]):
            return self.reject("empty effect pool")
        if any(e.get("fate_recovery") for e in a["effects"]):
            if self.fate_left(i) <= 0:
                return self.reject("no Fate point available")
            if type(self.c[i].get("attributes", {}).get("con")) is not int:
                return self.reject("missing Constitution for Fate recovery")
        if any("max_range" in e and self.distance(i) > e["max_range"] for e in a["effects"]):
            return self.reject("range")
        if "forms" in a and u.get("form") not in a["forms"]:
            return self.reject("wrong form")
        if a.get("unless_effect") and any(m["group"] == a["unless_effect"] for m in u["mods"]):
            return self.reject("effect already active")
        if (
            w in ("before", "hurt", "miss", "save", "pre_save", "targeted")
            and self.mod(i, "silence_reactions")
            and not a.get("free")
        ):
            return self.reject("reactions silenced")
        statuses = u.get("statuses", [])
        if ("needs_status" in a and a["needs_status"] not in statuses) or a.get(
            "blocked_status"
        ) in statuses:
            return self.reject("status")
        if "opening" in a:
            o = a["opening"]
            status = o["status"]
            j = self.other(i)
            # Owner ruling 7 December 2026: eligibility uses only what the
            # actor can see. The opponent's sheet contests are not read here.
            if (
                getattr(self, "round", 1 + self.s["index"] // len(self.u)) - 1 < o["after_rounds"]
                or name in u.get("observed", [])
                or status in self.form(j).get("protected", [])
                or status in self.u[j].get("statuses", [])
                or self.disabled(j)
            ):
                return self.reject("opening unavailable")
        if any(e.get("requires_limb") in self.d[i].crippled for e in a["effects"]):
            return self.reject("impaired limb")
        blocker = availability_blocker(name, a, u, self.c[i])
        if blocker:
            return self.reject(blocker)
        if a.get("requires_effect") == "dream" and u.get("dream", {}).get("active"):
            pass
        elif a.get("requires_effect") and not any(
            m["group"] == a["requires_effect"] for m in u["mods"]
        ):
            return self.reject("required effect absent")
        if (
            self.lock
            and i == self.i
            and (
                a.get("prepared") or w in ("save", "hurt", "miss", "before", "pre_save", "targeted")
            )
        ):
            return self.reject("recovery lock")
        if any(e.get("group", "").startswith("haste.") for e in a["effects"]) and any(
            m["group"].startswith("haste.") for m in u["mods"]
        ):
            return self.reject("haste active")
        if (
            w == "before"
            and self.window.get("ranged")
            and any(e["op"] == "guard" for e in a["effects"])
        ):
            return self.reject("ranged guard restriction")
        if (
            a.get("manual")
            and not self.window.get("manual")
            and not (self.adaptive(i) and a.get("adaptive_use"))
        ):
            return self.reject("manual only")
        if any(e["op"] == "dream_call" for e in a["effects"]):
            dream = u.get("dream", {})
            if dream.get("active") or dream.get("used", 0) >= 3:
                return self.reject("dream limit")
        if (
            w in ("before", "miss", "hurt")
            and self.u[self.other(i)].get("dream", {}).get("engaged")
            and not a.get("free")
        ):
            return self.reject("engaged")
        blocker = action_window_blocker(w, bool(a.get("free")), i == self.i, bool(self.swift),
                                        bool(u["swift_debt"]), u["reactions"])
        if blocker == "swift unavailable":
            return self.reject(blocker)
        if (
            w == "swift"
            and a.get("lock_prepared")
            and not any(
                r["time"] == "main" and not r.get("prepared") and self.eligible(i, n)
                for n, r in self.rules[i].items()
            )
        ):
            return self.reject("no recovery follow-up")
        if blocker:
            return self.reject(blocker)
        hp_limit = a.get("max_current_hp")
        if (
            self.adaptive(i)
            and hp_limit is not None
            and any(e["op"] == "heal" for e in a["effects"])
        ):
            hp_limit = max(hp_limit, self.d[i].max_hp // 4)
        if hp_limit is not None and self.d[i].hp > hp_limit:
            return self.reject("health threshold")
        when = a.get("when")
        if when == "critical_hp" and self.d[i].hp * 4 > self.d[i].max_hp:
            return self.reject("above critical health")
        if when == "first_turn" and u["turns"] != 1:
            return self.reject("opening turn passed")
        if when == "injured" and self.d[i].hp >= self.d[i].max_hp:
            return self.reject("uninjured")
        if when == "spent" and not u["spent"]:
            return self.reject("nothing spent")
        if when == "would_hit" and not self.window.get("would_hit"):
            return self.reject("no incoming hit")
        if (not self.window.get("manual") and a["effects"]
                and all(e["op"] == "ability_heal" for e in a["effects"])
                and not any(heals_loss(e, u["mods"]) for e in a["effects"]
                            if e.get("target", "self") == "self")):
            # A rule that only heals ability damage, left to the fighter's
            # own choice (an adaptive use), waits for damage it can heal.
            return self.reject("no ability damage to heal")
        return True

    def begin_effects(self, i, name):
        return True

    def weapon_boon_rider(self, i, rule, effect):
        return None

    def weapon_boon_contact(self, i, j, effect):
        return False

    def weapon_boon_maximum(self, j, event):
        pass

    def start_effects(self, i):
        pass

    def before_action(self, i, w, name):
        return True

    def round_start(self):
        return self.s["index"] % len(self.u) == 0

    def casting_lost(self, i, reason):
        casting = self.u[i].pop("casting")
        self.events.append(dict(actor=i, casting_lost=casting["rule"], reason=reason))

    def concentrate(self, i, chosen):
        """The main action of a caster in the middle of a multi-second
        casting (validate_seconds). Returns True when the main action is
        spent, or the rule name to fire when the casting completes; None
        when another declared action aborted it."""
        u = self.u[i]
        casting = u["casting"]
        name = casting["rule"]
        if chosen is not None and chosen != name:
            self.casting_lost(i, "aborted")
            return None
        distracted = casting.pop("distracted", False) or self.d[i].hp < casting["hp"]
        spec = self.rules[i][name]
        if "cast_concentration" in spec:
            damage = casting["hp"] - self.d[i].hp
            if damage > 0:
                check = spec["cast_concentration"]
                dc = 10 + damage + check["spell_level"]
                skill_mod = self.skill_mod(i, "concentration")
                total = self.die(20) + check["bonus"] + skill_mod
                event = dict(actor=i, concentration=total, dc=dc, interrupted=name)
                self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
                if total < dc:
                    for pool, n in spec.get("cost", {}).items():
                        u["left"][pool] -= n
                    self.casting_lost(i, "concentration")
                    return True
        elif distracted and not spec.get("ready_time"):
            attrs = self.c[i].get("native_attributes", {})
            will = attrs.get("will", attrs.get("iq"))
            require(type(will) is int, "concentration needs the caster's Will")
            target = will - CONCENTRATION_PENALTY
            rolls = [self.die(6) for _ in range(3)]
            kept, _ = gurps_success(sum(rolls), target)
            self.events.append(dict(actor=i, concentration_roll=name, will=target, rolls=rolls,
                                    kept=kept))
            if not kept:
                self.casting_lost(i, "concentration")
                return True
        casting.update(left=casting["left"] - 1, hp=self.d[i].hp, turn=u["turns"])
        if casting["left"] > 0:
            self.events.append(dict(actor=i, concentrating=name, left=casting["left"]))
            return True
        del u["casting"]
        previous = self.window.get("manual", None)
        self.window["manual"] = True
        ready = self.eligible(i, name)
        if previous is None:
            self.window.pop("manual", None)
        else:
            self.window["manual"] = previous
        if not ready:
            self.events.append(dict(actor=i, casting_lost=name, reason=self.rejection))
            return True
        return name

    def fire(self, i, w, chosen=None):
        completing = None
        if w == "main" and i == self.i and "casting" in self.u[i]:
            outcome = self.concentrate(i, chosen)
            if outcome is True:
                return True
            if outcome is not None:
                chosen = completing = outcome
        policy = self.c[i].get("policy", list(self.rules[i]))
        if BREAK_FREE in self.rules[i] and BREAK_FREE not in policy:
            policy = [*policy, BREAK_FREE]
        previous = self.window.get("manual", None)
        self.window["manual"] = chosen is not None
        entries = []
        for n in policy:
            if self.rules[i][n]["time"] != w:
                continue
            self.rejection = "unavailable"
            entries.append([n, None if self.eligible(i, n) else self.rejection])
        legal, rejected, error = window_choices(w, entries, chosen)
        choices = legal[:]
        reasons = {}
        if self.adaptive(i) and chosen is None:
            choices, reasons = tactics.select(self, i, w, choices)
        elif chosen is None and isinstance(self.s.get("tactics_revision"), list):
            # Per-fighter skill tiers (owner ruling, 7 December 2026): a
            # novice takes sheet order, and the trace says so.
            reasons = {n: "sheet order (novice tier)" for n in legal}
        if self.s.get("trace_choices") and (legal or rejected):
            self.events.append(
                dict(
                    decision=w,
                    actor=i,
                    legal=legal,
                    rejected=rejected,
                    reasons=reasons,
                    preferred=chosen if chosen is not None else next(iter(choices), None),
                )
            )
        if previous is None:
            self.window.pop("manual", None)
        else:
            self.window["manual"] = previous
        if chosen is not None:
            require(error is None, error)
            choices = [chosen]
        if w == "hurt" and chosen is None:
            primary, additional = hurt_split(
                [[n, bool(self.rules[i][n].get("additional"))] for n in choices])
            used = bool(primary and self.fire(i, w, primary))
            for n in additional:
                if self.eligible(i, n):
                    used = self.fire(i, w, n) or used
            return used
        if not choices:
            return False
        require(self.depth < 12, "cyclic reaction chain")
        name = choices[0]
        if not self.before_action(i, w, name):
            return False
        a = self.rules[i][name]
        u = self.u[i]
        if w == "main" and i == self.i and a.get("seconds", 1) > 1 and completing is None:
            u["casting"] = dict(rule=name, left=a["seconds"] - 1, hp=self.d[i].hp, turn=u["turns"])
            self.events.append(dict(actor=i, casting=name, seconds=a["seconds"],
                                    left=a["seconds"] - 1))
            return True
        purge_group = self.selected_purge_group(i, name)
        if purge_group is not None and not any(m["group"] == purge_group for m in u["mods"]):
            self.events.append(dict(actor=i, cancelled=name, reason="selected condition expired"))
            return False
        pending = getattr(self, "pending_expertise", None)
        if pending and i == self.i and w == "main" and name == pending[0]:
            _, u["expertise"], source = pending
            self.pending_expertise = None
            self.events.append(dict(actor=i, expertise_declaration=u["expertise"], source=source))
        if "opening" in a:
            o = a["opening"]
            status = o["status"]
            j = self.other(i)
            target = self.c[j].get("contests", {}).get(status)
            u.setdefault("observed", []).append(name)
            if target is None:
                # Nothing on the opponent answers this opening: the attempt
                # spends the once-per-bout check without a roll, and the
                # window chooses again.
                self.events.append(
                    dict(actor=i, opening=status, recognized=False, absent=True, slot_spent=False)
                )
                return self.fire(i, w)
            notice = self.die(20) + o["notice"]
            seen = notice >= o["dc"]
            event = dict(actor=i, opening=status, notice=notice, recognized=seen)
            self.events.append(event)
            if seen:
                read = self.die(20) + o["notice"]
                attention = self.die(20) + target["attention"]
                event.update(read=read, attention=attention)
                seen = read > attention
            event["slot_spent"] = seen
            if not seen:
                return self.fire(i, w)
            score = self.die(20) + o["contest"] + self.mod(i, "accuracy")
            defense = self.die(20) + target["defense"]
            event.update(score=score, defense=defense)
            pool = target.get("reroll_pool")
            if score > defense and pool and self.u[j]["left"][pool]:
                self.u[j]["left"][pool] -= 1
                defense = self.die(20) + target["defense"]
                event.update(replacement=defense, pool=pool)
            event["changed"] = score > defense
            if score > defense:
                self.u[j].setdefault("statuses", []).append(status)
                self.lost(j, status)
        if w == "swift" or (w in REACTION_WINDOWS and not a.get("free")):
            self.swift, u["swift_debt"], u["reactions"] = spend_window(
                w, bool(a.get("free")), i == self.i, bool(self.swift), bool(u["swift_debt"]),
                u["reactions"])
        commit_ability(name, a, u)
        recharge_after_use(i, name, a, u, self.events)
        if a.get("lock_prepared"):
            self.lock = True
        self.events.append(dict(actor=i, ability=name, time=w, cost=a.get("cost", {})))
        if not self.begin_effects(i, name):
            return True
        self.depth += 1
        # The rule whose effects run (POWER_FIELD names the weapon it wrecks).
        firing, self.firing = getattr(self, "firing", None), name
        for e in a["effects"]:
            if self.done() or self.disabled(i):
                break
            if "forms" in a and u.get("form") not in a["forms"]:
                break
            if purge_group is not None and e["op"] == "purge":
                e = dict(e, groups=[purge_group])
            if w == "main" and i == self.i and getattr(self, "charge_attack", None) == name:
                e = dict(e, accuracy=e["accuracy"] + 2 + self.mod(i, "charge_accuracy"), offsets=[0])
                if self.mod(i, "charge_damage") and isinstance(e.get("bonus", 0), int):
                    e["bonus"] = e.get("bonus", 0) + self.mod(i, "charge_damage")
            if e["op"] in ("summon", "weapon_boon"):
                # The record keeps the rule that fired: its spell level sets
                # the casting's Concentration DC and a dismissal names it.
                e = dict(e, _rule=name)
            if e["op"] == "profile":
                boon = self.weapon_boon_rider(i, a, e)
                if boon:
                    e = dict(e, _boon_rider=boon)
            self.effect(i, dict(e, _spent_slot=True) if "opening" in a else e)
        self.firing = firing
        if a.get("fatigue"):
            u["fatigue"] = u.get("fatigue", 0) + a["fatigue"]
        self.depth -= 1
        return True

    def release(self, i):
        hold = self.u[i].pop("holding", None)
        if hold:
            self.u[hold["target"]].pop("held_by", None)
            self.events.append(dict(released=hold["target"], actor=i))

    def relocate(self, i, j, effect):
        raise ValueError("relocation requires the spatial roster")

    def survive(self, j):
        pool = self.c[j].get("survival_pool")
        if pool and self.d[j].hp <= 0 and self.u[j]["left"][pool] > 0:
            self.u[j]["left"][pool] -= 1
            event = dict(actor=j, survival=pool, prevented_endpoint=self.d[j].hp)
            source = self.c[j].get("pools", {}).get(pool, {}).get("reset_source")
            if source:
                event["source"] = source
            self.events.append(event)
            self.d[j].hp = 1
        if self.d[j].hp <= 0:
            self.lethal_trigger(j)

    def lethal_trigger(self, j):
        available = [
            name
            for name, spec in self.c[j].get("lethal_triggers", {}).items()
            if self.u[j]["left"][spec["pool"]] > 0
        ]
        omissions = self.s.get("omitted_lethal_triggers", {}).get(self.c[j]["name"], {})
        require(
            isinstance(omissions, dict)
            and all(isinstance(reason, str) and reason.strip() for reason in omissions.values()),
            "invalid lethal trigger omission",
        )
        omitted = [name for name in available if name in omissions]
        for name in omitted:
            self.events.append(
                dict(
                    actor=j,
                    lethal_trigger_omitted=name,
                    reason=omissions[name],
                    source=self.c[j]["lethal_triggers"][name]["source"],
                )
            )
        available = [name for name in available if name not in omissions]
        require(
            not available,
            "lethal trigger requires spatial scene binding: " + ", ".join(available),
        )

    def warblade_bonus(self, i, feature):
        c = self.c[i]
        if feature not in c.get("warblade_features", []):
            return 0
        intelligence = max(0, (c["attributes"]["int"] - 10) // 2 + self.ability(i, "int"))
        if feature == "Battle Clarity":
            return (
                0 if self.u[i].get("flat_footed") else min(intelligence, c["classes"]["warblade"])
            )
        return intelligence

    def flanks(self, i, j):
        # roster.Turn.flanking_pair: an adjudicated flank for this turn only.
        return getattr(self, "flanking_pair", None) == (i, j) and self.mod(j, "cannot_be_flanked") <= 0

    def dex_denied(self, j, loses_dodge):
        # Whether this strike denies j its Dexterity bonus to AC: a loss the
        # AC already applied, or flat-footed unless a zero binding records
        # retained Dexterity (Uncanny Dodge).
        return loses_dodge or (
            bool(self.u[j].get("flat_footed")) and self.c[j].get("dex_denial_loss") != 0
        )

    def cunning(self, i, j, e):
        if e.get("ranged") or "check_bonus" in e:
            return 0
        if self.u[j].get("flat_footed") or self.flanks(i, j):
            return self.warblade_bonus(i, "Battle Cunning")
        return 0

    def save(self, j, k, dc, contexts=()):
        bonus = self.c[j]["saves"][k] + self.mod(j, k) + self.ability(j, SAVE_ABILITY[k])
        if k == "ref":
            bonus += self.warblade_bonus(j, "Battle Clarity")

        bonus += sum(
            self.c[j].get("save_context", {}).get(tag, {}).get(k, 0) for tag in set(contexts)
        )

        old = self.window
        self.window = {"save_type": k}
        self.fire(j, "pre_save")
        substitute = self.window.get("substitute")
        bonus += self.window.get("save_bonus", 0)
        self.window = old
        if substitute is not None:
            x = f.roll_d20()
            self.events.append(dict(actor=j, substitute=k, roll=x, bonus=substitute, dc=dc))
            return f.d20_success(x, x + substitute, dc, False)

        def test():
            x = f.roll_d20()
            fear_favor = "fear" in contexts and self.mod(j, "test_reroll.fear") > 0
            favor = (
                int(bool(self.mod(j, "sovereignty")) or fear_favor)
                - int(bool(self.mod(self.other(j), "sovereignty")))
            )
            if favor:
                x = (max if favor > 0 else min)(x, f.roll_d20())
            self.events.append(dict(actor=j, save=k, roll=x, bonus=bonus, dc=dc))
            return f.d20_success(x, x + bonus, dc, True)

        if test():
            return True
        old = self.window
        self.window = {}
        self.fire(j, "save")
        result = self.window.get("pass", False) or self.window.get("reroll", False) and test()
        self.window = old
        return result

    def effect(self, i, e):
        require("cone" not in e and "line" not in e and e["op"] != "area",
                "use roster for area geometry")
        op = e["op"]
        require(op != "disarm", "weapon disarm requires the spatial roster")
        require(op not in ("summon", "dismiss"), "summoning requires the spatial roster")
        require(op != "weapon_boon", "weapon boons require the spatial roster")
        j = self.other(i) if e.get("target") == "other" else i
        u = self.u[j]
        d = self.d[j]
        if op == "reflect":
            self.window["reflected"] = True
            return
        if e.get("reflect_tag") and i != j:
            old = self.window
            self.window = {"reflect_tag": e["reflect_tag"]}
            try:
                self.fire(j, "targeted")
                reflected = self.window.get("reflected", False)
            finally:
                self.window = old
            if reflected:
                self.events.append(dict(actor=j, reflected=e["reflect_tag"], target=i))
                return self.effect(i, dict(e, target="self", reflect_tag=None))
        tag = e.get("condition") or e.get("kind")
        if tag in self.c[j].get("effect_immunities", []) or (
            tag == "photon_flash" and self.best_mod(j, "photon_flash_immune")
        ):
            self.events.append(dict(actor=j, immune=tag))
            return
        if op != "profile" and ("only" in e or "except" in e or "by_type" in e):
            # The target's creature type, before spell resistance and the
            # save (OpenTemple HoldPerson.cs:122-155, CureLightWounds.cs:46-109):
            # an unaffected target draws no dice. A profile is gated in profile.
            go, alt = self.creature_type_gate(j, e)
            if not go:
                if alt is not None:
                    self.effect(i, dict(alt, target=e.get("target", "self")))
                return
        if op == "ability_damage":
            # ABILITY_IMMUNE, before spell resistance and the save, and after
            # the creature type gate: a by_type branch written for a type
            # that takes no ability damage still runs, and a branch that is
            # itself ability damage is tested here on its own score.
            why = loss_immunity(self.c[j], e["ability"], e.get("drain"))
            if not why and e.get("living") and not living(self.c[j]):
                # "living": only a living target (EXTRA_DICE's test: a card
                # without a type is living); SRD wraith "Living creatures hit
                # by a wraith's incorporeal touch attack ... Constitution drain".
                why = "not living"
            if why:
                event = dict(actor=i, target=j, effect="ability_damage", stat=e["ability"],
                             immune=why)
                if e.get("drain"):
                    event["drain"] = True
                self.events.append(event)
                return
        if op == "entangle" and "entangled" in u:
            # One entanglement at a time: a creature already entangled is
            # not entangled again and rolls nothing (an area's later pulse).
            return
        if op == "inspect_resistance":
            known = knowledge(self.c[j], self.form(j), d.critical_immune, self.mod(j, "sovereignty"))
            known["sr"] = self.sr(j)
            self.u[i].setdefault("assessed", {})[str(j)] = known
            self.events.append(dict(actor=i, assessed=j, private_to=i, knowledge=known))
            return
        if op == "release":
            if "held_by" not in u:
                self.escape(j)
                return
            owner = u["held_by"]
            # An escape is a Strength check: check.str and check.* apply.
            check_mod = self.check_mod(j, "str")
            total = (f.roll_d20() + (self.c[j].get("attributes", {}).get("str", 10) - 10) // 2
                     + self.ability(j, "str") + check_mod)
            # The holder's DC moves with its Strength like D35E's CMD
            # (module/actor/entity.js:3043, modDiffs.str).
            dc = self.u[owner]["holding"]["escape"] + self.ability(owner, "str")
            event = dict(escape=total, dc=dc)
            self.events.append(dict(event, check_mod=check_mod) if check_mod else event)
            if total >= dc:
                self.release(owner)
            return
        if op == "quick_contest":
            self.quick_contest(i, j, e)
            return
        if op == "test":
            self.d100_test(i, j, e)
            return
        if op == "power_roll":
            self.power_roll(i, e)
            return
        if op in ("hold", "trip"):
            own = self.u[i]
            if op == "hold" and (
                own.get("hold_until", 0) > own["turns"] or "holding" in own or "held_by" in u
            ):
                return
            attrs = self.c[j].get("attributes", {})
            strength = (attrs.get("str", 10) - 10) // 2 + self.ability(j, "str")
            if op == "trip":
                if "trip" in self.c[j].get("effect_immunities", []):
                    return
                # SRD Trip: an opposed Strength or Dexterity check, the
                # defender's better, each with its own check modifiers.
                dexterity = (attrs.get("dex", 10) - 10) // 2 + self.ability(j, "dex")
                plain = max(strength, dexterity)
                defense = max(strength + self.check_mod(j, "str"),
                              dexterity + self.check_mod(j, "dex"))
            else:
                defense = self.grapple_defense(j)
                own["hold_until"] = own["turns"] + roll(e["recharge"]) + 1
            # The fused bonus moves with the attacker's Strength like D35E's
            # CMB (module/actor/entity.js:3041-3042, modDiffs.str). The trip
            # attempt is the attacker's Strength check; a grapple check is not
            # an ability check.
            check_mod = self.check_mod(i, "str") if op == "trip" else 0
            x = f.roll_d20() + e["bonus"] + self.ability(i, "str") + check_mod
            y = f.roll_d20() + defense
            event = dict(actor=i, contest=op, total=x, opposed=y)
            if check_mod:
                event["check_mod"] = check_mod
            if op == "trip" and defense != plain:
                event["opposed_check_mod"] = defense - plain
            self.events.append(event)
            if x > y:
                if op == "hold":
                    own["holding"] = dict(target=j, escape=e["escape"], pulse=e["pulse"])
                    u["held_by"] = i
                else:
                    u["prone"] = True
                    follow = e["follow"]
                    blocker = self.power_blocker(i, {"effects": [follow]})
                    if blocker:
                        self.events.append(dict(actor=i, target=j, trip_follow_up_skipped=blocker))
                    else:
                        self.effect(i, follow)
            return
        if op == "dream_call":
            old = self.u[i].get("dream", {})
            self.u[i]["dream"] = dict(active=True, engaged=False, used=old.get("used", 0), round=-1)
            return
        if e.get("sr"):
            x = f.roll_d20()
            if self.mod(i, "sovereignty"):
                x = max(x, f.roll_d20())
            sr = self.sr(j)
            penetration = self.spell_mod(i, e, "spell_penetration")
            event = dict(sr=sr, roll=x, cl=e["cl"])
            self.events.append(dict(event, penetration=penetration) if penetration else event)
            if not f.d20_success(x, x + e["cl"] + penetration, sr, False):
                return
        saved = "save" in e and self.save(j, e["save"], e["dc"] + self.spell_mod(i, e, "spell_dc"),
                                          e.get("contexts", ()))
        if op == "dot":
            self.afflict(i, j, e, bool(saved))
            return
        if op == "entangle":
            self.entangle(i, j, e, bool(saved))
            return
        if op == "adapt":
            if saved:
                self.u[i]["mods"].append(
                    dict(stat="defense", value=0, group=e["group"], until="encounter", expiry=0)
                )
            self.events.append(dict(actor=i, adapted=saved))
            return
        window = bool(op == "energy" and e.get("half") and e.get("save") == "ref"
                      and not self.evasion_blocked(j))
        outcome = save_outcome(bool(saved), bool(e.get("half")), window,
                               window and self.mod(j, "evasion") > 0,
                               window and self.mod(j, "improved_evasion") > 0)
        if outcome == "negated":
            return
        if outcome == "evaded":
            self.events.append(dict(actor=j, effect="evasion", value=0))
            return
        halved = outcome == "half"
        if op == "energy" and "packets" in e:
            # Immunity and resistance to the spell are checked once above.
            packet = {k: v for k, v in e.items() if k not in {"packets", "sr", "cl"}}
            for _ in range(e["packets"]):
                self.effect(i, packet)
            return
        value = halve(effect_value(e), halved)
        if op in ("ability_damage", "ability_heal"):
            self.ability_loss(i, j, e, value)
            return
        if op in ("heal", "restore", "energy"):
            require(value >= 0, "negative restoration")
        if op == "energy":
            if "ffg_hit" in e or e["kind"] == "physical":
                protection = self.focus_hit_soak(i, j, value, e) if "ffg_hit" in e else self.dr(j)
                value = f.armor_damage(value, protection, False, 1)[1]
            resistance = 0 if e.get("bypass") else self.resistance(j, e["kind"])
            if resistance == "immune" and e.get("ignore_immunity"):
                resistance = 0
            if self.mod(j, "sovereignty") and e["kind"] not in ("radiant", "force", "divine"):
                resistance = "immune"
            value = self.typed(j, e["kind"], value, resistance)
            d.take_packet(self.absorb(j, value))
            if value > 0 and ("ffg_hit" in e or e["kind"] == "fire"):
                # Fire is Energy Damage to the body (DEATHWATCH core p. 260).
                self.forty_k_critical(i, j, "energy" if e["kind"] == "fire" else e["kind"],
                                      self.__dict__.pop("hit_location", None) or "body",
                                      nightmare_bane(e))
            self.survive(j)
            if value and j != i:
                self.s["score"][i] += 1
            if (d.hp <= 0 and not d.critical_immune and not self.form(j).get("critical_immune")
                    and "critical_damage" not in self.c[j]):
                # A 40K card's Critical Damage (forty_k_critical) replaces the
                # location table.
                if e.get("ffg_hit", {}).get("location") == "head" and not d.no_head:
                    loc = "Head"
                else:
                    loc, _ = f.draw_location(d)
                severity = f.roll_die(6)
                consequence = f.critical_consequence(loc, severity, value, d.max_hp, d.no_brain)
                d.apply_consequence(consequence)
                self.events.append(
                    dict(
                        location=loc,
                        severity=severity,
                        consequence=consequence,
                    )
                )
            if value > 0 and e.get("damaged") and not self.done():
                for sub in e["damaged"]:
                    self.effect(i, sub)
        elif op == "heal":
            key = e.get("from_pool")
            if e.get("fate_recovery"):
                constitution = effective_score(self.c[j], u["mods"], "con")
                toughness_bonus = max(0, min(7, score_modifier(constitution) + 3))
                remaining = self.spend_fate(j)
                fatigue = min(1, u["fatigue"])
                u["fatigue"] -= fatigue
                self.events.append(dict(
                    actor=j, fate_recovery=True, wounds_roll=value,
                    toughness_bonus=toughness_bonus, fatigue_removed=fatigue, fate_left=remaining,
                ))
                value = 4 * (value + toughness_bonus)
            d.hp, left = heal_amount(d.hp, d.max_hp, value, u["left"][key] if key else None)
            if key:
                u["left"][key] = left
        elif op == "restore":
            k = e["pool"]
            u["left"][k] = restore_amount(u["left"][k], self.c[j]["pools"][k]["max"], value)
        elif op in ("substitute", "save_bonus"):
            self.window[op] = value
        elif op == "purge":
            group = next(k for k in e["groups"] if any(m["group"] == k for m in u["mods"]))
            u["mods"] = [m for m in u["mods"] if m["group"] != group]
            self.sync_scores(j)
            self.events.append(dict(actor=i, removed=group))
        elif op == "recover":
            self.pending_recovery = True
        elif op in ("pass", "reroll", "cancel"):
            self.window[op] = True
        elif op == "guard":
            self.window["ac"] += value
            self.window["reply"] = e["reply"]
        elif op == "replace_ac":
            self.window["ac"] = max(self.window["ac"], value)
        elif op == "dodge_ac":
            self.window["ac"] += value
        elif op == "concede":
            u["conceded"] = True
        elif op == "relocate":
            value = int(self.relocate(i, j, e))
        elif op in ("check", "native_check", "opposed"):
            modifier = e.get("modifier", 0)
            context = e.get("context")
            label = "ability"
            if context == "night_visual_perception":
                stat = "night_visual_vision" if op == "native_check" else "night_visual_spot"
                modifier += self.best_mod(j, stat)
                label = "night visual perception"
            elif context == "nonpenetrating_toxin_or_disease":
                modifier += self.best_mod(j, "sealed_toxin_disease_ht")
                label = "nonpenetrating toxin or disease"
            elif context == "olfactory_fear":
                modifier += self.best_mod(j, "olfactory_fright_will")
                label = "olfactory Fright Check"
                # Basic Set B360: an adjusted Fright Check cannot exceed 13.
                modifier = min(modifier, 13 - e["skill"])
            if op == "native_check":
                if context == "fettered_focus":
                    label = "Fettered Focus"
                result = skill_check.check_gurps(
                    label, e["skill"], modifier, apply_auto_results=context == "fettered_focus",
                )
            else:
                dc = e["dc"] if op == "check" else f.roll_d20() + e["opponent"] + 1
                result = skill_check.check_35e(label, dc, modifier)
            self.events.append(result)
            if result["success"]:
                for sub in e["effects"]:
                    self.effect(i, sub)
        elif op == "profile":
            self.profile(i, e)
        elif op in ("mod", "remove"):
            group = e.get("group", e.get("stat"))
            if op == "mod" and not e.get("_stand_in"):
                check_ability_mod(self.c[j], e["stat"])
            if not e.get("stack"):
                # TEMP_HP: pools overlap, so a larger pool of the group stays.
                pool = op == "mod" and e["stat"] == "temp_hp"
                u["mods"] = [m for m in u["mods"] if m["group"] != group
                             or pool and m["stat"] == "temp_hp" and m["value"] > value]
            if op == "mod":
                until = e.get("until", "start")
                expiry = mod_expiry(u["turns"], e.get("turns", 1), until, j == self.i)
                record = dict(stat=e["stat"], value=value, group=group, until=until, expiry=expiry)
                if "bonus" in e:
                    record["bonus"] = e["bonus"]
                if "dr_bypass" in e:
                    record["dr_bypass"] = e["dr_bypass"]
                u["mods"].append(record)
            self.sync_scores(j)
        self.events.append(dict(actor=i, target=j, effect=op, value=value))
        if op == "energy" and "knockback" in e.get("ffg_hit", {}):
            self.telekinetic_knockback(i, j, e["ffg_hit"]["knockback"])
        if op == "energy" and self.present(j) and d.hp > 0 and not u["conceded"]:
            hit = e.get("ffg_hit", {})
            if "snare" in hit:
                self.snare(i, j, hit["snare"])
            if "stun_test" in hit:
                self.ffg_stun(i, j, hit["stun_test"], value, nightmare_bane(e))
        if (op == "energy" and e.get("condition") == "stomp" and d.hp <= 0
                and "deathblow" in self.c[j] and not u.get("deathblow_used")):
            # DEATHBLOW: a Stomp that slays it lets it strike back too.
            self.deathblow(j)

    def afflict(self, i, j, e, saved):
        """Damage over time on j. A successful save negates it, or leaves
        ``saved_rounds``. One record per group: a second application replaces
        the first, as an unstacked modifier does."""
        rounds = e.get("rounds")
        if saved:
            if "saved_rounds" not in e:
                return
            rounds = e["saved_rounds"]
        group = e.get("group", "dot")
        record = dict(group=group, kind=e["kind"], left=rounds, source=i, value=e["value"])
        if "ends" in e:
            # Keys in sorted order: the kernel's records print the same.
            record = dict(ends=dict(dc=e["ends"]["dc"], save=e["ends"]["save"]), **record)
        if e.get("burning"):
            record = dict(burning=True, **record)
        dots = [r for r in self.u[j].get("dots", []) if r["group"] != group]
        if rounds is None or rounds > 0:
            dots.append(record)
        if dots:
            self.u[j]["dots"] = dots
        else:
            self.u[j].pop("dots", None)
        self.events.append(dict(actor=i, target=j, effect="dot", group=group, rounds=rounds))
        if e.get("now"):
            self.effect(i, dict(op="energy", target="other", value=e["value"], kind=e["kind"]))

    def grapple_defense(self, j):
        """j's grapple check modifier: the card's grapple bonus, else its base
        attack bonus and Strength modifier, either moving with its Strength
        like D35E's CMD (module/actor/entity.js:3043, modDiffs.str)."""
        if "grapple" in self.c[j]:
            return self.c[j]["grapple"] + self.ability(j, "str") + self.mod(j, "grapple_defense")
        strength = (self.c[j].get("attributes", {}).get("str", 10) - 10) // 2
        return self.c[j]["bab"] + strength + self.ability(j, "str") + self.mod(j, "grapple_defense")

    def sheet_skill(self, i, skill):
        matches = [v for k, v in self.c[i].get("skills", {}).items()
                   if k.strip().casefold() == skill.casefold()]
        require(len(matches) <= 1, "ambiguous " + skill + " totals")
        return integer(matches[0]) if matches else None

    def entangle(self, i, j, e, saved):
        """The entangled condition, or a grapple by an effect, on j
        (validate_entangle). A successful save negates it, or leaves
        ``partial``. A grapple lands on an opposed grapple check: the
        effect's bonus against j's grapple modifier, j winning ties as a
        defender does against a hold. The record is kept in sorted key
        order (the kernel's)."""
        if saved and "partial" not in e:
            return
        group = e.get("group", "entangle")
        left = None if "zone" in e else e.get("rounds")
        if "grapple" in e:
            x = f.roll_d20() + e["grapple"]
            y = f.roll_d20() + self.grapple_defense(j)
            self.events.append(dict(actor=i, contest="entangle", target=j, total=x, opposed=y))
            if x <= y:
                return
            record = dict(grapple=e["grapple"], group=group, left=left)
            if "pulse" in e:
                # The kernel's record keeps serde_json's sorted key order.
                record["pulse"] = json.loads(json.dumps(e["pulse"], sort_keys=True))
        else:
            spec = dict(e, **e["partial"]) if saved else e
            record = dict(anchored=spec.get("anchored", False))
            if "escape" in spec:
                record["escape"] = dict(sorted(spec["escape"].items()))
            record.update(group=group, left=left)
        record["source"] = i
        if "zone" in e:
            record["zone"] = e["zone"]
        self.u[j]["entangled"] = record
        self.events.append(dict(actor=i, target=j, effect="entangle", group=group,
                                anchored=bool(record.get("anchored") or "grapple" in record),
                                rounds=left))
        if "grapple" not in record:
            # The condition's attack and Dexterity penalties, as modifiers of
            # its group that its end removes. A card without a Dexterity
            # score takes the penalty on the modifier its initiative carries
            # (dex_stand_in); with neither, the Dexterity part is recorded
            # as not applied and the rest of the condition stands.
            for stat, value in (("accuracy", -2), ("dex", -4)):
                m = dict(op="mod", target="other", stat=stat, value=value, group=group,
                         until="encounter", stack=True)
                if stat == "dex" and type(self.c[j].get("attributes", {}).get("dex")) is not int:
                    if dex_stand_in(self.c[j]) is None:
                        self.events.append(dict(actor=i, target=j, effect="mod", stat=stat,
                                                not_applied=MISSING_SCORE))
                        continue
                    m["_stand_in"] = True
                self.effect(i, m)

    def escapable(self, i):
        """Whether i is held, or entangled with a way out (Turn.escape)."""
        r = self.u[i].get("entangled")
        return "held_by" in self.u[i] or bool(r and ("grapple" in r or r.get("escape")))

    def escape_bonus(self, j, k):
        """j's modifier on one escape check (ESCAPES): a Strength check, with
        its check modifiers; Escape Artist, the sheet's total (untrained, the
        Dexterity modifier) with its skill modifiers; a grapple check."""
        attrs = self.c[j].get("attributes", {})
        if k == "str":
            return ((attrs.get("str", 10) - 10) // 2 + self.ability(j, "str")
                    + self.check_mod(j, "str"))
        if k == "escape_artist":
            total = self.sheet_skill(j, "Escape Artist")
            if total is None:
                total = (attrs.get("dex", 10) - 10) // 2
            return total + self.ability(j, "dex") + self.skill_mod(j, "escape_artist")
        return self.grapple_defense(j)

    def escape(self, j):
        """j's escape from its entanglement (a release rule's effect). From a
        grapple by an effect, an opposed grapple check that j wins outright;
        otherwise one d20 on the listed check with the best margin over its DC
        (ties to the earlier of ESCAPES), succeeding at the DC or more."""
        r = self.u[j]["entangled"]
        if "grapple" in r:
            x = f.roll_d20() + self.grapple_defense(j)
            y = f.roll_d20() + r["grapple"]
            self.events.append(dict(actor=j, escape=x, opposed=y))
            if x > y:
                self.end_entangle(j)
            return
        best = None
        for k in ESCAPES:
            if k in r.get("escape", {}):
                bonus = self.escape_bonus(j, k)
                if best is None or bonus - r["escape"][k] > best[1] - best[2]:
                    best = (k, bonus, r["escape"][k])
        k, bonus, dc = best
        total = f.roll_d20() + bonus
        self.events.append(dict(actor=j, escape=total, dc=dc, check=k))
        if total >= dc:
            self.end_entangle(j)

    def end_entangle(self, j):
        r = self.u[j].pop("entangled")
        self.u[j]["mods"] = [m for m in self.u[j]["mods"] if m["group"] != r["group"]]
        self.sync_scores(j)
        self.events.append(dict(actor=j, entangle_ended=r["group"]))

    def entangle_tick(self, i, absent=False):
        """Start of i's turn, before its persistent areas act: each
        entanglement i laid counts down, or ends with the area that laid it,
        and each grapple by an effect makes its grapple check, applying its
        pulse when the check succeeds (SRD Black Tentacles, "each round on
        your turn"; PRC8 nw_s0_evardsc.nss:56-72). Creatures in index
        order; nothing acts once the fight is over. On an ``absent`` turn
        (the source is down or gone) the durations still run out on its
        count, but no grapple check is made."""
        for j, u in enumerate(self.u):
            r = u.get("entangled")
            if not r or r["source"] != i or self.done() or not self.present(j):
                continue
            if "zone" in r:
                ended = self.s["zones"][r["zone"]]["end"] < self.round
            elif r["left"] is not None:
                r["left"] -= 1
                ended = r["left"] == 0
            else:
                ended = False
            if ended:
                self.end_entangle(j)
                continue
            if "pulse" in r and not absent:
                with self.paired(i, j):
                    x = f.roll_d20() + r["grapple"]
                    y = f.roll_d20() + self.grapple_defense(j)
                    self.events.append(dict(actor=i, contest="entangle", target=j, total=x,
                                            opposed=y))
                    if x > y:
                        self.effect(i, r["pulse"])

    def paired(self, i, j):
        """Bind i and j as each other's opponent for a damage-over-time tick."""
        return contextlib.nullcontext()

    def dot_tick(self, j):
        """Start of j's turn: each damage-over-time record, in order, rolls its
        ending save, then deals its packet as the source's energy and counts
        down. Nothing ticks once the fight is over."""
        dots = self.u[j].pop("dots", [])
        keep = []
        for record in dots:
            if self.done() or not self.present(j):
                keep.append(record)
                continue
            source = record["source"]
            with self.paired(source, j):
                ends = record.get("ends")
                if ends and self.save(j, ends["save"], ends["dc"]):
                    self.events.append(dict(actor=j, dot_ended=record["group"]))
                    continue
                left = record["left"]
                left = None if left is None else left - 1
                self.events.append(dict(actor=j, dot=record["group"], source=source, left=left))
                self.effect(source, dict(op="energy", target="other", value=record["value"],
                                         kind=record["kind"]))
                if record.get("burning") and not self.done() and self.present(j) and self.on_fire(j):
                    self.events.append(dict(actor=j, dot_ended=record["group"]))
                    continue
            if left is None or left > 0:
                keep.append(dict(record, left=left))
        keep += self.u[j].pop("dots", [])
        if keep:
            self.u[j]["dots"] = keep

    def pin_engaged(self, j):
        """PINNED: "A character engaged in melee combat automatically
        escapes Pinning" (DEATHWATCH core p. 249), at the start of its turn."""
        if self.mod(j, "pinned") > 0 and self.present(j) and any(
                self.pair_distance(j, k) <= 5 for k in self.enemies(j)):
            self.unpin(j, dict(actor=j, pinned_escaped="engaged in melee"))

    def pin_escape(self, j):
        """PINNED: a Willpower test at the end of the pinned creature's turn
        escapes Pinning (DEATHWATCH core p. 248); one without Willpower or
        a Will save is not held."""
        if self.mod(j, "pinned") <= 0 or self.done() or not self.present(j):
            return
        if not self.testable(j, "wp"):
            self.unpin(j, dict(actor=j, pinned_escaped="no Willpower"))
            return
        event = dict(actor=j, tester=j, test="wp", kind="pinning_escape", modifier=0)
        escaped = self.d100_roll(j, "wp", "pinning_escape", 0, "tens", event)[0]
        self.events.append(event)
        if escaped:
            self.unpin(j, dict(actor=j, pinned_escaped="Willpower"))

    def unpin(self, j, event):
        u = self.u[j]
        u["mods"] = [m for m in u["mods"] if m["stat"] != "pinned"]
        self.sync_scores(j)
        self.events.append(event)

    def power_field(self, j, i, e):
        """POWER_FIELD (DEATHWATCH core p. 145): j parried i's melee attack
        with a Power Field weapon (card ``power_field_parry``); unless i's
        weapon has the quality too or is a natural weapon (``power_category``
        natural or unarmed), a d100 of 75 or less destroys it: i cannot use
        that ability again this fight."""
        weapon = getattr(self, "firing", None)
        # A follow-up strike risks the weapon it swings.
        weapon = self.rules[i].get(weapon, {}).get("uses_weapon", weapon) if weapon else weapon
        if (weapon is None or e.get("power_field") or e.get("ranged")
                or e.get("power_category") in ("natural", "unarmed")
                or weapon in self.u[i].get("wrecked", [])):
            return
        roll = self.die(100)
        destroyed = roll <= 75
        self.events.append(dict(actor=j, target=i, power_field=weapon, roll=roll, destroyed=destroyed))
        if destroyed:
            self.u[i].setdefault("wrecked", []).append(weapon)

    def on_fire(self, j):
        """ON_FIRE (DEATHWATCH core p. 260), after the round's fire damage: a
        40K creature gains a level of Fatigue; one not in fully enclosed armour
        makes a Challenging (+0) Willpower test to act, and on a failure
        runs and screams (its turn is lost). One that passes spends its Full
        Action on the Hard (-20) Agility test to put the flames out. A
        vehicle or a wearer of fully enclosed armour (card
        ``enclosed_armour``) passes the Willpower test and fights on. True
        when the fire is out."""
        card, u = self.c[j], self.u[j]
        event = dict(actor=j, on_fire=True)
        if card.get("characteristics"):
            self.add_fatigue(j, 1, report=False)
            event["fatigue"] = u["fatigue"]
        if card.get("enclosed_armour"):
            event["fights_on"] = "enclosed armour"
            self.events.append(event)
            return False
        self.events.append(event)
        u["fire_turn"] = True
        test = dict(actor=j, tester=j, test="wp", kind="on_fire", modifier=0)
        acts = not self.testable(j, "wp") or self.d100_roll(j, "wp", "on_fire", 0, "tens", test)[0]
        if self.testable(j, "wp"):
            self.events.append(test)
        if not acts:
            return False
        put_out = dict(actor=j, tester=j, test="ag", kind="extinguish", modifier=-20)
        if not self.testable(j, "ag"):
            return False
        out = self.d100_roll(j, "ag", "extinguish", -20, "tens", put_out)[0]
        self.events.append(put_out)
        return out

    def sees_unsettling_source(self, j, source):
        # Pair encounters without a roster have no sight geometry.
        return True

    def retest_tick(self, j):
        """Start of j's turn: each pending RETEST rolls again, in order; a
        pass removes the modifier groups its failure left."""
        keep = []
        for record in self.u[j].pop("retests", []):
            if self.done() or not self.present(j):
                keep.append(record)
                continue
            if record.get("kind") == "unsettling" and not self.sees_unsettling_source(j, record["source"]):
                event = dict(actor=j, retest_ended=record["groups"][0], reason="lost sight")
                success = True
            else:
                event = dict(actor=j, tester=j, test=record["stat"], retest=record["groups"][0])
                if "kind" in record:
                    event["kind"] = record["kind"]
                success, _, _, _ = self.d100_roll(
                    j, record["stat"], record.get("kind"), record["modifier"], record["dos"], event)
            self.events.append(event)
            if success:
                u = self.u[j]
                u["mods"] = [m for m in u["mods"] if m["group"] not in record["groups"]]
                self.sync_scores(j)
            else:
                keep.append(record)
        keep += self.u[j].pop("retests", [])
        if keep:
            self.u[j]["retests"] = keep

    def quick_contest(self, i, j, e):
        """A resisted spell (GURPS Basic Set 3e revised p. 150-151, Resisted
        Spells): the caster rolls the spell skill; a failure is the end of it
        and a critical success works without resistance. Over 16 the caster
        rolls against 16 or the subject's resistance, whichever is higher
        (the rule names a living subject; the turn has no living flag, so
        the cap applies to every subject). Otherwise the subject rolls the
        resisting attribute and resists when he makes it by as much as or
        more than the caster's margin: ties go to the subject (the Quick
        Contest of p. 87). The effects land on the subject when it does not
        resist."""
        key = e["resist"]
        attrs = self.c[j].get("native_attributes", {})
        score = attrs.get(key, attrs.get("iq") if key == "will" else None)
        require(type(score) is int, "quick contest needs the subject's " + key.upper())
        skill = e["skill"] + e.get("modifier", 0)
        resistance = score + e.get("resist_modifier", 0)
        target = min(skill, max(16, resistance))
        rolls = [self.die(6) for _ in range(3)]
        success, critical = gurps_success(sum(rolls), target)
        event = dict(actor=i, target=j, quick_contest=key, skill=target, rolls=rolls,
                     margin=target - sum(rolls))
        if target != skill:
            event["capped_from"] = skill
        if not success:
            event["result"] = "failed"
        elif critical and not e.get("resisted_ability"):
            event["result"] = "critical"
        else:
            against = [self.die(6) for _ in range(3)]
            resisted, _ = gurps_success(sum(against), resistance)
            resisted = resisted and resistance - sum(against) >= target - sum(rolls)
            event.update(resistance=resistance, resist_rolls=against,
                         resist_margin=resistance - sum(against),
                         result="resisted" if resisted else "overcome")
        self.events.append(event)
        if event["result"] in ("critical", "overcome"):
            for sub in e["effects"]:
                self.effect(i, sub)

    def characteristic(self, j, k):
        """j's characteristic k under its "char.<k>" modifiers (D100_TEST)."""
        return base_characteristic(self.c[j], k) + self.mod(j, "char." + k)

    def fate_left(self, j):
        return self.c[j].get("fate", 0) + self.mod(j, "fate") - self.u[j].get("fate_spent", 0)

    def spend_fate(self, j):
        available = self.fate_left(j)
        require(available > 0, "no Fate point available")
        self.u[j]["fate_spent"] = self.u[j].get("fate_spent", 0) + 1
        return available - 1

    def translated(self, j, k):
        """True when j has no 40K characteristics and answers a test of k as
        a d20 save (TEST_SAVE)."""
        card = self.c[j]
        return not card.get("characteristics") and k in TEST_SAVE and "saves" in card

    def testable(self, j, k):
        return k in self.c[j].get("characteristics", {}) or self.translated(j, k)

    def translated_test(self, j, k, modifier, style, event, prefix=""):
        """A 40K test of k by a creature without characteristics: its save
        against DC 15 less the modifier at two d20 points per 10 (TEST_SAVE);
        a Degree is two d20 points of margin."""
        dc = TEST_SAVE_DC - modifier * 2 // 10
        mark = len(self.events)
        passed = self.save(j, TEST_SAVE[k], dc)
        rolled = [e for e in self.events[mark:] if e.get("actor") == j and "dc" in e]
        margin = rolled[-1]["roll"] + rolled[-1]["bonus"] - dc if rolled else 0
        degrees = abs(margin) // 2 + int(style == "plus_one")
        event[prefix + "save"] = TEST_SAVE[k]
        event[prefix + "dc"] = dc
        event[prefix + "result"] = "success" if passed else "failure"
        event[prefix + "degrees"] = degrees
        return passed, degrees

    def d100_roll(self, j, k, kind, modifier, style, event, prefix="", fail_on=101):
        """One tester's d100 test (D100_TEST): (success, degrees, target, roll)."""
        aura = self.presence(j, k)
        if aura:
            modifier += aura
            event[prefix + "daemonic_presence"] = aura
        mob = self.mob_bonus(j, kind)
        if mob:
            modifier += mob
            event[prefix + "mob_rule"] = mob
        if self.translated(j, k):
            passed, degrees = self.translated_test(j, k, modifier, style, event, prefix)
            return passed, degrees, None, None
        names = [k] + ([kind] if kind else [])
        total = modifier + self.mod(j, "test.all") + sum(self.mod(j, "test." + n) for n in names)
        if k == "per" and kind == "night_visual_perception":
            total += self.best_mod(j, "night_visual_percentile")
        value = self.characteristic(j, k)
        target = value + total
        event[prefix + "characteristic"] = value
        event[prefix + "target_number"] = target
        if any(self.mod(j, "test_pass." + n) > 0 for n in names) or (
                kind in SYNAPSE_KINDS and self.synapse(j)):
            event[prefix + "result"] = "passed"
            return True, 0, target, None
        face = self.die(100)
        success, degrees = degrees_of(style, target, face, fail_on)
        if not success:
            free = any(self.mod(j, "test_reroll." + n) > 0 for n in names)
            if free or self.fate_left(j) > 0:
                if not free:
                    self.spend_fate(j)
                event[prefix + "first_roll"] = face
                event[prefix + "reroll"] = "talent" if free else "fate"
                face = self.die(100)
                success, degrees = degrees_of(style, target, face, fail_on)
        event[prefix + "roll"] = face
        event[prefix + "result"] = "success" if success else "failure"
        event[prefix + "degrees"] = degrees
        return success, degrees, target, face

    def ffg_stun(self, i, j, spec, damage, bane=False):
        """A source Toughness test that suppresses actions and active defenses."""
        kind = spec["kind"]
        event = dict(actor=i, tester=j, test="t", kind=kind, modifier=spec["modifier"])
        if kind == "concussive" and damage > 0:
            event["prone_check_unresolved"] = True
        if ("stun" in self.c[j].get("effect_immunities", []) or self.mod(j, "stun_immune") > 0
                or self.c[j].get("stuff_of_nightmares") and not bane):
            event["result"] = "immune"
        elif not self.testable(j, "t"):
            event["result"] = "missing Toughness"
        else:
            rogue_trader = kind == "psychic_scream_stun"
            style = "tens" if rogue_trader else "plus_one"
            success, degrees, _, _ = self.d100_roll(j, "t", kind, spec["modifier"], style, event)
            if not success:
                rounds = degrees + int(rogue_trader)
                self.apply_ffg_stun(j, rounds)
                event["stunned_rounds"] = rounds
        self.events.append(event)

    def toxic(self, i, j, spec, damage):
        """TOXIC: j's Toughness test at per_point x the 40K points dealt; a
        failure takes the value as untyped damage, no DR."""
        points = -(-damage // spec["scale"])
        modifier = spec["per_point"] * points
        event = dict(actor=i, tester=j, test="t", kind="toxic", modifier=modifier)
        failed = False
        if "poison" in self.c[j].get("effect_immunities", []):
            event["result"] = "immune"
        elif not self.testable(j, "t"):
            event["result"] = "missing Toughness"
        else:
            gas = self.mod(j, "test.gas") if spec.get("airborne") else 0
            if gas:
                # An airborne toxin (a Smoke weapon's): gas protection, such
                # as the Mechanicus Implants respirator, counts.
                event["gas_protection"] = gas
            failed = not self.d100_roll(j, "t", "toxic", modifier + gas, "tens", event)[0]
        self.events.append(event)
        if failed and spec.get("soak") == "tb":
            self.effect(i, dict(op="energy", target="other", value=spec["value"], kind="impact",
                                ffg_hit=dict(pen=0, location="body", ignore_armour="all")))
        elif failed:
            self.effect(i, dict(op="energy", target="other", value=spec["value"], kind="toxic"))

    def toxic_retaliation(self, i, j, kind):
        """TOXIC_RETALIATION (Only War core 17380-17389, Black Crusade core
        21432-21440): i, who dealt Damage to the Toxic creature j, tests
        Toughness at the card's modifier; a failure takes the value "of the
        same type as the weapon which inflicted the hit) not reduced by
        Armour or Toughness"."""
        spec = self.c[j]["toxic_retaliation"]
        event = dict(actor=j, tester=i, test="t", kind="toxic", modifier=spec["modifier"])
        failed = False
        if "poison" in self.c[i].get("effect_immunities", []):
            event["result"] = "immune"
        elif not self.testable(i, "t"):
            event["result"] = "missing Toughness"
        else:
            failed = not self.d100_roll(i, "t", "toxic", spec["modifier"], "tens", event)[0]
        self.events.append(event)
        if failed:
            self.effect(j, dict(op="energy", target="other", value=spec["value"], kind=kind))

    # ------------------------------------------------------------------
    # 40K CRITICAL DAMAGE (owner ruling 2026-12-19: 40K creatures fight on
    # past 0 Wounds). A card with "critical_damage" {levels, hp_per_level}
    # carries levels x hp_per_level HP above its Wounds; damage that takes
    # it below that line is Critical Damage, level = ceil(HP below the line
    # / hp_per_level), and each such hit applies the Deathwatch Critical
    # Effect for the total level, hit location and damage type
    # (reference/wh40k_critical_effects.json; DEATHWATCH core pp. 250-256).
    # Level 10 kills on every table, and HP 0 is past it.
    # ------------------------------------------------------------------

    def forty_k_critical(self, i, j, kind, location, bane=False):
        spec = self.c[j].get("critical_damage")
        d = self.d[j]
        if spec is None or d.hp <= 0:
            return
        line = spec["levels"] * spec["hp_per_level"]
        if d.hp >= line:
            return
        level = min(spec["levels"], -(-(line - d.hp) // spec["hp_per_level"]))
        kind = kind if kind in CRITICAL_TYPES else "impact"
        face = None
        if spec.get("table") == "vehicle":
            # VEHICLE_CRITICAL (Rites of Battle p. 169-170): one chart for
            # every weapon; the hull takes it.
            row = vehicle_critical_table()[level - 1]
            self.events.append(dict(actor=i, target=j, critical_damage=level, damage_type=kind,
                                    location="hull", critical_effect=row["summary"]))
            self.critical_effect(i, j, row, "hull")
            return
        if location not in CRITICAL_LOCATIONS:
            face = self.die(100)
            location = next(name for name, top in f.HIT_LOCATION_TABLES["40k"] if face <= top)
        location = CRITICAL_LOCATIONS[location]
        row = critical_table()[kind][location][level - 1]
        event = dict(actor=i, target=j, critical_damage=level, damage_type=kind,
                     location=location, critical_effect=row["summary"])
        if face is not None:
            event["location_d100"] = face
        nightmare = self.c[j].get("stuff_of_nightmares") and not bane
        if nightmare:
            # STUFF_OF_NIGHTMARES (BC core 21417-21425): only a result that
            # would destroy it outright counts, unless the hit came from a
            # psychic power, force weapon or holy attack (nightmare_bane).
            event["nightmare_ignored"] = not row.get("dies")
        self.events.append(event)
        if nightmare:
            if row.get("dies"):
                d.hp = 0
                self.events.append(dict(actor=j, critical_death=True))
            return
        self.critical_effect(i, j, row, location)

    def critical_effect(self, i, j, row, location):
        """Apply one Critical Effect row (its fields, in a fixed order)."""
        u, d = self.u[j], self.d[j]
        if "explodes" in row:
            # Explodes (Rites of Battle p. 170): Explosive Damage to anyone
            # within the radius, after armour (DR).
            radius = self.critical_roll(row["explodes"]["radius"])
            event = dict(actor=j, explodes_m=radius)
            if self.present(i) and i != j and self.pair_distance(j, i) <= radius * 3.28:
                rolled = CRITICAL_DAMAGE_SCALE * self.critical_roll(row["explodes"]["damage"])
                dealt = max(0, rolled - self.dr(i))
                event.update(target=i, rolled=rolled, damage=dealt)
                self.events.append(event)
                if dealt:
                    self.d[i].take_packet(dealt)
                    self.forty_k_critical(j, i, "explosive", None)
                    self.survive(i)
            else:
                self.events.append(event)
        if row.get("dies"):
            d.hp = 0
            self.events.append(dict(actor=j, critical_death=True))
            return
        if "test" in row:
            spec = row["test"]
            event = dict(actor=i, tester=j, test=spec["stat"], kind="critical_effect",
                         modifier=spec["modifier"])
            passed = (not self.testable(j, spec["stat"])
                      or self.d100_roll(j, spec["stat"], "critical_effect", spec["modifier"],
                                        "tens", event)[0])
            if not self.testable(j, spec["stat"]):
                event["result"] = "missing " + spec["stat"]
            self.events.append(event)
            branch = spec.get("pass" if passed else "fail")
            if branch:
                self.critical_effect(i, j, dict(branch, summary=""), location)
                if d.hp <= 0:
                    return
        armour = self.c[j].get("armour")
        points = 0
        if armour is not None:
            p = armour["points"]
            points = p[CRITICAL_ARMOUR[location]] if isinstance(p, dict) else p
            points = max(0, points - self.mod(j, "ap_loss." + CRITICAL_ARMOUR[location]))
        for key in ("unarmoured", "armoured"):
            if key in row and (points == 0) == (key == "unarmoured"):
                self.critical_effect(i, j, dict(row[key], summary=""), location)
        if "armour_loss" in row and armour is not None:
            loss = (points if row["armour_loss"] == "all" else points - points // 2
                    if row["armour_loss"] == "half" else min(points, row["armour_loss"]))
            if loss:
                self.critical_mod(j, "ap_loss." + CRITICAL_ARMOUR[location], loss, "fight")
                self.events.append(dict(actor=j, armour_lost=loss, location=location))
        if "stunned" in row:
            rounds = self.critical_roll(row["stunned"])
            self.apply_ffg_stun(j, rounds)
            self.events.append(dict(actor=j, critical_stunned=rounds))
        if "knockback" in row:
            metres = self.critical_roll(row["knockback"])
            self.events.append(dict(actor=j, knocked_back_m=metres))
            self.displace_ground(i, j, 3 * metres, {"critical_knockback": metres})
            if "fatigue_per_metre" in row:
                self.add_fatigue(j, metres * row["fatigue_per_metre"])
        if "fatigue" in row:
            self.add_fatigue(j, self.critical_roll(row["fatigue"]))
        # BLOOD FOR THE BLOOD GOD: "gore" (Black Crusade core 52041-52044;
        # Dark Heresy: Creatures Anathema) ignores the gore-and-blood effects,
        # Blood Loss and blood in the eyes; "damage" (Rogue Trader: The
        # Koronus Bestiary) ignores "Blood Loss, falling down due to damage,
        # or penalties to Weapon Skill Tests".
        khorne = self.c[j].get("blood_for_the_blood_god")
        if row.get("prone") and khorne == "damage":
            self.events.append(dict(actor=j, khorne_ignores="being knocked down"))
        elif row.get("prone"):
            u["prone"] = True
            self.events.append(dict(actor=j, knocked_prone=True))
        if row.get("drop_weapon"):
            # It drops what it holds; picking it up again takes its next
            # turn: no wielded-weapon attack until that turn ends.
            self.critical_mod(j, "weapon_dropped", 1, 1)
            self.events.append(dict(actor=j, drops_weapon=True))
        if "arm_useless" in row:
            self.events.append(dict(actor=j, arm_useless=self.critical_mod(
                j, "arm_useless", 1, row["arm_useless"])))
        if "leg_useless" in row:
            # A lost leg: movement halved and no Dodge (DEATHWATCH core p.260).
            rounds = self.critical_mod(j, "speed", -(self.c[j].get("speed", 30) // 2),
                                       row["leg_useless"])
            self.critical_mod(j, "dodge", -self.c[j].get("dodge", 0), rounds)
            self.events.append(dict(actor=j, leg_useless=rounds))
        if "immobile" in row:
            # Staggered: the pilot cannot drive.
            self.events.append(dict(actor=j, immobile=self.critical_mod(
                j, "speed", -self.speed_now(j), row["immobile"])))
        if "speed_loss" in row:
            # Drive Damaged: Tactical Speed lost for the fight; 0 is immobile.
            metres = self.critical_roll(row["speed_loss"])
            loss = min(self.speed_now(j), int(round(metres * 3.28 / 5)) * 5)
            self.critical_mod(j, "speed", -loss, "fight")
            self.events.append(dict(actor=j, speed_lost_m=metres, speed_left=self.speed_now(j)))
        if "weapon_destroyed" in row:
            self.weapon_destroyed(j, row["weapon_destroyed"]["cook_off"])
            if d.hp <= 0:
                return
        if "speed_half" in row and "leg_useless" not in row:
            self.events.append(dict(actor=j, speed_halved=self.critical_mod(
                j, "speed", -(self.c[j].get("speed", 30) // 2), row["speed_half"])))
        if "blinded" in row:
            self.events.append(dict(actor=j, blinded=self.critical_mod(
                j, "blinded", 1, row["blinded"])))
        if "half_actions" in row:
            self.events.append(dict(actor=j, half_actions=self.critical_mod(
                j, "half_actions", 1, row["half_actions"])))
        for k, n in row.get("characteristic_damage", {}).items():
            if self.testable(j, k):
                lost = self.critical_roll(n)
                self.critical_mod(j, "char." + k, -lost, "fight")
                self.events.append(dict(actor=j, critical_characteristic=k, lost=lost))
        for k, rounds in row.get("characteristic_halved", {}).items():
            if k == "ws" and khorne == "damage":
                self.events.append(dict(actor=j, khorne_ignores="Weapon Skill halved"))
            elif self.testable(j, k):
                value = self.characteristic(j, k)
                self.events.append(dict(actor=j, critical_characteristic=k, halved=self.critical_mod(
                    j, "char." + k, -(value - value // 2), rounds)))
        for k, spec in row.get("characteristic_mod", {}).items():
            if self.testable(j, k):
                rounds = self.critical_mod(j, "char." + k, spec["value"], spec["rounds"])
                self.events.append(dict(actor=j, critical_characteristic=k, changed=spec["value"],
                                        rounds=rounds))
        if "test_penalty" in row and khorne and row.get("gore"):
            self.events.append(dict(actor=j, khorne_ignores="blood in the eyes"))
        elif "test_penalty" in row:
            spec = row["test_penalty"]
            tests = spec["tests"]
            if tests == "ws_bs" and khorne == "damage":
                # The Weapon Skill half does not apply: Ballistic Skill only.
                tests = "bs"
                rounds = self.critical_mod(j, "accuracy.ranged", test_modifier_d20(spec["value"]),
                                           spec["rounds"])
            elif tests == "ws_bs":
                rounds = self.critical_mod(j, "accuracy", test_modifier_d20(spec["value"]),
                                           spec["rounds"])
            else:
                rounds = self.critical_mod(j, "test." + tests, spec["value"], spec["rounds"])
            self.events.append(dict(actor=j, test_penalty=spec["value"], tests=tests,
                                    rounds=rounds))
        if row.get("bleeding") and khorne:
            self.events.append(dict(actor=j, khorne_ignores="Blood Loss"))
        elif row.get("bleeding") and self.mod(j, "blood_loss") <= 0:
            self.critical_mod(j, "blood_loss", 1, "fight")
            self.events.append(dict(actor=j, blood_loss=True))
        if "death_chance" in row:
            self.critical_mod(j, "death_chance", row["death_chance"], "fight")
        if "wound_chance" in row:
            spec = row["wound_chance"]
            u["wound_chance"] = dict(percent=spec["percent"], dice=spec["dice"], damage=spec["damage"])
        if row.get("catch_fire"):
            with self.paired(i, j):
                self.effect(i, dict(op="dot", target="other", value=f"{CRITICAL_DAMAGE_SCALE}d10",
                                    kind="fire", burning=True, group="on_fire"))

    def speed_now(self, j):
        return max(0, self.c[j].get("speed", 30) + self.mod(j, "speed"))

    def weapon_destroyed(self, j, cook_off):
        """Weapon Destroyed (Rites of Battle p. 170): a random weapon of j's
        is wrecked; on d100 <= cook_off its ammunition cooks off, its own
        damage halved against j, after Armour (DR) less its Penetration."""
        u = self.u[j]
        # By name, so the pick does not depend on the sheet's rule order.
        weapons = [n for n in sorted(self.rules[j]) if self.rules[j][n]["time"] == "main"
                   and any(e["op"] == "profile" for e in self.rules[j][n]["effects"])
                   and n not in u.get("wrecked", [])]
        if not weapons:
            self.events.append(dict(actor=j, weapon_destroyed=None))
            return
        name = weapons[self.die(len(weapons)) - 1]
        u.setdefault("wrecked", []).append(name)
        roll = self.die(100)
        event = dict(actor=j, weapon_destroyed=name, cook_off_d100=roll)
        if roll <= cook_off:
            e = next(e for e in self.rules[j][name]["effects"] if e["op"] == "profile")
            m = DICE.fullmatch(e["dice"])
            rolled = (sum(self.die(int(m[2])) for _ in range(int(m[1]))) + int(m[3] or 0)
                      + e.get("bonus", 0))
            dealt = max(0, rolled // 2 - max(0, self.d[j].dr - e.get("pen", 0)))
            event.update(cook_off=rolled // 2, damage=dealt)
            self.events.append(event)
            if dealt:
                self.d[j].take_packet(dealt)
                self.forty_k_critical(j, j, e.get("damage_type", "explosive"), None)
                self.survive(j)
        else:
            self.events.append(event)

    def critical_roll(self, n):
        if isinstance(n, int):
            return n
        if str(n).isdigit():
            # A fixed duration written as text ("1").
            return int(n)
        count, faces = (int(x) for x in str(n).split("d"))
        return sum(self.die(faces) for _ in range(count))

    def critical_mod(self, j, stat, value, rounds):
        u = self.u[j]
        if rounds == "fight":
            u["mods"].append(dict(stat=stat, value=value, group="40k.critical",
                                  until="encounter", expiry=0))
        else:
            rounds = self.critical_roll(rounds)
            expiry = mod_expiry(u["turns"], rounds, "end", j == self.i)
            u["mods"].append(dict(stat=stat, value=value, group="40k.critical",
                                  until="end", expiry=expiry))
        self.sync_scores(j)
        return rounds

    def add_fatigue(self, j, n, report=True):
        """40K Fatigue (DEATHWATCH core p. 251): any level gives -10 to all
        tests (-2 to attacks); more levels than the Toughness Bonus and the
        creature collapses unconscious, out of the fight."""
        u = self.u[j]
        if n <= 0:
            return
        u["fatigue"] = u.get("fatigue", 0) + n
        if report:
            self.events.append(dict(actor=j, fatigue_gained=n, fatigue=u["fatigue"]))
        if not self.c[j].get("characteristics"):
            return
        if not any(m["group"] == "40k.fatigue" for m in u["mods"]):
            for stat, value in (("test.all", -10), ("accuracy", test_modifier_d20(-10))):
                u["mods"].append(dict(stat=stat, value=value, group="40k.fatigue",
                                      until="encounter", expiry=0))
        toughness = self.characteristic(j, "t") if self.testable(j, "t") else None
        if toughness is not None and u["fatigue"] > self.toughness_bonus(j) and not u["conceded"]:
            u["conceded"] = True
            self.events.append(dict(actor=j, unconscious="fatigue", fatigue=u["fatigue"]))

    def toughness_bonus(self, j):
        times = self.c[j].get("unnatural_multipliers", {}).get("t", 1)
        return self.characteristic(j, "t") // 10 * times

    # INCORPOREAL (DW core 13686-13705, DH core, RT core 38928-38949, BC core
    # 21067-21081): an insubstantial creature is "immune to normal weapons";
    # daemons, warp creatures (card warp_creature), other incorporeal
    # creatures, psychic powers and force weapons hurt it. It "can't damage
    # non-incorporeal opponents" (a profile marked "material" can). Card
    # "incorporeal" is "always" or "phase"; a phasing creature is solid while
    # its unit holds "solid".
    def insubstantial(self, k):
        return bool(self.c[k].get("incorporeal")) and not self.u[k].get("solid")

    def passes_through(self, i, j, e):
        if self.insubstantial(j) and not (
                self.c[i].get("incorporeal") or self.c[i].get("warp_creature")
                or e.get("force_weapon") or e.get("ffg_hit", {}).get("psychic")):
            return "insubstantial target"
        if self.insubstantial(i) and not self.insubstantial(j) and not e.get("material"):
            return "insubstantial attacker"
        return None

    # PHASE (BC core 21176-21184, OW core 17180-17196, RT core 39095-39103):
    # a Half Action turns it solid or insubstantial. Policy: an insubstantial
    # phaser that has not moved and has a foe in reach turns solid and
    # strikes (a Half Action each, so no Full Action that turn); a solid one
    # that strikes without moving or a Full Action turns insubstantial again.
    def phase_reach(self, i):
        j = self.other(i)
        if j is None or not self.present(j) or self.d[j].hp <= 0:
            return False
        distance = self.distance(i)
        reach = self.s.get("actors", [{}] * len(self.u))[i].get("reach", 5)
        return any(e.get("op") == "profile" and not e.get("material")
                   and distance <= (e.get("max_range", math.inf) if e.get("ranged") else reach)
                   for a in self.rules[i].values() if a.get("time") == "main" for e in a["effects"])

    def phase_hover(self, i, solid):
        """Black Crusade's Incorporeal grants Hoverer (6): its flight
        modifier (group incorporeal.hover) holds only while insubstantial."""
        u = self.u[i]
        if solid:
            kept = [m for m in u["mods"] if m.get("group") == "incorporeal.hover"]
            if kept:
                u["hover_mods"] = kept
                u["mods"] = [m for m in u["mods"] if m.get("group") != "incorporeal.hover"]
        else:
            u["mods"].extend(u.pop("hover_mods", []))

    def phase_start(self, i):
        u = self.u[i]
        if (self.c[i].get("incorporeal") != "phase" or u.get("solid") or getattr(self, "moved", False)
                or self.disabled(i) or not self.phase_reach(i)):
            return
        u["solid"] = True
        u["phased"] = True
        self.phase_hover(i, True)
        self.events.append(dict(actor=i, phase="solid"))

    def phase_end(self, i):
        u = self.u[i]
        if self.c[i].get("incorporeal") != "phase" or u.pop("phased", False) or not u.get("solid"):
            return
        if getattr(self, "moved", False) or self.disabled(i) or any(
                e.get("actor") == i and e.get("time") == "main"
                and self.rules[i].get(e.get("ability"), {}).get("full_round") for e in self.events):
            return
        u.pop("solid")
        self.phase_hover(i, False)
        self.events.append(dict(actor=i, phase="insubstantial"))

    def fear_upkeep(self, j):
        """40K Fear (reference/wh40k_shock_table.json), at the start of j's
        Turn: a shocked creature tries to Snap Out of It (a Willpower Test;
        a pass ends the effects that last until then), then faces the most
        fearsome foe it sees, once each degree of Fear: a Willpower Test at
        0/-10/-20/-30, failed, rolls d100 + 10 per Degree of Failure on the
        Shock Table. A Battle-Brother does not roll: -10 per degree of Fear
        on his Willpower Tests while such a foe stands (DEATHWATCH core
        pp. 277-278). Each roll faces the Fear source (roster.Turn.pair), so
        a creature without characteristics saves against it."""
        prior = getattr(self, "pair", None)
        try:
            self.fear_tests(j)
        finally:
            self.pair = prior

    def warp_upkeep(self, i):
        """WARP_INSTABILITY (DW core 14094-14103; DH, RT, OW and BC the same
        trait): a creature that takes Damage and deals none to another
        creature by the end of its next Turn makes a Willpower Test; failed,
        it takes 1 Damage (1d5 in Black Crusade) plus 1 a Degree of Failure,
        past armour and Toughness, at the card's damage scale, and is cast
        back into the warp when that reaches its Wounds (the critical_damage
        line). Taken at the end of each step: whoever lost hit points in it
        took Damage; any other creature's loss in i's step is Damage i
        dealt. The Test's own Damage is not counted again."""
        lost = [k for k in range(len(self.d)) if self.d[k].hp < self.hp_start[k]]
        u = self.u[i]
        if "warp_pending" in u and any(k != i for k in lost):
            del u["warp_pending"]
        spec = self.c[i].get("warp_instability")
        if spec and u.get("warp_pending", u["turns"]) < u["turns"]:
            del u["warp_pending"]
            if self.present(i) and not self.done():
                self.warp_test(i, spec)
        for k in lost:
            if self.c[k].get("warp_instability") and "warp_pending" not in self.u[k] and self.present(k):
                self.u[k]["warp_pending"] = self.u[k]["turns"]
        for k in lost:
            self.bestial_test(k, "injured")

    def presence(self, j, k):
        """DAEMONIC_PRESENCE: the worst penalty among the Daemonic Presences
        j stands in for a k test (each block's own radius, penalty and tests;
        "All enemies" or "All creatures"; the creature's own is not one)."""
        worst = 0
        for s, card in enumerate(self.c):
            p = card.get("daemonic_presence")
            if (not p or s == j or k not in p["tests"] or not self.present(s)
                    or p["enemies"] and j not in self.enemies(s)):
                continue
            if p["range_ft"] is not None and self.pair_distance(j, s) > p["range_ft"]:
                continue
            worst = min(worst, p["modifier"])
        return worst

    def mob_bonus(self, j, kind):
        """MOB_RULE (OW core 39239-39247; DH, RT and DW the same): +10 on a
        Willpower Test to resist Fear or Pinning for every other allied Ork
        (for a Gretchin, every other Gretchin) within 10 m."""
        spec = self.c[j].get("mob_rule")
        if not spec or kind not in MOB_KINDS:
            return 0
        foes = self.enemies(j)
        return spec["bonus"] * sum(
            1 for s, card in enumerate(self.c)
            if s != j and s not in foes and self.present(s)
            and (card.get("mob_rule") or {}).get("kin") == spec["kin"]
            and self.pair_distance(j, s) <= spec["range_ft"])

    def pain_scan(self, mark):
        """POWER THROUGH PAIN (Rogue Trader: The Soul Reaver 9365-9393):
        each holder gains one Pain Token when, since ``mark`` (the event
        count and every creature's HP), one or more living creatures within
        its range were killed, Stunned, took Critical Damage, suffered Blood
        Loss or failed a Fear or Pinning Test: at most one token for the
        turn's upkeep and one for its actions. Eight tokens buy a Fate Point
        (a re-roll) for the fight. Returns the next mark."""
        start, hp = mark
        hurt = set()
        for e in self.events[start:]:
            if "critical_damage" in e:
                hurt.add(e["target"])
            if "critical_stunned" in e or "blood_loss" in e:
                hurt.add(e["actor"])
            if "stunned_rounds" in e or (e.get("kind") in ("fear", "pinning")
                                         and e.get("result") == "failure" and "tester" in e):
                hurt.add(e["tester"])
        hurt |= {k for k in range(len(self.d)) if hp[k] > 0 >= self.d[k].hp}
        hurt = [k for k in sorted(hurt) if suffers(self.c[k])]
        for h, card in enumerate(self.c):
            spec = card.get("power_through_pain")
            if not spec or not self.present(h) or not any(
                    k != h and self.pair_distance(h, k) <= spec["range_ft"] for k in hurt):
                continue
            u = self.u[h]
            u["pain_tokens"] = u.get("pain_tokens", 0) + 1
            self.events.append(dict(actor=h, pain_tokens=u["pain_tokens"]))
            if u["pain_tokens"] >= 8:
                u["pain_tokens"] -= 8
                u["pain_fate"] = u.get("pain_fate", 0) + 1
                u["mods"] = [m for m in u["mods"] if m["group"] != "pain.fate"]
                u["mods"].append(dict(stat="fate", value=u["pain_fate"], group="pain.fate",
                                      until="encounter", expiry=0))
                self.events.append(dict(actor=h, pain_fate=u["pain_fate"]))
        return len(self.events), [d.hp for d in self.d]

    def synapse(self, j):
        """SYNAPSE (DW core 13954-13962): a Tyranid within Willpower Bonus x
        10 metres of another present, non-hostile Synapse Creature is
        Fearless and free of its Instinctive Behaviour."""
        if not self.c[j].get("tyranid"):
            return False
        foes = self.enemies(j)
        return any(
            s != j and s not in foes and self.present(s) and "synapse" in card
            and self.pair_distance(j, s) <= card["synapse"]["range_ft"]
            for s, card in enumerate(self.c))

    def instinct_upkeep(self, j):
        """INSTINCTIVE BEHAVIOUR (DW core 13706-13741), at the start of j's
        Turn. Without Synapse, Feed is Fearless and Frenzied (FRENZIED);
        Lurk flees to find shelter. Under Synapse, the Frenzy ends."""
        instinct = self.c[j].get("instinct")
        if not instinct or not self.present(j) or self.done():
            return
        u = self.u[j]
        frenzied = any(m["group"] == "instinct.feed" for m in u["mods"])
        if self.synapse(j):
            if frenzied:
                u["mods"] = [m for m in u["mods"] if m["group"] != "instinct.feed"]
                self.sync_scores(j)
                self.events.append(dict(actor=j, instinct=instinct, synapse=True))
            return
        if instinct == "lurk":
            u["conceded"] = True
            self.events.append(dict(actor=j, instinct="lurk", flees=True))
        elif not frenzied:
            have = self.c[j].get("characteristics", {})
            for stat, value in FRENZIED:
                # A characteristic the creature lacks ("-") stays absent.
                if stat.startswith("char.") and type(have.get(stat[5:])) is not int:
                    continue
                u["mods"].append(dict(stat=stat, value=value, group="instinct.feed",
                                      until="encounter", expiry=0))
            self.sync_scores(j)
            self.events.append(dict(actor=j, instinct="feed", frenzied=True))

    def bestial_test(self, j, why):
        """BESTIAL (BC core 20775-20782; DH, RT, DW and OW the same): unless
        starving or desperate, a Willpower Test when frightened, startled or
        injured; failed, it flees, out of the fight. Taken at the end of a
        step in which it lost hit points, and after a failed Fear test."""
        if not self.c[j].get("bestial") or not self.present(j) or self.done():
            return
        event = dict(actor=j, tester=j, test="wp", kind="bestial", modifier=0, bestial=why)
        if not self.testable(j, "wp"):
            event["result"] = "missing wp"
            self.events.append(event)
            return
        passed = self.d100_roll(j, "wp", "bestial", 0, "tens", event)[0]
        self.events.append(event)
        if not passed:
            self.u[j]["conceded"] = True
            self.events.append(dict(actor=j, flees=True))

    def warp_test(self, i, spec):
        event = dict(actor=i, tester=i, test="wp", kind="warp_instability", modifier=0)
        if not self.testable(i, "wp"):
            event["result"] = "missing wp"
            self.events.append(event)
            return
        passed, degrees, _, _ = self.d100_roll(i, "wp", "warp_instability", 0, "tens", event)
        self.events.append(event)
        if passed:
            return
        wounds = self.critical_roll(spec["dice"]) + degrees
        hp = wounds * self.c[i].get("damage_scale", 1)
        crit = self.c[i].get("critical_damage")
        line = crit["levels"] * crit["hp_per_level"] if crit else 0
        if hp >= self.d[i].hp - line:
            self.d[i].hp = 0
            self.events.append(dict(actor=i, warp_banished=wounds))
        else:
            self.d[i].hp -= hp
            self.events.append(dict(actor=i, warp_damage=wounds, damage=hp, hp=self.d[i].hp))

    def snap_out(self, j):
        """Snap Out of It (DEATHWATCH core p. 278): at the start of its Turn,
        before it is known whether it can act, a shocked creature takes a
        Willpower Test; a pass ends the effects that last until then and it
        may act normally this Turn."""
        u = self.u[j]
        if not self.present(j) or self.done() or u.get("shock_turn") == u["turns"] or not any(
                m["group"] == "40k.shock.snap" for m in u["mods"]):
            return
        prior = getattr(self, "pair", None)
        try:
            event = dict(actor=j, tester=j, test="wp", kind="snap_out", modifier=0)
            source = u.get("shock_source", j)
            self.pair = {j: source, source: j}
            passed = (not self.testable(j, "wp")
                      or self.d100_roll(j, "wp", "snap_out", 0, "tens", event)[0])
            self.events.append(event)
            if passed:
                u["mods"] = [m for m in u["mods"] if m["group"] != "40k.shock.snap"]
                self.sync_scores(j)
                after = u.pop("shock_after", None)
                if after:
                    self.shock_row(j, source, after)
        finally:
            self.pair = prior

    def fear_tests(self, j):
        if not self.present(j) or self.done():
            # Killed at this turn's start (critical_upkeep), or the fight
            # is over: no Fear to face.
            return
        u = self.u[j]
        sees = getattr(self, "sees", lambda a, b: True)
        sources = [k for k in self.enemies(j) if self.present(k) and self.c[k].get("fear")
                   and not self.d[k].incapacitated and sees(j, k)]
        rating = max((self.c[k]["fear"] for k in sources), default=0)
        if self.c[j].get("battle_brother"):
            u["mods"] = [m for m in u["mods"] if m["group"] != "40k.fear.battle_brother"]
            if rating:
                u["mods"].append(dict(stat="test.wp", value=-10 * rating, until="encounter",
                                      group="40k.fear.battle_brother", expiry=0))
            if rating != u.get("fear_faced", 0):
                u["fear_faced"] = rating
                self.events.append(dict(actor=j, battle_brother_fear=rating))
            return
        if rating <= u.get("fear_faced", 0):
            return
        u["fear_faced"] = rating
        source = min((k for k in sources if self.c[k]["fear"] == rating))
        modifier = fear_modifier(rating)
        event = dict(actor=source, tester=j, test="wp", kind="fear", modifier=modifier, fear=rating)
        if "fear" in self.c[j].get("effect_immunities", []):
            event["result"] = "immune"
            self.events.append(event)
            return
        if not self.testable(j, "wp"):
            event["result"] = "missing wp"
            self.events.append(event)
            return
        self.pair = {j: source, source: j}
        success, degrees, _, _ = self.d100_roll(j, "wp", "fear", modifier, "tens", event)
        self.events.append(event)
        if success:
            return
        roll = self.die(100) + 10 * degrees
        row = next(r for r in shock_table() if r["min"] <= roll <= r["max"])
        u.update(shock_turn=u["turns"], shock_source=source)
        self.events.append(dict(actor=j, shock=roll, result=row["summary"]))
        self.shock_row(j, source, row)
        self.bestial_test(j, "frightened")

    def shock_rounds(self, n):
        """A Shock Table duration: rounds, or dice with a bonus ("1d5+1")."""
        dice, _, plus = str(n).partition("+")
        return self.critical_roll(dice) + int(plus or 0)

    def shock_row(self, j, source, row):
        """Apply one Shock Table result (or its "after" part) to j."""
        u = self.u[j]
        held = 0
        if "half_actions" in row:
            if row["half_actions"] == "snap":
                u["mods"].append(dict(stat="half_actions", value=1, group="40k.shock.snap",
                                      until="encounter", expiry=0))
                self.events.append(dict(actor=j, half_actions="snap"))
            else:
                self.events.append(dict(actor=j, half_actions=self.critical_mod(
                    j, "half_actions", 1, row["half_actions"])))
        if "penalty" in row:
            # -10 (or -20) on all tests: the d100 tests, the d20 attack and
            # the d20 Parry and Dodge (the idiom table's steps).
            value = row["penalty"]["value"]
            group = "40k.shock.snap" if row["penalty"]["until"] == "snap" else "40k.shock"
            for stat, v in (("test.all", value), ("accuracy", test_modifier_d20(value)),
                            ("defense", value // 10), ("dodge", value // 10)):
                u["mods"].append(dict(stat=stat, value=v, group=group, until="encounter", expiry=0))
            self.sync_scores(j)
            self.events.append(dict(actor=j, test_penalty=value, tests="all",
                                    rounds=row["penalty"]["until"]))
        if row.get("no_approach"):
            # Cannot approach the source; the row's own penalty stands for
            # the 3.5e frightened -2 (Turn.mod skips 40k.shock groups).
            u["mods"].append(dict(stat="frightened_source", value=source, until="encounter",
                                  group="40k.shock.snap" if row["no_approach"] == "snap" else "40k.shock",
                                  expiry=0))
        for key, stat in (("no_actions", "ffg_stunned"), ("wild", "wild_attack")):
            if key not in row:
                continue
            if row[key] == "snap":
                u["mods"].append(dict(stat=stat, value=1, group="40k.shock.snap",
                                      until="encounter", expiry=0))
                rounds = "snap"
            else:
                rounds = self.critical_mod(j, stat, 1, self.shock_rounds(row[key]))
                if key == "no_actions":
                    held = rounds
            self.events.append(dict(actor=j, shocked=key, rounds=rounds))
        if row.get("prone"):
            u["prone"] = True
            self.events.append(dict(actor=j, knocked_prone=True))
        if row.get("drop_weapon"):
            # Picking it up again takes the first Turn after it can act.
            self.critical_mod(j, "weapon_dropped", 1, held + 1)
            self.events.append(dict(actor=j, drops_weapon=True))
        if "after" in row:
            u["shock_after"] = row["after"]
        if "test" in row:
            spec = row["test"]
            event = dict(actor=j, tester=j, test=spec["stat"], kind="shock", modifier=spec["modifier"])
            passed = (not self.testable(j, spec["stat"])
                      or self.d100_roll(j, spec["stat"], "shock", spec["modifier"], "tens", event)[0])
            self.events.append(event)
            self.shock_row(j, source, spec["pass" if passed else "fail"])
        if row.get("catatonic") and not u["conceded"]:
            u["conceded"] = True
            self.events.append(dict(actor=j, unconscious="catatonic"))
        if row.get("dies"):
            self.d[j].hp = 0
            self.events.append(dict(actor=j, fear_death=True))

    def critical_upkeep(self, j):
        """Start of j's turn: Blood Loss (10% death a Round, DEATHWATCH core
        p. 260) and the Critical Effects that risk death or more Damage while
        the creature keeps fighting (Impact Body 7, Rending Body 7)."""
        if not self.present(j) or self.done() or self.d[j].hp <= 0:
            return
        for stat, reason in (("blood_loss", "blood loss"), ("death_chance", "critical injury")):
            chance = 10 if stat == "blood_loss" and self.mod(j, stat) > 0 else (
                self.mod(j, stat) if stat == "death_chance" else 0)
            if chance > 0:
                face = self.die(100)
                event = dict(actor=j, death_check=reason, chance=chance, roll=face)
                if face <= chance:
                    event["dies"] = True
                self.events.append(event)
                if face <= chance:
                    self.d[j].hp = 0
                    return
        spill = self.u[j].get("wound_chance")
        if spill:
            face = self.die(100)
            event = dict(actor=j, wound_check=spill["percent"], roll=face)
            dealt = 0
            if face <= spill["percent"]:
                dice, faces = (int(x) for x in spill["damage"].split("d"))
                dealt = CRITICAL_DAMAGE_SCALE * sum(self.die(faces) for _ in range(dice))
                event["damage"] = dealt
            self.events.append(event)
            if dealt:
                self.d[j].take_packet(dealt)
                self.forty_k_critical(j, j, "rending", "body")
                self.survive(j)

    def displace_ground(self, i, j, feet, details):
        return False

    def apply_ffg_stun(self, j, rounds):
        if self.mod(j, "stun_resist") > 0:
            res = dict(actor=j, tester=j, test="t", kind="iron_jaw", modifier=0)
            if not self.testable(j, "t"):
                res["result"] = "missing Toughness"
                self.events.append(res)
            else:
                passed, _, _, _ = self.d100_roll(j, "t", "iron_jaw", 0, "tens", res)
                self.events.append(res)
                if passed:
                    return
        unit = self.u[j]
        current = j == self.i and self.s.get("stun_duration") == "current"
        expiry = mod_expiry(unit["turns"], rounds, "end", current)
        previous = next((m for m in unit["mods"] if m["group"] == "40k.stunned"), None)
        if previous is None:
            unit["mods"].append(dict(stat="ffg_stunned", value=1, group="40k.stunned", until="end", expiry=expiry))
        else:
            previous["expiry"] = max(previous["expiry"], expiry)

    def snare(self, i, j, rating):
        event = dict(actor=i, tester=j, test="ag", kind="snare_initial", snare=rating)
        if not self.testable(j, "ag"):
            event["result"] = "missing Agility"
        else:
            success, _, _, _ = self.d100_roll(j, "ag", "snare_initial", -10 * rating, "tens", event)
            if not success:
                self.u[j]["snare"] = max(rating, self.u[j].get("snare", 0))
        self.events.append(event)

    def snare_escape(self, i, choice):
        rating = self.u[i]["snare"]
        event = dict(actor=i, tester=i, test=choice, kind="snare_escape", snare=rating, time="main")
        success, _, _, _ = self.d100_roll(i, choice, "snare_escape", -10 * rating, "tens", event)
        self.events.append(event)
        if success:
            del self.u[i]["snare"]

    def d100_test(self, i, j, e):
        """A d100 test by j (D100_TEST); outcomes act from i."""
        if e.get("kind") == "unsettling" and not self.sees_unsettling_source(j, i):
            return
        style = e.get("dos", "tens")
        event = dict(actor=i, tester=j, test=e["stat"])
        if "kind" in e:
            event["kind"] = e["kind"]
        success, degrees, target, face = self.d100_roll(
            j, e["stat"], e.get("kind"), e.get("modifier", 0), style, event, "", e.get("fail_on", 101))
        if "opposed" in e:
            o = e["opposed"]
            k = self.other(i)
            event["opponent"] = k
            won, against, other_target, other_face = self.d100_roll(
                k, o["stat"], o.get("kind"), o.get("modifier", 0), style, event, "opposed_")
            if success and won:
                mine = (degrees, self.characteristic(j, e["stat"]) // 10, -(face or 0))
                theirs = (against, self.characteristic(k, o["stat"]) // 10, -(other_face or 0))
                success = mine > theirs
            else:
                success = success and not won
            event["winner"] = j if success else (k if won else None)
        self.events.append(event)
        for sub in e.get("effects" if success else "fail", []):
            self.effect(i, sub)
        if e.get("retest") and not success:
            # RETEST: keys in sorted order, as the kernel's records print.
            groups = [m["group"] for m in e["fail"]]
            record = dict(dos=style, groups=groups, **({"kind": e["kind"]} if "kind" in e else {}),
                          modifier=e.get("modifier", 0), source=i, stat=e["stat"])
            kept = [r for r in self.u[j].get("retests", []) if r["groups"] != groups]
            self.u[j]["retests"] = kept + [record]
        chosen = tier(e.get("degrees" if success else "fail_degrees"), degrees)
        for sub in chosen["effects"] if chosen else ():
            self.effect(i, sub)

    def power_roll(self, i, e):
        """The Dark Heresy Power Roll (POWER_ROLL)."""
        n, faces = (int(x) for x in e["dice"].split("d"))
        rolls = [self.die(faces) for _ in range(n)]
        total = sum(rolls) + e.get("bonus", 0)
        success = total >= e["threshold"]
        event = dict(actor=i, power_roll=rolls, total=total, threshold=e["threshold"],
                     result="manifested" if success else "failed")
        steps = 0
        if success and "step" in e:
            steps = (total - e["threshold"]) // e["step"]
            event["overbleed"] = steps
        self.events.append(event)
        for sub in e.get("effects" if success else "fail", []):
            self.effect(i, sub)
        chosen = tier(e.get("degrees") if success else None, steps)
        for sub in chosen["effects"] if chosen else ():
            self.effect(i, sub)

    def deathblow(self, j):
        """DEATHBLOW: creature j, just slain by a melee strike or a Stomp,
        strikes once with its card's deathblow ability before it falls."""
        self.u[j]["deathblow_used"] = True
        rule = self.c[j]["abilities"][self.c[j]["deathblow"]]
        strike = next(x for x in rule["effects"] if x.get("op") == "profile" and not x.get("ranged"))
        strike = {k: v for k, v in strike.items() if k not in ("offsets", "paid_slot")}
        old_window, old_blow = self.window, getattr(self, "last_blow", False)
        self.last_blow = True
        try:
            self.profile(j, strike)
        finally:
            self.window, self.last_blow = old_window, old_blow

    def creature_type_gate(self, j, e):
        """only / except / by_type against creature j: (go on, replacement).
        A card is refused when a filter tests what it does not record: its
        creature type. A card without an alignment is neutral on both axes
        (ALIGNMENTS)."""
        card = self.c[j]
        parts = [match_parts(m) for m in [e[k] for k in ("only", "except") if k in e]
                 + list(e.get("by_type", ()))]
        if any(t for t, _ in parts):
            require(card.get("type") is not None,
                    "creature type filter needs the target's creature type")
        if "only" in e and not target_matches(card, e["only"]):
            self.events.append(dict(actor=j, unaffected="only"))
            return False, None
        if "except" in e and target_matches(card, e["except"]):
            self.events.append(dict(actor=j, unaffected="except"))
            return False, None
        for n, branch in enumerate(e.get("by_type", ())):
            if target_matches(card, branch):
                self.events.append(dict(actor=j, by_type=n))
                return False, branch["effect"]
        return True, None

    def extra_hits(self, j, e, event, bonus, dr, dodged=None):
        """EXTRA_HITS: the hits a 40K burst, Twin-linked or Storm weapon adds
        to a strike that landed (DEATHWATCH core: Semi-Auto Burst, one extra
        hit for every two Degrees of Success; Full Auto Burst, one for every
        Degree; both capped by the Rate of Fire; Twin-linked, one more at two
        Degrees; Storm doubles the hits). A Degree is ``per`` points of the
        d20 total over the AC. Each extra hit rolls the weapon's damage again
        (dropped and proven dice included, no Fury or critical) against the
        strike's DR; they stop when the target falls. ``dodged`` is the
        Degrees of a successful Dodge: it negated the first hit and negates
        one more for each Degree (DEATHWATCH core p. 239, Dodging Full Auto
        or Semi-Auto Bursts); the rest land (DODGE_BURST)."""
        spec = e["extra_hits"]
        margin = max(0, event["d20_total"] - event["target_ac"])
        n = min(spec["max"], margin // spec["per"]) if spec["per"] else 0
        if spec["twin"] and margin >= TWIN_LINKED_MARGIN:
            n += 1
        if spec["storm"]:
            n = 2 * (n + 1) - 1
        if dodged is not None:
            event["dodged_hits"] = min(n + 1, dodged + 1)
            n = max(0, n - dodged)
        t = self.d[j]
        hits = []
        for _ in range(n):
            if t.hp <= 0:
                break
            total, rolls, _, sides = f.roll_dice_expr(e["dice"])
            total += bonus
            record = {}
            if e.get("drop_lowest"):
                kept = list(rolls) + [f.roll_die(sides) for _ in range(e["drop_lowest"])]
                dropped = []
                for _ in range(e["drop_lowest"]):
                    dropped.append(kept.pop(kept.index(min(kept))))
                total += sum(kept) - sum(rolls)
                rolls = kept
                record["dropped_dice"] = dropped
            if e.get("proven"):
                floored = [max(d, e["proven"]) for d in rolls]
                total += sum(floored) - sum(rolls)
                rolls = floored
            if e.get("die_cap"):
                capped = [min(d, e["die_cap"]) for d in rolls]
                total += sum(capped) - sum(rolls)
                rolls = capped
            total *= e.get("scale", 1)
            dr_applied, _, final = f.armor_damage(total, dr, False, 1)
            if self.mod(j, "sovereignty"):
                final = 0
            t.take_packet(self.absorb(j, final))
            hits.append(dict(dmg_rolls=rolls, raw=total, dr=dr_applied, damage=final, **record))
        if hits:
            event["extra_hits"] = hits
            event["damage_dealt"] += sum(h["damage"] for h in hits)
            event["target_hp_after"] = t.hp

    def profile(self, i, e):
        j = self.other(i)
        if "scale_vs" in e:
            # SCALE_VS: the multiplier against a target listing the immunity.
            sv = e["scale_vs"]
            e = {k: v for k, v in e.items() if k != "scale_vs"}
            if sv["immunity"] in self.c[j].get("effect_immunities", ()):
                e["scale"] = sv["scale"]
        if e.get("ranged") and self.mod(i, "pinned") > 0:
            # PINNED: -20 to Ballistic Skill Tests (DEATHWATCH core p. 248).
            e = dict(e, accuracy=e["accuracy"] + PINNED_ACCURACY)
        if not e.get("ranged") and self.mod(i, "blinded") > 0:
            # Blind: -30 to Weapon Skill Tests (DEATHWATCH core p. 260);
            # Blind Fighting halves it (BLIND_PENALTY).
            e = dict(e, accuracy=e["accuracy"] + test_modifier_d20(blind_penalty(self.mod(i, "blind_fighting"))))
        if (self.mod(i, "arm_useless") > 0 and e.get("requires_limb") == "Arm/Weapon Hand"
                and self.c[i].get("blood_for_the_blood_god") != "damage"):
            # A lost or useless weapon arm: the other hand, -20 Weapon Skill
            # (DEATHWATCH core p. 260, Lost Hand).
            e = dict(e, accuracy=e["accuracy"] + test_modifier_d20(-20))
        if "only" in e or "except" in e or "by_type" in e:
            # Disrupt Undead tests the type before its touch attack
            # (TemplePlus Spell135); Searing Light picks its dice by type
            # (Spell412), a diceless choice, so it is made before the roll.
            go, alt = self.creature_type_gate(j, e)
            if not go:
                if alt is not None:
                    self.profile(i, alt)
                return
        t = self.d[j]
        u = self.u[j]
        c = self.c[j]
        if e.get("requires_limb") in self.d[i].crippled:
            return
        offsets = self.profile_offsets(i, e)
        paid = e.get("paid_slot")
        if paid and self.u[i]["left"][paid] > 0:
            self.u[i]["left"][paid] -= 1
            offsets = [0] + offsets
            self.events.append(dict(actor=i, paid_slot=paid))
        applied = False
        original_form = self.u[i].get("form")
        saw_parry = False
        for slot, delta in enumerate(offsets):
            if original_form != self.u[i].get("form"):
                break
            if self.form(i).get("unbalanced"):
                self.u[i]["committed"] = True
            # DEATHBLOW: the falling creature strikes whatever has befallen it.
            if ((self.done() or self.disabled(i)) and not getattr(self, "last_blow", False)
                    or not self.present(j)):
                break
            hp_before = self.d[j].hp
            pool_before, soaked_before = self.temp_hp(j), self.soaked[j]
            amount = self.u[i].get("power_attack", 0)
            if "_cleave_exchange" in e:
                amount = e["_cleave_exchange"]
            elif isinstance(amount, list):
                amount = amount.pop(0) if amount and not e.get("ranged") else 0
            exchange, extra_damage = power_exchange(amount, e)
            substituted = "check_bonus" in e
            if substituted:
                extra_damage = 0
            declaration = e.get("declare")
            if (
                declaration
                and declaration["name"] == "Stunning Fist"
                and i in self.s.get("delay_stun", [])
                and not saw_parry
                and any(later >= delta for later in offsets[slot + 1 :])
                and all(self.u[i]["left"][key] >= n for key, n in declaration["cost"].items())
            ):
                if self.s.get("trace_choices"):
                    self.events.append(
                        dict(
                            actor=i,
                            withheld="Stunning Fist",
                            reason="later comparable attack",
                            slot=slot,
                        )
                    )
                declaration = None
            declared = None
            assessed = self.u[i].get("assessed", {}).get(str(j), {})
            if (
                declaration
                and self.adaptive(i)
                and (
                    [j, declaration["name"]] in self.u[i].get("observed_immunity", [])
                    or declaration.get("immunity") == "stun"
                    and (assessed.get("critical") or "stun" in assessed.get("immunities", []))
                )
            ):
                if self.s.get("trace_choices"):
                    self.events.append(
                        dict(
                            actor=i,
                            withheld=declaration["name"],
                            reason="known immunity on this target",
                        )
                    )
                declaration = None
            if declaration and all(
                self.u[i]["left"][key] >= n for key, n in declaration["cost"].items()
            ):
                for key, n in declaration["cost"].items():
                    self.u[i]["left"][key] -= n
                declared = dict(
                    actor=i,
                    ability=declaration["name"],
                    time="declare",
                    cost=declaration["cost"],
                    result="no trigger",
                )
                self.events.append(declared)
            dream = self.u[i].get("dream", {})
            if dream.get("active") and i == self.i and dream["round"] != self.u[i]["turns"]:
                adapted = self.save(j, "will", 22)
                dream.update(
                    engaged=True,
                    learned=adapted,
                    used=dream["used"] + 1,
                    round=self.u[i]["turns"],
                    precision=adapted and c.get("dex_denial_loss", 0) > 0,
                )
                self.events.append(
                    dict(
                        actor=i,
                        dream_round=dream["used"],
                        adapted=adapted,
                        precision=dream["precision"],
                    )
                )
            old = self.window
            base = c["touch"] if e.get("touch") else t.ac
            stunned = any(m["group"] == "stun.skip" for m in u["mods"])
            denied = (
                c.get("dex_denial_loss", 0) if stunned or self.learned_against(i, j, dream) else 0
            )
            if stunned:
                denied = max(denied, c.get("stunned_dex_loss", 0))
            loses_dodge = stunned or bool(denied)
            dodge_bonus = int(u.get("dodge_target") == i)
            mobility = None
            if e.get("_opportunity") and not loses_dodge:
                try:
                    mobility = self.feat_receipt(j, "Mobility")
                except ValueError:
                    pass
                if mobility:
                    dodge_bonus += 4
            if loses_dodge:
                dodge_bonus = -sum(
                    m["value"]
                    for m in u["mods"]
                    if m["stat"] == "ac" and m["group"] in ("haste.ac", "pearl")
                )
            else:
                dodge_bonus += u.get("expertise", 0)
            cunning = self.cunning(i, j, e)
            ac = (
                base
                + self.mod(j, "ac")
                + dex_ac_delta(c, u["mods"], loses_dodge)
                + dodge_bonus
                - denied
                + ((4 if e.get("ranged") else -4) if u.get("prone") else 0)
            )
            if e.get("armour_piercing") and not e.get("touch"):
                # ARMOUR_PIERCING: off the target's armour, never its touch AC.
                ac -= max(0, min(e["armour_piercing"],
                                 c.get("armor_bonus", c["ac"] - c.get("touch", c["ac"]))))
            focus_penalty = 0
            focus_multiplier = 1
            focus_extra = None
            if "nightmare" in e:
                gate = e["nightmare"]
                face = f.roll_d20()
                # A Concentration check: skill.concentration and skill.* apply.
                skill_mod = self.skill_mod(i, "concentration")
                success = face + gate["concentration"] + skill_mod >= ac
                event = dict(
                    actor=i,
                    target=j,
                    check="Nightmare Blade",
                    face=face,
                    bonus=gate["concentration"],
                    dc=ac,
                    success=success,
                )
                self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
                if success:
                    focus_multiplier = gate["multiplier"]
                    if focus_multiplier == 1:
                        focus_extra = lambda: f.roll_die(6)
                        # A zero binding records retained Dexterity, such as Uncanny Dodge.
                        recorded_loss = c.get("dex_denial_loss")
                        if recorded_loss != 0 and not loses_dodge:
                            dex = c.get("attributes", {}).get("dex", 10)
                            loss = (
                                max(0, (dex - 10) // 2) if recorded_loss is None else recorded_loss
                            )
                            ac -= (
                                loss
                                + dex_ac_delta(c, u["mods"], False)
                                - dex_ac_delta(c, u["mods"], True)
                                + dodge_bonus
                                + sum(
                                    m["value"]
                                    for m in u["mods"]
                                    if m["stat"] == "ac" and m["group"] in ("haste.ac", "pearl")
                                )
                            )
                            loses_dodge = True
                            if not cunning:
                                cunning = self.warblade_bonus(i, "Battle Cunning")
                else:
                    focus_penalty = 2
            dex_denied = self.dex_denied(j, loses_dodge)
            # melee_contact lets a melee-only reaction (a Blocking spell
            # that parries, blocking_cancel) answer the before window too.
            self.window = dict(
                ac=ac,
                ranged=e.get("ranged", False),
                deflectable=e.get("deflectable", False),
                loses_dodge=dex_denied,
                melee_contact=not e.get("ranged"),
            )

            def precision_applies():
                # SRD sneak attack: with precision_when, precision only against
                # a target denied its Dexterity bonus to AC or flanked by i.
                # Flanking is a melee condition (SRD Combat), so a ranged
                # strike counts only the denial.
                return (
                    bool(e.get("precision"))
                    and not t.critical_immune
                    and (
                        e.get("precision_when") != PRECISION_WHEN
                        or dex_denied
                        or (not e.get("ranged") and self.flanks(i, j))
                    )
                )

            def before(x, temp):
                def roll_would_hit(roll_x):
                    hit = roll_x + bonus + e.get("deceptive", 0) >= ac
                    if self.c[i].get("natural_limits"):
                        hit = roll_x == 20 or (roll_x != 1 and hit)
                    return hit

                would_hit = roll_would_hit(x)
                once = (self.mod(i, "reroll_miss_per_round") > 0
                        and not self.u[i].get("miss_reroll_used"))
                if not would_hit and not e.get("ranged") and (once or self.rerolls_misses(i, j)):
                    if once:
                        self.u[i]["miss_reroll_used"] = True
                    reroll = f.roll_d20()
                    self.events.append(dict(actor=i, reroll_miss=True, old_d20=x, d20=reroll))
                    x = reroll
                    would_hit = roll_would_hit(x)
                self.window["would_hit"] = would_hit
                if self.window["would_hit"]:
                    self.fire(j, "before")
                temp.ac = self.window["ac"]
                return x

            method = None
            options = {}

            def rating():
                nonlocal method
                form = self.form(j)
                base, basis = form.get("dodge", c.get("dodge")), "sheet"
                if base is None and "dodge_override" in u:
                    base = u["dodge_override"]["value"]
                    basis = "fixture override: " + u["dodge_override"]["label"]
                primary = None if no_parry else form.get("defense", t.defense_value)
                if e.get("ranged") or (form.get("unbalanced") and u.get("committed")):
                    primary = None
                spare = None if (e.get("ranged") or no_parry) else form.get("spare_defense") or None
                if self.mod(j, "blinded") > 0:
                    # Parry is a Weapon Skill Test: Blind's -30 (BLIND_PENALTY)
                    # on the 3d6 defense, -1 per 10.
                    cut = blind_parry(self.mod(j, "blind_fighting"))
                    primary = None if primary is None else primary - cut
                    spare = None if spare is None else spare - cut
                prior = u["parries"]
                repeat = form.get("repeat", c.get("repeat", 0))
                if base is None:
                    # Missing is not zero. Parry alone answers when it is
                    # available; otherwise the exchange needs a Dodge value.
                    best = max(
                        (b - prior * k for b, k in ((primary, repeat), (spare, c.get("repeat", 0)))
                         if b is not None),
                        default=None,
                    )
                    require(best is not None, f"hybrid Dodge unresolved for {t.name}")
                    method, rating_value, u["parries"] = "Parry", best, prior + 1
                    options.update(dodge="unresolved", parry=best, prior_parries=prior)
                else:
                    floor = base + self.mod(j, "dodge")
                    method, best, rating_value, u["parries"] = f.select_defense(
                        floor, primary, spare, prior, repeat, c.get("repeat", 0),
                    )
                    options.update(dodge=floor, parry=best, prior_parries=prior)
                    if basis != "sheet":
                        options["dodge_basis"] = basis
                return (
                    rating_value
                    - 4 * bool(dream.get("engaged"))
                    + self.mod(j, "defense")
                    + 2 * bool(self.mod(j, "sovereignty"))
                )

            precision = 0
            armour_hit = None
            # DR_BYPASS: entries the strike's properties overcome drop out;
            # a GURPS armor divisor divides what is left.
            standing_dr, overcome = self.dr_parts(j, strike_properties(e, self.u[i]["mods"]))
            divisor = e.get("armor_divisor")

            def location_armour():
                # The target's Armour Points at the hit (a d100 location when
                # they differ by location), after Primitive and Penetration;
                # the strike's DR swaps the body's points for them.
                nonlocal armour_hit
                armour = c.get("armour")
                if armour is None or "ray_cl" in e or "damage_kind" in e:
                    return
                points = armour["points"]
                face = f.roll_die(100) if isinstance(points, dict) else None
                primitive_armour = bool(armour.get("primitive"))
                pen = e.get("pen", 0) if primitive_armour or not e.get("primitive_pen_only") else 0
                location, ap, reference = f.location_armour(
                    points, armour.get("table"), face, pen, bool(e.get("primitive")), primitive_armour)
                loss = self.mod(j, "ap_loss." + (location or "body"))
                if loss:
                    ap = max(0, ap - loss)
                # WARP_WEAPON (DH core 41347-41353, DW core 14104-14110): the
                # attack ignores physical armour unless it is warded against
                # the warp; Toughness and force fields still count.
                warp = e.get("ignore_armour") == "mundane" and not armour.get("warp_warded")
                if warp:
                    ap = 0
                remaining = max(0, standing_dr - reference + ap)
                # Daemonic: the added Toughness Bonus does not count against
                # force, holy and sanctified weapons or a Daemonic attacker
                # (DW core 13526-13528).
                daemonic = c.get("daemonic_toughness")
                bypass = 0
                if daemonic is not None and (e.get("daemonic_bane") or "daemonic_toughness" in self.c[i]):
                    bypass = min(daemonic["bonus"], remaining)
                    remaining -= bypass
                t.dr = divide_dr(remaining, divisor)
                armour_hit = dict(points=ap, dr=t.dr)
                if warp:
                    armour_hit["armour_bypassed"] = True
                if face is not None:
                    armour_hit.update(location=location, location_d100=face)
                if bypass:
                    armour_hit["daemonic_toughness_bypassed"] = bypass

            dropped = []

            def drop_lowest(total, dice):
                # Roll drop_lowest more dice of the same size, then remove
                # the lowest that many times (earliest first on a tie).
                sides = int(e["dice"].split("d", 1)[1].split("+")[0].split("-")[0])
                kept = list(dice) + [f.roll_die(sides) for _ in range(e["drop_lowest"])]
                for _ in range(e["drop_lowest"]):
                    low = kept.index(min(kept))
                    dropped.append(kept.pop(low))
                return total - sum(dice) + sum(kept), kept

            def damage(total, dice):
                nonlocal precision
                if substituted:
                    # Insightful Strike: d20 + Concentration, with its modifiers.
                    check = e["check_bonus"] + self.skill_mod(i, "concentration")
                    location_armour()
                    return (sum(dice) + check) * e.get("scale", 1), dice
                if e.get("drop_lowest"):
                    total, dice = drop_lowest(total, dice)
                if e.get("proven"):
                    floor = e["proven"]
                    floored = [max(d, floor) for d in dice]
                    total += sum(floored) - sum(dice)
                    dice = floored
                if e.get("die_cap"):
                    # 40K Primitive (X): each die above X counts as X.
                    capped = [min(d, e["die_cap"]) for d in dice]
                    total += sum(capped) - sum(dice)
                    dice = capped
                if precision_applies():
                    precision = roll(e["precision"])
                if e.get("best_pair"):
                    alt, faces, _, _ = f.roll_dice_expr(e["dice"])
                    alt += (e.get("bonus", 0) + self.mod(i, "bonus") + strength_damage
                            + extra_damage + cunning)
                    extra = roll(e["precision"]) if precision_applies() else 0
                    self.events.append(
                        dict(actor=i, damage_pairs=[[total, precision], [alt, extra]])
                    )
                    if alt + extra > total + precision:
                        total, dice, precision = alt, faces, extra
                location_armour()
                return total * e.get("scale", 1), dice

            beyond_close = "close_range" in e and self.distance(i) > e["close_range"]

            # Owner ruling 2026-12-07: Punishing +1d6 never reaches
            # substituted (Insightful) damage.
            punishing = (
                not e.get("ranged")
                and "check_bonus" not in e
                and any(m["group"] == "punishing" for m in self.u[i]["mods"])
            )

            def riders():
                packets = []
                parts = list(e.get("riders", []))
                if e.get("_boon_rider"):
                    parts.append(e["_boon_rider"])
                if punishing:
                    parts.append(dict(kind="physical", value="1d6"))
                if precision:
                    parts.append(dict(kind="precision", value=precision))
                if (
                    dream.get("engaged")
                    and dream.get("precision")
                    and i == self.i
                    and not e.get("ranged")
                    and not t.critical_immune
                ):
                    parts.append(dict(kind="precision", value="4d6"))
                    dream["precision"] = False
                if self.mod(i, "sovereignty") and e.get("primary"):
                    parts.append(dict(kind="negative", value="4d6"))
                if hooks.confirmed_crit:
                    parts += crit_rider_parts(e)
                for part in parts:
                    kind = part["kind"]
                    raw = max(0, roll(part["value"]) - int(beyond_close and part is (e.get("riders") or [None])[0]))
                    resistance = self.resistance(j, kind)
                    if part.get("mind_affecting") and (
                        "mind_affecting" in self.c[j].get("effect_immunities", ())
                        or self.c[j].get("type", {}).get("type") in ("undead", "construct", "ooze", "plant", "vermin")
                    ):
                        resistance = "immune"
                    if (
                        kind == "electricity"
                        and resistance == "immune"
                        and e.get("bypass_electric")
                    ):
                        resistance = 0
                    if self.mod(j, "sovereignty") and kind not in ("radiant", "force", "divine"):
                        resistance = "immune"
                    packet = dict(kind=kind, raw=raw, applied=self.typed(j, kind, raw, resistance))
                    if part.get("critical"):
                        packet["critical"] = True
                    packets.append(packet)
                return packets

            phase = max(self.mod(j, "phase"), self.form(j).get("phase", 0))
            ladder = self.c[i].get("fatigue_attack_ladder", [0])
            penalty = (
                0 if e.get("fatigue_exempt") else ladder[min(self.u[i]["fatigue"], len(ladder) - 1)]
            )
            close = int(bool(e.get("point_blank")) and self.distance(i) <= 30)
            melee_penalty = 0
            precise = None
            into_melee = bool(e.get("shoot_into_melee")) and self.target_engaged_in_melee(i, j)
            if into_melee and e.get("precise_shot") is False:
                melee_penalty = 4
            elif into_melee:
                try:
                    precise = self.feat_receipt(i, "Precise Shot")
                except ValueError:
                    melee_penalty = 4
            strength_damage = (0 if substituted
                               else self.ability_damage(i, e) + self.characteristic_damage(i, e))
            bonus = (
                close
                + e["accuracy"]
                - exchange
                - self.u[i].get("expertise", 0)
                + delta
                + self.mod(i, "accuracy")
                + self.mod(i, "accuracy.ranged" if e.get("ranged") else "accuracy.melee")
                + self.ability_attack(i, e)
                - penalty
                - int(beyond_close)
                - melee_penalty
                - focus_penalty
            )

            bonus = e.get("_cleave_bonus", bonus)

            def miss():
                through = self.passes_through(i, j, e) if (
                    self.c[i].get("incorporeal") or self.c[j].get("incorporeal")) else None
                if through:
                    # INCORPOREAL: the blow passes through.
                    self.events.append(dict(actor=i, target=j, passes_through=through))
                    return True
                if self.window.get("cancel", False) or bool(phase and f.roll_die(100) <= phase):
                    return True
                chance = self.concealment(i, j)
                if chance:
                    training = self.mod(i, "blind_fighting")
                    melee = not e.get("ranged")
                    # FFG's training halves the sight penalty. The source edition
                    # specifies whether ranged attacks benefit. It does not add
                    # another roll on top of D&D's corresponding Blind-Fight feat.
                    half = training >= 2 or (training >= 1 and melee)
                    blind_fight = melee and "Blind-Fight" in self.c[i].get("audit_feats", [])
                    reduced = (chance + 1) // 2
                    # If both are present, keep the more effective treatment.
                    use_half = half and (not blind_fight or chance * chance > reduced * 100)
                    if use_half:
                        chance = reduced
                    rolls = [f.roll_die(100)]
                    if rolls[0] <= chance and blind_fight and not use_half:
                        rolls.append(f.roll_die(100))
                    self.events.append(dict(actor=i, concealment=chance, rolls=rolls))
                    if rolls[-1] <= chance:
                        return True
                return self.force_field_miss(i, j, ranged=bool(e.get("ranged")))

            # ALIGNED_DICE: the entries whose alignment the target sets.
            aligned = [x for x in aligned_entries(e, self.u[i]["mods"])
                       if target_matches(c, dict(alignments=x["alignments"]))]
            aligned_rolls = []
            # EXTRA_DICE: untyped entries, the living test known before the roll.
            extras = [x for x in e.get("extra_dice", []) if (not x.get("living") or living(c))
                      and ("within" not in x or self.distance(i) <= x["within"])]
            extra_rolls = []
            extra_hook = focus_extra
            if aligned or extras:
                def extra_hook():
                    total = focus_extra() if focus_extra else 0
                    for x in aligned:
                        raw = roll(x["value"])
                        aligned_rolls.append(dict(alignments=x["alignments"], value=x["value"], raw=raw))
                        total += raw
                    for x in extras:
                        value = x["value"]
                        if x.get("per_multiplier"):
                            if not hooks.confirmed_crit:
                                continue
                            n, sides = value.split("d")
                            value = f"{int(n) * (e.get('multiplier', 2) - 1)}d{sides}"
                        raw = roll(value)
                        extra_rolls.append(dict({k: True for k in EXTRA_FLAGS if x.get(k)},
                                                value=value, raw=raw))
                        total += raw
                    return total

            hooks = f.StrikeHooks(
                before=before,
                favored=bool(self.mod(i, "sovereignty")),
                immune_base=bool(self.mod(j, "sovereignty")),
                natural_limits=self.c[i].get("natural_limits", False),
                confirm=e.get("confirm", 0) + self.mod(i, "confirm"),
                phase_miss=miss,
                riders=(
                    riders
                    if not substituted
                    and (
                        punishing
                        or e.get("riders")
                        or e.get("_boon_rider")
                        or e.get("crit_riders")
                        or e.get("precision")
                        or self.mod(i, "sovereignty")
                        or dream.get("precision")
                    )
                    else None
                ),
                rating=rating,
                damage=damage,
                fury=not substituted and e.get("fury", True),
                nonlethal_base="base" in e.get("nonlethal_packets", []),
                nonlethal_fury="fury" in e.get("nonlethal_packets", []),
                strike_multiplier=focus_multiplier,
                extra_weapon_damage=extra_hook,
                absorb=lambda amount: self.absorb(j, amount),
                ambush=bool(self.mod(i, "ambush") and not substituted
                            and not any(e.get(k) for k in ("spell", "touch", "damage_kind"))
                            and self.declares_unaware(j, i)),
            )
            if "ray_cl" in e:

                def resisted():
                    sr = self.sr(j)
                    if not sr:
                        return False
                    face = f.roll_d20()
                    if self.mod(i, "sovereignty"):
                        face = max(face, f.roll_d20())
                    penetration = self.spell_mod(i, e, "spell_penetration")
                    failed = not f.d20_success(face, face + e["ray_cl"] + penetration, sr, False)
                    event = dict(actor=i, target=j, ray=bool(e.get("ranged")), sr=sr, roll=face, cl=e["ray_cl"],
                                 resisted=failed)
                    self.events.append(dict(event, penetration=penetration) if penetration else event)
                    return failed

                hooks.after_defense = resisted
            w = f.Weapon(
                "profile",
                e["dice"],
                (
                    0
                    if substituted
                    else close + e.get("bonus", 0) + self.mod(i, "bonus") + strength_damage
                    + extra_damage + cunning
                ),
                e.get("critical", 20),
                # Owner ruling 2026-12-07: substituted damage keeps the
                # confirmation, the defense skip and the injury table, but
                # the packet applies once on a critical.
                1 if substituted else e.get("multiplier", 2),
            )
            if "ray_cl" in e or "damage_kind" in e:
                w.ignores_armor = True
            if "damage_kind" in e:
                kind = e["damage_kind"]
                resistance = self.resistance(j, kind)
                if self.mod(j, "sovereignty") and kind != "force":
                    resistance = "immune"
                hooks.base_packet = lambda raw: dict(
                    kind=kind, raw=raw,
                    applied=self.typed(j, kind, raw, resistance),
                )
                hooks.immune_base = False
            elif e.get("cutting_wound"):
                hooks.base_packet = lambda penetrating: dict(
                    kind="cutting", raw=penetrating, applied=penetrating * 3 // 2,
                )
            actor = f.Attacker(self.d[i].name, bab=self.c[i]["bab"], weapon=w)
            old_immune = t.critical_immune
            t.critical_immune = old_immune or self.form(j).get("critical_immune", False)
            was = t.all_out
            ffg_stunned = self.mod(j, "ffg_stunned") > 0
            no_parry = self.mod(j, "frenzied_no_parry") > 0 and self.mod(j, "battle_rage") <= 0
            has_dodge = (
                self.form(j).get("dodge", self.c[j].get("dodge")) is not None
                or "dodge_override" in self.u[j]
            )
            frenzied_no_defense = no_parry and not has_dodge
            t.all_out = was or bool(self.mod(j, "skip")) or ffg_stunned or frenzied_no_defense
            # resolve_strike reads the defender's DR; an active "dr"
            # modifier raises it for this strike only.
            card_dr = t.dr
            t.dr = standing_dr if "ray_cl" in e or "damage_kind" in e else divide_dr(standing_dr, divisor)
            try:
                event = f.resolve_strike(
                    actor,
                    t,
                    f.Strike(t.name, bonus, e.get("deceptive", 0)),
                    f.STANCES["Guarded"],
                    hooks,
                )
            finally:
                t.dr = card_dr
            if ffg_stunned and event.get("defense_note", "").startswith(f"{t.name} is All-Out this round"):
                event["defense_note"] = f"{t.name} is Stunned - no active defenses."
            elif frenzied_no_defense and event.get("defense_note", "").startswith(f"{t.name} is All-Out this round"):
                event["defense_note"] = f"{t.name} is Frenzied - no active defenses."
            if armour_hit is not None:
                event["armour"] = armour_hit
            if overcome and "dr_applied" in event:
                event["dr_overcome"] = overcome
            if divisor is not None and "dr_applied" in event:
                event["armor_divisor"] = divisor
            if aligned_rolls:
                event["aligned_dice"] = aligned_rolls
            if extra_rolls:
                event["extra_dice"] = extra_rolls
                drained = sum(x["raw"] for x in extra_rolls if x.get("drain"))
                healed = min(drained, event["extra_weapon_damage"]["applied"])
                if healed:
                    wielder = self.d[i]
                    wielder.hp, _ = heal_amount(wielder.hp, wielder.max_hp, healed)
                    event["drained"] = healed
            if dropped:
                event["dropped_dice"] = dropped
            if cunning:
                event["battle_cunning"] = cunning
            if mobility:
                event["mobility"] = dict(bonus=4, source=mobility)
            if into_melee:
                event["firing_into_melee"] = dict(
                    penalty=-melee_penalty,
                    precise_shot=precise,
                )
            if u.get("dodge_target") == i and not loses_dodge:
                event["designated_dodge"] = 1
            if exchange:
                event["power_attack"] = dict(
                    penalty=exchange, damage_bonus=extra_damage, category=e["power_category"]
                )
            if method and event.get("defense_rolled"):
                if self.s.get("trace_choices"):
                    event["defense_options"] = options
                saw_parry |= method == "Parry"
                event["active_defense"] = method
                event["defense_note"] = method + " " + event["defense_note"].split(" ", 1)[1]
            if slot in e.get("flurry_slots", []):
                event["flurry"] = True
            boon_hit = e.get("_boon_rider", {}).get("hit_effect") if "dmg_rolls" in event else None
            if boon_hit == "max_hp_loss":
                self.weapon_boon_maximum(j, event)
            if (
                e.get("killing_blow")
                and not e.get("ranged")
                and event.get("d20_raw") == 20
                and event.get("confirmed_crit")
                and event.get("damage_dealt", 0) > 0
                and t.hp > 0
                and (e["killing_blow"] == "heroic"
                     or "killing_blow" not in c.get("effect_immunities", ()))
            ):
                # KILLING_BLOW: a confirmed natural 20 that deals damage slays.
                t.hp = 0
                event["killing_blow"] = True
                event["target_hp_after"] = 0
            if getattr(self, "last_blow", False):
                event["deathblow"] = True
            if e.get("extra_hits") and event.get("result") == "HIT — damage dealt":
                self.extra_hits(j, e, event, w.bonus, armour_hit["dr"] if armour_hit is not None
                                else divide_dr(standing_dr, divisor))
            elif (e.get("extra_hits") and e["extra_hits"]["per"] and event.get("defended")
                  and event.get("active_defense") == "Dodge"):
                # DODGE_BURST: a Dodge against a Semi- or Full Auto Burst
                # negates one hit and one more per Degree of Success (one
                # point of the 3d6 margin: the idiom table's DEFENSE_PER_10).
                self.extra_hits(j, e, event, w.bonus, divide_dr(standing_dr, divisor),
                                dodged=event["defense_target"] - event["defense_total"])
            hp_lost = hp_before - t.hp
            self.survive(j)
            t.all_out = was
            t.critical_immune = old_immune
            reply = self.window.get("reply")
            self.window = old
            self.events.append(event)
            if t.hp < hp_before and t.hp > 0 and "critical_damage" in c:
                self.forty_k_critical(i, j, e.get("damage_type", "impact"),
                                      armour_hit.get("location") if armour_hit else None,
                                      nightmare_bane(e))
                self.survive(j)
            if event.get("defense_rolled") and "casting" in self.u[j]:
                self.u[j]["casting"]["distracted"] = True
            self.struck(i, j, event, e)
            if event.get("defended") and event.get("active_defense") == "Parry" and c.get("power_field_parry"):
                self.power_field(j, i, e)
            displaced = boon_hit == "push_5" and self.weapon_boon_contact(i, j, e)
            if self.adaptive(j):
                u["incoming"] = u.get("incoming", 0) + 1
            if self.form(j).get("limb") in t.crippled:
                self.lost(j, "impaired")
            hit_through = (
                event.get("hit_chassis")
                and not event.get("defended")
                and event.get("result") not in ("phase", "negated after defense")
            )
            if hit_through and e.get("contact"):
                for sub in e["contact"]:
                    if sub["op"] == "frighten" or not self.done():
                        self.effect(i, sub)
            dealt_total = event["damage_dealt"] + event.get("fury", {}).get("bonus_damage", 0)
            damaging = dealt_total > 0
            if hit_through and not self.done():
                if "snare" in e:
                    self.snare(i, j, e["snare"])
                if "stun_test" in e and (not e["stun_test"].get("on_damage") or damaging):
                    self.ffg_stun(i, j, e["stun_test"], dealt_total, nightmare_bane(e))
                if "toxic" in e and (damaging or e["toxic"].get("on_hit")):
                    # TOXIC: one test for each hit that dealt damage (the
                    # Toxic trait: for each hit).
                    extra = [h["damage"] for h in event.get("extra_hits", [])]
                    for dealt in [dealt_total - sum(extra)] + extra:
                        if (dealt > 0 or e["toxic"].get("on_hit")) and not self.done():
                            self.toxic(i, j, e["toxic"], dealt)
                if "toxic_retaliation" in self.c[j] and damaging:
                    # TOXIC_RETALIATION: each hit that dealt the creature Damage.
                    extra = [h["damage"] for h in event.get("extra_hits", [])]
                    for dealt in [dealt_total - sum(extra)] + extra:
                        if dealt > 0 and not self.done():
                            self.toxic_retaliation(i, j, e.get("damage_type", "impact"))
            if declared is not None and not damaging:
                declared["no_trigger_reason"] = (
                    event.get("active_defense", "active defense")
                    if event.get("defended")
                    else (
                        "zero damage"
                        if event.get("result") == "HIT — damage dealt"
                        else event.get("result", "zero damage")
                    )
                )
            if damaging:
                self.s["score"][i] += 1
                drain = e.get("drain_temp_hp")
                if drain:
                    # DRAIN_TEMP_HP: the damage this strike dealt, to hit
                    # points and to the target's temporary hit points.
                    gained = hp_lost + self.soaked[j] - soaked_before
                    if "over" in drain:
                        gained = min(gained, hp_before + pool_before + drain["over"])
                    if gained > 0:
                        self.effect(i, dict(op="mod", stat="temp_hp", value=gained, group=drain["group"],
                                            until="end", turns=drain["turns"]))
                if (t.hp <= 0 and not e.get("ranged") and "deathblow" in c
                        and not u.get("deathblow_used")):
                    self.deathblow(j)
                if (
                    t.hp <= 0
                    and not self.done()
                    and self.after_drop(i, j, dict(e, _cleave_exchange=exchange), bonus)
                ):
                    if declared is not None:
                        declared["no_trigger_reason"] = "target dropped before save"
                    break
                if self.done():
                    if declared is not None:
                        declared["no_trigger_reason"] = "encounter ended before save"
                    break
                if declared is not None:
                    immune = declaration.get("immunity") == "stun" and (
                        old_immune
                        or self.form(j).get("critical_immune")
                        or "stun" in self.c[j].get("effect_immunities", [])
                    )
                    saved = (
                        False if immune else self.save(j, declaration["save"], declaration["dc"])
                    )
                    declared["result"] = "immune" if immune else "saved" if saved else "applied"
                    if immune and self.adaptive(i):
                        self.u[i].setdefault("observed_immunity", []).append(
                            [j, declaration["name"]]
                        )
                    if not immune and not saved:
                        for sub in declaration["effects"]:
                            if (
                                # Owner ruling 2026-12-07: a stun lasts through
                                # the target's next turn; "current" is the
                                # paired comparison.
                                self.s.get("stun_duration", "next_target_end") == "next_target_end"
                                and j == self.i
                                and declaration.get("immunity") == "stun"
                                and sub.get("op") == "mod"
                                and sub.get("target") == "other"
                                and sub.get("until") == "end"
                            ):
                                sub = dict(sub, turns=sub.get("turns", 1) + 1)
                            self.effect(i, sub)
                if not applied or not e.get("once"):
                    for sub in e.get("on_hit", []):
                        if not self.done():
                            self.effect(i, sub)
                    applied = True
                old_window = self.window
                self.window = {"melee_contact": not e.get("ranged")}
                self.fire(j, "hurt")
                self.window = old_window
            elif not event["hit_chassis"]:
                old_window = self.window
                self.window = {"melee_contact": not e.get("ranged")}
                self.fire(j, "miss")
                self.window = old_window
                if reply and not self.disabled(j) and not self.done():
                    blocker = self.power_blocker(j, {"effects": [reply]})
                    if blocker:
                        self.events.append(
                            dict(actor=j, target=i, riposte_skipped=blocker)
                        )
                    else:
                        self.profile(j, reply)
            elif event.get("defended") and event.get("active_defense") == "Parry":
                # PARRIED (40K Counter Attack, owner ruling 2026-12-19 (a)):
                # the defender's window after it Parried the blow.
                old_window = self.window
                self.window = {"melee_contact": not e.get("ranged")}
                self.fire(j, "parried")
                self.window = old_window
            if (event["hit_chassis"] and not event.get("defended") and not e.get("ranged")
                    and not self.done() and not self.disabled(i)):
                # FOLLOW_UP (40K Furious Assault, owner ruling 2026-12-19
                # (a)): the attacker's window after any melee hit that was not
                # Dodged or Parried, damaging or not.
                old_window = self.window
                self.window = {"melee_contact": True}
                self.fire(i, "hit")
                self.window = old_window
            if displaced:
                break

    def after_drop(self, i, j, e, bonus):
        # Two-actor encounters have no second target.
        pass

    def feat_receipt(self, i, name):
        for row in self.s["sheets"][i].get("feat_checks", []):
            if row["name"].casefold() == name.casefold() and row["status"] == "pass":
                return row["sha256"]
        raise ValueError("requires qualified " + name)

    def transition_actions(self, i, name, grip, drop_item=False):
        """Return explicit equipment actions for one form transition.

        Forms opt in to draw and stow timing.  Omitted fields remain free because
        legacy forms do not contain enough source evidence to infer equipment.
        """
        if grip:
            return []
        current = self.form(i)
        target = self.c[i]["forms"][name]
        current_item = current.get("item")
        target_item = target.get("item")
        steps = []
        if current_item != target_item:
            if drop_item:
                require(current_item, "drop requires a held item")
                steps.append(
                    dict(
                        operation="drop",
                        item=current_item,
                        action="free",
                        item_source=current.get("item_source"),
                        action_source=action_evidence("drop an item"),
                    )
                )
            elif current.get("stow_action"):
                steps.append(
                    dict(
                        operation="stow",
                        item=current_item,
                        action=current["stow_action"],
                        item_source=current.get("item_source"),
                        action_source=current.get("stow_source"),
                    )
                )
            if target.get("draw_action"):
                quick = None
                if target["draw_action"] == "move":
                    try:
                        quick = self.feat_receipt(i, "Quick Draw")
                    except ValueError:
                        pass
                if quick:
                    self.events.append(
                        dict(
                            actor=i,
                            quick_draw=target_item,
                            source=quick,
                            item_source=target.get("item_source"),
                            action_source=target.get("draw_source"),
                        )
                    )
                else:
                    steps.append(
                        dict(
                            operation="draw",
                            item=target_item,
                            action=target["draw_action"],
                            item_source=target.get("item_source"),
                            action_source=target.get("draw_source"),
                        )
                    )
        if current.get("switch_main"):
            steps.append(dict(operation="transition", item=target_item, action="main"))
        return steps

    def pay_transition_actions(self, i, steps, spent_main):
        """Conservative non-spatial fallback: move actions consume the main."""
        for step in steps:
            if step["action"] == "free":
                continue
            require(not spent_main, "transition actions unavailable")
            spent_main = True
        return spent_main

    @event_trace.traced
    def run(self, plan):
        i = self.i
        u = self.u[i]
        actor = self.d[i]
        require(not self.done(), "encounter already over")
        # POWER THROUGH PAIN: the events and HP the next scan looks past
        # (the step's, from its start).
        pain = (0, list(self.hp_start))
        if "escape_snare" in plan or "snare" in u:
            require("snare" in u, "no Snare to escape")
            require(all(k == "escape_snare" or (k in ("main", "swift") and v == "pass") for k, v in plan.items()),
                    "Snare allows only an escape attempt")
            scores = self.c[i].get("characteristics", {})
            choice = plan.get("escape_snare")
            if "escape_snare" in plan:
                require(choice in ("s", "ag") and choice in scores,
                        "Snare escape needs declared Strength or Agility")
            elif plan.get("main") != "pass":
                choice = max((k for k in ("s", "ag") if k in scores), key=lambda k: self.characteristic(i, k), default=None)
        else:
            choice = None
        if "purge_group" in plan:
            name = plan.get("main")
            rule = self.rules[i].get(name, {}) if isinstance(name, str) else {}
            effects = [e for e in rule.get("effects", []) if e["op"] == "purge"]
            group = plan["purge_group"]
            require(
                rule.get("time") == "main" and len(effects) == 1
                and isinstance(group, str) and group in effects[0]["groups"],
                "purge choice requires an explicit main action and supported condition",
            )
            self.purge_selection = (i, name, group)
        with f.using_dice(self.die), skill_check.using_dice(self.die):
            if self.round_start():
                for j, unit_state in enumerate(self.u):
                    unit_state.pop("cleave_used", None)
                    if not self.present(j):
                        continue
                    owned = [k for k in self.c[j].get("pools", {}) if self.owns_pool(j, k)]
                    pools = self.c[j].get("pools", {})
                    upkeep = round_upkeep(
                        self.c[j].get("reactions", 1), unit_state.get("opportunity_max", 1),
                        self.d[j].hp, self.d[j].max_hp, self.form(j).get("recovery", 0),
                        [[unit_state["left"][k], pools[k]["max"], pools[k].get("reset", "manual")]
                         for k in owned])
                    if upkeep["restored"]:
                        self.d[j].hp += upkeep["restored"]
                        self.events.append(dict(actor=j, recovery=upkeep["restored"]))
                    unit_state["reactions"] = upkeep["reactions"]
                    unit_state["opportunity_left"] = upkeep["opportunity_left"]
                    for k, n in zip(owned, upkeep["pools"]):
                        unit_state["left"][k] = n
            if not self.present(i):
                self.entangle_tick(i, absent=True)
                self.s["index"] += 1
                return dict(actor=i, absent=True, dice=self.dice, events=self.events)
            dream = u.get("dream", {})
            if dream.get("engaged"):
                dream["active"] = not dream["learned"] and dream["used"] < 3
                dream.update(engaged=False, precision=False)
            if self.adaptive(i):
                incoming = u.pop("incoming", 0)
                u["pressure"] = incoming >= 3
                u["saw_idle"] = u["turns"] > 0 and incoming == 0
            u.pop("flat_footed", None)
            u.pop("expertise", None)
            u.pop("power_attack", None)
            u.pop("miss_reroll_used", None)
            owned = [k for k in self.c[i].get("pools", {}) if self.owns_pool(i, k)]
            pools = self.c[i].get("pools", {})
            upkeep = turn_upkeep(
                u["turns"], bool(u["swift_debt"]),
                [[u["left"][k], pools[k]["max"], pools[k].get("reset", "manual"),
                  pools[k].get("regen", 0)] for k in owned])
            u["turns"] = upkeep["turns"]
            u["parries"] = 0
            u["committed"] = False
            self.expire(i, "start")
            self.swift = upkeep["swift"]
            u["swift_debt"] = upkeep["swift_debt"]
            for k, n in zip(owned, upkeep["pools"]):
                u["left"][k] = n
            recharge_rolls(i, self.rules[i], u, self.events)
            self.snap_out(i)
            cannot_act = (actor.begin_own_turn() or self.helpless(i, ignoring_snare=True)
                          or self.mod(i, "dazed") > 0 or self.mod(i, "ffg_stunned") > 0
                          or bool(self.mod(i, "forgo_turn")))
            skipped = cannot_act or "snare" in u
            if skipped and self.s.get("trace_choices"):
                causes = ["incapacitated"] if actor.incapacitated else []
                if "snare" in u:
                    causes.append("snare")
                causes.extend(
                    m["group"]
                    for m in u["mods"]
                    if m["stat"] in ("skip", "dazed", "ffg_stunned", "forgo_turn") and m["value"] > 0
                )
                self.events.append(dict(actor=i, turn_suppression=sorted(set(causes))))
            if skipped and "casting" in u:
                self.casting_lost(i, "turn lost")
            self.pending_expertise = None
            expertise = integer(
                plan.get("expertise", 0), 0, min(5, max(0, self.c[i].get("bab", 0)))
            )
            if expertise:
                label = plan.get("main")
                require(
                    not skipped and self.rules[i].get(label, {}).get("melee_attack_action"),
                    "Combat Expertise requires a named melee attack action",
                )
                self.pending_expertise = (
                    label,
                    expertise,
                    self.feat_receipt(i, "Combat Expertise"),
                )
            cap = self.c[i].get("per_swing_power_cap")
            maximum = max(0, self.c[i].get("bab", 0))
            if cap is not None:
                maximum = min(maximum, cap)
            amount = plan.get("power_attack", 0)
            if isinstance(amount, list):
                require(cap is not None, "sheet does not grant per-swing Power Attack")
                amount = [integer(n, 0, maximum) for n in amount]
            else:
                amount = integer(amount, 0, maximum)
            if amount:
                require(not skipped, "cannot declare Power Attack on a lost turn")
                receipt = self.feat_receipt(i, "Power Attack")
                u["power_attack"] = deepcopy(amount)
                self.events.append(dict(actor=i, power_attack_declaration=amount, source=receipt))
            self.entangle_tick(i)
            self.start_effects(i)
            hold = u.get("holding")
            if hold:
                target = hold["target"]
                if not self.present(target) or skipped:
                    self.release(i)
                elif hasattr(self, "bind"):
                    self.bind(i, target)
                    self.effect(i, hold["pulse"])
                else:
                    self.effect(i, hold["pulse"])
            self.dot_tick(i)
            self.retest_tick(i)
            self.critical_upkeep(i)
            self.instinct_upkeep(i)
            self.fear_upkeep(i)
            pain = self.pain_scan(pain)
            self.pin_engaged(i)
            if choice and not cannot_act and "snare" in u and not self.done():
                self.snare_escape(i, choice)
            # ON_FIRE: the burning creature's turn went on screaming or on
            # putting the flames out.
            fire_turn = u.pop("fire_turn", False)
            if not skipped and not self.done() and "snare" not in u and not fire_turn:
                spent_main = self.prepare_action(plan)
                desired = plan.get("form", self.form(i).get("auto"))
                if "form" not in plan and actor.hp > self.form(i).get("switch_hp", actor.max_hp):
                    desired = None
                if (
                    "form" not in plan
                    and desired
                    and self.c[i]["forms"][desired].get("limb") in actor.crippled
                ):
                    desired = None
                if desired and desired != u.get("form"):
                    require(desired in self.form(i).get("choices", []), "illegal transition")
                    require(
                        self.c[i]["forms"][desired].get("limb") not in actor.crippled,
                        "form unavailable",
                    )
                    grip = desired in self.form(i).get("grips", [])
                    require(
                        not grip or not ("holding" in u or "held_by" in u),
                        "hands unavailable for grip change",
                    )
                    drop_item = plan.get("drop_item", False)
                    require(type(drop_item) is bool, "drop_item must be boolean")
                    require(not drop_item or not grip, "cannot drop during a grip change")
                    steps = self.transition_actions(i, desired, grip, drop_item)
                    spent_main = self.pay_transition_actions(i, steps, spent_main)
                    interrupted = getattr(self, "transition_interrupted", False)
                    if steps and not interrupted:
                        self.events.append(
                            dict(actor=i, equipment_transition=desired, actions=steps)
                        )
                    if spent_main and not interrupted:
                        require(
                            plan.get("main", "auto") in ("pass", "auto"), "transition spends main"
                        )
                    if not interrupted:
                        self.change(i, desired, "own turn")
                self.phase_start(i)
                self.fire(i, "start")
                for w in ("swift", "main"):
                    if spent_main and w == "main":
                        continue
                    if plan.get(w, "auto") != "pass" and not self.done() and not self.disabled(i):
                        self.fire(i, w, None if plan.get(w) == "auto" else plan.get(w))
                if self.pending_recovery and not self.disabled(i) and not self.done():
                    require(
                        any(e.get("time") == "main" and e.get("actor") == i for e in self.events),
                        "recovery requires a main action",
                    )
                    u["spent"].clear()
                if "casting" in u and u["casting"]["turn"] != u["turns"]:
                    self.casting_lost(i, "no concentration")
                self.fire(i, "end")
                self.phase_end(i)
            self.opposing_windows(i)
            self.expire(i, "end")
            self.pin_escape(i)
            actor.end_own_turn()
            self.warp_upkeep(i)
            self.pain_scan(pain)
        for d, u in zip(self.d, self.u):
            u["native"] = asdict(d)
        self.s["index"] += 1
        return dict(actor=i, skipped=skipped, dice=self.dice, events=self.events)


def step(state, plan=None):
    """Transactional. A rejected declaration leaves the input checkpoint intact."""
    require(
        not set(plan or {}) - {"swift", "main", "form", "power_attack", "expertise", "purge_group", "escape_snare"},
        "unknown action window",
    )
    new = deepcopy(state)
    event = Turn(new, new.get("goal", 0)).run(plan or {})
    return new, event
