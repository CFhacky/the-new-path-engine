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
    the same number (its first row is 8-9 for 8-9); from 19 ("19+" for
    "28+") two points a level, the table's own pitch."""
    if v < 8:
        return v
    if v >= 19:
        return 28 + 2 * (v - 19)
    return band(GURPS, v)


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


def terms(effect):
    """Which score feeds this attack."""
    if effect.get("ranged"):
        return dict(attack="dex", damage=None)
    return dict(attack="str", damage="str", halves=3 if effect.get("power_category") == "two_hand" else 2)


def apply(report):
    """Give a converted fighter its six scores and its attacks their score,
    where the converter left them unwritten. Returns True when it did."""
    card = report["card"]
    if card.get("attributes"):
        return False
    if control(report):
        return True
    found = scores(card)
    if not found:
        return False
    card["attributes"] = found
    if type(card.get("hd")) is not int and "con" in found and type(card.get("hp")) is int:
        # Hit Dice, which a Constitution change multiplies (abilities.con_hp):
        # the number of d8 (the monster die, 4.5 a die) that with the
        # converted Constitution modifier gives the card's hit points.
        each = 4.5 + (found["con"] - 10) // 2
        card["hd"] = max(1, round(card["hp"] / max(1.0, each)))
    for rules in (report.get("rules") or {}, card.get("abilities") or {}):
        for rule in rules.values():
            for e in rule.get("effects", []) if isinstance(rule, dict) else []:
                if e.get("op") == "profile" and "ability_terms" not in e:
                    e["ability_terms"] = terms(e)
    return True
