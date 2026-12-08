"""Which PRC8 scripts implement which Codex row.

The chain is the one the game itself follows: a class table row (or the
soulmeld and vestige tables) names a TLK strref for the display name and a
spells.2da row; the spells.2da row names the impact script. Sub-radial
variants (Flesh Fails: Strength, Dexterity, Constitution; an utterance's
normal and reverse forms) are the rows that follow a named master row and
carry no name of their own.
"""

import re
from functools import lru_cache

from . import source

# Codex family -> class tables that list its entries.
TABLES = {
    "mystery": ("cls_myst_shdcst", "cls_myst_shdsmt"),
    "utterance": ("cls_true_utter",),
    "invocation": ("cls_inv_warlok", "cls_inv_dfa", "cls_inv_drgshm"),
    "soulmeld": ("soulmelds",),
    "vestige": ("vestiges",),
}

_WORD = re.compile(r"[a-z0-9]+")

# Codex spelling -> PRC8 TLK spelling of the same entry. Spelling identity
# only (British spelling, a dropped plural or the vestige's epithet); never a
# different rule.
ALIASES = {
    "utterance": {
        "inertia surge": "inertial surge",
        "fortify armor": "fortify armour",
        "magic contraction": "magical contraction",
    },
    "mystery": {
        "flood of shadow": "flood of shadows",
        "dark air or water": "dark air",
        "summon umbral servant": "umbral servant",
    },
    "soulmeld": {
        "gloves of the poisoned soul": "gloves of the poisoned hand",
    },
}


def norm(name):
    """Name identity across Codex OCR and TLK spelling: case, punctuation,
    mojibake apostrophes and a trailing ", Greater"/", Lesser" qualifier."""
    text = (name or "").casefold().replace("�", "").replace("’", "").replace("'", "")
    m = re.fullmatch(r"(.*?),\s*(greater|lesser|minor|moderate|potent|critical)\s*", text)
    if m:
        text = m[2] + " " + m[1]
    return " ".join(_WORD.findall(text))


def _impact(spell_id):
    row = source.spell_row(spell_id)
    if not row:
        return None, None
    return row, source.script(row.get("ImpactScript"))


def _variant(table, index, row, spell_col):
    sid = row.get(spell_col) or row.get("SpellID")
    srow, script = _impact(sid)
    return dict(
        table=table,
        row=index,
        label=row.get("Label"),
        spell_id=int(sid) if sid else None,
        spell=srow,
        script=script,
    )


@lru_cache(maxsize=None)
def entries(family):
    """{normalised name: dict(name, level, variants=[...])} for a family."""
    out = {}
    for table in TABLES[family]:
        rows = source.twoda(table)
        current = None
        for index in sorted(rows):
            row = rows[index]
            name = source.strref(row.get("Name"))
            if family == "invocation" and row.get("RealSpellID"):
                srow = source.spell_row(row["RealSpellID"])
                name = source.strref(srow.get("Name")) if srow else None
                if row.get("Level") is None:
                    # Sub-radial of the previous invocation.
                    if current is not None:
                        current["variants"].append(_variant(table, index, row, "RealSpellID"))
                    continue
            if name:
                if family == "vestige":
                    name = name.split(",")[0].strip()  # "Amon, the Void Before the Altar"
                key = norm(name)
                if key in out:
                    current = None  # same entry in a second class table
                    continue
                spell_col = "RealSpellID" if row.get("RealSpellID") else "SpellID"
                current = dict(name=name, level=row.get("Level"), table=table, variants=[],
                               own_feats=tuple(int(row[c]) for c in ("IPFeatID",)
                                               if (row.get(c) or "").isdigit()))
                if family == "vestige":
                    current["bind_dc"] = row.get("BindDC")
                if row.get(spell_col):
                    current["variants"].append(_variant(table, index, row, spell_col))
                out[key] = current
            elif current is not None and (row.get("RealSpellID") or row.get("SpellID")):
                spell_col = "RealSpellID" if row.get("RealSpellID") else "SpellID"
                current["variants"].append(_variant(table, index, row, spell_col))
    for entry in out.values():
        for v in entry["variants"]:
            v["own_feats"] = entry["own_feats"]
            v["entry_level"] = int(entry["level"]) if (entry["level"] or "").isdigit() else None
        variants = [v for v in entry["variants"] if v["script"]]
        if len(variants) > 1:
            # A radial master only opens the sub-radial menu.
            variants = [v for v in variants if not (v["spell"] or {}).get("SubRadSpell1")]
        entry["variants"] = variants
    return out


@lru_cache(maxsize=1)
def plain_spell_names():
    """Names of spells.2da rows that are ordinary spells (not one of this
    converter's systems), used to leave those to the PRC8 spell converter."""
    ours = set()
    for family in TABLES:
        for entry in entries(family).values():
            ours.update(v["spell_id"] for v in entry["variants"])
    prefixes = ("inv_", "shd_", "true_", "moi_", "bnd_")
    names = set()
    for index, row in source.twoda("spells").items():
        if index in ours:
            continue
        script = (row.get("ImpactScript") or "").casefold()
        if script.startswith(prefixes):
            continue
        name = source.strref(row.get("Name"))
        if name:
            names.add(norm(name))
        label = row.get("Label") or ""
        # Base-game spells name a dialog.tlk strref, which is not vendored:
        # use the row label ("Magic_Missile", "MagicMissile").
        names.add(norm(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label).replace("_", " ")))
    return names


def lookup(family, name):
    key = norm(name)
    key = ALIASES.get(family, {}).get(key, key)
    return entries(family).get(key)
