"""Hand-read stat-block values for 40K Roleplay adversaries the deterministic
reader (statblock.py) cannot read from the Codex export.

Each entry was written by reading the row's full text and, where the export
lost or interleaved the profile box, the book PDF's own page (cited in
``source``). Only numbers and short weapon labels are kept: no rules prose.
``build_adversaries`` merges ``stats`` over the parsed block and records the
entry's source and omissions on the adversary.

* ``weapons``: every weapon profile the block prints, in statblock.weapon form.
* ``unarmed_only``: the block states the creature carries no weapon ("Weapons:
  None", "fights unarmed", no Weapons line and no weapon in its Gear); it
  fights with the core 40K unarmed attack every creature has (1d5-3+SB,
  Primitive in the Dark Heresy, Rogue Trader and Deathwatch lines), the attack
  creature_card already gives a creature with no melee weapon.
* ``omitted``: what the block states that the card leaves out.
"""


def weapon(name, dice, faces, bonus, kind, pen=0, *, range=None, single=None, qualities=(),
           heavy=False, primitive_cap=None):
    """One weapon in statblock.weapon form; melee when no range is given."""
    return dict(name=name, dice=dice, faces=faces, bonus=bonus, kind=kind, pen=pen,
                range=float(range) if range is not None else None,
                single=single if range is not None else None,
                melee=range is None, qualities=sorted(qualities),
                **({"heavy": True} if heavy else {}),
                **({"primitive_cap": primitive_cap} if primitive_cap else {}))


def unarmed(source, *omitted):
    return dict(source=source, stats=dict(unarmed_only=True), omitted=list(omitted))


K = "wh40krp_adversary|"

HAND = {
    # Deathwatch: The Jericho Reach p.235 (row text): no weapon.
    K + "deathwatch the jericho reach|astropath xhenek": unarmed("row text: Weapons: None"),
    # Black Crusade: Tome of Blood p.47 (PDF text layer): no weapon.
    K + "black crusade tome of blood|bloodcaller": unarmed("PDF page 47: Weapons: None"),
    # Rogue Trader core p.371: the Colonist profile has no Weapons line and its
    # Gear lists no weapon.
    K + "rogue trader core rulebook|colonist": unarmed("row text: no Weapons line, no weapon in Gear"),
    # Black Crusade: Tome of Excess p.142: unarmed attacks only, with Toxic (2).
    K + "black crusade tome of excess|creos": unarmed(
        "row text: unarmed attacks only", "Unarmed: Toxic (2) not applied"),
    # Dark Heresy: Disciples of the Dark Gods p.96: no Weapons line; Gear is
    # robes, prayer book and devotional items.
    K + "dark heresy disciples of the dark gods|cryptos ministorum preacher": unarmed(
        "row text: no Weapons line, no weapon in Gear", "psychic powers not applied"),
    # Dark Heresy: Ascension p.247: no weapon (a chainglave only in one location).
    K + "dark heresy ascension|deacon ensor": unarmed(
        "row text: Weapons: None", "chainglave carried only in the tabernacle not applied"),
    # Deathwatch: Mark of the Xenos p.18: no Weapons line; Gear is one of a
    # shield projector, markerlight, vox, scanner or injector.
    K + "deathwatch mark of the xenos|drone": unarmed(
        "row text: no Weapons line, no weapon in Gear", "gear option (shield projector etc.) not applied"),
    # Dark Heresy: Creatures Anathema p.89: no weapon.
    K + "dark heresy creatures anathema|enslaver": unarmed("row text: Weapons: None"),
    K + "dark heresy ascension|prelate llorens zan": unarmed("row text: Weapons: None"),
    # Dark Heresy: Disciples of the Dark Gods p.61: no weapon (psychic powers only).
    K + "dark heresy disciples of the dark gods|psychic abomination": unarmed(
        "row text: no weapon (psychic powers only)", "psychic powers not applied"),
    # Black Crusade: Tome of Fate p.142: fights unarmed.
    K + "black crusade tome of fate|selukus the stylite": unarmed("row text: fights unarmed"),
    # Rogue Trader core p.376: no Weapons line; a laspistol is one possible
    # inbuilt tool.
    K + "rogue trader core rulebook|servo skull": unarmed(
        "row text: no Weapons line", "optional inbuilt laspistol not applied"),
    # Black Crusade: Tome of Excess p.142: poisoned nails (Hallucinogenic (3)), no weapon.
    K + "black crusade tome of excess|sivia": unarmed(
        "row text: nails only", "Unarmed: Hallucinogenic (3) poison not applied"),
    K + "dark heresy ascension|the honourable hector maken": unarmed("row text: Weapons: None"),
    # Rogue Trader: Edge of the Abyss p.142: no weapon, no armour.
    K + "rogue trader edge of the abyss|zpha": unarmed("row text: Weapons and Armour: None"),
    K + "deathwatch core rulebook|adept minoris roge halis": unarmed("row text: Weapons: None"),
    # Dark Heresy core p.339 (PDF text layer): unarmed, Movement 3/6/9/18,
    # Wounds 10 (the row lost both lines).
    K + "dark heresy core rulebook|citizen": dict(
        source="PDF page 339 (text layer)", stats=dict(unarmed_only=True, wounds=10, move=[3.0, 6.0]),
        omitted=[]),
    # Only War: Enemies of the Imperium p.16 (PDF text layer): the row lost the
    # whole profile box below the characteristics.
    K + "only war enemies of the imperium|adult cuyavale drakon": dict(
        source="PDF page 16 (text layer)", omitted=["Flyer (20), Brutal Charge (10) not applied"],
        stats=dict(wounds=95, move=[7.0, 14.0], armour=6, total_tb=10,
                   unnatural=dict(s=["+", 5], t=["+", 5], ag=None), dodge=10, natural_armour=True,
                   weapons=[weapon("Razor-sharp beak", 1, 10, 10, "R", 12),
                            weapon("Grasping talons", 1, 10, 16, "R", 2)])),
    # The source layout puts the power armour's location values after Total TB.
    K + "only war enemies of the imperium|chaos space marine": dict(
        row_sha256="fc34a2879d18f1baaa0f9c3e13a83757493a0ef330cef46240e89635587e5855",
        source="Only War: Enemies of the Imperium printed p. 115, PDF p. 116 (power armour)",
        stats=dict(armour=10, armour_locations=dict(head=8, arms=8, body=10, legs=8)), omitted=[]),
    # Rogue Trader: The Soul Reaver p.120 (PDF text layer): the export clipped
    # the right half of every line of the block.
    K + "rogue trader the soul reaver|archon salaine morn": dict(
        source="PDF page 120 (text layer)", omitted=["shadow field not applied"],
        stats=dict(wounds=22, move=[6.0, 12.0], armour=6, total_tb=3,
                   unnatural=dict(s=None, t=None, ag=["x", 3]), dodge=10, parry=None,
                   swift_attack=True, lightning_attack=True,
                   weapons=[weapon("Blast pistol", 2, 10, 7, "X", 20, range=20, single=True,
                                   qualities=["felling", "proven"]),
                            weapon("Agoniser lash", 1, 10, 10, "E", 6,
                                   qualities=["flexible", "shocking", "tearing"]),
                            weapon("Husk blade", 1, 10, 8, "R", 7, qualities=["balanced", "felling"]),
                            weapon("Eldar plasma grenades", 1, 10, 8, "E", 4, range=12,
                                   qualities=["blast", "shocking"])])),
    # Black Crusade: Tome of Fate p.84 (PDF text layer): Total TB 14 and the
    # Weapons line fell outside the row.
    K + "black crusade tome of fate|auruntaur": dict(
        source="PDF page 84 (text layer)", omitted=[],
        stats=dict(total_tb=14,
                   weapons=[weapon("Daemonblade", 5, 10, 19, "E", 12, qualities=["warp weapon"]),
                            weapon("Arm Spines", 2, 10, 12, "R", 5, qualities=["rending"]),
                            weapon("Flamer arm", 4, 10, 9, "E", 6, range=200, single=True, heavy=True,
                                   qualities=["flame", "other quality", "recharge", "spray"])])),
    # Black Crusade: Tome of Excess p.96 (PDF text layer): the row took its
    # Wounds from a neighbouring block and lost the Weapons line.
    K + "black crusade tome of excess|beastmaster hunter": dict(
        source="PDF page 96 (text layer)", omitted=[],
        stats=dict(wounds=12, move=[7.0, 14.0], armour=4, total_tb=3,
                   unnatural=dict(s=None, t=None, ag=["+", 3]), dodge=10,
                   weapons=[weapon("Agoniser", 1, 10, 7, "R", 6,
                                   qualities=["flexible", "shocking", "tearing"]),
                            weapon("Splinter pistol", 1, 10, 2, "R", 3, range=30, single=True,
                                   qualities=["toxic"])])),
    # Deathwatch: The Jericho Reach p.79 (PDF text layer): Weapons line.
    K + "deathwatch the jericho reach|brother vigilant": dict(
        source="PDF page 79 (text layer)", omitted=[],
        stats=dict(weapons=[
            weapon("Astartes Bolter", 2, 10, 5, "X", 5, range=100, single=True, qualities=["tearing"]),
            weapon("Astartes Bolt Pistol", 2, 10, 5, "X", 5, range=30, single=True, qualities=["tearing"]),
            weapon("Combat Blade", 1, 10, 18, "R", 2),
            weapon("Crozius Arcanum", 1, 10, 23, "E", 7, qualities=["balanced", "power field"])])),
    # Dark Heresy: Ascension p.200 (PDF text layer): the plasma pistol's cells
    # are comma-separated, which the reader does not split.
    K + "dark heresy ascension|governor malaki vess": dict(
        source="PDF page 200 (text layer)", omitted=[],
        stats=dict(weapons=[
            weapon("Ryza-pattern plasma pistol", 1, 10, 6, "E", 6, range=30, single=True,
                   qualities=["overheat"]),
            weapon("Ascended Antagonists Sword", 1, 10, 8, "E", 6, qualities=["balanced", "power field"])])),
    # Only War: Enemies of the Imperium p.90 (PDF text layer).
    K + "only war enemies of the imperium|hellion": dict(
        source="PDF page 90 (text layer)", omitted=["skyboard flight not applied"],
        stats=dict(wounds=12, move=[9.0, 18.0], armour=3, total_tb=3,
                   unnatural=dict(s=None, t=None, ag=["+", 3]), dodge=0, parry=0,
                   weapons=[weapon("Hellglaive", 1, 10, 8, "R", 3, qualities=["razor sharp"]),
                            weapon("Splinter pods", 1, 10, 2, "R", 3, range=75, single=True,
                                   qualities=["toxic"])])),
    # Black Crusade: Tome of Fate p.98: the claws' profile sits in a second
    # bracket the reader takes for the label; Primitive (8).
    K + "black crusade tome of fate|korvaskan mutant": dict(
        source="row text", omitted=[],
        stats=dict(weapons=[weapon("Natural Weapons", 1, 10, 4, "R", 0, qualities=["primitive"],
                                   primitive_cap=8)])),
    K + "black crusade tome of fate|proteyan strain mutant": dict(
        source="row text", omitted=["weapons the victim used not applied"],
        stats=dict(weapons=[weapon("Natural Weapons", 1, 10, 6, "R", 2)])),
    # Only War: Enemies of the Imperium p.102 (PDF text layer).
    K + "only war enemies of the imperium|kroot hound": dict(
        source="PDF page 102 (text layer)", omitted=[],
        stats=dict(wounds=16, move=[8.0, 16.0], armour=0, total_tb=3,
                   weapons=[weapon("Ripping beak", 1, 10, 8, "R", 0, qualities=["tearing"])])),
    # Dark Heresy: Disciples of the Dark Gods p.145: her true form, taken in a
    # fight: claws 1d5+5 R (Strength Bonus included), Warp Weapon.
    K + "dark heresy disciples of the dark gods|malessence": dict(
        source="row text", omitted=["psychic powers not applied"],
        stats=dict(weapons=[weapon("Claws", 1, 5, 5, "R", 0, qualities=["warp weapon"])])),
    # Dark Heresy: Disciples of the Dark Gods p.144: no weapon or a mono blade
    # 1d5+4 R, Pen 2 (Strength Bonus included): the blade.
    K + "dark heresy disciples of the dark gods|master zentos cyran": dict(
        source="row text", omitted=[],
        stats=dict(weapons=[weapon("Sacrificial mono blade", 1, 5, 4, "R", 2)])),
    # Only War: Enemies of the Imperium p.81 (PDF text layer).
    K + "only war enemies of the imperium|medusae": dict(
        source="PDF page 81 (text layer)", omitted=["Eyeburst not applied"],
        stats=dict(weapons=[weapon("Medusae visor", 2, 10, 0, "E", 2, range=20, single=True,
                                   qualities=["other quality", "recharge"])])),
    # Rogue Trader: The Koronus Bestiary p.90: the Weapons label is letter-spaced.
    K + "rogue trader the koronus bestiary|render": dict(
        source="row text", omitted=[],
        stats=dict(weapons=[weapon("Implanted mono-blades", 1, 10, 15, "R", 4, qualities=["tearing"])])),
    # Dark Heresy: Disciples of the Dark Gods p.39: range "15" (metres) lacks
    # its unit.
    K + "dark heresy disciples of the dark gods|shade priest": dict(
        source="row text", omitted=[],
        stats=dict(weapons=[weapon("Compact laspistol", 1, 10, 1, "E", 0, range=15, single=True,
                                   qualities=["reliable"])])),
    # Black Crusade: Tome of Excess p.89 (PDF text layer).
    K + "black crusade tome of excess|soul grinder": dict(
        source="PDF page 89 (text layer)", omitted=[],
        stats=dict(weapons=[
            weapon("Daemon claw", 2, 10, 10, "R", 4, qualities=["razor sharp"]),
            weapon("Mechanical claw", 2, 10, 12, "R", 6, qualities=["tearing", "unwieldy"]),
            weapon("Harvester cannon", 1, 10, 6, "I", 2, range=180, single=False,
                   qualities=["devastating"]),
            weapon("Mawcannon gout fire", 2, 10, 0, "I", 3, range=45, single=True,
                   qualities=["devastating", "spray", "toxic"]),
            weapon("Mawcannon spittle fire", 2, 10, 5, "X", 5, range=210, single=True,
                   qualities=["blast", "devastating", "recharge", "toxic"])])),
    # Black Crusade: Tome of Excess p.90 (PDF text layer).
    K + "black crusade tome of excess|subjugator": dict(
        source="PDF page 90 (text layer)", omitted=[],
        stats=dict(wounds=108, move=[11.0, 22.0], armour=26, total_tb=16,
                   unnatural=dict(s=["+", 6], t=None, ag=None), dodge=0,
                   weapons=[weapon("Hellslicer claws", 3, 10, 11, "R", 4,
                                   qualities=["razor sharp", "tearing"]),
                            weapon("Tormentor cannon", 2, 10, 6, "E", 2, range=180, single=True,
                                   qualities=["other quality", "proven", "recharge", "reliable"])])),
    # The unqualified 8 is the power armour's base AP; Body overrides it.
    K + "black crusade tome of excess|warp talon": dict(
        row_sha256="f7340841bf96a6eee68efed0d9d066192dc33eda68c4e1b531d054ebff618d08",
        source="Black Crusade: Tome of Excess printed p. 109, PDF p. 110 (power armour)",
        stats=dict(armour_locations=dict(head=8, arms=8, body=10, legs=8)), omitted=[]),
    # Black Crusade core p.368 (PDF text layer).
    K + "black crusade core rulebook|victoria aldrich": dict(
        source="PDF page 368 (text layer)", omitted=[],
        stats=dict(weapons=[
            weapon("Anointed Plasma Pistol", 1, 10, 8, None, 8, range=40, single=True,
                   qualities=["maximal", "other quality", "proven"]),
            weapon("The Twice-Blessed Spear", 1, 10, 10, "R", 12,
                   qualities=["balanced", "force", "other quality"])])),
    # Dark Heresy core p.346 (PDF text layer).
    K + "dark heresy core rulebook|witch": dict(
        source="PDF page 346 (text layer)", omitted=["psychic powers not applied"],
        stats=dict(weapons=[weapon("Knife", 1, 5, 3, "R", 0, qualities=["primitive"]),
                            weapon("Stub automatic", 1, 10, 3, "I", 0, range=30, single=True)])),
}

# Black Crusade core p.392 (PDF text layer): staff 1d10+2 E, Pen 0, Balanced,
# Primitive (7); the row lost the Weapons line.
HAND[K + "black crusade core rulebook|renkard copax"] = dict(
    source="PDF page 392 (text layer)", omitted=["psychic powers and ensorcelled ward not applied"],
    stats=dict(weapons=[weapon("Staff of Office", 1, 10, 2, "E", 0, qualities=["balanced", "primitive"],
                               primitive_cap=7)]))

# Black Crusade core p.362 (PDF word positions): the characteristic row
# prints "3 8" under Per and "3 3" under Fel; each pair sits under one column
# label (x 177-184 under Per at 178, 218-229 under Fel at 222), so Per 38,
# WP 49, Fel 33. Reinforced Robes cover all but the Head.
HAND[K + "black crusade core rulebook|cursed oracle"] = dict(
    source="PDF page 362 (word positions under the column labels)",
    omitted=["psychic powers (Doombolt, Precognition, Precognitive Dodge, Glimpse) not applied"],
    stats=dict(characteristics=dict(ws=28, bs=34, s=38, t=36, ag=35, int=45, per=38, wp=49, fel=33),
               split_cells=[], armour=3, armour_locations=dict(head=0, arms=3, body=3, legs=3)))

# Adversaries whose block, read by hand, cannot become a card: the precise
# reason (the reader's own tag would only say what it failed to find).
BLOCKED = {
    K + "deathwatch the jericho reach|adept bhrawk":
        "source: the only weapon (Las Pistol) prints no damage roll (book page 236 the same)",
    K + "deathwatch the jericho reach|magos xenologis klute":
        "source: both weapons (hand flamer, plasma pistol) print no damage roll (book page 236 the same)",
    K + "black crusade core rulebook|administratum adept":
        "source: characteristic row printed split in the book too (page 364, '22 2 3 24 ...')",
    K + "dark heresy blood of martyrs|arco flagellant passive mode":
        "source: passive-mode profile (WS -, no weapon); it attacks only in its active profile",
    K + "dark heresy disciples of the dark gods|arco flagellant passive mode":
        "source: passive-mode profile (WS -, no weapon); it attacks only in its active profile",
    K + "dark heresy disciples of the dark gods|blood wraith true form":
        "needs primitive: possession attack (the true form has no weapon; its attack engulfs and possesses)",
    K + "dark heresy disciples of the dark gods|cryptos natural form":
        "needs primitive: Cryptos Possession (no weapon and Strength -, so no unarmed attack)",
    K + "black crusade tome of blood|gun thrall":
        "needs primitive: automatic fire (its only weapon, the razor cannon, is full-auto only)",
    K + "deathwatch the achilus assault|heavy gun drone":
        "needs primitive: automatic fire (its only weapon, the burst cannon, is full-auto only)",
    K + "dark heresy creatures anathema|logos daemonis":
        "source: its attacks (ribbons, limb-bodies) state no damage roll",
    K + "deathwatch the achilus assault|simuloptera hive":
        "source: weapons 'as fused or equipped' (none stated)",
    K + "dark heresy creatures anathema|sinophian bore worm":
        "source: Burrowing Teeth states no damage roll (latch-and-burrow rule)",
}
