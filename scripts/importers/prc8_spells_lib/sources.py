"""The vendored PRC8 data the spell converter reads: spells.2da, the
cls_spell_*.2da class tables, the consortium tlk name strings, and the
NWScript files (spell scripts and includes)."""

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from . import nss

ROOT = Path(__file__).resolve().parents[3]
VENDOR = ROOT / "vendor" / "prc8"
TRUNK = VENDOR / "nwn" / "nwnprc" / "trunk"
SCRIPT_DIRS = ("spells", "newspellbook", "epicspellscripts", "scripts", "psionics",
               "racescripts")
TLK_OFFSET = 16777216


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


def read(path):
    return Path(path).read_text(encoding="latin-1")


def twoda(path):
    """Rows of a 2DA V2.0 file as dicts keyed by column (plus "ID")."""
    lines = read(path).splitlines()
    header = None
    rows = []
    for line in lines[1:]:
        toks = re.findall(r'"[^"]*"|\S+', line)
        if not toks:
            continue
        if header is None:
            if toks[0].upper() == "DEFAULT:":
                continue
            header = toks
            continue
        values = [t.strip('"') for t in toks]
        row = dict(zip(["ID"] + header, values))
        rows.append(row)
    return rows


@lru_cache(maxsize=None)
def twoda_table(name):
    """A vendored 2DA by resource name, rows keyed by integer id."""
    stem = str(name).casefold()
    for folder in ("2das", "race2das", "Craft2das"):
        path = TRUNK / folder / f"{stem}.2da"
        if path.is_file():
            return {int(r["ID"]): r for r in twoda(path) if r["ID"].isdigit()}
    return None


@lru_cache(maxsize=1)
def spells_2da():
    return {int(r["ID"]): r for r in twoda(TRUNK / "2das" / "spells.2da") if r["ID"].isdigit()}


@lru_cache(maxsize=1)
def tlk():
    text = read(TRUNK / "tlk" / "prc8_consortium.tlk.xml")
    out = {}
    for m in re.finditer(r'<entry id="(\d+)"[^>]*>([^<]*)</entry>', text):
        out[int(m[1])] = (m[2].replace("&apos;", "'").replace("&amp;", "&")
                          .replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">"))
    return out


def blank(v):
    return v is None or v == "****" or v == ""


def tlk_name(row):
    ref = row.get("Name")
    if blank(ref) or not ref.isdigit():
        return None
    ref = int(ref)
    if ref < TLK_OFFSET:
        return None  # Bioware dialog.tlk string: not vendored.
    return tlk().get(ref - TLK_OFFSET)


@lru_cache(maxsize=1)
def class_rows():
    """SpellID of a class-spellbook row -> (RealSpellID, class table, level)."""
    out = {}
    for path in sorted((TRUNK / "2das").glob("cls_spell_*.2da")):
        for r in twoda(path):
            sid, real = r.get("SpellID"), r.get("RealSpellID")
            if blank(sid) or blank(real) or not sid.isdigit() or not real.isdigit():
                continue
            out.setdefault(int(sid), (int(real), path.stem, r.get("Level")))
    return out


@lru_cache(maxsize=1)
def script_index():
    out = {}
    for d in SCRIPT_DIRS:
        for p in sorted((TRUNK / d).glob("*.nss")):
            out.setdefault(p.stem.casefold(), p)
    return out


@lru_cache(maxsize=1)
def include_index():
    return {p.stem.casefold(): p for p in sorted((TRUNK / "include").glob("*.nss"))}


@lru_cache(maxsize=None)
def parsed(path):
    """(functions, globals, includes) of one NWScript file."""
    text = read(path)
    funcs, glob = nss.parse(text)
    return funcs, glob, tuple(i.casefold() for i in nss.includes(text))


def resolve_include(name):
    return include_index().get(name.casefold()) or script_index().get(name.casefold())


def program(path):
    """Functions and globals visible from a script: its own, then every file
    it includes, transitively (the first definition wins, as the script's own
    definitions shadow the library's). Also returns the files read."""
    funcs, glob = {}, {}
    files = []
    seen = set()
    queue = [Path(path)]
    while queue:
        p = queue.pop(0)
        key = str(p).casefold()
        if key in seen:
            continue
        seen.add(key)
        files.append(p)
        f, g, inc = parsed(p)
        for k, v in f.items():
            funcs.setdefault(k, v)
        for k, v in g.items():
            glob.setdefault(k, v)
        for name in inc:
            target = resolve_include(name)
            if target is not None:
                queue.append(target)
    return funcs, glob, files


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def relpath(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()
