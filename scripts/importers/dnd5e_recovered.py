"""Convert the D&D 5e Codex rows whose text was recovered from the sourcebooks.

The owner's Codex export had 3,881 rows without text. Text for most of them was
recovered from the OCR'd sourcebooks into the private export, where each such
row carries ``"text_source": "recovered"``. Book text is private: it is never
copied into this repository. This module reads the export at run time, the way
the private-Codex tests do (``NEW_PATH_CODEX_EXPORT``), and converts only those
recovered rows of the three 5e families; rows that already had text belong to
other converters and are left alone (``codex_converted`` is False and
``codex_gap`` is None for them).

What is read, all by anchored patterns that cross-check themselves:

* creatures: the stat-block lines ``Armor Class``, ``Hit Points N (XdY + Z)``,
  ``Saving Throws``, the six ability scores (row fields, or the score line when
  every score agrees with its printed modifier), ``Damage Immunities``,
  ``Damage Resistances``, ``Damage Vulnerabilities``, ``Condition
  Immunities``, ``Challenge``, and each attack under ``Actions`` in the fixed
  form ``Melee Weapon Attack: +N to hit, reach X ft. ... Hit: A (XdY + Z) type
  damage``. Every average must equal its dice (an OCR check); the hit points
  and armour class must equal the row fields. The parse becomes a record in
  the 5e-database monster shape and goes through dnd5e.overlay_from_record,
  the same overlay and srd51 layout the SRD monsters use. Multiattack becomes
  a full-round rule only in the fixed counted forms below; everything else is
  listed in the card's ``omitted``.
* weapons: a magic weapon whose base (the row's subtype) is one SRD 5.1 weapon
  and whose text gives exactly one ``+N bonus to attack and damage rolls`` and
  no other damage, becomes that SRD weapon's profile plus N.
* items read by hand (data/dnd5e_recovered/reviewed.json, numbers and enums
  only, each with the sha256 of the text read): save-for-half blasts, timed
  and worn bonuses, an SRD weapon plus a fixed bonus, and SRD 5.1 spells cast
  from an item's charges through dnd5e.compile_spell. A reviewed row whose
  text has since changed is a gap until it is read again. Other items get the
  first fixed 5e item idiom found (ITEM_IDIOMS) as their gap.
* spells: the gates of dnd5e.compile_spell, read from the row fields and the
  text, or the reviewed gap. None of the recovered spells clears them.
* creature stat blocks are read through OCR damage only where the stat block
  checks itself: an ability score counts only when its printed modifier is
  its own, and a garbled hit-dice term only when exactly one reading uses the
  size's die and averages to the row's hit points.

Nothing is inferred from prose beyond these forms. Every other row gets a
specific per-entry gap.

Usage:
    python scripts/importers/dnd5e_recovered.py [--export PATH]
"""

import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.importers import dnd5e as base  # noqa: E402

NAME = "dnd5e_recovered"
FAMILIES = ("dnd5e_creature", "dnd5e_item", "dnd5e_spell")
ENV = "NEW_PATH_CODEX_EXPORT"
# The owner's private export sits beside the repository checkouts, outside Git.
DEFAULT_EXPORT = ROOT.parent / "private" / "codex-build" / "engine_data.json"

Unsupported = base.Unsupported
key = base.key


# --------------------------------------------------------------------------
# The private export
# --------------------------------------------------------------------------

def export_path():
    """The private Codex export, or None when this machine has none (CI)."""
    named = os.environ.get(ENV)
    if named:
        path = Path(named)
        return path if path.is_file() else None
    return DEFAULT_EXPORT if DEFAULT_EXPORT.is_file() else None


@lru_cache(maxsize=1)
def recovered_rows():
    """{(family, book, name key): row} for the recovered 5e rows. A key shared
    with a row that already had text is left out: that row is not ours."""
    from scripts import rule_sources

    path = export_path()
    if path is None:
        return {}
    seen, out = Counter(), {}
    for row in rule_sources.exported(path):
        if row.get("fam") not in FAMILIES:
            continue
        k = (row["fam"], row.get("book"), key(row["name"]))
        seen[k] += 1
        if row.get("text_source") == "recovered" and row.get("full"):
            out[k] = row
    return {k: v for k, v in out.items() if seen[k] == 1}


def text_digest(row):
    return hashlib.sha256(row["full"].encode("utf8")).hexdigest()


def provenance(row):
    return (f"private Codex export, recovered text of {row['fam']} / {row.get('book')} / "
            f"{row['name']} (sha256 {text_digest(row)[:16]})")


def flat(text):
    """One line: hyphenated line breaks joined, OCR quote marks unified."""
    text = text.replace("�", "'").replace("’", "'").replace("‘", "'")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return " ".join(text.split())


# --------------------------------------------------------------------------
# Creatures
# --------------------------------------------------------------------------

SCORE_FIELDS = (("STR", "strength"), ("DEX", "dexterity"), ("CON", "constitution"),
                ("INT", "intelligence"), ("WIS", "wisdom"), ("CHA", "charisma"))
NUMBER = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
SECTION = re.compile(r"(?m)^[\s_\-•]*(actions|reactions|bonus actions|legendary actions|"
                     r"lair actions|mythic actions)\s*$", re.I)
ATTACK = re.compile(
    r"(Melee|Ranged|Melee or Ranged) (Weapon|Spell) Attack: \+(\d+) to hit, "
    r"(reach (\d+) ft\.(?: or range (\d+)/(\d+) ft\.)?|range (\d+)(?:/(\d+))? ft\.)"
    r"(?:,[^.]*\.)?\s*Hit: ")
HEADED = re.compile(r"(Melee|Ranged|Melee or Ranged) (Weapon|Spell) Attack:")
DAMAGE = re.compile(r"(\d+) \((\d+d\d+(?: ?[+-] ?\d+)?)\) ([a-z]+) damage")
USAGE = re.compile(r"^(.*?)\s*\((Recharge (\d)(?:\s*[-–]\s*6)?|(\d)/Day|"
                   r"Recharges after a (?:Short or )?Long Rest)\)$", re.I)


def proficiency(cr):
    """5e proficiency bonus by challenge rating (DMG creature statistics)."""
    text = str(cr).strip()
    value = 0.5 if "/" in text else float(text)
    return 2 + max(0, (int(value) - 1) // 4) if value >= 1 else 2


def average(dice):
    dice_, bonus = base.split_dice(dice)
    n, d = (int(x) for x in dice_.split("d"))
    return n * (d + 1) // 2 + bonus


SCORE_HEAD = re.compile(r"\bSTR DEX CON INT WIS CHA?\b", re.I)
SCORE_PAIR = re.compile(r"(\d{1,2}) ?\(([^()\s]{1,4})\)")
# What may stand between two score pairs on an OCR'd score line: stray
# punctuation and the odd letter the scanner made of a table rule.
SCORE_NOISE = re.compile(r"[\s=~?_:.,;*|'`s\-«—]*")
# A pair whose opening parenthesis the scan lost or read as '4': "1743)".
SCORE_GLUED = re.compile(r"(\d{2,6})\)")


def shown_modifier(score, shown):
    """True when an OCR'd modifier reads as the modifier of ``score``. The
    scans print '+' as '4' or '#' and '-' as '?'; a reading counts only when
    it gives the score's own modifier, so a misread score or modifier fails."""
    want = base.mod(score)
    shown = shown.replace("−", "-").replace("–", "-")
    m = re.fullmatch(r"([+\-#?4]|4\+)?(\d{1,2})", shown)
    if not m:
        return False
    sign, digits = m[1] or "", int(m[2])
    if sign == "4" and digits > 10:
        return False
    if sign in ("-", "?") and want == -digits:
        return True
    if sign in ("+", "#", "4", "4+") and want == digits:
        return True
    if not sign and want == digits:  # "(0)", or "(43)" read as 4 then 3
        return True
    if not sign and len(m[2]) == 2 and m[2][0] == "4" and want == int(m[2][1]):
        return True
    return sign == "4" and len(m[2]) == 1 and want == digits


def scores_from(row, text):
    """The six scores: row fields, else the stat-block score line, read pair
    by pair, when every score agrees with its printed modifier and nothing
    but OCR noise stands between the pairs."""
    f = row["f"]
    if all(short in f for short, _ in SCORE_FIELDS):
        try:
            return {long_: int(f[short]) for short, long_ in SCORE_FIELDS}
        except ValueError:
            raise Unsupported("source: ability score field not a number") from None
    head = SCORE_HEAD.search(text)
    if not head:
        raise Unsupported("source: ability scores not legible (OCR)")
    pos, out = head.end(), {}
    for _, long_ in SCORE_FIELDS:
        pos = SCORE_NOISE.match(text, pos).end()
        m = SCORE_PAIR.match(text, pos)
        if m and shown_modifier(int(m[1]), m[2]):
            out[long_], pos = int(m[1]), m.end()
            continue
        m = SCORE_GLUED.match(text, pos)
        readings = set()
        for n in (1, 2) if m else ():
            score, rest = m[1][:n], m[1][n:]
            for shown in {rest, rest[1:] if rest[:1] == "4" else rest}:
                if shown and shown_modifier(int(score), shown):
                    readings.add(int(score))
        if len(readings) != 1:
            raise Unsupported("source: ability scores not legible (OCR)")
        out[long_], pos = readings.pop(), m.end()
    return out


SIZE_DIE = {"tiny": 4, "small": 6, "medium": 8, "large": 10, "huge": 12, "gargantuan": 20}
HP_LINE = re.compile(r"Hit Points (\d+) \(([0-9d ]{2,9}?)(?: ?([+-]) ?(\d+))?\)")


def hit_dice_from(row, line, hp):
    """The hit dice of the 'Hit Points N (XdY + Z)' line. An OCR'd dice term
    ('17420', '8d 10', '608') is read with 'd' restored only when exactly one
    reading uses the creature's size die and averages to the row's hit
    points."""
    m = HP_LINE.search(line)
    if not m or int(m[1]) != hp:
        raise Unsupported("source: Hit Points line not legible or disagrees with the row")
    flat_ = (m[3] + m[4]) if m[3] else ""
    term = m[2].replace(" ", "")
    if re.fullmatch(r"\d+d\d+", term):
        if average(term + flat_) != hp:
            raise Unsupported("source: hit points disagree with the hit dice (OCR)")
        return term
    die = SIZE_DIE.get(str(row["f"].get("size", "")).strip().lower())
    found = set()
    for i, ch in enumerate(term):
        if ch in "40d" and 0 < i < len(term) - 1:
            n, d = term[:i], term[i + 1:]
            if d == str(die) and n.isdigit() and int(n) > 0 \
                    and average(f"{n}d{d}{flat_}") == hp:
                found.add(f"{n}d{d}")
    if len(found) != 1:
        raise Unsupported("source: Hit Points line not legible or disagrees with the row")
    return found.pop()


def listed(text, label):
    """Items of a 'Label a, b; c' stat-block line, or []."""
    m = re.search(label + r" (.+?)(?= (?:Damage|Condition|Senses|Languages|Challenge|Skills)\b|$)",
                  text)
    if not m:
        return []
    out = []
    for part in m[1].split(";"):
        part = part.strip(" ,.")
        if not part:
            continue
        if re.search(r"nonmagical|silvered|adamantine", part, re.I):
            out.append(part)
        else:
            out += [p.strip() for p in re.split(r",|\band\b", part) if p.strip()]
    return out


def entries(section):
    """[(name, body)] of one stat-block section, split at 'Name. ' heads that
    open a line after a line that ended a sentence. Continuation lines join
    their entry."""
    out, ended = [], True
    for line in section.splitlines():
        line = line.strip(" \t_•")
        if not line:
            continue
        m = re.match(r"([A-Z+][^.:]{0,60}?(?: \([^)]*\))?)\. (.*)$", line)
        if (m and ended
                and not re.match(r"(Hit|Melee|Ranged|The|Each|If|On|A|An|It|Its)\b", m[1])):
            out.append([m[1], m[2]])
        elif out:
            out[-1][1] += "\n" + line
        ended = line.endswith((".", ")", ":"))
    return [(n, flat(b)) for n, b in out]


def parse_attack(label, body):
    """One stat-block attack as a 5e-database action, plus omitted notes."""
    m = ATTACK.search(body)
    if not m or m.start() != 0:
        raise Unsupported("source: attack header not in the stat-block form")
    if (m[1] == "Ranged") != (m[5] is None):
        raise Unsupported("source: attack header gives reach for a ranged or range for a "
                          "melee attack")
    after = body[m.end():]
    first = DAMAGE.match(after)
    if not first:
        raise Unsupported("source: hit damage not in the stat-block form")
    parts, notes, pos = [first], [], first.end()
    rest = after[pos:]
    alt = re.match(r",? or \d+ \(\d+d\d+[^)]*\) [a-z]+ damage (?:when used|if used)[^.,]*", rest)
    if alt:
        notes.append(("two-handed damage option", f"{label}: two-handed damage option"))
        rest = rest[alt.end():]
    extra = re.match(r",? plus ", rest)
    if extra:
        second = DAMAGE.match(rest[extra.end():])
        if not second:
            raise Unsupported("source: added damage not in the stat-block form")
        parts.append(second)
        rest = rest[extra.end() + second.end():]
    for part in parts:
        if average(part[2]) != int(part[1]):
            raise Unsupported("source: damage average disagrees with its dice (OCR)")
    action = dict(name=label, attack_bonus=int(m[3]),
                  desc=body[:m.end() - len("Hit: ")].strip(),
                  damage=[dict(damage_dice=p[2].replace(" ", ""),
                               damage_type=dict(index=p[3])) for p in parts])
    tail = rest.strip(" .")
    if tail:
        dc = re.search(r"\bDC (\d+)\b", tail)
        if dc and "saving throw" in tail:
            action["dc"] = dict(dc_value=int(dc[1]))
        else:
            notes.append(("rider text after the hit damage", f"{label}: rider after the damage"))
    return action, notes


def parse_multiattack(body, attacks, headed):
    """5e-database multiattack actions from the counted forms, and whether the
    entry says more than the count (a rider left out). ``attacks`` are the
    parsed attack actions; ``headed`` is [(name, header kind)] for every
    attack entry in the block, parsed or not, so "makes two melee attacks"
    binds only when the block has exactly one melee attack."""
    if re.search(r"\bor\b", body, re.I):
        raise Unsupported("multiattack choice between options")
    first, _, rest = body.partition(". ")
    first = first.rstrip(".")
    names = {key(a["name"]): a["name"] for a in attacks}

    def find(word):
        w = key(word)
        for cand in (w, w.rstrip("s"), w + "s"):
            if cand in names:
                return names[cand]
        raise Unsupported("multiattack names an action not parsed", word)

    def number(word):
        return NUMBER.get(word) or int(word)

    count = r"(one|two|three|four|five|six|\d)"
    out = None
    m = re.fullmatch(rf"[^:]*?\bmakes {count} (melee |weapon )?attacks?", first)
    if m:
        pool = [n for n, kind in headed if m[2] != "melee " or kind == "Melee"]
        if len(pool) != 1:
            raise Unsupported("multiattack choice between options")
        out = [(pool[0], number(m[1]))]
    m = m or re.fullmatch(rf"[^:]*?\bmakes {count} attacks?: (.+)", first)
    if m and out is None:
        parts = re.findall(rf"{count} (?:attack )?with (?:its|his|her) ([\w' +]+?)(?=,| and |$)",
                           m[2])
        if not parts or sum(number(c) for c, _ in parts) != number(m[1]):
            raise Unsupported("source: multiattack form not parsed")
        out = [(w, number(c)) for c, w in parts]
    m = m or re.fullmatch(rf"[^:]*?\bmakes {count} attacks? with (?:its|his|her) ([\w' +]+)",
                          first)
    if m and out is None:
        out = [(m[2], number(m[1]))]
    m = m or re.fullmatch(rf"[^:]*?\bmakes {count} ([\w' +]+?) attacks?", first)
    if m and out is None:
        out = [(m[2], number(m[1]))]
    if out is None:
        raise Unsupported("source: multiattack form not parsed")
    return [dict(action_name=find(w), count=n, type="melee") for w, n in out], bool(rest.strip())


def creature_record(row):
    """The recovered stat block as a 5e-database monster record, and notes on
    what the parse left out: [(gap tag, omitted text)]."""
    text = row["full"].replace("�", "'")
    line = flat(text)
    f = row["f"]
    try:
        ac, hp = int(f["ac"]), int(f["hp"])
    except (KeyError, ValueError):
        raise Unsupported("source: row lacks a numeric AC or HP") from None
    m = re.search(r"Armor Class (\d+)", line)
    if not m or int(m[1]) != ac:
        raise Unsupported("source: Armor Class line disagrees with the row (OCR)")
    hd = hit_dice_from(row, line, hp)
    if "cr" not in f:
        raise Unsupported("source: row lacks a challenge rating")
    try:
        prof = proficiency(f["cr"])
    except ValueError:
        raise Unsupported("source: challenge rating not a number") from None
    scores = scores_from(row, line)
    proficiencies = []
    m = re.search(r"Saving Throws ((?:(?:Str|Dex|Con|Int|Wis|Cha)\w* ?\+ ?\d+,? ?)+)", line, re.I)
    if m:
        for ab in re.findall(r"(Str|Dex|Con|Int|Wis|Cha)", m[1], re.I):
            proficiencies.append(dict(proficiency=dict(index="saving-throw-" + ab.lower())))
    speed = {}
    for part in str(f.get("speed", "")).split(","):
        sm = re.fullmatch(r"\s*(?:(\w+) )?(\d+) ft\.?\s*(?:\(hover\))?\s*", part)
        if sm:
            speed[sm[1] or "walk"] = sm[2] + " ft."
    sections = list(SECTION.finditer(text))
    actions_at = [s for s in sections if s[1].lower() == "actions"]
    if not actions_at:
        raise Unsupported("source: no Actions section")
    start = actions_at[0]
    later = [s for s in sections if s.start() > start.start()]
    body = text[start.end():later[0].start() if later else len(text)]
    notes, actions, multis, headed = [], [], [], []
    for label, desc in entries(body):
        name, usage = label, None
        um = USAGE.match(label)
        if um:
            name = um[1]
            if um[3]:
                # "Recharge X-6" is read on a d6 (the 5e-database record's dice).
                usage = dict(type="recharge on roll", dice="1d6", min_value=int(um[3]))
            elif um[4]:
                usage = dict(type="per day", times=int(um[4]))
            else:
                usage = dict(type="recharge after rest")
        if key(name) == "multiattack":
            multis.append(desc)
            continue
        if HEADED.match(desc):
            headed.append((name, HEADED.match(desc)[1]))
            try:
                action, more = parse_attack(name, desc)
            except Unsupported as exc:
                notes.append((exc.tag, f"{name}: {exc}"))
                continue
            notes += more
        else:
            action = dict(name=name, desc="")
        if usage:
            action["usage"] = usage
        actions.append(action)
    if not headed:
        notes.append(("source: no attack in the stat-block form under Actions",
                      "Actions: no attack in the stat-block form"))
    attacks = [a for a in actions if "attack_bonus" in a]
    for desc in multis:
        try:
            parts, rider = parse_multiattack(desc, attacks, headed)
            if rider:
                notes.append(("multiattack: rider after the count", "Multiattack: rider text"))
            actions.append(dict(name="Multiattack", multiattack_type="actions", actions=parts))
        except Unsupported as exc:
            notes.append(("multiattack: " + exc.tag, f"Multiattack: {exc}"))
    traits = re.split(r"Challenge[^\n]*\n", text[:start.start()], maxsplit=1)
    specials = [dict(name=n) for n, _ in entries(traits[1])] if len(traits) == 2 else []
    record = {
        "name": row["name"], "type": str(f.get("type", "")).strip().lower(),
        "armor_class": [{"value": ac}], "hit_points": hp, "hit_dice": hd,
        "proficiency_bonus": prof, "proficiencies": proficiencies, "speed": speed,
        **scores, "actions": actions, "special_abilities": specials,
        "damage_immunities": [x.lower() for x in listed(line, "Damage Immunities")],
        "damage_resistances": listed(line, "Damage Resistances"),
        "damage_vulnerabilities": listed(line, "Damage Vulnerabilities"),
        "condition_immunities": [dict(name=x) for x in listed(line, "Condition Immunities")],
    }
    for s in later:
        label = s[1].lower()
        group = {"reactions": "reactions", "legendary actions": "legendary_actions"}.get(label)
        if group:
            record[group] = [dict(name=label)]
        else:
            notes.append((label.rstrip("s"), label))
    return record, notes


def creature_overlay(row):
    """(record, overlay, gaps, actor) for a recovered creature row."""
    if not str(row["f"].get("type", "")).strip():
        raise Unsupported("source: row lacks a creature type")
    record, notes = creature_record(row)
    try:
        _, overlay, gaps, actor = base.overlay_from_record(record, reviewed=True,
                                                           source=provenance(row))
    except Unsupported as exc:
        # No action converted. An attack the parse refused names the gap
        # better than the prose actions that remain.
        refused = Counter(tag for tag, _ in notes if not tag.startswith("multiattack"))
        if refused and exc.tag in (base.PROSE, "source: no actions"):
            raise Unsupported(sorted(refused.items(), key=lambda kv: (-kv[1], kv[0]))[0][0],
                              exc.detail) from None
        raise
    for tag, text in notes:
        gaps[tag] += 1
        overlay["omitted"].append(text)
    overlay["status"] = "5e conversion of recovered Codex text"
    overlay["source"] = overlay["source"].replace("importers/dnd5e.py",
                                                  "importers/dnd5e_recovered.py", 1)
    return record, overlay, gaps, actor


def creature_report(row):
    """Compile the recovered creature through the srd51 layout and its
    generated overlay, as dnd5e.creature_report does for the SRD."""
    import characters

    record, overlay, _, _ = creature_overlay(row)
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "recovered-monster.json"
        over = Path(folder) / "recovered-monster.overlay.json"
        src.write_text(json.dumps(record), encoding="utf8")
        over.write_text(json.dumps(overlay), encoding="utf8")
        return characters.compile_files([src], over, base.LAYOUT)


# --------------------------------------------------------------------------
# Items
# --------------------------------------------------------------------------

BONUS = re.compile(r"\+(\d) bonus to attack and damage rolls made with this (?:magic )?weapon")
DAMAGE_WORDS = re.compile(r"\b\d+d\d+\b|\b(acid|cold|fire|force|lightning|thunder|necrotic|"
                          r"radiant|poison|psychic) damage\b", re.I)


def weapon_base(row):
    sub = str(row["f"].get("subtype") or "").strip().strip("()").strip()
    # The SRD names crossbows "Crossbow, light"; item headers say "light crossbow".
    m = re.fullmatch(r"(light|heavy|hand) crossbow", key(sub))
    weapon = base.records("Equipment").get(f"crossbow, {m[1]}" if m else key(sub))
    if weapon is None or weapon["equipment_category"]["index"] != "weapon":
        raise Unsupported(f"source: base weapon '{sub}' is not one SRD 5.1 weapon")
    return weapon


def compile_item(row, *, attack, damage_bonus):
    """A recovered magic weapon as its SRD base weapon's profile plus its
    bonus. The sheet supplies the wielder's attack total and damage bonus."""
    kind = str(row["f"].get("item_type") or "").strip()
    if kind == "Armor":
        raise Unsupported("needs primitive: worn armour item (AC, Dex cap)")
    if kind != "Weapon":
        raise Unsupported(f"source: {kind.lower() or 'item'} effect only in description")
    weapon = weapon_base(row)
    text = flat(row["full"])
    bonuses = BONUS.findall(text)
    if len(bonuses) != 1:
        raise Unsupported("source: weapon effect only in description (no single +N to attack "
                          "and damage)")
    if DAMAGE_WORDS.search(text):
        raise Unsupported("source: added or changed damage only in description")
    n = int(bonuses[0])
    rule, receipt = base.compile_weapon(weapon["name"], attack=attack + n,
                                        damage_bonus=damage_bonus + n)
    receipt.update(name=row["name"], base_weapon=weapon["name"], magic_bonus=n,
                   source=provenance(row),
                   omitted=["properties in the description other than the +%d bonus" % n])
    return rule, receipt


# Items (and spell gaps) read by hand against the recovered text. data/dnd5e_recovered/reviewed.json
# holds, per row, only numbers, enums, SRD names and short labels of what the
# rule leaves out, with the sha256 of the text that was read. Three kinds:
#   rule:   an abilities.py rule in the codex_other_editions rules.json shape
#           (params bound from the sheet inputs by the same param_value);
#   weapon: an SRD 5.1 weapon plus a fixed magic bonus (base.compile_weapon);
#   spell:  an SRD 5.1 spell cast from the item's charges (base.compile_spell),
#           so the spell's own gates and reviewed omissions apply.
# "gaps" names the reason a reviewed row does not convert.
DATA = Path(__file__).resolve().parent / "data" / "dnd5e_recovered"
CHANGED = "source: recovered text changed since the row was reviewed"


@lru_cache(maxsize=1)
def reviewed():
    path = DATA / "reviewed.json"
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}


def row_key(row):
    return f"{row['fam']}|{row.get('book')}|{row['name']}"


def compile_reviewed(row, **given):
    """(rule, receipt, pools) for a hand-reviewed item row. ``given`` holds
    sheet inputs (attack, damage_bonus, level, mod, dc); missing ones take the
    codex_other_editions SAMPLE."""
    from abilities import bind
    from scripts.importers import codex_other_editions as coe

    entry = reviewed().get("rules", {}).get(row_key(row))
    if entry is None:
        raise KeyError("no reviewed recovered item " + row_key(row))
    if entry["sha256"] != text_digest(row):
        raise Unsupported(CHANGED)
    inputs = dict(coe.SAMPLE)
    for k, v in given.items():
        lo, hi = coe.LIMITS[k]
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError(f"invalid {k} {v!r}")
        inputs[k] = v
    receipt = dict(name=row["name"], book=row.get("book"), source=provenance(row),
                   omitted=list(entry["omitted"]))
    if entry["kind"] == "weapon":
        n = entry["bonus"]
        rule, base_receipt = base.compile_weapon(
            entry["base"], attack=inputs["attack"] + n,
            damage_bonus=inputs["damage_bonus"] + n)
        receipt.update(base_weapon=base_receipt["name"], magic_bonus=n,
                       activation="attack", scope=base_receipt["scope"])
        return rule, receipt, {}
    pools = copy.deepcopy(entry.get("pools", {}))
    if entry["kind"] == "spell":
        (pool,) = pools
        args = dict(cost={pool: entry["charges"]}, level=inputs["level"])
        if "slot_level" in entry:
            args["slot_level"] = entry["slot_level"]
        spell_row = base.records("Spells")[key(entry["spell"])]
        if spell_row.get("attack_type"):
            args["attack"] = entry.get("attack", inputs["attack"])
        if spell_row.get("dc") and spell_row.get("damage"):
            args["dc"] = entry.get("dc", inputs["dc"])
        if spell_row.get("heal_at_slot_level"):
            args["mod"] = inputs["mod"]
        try:
            rule, spell_receipt = base.compile_spell(entry["spell"], **args)
        except Unsupported as exc:
            raise Unsupported("spell from the item: " + exc.tag, exc.detail) from None
        receipt.update(spell=spell_receipt["name"], activation="item",
                       scope=spell_receipt["scope"],
                       omitted=spell_receipt["omitted"] + receipt["omitted"])
        return rule, receipt, pools
    params = {p["name"]: coe.param_value(p, inputs) for p in entry["params"]}
    rule = bind(copy.deepcopy(entry["rule"]), params)
    receipt.update(activation=entry["activation"], scope=entry["scope"])
    return rule, receipt, pools


def reviewed_gap(row):
    """The reviewed reason a row does not convert, or None if not reviewed."""
    entry = reviewed().get("gaps", {}).get(row_key(row))
    if entry is None:
        return None
    return entry["gap"] if entry["sha256"] == text_digest(row) else CHANGED


COMBAT_TERMS = re.compile(r"\d+d\d+|\bdamage\b|\battack\b|\bsaving throw\b|\bAC\b|"
                          r"\bArmor Class\b|\bhit points\b|\bresistance\b|\bimmun|"
                          r"\bDC \d|\bcast\b", re.I)
NO_COMBAT = "source: no combat rule in the text (no damage, attack, save, AC, hit points or spell)"


# Unreviewed items, in order: the first idiom found names the gap. Each is a
# fixed phrase of the 5e item template, not an interpretation of the prose.
ITEM_IDIOMS = (
    (re.compile(r"bonus to (?:your )?spell attack rolls|saving throw DCs? of your", re.I),
     "needs primitive: bonus to the bearer's spell attack rolls and save DC"),
    (re.compile(r"\bsummons?\b", re.I),
     "source: summoned creature's stat block is not in the entry"),
    (re.compile(r"\bcast (?:the |one of the following )?", re.I), None),  # spells: below
    (re.compile(r"\bresistance to\b", re.I),
     "needs converter: resistance granted by the item (abilities DAMAGE_RESPONSE halve.<kind>)"),
    (re.compile(r"\b(?:dis)?advantage\b", re.I), "needs primitive: advantage or disadvantage"),
)


def item_gap(row):
    """Why an item row that is neither converted nor reviewed has no rule."""
    text = flat(row["full"])
    if not COMBAT_TERMS.search(text):
        return NO_COMBAT
    kind = str(row["f"].get("item_type") or "").strip()
    if kind in ("Weapon", "Armor"):
        try:
            compile_item(row, **SAMPLE)
        except Unsupported as exc:
            return exc.tag
        return None
    for pattern, gap in ITEM_IDIOMS:
        if not pattern.search(text):
            continue
        if gap:
            return gap
        # A spell the importer compiles (dnd5e.SPELL_OMITTED) would make the
        # row convertible: say so rather than hide it under a missing primitive.
        named = [s for s in base.SPELL_OMITTED
                 if re.search(r"(?<!mass )\b" + re.escape(s) + r"\b", text, re.I)]
        return ("source: spell cast from the item not reviewed (" + ", ".join(named) + ")"
                if named else
                "spell from the item: none is a compiled SRD 5.1 damage or healing spell")
    try:
        compile_item(row, **SAMPLE)
    except Unsupported as exc:
        return exc.tag
    return None


# --------------------------------------------------------------------------
# Spells
# --------------------------------------------------------------------------

SPELL_DAMAGE = re.compile(r"(\d+d\d+)(?: ?\+ ?\d+)? ([a-z]+) damage")


def spell_gap(row):
    """The first gate of dnd5e.compile_spell the recovered spell fails."""
    f = row["f"]
    text = flat(row["full"])
    damage = {m[2] for m in SPELL_DAMAGE.finditer(text)}
    if not damage and not re.search(r"regains? (?:a number of )?hit points", text):
        return base.PROSE
    if re.search(r"\bprayer (?:attack|save)", text, re.I):
        return "source: prayer attack or save DC (not a 5e casting statistic)"
    if f.get("casting_time") != "1 action":
        return "casting time " + str(f.get("casting_time"))
    if f.get("duration") != "Instantaneous":
        return "damage over a duration"
    if len(damage) > 1:
        return "multiple damage parts"
    return "source: rules text not reviewed"


# --------------------------------------------------------------------------
# Codex rows
# --------------------------------------------------------------------------

SAMPLE = dict(attack=5, damage_bonus=2)


def _item_result(row):
    from scripts.importers import codex_other_editions as coe

    if row_key(row) in reviewed().get("rules", {}):
        rule, _, pools = compile_reviewed(row)
        try:
            coe.validate_rule(rule, pools)
        except (ValueError, KeyError, TypeError) as exc:
            return False, "rule does not validate: " + str(exc)
        return True, None
    gap = reviewed_gap(row) or item_gap(row)
    if gap:
        return False, gap
    rule, _ = compile_item(row, **SAMPLE)
    base._validate(rule)
    return True, None


@lru_cache(maxsize=None)
def _row_result(family, book, name):
    row = recovered_rows().get((family, book, key(name)))
    if row is None:
        return False, None
    try:
        if family == "dnd5e_creature":
            report = creature_report(row)
            if not report["ready"]:
                return False, "compile error: " + "; ".join(report["errors"])
            return True, None
        if family == "dnd5e_item":
            return _item_result(row)
        return False, reviewed_gap(row) or spell_gap(row)
    except Unsupported as exc:
        return False, exc.tag


def codex_converted(edition, family, book, name):
    if edition != "5e" or family not in FAMILIES:
        return False
    return _row_result(family, book, name)[0]


def codex_gap(edition, family, book, name):
    if edition != "5e" or family not in FAMILIES:
        return None
    return _row_result(family, book, name)[1]


def results():
    """[{family, book, name, converted, gap}] for every recovered 5e row."""
    out = []
    for (family, book, _), row in sorted(recovered_rows().items(), key=lambda kv: str(kv[0])):
        ok, gap = _row_result(family, book, row["name"])
        out.append(dict(family=family, book=book, name=row["name"], converted=ok, gap=gap))
    return out


def summary(items):
    out = {}
    for family in FAMILIES:
        mine = [x for x in items if x["family"] == family]
        gaps = Counter(x["gap"] for x in mine if not x["converted"])
        out[family] = dict(rows=len(mine), converted=sum(x["converted"] for x in mine),
                           gaps=dict(sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--export", type=Path)
    args = parser.parse_args(argv)
    if args.export:
        os.environ[ENV] = str(args.export)
    if export_path() is None:
        raise SystemExit("no private Codex export (set " + ENV + ")")
    print(json.dumps(summary(results()), indent=2))


if __name__ == "__main__":
    main()
