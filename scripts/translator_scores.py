"""The six 3.5e ability scores of a converted Warhammer or GURPS fighter,
from the campaign's translator tables.

The tables are the owner's rulings, copied from the translator skills:
  corpus-mass-translator references/wargame-profile-conversion.md
    "WFRP PERCENTILE -> BOTH SYSTEMS" (WFRP and the FFG 40K percentiles,
    which that file says are the same scale family) and its routing line
    (S->STR, T->CON, Ag->DEX, Int->INT, WP->WIS, Fel->CHA);
    "WFB PROFILE -> D&D 3.5e" (S->STR, T->CON, I->DEX, Ld->WIS/CHA).
  system-translator references/exchange-rates.md
    "3.5e Score -> GURPS Attribute" (read backwards for a GURPS creature)
    and "GURPS Attribute Mapping" (ST, DX, HT, IQ; Wisdom from Will or Per;
    Charisma from IQ).

Engineering calls, where a table gives a band and not one number:
  a value is placed inside its band by straight-line position;
  a value under a table's first row continues that row's slope;
  a value over the last row ("28+", "19+") continues the last band's slope;
  a characteristic the source block does not print gives no score (the
  creature has none; nothing is invented).

Each attack then records which score feeds it (abilities.Turn.ability_attack
and ability_damage): Strength to hit and to damage in melee (one and a half
times two-handed, SRD), Dexterity to hit at range with no score on damage.
"""

import math

SCORES = ("str", "dex", "con", "int", "wis", "cha")

# (source low, source high, 3.5e low, 3.5e high)
PERCENTILE = ((20, 30, 8, 10), (31, 40, 10, 12), (41, 50, 12, 14), (51, 60, 14, 16),
              (61, 70, 16, 18), (71, 80, 18, 22), (81, 90, 22, 28))
# WFB 1-10 profile values.
WFB_S = ((2, 2, 6, 8), (3, 3, 10, 11), (4, 4, 16, 18), (5, 5, 20, 22), (6, 6, 24, 26),
         (7, 7, 28, 31), (8, 8, 32, 36), (9, 10, 38, 46))
WFB_T = ((2, 2, 8, 10), (3, 3, 10, 12), (4, 4, 14, 16), (5, 5, 18, 20), (6, 6, 22, 24),
         (7, 7, 26, 28))
WFB_I = ((1, 2, 6, 9), (3, 3, 10, 12), (4, 4, 12, 14), (5, 5, 14, 16), (6, 6, 16, 18),
         (7, 7, 18, 20))
WFB_LD = ((4, 5, 6, 9), (6, 7, 10, 12), (8, 8, 13, 15), (9, 9, 16, 19))
# GURPS attribute -> 3.5e score (exchange-rates.md read backwards).
GURPS = ((8, 9, 8, 9), (10, 10, 10, 11), (11, 11, 12, 13), (12, 12, 14, 15), (13, 13, 16, 17),
         (14, 14, 18, 19), (15, 15, 20, 21), (16, 16, 22, 23), (17, 17, 24, 25), (18, 18, 26, 27))


def band(rows, value):
    """The 3.5e score for a source value: its row's band by position; outside
    the table, the nearest row's slope continued (never under 1)."""
    for low, high, a, b in rows:
        if low <= value <= high:
            if high == low:
                return (a + b) // 2
            return a + (b - a) * (value - low) // (high - low)
    for (_l, high, _a, b), (low, _h, a, _b) in zip(rows, rows[1:]):
        if high < value < low:
            return (a + b) // 2
    low, high, a, b = rows[0] if value < rows[0][0] else rows[-1]
    span = max(1, high - low)
    slope = max(1, b - a)
    if value < low:
        return max(1, a - ((low - value) * slope + span - 1) // span)
    return b + ((value - high) * slope + span - 1) // span


def from_percentile(c):
    """WFRP or 40K Roleplay percentile characteristics."""
    routes = (("str", "s"), ("dex", "ag"), ("con", "t"), ("int", "int"), ("wis", "wp"), ("cha", "fel"))
    return {score: band(PERCENTILE, c[key]) for score, key in routes if type(c.get(key)) is int}


def gurps_score(v):
    """One GURPS attribute as a 3.5e score: the table from 8 to 18; under 8
    the same number (its first row is 8-9 for 8-9). The last row is only
    "19+ for 28+", so from 19 the score grows the way 3.5e Strength does
    with lifting capacity: GURPS Basic Lift goes with the square of ST
    (Basic Set p.15) and 3.5e capacity doubles every 5 points (PHB p.162),
    so doubling ST adds 10."""
    if v < 8:
        return v
    if v >= 19:
        return 28 + round(10 * math.log2(v / 19))
    return band(GURPS, v)


# A GURPS weapon skill as a 3.5e base attack bonus: the campaign's own table
# (hybrid-35e-conversion, "Combat Conversion (BAB -> GURPS Weapon Skill)"),
# read backwards. (skill low, skill high, BAB low, BAB high)
GURPS_SKILL_BAB = ((9, 10, 0, 1), (11, 12, 2, 4), (13, 14, 5, 7), (15, 16, 8, 10), (17, 18, 11, 14),
                   (19, 20, 15, 17), (21, 22, 18, 20))


def gurps_attack(skill):
    """The 3.5e base attack bonus for a GURPS skill level; the Strength or
    Dexterity modifier is added when the card's scores are written (d20)."""
    if skill < 9:
        return skill - 9
    if skill > 22:
        return 20 + (skill - 22)
    return band(GURPS_SKILL_BAB, skill)


# The middle of each "WS -> Target 3.5e melee attack (total)" row.
WS_ATTACK = {1: 1.5, 2: 1.5, 3: 4.5, 4: 7.5, 5: 10.5, 6: 14.0, 7: 18.0, 8: 23.0, 9: 28.0, 10: 32.0}


def percentile_attack(characteristic):
    """The 3.5e attack total for a WFRP or 40K Roleplay WS or BS. The tables
    route WS to the attack bonus and give its numbers only for the 1-10
    profile, so the percentile is read as a profile value by the file's own
    anchors (a Chaos Warrior is WS 5 on the tabletop and about 45 in WFRP;
    a State Trooper 3 and about 31; a Bloodthirster 10 and 90): one profile
    point per 9, and a straight line between the rows' middles."""
    w = max(1.0, min(10.0, characteristic / 9))
    low = int(w)
    high = min(10, low + 1)
    return int(WS_ATTACK[low] + (WS_ATTACK[high] - WS_ATTACK[low]) * (w - low))


def modifier(score):
    return (score - 10) // 2


# The middle of each WS row's "BAB source" Hit Dice.
WS_HD = {1: 1.5, 2: 1.5, 3: 3.0, 4: 6.0, 5: 8.0, 6: 11.5, 7: 14.5, 8: 18.0, 9: 21.0, 10: 23.0}


def hit_dice(attack):
    """Hit Dice for a creature whose best attack total is ``attack``: the WS
    row that gives that attack (WS_ATTACK read backwards) and that row's
    "BAB source" Hit Dice, on a straight line between rows."""
    if attack <= WS_ATTACK[2]:
        return 1
    for low in range(2, 10):
        a, b = WS_ATTACK[low], WS_ATTACK[low + 1]
        if attack <= b:
            w = (attack - a) / (b - a)
            return max(1, round(WS_HD[low] + (WS_HD[low + 1] - WS_HD[low]) * w))
    return round(WS_HD[10]) + (attack - 32) // 2


def d20(card, found):
    """Write a converted creature's 3.5e values from its converted scores:
    AC and touch 10 + Dexterity (the source's armour stays as DR),
    initiative Dexterity, Hit Dice from its best attack, and saves at the poor
    progression (HD // 3) plus Constitution, Dexterity and Wisdom."""
    card["attributes"] = found
    dex, con, wis = (modifier(found[k]) if k in found else 0 for k in ("dex", "con", "wis"))
    if type(card.get("hd")) is not int:
        card["hd"] = hit_dice(card["bab"])
    base = card["hd"] // 3
    card["ac"] = card["touch"] = 10 + dex
    card["initiative"] = dex
    card["saves"] = {"fort": base + con, "ref": base + dex, "will": base + wis}
    return card


# ---------------------------------------------------------------------------
# GURPS creatures in 3.5e combat (owner ruling, 17 December 2026): hit points
# are Hit Dice x d8 + the Constitution modifier a die, and damage is the
# 3.5e die of the weapon or natural attack + the Strength modifier.
# ---------------------------------------------------------------------------

# "MONSTER ABILITY SCORE ARRAYS BY CR" (system-translator exchange-rates.md),
# the Primary column read backwards: (score low, score high, CR low, CR high).
PRIMARY_CR = ((10, 17, 1, 4), (18, 20, 5, 5), (21, 26, 6, 10), (27, 34, 11, 15), (35, 42, 16, 20))

# GURPS Size Modifier as 3.5e size steps from Medium, by length (Basic Set
# p.19 against the Monster Manual's size table).
SM_STEPS = {-6: -3, -5: -3, -4: -2, -3: -2, -2: -1, -1: -1, 0: 0, 1: 1, 2: 2, 3: 2, 4: 3, 5: 3}

# Natural attacks: the row of d35e_import.NATURAL_DAMAGE (the Monster
# Manual's natural weapon damage by size) each kind of attack reads.
NATURAL = (
    (1, ("bite", "teeth", "fang", "beak", "mandible", "horn", "antler", "tusk", "gore", "jaws", "maw")),
    (2, ("claw", "talon", "pincer", "sting", "tentacle", "hoof", "hooves", "nail")),
    (0, ("slam", "striker", "tail", "bash", "trample", "swing", "wing", "fist", "stomp", "ram", "butt")),
)
UNARMED = ("punch", "kick", "brass knuckles", "unarmed", "karate", "boxing", "brawling")
# GURPS weapon names that the 3.5e weapon list calls something else.
WEAPON_ALIASES = {
    "broadsword": "longsword", "thrusting broadsword": "longsword", "shortsword": "sword, short",
    "short sword": "sword, short", "large knife": "dagger", "small knife": "dagger", "knife": "dagger",
    "long knife": "sword, short", "shamshir": "scimitar", "saber": "scimitar", "sabre": "scimitar",
    "cavalry saber": "scimitar", "axe": "battleaxe", "hatchet": "handaxe", "throwing axe": "axe, throwing",
    "great axe": "greataxe", "regular bow": "shortbow", "short bow": "shortbow", "long bow": "longbow",
    "composite bow": "longbow, composite", "knobbed club": "club", "light club": "club", "baton": "club",
    "maul": "greatclub", "naginata": "glaive", "mace": "mace, heavy", "small mace": "mace, light",
    "staff": "quarterstaff", "bastard sword": "sword, bastard", "katana": "sword, bastard",
    "two-handed sword": "greatsword", "greatsword": "greatsword", "thrusting greatsword": "greatsword",
    "smallsword": "rapier", "main-gauche": "dagger", "pick": "pick, heavy", "warhammer": "warhammer",
    "pollaxe": "halberd", "poleaxe": "halberd", "dueling halberd": "halberd", "bowie knife": "dagger",
    "crossbow": "crossbow, light", "pistol crossbow": "crossbow, hand", "medium shield": "shield, heavy",
    "large shield": "shield, heavy", "small shield": "shield, light", "light shield": "shield, light",
    "lance": "lance", "whip": "whip", "flail": "flail", "morningstar": "morningstar", "sling": "sling",
    "blowpipe": "blowgun", "net": "net", "trident": "trident", "sickle": "sickle", "scythe": "scythe",
    "chain": "chain, spiked", "kusari": "chain, spiked", "cutlass": "scimitar", "tulwar": "scimitar",
}


def _weapons():
    """{lowercase name: (dice, critical, multiplier, two-handed, ranged)} from
    the vendored D35E weapons pack (vendor/d35e/packs/weapons-and-ammo.db)."""
    global _WEAPONS
    if _WEAPONS is None:
        import json
        from pathlib import Path
        _WEAPONS = {}
        pack = Path(__file__).resolve().parents[1] / "vendor" / "d35e" / "packs" / "weapons-and-ammo.db"
        for line in pack.read_text(encoding="utf8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            data = row.get("data") or row.get("system") or {}
            w = data.get("weaponData") or {}
            dice = str(w.get("damageRoll") or "").split("/")[0].strip()
            if row.get("type") != "weapon" or not _DIE.fullmatch(dice):
                continue
            _WEAPONS[row["name"].casefold()] = (
                dice, int(w.get("critRange") or 20), int(w.get("critMult") or 2),
                data.get("weaponSubtype") == "2h", data.get("weaponSubtype") == "ranged")
    return _WEAPONS


_WEAPONS = None


def _d35e():
    """scripts/d35e_import.py, whatever the caller's import path."""
    import importlib
    import sys
    from pathlib import Path
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    return importlib.import_module("d35e_import")
_DIE = __import__("re").compile(r"(\d+)d(\d+)")


def _sized(dice, steps):
    """A Medium die at another size (d35e_import.size_die, the D35E system's
    own size scaling)."""
    if not steps:
        return dice
    d35e_import = _d35e()
    n, sides = map(int, _DIE.fullmatch(dice).groups())
    return d35e_import.size_die(n, sides, steps)


def gurps_weapon(label):
    """The 3.5e weapon a GURPS attack line names, else None: the longest
    alias or 3.5e weapon name the label contains as whole words."""
    import re
    text = re.sub(r"[^a-z' -]+", " ", label.casefold())
    names = _weapons()
    found = [(len(k), names[v]) for k, v in WEAPON_ALIASES.items()
             if v in names and re.search(rf"\b{re.escape(k)}\b", text)]
    for name, w in names.items():
        plain = " ".join(reversed(name.split(", ")))  # "sword, short" -> "short sword"
        if re.search(rf"\b{re.escape(plain)}\b", text) or re.search(rf"\b{re.escape(name)}\b", text):
            found.append((len(plain), w))
    return max(found)[1] if found else None


def gurps_damage(label, effect, strength, steps):
    """Rewrite one GURPS attack's damage as 3.5e (the ruling above); returns
    a note when the attack's kind had to be read rather than matched."""
    import re
    d35e_import = _d35e()
    low = label.casefold()
    note = None
    weapon = gurps_weapon(label)
    size = d35e_import._target_size(steps)
    halves, critical = 2, (20, 2)
    if weapon and not any(k in low for k in UNARMED):
        dice, crit, mult, two_hand, ranged = weapon
        dice, critical = _sized(dice, steps), (crit, mult)
        halves = 0 if effect.get("ranged") or ranged else 3 if two_hand else 2
    elif any(k in low for k in UNARMED):
        dice = _sized("1d3", steps)  # Player's Handbook: unarmed strike 1d3
    else:
        row = next((r for r, words in NATURAL if any(w in low for w in words)), None)
        if row is None:
            # An attack the block gives only a damage type for (GURPS 3e
            # Bestiary "Damage" column): crushing is a slam, cutting and
            # impaling a bite.
            row = 0 if re.search(r"\bcr\b|crush", low) else 1
            note = f"{label}: unnamed in the source, read as a {'slam' if row == 0 else 'bite'}"
        dice = d35e_import.NATURAL_DAMAGE[row][size]
        if "trample" in low:
            halves = 3  # Monster Manual: trample adds 1.5 x Strength
    if effect.get("ranged"):
        halves = 0  # no Strength on a ranged attack's damage
    bonus = modifier(strength)
    effect["dice"] = dice if _DIE.fullmatch(dice) else "1d1"  # a flat 1 (or 0) point
    # One-sided dice always show their maximum, so the Fury bonus die is off
    # for them (codex_gurps3e flat damage); real dice take it as usual.
    effect.pop("fury", None)
    if effect["dice"].endswith("d1"):
        effect["fury"] = False
    effect["bonus"] = bonus if bonus < 0 or not halves else bonus * halves // 2
    if not halves:
        effect["bonus"] = 0
    if critical != (20, 2):
        effect["critical"], effect["multiplier"] = critical
    if not effect.get("ranged"):
        effect["ability_terms"] = (dict(attack="str", damage="str", halves=halves) if halves
                                   else dict(attack="str", damage=None))
    return note


def gurps_steps(sm, st):
    """3.5e size steps from Medium: from the printed Size Modifier, else from
    GURPS ST (a rat's 2 is Tiny, a horse's 20 Large, an elephant's 45 Huge)."""
    if type(sm) is int:
        return 4 if sm > 5 else SM_STEPS[max(-6, sm)]
    return next(step for top, step in ((3, -2), (7, -1), (19, 0), (39, 1), (79, 2), (159, 3),
                                       (10 ** 9, 4)) if st <= top)


def gurps_d20(card, sm=None):
    """d20() for a GURPS creature card carrying native_attributes. Its attacks
    arrive at their base attack bonus (gurps_attack): each takes the Strength
    modifier in melee and the Dexterity modifier at range (3.5e). Hit Dice
    are the higher of the base attack bonus and the CR its best score gives
    (PRIMARY_CR); hit points and damage follow the ruling above. An attack
    with its own damage kind (an innate energy attack) keeps its dice."""
    found = from_gurps(card.get("native_attributes") or {})
    base = card["bab"]
    steps = gurps_steps(sm, (card.get("native_attributes") or {}).get("st", 10))
    strength = found.get("str", 10)
    for label, rule in (card.get("abilities") or {}).items():
        for e in rule.get("effects", []) if isinstance(rule, dict) else []:
            if e.get("op") == "profile" and type(e.get("accuracy")) is int:
                score = found.get("dex" if e.get("ranged") else "str")
                e["accuracy"] += modifier(score) if type(score) is int else 0
                if "damage_kind" not in e:
                    note = gurps_damage(label, e, strength, steps)
                    if note and note not in card.setdefault("notes", []):
                        card["notes"].append(note)
    if type(card.get("hd")) is not int:
        best = max(found.values())
        rating = 1 if best < 10 else int(band(PRIMARY_CR, best))
        card["hd"] = max(1, base, rating)
    con = modifier(found["con"]) if "con" in found else 0
    card["native_hp"] = card["hp"]
    card["hp"] = max(card["hd"], int(card["hd"] * (4.5 + con)))
    return d20(card, found)

def from_gurps(c):
    """GURPS ST, DX, IQ, HT (and Will or Per where the block prints them)."""
    wis = c.get("will", c.get("per", c.get("iq")))
    routes = (("str", c.get("st")), ("dex", c.get("dx")), ("con", c.get("ht")), ("int", c.get("iq")),
              ("wis", wis), ("cha", c.get("iq")))
    return {score: gurps_score(v) for score, v in routes if type(v) is int and v > 0}


def from_wfb(c):
    """A Warhammer Fantasy Battle 1-10 profile."""
    out = {}
    for score, key, rows in (("str", "s", WFB_S), ("con", "t", WFB_T), ("dex", "i", WFB_I),
                             ("wis", "ld", WFB_LD), ("cha", "ld", WFB_LD)):
        if type(c.get(key)) is int and c[key] > 0:
            out[score] = band(rows, c[key])
    return out


# The three control sheets, by their source line: the printed scores and Hit
# Dice (Codex MM1 rows "Hobgoblin, 1st-Level Warrior" and "Dire Rat"; the
# evoker's own source line, with Strength 10 from its +1 quarterstaff at BAB
# +1 and no Charisma stated), and the score in each attack (the dire rat's
# bite uses Weapon Finesse, MM1 p.65).
CONTROLS = (
    ("MM1 p.154 Hobgoblin, 1st-Level Warrior", dict(str=13, dex=13, con=14, int=10, wis=9, cha=8), 1,
     {"Longsword": dict(attack="str", damage="str", halves=2)}),
    ("MM1 p.65 Dire Rat", dict(str=10, dex=17, con=12, int=1, wis=12, cha=4), 1,
     {"Bite": dict(attack="dex", damage="str", halves=2)}),
    ("Constructed from SRD 3.5 wizard progression: 3rd level, Int 16", dict(str=10, dex=14, con=12, int=16, wis=10),
     3, {"Quarterstaff": dict(attack="str", damage="str", halves=3)}),
)


def control(report):
    """Scores for a fighter built on a control sheet (the Codex spell and
    feat fighters stand on the hobgoblin). True when it applied."""
    card = report["card"]
    source = str(card.get("source") or "")
    for prefix, attrs, hd, attacks in CONTROLS:
        if not source.startswith(prefix):
            continue
        card["attributes"] = dict(attrs)
        card.setdefault("hd", hd)
        for rules in (report.get("rules") or {}, card.get("abilities") or {}):
            for label, t in attacks.items():
                for e in (rules.get(label) or {}).get("effects", []):
                    if e.get("op") == "profile" and "ability_terms" not in e:
                        e["ability_terms"] = dict(t)
        return True
    return False


def scores(card):
    """The card's converted scores, or None when it carries no source block."""
    c = card.get("characteristics")
    if isinstance(c, dict):
        return from_percentile(c)
    c = card.get("native_attributes")
    if isinstance(c, dict):
        return from_gurps(c)
    c = card.get("wfb_profile")
    if isinstance(c, dict):
        return from_wfb(c)
    return None


def terms(effect, off_hand=False):
    """Which score feeds this attack, by the 3.5e rules (Player's Handbook
    p.134 and p.113): a ranged attack rolls on Dexterity and adds no score
    to its damage; a melee attack rolls on Strength and adds Strength to
    its damage, half again in two hands and half in the off hand. An attack
    with no damage bonus of its own (a check for damage, a trip) adds none."""
    if effect.get("ranged"):
        return dict(attack="dex", damage=None)
    if "bonus" not in effect or effect.get("dice") == "1d1":
        return dict(attack="str", damage=None)
    halves = 3 if effect.get("power_category") == "two_hand" else 1 if off_hand else 2
    return dict(attack="str", damage="str", halves=halves)


def sheet_terms(report):
    """Write each attack's score on a 3.5e sheet that carries its six scores
    and no Weapon Finesse: an attack beside one marked primary is the off
    hand."""
    card = report["card"]
    scores_ = card.get("attributes") or {}
    if any(type(scores_.get(k)) is not int for k in SCORES):
        return
    feats = [str(f.get("name") if isinstance(f, dict) else f) for k in (
        "feat_selections", "audit_feats", "passive_feats") for f in (card.get(k) or [])]
    finesse = "Weapon Finesse" in feats
    for rules in (report.get("rules") or {}, card.get("abilities") or {}):
        for rule in rules.values():
            effects = [e for e in (rule.get("effects", []) if isinstance(rule, dict) else [])
                       if e.get("op") == "profile"]
            paired = any(e.get("primary") for e in effects)
            for e in effects:
                if "ability_terms" not in e:
                    t = terms(e, off_hand=paired and not e.get("primary"))
                    if finesse and e.get("power_category") in ("light", "unarmed") and not e.get("ranged"):
                        t["attack"] = "dex"
                    e["ability_terms"] = t


def apply(report):
    """Give a converted fighter its six scores and its attacks their score,
    where the converter left them unwritten. Returns True when it did."""
    card = report["card"]
    if not card.get("attributes") and control(report):
        return True
    found = scores(card)
    if not found:
        return False
    card.setdefault("attributes", found)
    found = card["attributes"]
    if type(card.get("hd")) is not int and type(card.get("bab")) is int:
        card["hd"] = hit_dice(card["bab"])
    for rules in (report.get("rules") or {}, card.get("abilities") or {}):
        for rule in rules.values():
            for e in rule.get("effects", []) if isinstance(rule, dict) else []:
                if e.get("op") == "profile" and "ability_terms" not in e:
                    e["ability_terms"] = terms(e)
    return True
