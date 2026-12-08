"""Build vendor/opentemple from a checkout of GrognardsFromHell/OpenTemple.

Copies, unmodified, the C# sources scripts/opentemple_import.py reads: the
Co8 spell scripts (Scripts/Spells, the assembly the game loads; VanillaScripts
is not referenced by the launcher), the spell ConditionSpecs and their
callbacks, the spell-id table, the six vendored rules overrides and the
helpers that fix the semantics the converter relies on (damage reduction
constants, ReflexSaveAndDamage, the multi-target count formula). UPSTREAM.json
records the sha256 of every copied file.

    python scripts/opentemple_vendor.py <checkout> --commit <sha> --date <iso>
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "opentemple"
GLOBS = (
    "Scripts/Spells/*.cs",
    "Data/rules/spells/*.txt",
)
FILES = (
    "README.md",
    "Core/Systems/D20/Conditions/SpellEffects.cs",
    "Core/Systems/D20/Conditions/SpellEffectCallbacks.cs",
    "Core/Systems/D20/Conditions/SpellEffectCallbacks2.cs",
    "Core/Systems/D20/Conditions/CommonConditionCallbacks.cs",
    "Core/Systems/D20/Conditions/ConditionSpec.cs",
    "Core/Systems/D20/Conditions/TemplePlus/TemplePlusSpellConditions.cs",
    "Core/Systems/D20/Conditions/TemplePlus/SpWallOfFire.cs",
    "Core/Systems/D20/BonusList.cs",
    "Core/Systems/D20/D20CombatSystem.cs",
    "Core/Systems/Spells/WellKnownSpells.cs",
    "Core/Systems/Spells/SpellSystem.cs",
    "Core/Systems/Spells/SpellFileParser.cs",
    "Core/Systems/Script/ScriptUtilities.cs",
    "Core/Systems/Script/ScriptExtensions.cs",
)


def build(checkout, commit, commit_date):
    checkout = Path(checkout)
    # vendor/opentemple is shared with the copy from #212 (the D20 core and
    # Data/rules): add this converter's files on top and keep the rest.
    meta_path = OUT / "UPSTREAM.json"
    existing = json.loads(meta_path.read_text(encoding="utf8")) if meta_path.exists() else {}
    if existing and existing.get("commit") != commit:
        raise SystemExit(f"vendor/opentemple is pinned at {existing['commit']}; re-vendor all of it")
    rels = list(FILES)
    for pattern in GLOBS:
        rels += [p.relative_to(checkout).as_posix() for p in checkout.glob(pattern)]
    files = dict(existing.get("files", {}))
    for rel in sorted(set(rels)):
        target = OUT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(checkout / rel, target)
        files[rel] = hashlib.sha256(target.read_bytes()).hexdigest()
    upstream = dict(existing) or dict(
        url="https://github.com/GrognardsFromHell/OpenTemple",
        commit=commit,
        licence="none",
        note="Copied verbatim on the owner's instruction (vendored regardless of licence). "
             "Do not edit; re-vendor from upstream.",
    )
    upstream["files"] = dict(sorted(files.items()))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "UPSTREAM.json").write_text(json.dumps(upstream, indent=2) + "\n", encoding="utf8", newline="\n")
    return upstream


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout")
    parser.add_argument("--commit", required=True)
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    meta = build(args.checkout, args.commit, args.date)
    print(len(meta["files"]), "files")


if __name__ == "__main__":
    main()
