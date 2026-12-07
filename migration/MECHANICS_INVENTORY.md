# Campaign mechanics inventory

Swept 7 December 2026 against `main` at 17ad79a. This closes the Milestone 0 inventory criterion. It sits beside the generated [dependency inventory](INVENTORY.md) and the [character inventory](CHARACTER_INVENTORY.md). It does not replace them.

Each row records the following:

- **Where:** the location, as a file and line on that commit.
- **Kind:** **hardcoded** means the rule is constants or code. **Data** means the rule is read from a sheet, a compiled rule, a scene or a pins file.
- **Depends on:** the external data the rule needs.
- **Owner:** **Py** is the Python reference. **Rs** is the Rust kernel. **Both** means the kernel turn runs it and Python parity tests exist. **Skill** means it is plugin prose only, with no engine code.
- **Tests:** the tests that cover it.
- **Gap or bottleneck:** what is missing or slow.

**GAP** marks something absent. Nothing in this inventory resolves an owner ruling. Rulings are cited by line of [GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md).

Plugin skills are cited as `skill/<name>/<file>:line`. That is short for `C:\Users\Chad\.claude\plugins\marketplaces\baen-campaign-atlas\plugins\new-path\skills\`. They are outside Git, and no text from them is reproduced here. The private Retsu journal and the source books appear only as SHA-256 receipts.

## Cross-cutting findings

1. **The plugin ships a stale combat engine.** `skill/surface-campaign-master-gm/SKILL.md:244` tells the GM to resolve every round with the skill's own `scripts/fused_round.py`. That copy has 846 lines, SHA prefix `17767bb0ee87`. The repository's [fused_round.py](../scripts/fused_round.py) has 1241 lines, SHA prefix `4c30e22b5c84`. The skill copy has none of the following: the Part IX critical consequence, the anatomy reroll, critical turn loss and `select_defense`. `skill_check.py` has also diverged: the skill copy has 463 lines and the repository copy has 498. `personality_roll.py` is identical in both. Live play therefore does not run the engine documented here.
2. **The kernel fails closed.** The Rust turn refuses any state, actor or declaration key outside its slice, and returns `unsupported(...)`. The key lists are `STATE_KEYS` ([turn.rs:61](../native/src/turn.rs#L62)), `ACTOR_KEYS` ([turn.rs:226](../native/src/turn.rs#L226)), `DECLARATIONS` ([turn.rs:230](../native/src/turn.rs#L230)) and `SUPPORTED_DECLARATIONS` ([turn.rs:255](../native/src/turn.rs#L255)). It accepts only rosters of two to four creatures ([turn.rs:602](../native/src/turn.rs#L602)). Every "Py only" row below is unsupported on the kernel turn.
3. **Live play still depends on campaign state in Notion.** Sheets, resets, artifacts, the perception databases, threads and the World-Move register are all read from Notion pages, and some are pinned by receipts. No engine component owns campaign time, as [RESOURCE_RESETS.md:39](RESOURCE_RESETS.md) records.

## Bottlenecks measured

Measured 7 December 2026 with `python migration/benchmark.py --count 100 --repeats 3`, on Windows AMD64 with Python 3.13.4. Prepared sheets are reused.

| Profile | Fights per second | Baseline (Linux, 3.12) | Endpoint digest |
|---|---:|---:|---|
| measured | 15.61 | 39.25 | `6d6a8605eb1b` |
| open | 64.36 | 152.92 | `22f5ad718c86`, unchanged |
| bound | 44.71 | 120.98 | `7e31fd05d29c` |

The machines differ, so the absolute rates are not comparable. The measured and bound digests moved because the rules have changed since [baseline.json](baseline.json) was recorded.

A cProfile run over 20 seeds attributes the costs as follows:

- **Per-fight setup copies.** Every `copy.deepcopy` call in the fight loop comes from `roster.start` ([roster.py:117](../scripts/roster.py#L117)). That function copies the compiled sheets, actors and zones at lines 118, 120 and 404, for 0.97 s per 20 fights. That is 28% of measured time and 78% of open time. The per-step copies (`roster.step`, [roster.py:2196](../scripts/roster.py#L2196); `abilities.step`, [abilities.py:3226](../scripts/abilities.py#L3226)) are not on the pit path. The pit mutates state in place.
- **The HP-alias override.** `Body.__getattribute__` ([roster.py:19](../scripts/roster.py#L19)) is called 541,325 times in 20 measured fights, against 51,716 for open. It is the top exclusive cost in the measured profile, at 2.74 s over 300 fights.
- **The kernel bridge.** It is a persistent subprocess with one JSON round trip per transition ([kernel_bridge.py:18](../scripts/kernel_bridge.py#L18)). `migration/compare_pits.py <kernel> --count 10` exchanged 2,419 checkpoints in measured mode and took 7.7 s for all three modes. The kernel also re-parses the full state on every call ([main.rs:51](../native/src/main.rs#L51)). No Rust-only throughput has been measured yet, because Python drives every turn.

The `roster.observation` and `roster.awareness` helpers ([roster.py:2159](../scripts/roster.py#L2159), [2183](../scripts/roster.py#L2183)) deep-copy the whole state on each call. They are not on the pit path, but they will be on any policy that respects observation.

## Hybrid actions

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Turn loop: start, swift, main and end windows, lost turn | [abilities.py:3046](../scripts/abilities.py#L3046), [roster.py:1754](../scripts/roster.py#L1754); [turn.rs:1733](../native/src/turn.rs#L1733), [2037](../native/src/turn.rs#L2037) | Hardcoded order; rules from compiled sheets | Sheet JSON | Both | [test_native_turn.py](../tests/test_native_turn.py) `KernelTurn`; [test_native_combat.py](../tests/test_native_combat.py) `FullCombat` | Kernel limited to 2–4 creatures |
| Initiative clock and checkpoint | [initiative.py:4](../scripts/initiative.py#L4); [main.rs:56](../native/src/main.rs#L56) | Hardcoded | none | Both | [test_native_scheduler.py](../tests/test_native_scheduler.py), [test_initiative.py](../tests/test_initiative.py) | — |
| Declaration set | [roster.py:1757](../scripts/roster.py#L1757) (23 keys); [turn.rs:230](../native/src/turn.rs#L230), [255](../native/src/turn.rs#L255) | Hardcoded | none | Both, partial | `test_unsupported_steps_are_explicit` | The kernel refuses toward, stride, shadow, exit, dodge_target, flanking, purge_group and note_scent |
| Swift and move/main payment, swift debt | [abilities.py:81](../scripts/abilities.py#L81), [118](../scripts/abilities.py#L118); [transitions.rs:513](../native/src/transitions.rs#L513), [565](../native/src/transitions.rs#L565) | Hardcoded | none | Both | `test_native_combat.Contract` | — |
| Full round, full attack, iteratives | [roster.py:1790](../scripts/roster.py#L1790), [abilities.py:1764](../scripts/abilities.py#L1764); [turn.rs:1752](../native/src/turn.rs#L1752), [4018](../native/src/turn.rs#L4018) | Data: a rule flag and BAB | Sheet | Both | `FullCombat` | — |
| Movement, 5 ft step, withdraw | [roster.py:1026](../scripts/roster.py#L1026), [1125](../scripts/roster.py#L1125); [turn.rs:2325](../native/src/turn.rs#L2325), [2356](../native/src/turn.rs#L2356) | Hardcoded (PH p.143) | Scene positions | Both | `KernelMovement`; `test_withdrawal_protects_only_the_starting_square` | — |
| Tumble, including accelerated | [roster.py:1428](../scripts/roster.py#L1428); [turn.rs:5083](../native/src/turn.rs#L5083) | Hardcoded DC; bonus from the sheet | Sheet Tumble total; [DATED_SHEETS.md](DATED_SHEETS.md) has two conflicting tables | Both | [test_qualification_tactics.py](../tests/test_qualification_tactics.py) Tumble cases | Non-integer totals are refused |
| Power Attack | [abilities.py:38](../scripts/abilities.py#L38), [272](../scripts/abilities.py#L272); [turn.rs:1929](../native/src/turn.rs#L1929) | Factor table hardcoded; cap from the dated sheet | Feat receipt | Both | Qualification and kernel Power Attack scenes | Talon category: ruling l.22 |
| Combat Expertise | [abilities.py:3120](../scripts/abilities.py#L3120); [turn.rs:1905](../native/src/turn.rs#L1905) | Hardcoded | Feat receipt | Both | `test_expertise_in_live_exchange` | Duration flagged for review ([FEAT_DECLARATIONS.md](FEAT_DECLARATIONS.md) l.13) |
| Cleave and Great Cleave | [roster.py:807](../scripts/roster.py#L807); [turn.rs:5183](../native/src/turn.rs#L5183) | Hardcoded | Feat receipts | Both | Qualification Cleave cases | Non-HP incapacitation and discretionary targets open |
| Flurry | [abilities.py:322](../scripts/abilities.py#L322), [2864](../scripts/abilities.py#L2864); [turn.rs:4790](../native/src/turn.rs#L4790) | Template with sheet parameters | Sheet | Both | [test_catalog.py](../tests/test_catalog.py) `test_flurry` | — |
| Spellcasting and Concentration | [roster.py:445](../scripts/roster.py#L445); [turn.rs:2181](../native/src/turn.rs#L2181) | Hardcoded DC | [combat_spell_pins.json](../scripts/combat_spell_pins.json) | Both | `KernelSpellInterruption` | Area spells refused on the kernel |
| Disarm, trip, staggered limit | [roster.py:1912](../scripts/roster.py#L1912), [946](../scripts/roster.py#L946); [turn.rs:4968](../native/src/turn.rs#L4968), [2372](../native/src/turn.rs#L2372) | Hardcoded; data from disarm profiles | Feat receipts | Both | [test_weapon_disarm.py](../tests/test_weapon_disarm.py), [test_native_pit.py](../tests/test_native_pit.py) | In-iterative substitution open |
| GURPS/WFRP stances, deceptive attack, multi-threat | [fused_round.py:144](../scripts/fused_round.py#L144), [374](../scripts/fused_round.py#L374), [496](../scripts/fused_round.py#L496) | Hardcoded; non-All-Out numbers unsourced ([fused_round.py:139](../scripts/fused_round.py#L139)) | Notion Talent Catalog | Py (`fused_round`) | [test_shared_encounter.py](../tests/test_shared_encounter.py) `test_stance` | **GAP:** the roster has no stance declaration |
| Total defense, fighting defensively, charge, delay, coup de grace | Rows only in [skill_check.py:226](../scripts/skill_check.py#L226) `ACTIONS_TABLE` | Table | PH pp.133–160 | none | none | **GAP:** not declarations |
| Hybrid action-economy mapping | `skill/hybrid-35e-conversion/SKILL.md:93`; `skill/surface-campaign-master-gm/SKILL.md:236` | Prose | Notion | Skill | none | **GAP:** not in the engine |

## Reactions

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Windows (before, miss, hurt, save, pre_save, targeted), budget, borrowing the next swift | [abilities.py:24](../scripts/abilities.py#L24), [81](../scripts/abilities.py#L81); [transitions.rs:211](../native/src/transitions.rs#L211), [513](../native/src/transitions.rs#L513) | Hardcoded; count from sheet | Sheet | Both | `Contract`; [test_roster.py](../tests/test_roster.py) `test_no_shared_reaction_budget` | **GAP:** no immediate-action category separate from the windows |
| Choice, legality, primary and additional hurt | [abilities.py:1801](../scripts/abilities.py#L1801), [2028](../scripts/abilities.py#L2028); [transitions.rs:674](../native/src/transitions.rs#L674), [699](../native/src/transitions.rs#L699) | Data: policy order | Sheet card | Both | `Contract`; [test_arik_abilities_live.py](../tests/test_arik_abilities_live.py) `Afterimage` | — |
| Wall of Blades, Pearl, Iron Heart, Legendary Resistance, deflect | [abilities.py:342](../scripts/abilities.py#L342), [2186](../scripts/abilities.py#L2186), [2227](../scripts/abilities.py#L2227); [turn.rs:4097](../native/src/turn.rs#L4097) | Built-ins | Codex binding; pools | Both | [test_wall_and_pearl.py](../tests/test_wall_and_pearl.py), [test_diamond_mind.py](../tests/test_diamond_mind.py) | Kernel refuses reserved saves ([turn.rs:3303](../native/src/turn.rs#L3303)) |
| Ready: declaration and interrupt | [roster.py:1814](../scripts/roster.py#L1814), [1655](../scripts/roster.py#L1655); [turn.rs:2284](../native/src/turn.rs#L2284), [2881](../native/src/turn.rs#L2881) | Hardcoded | none | Both | [test_live_ready.py](../tests/test_live_ready.py); `KernelInterrupt`; [test_control_fixtures.py](../tests/test_control_fixtures.py) | Array or object triggers refused; which transitions consume Ready: ruling l.8 |
| Opportunity budget, Combat Reflexes, movement AoO, Mobility | [roster.py:1290](../scripts/roster.py#L1290), [abilities.py:1582](../scripts/abilities.py#L1582); [turn.rs:2709](../native/src/turn.rs#L2709), [transitions.rs:620](../native/src/transitions.rs#L620) | Hardcoded | Qualification receipts | Both | Qualification AoO cases; `KernelMovement` | Occupied spaces, reach change and cover open ([OPPORTUNITY_ATTACKS.md](OPPORTUNITY_ATTACKS.md) l.34) |
| Provoking actions | [roster.py:1531](../scripts/roster.py#L1531), [abilities.py:41](../scripts/abilities.py#L41); [turn.rs:215](../native/src/turn.rs#L215) | Pinned PH action-table rows | `ACTIONS_TABLE` SHA | Both | Qualification provoke cases; [test_pit.py](../tests/test_pit.py) | Six rows wired |
| Precise Shot | [abilities.py:2723](../scripts/abilities.py#L2723); [turn.rs:4350](../native/src/turn.rs#L4350) unsupported | Hardcoded | Feat receipt | Py | Qualification l.1532 | Ruling l.24 |
| Lightning Parry | Constant only, [fused_round.py:166](../scripts/fused_round.py#L166) | — | Notion Talent Catalog | none | none | **GAP:** defined, never used |

## Defenses

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Attack roll and AC build-up (touch, Dex denial, prone, stun) | [fused_round.py:289](../scripts/fused_round.py#L289), [abilities.py:2509](../scripts/abilities.py#L2509); [transitions.rs:465](../native/src/transitions.rs#L465), [turn.rs:4292](../native/src/turn.rs#L4292) | Hardcoded ±4; card fields | Sheet `ac`, `touch` | Both | `test_native_combat`; [test_diamond_strikes.py](../tests/test_diamond_strikes.py) | — |
| 3.5 bonus-type stacking | [character_state.py:59](../scripts/character_state.py#L59) | Hardcoded | none | Py standalone | Selftest only | Not wired into combat |
| Hybrid Dodge basis; missing is not zero | [sheets.py:556](../scripts/sheets.py#L556), [abilities.py:2605](../scripts/abilities.py#L2605); [turn.rs:4500](../native/src/turn.rs#L4500) | Data plus derivation | Sheet | Both | [test_hybrid_dodge.py](../tests/test_hybrid_dodge.py) | Converted-creature Dodge: ruling l.26–28; kernel refuses `dodge_override` |
| Parry, repeat penalty, spare defense | [sheets.py:561](../scripts/sheets.py#L561), [fused_round.py:250](../scripts/fused_round.py#L250); [transitions.rs:375](../native/src/transitions.rs#L375) | Hardcoded formula | Sheet | Both | [test_transitions.py](../tests/test_transitions.py); [test_surface.py](../tests/test_surface.py) | Arik unarmed Parry: ruling l.24; Patient Defense: ruling l.5 |
| Block | Label only, [fused_round.py:370](../scripts/fused_round.py#L370) | — | — | none | none | **GAP:** only Parry or Dodge is ever selected |
| Gate, deceptive target, 3d6 contest | [fused_round.py:262](../scripts/fused_round.py#L262), [269](../scripts/fused_round.py#L269), [492](../scripts/fused_round.py#L492); [transitions.rs:362](../native/src/transitions.rs#L362), [430](../native/src/transitions.rs#L430), [441](../native/src/transitions.rs#L441) | Hardcoded | none | Both | `test_transitions` | Kernel turn never uses halve/limits (dragon replay only) |
| DR before the multiplier | [fused_round.py:309](../scripts/fused_round.py#L309); [transitions.rs:496](../native/src/transitions.rs#L496) | Hardcoded; value from sheet | Importer matches only `DR n/—` ([sheets.py:208](../scripts/sheets.py#L208)) | Both | `test_native_combat` | **GAP:** no DR/magic or typed DR |
| Energy resistance, spell resistance | [abilities.py:2292](../scripts/abilities.py#L2292), [2331](../scripts/abilities.py#L2331); [turn.rs:3796](../native/src/turn.rs#L3796), [3886](../native/src/turn.rs#L3886) | Data | Sheet `resistance`, `sr` | Both | [test_combat_spells.py](../tests/test_combat_spells.py) | Assessed resistances refused on the kernel |
| Saves and evasion | [abilities.py:2175](../scripts/abilities.py#L2175), [179](../scripts/abilities.py#L179); [turn.rs:4080](../native/src/turn.rs#L4080), [transitions.rs:640](../native/src/transitions.rs#L640) | Data | Sheet `saves` | Both | `test_diamond_mind`; [test_openings.py](../tests/test_openings.py); `test_catalog` `test_evasion` | Save-band conversion is skill prose (`skill/hybrid-35e-conversion/SKILL.md:42`) |
| Concealment and miss chance, Blind-Fight | [roster.py:521](../scripts/roster.py#L521), [abilities.py:2741](../scripts/abilities.py#L2741); [turn.rs:4475](../native/src/turn.rs#L4475) phase only | Hardcoded percentages | [srd_sensing_pins.json](../scripts/srd_sensing_pins.json) | Py (phase is Both) | `test_pinpointed_target_is_attacked_through_total_concealment`; `test_independent_concealment` | **GAP** on the kernel ([turn.rs:89](../native/src/turn.rs#L89)) |
| Flat-footed, prone | [roster.py:131](../scripts/roster.py#L131), [abilities.py:2540](../scripts/abilities.py#L2540); [turn.rs:4321](../native/src/turn.rs#L4321) | Hardcoded | Scene flag | Both | `test_trip_and_prone_replay`; qualification flat-footed cases | Flat-footed before the first turn is a declaration (checklist). **GAP:** no −4 for attacking while prone |

## Anatomy and critical injuries

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Hit location d10 and missing-anatomy reroll | [fused_round.py:173](../scripts/fused_round.py#L173), [234](../scripts/fused_round.py#L234); [transitions.rs:416](../native/src/transitions.rs#L416) | Hardcoded table | none | Both (transition) | `test_transitions` | Kernel turn refuses `no_head`, `no_neck`, `no_brain`, `critical_immune` and `is_mob` ([turn.rs:1314](../native/src/turn.rs#L1314)) |
| Critical trigger and severity d6 | [fused_round.py:181](../scripts/fused_round.py#L181), [766](../scripts/fused_round.py#L766); [turn.rs:261](../native/src/turn.rs#L261), [5277](../native/src/turn.rs#L5277) | Hardcoded | Notion Talent Catalog (comments) | Both | `test_wounds_trace_from_kernel_events` | Kernel hardcodes `strike_to_injure_bonus: 0` ([turn.rs:5318](../native/src/turn.rs#L5318)); targeted strikes Py only |
| Part IX consequence, crippling | [fused_round.py:194](../scripts/fused_round.py#L194), [204](../scripts/fused_round.py#L204); [critical.rs:24](../native/src/critical.rs#L24) | Hardcoded | none | Both | `test_transitions`; [test_precedents.py](../tests/test_precedents.py) `test_storm_critical` | "Lethal" is a note only. **GAP:** no half speed for a crippled leg; no dismemberment |
| Critical turn loss and expiry | [fused_round.py:444](../scripts/fused_round.py#L444); [transitions.rs:396](../native/src/transitions.rs#L396), [turn.rs:5291](../native/src/turn.rs#L5291) | Hardcoded | none | Both | `test_lost_turn_matches_the_reference` | — |
| Injury packets, nonlethal, staggered, unconscious | [fused_round.py:403](../scripts/fused_round.py#L403), [413](../scripts/fused_round.py#L413); [transitions.rs:295](../native/src/transitions.rs#L295) | Hardcoded | none | Both | [test_shared_encounter.py](../tests/test_shared_encounter.py); `test_staggered_movement_matches` | — |
| Defeat at 0 HP, survival pool | [abilities.py:1719](../scripts/abilities.py#L1719), [2116](../scripts/abilities.py#L2116); [turn.rs:4131](../native/src/turn.rs#L4131) | Data: pool | Arik sheet receipt; [SURVIVAL_ORDERING.md](SURVIVAL_ORDERING.md) | Both | [test_characters.py](../tests/test_characters.py) `test_immortal_essence_is_a_sourced_base_survival` | **GAP:** no dying, death, HT checks, major wounds or bleeding. The disabled/dying track exists only in standalone [combat_registry.py:150](../scripts/combat_registry.py#L150) |
| Death Throes | [roster.py:2024](../scripts/roster.py#L2024), [abilities.py:2129](../scripts/abilities.py#L2129); [turn.rs:4147](../native/src/turn.rs#L4147) omission only | Data plus a scene binding | Arik sheet receipt | Py | [test_scene.py](../tests/test_scene.py) Death Throes cases; `test_pit` | Ruling l.18; [DEATH_THROES.md](DEATH_THROES.md) |
| Stun duration and delay | [abilities.py:2915](../scripts/abilities.py#L2915), [roster.py:2218](../scripts/roster.py#L2218); [turn.rs:4849](../native/src/turn.rs#L4849) | Option flags | Sheet immunities | Both; duration options Py | Qualification stun cases | Ruling l.16; [STUN_DURATION.md](STUN_DURATION.md) |
| GURPS thresholds, shock, major wound, knockdown, posture | [gurps_conditions.py:74](../scripts/gurps_conditions.py#L74) | Hardcoded (B419–B551) | Basic Set page cites | Py reference | Selftest only | **GAP:** not consumed by the resolver |
| 3.5 condition glossary | [conditions.py:41](../scripts/conditions.py#L41) | Hardcoded | DMG pp.300–301 | Py reference | Selftest only | Text lookup only; enforces nothing |

## Transformations

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Form schema | [abilities.py:1145](../scripts/abilities.py#L1145); [turn.rs:209](../native/src/turn.rs#L209), [800](../native/src/turn.rs#L800) | Data | Sheet | Both | `test_form_loss_and_replacement`; `test_all_form_attack_and_guard_windows` | Unknown form keys are unsupported on the kernel |
| Change, loss mapping, `switch_hp` threshold | [abilities.py:1740](../scripts/abilities.py#L1740), [3160](../scripts/abilities.py#L3160); [turn.rs:2571](../native/src/turn.rs#L2571) | Data | Sheet | Both | `test_surface` `test_loss_then_choice`, `test_threshold` | — |
| Form-gated abilities, defenses, recovery, mobility | [abilities.py:1305](../scripts/abilities.py#L1305), [2607](../scripts/abilities.py#L2607), [3072](../scripts/abilities.py#L3072); [roster.py:980](../scripts/roster.py#L980); [turn.rs:1838](../native/src/turn.rs#L1838) | Data | Sheet | Both, except mobility (Py) | `FormFamilies`; [ARIK_ABILITIES.md](ARIK_ABILITIES.md) | Storm Form through disarm: ruling l.7 |
| Equipment cost of a form change | [abilities.py:2971](../scripts/abilities.py#L2971); [turn.rs:2606](../native/src/turn.rs#L2606) | Data plus receipts | Ownership receipts | Both | `test_quick_draw_and_stow_use_live_action_economy` | Supernatural transformation cost not established ([EQUIPMENT_TRANSITIONS.md](EQUIPMENT_TRANSITIONS.md) l.14) |
| Arik form set and conditional 312 HP profile | [surface.py:85](../examples/characters/surface.py#L85), [106](../examples/characters/surface.py#L106); [pit.py:148](../examples/characters/pit.py#L148) | Hardcoded fixture literals | Arik sheet | Py fixtures | `test_surface` `test_scenarios`; `test_pit` | **GAP:** no runtime switch between 232 and 312 HP ([MECHANICS_COVERAGE.md](MECHANICS_COVERAGE.md)) |
| Abyssal Sovereignty expiry | [abilities.py:1732](../scripts/abilities.py#L1732); [turn.rs:1547](../native/src/turn.rs#L1547) | Hardcoded fatigue stat | Arik sheet | Both | `AbyssalSovereignty`; `test_immunity_and_expiry` | — |
| Mask of Varn overlay | [arik-mask-of-varn-worn.json](../examples/characters/arik-mask-of-varn-worn.json); [abilities.py:946](../scripts/abilities.py#L946) | Data plus receipt | Receipt | Py | `test_mask_of_varn_worn_overlay_is_conditional_and_source_bound` | No don/doff action ([CONDITIONAL_ATTRIBUTES.md](CONDITIONAL_ATTRIBUTES.md)) |
| Bankai (historical) | [bankai.py:27](../examples/roster/bankai.py#L27) | Hardcoded | Private journal, receipt only | Py replay | [test_history_checks.py](../tests/test_history_checks.py) | **GAP:** a replay HP reconstruction, not a form |
| General polymorph or shapechange | [character_state.py:81](../scripts/character_state.py#L81) has buffs only | — | — | none | none | **GAP** |

## Shared bodies

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| `shared_hp`: one HP track aliased across actors | [roster.py:357](../scripts/roster.py#L357), [428](../scripts/roster.py#L428), [19](../scripts/roster.py#L19) | Data (actor key) | none | Both | `test_roster` `test_link`, `test_shared_defeat`; `test_native_turn` `KernelSharedBody` | Kernel parity (7 December 2026), including the round-nine volley; the alias is the measured hot spot above |
| `shared_pools` | [roster.py:365](../scripts/roster.py#L365), [471](../scripts/roster.py#L471) | Data | none | Both | `test_shared_pool_spent_before_trigger`; `test_native_turn` `KernelSharedBody` | Kernel parity (7 December 2026) |
| Separate initiative and reaction budgets per body | [initiative.py](../scripts/initiative.py); [rehearsal.py:176](../examples/roster/rehearsal.py#L176) | Data | none | Both (scheduler) | `test_rehearsal`; `test_no_shared_reaction_budget` | **GAP:** no control swap or possession |
| Dream knowledge via the HP owner | [roster.py:785](../scripts/roster.py#L785) | Hardcoded | none | Py | `test_aspect_sees_condition_but_owns_no_dream` | — |
| Arik and Aspect rehearsal | [rehearsal.py:95](../examples/roster/rehearsal.py#L95), [replay.py:45](../examples/roster/replay.py#L45); [scene.json](../examples/roster/scene.json) | Hardcoded | Private Retsu journal (`NEW_PATH_RETSU_JOURNAL`) | Py | `test_combat_log` `Retsu` (skipped without the journal) | Retsu's sense of the Aspect: ruling l.10–11 |
| Aspect autonomy | [ABILITY_AND_TACTICS.md](ABILITY_AND_TACTICS.md) l.74 | — | — | none | none | **GAP** |

## Persistence

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Clock checkpoint and retained dice tape | [main.rs:11](../native/src/main.rs#L11), [107](../native/src/main.rs#L107); [kernel_bridge.py:36](../scripts/kernel_bridge.py#L36) | Hardcoded protocol | none | Both | `test_native_scheduler`; `test_roster` `test_tape_error_is_transactional` | Full-state clone per call ([main.rs:51](../native/src/main.rs#L51)) |
| Transactional step and JSON resume | [roster.py:2195](../scripts/roster.py#L2195), [abilities.py:3220](../scripts/abilities.py#L3220); [turn.rs:497](../native/src/turn.rs#L497) | Hardcoded | none | Both | `test_resume`; `test_resume_and_expiry`; `test_critical_persists_in_json` | Whole-state deepcopy per step |
| Round, turn and encounter resets | [abilities.py:154](../scripts/abilities.py#L154); [transitions.rs:603](../native/src/transitions.rs#L603) | Data: pool `reset` | none | Both | [test_arik_resets.py](../tests/test_arik_resets.py) | — |
| Daily resets and cross-session pool carry | [resource_state.py:19](../scripts/resource_state.py#L19); [surface.py:45](../examples/characters/surface.py#L45) | Data | Notion dated sheet plus receipts ([arik-reset-sources.json](../examples/characters/arik-reset-sources.json)) | Py | [test_resource_state.py](../tests/test_resource_state.py) | **GAP:** no elapsed-time owner, so no automatic rest ([RESOURCE_RESETS.md](RESOURCE_RESETS.md) l.39) |
| Standalone sheet and buff tracker | [character_state.py:209](../scripts/character_state.py#L209), [554](../scripts/character_state.py#L554) | Hardcoded 3.5 tables | `*.character.json` mirror of Notion | Py | Selftest only | Not wired to `resource_state` |
| Dated sheets and overlays | [sheets.py:287](../scripts/sheets.py#L287), [characters.py:23](../scripts/characters.py#L23) | Data | Notion dated pages plus receipts | Py | `test_overlay_preserves_inventory` | Earlier dates need their own sheets ([DATED_SHEETS.md](DATED_SHEETS.md)) |
| Resume card, session open, deferred dice | [resume_card.py:109](../scripts/resume_card.py#L109), [session_open.py:343](../scripts/session_open.py#L343), [deferred_dice.py:102](../scripts/deferred_dice.py#L102) | Hardcoded | Notion page IDs; [threads.json](../scripts/threads.json) | Py, with skill interpretation | [test_resume_card.py](../tests/test_resume_card.py); others selftest only | Resume card checks structure, not facts |
| Combat log and replay | [combat_log.py:181](../scripts/combat_log.py#L181), [event_trace.py:13](../scripts/event_trace.py#L13) | Hardcoded format | Committed samples in [combat_log/](combat_log/) | Py, recording kernel turns | [test_combat_log.py](../tests/test_combat_log.py) | — |
| Private journal and dragon replays | [replay_journal.py:99](../scripts/replay_journal.py#L99), [replay_dragon.py:25](../scripts/replay_dragon.py#L25) | Data | Private journal receipt; frozen checkout 5ecbbed | Py | `Retsu` (skipped in CI) | Dragon checkout not local ([COMBAT_LOG.md](COMBAT_LOG.md)) |

## Equipment

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Carried-item inventory | [abilities.py:851](../scripts/abilities.py#L851); [arik.json](../examples/characters/arik.json) | Data | Notion rows plus receipts | Py, not executable | `test_carried_inventory_is_non_executable_and_fail_closed` | Possession grants nothing ([CARRIED_ITEMS.md](CARRIED_ITEMS.md)) |
| Draw, stow, Quick Draw | [abilities.py:2970](../scripts/abilities.py#L2970); [turn.rs:2606](../native/src/turn.rs#L2606) | Data plus PH receipts | Ownership receipts | Both | Qualification Quick Draw cases | Scabbard and hand occupancy unsourced; ready/bonus timing: ruling l.8 |
| Dropped items and retrieval | [roster.py:1228](../scripts/roster.py#L1228); [turn.rs:2496](../native/src/turn.rs#L2496) | Hardcoded | none | Both | `test_dropped_items_replay`; `test_dropped_tempest` | The controller never chooses to drop |
| Disarm profiles | [roster.py:1912](../scripts/roster.py#L1912); [turn.rs:4933](../native/src/turn.rs#L4933) | Data | Feat receipt | Both | `test_weapon_disarm` | Ruling l.7 |
| Quicksilver retrieval | [roster.py:1245](../scripts/roster.py#L1245), [codex_bindings.py:27](../scripts/codex_bindings.py#L27) | Data (Codex) | Codex export | Py | [test_quicksilver_equipment.py](../tests/test_quicksilver_equipment.py) | — |
| Weapon profile categories | [abilities.py:275](../scripts/abilities.py#L275); [turn.rs:4241](../native/src/turn.rs#L4241) | Data per profile | none | Both | Power Attack scenes | Rulings l.22 and l.24 |
| Armor | Static AC only | — | — | none | none | **GAP:** no armor check penalty or max Dex |
| Encumbrance | Mentioned only by harvesters | — | — | none | none | **GAP** |
| Item catalogs and loot | [item_harvest.py:733](../scripts/item_harvest.py#L733); `skill/loot-engine/scripts/loot_roll.py` | Data (OCR indexes) | Local private OCR; Notion Affix Registry | Py index; Skill loot | [test_reference_integrity.py](../tests/test_reference_integrity.py) | Indexes only, nothing executable |
| Finances | `skill/esamt-financial-system/SKILL.md:153` | Prose | Notion | Skill | none | **GAP** |

## Sentient items

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Ego, will, own actions, communication | Described only in [EQUIPMENT_TRANSITIONS.md](EQUIPMENT_TRANSITIONS.md) l.29 (Tempest objects to being sheathed) | — | Arik sheet | none | none | **GAP:** there is no intelligent-item model in `scripts/` or `native/` |
| Tempest as the held item of its forms | [pit.py:38](../examples/characters/pit.py#L38), [403](../examples/characters/pit.py#L403) | Hardcoded fixture plus receipt | Receipt `ae1c3dfaf424` | Both (as a held item) | `test_dropped_tempest`, `test_item_alias` | Its will is not modelled |
| Tempest's stored souls and runes | [CARRIED_ITEMS.md](CARRIED_ITEMS.md) l.83; [RESOURCE_RESETS.md](RESOURCE_RESETS.md) l.33 | Descriptive | Receipt `fd9c0058c72e` | none | none | Campaign state, not a counter |
| Dream Knowledge soul cost | [surface.py:176](../examples/characters/surface.py#L176) | Data | Sheet receipt | Both | `DreamKnowledge`; `test_arik_resets` | Cross-day stock is external |
| Bound soul (Dodecahedron) | [arik.json](../examples/characters/arik.json) l.301 | Possession only | Receipts | none | none | **GAP:** no entity agency |
| Stormheart, Luck Blade, Dimensional Anchor Pendant | [arik.json](../examples/characters/arik.json) l.102, l.196, l.318; [abilities.py:910](../scripts/abilities.py#L910), [1017](../scripts/abilities.py#L1017) | Data | Receipts | Both or Py | `Stormheart`, `Detonation`, `GoodFortune`; `test_planar_displacement_protection_voluntary_transit_and_bypass` | Wishes are not spendable; pendant radius not recorded |
| Artifact canon | `skill/world-lore-reference/SKILL.md:27` | Prose | Notion Artifacts database | Skill | none | **GAP:** general artifact triggers and riders are not in the engine |

## Summons

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Spell compile | [combat_spells.py:31](../scripts/combat_spells.py#L31), [100](../scripts/combat_spells.py#L100) | Hardcoded `SUMMONS` (Summon Monster I only) | [combat_spell_pins.json](../scripts/combat_spell_pins.json) | Py | `test_combat_spells` | **GAP:** no other summon spells or templates |
| Ownership, order, arrival, Concentration, duration | [roster.py:302](../scripts/roster.py#L302), [393](../scripts/roster.py#L393), [445](../scripts/roster.py#L445), [479](../scripts/roster.py#L479); [turn.rs:743](../native/src/turn.rs#L743), [2101](../native/src/turn.rs#L2101), [1480](../native/src/turn.rs#L1480) | Hardcoded; duration from caster level | none | Both | [test_control_fixtures.py](../tests/test_control_fixtures.py) summon cases; `test_scenes_replay_on_the_kernel` | — |
| Expiry settles the winner | [roster.py:2196](../scripts/roster.py#L2196) | Hardcoded | none | Both | `test_expired_summon_does_not_keep_its_side_in_the_fight` | Extra deepcopy probe at l.2201 |
| Limit | [roster.py:487](../scripts/roster.py#L487) | Hardcoded: one pending summons | none | Both | `summon-twice` scene | **GAP:** no general limit |
| Dire rat control | [dire-rat.json](../examples/characters/controls/dire-rat.json); [statblock_receipt.py](../scripts/statblock_receipt.py) | Data | MM1 p.65 receipt | Both | `StatBlockReceipts` (skipped in CI) | Missing hybrid Dodge: ruling l.28 |
| Dismissal, directing, range placement, campaign summons | [CONTROL_FIXTURES.md](CONTROL_FIXTURES.md) l.23 | — | — | none | none | **GAP** |

## Travel

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Overland travel: days, pace, march order, weather, seasons | `skill/sfaira-province-generator/references/journey-procedures.md`; `skill/world-texture-engine/references/travel-communication.md`, `seasonal-modifiers.md` | Skill tables | Notion | Skill | none | **GAP:** there is no overland engine |
| Calendar and time skips | `skill/campaign-session-protocol/SKILL.md:612`; [canon_table.py:17](../scripts/canon_table.py#L17) refuses calendars | — | Notion World-Move register | Skill | none | **GAP:** no campaign clock |
| Dungeon-crawl turn, light, movement | `skill/dungeon-crawl-engine/references/crawl-procedures.md`; skill `crawl_roll.py` | Skill tables | none | Skill | none | **GAP** in the engine |
| UDRP delve legs and exposure clock | [udrp_delve.py:284](../scripts/udrp_delve.py#L284), [357](../scripts/udrp_delve.py#L357) | Hardcoded | UDRP module files (not in the repo) | Py | Selftest only | State tables are NO COVERAGE; clock state lives in a gitignored file |
| Warp-realm maps, sectors to miles | [realm_map.py:504](../scripts/realm_map.py#L504), [761](../scripts/realm_map.py#L761); [teatd_realm_harvest.py:945](../scripts/teatd_realm_harvest.py#L945) | Hardcoded archetypes plus index | [teatd_realm_index.json](../reference/teatd_realm_index.json); local corpus | Py | Selftest only | Archetype tables await ratification ([realm_map.py:31](../scripts/realm_map.py#L31)); no travel time |
| Tactical routes and terrain cost | [terrain.py:107](../scripts/terrain.py#L107), [135](../scripts/terrain.py#L135); [turn.rs:2397](../native/src/turn.rs#L2397) budget | Hardcoded; zones from the scene | none | Both (no zones on the kernel) | `test_scene` route tests; `test_movement_outside_the_slice_is_explicit` | Kernel has no terrain or zones |
| Planar displacement and cross-plane separation | [abilities.py:910](../scripts/abilities.py#L910), [roster.py:2111](../scripts/roster.py#L2111), [754](../scripts/roster.py#L754) | Data plus receipt | Arik sheet | Py ([turn.rs:89](../native/src/turn.rs#L89) unsupported) | `test_planar_displacement_protection_voluntary_transit_and_bypass` | **GAP:** no planar travel ([PLANAR_DISPLACEMENT.md](PLANAR_DISPLACEMENT.md)) |

## Concealed knowledge

| Mechanic | Where | Kind | Depends on | Owner | Tests | Gap or bottleneck |
|---|---|---|---|---|---|---|
| Knowledge levels: aware, direction, pinpointed, seen | [sensing.py:9](../scripts/sensing.py#L9), [roster.py:2159](../scripts/roster.py#L2159) | Hardcoded | none | Py | [test_sensing.py](../tests/test_sensing.py); `test_known_without_position` | Rust owns no sensing ([turn.rs:1596](../native/src/turn.rs#L1596): `sees` is always true) |
| Listen, unseen attackers, special senses | [sensing.py:45](../scripts/sensing.py#L45), [roster.py:562](../scripts/roster.py#L562), [604](../scripts/roster.py#L604), [694](../scripts/roster.py#L694) | Hardcoded SRD and DMG tables | [srd_sensing_pins.json](../scripts/srd_sensing_pins.json), [sensing_pins.json](../scripts/sensing_pins.json) | Py; kernel accepts scent only ([turn.rs:947](../native/src/turn.rs#L947)) | `test_sensing`; `test_control_fixtures` sensing cases | Spot, groping and wind not implemented; sense precision: ruling l.9 |
| Campaign senses and Retsu's spiritual sense | [sensing.py:79](../scripts/sensing.py#L79) requires a source | Data | Owner source; private journal | Py | `RetsuRecordedState` (skipped without the journal) | Rulings l.10–12 |
| Policy observation limit | [roster.py:2183](../scripts/roster.py#L2183); [tactics.py:4](../scripts/tactics.py#L4) | Hardcoded | none | Py | `test_roster` `test_private` | **GAP:** `tactics.select` reads the turn directly, not `observation()`, so the limit holds by convention only |
| Private inspection results | [abilities.py:2246](../scripts/abilities.py#L2246) (`private_to`) | Hardcoded | none | Py | `test_inspection_and_command` | **GAP:** `private_to` is never filtered downstream |
| Public narration versus referee trace | [ARCHITECTURE.md](ARCHITECTURE.md) target; [combat_log.py:321](../scripts/combat_log.py#L321) | — | none | Py | `test_combat_log` | **GAP:** the log renders every event; there is no public view |
| Private evidence and books kept out of Git | [verify_archived_fights.py:13](../scripts/verify_archived_fights.py#L13), [divergence.py](divergence.py); [AUTHORITY.md](../AUTHORITY.md) | Receipts only | Private vault and `I:\Sourcebooks` | Py | [test_divergence.py](../tests/test_divergence.py), `test_history_checks` | Local runs only; CI cannot exercise them |
| Prose gate | [prose_gate.py:135](../scripts/prose_gate.py#L135) | Hardcoded regex | Notion style page | Py | Selftest only | Checks style, not secret leakage |
| GM-only secrets, rumors, information gathering, intelligence ops | `skill/world-texture-engine/SKILL.md:98`; `skill/hybrid-information-gathering/SKILL.md`; `skill/hybrid-intelligence-ops/SKILL.md` | Skill tables | Notion private pages | Skill | none | **GAP:** no engine. `skill_check.py` is generic |

## Owner rulings that bear on this inventory

These stay unresolved. The lines are those of [GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md):

- l.5: Patient Defense
- l.6: Insightful critical multiplier
- l.7: Storm Form through disarm
- l.8: Ready consumption and equipment bonus timing
- l.9–12: sense precision, Retsu fresh run, Retsu historical replay, campaign senses
- l.16: own-turn stun duration
- l.18: Death Throes
- l.20: Punishing Stance +1d6
- l.22: Talon Power Attack category
- l.24: Precise Shot and unarmed Parry
- l.26–28: hybrid Dodge for converted creatures

The following are open elsewhere and have no ruling entry:

- Tempest's ego contest ([EQUIPMENT_TRANSITIONS.md](EQUIPMENT_TRANSITIONS.md) l.29)
- Aspect autonomy ([ABILITY_AND_TACTICS.md](ABILITY_AND_TACTICS.md) l.74)
- The scope of the 312 HP carrier qualification ([MECHANICS_COVERAGE.md](MECHANICS_COVERAGE.md))
- Realm archetype ratification ([realm_map.py:31](../scripts/realm_map.py#L31))
- The pendant radius ([PLANAR_DISPLACEMENT.md](PLANAR_DISPLACEMENT.md))
- An elapsed-time owner for daily recovery ([RESOURCE_RESETS.md](RESOURCE_RESETS.md) l.39)
