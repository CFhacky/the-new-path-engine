"""Reading the vendored GCS Master Library (vendor/gcs-library/).

Every file is checked against the SHA-256 that vendor/gcs-library/UPSTREAM.json
pins before it is parsed, so a converted rule always names the exact bytes it
came from. Nothing here interprets prose: only the structured JSON fields of
the GCS data format are read.
"""

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VENDOR = ROOT / "vendor" / "gcs-library"
SOURCE = "vendor/gcs-library/"
KINDS = ("adq", "skl", "spl", "eqp", "gcs", "gct")


class Unsupported(ValueError):
    """A GCS record that does not compile. ``tag`` is the countable reason."""

    def __init__(self, tag, detail=None):
        super().__init__(tag if detail is None else f"{tag}: {detail}")
        self.tag = tag
        self.detail = detail


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


def commit():
    return upstream()["commit"]


@lru_cache(maxsize=None)
def load(rel):
    """Parse one library file (path relative to vendor/gcs-library/) after
    checking its pinned digest."""
    raw = (VENDOR / rel).read_bytes()
    pinned = upstream()["files"].get(rel)
    if pinned is None:
        raise ValueError("unpinned GCS file " + rel)
    actual = hashlib.sha256(raw).hexdigest()
    if actual != pinned:
        raise ValueError(f"GCS file {rel} differs from its pinned digest")
    return json.loads(raw.decode("utf8"))


def files(kind):
    """Pinned library paths of one file kind, in sorted order."""
    return sorted(p for p in upstream()["files"] if p.endswith("." + kind))


def walk(rows):
    for row in rows or []:
        yield row
        yield from walk(row.get("children"))


def row_name(row):
    return row.get("name") or row.get("description") or ""


def digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# Preference among same-named records: the core books first, then the rest of
# the library in path order. Earlier entries win.
PREFERENCE = (
    "Library/Basic Set/",
    "Library/Dungeon Fantasy RPG/",
    "Library/Dungeon Fantasy/",
    "Library/Magic/",
    "Library/Martial Arts/",
    "Library/Low Tech/",
    "Library/Ultra Tech/",
    "Library/Powers/",
)


def rank(path):
    for i, prefix in enumerate(PREFERENCE):
        if path.startswith(prefix):
            return (i, path)
    return (len(PREFERENCE), path)


@lru_cache(maxsize=None)
def records(kind):
    """[(path, row)] for every leaf record of a list file kind (adq, skl, spl,
    eqp), in preference order. Containers are skipped."""
    out = []
    for path in sorted(files(kind), key=rank):
        for row in walk(load(path).get("rows")):
            if row.get("type", "").endswith("_container") or not row_name(row):
                continue
            out.append((path, row))
    return tuple(out)


@lru_cache(maxsize=None)
def sheets():
    """[(path, sheet)] for every character sheet (.gcs) in preference order."""
    return tuple((p, load(p)) for p in sorted(files("gcs"), key=rank))


# ---------------------------------------------------------------------------
# Names. A GCS name may carry a parenthesised specialty or an @placeholder@,
# and the Codex keeps "/TL" suffixes and typographic apostrophes that GCS does
# not. These are spelling rules, applied the same way to both sides.
# ---------------------------------------------------------------------------

APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "�": "'", "–": "-",
                             "—": "-"})


def key(name):
    text = " ".join(str(name).translate(APOSTROPHES).casefold().split())
    return re.sub(r"/tl\b", "", text).strip()


def base(name):
    """The name without a parenthesised specialty or @placeholder@."""
    text = re.sub(r"\s*\([^)]*\)", "", key(name))
    text = re.sub(r"@[^@]*@", "", text)
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Basic damage by ST (Basic Set p. B16). This is the arithmetic GCS itself uses
# to compute thrust and swing (it interpolates between the printed rows above
# ST 40). Tests cross-check it against every thrust and swing value GCS stored
# in the vendored sheets.
# ---------------------------------------------------------------------------


def basic_damage(st, mode):
    """(dice, adds) for thrust ("thr") or swing ("sw") at a striking ST."""
    if type(st) is not int or st < 1:
        raise ValueError("ST must be a positive integer")
    if mode == "thr":
        if st < 19:
            return 1, (st - 1) // 2 - 6
        value = st - 11
        if st > 50:
            value -= 1
            if st > 79:
                value -= 1 + (st - 80) // 5
        return value // 8 + 1, (value % 8) // 2 - 1
    if mode != "sw":
        raise ValueError("mode is thr or sw")
    if st < 10:
        return 1, (st - 1) // 2 - 5
    if st < 28:
        value = st - 9
        return value // 4 + 1, value % 4 - 1
    value = st
    if st > 40:
        value -= (st - 40) // 5
    if st > 59:
        value += 1
    value += 9
    return value // 8 + 1, (value % 8) // 2 - 1


def dice_text(n, adds):
    """GURPS "2d+1" as engine dice text and a flat bonus: ("2d6", 1)."""
    return f"{n}d6", adds


DAMAGE = re.compile(r"^(\d+)d(?:6)?([+-]\d+)?$")
ADDS = re.compile(r"^([+-]?\d+)$")


def parse_dice(text):
    """'2d+1' -> (2, 1); '1d-2' -> (1, -2); '3' -> (0, 3)."""
    text = (text or "").replace(" ", "")
    m = DAMAGE.match(text)
    if m:
        return int(m[1]), int(m[2] or 0)
    m = ADDS.match(text)
    if m:
        return 0, int(m[1])
    raise Unsupported("damage formula " + (text or "(empty)"))
