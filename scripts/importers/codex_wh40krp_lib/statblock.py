"""Deterministic readers for 40K Roleplay stat-block layouts.

Every function here reads one fixed field format of the Fantasy Flight 40K
Roleplay lines (Dark Heresy, Rogue Trader, Deathwatch, Black Crusade, Only
War): the characteristic row, Wounds, Movement, the Armour line, Traits
(Unnatural characteristics, Natural Armour) and the Weapons line with its
parenthesised profile "(range; RoF; damage; Pen; ...; qualities)". Nothing
here interprets rules prose. A value the layout does not carry is None.
"""

import re

CHARACTERISTICS = ("ws", "bs", "s", "t", "ag", "int", "per", "wp", "fel")
DASHES = "–—−�-"
# Section labels that end the Armour or Weapons field.
LABELS = (r"Armour|Armor|Weapons?|Gear|Skills|Talents|Traits|Total TB|Threat Rating|"
          r"Movement|Move|Wounds|Special Rules|Mutations|Malignancies|Disorders|"
          r"Corruption Points|Insanity Points|Psychic Powers|Psy Rating|Influence")


def number(text):
    """The integer a characteristic or wounds cell holds, or None for a dash."""
    if text is None:
        return None
    m = re.match(r"\s*\(?(\d+)\)?", str(text))
    return int(m[1]) if m else None


def characteristics(fields):
    return {k: number(fields.get(k)) for k in CHARACTERISTICS}


def split_cells(fields):
    """Characteristics whose cell is a lone unpadded digit. The 40K lines print
    every characteristic as two digits ("05"), so a lone "2" is a two-digit
    value the export split in two ("2 3" for 23), which shifts every later
    column one place."""
    return [k for k in CHARACTERISTICS if re.fullmatch(r"\s*\d\s*", str(fields.get(k) or ""))]


def wounds(fields, full):
    w = number(fields.get("wounds"))
    if w is None and full:
        m = re.search(r"\bWounds\s*:?\s*(\d+)", full)
        w = int(m[1]) if m else None
    return w


def movement(fields, full):
    """(half, full, charge, run) metres, or None."""
    text = fields.get("movement")
    if not text and full:
        m = re.search(r"\b(?:Movement|Move)\s*:\s*([^\n]+)", full)
        text = m[1] if m else None
    if not text:
        return None
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", text)
    return (float(m[1]), float(m[2])) if m else None


def field(full, label):
    """Text of a labelled field (``Armour:``, ``Weapons:``) up to the next
    label, with line breaks folded. The first occurrence wins."""
    if not full:
        return None
    m = re.search(r"(?:^|\n|\.\s)\s*(?:" + label + r")\b[^:\n]{0,40}:", full)
    if not m:
        return None
    rest = full[m.end():]
    end = re.search(r"\n\s*(?:" + LABELS + r")\b[^:\n]{0,40}:|\n\s*†|\n\s*\*|\n\s*##|"
                    r"\n\s*(?:Adventure Seeds|Use in|Special Rules)", rest)
    text = rest[: end.start()] if end else rest[:1200]
    return " ".join(text.split())


def unnatural(traits, characteristic):
    """('x', n) multiplier or ('+', n) addition for an Unnatural <characteristic>
    trait, else None."""
    if not traits:
        return None
    m = re.search(r"Unnatural\s+" + characteristic + r"\s*\(\s*([x×+]?)\s*(\d+)\s*\)",
                  traits, re.I)
    if not m:
        return None
    return ("x", int(m[2])) if m[1] in ("x", "×") else ("+", int(m[2]))


def bonus(value, trait):
    """A characteristic bonus (tens digit), with an Unnatural trait applied."""
    if value is None:
        return None
    b = value // 10
    if trait is None:
        return b
    kind, n = trait
    return b * n if kind == "x" else b + n


def total_tb(full, traits=""):
    """The block's Total TB line, else the Daemonic trait's TB (the Daemonic
    trait doubles TB, and blocks without a Total TB line state it there)."""
    m = re.search(r"Total TB\s*:?\s*(\d+)", full or "")
    if not m:
        m = re.search(r"\bDaemonic\s*\(\s*TB\s*(\d+)\s*\)", traits or "", re.I)
    return int(m[1]) if m else None


def body_armour(text):
    """Armour points on the body from an Armour field, or None when the field
    does not state them. "None" is 0."""
    if text is None:
        return None
    t = text.replace("’", "'")
    if re.match(r"\s*None\b", t, re.I):
        return 0
    found = []
    for pattern in (r"\bBody\s*(\d+)", r"\bAll\s*(\d+)", r"\b(\d+)\s*All\b",
                    r"\bAll\s+Locations?\s*(\d+)", r"\bBody\s*:\s*(\d+)"):
        found += [int(x) for x in re.findall(pattern, t, re.I)]
    if not found:
        return None
    # Several garments: the best body value the text states for one location
    # (the 40K rules do not stack armour; the best applies).
    return max(found)


LOCATION_WORD = re.compile(r"\b(?:(?:right|left)\s+)?(head|arms?|body|legs?)\b", re.I)
LOCATION_POINTS = re.compile(r"\b(?:(?:right|left)\s+)?(head|arms?|body|legs?)\s*:?\s*(\d+)", re.I)
ALL_POINTS = re.compile(r"\bAll(?:\s+Locations?)?\s*:?\s*(\d+)|\b(\d+)\s*All\b", re.I)


def location_armour(text):
    """Armour Points by location {head, arms, body, legs} when the Armour
    field states different values per location, else None (body_armour
    covers a single value). Every location the text names must carry its
    own number ("Arms, Body 4" is ambiguous and refused); a location it does
    not name has 0; several garments keep the best value per location."""
    if text is None or re.match(r"\s*None\b", text, re.I):
        return None
    all_but_head = re.search(r"\(\s*(\d+)\s+All\s+but\s+Head\s*\)\.?$", text, re.I)
    if all_but_head:
        points = int(all_but_head[1])
        return dict(head=0, arms=points, body=points, legs=points)
    words = LOCATION_WORD.findall(text)
    named = LOCATION_POINTS.findall(text)
    if not named or len(words) != len(named):
        return None
    base = max([int(a or b) for a, b in ALL_POINTS.findall(text)] or [0])
    points = dict(head=base, arms=base, body=base, legs=base)
    for word, n in named:
        loc = {"arm": "arms", "leg": "legs"}.get(word.casefold(), word.casefold())
        points[loc] = max(points[loc], int(n))
    return points if len(set(points.values())) > 1 else None


DAMAGE = re.compile(r"(\d+)\s*[dD]\s*(\d+)\s*(?:([+" + DASHES + r"])\s*(\d+))?\s*[†‡*]*\s*([IREX])?\b")
PEN = re.compile(r"\bPen(?:etration)?\s*:?\s*(\d+)", re.I)
RANGE = re.compile(r"(?:^|;|\()\s*(\d+(?:\.\d+)?)\s*m\b")
ROF = re.compile(r"([S1" + DASHES + r"])\s*/\s*([\d" + DASHES + r"]*)\s*/\s*([\d" + DASHES + r"]*)")


def split_items(text):
    """Top-level weapons of a Weapons field: 'name (profile)' groups split at
    commas, 'or' and 'and' outside parentheses."""
    items, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if depth == 0 and ch in ",;":
            items.append(cur)
            cur = ""
            continue
        cur += ch
        if depth == 0 and ch == ")":
            items.append(cur)
            cur = ""
    items.append(cur)
    out = []
    for item in items:
        item = re.sub(r"^\s*(?:or|and|plus|either)\s+", "", item.strip(), flags=re.I)
        item = re.sub(r"^\s*(?:or|and|plus|either)\s+", "", item, flags=re.I)
        if "(" in item and ")" in item:
            out.append(item)
    return out


def weapon(item):
    """One weapon dict from 'name (profile)', or None without damage dice."""
    name = item[: item.index("(")].strip(" .:")
    profile = item[item.index("(") + 1: item.rindex(")")]
    m = DAMAGE.search(profile)
    if not m or not name.strip(" .:") or int(m[1]) < 1 or int(m[2]) < 2:
        return None
    sign = -1 if m[3] and m[3] in DASHES else 1
    rng = RANGE.search(profile[: m.start()])
    rof = ROF.search(profile[: m.start()])
    pen = PEN.search(profile)
    head = profile[: m.start()].casefold()
    melee = "melee" in head or (not rng and not rof)
    after = profile[m.end():]
    qualities = [q.strip(" .") for q in re.split(r"[;,]", PEN.sub("", after))
                 if q.strip(" .") and not re.match(r"\s*(?:Clip|Shots|Rld|Reload|\d)", q.strip(), re.I)]
    return dict(
        name=label(name),
        dice=int(m[1]), faces=int(m[2]), bonus=sign * int(m[4] or 0),
        kind=m[5],
        pen=int(pen[1]) if pen else 0,
        range=float(rng[1]) if rng and not melee else None,
        single=None if melee or not rof else rof[1] in ("S", "1"),
        melee=melee,
        qualities=sorted({quality(q) for q in qualities}),
        # A Heavy weapon is fired braced (see codex_wh40krp.creature_card).
        **({"heavy": True} if not melee and re.match(r"\s*heavy\b", head) else {}),
        # Primitive (X): each damage die above X counts as X (Only War and
        # Black Crusade; see codex_wh40krp.creature_card).
        **{"primitive_cap": int(cap[1]) for q in qualities
           if (cap := re.match(r"primitive\s*[\(\[]\s*(\d+)", q.strip(), re.I))},
    )


# Quality names the converter recognises; anything else in a profile is kept
# only as "other quality" so no rules prose is stored.
QUALITIES = (
    "accurate", "balanced", "blast", "concussive", "crippling", "defensive", "devastating",
    "fast", "felling", "flame", "flexible", "force", "haywire", "holy", "howling",
    "inaccurate", "innacurate", "maximal", "melta", "ogryn proof", "overcharge", "overheats",
    "overheat", "piercing", "power field", "primitive", "proven", "razor sharp", "recharge",
    "reliable", "sanctified", "scatter", "shocking", "smoke", "snare", "spray", "storm",
    "tearing", "toxic", "twin linked", "unbalanced", "unreliable", "unstable", "unwieldy",
    "volatile", "warp weapon", "mono", "gauss", "graviton", "lance", "rending",
)


def fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text).casefold()).split())


def quality(text):
    base = fold(re.sub(r"\s*[\(\[].*", "", text))
    return base if base in QUALITIES else "other quality"


def label(name):
    """A weapon label: the text after the last colon or bullet, kept only
    when it reads as a name (at most five words); otherwise None."""
    name = re.split(r"[:\u2022]|\.\s", name)[-1]
    name = " ".join(name.split()).strip(" .,;")
    words = name.split()
    if not words or len(words) > 5 or re.search(r"\b(may|following|choose|replace|which|will|can)\b", name, re.I):
        return None
    return name


def weapons(text):
    if not text or re.match(r"\s*None\b", text, re.I):
        return []
    out = []
    for item in split_items(text):
        w = weapon(item)
        if w:
            if w["name"] is None:
                w["name"] = f"Weapon {len(out) + 1}"
            out.append(w)
    return out


def skill_bonus(skills, name):
    """None when the skill is absent; else its listed +N (0 when bare)."""
    if not skills:
        return None
    m = re.search(r"\b" + name + r"\b(?:\s*\([^)]*\))?\s*(?:\+\s*(\d+))?", skills, re.I)
    if not m:
        return None
    return int(m[1] or 0)


# Fully enclosed armour (DEATHWATCH core p. 260, Fire: "If the character is
# wearing fully enclosed armour (including Power Armour), he automatically
# passes the Willpower Test").
ENCLOSED = re.compile(r"\b(?:power|terminator|artificer)\s+armou?r\b|\bvoid\s*suit\b", re.I)


def talent_list(text):
    """The Talents line as names, each with its parenthesised choice kept
    ("Resistance (Fear)"); commas inside parentheses do not split."""
    # The OCR splits the fi and fl ligatures off ("Re\ufb02 exes").
    text = re.sub(r"\ufb02\s*", "fl", re.sub(r"\ufb01\s*", "fi", text or ""))
    # The next heading run into the line, letter-spaced or not ("Wall of
    # Steel. T r a i t s : Unnatural Agility (x2)").
    text = re.split(r"[.\s]\s*(?:T\s?r\s?a\s?i\s?t\s?s|G\s?e\s?a\s?r|S\s?k\s?i\s?l\s?l\s?s)\s*:", text)[0]
    # A missing comma after a closed choice ("...Workers) Nerves of Steel").
    text = re.sub(r"\)\s+(?=[A-Z])", "), ", re.sub(r"\s+", " ", text))
    out, depth, item = [], 0, ""
    for ch in text:
        # Commas inside parentheses, nested ones too ("Peer (Hivers, Planet
        # (Zweihan's World), Workers)"), do not split.
        if ch == "," and depth == 0:
            out.append(item)
            item = ""
            continue
        depth += {"(": 1, ")": -1}.get(ch, 0)
        depth = max(depth, 0)
        item += ch
    out.append(item)
    clean = []
    for item in out:
        item = re.sub(r"[\u2020*]+", "", item).strip().rstrip(".").strip()
        if item:
            clean.append(item)
    return clean


def parse(fields, full, *, black_crusade=False):
    """Every stat the card idiom reads, from the index fields plus full text."""
    stats = characteristics(fields)
    split = split_cells(fields)
    if split:
        # Every column from the first split cell on is shifted: unknown.
        first = CHARACTERISTICS.index(split[0])
        stats.update({k: None for k in CHARACTERISTICS[first:]})
    traits = field(full, "Traits") or fields.get("traits") or ""
    skills = field(full, "Skills") or fields.get("skills") or ""
    talents = field(full, "Talents") or fields.get("talents") or ""
    armour_text = field(full, r"Armour|Armor")
    if armour_text is None:
        armour_text = fields.get("armour")
    weapon_text = field(full, "Weapons?")
    if weapon_text is None:
        weapon_text = fields.get("weapons")
    move = movement(fields, full)
    parsed = dict(
        characteristics=stats,
        split_cells=split,
        wounds=wounds(fields, full),
        move=list(move) if move else None,
        unnatural={k: unnatural(traits, label) for k, label in
                   (("s", "Strength"), ("t", "Toughness"), ("ag", "Agility"),
                    ("per", "Perception"))},
        total_tb=total_tb(full, traits),
        armour=body_armour(armour_text),
        armour_locations=location_armour(armour_text),
        weapons=weapons(weapon_text),
        dodge=skill_bonus(skills, "Dodge"),
        parry=skill_bonus(skills, "Parry"),
        swift_attack=bool(re.search(r"\bSwift Attack\b", talents, re.I)),
        lightning_attack=bool(re.search(r"\bLightning Attack\b", talents, re.I)),
        natural_armour=bool(re.search(r"\bNatural Armou?r\b", traits, re.I)),
        enclosed_armour=bool(ENCLOSED.search((armour_text or "") + " " + (field(full, "Gear") or ""))),
        talents=talent_list(talents),
        # The Traits line, split as talents are ("Fear (2)", "Flyer (6)").
        traits=talent_list(traits),
    )
    if black_crusade:
        daemonic = re.search(r"\bDaemonic\s*\(\s*\+?\s*(\d+)\s*\)", traits, re.I)
        if daemonic and int(daemonic[1]) > 0:
            parsed["daemonic_rank"] = int(daemonic[1])
    return parsed
