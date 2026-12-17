# Repository Map (`the-new-path-engine`)

Quick directory guide for humans and AI agents.

## Root Files

- [README.md](README.md) — entry commands, authority order, design contract, and links
- [AUTHORITY.md](AUTHORITY.md) — Notion vs. repository authority hierarchy
- [REPO_MAP.md](REPO_MAP.md) — this map
- [fight.py](fight.py) — unified CLI combat runner (`--search`, `--inspect`, `--count`, `--markdown`, `--gm`, `--python`)

## Documentation (`docs/`)

- [docs/FIGHT_ENGINE_REFERENCE.md](docs/FIGHT_ENGINE_REFERENCE.md) — complete rule/effect/condition/weapon/noncombat authoring schema & examples
- [docs/engine/](docs/engine/) — core engine specs (`COMBAT_KERNEL_SPEC.md`, `ROSTER_AND_TURNS.md`, `CHARACTER_SHEETS.md`, `SCENE_RUNNER.md`, `RULES_PRECEDENTS.md`, `REPLAY_VERIFICATION.md`, `ARIK_RILVYR_PIT_BENCHMARK.md`, `MONK_FLURRY_SPEC.md`)
- [docs/runtime-control/](docs/runtime-control/) — GM MCP toolkit & runtime governance ([GM_DM_SCREEN.md](docs/runtime-control/GM_DM_SCREEN.md), [GM_TOOLS.md](docs/runtime-control/GM_TOOLS.md), [GM_PLANNING.md](docs/runtime-control/GM_PLANNING.md), [GM_SCENES.md](docs/runtime-control/GM_SCENES.md), [GM_CAMPAIGN_INSPECTIONS.md](docs/runtime-control/GM_CAMPAIGN_INSPECTIONS.md), [GM_TABLE_TOOLS.md](docs/runtime-control/GM_TABLE_TOOLS.md), [GM_WORKFLOW.md](docs/runtime-control/GM_WORKFLOW.md), [PRIVATE_CLOSE_DELIVERY.md](docs/runtime-control/PRIVATE_CLOSE_DELIVERY.md))
- `docs/canon/` & `docs/realm_maps/` & `docs/harvest/` — TEATD canon tables, realm area maps, and sourcebook harvest logs

## Scripts (`scripts/`)

| Path | Purpose |
|---|---|
| `scripts/*.py` + `*.json` | Core live combat/rules engine (`abilities.py`, `fused_round.py`, `roster.py`, `characters.py`, `skill_check.py`, `noncombat.py`, `kernel_bridge.py`, `combat_log.py`, `encounter.py`, etc.) |
| `scripts/gm/` *(via wrapper `scripts/gm_tools.py`)* | Shared `new-path-gm` MCP server (`gm_tools.py`), 4-panel AI DM Screen (`gm_dm_screen.py`), planning, scene SQLite journal, table tools, workflows, and 32 campaign inspections |
| `scripts/importers/` | System converters (`translated.py`, `dnd5e.py`, `codex_*.py`, `prc8_*.py`, `templeplus.py`, `gcs_gurps.py`) |
| `scripts/harvest/` | Offline `I:\Sourcebooks` harvesters and prestige OCR verification scripts |
| `scripts/canon/` | Canon table (`canon_table.py`), Stephanus verse addressing (`verse_address.py`), TEATD realm map (`realm_map.py`), EPUB binder |
| `scripts/fixtures/` | Campaign benchmark tables (`arik_ability_table.py`, `rilvyr_rule_table.py`) and archived fight verifiers |

*Backward compatibility:* `scripts/__init__.py` transparently aliases `scripts.<moved_module>` imports (and `scripts/gm_tools.py` wraps `scripts/gm/gm_tools.py`) so external MCP launchers and legacy imports stay working.

## Native Rust, Examples, & Tests

- `native/` — Rust combat kernel (`new-path-kernel`), standalone CLI fighter (`new-path-fight`), planning engine (`gm-plan`), scene engine (`gm-scene`), handoff verifier (`gm-handoff`)
- `examples/` — character sheets (`examples/characters/`) and GM tool fixtures (`examples/gm_tools/`)
- `tests/` — Python, Rust–Python parity, corpus conversion, and MCP stdio verification suites
- `vendor/` — vendored SRD, PCGen RSRD, D35E, OpenTemple, PRC8, and WFRP2e upstream references

## Local / Private Roots (Outside Git)

- `I:\Sourcebooks` — sourcebook PDFs and extracted text corpus (read-only reference)
- Private translation queues, exports, and `AppData\Local\NewPathGM` shared MCP launcher live outside this repository and are never committed.
