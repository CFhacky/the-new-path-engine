"""Hand translations of GURPS 3e spell and magic-item prose into engine rules.

Each entry below was written by reading the row's full text in the owner's
Codex export (never committed). Only what the text states is translated; a
mechanic the effect vocabulary (scripts/abilities.py) lacks is recorded as a
gap instead of approximated. ``build_rules`` turns these into the committed
table data/codex_gurps3e/rules.json, keyed "<family>|<book>|<name>" with the
sha256 of the row's full text as the receipt.

Spell rules follow scripts/importers/gcs_gurps.compile_spell: a 3d6
``native_check`` against the spell skill (param ``skill``) whose success fires
the effect, paying ``energy`` as fatigue. The d20 accuracy of an attack is the
caller's (param ``attack``), as with every GURPS conversion here: no GURPS to
d20 skill conversion is approved (migration/GM_RULINGS_REQUIRED.md).

Spell table fields:
  kind      "touch" (melee), "jet" (ranged, range = dice in hexes),
            "missile" (ranged, fixed max range), "buff" (self modifier)
  energy    (min, max) energy the caster may spend
  per       (dice, adds) of damage per point of energy
  dtype     engine damage kind or None (physical)
  max_yards fixed maximum range (missiles)
  mods      [(stat, value)] for buffs
  cost      fixed energy for buffs and resisted spells
  resist    resisting attribute of a "resisted" spell (abilities.RESIST)
  effects   [(stat, value)] modifiers a resisted spell puts on the subject;
            with ``energy``, the value is per point of energy spent
  seconds   casting time of two or more seconds: the rule's ``seconds``
            (abilities.validate_seconds, one main action of Concentrate per
            second, the roll at the end of the last)
  hexes_per jet range in hexes per point of energy (default: the dice per
            point, "range equal to the number of dice")
  damage    (dice, adds, engine kind) per point of energy a resisted spell
            deals as an ``energy`` packet when it overcomes the subject
  omitted   what the text states that the rule leaves out

An "area" spell (kind "area") is a persistent ``area`` (scripts/abilities.py)
cast on the subject's hex: ``rings`` rings of hexes cost the base cost times
the rings (GURPS Basic Set 3e revised p. 149, The Area of Effect), at least
``min_cost``; ``intensity`` scales base cost and damage where the text
offers it ("for double base cost ... 2d-2"). A creature in ring k stands
3k feet from the centre, so the area's radius is 3(rings-1) feet (1 foot for
a single hex). Damage that "armor protects in the usual fashion" is a
``physical`` packet (DR applies). One engine turn is one second, so a
duration of one minute is 60 rounds.

Durations: one engine turn is one GURPS second (multi-second casting,
abilities.validate_seconds), so a spec's ``turns`` is its duration in
seconds: 10 for "10 seconds", 60 for "1 minute". A buff or resisted spell
with ``turns`` holds its modifiers that many of the holder's turns (until
"end"); without it, for the encounter (the older translations above).

A "blocking" spell (Basic Set 3e revised p. 149) is a ``before`` rule: the
spell roll, made as the attack is about to land, cancels it on a success
(abilities.blocking_cancel). ``cost`` is its energy; ``trigger`` "ranged"
answers missiles only (ranged_trigger), "melee" parries only (melee_trigger).

An area spell may put ``mods`` [(stat, value)] on each creature in it in
place of damage; ``tiers`` lists the damage per level where a higher level
is not the base damage multiplied ("for double base cost ... 1d").

A "resisted" spell is a ``quick_contest`` (scripts/abilities.py) of the spell
skill against the subject's attribute, by the Resisted Spells rule of GURPS
Basic Set 3e (revised) p. 150-151: the caster's roll, a critical success
working outright, then the subject's resistance roll, which resists when made
by at least the caster's margin. The rule has no range penalty: a regular
spell is at -1 per hex to a subject the caster cannot touch (p. 149), which
the caller folds into ``skill``, as with weapon Accuracy.
"""

import re

# Gap tags for rows the engine's d20 modifiers do not cover. The ability-score
# modifier (abilities.ABILITIES, D35E modDiffs) moves d20 values derived from
# a card's D&D scores, and the skill modifier names D35E skills
# (skill_check.SKILL_NAMES); GURPS attributes and skills derive other values
# (thrust and swing damage, hit points, Basic Speed, skill levels), native
# checks read no modifier, and no GURPS-to-d20 attribute or skill conversion
# is approved (migration/GM_RULINGS_REQUIRED.md).
def attribute_gap(names):
    return ("needs primitive: GURPS attribute modifier (" + names
            + "; no approved conversion to the d20 ability-score modifier)")


SKILL_GAP = ("needs primitive: GURPS skill modifier (the d20 skill modifier names D35E skills; "
             "GURPS native checks read no modifier)")
# Area-class spells: the area is bought per hex of radius and lasts GURPS
# seconds or minutes; the persistent-area primitive ticks once per engine
# turn, and there is no GURPS second to engine turn mapping.
AREA_GAP = ("needs primitive: GURPS Area spell (radius bought per hex; no GURPS second to engine "
            "turn mapping for its duration)")

SPELLS = {
    # Grimoire (3e). Touch spells: "Caster must touch the subject"; damage
    # per point of energy, cost 1 to 3, no casting time (1 second).
    "Shocking Touch": dict(kind="touch", energy=(1, 3), per=(1, 0), dtype="electricity",
                           omitted=["metal conductors extend the touch",
                                    "armor protects as for electrical damage"]),
    "Burning Touch": dict(kind="touch", energy=(1, 3), per=(1, 0), dtype="fire",
                          omitted=["armor, Toughness and insulators protect normally"]),
    # Jets: "Range is equal to the number of dice"; dodged or blocked, not
    # parried (a ranged profile allows Dodge only); 1 second duration.
    "Steam Jet": dict(kind="jet", energy=(1, 3), per=(1, -1), dtype=None,
                      omitted=["knockback", "blinding on a face hit (no hit locations)",
                               "maintained for further seconds at the same cost",
                               "scalding damage carries no engine damage kind"]),
    "Acid Jet": dict(kind="jet", energy=(1, 3), per=(1, -1), dtype="acid",
                     omitted=["knockback", "blinding on a face hit (no hit locations)",
                              "maintained for further seconds at the same cost"]),
    # Missiles: thrown with Spell Throwing; 1 to 3 seconds to cast is charged
    # and thrown in one main action (as gcs_gurps does for 4e missiles).
    "Acid Ball": dict(kind="missile", energy=(1, 3), per=(1, 0), dtype="acid", max_yards=50,
                      omitted=["half damage beyond 25 yards", "GURPS Acc +1",
                               "missile charged and thrown in one main action"]),
    "Sunbolt": dict(kind="missile", energy=(1, 3), per=(1, -1), dtype=None, max_yards=150,
                    omitted=["impaling wounding modifier", "half damage beyond 75 yards",
                             "GURPS Acc +2", "blinding and double damage on face or eye hits",
                             "mirror reflection", "double damage to vampires and shadow creatures",
                             "missile charged and thrown in one main action"]),
    # "The subject gains the benefit of the Combat Reflexes advantage": +1 to
    # every active defense (the hybrid ``defense`` modifier, as gcs_gurps maps
    # Combat Reflexes). Cost 5; 1 minute, the whole fight.
    # GURPS Magic (3e) missiles: "Time to cast: 1 to 3 seconds" (charged).
    "Fireball": dict(kind="missile", energy=(1, 3), per=(1, 0), dtype="fire", max_yards=50,
                     omitted=["half damage beyond 25 yards", "GURPS Acc +1", "ignites flammables",
                              "missile charged and thrown in one main action"]),
    "Lightning": dict(kind="missile", energy=(1, 3), per=(1, -1), dtype="electricity",
                      max_yards=100,
                      omitted=["metal armor counts as PD 0, DR 1", "half damage beyond 50 yards",
                               "GURPS Acc +3", "missile charged and thrown in one main action"]),
    "Stone Missile": dict(kind="missile", energy=(1, 3), per=(1, 1), dtype=None, max_yards=80,
                          omitted=["half damage beyond 40 yards", "GURPS Acc +2",
                                   "missile charged and thrown in one main action"]),
    "Ice Sphere": dict(kind="missile", energy=(1, 3), per=(1, 0), dtype=None, max_yards=80,
                       omitted=["double damage to creatures of fire", "half damage beyond 40 yards",
                                "GURPS Acc +2", "missile charged and thrown in one main action"]),
    "Ice Dagger": dict(kind="missile", energy=(1, 3), per=(1, -1), dtype=None, max_yards=60,
                       omitted=["impaling wounding modifier", "half damage beyond 30 yards",
                                "GURPS Acc +3", "missile charged and thrown in one main action"]),
    # "Treat it as a hand weapon"; range in hexes equals the dice; dodged or
    # blocked, not parried.
    "Flame Jet": dict(kind="jet", energy=(1, 3), per=(1, 0), dtype="fire",
                      omitted=["second jet as an off-hand weapon",
                               "maintained for further seconds at the same cost"]),
    # Healing: "the same amount is restored" (Minor), "twice the amount spent"
    # (Major). Cast here on the caster.
    "Minor Healing": dict(kind="heal", energy=(1, 3), per=1,
                          omitted=["cast on another by touch", "-3 per repeat on a subject per day"]),
    "Major Healing": dict(kind="heal", energy=(1, 4), per=2,
                          omitted=["cast on another by touch", "-3 per repeat on a subject per day"]),
    # "Adds to the passive defense": PD adds to every active defense. "Cost:
    # Twice the PD given, up to a maximum PD bonus of 5". Param ``level`` is
    # the PD bonus.
    "Shield": dict(kind="level_buff", stat="defense", levels=(1, 5), cost_per_level=2,
                   omitted=["1 minute duration taken as the whole encounter",
                            "half cost to maintain"]),
    # Armor: adds to the subject's DR as armor DR does. "Cost: Twice the DR
    # given", up to a DR bonus of 5: param ``level`` is the DR bonus, a
    # ``dr`` modifier (abilities DR_MOD) for the encounter, like Shield.
    "Armor": dict(kind="level_buff", stat="dr", levels=(1, 5), cost_per_level=2,
                  omitted=["1 minute duration taken as the whole encounter",
                           "half cost to maintain"]),
    "Reflexes": dict(kind="buff", cost=5, mods=[("defense", 1)],
                     omitted=["Combat Reflexes initiative, Fright Check and fast-draw bonuses",
                              "1 minute duration taken as the whole encounter"]),
    # Grimoire (3e) p. 19: pain leaves the subject helpless; 1 minute,
    # cost 8, cannot be maintained, no casting time (1 second). Helpless: the
    # subject loses its turns and its active defenses (the ``skip`` modifier).
    "Agonize": dict(kind="resisted", resist="ht", cost=8, effects=[("skip", 1)],
                    omitted=["1 minute duration taken as the whole encounter",
                             "skill -1 per hex to a subject the caster cannot touch (fold into skill)",
                             "the subject's Magic Resistance and Strong or Weak Will",
                             "critical failure (backfire)"]),
    # Magic (3e) p. 28: Move and Dodge each drop 1 per energy point spent;
    # cost 1 to 4; 1 minute. Dodge is the hybrid
    # ``dodge`` modifier; the engine has no Move modifier.
    # Magic and Grimoire (3e): breath spells. "Similar to" the jet named, each point of
    # energy buying the dice stated; rolls to hit against DX-2 or Magic Breath
    # (the caller's ``attack``); 2 seconds to cast; cost 1 to 4, cannot be
    # maintained. Range: the jet's, equal to the number of dice.
    "Breathe Fire": dict(kind="jet", seconds=2, energy=(1, 4), per=(1, 1), dtype="fire",
                         omitted=["the caster must face the target (no facing in the engine)",
                                  "cast without hand gestures"]),
    "Breathe Steam": dict(kind="jet", seconds=2, energy=(1, 4), per=(1, 0), dtype=None,
                          omitted=["the caster must face the target (no facing in the engine)",
                                   "cast without hand gestures",
                                   "scalding damage carries no engine damage kind",
                                   "knockback (Steam Jet, as Snow Jet)",
                                   "blinding on a face hit (no hit locations)"]),
    "Spit Acid": dict(kind="jet", seconds=2, energy=(1, 4), per=(1, 0), dtype="acid",
                      omitted=["the caster must face the target (no facing in the engine)",
                               "cast without hand gestures",
                               "knockback (Acid Jet, as Snow Jet)",
                               "blinding on a face hit (no hit locations)"]),
    # 1d per point of energy, 2 hexes of range per point; electricity.
    "Lightning Stare": dict(kind="jet", seconds=2, energy=(1, 4), per=(1, 0),
                            dtype="electricity", hexes_per=2,
                            omitted=["the caster must face the target with both eyes (no facing)",
                                     "cast without hand gestures"]),
    # Magic (3e): resisted by HT; 1 energy per die of damage, up to 3; 3
    # seconds; armor does not protect (a cold packet ignores DR).
    "Frostbite": dict(kind="resisted", resist="ht", seconds=3, energy=(1, 3),
                      damage=(1, 0, "cold"), effects=[],
                      omitted=["damage limited to the part touched when cast by Mage's Touch",
                               "skill -1 per hex to a subject the caster cannot touch (fold into skill)",
                               "the subject's Magic Resistance and Strong or Weak Will",
                               "critical failure (backfire)"]),
    # Magic (3e) Sickness: resisted by HT; the subject may run but do nothing
    # else (the ``forgo_turn`` modifier: no actions, defenses kept); 1 minute;
    # cost 3; 4 seconds to cast.
    "Sickness": dict(kind="resisted", resist="ht", seconds=4, cost=3, effects=[("forgo_turn", 1)],
                     omitted=["the subject may run at half speed (no movement on a forgone turn)",
                              "the subject may maintain existing spells",
                              "1 minute duration taken as the whole encounter",
                              "skill -1 per hex to a subject the caster cannot touch (fold into skill)",
                              "the subject's Magic Resistance and Strong or Weak Will",
                              "critical failure (backfire)"]),
    # Grimoire (3e) Rain of Stones: 1d-1 crushing per turn to all in the area,
    # on their own turns; armor protects; base cost 1 (minimum 2), double base
    # cost for 2d-2; 1 minute.
    "Rain of Stones": dict(kind="area", base=1, min_cost=2, damage=(1, -1), intensity=(1, 2),
                           rounds=60,
                           omitted=["outdoors only", "half damage for less than a whole turn in "
                                    "the area", "a shield held overhead blocks it",
                                    "damage to objects and buildings", "maintenance"]),
    # Magic (3e) Hail: big hailstones for 5 times the cost (base cost 1),
    # 1d-2 crushing per turn; 1 minute.
    "Hail": dict(kind="area", base=1, min_cost=1, damage=(1, -2), intensity=(1, 1), rounds=60,
                 omitted=["outdoors, above freezing", "Will roll each turn for concentrating "
                          "wizards in the hail (the engine's Will-3 roll applies only to injury "
                          "and active defense)", "the ordinary hail at 1/5 cost (distraction only)",
                          "maintenance"]),
    # Grimoire (3e) Ecstasy: resisted by IQ; the subject can take no action,
    # "not even to move out of harm's way" (no active defense: ``skip``), for
    # 10 seconds; cost 6, cannot be maintained; 3 seconds to cast.
    "Ecstasy": dict(kind="resisted", resist="iq", seconds=3, cost=6, effects=[("skip", 1)],
                    turns=10,
                    omitted=["addiction after repeated exposure (Will+2 rolls over days)",
                             "skill -1 per hex to a subject the caster cannot touch (fold into skill)",
                             "the subject's Magic Resistance and Strong or Weak Will",
                             "critical failure (backfire)"]),
    # Grimoire (3e) Tickle: resisted by IQ; no action, active defenses at -4
    # (``dazed`` keeps the defenses; ``defense`` -4); 1 second; cost 2.
    "Tickle": dict(kind="resisted", resist="iq", cost=2, effects=[("dazed", 1), ("defense", -4)],
                   turns=1,
                   omitted=["maintained each second for 2 more energy with concentration",
                            "Will roll to keep silent",
                            "skill -1 per hex to a subject the caster cannot touch (fold into skill)",
                            "the subject's Magic Resistance and Strong or Weak Will",
                            "critical failure (backfire)"]),
    # Body spells cast on oneself (a willing subject does not resist): the PD
    # (``defense``, as for Shield) and DR (``dr``) the text gives; 1 minute;
    # 5 seconds to cast.
    "Body of Stone": dict(kind="buff", seconds=5, cost=10, mods=[("defense", 2), ("dr", 4)],
                          turns=60,
                          omitted=["half damage from Fire and Water combat spells", "Speed 3",
                                   "no need to breathe", "cost for a one-hex creature (more for "
                                   "larger)", "cast on another (resisted by HT)", "maintenance"]),
    "Body of Wood": dict(kind="buff", seconds=5, cost=7, mods=[("defense", 1), ("dr", 3)],
                         turns=60,
                         omitted=["punches and kicks +2 damage", "Speed reduced by 2",
                                  "meld into a tree and regenerate", "double damage from Fire "
                                  "spells and the plant-spell interactions",
                                  "no need to breathe", "ends on unconsciousness",
                                  "cast on another (resisted by HT)", "maintenance"]),
    "Body of Ice": dict(kind="buff", seconds=5, cost=7, mods=[("defense", 1), ("dr", 2)],
                        turns=60,
                        omitted=["sonic and vibratory attacks ignore the DR",
                                 "punches and kicks +2 damage", "Speed 4", "-4 to grapple or be "
                                 "grappled", "triple damage from Fire and Steam combat spells, none "
                                 "from Ice spells", "heat damage above 80 F", "meld into ice",
                                 "ends on unconsciousness", "cast on another (resisted by HT)",
                                 "maintenance"]),
    # Magic (3e) movement and concealment buffs on the subject: 1 minute.
    "Flight": dict(kind="buff", seconds=2, cost=5, mods=[("flight", 1)], turns=60,
                   omitted=["Move 10 in the air, reduced by encumbrance",
                            "combat advantage from above", "maintenance"]),
    "Hawk Flight": dict(kind="buff", seconds=3, cost=8, mods=[("flight", 1)], turns=60,
                        omitted=["Move 40 in the air; encumbrance counts four times",
                                 "combat advantage from above", "maintenance"]),
    "Invisibility": dict(kind="buff", seconds=3, cost=5, mods=[("invisible", 1)], turns=60,
                         omitted=["still heard and leaves footprints; See Invisible sees him",
                                  "maintenance"]),
    # "Increases his Move and Dodge scores by up to 3"; 2 per point to cast.
    "Haste": dict(kind="level_buff", stat="dodge", levels=(1, 3), cost_per_level=2, seconds=2,
                  turns=60,
                  omitted=["the same bonus to Move", "double cost for 2-hex subjects",
                           "maintenance"]),
    # Grimoire (3e) area rains like Rain of Stones: damage on each creature's
    # own turns, armor protects.
    "Rain of Ice Daggers": dict(kind="area", base=2, min_cost=2, damage=(1, -2), intensity=(1, 2),
                                tiers=[(1, -2), (1, 0)], rounds=60,
                                omitted=["impaling wounding modifier", "outdoors only",
                                         "half damage for less than a whole turn in the area",
                                         "a shield held overhead blocks it",
                                         "damage to objects and buildings", "maintenance"]),
    "Rain of Nuts": dict(kind="area", base=1, min_cost=1, damage=(1, -1), intensity=(1, 1),
                         rounds=60,
                         omitted=["outdoors among trees, not in winter (less with few trees)",
                                  "damage to objects and buildings", "maintenance"]),
    # Magic (3e) Tangle Growth: grass grows into obstacles, -2 to dodge in
    # the area (on each creature that starts its turn there); 1 minute; base
    # cost 1 for grass; 2 seconds to cast.
    "Tangle Growth": dict(kind="area", base=1, min_cost=1, mods=[("dodge", -2)], intensity=(1, 1),
                          rounds=60, seconds=2,
                          omitted=["movement cut to half (no Move in the engine)",
                                   "bushes and trees as barriers (base cost 2)",
                                   "those in the area when cast may leave on their next turn",
                                   "maintenance"]),
    # Blocking spells: the spell roll answers one attack about to land.
    "Blink": dict(kind="blocking", cost=2,
                  omitted=["the caster lands in an open hex up to 3 hexes away (no relocation)",
                           "Body Sense roll to act on the next turn",
                           "fails with no open hex within 3 hexes",
                           "critical failure as for Teleport"]),
    "Blink Other": dict(kind="blocking", cost=2,
                        omitted=["cast here on the caster only; the spell protects any subject",
                                 "the subject lands in an open hex up to 3 hexes away",
                                 "Body Sense roll to act on the next turn"]),
    "Phase": dict(kind="blocking", cost=3, omitted=[]),
    "Phase Other": dict(kind="blocking", cost=3,
                        omitted=["cast here on the caster only; the spell protects any subject"]),
    "Deflect Missile": dict(kind="blocking", cost=1, trigger="ranged",
                            omitted=["range modifiers when the caster is not the subject",
                                     "the deflected missile may hit a target beyond"]),
    "Catch Missile": dict(kind="blocking", cost=2, trigger="ranged",
                          omitted=["-5 for darts and bolts, +2 thrown knives, +4 larger thrown "
                                   "weapons (fold into skill)", "bullets cannot be caught",
                                   "the caught missile is unready in the caster's hand"]),
    "Return Missile": dict(kind="blocking", cost=3, trigger="ranged",
                           omitted=["the missile turns back on the attacker (no reflected strike)",
                                    "range modifiers when the caster is not the subject"]),
    "Iron Arm": dict(kind="blocking", cost=1, trigger="melee",
                     omitted=["parries only what a sword could parry",
                              "a failed roll is an ordinary parry with the bare arm"]),
    "Hinder": dict(kind="resisted", resist="ht", energy=(1, 4), effects=[("dodge", -1)],
                   omitted=["Move reduced by 1 per point of energy (no Move modifier)",
                            "1 minute duration taken as the whole encounter",
                            "skill -1 per hex to a subject the caster cannot touch (fold into skill)",
                            "the subject's Magic Resistance and Strong or Weak Will",
                            "critical failure (backfire)"]),
}

# Spell rows the text rules out, by name: the gap tag says why.
SPELL_GAPS = {
    "Concussion": "needs primitive: thrown missile with an area burst",
    "Explode": "source: affects objects only",
    "Rive": "source: affects objects only",
    "Toughen": "source: affects objects only",
    "Lightning Whip": "needs primitive: weapon created by a spell",
    "Electric Weapon": "needs primitive: per-weapon modifier (electrical damage rider)",
    "Electric Missiles": "needs primitive: per-weapon modifier (electrical damage rider)",
    "Icy Missiles": "needs primitive: per-weapon modifier (damage rider on missiles)",
    "Flaming Weapon": "needs primitive: per-weapon modifier (burning damage rider)",
    "Flaming Missiles": "needs primitive: per-weapon modifier (damage rider on missiles)",
    "Icy Weapon": "needs primitive: per-weapon modifier (damage rider)",
    "Burning Death": "needs primitive: damage each turn on a failed HT roll (GURPS roll, not a d20 save)",
    "Rotting Death": "needs primitive: damage each turn on a failed HT roll (GURPS roll, not a d20 save)",
    "Dehydrate": "needs primitive: untyped damage armor does not stop",
    "Rain of Fire": "needs primitive: burning damage that armor protects against (typed packet with DR)",
    "Rain of Acid": "needs primitive: burning damage that armor protects against (typed packet with DR)",
    "Icy Breath": "source: range not stated",
    "Breathe Radiation": "needs primitive: radiation dose",
    "Radiation Jet": "needs primitive: radiation dose",
    "Ball of Lightning": ("needs primitive: moving area steered by the caster "
                          "(explodes on contact or command)"),
    "Mud Jet": "needs primitive: knockback",
    "Snow Jet": "needs primitive: knockback",
    "Flaming Armor": "needs primitive: damage aura (backlash on melee hit)",
    "Electric Armor": "needs primitive: damage aura (backlash on melee hit)",
    "Balance": "needs primitive: knockdown and footing rolls",
    "Ambidexterity": "needs primitive: off-hand penalty",
    "Strengthen Will": "needs primitive: Will modifier against spells",
    "Stop Bleeding": "needs primitive: bleeding",
    "Initiative": "source: acts on the caster's creations, no combat effect of its own",
    "Distant Blow": "needs primitive: weapon reach extended by a spell (infinite reach to one subject)",
    "Hardiness": "needs primitive: blocking spell (single-attack defense behind a spell roll)",
    "Block": "needs primitive: blocking spell (single-attack defense behind a spell roll)",
    "Deathtouch": "needs primitive: damage that ignores PD and DR",
    "Explosive Fireball": "needs primitive: thrown missile with an area burst",
    "Water Jet": "needs primitive: knockback",
    "Air Jet": "needs primitive: knockback",
    "Sand Jet": "needs primitive: blinding on a failed HT roll",
    "Light Jet": "needs primitive: blinding on a failed HT roll",
    "Sound Jet": "needs primitive: stun on a failed HT roll",
    "Thunderclap": "needs primitive: deafening on a failed HT roll",
    "Missile Shield": "needs primitive: immunity to missiles",
    "Might": attribute_gap("ST"),
    "Dexterity": attribute_gap("DX"),
    "Vigor": attribute_gap("HT"),
    "Resist Pain": "needs primitive: stun and shock immunity",
    "Shatter": "source: affects objects only",
    "Curse-Missile": "needs primitive: missile carrying another spell (thrown before the resistance roll)",
    # Recovered-text rows of GURPS Magic (3e) the class/time fallback calls utility.
    "Wisdom": attribute_gap("IQ"),
    "Alertness": "needs primitive: sense roll modifier",
    "Reverse Missiles": "needs primitive: missile reflection",
    "Winged Knife": "source: damage and energy depend on the thrown weapon",
    "Disintegrate": "source: affects objects only",
    "Lend Health": "needs primitive: healing that expires",
    "Lend Strength": "needs primitive: fatigue restored to another subject",
    "Share Strength": "needs primitive: fatigue shared with another caster",
    "Recover Strength": "source: affects resting recovery only (outside the fight)",
    "Resist Fire": "needs primitive: granted damage-kind immunity",
    "Resist Cold": "needs primitive: granted damage-kind immunity",
    "Instant Regeneration": "needs primitive: limb regrowth",
}

# GURPS 3e magic weapons: the base weapon the text names (its damage from the
# GCS Basic Set record, which prints the same thrust/swing formula as the 3e
# weapon table for these weapons), Puissance (+damage) and Might (+ST, which
# raises thrust/swing damage). Accuracy adds to the wielder's weapon skill:
# the caller folds it into ``attack``; it is listed in the receipt.
WEAPONS = {
    "Alarum": dict(base="Broadsword", puissance=3, accuracy=2),
    "The Bickering Brothers": dict(base="Thrusting Broadsword", puissance=3, accuracy=3),
    "Deceiver": dict(base="Thrusting Broadsword", puissance=1, accuracy=3),
    "Defender": dict(base="Thrusting Broadsword", puissance=1, accuracy=2),
    "Loosefingers": dict(base="Broadsword", puissance=1, accuracy=1,
                         omitted=["Spasm variant on a successful parry"]),
    "Mentor": dict(base="Broadsword", puissance=2, accuracy=2),
    "Phantom": dict(base="Broadsword", puissance=3, accuracy=1,
                    omitted=["Invisibility (defender penalty)"]),
    "Smiter": dict(base="Broadsword", puissance=3,
                   omitted=["critical hit range widened by one"]),
    "Steadfast": dict(base="Broadsword", puissance=2, accuracy=2),
    "Surtur's and Ymir's Swords": dict(base="Greatsword", puissance=3, accuracy=3, might=5,
                                      omitted=["Flaming Weapon or Icy Weapon"]),
    "Titan": dict(base="Thrusting Greatsword", puissance=3, accuracy=3, might=5,
                  omitted=["Dexterity +5", "Vigor +5"]),
    "Paragon": dict(base="Thrusting Broadsword", puissance=3, accuracy=2, might=5,
                    omitted=["Dexterity +3", "Dancing Sword", "Flash", "Shatter"]),
    "Woodlands Sword": dict(base="Shortsword", puissance=1, accuracy=1),
    "Needle Sword": dict(base="Broadsword", puissance=1, accuracy=1),
    "The Merciful Bow": dict(base="Longbow", puissance=3, accuracy=3),
    "Siege-Bow": dict(base="Composite Bow", puissance=3,
                      omitted=["Disintegrate on inanimate targets"]),
    "The Shimmery Axe": dict(base="Great Axe", puissance=3, accuracy=3,
                             omitted=["Blur +5 (defender penalty)"]),
    "Thrym's Axe": dict(base="Great Axe", puissance=3, accuracy=1,
                        omitted=["Icy Weapon"]),
    "Thulin's Axe": dict(base="Axe", puissance=3, accuracy=3,
                         omitted=["Disintegrate, Earthquake and elemental spells"]),
    "Dervish Blades": dict(base="Large Knife", puissance=3, accuracy=3,
                           omitted=["paired-knife Great Haste and Berserker"]),
    "Treacher's Lance": dict(base="Lance", puissance=3, accuracy=3, might=5),
    "Beast Staff": dict(base="Quarterstaff", puissance=2, accuracy=1,
                        omitted=["animals of IQ 6 or less will not harm the holder"]),
    # Magic Items 2 and 3 (3e).
    "Coldblood": dict(base="Thrusting Broadsword", puissance=1, accuracy=1,
                      omitted=["Resist Pain and Strong Will +3 while fighting"]),
    "Ellthiessin": dict(base="Rapier", puissance=1, accuracy=2,
                        omitted=["Fencing and Acrobatics at 16", "Stealth +2 in wilderness"]),
    "Intimidator": dict(base="Thrusting Greatsword", puissance=4, accuracy=2,
                        omitted=["+2 to intimidate; reactions"]),
    "Whisperlight": dict(base="Rapier", puissance=1, accuracy=2,
                         omitted=["parries against it and attacks on the wielder at -2"]),
    "Returning Axe": dict(base="Throwing Axe", puissance=3, accuracy=3,
                          omitted=["returns when thrown; second pass at skill-2"]),
    "Harvester’s Scythe": dict(base="Scythe", puissance=1,
                                   omitted=["double damage to plants", "no fatigue from use"]),
    "Barricade": dict(base="Thrusting Greatsword", puissance=1, accuracy=1,
                      omitted=["PD 3 and DR 6 around the wielder and allies", "+5 HP and +5 fatigue"]),
    "Broken Sword": dict(base="Broadsword", puissance=1, accuracy=1,
                         omitted=["invisible blade: defenders at -1 to -3"]),
    "Angelic Alliance": dict(base="Greatsword", puissance=2, accuracy=2,
                             omitted=["other enchantments the text leaves unknown"]),
    # Recovered-text rows of Magic Items 2 and 3 (3e): a named base weapon with a
    # stated Accuracy and/or Puissance.
    "Bloodstlaker": dict(base="Thrusting Broadsword", puissance=0, accuracy=1,
                         omitted=["fatigue drain on a hit (needs primitive: fatigue damage)"]),
    "Deathknell": dict(base="Shortsword", puissance=0, accuracy=1,
                       omitted=["wounds bleed (needs primitive: bleeding)"]),
    "Gloom": dict(base="Thrusting Broadsword", puissance=0, accuracy=3,
                  omitted=["darkness on adjacent hexes (needs primitive: area effect)"]),
    "Infamy": dict(base="Broadsword", puissance=0, accuracy=1,
                   omitted=["Shatterproof", "reputation modifier"]),
    "Damnable Dagger": dict(base="Dagger", puissance=2,
                            omitted=["possessing spirit (Contest of Wills, outside the fight)"]),
    "Assassin's Knives": dict(base="Large Knife", usage="Thrown", puissance=3,
                              omitted=["invisible and silent in flight",
                                       "returns after one hour", "melee use at -1"]),
    # Magic Items 1 (3e): a walking stick that "will function as a baton";
    # Accuracy +2 and Puissance +2 apply to every manifestation.
    "Mountebank's Stick": dict(base="Baton", puissance=2, accuracy=2,
                               omitted=["hidden short spear, dagger and smallsword forms",
                                        "Light Jet and Blur, for mages only"]),
    # Weapons whose damage the text states as thrust/swing plus adds
    # ("modes", GCS damage fields) instead of naming a Basic Set weapon. The
    # damage is GCS thrust/swing arithmetic at the wielder's ST, as for WEAPONS.
    "Ogre Club": dict(modes=[dict(usage="Swung", st="sw", base="4", type="cr", strength="15")],
                      puissance=0,
                      omitted=["6 extra fatigue points", "Shatterproof and fire immunity",
                               "breaks weapons as a 25 lb. weapon"]),
    "Mountaineer’s Pole": dict(modes=[dict(usage="Swung", st="sw", base="1", type="imp"),
                                      dict(usage="Thrust", st="thr", base="2", type="imp")],
                               puissance=0,
                               omitted=["unbalanced; Halberd-3 or Polearm-2 skill (fold into attack)"]),
    "Diamond Nails": dict(modes=[dict(usage="Swung", st="sw", base="2", type="cut", reach="C")],
                          puissance=0),
    "Bishop's Smiter": dict(modes=[dict(usage="Swung", st="sw", base="3", type="cr", reach="2"),
                                   dict(usage="Thrust", st="thr", base="-1", type="cr", reach="2")],
                            puissance=0,
                            omitted=["one turn to ready after a swing",
                                     "strikes first against a sensed attack"]),
}

# Shields whose only fight number is the PD they give. GURPS 3e PD adds to
# every active defense: the hybrid ``defense`` modifier, as for the Shield
# spell above, held for the whole encounter.
SHIELDS = {
    "Chainlash Shield": dict(pd=3, omitted=["entangles a blocked weapon (Contest of Skills)"]),
    "Salamander Shield": dict(pd=2, omitted=["blocked weapons may shatter (roll per block)",
                                             "cold haze within 2 hexes"]),
}

# Worn armor whose fight numbers are the PD and DR the text states for the
# whole wearer: PD as the hybrid ``defense`` modifier (as for SHIELDS), DR as
# a ``dr`` modifier (abilities DR_MOD), both for the encounter. ``pd`` 0 is a
# DR-only overlay.
ARMOR = {
    "Fishscale Mail": dict(pd=3, dr=8, omitted=["water breathing",
                                                "loses DR out of saltwater (hours, outside the fight)"]),
    "Mariner’s Mail": dict(pd=3, dr=6, omitted=["buoyancy", "dolphin summoning and Animal Empathy",
                                                "loses its magic without daily saltwater"]),
    "Macho Leathers": dict(pd=4, dr=5, omitted=["covers torso, arms and legs (no hit locations)",
                                                "Resist Pain once per day", "reaction bonus",
                                                "Overconfidence quirk"]),
    "Shabby Armor": dict(pd=4, dr=7, omitted=["half weight", "illusion of shabbiness"]),
    "Hippolyta’s Girdle": dict(pd=3, dr=9, omitted=["Charisma and Leadership-15",
                                                    "reactions of men at -2"]),
    # Magic Items 1 (3e): leather armor with the PD and DR of the dragon whose
    # hide it is, by the dragon's age (param ``grade``, default the first).
    "Dragonhide": dict(grades=[("Hatchling", 1, 1), ("Young", 2, 2), ("Adolescent", 2, 3),
                               ("Adult", 4, 6), ("Monstrous", 4, 7)],
                       omitted=["Resist Fire enchantment (needs primitive: granted damage-kind "
                                "immunity)", "reaction penalty from dragons"]),
    "Shimmering Surcoat": dict(pd=0, dr=4, omitted=["worn over chain or lighter armor",
                                                    "Blur castable at 15 for normal energy"]),
}

# Items that cast a translated spell (see SPELLS) at a stated skill.
CASTS = {
    "Sun Staff": dict(spell="Fireball", skill=16,
                      omitted=["immunity to heat, fire and light attacks", "+2 to light spells"]),
    "Kahlder's Staff": dict(spell="Minor Healing", skill=16,
                            omitted=["Hinder, Haste and Levitate at 16", "glass made passable"]),
}

FRIGHT_ITEM = ("needs primitive: fright check (Dragon mask; its Flame Jet casting skill is not "
               "stated)")
ITEM_GAPS = {
    "Variable Polearm": "source: Accuracy and Puissance not quantified",
    "Equalizer": "needs primitive: damage drained to the wielder (Steal Health)",
    "Wound Wand": "needs primitive: damage drained to the wielder (Steal Health)",
    "Shocking Mace": "needs primitive: per-weapon modifier (electrical damage rider)",
    "The Mangier": "needs primitive: damage that ignores armor",
    "Bomb-Prodd": "needs primitive: thrown missile with an area burst",
    "Gremlin Gems": "needs primitive: thrown missile with an area burst",
    "Animate Armor": "needs primitive: animated servant (Golem)",
    "Demon Armor": attribute_gap("ST, HT"),
    "Equestrian Armor": attribute_gap("ST, HT, DX"),
    "Evasive Armor": "needs primitive: DR against one damage type (chainmail vs. impaling)",
    "Sun King's Armor": attribute_gap("ST"),
    "Scabbard": "source: component spells only (PD and DR not stated)",
    "Elven Silversilk": "needs primitive: DR against one damage type (chainmail vs. impaling)",
    "Satyr's Feet": attribute_gap("DX"),
    "Brawler's Gauntlets": attribute_gap("ST"),
    "Gawain's Belt": attribute_gap("ST, HT"),
    "Pugilist's Gloves": SKILL_GAP,
    "Kickboxer's Shirt": SKILL_GAP,
    "Stonefist Bracers": "needs primitive: per-weapon modifier (unarmed damage by ST)",
    "Hotfinger Ring": "needs primitive: per-weapon modifier (unarmed burning damage)",
    "Frenzy": "needs primitive: forced All-Out Attack (no active defense)",
    "Axe of the Dwarven Thanes": "source: base weapon not identified",
    "Nature's Wrath": "needs primitive: armor divisor (Penetrating Blade)",
    "Diamond Dagger": "needs primitive: armor divisor (DR divided by 2)",
    "The Handy Blade": "needs primitive: armor divisor (Penetrating Blade)",
    "Tickling Whip": "needs primitive: entangle (Knots, Tickle)",
    "Swashbuckler’s Boots": "needs primitive: per-weapon modifier (kick)",
    "Tortoise Shell": "needs primitive: PD bonus capped at a maximum",
    "Cruel Cesti": attribute_gap("ST"),
    "Bearclaw Cesti": attribute_gap("ST"),
    "Heddsmann's Axe": attribute_gap("DX, ST"),
    # Recovered-text rows of Magic Items 2 and 3 (3e): armor and helms whose PD
    # and DR come with more than ARMOR converts.
    "Armor of the Grand Caliph": "needs primitive: energy resistance (fire and heat)",
    "Nimble Plate": attribute_gap("DX"),
    "Rainbow Chainmail": "needs primitive: DR against one damage type (chainmail vs. impaling)",
    "Rubber Armor": "needs primitive: attack rebound (swinging attacks turned on the attacker)",
    "Strombolt’s Armor": attribute_gap("ST, HT"),
    "Helm of Awareness": "needs primitive: hit-location DR (head)",
    "Helm of Command": "needs primitive: hit-location DR (head)",
    "Helm of Fortitude": "needs primitive: hit-location DR (head)",
    "Medusa Helm": "needs primitive: hit-location DR (head)",
    "Wondrous Waterhelm": "needs primitive: hit-location DR (head)",
    "Ogre’s Shoulders": attribute_gap("ST"),
    "Chainmail Bikini": "source: protection given as chainmail (PD and DR not stated)",
    "Watch Spider": "needs primitive: animated servant (Golem)",
    "Animate Furniture": "needs primitive: animated servant (Golem)",
    "Relentless Pursuer": "needs primitive: animated servant (Golem)",
    "Rolling Hill": "needs primitive: animated servant (Golem)",
    "Glass Turtle": "needs primitive: animated servant (Golem)",
    "Superior Sledgehammer": "needs primitive: animated servant (Golem)",
    "Flame-Servant’s Urn": "needs primitive: animated servant (Golem)",
    "Octopus Harness": "needs primitive: animated servant (Golem)",
    "Tireless Excavator": "needs primitive: animated servant (Golem)",
    "Dancing Shield": "needs primitive: animated defender (independent blocks)",
    "Productive Ice Pick": "needs primitive: damage rider conditional on penetrating DR",
    "Quantrill's Pistol": "source: base firearm not in the GCS Basic Set records",
    "Orcbalm": "source: healing amount not stated (energy of the Major Healing effect)",
    "Cesti of Giant Fists": "needs primitive: doubled swing damage",
    "Explosive Arrows": "needs primitive: explosion (damage in adjacent hexes)",
    "Peacemaker’s Staff": "needs primitive: forced Pacifism over an area (Contest of Wills)",
    "Centaur’s Bow": "needs primitive: mounted-combat modifiers",
    # Corpus-translator batch 1.
    "Berserker's": ("needs primitive: parry during an All-Out Attack (Dancing Weapon variant; "
                    "Accuracy and Puissance not quantified)"),
    "Bowsword": ("needs primitive: ranged sword strike defended only by Block (base Shortsword "
                 "or Broadsword varies)"),
    "Hell Razor": "needs primitive: armor divisor (DR halved; base weapon varies)",
    "Magical Masks": FRIGHT_ITEM,
    "One-Stroke Axe": ("needs primitive: damage only against plants (GURPS creatures carry no "
                       "creature type)"),
    "Staff of Cursing": "needs primitive: die-roll modifier (Curse)",
    "Multitudinous Sword": "source: base weapon chosen by the wielder (any sword or knife)",
    "Happy Hammer": "source: no combat rule in the text (does not strike living beings)",
    "Swashbuckler’s Cloak": SKILL_GAP,
    "Juggling Gloves": SKILL_GAP,
}
# Wave 4 review of the "effect only in the description" and area rows: what
# each reviewed row still needs (the rest are utility spells).
_REVIEWED = {
    "needs primitive: burning damage that armor protects against (typed packet with DR)": [
        "Fire Cloud", "Spark Cloud"],
    "needs primitive: DR that depends on the armor's tech level": ["Body of Metal"],
    "needs primitive: halved Move and Dodge": ["Slow"],
    "needs primitive: minimum damage through armor": ["Geyser"],
    "needs primitive: blocking spell limited to a damage type": ["Deflect Energy", "Flameturning"],
    "needs primitive: single-attack PD or DR bonus": ["Block", "Hardiness"],
    "needs primitive: skipped turns (time displacement)": ["Timeslip", "Timeslip Other"],
    "needs primitive: change of the attack's damage type": ["Turn Blade"],
    "needs primitive: blocking spell resisted by the attacker": ["Fumble"],
    "needs primitive: resistance by another spell's skill": ["Ward", "Reflect", "Great Ward",
                                                              "Dispel Magic", "Suspend Spell",
                                                              "Counterspell"],
    "needs primitive: GURPS vision penalty in an area (engine clouds are d20 concealment)": [
        "Darkness", "Fog", "Smoke", "Sandstorm", "Gloom", "Mystic Mist", "Blackout"],
    "needs primitive: barrier": ["Force Dome", "Utter Dome", "Wall of Wind", "Astral Block",
                                 "Wall of Lightning"],
    "needs primitive: knockdown and footing": ["Grease", "Ice Slick", "Earthquake"],
    "needs primitive: resistance roll each turn to break free": ["Glue"],
    "needs primitive: knockback": ["Hold Fast", "Windstorm", "Whirlwind"],
    "needs primitive: suffocation": ["Choke", "Devitalize Air"],
    "needs primitive: GURPS stun (a roll each turn to recover)": ["Retch", "Death Vision"],
    "needs primitive: GURPS attribute modifier": ["Pain", "Pollen Cloud", "Drunkenness",
                                                  "Gauntness", "Corpulence"],
    "needs primitive: size change": ["Enlarge", "Shrink", "Enlarge Other", "Shrink Other"],
    "needs primitive: alternate form": ["Body of Air", "Body of Water", "Body of Flames",
                                        "Body of Algae", "Body of Shadow", "Body of Wind",
                                        "Shapeshifting", "Weapon Self", "Steelwraith"],
    "needs primitive: insubstantial state": ["Ethereal Body"],
    "needs primitive: control of the subject's actions by the caster": [
        "Charm", "Loyalty", "Possession", "Control Limb", "Levitation", "Mass Suggestion",
        "Suggestion", "Command"],
    "needs primitive: helplessness that ends when the subject is struck": ["Mass Daze",
                                                                            "Mass Sleep"],
    "needs primitive: fright check": ["Terror"],
    "needs primitive: forced movement away from the caster": ["Panic", "Turn Spirit",
                                                               "Turn Zombie", "Lure", "Repel"],
    "needs primitive: summoned or created ally": ["Create Warrior", "Animation", "Zombie",
                                                  "Animate Shadow"],
    "needs primitive: extra maneuver per turn": ["Great Haste"],
    "needs primitive: blinding attack resisted by HT": ["Flash", "Strike Blind"],
    "needs primitive: damage each turn on a failed HT roll (GURPS roll, not a d20 save)": [
        "Stench"],
    "needs primitive: heal to full HP": ["Great Healing"],
    "needs primitive: drain of HP or FP to the caster": ["Steal Health", "Steal Vitality"],
    "needs primitive: removal from the fight (petrified, entombed or suspended)": [
        "Flesh to Stone", "Flesh to Ice", "Entombment", "Immurement", "Suspended Animation"],
    "needs primitive: die-roll modifier (Bless, Curse)": ["Bless", "Curse"],
    "source: cost depends on the weapon": ["Sharpen"],
    "needs primitive: untyped damage armor does not stop": ["Thirst"],
    "needs primitive: fatigue damage": ["Hunger"],
    "needs primitive: binding attack": ["Fasten", "Undergrowth Ambush"],
    "needs primitive: attacker skill modifier": ["Blur"],
    "needs primitive: area damage only while moving": ["Razor Grass"],
}
for _reason, _names in _REVIEWED.items():
    for _n in _names:
        SPELL_GAPS.setdefault(_n, _reason)


def spell_gap(name, fields):
    """The gap tag for a spell row with no hand translation, from the
    structured header the codex build split out (class, resistance, time)."""
    if name in SPELL_GAPS:
        return SPELL_GAPS[name]
    f = fields or {}
    klass = (f.get("spell_class") or "").casefold()
    resist = (f.get("resist") or "").casefold()
    time = (f.get("time_to_cast") or "").casefold()
    if "enchantment" in klass:
        return "needs primitive: enchantment (item creation)"
    if "information" in klass or "information" in resist:
        return "source: information spell (no combat effect)"
    if klass == "blocking":
        return "needs primitive: blocking spell (single-attack defense behind a spell roll)"
    if "resist" in resist:
        return resisted_gap(name, f)
    if "area" in klass or "area" in resist:
        return AREA_GAP
    if long_cast(time):
        return casting_gap(time)
    return "source: no combat rule in the text (utility spell)"


# Persistent areas and multi-second casting are in the engine (abilities.py
# "area", rule key "seconds"); a row of either kind still needs its effect
# translated from the text.
AREA_GAP = ("source: area spell effect only in the description (no hand translation; "
            "persistent areas are supported)")


def long_cast(time):
    return any(w in time for w in ("minute", "hour")) or (
        "second" in time and not time.startswith("1 "))


def casting_gap(time):
    """The gap of a multi-second spell without a translation. Only a plain
    "<n> <unit>" casting time goes into the tag; any longer field (a scaled
    time or a note) is book text and stays out of Git."""
    plain = re.fullmatch(r"(\d+ (?:seconds?|minutes?|hours?))\.?", time)
    if not plain:
        return ("needs primitive: casting time that varies with the energy or subject "
                "(fixed multi-second casting is supported)")
    return ("source: effect only in the description (no hand translation; the "
            + plain[1] + " casting time is supported)")


# Resisted spells: the quick contest is in the engine; what each row still
# needs, for the rows the header alone does not settle (see resisted_gap).
STUN = "needs primitive: GURPS stun (a roll each turn to recover)"
CONTROL = "needs primitive: control of the subject's actions by the caster"
RESISTED_GAPS = {
    "Sleep": "needs primitive: helplessness that ends when the subject is struck",
    "Daze": "needs primitive: helplessness that ends when the subject is struck",
    "Stun": STUN,
    "Mental Stun": STUN,
    "Enslave": CONTROL,
    "Bird Control": CONTROL,
    "Fish Control": CONTROL,
    "Insect Control": CONTROL,
    "Mammal Control": CONTROL,
    "Mollusk Control": CONTROL,
    "Reptile Control": CONTROL,
    "Hybrid Control": CONTROL,
    "Plant Control": CONTROL,
    "Clumsiness": attribute_gap("DX"),
    "Fatigue": attribute_gap("ST"),
    "Foolishness": attribute_gap("IQ"),
    "Frailty": attribute_gap("HT"),
    "Itch": attribute_gap("DX"),
    "Weaken Will": "needs primitive: Will modifier against spells",
    "Weaken Blood": "needs primitive: bleeding",
    "Rooted Feet": "needs primitive: resistance roll each turn to break free",
    "Spasm": "needs primitive: forced weapon drop (no disarm contest)",
    "Tanglefoot": "needs primitive: knockdown without a trip contest",
    "Roundabout": "needs primitive: facing and a Body Sense roll to act",
    "Total Paralysis": "needs primitive: touch attack delivering a spell (-5 to touch the head)",
    "Paralyze Limb": "needs primitive: crippled limb",
    "Wither Limb": "needs primitive: crippled limb",
    "Sensitize": "needs primitive: Low Pain Threshold (shock penalties)",
    "Teleport Other": "needs primitive: teleport another creature",
    "Apportation": "needs primitive: telekinetic movement of the subject",
    "Poltergeist": "needs primitive: subject hurled as a missile at another target",
    "Enthrall": "needs primitive: area of listeners (Special spell)",
    "Garble": "needs primitive: speech loss (spell casting without words)",
    "Malfunction/TL": "source: affects machines only",
    "Glitch/TL": "source: affects machines only",
    "Dull Eyes": "needs primitive: sense roll modifier",
    "Dull Ears": "needs primitive: sense roll modifier",
    "Dull Nose": "needs primitive: sense roll modifier",
    "Dullness": "needs primitive: sense roll modifier",
    "Vexation": "source: reaction rolls only (no combat effect)",
    "Glib Tongue": "source: reaction rolls only (no combat effect)",
    "Compel Lie": "source: no combat rule in the text (utility spell)",
    "False Tracks": "source: no combat rule in the text (utility spell)",
    "Imitate Voice": "source: no combat rule in the text (utility spell)",
    "Perfume": "source: no combat rule in the text (utility spell)",
    "Remove Reflection": "source: no combat rule in the text (utility spell)",
    "Remove Shadow": "source: no combat rule in the text (utility spell)",
    "Slide": "source: no combat rule in the text (utility spell)",
}
# Corpus-translator batch 1 (rows read in the full-text Codex export; three
# whose export text is another spell's were read in the sourcebook PDF). A
# no-combat verdict names what the spell does instead; a gap names what the
# effect still needs. These override the class and resistance fallbacks.
def _nc(what):
    # The non-combat converter splits a gap on "; ", so the description keeps
    # its clauses apart with commas (a "; " would leave a second, unmatched part).
    return "source: no combat rule in the text (" + what.replace("; ", ", ") + ")"


FRIGHT = "needs primitive: fright check"
_BATCH1 = {
    "Accelerate Time": "needs primitive: time rate change in an area (extra actions inside it)",
    "Age": _nc("ages the subject by months; text read in the sourcebook PDF, Magic 3e p. 75"),
    "Air-Golem": _nc("an unseen worker repeating one task, unable to respond to events; text "
                     "read in the sourcebook PDF, Magic 3e p. 71"),
    "Alter Body": _nc("changes appearance"),
    "Alter Visage": _nc("changes appearance"),
    "Alter Voice": _nc("changes the voice"),
    "Alter Terrain": _nc("reshapes terrain without injury"),
    "Animate Plant": ("needs primitive: created ally with attributes set by the energy spent "
                      "(animated plant)"),
    "Avoid": _nc("searchers overlook the area"),
    "Awaken": "needs primitive: recovery from stun or unconsciousness on a HT roll",
    "Awaken Computer/TL": _nc("makes a computer sentient"),
    "Beacon": _nc("eases teleport travel to an area"),
    "Beast Link": _nc("calls a linked animal"),
    "Beast Possession": CONTROL,
    "Berserker": "needs primitive: forced All-Out Attack (Berserk)",
    "Bladeturning": "needs primitive: change of the attack's damage type",
    "Bless Plants": _nc("crop yield"),
    "Blight": _nc("crop yield"),
    "Boil Water": "source: steam damage by reference to the fire hex rule (p. B129), not stated",
    "Borrow Language": _nc("borrows a language"),
    "Borrow Skill": SKILL_GAP,
    "Bravery": FRIGHT,
    "Cadence": _nc("craft production rate"),
    "Charge Powerstone": _nc("recharges a Powerstone"),
    "Clean": _nc("cleans an area"),
    "Cleansing": _nc("removes foreign matter from a willing subject"),
    "Clouds": _nc("weather"),
    "Communication": _nc("two-way long-distance communication"),
    "Complex Illusion": _nc("illusion of sight and sound"),
    "Conceal": _nc("vegetation hides objects"),
    "Conceal Magic": _nc("hides magic from information spells"),
    "Condense Steam": _nc("turns steam to water"),
    "Continual Sunlight": _nc("light for days"),
    "Contract Object": _nc("resizes an object"),
    "Cook": _nc("cooks a meal"),
    "Cool": _nc("weather"),
    "Coolness": _nc("comfort in heat"),
    "Copy": _nc("copies writing"),
    "Create Acid": "source: acid damage not stated",
    "Create Air": _nc("creates air; text read in the sourcebook PDF, Magic 3e p. 35"),
    "Create Door": _nc("passage through an obstruction"),
    "Create Food": _nc("creates food"),
    "Create Fuel/TL": _nc("creates fuel"),
    "Create Mount": ("needs primitive: created creature from stated attributes (the War mount "
                     "attacks by p. B140)"),
    "Create Plant": _nc("creates vegetation"),
    "Create Servant": _nc("the servant cannot fight"),
    "Create Steam": "source: steam damage by reference to the fire hex rule (p. B129), not stated",
    "Create Well": _nc("spring output"),
    "Cure Dehydration": _nc("restores dehydration fatigue"),
    "Cure Insanity": _nc("removes mental disadvantages"),
    "Cure Radiation": _nc("removes a radiation dose"),
    "Cure Starvation": _nc("restores starvation fatigue"),
    "Current": _nc("water currents"),
    "Decapitation": "needs primitive: detached head controlling its body",
    "Delayed Message": _nc("delayed spoken message"),
    "Destroy Air": "needs primitive: damage on a failed HT roll (GURPS roll, not a d20 save)",
    "Destroy Water": _nc("removes water"),
    "Detect Magic": "source: information spell (no combat effect)",
    "Disintegrate": "needs primitive: damage to objects (a foe's weapon, shield or armor)",
    "Disorient": _nc("navigation"),
    "Distill": _nc("distills liquid"),
    "Drain Mana": _nc("makes a no-mana area over an hour"),
    "Dream Projection": _nc("dream conversation"),
    "Dream Sending": _nc("dream message"),
    "Dream Viewing": _nc("views dreams"),
    "Dry Well": _nc("spring output"),
    "Dye": _nc("colors material"),
    "Earth to Air": _nc("turns earth to air"),
    "Echoes of the Past": _nc("replays past sounds"),
    "Emotion Control": _nc("roleplayed emotion with no game effect"),
    "Encrypt": _nc("makes writing unreadable"),
    "Enlarge Object": _nc("resizes an object"),
    "Essential Air": "needs primitive: damage bonus per die to fire in an area",
    "Essential Earth": _nc("fertile earth"),
    "Essential Flame": "source: fire damage by reference to Create Fire, not stated",
    "Essential Food": _nc("creates food"),
    "Exchange Bodies": _nc("permanent body exchange cast over an hour"),
    "Explode": "needs primitive: fragmentation damage from an exploding object",
    "Extend Object": _nc("resizes an object"),
    "False Aura": _nc("fools detection spells"),
    "False Memory": _nc("implants a memory"),
    "Far-Feeling": _nc("remote touch"),
    "Far-Tasting": _nc("remote taste and smell"),
    "Fear": FRIGHT,
    "Ferment": _nc("fermentation"),
    "Fireproof": _nc("prevents ignition"),
    "Forest Warning": _nc("warning of intruders"),
    "Foul Water": _nc("spoils drinking water"),
    "Freeze": _nc("freezes water"),
    "Frost": ("needs primitive: damage restricted to fire creatures (GURPS creatures carry no "
              "creature type)"),
    "Glow": ("needs primitive: GURPS vision penalty in an area (engine clouds are d20 "
             "concealment)"),
    "Great Geas": _nc("a lasting command cast over a minute"),
    "Great Voice": _nc("voice heard at a distance"),
    "Haircut": _nc("trims hair"),
    "Hallucination": _nc("a perceived presence or absence"),
    "Hang Spell": _nc("delays another spell"),
    "Hawk Vision": "needs primitive: range modifiers for ranged attacks (farsighted vision)",
    "Heal Plant": _nc("heals plants"),
    "Healing Slumber": _nc("healing over hours of sleep"),
    "Hide": _nc("sense roll penalty to searchers"),
    "Hide Object": _nc("hides an object"),
    "Hush": "needs primitive: speech loss (spell casting without words)",
    "Images of the Past": _nc("replays past images"),
    "Increase Burden": "needs primitive: encumbrance (Move and Dodge by carried weight)",
}
SPELL_GAPS.update(_BATCH1)

# Corpus-translator batch 2 (rows read in the full-text Codex export).
SKILL_LOAN = SKILL_GAP
ALT_FORM = "needs primitive: alternate form"
REPEL_TYPE = ("needs primitive: area that expels one creature type (contest each turn; GURPS "
              "creatures carry no creature type)")
TIME_AREA = "needs primitive: time rate change in an area"
MACHINE = "needs primitive: disabling a machine (GURPS creatures carry no machine type)"
HEAL_PENALTY = "needs primitive: penalty to healing received"
DEMONS = ("needs primitive: summoned creature from random generation tables (Contest of Wills "
          "to control)")
_BATCH2 = {
    "Independence": _nc("programs a creation or illusion to act on its own"),
    "Inscribe": _nc("creates an inscription"),
    "Insignificance": _nc("social contacts ignore the subject; an attack ends it for the victim"),
    "Invisible Wizard Ear": _nc("invisible remote sensor"),
    "Invisible Wizard Eye": _nc("invisible remote sensor"),
    "Irradiate": "needs primitive: radiation dose (rads per hour in an area)",
    "Knots": _nc("ties a knot"),
    "Lend Language": _nc("lends a language"),
    "Lend Skill": SKILL_LOAN,
    "Lend Spell": _nc("passes control of a maintained spell"),
    "Lengthen Limb": _nc("lengthens a limb for reaching while the caster stays still"),
    "Lesser Geas": _nc("a lasting command cast over 30 seconds"),
    "Long March": _nc("long-distance travel rate; combat Move unaffected"),
    "Machine Possession/TL": CONTROL + " (a machine animated by the caster's spirit)",
    "Machine Summoning/TL": _nc("calls a machine that does not attack"),
    "Madness": ("needs primitive: random madness by a die roll (berserk, catatonic, phobic or "
                "hebephrenic)"),
    "Mage-Stealth": _nc("moves quietly"),
    "Magelock": _nc("locks a door"),
    "Malfunction/TL": MACHINE,
    "Mapmaker": _nc("draws a map"),
    "Melt Ice": _nc("melts ice"),
    "Memorize": _nc("perfect memory"),
    "Merging Shapeshifting": ALT_FORM + " (two subjects merged into one)",
    "Message": _nc("carries a message by sound, as listed under Sound"),
    "Mind-Reading": _nc("reads surface thoughts"),
    "Mind-Sending": _nc("one-way telepathic message"),
    "Mindlessness": "needs primitive: IQ reduced to 1 (no spells, skills or speech)",
    "Move Terrain": _nc("transports an area of terrain, cast over a minute"),
    "Mystic Mark": _nc("invisible mark"),
    "Nightingale": _nc("alarm on a door or hex"),
    "Nightmare": _nc("fatigue from a night's lost sleep"),
    "Noise": ("needs primitive: penalty to IQ-based skills in an area (distraction or -3, GM's "
              "choice)"),
    "Oath": _nc("binds a willing subject to an oath"),
    "Odor": _nc("produces a harmless odor"),
    "Peaceful Sleep": _nc("undisturbed sleep for a willing subject"),
    "Pentagram": "needs primitive: barrier against magical creatures and spells",
    "Perfect Illusion": _nc("illusion with no physical effect"),
    "Permanent Shapeshifting": ALT_FORM,
    "Pestilence": _nc("a disease that takes its normal course; no immediate effects"),
    "Phantom": ("needs primitive: created ally with ST and DX up to the caster's skill, real only "
                "to those who lose an IQ contest (phantom)"),
    "Phantom Flame": _nc("imaginary flame that does no real damage"),
    "Planar Summons": "source: summoned being not specified (the GM defines each plane's beings)",
    "Planar Visit": _nc("spirit travel to another plane"),
    "Plane Shift": _nc("travel to another plane"),
    "Plant Growth": _nc("plant growth"),
    "Prepare Game": _nc("dresses game for cooking"),
    "Presence": "source: reaction rolls only (draws attention; doubles reaction modifiers)",
    "Projection": _nc("remote viewing while the caster's body is catatonic"),
    "Pull": "needs primitive: forced movement toward a hex (ST contest each turn)",
    "Purify Air": _nc("purifies air"),
    "Purify Earth": _nc("purifies soil"),
    "Quick March": _nc("long-distance travel rate; combat Move unaffected"),
    "Rain": _nc("weather"),
    "Rapid Journey": _nc("teleport with an immediate return"),
    "Recall": _nc("recalls a forgotten fact"),
    "Recover Strength": _nc("faster fatigue recovery while resting"),
    "Relieve Addiction": _nc("relieves withdrawal"),
    "Relieve Paralysis": "needs primitive: crippled limb restored for the duration",
    "Relieve Sickness": _nc("relieves sickness symptoms"),
    "Remember Path": _nc("remembers a path"),
    "Remove Aura": _nc("removes magical emanations against information spells"),
    "Repel (Animal)": REPEL_TYPE,
    "Repel Hybrids": REPEL_TYPE,
    "Repel Spirits": REPEL_TYPE,
    "Reshape": ("needs primitive: halved damage for weapons the subject wields (side effect of "
                "molding matter)"),
    "Resist Disease": _nc("immunity to disease"),
    "Resist Poison": "needs primitive: immunity to poison",
    "Restore": _nc("makes a broken object look whole"),
    "Restore Hearing": _nc("restores hearing"),
    "Restore Memory": _nc("restores a forgotten memory"),
    "Restore Sight": _nc("restores sight"),
    "Restore Speech": _nc("restores speech"),
    "Resurrection": _nc("raises the dead, cast over 2 hours"),
    "Retrogression": FRIGHT + " (a relived memory; Body Sense roll to act the next turn)",
    "Rider Within": _nc("senses through an animal"),
    "Rive": _nc("holes in inanimate objects and walls"),
    "Sanctuary": _nc("pocket-dimension refuge"),
    "Scents of the Past": _nc("replays past scents"),
    "Scry Gate": _nc("views through a gate"),
    "Scryfool": _nc("redirects information spells to a decoy"),
    "Season": _nc("seasons food"),
    "See Secrets": _nc("reveals deliberately hidden things"),
    "Sense Observation": _nc("alerts the caster to scrying"),
    "Shade": _nc("shade from sunlight"),
    "Shape Darkness": _nc("shapes darkness and shadows"),
    "Shape Fire": "needs primitive: moving a fire area (damage divided as it spreads across hexes)",
    "Shape Metal": _nc("shapes metal"),
    "Shape Plant": "needs primitive: damage to objects (a foe's wooden weapon)",
    "Shape Water": "needs primitive: barrier (Wall of Water stopping fire attacks)",
    "Shapeshift Others": ALT_FORM,
    "Sharpen": ("needs primitive: per-weapon modifier (damage bonus to cutting and impaling "
                "weapons; cost by weapon size)"),
    "Shatter": "needs primitive: damage to objects (inanimate objects only)",
    "Shrink Object": _nc("resizes an object"),
    "Silence": "needs primitive: area that blocks sound and spoken spells",
    "Simple Illusion": _nc("visual illusion with no physical effect"),
    "Slow Healing": HEAL_PENALTY,
    "Slow Time": TIME_AREA,
    "Small Vision": "needs primitive: attack penalty against targets outside the subject's hex",
    "Snow": _nc("weather"),
    "Snow Shoes": _nc("footing on ice and snow"),
    "Soilproof": _nc("keeps clothing clean"),
    "Soul Jar": _nc("stores the soul in an object, cast over a minute"),
    "Soul Rider": _nc("senses through another being"),
    "Spark Storm": ("needs primitive: area that strikes one random occupant each turn (lightning "
                    "in a Windstorm)"),
    "Spell Shield": "needs primitive: area that resists spells cast into it",
    "Spell Wall": "needs primitive: wall that resists spells cast through it",
    "Steal Beauty": _nc("transfers appearance"),
    "Steal Skill": SKILL_LOAN,
    "Steal Youth": _nc("transfers years of age, cast over an hour"),
    "Stiffen": attribute_gap("DX, from stiffened clothing"),
    "Stone to Flesh": _nc("reverses Flesh to Stone"),
    "Stop Healing": HEAL_PENALTY + " (Quick Contest against each healing attempt)",
    "Stop Power": "needs primitive: disabling a machine (powered devices in an area)",
    "Storm": _nc("weather; the GM decides the storm's effects"),
    "Strike Barren": _nc("infertility"),
    "Summon Demon": DEMONS,
    "Summon Minor Demons": DEMONS,
    "Sunlight": "needs primitive: sunlight vulnerability (creatures harmed by sunlight)",
    "Suspend Mana": _nc("makes a no-mana zone over 10 minutes"),
    "Suspend Time": TIME_AREA,
}
SPELL_GAPS.update(_BATCH2)

# Corpus-translator batch 3 (rows read in the full-text Codex export). Items
# whose text states a weapon, armor PD and DR, or damage join the WEAPONS and
# ARMOR tables; the rest name what they do or the primitive they need.
WEAPONS.update({
    "Akkanha’s Superb Lighting Rod": dict(base="Baton", puissance=0,
                                          omitted=["Continual Light beam over 20 hexes",
                                                   "the rod's own PD 1, DR 2, HT 5"]),
    # New Caliburn, the ensemble's sword; Scabbard and Gawain's Belt are their
    # own rows.
    "Arthurian Ensemble": dict(base="Thrusting Broadsword", puissance=3, accuracy=3,
                               omitted=["very fine quality (bonus not stated)", "Quick-Draw",
                                        "Loyal", "Shatterproof",
                                        "Scabbard: +5 PD, +5 DR (PD at most 6), Major Healing at 20",
                                        "Gawain's Belt: ST and HT by hour of the day"]),
    "Avalanche Sling": dict(modes=[dict(usage="Shot", st="", base="3d", type="cr",
                                        range="600/600", accuracy="0")],
                            puissance=0,
                            omitted=["stone becomes a 50 lb. catapult missile in flight",
                                     ("SS 12; the text gives no half-damage range, only Max 600 (the "
                                      "range cell sets both)")]),
    "Commander's Sword": dict(base="Bastard Sword", puissance=0,
                              omitted=["fine quality (bonus not stated)",
                                       "Create Warrior variant once a day (six named warriors)",
                                       "drawing blood blocks or dispels the warrior"]),
    "Damon's Knife": dict(base="Large Knife", puissance=0,
                          omitted=["Sense Foes and Truthsayer at 15", "Voice", "Holdout +3"]),
    "Dathpentl Summoning Dagger": dict(base="Dagger", puissance=0,
                                       omitted=["Rotting Death on injury, 1 second per hit "
                                                "(effect by reference, not stated)",
                                                "demon summoning by sacrifice"]),
    "Deathlord": dict(base="Thrusting Bastard Sword", puissance=0,
                      omitted=["very fine quality (bonus not stated)",
                               "Weapon Spirit, Great Geas and Zombie on its maker's death"]),
    "Earthstaff": dict(base="Quarterstaff", puissance=2,
                       omitted=["Area Knowledge IQ+4 (3 energy, one minute's concentration)",
                                "+2 to Earth spells"]),
})
ARMOR.update({
    "Audio Armor": dict(pd=1, dr=16, omitted=["PD 2, DR 32 for 1d seconds against attacks it "
                                              "hears (Hearing-12, blocking-spell trigger)",
                                              "the armor's own 20 HP"]),
    "Dwawen Mail": dict(pd=3, dr=4, omitted=["all damage to the wearer treated as crushing "
                                             "(needs primitive: change of the attack's damage "
                                             "type)"]),
})
SUMMONED = "needs primitive: summoned or created ally"
DAZE = "needs primitive: helplessness that ends when the subject is struck"
SUFFOCATE = "needs primitive: suffocation"
POISON = "needs primitive: poison (HT roll against damage over time)"
ITEM_GAPS.update({
    "Alchemical Arrow": "source: payload not stated (alchemical preparations are extra)",
    "Alicorn": "needs primitive: poison neutralised (no further HT loss from a poison)",
    "All-Purpose Identity Paper": _nc("forged papers read as a Fast-Talk roll at 16"),
    "Ambrosia's Wand": ("needs primitive: size change (ST and HP halved at ellyllon size; "
                        "appearance matched to morals)"),
    "Animated String": _nc("an animated toy for cats"),
    "Aper's Prompter": _nc("+3 to Disguise and Acting, +2 to known languages"),
    "Armor Ring": "source: armor chosen at enchantment (PD and DR not stated)",
    "Artificial Archmage": _nc("illusions and an altered aura around its owner"),
    "Assassin's Knife": ("needs primitive: weapon bonus against one named target (Accuracy and "
                         "Puissance +3 only against the Traced victim; base knife not "
                         "identified)"),
    "Beast Calls": "source: summoned animals not specified (the call's species; uncontrolled)",
    "Blank Cards": _nc("cheating at cards"),
    "Bleeding Stone": _nc("signals a ruler's death; Area Knowledge vision"),
    "Bloodhound Mask": _nc("smell and Tracking-18 while prone; Ugly appearance"),
    "Body Oil": _nc("Appearance +1 level for 2d hours"),
    "Boggling Brick": STUN + " (thrown brick; physical stun until a HT roll)",
    "Bounding Boots": _nc("long-distance leaps at travel Move 30"),
    "Breathless Scarf": SUFFOCATE + " (random strangling by the item on 5-6, ST 17)",
    "Bronze Elephant": "needs primitive: animated servant (Golem)",
    "Bubblepipe of Dreams": ("needs primitive: drifting missile (random hex each turn) that "
                             "dazes unless resisted by Will"),
    "Bugbanes": _nc("repels insects; -3 to insect summoning or control"),
    "Bungee Sash": _nc("extending rope"),
    "Burbane's Staff": "source: component spells only (casting skill not stated)",
    "Burrowing Blowpipe": POISON + " (dart venom: 3d, then 1d hourly until three HT rolls)",
    "Cacophonous and Harmonious Bangles": ("needs primitive: forced movement out of an area "
                                           "(Will roll each minute; Noise spell)"),
    "Candle of Righteousness": FRIGHT + " (Bravery after two minutes' prayer on holy ground)",
    "Captivating Crystal": DAZE + " (spellbound 1d+3 minutes unless Will-4)",
    "Carbonator": _nc("carbonates drinks; froth hides from aquatic pursuit"),
    "Cat's Paws": "needs primitive: falling damage (halved fall distance on a DX roll)",
    "Cattle Cleaver": _nc("conjures beef once a day"),
    "Chime of Impressive Service": SUMMONED + " (Create Servant; Create Warrior on a third ring)",
    "Chipmunk Nut": _nc("attracts rodents"),
    "Chivalric Talisman": ("needs primitive: restriction on attack choices (Code of Honor; "
                           "Will-5 to break)"),
    "Choker Chain": SUFFOCATE + " (strangulation at ST 18 after 2d minutes)",
    "Cleansing Rag": _nc("cleans; repairs 1 point of armor damage after a battle"),
    "Clenching Ring": _nc("the hand cannot let go of what it grasps"),
    "Cloud Cloak": ("needs primitive: attacker skill modifier (-4 to attacks on the wearer; "
                    "Dodge +2 only)"),
    "Clown Cannon": _nc("air travel up to 100 miles"),
    "Clown Salt": ("needs primitive: immunity to one physical damage type (crushing; falls "
                   "included)"),
    "Color-Changing Cloth": _nc("recolors cloth"),
    "Comfortable Clothing": _nc("comfortable clothing"),
    "Comfy Slippers": _nc("heals the feet at 1 HT per hour"),
    "Concealing Floorboard": _nc("hidden storage space"),
    "Concealing Glove": _nc("hides a held object from sight; no fight modifier stated"),
    "Contagious Stone": ("needs primitive: modifiers that grow each turn (PD +1 and DR +2 up, "
                         "DX -1 down)"),
    "Convenient Diversion": DAZE + " (all in sight for 2d turns, resisted by Will)",
    "Conversation Piece": _nc("two-way scrying mirror"),
    "Counterfeit Checker": _nc("detects counterfeits"),
    "Cross-Dresser's Jabot": _nc("a clothing compulsion"),
    "Crystal Map": _nc("maps, Tell Time and Find Direction; a bound demon of knowledge"),
    "Curse-Foil": _nc("removes curses at skill 18"),
    "Dancing Dice": _nc("cheating at dice"),
    "Dancing Pipes": ("needs primitive: area modifiers resisted per creature by Will-3 (attack "
                      "and defense -3 while dancing)"),
    "Dark Throne": _nc("-2 reactions to the sitter"),
    "Davy Jones’ Locket": SUMMONED + " (drowned zombies, statistics not given; Breathe Water)",
    "Dazzling Tiara": "needs primitive: blinding attack resisted by HT (Flash)",
    "Deep Satchel": _nc("carries more weight"),
    "Demi-Buckler": "source: protection by reference to a Large Shield (PD not stated)",
    "Demon Wand": DEMONS,
    "Demon of One Thousand Keys": "source: effects not stated (a random spell per playing)",
    "Devilstone": _nc("desecrates holy objects"),
    "Diseased Lute": _nc("-10 to musical skills"),
    "Doomfeather": "source: attackers not specified (the GM picks birds by local conditions)",
    "Dragon Icon": (SUMMONED + " (petty drake; its Move and breath damage are cut in the "
                    "export)"),
    "Drear Banisher": ("needs primitive: removal from the fight (banished to a pocket dungeon "
                       "unless Will-5)"),
    "Druid’s Robe": _nc("weather comfort, Beast-Soother and Naturalist"),
    "Eadron’s Miniature Gallery": _nc("pocket-dimension storage"),
    "Ear Drum": _nc("Far Hearing uses, then a deafening drum roll on the wearer"),
    "Ecstasy Ring": _nc("incapacitating ecstasy for the wearer; addiction"),
    "Effects Staff": "source: effect depends on the effect bolt loaded (bolts not stated here)",
    "Elfleaf": _nc("points toward a destination"),
    "Elixir of Eternal Rest": ("needs primitive: poison (injected venom Type C against "
                               "corporeal undead; GURPS creatures carry no creature type)"),
    "Emperor’s Clothes": _nc("illusory outfit"),
    "Enchanted Epoxy": _nc("glues objects"),
    "Endless Sixgun": "source: base firearm not in the GCS Basic Set records",
    "Endowment": "needs primitive: Magery level modifier (raises every spell skill)",
    "Enveloping Bolas": ("needs primitive: weapon hit rider (entangles arms and legs; Accuracy "
                         "not quantified)"),
})
UNDERWATER = "needs primitive: underwater combat penalties (negated by the spell)"
_BATCH3 = {
    "Swim": UNDERWATER,
    "Telecast": ("needs primitive: spells cast from a remote point (a teleported Wizard Eye; "
                 "mental stun on failure)"),
    "Telepathy": _nc("two-way telepathic link with a willing subject"),
    "Teleport Shield": _nc("penalty to teleporting into or out of an area"),
    "Tide": _nc("raises or lowers the tide"),
    "Time Out": TIME_AREA + " (the area leaves the time stream)",
    "Toughen": _nc("raises an inanimate object's DR; no effect on armor"),
    "Trace": _nc("tracks the subject's location"),
    "Transform Object": _nc("changes an object into another of the same weight"),
    "Transparency": _nc("makes an object transparent"),
    "Umbrella": _nc("keeps rain off"),
    "Undo": ("needs primitive: disabling a foe's equipment (undoes fastenings, unstrings "
             "bows; the wearer resists with IQ)"),
    "Walk Through Water": UNDERWATER + " (passage through water and ice)",
    "Walk on Water": _nc("walks on water"),
    "Wall of Light": "needs primitive: wall that blocks line of sight",
    "Wall of Silence": _nc("blocks sound; spoken spells unaffected"),
    "Warm": _nc("raises the air temperature"),
    "Warmth": _nc("comfort in cold weather; no protection from magical cold"),
    "Watchdog": _nc("alarm on an area"),
    "Water to Fuel/TL": _nc("turns water into fuel"),
    "Water to Wine": _nc("turns water into wine"),
    "Waves": _nc("weather at sea"),
    "Weaken": "needs primitive: damage to objects (inanimate objects only)",
    "Weather Dome": _nc("shelters an area from weather"),
    "Whirlpool": ("needs primitive: forced movement in a water area (Swimming roll each "
                  "revolution; -5 to DX-based skills)"),
    "Wind": _nc("weather"),
    "Winged Knife": ("needs primitive: missile spell whose damage is the thrown weapon's (thrust "
                     "damage at ST 15; cost by the weapon's weight)"),
    "Wither Plant": ("needs primitive: damage only against plants (GURPS creatures carry no "
                     "creature type)"),
    "Wizard Ear": _nc("remote sensor"),
    "Wizard Eye": _nc("remote sensor"),
    "Wizard Hand": _nc("remote hand with ST 2 that cannot strike"),
    "Wizard Mouth": _nc("remote mouth that cannot bite"),
    "Wizard Nose": _nc("remote sensor"),
    "Zombie Summoning": _nc("calls a zombie that neither attacks nor obeys"),
}
SPELL_GAPS.update(_BATCH3)

ATTRIBUTE = re.compile(r"resisted by (st|dx|iq|ht)\s*(?:[+-]\s*\d+)?$")
BY_SPELL = re.compile(r"\bspells?\b|magelock|hide path|\bthe gate\b")


def resisted_gap(name, fields):
    """What a resisted spell row still needs now that the quick contest of
    skill against the subject's attribute is in the engine: the named gaps
    above, else the header's resistance, class, casting time or duration."""
    if name in RESISTED_GAPS:
        return RESISTED_GAPS[name]
    if name in SPELLS:
        return "source: converted from the hand translation (codex_gurps3e), not this parser"
    f = fields or {}
    klass = (f.get("spell_class") or "").casefold()
    resist = (f.get("resist") or "").strip().rstrip(".").casefold()
    time = (f.get("time_to_cast") or "").casefold()
    duration = (f.get("duration") or "").strip().casefold()
    # "Resists any information spells" (Scryguard, Scrywall) is a spell that
    # resists others, not an information spell: test it first.
    if resist.startswith("resists"):
        return "source: the spell resists other spells (no contest against the subject)"
    if "information" in resist:
        return "source: information spell (no combat effect)"
    if not ATTRIBUTE.search(resist):
        if "special" in resist or "automatic" in resist:
            return "source: resistance described only in the text (special resistance)"
        if BY_SPELL.search(resist):
            return "needs primitive: resistance by another spell's skill"
        if re.search(r"\bor\b|\+|/", resist):
            return "needs primitive: resistance by a choice or sum of attributes"
        return "source: resisting attribute not named"
    if "area" in klass or "area" in resist:
        return AREA_GAP
    if long_cast(time):
        return casting_gap(time)
    if klass != "regular":
        return "source: " + (klass or "unknown") + " class resisted spell (effect only in the text)"
    if re.fullmatch(r"\d+ seconds?\.?", duration):
        return "needs primitive: duration in seconds (no GURPS second to engine turn mapping)"
    return "source: resisted spell effect only in the description (no hand translation)"


def item_gap(name):
    return ITEM_GAPS.get(name, "source: no combat rule in the text (utility or plot item)")


# Corpus-translator batch 4 (magic items the non-combat screen sent back for a
# combat re-check, Erindir's Endless Path to One Size Fits All Ring, read in
# the full-text Codex export). Weapons on a named base or stated damage join
# WEAPONS; a stated healing amount joins HEALS; the rest name what they do or
# the primitive they need.
WEAPONS.update({
    "Halitosis Tankard": dict(modes=[dict(usage="Swung", st="sw", base="1", type="cr")],
                              puissance=0,
                              omitted=["foul breath for 4d minutes after a drink: each creature "
                                       "adjacent rolls HT every turn (HT-3 in the same hex) or "
                                       "faints, else -2 ST and DX for 1d minutes (needs "
                                       "primitive: aura forcing a roll each turn)"]),
    "Il Botte Segrette": dict(base="Thrusting Broadsword", puissance=0,
                              omitted=["usable with Fencing skill (Graceful Weapon 2 variant: "
                                       "weight class lowered; fold into attack)"]),
    "Knifeman's Sleeves": dict(base="Dagger", usage="Thrown", puissance=0,
                               omitted=["the sleeves produce throwing daggers (rate not stated)",
                                        "the export cuts the text; its end (Cornucopia variant, "
                                        "$100,000/pair) was read in the Magic Items 1 OCR"]),
    "Maelstrom": dict(base="Bastard Sword", puissance=0, accuracy=3,
                      omitted=["+3 is to effective skill, as Accuracy", "+1 to parry",
                               "opponents' defenses at -2 (needs primitive: defender penalty)",
                               "Fright Check display (needs primitive: fright check)",
                               "1 fatigue per turn, regained after the battle",
                               "a scimitar with no point: swing only"]),
})

# Items whose fight rule is a stated amount of healing (abilities ``heal``).
HEALS = {
    "Healing Grass": dict(value="1d6", omitted=["once per day", "chewed fresh, smoked dried, "
                                                "or drunk as a tea made out of the fight",
                                                "does not cure disease"]),
}

STORM = "needs primitive: weapon usable only in an electrical storm"
ITEM_GAPS.update({
    "Erindir's Endless Path": _nc("a ribbon path over any terrain; the ribbon's own PD 4"),
    "Everfull Pipe": _nc("a self-filling, self-lighting pipe"),
    "Faerie Shoes": ("needs primitive: size change (the carrier shrinks to 12 in.; Create Object, "
                     "Create Food, Banquet, Independence and free Invisibility while worn)"),
    "Faithful Feather Duster": _nc("an animated duster that cleans a room"),
    "Falyang’s Fertilizer": ("needs primitive: healing only for plant creatures (2d; GURPS "
                             "creatures carry no creature type)"),
    "Fencing Satchel": _nc("a thieves' guild gate that swaps goods for cash"),
    "Fertility Talisman": _nc("pregnancy on 1-5 on 1d"),
    "Fever Cloths": _nc("+3 to recovery from fevers and to HT against heat stroke"),
    "Fleabag": _nc("an itching curse on a thief, HT roll hourly"),
    "Flossbond": ("needs primitive: binding attack (ST 30 bonds wrapped on by hand; the bonds' "
                  "PD 3, DR 5, 20 HP)"),
    "Flying Carpets and Brooms": ("needs primitive: flight (two riders; a DX roll each turn to "
                                  "stay on while fighting)"),
    "Forger's Quill": _nc("+4 to Forgery"),
    "Fortifier": _nc("+1 to +3 to HT rolls to recover from injury, poison or disease"),
    "Fouling Stone": attribute_gap("1d each of ST, DX and HT lost on drinking fouled water "
                                   "unless HT"),
    "Fragmentation Suit": ("needs primitive: burst when the armor is struck (broken links: 1d "
                           "cutting to each in a 60-degree fan, 5 hexes; no PD or DR stated)"),
    "Funhouse Mirror": _nc("transforms a viewer's appearance (HT to resist)"),
    "Ganymede's Cup": ("needs primitive: random effect table (on 3-4, 1d: fatigue and HP 1d, "
                       "Luck, Charisma +3, +3 to Combat/Weapon skills for 1d hours, ...)"),
    "Ghostbane": REPEL_TYPE + " (spirits: Will-4 to come within 6 hexes)",
    "Ghostmail": "needs primitive: insubstantial state (Ethereal Body; +4 to resist spells)",
    "Glass Armor": "source: DR given relative to steel plate (PD and DR not stated)",
    "Glasses of Inversion": _nc("+5 to Gambling; sees the far side of objects"),
    "Glitterguard": ("needs primitive: parry-only bonus and unlimited parries per turn (+6 to "
                     "parry; the blade will not cut or stab the living; +10 fatigue)"),
    "Glitterstones": _nc("an aura-colored glow"),
    "Glutton's Mint": ("needs primitive: ingested trap (HT-5 or explode, 1d-3 to all within 3 "
                       "hexes; else 6d)"),
    "Glutton’s Girdle": _nc("induces Gluttony; -4 to Will against food"),
    "Goldbow": ("needs primitive: removal from the fight (a creature wounded turns to gold "
                "unless HT-5; a common longbow, 1d+6 uses)"),
    "Golden Raccoon": _nc("raises the value of jewelry"),
    "Golem Shield": FRIGHT + " (an opponent who strikes the shield; its PD is not stated)",
    "Gorgonbane Salve": ("needs primitive: set PD and DR (a stone creature's hide to PD 2, DR "
                         "cut by two-thirds); undoes Flesh to Stone"),
    "Grapple Bow": ("source: base bow not named (range and the grapple's thrust ST not "
                    "stated; -3 to skill)"),
    "Guitar of Aleric Avery the Songster": ("needs primitive: random effect table (1d songs "
                                            "over 10 hexes, Will-2 to resist; Calm is "
                                            "helplessness that ends when struck)"),
    "Halo of Holiness": _nc("Charisma +2, Voice and Theology +2 for the faithful; 1d to an "
                            "evil wearer on donning"),
    "Head Jar": _nc("keeps a severed head alive"),
    "Healing Glove": _nc("heals a mangled hand placed in it"),
    "Healing Slumber Bracelet": _nc("72 hours of healing sleep; recovery roll at +3 every "
                                    "three hours"),
    "Heartstone": "needs primitive: bleeding (the stone stops HT loss from bleeding)",
    "Heathrow's Nose": _nc("Discriminatory Smell"),
    "Hecate's Circle": ("needs primitive: spell skill bonus paid by fatigue after the spell "
                        "(any +N to spirit spells, 2d fatigue per +1)"),
    "Hermit’s Beads": _nc("Hide while praying; no food, water or rest for 24 hours"),
    "Hip Flask": _nc("+1 to +3 reactions; Savoir-Faire"),
    "Hiram’s Hat": _nc("protection from the sun; everyone calls the wearer Hiram"),
    "Holy Censer": ("needs primitive: area damage to one creature type (undead: HT-2 or 1 HP a "
                    "turn; GURPS creatures carry no creature type)"),
    "Holy Incense": (REPEL_TYPE + " (non-believers: Will-6 to enter 6 hexes); +1 to spells "
                     "after 90 minutes' prayer"),
    "Hourglass of Reprieve": ("needs primitive: thrown missile with an area burst (the broken "
                              "glass: 4d choking smoke over 7 hexes); suspends a curse for an "
                              "hour"),
    "Houri’s Veil": _nc("+3 to Sex Appeal"),
    "Housekeeper's Nightmare": SUMMONED + " (dust-mice swarms: 1d-2, Move 5, 8 hits)",
    "Hunter’s Horn": "source: summoned animals not specified (large game, or any local beast)",
    "Hypnosis Medallion": (DAZE + " (onlookers stare unless Will, rolled every five seconds; "
                           "Hypnosis at IQ+4)"),
    "Icon of Divine Guidance": _nc("quotes scripture"),
    "Immunity Ring": _nc("Immunity to Disease"),
    "Impact Medallion": ("needs primitive: immunity to fast physical attacks (stops anything "
                         "faster than 10 yd/s; a slow thrust is defended at double active "
                         "defenses)"),
    "Implements of Confession": _nc("torture that compels truthful answers"),
    "Incredible Kite": _nc("a kite that lifts 25 lb.; the kite's own DR 1, HP 3"),
    "Infinite Ladder": _nc("an extending ladder; the ladder's own PD 1, DR 2, 20 HP"),
    "Infinite Sleeves": _nc("extending, tearable sleeves"),
    "Insanity Blots": "needs primitive: mental disadvantage gained on a failed Will roll",
    "Instant Oasis": _nc("an 8-hour pocket oasis"),
    "Intoxicating Goblet": attribute_gap("IQ and DX -3, -5, -7 on failed HT-3 rolls per drink"),
    "Invisible Armor": "source: any armor made invisible (PD and DR are the base armor's)",
    "Itchy-Finger Gloves": _nc("senses things the wearer wants"),
    "Ivan's Bell": "needs primitive: penalty to spoken spells (-2 until HT-3, rolled each minute)",
    "Jack-O-Lantern": _nc("reveals and lets the user speak with spirits"),
    "Jericho Trumpet": ("needs primitive: damage only to inanimate objects (6d); deafness in a "
                        "90-degree fan, HT to resist"),
    "Jonas Blade": ("needs primitive: best-of-three rolls for the wielder and worst-of-two for "
                    "everyone within 100 ft (a shortsword that cannot thrust)"),
    "Judas Coat": _nc("the wearer's enemies know where he is; -3 Alertness within 10 hexes"),
    "Juggernaut Armor": ALT_FORM + " (the user's mind in a Golem body: ST 20, DX 13, PD 3, DR 6)",
    "Knowing Rose": _nc("detects curses"),
    "Leash of Obedience": _nc("tames a wild beast of IQ 6 or less"),
    "Life Clay": SUMMONED + " (clay child: 27 points of ST, DX and HT per pound)",
    "Life Token": _nc("shows a distant person's condition"),
    "Lifestone": "needs primitive: stored HP pool that absorbs damage (up to the wearer's HT)",
    "Lifting Belt": _nc("Encumbrance values times 10; no damage bonus"),
    "Lightning": STORM + (" (Lightning Staff: 1d-1 per energy up to a GM storm rating; PD 0, "
                          "DR 1 against the bolt)"),
    "Lizard King’s Pipe": CONTROL + " (reptiles charmed or put to sleep, resisted by IQ)",
    "Lullaby Lyre": DAZE + " (sleep for all within 5 hexes, HT to resist; 5 fatigue)",
    "Lute of Renown": _nc("Musical Instrument (Lute) at 20; crowds gather"),
    "Mad Nat": attribute_gap("IQ -5 on losing the nut's skill 20 against Will, hourly"),
    "Mage's Markers": _nc("recolors objects"),
    "Mage's Seat": _nc("a night of trials that grants Magery or kills"),
    "Mage-Cat and Mage-Spider": _nc("vermin-hunting automata"),
    "Magic Collector's Cards": "source: the cards' spells are random (not stated)",
    "Magical McGuffin": _nc("attracts trouble and thieves"),
    "Magical Purge": "needs primitive: area dispel of spells (Dispel Magic, radius 1 to 5 hexes)",
    "Magical Top Hat": _nc("conjures small domestic animals"),
    "Mana Conduit": _nc("carries spells through a conduit"),
    "Mana Manipulator": ("needs primitive: missile spell damage and range doubled (Power Lens); "
                         "Steal Spell at 20; the hand's PD 6, DR 20"),
    "Mana Vortex": "needs primitive: no-mana zone (no spell can be cast inside)",
    "Mapmaker": _nc("draws a map of the area"),
    "Martial Bagpipes": attribute_gap("ST, DX and HT +2 for allies within 10 hexes"),
    "Medal of Valor": FRIGHT + " (Fearlessness +6; immune to Fear, Panic and Terror)",
    "Midas Glove": ("needs primitive: removal from the fight (a being touched turns to fool's "
                    "gold, resisted as Flesh to Stone; 10 energy per living touch)"),
    "Military Trumpet": CONTROL + " (allies in a 60-degree fan charge, retreat or sleep; Will-1)",
    "Mind Exchanger": _nc("swaps two creatures' minds (Will-3 to negate)"),
    "Minister’s Monocle": CONTROL + " (Mass Suggestion: Contest of Fast-Talk against Will)",
    "Miraculous Tickets": _nc("entry to a pocket-universe amusement park"),
    "Mirror of Discernment": _nc("Mage Sight, See Invisible, See Secrets and Know Illusion "
                                 "through the mirror"),
    "Mlusion Popper": _nc("dispels illusions it touches at 25; detects illusions"),
    "Monster Box": ("needs primitive: removal from the fight (the opener is dragged in: Fright "
                    "Check, then Contests of DX and ST; 7d explosion when destroyed)"),
    "Moon Staff": CONTROL + " (Loyalty over lycanthropes and vampires by a Contest of Wills)",
    "Mortal Coil": "needs primitive: no death or consciousness rolls at negative HP",
    "Mummy Case": _nc("animates a mummy after a year"),
    "Musical Interlude": ("needs primitive: helplessness of all hearers (Will-5 to tear away; "
                          "up to 3.5 minutes)"),
    "Musical Jabot": _nc("compulsive whistling; -2 reactions"),
    "Nature Amulet": ("needs primitive: immunity by attack material (bare hands, wood and stone "
                      "weapons, animals, natural elements; not metal weapons or magic)"),
    "Nemesis Javelin": ("needs primitive: attack that repeats until it hits (13 points, maximum "
                        "for ST 20; criticals on 3-6)"),
    "Netstones": "source: net effect by reference to p. B51 (not stated in the text)",
    "Night Shroud": "needs primitive: doubled darkness penalties against the wearer (to -10)",
    "Nightbloom": ("needs primitive: damage only against undead (pollen, 1d; GURPS creatures "
                   "carry no creature type)"),
    "Niven's Nightglider": _nc("levitation and gliding; +2 Stealth after dark"),
    "Nosferatu’s Nightmare": ("needs primitive: damage and paralysis only against vampires "
                              "(GURPS creatures carry no creature type)"),
    "Nykor’s Instant Cage": ("needs primitive: removal from the fight (a thrown cube cages the "
                             "target; ST 100 bars)"),
    "Obedient Rope": _nc("knots and crawls on command; will not harm the living"),
    "Oblivious Late": "needs primitive: permanent loss of the best skill (IQ roll; skill 25)",
    "Ocular Patch": _nc("removes Bad Sight or One Eye"),
    "One Size Fits All Ring": "needs primitive: size change (the wearer shrinks to 1 in.: ST "
                              "under 1, 1 HP)",
})


# Corpus-translator batch 5 (the next 120 magic items the non-combat screen
# sent back for a combat re-check, Padded Box to Toy Airplane, read in the
# full-text Codex export; Permanent Possession or Exchange was read in the
# Magic Items 1 OCR). Weapons on a named Basic Set base join WEAPONS; worn
# protection with a stated PD and DR joins ARMOR; the rest name what they do
# or the primitive they need.
WEAPONS.update({
    "Rapid Firing Crossbow": dict(base="Crossbow", puissance=0,
                                  omitted=["cocks itself and makes its own bolts: fires every "
                                           "turn", "most have Accuracy +1 or more (not stated "
                                           "per bow)"]),
    "Sacrificial Knife": dict(base="Large Knife", puissance=0,
                              omitted=["obsidian blade",
                                       "a 30-point Powerstone recharged only by a sacrifice"]),
    "Sirocco": dict(base="Thrusting Broadsword", puissance=3, accuracy=3,
                    omitted=["very fine quality", "Flaming Weapon", "Dancing Sword and Quick "
                             "Draw", "foes who hear it make a Fright Check every 5 turns "
                             "(needs primitive: fright check)"]),
    "Spectral Javelin": dict(base="Javelin", usage="Thrown", puissance=0,
                             omitted=["fine quality", "Fright Check at -3 within 2 hexes of "
                                      "the flight path (needs primitive: fright check)",
                                      "Mass Combat morale bonus"]),
    "The Complete Thief's Kit": dict(base="Large Knife", puissance=3, accuracy=3,
                                     omitted=["the kit's fine knife only; Winged Knife",
                                              "soporific venom: HT or Sleep, then HT or Daze, "
                                              "on a hit that penetrates (needs primitive: "
                                              "helplessness)", "Chameleon Suit PD 1, DR 2 and "
                                              "the kit's skill items"]),
    "The Tutoring Sword": dict(base="Shortsword", puissance=0,
                               omitted=["the wielder fights at DX+4 (set attack from it; the "
                                        "average of the two when his own skill is higher)",
                                        "fine quality"]),
})

ARMOR.update({
    "Stoneform Amulet": dict(pd=2, dr=4, omitted=["hit points doubled (needs primitive: hit "
                                                  "point multiplier)", "Move 3",
                                                  "half damage from Fire and Water combat "
                                                  "spells", "HT roll on removal or the stone "
                                                  "form is permanent"]),
    "The Metal Tiger Armor": dict(pd=3, dr=5, omitted=["metal tiger shapeshift, mages only "
                                                       "(needs primitive: alternate form)",
                                                       "22-point Powerstone"]),
    "Throne of Influence": dict(pd=3, dr=20, omitted=["only while seated (the throne cannot "
                                                      "move)", "Strong Will +4 in Contests of "
                                                      "Wills", "Leadership and Diplomacy +4"]),
})

COLT = "source: base revolver is the Old West Colt Peacemaker (p. OW89), not a Basic Set weapon"
CREATURE_TYPE = "GURPS creatures carry no creature type"
VISION_AREA = "needs primitive: GURPS vision penalty in an area"
ITEM_GAPS.update({
    "Padded Box": _nc("protects packed contents from jarring"),
    "Painless Limb Setter": _nc("sets a broken limb; does not heal it"),
    "Panpipes": FRIGHT + (" (wails: all within 10 hexes; the lullaby is Mass Sleep in 2 hexes "
                          "for 2 energy; the effect is random below skill 16)"),
    "Penetrating Bow": ("needs primitive: DR divided by the archer's ST (ruling on DR bypass "
                        "pending; 1 energy to activate)"),
    "Pentagram Disk": ("needs primitive: barrier against magical creatures and spells (a "
                       "Pentagram at level 30; 50 points to cut the design)"),
    "Permanent Possession or Exchange": _nc("not an item: a heading line of the Common "
                                            "Necromantic Spells sidebar; read in the Magic "
                                            "Items 1 OCR"),
    "Perpetual Fish Bowl": _nc("keeps a fish alive forever"),
    "Pertwee's Potent Pinions": _nc("flight by flapping at twice Move; the user cannot fight "
                                    "or cast while flying"),
    "Pink Arrows": ("needs primitive: emotion control (an arrow hit makes the target fall in "
                    "love, Will-3 to resist; no damage; dodge only, at -3)"),
    "Pipes of Quagmire": ("needs primitive: movement penalty to one side in an area (enemy "
                          "Move halved within a mile)"),
    "Piteous Violin": "needs primitive: emotion control in an area (5 hexes or more)",
    "Plastic Denominational Icon": _nc("+2 to driving skill to avoid accidents"),
    "Playclothes": _nc("compels a child to flee danger"),
    "Pocket Arsenal": _nc("produces ordinary weapons for 24 hours (their Basic Set numbers)"),
    "Pocket Tarp": _nc("a growing camouflage tarp; the tarp's own PD 1, DR 1"),
    "Pollcat": _nc("divines poll results"),
    "Popcorn": FRIGHT + " (eaten: Fright Check at -3; stepped on: a loud noise only)",
    "Pot o’ Green": _nc("dyes the target green; -1 reactions"),
    "Powerstone Recharging Rack": _nc("recharges Powerstones together; the rack's own case "
                                      "PD 1, DR 4"),
    "Prairie Mercy": COLT + (" (Accuracy +2, Puissance +1; body and head hits relocated by 1d "
                             "(needs primitive: random hit relocation))"),
    "Prayer Bell": _nc("calls the faithful within 75 hexes"),
    "Pre Bhuoc": ("needs primitive: aspected mana zone (+3 to Necromantic and harmful spells, "
                  "-3 to Healing)"),
    "Presence Medallion": _nc("Charisma +2"),
    "Problem Box": _nc("multiplies the opener's external problems"),
    "Purge Stone": _nc("+5 to the next roll against poison or infection after a 10-30 minute "
                       "purge"),
    "Pyrotechnic Arrows": _nc("a signal flare arrow"),
    "Radiant Gipon": ("needs primitive: damage only against evil spirits and undead (a beam, 1d "
                      "a turn to 18 hexes, no DR or defense; " + CREATURE_TYPE + ")"),
    "Rapunzel’s Shampoo": _nc("grows hair"),
    "Ratpipes of Hamelin": SUMMONED + " (rats, 5d a minute in a city; 1 energy a minute)",
    "Rendering Room": _nc("a butchering booth"),
    "Replicating Mirror": SUMMONED + " (a duplicate of the viewer for 1d days)",
    "Restorative Ring": "needs primitive: fatigue recovery (up to 2 fatigue a second)",
    "Revealing Lantern": ("needs primitive: light that reveals invisible creatures and illusions "
                          "in its path"),
    "Revenge Wand": "source: the wand's spell varies (not stated)",
    "Reversion Arrows": ("needs primitive: dispel of shape-changing spells on an arrow hit (no "
                         "damage)"),
    "Ring of Regeneration": _nc("Regeneration, 1 HP per hour"),
    "Rock of Ages": _nc("extended lifespan; +6 to healing spells within 20 hexes of a fixed "
                        "boulder"),
    "Rootboots": ("needs primitive: immunity to knockback and knockdown (uprooting is a Contest "
                  "of ST against 30)"),
    "Rowan Wood Shield": ("needs primitive: immunity to all magic while carried (the bearer's "
                          "own magic items and spells lapse too; a small shield, PD 1, DR 1)"),
    "Sacred Ewer": ("source: holy water damage not stated (the Ewer's wine thrown on undead acts "
                    "as holy water); otherwise a dream oracle"),
    "Safe of Entrapment": _nc("a burglar trap: paralysis and hallucination on touch without "
                              "the password"),
    "Sage’s Oculars": _nc("corrects vision; Acute Vision +2 and Night Vision"),
    "Salamander Droppings": ("source: damage interval not stated (2d+2 fire to what the stones "
                             "touch, for 10 minutes after a minute out of the pouch)"),
    "Sanctuary Stone": ("needs primitive: immunity to all injury while touching a fixed object "
                        "(as Utter Dome)"),
    "Sapient Abacus": _nc("Lightning Calculator; Accounting and Mathematics at IQ+4"),
    "Scarecrow Staff": REPEL_TYPE + " (birds; huge or part-bird beasts resist by Will)",
    "Scent Armor": _nc("Sense Foes and a Smell 16 detector; no PD or DR stated"),
    "Scholar’s Friend": _nc("a reading desk"),
    "Self-Driving Piton": _nc("a self-setting piton"),
    "Self-Frying Fish": _nc("a fish that cooks itself"),
    "Self-Repairing": _nc("clothing that mends itself; no protective value"),
    "Sense-Enhancing Helmets": ("needs primitive: full-helm combat penalty (Glass Wall removes "
                                "the -1); the spells vary by helmet"),
    "Sensei Robe": ("needs primitive: lent combat skill (Karate-12, Jab-11, Kicking-11, trained "
                    "up by its wearer)"),
    "Sentry’s Bracers": ("needs primitive: resistance bonus against one spell type (+2 against "
                         "magical sleep); an alarm when anyone comes within 6 hexes"),
    "Seven-League Boots": _nc("21-mile strides, one a minute (a stumble does the wearer 4d; "
                              "landing on someone does 10d)"),
    "Shadow Cloak": ALT_FORM + (" (a shadow: cannot attack, speak or cast; immune to all but "
                                "direct light, 1d-5 to 3d a turn)"),
    "Shadow Gown": _nc("Very Beautiful and Dark Vision; sunlight does 1d per minute"),
    "Shadow Mask": "needs primitive: immunity to blinding by bright light",
    "Shadow Slippers": _nc("weightless, silent steps; kicks do no damage"),
    "Shattermail": ("source: PD and DR are half-plate's (not stated in the text); repairs 1 "
                    "point of absorbed damage a minute and falls apart after 60"),
    "Shifting Coat Shield": _nc("shows any crest; no PD stated"),
    "Sickness Eater": _nc("cures infection, disease or poison on a roll"),
    "Silvertongue": _nc("Voice; Singing, Bard and Hypnosis at +3; the tongue may take over "
                        "speech"),
    "Siryn Harp": CONTROL + " (a Geas luring the opposite sex within 60 hexes; Will to resist)",
    "Skeleton Key": SUMMONED + " (a controlled skeleton, p. M107)",
    "Sky Pinnace": _nc("a flying boat; the vessel's own PD 2, DR 5, 100 HP"),
    "Smoke Eggs": VISION_AREA + " (a broken egg: Darkness over 7 hexes, then Vision -4)",
    "Smoke-Ring Pipe": ("source: penalty target ambiguous (\"attack or active defense\" -2 for 3 "
                        "turns after an IQ roll; IQ-6 rings at once)"),
    "Soul Orb": _nc("a death trap 1d minutes after release; cheap Resurrection afterwards"),
    "Soulblade": ("needs primitive: damage only against spirits (as a broadsword; "
                  + CREATURE_TYPE + ")"),
    "Soundtrack Box": _nc("Sense Danger; theme music"),
    "Soupstone": _nc("makes soup"),
    "Spanglesand": VISION_AREA + " (a glitter cloud: -4 to Vision into or out of 7 hexes for 5 "
                                 "turns)",
    "Special Friends": _nc("a talking toy for a child"),
    "Spyglass": _nc("collects fingerprints, DNA and conversations"),
    "Staminamulet": "needs primitive: stored fatigue pool (up to half the wearer's ST, spent first)",
    "Stasis Pin": ("needs primitive: removal from the fight (suspended animation on a pin jab, "
                   "IQ to resist; most work only on animals)"),
    "Stomping Boots": "needs primitive: doubled kick damage (and DR 7 on the legs only)",
    "Stonecaller": _nc("calls buried stones to the surface"),
    "Stonesmasher": ("needs primitive: damage only against mineral creatures (3d crushing to "
                     "earth elementals; " + CREATURE_TYPE + "); swing x5 against stone"),
    "Storm Amulet": ("source: casting skill not stated (Lightning, Air Jet, Whirlwind and other "
                     "weather spells for a mage; immunity to natural electricity)"),
    "Stupefaction": DAZE + " (an arrow hit casts Daze instead of damage, resisted normally)",
    "Sunlight Gems": ("needs primitive: area damage to one creature type (undead, demons and "
                      "summoned creatures within 12 hexes: 1d a turn, no DR or defense; "
                      + CREATURE_TYPE + ")"),
    "Super Suture": _nc("+1 to recovery rolls; +3 to Surgery"),
    "Super-Machete": _nc("cuts paths through jungle; attacks only plants"),
    "Surefoot Slippers": ("needs primitive: penalty to takedowns against the wearer (-5); sure "
                          "footing on any surface"),
    "Switchblade": "source: base weapon varies (any sword or knife, changed as a free action)",
    "Sylvan": _nc("wilderness utility spells (Beast Speech, Rain, Plant Growth and others)"),
    "Tacky Brooch": _nc("-3 reactions"),
    "Tactician’s Fieldscroll": _nc("+2 to Tactics and Strategy"),
    "Target Vest": ("needs primitive: facing-dependent missile modifiers (+2 to hit from behind, "
                    "maximum damage, a near miss from the front returns)"),
    "Teleportation Hat": _nc("long-range Teleport at 25, at least 500 hexes"),
    "Tell−a−Scope": _nc("a scrying telescope"),
    "Tent-Pack": _nc("a tent; the tent's own DR 3, HT 14"),
    "The Cauldron of Rebirth": SUMMONED + " (zombies, one an hour from a dead body)",
    "The Chariots of Hell": ("needs primitive: vehicle (overrun 6d crushing at driver skill up "
                             "to 16; riders brought to PD 4, DR 8)"),
    "The Colossal Defenders": "needs primitive: vehicle (Mecha)",
    "The Death of a Thousand Stings": _nc("a mosquito-breeding vase"),
    "The Everlasting Ring": ("needs primitive: automatic death rolls down to -10xHT; High Pain "
                             "Threshold"),
    "The Grim Revolver": COLT + " (Accuracy +3, Flaming Missiles, 12 rounds)",
    "The Hand of Glory": _nc("a burglar's candle: a house's inhabitants fall catatonic on "
                             "failed Will rolls"),
    "The Healer of Worlds": ("needs primitive: random effect table (each piece casts 2d-rolled "
                             "time spells)"),
    "The Invulnerable Kobold": SUMMONED + (" (a kobold immune to all magic: ST 8, DX 11, IQ 8, "
                                           "HT 10; flees physical threats)"),
    "The Lamp of the Shadow Ark": _nc("summons a ferry through a shadow realm"),
    "The Mana Star": _nc("a very high mana asteroid"),
    "The Pains of Childbirth": _nc("an initiation ordeal: Toughness on a Will success"),
    "The Steam Pill": _nc("fuels a steam engine"),
    "Thirsty Flask": _nc("compulsive thirst; HT or 2d on each return to the flask"),
    "Throne of Splendor": _nc("Charisma to +8"),
    "Tithing Bowl": _nc("Suggestion to give alms"),
    "Toy Airplane": _nc("a decoy drone"),
})


# Corpus-translator batch 6 (the last 38 magic items the non-combat screen
# sent back for a combat re-check, Tree House Latch to Zombie Coffin, 82
# spells it sent back, and the first needs-feature items, each read in the
# full-text Codex export). Worn protection with a stated PD and DR joins
# ARMOR; the rest name what they do or the primitive they need. Rows whose
# information-spell, reaction-only or resisted-utility verdict the text bears
# out keep it.
ARMOR.update({
    "Visual Armor": dict(pd=1, dr=8, omitted=["+2 to Dodge against attacks the armor sees "
                                              "(Vision 14, needs primitive: dodge-only bonus "
                                              "by attack visibility)",
                                              "360-degree vision for weapons only",
                                              "Lip-Reading-12"]),
    "Armor of the Grand Caliph": dict(pd=4, dr=9, omitted=["5 extra fatigue points",
                                                           "protection from ordinary fire and "
                                                           "heat (needs primitive: granted "
                                                           "damage-kind immunity)",
                                                           "helm, sash and boot utility spells",
                                                           "wearer at least 6' 5\""]),
})
ITEM_GAPS.pop("Armor of the Grand Caliph", None)

GRANTED_IMMUNITY = "needs primitive: granted damage-kind immunity"
SEE_INVISIBLE = "needs primitive: seeing invisible creatures (a granted sense)"
ITEM_GAPS.update({
    "Tree House Latch": _nc("opens a refuge room inside any tree"),
    "Trick Coin": _nc("a coin that coin-operated machines return"),
    "True Forge": _nc("a smithy that makes very fine weapons and armor (armor it makes gains PD "
                      "1 and DR 4)"),
    "Typhoid Mary": _nc("spreads an unnamed disease by touch (HT-3), the wearer immune to "
                        "sickness"),
    "Ultimate Costume": _nc("becomes any costume"),
    "Unwelcome Mat": FRIGHT + (" (a creation that cannot attack; the attack spells some mats "
                               "hold are not stated per mat)"),
    "Vampire Cure": ("needs primitive: damage only against vampires (a dagger in the heart kills "
                     "as a wooden stake; " + CREATURE_TYPE + ")"),
    "Vampire Fangs": ("needs primitive: GURPS attribute modifier (ST +3; no approved conversion "
                      "to the d20 ability-score modifier); Hypnotism by Lend Skill and "
                      "Shapeshift (Bat) at night"),
    "Vampire's": _nc("a coffin a vampire rests in anywhere"),
    "Vampire's Ring": ("needs primitive: loss of a creature's damage resistances (a vampire in "
                       "daylight at half fatigue takes normal damage from all weapons; "
                       + CREATURE_TYPE + ")"),
    "Vampire’s Cape": _nc("a vampire disguise and slow fall; sunlight does 1d per minute and "
                          "HT drains at noon"),
    "Vermin Bag": _nc("conjures one small animal"),
    "Veteran's Armor": _nc("a prosthetic limb in plate armor; no PD or DR stated"),
    "Vigilant Nail": _nc("detects poison in a liquid"),
    "Wanderer's Cloak": ("source: casting skill not stated (Deflect +5, Fortify +5, 5 points of "
                         "Speed and the Knowledge college for a wearer with Magery 2+)"),
    "Wardrobe Bands": _nc("swaps the wearer's outfit for a stored one"),
    "Warming Ear Muffs": _nc("protects from natural cold; no protection from magical cold"),
    "Warning Rod": _nc("an alarm circle"),
    "Warrior's Charmed Bracelet": _nc("miniature ordinary weapons that grow to full size (their "
                                      "Basic Set numbers)"),
    "Watchbird": _nc("a spy bird that cannot attack and flees; its own DR 2, HT 6"),
    "Watchbug": POISON + (" (a guardian automaton stings at skill 17: HT each turn or 1d+3 until "
                          "4 successes in a row; Dodge 13, DR 3, 10 HP)"),
    "Well-Armed Belt": ("needs primitive: extra arms (ST 15 arms let the wearer use a two-handed "
                        "weapon and a shield at once)"),
    "Whistle-Stop Whistle": _nc("draws a crowd within 200 hexes, resisted by IQ"),
    "Wistful Evoker of Days Long Past": _nc("views the past from the rug's spot"),
    "Woodland Guide": _nc("a brownie guide (its own ST 2, PD 1, DR 0)"),
    "Workboots": _nc("prevents minor accidental foot injuries, not weapon injuries"),
    "Workgloves": ("needs primitive: hit-location DR (hands: DR 7, DR 10 against heat, cold and "
                   "corrosives)"),
    "Wound Mud": _nc("+3 against infection and poison and extra daily recovery rolls"),
    "Zig-Zag Arrow": ("needs primitive: missiles that ignore cover (shot around corners at a "
                      "target seen while aiming)"),
    "Zombie": SUMMONED + " (one controlled zombie a night from a corpse in the Zombie Coffin)",
    "Bomb Disposal Golem": _nc("a remote-viewed golem that defuses bombs with machine spells, no "
                               "attack stated (its own armor DR 100)"),
})

_BATCH6 = {
    "Activate Runes": _nc("activates an inscribed runespell; the effect is set by the runes "
                          "(Improvised Magic)"),
    "Beast Summoning": _nc("calls an animal that does not attack"),
    "Beast-Rouser": "source: reaction rolls only (no combat effect)",
    "Bright Vision": "needs primitive: immunity to blinding by bright light",
    "Cloud-Vaulting": _nc("long-distance travel by cloud"),
    "Cloud-Walking": _nc("walks on clouds"),
    "Conduct Power/TL": _nc("powers a device from a power source through the caster"),
    "Create Gate": _nc("a portal to another place, time or plane"),
    "Create Water": _nc("creates water, puts out fire; cannot be created inside a foe"),
    "Decay": _nc("rots food"),
    "Earth to Water": _nc("turns earth to mud or water; no stated penalty for those in it"),
    "Essential Acid": ("source: damage not stated (three times Create Acid's before it is "
                       "neutralized)"),
    "Fast Fire": "needs primitive: fire damage rate multiplier in an area",
    "Freedom": ("needs primitive: bonus to break free of grapples and restraints and to resist "
                "paralysis (+1 to +5)"),
    "Hold Breath": "needs primitive: immunity to suffocation and inhaled poison gas",
    "Icy Touch": ("needs primitive: encasement (ST roll at -1 per quarter inch to break free, "
                  "coating DR 1 per half inch, fatigue every 4 seconds)"),
    "Ignite Fire": _nc("lights flammable objects; will not set fire to a living being"),
    "Illusion Shell": _nc("an illusion over an object"),
    "Infravision": _nc("sees heat in the dark; does not see invisible things"),
    "Instant Neutralize Poison": POISON + " (cures a poison at once)",
    "Machine Control/TL": CONTROL + " (a machine's triggers and controls)",
    "Metal Vision": _nc("sees through metal"),
    "Mirror": ("needs primitive: damage every 10 seconds (a parabolic mirror at TL5+: 1 burning "
               "per hex of mirror; no GURPS second to engine turn mapping)"),
    "Musical Scribe": _nc("writes down music"),
    "Night Vision": _nc("Night Vision advantage"),
    "Plant Vision": "needs primitive: ignoring concealment by plants",
    "Poison Food": _nc("poisons a meal (HT or 1d+1 HT and -3 to skills when eaten)"),
    "Preserve Fuel/TL": _nc("keeps fuel from spoiling"),
    "Propel/TL": _nc("powers an engine"),
    "Purify Food": _nc("cleans food of poison and decay"),
    "Rear Vision": "needs primitive: facing (all adjacent hexes count as front hexes)",
    "Rebuild/TL": _nc("rebuilds an object from a fragment"),
    "Resist Acid": GRANTED_IMMUNITY + " (acid)",
    "Resist Lightning": GRANTED_IMMUNITY + " (lightning and electricity)",
    "Resist Radiation": "needs primitive: radiation dose (Protection Factor 10 to 1,000)",
    "Resist Sound": GRANTED_IMMUNITY + " (sound: sonic damage, deafening and stunning)",
    "Resist Water": _nc("keeps the subject dry; DR 2 only against acid spills or immersion"),
    "Rider": _nc("rides a creature already controlled"),
    "See Invisible": SEE_INVISIBLE,
    "Shape Light": _nc("shapes a light source into beams"),
    "Share Health": ("needs primitive: healing paid in the caster's own hit points (1 second "
                     "per HT moved)"),
    "Shatterproof": ("needs primitive: weapon breakage (a cheap or good weapon counts as fine, "
                     "shield DR and HT doubled)"),
    "Silver Tongue": _nc("Voice advantage"),
    "Skull-Spirit": SUMMONED + " (a ghostly assassin, p. M117, not in this row)",
    "Slow Fall": _nc("slows a fall, no falling damage"),
    "Slow Fire": "needs primitive: fire damage rate multiplier in an area",
    "Sound Vision": SEE_INVISIBLE + " (by sound: sees in darkness, attacks on the invisible -2)",
    "Spectrum Vision": _nc("sees other wavebands"),
    "Spider Silk": ("needs primitive: lasso and web grapple (Quick Contest of ST to break free, "
                    "-1 ST and DX per failed contest; SS 13, Acc +3)"),
    "Stop Paralysis": ("needs primitive: ending another spell's condition (ongoing paralysis "
                       "spells resist)"),
    "Stop Spasm": _nc("stops a seizure"),
    "Throw Spell": ("needs primitive: spell delivered as a thrown missile (SS 13, Acc +1, 1/2D "
                    "15, Max 30)"),
    "Touch": _nc("a light touch that draws attention"),
    "Utter Wall": "needs primitive: barrier (Force Wall and Spell Wall in one)",
    "Walk on Air": _nc("walks on air"),
    "Wallwalker": ("needs primitive: penalty to both combatants' attacks (-2 when either stands "
                   "on a wall or ceiling)"),
    "Youth": _nc("removes months of age"),
}
SPELL_GAPS.update(_BATCH6)


# Corpus-translator batch 7 (needs-feature magic items Brawler's Gauntlets to
# Wound Wand and spells Accuracy to Create Animal, each read in the full-text
# Codex export). Worn protection with a stated PD and DR for the whole wearer
# joins ARMOR (its attribute spells listed as omitted, as for Titan's); the
# rest name what they do or the primitive or source value they need. Rows
# whose existing gap the text bears out keep it.
ARMOR.update({
    "Demon Armor": dict(pd=5, dr=8, omitted=[attribute_gap("ST +3, HT +3"),
                                             "Combat Reflexes and High Pain Threshold",
                                             "Berserker, Bloodlust and Bully disadvantages",
                                             "reactions -3 (-5 from the holy, +3 from the "
                                             "depraved)"]),
    "Equestrian Armor": dict(pd=6, dr=12, omitted=[attribute_gap("Might +2, Vigor +2, "
                                                                 "Dexterity +2"),
                                                   "Missile Shield (needs primitive: "
                                                   "immunity to missiles)",
                                                   "Scrywall, Hide Thoughts, Hawk Vision and "
                                                   "an Invisible helmet",
                                                   "a misty steed that cannot fight (Move 16, "
                                                   "Walk on Air)"]),
    "Nimble Plate": dict(pd=4, dr=6, omitted=[attribute_gap("DX +4, including all Dodges"),
                                              "half weight"]),
    "Strombolt\u2019s Armor": dict(pd=5, dr=12, omitted=[attribute_gap("Might +4, Vigor +3"),
                                                         "magic resistance (level not stated)",
                                                         "a giant's-eye view from the helm",
                                                         "fits only Halfling-sized wearers"]),
    "Wizardly Robe": dict(pd=1, dr=6, omitted=["+2 on reactions from non-mages",
                                               "cleans and repairs itself for fatigue"]),
})
for _n in ("Demon Armor", "Equestrian Armor", "Nimble Plate", "Strombolt\u2019s Armor"):
    ITEM_GAPS.pop(_n, None)

ITEM_GAPS.update({
    "Octopus Harness": ("needs primitive: extra arms (four ST 12 arms flail at DX-2 for 1d "
                        "crushing, reach C or 1, and give +6 to Grapple; each arm DR 2)"),
    "Phial of Mystic Mists": FRIGHT + (" (anyone within a hex of the Mists; the Mists are "
                                       "otherwise harmless)"),
    "Sentry\u2019s Helmet": "needs primitive: hit-location DR (head: DR 4)",
    "Gate Gun": ("source: the gun fired is the M134 minigun (p. HT109), not a Basic Set "
                 "weapon (Accuracy and Snap Shot of the Walther PPK)"),
    "Devastator Crossbow": ("source: the guns are Ultra-Tech (Storm Pistol, p. UT2 49), and "
                            "the shaped-charge bolts' 6dx6(10) needs primitive: armor divisor"),
    "The Mangier": ("needs primitive: change of a weapon's damage type (a two-handed maul "
                    "doing swing impaling instead of crushing, never stuck)"),
    "Theft-Proof Tapestries": SUFFOCATE + (" (animated tapestries enfold and smother a thief: "
                                           "ST 30, DX 12, HT 16, DR 6)"),
    "Undersea Golem": SUMMONED + " (a golem: ST 90, DX 12, HT 15/80, PD 3, DR 13, fist 10d)",
    "Superior Sledgehammer": _nc("a siege hammer that will not strike living things"),
    "Djinni Ring": ALT_FORM + (" (Body of Air and Etherealness, with Flight, Create Air and "
                               "Shape Air)"),
    "Nightwand": VISION_AREA + (" (Darkness up to 5 hexes across, seen through only by Dark "
                                "Vision)"),
    "Nightlight": VISION_AREA + " (Darkness in the user's hex and a 3-yard cone)",
    "Narcissus Window": ("needs primitive: helplessness from viewing an object (Will to "
                         "resist, lasts until Remove Curse)"),
})
SPELL_GAPS.update({
    "Corpulence": ("needs primitive: girth level change (the Fat and Skinny disadvantages; "
                   "rigid armor constricts for DR/3 crushing, then suffocation)"),
})

# Corpus-translator batch 8 (needs-feature spells, Create Object to Mollusk
# Control, each read in the full-text Codex export). Rows whose text states no
# fight effect get a no-combat verdict; the rest name the primitive they need
# with the numbers the text states. Rows whose existing gap the text bears out
# keep it.
ENCHANT_ITEM = "needs primitive: enchantment (item creation"
SENSE_ROLL = "needs primitive: sense roll modifier"
SPELL_GAPS.update({
    "Create Object": _nc("creates an ordinary object such as a robe, a sword or a cup, never "
                         "magical or living"),
    "Duplicate": _nc("copies a held object, as Create Object"),
    "Crystal Ball": _nc("enchants a crystal ball for divination"),
    "Cure Disease": _nc("kills one type of disease organism, cast over 10 minutes"),
    "Enchant": _nc("the base enchantment spell, setting the roll for enchanting items"),
    "Hair Growth": _nc("hair and nails grow fast, hampering only if left unchecked, no "
                       "modifier stated"),
    "Heat": _nc("heats an object over minutes, as a forge"),
    "Hideaway": _nc("makes a container larger inside"),
    "Leak": _nc("a container loses its contents"),
    "Lighten": _nc("armor or a shield weighs less when worn"),
    "Limit": _nc("restricts an enchanted item to chosen users"),
    "Link": _nc("ties an item's spells to a trigger, described under Meta-Spells"),
    "Lockmaster": _nc("opens locks"),
    "Maintain Spell": _nc("an energy pool that maintains another spell"),
    "Manastone": _nc("a Powerstone that does not recharge"),
    "Create Warrior": SUMMONED + (" (IQ 10, ST, DX and HT 12, skill 16 with one weapon, created "
                                  "unarmed and unarmored, 1 minute)"),
    "Dancing Shield": ("needs primitive: animated item acting on its own (an enchanted shield "
                       "blocks two attacks a turn at skill 16, Speed 5)"),
    "Dancing Weapon": ("needs primitive: animated item acting on its own (an enchanted weapon "
                       "attacks at skill 15, Speed 5, ST equal to the spell's power)"),
    "Defending Shield": ENCHANT_ITEM + ", +1 to +3 to Block with the shield)",
    "Defending Weapon": ENCHANT_ITEM + ", +1 to +3 to Parry with the weapon)",
    "Deflect": ENCHANT_ITEM + ", PD +1 to +5 on the item)",
    "Fortify": ENCHANT_ITEM + ", DR +1 to +5 on the item)",
    "Ghost Weapon": ENCHANT_ITEM + ", the weapon strikes insubstantial beings)",
    "Drunkenness": attribute_gap("IQ and DX, -1 per energy point, maximum 5"),
    "Gauntness": ("needs primitive: girth level change (the Skinny disadvantage; armor and "
                  "clothing hang loose for DX -2)"),
    "Effigy": ("needs primitive: redirection of hostile spells to an object (the effigy rolls "
               "against its caster's skill)"),
    "Golem": SUMMONED + " (a golem; its attributes by type are on p. M116, not in this row)",
    "Homunculus": ("needs primitive: spells cast from a remote point (the caster's spirit in a "
                   "homunculus)"),
    "Keen Ears": SENSE_ROLL,
    "Keen Eyes": SENSE_ROLL,
    "Keen Nose": SENSE_ROLL,
    "Lesser Wish": "needs primitive: die-roll override (the wearer sets one roll's result)",
    "Light Jet": attribute_gap("DX -4 on the next turn, then -1 for the combat, from a beam "
                               "aimed at the face in darkness"),
    "Loyal Sword": ("needs primitive: weapon returning to the owner's hand (Quick-Drawn when "
                    "dropped, a thrown weapon returns at Move 12)"),
    "Lure": "needs primitive: forced movement toward a hex (the area's center, resisted by IQ)",
})
