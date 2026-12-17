"""Shadow magic mysteries (Tome of Magic), translated by hand from the Codex
text. Parameters: caster level (level), Charisma modifier (key), ranged and
melee touch attack bonuses, Concentration for the casting record. Save DC is
10 + mystery level + key; spell resistance uses the caster level. Each use
spends one "mystery" use from the sheet's pool.
"""

from .dsl import dazed, energy, gap, melee_touch, mod
from .maneuvers import G_ABILITY, G_MOVE, G_INCORPOREAL, G_NO_DAMAGE, ability_damage
from .maneuvers import G_RETALIATE, G_SAVE_MULTI
from .powers import (G_UTILITY, G_CHARM, G_SUMMON, G_DEATH, G_INFO, G_FEAR, G_CONTINUING,
                     G_INCOMPLETE, G_ENERGY_RES)

PROVOKES = "cast a spell (1 action casting time)"
G_NONLETHAL = "needs primitive: nonlethal damage"
G_REFERS = "source: the text defers to another spell's text"
G_SPELLS = "needs primitive: altering, copying or dispelling other spells"
G_SPLIT = "needs primitive: one damage roll split across two energy types"
G_SKILL = "needs primitive: skill, utility or out-of-combat benefit"
G_SHADOW_ELEMENTAL = "needs card: shadow elemental (the summon op needs the summoned creature's card)"
G_PRISON = "needs primitive: imprisonment that blocks line of effect, with a save each round to escape"
SR = "{level}"
RL = "{level}"
ML = "{10*level}"


def dc(lvl):
    return "{" + f"{10 + lvl}+key" + "}"


def mys(lvl, *effects, time="main"):
    rule = dict(time=time, manual=True, cost={"mystery": 1}, effects=list(effects))
    if time == "main":
        rule["provokes"] = PROVOKES
    rule["__level__"] = lvl
    return rule


T = {
    # Converted
    "Caul of Shadow": mys(1, mod("ac", "{min(1+level//6,4)}", turns=ML, until="end",
                                 group="deflection.ac")),
    "Killing Shadows": mys(3, energy("{min(level,10)}d8", save="will", dc=dc(3), half=True,
                                     cone=30, sr=SR)),
    "Mesmerizing Shade": mys(1, dazed(1, save="will", dc=dc(1), sr=SR),
                             mod("accuracy", -1, turns=1, until="end", other=True,
                                 group="mesmerizing.accuracy", sr=SR)),
    "Shadow Hood": mys(0, mod("accuracy", -1, turns=RL, until="end", other=True, save="will",
                              dc=dc(0), group="shadow_hood.accuracy")),
    "Umbral Touch": (mys(3, melee_touch("5d6")),
                     ["slowed on a failed Fortitude save",
                      "the touch lasts 1 minute/level; the engine resolves one touch per casting"]),
    "Reflections of Things to Come": (
        mys(9, mod("ac", 4, turns=ML, until="end", group="insight.ac")),
        ["uncanny dodge", "+10 initiative", "discharge to make a hit miss"]),
    "Dusk and Dawn": (mys(1, dict(op="area", target="other", center="self", radius=20,
                                  rounds="{100*level}", tags=["shadowy"], effects=[])),
                      ["a point in space within close range: centered on the caster",
                       "creatures with darkvision see through the area normally",
                       "lightening a dark area"]),
    "Sight Obscured": mys(0, mod("skill.hide", 5, turns=RL, until="end", group="sight_obscured.hide"),
                          mod("skill.sleight_of_hand", 5, turns=RL, until="end",
                              group="sight_obscured.sleight_of_hand")),
    # The image touches unerringly: no attack roll (abilities ABILITY_DAMAGE).
    "Afraid of the Dark": mys(3, dict(ability_damage("wis", "1d6+{min(level//4,5)}", "will", dc(3), half=True),
                                      sr=True, cl=SR, condition="mind_affecting",
                                      **{"except": {"types": ["undead", "construct"]}})),
    # Gaps
    "Sight Eclipsed": gap(G_SKILL), "Sharp Shadows": gap(G_RETALIATE),
    "Carpet of Shadow": gap("needs primitive: difficult terrain as an effect"), "Black Fire": gap("needs primitive: shapeable area of 5-ft. squares (the engine's persistent area is a radius)"),
    "Clinging Darkness": gap("needs primitive: immobilized condition (Tome of Magic p.140) from an area save"), "Voice of Shadow": gap("needs primitive: command (a one-word compulsion; Will negates) or a 1-round daze limited to undead and constructs, one version per casting"),
    "Congress of Shadows": gap(G_UTILITY), "Flicker": gap("needs primitive: teleport as an immediate action (and a 50% miss chance on the one attack it answers)"),
    "Bend Perspective": gap(G_INFO), "Piercing Sight": gap("needs primitive: see invisibility and darkvision granted by an effect"),
    "Shadow Skin": gap(G_INCOMPLETE),
    "Life Fades": gap(G_NONLETHAL), "Flesh Fails": gap(G_NO_DAMAGE + "; the ability chosen per casting"),
    "Thoughts of Shadow": gap(G_ABILITY),
    "Mystic Reflections": gap(G_INFO),
    "Arrow of Dusk": gap(G_NONLETHAL), "Black Candle": gap(G_UTILITY),
    "Liquid Night": gap(G_UTILITY), "Umbral Hand": gap(G_REFERS),
    "Widened Eyes": gap(G_INFO), "Warp Spell": gap(G_SPELLS), "Echo Spell": gap(G_SPELLS),
    "Flood of Shadow": gap("needs primitive: a Spellcraft check to cast spells in an area"),
    # abilities TEMP_HP. Hit Dice of the subject: the sheet's "hd" parameter.
    "Bolster": (mys(4, mod("temp_hp", "{min(5*hd,75)}", turns="{100*level}", until="end",
                           group="bolster.temp_hp")),
                ["creature touched: the rule bolsters the caster"]),
    "Languor": gap(G_REFERS), "Shadow Investiture": (mys(6, mod("resist.cold", 15, turns=RL, until="end", group="shadow_investiture.cold"),
                                   mod("evasion", 1, turns=RL, until="end", group="shadow_investiture.evasion")),
                               ["one creature within close range (Fortitude negates): the rule invests the caster",
                                "seeing in darkness, even magical darkness (needs primitive: senses)"]),
    "Shadow Evocation": gap(G_SPELLS), "Feign Life": gap(G_SUMMON),
    "Shadow Evocation, Greater": gap(G_SPELLS), "Step into Shadow": gap(G_MOVE),
    "Pass into Shadow": gap("needs primitive: plane shift (escape, or banish a touched creature)"),
    "Voyage into Shadow": gap(G_UTILITY),
    "Aura of Shade": gap("needs primitive: energy absorption pool (cold, 12 points per caster level) and an extra 1d6 cold on the subject's melee attacks"),
    "Dark Air or Water": gap("needs primitive: control water or control winds (the text defers to those spells)"),
    "Shadow Storm": gap(G_SPLIT), "Shadows Fade": gap(G_SPELLS),
    "Unravel Dweomer": gap(G_SPELLS), "Shadows Fade, Greater": gap(G_SPELLS),
    "Shadow Vision": gap(G_SAVE_MULTI + " (-4 on attacks, saves and checks, and total concealment from the subject)"),
    "Curtain of Shadows": gap("needs primitive: wall effect (blocks line of sight; damage on passing through)"),
    "Unveil": gap("needs primitive: end named conditions on a touched creature (ability damage, blinded, confused, dazed, dazzled, deafened, diseased, exhausted, fatigued, immobilized, nauseated, sickened, stunned, poisoned)"), "Life Fades, Greater": gap(G_NONLETHAL),
    "Flesh Fails, Greater": gap("needs primitive: the ability chosen per casting; one living creature per level in a spread"), "Ephemeral Storm": gap(G_DEATH),
    "Ephemeral Image": gap(G_SUMMON), "Umbral Body": gap(G_INCORPOREAL),
    "Shadow Time": gap("needs primitive: time stop"), "Prison of Night": gap(G_PRISON + " (1d6 cold each round, 1d4 Con damage on a failed escape)"),
    "Tomb of Night": gap(G_PRISON + " (3d6 cold each round, a negative level on a failed escape)"),
    "Consume Essence": gap("needs primitive: instant death (Will negates) and control of the risen creature"),
    "Truth Revealed": gap("needs primitive: true seeing granted by an effect"), "Far Sight": gap(G_INFO), "Dark Soul": gap(G_CHARM),
    "Soul Puppet": gap(G_CHARM), "Shadow Surge": gap(G_CHARM),
    "Summon Umbral Servant": gap(G_SHADOW_ELEMENTAL),
    "Shadow Plague": gap(G_REFERS + " (incendiary cloud, as cold)"),
    "Army of Shadow": gap(G_SHADOW_ELEMENTAL),
}
