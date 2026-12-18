"""Deterministic stat-block parsers: WFRP 2e creatures and Warhammer unit
profiles to engine fight cards.

Nothing here reads prose for meaning. A WFRP row's structured fields (WS, BS,
S, T, Ag, Int, WP, Fel, A, W, M, weapons, talents) and its "Armour Points" /
"Armour (...)" line, and a wargame row's profile line (M WS BS S T W I A Ld
Sv) plus its listed special-rule names, are mapped by the fixed tables below.
The d20 numbers come from labelled fixtures (FIXTURE_WFRP, FIXTURE_TABLETOP):
no Warhammer-to-3.5 conversion is an owner ruling. The fixtures follow the
campaign's system-translator rates (Wounds x5 HP; percentile characteristic
to 3.5 score 20-30 -> 8-10, 31-40 -> 10-12, ... 71-80 -> 18-22).
"""

import re
from functools import lru_cache


class Unsupported(ValueError):
    """A row that does not compile, with a tag naming the first gap."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


# --------------------------------------------------------------------------
# Labelled fixtures
# --------------------------------------------------------------------------

FIXTURE_WFRP = dict(
    hp_per_wound="Wounds x 3.5, rounded up (the table's x 3-4)",
    score="10 + (characteristic - 30) / 5, floored",
    bab="(WS - 25) // 5, minimum 0 (ranged: BS)",
    hd="max(1, melee BAB); saves +HD//3 plus Con (T), Dex (Ag), Wis (WP) modifiers",
    ac="10 + Dex modifier + round(1.6 x body Armour Points)",
    defense="3 + (10 + (WS - 30) // 5) // 2",
    dice="weapon modifier vs SB: <=-3 1d4, -2 1d4, -1 1d6, 0 1d8, +1 1d10, +2 1d12, "
    "+3 2d8, +4 2d10, >=5 2d12; Impact two steps up",
    speed="Movement x 7.5 ft, to the nearest 5",
)
FIXTURE_WFRP_LABEL = (
    "WFRP 2e by the translator tables (percentile characteristic -> 3.5 score, HP = "
    "Wounds x 3.5, WS and BS -> attack total); not in the tables: AC 10 + Dex + 1.6 x "
    "body AP, hybrid parry 3 + WS skill/2")
FIXTURE_TABLETOP = dict(
    characteristic="WFB PROFILE -> D&D 3.5e (wargame-profile-conversion.md): S to STR, "
    "T to CON with natural armour and DR, I to DEX, Ld to WIS and CHA, WS to the attack "
    "total and Hit Dice, M to speed",
    wounds="hit points from Hit Dice and CON; Tier 3 and above from the tier's range, "
    "placed by W",
    save="armour save n+ -> AC +2 x (7 - n) (Sv 3+ = full plate +8)",
    weapon="hand weapon at the model's S: every WHFB model carries one",
    source="Warhammer Fantasy Battle only: a 40K tabletop profile is not a source",
)
FIXTURE_TABLETOP_LABEL = (
    "Warhammer Fantasy profile by the translator's WFB tables; not in the tables: armour "
    "save n+ as AC +2(7-n), a hand weapon at the model's S")


def _tables():
    """scripts/translator_scores.py: the translator skill's tables."""
    import importlib
    import sys
    from pathlib import Path
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)
    return importlib.import_module("translator_scores")


def score(characteristic):
    """A WFRP percentile characteristic as a 3.5e score (the translator's
    "WFRP PERCENTILE -> BOTH SYSTEMS" table)."""
    t = _tables()
    return t.band(t.PERCENTILE, characteristic)


def wfrp_hp(wounds):
    """WFRP Wounds x 3-4 (the same file's wounds rule): x 3.5, rounded up."""
    return (wounds * 7 + 1) // 2


def mod(characteristic):
    return (score(characteristic) - 10) // 2


def bab(skill):
    return max(0, (skill - 25) // 5)


def attack(skill):
    """The 3.5e attack total for a WS or BS (translator_scores.percentile_attack)."""
    return _tables().percentile_attack(skill)


def ap_to_ac(ap):
    return int(ap * 1.6 + 0.5)


def speed_ft(m):
    return max(5, int(m * 7.5 / 5 + 0.5) * 5)


STEPS = ["1d4", "1d4", "1d6", "1d8", "1d10", "1d12", "2d8", "2d10", "2d12"]


def dice_for(wmod, impact=False):
    i = max(-3, min(5, wmod)) + 3 + (2 if impact else 0)
    return STEPS[min(i, len(STEPS) - 1)]


# --------------------------------------------------------------------------
# Weapons (WFRP 2e Foundry data, vendor/wfrp2e-foundry, via other_editions)
# --------------------------------------------------------------------------

ALIASES = {
    "hand weapon": "hand weapon (sword, etc)",
    "sword": "hand weapon (sword, etc)",
    "common sword": "hand weapon (sword, etc)",
    "quarterstaff": "quarter staff",
    "staff": "quarter staff",
    "demilance": "demilance (cavalry spear)",
    "knuckle-dusters": "gauntlet/knuckle-duster",
    "knuckle-duster": "gauntlet/knuckle-duster",
    "throwing axe": "throwing axe / hammer",
    "throwing axes": "throwing axe / hammer",
    "throwing hammer": "throwing axe / hammer",
    "throwing dagger": "throwing dagger / star",
    "throwing daggers": "throwing dagger / star",
    "javelins": "javelin",
    "fists": "unarmed",
    "spears": "spear",
    "daggers": "dagger",
    "hand weapons": "hand weapon (sword, etc)",
    "flails": "flail",
    "elf bow": "elfbow",
    "great weapons": "great weapon",
    "choppa": "hand weapon (sword, etc)",
    "choppas": "hand weapon (sword, etc)",
    "lances": "lance",
    "cudgel": "hand weapon (sword, etc)",
    "club": "hand weapon (sword, etc)",
    "axe": "hand weapon (sword, etc)",
    "mace": "hand weapon (sword, etc)",
    "hammer": "hand weapon (sword, etc)",
    "pistols": "pistol",
    "main gauches": "main gauche",
    "rapiers": "rapier",
    "shields": "shield",
    "great hammer": "great weapon",
    "great sword": "great weapon",
    "great axe": "great weapon",
    "two-handed axe": "great weapon",
    "two-handed sword": "great weapon",
    "cutlass": "hand weapon (sword, etc)",
    "stiletto": "dagger",
    "knife": "dagger",
    "knives": "dagger",
    "throwing knives": "throwing dagger / star",
    "throwing stars": "throwing dagger / star",
    "unarmed strike": "unarmed",
    "hand weap0n": "hand weapon (sword, etc)",
}
NATURAL = {
    "claws", "claw", "teeth", "bite", "fangs", "hooves", "horns", "huge horns", "horn",
    "tail", "spiked tail", "tentacles", "tentacle", "beak", "mandibles", "pincer hand",
    "pincers", "talons", "tusks", "stinger", "sting", "gore", "lick", "jaws", "trunk",
    "wings", "slam", "fist", "great claws", "razor claws", "natural weapons",
    "pseudopodia", "lash organ", "tongue", "barbs", "bites",
}


def _weapon_record(index, name):
    """The vendored weapon a stat-block name denotes: the whole name, then its
    last word ("Silver Dagger"), then its first ("Unarmed Strike")."""
    words = " ".join(name.casefold().split())
    for k in (words, words.split()[-1] if words else "", words.split()[0] if words else ""):
        k = ALIASES.get(k, k)
        if k.startswith("hand weap"):
            k = "hand weapon (sword, etc)"
        for rel, row in index.get(k, ()):
            if row.get("type") == "weapon":
                return row
    return None


EXPLICIT = re.compile(r"(\d+)d10\s*([+\-–]\s*\d+)?")


def top_level(text, seps=",;"):
    """Split on separators outside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in text or "":
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch in seps and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


PREFIX = re.compile(r"^(?:\d+|two|three|four|a pair of|pair of|best crafted|good crafted|"
                    r"superior|good|best|various|poor|common)\s+", re.I)


def split_weapons(text):
    """[(name, detail or None, alternatives)] from a WFRP weapons field."""
    out = []
    for part in top_level(text):
        part = part.strip().strip(".")
        if not part:
            continue
        options = re.split(r"\s+or\s+(?![^()]*\))", part)
        first = options[0]
        for piece in re.split(r"\s+and\s+(?![^()]*\))", first):
            piece = piece.strip()
            while PREFIX.match(piece):
                piece = PREFIX.sub("", piece, count=1)
            m = re.match(r"^(.+?)(?:\s+with\s+[\w ]+?)?\s*(?:\((.*)\))?$", piece, re.S)
            if not m:
                continue
            name, detail = m[1].strip(), m[2]
            # "Hand Weapon (Sword) (1d10+3)": the last group holds the numbers.
            inner = re.match(r"^(.*?)\s*\(([^()]*)\)$", name)
            if inner and detail is None:
                name, detail = inner[1], inner[2]
            elif inner:
                name = inner[1]
            out.append((name, detail, options[1:]))
    return out


def weapon_effect(name, detail, stats, index, natural_ok, omitted):
    """(label, profile effect) for one WFRP weapon, or None (omitted)."""
    sb, smod = stats["sb"], mod(stats["s"])
    row = _weapon_record(index, name)
    low = name.casefold()
    natural = False
    last = low.split()[-1] if low.split() else ""
    if row is None and (low in NATURAL or (natural_ok and last in NATURAL)):
        natural = True
        row = _weapon_record(index, "hand weapon")  # Natural Weapons: a hand weapon
    if row is None:
        raise Unsupported("weapon not in the WFRP 2e weapon table", name)
    data = row["data"]
    qualities = {q.strip().casefold() for q in data["qualities"]["value"].split(",") if q.strip()}
    base = data["damage"]["value"].strip()
    ranged = bool(str(data["range"].get("long") or "").strip("0 "))
    ranged = ranged or data["weaponGroup"]["value"] in ("bow", "crossbow", "blackpowder",
                                                         "engineering", "sling")
    detail = detail or ""
    if "armour piercing" in detail.casefold():
        qualities.add("armour piercing")
    if "impact" in detail.casefold():
        qualities.add("impact")
    m_sb = re.search(r"SB\s*([+\-–]\s*\d+)?\s*Damage", detail, re.I)
    m_total = EXPLICIT.search(detail)
    if base.upper().startswith("SB"):
        wmod = int((base[2:] or "0").replace(" ", ""))
        uses_sb = True
    elif re.fullmatch(r"\d+", base):
        wmod, uses_sb = int(base) - 3, False
    else:
        raise Unsupported("weapon damage formula", f"{name} {base}")
    if m_sb:
        wmod, uses_sb = int((m_sb[1] or "0").replace("–", "-").replace(" ", "")), True
    elif m_total:
        total = int((m_total[2] or "0").replace("–", "-").replace(" ", ""))
        wmod = total - sb if uses_sb else total - 3
    effect = dict(op="profile", dice=dice_for(wmod, "impact" in qualities))
    if ranged:
        rng = re.search(r"Range\s+(\d+)\s*/\s*(\d+)", detail)
        long_yd = int(rng[2]) if rng else int(str(data["range"].get("long") or 0) or 0)
        if not long_yd:
            raise Unsupported("ranged weapon without a range", name)
        effect.update(accuracy=attack(stats["bs"]),
                      bonus=smod if uses_sb else 0, ranged=True, max_range=long_yd * 3)
    else:
        two = bool(data["twohanded"]["value"])
        bonus = smod + (smod // 2 if two and smod > 0 else 0) if uses_sb else 0
        own = re.search(r"WS\s+(\d+)", detail)  # a weapon's own WS (Superior, Poor)
        effect.update(accuracy=attack(int(own[1]) if own else stats["ws"]),
                      bonus=bonus + stats["melee_bonus"])
        effect["power_category"] = ("natural" if natural else "two_hand" if two else
                                    "light" if wmod <= -3 else "one_hand")
    for q in sorted(qualities - {"impact"}):
        omitted.append(f"{name}: quality {q}")
    label = name.title() if not natural else name.capitalize()
    if _short(name) != name:
        label = row["name"]  # the vendored weapon's own name, not the field text
    return label, effect


# --------------------------------------------------------------------------
# WFRP 2e creatures
# --------------------------------------------------------------------------

def _int(x):
    m = re.match(r"^\s*(\d+)", str(x or ""))
    return int(m[1]) if m else None


def _names(text):
    return [re.sub(r"\s*\(.*$", "", t).strip() for t in
            re.split(r",\s*(?![^()]*\))", text or "") if t.strip()]


ARMOUR_CLASS = {"light": 1, "medium": 3, "heavy": 5}
TALENT_NOTES = {
    "frightening": "Frightening (causes Fear)", "terrifying": "Terrifying (causes Terror)",
    "unsettling": "Unsettling", "flier": "Flier (fly movement)", "undead": "Undead traits",
    "daemonic aura": "Daemonic Aura", "ethereal": "Ethereal", "frenzy": "Frenzy",
    "night vision": "Night Vision", "will of iron": "Will of Iron",
    "strike to injure": "Strike to Injure (critical value)",
    "strike to stun": "Strike to Stun", "lightning parry": "Lightning Parry",
    "disarm": "Disarm", "dark magic": "spellcasting (Magic characteristic)",
    "petty magic": "spellcasting (Magic characteristic)",
    "lesser magic": "spellcasting (Magic characteristic)",
    "dark lore": "spellcasting (Magic characteristic)",
    "arcane lore": "spellcasting (Magic characteristic)",
    "divine lore": "spellcasting (Magic characteristic)",
    "regenerate": "Regeneration", "mutations": "Chaos mutations",
}


SECONDARY = ("A", "W", "SB", "TB", "M", "Mag", "IP", "FP")


def secondary_profile(full):
    """{A, W, SB, TB, M, ...} from a stat block's 'Secondary Profile' table
    (labels, then one row of values, or Starting / Advance / Current rows:
    the Current row is the creature's)."""
    m = re.search(r"Secondary Profile\s+((?:\S+\s+){8})(.*)", full or "", re.S)
    if not m or m[1].split() != list(SECONDARY):
        return {}
    tokens = m[2].split()
    if "Current" in tokens[:40]:
        i = tokens.index("Current") + 1
    elif tokens and tokens[0] == "Starting":
        i = 1
    else:
        i = 0
    values = tokens[i:i + 8]
    if len(values) < 8:
        return {}
    return {k.casefold(): v for k, v in zip(SECONDARY, values)}


def wfrp_stats(f, full=None):
    """Characteristics of a WFRP 2e row; Unsupported when a combat field is
    missing. A, W, SB and M missing from the structured fields are read from
    the stat block's Secondary Profile table. A Mindless creature (WP '-')
    gets no Will Power modifier."""
    stats = {}
    for k in ("ws", "bs", "s", "t", "ag"):
        v = _int(f.get(k))
        if v is None:
            raise Unsupported("source: characteristic missing", k.upper())
        stats[k] = v
    stats["wp"] = _int(f.get("wp"))
    for k in ("int", "fel"):
        stats[k] = _int(f.get(k))
    second = secondary_profile(full)
    w = _int(f.get("w") or f.get("wounds") or second.get("w"))
    if not w:
        raise Unsupported("source: no Wounds (career template, not a combatant)")
    a = _int(f.get("a") or f.get("attacks") or second.get("a"))
    if not a:
        raise Unsupported("source: no Attacks characteristic")
    stats.update(w=w, a=a, sb=_int(f.get("sb") or second.get("sb")) or stats["s"] // 10,
                 m=_int(f.get("m") or f.get("movement") or second.get("m")) or 4)
    return stats


def body_ap(full, talents, f, omitted):
    """Body Armour Points: the row's Armour Points / Armour line, else its
    armour class, plus Scales (n) when no total line is given."""
    text = full or ""
    m = re.search(r"Armour Points:[^\n]*?Body\s+(\d+)", text)
    if m:
        return int(m[1]), "Armour Points line"
    m = re.search(r"Armour \((?:Light|Medium|Heavy)\):[^()]*\(([^)]*)\)", text, re.S)
    worn = None
    if m:
        b = re.search(r"Body\s+(\d+)", m[1])
        worn = int(b[1]) if b else 0
    elif f.get("armour"):
        cls = f["armour"].split()[0].casefold()
        if cls in ARMOUR_CLASS:
            worn = ARMOUR_CLASS[cls]
            omitted.append(f"armour {f['armour']}: body AP {worn} from its class")
        elif "plate" in f["armour"].casefold():
            worn = 5
        elif "mail" in f["armour"].casefold():
            worn = 3
    scales = 0
    for t in re.split(r",\s*(?![^()]*\))", talents):
        s = re.match(r"^\s*Scales\s*\((\d+)\)", t)
        if s:
            scales = int(s[1])
    return (worn or 0) + scales, "worn armour and Scales"


def weapons_line(full):
    """The stat block's 'Weapons:' line, joined across wrapped lines (a line
    continues while it ends in a comma or an open parenthesis)."""
    lines = (full or "").split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^\s*Weapons?:\s*(.*)$", line)
        if not m:
            continue
        text = m[1].strip()
        j = i + 1
        while j < len(lines) and (text.endswith(",") or text.count("(") > text.count(")")
                                  or text.endswith("-")) and j <= i + 3:
            text += (" " if not text.endswith("-") else "") + lines[j].strip()
            j += 1
        return text if text.casefold() != "none" else None
    return None


def fixed_attack(label, spec, stats):
    """A prose-stated attack: 'a Damage N hit' (no SB) or 'SB+n Damage'."""
    if "damage" in spec:
        dice, bonus = dice_for(spec["damage"] - 3), 0
    else:
        dice, bonus = dice_for(spec["sb"], spec.get("impact", False)), mod(stats["s"])
        bonus += stats["melee_bonus"]
    if spec.get("range"):
        # A stated missile weapon: BS, Agility, range in yards.
        effect = dict(op="profile", accuracy=attack(stats["bs"]), dice=dice,
                      bonus=0, ranged=True, max_range=spec["range"] * 3)
    else:
        effect = dict(op="profile", accuracy=attack(stats["ws"]), dice=dice,
                      bonus=bonus, power_category="natural")
    if spec.get("ignores_armour"):
        effect["touch"] = True  # 'ignores all Armour Points': a touch attack
    if spec.get("kind"):
        effect["damage_kind"] = spec["kind"]
    return label, effect


def poison_rider(spec):
    """'Toughness Test (difficulty) or suffer N additional Wounds': a Fort save
    against the FIXTURE_WFRP test DC, for N x hp_per_wound damage."""
    value = wfrp_hp(spec["wounds"]) if "wounds" in spec else dice_for(spec["damage"] - 3)
    return dict(op="energy", kind="poison", target="other", save="fort",
                dc=test_dc(spec.get("test", 0)), value=value)


def test_dc(modifier):
    """WFRP test difficulty (percent modifier) as a d20 DC: Average (+0) 15,
    2 DC per 10%: Challenging (-10%) 17, Hard (-20%) 19, Routine (+10%) 13."""
    return 15 - modifier // 5


def _short(name):
    """A weapon name fit for the committed table; anything longer or odder
    (stat-block prose the export spilled into a field) is not copied."""
    name = " ".join(name.split())
    ok = len(name) <= 32 and re.fullmatch(r"[\w'’ ()/,+\-]+", name)
    return name if ok else "(unparsed entry)"


def wfrp_card(row, index, extra=None):
    """(card, gaps, actor) for a WFRP 2e creature row of the Codex export.
    ``extra`` is the row's hand translation of its prose (prose.json)."""
    extra = extra or {}
    f = row.get("f") or {}
    stats = wfrp_stats(f, row.get("full"))
    talents = ", ".join(x for x in (f.get("talents"), f.get("traits")) if x)
    talent_names = {t.casefold() for t in _names(talents)}
    omitted, gaps = [], {}
    stats["melee_bonus"] = 1 if "strike mighty blow" in talent_names else 0
    natural_ok = bool({"natural weapons", "natural"} & talent_names) or bool(
        re.search(r"Natural Weapons", talents))
    abilities, melee = {}, []
    weapons = []
    # The stat block's own Weapons line, else the export's weapons field.
    listed = weapons_line(row.get("full")) or f.get("weapons")
    for name, detail, alternatives in split_weapons(listed):
        k = name.casefold()
        if (any(r.get("type") in ("talent", "skill") for _, r in index.get(k.rstrip("r"), ()))
                or k in ("group", "specialist weapon group", "s", "")):
            # Talents the export spilled into the weapons field.
            continue
        weapons.append((name, detail, alternatives))
    if not weapons and natural_ok:
        weapons = [("Natural Weapons", None, [])]
    for name, detail, alternatives in weapons:
        try:
            label, effect = weapon_effect(name, detail, stats, index, natural_ok, omitted)
        except Unsupported as exc:
            gaps[exc.tag] = gaps.get(exc.tag, 0) + 1
            omitted.append(f"weapon {_short(name)}: {exc.tag}")
            continue
        for alt in alternatives:
            omitted.append(f"{_short(name)}: alternative {_short(alt)} not carded")
        while label in abilities:
            label += " (again)"
        abilities[label] = dict(time="main", effects=[effect])
        if not effect.get("ranged"):
            melee.append((label, effect))
    for spec in extra.get("attacks", []):
        label, effect = fixed_attack(spec["label"], spec, stats)
        abilities[label] = dict(time="main", effects=[effect])
        if not effect.get("ranged"):
            melee.append((label, effect))
    if not abilities and natural_ok:
        # The weapons field holds no weapon (talents or prose spilled into
        # it), but the creature has Natural Weapons: a hand weapon.
        label, effect = weapon_effect("Natural Weapons", None, stats, index, True, omitted)
        abilities[label] = dict(time="main", effects=[effect])
        melee.append((label, effect))
    if not abilities:
        raise Unsupported(sorted(gaps, key=lambda k: (-gaps[k], k))[0] if gaps
                          else "source: no weapons listed")
    for label, effect in melee:
        impact = extra.get("impact", [])
        if "all" in impact or label in impact or (
                "natural" in impact and effect.get("power_category") == "natural"):
            steps = STEPS.index(effect["dice"])
            effect["dice"] = STEPS[min(steps + 2, len(STEPS) - 1)]
        poison = extra.get("poison")
        if poison and (poison.get("weapons") == "all" or (
                poison.get("weapons") == "natural" and effect.get("power_category") == "natural")):
            effect["on_hit"] = [poison_rider(poison)]
    if stats["a"] > 1 and melee:
        best_label, best = max(melee, key=lambda kv: (_dice_avg(kv[1]["dice"]) + kv[1]["bonus"],
                                                      kv[1]["accuracy"]))
        full = dict(best, offsets=[0] * stats["a"])
        abilities = {f"{best_label} ({stats['a']} attacks)": dict(
            time="main", full_round=True, effects=[full]), **abilities}
    ap, ap_basis = body_ap(row.get("full"), talents, f, omitted)
    if extra.get("ap") and ap_basis != "Armour Points line":
        ap += extra["ap"]
        ap_basis += f", natural AP {extra['ap']} stated in the text"
    if stats["wp"] is None:
        omitted.append("Will Power '-' (Mindless): no Will modifier")
    dex, con, wis = mod(stats["ag"]), mod(stats["t"]), mod(stats["wp"] or 30)
    hd = _tables().hit_dice(attack(stats["ws"]))
    poor = hd // 3
    skill = 10 + (stats["ws"] - 30) // 5
    for t in sorted(talent_names):
        note = TALENT_NOTES.get(t)
        if note:
            omitted.append("talent " + note)
            gaps[note] = gaps.get(note, 0) + 1
    card = {
        "system": "35",
        "status": "WFRP 2e Codex stat block conversion",
        "scope": "WFRP characteristics, Wounds, Attacks, weapons and body Armour Points under "
        "the labelled fixture; everything else is listed under omitted.",
        "reviewed": False,
        "hp": wfrp_hp(stats["w"]),
        "ac": 10 + dex + ap_to_ac(ap),
        "touch": 10 + dex,
        "dr": 0,
        "sr": 0,
        "defense": 3 + skill // 2,
        "initiative": dex,
        "bab": attack(stats["ws"]) - mod(stats["s"]),
        "hd": hd,
        "saves": {"fort": poor + con, "ref": poor + dex, "will": poor + wis},
        "abilities": abilities,
        # The attack routine (A) before the single attack.
        "policy": list(abilities),
        "omitted": omitted + [f"Toughness Bonus {stats['t'] // 10} soak: folded into HP and Fort"],
        "notes": [f"body AP {ap} ({ap_basis})"],
    }
    # The block's own d100 characteristics for d100 tests (abilities.D100_TEST);
    # none is read by the fixture above. Mindless "-" stays out.
    card["characteristics"] = {k: stats[k] for k in ("ws", "bs", "s", "t", "ag", "int", "wp", "fel")
                               if stats.get(k) is not None}
    return card, gaps, dict(speed=speed_ft(stats["m"]))


def _dice_avg(d):
    n, s = d.split("d")
    return int(n) * (int(s) + 1) / 2


# --------------------------------------------------------------------------
# Wargame profiles
# --------------------------------------------------------------------------

FIELDS = ("M", "WS", "BS", "S", "T", "W", "I", "A", "Ld")
CLEAN = re.compile(r"^(\d+)(?:\(\d+\))?[.\-]?$")


def parse_profile(text):
    """{field: value string} from an 'M 4 WS 3 ...' profile line. Second-edition
    rows whose column labels were lost ('c1 4 c2 3 ...') read as M WS BS S T W
    I A Ld when there are exactly nine columns (or ten with Ld 10 split)."""
    tokens = text.split()
    if tokens and re.fullmatch(r"c\d+", tokens[0]):
        values = tokens[1::2]
        if len(values) == 10 and values[8:] == ["1", "0"]:
            values = values[:8] + ["10"]
        if len(values) != 9:
            raise Unsupported("source: unlabelled profile columns", str(len(values)))
        return dict(zip(FIELDS, values))
    out = {}
    i = 0
    while i < len(tokens) - 1:
        k, v = tokens[i], tokens[i + 1]
        if k in ("Points",):
            i += 2
            continue
        out[k] = v
        i += 2
    return out


SPECIAL = re.compile(r"specia\s?l\s+rules?\s*(?:\(([^()]{1,60})\)\s*)?:\s*(.*?)(?:\n\s*\n|$)",
                     re.I | re.S)
NAMED = {
    "fear": "Fear", "terror": "Terror", "regeneration": "Regeneration (ward save)",
    "killing blow": "Killing Blow", "heroic killing blow": "Killing Blow",
    "poisoned attacks": "Poisoned Attacks", "hatred": "Hatred (re-roll misses)",
    "always strikes first": "Always Strikes First", "armour piercing": "Armour Piercing",
    "magic resistance": "Magic Resistance (ward save vs spells)", "fly": "Fly",
    "flying cavalry": "Fly", "hover": "Fly", "ethereal": "Ethereal",
    "impact hits": "Impact Hits", "random attacks": "Random Attacks",
    "daemonic": "Daemonic (ward save)", "undead": "Undead",
    "immune to psychology": "Immune to Psychology", "unbreakable": "Unbreakable",
    "stubborn": "Stubborn", "devastating charge": "Devastating Charge",
    "predatory fighter": "Predatory Fighter", "preferred enemy": "Preferred Enemy",
    "feel no pain": "Feel No Pain", "eternal warrior": "Eternal Warrior",
    "rending": "Rending", "furious charge": "Furious Charge",
}


def special_rules(full):
    """Listed special-rule names (the 'SPECIAL RULES: a, b, c.' line). A list
    headed with the models it is for ('SPECIAL RULES (Grymloq): ...') gives
    each name '(Grymloq only)'."""
    names = []
    for m in SPECIAL.finditer(full or ""):
        whose = re.sub(r"\s+", " ", m[1]).strip() if m[1] else None
        # A special character's list stops at the full stop before its
        # first rule's description ("Cold-blooded, Scaly Skin (4+). Sacred
        # Spawning of Xhotl: ...").
        body = re.split(r"\.\s+(?=[A-Z][^.,]{2,40}:)", m[2].replace("}", ")"))[0]
        for x in top_level(body, ","):
            x = re.sub(r"\s+", " ", x).strip().rstrip(".").strip()
            if x and len(x) < 40:
                names.append(f"{x} ({whose} only)" if whose and "only" not in x else x)
    return names


def _title_case(name):
    words = [w for w in re.split(r"[\s:]+", name) if len(w) > 3]
    return name[:1].isupper() and all(w[0].isupper() for w in words)


def leading_rules(full):
    """Names of the rules a 40K row lists first, without a 'SPECIAL RULES:'
    label: a comma list ending in a full stop, or one bulleted name per line,
    before the rules' own descriptions begin. [] when the text does not open
    with such a list."""
    items, text, closed = [], "", False
    for line in (full or "").splitlines():
        s = re.sub(r"\s*\(.*?\)", "", line).strip()  # '(see page 71 for details)'
        if not s:
            if items or text:
                break
            continue
        if re.search(r"\.\s+\S", s):  # a description sentence has started
            break
        if s.startswith("\u2022"):
            items.append(s.lstrip("\u2022").strip())
        elif items:
            if not _title_case(s) or len(items[-1] + s) > 40:
                break
            items[-1] += " " + s  # a bulleted name wrapped onto the next line
        else:
            text += " " + s
            if s.endswith("."):
                closed = True
                break
    if not items and not closed:
        return []
    parts = items or text.rstrip(".").split(",")
    names = [re.sub(r"\s+", " ", x).strip().rstrip(".") for x in parts]
    names = [x for x in names if x]
    if not all(_title_case(x) and len(x) < 40 and not x.isupper()
               and not re.search(r"[\d~]", x)
               and x.casefold() not in ("unit type", "wargear", "armour", "armor", "type")
               for x in names):
        return []
    return names


# wargame-profile-conversion.md, "WFB PROFILE -> D&D 3.5e".
# WS: (target total melee attack low, high), (Hit Dice low, high).
WFB_WS = {1: ((0, 3), (1, 2)), 2: ((0, 3), (1, 2)), 3: ((3, 6), (2, 4)), 4: ((6, 9), (5, 7)),
          5: ((9, 12), (7, 9)), 6: ((12, 16), (10, 13)), 7: ((16, 20), (13, 16)),
          8: ((20, 26), (16, 20)), 9: ((26, 30), (20, 22)), 10: ((30, 34), (22, 24))}
# T: (natural armour, DR), the low end of each row.
WFB_TOUGHNESS = {4: (2, 0), 5: (4, 5), 6: (6, 5), 7: (9, 10), 8: (12, 10)}
# M: speed in feet.
WFB_MOVE = {1: 10, 2: 15, 3: 20, 4: 30, 5: 35, 6: 40, 7: 45, 8: 50, 9: 55, 10: 60}


def wfb_attack(ws):
    """The middle of the WS row's target attack total."""
    low, high = WFB_WS[max(1, min(10, ws))][0]
    return (low + high) // 2


def wfb_hd(ws, wounds):
    """Hit Dice from the WS row's "BAB source", placed in its range by Wounds."""
    low, high = WFB_WS[max(1, min(10, ws))][1]
    return min(high, low + max(0, wounds - 1))


def wfb_tier(ws, s, t, wounds):
    """The tier, by the calibration anchors: the profile ceiling sets the
    tier ceiling and Wounds place it ("a WS 7 model with W 1 is a Tier 3
    duelist", "a W 5 monster with WS 3 is a Tier 3 wall")."""
    by_ws = 6 if ws <= 3 else 5 if ws == 4 else 4 if ws == 5 else 3 if ws == 6 else 2 if ws <= 8 else 1
    if ws >= 8 and max(s, t) >= 6 and wounds >= 4:
        return 1
    if ws >= 7 and wounds == 1:
        return 3
    if wounds >= 4 and max(s, t) >= 5:
        return min(by_ws, 3)
    return by_ws


# Special rules the translator's "Special Rules -> Abilities" table ports,
# keyed by the rule name's letters (the scans split and misread words).
WFB_PORTED = {
    "fear": "fear", "terror": "terror", "undead": "undead", "ethereal": "ethereal",
    "regeneration": "regeneration", "killingblow": "killing blow",
    "heroickillingblow": "heroic killing blow", "frenzy": "frenzy",
    "poisonedattacks": "poison", "magicresistance": "magic resistance",
    "daemonic": "daemonic", "vampiric": "vampiric", "thehunger": "vampiric",
    "theredthirst": "vampiric", "fly": "fly", "flyingcavalry": "fly", "hover": "fly",
    "immunetopsychology": "immune", "unbreakable": "immune",
}
# Rules ported from the Warhammer Fantasy Battle 8th edition rulebook and
# army books (the table's "anything not on this table: port function
# faithfully from the extracted rules text"). Each has a line in the card's
# notes stating the interpretation (WFB_NOTES).
WFB_RULEBOOK = {
    "alwaysstrikesfirst": "always strikes first", "hatred": "hatred",
    "ancestralgrudge": "ancestral grudge", "stubborn": "stubborn",
    "armourpiercing": "armour piercing", "impacthits": "impact hits",
    "devastatingcharge": "devastating charge", "resolute": "resolute",
    "daemonofkhorne": "daemon of khorne", "daemonoftzeentch": "daemon of tzeentch",
    "daemonofnurgle": "daemon of nurgle", "daemonofslaanesh": "daemon of slaanesh",
    "daemonicattacks": "magical attacks", "forestspirit": "forest spirit",
    "predatoryfighter": "predatory fighter", "largetarget": "large target",
    "flammable": "flammable", "coldblooded": "cold-blooded", "stupidity": "stupidity",
    "shieldwall": "shieldwall", "multiplewounds": "multiple wounds",
    "randommovement": "random movement", "stomp": "stomp", "thunderstomp": "thunderstomp",
    "flamingattacks": "flaming attacks", "talismanictattoos": "ward 6",
    "scalyskin": "scaly skin", "randomattacks": "random attacks",
    "brassbehemoth": "brass behemoth", "stormrage": "storm rage",
    "armouredcopter": "armoured copter", "treewhack": "tree whack",
    "alwaysstrikeslast": "always strikes last",
    # Warriors of Chaos, Marks of Chaos.
    "markofkhorne": "frenzy", "markofnurgle": "mark of nurgle",
    "markoftzeentch": "mark of tzeentch", "markofslaanesh": "immune",
    # Army book rules of one unit, each read from its entry.
    "hellblade": "hellblade", "deathblow": "deathblow", "slayer": "slayer",
    "daemonslayer": "daemon slayer", "dragonslayer": "dragon slayer",
    "slayeraxes": "slayer axes", "daughtersofeternity": "ward 4",
    "shieldoftheoldones": "ward 4", "unnaturalreflexes": "ward 3",
    "shadowdancesofloec": "shadow dances", "shadowdancesofloee": "shadow dances",
    "soporificmusk": "soporific musk", "theeternaldance": "eternal dance",
    "eternaldance": "eternal dance", "caughtbytheironclaw": "iron claw",
    "naturalarmour": "natural armour", "warpflame": "warpflame",
    "trollvomit": "troll vomit", "fiendtail": "fiend tail", "unbound": "unbound",
    "howdahcrew": "howdah crew",
}
# Misreadings of a rule name in the scans.
WFB_MISREAD = {"kiuingblow": "killingblow", "daemonoftzeenteh": "daemonoftzeentch",
               "sealyskin": "scalyskin"}
# Rules that govern the regiment, the deployment or the terrain: what each
# does, for the card's notes. Nothing in a single combat on open ground.
WFB_UNIT_LEVEL = {
    "relentless": "marching near the enemy needs no Leadership test",
    "martialprowess": "one more rank fights and shoots",
    "valourofages": "re-rolls failed Panic, Fear and Terror tests against a Dark Elf army",
    "foreststalker": "Forest Strider; in a forest one more rank shoots and 1s to wound are "
                     "re-rolled",
    "foreststrider": "no Dangerous Terrain tests in forests",
    "aquatic": "Marshland and River Strider; harder to shoot while in water",
    "fastcavalry": "Vanguard move, free reforms, feigned flight",
    "scouts": "deploys after the armies, outside the deployment zone",
    "vanguard": "a 12-inch move before the first turn",
    "ambushers": "arrives from a table edge from turn 2",
    "skirmishers": "loose formation; -1 to be hit by shooting",
    "monsterandhandlers": "wounds are shared out between the monster and its handlers",
    "eyeofthegods": "must issue and accept challenges; a reward roll for a kill in one",
    "spectralsteeds": "the rider moves through terrain as an Ethereal model",
    "sniper": "may pick out its own target at -1 to hit",
    "entrenchment": "one war machine of the army may be entrenched before the battle",
    "guardians": "with five or more of them in the front rank, a Slann rides in the second",
    "huntingpack": "the monsters and their handlers are one unit",
    "magepriestpalanquin": "re-rolls Dangerous Terrain tests; not on foot for spells",
    "slimetrail": "the enemy claims no flank or rear combat result bonus against it",
    "swiftstride": "+D6 inches to charge, flee and pursue",
    "slayercult": "only Slayers join a unit of Slayers",
    "dancealone": "it never joins a unit",
    "runesofbinding": "its master, a character of its army, lends it his WS and Ld",
    "implacableadvance": "it may move and shoot",
    "chameleon": "-1 to hit it with shooting",
    "droprocks": "once a game, D3 Strength 4 hits on an unengaged unit it flies over",
    "hawkeyedarcher": "a fast shot, Multiple Shots (2), or an aimed shot, no armour save",
    "flamesoftzeentch": "a shooting attack, 18 inches, Strength 4, Multiple Shots (D6)",
}
# Rules of the Warhammer magic phase: the spells a model casts or channels.
WFB_MAGIC = {
    "loremaster": "knows every spell of its lore",
    "masterofthedead": "its spell may raise Skeleton Warriors past their starting size",
    "blessingsoftheancients": "+1 to cast spells while in a forest",
    "arcanevassal": "a Slann may cast its spells through this model",
    "telepathicconfabulation": "it may swap one spell of its lore for another",
    "deepwoodcoven": "the unit is a Level 2 Wizard with Shield of Thorns and Curse of Anraheir",
}
WFB_NOTES = {
    "killing blow": "Killing Blow: threat range 19-20, and a confirmed natural 20 that deals "
                    "damage slays; not against monsters, monstrous troops, chariots or swarms",
    "heroic killing blow": "Heroic Killing Blow: threat range 19-20, and a confirmed natural 20 "
                           "that deals damage slays a creature of any size",
    "always strikes first": "Always Strikes First interpreted as +20 initiative, and missed melee "
                            "attacks re-rolled while its initiative is the enemy's or better "
                            "and the enemy has not the same rule",
    "hatred": "Hatred interpreted as every missed melee attack re-rolled in its first turn",
    "ancestral grudge": "Ancestral Grudge interpreted as its D6 roll at the first turn: on 5-6, "
                        "Hatred of every enemy model (the engine does not tell an Orc, Goblin, "
                        "Skaven or character from another foe)",
    "stubborn": "Stubborn (always steadfast) interpreted as the good Will save progression "
                "whatever its Leadership",
    "armour piercing": "Armour Piercing (a further -1 armour save) interpreted as 2 points off "
                       "the target's armour bonus to AC, one save step",
    "impact hits": "Impact Hits interpreted as automatic hits at its Strength in the opening "
                   "round, which the engine starts in contact: the charge",
    "devastating charge": "Devastating Charge interpreted as +1 attack in the opening round "
                          "(the charge)",
    "resolute": "Resolute interpreted as +1 Strength in the opening round (the charge)",
    "daemon of khorne": "Daemon of Khorne interpreted as +1 Strength in the opening round "
                        "(the charge); its Hatred of Daemons of Slaanesh needs a foe the engine "
                        "does not identify",
    "daemon of tzeentch": "Daemon of Tzeentch (re-roll ward saves of 1) interpreted as DR 6 for "
                          "its 5+ ward: 7/18 of wounds stopped, between the 5+ and 4+ rows",
    "daemon of nurgle": "Daemon of Nurgle (-1 to hit it in close combat) interpreted as +3 AC, "
                        "one D6 step on a d20",
    "daemon of slaanesh": "Daemon of Slaanesh: Armour Piercing",
    "magical attacks": "its attacks are magical: they overcome DR/magic",
    "forest spirit": "Forest Spirit: magical attacks, a 6+ ward save, Immune to Psychology",
    "predatory fighter": "Predatory Fighter (a 6 to hit makes another attack) interpreted as a "
                         "D6 on each hit: on a 6 one more attack, which makes none",
    "large target": "Large Target: too large for a Killing Blow or a Stomp; it claims no cover, "
                    "and the engine gives none",
    "flammable": "Flammable (wounds from Flaming Attacks doubled) interpreted as fire damage "
                 "doubled",
    "cold-blooded": "Cold-blooded (Leadership tests on 3D6, highest discarded) interpreted as +3 "
                    "on Will saves: the roll's mean drops 1.46 of 2D6, 3 on a d20",
    "stupidity": "Stupidity: Immune to Psychology; its Leadership test applies only out of "
                 "combat, and the engine starts in contact",
    "shieldwall": "Shieldwall (+1 to its Parry save when charged) interpreted as +1 parry in the "
                  "opening round",
    "multiple wounds": "Multiple Wounds interpreted as weapon damage multiplied by the mean of "
                       "its dice",
    "random movement": "Random Movement: speed from the mean of its dice as M",
    "stomp": "Stomp: one automatic hit at its Strength after its attacks, against infantry, "
             "war beasts and swarms",
    "thunderstomp": "Thunderstomp: D6 automatic hits at its Strength after its attacks, "
                    "against infantry, war beasts and swarms",
    "flaming attacks": "Flaming Attacks: its weapon damage is fire",
    "ethereal": "Ethereal interpreted as incorporeal from the first turn: a 50% miss chance, "
                "DR 1000/magic (nonmagical attacks do nothing) and magical attacks of its own",
    "regeneration": "Regeneration interpreted as fast healing by tier at the start of its turn, "
                    "none on a turn after fire damage",
    "poison": "Poisoned Attacks interpreted as a Fortitude save on each damaging hit or ability "
              "damage by tier (SRD venoms: 1d4 Str, 1d6 Str, 1d6 Con, 2d6 Con)",
    "breath weapon": "Breath Weapon interpreted as its close-combat form, once a fight: 2D6 "
                     "automatic hits at the stated Strength",
    "fear": "Fear interpreted as frightened on a failed save (the engine has no shaken)",
    "brass behemoth": "Brass Behemoth: the mount adds 2 to its rider's armour save, not the "
                      "usual 1 of a mounted model",
    "storm rage": "Storm Rage (a 2+ ward save against lightning) interpreted as electricity "
                  "resistance 20: the ward rows' 5 a step, two steps past the 4+ row's 10",
    "armoured copter": "Armoured Copter: a 4+ armour save",
    "tree whack": "Tree Whack (an Initiative test or D6 wounds, no armour save) interpreted "
                  "as a Reflex save, DC 10 + half HD + Str, or one blow's damage times the "
                  "D6's mean; after its attacks in the policy",
    "always strikes last": "Always Strikes Last interpreted as -20 initiative; with Always "
                           "Strikes First the two cancel and neither applies",
    "mark of nurgle": "Mark of Nurgle (-1 to hit it in close combat) interpreted as +3 AC, one "
                      "D6 step on a d20",
    "mark of tzeentch": "Mark of Tzeentch: a 6+ ward save, or a ward save it already has "
                        "improved by 1, to 3+ at best",
    "impale": "its close-combat attacks gain Strength on a turn in which it charges: the "
              "opening round (the charge)",
    "charge killing blow": "it has Killing Blow on a turn in which it charges: threat range "
                           "19-20 and the slaying natural 20 in the opening round (the charge)",
    "hellblade": "Hellblade: its attacks have Killing Blow",
    "deathblow": "Deathblow: reduced to 0 hit points by a melee strike or a Stomp (not Impact "
                 "Hits), it at once strikes back once with its weapon before it falls",
    "slayer": "Slayer (always wounds on a 4+, whatever the target's Toughness) interpreted as "
              "armour divisor 2: the DR its blows meet, the target's Toughness and ward rows, "
              "halved",
    "daemon slayer": "Daemon Slayer (ward saves made against its attacks re-rolled) interpreted "
                     "as armour divisor 3 in place of the Slayer's 2: a ward kept on two rolls "
                     "in a row",
    "dragon slayer": "Dragon Slayer (Multiple Wounds (D3) against monsters) interpreted as "
                     "damage x2, the mean of D3, against a creature too large for a Killing "
                     "Blow",
    "slayer axes": "Slayer Axes: it fights with a pair of axes (an additional hand weapon, +1 "
                   "attack), the better of its two choices without a parry",
    "ward 4": "a 4+ ward save",
    "ward 3": "a 3+ ward save",
    "shadow dances": "Shadow Dances of Loec: it alternates Whirling Death (Armour Piercing, "
                     "Killing Blow) and Storm of Blades (+1 attack), never one twice running; it "
                     "does not choose the Shadows Coil (3+ ward)",
    "soporific musk": "Soporific Musk: its foe at -1 WS and -1 I, interpreted as +3 AC against "
                      "its foe's attacks (one WS row) and +1 initiative over it for the whole "
                      "fight; a Daemon of Slaanesh foe is not told apart",
    "eternal dance": "The Eternal Dance (-1 Ld, S or I to a foe) interpreted as the Fleshspasm "
                     "Polka each turn: before it attacks, its foe at -4 Str (-1 S) to the end of "
                     "the foe's next turn",
    "iron claw": "Caught by the Iron Claw (an Initiative test, or its other attacks hit "
                 "automatically) interpreted as a Reflex save, DC 10 + half HD + Dex, or -20 AC "
                 "against it for the rest of its turn",
    "natural armour": "Natural Armour: the armour save it states",
    "warpflame": "Warpflame (a Toughness test or D3 more wounds) interpreted as a Fortitude "
                 "save, DC 10 + half HD + Con, after each damaging hit, or two more blows' "
                 "damage; a pass grants the foe no Regeneration (6+)",
    "troll vomit": "Troll Vomit: one automatic Strength 5 hit, no armour save, in place of its "
                   "attacks (the Vomit ability; its attack routine does more, so comes first)",
    "fiend tail": "Fiend Tail: D3 more attacks with its attack routine",
    "random attacks": "Random Attacks: the number of its attacks rolled each turn on the rule's "
                      "dice, in place of the profile's A",
    "unbound": "Unbound: without a master in a single combat, it has Frenzy (Random Movement "
               "(2D6) moves it, which a fight in contact does not use)",
    "howdah crew": "Howdah Crew: its crew strike with their own WS, S and A beside the monster",
}
# Armour the army lists give a model whose scanned entry army_list_equipment
# cannot join to its name (the scan sets a page's profiles apart from its
# "Equipment:" blocks): the armour words of the entry and the line of the
# book's text they stand on, read from the list by hand.
WFB_LISTED = {
    "warriorsofchaos": {
        "chaoswarrior": (("chaos armour",), 6640), "aspiringchampion": (("chaos armour",), 6640),
        "chosen": (("chaos armour",), 6949), "chosenchampion": (("chaos armour",), 6949),
        "chaosknight": (("chaos armour", "shield", "barding"), 6974),
        "doomknight": (("chaos armour", "shield", "barding"), 6974),
        "chaosogre": (("heavy armour",), 7056), "ogremutant": (("heavy armour",), 7056),
        "skullcrusher": (("chaos armour", "shield"), 7431),
        "skullhunter": (("chaos armour", "shield"), 7431),
        "exaltedhero": (("chaos armour",), 6300),
        "marauderhorseman": ((), 6843), "marauderhorsemaster": ((), 6843),
        "chaostroll": ((), 7150), "chaossorcerer": (("chaos armour",), 6407),
        "festustheleechlord": ((), 6318), "dragonogre": ((), 7130),
    },
    "dwarfs": {
        "hammerer": (("heavy armour",), 7344), "keeperofthegate": (("heavy armour",), 7344),
        "ironbreaker": (("gromril armour", "shield"), 7353),
        "ironbeard": (("gromril armour", "shield"), 7353),
        "ranger": (("heavy armour",), 7587), "oldeadeye": (("heavy armour",), 7587),
        "irondrake": (("gromril armour",), 7606), "ironwarden": (("gromril armour",), 7606),
        "dwarfcrew": (("light armour",), 7569), "lord": (("gromril armour",), 7060),
        "quarreller": (("heavy armour",), 7303), "oldguard": (("heavy armour",), 7328),
        "daemonslayer": ((), 7098), "dragonslayer": ((), 7216),
    },
    "vampirecounts": {
        "skeletonwarrior": (("light armour", "shield"), 7184),
        "skeletonwarrio": (("light armour", "shield"), 7184),
        "vampire": ((), 7040), "vampires": ((), 7040),
    },
    "lizardmen": {
        "sauruswarrior": (("shield",), 7311), "skink": (("shield",), 7328),
        "skinkbrave": (("shield",), 7328),
    },
    "woodelves": {"gladeguard": ((), 7784), "naestra": (("light armour",), 7570),
                  "arahan": (("light armour",), 7570)},
}
# Army book entries read by hand for models the scan cannot join to their
# entry (a summary page's row, a list set out letter by letter, a profile
# table whose columns the scan interleaved). Keyed by army and model name
# letters; each field the book's own:
#   line    the line of the book's text the entry stands on;
#   troop   its troop type (rulebook, Troop Types), where the row has none
#           or the scan gave it its rider's;
#   rules   its SPECIAL RULES list, used when the row's own text and the
#           book lookup read none; "add" rules stand with any list;
#   armour  the armour of its equipment entry: WFB_ARMOUR names, "<item>
#           (n+)" for magic armour that grants a save of n+, "<item> (+n)"
#           for an item that adds n to the save; () when the entry gives it
#           none (only weapons, magic items, or no equipment entry);
#   ward    a ward save n+ an item or rule of its entry grants;
#   breath  the Strength of a Breath Weapon its entry describes, and
#           "touch" when no armour saves are allowed against it;
#   bow     (name, range in inches, Strength, Armour Piercing) of a missile
#           weapon in its equipment entry;
#   crew    (count, WS, S, A) of the Howdah Crew that ride it;
#   summary (PDF page, {column: value}) for profile values the scanned row
#           lost, read from the army book's own summary page image.
WFB_HAND = {
    "daemonsofchaos": {
        "keeperofsecrets": dict(line=6053, troop="monster", armour=(),
                                rules="Daemon of Slaanesh, Daemonic, Large Target, Terror"),
        "heraldofkhorne": dict(line=6382, troop="infantry", armour=(), rules=(
            "Hellblade, Daemon of Khorne, Daemonic, Magic Resistance (1), Scaly Skin (6+)")),
        "heraldoftzeentch": dict(line=6441, troop="infantry", armour=(),
                                 rules="Daemon of Tzeentch, Daemonic"),
        "bloodreaper": dict(line=6760, troop="infantry", armour=(), rules=(
            "Hellblade, Daemon of Khorne, Daemonic, Magic Resistance (1), Scaly Skin (6+)")),
        "bloodletter": dict(line=6759, add="Hellblade"),
        "bloodhunter": dict(line=6969, troop="monstrouscavalry", armour=(), rules=(
            "Hellblade, Brass Behemoth, Daemon of Khorne, Daemonic, Magic Resistance (1), "
            "Scaly Skin (6+)")),
        "fiendofslaanesh": dict(line=7128, troop="monstrousbeast", armour=(),
                                rules="Daemon of Slaanesh, Daemonic, Soporific Musk"),
        "flamer": dict(line=7010, troop="infantry", armour=(), add="Flames of Tzeentch",
                       rules="Daemon of Tzeentch, Daemonic, Skirmishers, Warpflame"),
        "pyrocaster": dict(line=7010, troop="infantry", armour=(), add="Flames of Tzeentch",
                           rules="Daemon of Tzeentch, Daemonic, Skirmishers, Warpflame"),
        "bloodthirster": dict(line=5982, armour=("heavy armour",)),
        "skarbrand": dict(line=5866, armour=("heavy armour",)),
        "soulgrinder": dict(line=7351, summary=(96, {"M": 8}), troop="monster", armour=(), rules=(
            "Caught by the Iron Claw, Daemonic, Implacable Advance, Large Target, "
            "Natural Armour (4+), Terror"),
                            add="Caught by the Iron Claw, Implacable Advance, Natural Armour (4+)"),
        "themasque": dict(line=6353, troop="infantry", armour=(), rules=(
            "Daemon of Slaanesh, Daemonic, Dance Alone, The Eternal Dance, Unnatural Reflexes"),
                         add="Dance Alone, The Eternal Dance, Unnatural Reflexes"),
    },
    "dwarfs": {
        "thane": dict(line=7163, armour=("gromril armour",)),
        "hammerer": dict(summary=(99, {"Ld": 9})),
        "keeperofthegate": dict(summary=(99, {"Ld": 9})),
        # The Slayers' shared list (line 4381) and each one's own rule.
        "dragonslayer": dict(line=4392, troop="infantry", add="Dragon Slayer"),
        "daemonslayer": dict(line=4389, troop="infantry", add="Daemon Slayer"),
        # The Throne of Power adds 2 to the Armour of Skaldour's 4+, and
        # grants a 4+ ward save (lines 5074-5082).
        "thorgrim": dict(line=5076, troop="infantry", ward=4,
                         armour=("armour of skaldour (4+)", "throne of power (+2)")),
        "thorgrimgrudgebearer": dict(line=5076, troop="infantry", ward=4,
                                     armour=("armour of skaldour (4+)", "throne of power (+2)")),
    },
    "vampirecounts": {
        "krell": dict(line=5763, troop="infantry", summary=(99, {"I": 5}), armour=("armour of the barrows (4+)",)),
        "heinrichkemmler": dict(line=6766, armour=()),
        "spirithost": dict(summary=(99, {"I": 1})),
        "masternecromancer": dict(line=6831, armour=()),
        "vargheist": dict(line=7338, armour=()),
        "vargoyle": dict(line=7338, armour=()),
    },
    "warriorsofchaos": {
        "chaosmarauder": dict(line=6704, troop="infantry", armour=()),
        "marauderchieftain": dict(line=6704, troop="infantry", armour=()),
        "wulfrikthewanderer": dict(line=6300, troop="infantry", armour=("chaos armour", "shield")),
        "vilitchthecurseling": dict(line=6111, troop="infantry", armour=("chaos armour",)),
        "throgg": dict(line=6302, troop="monstrousinfantry", armour=(), breath=(5, "touch"),
                       rules="Eye of the Gods, Fear, Regeneration, Troll Vomit"),
        "festustheleechlord": dict(line=4570, troop="infantry", armour=(), rules=(
            "Eye of the Gods, Mark of Nurgle, Poisoned Attacks, Regeneration")),
        "chimera": dict(line=3294, troop="monster", armour=(),
                        rules="Fly, Large Target, Scaly Skin (4+), Terror, Fiend Tail"),
        "slaughterbrute": dict(line=4161, troop="monster", armour=(),
                               rules="Large Target, Scaly Skin (4+), Terror, Unbound"),
        "skullcrusher": dict(line=3150, troop="monstrouscavalry",
                             rules="Brass Behemoth, Fear, Mark of Khorne"),
        "skullhunter": dict(line=3150, troop="monstrouscavalry",
                            rules="Brass Behemoth, Eye of the Gods, Fear, Mark of Khorne"),
        "chaosdwarfhandlers": dict(line=7294, troop="infantry", armour=()),
        # The row's text is the Chaos Spawn's list (line 3421); the
        # Warhounds' entry (line 3461) lists no special rules.
        "chaoswarhound": dict(line=3461, others_rules=3421),
        "hellcannon": dict(line=7289, troop="monster", armour=()),
        "scylaanfingrimm": dict(line=6331, troop="monstrousbeast", armour=()),
        "warhorse": dict(line=6843, armour=()),
        "steedofslaanesh": dict(line=6943, armour=()),
    },
    "lizardmen": {
        "kroqgar": dict(line=6976, armour=("light armour",)),
        "grymloq": dict(line=5196, troop="monster", armour=(), ward=5, rules=(
            "Cold-blooded, Large Target, Multiple Wounds (D3), Scaly Skin (4+), Swiftstride, "
            "Terror")),
        "lordmazdamundi": dict(line=6919, armour=(), ward=4),
        "slannmagepriest": dict(line=7013, troop="infantry", armour=(), ward=4),
        "lordkroak": dict(line=6947, troop="infantry", armour=(), ward=3),
        "saurusoldblood": dict(line=7046, troop="infantry", armour=()),
        "saurusscarveteran": dict(line=7249, troop="infantry", armour=()),
        "tettoeko": dict(line=7088, troop="infantry", armour=(), ward=5),
        "skinkskirmisher": dict(line=7352, troop="infantry", armour=()),
        "patrolleader": dict(line=7352, troop="infantry", armour=()),
        "ripperdactylrider": dict(line=7489, troop="monstrouscavalry", armour=("shield",)),
        "ripperdacytlbrave": dict(line=7489, troop="monstrouscavalry", armour=("shield",)),
        "ripperdacydbrave": dict(line=7489, troop="monstrouscavalry", armour=("shield",), rules=(
            "Armour Piercing (Ripperdactyl only), Cold-blooded, Fear, Flying Cavalry, "
            "Frenzy (Ripperdactyl only), Killing Blow (Ripperdactyl only), Scaly Skin (6+)")),
        "templeguard": dict(line=7371, troop="infantry", armour=("light armour", "shield")),
        "reveredguardian": dict(line=7371, troop="infantry", armour=("light armour", "shield")),
        "bastiladon": dict(line=7474, troop="monster", armour=(), crew=(4, 2, 3, 1)),
        "gorrok": dict(line=5560, troop="infantry", armour=("shield of aeons (+2)",)),
        "chakax": dict(line=7067, troop="infantry",
                       armour=("light armour", "helm of the prime guardian (+1)")),
        "jungleswarm": dict(line=7375, troop="swarm", armour=()),
        "razordon": dict(line=7639, troop="monstrousbeast", armour=()),
        "chameleonskink": dict(line=7388, troop="infantry", armour=()),
        "stalker": dict(line=7388, troop="infantry", armour=()),
        "tehenhauin": dict(line=6997, troop="infantry", armour=(), ward=5),
        "tiktaqto": dict(line=7204, troop="monstrouscavalry", armour=()),
        "oxyotl": dict(line=7217, troop="infantry", armour=()),
    },
    "woodelves": {
        "ceithinhar": dict(line=6445, troop="monster", armour=()),
        "gwindalor": dict(line=6459, troop="monstrousbeast", armour=()),
        "forestdragon": dict(line=5724, troop="monster", armour=()),
        "greateagle": dict(line=4811, troop="monstrousbeast", armour=()),
        "handmaidenofthethorn": dict(line=8104, troop="cavalry", armour=(), rules=(
            "Always Strikes First (Riders only), Daughters of Eternity, Deepwood Coven, "
            "Fast Cavalry, Forest Stalker, Poisoned Attacks (Riders only)")),
        "waystalker": dict(line=7703, bow=("Asrai Longbow", 30, 3, True)),
    },
}
# Warhammer Fantasy Battle 8th edition troop types (rulebook, Troop Types).
WFB_TROOPS = ("monstrousinfantry", "monstrouscavalry", "monstrousbeast", "warbeast", "warmachine",
              "infantry", "cavalry", "monster", "chariot", "swarm", "unique")
# "Killing Blow is only effective against infantry, cavalry and war beasts".
WFB_KILLABLE = ("infantry", "cavalry", "warbeast")
# A Stomp hits "one enemy infantry, war beasts or swarm unit".
WFB_STOMPABLE = ("infantry", "warbeast", "swarm")
# Armour save points (rulebook, Armour: light 6+, heavy 5+, shield and
# barding +1 each; the army books' Chaos, gromril and full plate armour 4+).
WFB_ARMOUR = (("gromril armour", 3), ("chaos armour", 3), ("full plate armour", 3),
              ("dragon armour", 2), ("heavy armour", 2), ("light armour", 1),
              ("shield", 1), ("barding", 1))
# "Poison, Fort DC by tier, STR or CON damage": the SRD venom of that grade
# (Medium and Large monstrous spider, purple worm sting, wyvern).
WFB_POISON = {6: ("str", "1d4"), 5: ("str", "1d4"), 4: ("str", "1d6"), 3: ("con", "1d6"),
              2: ("con", "2d6"), 1: ("con", "2d6")}
WFB_MOUNTS = re.compile(r"\b(steeds?|warhorses?|horses?|nightmares?)\b|^(cold ones?|warhawks?|"
                        r"ripperdactyls?|terradons?|great stags?|great eagles?)$")


def _letters(text):
    return re.sub(r"[^a-z]", "", (text or "").casefold())


def wfb_troop(text):
    """The troop type a row's troop_type field names, or None when the scan
    left something else there."""
    k = _letters(re.sub(r"\(.*$", "", text or ""))
    k = k[len("trooptype"):] if k.startswith("trooptype") else k
    return next((t for t in WFB_TROOPS if k.startswith(t)), None)


def wfb_dice(text):
    """(count, sides, bonus) for 'D6+1', '2D6', 'D3'; (n, None, 0) for a
    plain number; None otherwise."""
    s = re.sub(r"\s+", "", text or "").upper()
    m = re.fullmatch(r"(\d*)D(\d+)([+-]\d+)?", s)
    if m:
        return int(m[1] or 1), int(m[2]), int(m[3] or 0)
    return (int(s), None, 0) if re.fullmatch(r"\d+", s) else None


def wfb_rules(full, name):
    """[(key, argument, printed name)] for the special rules the row lists
    that apply to this model, and [(printed name, whose)] for those the list
    gives to another model of the unit ("Killing Blow (Riders only)")."""
    mine, theirs = [], []
    listed = special_rules(full)
    # The models the list names ("Stegadon only"): such a model is no rider.
    named = {_letters(x).rstrip("s") for raw in listed
             for g in re.findall(r"\(([^()]*?)\s+only\b", raw, re.I)
             for x in re.split(r"\s+and\s+|,", g)} - {"rider", "crew"}
    for raw in listed:
        text = raw.lstrip("* ").replace("}", ")")
        base = re.sub(r"\s*[(:].*$", "", text).strip()
        groups = [g.strip() for g in re.findall(r"\(([^()]*)(?:\)|$)", text)]
        only = [g for g in groups if re.search(r"\bonly\b", g, re.I)]
        args = [g for g in groups if g not in only and not g.casefold().startswith("see ")]
        key = _letters(base)
        key = WFB_MISREAD.get(key, key)
        known = key in WFB_PORTED or key in WFB_RULEBOOK or key in WFB_UNIT_LEVEL
        if not key or not (known or _title_case(base)):
            continue
        if only:
            whose = re.sub(r"\bonly\b.*$", "", only[0], flags=re.I).strip()
            targets = [_letters(x).rstrip("s") for x in re.split(r"\s+and\s+|,", whose)]
            me = _letters(name).rstrip("s")
            riders = any(x in ("rider", "crew") for x in targets)
            if not (me in targets or riders and me not in named
                    and not WFB_MOUNTS.search((name or "").casefold())):
                theirs.append((base, whose))
                continue
        mine.append((key, args[0] if args else None, base))
    return mine, theirs


@lru_cache(maxsize=None)
def _army_book(book):
    """The lines of an army book's text in the owner's sourcebook folder
    (NEW_PATH_SOURCEBOOKS, I:/Sourcebooks), or None when it is not there."""
    import os
    from pathlib import Path
    root = Path(os.environ.get("NEW_PATH_SOURCEBOOKS", "I:/Sourcebooks"))
    path = root / "_text" / "Warhammer" / "Fantasy" / "Armybooks" / "8 ed" / (str(book) + ".md")
    try:
        return tuple(path.read_text(encoding="utf8", errors="replace").splitlines())
    except OSError:
        return None


def listed_armour(book, name):
    """(armour items, line number) from WFB_LISTED for a model of this army
    book, or None."""
    army = _letters(re.sub(r"\(.*?\)", "", str(book).split(" - ", 1)[-1]))
    entry = WFB_LISTED.get(army, {}).get(_letters(name))
    return (list(entry[0]), entry[1]) if entry else None


def hand_entry(book, name):
    """The model's WFB_HAND entry, or {}."""
    army = _letters(re.sub(r"\(.*?\)", "", str(book).split(" - ", 1)[-1]))
    return WFB_HAND.get(army, {}).get(_letters(name), {})


def armour_points(item):
    """Armour save points of one listed item: WFB_ARMOUR, "<item> (n+)" a
    save of n+ (7 - n), "<item> (+n)" n added to the save."""
    if item in dict(WFB_ARMOUR):
        return dict(WFB_ARMOUR)[item]
    m = re.search(r"\((\d)\+\)$", item)
    if m:
        return 7 - int(m[1])
    m = re.search(r"\(\+(\d)\)$", item)
    if m is None:
        raise ValueError("armour item without points: " + item)
    return int(m[1])


# The Type column of the army books' summary pages (rulebook troop types).
WFB_TYPE_CODES = {"in": "infantry", "mi": "monstrousinfantry", "mc": "monstrouscavalry",
                  "mb": "monstrousbeast", "mo": "monster", "wb": "warbeast", "ca": "cavalry",
                  "ch": "chariot", "sw": "swarm", "wm": "warmachine"}


def summary_troop(full, name):
    """The troop type a summary page's row gives the model in its Type
    column ("Thorgrim Grudgebearer 3 7 6 4 5 7 4 4 10 In(SC) 52"), or None."""
    me = _letters(name)
    codes = set()
    for m in re.finditer(r"([A-Za-z][A-Za-z'\u2019 \-]*?)\s*(?:(?:\d+|D6\+\d+|\dD6(?:\+\d+)?|-)\s*){8,9}"
                         r"(In|MI|MC|MB|Mo|WB|Ca|Ch|Sw|WM)\b", full or ""):
        code = WFB_TYPE_CODES[m[2].casefold()]
        if _letters(m[1]).endswith(me):
            return code
        codes.add(code)
    # Every row of the page's table the same type: the model's.
    return codes.pop() if len(codes) == 1 else None


RULES_LINE = re.compile(r"^\W{0,3}S\s*P\s*E\s*C\s*I\s*A\s*L\s+R\s*U\s*L\s*E\s*S\s*"
                        r"(\([^()]{1,60}\)\s*)?:\s*(.*)$")


def _heading(line):
    """Whether a line is a profile table's heading ('M WS BS S T W I A Ld')."""
    return (_letters(re.split(r"\d", line)[0]).startswith("mws")
            or bool(re.search(r"\bW\s?S\s+B\s?S\b", line)))


def army_book_rules(book, name, unit=None):
    """(rule names text, line number) of the "SPECIAL RULES:" line of the
    model's own entry in its army book, or None when none is read: the first
    such line with the model's name (or its unit's) alone on one of the 45
    lines above it, within the nearest profile table (back to its "M WS BS"
    heading), and no other entry's list between.
    For a row whose own text carries no list (the summary pages)."""
    lines = _army_book(book)
    if lines is None:
        return None
    for key in (_letters(name), _letters(unit)):
        if len(key) < 4 or key in LIST_HEADS:
            continue
        for i, line in enumerate(lines):
            m = RULES_LINE.match(line)
            if not m:
                continue
            above = None  # lines scanned back past the table's heading
            for back in range(1, 46):
                if i - back < 0 or RULES_LINE.match(lines[i - back]):
                    break
                head = _letters(re.split(r"\d", lines[i - back])[0])
                if _heading(lines[i - back]):
                    if above is not None:
                        break  # a second heading: an earlier table is another entry's
                    above = 0
                    continue
                if above is not None:
                    above += 1
                    if above > 4:
                        break
                # A row of the profile table (its heading within ten lines
                # above): the name, then the scan's misread figures; or a
                # short line, no sentence, that opens with the name
                # ("Thorgrim Grudgebearer"). Above the heading: the name alone.
                text_line = lines[i - back].strip()
                row = above is None and len(key) >= 5 and head.startswith(key) and (any(
                    _heading(x) for x in lines[max(0, i - back - 10):i - back])
                    or len(text_line) <= 40 and not re.search(r"[.,:;!?]", text_line))
                if head in (key, key + "s") or row:
                    text = m[2].strip()
                    # The list runs on to its full stop, over the scan's
                    # blank lines, and never into a rule's description.
                    for more in lines[i + 1:i + 9]:
                        if re.search(r"\.\s*$", text) or re.match(
                                r"^[^,.]{3,40}:\s", more.strip()) or more.startswith("## [PDF"):
                            break
                        text += " " + more.strip()
                    # A list the scan set letter by letter.
                    text = re.sub(r"\b(\w) (?=\w\b)", r"\1", text)
                    text = re.split(r"\.(?:\s|$)", text)[0]
                    # A list for named models only: "(Naestra and Arahan): ...".
                    whose = "(%s): " % " ".join(m[1].split())[1:-1].strip() if m[1] else ""
                    return whose + " ".join(text.split()), i + 1
    return None


LIST_STOP = re.compile(r"^\W{0,3}(Magic Items|Special Rules|Options|Magic|Mount|Upgrades)\s*:?\s*$")
LIST_HEADS = ("upgrades", "template", "coremounts", "charactermounts")


def army_list_equipment(book, name, unit=None):
    """(armour items, line number) from the model's "Equipment:" entry in
    its army book's army list, or None when no entry is read. The entry is
    the "Equipment:" line within eight lines below a line that begins with
    the model's name (or its unit's); only the armour words are kept."""
    lines = _army_book(book)
    if lines is None:
        return None
    for key in (_letters(name), _letters(unit)):
        if len(key) < 4 or key in LIST_HEADS:
            continue
        best = None
        for i, line in enumerate(lines):
            if not re.match(r"^\W{0,3}Equipment\s*:", line):
                continue
            for back in range(1, 9):
                if i - back < 0 or re.match(r"^\W{0,3}(Equipment|Options|Magic Items)\s*:",
                                            lines[i - back]):
                    break
                head = _letters(re.split(r"\d", lines[i - back])[0])
                if head and (head == key or head == key + "s" or head.startswith(key)
                             and len(head) <= len(key) + 2):
                    if best is None or back < best[0]:
                        best = (back, i)
                    break
        if best is None:
            continue
        i = best[1]
        block = [re.sub(r"^\W{0,3}Equipment\s*:", "", lines[i])]
        for line in lines[i + 1:i + 14]:
            s = line.strip()
            if LIST_STOP.match(line) or s.startswith("## [PDF") or re.match(
                    r"^[A-Z][A-Z '\-]{5,}(\s+\d+ points.*)?$", s):
                break
            block.append(line)
        # The Options column shares the scanned lines: nothing after "May".
        # A "©" that opens a line is the scan's bullet ("© Shield"); one
        # within it, a copyright line.
        text = " ".join(re.split(r"\bMay\b|\bOptions\b|©", re.sub(r"^\W{0,3}©", "", x))[0]
                        for x in block).casefold()
        return [a for a, _ in WFB_ARMOUR if re.search(r"\b%s\b" % a, text)], i + 1
    return None


def _subject_is(sentence, name):
    """Whether a sentence that grants something speaks of this model: it
    names it, or names no model ("a model with this special rule")."""
    subject = re.split(r"\b(?:has|have|receives?|grants?|are|is)\b", sentence, maxsplit=1)[0]
    words = subject.rsplit(":", 1)[-1].split()
    named = [_letters(w) for w in words[1:] if w[:1].isupper()]
    me = _letters(name)
    return not named or any(n and (n in me or me in n) for n in named)


def wfb_saves(full, name):
    """(ward save, natural armour save) the row's own rules text states for
    this model, each the n of 'n+' or None."""
    ward = natural = None
    for sentence in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", full or "")):
        low = sentence.casefold()
        if "ward save" in low and "against" in low.split("ward save", 1)[-1][:40]:
            continue  # a ward against one kind of attack only
        for pattern, kind in ((r"(\d)\s*\+\s*ward save", "ward"),
                              (r"ward save (?:of )?(\d)\s*\+", "ward"),
                              (r"natural armour save of (\d)\s*\+", "natural")):
            m = re.search(pattern, sentence, re.I)
            if m and _subject_is(sentence, name):
                if kind == "ward" and ward is None:
                    ward = int(m[1])
                elif kind == "natural":
                    natural = min(natural or 7, int(m[1]))
    return ward, natural


def _blow(wmod):
    """The dice of an automatic hit at a Strength modifier: the hand weapon's
    die with the modifier, never less than 1 (PH: minimum damage)."""
    return dice_for(0) + (f"+{wmod}" if wmod > 0 else "") if wmod >= 0 else "1d%d" % max(
        2, int(dice_for(0).split("d")[1]) + 2 * wmod)


def _hits(spec, hit):
    """The effect for a number of automatic hits: (count, sides, bonus)."""
    n, sides, bonus = spec
    if sides is None:
        return dict(hit, packets=n + bonus) if n + bonus > 1 else dict(hit)
    return dict(op="power_roll", dice=f"{n}d{sides}", threshold=n, step=1, degrees=[
        dict(min=k, effects=[dict(hit, packets=n + k + bonus) if n + k + bonus > 1 else dict(hit)])
        for k in range(n * sides - n + 1)])


def tabletop_card(row, system, equipment=None):
    """(card, gaps, actor) for a Warhammer Fantasy Battle unit profile row,
    by the translator's "WFB PROFILE -> D&D 3.5e" tables. A 40K tabletop
    profile is not a conversion source (system-translator
    source-protocols.md: FFG sourcebooks only). ``equipment`` is the model's
    listed armour (WFB_ARMOUR names); when None it is read from the army
    list of the row's book (army_list_equipment)."""
    if system == "wh40k":
        raise Unsupported("source: 40K tabletop profile is not a conversion source; "
                          "convert the unit's FFG roleplay stat block")
    f = row.get("f") or {}
    full, name = row.get("full"), row.get("name") or ""
    p = parse_profile(f.get("profile", ""))
    if "Front" in p:
        raise Unsupported("needs primitive: vehicle armour facings (no T or W)")
    # "I 1 A 06": the scan set the 0 of I 10 in the A column (no WFB value
    # opens with a 0; 10 is the only two-digit one).
    shifted = p.get("I") == "1" and bool(re.fullmatch(r"0\d", p.get("A") or ""))
    if shifted:
        p["I"], p["A"] = "10", p["A"][1]
    # "I 3D6 A 2": the scan ran I 3 into the dice of Random Attacks (D6+2)
    # ("3D6+2" in the book's row); the rule's dice give the attacks.
    split = re.fullmatch(r"(\d)(D\d+)", p.get("I") or "")
    if split and re.fullmatch(r"\d", p.get("A") or ""):
        split = (p["I"], p["A"], split[1], split[2] + "+" + p["A"])
        p["I"] = split[2]
    else:
        split = None
    vals = {}
    for k in ("WS", "S", "T", "W", "A"):
        v = p.get(k)
        if v is None:
            raise Unsupported("source: profile without " + k)
        m = CLEAN.match(v)
        if not m:
            raise Unsupported("needs primitive: random or variable " + k, v)
        vals[k] = int(m[1])
    if vals["W"] < 1 or vals["A"] < 1:
        raise Unsupported("source: profile without attacks or wounds")
    omitted, gaps, notes = [], {}, []
    if shifted:
        notes.append("profile I 10 and A %s: the scan printed I 1 and A 0%s, the 0 of I 10 "
                     "moved into the A column" % (p["A"], p["A"]))
    if split:
        notes.append("profile I %s and A %s: the scan printed I %s and A %s, the book's "
                     "\"%s %s\" (I, then Random Attacks dice)" % (split[2], split[3], split[0],
                                                                 split[1], split[2], split[3]))
    hand = hand_entry(row.get("book"), name) if row.get("book") else {}
    listed, theirs = wfb_rules(full, name)
    if hand.get("others_rules"):
        # The row's text is a neighbouring entry's list (hand: its line).
        listed, theirs = [], []
        notes.append("the rules text of this row is the entry at line %d of the book's text, not "
                     "this model's; its own entry lists no special rules" % hand["others_rules"])
    elif not listed and not theirs and row.get("book"):
        # The row's own text lists no rules (a summary page's profile): the
        # list of the model's entry in the same book, else the hand reading.
        found = army_book_rules(row["book"], name, f.get("unit_context"))
        if not found and hand.get("rules"):
            found = (hand["rules"], hand["line"])
        if found:
            listed, theirs = wfb_rules("SPECIAL RULES" + ("" if found[0].startswith("(") else ": ")
                                       + found[0] + ".", name)
            notes.append(f"special rules from the model's entry at line {found[1]} of the "
                         "book's text")
    if hand.get("add"):
        more, _ = wfb_rules("SPECIAL RULES: " + hand["add"] + ".", name)
        listed += [x for x in more if x[0] not in {k for k, _, _ in listed}]
    rules = {}  # rule -> its bracketed argument
    unported = []
    for key, arg, printed in listed:
        rule = WFB_PORTED.get(key) or WFB_RULEBOOK.get(key)
        if rule:
            rules.setdefault(rule, arg)
        elif key in WFB_UNIT_LEVEL:
            notes.append(f"{printed} ({WFB_UNIT_LEVEL[key]}): a deployment, formation, terrain or "
                         "shooting rule, no effect in a one-on-one fight")
        elif key in WFB_MAGIC:
            notes.append(f"{printed} ({WFB_MAGIC[key]}): a rule of the magic phase; this card "
                         "casts no spells")
            gaps["magic phase rule"] = gaps.get("magic phase rule", 0) + 1
        else:
            unported.append(printed)
    if unported:
        # A rule this converter does not know: the build refuses the card
        # rather than leave it out (tests: every listed rule ported).
        raise Unsupported("special rule without a port", ", ".join(unported))
    if "unbound" in rules:
        rules.setdefault("frenzy", None)
    for printed, whose in theirs:
        notes.append(f"{printed} belongs to {whose}, not to this model")
    troop = (wfb_troop(f.get("troop_type")) if not hand.get("troop") else hand["troop"]) or (
        summary_troop(full, name))
    # Rules a troop type carries (rulebook, Troop Types).
    if troop in ("monstrousinfantry", "monstrouscavalry", "monstrousbeast"):
        rules.setdefault("stomp", None)
    if troop == "monster":
        rules.setdefault("thunderstomp", None)
    if troop == "chariot":
        rules.setdefault("impact hits", "D6")
    if troop == "swarm":
        rules.setdefault("immune", None)
    flat = re.sub(r"\s+", " ", full or "")
    low_text = flat.casefold()
    spoken = re.search(r"[^.]*\battacks? [^.]{0,80}\bare magical", flat, re.I)
    if spoken and _subject_is(spoken[0], name):
        rules.setdefault("magical attacks", None)
        if "flaming attacks special rule" in low_text:
            rules.setdefault("flaming attacks", None)
    breath = re.search(r"Strength (\d+) Breath Weapon", flat)
    if not breath and hand.get("breath"):
        breath = [None, str(hand["breath"][0])]
    extra, dashed = {}, []
    for k in ("M", "BS", "I", "Ld"):
        v = (p.get(k, "") or "").strip()
        if v == "-":
            dashed.append(k)  # the book prints no value: a crew, rider or mount's line
        # "-4": the scan read the table's rule as a dash (no WFB value is negative).
        m = CLEAN.match(re.sub(r"^-(?=\d)", "", v))
        extra[k] = int(m[1]) if m else None
    if extra["M"] is None and rules.get("random movement"):
        spec = wfb_dice(rules["random movement"])
        if spec and spec[1]:
            extra["M"] = (spec[0] * (spec[1] + 1) + 1) // 2 + spec[2]
    page, summary = hand.get("summary") or (None, {})
    for k, v in summary.items():
        if extra[k] is None:
            extra[k] = v
            notes.append(f"profile {k} {v}: the scan lost it; read from the army book's "
                         f"summary page (PDF page {page})")
    for k in ("M", "BS", "I", "Ld"):
        if extra[k] is None and k in dashed:
            notes.append(f"profile {k}: the book prints '-' (no value); the neutral value is used")
        elif extra[k] is None:
            omitted.append(f"profile {k} unreadable: neutral value used")
    attacks = vals["A"]
    frenzy = "frenzy" in rules
    if frenzy:
        attacks += 1  # WHFB 8th: Frenzy grants +1 Attack
    if "slayer axes" in rules:
        attacks += 1  # a pair of axes: an additional hand weapon, +1 Attack
    ward, natural_save = wfb_saves(full, name)
    if "ward 6" in rules or "forest spirit" in rules:
        ward = min(ward or 7, 6)
    for n in (4, 3):
        if f"ward {n}" in rules:
            ward = min(ward or 7, n)
    if rules.get("natural armour"):
        na = re.match(r"\s*(\d)\s*\+", rules["natural armour"])
        if na:
            natural_save = min(natural_save or 7, int(na[1]))
    if "armoured copter" in rules:
        natural_save = min(natural_save or 7, 4)
    if rules.get("scaly skin"):
        sc = re.match(r"\s*(\d)\s*\+", rules["scaly skin"])
        if sc:
            natural_save = min(natural_save or 7, int(sc[1]))
    # Armour: the unit's armour save, from its listed equipment.
    points, worn = 0, []
    sv = re.match(r"^(\d)\+$", p.get("Sv", "") or "")
    chariot = re.search(r"armour\s*save\s*(\d)\s*\+", f.get("troop_type") or "", re.I)
    if equipment is None and row.get("book"):
        found = (army_list_equipment(row["book"], name, f.get("unit_context"))
                 or listed_armour(row["book"], name)
                 or ((list(hand["armour"]), hand["line"]) if "armour" in hand else None))
        if found is not None:
            equipment = found[0]
            notes.append(f"equipment from the army list entry at line {found[1]} of the book's text")
    if hand.get("ward"):
        ward = min(ward or 7, hand["ward"])
    mount = bool(WFB_MOUNTS.search(name.casefold()))
    if mount and equipment is not None:
        # A mount's row: the rider wears the armour; the barding is its own.
        equipment = [x for x in equipment if x == "barding"]
    if sv:
        points, worn = 7 - int(sv[1]), [f"profile save {sv[1]}+"]
    elif chariot:
        points, worn = 7 - int(chariot[1]), [f"chariot armour save {chariot[1]}+"]
    else:
        if natural_save:
            points += 7 - natural_save
            worn.append(f"natural save {natural_save}+")
        for item in equipment or ():
            points += armour_points(item)
            worn.append(item)
        if troop in ("cavalry", "monstrouscavalry") and not mount and (
                equipment is not None or natural_save):
            thick = 2 if "thick-skinned" in low_text or "brass behemoth" in rules else 1
            points += thick
            worn.append("mounted +%d" % thick)
    points = min(points, 6)  # no save is better than 1+
    armour = 2 * points
    if worn:
        notes.append(f"armour save {7 - points}+ ({', '.join(worn)}): AC +{armour}")
    if p.get("Sv") and not sv:
        omitted.append(f"save {p['Sv']}: no armour save carded")
    beast = troop in ("monster", "swarm") or (
        troop in ("warbeast", "monstrousbeast") and not mount)
    daemon = "daemons of chaos" in str(row.get("book")).casefold()
    if equipment is not None and not equipment and not (sv or chariot or natural_save):
        notes.append("no worn armour: its army list entry gives it none")
    elif equipment is None and not (sv or chariot) and (beast or daemon):
        notes.append("no worn armour: " + (
            f"a {troop} has no equipment entry in the army lists" if beast else
            "the Daemons of Chaos army list gives armour to no model but the Bloodthirster "
            "and Skarbrand"))
    elif equipment is None and not (sv or chariot) and row.get("book"):
        # Every model's equipment is read (WFB_HAND for the entries the
        # scan cannot join): a row without one is a new row to read.
        raise Unsupported("armour: no equipment entry read for this model", name)
    elif equipment is None and not (sv or chariot):
        omitted.append("armour: no army book named for this row; no worn armour carded")
    t = _tables()
    profile = {"s": vals["S"], "t": vals["T"]}
    for k in ("I", "Ld"):
        if extra[k]:
            profile[k.lower()] = extra[k]
    scores = t.from_wfb(profile)
    undead = bool(rules.keys() & {"undead", "ethereal"})
    if undead:
        # "Undead use the campaign convention: no CON, HP from d12 HD".
        scores.pop("con", None)
    smod = t.modifier(scores["str"])
    dex, con, wis = (t.modifier(scores[k]) if k in scores else 0 for k in ("dex", "con", "wis"))
    tier = wfb_tier(vals["WS"], vals["S"], vals["T"], vals["W"])
    hd = wfb_hd(vals["WS"], vals["W"])
    die = 6.5 if undead else 4.5
    if tier <= 3:
        # Tier 3 120-180, Tier 2 180-280, Tier 1 300-500, placed by Wounds.
        low_hp, high_hp, usual = {3: (120, 180, 3), 2: (180, 280, 3), 1: (300, 500, 6)}[tier]
        hp = low_hp + (high_hp - low_hp) * min(vals["W"], 2 * usual) // (2 * usual)
    else:
        hp = max(1, int(hd * (die + con)))
    attack = wfb_attack(vals["WS"])
    cha = t.modifier(scores["cha"]) if "cha" in scores else 0
    # "Frenzy -> Rage-equivalent: +attacks/+STR, -AC": the barbarian's rage
    # (+4 Strength, -2 AC) on top of the extra Attack, always on.
    rage = 2 if frenzy else 0
    effect = dict(op="profile", accuracy=attack + rage, dice=dice_for(0), bonus=smod + rage,
                  power_category="one_hand",
                  ability_terms=dict(attack="str", damage="str", halves=2))
    used = []  # rules with a line in WFB_NOTES

    def has(rule):
        if rule in rules:
            if rule in WFB_NOTES and rule not in used:
                used.append(rule)
            return True
        return False

    kind = "fire" if has("flaming attacks") else None
    if kind:
        effect["damage_kind"] = kind
    if "allow no armour saves" in low_text and "magical attacks" in rules:
        effect["touch"] = True  # "allow no armour saves": a touch attack
        notes.append("its attacks allow no armour saves: touch attacks")
    magical = [has("magical attacks"), has("ethereal"), has("forest spirit"), "daemonic" in rules]
    if any(magical):
        # Magical attacks: Ethereal, Daemonic, Daemonic Attacks, Forest Spirit.
        effect["overcomes"] = ["magic"]
    heroic = has("heroic killing blow")
    if heroic or any([has("killing blow"), has("hellblade")]):
        # "Critical threat range increase + decapitation rider on nat 20 vs.
        # same-size": the threat range doubled, and abilities KILLING_BLOW.
        effect.update(critical=19, killing_blow="heroic" if heroic else True)
    if any([has("armour piercing"), has("daemon of slaanesh")]):
        effect["armour_piercing"] = 2  # one armour save step, AC +2(7-n)
    if has("slayer") and not kind:
        # Toughness and ward rows give DR: a divisor on the DR its blows meet.
        effect["armor_divisor"] = 3 if has("daemon slayer") else 2
    for rule in ("slayer axes", "deathblow", "unbound", "ward 4", "ward 3", "natural armour"):
        has(rule)
    if has("multiple wounds"):
        spec = wfb_dice(rules["multiple wounds"])
        if spec and spec[1]:
            effect["scale"] = (spec[0] * (spec[1] + 1) + 1) // 2 + spec[2]
        elif spec:
            effect["scale"] = spec[0]
    if has("dragon slayer") and "scale" not in effect:
        # Multiple Wounds (D3) against monsters: the mean of D3 against a
        # creature too large for a Killing Blow (WFB_KILLABLE).
        effect["scale_vs"] = dict(immunity="killing_blow", scale=2)
    on_hit = []
    if has("warpflame"):
        # A Toughness test, or D3 wounds with no armour save: two blows.
        n, sides, plus = re.fullmatch(r"(\d+)d(\d+)([+-]\d+)?", _blow(smod)).groups()
        on_hit.append(dict(op="energy", kind="physical", target="other", save="fort",
                           dc=10 + hd // 2 + con, value=f"{2 * int(n)}d{sides}" + (
                               "%+d" % (2 * int(plus)) if plus else "")))
    if has("poison"):
        # "Poison, Fort DC by tier, STR or CON damage": DC 10 + half HD + CON.
        ability, value = WFB_POISON[tier]
        on_hit.append(dict(op="ability_damage", target="other", save="fort",
                           dc=10 + hd // 2 + con, ability=ability, value=value,
                           condition="poison"))
    if "vampiric" in rules and not kind:
        # "HP drain on hit heals attacker".
        effect["extra_dice"] = [dict(value="1d6", living=True, drain=True)]
    if has("predatory fighter"):
        again = dict(effect, **({"on_hit": list(on_hit)} if on_hit else {}))
        on_hit.append(dict(op="power_roll", dice="1d6", threshold=6, effects=[again]))
    if on_hit:
        effect["on_hit"] = on_hit
    # A Stomp or Thunderstomp strikes last: after the model's own attacks.
    hit = dict(op="energy", kind="physical", target="other",
               value=_blow(smod))
    tail = []
    if has("thunderstomp"):
        tail.append(_hits((1, 6, 0), dict(hit, condition="stomp")))
    elif has("stomp"):
        tail.append(dict(hit, condition="stomp"))
    abilities, pools = {}, {}
    # Effects before its attacks, and more attacks with its attack routine.
    lead, more = [], []
    if has("iron claw"):
        lead.append(dict(op="mod", target="other", stat="ac", value=-20, until="end",
                         save="ref", dc=10 + hd // 2 + dex, group="wfb.iron_claw"))
    if has("eternal dance"):
        lead.append(dict(op="mod", target="other", stat="str", value=-4, until="end",
                         group="wfb.eternal_dance"))
    if has("fiend tail"):
        more.append(dict(op="power_roll", dice="1d3", threshold=1, step=1, degrees=[
            dict(min=k, effects=[dict(effect, offsets=[0] * (k + 1))]) for k in range(3)]))
    crew = hand.get("crew")
    if crew and has("howdah crew"):
        count, cws, cs, ca = crew
        cmod = t.modifier(t.from_wfb({"s": cs})["str"])
        more.append(dict(op="profile", accuracy=wfb_attack(cws), dice=dice_for(0), bonus=cmod,
                         power_category="one_hand", offsets=[0] * (count * ca),
                         ability_terms=dict(attack="str", damage="str", halves=2)))
        notes.append(f"Howdah Crew: {count} crew, WS {cws}, S {cs}, A {ca} each")
    # The opening round, which the engine starts in contact, is the charge.
    charge_strength = int(has("resolute")) + int(has("daemon of khorne"))
    charge_attacks = int(has("devastating charge"))
    impale = re.search(r"close combat attacks have a \+(\d) Strength bonus on a turn in "
                       r"which it charges", flat)
    if impale:
        charge_strength += int(impale[1])
        used.append("impale")
    swoop = re.search(r"on a turn in which an? ([\w' -]{1,30}) charges, it has the Killing "
                      r"Blow special rule", flat, re.I)
    charge_blow = bool(swoop) and "killing_blow" not in effect and (
        _letters(swoop[1]).rstrip("s") == _letters(name).rstrip("s"))
    impact = wfb_dice(rules["impact hits"]) if has("impact hits") else None
    puff = None
    if breath:
        # Rulebook, Breath Weapon: once per game; in close combat 2D6
        # automatic hits at the weapon's Strength, with its other attacks.
        bmod = t.modifier(t.from_wfb({"s": int(breath[1])})["str"])
        puff = _hits((2, 6, 0), dict(op="energy", kind="physical", target="other",
                                     value=_blow(bmod)))
        used.append("breath weapon")
    if charge_strength or charge_attacks or impact or charge_blow:
        up = t.modifier(t.from_wfb({"s": vals["S"] + charge_strength})["str"]) - smod
        charged = dict(effect, accuracy=effect["accuracy"] + up, bonus=effect["bonus"] + up,
                       offsets=[0] * (attacks + charge_attacks))
        if charge_blow:
            charged.update(critical=19, killing_blow=True)
            used.append("charge killing blow")
        opening = ([_hits(impact, hit)] if impact else []) + ([puff] if puff else [])
        abilities["Charge"] = dict(time="main", full_round=True, cost={"charge": 1},
                                   effects=lead + opening + [charged] + more + tail)
        pools["charge"] = dict(max=1, reset="encounter")
    elif puff:
        abilities["Breath Weapon"] = dict(
            time="main", full_round=True, cost={"breath": 1},
            effects=lead + [puff, dict(effect, offsets=[0] * attacks)] + more + tail)
        pools["breath"] = dict(max=1, reset="encounter")
    if has("shadow dances"):
        # A dance a round, never the same two rounds running: a cooldown.
        abilities["Whirling Death"] = dict(time="main", full_round=True, cooldown=1, effects=lead + [
            dict(effect, offsets=[0] * attacks, armour_piercing=2, critical=19,
                 killing_blow=effect.get("killing_blow", True))] + tail)
        abilities["Storm of Blades"] = dict(time="main", full_round=True, cooldown=1, effects=lead + [
            dict(effect, offsets=[0] * (attacks + 1))] + tail)
    random = wfb_dice(rules.get("random attacks") or "") if "random attacks" in rules else None
    if random and random[1] and has("random attacks"):
        # Its attacks each turn rolled on the rule's dice (and any it gains).
        n, sides, plus = random
        gained = attacks - vals["A"]
        abilities["Hand Weapon (Random Attacks)"] = dict(
            time="main", full_round=True, effects=lead + [dict(
                op="power_roll", dice=f"{n}d{sides}", threshold=n, step=1, degrees=[
                    dict(min=k, effects=[dict(effect, offsets=[0] * max(1, n + k + plus + gained))])
                    for k in range(n * sides - n + 1)])] + more + tail)
    elif attacks > 1 or more:
        abilities[f"Hand Weapon ({attacks} attacks)"] = dict(
            time="main", full_round=True,
            effects=lead + [dict(effect, offsets=[0] * attacks)] + more + tail)
    abilities["Hand Weapon"] = dict(time="main", effects=lead + [effect] + tail)
    if has("troll vomit"):
        vmod = t.modifier(t.from_wfb({"s": 5})["str"])
        abilities["Vomit"] = dict(time="main", full_round=True, effects=[dict(
            op="energy", kind="physical", target="other", value=_blow(vmod))] + tail)
    if has("tree whack"):
        n, sides = dice_for(0).split("d")
        abilities["Tree Whack"] = dict(time="main", full_round=True, effects=[dict(
            op="energy", kind="physical", target="other", save="ref",
            dc=10 + hd // 2 + smod,
            value=f"{4 * int(n)}d{sides}" + (f"+{4 * smod}" if smod > 0 else ""))])
    natural, dr = WFB_TOUGHNESS.get(min(vals["T"], 8), (0, 0))
    if vals["T"] == 5 and not (undead or "daemonic" in rules):
        dr = 0  # "consider DR 5/magic on undead/daemons"
    if "daemonic" in rules:
        ward = min(ward or 7, 5)  # Daemonic is a 5+ ward save
    if has("mark of tzeentch"):
        ward = max(3, ward - 1) if ward else 6
    if ward:
        # "Ward Save 6+/5+/4+ -> DR x/-; 4+ ward = DR 10/-": 5 a step.
        dr = max(dr, {6: 2, 5: 5, 4: 10}.get(ward, 10 if ward < 4 else 0))
        if ward == 5 and has("daemon of tzeentch"):
            dr = max(dr, 6)
        notes.append(f"ward save {ward}+")
    if rules.keys() & {"fear", "terror"}:
        # "Fear aura, Will DC 10 + 1/2 HD + CHA (Terror: shaken -> frightened)".
        abilities["Terror" if "terror" in rules else "Fear"] = dict(time="swift", effects=[dict(
            op="frighten", target="other", radius=30, save="will", dc=10 + hd // 2 + cha)])
        if "terror" not in rules:
            used.append("fear")
    if has("ancestral grudge"):
        abilities["Ancestral Grudge"] = dict(time="swift", cost={"grudge": 1}, effects=[dict(
            op="power_roll", dice="1d6", threshold=5, effects=[dict(
                op="mod", stat="reroll_misses", value=1, until="end", group="wfb.hatred")])])
        pools["grudge"] = dict(max=1, reset="encounter")
    # Standing rules: modifiers in place before the first turn.
    initial = []
    if "ethereal" in rules:
        # "Incorporeal subtype; magic to hit": the incorporeal 50% miss
        # chance, and nothing nonmagical harms it.
        initial += [dict(op="mod", stat="concealment", value=50, until="encounter", turns=1,
                         group="wfb.ethereal"),
                    dict(op="mod", stat="dr", value=1000, dr_bypass="magic", until="encounter",
                         turns=1, group="wfb.ethereal.dr")]
    if has("always strikes last") and "always strikes first" not in rules:
        initial.append(dict(op="mod", stat="initiative", value=-20, until="encounter", turns=1,
                            group="wfb.asl"))
    if has("always strikes first") and "always strikes last" not in rules:
        initial += [dict(op="mod", stat="initiative", value=20, until="encounter", turns=1,
                         group="wfb.asf"),
                    dict(op="mod", stat="reroll_misses_faster", value=1, until="encounter",
                         turns=1, group="wfb.asf.reroll")]
    if has("hatred"):
        initial.append(dict(op="mod", stat="reroll_misses", value=1, until="end", turns=1,
                            group="wfb.hatred"))
    if has("soporific musk"):
        # The foe's -3 to hit it is its +3 AC; the foe's -1 initiative its +1.
        initial += [dict(op="mod", stat="ac", value=3, until="encounter", turns=1,
                         group="wfb.musk"),
                    dict(op="mod", stat="initiative", value=1, until="encounter", turns=1,
                         group="wfb.musk.i")]
    if has("cold-blooded"):
        initial.append(dict(op="mod", stat="will", value=3, until="encounter", turns=1,
                            group="wfb.cold"))
    if any([has("daemon of nurgle"), has("mark of nurgle")]):
        initial.append(dict(op="mod", stat="ac", value=3, until="encounter", turns=1,
                            group="wfb.nurgle"))
    if "shieldwall" in rules:
        if "shield" in (equipment or ()):
            has("shieldwall")
            initial.append(dict(op="mod", stat="defense", value=1, until="end", turns=1,
                                group="wfb.shieldwall"))
        else:
            notes.append("Shieldwall: no shield in its listed equipment, so no Parry save to raise")
    if initial:
        abilities["Standing rules"] = dict(time="initial", effects=initial)
    resist = "magic resistance" in rules
    good_will = (extra["Ld"] or 7) >= 8 or has("stubborn")
    for rule in ("large target", "flammable", "stupidity", "regeneration", "random movement",
                 "brass behemoth", "storm rage", "armoured copter"):
        has(rule)
    card = {
        "system": "35",
        "status": "WHFB 8th profile conversion",
        "scope": "Profile M, WS, S, T, W, I, A, Ld by the translator's WFB tables; the armour "
        "save from the listed equipment, ward save and special rules carded, each "
        "interpretation in the notes.",
        "reviewed": False,
        "hp": hp,
        "hd": hd,
        "attributes": scores,
        "ac": 10 + dex + natural + armour - rage,
        "touch": 10 + dex,
        # The armour save's part of AC: what Armour Piercing works against.
        "armor_bonus": armour,
        "dr": dr,
        # "Magic Resistance -> SR = 10 + HD".
        "sr": 10 + hd if resist else 0,
        # The hybrid parry is the GURPS one, 3 + skill / 2, and the table
        # gives "GURPS weapon skill = (WS x 2) + 2": WS + 4.
        "defense": vals["WS"] + 4,
        "initiative": dex,
        "bab": attack - smod,
        "saves": {"fort": hd // 3 + con, "ref": hd // 3 + dex,
                  "will": (2 + hd // 2 if good_will else hd // 3) + wis},
        "abilities": abilities,
        # The charge, then the attack routine (A), then the single attack.
        "policy": list(abilities),
        "omitted": omitted,
        "notes": [f"tier {tier} by the WFB calibration anchors", *notes,
                  *(WFB_NOTES[r] for r in used)],
        "wfb_profile": dict(profile, ws=vals["WS"], w=vals["W"], a=vals["A"]),
    }
    if pools:
        card["pools"] = pools
    if "deathblow" in rules:
        card["deathblow"] = "Hand Weapon"
    if troop:
        card["wfb_profile"]["troop"] = troop
    actor = dict(speed=WFB_MOVE[max(1, min(10, extra["M"] or 4))])
    immunities = []
    if undead:
        # "Undead -> Immune mind-affecting/fear; destroyed at 0".
        card["type"] = dict(type="undead", subtypes=["incorporeal"] if "ethereal" in rules else [])
        # No Constitution score: nothing for a venom to damage (SRD, undead
        # traits: immunity to poison).
        immunities += ["mind_affecting", "fear", "poison"]
    elif rules.keys() & {"immune", "frenzy", "fear", "terror", "stupidity", "forest spirit"}:
        # Immune to Psychology (Frenzy, Stupidity and Forest Spirit grant
        # it); a model that causes Fear or Terror is itself immune to it
        # (WFB 8th rulebook, Fear).
        immunities.append("fear")
    large = "large target" in rules
    if troop and troop not in WFB_KILLABLE or large:
        immunities.append("killing_blow")
    if troop and troop not in WFB_STOMPABLE or large:
        immunities.append("stomp")
    if immunities:
        card["effect_immunities"] = immunities
    if "flammable" in rules:
        card["vulnerable"] = ["fire"]
    if "storm rage" in rules:
        card["resistance"] = {"electricity": 20}
    if "regeneration" in rules:
        # "Fast healing 5-15 by tier; bypassed by fire".
        actor["regeneration"] = 15 if tier <= 2 else 10 if tier == 3 else 5
        card["regeneration_bypass"] = ["fire"]
    if "fly" in rules:
        actor["fly"] = 60  # a flyer moves 10 on the tabletop: the M 8+ row's top
    return card, gaps, actor
