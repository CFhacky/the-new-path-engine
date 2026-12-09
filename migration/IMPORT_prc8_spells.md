# PRC8 spell import

`scripts/importers/prc8_spells.py` makes Codex D&D 3.5 `spell` and `epic_spell` rows executable from the PRC8 NWScript spell scripts vendored in `vendor/prc8/` (Jaysyn904/PRC8 at `0942a8bc1e1a329801bba28310e2b0af211a3c1a`, pinned per file in `vendor/prc8/UPSTREAM.json`). It is deterministic code over the vendored code and data. It reads no prose, uses no LLM, and edits no shared engine file.

## How it works

1. **Names** (`prc8_spells_lib/names.py`). `2das/spells.2da` names each spell row by its Label and, for PRC rows, by its string in `tlk/prc8_consortium.tlk.xml` (strref minus 16777216). Class spellbook rows (`prc_<class>_sp_gen` and the like) are resolved through the `cls_spell_*.2da` tables (`SpellID` to `RealSpellID`) to the row that carries the script. Their tlk name, less the class prefix, also names that real row. This is how Bioware rows, whose own names live in the unvendored `dialog.tlk`, get a name. Names are compared after case folding and punctuation removal, with `, Mass`/`, Greater` style suffixes moved to the front and the personal-name prefixes the SRD drops (Melf's, Bigby's and so on) removed. Candidate rows are ranked: rows a class spellbook casts first, then scripts in `spells/`, `epicspellscripts/` and `newspellbook/`, then rows with a spell level, then row id.
2. **Parsing** (`prc8_spells_lib/nss.py`). A small recursive-descent NWScript parser reads every script in `spells/`, `epicspellscripts/` and `include/` (the test checks that). A script's `#include` closure supplies the helper functions.
3. **Abstract execution** (`prc8_spells_lib/interp.py`). `main()` runs with the caster level known and the world either fixed by a documented convention or kept symbolic:
   - metamagic is off; local variables and PRC switches are unset; the caster has no extra feats or PRC class
   - `d6(nDice)` stays as dice, so maximise and empower branches drop out and the formula survives as `NdS+K`
   - 2DA reads come from the vendored `2das/`
   - the area loop (`MyFirstObjectInShape` … `MyNextObjectInShape`) runs once for one creature in the shape
   - `PRCDoResistSpell`, `PRCMySavingThrow`/`ReflexSave`/…, `PRCGetReflexAdjustedDamage` and `PRCDoRanged/MeleeTouchAttack` become gates the emitter understands
   - any other condition the script cannot decide (the target's hit dice, creature type, alignment, a random number …) becomes a named assumption on the branch
   - variables that differ between the two arms of such a branch stay as a two-armed value, so `if (save) nDamage /= 2;` is still recognised
   - helpers that return TRUE under one branch become predicates
   - `DelayCommand` of six seconds or more marks the action as happening on a later round

   Two worlds run. In the *enemy* world the target is a hostile creature. In the *self* world, used for touch and personal spells, the target is the caster. This is the convention `scripts/d35e_import.py` uses for touch buffs and cures.
4. **Emission** (`prc8_spells_lib/emit.py`). Fixed idiom rules map the applied effects onto `scripts/abilities.py`:

| NWScript idiom | Engine rule |
|---|---|
| `EffectDamage`/`PRCEffectDamage` on the area-loop creature, `SHAPE_SPHERE` at the target location | `energy` with `radius`, `center: other`, `max_range` from the 2DA range letter |
| the same around the caster | `energy` with `radius` |
| `SHAPE_SPELLCONE`/`SHAPE_CONE` | `energy` with `cone` |
| damage on the spell target, no attack | `energy` with `max_range`; repeated identical hits become `packets` |
| `PRCGetReflexAdjustedDamage`, or the same damage halved on a successful save | `save: ref` (or the gate's save) with `half` |
| damage only when a save fails | `save` without `half` (negates) |
| `PRCDoResistSpell` gate | `sr: true, cl: <caster level>` (`ray_cl` on a ray) |
| `PRCDoRangedTouchAttack`/`PRCDoMeleeTouchAttack` gate | `profile` with `touch`, `ranged`, `max_range`; one profile per ray |
| `EffectHeal` on the caster (touch or personal spell) | `heal`, `living_self` |
| `EffectACIncrease`, `EffectAttackIncrease`, `EffectSavingThrowIncrease` (all saves, any descriptor-free type), `EffectDamageIncrease` (`DAMAGE_BONUS_n`) on the caster | `mod` `ac`/`accuracy`/`fort`/`ref`/`will`/`bonus`, lasting the applied duration (`RoundsToSeconds`, `TurnsToSeconds` = 10 rounds, `HoursToSeconds` = 600 rounds) or the encounter when permanent; the group carries the NWN bonus type |
| the matching `…Decrease` on an enemy | `mod` with `target: other` and the save and SR gates |
| `EffectAreaOfEffect` at the target location, a circle (`C`) row of `2das/vfx_persistent.2da`, whose OnEnter and heartbeat scripts (the row's, or those the call names) deal the same damage to the creature they visit | `area` on an enemy in range: `radius` from the row's `RADIUS` (metres), `rounds` from the applied duration, the scripts' damage as its `effects`, acting when cast and at each of the caster's turn starts, with `enter: each` when there is an OnEnter script (a heartbeat alone gives no entry). The scripts run as the area: `GetEnteringObject`, the heartbeat's loop over `GetFirstInPersistentObject` or over a sphere of the area's own radius on `GetLocation(OBJECT_SELF)` visit one enemy, `GetAreaOfEffectCreator` is the caster, and `GetLocalInt(OBJECT_SELF, …)` reads what the spell script set on the area (Incendiary Cloud's damage type). Walls (`R` rows), areas with a lasting duration of zero or permanent, a different OnEnter and heartbeat, an OnEnter alone, and modifiers an OnExit script would remove keep named gaps |

Damage types: fire, cold, acid, electrical, sonic and PRC's `DAMAGE_TYPE_FORCE` map to the engine energies. `DAMAGE_TYPE_POSITIVE` and `DAMAGE_TYPE_NEGATIVE` map to the engine energies `positive` and `negative`. Magical (untyped), divine and physical damage are gaps. `RADIUS_SIZE_*` constants map to 5/10/15/20/25/30 ft. Other sizes in metres convert at 0.3048 m per foot and round to 5 ft. The 2DA range letters S/M/L are close/medium/long by caster level, and T/P are touch/personal. Casting is a standard action that provokes. It is verbal when the 2DA `VS` column has `v`. This is the same cast contract as D35E: explicit `level`, `spell_level`, `concentration`, `cost`, and `attack`/`dc` when the rule uses them.

Anything else raises `Unsupported` with the exact idiom or engine primitive it lacks. Examples: `needs primitive: wall (persistent area of effect)`, `condition: target creature type`. A test `MyPRCGetRacialType(oTarget) == RACIAL_TYPE_X` converts to `only`, `except` or `by_type` ([CREATURE_TYPES.md](CREATURE_TYPES.md)) when X is both a racialtypes.2da label and an OpenTemple category. Humanoid race rows keep the gap.

## Codex binding

`codex_converted(edition, family, book, name)` reads `scripts/importers/data/prc8_spells/codex_index.json`. The converter generates that file with `python scripts/importers/prc8_spells.py --write`, and a test fails when it drifts. A row counts only when its spell compiles at the sample cast (the lowest caster level that casts it, at least 5, or 21 for epic spells) and every effect passes `abilities.validate_effect`. Rows that an existing adapter (`combat_spells`, `field_spells`) or the D35E converter already make executable are marked `covered_elsewhere` and never claimed. `codex_gap` returns the named gap for matched rows that do not convert.

A sheet can use a converted spell through `prc8_spells.compile_entry(name, **params)`, which returns `(rule, receipt, casting)` exactly as `d35e_import.compile_entry` does. Wiring a `{"prc8_spell": ...}` key into `abilities.validate` is a one-line change in a shared file, which this branch was not allowed to make. Until then, a compiled rule can be pasted into a sheet's `abilities`, and its casting record goes into the report's `castings`, as the test does.

## Verification

`tests/test_import_prc8_spells.py`:

- pins the vendored upstream and checks that the parser reads every spell and include script
- checks name resolution through the class tables
- checks Fireball's 10d6 cap and its burst, Scorching Ray's three rays at caster level 11, and Magic Missile's five packets at caster level 9, all read from the scripts
- checks the cast contract, that every converted rule validates, that existing adapters keep priority, and that the checked-in index matches the converter
- **kernel parity**: compiles **every** converted spell (39 names across 7 rule kinds) onto the evoker control sheet and plays its first turn against the control hobgoblin for three seeds, on the Python reference and on the Rust kernel. Logs and states must be identical.

## Results

`python scripts/corpus_coverage.py`, D&D 3.5 rows:

| Family | Before | After |
|---|---|---|
| spell | needs_adapter 572, missing_full_text 1,264, d35e_converted 14, source_matches_adapter 19 | needs_adapter 568, missing_full_text 1,251, **prc8_spells_converted 17**, d35e_converted 14, source_matches_adapter 19 |
| epic_spell | missing_full_text 70 | missing_full_text 66, **prc8_spells_converted 4** |

Twenty-one Codex rows that could not run before now run (21 distinct names). Another 18 converted names agree with an existing adapter or D35E record, which keeps the credit.

The tables between the markers come from `python scripts/importers/prc8_spells.py --markdown`. They count distinct Codex names, not rows.

<!-- generated: python scripts/importers/prc8_spells.py --markdown -->
| Family | Distinct Codex names | Matched to a PRC8 row | Converted | Gap named | No PRC8 row |
|---|---:|---:|---:|---:|---:|
| spell | 1868 | 514 | 55 | 459 | 1354 |
| epic_spell | 70 | 24 | 6 | 18 | 46 |

| Converted rule kind | Names |
|---|---:|
| buff | 22 |
| energy burst save | 10 |
| heal | 10 |
| ranged touch | 7 |
| debuff | 4 |
| energy cone save | 3 |
| energy single save | 2 |
| area | 1 |
| energy packets | 1 |
| energy single | 1 |

| Rank | Gap | Names blocked | Examples |
|---:|---|---:|---|
| 1 | source: no combat effect in script | 58 | Alter Self; Animate Objects; Bless Weapon; Break Enchantment |
| 2 | area buff of allies | 24 | Aid, Mass; Aura Of Glory; Aura Of Vitality; Bless |
| 3 | needs primitive: effect on a later round | 24 | Acid Arrow; Calm Emotions; Clenched Fist; Clutch Of Orcus |
| 4 | needs primitive: EffectSummonCreature at a location | 22 | Animate Dead; Animate Dead; Black Blade Of Disaster; Changestaff |
| 5 | condition: target creature type (one of several) | 20 | Charm Person; Cure Critical Wounds, Mass; Cure Light Wounds, Mass; Cure Moderate Wounds, Mass |
| 6 | needs primitive: EffectAreaOfEffect | 15 | Antimagic Field; Blacklight; Daylight; Hallow |
| 7 | condition: target hit dice | 14 | Animal Shapes; Cause Fear; Cloudkill; Color Spray |
| 8 | needs primitive: EffectImmunity | 11 | Death Ward; Draconic Might; Foresight; Freedom of Movement |
| 9 | effects on several target groups | 9 | Animal Trance; Chain Lightning; Circle of Death; Disrupt Undead, Greater |
| 10 | needs primitive: EffectMovementSpeedDecrease | 9 | Acid Fog; Creeping Doom; Ice Storm; Solid Fog |
| 11 | source: area of effect row not resolved | 8 | Symbol of Death; Symbol of Fear; Symbol of Insanity; Symbol of Pain |
| 12 | source: effect in another script | 8 | Darkvision; Dimensional Lock; Distract; Glyph of Warding |
| 13 | condition: comparison of a conditional value | 7 | Ball Lightning; Firebrand; Force Missiles; Hellball |
| 14 | needs primitive: EffectParalyze | 7 | Hold Animal; Hold Monster; Hold Monster, Mass; Planar Binding |
| 15 | source: casts another spell | 7 | Charm Animal; Ethereal Jaunt; Fire Shield; Languor |
<!-- end generated -->

Reading the gaps:

- **Most of the shortfall is the engine, not the extractor.** Persistent areas of effect (clouds, walls, zones), summons, ability-score modifiers, immunities, creature-type conditions, effects on later rounds (damage over time) and ally buffs at range or in an area have no engine primitive. Each one, once added, unblocks the counted names directly. Once a converter maps the NWN effect onto it, that counts too.
- **No PRC8 row** (1,400 names): the Codex lists many Spell Compendium, Complete Mage and Dragon Magic spells that PRC8 does not implement under that name. Spells whose Bioware name differs from the SRD name (Endurance for Bear's Endurance, for example) are not matched, because that would need a hand-written alias table.
- **`source: no combat effect in script`**: utility spells (detections, item and weapon enchantments through item properties, raise dead, teleports, conversations).

## Notes for other converters

- `prc8_spells_lib/nss.py` parses all of PRC8's NWScript, and `interp.py` is a reusable abstract interpreter. A psionics, invocation or maneuver converter can reuse both. Swap the name index and the builtin table (`PRCGetCasterLevel` becomes the manifester level, for example) and keep the emitter.
- NWScript base-game constants (`nwscript.nss`) are not vendored. The interpreter keeps them symbolic by name (`DAMAGE_TYPE_*`, `SAVING_THROW_*`, `SHAPE_*` …) and resolves `SPELL_<LABEL>` to the spells.2da row id.
- `spells.2da` rows above 16777216 are PRC tlk strings. Lower strrefs are Bioware strings that are not in the repo.
