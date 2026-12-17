"""Hand translations of 3.5 magic-item rows the readers in parse.py do not
cover: activated powers, charged items and weapon properties. Mechanics only;
no source text. Each entry is keyed "<family>|<book>|<name>" exactly as the
Codex row names it, and build.py hashes that row's full text into the
committed table so a changed row is noticed.

Entry fields (all optional):

    weapon:   overrides for the specific-weapon reader (enhancement, base,
              dice, size, riders, keen) or False to ignore its reading
    worn:     [(stat, value)] continuous bonuses, or False to ignore the reader
    worn_range: (low, high) the row is an item family "+1 to +5"; value "$bonus"
    property: dict(riders=[(kind, dice)], precision=dice, on_hit=[effect]) a
              weapon property applied to the wielder's own weapon; damage=N
              adds a flat N to every hit, profile={...} profile fields
    powers:   {label: power}; a power is a dict with
                uses (per day) or charges (no reset), time, effects, and
                optional when / free, and cost (charges of a shared pool
                one use spends, default 1)
    staff:    True: compile the row's "<spell> (N charges[, DC N])" list
    ocr:      [(misread, reading)] corrections to the staff list, checked
              against the alternate DMG scan in I:/Sourcebooks
    omit:     [text] what the row states that the rules leave out, and why
    gap:      the reason the row does not convert (overrides everything)
"""

MIC = "magic_item|Magic Item Compendium|"
DMG = "magic_item|Dungeon Master's Guide v3.5|"
AEG = "magic_item|Arms and Equipment Guide|"
ELH = "epic_item|Epic Level Handbook|"

# Critical-hit damage dice that add to a hit are abilities CRIT_RIDERS; what
# a critical hit replaces or inflicts besides damage still has no primitive.
CRIT = "needs primitive: effect replaced or added on a confirmed critical hit"
CRIT_IMMUNE = ("the burst against creatures immune to critical hits (needs primitive: "
               "critical-hit rider on a creature immune to critical hits)")
CRIT_CONDITION = "needs primitive: condition on a confirmed critical hit"
# Owner rulings 2026-12-09 ("added before DR, 3.5 RAW"): extra dice against
# an alignment (abilities ALIGNED_DICE) and untyped extra dice (EXTRA_DICE)
# join the weapon damage and DR subtracts once.
# Damage to the wielder on a hit (Vicious): an on_hit energy effect without a
# target lands on the wielder; untyped, so no resistance applies.
WIELDER_1D6 = dict(op="energy", kind="untyped", value="1d6", bypass=True)
CRIT_GROWS = "needs primitive: dice against an alignment that grow on a critical hit"
STONESKIN = ("spell Stoneskin: needs primitive: damage reduction that ends after absorbing a "
             "damage total (10/adamantine, 10 points per caster level, at most 150)")
TYPE = "needs primitive: damage rider limited by target type"
RETALIATE = "needs primitive: damage to a creature that strikes the wearer"
HALF_ENERGY = "needs primitive: half damage from one energy type"
ENERGY_KIND = "kind: the energy type the sheet names"
OCR = "source: full text unreadable (OCR)"


def heal(dice, uses, time="swift"):
    return dict(uses=uses, time=time, when="injured", effects=[dict(op="heal", value=dice)])


def cone(dice, kind, length, dc, uses=None, charges=None):
    e = dict(op="energy", value=dice, kind=kind, target="other", cone=length, save="ref",
             dc=dc, half=True)
    return dict(uses=uses, charges=charges, time="main", effects=[e])


def line(dice, kind, length, dc, uses=None, charges=None):
    """A line of energy (abilities LINE_AREA), Reflex half."""
    e = dict(op="energy", value=dice, kind=kind, target="other", line=length, save="ref",
             dc=dc, half=True)
    return dict(uses=uses, charges=charges, time="main", effects=[e])


def touch(dice, kind, uses=None, charges=None, ranged=None, time="main"):
    e = dict(op="profile", accuracy="$touch_attack", dice=dice, touch=True, fury=False)
    if kind:
        e["damage_kind"] = kind
    if ranged:
        e.update(ranged=True, max_range=ranged, accuracy="$ranged_touch_attack")
    return dict(uses=uses, charges=charges, time=time, effects=[e])


def veil(chance, rounds, uses, name, time="main"):
    """A miss chance on the wearer for ``rounds`` rounds (abilities.CONCEALMENT_MOD)."""
    e = dict(op="mod", stat="concealment", value=chance, group=f"cx.{name}.concealment")
    e.update(until="start", turns=1) if rounds == 1 else e.update(until="end", turns=rounds)
    return dict(uses=uses, time=time, effects=[e])


SPECS = {
    # ---------------------------------------------------------------- MIC
    MIC + "Psychokinetic": dict(property=dict(riders=[("force", "1d4")])),
    MIC + "Screaming": dict(property=dict(riders=[("sonic", "1d4")]),
                            omit=["negated inside magical silence (no silence in the engine)"]),
    MIC + "Crystal Of Energy Assault": dict(
        property=dict(riders=[("$kind", "1")]),
        omit=["least crystal only: the lesser and greater crystals and their secondary effects "
              "are not emitted"]),
    MIC + "Healing": dict(powers={"Healing": heal("2d8+5", 1)},
                          omit=["automatic use at -1 to -9 hit points"]),
    MIC + "Healing, Greater": dict(powers={"Greater Healing": heal("3d8+15", 2)}),
    MIC + "Rod Of Frost": dict(powers={"Line of Frost": line("2d6", "cold", 30, 14, uses=3)},
                               omit=["extinguishes natural fires and freezes open water"]),
    MIC + "Blazing Skylance": dict(powers={"Cone of Flame": cone("5d4", "fire", 15, 13, uses=3)}),
    MIC + "Rod Of Enervating Strike": dict(
        weapon=dict(on_hit=[dict(op="energy", value="1d8+5", kind="negative", target="other",
                                 save="will", dc=11, half=True)]),
        omit=["inflict serious wounds on a critical hit (" + CRIT + ")",
              "empowered or maximized on negative-dominant planes"]),
    MIC + "Amulet Of Emergency Healing": dict(
        powers={"Emergency Healing": heal("1d4+5", 3)},
        omit=["healing an ally within 30 feet (self only)"]),
    MIC + "Gauntlets Of The Blazing Arc": dict(
        powers={"Blazing Arc": cone("4d4+4", "fire", 15, 14, uses=3)}),
    MIC + "Gloves Of Flame": dict(
        pool=dict(uses=5),
        powers={"Scorch": cone("5d4", "fire", 15, 11), "Singe": touch("1d6+5", "fire")},
        resist=[("cold", 5)],
        omit=["endure elements against cold temperatures (no combat effect)"]),
    MIC + "Gloves Of Lightning": dict(
        powers={"Lightning Touch": touch("1d8+5", "electricity", uses=3, ranged=30)},
        omit=["+3 on the attack against a target in metal armor"]),
    MIC + "Helm Of Glorious Recovery": dict(powers={"Glorious Recovery": heal("4d8+7", 1)}),
    MIC + "Horned Helm": dict(powers={"Gore": dict(time="main", effects=[dict(
        op="profile", accuracy="$attack", dice="1d8", bonus="$damage_bonus",
        power_category="natural")])},
        omit=["secondary attack: the sheet supplies the -5 secondary penalty in attack and "
              "half Strength in damage_bonus"]),
    MIC + "Ring Of Avoidance": dict(powers={"Avoidance": dict(uses=3, time="main", effects=[
        dict(op="mod", stat="ac", value=20, until="start", group="cx.avoidance.ac")])}),
    MIC + "Ring Of Lightning Flashes": dict(powers={"Lightning Flash": dict(
        uses=3, time="swift", effects=[dict(op="energy", value="5d6", kind="electricity",
                                            target="other", radius=5, save="ref", dc=13,
                                            half=True)])},
        omit=["no save for a creature in physical contact"]),
    MIC + "Ring Of Thunderclaps": dict(
        powers={"Thunderclap Touch": touch("1d8+5", "electricity", uses=3, time="swift")},
        omit=["the follow-up shout effect once per day"]),
    MIC + "Robe Of The Inferno": dict(
        powers={"Fiery Orbs": dict(at_will=True, time="swift", effects=[dict(
            op="mod", stat="resist.fire", value=10, until="encounter",
            group="cx.robe_of_the_inferno.resist.fire")])},
        omit=["hurling an orb, 2/day (8d6 burst after a ranged touch: needs primitive: area "
              "centred on a touch-attack hit)", "the orbs' torchlight (no light in the engine)"]),
    MIC + "Unicorn Pendant": dict(powers={"Cure Moderate Wounds": heal("2d8+10", 1)},
                                  omit=["neutralize poison", "paladin lay on hands bonus"]),
    MIC + "Bag Of Flames": dict(
        pool=dict(uses=3),
        powers={"Flame Touch": touch("1d6+5", "fire"),
                "Hurled Flame": touch("1d6+5", "fire", ranged=120)},
        omit=["2- and 3-charge effects (summoned fire elemental and later options)"]),
    MIC + "Elixir Of Flaming Fists": dict(
        property=dict(riders=[("fire", "1d6")], unarmed=True)),
    MIC + "Healing Salve": dict(powers={"Single Application": heal("1d8+1", None, time="main")},
                                pool=dict(charges=10),
                                omit=["double and triple applications"]),
    MIC + "Rod Of Force": dict(
        weapon=False,
        powers={"Blast of Force": dict(uses=5, time="main", effects=[dict(
            op="profile", accuracy="$ranged_touch_attack", dice="10d6", damage_kind="force",
            touch=True, ranged=True, max_range=100, fury=False)])},
        omit=["blade of force (+1 brilliant energy longsword for 10 rounds) and the other "
              "uses (needs primitive: weapon granted for a duration)"]),
    MIC + "Ring Of Soulbound Protection": dict(omit=["essentia investment"]),
    MIC + "Rings Of Force Armor": dict(omit=["1d4 force damage to touching creatures and the "
                                             "unarmed strike bonus"]),
    MIC + "Cloak Of Thorns": dict(omit=["damage to creatures striking you (" + RETALIATE + ")"]),
    MIC + "Crimson Dragonhide Bracers": dict(resist=[("fire", 5)]),
    MIC + "Belt Of Priestly Might": dict(omit=["+2 enhancement bonus to Strength (needs "
                                               "primitive: ability score modifier)"]),
    # The row runs on into Serpent Armor, whose Reflex bonus is not this item's.
    MIC + "Owlfeather Armor": dict(worn=[("skill.listen", 2), ("skill.move_silently", 2)],
                                   omit=["the +1 leather armor itself (armor item: max Dex and "
                                         "check penalty)", "activated powers (Wisdom, Spot "
                                         "in shadowy illumination, flight)"]),
    MIC + "Rogue’S Vest": dict(omit=["Hide and Move Silently bonus (skill modifier)"]),
    MIC + "Beetle Elixir": dict(omit=["darkvision"]),
    MIC + "Electric Eel Elixir": dict(omit=["the once-only electric touch"]),
    MIC + "Porcupine Elixir": dict(omit=["quills"]),
    MIC + "Rhino Elixir": dict(omit=["melee damage bonus and charge benefits (damage modifier "
                                     "limited by attack type)"]),
    MIC + "Cloak Of Battle": dict(omit=["disarm attempt by the cloak"]),
    # Codex rows whose text runs several items together: the reader's bonus
    # belongs to a neighbouring item.
    MIC + "Hand Of The Oak Father Hat Of Anonymity Headband Of Conscious Effort": dict(
        worn=False, gap="source: row merges several items"),
    MIC + "Tabard Of The Great Crusade": dict(worn=False, gap="source: row merges several items"),
    MIC + "Brute Ring": dict(worn=False, gap="needs primitive: bull rush check modifier"),
    MIC + "Crystal Mask Of Languages": dict(worn=False, gap="source: no combat effect"),
    MIC + "Hair Shirt Of Suffering": dict(omit=["the rest of the shirt's effect"]),
    MIC + "Vest Of Resistance": dict(),
    MIC + "Magebane": dict(weapon=False, gap="needs primitive: modifier limited by target type"),
    MIC + "Psibane": dict(weapon=False, gap="needs primitive: modifier limited by target type"),
    MIC + "Sweeping": dict(weapon=False, gap="needs primitive: trip attempt on a hit"),
    # The daze itself is abilities.py DAZED; the thrown pearl deals no damage.
    MIC + "Pearl Of Brain Lock": dict(gap="needs primitive: ranged touch attack without damage"),
    MIC + "Withering": dict(weapon=False),
    MIC + "Gauntlet Of Gruumsh": dict(),
    MIC + "Talon Scepter": dict(),
    MIC + "Gloves Of Endless Javelins": dict(),
    MIC + "Helm Of The Hunter": dict(weapon=False, gap="source: full text runs into another entry"),
    MIC + "Lash Of Sands": dict(weapon=False, gap=CRIT),
    MIC + "Skewer-Of- Gnomes": dict(),
    # ---------------------------------------------------------------- DMG
    DMG + "Spined Shield": dict(
        powers={"Fire Spine": dict(uses=3, time="main", effects=[dict(
            op="profile", accuracy="$ranged_attack", dice="1d10", bonus=1, critical=19,
            ranged=True, max_range=120)])},
        derive={"ranged_attack": ("ranged_attack", 1)},
        omit=["the +1 heavy steel shield itself (armor item: max Dex and check penalty)",
              "spiked shield bash"]),
    DMG + "Flame Tongue": dict(powers={"Fiery Ray": touch("4d6", "fire", uses=1, ranged=30)}),
    DMG + "Frost Brand": dict(weapon=dict(properties=["frost"]),
                              omit=["absorbs fire damage and extinguishes fires",
                                    "dispels lasting fire spells (dispel check)"]),
    AEG + "Desert’s Heart": dict(weapon=False, gap="needs primitive: energy immunity and vulnerability on the wielder"),
    AEG + "Everburning Chain": dict(weapon=False, gap="needs primitive: area attack swept from a weapon"),
    DMG + "Javelin of Lightning": dict(weapon=False, gap=OCR + ": the bolt's damage dice"),
    DMG + "Sword of the Planes": dict(weapon=dict(enhancement=1),
                                      omit=["higher enhancement on other planes"]),
    DMG + "Withering": dict(weapon=False, gap="needs primitive: ability damage"),
    DMG + "Silversheen": dict(weapon=False, gap="source: no combat effect (coating)"),
    DMG + "Mattock of the Titans": dict(weapon=False, gap="needs primitive: Gargantuan weapon "
                                                          "damage scaling"),
    DMG + "Cirelet of Blasting, Minor": dict(powers={"Searing Light": touch(
        "3d8", None, uses=1, ranged=160)},
        omit=["searing light's extra damage to undead and light-sensitive creatures"]),
    DMG + "Elixir of Fire Breath": dict(powers={"Fire Breath": dict(
        charges=3, time="main", effects=[dict(op="energy", value="4d6", kind="fire",
                                              target="other", max_range=25, save="ref", dc=13,
                                              half=True)])}),
    DMG + "Flailing": dict(
        powers={"Flailing Ward": dict(uses=1, time="swift", effects=[dict(
            op="mod", stat="ac", value=4, until="encounter", group="cx.flailing.ac")])},
        omit=["the resistance bonus on saves (digit unreadable in the source)",
              "second head of the double weapon"]),
    DMG + "Thunder and Lightning": dict(
        powers={"Lightning Strike": dict(uses=1, time="main", effects=[dict(
            op="profile", accuracy="$accuracy", dice="1d6", bonus="$bonus",
            power_category="light", riders=[dict(kind="electricity", value="2d6")])])},
        omit=["thunder (stun), thunderclap, lightning stroke and the other once-per-day powers"]),
    DMG + "Unguent of Timelessness": dict(worn=False, gap="source: no combat effect (objects)"),
    DMG + "Cloak of the Manta Ray": dict(worn=False, gap="needs primitive: polymorph"),
    DMG + "Robe of the Archmagi": dict(worn=[("ac", 5), ("fort", 4), ("ref", 4), ("will", 4)],
                                       omit=["spell resistance 15 (sheet field)",
                                             "caster level bonus vs spell resistance",
                                             "negative levels for an opposed alignment"]),
    DMG + "Luck Blade": dict(worn=[("fort", 1), ("ref", 1), ("will", 1)],
                             omit=["the reroll and the wishes"]),
    DMG + "Python": dict(weapon=dict(enhancement=1), omit=["becomes a giant constrictor snake"]),
    DMG + "Viper": dict(omit=["poison for 10 minutes once per day (needs primitive: ability "
                              "damage)"]),
    # Concealment (abilities.CONCEALMENT_MOD): the blur and displacement spells'
    # 20% and 50% miss chances.
    MIC + "Blurring": dict(powers={"Blurring": veil(20, 5, uses=3, time="swift", name="blurring")}),
    MIC + "Blurring, Greater": dict(gap="needs primitive: an activated power with no daily limit"),
    MIC + "Displacement": dict(powers={"Displacement": veil(50, 5, uses=1, time="swift",
                                                            name="displacement")}),
    MIC + "Torc Of Displacement": dict(
        powers={"Displace": veil(20, 1, uses=3, time="swift", name="torc_of_displacement")},
        omit=["2 and 3 charges for 30% and 40% (a power spends one charge)",
              "activation outside the wearer's turn (immediate action; swift here)"]),
    DMG + "Cloak of Displacement, Major": dict(
        powers={"Displacement": veil(50, 15, uses=1, name="cloak_of_displacement_major")},
        omit=["dividing the 15 rounds a day into shorter activations"]),
    # ---------------------------------------------------------------- AEG
    AEG + "Corrosive": dict(property=dict(riders=[("acid", "1d6")])),
    AEG + "Energy Aura": dict(property=dict(riders=[("$kind", "1d6")])),
    AEG + "Force": dict(property=dict(riders=[("force", "1d6")]),
                        omit=["dispel check against force effects"]),
    AEG + "Screaming": dict(property=dict(riders=[("sonic", "1d6")]),
                            omit=["no bonus damage inside a silence spell"]),
    AEG + "Stunning": dict(property=dict(riders=[("sonic", "1d6")]),
                           omit=["stun on a critical hit (" + CRIT + ")"]),
    AEG + "Heartfinder": dict(property=dict(precision="1d6")),
    AEG + "Acid Fang Dagger": dict(weapon=dict(riders=[("acid", "1d6")]),
                                   omit=["animal friendship and speak with reptiles"]),
    AEG + "Electric Lash": dict(powers={"Arcing Strike": dict(uses=3, time="main", effects=[dict(
        op="profile", accuracy="$accuracy", dice="1d3", bonus="$bonus",
        power_category="one_hand", riders=[dict(kind="electricity", value="1d6"),
                                           dict(kind="electricity", value="2d6")])])},
        omit=["arc to a second creature within 5 feet"]),
    AEG + "Javelin of Chain Lightning": dict(weapon=False, powers={"Chain Lightning": dict(
        charges=1, time="main", effects=[dict(op="energy", value="11d6", kind="electricity",
                                              target="other", max_range=30, save="ref", dc=19,
                                              half=True)])},
        omit=["secondary bolts to eleven more creatures"]),
    AEG + "Javelin of Lightning, Greater": dict(
        gap="source: the bolt's save DC is not stated"),
    AEG + "Moonsilver Shard": dict(powers={"Moonsilver Bolt": dict(
        charges=1, time="main", effects=[dict(op="energy", value="1d4+1", kind="force",
                                              target="other", max_range=150)])}),
    AEG + "Electric Eel Elixir": dict(powers={"Electric Touch": touch(
        "1d8+1", "electricity", charges=1)},
        omit=["+3 on the touch attack against metal armor"]),
    AEG + "Force Armor": dict(worn=[("ac", 4)],
                              omit=["1d4 damage to creatures touching the wearer",
                                    "unarmed strike +1 and +1d4"]),
    AEG + "Crossbow, Dwarven Mauler": dict(weapon=dict(dice="1d12", size=None),
                                           omit=["bonus against giants and goblinoids"]),
    AEG + "Create": dict(weapon=False, gap="source: row is a fragment of another entry"),
    AEG + "Piercing Tongue of Kath Kadan": dict(weapon=False,
                                                gap="needs primitive: Huge weapon damage scaling"),
    AEG + "Trees": dict(omit=["the staff's attack and tree animation"]),
    AEG + "Cacophony": dict(staff=True),
    AEG + "Destruction": dict(staff=True),
    AEG + "Fallen": dict(staff=True),
    AEG + "Glory": dict(staff=True),
    AEG + "Sacred Fire": dict(staff=True),
    AEG + "Spider": dict(staff=True),
    AEG + "Madness": dict(staff=True),
    AEG + "Goblin Lord": dict(staff=True),
    AEG + "Righteousness": dict(staff=True),
    # Burst properties: critical-hit dice per step of the multiplier
    # (abilities CRIT_RIDERS), beside the base property's rider the row states.
    MIC + "Acidic Burst": dict(property=dict(riders=[("acid", "1d6")],
                                             crit_riders=[("acid", "1d10")])),
    AEG + "Acidic Burst": dict(property=dict(riders=[("acid", "1d6")],
                                             crit_riders=[("acid", "1d10")]),
                               omit=["the 1d6 acid is the Corrosive property's (Arms and "
                                     "Equipment Guide), which the row says it functions as"]),
    MIC + "Screaming Burst": dict(property=dict(riders=[("sonic", "1d4")],
                                                crit_riders=[("sonic", "1d8")]),
                                  omit=["negated inside magical silence (no silence in the engine)",
                                        CRIT_IMMUNE]),
    MIC + "Psychokinetic Burst": dict(property=dict(riders=[("force", "1d4")],
                                                    crit_riders=[("force", "1d6")]),
                                      omit=[CRIT_IMMUNE,
                                            "hits incorporeal creatures through their miss chance"]),
    MIC + "Desiccating Burst": dict(gap=CRIT_CONDITION + " (fatigued) and critical dice doubled "
                                    "against plants and water elementals"),
    MIC + "Profane Burst": dict(gap="needs primitive: critical dice by target type (good outsiders) "
                                "and Constitution damage to a living wielder"),
    MIC + "Sacred Burst": dict(gap="needs primitive: critical dice by target type (evil outsiders) "
                               "and Charisma damage to an undead wielder"),
    MIC + "Doom Burst": dict(gap=CRIT_CONDITION + " (shaken 5 rounds, also on creatures immune "
                             "to critical hits)"),
    MIC + "Paralytic Burst": dict(gap=CRIT_CONDITION + " (paralyzed 1 round, Will DC 17)"),
    MIC + "Slow Burst": dict(gap=CRIT_CONDITION + " (slowed 3 rounds, Will DC 14)"),
    MIC + "Prismatic Burst": dict(gap=CRIT_CONDITION + " (prismatic spray, DC 20)"),
    MIC + "Heavenly Burst": dict(gap="needs primitive: critical-hit rider limited by target "
                                 "alignment (evil) with blindness"),
    MIC + "Maiming": dict(property=dict(profile=dict(extra_dice=[
        dict(value="1d6", per_multiplier=True)]))),
    MIC + "Fiercebane": dict(gap=TYPE + " (bane, its synergy prerequisite: +2 enhancement and "
                             "+2d6 against one type); critical dice against that type only"),
    MIC + "Dragonhunter": dict(gap="needs primitive: critical multiplier and ability damage limited "
                               "by target type (dragons)"),
    MIC + "Flesh Ring Of Scorn": dict(gap="needs primitive: automatic critical confirmation with "
                                      "damage to the wielder"),
    # ---------------------------------------------------------------- ELH
    ELH + "Acidic blast": dict(property=dict(riders=[("acid", "3d6")]),
                               omit=["more acid on a critical hit (" + CRIT + ")"]),
    ELH + "Fiery blast": dict(property=dict(riders=[("fire", "3d6")]),
                              omit=["more fire on a critical hit (" + CRIT + ")"]),
    ELH + "Icy blast": dict(property=dict(riders=[("cold", "3d6")]),
                            omit=["more cold on a critical hit (" + CRIT + ")"]),
    ELH + "Lightning blast": dict(property=dict(riders=[("electricity", "3d6")]),
                                  omit=["more electricity on a critical hit (" + CRIT + ")"]),
}

DMG_STAFFS = ("Charming", "Conjuration", "Defense", "Earth and Stone", "Enchantment",
              "Evocation", "Fire", "Frost", "Healing", "Life", "Passage", "Size Alteration",
              "Transmutation", "Abjuration", "Divination", "Illusion", "Illumination",
              "Necromancy", "Power", "Woodlands", "Swarming Insects")
for _name in DMG_STAFFS:
    SPECS.setdefault(DMG + _name, {})["staff"] = True
# Charge counts and a spell name the Codex scan misreads (the alternate DMG
# scan reads 1, 1 and Disintegrate).
SPECS[DMG + "Transmutation"]["ocr"] = [("(i charge)", "(1 charge)"), ("(4 charge)", "(1 charge)"),
                                       ("Distmlegntle", "Disintegrate")]

# ---------------------------------------------------------------- spells from items
# Rows that cast a named spell (spell-from-item): "spells" maps a rule label
# to dict(spell, uses | charges, cost, dc, slot, own, rounds, time):
#   slot   True: the wielder expends a prepared spell or slot of the spell's
#          level (runestaffs); an integer: of that level or higher
#   own    "own": the wielder's caster level; "max": the higher of the
#          wielder's and the item's (the sheet's "caster_level" param)
#   rounds the text's duration override ("as the spell, but ... N rounds")
# A spell no converter compiles leaves the row gapped with that spell's gap;
# "partial": True keeps the spells that convert and omits the rest.


def runestaff(per_day, *spells, **extra):
    """A Magic Item Compendium runestaff: each listed spell per_day times by
    expending an arcane slot of its level. The text does not say whose caster
    level applies; the rules use the row's."""
    omit = list(extra.pop("omit", []))
    omit.append("caster level: the row's (the text does not say whose applies)")
    return dict(partial=True, omit=omit, spells={
        s.title(): dict(spell=s, uses=per_day, slot=True) for s in spells}, **extra)


ROD_LEVEL = {"Lesser": 3, None: 6, "Greater": 9}   # SRD 3.5 Rods, Metamagic
for _op, _feat in (("empower", "Empower"), ("enlarge", "Enlarge"), ("extend", "Extend"),
                   ("maximize", "Maximize"), ("quicken", "Quicken"), ("silent", "Silent")):
    for _size, _top in ROD_LEVEL.items():
        SPECS[DMG + f"Metamagic, {_feat}" + (f", {_size}" if _size else "")] = dict(
            metamagic=dict(op=_op, max_level=_top, uses=3),
            omit=["the spell's level cap is the SRD 3.5 rod rule (3rd lesser, 6th normal, "
                  "9th greater); the Codex row does not state it"])

SPELL_GAP = "spell {}: {}"
SPECS.update({
    MIC + "Runestaff Of Fire": runestaff(3, "Burning Hands", "Fireball", "Wall of Fire"),
    MIC + "Runestatff Of Evocation": runestaff(2, "Chain Lightning", "Fireball", "Ice Storm",
                                               "Magic Missile", "Shatter", "Wall of Force"),
    MIC + "Runestaff Of Frost": runestaff(3, "Cone of Cold", "Ice Storm", "Wall of Ice"),
    MIC + "Runestaff Of Power": runestaff(
        1, "Cone of Cold", "Continual Flame", "Fireball", "Globe of Invulnerability",
        "Hold Monster", "Levitate", "Lightning Bolt", "Magic Missile", "Ray of Enfeeblement",
        "Wall of Force",
        worn=[("ac", 2, "luck"), ("fort", 2, "luck"), ("ref", 2, "luck"), ("will", 2, "luck")],
        omit=["+2 quarterstaff (the sheet's own weapon)",
              "smite: double melee damage after expending a 1st-level slot",
              "attunement penalties"]),
    MIC + "Runestaff Of The Assassin": runestaff(2, "Greater Invisibility", "Obscuring Mist",
                                                 "Pass without Trace", "Poison"),
    MIC + "Runestaff Of Enchantment": runestaff(3, "Crushing Despair", "Mass Suggestion",
                                                "Mind Fog", "Sleep", "Suggestion",
                                                "Hideous Laughter"),
    MIC + "Runestatff Of Forced Happiness": runestaff(2, "Celebration", "Irresistible Dance",
                                                      "Hideous Laughter"),
    MIC + "Runestaff Of Illusion": runestaff(1, "Disguise Self", "Major Image", "Mirror Image",
                                             "Mislead", "Persistent Image", "Rainbow Pattern"),
    MIC + "Runestaff Of Opening": runestaff(3, "Knock", "Open/Close", "Passwall", "Shatter"),
    MIC + "Runestaff Of Time": runestaff(1, "Expeditious Retreat", "Haste", "Temporal Stasis",
                                         "Time Stop"),
    MIC + "Runestaff Of Transmutation": runestaff(2, "Alter Self", "Baleful Polymorph", "Blink",
                                                  "Disintegrate", "Expeditious Retreat",
                                                  "Stone Shape"),
    MIC + "Runestatff Of Destruction": runestaff(1, "Disintegrate", "Earthquake", "Shatter"),
    MIC + "Gloves Of The Starry Sky": dict(
        spells={"Magic Missile": dict(spell="Magic Missile", uses=3, slot=1, own="own")},
        omit=["a light effect (illumination)"]),
    MIC + "Goggles Of The Golden Sun": dict(
        cl=5, spells={"Fireball": dict(spell="Fireball", uses=3, slot=3, own="max", dc=14)},
        omit=["immunity to blindness and dazzling", "caster level 5th read from OCR 'sth'"]),
    MIC + "Tanglepatch": dict(spells={"Tanglepatch": dict(spell="Entangle", charges=1, rounds=5)},
                              omit=["thrown up to 50 feet (the spell's range is used)"]),
    MIC + "Thorn Pouch": dict(
        pool=dict(uses=5), partial=True,
        spells={"Entangle Thorn": dict(spell="Entangle", rounds=9),
                "Spike Growth Thorn": dict(spell="Spike Growth", cost=3),
                "Wall of Thorns Thorn": dict(spell="Wall of Thorns", cost=5)},
        omit=["the thorn takes effect 1 round after it is dropped (the rule acts at once)"]),
    MIC + "Wg Lally Rod Of Escape": dict(
        partial=True, spells={"Jump": dict(spell="Jump", uses=2), "Knock": dict(spell="Knock", uses=2)},
        omit=["the 10-minute water-repelling ward"]),
    MIC + "Stormfire Ring": dict(powers={"Stormfire": dict(uses=5, time="main", effects=[
        dict(op="mod", stat="ac", value=0, group="faerie fire", until="end", turns=5,
             target="other", sr=True, cl=12),
        dict(op="dot", value="1d6", kind="electricity", rounds=5, target="other", sr=True, cl=12,
             group="cx.stormfire_ring")])},
        omit=["the faerie fire's 5-foot burst: one creature", "use while in wild shape"]),
    MIC + "Amulet Of Wordtwisting": dict(
        worn=[("skill.bluff", 2, "insight"), ("skill.diplomacy", 2, "insight"),
              ("skill.intimidate", 2, "insight"), ("skill.sense_motive", 2, "insight")],
        omit=["an orc wearer's +4 instead", "tongues once per day (no combat effect)"]),
    DMG + "Invisibility": dict(powers={"Invisibility": dict(at_will=True, time="main", effects=[
        dict(op="mod", stat="invisible", value=1, group="invisibility", until="start", turns=30)])},
        omit=["invisibility as the spell at CL 3rd: 3 minutes, ended by an attack"]),
    DMG + "Pearl of Power": dict(
        params={"slot": "slot1"}, needs=["$slot"],
        powers={"Pearl of Power": dict(uses=1, time="main", effects=[
            dict(op="restore", pool="$slot", value=1)])},
        omit=["the pearl's spell level is the sheet's slot pool (param slot)",
              "the two-spell pearl"]),
    AEG + "Commanding": dict(
        weapon=False,
        worn=[("skill.bluff", 2, "enhancement"), ("skill.diplomacy", 2, "enhancement"),
              ("skill.intimidate", 4, "enhancement")],
        omit=["suggestion once per day (" + "needs primitive: compulsion)",
              "Intimidate +2 instead of +4 while the weapon is sheathed"]),
    AEG + "Boots of the Sea": dict(worn=[("skill.swim", 10, "competence")],
                                   omit=["water walk and water breathing (no combat effect)"]),
    AEG + "Boots of Tracklessness": dict(powers={"Improved Invisibility": dict(
        uses=3, time="main", effects=[dict(op="mod", stat="invisible", value=1,
                                           group="cx.boots_of_tracklessness.invisible",
                                           until="end", turns=7)])},
        omit=["pass without trace (no combat effect)"]),
    AEG + "Mask of Lies": dict(worn=[("skill.bluff", 5)],
                               omit=["change self at will and undetectable alignment "
                                     "(no combat effect)"]),
    AEG + "Mask of the Feather Queen": dict(
        spells={"Fly": dict(spell="Fly", uses=1)},
        omit=["levitate and charm birds", "fly on another person: the rule targets the wearer"]),
    AEG + "Banner of Valor": dict(
        spells={"Healing Circle": dict(spell="Healing Circle", uses=3, cl=9)},
        omit=["remove fear at will", "healing circle's healing of the living (the PRC8 rule "
              "harms undead only)"]),
})

SPECS.update({
    MIC + "Runestatf Of The Artisan": runestaff(3, "Fabricate", "Major Creation", "Mending",
                                                "Minor Creation"),
    MIC + "Runestatfe Of Charming": runestaff(3, "Charm Monster", "Charm Person"),
    MIC + "Runestatf Of Divination": runestaff(2, "Detect Secret Doors", "Locate Creature",
                                               "Locate Object", "Prying Eyes", "Tongues",
                                               "True Seeing"),
    MIC + "Runestaff Of Earth And Stone": runestaff(3, "Move Earth", "Passwall"),
    MIC + "Runestatff Of Entrapment": runestaff(3, "Dimensional Anchor", "Resilient Sphere"),
    MIC + "Runestatff Of Ethereal Action": runestaff(3, "Blink", "Ethereal Jaunt"),
    MIC + "Runestaff Of Eyes": runestaff(3, "Arcane Eye", "Remove Blindness/Deafness",
                                         "See Invisibility"),
    MIC + "Runestatf Of Insanity": runestaff(2, "Confusion", "Insanity", "Lesser Confusion",
                                             "Weird"),
    MIC + "Runestaff Of Necromancy": runestaff(3, "Cause Fear", "Circle of Death", "Enervation",
                                               "Ghoul Touch", "Halt Undead", "Waves of Fatigue"),
    MIC + "Runestaff Of Passage": runestaff(3, "Astral Projection", "Dimension Door",
                                            "Greater Teleport", "Passwall", "Phase Door"),
    MIC + "Runestaff Of Size Alteration": runestaff(2, "Enlarge Person", "Mass Enlarge Person",
                                                    "Mass Reduce Person", "Reduce Person",
                                                    "Shrink Item"),
    MIC + "Runestaff Of Transportation": runestaff(3, "Blink", "Dimension Door", "Teleport"),
    MIC + "Runestaff Of The Undead Slayer": runestaff(3, "Death Ward", "Detect Undead",
                                                      "Disrupting Weapon", "Searing Light",
                                                      "Undeath to Death"),
    MIC + "Runestaff Of The Undying": runestaff(2, "Animate Dead", "Create Undead"),
    MIC + "Runestaff Of Vision": runestaff(3, "Darkvision", "See Invisibility", "True Seeing"),
})

# Rows whose named spell or effect no converter or primitive covers: the gap
# names the precise blocker (wave 4 review of the "spell effect" triage).
U = "no combat effect: utility"
DV = "no combat effect: divination"
CL_MOD = "needs primitive: caster level modifier"
NEXT = "needs primitive: modifier on the next spell cast (by school, descriptor or level)"
COUNTER = "needs primitive: counterspell"
TRAP = "needs primitive: triggered magic trap (glyph, symbol or sigil)"
_GAPS = {
    ELH + "Great reflection": "spell Spell Turning: needs primitive: spell turning",
    ELH + "Epic spellcaster": "out of combat: epic spell development (Spellcraft for epic spells)",
    ELH + "The path": U,
    ELH + "Restless death": "needs primitive: turn or rebuke undead",
    ELH + "Excellent magic": "out of combat: experience point costs",
    MIC + "Dispelling": "needs primitive: dispel magic",
    MIC + "Dispelling, Greater": "needs primitive: dispel magic",
    MIC + "Illusion Theft": "needs primitive: dispel magic",
    MIC + "Impedance": "needs primitive: impeded spellcasting (a check to cast each spell)",
    MIC + "Amulet Of Toxin Delay": "needs primitive: poison",
    MIC + "Ankh Of Ascension": CL_MOD,
    MIC + "Arcanist’S Gloves": CL_MOD,
    MIC + "Armband Of Maximized Healing": "needs primitive: metamagic limited by school or descriptor",
    MIC + "Artificer’S Monocle": U,
    MIC + "Beholder Crown": "needs converter: none of the item's spells converts (Charm Monster: "
                            "needs primitive: compulsion)",
    MIC + "Bracers Of Arcane Freedom": "needs primitive: somatic components (Still Spell)",
    MIC + "Bracers Of The Blast Barrier": "needs primitive: wall (persistent area of effect)",
    MIC + "Bracers Of Dawn": "spell Searing Light: no converted spell record",
    MIC + "Chasuble Of Fell Power": NEXT,
    MIC + "Circlet Of Rapid Casting": "needs primitive: quickening by charges spent per spell level",
    MIC + "Circlet Of Solace": "needs primitive: healing another creature",
    MIC + "Corsair’S Eyepatch": "spell See Invisibility: needs primitive: see invisibility",
    MIC + "Mask Of Silent Trickery": "needs primitive: metamagic limited by school or descriptor",
    MIC + "Mesmerist’S Gloves": "needs primitive: a second target for a single-target spell",
    MIC + "Ring Of Arcane Might": CL_MOD,
    MIC + "Ring Of The Forcewall": "needs primitive: wall (persistent area of effect)",
    MIC + "Ring Of Greater Counterspells": COUNTER,
    MIC + "Ring Of Mystic Healing": CL_MOD,
    MIC + "Ring Of Mystic Lightning": CL_MOD,
    MIC + "Ring Of Piercing Spells": NEXT,
    MIC + "Ring Of Silent Spells": "spell Silence: no converted spell record",
    MIC + "Ring Of Soulbound Protection, Greater": COUNTER,
    MIC + "Shadow Maniple": "needs primitive: trigger on casting a spell by descriptor",
    MIC + "Tabard Of The Disembodied": "needs primitive: ethereal state",
    MIC + "Vest Of The Master Evoker": NEXT,
    MIC + "Ehlonna'S Seed Pouch": "needs primitive: relic power (divine connection)",
    MIC + "Essentia Jewel": "needs primitive: essentia investment",
    MIC + "Glyph Seal": TRAP,
    MIC + "Glyph Seal, Greater": TRAP,
    MIC + "Horn Of Plenty": "out of combat: heroes' feast (the benefits follow a one-hour meal)",
    MIC + "Icy Strand Of The North": "spell Ice Storm: needs primitive: one spell resistance roll "
                                     "for several effects",
    MIC + "Rod Of Reversal": "spell Spell Turning: needs primitive: spell turning",
    MIC + "Rod Of Silence": "needs primitive: save bonus against a descriptor",
    MIC + "Scrying Beacon": DV,
    MIC + "Scrying Shard": DV,
    MIC + "Shackles Of Silence": "spell Silence: no converted spell record",
    MIC + "Truelight Lantern": "spell True Seeing: needs primitive: see invisibility",
    MIC + "Vest Of Free Movement": "spell Freedom of Movement: needs primitive: paralyzed condition",
    MIC + "Belt Of The Wide Earth": "spell Teleport: needs primitive: teleportation",
    MIC + "Periapt Of The Sullen Sea": "spell Freedom of Movement: needs primitive: paralyzed "
                                       "condition",
    MIC + "Caustic Veil": "needs primitive: trigger on a spell's damage this round",
    MIC + "Serpent Veil": "needs primitive: trigger on a spell's damage this round",
    MIC + "Turquoise Veil": "spell Flesh to Stone: needs primitive: petrification",
    MIC + "Phylactery Of Virtue": "needs primitive: save bonus against a descriptor",
    DMG + "Animal Friendship": "spell Charm Animal: needs primitive: compulsion",
    DMG + "Counterspells": COUNTER,
    DMG + "Friend Shield": "spell Shield Other: needs primitive: shared damage with an ally",
    DMG + "Regeneration": "out of combat: hourly natural healing",
    DMG + "Spell Turning": "spell Spell Turning: needs primitive: spell turning",
    DMG + "A more specific example": "source: example text of the rod of absorption, not an item",
    DMG + "Amulet of Proof against Detection and Location": DV,
    DMG + "Boots of Levitation": "spell Levitate: needs primitive: levitation",
    DMG + "Boots of Teleportation": "spell Teleport: needs primitive: teleportation",
    DMG + "Chime of Opening": U,
    DMG + "Crystal Ball": DV,
    DMG + "Dimensional Shackles": "needs primitive: teleportation",
    DMG + "Helm of Teleportation": "spell Teleport: needs primitive: teleportation",
    DMG + "Ring Gates": U,
    DMG + "Well of Many Worlds": U,
    DMG + "Boots of Dancing": "spell Irresistible Dance: needs primitive: compulsion",
    DMG + "Elask of Curses": "needs primitive: an effect on every creature in an area, the user "
                             "included",
    DMG + "Incense of Obsession": U,
    DMG + "Talisman of the Sphere": "needs primitive: sphere of annihilation control",
    DMG + "Absorption": "needs primitive: spell absorption",
    AEG + "Horseless Saddle": U,
    AEG + "Horseshoes of Thunder": "spell Shout: needs primitive: deafened condition",
    AEG + "Aquatic": U,
    AEG + "Radiant": U,
    AEG + "Shadowstrike": "needs primitive: a strike that denies the target its Dexterity bonus",
    AEG + "Arrow of Eyes": DV,
    AEG + "Dagger of Entry": U,
    AEG + "Javelin of Obliteration": "spell Disintegrate: partial save: different damage on a "
                                     "successful save",
    AEG + "Misdirection": U,
    AEG + "Warning": U,
    AEG + "Armband of Reduction": "spell Reduce Person: needs primitive: size change",
    AEG + "Boots of the Mountain King": STONESKIN,
    AEG + "Boots of Woodland Striding": U,
    AEG + "Candle of Icy Death": "needs primitive: an area that prevents healing",
    AEG + "Cloak of Shelter": U,
    AEG + "Idol of False Vision": U,
    AEG + "Lantern of Brightness": ("spell Sunbeam: needs primitive: blindness on a failed save, damage by "
                                     "creature type, beams over rounds"),
    AEG + "Medallion of the Lycanthrope": "needs primitive: compulsion (antipathy); melee "
                                          "weapons count as silver against lycanthropes only",
    AEG + "Mirror of Secrets Revealed": DV,
    AEG + "Saddle of Weather Protection": U,
    AEG + "Steadfast Stone": "needs primitive: wall (persistent area of effect)",
    AEG + "Yondalla’s Wagon Wheel": U,
}
for _k, _gap in _GAPS.items():
    SPECS.setdefault(_k, {})["gap"] = _gap

# ---------------------------------------------------------------- corpus translator, batch 1
# Rows read one by one from their full text (corpus-translator CONVERT pass).
# Each entry replaces whatever an earlier table set for the row. A verdict
# starting "no combat effect" or "source: no combat rule in the text" means
# the text states no fight effect (scripts/importers/noncombat.py records
# the row); every other gap names what the engine lacks.
ARMOR = "needs primitive: armor item (max Dex and check penalty)"
ARMOR_OMIT = "the {} itself (" + ARMOR + ")"
NC = "no combat effect: "
SEE_INVIS = "spell See Invisibility: needs primitive: see invisibility"
TELEPORT = "spell Dimension Door: needs primitive: teleportation"
FEAR = "needs primitive: fear conditions (panicked, frightened, shaken)"
CHA_SKILLS = ("bluff", "diplomacy", "disguise", "gather_information", "handle_animal",
              "intimidate", "perform", "use_magic_device")


def buff(stat, value, rounds, uses, name, time="swift", bonus="enhancement"):
    e = dict(op="mod", stat=stat, value=value, until="end", turns=rounds,
             group=f"cx.{name}.{stat}")
    if bonus:
        e["bonus"] = bonus
    return dict(uses=uses, time=time, effects=[e])


BATCH1 = {
    # ---- converted
    ELH + "Warlord's breastplate": dict(
        worn=[("cha", 4, "enhancement")],
        omit=[ARMOR_OMIT.format("+6 mithral breastplate"),
              "attracts followers as the Leadership feat (no combat effect)"]),
    MIC + "Bracers Of Dawn": dict(
        powers={"Searing Light": touch("3d8", None, uses=4, ranged=160)},
        omit=["searing light at caster level 6th: 3d8 ranged touch, medium range 160 feet "
              "(the spell's numbers; the text says 'as the spell')",
              "searing light's extra damage to undead and light-sensitive creatures",
              "the lantern beam (illumination)"]),
    MIC + "Breastplate Of Terror": dict(
        worn=[("dr", 2)],
        omit=[ARMOR_OMIT.format("+1 adamantine breastplate"),
              "the DR stacks only with class-feature DR (the engine adds every active DR)",
              "frightening a foe that just damaged you in melee, 1/day (" + FEAR + ")",
              "armor of the watching master set benefits"]),
    DMG + "Breastplate of Command": dict(
        worn=[("check.cha", 2, "competence")]
        + [("skill." + s, 2, "competence") for s in CHA_SKILLS],
        omit=[ARMOR_OMIT.format("+2 breastplate"),
              "turning checks and Leadership score (no combat effect)",
              "friendly troops within 360 feet braver (no rule stated)",
              "the wearer cannot hide"]),
    MIC + "Foxhide Armor": dict(
        worn=[("skill.hide", 2, "competence"), ("skill.move_silently", 2, "competence")],
        powers={"Fox's Cunning": buff("int", 4, 90, 1, "foxhide_armor")},
        omit=[ARMOR_OMIT.format("+1 leather"), "scent 2/day (senses on the sheet)",
              "pass without trace and woodland stride 3/day (no combat effect)"]),
    MIC + "Hawkfeather Armor": dict(
        worn=[("skill.spot", 5, "competence")],
        powers={"Eagle's Splendor": buff("cha", 4, 90, 1, "hawkfeather_armor"),
                "Wings": buff("flight", 60, 5, 3, "hawkfeather_armor_wings", bonus=None)},
        omit=[ARMOR_OMIT.format("+1 studded leather"), "good maneuverability"]),
    MIC + "Kyton Armor": dict(
        params={"bab": 5},
        derive={"chain_accuracy": ("bab", 1)},
        powers={"Chain Strike": dict(at_will=True, time="swift", effects=[dict(
            op="profile", accuracy="$chain_accuracy", dice="1d6", bonus=1,
            ability_terms={"attack": None, "damage": None})])},
        omit=[ARMOR_OMIT.format("+1 mithral shirt"),
              "the chain's +1 is the armor's enhancement bonus (param bab: the wearer's base "
              "attack bonus)", "an adjacent creature only"]),
    MIC + "Mithralmist Shirt": dict(
        powers={"Mithral Mist": veil(20, 10, uses=7, time="swift", name="mithralmist_shirt")},
        omit=[ARMOR_OMIT.format("+1 mithral shirt"),
              "the mist stays in the space where it was made (the rule follows the wearer)"]),
    AEG + "Pelt of Animal Senses": dict(
        worn=[("skill.listen", 2, "circumstance")],
        omit=["low-light vision and scent (senses on the sheet)",
              "animals' reactions (no combat rule)"]),
    MIC + "Ranged": dict(
        params={"dice": "1d8"},
        powers={"Thrown Shield": dict(at_will=True, time="main", effects=[dict(
            op="profile", accuracy="$ranged_attack", dice="$dice", bonus="$damage_bonus",
            ranged=True, max_range=30)])},
        omit=["dice: 1d6 for a buckler or light shield, 1d8 for a heavy shield (param dice); "
              "damage_bonus is Strength plus the shield's enhancement",
              "no shield bonus to AC until the shield returns before your next turn"]),
    MIC + "Roaring": dict(
        worn=[("initiative", 4, "competence")],
        omit=["turning back nonmagical projectiles dealing 10 or less (needs primitive: "
              "negating and reflecting a ranged hit)"]),
    MIC + "Rod Of Cats": dict(
        weapon=dict(base="quarterstaff", enhancement=1),
        worn=[("skill.hide", 5, "competence"), ("skill.move_silently", 5, "competence")],
        omit=["the masterwork second end of the quarterstaff",
              "low-light vision (senses on the sheet)",
              "spider climb or darkness 1/day (needs primitive: speed modifier; darkness area)",
              "the secret compartment"]),
    MIC + "Runestatff Of Ethereal Action": dict(
        weapon=dict(base="quarterstaff", enhancement=1),
        omit=["ghost touch (needs primitive: incorporeal targets)",
              "the masterwork second end of the quarterstaff",
              "blink and ethereal jaunt 3/day by expending a slot (spell Blink: needs "
              "primitive: blink; Ethereal Jaunt: needs primitive: ethereal state)"]),
    MIC + "Speed": dict(
        spells={"Haste": dict(spell="Haste", uses=3, rounds=1, time="swift")},
        omit=["haste lasts 1 round (the text's duration)"]),
    DMG + "Fire": dict(
        staff=True,
        ocr=[("* Burning hands (41 charge)",
              "* Burning hands (1 charge) * Fireball (1 charge) * Wall of fire (2 charges)")],
        omit=["spell list repaired from the alternate DMG scan (the Codex scan reads one "
              "spell, '41 charge')"]),
    DMG + "Illusion": dict(
        staff=True,
        ocr=[("Disguise self (1 charge", "Disguise self (1 charge)"),
             ("Minor image", "Mirror image"),
             ("Rainbow pattern (2 charges", "Rainbow pattern (2 charges)"),
             ("Persistent image (2 charges", "Persistent image (2 charges)")],
        omit=["spell names and charges checked against the alternate DMG scan"]),
    DMG + "Illumination": dict(
        staff=True,
        ocr=[("Flare (i charge)", "Flare (1 charge)"), ("Daylight (2 charges", "Daylight (2 charges)"),
             ("Sunburs (3 charges", "Sunburst (3 charges)"), ("CL 5th", "CL 15th")],
        omit=["caster level 15th and the spell list from the alternate DMG scan (the Codex "
              "scan reads 'CL 5th')"]),
    DMG + "Enchantment": dict(
        staff=True,
        ocr=[("Sleep (1 charge", "Sleep (1 charge)"),
             ("Toshia’s hideous laughter", "Hideous laughter")],
        omit=["spell names checked against the alternate DMG scan"]),
    # ---- no combat effect
    ELH + "Epic spellcaster": dict(gap=NC + "epic spell development (Spellcraft for epic spells)"),
    ELH + "Excellent magic": dict(gap=NC + "supplies an epic spell's experience point cost"),
    DMG + "A more specific example": dict(
        gap="source: no combat rule in the text (worked example of the rod of absorption, "
            "not an item)"),
    MIC + "Beastskin": dict(gap=NC + "armor keeps its form through wild shape"),
    MIC + "Called": dict(gap=NC + "calls the armor or shield to the wearer"),
    MIC + "Daylight": dict(gap=NC + "illumination"),
    MIC + "Deepdweller": dict(gap=NC + "underwater breathing, speech and vision"),
    DMG + "Earth and Stone": dict(gap=NC + "utility (passwall, move earth)"),
    MIC + "Runestaff Of Earth And Stone": dict(gap=NC + "utility (move earth, passwall)"),
    MIC + "Runestatf Of The Artisan": dict(
        gap=NC + "utility (fabricate, major creation, mending, minor creation)"),
    MIC + "Easy Travel": dict(gap=NC + "carrying load and overland march"),
    MIC + "Gilled": dict(gap=NC + "air breathing for a water breather"),
    MIC + "Landing": dict(gap=NC + "falling"),
    MIC + "Linked": dict(gap=NC + "telepathic bond"),
    MIC + "Masking": dict(gap=NC + "nondetection against divination"),
    DMG + "Regeneration": dict(gap=NC + "hourly natural healing and limb regrowth"),
    AEG + "Stylus of the Masterful Hand": dict(gap=NC + "Forgery checks"),
    # ---- blocked
    DMG + "Absorbing Shield": dict(gap=ARMOR + "; disintegrates objects only"),
    MIC + "Acidic": dict(gap="needs primitive: damage each round to a creature grappling the wearer"),
    MIC + "Anchoring": dict(gap="needs primitive: ability check modifier against bull rush, "
                                "overrun and trip only"),
    MIC + "Aporter": dict(gap=TELEPORT),
    MIC + "Armor Of The Fallen Leaves": dict(gap=ARMOR + "; relic power (divine connection)"),
    DMG + "Armor of Arrow Attraction": dict(gap="needs primitive: AC modifier against ranged "
                                                "attacks only"),
    DMG + "Armor of Rage": dict(gap="needs primitive: modifier to enemies' attack rolls against "
                                    "the wearer"),
    AEG + "Armor of Weapon Creation": dict(gap="needs primitive: weapons formed by an item"),
    MIC + "Averter": dict(gap="needs primitive: compulsion (aversion: creatures keep 30 feet away)"),
    MIC + "Axeblock": dict(weapon=False, worn=[], dr=(5, "bludgeoning or piercing")),
    MIC + "Hammerblock": dict(weapon=False, worn=[], dr=(5, "piercing or slashing")),
    MIC + "Spearblock": dict(weapon=False, worn=[], dr=(5, "bludgeoning or slashing")),
    MIC + "Exoskeleton Armor": dict(weapon=False, worn=[], dr=(5, "bludgeoning"),
                                    omit=[ARMOR_OMIT.format("+1 breastplate")]),
    AEG + "Bale Eye": dict(gap="spell Emotion: no converted spell record; needs primitive: save "
                               "bonus against a descriptor (fear)"),
    DMG + "Banded Mail of Luck": dict(gap="needs primitive: forcing a reroll of an attack roll "
                                          "made against the wearer"),
    MIC + "Bane Blind": dict(gap="needs primitive: invisibility against one creature type"),
    MIC + "Barricade Buckler": dict(gap="needs primitive: wall (persistent area of effect)"),
    MIC + "Blinking": dict(gap="spell Blink: needs primitive: blink (ethereal flicker)"),
    DMG + "Caster’s Shield": dict(gap=ARMOR),
    DMG + "Charming": dict(gap="needs primitive: compulsion (charm person, charm monster)"),
    AEG + "Clasp of the Elder": dict(gap="needs primitive: bonus conditional on the wearer's "
                                         "race (dwarf)"),
    DMG + "Conjuration": dict(gap="needs converter: no listed spell converts (Stinking Cloud, "
                                  "Cloudkill: effect only in description; Summon Monster VI: "
                                  "summoning record reads instantaneous)"),
    MIC + "Death Ward": dict(gap="needs primitive: immunity to death and negative energy effects"),
    AEG + "Disarmor": dict(gap="needs primitive: disarm attempt with a stated bonus as a "
                               "reaction to a melee hit"),
    MIC + "Dragonrider Armor": dict(
        resist=[("$kind", 10)],
        omit=["the +1 dragonhide full plate itself (armor item: max Dex and check penalty)",
              ENERGY_KIND + " (the breath weapon's energy of the scales' dragon)",
              "+5 Ride while riding a dragon (no mounted combat in the engine)",
              "feather fall when falling more than 5 feet"]),
    MIC + "Earthplate Armor": dict(gap=STONESKIN + "; " + ARMOR + "; needs primitive: "
                                       "tremorsense"),
    MIC + "Ectoplasmic Feedback": dict(gap=RETALIATE + " (incorporeal touch attacks only)"),
    MIC + "Ectoplasmic Wall": dict(gap="needs primitive: wall (persistent area of effect)"),
    MIC + "Energy Defense": dict(gap=RETALIATE),
    MIC + "Energy Immunity": dict(gap="needs primitive: energy immunity modifier"),
    MIC + "Fearsome": dict(gap=FEAR),
    MIC + "Menacing": dict(gap=FEAR),
    MIC + "Freedom": dict(gap="spell Freedom of Movement: needs primitive: immunity to "
                              "entangle, grapple and paralysis"),
    AEG + "Gazebane": dict(gap="needs primitive: gaze attacks"),
    MIC + "Ghost Ward": dict(gap="needs primitive: AC modifier against touch attacks only"),
    MIC + "Ghoul Shell Armor": dict(gap="spell Ghoul Touch: needs primitive: paralyzed condition"),
    AEG + "Glory": dict(gap="needs converter: no listed spell converts (Searing Light: "
                            "physical damage from a spell; Holy Smite: damage over a duration; "
                            "Sunbeam: line area)"),
    AEG + "Goblin Lord": dict(gap="needs converter: no listed spell converts (Protection from "
                                  "Law, Confusion, Unholy Blight); needs primitive: bonus "
                                  "conditional on the wielder's race"),
    MIC + "Heartening": dict(gap="needs primitive: temporary hit points"),
    MIC + "Horn Of Plenty": dict(gap="needs primitive: pre-fight buff from an hour-long meal "
                                     "(heroes' feast)"),
    AEG + "Madness": dict(gap="needs primitive: confused condition (random action, confusion, "
                              "insanity); spell Weird: effect only in description"),
    MIC + "Magic-Eating": dict(gap="needs primitive: healing triggered by a successful save "
                                   "against a spell"),
    MIC + "Manifester": dict(gap="needs primitive: power points spendable on one power only"),
    MIC + "Mantle Of The Predator": dict(gap="needs primitive: precision damage against foes "
                                             "denied their Dexterity bonus only (not flanked)"),
    MIC + "Millennial Chainmail": dict(gap=ARMOR + "; relic power (divine connection): fast "
                                                   "healing"),
    MIC + "Mindarmor": dict(gap="needs primitive: save bonus against a descriptor "
                                "(mind-affecting)"),
    DMG + "Necromancy": dict(gap="needs converter: no listed spell converts (Cause Fear, Ghoul "
                                 "Touch, Halt Undead, Waves of Fatigue, Circle of Death: effect "
                                 "only in description or ally buff; Enervation: negative levels)"),
    MIC + "Nimbleness": dict(gap="needs primitive: max Dex and armor check penalty modifiers"),
    DMG + "Passage": dict(gap=TELEPORT),
    AEG + "Plantbane": dict(gap="spell Antiplant Shell: needs primitive: barrier against a "
                                "creature type"),
    MIC + "Radiant": dict(
        resist=[(k, 10) for k in ("acid", "cold", "electricity", "fire", "sonic")],
        omit=["the armor itself (armor item: max Dex and check penalty)",
              "light for 1 round per point of damage absorbed (no light in the engine)"]),
    MIC + "Retaliation": dict(gap=RETALIATE),
    MIC + "Runestaff Of Eyes": dict(gap=SEE_INVIS),
    MIC + "Runestaff Of Vision": dict(gap=SEE_INVIS),
    MIC + "Runestatf Of Divination": dict(gap="spell True Seeing: needs primitive: see "
                                              "invisibility"),
    MIC + "Runestaff Of Necromancy": dict(gap="needs converter: no listed spell converts (Cause "
                                              "Fear, Circle of Death, Ghoul Touch, Halt Undead, "
                                              "Waves of Fatigue: effect only in description or "
                                              "ally buff; Enervation: negative levels)"),
    MIC + "Runestaff Of Passage": dict(gap=TELEPORT),
    MIC + "Runestaff Of Transportation": dict(gap=TELEPORT),
    MIC + "Runestaff Of Size Alteration": dict(gap="needs primitive: size change"),
    MIC + "Runestaff Of The Undead Slayer": dict(gap="needs converter: no listed spell converts "
                                                     "(Searing Light: physical damage from a "
                                                     "spell; Disrupting Weapon, Undeath to "
                                                     "Death, Death Ward: no structured effect)"),
    MIC + "Runestaff Of The Undying": dict(gap="needs primitive: animating undead minions "
                                               "(animate dead, create undead)"),
    MIC + "Runestatf Of Insanity": dict(gap="needs primitive: confused condition (confusion, "
                                            "insanity, lesser confusion); spell Weird: effect "
                                            "only in description"),
    MIC + "Runestatfe Of Charming": dict(gap="needs primitive: compulsion (charm person, charm "
                                             "monster)"),
    MIC + "Runestatff Of Entrapment": dict(gap="needs primitive: dimensional anchor and "
                                               "resilient sphere (planar travel block, force "
                                               "sphere)"),
    MIC + "Shield Of Mercy": dict(gap="needs primitive: healing another creature (spending a "
                                      "smite use)"),
    MIC + "Shield Of The Severed Hand": dict(gap=ARMOR + "; relic power (divine connection): "
                                                         "bull rush reaction"),
    MIC + "Shield Of Vigor": dict(gap="needs primitive: fast healing"),
    MIC + "Soulbound": dict(gap="needs primitive: essentia investment"),
    AEG + "Spider": dict(gap="needs converter: no listed spell converts (Spider Climb: speed "
                             "modifier; Web, Poison, Insect Plague: effect only in description; "
                             "Summon Swarm: uncontrolled swarm)"),
    AEG + "Spider Shield": dict(gap="needs primitive: an item that becomes a creature until "
                                    "slain (no stated duration)"),
    AEG + "Stonecunning": dict(gap=ARMOR + "; stonecunning, stone shape and stone tell have "
                                           "no combat effect"),
    MIC + "Styptic": dict(gap="needs primitive: bleeding and stabilization; chance to ignore "
                              "blood drain"),
    DMG + "Swarming Insects": dict(gap="needs converter: no listed spell converts (Summon "
                                       "Swarm: uncontrolled swarm; Insect Plague: effect only "
                                       "in description)"),
}
SPECS.update(BATCH1)

# ---------------------------------------------------------------- corpus translator, batch 2
# The next 120 queued rows, read one by one from their full text. Epic rows
# whose Codex scan is unreadable were checked against the alternate ELH scan
# in I:/Sourcebooks; only the numbers it gives are committed.
# 3.0 elemental resistance and protection from elements absorb a total per
# round, or until discharged, not a fixed amount from each attack (abilities
# ENERGY_RESIST_MOD is the 3.5 per-attack rule).
ENERGY_RES = ("needs primitive: energy absorption per round or up to a total (3.0 elemental "
              "resistance)")

ENERGY_IMMUNE = "needs primitive: energy immunity modifier"
STABILIZE = "needs primitive: bleeding and stabilization"
COMPULSION = "needs primitive: compulsion"
RANGED_AC = "needs primitive: AC modifier against ranged attacks only"
TEMP_HP = "needs primitive: temporary hit points"
NOT_CONCEALED = "needs primitive: ignoring a target's concealment"
ESSENTIA = "needs primitive: essentia investment"
BLINDSIGHT = ("needs primitive: blindsight granted by an item (the wearer's own vision is lost; "
              "immunity to gaze attacks and sight-based effects)")
HARDNESS = "needs primitive: object hardness (sunder)"
POWER_ATTACK, POWER_DAMAGE = 5, 2  # build.POWER_DEFAULTS: the sheet gives its own


def stone(dice):
    return dict(op="profile", accuracy="$ranged_attack", dice=dice, bonus=0, ranged=True,
                max_range=250)


BATCH2 = {
    # ---- converted
    MIC + "Tigerskin Armor": dict(
        worn=[("skill.climb", 2, "competence"), ("skill.hide", 2, "competence"),
              ("skill.jump", 2, "competence"), ("skill.move_silently", 2, "competence")],
        powers={"Cat's Grace": buff("dex", 4, 90, 1, "tigerskin_armor")},
        omit=[ARMOR_OMIT.format("+1 mithral shirt"),
              "scent 2/day for 5 rounds (senses on the sheet)",
              "two 1d4 claws with +5 feet of reach, 3/day for 5 rounds (needs primitive: "
              "natural weapons granted for a duration)",
              "the properties work in wild shape (no wild shape in the engine)"]),
    AEG + "Vampire Hunter": dict(
        params=dict(attack=POWER_ATTACK, damage_bonus=POWER_DAMAGE),
        derive={"stake_accuracy": ("attack", 1), "stake_bonus": ("damage_bonus", 1)},
        powers={"Wooden Stake": dict(at_will=True, time="main", effects=[dict(
            op="profile", accuracy="$stake_accuracy", dice="1d3", bonus="$stake_bonus",
            critical=19, power_category="light")])},
        omit=[ARMOR_OMIT.format("+3 banded mail"),
              "the stakes are +1 weapons (1d3, threat 19-20, piercing): attack and "
              "damage_bonus are the wielder's own, the rule adds the +1",
              "regrowing a removed stake is a full-round action (the rule draws a stake at will)",
              "daylight on command (illumination)",
              "protection from evil on command (needs primitive: protection against one "
              "alignment)",
              "sunburst and holy smite 1/day at caster level 15th (Sunburst: physical damage "
              "from a spell; Holy Smite: damage over a duration)",
              "+4 morale bonus on Will saves against domination (needs primitive: save bonus "
              "against a descriptor)",
              "vampires' energy drain reduced to one negative level, and a negative level on "
              "a non-good wearer (needs primitive: negative levels)"]),
    MIC + "Vanishing": dict(
        powers={"Vanishing": dict(uses=2, time="main", effects=[dict(
            op="mod", stat="invisible", value=1, group="invisibility", until="start",
            turns=30)])},
        omit=["3 minutes (30 rounds), ended by an attack as the invisibility spell",
              "inaudible and undetectable by nonmagical senses (senses on the sheet)",
              "creatures immune to mind-affecting effects perceive the wearer"]),
    AEG + "Whip of Obeyance": dict(
        weapon=False,
        worn=[("skill.handle_animal", 10, "circumstance")],
        omit=["the bonus applies only to creatures with Intelligence 2 or lower",
              "the masterwork riding whip itself"]),
    ELH + "Fortification": dict(
        weapon=dict(base="light mace", enhancement=3),
        omit=["the +3 light mace from the alternate ELH scan (the Codex scan reads "
              "'+3 leglit mace')",
              "cover improved to nine-tenths cover (+10 AC, +4 Reflex; needs primitive: cover)",
              "create food and water 3/day (no combat effect)",
              "stone wall 4/day (needs primitive: wall (persistent area of effect))",
              "the rod's other powers (OCR-damaged in both scans)"]),
    ELH + "Staff of rapid barrage": dict(
        pool=dict(charges=50),
        powers={"Magic Missile": dict(time="swift", effects=[dict(
                    op="energy", value=50, kind="force", target="other", sr=True, cl=25)]),
                "Fireball": dict(time="swift", effects=[dict(
                    op="energy", value="20d6", kind="fire", target="other", radius=20,
                    save="ref", dc=19, half=True, max_range=1400, sr=True, cl=25)])},
        omit=["spells and numbers read from the alternate ELH scan (the Codex scan is "
              "OCR-damaged): magic missile intensified and quickened, 5 missiles of 10 "
              "points; fireball heightened to 6th, enhanced and quickened, 20d6, DC 19; "
              "1 charge each; caster level 25th",
              "either power is a free action, once per round (swift in the engine)",
              "the missiles strike one target (no split between targets)",
              "fireball's long range at caster level 25th: 1,400 feet (the spell's range)",
              "staff charges: 50 (DMG staff rule); the sheet tracks recharging"]),
    MIC + "Bag Of Boulders": dict(
        pool=dict(uses=3),
        powers={"Boulder (1 charge)": dict(time="main", effects=[stone("2d6")]),
                "Boulder (2 charges)": dict(time="main", cost=2, effects=[stone("3d6")]),
                "Boulder (3 charges)": dict(time="main", cost=3, effects=[stone("4d6")])},
        omit=["range increment 50 feet; a thrown weapon's maximum of five increments "
              "(250 feet)", "drawing and throwing a stone is one standard action"]),
    MIC + "Blast Globes": dict(
        powers={"Blast Globes": dict(uses=1, time="main", effects=[
            dict(op="energy", value="10d6", kind="fire", target="other", radius=20,
                 save="ref", dc=15, half=True, max_range=400),
            dict(op="energy", value="2d6", kind="sonic", target="other", radius=20,
                 max_range=400)])},
        omit=["the globes strike one round after activation, as a free action (the rule "
              "strikes on activation)",
              "deafened 2d6 rounds, Fortitude DC 15 negates (needs primitive: deafened "
              "condition)",
              "pushed 1d6 squares, negated by the Reflex save (needs primitive: forced "
              "movement)"]),
    MIC + "Boots Of Tracklessness": dict(
        powers={"Greater Invisibility": dict(uses=1, time="main", effects=[dict(
            op="mod", stat="invisible", value=1, group="cx.boots_of_tracklessness_mic.invisible",
            until="end", turns=7)])},
        omit=["no tracks, as pass without trace (no combat effect)"]),
    AEG + "Bow of Arcane Might": dict(
        weapon=dict(base="composite longbow", enhancement=1),
        omit=["mighty (+2): the Strength bonus to damage is the sheet's damage_bonus",
              "sacrificing a prepared arcane spell or slot for +spell level damage on the next "
              "attack (needs primitive: damage bonus on the next attack only)"]),
    AEG + "Bow of the Solars": dict(
        weapon=dict(base="composite longbow", enhancement=2, size="large"),
        omit=["mighty (+5): the Strength bonus to damage is the sheet's damage_bonus",
              "every arrow a slaying arrow against a creature type the wielder chooses "
              "(needs primitive: death effect limited by creature type)"]),
    AEG + "Assassin’s Staff": dict(staff=True),
    # ---- no combat effect
    ELH + "Paradise": dict(gap=NC + "nondimensional refuge and faster natural healing"),
    ELH + "The path": dict(gap=NC + "tracking, scouting and maps"),
    DMG + "Bag of Devouring": dict(gap=NC + "cursed bag that swallows what is put into it"),
    MIC + "Belt Of Hidden Pouches": dict(gap=NC + "storage"),
    MIC + "Boots Of Landing": dict(gap=NC + "falling"),
    DMG + "Chime of Opening": dict(gap=NC + "utility (opens locks and portals)"),
    AEG + "Coin of Eternal Rest": dict(gap=NC + "protects a corpse from raising and undeath"),
    DMG + "Cloak of Poisonousness": dict(gap=NC + "cursed cloak that kills a wearer who "
                                                  "dons it"),
    DMG + "Crystal Ball": dict(gap=NC + "divination (scrying)"),
    MIC + "Crystal Mask Of Languages": dict(gap=NC + "languages"),
    # ---- blocked
    AEG + "Tessellated Armor": dict(gap=ARMOR + "; hypnotic pattern 1/day (needs primitive: "
                                                "fascinated condition)"),
    MIC + "Time Buttress": dict(gap="needs primitive: invulnerability to all attacks, spells "
                                    "and powers until the end of the next turn"),
    MIC + "Twilight": dict(gap="needs primitive: arcane spell failure chance"),
    MIC + "Vampire Hide Armor": dict(weapon=False, worn=[], dr=(5, "silver or magic"),
                                     omit=[ARMOR_OMIT.format("+1 studded leather")]),
    MIC + "Zombie Hide Armor": dict(weapon=False, worn=[], dr=(5, "slashing"),
                                    omit=[ARMOR_OMIT.format("+1 hide")]),
    MIC + "Variable": dict(gap=ARMOR + "; changing the shield's size"),
    AEG + "Variable Shield": dict(gap=ARMOR + "; changing the shield's size"),
    MIC + "Wight Armor": dict(gap="source: row merges several items (wight armor, wight hide "
                                  "shield); needs primitive: invisibility against one creature "
                                  "type (hide from undead), negative levels"),
    MIC + "Woodwalk": dict(gap="spell Tree Stride: needs primitive: teleportation"),
    MIC + "Wrapped Tower": dict(gap="needs primitive: paralyzed condition; total cover from a "
                                    "tower shield"),
    ELH + "Adamant law": dict(gap="source: full text unreadable (OCR) in the Codex row and the "
                                  "alternate ELH scan; spell Shield of Law: needs primitive: "
                                  "protection against one alignment; negative levels"),
    ELH + "Besiegement": dict(gap="source: full text unreadable (OCR) in the Codex row and the "
                                  "alternate ELH scan; dominate person (" + COMPULSION + "), "
                                  "stun and ram powers"),
    ELH + "Elemental immunity (acid)": dict(gap=ENERGY_IMMUNE),
    ELH + "Elemental immunity (cold)": dict(gap=ENERGY_IMMUNE),
    ELH + "Elemental immunity (electricity)": dict(gap=ENERGY_IMMUNE),
    ELH + "Elemental immunity (fire)": dict(gap=ENERGY_IMMUNE),
    ELH + "Elemental immunity (sonic)": dict(gap=ENERGY_IMMUNE),
    ELH + "Universal elemental immunity": dict(gap=ENERGY_IMMUNE),
    ELH + "Universal elemental resistance, major": dict(gap=ENERGY_RES),
    ELH + "Epic negation": dict(gap="needs primitive: suppressing a magic item's functions"),
    DMG + "Cancellation": dict(gap="needs primitive: suppressing a magic item's functions"),
    ELH + "Epic rulership": dict(gap=COMPULSION + " (command creatures within 360 feet)"),
    ELH + "Staff of domination": dict(gap=COMPULSION + " (dominate monster, demand, "
                                                       "geas)"),
    AEG + "Construct Control": dict(gap=COMPULSION + " (control of constructs)"),
    ELH + "Grimsoul": dict(gap=CRIT + " (the soul is bound in the pommel gem instead of extra "
                                      "damage); the row's name is Gripsoul in the alternate "
                                      "ELH scan"),
    ELH + "Invulnerability": dict(gap="source: full text unreadable (OCR) in the Codex row and "
                                      "the alternate ELH scan (the bonus values and the damage "
                                      "reduction are lost)"),
    ELH + "Nightmares": dict(gap="spell Wail of the Banshee: needs primitive: death effect "
                                 "(save or die); nightmare is out of combat"),
    ELH + "Rapid healing": dict(gap="source: full text unreadable (OCR) in the Codex row and "
                                    "the alternate ELH scan"),
    AEG + "Acidic": dict(gap="needs primitive: damage each round to a creature grappling the "
                             "wearer; energy immunity modifier"),
    MIC + "Amulet Of Catapsi": dict(gap="needs primitive: raising the power point cost of "
                                        "manifesting"),
    MIC + "Amulet Of Fortune Prevailing": dict(gap="needs primitive: save reroll chosen before "
                                                   "the outcome is known"),
    MIC + "Amulet Of Incarnum Shielding": dict(gap=ESSENTIA + " (immunity to incarnum drain)"),
    MIC + "Amulet Of Inviolate Form": dict(gap="needs primitive: negating polymorph and "
                                               "petrification effects"),
    MIC + "Amulet Of Retributive Healing": dict(gap="needs primitive: healing another creature "
                                                    "(the wearer is healed as much)"),
    MIC + "Amulet Of Second Chances": dict(gap="needs primitive: undoing the current turn"),
    MIC + "Amulet Of Teamwork": dict(gap="needs primitive: damage bonus while flanking; AC "
                                         "bonus usable only beside an ally; aid another"),
    MIC + "Amulet Of Tears": dict(gap=TEMP_HP),
    MIC + "Body Feeder": dict(gap=TEMP_HP + " on a confirmed critical hit"),
    MIC + "Armband Of Confrontation": dict(gap="needs feature: fighting challenge (PH2 knight)"),
    MIC + "Armband Of Elusive Action": dict(gap="needs primitive: avoiding one attack of "
                                                "opportunity"),
    AEG + "Armor of Vulnerability": dict(gap="needs primitive: every critical threat against "
                                             "the wearer confirms"),
    MIC + "Aroma Of Dreams": dict(gap="needs primitive: asleep condition (sleep cloud)"),
    AEG + "Arrow Catching": dict(gap=RANGED_AC + "; redirecting ranged attacks to the bearer"),
    MIC + "Crystal Of Arrow Deflection": dict(gap=RANGED_AC + "; Deflect Arrows"),
    MIC + "Arrow Of Biting": dict(gap="needs primitive: poison (initial and secondary ability "
                                      "damage)"),
    AEG + "Arrow of Disintegration": dict(gap="needs primitive: partial damage on a successful "
                                              "save (disintegrate)"),
    MIC + "Badge Of Valor": dict(gap="needs primitive: save bonus against a descriptor (charm, "
                                     "fear)"),
    MIC + "Bands Of Blood Rage": dict(gap="needs primitive: damage modifier limited to melee "
                                          "weapons (the 5 damage a round is the rage's cost)"),
    MIC + "Barbs Of Retribution": dict(gap="needs primitive: forcing an enemy to reroll a "
                                           "successful save"),
    MIC + "Bear Helm": dict(gap="needs primitive: halving one critical hit's or sneak attack's "
                                "damage (while raging)"),
    MIC + "Belt Of One Mighty Blow": dict(gap="needs primitive: damage bonus on the next attack "
                                              "only"),
    MIC + "Belt Of Theft-Healing": dict(gap="needs feature: spellthief steal spell"),
    MIC + "Belt Of Ultimate Athleticism": dict(gap="needs primitive: taking 10 or a natural 20 "
                                                   "on a skill check"),
    DMG + "Belt, Monk's": dict(gap="needs feature: monk AC bonus and unarmed damage by level"),
    AEG + "Binding": dict(gap="needs primitive: dimensional anchor (planar travel block)"),
    MIC + "Blast Disk": dict(gap="needs primitive: placed explosive set off by proximity or a "
                                 "timer"),
    MIC + "Blessed Bandage": dict(gap=STABILIZE),
    MIC + "Brooch Of Stability": dict(gap=STABILIZE),
    MIC + "Blighter’S Hex-Eye": dict(gap=TYPE + " (elves and plants)"),
    MIC + "Blindfold Of True Darkness": dict(gap=BLINDSIGHT),
    AEG + "Blindfold of True Darkness": dict(gap=BLINDSIGHT),
    MIC + "Boots Of Sidestepping": dict(gap="needs primitive: extra 5-foot step"),
    MIC + "Boots Of Tremorsense": dict(gap="needs primitive: tremorsense granted for a "
                                           "duration"),
    AEG + "Boots, Steadfast": dict(gap="needs primitive: immunity to trip and bull rush; set "
                                       "against a charge"),
    MIC + "Bracers Of Accuracy": dict(gap=NOT_CONCEALED + "; ignoring cover"),
    MIC + "Crystal Mask Of Visual Insight": dict(gap=NOT_CONCEALED),
    MIC + "Bracers Of Great Collision": dict(gap="needs primitive: extra damage dice chosen "
                                                 "after a confirmed critical hit"),
    MIC + "Bracers Of Lightning": dict(gap="needs primitive: weapon damage rider granted for a "
                                           "duration (shock)"),
    MIC + "Bracers Of Wind": dict(gap="needs primitive: modifier to enemies' ranged attack "
                                      "rolls against the wearer; attack modifier limited to "
                                      "ranged"),
    MIC + "Cape Of The Viper": dict(gap="needs primitive: polymorph (replacing the user's "
                                        "statistics)"),
    AEG + "Captain's Table": dict(gap="needs primitive: pre-fight buff from an hour-long meal "
                                      "(heroes' feast)"),
    AEG + "Carrying Capacity": dict(gap="source: row merges several items (a mount's carrying "
                                        "capacity and the amulet of ooze riding)"),
    MIC + "Censer Of The Last Breath": dict(gap="needs primitive: fog area (concealment by "
                                                "distance) that its user sees through; relic "
                                                "power (divine connection)"),
    MIC + "Charm Of Countersong": dict(gap="needs feature: bardic music countersong"),
    MIC + "Crest Of Bravery": dict(gap="needs feature: paladin aura of courage"),
    AEG + "Cinders of the Inferno": dict(gap="needs primitive: uncontrolled summoned creatures"),
    MIC + "Cloak Of Predatory Vigor": dict(gap="needs feature: rage or frenzy state"),
    MIC + "Cloak Of Quills": dict(gap="needs primitive: damage to creatures grappling the "
                                      "wearer"),
    MIC + "Cloak Of Soulbound Resistance, Greater": dict(gap=ESSENTIA),
    MIC + "Cloak Of The Salamander": dict(gap=RETALIATE),
    MIC + "Cloak Of Turn Resistance": dict(gap="needs primitive: turn resistance"),
    MIC + "Cloak Of Weaponry": dict(gap="needs primitive: drawing or stowing a weapon"),
    AEG + "Cloak of Affront": dict(gap="needs primitive: worn bonus that turns into a penalty "
                                       "after a Bluff or Diplomacy check (curse)"),
    MIC + "Cloudwalker Anklets": dict(gap="needs primitive: air walk at the wearer's own speed"),
    MIC + "Cobra Straps": dict(gap="needs primitive: 5-foot move after a charge attack without "
                                   "provoking"),
    MIC + "Collar Of Healing": dict(gap="needs primitive: healing another creature (a companion "
                                        "at any distance)"),
    MIC + "Counterstrike Bracers": dict(gap="needs primitive: attack of opportunity as a "
                                            "reaction to a missed melee attack"),
    MIC + "Crystal Of Adamant Armor": dict(gap=HARDNESS),
    MIC + "Crystal Of Adamant Weaponry": dict(gap=HARDNESS),
    MIC + "Crystal Of Arcane Steel": dict(gap="needs primitive: bonus to spells delivered "
                                              "through a melee weapon"),
    MIC + "Crystal Of Bent Sight": dict(gap="needs primitive: gaze attacks"),
    MIC + "Crystal Of Life Drinking": dict(gap="needs primitive: healing the wielder on each "
                                               "damaging hit (daily cap)"),
    MIC + "Crystal Of Screening": dict(gap="needs primitive: incorporeal attackers' touch "
                                           "attacks"),
    MIC + "Crystal Of Security": dict(gap="needs primitive: bonus on checks to resist disarm"),
    DMG + "Cube of Frost Resistance": dict(gap="needs primitive: area that absorbs energy "
                                               "damage"),
    AEG + "Dancing": dict(gap=ARMOR + "; an animated shield giving cover against one "
                                      "opponent"),
    MIC + "Deathstrike Bracers": dict(gap="needs primitive: critical hits and sneak attacks "
                                          "against creatures immune to them"),
    DMG + "Deck of Wlusions": dict(gap="needs primitive: illusory creatures (figments)"),
}
SPECS.update(BATCH2)

# ---------------------------------------------------------------- corpus translator, batch 3
# The next 120 queued rows (all flagged for a combat re-check), read one by
# one from their full text. Numbers an OCR scan lost were read from the
# alternate scan of the same book in I:/Sourcebooks; only the numbers are
# committed.
NONLETHAL = "needs primitive: nonlethal (subdual) damage"
COVER = "needs primitive: cover"
NEXT_HIT = "needs primitive: damage bonus on the next attack only"
GAZE = "needs primitive: gaze attacks"
TURN = "needs feature: turn or rebuke undead"
MARSHAL = "needs feature: marshal auras and grant move action"
ELDRITCH = "needs feature: warlock eldritch blast"
MIND_BLADE = "needs feature: soulknife mind blade"
REACH = "needs primitive: reach modifier"
FIGURINE = "the encounter declares the creatures summoned"

BATCH3 = {
    # ---- converted
    AEG + "Eager": dict(
        weapon=False, worn=[("initiative", 2)],
        omit=["+2 read from the alternate AEG scan (the Codex scan drops the number)",
              "drawing the weapon is a free action (no draw action in the engine)"]),
    DMG + "Evasion": dict(worn=[("evasion", 1)]),
    DMG + "Force Shield": dict(
        worn=[("ac", 2, "shield")],
        omit=["activated and deactivated at will as a free action (the rule keeps it on)"]),
    MIC + "Impervious Vestment": dict(
        worn=[("ac", 5, "armor")],
        omit=["blade barrier 1/day as a ringed wall around the wearer (needs primitive: wall "
              "(persistent area of effect))"]),
    MIC + "Harrow Rod": dict(powers={"Acid Cone": cone("9d6", "acid", 30, 17, uses=3)}),
    MIC + "Helm Of Wounding Sight": dict(
        powers={"Burning Light": cone("2d6", "fire", 60, 20, uses=3)},
        omit=["blinded 1 round, or dazzled 1 round on a successful save (needs primitive: "
              "blinded and dazzled conditions)", "the light it sheds on command (illumination)"]),
    MIC + "Lightning Gauntlets": dict(
        pool=dict(uses=3),
        powers={f"Lightning ({n} charge{'s' if n > 1 else ''})": dict(
            time="main", cost=n, effects=[dict(op="energy", value=dice, kind="electricity",
                                               target="other", save="ref", dc=14, half=True,
                                               max_range=5)])
            for n, dice in ((1, "2d6"), (2, "3d6"), (3, "4d6"))},
        omit=["an adjacent target (5 feet), no attack roll"]),
    MIC + "Noble Pennon": dict(
        pool=dict(uses=3),
        powers={f"{save_name} ({n} charge{'s' if n > 1 else ''})": dict(
            time="swift", cost=n, effects=[dict(op="mod", stat=stat, value=n + 1, bonus="morale",
                                                until="end", turns=3,
                                                group=f"cx.noble_pennon.{stat}")])
            for save_name, stat in (("Fortitude", "fort"), ("Will", "will")) for n in (1, 2, 3)},
        omit=["an immediate action (swift in the engine)",
              "+1 to the owner's knight's challenge DC (needs feature: knight's challenge)",
              "+2 damage on the owner's smite evil (needs feature: smite evil)",
              "the pennon flies within 60 feet of its owner"]),
    DMG + "Keoghtom's Ointment": dict(
        pool=dict(charges=5),
        powers={"Ointment": heal("1d8+5", None, time="main")},
        omit=["neutralize poison and remove disease (needs primitive: poison and disease)"]),
    MIC + "Gloves Of The Uldra Savant": dict(
        powers={"Ray of Frost": dict(at_will=True, time="main", effects=[dict(
            op="profile", accuracy="$ranged_touch_attack", dice="1d3", damage_kind="cold",
            touch=True, fury=False, ranged=True, max_range=35)])},
        omit=["ray of frost at caster level 5th: 1d3 cold, close range 35 feet (the spell's "
              "numbers)", "the frost property on a held weapon, 3/day for 5 rounds (needs "
                          "primitive: weapon damage rider granted for a duration)"]),
    MIC + "Radiant Sphere": dict(
        pool=dict(uses=3),
        powers={"Light Ray (1 charge)": dict(time="main", effects=[dict(
                    op="profile", accuracy="$ranged_touch_attack", dice="4d6", touch=True,
                    fury=False, ranged=True, max_range=60, only=dict(types=["undead"]))]),
                "Light Ray (2 charges)": dict(time="main", cost=2, effects=[dict(
                    op="profile", accuracy="$ranged_touch_attack", dice="6d6", touch=True,
                    fury=False, ranged=True, max_range=60, only=dict(types=["undead"]))])},
        omit=["the 3-charge ray's 2d6 to each other undead within 10 feet of the target "
              "(needs primitive: area centred on a touch-attack hit)",
              "recharging by turn undead or a light spell (" + TURN + ")",
              "the light it sheds (illumination)"]),
    DMG + "Flame Extinguishing": dict(
        pool=dict(uses=10),
        powers={"Quench Fire Creature": dict(time="main", cost=3, effects=[dict(
            op="profile", accuracy="$touch_attack", dice="6d6", touch=True, fury=False,
            only=dict(subtypes=["fire"]))])},
        omit=["extinguishing and suppressing fires (no fires in the engine)",
              "countering an instantaneous fire spell with a readied action (needs primitive: "
              "counterspell)"]),
    AEG + "Ghost Rod": dict(
        powers={"Ghost Touch": dict(at_will=True, time="main", effects=[dict(
            op="profile", accuracy="$touch_attack", dice="2d4", touch=True, fury=False,
            only=dict(subtypes=["incorporeal"]))])},
        omit=["becoming incorporeal 1/day for 15 rounds (needs primitive: incorporeal state)"]),
    MIC + "Quiver Of Energy": dict(
        property=dict(riders=[("$kind", "1d6")]), params=dict(ranged=True),
        omit=["only arrows or bolts left in the quiver for 1 round; the sheet's kind names "
              "the quiver's energy"]),
    AEG + "Fey Arrow": dict(
        property=dict(on_hit=[dict(op="mod", stat="ac", value=0, group="faerie fire",
                                   until="end", turns=50, target="other")]),
        params=dict(ranged=True),
        omit=["the +1 arrow: attack and damage_bonus are the wielder's own plus 1",
              "faerie fire from a 5th-level caster: 5 minutes (50 rounds)"]),
    DMG + "Golden Lions": dict(gap="needs primitive: summoned creature (" + FIGURINE + "; no "
                                   "lion card ships with the item)"),
    DMG + "Onyx Dog": dict(gap="needs primitive: summoned creature (" + FIGURINE + "; no "
                               "riding dog card ships with the item)"),
    DMG + "Periapt.of Wisdom": dict(
        worn=[("wis", "$bonus", "enhancement")], worn_range=(2, 6), params=dict(bonus=2),
        omit=["the periapt is +2, +4 or +6: the sheet's bonus names which"]),
    # ---- no combat effect
    DMG + "Dust of (usion": dict(gap=NC + "disguise (glamer)"),
    DMG + "Elixir of Truth": dict(gap=NC + "interrogation (truth compulsion)"),
    DMG + "Enemy Detection": dict(gap=NC + "divination (direction of enemies)"),
    AEG + "Eversoaking Sponge": dict(gap=NC + "utility (absorbs water)"),
    AEG + "Fharlanghn’s Lines": dict(gap=NC + "ship's rigging"),
    AEG + "Fruit Blossom Spike": dict(gap=NC + "food"),
    MIC + "Gloves Of Object Reading": dict(gap=NC + "divination (object history)"),
    MIC + "Goggles Of Lifesight": dict(gap=NC + "divination (alive, dead or undead)"),
    MIC + "Goodberry Bracelet": dict(gap=NC + "nourishment (goodberries)"),
    MIC + "Gwaeron’S Boots": dict(gap=NC + "no tracks or scent (pass without trace)"),
    DMG + "Helm of Opposite Alignment": dict(gap=NC + "cursed helm that changes alignment"),
    MIC + "Lenses Of Revelation": dict(gap=NC + "divination (a creature's nature)"),
    DMG + "Lyre of Building": dict(gap=NC + "construction"),
    MIC + "Magic Bedroll": dict(gap=NC + "rest; the row also holds the magic siphon"),
    DMG + "Medallion of Thought Projection": dict(gap=NC + "cursed medallion (false thoughts)"),
    DMG + "Mind Shielding": dict(gap=NC + "immunity to thought and alignment detection"),
    AEG + "Misdirection": dict(gap=NC + "misdirects divinations"),
    DMG + "Necklace of Strangulation": dict(gap=NC + "cursed necklace that kills a wearer "
                                                     "who dons it"),
    DMG + "Periapt of Foul Rotting": dict(gap=NC + "cursed periapt (weekly ability drain)"),
    DMG + "Personality": dict(gap=NC + "intelligent cloak (advice)"),
    DMG + "Philosopher's Stone": dict(gap=NC + "transmutes metal; oil of true resurrection"),
    AEG + "Portable Bridge": dict(gap=NC + "bridge"),
    AEG + "Preserving Jar": dict(gap=NC + "preservation"),
    DMG + "Random Generation": dict(gap=NC + "random staff table, not an item"),
    # ---- blocked
    MIC + "Devastation Gauntlets": dict(gap="needs primitive: extra damage dice chosen after a "
                                            "confirmed critical hit"),
    AEG + "Disarming": dict(gap="needs primitive: disarm check modifier"),
    MIC + "Dragon Spirit Cincture": dict(gap="needs feature: breath weapon"),
    AEG + "Droplets of the Storm": dict(gap="needs primitive: uncontrolled summoned creatures"),
    MIC + "Dust Of Dispersion": dict(gap="needs primitive: miss chance on ranged attacks "
                                         "passing through an area"),
    DMG + "Dust of Disappearance": dict(gap="needs primitive: duration rolled in dice (2d6 "
                                            "rounds); spell Greater Invisibility: source: no "
                                            "converted spell record"),
    AEG + "Eldritch Exhaust": dict(gap="needs feature: vehicles (a vehicle's fog, acid fog or "
                                       "cloudkill)"),
    MIC + "Elixir Of Adamantine Blood": dict(gap=TEMP_HP),
    AEG + "Elven Leaf Arrow": dict(gap=NONLETHAL + "; " + COMPULSION + " (charm monster)"),
    MIC + "Enveloping Pit": dict(gap="needs primitive: pit (falling into a hole); relic power "
                                     "(divine connection)"),
    MIC + "Ephod Of Authority": dict(gap=TURN),
    MIC + "Essentia Helm": dict(gap=ESSENTIA + "; the row also holds the executioner's hood "
                                               "(coup de grace)"),
    AEG + "Ethereal Bolt": dict(gap="needs primitive: miss chance on the wielder's own attacks; "
                                    "attacks through solid objects"),
    MIC + "Exploding Spike": dict(gap="needs primitive: proximity-triggered burst (mine)"),
    MIC + "Eyes Of Power Leech": dict(gap="needs feature: psionic power points"),
    DMG + "Eyes of Charming": dict(gap=COMPULSION + " (charm person by gaze)"),
    AEG + "Fearsome": dict(gap=ARMOR + "; " + FEAR),
    MIC + "Formless Vest": dict(gap="needs primitive: halving the damage of a critical hit or "
                                    "sneak attack"),
    DMG + "Gauntlet of Rust": dict(gap="needs primitive: destroying metal objects (rusting "
                                       "grasp)"),
    MIC + "Gauntlets Of Arrow Reflection": dict(gap="needs feature: Deflect Arrows (returning "
                                                    "a deflected attack)"),
    MIC + "Gauntlets Of Eldritch Energy": dict(gap=ELDRITCH),
    MIC + "Gloves Of Eldritch Admixture": dict(gap=ELDRITCH),
    MIC + "Gauntlets Of Energy Transformation": dict(gap="needs primitive: changing a weapon's "
                                                         "energy damage type"),
    MIC + "Gauntlets Of Ghost Fighting": dict(gap="needs primitive: incorporeal miss chance; "
                                                  + TYPE),
    MIC + "Gauntlets Of Giantfelling": dict(gap=NEXT_HIT + ", scaled by the target's size"),
    MIC + "Gauntlets Of Lassitude": dict(gap="needs primitive: slowed condition (spell Slow: "
                                             "buff on an ally at range)"),
    MIC + "Gauntlets Of Throwing": dict(gap="needs primitive: granting a melee weapon the "
                                            "throwing and returning properties"),
    DMG + "Gem of Seeing": dict(gap="spell True Seeing: needs primitive: true seeing granted "
                                    "by an item"),
    DMG + "Glove of Storing": dict(gap="needs primitive: drawing or stowing a weapon"),
    MIC + "Gloves Of Fortunate Striking": dict(gap="needs primitive: attack reroll before the "
                                                   "outcome is known"),
    MIC + "Gloves Of Incarnum Theft": dict(gap=ESSENTIA),
    MIC + "Gloves Of Spell Disruption": dict(gap="needs primitive: Concentration DC modifier "
                                                 "for a caster hit while casting"),
    MIC + "Gloves Of The Balanced Hand": dict(gap="needs feature: two-weapon fighting"),
    DMG + "Gloves of Arrow Snaring": dict(gap="needs feature: Snatch Arrows"),
    MIC + "Goggles Of Foefinding": dict(gap=COVER),
    AEG + "Goggles of Nightblindness": dict(gap="needs primitive: darkvision and blindness "
                                                "outside bright light (curse)"),
    MIC + "Greatreach Bracers": dict(gap=REACH),
    MIC + "Heartseeking Amulet": dict(gap="needs primitive: the next melee attack resolved as "
                                          "a touch attack"),
    MIC + "Helm Of Battle": dict(gap="needs primitive: bonus on the next bull rush, disarm, "
                                     "overrun, sunder or trip"),
    MIC + "Helm Of Gazes": dict(gap=GAZE),
    MIC + "Helm Of Heroes": dict(gap=MARSHAL),
    MIC + "Helm Of Tactics": dict(gap="needs primitive: damage bonus while flanking; " + MARSHAL),
    MIC + "Hexbands": dict(gap="needs feature: hexblade's curse"),
    AEG + "Incense of the Gorgon": dict(gap="needs primitive: petrification"),
    MIC + "Inquisitor Bracers": dict(gap="needs primitive: a spell effect delivered with a "
                                         "melee attack (cure moderate wounds); the row also "
                                         "holds the ki straps"),
    MIC + "Jumping Caltrops": dict(gap="needs primitive: caltrops"),
    AEG + "Ki Focus": dict(gap="needs feature: ki strike and Stunning Fist through a weapon"),
    DMG + "Lantern of Revealing": dict(gap="needs primitive: revealing invisible creatures in "
                                           "an area (invisibility purge)"),
    AEG + "Lawful": dict(gap=COMPULSION + " (command, calm emotions, hold monster); spell "
                                          "Order's Wrath: source: no converted spell record"),
    AEG + "Liberation": dict(gap="needs primitive: removing conditions (remove fear, remove "
                                 "paralysis, remove curse, break enchantment, freedom of "
                                 "movement)"),
    MIC + "Lightning Tunic": dict(gap=RETALIATE),
    MIC + "Mask Of Sweet Air": dict(gap="needs primitive: save bonus against a descriptor "
                                        "(stench, inhaled poison)"),
    AEG + "Merciful": dict(gap=NONLETHAL),
    MIC + "Mind Blade Gauntlet": dict(gap=MIND_BLADE),
    MIC + "Mind Blade Gauntlet, Greater": dict(gap=MIND_BLADE),
    MIC + "Mind Blade Gauntlet, Lesser": dict(gap=MIND_BLADE),
    MIC + "Mirror Of Suggestion": dict(gap=COMPULSION + " (suggestion by gaze)"),
    MIC + "Mirror Of Time Hop": dict(gap="needs primitive: removing a creature from the fight "
                                         "for a duration (time hop)"),
    AEG + "Mirror of Secrets Revealed": dict(gap="spell True Seeing: needs primitive: true "
                                                 "seeing granted by an item"),
    MIC + "Necklace Of Warning": dict(gap="needs primitive: AC modifier while flat-footed only"),
    DMG + "Negation": dict(gap="needs primitive: suppressing a magic item's functions"),
    DMG + "Net of Snaring": dict(gap="needs primitive: underwater combat; net"),
    MIC + "Pearl Of Breath Crisis": dict(gap="needs primitive: suffocation"),
    AEG + "Phylactery of Change": dict(gap="needs primitive: polymorph (replacing the user's "
                                           "statistics)"),
    MIC + "Piercer Cloak": dict(gap="needs primitive: higher ground"),
    AEG + "Pixie Dust": dict(gap=COMPULSION + " (charm person); size change"),
    MIC + "Portable Foxhole": dict(gap=COVER),
    AEG + "Potion of Watery Breath": dict(gap="needs primitive: knockdown on a failed Strength check"),
    AEG + "Precise": dict(gap="needs primitive: penalty for shooting into melee"),
    MIC + "Psionatrix": dict(gap="needs feature: psionic powers (save DC by discipline)"),
    AEG + "Quick-Loading": dict(gap="needs primitive: crossbow reloading actions"),
    MIC + "Rags Of Restraint": dict(gap="needs feature: Stunning Fist or ki power daily uses"),
    MIC + "Reach Gauntlets": dict(gap=REACH + "; needs feature: psionic power points"),
    MIC + "Rearguard’S Cape": dict(gap=MARSHAL),
    MIC + "Reciprocal Bracers": dict(gap="needs primitive: an automatic critical threat"),
    MIC + "Rela Spellsink Scarab": dict(gap="needs primitive: reducing a spell's damage by a "
                                            "dice roll (reaction)"),
    MIC + "Reliquary Holy Symbol": dict(gap=TURN),
    MIC + "Rending Gauntlets": dict(gap="needs primitive: extra damage on a second weapon's "
                                        "hit in one turn"),
}
SPECS.update(BATCH3)

# ---------------------------------------------------------------- corpus translator, batch 4
# The next 120 queued rows (combat re-checks and rows the non-combat screen
# wants a verdict on), read one by one from their full text. Epic Level
# Handbook rows the Codex scan garbles were read again from the alternate
# ELH scans and the PDF's own text layer in I:/Sourcebooks; only rules and
# numbers are committed.
NEXT_ATTACK = "needs primitive: attack bonus on the next attack only"
SWAP = "needs primitive: swapping positions with another creature"
POISON = "needs primitive: poison"
RELIC = "needs feature: relic power (divine connection)"
SENSES = "needs primitive: senses, climbing or non-combat movement"
ELH_OCR = ("the number is unreadable in the Codex row, the alternate ELH scans and the PDF "
           "text layer")


def pearl(dice, n):
    return dict(charges=n, time="main", effects=[dict(
        op="energy", value=dice, kind="acid", target="other", radius=20, save="ref", dc=19,
        half=True, max_range=50)])


BATCH4 = {
    # ---- converted
    MIC + "Ring Of Vanishing": dict(
        powers={"Vanishing": dict(uses=3, time="swift", effects=[dict(
            op="mod", stat="invisible", value=1, group="cx.ring_of_vanishing.invisible",
            until="end", turns=2)])},
        omit=["greater invisibility: not ended by attacking",
              "undetectable by hearing, scent, blindsense, blindsight or tremorsense (senses on "
              "the sheet)"]),
    MIC + "Vanisher Cloak": dict(
        pool=dict(uses=3),
        powers={"Vanish (1 charge)": dict(time="main", effects=[dict(
            op="mod", stat="invisible", value=1, group="invisibility", until="start",
            turns=4)])},
        omit=["invisibility as the spell: ended by an attack",
              "2 charges: the wearer and one adjacent ally for 3 rounds; 3 charges: the wearer "
              "and up to three adjacent allies for 2 rounds (needs primitive: buff on allies)"]),
    MIC + "Strand Of Acid Pearls": dict(
        powers={"Acid Pearl (3d6)": pearl("3d6", 2), "Acid Pearl (5d6)": pearl("5d6", 2),
                "Acid Pearl (7d6)": pearl("7d6", 2), "Acid Pearl (9d6)": pearl("9d6", 1)},
        omit=["a 20-foot-radius, 20-foot-high cylinder: a 20-foot radius",
              "each pearl is thrown once (charges); the cloud's damage is dealt once"]),
    MIC + "Veil Of Allure": dict(
        worn=[("spell_dc.enchantment", 2)],
        omit=["+2 to the Charisma-based save DCs of the wearer's extraordinary and "
              "supernatural abilities (needs primitive: save DC modifier for non-spell "
              "abilities)"]),
    MIC + "Vestments Of Ebonsilk": dict(
        worn=[("fort", 2, "resistance"), ("ref", 2, "resistance"), ("will", 2, "resistance")],
        omit=["only a chaotic evil, neutral evil or chaotic neutral wearer benefits (the sheet "
              "equips it only for one)",
              "relic powers: spider climb and freedom of movement (" + RELIC + ")"]),
    DMG + "Sword, Berserking": dict(
        weapon=dict(base="greatsword", enhancement=2),
        omit=["the wielder goes berserk as a barbarian's rage and attacks the nearest creature "
              "until no living thing remains within 30 feet (needs feature: barbarian rage; "
              "needs primitive: compulsion)"]),
    ELH + "Sonic blast": dict(
        property=dict(riders=[("sonic", "3d6")]),
        omit=["+3d6 read from the PDF text layer (the Codex scan garbles it)",
              "more sonic on a critical hit (" + CRIT + ")"]),
    AEG + "Thurible of Retribution": dict(gap=(
        "spell Command: " + COMPULSION + "; spell Doom: " + FEAR + "; spell Inflict Light "
        "Wounds: needs primitive: negative energy damage; prayer while the incense burns "
        "(duration unstated)")),
    MIC + "White Cloak Of The Spider": dict(gap=(
        "spell Hold Person: needs primitive: paralyzed condition; +2 on saves against poison ("
        + POISON + ")")),
    AEG + "Undying Staff": dict(gap="spell Animate Dead, Create Undead: needs primitive: "
                                    "creating undead (raised creatures)"),
    # ---- no combat effect
    AEG + "Restricting Band": dict(gap=NC + "restraint for a bound captive (Escape Artist DC "
                                             "25 or 30)"),
    DMG + "Ring Gates": dict(gap=NC + "transport between two rings"),
    MIC + "Ring Of Communication": dict(gap=NC + "communication"),
    MIC + "Rope Of Stone": dict(gap=NC + "rope hardened to stone"),
    AEG + "Rope of Stone": dict(gap=NC + "rope hardened to stone"),
    DMG + "Scarab of Death": dict(gap=NC + "cursed scarab that kills its carrier"),
    MIC + "Scentblinder": dict(gap=SENSES + " (masks scent)"),
    DMG + "Security": dict(gap=NC + "nondimensional refuge"),
    MIC + "Spool Of Endless Rope": dict(gap=NC + "rope"),
    DMG + "Talisman of Zagy": dict(gap=NC + "wish artifact or cursed stone of weight"),
    AEG + "Triton Shell": dict(gap=NC + "waterproof backpack"),
    DMG + "Unguent of Timelessness": dict(worn=False, gap=NC + "preserves once-living matter"),
    DMG + "Vacuous Grimoire": dict(gap=NC + "cursed book (permanent Intelligence and Wisdom "
                                            "drain on reading)"),
    DMG + "X-Ray Vision": dict(gap=NC + "sight through solid matter"),
    AEG + "Aquatic": dict(gap=NC + "movement through water"),
    # ---- blocked
    MIC + "Retributive Amulet": dict(gap=RETALIATE + " (half the damage it dealt)"),
    MIC + "Revelation Crystal": dict(gap="needs primitive: suppressing a struck creature's "
                                         "invisibility and concealment"),
    MIC + "Ring Of Antivenom": dict(gap=POISON + " (neutralize poison)"),
    MIC + "Ring Of Four Winds": dict(gap="needs primitive: AC modifier against a single attack "
                                         "(immediate action)"),
    MIC + "Ring Of Nine Lives": dict(gap="needs primitive: automatic healing when dropped to 0 "
                                         "hit points; turning a failed save into a success"),
    MIC + "Ring Of Positive Protection": dict(gap="needs primitive: immunity to positive-energy "
                                                  "healing"),
    MIC + "Ring Of The Darkhidden": dict(gap="needs primitive: invisibility to darkvision only "
                                             "(lighting)"),
    MIC + "Ring Of Vengeance": dict(gap=RETALIATE + " (on a critical hit; good wearer)"),
    MIC + "Robe Of Thunder": dict(gap=HALF_ENERGY + " (sonic; none on a successful save for half); "
                                      + RETALIATE),
    MIC + "Rod Of": dict(gap="needs primitive: a weapon whose wielder switches between eight "
                             "base forms (rod of surprises)"),
    MIC + "Rod Of Fumbling": dict(gap=COMPULSION + " (drop held items)"),
    MIC + "Rod Of Grievous Wounds": dict(gap="needs primitive: area damage limited to injured "
                                             "creatures"),
    MIC + "Rod Of Sliding": dict(gap="needs primitive: forced movement"),
    MIC + "Rod Of Sure Striking": dict(gap=NEXT_ATTACK + " (adjacent allies)"),
    MIC + "Rod Of Transposition": dict(gap=SWAP),
    MIC + "Transposer Cloak": dict(gap=SWAP),
    MIC + "Rod Of Undead Mastery": dict(gap="needs feature: rebuke and command undead"),
    MIC + "Ruby Cincture Of Immutability": dict(gap="needs primitive: polymorph, petrification "
                                                    "and disintegration effects"),
    DMG + "Rulership": dict(gap=COMPULSION + " (rule creatures within 120 feet)"),
    AEG + "Sacred": dict(gap=TURN),
    MIC + "Scepter Of The Netherworld": dict(gap=TURN),
    MIC + "Talisman Of Undead Mastery": dict(gap=TURN),
    AEG + "Saddle of Weather Protection": dict(gap="spell Protection from Elements: "
                                                   + ENERGY_RES),
    AEG + "Saddle of the Pegasus": dict(gap="needs feature: mounted combat (a flying mount)"),
    MIC + "Scarab Of Stabilization": dict(gap=STABILIZE),
    AEG + "Seeking": dict(gap=NOT_CONCEALED),
    MIC + "Sepulchral Vest": dict(gap="needs primitive: save bonus against effects of one "
                                      "creature type"),
    MIC + "Shard Of The Sun": dict(gap=RELIC + "; two searing light rays at different targets"),
    AEG + "Shards of the Fissure": dict(gap="needs primitive: uncontrolled summoned creatures"),
    MIC + "Shirt Of Wraith Stalking": dict(gap="needs primitive: invisibility against one "
                                               "creature type (hide from undead)"),
    DMG + "Silversheen": dict(weapon=False, gap="needs primitive: special material that replaces "
                                                "the weapon's own (alchemical silver for 1 hour)"),
    MIC + "Skirmisher Boots": dict(gap="needs feature: scout skirmish; needs primitive: extra "
                                       "attack after moving 10 feet"),
    MIC + "Skull Plaque": dict(gap="needs primitive: attack penalty for one creature type "
                                   "attacking the wearer"),
    DMG + "Slaying Arrow": dict(gap="needs primitive: death effect limited by target type"),
    MIC + "Snakeblood Tooth": dict(gap=POISON),
    MIC + "Soulbound, Greater": dict(gap=ESSENTIA),
    MIC + "Soulsmite Gauntlets": dict(gap=ESSENTIA + "; needs feature: smite opposition"),
    AEG + "Sparring Dummy of the Master": dict(gap="needs primitive: 5-foot step distance"),
    MIC + "Spellmight Bracers": dict(gap="needs primitive: trading an attack penalty for extra "
                                         "damage on a touch spell"),
    MIC + "Steadfast Boots": dict(gap="needs primitive: modifier on checks to resist bull rush, "
                                      "overrun and trip; weapon set against a charge"),
    MIC + "Surcoat Of Valor": dict(gap="needs feature: knight's challenge"),
    AEG + "Thurible of Divining": dict(gap="spell Prayer for as long as the incense burns "
                                           "(duration unstated); spell True Seeing: needs "
                                           "primitive: true seeing granted by an item"),
    MIC + "Torc Of Power Preservation": dict(gap="needs feature: psionic power points"),
    MIC + "Toxic Gloves": dict(gap=POISON + " (injury poison on the next hit)"),
    MIC + "True Strike Gauntlets": dict(gap=NEXT_ATTACK),
    AEG + "Universal Elemental Resistance, Minor": dict(gap=ENERGY_RES + " (15 per round of "
                                                            "each energy type)"),
    MIC + "Vambraces Of Warding": dict(gap=RANGED_AC),
    MIC + "Vampire Torc": dict(gap="needs primitive: healing equal to half the damage of the "
                                   "next hit"),
    MIC + "Veil Of Storms": dict(gap="needs primitive: prismatic effects (immunity to the "
                                     "yellow ray); the row's activated power is cut off"),
    AEG + "Vermin": dict(gap="needs primitive: immunity to mind-affecting effects; the row is a "
                             "fragment of a larger entry"),
    AEG + "Vicious": dict(property=dict(profile=dict(ranged=False, extra_dice=[dict(value="2d6")]),
                                        on_hit=[WIELDER_1D6])),
    MIC + "Water Cloak": dict(gap="needs primitive: save bonus and evasion against one energy "
                                  "type; " + COUNTER),
    AEG + "Wave has a special purpose": dict(gap=CRIT + " (horrid wilting against a "
                                                        "non-worshipper)"),
    AEG + "Whelm bears a minor curse": dict(gap="needs primitive: indoor or outdoor setting"),
    MIC + "Witchlight Reservoir": dict(gap=NEXT_HIT),
    ELH + "Acid warding": dict(gap=ENERGY_RES + " (the first 50 acid damage each round)"),
    ELH + "Cold warding": dict(gap=ENERGY_RES + " (cold; " + ELH_OCR + ")"),
    ELH + "Fire warding": dict(gap=ENERGY_RES + " (fire; " + ELH_OCR + ")"),
    ELH + "Sonic warding": dict(gap=ENERGY_RES + " (sonic; " + ELH_OCR + ")"),
    ELH + "Backstabber": dict(gap="needs feature: sneak attack (dice added to the wielder's "
                                  "sneak attack; " + ELH_OCR + ")"),
    ELH + "Chaosbringer": dict(gap=CRIT_GROWS + " (chaotic power) and negative levels"
                               + "; needs feature: barbarian rage"),
    ELH + "Distant shot": dict(gap="needs primitive: range increment penalty"),
    ELH + "Dread": dict(gap=TYPE + " (+4d6 and +4 enhancement against a designated foe); "
                        + CRIT),
    ELH + "Elven greatbow": dict(gap=NOT_CONCEALED + "; " + COVER + "; needs primitive: "
                                 "weapon that changes with the wielder's race"),
    ELH + "Everdancing": dict(gap="needs primitive: animated weapon that fights on its own"),
    ELH + "Everwhirling chain": dict(gap="needs primitive: unlimited attacks of opportunity; "
                                         "defending (enhancement moved to AC)"),
    ELH + "Exceptional arrow deflection": dict(gap="needs primitive: deflecting ranged attacks "
                                                   "with a Reflex save"),
    ELH + "Finaldeath": dict(gap=TYPE + " (dread against undead); needs primitive: immunity to "
                                        "energy drain"),
    ELH + "Holy devastator": dict(gap="needs feature: paladin wielder (holy power only in a "
                                      "paladin's hands) and smite evil"),
    ELH + "Unholy despoiler": dict(gap="needs feature: blackguard wielder (unholy power only in a "
                                       "blackguard's hands) and smite good"),
    ELH + "Mace of ruin": dict(gap="source: the enhancement bonus is unreadable (OCR) in the "
                                   "Codex row; needs primitive: ignoring hardness; critical "
                                   "hits against objects and constructs"),
    ELH + "Mighty disruption": dict(gap="needs primitive: destroyed-on-failed-save rider limited "
                                        "to undead"),
    ELH + "Shapeshifter's armor": dict(gap=ARMOR + "; needs primitive: polymorph"),
    ELH + "Stormbrand": dict(gap="source: weapon base unreadable in the Codex row, the "
                                 "alternate ELH scans and the PDF text layer"),
    ELH + "Triple-throw": dict(gap="needs primitive: duplicate thrown-weapon attacks"),
    ELH + "Unerring accuracy": dict(gap=NOT_CONCEALED + "; " + COVER),
    DMG + "Amulet of Mighty Fists": dict(gap="needs primitive: attack and damage enhancement "
                                             "limited to unarmed and natural attacks"),
    MIC + "Aquatic": dict(gap="needs primitive: underwater combat"),
    MIC + "Arcane Might": dict(gap="needs primitive: damage bonus on the next attack only "
                                   "(sacrificing a spell slot)"),
    AEG + "Axe of Storms": dict(gap="needs feature: two-weapon fighting (double weapon with "
                                    "enhancement split between heads)"),
    AEG + "Balanced": dict(gap="needs primitive: wielding a weapon one size larger in one "
                               "hand"),
    MIC + "Berserker": dict(gap="needs feature: barbarian rage"),
    MIC + "Binding": dict(gap="needs primitive: dimensional anchor (blocking teleportation)"),
    MIC + "Blindsighted": dict(gap="needs primitive: blindsight granted for a duration"),
    MIC + "Bloodfeeding": dict(gap="needs primitive: charges gained when the weapon deals "
                                   "damage"),
    MIC + "Blurstrike": dict(gap="needs primitive: target flat-footed against the next attack"),
    AEG + "Bow of the Steppes": dict(gap="needs feature: mounted combat (mounted archery "
                                         "penalties)"),
    DMG + "Bracers of Defenselessness": dict(gap="needs primitive: curse triggered by an enemy's "
                                                 "Challenge Rating"),
}
SPECS.update(BATCH4)

# ---------------------------------------------------------------- corpus translator, batch 5
# The next 120 queued rows: the Magic Item Compendium and Arms and Equipment
# Guide weapon and armor properties the keyword screen found no combat effect
# in, then Epic Level Handbook rows. Each was read from its full text. Rows
# the Codex scan cuts or garbles were read again from the MIC and AEG text
# layers and the alternate ELH scans in I:/Sourcebooks; only rules and
# numbers are committed.
FORCED = "needs primitive: forced movement"
FORMS = "needs primitive: a weapon whose wielder switches between base forms"
GHOST_TOUCH = "needs primitive: ghost touch (ignoring the incorporeal miss chance)"
PSIONIC = "needs feature: psionic power points"
RAGE = "needs feature: barbarian rage"
NEG_LEVELS = "needs primitive: negative levels"
SR_MOD = "needs primitive: spell resistance modifier"
DEFLECT = "needs primitive: deflecting ranged attacks with a Reflex save"
ELH_GARBLED = "source: the Codex scan and the alternate ELH scans garble the row"


def epic_power(name):
    return dict(gap=CRIT_GROWS + f" ({name} power, +3d6, +6d6 to +12d6 on a critical hit); " + NEG_LEVELS
                + " (one on a hit, more on a critical hit; three on a wielder of the opposed "
                "alignment)")


BATCH5 = {
    # ---- converted
    MIC + "Corrosive": dict(property=dict(riders=[("acid", "1d6")]),
                            omit=["activated and ended by command (on for the whole fight)"]),
    MIC + "Energy Aura": dict(property=dict(riders=[("$kind", "1d6")]),
                              omit=["acid, cold, electricity or fire, chosen when activated: "
                                    "the sheet's kind names it"]),
    MIC + "Collision": dict(property=dict(damage=5),
                            omit=["damage_bonus is the wielder's own plus the property's 5"]),
    MIC + "Deadly Precision": dict(
        property=dict(precision="1d6"),
        omit=["only for a wielder with sneak attack or sudden strike (the sheet equips it only "
              "for one); sudden strike's own trigger (denied Dexterity only)"]),
    MIC + "Impaling": dict(
        property=dict(riders=[]),
        powers={"Impaling Strike": dict(uses=3, time="main", effects=[dict(
            op="profile", accuracy="$attack", dice="$dice", bonus="$damage_bonus",
            critical="$critical", multiplier="$multiplier", touch=True)])},
        omit=["the swift activation makes the next attack in the turn a touch attack: here one "
              "attack against touch AC; a miss wastes the use"]),
    MIC + "Precise": dict(
        property=dict(profile=dict(ranged=True, shoot_into_melee=False)),
        params=dict(ranged=True),
        omit=["no -4 for shooting or throwing into melee; Precise Shot adds nothing more"]),
    MIC + "Crystal Echoblade": dict(
        weapon=dict(base="longsword", enhancement=1),
        omit=["+1 longsword read from the MIC text layer (the Codex scan cuts the row)",
              "sonic damage equal to half the bard level while using bardic music (needs "
              "feature: bardic music)"]),
    MIC + "Quarterstaff Of Battle": dict(
        weapon=dict(base="quarterstaff", enhancement=1),
        omit=["+1/+1 quarterstaff read from the MIC text layer (the Codex scan cuts the row); "
              "one end (needs feature: two-weapon fighting)",
              "Improved Disarm (needs primitive: disarm feats)",
              "deflecting ranged attacks for 2 rounds, 3/day (" + DEFLECT + ")",
              "speed on both ends for 5 rounds, 1/day (needs primitive: extra attack from a "
              "speed weapon)",
              "battlestrike 1/day: +2d6, prone and stunned 1 round, Fort DC 22 "
              "(" + NEXT_HIT + ")"]),
    AEG + "Changeling Spear": dict(
        weapon=dict(base="shortspear", enhancement=2),
        omit=["the +2 halfspear (3.0) in its shortspear form, one of the forms the text names; "
              "changing to a longspear or back (" + FORMS + ")"]),
    AEG + "Cutlass of Surety": dict(
        weapon=dict(base="short sword", enhancement=2),
        omit=["the wielder cannot be disarmed (needs primitive: immunity to being disarmed)"]),
    AEG + "Dagger of Entry": dict(
        weapon=dict(base="dagger", enhancement=1),
        omit=["+1 read as '+t' in the alternate AEG scan and checked against the market price "
              "(a +1 dagger and three 1/day spells, 18,502 gp)",
              "knock, find traps and detect secret doors 1/day (no combat effect)"]),
    AEG + "Flameshroud Axe": dict(
        weapon=dict(base="battleaxe", enhancement=3, riders=[("fire", "1d6")]),
        omit=["fire shield (chill), 1/day, full-round (" + RETALIATE + "; " + HALF_ENERGY + ")",
              "hardness 15, 30 hp (" + HARDNESS + ")"]),
    AEG + "Guardian Bow": dict(
        weapon=dict(base="composite longbow", enhancement=2),
        omit=["mighty (+3): the sheet's damage_bonus carries the Strength bonus",
              "firing provokes attacks of opportunity only from the target (needs primitive: "
              "attacks of opportunity for firing a ranged weapon)"]),
    AEG + "Incandescent Sword": dict(
        weapon=dict(base="greatsword", enhancement=4, properties=["holy"]),
        omit=["light in a 30-foot radius for a chaotic good wielder (no combat effect)"]),
    AEG + "Mace of Form": dict(
        weapon=dict(base="light mace", enhancement=2),
        omit=["bane (shapechanger) (" + TYPE + ")",
              "a hit forces a creature not in its natural form back to it, Fort DC 22 (needs "
              "primitive: polymorph)",
              "the wielder ignores shapechanging magic (needs primitive: polymorph)"]),
    AEG + "Spear of the Hunt": dict(
        weapon=dict(base="shortspear", enhancement=1),
        omit=["bane (animal) (" + TYPE + ")", "the Track feat outdoors (no combat effect)"]),
    DMG + "Maul of the Titans": dict(
        weapon=dict(base="greatclub", enhancement=3),
        omit=["triple damage against inanimate objects (" + HARDNESS + ")",
              "-4 on attacks for a wielder with Strength below 18 (the sheet's attack carries "
              "it)"]),
    DMG + "Trident of Fish Command": dict(
        weapon=dict(base="trident", enhancement=1),
        omit=["charm up to 14 HD of aquatic animals, Will DC 16, 3/day (" + COMPULSION + ")",
              "speak with animals (no combat effect)"]),
    DMG + "Robe of Powerlessness": dict(
        worn=[("str", -10), ("int", -10)],
        omit=["forgetting spells and magic knowledge (the sheet's spells)",
              "removal needs remove curse and heal (no combat effect)"]),
    ELH + "Epic splendor": dict(
        worn=[("cha", 8, "enhancement")],
        omit=["+8 read from the alternate ELH scan (the Codex scan garbles it)",
              "fine clothing 3/day and a mansion 1/week (no combat effect)"]),
    AEG + "Crazed": dict(
        powers={"Rage": dict(uses=1, time="main", effects=[
            dict(op="mod", stat="str", value=2, bonus="morale", group="cx.crazed.str",
                 until="end", turns=3),
            dict(op="mod", stat="con", value=2, bonus="morale", group="cx.crazed.con",
                 until="end", turns=3),
            dict(op="mod", stat="will", value=1, bonus="morale", group="cx.crazed.will",
                 until="end", turns=3),
            dict(op="mod", stat="ac", value=-1, group="cx.crazed.ac", until="end", turns=3)])},
        omit=["activation time unstated (a standard action here, as emotion)",
              "a raging barbarian's feat and skill restrictions (" + RAGE + ")",
              "does not stack with emotion (rage) or barbarian rage"]),
    AEG + "Feathered": dict(
        cl=5, spells={"Fly": dict(spell="Fly", uses=1)},
        omit=["caster level 5th: the scan reads 'Sth'", "up to 50 minutes of flight a day, divided as the wearer likes: one activation "
              "covers the fight"]),
    MIC + "Mac-Fuirmidh Cithern": dict(
        partial=True,
        spells={"Cure Light Wounds": dict(spell="Cure Light Wounds", uses=1),
                "Mage Armor": dict(spell="Mage Armor", uses=1),
                "Sleep": dict(spell="Sleep", uses=1)},
        omit=["needs 4 ranks in Perform (string instruments) (the sheet equips it only for "
              "such a wielder)", "+2 on Perform (string instruments) (no combat effect)"]),
    MIC + "Fochlucan Bandore": dict(
        partial=True,
        spells={"Flare": dict(spell="Flare", uses=1)},
        omit=["needs 2 ranks in Perform (string instruments) (the sheet equips it only for "
              "such a wielder)", "+2 on Perform (string instruments); light, mending and "
              "message (no combat effect)"]),
    MIC + "Angelhelm": dict(
        partial=True,
        spells={"Cure Critical Wounds": dict(spell="Cure Critical Wounds", uses=1)},
        omit=["only a good wearer benefits (the sheet equips it only for one)",
              "melee attacks count as good-aligned against DR (needs primitive: alignment for melee "
              "attacks only)",
              "dispel evil, DC 17 (needs primitive: dispelling)",
              "resist energy as the spell at the row's caster level 9: resistance 20 to acid or "
              "cold, the sheet's kind"],
        powers={"Resist Energy": dict(uses=1, time="main", effects=[dict(
            op="mod", stat="resist.$kind", value=20, until="encounter",
            group="cx.angelhelm.resist")])}),
    # ---- no combat effect
    MIC + "Hideaway": dict(gap=NC + "folds the weapon small to conceal it (+2 Sleight of Hand)"),
    AEG + "Shrinking": dict(gap=NC + "shrinks the weapon as shrink item"),
    AEG + "Proficient": dict(gap="engine built-in: proficiency is a sheet total (no "
                                 "nonproficiency penalty with this weapon)"),
    # ---- blocked
    MIC + "Brash": dict(gap=RAGE + " (3 more rounds of rage and immunity to fear while raging)"),
    MIC + "Brutal Surge": dict(gap="needs primitive: bull rush after a hit (" + FORCED[17:] + ")"),
    AEG + "Buffering": dict(gap="needs primitive: absorbing ability damage and energy drain"),
    MIC + "Changeling": dict(gap=FORMS + " (spear, shortspear, longspear)"),
    MIC + "Charging": dict(gap="needs feature: mounted combat (+2d6 on a mounted charge)"),
    MIC + "Consumptive": dict(property=dict(profile=dict(extra_dice=[dict(value="1d8", living=True)])),
                              omit=["activated and ended by command (on for the whole fight)"]),
    MIC + "Cursespewing": dict(gap=CRIT_CONDITION + " (-4 on attacks, saves and checks for 1 "
                                                    "minute)"),
    MIC + "Defensive Surge": dict(gap="needs primitive: AC bonus after a hit while fighting "
                                      "defensively or using Combat Expertise"),
    MIC + "Disarming": dict(gap="needs primitive: modifier on disarm attempts; immunity to "
                                "being disarmed"),
    MIC + "Dislocator": dict(gap=FORCED + " (teleporting the target 10 feet, Will DC 17)"),
    AEG + "Distracting": dict(gap="needs primitive: aura forcing a save each round on everyone "
                                  "fighting the wearer (daze, DC unstated); spell Hypnotic "
                                  "Pattern: " + COMPULSION),
    MIC + "Divine Wrath": dict(gap=TURN + " (expending a turning attempt); " + TYPE
                               + " (undead)"),
    MIC + "Dragondodger": dict(gap="needs primitive: evasion against breath weapons only"),
    MIC + "Dragondoom": dict(gap=TYPE + " (dragons, by size)"),
    MIC + "Energy Surge": dict(gap=NEXT_HIT + " (+3d6 energy after a hit, 1 + Con bonus a day); "
                               "functions as its prerequisite property"),
    MIC + "Ethereal Reaver": dict(gap=GHOST_TOUCH + "; " + SEE_INVIS),
    AEG + "Fierce": dict(gap="needs primitive: moving the Dexterity bonus from AC to damage"),
    MIC + "Fleshgrinding": dict(gap="needs primitive: a weapon left in the foe that damages it "
                                    "each round"),
    MIC + "Ghost Strike": dict(gap=GHOST_TOUCH + "; needs primitive: sneak attacks and critical "
                                                 "hits against undead"),
    AEG + "Grasping": dict(gap="needs primitive: modifier on trip and disarm attempts"),
    AEG + "Harmony": dict(gap="needs primitive: flanking bonus modifier (+4 instead of +2)"),
    MIC + "Hunting": dict(gap="needs feature: ranger favored enemy (+4 damage)"),
    MIC + "Illusion Bane": dict(gap="needs primitive: ignoring miss chances from illusions; "
                                    "dispelling illusions"),
    MIC + "Impact": dict(gap="needs primitive: doubled threat range on the wielder's own "
                             "weapon (a property, not a weapon of known base)"),
    MIC + "Incorporeal Binding": dict(gap=GHOST_TOUCH + "; needs primitive: suppressing a "
                                                        "struck creature's incorporeality"),
    MIC + "Knockback": dict(gap=FORCED + " (5 feet on the next hit, Fort DC 19)"),
    MIC + "Lucky": dict(gap="needs primitive: rerolling a failed attack roll"),
    MIC + "Metalline": dict(gap="needs primitive: special material chosen on activation "
                                "(adamantine, alchemical silver, cold iron or steel) replacing "
                                "the weapon's own"),
    MIC + "Mighty Smiting": dict(gap="needs feature: smite"),
    MIC + "Mindcrusher": dict(gap=PSIONIC + " (power point loss on a psionic creature; a creature "
                                            "with none takes 1 Wisdom damage, Will DC 17)"),
    MIC + "Mindfeeder": dict(gap=PSIONIC + " (temporary power points on a critical hit)"),
    MIC + "Mobility": dict(gap="needs primitive: AC modifier against attacks of opportunity "
                               "provoked by movement (Mobility)"),
    MIC + "Morphing": dict(gap=FORMS + " (any melee or thrown weapon of the same size)"),
    MIC + "Overhead Shield": dict(gap=ARMOR + " (+1 heavy steel shield); needs primitive: wall "
                                              "of force barrier"),
    MIC + "Power Storing": dict(gap=PSIONIC + " (a stored power released on a hit)"),
    MIC + "Psychic": dict(gap=PSIONIC + " (enhancement by power point reserve)"),
    MIC + "Quick Loading": dict(gap="needs primitive: crossbow reload time"),
    MIC + "Resounding": dict(gap="needs primitive: buff on allies triggered by a hit (+1 "
                                 "morale on attacks)"),
    MIC + "Scourge Of Pain": dict(gap="needs primitive: weapon base scourge; " + NONLETHAL
                                  + " (+1d8 rider); penalty for 1d4 rounds on a hit (Fort DC "
                                  "17)"),
    MIC + "Shadowstrike": dict(gap=REACH + "; needs primitive: a strike that denies the target "
                                           "its Dexterity bonus"),
    MIC + "Shielding": dict(gap=ARMOR + " (the weapon becomes a heavy steel shield)"),
    MIC + "Sizing": dict(gap="needs primitive: weapon size category changed in the fight"),
    MIC + "Sundering": dict(gap=HARDNESS + " (Improved Sunder and +1d6 on a sunder)"),
    MIC + "Vampiric": dict(property=dict(profile=dict(ranged=False, extra_dice=[
        dict(value="1d6", living=True, drain=True)]))),
    MIC + "Venomous": dict(gap=POISON + " (injury poison, Fort DC 14, 1d4 Str)"),
    MIC + "Weakening": dict(gap=CRIT_CONDITION + " (-4 Strength for 10 minutes)"),
    MIC + "Whirling": dict(gap="needs primitive: one attack against each opponent in reach "
                               "(Whirlwind Attack)"),
    DMG + "Spell Storing": dict(gap="needs primitive: spells stored in an item and cast by the "
                                    "wearer"),
    MIC + "Aberrant Sphere": dict(gap="needs primitive: summoned creature (" + FIGURINE + "; no "
                                      "choker, grick or carrion crawler card ships with the "
                                      "item); Will penalty while it serves"),
    MIC + "Adamantine Mind Blade Gauntlets": dict(gap=MIND_BLADE + " (treated as adamantine "
                                                                   "in place of a +1 property)"),
    MIC + "Anchoring, Greater": dict(gap="needs primitive: modifier on checks to resist bull "
                                         "rush, overrun and trip"),
    ELH + "Armor of the celestial battalion": dict(gap=ARMOR + "; needs primitive: flight "
                                                   "granted by armor; " + ELH_GARBLED),
    ELH + "Bulwark of the great dragon": dict(gap=ELH_GARBLED + " (the breath weapon's damage "
                                              "and the energy resistance value)"),
    ELH + "Chaotic power": epic_power("chaotic"),
    ELH + "Holy power": epic_power("holy"),
    ELH + "Lawful power": epic_power("lawful"),
    ELH + "Unholy power": epic_power("unholy"),
    ELH + "Dragonskin armor": dict(gap=ARMOR + "; " + ENERGY_IMMUNE + "; needs primitive: "
                                   "flight granted by armor"),
    ELH + "Epic absorption": dict(gap="needs primitive: spell absorption"),
    ELH + "Epic might": dict(gap=FORMS + "; " + ELH_GARBLED),
    ELH + "Epic wizardry (V)": dict(gap="needs primitive: extra spell slots granted by an item"),
    ELH + "Epic wizardry (VI)": dict(gap="needs primitive: extra spell slots granted by an item"),
    ELH + "Epic wizardry (VII)": dict(gap="needs primitive: extra spell slots granted by an "
                                          "item"),
    ELH + "Epic wizardry (VIII)": dict(gap="needs primitive: extra spell slots granted by an "
                                           "item"),
    ELH + "Epic wizardry (IX)": dict(gap="needs primitive: extra spell slots granted by an "
                                         "item"),
    ELH + "Infinite arrow deflection": dict(gap=DEFLECT + " (any number each round)"),
    ELH + "Ironskin": dict(gap="source: the damage reduction value and bypass are unreadable "
                               "(OCR; '10/55' in the alternate ELH scan)"),
    ELH + "Quarterstaff of alacrity": dict(gap="source: the staff's enhancement bonus is "
                                               "unreadable; needs primitive: extra attack from a "
                                               "speed weapon (both ends); " + DEFLECT),
    ELH + "Souldrinker": dict(gap=NEG_LEVELS + " (2d4 on damage); " + TEMP_HP),
    ELH + "Staff of fiery power": dict(gap=ELH_GARBLED + " (the staff's spell list and "
                                                         "charges)"),
    ELH + "Staff of nature's fury": dict(gap=ELH_GARBLED + " (the staff's spell list and "
                                                           "charges)"),
}
SPECS.update(BATCH5)


# Skill-modifier sweep (2026-12-09): rows the keyword triage tagged "needs
# primitive: skill modifier" although the engine has had skill.<name> and
# check.<ability> modifiers (abilities modifier_stat) since #245. Each row
# was read in full: a continuous or activated skill bonus converts; a bonus
# limited to a situation the engine does not track stays a gap naming it.
STR_SKILLS = ("climb", "jump", "swim")
GRAPPLE_MOD = "needs primitive: grapple check modifier"
SAVE_VS = "needs primitive: save bonus against a descriptor"


def drink(stats, rounds, name, bonus="competence"):
    """A one-dose potion or elixir: the bonuses for ``rounds`` rounds."""
    return dict(charges=1, time="main", effects=[
        dict(op="mod", stat=s, value=v, until="end", turns=rounds, bonus=bonus,
             group=f"cx.{name}.{s}") for s, v in stats])


def next_check(stats, uses, name, rounds=1, time="swift", bonus="competence", cost=None):
    """An activated bonus on the next check: held to the end of the turn."""
    power = dict(time=time, effects=[
        dict(op="mod", stat=s, value=v, until="end", turns=rounds, bonus=bonus,
             group=f"cx.{name}.{s}") for s, v in stats])
    if uses:
        power["uses"] = uses
    if cost:
        power["cost"] = cost
    return power


def brute(value):
    return next_check([("check.str", value)] + [("skill." + s, value) for s in STR_SKILLS],
                      None, "brute_gauntlets", bonus="morale", cost=value - 1)


BATCH6 = {
    # ---- converted: continuous skill and check bonuses
    DMG + "Climbing, Improved": dict(worn=[("skill.climb", 10, "competence")]),
    DMG + "Swimming, Improved": dict(worn=[("skill.swim", 10, "competence")]),
    AEG + "Mimicry": dict(
        worn=[("skill.disguise", 10, "competence"), ("skill.forgery", 10, "competence"),
              ("skill.use_magic_device", 10, "competence")],
        omit=["mimicking voices (Will DC 17 to detect) and ventriloquism at will "
              "(no combat effect)"]),
    AEG + "Choker of Eloquence": dict(
        worn=[("skill.diplomacy", 5, "competence"), ("skill.bluff", 5, "competence"),
              ("skill.perform", 5, "competence")],
        omit=["the lesser choker; the greater choker's +10 is another item",
              "Innuendo (a 3.0 skill with no 3.5 key)",
              "Perform is vocal only (the engine has one Perform skill)"]),
    AEG + "Equestrian’s Saddle": dict(
        worn=[("skill.ride", 10, "circumstance")],
        omit=["only while seated in the saddle on a horse (the sheet carries it on its "
              "mount)"]),
    AEG + "Trumpeter’s Gift": dict(
        worn=[("skill.perform", 5, "competence")],
        omit=["shout once per day (spell Shout: needs primitive: deafened condition); a "
              "horn below masterwork quality is destroyed by it"]),
    MIC + "Armbands Of Might": dict(
        worn=[("check.str", 2)] + [("skill." + s, 2) for s in STR_SKILLS],
        omit=["+2 melee damage on Power Attack attacks at -2 or worse (needs primitive: "
              "damage modifier limited to Power Attack)"]),
    MIC + "Battle Bridle": dict(
        worn=[("skill.ride", 5, "competence")],
        omit=["the benefit of Mounted Combat, or Ride-By Attack if you have it (needs "
              "primitive: mounted combat)", "only while mounted on the creature wearing it"]),
    MIC + "Riding Boots": dict(
        worn=[("skill.ride", 5, "competence")],
        omit=["only while mounted, on Ride checks in combat",
              "the Ride-By Attack feat and x4 lance criticals with Spirited Charge (needs "
              "primitive: mounted combat)"]),
    MIC + "Harmonizing": dict(
        worn=[("skill.perform", 2, "competence")],
        omit=["Perform (sing) only (the engine has one Perform skill)",
              "the weapon continuing a bardic music effect for 10 rounds (needs feature: "
              "bardic music)"]),
    MIC + "Spare Hand": dict(
        worn=[("skill.climb", 2, "competence"), ("skill.escape_artist", 2, "competence")],
        omit=["the +2 on grapple checks (" + GRAPPLE_MOD + ")",
              "only while the hand carries nothing (the rule assumes it is empty)",
              "holding items and the infusion-powered stowing, shield and off-hand weapon "
              "(needs primitive: artificer infusions)"]),
    MIC + "Eager": dict(
        worn=[("initiative", 2)],
        omit=["+2 damage in the surprise round and first round (needs primitive: damage "
              "modifier limited to the first round)",
              "drawing the weapon as a free action (the engine draws no weapons)"]),
    MIC + "Warning": dict(worn=[("initiative", 5, "insight")]),
    # ---- converted: potions, elixirs and activated bonuses
    DMG + "Elixir of Hiding": dict(powers={"Elixir of Hiding": drink(
        [("skill.hide", 10)], 600, "elixir_of_hiding")}),
    DMG + "Elixir of Swimming": dict(powers={"Elixir of Swimming": drink(
        [("skill.swim", 10)], 600, "elixir_of_swimming")}),
    DMG + "Elixir of Vision": dict(powers={"Elixir of Vision": drink(
        [("skill.search", 10)], 600, "elixir_of_vision")}),
    AEG + "Potion of Animal Senses": dict(
        powers={"Potion of Animal Senses": drink([("skill.listen", 2)], 600,
                                                 "potion_of_animal_senses", "circumstance")},
        omit=["low-light vision and scent for the hour (senses on the sheet)"]),
    MIC + "Brute Gauntlets": dict(
        pool=dict(uses=3),
        powers={"1 Charge": brute(2), "2 Charges": brute(3), "3 Charges": brute(4)},
        omit=["the morale bonus on melee weapon damage (needs primitive: damage modifier "
              "limited to melee attacks)"]),
    MIC + "Gloves Of Manual Prowess": dict(
        pool=dict(uses=3),
        powers={f"{n} Charge{'s' if n > 1 else ''}": next_check(
            [("skill." + s, v) for s in ("disable_device", "forgery", "open_lock",
                                         "sleight_of_hand", "use_rope")],
            None, "gloves_of_manual_prowess", cost=n) for n, v in ((1, 5), (2, 7), (3, 10))},
        omit=["the next check only, begun within 1 round, never taking 10 or 20 (the rule "
              "lasts to the end of the turn)"]),
    MIC + "Wink Brooch": dict(
        powers={"Wink Brooch": next_check([("skill.bluff", 2), ("skill.diplomacy", 2)], 3,
                                          "wink_brooch")},
        omit=["a single Bluff or Diplomacy check (the rule lasts to the end of the turn)"]),
    MIC + "Silkslick Belt": dict(
        powers={"Silkslick Belt": next_check([("skill.escape_artist", 10)], 1,
                                             "silkslick_belt", rounds=2)},
        omit=["the next Escape Artist check only (the rule lasts to the end of your next turn)",
              "escaping a grapple or pin as a move action (needs primitive: escape action "
              "economy)"]),
    # ---- still gaps, with the reason the skill modifier does not cover them
    AEG + "Blade of Deception": dict(gap="needs primitive: feint in combat (the Bluff bonus "
                                         "applies only to feints; free movement from the "
                                         "feint's target)"),
    AEG + "Bridle of Ease": dict(gap="no combat effect: Handle Animal when training a mount"),
    AEG + "Filcher’s Friend": dict(gap="no combat effect: draws loose coins; Pick Pocket with "
                                       "metal objects"),
    AEG + "Oracle Beads": dict(gap="no combat effect: Scry (a 3.0 skill) and divination"),
    AEG + "Pitons, Burrowing": dict(gap=TYPE + " (1d8 in melee against creatures of earth or "
                                          "stone); the Climb bonus only with climbing gear"),
    AEG + "Sweeping": dict(gap="needs primitive: check modifier limited to trip attempts (+4 "
                               "on the Strength check to trip with the weapon)"),
    DMG + "Bracers of Archery, Greater": dict(gap="needs primitive: attack and damage modifier "
                                                  "limited to one weapon group (bows); bow "
                                                  "proficiency"),
    DMG + "Eyes of Doom": dict(gap=GAZE + " (doom, and fear once per week); the row runs on "
                                          "into Eyes of the Eagle"),
    DMG + "Goggles of Minute Seeing": dict(gap="no combat effect: Search for secret doors and "
                                               "traps within 1 foot"),
    DMG + "Magic": dict(gap="no combat effect: comprehend languages and read magic; Decipher "
                            "Script"),
    MIC + "Belt Of The Champion": dict(gap="needs primitive: item benefit limited by the "
                                           "wearer's alignment (belt of giant strength +2) and "
                                           "relic connection (Strength checks, saves against "
                                           "fear)"),
    MIC + "Blindhelm": dict(gap=SAVE_VS + " (gaze attacks); blindsense 5 feet (senses on the "
                                          "sheet)"),
    MIC + "Bracers Of Aerial Combat": dict(gap="needs primitive: attack modifier while the "
                                               "attacker or the foe is airborne"),
    MIC + "Bracers Of Opportunity": dict(gap="needs primitive: attack of opportunity modifier "
                                             "and an extra attack of opportunity"),
    MIC + "Camouflage Paint": dict(gap="needs primitive: skill modifier only while the user "
                                       "stays stationary (Hide)"),
    MIC + "Crystal Mask Of Knowledge": dict(gap="no combat effect: one Knowledge skill chosen "
                                                "at creation"),
    MIC + "Crystal Of Glancing Blows": dict(gap=GRAPPLE_MOD + " (only to prevent a grapple "
                                                              "being initiated)"),
    MIC + "Crystal Of Lifekeeping": dict(gap=SAVE_VS + " (energy drain, inflict spells, death "
                                                       "effects); a reroll of a failed save"),
    MIC + "Crystal Of Mind Cloaking": dict(gap=SAVE_VS + " (mind-affecting); a reroll of a "
                                                         "failed save"),
    MIC + "Crystal Of Stamina": dict(gap=SAVE_VS + " (disease and poison); a reroll of a "
                                                   "failed save"),
    MIC + "Dispelling Cord": dict(gap="needs primitive: dispel check modifier"),
    MIC + "Farspeaking Amulet": dict(gap="no combat effect: telepathic conversation"),
    MIC + "Gloves Of The Titan’S Grip": dict(gap=GRAPPLE_MOD + " (+8 for 7 rounds on entering "
                                                               "a grapple, 3/day)"),
    MIC + "Goggles Of The Ebon Hunter": dict(gap="needs primitive: attack and damage modifier "
                                                 "limited to ranged weapons; darkvision (senses "
                                                 "on the sheet)"),
    MIC + "Headband Of The Lorebinder": dict(gap="no combat effect: bardic knowledge and read "
                                                 "magic"),
    MIC + "Infinite Scrollcase": dict(gap="needs primitive: casting defensively (Concentration "
                                          "+4 for scrolls from the case)"),
    MIC + "Lenses Of True Form": dict(gap="needs primitive: forcing a shapechanger to its "
                                          "natural form (Will DC 14)"),
    MIC + "Lore Gem": dict(gap="no combat effect: Knowledge after a round of contemplation; "
                               "a spellbook"),
    MIC + "Map Of Unseen Lands": dict(gap="no combat effect: Knowledge (geography), Survival "
                                          "and mapping"),
    MIC + "Pendant Of Joy": dict(gap="no combat effect: Diplomacy within 30 feet"),
    MIC + "Pipes Of Frenzied Revelry": dict(gap="needs primitive: confusion (relic power, "
                                                "Will DC 16 each round of piping)"),
    MIC + "Rapidstrike Bracers": dict(gap="needs primitive: attack modifier limited to a "
                                          "flurry of blows"),
    MIC + "Ring Of Dragon Friendship": dict(gap=COMPULSION + " (suggestion on a dragon, "
                                                             "1/day)"),
    MIC + "Rock Boots": dict(gap="needs primitive: modifier on checks to resist bull rush and "
                                 "trip; ignoring difficult terrain"),
    MIC + "Rope Of Climbing, Superior": dict(gap="no combat effect: an animated climbing "
                                                 "rope"),
    MIC + "Scrolls Of Uncertain Provenance": dict(gap="no combat effect: Knowledge and "
                                                      "relic pacts read over hours"),
    MIC + "Scry Shroud": dict(gap=SAVE_VS + " (divination spells); invisibility on detecting "
                                            "a scrying sensor"),
    MIC + "Skill Shard": dict(gap="needs converter: the skill is chosen when the shard is "
                                  "made"),
    MIC + "Spellsight Spectacles": dict(gap="no combat effect: Spellcraft and Use Magic Device "
                                            "with scrolls"),
    MIC + "Tome Of Ancient Lore": dict(gap="no combat effect: an hour's study for Knowledge "
                                           "(arcana) and Spellcraft"),
    MIC + "Tome Of Worldly Memory": dict(gap="no combat effect: a minute's study for one "
                                             "Knowledge check"),
}
SPECS.update(BATCH6)


# Speed-modifier sweep (2026-12-09): rows the keyword triage tagged "needs
# primitive: speed modifier". The engine now has land and fly speed
# modifiers (abilities SPEED_MOD: "speed", "speed.fly"). Each row was read in
# full: a land speed bonus converts; a row whose blocker is something else
# names it.
NO_SLOPES = "the engine tracks no slopes or inclines"
DIFFICULT = "needs primitive: ignoring difficult terrain"
VEHICLE = "no combat effect: a vehicle's movement"
MOUNT = "needs primitive: mounted combat"

BATCH7 = {
    # ---- converted
    DMG + "Boots of Striding and Springing": dict(
        worn=[("speed", 10, "enhancement"), ("skill.jump", 5, "competence")]),
    DMG + "Boots of Speed": dict(
        spells={"Haste": dict(spell="Haste", uses=10, rounds=1, time="start", free=True)},
        omit=["the 10 rounds a day are spent a round per activation (the text lets them "
              "fall in any rounds)"]),
    MIC + "Quickness": dict(worn=[("speed", 5, "enhancement")]),
    MIC + "Crystal Of Alacrity": dict(
        worn=[("speed", 5, "morale")],
        omit=["only when attached to medium or heavy armor (the sheet carries it on such "
              "armor)", "the Five Virtues set benefits (other rows)"]),
    MIC + "Boots Of Skating": dict(
        worn=[("speed", 10, "enhancement")],
        omit=["skating up an incline removes the bonus and down a decline adds 10 ft. (" +
              NO_SLOPES + ")"]),
    MIC + "Sandals Of The Light Step": dict(
        worn=[("speed", 10, "enhancement")],
        omit=["ignoring extra movement costs for difficult terrain (" + DIFFICULT + ")",
              "leaving no tracks (no combat effect)",
              "water walk 1/day, shareable with adjacent allies (needs primitive: walking on "
              "liquid)"]),
    MIC + "Panther Mask": dict(
        worn=[("speed", 5, "enhancement")],
        omit=["the speed bonus only in light or no armor (the sheet carries it so)",
              "the benefit of the Run feat (run speed and jumps: no running in a fight)"]),
    MIC + "Winged Vest": dict(
        powers={"Winged Vest": buff("flight", 60, 5, 5, "winged_vest", bonus=None)},
        omit=["good maneuverability"]),
    MIC + "Boots Of The Unending Journey": dict(
        worn=[("speed", 10, "enhancement")],
        omit=["only for a neutral good, lawful neutral, neutral, chaotic neutral or neutral "
              "evil wearer (the sheet equips it only so)",
              "relic power: pass without trace (no combat effect) and immunity to fatigue and "
              "exhaustion (needs primitive: fatigue)"]),
    DMG + "Horseshoes of Speed": dict(
        worn=[("speed", 30, "enhancement")],
        omit=["only on an animal wearing all four shoes (the animal's sheet carries them)",
              "longer jumps (no jump distances in a fight)"]),
    MIC + "Bracers Of Blinding Strike": dict(
        worn=[("initiative", 2, "competence")],
        omit=["one extra attack after a full attack, swift, 3/day (needs primitive: an extra "
              "attack after a full attack)"]),
    DMG + "Winged Shield": dict(
        powers={"Fly": buff("flight", 60, 50, 1, "winged_shield", time="main", bonus=None)},
        omit=[ARMOR_OMIT.format("+3 heavy wooden shield"),
              "the carrying limits (133 lb. at 60 feet, 266 lb. at 40 feet)",
              "flight lasts as the spell at caster level 5 (5 minutes)"]),
    # ---- the real blocker
    MIC + "Rapier Of Desperate Measures": dict(gap="needs primitive: relic power (keen and "
                                                   "speed properties while below full hit "
                                                   "points); +2 only for some alignments"),
    AEG + "Spear of Skirmishing": dict(gap="needs primitive: +10 ft. speed in a round the "
                                           "wielder throws the weapon; returning thrown "
                                           "weapon"),
    MIC + "Sandals Of Sprinting": dict(gap="needs primitive: speed bonus capped at twice the "
                                           "base speed (+30 ft. enhancement, swift, 3/day)"),
    MIC + "Boots Of Desperation": dict(gap="needs primitive: activation only at half hit "
                                           "points or fewer; dodge bonus to AC against "
                                           "attacks of opportunity only"),
    MIC + "Phoenix Cloak": dict(gap="needs primitive: fly speed equal to the land speed"),
    MIC + "Crystal Of Aquatic Action": dict(gap="needs primitive: swim speed; no armor check "
                                                "penalty on Swim checks"),
    MIC + "Finned Gauntlets": dict(gap="needs primitive: swim speed"),
    MIC + "Boots Of The Mountain King": dict(gap=DIFFICULT + " (rubble, stairs and slopes)"),
    MIC + "Vanguard Treads": dict(gap=DIFFICULT + "; modifier on checks to resist bull rush "
                                                  "and grapple"),
    MIC + "Bracers Of Quick Strike": dict(gap="needs primitive: one extra attack after a full "
                                              "attack (swift, 1/day)"),
    MIC + "Quicksilver Boots": dict(gap="needs primitive: an extra move action as a swift "
                                        "action, with concealment against the attacks of "
                                        "opportunity it provokes"),
    MIC + "Reins Of Ascension": dict(gap=MOUNT + " (the mount's Jump bonus and flight)"),
    MIC + "Repelling Gauntlets": dict(gap="needs primitive: push 5 feet and end a foe's move "
                                          "when it moves adjacent (immediate, Reflex DC 17)"),
    MIC + "Ring Of Entropic Deflection": dict(gap="needs primitive: miss chance against ranged "
                                                  "attacks after moving 10 feet in a turn"),
    MIC + "Ring Of Floating": dict(gap="no combat effect: floating on liquid"),
    MIC + "Standard Of Valor": dict(gap="needs primitive: an ally's extra save against a fear "
                                        "effect (immediate, 1/day)"),
    MIC + "Mask Of The Tiger": dict(gap="no combat effect: the Track feat and low-light "
                                        "vision"),
    DMG + "Carpet of Flying": dict(gap=MOUNT + " (a flying carpet carrying its riders)"),
    DMG + "Eversmoking Bottle": dict(gap="needs primitive: an obscuring smoke area created in "
                                         "the fight and spreading each round"),
    DMG + "Ivory Goats": dict(gap="needs primitive: summoned creature (figurine mounts)"),
    DMG + "Horseshoes of a Zephyr": dict(gap=MOUNT + " (the horse walks on air and liquid)"),
    DMG + "Rope.of Climbing": dict(gap="no combat effect: an animated climbing rope"),
    DMG + "Slippers of Spider Climbing": dict(gap="needs primitive: climb speed on walls and "
                                                  "ceilings (10 minutes a day)"),
    DMG + "Stone of Weight (Loadstone)": dict(gap="needs primitive: base land speed halved"),
    AEG + "Charts of Certainty": dict(gap="no combat effect: a navigation map"),
    AEG + "Cloud Keel": dict(gap=VEHICLE),
    AEG + "Earth Keel": dict(gap=VEHICLE),
    AEG + "Self-Propelled Vehicle": dict(gap=VEHICLE),
    AEG + "Speedy Wheels": dict(gap=VEHICLE),
    AEG + "Gloves of Brachiation": dict(gap="needs primitive: movement through tree canopy; "
                                            "Jump bonus only while above ground"),
}
SPECS.update(BATCH7)
# ---------------------------------------------------------------- energy resistance
# abilities ENERGY_RESIST_MOD: "resist" is worn resistance; activated
# resistance is a power's "resist.<type>" modifier. An immediate action is
# taken on the wearer's own turn as its swift action (abilities TIMES has no
# immediate window). "$kind" is the energy type the sheet names.
IMMEDIATE = "an immediate action: taken on your own turn as the swift action"
SPECS.update({
    MIC + "Burning Veil": dict(gap="needs primitive: item set bonus (the resistances belong to "
                                   "the full set); damage to a foe already damaged by your spell"),
    MIC + "Clasp Of Energy Protection": dict(gap="needs primitive: energy resistance that ends "
                                                 "after preventing a daily total (25, 50 or 75)"),
    MIC + "Cloak Of Elemental Protection": dict(
        powers={"Elemental Protection": dict(uses=1, time="swift", effects=[dict(
            op="mod", stat="resist.$kind", value=10, until="start",
            group="cx.cloak_of_elemental_protection.resist")])},
        omit=[IMMEDIATE, ENERGY_KIND, "worn for 24 hours before use (the sheet equips it only "
                                      "then)"]),
    MIC + "Conduit Rod": dict(gap="needs primitive: an increase to an existing energy "
                                  "resistance (+20, stacking) shared with adjacent creatures"),
    MIC + "Daern’S Instant Tent": dict(gap=NC + "the resistances are the tent's"),
    MIC + "Dragonscale Cloak": dict(
        resist=[("$kind", 5)],
        omit=["only a chaotic evil, neutral evil or chaotic neutral wearer benefits (the sheet "
              "equips it only for one)", ENERGY_KIND + ": acid, cold, electricity or fire",
              "relic power: wings and resistance 20 (needs feature: relic divine connection)"]),
    MIC + "Enduring Amulet": dict(
        pool=dict(uses=3),
        powers={f"Enduring {n}": dict(cost=n, time="swift", effects=[
            dict(op="mod", stat="resist." + k, value=v, until="start",
                 group=f"cx.enduring_amulet.resist.{k}") for k in ("cold", "fire")])
                for n, v in ((1, 10), (2, 15), (3, 20))},
        omit=[IMMEDIATE, "endure elements (no combat effect)"]),
    MIC + "Fiery Tunic": dict(
        resist=[("fire", 5)],
        omit=["fire shield (warm) for 5 rounds, 1/day, with flaming melee weapons while it lasts "
              "(" + RETALIATE + "; " + HALF_ENERGY + ")"]),
    MIC + "Fireflower Pendant": dict(
        resist=[("fire", 10)],
        omit=["immunity to fire until the start of your next turn, then powerless for 1 hour ("
              + ENERGY_IMMUNE + ")"]),
    MIC + "Necklace Of Copper Dragon Scales": dict(
        powers={"Copper Scale": dict(charges=6, time="swift", effects=[dict(
            op="mod", stat="resist.acid", value=5, until="encounter",
            group="cx.necklace_of_copper_dragon_scales.resist.acid")])}),
    MIC + "Phoenix Helm": dict(
        powers={"Resist Energy": dict(uses=1, time="main", effects=[dict(
            op="mod", stat="resist.$kind", value=20, until="encounter",
            group="cx.phoenix_helm.resist")])},
        omit=["resist energy as the spell at the row's caster level 9: resistance 20, "
              + ENERGY_KIND, "low-light vision, feather fall and speak with animals (no combat "
                              "effect)"]),
    MIC + "Ring Of Divergence": dict(
        resist=[("$kind", 10)],
        omit=[ENERGY_KIND + " (chosen when the ring is made)",
              "spell turning against a spell of 3rd level or lower with the ring's descriptor, "
              "1/day (needs primitive: spell turning)"]),
    MIC + "Ring Of The Icy Soul": dict(gap="needs primitive: energy vulnerability (fire damage "
                                           "1-1/2 times, losing fire resistance)"),
    MIC + "Ring Of Universal Energy Resistance": dict(
        resist=[(k, "$resistance") for k in ("acid", "cold", "electricity", "fire", "sonic")],
        omit=["resistance: 10 (minor), 20 (major) or 30 (greater), the sheet's"]),
    MIC + "Runestaff Of Abjuration": runestaff(3, "Dismissal", "Dispel Magic",
                                               "Lesser Globe of Invulnerability", "Repulsion",
                                               "Resist Energy", "Shield"),
})


# ABILITY_DAMAGE (abilities.py): ability damage, drain and healing. Rows the
# keyword triage sent to "ability damage or drain" or "ability score
# modifier", read and translated by hand.
NEG_LEVEL = "needs primitive: negative levels"
NO_DAMAGE = "needs primitive: touch or ray attack that deals no hit point damage"


def restoration(abilities):
    """Heal ability damage from 3 daily charges (Magic Item Compendium orb of
    mental renewal, rod of bodily restoration): 1, 2 or 3 charges heal 4, 6
    or 8 points of one score, or 2, 3 or 4 points of each of the three."""
    powers = {}
    for n, one, each in ((1, 4, 2), (2, 6, 3), (3, 8, 4)):
        tag = f"{n} charge{'s' if n > 1 else ''}"
        for k in abilities:
            powers[f"Heal {k.upper()} ({tag})"] = dict(time="main", cost=n, effects=[
                dict(op="ability_heal", ability=k, value=one)])
        powers[f"Heal {'/'.join(k.upper() for k in abilities)} ({tag})"] = dict(
            time="main", cost=n, effects=[dict(op="ability_heal", ability=k, value=each)
                                          for k in abilities])
    return dict(pool=dict(uses=3), powers=powers,
                omit=["a touched creature instead of you: the rule heals the user"])


SPECS.update({
    AEG + "Rampaging Boar Necklace": dict(
        worn=[("con", 1, "enhancement")],
        omit=["the Sunder feat, or Great Sunder (needs primitive: sunder)",
              "each rage lasts 1 round longer (the sheet's rage)"]),
    DMG + "Belt of Dwarvenkind": dict(
        worn=[("con", 2, "enhancement")],
        omit=["a dwarf wearer gains neither the Constitution bonus nor the save bonus",
              "+2 resistance bonus on saves against poison, spells and spell-like effects "
              "(needs primitive: save bonus against a descriptor)",
              "Charisma checks with dwarves, gnomes and halflings, Dwarven, darkvision and "
              "stonecunning (no combat effect)"]),
    MIC + "Gem Of The Glitterdepth": dict(
        worn=[("wis", 2, "enhancement")],
        omit=["only for a neutral good, lawful good, chaotic good or neutral wearer (the "
              "sheet's alignment)",
              "relic power: blindsense 30 ft. and cavern sense (needs a divine connection)"]),
    MIC + "Helm Of The Purple Plume": dict(
        worn=[("cha", 2, "enhancement")],
        omit=["only for a lawful good, neutral good or lawful neutral wearer (the sheet's "
              "alignment)",
              "relic power: +5 morale on saves against fear and heroism after a save (needs "
              "a divine connection; needs primitive: save bonus against a descriptor)"]),
    MIC + "Orb Of Mental Renewal": restoration(("int", "wis", "cha")),
    MIC + "Rod Of Bodily Restoration": restoration(("str", "dex", "con")),
    AEG + "Construct": dict(gap="needs primitive: immunities granted by an item (construct traits: "
                                "ability damage, critical hits, Fortitude effects)"),
    AEG + "Stirge Bolt": dict(gap="needs primitive: ability damage each round from an embedded "
                                  "missile"),
    DMG + "Chaos Diamond": dict(gap=NEG_LEVEL + " (nonchaotic possessor); spell effects 1d4 "
                                                "times per day"),
    DMG + "Potion of Poison": dict(gap="needs primitive: ingested poison with a second dose 1 "
                                       "minute later"),
    DMG + "Sword of Life Stealing": dict(gap=NEG_LEVEL + " on a critical hit"),
    DMG + "Withering": dict(weapon=False, gap=NO_DAMAGE + " (Strength and Constitution damage, "
                                                          "drain on a critical hit)"),
    MIC + "Anstruth Harp": dict(gap=NEG_LEVEL + " (an unskilled holder); spell effects once per day"),
    MIC + "Cli Lyre": dict(gap=NEG_LEVEL + " (an unskilled holder); spell effects once per day"),
    MIC + "Doss Lute": dict(gap=NEG_LEVEL + " (an unskilled holder); spell effects once per day"),
    MIC + "Ollamh Harp": dict(gap=NEG_LEVEL + " (an unskilled holder); spell effects once per day"),
    MIC + "Aroma Of Curdled Death": dict(gap="needs primitive: death effect by Hit Dice in an area "
                                             "that moves with the wearer"),
    MIC + "Bone Ring": dict(gap="needs primitive: charges that absorb ability drain and negative "
                                "levels"),
    MIC + "Boots Of Agile Leaping": dict(gap="needs primitive: standing from prone as a swift "
                                             "action without provoking"),
    MIC + "Chime Of Harmonic Agony": dict(gap="needs feature: bardic music uses (3d6 + Charisma "
                                              "sonic, Fort half)"),
    MIC + "Enemy Spirit Pouch": dict(gap="needs primitive: modifier limited by target type"),
    MIC + "Enervating": dict(gap=NEG_LEVEL + " on a critical hit"),
    MIC + "Ipas Ring Of Negative Protection": dict(gap=NEG_LEVEL + " (immunity to them)"),
    MIC + "Necrotic Focus": dict(gap="needs primitive: the wielder's ability drain or energy drain "
                                     "delivered through a weapon"),
    MIC + "Ring Of Mystic Defiance": dict(gap="needs primitive: ignoring up to 10 damage of one "
                                              "spell (immediate)"),
    MIC + "Scarab Of Invulnerability": dict(gap="needs primitive: immunity to all damage for 1 round"),
    MIC + "Soulstone": dict(gap="needs feature: incarnum soulmelds and essentia"),
    MIC + "Stygian": dict(gap=NEG_LEVEL + " on the next hit"),
    MIC + "Talisman Of The Disk": dict(gap="source: no combat effect (floating disk)"),
    MIC + "Talisman Of Undying Fortitude": dict(gap="needs primitive: immunities granted by an item "
                                                    "(undead traits for 3 rounds)"),
})


# ---------------------------------------------------------------- spell resistance, temporary hit points
# abilities SR_MOD: "sr" is worn spell resistance (the highest applies);
# activated SR is a power's "sr" modifier, and a negative "sr" modifier
# lowers the target's (a shattermantle hit). abilities TEMP_HP: temporary hit
# points are a power's "temp_hp" modifier; they do not stack with other
# temporary hit points (the rows say so). An immediate action is taken on
# the wearer's own turn as its swift action.
def temp_hp(value, rounds, name, **power):
    return dict(power, effects=[dict(op="mod", stat="temp_hp", value=value, until="end",
                                     turns=rounds, group=f"cx.{name}.temp_hp")])


SPECS.update({
    DMG + "Mantle of Spell Resistance": dict(sr=21),
    ELH + "Mantle of epic spell resistance": dict(sr=40),
    MIC + "Salve Of Minor Spell Resistance": dict(
        powers={"Spread Salve": dict(charges=1, time="main", effects=[dict(
            op="mod", stat="sr", value=17, until="end", turns=50,
            group="cx.salve_of_minor_spell_resistance.sr")])},
        omit=["a full-round activation: spent as the standard action"]),
    MIC + "Amulet Of Tears": dict(
        pool=dict(uses=3),
        powers={f"Tears {n}": temp_hp(v, 100, "amulet_of_tears", cost=n, time="swift")
                for n, v in ((1, 12), (2, 18), (3, 24))}),
    MIC + "Elixir Of Adamantine Blood": dict(
        powers={"Adamantine Blood": temp_hp(10, 600, "elixir_of_adamantine_blood", charges=1,
                                            time="main")},
        omit=["20 temporary hit points instead while wearing adamantine armor (the sheet's armor "
              "is not read)"]),
    MIC + "Heartening": dict(
        powers={"Heartening": temp_hp(5, 50, "heartening", uses=2, time="swift")},
        omit=[IMMEDIATE]),
    MIC + "Hellcat Gauntlets": dict(gap="needs primitive: slashing damage added to the next "
                                        "single-target spell (1d6 per spell level)"),
    AEG + "Thurible of Warding": dict(gap="needs converter: spell effects of an item not in a "
                                          "converted spell record (a continuous prayer, entropic "
                                          "shield, sanctuary, silence, dispel magic, spell "
                                          "immunity, blade barrier); needs primitive: uses per "
                                          "week and per month"),
    MIC + "Body Feeder": dict(gap="needs primitive: temporary hit points equal to half the "
                                  "damage of a confirmed critical hit (living targets only)"),
    ELH + "Souldrinker": dict(gap=NEG_LEVELS + " (2d4 on damage, 5 temporary hit points to the "
                                               "wielder per level bestowed)"),
    MIC + "Bloodstone": dict(gap="needs primitive: stored spell on hit (an empowered vampiric "
                                 "touch, as a spell storing weapon)"),
    AEG + "Necklace of the Vampire": dict(
        cl=20, partial=True, spells={"Vampiric Touch": dict(spell="Vampiric Touch", uses=3),
                       "Finger of Death": dict(spell="Finger of Death", uses=1)},
        omit=["darkvision 60 feet", "doubled natural healing",
              "the curse: the necklace binds to the wearer at the first finger of death and "
              "kills her at the tenth"]),
    MIC + "Cornucopia Of The Needful": dict(gap="needs primitive: a daily d% roll choosing one "
                                                "fruit's effect (heal, spell resistance 25, death "
                                                "ward, divine power and others)"),
    MIC + "Dragondoom Scepter": dict(gap="needs primitive: caster level bonus against the spell "
                                         "resistance of one creature type (dragons); +50% spell "
                                         "damage to dragons"),
    MIC + "Shattermantle": dict(
        property=dict(on_hit=[dict(op="mod", stat="sr", value=-2, target="other", until="end",
                                   turns=1, stack=True, group="cx.shattermantle.sr")]),
        omit=["the reduction ends at the start of the wielder's next turn (the rule: at the end "
              "of the struck creature's next turn)"]),
    MIC + "Tomebound Eye Of Boccob": dict(gap="needs primitive: caster level bonus against spell "
                                              "resistance bound to prepared spells (+4 to +8)"),
})
for _n in (21, 23, 25, 27):
    SPECS[ELH + f"Great spell resistance (SR {_n})"] = dict(gap=ELH_GARBLED)
