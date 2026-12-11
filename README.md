# the-new-path-engine

Mechanical resolution, sourcebook-reference extraction, and runtime-control layer for **The New Path** campaign (D&D 3.5e / GURPS 4e hybrid).

This repository holds resolvers, self-contained harvesters, generated mechanical
indices, tests, stable runtime-control documents, and explicitly dated Notion
mirror snapshots. It does **not** hold live campaign canon or mutable session state. See [REPO_MAP.md](REPO_MAP.md) for the directory layout across core engine modules, `scripts/gm/`, `scripts/importers/`, `scripts/harvest/`, and `docs/`.

For every New Path campaign record you create or update in Notion, open the [New Path Notion recordkeeping standard](https://app.notion.com/p/430e821484b08148b6f0dc50ed9b7d00) and use its section for that record type. It preserves the existing databases and points to the narrower handoff format when an agent exchanges work.

When an assistant saves or resumes a New Path GM handoff, open the [handoff format](docs/runtime-control/GM_HANDOFF_FORMAT.md) before reading or writing the shared packet. Hosted chats can use the [shared GM handoff format](https://app.notion.com/p/430e821484b081069f11d7c27860a638) in Notion.

For GM assistants, the [GM tools](docs/runtime-control/GM_TOOLS.md) include
the [AI DM Screen](docs/runtime-control/GM_DM_SCREEN.md) (`open_dm_screen`, `lookup_dm_table`),
[NPC memory and on-demand DMG procedures](docs/runtime-control/GM_SCENES.md), and
[read-only campaign inspections](docs/runtime-control/GM_CAMPAIGN_INSPECTIONS.md).
Use them when a player engages a civilian, an NPC has a reason to act, or a
specific scene event calls for a ruling.

---

## Run a fight

```
python fight.py arik rilvyr
python fight.py arik vs hobgoblin dire-rat --seed 7
python fight.py arik force-dragon --count 20
python fight.py --search shocking --source tr
python fight.py --inspect tr-cavalry-spear
```

Prints a round-by-round log and the winner. `--count` prints a win table with timing, and `--markdown` prints the full combat-log page with dice. Use `--search <term>` and `--inspect <selector>` for fast discovery, or `--list` to print every fighter and `+` add-on. See [the fight engine reference](docs/FIGHT_ENGINE_REFERENCE.md) for the complete authoring schema (rules, conditions, spells, weapons, armour, and non-combat records). Ratified owner terms apply automatically. An effect that still needs a ruling is left out and listed on an `unresolved, skipped:` line.

## AUTHORITY ORDER — read first

1. **Notion is canon.** Every resolver or stable control document implements a ruling or procedure documented on a Notion page.
2. **On disagreement, the governing Notion page wins and this repository gets patched.** Never the reverse.
3. Script header comments and runtime-control manifests cite their governing pages. Uncited machinery is not ratified.
4. Dated files beneath `mirrors/notion/` are recovery evidence only and are never current authority.

| Tool / document | Governing source |
|---|---|
| `scripts/fused_round.py` | Talent Catalog — Combat Vocabulary, Parts VII–IX (Notion `37ce8214-84b0-81d3-ab92-fb245a10f9a1`) |
| `scripts/skill_check.py` | D&D 3.5e DM Screen + GURPS 4e GM's Screen transcriptions (`I:\Sourcebooks`) |
| `scripts/personality_roll.py` | Voice & Locks Codex PERSONALITY TELL entries + NPC Personality Axis State DB (`1114d5fb00e1443a95528d7f9c485700`) |
| `scripts/prose_gate.py` | Register Directive + Content Law + AI-Default Sweep Addendum (surface-campaign-master-gm mirror, Notion `349e8214-84b0-8126-ac8f-f2de981bb8a9`) |
| `scripts/resume_card.py` | Campaign Resume Card Schema and Maintenance (Notion `3c4e8214-84b0-81dc-b0ae-eaf6ebb9bb48`) |
| `scripts/canon/teatd_realm_harvest.py` | *The End and the Death* Vols I–III, Notion Horus Heresy Source Library (`1f5e8214-84b0-810f…`, `…81c2…`, `…81c0…`), sweep 2026-09-21; empyrean-siege-gm skill TEATD band rule |
| `scripts/canon/realm_map.py` | `reference/teatd_realm_index.json` (facts SOURCE-VERIFIED, myth key INFERRED) + empyrean-siege-gm TEATD band rule; archetype tables are APPROVED PREPARATION pending ratification. `--realm-file` rolls a campaign realm from a definition the owning project keeps (CAMPAIGN-ORIGINAL; never stored here); `populate` seats denizens from `reference/wh40krp_adversary_index.json` daemons and `reference/creature_index.json` fiends by band; `export-sectors` hands the rolled areas to the Malcador population engine in its own sector-row shape |
| `scripts/canon/verse_address.py` | the Stephanus layer: edition-pinned address maps (`KEY ch:verse ¶n`) under `reference/addresses/`; no body text; `--verify` refuses a drifted edition |
| `scripts/canon/canon_table.py` | the Eusebian layer: `reference/canon/events.json` (authored witness registry) → `docs/canon/` canon table and event pages; every address must resolve, quotes checked against the pinned corpus; disagreements kept, never harmonised |
| `scripts/canon/notion_novel_bind.py` | corpus tooling only: Notion page dump → clean markdown + EPUB; outputs are filed under `corpus/teatd/` in this repository |
| `docs/runtime-control/PLAY_CONTRACT.md` | The New Path Play Contract — Live Session Governance (Notion `3c4e8214-84b0-818f-93c0-df1da2e52043`) |

## THE DESIGN CONTRACT

Every resolver in this repository follows the same shape. New scripts join the family or do not get written.

- **Stateless resolvers.** Flags or JSON in, result out. Session state lives in explicit state surfaces, never hidden inside a script.
- **Real dice only.** Python `secrets`. Raw values print before an outcome is stated. No rerolls, no seeds, no fiat.
- **Visible output.** Every run prints a ready-to-paste header where the governing protocol requires one.
- **No hidden state, no casual cross-imports.** Shared logic is promoted deliberately rather than tangled.
- **Selftests.** Every script carries `--selftest` or equivalent regression coverage tied to its governing source.
- **No script reads a dated Notion mirror as live state.** Mirrors are for recovery, audit, and diffing only.

## RUNTIME CONTROL

The stable control package is under [`docs/runtime-control/`](docs/runtime-control/README.md):

- live-play vs. development-mode scope;
- the five-item boot receipt;
- player-agency and strike law;
- delegated-operation authority;
- resume-card schema and freshness rules;
- Notion/GitHub/vault mirror boundaries.

Current lane resumes live under the Notion **Campaign Resume Router — Current Lanes**. GitHub stores only dated snapshots under `mirrors/notion/YYYY-MM-DD/`, each marked `NON-AUTHORITATIVE MIRROR` and validated by `scripts/resume_card.py`.

## REFERENCE HARVEST

The reference layer extracts book-RAW mechanics from the external
`I:\Sourcebooks` corpus. It is not campaign canon. Start with
[reference/README.md](reference/README.md) for the family catalog and
[docs/HARVEST_PROGRESS.md](docs/HARVEST_PROGRESS.md) for current status, gaps,
history, and the prioritized roadmap.

`reference/families.json` is the canonical registry of all family files,
accepted-entry paths, systems, and locked counts. The downstream
[Codex](codex/README.md) builds one private offline browser; its source-text
output under `codex/build/` is intentionally not committed.

## ENFORCEMENT

- The **surface-campaign-master-gm** skill mandates the appropriate resolvers for combat, checks, and NPC beats.
- `prose_gate.py` runs where the active prose law requires it.
- The Play Contract applies only to live play, resuming a freeze, resolving a runtime module, and session close. Research and development work do not emit a session boot receipt.
- A claimed tool run without reproducible output is not evidence of compliance.

## WHAT THIS REPOSITORY IS NOT

- **No live canon.** Current world facts, NPC state, sessions, rulings-as-lore, and resume cards remain in Notion.
- **No mutable campaign state.** Operational mirrors may exist where explicitly ratified, but Notion remains canon.
- **No narrative archive.** Narrative output belongs in the campaign records, not here.
- **No undated current resume.** The only campaign-fact exception is the quarantined, dated, non-authoritative mirror tree.

If an in-world fact appears outside `mirrors/notion/` or a narrowly documented test fixture, treat it as a defect.

## STRUCTURE

```text
scripts/                     resolvers, harvesters, and repository audit
tests/                       source-independent regression tests
reference/                   family registry + generated mechanical indexes
codex/                       offline reference-browser builder and template
docs/harvest/                status, gaps, roadmap, history, OCR repair log
docs/runtime-control/        stable live-play and resume governance
mirrors/notion/YYYY-MM-DD/   immutable, non-authoritative recovery exports
```

## Character sheets and abilities

[Compile a roster, translate sheets and run seeded encounters](CHARACTERS.md).

## Shared combat and replay

Use [the encounter guide](COMBAT.md) for persistent critical effects, seeded dice, JSON continuation and optional character callbacks. Run `python scripts/encounter.py input.json` for ordered turns. Keep live rosters outside the repository.

## VALIDATION

Runtime control:

```bash
python scripts/resume_card.py --selftest
python scripts/resume_card.py --check mirrors/notion/2026-08-22/Campaign_Resumes_All_Lanes.md
```

Reference layer on the sourcebook machine:

```powershell
python scripts\reference_audit.py --live --build-codex --report
```

Source-independent tests:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

The repository is the editable source for engine code and versioned control documents. Notion is the operational source for live campaign state.

See the [Rust migration audit and current support](migration/STATUS.md).

[Ability qualification, character coverage and tactical trials](migration/ABILITY_AND_TACTICS.md) · [Per-ability decision counts](migration/DECISIONS_IN_PLAY.md)
