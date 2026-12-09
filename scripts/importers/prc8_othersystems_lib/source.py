"""Read the vendored PRC8 tree: 2DA tables, the TLK name table and NSS files.

Everything here is a plain reader. Nothing is interpreted beyond splitting
columns, and every file read is checked against the digest pinned in
vendor/prc8/UPSTREAM.json.
"""

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[3]
VENDOR = ROOT / "vendor" / "prc8"
TRUNK_REL = "nwn/nwnprc/trunk"
TRUNK = VENDOR / TRUNK_REL
TLK_BASE = 16777216  # NWN custom-TLK strref offset


class SourceError(ValueError):
    pass


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


def commit():
    return upstream()["commit"]


@lru_cache(maxsize=None)
def read_bytes(rel):
    """Bytes of vendor/prc8/<rel>, refused if they differ from the pin."""
    data = (VENDOR / rel).read_bytes()
    pinned = upstream()["files"].get(rel)
    if pinned is None:
        raise SourceError("unpinned vendored file " + rel)
    if hashlib.sha256(data).hexdigest() != pinned:
        raise SourceError("vendored file changed " + rel)
    return data


def read_text(rel):
    return read_bytes(rel).decode("latin-1")


def digest(rel):
    return upstream()["files"][rel]


_TOKEN = re.compile(r'"[^"]*"|\S+')


@lru_cache(maxsize=None)
def twoda(name):
    """Rows of 2das/<name>.2da as {row index: {column: value or None}}."""
    rel = _twoda_files().get(f"{TRUNK_REL}/2das/{name}.2da".casefold())
    if rel is None:
        raise SourceError("no vendored 2da " + name)
    lines = read_text(rel).splitlines()
    header = None
    rows = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        tokens = [t.strip('"') for t in _TOKEN.findall(line)]
        if header is None:
            if tokens and tokens[0].startswith("DEFAULT"):
                continue
            header = tokens
            continue
        index, values = tokens[0], tokens[1:]
        if not index.isdigit():
            continue
        values += ["****"] * (len(header) - len(values))
        rows[int(index)] = {
            col: (None if v == "****" else v) for col, v in zip(header, values)
        }
    return rows


@lru_cache(maxsize=1)
def _twoda_files():
    return {rel.casefold(): rel for rel in upstream()["files"] if rel.casefold().endswith(".2da")}


@lru_cache(maxsize=1)
def tlk():
    rel = f"{TRUNK_REL}/tlk/prc8_consortium.tlk.xml"
    root = ElementTree.fromstring(read_bytes(rel))
    return {int(e.get("id")): (e.text or "") for e in root.iter("entry")}


def strref(value):
    """The English text of a custom-TLK strref column value, or None."""
    if value is None or not str(value).isdigit():
        return None
    n = int(value)
    if n >= TLK_BASE:
        n -= TLK_BASE
    return tlk().get(n)


def spell_row(spell_id):
    if spell_id is None:
        return None
    return twoda("spells").get(int(spell_id))


@lru_cache(maxsize=1)
def script_index():
    """Script resref -> path relative to vendor/prc8, over the vendored dirs."""
    out = {}
    for rel in upstream()["files"]:
        if rel.startswith(TRUNK_REL + "/") and rel.endswith(".nss"):
            out.setdefault(Path(rel).stem.casefold(), rel)
    return out


def script(resref):
    if not resref:
        return None
    return script_index().get(resref.casefold())
