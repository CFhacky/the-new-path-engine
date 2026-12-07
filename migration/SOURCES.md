# Reuse the Engine and Codex transcriptions

The checked-in Codex builder reads the Engine family registry. A locally built Codex can contain additional full text from the owner's books. Keep those files local. The importer reads the embedded data without executing HTML.

From the checkout root

    python scripts/rule_sources.py --system 35 "Stunning Fist" "Wall of Blades"
    python scripts/characters.py compile examples/characters/arik.json --references registry -o arik-review.json
    python scripts/characters.py compile my-sheet.json --references codex/build/engine_data.json -o review.json
    python scripts/rule_sources.py --export codex/build/engine_reference.html --system pf1 "Power Attack"

The optional references argument adds evidence to the JSON and Markdown reports. It checks features and named abilities on each input using that input's edition. It preserves conflicting candidates. It does not infer original editions for hybrid sheets or assign rules based on a shared name. Existing reviewed executable catalogs still use --catalog. Recompile to refresh evidence. Runtime loading independently validates the executable card.

The committed registry reports 7,575 D&D 3.5 entries, 1,194 D&D 5e entries and 2,174 GURPS fourth-edition entries. D&D fourth edition and Pathfinder have no separately labelled rows in this snapshot. Export tests for those editions use synthetic records. The actual additional compilations still need locating and format verification. Do not transcribe them again.

## Findings from the fixtures

* Stunning Fist matches the bundled 3.5 SRD feat text. Flurry and Quivering Palm have no exact registry match. See MONK.md for class progression evidence. An index miss says nothing about entitlement.
* Rilvyr matches Pearl of Black Doubt and Greater Insightful Strike on Tome of Battle page 64, Iron Heart Focus on 68 and Wall of Blades on 70. Speed has competing item and terminology matches.
* The standalone Rilvyr example requires its native defense data. The pit prepares its own scoped inputs. Neither example establishes complete campaign coverage.

Next, bind reviewed source hashes to executable ability definitions and tests. Track original edition separately from target edition for individually converted features. Record the source revision, prerequisites, exceptions, resource costs, policy decisions and outcomes. Keep missing source evidence distinct from missing implementation.
