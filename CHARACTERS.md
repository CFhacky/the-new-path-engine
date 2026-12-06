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

Arik exercises Monk progression, healing and reactions. Rilvyr exercises preparation and separate native statistics. Their restricted exhibition excludes important options including haste and the proposed opening for disarm. Some timings and resources are proxies. These fixtures cannot establish full-strength odds, ratify Rilvyr or settle the pit scene.
