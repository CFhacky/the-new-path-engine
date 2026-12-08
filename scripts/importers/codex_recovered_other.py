"""Codex converter for rows whose text was recovered from the OCR'd sourcebooks.

Scope: only rows of the private Codex export marked ``"text_source":
"recovered"`` (rows that had no text before the recovery merge), in six
families. Rows that already had text are converted by other modules; a
recovered row whose (family, book, name) is shared with such a row is left to
them and kept out of the table.

* ``ad2e_monster`` (AD&D 2e Planescape appendices). The harvested fields go
  through the engine's own AD&D 2e intake (scripts/conversion.py compile_row,
  layout examples/characters/editions/adnd2-monster.layout.json) with a fused
  overlay computed from the fields: AC = 20 - descending AC and attack total =
  20 - THAC0 (the sheets.py ``ascending_ac`` / ``ascending_total``
  suggestions, which give exactly the 2e hit chance), the listed damage dice,
  and labelled fixtures for hit points, saves and speed (FIXTURE_ADND2).
* ``whfb_wargame`` and ``wh40k_wargame``: the unit profile becomes a fight
  card under FIXTURE_TABLETOP_LABEL (the rates of the codex-warhammer_other
  branch, so a profile gets one card whichever converter reads it). A profile
  value that is missing or random is a gap, never a neutral stand-in; a 40K
  profile with no M column (3rd-5th edition) moves 30 ft, labelled.
* ``terms_and_affixes``: a D&D 3.5 weapon or armour special ability becomes a
  patch the engine already reads (a damage rider on a weapon profile, or a
  card ``resistance`` entry), with its number read from the recovered text;
  every other ability and every GURPS 4e power modifier gets the primitive it
  lacks.
* ``prestige_class`` and ``teatd_realm``: no row compiles; each gets its gap.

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

NAME = "codex_recovered_other"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "codex_recovered_other"
TABLE = DATA / "rules.json"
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


def adnd2_overlay(f):
    """(overlay, omitted, actor) for an AD&D 2e monster's fields."""
    ac_text = (f.get("armor_class") or "").strip()
    m = re.match(r"^(-?\d+)(\s*\([^)]*\))?$", ac_text)
    if not m:
        raise Unsupported("source: armor class not a fixed value")
    descending = int(m[1])
    omitted = []
    if m[2]:
        omitted.append("parenthesised alternate armor class")
    thac0 = (f.get("thac0") or "").strip()
    if not thac0.isdigit():
        raise Unsupported("source: THAC0 not a fixed value")
    total = 20 - int(thac0)
    hp = adnd2_hp(f.get("hit_dice"))
    attacks, notes = adnd2_attacks(f.get("no_of_attacks"), f.get("damage_attack"))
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
    "fixture: tabletop profile x10 read as WFRP 2e characteristics, Wounds = W x (2T+5), "
    "armour save n+ -> AC +2(7-n), a hand weapon at the model's S; not an owner ruling")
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


def tabletop_card(f, system):
    p = parse_profile(f.get("profile"))
    if "Front" in p:
        raise Unsupported("needs primitive: vehicle armour facings (no T or W)")
    vals = {}
    for k in ("WS", "S", "T", "W", "A"):
        v = p.get(k)
        if v is None:
            raise Unsupported("source: profile without " + k)
        if not re.fullmatch(r"\d+", v):
            raise Unsupported("needs primitive: random or variable " + k)
        vals[k] = int(v)
    if vals["W"] < 1 or vals["A"] < 1:
        raise Unsupported("source: profile without attacks or wounds")
    omitted, extra = [], {}
    if system == "wh40k" and "M" not in p:
        # 40K 3rd-5th edition profiles carry no M column.
        p = dict(p, M="4")
        omitted.append("40K profile has no M: fixture speed 30 ft")
    for k in ("M", "I", "Ld"):
        v = p.get(k)
        if v is None:
            raise Unsupported("source: profile without " + k)
        if not re.fullmatch(r"\d+", v):
            raise Unsupported("needs primitive: random or variable " + k)
        extra[k] = int(v)
    ws, s, t, i = 10 * vals["WS"], 10 * vals["S"], 10 * vals["T"], 10 * extra["I"]
    ld = 10 * extra["Ld"]
    sv = re.fullmatch(r"(\d)\+", p.get("Sv", "") or "")
    armour = 2 * (7 - int(sv[1])) if sv else 0
    if p.get("Sv") and not sv:
        omitted.append(f"save {p['Sv']}: no armour save carded")
    if system == "whfb":
        omitted.append("armour: WHFB equipment is not in the profile; AC from Dex only")
    else:
        omitted.append("wargear: 40K profiles list no weapons; ranged attacks not carded")
    omitted.append("special rules and troop type are not carded")
    smod = _mod(s)
    effect = dict(op="profile", accuracy=_bab(ws) + smod, dice=STEPS[3], bonus=smod,
                  power_category="one_hand")
    abilities = {"Hand Weapon": dict(time="main", effects=[effect])}
    if vals["A"] > 1:
        abilities = {f"Hand Weapon ({vals['A']} attacks)": dict(
            time="main", full_round=True, effects=[dict(effect, offsets=[0] * vals["A"])]),
            **abilities}
    dex, con, wis = _mod(i), _mod(t), _mod(ld)
    poor = max(1, _bab(ws)) // 3
    skill = 10 + (ws - 30) // 5
    card = {
        "system": "35",
        "status": f"{'WHFB 8th' if system == 'whfb' else 'WH40K'} profile conversion",
        "scope": "Profile WS, S, T, W, I, A, Ld and armour save under the labelled fixture; "
        "special rules and wargear are listed under omitted.",
        "reviewed": True,
        "hp": vals["W"] * (2 * vals["T"] + 5) * 5,
        "ac": 10 + dex + armour, "touch": 10 + dex, "dr": 0, "sr": 0,
        "defense": 3 + skill // 2, "initiative": dex, "bab": _bab(ws),
        "saves": {"fort": poor + con, "ref": poor + dex, "will": poor + wis},
        "abilities": abilities, "omitted": omitted, "notes": [FIXTURE_TABLETOP_LABEL],
    }
    speed = max(5, int(extra["M"] * 7.5 / 5 + 0.5) * 5)
    return card, dict(speed=speed)


# --------------------------------------------------------------------------
# Terms and affixes
# --------------------------------------------------------------------------

# D&D 3.5 weapon special abilities that add an energy rider on every hit.
RIDERS = {"Flaming": "fire", "Frost": "cold", "Shock": "electricity"}
# Armour special abilities that give energy resistance.
RESISTS = {"Acid Resistance": "acid", "Cold Resistance": "cold",
           "Electricity Resistance": "electricity", "Fire Resistance": "fire",
           "Sonic Resistance": "sonic"}
# The primitive each other DMG ability needs.
DMG_GAPS = {
    "Anarchic": "needs primitive: alignment-conditional damage rider",
    "Axiomatic": "needs primitive: alignment-conditional damage rider",
    "Holy": "needs primitive: alignment-conditional damage rider",
    "Unholy": "needs primitive: alignment-conditional damage rider",
    "Bane": "needs primitive: creature-type-conditional attack and damage bonus",
    "Brilliant Energy": "needs primitive: ignore armor and shield AC bonuses",
    "Dancing": "needs primitive: autonomous animated weapon",
    "Animated": "needs primitive: autonomous animated shield",
    "Defending": "needs primitive: transfer of enhancement bonus to AC",
    "Disruption": "needs primitive: creature-type-conditional save-or-destroy on hit",
    "Distance": "needs primitive: range increment multiplier",
    "Flaming Burst": "needs primitive: damage dice only on a confirmed critical",
    "Icy Burst": "needs primitive: damage dice only on a confirmed critical",
    "Shocking Burst": "needs primitive: damage dice only on a confirmed critical",
    "Thundering": "needs primitive: damage dice only on a confirmed critical",
    "Ghost Touch": "needs primitive: incorporeal miss chance",
    "Keen": "needs primitive: threat range doubled relative to the base weapon",
    "Ki Focus": "needs primitive: monk ki attacks through a weapon",
    "Merciful": "needs primitive: lethal damage converted to nonlethal",
    "Mighty Cleaving": "needs primitive: extra Cleave attack",
    "Returning": "needs primitive: thrown weapon returning to the thrower",
    "Seeking": "needs primitive: ignore ranged miss chance",
    "Speed": "needs primitive: extra attack at full bonus in a full attack",
    "Spell Storing": "needs primitive: stored spell released on hit",
    "Throwing": "needs primitive: melee weapon thrown with a range increment",
    "Vicious": "needs primitive: damage to the wielder on hit",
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
    "Shadow": "needs primitive: Hide skill modifier",
    "Silent Moves": "needs primitive: Move Silently skill modifier",
    "Slick": "needs primitive: Escape Artist skill modifier",
    "Spell Resistance": "source: value varies with the armor's variant (no single SR in the row)",
    "Undead Controlling": "needs primitive: control undead",
    "Wild": "needs primitive: armor bonus kept in wild shape",
}
ENERGY = ("acid", "cold", "electricity", "fire", "sonic")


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
    if name in RESISTS:
        kind = RESISTS[name]
        head = re.split(r"\bImproved\s*:", text, maxsplit=1)[0]
        m = re.search(r"absorbs\s*\|?\s*the\s+fir\w*\s+(\d+)\s+points\.?\s+of\s+(\w+)", head)
        if not m or not _energy(m[2], kind):
            raise Unsupported("source: resistance value unreadable in the recovered text")
        return {"resistance": {kind: int(m[1])}}, "armor"
    raise Unsupported(DMG_GAPS.get(name, "needs primitive: unlisted DMG special ability"))


def gurps_modifier_gap(f):
    cost = (f.get("cost") or "").strip()
    sign = ("enhancement" if cost.startswith("+") else "limitation" if cost.startswith("-")
            else "modifier")
    return (f"needs primitive: GURPS 4e power {sign} ({cost or 'no cost'}) on an advantage's "
            "point cost (the engine has no advantage builder)")


def apply_weapon(profile, patch):
    out = copy.deepcopy(profile)
    out["riders"] = list(out.get("riders", [])) + copy.deepcopy(patch["riders"])
    return out


def apply_armor(card, patch):
    out = copy.deepcopy(card)
    res = dict(out.get("resistance", {}))
    for kind, value in patch["resistance"].items():
        res[kind] = max(res.get(kind, 0), value) if res.get(kind) != "immune" else "immune"
    out["resistance"] = res
    return out


REFERENCE_PROFILE = dict(op="profile", accuracy=2, dice="1d8", bonus=1, critical=19,
                         power_category="one_hand")


def validate_patch(kind, patch):
    validate_effect = _scripts("abilities").validate_effect
    if kind == "weapon":
        validate_effect(apply_weapon(REFERENCE_PROFILE, patch), set())
    else:
        for k, v in patch["resistance"].items():
            if k not in ENERGY or type(v) is not int or v < 1:
                raise ValueError("invalid resistance patch")


# --------------------------------------------------------------------------
# Building the table from the private export
# --------------------------------------------------------------------------


def convert(row):
    family, f, full = row["fam"], row.get("f") or {}, row.get("full")
    edition = _scripts("rule_sources").edition(row["sys"])
    entry = dict(edition=edition, sha256=sha(full), fields_sha256=fields_sha(f))
    try:
        if family == "ad2e_monster":
            overlay, actor = adnd2_overlay(f)
            report = adnd2_compile(row["name"], f, overlay)
            if not report["ready"] or report["errors"]:
                raise Unsupported("card does not compile: "
                                  + "; ".join(map(str, report["errors"]))[:200])
            entry.update(kind="creature", rule=overlay, actor=actor,
                         intake={k: f.get(k) for k in INTAKE})
        elif family in ("whfb_wargame", "wh40k_wargame"):
            card, actor = tabletop_card(f, SUFFIX[family])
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
                raise Unsupported(gurps_modifier_gap(f))
        elif family == "prestige_class":
            hd = (f.get("hit_die") or "").strip() or "unread"
            raise Unsupported(f"needs primitive: prestige-class level progression (hit die {hd}; "
                              "BAB, saves and class features by level; engine classes are "
                              "base classes only)")
        elif family == "teatd_realm":
            arch = (f.get("archetype") or "").strip() or "unclassified"
            raise Unsupported(f"setting lore: novel realm ({arch}) with no game statistics")
    except Unsupported as exc:
        entry.update(rule=None, gap=exc.tag)
    return entry


def compile_card(card):
    characters = _scripts("characters")
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "recovered-card.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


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


def build(path):
    rows, shared = recovered_rows(path)
    table = {key: convert(row) for key, row in rows}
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
    valid.cache_clear()
    creature_names.cache_clear()
    return table


def check(path):
    """[(key, problem)] where the export and the committed table disagree."""
    problems = []
    rows, _ = recovered_rows(path)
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
    lines = ["| Family | Recovered rows | Converted | Gap |", "|---|---:|---:|---:|"]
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
    args = p.parse_args(argv)
    if args.build:
        build(args.export or EXPORT)
    if args.check:
        problems = check(args.export or EXPORT)
        for key, problem in problems:
            print(f"{key}: {problem}")
        if problems:
            return 1
    if args.markdown or not (args.build or args.check):
        print(markdown())
    return 0


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    raise SystemExit(main())
