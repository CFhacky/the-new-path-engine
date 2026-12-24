# Corpus-Neutral Intake & Translation Pipeline (v2.2.0)

Use this route for **ANY** explicitly selected corpus, including setting books, adventures, fiction, historical documents, campaign records, D&D (AD&D / 3.5e / 4e / 5e), GURPS, and unfamiliar systems. Never default to WFB based on the skill name.

## Executables
- **`scripts/harvest_universal.py` (v2.2.0):** Source-neutral intake supporting PDF, Markdown, TXT, DOCX, EPUB, and HTML via explicit paths or `--manifest` + `--match`. Always writes to a new corpus-specific output directory with SHA-256 page/source receipts and idempotent resume checkpoints.
- **`scripts/dnd4e_portable_adapter.py` (v2.2.0):** Portable 4e statblock detector supporting comma- and semicolon-delimited defenses, mixed/older LFR formatting, printed encounter-quantity headings (e.g., `8 Vaegould Warriors`), original line-span preservation, and malformed source-field warnings.

Example:

    python scripts/harvest_universal.py "I:\Sourcebooks\_md\Mysteries_of_the_Moonsea.md" --edition "D&D 3.5e" --output "I:\Sourcebooks\_translated\moonsea-intake" --strict

Prefer existing authoritative OCR Markdown for scanned sources. `--engine` selects the engine checkout for specialist detectors; `--system FILE=EDITION` overrides individual sources; `--adapter MODULE:FUNCTION:CATEGORY` adds an explicit compatible detector; `--semantic-only` retains page evidence without running game parsers.

## End-to-End Pipeline Stages
1. **Source Intake (`harvest_universal.py`):** Produce `intake_coverage.json` and `intake_candidates.json` with SHA-256 receipts, page/line spans, and strict refusal of missing or `pending`-OCR sources.
2. **Semantic Interpretation & Categorization:** Read semantic page receipts to separate lore, history, settlements, factions, adventures, hazards/items, and genuine mechanical entities. Never invent statblocks for geography or history.
3. **Identity Reconciliation:** Group provisional name matches, separate bundled spans (e.g., Frost Giant + Frost Giant Ice Shaper), resolve printed encounter-quantity aliases, and identify shared cross-module entities (e.g., Chillfire Destroyer) vs. edition variants.
4. **Tier Assignment & Anchor Selection:** Assign Six-Tier Power Scale placement (Tier 0–6) and calibration anchors per `system-translator/SKILL.md` before writing a single number.
5. **Dual-System Mechanical Conversion:** Build complete native **D&D 3.5e** AND **GURPS 4e** statblocks. Never import 4e HP, 1-HP minions, healing surges, action points, recharge dice, marking, or save-ends loops directly.
6. **Quantitative Validation & Encounter Testing:** Verify 3.5e HP/BAB/saves/DPR/TTK/attrition and GURPS 4e CP/DR/ER budgets against representative party benchmarks.
7. **Registration & Compendium Generation:** Write machine-readable `ROSTER_REGISTRY.json`, session-loadable compendia, and update master indexes without modifying live campaign canon or overwriting legacy WFB state.

## Verification Status (v2.2.0)
- Tested against synthetic source-neutrality, manifest routing, idempotent resume, changed-source replacement, mixed-layout 4e statblock, and malformed-field warning fixtures.
- Verified end-to-end on the Moonsea corpus: 4 OCR sourcebooks (1,047 pages) + 7 official LFR PDFs (267 readable pages, 140 spans → 78 canonical dual-system entities converted and registered).
- Legacy `scripts/harvest.py` remains preserved intact for WFB/WFRP workflows.
