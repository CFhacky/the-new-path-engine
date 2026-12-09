"""Index of the vendored ToEE spell sources, read through their pinned digests.

Three vendored trees carry ToEE spell code:

- vendor/templeplus/tpdatasrc: TemplePlus. ``tpgamefiles`` is loaded for
  every module; ``co8infra``, ``co8fixes``, ``kotbfixes`` and ``palcov`` are
  module overlays that also replace base-game spell scripts.
- vendor/toee-sagenlicht/Spell Compendium: Sagenlicht's Spell Compendium
  spells, the upstream of most TemplePlus 1050+ spells.
- vendor/opentemple: the C# port, read only for base-game spell conditions
  (see conditions.py).

A spell is identified by its ToEE spell number. Its script (``scr/SpellNNN -
Name.py``) and metadata (``rules/spells/NNN - Name.txt``) are each taken
from the first tree in TREES that has one. Every byte read is checked
against the SHA-256 pinned in that vendor's UPSTREAM.json.
"""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
TEMPLEPLUS = ROOT / "vendor" / "templeplus"
SAGENLICHT = ROOT / "vendor" / "toee-sagenlicht"
OPENTEMPLE = ROOT / "vendor" / "opentemple"

# (label, vendor root, path prefix inside it). Earlier wins.
TREES = (
    ("tpgamefiles", TEMPLEPLUS, "tpdatasrc/tpgamefiles"),
    ("sagenlicht", SAGENLICHT, "Spell Compendium"),
    ("co8infra", TEMPLEPLUS, "tpdatasrc/co8infra"),
    ("co8fixes", TEMPLEPLUS, "tpdatasrc/co8fixes"),
    ("kotbfixes", TEMPLEPLUS, "tpdatasrc/kotbfixes"),
    ("palcov", TEMPLEPLUS, "tpdatasrc/palcov"),
)
SCRIPT = re.compile(r"^Spell(\d+)\s*-\s*(.+?)\s*\.py$")
META = re.compile(r"^(\d+)\s*-\s*(.+?)\s*\.txt$")
ENUM = re.compile(r"^\{(\d+)\}\{([^}]*)\}")


class SourceChanged(ValueError):
    pass


@lru_cache(maxsize=None)
def upstream(vendor_root):
    return json.loads((Path(vendor_root) / "UPSTREAM.json").read_text(encoding="utf8"))


def commit(vendor_root):
    return upstream(vendor_root)["commit"]


def read_pinned(vendor_root, rel):
    """Bytes of a vendored file, refused when they differ from the pin."""
    pins = upstream(vendor_root)["files"]
    if rel not in pins:
        raise SourceChanged(f"unpinned vendored file {rel}")
    data = (Path(vendor_root) / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != pins[rel]:
        raise SourceChanged(f"vendored file changed: {rel}")
    return data


def read_text(vendor_root, rel):
    return read_pinned(vendor_root, rel).decode("latin-1")


def digest(vendor_root, rel):
    return upstream(vendor_root)["files"][rel]


def _listing(vendor_root, prefix):
    pins = upstream(vendor_root)["files"]
    return sorted(k for k in pins if k.startswith(prefix + "/"))


@lru_cache(maxsize=1)
def enum_names():
    """ToEE spell number -> display name from the spell enum tables."""
    out = {}
    for label, vroot, prefix in TREES:
        for rel in _listing(vroot, prefix):
            if "/rules/spell_enums/" in rel and rel.endswith(".mes"):
                for line in read_text(vroot, rel).splitlines():
                    m = ENUM.match(line.strip())
                    if m:
                        out.setdefault(int(m[1]), m[2].strip())
    return out


def parse_meta(text):
    """rules/spells txt: ``Key: value`` lines; repeated keys keep a list."""
    out = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        out.setdefault(k.strip(), []).append(v.strip())
    return out


@lru_cache(maxsize=1)
def spells():
    """number -> dict(number, name, script=(tree, root, rel), meta=(tree, root, rel)|None,
    alternatives=[(tree, root, rel)...]): later trees' scripts for the
    same spell number."""
    scripts, metas = {}, {}
    for label, vroot, prefix in TREES:
        for rel in _listing(vroot, prefix):
            base = rel.rsplit("/", 1)[-1]
            if rel == f"{prefix}/scr/{base}":
                m = SCRIPT.match(base)
                if m:
                    scripts.setdefault(int(m[1]), []).append((label, vroot, rel, m[2]))
            elif rel == f"{prefix}/rules/spells/{base}":
                m = META.match(base)
                if m:
                    metas.setdefault(int(m[1]), []).append((label, vroot, rel))
    names = enum_names()
    out = {}
    for number, found in sorted(scripts.items()):
        label, vroot, rel, file_name = found[0]
        meta = metas.get(number, [None])[0]
        out[number] = dict(
            number=number,
            name=names.get(number, file_name),
            script=(label, vroot, rel),
            meta=meta,
            alternatives=[(f[0], f[1], f[2]) for f in found[1:]],
        )
    return out


def metadata(spell):
    if not spell["meta"]:
        return None
    _, vroot, rel = spell["meta"]
    return parse_meta(read_text(vroot, rel))


def script_text(spell, script=None):
    _, vroot, rel = script or spell["script"]
    return read_text(vroot, rel)


def modifier_files():
    """(tree, root, rel) of every condition module (scr/tpModifiers/*.py),
    in TREES order."""
    out = []
    for label, vroot, prefix in TREES:
        for rel in _listing(vroot, prefix + "/scr/tpModifiers"):
            if rel.endswith(".py"):
                out.append((label, vroot, rel))
    return out
