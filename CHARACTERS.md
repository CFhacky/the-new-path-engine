# From character sheet to encounter

Run from the repository root with modern Python 3. No external packages are required. Keep live sheets, rulings and outputs outside version control. The two examples are restricted regression cases. No encounter here advances campaign time.

## First run

    python scripts/prepare_party.py examples/characters/party.json ../ready
    python scripts/characters.py run ../ready/arik.json ../ready/rilvyr.json --scoped --seed 0 --count 1 -o ../fight.json
    python scripts/characters.py catalog
    python -m unittest discover -s tests

Open index.json for readiness, the Markdown sheets for review and the JSON cards for execution. Retain the source revision, overlay, engine revision, seed and encounter settings. Increase count for repeated trials. For interactive play use start with the same two cards and --scoped -o state.json, then step state.json -o next.json. Use step --help for plan overrides. Keep earlier states to replay a decision.

## Bring another roster

Copy party.json. Each entry needs a unique id and a list of sources relative to the manifest. Optional layout and overlay paths reuse field mappings and adjudications. Pick one dated snapshot per character. Supply a separate native supplement when needed. Rebuild after changing a source and review the differences.

JSON is the most reliable input. Simple text fields and Markdown or Word tables can also be read. Export scans or complex layouts first. Inspect unparsed material and compare the feature inventory with the original. The compiler cannot detect an ability missing from the inventory. Record every exclusion under omitted with a named scope. Resolve conflicting totals explicitly in the overlay. Set reviewed to true only after checking the result. Scoped cards require --scoped. Ready means executable within declared coverage.

| Input | What to check |
|---|---|
| 3.5 or hybrid | Class progression, fractional BAB, mastery, saves, overrides and temporary bonuses. Supply final combat values where absent. |
| GURPS 4 | Preserve native skills and HP. Use native-check for a skill. Conversion ranges need a ruling before fused execution. CP alone cannot determine a class build. |
| Both | Keep native and fused quantities distinct. Resolve incompatible snapshots before play. |
| Basic, AD&D 1/2, 3e, 4e, 5e including 2024, Pathfinder 1/2 | Intake and edition guidance vary. Supply reviewed target values and translate individual powers. Edition recognition alone cannot balance a conversion. |

Follow the dated ratified sheet for individual exceptions. Consult the [conversion dictionary](https://www.notion.so/3b7e821484b0812a84aec9dc36ae34cc), [mastery ruling](https://www.notion.so/42ee821484b081bab0b3d0dddeb16aff) and [talent catalogue](https://www.notion.so/37ce821484b081d3ab92fb245a10f9a1). These references are not synchronized automatically.

## Teach the engine a recurring ability

See examples/characters/foreign for a complete synthetic 5e mapping.

    python scripts/characters.py compile examples/characters/foreign/source.json --layout examples/characters/foreign/layout.json --overlay examples/characters/foreign/overlay.json -o ../ready/example.json

The layout extracts nested fields. The overlay supplies reviewed target values. A $field path starts with the zero-based source number. A $calc expression applies a supported arithmetic operation. The example derives a DC from class level and Wisdom. Replace its fixed totals for another character.

List feature names in features. Put reusable definitions in library or use the built-in catalogue. Bind individual values through parameters or template params. For example the Beacon definition uses a main action and a Will save with a parameterized DC. Use the same mapping on subsequent sheets of that format. Keep source-specific exceptions separate. Add a seeded success and failure test for each new rule.

The runtime tracks action windows, reactions, pools, resets, preparation, recovery, timed modifiers and conditional effects. See scripts/abilities.py for supported operations and the examples for costs and timing. New kinds of effects need an interpreter change and tests. The characters command uses the shared round and skill resolvers. Older direct callers must opt into this character runner to execute these definitions.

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
