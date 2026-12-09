"""Hand translations of GURPS 4e Codex prose rows into engine rules.

Each entry was written from the row's full text in the owner's Codex export
and states only what that text states. Nothing here quotes the text: an entry
is a rule template (see codex_gurps4_lib.expand), its parameters, the limits
the text puts on them, sample values used to validate the rule, and the parts
of the entry the rule leaves out. build.py attaches the sha256 of the row's
text and writes data/codex_gurps4/rules.json.

Conventions, applied to every entry alike:

* A spell is a 3d6 ``native_check`` against the caster's spell skill
  (``level``) whose success applies the effect; its energy is paid as
  ``fatigue``. Only spells the text gives a one-second casting time (or the
  Missile spells' 1-3 seconds, charged in one action as gcs_gurps does)
  become a cast rule; a buff with a longer casting time becomes an
  ``(active)`` initial rule: the spell is already up when the fight starts,
  and its energy is not charged in the fight.
* Damage types follow gcs_gurps: physical types carry no engine damage kind,
  burning is fire, corrosion is acid. Attack accuracy is the caller's d20
  value (``attack``), as for every GCS weapon.
* GURPS durations of a minute or more last the encounter; a duration in
  seconds lasts that many turns.
* GURPS Defense Bonus, and bonuses to all active defenses, are a ``defense``
  modifier; a Dodge-only bonus is ``dodge`` (the gcs_gurps feature idiom).
* Multi-second casting is in the engine (rule key ``seconds``, one engine
  turn per GURPS second): entries added since cast with their stated time
  instead of being pre-cast.
* A Blocking spell (p. B241) is a ``before`` rule: the spell roll, made as
  an attack is about to land, cancels it on a success
  (abilities.blocking_cancel); ``ranged_trigger`` limits it to missiles,
  ``melee_trigger`` to blows it parries.
* An Area spell (p. B239) costs its base cost times the radius in yards
  (``yards``, at least the stated minimum) and is a persistent ``area`` on
  the subject's spot: a one-yard radius is a single hex, each further yard a
  ring of hexes, 3 feet apart in the engine (as codex_gurps3e).
"""

MAIN = "main"


def _cast(effects, *, energy="{energy}", notes=()):
    return dict(time=MAIN, manual=True, fatigue=energy,
                effects=[dict(op="native_check", skill="{level}", effects=effects)])


def _profile(dice, bonus=0, *, kind=None, max_yd=None):
    e = dict(op="profile", accuracy="{attack}", dice=dice, bonus=bonus)
    if kind:
        e["damage_kind"] = kind
    if max_yd:
        e.update(ranged=True, max_range=max_yd * 3)
    return e


def _mod(stat, value, *, until="encounter", turns=None, group):
    e = dict(op="mod", stat=stat, value=value, until=until, group="g4." + group)
    if turns:
        e["turns"] = turns
    return e


def spell(rule, *, params, sample, limits=None, omitted=()):
    return dict(family="gurps_spell", rule=rule, params=list(params), sample=dict(sample),
                limits=dict(limits or {}), omitted=list(omitted))


def entry(family, rule, *, params, sample, limits=None, omitted=()):
    return dict(family=family, rule=rule, params=list(params), sample=dict(sample),
                limits=dict(limits or {}), omitted=list(omitted))


def _blocking(cost, trigger=None):
    rule = dict(time="before", fatigue=cost,
                effects=[dict(op="native_check", skill="{level}", effects=[dict(op="cancel")])])
    if trigger:
        rule[trigger + "_trigger"] = True
    return rule


BLOCKING = ["one blocking spell per turn: the defender's reaction",
            "fatigue is counted, not limited (no FP pool)"]


def _area(inner, *, base, minimum, seconds=None, rounds=60):
    """An Area spell cast on the subject's spot: base cost x radius in yards
    x ``tier`` (the text's "double base cost" option), at least ``minimum``."""
    area = dict(op="area", target="other", center="other", radius="{max(1, 3*(yards-1))}",
                rounds=rounds, pulse="occupant", effects=inner)
    rule = _cast([area], energy="{max(%d*tier*yards, %d)}" % (base, minimum))
    if seconds:
        rule["seconds"] = seconds
    return rule


AREA = ["skill -1 per yard of distance to the nearest edge of the area (fold into level)",
        "maintenance"]
MISSILE = ("level", "energy", "magery", "attack")
WOUNDING = "GURPS wounding modifier (the hybrid engine applies none)"

SPELLS = {
    # Missile spells (cast in one action, as gcs_gurps does for 1-3 second missiles).
    "Concussion": spell(
        _cast([_profile("{energy//2}d6", max_yd=40)]),
        params=MISSILE, sample=dict(level=12, energy=2, magery=1, attack=5),
        limits=dict(energy=[2, "6*magery"]),
        omitted=["stun on everyone within 10 yards (HT-3): needs primitive: area stun with resistance roll",
                 "explosion damage to bystanders", WOUNDING, "half-damage range 20 yards",
                 "missile charged over 1-3 seconds, thrown in one main action"]),
    "Explosive Fireball": spell(
        _cast([_profile("{energy//2}d6", kind="fire", max_yd=50)]),
        params=MISSILE, sample=dict(level=12, energy=2, magery=1, attack=5),
        limits=dict(energy=[2, "6*magery"]),
        omitted=["explosion damage to those near the target", "+4 to hit a wall or floor",
                 "half-damage range 25 yards",
                 "missile charged over 1-3 seconds, thrown in one main action"]),
    "Explosive Lightning": spell(
        _cast([_profile("{energy//2}d6", "{-(energy//2)}", kind="fire", max_yd=100)]),
        params=MISSILE, sample=dict(level=12, energy=2, magery=1, attack=5),
        limits=dict(energy=[2, "6*magery"]),
        omitted=["explosion damage to those near the target", "lightning side effects (burning "
                 "damage carried as fire, as gcs_gurps does for Lightning)",
                 "half-damage range 50 yards",
                 "missile charged over 1-3 seconds, thrown in one main action"]),
    "Winged Knife": spell(
        _cast([_profile("{1+swing}d6", "{1+adds}", max_yd=40)], energy="{weight}"),
        params=("level", "weight", "swing", "adds", "attack"),
        sample=dict(level=12, weight=1, swing=0, adds=0, attack=5),
        limits=dict(weight=[1, 100], swing=[0, 1], adds=[-5, 5]),
        omitted=["damage is the thrown weapon's own at ST 15: swing=1 for a swung weapon, adds its "
                 "damage modifier", "double cost for a weapon not normally thrown",
                 "half-damage range 20 yards", WOUNDING]),
    # Melee spells.
    "Burning Touch": spell(
        _cast([_profile("{energy}d6", kind="fire")]),
        params=("level", "energy", "attack"), sample=dict(level=12, energy=1, attack=5),
        limits=dict(energy=[1, 3]),
        omitted=["natural DR still protects (the engine's fire profile ignores all DR)",
                 "the charge waits for the first target struck; the rule strikes at once"]),
    "Shocking Touch": spell(
        _cast([_profile("{energy}d6", "{energy}", kind="fire")]),
        params=("level", "energy", "attack"), sample=dict(level=12, energy=1, attack=5),
        limits=dict(energy=[1, 3]),
        omitted=["side effects on electronics and conductive materials",
                 "burning damage carried as fire (gcs_gurps idiom)"]),
    # Healing (the subject is the caster's own side; the engine heals self).
    "Minor Healing": spell(
        _cast([dict(op="heal", value="{energy}")]),
        params=("level", "energy"), sample=dict(level=12, energy=1),
        limits=dict(energy=[1, 3]),
        omitted=["-3 per repeat casting on the same subject in a day",
                 "Physician 15+ softens a critical failure"]),
    "Major Healing": spell(
        _cast([dict(op="heal", value="{2*energy}")]),
        params=("level", "energy"), sample=dict(level=12, energy=1),
        limits=dict(energy=[1, 4]),
        omitted=["-3 per repeat casting on the same subject in a day",
                 "Physician 15+ softens a critical failure"]),
    "Lend Vitality": spell(
        _cast([dict(op="heal", value="{energy}")]),
        params=("level", "energy"), sample=dict(level=12, energy=1),
        limits=dict(energy=[1, 30]),
        omitted=["the restored HP vanish after one hour"]),
    "Stop Bleeding": spell(
        _cast([dict(op="heal", value=1)], energy=1),
        params=("level",), sample=dict(level=12),
        omitted=["stops bleeding under the optional bleeding rules",
                 "stabilising a mortal wound (cost 10)"]),
    # Defensive buffs cast in one second.
    "Shield": spell(
        _cast([_mod("defense", "{db}", group="shield")], energy="{2*db}"),
        params=("level", "db"), sample=dict(level=12, db=2), limits=dict(db=[1, 4]),
        omitted=["frontal attacks only", "not cumulative with Block"]),
    "Reflexes": spell(
        _cast([_mod("defense", 1, group="reflexes")], energy=5),
        params=("level",), sample=dict(level=12),
        omitted=["the rest of Combat Reflexes (initiative, Fright Checks, surprise)",
                 "no effect on a subject that already has Combat Reflexes"]),
    "Flaming Armor": spell(
        _cast([_mod("bonus", 1, group="flaming_armor")], energy=6),
        params=("level",), sample=dict(level=12),
        omitted=["the extra point is fire damage (carried as an untyped damage bonus)",
                 "1d Flame Jet backlash against melee attackers: needs primitive: retaliation",
                 "basic Resist Fire", "3d burning to a grappler, which ends the spell"]),
    "Shuriken Leaf": spell(
        _cast([_profile("1d6", "{energy-1}", max_yd=40)]),
        params=("level", "energy", "attack"), sample=dict(level=12, energy=1, attack=5),
        limits=dict(energy=[1, 3]),
        omitted=["energy 1 or 3 only (3 raises the damage to 1d+2)",
                 "cutting or impaling by leaf shape", "half-damage range 20 yards"]),
    # Buffs with a longer casting time: already active when the fight starts.
    "Flaming Weapon": spell(
        dict(time="initial", effects=[_mod("bonus", 2, group="flaming_weapon")]),
        params=(), sample={},
        omitted=["pre-cast (2 seconds to cast): active at the start of the fight, energy not charged",
                 "the bonus applies to every attack of the sheet, the spell to one weapon",
                 "light as a torch"]),
    "Icy Weapon": spell(
        dict(time="initial", effects=[_mod("bonus", 2, group="icy_weapon")]),
        params=(), sample={},
        omitted=["pre-cast (3 seconds to cast): active at the start of the fight, energy not charged",
                 "the bonus applies to every attack of the sheet, the spell to one weapon",
                 "multiplied by Vulnerability to cold"]),
    "Lightning Weapon": spell(
        dict(time="initial", effects=[_mod("bonus", 2, group="lightning_weapon")]),
        params=(), sample={},
        omitted=["pre-cast (2 seconds to cast): active at the start of the fight, energy not charged",
                 "the bonus applies to every attack of the sheet, the spell to one weapon",
                 "at least 1 damage against metal armor"]),
    "Flaming Missiles": spell(
        dict(time="initial", effects=[_mod("bonus", 2, group="flaming_missiles")]),
        params=(), sample={},
        omitted=["pre-cast (3 seconds to cast): active at the start of the fight, energy not charged",
                 "the bonus applies to every attack of the sheet, the spell to one missile weapon"]),
    "Icy Missiles": spell(
        dict(time="initial", effects=[_mod("bonus", 2, group="icy_missiles")]),
        params=(), sample={},
        omitted=["pre-cast (3 seconds to cast): active at the start of the fight, energy not charged",
                 "the bonus applies to every attack of the sheet, the spell to one missile weapon"]),
    "Lightning Missiles": spell(
        dict(time="initial", effects=[_mod("bonus", 2, group="lightning_missiles")]),
        params=(), sample={},
        omitted=["pre-cast (3 seconds to cast): active at the start of the fight, energy not charged",
                 "the bonus applies to every attack of the sheet, the spell to one missile weapon"]),
    "Sharpen": spell(
        dict(time="initial", effects=[_mod("bonus", "{plus}", group="sharpen")]),
        params=("plus",), sample=dict(plus=1), limits=dict(plus=[1, 3]),
        omitted=["pre-cast (4 seconds to cast): active at the start of the fight, energy not charged",
                 "cutting and impaling weapons only; the bonus applies to every attack of the sheet"]),
    "Invisibility": spell(
        dict(time="initial", effects=[_mod("invisible", 1, group="invisibility")]),
        params=(), sample={},
        omitted=["pre-cast (3 seconds to cast): active at the start of the fight, energy not charged",
                 "still heard and tracked by scent; See Invisible sees the subject"]),
    "Haste": spell(
        dict(time="initial", effects=[_mod("dodge", "{points}", group="haste")]),
        params=("points",), sample=dict(points=1), limits=dict(points=[1, 3]),
        omitted=["pre-cast (2 seconds to cast): active at the start of the fight, energy not charged",
                 "the same bonus to Move"]),
    "Flight": spell(
        dict(time="initial", effects=[_mod("flight", 1, group="flight")]),
        params=(), sample={},
        omitted=["pre-cast (2 seconds to cast): active at the start of the fight, energy not charged",
                 "Move 10 in the air"]),
    "Hawk Flight": spell(
        dict(time="initial", effects=[_mod("flight", 1, group="hawk_flight")]),
        params=(), sample={},
        omitted=["pre-cast (3 seconds to cast): active at the start of the fight, energy not charged",
                 "Move 40 in the air"]),
}

SPELLS.update({
    # Blocking spells (wave 4).
    "Blink": spell(
        _blocking(2), params=("level",), sample=dict(level=12),
        omitted=["the caster lands on an open spot within 3 yards (no relocation)",
                 "Body Sense roll to act on the next turn", "fails with no open spot",
                 "critical failure as for Teleport"] + BLOCKING),
    "Blink Other": spell(
        _blocking(2), params=("level",), sample=dict(level=12),
        omitted=["cast here on the caster only; the spell protects any subject",
                 "the subject lands on an open spot within 3 yards",
                 "Body Sense roll to act on the next turn"] + BLOCKING),
    "Phase": spell(_blocking(3), params=("level",), sample=dict(level=12), omitted=BLOCKING),
    "Phase Other": spell(
        _blocking(3), params=("level",), sample=dict(level=12),
        omitted=["cast here on the caster only; the spell protects any subject"] + BLOCKING),
    "Deflect Missile": spell(
        _blocking(1, "ranged"), params=("level",), sample=dict(level=12),
        omitted=["distance modifiers when the caster is not the subject",
                 "the deflected attack may hit a target beyond"] + BLOCKING),
    "Catch Missile": spell(
        _blocking(2, "ranged"), params=("level",), sample=dict(level=12),
        omitted=["+4 large thrown weapons, +2 thrown knives, -5 darts and bolts (fold into level)",
                 "bullets and supersonic missiles cannot be caught",
                 "the caught missile is unready in the caster's hand"] + BLOCKING),
    "Return Missile": spell(
        _blocking(2, "ranged"), params=("level",), sample=dict(level=12),
        omitted=["the missile turns back on the attacker (no reflected strike)",
                 "distance modifiers when the caster is not the subject"] + BLOCKING),
    "Iron Arm": spell(
        _blocking(1, "melee"), params=("level",), sample=dict(level=12),
        omitted=["parries only what a sword could parry",
                 "a failed roll is an ordinary parry with the bare arm"] + BLOCKING),
    # Armor (p. B253): DR modifiers are in the engine (abilities DR_MOD).
    "Armor": spell(
        _cast([_mod("dr", "{dr}", until="end", turns=60, group="armor")], energy="{2*dr}"),
        params=("level", "dr"), sample=dict(level=12, dr=2), limits=dict(dr=[1, 5]),
        omitted=["1 minute: 60 of the subject's turns", "cast on another living subject",
                 "half cost to maintain"]),
    # Area rains and growths: on each creature that starts its turn inside.
    "Rain of Stones": spell(
        _area([dict(op="energy", target="other", kind="physical", value="{tier}d6-{tier}")],
              base=1, minimum=2, seconds=3),
        params=("level", "yards", "tier"), sample=dict(level=12, yards=1, tier=1),
        limits=dict(yards=[1, 20], tier=[1, 2]),
        omitted=["outdoors only", "half damage for less than a whole second in the area",
                 "a shield (DB 2+) held overhead blocks it",
                 "damage to objects and buildings"] + AREA),
    "Rain of Ice Daggers": spell(
        _area([dict(op="energy", target="other", kind="physical", value="1d6+{2*tier-4}")],
              base=1, minimum=2),
        params=("level", "yards", "tier"), sample=dict(level=12, yards=1, tier=1),
        limits=dict(yards=[1, 20], tier=[1, 2]),
        omitted=["impaling: " + WOUNDING, "outdoors only",
                 "half damage for less than a whole second in the area",
                 "a shield (DB 2+) held overhead blocks it",
                 "damage to objects and buildings"] + AREA),
    "Hail": spell(
        _area([dict(op="energy", target="other", kind="physical", value="1d6-2")],
              base=1, minimum=1),
        params=("level", "yards", "tier"), sample=dict(level=12, yards=1, tier=1),
        limits=dict(yards=[1, 20], tier=[1, 1]),
        omitted=["the damaging big hailstones (base cost 1) only, at the GM's allowance",
                 "ordinary hail (base cost 1/5): distraction only",
                 "Will roll each second for concentrating wizards", "above freezing"] + AREA),
    "Tangle Growth": spell(
        _area([dict(op="mod", target="other", stat="dodge", value=-2, until="start",
                    group="g4.tangle_growth.dodge")], base=1, minimum=1, seconds=2),
        params=("level", "yards", "tier"), sample=dict(level=12, yards=1, tier=1),
        limits=dict(yards=[1, 20], tier=[1, 1]),
        omitted=["movement cut to half Move (no Move in the engine)",
                 "bushes and trees as barriers (base cost 2)",
                 "those in the area when cast may leave on their next turn"] + AREA),
    # Pre-cast: the bark takes a minute to form around the subject.
    "Tree Bark Armor": spell(
        dict(time="initial", effects=[_mod("dr", 5, group="tree_bark_armor")]),
        params=(), sample={},
        omitted=["pre-cast (4 seconds to cast, a minute for the bark to form): active at the "
                 "start of the fight, energy not charged",
                 "the subject stands with his back to a tree one SM larger",
                 "face and feet below the ankle unprotected (no hit locations)",
                 "25 lb. of armor; ends if any part is removed"]),
})

# Traits, gear, skills and techniques. Keyed by (family, name).
OTHER = {
    ("gurps_trait", "Teeth"): entry(
        "gurps_trait",
        dict(time=MAIN, effects=[_profile("{thr_n}d6", "{thr_adds-1}")]),
        params=("st", "attack"), sample=dict(st=10, attack=5),
        omitted=["blunt (crushing), sharp (cutting), beak (large piercing) or fangs (impaling): "
                 "the same engine profile", WOUNDING]),
    ("gurps_trait", "Vampiric Bite"): entry(
        "gurps_trait",
        dict(time=MAIN, effects=[_profile("{thr_n}d6", "{thr_adds-1}")]),
        params=("st", "attack"), sample=dict(st=10, attack=5),
        omitted=["draining 1 HP per second from a helpless, grappled or willing victim and "
                 "healing 1 HP per 3 drained: needs primitive: drain", WOUNDING]),
    ("gurps_trait", "Invisibility"): entry(
        "gurps_trait",
        dict(time="initial", effects=[_mod("invisible", 1, group="invisibility")]),
        params=(), sample={},
        omitted=["invisible to one sort of vision only (electromagnetic by default)",
                 "noise, footprints and scent", "carried items stay visible"]),
    ("gurps_trait", "Flight"): entry(
        "gurps_trait",
        dict(time="initial", effects=[_mod("flight", 1, group="flight")]),
        params=(), sample={},
        omitted=["flight Move Basic Speed x2", "limitations (Winged, Gliding, ...)"]),
    ("gurps_trait", "Enhanced Defenses"): entry(
        "gurps_trait",
        dict(time="initial", effects=[_mod("dodge", "{level}", group="enhanced_dodge")]),
        params=("level",), sample=dict(level=1), limits=dict(level=[1, 3]),
        omitted=["Enhanced Dodge only; Enhanced Parry and Enhanced Block: needs primitive: "
                 "modifier to one active defense"]),
    ("gurps_gear", "Shield Bash"): entry(
        "gurps_gear",
        dict(time=MAIN, effects=[_profile("{thr_n}d6", "{thr_adds}")]),
        params=("st", "attack"), sample=dict(st=10, attack=5),
        omitted=["spiked and sharp-edged variants", WOUNDING]),
    ("gurps_gear", "Dueling Polearm"): entry(
        "gurps_gear",
        dict(time=MAIN, effects=[_profile("{sw_n}d6", "{sw_adds+2}")]),
        params=("st", "attack"), sample=dict(st=10, attack=5),
        omitted=["thrust mode thr+2 cr", "the Jo variant", "reach 1-2", "unbalanced", WOUNDING]),
}


def _skill_check():
    return dict(time=MAIN, manual=True, effects=[dict(op="native_check", skill="{level}",
                                                      effects=[])])


def technique(default, maximum, difficulty, extra=0):
    """A technique check from its base skill level (``base``) and points, the
    gcs_gurps.compile_technique arithmetic: default modifier, +1 per point
    (Average) or per point after the first (Hard), capped at the maximum.

    ``extra`` is a surcharge paid before the first level: a Combination costs
    one more point per attack (default+1 is 4 points for two attacks, 5 for
    three; the text's worked examples buy +6 for 9 and 10 points)."""
    gain = "points" if difficulty == "a" else f"max(0, points-{1 + extra})"
    level = f"min(base+({default})+{gain}, base+({maximum}))"
    return entry("gurps_technique",
                 dict(time=MAIN, manual=True,
                      effects=[dict(op="native_check", skill="{" + level + "}", effects=[])]),
                 params=("base", "points"), sample=dict(base=12, points=1),
                 limits=dict(points=[0, 20]),
                 omitted=["a rollable check with no attached combat effect, as gcs_gurps "
                          "compiles techniques"])


OTHER.update({
    ("gurps_skill", "Enthrallment"): entry(
        "gurps_skill",
        dict(time=MAIN, manual=True,
             effects=[dict(op="native_check",
                           skill="{will-2+min(points-1,1)+points//4}",
                           effects=[])]),
        params=("will", "points"), sample=dict(will=10, points=1),
        limits=dict(will=[1, 30], points=[1, 60]),
        omitted=["Will/Hard skill check only: the Public Speaking roll, time, FP cost and "
                 "audience effects of the four Enthrallment skills"]),
    ("gurps_technique", "Arm or Wrist Lock"): technique("0", "4", "a"),
    ("gurps_technique", "Lower-Body Head Lock"): technique("-5", "0", "h"),
    ("gurps_technique", "Combination – 2 Attacks"): technique("-6", "0", "h", extra=2),
    ("gurps_technique", "Combination – 3 Attacks"): technique("-12", "0", "h", extra=3),
    ("gurps_technique", "Combination, 2H – 2 Attacks"): technique("-4", "0", "h", extra=2),
    ("gurps_technique", "Combination, 2H – 3 Attacks"): technique("-9", "0", "h", extra=3),
    ("gurps_technique", "Retain Weapon – Ranged"): technique("0", "5", "h"),
})
