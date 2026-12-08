"""SRD 3.5 base weapons (PHB Table 7-5): Medium damage, threat range, critical
multiplier, Power Attack category and range increment. Game statistics only.

A Codex item row that says it "functions as a +2 warhammer" names its base
weapon; this table supplies the numbers the row takes for granted.
"""

# name: (dice, threat, multiplier, category, range increment or None)
WEAPONS = {
    "gauntlet": ("1d3", 20, 2, "light", None),
    "unarmed strike": ("1d3", 20, 2, "unarmed", None),
    "dagger": ("1d4", 19, 2, "light", 10),
    "punching dagger": ("1d4", 20, 3, "light", None),
    "spiked gauntlet": ("1d4", 20, 2, "light", None),
    "light mace": ("1d6", 20, 2, "light", None),
    "sickle": ("1d6", 20, 2, "light", None),
    "club": ("1d6", 20, 2, "one_hand", 10),
    "heavy mace": ("1d8", 20, 2, "one_hand", None),
    "morningstar": ("1d8", 20, 2, "one_hand", None),
    "shortspear": ("1d6", 20, 2, "one_hand", 20),
    "longspear": ("1d8", 20, 3, "two_hand", None),
    "quarterstaff": ("1d6", 20, 2, "two_hand", None),
    "spear": ("1d8", 20, 3, "two_hand", 20),
    "heavy crossbow": ("1d10", 19, 2, "ranged", 120),
    "light crossbow": ("1d8", 19, 2, "ranged", 80),
    "hand crossbow": ("1d4", 19, 2, "ranged", 30),
    "repeating heavy crossbow": ("1d10", 19, 2, "ranged", 120),
    "repeating light crossbow": ("1d8", 19, 2, "ranged", 80),
    "repeating crossbow": ("1d8", 19, 2, "ranged", 80),
    "dart": ("1d4", 20, 2, "ranged", 20),
    "javelin": ("1d6", 20, 2, "ranged", 30),
    "sling": ("1d4", 20, 2, "ranged", 50),
    "throwing axe": ("1d6", 20, 2, "light", 10),
    "light hammer": ("1d4", 20, 2, "light", 20),
    "handaxe": ("1d6", 20, 3, "light", None),
    "kukri": ("1d4", 18, 2, "light", None),
    "light pick": ("1d4", 20, 4, "light", None),
    "sap": ("1d6", 20, 2, "light", None),
    "short sword": ("1d6", 19, 2, "light", None),
    "battleaxe": ("1d8", 20, 3, "one_hand", None),
    "light flail": ("1d8", 20, 2, "one_hand", None),
    "flail": ("1d8", 20, 2, "one_hand", None),
    "longsword": ("1d8", 19, 2, "one_hand", None),
    "heavy pick": ("1d6", 20, 4, "one_hand", None),
    "rapier": ("1d6", 18, 2, "one_hand", None),
    "scimitar": ("1d6", 18, 2, "one_hand", None),
    "trident": ("1d8", 20, 2, "one_hand", 10),
    "warhammer": ("1d8", 20, 3, "one_hand", None),
    "falchion": ("2d4", 18, 2, "two_hand", None),
    "glaive": ("1d10", 20, 3, "two_hand", None),
    "greataxe": ("1d12", 20, 3, "two_hand", None),
    "greatclub": ("1d10", 20, 2, "two_hand", None),
    "heavy flail": ("1d10", 19, 2, "two_hand", None),
    "greatsword": ("2d6", 19, 2, "two_hand", None),
    "guisarme": ("2d4", 20, 3, "two_hand", None),
    "halberd": ("1d10", 20, 3, "two_hand", None),
    "lance": ("1d8", 20, 3, "two_hand", None),
    "heavy lance": ("1d8", 20, 3, "two_hand", None),
    "light lance": ("1d6", 20, 3, "two_hand", None),
    "ranseur": ("2d4", 20, 3, "two_hand", None),
    "scythe": ("2d4", 20, 4, "two_hand", None),
    "longbow": ("1d8", 20, 3, "ranged", 100),
    "composite longbow": ("1d8", 20, 3, "ranged", 110),
    "shortbow": ("1d6", 20, 3, "ranged", 60),
    "composite shortbow": ("1d6", 20, 3, "ranged", 70),
    "kama": ("1d6", 20, 2, "light", None),
    "nunchaku": ("1d6", 20, 2, "light", None),
    "sai": ("1d4", 20, 2, "light", 10),
    "siangham": ("1d6", 20, 2, "light", None),
    "bastard sword": ("1d10", 19, 2, "one_hand", None),
    "dwarven waraxe": ("1d10", 20, 3, "one_hand", None),
    "whip": ("1d3", 20, 2, "one_hand", None),
    "orc double axe": ("1d8", 20, 3, "two_hand", None),
    "spiked chain": ("2d4", 20, 2, "two_hand", None),
    "dire flail": ("1d8", 20, 2, "two_hand", None),
    "gnome hooked hammer": ("1d8", 20, 3, "two_hand", None),
    "two-bladed sword": ("1d8", 19, 2, "two_hand", None),
    "dwarven urgrosh": ("1d8", 20, 3, "two_hand", None),
    "bolas": ("1d4", 20, 2, "ranged", 10),
    "shuriken": ("1d2", 20, 2, "ranged", 10),
    "khopesh": ("1d8", 19, 2, "one_hand", None),
}

ALIASES = {
    "short avord": "short sword", "shore sword": "short sword", "longswond": "longsword",
    "bastand sword": "bastard sword", "great sword": "greatsword", "long sword": "longsword",
}


def find(text):
    """The longest base-weapon name that ends ``text`` (lower case), or None."""
    text = " ".join(text.casefold().split())
    for alias, real in ALIASES.items():
        if text.endswith(alias):
            return real
    best = None
    for name in WEAPONS:
        if text == name or text.endswith(" " + name):
            if best is None or len(name) > len(best):
                best = name
    return best
