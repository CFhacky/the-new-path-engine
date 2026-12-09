# GCS (GURPS 4e) import

`scripts/importers/gcs_gurps.py` converts the GURPS Character Sheet Master Library, vendored in `vendor/gcs-library/` at upstream commit `c21afe416ca3e2096c69aaa4dc01ccc6dc089616`, into engine rules. It is a plug-in of `scripts/importers/` (NAME `gcs_gurps`), so `scripts/corpus_coverage.py` reports a converted GURPS 4e Codex row as `gcs_gurps_converted` and every other matched row with its gap. Every library file is checked against the SHA-256 in `vendor/gcs-library/UPSTREAM.json` before it is parsed, and each compiled rule carries a receipt with the file, commit and a digest of the record.

The converter reads only structured GCS fields: weapons (damage base, `thr`/`sw`, damage type, range, armor divisor), feature lists (`attribute_bonus`, `dr_bonus`, `weapon_bonus`, `skill_bonus`, ...), skill and technique difficulties and defaults, spell casting cost and time, and on character sheets the values GCS computed (weapon skill levels and damage, Parry, Dodge, hit points, DR by location). No prose is read and no entry is translated by hand. Each rule comes from one of these idiom mappings, applied to every record alike:

| GCS idiom | Engine rule |
|---|---|
| weapon, `thr`/`sw` plus base, at the wielder's ST | `profile` with GURPS basic damage (`gcs_gurps_lib.basic_damage`, the arithmetic GCS uses for the B16 table) |
| weapon `base_leveled` | dice times the trait level |
| `modifier_per_die` | that many adds per die rolled |
| damage type cr, cut, imp, pi-, pi, pi+, pi++ | physical damage; the wounding multiplier is listed as omitted, because the hybrid engine applies no GURPS wounding step |
| damage type `burn` / `cor` | `damage_kind` fire / acid |
| range `A/B` in yards, or `xN` times ST | `ranged`, `max_range` = B in feet; half-damage range and Acc listed as omitted |
| `attribute_bonus` to dodge, parry and block by one amount | encounter `mod defense` (the engine adds it to whichever active defense is chosen) |
| `attribute_bonus` to dodge alone | encounter `mod dodge` |
| `dr_bonus` on `torso` or `all`, no specialization | encounter `mod dr`, amounts summed (the card's DR is GCS's torso `calc.dr.all`); DR on other locations only is listed as omitted; notes stating more DR against some damage types (Reflex "vs. piercing and cutting") are a gap like a specialized feature |
| skill (difficulty `attr/E\|A\|H\|VH`, points) | `native_check` (3d6) at attribute + difficulty + points (B170) |
| technique (default, difficulty A or H, limit) | `native_check` at default + points, capped at the limit |
| spell with a weapon (missile, jet, melee spells) | `native_check` against the spell skill whose success fires the weapon's `profile`; energy paid as rule `fatigue`; damage `/point` multiplied by the energy |
| `.gcs` character sheet | a fight card (`creature_card`), below |

The d20 accuracy of a weapon is the sheet's own, as for D35E weapons. A sheet opts into a converted row with its parameters, and pastes the returned rules into `abilities`:

    rules, receipt = gcs_gurps.compile_gear("Broadsword", st=12, attack=6)
    rules, receipt = gcs_gurps.compile_trait("Combat Reflexes")
    rules, receipt = gcs_gurps.compile_spell("Fireball", level=14, energy=3, magery=3, attack=4, book="GURPS Magic")
    rules, receipt = gcs_gurps.compile_skill("Broadsword", attribute=12, points=4)
    rules, receipt = gcs_gurps.compile_technique("Acrobatic Stand", base=14, points=2)

A skill or technique becomes a rollable 3d6 check with no combat effect attached. It counts as executable because the engine rolls it, on both engines, but it changes no fight by itself.

## Name matching

GCS and Codex names are compared after one spelling rule applied to both sides: case and spacing folded, typographic apostrophes and dashes made plain, and a `/TL` suffix dropped. When no record has the exact name, the name without its parenthesised specialty or `@placeholder@` is tried. After that, a generic name matches its variants by last word ("Claws" matches "Blunt Claws" and "Sharp Claws"; "Striker" matches "Crushing Striker (@Body Part@)"). Among several records, one from the Codex book's own library folder wins (GURPS Magic rows take `Library/Magic/`). After that, the core books come first: Basic Set, Dungeon Fantasy RPG, Dungeon Fantasy, then the rest in path order. A sheet that wants another variant names it exactly.

Creatures bind more strictly. A Codex creature row converts only when the GCS sheet comes from the same book's folder, because same-named statblocks differ between books. The Dungeon Fantasy 5 bear is not the DFRPG bear. Natural Encyclopedia compilation rows therefore never bind.

## Creatures

`creature_card(name, *, fused, book=None)` builds a sheet card from a `.gcs` file. The card takes HP, Dodge (GCS `calc.dodge[0]`, no encumbrance), the best Parry of any melee weapon as the hybrid `defense`, and torso DR (GCS `body_type` torso `calc.dr.all`). Each weapon on a trait or a carried item becomes a profile with GCS's computed damage. A creature with Extra Attack N gets a first ability that swings its best melee attack N+1 times on the main action. Its traits, spells and anything a weapon cannot carry are listed under `omitted`, and the GURPS attributes are kept in `notes`.

The hybrid engine also needs d20 values: AC, touch AC, initiative, saves and an attack bonus. No GURPS-to-d20 conversion is approved ([GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md)), so the caller supplies `fused`. `FIXTURE` is a labelled fixture: AC 10, touch 10, initiative 0, saves +0, and each weapon's attack bonus taken from the lower end of the `sheets.MARTIAL` reference band for its GCS skill level. That is the same band the sheet compiler already reports as `martial_bab_reference_only`. Like D35E's hybrid defense 10, it is a fixture, not a ruling, and `reviewed` stays false.

290 of the 376 vendored `.gcs` sheets convert. That covers Dungeon Fantasy and DFRPG monsters, Basic Set and Banestorm animals, and the adventure characters. `creature_names()` lists them under `<name>-gcs`. 86 do not: they have no weapon, or every weapon has an unconverted damage type.

### fight.py hook

`fight.py` is not edited here. To let `python fight.py arik troll-gcs` run, `fight.sheet()` needs this before its final `raise SystemExit` (and `from importers import gcs_gurps` with the other imports):

    found = gcs_gurps.fight_sheet(name)
    if found: return found[:2]

`fight_sheet` returns the compiled report, empty actor settings, and the notes (the fixture label and the omitted list) to print the way `D35E_NOTES` are. `--list` would add `sorted(gcs_gurps.creature_names())`. With that hook (monkeypatched in a scratch run), `hobgoblin troll-gcs --seed 3` and `owlbear bugbear-gcs --count 20` both run to a winner on the Rust kernel.

## Verification

`tests/test_import_gcs_gurps.py`:

- checks the pinned commit and refuses a file whose digest changed
- checks the ST damage arithmetic against B16 rows and against the thrust and swing values GCS stored in the vendored sheets. 660 of 724 agree. The rest are on sheets whose striking damage differs from ST (Striking ST and similar traits).
- unit-tests weapon damage by ST, the defense modifier, missile energy scaling and cost limits, skill and technique levels, and the named gaps
- requires every Codex row of the six families either to convert or to name its gap
- parity, two seeds: every converted trait, gear and spell row and every fourth skill and technique row. That is 260 rows covering every effect kind emitted: `profile`, `mod`, `native_check`, and a nested `native_check`→`profile`. The control hobgoblin holds or uses each one against the evoker. The Python reference and the Rust kernel give identical logs and states.
- parity for creature cards: every one of the 290 sheets, using its first attack and its Extra Attack rule, against the control hobgoblin. 315 turns, all identical.

## Results

`python scripts/corpus_coverage.py`, GURPS 4e families. Before is the base commit (PR #212); after is with this converter.

| Codex family | Rows | Executable before | Executable after |
|---|---:|---:|---:|
| gurps_trait | 474 | 0 | 7 |
| gurps_skill | 263 | 0 | 262 |
| gurps_technique | 112 | 0 | 102 |
| gurps_spell | 557 | 0 | 12 |
| gurps_gear | 204 | 0 | 151 |
| gurps_creature | 472 | 0 | 20 |
| total | 2,082 | 0 | 554 |

The converted traits are Combat Reflexes, Enhanced Time Sense (GCS gives it +1 to all active defenses), Innate Attack, Claws, Striker, Spines and Weak Bite. The spells are the GURPS Magic missile and jet spells that GCS gives a weapon: Fireball, Lightning, Stone Missile, Ice Sphere, Ice Dagger, Acid Ball, Create Fire, Flame Jet, Water Jet, Steam Jet, Acid Jet and Rain of Acid. Spells with a fixed multi-second casting time carry `seconds` (multi-second casting, see CODEX_gurps3e.md); a time such as `1-5 sec` is a named gap.

**Power modifiers.** `compile_trait(..., modifiers=[...])` applies GURPS 4e power modifiers to an Innate Attack (`apply_power_modifiers`): Takes Extra Time (`seconds` = 2^(L-1)+1 with `ready_time`), Increased Range and Reduced Range (`max_range`), Costs Fatigue and Reduced Fatigue Cost (`fatigue`), Takes Recharge (`cooldown`), Unreliable (`native_check` at activation 5/8/11/14), Melee Attack (reach C or 1, no range) and Armor Divisor (the profile's `armor_divisor`: (2), (3), (5), (10) divide the DR the attack meets, (0.5), (0.2), (0.1) multiply it and treat DR 0 as 1, B102 and B378; abilities DR_BYPASS, owner ruling 2026-12-09; refused on an energy-typed attack, whose packet skips DR). The Codex terms_and_affixes rows for those 9 modifiers convert through `gurps_power_modifiers` (sha256 receipts only). Accurate, Area Effect, Cone, Jet, Aura, Emanation, Rapid Fire, Follow-Up, Limited Use, Reduced Time and Resistible are named gaps (`POWER_MODIFIER_GAPS`). The gear is the Low-Tech melee, thrown and missile weapons. The creatures are the Dungeon Fantasy Monsters 1 rows.

Top gap reasons (`python scripts/importers/gcs_gurps.py --markdown` prints the full table):

| Gap | Rows |
|---|---:|
| source: effect only in description (no feature, weapon or other structured field) | 798 |
| source: no GCS record of this name | 496 |
| needs primitive: situational modifier | 44 |
| needs primitive: GURPS skill modifier (the d20 skill modifier names D35E skills; GURPS native checks read no modifier) | 43 |
| source: DR only on optional coverage modifiers (no coverage chosen) | 33 |
| needs primitive: reaction modifier | 26 |
| needs primitive: DR against one damage type | 14 |
| needs primitive: sense or check modifier | 10 |
| source: GCS statblock is from another book | 10 |
| needs primitive: knockback-only damage | 3 |

What the counts mean:

- **Effect only in description.** 483 spells and 311 traits have no structured effect in GCS at all. GCS stores a spell's class, cost, time and college, and a trait's cost, but describes what it does in the book. No converter of this source can execute them.
- **No GCS record of this name.** Most of these (437) are Natural Encyclopedia and Creatures of the Night animals that GCS does not ship.
- **DR modifier.** `mod dr` (abilities DR_MOD) converts Damage Resistance itself; Hooves' foot DR is listed as omitted. Still gaps: 33 Low-Tech armor materials whose DR sits only on optional coverage modifiers (no coverage is chosen in the record), the Ultra-Tech Monocrys, Reflex and Nanoweave rows whose extra DR is against piercing and cutting only (a specialized feature or the record's notes; engine profiles carry no GURPS damage type), and rows whose DR covers other locations only (gloves, trousers, Nictitating Membrane; the engine has no hit locations).
