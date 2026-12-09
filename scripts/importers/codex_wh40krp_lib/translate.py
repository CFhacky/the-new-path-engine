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
                            gap=classify(r["fam"], r["name"], " ".join(r["full"].split())))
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
