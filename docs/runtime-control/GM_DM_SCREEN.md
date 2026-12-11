# AI Dungeon Master's Screen (`open_dm_screen` & `lookup_dm_table`)

Four-panel cockpit on the shared `new-path-gm` MCP server ([scripts/gm_tools.py](../../scripts/gm_tools.py) → [scripts/gm/gm_tools.py](../../scripts/gm/gm_tools.py)) and [scripts/gm/gm_dm_screen.py](../../scripts/gm/gm_dm_screen.py). Gives Codex, Claude Code, and Antigravity a single front door for tool routing, book-RAW D&D 3.5e and GURPS 4e tables, read-only session coherence, and play/module-authoring guardrails.

## MCP Tools & Resources

- `open_dm_screen(mode="play"|"author", panel="all"|"router"|"tables"|"state"|"guardrails", situation=None, lane=None, subject=None, at=None, planning_model=None)`
- `lookup_dm_table(topic=None, system=None, query=None, table=None, table_name=None)`
- Read-only MCP Resources: `dm-screen://play`, `dm-screen://author`, `dm-screen://tables`

CLI equivalents:

```bash
python scripts/gm_tools.py open-dm-screen
echo '{"mode":"author","situation":"module"}' | python scripts/gm_tools.py open-dm-screen
python scripts/gm_tools.py lookup-dm-table
echo '{"topic":"breaking_objects"}' | python scripts/gm_tools.py lookup-dm-table
echo '{"query":"blinded"}' | python scripts/gm_tools.py lookup-dm-table
```

## The Four Panels

1. **Panel 1 — Situation → Tool Router (`router`)**: Maps concrete play and module-authoring beats across all **78** unified `new-path-gm` MCP tools (workflows/recovery, campaign inspections, table logistics, planning, scenes, Notion records, DM tables) plus `fight.py` discovery commands and required guardrails. Filter with `situation="..."` to keep responses compact.
2. **Panel 2 — Book-RAW Reference Tables (`tables`)**: Wraps all verified tables in [scripts/skill_check.py](../../scripts/skill_check.py), dynamic 3.5e SRD condition entries from `vendor/arcanum-srd/condition/*.mdx`, and a 40K/WFRP quality cross-reference (`40k_weapon_qualities`):
   - **D&D 3.5e (PHB v3.5 / DMG v3.5 / SRD)**: `balance`, `bluff_vs_sense_motive`, `disable_device`, `disguise`, `use_rope`, `impersonate`, `turn_undead` (complete Table 8-9), `perform`, `ride` (complete PHB p. 80), `search`, `spot`, `swim`, `survival`, `tumble`, `actions`, `cover_and_concealment`, `light_and_vision` (Table 9-7), `breaking_objects` (Tables 9-8 to 9-12), `falling_and_hazards` (DMG p. 303-305), `marsh_and_bog` (DMG p. 88), `treasure_by_el` (DMG p. 51-55), `xp_and_el` (DMG p. 38, 49), `wealth_by_level` (DMG p. 127, 135), `conditions_35e` (38 SRD conditions).
   - **GURPS 4e (Basic Set: Characters / Campaigns)**: `gurps_task_modifiers` (p. 345-346), `gurps_familiarity` (Characters p. 168-169 & Campaigns p. 345), `gurps_size_speed_range` (p. 550-551), `gurps_hit_locations` (p. 552), `gurps_posture` (p. 551), `gurps_ranged_modifiers` (p. 548), `gurps_reaction` (p. 560-561), `gurps_fright_check` (p. 360-361).
   - **40K / WFRP Translated**: `40k_weapon_qualities` (`Tearing`, `Proven`, `Shocking`, `Concussive`, `Snare`, `Primitive`, `Pen`, `Sound Constitution`, `Iron Jaw`, `Frenzy`, `Battle Rage`, `Blademaster`, `Fear`).
   - **Campaign Ecology & Escalation (`system="campaign"`)**: `udrp_monster_ecology` (UDRP Monster Ecology roll tables: Layer 0 Scale d6, Layer 1A Category d12, 1B Behavior d8, 1C Factor d8, Layer 4A Cascade d6, Seasonal Activity d6, Ecology Test, and Ambiance/Ecology play-time protocol), `ecology_regional_index` (all 17 completed Notion regional ecology files with page URLs, tiers, biomes, and the mob+boss hardening rule).
3. **Panel 3 — Live Coherence Strip (`state`, strictly read-only)**: Never writes to SQLite, files, or Notion. Summarizes active lanes/subjects/recent events from `GM_SCENE_JOURNAL` (`mode=ro`), summarizes any local planning model JSON (`planning_model` or `GM_TOOLS_PLANNING_MODEL`), checks compiled Rust release binaries (`new-path-kernel`, `new-path-fight`, `gm-scene`, `gm-plan`), and links [FIGHT_ENGINE_REFERENCE.md](../FIGHT_ENGINE_REFERENCE.md).
4. **Panel 4 — Guardrails (`guardrails`)**: Mode-aware checklists for `play` (canon authority, visible real dice, knowledge firewall, state hygiene, player agency) and `author` (queue/canon anchor, engine catalog reuse, schema fidelity, open-mechanics disclosure, `fight.py --count` & `GM_PLANNING` checks).
