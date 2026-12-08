"""Undo the scanner's sign misreads in a 3.0/3.5 stat block, only where checkable.

The MM2, MM3 and ELH scans read a printed "+" as "4" (or, before a size
modifier, "-" as "7"): "25 (41 size, 43 Dex, +11 natural)" is "25 (+1 size,
+3 Dex, +11 natural)", "Razor saw 413 melee" is "+13 melee", "Razor saw
1d1244" is "1d12+4", "Fort 44" is "Fort +4", "+3/4+5" is "+3/+5". A reading
is changed only when the printed text cannot be right as it stands and
exactly one sign reading makes it right:

* AC components: the reading whose components sum to the printed total
  (10 + components = AC); no other reading is accepted;
* an attack bonus with no sign before "melee"/"ranged" ("413 melee"): the
  digits after the leading "4"; the card's attack-bonus ceiling (base attack
  plus best modifier plus 15) still applies afterwards;
* damage dice whose die size is not a real die ("1d1244"): the longest real
  die (d2..d20, d100) the digits start with, then "4" read as "+";
* a save with no sign: a leading "4" before more digits is "+" when the
  printed number is above the plausibility ceiling the card applies to saves;
  any other unsigned save is read as positive (a lost "+");
* base attack/grapple with a stray "4" before a sign ("4+18/+37").

Every change is listed on the card under omitted, with the printed text.
Checked against the clean MM2 scan (Monster Manual II.md, the labelled
Wizards OCR) by tests/test_source_repair.py: Platinum Horror reads +1 size,
+3 Dex, +13 melee, 1d12+4 and Fort +4, Ref +7, Will +9 there.
"""

from itertools import product
import re

DIE = ("100", "20", "12", "10", "8", "6", "4", "3", "2")


def ac_components(total, comps, fixes):
    """True when the components (strings like "41 size") sum to the total,
    after the one sign reading that makes them, recorded in fixes."""
    options = []
    for c in comps:
        m = re.match(r"^([+-]?)(\d+)\b(.*)$", c.strip())
        if not m:
            return False
        sign, digits, rest = m.groups()
        alts = []
        if sign:
            alts.append(int(sign + digits))
        else:
            alts.append(int(digits))
        if len(digits) >= 2 and digits[0] in "47":
            alts.append((1 if digits[0] == "4" else -1) * int(digits[1:]))
        options.append([(a, c.strip(), rest) for a in dict.fromkeys(alts)])
    good = [combo for combo in product(*options) if 10 + sum(a for a, _, _ in combo) == total]
    if len(good) != 1:
        return False
    for (value, printed, rest) in good[0]:
        if not re.match(rf"^[+-]?{abs(value)}\b", printed) or (
                printed[0] not in "+-" and value < 0):
            fixes.append(f"AC component {printed!r} read as {value:+d}{rest}")
    return True


def attack_bonuses(text, fixes):
    """Unsigned bonuses before melee/ranged get their sign back."""
    def fix(m):
        digits = m[2]
        value = digits[1:] if len(digits) >= 2 and digits[0] == "4" else digits
        if len(digits) >= 3 or (len(digits) == 2 and digits[0] == "4"):
            fixes.append(f"attack bonus {digits!r} read as +{value}")
            return m[1] + "+" + value + m[3]
        fixes.append(f"attack bonus {digits!r} read as +{digits}")
        return m[1] + "+" + digits + m[3]
    return re.sub(r"((?:^|[\s(,])[A-Za-z][A-Za-z ']*?\s)(\d{1,3})(\s+(?:melee|ranged))", fix,
                  text)


def damage_dice(text, fixes):
    def fix(m):
        n, rest = m[1], m[2]
        for die in DIE:
            if rest.startswith(die):
                tail = rest[len(die):]
                if not tail:
                    return m[0]
                if tail[0] == "4" and len(tail) >= 2:
                    fixes.append(f"damage {m[0]!r} read as {n}d{die}+{tail[1:]}")
                    return f"{n}d{die}+{tail[1:]}"
                return m[0]
        return m[0]
    text = re.sub(r"(?<![\d])[il{](?=d\d)", "1", text)
    return re.sub(r"(?<!\d)(\d{1,2})d(\d{3,6})(?!\d)", fix, text)


def saves(text, ceiling, fixes):
    def fix(m):
        digits = m[2]
        if len(digits) >= 2 and digits[0] == "4" and int(digits) > ceiling:
            fixes.append(f"save {m[1]} {digits!r} read as +{digits[1:]}")
            return f"{m[1]} +{digits[1:]}"
        fixes.append(f"save {m[1]} {digits!r} read as +{digits}")
        return f"{m[1]} +{digits}"
    return re.sub(r"\b(Fort|Ref|Will)\.?\s*(\d+)\b", fix, text)


def base_attack(text, fixes):
    new = re.sub(r"(?<![\d])4(?=[+-]\d)", "", text)
    if new != text:
        fixes.append(f"base attack/grapple {text.strip()!r} read as {new.strip()!r}")
    return new


def initiative(text, abilities, fixes):
    """'42' or '*6' as +2 / +6, only when that is Dex mod (+4 or +8 for the
    Improved and Superior Initiative feats)."""
    m = re.match(r"^\s*(?:4|\*)(\d+)\b", text)
    dex = re.search(r"\bDex\s+(\d+)", abilities or "")
    if not m or not dex or re.match(r"^\s*[+-]", text):
        return text
    value = int(m[1])
    if value - (int(dex[1]) - 10) // 2 not in (0, 4, 8):
        return text
    fixes.append(f"initiative {text.split()[0]!r} read as +{value}")
    return "+" + m[1] + text[m.end():]
