"""Hand translations of 40K Roleplay talents and psychic powers, and the
writer of data/codex_wh40krp/rules.json.

TRANSLATIONS holds every rule written by reading the row's full text: the key
is (family, book prefix, name). A template value ``"$x"`` is a parameter the
sheet supplies; ``"={...}"`` is integer arithmetic over parameters and the
helpers in codex_wh40krp.FUNCTIONS (threshold, focus, feet, half).

Parameters used:
  accuracy, dice, bonus, max_range  the engine profile of the weapon the
                                    talent is used with (from compile_weapon
                                    or a creature card)
  sb, wsb, bsb, wpb                 Strength, Weapon Skill, Ballistic Skill
                                    and Willpower Bonus
  pr, wp                            Psy Rating and Willpower

Every other row of the two families gets a gap from ``classify``: a keyword
classifier over the row text naming the first mechanic the engine lacks. The
classifier labels rows; it never produces a rule.

    python -m scripts.importers.codex_wh40krp_lib.translate EXPORT
"""

import json
import re
import sys
from pathlib import Path

D = 2  # idioms.DAMAGE_SCALE: talent damage bonuses are written pre-scaled.

MELEE = dict(op="profile", accuracy="$accuracy", dice="$dice")
RANGED = dict(op="profile", accuracy="$accuracy", dice="$dice", ranged=True, max_range="$max_range")
WEAPON = ["accuracy", "dice", "bonus"]


def melee(bonus="$bonus", **extra):
    return dict(time="main", effects=[dict(MELEE, bonus=bonus, **extra)])


def ranged(bonus):
    return dict(time="main", effects=[dict(RANGED, bonus=bonus)])


CRUSHING = dict(rule=melee(f"={{bonus+{2 * D}}}"), params=WEAPON, kind="melee damage bonus")
CRUSHING_HALF = dict(rule=melee(f"={{bonus+{D}*half(wsb)}}"), params=WEAPON + ["wsb"],
                     kind="melee damage bonus")
MIGHTY = dict(rule=ranged(f"={{bonus+{2 * D}}}"), params=WEAPON + ["max_range"],
              kind="ranged damage bonus")
MIGHTY_HALF = dict(rule=ranged(f"={{bonus+{D}*half(bsb)}}"), params=WEAPON + ["max_range", "bsb"],
                   kind="ranged damage bonus")
SWIFT = dict(rule=melee(offsets=[0, 0]), params=WEAPON, kind="multiple melee attacks")
LIGHTNING = dict(rule=melee(offsets=[0, 0, 0]), params=WEAPON, kind="multiple melee attacks")
UNARMED_MASTER = dict(
    rule=dict(time="main", effects=[dict(op="profile", accuracy="$accuracy", dice=f"{D}d10",
                                         bonus=f"={{{D}*sb}}", power_category="unarmed")]),
    params=["accuracy", "sb"], kind="unarmed attack")
DISARM = dict(rule=dict(time="main", effects=[dict(op="disarm", target="other")]), params=[],
              kind="disarm")

TRANSLATIONS = {
    # Crushing Blow: "+2 Damage with a melee weapon" (DH, RT, DW); half the
    # Weapon Skill Bonus (OW, BC).
    ("wh40krp_talent", "Dark Heresy Core", "Crushing Blow"): CRUSHING,
    ("wh40krp_talent", "Rogue Trader Core", "Crushing Blow"): CRUSHING,
    ("wh40krp_talent", "Deathwatch Core", "Crushing Blow"): CRUSHING,
    ("wh40krp_talent", "Only War Core", "Crushing Blow"): CRUSHING_HALF,
    ("wh40krp_talent", "Black Crusade Core", "Crushing Blow"): CRUSHING_HALF,
    # Mighty Shot: "+2 Damage with ranged attacks" (DH, RT, DW); half the
    # Ballistic Skill Bonus (OW, BC).
    ("wh40krp_talent", "Dark Heresy Core", "Mighty Shot"): MIGHTY,
    ("wh40krp_talent", "Rogue Trader Core", "Mighty Shot"): MIGHTY,
    ("wh40krp_talent", "Deathwatch Core", "Mighty Shot"): MIGHTY,
    ("wh40krp_talent", "Only War Core", "Mighty Shot"): MIGHTY_HALF,
    ("wh40krp_talent", "Black Crusade Core", "Mighty Shot"): MIGHTY_HALF,
    # Swift Attack: two melee attacks as a Full Action (DH, RT, DW).
    ("wh40krp_talent", "Dark Heresy Core", "Swift Attack"): SWIFT,
    ("wh40krp_talent", "Rogue Trader Core", "Swift Attack"): SWIFT,
    ("wh40krp_talent", "Deathwatch Core", "Swift Attack"): SWIFT,
    # Lightning Attack: three melee attacks as a Full Action (DH, RT, DW);
    # Storm of Blows: three melee attacks as a Full Action, no penalty.
    ("wh40krp_talent", "Dark Heresy Core", "Lightning Attack"): LIGHTNING,
    ("wh40krp_talent", "Rogue Trader Core", "Lightning Attack"): LIGHTNING,
    ("wh40krp_talent", "Deathwatch Core", "Lightning Attack"): LIGHTNING,
    ("wh40krp_talent", "Dark Heresy: Ascension", "Storm of Blows"): LIGHTNING,
    # Unarmed Master: unarmed attacks 1d10+SB, not Primitive.
    ("wh40krp_talent", "Rogue Trader Core", "Unarmed Master"): UNARMED_MASTER,
    ("wh40krp_talent", "Deathwatch Core", "Unarmed Master"): UNARMED_MASTER,
    ("wh40krp_talent", "Dark Heresy: Ascension", "Unarmed Master"): UNARMED_MASTER,
    # Disarm: Full Action Opposed Weapon Skill Test; the loser drops his
    # weapon. The engine's disarm contest is the opposed test.
    ("wh40krp_talent", "Dark Heresy Core", "Disarm"): DISARM,
    ("wh40krp_talent", "Rogue Trader Core", "Disarm"): DISARM,
    ("wh40krp_talent", "Deathwatch Core", "Disarm"): DISARM,
    ("wh40krp_talent", "Only War Core", "Disarm"): DISARM,
    ("wh40krp_talent", "Black Crusade Core", "Disarm"): DISARM,
    # Dark Heresy psychic powers: Power Roll (Psy Rating d10 + WP Bonus)
    # against the Threshold, then the effect.
    ("wh40krp_psychic", "Dark Heresy Core", "Healer"): dict(
        # Threshold 7, Full Action; removes 1d5 Damage (wounds x 5 = HP).
        rule=dict(time="main", effects=[dict(
            op="check", dc=15, modifier="={threshold(pr, wpb, 7)}",
            effects=[dict(op="heal", value="5d5")])]),
        params=["pr", "wpb"], kind="healing"),
    ("wh40krp_psychic", "Dark Heresy Core", "Precognition"): dict(
        # Threshold 6, Half Action, sustained: +10 to Dodge and to Parry.
        rule=dict(time="main", effects=[dict(
            op="check", dc=15, modifier="={threshold(pr, wpb, 6)}",
            effects=[dict(op="mod", stat="dodge", value=1, until="encounter",
                          group="precognition.dodge"),
                     dict(op="mod", stat="defense", value=1, until="encounter",
                          group="precognition.parry")])]),
        params=["pr", "wpb"], kind="defense buff"),
    ("wh40krp_psychic", "Dark Heresy Core", "Precognitive Strike"): dict(
        # Threshold 17, Free Action: +20 to all WS and BS Tests (attacks and
        # Parry) until the end of the next Turn.
        rule=dict(time="swift", effects=[dict(
            op="check", dc=15, modifier="={threshold(pr, wpb, 17)}",
            effects=[dict(op="mod", stat="accuracy", value=4, until="end", turns=2,
                          group="precognitive_strike.attack"),
                     dict(op="mod", stat="defense", value=2, until="end", turns=2,
                          group="precognitive_strike.parry")])]),
        params=["pr", "wpb"], kind="attack buff"),
}

# d100 talent translations (wave 4): passive test modifiers on the card's own
# characteristics (abilities "test.<x>", "test_pass.<x>", "test_reroll.<x>").
TRANSLATIONS.update({
    ('wh40krp_talent', 'Black Crusade Core Rulebook', 'Disturbing Voice'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.intimidate',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'disturbing-voice.test.intimidate'}]},
         'params': [],
         'kind': 'test modifier',
         'omitted': ['-10 to Fellowship Tests in non-threatening dealings and +10 to Command against Fear '
                     '(situations the engine does not record)']},
    ('wh40krp_talent', 'Black Crusade Core Rulebook', 'Fearless'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_pass.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.fear'},
                              {'op': 'mod',
                               'stat': 'test_pass.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.pinning'}]},
         'params': [],
         'kind': 'fear and pinning immunity',
         'omitted': ['disengaging or backing down from a fight needs a Willpower Test (no disengage action '
                     'in the engine)']},
    ('wh40krp_talent', 'Black Crusade Core Rulebook', 'Nerves of Steel'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test_reroll.pinning'},
                              {'op': 'mod',
                               'stat': 'test.intimidation',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test.intimidation'}]},
         'params': [],
         'kind': 'pinning re-roll'},
    ('wh40krp_talent', 'Black Crusade Core Rulebook', 'Unshakeable Will'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'unshakeable-will.test_reroll.fear'}]},
         'params': [],
         'kind': 'fear re-roll'},
    ('wh40krp_talent', 'Dark Heresy Core Rulebook', 'Fearless'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_pass.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.fear'},
                              {'op': 'mod',
                               'stat': 'test_pass.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.pinning'}]},
         'params': [],
         'kind': 'fear and pinning immunity',
         'omitted': ['disengaging or backing down from a fight needs a Willpower Test (no disengage action '
                     'in the engine)']},
    ('wh40krp_talent', 'Dark Heresy Core Rulebook', 'Nerves of Steel'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test_reroll.pinning'}]},
         'params': [],
         'kind': 'pinning re-roll'},
    ('wh40krp_talent', 'Dark Heresy Core Rulebook', 'Orthoproxy'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.mind_control',
                               'value': 20,
                               'until': 'encounter',
                               'group': 'orthoproxy.test.mind_control'}]},
         'params': [],
         'kind': 'test modifier'},
    ('wh40krp_talent', 'Dark Heresy Core Rulebook', 'Resistance'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.$kind',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'resistance.test.$kind'}]},
         'params': ['kind'],
         'kind': 'test modifier'},
    ('wh40krp_talent', 'Dark Heresy Core Rulebook', 'Talented'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.$skill',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'talented.test.$skill'}]},
         'params': ['skill'],
         'kind': 'test modifier'},
    ('wh40krp_talent', 'Dark Heresy Core Rulebook', 'Unshakeable Faith'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'unshakeable-faith.test_reroll.fear'}]},
         'params': [],
         'kind': 'fear re-roll'},
    ('wh40krp_talent', 'Deathwatch Core Rulebook', 'Fearless'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_pass.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.fear'},
                              {'op': 'mod',
                               'stat': 'test_pass.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.pinning'}]},
         'params': [],
         'kind': 'fear and pinning immunity',
         'omitted': ['disengaging or backing down from a fight needs a Willpower Test (no disengage action '
                     'in the engine)']},
    ('wh40krp_talent', 'Deathwatch Core Rulebook', 'Nerves of Steel'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test_reroll.pinning'}]},
         'params': [],
         'kind': 'pinning re-roll'},
    ('wh40krp_talent', 'Deathwatch Core Rulebook', 'Orthoproxy'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.mind_control',
                               'value': 20,
                               'until': 'encounter',
                               'group': 'orthoproxy.test.mind_control'}]},
         'params': [],
         'kind': 'test modifier'},
    ('wh40krp_talent', 'Deathwatch Core Rulebook', 'Resistance'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.$kind',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'resistance.test.$kind'}]},
         'params': ['kind'],
         'kind': 'test modifier'},
    ('wh40krp_talent', 'Deathwatch Core Rulebook', 'Talented'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.$skill',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'talented.test.$skill'}]},
         'params': ['skill'],
         'kind': 'test modifier'},
    ('wh40krp_talent', 'Deathwatch Core Rulebook', 'Unshakeable Faith'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'unshakeable-faith.test_reroll.fear'}]},
         'params': [],
         'kind': 'fear re-roll'},
    ('wh40krp_talent', 'Only War Core Rulebook', 'Disturbing Voice'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.intimidate',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'disturbing-voice.test.intimidate'}]},
         'params': [],
         'kind': 'test modifier',
         'omitted': ['-10 to Fellowship Tests in non-threatening dealings and +10 to Command against Fear '
                     '(situations the engine does not record)']},
    ('wh40krp_talent', 'Only War Core Rulebook', 'Fearless'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_pass.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.fear'},
                              {'op': 'mod',
                               'stat': 'test_pass.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.pinning'}]},
         'params': [],
         'kind': 'fear and pinning immunity',
         'omitted': ['disengaging or backing down from a fight needs a Willpower Test (no disengage action '
                     'in the engine)']},
    ('wh40krp_talent', 'Only War Core Rulebook', 'Nerves of Steel'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test_reroll.pinning'},
                              {'op': 'mod',
                               'stat': 'test.intimidation',
                               'value': 10,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test.intimidation'}]},
         'params': [],
         'kind': 'pinning re-roll'},
    ('wh40krp_talent', 'Only War Core Rulebook', 'Orthoproxy'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test.mind_control',
                               'value': 20,
                               'until': 'encounter',
                               'group': 'orthoproxy.test.mind_control'}]},
         'params': [],
         'kind': 'test modifier',
         'omitted': ['the Willpower Tests resisting interrogation (no interrogation in a fight)']},
    ('wh40krp_talent', 'Only War Core Rulebook', 'Unshakeable Faith'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'unshakeable-faith.test_reroll.fear'}]},
         'params': [],
         'kind': 'fear re-roll'},
    ('wh40krp_talent', 'Rogue Trader Core Rulebook', 'Fearless'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_pass.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.fear'},
                              {'op': 'mod',
                               'stat': 'test_pass.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'fearless.test_pass.pinning'}]},
         'params': [],
         'kind': 'fear and pinning immunity',
         'omitted': ['disengaging or backing down from a fight needs a Willpower Test (no disengage action '
                     'in the engine)']},
    ('wh40krp_talent', 'Rogue Trader Core Rulebook', 'Nerves of Steel'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'nerves-of-steel.test_reroll.pinning'}]},
         'params': [],
         'kind': 'pinning re-roll'},
    ('wh40krp_talent', 'Rogue Trader Core Rulebook', 'Rite of Pure Thought'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_pass.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'rite-of-pure-thought.test_pass.fear'},
                              {'op': 'mod',
                               'stat': 'test_pass.pinning',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'rite-of-pure-thought.test_pass.pinning'}]},
         'params': [],
         'kind': 'fear and pinning immunity',
         'omitted': ['immunity to other effects of emotional disturbance and Mental Disorder changes (no '
                     'such effects in the engine)']},
    ('wh40krp_talent', 'Rogue Trader Core Rulebook', 'Unshakable Faith'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.fear',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'unshakable-faith.test_reroll.fear'}]},
         'params': [],
         'kind': 'fear re-roll'},
    ('wh40krp_talent', 'Rogue Trader: Into the Storm', 'Survival Master'): {'rule': {'time': 'initial',
                  'effects': [{'op': 'mod',
                               'stat': 'test_reroll.survival',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'survival-master.test_reroll.survival'},
                              {'op': 'mod',
                               'stat': 'test_reroll.tracking',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'survival-master.test_reroll.tracking'},
                              {'op': 'mod',
                               'stat': 'test_reroll.wrangling',
                               'value': 1,
                               'until': 'encounter',
                               'group': 'survival-master.test_reroll.wrangling'}]},
         'params': [],
         'kind': 'test re-roll'},
})

# Black Crusade psychic powers (wave 5): a Focus Power Test is a d100
# Willpower Test (abilities D100_TEST) at the power's difficulty plus 5 x Psy
# Rating (codex_wh40krp.focus), with Black Crusade Degrees ("plus_one").
TRANSLATIONS.update({
    # Harrier Imps (Tome of Fate p.46): Ordinary (+10) Focus Power Test; the
    # target takes -10 on all Tests while the power is sustained. WS, BS, Parry and Dodge are Tests too: -10 is -2 to hit and
    # -1 to the defense rolls (idioms.D20_PER_10, DEFENSE_PER_10).
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Harrier Imps"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={10+5*pr}", dos="plus_one",
            effects=[dict(op="mod", target="other", stat=stat, value=value, until="encounter",
                          group="harrier-imps." + stat)
                     for stat, value in (("test.all", -10), ("accuracy", -2), ("defense", -1),
                                         ("dodge", -1))])]),
        params=["pr"], kind="test penalty",
        omitted=["the target may end the power with a Half Action and an Ordinary (+10) "
                 "Intimidate Test (the engine's policy never takes that action)"]),
})

# Batch 2 (corpus translator): test modifiers read from the row text, or from
# the private OCR where the row is a one-line summary (text_sha256 pins the
# repaired paragraph; the text itself stays in private/source-repairs).
HEIGHTENED_SENSES = dict(
    # +10 to Tests specifically involving one chosen sense (not WS or BS).
    rule=dict(time="initial", effects=[dict(op="mod", stat="test.$sense", value=10,
                                            until="encounter", group="heightened-senses.$sense")]),
    params=["sense"], kind="test modifier")
TRANSLATIONS.update({
    ("wh40krp_talent", "Rogue Trader Core Rulebook", "Heightened Senses"): HEIGHTENED_SENSES,
    ("wh40krp_talent", "Only War Core Rulebook", "Heightened Senses"): HEIGHTENED_SENSES,
    ("wh40krp_talent", "Black Crusade Core Rulebook", "Heightened Senses"): HEIGHTENED_SENSES,
    # Flagellant (DH core p.~108, the row is the summary table line): after the
    # daily rite, +10 to Willpower Tests to resist mind control or Malignancy.
    ("wh40krp_talent", "Dark Heresy Core Rulebook", "Flagellant"): dict(
        rule=dict(time="initial", effects=[
            dict(op="mod", stat="test." + kind, value=10, until="encounter",
                 group="flagellant.test." + kind) for kind in ("mind_control", "malignancy")]),
        params=[], kind="test modifier",
        text_source="Warhammer/40K Roleplay/Dark Heresy/Rulebooks/Dark Heresy - Core "
                    "Rulebook.pdf.md lines 18697-18710 (OCR)",
        text_sha256="a22819ad71341a4e5c64735bc4ebfe69b12af5d2add516b8b4201230a9051482",
        omitted=["the daily point of self-inflicted Damage that may not be healed (the "
                 "sheet's state before the fight)",
                 "entering Frenzy as a Free Action (no frenzy in the engine)",
                 "-5 to all Tests on a day the rite is skipped"]),
    # Resist Possession (DH core): Threshold 6, Reaction; re-roll failed Tests
    # to resist possession by a Daemon for the next hour.
    ("wh40krp_psychic", "Dark Heresy — Core", "Resist Possession"): dict(
        rule=dict(time="swift", effects=[dict(
            op="check", dc=15, modifier="={threshold(pr, wpb, 6)}",
            effects=[dict(op="mod", stat="test_reroll.possession", value=1, until="encounter",
                          group="resist-possession.test_reroll.possession")])]),
        params=["pr", "wpb"], kind="test re-roll"),
    # Mind's Shadow (Navis Primer): Half Action Focus Power Test (Willpower),
    # sustained: + Psy Rating x 3 (max +30) to Concealment and Silent Move.
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Mind’s Shadow"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="tens",
            effects=[dict(op="mod", stat="test." + skill, value="={min(30, 3*pr)}",
                          until="encounter", group="minds-shadow.test." + skill)
                     for skill in ("concealment", "silent_move")])]),
        params=["pr"], kind="test modifier",
        omitted=["a Concealment Test as a Free Action at the end of each Turn (no hiding in "
                 "the engine)"]),
    # Sharpened Senses (Tome of Fate): Half Action, Challenging (+0) Focus
    # Power Test; +30 to Perception-based Tests with one sense for Psy Rating
    # Rounds.
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Sharpened Senses"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="plus_one",
            effects=[dict(op="mod", stat="test.$sense", value=30, until="end", turns="$pr",
                          group="sharpened-senses.$sense")])]),
        params=["pr", "sense"], kind="test modifier",
        omitted=["the Unnatural Senses (5) Trait", "the tracking, touch-reading and poison-"
                 "tasting riders and switching a sense off"]),
})

# Precise verdicts for rows the keyword classifier labels too loosely, each
# written by reading the row's full text: (family, book prefix, name) -> gap.
PSY_PEN = ("needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K "
           "Damage less Armour minus Pen and TB; energy applies the full DR and a profile "
           "needs an attack roll)")
NO_FIGHT = "source: no combat rule in the text"
GAPS = {
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Acidium Vitae"):
        "needs primitive: retaliatory damage when the psyker is damaged (blood spray: Agility "
        "Test or 1d10 E, Pen 5, Toxic)",
    ("wh40krp_psychic", "Only War", "Assail"): PSY_PEN,
    ("wh40krp_psychic", "Deathwatch — First Founding", "Betrayal of Flesh"): PSY_PEN,
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Breathstealing Barrage"): PSY_PEN,
    ("wh40krp_psychic", "Only War", "Crush"): PSY_PEN,
    ("wh40krp_psychic", "Deathwatch — First Founding", "Curse of the Raven"):
        "needs primitive: Penetration bonus on every attack against a cursed target",
    ("wh40krp_psychic", "Rogue Trader — Core", "Force Shards"): PSY_PEN,
    ("wh40krp_psychic", "Only War", "Frazzle"): PSY_PEN,
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Freeze the Soul"): PSY_PEN,
    ("wh40krp_psychic", "Deathwatch — First Founding", "Fury of the Salamander"): PSY_PEN,
    ("wh40krp_psychic", "Only War", "Gate of Infinity"):
        NO_FIGHT + " (a travel gate: Extended Action (3), kilometres of range, 12 hours' recovery)",
    ("wh40krp_psychic", "Black Crusade — Core", "Hellish Blast"): PSY_PEN,
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Krump ‘em All"): PSY_PEN,
    ("wh40krp_psychic", "Only War", "Molten Beam"): PSY_PEN,
    ("wh40krp_psychic", "Dark Heresy — Disciples of the Dark Gods", "Molten Man"):
        "needs primitive: sustained self-transformation (fire immunity, damage aura, unarmed "
        "attacks with Pen and Power Field, +3 Toughness Bonus)",
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Neural Storm"): PSY_PEN,
    ("wh40krp_psychic", "Deathwatch — First Founding", "Nocturne’s Fire"): PSY_PEN,
    ("wh40krp_psychic", "Dark Heresy — Core", "Psychic Blade"):
        "needs primitive: a sustained psychic weapon (manifested once, then struck with "
        "Willpower each Turn; Pen 2 x WP Bonus, cannot Parry)",
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Smash Da Gitz"):
        "needs primitive: Penetration bonus and Tearing on the psyker's own melee attacks "
        "while sustained",
    ("wh40krp_psychic", "Deathwatch — First Founding", "Spirits of the Steppes"): PSY_PEN,
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Spiteshards"): PSY_PEN,
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Storm of Change"): PSY_PEN,
    ("wh40krp_psychic", "Deathwatch — First Founding", "Stormlance"): PSY_PEN,
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "The Void’s Touch"): PSY_PEN,
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Ward of Worms"): PSY_PEN,
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Warp-flame Ward"): PSY_PEN,
    ("wh40krp_psychic", "Only War", "Zzap"): PSY_PEN,
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Zzap"): PSY_PEN,
    ("wh40krp_talent", "Only War: Hammer of the Emperor", "Creative Killer"):
        "needs primitive: weapon parry modifier (the improvised-weapon profile is Unbalanced)",
    ("wh40krp_talent", "Only War: Hammer of the Emperor", "Tank Hunter"):
        "needs primitive: vehicle targets (BS Bonus added to Penetration against vehicles only)",
    ("wh40krp_psychic", "Rogue Trader — Core", "Astral Telepathy"):
        NO_FIGHT + " (astropathic messages; cannot be used during combat)",
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Baleful Watcher"):
        "needs primitive: divination or information (learns a foe's Armour, TB and powers)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Beastmaster"):
        "needs primitive: control of an animal (a simple command each Round by Reaction)",
    ("wh40krp_psychic", "Rogue Trader — Core", "Beastmaster"):
        "needs primitive: control of an animal (a simple command each Round by Reaction)",
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Brain Fever"):
        "needs primitive: fatigue levels and a Willpower Test to take each Reaction or "
        "Concentration action",
    ("wh40krp_psychic", "Dark Heresy — Core", "Call Item"):
        NO_FIGHT + " (calls a prepared hand-held item to the psyker's hand)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Catch Projectiles"):
        "needs primitive: negate a number of incoming solid-projectile hits",
    ("wh40krp_psychic", "Dark Heresy — Core", "Distort Vision"):
        "needs primitive: 40K invisibility (unseen until found by a Psyniscience Test, then "
        "attacks against the psyker at -30)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Déjà Vu"):
        "needs primitive: forced repeat of the target's last action",
    ("wh40krp_psychic", "Only War", "Foreboding"):
        "needs primitive: 40K reaction economy (a Focus Power Test in place of an Evasion Test)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Hammerhand"):
        "needs primitive: sustained Strength Bonus multiplier with natural weapons",
    ("wh40krp_psychic", "Rogue Trader — The Navis Primer", "Heresy’s Price"):
        "needs primitive: sustained penalty the target may end with a Willpower Test each Turn",
    ("wh40krp_psychic", "Rogue Trader — Core", "In Harm’s Way"):
        "needs primitive: modifier to ranged attacks against the bearer only",
    ("wh40krp_psychic", "Only War", "Invisibility"):
        "needs primitive: modifier to ranged attacks against the bearer only (and Stealth)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Knack"):
        NO_FIGHT + " (+10 to one non-combat Test)",
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Last Breath"):
        "needs primitive: suffocation (Toughness Tests and Fatigue each Round)",
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Mask of Deceit"):
        "needs primitive: disguised appearance (takes another person's form)",
}



# Batch 2 (corpus translator), each read from the row's full text.
DH, RT, DW = "Dark Heresy Core Rulebook", "Rogue Trader Core Rulebook", "Deathwatch Core Rulebook"
OW, BC = "Only War Core Rulebook", "Black Crusade Core Rulebook"
DHA, HOTE = "Dark Heresy: Ascension", "Only War: Hammer of the Emperor"
PROFICIENCY = "no engine effect: weapon proficiency"
TWO_WEAPON = ("needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder "
              "penalties this talent reduces)")
GANG_UP = "needs primitive: ganging up (the outnumbering bonus in melee)"
SUMMARY = ("source: summary-only row (the core book's talent table line); the full "
           "description is in neither the export nor the OCR")
TEARING_X2 = ("needs primitive: Tearing on the doubled-dice idiom (awaiting owner ruling); this "
              "talent rolls two extra damage dice and drops the two lowest")


def _talent(name, books, gap):
    return {("wh40krp_talent", b, name): gap for b in books}


GAPS.update({
    ("wh40krp_psychic", "Only War", "Misfortune"):
        "needs primitive: a negative Armour Point modifier on the target (half Psy Rating, all "
        "locations) and weapon jams on its missed attacks",
    ("wh40krp_psychic", "Dark Heresy — Core", "Projection"):
        NO_FIGHT + " (projects the mind to speak with a known creature across a solar system)",
    ("wh40krp_psychic", "Rogue Trader — Into the Storm", "Psycho-kinetic Shield"):
        "needs primitive: directional armour (Armour Points equal to Psy Rating in a 90-degree "
        "arc, movable to an ally within 2m)",
    ("wh40krp_psychic", "Only War", "Puppet Master"):
        "needs primitive: control of an enemy's actions (the psyker splits his Actions with the "
        "dominated target)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Spectral Hands"):
        NO_FIGHT + " (moves objects within 30m; no effect on living targets)",
    ("wh40krp_psychic", "Dark Heresy — Core", "Unnatural Aim"):
        "needs primitive: a ranged-only attack modifier (+30 to ranged attacks until the end of "
        "the next Turn)",
    **_talent("Ambidextrous", [RT, OW, BC], TWO_WEAPON),
    **_talent("Armour-Monger", [OW, BC],
              "needs primitive: an Armour Point bonus on the locations the armour covers (a dr "
              "modifier ignores Penetration and reaches unarmoured locations)"),
    **_talent("Arms Master", [OW],
              PROFICIENCY + " (untrained weapons at -10 instead of -20; row text truncated, read "
              "from the OCR of the book page)"),
    **_talent("Assassin Strike", [DH, RT, DW, OW, BC],
              "needs primitive: a free half move after a melee attack on an Acrobatics Test, "
              "provoking no free attack"),
    **_talent("Astartes Weapon Training", [DW],
              PROFICIENCY + " (Astartes weapons; the row's heal clause is the next table line, "
              "Autosanguine)"),
    **_talent("Basic Weapon Training", [RT], PROFICIENCY + " (one Basic weapon group)"),
    **_talent("Berserker", [DHA],
              "needs primitive: frenzy (characteristic swings, immunity to fear, pinning and "
              "stun, forced melee), charge bonus, and an extra attack by Reaction on All-Out "
              "Attack hits"),
    **_talent("Blade Dancer", [OW, BC], TWO_WEAPON),
    **_talent("Blade Dancer", [DHA],
              "needs primitive: re-roll of the attacker's own missed attack, a second Parry "
              "Reaction, a riposte after a Parry, ganging up and a free move after attacking"),
    **_talent("Blademaster", [DH, RT, DW, OW, BC],
              "needs primitive: re-roll of the attacker's own missed attack (once per Round, "
              "bladed weapons)"),
    **_talent("Blind Fighting", [DH, RT, DW, OW, BC],
              "needs primitive: 40K obscured-vision attack penalties (halved by this talent)"),
    **_talent("Bolter Drill", [BC],
              "needs primitive: degrees-of-success riders (one extra Degree on semi- or "
              "full-auto Bolt fire without a Move Action)"),
    **_talent("Bombardier", [HOTE], "needs primitive: Indirect weapons and scatter"),
    **_talent("Call of Iron", [DHA],
              NO_FIGHT + " (lifts or calls unsecured metal objects; cannot attack with them)"),
    **_talent("Chain Weapon Expert", ["Dark Heresy: Blood of Martyrs"],
              "needs primitive: a weapon striking its own wielder (Eviscerator self-hits)"),
    **_talent("Chain Weapon Expertise", [HOTE], TEARING_X2),
    **_talent("Chem Geld", [DH, DW],
              "no combat effect: social test (immune to seduction, resistant to charm)"),
    **_talent("Cleanse and Purify", [DH, RT, DW, HOTE],
              "needs primitive: the Flame quality (an Agility Test to avoid catching fire, at "
              "-20 against this attacker)"),
    **_talent("Cold Soul", ["Rogue Trader: Hostile Acquisitions"],
              "no combat effect: social test modifiers and Insanity bookkeeping"),
    **_talent("Combat Master", [DH, RT, DW, OW, BC], GANG_UP),
    **_talent("Cult Briefing", ["Dark Heresy: Daemon Hunter"],
              "needs primitive: talent grants chosen by cult type (skills, +5 Fellowship and "
              "talents such as Hardy or Frenzy, each its own row)"),
    **_talent("Deathwatch Training", [DW], SUMMARY),
    **_talent("Decadence", [DH], "no combat effect: resistance to drugs and alcohol"),
    **_talent("Demagogue", ["Black Crusade: Tome of Excess"],
              "no combat effect: Social Conflict (Willpower sapped in a debate)"),
    **_talent("Double Team", [RT, OW], GANG_UP),
    **_talent("Drill Instruction", ["Dark Heresy: Blood of Martyrs"],
              PROFICIENCY + " (lends a Weapon Training talent on a Command Test)"),
    **_talent("Drop Trooper", [HOTE],
              "no combat effect: grav-chute landing Test and falling distance"),
    **_talent("Dual Shot", [DH, DW], TWO_WEAPON + "; one Test hits with both weapons"),
    **_talent("Dual Strike", [DH], TWO_WEAPON + "; one Test hits with both weapons"),
    **_talent("Duelist", [HOTE],
              "needs primitive: degrees-of-success riders (+2 Degrees in a one-on-one melee)"),
    **_talent("Enemy", [RT, DW, BC],
              "no combat effect: social test (-10 Fellowship with one group)"),
    **_talent("Exemplar of Metal", [DHA],
              "needs primitive: characteristic changes that re-derive the card (S and T +10 "
              "change damage and DR) and the Machine (7) trait"),
    **_talent("Exotic Weapon Training", [OW, BC], PROFICIENCY + " (one exotic weapon)"),
    **_talent("Ferric Summons", [DH, RT, DW, OW, BC],
              NO_FIGHT + " (calls an unsecured metal object to the hand)"),
    **_talent("Flame Weapon Expert", ["Dark Heresy: Blood of Martyrs"],
              "needs primitive: weapon jams (the talent makes Flame weapons Reliable)"),
    **_talent("Flame Weapon Training", [RT], PROFICIENCY + " (Flame weapons)"),
    **_talent("Flesh Render", [BC], TEARING_X2),
    **_talent("Furious Assault", [DH, DW],
              "needs primitive: an extra melee attack by Reaction after a hit"),
    **_talent("Guardian", [RT, DHA],
              "needs primitive: swap places with an ally and take the attacks aimed at it"),
    **_talent("Guerilla Training", ["Deathwatch: First Founding"],
              "no combat effect: stealth Test penalties of power armour removed"),
    **_talent("Gunfighter Saint", [DHA], TWO_WEAPON + "; one Test fires both pistols"),
    **_talent("Gunslinger", [DH, RT, DW, OW, BC], TWO_WEAPON),
    **_talent("Hammer Blow", [DW], SUMMARY),
    **_talent("Hardy", [DH], "no combat effect: natural healing rate"),
    **_talent("Hatred", [DH, RT, DW, OW, BC],
              "needs primitive: an attack modifier against one named enemy group (40K factions "
              "are not creature types)"),
    **_talent("Heavy Weapon Training", [RT], PROFICIENCY + " (one Heavy weapon group)"),
    **_talent("Hip Shooting", [DH, RT, DW, OW, BC],
              "needs primitive: 40K action economy (a Full Move and a single shot as one Full "
              "Action; the hybrid turn has no Full Action to lift)"),
    **_talent("Honour or Death", ["Deathwatch: First Founding"],
              "needs primitive: Proven, Felling and Razor-Sharp weapon qualities and Elite or "
              "Master creature tiers"),
    **_talent("Independent Targeting", [OW, BC], TWO_WEAPON + "; targets more than 10m apart"),
    **_talent("Inspire Wrath", [OW, BC],
              "needs primitive: effects on allies (grants Hatred to listeners on a Charm Test)"),
    **_talent("Iron Jaw", [DH, RT, DW, OW, BC],
              "needs primitive: a Toughness Test to ignore being Stunned"),
    **_talent("Las Weapon Expertise", [HOTE],
              "needs primitive: degrees-of-success riders (-5 to the target's Dodge per extra "
              "Degree with las weapons)"),
    **_talent("Las Weapon Mastery", [HOTE],
              "needs primitive: degrees-of-success riders (+1 Damage per two extra Degrees with "
              "las weapons)"),
    **_talent("Lasgun Barrage", [OW],
              "needs primitive: degrees-of-success riders (one extra Degree on semi- or "
              "full-auto Las fire without a Move Action)"),
})


# Batch 3 (corpus translator), each read from the row's full text or, where
# the row is the core book's one-line summary, from the private OCR
# (text_sha256 pins the repaired paragraph; the text stays in
# private/source-repairs).
_DW_MD = "Warhammer/40K Roleplay/Deathwatch/Rulebooks/Deathwatch - Core Rulebook.md"
_DH_MD = "Warhammer/40K Roleplay/Dark Heresy/Rulebooks/Dark Heresy - Core Rulebook.pdf.md"
_OW_MD = "Warhammer/40K Roleplay/Only War/Rulebooks/Only War - Core Rulebook.md"
_BC_MD = "Warhammer/40K Roleplay/Black Crusade/Rulebooks/Black Crusade - Core Rulebook.md"


def _mods(name, stats, value, kind, **extra):
    """A passive set of d100 test modifiers ("test.<k>", "test_pass.<k>")."""
    return dict(rule=dict(time="initial", effects=[
        dict(op="mod", stat=s, value=value, until="encounter", group=f"{name}.{s}") for s in stats]),
        params=[], kind=kind, **extra)


def _unarmed(primitive, bonus, **extra):
    """An unarmed profile: 1d10 + bonus (on the Wounds scale, doubled)."""
    effect = dict(op="profile", accuracy="$accuracy", dice=f"{D}d10", bonus=bonus,
                  power_category="unarmed")
    if primitive:
        effect["primitive"] = True
    return dict(rule=dict(time="main", effects=[effect]), params=["accuracy", "sb"],
                kind="unarmed attack", **extra)


# Unarmed Warrior (RT, DW, DH: Ascension): unarmed attacks 1d10-3+SB, still
# Primitive (the Armour-Points Primitive of these lines).
UNARMED_WARRIOR_OMITTED = ["not counting as Unarmed against armed opponents (no armed/unarmed "
                           "penalty in the engine)"]
# Unarmed Master (OW, BC): the Deadly Natural Weapons trait, i.e. the Natural
# Weapons trait (1d10+SB, counts as armed) without Primitive.
NATURAL_OMITTED = ["no Parry with natural weapons, cannot be disarmed, immune to Power Field "
                   "(no such rules on the card)"]
RITE_OMITTED = ["immunity to other effects of emotional disturbance and Mental Disorder changes "
                "(no such effects in the engine)"]
TRANSLATIONS.update({
    # Orthoproxy (RT): +20 to Willpower Tests to resist mind control or
    # interrogation (interrogation is out of the fight).
    ("wh40krp_talent", "Rogue Trader Core Rulebook", "Orthoproxy"): _mods(
        "orthoproxy", ["test.mind_control"], 20, "test modifier",
        omitted=["the bonus against interrogation (out of the fight)"]),
    # Mental Fortitude (Deathwatch: First Founding): +20 to resist
    # mind-influencing effects, Corruption and Insanity.
    ("wh40krp_talent", "Deathwatch: First Founding", "Mental Fortitude"): _mods(
        "mental-fortitude", ["test.mind_control"], 20, "test modifier",
        omitted=["the bonus to resist Corruption and Insanity Points (no such points in the "
                 "engine)"]),
    # Soul of Stone (DH: Ascension): immune to fear, pinning and intimidation.
    ("wh40krp_talent", "Dark Heresy: Ascension", "Soul of Stone"): _mods(
        "soul-of-stone", ["test_pass.fear", "test_pass.pinning", "test_pass.intimidation"], 1,
        "fear, pinning and intimidation immunity",
        omitted=["no Insanity from mundane horror, Corruption reduced by 5 and a Willpower Test "
                 "to ignore Corruption (no such points in the engine)"]),
    # Rite of Pure Thought (DH, DW): immune to Fear and Pinning (the rows are
    # the summary line; the full paragraph is the OCR's).
    ("wh40krp_talent", "Dark Heresy Core Rulebook", "Rite of Pure Thought"): _mods(
        "rite-of-pure-thought", ["test_pass.fear", "test_pass.pinning"], 1,
        "fear and pinning immunity", omitted=RITE_OMITTED,
        text_source=_DH_MD + " lines 19431-19445 (OCR)",
        text_sha256="b9006ff098e9468b9bf1fd364b27f5939b6ab2c4713ff1c1372e8f81b1f1dffd"),
    ("wh40krp_talent", "Deathwatch Core Rulebook", "Rite of Pure Thought"): _mods(
        "rite-of-pure-thought", ["test_pass.fear", "test_pass.pinning"], 1,
        "fear and pinning immunity", omitted=RITE_OMITTED,
        text_source=_DW_MD + " lines 13013-13023 (OCR)",
        text_sha256="697b309949d0455a9f23b230327bf9719716ae12e939d95b4c5b38a8d0213700"),
    # Peerless Marksman (DH: Ascension): +2 Damage with ranged weapons.
    ("wh40krp_talent", "Dark Heresy: Ascension", "Peerless Marksman"): dict(
        MIGHTY, omitted=["+4 Damage on Critical Damage (no 40K critical damage in the engine)",
                         "no -20 for called shots and no long or extended range penalties (no "
                         "called shots or 40K range bands in the engine)"]),
    ("wh40krp_talent", "Rogue Trader Core Rulebook", "Unarmed Warrior"): _unarmed(
        True, f"={{{D}*sb-{3 * D}}}", omitted=UNARMED_WARRIOR_OMITTED),
    ("wh40krp_talent", "Dark Heresy: Ascension", "Unarmed Warrior"): _unarmed(
        True, f"={{{D}*sb-{3 * D}}}", omitted=UNARMED_WARRIOR_OMITTED),
    ("wh40krp_talent", "Deathwatch Core Rulebook", "Unarmed Warrior"): _unarmed(
        True, f"={{{D}*sb-{3 * D}}}", omitted=UNARMED_WARRIOR_OMITTED,
        text_source=_DW_MD + " lines 13348-13356 (OCR)",
        text_sha256="db5ca54bb965658883612a80429c596e423e05d3344d86f30b444869709e90fe"),
    ("wh40krp_talent", "Only War Core Rulebook", "Unarmed Master"): _unarmed(
        False, f"={{{D}*sb}}", omitted=NATURAL_OMITTED,
        text_source=_OW_MD + " lines 17116-17120, 17167-17179 (OCR: Deadly Natural Weapons "
                             "and Natural Weapons traits)",
        text_sha256="6cb14faee35e9b6cab4c8275f1035af6e348c2b69870875413db61828b392b18"),
    ("wh40krp_talent", "Black Crusade Core Rulebook", "Unarmed Master"): _unarmed(
        False, f"={{{D}*sb}}", omitted=NATURAL_OMITTED,
        text_source=_BC_MD + " lines 21056-21060, 21163-21175 (OCR: Deadly Natural Weapons "
                             "and Natural Weapons traits)",
        text_sha256="0d67046d5c55c5dabdb76f0b3c722d40c8a33e0c0ffa6173bcc8fa36e364bb5b"),
})
# Resistance (RT, OW, BC): +10 to Tests to resist one chosen group, as the
# DH and DW rows already translate it.
for _book in (RT, OW, BC):
    TRANSLATIONS[("wh40krp_talent", _book, "Resistance")] = TRANSLATIONS[
        ("wh40krp_talent", "Dark Heresy Core Rulebook", "Resistance")]

GRANTS = "no combat effect: grants a psychic power, arcana or discipline (each power is its own row)"
PSY_RATING = "no combat effect: sets Psy Rating, the pr parameter every psychic power row reads"
SOCIAL_CONFLICT = "no combat effect: Social Conflict (an Opposed Test in a debate)"
DOS_HITS = ("needs primitive: degrees-of-success extra hits (the Only War and Black Crusade Swift "
            "and Lightning Attack actions, Half Actions printed in the combat chapter)")
COMRADES = "needs primitive: Only War Comrades and Orders"
RANGE_BANDS = ("needs primitive: 40K range bands (the long and extended range penalties this "
               "talent removes)")
INTO_MELEE = ("needs primitive: the 40K shooting-into-melee penalty (40K profiles carry none to "
              "waive)")
POWER_ROLL_MOD = ("needs primitive: a Power Roll modifier from a talent (power rows read only "
                  "Psy Rating and Willpower Bonus)")
RETALIATE = ("needs primitive: retaliatory damage on a psyker who targets this character (the "
             "psyker's Willpower Test or 1d10 + Willpower Bonus Damage)")
HORDES = "needs primitive: Hordes (magnitude damage)"
DHDH, DHDD, DHRH = ("Dark Heresy: Daemon Hunter", "Dark Heresy: Disciples of the Dark Gods",
                    "Dark Heresy: The Radical's Handbook")

GAPS.update({
    **_talent("Lasgun Volley", [HOTE], COMRADES + " (+1 Damage per Comrade in a Ranged Volley "
              "Order, max +3, with las weapons)"),
    **_talent("Legion Weapon Training", [BC], PROFICIENCY + " (every group but Exotic)"),
    **_talent("Light Sleeper", [DH, DW],
              "no combat effect: counts as awake for Awareness Tests and surprise while asleep "
              "(fights in the engine start awake)"),
    **_talent("Lightning Attack", [OW, BC], DOS_HITS),
    **_talent("Swift Attack", [OW], DOS_HITS),
    **_talent("Litany of Hate", [RT],
              "needs primitive: effects on allies (extends Hatred's +10 Weapon Skill against the "
              "hated group to allies on a Charm Test)"),
    **_talent("Machinator Array", [RT, DHA],
              "needs primitive: characteristic changes that re-derive the card (S and T +10, Ag "
              "and Fel -5) and mechadendrite-mounted weapons"),
    **_talent("Machine Spirit Empathy", [DHA],
              "needs primitive: weapon jams (un-jams by touch, or Intelligence Bonus weapons in "
              "10m on a Test); the rest are out-of-fight Tech-Use, Inquiry and Lore bonuses"),
    **_talent("Marksman", [RT, OW, BC], RANGE_BANDS),
    **_talent("Master & Commander", [RT], GANG_UP + " (allies take none of its penalties for a "
              "Round; +10 to armsmen in a boarding action)"),
    **_talent("Mechadendrite Use", [OW, BC], PROFICIENCY + " (mechadendrites)"),
    **_talent("Melee Weapon Training", [DH, RT, DW], PROFICIENCY + " (melee weapon groups)"),
    **_talent("Pistol Weapon Training", [RT], PROFICIENCY + " (pistol groups)"),
    **_talent("Thrown Weapon Training", [RT], PROFICIENCY + " (thrown weapons)"),
    **_talent("Weapon Training", [OW, BC], PROFICIENCY + " (one weapon group)"),
    **_talent("Melta Weapon Expertise", [HOTE],
              "needs primitive: a weapon range modifier (melta range + 2 x Ballistic Skill "
              "Bonus metres)"),
    **_talent("Melta Weapon Mastery", [HOTE],
              "needs primitive: degrees-of-success riders (+2 Penetration per two extra Degrees "
              "with melta weapons)"),
    **_talent("Mental Fortress", [DH], RETALIATE + "; the row is the summary line, the effect "
              "read from the OCR of the book page"),
    **_talent("Mimic", ["Black Crusade: Tome of Excess"], SOCIAL_CONFLICT),
    **_talent("Nerves of Steel", ["Black Crusade: Tome of Excess"], SOCIAL_CONFLICT),
    **_talent("Polygot", ["Black Crusade: Tome of Excess"], SOCIAL_CONFLICT),
    **_talent("Modify Payload", [HOTE],
              "needs primitive: the Blast and Smoke qualities (a Tech-Use Test raises a prepared "
              "grenade's Damage and Blast); the row's tail is Ranged Weapon Expert's text"),
    **_talent("Plasma Weapon Expertise", [HOTE],
              "needs primitive: the Overheats quality (overheats only on 96+ or a Jam)"),
    **_talent("Plasma Weapon Mastery", [HOTE],
              "needs primitive: the Maximal quality (a fire mode adding Damage, Penetration and "
              "Blast)"),
    **_talent("Precise Blow", [DW],
              "needs primitive: called shots (choosing the hit location; random locations exist)"),
    **_talent("Quick Draw", [RT, OW, BC],
              "needs primitive: readying a weapon (the Ready action this talent makes Free; "
              "cards start armed)"),
    **_talent("Ranged Weapon Expert", [HOTE],
              "needs primitive: the Aim action (a Free Aim once per encounter with the chosen "
              "group; the row's text continues in the Modify Payload row)"),
    **_talent("Rite of Banishment", [DHDH],
              "needs primitive: a warded area that strips the Daemonic trait from a chosen daemon "
              "and bars it (Very Hard Willpower Test to cross)"),
    **_talent("Rite of Static Overload", [HOTE],
              "needs primitive: the Shocking quality (cybernetic-limb attacks gain it for "
              "Intelligence Bonus Rounds on a Tech-Use Test)"),
    **_talent("Sicarius Tutoring", [DHDH],
              "needs primitive: talent grants chosen by career (each granted talent is its own "
              "row; the Imperial Psyker gains one Wound)"),
    **_talent("Sidearm", [OW, BC], TWO_WEAPON),
    **_talent("Slayer of Daemons", [DW],
              "needs primitive: an attack and damage bonus against daemons (+10 Weapon Skill and "
              "+2 melee Damage, read from the OCR; 40K cards carry no daemon type)"),
    **_talent("Solid Projectile Weapon Expertise", [HOTE],
              "needs primitive: weapon jams and reloading (clearing a jam also reloads and loses "
              "one Round, not the clip)"),
    **_talent("Solid Projectile Weapon Mastery", [HOTE],
              "needs primitive: the Proven (X) quality (X = half Ballistic Skill Bonus)"),
    **_talent("Sprint", [DH, DW],
              "needs primitive: 40K Full Move and Run actions (Agility Bonus extra metres, a "
              "doubled Run, Fatigue on consecutive use; read from the OCR)"),
    **_talent("Storm of Iron", [OW],
              "needs primitive: automatic fire (semi- and full-auto extra hits allocated within "
              "5m)"),
    **_talent("Storm of Iron", [BC], HORDES),
    **_talent("Whirlwind of Death", [BC], HORDES),
    **_talent("Subversive Programming", ["Rogue Trader: Hostile Acquisitions"],
              "needs primitive: control of an enemy's actions (commands a Machine creature of "
              "Intelligence 20 or less on an Opposed Tech-Use Test)"),
    **_talent("Swift Suture", [HOTE], "needs primitive: the Blood Loss condition and First Aid"),
    **_talent("Takedown", [DH, DW],
              "needs primitive: a stun attack (a hit deals no Damage; the target makes a "
              "Toughness Test or is Stunned for 1 Round)"),
    **_talent("Target Selection", [DW, OW, BC, DHA], INTO_MELEE),
    **_talent("Transcendent Hate", [DHA],
              "needs primitive: an attack modifier against one declared enemy (+10 Weapon Skill) "
              "and effects on allies"),
    **_talent("Two-Weapon Wielder", [DH, RT, DW, OW, BC], TWO_WEAPON),
    **_talent("Unarmed Warrior", [OW, BC],
              "needs primitive: damage die cap (Primitive X): the Natural Weapons trait the "
              "talent grants is 1d10+SB, Primitive (7)"),
    **_talent("Unholy Devotion", [BC],
              "needs primitive: minions who take hits for the character (an Agility Test within "
              "Agility Bonus metres)"),
    **_talent("Veteran Comrade", [HOTE], COMRADES + " (+5 to Volley and Close Quarters Orders)"),
    **_talent("Void Tactician", [RT],
              "no combat effect: starship gunnery (+10 Ballistic Skill to fire a starship's "
              "guns; no starship combat in the engine)"),
    **_talent("Whispers", [RT], "no combat effect: investigation and Inquiry test bonus"),
    # Psychic-adjacent talents.
    **_talent("Ascended Psychic Power", [DHA], GRANTS),
    **_talent("Major Arcana", [DHRH, DHDD], GRANTS),
    **_talent("Minor Arcana", [DHRH, DHDD], GRANTS),
    **_talent("Minor Psychic Power", [DH], GRANTS),
    **_talent("Navigator", [RT], "no combat effect: the Navigator gene (Navigator Powers are "
              "their own rows)"),
    **_talent("Navigator Power", [RT], GRANTS),
    **_talent("Psychic Discipline", [RT], GRANTS),
    **_talent("Psy Rating", [RT, DW, BC], PSY_RATING),
    **_talent("Psy Rating 1", [DH], PSY_RATING),
    **_talent("Psy Rating 2", [DH], PSY_RATING),
    **_talent("Emperor's Tarot", [DHDH],
              "no combat effect: divination (a Lore Test once per session)"),
    **_talent("Blasphemous Incantation", [BC],
              "needs primitive: a per-casting Psy Rating bonus (+1 for a Half Action longer Focus "
              "Power Test), Psychic Phenomena and Perils of the Warp; row truncated, read from "
              "the OCR"),
    **_talent("Blood God’s Contempt", [BC],
              "needs primitive: a Willpower Test to ignore a psychic power aimed at the character "
              "(an Infamy Point spent; Frenzy on a failure)"),
    **_talent("Born in the Saddle", ["Deathwatch: First Founding"],
              "needs primitive: vehicles (bike Dodge without the size penalty, 180-degree turns)"),
    **_talent("Child of the Warp", [BC],
              "needs primitive: Pushing psychic powers and Psychic Phenomena (+1 Psy Rating when "
              "Pushing)"),
    **_talent("Corpus Conversion", [DH], POWER_ROLL_MOD + " (Willpower Bonus added per 2 Damage "
              "self-inflicted; read from the OCR)"),
    **_talent("Corpus Conversion", [BC],
              "needs primitive: bonus Degrees on a Focus Power Test paid with Toughness Damage "
              "and Corruption"),
    **_talent("Discipline Focus", [DH], POWER_ROLL_MOD + " (+2 for one Discipline)"),
    **_talent("Power Well", [DH], POWER_ROLL_MOD + " (+1 per selection; read from the OCR)"),
    **_talent("Fuelled by Flesh", [DHRH],
              "needs primitive: a re-roll of a failed arcana for 1d5 self-Damage, -20 to resist "
              "disease and poison and +1d10 from Toxic hits"),
    **_talent("Master Sorcerer", [DHRH, DHDD],
              "needs primitive: immunity to Daemonic Presence and Daemonic Mastery Tests (its "
              "effective Psy Rating 4 is the pr parameter)"),
    **_talent("Mental Aegis", [DHA],
              RETALIATE + "; plus +10 to resist psychic effects and re-rolls against mind powers"),
    **_talent("Mental Maze", [HOTE],
              "needs primitive: Fate Points spent for extra Degrees on an Opposed psychic Test"),
    **_talent("Power of the Warp", [DHRH],
              "needs primitive: a temporary Psy Rating with chosen powers (Psy Rating 4 for 10 "
              "Rounds; an automatic Wound per 9 rolled)"),
})


# Batch 4 (corpus translator), each read from the row's full text (the Only
# War Enfeeble row's tail from the OCR of the book page). Dark Heresy powers
# use the engine's own Power Roll (abilities POWER_ROLL: Psy Rating d10 plus
# Willpower Bonus against the Threshold, Overbleed tiers per ``step``); the
# Focus Power Test lines use the d100 Willpower test (D100_TEST). 40K Energy
# damage is reduced by Armour and Toughness Bonus, the card's DR, so a Pen 0
# bolt is a "physical" energy packet; damage that ignores Armour and Toughness
# is a non-physical packet. Damage is on the doubled Wounds scale (D).
def _power_roll(threshold, effects=None, step=None, tiers=None):
    e = dict(op="power_roll", dice="={pr}d10", bonus="$wpb", threshold=threshold)
    if effects is not None:
        e["effects"] = effects
    if tiers is not None:
        e.update(step=step, degrees={"$tiers": dict(tiers, upto=f"={{(10*pr+wpb-{threshold})//{step}}}")})
    return e


def _bolt(value, metres, kind="physical", **extra):
    return dict(op="energy", target="other", kind=kind, value=value,
                max_range=_feet(metres), **extra)


def _feet(metres):
    return max(5, int(round(metres * 3.28)))


TRANSLATIONS.update({
    # Bio-lightning (DH core): Threshold 14, Half Action, 10m: 1d10 + WP Bonus
    # Energy Damage to one target; Overbleed: another bolt per 10 points.
    ("wh40krp_psychic", "Dark Heresy — Core", "Bio-lightning"): dict(
        rule=dict(time="main", effects=[_power_roll(
            14, effects=[_bolt(f"={{{D}}}d10{{{D}*wpb}}", 10)], step=10,
            tiers=dict(effects=[_bolt(f"={{{D}}}d10{{{D}*wpb}}", 10, packets="$k")]))]),
        params=["pr", "wpb"], kind="psychic bolt",
        omitted=["+10 m of range per 5 points of Overbleed (the bolts keep the base 10 m)",
                 "extra bolts at a different target (the engine's target is the one opponent)"]),
    # Fire Bolt (DH core): Threshold 11, Half Action, 100m; a Challenging
    # (+0) Willpower Test strikes the target for 1d10+5 Energy Damage;
    # Overbleed: another bolt per 5 points, each with its own Willpower Test.
    ("wh40krp_psychic", "Dark Heresy — Core", "Fire Bolt"): dict(
        rule=dict(time="main", effects=[_power_roll(
            11, effects=[dict(op="test", stat="wp", kind="psychic_bolt", modifier=0, dos="tens",
                              effects=[_bolt(f"{D}d10+{5 * D}", 100)])], step=5,
            tiers=dict(effects=[{"$repeat": dict(times="$k", effects=[dict(
                op="test", stat="wp", kind="psychic_bolt", modifier=0, dos="tens",
                effects=[_bolt(f"{D}d10+{5 * D}", 100)])])}]))]),
        params=["pr", "wpb"], kind="psychic bolt",
        omitted=["extra bolts at different targets (the engine's target is the one opponent)"]),
    # Fire Storm (DH core): Threshold 16, Half Action, 50m: 1d10+5 Energy
    # Damage to everything within 6 m of the point; Overbleed: +1d10 per 5.
    ("wh40krp_psychic", "Dark Heresy — Core", "Fire Storm"): dict(
        rule=dict(time="main", effects=[_power_roll(16, step=5, tiers={
            "from": 0, "effects": [_bolt(f"={{{D}+{D}*k}}d10{{{5 * D}}}", 50, radius=_feet(6),
                                         center="other")]})]),
        params=["pr", "wpb"], kind="psychic area damage"),
    # Enhanced Senses (DH core): Threshold 10, Half Action, sustained: +30 to
    # all Tests with one chosen sense.
    ("wh40krp_psychic", "Dark Heresy — Core", "Enhanced Senses"): dict(
        rule=dict(time="main", effects=[_power_roll(10, effects=[dict(
            op="mod", stat="test.$sense", value=30, until="encounter",
            group="enhanced-senses.$sense")])]),
        params=["pr", "wpb", "sense"], kind="test modifier",
        omitted=["another sense per 5 points of Overbleed (one chosen sense on the sheet)"]),
    # Flesh Like Iron (DH: Disciples of the Dark Gods): Threshold 18, Half
    # Action, sustained: Toughness Bonus +2, +1 more per 5 points of
    # Overbleed, at most triple the normal Toughness Bonus.
    ("wh40krp_psychic", "Dark Heresy — Disciples of the Dark Gods", "Flesh Like Iron"): dict(
        rule=dict(time="main", effects=[_power_roll(18, step=5, tiers={
            "from": 0, "effects": [dict(op="mod", stat="char.tb", value="={min(2+k, 2*tb)}",
                                        until="encounter", group="flesh-like-iron.tb")]})]),
        params=["pr", "wpb", "tb"], kind="toughness buff",
        omitted=["Agility Bonus -1 (the card's movement is fixed when it is built)"]),
    # Chaos Mind (Rogue Trader: Into the Storm): Half Action, Opposed
    # Willpower, 1m x Psy Rating: 1d10 + Psy Rating Damage not reduced by
    # Armour or Toughness.
    ("wh40krp_psychic", "Rogue Trader — Into the Storm", "Chaos Mind"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="tens",
            opposed=dict(stat="wp"),
            effects=[dict(op="energy", target="other", kind="psychic",
                          value=f"={{{D}}}d10{{{D}*pr}}", max_range="={feet(pr)}")])]),
        params=["pr"], kind="psychic damage",
        omitted=["immunity of Daemons, warp creatures and Untouchables (40K cards carry no "
                 "such trait)",
                 "1d5 Insanity Points on a failed Focus Power Test (the engine's fail branch is "
                 "the lost Opposed Test, not the psyker's own failure)"]),
    # Celeritous Sense (Black Crusade: Tome of Fate): Half Action, Challenging
    # (+0) Focus Power Test, sustained: + 5 x Psy Rating to Perception and to
    # Evasion (Dodge and Parry) Tests.
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Celeritous Sense"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="plus_one",
            effects=[dict(op="mod", stat="test.per", value="={5*pr}", until="encounter",
                          group="celeritous-sense.per"),
                     dict(op="mod", stat="dodge", value="={half(pr)}", until="encounter",
                          group="celeritous-sense.dodge"),
                     dict(op="mod", stat="defense", value="={half(pr)}", until="encounter",
                          group="celeritous-sense.parry")])]),
        params=["pr"], kind="defense buff",
        omitted=["Zealous Hatred on a 9 or 10 (no 40K critical damage in the engine)",
                 "the narrative sensing riders"]),
    # Ancestors' Rage (Deathwatch core): Full Action, sustained: Weapon Skill
    # + 5 x Psy Rating (at most 95) and Exotic melee weapon talents.
    ("wh40krp_psychic", "Deathwatch — Core", "Ancestors’ Rage"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="tens",
            effects=[dict(op="mod", stat="accuracy", value="={min(5*pr, 95-ws)//5}",
                          until="encounter", group="ancestors-rage.attack"),
                     dict(op="mod", stat="defense", value="={min(5*pr, 95-ws)//10}",
                          until="encounter", group="ancestors-rage.parry")])]),
        params=["pr", "ws"], kind="attack buff",
        omitted=["casting it on another Battle-Brother instead (no effects on allies)",
                 "Exotic melee weapon talents (weapon proficiency: no untrained penalty in the "
                 "engine)"]),
})

GRANTS_ONE = "no combat effect: grants one more psychic power (each power is its own row)"
PSY_SORCERER = ("no combat effect: an effective Psy Rating of 2 (the pr parameter) and Arcana "
                "powers, each its own row")
PHENOMENA = "needs primitive: Psychic Phenomena and Perils of the Warp"
DAEMONIC = ("needs primitive: the Daemonic trait on 40K cards (the power affects only daemons "
            "or warp entities)")
CONTROL = ("needs primitive: control of an enemy's actions (a simple command for one Round, or "
           "the psyker splitting his Actions with the target, on an Opposed Willpower Test)")
FATIGUE = "needs primitive: 40K Fatigue levels"
STUN = "needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target)"
ALLIES = "needs primitive: effects on allies"
FLAME = "needs primitive: the Flame quality (an Agility Test or catch fire)"
OPEN_FLAME = ("needs primitive: the Open Flame rule (a source of fire within Psy Rating metres "
              "the power originates from)")
RANGED_VS_BEARER = "needs primitive: modifier to ranged attacks against the bearer only"
PD, PDD, PDA = ("Dark Heresy — Core", "Dark Heresy — Disciples of the Dark Gods",
                "Dark Heresy — Ascension")
PRT, PNP, PIS = "Rogue Trader — Core", "Rogue Trader — The Navis Primer", "Rogue Trader — Into the Storm"
PDW, PFF = "Deathwatch — Core", "Deathwatch — First Founding"
PBC, PTF, POW = "Black Crusade — Core", "Black Crusade — Tome of Fate", "Only War"


def _psy(name, books, gap):
    return {("wh40krp_psychic", b, name): gap for b in books}


GAPS.update({
    **_talent("Psychic Power", [DH], GRANTS_ONE),
    **_talent("Psychic Technique", [DW], GRANTS_ONE),
    **_talent("Sorcerer", [DHRH, DHDD], PSY_SORCERER),
    **_talent("Sublime Arts", [DHDD],
              "no combat effect: Arcana cast without words or gestures at +2 Threshold (no "
              "silence or binding in the engine to cast through), the row's tail is the Mask of "
              "Flesh arcana"),
    **_talent("Righteous Blow", [HOTE],
              "needs primitive: 40K critical damage (Righteous Fury rolled twice, the higher "
              "taken, on three or more Degrees)"),
    **_talent("Sacrifice", [BC],
              "needs primitive: a Focus Power Test bonus from a slain sacrificial victim (+5 per "
              "Degree of a Forbidden Lore Test) and " + PHENOMENA[len("needs primitive: "):]
              + " burst through the victim"),
    **_talent("Warp Lock", [OW, BC], PHENOMENA + " (one result ignored per session for 1d5 "
              "Damage and a Turn without Focus Power Tests)"),
    # Psychic powers, rank order.
    **_psy("Abhorrent Ward", [PBC],
           "needs primitive: a Willpower Test an attacker must pass to target the psyker (-5 x "
           "Psy Rating; failure forbids the attack); and " + PHENOMENA[len("needs primitive: "):]),
    **_psy("Acquiescence", [PBC], STUN + " for one Round per Degree, unconscious on a "
           "five-Degree win"),
    **_psy("Aegis of Euphedros", [PTF],
           "needs primitive: the Incorporeal and Hover traits gained mid-fight, and Psychic "
           "Strength"),
    **_psy("Aether Doldrums", [PNP],
           "needs primitive: an area that penalises Focus Power Tests and stuns daemons (40K "
           "cards carry no Daemonic trait)"),
    **_psy("Agony", [PDD],
           "needs primitive: a Toughness Test at the start of each of the target's Rounds "
           "limiting it to a Half Action (no Actions and Fatigue on a 3-Degree failure)"),
    **_psy("Alter Memories", [PNP], NO_FIGHT + " (erases or implants memories by touch)"),
    **_psy("Astrotelepathy", [PDW], NO_FIGHT + " (astropathic messages across the void, the "
           "row's tail is the next power's text)"),
    **_psy("Augury", [PRT, PDW], NO_FIGHT + " (a Tarot reading that answers one question)"),
    **_psy("Auto-séance", [PIS], NO_FIGHT + " (boosts another psyker's Divination powers)"),
    **_psy("Avenger", [PDW],
           "needs primitive: the Spray and Flame qualities (a heavy flamer shot: cone, Agility "
           "Test to avoid, catching fire) with Pen 2 x Psy Rating"),
    **_psy("Awareness", [PD],
           "needs primitive: an Initiative change mid-fight (Willpower Bonus to Initiative, more "
           "per 10 Overbleed; Initiative modifiers apply only when the fight rolls Initiative)"),
    **_psy("Banishment", [PIS, PDA], DAEMONIC + " (1d10 per Degree ignoring Armour and "
           "Toughness; destroyed on a five-Degree win)"),
    **_psy("Barrier", [PDA],
           "needs primitive: damage immunity by 40K weapon class (Primitive and SP immune, Bolt, "
           "Las, Plasma, Melta halved; weapon classes are not damage kinds)"),
    **_psy("Bastion of the Imperium", [PNP],
           ALLIES + " (damage reduction of Psy Rating on a touched ally, ending after one attack "
           "plus one per Degree)"),
    **_psy("Beacon", [PIS], NO_FIGHT + " (a psychic beacon for navigation)"),
    **_psy("Befuddling Curse", [PTF],
           "needs primitive: the Hallucinogenic (X) quality and Disorders"),
    **_psy("Black Channelling", [PDD], DAEMONIC + " (Regeneration and Initiative for daemons in "
           "20 m)"),
    **_psy("Black Sleep", [PNP], FATIGUE + " (an area Opposed Willpower Test)"),
    **_psy("Blade of Baleful Might", [PTF],
           "needs primitive: weapon qualities chosen per Degree for the psyker's force weapon "
           "(Flame, Power Field, Tearing, Felling, Warp Weapon...)"),
    **_psy("Blessed by the Emperor", [PRT], RANGED_VS_BEARER + " (and allies within 5 m x Psy "
           "Rating)"),
    **_psy("Blessing of Magnus", [PTF],
           "needs primitive: the Heavily Damaged condition, a Free Aim and a Reaction Willpower "
           "Test that cancels a psychic power"),
    **_psy("Blinding Flash", [PD],
           "needs primitive: 40K blindness (sight Tests failed, half speed, -20 to fighting "
           "Tests) for 1d10 x Psy Rating Rounds on all within 12 m"),
    **_psy("Blood Boil", [PD, PTF], FATIGUE + " (levels per Degree on an Opposed Test, then "
           "Damage)"),
    **_psy("Blood Boil", [PDW],
           FATIGUE + " (one on the Librarian per use) and a death burst (2d10 Energy within 5 m "
           "when the target dies)"),
    **_psy("Blood Lance", [PDW],
           "needs primitive: a line area hitting friend and foe, soaked by Armour but not "
           "Toughness"),
    **_psy("Bloodboil", [PDA], FATIGUE + " (one on the psyker per use); 1d10 per Degree to every "
           "enemy within 4 m"),
    **_psy("Bolt of Change", [PBC], PSY_PEN + "; plus Felling and Corruption"),
    **_psy("Boon of Tzeentch", [PBC],
           "needs primitive: a per-casting Psy Rating bonus for the next power (and its Pen 4 "
           "Shocking self-hit)"),
    **_psy("Burning Fist", [PD],
           "needs primitive: a sustained change to the unarmed profile (1d10+SB Energy, not "
           "Primitive) after the Power Roll"),
    **_psy("Butcher’s Offering", [PTF], "needs primitive: a trigger on slaying a foe"),
    **_psy("Call Creatures", [PD], NO_FIGHT + " (vermin arrive after 2d10 minutes and do not "
           "serve)"),
    **_psy("Call Flame", [PD],
           "needs primitive: a sustained change to the unarmed profile (+2 Damage, Energy) after "
           "the Power Roll"),
    **_psy("Call of Faith", [PNP], ALLIES + " (ignoring Critical Damage)"),
    **_psy("Call to Arms", [PDW],
           "needs primitive: a summon of 40K profiles (Psy Rating Imperial Guardsmen, Deathwatch "
           "core p. 376) over an Extended (2) action; the row's tail is the next power"),
    **_psy("Cedron’s Twin", [PTF], NO_FIGHT + " (an illusory double for Deceive Tests, it "
           "cannot fight)"),
    **_psy("Cellular Control", [PD],
           "needs primitive: a Toughness Test each sustained Round (1d5 Damage ignoring Armour "
           "and TB on a failure); one chosen option such as +10 to a characteristic"),
    **_psy("Cellular Control", [PTF],
           "needs primitive: poison (Toxic) and Fatigue immunity; the other options are "
           "environmental"),
    **_psy("Chameleon", [PD], RANGED_VS_BEARER + " (-20) and +30 Concealment"),
    **_psy("Chitin Shell", [PTF],
           "needs primitive: Armour Points added by location mid-fight (2 per Degree to "
           "unarmoured locations)"),
    **_psy("Choir of Poxes", [PBC], STUN + "; an area Opposed Toughness Test for 1d10 + Psy "
           "Rating Damage"),
    **_psy("Chorus of the Righteous", [PNP], ALLIES + " (+5 WS and BS, +5 per Degree)"),
    **_psy("Common Thoughts", [PNP], NO_FIGHT + " (a telepathic link to talk, -30 to lie)"),
    **_psy("Compel", [PD, PRT, PBC], CONTROL),
    **_psy("Dominate", [PD, PRT, PDW, POW], CONTROL),
    **_psy("Conflagration", [PDA], PSY_PEN + "; plus catching fire and a suffocating smoke "
           "cloud"),
    **_psy("Constrict", [PD], "needs primitive: suffocation (a Full Action Toughness Test each "
           "Round)"),
    **_psy("Corax’s Ingenuity", [PFF], ALLIES + " (an immediate Half Action with all enemies "
           "surprised)"),
    **_psy("Corpse Burst", [PTF],
           "needs primitive: a blast centred on a corpse, with Toxic, Tearing and Pinning and a "
           "Fear (2) Test"),
    **_psy("Daemon Wrack", [PDD], DAEMONIC + " (Malediction or Daemonic Mastery)"),
    **_psy("Death Grip", [PIS], "needs primitive: the Shocking quality (1d10 + Psy Rating "
           "Rending ignoring Armour and Toughness, Stun on a Toughness Test)"),
    **_psy("Death’s Messenger", [PDD], "needs primitive: the Tearing quality on the psyker's next "
           "hits"),
    **_psy("Deff Wave", [PNP],
           "needs primitive: a cone with an Agility or Toughness Test and the Unstable quality"),
    **_psy("Defraud", [PNP], NO_FIGHT + " (a bonus to the next Interaction Test)"),
    **_psy("Delude", [PRT, PBC], NO_FIGHT + " (a bonus to Interaction Tests against the "
           "target)"),
    **_psy("Desperate Transmogriﬁcation", [PNP],
           "needs primitive: Corruption Points equal to the Damage healed (a linked roll)"),
    **_psy("Detect Taint", [PIS], NO_FIGHT + " (senses warp taint)"),
    **_psy("Deus Ex Ferrum", [PFF], ALLIES + " (+10 Strength and Toughness to Psy Rating "
           "Battle-Brothers, more per cybernetic)"),
    **_psy("Dirge of Decay", [PTF],
           "needs primitive: an area harming only creatures already damaged (Toughness Test or "
           "Psy Rating Rending Damage ignoring Armour and TB)"),
    **_psy("Dis Iz Takin’ Too Long!", [PNP], "needs primitive: a free Run or Charge (+2 m per "
           "Degree)"),
    **_psy("Divination", [PDW], NO_FIGHT + " (locates a known object or person)"),
    **_psy("Divine Shot", [PD], "needs primitive: an automatic hit with the psyker's ranged "
           "weapon (no attack roll, no Dodge)"),
    **_psy("Divining the Future", [PRT], NO_FIGHT + " (a Tarot reading that answers one "
           "question)"),
    **_psy("Doombolt", [PBC], PSY_PEN),
    **_psy("Drain Vigour", [PDD],
           "needs primitive: a repeating Willpower Test each Round with one 1d10 loss shared by "
           "Strength, Toughness and Agility"),
    **_psy("Dull Pain", [PD], FATIGUE + " (removes levels)"),
    **_psy("Ebb and Flow", [PNP],
           "needs primitive: denying the target its Reactions while sustained, and +10 to Dodge "
           "or Parry its attacks"),
    **_psy("Echoes of Malice", [PTF], ALLIES + " (allies attack by Reaction; enemies lose "
           "Actions)"),
    **_psy("Ecstatic Oblivion", [PBC],
           "needs primitive: Unnatural Strength and Agility gained mid-fight and immunity to "
           "stun and Fatigue"),
    **_psy("Embrace of Emptiness", [PNP], FATIGUE + " and halved movement on an unwilling "
           "target (the willing trance lasts days)"),
    **_psy("Endurance", [POW], ALLIES + " (Wounds healed on Psy Rating allies and the psyker; "
           "Pinning removed)"),
    **_psy("Endure Flames", [PDD],
           "needs primitive: immunity to Flame weapons and halved Plasma and Melta damage (40K "
           "weapon classes are not damage kinds)"),
    **_psy("Enduring Faith", [PNP], FATIGUE + " (removes levels from allies)"),
    **_psy("Enfeeble", [POW], STUN + " for one Round, and Fatigue on doubles; the row is "
           "truncated, its tail read from the OCR"),
    **_psy("Enrage", [PDA], "needs primitive: a forced charge at the psyker (ranged weapons "
           "dropped, -30 WS) for one turn"),
    **_psy("Evil Eye", [PNP], "needs primitive: the Unreliable quality on the target's weapons "
           "and a curse lasting days"),
    **_psy("Eye of Oblivion", [PNP], "needs primitive: extra Damage on the first hit each Turn "
           "against one chosen foe"),
    **_psy("Fate Loom", [PTF], "needs primitive: Infamy Points and delayed drawbacks"),
    **_psy("Fear the Darkness", [PDW], "needs primitive: a Fear rating granted to allies"),
    **_psy("Fearful Aura", [PD], "needs primitive: a Fear rating on the psyker (Fear 2, +1 per "
           "10 Overbleed)"),
    **_psy("Field of Pestilence", [PBC], "needs primitive: difficult ground (an Agility Test or "
           "fall when moving faster than a Half Move)"),
    **_psy("Fiery Form", [POW], FLAME + "; a sustained aura blast each Turn"),
    **_psy("Fire Barrage", [PTF], OPEN_FLAME),
    **_psy("Fire Bolt", [PTF], OPEN_FLAME),
    **_psy("Fire Storm", [PTF], OPEN_FLAME),
    **_psy("Fire Shield", [POW], "needs primitive: retaliatory damage on anyone "
           "who hits the psyker (Psy Rating Energy Damage ignoring Armour and Toughness)"),
    **_psy("Flame Breath", [POW], FLAME),
    **_psy("Flameshroud", [PDA], "needs primitive: immunity to Flame weapons, halved las, plasma "
           "and melta damage, and catching fire on melee contact"),
    **_psy("Flash Bang", [PD], STUN + " (a Routine Willpower Test for all within 20 m)"),
    **_psy("Flesh Mould", [PTF], "needs primitive: traits gained mid-fight (Natural Armour, "
           "Natural Weapons, Multiple Arms, Flyer...)"),
})


# Batch 5 (corpus translator), each read from the row's full text (Foul Cage,
# Lash of Submission, Glimpse and Inspire of the Black Crusade core from the
# OCR of the book page, where the row breaks at a page or table).
def _force_bolt(dice_bonus):
    # Force Bolt (DH core): Test Willpower to hit, then Impact Damage; range
    # 10 m x Willpower Bonus.
    return dict(op="test", stat="wp", kind="psychic_bolt", modifier=0, dos="tens",
                effects=[dict(op="energy", target="other", kind="physical",
                              value=f"={{{D}}}d10{{{D}*({dice_bonus})}}",
                              max_range="={feet(10*wpb)}")])


def _pain(stat_values, group):
    return [dict(op="mod", target="other", stat=stat, value=value, until="encounter",
                 group=f"{group}.{stat}") for stat, value in stat_values]


TRANSLATIONS.update({
    # Force Bolt (DH core): Threshold 13, Half Action, 10 m x WP Bonus; a
    # Willpower Test hits for 1d10 + WP Bonus Impact Damage; Overbleed: +1
    # Damage per 5 points.
    ("wh40krp_psychic", "Dark Heresy — Core", "Force Bolt"): dict(
        rule=dict(time="main", effects=[_power_roll(13, step=5, tiers={
            "from": 0, "effects": [_force_bolt("wpb+k")]})]),
        params=["pr", "wpb"], kind="psychic bolt"),
    # Force Barrage (DH core): Threshold 21, Full Action; as Force Bolt with
    # one bolt per point of WP Bonus; Overbleed: another bolt per 5 points.
    ("wh40krp_psychic", "Dark Heresy — Core", "Force Barrage"): dict(
        rule=dict(time="main", effects=[_power_roll(21, step=5, tiers={
            "from": 0, "effects": [{"$repeat": dict(times="={wpb+k}",
                                                    effects=[_force_bolt("wpb")])}]})]),
        params=["pr", "wpb"], kind="psychic bolt",
        omitted=["bolts at different targets (the engine's target is the one opponent)"]),
    # Psychic Crush (DH core): Threshold 17, Half Action, 10 m; Opposed Test
    # of Willpower against the target's Toughness: 1d10 + WP Bonus Impact
    # Damage, +2 per Degree of Success.
    ("wh40krp_psychic", "Dark Heresy — Core", "Psychic Crush"): dict(
        rule=dict(time="main", effects=[_power_roll(17, effects=[dict(
            op="test", stat="wp", modifier=0, dos="tens", opposed=dict(stat="t"),
            degrees={"$tiers": {"from": 0, "upto": 9, "effects": [_bolt(
                f"={{{D}}}d10{{{D}*(wpb+2*k)}}", 10)]}})])]),
        params=["pr", "wpb"], kind="psychic damage",
        omitted=["+10 m of range per 5 points of Overbleed (the power keeps the base 10 m)"]),
    # Inflict Pain (DH core): Threshold 8, Half Action, sustained, 100 m; on a
    # failed Willpower Test the target takes -10 to all Tests (WS and BS
    # Tests too: -2 to hit, -1 to Parry and Dodge, as Harrier Imps).
    ("wh40krp_psychic", "Dark Heresy — Core", "Inflict Pain"): dict(
        rule=dict(time="main", effects=[_power_roll(8, effects=[dict(
            op="test", target="other", stat="wp", modifier=0, dos="tens",
            fail=_pain((("test.all", -10), ("accuracy", -2), ("defense", -1), ("dodge", -1)),
                       "inflict-pain"))])]),
        params=["pr", "wpb"], kind="test penalty",
        omitted=["another target per 10 points of Overbleed (the engine's target is the one "
                 "opponent)"]),
    # My Will, Known (DH: Ascension): Threshold 20, Full Action, sustained:
    # +10 to Ballistic Skill, Weapon Skill, Dodge and Parry Tests.
    ("wh40krp_psychic", "Dark Heresy — Ascension", "My Will, Known"): dict(
        rule=dict(time="main", effects=[_power_roll(20, effects=[
            dict(op="mod", stat="accuracy", value=2, until="encounter",
                 group="my-will-known.attack"),
            dict(op="mod", stat="dodge", value=1, until="encounter", group="my-will-known.dodge"),
            dict(op="mod", stat="defense", value=1, until="encounter",
                 group="my-will-known.parry")])]),
        params=["pr", "wpb"], kind="attack and defense buff",
        omitted=["sensing the locations and surface thoughts of creatures in range",
                 "sharing the bonus with one ally (no effects on allies)",
                 "Overbleed range and allies"]),
    # Inviolable Flesh (BC core): Half Action, Hard (-20) Focus Power Test,
    # sustained: Unnatural Toughness (Psy Rating), -10 Agility. Black Crusade
    # Unnatural Characteristics add their rating to the Characteristic Bonus.
    ("wh40krp_psychic", "Black Crusade — Core", "Inviolable Flesh"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr-20}", dos="plus_one",
            effects=[dict(op="mod", stat="char.tb", value="$pr", until="encounter",
                          group="inviolable-flesh.tb"),
                     dict(op="mod", stat="char.ag", value=-10, until="encounter",
                          group="inviolable-flesh.ag")])]),
        params=["pr"], kind="toughness buff",
        omitted=["the Agility penalty's change to Dodge and movement (the card's Dodge and move "
                 "are fixed when it is built; Agility Tests take it)"]),
    # Iron Arm (Only War core): Half Action, Hard (-20) Focus Power Test,
    # sustained: Unnatural Toughness and Strength of half Psy Rating rounded
    # up, -10 Agility.
    ("wh40krp_psychic", "Only War", "Iron Arm"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr-20}", dos="plus_one",
            effects=[dict(op="mod", stat="char.tb", value="={(pr+1)//2}", until="encounter",
                          group="iron-arm.tb"),
                     dict(op="mod", stat="char.sb", value="={(pr+1)//2}", until="encounter",
                          group="iron-arm.sb"),
                     dict(op="mod", stat="char.ag", value=-10, until="encounter",
                          group="iron-arm.ag")])]),
        params=["pr"], kind="strength and toughness buff",
        omitted=["the Agility penalty's change to Dodge and movement (the card's Dodge and move "
                 "are fixed when it is built; Agility Tests take it)"]),
    # Might of Heroes (DW core): Half Action, sustained: Strength + 5 x Psy
    # Rating (at most 95), with the Strength Bonus it brings.
    ("wh40krp_psychic", "Deathwatch — Core", "Might of Heroes"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="tens",
            effects=[dict(op="mod", stat="char.s", value="={min(5*pr, 95-s)}",
                          until="encounter", group="might-of-heroes.s")])]),
        params=["pr", "s"], kind="strength buff"),
    # Precognition (BC core): Half Action, Ordinary (+10) Psyniscience Test,
    # sustained: + 2 x Psy Rating to all Evasion Tests (Dodge and Parry; +10
    # is one defense point, as Celeritous Sense).
    ("wh40krp_psychic", "Black Crusade — Core", "Precognition"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="per", kind="psyniscience", modifier="={10+5*pr}", dos="plus_one",
            effects=[dict(op="mod", stat="dodge", value="={pr//5}", until="encounter",
                          group="bc-precognition.dodge"),
                     dict(op="mod", stat="defense", value="={pr//5}", until="encounter",
                          group="bc-precognition.parry")])]),
        params=["pr"], kind="defense buff"),
})

BOLT_DODGE = ("needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, "
              "answered by the target's Dodge; an energy packet cannot be dodged)")
STORM = ("needs primitive: the Psychic Storm attack (one hit per Degree of Success, as "
         "full-auto fire, each dodgeable)")
FRENZY = "needs primitive: the Frenzied state (Frenzy talent) imposed by a power"
INCORPOREAL = "needs primitive: the Incorporeal trait gained mid-fight"
OBJECT = "needs primitive: an available object to throw (damage set by its weight)"
CHAR_DAMAGE = "needs primitive: rolled characteristic damage on the target"
SHOCKING = "needs primitive: the Shocking quality (a Toughness Test or Stunned)"
WARP_WEAPON = "needs primitive: the Warp Weapon quality (ignores mundane Armour, not TB)"
ONE_TEST = "needs primitive: a one-use bonus on the next single Skill Test"
OPP_DOF = ("needs primitive: damage scaled by the target's Degrees of Failure in an Opposed "
           "Test (the engine reads the tester's own Degrees)")
ALL_BUT_SELF = ALLIES + " (the psyker and Psy Rating allies in range)"
INFO = NO_FIGHT + " (reads a mind or senses minds: information only)"

GAPS.update({
    **_psy("Flicker", [PBC], INCORPOREAL + " (and Psy Rating as Agility Bonus for movement)"),
    **_psy("Fling", [PD], OBJECT),
    **_psy("Force Barrier", [PDW],
           "needs primitive: Armour Points added mid-fight while the psyker does not move (3 x "
           "Psy Rating on all locations; a dr modifier ignores Penetration) and Pen 0 for all "
           "ranged attacks at Psy Rating 5+"),
    **_psy("Force Bolt", [PRT], BOLT_DODGE + "; knocked prone 1d5 m back on 3 Degrees"),
    **_psy("Force Bolt", [PBC], BOLT_DODGE + "; thrown 1d5 m and prone on 4 Degrees"),
    **_psy("Force Dome", [PDW], ALLIES + " (2 x Psy Rating Armour Points against ranged attacks "
           "only, in a sphere around the psyker)"),
    **_psy("Force Storm", [PBC], STORM),
    **_psy("Forewarning", [POW], ALL_BUT_SELF + " (+2 x Psy Rating to Evasion Tests)"),
    **_psy("Forget Me", [PD], NO_FIGHT + " (the target forgets meeting the psyker)"),
    **_psy("Foul Cage", [PBC],
           "needs primitive: the Crippling, Snare and Tearing qualities on a Psychic Blast "
           "(1d10+3 R in a Psy Rating radius); the row breaks at a page, its tail read from "
           "the OCR"),
    **_psy("Frazzle", [PNP], SHOCKING + "; half Damage to another target within 3 m per "
           "Degree of Success"),
    **_psy("Fury of the Ancients", [PDW],
           "needs primitive: a line area (the beast's charge) and Pinning Tests"),
    **_psy("Fury of the Wolf Spirits", [PDW],
           "needs primitive: two sustained spectral attackers that hit unless Dodged or Parried "
           "(Rending, Pen 3 x Psy Rating) and the Shock Table; the row's tail is the next "
           "power's text"),
    **_psy("Gholam Curse", [PBC], CONTROL),
    **_psy("Gift of Chaos", [PBC], OPP_DOF + "; and a random mutation on four Degrees"),
    **_psy("Glimpse", [PD], ONE_TEST + " (+30)"),
    **_psy("Glimpse", [PBC], ONE_TEST + " (+5 x Psy Rating on the first non-Evasion Skill "
           "Test; the row's tail is a table, the effect read from the OCR)"),
    **_psy("Glory of the Emperor", [PDW], ALLIES + " (Wounds healed on Psy Rating allies; the "
           "row's tail is the next power's text)"),
    **_psy("Glory of the Just", [PNP], ALLIES + " (+5 Strength and Toughness per two Degrees "
           "on allies)"),
    **_psy("Haemorrhage", [POW], OPP_DOF + "; recast on a kill"),
    **_psy("Hallucination", [POW], "needs primitive: the Hallucinogenic Effects table"),
    **_psy("Hammer of Witches", [PDA], PHENOMENA + " (forced on a target psyker)"),
    **_psy("Hammer of the Emperor", [PDW],
           "needs primitive: structure damage and an earthquake (a Hard Agility Test to stay "
           "standing) over an Extended (5) Action"),
    **_psy("Hatestorm", [PBC], FRENZY + " (everyone in the radius)"),
    **_psy("Heat of the Furnace", [PFF], FATIGUE + " (an aura Toughness Test) and catching fire "
           "on the psyker's melee hits"),
    **_psy("Hellfire", [PDW], "needs primitive: catching fire (an Agility Test or set on fire) "
           "in a blast of 1d10 x Psy Rating Energy"),
    **_psy("Hellish Blast", [PDD], WARP_WEAPON),
    **_psy("Hellshriek", [PBC], "needs primitive: the Concussive and Warp Weapon qualities on a "
           "Psychic Blast"),
    **_psy("Hex of Decrepitude", [PTF], CHAR_DAMAGE + " (1d10 Strength, Toughness and Agility "
           "per Degree, less the target's Degrees on a Toughness Test)"),
    **_psy("His Will Be Done", [PDA], ALLIES + " (allies make an immediate Standard Attack)"),
    **_psy("Holocaust", [PD], "needs primitive: a sustained damage aura (each Round) that also "
           "burns the psyker"),
    **_psy("Host of Fiends", [PBC], "needs primitive: Corruption Points per Degree of Failure on "
           "every failed Willpower Test in an area"),
    **_psy("Incendiary of Tzeentch", [PTF],
           "needs primitive: enchanted ammunition (Warp Weapon and Blast on one shell)"),
    **_psy("Incinerate", [PD], "needs primitive: damage that grows each sustained Round "
           "(ignoring Armour and Toughness)"),
    **_psy("Incinerate", [PTF], "needs primitive: damage that grows each sustained Round "
           "(ignoring Armour), ending on any Reaction"),
    **_psy("Incite Rage", [PNP], FRENZY + " (spreading to another target per Degree)"),
    **_psy("Inferno", [POW], FLAME + " on a Psychic Blast"),
    **_psy("Inferno", [PDA], "needs primitive: catching fire automatically, in an area that "
           "grows each sustained Round"),
    **_psy("Inspire", [PD], ALLIES + " (Pinning and Fear immunity)"),
    **_psy("Inspire", [PRT, PDW], ALL_BUT_SELF + " (Pinning removed, +10 against Fear)"),
    **_psy("Inspire", [PBC], ALL_BUT_SELF + " (Pinning removed, +10 against Fear; the row's "
           "description, read from the OCR, follows a table)"),
    **_psy("Inspiring Aura", [PD], ALLIES + " (+20 to resist Fear and Pinning)"),
    **_psy("Iron Arm", [PDW], "needs primitive: 40K reaction economy (an extra Reaction that "
           "may only Parry, at +3 x Psy Rating)"),
    **_psy("I’z Gunna Squig Ya!", [PNP],
           "needs primitive: transformation of the target into another creature (a Squig, on "
           "Damage over twice its TB)"),
    **_psy("Know Thy Place", [PNP], STUN + " and a Fear rating on the psyker"),
    **_psy("Labyrinthine Conundrum", [PTF], CHAR_DAMAGE + " (1d10 Intelligence each Turn) and "
           + STUN[len("needs primitive: "):]),
    **_psy("Lash of Submission", [PBC],
           "needs primitive: control of an enemy's actions (it attacks the nearest target "
           "with its best weapon for Psy Rating Turns); the row breaks at a page, its tail "
           "read from the OCR"),
    **_psy("Levitation", [PIS], NO_FIGHT + " (vertical movement up to Psy Rating metres)"),
    **_psy("Life Leech", [POW], CHAR_DAMAGE + " (1d10 + Psy Rating Toughness) and Unnatural "
           "Toughness scaled by it"),
    **_psy("Lift", [PDA], OBJECT + "; or the Fly trait"),
    **_psy("Lightning Arc", [PDA], SHOCKING + "; with psychic Pen 3"),
    **_psy("Lightning Field", [PDA], "needs primitive: retaliatory damage on anyone who hits the "
           "psyker in melee (with the Shocking quality)"),
    **_psy("Lightning Storm", [PDA], SHOCKING + "; with psychic Pen 5 on every opponent in "
           "range"),
    **_psy("Long-range Telepathy", [PDW], NO_FIGHT + " (telepathic messages)"),
    **_psy("Lucky", [PD], "needs primitive: a re-roll of any one dice roll (Damage included)"),
    **_psy("Machine Curse", [PDW], "needs primitive: vehicles and weapon jams"),
    **_psy("Maelstrom of Rage", [PBC], FRENZY + " and Hatred (everyone in the radius); the "
           "row's tail is the next power's text"),
    **_psy("Malleus Hammerhand", [PDA],
           "needs primitive: a sustained change to the unarmed profile (2d10 + 2 x SB Impact, "
           "Power Field, two-weapon attacks)"),
    **_psy("Manifest Flame", [PTF], NO_FIGHT + " (a light source and an Open Flame; too "
           "unwieldy to be a weapon)"),
    **_psy("Mantle of Lies", [PBC], "needs primitive: swapped appearance (the psyker and a "
           "target look like each other)"),
    **_psy("Mark of Scorn", [PDW], "needs primitive: a Damage bonus on every melee attack "
           "against a marked target (and automatic Righteous Fury)"),
    **_psy("Mask of Flesh", [PDD], NO_FIGHT + " (a physical disguise)"),
    **_psy("Mask of Shadows", [PDW], "needs primitive: immunity to Telepathy powers by "
           "Willpower comparison, and to Fear's effects"),
    **_psy("Mental Force", [PNP], "needs primitive: a dodgeable psychic hit with the Unstable "
           "quality"),
    **_psy("Mental Fortitude", [POW], ALL_BUT_SELF + " (the Fearless talent)"),
    **_psy("Might of the Ancients", [PDW], "needs primitive: a Penetration bonus on the "
           "psyker's own melee attacks while sustained (with +Psy Rating Damage)"),
    **_psy("Mind Link", [PRT, PBC], NO_FIGHT + " (a telepathic link to talk)"),
    **_psy("Mind Over Matter", [PBC], "needs primitive: knockback (thrown Psy Rating metres "
           "on an Opposed Strength Test); " + OBJECT[len("needs primitive: "):]),
    **_psy("Mind Probe", [PRT, PDW, PBC], INFO),
    **_psy("Mind Scan", [PD, PRT, PDW], INFO),
    **_psy("Mind Ward", [PIS], "source: the protection is Table 6-1: Mind Ward, which is not "
           "in the row"),
    **_psy("Mind Worm", [PDW], "needs primitive: a sustained penalty the target may end with "
           "an Opposed Willpower Test each Turn (-5 x Psy Rating to WS, BS, S, Ag, Int, Fel)"),
    **_psy("Mindscourge", [PBC], WARP_WEAPON + "; with Shocking and rolled characteristic "
           "damage each Turn per Degree"),
    **_psy("Molten Man", [PTF], "needs primitive: sustained self-transformation (fire damage "
           "reduction, damage aura, Deadly Natural Weapons, Unnatural Toughness 3)"),
    **_psy("My Will, Manifest", [PDA], INCORPOREAL + " (the psyker's astral form)"),
    **_psy("My Will, Obeyed", [PDA], "needs primitive: possessing a willing ally's body"),
    **_psy("Nurgle’s Rot", [PBC], "needs primitive: a damage aura with the Toxic (4) and "
           "Tainted qualities, ignoring unsealed Armour"),
    **_psy("Objuration Mechanicum", [POW], "needs primitive: the Haywire Field (weapons jam, "
           "machines seize)"),
    **_psy("One with the Flame", [PTF], OPEN_FLAME),
    **_psy("Open Wounds", [PDD], "needs primitive: an effect only on an already wounded target "
           "(and Blood Loss)"),
    **_psy("Pangs of Misery", [PTF], CHAR_DAMAGE + " (2d10 Willpower) with Fatigue and the "
           "Shocking quality on a triggered Opposed Test"),
    **_psy("Paragon", [PDW], ALLIES + " (allies use the Librarian's characteristic)"),
    **_psy("Pass Unscathed", [PNP], NO_FIGHT + " (fewer Corruption Points gained)"),
    **_psy("Perfect Timing", [POW], ALL_BUT_SELF + " (ignore cover; the row breaks at a page, "
           "its tail is in the Haemorrhage row)"),
    **_psy("Personal Augury", [PD], NO_FIGHT + " (a reading that answers one question)"),
    **_psy("Phantom Parry", [PTF], PHENOMENA + " (forced on an enemy psyker by Reaction)"),
    **_psy("Precision Telekinesis", [PRT], NO_FIGHT + " (fine manipulation at range; the row's "
           "tail is the Telekinetic Weapon power's text)"),
    **_psy("Precision Telekinesis", [PBC], "needs primitive: a telekinetic stand-in using "
           "Willpower for every Characteristic Test and Psy Rating as Strength Bonus"),
    **_psy("Precognition", [POW], ALLIES + " (Psy Rating re-rolls of Tests and Damage)"),
    **_psy("Precognition", [PDA], "needs primitive: re-rolls of failed attack and defence "
           "rolls (40K card attacks are not d100 Tests)"),
    **_psy("Precognitive Dodge", [PD], RANGED_VS_BEARER + " (-30 until the end of the next "
           "Turn)"),
    **_psy("Precognitive Dodge", [PBC], "needs primitive: 40K reaction economy (a Focus Power "
           "Test in place of an Evasion Test)"),
    **_psy("Precognitive Strike", [PBC], "needs primitive: a bonus on only the first attack of "
           "the Turn (+5 x Psy Rating)"),
    **_psy("Prescience", [POW], ALL_BUT_SELF + " (+2 x Psy Rating WS and BS)"),
    **_psy("Preternatural Awareness", [PBC],
           "needs primitive: an Initiative change mid-fight (Degrees of Success to Initiative) "
           "and Unnatural Perception"),
    **_psy("Protean Form", [PBC], "needs primitive: Unnatural Characteristics or Traits chosen "
           "mid-fight, and Warp Instability"),
    **_psy("Psychic Scream", [PRT], "needs primitive: damage ignoring Armour but not Toughness "
           "Bonus; and " + STUN[len("needs primitive: "):]),
    **_psy("Psychic Scream", [PBC], SHOCKING + "; with Warp Weapon and a forced head hit"),
    **_psy("Psychic Shriek", [PD], FATIGUE + " (Willpower Bonus levels on all in range)"),
    **_psy("Psychic Shriek", [POW], "needs primitive: the Concussive quality (a Toughness Test "
           "or Stunned) on a Psychic Bolt"),
    **_psy("Psycho-kinetic Mist", [PIS],
           "needs primitive: an obscuring area penalising melee and ranged attacks apart (-10 "
           "WS, -20 BS) for Degrees-of-Success Rounds"),
    **_psy("Psychokinetic Storm", [PDD],
           "needs primitive: an area penalty on everyone else in the radius (-10 to "
           "\"physical actions\", not a Test set the engine names)"),
    **_psy("Psycholocation", [PRT], NO_FIGHT + " (locates a familiar object or person)"),
    **_psy("Psychometry", [PD, PRT], NO_FIGHT + " (reads psychic impressions over many "
           "Rounds)"),
})



# Batch 6 (corpus translator), each read from the row's full text (Wind of
# Chaos and Telekinetic Weapon of the Black Crusade and Rogue Trader cores,
# Shape Flesh of the Dark Heresy core and the Abhor the Witch talent from the
# OCR of the book page, where the row breaks at a page, box or table).
TRANSLATIONS.update({
    # Seal Wounds (DH core): Threshold 10, Half Action, 10 m: the target
    # removes 1d10 + WP Bonus Damage; Overbleed: per 5 points another
    # 1d10 + WP Bonus removed (Wounds x 5 = HP).
    ("wh40krp_psychic", "Dark Heresy — Core", "Seal Wounds"): dict(
        rule=dict(time="main", effects=[_power_roll(10, step=5, tiers={
            "from": 0, "effects": [dict(op="heal", value="={5*(1+k)}d10{5*(1+k)*wpb}")]})]),
        params=["pr", "wpb"], kind="healing",
        omitted=["healing another character in range, or more range or targets from "
                 "Overbleed (the psyker heals himself; each 5 points adds the extra roll)"]),
    # Telekinetic Crush (RT core): Opposed Willpower against the target's
    # Toughness, 10 m x Psy Rating: 1d10 Impact Damage + 2 per Psy Rating;
    # it cannot be dodged.
    ("wh40krp_psychic", "Rogue Trader — Core", "Telekinetic Crush"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="tens",
            opposed=dict(stat="t"),
            effects=[dict(op="energy", target="other", kind="physical",
                          value=f"={{{D}}}d10{{{D}*2*pr}}", max_range="={feet(10*pr)}")])]),
        params=["pr"], kind="psychic damage",
        omitted=["grappling the target with Willpower Bonus as Strength Bonus"]),
    # Unnatural Healing (BC: Tome of Fate): Half Action, Challenging (+0)
    # Focus Power Test, touch: the target heals 1d10 + Psy Rating Damage.
    ("wh40krp_psychic", "Black Crusade — Tome of Fate", "Unnatural Healing"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="wp", kind="focus_power", modifier="={5*pr}", dos="plus_one",
            effects=[dict(op="heal", value="={5}d10{5*pr}")])]),
        params=["pr"], kind="healing",
        omitted=["healing a touched ally (the psyker heals himself)",
                 "the Toughness Test of later uses on one target the same day (1d5 Rending on "
                 "a failure)"]),
    # Time Distortion (DH: Disciples of the Dark Gods, Major Arcana):
    # Threshold 20, Full Action, sustained, self: attackers take -20 to hit
    # him (+4 AC on the idiom's +10 = +2), and a hit is negated on an odd
    # 1d10 (a 50 per cent miss chance).
    ("wh40krp_psychic", "Dark Heresy — Disciples of the Dark Gods", "Time Distortion"): dict(
        rule=dict(time="main", effects=[_power_roll(20, effects=[
            dict(op="mod", stat="ac", value=4, until="encounter", group="time-distortion.ac"),
            dict(op="mod", stat="concealment", value=50, until="encounter",
                 group="time-distortion.miss")])]),
        params=["pr", "wpb"], kind="defense buff",
        omitted=["the exception for psychic, Blessed or Holy and Warp Weapon attacks (40K cards "
                 "carry no such weapon flags)",
                 "Overbleed Rounds after the sorcerer stops sustaining it",
                 "3d10 Energy Damage on Perils of the Warp (no Psychic Phenomena)"]),
    # Walking the Path (RT core): Psyniscience Focus Power Test, sustained:
    # +10 to Weapon Skill and Ballistic Skill Tests (attacks and Parry).
    ("wh40krp_psychic", "Rogue Trader — Core", "Walking the Path"): dict(
        rule=dict(time="main", effects=[dict(
            op="test", stat="per", kind="psyniscience", modifier="={5*pr}", dos="tens",
            effects=[dict(op="mod", stat="accuracy", value=2, until="encounter",
                          group="walking-the-path.attack"),
                     dict(op="mod", stat="defense", value=1, until="encounter",
                          group="walking-the-path.parry")])]),
        params=["pr"], kind="attack buff",
        omitted=["-20 to Ballistic Skill Tests against the psyker (no ranged-only modifier "
                 "against the bearer)",
                 "-5 to ranged attacks against allies in 1 m x Psy Rating (no effects on allies)",
                 "the ban on the Fettered strength (no Psychic Strength levels)"]),
})

BLAST_DODGE = ("needs primitive: the Psychic Blast attack (every target in the radius may "
               "Dodge as against an area attack; an energy packet cannot be dodged)")
BARRAGE = ("needs primitive: the Psychic Barrage attack (one hit plus one per two further "
           "Degrees, as semi-auto fire, each dodgeable)")
MULTIPLIED = "needs primitive: a single die multiplied by Psy Rating"
SHOCK_TABLE = "needs primitive: the Shock Table"
AP_MIDFIGHT = "needs primitive: Armour Points added mid-fight on all locations"
CONJURED = "needs primitive: a sustained conjured melee weapon"
UNNATURAL_SPEED = ("needs primitive: Unnatural Weapon Skill, Ballistic Skill and Agility gained "
                   "mid-fight (they add to the bonuses only; Initiative and movement are fixed "
                   "when the card is built)")
PRONE = "needs primitive: knocked prone (40K Stand Action to rise)"
VANISH = "needs primitive: leaving the fight and returning later"
MIND_ATTACKER = ("needs primitive: a Willpower Test an attacker must pass to target or approach "
                 "the psyker (failure forfeits the turn)")

GAPS.update({
    **_psy("Psychometry", [PDW], NO_FIGHT + " (reads psychic impressions from an object over an "
           "Extended Action)"),
    **_psy("Psyphon", [PBC], CHAR_DAMAGE + " (2d10 Willpower) and Unnatural Willpower the "
           "psyker gains from it"),
    **_psy("Punish the Weak", [PFF], MULTIPLIED + " (1d5 x Psy Rating Energy ignoring Armour and "
           "TB on a failed Hard Toughness Test) in a sustained radius that blocks vision"),
    **_psy("Puppet Master", [PRT], "needs primitive: possessing the target's body (the psyker's "
           "mind takes it over, his own body left helpless)"),
    **_psy("Purgatus", [PDA], CHAR_DAMAGE + " (1d10 permanent Willpower per Degree of an Opposed "
           "Willpower Test); a Fatigue level on the psyker if he loses"),
    **_psy("Push", [PD], PRONE + " on an Opposed Willpower against Strength Test; and "
           + FATIGUE[len("needs primitive: "):] + " per Degree"),
    **_psy("Putrefying Embrace", [PBC], "needs primitive: a sustained change to the unarmed "
           "profile (1d10 + Psy Rating Impact without SB) with the Toxic (3) quality and Deadly "
           "Natural Weapons"),
    **_psy("Quest for Warmth", [PNP], NO_FIGHT + " (locates minds across the void at void-unit "
           "range)"),
    **_psy("Rain of Foulness", [PBC], BLAST_DODGE + "; with the Toxic (3) quality, Pen Psy "
           "Rating and Pinning Tests"),
    **_psy("Rebuke the Mutant", [PIS], "needs primitive: the mutant trait on 40K cards (it "
           "affects only mutants and Navigators); a Fear (1) rating and a Willpower Test each "
           "Turn against 1d10 Rending ignoring Armour and TB"),
    **_psy("Regenerate", [PD], "needs primitive: healing each Round while sustained (1d5 "
           "Damage) and Fatigue removed"),
    **_psy("Regeneration", [PTF], "needs primitive: the Regeneration (X) trait gained mid-fight "
           "(a Toughness Test each Turn to heal, + Psy Rating)"),
    **_psy("Reprogram", [PRT], NO_FIGHT + " (rewrites memories over 2d5 Rounds)"),
    **_psy("Revelation of Truth", [PDD], "needs primitive: Warp Shock (the Shock Table of a "
           "failed daemonic Fear Test) on a Willpower Test in a sustained 20 m radius"),
    **_psy("Reward of the Renegade", [PNP], ALLIES + " (a Reaction that prevents an attack's "
           "Damage on an ally and returns it to the attacker)"),
    **_psy("Sanctuary", [PIS], MIND_ATTACKER + "; Warp Weapon attacks halved and stopped by "
           "Armour"),
    **_psy("Sanctuary", [PDA], MIND_ATTACKER + "; Warp Weapon attacks halved and stopped by "
           "Armour; Overbleed shares it with allies"),
    **_psy("Sculpt Flame", [PD], OPEN_FLAME + " (shaping an existing fire; a burst makes "
           "adjacent targets Test Agility or catch fire)"),
    **_psy("Seal the Breach", [PIS], DAEMONIC + " (Psy Rating Damage per Degree ignoring "
           "Armour) and a Focus Power penalty on psykers and sorcerers"),
    **_psy("See Me Not", [PD], "needs primitive: the psyker imperceptible to targets that fail a "
           "Willpower Test (they cannot attack him directly)"),
    **_psy("Seed Mind", [PDD], NO_FIGHT + " (an Extended contest of wills that prepares later "
           "domination)"),
    **_psy("Seek the Path", [PNP], "needs primitive: Perception used in place of WS and BS for "
           "Turns set by Degrees, and a Dodge and Parry penalty on the Navigator's targets"),
    **_psy("Sense Presence", [PD], NO_FIGHT + " (detects living creatures in range)"),
    **_psy("Sensory Deprivation", [PRT], "needs primitive: 40K blindness and deafness imposed "
           "by an Opposed Willpower Test"),
    **_psy("Serpent’s Ward", [PTF], "needs primitive: 40K reaction economy (the Charmer's Gaze "
           "Reaction) and shedding grapples and fire with a free Half Move"),
    **_psy("Shackle Soul", [PDW], "needs primitive: forbidding one chosen action (moving, a "
           "ranged or melee attack, or a power) on the target's next turn"),
    **_psy("Shape Flesh", [PD], "needs primitive: traits gained mid-fight (one of Flier, Natural "
           "Armour (2), Natural Weapons at 1d10 + SB and others per manifestation); the row "
           "breaks, its tail read from the OCR"),
    **_psy("Shattertime", [PBC], UNNATURAL_SPEED + "; and " + VANISH[len("needs primitive: "):]
           + " for Degrees-of-Success Rounds"),
    **_psy("Shielded by the Warp", [PNP], "needs primitive: Insanity Points on an attacker's "
           "missed attack (a linked trigger) and a ban on all but Move Actions while sustained"),
    **_psy("Shifting Lines of Fate", [PNP], VANISH + " (as a Reaction, until the psyker's next "
           "Turn) with 1d10+5 Insanity Points"),
    **_psy("Shockwave", [POW], BLAST_DODGE + " (centred on the psyker); and pushing targets "
           "Psy Rating metres away"),
    **_psy("Short-range Telepathy", [PDW], NO_FIGHT + " (telepathic messages)"),
    **_psy("Smite", [PDW], MULTIPLIED + " (1d10 x Psy Rating Energy) with Penetration Psy "
           "Rating, in a 1 m x Psy Rating radius at the target"),
    **_psy("Smite", [POW], BARRAGE + "; with Pen 4"),
    **_psy("Soul Killer", [PDD], "needs primitive: damage ignoring Armour but not Toughness "
           "Bonus (1d10 + 2 x WP Bonus Explosive) and Critical Effects on two locations"),
    **_psy("Soul Sight", [PD], NO_FIGHT + " (reads an aura: information only)"),
    **_psy("Soul of Adamantium", [PIS], "needs primitive: immunity to Willpower penalties and "
           "Corruption, and Warp Weapon attacks treated as against a Holy target"),
    **_psy("Soul’s Secrets Unleashed", [PBC], "needs primitive: control of an enemy's actions "
           "(it attacks the nearest target with its best weapon for Psy Rating Turns)"),
    **_psy("Space Slip", [PDD], "needs primitive: a short teleport (1d5 or 1d10+2 m) with Stun "
           "and Damage on arriving inside matter"),
    **_psy("Spasm", [PD], PRONE + " on a failed Willpower Test, and a forced shot from the "
           "target's ranged weapon at the nearest creature"),
    **_psy("Spontaneous Combustion", [POW], BOLT_DODGE + "; with the Flame quality"),
    **_psy("Stasis Shell", [PDA], "needs primitive: a stasis area (occupants frozen and "
           "unharmable for 1d5 Rounds behind an impassable barrier)"),
    **_psy("Staunch Bleeding", [PD], "needs primitive: 40K Blood Loss (the power halts it)"),
    **_psy("Storm Caller", [PDW], RANGED_VS_BEARER + " (-5 x Psy Rating, also on his own ranged "
           "attacks) and " + ALLIES[len("needs primitive: "):] + " in the radius"),
    **_psy("Storm of Force", [PRT], BOLT_DODGE + "; one hit on each of Psy Rating targets each "
           "sustained Round"),
    **_psy("Storm of Malignancy", [PDD], "needs primitive: rage or flight imposed on everyone in "
           "a sustained 50 m radius (a Willpower Test each Round, resisted as Fear)"),
    **_psy("Strength of Truth", [PNP], ALLIES + " (+5 Intelligence and Perception, +5 per "
           "Degree, on Psy Rating allies other than the psyker)"),
    **_psy("Suggestion", [PDD], NO_FIGHT + " (a telepathic suggestion; +20 to Interaction "
           "Skills)"),
    **_psy("Sunburst", [POW], STORM + "; with the Flame quality"),
    **_psy("Sunder the Veil", [PBC], "needs primitive: summoned 40K lesser daemons (one per "
           "Degree; no daemon card to summon); and " + PHENOMENA[len("needs primitive: "):]
           + " (+20, powers forced to Push)"),
    **_psy("Symphony of Pain", [PBC], STUN + " and Fatigue levels on anyone in the radius who "
           "rolls a double on a Test"),
    **_psy("Telekine Dome", [POW], ALLIES + " (Psy Rating Armour Points against attacks from "
           "outside a dome)"),
    **_psy("Telekinetic Shield", [PD], AP_MIDFIGHT + " (1, +1 per 10 Overbleed; a dr modifier "
           "ignores Penetration)"),
    **_psy("Telekinetic Shield", [PRT], AP_MIDFIGHT + " (Psy Rating, also against Warp Weapons; "
           "a dr modifier ignores Penetration)"),
    **_psy("Telekinetic Shield", [PBC], "needs primitive: 40K cover (Armour Points equal to Psy "
           "Rating on all locations, kept against Warp Weapons)"),
    **_psy("Telekinetic Weapon", [PRT], CONJURED + " (a sword: Weapon Skill Test, 1d10 + 3 x "
           "Psy Rating Rending with Penetration); the row breaks at a page, its tail read from "
           "the OCR"),
    **_psy("Telekinetic Weapon", [PBC], CONJURED + " (1d10 + Psy Rating + SB Rending, Pen Psy "
           "Rating)"),
    **_psy("Tempest", [PDA], "needs primitive: a sustained storm area (-20 BS, a Strength Test "
           "or a Half Action only, visibility 1d10 m) with debris attacks and Fatigue on the "
           "psyker"),
    **_psy("Tempest’s Wrath", [PDW], "needs primitive: an area penalty on ranged attacks inside, "
           "into or out of the radius (by weapon class) and hindered flight; the row's tail is "
           "the next power's text"),
    **_psy("Tendrils of Corrosion", [PTF], "needs primitive: degrading a target's weapon or "
           "armour (craftsmanship, qualities, -2 AP)"),
    **_psy("Terrify", [PD], SHOCK_TABLE + " (on failed Willpower Tests, +10 per 5 Overbleed)"),
    **_psy("Terrify", [PRT], "needs primitive: a Fear rating on the psyker (Fear 1, +1 per 3 Psy "
           "Rating) against the target"),
    **_psy("Terrify", [POW], SHOCK_TABLE + " (+10 x Psy Rating, on an Opposed Willpower Test)"),
    **_psy("The Gate of Infinity", [PDW], NO_FIGHT + " (a rift for travel up to 10 km x Psy "
           "Rating, an Extended Action)"),
    **_psy("The Howling Wind", [PFF], "needs primitive: a cone pushing creatures back by "
           "Degrees of Failure and knocking them prone (a Strength Test at -5 x Psy Rating)"),
    **_psy("The Six Blades of Prosepheron", [PTF], "needs primitive: two Lightning Attacks in one "
           "Turn at +5 per Degree (40K two-weapon multiple attacks) and Fatigue when it ends"),
    **_psy("The Unkindness of Deliverance", [PFF], MULTIPLIED + " (1d10 x Psy Rating Rending), "
           "or blinding Psy Rating opponents"),
    **_psy("The Warp Unbound", [PNP], "needs primitive: a target that must be a psyker or Daemon "
           "(40K cards carry no such trait) and Psychic Techniques barred"),
    **_psy("Thought Sending", [PBC], NO_FIGHT + " (telepathic messages)"),
    **_psy("Time Fade", [PDD], VANISH + " (1d5 Rounds, a Willpower Test to act on return)"),
    **_psy("Torch", [PD], NO_FIGHT + " (a light source that gives no heat)"),
    **_psy("Touch of Madness", [PD], "needs primitive: the Mental Traumas table (on a failed "
           "Willpower Test)"),
    **_psy("Toxic Siphon", [PD], "needs primitive: 40K poisons (the power purges them for the "
           "target's Full Action)"),
    **_psy("Toxic Siphon", [PTF], "needs primitive: 40K poisons (purged); and "
           + STUN[len("needs primitive: "):] + " for 1d10 - TB Rounds on a failed Toughness "
           "Test"),
    **_psy("True Strike", [PDW], "needs primitive: a target that must have a Psy Rating (40K "
           "cards carry none): + 2 x Psy Rating Damage ignoring Armour and TB on melee hits and "
           "a Round without powers"),
    **_psy("Umbral Halo", [PTF], "needs primitive: 40K lighting levels and a Fear (2) Test on "
           "entering a radius around the psyker"),
    **_psy("Unbalanced Mind", [PTF], PHENOMENA + " (a Reaction that redirects or cancels an "
           "enemy psyker's power and forces Perils of the Warp)"),
    **_psy("Unnatural Obsession", [PTF], "needs primitive: control of an enemy's actions (it may "
           "not attack the psyker and attacks whoever harms him, -10 to its other Tests)"),
    **_psy("Up An’ at ‘em!", [PNP], ALLIES + " (allied Orks ignore Fatigue, +5 x Psy Rating "
           "against Pinning and Fear)"),
    **_psy("Veil of Time", [PDW], "needs primitive: a pool of re-rolls each Round (half Psy "
           "Rating, rounded up)"),
    **_psy("Vile Contagion", [PTF], "needs primitive: extra radii of Nurgle's Rot centred on "
           "targets (Nurgle's Rot itself is gapped)"),
    **_psy("Vile Revelation", [PBC], "needs primitive: rolled characteristic damage on the "
           "psyker himself (1d5 Intelligence each sustained Turn) with + 2 x Psy Rating on all "
           "his Tests"),
    **_psy("Vision of Hell", [PNP], "needs primitive: the Hallucinogen Effects table (a gaze "
           "power) and Insanity Points"),
    **_psy("Void Substantiation", [PNP], "needs primitive: a Toughness Test every melee attacker "
           "must make first (-10 to the attack and a Fatigue level on failure)"),
    **_psy("Vortex of Doom", [PDW], MULTIPLIED + " (1d10 x Psy Rating Energy on a failed "
           "Agility Test) in a drifting vortex of random size, and Corruption Points"),
    **_psy("Vortex of Doom", [POW], "needs primitive: psychic damage with Penetration equal to a "
           "growing radius, and a vortex the psyker must keep sustaining (a Willpower Test each "
           "Turn); the row's tail is on the next page"),
    **_psy("Vulkan’s Anvil", [PFF], "needs primitive: 40K Force Fields (protection rating 5 x "
           "Psy Rating, never overloading)"),
    **_psy("Wall of Fire", [PD], "needs primitive: a wall area (an immobile barrier) with "
           "Agility Tests, catching fire, and 1d10+5 Energy ignoring Armour"),
    **_psy("War Cry", [PDW], "needs primitive: denying Reactions to Psy Rating foes (no Parry or "
           "Dodge until the psyker's next Turn)"),
    **_psy("Warp Howl", [PD], NO_FIGHT + " (drowns out all sound in range for one Round)"),
    **_psy("Warp Spasm", [PNP], "needs primitive: a rolled characteristic increase (Strength "
           "and Toughness + Psy Rating + 1d10 per Degree) and a Corruption Point each sustained "
           "Round"),
    **_psy("Warp Speed", [POW], UNNATURAL_SPEED),
    **_psy("Warp Time", [PDA], "needs primitive: lost Half Actions on targets, or an extra Full "
           "Action on a passed Willpower Test"),
    **_psy("Warp Vigil", [PNP], "needs primitive: 40K reaction economy (an extra Dodge Reaction "
           "each Round for a Half Action of the next Turn)"),
    **_psy("Warp Vortex", [PTF], "needs primitive: a pull toward a point (a Toughness Test or "
           "prone and slid 2 m; 2d10 Impact at the centre) and -20 BS through the area"),
    **_psy("Warp Weapon", [PIS], WARP_WEAPON + " on the psyker's held melee weapon "
           "(sustained)"),
    **_psy("Warpath", [POW], ALLIES + " (the Lightning Attack talent for Orks in the radius)"),
    **_psy("Warpath", [PNP], ALLIES + " (half Psy Rating melee Damage and a re-rolled Weapon "
           "Skill Test for allied Orks, the Weirdboy among them)"),
    **_psy("Warptime", [PBC], UNNATURAL_SPEED),
    **_psy("Weaken Resolve", [PDW], "needs primitive: a sustained penalty the target may end with "
           "an Opposed Willpower Test each Turn (-5 x Psy Rating Willpower on Psy Rating foes)"),
    **_psy("Weaken Veil", [PD], "needs primitive: a Power Roll bonus for every psyker in range; "
           "and " + PHENOMENA[len("needs primitive: "):] + " on 8 to 10"),
    **_psy("Weapon Jinx", [PD], "needs primitive: weapon jams (a Willpower Test jams one weapon "
           "in range) and machines stopped for a Round"),
    **_psy("We’z Gotta Be Lucky", [PNP], "needs primitive: re-rolls of Characteristic Tests (Psy "
           "Rating per Round, for the psyker or allied Orks) and the Weird Fings table"),
    **_psy("Whispers of the Warp", [PDD], NO_FIGHT + " (+10 to Charm, Intimidate and Deceive "
           "against listeners)"),
    **_psy("White Noise", [PD], NO_FIGHT + " (hinders psychic and technological detection)"),
    **_psy("Wind of Chaos", [PBC], "needs primitive: the Felling (2), Tainted and Warp Weapon "
           "qualities (and one by alignment) on a Spray cone (2d10 + Psy Rating Energy, opposed "
           "by Agility); the row breaks at a box, its description read from the OCR"),
    **_psy("Wings of Sanguinius", [PDW], "needs primitive: the Flyer trait with its own Movement "
           "(Psy Rating) gained mid-fight"),
    **_psy("Wither", [PD], NO_FIGHT + " (withers plant life)"),
    **_psy("Wither Hex", [PTF], CHAR_DAMAGE + " (2d10 + Psy Rating Strength, Toughness and "
           "Agility each Round) with Fatigue and " + STUN[len("needs primitive: "):]),
    **_psy("Word of the Emperor", [PDW], STUN + " on Psy Rating targets; Daemonic targets take "
           "1d10 x Psy Rating"),
    **_psy("Word of the Emperor", [PDA], "needs primitive: lost turns that repeat until a "
           "Willpower Test passes, with 2d10 ignoring Armour and TB on four Degrees of Failure"),
    **_psy("Zone of Compulsion", [PDD], CONTROL + " (everyone in a radius, friend and foe)"),
    **_psy("Æther Worm", [PTF], "needs primitive: modifiers to Focus Power Tests against or by "
           "the host (-20 for enemy Telepathy, +5 to his own), lasting days"),
    **_psy("Ætheric Appendage", [PNP], "needs primitive: the Multiple Arms trait gained "
           "mid-fight with a conjured unarmed profile (1d5 + Psy Rating Rending, Pen Psy "
           "Rating)"),
    **_talent("Abhor the Witch", [DW], "needs primitive: a Willpower Test that negates any "
              "psychic power affecting the bearer (powers carry no tag a resistance can read), "
              "paid with a Fate Point per mission; the row is the talent table line, its "
              "description read from the OCR"),
})


# Batch 7 (corpus translator), each read from the row's full text (the Deathwatch
# core summary lines of Combat Formation, Armour-Monger, Flesh Render, Death
# From Above, Bastion of Iron Will and Dual Strike from the OCR of the book page).
TOE, DHIH = "Black Crusade: Tome of Excess", "Dark Heresy: The Inquisitor's Handbook"


def _initiative(name, value, params, **extra):
    """An initiative modifier on the card's 40K initiative (its Agility Bonus)."""
    return dict(rule=dict(time="initial", effects=[dict(
        op="mod", stat="initiative", value=value, until="encounter",
        group=f"{name}.initiative")]), params=params, kind="initiative modifier", **extra)


# Combat Sense: Perception Bonus in place of Agility Bonus for Initiative, as
# the difference when it is higher (the card's initiative is its Ag Bonus).
COMBAT_SENSE = _initiative("combat-sense", "={-min(0,agb-perb)}", ["agb", "perb"])
# Combat Formation (OW, BC): +1 to the whole group's Initiative, and any member
# may use the character's Intelligence Bonus in place of his Agility Bonus.
COMBAT_FORMATION = _initiative(
    "combat-formation", "={1-min(0,agb-intb)}", ["agb", "intb"],
    omitted=["the +1 and the Intelligence Bonus for the rest of the squad (no effects on "
             "allies)"])
# Lightning Reflexes: "Add twice the character's Agility Bonus when rolling for
# Initiative" (DH core: twice the Agility Bonus; RT and DW: Unnatural Agility
# adds one to the multiplier, so one more base Agility Bonus, ag10 the tens
# digit); "roll twice and add the higher" (OW and BC core).
LIGHTNING_REFLEXES = _initiative("lightning-reflexes", "$agb", ["agb"])
LIGHTNING_REFLEXES_BASE = _initiative("lightning-reflexes", "$ag10", ["ag10"])
LIGHTNING_REFLEXES_TWICE = _mods("lightning-reflexes", ["initiative_roll_twice"], 1,
                                 "initiative modifier")
# Combat Master: "Opponents fighting the character in hand-to-hand combat gain
# no bonuses for outnumbering him" (Ganging Up in OW and BC): the 40K
# outnumbering bonus is the engine's flanking.
COMBAT_MASTER = _mods("combat-master", ["cannot_be_flanked"], 1, "no outnumbering bonus")
# Berserk Charge: "+20 bonus to Weapon Skill instead of +10" on a Charge (DH, RT,
# DW; +30 instead of +20 in OW and BC): +10 more, one d20 point per 5 (the
# engine's charge is +2, the +10).
BERSERK_CHARGE = _mods("berserk-charge", ["charge_accuracy"], 2, "charge bonus")
# Iron Jaw: "If ever Stunned, a successful Toughness Test allows the character
# to ignore the effects" (the engine's stun_resist, Turn.apply_ffg_stun).
IRON_JAW = _mods("iron-jaw", ["stun_resist"], 1, "stun resistance")
TRANSLATIONS.update({
    **{("wh40krp_talent", b, "Berserk Charge"): BERSERK_CHARGE for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_talent", b, "Iron Jaw"): IRON_JAW for b in [DH, RT, DW, OW, BC]},
    ("wh40krp_talent", DH, "Lightning Reflexes"): LIGHTNING_REFLEXES,
    ("wh40krp_talent", RT, "Lightning Reflexes"): LIGHTNING_REFLEXES_BASE,
    ("wh40krp_talent", DW, "Lightning Reflexes"): LIGHTNING_REFLEXES_BASE,
    ("wh40krp_talent", OW, "Lightning Reflexes"): LIGHTNING_REFLEXES_TWICE,
    ("wh40krp_talent", BC, "Lightning Reflexes"): LIGHTNING_REFLEXES_TWICE,
    **{("wh40krp_talent", b, "Combat Master"): COMBAT_MASTER for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_talent", b, "Combat Sense"): COMBAT_SENSE for b in [RT, DW, OW, BC, DHA]},
    ("wh40krp_talent", OW, "Combat Formation"): COMBAT_FORMATION,
    ("wh40krp_talent", BC, "Combat Formation"): COMBAT_FORMATION,
    # Consumed by Spite (DH: Disciples of the Dark Gods): +10 to resist Fear and
    # mind control, +30 to resist Intimidation.
    ("wh40krp_talent", "Dark Heresy: Disciples of the Dark Gods", "Consumed by Spite"): dict(
        rule=dict(time="initial", effects=[
            dict(op="mod", stat=s, value=v, until="encounter", group=f"consumed-by-spite.{s}")
            for s, v in [("test.fear", 10), ("test.mind_control", 10),
                         ("test.intimidation", 30)]]),
        params=[], kind="test modifier",
        omitted=["the +30 against Interrogation (out of the fight)",
                 "ignoring Stunned on a Difficult (-10) Willpower Test (no 40K Stunned in the "
                 "engine)"]),
    # Death Blow (DH: Ascension): +2 to all melee Damage.
    ("wh40krp_talent", DHA, "Death Blow"): dict(
        CRUSHING, omitted=["+4 Damage on Critical Damage (no 40K critical damage in the engine)",
                           "nominating the hit location of every melee hit (no called shots or "
                           "hit locations in the engine)"]),
    # Favoured by Fate (DH: Ascension): one permanent Fate Point (the engine
    # spends Fate Points on d100 re-rolls).
    ("wh40krp_talent", DHA, "Favoured by Fate"): dict(
        rule=dict(time="initial", effects=[dict(op="mod", stat="fate", value=1,
                                                until="encounter", group="favoured-by-fate.fate")]),
        params=[], kind="fate point"),
})

FATE_SPEND = "needs primitive: spending a Fate Point"
CRIT = "needs primitive: 40K Critical Damage"
CHARGE = "needs primitive: the 40K Charge action"
PARRY_ATTACK = ("needs primitive: 40K reaction economy (a free attack at -20 after a "
                "successful Parry)")
CALLED = "needs primitive: called shots (the -20 called-shot penalty reduced to -10)"
FRENZY_STATE = ("needs primitive: the Frenzied state (Parry while Frenzied, a re-roll to enter "
                "or leave Frenzy)")
CORRUPTION = ("needs primitive: Corruption Points gained reduced by 1, and a Willpower Test to "
              "ignore accumulated Corruption for a Round")
INITIATIVE_ALLIES = (ALLIES + " (other members of the group may use the character's "
                     "Intelligence Bonus for Initiative)")
FALL = ("needs primitive: senses, climbing or non-combat movement (falling Damage reduced by "
        "Agility Bonus metres)")
SOCIAL = NO_FIGHT + " (social and Minion rules)"
GAPS.update({
    **_talent("Abiding Resilience", [HOTE], FATE_SPEND + " to regain Wounds (1d5 + Toughness "
              "Bonus) and remove a Fatigue level"),
    **_talent("Ace Operator", [HOTE], NO_FIGHT + " (vehicle Operate Tests)"),
    **_talent("Addictrix", [TOE], SOCIAL),
    **_talent("Air of Authority", [RT, OW, BC], NO_FIGHT + " (Command Tests on more friendly "
              "NPCs; no effect on hostile targets)"),
    **_talent("Air of Authority", [TOE], NO_FIGHT + " (+10 to Command in a Social Conflict)"),
    **_talent("Ambush", [HOTE], "needs primitive: Unaware targets (+1 Damage per two further "
              "Degrees of Success against them)"),
    **_talent("Armour of Contempt", [DH, RT], CORRUPTION),
    **_talent("Armour-Monger", [DW], "needs primitive: an Armour Point bonus on the locations "
              "the armour covers (+2; a dr modifier ignores Penetration and reaches unarmoured "
              "locations); the row is the talent table line, its description read from the OCR"),
    **_talent("Artificer", ["Deathwatch: First Founding"], "needs primitive: craftsmanship on "
              "40K weapon and armour profiles (one item made Exceptional or Master-Crafted)"),
    **_talent("Aura of Faith", ["Dark Heresy: Daemon Hunter"], DAEMONIC + "; Warp Instability "
              "Tests in a Willpower Bonus radius, 1d5 per Degree of Failure ignoring Armour "
              "and TB"),
    **_talent("Autosanguine", [DH, RT], "no combat effect: natural healing rate"),
    **_talent("Bastion of Iron Will", [DW], "needs primitive: Opposed Tests against psychic "
              "powers (Psy Rating doubled in them; powers carry no tag a resistance can read)"),
    **_talent("Battle Rage", [DH, RT, DW, OW, BC], FRENZY_STATE),
    **_talent("Beast Hunter", [DHIH], CRIT + " and Size classes (+3 Damage on Critical "
              "Effects against Hulking or larger creatures)"),
    **_talent("Beloved Leader", [TOE], SOCIAL),
    **_talent("Berserk Charge", [DH, RT, DW], CHARGE + " (+20 Weapon Skill on a Charge)"),
    **_talent("Berserk Charge", [OW, BC], CHARGE + " (+30 Weapon Skill on a Charge)"),
    **_talent("Best of the Best", ["Rogue Trader: Into the Storm"], NO_FIGHT + " (wins ties "
              "on Opposed Pilot and Interaction Tests)"),
    **_talent("Betrayer", [BC], NO_FIGHT + " (Infamy Tests after killing an ally or Minion)"),
    **_talent("Blessed Radiance", [RT, DHIH], FATE_SPEND + " (a Fate Point given to an ally; "
              "a burned one makes allies immune to Fear and daemonic presence with +10 against "
              "psychic attack)"),
    **_talent("Calculated Barrage", [HOTE], "needs primitive: Indirect weapons and Pinning "
              "Tests from their hits"),
    **_talent("Catfall", [DH, RT, DW, OW, BC], FALL),
    **_talent("Chem Geld", [RT], NO_FIGHT + " (seduction and Charm)"),
    **_talent("Cold Hearted", [OW, BC], NO_FIGHT + " (seduction and Charm)"),
    **_talent("Combat Flair", ["Rogue Trader: Hostile Acquisitions"], "needs primitive: a "
              "Weapon Skill-only penalty on a foe (-10, -5 more per Degree) from an Opposed "
              "Charm against Willpower Test"),
    **_talent("Combat Formation", [RT, DHA], INITIATIVE_ALLIES),
    **_talent("Combat Formation", [DW], INITIATIVE_ALLIES + "; the row is the talent table "
              "line, its description read from the OCR"),
    **_talent("Conditioned Intellect", [DHA], NO_FIGHT + " (study and recall)"),
    **_talent("Counter Attack", [RT, DW, OW, BC], PARRY_ATTACK),
    **_talent("Counter-attack", [DH], PARRY_ATTACK),
    **_talent("Crack Shot", [DH, RT, DW, OW, BC], CRIT + " (+2 Damage when a ranged hit "
              "causes Critical Damage)"),
    **_talent("Crippling Strike", [DH], CRIT + " (+1d5-1 Damage when a melee hit causes "
              "Critical Damage)"),
    **_talent("Crippling Strike", [RT, DW], CRIT + " (+4 Damage when a melee hit causes "
              "Critical Damage)"),
    **_talent("Crippling Strike", [OW, BC], CRIT + " (+2 Damage when a melee hit causes "
              "Critical Damage)"),
    **_talent("Cursed Heirloom", [BC], "needs primitive: a chosen weapon or armour with a "
              "random curse (Table 4-5); the row breaks into Table 4-4, its curse table in "
              "the Double Team row"),
    **_talent("Cybernetic Boost", [HOTE], FATE_SPEND + " and Unnatural Agility or Strength "
              "gained mid-fight, with a Fatigue level each Round"),
    **_talent("Daemonic Essence", ["Dark Heresy: The Radical's Handbook"], "needs primitive: a "
              "daemonic transformation (Daemonic, From Beyond and Warp Instability traits and a "
              "-10 Willpower presence for 10 Rounds)"),
    **_talent("Dark Oratory", [TOE], NO_FIGHT + " (Infamy in a Social Conflict)"),
    **_talent("Dark Soul", [DH, RT], NO_FIGHT + " (Malignancy Tests from Corruption)"),
    **_talent("Deadeye Shot", [DH, RT, DW, OW, BC], CALLED),
    **_talent("Death From Above", [DW], CHARGE + " with a jump pack (+1d10 Damage per two "
              "Degrees, at most 2d10); the row is the talent table line, its description "
              "read from the OCR"),
    **_talent("Death Serves the Righteous", [HOTE], FATE_SPEND + " to turn a ranged Damage "
              "die's 1 into a 10"),
    **_talent("Deathwing Assault", ["Deathwatch: First Founding"], "needs primitive: Surprised "
              "or Unaware targets (attacks gain Proven (3) against them)"),
    **_talent("Decadence", [RT], "no combat effect: resistance to drugs and alcohol"),
    **_talent("Ded Sneaky", ["Rogue Trader: Into the Storm"], "needs primitive: a Fear rating "
              "gained when attacking from unseen (Fear (1), or +1)"),
    **_talent("Deflect Shot", [DH, DW], "needs primitive: Parry against Primitive ranged "
              "attacks"),
    **_talent("Deflect Shot", [OW, BC], "needs primitive: Armour Points against Primitive and "
              "Thrown ranged hits only (+WS Bonus on all locations with a readied melee "
              "weapon)"),
    **_talent("Divine Ministration", [RT, DHIH], FATE_SPEND + " (Medicae healing of Willpower "
              "Bonus, Fatigue removed, a burned one turning death into Critically Wounded)"),
    **_talent("Double Team", [BC], GANG_UP),
    **_talent("Dual Shot", [RT], TWO_WEAPON + "; one Test hits with both weapons"),
    **_talent("Dual Strike", [RT, DW], TWO_WEAPON + "; one Test hits with both weapons"),
    **_talent("Duty Unto Death", [RT], "needs primitive: ignoring the effects of injury, "
              "Fatigue and Stunning for the fight (40K Critical Effects, Fatigue and Stunned)"),
    **_talent("Electrical Succour", [DH, RT], NO_FIGHT + " (removing Fatigue over a minute of "
              "ritual)"),
    **_talent("Electro Illumination", [DHA], SHOCKING + " (a 10 m or melee attack of 1d10 + WP "
              "Bonus Energy, Pen WP Bonus, boosted by spending Wounds)"),
    **_talent("Eloquent", [TOE], NO_FIGHT + " (Infamy in a Social Conflict)"),
    **_talent("Enemy", [OW], "no combat effect: social test (-10 Fellowship with one group)"),
    **_talent("Energy Cache", [DH, RT], FATIGUE + " (Luminen Blast, Charge and Shock cost none)"),
    **_talent("Excellent Cook", [HOTE], ALLIES + " (+5 against Fear and Pinning for the squad "
              "after a Trade (Cook) Test before the fight)"),
    **_talent("Excessive Wealth", [BC], NO_FIGHT + " (resources and currency)"),
    **_talent("Eye of Vengeance", [OW], FATE_SPEND + " for +Degrees of Success Damage and Pen "
              "on one ranged attack"),
    **_talent("Eye of Vengeance", [BC], "needs primitive: spending an Infamy Point for "
              "+Degrees of Success Damage and Pen on one ranged attack"),
    **_talent("Feat of Strength", [HOTE], FATE_SPEND + " for Unnatural Strength until the end "
              "of the Turn, with as many Fatigue levels"),
    **_talent("Final Judgement", [HOTE], FATE_SPEND + " after a ranged kill (a Command Test: "
              "+5 per Degree to allies' and -5 per Degree to foes' next WS or BS Test in 10 m)"),
    **_talent("Flesh Render", [DW], "needs primitive: Tearing on the doubled-dice idiom "
              "(awaiting owner ruling); this talent rolls one extra die and keeps the highest "
              "with Tearing melee weapons; the row is the talent table line, its description "
              "read from the OCR"),
    **_talent("Frenzy", [DH], "needs primitive: the Frenzied state (combat bonuses in a "
              "psychotic rage)"),
})



# Batch translation, 2026-12-19: each (talent, core book) read from the book
# text by one agent and checked against it by another. Verdicts name the
# engine piece a talent still needs, by book.
BATCH_GAPS = {
    ("wh40krp_talent", DW, "Death from Above"): "needs primitive: extra damage dice by Degrees of Success on a jump-pack Charge. The engine's Charge only adds accuracy (charge_accuracy); it has no jump-pack movement mode and no charge-only damage rider scaled by Degrees. Program: on a melee Charge made with a jump pack, add +1d10 Damage (x2 scale = 2d10 bonus) per 2 Degrees of Success of the WS Test, capped at +2d10 Damage (4 DoS). Deathwatch DoS style is \"tens\".",
    ("wh40krp_talent", DW, "Warp Sense"): "no combat effect: only shortens the action cost of Psyniscience (sensing warp presences), a detection Skill the fight engine never rolls; no attack, defence, damage or test modifier.",
    ("wh40krp_talent", RT, "Master and Commander"): "needs primitive: effects on allies and 40K ganging up. A Half Action order that removes ganging-up penalties from the creature's allies until its next Turn, and +10 (= +2 accuracy) for its armsmen when defending a boarding action. Nothing acts on the user itself; in a strict one-on-one fight it does nothing. Printed key is \"Master & Commander\" (translate.py already uses that spelling).",
    ("wh40krp_talent", BC, "Radiant Presence"): "no combat effect: grants +10 Willpower against Fear and Intimidation to others within 20 m who can see him, never to the character; fear and social Intimidation are outside the fight engine and the bearer gains nothing. (If ally auras are ever programmed: test.fear +10 on allies within 20 m.)",
    ("wh40krp_talent", DH, "Sublime Arts"): "no combat effect (book used: Dark Heresy - The Radical's Handbook): lets Arcana be cast silently and without gestures at +2 Threshold; the engine has no gagging, binding or silence that stops casting, so the only fight result would be a voluntary penalty with no benefit.",
    ("wh40krp_talent", DH, "Genestealer’s Kiss"): "no combat effect (book used: Dark Heresy - Creatures Anathema): implantation of a hybrid that grows over months; the failed Toughness Test causes no damage, penalty or condition during the fight. The Genestealer's fight damage is its separate Claws weapon.",
    ("wh40krp_talent", RT, "Genestealer’s Kiss"): "no combat effect (books used: Rogue Trader - Stars of Inequity / Into the Storm): a months-long parasitic implantation, usable only on a helpless or incapacitated target per Into the Storm; no damage or in-fight condition. Claws are the separate fight weapon.",
    ("wh40krp_talent", DW, "Hunter of Aliens"): "needs primitive: an attack modifier that applies only against alien (xenos) targets: +2 accuracy (+10 WS) and +4 bonus (+2 Damage x2) on melee profiles only. creature_type_gate filters on D&D CREATURE_TYPES with no xenos category and the converter applies no type-gated always-on modifier; needs a xenos tag on cards plus a conditional initial mod (same primitive Hatred needs, translate.py line 688).",
    ("wh40krp_talent", OW, "Dual Shot"): "needs primitive: 40K two-weapon fighting with a combined pistol attack. One Full Action, one BS Test hits with both pistols; the -20 BS (= -4 accuracy) two-weapon penalty is waived; Aim +10/+20 (+2/+4 accuracy) and one red-dot sight +10 (+2) apply; Armour per hit but Toughness Bonus once against combined Damage; one successful Dodge negates both. No Only War book carries a Dual Shot entry (grep of all Only War texts empty), so this uses the Rogue Trader core definition; Only War's nearest equivalent is Gunslinger.",
    ("wh40krp_talent", RT, "Dual Shot"): "needs primitive: 40K two-weapon fighting with a combined pistol attack. One Full Action, one BS Test hits with both pistols; the -20 BS (= -4 accuracy) two-weapon penalty is waived; Aim +10/+20 (+2/+4 accuracy) and one red-dot sight +10 (+2) apply; Armour applies to each hit but Toughness Bonus once against the combined Damage; a single successful Dodge avoids both hits.",
    ("wh40krp_talent", BC, "Warp Lock"): "needs primitive: Psychic Phenomena and Perils of the Warp. Once per fight (per session), cancel one rolled Psychic Phenomenon/Perils result; the psyker then takes 1d5 Damage (x2 scale = 2d5) ignoring Armour (DR) and Toughness Bonus, and may make no Focus Power Tests and sustain no powers until the start of its next Turn.",
    ("wh40krp_talent", BC, "Blood God’s Contempt"): "needs primitive: a pre-emptive Willpower Test against any psychic, daemonic or warp power that directly targets or catches the creature in its area (prepared before the fight, Infamy Point spent; indirect harm such as summoned daemons or flung debris excluded; friendly powers must also be resisted). Pass: the power has no effect on him. Fail: the power applies normally and he becomes Frenzied (Black Crusade p.124). The engine has no warp-power tag on incoming effects to trigger the test and no imposed Frenzied state (FRENZY primitive).",
    ("wh40krp_talent", BC, "Storm of Iron"): "needs primitive: Hordes (the Horde trait and Magnitude damage). Needed: +floor(BSB/2) Magnitude damage, once per attack (not per hit), when a semi-auto burst, full-auto burst, Spray weapon or Blast weapon damages a Horde. The engine has no Horde or Magnitude (no match in abilities.py).",
    ("wh40krp_talent", DW, "Storm of Iron"): "needs primitive: Hordes (the Horde trait and Magnitude damage). Needed: double the Magnitude damage dealt to a Horde by a flamer, Semi Auto Burst or Full Auto Burst. The engine has no Horde or Magnitude, and no automatic-fire extra hits (see the Only War Storm of Iron row).",
    ("wh40krp_talent", BC, "Unholy Devotion"): "needs primitive: allied Minions who intercept hits. When a ranged attack would hit the character, each Minion within AgB metres makes an Agility Test (d100 vs its Ag). On a pass, that Minion takes the hit and all its effects instead. Any number of Minions may try. Minions only, not other allies. With no Minions in the fight the talent does nothing.",
    ("wh40krp_talent", BC, "Psychic Amplifier"): "no combat effect: the talent only helps a different character, the sorcerer or rider who casts through the beast (range and line of sight from the Glimmerwing, Tome of Fate; or +1 Psy Rating when the mounted rider Pushes, Tome of Excess). The beast carrying it casts nothing, so in its own fight nothing triggers. Psychic Phenomena and mounted riders do not exist in the engine either.",
    ("wh40krp_talent", BC, "Never Die"): "needs primitive: spending a Fate/Infamy point on an encounter-long immunity. The engine spends Fate only on test re-rolls (test machinery, ~line 5592) and on the fate_recovery heal (~line 5071); neither grants a lasting immunity. Needed: spend 1 Infamy Point (the card's fate pool) when first injured, Fatigued or Stunned, then for the rest of the fight ignore Critical injury effects, all Fatigue penalties (fatigue_attack_ladder) and the Stunned condition (ffg_stunned). Wounds damage and death still apply.",
    ("wh40krp_talent", OW, "Never Die"): "needs primitive: spending a Fate point on an encounter-long immunity. The engine spends Fate only on test re-rolls and the fate_recovery heal. Needed: spend 1 Fate Point when first injured, Fatigued or Stunned, then for the rest of the fight ignore Critical injury effects, Fatigue penalties (fatigue_attack_ladder) and the Stunned condition (ffg_stunned). Wounds damage and death still apply.",
    ("wh40krp_talent", BC, "Luminen Blast"): "needs primitive: a talent-granted ranged attack profile. The converter only rewrites the bonus of existing weapon profiles and cannot add a new attack. Needed: a Half Action BS attack, max range 10 m, damage 1d10 + 2xWPB Energy (x2 damage scale), Pen 2, Shocking (stun_test kind shocking exists), Blast (X <= IntB; irrelevant against a single target). Each use costs a Toughness Test, with +1 Fatigue on failure.",
    ("wh40krp_talent", DH, "Mental Fortress"): "needs primitive: retaliatory damage on a psyker who targets this character. When a psychic power targets the bearer, the caster makes a Willpower Test (d100 vs WP). On failure the caster takes 1d10 + bearer's WPB Impact damage (x2 scale) to the head, minus the caster's own WPB, ignoring armour and Toughness Bonus.",
    ("wh40krp_talent", DH, "Favoured of the Warp"): "needs primitive: Psychic Phenomena and Perils of the Warp. Needed: when a Power Roll triggers Psychic Phenomena, roll the Phenomena table twice and keep the more favourable result. The engine has no Phenomena table, so there is nothing to roll twice.",
    ("wh40krp_talent", DH, "Minor Arcana"): "no combat effect: grants one more psychic power, arcana or discipline (Disciples of the Dark Gods). Each Arcana power is its own row, and Psy Rating comes from Sorcerer/Master Sorcerer.",
    ("wh40krp_talent", DH, "Major Arcana"): "no combat effect: grants one more psychic power, arcana or discipline (Disciples of the Dark Gods). Each Arcana power is its own row.",
    ("wh40krp_talent", DW, "Kroot Leap"): "needs primitive: a 40K Knock-Down follow-up on a Charge hit (Mark of the Xenos; Knock-Down DW core p.241). After a successful Charge hit, a free Opposed Strength Test (d100). If the attacker wins, the target is prone (it needs a Stand action). At 2+ DoS add 1d5-3+SB damage (x2 scale, armour doubled) and 1 Fatigue. If the target wins by 2+ DoS, the attacker falls prone. The obstacle-jumping part has no use in an open-ground fight. The engine's prone comes only from the d20 trip op, and the converter has no on-charge-hit trigger shape.",
    ("wh40krp_talent", BC, "Thunder Charge"): "needs primitive: a charge path knock-down (on a Charge, an Opposed Strength Test against each foe other than the target that the charge passes past or through; each loser is knocked Prone, before the normal Charge attack); the engine's charge has no path and its trip op is a d20 contest, not a 40K Opposed Strength Test. In a strict one-on-one fight there is no foe in the way, so it acts only with several foes",
    ("wh40krp_talent", DW, "Thunder Charge"): "needs primitive: an extra attack triggered by the Charge (before the Charge attack, one unarmed attack against each charged opponent, carrying a Knock Down rider: Opposed Strength Test, loser knocked Prone; d5+1 unarmed attacks against a Horde); the engine's charge (charge_attack, +2 and charge_accuracy) gives one attack only and has no on-charge hook",
    ("wh40krp_talent", OW, "Thunder Charge"): "needs primitive: a charge path knock-down (on a Charge, an Opposed Strength Test against each foe other than the target that the charge passes past or through; each loser is knocked Prone, before the normal Charge attack); no charge path in the engine, and with one foe there is nobody in the way",
    ("wh40krp_talent", BC, "Sound Constitution"): "no combat effect: the extra Wound (one per purchase) is already counted in the stat block's printed Wounds, which the card's HP (5 x Wounds, idioms.hp) is built from; a max_hp modifier would count it twice",
    ("wh40krp_talent", DH, "Sound Constitution"): "no combat effect: the extra Wound is already counted in the stat block's printed Wounds, which the card's HP (5 x Wounds) is built from; a max_hp modifier would count it twice",
    ("wh40krp_talent", DW, "Sound Constitution"): "no combat effect: the extra Wound (one per purchase) is already counted in the stat block's printed Wounds, which the card's HP (5 x Wounds) is built from; a max_hp modifier would count it twice",
    ("wh40krp_talent", BC, "Gunslinger"): "needs primitive: 40K two-weapon fighting (a Full Action attacking with both weapons, each attack at -20, -10 with Ambidextrous); this talent reduces that penalty by 10 for two pistols (to +0 with Ambidextrous). The engine has no two-weapon attack or penalty (same gap as the TWO_WEAPON rows for Ambidextrous and Two-Weapon Wielder)",
    ("wh40krp_talent", DH, "Gunslinger"): "needs primitive: 40K two-weapon fighting (Two-Weapon Wielder: a Full Action attacking with both weapons, each Test at -20, -10 with Ambidextrous); this talent reduces the penalty by 10 for two pistols (to 0 with Ambidextrous). The engine has no two-weapon attack or penalty",
    ("wh40krp_talent", RT, "Gunslinger"): "needs primitive: 40K two-weapon fighting (both weapons attack in one Full Action, each at -20, -10 with Ambidextrous); this talent reduces that penalty by 10 for two pistols (to 0 with Ambidextrous). The engine has no two-weapon attack or penalty",
    ("wh40krp_talent", BC, "Corpus Conversion"): "needs primitive: bought Degrees of Success on a Focus Power Test (up to Toughness Bonus extra Degrees, each paid with 1d10 temporary Toughness characteristic damage and 1 Corruption Point); power rows read only Psy Rating and Willpower Bonus, and there is no self-inflicted characteristic damage cost",
    ("wh40krp_talent", DH, "Corpus Conversion"): "needs primitive: a Power Roll modifier paid in self-inflicted Damage (+Willpower Bonus to the Power Roll per 2 Damage the psyker takes, Free Action); power rows read only Psy Rating and Willpower Bonus and have no self-damage cost",
    ("wh40krp_talent", BC, "Sacrifice"): "no combat effect: needs 2d5 minutes of ritual preparation on a third party who is bound and helpless, which never exists in a one-on-one fight; the +5 per Degree Focus Power bonus and the 1d10 Energy burst (3 m, 5 m and Warp Weapon on Perils) only follow that ritual",
    ("wh40krp_talent", BC, "Sidearm"): "needs primitive: 40K two-weapon fighting with a mixed pistol and melee weapon (both attack in one Full Action, each at -20, -10 with Ambidextrous); this talent reduces the penalty by 10 (to +0 with Ambidextrous). The engine has no two-weapon attack or penalty",
    ("wh40krp_talent", OW, "Sidearm"): "needs primitive: 40K two-weapon fighting with a mixed pistol and melee weapon (both attack in one Full Action, each at -20, -10 with Ambidextrous); this talent reduces the penalty by 10 (to 0 with Ambidextrous). The engine has no two-weapon attack or penalty",
    ("wh40krp_talent", BC, "Target Selection"): "needs primitive (converter wiring): the fight engine already applies a -4 accuracy (= -20) penalty when a ranged profile with shoot_into_melee fires at a target engaged in melee (roster fights compute engagement in roster.py target_engaged_in_melee), and lets a Precise Shot receipt waive it. 40K ranged profiles do not set shoot_into_melee, and the converter has no rule shape that gives this talent the Precise Shot waiver. The Aim/friendly-fire clause needs allies",
    ("wh40krp_talent", DW, "Target Selection"): "needs primitive (converter wiring): the fight engine already applies a -4 accuracy (= -20, Hard) penalty when a shoot_into_melee ranged profile fires at a target engaged in melee (roster fights compute engagement), and a Precise Shot receipt waives it. 40K ranged profiles do not set shoot_into_melee, and the converter has no rule shape that gives this talent the waiver",
    ("wh40krp_talent", DH, "Armour of Contempt"): "needs primitive: a reduction on Corruption Points gained (each gain reduced by 1, minimum 0; the engine's corruption stat only tallies points a fight hands out) and accumulated-Corruption effects to ignore for one Round on a Free Action Willpower Test (no such effects in the engine)",
    ("wh40krp_talent", RT, "Armour of Contempt"): "needs primitive: a reduction on Corruption Points gained (each gain reduced by 1, minimum 0; the engine's corruption stat only tallies points a fight hands out) and accumulated-Corruption effects to ignore for 1 Round on a Free Action Willpower Test (no such effects in the engine)",
    ("wh40krp_talent", DH, "Sorcerer"): "no combat effect: an effective Psy Rating of 2 (the pr parameter the power rows read, as with Master Sorcerer's Psy Rating 4) and access to Arcana powers, each its own row; the +20 on Psychic Phenomena belongs to the Phenomena/Perils rows (needs primitive: Psychic Phenomena and Perils of the Warp), not to this talent. Entry is in Disciples of the Dark Gods, not the DH core",
    ("wh40krp_talent", RT, "Sorcerer"): "no combat effect: an effective Psy Rating of 2 (the pr parameter) and Arcana powers, each its own row; the Table 6-1 Renegade/Sorcerer row (Phenomena on doubles +5 per Psy Rating, Push +10 per rating to +4/+40) is a power-use rule (needs primitive: Psychic Phenomena and Pushing), not this talent's effect",
    ("wh40krp_talent", DW, "Electrical Succour"): "no combat effect: a one-minute (10 Round) meditation ritual while touching a powered machine or charged cell, done between fights to remove Fatigue (1 level plus 1 per extra Degree on an Ordinary +10 Toughness Test)",
    ("wh40krp_talent", BC, "Whirlwind of Death"): "needs primitive: Hordes (magnitude damage): +half Weapon Skill Bonus extra Magnitude damage on each melee hit against a Horde",
    ("wh40krp_talent", DW, "Whirlwind of Death"): "needs primitive: Hordes (magnitude damage): melee Magnitude damage against a Horde doubled",
    ("wh40krp_talent", OW, "Whirlwind of Death"): "needs primitive: extra melee attacks counted by engaged foes (one melee attack per foe in melee with the character, maximum = Weapon Skill Bonus, extras as Free Actions, not combinable with other extra-attack talents such as Lightning Attack); only acts when the creature is in melee with two or more foes. The existing 'extra' stat is an unconditional haste-style extra attack (abilities.py line 4257), not a per-foe count.",
    ("wh40krp_talent", BC, "Killing Strike"): "needs primitive: spending an Infamy Point (or Fate Point) on an All Out Attack to make that one melee attack impossible to Parry or Dodge (an undefendable-attack flag that still lets force fields such as Shadow or Displacement Fields act)",
    ("wh40krp_talent", DW, "Killing Strike"): "needs primitive: spending a Fate Point (before rolling) on an All-Out Attack so every melee attack that Round cannot be Parried or Dodged (an undefendable-attack flag for one round)",
    ("wh40krp_talent", BC, "Light Sleeper"): "no combat effect: counts as awake for Awareness Tests and surprise while asleep (fights in the engine start awake, no surprise rounds)",
    ("wh40krp_talent", OW, "Light Sleeper"): "no combat effect: counts as awake for Awareness Tests and surprise while asleep (fights in the engine start awake, no surprise rounds)",
    ("wh40krp_talent", RT, "Light Sleeper"): "no combat effect: counts as awake for Awareness Tests and surprise while asleep (fights in the engine start awake, no surprise rounds)",
    ("wh40krp_talent", DH, "Wall of Steel"): "needs ruling: the whole effect is a second Reaction usable only to Parry; the hybrid's GURPS defenses already allow a Parry against every attack (with the repeat penalty), so the owner must rule whether it becomes, e.g., no repeat-Parry penalty on the second Parry each turn",
    ("wh40krp_talent", DW, "Wall of Steel"): "needs ruling: the whole effect is a second Reaction usable only to Parry; the hybrid's GURPS defenses already allow a Parry against every attack (with the repeat penalty), so the owner must rule what it becomes",
    ("wh40krp_talent", RT, "Wall of Steel"): "needs ruling: the whole effect is a second Reaction usable only to Parry; the hybrid's GURPS defenses already allow a Parry against every attack (with the repeat penalty), so the owner must rule what it becomes",
    ("wh40krp_talent", BC, "Double Team"): "needs primitive: an accuracy bonus that applies only while ganging up (flanking): +2 accuracy (+10 WS), +4 (+20 WS) when an ally in the gang-up also has Double Team; the engine's flanking has no talent-raisable accuracy hook and no ally talent check",
    ("wh40krp_talent", RT, "Double Team"): "needs primitive: an accuracy bonus that applies only while ganging up (flanking): +2 accuracy (+10 WS), +4 (+20 WS) when the ally ganging up also has Double Team",
    ("wh40krp_talent", BC, "Blade Dancer"): "needs primitive: 40K two-weapon fighting (off-hand and Two-Weapon Wielder penalties): Blade Dancer reduces them by 10 (-20 to -10, to +0 with Ambidextrous) when both weapons are one-handed and Balanced",
    ("wh40krp_talent", OW, "Blade Dancer"): "needs primitive: 40K two-weapon fighting (both-weapon attacks at -20, off hand -40, Ambidextrous -10): Blade Dancer reduces the penalty by 10 (to +0 with Ambidextrous) with two one-handed Balanced weapons",
    ("wh40krp_talent", DH, "Dual Strike"): "needs primitive: 40K two-weapon fighting; one Full Action WS Test that hits with both weapons on a success",
    ("wh40krp_talent", DW, "Dual Strike"): "needs primitive: a paired-weapon strike: one Full Action attack roll (Aim +2/+4 accuracy allowed, no two-weapon penalty) that on a hit deals both weapons' damage, DR applied per hit, Toughness Bonus once against the sum, one successful Dodge or Parry negating both",
    ("wh40krp_talent", OW, "Dual Strike"): "needs primitive: a paired-weapon strike (talent absent from the Only War books; Rogue Trader/Deathwatch text used): one Full Action attack roll, no two-weapon penalty, both weapons' damage on a hit, DR per hit, Toughness Bonus once against the sum, one successful Dodge or Parry negates both",
    ("wh40krp_talent", RT, "Dual Strike"): "needs primitive: a paired-weapon strike: one Full Action attack roll (no two-weapon penalty) dealing both weapons' damage on a hit, DR per hit, Toughness Bonus once against the sum, one successful Dodge or Parry negating both",
    ("wh40krp_talent", BC, "Inspire Wrath"): "needs primitive: effects on allies (a Full Action Charm Test granting Hatred against a chosen foe to up to 10 x Fellowship listeners for the encounter, each resisting with an Opposed Willpower Test); the creature itself gains nothing",
    ("wh40krp_talent", BC, "Hip Shooting"): "needs primitive: a converter-emitted extra move (the engine's swift 'stride' rule, roster.py 1552-1575/1639/1695-1711, already gives a second move and then a standard action, but card_talents cannot emit it, it costs the swift action and it allows any standard action). Hip Shooting needs that Full Move limited to one single-shot ranged attack (no semi- or full-auto).",
    ("wh40krp_talent", DH, "Hip Shooting"): "needs primitive: a converter-emitted extra move (the engine's swift 'stride' rule already gives a second move and then a standard action, but card_talents cannot emit it, it costs the swift action and it allows any standard action). Hip Shooting (DH) needs that Full Move limited to one single pistol attack.",
    ("wh40krp_talent", DW, "Hip Shooting"): "needs primitive: a converter-emitted extra move (the engine's swift 'stride' rule already gives a second move and then a standard action, but card_talents cannot emit it, it costs the swift action and it allows any standard action). Hip Shooting needs that Full Move limited to one single-shot ranged attack (no automatic fire).",
    ("wh40krp_talent", RT, "Hip Shooting"): "needs primitive: a converter-emitted extra move (the engine's swift 'stride' rule already gives a second move and then a standard action, but card_talents cannot emit it, it costs the swift action and it allows any standard action). Hip Shooting needs that Full Move limited to one single-shot ranged attack (no automatic fire).",
    ("wh40krp_talent", BC, "Counter Attack"): "needs ruling: Counter Attack is keyed to the 40K Parry Reaction (one per Round). The hybrid lets a creature Parry every attack with a repeat penalty, so the owner must rule whether it triggers on every successful Parry or once per Round. Once ruled, it needs a primitive: a single attack at -4 accuracy with the parrying weapon against the attacker after a successful Parry (the engine already records event 'active_defense' == 'Parry'), never with extra attacks or offsets.",
    ("wh40krp_talent", DW, "Counter Attack"): "needs ruling: Counter Attack is keyed to the 40K Parry Reaction (one per Round). The hybrid lets a creature Parry every attack with a repeat penalty, so the owner must rule whether it triggers on every successful Parry or once per Round. Once ruled, it needs a primitive: a single attack at -4 accuracy with the parrying weapon against the attacker after a successful Parry.",
    ("wh40krp_talent", OW, "Counter Attack"): "needs ruling: Counter Attack is keyed to the 40K Parry Reaction. OW caps it at once per Turn, which fits the hybrid's unlimited Parries, but whether 'Turn' means once per Round of the hybrid is a ruling. Once ruled, it needs a primitive: one attack per Round at -4 accuracy with the parrying weapon against the attacker after a successful Parry, never with extra attacks or offsets.",
    ("wh40krp_talent", RT, "Counter Attack"): "needs ruling: Counter Attack is keyed to the 40K Parry Reaction (one per Round). The hybrid lets a creature Parry every attack with a repeat penalty, so the owner must rule whether it triggers on every successful Parry or once per Round. Once ruled, it needs a primitive: a single attack at -4 accuracy with the parrying weapon against the attacker after a successful Parry.",
    ("wh40krp_talent", BC, "Preternatural Speed"): "needs primitive: a charge-distance multiplier (x2 on the Charge Move only); the engine's 'speed' modifier changes all land movement, not the charge alone",
    ("wh40krp_talent", DW, "Preternatural Speed"): "needs primitive: multiple-attack profiles (Swift Attack offsets [0,0], Lightning Attack [0,0,0]) usable after a move and on a charge; the engine's charge strips offsets to [0] and after a move allows only 'standard' actions",
    ("wh40krp_talent", OW, "Preternatural Speed"): "needs primitive: a charge-distance multiplier (x2 on the Charge Move only); the engine's 'speed' modifier changes all land movement, not the charge alone",
    ("wh40krp_talent", RT, "Preternatural Speed"): "needs primitive: multiple-attack profiles (Swift Attack offsets [0,0], Lightning Attack [0,0,0]) usable after a move and on a charge; the engine's charge strips offsets to [0]. RT prints no entry, so this follows the Deathwatch text",
    ("wh40krp_talent", BC, "Into the Jaws of Hell"): "needs primitive: effects on allies (followers in sight of the bearer immune to Fear and Pinning); nothing for the bearer himself",
    ("wh40krp_talent", DH, "Into the Jaws of Hell"): "needs primitive: effects on allies (minions that can see the bearer immune to Fear and Pinning); nothing for the bearer himself",
    ("wh40krp_talent", DW, "Into the Jaws of Hell"): "needs primitive: effects on allies (followers in sight of the bearer immune to Fear and Pinning); nothing for the bearer himself",
    ("wh40krp_talent", RT, "Into the Jaws of Hell"): "needs primitive: effects on allies (followers in sight of the bearer immune to Fear and Pinning); the +5 ship Morale is starship combat, never in a fight",
    ("wh40krp_talent", BC, "Precise Blow"): "needs primitive: called shots (choosing the hit location at -20 WS, -4 accuracy); this talent reduces the melee penalty by 10 (-2 accuracy), to 0 with Sure Strike",
    ("wh40krp_talent", DH, "Precise Blow"): "needs primitive: called shots (choosing the hit location at -20 WS, -4 accuracy); this talent removes the whole penalty for melee",
    ("wh40krp_talent", DW, "Precise Blow"): "needs primitive: called shots (choosing the hit location at -20 WS, -4 accuracy); this talent removes the whole penalty for melee",
    ("wh40krp_talent", OW, "Precise Blow"): "needs primitive: called shots (choosing the hit location at -20 WS, -4 accuracy); this talent reduces the melee penalty by 10 (-2 accuracy), to 0 with Sure Strike",
    ("wh40krp_talent", RT, "Precise Blow"): "needs primitive: called shots (a Full Action choosing the hit location at -20 WS, -4 accuracy); this talent removes the whole penalty for melee",
    ("wh40krp_talent", BC, "Takedown"): "needs primitive: a declared non-lethal melee strike that deals no damage when its post-Armour/TB damage would be 1 or more, then a Toughness Test (+0) or Stunned for exactly 1 Round and prone (the engine's stun_test stuns for Degrees of Failure rounds and keeps the damage); usable on a Charge; the 40K Stun Action does not exist to lose its -20",
    ("wh40krp_talent", DH, "Takedown"): "needs primitive: a declared non-lethal melee strike that deals no damage when it would deal 1 or more, then a Toughness Test or Stunned for exactly 1 Round (the engine's stun_test stuns for Degrees of Failure rounds and keeps the damage)",
    ("wh40krp_talent", DW, "Takedown"): "needs primitive: a declared non-lethal melee strike that deals no damage when it would deal 1 or more, then a Toughness Test or Stunned for exactly 1 Round (the engine's stun_test stuns for Degrees of Failure rounds and keeps the damage); the 40K Stun Action does not exist to lose its -20",
    ("wh40krp_talent", OW, "Takedown"): "needs primitive: a declared non-lethal melee strike that deals no damage when its post-Armour/TB damage would be 1 or more, then a Toughness Test (+0) or Stunned for exactly 1 Round and prone (the engine's stun_test stuns for Degrees of Failure rounds and keeps the damage); usable on a Charge",
    ("wh40krp_talent", RT, "Takedown"): "needs primitive: a declared non-lethal melee strike that deals no damage when it would deal 1 or more, then a Toughness Test or Stunned for exactly 1 Round (the engine's stun_test stuns for Degrees of Failure rounds and keeps the damage)",
    ("wh40krp_talent", DW, "Leap Up"): "needs primitive: standing from prone as a free action (the engine's stand-up spends the move and provokes; prone happens in fights through knockback and trips)",
    ("wh40krp_talent", BC, "Meditation"): "no combat effect: removes one Fatigue level after 10 uninterrupted minutes and a Willpower Test, which never happens inside a fight",
    ("wh40krp_talent", DH, "Meditation"): "no combat effect: removes Fatigue in ten-minute trances, which never happens inside a fight",
    ("wh40krp_talent", DW, "Meditation"): "no combat effect: removes one Fatigue level after 10 uninterrupted minutes and a Willpower Test, which never happens inside a fight",
    ("wh40krp_talent", RT, "Meditation"): "no combat effect: removes one Fatigue level after 10 uninterrupted minutes and a Willpower Test, which never happens inside a fight",
    ("wh40krp_talent", BC, "Marksman"): "needs primitive: 40K range bands past a weapon's listed range (Long Range over 2x range at -10 BS / -2 accuracy, Extreme over 3x at -30 / -6, nothing past 4x); this talent removes both penalties",
    ("wh40krp_talent", RT, "Marksman"): "needs primitive: 40K range bands past a weapon's listed range (Long Range over 2x range at -10 BS / -2 accuracy, Extreme over 3x at -30 / -6, nothing past 4x); this talent removes both penalties",
    ("wh40krp_talent", BC, "Sharpshooter"): "needs primitive: called shots (choosing the hit location at -20, -4 accuracy); this talent reduces the penalty by 10 (-2 accuracy), to 0 with Deadeye Shot",
    ("wh40krp_talent", OW, "Sharpshooter"): "needs primitive: called shots (choosing the hit location at -20, -4 accuracy); this talent reduces the penalty by 10 (-2 accuracy), to 0 with Deadeye Shot",
    ("wh40krp_talent", RT, "Sharpshooter"): "needs primitive: called shots (a Full Action choosing the hit location at -20, -4 accuracy); this talent removes the whole penalty",
    ("wh40krp_talent", BC, "Hammer Blow"): "needs primitive: an All Out Attack variant of each melee profile (the engine's GURPS All-Out exists, but no converter shape adds a second profile): pen + half(SB) rounded down and stun_test {kind: concussive, modifier: -20}, single attack only; the melee-damage-bonus shape rewrites only the bonus, not pen or stun_test",
    ("wh40krp_talent", DW, "Hammer Blow"): "needs primitive: an All Out Attack variant of each melee profile (no converter shape adds a second profile): pen + half(SB) and stun_test {kind: shocking, modifier: 0, on_damage: true}, single attack only; the melee-damage-bonus shape rewrites only the bonus, not pen or stun_test. Replace the SUMMARY verdict: the full text is in the OCR at lines 12446-12454",
    ("wh40krp_talent", BC, "Flesh Render"): "needs primitive: a talent shape that doubles drop_lowest on Tearing melee profiles (weapon_terms sets drop_lowest = source dice for Tearing; Flesh Render's two extra dice / drop two on the doubled-dice idiom is drop_lowest = 2 x source dice). The melee-damage-bonus converter shape rewrites only the bonus, not drop_lowest",
    ("wh40krp_talent", BC, "Luminen Shock"): "needs primitive: an unarmed-attack converter shape that also reads Willpower Bonus (wpb). The profile would be dice 2d10, bonus 2*wpb, pen 2, stun_test {kind: shocking, modifier: 0, on_damage: true}, but card_talents passes only accuracy and sb to an 'unarmed attack' row (and _unarmed carries no pen or stun_test)",
    ("wh40krp_talent", DH, "Luminen Shock"): "needs primitive: 40K Fatigue levels that act on a 40K card (the rule 'fatigue' key adds a level, but wh40krp cards carry no fatigue_attack_ladder, so the level does nothing) and a Fatigue cost that Energy Cache waives. The attack itself fits the unarmed shape: 2d10 + 6 Energy",
    ("wh40krp_talent", DW, "Luminen Shock"): "needs primitive: a Fatigue level gained on a failed Toughness Test per use (a test effect whose fail adds fatigue, waived by Energy Cache) and 40K Fatigue penalties on 40K cards (no fatigue_attack_ladder is set). The attack is 2d10 + 6 Energy with stun_test {kind: shocking, modifier: 0, on_damage: true} (the _unarmed helper would also need to carry stun_test)",
    ("wh40krp_talent", RT, "Luminen Shock"): "needs primitive: a Fatigue level gained on a failed Toughness Test per use (waived by Energy Cache) and 40K Fatigue penalties on 40K cards (no fatigue_attack_ladder is set). The attack is 2d10 + 6 Energy with stun_test {kind: shocking, modifier: 0, on_damage: true} (the _unarmed helper would also need to carry stun_test)",
    ("wh40krp_talent", DH, "Luminen Charge"): "no combat effect: recharging or powering machinery takes one minute of ritual (the current 'charge action' verdict is a keyword misfire)",
    ("wh40krp_talent", DW, "Luminen Charge"): "no combat effect: recharging or powering machinery takes one minute of ritual",
    ("wh40krp_talent", RT, "Luminen Charge"): "no combat effect: recharging or powering machinery takes one minute of ritual (the current 'charge action' verdict is a keyword misfire)",
    ("wh40krp_talent", RT, "Pity the Weak"): "no combat effect: social skill test modifiers (Command, Commerce, Deception, Intimidation, Charm); the engine has no Intimidate action in a fight (read from Rogue Trader - The Soul Reaver.md 9683-9694)",
    ("wh40krp_talent", BC, "Independent Targeting"): "needs primitive: splitting a two-weapon attack between two different targets (two_weapon_pairs fires both weapons at one target). With that in place, this talent removes the 10 m limit between the targets; in a one-on-one fight it does nothing",
    ("wh40krp_talent", BC, "Deflect Shot"): "needs primitive: Armour Points that apply only against ranged hits from Primitive or Thrown profiles (+WS Bonus on all locations, only while a melee weapon is readied); a dr modifier applies to every attack",
    ("wh40krp_talent", DH, "Deflect Shot"): "needs ruling: the whole effect is a Reaction-paid Parry against Primitive or Thrown ranged attacks. Under the hybrid's GURPS active defences, should this creature be allowed to Parry those ranged attacks? (The engine's deflect trigger is the 3.5e Deflect Arrows free-hand gate and wh40krp profiles never set deflectable, so a primitive is still needed after the ruling)",
    ("wh40krp_talent", DW, "Deflect Shot"): "needs ruling: the whole effect is a Reaction-paid Parry against primitive or thrown ranged attacks; the hybrid's GURPS defences need a ruling on whether this allows Parrying those attacks",
    ("wh40krp_talent", OW, "Deflect Shot"): "needs primitive: Armour Points that apply only against ranged hits from Primitive or Thrown profiles (+WS Bonus on all locations, only while a melee weapon is readied)",
    ("wh40krp_talent", BC, "Sturdy"): "needs primitive: a modifier on the check to resist being grappled (+20 d100, i.e. +4 on the engine's d20 grapple_defense; no grapple modifier stat exists in MODS) and a 40K Takedown attack to resist",
    ("wh40krp_talent", DH, "Sturdy"): "needs primitive: a modifier on the check to resist being grappled (+20 d100 / +4 d20; no grapple modifier stat) and a 40K Takedown attack to resist",
    ("wh40krp_talent", RT, "Sturdy"): "needs primitive: a modifier on the check to resist being grappled (+20 d100 / +4 d20; no grapple modifier stat) and a 40K Takedown attack to resist",
    ("wh40krp_talent", DH, "Master Sorcerer"): "needs primitive: the Daemonic Presence trait and immunity to it (no daemonic_presence exists in the engine). The effective Psy Rating 4 is the pr parameter, and Daemonic Mastery Tests are binding rituals outside the fight (read from Disciples of the Dark Gods 9499-9512, 9713-9718)",
    ("wh40krp_talent", RT, "Master Sorcerer"): "no combat effect: sets Psy Rating (equal to unmodified Intelligence Bonus), the pr parameter every psychic power row reads (read from Edge of the Abyss 7876-7882)",
    ("wh40krp_talent", DH, "Energy Cache"): "needs primitive: 40K Fatigue levels that act on 40K cards (no fatigue_attack_ladder is set) and a per-use Fatigue cost on Luminen Shock and Luminen Blast that this talent waives",
    ("wh40krp_talent", RT, "Energy Cache"): "needs primitive: 40K Fatigue levels that act on 40K cards (no fatigue_attack_ladder is set) and a per-use Fatigue cost (on a failed Toughness Test) on Luminen Shock and Luminen Blast that this talent waives",
    ("wh40krp_talent", DH, "Iron Discipline"): "needs primitive: effects on allies (the holder's followers in sight re-roll failed Willpower Tests against Fear and Pinning; the engine's test_reroll.fear / test_reroll.pinning can only sit on the holder, not be granted to allied cards)",
    ("wh40krp_talent", RT, "Iron Discipline"): "needs primitive: effects on allies (up to Willpower Bonus followers who can see the holder re-roll failed Willpower Tests against Fear and Pinning; the +10 Command in a boarding action is out of the fight)",
    ("wh40krp_talent", DW, "Iron Discipline"): "needs primitive: effects on allies (up to Willpower Bonus followers who can see the holder re-roll failed Willpower Tests against Fear and Pinning)",
    ("wh40krp_talent", OW, "Iron Discipline"): "needs primitive: Only War Comrades and Orders (the holder's Comrade fails a Fear or Pinning Test only on a roll of doubles)",
    ("wh40krp_talent", BC, "Iron Discipline"): "needs primitive: effects on allies (followers who can see the holder re-roll failed Willpower Tests against Fear and Pinning)",
    ("wh40krp_talent", DW, "Touched by the Fates"): "needs primitive: the parenthesised Fate Point count of the trait Touched by the Fates (X) read into the card (X Fate Points through the existing fate stat). card_talents passes a parenthesised choice only as kind/sense/skill text, never as a number, and traits are not applied at all. Also needed: 40K Righteous Fury for the NPC.",
    ("wh40krp_talent", OW, "Touched by the Fates"): "needs primitive: the parenthesised Fate Point count of the trait Touched by the Fates (X) read into the card (X Fate Points through the existing fate stat; traits are not applied and parenthesised choices pass only as kind/sense/skill text). Also needed: 40K Righteous Fury for the creature.",
    ("wh40krp_talent", BC, "Touched by the Fates"): "needs primitive: the parenthesised Fate Point count of the trait Touched by the Fates (X) read into the card (X Fate Points through the existing fate stat; traits are not applied and parenthesised choices pass only as kind/sense/skill text). Also needed: Black Crusade Zealous Hatred for the creature.",
    ("wh40krp_talent", BC, "Crack Shot"): "needs primitive: 40K Critical Damage (+2 Damage, +4 on the engine's x2 scale, added only when a ranged hit causes Critical Damage, i.e. damage past 0 Wounds; owner ruled 2026-12-19 that 40K creatures fight on past 0, but the engine has no Critical Damage primitive yet)",
    ("wh40krp_talent", DH, "Crack Shot"): "needs primitive: 40K Critical Damage (+2 Damage, +4 on the engine's x2 scale, added only when a ranged hit causes Critical Damage)",
    ("wh40krp_talent", RT, "Crack Shot"): "needs primitive: 40K Critical Damage (+2 Damage, +4 on the engine's x2 scale, added only when a ranged hit causes Critical Damage)",
    ("wh40krp_talent", BC, "Sure Strike"): "needs primitive: called shots (choosing the hit location at -20 to hit; this talent cuts the melee called-shot penalty to -10, i.e. -4 to -2 accuracy). Hit-location armour tables exist, but there is no called-shot action.",
    ("wh40krp_talent", DH, "Sure Strike"): "needs primitive: attacker's choice of hit location between the rolled and the digit-reversed d100 result on melee hits (the engine rolls a d20 to hit and a random location; nothing lets the attacker choose between two locations)",
    ("wh40krp_talent", DW, "Sure Strike"): "needs primitive: attacker's choice of hit location between the rolled and the digit-reversed d100 result on melee hits (random hit locations exist; no choice between two)",
    ("wh40krp_talent", OW, "Sure Strike"): "needs primitive: called shots (choosing the hit location at -20 to hit; this talent cuts the melee called-shot penalty to -10, i.e. -4 to -2 accuracy)",
    ("wh40krp_talent", RT, "Sure Strike"): "needs primitive: attacker's choice of hit location between the rolled and the digit-reversed d100 result on melee hits (random hit locations exist; no choice between two)",
    ("wh40krp_talent", BC, "Quick Draw"): "needs primitive: readying a weapon as a Free Action (40K Ready is a Half Action). Cards start armed, so this matters only for drawing a second weapon after a Disarm, and the roster's re-arming costs an action.",
    ("wh40krp_talent", RT, "Quick Draw"): "needs primitive: readying a weapon as a Free Action (40K Ready is a Half Action). Cards start armed, so this matters only for re-arming after a Disarm, which costs an action in the roster.",
    ("wh40krp_talent", BC, "Deadeye Shot"): "needs primitive: called shots (choosing the hit location at -20 to hit; this talent cuts the ranged called-shot penalty to -10, i.e. -4 to -2 accuracy)",
    ("wh40krp_talent", DH, "Deadeye Shot"): "needs primitive: called shots (choosing the hit location at -20 to hit; this talent cuts the penalty to -10, i.e. -4 to -2 accuracy)",
    ("wh40krp_talent", OW, "Deadeye Shot"): "needs primitive: called shots (choosing the hit location at -20 to hit; this talent cuts the ranged called-shot penalty to -10, i.e. -4 to -2 accuracy)",
    ("wh40krp_talent", RT, "Deadeye Shot"): "needs primitive: called shots (choosing the hit location at -20 to hit; this talent cuts the penalty to -10, i.e. -4 to -2 accuracy)",
    ("wh40krp_talent", BC, "Street Fighting"): "needs primitive: 40K Critical Damage (+Weapon Skill Bonus Damage, x2 on the engine scale, added only when a knife, small-weapon or unarmed hit causes Critical Damage)",
    ("wh40krp_talent", DH, "Street Fighting"): "needs primitive: 40K Critical Damage (+2 Damage, +4 on the engine scale, added only when an unarmed or knife hit causes Critical Damage)",
    ("wh40krp_talent", DW, "Street Fighting"): "needs primitive: 40K Critical Damage (+2 Damage, +4 on the engine scale, added only when an unarmed or knife hit causes Critical Damage)",
    ("wh40krp_talent", OW, "Street Fighting"): "needs primitive: 40K Critical Damage (+half Weapon Skill Bonus Damage, x2 on the engine scale, added only when a knife, small-weapon or unarmed hit causes Critical Damage)",
    ("wh40krp_talent", BC, "Assassin Strike"): "needs primitive: a free half move (Agility Bonus metres, 40K Half Move) after a melee attack, on a passed Acrobatics (Agility) Test, once per Round, provoking no free attack (disengaging without an attack of opportunity)",
    ("wh40krp_talent", DH, "Assassin Strike"): "needs primitive: a free Half Move after a melee attack on a passed Acrobatics (Agility) Test, provoking no free attack (disengaging without an attack of opportunity)",
    ("wh40krp_talent", DW, "Assassin Strike"): "needs primitive: a free half move after a melee attack on a passed Acrobatics (Agility) Test, once per Round, provoking no free attack",
    ("wh40krp_talent", OW, "Assassin Strike"): "needs primitive: a free half move after a melee attack on a passed Acrobatics (Agility) Test, once per Round, provoking no free attack",
    ("wh40krp_talent", RT, "Assassin Strike"): "needs primitive: a free half move after a melee attack on a passed Acrobatics (Agility) Test, once per Round, provoking no free attack",
    ("wh40krp_talent", BC, "Hard Target"): "needs primitive: a modifier on ranged attacks made against the bearer (-20 BS = -4 accuracy on the d20 scale) that starts when the bearer takes a Charge or Run action and lasts until the start of the bearer's next turn (the engine has a charge but no Run action and no incoming ranged-only modifier; 'pinned' is a penalty on the bearer's own ranged attacks, not on attacks against him)",
    ("wh40krp_talent", DH, "Hard Target"): "needs primitive: a modifier on ranged attacks made against the bearer (-20 BS = -4 accuracy) that starts when the bearer Charges or Runs and lasts until the start of the bearer's next Turn (no Run action and no incoming ranged-only modifier in the engine)",
    ("wh40krp_talent", DW, "Hard Target"): "needs primitive: a modifier on ranged attacks made against the bearer (-20 BS = -4 accuracy) that starts when the bearer Charges or Runs and lasts until the start of the bearer's next turn (no Run action and no incoming ranged-only modifier in the engine)",
    ("wh40krp_talent", OW, "Hard Target"): "needs primitive: a modifier on ranged attacks made against the bearer (-20 BS = -4 accuracy) that starts when the bearer Charges or Runs and lasts until the start of the bearer's next Turn (no Run action and no incoming ranged-only modifier in the engine)",
    ("wh40krp_talent", RT, "Hard Target"): "needs primitive: a modifier on ranged attacks made against the bearer (-20 BS = -4 accuracy) that starts when the bearer Charges or Runs and lasts until the start of the bearer's next Turn (no Run action and no incoming ranged-only modifier in the engine)",
    ("wh40krp_talent", BC, "Sprint"): "needs primitive: 40K Full Move and Run actions (+Agility Bonus metres on a Full Move; a doubled Run for one round; one level of Fatigue when used on two consecutive turns); the 'speed' modifier would also raise half moves and charges, so it is not a faithful fit",
    ("wh40krp_talent", DH, "Sprint"): "needs primitive: 40K Full Move and Run actions (+Agility Bonus metres on a Full Move; a doubled Run for one Round; one level of Fatigue when used on two consecutive turns)",
    ("wh40krp_talent", DW, "Sprint"): "needs primitive: 40K Full Move and Run actions (+Agility Bonus metres on a Full Move; a doubled Run for one Round; one level of Fatigue when used on two consecutive Turns)",
    ("wh40krp_talent", OW, "Sprint"): "needs primitive: 40K Full Move and Run actions (+Agility Bonus metres on a Full Move; a doubled Run for one Round; one level of Fatigue when used on two consecutive Turns)",
    ("wh40krp_talent", RT, "Sprint"): "needs primitive: 40K Full Move and Run actions (+Agility Bonus metres on a Full Move; a doubled Run for one Round; one level of Fatigue when used on two consecutive Turns)",
    ("wh40krp_talent", BC, "Jaded"): "needs primitive: a source tag on Fear Tests separating Warp/daemonic terrors from natural ones, so the bearer passes natural-source Fear Tests unrolled (test_pass.fear limited to non-Warp sources); a plain test_pass.fear would wrongly also cover daemons, and 40K cards carry no Daemonic tag",
    ("wh40krp_talent", DH, "Jaded"): "no combat effect: only stops Insanity Points from mundane horrors (no Fear Test change in the Dark Heresy text; the engine hands out no Insanity Points for horror, matching the Soul of Stone and Mental Fortitude precedent)",
    ("wh40krp_talent", OW, "Jaded"): "needs primitive: a source tag on Fear Tests separating Warp terrors from mundane ones, so the bearer passes mundane-source Fear Tests unrolled (test_pass.fear limited to non-Warp sources); the Insanity Point half has no fight effect",
    ("wh40krp_talent", RT, "Jaded"): "needs primitive: a source tag on Fear Tests separating Warp terrors from mundane ones, so the bearer passes mundane-source Fear Tests unrolled (test_pass.fear limited to non-Warp sources); the Insanity Point half has no fight effect",
    ("wh40krp_talent", BC, "True Grit"): "needs primitive: 40K Critical Damage (damage past 0 Wounds on the Critical Effects tables, per the owner's 2026-12-19 fight-on-past-0 ruling; not yet in the engine); this talent reduces each Critical Damage amount (after Armour and Toughness) by Toughness Bonus, minimum 1",
    ("wh40krp_talent", DH, "True Grit"): "needs primitive: 40K Critical Damage (damage past 0 Wounds on the Critical Effects tables; not yet in the engine); this talent halves each Critical Damage amount, rounding up",
    ("wh40krp_talent", DW, "True Grit"): "needs primitive: 40K Critical Damage (damage past 0 Wounds on the Critical Effects tables; not yet in the engine); this talent halves each Critical Damage amount, rounding up",
    ("wh40krp_talent", OW, "True Grit"): "needs primitive: 40K Critical Damage (damage past 0 Wounds on the Critical Effects tables; not yet in the engine); this talent reduces each Critical Damage amount by Toughness Bonus, minimum 1",
    ("wh40krp_talent", RT, "True Grit"): "needs primitive: 40K Critical Damage (damage past 0 Wounds on the Critical Effects tables; not yet in the engine); this talent halves each Critical Damage amount, rounding up",
    ("wh40krp_talent", BC, "Hatred"): "needs primitive: an attack modifier against one named enemy group (+10 WS = +2 melee accuracy only against cards of the chosen 40K group, e.g. Adeptus Astartes, Imperial Guard, Daemons, Xenos (specific)); 40K cards carry no faction tag (the retreat Willpower Test has no fight effect)",
    ("wh40krp_talent", DH, "Hatred"): "needs primitive: an attack modifier against one named enemy group (+10 WS = +2 melee accuracy only against cards of the chosen group); 40K factions are not creature types and cards carry no group tag",
    ("wh40krp_talent", DW, "Hatred"): "needs primitive: an attack modifier against one named enemy group (+10 WS = +2 melee accuracy only against cards of the chosen group: Chaos Space Marines, Daemons, Mutants, Psykers, Xenos (specific)); cards carry no group tag",
    ("wh40krp_talent", RT, "Hatred"): "needs primitive: an attack modifier against one named enemy group (+10 WS = +2 melee accuracy only against cards of the chosen group: Criminals, Pirates, Xeno (specific), Psykers, Mutants...); cards carry no group tag",
    ("wh40krp_talent", BC, "Rapid Reaction"): "no combat effect: only cancels Surprise (an Agility Test when surprised or ambushed); engine fights have no surprise round (the 'ambush' stat and declares_unaware only add damage against an unaware target), and it is not an Initiative modifier",
    ("wh40krp_talent", DH, "Rapid Reaction"): "no combat effect: only cancels Surprise (an Agility Test when Surprised or ambushed); engine fights have no surprise round, and it is not an Initiative modifier",
    ("wh40krp_talent", DW, "Rapid Reaction"): "no combat effect: only cancels Surprise (an Agility Test when surprised or ambushed); engine fights have no surprise round, and it is not an Initiative modifier",
    ("wh40krp_talent", OW, "Rapid Reaction"): "no combat effect: only cancels Surprise (an Agility Test when surprised or ambushed); engine fights have no surprise round, and it is not an Initiative modifier",
    ("wh40krp_talent", RT, "Rapid Reaction"): "no combat effect: only cancels Surprise (an Agility Test when surprised or ambushed); engine fights have no surprise round, and it is not an Initiative modifier",
    ("wh40krp_talent", BC, "Hardy"): "no combat effect: natural healing and medical treatment rate (always heals as lightly wounded), which happens after the fight",
    ("wh40krp_talent", DW, "Hardy"): "no combat effect: natural healing and medical treatment rate (always heals as Lightly Damaged), which happens after the fight",
    ("wh40krp_talent", OW, "Hardy"): "no combat effect: natural healing and medical treatment rate (always heals as lightly wounded), which happens after the fight",
    ("wh40krp_talent", RT, "Hardy"): "no combat effect: natural healing and medical treatment rate (always heals as Lightly Wounded), which happens after the fight",
    ("wh40krp_talent", BC, "Crippling Strike"): "needs primitive: 40K Critical Damage (+2 book Critical Damage when a melee hit causes Critical Damage; +4 on the engine's x2 Wounds scale, halved back when the Critical Effects table is read)",
    ("wh40krp_talent", DH, "Crippling Strike"): "needs primitive: 40K Critical Damage (+1d5-1 book Critical Damage when a melee hit causes Critical Damage; doubled on the engine's x2 Wounds scale like the other lines)",
    ("wh40krp_talent", DW, "Crippling Strike"): "needs primitive: 40K Critical Damage (+4 book Critical Damage when a melee hit causes Critical Damage; +8 on the engine's x2 Wounds scale)",
    ("wh40krp_talent", RT, "Crippling Strike"): "needs primitive: 40K Critical Damage (+4 book Critical Damage when a melee hit causes Critical Damage; +8 on the engine's x2 Wounds scale)",
    ("wh40krp_talent", BC, "Frenzy"): "needs primitive: the Frenzied state as an activated action the converter applies (one full Round spent fuelling, Frenzied from the next Round for the rest of the fight): +2 melee accuracy (WS +10) and char.s/char.t/char.wp +10, a ranged-only -4 accuracy (BS -20; the engine's accuracy stat is not ranged-only) and char.int/char.fel -20, frenzied_no_parry, test_pass.fear and test_pass.pinning, stun immunity (stun_resist is only a Toughness Test) and Fatigue immunity, a must-attack-the-nearest-enemy-in-melee AI rule, no psychic powers while Frenzied (the Willpower Test to leave applies only once combat ends or no targets remain)",
    ("wh40krp_talent", DH, "Frenzy"): "needs primitive: the Frenzied state as an activated action the converter applies (one Round spent psyching up, Frenzied from the next Round for the fight): char.s/char.wp +10, -2 melee accuracy (WS -10) and char.int -10, frenzied_no_parry, a forced All-Out Attack whenever possible and a must-attack-the-nearest-enemy AI rule, no psychic powers while Frenzied (Dark Heresy gives no Fear/Pinning/Stun immunity)",
    ("wh40krp_talent", DW, "Frenzy"): "needs primitive: the Frenzied state as an activated action the converter applies (one full Round fuelling, Frenzied from the next Round for the combat): +2 melee accuracy (WS +10) and char.s/char.t/char.wp +10, a ranged-only -4 accuracy (BS -20) and char.int -20, frenzied_no_parry, test_pass.fear and test_pass.pinning, stun immunity (not the stun_resist Toughness Test) and Fatigue immunity, a must-attack-the-nearest-enemy AI rule, no Psychic Techniques while Frenzied",
}
# The engine pairs two weapons (codex_wh40krp.two_weapon_pairs: -20 each,
# -10 with Ambidextrous); these talents change that pair, which the
# converter does not read yet.
for _name in ("Blade Dancer", "Gunslinger", "Sidearm", "Dual Strike", "Dual Shot",
              "Independent Targeting"):
    for _key in [k for k in BATCH_GAPS if k[2] == _name]:
        BATCH_GAPS[_key] = (f"needs converter: {_name} changes the two-weapon pair "
                            "(codex_wh40krp.two_weapon_pairs reads Two-Weapon Wielder and "
                            "Ambidextrous only)")
GAPS.update(BATCH_GAPS)

# Paranoia (RT core 12860-12865, OW core 16341-16349, BC core 19223-19230):
# +2 on Initiative rolls (Initiative is in Agility Bonus units, 1:1).
PARANOIA = _initiative(
    "paranoia", 2, [],
    omitted=["the GM's secret Perception Tests to notice hidden threats (no hidden threats "
             "or surprise in the engine's fights)"])
# Battle Rage (DW core 11936-11941, RT core 12016-12020, BC core 17744-17751):
# may Parry while Frenzied (battle_rage cancels frenzied_no_parry).
BATTLE_RAGE = _mods("battle-rage", ["battle_rage"], 1, "parry while frenzied")
BATTLE_RAGE_REROLL = dict(
    BATTLE_RAGE,
    omitted=["re-rolling a failed roll to snap out of or resist entering Frenzy (the "
             "engine's Frenzy is entered by choice and lasts the fight, with no roll)"])
# Blademaster (DH core 18377-18384, RT 12032-12036, DW 11952-11956, OW
# 15527-15534, BC 17773-17779): re-roll one missed attack a round.
BLADEMASTER = _mods("blademaster", ["reroll_miss_per_round"], 1, "miss re-roll",
                    omitted=["the bladed-weapon limit (40K profiles carry no blade tag; the "
                             "re-roll applies to every melee profile)"])
# Blind Fighting: half the obscured-vision penalties, melee only (RT 12065-12070,
# DW 11957-11963, OW 15546-15558, BC 17853-17863); every attack in DH (18386-18394).
BLIND_FIGHTING_MELEE = _mods("blind-fighting", ["blind_fighting"], 1, "obscured vision")
BLIND_FIGHTING_ALL = _mods("blind-fighting", ["blind_fighting"], 2, "obscured vision")
# Catfall: an Agility Test cuts a fall by Agility Bonus metres a Degree (DH
# 18403-18412, RT 12085-12093, DW 11997-12004); automatic in OW (15468-15477)
# and BC (17917-17926).
CATFALL_TEST = _mods("catfall", ["catfall"], 1, "falling damage reduction")
CATFALL_AUTO = _mods("catfall", ["catfall"], 2, "falling damage reduction")
# Touched by the Fates (DH: Disciples of the Dark Gods 15874-15881, DH: The
# Radical's Handbook 18637-18645, RT: Hostile Acquisitions 23250-23259): Fate
# Points equal to half the Willpower Bonus rounding up; the engine spends
# "fate" on d100 re-rolls.
TOUCHED_BY_THE_FATES = dict(
    rule=dict(time="initial", effects=[dict(op="mod", stat="fate", value="={half(wpb+1)}",
                                           until="encounter",
                                           group="touched-by-the-fates.fate")]),
    params=["wpb"], kind="fate point",
    omitted=["burning a Fate Point to survive death",
             "Righteous Fury for the NPC (needs primitive: 40K Righteous Fury)"])
TRANSLATIONS.update({
    **{("wh40krp_talent", b, "Paranoia"): PARANOIA for b in [RT, OW, BC]},
    ("wh40krp_talent", BC, "Battle Rage"): BATTLE_RAGE_REROLL,
    **{("wh40krp_talent", b, "Battle Rage"): BATTLE_RAGE for b in [DW, RT]},
    **{("wh40krp_talent", b, "Blademaster"): BLADEMASTER for b in [DH, RT, DW, OW, BC]},
    ("wh40krp_talent", DH, "Blind Fighting"): BLIND_FIGHTING_ALL,
    **{("wh40krp_talent", b, "Blind Fighting"): BLIND_FIGHTING_MELEE for b in [RT, DW, OW, BC]},
    **{("wh40krp_talent", b, "Catfall"): CATFALL_TEST for b in [DH, RT, DW]},
    **{("wh40krp_talent", b, "Catfall"): CATFALL_AUTO for b in [OW, BC]},
    **{("wh40krp_talent", b, "Touched by the Fates"): TOUCHED_BY_THE_FATES
       for b in [DHDD, DHRH, "Rogue Trader: Hostile Acquisitions"]},
})


# Owner ruling 2026-12-19 (a): the hybrid keeps GURPS active defenses, so a
# talent that adds a Dodge or Parry Reaction adds nothing, and one that
# spends the Reaction on an attack is a free attack once a round.
# Furious Assault (DH core 18745-18752, RT 12405-12410, DW 12408-12413, OW
# 15787-15796, BC 18610-18617): an extra attack after a melee hit, at the
# same modifiers. The books tie it to a hit with All Out Attack; ruling (a)
# makes it any melee hit, once a round.
FURIOUS_ASSAULT = dict(
    rule=dict(time="hit", free=True, melee_trigger=True, cost={"furious_assault": 1},
              effects=[dict(MELEE, bonus="$bonus")]),
    params=WEAPON, kind="melee follow-up",
    omitted=["the All Out Attack condition (owner ruling 2026-12-19 (a): after any melee hit)"])
# Counter Attack (DH core 18464-18471 "Counter-attack", RT 12141-12146, DW
# 12055-12060, OW 15624-15638, BC): after a successful Parry, an attack on
# that opponent with the parrying weapon at -20 (-4 on the d20).
COUNTER_ATTACK = dict(
    rule=dict(time="parried", free=True, melee_trigger=True,
              cost={"counter_attack": 1}, effects=[dict(MELEE, bonus="$bonus", accuracy="={accuracy-4}")]),
    params=WEAPON, kind="parry counter")
REACTION_ONLY = ("no combat effect: an extra Dodge or Parry Reaction; the hybrid's GURPS "
                 "defenses already allow one against every attack (owner ruling 2026-12-19 (a))")
TRANSLATIONS.update({
    **{("wh40krp_talent", b, "Furious Assault"): FURIOUS_ASSAULT for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_talent", b, n): COUNTER_ATTACK
       for b in [DH, RT, DW, OW, BC] for n in ("Counter Attack", "Counter-attack")},
})
GAPS.update({
    **{("wh40krp_talent", b, "Step Aside"): REACTION_ONLY for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_talent", b, "Wall of Steel"): REACTION_ONLY for b in [DH, RT, DW]},
    **{("wh40krp_talent", b, "Deflect Shot"): (
        "needs primitive: Parry against ranged attacks from Primitive or Thrown weapons "
        "(DH core, DW core)") for b in [DH, DW]},
    **{("wh40krp_talent", b, "Deflect Shot"): (
        "needs primitive: DR equal to the WS Bonus against Primitive or Thrown ranged hits "
        "while holding a melee weapon (OW core, BC core)") for b in [OW, BC]},
})


# ---------------------------------------------------------------------------
# Creature traits (family "wh40krp_trait"). The Codex has no trait entries:
# each row cites the Traits chapter (or supplement) it was read from, and
# codex_wh40krp.card_traits applies it to every 40K creature card whose
# Traits line names it. "n" is the trait's parenthesised number (Flyer (6),
# Machine (4), Size (Hulking) through SIZE_NUMBER). Read and checked against
# the books by the 2026-12-20 trait pass.
# ---------------------------------------------------------------------------
SIZE_NUMBER = {"miniscule": 1, "minuscule": 1, "puny": 2, "scrawny": 3, "weedy": 3,
               "average": 4, "hulking": 5, "enormous": 6, "massive": 7, "immense": 8,
               "monumental": 9, "titanic": 10}
# Size: attackers add 10 x (n - 4) to hit (DW core 13888-13924 Table 4-4; DH
# core 41182-41190, Table 7-9; RT core 39154-39220 Table 14-2; OW core
# 17280-17370 Table 5-6; BC core 21234-21366 Table 4-8). +10 to hit is AC -2.
SIZE = dict(rule=dict(time="initial", effects=[dict(
    op="mod", stat="ac", value="={8-2*n}", until="encounter", group="size.ac")]),
    params=["n"], kind="size to-hit modifier",
    omitted=["the Stealth/Concealment modifier (no hiding in a fight)",
             "Base Movement by Size (already in the printed Movement)"])
# Enormous printed bare = Size (Enormous): +20 to hit (RT core Table 14-2).
ENORMOUS = _mods("enormous", ["ac"], -4, "size: easier to hit",
                 omitted=["movement AB+2 (already in the printed Movement)"])
# Amorphous: may shift one Size step; the fight takes the smaller one, -10 to
# be hit (DH core 40909-40916, DW core 13463-13470, RT Koronus Bestiary
# 12431-12434).
AMORPHOUS = _mods("amorphous", ["ac"], 2, "size step: harder to hit",
                  omitted=["growing one Size step (no fight use)"])
# Dark Sight: sees normally in total darkness (DW core 13530-13532, DH core
# 40960-40962, RT core 38919-38922, OW core 17112-17114, BC core 20866-20868).
DARK_SIGHT = _mods("dark-sight", ["optical_darkvision"], 1000, "sight in darkness")
# From Beyond: immune to Fear, Pinning, Insanity and mind-affecting powers
# (DW core 13671-13675, DH core 41025-41028, RT core 38972-38977, OW core
# 17050-17054, BC core 21051-21055).
FROM_BEYOND = dict(kind="card", card={"effect_immunities": [
    "fear", "pinning", "mind_affecting", "mind_control"]}, params=[],
    omitted=["Insanity Points (none in a fight)"])
# Machine (X): X Armour Points (already in the printed Armour), immune to
# mind-influencing powers, armour counts against fire (DW core 13744-13752,
# DH core 41034-41040, RT core 38978-38981, BC core 21086-21093).
MACHINE = dict(kind="card", card={"effect_immunities": ["mind_affecting", "mind_control"],
                                  "resistance": {"fire": "$n"}}, params=["n"],
               omitted=["X Armour Points: already in the printed Armour, so in DR",
                        "no breathing, vacuum and cold (no such scene state in a fight)"])
# Flyer (X): flies at X in place of the Agility Bonus; the fly speed is the
# Full Move, 2X metres (DW core 13665-13670, DH core 41019-41024, RT core
# 38965-38970, OW core 17043-17048, BC core 21044-21049).
FLYER = dict(rule=dict(time="initial", effects=[dict(
    op="mod", stat="flight", value="={5*((feet(2*n)+2)//5)}", until="encounter",
    group="flyer.flight")]), params=["n"], kind="flight",
    omitted=["altitude bands and falling (the engine's 3D positions stand in)"])
# Unnatural Senses (X): perceives within X metres without sight, "usually 15
# metres" (DH core 41314-41320, RT core 39288-39293, DW core 14084-14089, BC
# core 21499-21503): blindsight.
UNNATURAL_SENSES = dict(kind="card", card={"senses": {"blindsight": {
    "range": "={feet(n)}", "source": "40K Roleplay Unnatural Senses trait"}}}, params=["n"])
# Sonar Sense: locates solid objects within 30 metres (DH core 41192-41197,
# BC core 21367-21372).
SONAR_SENSE = dict(kind="card", card={"senses": {"blindsense": {
    "range": 100, "source": "40K Roleplay Sonar Sense trait, 30 metres"}}}, params=[],
    omitted=["others may hear the keening (no detection of the user in a fight)"])
# Tyranid: immune to pinning, mind-affecting powers, disease and poisons
# including Toxic (DW core 14011-14020).
TYRANID = dict(kind="card", card={"effect_immunities": [
    "pinning", "poison", "disease", "mind_affecting"]}, params=[],
    omitted=["cold and heat hazards (none in a fight)"])
# Undying: cannot be harmed by poisons or toxins (DW core 14021-14024, DH
# Ascension 21078-21082, BC core 21484-21487).
UNDYING = dict(kind="card", card={"effect_immunities": ["poison", "disease"]}, params=[],
               omitted=["no need to breathe, survives vacuum (no such scene state)"])
# Altered Physique (RT The Soul Reaver 13053-13066): gnarlskin (already in the
# printed Armour) and immune to poisons and toxins.
ALTERED_PHYSIQUE = dict(kind="card", card={"effect_immunities": ["poison", "disease"]},
                        params=[], omitted=["Natural Armour 2: already in the printed Armour"])
# Space Marine Implants (DW core 3329-3445): the Oolitic Kidney re-rolls failed
# Toughness tests against poisons and toxins.
SPACE_MARINE_IMPLANTS = _mods(
    "space-marine-implants", ["test_reroll.toxic"], 1, "toxic re-roll",
    omitted=["Ossmodula, Biscopea and the other organs: already in the printed "
             "Unnatural Strength and Toughness"])
# Manipulator Mechadendrite (DH core 23733-23747, RT core 18429-18442): +20 to
# Strength tests made with the arm.
MANIPULATOR_MECHADENDRITE = _mods("manipulator-mechadendrite", ["test.s"], 20, "test modifier")
# Swift Attack printed under Traits (DH core 19519-19521, RT core 13149-13159,
# DW core 13223-13233): two melee attacks as a Full Action.
SWIFT_TRAIT = dict(kind="melee profile", profile={"offsets": [0, 0]}, params=[])
TRANSLATIONS.update({
    **{("wh40krp_trait", b, "Size"): SIZE for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_trait", b, "Dark Sight"): DARK_SIGHT for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_trait", b, "From Beyond"): FROM_BEYOND for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_trait", b, "Flyer"): FLYER for b in [DH, RT, DW, OW, BC]},
    **{("wh40krp_trait", b, "Machine"): MACHINE for b in [DH, RT, DW, BC]},
    **{("wh40krp_trait", b, "Unnatural Senses"): UNNATURAL_SENSES for b in [DH, RT, DW, BC]},
    **{("wh40krp_trait", b, "Amorphous"): AMORPHOUS for b in [DH, RT, DW]},
    **{("wh40krp_trait", b, "Undying"): UNDYING for b in [DH, DW, BC]},
    **{("wh40krp_trait", b, "Swift Attack"): SWIFT_TRAIT for b in [DH, RT, DW]},
    **{("wh40krp_trait", b, "Sonar Sense"): SONAR_SENSE for b in [DH, BC]},
    **{("wh40krp_trait", b, "Manipulator Mechadendrite"): MANIPULATOR_MECHADENDRITE
       for b in [RT, DW]},
    ("wh40krp_trait", RT, "Enormous"): ENORMOUS,
    ("wh40krp_trait", DW, "Tyranid"): TYRANID,
    ("wh40krp_trait", RT, "Altered Physique"): ALTERED_PHYSIQUE,
    ("wh40krp_trait", DW, "Space Marine Implants"): SPACE_MARINE_IMPLANTS,
    # Resistance (Poisons) under Traits (BC core 19494-19507; Somni, Tome of
    # Excess 14543): +10 on tests to resist poison.
    ("wh40krp_trait", BC, "Resistance (Poisons)"): _mods(
        "resistance-poisons", ["test.toxic"], 10, "test modifier"),
})
GAPS.update({
    ("wh40krp_trait", BC, "Resistance (Psychic Powers)"): (
        "needs primitive: psychic powers on 40K cards (a resisted power's opposed "
        "Willpower test takes +10; BC Tome of Blood 10104-10105)"),
    ("wh40krp_trait", BC, "Amphibious"): (
        "no combat effect: underwater breathing only. The engine has no water terrain, drowning or swimming."),
    ("wh40krp_trait", RT, "Amphibious"): (
        "no combat effect: swimming and breathing water only. The engine has no water terrain or Swim Tests. Source: Rogue Trader - The Koronus Bestiary 1282-1288 and 15352-15362."),
    ("wh40krp_trait", BC, "Aortic Rage"): (
        "needs primitive: a per-turn compulsion AI rule. Each turn, once a target within 100m has taken damage (blood spilled; abilities.py tracks bleeding only as a critical row, line 5892), roll a d100 Willpower Test at -10 (test kind e.g. 'aortic_rage'). On a failure the engine must spend the turn moving or charging toward the nearest bleeding foe: no ranged attacks, and Berserk Charge through its own row if it has that talent. This uses the same must-attack-the-nearest-enemy AI hook already named in the Frenzy gaps (translate.py 2349-2351). Source: Black Crusade - Tome of Blood.md 11796-11798."),
    ("wh40krp_trait", DH, "Armour Plating"): (
        "already applied: Do not add a +2 row. The printed armour already sums Machine (4) and plating 2 = 6 (DH core 40917-40919 trait; Combat Servitor 41774-41778 'Carapace ... 6'; Gun Servitor 41922-41927 'None (Head 6, ...)'), and creature_card turns the printed value into armour.points and dr = AP + TB (codex_wh40krp.py 423-434, 600). Separate parser defect, outside this trait row: statblock.body_armour and location_armour treat 'None (Head 6, Arms 6, Body 6, Legs 6)' as 0, so the Gun Servitor's card gets AP 0. They should read the parenthesised per-location values after 'None'. A +2 row would not fix that; it would only double-count for every other plated creature."),
    ("wh40krp_trait", DW, "Armour Plating"): (
        "already applied: The printed Armour already sums the trait: Machine (5) + plating 2 = 'Reinforced structure and armour plate (All 7)' on the Industrial/Mining Servitor (DW core 38841-38848; trait 13471-13473). statblock.body_armour parses that as 7 (tested), and creature_card sets armour.points and dr = AP + TB (codex_wh40krp.py 423-434, 600)."),
    ("wh40krp_trait", RT, "Armour Plating"): (
        "already applied: The RT core has no creature-trait entry for Armour Plating; the Pyrexia block (RT core 41754-41780) prints 'Armour (Machine): All 6' = Machine (4) + plating 2. statblock.field matches 'Armour (Machine):' (its label regex allows up to 40 characters before the colon), body_armour('All 6') = 6, and creature_card sets dr = AP + TB. The trait is already counted."),
    ("wh40krp_trait", BC, "Asphodel Fieldcraft"): (
        "no combat effect: +10 Stealth Tests (Free Action even while observed) and forests/jungles count as open terrain (Black Crusade - Tome of Blood.md 7825-7829). Stealth exists only in noncombat.py, not in the fight engine, and the fight engine has no forest/jungle terrain (grep forest/jungle/stealth in fight code: no hits)."),
    ("wh40krp_trait", DW, "Auger Arrays"): (
        "no combat effect: implanted auspex (Half Action and concentration; Exceptional allows re-rolls on Perception Tests made with its functions, DW core 18848-18855). The fight engine rolls no auspex/Awareness Tests; its concealment is the target's miss chance (abilities.py 6675-6692) that no sensor removes; no stated limb location for the +2 cybernetic TB."),
    ("wh40krp_trait", BC, "Auto-Stabilised"): (
        "needs primitive: a card flag the converter reads to drop full_round from the creature's Heavy and Semi/Full Auto Burst abilities (fire without Brace, may move and fire, no unbraced penalty)."),
    ("wh40krp_trait", DH, "Auto-Stabilised"): (
        "needs primitive: a card flag making Semi/Full Auto Burst and Heavy abilities Half Actions (drop full_round set at codex_wh40krp.py 526-528 / 361-364), no Brace needed."),
    ("wh40krp_trait", DW, "Auto-Stabilised"): (
        "needs primitive: a card flag dropping full_round from burst and Heavy abilities (Half Action, may move and fire, never the -30 unbraced penalty)."),
    ("wh40krp_trait", OW, "Auto-Stabilised"): (
        "needs primitive: a card flag dropping full_round from heavy and burst abilities. creature_card marks every burst full_round (526-528), and no shape can remove it."),
    ("wh40krp_trait", RT, "Auto-Stabilised"): (
        "needs primitive: a card flag dropping full_round from burst and Heavy abilities (Half Action, may move and fire, no move-and-fire penalty, no Brace)."),
    ("wh40krp_trait", BC, "Bellow of Khorne"): (
        "needs primitive: an activated area Fear test (a Full Action, time main), which the initial-only card_traits shapes cannot express. Source: BC Tome of Blood 11792-11795, read again. Every living creature within 100 m (330 ft) in the engine's front arc makes an immediate 40K Fear test, counting the engine as one rank higher than its base rating. A creature that fails is Pinned (the existing 'pinned' mod, released by pin_escape) for 1d5 turns, as well as taking the normal Fear failure (the BC core Shock table, 40852-40866: Fear 1 +0, Fear 2 -10, Fear 3 -20, Fear 4 -30). The engine has no 40K Fear (X) test yet. abilities.py has only test_pass.fear and test_reroll.fear modifiers (4898) and no rating-based test. Checked carriers: Brass Scorpion (Tome of Blood 11981-11983) and Doom Blaster (12042-12044). Neither has a Fear trait: they carry Daemon Engine (7)/(8), which grants Fear immunity, not a rating. So 'one rank higher' reads as Fear (1), a +0 Willpower test. That reading is an assumption to record. Machines and daemons are not living and are unaffected."),
    ("wh40krp_trait", BC, "Bestial"): (
        "needs primitive: flee trigger on injury/fright, d100 WP test +0, failure = flees. No flee state; no 'hurt' shape in card_traits."),
    ("wh40krp_trait", DH, "Bestial"): (
        "needs primitive: flee trigger on injury/fright, d100 WP test +0 (kind 'bestial'), failure = flees. No flee state; card_traits has no 'hurt' shape."),
    ("wh40krp_trait", DW, "Bestial"): (
        "needs primitive: a flee trigger. When injured (time 'hurt') or frightened, a d100 Willpower test (+0, kind 'bestial'); on failure the creature flees (leaves the fight / retreats, no attacks). No flee/rout state exists (grep flee/morale in abilities.py and roster.py: only the voluntary 'withdraw' move mode, roster.py 1600-1719; frightened_source only blocks approach). card_traits has no non-initial shape. 'Unless starving or desperate' defaults to the test applying. Survival is out of combat. Verified DW core 13478-13486."),
    ("wh40krp_trait", OW, "Bestial"): (
        "needs primitive: flee trigger on injury/fright, Challenging (+0) d100 WP test, failure = flees. No flee state; no 'hurt' shape in card_traits."),
    ("wh40krp_trait", RT, "Bestial"): (
        "needs primitive: flee trigger on injury/fright, d100 WP test +0, failure = flees. No flee state; no 'hurt' shape in card_traits."),
    ("wh40krp_trait", DW, "Bionic Locomotion"): (
        "needs primitive: (1) Sprint (already a GAP for DW in translate.py 2320 and _talent line 901: +Agility Bonus metres on a Full Move, a doubled Run for one Round, 1 Fatigue on two consecutive Turns); (2) a per-location Toughness Bonus (+2 TB on the leg hit locations, after Unnatural Toughness; DW core 18748-18750) - the card has per-location armour (abilities.py 1402-1407) but TB is one global figure, and adding 2 to leg AP would let Penetration cut it. Only Exceptional (Good/Superior Quality on the stat block) grants Sprint; Common restores movement only, so the step needs the quality from the Implants line. Omitted (never arises in a fight): +20 to jump/leap Tests. Checked DW core 18738-18759, 18884-18890; stat blocks DW core 38719, Jericho Reach 22363."),
    ("wh40krp_trait", DW, "Bionic Respiratory System"): (
        "needs primitive: a d100 test kind for Toughness Tests against airborne toxins and gas weapons (e.g. test.airborne, +20 at all qualities); the engine's only such test is kind 'toxic' (abilities.py 5704-5719), which every Toxic weapon including blades and needles forces, so test.toxic +20 would over-apply; the engine has no gas/smoke weapon at all (grep gas/airborne/smoke/inhal: no hits). Also per-location TB on Body (general +2 from robust cybernetics, DW core 18748; but Bionic Heart, an internal organ, gives only +1, 18866-18872, so an internal lung's figure is ambiguous) - no per-location TB in the engine. Omitted: life support when armour is breached, scan-proofing. Checked DW core 18891-18901; stat blocks 38720, Jericho Reach 22364."),
    ("wh40krp_trait", BC, "Blind"): (
        "needs primitive: BC core 20783-20785 + 20821-20827 confirmed: auto-fails sight tests and all BS tests, -30 WS and most vision tests, no substitute senses, Blind Fighting reduces WS penalty to -15. 'blinded' is not in MODS (abilities.py 349-420; only critical_mod writes it at 5862-5864), so an initial {op: mod, stat: blinded, value: 1, until: encounter} does not validate. Its existing effects match: no ranged attacks (abilities.py 4364-4368) and -30 melee accuracy (6217-6219). Still needed: -30 on the holder's Parry (WS test) = defense -3, and with a 'blind_fighting' modifier (already in MODS, abilities.py 352, used today only for concealment at 6677) the melee and Parry penalty becomes -15 (accuracy -3, defense -1.5 rounded). Arguable extra: Dodge as a vision-aided test is not covered by the proposal."),
    ("wh40krp_trait", DH, "Blind"): (
        "needs primitive: DH core 40931-40935 confirmed. Register 'blinded' in MODS so a trait rule can grant it for the encounter; the engine already applies no ranged attacks and -30 melee (abilities.py 4364, 6217). Also apply -30 to the holder's Parry: defense -3."),
    ("wh40krp_trait", DW, "Blind"): (
        "needs primitive: DW core 13486-13490 confirmed (header lost in OCR). Register 'blinded' in MODS; existing effects match (abilities.py 4364, 6217); add -30 to Parry (defense -3)."),
    ("wh40krp_trait", RT, "Blind"): (
        "needs primitive: RT core 38888-38892 confirmed. Register 'blinded' in MODS for an encounter-long grant; existing no-ranged and -30 melee already match; add -30 to Parry (defense -3)."),
    ("wh40krp_trait", BC, "Blood for the Blood God"): (
        "needs primitive: BC core 52041-52044 confirmed (Bloodletter; 52567-52570 Juggernaut): no penalties from gore and blood; critical effects involving gore and blood do not apply. Needed: a card flag that makes forty_k_critical skip, on the holder, 'bleeding' (abilities.py 5892, death roll at 5992) and the 'blood in eyes' test_penalty (rending head row 2: -10 WS/BS for 1d10 turns, handled at abilities.py 5883-5890); the rest of each row (Fatigue, Stunned, limbs, death) still applies. The engine has no modifier or immunity tag for this. Note: the slick-blood Agility tests in the critical tables (rending body summaries) fall on other movers and are summary text only, so they need nothing in a one-on-one fight."),
    ("wh40krp_trait", DH, "Blood for the Blood God"): (
        "needs primitive: Creatures Anathema 7891-7894 (Flesh Hound) confirmed, same gore-and-blood text as Black Crusade. Same card flag: forty_k_critical skips 'bleeding' / Blood Loss (abilities.py 5892, 5992) and the blood-in-eyes test_penalty (rending head 2) on the holder; the rest of each row applies."),
    ("wh40krp_trait", RT, "Blood for the Blood God"): (
        "needs primitive: Koronus Bestiary 12965-12968 confirmed (not in RT core): no penalties from physical damage; Blood Loss, falling down due to damage and Weapon Skill penalties do not apply. Needed: a card flag (its own value, wider than the gore-and-blood wording) making forty_k_critical ignore on the holder 'bleeding' (abilities.py 5892), 'prone' (5828-5830), WS parts of 'test_penalty' (5883-5890) and the 'arm_useless' -20 WS (abilities.py 6220-6223). Stunned, Fatigue, lost limbs and death still apply."),
    ("wh40krp_trait", BC, "Brutal Charge"): (
        "needs primitive: 'charge_damage' MODS stat at abilities.py 4779, value 2X; unnumbered X = 3. Verified BC 20832-20834."),
    ("wh40krp_trait", DH, "Brutal Charge"): (
        "needs primitive: 'charge_damage' MODS stat at abilities.py 4779, +6. Verified DH 40936-40938."),
    ("wh40krp_trait", DW, "Brutal Charge"): (
        "needs primitive: a 'charge_damage' MODS stat added to the charge attack's bonus at abilities.py 4779-4780 (today only accuracy +2 + charge_accuracy). Value +6 (3 x2). MODS 'bonus' is unconditional, so it cannot stand in. Horde +1d10 never arises. Verified DW core 13498-13502."),
    ("wh40krp_trait", OW, "Brutal Charge"): (
        "needs primitive: 'charge_damage' MODS stat at abilities.py 4779, value 2X per attack in the charge turn (the engine's charge is the single offsets [0] attack). Unnumbered spelling uses X = 3. Verified OW 17080-17082."),
    ("wh40krp_trait", RT, "Brutal Charge"): (
        "needs primitive: 'charge_damage' MODS stat at abilities.py 4779, +6. Verified RT 38893-38895."),
    ("wh40krp_trait", BC, "Burrower"): (
        "no combat effect: BC core 20835-20845 confirmed: movement through soil/rock/sand at speed X, tunnel usable by one size smaller, 50% collapse per round. No attack, defence or damage; no 'burrow' anywhere in abilities.py, roster.py, terrain.py or FIGHT_ENGINE_REFERENCE.md, and the fight has no diggable ground."),
    ("wh40krp_trait", DH, "Burrower"): (
        "no combat effect: DH core 40939-40948 confirmed; movement through ground and a tunnel only. The engine has no diggable ground."),
    ("wh40krp_trait", DW, "Burrower"): (
        "no combat effect: DW core 13503-13513 confirmed; movement through ground and a tunnel only. Emergence attacks (e.g. Mawloc) are their own named special rules."),
    ("wh40krp_trait", RT, "Burrower"): (
        "no combat effect: RT core 38896-38905 confirmed (creatures at least one size smaller may use the tunnel); movement only."),
    ("wh40krp_trait", DH, "Chameleon"): (
        "no combat effect: Dark Heresy - Creatures Anathema.md 3987-3990 and 4024-4027 (Skin Taker footnote) give only -30 on Awareness Tests to discover the creature. There is no to-hit penalty and no miss chance once it is found. The engine has no visual hide-or-spot step. roster.py has only an auditory Listen against Move Silently check (roster.py 942-978, sensing.listen_dc), and the pair engine's concealment() reads only concealment mods (abilities.py 4217-4219). So neither 'concealment' nor 'invisible' is a faithful translation. The psychic power Chameleon (translate.py 1226) is a different rule."),
    ("wh40krp_trait", DH, "Collar of Khorne"): (
        "needs primitive: confirmed at Creatures Anathema.md 7895-7900. (1) Psychic Powers used against the Flesh Hound have their Threshold raised by 10. The engine's power_roll threshold is a fixed integer inside the power's own effect (abilities.py 1987-1992, checked at 6102), and nothing on the target can modify it. This needs a defender-side card key, e.g. 'psychic_threshold_vs': 10, added to the threshold of any power_roll aimed at this card. (2) and (3) are no extra damage from a force weapon wielder's Psy Rating, and Daemonic is ignored only after the wielder passes a Difficult (-10) Willpower Test. Both need force weapons, which the engine lacks: codex_wh40krp.py 238 marks 'Special' as the force weapon rule, a gap, and abilities.py has no force-weapon code. The psychic-hit bypass of daemonic_toughness (abilities.py 4018-4021) is for psychic hits, not force weapons, and stays unchanged."),
    ("wh40krp_trait", BC, "Crawler"): (
        "needs primitive: rough-terrain immunity (BC core 20846-20851). Needed: a holder mod that makes terrain.cost drop the rough extra and lets the charge check (roster.py 1478) cross 'rough'. The halved move (rounded up) is already in the printed Movement that creature_card (codex_wh40krp.py 582) turns into speed."),
    ("wh40krp_trait", DH, "Crawler"): (
        "needs primitive: rough-terrain immunity (DH core 40949-40952). Today terrain.cost adds the rough extra to every ground move, and roster.py 1478 refuses a charge that crosses 'rough'. Needed: a holder mod that removes both. The halved move is already applied, since creature_card (codex_wh40krp.py 582) reads speed from the printed Movement."),
    ("wh40krp_trait", DW, "Crawler"): (
        "needs primitive: immunity to rough terrain. The book (DW core 13513-13517) gives half the Agility Bonus as base move and no penalty for difficult terrain. The engine has no mod stat for ignoring rough ground: MODS (abilities.py 349-420) has none, terrain.cost (terrain.py 165-175) always adds the extra cost for 'rough' spans on the ground, and roster.py 1476-1479 refuses any charge whose path crosses a 'rough' zone. Needed: a holder mod such as 'ignore_rough' that makes cost() skip the rough extra and lets the charge-path check ignore 'rough' zones. The halved move is already applied: the printed Movement is already halved, and creature_card (codex_wh40krp.py 582) turns it into speed with idioms.speed."),
    ("wh40krp_trait", RT, "Crawler"): (
        "needs primitive: rough-terrain immunity (RT core 38906-38909: half Agility Bonus rounded up, no penalty for difficult terrain). Needed: a holder mod that makes terrain.cost (terrain.py 165-175) drop the rough extra and lets the charge check (roster.py 1478) cross 'rough'. The halved move is already in the printed Movement that creature_card turns into speed."),
    ("wh40krp_trait", DH, "Creature of the Warp"): (
        "no combat effect: the engine never rolls Psychic Phenomena or Perils of the Warp (PHENOMENA gap, translate.py 1100), so the creature already never invokes them. Revisit if Phenomena is built."),
    ("wh40krp_trait", RT, "Creature of the Warp"): (
        "no combat effect: the engine rolls no Psychic Phenomena (PHENOMENA gap, translate.py 1100), so this immunity changes nothing now. Revisit if Phenomena is built."),
    ("wh40krp_trait", DH, "Cryptos Possession"): (
        "needs primitive: possession of the opponent. Source: Dark Heresy - Disciples of the Dark Gods 7869-7899, read again. The Cryptos must touch the target and spend a Full Action. Each round both make opposed Willpower tests (the existing D100_TEST opposed mode), and each side's Degrees of Success add up across rounds. When one side gets 5 ahead: if the Cryptos wins, the target is possessed and leaves the fight under its control, so its side loses a one-on-one fight. If the target wins, the Cryptos is Stunned for 1d10 rounds (existing ffg_stun) and cannot try that target again for 24 hours, which means not again this fight. For the already-possessed Cryptos Ministorum Preacher, the stat block is the possessed profile. Its remaining fight rule needs a card swap: on its first 40K Critical Damage, or a powerful electrical shock, the Cryptos is cast out, leaving the Cryptos Natural Form at 1 Wound. The engine has no card swap on a critical."),
    ("wh40krp_trait", DW, "Cybernetic Senses"): (
        "needs primitive: (1) a resist Test for sense attacks (+20 to Tests to resist blinding flashes or deafening noises, DW core 18902-18917); the engine applies photon_flash/blinded with no resist Test, only an immunity check (abilities.py 4941-4946), so there is no test kind to modify. (2) the Heightened Senses half (+10 per sense) would be test.sight etc. via HEIGHTENED_SENSES (translate.py 427-431), but d100_roll sums only test.<characteristic> and test.<kind> (abilities.py 5655-5660), and the only Perception kind rolled is night_visual_perception, so test.sight never applies; a sight bonus would need to reach night_visual_perception. (3) Only Exceptional (Good/Superior) has any effect; the step needs the quality from the Implants line (both carriers: 'all Superior Quality', DW core 38722-38724, Jericho Reach 22366-22368). Dark Sight / Photo-Visor are separate rows."),
    ("wh40krp_trait", BC, "Daemon Engine"): (
        "needs primitive: . Tome of Blood 11778-11786: Daemon Engine (X) = From Beyond + The Stuff of Nightmares, plus +X TB negated by force, holy and direct-damage psychic powers (BC core has no entry). BC core 21051-21055 From Beyond: immune to Fear, Pinning, Insanity, mind-controlling powers. BC core 21417-21424 Stuff of Nightmares: immune to poison, disease, breathing, bleeding, stunning, AND ignores any critical result other than one that destroys it outright unless caused by a psychic power, force weapon or holy attack. The proposal missed bleeding immunity and the critical-ignore. Needed: one row that both sets card keys {'daemonic_toughness': {'bonus': '$n', 'source': ...}, 'effect_immunities': ['stun','poison','mind_affecting']} and adds initial mods test_pass.fear 1 / test_pass.pinning 1 until encounter (Fearless pattern, translate.py 138-148); shapes (a) and (b) are exclusive. Also: forty_k_critical must skip 'bleeding' (abilities.py 5892) and every non-lethal Critical Effect on this card unless the hit was psychic/force/holy; the critical-table 'stunned' path (abilities.py 5814-5818, apply_ffg_stun direct) must respect effect_immunities 'stun' (ffg_stun at 5690 does, the crit path does not). In practice Tome of Blood Table 3-8 Daemon Engine critical chart replaces the creature table (separate special rule). Printed Total TB already includes +X, so card DR already holds it. Not modelled: force and holy weapons negating X (only psychic hits bypass daemonic_toughness, abilities.py 4017). Out of scope: Insanity, Disease, breathing."),
    ("wh40krp_trait", BC, "Daemonic"): (
        "needs primitive: the +X TB is already applied (statblock.py 346-349 reads the rank; creature_card sets daemonic_toughness, codex_wh40krp.py 645-650), and psychic Focus hits already strip it (abilities.py 4017-4021). Still missing: the bypass by force-weapon profiles, holy attacks and attackers whose card has daemonic_toughness; effect_immunities ['poison', 'disease'] (Toxic checks 'poison'); the psychic benefits for Daemonic psykers (40K psychic primitive)."),
    ("wh40krp_trait", DH, "Daemonic"): (
        "needs primitive: Daemonic toughness in Dark Heresy (core 40954-40959: TB doubled except against force weapons, Psychic Powers, holy attacks or other Daemonic creatures; immune to poison and disease). A bare 'Daemonic' block gets nothing from creature_card today (a 'Daemonic (TB N)' block gets the doubled TB in DR via statblock.total_tb but no daemonic_toughness). Needed: daemonic_toughness {bonus: base TB} in DR; the bypass for force weapons, holy attacks and Daemonic attackers, beyond psychic Focus hits (abilities.py 4017); effect_immunities ['poison', 'disease']."),
    ("wh40krp_trait", DW, "Daemonic"): (
        "needs primitive: Daemonic toughness on Deathwatch cards. creature_card sets daemonic_toughness only for Black Crusade ranks (statblock.py 346-349), and DW blocks print bare 'Daemonic' with no multiplier (Daemon Prince, lines 36190-36210). The amount must come from the block's printed bracketed TB: Daemon Prince T 45 with Unnatural Toughness (x2) derives TB 8 but prints (12), so daemonic_toughness {bonus: printed TB - Unnatural-derived TB} = 4, added to the card's DR (today DR uses the derived 8 unless a Total TB line exists). Then: (2) the bypass extended beyond psychic Focus hits (abilities.py 4017-4021) to force-weapon profiles, holy (sanctified) attacks and attackers whose card has daemonic_toughness; (3) effect_immunities ['poison', 'disease'] (Toxic checks 'poison', abilities.py 5711). Item (3) alone fits the card shape."),
    ("wh40krp_trait", OW, "Daemonic"): (
        "needs primitive: creature_card reads the Daemonic (X) rank only for Black Crusade (statblock.py 346-349), so an Only War 'Daemonic (4)' card (e.g. line 37850) gets no +X TB; a block printing 'Daemonic (TB 6)' (line 38322) gets it in DR via total_tb but no daemonic_toughness record. Needed: daemonic_toughness {bonus: X} in DR; a bypass by force weapons, holy attacks and Daemonic attackers, not only psychic Focus hits (abilities.py 4017); effect_immunities ['poison', 'disease']. The Chapter VII psychic benefits are part of the unbuilt 40K psychic primitive."),
    ("wh40krp_trait", RT, "Daemonic"): (
        "needs primitive: Rogue Trader blocks print 'Daemonic (TB N)' (e.g. line 40452), which statblock.total_tb reads into the card's DR (codex_wh40krp.py 417-420), so the doubled TB is in DR. But no daemonic_toughness is recorded, so even psychic Focus hits do not strip it. Needed: daemonic_toughness {bonus: N - base TB}; a bypass by force weapons, holy attacks and Daemonic attackers (beyond abilities.py 4017); effect_immunities ['poison', 'disease']."),
    ("wh40krp_trait", BC, "Daemonic Presence"): (
        "needs primitive: an enemy aura carried by the bearer: every enemy within R metres (feet(R), moving with the bearer, re-checked when the test is rolled) takes test.wp -P on d100 Willpower tests (pinning, pinning_escape, critical-row WP tests, Fear tests once built); R and P read from the creature's own footnote (BC: 5 m/-5, 10 m/-10, 20 m/-10 plus test.t -10 for the first Great Unclean One, 20 m/-20). No card_traits shape can modify the opponent."),
    ("wh40krp_trait", DH, "Daemonic Presence"): (
        "needs primitive: an aura on the bearer: every other creature within R metres (feet(R), moving with the bearer) takes test.wp -10 on d100 Willpower tests; R from the block (20 m or 25 m; Daemonhost radius = half its Willpower in metres, since the book gives the diameter). The Daemonhost phenomena table is a separate table-resolved rule. Initial rules can only modify the bearer."),
    ("wh40krp_trait", DW, "Daemonic Presence"): (
        "needs primitive: an enemy aura on the bearer: enemies (for the Lord of Change, all other characters) within R metres (feet(R), moving with it) take test.wp -P on d100 Willpower tests; DW values 25 m/-20 (Greater Daemons) and 10 m/-10 (Bloodletter, Pink Horror). The parser must read 'Daemonic Presence (TB 12)' (MotX 10494) as Daemonic (TB 12)."),
    ("wh40krp_trait", RT, "Daemonic Presence"): (
        "needs primitive: an aura on the bearer: every creature within 20 m (feet(20) = 65 ft, moving with the bearer) takes test.wp -10 on d100 Willpower tests; plus a card flag for the RT talents that grant immunity to Daemonic Presence (11828, 12052-12059). Initial rules can only modify the bearer."),
    ("wh40krp_trait", DH, "Dark Pact"): (
        "needs primitive: Invoking the Daemon mid-fight. The card needs Fate Points (Sydom has Touched by the Fates (3); see the Touched by the Fates gap). Then an action spends 1 Fate Point and makes a Willpower Test at -20 (test op, stat wp, modifier -20). On success, the engine summons an unbound Daemonhost card (DH core Daemonhost profile) as an uncontrolled third party for the rest of the encounter. Omitted: Corruption Points, the Mask of Seeming (-30 to divination), and pact-specific boons, which the stat block lists separately. Source: DH core 34228-34272."),
    ("wh40krp_trait", RT, "Dark Pact"): (
        "no combat effect: the summoning rituals cannot be performed during combat encounters (RT core 39999-40003)."),
    ("wh40krp_trait", BC, "Deadly Natural Weapons"): (
        "already applied: printed natural weapon carries no Primitive, so none is set; natural names get power_category 'natural' (codex_wh40krp.py 492-502)."),
    ("wh40krp_trait", OW, "Deadly Natural Weapons"): (
        "already applied: qualities come from the printed line (codex_wh40krp.py 492-497); natural names get power_category 'natural' (500-502). A name the NATURAL_WEAPON regex misses (e.g. 'Huge fist') is a regex issue, not this trait."),
    ("wh40krp_trait", RT, "Deadly Natural Weapons"): (
        "already applied: the printed natural weapons carry no Primitive and creature_card takes qualities from the printed line; NATURAL_WEAPON names ('bite') get power_category 'natural'."),
    ("wh40krp_trait", DW, "Disciplined"): (
        "needs primitive: 40K Hordes, meaning Magnitude as the damage track and Horde breaking. Source: DW core 13540-13545, with the errata. The horde ignores the -10 Willpower penalty to resist breaking below 50% Magnitude, and below 25% it tests at -10 instead of breaking automatically. Carriers in engine_data.json: Stigmartus Infantry and The Undying (Deathwatch: The Achilus Assault). Both are Horde-tagged, print Wounds 15 and no Magnitude, and are fought as single creatures. The engine has no Magnitude or breaking. This matches the existing Storm of Iron GAPS rows (translate.py 2170-2171)."),
    ("wh40krp_trait", DH, "Diseased"): (
        "no combat effect: Dark Heresy - Disciples of The Dark Gods.md lines 12238-12276 (Fydae Strain) set the incubation at 10 minutes to 5 days, so the hour of -30 to all Tests and the death never land inside a fight of a few Rounds. omitted=['50% infection on a damaging bite or wound, 75% on a Critical Wound, 5-30% by contact', 'Hard (-10) Toughness Test to resist', '10 minute to 5 day incubation, then -30 to all Tests for about an hour, then death and rising as a Plague Zombie', 'immunity for Daemonic, From Beyond, Machine (3+), Pure Faith, Rite of Pure Thought and Dark Pact; +20 from Unshakable Faith']. The Plague Zombie carries it as 'Diseased (Fydae Strain)' (line 12554). The Vile Savant's separate 'Diseased††' (lines 12628 and 12643-12646) is a different rule: it gives all of the Savant's attacks the Toxic quality, which does matter in a fight. It belongs on that creature's own weapons, not on this row. The Dark Heresy core has no Diseased trait."),
    ("wh40krp_trait", BC, "Eater of the Dead"): (
        "needs ruling: Does a Kroot start a fight already fed, holding bonus Wounds from a corpse eaten beforehand (Tome of Blood 7814-7823)? The book gives no action cost for eating mid-fight, and the bonus lasts TB hours. If yes, the rule is ready: an initial mod temp_hp = '={5*min(3,tb)}', params ['tb']. That assumes a typical corpse TB of 3, capped at the Kroot's TB, at x5 HP per Wound. temp_hp is an existing stat (abilities.py 385, 2528) and is lost first to damage, as the book says."),
    ("wh40krp_trait", DW, "Eater of the Dead"): (
        "needs ruling: Does a Kroot start a fight already fed (Mark of the Xenos 1783-1810)? Eating has no stated action cost in a fight, and the bonus Wounds last TB hours. If yes: an initial mod temp_hp = '={5*min(3,tb)}', params ['tb'] (the book says the corpse TB is 'typically three'). The doubled natural healing is out of the fight. The +1 Wound per other healing would need a heal-amount modifier primitive."),
    ("wh40krp_trait", OW, "Eater of the Dead"): (
        "needs primitive: a once-per-encounter Full Action heal, which the card_traits shapes (initial, card, natural profile) cannot express. It removes 1d10 Damage, 5d10 HP by the Healer precedent (translate.py 98-103, 1d5 Damage = 5d5), clearing Critical Damage levels first. It needs raw flesh on hand: a corpse in the fight, or a ruling that the Kroot always carries meat."),
    ("wh40krp_trait", BC, "Fear"): (
        "needs primitive: 40K Fear, the same primitive as the Deathwatch row: an opening Willpower test of kind \"fear\" at -10 x (n-1), then Table 8-4: Shock at d100 +10 per Degree of Failure, with Snap Out of It tests. A Black Crusade Heretic player-character opponent (card flag) uses the Heretic column (+10/0/-10/-20, i.e. -10 x (n-2)) and reduces the Shock roll by its Infamy (minimum 1). Only the highest Fear source is tested each Round."),
    ("wh40krp_trait", DH, "Fear"): (
        "needs primitive: 40K Fear, the same primitive as the Deathwatch row: an opening Willpower test of kind \"fear\" at -10 x (n-1) for each opponent (Will save by TEST_SAVE without characteristics), then Table 8-4 at d100 +10 per Degree of Failure, tiers 01-170 as on the Deathwatch row. Dark Heresy's 171+ (line 33229-33233) differs: acute hallucinations for 2d10 Rounds (treat as the 131-140 random-attack behaviour), then -20 to all tests for the encounter. Snap Out of It is a Willpower test each turn. Insanity Points and the 1d10 permanent Willpower damage have no fight effect. No Space Marine exception in this line."),
    ("wh40krp_trait", DW, "Fear"): (
        "needs primitive: 40K Fear imposed on the opponent. Initial rules are self modifiers only (abilities.py 3554-3566), and the only existing fear pieces are the defender-side hooks test_pass.fear / test_reroll.fear (abilities.py 4898) and the 3.5e frighten op (roster.py 2764). Needed: at the fight's opening each opponent takes a Willpower test of kind \"fear\" at -10 x (n-1) (Table 9-6: 0/-10/-20/-30); a card without characteristics uses its Will save (TEST_SAVE). On a failure roll d100 +10 per Degree of Failure on Table 9-7 (lines 28700-28745): 01-20 one Half Action next turn; 21-40 -10 all tests (test.all -10, accuracy -2) until Snapped Out Of It; 41-60 cannot approach, -10 for the encounter; 61-80 no actions until snapped out, then -10; 81-100 flee, or if prevented Half Actions only at -20; 101-120 unconscious 1d5 rounds then -10; 121-130 helpless 1d5 rounds, drops held items, then one Half Action a turn; 131-140 attacks at random until snapped out; 141-160 helpless 1d5+1 rounds then -20; 161-170 catatonic (out of the fight); 171+ Challenging (+0) Toughness test or die, else catatonic. Snap Out of It: a Willpower test on its next turn where the row allows. A Battle-Brother (Space Marine) opponent does not roll: -10 per Degree of Fear on its Willpower tests while facing the creature (lines 28640-28665). Only the highest Fear source counts each round; a Horde counts one degree higher."),
    ("wh40krp_trait", OW, "Fear"): (
        "needs primitive: 40K Fear, the same primitive as the Deathwatch row: an opening Willpower test of kind \"fear\" at -10 x (n-1) (Will save by TEST_SAVE without characteristics), then Table 9-5 at d100 +10 per Degree of Failure with that table's rows (171+ = heart stops: Challenging (+0) Toughness test or die, else catatonic; line 33127), with Snap Out of It (a Willpower test each turn). The Comrade rule (follows its PC, counts as 81-100) applies only when a Comrade fights beside a PC."),
    ("wh40krp_trait", RT, "Fear"): (
        "needs primitive: 40K Fear, the same primitive as the Deathwatch row: an opening Willpower test of kind \"fear\" at -10 x (n-1), then Table 10-4 at d100 +10 per Degree of Failure. Its rows follow Dark Heresy Table 8-4, including 171+ = acute hallucinations 2d10 Rounds then -20 (RT line 32633-32640). Snap Out of It tests each turn. Insanity Points are omitted (no fight effect)."),
    ("wh40krp_trait", DH, "Fearful Aura"): (
        "needs primitive: a 40K Fear rating on a creature (Willpower Fear Test at 0/-10/-20/-30 for Fear 1-4 when a foe first sees it; failure in combat rolls on the DH Shock Table at +10 per Degree of Failure, with per-Turn Willpower snap-out tests). The cast itself can already use the existing Dark Heresy POWER_ROLL op (abilities.py validate_power_roll, ~line 1980: Psy Rating d10 + WPB vs Threshold, Overbleed 'degrees' with 'step' 10), so only the Fear rating is missing: on success Fear 2, +1 per 10 points over the Threshold. Core Threshold is 7 (Dark Heresy - Core Rulebook.pdf.md lines 24869-24887); Solace's Sorcery listing prints (9) (Disciples of The Dark Gods lines 10766-10768). The parenthesised number is the Threshold, never the Fear rating. No Fear-rating key exists in abilities.py, codex_wh40krp.py or FIGHT_ENGINE_REFERENCE.md (frighten is the 3.5e will-save aura). Matches the existing GAPS entry (translate.py lines 1301-1302)."),
    ("wh40krp_trait", DW, "Fieldcraft"): (
        "no combat effect: Concealment, Shadowing and Silent Move tests are not rolled in the engine's fights. Forest or jungle as open terrain is travel movement; the only undergrowth rule is in skill_check.py (Climb/movement checks), not fight movement."),
    ("wh40krp_trait", RT, "Fieldcraft"): (
        "no combat effect: stealth tests are not rolled in fights, and forest movement is travel."),
    ("wh40krp_trait", DW, "Fire Drill"): (
        "needs primitive: Hordes (magnitude damage and Horde attacks), as translate.py HORDES. Fire Drill (Horde) (DW core 13660-13664) gives one extra ranged attack to a Horde only. Its carriers are Troops-type entries that become Hordes: Gun Drones and Tau Fire Warriors (DW core 36686, 36713), Pathfinders when in a Horde (Mark of the Xenos 2993-2996), and drones in The Achilus Assault (5977, 10447). A single creature with the trait gets nothing."),
    ("wh40krp_trait", DH, "Hard Target"): (
        "needs primitive: confirmed at DH Core 18786-18795. Whenever the bearer Charges or Runs, all opponents take -20 BS to hit it with ranged weapons until the start of its next Turn: -4 accuracy, ranged only, against the bearer. The engine has no Run action and no incoming ranged-only modifier (no such stat in MODS; RANGED_VS_BEARER at translate.py 1111). This is the same gap as the talent row at translate.py 2314."),
    ("wh40krp_trait", RT, "Hard Target"): (
        "needs primitive: confirmed at RT Core 12456-12463 (Charge or Run Actions; -20 to BS Tests to hit with a ranged weapon until the start of the Explorer's next Turn), i.e. -4 accuracy on ranged attacks against the bearer. The engine has no Run action and no incoming ranged-only modifier. This is the same gap as translate.py 2317. The Rak'Gol (Koronus Bestiary 9452) carry this talent."),
    ("wh40krp_trait", BC, "Hoverer"): (
        "needs primitive: hover-only flight capped at 2 m (BC core 21061-21065: X replaces the Agility Bonus for Movement). Fly speed = feet(2X) rounded to 5. BC core 53727-53744 prints Movement 6/12/18/36 with Hoverer (6), giving 40 ft, the speed creature_card already sets. It must land unharmed when it stops flying."),
    ("wh40krp_trait", DH, "Hoverer"): (
        "needs primitive: hover-only flight capped at 2 m (about 5 ft) (DH core 41029-41032), since the 'flight' mod allows any height. Fly speed = feet(2X) rounded to 5, the same as the printed Movement. A bare 'Hoverer' uses the card's speed. It must land unharmed when it stops flying."),
    ("wh40krp_trait", DW, "Hoverer"): (
        "needs primitive: hover-only flight capped at 2 m (about 5 ft) above the ground (DW core 13681-13685, 22146-22186). The 'flight' mod (roster.py 1356-1361) has no ceiling, and route(fly=True) (terrain.py 196-205) climbs over obstacle tops. Fly speed = feet(2X) rounded to 5, which equals idioms.speed(2X) and the printed Movement. feet is in the converter's FUNCTIONS (codex_wh40krp.py 1636). terrain.cost already skips rough off the ground. The engine also needs an unharmed landing when it stops flying (check_landing applies a fall). The Python is the flight half, to use only once the cap exists. A bare 'Hoverer' uses the card's speed."),
    ("wh40krp_trait", RT, "Hoverer"): (
        "needs primitive: hover-only flight capped at 2 m above the ground (RT core 38923-38926), since the engine 'flight' mod has no ceiling. Fly speed = feet(2X) rounded to 5, matching the printed Movement. It must land unharmed when it stops flying."),
    ("wh40krp_trait", RT, "Hunting Frenzy"): (
        "needs primitive: confirmed at Koronus Bestiary.md 9452-9457 (Frenzy talent, entered at once as a Free Action) and RT Core 12376-12404 (+10 WS/S/T/WP; -20 BS/Int; attack the nearest enemy in melee; must use All-Out Attack in melee if possible; no Parry, retreat or flight; immune to Fear, Pinning, stunning and Fatigue; lasts the whole combat; no Psychic Techniques). Expressible as initial mods: char.s/char.t/char.wp +10 (these move damage and DR through the bonuses, abilities.py 1052-1070), char.int -20, frenzied_no_parry, test_pass.fear, test_pass.pinning. Missing: (1) melee-only +2 accuracy and ranged-only -4 accuracy. 'accuracy' is global, char.ws/char.bs touch only d100 tests, and Rak'Gol weapons are not natural profiles. (2) A forced All-Out Attack. abilities.py 6811-6816 sets all_out from frenzied_no_parry only when the defender has no dodge, and Rak'Gol have Dodge +10 (9449). (3) Stun immunity, which is a card key (effect_immunities 'stun'), not an initial mod; stun_resist is only a test. Omitted: Fatigue (not in the engine), psychic techniques (Rak'Gol have none), and nearest-enemy targeting (automatic one-on-one). The same open gap as the Frenzy talent rows at translate.py 2349-2351."),
    ("wh40krp_trait", OW, "Hyperactive Nymune Organ"): (
        "no combat effect: once per Round the creature takes one level of Fatigue for one more Reaction (OW Enemies of the Imperium 9391-9395). The hybrid keeps GURPS active defenses, which already allow a defense against every attack (owner ruling 2026-12-19 (a), translate.py REACTION_ONLY), so neither the extra Reaction nor its Fatigue cost ever comes up."),
    ("wh40krp_trait", BC, "Improved Natural Weapons"): (
        "already applied: Black Crusade core 21056-21060 (Deadly Natural Weapons; 41754-41756 'Previously named Improved Natural Weapons'). Black Crusade Primitive (X) is never applied to cards (codex_wh40krp.py 493-496), so these profiles already roll without Primitive. The future Primitive (7) cap must skip creatures with this trait; the no-Parry restriction is the Natural Weapons row's primitive."),
    ("wh40krp_trait", DH, "Improved Natural Weapons"): (
        "already applied: Dark Heresy - Creatures Anathema.md lines 256-259 ('natural weapons no longer count as Primitive'). The card's natural profiles are Primitive only when the printed weapon states it (codex_wh40krp.py 302-309, 497). If the Natural Weapons primitive later forces Primitive on natural profiles, it must skip creatures with this trait."),
    ("wh40krp_trait", DW, "Improved Natural Weapons"): (
        "already applied: creature_card sets primitive only when the printed weapon carries the Primitive quality (_armour_terms, codex_wh40krp.py 302-309, called at 497), and these blocks print none (e.g. DW Termagant 'Claws (1d10+3 R; Pen 3)', Hormagaunt 'Scything Talons (1d10+5 R; Pen 3)'), so the profiles are already non-Primitive. The inherited Natural Weapons restriction (no Parry) is the Natural Weapons row's primitive, which must treat this trait as having Natural Weapons and must not force Primitive on it."),
    ("wh40krp_trait", RT, "Improved Natural Weapons"): (
        "already applied: Rogue Trader - The Koronus Bestiary.md lines 233-237. Printed natural weapons on these blocks carry no Primitive quality and creature_card sets primitive only from the printed quality (codex_wh40krp.py 302-309, 497)."),
    ("wh40krp_trait", DH, "Incorporeal"): (
        "needs primitive: 40K Incorporeal on a card (card key \"incorporeal\": true). (1) A strike against it deals 0 damage unless the attacker is itself incorporeal or Daemonic/a warp creature (card daemonic_toughness or a From Beyond/Daemonic tag), the strike is a psychic power (energy kind \"psychic\" / psychic_bolt), or the profile is a force weapon. (2) Its own strikes deal 0 damage to a target without the key unless the ability is marked as able to affect the material world. Ruling needed: whether the Warp Weapon quality on these creatures' attacks (Sadu'sen, Warp Spectre, Revenant; Alley Reaper's shears have none) counts as the 'suitable special ability'. Omitted: +30 Concealment, silent movement, passing through walls, Gellar fields (no terrain or stealth in a duel). Source: DH core 40964-40982."),
    ("wh40krp_trait", DW, "Incorporeal"): (
        "needs primitive: 40K Incorporeal on a card (card key \"incorporeal\"). Strikes against it deal 0 damage unless they come from an incorporeal or Daemonic/warp attacker, a psychic power (kind \"psychic\") or a force-weapon profile. Its own strikes deal 0 damage to non-incorporeal targets unless the ability is marked material-affecting. Ruling needed: whether the Revenant's Warp Weapon touch (1d10+5 E, Warp Weapon) counts as a 'suitable special ability'. Omitted: concealment, silence, walls, Gellar Field. Source: DW core 13686-13705."),
    ("wh40krp_trait", DW, "Instinctive Behaviour"): (
        "needs primitive: a condition on whether an allied Synapse Creature is present, plus a parenthesised choice (Feed/Lurk/Stalk) passed as text. Shape (a) passes only numbers and characteristics. Source: DW core 13706-13741. Feed without synapse: Fearless (test_pass.fear) plus the Frenzied state, which is still a gap in DW Frenzy. Lurk: an AI flee-unless-cornered policy. Stalk: Stealth +10 has no fight effect, but attacking only when outnumbering the foe needs the same AI hook."),
    ("wh40krp_trait", OW, "Kroot Leap"): (
        "needs primitive: an on-Charge-hit trigger running a free 40K Knock-Down (Only War - Enemies of the Imperium.md 9398-9411; OW core 27727-27741): Opposed Strength d100 Test at +10 (combined with a Charge); attacker wins -> target Prone (needs a Stand Action); attacker wins by 2+ DoS -> may add 1d5-3+SB Damage (x2 scale, Armour+TB apply) and 1 Fatigue; target wins by 2+ DoS -> attacker Prone. The engine's only prone-from-attack is the d20 trip op, and card_traits has no on-charge-hit shape; same gap already recorded for the DW line (translate.py 2181). Omitted: jumping intervening obstacles (open ground)."),
    ("wh40krp_trait", DW, "Kroot Physiology"): (
        "no combat effect: Mark of the Xenos.md 1816-1820 says only that a Kroot in armour of more than 3 AP loses Unnatural Perception and Fieldcraft. The two Kroot stat blocks that carry it (1730, 1771) wear Hide Armour (Body 2) at 1733 and 1774, so the condition never triggers. The traits it would switch off are Perception and stealth or terrain movement (Fieldcraft 1806-1810), which the fight engine does not roll."),
    ("wh40krp_trait", DW, "MIU interface"): (
        "no combat effect: +10 to Tech-Use/Pilot/Drive (Common) and also machine-spirit communication, Logic, Inquiry and Ballistic Skill only when interfaced with MIU systems (Exceptional; DW core 18918-18931). Neither carrier's weapons are MIU-linked (Infernus Pistol/Las-Scalpel/hands, DW core 38725-38729; palm hand flamer and plasma pistol, Jericho Reach 22369-22374), and the engine rolls none of the other Tests."),
    ("wh40krp_trait", DW, "Make It Work"): (
        "already applied: codex_wh40krp.py creature_card 517-522: a stat-block weapon's 'unreliable' quality is not in NO_ENGINE_EFFECT, APPLIED_QUALITIES or CARD_QUALITIES. It is only listed under omitted ('unreliable not applied'), and the weapon is still put on the card. The engine has no jam (no jam/reliability code in abilities.py, fused_round.py or roster.py), so Ork weapons already never jam (Mark of the Xenos 6053-6054). Citation correction: QUALITY_GAPS 183-185 is the armoury compile path (weapon_profile 298 raises Unsupported), not creature_card. If a jam primitive is added, exempt this trait's holders."),
    ("wh40krp_trait", OW, "Make It Work"): (
        "already applied: codex_wh40krp.py creature_card 517-522: Unreliable on a stat-block weapon is only noted under omitted and never applied, and the weapon is kept, so Ork weapons already never jam (OW core 39232-39234). Exempt the holders if jams are added."),
    ("wh40krp_trait", RT, "Make It Work"): (
        "already applied: codex_wh40krp.py creature_card 517-522: Unreliable is never applied (there is no jam primitive), and the weapon is kept, so the trait's effect already holds (Koronus Bestiary 7053-7054). Exempt the holders if jams are added."),
    ("wh40krp_trait", BC, "Mark of Tzeentch"): (
        "needs primitive: psychic powers on 40K cards. Unnatural Willpower (+1) adds 1 to the Willpower Bonus and Psy Rating goes up by 1 (BC core 12862-12866; Gift version 44885-44898, which also makes the bearer a Bound psyker). Both only feed psychic powers, through the wpb and pr parameters of the psychic rows (translate.py 101-112). Cards carry none (codex_wh40krp.py 795), and abilities has no Willpower Bonus mod (CHARACTERISTIC_BONUSES = sb, tb). Bound-psyker Perils also needs the Psychic Phenomena/Perils primitive."),
    ("wh40krp_trait", BC, "Mechanicus Implants"): (
        "needs primitive: only the respirator has a fight rule (+20 to resist airborne toxins and gas weapons). No fight attack rolls a gas/airborne Toughness test: grep of abilities.py and the 40K importers finds no gas kind; exposure_gear.py routes inhaled_gas/airborne_contaminant serve scheduled exposure checks only; 'toxic' (abilities.py 5704-5719) is hit-delivered and the respirator does not cover it. Once a gas attack exists: initial {op: mod, stat: test.gas, value: 20, until: encounter} (test.<kind> validates via TEST_STATS)."),
    ("wh40krp_trait", DH, "Mechanicus Implants"): (
        "needs primitive: respirator +20 vs airborne toxins and gas weapons is the only fight rule; no gas Toughness test exists in the fight engine. Then initial test.gas +20 for the encounter."),
    ("wh40krp_trait", DW, "Mechanicus Implants"): (
        "needs primitive: respirator +20 vs airborne toxins and gas weapons; no gas Toughness test exists in the fight engine (only hit-delivered 'toxic'). Then initial test.gas +20 for the encounter."),
    ("wh40krp_trait", RT, "Mechanicus Implants"): (
        "needs primitive: respirator +20% vs airborne toxins and gas weapons; no fight attack rolls such a test today. Then initial test.gas +20 for the encounter."),
    ("wh40krp_trait", DW, "Might Makes Right"): (
        "no combat effect: Intimidate substitutes for Command Tests among Orks; the engine rolls no Command test in a fight."),
    ("wh40krp_trait", RT, "Might Makes Right"): (
        "no combat effect: a Kaptin uses Intimidate for Command Tests among greenskins; no Command test is rolled in a fight."),
    ("wh40krp_trait", DH, "Mind Scan"): (
        "no combat effect: . Source: DH core 27197-27240, a Touch-range Extended Action power, Threshold 23. Over several rounds of opposed Willpower tests it reads the target's thoughts and memories. It deals no damage and sets no modifier or condition. The carriers' 'Mind Scan (25)' is the power's Threshold in a Sorcery list, which the parser read as a trait."),
    ("wh40krp_trait", RT, "Mind Scan"): (
        "no combat effect: . Source: RT core 19769-19800, a telepathic technique with range 250 m x Psy Rating. It senses the number, location, relative strength and psyker status of minds in range, and opens Mind Probe at 4 Degrees of Success. It gives nothing to damage, accuracy or defense, and sets no condition in a one-on-one fight. It is a psychic technique the parser read as a trait."),
    ("wh40krp_trait", DH, "Mob Rule"): (
        "needs primitive: an ally-count test modifier: +10 on test.fear, test.pinning and test.pinning_escape for each other allied Ork (for Gretchin, each allied Ork) within 10 m (33 ft), recounted when the test is rolled; 0 with no allied Orks. Initial mods are fixed values, so no shape can count allies."),
    ("wh40krp_trait", DW, "Mob Rule"): (
        "needs primitive: ally-count modifier: test.fear, test.pinning and test.pinning_escape +10 per other allied Ork within 10 m (33 ft), counted when tested; Horde immunity needs Hordes. 0 when alone."),
    ("wh40krp_trait", OW, "Mob Rule"): (
        "needs primitive: ally-count modifier: test.fear, test.pinning and test.pinning_escape +10 per other allied creature of the same kind (Orks for Orks, Gretchin for Gretchin) within 10 m (33 ft), counted when tested; 0 when alone."),
    ("wh40krp_trait", RT, "Mob Rule"): (
        "needs primitive: ally-count modifier: test.fear, test.pinning and test.pinning_escape +10 per other allied Ork within 10 m (33 ft), counted when the test is rolled; 0 when the Ork fights alone."),
    ("wh40krp_trait", BC, "Multiple Arms"): (
        "needs primitive: extend two_weapon_pairs so that with Two Weapon Wielder (Melee) and Multiple Arms (X) the best melee/natural weapon gives X//2 additional attacks in the Full Action at the two-weapon penalty. Random X ('1d5', '1d10') rolled at card build. Athletics never arises. Verified BC 21095-21105."),
    ("wh40krp_trait", DH, "Multiple Arms"): (
        "needs primitive: creature_card step setting every melee profile's offsets to at least [0,0], keeping Lightning Attack's [0,0,0]. +10 T taken as printed. Verified DH 41042-41046."),
    ("wh40krp_trait", DW, "Multiple Arms"): (
        "needs primitive: a creature_card melee-attack count step (codex_wh40krp.py 437 melee_offsets): [0,0] without Swift/Lightning, one more than the talent gives otherwise ([0,0,0] Swift, [0,0,0,0] Lightning), on every melee profile. A fixed natural-profile offsets list would be wrong with Swift/Lightning and miss wielded weapons. +10 T taken as already in printed T (engineering call). Climb/Swim never arises. Verified DW core 13753-13760."),
    ("wh40krp_trait", OW, "Multiple Arms"): (
        "needs primitive: extend two_weapon_pairs (codex_wh40krp.py 798) so that, with Two-Weapon Wielder (Melee) and Multiple Arms (X), the creature's best melee/natural weapon may fill the extra attacks: X//2 additional melee attacks in the Full Action at the two-weapon penalty (-20, -10 with Ambidextrous), even with only one weapon profile. Random X ('1d10') rolled at card build. Athletics +10 never arises. Verified OW 17149-17159."),
    ("wh40krp_trait", RT, "Multiple Arms"): (
        "needs primitive: creature_card step setting melee offsets to at least [0,0], keeping Lightning's [0,0,0]. +10 T taken as printed. Verified RT 39075-39079."),
    ("wh40krp_trait", DH, "Mutation"): (
        "needs primitive: Tables 12-3 and 12-4 (DH core 41377-41390, Corpulent at 41519-41522) translated as rows, plus a step at card build that applies the result the block names, or a seeded roll on the table, re-rolling duplicates, when the block says 'any one' or gives a percentage chance. Example: Corpulent is +5 Wounds (+25 HP), Unnatural Toughness (x2) (unnatural_multipliers t=2, which raises TB and so DR) and no Run. The Mutation trait carries no numbers of its own, and its effects depend on the existing hp and TB, so no card, initial or profile row can express it."),
    ("wh40krp_trait", RT, "Mutation"): (
        "needs primitive: Table 14-3 (RT core 39329-39350; the Mutant Outcast block at 39683-39715 misprints it as 'table 14-2') as rows, plus a seeded table roll at card build. The Mutant Outcast rolls once and re-rolls results over 50; duplicates are re-rolled. Each result applies its own changes: characteristic changes, +Wounds at +5 HP each, Unnatural Toughness as unnatural_multipliers t (raising DR through TB), and granted traits such as Fear, Flyer or Phase. No single fixed row expresses it."),
    ("wh40krp_trait", BC, "Natural Weapons"): (
        "needs primitive: (1) No Parry with natural weapons: the converter gate on the Deathwatch row. (2) The Primitive (7) damage die cap (BC 21174-21175; unbuilt, codex_wh40krp.py 493-496). Damage, WS attacks and Power Field immunity are already applied."),
    ("wh40krp_trait", DH, "Natural Weapons"): (
        "needs primitive: no Parry with natural weapons, the same converter gate as the Deathwatch row (skip power_category natural when choosing the parrying weapon; a natural-only creature has no Parry). Also: primitive: true on natural profiles printed without it unless the creature has Improved Natural Weapons (shape (c) would carry this part), and flag the named weapon natural. Damage, WS attacks and Power Field immunity are already applied."),
    ("wh40krp_trait", DW, "Natural Weapons"): (
        "needs primitive: no Parry with natural weapons. creature_card picks the parrying weapon as the first non-Unwieldy melee profile, natural ones included (codex_wh40krp.py 561-578), and card 'defense' = max(dodge, parry); no card key or param lets card_traits recompute it. The gate must skip power_category natural profiles, so a natural-only creature defends with its Dodge. The 1d10+SB WS attack and 'counts as armed' are the printed profile; Power Field immunity is applied (power_category natural, codex_wh40krp.py 500-502). Also: 'always count as Primitive' (DW 13775) - natural profiles printed without the Primitive quality need primitive: true unless the creature has Improved Natural Weapons (this part alone would fit shape (c) {\"primitive\": true}); flag the weapon named in 'Natural Weapon(s) (X)' as natural when the NATURAL_WEAPON regex misses it. Disarm is an actor-side roster option (disarm_profiles) that 40K cards do not set, so no disarm change is needed today."),
    ("wh40krp_trait", OW, "Natural Weapons"): (
        "needs primitive: (1) No Parry with natural weapons: the converter gate on the Deathwatch row. (2) Primitive (7) (OW 17178-17179): each damage die above 7 counts as 7; the engine lacks this die cap (codex_wh40krp.py 493-496 drops Primitive (X) with an omitted note), so natural profiles roll uncapped unless the profile states otherwise. Damage 1d10+SB, WS attacks and Power Field immunity (OW 17175-17177, power_category natural) are already applied. Also flag the named weapon natural."),
    ("wh40krp_trait", RT, "Natural Weapons"): (
        "needs primitive: no Parry with natural weapons, the same converter gate as the Deathwatch row. Also primitive: true on natural profiles printed without it unless the creature has Improved Natural Weapons, and the named-weapon natural flag. Damage and Power Field immunity are already applied."),
    ("wh40krp_trait", DH, "Overwhelming"): (
        "needs primitive: extra melee attacks on distinct targets. With a Standard Attack, the swarm makes floor(current Wounds / 10) extra natural-weapon melee strikes, each against a different foe (none against the first target or each other). Current Wounds = (HP - 20) / 5 on the card. It adds nothing in a one-on-one fight; against several foes the engine needs multi-target melee slots. Source: Dark Heresy - Creatures Anathema 4549-4552."),
    ("wh40krp_trait", DW, "Overwhelming"): (
        "needs primitive: Hordes (Magnitude). While the horde's Magnitude is 20 or more, every melee hit adds +1d10 damage (x2 scale: +2d10), and the bonus is lost below Magnitude 20. The engine has no Horde or Magnitude (HORDES gap, translate.py 826; horde profiles are already gapped at codex_wh40krp.py 1455-1458). Source: DW core 13775-13779."),
    ("wh40krp_trait", RT, "Overwhelming"): (
        "needs primitive: extra melee attacks on distinct targets. With a Standard Attack, the swarm makes floor(current Wounds / 10) extra natural-weapon strikes, each against a foe different from the first target and from each other. It adds nothing one-on-one; against several foes it needs multi-target melee slots. Source: Rogue Trader - The Koronus Bestiary 14462-14466, 14675-14678."),
    ("wh40krp_trait", BC, "Phase"): (
        "needs primitive: the 40K Incorporeal state, switched on or off by a Half Action (BC core 21176-21184; Incorporeal 21067-21081). While it is on, hits deal no damage unless the attacker is a daemon, a warp creature or another incorporeal creature, or the hit is psychic or from a Force weapon. The creature's own attacks deal no damage to non-incorporeal targets, and it gains Hoverer (6). A policy chooses when to switch, for example solid to attack and insubstantial otherwise. The engine has no incorporeal primitive: translate.py's INCORPOREAL gap (line 1441) is the same need, and the 'phase' stat is only a percentage miss chance. The +30 Stealth and passing through barriers have no fight effect."),
    ("wh40krp_trait", OW, "Phase"): (
        "needs primitive: the 40K Incorporeal state, switched on or off by a Half Action (OW core 17180-17196). While on, the creature takes no damage except from daemons, warp creatures, other insubstantial creatures, psychic powers and Force weapons, and it deals none to solid targets. A policy chooses when to switch. The engine's 'phase' stat is only a percentage miss chance. The +30 Stealth and silence have no fight effect. This line's Phase text grants no Hoverer."),
    ("wh40krp_trait", RT, "Phase"): (
        "needs primitive: the 40K Incorporeal state, switched on or off by a Half Action (RT core 39095-39103; Incorporeal 38928-38949, no Hoverer in RT). While on, hits deal no damage unless the attacker is a daemon, a Warp creature or another incorporeal creature, or the hit is psychic or from a force weapon. The creature deals no damage to non-incorporeal targets. A policy chooses when to switch. The 'phase' stat is a percentage miss chance, not immunity. The Concealment and Silent Move parts have no fight effect."),
    ("wh40krp_trait", BC, "Possession"): (
        "needs primitive: a cumulative opposed possession attack. Black Crusade core 21191-21232: Full Action within a few metres (~5 ft); opposed wp test (plus_one Degrees) each round, the net Degrees adding up across rounds (D100_TEST, abilities.py 1875-1912, has one-roll opposed tests only, with alternative not cumulative tiers). At a net 5 for the entity the victim is possessed (fight won by the entity; if the body fights on it gets +10 S and T and 1d10+3 Wounds = 5d10+15 HP on the x5 Wounds scale, idioms.HP_PER_WOUND). At a net 5 for the victim the entity takes 1d10 damage (2d10 on the x2 damage scale) with no DR (BC: 'not reduced by armour or Toughness') and cannot retry this fight. Use test kind 'possession' so the existing Resist Possession row (test_reroll.possession, translate.py 452-456) applies to the victim's roll. CORRECTION: the proposal put the Wounds gain at x2 HP; the HP scale is x5. Omitted: memory recall (Int test), mutation, and survival characteristic damage and Insanity."),
    ("wh40krp_trait", DH, "Possession"): (
        "needs primitive: a cumulative opposed possession attack. Dark Heresy - Core Rulebook.pdf.md 41124-41165: Full Action within ~5 ft; opposed wp test (tens Degrees) each round, the net Degrees adding up. At 5 for the entity the victim is controlled (fight won; body +10 S/T and 1d10 Wounds = 5d10 HP on the x5 Wounds scale). At 5 for the victim the entity takes 1d10 damage (2d10 on the x2 scale; DH does not say armour is ignored, so normal DR) and cannot retry this fight. Test kind 'possession' (Resist Possession, translate.py 452-456). CORRECTION: the Wounds gain is x5 HP, not x2. Omitted: memory recall, mutation, the 2d10 T/WP loss and 1d10 Insanity aftermath."),
    ("wh40krp_trait", DW, "Possession"): (
        "needs primitive: a cumulative opposed possession attack, identical to the DH row. Deathwatch core 13821-13866: Full Action within ~5 ft, opposed wp test (tens Degrees) each round with the net Degrees adding up. At 5 net for the entity the victim is controlled (fight won; +10 S/T, +1d10 Wounds = 5d10 HP on the x5 Wounds scale). At 5 net for the victim the entity takes 1d10 damage (2d10, normal DR) and cannot retry this fight. Test kind 'possession'. CORRECTION: the Wounds gain is x5 HP, not x2. Omitted: memory recall, mutation, aftermath damage and Insanity."),
    ("wh40krp_trait", RT, "Power Through Pain"): (
        "needs primitive: a Pain Token counter. Source is not the RT core (0 hits) but Rogue Trader - The Soul Reaver.md 9365-9399. Each time one or more living creatures (not machines or daemonic) within PerB metres (x3.28 ft, rounded to 5) are killed, Stunned (ffg_stunned), take non-lethal Critical Damage, suffer Blood Loss, or fail a fear or pinning test, the card gains 1 token (at most one per Action or event). At 8 tokens it spends them for +1 fate (the existing 'fate' modifier, MODS line 415, read by fate_left at abilities.py 5618: one Fate re-roll of a failed d100 test, until encounter). Omitted: 1d5 Willpower Damage at session end, the Fate Point vanishing at session end, and the 'otherwise subjected to excruciating pain' GM-timed clause. CORRECTION to the Altered Physique hook (Soul Reaver 13061-13064: regain 1d5 lost Wounds per token): the Wounds-to-HP scale is x5 (idioms.HP_PER_WOUND = 5, as in Seal Wounds, translate.py 1641), not x2, so that is a heal of 5d5 HP per token."),
    ("wh40krp_trait", DH, "Programmed Instinct"): (
        "no combat effect: not in the DH core; defined on each creature's page as a behaviour script. Rechecked: Blood of Martyrs.md 13197-13200 (arco-flagellant: frenzy, must Berserk Charge on first entering combat, then Lightning Attack, attacks only its assigned target), 13289-13294 (choir drone: won't attack unless commanded); The Lathe Worlds.md 7679-7690 (Velox: outside its patrol area it loses Lightning Reflexes and attacks the closest target). These decide whether and whom the creature fights and which of its own listed talents it opens with. In a staged one-on-one fight it already fights its one opponent, and the arco's Frenzy, Berserk Charge and Lightning Attack are its own talent rows. Non-combatant drones, cherubs and skulls should not be staged as combatants. The Velox clause is a scene condition."),
    ("wh40krp_trait", BC, "Psyker"): (
        "no combat effect: BC core 21185-21190 confirmed: 'this Trait has no benefits on its own', it only allows buying Psyniscience, Psy Rating and powers. Psy Rating and each power have their own rows (translate.py PSY_RATING / GRANTS); creature cards cast no powers (codex_wh40krp.py 618, 795 list powers as omitted). Unbound strength only changes casting; Phenomena already logged as a gap."),
    ("wh40krp_trait", DW, "Psyker"): (
        "no combat effect: Deathwatch core has no Psyker trait; Tyranid psykers (Mark of the Xenos) just carry Psy Rating, the pr parameter of each power row. Creature cards cast no powers, so the Tyranid backlash (1d10 Energy ignoring Armour and TB in place of Phenomena/Perils) can only occur while casting, which depends on the already-logged Psychic Phenomena primitive."),
    ("wh40krp_trait", BC, "Quadruped"): (
        "already applied: creature_card speed from the printed Movement line (codex_wh40krp.py, 'move = idioms.speed(s[\"move\"][1])'), which already includes Quadruped's doubling and extra-leg additions."),
    ("wh40krp_trait", DH, "Quadruped"): (
        "already applied: creature_card speed = idioms.speed of the printed Full Move, which the book computes with the multiplied AB."),
    ("wh40krp_trait", DW, "Quadruped"): (
        "already applied: creature_card speed = idioms.speed(s['move'][1]) from the printed Movement, which includes Quadruped."),
    ("wh40krp_trait", OW, "Quadruped"): (
        "already applied: creature_card speed from the printed Movement line, which already includes Quadruped and extra-leg additions."),
    ("wh40krp_trait", RT, "Quadruped"): (
        "already applied: creature_card speed from the printed Movement line, which already includes Quadruped."),
    ("wh40krp_trait", BC, "Regeneration"): (
        "needs primitive: 'start' rule, d100 T test +0, heal 2X (X = 1 unnumbered). Verified BC 21353-21357."),
    ("wh40krp_trait", DH, "Regeneration"): (
        "needs primitive: 'start' rule, d100 T test +0, heal 2 HP (2X when numbered). Verified DH 41178-41181."),
    ("wh40krp_trait", DW, "Regeneration"): (
        "needs primitive: a time 'start' rule {op: test, target: self, stat: t, modifier: 0, kind: 'regeneration', effects: [{op: heal, value: 2X}]}. 'start', op test and op heal exist (abilities.py TIMES 29-49, heal 1513), but card_traits applies only initial rules; roster 'regeneration' (2533-2542) is a flat heal with no Toughness test. Bare spelling X = 1. Verified DW 13875-13879."),
    ("wh40krp_trait", OW, "Regeneration"): (
        "needs primitive: 'start' rule, d100 T test +0, heal 2X. Verified OW 17275-17279."),
    ("wh40krp_trait", RT, "Regeneration"): (
        "needs primitive: 'start' rule, d100 T test +0, heal 2 (2X numbered). Verified RT 39150-39153."),
    ("wh40krp_trait", RT, "Resistance"): (
        "no combat effect: Resistance (Cold, Heat, Radiation) is the only spelling Rogue Trader creatures print under Traits. Carriers: Ork Freebooter (RT core 40331), Kaptin (Koronus Bestiary 7565), Hostile Acquisitions 23231, Navis Primer 17896/17978/18174. It gives +10 on environmental cold, heat and radiation Toughness tests, which the engine never rolls. The engine's fire rules use Agility and Willpower tests, and 'cold'/'fire' in abilities.py are D&D energy kinds, not tests. Talent-listed Resistance (Poisons, Fear) is already applied by codex_wh40krp.card_talents through RESISTANCE_KIND (lines 670, 776)."),
    ("wh40krp_trait", BC, "Runes of the Blood God"): (
        "needs primitive: (1) a rolled damage reduction against psychic damage: each direct psychic damage packet (energy kind \"psychic\", psychic_bolt strikes) is reduced by 1d10 (x2 damage scale = 2d10 HP), rolled per packet. The card \"resistance\" key holds only a flat number. (2) Perils of the Warp: a psyker whose power targets this card rolls on the Perils table at +30 (BC core Table 6-3, p. 211). The engine has no Perils (PHENOMENA gap, translate.py 1100). Faith Powers are exempt. Source: Black Crusade - Tome of Blood 11786-11791."),
    ("wh40krp_trait", DH, "Sense Presence"): (
        "no combat effect: Dark Heresy - Core Rulebook.pdf.md lines 25097-25116 give only a vague sense that living creatures lie within 50 m (Threshold 7; walls over 1 m thick block it; Overbleed +10 m per 5 points). It does not pinpoint anyone, so it gives nothing against the engine's concealment miss chance (abilities.py CONCEALMENT_MOD, ~line 567, and the blind_fighting reroll), and both sides in a fight are already engaged. Matches the existing NO_FIGHT entry (translate.py line 1761)."),
    ("wh40krp_trait", DW, "Shadow in the Warp"): (
        "needs primitive: an opponent aura modifier. Checked against Deathwatch - Core Rulebook.md 13880-13887: a non-Tyranid psyker using a psychic power within (Tyranid's Willpower) metres takes -20 on the test. Engine: initial rules accept only fixed SELF 'mod' effects (abilities.py 3554-3566); no card key pushes a modifier onto the opponent. Needed: e.g. card opponent_mods [{stat: 'test.focus_power', value: -20, within_feet: WP x 3.28 rounded to 5, unless_subtype: 'tyranid'}] applied to each opponent at encounter start (test.focus_power is the kind every translated Focus Power test uses, translate.py 414/462). Correct as proposed."),
    ("wh40krp_trait", BC, "Soporific Musk"): (
        "needs primitive: two mechanics share this name (BC Tome of Excess 8095-8097, 8306-8309, 8732-8735, read again). (1) Fiend of Slaanesh and Keeper of Secrets: Dodge and Parry tests against the bearer's attacks take -10 (Fiend) or -20 (Keeper). On the owner's scale that is -1 or -2 to the target's hybrid 3d6 Dodge/Parry, with no cost to the attacker. No MODS stat, profile key or card key lowers a defender's defense only against one attacker: the reference's defense keys all apply to the card's own defenses. Profile 'deceptive' costs the attacker -4 per step, so it does not fit. A new profile key such as defense_penalty: N, applied when resolve_strike computes the defense target, would cover it. (2) Daemon Engine version (Hemsk Av'Lyd): a trigger when a living opponent tries to engage the bearer in melee. The opponent tests Toughness at -10, and a card listing mind_affecting under effect_immunities is immune. On failure, roll Table 5-1 Hallucinogenic Effects (BC core 22063-22110, entries 1-0, read as a d10) for 1 round plus 1 per Degree of Failure (BC core 22003-22010). 1-2: Stunned (existing ffg_stun). 3-6: the turn is lost (skip). 7: helpless. 8: Frenzy, attacks the closest opponent. 9: everyone counts as Fear 3. 0: hits itself with its own weapon."),
    ("wh40krp_trait", DH, "Soporific Musk"): (
        "needs primitive: . Source: Fiend of Rapture, Dark Heresy - Disciples of the Dark Gods 11372-11383, read again. (1) Ranged attacks against the bearer only take -10 BS (-2 accuracy). This is the same missing primitive translate.py names as RANGED_VS_BEARER (1111, GAPS 558-560). (2) An aura test at the start of each round. Each living opponent within 10 m (35 ft) without sealed breathing gear makes a Challenging (+0) Willpower test. Failure limits it to a Half Action that round (the existing 'half_actions' behaviour, abilities 4361/5865). Failing by 4 or more Degrees means it can only stumble toward the Fiend: 'skip' plus movement toward the bearer. Exempt: a card listing mind_affecting under effect_immunities, one with sealed breathing (sealed_toxin_disease_ht), and creatures without a fleshy body. No initial, card or profile shape can run a per-round area test."),
    ("wh40krp_trait", DW, "Spore Cloud"): (
        "needs primitive: two pieces. (1) A poison aura applied once each Round, e.g. at the start of the bearer's turn. It hits every non-Tyranid opponent in range: Venomthrope 10 m = 35 ft (Mark of the Xenos.md 5719-5724), Hierophant 20 m = 65 ft (Jericho Reach.md 18890-18895). The target makes a d100 Toughness Test or takes 2d10 x2 scale = 4d10 untyped 'toxic' damage. Venomthrope: the test is at -30 and the damage ignores Toughness and Armour, so no DR (Toxic Miasma 5713-5718). Hierophant: an inhaled Toxic attack with no modifier given. The DW core Toxic trait (Core Rulebook 13997-14007) has no stated modifier, so +0, and its damage ignores only Armour Points. So the Hierophant's damage is reduced by Toughness Bonus but not Armour. CORRECTION: the proposal had no DR for both creatures; that is right for the Venomthrope only. Immunities: a card with 'poison' in effect_immunities; for the Hierophant also an airtight foe (sealed_toxin_disease_ht). (2) A penalty on incoming ranged attacks only: -6 accuracy (BS -30) against the Venomthrope, -2 (BS -10) against the Hierophant. The engine has no such stat. MODS (abilities.py 345-420) has only the holder's own 'accuracy', and field_ranged_only belongs to force fields. translate.py 1111 already records this gap as RANGED_VS_BEARER. The engine's toxic (abilities.py 2178-2196) is only a profile key triggered on hit, not an aura. The converter needs per-creature params: range, test modifier, whether TB applies, and the ranged penalty."),
    ("wh40krp_trait", BC, "Stampede"): (
        "needs primitive: a forced stampede state set off by any failed wp test (for example a Fear or Pinning test). Black Crusade core 21391-21400. From then on the creature takes no chosen actions: each turn it makes a full-speed straight charge, and an opponent in its path takes one hit of its natural-weapon profile (or 1d5+SB Impact, scaled x2). It lasts until the danger is escaped or crushed and no longer visible, or 1d10 minutes, whichever is later, which in practice is the rest of the fight. The engine has no flee or forced-move state (only frenzied_no_parry and similar), so this is a new primitive. Omitted: spreading to other stampeders in sight (no allies)."),
    ("wh40krp_trait", DH, "Stampede"): (
        "needs primitive: a forced stampede state on any failed wp test (Dark Heresy - Core Rulebook.pdf.md 41216-41226, same text as BC and DW). Each turn it makes a full-speed straight charge with no chosen actions, and the opponent in its path takes the natural-weapon hit (or 1d5+SB Impact, x2), until the danger is crushed or out of sight, or 1d10 minutes, whichever is later. Omitted: spreading to other creatures in sight."),
    ("wh40krp_trait", DW, "Stampede"): (
        "needs primitive: a forced stampede state on any failed wp test (Deathwatch core 13964-13973, one constant shared with the DH and BC rows): each turn a full-speed straight charge with no chosen actions; the opponent in its path takes the natural-weapon hit (or 1d5+SB Impact, x2); it lasts until the danger is no longer visible or 1d10 minutes, whichever is later. Omitted: spreading to other creatures in sight."),
    ("wh40krp_trait", BC, "Strange Physiology"): (
        "needs primitive: same as DH/RT/DW. Confirmed no BC definition: grep finds only stat blocks (BC core 52426, Tome of Fate 9954); uses the identical DH/RT/DW text."),
    ("wh40krp_trait", DH, "Strange Physiology"): (
        "needs primitive: hp = Wounds x5 without critical_damage, Body-only armour. Verified DH 41227-41230."),
    ("wh40krp_trait", DW, "Strange Physiology"): (
        "needs primitive: with this trait creature_card emits hp = idioms.hp(Wounds) with no critical_damage key (dies at Wounds; the trait's own exception to the 2026-12-19 ruling) and Body-only armour (no 40K location table). Card shape (b) can't delete critical_damage or recompute hp (codex_wh40krp.py 590-596). Verified DW 13975-13978."),
    ("wh40krp_trait", RT, "Strange Physiology"): (
        "needs primitive: hp = Wounds x5 without critical_damage, Body-only armour."),
    ("wh40krp_trait", DW, "Strong Minded"): (
        "needs primitive: one shared test kind on every Willpower test a target makes to resist a mind-affecting psychic power. The DW talent table (Core Rulebook 11732-11734) summarises the rule as re-rolling failed WP Tests to resist Psychic Powers. The full Dark Heresy entry (Core Rulebook.pdf.md 19493-19504) limits it to powers that affect the mind: 'Psychic Powers that have a physical effect, such as Telekinesis, are unaffected'. The kind must therefore go only on mind-affecting resistance tests. CORRECTION to the engine reasoning: Fire Bolt's 'psychic_bolt' test (translate.py 1022-1026, 1326) is the caster's own test to hit, not the target's resistance. The real resistance tests in the rows are Inflict Pain's target-side WP test (translate.py 1367-1368, no kind) and the opposed WP of Chaos Mind (translate.py 1056-1059, opposed with no kind; abilities.py 1969-1977 and 6071-6075 allow an opposed 'kind'). Psychic Crush is opposed by Toughness, a physical effect that Strong Minded does not cover. test_reroll.<kind> already works (abilities.py 5657 and 5671 check names [k, kind], and the opposed roll passes o.get('kind')). test_reroll.wp would wrongly also re-roll Fear and Pinning. After the mind-affecting resistance tests carry kind 'psychic_power' (target-side test kind and opposed.kind), the row is an initial mod: test_reroll.psychic_power = 1, until encounter, group 'strong-minded.test_reroll.psychic_power'."),
    ("wh40krp_trait", BC, "Stuff of Nightmares"): (
        "needs primitive: a critical_damage flag (e.g. lethal_only) under which forty_k_critical applies only a killing row and skips every other row part (stun, fatigue, prone, knockback, dropped weapon, useless limbs, blinding, characteristic loss, armour loss, bleeding/blood_loss, fire, death/wound chances), plus stun/poison/disease immunity, all lifted when the hit came from a psychic power, force weapon or holy attack (an attack-source tag the engine lacks)."),
    ("wh40krp_trait", DH, "Stuff of Nightmares"): (
        "needs primitive: lethal-only Critical Damage (only a killing row applies; blood_loss and critical-row stuns skipped), plus stun/poison/disease immunity, all lifted for psychic-power, force-weapon or holy-attack damage (no attack-source tag exists)."),
    ("wh40krp_trait", DW, "Stuff of Nightmares"): (
        "needs primitive: a critical_damage 'lethal_only' mode in forty_k_critical/critical_effect (only a 'dies' row takes effect; all non-lethal parts ignored), stun and poison immunity including critical-row stuns (apply_ffg_stun has no immunity check), all bypassed by a psychic-power, force-weapon or holy attack source tag."),
    ("wh40krp_trait", OW, "Stuff of Nightmares"): (
        "needs primitive: lethal-only Critical Damage and stun/bleeding/poison immunity, bypassed by damage from a psychic power, force weapon or holy attack (no source tag exists)."),
    ("wh40krp_trait", RT, "Stuff of Nightmares"): (
        "needs primitive: lethal-only Critical Damage plus stun/bleeding/poison immunity, lifted for psychic-power, force-weapon and holy-attack damage (needs an attack-source tag); critical-row stuns bypass effect_immunities today (apply_ffg_stun 6022 has no immunity check)."),
    ("wh40krp_trait", BC, "Sturdy"): (
        "needs primitive: grapple-defence modifier on Turn.grapple_defense, +4 d20 (+20 d100). Takedown never arises."),
    ("wh40krp_trait", DH, "Sturdy"): (
        "needs primitive: grapple-defence modifier on Turn.grapple_defense, +4 d20 (+20 d100); same as Sturdy talent gap translate.py 2276. Verified DH core 41240-41242."),
    ("wh40krp_trait", DW, "Sturdy"): (
        "needs primitive: a grapple-defence modifier stat read by Turn.grapple_defense (abilities.py 5279-5286, which reads only card 'grapple' or bab + Str + ability str). +20 d100 = +4 on the d20 grapple check when resisting. No MODS entry (abilities.py 348-421) feeds it. Takedown half never arises (40K Takedown is a gap). Verified DW core 13980-13982."),
    ("wh40krp_trait", OW, "Sturdy"): (
        "needs primitive: grapple-defence modifier on Turn.grapple_defense, +4 d20 (+20 d100). Takedown never arises."),
    ("wh40krp_trait", RT, "Sturdy"): (
        "needs primitive: grapple-defence modifier on Turn.grapple_defense, +4 d20 (+20 d100). Takedown never arises. Verified RT 39247-39249."),
    ("wh40krp_trait", BC, "Swarm Creature"): (
        "needs primitive: half damage from physical profile strikes. Black Crusade core 21404-21415 (trait 'Swarm'): attacks without Blast, Flame, Spray or Scatter deal half Damage; it cannot be Grappled, Knocked Down or Pinned; its attacks roll a variable Penetration each time they land. The card key half_damage accepts only RESIST_ENERGIES (abilities.py 654, 3697-3699), and profiles have no Blast/Spray/Scatter flag (FIGHT_ENGINE_REFERENCE.md 97). Also needed: immunity to grapple/entangle holds and knockdown. Only the Pinning immunity can be written today (test_pass.pinning, until encounter, same as the Fearless rows). The 'variable Penetration' gives no die and needs an owner ruling. Omitted: pouring through vents, no Jump."),
    ("wh40krp_trait", DH, "Swarm Creature"): (
        "needs primitive: half damage from physical profile strikes. Dark Heresy - Core Rulebook.pdf.md 47324-47328 (Shale Crows: 'Swarm (Flock) Creature' defined on the stat block; the core has no general Swarm trait): weapons without Blast, Spray or Scatter deal only half the rolled Damage; it cannot be grappled, knocked down or pinned. No profile flags exist, and card half_damage covers energy kinds only (abilities.py 3697-3699). Pinning immunity alone is expressible (test_pass.pinning). DH leaves Flame out of the exception list."),
    ("wh40krp_trait", RT, "Swarm Creature"): (
        "needs primitive: half damage from physical profile strikes unless the attacking profile is Blast, Flame or Scatter. Not in the RT core. Rogue Trader - The Koronus Bestiary.md 14686-14696 (Swarm Creature footnote). Card half_damage covers energy kinds only (abilities.py 3697-3699). It cannot be Knocked Down, Grappled or Pinned (Pinning: test_pass.pinning, expressible). The variable Penetration of its own attacks has no die and needs a ruling. Omitted: pouring, no Jump. The Size Wounds (14675-14686) are already in the printed Wounds."),
    ("wh40krp_trait", DW, "Synapse Creature"): (
        "needs primitive: effects on allies (the translator's ALLIES constant, translate.py 1107). Deathwatch core 13954-13963: grants Fearless to all OTHER Tyranids in the encounter and suppresses their Instinctive Behaviour; range WPB x 10 m if needed. Nothing applies to the synapse creature itself, so one-on-one it does nothing; in a few-on-few fight each allied Tyranid within WPB x 10 m (x3.28 ft, rounded to 5) would get the existing Fearless row effects (test_pass.fear and test_pass.pinning, until encounter) and lose its Instinctive Behaviour. Correct as proposed."),
    ("wh40krp_trait", BC, "Touched by the Fates"): (
        "needs primitive: Black Crusade Zealous Hatred (BC core 36248-36262). On a natural 10 on a damage die, when the hit dealt damage past armour and TB, roll 1d5 on the Critical Hit table for type and location, not counted as a Critical Hit. The trait text is at BC core 21426-21430 (checked). The Fate half is ready as card {'fate': '$n'}."),
    ("wh40krp_trait", DH, "Touched by the Fates"): (
        "needs primitive: 40K Righteous Fury, which the hybrid Fury in fused_round.py 873-891 is not. The DH core has no entry. Ascension 21063-21071 defines Touched by the Fates as a Talent, with half the Willpower Bonus (rounding up). Printed numbers appear in Ascension blocks such as 21560 and 21736 ('Touched by the Fates (3)') and 22331 ('(4)'), so card {'fate': '$n'} is right when X is printed. A bare 'Touched by the Fates' has no n: card_traits must fall back to the existing TOUCHED_BY_THE_FATES row (translate.py 2395-2401, half(wpb+1)) and not fail on a missing $n. Burning Fate to survive death is the GM's call."),
    ("wh40krp_trait", DW, "Touched by the Fates"): (
        "needs primitive: 40K Righteous Fury for the NPC (DW core 13991-13996; the Righteous Fury rule is at 25644-25656): a natural 10 on a damage die, then a confirming attack roll, adds a further damage roll, chained on more 10s. The engine has only the hybrid's own Fury (fused_round.py 873-891: all base dice maxed adds one more base die). It already fires for every card, this trait or not, so it is not 40K Righteous Fury. Burning a Fate Point to survive death is left to the GM. The Fate half is ready: card key 'fate' (abilities.py 3106-3108). Correction: the engine spends 'fate' only to re-roll failed d100 tests (fate_left, d100_roll 5671-5676). Fate recovery fires only when the card has an ability with fate_recovery, which this row does not add."),
    ("wh40krp_trait", OW, "Touched by the Fates"): (
        "needs primitive: Only War Righteous Fury (OW core 28156-28172). On a natural 10 on any damage die (a 10 on a d5 counts), when the hit dealt damage past Armour and TB, roll 1d5 on the Critical Hit table for the damage type and location and apply its effects without adding Critical Damage. The effects do not stack. The engine has the tables (abilities.py 1103 critical_table, 5732 forty_k_critical), but nothing triggers this. The Fate half is ready as card {'fate': '$n'} (OW core 17474-17480), which gives d100 re-rolls only."),
    ("wh40krp_trait", RT, "Touched by the Fates"): (
        "needs primitive: 40K Righteous Fury (RT core 27521-27533), which is not the hybrid Fury. The RT core has no entry. Hostile Acquisitions 23250-23259 gives half the Willpower Bonus (rounding up). Printed X appears in Edge of the Abyss 9709 and Stars of Inequity 13666/13749/14089/14595/14668. A bare one appears in The Navis Primer 15566 ('Traits: ... Touched by the Fates.'), so card_traits must fall back to TOUCHED_BY_THE_FATES (translate.py 2395, half(wpb+1)) when no number is printed. Burning Fate to survive death is the GM's call."),
    ("wh40krp_trait", BC, "Toxic"): (
        "needs primitive: a retaliatory toxin. Anyone who deals damage to the holder makes a Toughness test at -10 x X ('plus_one' degrees, kind 'toxic'). On failure it takes 1d10 (2d10 at x2) of the attacking weapon's type, with no armour and no TB. The text sets no melee limit. The 'hurt' window (abilities.py 92, 7023) could carry this as a reaction, but card_traits allows only initial rules, cards and natural profiles. A profile's 'contact' (6933) belongs to the attacker's own strike, not the defender. Needed: a card key such as 'toxic_retaliation': {'per_point_x': -10, 'value': '2d10'}. Bare 'Toxic' means X = 0. This is not the natural-weapon toxin of the other lines."),
    ("wh40krp_trait", DH, "Toxic"): (
        "needs primitive: profile toxic that triggers on every natural-weapon hit, not only damaging ones (abilities.py 6944), and deals 1d10 (2d10 at x2) reduced by TB but not Armour. The engine's toxic energy ignores all DR. Toughness test +0 (per_point 0)."),
    ("wh40krp_trait", DW, "Toxic"): (
        "needs primitive: . The existing profile 'toxic' (abilities.py 2189-2195, 5704-5719, 6944-6949) differs in two ways. (1) It tests only hits that dealt damage. (2) It deals the value as untyped energy with no DR at all, where the trait's poison should still be reduced by TB. Needed: trigger on any natural-weapon hit, and 2d10 (x2) reduced by TB only. The test is Toughness +0 (per_point 0 is valid). The nearest current shape, natural profile {'toxic': {'per_point': 0, 'scale': 2, 'value': '2d10'}}, misses fully soaked hits and ignores TB. Note: a weapon printed with the Toxic quality is already applied separately (codex_wh40krp.py 507-509, per_point -5)."),
    ("wh40krp_trait", RT, "Toxic"): (
        "needs primitive: profile toxic on every natural-weapon hit, dealing 1d10 (2d10 at x2) reduced by TB but not Armour Points. The engine tests only damaging hits, and its toxic energy takes no DR. Toughness +0 (per_point 0)."),
    ("wh40krp_trait", DH, "Trigger Word"): (
        "no combat effect: it switches an arco-flagellant between its passive and active profiles by spoken, voxed or telepathic code word (Blood of Martyrs 13190-13196; Disciples of the Dark Gods 2761-2768). The engine fights the active combat profile, and no fight sends or blocks trigger words."),
    ("wh40krp_trait", BC, "Unnatural Fellowship"): (
        "no combat effect: it raises the Fellowship Bonus and adds Degrees of Success on Fellowship Tests, and no engine fight action or effect tests Fellowship (abilities.py 1071 only lists fel). If a Fellowship-based aura is built later, it should read this bonus."),
    ("wh40krp_trait", DW, "Unnatural Fellowship"): (
        "no combat effect: it multiplies the Fellowship Bonus, which only social tests use, and no engine fight action tests Fellowship."),
    ("wh40krp_trait", DH, "Unnatural Intelligence"): (
        "no combat effect: only the Intelligence Bonus changes. In the fight engine, the only reader of intb is COMBAT_FORMATION (translate.py 1963-1966), and that is wired only for OW and BC. For DH, Combat Formation is an allies-only gap (line 2079). unnatural_multipliers accepts only s and t (abilities.py 3095-3099), and no Intelligence test is rolled in a fight."),
    ("wh40krp_trait", DW, "Unnatural Intelligence"): (
        "no combat effect: Intelligence-based Skill Tests and Opposed Intelligence Tests (Tech-Use, Lore, Logic) are never rolled in a fight. The one intb reader, Combat Formation, is a gap for DW (translate.py 2080), so nothing reads the doubled bonus."),
    ("wh40krp_trait", RT, "Unnatural Intelligence"): (
        "no combat effect: the engine rolls no Intelligence or Opposed Intelligence test in a fight. For RT, Combat Formation is an allies-only gap (translate.py 2079), so nothing on an RT card reads intb."),
    ("wh40krp_trait", BC, "Unnatural Perception"): (
        "needs primitive: statblock.parse 'unnatural' must also read Perception ('+X'), so perb gives Combat Sense (translate.py 1960) the raised bonus. The rule is in BC core 21488-21497. Correction: the Tome of Blood Asphodel Kroot blocks cited (7687, 7765) print 'Unnatural Perception (+2)' but list no Combat Sense (Talents: Counter-Attack, Furious Assault, Lightning Reflexes...), so on those cards nothing changes. The fix matters only for a block that has both. Bonus Degrees on Perception tests have no fight reader."),
    ("wh40krp_trait", DH, "Unnatural Perception"): (
        "needs primitive: statblock.parse 'unnatural' must also read Perception, taking xN, with a bare '(N)' read as xN in this line, so that the Combat Sense initiative (translate.py 1960, '={-min(0,agb-perb)}') uses the multiplied Perception Bonus. The rule is in DH core 41255-41262. That is the only fight effect: d100 Perception tests use the unchanged characteristic."),
    ("wh40krp_trait", DW, "Unnatural Perception"): (
        "needs primitive: statblock.parse reads 'unnatural' only for s, t and ag (codex_wh40krp_lib/statblock.py 332-333), so card_talents' bonus_of('per') (codex_wh40krp.py 685-692) returns the plain tens digit. Add ('per', 'Perception'). Also, statblock.unnatural (statblock.py 76-85) reads a bare '(2)' as '+2', but in the DW, DH and RT lines it means x2. The only fight reader of perb is COMBAT_SENSE '={-min(0,agb-perb)}' (translate.py 1960). Mark of the Xenos 1765-1773: the Kroot Shaper has Combat Sense together with Unnatural Perception (x2). The rule itself is in DW core 14028-14040. d100 Perception tests roll against the characteristic, which the trait does not change."),
    ("wh40krp_trait", OW, "Unnatural Perception"): (
        "needs primitive: statblock.parse 'unnatural' must also read Perception in the '+X' form, which it already parses for S, T and Ag, so card_talents' perb = Per//10 + X for Combat Sense (translate.py 1960). The rule is in OW core 17394-17405. The bonus Degrees of Success (half X) do nothing in a fight: the only Per test kind, night_visual_perception (abilities.py 5659-5660), is pass/fail."),
    ("wh40krp_trait", RT, "Unnatural Perception"): (
        "needs primitive: statblock.parse 'unnatural' (statblock.py 332-333) must also read Perception as xN, with a bare '(N)' meaning xN, so card_talents' perb gives Combat Sense its multiplied bonus. The rule is in RT core 39272-39289. The 1.4 errata adds the multiplier to Degrees of Success on Opposed Characteristic Tests, but no fight runs an opposed Perception test. d100 Perception tests use the unchanged characteristic."),
    ("wh40krp_trait", DH, "Unnatural Speed"): (
        "already applied: DH core 41321-41336 doubles Agility Bonus for movement only (after size); 41256-41302 Unnatural Characteristic does not modify movement. Printed Movement in stat blocks already includes the doubling, and codex_wh40krp.py creature_card line 582 sets speed = idioms.speed(s['move'][1]) from that Movement. Caveat: a block with no Movement line gets the 30 ft default (line 580-581 omitted note) and the trait is then not reflected."),
    ("wh40krp_trait", DW, "Unnatural Speed"): (
        "already applied: DW core 14089-14092 (header lost in OCR, text confirmed): double AB for movement only. Printed Movement already includes it; creature_card reads speed from Movement (codex_wh40krp.py 582)."),
    ("wh40krp_trait", RT, "Unnatural Speed"): (
        "already applied: RT core 39294-39297 confirmed (double AB for movement, after size and other traits). Printed Movement already includes it; creature_card converts Movement to speed (codex_wh40krp.py 582)."),
    ("wh40krp_trait", DH, "Unnatural Willpower"): (
        "no combat effect: . Re-read DH core 41256-41302: Dark Heresy's Unnatural Characteristic only doubles the bonus (x3, x4 per extra selection) and does not modify movement. It has NO opposed-test Degrees-of-Success rule; that rule is Deathwatch core 14062-14082, so the proposed primitive is borrowed from the wrong line. Ascension 14307-14313 is only a GM warning about psykers. In a fight, Willpower Bonus is read only as the caster's wpb in power rows (translate.py 990 power_roll and others; abilities.py reads wpb nowhere for a target), and creature cards cast no powers. Fear and Pinning are Willpower characteristic tests, which the bonus does not change."),
    ("wh40krp_trait", DW, "Unnatural Willpower"): (
        "needs primitive: DW core 14062-14082 confirmed: on a success in an opposed characteristic test, add the multiplier to Degrees of Success; on a tie the side without the trait loses. An opposed Willpower test does reach a fight: psychic power rows test wp opposed by the target's wp (e.g. translate.py 1058-1059 Chaos Mind), so a PC psyker casting on the creature triggers it. Needed: unnatural_multipliers to accept 'wp' (abilities.py 3097 limits it to s, t), statblock.unnatural to read Willpower (statblock.py 332-333 parses only s, t, ag), and the opposed branch of the d100 test (abilities.py 6070-6082) to add N to the holder's degrees on success and give it ties instead of the higher-Bonus tie-break. Out of scope: skill-difficulty step (no WP skill test in a fight). Not reachable: +N Psy Rating (creature cards cast no powers)."),
    ("wh40krp_trait", BC, "Warp Instability"): (
        "needs primitive: warp-instability tracker; WP test, failure deals (1d5 + DoF) x2 HP ignoring DR, banished at the Wounds line. Verified BC 21505-21515."),
    ("wh40krp_trait", DH, "Warp Instability"): (
        "needs primitive: warp-instability tracker; WP test, (1 + DoF) x2 HP, banished at the Wounds line. Verified DH 41337-41346."),
    ("wh40krp_trait", DW, "Warp Instability"): (
        "needs primitive: warp-instability tracker. After being damaged, if the creature deals no damage by the end of its next turn, d100 WP test (+0); failure deals (1 + DoF) x2 HP; at or past Wounds (the critical_damage line) it is banished as slain. No 'dealt damage since' tracking and no non-initial card_traits shape. Insanity never arises. Verified DW 14094-14103."),
    ("wh40krp_trait", RT, "Warp Instability"): (
        "needs primitive: warp-instability tracker; WP test, (1 + DoF) x2 HP, banished at the Wounds line."),
    ("wh40krp_trait", BC, "Warp Shroud"): (
        "needs primitive: rolled extra armour that can be lost. Source: BC Tome of Fate 7726-7732, plus Table 3-3 at 7826-7845, read again. Each strike adds +2d10 Armour Points (x1 scale, rolled per strike) on top of the card's DR. It does not apply against Blessed, Sanctified or Force weapons, or against psychic powers: the same bypass the card's daemonic_toughness uses. It is lost for the rest of the fight on Critical Damage as follows. Crit result 01-03: lost on 1d10 <= 6. 04-06: lost on 1d10 <= 8. 9: lost automatically. 7-8: kept. 10: the engine is destroyed anyway. creature_card DR is fixed (AP + TB). force_field is a single d100 Protection roll, and ap_loss only strips points. None of these can add rolled armour that a critical can remove. Carriers: Aether Ray (7695), Mirrorfiend (7810), Auruntaur (7940)."),
    ("wh40krp_trait", BC, "Warp Weapon"): (
        "needs primitive: profile key ignore_armour 'mundane' on profile strikes. Black Crusade core 21516-21521: natural weapons and attacks ignore physical armour unless psychoactive or warded against the warp; force fields still work; TB is kept. The engine has this only on Focus Power ffg_hit packets (abilities.py 2395-2397 validation, 4003-4006 applied: ap = 0 unless armour.warp_warded). Profile strikes' location_armour (abilities.py 6519-6540) has no such key, and dr_bypass cannot stand in for it because it drops the whole card DR (AP + TB together, dr_parts 4045-4061). Once added: kind 'natural profile' with profile {'ignore_armour': 'mundane'} (the trait covers all the creature's attacks, so its other weapon profiles too). Matches translate.py WARP_WEAPON (1445) and codex_wh40krp.py 196."),
    ("wh40krp_trait", DH, "Warp Weapon"): (
        "needs primitive: profile key ignore_armour 'mundane' on profile strikes (today only on Focus Power ffg_hit, abilities.py 4003-4006). Dark Heresy - Core Rulebook.pdf.md 41347-41353: ignores physical armour unless psychoactive or Holy; force fields work. Target Armour Points count as 0 unless armour.warp_warded is true; the TB part of DR and force fields still apply. Then kind 'natural profile' with profile {'ignore_armour': 'mundane'}. Same text as DW/RT."),
    ("wh40krp_trait", DW, "Warp Weapon"): (
        "needs primitive: profile key ignore_armour 'mundane' on profile strikes (today only on Focus Power ffg_hit, abilities.py 4003-4006). Deathwatch core 14104-14110: ignores physical armour unless psychoactive or Holy; force fields work. Then kind 'natural profile' with profile {'ignore_armour': 'mundane'}. Power Field immunity is already met for natural weapons (abilities.py 5500 skips natural/unarmed). Omitted: Blood Loss on Space Marines (no Blood Loss in the engine)."),
    ("wh40krp_trait", RT, "Warp Weapon"): (
        "needs primitive: profile key ignore_armour 'mundane' on profile strikes (today only on Focus Power ffg_hit, abilities.py 4003-4006). Rogue Trader core (1.4 errata) 39308-39314: same text as DH/DW. Then kind 'natural profile' with profile {'ignore_armour': 'mundane'}."),
    ("wh40krp_trait", DH, "Weaken Veil"): (
        "needs primitive: a sustained 30 m area that adds +2 to the Power Rolls of every psyker inside it (both sides) and makes Psychic Phenomena happen on any 8, 9 or 10; Overbleed +10 m per 5 points. Psychic Phenomena and Perils of the Warp have no primitive yet (translate.py PHENOMENA, line 1100). The cast can use the existing POWER_ROLL op. Core Threshold is 9 (Dark Heresy - Core Rulebook.pdf.md lines 25299-25316); Solace's sorcery listing is (11) (Disciples of The Dark Gods line 10768). Matches the existing GAPS entry (translate.py lines 1911-1912)."),
    ("wh40krp_trait", RT, "Wraithsight"): (
        "needs primitive: confirmed at Koronus Bestiary.md 5808-5820. While no friendly Eldar psyker is in line of sight, which is every Round in a one-on-one fight, the creature makes a Challenging (+0) Perception Test each Round. On a failure it drifts at its normal Move in a random direction and takes no other actions until the next Round (mod 'skip' until end of turn; the drift has no effect in the pair engine). A pass lets it act normally that Round and it tests again next Round. card_traits accepts only 'initial' rules, while a per-turn test needs time 'start' (FIGHT_ENGINE_REFERENCE.md 41 shows start rules exist). The existing retest stops after the first pass, but the book tests every Round."),
})


def verdict(family, book, name):
    for (fam, prefix, n), gap in GAPS.items():
        if fam == family and fold(book).startswith(fold(prefix)) and fold(name) == fold(n):
            return gap
    return None


# Gap classifier: first matching pattern names the missing mechanic.
TALENT_GAPS = [
    (r"Weapon Training|Weapon Expert|Weapon Mastery|Weapon Expertise|\bTraining\b",
     "no engine effect: weapon proficiency (the engine has no untrained-weapon penalty)"),
    (r"Psy Rating|Psychic (Power|Technique|Discipline)|Minor Arcana|Major Arcana|Navigator Power",
     "no engine effect alone: grants psychic powers or Psy Rating (powers are separate rows)"),
    (r"Fate Point|Infamy", "needs primitive: Fate or Infamy points"),
    (r"\bHordes?\b|Magnitude", "needs primitive: Hordes (magnitude damage)"),
    (r"Called Shot|Hit Location|\blocation\b",
     "needs primitive: called shots (choosing the hit location; random locations exist)"),
    (r"Critical", "needs primitive: 40K critical damage"),
    (r"Charg", "needs primitive: charge action"),
    (r"Initiative|Surprise", "needs primitive: initiative modifier"),
    (r"\bFear\b|Pinning|Insanity|Corruption|Malignanc|Frenz", "needs primitive: fear, pinning, frenzy, insanity or corruption"),
    (r"Parry|Dodge|Reaction", "needs primitive: 40K reaction economy (extra or modified Parry and Dodge)"),
    (r"Degrees? of Success", "needs primitive: degrees-of-success riders"),
    (r"Fatigue", "needs primitive: fatigue levels"),
    (r"\bPen(etration)?\b", "needs converter: situational Penetration change (profile pen exists; "
     "All Out Attack, vehicle targets and once-per-combat rounds are not modelled)"),
    (r"\bWounds?\b|Damage", "needs primitive: wound or damage rule outside the attack profile"),
    (r"Toughness Bonus|Armour", "needs primitive: armour or Toughness Bonus modifier"),
    (r"Fellowship|Fel Tests?|Interaction|Intimidate|Charm|Command|Inquiry|Lore|Tech-Use|Medicae|Logic",
     "no combat effect: social, knowledge or technical test"),
    (r"\bTests?\b|\bSkill\b|bonus", "no combat effect: skill or characteristic test modifier"),
]
PSYCHIC_GAPS = [
    (r"Overbleed: (For|Every|Each)", "needs primitive: overbleed (effects scaled by the Power Roll margin)"),
    (r"\bPen(etration)?\s*(of\s*|:\s*|value\s*)?(equal|[1-9]|\d+\s*x)",
     "needs converter: power with Penetration awaiting hand translation (profile pen exists; "
     "sustained, multi-hit and area powers do not fit one rule)"),
    (r"Degrees? of (Success|Failure)", "needs primitive: degrees-of-success riders"),
    (r"\bHordes?\b|Magnitude", "needs primitive: Hordes (magnitude damage)"),
    (r"Stun", "needs primitive: 40K stun with Toughness test and duration"),
    (r"\ballies\b|\bcomrades\b|friend", "needs primitive: effects on allies"),
    (r"radius|area|everything within|all (creatures|those|targets)", "needs primitive: area effect with 40K riders"),
    (r"Shocking|Toxic|Concussive|Flame|Felling|Tearing|Warp Weapon", "needs primitive: 40K weapon quality on a power"),
    (r"Unnatural (Toughness|Strength|Agility|Weapon|Ballistic)", "needs primitive: Unnatural characteristic change"),
    (r"Fear|Pinning|Insanity|Corruption", "needs primitive: fear, pinning, insanity or corruption"),
    (r"Damage|damage", "needs primitive: damage outside a single-target energy packet"),
    (r"Navigator|Warp travel|Gellar|Astropath|astro-telepath", "no combat effect: Navigator or astropathic power"),
    (r"Test|bonus|penalty", "no combat effect: test modifier, sensing or utility"),
]


def fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def translation(family, book, name):
    for (fam, prefix, n), entry in TRANSLATIONS.items():
        if fam == family and fold(book).startswith(fold(prefix)) and fold(name) == fold(n):
            return entry
    return None


def classify(family, name, text):
    table = TALENT_GAPS if family == "wh40krp_talent" else PSYCHIC_GAPS
    probe = name + " " + text
    for pattern, reason in table:
        if re.search(pattern, probe, re.I):
            return reason
    return "no combat effect in the engine vocabulary"


def build(rows, digest):
    out = {}
    for r in rows:
        if r["fam"] not in ("wh40krp_talent", "wh40krp_psychic") or not r.get("full"):
            continue
        key = f"{r['fam']}|{r['book']}|{r['name']}"
        entry = translation(r["fam"], r["book"], r["name"])
        if entry:
            out[key] = dict(sha256=digest(r["full"]), **entry)
        else:
            out[key] = dict(sha256=digest(r["full"]),
                            gap=verdict(r["fam"], r["book"], r["name"])
                            or classify(r["fam"], r["name"], " ".join(r["full"].split())))
    # Traits have no Codex entries: their rows come from the tables alone,
    # keyed by the core book whose Traits chapter (or supplement) the row
    # cites, with the sha256 of the row itself.
    for table, field in ((TRANSLATIONS, None), (GAPS, "gap")):
        for (fam, book, name), entry in table.items():
            if fam != "wh40krp_trait":
                continue
            row = dict(entry) if field is None else {field: entry}
            out[f"{fam}|{book}|{name}"] = dict(
                sha256=digest(json.dumps(row, sort_keys=True)), **row)
    return dict(sorted(out.items()))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    from scripts import rule_sources
    from scripts.importers import codex_wh40krp as c
    table = build(rule_sources.exported(argv[0]), c.digest)
    c.RULES.write_text(json.dumps(table, indent=1, ensure_ascii=False) + "\n", encoding="utf8")
    print(f"{sum('rule' in v for v in table.values())} translated, "
          f"{sum('gap' in v for v in table.values())} gaps")


if __name__ == "__main__":
    main()
