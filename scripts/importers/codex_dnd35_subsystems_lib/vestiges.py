"""Pact magic vestiges (Tome of Magic), translated by hand from the Codex
text. A bound vestige grants several abilities, so a translated vestige is a
set of rules, one per granted ability the engine can run; the abilities it
cannot run are listed as omissions. Parameters: effective binder level
(level), Charisma modifier (key), Constitution modifier (con), ranged touch
bonus. Save DC for a vestige ability is 10 + 1/2 binder level + Cha
modifier (the pact magic rule). An ability the text limits to one use per 5
rounds has a 5-round cooldown.
"""

from .dsl import counter_reroll, energy, gap, heal, passive
from .maneuvers import (G_ABILITY, G_BOOST_RIDER, G_DR, G_MOVE, G_SENSES, G_CONDITIONAL,
                        G_INCORPOREAL)
from .powers import G_UTILITY, G_CHARM, G_SUMMON, G_INFO, G_DEATH, G_CONFUSION, G_NATURAL
from .mysteries import G_INCOMPLETE

DC = "{10+level//2+key}"
G_FEATS = "needs primitive: granted feats, skills or immunities"
G_AURA = "needs primitive: aura that penalizes nearby enemies"


def act(*effects, cooldown=None, full_round=False):
    rule = dict(time="main", manual=True, effects=list(effects))
    if cooldown:
        rule["cooldown"] = cooldown
    if full_round:
        rule["full_round"] = True
    return rule


def cunning():
    rule = counter_reroll()
    rule["cooldown"] = 5
    return rule


T = {
    "Amon": ({"Fire Breath": act(energy("{level}d6", "fire", save="ref", dc=DC, half=True),
                                 cooldown=5)},
             ["line area (one target in the engine)", "darkvision", "ram attack"]),
    "Balam": ({"Icy Glare": act(energy("2d6", "cold", save="will", dc=DC)),
               "Prescience": passive(ref="{level//4}", ac="{level//4}"),
               "Balam's Cunning": cunning()},
              ["Balam's Cunning on attacks and skill checks", "Prescience on initiative",
               "Weapon Finesse"]),
    "Buer": ({"Healing Gift": act(heal("{dice(1,8,min(level,10))}"), cooldown=5,
                                  full_round=True)},
             ["healing another creature by touch", "the at-will 1-point cure",
              "fast healing", "Track"]),
    "Dahlver-Nar": ({"Natural Armor": passive(ac="{max(con,0)//2}")},
                    ["Maddening Moan (area daze)", "Shield Self", "Mad Soul immunities"]),
    "Eligor": ({"Eligor's Resilience": passive(ac="{min(3+level//16+level//20,5)}")},
               ["Chromatic Strike", "+4 Strength", "mounted feats"]),
    "Focalor": ({"Lightning Strike": act(energy("{3+max(level-5,0)//3}d6", "electricity",
                                                save="ref", dc=DC, half=True,
                                                max_range="{10*level}"))},
                ["Aura of Sadness", "Focalor's Breath", "water breathing"]),
    "Geryon": ({"Acidic Gaze": act(energy("2d6", "acid", save="will", dc=DC, radius=30))},
               ["All-Around Vision", "See in Darkness", "Swift Flight"]),
    "Orthos": ({"Displacement": passive(concealment=50),
                "Whirlwind Breath": act(energy("{level}d6", save="ref", dc=DC, half=True,
                                               cone=60), cooldown=5)},
               ["displacement does not apply to attackers that locate you without sight",
                "whirlwind breath knockdown and push", "Blindsight", "Whispering Wind"]),
    "Otiax": ({"Concealing Mist": passive(concealment=20)},
              ["Air Blast", "Open Portal", "Unlock"]),
    "Aym": gap(G_NATURAL), "Leraje": gap(G_FEATS), "Naberius": gap("needs primitive: command (a one-word compulsion on a living creature within 30 ft., Will negates; suggestion from binder level 14), once per 5 rounds; and ability damage healing of 1 point per round"),
    "Ronove": gap(G_MOVE), "Haagenti": gap(G_CONFUSION), "Malphas": gap(G_CONDITIONAL),
    "Savnok": gap(G_DR), "Andromalius": gap(G_CONDITIONAL), "Karsus": gap(G_UTILITY),
    "Paimon": gap(G_ABILITY), "Agares": gap(G_CONDITIONAL), "Andras": gap(G_SUMMON),
    "Eurynome": gap(G_DR), "Tenebrous": gap(G_BOOST_RIDER), "Acererak": gap(G_DEATH),
    "Dantalion": gap(G_INFO), "Chupoclops": gap(G_AURA), "Haures": gap(G_INCORPOREAL),
    "Ipos": gap(G_INCOMPLETE), "Shax": gap(G_BOOST_RIDER), "Zagan": gap(G_CONDITIONAL),
    "Marchosias": gap(G_DEATH), "Halphax": gap(G_INCOMPLETE),
}
