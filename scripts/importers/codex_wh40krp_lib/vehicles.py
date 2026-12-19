"""40K vehicle profiles (FFG) as fighters, crewed by the Space Marine.

Owner ruling, 18 December 2026: "Use the Space Marine as pilot, front armour
as DR". Structural Integrity stands in for Wounds and goes through the same
Wounds -> HP rule the 40K creature cards use (idioms.hp). No exception was
given for the Space Marine vehicles. Second ruling, same day: "Dark Eldar
crew for the Venom and jetbikes": the Venom's crew is The Soul Reaver's
Kabalite Warrior and the Reaver jetbike's rider its Reaver (CREW).

A vehicle profile prints Structural Integrity, facing Armour, Tactical Speed,
Manoeuvrability, Size and its weapons, and no characteristics; a walker also
prints Strength, Toughness and Agility, and marks every other characteristic
"Uses Pilot Stats". The pilot, every gunner and the bike's rider are the
Black Crusade core Space Marine (the fighter space-marine-40k): their Weapon
Skill and Ballistic Skill give the attack totals through the translator path
(idioms.attack), as on every 40K creature card.

The numbers below were read from the owner's PDF pages rendered to PNG (the
way tabletop.BOOK_BLOCKS was built). ``checks`` are strings each page's text
layer must hold, so the hand-read numbers are tested against the book: the
page text is PRIVATE (codex_wh40krp.read_vehicle_pages, under private/), and
only the numbers, the page and the sha256 of the text are committed
(data/codex_wh40krp/vehicles.json).

``calls`` are the engineering calls each card states in one line each: every
place the vehicle rules left the conversion a choice.
"""

RITES = "Deathwatch: Rites of Battle"
FIRST_FOUNDING = "Deathwatch: First Founding"
SOUL_REAVER = "Rogue Trader: The Soul Reaver"
DW_CORE = "Deathwatch: Core Rulebook"

# The pilot of every vehicle (owner ruling): the FFG Space Marine block the
# fighter space-marine-40k is built from.
PILOT = ("Black Crusade: Core Rulebook", "Space Marine")
# Owner ruling 2026-12-18: "Dark Eldar crew for the Venom and jetbikes". The
# blocks of the vehicles' own book (The Soul Reaver pp. 123-124).
CREW = {"Venom": ("Rogue Trader: The Soul Reaver", "Kabalite Warrior"),
        "Reaver Jetbike": ("Rogue Trader: The Soul Reaver", "Reaver")}
CREW_LINE = ("Crew: the {crew} of {book} (owner ruling 2026-12-18, 'Dark Eldar crew for the "
             "Venom and jetbikes'), front armour as DR; every crew characteristic is the "
             "{crew}'s")

# DEATHWATCH core, Size trait: an attacker gains +10 to hit a Hulking
# target, +20 an Enormous one, +30 a Massive one.
SIZE_TO_HIT = {"hulking": 10, "enormous": 20, "massive": 30}

PILOT_LINE = ("Pilot: the Space Marine (owner ruling 2026-12-18, 'Use the Space Marine as "
              "pilot, front armour as DR'); every crew characteristic is his")
FORT_CALL = ("Toughness, Fortitude and Constitution are the Space Marine's (the profile prints "
             "no Toughness)")
TANK_MELEE = "No melee attack: a tank has no Strength and no close-combat weapon"
DODGE_CALL = ("Dodge: the driver's Agility (the Space Marine's 40) plus the vehicle's "
              "Manoeuvrability, the DEATHWATCH vehicle Dodge test")
SIZE_CALL = "AC lowered 2 for every +10 the attacker gains from the vehicle's Size"
FRONT_CALL = "DR is the front Armour (one-on-one fights are always to the front: no facings)"
MOUNTED_CALL = ("Vehicle-mounted weapons fire without bracing; a Semi-Auto or Full Auto Burst "
                "takes the full round (DEATHWATCH core, Full Action)")
DE_FORT = ("Toughness, Fortitude and Constitution are the {crew}'s (the profile prints no "
           "Toughness)")
DE_DODGE = ("Dodge: the driver's Agility (the {crew}'s {ag}) plus the vehicle's "
            "Manoeuvrability, the DEATHWATCH vehicle Dodge test")
SPIRIT_CALL = ("Power of the Machine Spirit (Rites of Battle PDF page 172): one more weapon fires "
               "each turn at the Machine Spirit's BS 50, as one action with the pilot's shot")
# Power of the Machine Spirit (Rites of Battle PDF page 172): the commander fires
# one additional weapon system at the Machine Spirit's BS 50.
MACHINE_SPIRIT = {"Land Raider", "Land Raider Crusader", "Land Raider Redeemer"}
MACHINE_SPIRIT_BS = 50
# Dreadnoughts count as having Two-Weapon Wielder (Melee and Ballistic) and
# Ambidextrous (Rites of Battle PDF page 182): two weapons a turn at -10 each.
TWO_WEAPON_PENALTY = -10

# Weapon fields: name, dice, faces, bonus, kind, pen, range (metres, None in
# melee), rof (single shot allowed, Semi-Auto RoF, Full Auto RoF; None in
# melee), melee, qualities (statblock.QUALITIES spelling), page (PDF page
# the profile is read from), and ``book`` when it is not the vehicle's book.


def W(name, dice, faces, bonus, kind, pen, range_m, rof, qualities=(), page=None, book=None,
      melee=False, offsets=None, crew="pilot"):
    out = dict(name=name, dice=dice, faces=faces, bonus=bonus, kind=kind, pen=pen,
               range=None if melee else float(range_m), rof=None if melee else list(rof),
               melee=melee, qualities=sorted(qualities), page=page, crew=crew)
    if book:
        out["book"] = book
    if offsets:
        out["offsets"] = list(offsets)
    return out


STORM_BOLTER_181 = W("Astartes Storm Bolter", 2, 10, 5, "X", 5, 100, (True, 2, 4), page=181)
COMBAT_WALKER = W("Combat Walker basic melee attack", 1, 10, 14, "I", 0, None, None,
                  ["unwieldy"], page=181, melee=True)
DCCW = W("Dreadnought Close Combat Weapon", 2, 10, 24, "E", 6, None, None, ["power field"],
         page=181, melee=True)
LAND_RAIDER_CHASSIS = dict(kind="tank", si=95, armour=(50, 50, 50), speed=15, manoeuvrability=0,
                           size="enormous")
RHINO_CHASSIS = dict(kind="tank", si=25, armour=(31, 31, 20), speed=15, manoeuvrability=0,
                     size="enormous")
ASSAULT_CANNON_TL = W("Turret-mounted twin-linked assault cannon", 3, 10, 6, "I", 6, 150,
                      (False, 0, 10), ["tearing", "twin linked"], page=172, crew="gunner")
BIKE_CHASSIS = dict(kind="bike", si=15, armour=(18, 14, 14), speed=20, manoeuvrability=15,
                    size="hulking")
TL_BOLTER = W("Twin-linked driver-operated bolter", 2, 10, 5, "X", 5, 100, (True, 2, 4),
              ["tearing", "twin linked"], page=176)
LAND_SPEEDER_CHASSIS = dict(kind="skimmer", si=20, armour=(18, 18, 18), speed=30,
                            manoeuvrability=20, size="hulking")
HEAVY_BOLTER_SPEEDER = W("Gunner-operated heavy bolter", 3, 10, 1, "X", 6, 150, (False, 0, 10),
                         ["tearing"], page=174, crew="gunner")
BIKE_RIDER = ("The rider is the Space Marine (owner ruling); he also fights with his own "
              "Astartes combat knife and bolt pistol from the space-marine-40k block")

VEHICLES = {
    "adeptus astartes dreadnought": dict(
        name="Adeptus Astartes Dreadnought", book=RITES, pages=[181],
        kind="walker", si=35, armour=(37, 37, 20), speed=7, manoeuvrability=None, size="enormous",
        walker=dict(s=70, s_bonus=14, t=None, ag=20),
        weapons=[DCCW, STORM_BOLTER_181,
                 W("Multi-melta", 4, 10, 6, "E", 13, 60, (True, 0, 0), ["blast"], page=181),
                 COMBAT_WALKER],
        checks={181: ["StructuralIntegrity:35", "Front:37,Side37,Rear20", "2d10+24E", "Pen6",
                      "2d10+5X", "Pen5", "4d10+6E", "Pen13", "1d10+14I", "TacticalSpeed:7m",
                      "UsesPilotStats"]},
        calls=["Loadout: the Dreadnought Close Combat Weapon with its Astartes Storm Bolter and a "
               "Multi-melta, the two-arm pattern the tabletop Dreadnought carries",
               "Strength 70 (Unnatural Strength, bonus 14) and Agility 20 are the walker's own",
               FORT_CALL,
               "Dodge: the walker's own Agility 20 (Dreadnoughts have no Manoeuvrability bonus)",
               "Two-Weapon Wielder and Ambidextrous: two weapons in one Full Action at -10 each"]),
    "ironclad dreadnought": dict(
        name="Ironclad Dreadnought", book=RITES, pages=[182],
        kind="walker", si=35, armour=(43, 36, 20), speed=8, manoeuvrability=None, size="enormous",
        walker=dict(s=75, s_bonus=14, t=None, ag=10),
        weapons=[W("Seismic hammer", 2, 10, 25, "I", 5, None, None, ["unwieldy"], page=182,
                   melee=True),
                 W("Dreadnought Close Combat Weapon", 2, 10, 24, "E", 6, None, None,
                   ["power field"], page=182, melee=True),
                 W("Astartes Storm Bolter", 2, 10, 5, "X", 5, 100, (True, 2, 4), page=182),
                 W("Astartes Meltagun", 2, 10, 8, "E", 13, 20, (True, 0, 0), page=182),
                 W("Frag Assault Launchers", 2, 10, 0, "X", 0, 10, (True, 0, 0), page=182),
                 dict(COMBAT_WALKER, page=182)],
        checks={182: ["StructuralIntegrity:35", "Front:43,Side36,Rear20", "2d10+25I", "2d10+24",
                      "2d10+8E", "Pen13", "2d10X", "1d10+14I", "TacticalSpeed:8m"]},
        calls=["Loadout: seismic hammer with Meltagun on the left arm, Dreadnought Close Combat "
               "Weapon with Storm Bolter on the right",
               "Strength 75 (Unnatural Strength, bonus 14) and Agility 10 are the walker's own",
               FORT_CALL,
               "Dodge: the walker's own Agility 10",
               "Frag Assault Launchers: one shot a fight, rolled as a pilot BS attack (the book's "
               "cone hits without a roll and forces Pinning)",
               "Seismic hammer's +2d10 against structures does not apply to a creature",
               "Two-Weapon Wielder and Ambidextrous: two weapons in one Full Action at -10 each"]),
    "furioso dreadnought": dict(
        name="Furioso Dreadnought", book=FIRST_FOUNDING, pages=[42, 43],
        kind="walker", si=35, armour=(43, 37, 20), speed=7, manoeuvrability=None, size="enormous",
        walker=dict(s=70, s_bonus=14, t=None, ag=35),
        weapons=[W("Bloodfists", 2, 10, 10 + 14, "E", 6, None, None,
                   ["power field", "tearing"], page=43, melee=True, offsets=(-2, -2)),
                 W("Astartes Storm Bolter", 2, 10, 5, "X", 5, 100, (True, 2, 4), page=181,
                   book=RITES),
                 dict(COMBAT_WALKER, page=42, book=FIRST_FOUNDING)],
        checks={42: ["StructuralIntegrity:35", "Front43,Side37,Rear20", "1d10+14I",
                     "TacticalSpeed:7m"],
                43: ["2d10+10E", "PowerField,Tearing"]},
        calls=["Loadout: a pair of Bloodfists (the Furioso's usual arms, p. 41) with an "
               "under-slung Astartes Storm Bolter (Rites of Battle p. 181 profile)",
               "Bloodfist damage is the armoury table's 2d10+10 plus the walker's Strength Bonus "
               "14, as a melee armoury weapon takes its wielder's bonus",
               "Two-Weapon Wielder: both Bloodfists strike in one action at -10 each",
               "Strength 70 (Unnatural Strength, bonus 14) and Agility 35 are the walker's own",
               FORT_CALL,
               "Dodge: the walker's own Agility 35"]),
    "drop pod": dict(
        name="Drop Pod", book=RITES, pages=[171],
        kind="spacecraft", si=30, armour=(24, 24, 24), speed=0, manoeuvrability=None,
        size="enormous",
        weapons=[W("Storm bolter", 2, 10, 5, "X", 5, 100, (True, 2, 4), ["storm", "tearing"],
                   page=171)],
        checks={171: ["StructuralIntegrity:30", "Armour:All24", "2d10+5X", "Pen5", "Storm,Tearing",
                      "Crew:None"]},
        calls=["The pod prints Crew: None; its storm bolter fires on the Space Marine's BS "
               "(the owner's ruling gives every vehicle the Space Marine)",
               "Speed 0: a landed pod cannot move", "No Dodge: a landed pod cannot move",
               FORT_CALL, TANK_MELEE]),
    "land raider": dict(
        name="Land Raider", book=RITES, pages=[172], **LAND_RAIDER_CHASSIS,
        weapons=[W("Sponson-mounted twin-linked lascannons", 6, 10, 10, "E", 10, 300,
                   (True, 0, 0), ["twin linked"], page=172, crew="gunner"),
                 W("Turret-mounted twin-linked heavy bolters", 2, 10, 10, "X", 6, 150,
                   (False, 0, 10), ["tearing", "twin linked"], page=172, crew="gunner")],
        checks={172: ["StructuralIntegrity:95", "Front50,Side50,Rear50", "6d10+10E", "Pen10",
                      "2d10+10X", "Pen6"]},
        calls=[FORT_CALL, TANK_MELEE, SPIRIT_CALL]),
    "land raider crusader": dict(
        name="Land Raider Crusader", book=RITES, pages=[172, 173], **LAND_RAIDER_CHASSIS,
        weapons=[ASSAULT_CANNON_TL,
                 W("Sponson-mounted Hurricane Bolters", 2, 10, 5, "X", 4, 50, (False, 6, 12),
                   ["tearing", "twin linked"], page=173, crew="gunner")],
        checks={172: ["StructuralIntegrity:95", "Front50,Side50,Rear50", "3d10+6I", "Pen6"],
                173: ["2d10+5X", "Pen4", "Tearing,Twin-linked"]},
        calls=[FORT_CALL, TANK_MELEE, SPIRIT_CALL,
               "Frag assault launchers are not carried: they fire the DEATHWATCH core frag "
               "grenade, whose Blast the engine does not run"]),
    "land raider redeemer": dict(
        name="Land Raider Redeemer", book=RITES, pages=[172, 174], **LAND_RAIDER_CHASSIS,
        weapons=[dict(ASSAULT_CANNON_TL, page=174),
                 W("Sponson-mounted Flamestorm Cannons", 3, 10, 6, "E", 9, 40, (True, 0, 0),
                   ["flame"], page=174, crew="gunner")],
        checks={172: ["StructuralIntegrity:95", "Front50,Side50,Rear50"],
                174: ["3d10+6I", "3d10+6E", "Pen9", "Flame"]},
        calls=["Chassis (Structural Integrity, Armour, speed) is the Land Raider's (p. 172): the "
               "Redeemer changes only its weapons", FORT_CALL, TANK_MELEE, SPIRIT_CALL]),
    "land speeder": dict(
        name="Land Speeder", book=RITES, pages=[174], **LAND_SPEEDER_CHASSIS,
        weapons=[HEAVY_BOLTER_SPEEDER],
        checks={174: ["StructuralIntegrity:20", "Front18,Side18,Rear18", "3d10+1X", "Pen6",
                      "Manoeuvrability:+20"]},
        calls=[FORT_CALL, TANK_MELEE, DODGE_CALL]),
    "land speeder storm": dict(
        name="Land Speeder Storm", book=RITES, pages=[175], **LAND_SPEEDER_CHASSIS,
        weapons=[dict(HEAVY_BOLTER_SPEEDER, page=175)],
        checks={175: ["StructuralIntegrity:20", "Front18,Side18,Rear18", "3d10+1X", "Pen6"]},
        calls=[FORT_CALL, TANK_MELEE, DODGE_CALL,
               "The Cerberus Launcher is not carried: it fires DEATHWATCH core frag, blind or "
               "stun grenades whose Blast the engine does not run"]),
    "predator tank": dict(
        name="Predator Tank", book=RITES, pages=[177],
        kind="tank", si=45, armour=(42, 31, 20), speed=15, manoeuvrability=0, size="enormous",
        weapons=[W("Turret-mounted Autocannon", 4, 10, 5, "I", 4, 300, (True, 2, 5), page=177,
                   crew="gunner"),
                 W("Sponson Lascannons", 6, 10, 10, "E", 10, 300, (True, 0, 0), page=177,
                   crew="gunner")],
        checks={177: ["StructuralIntegrity:45", "Front42,Side31,Rear20", "4d10+5I", "Pen4",
                      "6d10+10E", "Pen10"]},
        calls=["Loadout: the Predator Destructor (turret autocannon) with sponson lascannons",
               FORT_CALL, TANK_MELEE]),
    "razorback": dict(
        name="Razorback", book=RITES, pages=[178, 179], **RHINO_CHASSIS,
        weapons=[W("Twin-linked lascannon", 6, 10, 10, "E", 10, 300, (True, 0, 0),
                   ["twin linked"], page=179)],
        checks={178: ["StructuralIntegrity:25", "Front31,Side31,Rear20"],
                179: ["6d10+10E", "Pen10"]},
        calls=["Chassis is the Rhino's (p. 178): the Razorback box (p. 179) prints only its "
               "weapon", "Loadout: the twin-linked lascannon of the two options",
               FORT_CALL, TANK_MELEE]),
    "rhino": dict(
        name="Rhino", book=RITES, pages=[178, 179], **RHINO_CHASSIS,
        weapons=[W("Pintle-mounted storm bolter", 2, 10, 5, "X", 5, 100, (True, 2, 4),
                   ["storm", "tearing"], page=179)],
        checks={178: ["StructuralIntegrity:25", "Front31,Side31,Rear20", "Crew:Driver"],
                179: ["2d10+5X", "Pen5", "StormTearing"]},
        calls=[FORT_CALL, TANK_MELEE]),
    "vindicator": dict(
        name="Vindicator", book=RITES, pages=[184],
        kind="tank", si=45, armour=(42, 31, 20), speed=15, manoeuvrability=0, size="enormous",
        weapons=[W("Gunner-operated Demolisher Cannon", 4, 10, 20, "X", 10, 50, (True, 0, 0),
                   ["blast"], page=184, crew="gunner")],
        checks={184: ["StructuralIntegrity:45", "Front42,Side31,Rear20", "4d10+20X", "Pen10"]},
        calls=[FORT_CALL, TANK_MELEE]),
    "whirlwind": dict(
        name="Whirlwind", book=RITES, pages=[185], **RHINO_CHASSIS,
        weapons=[W("Turret-mounted Whirlwind missile launcher (Vengeance)", 3, 10, 5, "X", 6,
                   300, (True, 0, 0), ["blast"], page=185, crew="gunner")],
        checks={185: ["StructuralIntegrity:25", "Front31,Side31,Rear20", "3d10+5X", "Pen6"]},
        calls=["Loadout: Vengeance missiles (the Castellan and Hyperios loads are the other "
               "options)", FORT_CALL, TANK_MELEE]),
    "space marine bike": dict(
        name="Space Marine Bike", book=RITES, pages=[176], **BIKE_CHASSIS,
        weapons=[TL_BOLTER], rider=True,
        checks={176: ["StructuralIntegrity:15", "Front18,Side14,Rear14", "2d10+5X", "Pen5",
                      "Manoeuvrability:+15", "Tearing,Twin-linked"]},
        calls=[BIKE_RIDER, FORT_CALL, DODGE_CALL]),
    "attack bike": dict(
        name="Attack Bike", book=RITES, pages=[176],
        kind="bike", si=15, armour=(18, 14, 14), speed=20, manoeuvrability=12, size="enormous",
        weapons=[TL_BOLTER,
                 W("Passenger-operated Astartes Heavy Bolter", 2, 10, 10, "X", 6, 150,
                   (False, 0, 10), ["tearing"], page=146, book=DW_CORE, crew="passenger")],
        rider=True,
        checks={176: ["StructuralIntegrity:15", "Front18,Side14,Rear14", "AttackBike",
                      "+12"]},
        calls=["The Attack Bike upgrade (p. 176): size one step larger (Enormous), "
               "Manoeuvrability +12, and a passenger-operated Astartes Heavy Bolter "
               "(DEATHWATCH core p. 146 armoury row, the option chosen over the Multi-melta)",
               "The passenger is a second Space Marine (owner ruling)", BIKE_RIDER, FORT_CALL,
               DODGE_CALL]),
    "venom": dict(
        name="Venom", book=SOUL_REAVER, pages=[140],
        kind="skimmer", si=18, armour=(18, 15, 12), speed=40, manoeuvrability=35,
        size="hulking", flickerfield=True,
        weapons=[W("Pilot-operated twin-linked splinter rifles", 1, 10, 2, "R", 3, 80,
                   (True, 3, 5), ["toxic", "twin linked"], page=140),
                 W("Passenger-operated splinter cannon", 1, 10, 5, "R", 4, 110, (False, 0, 10),
                   ["tearing", "toxic"], page=140, crew="passenger")],
        checks={140: ["StructuralIntegrity:18", "Front18,Side15,Rear12", "1d10+2R", "Pen3",
                      "1d10+5R", "Pen4", "Manoeuvrability:+35"]},
        calls=["The pilot and the passenger are both the Kabalite Warrior",
               "Flickerfield: the Venom's size gives attackers no bonus, so its AC is not "
               "lowered for Size",
               DE_FORT.format(crew="Kabalite Warrior"), TANK_MELEE,
               DE_DODGE.format(crew="Kabalite Warrior", ag=52)]),
    "reaver jetbike": dict(
        name="Reaver Jetbike", book=SOUL_REAVER, pages=[140],
        kind="skimmer", si=8, armour=(15, 12, 10), speed=50, manoeuvrability=30,
        size="hulking",
        weapons=[W("Pilot-operated splinter rifle", 1, 10, 2, "R", 3, 80, (True, 3, 5),
                   ["toxic"], page=140),
                 W("Bladevanes (Ram)", 1, 10, 5, "R", 4, None, None, page=140, melee=True)],
        checks={140: ["StructuralIntegrity:8", "Front15,Side12,Rear10", "1d10+2R", "Pen3",
                      "1d10+5R", "Pen4", "Manoeuvrability:+30"]},
        calls=["The jetbike's rider is the Reaver",
               "Bladevanes: the Ram Action's 1d10+5 R, Pen 4, rolled as a melee attack on the "
               "pilot's Weapon Skill (the book rolls a Drive test; 2d10+5 at twice Tactical "
               "Speed is not applied)",
               DE_FORT.format(crew="Reaver"), DE_DODGE.format(crew="Reaver", ag=62)]),
}

# Tabletop unit name -> (vehicle key, why this profile is that unit when the
# names differ).
UNITS = {
    "Dreadnought": ("adeptus astartes dreadnought", ""),
    "Venerable Dreadnought": ("adeptus astartes dreadnought",
                              "no FFG book prints a Venerable Dreadnought profile; it is the "
                              "Adeptus Astartes Dreadnought with an older pilot"),
    "Ironclad Dreadnought": ("ironclad dreadnought", ""),
    "Ironclad": ("ironclad dreadnought", ""),
    "Furioso Dreadnought": ("furioso dreadnought", ""),
    "Furioso": ("furioso dreadnought", ""),
    "Drop Pod": ("drop pod", ""),
    "Land Raider": ("land raider", ""),
    "Land Raider Crusader": ("land raider crusader", ""),
    "Land Raider Redeemer": ("land raider redeemer", ""),
    "Land Speeder": ("land speeder", ""),
    "Land Speeder Storm": ("land speeder storm", ""),
    "Predator/Baal Predator": ("predator tank", "the Baal Predator has no FFG profile; both "
                               "fight as the Predator Tank"),
    "Predator": ("predator tank", "the tabletop Predator is the battle tank, not the Koronus "
                 "Bestiary's beast predator-40k"),
    "Razorback": ("razorback", ""),
    "Rhino": ("rhino", ""),
    "Vindicator": ("vindicator", ""),
    "Whirlwind": ("whirlwind", ""),
    "Biker": ("space marine bike", ""),
    "Biker Sergeant": ("space marine bike", "a Sergeant rides the same bike"),
    "Space Marine Biker": ("space marine bike", ""),
    "Scout Biker": ("space marine bike", "FFG prints one Space Marine Bike; the Scout rides it "
                    "and the rider is the Space Marine (owner ruling)"),
    "Scout Biker Sergeant": ("space marine bike", "FFG prints one Space Marine Bike; the rider "
                             "is the Space Marine (owner ruling)"),
    "Attack Bike": ("attack bike", ""),
    "Venom": ("venom", ""),
    "Harlequin Jetbike": ("reaver jetbike", "no FFG Harlequin jetbike: the only Eldar jetbike "
                          "profile is the Dark Eldar Reaver Jetbike"),
    "Harl. Jetbike": ("reaver jetbike", "Harlequin Jetbike, abbreviated; no FFG Harlequin "
                      "jetbike, the Dark Eldar Reaver Jetbike is the profile"),
    "Harl. Jetbike Ld": ("reaver jetbike", "the Harlequin Jetbike leader; no FFG Harlequin "
                         "jetbike, the Dark Eldar Reaver Jetbike is the profile"),
}
