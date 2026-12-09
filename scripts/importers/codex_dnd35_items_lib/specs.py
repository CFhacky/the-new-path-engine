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
    property: dict(riders=[(kind, dice)], precision=dice) a weapon property
              applied to the wielder's own weapon
    powers:   {label: power}; a power is a dict with
                uses (per day) or charges (no reset), time, effects, and
                optional when / free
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

CRIT = "needs primitive: critical-hit damage rider"
ALIGN = "needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling)"
TYPE = "needs primitive: damage rider limited by target type"
RETALIATE = "needs primitive: damage to a creature that strikes the wearer"
LINE = "needs primitive: line area"
OCR = "source: full text unreadable (OCR)"


def heal(dice, uses, time="swift"):
    return dict(uses=uses, time=time, when="injured", effects=[dict(op="heal", value=dice)])


def cone(dice, kind, length, dc, uses=None, charges=None):
    e = dict(op="energy", value=dice, kind=kind, target="other", cone=length, save="ref",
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
        omit=["endure elements and resistance to cold 5 (needs primitive: energy resistance "
              "modifier)"]),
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
        omit=["fiery orbs (8d6 burst after a ranged touch: needs primitive: area centred on a "
              "touch-attack hit)", "resistance to fire 10 (needs primitive: energy resistance "
              "modifier)"]),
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
    MIC + "Crimson Dragonhide Bracers": dict(omit=["resistance to fire 5 (needs primitive: "
                                                   "energy resistance modifier)"]),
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
    DMG + "Javelin of Lightning": dict(weapon=False, gap=LINE),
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
    AEG + "Javelin of Lightning, Greater": dict(gap=LINE),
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
