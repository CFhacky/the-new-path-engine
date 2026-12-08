"""Name index over PRC8 feat.2da and the matching rules for Codex rows.

A feat's display name is its custom TLK string. Base-game rows point at
dialog.tlk, which is not vendored, so their name is derived from the
``Constant`` column (FEAT_IRON_WILL -> "Iron Will"). Matching is by
normalised name in fixed tiers, first tier with a hit wins:

1. exact display name;
2. the feat's family name: display name without a trailing parenthesised
   choice, a trailing rank number or roman numeral ("Weapon Focus (Longsword)",
   "Epic Toughness 1", "Great Strength I");
3. for the epic family only, the same names without a leading "Epic".

A family with several rows (one per weapon, rank or element) is represented
by its first row in table order. Rows the 2DA marks as removed (no name and no
constant) are never indexed.
"""

from collections import defaultdict
from functools import lru_cache
import re

from . import source

ROMAN = r"(?:i|ii|iii|iv|v|vi|vii|viii|ix|x)"
_TRAIL = re.compile(r"\s*(?:\([^)]*\)|\b\d+\b|\b" + ROMAN + r"\b|:.*)\s*$")


def norm(name):
    text = name.casefold().replace("’", "'")
    text = re.sub(r"[^a-z0-9()':]+", " ", text)
    return " ".join(text.replace("'", "").split())


def flat(name):
    """Normalised name without brackets or colons, for exact comparison."""
    return " ".join(re.sub(r"[():]", " ", norm(name)).split())


def family_name(name):
    text = norm(name)
    previous = None
    while previous != text:
        previous = text
        text = _TRAIL.sub("", text).strip()
    return text


def constant_name(constant):
    text = constant
    for prefix in ("FEAT_",):
        text = text.removeprefix(prefix)
    return text.replace("_", " ").title()


@lru_cache(maxsize=1)
def feat_constants():
    """{row: [FEAT_* names]} from the vendored ``const int FEAT_X = row;``
    definitions. PRC rows' own Constant column is stale for many custom rows
    (several say FEAT_SMITE_UNDEAD), so the include headers are authoritative;
    the column is used only for base-game rows, whose constants live in the
    unvendored nwscript.nss."""
    out = defaultdict(list)
    for name, value in source.constants().items():
        if name.startswith("FEAT_"):
            out[value].append(name)
    return out


def constants_of(row):
    names = feat_constants().get(row)
    if names:
        return list(names)
    column = source.table("feat")[row].get("Constant")
    return [column] if column and column.startswith("FEAT_") and column not in source.constants() else []


# Base-game rows whose NWN name differs from the 3.5 SRD name. Only the
# dialog.tlk name is missing; the rule is the same feat.
SRD_NAMES = {
    "FEAT_EXPERTISE": "Combat Expertise",
    "FEAT_IMPROVED_EXPERTISE": "Improved Combat Expertise",
}


@lru_cache(maxsize=1)
def feats():
    """{row: dict(row=, name=, constant=, label=, named_by=)} for named rows."""
    out = {}
    for i, r in source.table("feat").items():
        name = source.tlk_name(r.get("FEAT"))
        by = "tlk"
        if not name and r.get("Constant") in SRD_NAMES:
            name, by = SRD_NAMES[r["Constant"]], "constant (SRD name)"
        elif not name and r.get("Constant") and r["Constant"].startswith("FEAT_"):
            name, by = constant_name(r["Constant"]), "constant"
        if not name or name.startswith("#"):
            continue
        out[i] = dict(row=i, name=name, constants=constants_of(i), label=r.get("LABEL"),
                      named_by=by)
    return out


@lru_cache(maxsize=1)
def _tiers():
    exact, family, unepic = defaultdict(list), defaultdict(list), defaultdict(list)
    for i, f in sorted(feats().items()):
        exact[flat(f["name"])].append(i)
        fam = family_name(f["name"])
        family[fam].append(i)
        if fam.startswith("epic "):
            unepic[fam.removeprefix("epic ")].append(i)
    return exact, family, unepic


def match(family, name):
    """(tier, [rows]) for a Codex row name, or (None, [])."""
    exact, fam, unepic = _tiers()
    key = flat(name)
    if exact.get(key):
        return "exact", exact[key]
    base = family_name(name)
    if fam.get(base):
        return "family", fam[base]
    if family == "epic_feat" and unepic.get(base):
        return "epic family", unepic[base]
    return None, []
