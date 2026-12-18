"""Split a side-by-side Monster Manual stat block into one block per column.

MM1-MM3, the Fiend Folio and the ELH print two or three related creatures in
parallel columns under one set of labels ("Hit Dice:" then each column's
value). OCR reads the columns row by row, so each label is followed by one
value per column, and a long value's continuation lines are interleaved
("16 (-2 size, ...)," / "18 (-2 size, ...), touch 11, flat-footed 15" /
"touch 9, flat-footed 15").

A field is split only when its pattern finds exactly one value per column
(Hit Dice, initiative, base attack/grapple, saves, ability scores, space and
reach) or when it has exactly one line per column (attacks, damage, speed,
special attacks and qualities). Armor class is split by its totals; the
touch and flat-footed values are assigned to the column whose components
(size, Dex, deflection and the rest) produce them, so interleaved lines
cannot swap them. A field that does not split cleanly makes the block
unusable for that column (the caller keeps the "side-by-side" gap).

Which column is the row's creature: OCR reads the column headings left to
right, so a Codex row whose block opens with its own name and then one
size-and-type line per column is named for the last heading (MM2 "Legendary
Eagle | Legendary Ape" is the row "Legendary Ape"); that row takes the last
column. A row named by anything else (a subtype list such as
"(Earth, Extraplanar)") does not say which column it is and keeps its gap.
"""

import re

from .statblock import Unsupported, _flat

LABELS = (
    "Hit Dice", "Initiative", "Speed", "Armor Class", "AC", "Base Attack/Grapple",
    "Base Attack", "Attack", "Attacks", "Full Attack", "Damage", "Space/Reach",
    "Face/Reach", "Special Attacks", "Special Qualities", "Saves", "Abilities", "Skills",
    "Feats", "Epic Feats", "Environment", "Climate/Terrain", "Organization",
    "Challenge Rating", "Treasure", "Alignment", "Advancement", "Level Adjustment",
)
HD = re.compile(r"\d+d\d+(?:\s*[+-]\s*\d+)?(?:\s+plus\s+\d+d\d+(?:\s*[+-]\s*\d+)?)*\s*\(\d+\s*hp\)")
SAVES = re.compile(r"Fort\.?\s*[+-]\d+,?\s*Ref\.?\s*[+-]\d+,?\s*Will\.?\s*[+-]\d+")
REACH = re.compile(r"\d+\s*ft\.?(?:\s*by\s*\d+\s*ft\.?)?\s*/\s*\d+\s*ft\.?(?:\s*\([^)]*\))?")
AC_TOTAL = re.compile(r"(?<![\d/+-])(\d+)\s*\(([^)]*)\)")
TOUCH = re.compile(r"touch\s+(\d+),?\s*flat-?\s?footed\s+(\d+)")
NONTOUCH = ("armor", "natural", "shield", "chain", "mail", "plate", "leather", "breastplate",
            "hide", "studded", "scale", "banded", "splint", "padded", "buckler", "mithral",
            "bracers", "chainmail", "shirt")


def _sections(text):
    """[(label, [value lines])] for the stat block, in order."""
    alt = "|".join(sorted((re.escape(x) for x in LABELS), key=len, reverse=True))
    pattern = re.compile(rf"(?m)^[ \t]*({alt}):?[ \t]*(.*)$")
    hits = list(pattern.finditer(text))
    out = []
    for k, m in enumerate(hits):
        end = hits[k + 1].start() if k + 1 < len(hits) else len(text)
        body = text[m.end():end]
        lines = [m.group(2).strip()] if m.group(2).strip() else []
        lines += [ln.strip() for ln in body.split("\n") if ln.strip()]
        out.append((m.group(1), lines, m.start(), end))
    return out


def width(text):
    """The number of side-by-side columns (1 when the block is not split)."""
    for label, lines, _, _ in _sections(text):
        if label == "Hit Dice":
            return max(1, len(HD.findall(_flat(" ".join(lines)))))
    return 1


def _by_pattern(lines, pattern, k):
    found = pattern.findall(_flat(" ".join(lines)))
    if len(found) == k:
        return found
    if len(found) == 1:
        return found * k
    return None


def _by_line(lines, k):
    if len(lines) == k:
        return lines
    if len(lines) == 1:
        return lines * k
    if lines and len(lines) % k == 0:
        return [" ".join(lines[j::k]) for j in range(k)]
    return None


def touch_of(comps):
    """Touch AC from a printed component list: 10 plus every component that is
    not armor, shield or natural armor; None when a component has no sign."""
    total = 10
    for c in comps.split(","):
        m = re.match(r"\s*([+-]\d+)\s+(.*)", c.strip())
        if not m:
            return None
        if any(w in m[2].lower() for w in NONTOUCH):
            continue
        total += int(m[1])
    return total


def _armor(lines, k):
    flat = _flat(" ".join(lines))
    totals = AC_TOTAL.findall(flat)
    touches = TOUCH.findall(flat)
    if len(totals) != k or len(touches) != k:
        return None
    out, free = [], list(touches)
    for total, comps in totals:
        want = touch_of(comps)
        pick = next((t for t in free if want is not None and int(t[0]) == want), None)
        if pick is None:
            if len(set(free)) != 1:
                return None
            pick = free[0]
        free.remove(pick)
        out.append(f"{total} ({comps}), touch {pick[0]}, flat-footed {pick[1]}")
    return out


def _abilities(lines, k):
    flat = _flat(" ".join(lines))
    cols = [[] for _ in range(k)]
    for score in ("Str", "Dex", "Con", "Int", "Wis", "Cha"):
        vals = re.findall(rf"\b{score}\s+(\d+|-|—)", flat)
        if len(vals) != k:
            return None
        for j, v in enumerate(vals):
            cols[j].append(f"{score} {v}")
    return [", ".join(c) for c in cols]


SPLIT = {
    "Hit Dice": lambda ls, k: _by_pattern(ls, HD, k),
    "Initiative": lambda ls, k: _by_pattern(ls, re.compile(r"(?<![\d/])[+-]\d+"), k),
    "Base Attack/Grapple": lambda ls, k: _by_pattern(ls, re.compile(r"[+-]\d+\s*/\s*(?:[+-]\d+|—|-)"), k),
    "Base Attack": lambda ls, k: _by_pattern(ls, re.compile(r"[+-]\d+"), k),
    "Armor Class": _armor,
    "AC": _armor,
    "Saves": lambda ls, k: _by_pattern(ls, SAVES, k),
    "Abilities": _abilities,
    "Space/Reach": lambda ls, k: _by_pattern(ls, REACH, k),
    "Face/Reach": lambda ls, k: _by_pattern(ls, REACH, k),
}
SIZE_WORDS = r"(?:fine|diminutive|tiny|small|medium(?:-size)?|large|huge|gargantuan|colossal)"
NEEDED = ("Hit Dice", "Initiative", "Speed", "Saves", "Abilities")
BY_LINE = ("Speed", "Attack", "Attacks", "Full Attack", "Damage", "Special Attacks",
           "Special Qualities")


def split(text):
    """[column text] (each a one-column block in the "Label: value" form), or
    None when the block is not side by side. Raises Unsupported when it is but
    a needed field does not split."""
    k = width(text)
    if k < 2:
        return None
    sections = _sections(text)
    cols = [[] for _ in range(k)]
    seen = set()
    for label, lines, _, _ in sections:
        if label in seen:
            continue
        seen.add(label)
        if label in SPLIT:
            vals = SPLIT[label](lines, k)
        elif label in BY_LINE:
            vals = _by_line(lines, k)
        else:
            continue
        if vals is None:
            if label in NEEDED or label in ("Armor Class", "AC", "Full Attack", "Attack",
                                            "Attacks"):
                raise Unsupported("source: side-by-side variant columns",
                                  f"{label} does not split into {k} columns")
            if label == "Special Qualities" and re.search(
                    r"\b(SR|spell resistance|resistance|immunity|DR|damage reduction)\b",
                    " ".join(lines), re.I):
                raise Unsupported("source: side-by-side variant columns",
                                  "special qualities with defences do not split")
            continue
        for j in range(k):
            cols[j].append(f"{label}: {vals[j]}")
    # The prose after the block (breath weapons and the like) applies to all.
    tail = text[sections[-1][3]:] if sections else ""
    head = text[:sections[0][2]] if sections else ""
    return [head.rstrip() + "\n" + "\n".join(c) + "\n\n" + tail.lstrip("\n") for c in cols], head


def choose(text, name):
    """(column text, note or None) for the row's creature, or None when not split."""
    out = split(text)
    if out is None:
        return None
    cols, head = out
    k = len(cols)
    headers = [ln.strip() for ln in head.split("\n") if ln.strip()][1:]
    # OCR reads the header row left to right, so the Codex row is named for
    # the last column's heading ("Legendary Eagle  Legendary Ape" -> a row
    # "Legendary Ape" whose block opens with both columns).
    sizes = re.compile(r"^(?:fine|diminutive|tiny|small|medium|large|huge|gargantuan|colossal)",
                       re.I)
    lines = [ln.strip() for ln in head.split("\n") if ln.strip()]
    if (lines and not lines[0].startswith("(") and _key(lines[0]) == _key(name)
            and headers and (all(sizes.match(h) for h in headers[:k]) and len(headers) >= k
                             or len(re.findall(SIZE_WORDS, headers[0], re.I)) == k)):
        return cols[-1], f"side-by-side block: column {k} of {k} (the row's heading)"
    raise Unsupported("source: side-by-side variant columns",
                      "the row's heading does not identify a column")


def _key(text):
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()
