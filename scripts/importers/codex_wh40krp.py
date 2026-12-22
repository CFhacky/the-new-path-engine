"""Codex converter for the 40K Roleplay families (Dark Heresy, Rogue Trader,
Deathwatch, Black Crusade, Only War).

Four Codex families become executable here:

* ``wh40krp_adversary``: stat blocks. A deterministic reader
  (codex_wh40krp_lib/statblock.py) takes characteristics, Wounds, Movement,
  body armour, Unnatural Toughness/Agility, Dodge/Parry and every weapon
  profile from the block, and the idiom table (codex_wh40krp_lib/idioms.py,
  a labelled fixture awaiting owner ruling) turns them into a fight card.
  The parsed numbers (no text) are committed in data/codex_wh40krp/
  adversaries.json with the sha256 of each row's full text; fight.py runs
  them as ``<slug>-40k``. An FFG block the Codex has no row for is read from
  the owner's PDF of the book the same way (read_book_blocks: the text stays
  private, the parsed numbers are in data/codex_wh40krp/book_blocks.json).
* 40K tabletop unit names (the Codex ``wh40k_wargame`` rows): a codex profile
  is not a conversion source, so a tabletop name fights as the FFG stat block
  of the same unit (codex_wh40krp_lib/tabletop.py). ``python fight.py "Ork"
  hobgoblin`` runs ork-boy-40k; a unit no FFG book states stops with where
  it was looked for.
* 40K vehicles (codex_wh40krp_lib/vehicles.py): the FFG vehicle and walker
  profiles (Rites of Battle ch. IV, First Founding, The Soul Reaver) read
  from the owner's PDFs (read_vehicle_pages: page text private, the parsed
  numbers with page and sha256 in data/codex_wh40krp/vehicles.json), crewed
  by the Space Marine with the front Armour as DR (owner ruling 2026-12-18).
  ``python fight.py "Land Raider" hobgoblin`` runs land-raider-40k.
* ``wh40krp_weapon``: armoury rows read from the tracked
  reference/wh40krp_weapon_index.json table cells (damage, Pen, range, RoF,
  qualities). A weapon compiles to an attack profile for a wielder whose WS or
  BS the sheet supplies.
* ``wh40krp_talent`` and ``wh40krp_psychic``: prose. Each entry was
  translated by hand into the scripts/abilities.py vocabulary and committed in
  data/codex_wh40krp/rules.json as ``{"<family>|<book>|<name>": {"sha256",
  "rule", "params"}}`` (or ``"gap"`` naming the missing primitive). When the
  private export is given, the sha256 is checked against the row's full text.

A row is converted only when its rule validates in scripts/abilities.py.

Usage:
    python scripts/importers/codex_wh40krp.py                 # counts and gaps
    python scripts/importers/codex_wh40krp.py --build EXPORT  # refresh adversaries.json
    python scripts/importers/codex_wh40krp.py --check EXPORT  # verify receipts
    python scripts/importers/codex_wh40krp.py --books         # read the book-only blocks
                                                              # from the owner's PDFs
    python scripts/importers/codex_wh40krp.py --vehicles      # check the vehicle profiles
                                                              # against the owner's PDFs
"""

import argparse
import ast
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

if __package__:
    from . import _source_repair
    from .codex_wh40krp_lib import hand, idioms, statblock, tabletop, translate, vehicles
else:  # pragma: no cover - script use
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _source_repair
    from codex_wh40krp_lib import hand, idioms, statblock, tabletop, translate, vehicles

NAME = "codex_wh40krp"
EDITION = "wh40k roleplay"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "codex_wh40krp"
ADVERSARIES = DATA / "adversaries.json"
BOOK_BLOCKS = DATA / "book_blocks.json"
VEHICLE_DATA = DATA / "vehicles.json"
# The private store (_source_repair) of the vehicle pages' text.
VEHICLE_PAGES = NAME + "_vehicles"
# The private store (_source_repair) of the book-only blocks' text.
BOOKS = NAME + "_books"
RULES = DATA / "rules.json"
WEAPON_INDEX = ROOT / "reference" / "wh40krp_weapon_index.json"
FAMILIES = ("wh40krp_adversary", "wh40krp_weapon", "wh40krp_talent", "wh40krp_psychic")
FIXTURE_LABEL = ("40K Roleplay by the translator tables (characteristics -> 3.5 scores, "
                 "HP 5 x Wounds, WS and BS -> attack total, AC 10 + Dex, saves HD // 3 + "
                 "Con/Dex/Wis); not in the tables: damage x2, DR = body AP + TB")


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag


def _scripts(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib
    return importlib.import_module(name)


def fold(text):
    """Identity of a book or name: case-folded alphanumerics only (the export
    and the registry disagree on dashes and apostrophes)."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def row_key(family, book, name):
    return f"{family}|{fold(book)}|{fold(name)}"


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).casefold()).strip("-")


# ---------------------------------------------------------------------------
# Weapons (armoury table cells, tracked)
# ---------------------------------------------------------------------------

# Qualities whose rule concerns only something the engine never models
# (aiming, jamming on 100, Ogryn wielders): leaving them out changes nothing
# in a fight.
NO_ENGINE_EFFECT = {"reliable", "inaccurate", "innacurate", "accurate", "ogryn proof"}
# Qualities a profile carries (abilities.py "primitive": the target's Armour
# Points doubled unless its armour is Primitive too).
APPLIED_QUALITIES = {"primitive", "warp weapon"}
# Qualities a stat-block weapon carries into its card (creature_card,
# weapon_terms): Tearing as dropped dice, Twin-linked and Storm as extra hits
# (abilities EXTRA_HITS), Unwieldy as a weapon the creature cannot parry with.
CARD_QUALITIES = {"tearing", "twin linked", "storm", "unwieldy", "toxic", "power field"}
# DEATHWATCH core p. 142, Blast (X): "anyone within the weapon's blast radius
# in metres ... is also hit". In a one-on-one fight the one foe is the only
# creature in the blast: the hit is an ordinary hit, said on the card.
DUEL_QUALITIES = {"blast": "Blast: in a one-on-one fight only the target stands in the blast, so "
                           "a hit is one ordinary hit"}
# DEATHWATCH core p. 148: "Astartes melta weapons deal an extra 1d10 Damage to
# targets at Short Range or closer" (Short Range: half the weapon's range).
# Claws, teeth, talons and the like: Natural Weapons, which a Power Field
# parry cannot destroy (DEATHWATCH core p. 145).
NATURAL_WEAPON = re.compile(r"\b(?:claws?|talons?|teeth|tooth|bites?|fangs?|jaws?|maws?|horns?|tails?|"
                            r"tentacles?|mandibles?|pincers?|stingers?|stings?|barbs?|tusks?|hooves|beaks?)\b",
                            re.I)


def toxic_trait(traits, line):
    """The Toxic trait's natural-weapon toxin on Dark Heresy, Rogue Trader
    and Deathwatch (DW core 13997-14006, RT core 39262-39270): a target hit
    by the creature's natural weapons tests Toughness (+0) or takes 1d10
    ignoring Armour Points ("Toxic (1d10)" names its dice). None without the
    trait, or on Only War and Black Crusade, where Toxic (X) harms whoever
    damages the creature instead (translate TOXIC_RETALIATION)."""
    if line not in ("dark heresy", "rogue trader", "deathwatch"):
        return None
    for t in traits:
        m = re.fullmatch(r"toxic(?: (\d*)d(\d+))?(?: .*)?", t)
        if m and not t.startswith("toxic miasma"):
            dice = idioms.damage(int(m[1] or 1), int(m[2]), 0)[0] if m[2] else idioms.damage(1, 10, 0)[0]
            return dict(per_point=0, scale=idioms.DAMAGE_SCALE, value=dice, on_hit=True, soak="tb")
    return None
MELTA_NAME = re.compile(r"\bastartes\b.*\bmelta|\bmulti-melta\b|\bmeltagun\b", re.I)
# DEATHWATCH core: Twin-linked +20 to hit; a Semi-Auto Burst +10 and an
# extra hit every two Degrees of Success, a Full Auto Burst +20 and one every
# Degree, each capped by the Rate of Fire. A Degree is 10 per cent: two d20
# points (idioms.D20_PER_10).
TWIN_LINKED_BONUS = 10 * 2
BURSTS = {"semi": (10, 2), "full": (20, 1)}
# (Parry %, attack %) a melee weapon's quality gives its wielder's d100 tests
# (Dark Heresy core, weapon special qualities); the same table as
# codex_recovered_warhammer.PARRY_QUALITY["wh40krp_weapon"].
PARRY_QUALITY = {"balanced": (10, 0), "unbalanced": (-10, 0), "defensive": (15, -10)}
# That Primitive rule is the Dark Heresy (1st edition), Rogue Trader and
# Deathwatch one. Only War and Black Crusade print "Primitive (X)": each
# damage die above X counts as X, a different rule the engine lacks.
PRIMITIVE_AP_LINES = ("dark heresy", "rogue trader", "deathwatch")
PRIMITIVE_CAP_GAP = "needs primitive: damage die cap (Primitive X)"


def primitive_ap_line(book):
    """True when the book's line uses the Armour-Points form of Primitive."""
    return fold(book).startswith(PRIMITIVE_AP_LINES)
QUALITY_GAPS = {
    "tearing": "needs converter: Tearing (drop_lowest) under the idiom table's doubled dice",
    "razor sharp": "needs primitive: degrees-of-success riders (Razor Sharp doubles Pen)",
    "melta": "needs primitive: Penetration doubled at Short Range (Melta)",
    "balanced": "needs primitive: weapon parry modifier",
    "unbalanced": "needs primitive: weapon parry modifier",
    "defensive": "needs primitive: weapon parry modifier",
    "unwieldy": "needs primitive: weapon parry modifier",
    "fast": "needs primitive: weapon parry modifier",
    "flexible": "needs primitive: unparryable attack",
    "flame": "needs primitive: area weapon and burning (Flame)",
    "power field": "needs primitive: weapon destruction on parry",
    "blast": "needs primitive: area weapon (Blast)",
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
    "storm": "needs primitive: twin shot per hit (Storm)",
    "twin linked": "needs primitive: twin shot per hit (Storm)",
    "snare": "needs primitive: entangle on hit (Snare)",
    "maximal": "needs primitive: alternate fire mode (Maximal)",
    "overcharge": "needs primitive: alternate fire mode (Maximal)",
    "devastating": "needs primitive: horde damage (Devastating)",
    "volatile": "needs primitive: extra damage on fury (Volatile)",
    "holy": "needs primitive: bonus damage against daemons (Holy)",
    "howling": "needs primitive: fear on hit (Howling)",
    "unstable": "needs primitive: variable damage multiplier (Unstable)",
    "piercing": "needs primitive: 40K critical damage (Piercing daemon weapon)",
}


# Weapon qualities that ignore the Daemonic trait's Toughness Bonus.
DAEMON_BANE = {"force", "holy", "sanctified"}


@lru_cache(maxsize=1)
def weapon_index():
    data = json.loads(WEAPON_INDEX.read_text(encoding="utf8"))
    out = {}
    for source in data["sources"]:
        for w in source["weapons"]:
            out.setdefault(row_key("wh40krp_weapon", w["book"], w["name"]), w)
    return out


def _weapon_record(name, book=None):
    if book is not None:
        hit = weapon_index().get(row_key("wh40krp_weapon", book, name))
        if hit:
            return hit
    for k, w in weapon_index().items():
        if k.endswith("|" + fold(name)):
            return w
    raise KeyError("no 40K Roleplay weapon " + name)


# Armoury rows whose "Special" quality or other cell was read by hand from the
# book's own description (the index cells only say "Special"): a precise gap,
# or the profile keys the description states.
WEAPON_HAND = {
    # Dark Heresy: Ascension p.139: a digi-las recharges for hours between
    # shots: one shot in a fight.
    "wh40krp_weapon|dark heresy ascension|digi las": dict(special=dict(once=True)),
    # The Inquisitor's Handbook p.188: the Catechist's stakes are Holy (and
    # the p.253 table adds Primitive).
    "wh40krp_weapon|dark heresy the inquisitor s handbook|catechist":
        dict(gap="needs primitive: bonus damage against daemons (Holy)"),
    # The Inquisitor's Handbook p.189: "Special" is the force weapon rule.
    "wh40krp_weapon|dark heresy the inquisitor s handbook|force axe":
        dict(gap="needs primitive: psychic channelling (Force)"),
    "wh40krp_weapon|black crusade tome of fate|heavy gauss cannon":
        dict(gap="needs primitive: minimum damage die (Proven (4)) and the Gauss quality"),
    # Rogue Trader core p.128: the row prints Blast (4), which the index's
    # Special cell lost.
    "wh40krp_weapon|rogue trader core rulebook|frag": dict(gap=QUALITY_GAPS["blast"]),
}
THROWN_RANGE = re.compile(r"^\s*SB\s*[x×]\s*(\d+)\s*$", re.I)

# A damage cell's type letter (Impact, Rending, Energy, Explosive): the
# Critical Effect table its hits read (abilities 40K CRITICAL DAMAGE). A
# source naming no type is Impact (DEATHWATCH core p. 250).
DAMAGE_TYPES = {"I": "impact", "R": "rending", "E": "energy", "X": "explosive"}
DAMAGE_CELL = re.compile(r"^\s*(\d+)\s*[dD]\s*(\d+)\s*(?:\+\s*(\d+))?\s*([IREX])\s*$")


def weapon_profile(w, strength_bonus=None):
    """Parsed armoury cells of one weapon: (dice, faces, bonus, ranged,
    range metres, qualities, pen). A thrown weapon's "SBxN" range is N x the
    thrower's Strength Bonus in metres. Raises Unsupported with the first gap."""
    hand_entry = WEAPON_HAND.get(row_key("wh40krp_weapon", w.get("book"), w.get("name")), {})
    if "gap" in hand_entry:
        raise Unsupported(hand_entry["gap"])
    m = DAMAGE_CELL.match(w.get("damage") or "")
    if not m:
        raise Unsupported("source: damage cell not a plain NdM+B type", w.get("damage") or "")
    pen = (w.get("pen") or "").strip()
    if not pen.isdigit():
        raise Unsupported("source: Pen cell not a number", pen)
    klass = (w.get("weapon_class") or "").casefold()
    ranged = "melee" not in klass
    metres = None
    if ranged:
        r = re.match(r"^\s*(\d+(?:\.\d+)?)\s*m\s*$", w.get("rng") or "")
        thrown = THROWN_RANGE.match(w.get("rng") or "")
        if thrown and klass == "thrown":
            if strength_bonus is None:
                raise ValueError("a thrown weapon's range needs the thrower's Strength Bonus")
            metres = float(int(thrown[1]) * int(strength_bonus))
        elif not r:
            raise Unsupported("source: range cell not metres", w.get("rng") or "")
        else:
            metres = float(r[1])
        rof = (w.get("rof") or "").strip()
        if klass not in ("thrown",) and not rof.startswith(("S", "1")):
            raise Unsupported("needs primitive: automatic fire (degrees of success)", rof)
    qualities = []
    die_cap = None
    for q in re.split(r",\s*", w.get("special") or ""):
        base = fold(re.sub(r"\s*[\(\[].*", "", q))
        if not base or (base == "special" and "special" in hand_entry):
            continue
        number = re.search(r"[\(\[]\s*(\d+)", q)
        if base == "primitive" and not primitive_ap_line(w.get("book")):
            # Only War and Black Crusade: Primitive (X) caps each damage die
            # (abilities die_cap).
            if not number:
                raise Unsupported("source: Primitive without its number", q.strip())
            die_cap = int(number[1])
            continue
        if base == "primitive" and number:
            raise Unsupported(PRIMITIVE_CAP_GAP, q.strip())
        if base in NO_ENGINE_EFFECT or base in APPLIED_QUALITIES:
            qualities.append(base)
            continue
        raise Unsupported(QUALITY_GAPS.get(base, "source: weapon quality " + base), q.strip())
    return int(m[1]), int(m[2]), int(m[3] or 0), ranged, metres, qualities, int(pen), die_cap


def _armour_terms(effect, pen, qualities):
    """Penetration and Primitive act on the target's Armour Points (the
    card's "armour"), on the 40K scale: AP and Pen are not doubled by the
    idiom table, which scales damage only."""
    if pen:
        effect["pen"] = int(pen)
    if "primitive" in qualities:
        effect["primitive"] = True
    if "warp weapon" in qualities:
        # Warp Weapon: ignores physical armour unless warp-warded
        # (abilities WARP_WEAPON).
        effect["ignore_armour"] = "mundane"


def _recovered_module():
    if __package__:
        from . import codex_recovered_warhammer
    else:  # pragma: no cover - script use
        import codex_recovered_warhammer
    return codex_recovered_warhammer


def full_text_gap(book, name, die_cap=None):
    """A gap the weapon's full text shows but its index cells miss (an OCR
    shift can leave the Special cell empty): a quality named in its table row
    that the engine lacks, Primitive (X), or a rule stated in its description.
    None when the private export is absent or shows nothing more."""
    rw = _recovered_module()
    rows = (rw.recovered() or {}).get(("wh40krp_weapon", fold(book), fold(name)), [])
    for row in rows:
        names = rw.text_qualities(row) + [fold(re.sub(r"\s*[\(\[].*", "", q))
                                          for q in re.split(r",\s*", rw.clean(row["f"].get("special")))]
        gaps = {**rw.FORTY_K_QUALITY, **QUALITY_GAPS}
        for q in names:
            if q in gaps:
                return gaps[q]
        text = rw.clean(row["f"].get("special")) + " " + rw._entry_block(row)
        if "primitive" in names and not primitive_ap_line(book):
            # Primitive (X): applied when the cells' X is the one the text
            # prints (die_cap); a text-only or differing X is a gap.
            if not die_cap or {int(n) for n in rw.PRIMITIVE_NUMBER.findall(text)} != {die_cap}:
                return PRIMITIVE_CAP_GAP
        elif "primitive" in names and rw.PRIMITIVE_CAP.search(text):
            return PRIMITIVE_CAP_GAP
        if rw.weapon_side_rule(row):
            return "needs primitive: weapon side rule in its text"
    return None


def compile_weapon(name, *, characteristic, book=None, strength_bonus=None):
    """(rule, receipt) for an armoury weapon wielded at WS (melee) or BS
    (ranged) ``characteristic``. Melee damage is the table damage; the
    wielder's Strength Bonus is the sheet's to add (and sets a thrown
    weapon's "SBxN" range)."""
    w = _weapon_record(name, book)
    dice, faces, bonus, ranged, metres, qualities, pen, die_cap = weapon_profile(w, strength_bonus)
    gap = full_text_gap(w["book"], w["name"], die_cap)
    if gap:
        raise Unsupported(gap)
    d, b = idioms.damage(dice, faces, bonus)
    effect = dict(op="profile", accuracy=idioms.attack(int(characteristic)), dice=d, bonus=b,
                  damage_type=DAMAGE_TYPES[DAMAGE_CELL.match(w["damage"])[4].upper()],
                  requires_limb="Arm/Weapon Hand")
    if ranged:
        effect.update(ranged=True, max_range=idioms.feet(metres))
    if die_cap:
        effect["die_cap"] = die_cap
    _armour_terms(effect, pen, qualities)
    effect.update(WEAPON_HAND.get(row_key("wh40krp_weapon", w["book"], w["name"]), {}).get("special", {}))
    rule = dict(time="main", effects=[effect])
    if "heavy" in (w.get("weapon_class") or "").casefold():
        # Fired braced: "once braced the firer cannot move" (Dark Heresy
        # core, Bracing), so the turn it fires is a full round in place.
        rule["full_round"] = True
    _validate(rule)
    receipt = dict(source="reference/wh40krp_weapon_index.json", book=w["book"], page=w["page"],
                   sha256=digest(json.dumps(w, sort_keys=True, ensure_ascii=False)),
                   no_engine_effect=[q for q in qualities if q not in APPLIED_QUALITIES],
                   idiom=FIXTURE_LABEL)
    return rule, receipt


# ---------------------------------------------------------------------------
# Adversaries (stat blocks)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def adversaries():
    if not ADVERSARIES.exists():
        return {}
    return json.loads(ADVERSARIES.read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def book_blocks():
    """{key: parsed stat block} of the FFG blocks the Codex has no row for
    (tabletop.BOOK_BLOCKS), in the adversaries() form."""
    if not BOOK_BLOCKS.exists():
        return {}
    return json.loads(BOOK_BLOCKS.read_text(encoding="utf8"))


def blocks():
    """Every parsed stat block: the Codex rows, and the blocks read from the
    books for the units the Codex has no row for (a Codex row wins)."""
    return {**book_blocks(), **adversaries()}


def _chance(stats, key, unnatural=None):
    return stats["characteristics"].get(key)


def daemonic_tb(entry, derived_tb, total_tb):
    """(bonus, base TB, owns the bracket): the Toughness Bonus the Daemonic
    trait adds, outside Black Crusade (which reads its own '+X' rank,
    statblock daemonic_rank), or None.

    Dark Heresy, Rogue Trader and Deathwatch double the TB (DW core trait
    chapter 13518-13529; Mark of the Xenos Lord of Change: T 65 printed
    '(12)'). A block printing 'Daemonic (TB N)' or a Total TB states the
    figure, and the bonus is what it adds to the TB from Toughness and
    Unnatural Toughness. Stacked on Unnatural Toughness a bare Daemonic adds
    one more step of the multiplier in Deathwatch (DW core 14031-14036,
    13524-13525: x2 becomes x3) and doubles the whole TB in Dark Heresy and
    Rogue Trader. Only War's Daemonic (X) adds X (OW core 33884-33887).

    A bracket printed under T belongs to the Daemonic trait (it "owns" it:
    no Unnatural Toughness record) when the block has no Unnatural Toughness
    trait (Possessed Chaos Marine: T 45 '(8)'), and when a printed
    'Daemonic (TB N)' adds nothing over the Unnatural Toughness reading
    (DW Bloodthirster: T 65, Unnatural Toughness (x2), Daemonic (TB 12)):
    the printed figure is then the Daemonic doubling of the Toughness."""
    book = entry.get("book") or ""
    if book.startswith("Black Crusade"):
        return None, derived_tb, False
    traits = entry["stats"].get("traits") or []
    plain = entry["stats"]["characteristics"]["t"] // 10
    has_unnatural = any(fold(t).startswith("unnatural toughness") for t in traits)
    if not has_unnatural:
        derived_tb = plain
    for t in traits:
        m = re.match(r"\s*Daemonic\b(?!\s*Presence)\s*(?:\((.*?)\))?", t, re.I)
        if not m:
            continue
        inside = (m[1] or "").strip()
        printed = re.fullmatch(r"TB\s*(\d+)", inside, re.I)
        if printed:
            n = int(printed[1])
            if n > derived_tb:
                return n - derived_tb, derived_tb, not has_unnatural
            if n > plain:
                return n - plain, plain, True
            return None, derived_tb, False
        if book.startswith("Only War") and inside.lstrip("+").isdigit():
            return int(inside.lstrip("+")), derived_tb, not has_unnatural
        if total_tb is not None and total_tb > derived_tb:
            return total_tb - derived_tb, derived_tb, not has_unnatural
        if book.startswith("Deathwatch"):
            return plain, derived_tb, not has_unnatural
        return derived_tb, derived_tb, not has_unnatural
    return None, derived_tb, False


def creature_card(entry):
    """(card, omitted) for one parsed stat block. Raises Unsupported."""
    s = entry["stats"]
    ch = s["characteristics"]
    if s.get("wounds") is None:
        why = NO_WOUNDS.get(row_key("wh40krp_adversary", entry.get("book") or "", entry.get("name") or ""))
        raise Unsupported(why or "source: no Wounds in the stat block")
    if set(s.get("split_cells") or ()) - {"fel"}:
        raise Unsupported("source: characteristic row split in the export")
    if ch.get("t") is None:
        raise Unsupported("source: no Toughness in the stat block")
    omitted, stated = [], []
    trait = s["unnatural"].get("t")
    derived_tb = statblock.bonus(ch["t"], tuple(trait) if trait else None)
    tb = s.get("total_tb")
    daemonic_bonus, base_tb, daemonic_bracket = daemonic_tb(entry, derived_tb, tb)
    if tb is None:
        tb = base_tb + daemonic_bonus if daemonic_bonus else derived_tb
    agb = statblock.bonus(ch.get("ag") or 0,
                          tuple(s["unnatural"]["ag"]) if s["unnatural"].get("ag") else None)
    ap = s.get("armour")
    located = s.get("armour_locations")
    if located:
        # Armour Points differ by location: the strike rolls the 40K hit
        # location (Table 7-7) and the card's DR counts the body's points.
        ap = located["body"]
        armour = {"points": dict(located), "table": "40k"}
    else:
        if ap is None:
            ap = 0
            omitted.append("armour: body armour points not stated in the block, DR from TB only")
        armour = {"points": ap}
    abilities = {}
    ap_primitive = primitive_ap_line(entry.get("book"))
    melee_offsets = [0, 0, 0] if s.get("lightning_attack") else [0, 0] if s.get("swift_attack") else [0]
    traits = [fold(t) for t in s.get("traits") or []]
    line = next((k for k in LINE_CORE if fold(entry.get("book") or "").startswith(k)), None)
    toxin = toxic_trait(traits, line)
    if any(t.startswith("multiple arms") for t in traits) and line in MULTIPLE_ARMS_LINES:
        # Multiple Arms: the Multiple Attack action gains two attacks; on
        # Deathwatch, one more than Swift or Lightning Attack gives (the
        # Traits chapters of the DW, DH and RT core rulebooks).
        if line == "deathwatch" and len(melee_offsets) > 1:
            melee_offsets = melee_offsets + [0]
        else:
            melee_offsets = melee_offsets if len(melee_offsets) > 1 else [0, 0]
    # Natural Weapons always count as Primitive unless Improved (the DW,
    # DH and RT Traits chapters); on Only War and Black Crusade they "have
    # the Primitive (7) Special Quality, unless stated otherwise in the
    # profile" (BC core 21174-21175, OW core 17178-17179), which Deadly
    # (formerly Improved) Natural Weapons removes (BC core 21056-21060).
    natural = (any(t.startswith("natural weapon") for t in traits)
               and not any(t.startswith(("improved natural", "deadly natural")) for t in traits))
    natural_primitive = natural and line in ("deathwatch", "dark heresy", "rogue trader")
    natural_cap = 7 if natural and line in ("only war", "black crusade") else None
    has_melee = False
    weapon_parry = {}
    unwieldy = set()
    for w in s["weapons"]:
        label = w["name"][:1].upper() + w["name"][1:]
        ranged = not w["melee"]
        stat = ch.get("bs" if ranged else "ws")
        if stat is None:
            omitted.append(f"{label}: no {'BS' if ranged else 'WS'} in the block")
            continue
        rof = w.get("rof")
        if ranged and w.get("single") is False and not rof:
            omitted.append(f"{label}: full-auto only (needs primitive: automatic fire)")
            continue
        d, b = idioms.damage(w["dice"], w["faces"], w["bonus"])
        if ranged and "flame" in w.get("qualities", []):
            if not w.get("range"):
                omitted.append(f"{label}: ranged weapon without a range")
                continue
            while label in abilities:
                label += " (again)"
            abilities[label] = dict(time="main", effects=[flame_attack(w, d, b)])
            stated.append(f"{label}: Flame, no BS test: the target makes an Agility (+0) test "
                          "or is hit; hit and hurt, a second Agility test or it catches fire "
                          "(1d10 a round past armour until put out)")
            for q in w["qualities"]:
                if q != "flame" and q not in NO_ENGINE_EFFECT and q not in DUEL_QUALITIES:
                    omitted.append(f"{label}: {q} not applied")
            continue
        # Balanced, Unbalanced and Defensive change the wielder's own d100
        # Parry (and, Defensive, attack) test: applied to the d100 chance the
        # idiom table converts (codex_recovered_warhammer.PARRY_QUALITY).
        parry_pct, attack_pct = 0, 0
        if not ranged:
            for q in w.get("qualities", []):
                pct = PARRY_QUALITY.get(q)
                if pct:
                    parry_pct, attack_pct = parry_pct + pct[0], attack_pct + pct[1]
        extra, mode_pct, burst = weapon_terms(w)
        effect = dict(op="profile", accuracy=idioms.attack(stat + attack_pct + mode_pct), dice=d,
                      bonus=b, damage_type=DAMAGE_TYPES.get(w.get("kind") or "I", "impact"), **extra)
        if ranged:
            if w.get("range"):
                effect.update(ranged=True, max_range=idioms.feet(w["range"]))
            else:
                omitted.append(f"{label}: ranged weapon without a range")
                continue
        else:
            has_melee = True
            if w.get("offsets"):
                # Two weapons in one action (a walker's Two-Weapon Wielder).
                effect["offsets"] = list(w["offsets"])
            elif len(melee_offsets) > 1:
                effect["offsets"] = list(melee_offsets)
        qualities = list(w.get("qualities", []))
        if "primitive" in qualities and not ap_primitive:
            # Only War and Black Crusade: Primitive (X) caps each damage die
            # (BC core 22134-22141: "any dice roll greater than the number in
            # parenthesis (X) counts as that number").
            qualities.remove("primitive")
            if w.get("primitive_cap"):
                effect["die_cap"] = w["primitive_cap"]
            else:
                omitted.append(f"{label}: Primitive without its number in the block")
        _armour_terms(effect, w.get("pen") or 0, qualities)
        if not ranged and "power field" in qualities:
            effect["power_field"] = True
        elif not ranged and NATURAL_WEAPON.search(w["name"]):
            # A Natural Weapon is immune to Power Field (abilities POWER_FIELD).
            effect["power_category"] = "natural"
            if natural_primitive and "primitive" not in qualities:
                effect["primitive"] = True
            if natural_cap and "die_cap" not in effect:
                effect["die_cap"] = natural_cap
        if not NATURAL_WEAPON.search(w["name"]) and fold(w["name"]) != "unarmed":
            # A wielded weapon: a lost or useless weapon arm (40K CRITICAL
            # DAMAGE) leaves only the off hand.
            effect["requires_limb"] = "Arm/Weapon Hand"
        elif not ranged and toxin and "toxic" not in qualities:
            # The Toxic trait's toxin on a natural weapon; a weapon printing
            # its own Toxic quality keeps that one.
            effect["toxic"] = dict(toxin)
        if DAEMON_BANE & set(qualities):
            # Force, Holy and Sanctified weapons ignore the Daemonic trait's
            # added Toughness Bonus (DW core 13526-13528; abilities
            # daemonic_bane).
            effect["daemonic_bane"] = True
        if "force" in qualities:
            # INCORPOREAL: opponents armed with force weapons injure the
            # insubstantial (DW core 13696-13697).
            effect["force_weapon"] = True
        if "toxic" in qualities:
            effect["toxic"] = dict(per_point=-5, scale=idioms.DAMAGE_SCALE,
                                   value=idioms.damage(1, 10, 0)[0],
                                   # A Smoke weapon's toxin is airborne
                                   # (gas protection counts).
                                   **({"airborne": True} if "smoke" in qualities else {}))
        if ranged and (w.get("melta") or MELTA_NAME.search(w["name"])):
            effect["extra_dice"] = [dict(value=idioms.damage(1, 10, 0)[0],
                                         within=idioms.feet(w["range"] / 2))]
            stated.append(f"{label}: Melta, +1d10 damage at Short Range (within "
                          f"{idioms.feet(w['range'] / 2)} ft)")
        for q in qualities:
            if not ranged and q in PARRY_QUALITY:
                continue
            if q in DUEL_QUALITIES:
                stated.append(f"{label}: {DUEL_QUALITIES[q]}")
                continue
            if q not in NO_ENGINE_EFFECT and q not in APPLIED_QUALITIES and q not in CARD_QUALITIES:
                bane = " beyond ignoring Daemonic toughness" if q in DAEMON_BANE else ""
                omitted.append(f"{label}: {q} not applied{bane}")
        while label in abilities:
            label += " (again)"
        abilities[label] = dict(time="main", effects=[effect])
        if burst and not fold(entry["book"]).startswith(("only war", "black crusade")):
            # A Semi-Auto or Full Auto Burst is a Full Action in Dark
            # Heresy, Rogue Trader (core 26887-26888) and Deathwatch (core
            # 24794-24795); a Half Action in Only War (core 27620-27621)
            # and Black Crusade (core 35406-35407).
            abilities[label]["full_round"] = True
        if w.get("heavy") and not any(t.startswith("auto stabili") for t in traits):
            # Heavy: fired braced, and "once braced the firer cannot move"
            # (Dark Heresy core, Bracing): a full round in place. Auto-
            # Stabilised "always counts as braced" (DW core 16914-16918).
            abilities[label]["full_round"] = True
        if not ranged and "unwieldy" in qualities:
            unwieldy.add(label)
        if parry_pct:
            weapon_parry[label] = parry_pct
    if not abilities and not s.get("unarmed_only"):
        raise Unsupported("source: no weapon profile with damage")
    if not has_melee and ch.get("ws") is not None and ch.get("s") is not None:
        # The 40K core unarmed attack every creature has (1d5-3+SB; Primitive
        # in the Dark Heresy, Rogue Trader and Deathwatch lines), so a
        # gun-armed creature still fights in reach of a foe whose card has no
        # hybrid Dodge to answer a ranged attack.
        sb = statblock.bonus(ch["s"], tuple(s["unnatural"]["s"]) if s["unnatural"].get("s") else None)
        d, b = idioms.damage(1, 5, sb - 3)
        abilities["Unarmed"] = dict(time="main", effects=[dict(
            op="profile", accuracy=idioms.attack(ch["ws"]), dice=d, bonus=b,
            power_category="unarmed", **({"primitive": True} if ap_primitive else {}),
            **({"offsets": list(melee_offsets)} if len(melee_offsets) > 1 else {}))])
        omitted.append("Unarmed: core 40K unarmed attack added"
                       + (" (Primitive)" if ap_primitive else ""))
        has_melee = True
    if not abilities:
        raise Unsupported("source: no weapon profile with damage")
    omitted += list((entry.get("hand") or {}).get("omitted", []))

    # Melee first, then best expected damage, so a policy taking the first
    # attack in reach uses the strongest melee attack.
    abilities = dict(sorted(abilities.items(), key=lambda kv: rule_worth(kv[1]), reverse=True))
    dodge = None
    if ch.get("ag") is not None:
        dodge = ch["ag"] + s["dodge"] if s.get("dodge") is not None else ch["ag"] // 2
    parry = None
    card_power_field = False
    # The creature parries with its first (strongest) melee weapon that is
    # not Unwieldy ("Unwieldy weapons cannot be used to Parry") nor natural
    # (Natural Weapons: "it cannot parry with its natural weapons", every
    # line's Traits chapter).
    first = next((k for k, r in abilities.items()
                  if r["effects"][0]["op"] == "profile" and not r["effects"][0].get("ranged")
                  and r["effects"][0].get("power_category") != "natural"
                  and k not in unwieldy), None)
    if has_melee and ch.get("ws") is not None and first is not None:
        parry = ch["ws"] + (s.get("parry") or 0)
        if abilities[first]["effects"][0].get("power_field"):
            # Power Field: a parry with it may destroy the attacker's weapon.
            card_power_field = True
        if weapon_parry.get(first):
            parry += weapon_parry[first]
            omitted.append(f"{first}: {weapon_parry[first]:+d} on the Parry test "
                           "(the creature parries with its first melee weapon)")
        for label in weapon_parry:
            if label != first:
                omitted.append(f"{label}: Parry modifier not applied (not the parrying weapon)")
    dodge_value = idioms.defense(dodge or 0)
    parry_value = idioms.defense(parry) if parry is not None else None
    if s.get("move") is None:
        omitted.append("movement: not stated, speed 30 ft")
    move = idioms.speed(s["move"][1]) if s.get("move") else 30
    card = {
        "name": entry["name"],
        "system": "35",
        "status": "40K Roleplay stat-block conversion",
        "source": f"{entry['book']} p.{entry.get('page')} full text sha256 {entry['sha256']}",
        "scope": "Characteristics, Wounds, body armour, Toughness Bonus, Dodge/Parry and "
                 "weapon damage through the 40K idiom table; everything else is listed "
                 "under omitted.",
        "reviewed": False,
        # Wounds, plus the ten levels of 40K Critical Damage the creature
        # fights on through (owner ruling 2026-12-19; abilities 40K
        # CRITICAL DAMAGE): one level per point of 40K damage past Wounds,
        # on the doubled damage scale.
        "hp": idioms.hp(s["wounds"]) + 10 * idioms.DAMAGE_SCALE,
        "critical_damage": {"levels": 10, "hp_per_level": idioms.DAMAGE_SCALE},
        "ac": idioms.AC,
        "touch": idioms.AC,
        "dr": ap + tb,
        # Body Armour Points, which Pen and Primitive act on (the TB part
        # of the DR is untouched).
        "armour": armour,
        "sr": 0,
        # Parry answers melee when the creature has a melee weapon; Dodge
        # answers everything else (the 40K reactions).
        "defense": max(dodge_value, parry_value or 0),
        "dodge": dodge_value,
        "initiative": agb,
        "bab": max((r["effects"][0].get("accuracy", 0) for r in abilities.values()), default=0),
        "saves": dict(fort=idioms.save(ch["t"]), ref=idioms.save(ch.get("ag") or 0),
                      will=idioms.save(ch.get("wp") or 0)),
        # The block's own d100 characteristics, which a d100 test
        # (abilities.D100_TEST) rolls against: no idiom touches them.
        "characteristics": {k: v for k, v in ch.items() if v is not None},
        "abilities": abilities,
        "attributes": idioms._tables().from_percentile(ch),
        "omitted": omitted + ["talents, traits, psychic powers and special rules not listed "
                              "above are not applied"],
        "notes": [FIXTURE_LABEL, "40K " + ", ".join(
            f"{k.upper()} {v if v is not None else '-'}" for k, v in ch.items())
            + f", Wounds {s['wounds']}, AP {ap}, TB {tb}", *stated],
    }
    if card_power_field:
        card["power_field_parry"] = True
    # Unnatural Strength or Toughness (xN): a changed characteristic moves
    # its bonus by N per ten (abilities UNNATURAL_MULTIPLIERS).
    times = {k: s["unnatural"][k][1] for k in ("s", "t")
             if s["unnatural"].get(k) and s["unnatural"][k][0] == "x" and s["unnatural"][k][1] >= 2}
    if times:
        card["unnatural_multipliers"] = times
    if s.get("enclosed_armour"):
        # Fully enclosed armour: a burning wearer passes the Willpower test
        # (DEATHWATCH core p. 260; abilities ON_FIRE).
        card["enclosed_armour"] = True
    # AC, initiative, Hit Dice and saves from the converted scores (the
    # armour stays as DR); a characteristic the block lacks gives no score.
    idioms._tables().d20(card, card["attributes"])
    unnatural = derived_tb - ch["t"] // 10
    if trait and unnatural > 0 and tb >= derived_tb and not (
            daemonic_bonus and daemonic_bracket):
        card["unnatural_toughness"] = {
            "bonus": unnatural,
            "source": card["source"],
        }
    daemonic = s.get("daemonic_rank", 0)
    engine = next((int(m[1]) for t in traits if (m := re.fullmatch(r"daemon engine (\d+)", t))), None)
    if engine and not daemonic_bonus and not daemonic and tb > derived_tb:
        # Daemon Engine (X) (Black Crusade: Tome of Blood 11778-11784): a
        # Toughness Bonus of X "which like the Daemonic Trait, can be negated
        # by force weapons, holy/sanctified weapons, or direct damage
        # psychic powers"; the printed Total TB already holds it, and where
        # it holds less, the printed part is what DR and the bane remove.
        daemonic = min(engine, tb - derived_tb)
        if daemonic < engine:
            card["omitted"].append(f"Daemon Engine ({engine}): the printed Total TB holds {daemonic} of it")
    if daemonic_bonus:
        card["daemonic_toughness"] = {"bonus": daemonic_bonus, "source": card["source"]}
    elif daemonic > 0:
        if daemonic <= tb - derived_tb:
            card["daemonic_toughness"] = {"bonus": daemonic, "source": card["source"]}
        else:
            card["omitted"].append("Daemonic Toughness rank conflicts with printed Total TB")
    if any(t.startswith("strange physiology") for t in traits):
        # Strange Physiology: no Critical Damage, it dies at 0 Wounds, and
        # armour covers it everywhere alike (the Traits chapters).
        card["hp"] = idioms.hp(s["wounds"])
        del card["critical_damage"]
        if isinstance(card["armour"]["points"], dict):
            card["armour"] = {"points": card["armour"]["points"]["body"]}
    card_talents(card, entry, ch)
    card_traits(card, entry)
    if any(t.startswith(("machine", "daemonic", "from beyond", "daemon engine")) for t in traits):
        # Not a living creature for Power Through Pain (Soul Reaver 9372-9374:
        # "not machines, daemonic, or otherwise non-living").
        card["non_living"] = True
    if card.get("incorporeal") == "always":
        # INCORPOREAL, owner ruling 2026-12-21: an always-incorporeal
        # creature's printed attacks hurt solid targets.
        for rule in card["abilities"].values():
            for e in rule["effects"]:
                if e.get("op") == "profile":
                    e["material"] = True
    if any(t.startswith(("daemonic", "from beyond", "daemon engine")) for t in traits):
        # INCORPOREAL: "Daemons ... warp creatures" injure the insubstantial
        # (DW core 13694-13697).
        card["warp_creature"] = True
    if any(t.startswith("hoverer") for t in traits):
        # Hoverer: flight only up to 2 metres above the ground (DW core
        # 13681-13685; roster.Turn.under_ceiling).
        card["hover_ceiling"] = idioms.feet(2)
    fate = touched_by_the_fates(entry)
    if fate:
        card["fate"] = max(card.get("fate", 0), fate)
    if any(t.startswith("space marine implants") for t in traits) or any(
            fold(t).startswith("and they shall know no fear") for t in s.get("talents") or []):
        # A Battle-Brother: Fear only costs -10 per degree on Willpower Tests
        # (DEATHWATCH core p. 277, abilities.Turn.fear_upkeep).
        card["battle_brother"] = True
    # The printed melee damage holds the Strength Bonus (ranged does not), on
    # the card's x2 damage scale: a Strength change moves it (abilities
    # characteristic_damage).
    card["damage_scale"] = idioms.DAMAGE_SCALE
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            if e["op"] == "profile":
                e.setdefault("sb_damage", not e.get("ranged"))
    return card, dict(speed=move)


# A block's talents take the translated rule of its own game line's core
# rulebook (the translator table holds one row per core book: Deathwatch
# Crushing Blow is +2 damage, Black Crusade's half the Weapon Skill Bonus).
LINE_CORE = {"deathwatch": "Deathwatch Core Rulebook", "black crusade": "Black Crusade Core Rulebook",
             "dark heresy": "Dark Heresy Core Rulebook", "rogue trader": "Rogue Trader Core Rulebook",
             "only war": "Only War Core Rulebook"}
# Resistance (X): +10 on tests of X; the fight's test kinds it reaches.
RESISTANCE_KIND = {"fear": "fear", "poisons": "toxic", "poison": "toxic", "toxins": "toxic"}
# Translator-table verdicts for a talent with nothing to do in a fight.
NO_FIGHT_EFFECT = ("no combat effect", "no engine effect", "source: no combat rule")
# Talents the stat-block reader applies itself (statblock.parse flags).
READ_TALENTS = {"swift attack", "lightning attack", "touched by the fates"}


def touched_by_the_fates(entry):
    """Touched by the Fates (X), a trait or a talent: X Fate Points (DW core
    13991-13996, "(3)" or "(3 Fate Points)"); bare, half the Willpower Bonus
    rounding up (Dark Heresy: Ascension 21063-21071, Rogue Trader: Hostile
    Acquisitions 23250-23259). 0 without it. Its Righteous Fury is the
    campaign's Fury, which every creature already has (fused engine)."""
    s = entry["stats"]
    best = 0
    for t in (s.get("traits") or []) + (s.get("talents") or []):
        # Some lists run two talents into one item ("Unshakeable Faith.
        # Touched by the Fates (2 Fate Points)").
        found = re.search(r"touched by the fates(\s*\(\s*(\d+))?", t, re.I)
        if not found:
            continue
        wp = s["characteristics"].get("wp") or 0
        best = max(best, int(found[2]) if found[2] else -(-(wp // 10) // 2))
    return best


def card_talents(card, entry, ch):
    """Attach every talent of the block that has a translated rule, by the
    rule's shape: a damage bonus moves each melee or ranged profile; an
    unarmed attack replaces the core one; Disarm is an action; an initial
    rule (Fearless, Nerves of Steel, Combat Sense...) is an initial ability,
    once per chosen kind, sense or skill. The rest are named in the card's
    omitted list."""
    # A list item that runs several talents together ("Unshakeable Faith.
    # Touched by the Fates (2 Fate Points), Pure Faith") is split at full
    # stops and at commas outside brackets.
    talents = [part.strip() for t in entry["stats"].get("talents") or []
               for part in re.split(r"\.\s+(?=[A-Z])|,\s*(?![^()]*\))", t) if part.strip()]
    unnatural = entry["stats"].get("unnatural") or {}
    book = next((v for k, v in LINE_CORE.items() if fold(entry["book"]).startswith(k)), None)

    def bonus_of(k):
        if ch.get(k) is None:
            return None
        trait = unnatural.get(k)
        return statblock.bonus(ch[k], tuple(trait) if trait else None)

    left = []
    for talent in talents:
        name, _, choice = talent.partition("(")
        name, choice = name.strip(), choice.rstrip(") ").strip()
        key = fold(name)
        if key in ("none", ""):
            continue
        if key in READ_TALENTS or key.endswith("weapon training") or key == "pistol training":
            # Weapon Training: the profiles already roll without the
            # untrained -20 (the block's weapons are its trained ones).
            continue
        tbook = book
        row = _entry("wh40krp_talent", book, name) if book else None
        if row is None:
            # A talent the core book lacks: its own book's row (a supplement).
            line = next((k for k in LINE_CORE if fold(entry["book"]).startswith(k)), None)
            same_line = [v for k, v in rules_table().items()
                         if line and k.startswith(f"wh40krp_talent|{line}") and k.endswith("|" + fold(name))]
            row = _entry("wh40krp_talent", entry["book"], name) or next(
                (v for v in same_line if "rule" in v), same_line[0] if same_line else None)
            if row is not None:
                tbook = row["label"].split("|")[1]
        if row is not None and "rule" not in row and str(row.get("gap", "")).startswith(NO_FIGHT_EFFECT):
            # The translator table's verdict: nothing it does reaches a fight.
            continue
        if row is None or "rule" not in row:
            left.append(talent)
            continue
        kind, params = row.get("kind"), row.get("params", [])
        if kind in ("melee damage bonus", "ranged damage bonus"):
            ranged = kind == "ranged damage bonus"
            for rule in card["abilities"].values():
                for e in rule["effects"]:
                    if e["op"] != "profile" or bool(e.get("ranged")) != ranged:
                        continue
                    values = dict(accuracy=e["accuracy"], dice=e["dice"], bonus=e["bonus"],
                                  max_range=e.get("max_range", 0), wsb=bonus_of("ws") or 0,
                                  bsb=bonus_of("bs") or 0)
                    compiled, _ = compile_entry("wh40krp_talent", name, tbook,
                                                **{p: values[p] for p in params})
                    e["bonus"] = compiled["effects"][0]["bonus"]
        elif kind == "unarmed attack" and ch.get("ws") is not None and ch.get("s") is not None:
            rule, _ = compile_entry("wh40krp_talent", name, tbook,
                                    accuracy=idioms.attack(ch["ws"]), sb=bonus_of("s"))
            card["abilities"]["Unarmed"] = rule
            card["omitted"] = [x for x in card["omitted"] if not x.startswith("Unarmed: core")]
            card["omitted"] += list(row.get("omitted", []))
        elif kind == "disarm":
            rule, _ = compile_entry("wh40krp_talent", name, tbook)
            card["abilities"][name] = rule
        elif kind in ("melee follow-up", "parry counter"):
            # Owner ruling 2026-12-19 (a): Furious Assault is one free extra
            # melee attack after a melee hit, Counter Attack one after a
            # Parry, each once a round. The strike is the creature's first
            # melee weapon, whole (Pen, qualities, damage type), at the
            # talent's accuracy change.
            weapon_name = next((n for n, r in card["abilities"].items()
                                if r["time"] == "main" and len(r["effects"]) == 1
                                and r["effects"][0]["op"] == "profile"
                                and not r["effects"][0].get("ranged")), None)
            weapon = card["abilities"][weapon_name]["effects"][0] if weapon_name else None
            if weapon is None:
                left.append(talent)
                continue
            rule, _ = compile_entry("wh40krp_talent", name, tbook, accuracy=weapon["accuracy"],
                                    dice=weapon["dice"], bonus=weapon["bonus"])
            strike = copy.deepcopy(weapon)
            strike.pop("offsets", None)
            strike["accuracy"] = rule["effects"][0]["accuracy"]
            rule = dict(rule, effects=[strike], uses_weapon=weapon_name)
            card["abilities"][name] = rule
            pool = next(iter(rule["cost"]))
            card["pools"] = dict(card.get("pools") or {}, **{pool: {"max": 1, "reset": "round"}})
            card["omitted"] += list(row.get("omitted", []))
        elif row["rule"]["time"] == "initial" and set(params) <= {"kind", "sense", "skill"}:
            choices = [x for x in re.split(r",\s*", choice) if x] if params else [None]
            if params and not choices:
                left.append(talent)
                continue
            for item in choices:
                values = {}
                if params:
                    test = RESISTANCE_KIND.get(fold(item), fold(item).replace(" ", "_"))
                    values = {params[0]: test}
                rule, _ = compile_entry("wh40krp_talent", name, tbook, **values)
                card["abilities"][f"{name} ({item})" if item else name] = rule
            card["omitted"] += list(row.get("omitted", []))
        elif row["rule"]["time"] == "initial" and all(p.endswith(("b", "10")) for p in params) \
                and all(ch.get(p[:-2] if p.endswith("10") else p[:-1]) is not None for p in params):
            # A characteristic's bonus (with its Unnatural trait), or its
            # bare tens digit ("ag10").
            rule, _ = compile_entry("wh40krp_talent", name, tbook, **{
                p: ch[p[:-2]] // 10 if p.endswith("10") else bonus_of(p[:-1]) for p in params})
            card["abilities"][name] = rule
            card["omitted"] += list(row.get("omitted", []))
        else:
            left.append(talent)
    line = next((k for k in LINE_CORE if fold(entry.get("book") or "").startswith(k)), None)
    arms = next((int(m[1]) for t in entry["stats"].get("traits") or []
                 if (m := re.fullmatch(r"multiple arms (\d+)", fold(t)))), 0)
    two_weapon_pairs(card, talents, left, arms if line not in MULTIPLE_ARMS_LINES else 0,
                     half_action=line in ("only war", "black crusade"))
    card["omitted"] = [x for x in card["omitted"] if not x.startswith("talents, traits")]
    if left:
        card["omitted"].append("talents not applied: " + ", ".join(left))
    card["omitted"].append("psychic powers and special rules not listed above are not applied")


# Lines whose Multiple Arms trait gives the Multiple Attack action two
# attacks (Only War and Black Crusade tie it to Two-Weapon Wielder instead).
MULTIPLE_ARMS_LINES = ("deathwatch", "dark heresy", "rogue trader")
# Spellings of one trait across the books ("Dark-sight", "Flier", "Natural
# Weapon"): the translator table's name.
TRAIT_ALIAS = {"dark sight": "Dark Sight", "darksight": "Dark Sight", "flier": "Flyer",
               "the stuff of nightmares": "Stuff of Nightmares", "mutations": "Mutation",
               "warp weapons": "Warp Weapon", "eaters of the dead": "Eater of the Dead",
               "swarm": "Swarm Creature", "fear rating": "Fear", "psy rating": "Psyker",
               "natural weapon": "Natural Weapons",
               "improved natural weapon": "Improved Natural Weapons",
               "deadly natural weapon": "Deadly Natural Weapons"}
# A trait printed without its number: Unnatural Senses "usually 15 metres"
# (DH core 41314-41320), Regeneration 1 (BC core 21353-21357), Brutal Charge
# the books' fixed 3 (DW core 13498-13502).
TRAIT_DEFAULT = {"Unnatural Senses": 15, "Regeneration": 1, "Brutal Charge": 3, "Toxic": 0}
# Fear's degrees by name (DEATHWATCH core Table 9-6).
FEAR_DEGREE = {"disturbing": 1, "frightening": 2, "horrifying": 3, "terrifying": 4,
               "paralyzing": 5}
# Traits the card already carries from the stat block (creature_card).
CARD_TRAITS = {"unnatural strength", "unnatural toughness", "unnatural agility", "natural armour"}


def trait_number(choice):
    """The number in a trait's brackets: "6", "Hulking" (Size), "1d5+3" (its
    average, rounded), "100 meters", "x2"; None if there is none."""
    text = fold(choice)
    if text in translate.SIZE_NUMBER:
        return translate.SIZE_NUMBER[text]
    if text in FEAR_DEGREE:
        return FEAR_DEGREE[text]
    dice = re.fullmatch(r"(\d*)d(\d+)(?:\+(\d+))?", choice.lower().replace(" ", ""))
    if dice:
        count = int(dice[1] or 1)
        return round(count * (int(dice[2]) + 1) / 2 + int(dice[3] or 0))
    number = re.search(r"\d+", text)
    return int(number[0]) if number else None


def merge_card(card, extra):
    """Add a trait's card keys: lists gain new items, mappings merge (a sense
    keeps the longer range), other values are set."""
    for k, v in extra.items():
        have = card.get(k)
        if isinstance(v, list):
            card[k] = list(have or []) + [x for x in v if x not in (have or [])]
        elif isinstance(v, dict) and isinstance(have, dict):
            for kk, vv in v.items():
                old = have.get(kk)
                if isinstance(vv, dict) and isinstance(old, dict) and "range" in vv:
                    have[kk] = vv if vv["range"] > old.get("range", 0) else old
                else:
                    have[kk] = vv
        else:
            card[k] = copy.deepcopy(v)


NOTE_NAME = re.compile(r"(?:^|(?<=[\s.‡†*]))([A-Z][\w’'() ×-]{2,48}?)[‡†*]*:\s")


def split_trait_notes(traits, book):
    """(traits, special-rule names): a Traits line item that swallowed the
    block's footnotes ("The Stuff of Nightmares. Daemonic Presence: All
    enemies within 20 metres ...") becomes the traits it names: the item's
    own leading name, and every "Name:" footnote whose name is a trait in the
    line's table. Other "Name:" footnotes are the block's special rules."""
    table = rules_table()
    prefix = f"wh40krp_trait|{fold(book or '')}|"

    def is_trait(name):
        base = re.sub(r"\s*\(.*$|\s+\d+$", "", name).strip()
        key = fold(TRAIT_ALIAS.get(fold(base), base))
        return book is not None and (prefix + key) in table

    out, notes = [], []
    for t in traits:
        if not re.search(r"[A-Z][\w’'() ×-]{2,48}?[‡†*]*:\s", t) or fold(t).startswith("size"):
            out.append(t)
            continue
        head = re.split(r"\.\s+|[‡†*]", t, maxsplit=1)[0].strip()
        if (re.fullmatch(r"[A-Z][\w’'() ×-]{1,44}", head) and ":" not in head
                and len(head.split()) <= 6):
            out.append(head)
        for m in NOTE_NAME.finditer(t):
            name = m.group(1).strip()
            name = re.split(r"\.\s+", name)[-1]
            if is_trait(name):
                out.append(name)
            elif name not in notes and len(name.split()) <= 6:
                notes.append(name)
    return list(dict.fromkeys(out)), notes


def card_traits(card, entry):
    """Attach every trait of the block from the translator table
    (translate.py, family wh40krp_trait): an initial rule (Size, Flyer, Dark
    Sight) is an initial ability; a "card" row sets card keys (From Beyond's
    immunities, Machine's fire resistance, Unnatural Senses); a "melee
    profile" row sets keys on every melee profile (Swift Attack). A trait with
    no fight effect, or one the card already carries, is passed over; the
    rest are named in the card's omitted list with their verdict."""
    book = next((v for k, v in LINE_CORE.items() if fold(entry["book"]).startswith(k)), None)
    traits, notes = split_trait_notes(entry["stats"].get("traits") or [], book)
    if notes:
        card["omitted"].append("special rules not applied: " + ", ".join(notes))
    names = {fold(t.partition("(")[0].strip()) for t in traits}
    left = []
    for trait in traits:
        name, _, choice = trait.partition("(")
        name, choice = name.strip().rstrip(".:"), choice.rstrip(") ").strip()
        number = re.search(r"\s+(\d+)$", name)
        if number:
            # "Fear 3 (Horrifying)": the number printed after the name.
            name, choice = name[: number.start()], number[1]
        if name.lower().startswith("size:"):
            name, choice = "Size", name[5:].strip()
        key = fold(name)
        if not key or key in CARD_TRAITS or key == "none":
            continue
        if key == "enormous" and "size" in names:
            # Kaptin prints both Size (Hulking) and Enormous: one Size.
            continue
        name = TRAIT_ALIAS.get(key, name)
        if key == "blind" and (re.search(r"negated", choice, re.I) or re.search(
                r"no penalties for being blind", " ".join(entry["stats"].get("traits") or []), re.I)):
            # Voltrasse "Blind (penalty negated by Unnatural Senses)" (Edge of
            # the Abyss); the Beast of Solomon "suffers no penalties for being
            # blind" (Disciples of the Dark Gods): its own rule cancels it.
            card["omitted"].append(f"{trait}: its own rule cancels the Blind penalties")
            continue
        if name == "Size" and any(k.startswith("Size") for k in card["abilities"]):
            # The Deathwatch Lictor prints Size (Hulking) and Size (Enormous)
            # (Mark of the Xenos p. 42): the first one printed stands.
            card["omitted"].append(f"{trait}: a second Size in the block, not applied")
            continue
        row = book and choice and _entry("wh40krp_trait", book, f"{name} ({choice})")
        if row:
            # A row for this one choice (Resistance (Poisons)).
            name, choice = f"{name} ({choice})", ""
        else:
            row = book and _entry("wh40krp_trait", book, name)
        if not row:
            left.append(f"{trait} (untranslated)")
            continue
        if "gap" in row:
            if not row["gap"].startswith(("no combat effect", "already applied")):
                left.append(f"{trait} ({row['gap'].split(':')[0]})")
            continue
        params = {}
        if "instinct" in row.get("params", []):
            # Instinctive Behaviour (Feed|Lurk|Stalk).
            params["instinct"] = fold(choice or "")
            if params["instinct"] not in ("feed", "lurk"):
                left.append(f"{trait} (no Feed or Lurk)")
                continue
        if "pain" in row.get("params", []):
            # "a number of metres equal to his Perception Bonus".
            params["pain"] = idioms.feet((entry["stats"]["characteristics"].get("per") or 0) // 10)
        if "synapse" in row.get("params", []):
            # "the creature's Willpower Bonus x10 metres" (DW core 13961-13962).
            wp = entry["stats"]["characteristics"].get("wp") or 0
            params["synapse"] = idioms.feet(wp // 10 * 10)
        if "kin" in row.get("params", []):
            # Mob Rule: Gretchin count Gretchin, Orks count Orks.
            params["kin"] = "gretchin" if "gretchin" in fold(entry["name"]) else "ork"
        if "presence" in row.get("params", []):
            # Daemonic Presence: each block's own radius and penalty
            # (adversaries.json stats.daemonic_presence, from its footnote).
            spec = entry["stats"].get("daemonic_presence")
            if spec is None:
                left.append(f"{trait} (no radius or penalty in the block)")
                continue
            params["presence"] = dict(
                range_ft=idioms.feet(spec["metres"]) if spec["metres"] is not None else None,
                modifier=-spec["penalty"], tests=spec["tests"], enemies=spec["enemies"])
        if "n" in row.get("params", []):
            n = trait_number(choice) if choice else None
            if n is None and name in TRAIT_DEFAULT:
                n = TRAIT_DEFAULT[name]
            if n is None and fold(name) == "hoverer" and entry["stats"].get("move"):
                # A bare Hoverer moves at its printed Half Move.
                n = round(entry["stats"]["move"][0])
            if n is None:
                left.append(f"{trait} (no number)")
                continue
            params["n"] = n
        label = f"{name} ({choice})" if choice else name
        if row.get("kind") == "card":
            merge_card(card, instantiate(copy.deepcopy(row["card"]), params))
            if "rule" in row:
                # A card row's own rule (Black Crusade Phase's Hoverer).
                card["abilities"][label], _ = compile_entry("wh40krp_trait", name, book, **params)
        elif row.get("kind") == "all profiles":
            # Every attack of the creature (Warp Weapon).
            for rule in card["abilities"].values():
                for e in rule["effects"]:
                    if e["op"] == "profile":
                        e.update(copy.deepcopy(row["profile"]))
        elif row.get("kind") == "melee profile":
            extra = instantiate(copy.deepcopy(row["profile"]), params)
            for rule in card["abilities"].values():
                for e in rule["effects"]:
                    if e["op"] == "profile" and not e.get("ranged") \
                            and len(e.get("offsets", [0])) < len(extra.get("offsets", [])):
                        e.update(copy.deepcopy(extra))
        else:
            rule, _ = compile_entry("wh40krp_trait", name, book, **params)
            card["abilities"][label] = rule
        card["omitted"] += [x for x in row.get("omitted", []) if x not in card["omitted"]]
    if left:
        card["omitted"].append("traits not applied: " + ", ".join(left))


def two_weapon_pairs(card, talents, left, arms=0, half_action=False):
    """Two-Weapon Wielder (DEATHWATCH core p. 136): "When armed with two
    weapons of the same type, the character may spend a Full Action to
    attack with both", each test at -20; with Ambidextrous (p. 116) "the
    penalty ... drops to -10". (Melee) pairs the best two melee weapons,
    (Ballistic) the best two ranged; a bare Two-Weapon Wielder is both. A
    weapon that already strikes more than once (offsets) is not paired.
    Ambidextrous alone removes the off-hand -20, which no attack here takes
    (each is made with the creature's best hand).

    Multiple Arms (X) on Only War and Black Crusade (OW core 17149-17159,
    BC core 21095-21105): "for each pair of arms it has ... it may make an
    additional attack as if wielding multiple melee weapons", which "still
    requires Two-Weapon Wielder (Melee)": the melee Full Action gains X // 2
    more attacks with the best melee weapon at the same penalty, and needs
    no second weapon profile.

    Only War and Black Crusade write Two-Weapon Wielder as a Half Action
    (OW core 16684-16697, BC core 19732-19742): "after making a Half Action
    Attack (this can be a Single Attack, a Swift Attack, or a Lightning
    Attack with a melee weapon, or a single shot, semi-auto burst, or full
    auto burst with a ranged weapon), he may make a single additional Half
    Action Attack following the same restrictions with the other weapon",
    both at -20; and without Ambidextrous the secondary hand takes "an
    additional -20" (BC core 36441-36447). With ``half_action`` the pair is
    a Half Action of two Swift or Lightning profiles as printed, and every
    attack after the first is a secondary hand's."""
    wielder = [t for t in talents if fold(t).startswith("two weapon wielder")]
    ambidextrous = any(fold(t) == "ambidextrous" for t in talents)
    left[:] = [t for t in left if t not in wielder and fold(t) != "ambidextrous"]
    if not wielder:
        return
    kinds = set()
    for t in wielder:
        choice = fold(t.partition("(")[2])
        kinds |= {k for k in ("melee", "ballistic") if k in choice} or {"melee", "ballistic"}
    abilities = card["abilities"]
    single = [k for k, r in abilities.items()
              if len(r["effects"]) == 1 and r["effects"][0]["op"] == "profile"
              and (half_action or "offsets" not in r["effects"][0]) and not r.get("full_round")
              # A weapon's own attack, not a reaction borrowing one
              # (Furious Assault, Counter Attack).
              and r.get("time") == "main" and "uses_weapon" not in r]
    step = idioms.test_modifier(-10 if ambidextrous else -20)
    off_hand = 0 if ambidextrous or not half_action else idioms.test_modifier(-20)
    pairs = {}
    for kind in ("melee", "ballistic"):
        group = [k for k in single if bool(abilities[k]["effects"][0].get("ranged")) == (kind == "ballistic")]
        extra = arms // 2 if kind == "melee" else 0
        if kind in kinds and (len(group) > 1 or group and extra):
            names = (group[:2] if len(group) > 1 else group * 2) + [group[0]] * extra
            effects = [copy.deepcopy(abilities[k]["effects"][0]) for k in names]
            for n, e in enumerate(effects):
                e["accuracy"] += step + (off_hand if n else 0)
            label = f"{group[0]} and {group[1]}" if len(group) > 1 else f"{group[0]} with both hands"
            if extra:
                label += f" and {extra} more arm{'s' * (extra > 1)}"
            pairs[label] = dict(time="main", effects=effects,
                                **({} if half_action else {"full_round": True}))
    if pairs:
        card["abilities"] = dict(sorted({**abilities, **pairs}.items(),
                                        key=lambda kv: rule_worth(kv[1]), reverse=True))


def rule_worth(rule):
    """(melee, expected damage) of one card ability, for its place in the
    policy: an ability with a melee attack ranks before ranged ones."""
    melee, total = False, 0.0
    for e in rule["effects"]:
        if e["op"] not in ("profile", "test", "energy"):
            # A modifier (Fearless, Resistance) deals no damage.
            continue
        if e["op"] in ("test", "energy"):
            # A Flame weapon (the packet a failed Agility test lets through)
            # or a packet that hits without a roll; a test whose failure
            # deals no damage (Pinning) adds nothing.
            packet = e["fail"][0] if e["op"] == "test" else e
            if packet["op"] != "energy":
                continue
            dice, _, bonus = packet["value"].partition("+")
            n, f = (int(x) for x in dice.split("d"))
            total += n * (f + 1) / 2 + int(bonus or 0)
            continue
        n, f = (int(x) for x in e["dice"].split("d"))
        melee = melee or not e.get("ranged")
        total += (n * (f + 1) / 2 + e["bonus"]) * len(e.get("offsets", [0]))
    return (melee, total)


def flame_attack(w, dice, bonus):
    """A Flame weapon (DEATHWATCH core p. 144 Flame, p. 260 Fire): no BS
    test; the target makes a Challenging (+0) Agility test or is hit. A hit
    that deals damage calls for a second Agility test, failed, the target
    catches fire: 1d10 damage a round past armour (the hit is the weapon's
    Energy damage; the burning is fire, so a D&D creature's fire resistance
    counts), a level of Fatigue and a Willpower test to act,
    until a Hard (-20) Agility test puts it out (abilities ON_FIRE). A
    creature without 40K characteristics takes each test as its Reflex or
    Will save (abilities TEST_SAVE)."""
    burn = dict(op="dot", target="other", value=idioms.damage(1, 10, 0)[0], kind="fire",
                burning=True, group="on_fire")
    catch = dict(op="test", target="other", stat="ag", modifier=0, kind="catch_fire", fail=[burn])
    packet = dict(op="energy", target="other", kind="energy",
                  value=f"{dice}+{bonus}" if bonus > 0 else dice,
                  ffg_hit=dict(pen=w.get("pen") or 0, location="rolled"), damaged=[catch])
    return dict(op="test", target="other", stat="ag", modifier=0, kind="flame",
                max_range=idioms.feet(w["range"]), fail=[packet])


def weapon_terms(w):
    """(profile keys, d100 attack modifier, burst) for a stat-block weapon's
    qualities and firing mode: Tearing rolls one more die per source die and
    drops the lowest (the idiom table doubles the dice, so a 1d10 Tearing
    weapon rolls 3d10 and keeps 2); Twin-linked and Storm add hits
    (abilities EXTRA_HITS). A weapon with a printed Rate of Fire (``rof``:
    single shot allowed, Semi-Auto RoF, Full Auto RoF) fires its fullest
    burst; one without fires a single shot."""
    qualities = set(w.get("qualities", []))
    extra = {}
    if "tearing" in qualities:
        extra["drop_lowest"] = int(w["dice"])
    pct, per, cap, burst = 0, 0, 0, None
    rof = w.get("rof")
    if rof and not w.get("melee"):
        for mode, rate in (("full", rof[2]), ("semi", rof[1])):
            if rate:
                bonus, degrees = BURSTS[mode]
                pct, per, cap, burst = bonus, degrees * idioms.D20_PER_10, int(rate), mode
                break
    twin = "twin linked" in qualities
    storm = "storm" in qualities
    if twin:
        pct += TWIN_LINKED_BONUS
    if per or twin or storm:
        extra["extra_hits"] = dict(per=per, max=cap, twin=twin, storm=storm)
    return extra, pct, burst


def creature_report(key, *, reviewed=False):
    characters = _scripts("characters")
    card, actor = creature_card(blocks()[key])
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "wh40krp-creature.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p]), actor


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: adversary key} for every adversary that converts:
    ``<slug>-40k``, with a numeric suffix for a repeated name."""
    out, every = {}, blocks()
    for key in sorted(every, key=lambda k: (every[k]["name"], k)):
        try:
            creature_card(every[key])
        except Unsupported:
            continue
        base = slug(every[key]["name"])
        name, n = base + "-40k", 2
        while name in out:
            name, n = f"{base}-{n}-40k", n + 1
        out[name] = key
    return out


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a ``-40k`` fighter or a
    40K tabletop unit name that an FFG stat block or vehicle profile states,
    or None."""
    notes = []
    if name not in creature_names() and name not in vehicle_names():
        unit = tabletop_names().get(name)
        if unit is None:
            return None
        name = unit["fighter"]
        what = "vehicle profile" if unit.get("vehicle") else "stat block"
        notes.append(f"40K tabletop unit {unit['unit']} fights as {name}: the FFG roleplay {what} "
                     f"{unit['block']} ({unit['book']})"
                     + (f"; {unit['why']}" if unit["why"] else "")
                     + ". The tabletop profile is not a conversion source.")
    if name in vehicle_names():
        key = vehicle_names()[name]
        report, actor = vehicle_report(key, reviewed=True)
        if not report["ready"]:
            raise SystemExit(f"40K {name}: {report['errors']}")
        notes = ([x for x in vehicle_lines(key) if x] + notes
                 + ["left out: " + x for x in report["card"].get("omitted", [])])
        return report, actor, notes
    report, actor = creature_report(creature_names()[name], reviewed=True)
    if not report["ready"]:
        raise SystemExit(f"40K {name}: {report['errors']}")
    notes = [FIXTURE_LABEL] + notes + ["left out: " + x for x in report["card"].get("omitted", [])]
    return report, actor, notes


# ---------------------------------------------------------------------------
# 40K tabletop unit names -> the FFG stat block of the same unit
# ---------------------------------------------------------------------------


# Every spelling of every tabletop unit name (no card is built to know it).
TABLETOP_FORMS = frozenset(form for unit in (*tabletop.UNITS, *vehicles.UNITS, *tabletop.NOT_FOUND)
                           for form in tabletop.forms(unit))


def is_tabletop_name(name):
    """True for a 40K tabletop unit name in any spelling fight.py takes."""
    return name in TABLETOP_FORMS


@lru_cache(maxsize=1)
def tabletop_units():
    """{tabletop unit name: {"fighter", "block", "book", "why"} or {"gap"}}
    for every name in tabletop.UNITS and tabletop.NOT_FOUND. A unit whose
    FFG block does not convert carries the converter's reason as its gap."""
    fighters = {key: fighter for fighter, key in creature_names().items()}
    out = {}
    for unit, (book, block, why) in tabletop.UNITS.items():
        key = row_key("wh40krp_adversary", book, block)
        if key in fighters:
            out[unit] = dict(unit=unit, fighter=fighters[key], block=block, book=book, why=why)
            continue
        try:
            creature_card(blocks()[key])
            reason = "not listed"
        except KeyError:
            reason = ("its text has not been read from the book yet (python "
                      "scripts/importers/codex_wh40krp.py --books)")
        except Unsupported as exc:
            reason = str(exc)
        out[unit] = dict(unit=unit, gap=f"the FFG stat block {block} ({book}) does not convert: {reason}")
    vehicle_fighters = {key: fighter for fighter, key in vehicle_names().items()}
    for unit, (key, why) in vehicles.UNITS.items():
        if key in vehicle_fighters:
            v = vehicle_profiles()[key]
            out[unit] = dict(unit=unit, fighter=vehicle_fighters[key], block=v["name"], book=v["book"],
                             why=why, vehicle=True)
        else:
            out[unit] = dict(unit=unit, gap=f"the FFG vehicle profile {vehicles.VEHICLES[key]['name']} "
                                            "is not in data/codex_wh40krp/vehicles.json (python "
                                            "scripts/importers/codex_wh40krp.py --vehicles)")
    for unit, why in tabletop.NOT_FOUND.items():
        out[unit] = dict(unit=unit, gap=why)
    return out


@lru_cache(maxsize=1)
def tabletop_names():
    """{name fight.py takes: unit entry} for the tabletop units an FFG stat
    block states: the unit name, its slug and ``<slug>-wh40k``."""
    return {form: unit for unit in tabletop_units().values() if "fighter" in unit
            for form in tabletop.forms(unit["unit"])}


@lru_cache(maxsize=1)
def tabletop_gaps():
    """{name fight.py takes: reason} for the tabletop units no FFG stat block
    states. A form that is also a converted unit's name is that unit's."""
    taken = tabletop_names()
    return {form: f"40K tabletop unit {unit['unit']}: {unit['gap']}. The tabletop profile is not "
                  "a conversion source (system-translator source-protocols.md: FFG sourcebooks only)"
            for unit in tabletop_units().values() if "gap" in unit
            for form in tabletop.forms(unit["unit"]) if form not in taken}


def tabletop_gap(name):
    """Why a 40K tabletop unit name has no fighter, or None for any other name."""
    return tabletop_gaps().get(name)


def tabletop_aliases():
    """{name fight.py takes: the ``-40k`` fighter that is the same unit}."""
    return {form: unit["fighter"] for form, unit in tabletop_names().items()}


def build_adversaries(rows, repairs=None):
    """{row key: parsed stat block}. A block whose Wounds line the export lost
    is read again from its private source repair (the book PDF's own text
    layer in reading order, _source_repair) when one was found for exactly
    this row text; the entry then records that repair's receipt."""
    if repairs is None:
        repairs = _source_repair.load(NAME)
    out = {}
    for r in rows:
        if r["fam"] != "wh40krp_adversary" or not r.get("full"):
            continue
        k = row_key(r["fam"], r["book"], r["name"])
        black_crusade = fold(r["book"]).startswith("black crusade ")
        stats = statblock.parse(r.get("f") or {}, r["full"], black_crusade=black_crusade)
        entry = dict(name=r["name"], book=r["book"], page=r.get("page"), sha256=digest(r["full"]),
                     stats=stats)
        item = repairs.get(k)
        if stats.get("wounds") is None and _source_repair.applies(item, r["full"]):
            fixed = statblock.parse(r.get("f") or {}, item["text"], black_crusade=black_crusade)
            if fixed.get("wounds") is not None:
                entry["stats"] = fixed
                entry["repair"] = _source_repair.receipt(item)
        correction = hand.HAND.get(k)
        if correction and correction.get("row_sha256", entry["sha256"]) == entry["sha256"]:
            # Values read by hand from the row text or the book PDF
            # (codex_wh40krp_lib/hand.py), over the reader's.
            entry["stats"] = dict(entry["stats"], **copy.deepcopy(correction["stats"]))
            entry["hand"] = dict(source=correction["source"], omitted=list(correction["omitted"]))
        out[k] = entry
    return dict(sorted(out.items()))


# ---------------------------------------------------------------------------
# Blocks the Codex has no row for: the profile box on the book's PDF page
# ---------------------------------------------------------------------------


def _box_text(page, rect):
    """The text of a profile box: the page's text blocks inside ``rect``, top
    to bottom. A block lying inside a longer block is an overlay copy of part
    of it (the PDFs draw a clipped duplicate over artwork) and is dropped.
    The fi and fl ligatures are written as two letters."""
    import fitz
    found = [(fitz.Rect(b[:4]), b[4]) for b in page.get_text("blocks", clip=fitz.Rect(*rect))
             if b[6] == 0 and b[4].strip()]

    def copy_of_another(box, text):
        return any(other is not box and len(words) > len(text)
                   and other.x0 - 2 <= box.x0 and other.y0 - 2 <= box.y0
                   and other.x1 + 2 >= box.x1 and other.y1 + 2 >= box.y1
                   for other, words in found)
    kept = [(box, text) for box, text in found if not copy_of_another(box, text)]
    kept.sort(key=lambda item: (round(item[0].y0), item[0].x0))
    text = "\n".join(text.strip() for _box, text in kept)
    return text.replace("\ufb01", "fi").replace("\ufb02", "fl")


def read_book_blocks():
    """Read every tabletop.BOOK_BLOCKS profile box from the owner's PDF into
    the private store (never git) and return {key: store entry}. A line the
    page prints as artwork (``hand``) is appended and named in the source."""
    import fitz  # PyMuPDF, only when reading the owner's sourcebooks

    found = {}
    for key, spec in tabletop.BOOK_BLOCKS.items():
        pdf = _book_pdf(spec["book"])
        if pdf is None:
            continue
        text = _box_text(fitz.open(str(pdf))[spec["pdf_page"] - 1], spec["clip"])
        if tabletop.characteristic_row(text) is None or not re.search(r"\bWounds\s*:?\s*\d+", text):
            continue
        source = (f"{_source_repair.relative(pdf)} page {spec['pdf_page']} (text layer, "
                  f"profile box {tuple(spec['clip'])})")
        if spec["hand"]:
            text += "\n" + "\n".join(spec["hand"])
            source += ("; hand correction: " + "; ".join(spec["hand"])
                       + " read from the rendered page (not in its text layer)")
        found[key] = _source_repair.entry("", text, source)
    _source_repair.save(BOOKS, found)
    return found


def build_book_blocks(store=None):
    """{key: parsed stat block} from the private store of book-only blocks:
    the adversaries() form, with the sha256 and location of the text read."""
    if store is None:
        store = _source_repair.load(BOOKS)
    out = {}
    for key, spec in tabletop.BOOK_BLOCKS.items():
        item = store.get(key)
        if not item:
            continue
        fields = tabletop.characteristic_row(item["text"])
        if fields is None:
            continue
        stats = statblock.parse(fields, item["text"],
                                black_crusade=fold(spec["book"]).startswith("black crusade "))
        out[key] = dict(name=spec["name"], book=spec["book"], page=spec["page"],
                        sha256=digest(item["text"]), stats=stats,
                        repair=_source_repair.receipt(item))
    return dict(sorted(out.items()))


# ---------------------------------------------------------------------------
# Vehicles: the FFG vehicle profile, crewed by the Space Marine
# ---------------------------------------------------------------------------


def _squeeze(text):
    """Page text for a check: no whitespace, one kind of dash, the fi and fl
    ligatures as two letters."""
    text = text.replace("\ufb01", "fi").replace("\ufb02", "fl")
    return re.sub(r"[\u2013\u2014\u2212]", "-", re.sub(r"\s+", "", text))


def vehicle_pages(spec):
    """[(book, PDF page, checks)] a vehicle's numbers are read from."""
    out = [(spec["book"], page, spec["checks"].get(page, [])) for page in spec["pages"]]
    for w in spec["weapons"]:
        book = w.get("book", spec["book"])
        if (book, w["page"]) not in {(b, p) for b, p, _ in out}:
            out.append((book, w["page"], [f"{w['dice']}d{w['faces']}+{w['bonus']}"]
                        if w.get("melee") is False and book != spec["book"] else []))
    return out


def read_vehicle_pages():
    """Store the text layer of every page a vehicles.VEHICLES profile is read
    from in the private store (never git) and return {key: store entry}. A
    page whose text lacks one of the profile's checks stops the read: the
    numbers read from the rendered page must be the book's."""
    import fitz  # PyMuPDF, only when reading the owner's sourcebooks

    found, docs = {}, {}
    for key, spec in vehicles.VEHICLES.items():
        parts, where = [], []
        for book, page, checks in vehicle_pages(spec):
            pdf = _book_pdf(book)
            if pdf is None:
                raise SystemExit(f"no PDF of {book} under {PDF_FOLDER}")
            if pdf not in docs:
                docs[pdf] = fitz.open(str(pdf))
            text = docs[pdf][page - 1].get_text()
            missing = [c for c in checks if c not in _squeeze(text)]
            if missing:
                raise SystemExit(f"{spec['name']}: {book} PDF page {page} text lacks {missing}")
            parts.append(text)
            where.append(f"{_source_repair.relative(pdf)} page {page}")
        source = ("; ".join(where) + " (text layer; numbers read from the rendered pages, "
                  "codex_wh40krp_lib/vehicles.py)")
        found[key] = _source_repair.entry("", "\n".join(parts), source)
    _source_repair.save(VEHICLE_PAGES, found)
    return found


def build_vehicles(store=None):
    """{key: vehicle profile} with the sha256 and pages of the private text
    its numbers were checked against."""
    if store is None:
        store = _source_repair.load(VEHICLE_PAGES)
    out = {}
    for key, spec in vehicles.VEHICLES.items():
        item = store.get(key)
        if not item:
            continue
        stats = {k: copy.deepcopy(spec[k]) for k in ("kind", "si", "armour", "speed", "manoeuvrability",
                                                     "size", "weapons")}
        for k in ("walker", "rider", "flickerfield"):
            if k in spec:
                stats[k] = copy.deepcopy(spec[k])
        stats["armour"] = dict(zip(("front", "side", "rear"), spec["armour"]))
        out[key] = dict(name=spec["name"], book=spec["book"], pages=list(spec["pages"]),
                        sha256=digest(item["text"]), stats=stats, calls=list(spec["calls"]),
                        repair=_source_repair.receipt(item))
    return dict(sorted(out.items()))


@lru_cache(maxsize=1)
def vehicle_profiles():
    """{key: vehicle profile} as committed (data/codex_wh40krp/vehicles.json)."""
    if not VEHICLE_DATA.exists():
        return {}
    return json.loads(VEHICLE_DATA.read_text(encoding="utf8"))


def _pilot(name=None):
    """The crew's block: the Space Marine, or the Dark Eldar crew the owner
    ruled for the Venom and the Reaver jetbike (vehicles.CREW)."""
    return blocks()[row_key("wh40krp_adversary", *vehicles.CREW.get(name, vehicles.PILOT))]


def vehicle_block(entry):
    """The vehicle as a parsed stat block (the creature_card form): the
    Space Marine's characteristics for the crew, a walker's own Strength and
    Agility, Structural Integrity in place of Wounds and the front Armour as
    its Armour Points with no Toughness Bonus (owner ruling 2026-12-18)."""
    v = entry["stats"]
    pilot = _pilot(entry["name"])["stats"]
    ch = dict(pilot["characteristics"])
    unnatural = dict(s=None, t=None, ag=None)
    walker = v.get("walker")
    if walker:
        ch.update(s=walker["s"], ag=walker["ag"])
        if walker["s_bonus"] != walker["s"] // 10:
            unnatural["s"] = ["x", walker["s_bonus"] // (walker["s"] // 10)]
    elif not v.get("rider"):
        # A tank or skimmer has no Strength; a bike's rider keeps his.
        ch["s"] = None
    elif pilot["unnatural"].get("s"):
        unnatural["s"] = list(pilot["unnatural"]["s"])
    if not walker and v["manoeuvrability"] is None:
        # A landed Drop Pod does not move: no Agility to Dodge with.
        ch["ag"] = None
    weapons = []
    for w in v["weapons"]:
        weapon = {k: w[k] for k in ("name", "dice", "faces", "bonus", "kind", "pen", "range", "melee",
                                    "qualities")}
        weapon.update(single=None if w["melee"] else bool(w["rof"][0]),
                      **{k: w[k] for k in ("rof", "offsets") if w.get(k)})
        weapons.append(weapon)
    if v.get("rider"):
        # The rider's own weapons; the Astartes Bolter needs both hands.
        weapons += [copy.deepcopy(w) for w in pilot["weapons"] if w["name"] != "Astartes Bolter"]
    dodge = None if ch.get("ag") is None else (0 if walker else v["manoeuvrability"])
    return dict(name=entry["name"], book=entry["book"], page=entry["pages"][0], sha256=entry["sha256"],
                stats=dict(characteristics=ch, split_cells=[], wounds=v["si"],
                           move=[v["speed"], v["speed"]], unnatural=unnatural, total_tb=0,
                           armour=v["armour"]["front"], armour_locations=None, weapons=weapons,
                           dodge=dodge, parry=0, swift_attack=False, lightning_attack=False,
                           natural_armour=False, enclosed_armour=True))


def vehicle_card(entry):
    """(card, actor) for one committed vehicle profile."""
    v = entry["stats"]
    card, actor = creature_card(vehicle_block(entry))
    # Vehicles roll the Vehicle Critical Hit Chart (DEATHWATCH Rites of
    # Battle p. 169-170), not the creature Critical Damage tables.
    card["critical_damage"] = {"levels": 10, "hp_per_level": idioms.DAMAGE_SCALE, "table": "vehicle"}
    card["hp"] = idioms.hp(v["si"]) + 10 * idioms.DAMAGE_SCALE
    size = 0 if v.get("flickerfield") else vehicles.SIZE_TO_HIT[v["size"]]
    card["ac"] -= idioms.test_modifier(size)
    card["touch"] = card["ac"]
    # Tactical Speed is the distance a vehicle moves in a turn.
    actor["speed"] = 0 if v["speed"] == 0 else idioms.speed(v["speed"])
    pages = ", ".join(f"p. {p}" for p in entry["pages"])
    pilot = _pilot(entry["name"])
    card.update(
        status="40K Roleplay vehicle-profile conversion",
        source=(f"{entry['book']} PDF {pages} text sha256 {entry['sha256']}; crew: {pilot['book']} "
                f"p.{pilot['page']} {pilot['name']}"),
        scope=("Structural Integrity, front Armour, the walker's own characteristics, the crew's "
               f"(the {pilot['name']}'s) characteristics and the vehicle's weapons through the 40K "
               "idiom table; everything else is listed under omitted."),
    )
    ch = card["characteristics"]
    stated = card["notes"][2:]
    card["notes"] = [FIXTURE_LABEL.replace("HP 5 x Wounds", "HP 5 x Structural Integrity")
                     .replace("DR = body AP + TB", "DR = front Armour (owner ruling 2026-12-18)"),
                     f"40K vehicle: Structural Integrity {v['si']}, Armour front {v['armour']['front']} "
                     f"side {v['armour']['side']} rear {v['armour']['rear']}, Tactical Speed "
                     f"{v['speed']} m, Size {v['size']}" + (
                         f", Manoeuvrability {v['manoeuvrability']:+d}"
                         if v["manoeuvrability"] is not None else "")
                     + "; crew " + ", ".join(f"{k.upper()} {x}" for k, x in ch.items()), *stated]
    card["omitted"] = [x for x in card["omitted"] if not x.startswith("movement:")]
    if "Frag Assault Launchers" in card["abilities"]:
        # Rites of Battle PDF page 182: single-shot scatter grenades fired
        # as a Free Action in a cone that hits everything within 10 m: no BS
        # roll, one shot a fight (Clip 1).
        shot = card["abilities"]["Frag Assault Launchers"]["effects"][0]
        card["abilities"]["Frag Assault Launchers"] = dict(
            time="swift", cost={"frag_assault_launchers": 1}, effects=[dict(
                op="energy", target="other", kind="explosive", value=shot["dice"],
                ffg_hit=dict(pen=shot.get("pen", 0), location="rolled"), max_range=shot["max_range"]),
                # "They force automatic Pinning Tests": a Challenging (+0)
                # Willpower test, the default difficulty (DEATHWATCH core
                # p. 239), or the target is Pinned (abilities PINNED).
                dict(op="test", target="other", stat="wp", modifier=0, kind="pinning",
                     fail=[dict(op="mod", target="other", stat="pinned", value=1,
                                until="encounter", group="pinned")])])
        card["pools"] = dict(card.get("pools") or {},
                             frag_assault_launchers=dict(max=1, reset="encounter"))
    vehicle_pairs(card, entry)
    return card, actor


def vehicle_pairs(card, entry):
    """Two weapons in one action: a Dreadnought's Two-Weapon Wielder (Melee
    and Ballistic) with Ambidextrous, two weapons at -10 each in a Full
    Action (Rites of Battle PDF page 182): the best two melee weapons, and
    the best two ranged (a Basic or Heavy gun is not fired in melee, so the
    two kinds do not mix); the walker's own stomp is not a weapon in hand.
    A Land Raider's Power of the Machine Spirit: one more ranged weapon at
    the Machine Spirit's BS 50 with the pilot's shot (PDF page 172); a Flame
    weapon needs no BS. Each pair is an ability with both weapons' attacks;
    a weapon that already strikes twice (offsets) is not paired."""
    v = entry["stats"]
    abilities = card["abilities"]
    single = [k for k, r in abilities.items()
              if len(r["effects"]) == 1 and r["effects"][0]["op"] == "profile"
              and "offsets" not in r["effects"][0] and not k.startswith("Combat Walker")]
    ranged = [k for k in single if abilities[k]["effects"][0].get("ranged")]
    melee = [k for k in single if k not in ranged]
    flames = [k for k, r in abilities.items() if r["effects"][0]["op"] == "test"]
    pairs = {}
    if v["kind"] == "walker":
        step = idioms.test_modifier(vehicles.TWO_WEAPON_PENALTY)
        chosen = []
        if len(melee) > 1:
            chosen.append((melee[0], melee[1]))
        if len(ranged) > 1:
            chosen.append((ranged[0], ranged[1]))
        for a, b in chosen:
            effects = [copy.deepcopy(abilities[k]["effects"][0]) for k in (a, b)]
            for e in effects:
                e["accuracy"] += step
            pairs[f"{a} and {b}"] = dict(time="main", effects=effects, full_round=True)
    if entry["name"] in vehicles.MACHINE_SPIRIT and ranged and len(ranged + flames) > 1:
        a, b = ranged[0], (ranged[1:] + flames)[0]
        spirit = copy.deepcopy(abilities[b]["effects"][0])
        if spirit["op"] == "profile":
            block = {w["name"][:1].upper() + w["name"][1:]: w for w in vehicle_block(entry)["stats"]["weapons"]}
            spirit["accuracy"] = idioms.attack(vehicles.MACHINE_SPIRIT_BS + weapon_terms(block[b])[1])
        pairs[f"{a} with {b} (Machine Spirit)"] = dict(
            time="main", effects=[copy.deepcopy(abilities[a]["effects"][0]), spirit],
            **({"full_round": True} if any(abilities[k].get("full_round") for k in (a, b)) else {}))
    if pairs:
        card["abilities"] = dict(sorted({**abilities, **pairs}.items(),
                                        key=lambda kv: rule_worth(kv[1]), reverse=True))
        if "policy" in card:
            card["policy"] = list(card["abilities"])


def vehicle_report(key, *, reviewed=False):
    characters = _scripts("characters")
    card, actor = vehicle_card(vehicle_profiles()[key])
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "wh40krp-vehicle.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p]), actor


@lru_cache(maxsize=1)
def vehicle_names():
    """{fighter name: vehicle key}: ``<slug>-40k`` for every committed
    vehicle profile (a name a stat block already holds is not taken)."""
    taken = creature_names()
    return {slug(v["name"]) + "-40k": key for key, v in vehicle_profiles().items()
            if slug(v["name"]) + "-40k" not in taken}


def fighter_names():
    """{fighter name: key} of every 40K fighter: the stat blocks and the
    vehicle profiles."""
    return {**creature_names(), **vehicle_names()}


def vehicle_lines(key):
    """The lines a vehicle fighter's notes start with: the pilot ruling and
    every engineering call, one line each."""
    name = vehicle_profiles()[key]["name"]
    crew = vehicles.CREW.get(name)
    first = (vehicles.CREW_LINE.format(book=crew[0], crew=crew[1]) if crew
             else vehicles.PILOT_LINE)
    return [first, vehicles.FRONT_CALL, vehicles.SIZE_CALL
            if not vehicle_profiles()[key]["stats"].get("flickerfield") else None,
            vehicles.MOUNTED_CALL, *vehicle_profiles()[key]["calls"]]


# ---------------------------------------------------------------------------
# Source repair: the book PDF's text layer, in reading order
# ---------------------------------------------------------------------------
#
# The Codex export reads a 40K stat block's page in drawing order, and in
# several books (Dark Heresy core, Only War: Enemies of the Imperium, Tome of
# Excess, The Soul Reaver) the Movement / Wounds / Armour / Weapons lines of
# the profile box land outside the row. The owner's PDF of the same book has a
# text layer; read column by column (left, then right, top to bottom) it gives
# the block in printed order. The repair is that run of lines from the row's
# profile heading to the next profile heading. It is the same creature only
# when its characteristic row holds the row's own characteristics, in order.

PDF_FOLDER = _source_repair.SOURCEBOOKS / "Warhammer" / "40K Roleplay"

# Profile boxes whose text layer interleaves with a neighbouring column or
# box, so reading order cannot recover them: the box's rectangle on the PDF
# page (1-based page, PDF points), read from the rendered page. The repair is
# the text inside that rectangle, still checked against the row's own
# characteristics (_same_creature) before it is stored.
CLIPS = {
    "wh40krp_adversary|only war enemies of the imperium|severan dominate lieutenant":
        (31, (86, 432, 324, 724)),
    "wh40krp_adversary|only war enemies of the imperium|mekboy": (52, (284, 50, 526, 508)),
    "wh40krp_adversary|only war enemies of the imperium|ur ghul": (82, (284, 234, 526, 457)),
    "wh40krp_adversary|only war enemies of the imperium|gargantuan squiggoth":
        (60, (36, 457, 274, 670)),
}

# Blocks that print no Wounds at all, checked on the PDF page: the reason the
# card cannot be built (each needs rules the engine does not have).
NO_WOUNDS = {
    "wh40krp_adversary|only war enemies of the imperium|killa kan":
        "source: vehicle profile (Structural Integrity 8 in place of Wounds, p. 55); "
        "needs primitive: 40K vehicle damage",
    "wh40krp_adversary|only war enemies of the imperium|deff dread":
        "source: vehicle profile (Structural Integrity 25 in place of Wounds, p. 57); "
        "needs primitive: 40K vehicle damage",
    "wh40krp_adversary|black crusade tome of fate|mutating tide horde":
        "source: horde profile (Magnitude 30 in place of Wounds); needs primitive: 40K horde Magnitude",
    "wh40krp_adversary|black crusade tome of fate|frenzied mob horde":
        "source: horde profile (Magnitude 30 in place of Wounds); needs primitive: 40K horde Magnitude",
    "wh40krp_adversary|deathwatch mark of the xenos|irradial cogitator":
        "source: Wounds printed as a dash",
}


def _book_pdf(book):
    want = re.sub(r"[^a-z0-9]+", " ", book.replace(":", " - ").casefold()).split()
    best = None
    for pdf in PDF_FOLDER.rglob("*.pdf"):
        name = re.sub(r"[^a-z0-9]+", " ", pdf.stem.casefold()).split()
        if all(w in name for w in want) and (best is None or len(pdf.stem) < len(best.stem)):
            best = pdf
    return best


def _reading_lines(page):
    mid = page.rect.width / 2
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                column = 0 if line["bbox"][0] < mid - 10 else 1
                out.append((column, round(line["bbox"][1]), line["bbox"][0], text))
    return [x[3] for x in sorted(out)]


def _profile_run(lines, start):
    """Lines from a profile heading up to (not including) the next profile's
    characteristic header."""
    seen = 0
    for n in range(start, len(lines)):
        if re.match(r"^WS\b", lines[n]):
            seen += 1
            if seen == 2:
                # Back up over the next creature's heading lines.
                cut = n
                while cut > start and not re.search(r"\d|:", lines[cut - 1]) and cut > n - 3:
                    cut -= 1
                return lines[start:cut]
    return lines[start:start + 80]


def _same_creature(fields, text):
    """True when the text's first characteristic numbers are the row's own."""
    want = [str(statblock.number(fields.get(k))).zfill(2) for k in statblock.CHARACTERISTICS
            if statblock.number(fields.get(k)) is not None]
    if len(want) < 5:
        return False
    # 30 lines: the Unnatural-characteristic multipliers ("11", "11" above S
    # and T) are printed on their own lines before the characteristics.
    got = re.findall(r"(?<![\d/])\d{2,3}(?![\d/])", "\n".join(text.split("\n")[:30]))
    it = iter(got)
    return all(any(g == w for g in it) for w in want)


def repair(export):
    """Store a PDF-text repair for every adversary row whose block lost Wounds."""
    import fitz  # PyMuPDF, only when building from the owner's sourcebooks

    rule_sources = _scripts("rule_sources")
    found, docs, pdfs, ordered = {}, {}, {}, {}
    for r in rule_sources.exported(export):
        if r.get("fam") != "wh40krp_adversary" or not r.get("full"):
            continue
        fields = r.get("f") or {}
        if statblock.parse(fields, r["full"]).get("wounds") is not None:
            continue
        if r["book"] not in pdfs:
            pdfs[r["book"]] = _book_pdf(r["book"])
        pdf = pdfs[r["book"]]
        if pdf is None:
            continue
        if pdf not in docs:
            doc = fitz.open(str(pdf))
            docs[pdf] = (doc, [re.sub(r"\s+", " ", p.get_text()).casefold() for p in doc])
        doc, texts = docs[pdf]
        k = row_key(r["fam"], r["book"], r["name"])
        if k in CLIPS:
            page, rect = CLIPS[k]
            text = doc[page - 1].get_text("text", clip=fitz.Rect(*rect), sort=True).strip()
            # The box sets Wounds and Total TB flush right on the Movement and
            # Armour lines; move them to lines of their own after the block so
            # a wrapped Armour field reads as one field.
            right = re.findall(r"[ \t]{3,}((?:Wounds|Total TB)\s*:\s*\d+)", text)
            text = re.sub(r"[ \t]{3,}(?:Wounds|Total TB)\s*:\s*\d+", "", text) + "".join(
                "\n" + x for x in right)
            if _same_creature(fields, text) and re.search(r"Wounds\s*:?\s*\d+", text):
                found[k] = _source_repair.entry(
                    r["full"], text, f"{_source_repair.relative(pdf)} page {page} (text layer, "
                    f"profile box {rect})")
            continue
        name = re.sub(r"\s+", " ", r["name"]).strip().casefold()
        for i, page in enumerate(doc):
            if name not in texts[i]:
                continue
            if "wounds" not in texts[i] and (i + 1 >= len(doc) or "wounds" not in texts[i + 1]):
                continue
            for j in (i, i + 1):
                if j < len(doc) and (pdf, j) not in ordered:
                    ordered[pdf, j] = _reading_lines(doc[j])
            lines = ordered[pdf, i] + ordered.get((pdf, i + 1), [])
            hit = None
            for n, ln in enumerate(lines):
                if ln.casefold().startswith(name):
                    run = _profile_run(lines, n)
                    text = "\n".join(run)
                    if _same_creature(fields, text) and re.search(r"\bWounds\s*:?\s*\d+", text):
                        hit = text
                        break
            if hit:
                k = row_key(r["fam"], r["book"], r["name"])
                found[k] = _source_repair.entry(
                    r["full"], hit, f"{_source_repair.relative(pdf)} page {i + 1} (text layer)")
                break
    _source_repair.save(NAME, found)
    return found


# ---------------------------------------------------------------------------
# Prose families: the committed translation table
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def rules_table():
    if not RULES.exists():
        return {}
    raw = json.loads(RULES.read_text(encoding="utf8"))
    return {row_key(*k.split("|", 2)): dict(v, label=k) for k, v in raw.items()}


_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b, ast.FloorDiv: lambda a, b: a // b}


def _arith(text, params):
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.Name):
            return int(params[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in FUNCTIONS and not node.keywords):
            return FUNCTIONS[node.func.id](*(ev(a) for a in node.args))
        raise ValueError("unsupported template expression " + text)
    return ev(ast.parse(text, mode="eval"))


def threshold(pr, wpb, target):
    """Dark Heresy (1st edition) manifestation: the Power Roll is Psy Rating
    d10 plus Willpower Bonus against the power's Threshold. Returned as the d20
    check modifier against DC 15 with the same success chance (idioms)."""
    dist = {0: 1.0}
    for _ in range(max(1, pr)):
        nxt = {}
        for total, p in dist.items():
            for face in range(1, 11):
                nxt[total + face] = nxt.get(total + face, 0) + p / 10
        dist = nxt
    chance = sum(p for total, p in dist.items() if total + wpb >= target)
    return int(round(chance * 20)) - (21 - idioms.REFERENCE_DC)


def focus(wp, pr, modifier):
    """Focus Power Test (Rogue Trader, Deathwatch, Black Crusade, Only War):
    Willpower plus 5 x Psy Rating plus the power's difficulty, as the d20 check
    modifier against DC 15 (idiom table)."""
    return (wp + 5 * pr + modifier) // 5 - (21 - idioms.REFERENCE_DC)


FUNCTIONS = {"threshold": threshold, "focus": focus, "feet": lambda m: idioms.feet(m),
             "half": lambda x: x // 2, "min": min}


TEMPLATE_DICE = re.compile(r"^=\{(.+?)\}d(\d+)(?:\{(.+?)\})?$")


EMBEDDED = re.compile(r"\$([a-z_]+)")


def instantiate(value, params):
    """Fill a rule template. ``"$x"`` is a parameter; ``"test.$kind"`` a
    string with a parameter inside; ``"={expr}"`` an integer expression over
    parameters; ``"={n}dF{b}"`` a dice string with expression count and bonus
    (``"={2*pr}d10"``, ``"={2}d10{2*pr}"``). ``{"$tiers": {"from": a, "upto":
    expr, "effects": [...]}}`` is a list of degree tiers, one per k from a to
    the expression's value (at least a), each tier's effects filled with the
    parameter ``k`` as well: an Overbleed or Degrees of Success step that the
    power's own numbers bound."""
    if isinstance(value, dict) and set(value) == {"$tiers"}:
        spec = value["$tiers"]
        start = spec.get("from", 1)
        upto = max(start, _arith(spec["upto"][2:-1], params) if isinstance(spec["upto"], str)
                   else spec["upto"])
        return [dict(min=k, effects=instantiate(copy.deepcopy(spec["effects"]), dict(params, k=k)))
                for k in range(start, min(upto, 100) + 1)]
    if isinstance(value, dict):
        return {k: instantiate(v, params) for k, v in value.items()}
    if isinstance(value, list):
        out = []
        for v in value:
            if isinstance(v, dict) and set(v) == {"$repeat"}:
                # {"$repeat": {"times": expr, "effects": [...]}}: the effects
                # written ``times`` times in place (one Overbleed bolt per
                # step, each with its own test).
                spec = v["$repeat"]
                times = instantiate(spec["times"], params)
                for _ in range(max(0, min(times, 100))):
                    out.extend(instantiate(copy.deepcopy(spec["effects"]), params))
            else:
                out.append(instantiate(v, params))
        return out
    if isinstance(value, str) and value.startswith("$"):
        return params[value[1:]]
    if isinstance(value, str) and "$" in value and not value.startswith("="):
        return EMBEDDED.sub(lambda m: str(params[m[1]]), value)
    if isinstance(value, str) and value.startswith("="):
        m = TEMPLATE_DICE.match(value)
        if m:
            n = _arith(m[1], params)
            b = _arith(m[3], params) if m[3] else 0
            if n < 1:
                raise ValueError("template gives no dice " + value)
            return f"{n}d{m[2]}" + (f"{b:+d}" if b else "")
        if value.startswith("={") and value.endswith("}"):
            return _arith(value[2:-1], params)
    return value


# Defaults a sample compile uses to validate a template (a Psy Rating 3
# psyker with Willpower 40, a Space Marine-grade sheet).
SAMPLE = dict(pr=3, wp=40, ws=40, bs=40, sb=4, tb=4, wpb=4, wsb=4, bsb=4, accuracy=4,
              dice="2d10", bonus=6, max_range=100, kind="fear", skill="awareness", ag=40, agb=4,
              per=40, perb=4, t=40, s=40, fel=40, felb=4, intb=4, sense="sight", ag10=4,
              n=4, presence=dict(range_ft=66, modifier=-10, tests=["wp"], enemies=False), kin="ork",
              instinct="feed", synapse=131, pain=13)


def _validate(rule, pools=()):
    abilities = _scripts("abilities")
    pools = {k: {"max": 9} for k in (rule.get("cost") or {})} | {k: {"max": 9} for k in pools}
    for e in rule["effects"]:
        abilities.validate_effect(e, pools)
    unknown = set(rule) - abilities.KEYS
    if unknown:
        raise ValueError("unknown rule keys " + str(unknown))
    if rule.get("time") not in abilities.TIMES:
        raise ValueError("invalid time " + str(rule.get("time")))


def compile_entry(family, name, book=None, **params):
    """(rule, receipt) for a translated talent or psychic power. ``params``
    fill the entry's declared parameters (Psy Rating ``pr`` and so on)."""
    entry = _entry(family, book, name)
    if entry is None:
        raise KeyError(f"no translated {family} {name}")
    if "rule" not in entry:
        raise Unsupported(entry.get("gap", "untranslated"))
    missing = [p for p in entry.get("params", []) if p not in params]
    if missing:
        raise ValueError("missing parameters " + ", ".join(missing))
    rule = instantiate(copy.deepcopy(entry["rule"]), params)
    _validate(rule)
    receipt = dict(source=entry["label"], sha256=entry["sha256"], kind=entry.get("kind"),
                   idiom=FIXTURE_LABEL)
    if entry.get("omitted"):
        receipt["omitted"] = list(entry["omitted"])
    if entry.get("text_sha256"):
        # The rule read from the book's own text (private OCR), pinned here.
        receipt["text_source"] = entry["text_source"]
        receipt["text_sha256"] = entry["text_sha256"]
    return rule, receipt


def _entry(family, book, name):
    table = rules_table()
    hit = table.get(row_key(family, book, name))
    if hit is None and book is None:
        hits = [v for k, v in table.items() if k.startswith(family + "|") and k.endswith("|" + fold(name))]
        hit = hits[0] if hits else None
    return hit


# ---------------------------------------------------------------------------
# Codex rows
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _result(family, book, name):
    """(converted, gap) for one Codex row of the four families."""
    try:
        if family == "wh40krp_adversary":
            if row_key(family, book, name) in hand.BLOCKED:
                return False, hand.BLOCKED[row_key(family, book, name)]
            entry = adversaries().get(row_key(family, book, name))
            if entry is None:
                return False, "source: no full-text stat block in the export"
            card, _ = creature_card(entry)
            _validate_card(card)
            report, _ = creature_report(row_key(family, book, name), reviewed=True)
            if not report["ready"]:
                return False, "invalid card: " + "; ".join(map(str, report["errors"]))[:120]
            return True, None
        if family == "wh40krp_weapon":
            w = weapon_index().get(row_key(family, book, name))
            if w is None:
                return False, "source: not in reference/wh40krp_weapon_index.json"
            compile_weapon(name, characteristic=40, book=book, strength_bonus=SAMPLE["sb"])
            return True, None
        entry = _entry(family, book, name)
        if entry is None:
            return False, "untranslated"
        if "rule" not in entry:
            return False, entry.get("gap") or "untranslated"
        compile_entry(family, name, book, **{p: SAMPLE[p] for p in entry.get("params", [])})
        return True, None
    except Unsupported as exc:
        return False, exc.tag
    except (ValueError, KeyError) as exc:
        return False, "invalid rule: " + str(exc)


def _validate_card(card):
    for rule in card["abilities"].values():
        _validate(rule)


def codex_converted(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return False
    return _result(family, book, name)[0]


def codex_gap(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return None
    return _result(family, book, name)[1]


def codex_rows():
    """(family, book, name) of every row in the tracked Codex registry."""
    rule_sources = _scripts("rule_sources")
    for r in rule_sources.registry():
        if r["fam"] in FAMILIES:
            yield r["fam"], r["book"], r["name"]


def report(rows=None):
    counts, gaps, examples = Counter(), Counter(), {}
    for family, book, name in rows if rows is not None else codex_rows():
        ok, gap = _result(family, book, name)
        counts[family, ok] += 1
        if not ok:
            tag = f"{family}: {gap}"
            gaps[tag] += 1
            examples.setdefault(tag, [])
            if len(examples[tag]) < 3:
                examples[tag].append(name)
    return counts, gaps, examples


def markdown(rows=None):
    counts, gaps, examples = report(rows)
    lines = ["| Family | Rows | Converted |", "|---|---:|---:|"]
    for family in FAMILIES:
        n = counts[family, True] + counts[family, False]
        lines.append(f"| {family} | {n} | {counts[family, True]} |")
    lines += ["", "| Gap | Rows | Examples |", "|---|---:|---|"]
    for tag, n in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {tag} | {n} | {'; '.join(examples[tag])} |")
    return "\n".join(lines)


def check_receipts(rows):
    """Rows whose full text no longer matches a committed sha256."""
    bad = []
    table = rules_table()
    for r in rows:
        if r["fam"] not in FAMILIES or not r.get("full"):
            continue
        k = row_key(r["fam"], r["book"], r["name"])
        entry = adversaries().get(k) if r["fam"] == "wh40krp_adversary" else table.get(k)
        if entry and entry.get("sha256") != digest(r["full"]):
            bad.append(k)
    return bad


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--build", type=Path, help="rewrite adversaries.json from the private export")
    p.add_argument("--check", type=Path, help="verify committed sha256 receipts against the export")
    p.add_argument("--repair", type=Path, help="find PDF-text repairs for blocks that lost Wounds")
    p.add_argument("--books", action="store_true",
                   help="read the blocks the Codex has no row for from the owner's PDFs "
                        "and rewrite book_blocks.json")
    p.add_argument("--vehicles", action="store_true",
                   help="check the vehicle profiles against the owner's PDFs and rewrite "
                        "vehicles.json")
    args = p.parse_args(argv)
    rule_sources = _scripts("rule_sources")
    if args.repair:
        found = repair(args.repair)
        print(f"repaired {len(found)} (store {_source_repair.path(NAME)})")
    if args.books:
        found = read_book_blocks()
        BOOK_BLOCKS.write_text(json.dumps(build_book_blocks(found), indent=1, ensure_ascii=False)
                               + "\n", encoding="utf8")
        for cached in (book_blocks, creature_names, tabletop_units, tabletop_names, tabletop_gaps):
            cached.cache_clear()
        print(f"read {len(found)} of {len(tabletop.BOOK_BLOCKS)} book blocks "
              f"(store {_source_repair.path(BOOKS)})")
    if args.vehicles:
        found = read_vehicle_pages()
        VEHICLE_DATA.write_text(json.dumps(build_vehicles(found), indent=1, ensure_ascii=False) + "\n",
                                encoding="utf8")
        for cached in (vehicle_profiles, vehicle_names, tabletop_units, tabletop_names, tabletop_gaps):
            cached.cache_clear()
        print(f"read {len(found)} of {len(vehicles.VEHICLES)} vehicle profiles "
              f"(store {_source_repair.path(VEHICLE_PAGES)})")
    if args.build:
        rows = list(rule_sources.exported(args.build))
        ADVERSARIES.write_text(json.dumps(build_adversaries(rows), indent=1, ensure_ascii=False)
                               + "\n", encoding="utf8")
        adversaries.cache_clear()
    if args.check:
        bad = check_receipts(rule_sources.exported(args.check))
        print(f"{len(bad)} receipt mismatches" + (": " + ", ".join(bad[:20]) if bad else ""))
        return 1 if bad else 0
    print(markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
