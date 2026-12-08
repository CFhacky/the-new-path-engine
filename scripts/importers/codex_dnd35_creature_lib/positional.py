"""Restore the labels of a Monster Manual stat block whose label column OCR lost.

MM2 and MM3 print the stat block as a two-column table: labels on the left
("Hit Dice:", "Initiative:", ...) and values on the right. Many Codex rows
carry only the value column, one value after another in the printed order:

    3.0 (MM2):  size/type, Hit Dice, Initiative, Speed, AC, Attacks, Damage,
                Face/Reach, Special Attacks, Special Qualities, Saves, Abilities
    3.5 (MM3):  size/type, Hit Dice, Initiative, Speed, Armor Class,
                Base Attack/Grapple, Attack, Full Attack, Space/Reach,
                Special Attacks, Special Qualities, Saves, Abilities

Each value has a fixed shape (Hit Dice "4d8+8 (26 hp)", initiative "+2",
speed "... ft.", AC "16 (...), touch 13, flat-footed 13", base attack/grapple
"+4/+2", space/reach "5 ft./5 ft.", saves "Fort ... Ref ... Will ...",
abilities "Str ... Cha ..."), so the labels are restored by walking the values
in order and checking each shape; a value that does not have its shape stops
the walk and the block keeps its gap. The fields between space/reach and
saves (special attacks and qualities) cannot be told apart by shape and are
given to Special Qualities, which the card reads only for spell resistance,
energy resistance and DR and otherwise lists under omitted.

The attack fields are split by shape too: in a 3.0 block the Damage field is
the first line that opens with an attack name followed directly by dice
("Slam 2d6+7"); in a 3.5 block the Full Attack field starts where an attack
entry closes its damage parentheses and the next entry begins without a
connector ("and", "or", ",").
"""

import re

SIZE = r"(?:fine|diminutive|tiny|small|medium(?:-size)?|large|huge|gargantuan|colossal)"
HD = re.compile(r"^\d+d\d+[^()]*\(\d+\s*hp\)\s*$")
INIT = re.compile(r"^[+-]?\d+(?:\s*\([^)]*\))?\s*$")
AC_START = re.compile(r"^\d+\s*\(")
AC_END = re.compile(r"flat-?\s?footed\s+\d+")
BAB = re.compile(r"^[+-]\d+\s*/\s*(?:[+-]\d+|-)\s*$")
REACH = re.compile(r"^\d+\s*ft\.?(?:\s*by\s*\d+\s*ft\.?)?\s*/\s*\d+\s*(?:ft\.?|fr\.?)(?:\s*\(.*\))?\s*$")
SAVES = re.compile(r"^Fort\.?\s*[+-]?\d+")
ABIL = re.compile(r"^Str\s+(?:\d+|-|—)")
DAMAGE_LINE = re.compile(r"^[A-Z][A-Za-z' -]*?\s+\d+d\d+")


def _lines(text):
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


def relabel(text):
    """The block with its labels restored ("Hit Dice: ..."), or None."""
    lines = _lines(text)
    i = next((n for n, ln in enumerate(lines[:8]) if HD.match(ln)), None)
    if i is None or i < 1 or not re.match(SIZE, lines[i - 1] if not lines[i - 1].startswith("(")
                                           else lines[i - 2] if i >= 2 else "", re.I):
        return None
    head = lines[:i]
    out = {"Hit Dice": lines[i]}
    n = i + 1
    if n >= len(lines) or not INIT.match(lines[n]):
        return None
    out["Initiative"] = lines[n]
    n += 1
    speed = []
    while n < len(lines) and not AC_START.match(lines[n]) and len(speed) < 3:
        speed.append(lines[n])
        n += 1
    if not speed or not all("ft" in s or "squares" in s for s in speed[:1]):
        return None
    out["Speed"] = " ".join(speed)
    ac = []
    while n < len(lines) and len(ac) < 5:
        ac.append(lines[n])
        n += 1
        if AC_END.search(ac[-1]):
            break
    if not ac or not AC_END.search(ac[-1]):
        return None
    out["Armor Class"] = " ".join(ac)
    third = bool(n < len(lines) and BAB.match(lines[n]))
    if third:
        out["Base Attack/Grapple"] = lines[n]
        n += 1
    attack = []
    while n < len(lines) and not REACH.match(lines[n]) and len(attack) < 16:
        attack.append(lines[n])
        n += 1
    if n >= len(lines) or not attack:
        return None
    out["Face/Reach" if not third else "Space/Reach"] = lines[n]
    n += 1
    if third:
        split = _full_attack_start(" ".join(attack))
        if split is None:
            return None
        out["Attack"], out["Full Attack"] = split
    else:
        d = next((j for j, ln in enumerate(attack) if j and DAMAGE_LINE.match(ln)
                  and not re.search(r"[+-]\d+\s+(?:melee|ranged)", ln)), None)
        if d is None:
            return None
        out["Attacks"] = " ".join(attack[:d])
        out["Damage"] = " ".join(attack[d:])
    special = []
    while n < len(lines) and not SAVES.match(lines[n]) and len(special) < 10:
        special.append(lines[n])
        n += 1
    if n >= len(lines):
        return None
    out["Special Qualities"] = " ".join(special) or "-"
    out["Saves"] = lines[n]
    n += 1
    abil = []
    while n < len(lines) and len(abil) < 3:
        abil.append(lines[n])
        n += 1
        if re.search(r"\bCha\s*(?:\d+|-|—)", abil[-1]):
            break
    if not abil or not ABIL.match(abil[0]):
        return None
    out["Abilities"] = " ".join(abil)
    rest = "\n".join(lines[n:])
    body = "\n".join(f"{k}: {v}" for k, v in out.items())
    return "\n".join(head) + "\n" + body + "\n\n" + rest


def _full_attack_start(text):
    """(Attack, Full Attack) from the run of both 3.5 attack fields."""
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            if depth == 0:
                rest = text[i + 1:]
                if re.match(r"\s*(?:,|;|and\b|or\b|plus\b|$)", rest):
                    continue
                m = re.match(r"\s+(?=(?:\d+\s+)?[A-Za-z])", rest)
                if m:
                    return text[:i + 1].strip(), rest.strip()
    return None
