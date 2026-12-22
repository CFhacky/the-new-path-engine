"""Converter for the 40K Roleplay and WFRP Codex rows whose text was recovered.

The Codex export had no ``full`` text for most rows of six families
(wh40krp_weapon, wh40krp_armour, wh40krp_forcefield, wh40krp_gear, wfrp_gear,
wfrp_mutation). That text was later recovered from the owner's OCR'd books
into the private export, where each such row carries
``"text_source": "recovered"``. This module converts exactly those rows; rows
that already had text belong to the family converters (codex_wh40krp and
others) and are never claimed here.

Book text is private. The export is read at runtime and nothing from it is
written to the repository: receipts carry the sha256 of a row's text, never the
text. The export is found at ``$NEW_PATH_CODEX_EXPORT`` (the variable
tests/test_codex_bindings.py uses) or, failing that, at
``<checkout parent>/private/codex-build/engine_data.json``. Without it this
module claims nothing and its tests skip.

What converts (every number is read from the row; no exchange rate between
d100 and d20 is applied, because none is ratified):

* weapons (wh40krp_weapon, wfrp_gear weapons) become engine attack profiles
  (``op: profile``) for a wielder whose attack total and Strength Bonus the
  sheet supplies, exactly as dnd5e.py and d35e_import.py take a weapon's
  attack total and damage bonus from the sheet. The damage roll is the
  source's: 40K's listed dice plus bonus, WFRP 2e's 1d10 plus the Damage
  rating; melee adds the wielder's Strength Bonus (both systems' core rule),
  ranged does not. Range is the source's maximum: four times the listed Range
  in 40K Roleplay (all five core rulebooks), the long range in WFRP 2e, in
  feet (1 m = 1/0.3048 ft, 1 yd = 3 ft, rounded down). Neither system
  multiplies damage on a critical, so the profile's multiplier is 1.
* armour (wh40krp_armour, wfrp_gear armour) that covers every hit location
  with one Armour Points value becomes the card's damage reduction (``dr``),
  which is what Armour Points do in both systems: subtract from each hit.
* mutations (wfrp_mutation) whose every sentence is a melee natural attack
  with a stated damage (SB+N, or a Damage N hit: 1d10+N) or the Natural
  Weapons talent (a hand weapon, SB: vendor/wfrp2e-foundry/packs/
  talents.db:108 and weapons.db:18), a natural ranged attack with a stated
  range and damage (a full action takes the whole turn; a rolled wait between
  uses is the engine's recharge lock), Armour Points on all locations, a
  rolled or fixed change to a main-profile characteristic (WS, BS, S, T, Ag,
  Int, WP, Fel), a repeat-gain rule for these, or plain description, become a
  card fragment: the attack is a profile as for weapons, the Armour Points
  add to the bearer's DR (apply_fragment), and each characteristic change is
  an initial ``char.<k>`` modifier (abilities.CHARACTERISTICS) whose amount
  the sheet supplies, since the source rolls it once when the mutation is
  gained. Its Fear points (FEAR_TALENTS) add to the bearer's total, which
  grants one talent: Menacing at 1, Unsettling at 2.
* gear with no combat rule keeps the gap tag INERT_GAP here; when its text
  also describes it without naming a combat term, scripts/importers/
  inert_items.py converts the row into the inert item record a sheet's
  inventory carries (inert_item returns that record).

Rows the patterns above do not read were translated by hand from each row's
text and committed in data/codex_recovered_warhammer/rules.json as
``{"<family>|<book>|<name>": {"sha256": [...], <one of> "mutation" | "weapon"
| "tests" | "armour" | "gap", "omitted", "note"}}`` (no book text; the sha256
list holds the digest of every export row of that identity). A hand entry
overrides the patterns only while every row's text still has a listed digest:
"mutation" is the parsed form parse_mutation returns (with an optional
"tests" list of unconditional [stat, value] d100 test modifiers; its Fear
points are always read from the row's Fear cell), "weapon" the parsed form
of a weapon row (a 40K range in metres, "range_m", becomes the four-times
maximum), "tests" the [stat, value] list of an unconditional d100 test
modifier, "armour" the armour record of an armour row whose description
states no fight rule beyond its table cells (the side-rule screen reads
words such as "only" or "bonus" in its prose), and "gap" the row's verdict (a missing primitive, a source fault, or a no-combat
verdict that scripts/importers/noncombat.py reads).

Everything else gets the first source rule the engine cannot express, per
entry (``codex_gap``). The fight engine's own mechanics (d20 against AC,
3d6 active defense, Fury) resolve the converted profiles; the source's d100
test, hit locations and Righteous Fury are not part of a profile.

Usage:
    python scripts/importers/codex_recovered_warhammer.py            # counts and gaps
    python scripts/importers/codex_recovered_warhammer.py --markdown
"""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sys

NAME = "codex_recovered_warhammer"
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EXPORT = ROOT.parent / "private" / "codex-build" / "engine_data.json"
HAND = Path(__file__).resolve().parent / "data" / "codex_recovered_warhammer" / "rules.json"
FAMILIES = {
    "wh40krp_weapon": "wh40k roleplay",
    "wh40krp_armour": "wh40k roleplay",
    "wh40krp_forcefield": "wh40k roleplay",
    "wh40krp_gear": "wh40k roleplay",
    "wfrp_gear": "wfrp",
    "wfrp_mutation": "wfrp",
}
FEET_PER_METRE = 1 / 0.3048
FEET_PER_YARD = 3
FORTY_K_MAX_RANGE = 4  # "cannot be fired at targets more than four times their range"


class Unsupported(ValueError):
    """A row that does not convert, with a tag naming the first gap."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


def fold(text):
    """Identity of a book or name: case-folded alphanumerics only."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def clean(cell):
    """A table cell with typographic dashes, daggers and OCR spacing folded."""
    text = str(cell if cell is not None else "")
    text = text.replace("–", "-").replace("—", "-").replace("−", "-").replace("×", "x")
    return " ".join(text.split())


# --------------------------------------------------------------------------
# The private export
# --------------------------------------------------------------------------


def export_path():
    env = os.environ.get("NEW_PATH_CODEX_EXPORT")
    return Path(env) if env else DEFAULT_EXPORT


@lru_cache(maxsize=None)
def _recovered(path):
    if not path.is_file():
        return None
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    index = defaultdict(list)
    for row in rule_sources.exported(path):
        if row.get("fam") in FAMILIES and row.get("text_source") == "recovered" and row.get("full"):
            index[row["fam"], fold(row.get("book")), fold(row["name"])].append(row)
    return dict(index)


def recovered():
    """{(family, book, name): [rows]} of the recovered rows, or None when the
    private export is absent."""
    return _recovered(export_path())


def available():
    """True when the export is present and holds recovered rows of the six
    families."""
    return bool(recovered())


# --------------------------------------------------------------------------
# Hand translations (data/codex_recovered_warhammer/rules.json)
# --------------------------------------------------------------------------

HAND_KINDS = ("mutation", "weapon", "tests", "armour", "gap")
HAND_KEYS = set(HAND_KINDS) | {"sha256", "omitted", "note", "repair", "of"}


@lru_cache(maxsize=None)
def hand_table():
    """{(family, book, name) folded: entry} of the hand translations."""
    if not HAND.is_file():
        return {}
    table = {}
    for key, entry in json.loads(HAND.read_text(encoding="utf8")).items():
        family, book, name = key.split("|")
        if family not in FAMILIES or set(entry) - HAND_KEYS:
            raise ValueError("malformed hand entry: " + key)
        if sum(k in entry for k in HAND_KINDS) != 1 or not entry.get("sha256"):
            raise ValueError("a hand entry has one translation and its digests: " + key)
        table[family, fold(book), fold(name)] = entry
    return table


def hand_entry(row):
    """The row's hand translation, or None. Raises Unsupported when the row's
    text no longer matches the digests it was translated from."""
    entry = hand_table().get((row["fam"], fold(row.get("book")), fold(row["name"])))
    if entry is None:
        return None
    if digest(row["full"]) not in entry["sha256"]:
        raise Unsupported("source: text changed since its hand translation", row["name"])
    return entry


def _hand_weapon(entry):
    parsed = dict(entry["weapon"])
    if "range_m" in parsed:
        parsed["range_feet"] = int(FORTY_K_MAX_RANGE * parsed.pop("range_m") * FEET_PER_METRE)
    return parsed


# --------------------------------------------------------------------------
# Weapons
# --------------------------------------------------------------------------

DICE_CELL = re.compile(r"^(\d+)\s*d\s*(\d+)\s*(?:([+-])\s*(\d+))?\s*([IREX])?$", re.I)
METRES = re.compile(r"^(\d+(?:\.\d+)?)\s*m$")
SB_RANGE = re.compile(r"^SB\s*x\s*(\d+)$", re.I)

# 40K qualities whose rule concerns only something the engine never models in
# a profile (aiming bonus, jamming on a natural 100, Ogryn wielders).
NO_ENGINE_EFFECT = {"reliable", "accurate", "inaccurate", "innacurate", "ogryn proof"}
# Qualities the profile carries (abilities.py "primitive"; Armour Piercing is
# Penetration 1, "ignore 1 Armour Point", Old World Armoury p.37).
APPLIED = {"primitive": ("primitive", True), "armour piercing": ("pen", 1),
           "tearing": ("drop_lowest", 1), "impact": ("drop_lowest", 1),
           "warp weapon": ("ignore_armour", "mundane")}
FORTY_K_ONLY = {"primitive", "tearing", "warp weapon"}
# Qualities that change the wielder's own d100 Parry (and attack) test, as
# (Parry %, attack %). 40K: Balanced "+10 to Parry", Unbalanced "-10 when used
# to Parry", Defensive "+15 to Parry, -10 to attacks" (Dark Heresy core,
# weapon special qualities). WFRP: Defensive "+10% bonus on parry attempts"
# (Old World Armoury p.43). The hybrid fight rolls no d100 Parry: by the
# owner's percentile table (system-translator, 10 percentile points = 1
# point) each full 10% is 1 point of the hybrid Parry rating or attack.
PARRY_QUALITY = {
    "wh40krp_weapon": {"balanced": (10, 0), "unbalanced": (-10, 0), "defensive": (15, -10)},
    "wfrp_gear": {"defensive": (10, 0)},
}


def percent_points(percent):
    """Whole hybrid points of a d100 modifier (10% = 1, toward zero)."""
    return int(percent / 10)


def parry_points(family, kept):
    """(Parry points, attack points) the kept qualities give their wielder."""
    table = PARRY_QUALITY.get(family, {})
    parry = sum(table[q][0] for q in kept if q in table)
    attack = sum(table[q][1] for q in kept if q in table)
    return percent_points(parry), percent_points(attack)
# Lines whose Primitive quality is the Dark Heresy (1st edition) rule: the
# target's Armour Points doubled unless its armour is Primitive too (Rogue
# Trader and Deathwatch core word it the same way), and whose Primitive
# armour gives half its AP (rounding up) against other weapons. Only War and
# Black Crusade instead print "Primitive (X)", a cap on each damage die, and
# give Primitive armour no halving rule.
PRIMITIVE_AP_LINES = ("dark heresy", "rogue trader", "deathwatch")
PRIMITIVE_CAP = re.compile(r"\bprimitive\s*[(\[]\s*\d", re.I)
PRIMITIVE_NUMBER = re.compile(r"\bprimitive\s*[(\[]\s*(\d+)", re.I)
# A weapon's description paragraph that states a rule of its own (a test, a
# penalty or bonus imposed, a quality granted, an effect ignored).
WEAPON_SIDE_RULE = re.compile(
    r"\bmust make\b|\bignor(?:es|ing)\b|\bstunned\b|\bFatigue\b|\bhalved\b"
    r"|\bha(?:s|ve) the \w+ Quality\b|\bimposes? a [–-]\s?\d+ penalty\b"
    r"|\bgrants? a \+\s?\d+ to\b", re.I)


def primitive_ap_line(row):
    """True when the row's book uses the Armour-Points form of Primitive."""
    return fold(row.get("book")).startswith(PRIMITIVE_AP_LINES)
FORTY_K_QUALITY = {
    "razor sharp": "needs primitive: degrees-of-success riders (Razor Sharp doubles Pen)",
    "melta": "needs primitive: Penetration doubled at Short Range (Melta)",
    "balanced": "needs primitive: d100 Parry test modifier",
    "unbalanced": "needs primitive: d100 Parry test modifier",
    "defensive": "needs primitive: d100 Parry test modifier",
    "unwieldy": "needs primitive: weapon cannot parry (Unwieldy)",
    "fast": "needs primitive: defender's Parry and Dodge modifier against this weapon (Fast)",
    "flexible": "needs primitive: unparryable attack (Flexible)",
    "power field": "needs primitive: weapon destruction on parry (Power Field)",
    "blast": "needs primitive: area weapon (Blast)",
    "flame": "needs primitive: area weapon and burning (Flame)",
    "spray": "needs primitive: area weapon (Spray)",
    "scatter": "needs primitive: range-dependent damage (Scatter)",
    "shocking": "needs primitive: stun on hit (Shocking)",
    "toxic": "needs primitive: toxin on hit (Toxic)",
    "concussive": "needs primitive: stun on hit (Concussive)",
    "unreliable": "needs primitive: weapon jam",
    "overheats": "needs primitive: weapon jam",
    "overheat": "needs primitive: weapon jam",
    "recharge": "needs primitive: fire every other round (Recharge)",
    "felling": "needs primitive: ignore Unnatural Toughness (Felling)",
    "force": "needs primitive: psychic channelling (Force)",
    "proven": "needs primitive: minimum damage die (Proven)",
    "crippling": "needs primitive: post-hit wound damage (Crippling)",
    "storm": "needs primitive: two hits per success (Storm)",
    "twin linked": "needs primitive: two hits per success (Twin-Linked)",
    "snare": "needs primitive: entangle on hit (Snare)",
    "maximal": "needs primitive: alternate fire mode (Maximal)",
    "overcharge": "needs primitive: alternate fire mode (Maximal)",
    "devastating": "needs primitive: horde damage (Devastating)",
    "volatile": "needs primitive: extra damage on Righteous Fury (Volatile)",
    "holy": "needs primitive: bonus damage against daemons (Holy)",
    "howling": "needs primitive: fear on hit (Howling)",
    "unstable": "needs primitive: variable damage multiplier (Unstable)",
    "piercing": "needs primitive: 40K critical damage (Piercing daemon weapon)",
    "special": "source: weapon rule given only in its text (Special)",
    "smoke": "needs primitive: smoke cloud (Smoke)",
    "haywire": "needs primitive: machine disruption field (Haywire)",
    "living weapon": "needs primitive: living weapon (Living Weapon)",
    "sanctified": "needs primitive: bonus damage against daemons (Sanctified)",
}
WFRP_QUALITY = {
    "fast": "needs primitive: defender's Parry and Dodge modifier against this weapon (Fast)",
    "slow": "needs primitive: defender's Parry and Dodge modifier against this weapon (Slow)",
    "defensive": "needs primitive: d100 Parry test modifier (Defensive)",
    "balanced": "needs primitive: off-hand Parry (Balanced)",
    "pummelling": "needs primitive: stun on hit (Pummelling)",
    "precise": "needs primitive: critical value modifier (Precise)",
    "tiring": "needs primitive: Impact only in the first round (Tiring)",
    "snare": "needs primitive: entangle on hit (Snare)",
    "shrapnel": "needs primitive: area weapon (Shrapnel)",
    "unreliable": "needs primitive: weapon jam",
    "experimental": "needs primitive: weapon jam",
    "special": "source: weapon rule given only in its text (Special)",
}


def _quality_names(cell, separator):
    names = []
    for raw in re.split(separator, clean(cell)):
        base = fold(re.sub(r"\s*[\(\[].*", "", raw.replace("†", "")))
        if base:
            names.append(base)
    return names


def _split_joined(names, table):
    """Qualities an OCR row ran together with spaces ("flexible shocking")
    are split when every word or word pair is a known quality."""
    known = set(table) | NO_ENGINE_EFFECT | set(APPLIED)
    out = []
    for q in names:
        if q in known:
            out.append(q)
            continue
        words, parts = q.split(), []
        while words:
            pair = " ".join(words[:2])
            if len(words) > 1 and pair in known:
                parts.append(pair)
                words = words[2:]
            elif words[0] in known:
                parts.append(words.pop(0))
            else:
                parts = None
                break
        out.extend(parts if parts else [q])
    return out


def _check_qualities(names, table):
    kept = []
    for q in _split_joined(names, table):
        if re.search(r"\d", q):
            raise Unsupported("source: quality cell holds other columns (OCR)", q)
        if q in NO_ENGINE_EFFECT and table is FORTY_K_QUALITY:
            kept.append(q)
            continue
        if q in APPLIED and (q in FORTY_K_ONLY) == (table is FORTY_K_QUALITY):
            kept.append(q)
            continue
        if q in PARRY_QUALITY["wh40krp_weapon" if table is FORTY_K_QUALITY else "wfrp_gear"]:
            kept.append(q)
            continue
        if q in table:
            raise Unsupported(table[q], q)
        raise Unsupported("source: weapon quality cell not a known quality", q)
    return kept


def _entry_block(row):
    """The entry's own table row in the recovered text: the blank-line
    separated chunk that starts with its name, plus every "Class:" line."""
    block = _entry_chunk(row)
    block += re.findall(r"(?m)^\s*Class:.*$", row["full"])
    return "\n".join(block)


def _chunks(row):
    return [c for c in re.split(r"\n\s*\n", row["full"]) if c.strip()]


def _entry_chunk(row):
    """The entry's own table row: the first chunk after the header whose text
    starts with its name (a long name can wrap over several lines)."""
    name = fold(row["name"])
    return [c for c in _chunks(row)[1:] if fold(c) == name or fold(c).startswith(name + " ")][:1]


def weapon_side_rule(row):
    """A rule the weapon's description paragraphs state beyond its table row
    (a test, an imposed penalty or bonus, a quality granted, an effect
    ignored), or None."""
    entry = _entry_chunk(row)
    prose = " ".join(" ".join(c.split()) for c in _chunks(row)[1:] if c not in entry)
    return WEAPON_SIDE_RULE.search(prose)


def text_qualities(row):
    """40K qualities named in the entry's table row or class line. A
    "Class: Melee (Primitive)" line names the weapon group a Weapon Training
    talent covers, not the Primitive quality, so Primitive counts only from
    the table row."""
    block = fold(_entry_block(row))
    row_text = fold("\n".join(_entry_chunk(row)))
    found = []
    for q in sorted(set(FORTY_K_QUALITY) | NO_ENGINE_EFFECT | FORTY_K_ONLY):
        if q == "special":
            continue
        where = row_text if q == "primitive" else block
        if re.search(r"(?<![a-z])" + re.escape(q) + r"(?![a-z])", where):
            found.append(q)
    return found


def _in_text(cell, text):
    """The cell's digits and letters appear, in order, somewhere in the
    recovered text (the row's fields and its text describe the same entry)."""
    want = re.sub(r"[^0-9a-z]", "", cell.casefold())
    have = re.sub(r"[^0-9a-z]", "", text.casefold())
    return bool(want) and want in have


def forty_k_weapon(row):
    """Parsed profile of a 40K Roleplay weapon row: dict(dice, bonus, ranged,
    range, kept). Raises Unsupported with the first gap."""
    f = row["f"]
    klass = fold(f.get("weapon_class"))
    if klass in ("vehicle", "mounted"):
        raise Unsupported("needs primitive: vehicle-mounted weapon", klass)
    if "melee" in klass and "thrown" in klass:
        raise Unsupported("needs converter: weapon with both melee and thrown profiles", klass)
    damage = clean(f.get("damage")).replace("†", "")
    m = DICE_CELL.match(damage)
    if not m:
        raise Unsupported("source: damage cell not NdM+B", damage)
    if not _in_text(damage, row["full"]):
        raise Unsupported("source: recovered text does not show the damage cell", damage)
    pen = clean(f.get("pen"))
    if not pen.isdigit():
        raise Unsupported("source: Pen cell not a number", pen)
    named = _quality_names(f.get("special"), r",\s*")
    # An OCR row can run the weight column and the next table rows into the
    # special cell ("Reliable, 1.5 N/A, Launchers, ..."): no quality name has
    # a digit, so the cell ends at the first piece that does. The entry's own
    # table row in the text is still checked for qualities below.
    digit = next((n for n, q in enumerate(named) if re.search(r"\d", q)), None)
    if digit is not None and digit > 0:
        named = named[:digit]
    kept = _check_qualities(named, FORTY_K_QUALITY)
    # The recovered text completes the row: a quality its table row or its
    # "Class:" line shows but the special cell lacks (an OCR split) applies.
    missing = [q for q in text_qualities(row) if q not in _split_joined(named, FORTY_K_QUALITY)]
    kept += _check_qualities(missing, FORTY_K_QUALITY)
    die_cap = None
    if "primitive" in kept and not primitive_ap_line(row):
        # Only War and Black Crusade: Primitive (X) caps each damage die
        # (abilities die_cap); the X is in the cell or the entry's text.
        caps = {int(n) for n in PRIMITIVE_NUMBER.findall(clean(f.get("special")) + " " + _entry_block(row))}
        if len(caps) != 1:
            raise Unsupported("source: Primitive without one printed number", clean(f.get("special")))
        die_cap = caps.pop()
        kept = [q for q in kept if q != "primitive"]
    elif "primitive" in kept and PRIMITIVE_CAP.search(clean(f.get("special")) + " " + _entry_block(row)):
        raise Unsupported("needs primitive: damage die cap (Primitive X)", clean(f.get("special")))
    side = weapon_side_rule(row)
    if side:
        raise Unsupported("needs primitive: weapon side rule in its text", side[0].casefold())
    bonus = int(m[4] or 0) * (-1 if m[3] == "-" else 1)
    if "tearing" in kept and int(m[1]) > 1 and fold(row.get("book")).startswith("dark heresy"):
        # Dark Heresy (1st edition) words Tearing "roll two dice for Damage
        # and choose the highest", which says nothing for a multi-die weapon.
        raise Unsupported("source: Tearing on a multi-die weapon (Dark Heresy wording)", damage)
    out = dict(dice=f"{int(m[1])}d{int(m[2])}", bonus=bonus, kept=kept,
               damage_type=(m[5] or "").upper() or None, pen=int(pen),
               primitive="primitive" in kept, braced=klass == "heavy",
               drop_lowest=int("tearing" in kept), **({"die_cap": die_cap} if die_cap else {}),
               **({"ignore_armour": "mundane"} if "warp weapon" in kept else {}))
    rng = clean(f.get("rng"))
    if klass == "melee" or (klass == "exotic" and rng in ("", "-")):
        out.update(ranged=False, strength_bonus=True)
        return out
    rof = clean(f.get("rof")).replace(" ", "")
    if not rof.split("/")[0] in ("S", "1"):
        raise Unsupported("needs primitive: automatic fire (degrees of success)", rof)
    clip = clean(f.get("clip"))
    reload = fold(f.get("reload"))
    if clip == "1" and reload not in ("", "free", "half"):
        raise Unsupported("needs primitive: reload taking a Full Action or more", reload)
    if METRES.match(rng):
        out.update(ranged=True, strength_bonus=False,
                   range_feet=int(FORTY_K_MAX_RANGE * float(METRES.match(rng)[1]) * FEET_PER_METRE))
        return out
    sb = SB_RANGE.match(rng)
    if sb:
        out.update(ranged=True, strength_bonus=False, range_sb_metres=int(sb[1]))
        return out
    raise Unsupported("source: range cell not metres or SBxN", rng)


WFRP_DAMAGE = re.compile(r"^(?:(SB)\s*(?:([+-])\s*(\d+))?|()(\d+))$")
WFRP_RANGE = re.compile(r"^(\d+)\s*/\s*(\d+|-)$")


def wfrp_weapon(row):
    f = row["f"]
    if f.get("crew"):
        raise Unsupported("needs primitive: crewed war machine", f["crew"])
    damage = clean(f.get("damage"))
    if fold(damage) == "n a":  # no damage roll: the weapon is only its qualities
        _check_qualities(_quality_names(f.get("qualities"), r";\s*"), WFRP_QUALITY)
    if "(" in damage:
        raise Unsupported("needs converter: damage depends on grip (one or two hands)", damage)
    m = WFRP_DAMAGE.match(damage) if damage else None
    if not m:
        raise Unsupported("source: damage cell not SB+N or N", damage)
    if not _in_text(damage, row["full"]) and not _in_text(row["name"], row["full"]):
        raise Unsupported("source: recovered text does not show the entry", damage)
    qualities = clean(f.get("qualities"))
    if " or " in qualities:
        raise Unsupported("needs converter: qualities depend on grip (one or two hands)", qualities)
    n = int(m[5]) if m[5] else int(m[3] or 0) * (-1 if m[2] == "-" else 1)
    kept = _check_qualities(_quality_names(qualities, r";\s*"), WFRP_QUALITY)
    out = dict(dice="1d10", bonus=n, kept=kept, damage_type=None, strength_bonus=bool(m[1]),
               pen=1 if "armour piercing" in kept else 0, primitive=False, braced=False,
               drop_lowest=int("impact" in kept))
    rng = clean(f.get("reach_or_range"))
    if not rng:
        out["ranged"] = False
        if not m[1]:
            raise Unsupported("source: melee damage without Strength Bonus", damage)
        return out
    r = WFRP_RANGE.match(rng)
    if not r:
        raise Unsupported("source: range cell not short/long yards", rng)
    reload = fold(f.get("reload"))
    if reload not in ("half", "free"):
        raise Unsupported("needs primitive: reload taking a Full Action or more", reload)
    longest = int(r[1]) if r[2] == "-" else int(r[2])
    out.update(ranged=True, range_feet=longest * FEET_PER_YARD)
    return out


def _profile(parsed, attack, strength_bonus):
    if type(attack) is not int or type(strength_bonus) is not int:
        raise ValueError("explicit attack total and Strength Bonus required")
    bonus = parsed["bonus"] + (strength_bonus if parsed["strength_bonus"] else 0)
    # sb_damage: the bonus holds the Strength Bonus, so a Strength change
    # moves it (abilities.characteristic_bonus_delta).
    effect = dict(op="profile", accuracy=attack, dice=parsed["dice"], bonus=bonus, multiplier=1,
                  sb_damage=bool(parsed["strength_bonus"]))
    if parsed.get("pen"):
        effect["pen"] = parsed["pen"]
    if parsed.get("primitive"):
        effect["primitive"] = True
    if parsed.get("die_cap"):
        effect["die_cap"] = parsed["die_cap"]
    if parsed.get("ignore_armour"):
        effect["ignore_armour"] = parsed["ignore_armour"]
    if parsed.get("drop_lowest"):
        effect["drop_lowest"] = parsed["drop_lowest"]
    if parsed["ranged"]:
        feet = parsed.get("range_feet")
        if feet is None:  # thrown: SB x N metres, four times for the maximum
            feet = int(FORTY_K_MAX_RANGE * parsed["range_sb_metres"] * strength_bonus * FEET_PER_METRE)
        if feet < 1:
            raise ValueError("thrown range needs a positive Strength Bonus")
        effect.update(ranged=True, max_range=feet)
    return effect


# --------------------------------------------------------------------------
# Armour
# --------------------------------------------------------------------------

ALL_LOCATIONS = {"head", "arms", "body", "legs"}
ARMOUR_SIDE_RULE = re.compile(
    r"\b(tests?|penalty|bonus|agility|movement|halved?|doubled?|ignores?|counts as|"
    r"strength|toughness|instead|except|only|warp weapon)\b", re.I)
# A table caption naming Primitive armour (Dark Heresy: The Inquisitor's
# Handbook prints its feral armour under "Feral And Feudal (Primitive) Armour"
# with no category cell).
PRIMITIVE_ARMOUR_TABLE = re.compile(r"primitive\)?\s*armour", re.I)


ONE_LOCATION_EXCEPTION = re.compile(r"^(\d+)\s*\((\d+) on (head|arms|body|legs)\)$", re.I)


def _armour(row):
    """The card's "armour" record (abilities.validate_armour) of an armour
    row: Armour Points on the locations it covers (0 elsewhere), the hit
    location table of its system, and the Primitive quality of Primitive
    armour (40K: half its points, rounded up, against non-Primitive weapons).
    """
    f = row["f"]
    ap = f.get("armour_points")
    exception = None
    if isinstance(ap, str):
        ap = clean(ap)
        exception = ONE_LOCATION_EXCEPTION.match(ap)
        if exception:
            ap = exception[1]
        if not ap.isdigit():
            raise Unsupported("needs converter: Armour Points cell not one number", ap)
        ap = int(ap)
    if type(ap) is not int:
        raise Unsupported("source: no Armour Points value", repr(ap))
    if ap < 1:
        raise Unsupported("source: Armour Points 0 (utility item)", str(ap))
    locations = clean(f.get("locations")).casefold()
    named = {x for x in re.split(r"[^a-z]+", locations) if x and x != "and"}
    if named == {"all"}:
        named = set(ALL_LOCATIONS)
    if not named or not named <= ALL_LOCATIONS:
        raise Unsupported("source: armour locations cell not head, arms, body, legs",
                          f.get("locations") or "")
    if f.get("notes") and not str(f["notes"]).startswith("AP/weight/availability recovered"):
        raise Unsupported("source: armour carries a further rule in its notes")
    if not _in_text(row["name"], row["full"]):
        raise Unsupported("source: recovered text does not show the entry")
    # Text beyond the table row (a description paragraph) may add a rule:
    # anything naming a test, modifier or exception is not plain Armour Points.
    side = ARMOUR_SIDE_RULE.search(row["full"])
    # Only the Dark Heresy, Rogue Trader and Deathwatch lines give Primitive
    # armour its half-AP rule; in Only War and Black Crusade it is ordinary
    # armour.
    caption = row["full"].lstrip().split("\n", 1)[0]
    primitive = (row["fam"] == "wh40krp_armour" and primitive_ap_line(row)
                 and (fold(f.get("category")) == "primitive armour"
                      or bool(PRIMITIVE_ARMOUR_TABLE.search(caption[:120]))))
    if side and not (primitive and _primitive_armour_text_only(row["full"])):
        raise Unsupported("needs primitive: armour side rule in its text", side[0].casefold())
    points = {loc: ap if loc in named else 0 for loc in ("head", "arms", "body", "legs")}
    if exception:
        points[exception[3].casefold()] = int(exception[2])
    record = {}
    if len(set(points.values())) == 1:
        record["points"] = ap
    else:
        record.update(points=points, table="40k" if row["fam"] == "wh40krp_armour" else "wfrp")
    if primitive:
        record["primitive"] = True
    return record


def _primitive_armour_text_only(text):
    """Every side-rule word in a Primitive armour row's text belongs to the
    Primitive armour rule itself (half protection against other weapons)."""
    rest = re.sub(r"(?is)primitive[^.]{0,200}?\b(?:half|halved?)\b[^.]*\.?", " ", text)
    return not ARMOUR_SIDE_RULE.search(rest)


def armour_dr(record):
    """What the card's "dr" counts of an armour record: the body's points."""
    points = record["points"]
    return points["body"] if isinstance(points, dict) else points


# --------------------------------------------------------------------------
# Gear, force fields and mutations: the first rule the engine lacks
# --------------------------------------------------------------------------

# Ordered: the first pattern found in a row's text names its gap.
GEAR_GAPS = (
    (r"\bfield\b.*\bprotection\b|\bprotection rating\b",
     "needs primitive: percentile hit negation (force field)"),
    (r"\barmour points?\b|\bAP\b", "needs primitive: per-location armour points"),
    (r"\b(?:damage|wounds?)\b.*\b\d+d\d+\b|\b\d+d\d+\b.*\bdamage\b",
     "needs primitive: d100 item damage effect"),
    (r"[+-]\s?\d+\s*%?\s*(?:bonus|penalty)?\s*(?:to|on)\b[^.]{0,60}\btests?\b|"
     r"\btests?\b[^.]{0,40}[+-]\s?\d+",
     "needs primitive: d100 test modifier"),
    (r"\b(?:weapon skill|ballistic skill|strength|toughness|agility|intelligence|perception|"
     r"willpower|will power|fellowship|characteristic)\b[^.]{0,40}[+-]?\d+|"
     r"[+-]\d+\s*%?\s*(?:to|on)\s+(?:his|her|their|your|the)?\s*(?:weapon skill|ballistic skill|"
     r"strength|toughness|agility|intelligence|perception|willpower|will power|fellowship)",
     "needs converter: gear characteristic or characteristic-test rule"),
    (r"\bfatigue\b", "needs primitive: Fatigue levels"),
    (r"\b(?:toxic|poison|toxin)\b", "needs primitive: toxin"),
    (r"\b(?:insanity|corruption|fear)\b", "needs primitive: Insanity, Corruption or Fear"),
    (r"\b(?:heals?|healing|wounds?)\b", "needs primitive: Wounds healing on the d100 sheet"),
    (r"\b(?:range|metres|meters)\b", "needs primitive: d100 ranged utility (range bands)"),
    (r"\b(?:talent|trait)s?\b", "needs primitive: 40K Roleplay talent or trait grant"),
)
MUTATION_GAPS = (
    (r"\bcharacteristics?\b|\b(?:weapon skill|ballistic skill|strength|toughness|agility|"
     r"intelligence|will power|willpower|fellowship)\b[^.]{0,30}%",
     "needs converter: characteristic change in a mutation"),
    (r"\b(?:attacks?|wounds?|movement|magic)\s+characteristic\b|"
     r"\b[+-]\s?\d+\s+(?:attacks?|wounds?|movement)\b",
     "needs primitive: WFRP secondary characteristic (A, W, M, Mag)"),
    (r"\b(?:natural weapons?|bite|claws?|horns?|tail)\b",
     "needs primitive: natural weapon with Strength Bonus damage"),
    (r"\b(?:fear|terror)\b", "needs primitive: Fear or Terror"),
    (r"\btests?\b", "needs primitive: d100 test modifier"),
    (r"\b(?:hover|fly|flier|flight|wings?)\b", "needs primitive: WFRP Flier or Hoverer movement"),
    (r"\b(?:insanity|corruption)\b", "needs primitive: Insanity Points or Corruption"),
    (r"\barmour\b", "needs primitive: per-location armour points"),
    (r"\b(?:spells?|casting|magic)\b", "needs primitive: WFRP casting roll"),
    (r"\bdamage\b", "needs primitive: WFRP damage effect"),
)


def _first_gap(text, table, fallback):
    for pattern, tag in table:
        if re.search(pattern, text, re.I | re.S):
            return tag
    return fallback


INERT_GAP = "no combat rule: inert item (name, weight, cost, availability)"
TEST_GAP = "needs primitive: d100 test modifier"


def gear_gap(row):
    return _first_gap(row["full"], GEAR_GAPS, INERT_GAP)


# --------------------------------------------------------------------------
# d100 test modifiers (abilities.D100_TEST): an unconditional "+N bonus to X
# Tests" on a gear row or a mutation becomes an initial "test.<x>" modifier
# on its owner, which every d100 test of that skill or characteristic reads.
# A sentence that qualifies the bonus ("made to resist gas", "at night",
# "when ...") is not read, so the row keeps its gap.
# --------------------------------------------------------------------------

# One test name ("Tech-Use", "Navigation (Land)", "Weapon Skill"), or a list
# of them ("Survival and Navigation (Land)", "Literacy, Logic, or Scholastic
# Lore"): each named test gets the bonus.
_ONE_TEST = r"(?!Skill\b|Tests?\b)[A-Z][\w'’-]*(?: (?!Skill\b|Tests?\b)\(?[A-Z][\w'’-]*\)?)*"
TEST_NAME = rf"({_ONE_TEST}(?:(?:,? (?:and|or) |, ){_ONE_TEST})*)"
# A sentence that states only the bonus: a lead with no condition, a verb of
# granting, the bonus, the tests, and the end of the sentence.
GEAR_TEST = re.compile(
    r"^(?P<lead>[^.]*?)\b(?i:gains?|grants?|granting|receives?|provides?|gives?|adds?) "
    r"(?i:him |the (?:user|wearer|character|bearer) )?(?i:a )?\+ ?(?P<value>\d+) (?i:bonus )?(?i:to|on) "
    r"(?i:all |any |his |their )?(?P<names>" + TEST_NAME[1:] + r"(?: Skill)? Tests?\.?$")
CONDITION = re.compile(r"\b(?:if|when|whenever|while|whilst|unless|as long as|after|once|for)\b", re.I)
MUT_TEST = re.compile(
    r"^(?i:you )?(?i:also )?((?i:gain|take|suffer)) (?i:an? )([+-]) ?(\d+)% ((?i:bonus|penalty)) (?i:to|on) "
    r"(?i:all |any |your )?" + TEST_NAME + r"(?: Skill)? Tests\.?$")
TEST_GAME_TERM = re.compile(
    r"\d|%|\b(?:tests?|characteristics?|talents?|skills?|wounds?|rounds?|actions?|attacks?|hits?|"
    r"damage|armour|fear|terror|insanity|corruption|spells?|magic|psychic|movement|range|ranged|metres?|"
    r"yards?|bonus|penalty|parry|dodge|weapons?|immune|ignores?|poison\w*|toxin|initiative|critical|"
    r"rolls?|re-roll|fatigue|stun\w*|blind\w*)\b", re.I)
SKILL_OF_CHARACTERISTIC = {
    "weapon skill": "ws", "ballistic skill": "bs", "strength": "s", "toughness": "t", "agility": "ag",
    "intelligence": "int", "perception": "per", "willpower": "wp", "will power": "wp", "fellowship": "fel",
}


def test_stat(name):
    """The "test.<x>" modifier stat a named test reads: a characteristic's
    key, else the skill's name casefolded with "_" for spaces and dashes."""
    words = " ".join(re.sub(r"[()]", " ", name).casefold().split())
    if words in ("weapon", "ballistic"):
        words += " skill"
    key = SKILL_OF_CHARACTERISTIC.get(words)
    if key is None:
        key = re.sub(r"[^a-z]+", "_", words).strip("_")
    return "test." + key


def test_names(names):
    """The names of a list of tests ("A, B, and C"; "A or B")."""
    return [n for n in re.split(r",? (?:and|or) |, ", names) if n]


def _description(row):
    """A gear row's description: its text after the table row cells."""
    text = clean(row["full"])
    return text.rsplit("|", 1)[-1] if "|" in text else text


def gear_tests(row):
    """[(stat, value)] of a gear row whose every sentence is an unconditional
    test bonus or carries no game term. Raises Unsupported."""
    found, rest = [], []
    for sentence in _sentences(_description(row)):
        m = GEAR_TEST.match(sentence)
        if m and not CONDITION.search(m["lead"]) and not TEST_GAME_TERM.search(m["lead"]):
            found += [(test_stat(n), int(m["value"])) for n in test_names(m["names"])]
        elif TEST_GAME_TERM.search(sentence):
            rest.append(sentence)
    if not found:
        raise Unsupported(gear_gap(row))
    if rest:
        raise Unsupported("needs converter: situational d100 test modifier or another rule in the text")
    return found


def test_rule(label, tests):
    effects = [dict(op="mod", stat=stat, value=value, until="encounter",
                    group=f"{label}: {stat}" + (f" {n}" if any(s == stat for s, _ in tests[:n]) else ""))
               for n, (stat, value) in enumerate(tests)]
    rule = dict(time="initial", effects=effects)
    _validate(rule)
    return rule


def inert_item(row):
    """The inert item record (scripts/importers/inert_items.py) of a gear row
    with no combat rule: name, source, the weight, cost, availability and
    encumbrance cells as the row gives them (40K Roleplay: weight, cost;
    WFRP: encumbrance, price), every field, and a digest pointer to the text
    in the private export. A sheet carries it in its inventory."""
    if row["fam"] not in ("wh40krp_gear", "wfrp_gear") or row_result(row) != (False, INERT_GAP):
        raise Unsupported("source: not an inert gear row")
    from . import inert_items

    return inert_items.record(row)


def forcefield_gap(row):
    return "needs primitive: percentile hit negation (Protection Rating) with overload roll"


def mutation_text(row):
    # The effect field, else the text after "Description:"; the table header
    # around it ("Fear", "Points") is not part of the mutation.
    text = str(row["f"].get("effect") or "")
    if not text:
        text = row["full"].split("Description:", 1)[-1]
    return clean(text)


def mutation_gap(row):
    return _first_gap(mutation_text(row), MUTATION_GAPS,
                      "no combat rule: descriptive or roleplaying effect")


# --------------------------------------------------------------------------
# Mutations that convert: a melee natural attack with a stated damage, and
# Armour Points on every location. A mutation is a trait on its bearer: the
# attack is an engine profile (the wielder's attack total and Strength Bonus
# come from the sheet, as for weapons), the Armour Points add to the bearer's
# DR (natural Armour Points stack with worn armour in WFRP 2e). Every sentence
# of the effect must be one of these, a repeat-gain rule that scales the
# damage, or carry no game term at all; anything else is the row's gap.
# --------------------------------------------------------------------------

MUT_ATTACK = re.compile(
    r"\byou (?:can|may) (?:use (?:it|them|your \w+) to )?(?:make attacks?|attack)"
    r"(?: with (?:it|them|this \w+|your(?: \w+){1,2}))?", re.I)
MUT_DAMAGE = re.compile(
    r"\bdeals? (?:an? )?(?:SB(?: ?([+-]) ?(\d+))? Damage(?: hit)?|Damage (\d+) hit)", re.I)
MUT_ARMOUR = re.compile(
    r"\b(?:gain|gaining|granting) \+?(\d+) Armour Points? (?:to|in|on) all locations", re.I)
MUT_REPEAT = re.compile(
    r"^each (?:time you gain|addition(?:al)? gain of) this (?:mutation|gift),? "
    r"(?:the [\w'’]+ )?(?:damage increases by|increases the damage by) \+(\d+)\.?$", re.I)
# A sentence left with any of these (or a digit) after the spans above are
# removed carries a rule this converter does not read.
GAME_TERM = re.compile(
    r"\d|%|\b(?:tests?|characteristics?|talents?|skills?|wounds?|rounds?|actions?|attacks?|"
    r"hits?|damage|armour|fear|terror|insanity|corruption|spells?|magic|movement|yards?|"
    r"squares?|(?-i:Quality|Qualities)|bonus|penalty|parry|dodge|weapons?|immune|ignores?|"
    r"retinue|poison\w*|toxin|steeds?|familiars?|initiative|critical|location|rolls?|tables?|"
    r"minions?|warhounds?|hounds|spawn|slain|dies?|death|NPC)\b", re.I)
MUT_DAMAGE_LEAD = re.compile(
    r"\b(?:on )?(?:a|an|each) (?:successful )?(?:hit|attack),?(?: you)?(?=\s|$)", re.I)
# A natural ranged attack: the bearer spits or hurls something at an
# opponent within a stated number of yards, resolved with Ballistic Skill.
# The range is that maximum in feet (1 yd = 3 ft, as for weapons); a full
# action takes the whole turn (WFRP 2e's two half actions), the rule's
# full_round.
MUT_RANGED = re.compile(
    r"\b(?:as an? (full|half) action, )?you (?:can|may) (?:spit|hurl|throw|spray) [^.]*?"
    r"\bat an opponent up to (\d+) yards(?: \(\d+ squares?\))? away", re.I)
MUT_BALLISTIC = re.compile(r"\buse Ballistic Skill to resolve the attack", re.I)
# A rolled wait between uses (NdM rounds): the rolled lock of the engine's
# recharge ({"rounds": dice}, abilities.validate_recharge, ported from
# PRC8's breath weapon lock, vendor/prc8/nwn/nwnprc/trunk/include/
# prc_inc_breath.nss:233-243), rolled on use and lifted that many of the
# bearer's turns later.
MUT_WAIT = re.compile(
    r"\b(?:you )?must wait (\d+d\d+) rounds (?:between uses|before you can [^.]*)", re.I)
MUT_REFERENCE = re.compile(r"\b(?i:gain) the ([A-Z][\w'-]*(?: [A-Z][\w'-]*)*) mutation\b")
MUT_QUALITY = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)?) Quality\b")
# The gap of the sentences the converter does not read, first match first.
MUT_RESIDUE_GAPS = (
    (r"\bignores? (?:all )?Armour Points|\bregardless of (?:armour|toughness)|"
     r"\bbypass(?:es)? armour",
     "needs primitive: damage that ignores Armour Points"),
    (r"\b(?:once every|wait) \d+d\d+ rounds|\b\d+d\d+ rounds before",
     "needs primitive: attack recharge after a random number of rounds"),
    (r"\b(?:second|third) time you gain|\beach time you gain[^.]*\b(?:damage|SB)\b",
     "needs converter: repeat-gain table for a natural attack"),
    (r"\branged attacks?\b|\bBallistic Skill\b[^.]*\battack",
     "needs converter: natural ranged attack"),
    MUTATION_GAPS[1],
    (MUTATION_GAPS[2][0], "needs converter: natural weapon or limb rule beyond a plain attack"),
    (r"\b(?:halve|halves|halved|double|doubles|average|divide)\b[^.]*\bcharacteristics?\b|"
     r"\bcharacteristics?\b[^.]*\b(?:falls?|drops?|reduced) to\b|"
     r"\bcharacteristics?\b[^.]*\bequal to\b|\bequal to\b[^.]*\bcharacteristics?\b",
     "needs converter: characteristic halved, averaged or set to a value"),
) + MUTATION_GAPS[3:] + (
    (r"\binitiative\b", "needs primitive: WFRP initiative modifier"),
    (r"\bcritical\b", "needs primitive: WFRP critical value modifier"),
    (r"\b(?:head|body|arm|leg) hits?\b|\bhits?\b[^.]*\b(?:head|body)\b|\blocation\b",
     "needs primitive: hit locations"),
    (r"\bSkill\b", "needs primitive: WFRP skill grant"),
    (r"\broll\b|\b\d+-\d+\b", "needs converter: random roll table in the effect"),
    (r"\bsee (?:page|chapter|table|WFRP)\b|\bpage \d+",
     "source: rule given in another chapter or book"),
    (r"\b(?:steeds?|familiars?|weapons?|retinue|duplicates?|minions?|warhounds?|hounds|spawn|"
     r"slain|dies?|death|NPC)\b",
     "needs primitive: granted companion, steed, item or death effect"),
    (MUTATION_GAPS[0][0], "needs converter: characteristic change not a stated amount"),
)
MUT_EARLY_GAPS = (
    (r"\b(?:Frightening|Terrifying|Unsettling) Talent\b", "needs primitive: Fear or Terror"),
    (r"\bTalents?\b", "needs primitive: WFRP talent grant"),
)
# "Gain the Natural Weapons Talent": the bearer "count[s] as being armed with
# a hand weapon" (vendor/wfrp2e-foundry/packs/talents.db:108), whose damage
# is SB with no qualities (weapons.db:18, "Hand Weapon (Sword, etc)").
MUT_NATURAL = re.compile(r"\b(?:you )?(?:also )?gains? the Natural Weapons Talent\b", re.I)
NATURAL_WEAPON = dict(strength_bonus=True, bonus=0)

# Characteristic changes. The main profile's eight characteristics
# (abilities.CHARACTERISTICS); A, W, M and Mag (the secondary profile) are
# not among them and stay gaps.
CHARACTERISTIC_NAMES = {
    "weapon skill": "ws", "ballistic skill": "bs", "strength": "s", "toughness": "t",
    "agility": "ag", "intelligence": "int", "will power": "wp", "willpower": "wp",
    "fellowship": "fel",
}
_CHAR = r"(?:weapon skill|ballistic skill|strength|toughness|agility|intelligence|will ?power|fellowship)"
# " each" spreads the change over the names; "each time you gain" is a
# repeat-gain rule (MUT_CHAR_REPEAT).
_EACH = r"(?: each\b(?! time))?"
_CHARS = rf"({_CHAR}(?:(?:,? and |, ){_CHAR})*) Characteristics?{_EACH}"
_AMOUNT = rf"([+-]?) ?(?:(\d+)d(10)|(\d+)) ?%{_EACH}"
_CHANGE = r"(reduc(?:e|es|ing)|increas(?:e|es|ing))"
MUT_CHAR_DIRECT = re.compile(rf"\b{_CHANGE} your {_CHARS} by {_AMOUNT}", re.I)
MUT_CHAR_ALL = re.compile(
    rf"\b{_CHANGE} all (?:the )?Characteristics on your Main Profile by {_AMOUNT}", re.I)
MUT_CHAR_GAIN = re.compile(rf"\b(gains?|lose|loses) {_AMOUNT} (?:to|from) your {_CHARS}", re.I)
MUT_CHAR_AND = re.compile(rf",? and your {_CHARS} by {_AMOUNT}", re.I)
MUT_CHAR_REPEAT = re.compile(r"\b(?:each time|whenever) you gain this (?:mutation|gift|ability)\b,?", re.I)


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


# Tome of Corruption p.26, Mutations and Fear: "A Mutant with 1 Fear Point
# gains the Menacing Talent. A Mutant with 2 Fear Points gains the Unsettling
# Talent. A Mutant with 5 or more Fear Points gains the Frightening Talent.
# And finally, a Mutant with 10 or more Fear Points gains the Terrifying
# Talent." Points are cumulative and each talent takes the place of the one
# below. The talents (vendor/wfrp2e-foundry/packs/talents.db): Menacing, "+10%
# bonus on Intimidate and Torture Skill Tests"; Unsettling, "Enemies must make
# a successful Will Power Test on seeing you or suffer a -10% penalty to their
# Weapon Skill and Ballistic Skill. They may test to overcome the effects this
# talent each round until they either make it or are out of sight of you"
# (abilities RETEST; -10 WS and BS is also -2 attack and -1 Parry by the 40K
# idiom table, codex_wh40krp_lib/idioms.py D20_PER_10 and DEFENSE_PER_10).
# Frightening and Terrifying "cause Fear" and "cause terror", whose test is in
# the WFRP 2e core rulebook, not in the export.
FEAR_LABEL = re.compile(r"^Fear points (\d+): ")
MENACING = "Fear points 1: Menacing"
FEAR_GAP = ("needs primitive: Fear and Terror tests (Frightening and Terrifying; "
            "the WFRP 2e core rule is not in the export)")


def _unsettling_penalty():
    return [dict(op="mod", target="other", stat=stat, value=value, until="encounter",
                 group="unsettling." + stat.replace("char.", ""))
            for stat, value in (("char.ws", -10), ("char.bs", -10), ("accuracy", -2),
                                ("defense", -1))]


def fear_talent(total):
    """(label, rule) of the talent a total of Fear points grants. Raises
    Unsupported at 5 or more (Frightening, Terrifying)."""
    if total >= 5:
        raise Unsupported(FEAR_GAP, str(total))
    if total == 1:
        return MENACING, dict(time="initial", effects=[
            dict(op="mod", stat="test." + k, value=10, until="encounter", group="menacing." + k)
            for k in ("intimidate", "torture")])
    return f"Fear points {total}: Unsettling", dict(time="start", when="first_turn", effects=[dict(
        op="test", target="other", stat="wp", kind="unsettling", retest=True,
        fail=_unsettling_penalty())])


def fear_points(row):
    """The mutation's Fear points (Tome of Corruption): 0 when the row has no
    Fear cell (a god's Gift), else the cell's single number; raises
    Unsupported for a range or a word."""
    cell = row["f"].get("fear")
    if cell is None:
        return 0
    cell = clean(cell)
    if not cell.isdigit():
        raise Unsupported("source: Fear points cell not a single number", cell)
    return int(cell)


def _amount(verb, sign, count, faces, flat):
    """(least, most) signed change of one clause: NdM% rolls N..N*M, a flat
    N% is N; the verb gives the sign and a stated sign must agree."""
    negative = verb.casefold().startswith(("reduc", "los"))
    if sign and (sign == "-") != negative:
        raise Unsupported("source: characteristic change sign contradicts its verb", verb)
    least, most = (int(count), int(count) * int(faces)) if count else (int(flat), int(flat))
    return (-most, -least) if negative else (least, most)


def _characteristic_clauses(sentence):
    """(changes, rest): the characteristic changes stated in one sentence,
    as dicts(k, least, most, repeat), and the sentence without them."""
    found, spans = [], []

    def add(names, verb, amount, span):
        least, most = _amount(verb, *amount)
        for name in re.split(r",? and |, ", names):
            found.append(dict(k=CHARACTERISTIC_NAMES[" ".join(name.casefold().split())],
                              least=least, most=most))
        spans.append(span)

    for m in MUT_CHAR_DIRECT.finditer(sentence):
        add(m[2], m[1], m.groups()[2:6], m.span())
        end = m.end()
        while (more := MUT_CHAR_AND.match(sentence, end)):
            add(more[1], m[1], more.groups()[1:5], more.span())
            end = more.end()
    for m in MUT_CHAR_ALL.finditer(sentence):
        least, most = _amount(m[1], *m.groups()[1:5])
        found += [dict(k=k, least=least, most=most) for k in CHARACTERISTICS]
        spans.append(m.span())
    for m in MUT_CHAR_GAIN.finditer(sentence):
        add(m[6], m[1], m.groups()[1:5], m.span())
    rest = sentence
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    if found:
        repeat = bool(MUT_CHAR_REPEAT.search(rest))
        rest = MUT_CHAR_REPEAT.sub(" ", rest)
        for change in found:
            change["repeat"] = repeat
    return found, rest


CHARACTERISTICS = ("ws", "bs", "s", "t", "ag", "int", "wp", "fel")  # abilities.CHARACTERISTICS


def parse_mutation(row, _seen=()):
    """dict(dr, attack, characteristics) of a convertible mutation, where
    attack is None or dict(strength_bonus, bonus, per_gain) and
    characteristics a list of dict(k, least, most, repeat). Raises
    Unsupported."""
    text = mutation_text(row)
    ref = MUT_REFERENCE.search(text)
    if ref:
        # "Gain the Horns mutation": the Gift is that mutation's rule.
        target = fold(ref[1])
        if target in _seen:
            raise Unsupported("source: mutation refers to itself", ref[1])
        others = [r for (fam, _, name), group in (recovered() or {}).items()
                  if fam == "wfrp_mutation" and name == target for r in group
                  if r["f"].get("fear") is not None]
        if not others:
            raise Unsupported("source: granted mutation not in the export", ref[1])
        return parse_mutation(others[0], _seen + (fold(row["name"]),))
    natural = bool(MUT_NATURAL.search(text))
    text = MUT_NATURAL.sub(" ", text)
    for pattern, tag in MUT_EARLY_GAPS:
        if re.search(pattern, text):
            raise Unsupported(tag)
    dr, attack, damage, per_gain, residue, changes = 0, False, None, 0, [], []
    ranged, full_round, recharge, ballistic = None, False, None, False
    fear = fear_points(row)
    if fear >= 5:
        raise Unsupported(FEAR_GAP, str(fear))
    for sentence in _sentences(text):
        repeat = MUT_REPEAT.match(sentence)
        if repeat:
            per_gain = int(repeat[1])
            continue
        found, rest = _characteristic_clauses(sentence)
        changes += found
        for m in MUT_ARMOUR.finditer(sentence):
            dr += int(m[1])
        rest = MUT_ARMOUR.sub(" ", rest)
        if MUT_ATTACK.search(rest):
            attack = True
            rest = MUT_ATTACK.sub(" ", rest)
        m = MUT_RANGED.search(rest)
        if m:
            if ranged is not None:
                raise Unsupported("needs converter: mutation states two ranged attacks")
            attack, ranged = True, int(m[2]) * FEET_PER_YARD
            full_round = (m[1] or "").casefold() == "full"
            rest = MUT_RANGED.sub(" ", rest)
        if MUT_BALLISTIC.search(rest):
            ballistic = True
            rest = MUT_BALLISTIC.sub(" ", rest)
        m = MUT_WAIT.search(rest)
        if m:
            recharge = m[1]
            rest = MUT_WAIT.sub(" ", rest)
        m = MUT_DAMAGE.search(rest)
        if m:
            if damage is not None:
                raise Unsupported("needs converter: mutation states two damage values")
            if m[3]:
                damage = dict(strength_bonus=False, bonus=int(m[3]))
            else:
                damage = dict(strength_bonus=True, bonus=int(m[2] or 0) * (-1 if m[1] == "-" else 1))
            rest = MUT_DAMAGE_LEAD.sub(" ", MUT_DAMAGE.sub(" ", rest))
        if GAME_TERM.search(rest):
            residue.append(rest)
    if residue:
        joined = " ".join(residue)
        for quality in map(fold, MUT_QUALITY.findall(joined)):
            if quality in WFRP_QUALITY:
                raise Unsupported(WFRP_QUALITY[quality], quality)
        raise Unsupported(_first_gap(joined, MUT_RESIDUE_GAPS,
                                     "needs converter: mutation rule sentence not read"))
    if ballistic and ranged is None:
        raise Unsupported("needs converter: natural ranged attack")
    if recharge and damage is None:
        raise Unsupported("needs converter: attack recharge without a stated attack")
    if natural:
        if damage is not None:
            raise Unsupported("needs converter: Natural Weapons talent with a stated damage")
        attack, damage = True, dict(NATURAL_WEAPON)
    if attack and damage is None:
        raise Unsupported("source: natural attack without a stated damage")
    if damage is not None and not attack:
        raise Unsupported("needs converter: damage stated without a natural attack")
    if per_gain and damage is None:
        raise Unsupported("needs converter: repeat-gain rule without an attack")
    if not dr and damage is None and not changes and not fear:
        raise Unsupported("no combat rule: descriptive or roleplaying effect")
    if damage is not None:
        damage["per_gain"] = per_gain
        if ranged is not None:
            if damage["strength_bonus"]:
                # Ranged weapons add no Strength Bonus (module docstring).
                raise Unsupported(
                    "needs converter: natural ranged attack with Strength Bonus damage")
            damage["range_feet"] = ranged
        if full_round:
            damage["full_round"] = True
        if recharge:
            damage["recharge"] = recharge
    return dict(dr=dr, attack=damage, characteristics=changes, fear=fear)


def mutation_parsed(row):
    """parse_mutation's result, or the row's hand translation of it."""
    entry = hand_entry(row)
    if entry is None:
        return parse_mutation(row)
    if "mutation" not in entry:
        raise Unsupported(entry.get("gap") or "source: hand entry is not a mutation")
    parsed = json.loads(json.dumps(entry["mutation"]))
    parsed.setdefault("attack", None)
    # The Fear cell is the row's own, read as for an unhanded row.
    parsed["fear"] = fear_points(row)
    if parsed["fear"] >= 5:
        raise Unsupported(FEAR_GAP, str(parsed["fear"]))
    if parsed["attack"] is not None:
        parsed["attack"].setdefault("per_gain", 0)
    return parsed


def characteristic_ranges(parsed, gains=1):
    """{k: (least, most)} signed total change per characteristic: clauses on
    one characteristic add, and a clause with a repeat-gain rule is rolled
    again for every gain."""
    ranges = {}
    for c in parsed["characteristics"]:
        times = gains if c["repeat"] else 1
        least, most = ranges.get(c["k"], (0, 0))
        ranges[c["k"]] = (least + c["least"] * times, most + c["most"] * times)
    return ranges


def _mutation(row, attack, strength_bonus, gains, rolls):
    """(card fragment, receipt) of one mutation. The fragment's ``dr`` adds
    to the bearer's DR; its ``abilities`` hold the natural attack and, as an
    initial rule, the characteristic changes. ``rolls`` is {k: signed total}
    for each characteristic the mutation changes by a roll (the source rolls
    once when it is gained); a fixed change needs none."""
    parsed = mutation_parsed(row)
    if type(gains) is not int or gains < 1:
        raise ValueError("gains must be a positive integer")
    if gains > 1 and not (parsed["attack"] and parsed["attack"]["per_gain"]) and not any(
            c["repeat"] for c in parsed["characteristics"]):
        raise ValueError("this mutation states no rule for repeat gains")
    ranges = characteristic_ranges(parsed, gains)
    rolls = dict(rolls or {})
    if set(rolls) - set(ranges):
        raise ValueError("rolls for characteristics the mutation does not change: "
                         + ", ".join(sorted(set(rolls) - set(ranges))))
    fragment, omitted, applied = {}, [], {}
    for k, (least, most) in ranges.items():
        value = rolls.get(k, least if least == most else None)
        if type(value) is not int or not least <= value <= most:
            raise ValueError(f"roll for {k} must be a whole number from {least} to {most}")
        applied[k] = value
    if parsed["dr"]:
        fragment["dr"] = parsed["dr"]
    if parsed.get("fear"):
        # Gaining the mutation again adds no further Fear points: the source
        # states none for a repeat gain.
        fragment["fear_points"] = parsed["fear"]
        _validate(fear_talent(parsed["fear"])[1])
        omitted.append("the Fear points talent tests the bearer's one opponent (the source: every "
                       "enemy that sees the Mutant), from the bearer's first turn")
    if parsed["attack"]:
        a = parsed["attack"]
        weapon = dict(dice="1d10", bonus=a["bonus"] + a["per_gain"] * (gains - 1),
                      ranged="range_feet" in a, strength_bonus=a["strength_bonus"])
        if "range_feet" in a:
            weapon["range_feet"] = a["range_feet"]
        rule = dict(time="main", effects=[_profile(weapon, attack, strength_bonus)])
        if a.get("full_round"):
            rule["full_round"] = True
        if a.get("recharge"):
            rule["recharge"] = dict(rounds=a["recharge"])
        _validate(rule)
        fragment["abilities"] = {row["name"]: rule}
        omitted += ["d100 attack test and hit location", "Ulric's Fury (the engine's Fury applies)"]
        if "range_feet" in a:
            omitted.append("range-band test modifiers")
        if parsed["attack"] == dict(NATURAL_WEAPON, per_gain=0):
            omitted.append("natural weapons cannot parry or be disarmed (Natural Weapons talent)")
    if applied:
        effects = [dict(op="mod", stat="char." + k, value=v, group=f"{row['name']}: {k}",
                        until="encounter") for k, v in applied.items() if v]
        if effects:
            rule = dict(time="initial", effects=effects)
            _validate(rule)
            fragment.setdefault("abilities", {})[row["name"] + " (characteristics)"] = rule
        if set(applied) - {"s", "t"}:
            omitted.append("d100 tests against the changed characteristics")
    if parsed.get("tests"):
        # A hand translation's unconditional d100 test modifiers ("tests":
        # [["test.<kind>", N], ...]), as for gear (test_rule).
        rule = dict(time="initial", effects=[
            dict(op="mod", stat=stat, value=value, until="encounter", group=f"{row['name']}: {stat}")
            for stat, value in parsed["tests"]])
        _validate(rule)
        fragment.setdefault("abilities", {})[row["name"] + " (tests)"] = rule
    entry = hand_entry(row)
    if entry is not None:
        omitted += entry.get("omitted", [])
    return fragment, receipt(row, kind="mutation", gains=gains, omitted=omitted,
                             characteristics=applied, fear_points=parsed.get("fear", 0))


def apply_fragment(sheet, fragment):
    """Add a mutation's card fragment to a sheet: DR adds, abilities merge,
    and Fear points add to the sheet's total, whose one talent (fear_talent)
    replaces the one the total held before."""
    if "dr" in fragment:
        sheet["dr"] = sheet.get("dr", 0) + fragment["dr"]
    if fragment.get("fear_points"):
        abilities = sheet.setdefault("abilities", {})
        held = [k for k in abilities if FEAR_LABEL.match(k)]
        total = fragment["fear_points"] + sum(int(FEAR_LABEL.match(k)[1]) for k in held)
        label, rule = fear_talent(total)
        for k in held:
            del abilities[k]
            if k in sheet.get("policy", []):
                sheet["policy"].remove(k)
        abilities[label] = rule
    for label, rule in fragment.get("abilities", {}).items():
        abilities = sheet.setdefault("abilities", {})
        if label in abilities:
            raise ValueError("ability already on the sheet: " + label)
        abilities[label] = rule
    return sheet


# --------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------


def kind(row):
    """'attack', 'armour', 'mutation' or 'other' for a recovered row."""
    family = row["fam"]
    if family == "wh40krp_weapon":
        return "attack"
    if family == "wh40krp_armour":
        return "armour"
    if family == "wfrp_gear":
        category = fold(row["f"].get("category"))
        return {"weapon": "attack", "armour": "armour"}.get(category, "other")
    if family == "wfrp_mutation":
        return "mutation"
    return "other"


def parse_weapon(row):
    return forty_k_weapon(row) if row["fam"] == "wh40krp_weapon" else wfrp_weapon(row)


def receipt(row, **extra):
    return dict(family=row["fam"], book=row.get("book"), page=row.get("page"),
                name=row["name"], text_source="recovered", sha256=digest(row["full"]), **extra)


def compile_row(row, *, attack=None, strength_bonus=None, gains=1, rolls=None):
    """(rule or card fragment, receipt) for one recovered row. Weapons need
    the wielder's attack total and Strength Bonus; armour returns
    ``{"dr": AP}``, the card field it sets; a mutation returns a fragment for
    apply_fragment (its natural attack needs the bearer's attack total and
    Strength Bonus, ``gains`` is how many times it was gained, ``rolls`` the
    rolled characteristic changes). Raises Unsupported."""
    k = kind(row)
    entry = hand_entry(row)
    if entry is not None:
        if "gap" in entry:
            raise Unsupported(entry["gap"])
        if ("mutation" in entry) != (k == "mutation") or ("armour" in entry and k != "armour"):
            raise ValueError("hand entry kind does not fit the row: " + row["name"])
    if k == "mutation":
        return _mutation(row, attack, strength_bonus, gains, rolls)
    if entry is not None and "tests" in entry:
        tests = [(stat, value) for stat, value in entry["tests"]]
        return {row["name"]: test_rule(row["name"], tests)}, receipt(
            row, kind="test modifier", tests=dict(tests), hand=True,
            omitted=["the modifier applies while the item is used"] + entry.get("omitted", []))
    if k == "attack" or (entry is not None and "weapon" in entry):
        parsed = _hand_weapon(entry) if entry is not None else parse_weapon(row)
        effect = _profile(parsed, attack, strength_bonus)
        parry, to_hit = parry_points(row["fam"], parsed["kept"])
        effect["accuracy"] += to_hit
        effects = [effect]
        if parry:
            # The wielder parries with the weapon it fights with: the
            # modifier holds from its first use to the end of the fight.
            effects.insert(0, dict(op="mod", stat="defense", value=parry, until="encounter",
                                   group="wh." + fold(row["name"]).replace(" ", "-") + ".parry"))
        rule = dict(time="main", effects=effects)
        if parsed.get("braced"):
            # Heavy weapons fire braced: bracing is a Half Action and "once
            # braced the firer cannot move" (Dark Heresy core, Bracing), so
            # the turn it fires is a full round without movement. Unbraced
            # fire (-30) is not offered.
            rule["full_round"] = True
        _validate(rule)
        omitted = ["d100 attack test", "Righteous Fury (the engine's Fury applies)"]
        if parry or to_hit:
            omitted.append("the Parry modifier starts when the weapon is first used "
                           "(10% = 1 point; a remainder under 10% is dropped)")
        if parsed.get("braced"):
            omitted.append("unbraced fire at -30 (the profile always braces)")
        if parsed["ranged"]:
            omitted.append("range-band test modifiers")
            if row["fam"] == "wh40krp_weapon":
                omitted.append("semi- and full-auto modes, clip and reload")
        extra = dict(hand=True, of=entry["of"]) if entry is not None and "of" in entry else {}
        if entry is not None:
            omitted += entry.get("omitted", [])
        return rule, receipt(row, kind="attack", damage_type=parsed["damage_type"],
                             no_engine_effect=[q for q in parsed["kept"] if q not in APPLIED
                                               and q not in PARRY_QUALITY.get(row["fam"], {})],
                             omitted=omitted, **extra)
    if k == "armour":
        if entry is not None and "armour" in entry:
            record = dict(entry["armour"])
            card = dict(dr=armour_dr(record), armour=record)
            sys.path.insert(0, str(ROOT / "scripts"))
            from abilities import validate_armour

            validate_armour(card)
            return card, receipt(row, kind="armour", hand=True, omitted=entry.get("omitted", []))
        record = _armour(row)
        return dict(dr=armour_dr(record), armour=record), receipt(row, kind="armour")
    if row["fam"] == "wh40krp_forcefield":
        raise Unsupported(forcefield_gap(row))
    if gear_gap(row) == TEST_GAP:
        tests = gear_tests(row)
        return {row["name"]: test_rule(row["name"], tests)}, receipt(
            row, kind="test modifier", tests=dict(tests),
            omitted=["the bonus applies while the item is carried and used"])
    raise Unsupported(gear_gap(row))


def _validate(rule):
    sys.path.insert(0, str(ROOT / "scripts"))
    from abilities import validate_effect, validate_recharge

    for effect in rule["effects"]:
        validate_effect(effect, {})
    if "recharge" in rule:
        validate_recharge(rule)


SAMPLE = dict(attack=5, strength_bonus=3)


def row_result(row):
    """(converted, gap) for one recovered row."""
    try:
        entry = hand_entry(row)
        weapon = entry is not None and "weapon" in entry
        sample = SAMPLE if kind(row) in ("attack", "mutation") or weapon else {}
        if kind(row) == "mutation":
            # The least roll of each characteristic change is a legal sheet.
            rolls = {k: least for k, (least, _) in characteristic_ranges(mutation_parsed(row)).items()}
            sample = dict(sample, rolls=rolls)
        compile_row(row, **sample)
        return True, None
    except Unsupported as exc:
        return False, exc.tag


@lru_cache(maxsize=None)
def _status(family, book, name):
    index = recovered()
    if not index:
        return False, None
    rows = index.get((family, fold(book), fold(name)))
    if not rows:
        return False, None
    results = [row_result(r) for r in rows]
    if all(ok for ok, _ in results):
        return True, None
    return False, next(gap for ok, gap in results if not ok)


def codex_converted(edition, family, book, name):
    if FAMILIES.get(family) != edition:
        return False
    return _status(family, book, name)[0]


def codex_gap(edition, family, book, name):
    if FAMILIES.get(family) != edition:
        return None
    return _status(family, book, name)[1]


def rows():
    """Every recovered row of the six families, in export order."""
    index = recovered() or {}
    return [r for group in index.values() for r in group]


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def report():
    counts = defaultdict(Counter)
    gaps = Counter()
    examples = defaultdict(list)
    for row in rows():
        ok, gap = row_result(row)
        counts[row["fam"]]["converted" if ok else "gap"] += 1
        if gap:
            gaps[gap] += 1
            if len(examples[gap]) < 3:
                examples[gap].append(row["name"])
    return counts, gaps, examples


def markdown():
    counts, gaps, examples = report()
    lines = ["| Family | Recovered rows | Converted | Gap |", "|---|---:|---:|---:|"]
    for family in sorted(counts):
        c = counts[family]
        lines.append(f"| {family} | {c['converted'] + c['gap']} | {c['converted']} | {c['gap']} |")
    lines += ["", "| Rank | Gap | Rows | Examples |", "|---:|---|---:|---|"]
    ranked = sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))
    for rank, (tag, n) in enumerate(ranked, 1):
        lines.append(f"| {rank} | {tag} | {n} | {'; '.join(examples[tag])} |")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args(argv)
    if not available():
        print(f"no recovered rows: private export missing or pre-recovery at {export_path()}")
        return 1
    if args.markdown:
        print(markdown())
        return 0
    counts, gaps, _ = report()
    print(json.dumps(dict(counts={f: dict(c) for f, c in sorted(counts.items())},
                          gaps=dict(gaps.most_common())), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
