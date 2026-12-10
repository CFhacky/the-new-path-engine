# Corpus translation continuation

The existing Codex worklists and private conversion records are the inputs to
the Corpus Mass Translator pipeline. Each candidate uses System Translator
and its category workflow. The working reference files for this pass were
Corpus Mass Translator 1.0.0 (`pipeline-phases.md`,
`wargame-profile-conversion.md`) and System Translator 1.0.0
(`exchange-rates.md`, `category-workflows.md`, `source-protocols.md`,
`calibration-catalog.md`), from the construction plugin.

## 10 December 2026 intake

GitHub `main` was `c622ca57`. The private input was
`private/codex_translation/tr-*-queue.json` and the corresponding
`private/codex-build/engine_data.json`.

| Saved queue | Rows | Distinct source keys |
|---|---:|---:|
| 40K arms and armour | 493 | 493 |
| 40K gear | 275 | 275 |
| 40K psychic powers and adversaries | 386 | 386 |
| 40K talents | 549 | 549 |
| D&D 5e | 423 | 423 |
| Other editions | 341 | 341 |
| WFRP | 297 | 296 |
| **Total** | **2,764** | **2,763** |

The WFRP Cross-Breed / Cross-breed spelling alias is one effect, with separate
book page and access-roll receipts on pp. 172, 174, 175 and 177. Preserve the
four receipts if registering the effect.

| Existing evidence | Distinct keys |
|---|---:|
| Source-matched engine drafts on main, with open mechanics | 2 |
| Source-matched engine drafts outside main, with open mechanics | 53 |
| Paper-only talent records | 26 |
| Table heading without an independent entry | 1 |
| No accepted draft or translation receipt | 2,681 |

The 53 drafts comprise 39 arms and armour rows on the local `tr-40k-arms`
branch and 14 talents in [PR #346](https://github.com/CFhacky/the-new-path-engine/pull/346).
The arms register includes an additional Primitive Armour table heading.
Exclude synthetic and probe rows from progress. The original intake established
zero fully verified conversions among the draft rows.

The private export initially had source attachments for 2,760 distinct queued
keys. The three remaining blocks were located in existing primary book extracts
and attached to a private copy with the existing recovery merge. Attachment
recovery does not change a candidate's conversion status.

| Candidate | Sourcebook and page | Inclusive lines in private extraction | Recovered text SHA-256 |
|---|---|---|---|
| Murderfiend Servitor | Rogue Trader: The Soul Reaver, p. 136 | 14224–14266, 14321–14339 | `0ca1b174f26a729e5ae37230bf97c37153bb67e04171b3692fffc5e8d7e07eba` |
| Stigmartus Officer-Bishop | Deathwatch: The Achilus Assault, p. 73 | 6422–6476 | `856b1fd780fc09921e4afe1b8d0c4220f1f9edc446e9af2d62ba113d96261951` |
| Holocaust of Torment | Dark Heresy: Disciples of the Dark Gods, p. 128 | 10466–10490 | `78986710688219d840334b881e4c9c5393a07a14c4066a29a13c1d6f26ad4d41` |

Source spans are in the matching book Markdown files under
`I:/Sourcebooks/_text/Warhammer/40K Roleplay`. Slice each inclusive range,
strip leading and trailing whitespace from each fragment, and separate
fragments with two LF characters. Match recovered text to
`(family, book, name, page)` using the private `merge_recovered.py`.

## Engine verification

Use the same private export for source comparison and the fight run.
`NEW_PATH_CODEX_EXPORT` points to the export. With an export present, roster
and rule lookups verify the pinned digest before exposing a translation.
Source-qualified selectors distinguish same-name rules from different books.
See `python fight.py --list` for the exact selectors. The fight receipt prints
the chosen source and any open omissions. The private source, conversion
receipt and observed fight behavior are separate acceptance evidence.
