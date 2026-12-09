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
