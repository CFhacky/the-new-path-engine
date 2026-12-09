# 5e SRD 5.1 import (scripts/importers/dnd5e.py)

On 8 December 2026 the 2014 English JSON of [5e-bits/5e-database](https://github.com/5e-bits/5e-database) was vendored at commit `a6212beb4b278917c2cff41c2b04c4ef4f3e0d6f` under `vendor/5e-database` (spells, monsters, equipment, magic items, conditions, features and traits, with the upstream `LICENSE.md`). `vendor/5e-database/UPSTREAM.json` pins each file's sha256, and the converter refuses a file that changed. The code is MIT. The data is the D&D 5e SRD 5.1, CC-BY-4.0, Wizards of the Coast. No private book text is involved.

`scripts/importers/dnd5e.py` reads those records and emits engine rules in the `scripts/abilities.py` vocabulary. It is a plug-in under `scripts/importers`, so `scripts/corpus_coverage.py` picks it up without an edit. Run `python scripts/importers/dnd5e.py` for the summary, `--json` for every entry's result and `--markdown` for the tables below. Run `python -m unittest tests.test_import_dnd5e` for the tests.

## What a user can do now

- **Fight any of the 304 converted SRD monsters.** Run `python scripts/importers/dnd5e.py fight 5e-adult-red-dragon vs 5e-hill-giant 5e-goblin`. Every name `fight.py` knows still works on either side (`hobgoblin`, `owlbear`, the D35E bestiary, `arik`, `retsu` and the rest). A 5e monster is named `5e-` plus its slug, and `--list` lists them. The wrapper replaces `fight.sheet` inside its own process only, and `fight.py` is not edited. Adding the same lookup to `fight.py` takes three lines (see "For the next converter").
- **Give a sheet a 5e spell.** `dnd5e.compile_spell("Fireball", cost={"slot1": 1}, dc=15, slot_level=5)` returns a rule to put under the sheet's `abilities`. Cantrips scale by `level` (character level). Healing takes `mod` (the spellcasting modifier). Spell attacks take `attack`.
- **Give a sheet a 5e weapon.** `dnd5e.compile_weapon("Longsword", attack=5, damage_bonus=3, two_handed=True)` returns the profile.

`abilities.py` has a hook for `{"d35e": ...}` sheet entries but none for this importer, and this change may not edit it. So a sheet holds the compiled rule inline, as the parity tests do. A `{"dnd5e": name, "params": ...}` hook would mirror the D35E one at `abilities.py` line 1102.

## Monsters through the edition-import path

Each monster compiles the same way `fight.py` compiles `5e-hobgoblin`. The vendored record is the 5e source, and `examples/characters/editions/srd51-creature.layout.json` maps it. `creature_overlay` generates the fused overlay. The idiom mappings live in code, with no per-monster rules:

| Field | Mapping |
|---|---|
| HP, AC | the 5e export's values |
| touch, initiative | 10 + Dex modifier (capped at AC), Dex modifier |
| BAB | hit dice at the 3.5 progression of the nearest 3.5 type (`TYPE_BAB`: dragon, fiend, celestial and monstrosity full; fey and undead half; the rest 3/4) |
| saves | Fort Con, Ref Dex, Will Wis (the compiler's 5e `save_destinations`). A listed 5e save proficiency is a good 3.5 save (2 + HD/2), otherwise poor (HD/3), plus the 3.5 modifier |
| attack | BAB + the ability modifier 5e used (5e attack bonus minus proficiency bonus); the 5e damage dice and flat bonus; crit 20 x2 |
| melee/ranged, reach, range | from the fixed stat-block header (`Melee Weapon Attack: +N to hit, reach R ft.`), parsed by one anchored pattern and checked against `attack_bonus` |
| power category | an SRD weapon of the same name: light, two-handed or one-handed; a natural-attack name (bite, claw, slam...): natural |
| extra damage parts | riders (lightning to electricity, thunder to sonic; acid, cold, fire, force, necrotic, radiant, poison and psychic as named) |
| Multiattack | one full-round rule: each listed attack `count` times at full bonus |
| X/Day actions | a pool of X uses. Recharge after a rest becomes a pool of 1 with no reset |
| typed damage immunity | engine `"immune"` resistance |
| hybrid defense | 10, the labelled fixture `fight.py` also gives D35E creatures |

The generated overlay checks out against the reviewed SRD 5.1 hobgoblin overlay. Both give the same HP, AC, touch, initiative, BAB, saves and longsword numbers. That overlay uses 3.5's 19-20 threat range and the generated one keeps 5e's 20. Generated overlays carry `reviewed: false`. The fight wrapper and the tests pass `reviewed=True`, which is the same labelled step `fight.py` applies to D35E cards. None of this is an owner ruling.

A "Recharge X-6" action carries the engine's recharge-on-roll rule (`"recharge": {"roll": "1d6", "min": X}`, abilities.validate_recharge): it is emptied on use and regained at the start of an own turn on a d6 of X or more. The 64 such monster actions are no longer left out for their usage; a breath weapon converts when its save action does. A save action converts only when its description has the fixed "N-foot cone" phrase. Any other area or target is described only in prose.

## Codex rows

`python scripts/corpus_coverage.py`, 5e families, before and after this change:

| Family | Rows | Executable before | Executable after | Status after |
|---|---:|---:|---:|---|
| dnd5e_creature | 517 | 0 | 19 | 19 `dnd5e_converted`, 498 `missing_full_text` |
| dnd5e_spell | 102 | 0 | 0 | 102 `missing_full_text` |
| dnd5e_item | 575 | 0 | 0 | 575 `missing_full_text` |

The Codex 5e rows mostly come from third-party and non-SRD books: Diabolical Designs, Dante's Guide to Hell, Tasha's Cauldron of Everything, Descent into Avernus, Mordenkainen's Tome of Marvelous Magic and others. Only 19 rows name an SRD 5.1 creature: Frost Giant, Dretch, Quasit, Vrock, Hezrou, Glabrezu, Nalfeshnee, Marilith, Balor, three Lemure rows, Imp and the Bearded, Barbed, Horned, Ice and Pit devils, plus Erinyes. A row counts only when its indexed AC, HP and six ability scores equal the SRD record. All 19 equal it and convert. No Codex spell or item name is in the SRD.

Codex gap reasons (`codex_gap`):

| Reason | Rows |
|---|---:|
| source: not in SRD 5.1 (no coded 5e record) | 1175 (498 creatures, 102 spells, 575 items) |

The remaining 5e rows need a coded source for those books, and none is open. The SRD is the only open 5e content of these publishers. Open5e's extra content is Kobold Press and other OGL publishers, not these books. Foundry's dnd5e packs carry only the SRD. The fan sites that transcribe the non-SRD books have no licence to redistribute them.

## Converter results

<!-- generated: python scripts/importers/dnd5e.py --markdown -->
| Table | Entries | Converted | Source gap | Engine gap |
|---|---:|---:|---:|---:|
| equipment | 237 | 34 | 187 | 16 |
| magic-items | 362 | 0 | 362 | 0 |
| monsters | 334 | 304 | 8 | 22 |
| spells | 319 | 18 | 253 | 48 |

| Rank | Missing primitive or idiom | Entries blocked | Examples |
|---:|---|---:|---|
| 1 | damage over a duration | 23 | Arcane Sword; Black Tentacles; Blade Barrier; Chill Touch |
| 2 | needs primitive: flat damage without dice | 19 | Badger; Bat; Blowgun; Cat |
| 3 | needs primitive: worn armour item (AC, Dex cap) | 13 | Breastplate; Chain Mail; Chain Shirt; Half Plate Armor |
| 4 | needs primitive: attack damage type necrotic | 5 | Inflict Wounds; Shadow; Specter; Violet Fungus |
| 5 | casting time 1 bonus action | 3 | Healing Word; Mass Healing Word; Spiritual Weapon |
| 6 | multiple damage parts | 3 | Flame Strike; Ice Storm; Meteor Swarm |
| 7 | needs primitive: cube area | 3 | Disintegrate; Fire Storm; Thunderwave |
| 8 | needs primitive: several attacks or targets from one spell | 3 | Chain Lightning; Eldritch Blast; Scorching Ray |
| 9 | casting time 1 minute | 2 | Dream; Regenerate |
| 10 | healing over a duration | 2 | Aid; False Life |
| 11 | ranged healing of allies | 2 | Heal; Mass Heal |
| 12 | special weapon property (rule only in description) | 2 | Lance; Net |
| 13 | area healing of allies | 1 | Mass Cure Wounds |
| 14 | casting time 1 reaction | 1 | Hellish Rebuke |
| 15 | casting time 10 minutes | 1 | Prayer of Healing |
| 16 | needs primitive: damage that cannot reduce below 1 hit point | 1 | Harm |
| 17 | needs primitive: no effect on undead or constructs | 1 | Blight |
| 18 | physical damage from a spell | 1 | Prismatic Spray |

Features left out of converted monsters (each monster counted once per feature, listed in its card's `omitted`):

| Rank | Left out | Monsters |
|---:|---|---:|
| 1 | special ability | 253 |
| 2 | movement mode fly | 93 |
| 3 | condition immunity | 84 |
| 4 | needs primitive: halving damage resistance | 65 |
| 5 | source: effect only in description | 63 |
| 6 | movement mode swim | 53 |
| 7 | source: save effect only in description | 40 |
| 8 | movement mode climb | 33 |
| 9 | multiattack: multiattack choice between options | 33 |
| 10 | legendary action | 31 |
| 11 | immunity to physical damage | 28 |
| 12 | movement mode burrow | 20 |
| 13 | damage option choice | 14 |
| 14 | needs primitive: damage vulnerability | 14 |
| 15 | reaction | 11 |
| 16 | source: area or target only in description | 8 |
| 17 | source: attack without damage | 5 |
| 18 | multiattack: names an unconverted action | 3 |
| 19 | physical damage rider | 3 |
| 20 | conditional damage part | 2 |
| 21 | multiattack: needs primitive: attack count from a variable | 1 |
| 22 | needs primitive: Strength saving throw | 1 |
| 23 | needs primitive: attack damage type necrotic | 1 |
| 24 | save rider on an attack | 1 |

Converted spells: Acid Arrow, Acid Splash, Burning Hands, Circle of Death, Cone of Cold, Cure Wounds, Finger of Death, Fire Bolt, Fireball, Freezing Sphere, Lightning Bolt, Poison Spray, Ray of Frost, Sacred Flame, Shatter, Shocking Grasp, Sunburst, Vicious Mockery.

Converted equipment: Battleaxe, Club, Crossbow, hand, Crossbow, heavy, Crossbow, light, Dagger, Dart, Flail, Glaive, Greataxe, Greatclub, Greatsword, Halberd, Handaxe, Javelin, Light hammer, Longbow, Longsword, Mace, Maul, Morningstar, Pike, Quarterstaff, Rapier, Scimitar, Shortbow, Shortsword, Sickle, Sling, Spear, Trident, War pick, Warhammer, Whip.

Rules text left out of converted spells (in each receipt's `omitted`):

| Spell | Left out |
|---|---|
| Acid Arrow | 2d4 acid at the end of the target's next turn (scales with slot); half the initial damage on a miss |
| Acid Splash | optional second target within 5 feet of the first |
| Burning Hands | ignites unattended flammable objects |
| Cone of Cold | a creature killed becomes a frozen statue |
| Cure Wounds | healing another creature by touch (the rule heals the caster); no effect on undead or constructs |
| Finger of Death | a humanoid killed rises as a zombie under the caster's command |
| Fire Bolt | ignites unattended flammable objects |
| Fireball | spreads around corners; ignites unattended flammable objects |
| Freezing Sphere | freezes water; holding the globe to throw later |
| Lightning Bolt | ignites flammable objects that aren't worn or carried |
| Ray of Frost | speed reduced by 10 feet until the start of the caster's next turn |
| Sacred Flame | the target gains no benefit from cover |
| Shatter | inorganic creatures save with disadvantage; damages unattended objects |
| Shocking Grasp | advantage against a target in metal armour; the target can't take reactions until the start of its next turn |
| Sunburst | blinded for 1 minute on a failed save (Constitution save ends it each turn); undead and oozes save with disadvantage; dispels magical darkness |
| Vicious Mockery | the target must hear the caster; disadvantage on the target's next attack roll before the end of its next turn |
<!-- end generated -->

Converted spells execute their structured damage or healing only. A rider stated only in the description is not executed (Sunburst's blindness, Acid Arrow's delayed damage); each converted spell's receipt lists what it leaves out under `omitted`, and the table above repeats it. A spell compiles only once its rules text has been read and its omissions recorded in `SPELL_OMITTED`. Harm and Blight stay unconverted (`FORBIDS`): Harm cannot reduce a target below 1 hit point and Blight has no effect on undead or constructs, and leaving either clause out would make the rule stronger than the spell. A spell with neither an attack roll nor a save is refused, because whom its damage strikes is stated only in prose (Magic Missile, Dimension Door). `SEVERAL` refuses Scorching Ray, Eldritch Blast and Chain Lightning, because the data gives one ray, beam or bolt and the count is only in prose. 5e casting provokes no opportunity attack, so these rules name none.

## Parity

`tests/test_import_dnd5e.py` runs every converted entry on the Python reference and the Rust kernel with the same dice tape and requires identical logs and states:

- the 17 converted spells, three seeds each, cast from the control evoker at the control hobgoblin (area energy, single-target energy, ranged and melee spell attacks, healing);
- the 34 weapons, two seeds each, wielded by the control hobgoblin;
- all 610 actions of the 304 converted monsters (single attacks, multiattacks, ranged attacks and riders) against the control hobgoblin.

## For the next converter

- The 5e-database monster `actions` are well structured (`attack_bonus`, `damage[]`, `dc`, `usage`, multiattack `actions[]`). Melee or ranged, reach and range exist only in the description header. The data also has errors: Adult Red Dragon's Fire Breath is coded `success_type: none` but the text says half. The converter takes the data as given.
- Engine primitives that would unlock the most here: halving resistance and vulnerability (65 and 14 monsters), flat damage without dice (19 entries), necrotic and radiant attack damage types (`damage_kind` accepts only the six 3.5 energies), line and cube areas, and a worn-armour item.
- `fight.py` integration: in `sheet()`, before the D35E lookup, resolve `5e-<slug>` names with `dnd5e.creature_report(name, reviewed=True)` and `dnd5e.creature_overlay(name)[3]` for the actor settings, as `fight_main` does.
