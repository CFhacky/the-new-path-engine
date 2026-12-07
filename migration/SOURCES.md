# Reuse the Engine and Codex transcriptions

The checked-in Codex builder reads the Engine family registry. A locally built Codex can contain additional full text from the owner's books. Keep those files local. The importer reads the embedded data without executing HTML.

From the checkout root

    python scripts/rule_sources.py --system 35 "Stunning Fist" "Wall of Blades"
    python scripts/characters.py compile examples/characters/arik.json --references registry -o arik-review.json
    python scripts/characters.py compile my-sheet.json --references codex/build/engine_data.json -o review.json
    python scripts/rule_sources.py --export codex/build/engine_reference.html --system pf1 "Power Attack"

The optional references argument adds evidence to the JSON and Markdown reports. It checks features and named abilities on each input using that input's edition. It preserves conflicting candidates. It does not infer original editions for hybrid sheets or assign rules based on a shared name. Existing reviewed executable catalogs still use --catalog. Recompile to refresh evidence. Runtime loading independently validates the executable card.

The committed registry reports 7,575 D&D 3.5 entries, 1,194 D&D 5e entries and 2,174 GURPS fourth-edition entries. D&D fourth edition and Pathfinder have no separately labelled rows in this snapshot. Export tests for those editions use synthetic records. The actual additional compilations still need locating and format verification. Do not transcribe them again.

On 7 December 2026 a search of the I: and user drives, the vault clones and this repository's history found no structured 4e or Pathfinder transcription: no per-power, per-feat, per-monster or per-spell data and no converter. The only 4e material is unstructured page-order text in `I:\Sourcebooks\_text`. That covers Dragon Magazine #364–#417 (54 files, about 16 MB) and the Neverwinter Campaign Setting (4e), which exists as two near-identical scans. No Pathfinder rulebook text exists under `I:\Sourcebooks`. The only Pathfinder rules content is a one-paragraph PF1e-to-3.5e conversion note in the sourcebook-transposer skill reference. A 4e import would therefore have to extract entries from that OCR text. Pathfinder needs owner-supplied source text.

## Findings from the fixtures

* Stunning Fist matches the bundled 3.5 SRD feat text. Flurry and Quivering Palm have no exact registry match. See MONK.md for class progression evidence. An index miss says nothing about entitlement.
* Rilvyr matches Pearl of Black Doubt and Greater Insightful Strike on Tome of Battle page 64, Iron Heart Focus on 68 and Wall of Blades on 70. Speed has competing item and terminology matches.
* The standalone Rilvyr example requires its native defense data. The pit prepares its own scoped inputs. Neither example establishes complete campaign coverage.

Next, bind reviewed source hashes to executable ability definitions and tests. Track original edition separately from target edition for individually converted features. Record the source revision, prerequisites, exceptions, resource costs, policy decisions and outcomes. Keep missing source evidence distinct from missing implementation.

## Verified Windows OCR route

On 7 December 2026 a clean Windows checkout at 85a8262 built directly from `I:\Sourcebooks\_text` and `I:\Sourcebooks\_md`. It produced 18,352 entries and 14,361 full-text attachments. Coverage included 1,869 of 1,869 3.5 spell rows, 208 of 208 maneuver rows, 406 of 409 psionic power rows, 70 epic spells and 1,454 of 1,454 magic-item rows. GURPS 4e had 557 of 557 spell rows and D&D 5e had 57 of 102 spell rows with text.

Use the Windows source drive for this audit. If using the backup route, see [PR 6](https://github.com/CFhacky/the-new-path-engine/pull/6) and preserve its provenance. The Linux checkout sees the smaller checked-in source registry. Export the Codex and run the coverage inventory locally. Keep book text and absolute paths out of Git.

The export repair on PR 76 added the 110 omitted bundled feat texts. The Windows rebuild produced 14,471 full-text attachments.

The Windows export carries ten named maneuvers whose existing adapters pin index metadata. They can now be compared against OCR from the same book and page. The coverage command distinguishes these from both text drift and proof of an executable text mapping. The export did not label any rows as D&D 4e or Pathfinder. The OCR manifest name search did not identify those edition sources.
