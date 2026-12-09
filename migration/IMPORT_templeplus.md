# TemplePlus import

`scripts/importers/templeplus.py` converts the Temple of Elemental Evil spell code vendored in this repository into engine rules. It reads Python spell scripts and condition modifiers, never prose, and uses no LLM translation. It follows the D35E converter's contract (scripts/d35e_import.py, [D35E_IMPORT.md](D35E_IMPORT.md)): every entry either compiles to a rule that validates against scripts/abilities.py, or it is tagged with the idiom or missing engine primitive that stopped it.

## Sources

The converter reads these sources. Each byte is checked against the SHA-256 pinned in that vendor's `UPSTREAM.json`, and the vendored files are never edited.

| Tree | Path | Commit |
|---|---|---|
| TemplePlus `tpgamefiles` | vendor/templeplus/tpdatasrc/tpgamefiles | d3edcf22dffac09f1b67bfc3cecf4d3a911872fd |
| Sagenlicht Spell Compendium | vendor/toee-sagenlicht/Spell Compendium | 77a0deb081dd41b97754465addb2006e3e8997e6 |
| TemplePlus module overlays `co8infra`, `co8fixes`, `kotbfixes`, `palcov` | vendor/templeplus/tpdatasrc/... | d3edcf22... |
| OpenTemple C# conditions | vendor/opentemple/Core/Systems/D20/Conditions | see its UPSTREAM.json |

A spell is identified by its ToEE spell number. Its name comes from the spell enum tables (`rules/spell_enums/*.mes`), or from the script's file name when no table lists it. The script and the metadata (`rules/spells/NNN - Name.txt`) are each taken from the first tree in the order above that has one. If the first tree's script does not convert, a later tree's script for the same number is tried, and the receipt names the script that was used. There are 316 spell numbers with scripts.

The original game's metadata for base (PHB) spells is not vendored. For a base spell that has no TemplePlus txt file, the converter reads the same structured fields from the D35E community record of the same SRD spell: range units, measure template, target, activation, SR, components and level. The receipt names that record and its digest.

## How a script is read

`templeplus_lib/interp.py` parses each script as Python 2. It drops `print` statements, rewrites `except X, e`, and floors integer division. The tracer does not run the script. It walks the script's AST with three concrete inputs: the caster level, the save DC and the spell level. The TemplePlus API calls it recognises each have a fixed meaning:

| Script idiom | Trace event |
|---|---|
| `dice_new('1d6')`, `d.number = min(spell.caster_level, 10)`, `.bonus`, `.size` | dice evaluated at the cast, e.g. `10d6` |
| `spell.caster_level`, `spell.dc`, `spell.duration = 10 * spell.caster_level` | concrete values; duration in rounds |
| `t.obj.spell_damage(caster, D20DT_FIRE, dice, ...)` | damage |
| `spell_damage_with_reduction(..., DAMAGE_REDUCTION_HALF, ...)` | halved damage |
| `t.obj.reflex_save_and_damage(caster, dc, D20_Save_Reduction_Half, ...)` | damage, Reflex half |
| `if t.obj.saving_throw_spell(dc, D20_Save_Will, ...):` | save fork (success / failure branches) |
| `if spell.caster.perform_touch_attack(t.obj) & D20CAF_HIT:` | touch-attack fork |
| `spell_damage_weaponlike(...)` | damage from the touch attack |
| `t.obj.condition_add_with_args('sp-X', spell.id, rounds, a, b)` | condition with its arguments |
| `t.obj.heal(caster, dice, ...)` | healing |
| `for t in spell.target_list:` | every target in the area |
| `if t.obj.is_friendly(spell.caster):` with no effect on friends | effects on enemies only, as engine areas do |
| particles, floating text, sounds, target-list bookkeeping | dropped |

The tracer models the caster as a player character, so `spell.caster.type` is `obj_t_pc` and checks for named NPCs are false. Anything else is refused with a tag. That includes an unknown call, a branch on a value the tracer cannot compute, a loop over an unknown collection, a spell object created with `game.obj_create`, and a `while` loop.

## How a trace becomes a rule

`templeplus.py` matches the trace against a fixed table of patterns:

| Trace | Engine effect |
|---|---|
| damage, no save | `energy` |
| save fork where success halves the same damage | `energy` with `save` and `half` |
| save fork where success does nothing | the failure effect with `save` (negates) |
| touch-attack fork with damage | `profile` touch (ranged with `max_range` and `ray_cl` unless the range is Touch). Later hit effects go in `on_hit` |
| condition | the condition's `mod` effects, `until: end` for its duration in rounds |
| healing | `heal` on the caster (`living_self`) |

Metadata supplies the delivery:

- **Range.** Close, Medium and Long become feet at the caster level. `Specified N` is N feet.
- **Single target.** Range becomes `max_range` and `needs_sight`.
- **Area.** A burst centred on the target in range, or on the caster for a Personal range.
- **Cone.** A cone of the specified length.
- **SR.** `Spell Resistance: Yes` sets `sr` and `cl`.
- **Casting time.** `1 action` is the main action. `Full Round` sets `full_round`. `Swift Action` uses the `swift` window and does not provoke, as the Spell Compendium rules state.
- **Personal and Touch buffs.** These apply to the caster, the same scope D35E uses.
- **Ranged condition spells.** A ranged spell that applies a modifier records its range in `receipt["ranges"]`. The roster enforces it through the unit's existing `ranges` entry.
- **Damage types.** `D20DT_*` energy types map to the engine's energy kinds. Bludgeoning, piercing and slashing map to `physical`, which takes armor DR. Other types are gaps.

Conditions come from `templeplus_lib/conditions.py`:

- **TemplePlus and Sagenlicht Python modifiers.** These are `PythonModifier`/`SpellPythonModifier` hooks and the spell_utils helpers (`AddAcBonus`, `AddSaveBonus`, `AddToHitBonus`, ...). `ET_OnGetAC` becomes `ac`, `ET_OnToHitBonus2` becomes `accuracy`, `ET_OnSaveThrowLevel` becomes `fort`/`ref`/`will` (all three, or the one named by the event key), and `ET_OnDealingDamage` becomes damage `bonus`. A turn-status hook that empties the action hourglass becomes `dazed` (no actions, defenses kept; a condition that is also helpless gaps on its other hooks).
- **Bookkeeping hooks.** Tooltips, countdowns, dispel and teleport handlers, and death signals are ignored after their bodies are checked to hold no bonus.
- **Ability scores.** `ET_OnAbilityScoreLevel` hooks keyed `EK_STAT_*` and the `AddAbilityBonus`/`AddAbilityPenalty` helpers become `mod` on `str` ... `cha` (see migration/D35E_IMPORT.md "Ability scores"). A penalty that stops at a score of 1 is a gap (`ability score floor of 1`).
- **Bonus values.** A value is a constant or a condition argument (`args.get_arg(n)`). It is resolved from the `condition_add_with_args` call.
- **Base-game conditions.** These come from OpenTemple's C# port. Handlers that only keep books, and callbacks whose bodies only float text, are ignored. `turnBasedStatusInitNoActions` becomes `dazed` (no actions, defenses kept, as sp-Daze; `QUE_Helpless` and `GetAC` handlers are gaps). Every other C# callback is a gap.

A condition converts only when every hook maps. A partial condition is refused. When a save or SR roll would cover more than one engine modifier, the conversion is refused, because the engine would roll once for each modifier.

## Using a converted spell

The cast contract is the same as D35E's: explicit caster level, spell level, Concentration, slot cost, and an attack bonus or save DC when the spell needs one.

    from scripts.importers import templeplus
    rule, receipt = templeplus.compile_spell("Orb of Fire", 9, spell_level=4,
        concentration=12, cost={"slot4": 1}, attack=6, dc=17)
    sheet["abilities"]["Orb of Fire"] = rule              # a rule dict validates as is
    report["castings"]["Orb of Fire"] = templeplus.casting(receipt)
    # ranged condition spells: unit["ranges"] = {"Orb of Fire": receipt["ranges"]}

A converted condition can be held from the start of a fight with `templeplus.compile_condition("sp-Daze", args=(0, 1), rounds=1)`.

This change does not touch the shared files. abilities.py has no `{"templeplus": ...}` sheet key like the one D35E has, so a sheet takes the compiled rule directly. One small follow-up in abilities.py could route such a key to `compile_spell`, as it does for `d35e`.

## Verification

`tests/test_import_templeplus.py`:

- checks the pinned sources
- unit-tests the Python 2 tracer, including floor division, a save fork and refusals
- pins the effects of Sound Lance and Orb of Fire (a ranged touch attack with a Fortitude-negates daze `on_hit` rider)
- checks the cast contract and the Codex binding priority
- requires that the tables below match the converter
- casts every converted spell from the evoker control sheet at the hobgoblin, at the sample caster level, +4 and 20, for three seeds each, on the Python reference and on the Rust kernel. Logs and states must be identical. That is 21 spells and 63 casts, covering `energy` (single target, bursts, cone, physical), `profile` (touch, with a condition rider) and `mod` (self buffs, a ranged curse and a swift buff).
- has the hobgoblin start under each converted condition and attack, on both engines

All of them match.

## Results

The tables between the generated markers come from `python scripts/importers/templeplus.py --markdown`. A test fails if they drift from the converter. Each entry is tagged with the first gap it hits.

<!-- generated: python scripts/importers/templeplus.py --markdown -->
| Source | Entries | Converted | Gap |
|---|---:|---:|---:|
| spells (tpgamefiles) | 132 | 26 | 106 |
| spells (sagenlicht) | 75 | 1 | 74 |
| spells (co8infra) | 108 | 0 | 108 |
| spells (kotbfixes) | 1 | 0 | 1 |
| sp-* conditions | 369 | 15 | 354 |

| Rank | Spell gap | Entries | Examples |
|---:|---|---:|---|
| 1 | source: no vendored spell metadata (range, area) | 30 | Align Weapon; Avasculate; Baleful Transposition; Electric Jolt |
| 2 | needs primitive: several chosen targets (Multi) | 23 | Aid, Mass; Align Weapon Mass; Arc Arch Hail of Arrows; Bard Fascinate |
| 3 | idiom: spell object from game.obj_create.d20_status_init | 18 | Acid Fog; Acid Fog; Anarchic Storm; Axiomatic Storm |
| 4 | idiom: reads a data file (summon tables) | 18 | Summon Monster I; Summon Monster II; Summon Monster III; Summon Monster IV |
| 5 | needs primitive: equipped item check | 14 | Banishment; Bless Weapon Swift; Brambles; Checkmates Light |
| 6 | needs cast parameter: radial menu choice | 12 | Blindness Deafness; Command; Demonhide; Energized Shield, Lesser |
| 7 | idiom: target 0.spell_heal | 8 | Cure Light Wounds; Cure Moderate Wounds; Cure Serious Wounds; Inflict Critical Wounds |
| 8 | needs primitive: buff on allies in an area | 7 | Blessed Aim; Conviction Mass; Delay Poison; Divine Protection |
| 9 | idiom: dice.roll | 7 | Demon Dirge; Devil Blight; Goodberry; Love's Lament |
| 10 | needs primitive: creature-type target restriction | 6 | Bolt of Glory; Dominate Person; Draconic Might; Ray of Exhaustion |
| 11 | idiom: area without radius | 6 | Grease; Invisibility Sphere; Quench; Spike Stones |
| 12 | casting time free action | 6 | Death Attack; Greater Mirror Image; Hezrou Stench; Rhinos Rush |
| 13 | needs primitive: condition query | 6 | Distort Speech; Hunter's Eye; Insidious Rhythm; Inspirational Boost |
| 14 | needs primitive: damage reduction or energy resistance | 5 | Blessing of Bahamut; Corona of Cold; Nixies Grace; Visage of the Deity lesser |
| 15 | idiom: call to CalculateTargets | 4 | Blasphemy; Dictum; Holy Word; Word of Chaos |
<!-- end generated -->

The spells column counts each spell number under the tree its primary script comes from. A Spell Compendium spell that is in both TemplePlus and Sagenlicht counts under `tpgamefiles`.

The converted conditions are sp-Conviction, sp-Curse of Impending Blades, sp-Daze, sp-Divine Protection, sp-Nightshield, sp-Orders Wrath, sp-Resistance Greater, sp-Resistance Superior and sp-Sure Strike. The other 360 are tagged. The largest groups are a hook with no combat modifier (16), the C# touch-charge handler (14), and weapon targeting (`add_target`, 12).

## Codex coverage

These counts come from `python scripts/corpus_coverage.py`, run on the checked-in registry before and after this converter. Only the D&D 3.5 `spell` family changes. Every other family's counts are identical.

| Family | Status | Before | After |
|---|---|---:|---:|
| 3.5 spell | templeplus_converted | 0 | 18 |
| 3.5 spell | missing_full_text | 1,264 | 1,246 |
| 3.5 spell | needs_adapter | 572 | 572 |
| 3.5 spell | d35e_converted | 14 | 14 |
| 3.5 spell | source_matches_adapter | 19 | 19 |

The 18 Spell Compendium rows that become executable are Blast of Flame, Cacophonic Burst, Conviction, Curse of Impending Blades, Dissonant Chord, Fireburst, Greater Fireburst, Hail of Stone, Nightshield, Lesser Orb of Acid, Lesser Orb of Cold, Lesser Orb of Electricity, Lesser Orb of Fire, Orb of Fire, Lesser Orb of Sound, Greater Resistance, Superior Resistance and Sound Lance. Ray of Frost and Acid Splash also convert, but their SRD rows already have adapters, which keep priority. Sure Strike converts but has no Codex row.

Another 235 Codex spell rows match a TemplePlus spell that does not convert. Each now carries a `templeplus:` gap. The top reasons among those rows:

| Rank | Gap | Codex rows |
|---:|---|---:|
| 1 | needs primitive: creature-type target restriction | 23 |
| 2 | idiom: spell object from game.obj_create (persistent area) | 17 |
| 3 | idiom: reads a data file (summon tables) | 17 |
| 4 | needs primitive: several chosen targets (Multi) | 16 |
| 5 | needs primitive: equipped item check | 14 |
| 6 | needs cast parameter: radial menu choice | 11 |
| 7 | needs primitive: skill modifier | 9 |
| 8 | idiom: dice.roll (rolled duration or count) | 7 |
| 9 | needs primitive: buff on allies in an area | 6 |
| 10 | idiom: area without radius (cube templates) | 5 |
| 10 | needs primitive: condition query | 5 |

## Overlap with PRC8

PRC8 (vendor/prc8, `2das/spells.2da`) also implements 14 of the 18 rows, and it comes first in this list. scripts/importers loads converters alphabetically, so where both convert a row, the row reports `prc8_spells_converted`.

| Codex row | PRC8 spells.2da | TemplePlus |
|---|---|---|
| Blast of Flame | Blast_of_Flame | converted |
| Conviction | Conviction | converted |
| Curse of Impending Blades | Curse_of_Impending_Blades | converted |
| Fireburst | Fireburst | converted |
| Greater Fireburst | Greater_Fireburst | converted |
| Hail of Stone | Hail_of_Stone | converted |
| Lesser Orb of Acid / Cold / Electricity / Fire / Sound | Lesser_Acid_Orb ... Lesser_Sonic_Orb | converted |
| Orb of Fire | Fire_Orb | converted |
| Greater Resistance | Greater_Resistance | converted |
| Superior Resistance | Superior_Resistance | converted |
| Cacophonic Burst | none | converted |
| Dissonant Chord | none | converted |
| Nightshield | none | converted |
| Sound Lance | none | converted |

## Notes for other converters

- **Area spells.** The engine's areas reach enemies only. A ToEE `is_friendly` test whose friendly branch does nothing is the same semantics. If the friendly branch does something, the spell needs a primitive for buffing allies in an area.
- **One roll, several effects.** Engine saves and SR rolls belong to single effects. A spell whose one save or SR roll decides several modifiers, or decides damage and a condition together (Frost Breath), cannot be encoded without a primitive that shares the roll. Mods only have `declare`, and that is limited to maneuver pools.
- **Range for modifiers.** A `mod` effect has no `max_range`. Ranged modifier spells depend on the roster's per-unit `ranges`.
- **Creature types.** A type test on the target forks the trace into `only`, `except` or `by_type` ([CREATURE_TYPES.md](CREATURE_TYPES.md)). Disrupt Undead and Searing Light convert this way. Spells still blocked on a type fork fail on another gap after it, or test the caster's type.
