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


# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 1): Low-Tech armor materials, creature attack
# lines the statblock parser cannot read, and named verdicts for rows that
# hold no fight rule or need a primitive the engine lacks.
# ---------------------------------------------------------------------------

def _armor(dr, flexible=False, footnote=False):
    """A Low-Tech armor material row (Armor table: TL, DR, cost, weight, don
    time). The worn armor's DR is a ``dr`` modifier for the encounter."""
    omitted = ["DR only on the locations the armor covers: the row prices a material, the "
               "buyer picks coverage, and the engine has no GURPS hit locations (the DR "
               "applies to every strike, as for a full suit)",
               "cost, weight and donning time"]
    if flexible:
        omitted.append("flexible armor (DR marked *): blunt trauma from crushing damage")
    if footnote:
        omitted.append("the table footnote the row points to (not in the row's text)")
    return entry("gurps_gear",
                 dict(time="initial", effects=[_mod("dr", dr, group="armor")]),
                 params=(), sample={}, omitted=omitted)


ARMOR = {
    # name: (DR, flexible "*", footnote mark)
    "Brigandine, Light": (3, False, False), "Brigandine, Medium": (5, False, False),
    "Cane": (1, False, True), "Cloth, Padded": (1, True, False),
    "Hardened Leather, Heavy": (3, False, False), "Hardened Leather, Medium": (2, False, False),
    "Horn": (3, False, False), "Jack of Plates": (3, False, True),
    "Layered Cloth, Heavy": (4, False, False), "Layered Cloth, Light": (2, True, False),
    "Layered Cloth, Medium": (3, False, False), "Layered Leather, Heavy": (4, False, False),
    "Layered Leather, Light": (2, True, False), "Layered Leather, Medium": (3, False, False),
    "Leather, Heavy": (3, False, True), "Leather, Medium": (2, True, True),
    "Mail and Plates": (5, False, True), "Mail, Fine": (4, True, True),
    "Mail, Heavy": (5, True, True), "Mail, Jousting": (6, False, True),
    "Mail, Light": (3, True, True), "Paper, Proofed": (6, False, True),
    "Plate, Heavy": (9, False, False), "Plate, Light": (3, False, False),
    "Plate, Medium": (6, False, False), "Scale, Heavy": (5, False, False),
    "Scale, Light": (3, False, True), "Scale, Medium": (4, False, True),
    "Segmented Plate, Heavy": (5, False, False), "Segmented Plate, Light": (3, False, False),
    "Segmented Plate, Medium": (4, False, False), "Straw": (2, False, True),
    "Wood": (3, False, True),
}
OTHER.update({("gurps_gear", name): _armor(*v) for name, v in ARMOR.items()})


def _bite(label, skill, dice, adds, kind, *, reach_c=False, notes=()):
    return dict(label=label, skill=skill, dice=dice, adds=adds, type=kind,
                notes=list(notes) + (["reach C"] if reach_c else []))


SWARM = "the statblock is one swarm hex; swarm rules (B461) not applied"
# Creature statblocks whose attack line the parser cannot read, written out
# from the row's text. ``attacks``: label, printed skill (DX when the line
# prints none, B182), dice count (dice=0 is fixed damage of ``adds``), adds,
# GURPS damage type, ``range`` in yards when the text prints one.
# ``natural``: the trait-list natural weapons (statblock.natural_attacks)
# when a trait line was misread as an attack line. ``hp``/``dr``: statblock
# values the structured fields lack.
CREATURES = {
    "Bat, Fruit-Eating or Vampire": dict(attacks=[_bite("Bite", 12, 1, -6, "cut", reach_c=True)]),
    "Piranha (Pira\u00f1a)": dict(attacks=[_bite("Bite", 13, 1, -5, "cut", notes=[SWARM])]),
    "Rat, Corpse": dict(attacks=[_bite("Bite", 12, 0, 1, "cut", notes=[SWARM])]),
    "Scarab, Cipher (Swarm)": dict(attacks=[_bite("Bite", 7, 1, -6, "cut", notes=[SWARM])]),
    "Slasher Fish": dict(attacks=[_bite("Bite", 14, 1, -5, "cut", reach_c=True, notes=[SWARM])]),
    "Spoiler": dict(attacks=[_bite("Bite", 14, 1, -6, "cut", notes=[SWARM])]),
    "Wing Mouth": dict(attacks=[_bite("Bite", 13, 0, 1, "cut",
                                      notes=["Disease follow-up (Affliction 3, HT-2, cyclic): "
                                             "needs primitive: disease"])]),
    "Sylph": dict(hp=10, attacks=[dict(label="Air Current Punch", skill=12, dice=1, adds=-5,
                                       type="cr", range=10,
                                       notes=["no range penalties"])],
                  omitted=["ST 0: Telekinesis 5 and the Further Traits options"]),
    "Clatternorn": dict(dr=5, attacks=[dict(label="Batter", skill=8, dice=5, adds=0, type="cr",
                                            notes=["skill is the statblock's Brawling-8"])],
                        omitted=["DR 5 is Partial (all but vitals)",
                                 "thrown rocks and cars (4d-3 to 4d+5 cr, skill not printed)",
                                 "6d+1 per blow against barriers and objects"]),
    "Hellsharks": dict(natural=True),
}

NO_ATTACK = "source: statblock states no attack"
# Named verdicts, keyed by (family, name), for rows of this pass that neither
# translate nor fit the generic gap: no fight effect (a no-combat verdict),
# a missing primitive, or a source that states no attack.
VERDICTS = {
    # Creatures.
    ("gurps_creature", "Acid Weed"): "needs primitive: aura damage on contact "
        "(Corrosion Attack 2d; Aura; Melee Attack)",
    ("gurps_creature", "Anchor Weed"): "needs primitive: binding attack (Binding 20; Aura)",
    ("gurps_creature", "Ankou"): NO_ATTACK + " (basic Thrust and Swing only, no weapon; its "
        "Zombie spell is listed by name only)",
    ("gurps_creature", "Blimp, Sea"): "needs primitive: affliction (stunning emanation "
        "resisted by HT, fish only)",
    ("gurps_creature", "Blizzard Maker"): "needs primitive: GURPS vision penalty in an area "
        "and temperature-control aura",
    ("gurps_creature", "Body Bag"): "needs primitive: affliction (sleep aura resisted by HT); "
        "its Digest corrosion hits sleeping victims only",
    ("gurps_creature", "Boiler Fish"): "needs primitive: aura damage on contact "
        "(Burning Attack 3d; Area Effect 2 yards; Aura)",
    ("gurps_creature", "Carrier"): NO_ATTACK,
    ("gurps_creature", "Catoblepas"): NO_ATTACK + " (Dehydrate-18 listed by spell name only)",
    ("gurps_creature", "Cleaner Fish"): NO_ATTACK,
    ("gurps_creature", "Crab, Glisten"): NO_ATTACK + " (Parry printed, no attack line)",
    ("gurps_creature", "Crystal Lemur"): NO_ATTACK,
    ("gurps_creature", "Death Eater"): "needs primitive: toxic damage (Spores: Toxic Attack 1d; "
        "Area Effect 4 yards; Respiratory Agent)",
    ("gurps_creature", "Divine Servitor"): NO_ATTACK + " (a template: element slots chosen "
        "by the buyer)",
    ("gurps_creature", "Dryad"): NO_ATTACK + " (spells listed by name only)",
    ("gurps_creature", "Embodied Animal-Spirit"): NO_ATTACK + " (a template: natural weapons "
        "come with the lenses)",
    ("gurps_creature", "Epona"): NO_ATTACK + " (basic Thrust and Swing only, no weapon)",
    ("gurps_creature", "Ghast"): NO_ATTACK + " (Brawling-10 and basic damage, no attack line)",
    ("gurps_creature", "Goblin"): NO_ATTACK + " (basic Thrust and Swing only, no weapon)",
    ("gurps_creature", "Herecine"): "needs primitive: binding attack (Binding 12, then 1d+2 cr "
        "per second to the grappled)",
    ("gurps_creature", "Hobgoblin"): NO_ATTACK + " (basic Thrust and Swing only, no weapon)",
    ("gurps_creature", "Howler Worm"): "needs primitive: fright check (Terror, hearing-based)",
    ("gurps_creature", "Hytun"): "source: Scream range not printed (Jet; Reduced Range x2)",
    ("gurps_creature", "Insect Swarm"): "needs primitive: toxic damage (automatic 1 point "
        "sting, no roll)",
    ("gurps_creature", "Jellyfish, Sea Wasp"): "needs primitive: toxic damage (Sting: Toxic "
        "Attack 3d; Aura; Contact Agent)",
    ("gurps_creature", "Leech"): "needs primitive: damage resisted by an HT roll (Cutting "
        "Attack 1 HP; Contact Agent; Resist HT)",
    ("gurps_creature", "Leontophontes"): "needs primitive: toxic damage (Poison Skin: Toxic "
        "Attack 2d; Aura; Resist HT-5)",
    ("gurps_creature", "Lesser Ghost"): NO_ATTACK + " (an astral entity template)",
    ("gurps_creature", "Lungstrider"): "needs primitive: grapple then contest damage "
        "(Constriction Attack)",
    ("gurps_creature", "Monitor"): NO_ATTACK + " (the monitor caste: no natural weapon or "
        "combat skill)",
    ("gurps_creature", "Moon Guire"): NO_ATTACK + " (Brawling and Wrestling, no damage; it "
        "drowns victims)",
    ("gurps_creature", "Noosefish"): "needs primitive: grapple then contest damage "
        "(Constriction Attack)",
    ("gurps_creature", "Oozewing"): "needs primitive: grapple then contest damage "
        "(Constriction Attack, Engulfing)",
    ("gurps_creature", "Porcupine"): "needs primitive: damage to an attacker that strikes or "
        "grapples it (Quills, a defensive spine)",
    ("gurps_creature", "Porcupine, Hystrix"): "needs primitive: damage to an attacker that "
        "strikes or grapples it (Quills); Quillshot range not printed",
    ("gurps_creature", "Puma (Cougar, Mountain Lion)"): NO_ATTACK,
    ("gurps_creature", "Raksha"): NO_ATTACK + " (basic Thrust and Swing only, no weapon)",
    ("gurps_creature", "Raksha, Sorcerer"): NO_ATTACK + " (spells listed by college only)",
    ("gurps_creature", "Ray, Electric"): "needs primitive: affliction (daze and stun "
        "emanation)",
    ("gurps_creature", "Reeks"): "needs primitive: binding attack (Binding 10; Aura) and aura "
        "damage on contact",
    ("gurps_creature", "Salamander, Lesser"): "needs primitive: fatigue damage (Heat Leech: "
        "Fatigue Attack 1d) and temperature-control aura",
    ("gurps_creature", "Skylens"): "needs primitive: attack usable only in direct sunlight "
        "(Sun Beam) and affliction (Glare)",
    ("gurps_creature", "Slime, Glowing"): "needs primitive: affliction and toxic aura "
        "(Radiation: Affliction 3, Toxic Attack 1d; Aura)",
    ("gurps_creature", "Squeezer Fish"): "needs primitive: underwater-only attack with double "
        "knockback (Pressure Wave; Jet range not printed)",
    ("gurps_creature", "Stealth Golem"): NO_ATTACK + " (weapon skills only, weapons not "
        "given)",
    ("gurps_creature", "Stickler"): "needs primitive: damage to an attacker that strikes or "
        "grapples it (Spines, a defensive spine)",
    ("gurps_creature", "The Drones"): NO_ATTACK,
    ("gurps_creature", "The Voice Of Darkness"): "needs primitive: control of the subject's "
        "actions by the caster (Mind Control, hearing-based)",
    ("gurps_creature", "Tikittit, Blue Brain"): NO_ATTACK + " (sessile)",
    ("gurps_creature", "Tikittit, Blue Warrior Ripper"): "needs primitive: grapple then "
        "contest damage (Constriction Attack with Wrench Limb)",
    ("gurps_creature", "Tikittit, Green"): NO_ATTACK,
    ("gurps_creature", "Tunguru"): "needs primitive: grapple then contest damage "
        "(Constriction Attack)",
    ("gurps_creature", "Volcano Beast"): "needs primitive: emanation that spares the attacker "
        "(Heat Pulse: Burning Attack 4d; Area Effect 12 yards; Costs 4 FP)",
    ("gurps_creature", "Warmer"): "needs primitive: aura damage on contact (Heat: Burning "
        "Attack 1d; Always On; Aura)",
    ("gurps_creature", "Watchtower Spirit"): NO_ATTACK,
    ("gurps_creature", "Water"): "needs primitive: affliction (stunning, hearing-based); "
        "Staff damage not printed",
    ("gurps_creature", "Well Beast"): NO_ATTACK + " (its toxin harms only those who eat its "
        "meat)",
    ("gurps_creature", "Whale"): NO_ATTACK,
    ("gurps_creature", "White Cloud"): "needs primitive: affliction and aura damage on contact "
        "(Consume: Affliction 1, Corrosion Attack 1d; Aura)",
    ("gurps_creature", "White Lasher"): NO_ATTACK + " (Lightning-15 listed by spell name only)",
    ("gurps_creature", "Wollig"): NO_ATTACK + " (Brawling-13, no natural weapon)",
    # Spells.
    ("gurps_spell", "Affect Spirits"): "needs primitive: insubstantial state (striking "
        "insubstantial spirits)",
    ("gurps_spell", "Alter Terrain"): "no fight-turn effect: reshapes terrain over 10 seconds "
        "for 2d days, with no injury to those on it",
    ("gurps_spell", "Animate Plant"): "source: the animated plant's statistics are left to the "
        "GM (no statblock to summon)",
    ("gurps_spell", "Animation"): "source: the animated object's abilities are left to the GM "
        "(no statblock to summon)",
    ("gurps_spell", "Astral Block"): "needs primitive: barrier (no spirit or insubstantial "
        "being may cross)",
    ("gurps_spell", "Astral Vision"): "no fight-turn effect: Information spell (Knowledge "
        "college cross-reference)",
    ("gurps_spell", "Atmosphere Dome"): "no fight-turn effect: sets the gas mix and pressure "
        "under a dome over hours",
    ("gurps_spell", "Avoid"): "no fight-turn effect: hides an area from searchers (1 minute "
        "to cast)",
    ("gurps_spell", "Awaken"): "needs primitive: ending stun and waking sleepers (HT roll at "
        "the caster's margin)",
    ("gurps_spell", "Awaken Craft Spirit"): "no fight-turn effect: Information spell (a craft "
        "spirit answers questions)",
    ("gurps_spell", "Beacon"): "no fight-turn effect: eases teleport travel to an area",
    ("gurps_spell", "Beast Link"): "no fight-turn effect: links an animal to come when called "
        "later",
    ("gurps_spell", "Bless Plants"): "no fight-turn effect: doubles a crop's yield",
    ("gurps_spell", "Blight"): "no fight-turn effect: halves a crop's yield",
    ("gurps_spell", "Blossom"): "no fight-turn effect: makes plants bloom and fruit",
    ("gurps_spell", "Blur"): "needs primitive: attacker skill modifier (-1 per energy to "
        "attacks on the subject, at most -5)",
}


# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 2): GURPS Magic spells, Boil Water through
# Prepare Game, read from each row's full text.
# ---------------------------------------------------------------------------

SPELLS.update({
    # Area, 5 seconds to cast, base cost 5: 3d to all within the geyser at once.
    "Geyser": spell(
        dict(time=MAIN, manual=True, fatigue="{5*yards}", seconds=5,
             effects=[dict(op="native_check", skill="{level}", effects=[
                 dict(op="area", target="other", center="other",
                      radius="{max(1, 3*(yards-1))}", rounds=1,
                      effects=[dict(op="energy", target="other", kind="physical",
                                    value="3d6")])])]),
        params=("level", "yards"), sample=dict(level=12, yards=1), limits=dict(yards=[1, 20]),
        omitted=["those within are pushed out of the area: needs primitive: forced movement",
                 "DX-5 roll to stay afoot: needs primitive: knockdown and footing",
                 "the falling spray: 1d per second in the ring out to double the radius, "
                 "from two seconds after the start",
                 "the caster takes the damage if he is within the geyser (the engine area "
                 "strikes enemies only)",
                 "must spring from the earth", "maintenance (2)"] + AREA[:1]),
    # Special, 5 seconds to cast, 20 energy: the caster leaves for one plane.
    "Plane Shift": spell(
        dict(time=MAIN, manual=True, fatigue=20, seconds=5,
             effects=[dict(op="native_check", skill="{level}", effects=[
                 dict(op="relocate", target="self", destination=[0, 0, 0],
                      boundary="planar", destination_plane="the spell's plane",
                      voluntary=True)])]),
        params=("level",), sample=dict(level=12),
        omitted=["each plane is its own spell; some planes cost more or carry a skill penalty",
                 "carries what the caster holds, up to Heavy encumbrance",
                 "a one-way trip; no protection from the destination's conditions"]),
})

NC = "no fight-turn effect: "
SOURCE_NC = "source: no combat effect: "
RADIATION = "needs primitive: radiation dose"
_SPELL_VERDICTS = {
    "Boil Water": "source: the steam scalds as a fire hex, whose damage the text does not "
        "state (10 seconds to cast)",
    "Borrow Language": NC + "the caster borrows a language for a minute",
    "Borrow Skill": "needs primitive: skill level copied from another being (attribute+4 or "
        "skill+4, capped at the subject's skill)",
    "Breathe Radiation": RADIATION + " (as Radiation Jet; the dose is not in the text)",
    "Buoyant Plant Life": NC + "floating plants stay on the surface (30 seconds to cast)",
    "Cadence": NC + "doubles a craftsman's rate of work",
    "Charge Powerstone": NC + "recharges a Powerstone (10 minutes to cast)",
    "Clean": NC + "cleans an area or being",
    "Clouds": NC + "creates or dispels outdoor cloud cover",
    "Communication": NC + "two-way audio-visual communication at a distance",
    "Complex Illusion": NC + "an illusion of sight and sound with no physical effect",
    "Conceal": NC + "vegetation hides objects from inspection (a Vision contest)",
    "Conceal Magic": NC + "penalizes information spells on the subject",
    "Condense Steam": NC + "turns steam into water",
    "Continual Sunlight": NC + "lights an area for 2d days",
    "Contract Object": NC + "shrinks an object in one dimension",
    "Cook": NC + "cooks a meal",
    "Cool": NC + "lowers the air temperature of an area (1 minute per application)",
    "Coolness": NC + "Temperature Tolerance against heat; no protection from fire attacks",
    "Copy": NC + "copies a page of writing",
    "Create Acid": "source: the acid mist's splashing damage is not stated",
    "Create Air": NC + "creates air or a five-second breeze",
    "Create Door": NC + "a short-lived gate through an obstruction",
    "Create Food": NC + "produces food (30 seconds to cast)",
    "Create Fuel/TL": NC + "turns material into fuel (30 seconds to cast)",
    "Create Mount": "source: the mount's traits are a pony's (p. B460), not in the text; only "
        "a War-Trained mount fights",
    "Create Paper": NC + "creates paper (4 minutes to cast)",
    "Create Plant": NC + "brings forth vegetation",
    "Create Servant": NC + "a servant that cannot fight",
    "Create Spring": NC + "creates or increases a spring (1 minute to cast)",
    "Create Steam": "source: the steam scalds as surrounding fire (pp. B443-444), whose "
        "damage the text does not state",
    "Create Warrior": "needs primitive: summoned or created ally (IQ 10, ST/DX/HT 12, skill 16 "
        "with one weapon; no weapon or armor when created)",
    "Cure Disease": NC + "cures a disease (10 minutes to cast)",
    "Cure Radiation": SOURCE_NC + "cross-reference only (Technological Spells, p. 182)",
    "Dancing Object": NC + "animates an object for repetitive work",
    "Death Vision": "needs primitive: GURPS mental stun (an IQ roll to recover)",
    "Delayed Message": NC + "a message held for a named recipient",
    "Destroy Air": "needs primitive: damage on a failed HT roll (1d-2; 2d to Body of Air "
        "beings)",
    "Destroy Water": NC + "removes water; cannot dehydrate a foe",
    "Detect Magic": NC + "tells whether an object is magical",
    "Disintegrate": NC + "affects inanimate objects only",
    "Distant Blow": "needs primitive: melee weapon with unlimited reach against one subject "
        "(ranged attack modifiers apply)",
    "Distill": NC + "concentrates a liquid",
    "Drain Mana": NC + "makes an area permanently no-mana (1 hour to cast)",
    "Dream Projection": NC + "converses through the subject's dreams",
    "Druid\u2019s Panacea": NC + "heals a subject who rests motionless at the foot of a large "
        "tree for 10 minutes",
    "Dry Spring": NC + "reduces a spring's output",
    "Dye": NC + "changes the colour of unliving material",
    "Earth to Air": NC + "turns earth or stone into air",
    "Echoes of the Past": NC + "plays back past sounds",
    "Elemental": "source: the elemental's capabilities are left to the GM (no statblock to "
        "summon), and it is not under the caster's control",
    "Enlarge Object": NC + "enlarges an object",
    "Essential Air": "needs primitive: fire damage +1 per die inside an area",
    "Essential Earth": NC + "makes earth fertile and its stone or metal stronger",
    "Essential Flame": "source: the flame's damage is Create Fire's, which the text does not "
        "state (+1 damage, +2 to watery creatures)",
    "Essential Food": NC + "makes nutritious food",
    "Essential Fuel/TL": NC + "makes fuel burn ten times as long",
    "Essential Wood": NC + "triples wood's strength and burning time",
    "Explode": "needs primitive: fragmentation damage from a shattered object (p. B414; 1d per "
        "2 energy)",
    "Extend Object": NC + "lengthens an object in one dimension",
    "Extinguish Fire": NC + "puts out fires in an area",
    "Far-Feeling": NC + "feels distant objects by touch",
    "Far-Tasting": NC + "tastes and smells distant objects",
    "Fasten": "needs primitive: binding attack (a rope or chain ties up the subject, resisted "
        "by DX)",
    "Fireproof": "needs primitive: area where fires will not ignite and guns do not work "
        "(5 minutes to cast)",
    "Flash": "needs primitive: blinding attack resisted by HT (blindness and -3 DX by "
        "distance)",
    "Force Dome": "needs primitive: barrier (repels physical force and missile spells)",
    "Forest Warning": NC + "an alarm on an area with plants",
    "Foul Water": NC + "harms only those who drink the water",
    "Freeze": NC + "turns water into ice",
    "Frost": "needs primitive: damage only to flaming creatures (1 point)",
    "Glow": NC + "lights an area",
    "Glue": "source: the surface traps as Rooted Feet (p. 36), whose roll and escape the text "
        "does not state",
    "Great Shapeshift": "needs primitive: alternate form (Morph)",
    "Great Voice": NC + "the subject is heard at a distance",
    "Green Telurgy": NC + "a telepathic line through a plant",
    "Harvest": NC + "crops harvest themselves",
    "Hawk Vision": "needs primitive: Aim maneuver (+1 Accuracy per level after aiming that "
        "many seconds)",
    "Heal Plant": NC + "heals plants",
    "Heat": NC + "heats an object over minutes",
    "Hide": NC + "stealth: Vision and Sense rolls to find a still subject are penalized",
    "Hide Object": NC + "hides a nonliving object in another dimension",
    "Images of the Past": NC + "plays back past images",
    "Independence": NC + "programs a creation or illusion",
    "Invisible Wizard Ear": NC + "an invisible remote ear",
    "Invisible Wizard Eye": NC + "an invisible remote eye",
    "Invoke Fence": NC + "assembles a low fence (2 minutes to cast)",
    "Irradiate": RADIATION + " (rads per hour in an area)",
    "Knot": NC + "a knot that only a password unties",
    "Lend Language": NC + "lends a language for a minute",
    "Lend Skill": "needs primitive: skill level copied from another being (attribute+4 or "
        "skill+4, capped at the caster's skill)",
    "Lend Spell": NC + "hands a running spell to another",
    "Lengthen Limb": NC + "stretches a limb 1 yard per second to reach things",
    "Ley Float": NC + "floats a vehicle along a ley line",
    "Ley Running": NC + "restores running fatigue along a ley line",
    "Ley Vehicle": NC + "propels a vehicle along a ley line",
    "Lighten Burden": NC + "reduces carried weight",
    "Lightning Whip": "needs primitive: weapon created by a spell (1d burning per strike, reach "
        "2 yards per energy)",
    "Machine Speech/TL": SOURCE_NC + "cross-reference only (Technological Spells, p. 176)",
    "Mage-Stealth": NC + "the subject moves silently",
    "Manipulate": NC + "moves objects at a distance",
    "Mapmaker": NC + "draws a map of what the holder perceives",
    "Mature": NC + "ages food quickly",
    "Melt Ice": NC + "turns ice into water",
    "Memorize": NC + "fixes what the caster perceives in memory",
    "Mind-Sending": NC + "one-way thought communication",
    "Mystic Mark": NC + "an invisible mark on the subject",
    "New Spell: Awaken Building/TL": NC + "awakens a building (its hostile actions are not "
        "stated)",
    "Nightingale": NC + "an alarm on a door or floor",
    "Noise": "needs primitive: area penalty to IQ-based skills and spellcasting (-3 or "
        "distraction, the GM's choice)",
    "Odor": NC + "produces a harmless odor",
    "Penetrating Spell": "needs primitive: a spell cast on the next damage spell (armor divisor "
        "2 to 10 or ignoring DR, on a spell's damage packet)",
    "Perfect Illusion": NC + "an illusion of all senses but touch, with no physical effect",
    "Pestilence": NC + "the disease takes its normal course, not apparent for some time "
        "(30 seconds to cast)",
    "Phantom": "source: the phantom's attacks are left to the caster (ST and DX up to the "
        "spell skill; no weapon or damage stated)",
    "Phantom Flame": NC + "imaginary flame that does no real damage",
    "Plant Growth": NC + "a month's plant growth in a minute",
    "Prepare Game": NC + "dresses out a slain animal",
}
VERDICTS.update({("gurps_spell", name): v for name, v in _SPELL_VERDICTS.items()})


# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 3): GURPS Magic spells, Projection through
# Zombie Summoning, three Martial Arts techniques, and the first re-checked
# Enchantment and utility rows, read from each row's full text.
# ---------------------------------------------------------------------------

SPELLS.update({
    # Enchantment: a Defense Bonus on armor, clothing, a shield or a weapon,
    # added to every active defense of the user (a ``defense`` modifier).
    "Deflect": spell(
        dict(time="initial", effects=[_mod("defense", "{db}", group="deflect")]),
        params=("db",), sample=dict(db=1), limits=dict(db=[1, 5]),
        omitted=["an enchanted item: its bonus is active from the start of the fight; the "
                 "enchanting energy (100 to 20,000 by DB) is not charged",
                 "recasting at a higher level"]),
})

SKILL_MOD = "needs primitive: GURPS skill modifier"
BARRIER = "needs primitive: barrier"
_SPELL_VERDICTS_3 = {
    "Projection": NC + "the caster's insubstantial viewpoint can only perceive; his body is "
        "catatonic",
    "Protect Animal": "needs primitive: area protection limited to one kind of animal (DB +3 "
        "and DR 5; 1 minute to cast)",
    "Pull": "needs primitive: forced movement toward a point (ST twice the energy, -1 per "
        "yard, resisted by a Quick Contest of ST each second)",
    "Purify Air": NC + "removes impurities and gas from the air",
    "Purify Earth": NC + "purifies soil (30 seconds to cast)",
    "Quick March": NC + "doubles long-distance travel speed; no effect on Move in combat",
    "Rain": NC + "creates or prevents an inch of rain (1 minute to cast)",
    "Rain of Nuts": SKILL_MOD + " on everyone in an area (-1 to skill, including combat and "
        "spellcasting; -2 at double cost) and a visibility penalty to missiles by distance",
    "Raise Cone of Power": NC + "an energy reserve raised by an hours-long ceremony",
    "Rapid Journey": NC + "a teleport with an immediate return (as Teleport; travel)",
    "Recall": NC + "recalls a forgotten fact",
    "Relieve Addiction": NC + "replaces a daily dose of a drug",
    "Relieve Madness": NC + "relieves a Delusion, Phobia or Compulsion for 10 minutes",
    "Relieve Paralysis": NC + "temporary use of crippled limbs (10 seconds to cast; the "
        "penalties are left to the GM)",
    "Remember Path": NC + "the subject remembers any path he treads",
    "Remove Contagion": NC + "sterilizes an area of disease agents",
    "Repel (Animal)": "needs primitive: area that expels animals of one kind (Quick Contest "
        "of the caster's skill against the animal's ST each second)",
    "Repel Hybrids": "needs primitive: area that expels hybrids (Quick Contest of the "
        "caster's skill against the beast's ST each second)",
    "Repel Spirits": "needs primitive: area that expels spirits and insubstantial beings "
        "(Regular Contest of Will against the caster's skill)",
    "Reshape": NC + "molds inanimate material by hand; weapons the subject wields do half "
        "damage (a drawback of the spell)",
    "Resilient Vegetation": NC + "protects plants of chosen species (1 minute to cast)",
    "Resist Disease": NC + "Immunity to Disease for an hour",
    "Resist Poison": "needs primitive: immunity to poisons",
    "Restore": NC + "makes a broken object look whole",
    "Restore Hearing": NC + "temporarily restores lost hearing",
    "Restore Mana": NC + "restores mana to a no-mana zone",
    "Restore Memory": NC + "restores one forgotten fact or skill",
    "Restore Sight": NC + "temporarily restores lost sight",
    "Restore Speech": NC + "temporarily restores lost speech",
    "Resurrection": NC + "brings the dead back to life at 0 HP and FP (2 hours to cast)",
    "Rider Within": NC + "the caster senses through an animal",
    "Rive": NC + "affects inanimate objects only",
    "Scents of the Past": NC + "plays back past scents",
    "Scry Gate": NC + "sees through a gate",
    "Season": NC + "seasons food",
    "See Secrets": NC + "hidden things stand out in the subject's vision",
    "Sense Observation": NC + "alerts the caster to spying on an area",
    "Shade": NC + "an invisible parasol against sun and heat",
    "Shape Darkness": NC + "moves darkness made by other spells and reshapes shadows",
    "Shape Fire": "source: the shaped flame's damage is its fire's, which the text does not "
        "state (half damage spread over twice the area)",
    "Shape Plant": "needs primitive: damage to a foe's weapon (2d to wooden weapons, Striking "
        "at Weapons)",
    "Shape Water": BARRIER + " (a wall of water that stops fire attacks and Fireballs)",
    "Shatter": NC + "affects inanimate objects only",
    "Shatterproof": NC + "makes an object resistant to breakage",
    "Shrink Object": NC + "shrinks an object",
    "Silence": "needs primitive: area in which no one hears and spoken spells fail",
    "Simple Illusion": NC + "a visual image with no physical effect",
    "Slow Fire": "needs primitive: fire damage reduced by a fraction, and Slow on fire "
        "beings",
    "Small Vision": NC + "microscopic vision; its only combat term is -2 to the subject's own "
        "melee attacks while it lasts",
    "Snow": NC + "creates or prevents snow",
    "Snow Shoes": NC + "crosses ice and snow without penalty",
    "Soilproof": NC + "keeps the subject clean",
    "Spark Storm": "needs primitive: a lightning strike on one random victim in an area "
        "each turn, inside a Windstorm (knockdown and DX penalties)",
    "Spying Blossom": NC + "a flower transmits what it perceives",
    "Steal Beauty": NC + "transfers appearance levels",
    "Steal Power/TL": NC + "restores FP from a battery",
    "Stench": "needs primitive: suffocation, and a once-a-minute HT roll against 1d in a gas "
        "cloud",
    "Stone to Flesh": NC + "reverses Flesh to Stone (5 seconds to cast)",
    "Stop Power": NC + "powered devices stop working",
    "Storm": NC + "creates or dispels a storm whose effects the GM decides",
    "Summon Demon": "source: the demon's statistics are left to the GM (no statblock to "
        "summon; 5 minutes to cast)",
    "Summoning/TL": NC + "calls a machine, which does not attack",
    "Sunlight": "needs primitive: sunlight area (its harm to sunlight-susceptible beings is "
        "their own trait's, not stated)",
    "Suspend Mana": NC + "makes an area no-mana (10 minutes to cast)",
    "Swim": NC + "swimming at full Move; removes underwater combat penalties",
    "Telecast": NC + "casts spells through a distant Wizard Eye (1 minute to cast)",
    "Telepathy": NC + "two-way thought communication",
    "Teleport Shield": NC + "penalizes teleporting into or out of an area",
    "Toughen": NC + "raises an object's DR; no effect on armor",
    "Toxic Plant": "needs primitive: affliction trap (a plant's vapor resisted by HT; 1 "
        "minute to cast)",
    "Trace": NC + "the caster knows where the subject is",
    "Transfer Water": NC + "moves water between two places",
    "Transform Body": "needs primitive: alternate form (another race's physical traits)",
    "Transparency": NC + "makes an object transparent",
    "Trapped Light": "needs primitive: blinding attack resisted by HT (a trap released when "
        "the object is cracked)",
    "Umbrella": NC + "keeps rain off",
    "Utter Dome": BARRIER + " (Force Dome and Pentagram combined)",
    "Walk Through Water": NC + "passes through water and ice",
    "Walk on Water": NC + "Walk on Liquid",
    "Wall of Light": "needs primitive: wall that blocks line of sight both ways",
    "Wall of Lightning": "needs primitive: wall that damages those crossing or touching it "
        "(1d-1 burning per 2 energy each turn)",
    "Wall of Silence": NC + "sound does not pass a wall; spells are unaffected",
    "Wall of Wind": "needs primitive: wall that penalizes missiles per yard crossed (-10) "
        "and knocks back those within it (2d)",
    "Warm": NC + "raises the air temperature (1 minute per application)",
    "Warmth": NC + "protection from cold weather; none from cold attacks",
    "Watchdog": NC + "warns of hostile intruders",
    "Water to Wine": NC + "turns water into wine",
    "Weaken": NC + "affects inanimate objects only",
    "Weather Dome": NC + "repels bad weather",
    "Windstorm": "needs primitive: knockdown roll each second (ST) with -5 to DX-based skills "
        "and -10 per yard to ranged attacks through the storm",
    "Wizard Ear": NC + "a remote ear",
    "Wizard Eye": NC + "a remote eye",
    "Wizard Hand": NC + "a remote hand with ST 2 that cannot strike",
    "Wizard Mouth": NC + "a remote mouth that cannot bite",
    "Wizard Nose": NC + "a remote nose",
    "Woodfall": "source: spell range not stated (1d-3 crushing +2 per pound, from a plant "
        "part directly over the subject)",
    "Zombie": "source: the zombie's abilities are left to the GM (no statblock to summon; 1 "
        "minute to cast)",
    "Zombie Summoning": NC + "calls the nearest zombie, which neither attacks nor obeys",
    # Re-checked rows (their class verdict named a combat term in the text).
    "Accuracy": SKILL_MOD + " (+1 to +3 weapon skill from an enchanted weapon)",
    "Air Vision": NC + "sees through smoke, fog and dust",
    "Aura": NC + "Information spell (a glowing aura shows the subject's nature)",
    "Beast Seeker": NC + "Information spell (finds an animal)",
    "Beast Summoning": NC + "calls an animal, which stays without attacking",
    "Beast-Rouser": NC + "worsens an animal's reaction rolls",
    "Bright Vision": "needs primitive: immunity to blinding (Flash and Vision-based attacks)",
    "Cloud-Vaulting": NC + "travel of 100 miles per casting",
    "Cloud-Walking": NC + "walks on clouds",
    "Colors": NC + "changes the colour of a light",
    "Converse": NC + "a private conversation",
    "Create Ice": NC + "creates ice or snow",
    "Create Water": NC + "creates water; cannot drown a foe",
    "Decay": NC + "rots food",
    "Defending Shield": "needs primitive: Block-only bonus (+1 to +3 to Block from an "
        "enchanted shield)",
    "Earth to Water": "source: the mud's effect on those bogged down in it is not stated",
    "Encrypt": NC + "makes writing unreadable",
    "Essential Acid": "source: triple the damage of ordinary acid, whose damage the text "
        "does not state",
}
VERDICTS.update({("gurps_spell", name): v for name, v in _SPELL_VERDICTS_3.items()})
_TA = ("needs primitive: GURPS hit-location attack (a Targeted Attack buys off the hit "
       "location penalty; the engine has no GURPS hit locations)")
VERDICTS.update({
    ("gurps_technique", "Close Combat \u2013 Ranged"): "needs primitive: close-combat Bulk "
        "penalty for ranged weapons (the technique buys it off)",
    ("gurps_technique", "TA \u2013 Grab, Strike, or Throw"): _TA,
    ("gurps_technique", "TA \u2013 Grapple"): _TA,
})


# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 4): re-checked GURPS Magic spells (Essential
# Water to Youth) and Basic Set traits (360-degree Vision to Klutz), each read
# from the row's full text after the no-combat screen found a combat term.
# ---------------------------------------------------------------------------

SPELLS.update({
    # Enchantments on armor and weapons, active from the start of the fight
    # (as Deflect); the enchanting energy is not charged.
    "Fortify": spell(
        dict(time="initial", effects=[_mod("dr", "{dr}", group="fortify")]),
        params=("dr",), sample=dict(dr=1), limits=dict(dr=[1, 5]),
        omitted=["an enchanted suit of armor or clothing: its DR bonus is active from the "
                 "start of the fight; the enchanting energy (50 to 8,000 by bonus) is not "
                 "charged",
                 "piece-by-piece armor (a fraction of the cost for one location): the "
                 "engine applies the bonus to every strike",
                 "recasting at a higher level"]),
    "Puissance": spell(
        dict(time="initial", effects=[_mod("bonus", "{plus}", group="puissance")]),
        params=("plus",), sample=dict(plus=1), limits=dict(plus=[1, 3]),
        omitted=["an enchanted weapon: its damage bonus is active from the start of the "
                 "fight; the enchanting energy (250 to 5,000 by bonus; /10 for a missile, x2 "
                 "for a missile weapon) is not charged",
                 "the bonus applies to every attack of the sheet, the enchantment to one weapon",
                 "recasting at a higher level"]),
})

SEES = "needs primitive: a sense granted by a rule (the engine's sight senses are card fields)"
FACING = "needs primitive: facing (attacks from the sides and rear)"
SELF_CONTROL = "needs primitive: self-control roll that costs the turn"
_SPELL_VERDICTS_4 = {
    "Essential Water": NC + "puts out fire and quenches thirst",
    "Fast Fire": "source: multiplies an existing fire's damage, which the text does not "
        "state (Great Haste on fire beings)",
    "Gift of Letters": NC + "grants literacy for a minute",
    "Halt Aging": NC + "stops aging for a month",
    "Hide Thoughts": "needs primitive: Quick Contest a mind-reading or thought-control "
        "ability must win before the subject's own resistance roll",
    "Hold Breath": "needs primitive: immunity to inhaled gas and suffocation (Doesn't "
        "Breathe)",
    "Identify Plant": NC + "Information spell (a plant's species and properties)",
    "Illusion Shell": NC + "an illusion over an object; the object's own damage is unchanged",
    "Infravision": SEES + " (Infravision; does not reveal invisible beings)",
    "Know Illusion": NC + "Information spell (whether the subject is an illusion)",
    "Know Location": NC + "Information spell (the caster's geographical location)",
    "Lesser Wish": "needs primitive: the wearer names the result of one die roll",
    "Ley Supply": NC + "raises a ley line's Intensity",
    "Light Tread": NC + "leaves no tracks and sets off no pressure plates",
    "Metal Vision": NC + "sees through metal",
    "Minor Conduct Power/TL": NC + "the caster carries electrical power (the HP loss is "
        "from overloading himself)",
    "Minor Draw Power/TL": NC + "draws spell energy from electrical power",
    "Mirror": "needs primitive: a reflector's burning damage every 10 seconds (1 per yard "
        "of radius, in sunlight, at the GM's option)",
    "Monk\u2019s Banquet": NC + "a day without food or water",
    "Musical Scribe": NC + "an animated pen writes down music",
    "New Spell: Detect Raw Magic": NC + "Information spell (finds Raw Magic)",
    "Night Vision": SEES + " (Night Vision 9; blind in utter darkness)",
    "Plant Form": NC + "the caster becomes a plant that cannot move, attack or cast "
        "spoken spells",
    "Plant Vision": NC + "sees through vegetation",
    "Plastic Vision": NC + "sees through plastic",
    "Poison Food": NC + "poisons a meal; the poison acts when it is eaten",
    "Purify Food": NC + "removes poison and decay from food",
    "Rear Vision": FACING + " (360-degree Vision)",
    "Rejuvenate Plant": NC + "revives a dead or dying plant",
    "Repel (Ethical Category)": "needs primitive: repulsion of beings of one ethical "
        "alignment (ST worth of repulsion, as Repel)",
    "Resist Pressure": NC + "Pressure Support or Vacuum Support",
    "Resist Radiation": RADIATION + " (a Protection Factor against it)",
    "Rider": NC + "rides a creature as a trained mount",
    "Scroll": "source: the scroll casts another spell (that row's rule) at twice its "
        "casting time; the scroll itself states no effect",
    "See Invisible": SEES + " (sees invisible beings)",
    "Seek Machine/TL": NC + "Information spell (finds machinery)",
    "Seek Magic": NC + "Information spell (finds magic)",
    "Sense Danger": NC + "Information spell (warns of nearby danger)",
    "Sense Emotion": NC + "reads a subject's emotions and loyalty",
    "Shape Light": NC + "shapes and bends light",
    "Slow Fall": NC + "falls at 1 yard per second without falling damage",
    "Soul Stone": "needs primitive: automatic HT death checks while a hidden object "
        "survives (immunity to disease, poison and aging)",
    "Sound Vision": SEES + " (Scanning Sense (Sonar))",
    "Spectrum Vision": NC + "sees the whole electromagnetic spectrum",
    "Speed Spell Arrow": "needs primitive: a spell stored in an arrow (Spell Arrow), whose "
        "arming time this halves",
    "Stop Paralysis": "needs primitive: ends paralysis from any source (a resistance roll "
        "against an ongoing spell)",
    "Stop Spasm": "needs primitive: ends a seizure from any source",
    "Sure": "source: damaged row: the text under this heading (GURPS Magic p. 127) is the "
        "tail of Pentagram and Suspend Curse; there is no spell named Sure",
    "Suspend Enchantment": NC + "suppresses an item's enchantment for an hour",
    "Test Food": NC + "Information spell (whether food is safe)",
    "Touch": NC + "a light touch that only attracts attention",
    "Vigil": NC + "a night without sleep",
    "Voices": NC + "produces voices or music",
    "Walk Through Wood": NC + "passes through wood",
    "Walk on Air": NC + "Walk on Air (movement)",
    "Youth": NC + "removes a year of age",
}
VERDICTS.update({("gurps_spell", name): v for name, v in _SPELL_VERDICTS_4.items()})
_TRAIT_VERDICTS_4 = {
    "360\u00b0 Vision": FACING + " (no defense penalty from the sides or rear; -2 to hit "
        "there)",
    "Absolute Timing": NC + "an accurate mental clock",
    "Acute Taste and Smell": NC + "a bonus to notice tastes and smells",
    "Alcoholism": NC + "an addiction",
    "Allies": NC + "an NPC companion's cost and frequency of appearance (the ally fights "
        "from its own sheet)",
    "Alternate Identity": NC + "a second legal or illegal identity",
    "Ambidexterity": "needs primitive: off-hand penalty (-4 DX), which this removes",
    "Amnesia": NC + "lost memory",
    "Animal Empathy": NC + "reads animals' emotions",
    "Appearance": NC + "reaction modifiers only",
    "Arm DX": NC + "DX for tasks with one arm; combat skills do not benefit",
    "Artificer": NC + "a talent for building and repair skills",
    "Bad Back": "needs primitive: HT roll after an attack or defense roll of 17 or 18, "
        "with DX and IQ penalties on a failure",
    "Bad Sight": SKILL_MOD + " (-2 to melee, double range for ranged attacks; -3 DX in "
        "close combat when farsighted)",
    "Bestial": NC + "animal behavior",
    "Cannot Learn": NC + "cannot improve with earned points",
    "Catfall": NC + "less falling damage",
    "Channeling": NC + "spirits speak through a trance",
    "Charitable": NC + "a self-control roll to refuse help",
    "Chronic Depression": NC + "a self-control roll to act",
    "Chronic Pain": "needs primitive: a daily pain bout (frequency roll) with DX and IQ "
        "penalties",
    "Chronolocation": NC + "always knows the absolute time",
    "Claim to Hospitality": NC + "lodging and aid from a group",
    "Clairsentience": NC + "displaced senses",
    "Clinging": NC + "walks on walls and ceilings",
    "Compartmentalized Mind": "needs primitive: an extra mental maneuver each turn "
        "(concentrate on a spell while attacking)",
    "Compulsive Behavior": NC + "a habit indulged daily",
    "Confused": SELF_CONTROL + " (Do Nothing each turn, -10 in battle; defends and "
        "counterattacks an attacker)",
    "Congenial": NC + "prefers group action",
    "Contacts": NC + "an information source",
    "Cybernetics": NC + "implants are bought as their equivalent traits (each its own row)",
    "Decreased Time Rate": "needs primitive: a turn only every second second",
    "Deep Sleeper": NC + "sleeps through disturbances",
    "Dependency": NC + "HP loss over minutes to weeks without a substance",
    "Dependents": NC + "an NPC to protect",
    "Detect": NC + "senses a substance",
    "Digital Mind": "needs primitive: immunity to telepathic powers and to spells that "
        "affect living minds",
    "Divine Curse": NC + "a curse taking the form of another trait (each its own row) or a "
        "commandment",
    "Doesn\u2019t Breathe": "needs primitive: immunity to inhaled toxins, choking and "
        "strangulation",
    "Dominance": NC + "infection that turns the victim over 2d days; control is bought as "
        "an Ally",
    "Draining": NC + "2 HP lost once a day",
    "Dread": "needs primitive: compelled movement away from a substance within a radius "
        "(helpless if it cannot)",
    "Duty": NC + "an obligation",
    "Electrical": "needs primitive: unconsciousness on a critical hit by an electrical "
        "attack (and vulnerability to attacks only on Electrical)",
    "Enemies": NC + "an NPC adversary's cost and frequency of appearance",
    "Enhanced Move": "needs primitive: a target's speed in the ranged speed/range modifier "
        "(top speed on straight courses only; no effect on Move or Dodge)",
    "Epilepsy": "needs primitive: HT roll under stress against a seizure that costs 1d "
        "minutes and 1d FP",
    "Extra Legs": NC + "keeps moving after losing a leg; the kick is the normal kick",
    "Fanaticism": "needs primitive: conditional resistance bonus (+3 Will against mind "
        "control only when failure would betray the cause)",
    "Frightens Animals": NC + "reaction penalties with animals",
    "Fur": NC + "prevents sunburn; DR and other traits are bought separately",
    "G-Experience": NC + "less penalty in other gravity",
    "Gluttony": NC + "a self-control roll against food",
    "Honesty": NC + "obeys the law",
    "Horizontal": "needs primitive: kick damage -1 per die and a two-hex body",
    "Increased Life Support": NC + "logistical requirements",
    "Indecisive": SELF_CONTROL + " (each second in combat until the subject decides)",
    "Infravision": SEES + " (no darkness penalty against heat-emitting targets; +2 to spot "
        "them)",
    "Insomniac": NC + "lost sleep",
    "Intuition": NC + "the GM steers a choice",
    "Jumper": NC + "travel through time or to parallel worlds",
    "Klutz": NC + "a daily DX roll against blunders",
}
VERDICTS.update({("gurps_trait", name): v for name, v in _TRAIT_VERDICTS_4.items()})

# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 5): the Salamander familiar's bite, and named
# verdicts for the rest of the Basic Set traits, the creatures whose only
# attacks are afflictions, bindings, auras or fatigue attacks, the Ultra-Tech
# split-DR armor, and seven spells.
# ---------------------------------------------------------------------------
CREATURES["Salamander"] = dict(
    attacks=[_bite("Bite or Claw", 14, 1, -4, "cut",
                   notes=["skill is the statblock's Bite or Claw (14)"])],
    omitted=["Flaming Aura: 2d burning to anyone who touches the salamander or whom it "
             "touches (Aura, Selective Effect): needs primitive: aura damage on contact",
             "DR 20 against heat and fire only: needs primitive: DR against one damage type"])

FRIGHT = "needs primitive: fright check"
DARK = "needs primitive: GURPS darkness penalty to combat"
_TRAIT_VERDICTS_5 = {
    "Lecherousness": NC + "a self-control roll against making a romantic pass",
    "Legal Immunity": NC + "exemption from ordinary law",
    "Light Sleeper": NC + "a HT roll to fall asleep; wakes at nearby activity",
    "Lightning Calculator": NC + "instant mental arithmetic",
    "Likes": NC + "a preference (quirk)",
    "Maintenance": NC + "periodic skilled care to avoid HT loss",
    "Medium": NC + "perceives and calls spirits, with no power to control them",
    "Metabolism Control": "needs primitive: GURPS bleeding roll (+1 per level to HT rolls "
        "against bleeding; the deathlike trance is out of combat)",
    "Microscopic Vision": NC + "magnification of objects within 1 foot",
    "Mimicry": NC + "imitates sounds and voices (no stunning or deafening, stated)",
    "Mind Reading": NC + "reads surface thoughts (Quick Contest of IQ vs. Will)",
    "Mind Shield": "needs primitive: resistance bonus against telepathic abilities and "
        "Communication and Empathy or Mind Control spells (+level to IQ or Will)",
    "Mindlink": NC + "automatic telepathic contact with named people",
    "Mistaken Identity": NC + "mistaken for someone else",
    "Mundane Background": NC + "no supernatural skills or equipment",
    "Neutered": NC + "immune to seduction",
    "Sexless": NC + "immune to seduction",
    "Night Blindness": DARK + " (double the usual penalty, at least -3; blind at -5 or "
        "worse)",
    "Night Vision": SEES + " (ignores -1 of darkness penalty per level, up to 9; none in "
        "total darkness)",
    "Nightmares": "needs primitive: a morning self-control roll whose failure costs 1 FP "
        "and, on 17 or 18, -1 to all skill and Perception rolls for the day",
    "Nocturnal": "needs primitive: paralysis and coma while the sun is above the horizon",
    "Non-Iconographic": NC + "cannot process symbols, maps or runes",
    "Numb": "needs primitive: Ham-Fisted penalty on hand-eye-coordination tasks "
        "(one level, unless the task takes twice as long)",
    "Oracle": NC + "reads omens once a day",
    "Patrons": NC + "an NPC patron's cost and frequency of appearance",
    "Payload": NC + "carries cargo inside the body",
    "Peripheral Vision": FACING + " (melee into side hexes; no defense penalty from the "
        "sides, -2 from the rear)",
    "Permeation": NC + "moves through a solid material at Basic Move",
    "Phantom Voices": FRIGHT + " (Disturbing voices may force one) and a Will roll "
        "against Diabolical voices' orders, both at the GM's discretion",
    "Plant Empathy": NC + "senses plants' health; Empathy with sentient plants",
    "Pressure Support": NC + "survives high pressure",
    "Psi Static": "needs primitive: immunity to psionic abilities",
    "Puppet": NC + "an Ally or Dependent who cannot resist the owner's Possession",
    "Quadriplegic": "needs primitive: no movement or manipulation (Paraplegic and No "
        "Manipulators)",
    "Radiation Tolerance": RADIATION + " (divides the effective dose)",
    "Rapier Wit": "needs primitive: GURPS mental stun (a free-action Quick Contest of "
        "Public Speaking vs. Will)",
    "Recovery": "needs primitive: unconsciousness duration (all times divided by 60)",
    "Reduced Consumption": NC + "less food and water",
    "Reprogrammable": NC + "obeys programming from a master",
    "Reputation": NC + "reaction modifiers only",
    "Restricted Diet": NC + "a rare food or fuel",
    "Restricted Vision": FACING + " (a narrower arc: side hexes become back hexes, or "
        "only the front hexes are seen)",
    "Scanning Sense": SEES + " (Scanning Sense: ignores darkness penalties in combat)",
    "Sealed": "needs primitive: immunity to corrosive and toxic contact agents",
    "Secret": NC + "a hidden fact",
    "See Invisible": SEES + " (sees invisible beings)",
    "Self-Destruct": NC + "rapid aging after the aging threshold",
    "Semi-Upright": NC + "posture and gait",
    "Shtick": NC + "no combat or reaction bonus (stated)",
    "Slave Mentality": "needs primitive: an IQ-8 roll before any action that is not an "
        "order or routine",
    "Sleepwalker": NC + "walks in sleep",
    "Sleepy": NC + "sleeps more than the human norm",
    "Snatcher": NC + "snatches a small item from a parallel world (10 seconds' "
        "concentration)",
    "Social Stigma": NC + "reaction modifiers and social limits only",
    "Speak With Animals": NC + "converses with animals",
    "Squeamish": "needs primitive: self-control roll (as a Phobia of vermin, gore and "
        "filth; Fright Check on a failure)",
    "Super Jump": "needs primitive: a slam at jumping Move (and jump distance x2 per "
        "level)",
    "Susceptible": "needs primitive: HT-roll penalty against disease or poison",
    "Telecommunication": NC + "long-distance communication",
    "Telescopic Vision": "needs primitive: Accuracy from Aim (+1 per level, Aiming for "
        "seconds equal to the bonus)",
    "Temperature Tolerance": NC + "a wider comfort zone; no resistance to fire or ice "
        "attacks (stated)",
    "Terminally Ill": NC + "death within a set time",
    "Timesickness": "needs primitive: stun after teleportation (HT roll; hours on a failure)",
    "Trained By A Master": "needs primitive: halved Rapid Strike and multiple-parry "
        "penalties",
    "Trickster": NC + "a daily self-control roll to trick a dangerous subject",
    "Ultravision": NC + "+2 to Vision, Forensics, Observation and Search rolls in UV light",
    "Uncontrollable Appetite": NC + "a self-control roll to feed and to stop feeding",
    "Universal Digestion": NC + "digests any nontoxic protein",
    "Unusual Biochemistry": NC + "drugs for humans have unpredictable effects",
    "Vacuum Support": NC + "immune to vacuum",
    "Vibration Sense": SEES + " (Vibration Sense: locates objects and foes by a Sense roll)",
    "Visualization": NC + "useless in combat (stated)",
    "Walk on Air": NC + "walks on air at ground Move",
    "Walk on Liquid": NC + "walks on liquid at ground Move",
    "Weakness": NC + "1d HP lost per 1 to 30 minutes near a substance",
    "Wild Talent": "needs primitive: a once-per-session roll of an unlearned skill at its "
        "attribute",
    "Wounded": "needs primitive: a targetable wound (-7 to hit; wounding multiplier 1.5)",
    "Xenophilia": FRIGHT + " (a bonus to Fright Checks against strange creatures) and a "
        "self-control roll on meeting them",
    "Zeroed": NC + "no official records",
}
VERDICTS.update({("gurps_trait", name): v for name, v in _TRAIT_VERDICTS_5.items()})

AFFLICTION = "needs primitive: affliction"
_CREATURE_VERDICTS_5 = {
    "Acidriad": "needs primitive: armor divisor (Bite 1d+1 cut, armor at half DR, with a "
        "1d corrosion follow-up) and a three-shots-a-day pool on a creature card (2d "
        "corrosion spit, 10 yards, after a second priming the gland)",
    "Acóatl": AFFLICTION + " (Stunning Venom: Daze, resisted by HT-2) and a "
        "constriction attack whose damage the statblock does not print",
    "Beetle, Grappling": "needs primitive: cone attack (Acid Spray 1d corrosion, 1-yard "
        "cone) and binding attack (Binding 10, Engulfing)",
    "Fideal": "needs primitive: binding attack (Entangle: Binding 13, melee)",
    "Household Guardian": AFFLICTION + " (Petty Curse of Protection: Will-resisted "
        "malediction that dazes) and possession",
    "Ice Thrower": "needs primitive: fatigue damage (Ice Stream: Fatigue Attack 1d jet, "
        "resisted by HT, 8/day)",
    "Major Ghost": AFFLICTION + " (Finger of Doom: Will-resisted malediction that "
        "paralyzes) and possession",
    "Pangolin": "needs primitive: damage to an attacker that strikes or grapples it "
        "(Spines, scales 1d-3 cut) and affliction (Spray: Bad Smell, resisted by HT)",
    "Predator Weed": "needs primitive: binding attack (Ensnare: Binding 10 jet) and aura "
        "damage on contact (Weed Bed: 2d corrosion)",
    "Sand Wraith": "needs primitive: area innate attack (Sandstorm: 2d cutting emanation, "
        "2-yard area, only while its Control is active)",
    "Spirit Of Place": "needs primitive: binding attack (Entangling Ground: ST 15 binding, "
        "8-yard radius), affliction (Mental Mirages) and possession",
    "Syphon": "needs primitive: fatigue damage (Siphon: Fatigue Attack 1d-1, cyclic) and "
        "affliction (Numb follow-up)",
    "Trantid": "needs primitive: contact damage and DR that rise as it nears water (1d-3 "
        "burning and +1 DR up to 2d and +6) and a gaze Quick Contest of Will that "
        "mentally stuns",
    "Worm, Ice": "source: Bite damage type not printed (2d+4, Reach C, 1-2); the Cold "
        "Aura (Numb affliction) and Cold Breath (2d fatigue cone) need primitives",
}
VERDICTS.update({("gurps_creature", name): v for name, v in _CREATURE_VERDICTS_5.items()})

SPLIT_DR = ("needs primitive: split DR (the Ultra-Tech armor table's {}: the lower value "
            "against crushing; flexible, marked *)")
_SPLIT = {"Monocrys": "24/8", "Nanoweave": "18/6", "Reflex": "12/4"}
_GLOVES = {"Monocrys": "12/4", "Nanoweave": "9/3", "Reflex": "6/2"}
for _mat, _dr in _SPLIT.items():
    for _piece in ("Bodysuit", "Jacket", "Suit", "Trousers", "Vest"):
        VERDICTS[("gurps_gear", f"{_mat} {_piece}")] = SPLIT_DR.format(_dr)
    VERDICTS[("gurps_gear", f"{_mat} Gloves")] = SPLIT_DR.format(_GLOVES[_mat])

VERDICTS.update({("gurps_spell", name): v for name, v in {
    "Air Jet": "needs primitive: knockback-only damage (2d knockback per energy; injury "
        "only to vaporous beings and swarms)",
    "Alertness": "needs primitive: Sense roll modifier (+1 per 2 energy, up to +5)",
    "Ball of Lightning": "needs primitive: guided floating missile that explodes on "
        "command or contact (1d-1 burning per 2 energy within 1 yard, divided by 3x "
        "distance beyond)",
    "Blackout": DARK + " (total darkness in the area, B394; engine clouds are d20 "
        "concealment)",
    "Blade of Grass": "source: the weapon takes its type's weapon-table stats, which the "
        "row does not print (knife to greatsword by blade length)",
    "Bladeturning": "needs primitive: a Quick Contest against each blade attacker's DX "
        "that turns the hit to crushing damage and unreadies the weapon",
    "Bless": "needs primitive: die-roll modifier (+1 to +3 to all the subject's rolls) that "
        "ends when it averts one serious danger, at the GM's choice",
}.items()})

# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 6): Great Healing converts; named verdicts for
# the GURPS Magic spells Block to Wisdom and the Basic Set traits
# Absent-Mindedness to Chauvinistic, each read from the row's full text.
# ---------------------------------------------------------------------------
SPELLS.update({
    # Regular, 1 minute to cast, 20 energy: restores all missing HP.
    "Great Healing": spell(
        dict(time=MAIN, manual=True, fatigue=20, seconds=60,
             effects=[dict(op="native_check", skill="{level}",
                           effects=[dict(op="heal", value="{hp}")])]),
        params=("level", "hp"), sample=dict(level=12, hp=10), limits=dict(hp=[1, 200]),
        omitted=["heals the subject's whole HP score: hp is the subject's HP (healing is "
                 "capped at the maximum, so every missing HP returns)",
                 "1 minute to cast: 60 engine turns",
                 "once per day per subject", "no cure for disease, poison or crippling",
                 "Physician 15+ softens a critical failure"]),
})

SINGLE_DEFENSE = "needs primitive: a bonus to one defense roll or against one attack"
FOOTING = "needs primitive: knockdown and footing"
BLINDING = "needs primitive: blinding attack resisted by HT"
ATTRIBUTE = "needs primitive: GURPS attribute modifier"
FP_POOL = "needs primitive: FP pool (the engine counts fatigue without a pool)"
IMMUNE = ("needs primitive: damage-type immunity granted by a rule (resistance is a card "
          "field)")
SIZE = "needs primitive: size change"
VERDICTS.update({("gurps_spell", name): v for name, v in {
    "Block": SINGLE_DEFENSE + " (Blocking: +1 DB per energy, up to 5, for one defense "
        "roll; not cumulative with Shield)",
    "Capturing Vines": "needs primitive: binding attack (Area: Binding 15, Environmental, "
        "Persistent; from the ground only foot parries or Dodge-3; 4 seconds to cast)",
    "Climbing": NC + "+2 Climbing skill per energy (1 to 3)",
    "Create (Air) Elemental": "needs primitive: summoned ally built to order (the caster "
        "alters the elemental template; casting seconds equal its character points)",
    "Create Animal": "needs primitive: summoned ally of any familiar species (no statblock "
        "in the row; seconds to cast equal the cost, 2 x (1 + SM))",
    "Create Object": NC + "creates a simple object (2 energy and 1 second per 5 lb.)",
    "Curse": "needs primitive: die-roll modifier (-1 to -3 to all the subject's rolls) that "
        "ends after one notable success, at the GM's choice (2, 4 or 6 seconds to cast)",
    "Darkness": DARK + " (pitch darkness in the area: attacks into it are penalized, "
        "attacks out of it are not, B394; Dark Vision sees through)",
    "Deathtouch": "needs primitive: melee touch spell whose damage ignores DR (1d per "
        "energy, 1 to 3; affects the undead)",
    "Deflect Energy": "needs primitive: blocking spell limited to energy attacks (beams, "
        "Fireball, Lightning; cost 1; counts as a parry)",
    "Devitalize Air": "needs primitive: suffocation (FP loss, B436) in an area of "
        "unbreathable air",
    "Duplicate": NC + "copies a held object (3 energy and 1 second per 5 lb.)",
    "Earthquake": FOOTING + " (DX roll, or DX-3 for a severe quake, each second to keep "
        "one's feet; 30 seconds to cast)",
    "Enlarge": SIZE + " (ST, HP and Basic Move x1.5 per +1 SM, +1 DR per 2 SM; 5 seconds "
        "to cast)",
    "Ethereal Body": "needs primitive: insubstantial state (immune to physical attacks "
        "and most magic, cannot wield weapons, -5 to spells; 30 seconds to cast)",
    "Final Rest": NC + "protects a corpse from necromancy (cast ceremonially, 10 minutes)",
    "Fire Cloud": "needs primitive: burning damage that armor protects against (1 per "
        "second per energy of base cost, 1 to 5; 1 to 5 seconds to cast)",
    "Fog": "needs primitive: area that blocks vision (one yard of fog blocks sight) and "
        "takes 1 damage per yard from a crossing Fireball",
    "Force Wall": BARRIER + " (4 yards high, 2 energy per yard of length; physical forces "
        "and missile spells cannot cross)",
    "Forest Defense": SINGLE_DEFENSE + " (Blocking: DR 3 per energy, 1 to 3, from plants "
        "within 2 yards)",
    "Freedom": SKILL_MOD + " (+1 per 2 energy, up to +5, to rolls to avoid or break "
        "grapples and to resist Glue, Levitation or Paralysis)",
    "Gloom": DARK + " (torchlight to total darkness by base cost; light sources still "
        "work; lasts 2d days)",
    "Grace": ATTRIBUTE + " (+1 DX per 4 energy, up to +5: DX-based skills and Basic Speed)",
    "Grease": FOOTING + " (DX-2 per yard moved or fall) and a GURPS skill penalty in an "
        "area (-3 to melee and active defenses, -2 to other physical skills)",
    "Great Haste": "needs primitive: extra maneuver per turn (one level of Altered Time "
        "Rate for 10 seconds; the subject loses 5 FP at the end)",
    "Hardiness": SINGLE_DEFENSE + " (Blocking: +1 DR per energy, up to 5, against one "
        "attack; not cumulative with Armor)",
    "Hold Fast": "needs primitive: knockback (Blocking: negates 1 yard of knockback per "
        "energy)",
    "Ice Slick": FOOTING + " (DX-2 per yard or fall) and a GURPS skill penalty in an area "
        "(-3 to melee and active defenses, -2 to other physical skills; 2 seconds per "
        "yard to cast)",
    "Icy Breath": "source: range and damage type not printed (1d+1 per energy, 1 to 4; "
        "DX-4 or Innate Attack to hit; 2 seconds to cast)",
    "Icy Touch": "needs primitive: immobilizing encasement broken by a ST roll (-1 per "
        "1/4 inch of ice) and thermal-shock FP loss (HT roll)",
    "Improved Firewood": NC + "firewood burns longer and without smoke",
    "Inspired Creation": NC + "one craft work of higher quality",
    "Jump": NC + "+2 Basic Move for jumping per energy (1 to 3)",
    "Keen (Sense)": "needs primitive: Sense roll modifier (+1 per energy, up to +5)",
    "Lend Energy": FP_POOL + " (the caster's energy becomes the subject's FP)",
    "Light Jet": BLINDING.replace(" resisted by HT", "") + " (DX-4 or Innate Attack, face "
        "at -5: -4 to combat skills next turn, -1 for the rest of the combat; only in "
        "darkness of -5 or worse)",
    "Lightning Armor": "source: cross-reference only (as listed under Weather Spells, "
        "p. 198); the row holds no rule of its own",
    "Locksmith": NC + "+5 Lockpicking",
    "Maintain Spell": NC + "an energy pool that maintains another spell",
    "Might": ATTRIBUTE + " (+1 ST per 2 energy, up to +5: damage, HP and encumbrance)",
    "Missile Shield": "needs primitive: missile immunity for a duration (every missile "
        "misses the subject for 1 minute; 5 energy)",
    "Mud Jet": BLINDING + " (face hit: blind 1 second per energy, then -3 to combat "
        "skills for 1d seconds) and knockback (1d per energy)",
    "Mystic Mist": FRIGHT + " on entering and a defense modifier between natives and "
        "intruders (+1/-1); 5 minutes to cast",
    "Neutralize Poison": "needs primitive: GURPS poison to remove (30 seconds to cast)",
    "Poison": "source: the row holds the tail of Instant Neutralize Poison (name split "
        "from its heading)",
    "Protection from (Ethical Category)": "needs primitive: DR and Magic Resistance "
        "against attackers of one ethical alignment (+1 DR and +2 MR per energy, up to 5)",
    "Purify Water": NC + "purifies water",
    "Radiation Jet": RADIATION + " (10 rads per energy, 1 to 3; DX-4 or Innate Attack)",
    "Rain of Fire": "needs primitive: burning damage that armor protects against (1d-1 "
        "per second in the area, 2d-2 at double cost; one minute to cast)",
    "Razor Grass": "needs primitive: area damage only while moving (1d-3 cutting per "
        "second of movement; 10 seconds to cast)",
    "Rebuild/TL": NC + "rebuilds an object from a fragment",
    "Recover Energy": NC + "faster FP recovery while resting",
    "Regeneration": NC + "regrows a limb or eye over a month",
    "Rejoin": NC + "temporarily fixes a broken object",
    "Repair": NC + "repairs a broken object",
    "Repel": "needs primitive: forced movement away from a point (as Pull, which the row "
        "does not hold; 1 energy per 2 ST; 5 seconds to cast)",
    "Resist Acid": IMMUNE + " (immune to acid)",
    "Resist Cold": IMMUNE + " (immune to cold, not falling ice or ice spears)",
    "Resist Fire": IMMUNE + " (immune to heat and fire, not electricity)",
    "Resist Lightning": IMMUNE + " (immune to lightning and electricity)",
    "Resist Pain": "needs primitive: pain and stun immunity (no stun, no shock penalty)",
    "Resist Sound": IMMUNE + " (immune to sound: deafening, sonic damage, Sound Jet stun)",
    "Resist Water": IMMUNE + " (immune to dampness; DR 2 against acid spills only)",
    "Restoration": NC + "restores a crippled limb over a month",
    "Reverse Missiles": "needs primitive: ranged attacks reflected onto the attacker for "
        "a duration (7 energy, 1 minute)",
    "Ruin": "needs primitive: DR and HP loss on an object (1 each per minute; 5 seconds "
        "per pound to cast)",
    "Sand Jet": BLINDING + " (face hit: blind 1 second per energy, then -3 to combat "
        "skills for 1d seconds; no injury)",
    "Sandstorm": "needs primitive: GURPS vision penalty in an area (-2 per yard of storm) "
        "and blinding resisted by HT each second; Windstorm by reference",
    "Shape Air": "needs primitive: knockback-only damage (1d per 2 energy each second; "
        "stream 5 yards per energy)",
    "Shapeshifting": "needs primitive: alternate form (animal form; the row holds the "
        "Permanent variant, 1 minute to cast)",
    "Share Energy": FP_POOL + " (FP lent to another wizard's spell)",
    "Share Vitality": "needs primitive: HP transfer from caster to subject (1 second per HP)",
    "Shrink": SIZE + " (ST, HP and Move x2/3 per -1 SM, -1 DR per 2 SM; 5 seconds to cast)",
    "Skull-Spirit": "needs primitive: summoned ally built from a GURPS template "
        "(Skull-Spirit box: Toxic Attack 2, Injury Tolerance Diffuse; 24 hours; 20 energy)",
    "Smoke": "needs primitive: area that blocks vision and incapacitates on a failed HT "
        "roll (tear gas: cough and weep)",
    "Snow Jet": BLINDING + " (face hit: blind 1 second per energy, then -3 to combat "
        "skills for 1d seconds) and knockback (1d per energy)",
    "Sound Jet": "needs primitive: stun resisted by HT minus energy (+1 HT per 5 DR), "
        "with a recovery roll each turn",
    "Spark Cloud": "needs primitive: burning damage that armor protects against (1 per "
        "second per energy of base cost, 1 to 5; 1 to 5 seconds to cast)",
    "Steal Energy": "needs primitive: FP drained to the caster from a willing or helpless "
        "subject (1 minute per 3 FP)",
    "Steal Vitality": "needs primitive: HP drained to the caster from a willing or "
        "helpless subject (1 minute per 3 HP)",
    "Strengthen Will": ATTRIBUTE + " (+1 Will per energy, up to +5)",
    "Thunderclap": "needs primitive: deafness resisted by HT (everyone within 3 yards, 6 "
        "indoors)",
    "Timeslip": "needs primitive: skipped turns (Blocking: the caster leaves for 1 second "
        "per energy and reappears; Body Sense roll to act)",
    "Timeslip Other": "needs primitive: skipped turns (Blocking: the subject leaves for 1 "
        "second per energy and reappears)",
    "Turn Blade": "needs primitive: blade hits turned to crushing damage and the weapon "
        "unreadied (cost 1; combined with a normal defense)",
    "Turn Zombie": "needs primitive: DR-ignoring damage to Zombie-animated beings only "
        "(1d in the area) and a 1-in-6 flight per zombie; 4 seconds to cast",
    "Undergrowth Ambush": "needs primitive: GURPS grapple, takedown and pin by animated "
        "roots (DX 13, ST 4 x tree SM) each turn in the area",
    "Vigor": ATTRIBUTE + " (+1 HT per 2 energy, up to +5: Basic Speed, FP, resistance)",
    "Volcano": NC + "a growing volcano over days (an hour to cast)",
    "Wallwalker": SKILL_MOD + " (-2 to combat for the wallwalker and his foe) and wall "
        "movement",
    "Wisdom": ATTRIBUTE + " (+1 IQ per 4 energy, up to +5; skills, not spells)",
}.items()})

VERDICTS.update({("gurps_trait", name): v for name, v in {
    "Absent-Mindedness": NC + "-5 to IQ rolls off the current task",
    "Absolute Direction": NC + "+3 to Body Sense and Navigation",
    "Acute Hearing": NC + "a bonus to Hearing rolls",
    "Acute Touch": NC + "a bonus to touch rolls",
    "Acute Vision": NC + "a bonus to Vision rolls",
    "Affliction": AFFLICTION + " (ranged, Acc 3, 1/2D 10, Max 100; HT+1-level resisted, "
        "+DR; stun by default)",
    "Alcohol Intolerance": NC + "-2 to HT rolls for drinking",
    "Alcohol Tolerance": NC + "+2 to HT rolls for drinking",
    "Altered Time Rate": "needs primitive: extra maneuver per turn (one per level)",
    "Alternate Form": "needs primitive: alternate form (switches to another racial "
        "template)",
    "Animal Friend": NC + "a talent for animal skills and animal reactions",
    "Arm ST": "needs primitive: per-arm ST for damage and lifting",
    "Attentive": NC + "+1 on lengthy tasks, -3 to notice interruptions",
    "Bad Grip": SKILL_MOD + " (-2 per level, up to 3, to melee weapon use, climbing and "
        "catching)",
    "Bad Smell": NC + "-2 reactions",
    "Bad Temper": NC + "a self-control roll against losing one's temper",
    "Berserk": "needs primitive: berserk state (self-control roll on losing 1/4 HP in a "
        "second; All-Out Attack each turn, immune to stun and shock, +4 HT to stay "
        "conscious)",
    "Binding": "needs primitive: binding attack (ranged; grappled and rooted, -4 DX; ST "
        "equals level; Quick Contest of ST or Escape to break free)",
    "Blessed": ATTRIBUTE + " (Heroic Feats: +1d to ST, DX or HT for 3d seconds, once per "
        "session); visions and reactions otherwise",
    "Blindness": "needs primitive: GURPS blindness (-6 to combat skills, -10 if newly "
        "blind; no hit-location targeting)",
    "Bloodlust": NC + "a self-control roll to accept surrender or take prisoners",
    "Bowlegged": NC + "-1 Jumping",
    "Brachiator": NC + "+2 Climbing; half Move while brachiating",
    "Bully": NC + "-2 reactions and a self-control roll",
    "Callous": NC + "skill and reaction modifiers in social use",
    "Chameleon": NC + "+1 or +2 per level to Stealth",
    "Charisma": NC + "reaction and Influence bonuses",
    "Chauvinistic": NC + "an occasional -1 reaction",
}.items()})

# ---------------------------------------------------------------------------
# Corpus-translator pass (batch 7): the Healing advantage converts; named
# verdicts for the Basic Set traits Chummy to Shrinking, each read from the
# row's full text.
# ---------------------------------------------------------------------------
OTHER.update({
    # Concentrate one second, IQ roll, heal any number of HP at 1 FP per 2 HP.
    ("gurps_trait", "Healing"): entry(
        "gurps_trait",
        dict(time=MAIN, manual=True, fatigue="{(hp+1)//2}",
             effects=[dict(op="native_check", skill="{iq}",
                           effects=[dict(op="heal", value="{hp}")])]),
        params=("iq", "hp"), sample=dict(iq=12, hp=4), limits=dict(hp=[1, 200]),
        omitted=["physical contact with the subject", "-2 if the subject is unconscious "
                 "(fold into iq)", "failure costs 1d FP; critical failure does 1d damage to "
                 "the recipient", "-3 per earlier successful healing of the subject that day",
                 "crippled-limb repair at -6 and Cure Disease (GM-set modifier, FP twice the "
                 "penalty)", "own and similar races only unless enhanced"]),
})

LIMBS = "needs primitive: missing-limb rules"
HEAL_RATE = "needs primitive: rule-granted healing rate (the engine's regeneration is a card field)"
SURVIVAL = "needs primitive: GURPS survival or consciousness roll modifier"
VERDICTS.update({("gurps_trait", name): v for name, v in {
    "Chummy": NC + "+2 reactions, -1 to IQ-based skills when alone",
    "Clerical Investment": NC + "+1 reaction from co-religionists and a title",
    "Clueless": NC + "-4 Savoir-Faire, -2 reactions, +4 to resist Sex Appeal",
    "Cold-Blooded": "needs primitive: ambient temperature (-1 Basic Speed and DX per 10 "
        "degrees below the threshold after 30 minutes of cold; HT roll or 1 HP below "
        "freezing); +2 HT against temperature",
    "Colorblindness": NC + "-1 on most Artist, Chemistry, Driving, Merchant, Piloting and "
        "Tracking rolls",
    "Combat Paralysis": "needs primitive: freeze roll when harm is imminent (HT roll, 13 or "
        "less, or mentally stunned; HT roll each second at a cumulative +1 to recover) and "
        "-2 to Fright Checks",
    "Constriction Attack": "needs primitive: grapple then contest damage (after a grapple, a "
        "Quick Contest of ST against the victim's higher of ST and HT each turn; damage "
        "equals the margin of victory; victim SM no larger)",
    "Control": "needs primitive: element control (an unarmed touch and IQ roll, or "
        "Concentrate and IQ roll, to shape and move matter or energy; 10 x level squared "
        "lb. or a radius of level yards)",
    "Cowardice": SELF_CONTROL + " (refuse physical danger, at -5 to risk death) and a "
        "Fright Check penalty by self-control number (-4 at 6 to -1 at 15)",
    "Create": "needs primitive: element creation (Concentrate and IQ roll, 2 FP per attempt; "
        "10 x level squared lb. of solid or liquid, or gas or energy around the user)",
    "Daredevil": "needs primitive: situational modifier (+1 to all skill rolls while taking "
        "an unnecessary risk, the GM's call) and a reroll of critical failures",
    "Destiny": NC + "a fate the GM sets in secret, no roll or modifier stated",
    "Discriminatory Hearing": NC + "+4 to hearing tasks and to Shadowing a noisy target",
    "Discriminatory Smell": NC + "+4 to smell tasks and Tracking",
    "Discriminatory Taste": NC + "+4 to taste tasks",
    "Distinctive Features": NC + "-1 Disguise and Shadowing, +1 to others identifying or "
        "following",
    "Distractible": NC + "-1 on long tasks",
    "Disturbing Voice": NC + "the effects of Stuttering (p. 157), which the row does not hold",
    "Double-Jointed": SKILL_MOD + " (+5 to Climbing, Erotic Art and Escape and to break free "
        "of grapples; ignores up to -5 close-quarters penalties)",
    "Dreamer": NC + "-1 on long tasks",
    "Dwarfism": "needs primitive: size modifier and reach (SM -1, -1 Basic Move, reach 1 yard "
        "shorter); -2 Disguise or Shadowing",
    "Easy to Kill": SURVIVAL + " (-1 per level to HT rolls to survive at -HP or below, "
        "HT 3 minimum)",
    "Easy to Read": NC + "+4 to others' Empathy, Body Language, Psychology and "
        "lie-detecting rolls against you",
    "Elastic Skin": NC + "+4 Disguise, copies another's features in 10 seconds",
    "Empathy": NC + "an IQ roll to read people and spot lies",
    "Extra Arms": "needs primitive: extra limb attacks (each arm can strike for thrust-1 "
        "crushing; extra arms in one combat maneuver; shield and weapon together)",
    "Fashion Sense": NC + "+1 reactions in social situations",
    "Fat": "needs primitive: knockback (+2 ST to resist knockback); -2 Disguise or "
        "Shadowing, +3 Swimming, HT 15 maximum",
    "Fearfulness": FRIGHT + " (-1 Will per level to Fright Checks and to resist "
        "Intimidation and fear powers; +1 per level to Intimidation against you)",
    "Fearlessness": FRIGHT + " (+1 Will per level to Fright Checks and to resist "
        "Intimidation and fear powers; -1 per level to Intimidation against you)",
    "Fit": SURVIVAL + " (+1 to all HT rolls: consciousness, death, disease, poison) "
        "and FP recovered at twice the rate",
    "Flexibility": SKILL_MOD + " (+3 to Climbing, Escape and Erotic Art and to break free "
        "in close combat; ignores up to -3 close-quarters penalties)",
    "Fragile": "needs primitive: catastrophic wound effects (Brittle limbs break off, "
        "Combustible, Explosive, Flammable or Unnatural by type)",
    "Gigantism": "needs primitive: size modifier and reach (SM +1, +1 Basic Move); -2 "
        "Disguise or Shadowing",
    "Green Thumb": NC + "a talent for plant skills and plant reactions",
    "Gregarious": NC + "+4 reactions, -2 to IQ-based skills when alone",
    "Growth": SIZE + " (+1 SM per level at 1 second per step; reach by SM, ST bought with "
        "it)",
    "Gullibility": NC + "a self-control roll to see through lies",
    "Gunslinger": "needs primitive: Aim bonus without an Aim maneuver (full Acc with "
        "one-handed single shots, half Acc two-handed or automatic; guns and beams only)",
    "Ham-Fisted": NC + "-3 or -6 to fine DX work and Fast-Draw",
    "Hard of Hearing": NC + "-4 to Hearing and to understanding speech",
    "Hard to Kill": SURVIVAL + " (+1 per level to HT rolls to survive at -HP or below; "
        "the user collapses apparently dead when it saves him)",
    "Hard to Subdue": SURVIVAL + " (+1 per level to HT rolls to avoid unconsciousness)",
    "Healer": NC + "a talent for medical skills and patient reactions",
    "Hemophilia": "needs primitive: bleeding (an untreated wound bleeds its original damage "
        "every minute; impaling torso wounds bleed internally)",
    "Hidebound": NC + "-2 to creative and inventive tasks",
    "High Manual Dexterity": NC + "+1 per level to fine DX work, never to combat rolls",
    "High Pain Threshold": "needs primitive: shock penalty (none for this trait) and +3 to "
        "HT rolls against knockdown and stunning",
    "Higher Purpose": "needs primitive: situational modifier (+1 to all rolls that pertain "
        "directly to a stated cause, e.g. Slay all demons, the GM's call)",
    "Honest Face": NC + "+1 Acting to act innocent, seldom spot-checked",
    "Horrible Hangovers": NC + "-3 more to hangover penalties, three hours longer",
    "Hunchback": "needs primitive: GURPS attribute modifier (-1 DX in ill-fitting armor "
        "unless it is made to fit); -1 reactions, -3 Disguise or Shadowing",
    "Hyperspectral Vision": SEES + " (no vision or combat penalties in any light; "
        "Infravision in total darkness); +3 Vision, search and Tracking",
    "Illusion": "needs primitive: illusion contested by IQ against Perception (Concentrate; "
        "light and sound images in a two-yard radius)",
    "Impulsiveness": NC + "a self-control roll to act rather than deliberate",
    "Incompetence": NC + "one skill unlearnable, default at an extra -4",
    "Incurious": NC + "a self-control roll to notice strange things, -1 reactions to new "
        "things",
    "Infectious Attack": "needs primitive: supernatural infection (as Dominance, which the "
        "row does not hold, without control of the infected)",
    "Injury Tolerance": "needs primitive: GURPS injury tolerance (Diffuse, Homogenous, "
        "No Blood, No Brain, No Vitals or Unliving: wound and crippling rules, p. 380)",
    "Innumerate": NC + "no mathematical skills, -4 to notice being cheated",
    "Insubstantiality": "needs primitive: insubstantial state (physical and energy attacks "
        "pass through both ways; psi and magic at -3; moves through solids)",
    "Intolerance": NC + "-1 to -5 reactions between you and the people you dislike",
    "Jealousy": NC + "-2 to -4 reactions toward rivals",
    "Killjoy": NC + "-3 Carousing, Connoisseur, Erotic Art and Gambling, -1 to -3 "
        "reactions",
    "Lame": LIMBS + " (Crippled Legs: -3 to melee and unarmed combat and leg skills, Basic "
        "Move half Basic Speed; Missing Legs -6; Legless and Paraplegic)",
    "Leech": "needs primitive: drain (1 HP per second per level from a grappled, pinned or "
        "helpless victim; heals 1 HP per 3 drained)",
    "Lifebane": NC + "kills grass and insects nearby, -2 reactions",
    "Lifting ST": "needs primitive: GURPS attribute modifier (ST for lifting and steady "
        "pressure such as grappling and choking, not damage or HP)",
    "Low Empathy": NC + "-3 to skills that rely on understanding emotion",
    "Low Pain Threshold": "needs primitive: shock penalty (doubled shock) and -4 to resist "
        "knockdown, stunning and torture; a Will roll not to cry out",
    "Low Self-Image": "needs primitive: situational modifier (-3 to all skill rolls when the "
        "odds seem against you, the GM's call)",
    "Luck": "needs primitive: reroll of any roll (once per hour of play, or every 30 or 10 "
        "minutes: reroll one bad roll twice and take the best)",
    "Lunacy": NC + "-2 to Will and self-control rolls at the full moon, Laziness at the new "
        "moon",
    "Magery": "needs primitive: spellcasting power (Magery added to IQ for spells and to "
        "spell skill; Magery 0 senses magic items)",
    "Magic Resistance": "needs primitive: Magic Resistance (subtracted from the caster's "
        "skill and added to resistance rolls, except Missile spells)",
    "Magic Susceptibility": "needs primitive: Magic Resistance (Magic Susceptibility added "
        "to the caster's skill and subtracted from resistance rolls, except Missile spells)",
    "Mana Damper": "needs primitive: local mana level (one step lower per level, up to "
        "three, for the user; Area Effect widens it)",
    "Mana Enhancer": "needs primitive: local mana level (one step higher per level, up to "
        "two, for the user)",
    "Mind Control": "needs primitive: control of the subject's actions (Concentrate, Quick "
        "Contest of IQ against Will at range penalties; obeyed while concentrating)",
    "Morph": "needs primitive: alternate form (any living racial template within Morph's "
        "point limit)",
    "Nervous Stomach": NC + "-3 to HT rolls against rich food and drink",
    "Neurological Disorder": NC + "-2 or -4 to fine manipulation and social skills",
    "Neutralize": "needs primitive: psi negation (touch with an Attack maneuver, Quick "
        "Contest of Will; psionic powers off for minutes equal to the margin)",
    "Nictitating Membrane": "needs primitive: hit-location DR (DR 1 per level on the eyes "
        "only, +1 per level to HT rolls against eye damage)",
    "No Depth Perception": "needs primitive: GURPS attribute modifier (as One Eye: -1 DX in "
        "combat, -3 on ranged attacks unless Aiming)",
    "No Fine Manipulators": "needs primitive: no weapon use (cannot wield weapons, repair, "
        "pick locks or grasp firmly)",
    "No Legs": "needs primitive: hit-location targeting (no legs to strike, cannot kick); "
        "Aerial, Aquatic, Sessile, Slithers or Tracked movement",
    "No Manipulators": "needs primitive: no weapon use (no limbs; objects pushed with the "
        "body or head)",
    "No Sense of Humor": NC + "-2 reactions where it shows",
    "Noisy": NC + "+2 per level to Sense rolls to hear you, or -2 per level to Stealth",
    "Oblivious": NC + "-1 to use or resist Influence skills",
    "Obscure": "needs primitive: sense penalty in an area (-1 per level to one sense within "
        "two yards; ten levels block it)",
    "On the Edge": SELF_CONTROL + " each turn in combat (failure: an All-Out Attack or "
        "other suicidal act)",
    "One Arm": LIMBS + " (no two-handed weapons, two weapons or weapon and shield; -4 on "
        "two-armed tasks such as most Wrestling)",
    "One Eye": "needs primitive: GURPS attribute modifier (-1 DX in combat and hand-eye "
        "tasks, -3 on ranged attacks unless Aiming)",
    "One Hand": LIMBS + " (as One Arm; unarmed parries with the handless arm; a hook or "
        "claw is an undroppable large knife)",
    "Outdoorsman": NC + "a talent for wilderness skills and explorer reactions",
    "Overconfidence": NC + "a self-control roll against caution, +2 or -2 reactions",
    "Overweight": "needs primitive: knockback (+1 ST to resist knockback); -1 Disguise or "
        "Shadowing, +1 Swimming",
    "Pacifism": "needs primitive: target-dependent attack penalty (Reluctant Killer: -4 to "
        "hit a person whose face is visible, no Aim; other forms forbid or limit attacks)",
    "Paranoia": NC + "-2 reactions, -4 toward strangers for a paranoid NPC",
    "Penetrating Voice": NC + "+3 to others' Hearing over noise, +1 Intimidation when "
        "yelling",
    "Perfect Balance": FOOTING + " (+4 to DX rolls in combat to keep one's feet or avoid "
        "knockdown; +6 on slippery surfaces); +1 Acrobatics, Climbing and Piloting",
    "Pitiable": NC + "+3 reactions from those who see you as helpless or in need",
    "Possession": "needs primitive: control of the subject's actions (Concentrate and touch, "
        "Quick Contest of IQ against Will, +5 if the victim is fighting you; mentally "
        "stunned 1d seconds on a loss)",
    "Post-Combat Shakes": NC + "a self-control roll after the battle ends, Fright Check "
        "table on a failure",
    "Power Investiture": "needs primitive: spellcasting power (Power Investiture added to "
        "IQ for one deity's clerical spells)",
    "Proud": NC + "-1 reactions to orders and slights",
    "Rapid Healing": NC + "+5 effective HT on rolls to recover lost HP or crippling",
    "Regeneration": HEAL_RATE + " (1 HP per 12 hours, hour or minute; Very Fast 1 HP per "
        "second, Extreme 10 HP per second)",
    "Regrowth": NC + "regrows lost body parts over weeks or months",
    "Resistant": "needs primitive: resistance bonus by category (+3 or +8 to HT rolls "
        "against disease, poison or similar noxious effects and attacks using them; "
        "immunity at the top level)",
    "Sadism": NC + "a self-control roll against cruelty, -3 reactions",
    "Sanitized Metabolism": NC + "-1 to track you by scent, +1 reactions in close quarters",
    "Selfish": NC + "a self-control roll against social slights, reaction penalties",
    "Shadow Form": "needs primitive: alternate form (two-dimensional shadow: half damage "
        "from physical attacks, +50% from light; no physical attacks)",
    "Shapeshifting": "needs primitive: alternate form (10 seconds of concentration to "
        "change; HP and FP losses scale to the new form)",
    "Shrinking": SIZE + " (-1 SM per level at 1 second per step; Move, reach, damage, HP "
        "and DR reduced with height)",
}.items()})
