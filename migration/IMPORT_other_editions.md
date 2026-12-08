# Other editions import

`scripts/importers/other_editions.py` is a plug-in converter (see `scripts/importers/__init__.py`) for the Codex families that had no coded source: D&D 3.5 creatures and magic items outside the SRD packs, Warhammer roleplay (WFRP 2e and the 40K roleplay lines), the Warhammer wargames, AD&D 2e, GURPS 3e and D&D 4e. It reads only vendored structured data, never prose, and uses no LLM translation. Every Codex row it is asked about either compiles to a rule in the `scripts/abilities.py` vocabulary, or gets a per-row gap that names the missing primitive or the missing source.

The result is small, and the reasons are measurable. 13 Codex rows become executable: 10 magic items and 3 epic items. Structured public sources were found and vendored for about 2,500 more rows, but their effects are either written only in prose or need resolution primitives the engine does not have: d100 characteristic tests, per-location armour points, and natural attack records for non-SRD monsters.

## Search (8 December 2026)

Each candidate was checked on GitHub for real files and structured fields.

| System | Candidate | Result |
|---|---|---|
| D&D 3.5 non-SRD books | ruoyichen2016/tricalculator `data/books` | **Vendored.** 565 TOML files across 115 WotC 3.0/3.5 books, PCGen-style records |
| D&D 3.5 non-SRD books | PCGen `data/35e/wizards_of_the_coast/monster_manual_2` (3e and 3.5) | 2 playable races only (Razor Boar, Scorpionfolk). Not vendored |
| D&D 3.5 non-SRD books | dndtools/dndtools | Django code only, no data dump. Not vendored |
| D&D 3.5 non-SRD books | GitHub code search for MM2-MM4 statblocks ("Ormyrr", "Kopru", "Chain Golem" + "Hit Dice") | Nothing structured. Hits were flavour sites and Chinese fan wikis with no stats |
| 40K roleplay | cec-software/deathwatch_foundryvtt `src/packs-source` | **Vendored.** 1,180 Foundry JSON documents |
| 40K roleplay | tbouhon and aSemy dark-heresy Foundry, nachofunk RogueTrader, json-by-jason OnlyWar, jake-shasteen deathwatch | System code and sheets with no compendium data |
| WFRP 2e | moo-man/WFRP2e-FoundryVTT `packs` | **Vendored.** 36 NeDB packs, 630 documents |
| WFRP 2e | justanothermage, Cristianmam and Sylvan333 WFRP2E systems | Sheets and data models only, no content packs |
| WH40K and WHFB wargames | BSData | The BSData organisation lists 0 public repositories on 8 December 2026. Mirrors such as micabit/https-github.com-BSData-wh40k are empty (size 0) |
| D&D 4e | EndlesNights/dnd4eBeta | SRD weapons, equipment, classes and example powers. No monster pack. Not vendored |
| AD&D 2e, GURPS 3e | Repository and code searches | Nothing structured (as in [EDITION_INTAKE.md](EDITION_INTAKE.md)) |

## Vendored sources

Each folder is a byte copy of the upstream path at a pinned commit. `UPSTREAM.json` holds the URL, the commit and a SHA-256 for every file, and the loaders refuse any file that no longer matches. `scripts/importers/other_editions_lib/vendor.py` re-creates a folder from a clean checkout. Licences were not a gate, on the owner's decision.

| Folder | Upstream | Commit | Files | Format | Licence |
|---|---|---|---:|---|---|
| `vendor/tricalc-35/` | github.com/ruoyichen2016/tricalculator `data/books` | `85c1a2245389653aeab675fa6cc14c1b673110bd` (8 Dec 2026) | 569 | TOML (`[[equipment]]`, `[[equipment_modifiers]]`, `[[races]]`, `[[spells]]`, `[[feats]]` ...) | LGPL-2.1 code; its NOTICE puts game data under OGL 1.0a |
| `vendor/deathwatch-foundry/` | github.com/cec-software/deathwatch_foundryvtt `src/packs-source` | `81de1d69600dc5d9d86517485fa8ef4da283ade9` (6 Dec 2026) | 1,180 | Foundry JSON, one document per file | None in the repository |
| `vendor/wfrp2e-foundry/` | github.com/moo-man/WFRP2e-FoundryVTT `packs` | `e6de68dc1bc0938d6f0f33f4240754c79212e8ef` (17 Aug 2020) | 37 | Foundry NeDB lines | Apache-2.0 |

A caution about tricalc. The repository is new: its first data landed in December 2026. Its headers claim "Verified against RAW & Official Errata", but the typed effects are sparse and the `summary` fields are paraphrases. The converter takes only typed `effects` and never the summary. A row binds only to a record in its own book's folder, so a same-named reprint from another book is not taken for it. Its receipt names the file, the commit and a record digest.

## What converts

A 3.5 `magic_item` or `epic_item` row converts when its record's typed modifiers are all ones the engine has. They become an `initial` rule of encounter-long `mod` effects, the same shape D35E feats and items use:

| tricalc target | Engine stat |
|---|---|
| `COMBAT.AC` | ac |
| `COMBAT.TOHIT` | accuracy |
| `COMBAT.DAMAGE` | bonus |
| `SAVE.ALL`, `SAVE.Fortitude,Reflex,Will`, single saves | fort, ref, will |
| `DR.<bypass>` | dr (abilities DR_MOD); the bypass is kept verbatim as `dr_bypass`, which the engine does not read |

The modifier must be `add`, with an integer value (denominator 1), phase `equipment`, and no extra condition field. A record that also carries a `damage_reduction` field (races and templates) or spell resistance is refused, so no partial item is counted. The D35E magic-items record of the same name is used first when D35E converts it, through `d35e_import.compile_modifier`.

A Codex row that names an item family takes every `+N` variant. The DMG ring rows, such as "Protection", also take `Ring of <name> +N`. All variants must compile, and the sheet picks one:

    from scripts.importers import other_editions as oe
    rule, receipt = oe.compile_item("Protection", bonus=3, book="Dungeon Master's Guide v3.5")
    sheet["abilities"]["Ring of Protection +3"] = rule

The converted rows are Cloak of Resistance (+1 to +5), Bracers of Armor (+1 to +8), Protection (ring, +1 to +5), Robe of Stars and Stone of Good Luck from the DMG. From the Magic Item Compendium: Agility, Stamina, Cat's-Eye Brooch, Cloak of Soulbound Resistance and Vest of the Archmagi (+8 AC from its typed armor bonus, +5 on saves). From the Epic Level Handbook: Cloak of Epic Resistance (+6 to +10), Amulet of Epic Natural Armor (+6 to +10) and Bracers of Epic Armor (+11 to +15).

The receipt's scope says what the rule leaves out. Only the record's typed modifiers are applied. Anything its source states only in prose, such as the vest's caster level bonus or the luckstone's bonus on skill checks, is not.

An item is refused, not converted, when its typed modifiers are only part of what it does in a fight:

- A specific weapon (tricalc `damage`, or a D35E weapon record with an enhancement): its enhancement bonus and weapon powers are not item modifiers, so a rule holding only its save or AC bonus would leave the weapon out. Luck Blade (+2 short sword), Quarterstaff of Alacrity (+5/+5 speed), Sword of the Diplomat (+3 defending) and Runestaff of Power (+2 quarterstaff) are refused for this.
- A cursed item: Bracers of Defenselessness act as bracers of armor +5 until the curse triggers in play, then give -5 AC. An encounter-long -5 is wrong before the trigger.
- A record whose summary states an AC bonus its typed effects omit: the Magic Item Compendium's Parrying grants +1 insight to AC and saves, but its tricalc effects carry only the saves.

## Verification

`tests/test_import_other_editions.py`:

- checks each vendor folder against its pinned URL, commit and file list, and loads every file through the digest check
- unit-tests the modifier mapping and its refusals
- tests family rows, bonus selection, binding to the row's own book, the plug-in contract and named gaps
- refuses the partial items above by name, and checks the vest's AC
- compiles and validates every converted row and every `+N` variant: 40 rules from 13 rows
- gives each of the 40 rules to both the evoker and the hobgoblin control sheets, and plays the hobgoblin's opening turn for three seeds on the Python reference and on the Rust kernel. Logs and states must be identical. That is 120 turns, all identical.

## Coverage before and after

`python scripts/corpus_coverage.py` on the checked-in registry, run on this branch before the converter existed and again after:

| Family | Rows | Executable before | Executable after | Rows matched to a vendored record |
|---|---:|---:|---:|---:|
| 35 magic_item | 1,454 | 0 | 26 | 1,106 |
| 35 epic_item | 153 | 0 | 10 | 73 |
| 35 creature (not D35E) | 1,208 | 0 | 0 | 428 |
| 35 epic_monster (not D35E) | 31 | 0 | 0 | 21 |
| wh40krp_talent | 840 | 0 | 0 | 527 |
| wh40krp_psychic | 420 | 0 | 0 | 125 |
| wh40krp_gear | 587 | 0 | 0 | 91 |
| wh40krp_adversary | 657 | 0 | 0 | 49 |
| wh40krp_weapon | 657 | 0 | 0 | 46 |
| wh40krp_armour | 145 | 0 | 0 | 3 |
| wh40krp_forcefield | 13 | 0 | 0 | 0 |
| wfrp_gear | 107 | 0 | 0 | 51 |
| wfrp_creature | 265 | 0 | 0 | 0 |
| wfrp_mutation | 505 | 0 | 0 | 0 |
| wh40k_wargame | 136 | 0 | 0 | 0 |
| whfb_wargame | 302 | 0 | 0 | 0 |
| ad2e_monster / psionic / spell | 96 / 150 / 72 | 0 | 0 | 0 |
| gurps3e_creature / item / spell | 853 / 783 / 766 | 0 | 0 | 0 |
| dnd4e_creature | 64 | 0 | 0 | 0 |

Total executable Codex rows rise by 36 (13 before ability-score modifiers). In corpus_coverage, magic_item reads `missing_full_text 1428, other_editions_converted 26`, and epic_item reads `missing_full_text 143, other_editions_converted 10`. Every other family keeps its counts and now carries a per-row `gap`.

## Gap reasons

Each row is tagged with the first gap it hits (`python scripts/importers/other_editions.py` prints this table):

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | source: no structured public record (Foundry deathwatch, dark-heresy, rogue-trader systems searched 2026-12-08) | 2,409 | Archimedes Noxt; Hullghast; The Transfigured |
| 2 | source: no structured public record (GitHub searched 2026-12-08) | 1,984 | Eladrin, Shiere (Lesser); Fhorge; Incantifer |
| 3 | source: no structured public record (Foundry WFRP 2e systems searched 2026-12-08) | 816 | Johann Schmidt; Banshee; Bestigor |
| 4 | source: no structured record (tricalc 3.5 books, D35E, PCGen rsrd) | 657 | Ghostly Adult Green Dragon; Dragons; Escapes Through Water-Filled Passages The City Authorities |
| 5 | needs primitive: d100 characteristic test modifier | 618 | Charm; Chrono; De-Tox |
| 6 | source: effect only in summary prose | 569 | Staff of spheres; Staff of mighty force; Staff of walls |
| 7 | source: no structured public record (BSData shows no public repositories on 2026-12-08; mirrors are empty) | 376 | Lord Dante; Brother-Captain Tycho; Mephiston |
| 8 | source: weapon or armor special ability (effect only in summary prose) | 182 | Negating; Acid warding; Cold warding |
| 9 | source: natural attacks only in summary prose (tricalc race record) | 161 | Dragonnel; Hoard Scarab Swarm; Phane |
| 10 | needs primitive: Focus Power test and Psy Rating | 125 | Precognition; Blood Boil; Glimpse |
| 11 | source: no structured public record (Foundry dnd4e has no monster pack, searched 2026-12-08) | 64 | Dagult Neverember; Soman Galt; Aboleth Opener |
| 12 | needs primitive: d100 characteristic profile (Toughness Bonus soak, wounds) | 49 | Lictor; Ork Boy; Broadside Battlesuit |
| 13 | source: specific weapon (enhancement and powers only in summary prose) | 47 | Stormbrand; Souldrinker; Backstabber |
| 14 | needs primitive: d100 WS/BS test with Strength Bonus damage | 31 | Buckler; Demilance (Cavalry Spear); Flail |
| 15 | needs primitive: d100 WS/BS test with damage, Penetration and rate of fire | 31 | Chain Axe; Chain Axe; Shock Glove |
| 16 | armor item (max Dex and check penalty) | 31 | Shapeshifter's armor; Warlord's breastplate; Armor of the celestial battalion |
| 17 | needs primitive: per-location armour points | 15 | Leather Skullcap; Leather Jerkin; Leather Jack |
| 18 | conditional modifier | 13 | Amulet Of Wordtwisting; Belt Of The Champion; Boots Of The Unending Journey |
| 19 | source: no structured record in this book's tricalc folder | 8 | Ghostly Visage; Gibbering Mouther; Legendary Bear |
| 20 | unknown skill Perform (String Instruments) | 7 | Anstruth Harp; Canaith Mandolin; Cli Lyre |
| 21 | speed modifier | 6 | Quickness; Boots Of Skating; Finned Gauntlets |
| 22 | initiative modifier | 5 | Roaring; Eager; Warning |
| 23 | source: granted feature without modifiers | 4 | Mobility; Precise; Sundering |
| 24 | specific weapon (enhancement and weapon powers not emitted) | 2 | Quarterstaff of alacrity; Runestaff Of Power |
| 25 | attack modifier limited to melee or ranged | 2 | Wrapped Tower; Goggles Of The Ebon Hunter |
| 26 | source: special ability named only (effect in summary prose) | 1 | Vampire Hide Armor |
| 27 | unknown skill Perform (Sing) | 1 | Harmonizing |
| 28 | source: structured effects omit the ability-check modifier its summary states | 1 | Armbands Of Might |
| 29 | source: structured effects omit the AC bonus its summary states | 1 | Mantle Of The Predator |
| 30 | modifier target WEAPONPROF=Unarmed Strike | 1 | Amulet of Mighty Fists |

Many of the "no structured record" rows are Codex names damaged by OCR, such as "Back, Soit Cannot Bea" or "Ects, Immune To", which no source can match.

## Vendored but not converted: what a converter would need

**40K roleplay (`vendor/deathwatch-foundry/`).** The documents by type: 285 talents, 72 traits, 115 psychic powers, 111 weapons, 25 ammunition, 7 armours with 10 histories, 66 enemies and 17 hordes, 81 gear, 18 cybernetics and 20 implants, plus critical-effect tables, weapon qualities and upgrades, chapters and specialties. They match 841 Codex 40K roleplay rows by name.

- Weapons are fully structured: `dmg` (such as `1d10+9`), `dmgType`, `penetration`, `range`, `rof`, `clip`, `reload` and `attachedQualities`.
- Enemies carry `characteristics`, `wounds` and `skills`.
- Talents carry `modifiers` lists, which are often empty.

Executing any of these needs a d100 roll-under characteristic test (WS/BS, degrees of success), Penetration against per-location armour points, and a Toughness Bonus soak. The engine has a d20 attack against AC and a GURPS 3d6 `native_check`, and neither has the d100 distribution. A 40K-to-d20 conversion would be an owner ruling, like the 3.5-to-GURPS defense in [GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md). The converter therefore names the primitive and does not guess. Deathwatch covers only the Deathwatch line. The Dark Heresy, Rogue Trader, Black Crusade and Only War rows of other names have no structured public source.

**WFRP 2e (`vendor/wfrp2e-foundry/`).** 47 weapons with `damage` such as `SB+1`, `qualities`, `twohanded` and `range`. Also 17 armours with `armorType` and locations, 114 talents, 131 skills and 181 spells across the lores. It matches 51 Codex `wfrp_gear` rows. It needs the same d100 test, damage relative to Strength Bonus, and per-location armour. It has no bestiary and no mutations, so `wfrp_creature` and `wfrp_mutation` stay without a source.

**3.5 creatures (`vendor/tricalc-35/`, `[[races]]`).** Monster Manual II, III and IV, Fiend Folio, Libris Mortis, Draconomicon, Lords of Madness, the Books of Exalted Deeds and Vile Darkness and others carry structured size, type, subtypes, racial HD and hit die, ability adjustments, natural armor (`COMBAT.AC` NaturalArmor), DR and speed. They match 449 Codex creature and epic monster rows. A creature card like D35E's could derive BAB, hit points and saves from type and HD with 3.5 type tables. But it needs attack profiles, and those exist only in each record's `summary` prose. Only 44 tricalc records carry a structured `natural_attacks` list, and none of them is a Codex row. A converter that read the summaries would be translating prose. No public structured source for non-SRD 3.5 monster attacks was found.

**3.5 items left in tricalc.** The typed effects cover few items. 602 matched items have no typed effect at all. 211 specific magic weapons carry structured damage dice, critical range and handedness, but their enhancement bonus and powers are only in the summary. Compiling the base weapon would drop the magic, so they are tagged rather than compiled. 196 weapon and armor special abilities (`[[equipment_modifiers]]`, such as Flaming) carry only their price-equivalent `plus`. 11 matched items stop first at a speed or initiative modifier (table rows 22 and 23). `STAT.STR` ... `STAT.CHA` map to the engine's ability-score `mod` (migration/D35E_IMPORT.md "Ability scores"); `STAT.LUCK` and other non-score stats keep the tag `ability score modifier`. When the engine gains the remaining modifiers, the same mapping will re-test them. Some will then stop at a later gap, because each row is tagged only with its first. Skill modifiers are now an engine stat (`skill.<name>`, see D35E_IMPORT.md), so the 62 rows that stopped at a skill modifier were re-tested: 41 more rows convert (magic_item 10 to 50, epic_item 3 to 4 executable). Eight are refused because PCGen names a Perform specialty the engine has no skill for (rows 21 and 28). An effect entry carrying its own `condition` (the Amulet of Wordtwisting's orc-only bonus, a race match) is refused as `conditional modifier` (row 19) instead of being applied to every wearer; the rest stop at a later gap. A skill modifier the source limits to a situation is refused as `conditional modifier` too: the words after the skill's checks in the summary or in the modifier's source reason name it ("Climb checks on ice walls", "Ride checks made while riding that griffon", "Search checks to locate secret doors", "Diplomacy checks vs. good/neutral creatures"; "while worn" is not a situation). A summary that states an ability-check bonus the typed effects leave out ("+2 untyped bonus on Strength checks", Armbands of Might; Stability Weights' Strength checks against bull rush and trip) is refused, like the AC rule above, because the turn reads `check.str` and `check.dex` for escape and trip. Each modifier carries its tricalc `bonus_type` as the engine bonus type (D35E's key where D35E has the label, `D35E.bonusModifiers`, config.js:607-628), so two items of one type do not stack.

## For other converters

- tricalc also holds the Spell Compendium (859 Codex spell rows match by name), Complete Arcane, Mage, Divine and Adventurer, Tome of Battle maneuvers, Expanded and Complete Psionic powers, Magic of Incarnum soulmelds and Tome of Magic. Spells carry a structured `profile` (casting time, range, duration, save, SR, components), but their damage and effects are in `summary` prose only. Feats sometimes carry typed `modify` effects (COMBAT.AC, SAVE.*, STAT.*) that the mapping above would read.
- A tricalc row binds only within its own book folder. The `BOOKS` table in the module maps Codex book labels to folders; extend it rather than matching across books.
- Every unconverted target family returns a gap, and other families return `None`, so this converter adds no noise to families it does not cover.
