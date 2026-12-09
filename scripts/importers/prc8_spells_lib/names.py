"""Match Codex spell rows to PRC8 spells.2da rows by normalised name.

A spells.2da row is named by its tlk string (PRC rows) and by its Label.
Class-spellbook rows (prc_<class>_sp_gen and the like) are resolved through
the cls_spell_*.2da tables to the RealSpellID row that carries the script;
their tlk names, less the class prefix, name the real row too. Bioware rows
keep their names in the unvendored dialog.tlk, so only their Label names
them; the wizard-name prefixes the SRD drops (Melf's, Bigby's ...) are
removed by the normaliser.
"""

import re
from functools import lru_cache

from . import sources

# Name words the SRD drops from the Forgotten Realms / Greyhawk spell names.
PERSONAL = (
    "melfs", "bigbys", "mordenkainens", "tensers", "evards", "leomunds", "otilukes",
    "ottos", "rarys", "nystuls", "tashas", "drawmijs", "serens", "snilloc s", "snillocs",
    "nezrams", "isaacs", "gedlees", "aganazzars", "epic spell",
)
SUFFIX_WORDS = ("mass", "greater", "lesser", "improved", "superior", "epic", "quickened",
                "swift", "legion s", "legions")
GENERIC_SCRIPT = re.compile(r"^(prc_\w+_gen|psi_\w+_generic|tob_\w+_generic|prc_radialbug)$")


def norm(text):
    s = (text or "").casefold().replace("_", " ")
    s = re.sub(r"[’'`�]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def variants(text):
    """Normalised spellings of a name: as is, with a trailing ", Mass" style
    qualifier moved to the front, and without personal-name prefixes."""
    base = norm(text)
    out = {base}
    raw = (text or "").casefold().strip()
    m = re.match(r"^(.*?),\s*([a-z' ]+)$", raw)
    if m and norm(m[2]) in SUFFIX_WORDS:
        out.add(norm(m[2] + " " + m[1]))
    for v in list(out):
        for p in PERSONAL:
            if v.startswith(p + " "):
                out.add(v[len(p) + 1:])
    return {v for v in out if v}


@lru_cache(maxsize=1)
def script_rows():
    """Row id -> (real row id carrying the script, script path)."""
    rows = sources.spells_2da()
    classes = sources.class_rows()
    scripts = sources.script_index()
    out = {}
    for rid, row in rows.items():
        real = rid
        script = (row.get("ImpactScript") or "").casefold()
        seen = 0
        while GENERIC_SCRIPT.match(script) and real in classes and seen < 4:
            real = classes[real][0]
            script = (rows.get(real, {}).get("ImpactScript") or "").casefold()
            seen += 1
        if sources.blank(script) or GENERIC_SCRIPT.match(script):
            continue
        path = scripts.get(script)
        if path is not None:
            out[rid] = (real, path)
    return out


@lru_cache(maxsize=1)
def index():
    """Normalised name -> sorted candidate real row ids."""
    rows = sources.spells_2da()
    resolved = script_rows()
    found = {}
    for rid, row in rows.items():
        if rid not in resolved:
            continue
        real = resolved[rid][0]
        names = []
        if rid == real:
            names.append(sources.tlk_name(row))
            names.append(row.get("Label"))
        else:
            # A class row's name, less its class prefix, names the real row.
            label = row.get("Label") or ""
            real_label = rows[real].get("Label") or ""
            name = sources.tlk_name(row)
            if name and real_label and label.endswith("_" + real_label):
                prefix = label[: -len(real_label) - 1].replace("_", " ")
                if name.casefold().startswith(prefix.casefold() + " "):
                    names.append(name[len(prefix) + 1:])
        for n in names:
            if sources.blank(n):
                continue
            for v in variants(n):
                found.setdefault(v, set()).add(real)
    return {k: tuple(sorted(v)) for k, v in found.items()}


DIR_RANK = {"spells": 0, "epicspellscripts": 0, "newspellbook": 1, "psionics": 3,
            "scripts": 4, "racescripts": 5}


@lru_cache(maxsize=1)
def spellbook_rows():
    """Rows some class spellbook casts (a cls_spell_*.2da RealSpellID)."""
    return frozenset(real for real, _, _ in sources.class_rows().values())


def rank(rid):
    """Candidate order: rows a class spellbook casts, then rows whose script
    sits in the spell folders, then rows with a spell level, then row id."""
    path = script_rows()[rid][1]
    level = sources.spells_2da()[rid].get("Innate")
    return (rid not in spellbook_rows(), DIR_RANK.get(path.parent.name, 9),
            sources.blank(level), rid)


def lookup(name):
    """Real spells.2da row ids a Codex name stands for, best first."""
    idx = index()
    hits = set()
    for v in variants(name):
        hits.update(idx.get(v, ()))
    return tuple(sorted(hits, key=rank))
