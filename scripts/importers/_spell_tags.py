"""School, subschool and descriptor tags of Codex 3.5 spell rows.

    python -m scripts.importers._spell_tags PATH/engine_data.json

Reads each spell row's school line (the words before "Level:") in the private
Codex export and records the tags abilities.SPELL_TAGS knows under "tags" in
scripts/importers/data/codex_dnd35_spell/rules.json. Only the tag names are
written; the text stays private. A compiled spell carries them on its effects
("spell": [...]) so spellcasting modifiers (Spell Focus, Draconic Power) and
metamagic energy substitution can read them.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "scripts" / "importers" / "data" / "codex_dnd35_spell" / "rules.json"
# Codex 3.5 powers (codex_dnd35_subsystems): the discipline and descriptor
# line has the same shape.
POWERS = ROOT / "scripts" / "importers" / "data" / "codex_dnd35_subsystems" / "rules.json"
TAGS = (
    "abjuration conjuration divination enchantment evocation illusion necromancy transmutation "
    "universal calling creation healing summoning teleportation scrying charm compulsion figment "
    "glamer pattern phantasm shadow acid air chaotic cold darkness death earth electricity evil "
    "fear fire force good lawful light sonic water clairsentience metacreativity psychokinesis "
    "psychometabolism psychoportation telepathy"
).split()
ALIASES = {"chaos": "chaotic", "law": "lawful", "mind-affecting": "mind_affecting",
           "mind affecting": "mind_affecting", "language-dependent": "language_dependent"}


def tags(text, name=""):
    """Tags named on the school line (the row's own title removed), in a
    fixed order; None when no school line is found."""
    head = re.split(r"\bLevel\s*:", text or "", maxsplit=1)
    if len(head) < 2:
        return None
    title = " ".join(name.split()).casefold()
    line = " ".join(head[0].split()).casefold().replace(title, " ")[-160:]
    found = set()
    for word in re.findall(r"[a-z][a-z\- ]*[a-z]|[a-z]", line):
        for part in [word] + word.split():
            part = ALIASES.get(part, part)
            if part in TAGS or part in ("mind_affecting", "language_dependent"):
                found.add(part)
    order = TAGS + ["mind_affecting", "language_dependent"]
    return [t for t in order if t in found] or None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    rows = {(r.get("fam"), r.get("book"), r["name"]): r.get("full")
            for r in rule_sources.exported(argv[0])
            if r.get("fam") in ("spell", "epic_spell", "power")}
    for path, sort, families in ((RULES, False, ("spell", "epic_spell")), (POWERS, True, ("power",))):
        table = json.loads(path.read_text(encoding="utf8"))
        n = 0
        for key, entry in table.items():
            family, book, name = key.split("|", 2)
            if family not in families:
                continue
            found = tags(rows.get((family, book, name)), name)
            if found:
                entry["tags"] = found
                n += 1
            else:
                entry.pop("tags", None)
        path.write_text(json.dumps(table, indent=1, sort_keys=sort, ensure_ascii=False) + "\n",
                        encoding="utf8")
        print(f"{path.name} ({families[0]}): tagged {n} of {len(table)} rows")


if __name__ == "__main__":
    main()
