"""Deterministic parser for the GURPS 3e creature stat block.

GURPS Bestiary, Fantasy Bestiary, Space Bestiary and Dinosaurs (3e) print
every creature with the same block (B 3e p. 140; Bestiary 3e p. 4):

    ST: 18-24   Move/Dodge: 7/6   Size: 4-6
    DX: 14      PD/DR: 3/4        Weight: 700-1,500 lbs.
    IQ: 5       Damage: 1d+1 cut  Origin: R
    HT: 12/20-26 Reach: C         Habitats: FW, S

Space Bestiary and Dinosaurs print one stat per line and say Speed/Dodge.
HT "a/b" is HT a and b hit points; a bare HT is also the hit points. The
codex build's OCR mangles some labels and digits (IQ as 1Q, 1d as ld or Id,
the slash as l, I or J); the patterns below tolerate exactly those. A value
the OCR destroyed is reported missing, never guessed.

parse(full, fields) returns a dict of numbers and attack dice, plus the
fields it could not read. ``fields`` is the codex build's own pre-split
stat dict (row["f"]), used only where the text pattern finds nothing.

Forms the books print that the first passes do not read are tried only where
those passes find nothing, so a block that already reads is not read
differently: the Fantasy Bestiary's "Sp/Dodge:" label, a Damage cell that
ends its line (the Bestiary's dinosaur blocks print no Origin cell), a Speed
printed as a dash (the Space Bestiary's vacuum dwellers: "Speed/Dodge: -/0"),
flat damage ("Damage: 1 hit*", "2 hits", "1 cr") and damage by ST
("Thrust-1 imp").

parse(text, printed=True) reads a block transcribed by hand from the page
image (codex_gurps3e.HAND): the plausibility limits that guard against OCR
digit runs do not apply to it (the Space Bestiary prints DR 120 and DR 400).
"""

import re

SLASH = r"\s*[/lIJ1|]\s*"
NUM = r"\d[\d,]*"
RANGE = rf"{NUM}(?:\s*-\s*{NUM})?\+?"


def _first_int(text):
    """Low end of a printed value or range: '18-24' -> 18, '2,000' -> 2000."""
    if text is None:
        return None
    m = re.match(r"\s*(\d[\d,]*)", str(text))
    if not m:
        return None
    return int(m[1].replace(",", ""))


def _grab(pattern, text, group=1):
    m = re.search(pattern, text)
    return m[group] if m else None


# OCR digit repairs inside a damage expression only: l, I, i, ] and | read for 1
# before "d"; S read for 5 after a sign.
_ONE = re.compile(r"(?<![\w])[lIi\]|](?=\s*d)")
DAMAGE_TYPES = {
    "cut": "cut", "cur": "cut", "cot": "cut", "out": "cut", "cutting": "cut",
    "cr": "cr", "crf": "cr", "crushing": "cr",
    "imp": "imp", "impf": "imp", "impaling": "imp",
    "burn": "burn", "burning": "burn", "fire": "burn",
    "cor": "cor", "corrosive": "cor",
}
DICE = re.compile(
    r"(?<![\w.])(\d{0,2})\s*d\s*(?:([+-])\s*([0-9Sl]{1,2}))?\s*"
    r"(cutting|crushing|impaling|burning|corrosive|cut|cur|cot|crf|cr|impf|imp|burn|cor)?",
    re.I,
)


def damage_list(text):
    """[(dice, adds, type or None)] for a printed Damage value."""
    if not text:
        return []
    t = _ONE.sub("1", text)
    out = []
    for m in DICE.finditer(t):
        n = int(m[1]) if m[1] else 1
        if n < 1 or n > 99:
            continue
        adds = 0
        if m[2]:
            adds = int(m[3].replace("S", "5").replace("l", "1"))
            adds = -adds if m[2] == "-" else adds
        kind = DAMAGE_TYPES.get((m[4] or "").casefold())
        out.append((n, adds, kind))
    return out[:3]


# Flat damage, as the books print it: "1 hit*", "2 hits", "1 point per turn",
# "1 cr#". A rate longer than a turn ("1 hit per 4 seconds", "per minute") is
# not a strike and is left unread.
FLAT = re.compile(
    r"^\s*(\d{1,2})\s*(?:(?:hits?|points?|pts?)\b\.?(?!\s+per\s+(?:\d|second|minute|hour|day))"
    r"|(cutting|crushing|impaling|cut|cr|imp)\b)",
    re.I,
)
# Damage by ST: "Thrust-1 imp", "Swing+2 cr" (the Basic Set's damage table).
BASIC = re.compile(
    r"^\s*(thrust|swing|thr|sw)\s*(?:([+-])\s*(\d{1,2}))?\s*"
    r"(cutting|crushing|impaling|cut|cr|imp)?\b",
    re.I,
)


def flat_damage(text):
    """[(0, points, type or None)] for a flat Damage value; dice 0 marks it."""
    m = FLAT.match(text or "")
    if not m or int(m[1]) < 1:
        return []
    return [(0, int(m[1]), DAMAGE_TYPES.get((m[2] or "").casefold()))]


def basic_damage(text):
    """(mode, adds, type or None) for a Damage value given by ST, or None."""
    m = BASIC.match(text or "")
    if not m:
        return None
    adds = int(m[3]) if m[3] else 0
    return (m[1][:2].casefold().replace("th", "thr"), -adds if m[2] == "-" else adds,
            DAMAGE_TYPES.get((m[4] or "").casefold()))


# Damage the prose states when the block prints "*" or "see text":
# "bites for 2d+1 cutting", "does 1 die impaling damage", "2d crushing".
TEXT_DAMAGE = re.compile(
    r"(\d{1,2})\s*(?:d|dice|die)\s*(?:([+-])\s*(\d{1,2}))?\s+"
    r"(cutting|crushing|impaling|burning)\b",
    re.I,
)


def text_damage(full):
    out = []
    for m in TEXT_DAMAGE.finditer(full):
        adds = int(m[3]) if m[3] else 0
        adds = -adds if m[2] == "-" else adds
        out.append((int(m[1]), adds, DAMAGE_TYPES[m[4].casefold()]))
    return out[:3]


VALUE = r"\s*([0-9][0-9 ,\-/lIJ|#+]*)"
SEPARATORS = "/lIJ|#"


def _value(label, text):
    m = re.search(label + VALUE, text)
    return m[1].strip().rstrip("-#+ ").strip() if m else None


def _low(text):
    """Low end of '20-26' or '2,000'; None when it is not a number or range."""
    t = text.strip().rstrip("+")
    if not re.fullmatch(r"\d[\d,]*(?:\s*-\s*\d[\d,]*)?", t):
        return None
    return _first_int(t)


def pair(raw, left_max, right_max):
    """Read 'a/b'. The Space Bestiary OCR often turns the slash into 1 and
    drops spaces ('PD/DR: 312' is 3/2, 'HT: 13150-60' is 13/50-60). Without
    a separator every split at a 1 is tried; exactly one plausible split is
    accepted, and two or more are left unread."""
    if not raw:
        return None
    raw = raw.strip()
    for sep in SEPARATORS:
        if sep in raw:
            a, _, b = raw.partition(sep)
            a, b = _low(a.replace(" ", "")), _low(b.replace(" ", ""))
            if a is not None and b is not None and a <= left_max and b <= right_max:
                return a, b
            break
    digits = raw.replace(" ", "")
    found = []
    for k in range(1, len(digits) - 1):
        if digits[k] != "1":
            continue
        a, b = _low(digits[:k]), _low(digits[k + 1:])
        if a is not None and b is not None and a <= left_max and b <= right_max:
            found.append((a, b))
    return found[0] if len(found) == 1 else None


def _ht(raw):
    """(HT, hit points or None) from 'HT: 12', 'HT: 12/20-26' or OCR '1216'."""
    if not raw:
        return None, None
    single = _low(raw.replace(" ", ""))
    if single is not None and single <= 30 and not any(s in raw for s in SEPARATORS):
        return single, None
    got = pair(raw, 30, 100000)
    return got if got else (None, None)


# Label and digit misreads the second pass undoes ("Speedlhdge", "PD/DR;",
# "PDYDR", "I/1", "[5", "{1-15"): label shapes, and 1 read as I, l, t, |, [ or
# { directly beside a digit or slash inside a stat value.
_LABEL_FIXES = (
    (re.compile(r"\b(Move|Speed)\s*[/lI1J|]?\s*[hD]\w{0,2}dge\b"), r"\1/Dodge"),
    (re.compile(r"\bPD\s*[/YV]?\s*DR\s*[;:]+"), "PD/DR:"),
    (re.compile(r"\b(ST|DX|IQ|HT)\s*;"), r"\1:"),
)
_STAT_VALUE = re.compile(r"(\b(?:ST|DX|IQ|HT|PD/DR|Move/Dodge|Speed/Dodge):\s*)([^\n]{0,14}?)"
                         r"(?=\s+[A-Z][a-z]|\s*$)", re.M)


def _ones(value):
    return re.sub(r"[Il|t\[{](?=[\d/ -])|(?<=[\d/-])\s?[Il|t\[{]", lambda m: m[0].replace(
        m[0].strip(), "1"), value)


def _repaired(text):
    for pattern, repl in _LABEL_FIXES:
        text = pattern.sub(repl, text)
    return _STAT_VALUE.sub(lambda m: m[1] + _ones(m[2]), text)


def parse(full, fields=None, printed=False):
    """The block's numbers; a block with unreadable values is read once more
    with the label and digit misreads of _repaired undone, and that reading
    is kept when it reads more values. ``printed`` marks a block transcribed
    by hand from the page: it is read once, as written, without the OCR
    plausibility limits."""
    first = _parse(full, fields, printed)
    if not first["missing"] or printed:
        return first
    second = _parse(_repaired(full[:1800]) + full[1800:], fields)
    return second if len(second["missing"]) < len(first["missing"]) else first


DASH = "\u2014\u2013-"


def _parse(full, fields=None, printed=False):
    fields = fields or {}
    head = full[:1800]
    out, missing = {}, []
    dr_max = 100000 if printed else 100

    st = _grab(rf"\bST:?\s*({RANGE})", head)
    out["st"] = _first_int(st) if st else _first_int(fields.get("ST"))
    out["dx"] = _first_int(_grab(r"\bDX:?\s*(\d+)", head)) or _first_int(fields.get("DX"))
    out["iq"] = _first_int(_grab(r"\b[I1l]Q:?\s*(\d+)", head)) or _first_int(fields.get("IQ"))
    ht = _value(r"(?<![A-Za-z])[HB][TIY?][:;]?", head)
    if ht is None and fields.get("HT"):
        ht = str(fields["HT"])
    out["ht"], hits = _ht(ht)
    if hits is None:
        hits = _first_int(_grab(rf"b(?:HP|Hits):?\s*({RANGE})", head)) or _first_int(fields.get("HP"))
    out["hp"] = hits if hits is not None else out["ht"]
    out["hp_from"] = "printed hit points" if hits is not None else "HT (3e: hit points equal HT)"

    md = pair(_value(r"(?:M[aov]{0,2}v?e?|Speed)\s*[/lIJ1|]?\s*D\w*[:?]?", head), 99, 15)
    if md is None:
        # The Fantasy Bestiary's "Sp/Dodge:" (Arctic Mole).
        md = pair(_value(r"\bSp\s*/\s*Dodge:?", head), 99, 15)
    if md is None:
        # A Speed printed as a dash (Space Bestiary, vacuum dwellers): no Move.
        dodge = _grab(rf"\bSpeed\s*/\s*Dodge:?\s*[{DASH}]\s*/\s*(\d{{1,2}})(?!\d)", head)
        if dodge is not None and int(dodge) <= 15:
            md = (None, int(dodge))
    if md is None and fields.get("Dodge"):
        md = (_first_int(fields.get("Move") or fields.get("Speed")), _first_int(fields["Dodge"]))
    out["move"], out["dodge"] = md or (None, None)
    pd = pair(_value(r"PD\s*[/lIJ1|V]{0,2}\s*DR:?", head), 10, dr_max)
    if pd is None and fields.get("PD") and fields.get("DR"):
        pd = (_first_int(fields["PD"]), _first_int(fields["DR"]))
    out["pd"], out["dr"] = pd or (None, None)

    dmg_text = _grab(r"D[ae]m?\w{0,2}ge[:?]?\s*([^\n]*?)(?:\s+(?:Origin|Reach|Habitats?|Weight|Wt)\b|$)", head,
                     ) or ""
    dmg_text = dmg_text.split("Origin")[0]
    attacks = damage_list(dmg_text)
    out["damage_from"] = "stat block"
    if not attacks and fields.get("Damage"):
        attacks = damage_list(fields["Damage"])
    # The cell as far as the end of its own line, where the passes above read
    # nothing: a cell with no Origin, Reach or Weight after it, flat damage,
    # damage by ST.
    cell = _grab(r"D[ae]m?\w{0,2}ge[:?]?[ \t]*([^\n]*)", head) or ""
    cell = re.split(r"\s+(?:Origin|Reach|Habitats?|Weight|Wt)\b", cell)[0]
    if not attacks:
        attacks = damage_list(cell) or flat_damage(cell)
    basic = None if attacks else basic_damage(cell)
    if not attacks and not basic:
        attacks = text_damage(full)
        out["damage_from"] = "description"
    out["attacks"] = [dict(dice=n, adds=a, type=k) for n, a, k in attacks]
    if basic:
        out["basic"] = dict(zip(("mode", "adds", "type"), basic))
    reach = _grab(r"Reach:?\s*([CR0-9][CR0-9 ,\-]*)", head) or fields.get("Reach") or ""
    out["reach"] = " ".join(str(reach).split())
    for k in ("st", "dx", "ht", "hp", "dodge", "pd", "dr"):
        if out.get(k) is None:
            missing.append(k)
    if not out["attacks"] and not basic:
        missing.append("damage")
    out["missing"] = missing
    return out
