"""Codex converter for rows whose text was recovered from the OCR'd sourcebooks.

Scope: rows of the private Codex export marked ``"text_source":
"recovered"`` (rows that had no text before the recovery merge), in six
families. Rows that already had text are converted by other modules; a
recovered row whose (family, book, name) is shared with such a row is left to
them and kept out of the table. One exception: the texted prestige_class rows
of the Dragon Magazine Prestige Class Compendium, which no other converter
reads, are carded here too (texted_rows), from their Markdown level table.

* ``ad2e_monster`` (AD&D 2e Planescape appendices). The harvested fields go
  through the engine's own AD&D 2e intake (scripts/conversion.py compile_row,
  layout examples/characters/editions/adnd2-monster.layout.json) with a fused
  overlay computed from the fields: AC = 20 - descending AC and attack total =
  20 - THAC0 (the sheets.py ``ascending_ac`` / ``ascending_total``
  suggestions, which give exactly the 2e hit chance), the listed damage dice,
  and labelled fixtures for hit points, saves and speed (FIXTURE_ADND2). A
  stated value with a parenthesised qualifier ('13 (see below)') cards the
  value; a row of size variants ('8, 12 or 16' HD, THAC0 per HD band) cards
  the smallest variant; '+1 hp/HD' damage adds that variant's HD; the rest is
  listed under omitted.
* ``whfb_wargame`` and ``wh40k_wargame``: the unit profile becomes a fight
  card under FIXTURE_TABLETOP_LABEL (the rates of the codex-warhammer_other
  branch, so a profile gets one card whichever converter reads it). A profile
  value that is missing or random is a gap, never a neutral stand-in; a 40K
  profile with no M column (3rd-5th edition) moves 30 ft, labelled.
* ``terms_and_affixes``: a D&D 3.5 weapon or armour special ability becomes a
  patch the engine already reads (a damage rider on a weapon profile, a card
  ``resistance`` entry, or a competence bonus on one skill as an initial
  ``skill.<name>`` modifier: Shadow, Silent Moves, Slick), with its number
  read from the recovered text;
  Keen doubles the profile's threat range (its ``critical`` face); Flaming,
  Icy and Shocking Burst add their critical-hit dice per step of the
  multiplier (abilities CRIT_RIDERS). Every other
  ability and every GURPS 4e power modifier gets the primitive it lacks.
* ``prestige_class``: the class chassis in the shape of character_state.CLASSES
  (hit die, base attack and save progressions, skill points, levels), read
  from the OCR'd level table under the class's own heading and kept only when
  at least three rows fit one PH progression per column (progression() gives
  the values at a level). Class features and spellcasting are not carded.
  A texted compendium row's Markdown table ("| 1st | +1 | +2 | +0 | +0 |")
  is read the same way (markdown_progression). Where every scan of a level
  table is damaged, or the export holds no text for the class at all
  (blank_rows), the table is read by hand from the rendered page and loaded
  into the private repair store with ``--hand EXPORT FILE...`` (HAND); a
  class a person read and found off the PH progressions, or split into
  variants, keeps that person's reason (data/codex_recovered_other/
  hand_gaps.json, committed: short wording and the row's sha256 only).
* ``teatd_realm``: no row compiles; each gets its gap.

The Codex text is private. The committed table (data/codex_recovered_other/
rules.json) holds engine values and sha256 receipts only. It is regenerated
from the export with

    python scripts/importers/codex_recovered_other.py --build [--export PATH]

and checked with ``--check``. Without the export everything runs from the
committed table.
"""

import argparse
import copy
import hashlib
import importlib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import _source_repair
else:  # pragma: no cover - script use
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _source_repair

NAME = "codex_recovered_other"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "codex_recovered_other"
TABLE = DATA / "rules.json"
HAND_GAPS = DATA / "hand_gaps.json"
# A level table read by hand from the page image lives in the private repair
# store (_source_repair) under a source that begins with HAND.
HAND = "hand correction"
DRAGON_PDF = "Dragon Magazine/Dragon Magazine - Prestige Class Compendium Issues 274-353.pdf"
EXPORT = Path(os.environ.get("CODEX_EXPORT",
                             ROOT.parent / "private" / "codex-build" / "engine_data.json"))
FAMILIES = ("ad2e_monster", "prestige_class", "terms_and_affixes", "teatd_realm",
            "whfb_wargame", "wh40k_wargame")
SUFFIX = {"ad2e_monster": "ad2e", "whfb_wargame": "whfb", "wh40k_wargame": "wh40k"}


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag


def _scripts(name):
    if __package__ and __package__.startswith("scripts."):
        return importlib.import_module("scripts." + name)
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    return importlib.import_module(name)


def sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest() if text else None


def fields_sha(f):
    return hashlib.sha256(json.dumps(f, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


# --------------------------------------------------------------------------
# AD&D 2e monsters
# --------------------------------------------------------------------------

FIXTURE_ADND2 = dict(
    ac="20 - descending AC (sheets.py ascending_ac, ac_base 20); a parenthesised "
    "second AC is not carded",
    attack="20 - THAC0 on every listed attack (sheets.py ascending_total); no "
    "iterative penalty",
    hp="average of HD d8 plus the listed bonus, floored; a row stating hit points uses them",
    saves="(20 - THAC0) // 3 on each save (3.5 poor progression on the attack total)",
    speed="movement rate x 2.5 ft, to the nearest 5 (MV 12 = 30 ft); first rate only",
    other="touch AC 10, initiative 0, DR 0, SR 0, no hybrid parry (AC only)",
)
FIXTURE_ADND2_LABEL = (
    "fixture: AD&D 2e to d20 with AC 20-AC and attack 20-THAC0 (the same hit chance), "
    "average HD d8 hit points, saves (20-THAC0)//3, speed MV x2.5 ft; not an owner ruling")
DIE = re.compile(r"^(\d+)d(\d+)(?:\s*([+-])\s*(\d+))?$")
NIL = {"", "nil", "none", "n/a", "-"}


def _dice(part):
    m = DIE.match(part.strip())
    if not m:
        return None
    n, s, sign, add = m.groups()
    bonus = int(add or 0) * (-1 if sign == "-" else 1)
    return f"{int(n)}d{int(s)}", bonus


def adnd2_attacks(count_text, damage_text):
    """[(dice, bonus)] for one routine, and notes on what is left out."""
    notes = []
    alts = re.split(r"\s+or\s+", (damage_text or "").strip())
    counts = re.split(r"\s+or\s+", (count_text or "").strip())
    for i, alt in enumerate(alts):
        parts = [p for p in re.split(r"\s*/\s*|\s*,\s*|\s+and\s+", alt) if p]
        read = []
        for p in parts:
            times = re.match(r"^(.*?)\s*\(x(\d+)\)$", p)  # '1d6 (x4)': four attacks
            die = _dice(times[1] if times else p)
            read += [die] * (int(times[2]) if times else 1)
        if parts and all(read):
            if len(alts) > 1:
                notes.append("alternative attack routines (\"or\") not carded")
            count = counts[i] if i < len(counts) else counts[0]
            if len(read) == 1 and count.strip().isdigit() and int(count) > 1:
                read = read * int(count)
            elif count.strip().isdigit() and int(count) != len(read):
                raise Unsupported("source: attack count and damage list disagree")
            return read, notes
    if re.search(r"weapon", damage_text or "", re.I):
        raise Unsupported("needs primitive: attack by wielded weapon (no damage dice listed)")
    raise Unsupported("source: damage not a dice list")


def adnd2_hp(text):
    t = (text or "").strip()
    m = re.match(r"^(\d+)\s*hp$", t, re.I)
    if m:
        return int(m[1])
    m = re.match(r"^(\d+)(?:\s*\+\s*(\d+))?$", t)
    if m:
        return max(1, (int(m[1]) * 9) // 2 + int(m[2] or 0))
    raise Unsupported("source: hit dice not a fixed value")


QUALIFIED = re.compile(r"^(\d+(?:\s*\+\s*\d+)?)\s*\(([^)]*)\)$")
BAND = re.compile(r"(\d+)\s*\((\d+)(?:-(\d+))?\s*HD\)")
HD_LIST = re.compile(r"^(\d+)(?:\s*-\s*(\d+)|(?:\s*,\s*\d+)*\s+or\s+\d+)$")
PER_HD = re.compile(r"\+\s*1\s*hp\s*/\s*HD", re.I)


def adnd2_base(text, field):
    """(value text, omitted note or None) for a THAC0 or hit dice entry that is
    a fixed value followed by one parenthesised qualifier ('13 (see below)',
    '3 (king 10)'): the stated value is carded, the qualifier is not."""
    m = QUALIFIED.match((text or "").strip())
    if not m:
        return (text or "").strip(), None
    return m[1], f"{field} qualifier in parentheses (described in the text) not carded"


def adnd2_variants(f):
    """{'thac0', 'hit_dice', 'hd', 'note'} for a row that lists size variants
    ('8, 12 or 16' hit dice with '13 (8 HD), 9 (12 HD), 5 (16 HD)' THAC0): the
    smallest listed variant is carded with the THAC0 of its band. None when the
    row is not of that shape."""
    hd_text = (f.get("hit_dice") or "").strip()
    thac0_text = (f.get("thac0") or "").strip()
    hd = HD_LIST.match(hd_text)
    bands = BAND.findall(thac0_text)
    if not hd or not bands or BAND.sub("", thac0_text).strip(" ,") != "":
        return None
    low = int(hd[1])
    for value, lo, hi in bands:
        if int(lo) <= low <= int(hi or lo):
            return dict(thac0=value, hit_dice=str(low), hd=low,
                        note=f"size variants above {low} HD ({hd_text} HD) not carded")
    raise Unsupported("source: no THAC0 band for the smallest listed hit dice")


def adnd2_read(f):
    """(THAC0, hit dice text, leading hit dice number or None, omitted notes):
    the values carded for a row, after size variants and qualifiers."""
    variant = adnd2_variants(f)
    if variant:
        return variant["thac0"], variant["hit_dice"], variant["hd"], [variant["note"]]
    thac0, note = adnd2_base(f.get("thac0"), "THAC0")
    hd_text, hd_note = adnd2_base(f.get("hit_dice"), "hit dice")
    if not thac0.isdigit():
        raise Unsupported("source: THAC0 not a fixed value")
    lead = re.match(r"\d+", hd_text)
    return thac0, hd_text, int(lead[0]) if lead else None, [n for n in (note, hd_note) if n]


def adnd2_intake(f):
    """The fields the adnd2-monster layout reads, as carded."""
    thac0, hd_text, _, _ = adnd2_read(f)
    return dict(thac0=thac0, hit_dice=hd_text)


def adnd2_overlay(f):
    """(overlay, omitted, actor) for an AD&D 2e monster's fields."""
    ac_text = (f.get("armor_class") or "").strip()
    m = re.match(r"^(-?\d+)(\s*\([^)]*\))?$", ac_text)
    loc = re.match(r"^(-?\d+),\s*([a-z]+)\s+(-?\d+)$", ac_text)
    if not m and not loc:
        raise Unsupported("source: armor class not a fixed value")
    descending = int((m or loc)[1])
    omitted = []
    if m and m[2]:
        omitted.append("parenthesised alternate armor class")
    if loc:
        omitted.append(f"armor class of one body part ({loc[2]}) not carded")
    thac0, hd_text, hd, notes = adnd2_read(f)
    omitted += notes
    total = 20 - int(thac0)
    hp = adnd2_hp(hd_text)
    count_text = (f.get("no_of_attacks") or "").strip()
    if not re.search(r"\d", count_text):  # 'Special', 'Varies': no count stated
        raise Unsupported("source: number of attacks not a fixed value")
    damage_text = f.get("damage_attack") or ""
    if PER_HD.search(damage_text):
        if hd is None:
            raise Unsupported("source: damage per hit die without a fixed hit dice")
        damage_text = PER_HD.sub(f"+{hd}", damage_text)
    attacks, notes = adnd2_attacks(count_text, damage_text)
    omitted += notes
    mv = re.match(r"^\D*?(\d+)", f.get("movement") or "")
    if not mv or int(mv[1]) < 1:
        raise Unsupported("source: no movement rate")
    speed = max(5, int(int(mv[1]) * 2.5 / 5 + 0.5) * 5)
    if not re.fullmatch(r"\d+", (f.get("movement") or "").strip()):
        omitted.append("movement modes beyond the first rate")
    for field, label in (("special_attacks", "special attacks"),
                         ("special_defenses", "special defenses"),
                         ("magic_resistance", "magic resistance (2e MR is not 3.5 SR)")):
        if (f.get(field) or "").strip().casefold() not in NIL:
            omitted.append(label)
    effects = []
    for dice, bonus in attacks:
        effects.append(dict(op="profile", accuracy=total, dice=dice, bonus=bonus))
    abilities = {}
    if len(effects) == 1:
        abilities["Attack"] = dict(time="main", effects=effects)
    elif all(e == effects[0] for e in effects):
        abilities[f"Attack ({len(effects)} attacks)"] = dict(
            time="main", full_round=True, effects=[dict(effects[0], offsets=[0] * len(effects))])
        abilities["Attack"] = dict(time="main", effects=[effects[0]])
    else:
        abilities[f"Full attack ({len(effects)} attacks)"] = dict(
            time="main", full_round=True, effects=effects)
        seen = set()
        for k, e in enumerate(effects, 1):
            label = f"Attack {k} ({e['dice']}{'+' if e['bonus'] > 0 else ''}"\
                    f"{e['bonus'] if e['bonus'] else ''})"
            if (e["dice"], e["bonus"]) not in seen:
                seen.add((e["dice"], e["bonus"]))
                abilities[label] = dict(time="main", effects=[e])
    poor = total // 3
    overlay = {
        "reviewed": True,
        "status": "AD&D 2e stat block conversion",
        "scope": "AC, THAC0, hit dice, attacks and damage under the labelled fixture; "
        "special attacks, special defenses and magic resistance are listed under omitted.",
        "hp": hp, "max_hp": hp, "ac": 20 - descending, "touch": 10, "dr": 0, "sr": 0,
        "defense": 0, "initiative": 0, "bab": total,
        "saves": {"fort": poor, "ref": poor, "will": poor},
        "abilities": abilities,
        "omitted": omitted,
        "notes": [FIXTURE_ADND2_LABEL, f"AD&D 2e AC {descending}, THAC0 {thac0}"],
    }
    return overlay, dict(speed=speed)


INTAKE = ("thac0", "hit_dice")  # the fields the adnd2-monster layout reads besides name


def adnd2_compile(name, f, overlay):
    conversion = _scripts("conversion")
    row = {k: f.get(k) for k in INTAKE}
    row["name"] = name
    return conversion.compile_row("adnd2", row, copy.deepcopy(overlay))


# --------------------------------------------------------------------------
# Warhammer wargame profiles (rates shared with codex_warhammer_other)
# --------------------------------------------------------------------------

FIXTURE_TABLETOP_LABEL = (
    "Warhammer Fantasy profile by the translator's WFB tables; not in the tables: armour "
    "save n+ as AC +2(7-n), a hand weapon at the model's S")
STEPS = ["1d4", "1d4", "1d6", "1d8", "1d10", "1d12", "2d8", "2d10", "2d12"]


def _score(c):
    return 10 + (c - 30) // 5


def _mod(c):
    return (_score(c) - 10) // 2


def _bab(skill):
    return max(0, (skill - 25) // 5)


FIELDS = ("M", "WS", "BS", "S", "T", "W", "I", "A", "Ld")


def parse_profile(text):
    """{field: value} from an 'M 4 WS 3 ...' profile line. Second-edition rows
    whose column labels were lost ('c1 4 c2 3 ...') read as M WS BS S T W I A
    Ld when there are exactly nine columns (or ten with Ld 10 split in two)."""
    tokens = (text or "").split()
    if tokens and re.fullmatch(r"c\d+", tokens[0]):
        values = tokens[1::2]
        if len(values) == 10 and values[8:] == ["1", "0"]:
            values = values[:8] + ["10"]
        if len(values) != 9:
            raise Unsupported("source: unlabelled profile columns (not the nine of M to Ld)")
        return dict(zip(FIELDS, values))
    return {tokens[i]: tokens[i + 1] for i in range(0, len(tokens) - 1, 2)}


def tabletop_card(f, system, name=None, book=None):
    """(card, actor) for a recovered Warhammer Fantasy Battle profile row, by
    the one converter that applies the translator's WFB tables
    (codex_warhammer_other_lib.statblock.tabletop_card). A 40K tabletop
    profile is not a conversion source there."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    shared = importlib.import_module("codex_warhammer_other_lib.statblock")
    try:
        card, _gaps, actor = shared.tabletop_card(
            dict(f=f, full=f.get("full"), name=name, book=book), system)
    except shared.Unsupported as exc:
        raise Unsupported(str(exc)) from None
    card["reviewed"] = True
    card["notes"] = [FIXTURE_TABLETOP_LABEL, *card["notes"]]
    return card, actor


# --------------------------------------------------------------------------
# Terms and affixes
# --------------------------------------------------------------------------

# D&D 3.5 weapon special abilities that add an energy rider on every hit.
RIDERS = {"Flaming": "fire", "Frost": "cold", "Shock": "electricity"}
# D&D 3.5 weapon special abilities whose critical-hit dice the engine adds
# (abilities CRIT_RIDERS): dice per step of the weapon's critical multiplier,
# read from the row (x2 and x3 must both read). The base ability's own rider
# (Flaming, Frost, Shock) is that row's: a burst weapon carries both affixes.
BURSTS = {"Flaming Burst": "fire", "Icy Burst": "cold", "Shocking Burst": "electricity"}
# Aligned abilities (abilities ALIGNED_DICE, owner ruling 2026-12-09: added
# before DR): (the alignment the extra dice hit, the alignment the weapon
# counts as against DR), both read from the row.
ALIGNED = {"Holy": ("evil", "good"), "Unholy": ("good", "evil"),
           "Axiomatic": ("chaotic", "lawful"), "Anarchic": ("lawful", "chaotic")}
# Armour special abilities that give energy resistance.
RESISTS = {"Acid Resistance": "acid", "Cold Resistance": "cold",
           "Electricity Resistance": "electricity", "Fire Resistance": "fire",
           "Sonic Resistance": "sonic"}
# The primitive each other DMG ability needs.
DMG_GAPS = {
    "Bane": "needs primitive: creature-type-conditional attack and damage bonus",
    "Brilliant Energy": "needs primitive: ignore armor and shield AC bonuses",
    "Dancing": "needs primitive: autonomous animated weapon",
    "Animated": "needs primitive: autonomous animated shield",
    "Defending": "needs primitive: transfer of enhancement bonus to AC",
    "Disruption": "needs primitive: creature-type-conditional save-or-destroy on hit",
    "Distance": "needs primitive: range increment multiplier",
    "Thundering": "needs primitive: condition on a confirmed critical hit (deafened, Fortitude DC 14)",
    "Ghost Touch": "needs primitive: incorporeal miss chance",
    "Ki Focus": "needs primitive: monk ki attacks through a weapon",
    "Merciful": "needs primitive: lethal damage converted to nonlethal",
    "Mighty Cleaving": "needs primitive: extra Cleave attack",
    "Returning": "needs primitive: thrown weapon returning to the thrower",
    "Seeking": "needs primitive: ignore ranged miss chance",
    "Speed": "needs primitive: extra attack at full bonus in a full attack",
    "Spell Storing": "needs primitive: stored spell released on hit",
    "Throwing": "needs primitive: melee weapon thrown with a range increment",
    "Vorpal": "needs primitive: severing on a natural 20 confirmed critical",
    "Wounding": "needs primitive: Constitution damage (bleed) on hit",
    "Arrow Catching": "needs primitive: deflection AC against ranged attacks only",
    "Arrow Deflection": "needs primitive: deflect one ranged attack per round",
    "Bashing": "needs primitive: shield bash damage as a larger weapon",
    "Blinding": "needs primitive: blinding flash with a Reflex save",
    "Etherealness": "needs primitive: ethereal state",
    "Fortification": "needs primitive: percentage chance to negate critical hits",
    "Glamered": "needs primitive: disguised appearance (no combat effect)",
    "Reflecting": "needs primitive: spell reflection",
    "Spell Resistance": "source: value varies with the armor's variant (no single SR in the row)",
    "Undead Controlling": "needs primitive: control undead",
    "Wild": "needs primitive: armor bonus kept in wild shape",
}
ENERGY = ("acid", "cold", "electricity", "fire", "sonic")
# Armour special abilities that give a competence bonus on one skill: the
# engine's skill modifier (abilities MODS "skill.<name>", D35E skill keys,
# skill_check.SKILL_NAMES). The armour check penalty they keep is the sheet's.
SKILL_AFFIXES = {"Shadow": ("hide", "Hide"), "Silent Moves": ("move_silently", "Move Silently"),
                 "Slick": ("escape_artist", "Escape Artist")}


def _flat(text):
    return " ".join((text or "").split())


def _energy(word, expected):
    return word.casefold()[:5] == expected[:5]


def dmg_affix(name, full):
    """(patch, kind) for a DMG special ability, or Unsupported."""
    text = _flat(full)
    if name in RIDERS:
        kind = RIDERS[name]
        m = re.search(r"deals an extra (\d+d\d+) points?\.? of (\w+) damage", text)
        if not m or not _energy(m[2], kind):
            raise Unsupported("source: extra damage dice unreadable in the recovered text")
        return {"riders": [{"kind": kind, "value": m[1]}]}, "weapon"
    if name in BURSTS:
        kind = BURSTS[name]
        one = re.search(r"extra 1d(\d+) points?\.? of (\w+) damage", text)
        two = re.search(r"add an extra 2d(\d+) points?\.? of (\w+) damage\s+instead", text)
        if not (one and two and one[1] == two[1] and _energy(one[2], kind) and _energy(two[2], kind)):
            raise Unsupported("source: critical-hit dice unreadable in the recovered text")
        return {"crit_riders": [{"kind": kind, "value": "1d" + one[1], "per_multiplier": True}]}, "weapon"
    if name in ALIGNED:
        against, counts = ALIGNED[name]
        # "2dé" is the OCR of 2d6 in the Axiomatic row.
        m = re.search(r"extra\s+(\d)d[6é]\s+points?\.?\s+of\s+damage[\s|.]*against\s+all\s+of[\s|]*"
                      r"(\w+)\s+alignment", text)
        if not m or m[2].casefold() != against:
            raise Unsupported("source: extra damage dice unreadable in the recovered text")
        aligned = re.search(r"bypasses\s+the\s+cor", text) is not None
        patch = {"aligned_dice": [{"alignments": [against], "value": m[1] + "d6"}]}
        if aligned:
            patch["overcomes"] = [counts]
        return patch, "weapon"
    if name == "Vicious":
        # abilities EXTRA_DICE (owner ruling 2026-12-09: untyped dice before
        # DR) and an on_hit energy effect without a target, on the wielder.
        # "(2d6" and "idé" are the OCR of 2d6 and 1d6 in the DMG row.
        m = re.search(r"extra\s*\(?\s*(\d)d6\s+points\s+of\s+damage\s+to\s+the\s+opponent\s+and\s+"
                      r"(?:1|i)d[6é]\s+poi\w+\s+of\s+damage\s+to\s+the\s+wielder", text)
        if not m:
            raise Unsupported("source: extra damage dice unreadable in the recovered text")
        return {"extra_dice": [{"value": m[1] + "d6"}],
                "on_hit": [{"op": "energy", "kind": "untyped", "value": "1d6", "bypass": True}]}, "weapon"
    if name == "Keen":
        # The weapon profile's threat range ('critical', the lowest threatening
        # d20 face) widens to twice its width: 19-20 becomes 17-20.
        if not re.search(r"doubles\s+the\s+threat\s*range", text):
            raise Unsupported("source: threat range multiplier unreadable in the recovered text")
        return {"threat_multiplier": 2}, "weapon"
    if name in RESISTS:
        kind = RESISTS[name]
        head = re.split(r"\bImproved\s*:", text, maxsplit=1)[0]
        m = re.search(r"absorbs\s*\|?\s*the\s+fir\w*\s+(\d+)\s+points\.?\s+of\s+(\w+)", head)
        if not m or not _energy(m[2], kind):
            raise Unsupported("source: resistance value unreadable in the recovered text")
        return {"resistance": {kind: int(m[1])}}, "armor"
    if name in SKILL_AFFIXES:
        # The base ability's bonus, before its Improved and Greater variants.
        skill, label = SKILL_AFFIXES[name]
        head = re.split(re.escape(name) + r",\s*Improved\s*:", text, maxsplit=1)[0]
        m = re.search(rf"\+\s*(\d+)\.?\s*compe-?\s*tence\s+bonus[\W_]+(?:on|to)[\W_]+(?:its\s+)?"
                      rf"(?:wear\S*\s+)?{label}\s+checks", head)
        if not m:
            raise Unsupported("source: skill bonus unreadable in the recovered text")
        return {"skills": {skill: int(m[1])}}, "armor"
    raise Unsupported(DMG_GAPS.get(name, "needs primitive: unlisted DMG special ability"))


def gurps_modifier_gap(name, f):
    """GURPS 4e power modifiers on attacks are gcs_gurps.apply_power_modifiers
    (the gurps_power_modifiers converter); the others name what they need."""
    gcs = importlib.import_module(__package__ + ".gcs_gurps") if __package__ else (
        importlib.import_module("gcs_gurps"))
    if name in gcs.POWER_MODIFIERS:
        return "source: converted by gurps_power_modifiers (gcs_gurps.apply_power_modifiers)"
    if name in gcs.POWER_MODIFIER_GAPS:
        return gcs.POWER_MODIFIER_GAPS[name]
    cost = (f.get("cost") or "").strip()
    sign = ("enhancement" if cost.startswith("+") else "limitation" if cost.startswith("-")
            else "modifier")
    return (f"needs primitive: GURPS 4e power {sign} ({cost or 'no cost'}) not among the "
            "modifiers the engine applies to attacks (gcs_gurps.POWER_MODIFIERS)")


def apply_weapon(profile, patch):
    out = copy.deepcopy(profile)
    if "riders" in patch:
        out["riders"] = list(out.get("riders", [])) + copy.deepcopy(patch["riders"])
    if "crit_riders" in patch:
        out["crit_riders"] = list(out.get("crit_riders", [])) + copy.deepcopy(patch["crit_riders"])
    if "aligned_dice" in patch:
        out["aligned_dice"] = list(out.get("aligned_dice", [])) + copy.deepcopy(patch["aligned_dice"])
    if "overcomes" in patch:
        out["overcomes"] = sorted(set(out.get("overcomes", [])) | set(patch["overcomes"]))
    for key in ("extra_dice", "on_hit"):
        if key in patch:
            out[key] = list(out.get(key, [])) + copy.deepcopy(patch[key])
    if "threat_multiplier" in patch:
        width = 21 - out.get("critical", 20)
        out["critical"] = max(1, 21 - width * patch["threat_multiplier"])
    return out


def armor_skill_rule(patch):
    """The initial rule of a skill affix: a competence bonus on the skill for
    the encounter (the DMG's +5 to Hide, Move Silently or Escape Artist)."""
    return dict(time="initial", effects=[
        dict(op="mod", stat="skill." + skill, value=value, bonus="competence", until="encounter",
             group="armor.skill." + skill) for skill, value in sorted(patch["skills"].items())])


def apply_armor(card, patch):
    out = copy.deepcopy(card)
    if "resistance" in patch:
        res = dict(out.get("resistance", {}))
        for kind, value in patch["resistance"].items():
            res[kind] = max(res.get(kind, 0), value) if res.get(kind) != "immune" else "immune"
        out["resistance"] = res
    if "skills" in patch:
        abilities = out.setdefault("abilities", {})
        label = "Armor special ability (" + ", ".join(sorted(patch["skills"])) + ")"
        if label in abilities:
            raise ValueError("ability already on the card: " + label)
        abilities[label] = armor_skill_rule(patch)
    return out


REFERENCE_PROFILE = dict(op="profile", accuracy=2, dice="1d8", bonus=1, critical=19,
                         power_category="one_hand")


def validate_patch(kind, patch):
    validate_effect = _scripts("abilities").validate_effect
    if kind == "weapon":
        known = (set(patch) <= {"riders", "crit_riders", "threat_multiplier", "aligned_dice",
                                "overcomes", "extra_dice", "on_hit"} and bool(patch))
        if not known or patch.get("threat_multiplier", 2) != 2:
            raise ValueError("invalid weapon patch")
        validate_effect(apply_weapon(REFERENCE_PROFILE, patch), set())
    elif set(patch) == {"skills"}:
        skill_names = _scripts("skill_check").SKILL_NAMES
        for k, v in patch["skills"].items():
            if k not in skill_names or type(v) is not int or v < 1:
                raise ValueError("invalid skill patch")
        for effect in armor_skill_rule(patch)["effects"]:
            validate_effect(effect, set())
    else:
        if set(patch) != {"resistance"}:
            raise ValueError("invalid armor patch")
        for k, v in patch["resistance"].items():
            if k not in ENERGY or type(v) is not int or v < 1:
                raise ValueError("invalid resistance patch")


# --------------------------------------------------------------------------
# Prestige class progressions
# --------------------------------------------------------------------------

# The class chassis in the shape of character_state.CLASSES: hit die, base
# attack and save progressions ('good' / 'avg' / 'poor', computed by
# character_state._bab_for and _save_for, the PH Table 3-1 formulas that DMG
# prestige classes share), skill points per level, and the class's levels.
# Class features and spellcasting advancement are not carded.
ORDINALS = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6, "7th": 7, "8th": 8,
            "9th": 9, "10th": 10,
            # OCR misreadings of the level column seen in the scanned tables
            "ist": 1, "lst": 1, "ond": 2, "and": 2, "ard": 3, "sth": 5, "gth": 9, "toth": 10,
            "1oth": 10}
TABLE_VALUE = re.compile(r"^[+#]?[0-9Oo\]Il|]{1,2}$")
BAB_KINDS = ("good", "avg", "poor")
SAVE_KINDS = ("good", "poor")
HIT_DICE = (4, 6, 8, 10, 12)
PRESTIGE_OMITTED = ["class features by level", "spellcasting or manifesting advancement",
                    "entry requirements"]


def table_value(token, ceiling):
    """The integer an OCR'd table cell reads as, or None. A '+' misread as '#'
    or as a leading '4' ('42' for '+2') is undone only when the plain reading
    is above what any progression allows at that level."""
    if not TABLE_VALUE.match(token):
        return None
    signed = token[:1] in "+#"
    digits = token[1:] if signed else token
    digits = digits.translate(str.maketrans("OoIl|]", "001111"))
    if not digits.isdigit():
        return None
    value = int(digits)
    if not signed and len(digits) == 2 and digits[0] == "4" and int(digits[1]) <= ceiling:
        value = int(digits[1])
    return value if value <= ceiling else None


def class_bab(kind, level):
    return _scripts("character_state")._bab_for(kind, level)


def class_save(kind, level):
    return _scripts("character_state")._save_for(kind, level)


def owned_table_lines(name, full, names):
    """[(level, tokens)] for lines that start with a level ordinal and sit under
    this class's own upper-case heading (no other prestige class heading
    between), within 60 lines of it."""
    heads = sorted(names, key=len, reverse=True)
    owner, distance, out = None, 99, []
    for line in (full or "").splitlines():
        found = next((n for n in heads if n.upper() in line and n.upper() != n), None)
        if found or name.upper() in line:
            owner, distance = (found if found else name), 0
            continue
        distance += 1
        words = line.split()
        level = ORDINALS.get(words[0].casefold()) if words else None
        if level and owner == name and distance <= 60:
            out.append((level, words[1:]))
    return out


# The skill line as most tables print it; then the wordings some pages print
# instead ("Skill Points per Level", "... at Each Additional Level"), read
# only where the first reads nothing.
SKILL_LINES = (re.compile(r"Skill Points at Each Level:\s*(\d+)\s*\+\s*Int"),
               re.compile(r"Skill Points (?:at Each Additional Level|per Level):\s*(\d+)\s*\+\s*Int"))


def skill_points(text):
    """The skill-point match of a level table's text, or None."""
    return next((m for m in (p.search(text or "") for p in SKILL_LINES) if m), None)


def owned_text(name, full, names):
    """The lines of a recovered text that sit under this class's own heading
    (no other prestige class heading since), as owned_table_lines decides."""
    heads = sorted(names, key=len, reverse=True)
    owner, out = None, []
    for line in (full or "").splitlines():
        found = next((n for n in heads if n.upper() in line and n.upper() != n), None)
        if found or name.upper() in line:
            owner = found if found else name
        if owner == name:
            out.append(line)
    return "\n".join(out)


def class_skill_points(name, full, names):
    """The class's own skill-point match, or None. A recovered text can carry
    a neighbouring class's skill line ahead of this class's own, so the line
    under this class's heading wins; the whole text is read only when it holds
    a single skill line."""
    own = skill_points(owned_text(name, full, names))
    if own:
        return own
    lines = [m for p in SKILL_LINES for m in p.finditer(full or "")]
    return lines[0] if len(lines) == 1 else None


def prestige_progression(name, f, full, names):
    """The class chassis read from the recovered level table, or Unsupported."""
    hd = re.fullmatch(r"d(\d+)", (f.get("hit_die") or "").strip())
    if not hd or int(hd[1]) not in HIT_DICE:
        raise Unsupported("source: hit die depends on the character's base class"
                          if "/" in (f.get("hit_die") or "") else "source: no single hit die")
    if name.upper() not in (full or ""):
        raise Unsupported("source: recovered text has no heading for this class (text of "
                          "another entry)")
    lines = owned_table_lines(name, full, names)
    rows = []
    for level, words in lines:
        values = [table_value(w, level + 2) for w in words[:4]]
        if len(values) == 4 and None not in values:
            rows.append((level, values))
    if len({level for level, _ in rows}) < 3:
        raise Unsupported("source: level table unreadable in the recovered text (fewer than "
                          "three rows with base attack and three saves)")
    kinds = []
    for column, choices, rate in ((0, BAB_KINDS, class_bab), (1, SAVE_KINDS, class_save),
                                  (2, SAVE_KINDS, class_save), (3, SAVE_KINDS, class_save)):
        fits = [k for k in choices if all(rate(k, level) == v[column] for level, v in rows)]
        if not fits:
            raise Unsupported("needs primitive: nonstandard base attack or save progression "
                              "(the read table rows fit no PH progression)")
        if len(fits) > 1:
            raise Unsupported("source: level table rows read do not settle the progression")
        kinds.append(fits[0])
    stated = [level for level, words in lines
              if not words or words[0][:1] in "+#-~0123456789"]
    levels = max(stated + [level for level, _ in rows])
    skill = class_skill_points(name, full, names)
    omitted = list(PRESTIGE_OMITTED)
    if not skill:
        omitted.append("skill points per level (unreadable in the recovered text)")
    return dict(hit_die=int(hd[1]), bab=kinds[0], fort=kinds[1], ref=kinds[2], will=kinds[3],
                skill_points=int(skill[1]) if skill else None, levels=levels,
                omitted=omitted)


DRAGON_BOOK = "Dragon Magazine Prestige Class Compendium (Issues 274-353)"
MARKDOWN_HEAD = re.compile(r"^\|\s*Level\s*\|[^|]*Attack[^|]*\|\s*Fort[^|]*\|\s*Ref[^|]*\|"
                           r"\s*Will[^|]*\|", re.I)
MARKDOWN_ROW = re.compile(r"^\|\s*(\d{1,2})(?:st|nd|rd|th)?\s*\|\s*([+-]?\d{1,2})\s*\|"
                          r"\s*([+-]?\d{1,2})\s*\|\s*([+-]?\d{1,2})\s*\|\s*([+-]?\d{1,2})\s*\|")
MARKDOWN_SKILL = re.compile(r"Skill Points at Each (?:Additional )?Level:\s*(\d+)\s*\+\s*Int")


def markdown_progression(name, f, full):
    """The class chassis read from a texted row's Markdown level table (the
    first table whose header names Level, base attack and the three saves),
    or Unsupported. Every table row must read, its levels must run 1, 2, 3...
    and each column must fit exactly one PH progression."""
    hd = re.fullmatch(r"d(\d+)", (f.get("hit_die") or "").strip())
    if not hd or int(hd[1]) not in HIT_DICE:
        raise Unsupported("source: hit die depends on the character's base class"
                          if "/" in (f.get("hit_die") or "") else "source: no single hit die")
    lines = (full or "").splitlines()
    head = next((i for i, line in enumerate(lines) if MARKDOWN_HEAD.match(line)), None)
    if head is None:
        raise Unsupported("source: no level table in the text")
    rows = []
    for line in lines[head + 1:]:
        if not line.startswith("|"):
            break
        if re.fullmatch(r"\|[\s|:-]+", line.strip()):
            continue
        m = MARKDOWN_ROW.match(line)
        if not m:
            raise Unsupported("source: level table row unreadable")
        rows.append((int(m[1]), [int(v) for v in m.groups()[1:]]))
    if [level for level, _ in rows] != list(range(1, len(rows) + 1)) or len(rows) < 3:
        raise Unsupported("source: level table rows do not run 1, 2, 3 ... (three or more)")
    kinds = []
    for column, choices in ((0, BAB_KINDS), (1, SAVE_KINDS), (2, SAVE_KINDS), (3, SAVE_KINDS)):
        rate = class_bab if column == 0 else class_save
        fits = [k for k in choices if all(rate(k, level) == v[column] for level, v in rows)]
        if not fits:
            raise Unsupported("needs primitive: nonstandard base attack or save progression "
                              "(the table fits no PH progression)")
        kinds.append(fits[0])
    skill = MARKDOWN_SKILL.search(full or "")
    omitted = list(PRESTIGE_OMITTED)
    if not skill:
        omitted.append("skill points per level (not stated in the text)")
    return dict(hit_die=int(hd[1]), bab=kinds[0], fort=kinds[1], ref=kinds[2], will=kinds[3],
                skill_points=int(skill[1]) if skill else None, levels=len(rows),
                omitted=omitted)


def validate_progression(rule):
    if (rule.get("hit_die") not in HIT_DICE or rule.get("bab") not in BAB_KINDS
            or any(rule.get(k) not in SAVE_KINDS for k in ("fort", "ref", "will"))
            or type(rule.get("levels")) is not int or not 1 <= rule["levels"] <= 10
            or not (rule.get("skill_points") is None or type(rule["skill_points"]) is int)):
        raise ValueError("invalid class progression")
    for level in range(1, rule["levels"] + 1):
        class_bab(rule["bab"], level)
        for k in ("fort", "ref", "will"):
            class_save(rule[k], level)


# --------------------------------------------------------------------------
# Building the table from the private export
# --------------------------------------------------------------------------


def convert(row, prestige_names=(), repair=None):
    """The table entry for one recovered row. prestige_names holds every
    prestige_class name in the export (context()), so a level table under
    another class's heading is not read as this class's. ``repair`` is a
    private source-repair entry (_source_repair): another scan of the class's
    magazine pages, read only when the row's own text fails on a source defect."""
    family, f, full = row["fam"], row.get("f") or {}, row.get("full")
    edition = _scripts("rule_sources").edition(row["sys"])
    entry = dict(edition=edition, sha256=sha(full), fields_sha256=fields_sha(f))
    reviewed = hand_gaps().get(row_key(family, row.get("book"), row["name"]))
    if reviewed and reviewed["sha256"] == entry["sha256"]:
        # A person read the page: their reason stands for this row text.
        entry.update(rule=None, gap=reviewed["gap"])
        return entry
    try:
        if family == "ad2e_monster":
            overlay, actor = adnd2_overlay(f)
            intake = adnd2_intake(f)
            report = adnd2_compile(row["name"], intake, overlay)
            if not report["ready"] or report["errors"]:
                raise Unsupported("card does not compile: "
                                  + "; ".join(map(str, report["errors"]))[:200])
            entry.update(kind="creature", rule=overlay, actor=actor, intake=intake)
        elif family in ("whfb_wargame", "wh40k_wargame"):
            card, actor = tabletop_card(f, SUFFIX[family], row["name"], row.get("book"))
            card["name"] = row["name"]
            report = compile_card(card)
            if not report["ready"] or report["errors"]:
                raise Unsupported("card does not compile: "
                                  + "; ".join(map(str, report["errors"]))[:200])
            entry.update(kind="creature", rule=card, actor=actor)
        elif family == "terms_and_affixes":
            if edition == "35":
                patch, kind = dmg_affix(row["name"], full)
                validate_patch(kind, patch)
                entry.update(kind=kind, rule=patch)
            else:
                raise Unsupported(gurps_modifier_gap(row["name"], f))
        elif family == "prestige_class" and row.get("text_source") != "recovered" and full:
            rule = markdown_progression(row["name"], f, full)
            validate_progression(rule)
            entry.update(kind="class_progression", rule=rule)
        elif family == "prestige_class":
            names = set(prestige_names) | {row["name"]}
            try:
                rule = prestige_progression(row["name"], f, full, names)
            except Unsupported as exc:
                if not (exc.tag.startswith("source:") and repair_applies(repair, row)):
                    raise
                try:
                    rule = prestige_progression(row["name"], f, repair["text"], names)
                except Unsupported:
                    raise exc from None
                if is_hand(repair):
                    hand_hit_die(f, repair["text"])
                    if rule["skill_points"] is None:
                        rule["omitted"][-1] = "skill points per level (not in the hand reading)"
                entry["repair"] = _source_repair.receipt(repair)
            validate_progression(rule)
            entry.update(kind="class_progression", rule=rule)
        elif family == "teatd_realm":
            arch = (f.get("archetype") or "").strip() or "unclassified"
            raise Unsupported(f"setting lore: novel realm ({arch}) with no game statistics")
    except Unsupported as exc:
        entry.update(rule=None, gap=exc.tag)
    return entry


def is_hand(repair):
    """True for a private repair entry that is a hand reading of the page."""
    return bool(repair) and repair.get("source", "").startswith(HAND)


@lru_cache(maxsize=1)
def hand_gaps():
    """{row key: {"sha256", "gap"}}: reasons a person gave after reading the
    page, for the row text whose sha256 is given (null: a row with no text)."""
    if not HAND_GAPS.exists():
        return {}
    return json.loads(HAND_GAPS.read_text(encoding="utf8"))


def repair_applies(repair, row):
    """True when a stored repair was made for this row. It applies while the
    row's text hashes to the entry's row_sha256. Every row with no export text
    hashes the same (the empty string), so a reading for such a row also
    records the sha256 of the row's Codex fields and applies only while they
    still match: a reading cannot pass to another empty row, and stops
    applying once the export gains text or new fields for the row."""
    full = row.get("full") or ""
    if not _source_repair.applies(repair, full):
        return False
    return bool(full) or repair.get("fields_sha256") == fields_sha(row.get("f") or {})


HAND_HIT_DIE = re.compile(r"^Hit Die:\s*d(\d+)\s*$", re.M | re.I)


def hand_hit_die(f, text):
    """A hand reading that prints a hit die must agree with the export's (the
    chassis takes the hit die from the export's fields)."""
    printed = HAND_HIT_DIE.search(text)
    if printed and f"d{printed[1]}" != (f.get("hit_die") or "").strip():
        raise Unsupported("source: hit die read from the page differs from the export's field")


def compile_card(card):
    characters = _scripts("characters")
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "recovered-card.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


def context(path):
    """Every prestige_class name in the export, texted rows included."""
    rule_sources = _scripts("rule_sources")
    return sorted({r["name"] for r in rule_sources.exported(path)
                   if r.get("fam") == "prestige_class"})


def recovered_rows(path):
    """(table key, row) for every recovered row of FAMILIES whose key no texted
    row shares; and the keys left out because one does."""
    rule_sources = _scripts("rule_sources")
    rows = [r for r in rule_sources.exported(path) if r.get("fam") in FAMILIES]
    texted = {row_key(r["fam"], r.get("book"), r["name"]) for r in rows
              if r.get("text_source") != "recovered"}
    seen, out, shared = Counter(), [], []
    for r in rows:
        if r.get("text_source") != "recovered":
            continue
        base = row_key(r["fam"], r.get("book"), r["name"])
        if base in texted:
            shared.append(base)
            continue
        seen[base] += 1
        out.append((base if seen[base] == 1 else f"{base}#{seen[base]}", r))
    return out, shared


def blank_rows(path):
    """(table key, row) for every prestige_class row of the Dragon Magazine
    compendium that has no text in the export at all (neither its own nor
    recovered). Such a row converts only from a hand reading of its page."""
    rule_sources = _scripts("rule_sources")
    seen, out = Counter(), []
    for r in rule_sources.exported(path):
        if (r.get("fam") != "prestige_class" or r.get("text_source") == "recovered"
                or r.get("book") != DRAGON_BOOK or r.get("full")):
            continue
        base = row_key(r["fam"], r.get("book"), r["name"])
        seen[base] += 1
        out.append((base if seen[base] == 1 else f"{base}#{seen[base]}", r))
    return out


def texted_rows(path):
    """(table key, row) for every texted prestige_class row of the Dragon
    Magazine compendium that has text: rows no other converter reads."""
    rule_sources = _scripts("rule_sources")
    seen, out = Counter(), []
    for r in rule_sources.exported(path):
        if (r.get("fam") != "prestige_class" or r.get("text_source") == "recovered"
                or r.get("book") != DRAGON_BOOK or not r.get("full")):
            continue
        base = row_key(r["fam"], r.get("book"), r["name"])
        seen[base] += 1
        out.append((base if seen[base] == 1 else f"{base}#{seen[base]}", r))
    return out


REPAIR_FOLDERS = ("_text/Dragon Magazine", "_md")


def repair(path):
    """Find another scan of each prestige class whose level table the
    recovered text lost (the owner's Dragon Magazine OCR): the text from the
    class's upper-case heading on, kept only when the same table reader reads
    a full progression from it. Written to the private store."""
    rows, _ = recovered_rows(path)
    names = set(context(path))
    corpus = _source_repair.corpus(REPAIR_FOLDERS)
    found = {}
    for key, row in rows:
        if row["fam"] != "prestige_class":
            continue
        entry = convert(row, names)
        if not (entry.get("gap") or "").startswith("source:"):
            continue
        name, f = row["name"], row.get("f") or {}
        hit = None
        for file, text in corpus.items():
            start = 0
            while hit is None:
                i = text.find(name.upper(), start)
                if i < 0:
                    break
                start = i + 1
                window = text[i:i + 9000]
                try:
                    validate_progression(prestige_progression(name, f, window, names | {name}))
                except (Unsupported, ValueError):
                    continue
                hit = _source_repair.entry(row.get("full") or "", window,
                                           f"{_source_repair.relative(file)} line "
                                           f"{_source_repair.line_of(text, i)}")
            if hit:
                break
        if hit:
            found[key] = hit
    # Entries this command did not make (hand readings) are kept; another
    # scan never replaces a hand reading.
    store = _source_repair.load(NAME)
    store.update({k: v for k, v in found.items() if not is_hand(store.get(k))})
    _source_repair.save(NAME, store)
    return found


def hand_repairs(export, files):
    """Load hand-read level tables into the private repair store. Each file is
    a JSON list (or object) of {"family", "book", "name", "status",
    "pdf_index", "text"}; an item with status "recovered" is stored against
    the export row of that (family, book, name) under a HAND source naming
    the compendium PDF and the page indexes read. A row with no export text
    also gets the sha256 of its fields (repair_applies). Every other entry of
    the store is kept. Returns the keys stored."""
    rows = dict(recovered_rows(export)[0] + blank_rows(export) + texted_rows(export))
    store = _source_repair.load(NAME)
    done = []
    for file in files:
        items = json.loads(Path(file).read_text(encoding="utf8"))
        for item in (items.values() if isinstance(items, dict) else items):
            if item.get("status") != "recovered":
                continue
            k = row_key(item["family"], item["book"], item["name"])
            if k not in rows:
                raise KeyError("no export row " + k)
            if f"{k}#2" in rows:
                raise KeyError("more than one export row " + k)
            pages = ",".join(str(int(i)) for i in item["pdf_index"])
            if not pages:
                raise ValueError("no pdf index: " + k)
            row = rows[k]
            e = _source_repair.entry(row.get("full") or "", item["text"],
                                     f"{HAND}: level table read from the page image, "
                                     f"{DRAGON_PDF} pdf index {pages}")
            if not row.get("full"):
                e["fields_sha256"] = fields_sha(row.get("f") or {})
            store[k] = e
            done.append(k)
    _source_repair.save(NAME, store)
    return done


def build(path):
    rows, shared = recovered_rows(path)
    names = context(path)
    repairs = _source_repair.load(NAME)
    table = {key: convert(row, names, repairs.get(key)) for key, row in rows}
    table.update((key, convert(row, names)) for key, row in texted_rows(path))
    table.update((key, convert(row, names, repairs.get(key))) for key, row in blank_rows(path))
    taken = set()
    for key, entry in table.items():
        if entry.get("kind") == "creature":
            family, _, name = key.split("#")[0].split("|", 2)
            base = slug(name) + "-" + SUFFIX[family]
            fighter, n = base, 1
            while fighter in taken:
                n += 1
                fighter = f"{slug(name)}-{n}-{SUFFIX[family]}"
            taken.add(fighter)
            entry["fighter"] = fighter
    DATA.mkdir(parents=True, exist_ok=True)
    TABLE.write_text(json.dumps(dict(shared_with_texted_rows=sorted(shared), rows=table),
                                indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                     encoding="utf8")
    _table.cache_clear()
    hand_gaps.cache_clear()
    valid.cache_clear()
    creature_names.cache_clear()
    return table


def check(path):
    """[(key, problem)] where the export and the committed table disagree."""
    problems = []
    rows, _ = recovered_rows(path)
    rows += texted_rows(path) + blank_rows(path)
    table = table_cache()
    seen = set()
    for key, row in rows:
        seen.add(key)
        entry = table.get(key)
        if entry is None:
            problems.append((key, "row missing from the table"))
        elif entry["sha256"] != sha(row.get("full")):
            problems.append((key, "full text sha256 differs"))
        elif entry["fields_sha256"] != fields_sha(row.get("f") or {}):
            problems.append((key, "fields sha256 differs"))
    problems += [(key, "table row not in the export") for key in set(table) - seen]
    return problems


# --------------------------------------------------------------------------
# The committed table
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _table():
    if not TABLE.exists():
        return {"rows": {}, "shared_with_texted_rows": []}
    return json.loads(TABLE.read_text(encoding="utf8"))


def table_cache():
    return _table()["rows"]


def entries(family, book, name):
    """[(key, entry)] for a (family, book, name), duplicates included."""
    base = row_key(family, book, name)
    t = table_cache()
    out = []
    if base in t:
        out.append((base, t[base]))
        n = 2
        while f"{base}#{n}" in t:
            out.append((f"{base}#{n}", t[f"{base}#{n}"]))
            n += 1
    return out


@lru_cache(maxsize=None)
def valid(key):
    """True when the row's committed rule validates in abilities.py."""
    e = table_cache().get(key)
    if not e or not e.get("rule"):
        return False
    validate_effect = _scripts("abilities").validate_effect
    try:
        if e["kind"] == "creature":
            for rule in e["rule"]["abilities"].values():
                for effect in rule["effects"]:
                    validate_effect(effect, set())
            return bool(e["rule"]["abilities"])
        if e["kind"] == "class_progression":
            validate_progression(e["rule"])
            return True
        validate_patch(e["kind"], e["rule"])
        return True
    except (ValueError, KeyError, TypeError):
        return False


# --------------------------------------------------------------------------
# Plug-in contract (scripts/importers/__init__.py)
# --------------------------------------------------------------------------


def codex_converted(edition, family, book, name):
    found = entries(family, book, name) if family in FAMILIES else []
    return bool(found) and all(e["edition"] == edition and valid(k) for k, e in found)


def codex_gap(edition, family, book, name):
    found = entries(family, book, name) if family in FAMILIES else []
    found = [(k, e) for k, e in found if e["edition"] == edition]
    if not found or all(valid(k) for k, _ in found):
        return None
    return "; ".join(sorted({e.get("gap") or "rule does not validate"
                             for k, e in found if not valid(k)}))


# --------------------------------------------------------------------------
# Rules for sheets and fights
# --------------------------------------------------------------------------


def affix(family, book, name):
    """(kind, patch) for a converted terms_and_affixes row, or None."""
    for key, e in entries(family, book, name):
        if valid(key) and e["kind"] in ("weapon", "armor"):
            return e["kind"], copy.deepcopy(e["rule"])
    return None


def progression(family, book, name, level):
    """{'hit_die', 'skill_points', 'bab', 'fort', 'ref', 'will'} at a class
    level for a converted prestige_class row (character_state's formulas), or
    None. Levels past the class's last are refused."""
    for key, e in entries(family, book, name):
        if valid(key) and e["kind"] == "class_progression":
            rule = e["rule"]
            if not 1 <= level <= rule["levels"]:
                raise ValueError(f"{name} has levels 1-{rule['levels']}")
            return dict(hit_die=rule["hit_die"], skill_points=rule["skill_points"],
                        bab=class_bab(rule["bab"], level),
                        **{k: class_save(rule[k], level) for k in ("fort", "ref", "will")})
    return None


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: table key} for every converted creature row."""
    return {e["fighter"]: k for k, e in sorted(table_cache().items())
            if e.get("fighter") and valid(k)}


def creature_report(key):
    """(compiled report, actor settings) for a converted creature row."""
    e = table_cache()[key]
    family, _, name = key.split("#")[0].split("|", 2)
    if family == "ad2e_monster":
        report = adnd2_compile(name, e["intake"], e["rule"])
    else:
        report = compile_card(e["rule"])
    return report, dict(e.get("actor") or {})


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a fighter name from
    creature_names(), or None."""
    key = creature_names().get(name)
    if key is None:
        return None
    report, actor = creature_report(key)
    card = report["card"]
    notes = [card["notes"][0]] + ["left out: " + x for x in card.get("omitted", [])]
    return report, actor, notes


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def summary():
    counts, gaps = {}, Counter()
    for key, e in table_cache().items():
        family = key.split("|", 1)[0]
        c = counts.setdefault(family, Counter())
        c["rows"] += 1
        if valid(key):
            c["converted"] += 1
        else:
            c["gap"] += 1
            gaps[(family, e.get("gap") or "rule does not validate")] += 1
    return counts, gaps


def markdown():
    counts, gaps = summary()
    lines = ["| Family | Rows | Converted | Gap |", "|---|---:|---:|---:|"]
    for family in FAMILIES:
        c = counts.get(family, Counter())
        lines.append(f"| {family} | {c['rows']} | {c['converted']} | {c['gap']} |")
    lines += ["", "| Family | Gap | Rows |", "|---|---|---:|"]
    lines += [f"| {f} | {g} | {n} |" for (f, g), n in gaps.most_common()]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--export", type=Path, default=None)
    p.add_argument("--build", action="store_true", help="regenerate the committed table")
    p.add_argument("--check", action="store_true", help="compare the table with an export")
    p.add_argument("--markdown", action="store_true")
    p.add_argument("--repair", action="store_true",
                   help="find other scans of damaged level tables (private store)")
    p.add_argument("--hand", nargs="+", type=Path, metavar=("EXPORT", "FILE"),
                   help="load hand-read level tables (staged JSON files) into the private store")
    args = p.parse_args(argv)
    if args.hand:
        if len(args.hand) < 2:
            p.error("--hand needs the export and at least one staged file")
        done = hand_repairs(args.hand[0], args.hand[1:])
        print(f"{len(done)} hand readings stored (store {_source_repair.path(NAME)})")
    if args.repair:
        print(f"repaired {len(repair(args.export or EXPORT))}")
    if args.build:
        build(args.export or EXPORT)
    if args.check:
        problems = check(args.export or EXPORT)
        for key, problem in problems:
            print(f"{key}: {problem}")
        if problems:
            return 1
    if args.markdown or not (args.build or args.check or args.hand):
        print(markdown())
    return 0


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    raise SystemExit(main())
