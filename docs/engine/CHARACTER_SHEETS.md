# From character sheet to encounter

See [multi-actor encounters](ROSTER.md) for linked bodies, separate turns, movement and retained encounter checks.

Run from the repository root with modern Python 3. No external packages are required. Keep live sheets, rulings and outputs outside version control. The two examples are restricted regression cases. No encounter here advances campaign time.

## Current level-20 exhibition

Use the [expanded pit suite](PIT.md) for current comparisons. Use the surface suite below for earlier Arik and Rilvyr baselines. It supersedes the earlier calibration examples below. Those remain available to reproduce older experiments.

    python examples/characters/run_surface.py ../surface-results --count 3000 --seed 0

Choose a fresh output directory. To run only selected policies add --modes monk reveal pressure open. The runner generates reviewed example overlays, compiles each pair, runs the shared resolver and writes summary.csv and individual JSON reports. Use --count 1 to retain the full event log. Private copies of the matching two-character manifest can be supplied with --source. Never commit private output.

## First run

    python scripts/prepare_party.py examples/characters/party.json ../ready
    python scripts/characters.py run ../ready/arik.json ../ready/rilvyr.json --scoped --seed 0 --count 1 -o ../fight.json
    python scripts/characters.py catalog
    python -m unittest discover -s tests

For a per-field conversion report of one character run python scripts/conversion.py with its sheets (and --overlay or --layout). It lists what was compiled, kept as record only, overridden, unresolved or unsupported. Open index.json for readiness, the Markdown sheets for review, the .conversion.json reports for every unsupported or unresolved field, and the JSON cards for execution. Retain the source revision, overlay, engine revision, seed and encounter settings. Increase count for repeated trials. For interactive play use start with the same two cards and --scoped -o state.json, then step state.json -o next.json. Use step --help for plan overrides. Keep earlier states to replay a decision.

Since the owner ruling of 8 December 2026 run, start and step use the shared roster and the kernel turn, like every other roster entry point. start builds a two-actor roster with roster.start: the card names are the actor IDs, the teams are "0" and "1" (so results, openings and winners keep the side numbers), and the pair stands 5 ft apart (one square, the space and reach of a Medium creature, PH 3.5 p.149 Table 8-4) with no other scene options. run and step run every turn on the kernel turn; a missing kernel fails closed before anything is written, and a state outside the kernel's slice raises Unsupported. Pass --python to run or step for the explicit rollback to the Python roster reference; it writes the same bytes. The output JSON is written with sorted keys. Compared with the former duel resolver the checkpoint and final state are roster states (actors, escaped, activity; a winner is the team string "0" or "1", or "draw"), each turn log adds its round, actor id and a targeting event, and a mutual knockout (both sides down in one turn) is a draw where the duel gave it to the second sheet. That change is still with the owner, so run flags it: mutual_knockouts counts such fights and pending_ruling names the open question. The roster lacks the duel's score goal and fixed duel distance: --goal above 0, a checkpoint carrying goal or distance_ft, and any checkpoint written by the duel resolver are refused (regenerate it with start). Sheets the roster refuses (for example provoking magic without scene concentration data, or a lethal trigger without a scene binding) are refused by start and run.

## Bring another roster

Copy party.json. Each entry needs a unique id and a list of sources relative to the manifest. Optional layout and overlay paths reuse field mappings and adjudications. Pick one dated snapshot per character. Supply a separate native supplement when needed. Rebuild after changing a source and review the differences.

JSON is the most reliable input. Simple text fields and Markdown or Word tables can also be read. Export scans or complex layouts first. Inspect unparsed material and compare the feature inventory with the original. The compiler cannot detect an ability missing from the inventory. Record every exclusion under omitted with a named scope. Resolve conflicting totals explicitly in the overlay. Set reviewed to true only after checking the result. Scoped cards require --scoped. Ready means executable within declared coverage.

| Input | What to check |
|---|---|
| 3.5 or hybrid | Class progression, fractional BAB, mastery, saves, overrides and temporary bonuses. Supply final combat values where absent. |
| GURPS 4 | Preserve native skills and HP. Use native-check for a skill. Conversion ranges need a ruling before fused execution. CP alone cannot determine a class build. |
| Both | Keep native and fused quantities distinct. Resolve incompatible snapshots before play. |
| Basic, AD&D 1/2, 3e, 4e, 5e including 2024, Pathfinder 1/2 | Intake and edition guidance vary. Supply reviewed target values and translate individual powers. Edition recognition alone cannot balance a conversion. |

### Prestige classes in `classes`

A 3.5 or hybrid sheet may list a converted Dragon Magazine prestige class next to its base classes, for example `"classes": {"fighter": 5, "Knight of the Chase": 10}`. The name matches the converted table exactly, in any case (`scripts/importers/codex_recovered_other.py`, 135 classes). The class adds BAB quarters by its base attack kind like a base class with that progression: good 4, average 3, poor 2 per level. Its levels count as high for each good save under the same fractional rule, so a good save's +2 still counts once. A sheet with a prestige class also gets card `saves` filled in for any save it leaves out: base save plus Con, Dex or Wis modifier, the totals the fight rolls. Explicit `bab` and `saves` still win. More levels than the class has is an error. An unknown or ambiguous name, or a total above level 20, keeps the "needs explicit BAB" note. Sheets with base classes only compile exactly as before.

    python fight.py examples/characters/prestige/knight-of-the-chase.json owlbear --seed 3
    python fight.py examples/characters/prestige/aeromancer.json ghoul --seed 1

The Rust kernel reads the compiled `bab` and `saves`, not the class list, so both engines agree.

Follow the dated ratified sheet for individual exceptions. Consult the [conversion dictionary](https://www.notion.so/3b7e821484b0812a84aec9dc36ae34cc), [mastery ruling](https://www.notion.so/42ee821484b081bab0b3d0dddeb16aff) and [talent catalogue](https://www.notion.so/37ce821484b081d3ab92fb245a10f9a1). These references are not synchronized automatically.

## Teach the engine a recurring ability

See examples/characters/foreign for a complete synthetic 5e mapping.

    python scripts/characters.py compile examples/characters/foreign/source.json --layout examples/characters/foreign/layout.json --overlay examples/characters/foreign/overlay.json -o ../ready/example.json

The layout extracts nested fields. The overlay supplies reviewed target values. A $field path starts with the zero-based source number. A $calc expression applies a supported arithmetic operation. The example derives a DC from class level and Wisdom. Replace its fixed totals for another character.

List feature names in features. Put reusable definitions in library or use the built-in catalogue. Bind individual values through parameters or template params. For example the Beacon definition uses a main action and a Will save with a parameterized DC. Use the same mapping on subsequent sheets of that format. Keep source-specific exceptions separate. Add a seeded success and failure test for each new rule.

The runtime tracks action windows, reactions, pools, resets, preparation, recovery, timed modifiers and conditional effects. See scripts/abilities.py for supported operations and the examples for costs and timing. New kinds of effects need an interpreter change and tests. The characters command uses the shared round and skill resolvers. Older direct callers must opt into this character runner to execute these definitions.

Automatic zero-HP effects use `lethal_triggers` on the card. Each named trigger binds a sourced once-per-day pool, radius, typed damage packets and resulting HP. It does not embed missing encounter rulings. The spatial roster requires a matching actor `lethal_bindings` entry with the save category, DC and explicit target IDs. A scoped regression may instead name the trigger under `omitted_lethal_triggers` with a non-empty reason. Missing authority otherwise fails at the lethal packet. See [the Death Throes implementation](migration/DEATH_THROES.md).

## Interpreting results

The runner currently pairs two actors and uses ordered eligible choices or supplied plans. There is no general spatial or team planner. Vary policy and objectives separately. A fixed choice can dominate thousands of trials.

## Shared catalogues

Translate a recurring feature once. Save a JSON object with a single library field containing named definitions. For example, this proposed campaign feature uses an existing native check and a limited resource.

```json
{"library":{"Second Wind":{"time":"main","when":"injured","cost":{"reserve":1},
 "effects":[{"op":"native_check","skill":"$ht","effects":[{"op":"heal","value":"$recovery"}]}]}}}
```

Give the character a reserve pool, numeric ht and recovery parameters, and Second Wind in features. Set policy order explicitly if it should take priority over another main action. Add catalogs as a list of relative filenames at the top of party.json, or repeat --catalog FILE on compile. The compiler embeds the definitions and records input hashes. It rejects conflicting names. Recompile after changing a catalogue. Use qualified names for different editions of the same power.

Text intake recognises labelled Feats, Features, Class Features, Advantages and Maneuvers or Manoeuvres lists. Separate entries with commas or semicolons. Use a JSON list for complex names. Case and whitespace differences can match a unique definition. Review names against the source edition. Unmapped declared entries block readiness until resolved or explicitly excluded. Narrative paragraphs and omitted inventory entries still need manual review.

## Expanded exhibition assumptions

Initial modifiers apply before initiative actions, including when the other participant acts first. Haste (active) requires haste_turns and expires after that many own turns, including skipped turns. Assume activation was already paid. It adds one iterative slot and modifies accuracy, AC and Reflex. Movement and special opposed checks are outside that template. Greater Flurry adds two full-bonus slots to an eligible iterative routine. The user supplies its numeric profile and verifies eligibility.

Evasion and Improved Evasion operate on Reflex-half energy effects when the character can act. Enable only when equipment and class restrictions permit. The opponent_end window fires once after the other participant's turn, including a skipped turn, subject to eligibility and encounter completion. The max_current_hp condition sets an absolute activation threshold.

The example assumes Arik sustains Haste for the 60-turn cap and Rilvyr starts with ten turns. Arik's Flurry numbers are provisional. His Sovereign action now uses opponent_end and his healing waits for 22 HP. No paid routine extension, full equipment, control, Dream sequence, tactical movement or public concealment model is included. Rilvyr's preparation is restricted. These are regression fixtures. No result establishes a campaign event or full-strength odds.

## Opposed openings and Monk fallback

Use a disposable copy of examples/characters as ../roster. From the repository root run

    python examples/characters/exhibition.py ../roster monk
    python scripts/prepare_party.py ../roster/party-monk.json ../ready-monk
    python scripts/characters.py run ../ready-monk/arik.json ../ready-monk/rilvyr.json --scoped --count 3000 --seed 0 -o ../monk.json

Repeat with control, hold and luck in place of monk. Existing example sheets retain their previous scope. The generator writes separate scenario files and refuses replacement.

* control disables the proposed opening.
* hold enables one observation after a complete round. Recognition requires DC 20 at +12, followed by a strict opposed win at +12 against +11. Failure returns to the ordinary policy without spending a slot.
* A successful read substitutes a contest for the first iterative slot. The example uses +34 plus current accuracy effects against a fixed +31. Ties leave the target unchanged. Success sets a persistent disarmed status. Arik can continue through Monk alternatives in every relevant window. No automatic reveal, retrieval or concession occurs.
* luck adds one binding replacement on a lost contest. Both Wishes remain outside the simulation.
* monk also enables Stunning Fist on the first eligible Monk slot each shared round. Declaration spends one of thirteen uses even on a miss. A damaging result allows one Fortitude save against 24. Failure removes active defenses, applies AC −2 and skips the next own turn through its end. The clock is a scenario ruling.

For other characters put opposing attention, defense and optional reroll_pool in contests under the status name. Without that entry the optional opening is unavailable. An opening belongs on a main iterative profile and is observed once per named ability. Gate alternatives with blocked_status or needs_status. The status lasts for the encounter. A paid_slot consumes one available pool point for one additional full-bonus slot. A declare block groups modifiers under a single save and consumes its configured resources before resolution. See the generator for complete examples.

Effects can supply contexts matching save_context on the target. Each distinct matching tag contributes once. Supply all applicable tags explicitly. Arik's enchantment spell uses enchantment and spell_or_sla for Will +19. His Reflex against spell_or_effect is +24 before Haste. Electricity immunity applies to typed energy effects.

### Scope of the comparison

The dated sheet fixes BAB +20. Monk 11 contributes 44 quarters, Rogue 7 contributes 21 and Warlock 2 contributes 6. Exceptional mastery raises the resulting +17 to +20. The ordinary +31 and Monk +24 inputs come from rehearsal profiles. Here Haste adds one to both. The old driver applied speed differently. Treat stacking and equipment eligibility as provisional. Keep the named variants together for comparisons.

Opening frequency measures this scenario's assumed eligibility and opposed checks. The engine does not infer distraction from personality. The restricted Monk fallback preserves concealment by assumption. Other supernatural options, alternative reactions, retrieval, movement, equipment-dependent defense changes and audience decisions remain outside these runs. No NPC sheet, resource expenditure or event becomes canon.

## Surface suite reference

The [dated Arik sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04), [runeword record](https://app.notion.com/p/33ce821484b081498495db8d13fce4d5), [mastery ruling](https://app.notion.com/p/42ee821484b081bab0b3d0dddeb16aff) and [conversion dictionary](https://app.notion.com/p/3b7e821484b0812a84aec9dc36ae34cc) govern this revision. The older tables above describe their own fixtures only. The current sheet confirms +31 Narrow and Tempest, +30 primary Talons, +28 secondary and +24 bare. Stormheart supplies an extra slot only. Ordinary Haste remains separate for Rilvyr.

| Mode | Decision being tested |
|---|---|
| control, hold, luck, monk | No opening, opening with Luck held, replacement on loss, then Stunning Fist enabled |
| twohand, spare | Two-handed Narrow or one-handed with an independently eligible Karate defense |
| reveal, tempest, storm | Switch after losing Narrow, respectively to Talons, Tempest or Tempest in Storm Form |
| dream, command | Add Dream and Balor, then permit Cosmic Assertion |
| pressure, early | Voluntarily reveal Talons at 116 HP or on the first available turn. Reserve the main action for the voluntary change. |
| open | Begin in Storm Form with Tempest and Dream available on the default 232 HP frame |
| carrier, sovereignty | Begin with the separate 312 HP rune package. The last policy also spends its first available main action activating Abyssal Sovereignty. |

### Reading forms and timing

Use forms and initial_form on a sheet. Each form can override defense, dodge and repeat. An ability can list eligible forms. A lost mapping immediately changes state when a contest sets the named status or the configured limb becomes impaired. Remaining parts of an interrupted routine stop. No new main action is granted. A choices list defines legal own-turn changes. The step plan can specify form. Supplying the current form keeps it. An auto destination can use switch_hp and switch_main. Recovery is capped at maximum HP and occurs at shared round start. Phase probabilities use the highest applicable value once.

The level-20 sheet gives AC 33, touch 32, one-handed Parry 13U, two-handed and Karate Parry 14. By owner ruling (7 December 2026) Arik's unarmed skill is Karate 26, so the monk form's native unarmed Parry is 16. Primary Talon skill 22 gives 14. The conservative U interpretation leaves Dodge after commitment. The spare trial permits Karate instead. Native repeat cost four is a rehearsal choice. Converting Dex 24 and Con 16 gives DX 17 and HT 13. Unencumbered Dodge is 10. The older native DX 16 also rounds to 10. The conditional carrier's Con 22 gives HT 16 and Dodge 11 using DX 17. No separate native Combat Reflexes bonus is established by the d20 feat. Both Dodge values depend on conversion and encumbrance.

Natural attack limits are opt-in. Riders resolve after physical reduction and multiplication and before shared injury consequences. Phase does not duplicate Afterimage. A guard adds AC to the triggering check and can generate a rolled reply on a chassis miss. Partial healing spends only restored HP. Dream spends a swift, a soul and a call. Adaptation blocks later calls against this duel opponent. The temporary native penalty and reaction restrictions are rehearsal interpretations. Balor requires Dream, spends its own daily use and a Sovereign point, substitutes fifteen slots and records fatigue. Tempest recovery requires its active form.

Abyssal Sovereignty uses a 100-turn duration. It persists after an equipment change. Physical damage and ordinary energy are blocked, with radiant, force and divine energy exceptions. Primary Tempest hits gain negative energy. Attack, confirmation and save rolls use the favored roll procedure. Enemy saves take the lower roll. Native defense gains two. Expiry records three fatigue steps. A fight ending early does not advance the remaining duration. Broader skill, contest, world and post-encounter processing remain outside this implementation.

### Mechanical boundaries

These scenarios use fixed policies and fresh resources. The public policies still allow some conspicuous reactions. Equipment changes never decide recognition. The replacement timing follows the earlier pit experiment and is more permissive than the general pre-announcement Luck rule. Both Wishes remain untouched. Carrier statistics assume continued qualification throughout that test. The base open trial isolates routine access without adding the separate package. The scenario labels are hypotheses.

Manual options require the referee to establish their prerequisites. Arsenal assumes 30 feet. Detonation assumes conductive terrain and resolves the damage only. Carrier examples include a single Wave action, a simplified halt and Hellish Rebuke. CL 2 cannot overcome this opponent's SR 31. No general spatial, concentration, grappling, retrieval, summoning, inventory persistence or campaign adjudication system is implied. Remaining limitations include conditional Sneak Attack, the Retaliate dice procedure, full artifact triggers, native defense eligibility, complete spell and reaction choices and Rilvyr's alternative preparations. Generated sheets list executable scope. No configuration certifies either character as complete.

## Corrections from retained fights

[Retained encounter precedents](PRECEDENTS.md) supersedes the earlier Dream adaptation lock and the surface command policy's concession endpoint. Use that reference for target-specific precision, Storm Form critical immunity, fatigue and the range exception for Arsenal.

For edition-specific source matching during compilation see [Engine and Codex references](migration/SOURCES.md).

See [executable ability mappings](migration/EXECUTABLE_TRANSCRIPTIONS.md) for explicit sheet recipes and the local compilation finder.

See [qualification, passive bonuses and field spell imports](migration/ABILITY_AND_TACTICS.md) for the expanded compiler and policy settings.

## Bind a sheet's existing features from the Codex

Use the feature names already on the sheet and select the existing Codex export in the compile command.

    python scripts/characters.py compile sheet.json --references codex/build/engine_data.json --bind-codex -o ready.json

For a party, set `references` to the relative export path and `bind_codex` to true in its manifest. The party compiler shares one reference index across the batch. It matches explicit 3.5 and hybrid sheet grants to existing spell and maneuver adapters. It verifies an edition and book match, plus page or the text digest when the adapter pins one. Existing sheet definitions and custom executable catalogs keep precedence. A source conflict stays visible in the binding report.

If an adapter needs character values, supply them under `parameters` keyed by the exact feature label. Use the adapter's usual casting, Concentration or attack parameters. The binding report identifies missing values, ambiguous or changed sources, and features without registered Codex adapters. Compiled cards embed the resulting normal ability definitions and can reload without the local export or raw book text.
