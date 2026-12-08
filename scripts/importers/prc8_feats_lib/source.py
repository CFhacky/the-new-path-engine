"""Readers for the vendored PRC8 feat sources (vendor/prc8).

Everything here is a deterministic parse of files pinned in
vendor/prc8/UPSTREAM.json: the 2DA tables (feat.2da, skills.2da,
classes.2da, the class feat tables), the custom TLK exported as XML, and the
NWScript (.nss) feat scripts. No prose is read for rules; the TLK only names
rows.
"""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
VENDOR = ROOT / "vendor" / "prc8"
TRUNK = VENDOR / "nwn" / "nwnprc" / "trunk"
TRUNK_REL = "nwn/nwnprc/trunk/"
# NWN custom TLK strrefs carry this flag; the XML ids are the low bits.
CUSTOM_TLK = 0x01000000


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


def commit():
    return upstream()["commit"]


@lru_cache(maxsize=None)
def read_bytes(rel):
    """A vendored file's bytes, verified against the pinned SHA-256."""
    pinned = upstream()["files"].get(TRUNK_REL + rel)
    data = (TRUNK / rel).read_bytes()
    if pinned is not None and hashlib.sha256(data).hexdigest() != pinned:
        raise ValueError("vendored PRC8 file changed: " + rel)
    return data


def digest(rel):
    return hashlib.sha256(read_bytes(rel)).hexdigest()


def pinned(rel):
    return (TRUNK_REL + rel) in upstream()["files"]


# --------------------------------------------------------------------------
# 2DA
# --------------------------------------------------------------------------

_CELL = re.compile(r'"([^"]*)"|(\S+)')


def _cells(line):
    return [a if a or b == "" else b for a, b in _CELL.findall(line)]


@lru_cache(maxsize=None)
def table(name):
    """Rows of a 2DA file as {column: value or None}, keyed by row index."""
    text = read_bytes("2das/" + name + ".2da").decode("latin-1")
    lines = [l for l in text.splitlines()]
    body = [l for l in lines[1:] if l.strip()]
    header = _cells(body[0])
    rows = {}
    for line in body[1:]:
        cells = _cells(line)
        if not cells or not cells[0].isdigit():
            continue
        values = cells[1:] + [None] * (len(header) - len(cells) + 1)
        row = {h: (None if v in (None, "****") else v) for h, v in zip(header, values)}
        rows[int(cells[0])] = row
    return rows


def has_table(name):
    return (TRUNK / "2das" / (name + ".2da")).exists()


def number(value):
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        try:
            return int(value, 16) if value.lower().startswith("0x") else None
        except ValueError:
            return None


# --------------------------------------------------------------------------
# TLK
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def tlk():
    root = ET.fromstring(read_bytes("tlk/prc8_consortium.tlk.xml"))
    return {int(e.get("id")): (e.text or "") for e in root.iter("entry")}


def tlk_name(strref):
    """The custom TLK string for a strref, or None for a base-game strref
    (dialog.tlk is not vendored)."""
    ref = number(strref)
    if ref is None or ref < CUSTOM_TLK:
        return None
    text = tlk().get(ref - CUSTOM_TLK)
    return text.strip() if text and text.strip() else None


# --------------------------------------------------------------------------
# NWScript
# --------------------------------------------------------------------------


@lru_cache(maxsize=None)
def script(rel):
    return read_bytes(rel).decode("latin-1")


@lru_cache(maxsize=None)
def constants():
    """int constants defined in the vendored include/ and scripts/ headers:
    ``const int NAME = value;``. Later definitions do not override earlier."""
    out = {}
    pattern = re.compile(r"\bconst\s+int\s+(\w+)\s*=\s*(-?(?:0x[0-9A-Fa-f]+|\d+))\s*;")
    for folder in ("include", "scripts"):
        for path in sorted((TRUNK / folder).glob("*.nss")):
            rel = folder + "/" + path.name
            if not pinned(rel):
                continue
            for name, value in pattern.findall(script(rel)):
                out.setdefault(name, int(value, 0))
    return out
