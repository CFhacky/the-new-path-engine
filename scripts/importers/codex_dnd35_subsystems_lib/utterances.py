"""Truename utterances (Tome of Magic), translated by hand from the Codex
text. An utterance works only on a successful Truespeak check (parameter
truespeak). Utterances of the evolving mind spoken on yourself use the
creature DC, 15 + 2 x your CR; the translation takes CR as your truenamer
level (parameter level). Utterances with no combat mechanic, or whose text
defers to a spell, are gaps.
"""

from .dsl import check, gap, mod
from .maneuvers import G_DR, G_MOVE, G_NEGLEVEL, G_SENSES, G_MISS, G_REROLL
from .powers import (G_UTILITY, G_SUMMON, G_CONTINUING, G_ENERGY_RES, G_INFO, G_FEAR,
                     G_NATURAL, G_CHARM)
from .mysteries import G_NONLETHAL, G_REFERS, G_SPELLS

PROVOKES = "use spell-like ability"
DC_SELF = "{15+2*level}"
G_CRIT_DEF = "needs primitive: fortification (chance to negate critical hits)"
G_EXTRA_ACTION = "needs primitive: extra action or feat granted for a turn"
G_ITEM = "needs primitive: object or item effects"
G_HEAL_COND = "needs primitive: removing conditions or ongoing effects"
G_HEAL_REPEAT = "needs primitive: healing that repeats each round"
G_WARD = "needs primitive: target cannot be attacked (sanctuary-style ward)"
G_TERRAIN = "needs primitive: terrain, cover or area control"
G_TEMPLATE = "needs primitive: creature template"


def utter(lvl, rounds, *effects):
    """Spoken on yourself: the Truespeak check gates every effect. Law of
    Sequence: not spoken again while its effect lasts."""
    rule = dict(time="main", manual=True, provokes=PROVOKES, cooldown=rounds,
                effects=[check(DC_SELF, "{truespeak}", *effects)])
    rule["__level__"] = lvl
    return rule


T = {
    "Strike of Might": (utter(2, 1, mod("bonus", 10, turns=1, until="end",
                                        group="strike_of_might.bonus")),
                        ["applies to the next weapon damage roll only, not multiplied on a crit"]),
    "Mystic Rampart": (utter(6, 5, *[mod(s, 5, turns=5, until="end",
                                         group="mystic_rampart." + s)
                                     for s in ("fort", "ref", "will")]),
                       ["damage reduction 5/-"]),
    "Seek the Sky, Greater": (utter(5, 5, mod("flight", 120, turns=5, until="end",
                                              group="seek_the_sky.flight")),
                              ["perfect maneuverability"]),
    "Fortify Armor": gap(G_CRIT_DEF), "Keen Weapon": gap(G_REFERS),
    "Agitate Metal": gap(G_REFERS), "Analyze Item": gap(G_INFO), "Rebuild Item": gap(G_ITEM),
    "Suppress Weapon": gap(G_ITEM), "Suppress Item": gap(G_ITEM),
    "Transmute Weapon": gap(G_ITEM), "Metamagic Catalyst": gap(G_ITEM),
    "Seize Item": gap("needs primitive: disarm"), "Inertia Surge": gap(G_MOVE),
    "Universal Aptitude": gap(G_UTILITY), "Word of Nurturing, Minor": gap(G_HEAL_REPEAT),
    "Archer's Eye": gap(G_MISS), "Archer’s Eye": gap(G_MISS),
    "Hidden Truth": gap(G_INFO), "Silent Caster": gap(G_SPELLS),
    "Speed of the Zephyr": gap(G_MOVE), "Temporal Twist": gap(G_EXTRA_ACTION),
    "Word of Nurturing, Lesser": gap(G_HEAL_REPEAT), "Accelerated Attack": gap(G_EXTRA_ACTION),
    "Energy Negation": (utter(3, 5, mod("resist.fire", 10, turns=5, until="end",
                                         group="energy_negation.fire")),
                        ["energy type chosen: fire", "spoken on another creature: the rule protects the speaker",
                         "reverse: 2d6 energy damage each round (needs primitive: damage over time on the target, by utterance)"]), "Incarnation of Angels": gap(G_TEMPLATE),
    "Seek the Sky": gap(G_REFERS), "Speed of the Zephyr, Greater": gap(G_REFERS),
    "Temporal Spiral": gap(G_EXTRA_ACTION), "Vision Sharpened": gap(G_SENSES),
    "Word of Nurturing, Moderate": gap(G_HEAL_REPEAT), "Breath of Cleansing": gap(G_REROLL),
    "Caster Lens": gap(G_SPELLS), "Confounding Resistance": gap(G_UTILITY),
    "Magic Contraction": (utter(4, 5, mod("sr", "{11+level}", turns=5, until="end",
                                          group="magic_contraction.sr")),
                          ["spoken on another creature: the rule protects the speaker",
                           "reverse: Empower Spell on the target's spells for 5 rounds"]), "Morale Boost": gap(G_FEAR), "Spell Rebirth": gap(G_SPELLS),
    "Word of Bolstering": gap("needs primitive: the ability score chosen per utterance (heal 1d6 damage or drain; reverse: -1d6, not below 1)"), "Word of Nurturing, Potent": gap(G_HEAL_REPEAT),
    "Eldritch Attraction": gap(G_MOVE), "Energy Negation, Greater": gap("needs primitive: energy immunity as an effect"),
    "Essence of Lifespark": gap(G_NEGLEVEL), "Sensory Focus": gap(G_SENSES),
    "Ward of Peace": gap(G_WARD), "Word of Nurturing, Critical": gap(G_HEAL_REPEAT),
    "Breath of Recovery": gap(G_HEAL_COND), "Ether Reforged": gap(G_UTILITY),
    "Singular Mind": gap(G_HEAL_COND), "Word of Nurturing, Greater": gap(G_HEAL_REPEAT),
    "Fog from the Void": gap(G_REFERS), "Shield of the Landscape": gap(G_TERRAIN),
    "Shockwave": gap(G_NONLETHAL), "Energy Vortex": gap(G_CONTINUING),
    "Speak Rock to Mud": gap(G_REFERS), "Transform the Landscape": gap(G_TERRAIN),
    "Lore of the World": gap(G_REFERS), "Master the Four Winds": gap(G_REFERS),
    "Thwart the Traveler": gap(G_REFERS), "Anger the Sleeping Earth": gap(G_REFERS),
    "Conjunctive Gate": gap(G_REFERS), "Deny Passage": gap(G_WARD),
}
