"""Shadow magic mysteries (Tome of Magic), translated by hand from the Codex
text. Parameters: caster level (level), Charisma modifier (key), ranged and
melee touch attack bonuses, Concentration for the casting record. Save DC is
10 + mystery level + key; spell resistance uses the caster level. Each use
spends one "mystery" use from the sheet's pool.
"""

from .dsl import dazed, energy, gap, melee_touch, mod
from .maneuvers import G_ABILITY, G_MOVE, G_TRIGGER, G_INCORPOREAL, G_MISS
from .powers import (G_UTILITY, G_CHARM, G_SUMMON, G_DEATH, G_INFO, G_FEAR, G_CONTINUING,
                     G_INCOMPLETE)

PROVOKES = "cast a spell (1 action casting time)"
G_NONLETHAL = "needs primitive: nonlethal damage"
G_REFERS = "source: the text defers to another spell's text"
G_SPELLS = "needs primitive: altering, copying or dispelling other spells"
G_SPLIT = "needs primitive: one damage roll split across two energy types"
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
    # Gaps
    "Sight Eclipsed": gap(G_INFO), "Sharp Shadows": gap(G_TRIGGER),
    "Carpet of Shadow": gap(G_UTILITY), "Black Fire": gap(G_CONTINUING),
    "Clinging Darkness": gap(G_MOVE), "Voice of Shadow": gap("needs primitive: command (a one-word compulsion; Will negates) or a 1-round daze limited to undead and constructs, one version per casting"),
    "Congress of Shadows": gap(G_UTILITY), "Flicker": gap(G_TRIGGER),
    "Bend Perspective": gap(G_INFO), "Piercing Sight": gap(G_INFO),
    "Dusk and Dawn": gap(G_UTILITY), "Shadow Skin": gap(G_INCOMPLETE),
    "Life Fades": gap(G_NONLETHAL), "Flesh Fails": gap("needs primitive: touch attack without hit point damage (ability damage only)"),
    "Thoughts of Shadow": gap(G_ABILITY), "Afraid of the Dark": gap("needs primitive: halving rolled ability damage (Will half)"),
    "Mystic Reflections": gap(G_INFO), "Sight Obscured": gap(G_MISS),
    "Arrow of Dusk": gap(G_NONLETHAL), "Black Candle": gap(G_UTILITY),
    "Liquid Night": gap(G_UTILITY), "Umbral Hand": gap(G_REFERS),
    "Widened Eyes": gap(G_INFO), "Warp Spell": gap(G_SPELLS), "Echo Spell": gap(G_SPELLS),
    "Flood of Shadow": gap(G_UTILITY), "Bolster": gap(G_UTILITY),
    "Languor": gap(G_REFERS), "Shadow Investiture": gap(G_SPELLS),
    "Shadow Evocation": gap(G_SPELLS), "Feign Life": gap(G_SUMMON),
    "Shadow Evocation, Greater": gap(G_SPELLS), "Step into Shadow": gap(G_MOVE),
    "Pass into Shadow": gap(G_MOVE), "Voyage into Shadow": gap(G_MOVE),
    "Aura of Shade": gap(G_UTILITY), "Dark Air or Water": gap(G_UTILITY),
    "Shadow Storm": gap(G_SPLIT), "Shadows Fade": gap(G_SPELLS),
    "Unravel Dweomer": gap(G_SPELLS), "Shadows Fade, Greater": gap(G_SPELLS),
    "Shadow Vision": gap(G_INFO), "Curtain of Shadows": gap(G_UTILITY),
    "Unveil": gap("needs primitive: end named conditions on a touched creature (ability damage, blinded, confused, dazed, dazzled, deafened, diseased, exhausted, fatigued, immobilized, nauseated, sickened, stunned, poisoned)"), "Life Fades, Greater": gap(G_NONLETHAL),
    "Flesh Fails, Greater": gap("needs primitive: one target per level in a spread"), "Ephemeral Storm": gap(G_DEATH),
    "Ephemeral Image": gap(G_SUMMON), "Umbral Body": gap(G_INCORPOREAL),
    "Shadow Time": gap(G_UTILITY), "Prison of Night": gap(G_DEATH),
    "Tomb of Night": gap(G_DEATH), "Consume Essence": gap(G_DEATH),
    "Truth Revealed": gap(G_INFO), "Far Sight": gap(G_INFO), "Dark Soul": gap(G_CHARM),
    "Soul Puppet": gap(G_CHARM), "Shadow Surge": gap(G_DEATH),
    "Summon Umbral Servant": gap(G_SUMMON), "Shadow Plague": gap(G_CONTINUING),
    "Army of Shadow": gap(G_SUMMON),
}
