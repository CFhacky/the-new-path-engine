"""Tome of Battle maneuvers, translated by hand from the Codex text.

Parameters: the wielded weapon (attack, dice, bonus, critical, multiplier),
the initiator level (level) and the six ability modifiers (str, dex, con,
int, wis, cha). A few rows name a skill bonus (jump, sense_motive) or a
ranged attack bonus (ranged). A value is either a rule, a Gap, or a
(rule, [what the rule leaves out]) pair.
"""

from .dsl import (boost, check, counter_ac, counter_replace_ac, dazed, dazzled, dot, energy, gap,
                  heal, hit, melee_touch, mod, ray, stance, strike, stunned, trip)

G_ABILITY = "needs primitive: ability damage or drain"
G_NO_DAMAGE = "needs primitive: touch or ray attack that deals no hit point damage"


def ability_damage(ability, value, save=None, dc=None, half=False):
    """abilities ABILITY_DAMAGE on the struck foe."""
    e = dict(op="ability_damage", ability=ability, value=value, target="other")
    if save:
        e.update(save=save, dc=dc)
        if half:
            e["half"] = True
    return e
G_NEGLEVEL = "needs primitive: negative levels"
G_MOVE = "needs primitive: movement or position in the turn (charge path, move, step, teleport)"
G_ALLY = "needs primitive: allies (the effect only helps or targets allies)"
G_DR = "needs primitive: temporary damage reduction"
G_BOOST_RIDER = "needs primitive: boost that adds damage or effects to later attacks this turn"
G_TRIGGER = "needs primitive: trigger on an event the engine has no window for"
G_REACH = "needs primitive: reach or size change"
G_MISS = "needs primitive: miss chance on the target's own attacks"
G_SENSES = "needs primitive: senses, climbing or non-combat movement"
G_COMBAT_MANEUVER = "needs primitive: bull rush, overrun, grapple or sunder"
G_CHECK_AC = "needs primitive: a check against the target's AC"
G_FLATFOOT = "needs primitive: flat-footed (lose Dex to AC) as an effect"
G_ACTION_LOSS = "needs primitive: losing one kind of action (standard, move, full attack, AoO)"
G_SAVE_MULTI = "needs primitive: one saving throw gating several modifiers"
G_CONDITIONAL = "needs primitive: bonus conditioned on the opponent (alignment, size, footing, creature type)"
G_REROLL = "needs primitive: reroll or fixed result for attacks and checks"
G_CRIT = "needs primitive: critical-hit trigger or immunity"
G_INIT = "needs primitive: initiative change"
G_CHAIN = "needs primitive: attack chain that stops at the first miss"
G_REDIRECT = "needs primitive: redirect an attack to another creature"
G_INCORPOREAL = "needs primitive: incorporeal or total concealment"
G_TRAMPLE = "needs primitive: area of continuing damage (walls, zones)"
G_RETALIATE = "needs primitive: unlimited no-action retaliation damage when struck in melee (free hurt-window effects need a limit)"

CHARGE = mod("ac", -2, until="start", group="charge.ac")   # PH 154: -2 AC until your next turn

M = {
    "Absolute Steel Stance": gap(G_MOVE),
    # Damage reduction 20/adamantine for 1 round when the attack hits
    # (abilities DR_MOD with its DR_BYPASS label).
    "Adamantine Bones": strike(hit(on_hit=[dict(mod("dr", 20, group="adamantine_bones.dr"), dr_bypass="adamantine")])),
    "Adamantine Hurricane": (strike(hit(acc=4, offsets=[0, 0])),
                             ["every adjacent foe: one foe in a duel"]),
    "Ancient Mountain Hammer": (strike(hit(extra="12d6")), ["overcomes DR and hardness"]),
    "Assassin’s Stance": gap("needs primitive: stance granting sneak attack dice"),
    "Aura of Chaos": gap("needs primitive: exploding damage dice"),
    "Aura of Perfect Order": gap(G_REROLL),
    "Aura of Triumph": gap(G_CONDITIONAL),
    "Aura of Tyranny": gap(G_ALLY),
    "Avalanche of Blades": gap(G_CHAIN),
    "Baffling Defense": counter_replace_ac("{dice(1,20,sense_motive)}"),
    "Balance on the Sky": (stance(flight=30), ["air walk at land speed: a 30 ft. fly speed"]),
    "Ballista Throw": (strike(trip("{max(str,dex)+4}", energy("6d6"))),
                       ["the melee touch attack before the trip", "60 ft. line throw"]),
    "Battle Leader’s Charge": (strike(hit(acc=2, extra=10), CHARGE, full_round=True),
                               ["charge movement"]),
    "Blistering Flourish": strike(dazzled(turns=10, save="fort", dc="{11+wis}")),
    "Blood in the Water": gap(G_CRIT),
    "Bloodletting Strike": strike(hit(on_hit=[ability_damage("con", 4, "fort", "{15+wis}", half=True)])),
    "Bolstering Voice": gap(G_ALLY),
    "Bonecrusher": (strike(hit(extra="4d6")), ["+10 to confirm criticals on a failed save"]),
    "Bonesplitting Strike": strike(hit(on_hit=[ability_damage("con", 2)])),
    "Boulder Roll": gap(G_COMBAT_MANEUVER),
    "Bounding Assault": (strike(hit(acc=2), full_round=True), ["double move"]),
    "Burning Blade": gap(G_BOOST_RIDER),
    "Burning Brand": gap(G_REACH),
    "Castigating Strike": (strike(hit(extra="8d6", kind="divine", on_hit=[
        mod("accuracy", -2, turns=10, until="end", other=True, save="fort", dc="{17+cha}",
            group="castigating.accuracy")])),
        ["alignment condition (assumed met)", "30 ft. burst on other foes"]),
    "Charging Minotaur": gap(G_COMBAT_MANEUVER),
    "Child of Shadow": gap(G_MOVE),
    "Clarion Call": gap(G_ALLY),
    "Claw at the Moon": gap(G_CHECK_AC),
    "Clever Positioning": gap(G_MOVE),
    "Clinging Shadow Strike": (strike(hit(extra="1d6")), ["20% miss chance on a failed save"]),
    "Colossus Strike": (strike(hit(extra="6d6")), ["hurled 1d4 squares and prone on a failed save"]),
    "Comet Throw": (strike(trip("{max(str,dex)+4}", energy("4d6"))),
                    ["the melee touch attack before the trip", "throw distance"]),
    "Counter Charge": gap(G_COMBAT_MANEUVER),
    "Covering Strike": gap(G_BOOST_RIDER),
    "Crusader’s Strike": (strike(hit(on_hit=[heal("{dice(1,6,min(level,5))}")])),
                          ["alignment condition (assumed met)", "may heal an ally instead"]),
    "Crushing Weight of the Mountain": gap(G_COMBAT_MANEUVER),
    "Dance of the Spider": gap(G_SENSES),
    "Dancing Blade Form": gap(G_REACH),
    "Dancing Mongoose": (boost(mod("extra", 1, until="end", group="mongoose.extra")),
                         ["one extra attack with a second weapon"]),
    "Daunting Strike": gap(G_SAVE_MULTI),
    "Dazing Strike": strike(hit(on_hit=[dazed(save="fort", dc="{15+str}")])),
    "Death From Above": (strike(check(20, "{jump}", hit(extra="4d6"))),
                         ["target flat-footed against the attack", "landing square"]),
    "Death Mark": (strike(hit(on_hit=[energy("6d6", "fire", save="ref", dc="{13+wis}", half=True)])),
                   ["spread radius by size on other creatures"]),
    "Death in the Dark": (strike(hit(on_hit=[energy("5d6"), energy("10d6", save="fort",
                                                                    dc="{17+wis}")])),
                          ["only against creatures vulnerable to critical hits"]),
    "Defensive Rebuke": gap(G_TRIGGER),
    "Desert Tempest": (strike(hit(), full_round=True), ["movement; one attack per adjacent foe"]),
    "Devastating Throw": (strike(trip("{max(str,dex)+4}", energy("2d6"))),
                          ["the melee touch attack before the trip", "throw distance"]),
    "Disarming Strike": gap("needs primitive: disarm as an on-hit rider"),
    "Distracting Ember": gap(G_ALLY),
    "Doom Charge": (strike(hit(acc=2, extra="6d6"), CHARGE, full_round=True),
                    ["only against good targets (assumed)", "DR 10/- for 1 round"]),
    "Douse the Flames": gap(G_ACTION_LOSS),
    "Drain Vitality": strike(hit(on_hit=[ability_damage("con", 2, "fort", "{12+wis}")])),
    "Earthstrike Quake": gap("needs primitive: knocked prone on a failed save"),
    "Elder Mountain Hammer": (strike(hit(extra="6d6")), ["overcomes DR and hardness"]),
    "Enervating Shadow Strike": gap(G_NEGLEVEL),
    "Entangling Blade": (strike(hit(extra="2d6")), ["-20 ft. speed"]),
    "Exorcism of Steel": gap(G_COMBAT_MANEUVER),
    "Fan the Flames": strike(ray("6d6", "fire", max_range=30)),
    "Feigned Opening": gap(G_TRIGGER),
    "Feral Death Blow": gap(G_CHECK_AC),
    "Fiery Assault": gap("needs primitive: stance adding typed damage dice to attacks"),
    "Finishing Move": gap("needs primitive: damage conditioned on the target's remaining hit points"),
    "Fire Riposte": (dict(time="hurt", prepared=True, melee_trigger=True,
                          effects=[melee_touch("4d6", "fire")]),
                     ["only a melee or natural weapon hit triggers it (any melee hit in the engine)"]),
    "Firesnake": strike(energy("6d6", "fire", save="ref", dc="{14+wis}", half=True, max_range=60)),
    "Five-Shadow Creeping Ice Enervation Strike": gap("needs primitive: d20 table choosing the effects of a hit"),
    "Flame’s Blessing": gap("needs primitive: Tumble ranks on the sheet (fire resistance 5, 10 or 20 by ranks) and energy immunity at 19 ranks"),
    "Flanking Maneuver": gap(G_ALLY),
    "Flesh Ripper": gap(G_SAVE_MULTI),
    "Foehammer": (strike(hit(extra="2d6")), ["overcomes DR"]),
    "Fool’s Strike": gap(G_REDIRECT),
    "Fountain of Blood": gap(G_TRIGGER),
    "Ghost Blade": gap(G_FLATFOOT),
    "Ghostly Defense": gap(G_REDIRECT),
    "Giant Killing Style": gap("needs primitive: attack and damage bonus against creatures larger than you (size condition)"),
    "Giant’s Stance": gap("needs primitive: weapon damage dice as one size larger"),
    "Girallon Windmill Flesh Rip": gap(G_BOOST_RIDER),
    "Hamstring Attack": (strike(hit(on_hit=[ability_damage("dex", "1d8", "fort", "{17+str}", half=True)])),
                         ["-10 ft. speed for 1 minute, halved on the same save (needs primitive: one save for several effects)"]),
    "Hand of Death": (strike(mod("skip", 1, turns=2, until="end", other=True, save="fort",
                                 dc="{14+wis}", group="paralysis.skip")),
                      ["the melee touch attack before the save", "1d3 rounds taken as 2"]),
    "Hearing the Air": gap("needs primitive: a sense granted by an effect (blindsense 30 ft.); the +5 insight Listen bonus alone would drop the stance's main effect"),
    "Holocaust Cloak": gap(G_RETALIATE),
    "Hunter’s Sense": gap("needs primitive: a sense granted by an effect (scent)"),
    "Hydra Slaying Strike": gap(G_ACTION_LOSS),
    "Immortal Fortitude": gap("needs primitive: cannot be killed by hit point loss"),
    "Inferno Blade": gap(G_BOOST_RIDER),
    # Damage reduction 10/adamantine for 1 round when the attack hits
    # (abilities DR_MOD with its DR_BYPASS label).
    "Iron Bones": strike(hit(on_hit=[dict(mod("dr", 10, group="iron_bones.dr"), dr_bypass="adamantine")])),
    "Iron Guard’s Glare": gap(G_ALLY),
    "Iron Heart Endurance": (dict(time="swift", prepared=True, when="critical_hp",
                                  effects=[heal("{2*level}")]),
                             ["character level taken as initiator level",
                              "usable at one quarter hit points (the engine's threshold), not half"]),
    "Irresistible Mountain Strike": (strike(hit(extra="4d6")),
                                     ["no standard action for 1 round on a failed save"]),
    "Island of Blades": gap(G_ALLY),
    "Law Bearer": (strike(hit(acc=10, extra="4d6"), CHARGE, full_round=True),
                   ["only against chaotic targets (assumed)", "after-hit protection"]),
    "Leading the Charge": gap(G_ALLY),
    "Leaping Dragon Stance": gap(G_SENSES),  # Jump distance and running jumps only
    "Leaping Flame": gap(G_MOVE),
    "Lightning Recovery": gap(G_REROLL),
    "Lightning Throw": (strike(hit(extra="12d6")),
                        ["30 ft. line on other creatures", "Reflex save for half"]),
    "Lingering Inferno": strike(hit(extra="2d6", kind="fire", on_hit=[
        dot("2d6", "fire", rounds=3, group="lingering inferno")])),
    "Lion’s Roar": gap(G_TRIGGER),
    "Manticore Parry": gap(G_REDIRECT),
    "Martial Spirit": gap(G_TRIGGER),
    "Mighty Throw": (strike(trip("{max(str,dex)+4}", energy(0))),
                     ["the melee touch attack before the trip", "throw distance"]),
    "Mind Strike": strike(hit(on_hit=[ability_damage("wis", "1d4", "will", "{14+str}")])),
    "Mirrored Pursuit": gap(G_MOVE),
    "Mithral Tornado": (strike(hit(acc=2)), ["every adjacent foe: one foe in a duel"]),
    "Moment of Alacrity": gap(G_INIT),
    "Mountain Avalanche": gap(G_MOVE),
    "Mountain Hammer": (strike(hit(extra="2d6")), ["overcomes DR and hardness"]),
    "Mountain Tombstone Strike": strike(hit(on_hit=[ability_damage("con", "2d6")])),
    "Obscuring Shadow Veil": (strike(hit(extra="5d6")), ["50% miss chance on a failed save"]),
    "One With Shadow": gap(G_INCORPOREAL),
    "Order Forged from Chaos": gap(G_ALLY),
    "Overwhelming Mountain Strike": (strike(hit(extra="2d6")),
                                     ["no move action for 1 round on a failed save"]),
    "Pouncing Charge": (strike(hit(acc=2, offsets="iterative"), CHARGE, full_round=True),
                        ["charge movement"]),
    "Press the Advantage": gap(G_MOVE),
    "Prey on the Weak": gap(G_TRIGGER),
    "Radiant Charge": (strike(hit(acc=2, extra="6d6"), CHARGE, full_round=True),
                       ["only against evil targets (assumed)", "DR 10/- for 1 round"]),
    "Raging Mongoose": (boost(mod("extra", 1, until="end", group="mongoose.extra")),
                        ["only one of the two extra attacks: the engine grants one"]),
    "Rallying Strike": (strike(hit(on_hit=[heal("{dice(3,6,level)}")])),
                        ["alignment condition (assumed met)", "allies within 30 ft."]),
    "Rapid Counter": gap(G_TRIGGER),
    "Revitalizing Strike": (strike(hit(on_hit=[heal("{dice(3,6,min(level,10))}")])),
                            ["may heal an ally instead"]),
    "Rising Phoenix": (stance(flight=30), ["fly speed equal to land speed (30 ft.)",
                                           "3d6 fire column on a hovering full attack"]),
    "Roots of the Mountain": (stance(dr=2),
                              ["+10 on checks to resist bull rush, overrun, trip and grapple",
                               "-10 on Tumble checks of creatures moving through your threatened area",
                               "the stance ends if you move more than 5 ft."]),
    "Salamander Charge": gap(G_TRAMPLE),
    "Scorpion Parry": gap(G_REDIRECT),
    "Scything Blade": gap(G_TRIGGER),
    "Searing Blade": gap(G_BOOST_RIDER),
    "Searing Charge": (strike(hit(acc=2, extra="5d6", kind="fire"), CHARGE, full_round=True),
                       ["flight while charging"]),
    "Shadow Blade Technique": gap("needs primitive: roll two d20 for one attack and choose (the lower adds 1d6 cold)"),
    "Shadow Blink": gap(G_MOVE),
    "Shadow Garrote": (strike(ray("5d6", max_range=60)),
                       ["flat-footed on a failed save", "no effect on nonliving creatures"]),
    "Shadow Jaunt": gap(G_MOVE),
    "Shadow Noose": (strike(ray("8d6", max_range=60, on_hit=[stunned(save="fort", dc="{16+wis}")])),
                     ["only against a flat-footed target", "no effect on nonliving creatures"]),
    "Shadow Stride": gap(G_MOVE),
    "Shield Block": gap(G_ALLY),
    "Shield Counter": gap("needs primitive: immediate-action shield bash that makes the target's next attack miss"),
    "Shifting Defense": gap(G_MOVE),
    "Soaring Raptor Strike": gap(G_CHECK_AC),
    "Soaring Throw": (strike(trip("{max(str,dex)+4}", energy("8d6"))),
                      ["the melee touch attack before the trip", "throw distance"]),
    "Stalker in the Night": (strike(hit(), full_round=True), ["movement and hiding"]),
    "Stalking Shadow": gap(G_MOVE),
    "Stance of Alacrity": gap("needs primitive: counters without an immediate action"),
    "Stance of Clarity": (stance(ac=2), ["-2 AC against other opponents (none in a duel)"]),
    "Steel Wind": (strike(hit()), ["second attack needs a second foe"]),
    "Step of the Dancing Moth": gap("needs primitive: speed set by an effect (20 ft.) and ignoring terrain within 5 ft. of the ground"),
    "Step of the Wind": gap(G_CONDITIONAL),
    # Damage reduction 5/adamantine for 1 round when the attack hits
    # (abilities DR_MOD with its DR_BYPASS label).
    "Stone Bones": strike(hit(on_hit=[dict(mod("dr", 5, group="stone_bones.dr"), dr_bypass="adamantine")])),
    "Stone Dragon’s Fury": (strike(hit(on_hit=[dict(energy("4d6"), only=dict(types=["construct"]))])),
                            ["objects and sunder",
                             "the extra 4d6 meets damage reduction apart from the weapon damage"]),
    "Stone Vise": (strike(hit(extra="1d6")), ["speed 0 for 1 round on a failed save"]),
    "Stonefoot Stance": gap("needs primitive: AC bonus against creatures larger than you (size condition); the +2 on Strength checks alone would drop it"),
    "Strength Draining Strike": strike(hit(on_hit=[ability_damage("str", 4, "fort", "{13+wis}", half=True)])),
    "Strength of Stone": gap("needs primitive: immunity to critical hits as an effect"),
    "Strike of Righteous Vitality": gap("needs primitive: heal spell (full heal and conditions)"),
    "Strike of the Broken Shield": (strike(hit(extra="4d6")), ["flat-footed on a failed save"]),
    "Sudden Leap": gap(G_MOVE),
    "Supreme Blade Parry": (stance(dr=5),
                            ["no damage reduction against an opponent that catches you flat-footed",
                             "the weapon proficiency requirement"]),
    "Swarm Tactics": gap(G_ALLY),
    "Swarming Assault": gap(G_ALLY),
    "Swooping Dragon Strike": gap("needs primitive: save DC equal to a check result"),
    "Tactical Strike": (strike(hit(extra="2d6")), ["allies' 5-foot steps"]),
    "Tactics of the Wolf": gap(G_ALLY),
    "Thicket of Blades": gap("needs primitive: attacks of opportunity on any movement, including a 5-foot step"),
    "Tide of Chaos": (strike(hit(acc=10, extra="4d6"), CHARGE, full_round=True),
                      ["only against lawful targets (assumed)", "after-hit concealment"]),
    "Time Stands Still": (strike(hit(offsets="iterative"), hit(offsets="iterative"),
                                 full_round=True), []),
    "Tornado Throw": gap(G_MOVE),
    "War Leader’s Charge": (strike(hit(acc=2, extra=35), CHARGE, full_round=True),
                            ["charge movement"]),
    "War Master’s Charge": (strike(hit(acc=4, extra=50), CHARGE, full_round=True),
                            ["allied charges; +2 for the initiator alone"]),
    "White Raven Hammer": strike(hit(extra="6d6", on_hit=[stunned()])),
    "White Raven Strike": (strike(hit(extra="4d6")), ["flat-footed until its next turn"]),
    "White Raven Tactics": gap(G_INIT),
    "Wind Stride": gap(G_MOVE),
    "Wolf Climbs the Mountain": (strike(hit(extra="5d6"), full_round=True),
                                 ["cover while in the target's space"]),
    "Wolf Fang Strike": (strike(hit(acc=-2, offsets=[0, 0])),
                         ["second attack is with the off-hand weapon; same weapon used"]),
    "Wolf Pack Tactics": gap(G_MOVE),
    "Wolverine Stance": gap(G_COMBAT_MANEUVER),
}
