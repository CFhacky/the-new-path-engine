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


SPECIAL = re.compile(r"special rules?\s*:\s*(.*?)(?:\n\s*\n|$)", re.I | re.S)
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
    """Listed special-rule names (the 'SPECIAL RULES: a, b, c.' line), lowercased."""
    names = []
    for m in SPECIAL.finditer(full or ""):
        for x in m[1].split(","):
            x = re.sub(r"\s+", " ", x).strip().rstrip(".").strip()
            if x and len(x) < 40:
                names.append(x)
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


# Special rules the translator's "Special Rules -> Abilities" table ports.
WFB_PORTED = {
    "fear": "fear", "terror": "terror", "undead": "undead", "ethereal": "ethereal",
    "regeneration": "regeneration", "killing blow": "killing blow",
    "heroic killing blow": "killing blow", "frenzy": "frenzy",
    "poisoned attacks": "poison", "magic resistance": "magic resistance",
    "daemonic": "daemonic", "vampiric": "vampiric", "the hunger": "vampiric",
    "the red thirst": "vampiric", "fly": "fly", "flying cavalry": "fly", "hover": "fly",
    "immune to psychology": "immune", "unbreakable": "immune",
}


def tabletop_card(row, system):
    """(card, gaps, actor) for a Warhammer Fantasy Battle unit profile row,
    by the translator's "WFB PROFILE -> D&D 3.5e" tables. A 40K tabletop
    profile is not a conversion source (system-translator
    source-protocols.md: FFG sourcebooks only)."""
    if system == "wh40k":
        raise Unsupported("source: 40K tabletop profile is not a conversion source; "
                          "convert the unit's FFG roleplay stat block")
    f = row.get("f") or {}
    p = parse_profile(f.get("profile", ""))
    if "Front" in p:
        raise Unsupported("needs primitive: vehicle armour facings (no T or W)")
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
    omitted, gaps = [], {}
    extra = {}
    for k in ("M", "BS", "I", "Ld"):
        m = CLEAN.match(p.get(k, "") or "")
        extra[k] = int(m[1]) if m else None
        if extra[k] is None:
            omitted.append(f"profile {k} unreadable: neutral value used")
    attacks = vals["A"]
    names = special_rules(row.get("full"))
    if not names and system == "wh40k":
        names = leading_rules(row.get("full"))
    low = [n.casefold() for n in names]
    natural_save = None
    kind = None
    for n in low:
        if n.startswith("frenzy") and system == "whfb":
            attacks += 1  # WHFB 8th: Frenzy grants +1 Attack
        sc = re.match(r"scaly skin\s*\((\d)\s*\+", n)
        if sc:
            natural_save = int(sc[1])
    nat = re.search(r"natural armour save of (\d)\s*\+", row.get("full") or "", re.I)
    if nat:
        natural_save = min(natural_save or 7, int(nat[1]))
    # "Special Rules -> Abilities" (wargame-profile-conversion.md): the rules
    # that table translates are carded below, not listed as omitted.
    ported = set()
    for name, n in zip(names, low):
        base = re.sub(r"\s*[(:].*$", "", n)
        if base in WFB_PORTED:
            ported.add(WFB_PORTED[base])
        elif n.startswith("flaming attacks"):
            kind = "fire"
        elif base in NAMED:
            omitted.append("special rule " + NAMED[base])
            gaps[NAMED[base]] = gaps.get(NAMED[base], 0) + 1
        elif _title_case(name) and not (n.startswith("scaly skin") or (
                n.startswith("frenzy") and system == "whfb")):
            # Listed in the source but not carded: say so rather than drop it.
            omitted.append(f"special rule {name}: not modelled")
    sv = re.match(r"^(\d)\+$", p.get("Sv", "") or "")
    armour = 2 * (7 - int(sv[1])) if sv else 0
    if p.get("Sv") and not sv:
        omitted.append(f"save {p['Sv']}: no armour save carded")
    if natural_save:
        armour = max(armour, 2 * (7 - natural_save))
    if system == "whfb" and not natural_save:
        omitted.append("armour: WHFB equipment is not in the profile; AC from Dex only")
    if system == "wh40k":
        omitted.append("wargear: 40K profiles list no weapons; ranged attacks not carded")
    t = _tables()
    profile = {"s": vals["S"], "t": vals["T"]}
    for k in ("I", "Ld"):
        if extra[k]:
            profile[k.lower()] = extra[k]
    scores = t.from_wfb(profile)
    undead = bool(ported & {"undead", "ethereal"})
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
    frenzy = "frenzy" in ported and system == "whfb"
    # "Frenzy -> Rage-equivalent: +attacks/+STR, -AC": the barbarian's rage
    # (+4 Strength, -2 AC) on top of the extra Attack, always on.
    rage = 2 if frenzy else 0
    effect = dict(op="profile", accuracy=attack + rage, dice=dice_for(0), bonus=smod + rage,
                  power_category="one_hand",
                  ability_terms=dict(attack="str", damage="str", halves=2))
    if kind:
        effect["damage_kind"] = kind
    notes = []
    if "killing blow" in ported:
        # "Critical threat range increase + decapitation rider on nat 20":
        # the threat range doubled (19-20) and x3 on the confirmed critical.
        effect.update(critical=19, multiplier=3)
        notes.append("Killing Blow interpreted as threat 19-20, x3 (no decapitation effect in the engine)")
    if "poison" in ported:
        # "Poison, Fort DC by tier, STR or CON damage": DC 10 + half HD + CON.
        effect["on_hit"] = [dict(op="energy", kind="poison", target="other", save="fort",
                                 dc=10 + hd // 2 + con, value="1d6")]
        notes.append("Poisoned Attacks interpreted as 1d6 poison damage, Fort negates "
                     "(the engine has no ability damage on a hit)")
    if "vampiric" in ported and not kind:
        # "HP drain on hit heals attacker".
        effect["extra_dice"] = [dict(value="1d6", living=True, drain=True)]
    abilities = {"Hand Weapon": dict(time="main", effects=[effect])}
    if attacks > 1:
        abilities = {f"Hand Weapon ({attacks} attacks)": dict(
            time="main", full_round=True, effects=[dict(effect, offsets=[0] * attacks)]),
            **abilities}
    natural, dr = WFB_TOUGHNESS.get(min(vals["T"], 8), (0, 0))
    if vals["T"] == 5 and not (undead or "daemonic" in ported):
        dr = 0  # "consider DR 5/magic on undead/daemons"
    if "daemonic" in ported:
        dr = max(dr, 5)  # Daemonic is a 5+ ward save: "Ward Save 6+/5+/4+ -> DR x/-"
    if ported & {"fear", "terror"}:
        # "Fear aura, Will DC 10 + 1/2 HD + CHA (Terror: shaken -> frightened)".
        abilities["Terror" if "terror" in ported else "Fear"] = dict(time="swift", effects=[dict(
            op="frighten", target="other", radius=30, save="will", dc=10 + hd // 2 + cha)])
        if "terror" not in ported:
            notes.append("Fear interpreted as frightened on a failed save (the engine has no shaken)")
    ward = re.search(r"ward save\D{0,12}(\d)\s*\+", row.get("full") or "", re.I)
    if ward:
        # "Ward Save 6+/5+/4+ -> DR x/-; 4+ ward = DR 10/-": 5 a step.
        dr = max(dr, {6: 2, 5: 5, 4: 10}.get(int(ward[1]), 10 if int(ward[1]) < 4 else 0))
    resist = "magic resistance" in ported
    good_will = (extra["Ld"] or 7) >= 8
    card = {
        "system": "35",
        "status": "WHFB 8th profile conversion",
        "scope": "Profile M, WS, S, T, W, I, A, Ld by the translator's WFB tables; armour "
        "save, ward save and Magic Resistance carded; other special rules and wargear are "
        "listed under omitted.",
        "reviewed": False,
        "hp": hp,
        "hd": hd,
        "attributes": scores,
        "ac": 10 + dex + natural + armour - rage,
        "touch": 10 + dex,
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
        # The attack routine (A) before the single attack.
        "policy": list(abilities),
        "omitted": omitted,
        "notes": [f"tier {tier} by the WFB calibration anchors", *notes],
        "wfb_profile": dict(profile, ws=vals["WS"], w=vals["W"], a=vals["A"]),
    }
    actor = dict(speed=WFB_MOVE[max(1, min(10, extra["M"] or 4))])
    if undead:
        # "Undead -> Immune mind-affecting/fear; destroyed at 0".
        card["type"] = dict(type="undead", subtypes=["incorporeal"] if "ethereal" in ported else [])
        card["effect_immunities"] = ["mind_affecting", "fear"]
    elif ported & {"immune", "frenzy", "fear", "terror"}:
        # Immune to Psychology (Frenzy grants it); a model that causes Fear
        # or Terror is itself immune to it (WFB 8th rulebook, Fear).
        card["effect_immunities"] = ["fear"]
    if "regeneration" in ported:
        # "Fast healing 5-15 by tier; bypassed by fire".
        actor["regeneration"] = 15 if tier <= 2 else 10 if tier == 3 else 5
        card["notes"].append("Regeneration is not bypassed by fire here (the engine's regeneration has no bypass)")
    if "fly" in ported:
        actor["fly"] = 60  # a flyer moves 10 on the tabletop: the M 8+ row's top
    if "ethereal" in ported:
        # "Incorporeal subtype; magic to hit": the incorporeal 50% miss chance.
        card["abilities"]["Ethereal"] = dict(time="swift", effects=[dict(
            op="mod", stat="concealment", value=50, until="encounter", group="wfb.ethereal")])
        card["notes"].append("Ethereal interpreted as the incorporeal 50% miss chance against every attack")
        card["policy"] = list(card["abilities"])
    return card, gaps, actor
