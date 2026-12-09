# PRC8 Tome of Battle import

`scripts/importers/prc8_tob.py` converts Tome of Battle maneuvers from PRC8, the Neverwinter Nights community rules pack (github.com/Jaysyn904/PRC8). PRC8 is vendored in `vendor/prc8/` at commit `0942a8bc1e1a329801bba28310e2b0af211a3c1a`. The converter reads the coded rules, not the book's prose, and uses no LLM. It reads:

- **The maneuver tables.** `2das/cls_move_crusdr.2da`, `cls_move_swdsge.2da` and `cls_move_warbld.2da` list 210 maneuvers. Each row gives the maneuver's level, discipline and type (1 stance, 2 strike, 3 counter, 4 boost, 5 other).
- **The script for each maneuver.** Each row's `RealSpellID` points to a row in `2das/spells.2da`. That row's `ImpactScript` names the NWScript file that runs the maneuver (`newspellbook/tob_*.nss`). Its `Range` marks personal maneuvers, and its `Name` string reference gives the maneuver's name in `tlk/prc8_consortium.tlk.xml`.
- **Two helper libraries.** `include/tob_inc_tobfunc.nss` and `include/prc_inc_combmove.nss`. A script's calls into them are walked like the script itself.

Every file is checked against its SHA-256 in `vendor/prc8/UPSTREAM.json` before it is read.

`prc8_tob_lib/nwscript.py` parses NWScript into a syntax tree. `prc8_tob_lib/interpret.py` walks one path through `main()` symbolically. It treats initiator level, ability modifiers and the weapon as known values from the sheet, and dice as symbols. It emits rules in the `scripts/abilities.py` effect vocabulary.

A value the engine cannot see becomes an `Unknown` that carries a reason. Examples are the target's alignment, hit points or size; an attack roll used as a number; and a flag another script reads. When an `Unknown` decides a branch, or is used as damage or as an effect, the conversion stops and records that reason. Every refused row therefore names its idiom.

## Using a converted maneuver

A sheet compiles a maneuver with explicit parameters, as it does for a D35E spell:

    rule, receipt = prc8_tob.compile_maneuver("Wyrm's Flame",
        initiator_level=15, attack=12, dice="1d8", bonus=4, critical=19, multiplier=2,
        abilities={"str": 3, "dex": 1, "con": 2, "int": 0, "wis": 2, "cha": 1})

The sheet then places `rule` under `abilities`. The receipt records the commit, the script path and the script's SHA-256. `blade_meditation=True` adds PRC's +1 save DC for Blade Meditation. `bloodclaw_master_4=True` adds PRC's +1 Tiger Claw attack for Bloodclaw Master 4. A maneuver is refused below initiator level 2 × level − 1.

`scripts/abilities.py` resolves `{"d35e": ...}` entries itself, but has no `{"prc8_tob": ...}` hook yet. This converter was not allowed to edit that shared file, so for now the sheet tooling inlines the compiled rule. Adding a hook that calls `compile_maneuver` is the one-line follow-up.

## Idiom mappings

These mappings are code that applies to every script. None of them is written for one maneuver.

| PRC8 idiom | Engine rule |
|---|---|
| Strike (type 2), or Codex "1 standard action" | `time: main`, `prepared: true` |
| Codex "1 full-round action", or a `PerformAttackRound` | adds `full_round: true` |
| Boost (Codex "1 swift action") | `time: swift`, `prepared: true`. Self modifiers last to the end of the turn when the Codex duration is "End of turn". |
| Stance (type 1, or Codex duration "Stance") | `time: initial`, fixed self modifiers until the encounter ends |
| Counter, self AC bonus for under a round | `time: before`, `when: would_hit`, `dodge_ac` (the window Zephyr Dance uses) |
| Counter, the same bonus to all three saves | `time: pre_save`, `save_bonus` |
| `PerformAttack(target, self, vfx, 0.0, nAB, nDmg, nType)` | `profile` with the sheet's weapon, `accuracy` = attack + nAB, and a damage rider of nDmg dice |
| `PerformAttackRound(...)` | `profile` with `offsets: iterative`, `once: true` |
| `if (GetLocalInt(oTarget, "PRCCombat_StruckByAttack")) {...}` | the block's effects go in the profile's `on_hit` |
| `if (!PRCMySavingThrow(SAVE, oTarget, nDC)) {...}` | the block's effects carry `save` and `dc`, with the DC computed from the script, e.g. 13 + Str |
| `PRCGetReflexAdjustedDamage(d, o, nDC)` then `EffectDamage(d, type)` | `energy` with `save: ref`, `half: true` |
| Loop over `MyFirstObjectInShape(SHAPE_SPHERE, r, loc)` with enemy filters | `energy` with `radius` and `center` (self or other, from the location) |
| Loop over `SHAPE_SPELLCONE` | `energy` with `cone` (an NWN spell cone always starts at the caster) |
| `EffectAttackIncrease/Decrease`, `EffectACIncrease/Decrease` | `mod` `accuracy`, `ac` |
| `EffectSavingThrowIncrease/Decrease` (ALL, FORT, REFLEX, WILL; untyped) | `mod` `fort`, `ref`, `will` |
| `EffectDamageIncrease(DAMAGE_BONUS_n)`, physical or untyped | `mod` `bonus` n |
| `EffectAbilityIncrease/Decrease(ABILITY_*, n)`, `EffectCurse(...)` | `mod` `str` ... `cha` (ability-score modifier, migration/D35E_IMPORT.md "Ability scores") |
| `EffectStunned` | `mod` `skip` 1 and `ac` −2, the engine's Stunning Fist stun |
| `EffectDazed` | `mod` `dazed` 1 (no actions, defenses kept) |
| `EffectConcealment(n)` | `mod` `concealment` n (the engine's concealment miss chance, `abilities.CONCEALMENT_MOD`) |
| `EffectInvisibility` normal / improved | `mod` `invisible`. Normal invisibility uses the engine group `invisibility`, which ends when its holder attacks. |
| `EffectHeal(n)` on the initiator | `heal` |
| Temporary duration on the initiator / on the opponent | until the start of its turn / through the end of the opponent's turns, in rounds of 6 seconds |
| `DAMAGE_TYPE_*` | fire, cold, acid, electricity, sonic, divine, magical, negative energy, positive energy; weapon types become one `physical` packet |

## Defaults

- **Optional extras are off.** `GetHasFeat`, `GetPRCSwitch`, `GetHasDefensiveStance` and flags other abilities set (for example `DesertFire` or `SupernalAttack`) read as absent. The converted rule is the base maneuver.
- **Short delays run in order.** A `DelayCommand` shorter than one round only staggers the animation, so its call runs in order. Longer delays are refused, except for cleanup.
- **Personal maneuvers target the initiator.** When `spells.2da` gives range `P`, `PRCGetSpellTargetObject()` is the initiator.
- **Flags must be read back.** A flag the script sets but does not read itself is read by another script. The row is refused with that flag named.
- **No partial conditions.** A condition is converted only when every part of it maps. `EffectSkillIncrease`/`EffectSkillDecrease` map to the engine's `skill.<name>` modifiers (`scripts/importers/_skill_ids.py`); shaken and dazzled are still refused as conditions, not approximated.

## What PRC8 says, taken as it stands

PRC8 is a game's implementation, and some scripts differ from the book. The converter takes each script as written, as the D35E import takes its records:

- **Rabid Bear Strike** applies its −4 AC to the target. The book applies it to the initiator.
- **Steely Strike** gives the target −4 on attacks.
- **Crushing Vise** builds an entangle effect but never applies it, so only its 4d6 bonus damage converts.
- **Inferno Blast** deals a flat 100 fire damage.
- **Four strikes deal bonus damage of type 0**, which is not a valid NWN damage type: White Raven Strike, White Raven Hammer, Strike of the Broken Shield and Irresistible Mountain Strike. They are refused as a source gap.
- **Three maneuvers point to scripts that are not in the tree**: Boulder Roll, Ghost Blade and Ghostly Defense.
- **Dazing Strike** contains a stray backtick and does not parse.

## Verification

`tests/test_import_prc8_tob.py` covers the conversion end to end:

- It checks the vendored commit and that every maneuver script parses or is a named source gap.
- It tests each idiom on a minimal script: a strike with bonus dice, an on-hit save rider with its script DC, Reflex-half area damage, the optional-extras defaults, and refusals that name their idiom.
- It checks Zephyr Dance against the reviewed adapter. The counter idiom compiles PRC8's script to the same rule as the hand-written adapter (`before`, `would_hit`, `dodge_ac` 4). That row stays with the adapter.
- It checks the Codex plug-in contract. Existing adapters keep priority, and every one of the 208 rows either converts or names its gap.
- It checks that the tables below match the converter.
- For every converted maneuver, it compiles the rule onto the hobgoblin control and plays its turn against the evoker for three seeds. Strikes are played as `main` and boosts as `swift` followed by the longsword. Logs and states must be identical on the Python reference and the Rust kernel. All 18 conversions match: the 17 new rows plus Zephyr Dance.

## Coverage

`python scripts/corpus_coverage.py`, D&D 3.5 `maneuver` family (208 rows):

| | metadata_matches_adapter | missing_full_text | prc8_tob_converted |
|---|---:|---:|---:|
| before | 17 | 191 | 0 |
| after | 17 | 174 | 17 |

Executable maneuver rows went from 17 to 34. The registry total is unchanged at 18,416 rows, and no other family moved.

Most of the remaining rows are blocked by what PRC8 runs outside the maneuver script, or by engine primitives that do not exist yet:

- **Outside the script.** Persistent area-of-effect scripts, on-hit event scripts, and flags read by the combat include.
- **Missing engine primitives.** Alignment conditions, charge, ability damage, effects on allies, speed, and stances that end when the initiator moves.

The engine primitives that would unlock the most rows are, in order:

1. alignment conditions (9)
2. charge (8)
3. ability damage (7)
4. off-hand weapon on the sheet (6)
5. PRC's trip (5)
6. effects on allies (5)
7. speed modifiers (5)

The 14 on-hit or event-script rows need a second converter, for the `tob_*_onhit` and `AOE_PER_*` scripts.

<!-- generated: python scripts/importers/prc8_tob.py --markdown -->
| Codex maneuver rows | Existing adapter | Converted | Source gap | Engine gap |
|---:|---:|---:|---:|---:|
| 208 | 17 | 17 | 34 | 140 |

| PRC8 type | Converted | Not converted |
|---|---:|---:|
| strike | 16 | 91 |
| boost | 1 | 20 |
| counter | 0 | 15 |
| stance | 0 | 44 |
| maneuver | 0 | 4 |

| Rank | Gap | Rows | Examples |
|---:|---|---:|---|
| 1 | source: effect lives in an on-hit or event script | 14 | Assassin’s Stance; Blood in the Water; Burning Blade; Clarion Call |
| 2 | needs primitive: alignment condition | 9 | Castigating Strike; Crusader’s Strike; Doom Charge; Law Bearer |
| 3 | needs primitive: persistent area-of-effect script | 9 | Aura of Tyranny; Bolstering Voice; Desert Tempest; Iron Guard’s Glare |
| 4 | needs primitive: charge | 8 | Battle Leader’s Charge; Bounding Assault; Charging Minotaur; Counter Charge |
| 5 | needs primitive: ability damage | 7 | Bloodletting Strike; Bonesplitting Strike; Drain Vitality; Hamstring Attack |
| 6 | needs sheet field: off-hand or other equipped item | 6 | Comet Throw; Dancing Mongoose; Girallon Windmill Flesh Rip; Raging Mongoose |
| 7 | needs primitive: PRC trip (touch attack, counter-trip) | 5 | Ballista Throw; Devastating Throw; Mighty Throw; Soaring Throw |
| 8 | needs primitive: effect on allies | 5 | Island of Blades; Order Forged from Chaos; Swarming Assault; Tactical Strike |
| 9 | needs primitive: speed modifier | 5 | Entangling Blade; Mountain Avalanche; Press the Advantage; Step of the Dancing Moth |
| 10 | needs primitive: stance ends when the initiator moves | 5 | Absolute Steel Stance; Child of Shadow; Dancing Blade Form; Roots of the Mountain |
| 11 | needs primitive: opposed attack roll | 4 | Fool’s Strike; Hydra Slaying Strike; Manticore Parry; Scorpion Parry |
| 12 | needs primitive: rider that ignores damage reduction | 4 | Ancient Mountain Hammer; Elder Mountain Hammer; Foehammer; Mountain Hammer |
| 13 | needs primitive: skill check against opponent AC | 4 | Claw at the Moon; Death From Above; Feral Death Blow; Soaring Raptor Strike |
| 14 | needs primitive: teleport or reposition | 4 | Leaping Flame; Shadow Blink; Shadow Jaunt; Shadow Stride |
| 15 | needs primitive: touch attack roll as a value | 4 | Fan the Flames; Hand of Death; Shadow Garrote; Shadow Noose |
| 16 | needs sheet field: class level | 4 | Hunter’s Sense; Leaping Dragon Stance; Prey on the Weak; Wolverine Stance |
| 17 | source: bonus damage of unnamed type | 4 | Irresistible Mountain Strike; Strike of the Broken Shield; White Raven Hammer; White Raven Strike |
| 18 | source: effect lives in another script keyed on the maneuver | 4 | Aura of Triumph; Balance on the Sky; Crushing Weight of the Mountain; Stance of Alacrity |
| 19 | source: flag read by another script | 4 | Aura of Chaos; Aura of Perfect Order; Bonecrusher; Burning Brand |
| 20 | needs primitive: creature size condition | 3 | Death Mark; Swooping Dragon Strike; Wolf Climbs the Mountain |
| 21 | needs primitive: damage reduction grant | 3 | Adamantine Bones; Iron Bones; Stone Bones |
| 22 | needs primitive: hit point condition | 3 | Finishing Move; Fountain of Blood; Iron Heart Endurance |
| 23 | needs primitive: immediate-action trigger for this effect | 3 | Lightning Recovery; Rapid Counter; Shield Block |
| 24 | needs primitive: immunity grant | 3 | Dance of the Spider; Rising Phoenix; Step of the Wind |
| 25 | source: impact script missing from the vendored tree | 3 | Boulder Roll; Ghost Blade; Ghostly Defense |
| 26 | needs primitive: attack every adjacent enemy | 2 | Adamantine Hurricane; Mithral Tornado |
| 27 | needs primitive: creature type condition | 2 | Five-Shadow Creeping Ice Enervation Strike; Stone Dragon’s Fury |
| 28 | needs primitive: distance condition | 2 | Mirrored Pursuit; Stalking Shadow |
| 29 | needs primitive: effect against one creature size | 2 | Giant Killing Style; Stonefoot Stance |
| 30 | needs primitive: forced action | 2 | Covering Strike; Douse the Flames |
| 31 | needs primitive: miss chance on own attacks | 2 | Clinging Shadow Strike; Obscuring Shadow Veil |
| 32 | needs primitive: opponent immunity check | 2 | Death in the Dark; Flesh Ripper |
| 33 | needs primitive: time stop | 2 | Moment of Alacrity; White Raven Tactics |
| 34 | needs primitive: timed damage rider | 2 | Exorcism of Steel; Fiery Assault |
| 35 | needs sheet field: skill ranks | 2 | Baffling Defense; Flame’s Blessing |
| 36 | source: delayed call | 2 | Firesnake; Lingering Inferno |
| 37 | needs primitive: PRC disarm attempt | 1 | Disarming Strike |
| 38 | needs primitive: area modifier or condition | 1 | Scything Blade |
| 39 | needs primitive: attack bonus as a value | 1 | Lightning Throw |
| 40 | needs primitive: attack by another creature | 1 | Feigned Opening |
| 41 | needs primitive: attack count as a value | 1 | Time Stands Still |
| 42 | needs primitive: attack roll as a value | 1 | Shadow Blade Technique |
| 43 | needs primitive: bull rush | 1 | Colossus Strike |
| 44 | needs primitive: condition dazzled | 1 | Blistering Flourish |
| 45 | needs primitive: condition on an active effect | 1 | Lion’s Roar |
| 46 | needs primitive: condition shaken | 1 | Daunting Strike |
| 47 | needs primitive: condition slowed | 1 | Overwhelming Mountain Strike |
| 48 | needs primitive: effect placed at a location | 1 | Distracting Ember |
| 49 | needs primitive: energy resistance grant | 1 | Supreme Blade Parry |
| 50 | needs primitive: flanking condition | 1 | Flanking Maneuver |
| 51 | needs primitive: follow-up attack on a hit | 1 | Avalanche of Blades |
| 52 | needs primitive: incorporeal state | 1 | One With Shadow |
| 53 | needs primitive: jump or reposition | 1 | Sudden Leap |
| 54 | needs primitive: knock prone | 1 | Earthstrike Quake |
| 55 | needs primitive: negative levels | 1 | Enervating Shadow Strike |
| 56 | needs primitive: paralysis | 1 | Stone Vise |
| 57 | needs primitive: shield bash | 1 | Shield Counter |
| 58 | needs primitive: vision grant | 1 | Hearing the Air |
| 59 | source: calls DoTransposition | 1 | Clever Positioning |
| 60 | source: script does not parse | 1 | Dazing Strike |
| 61 | source: validity of Unknown | 1 | Stalker in the Night |

Converted: Cloak of Deception, Crushing Vise, Disrupting Blow, Divine Surge, Dragon’s Flame, Flashing Sun, Greater Divine Surge, Hatchling’s Flame, Inferno Blast, Leading the Attack, Rabid Bear Strike, Rabid Wolf Strike, Ring of Fire, Steely Strike, Strike of Perfect Clarity, Vanguard Strike, Wyrm’s Flame.
<!-- end generated -->
