# Phase 4 resource reset audit

Resource maximum, current balance and reset cadence are separate claims. A pool without a `reset` field does not acquire a cadence from its name or from an ability's prose label. The resolver preserves that balance for the encounter and the audit marks the cadence unresolved.

## Executable schema

`round` and `turn` are the only cadences reset automatically inside combat. `encounter` never refills inside a combat and is encounter-local: it isn't exported to campaign state, and each new encounter starts it at its maximum. `day` is a sourced cross-encounter cadence: it never resets during a combat. A sheet importer or campaign state owner must carry `current` forward and restore it when the relevant day/rest condition is actually satisfied. `manual` remains an explicit external reset. This change does not create a rest rule.

`scripts/resource_state.py` supplies that carry boundary. `export` emits only externally owned balances (`day`, `manual`, and pools with no resolved cadence); it excludes `round` and `turn`. `apply` checks the schema, actor, maximum, cadence and source receipt before placing balances back on a source sheet. Generated transcription pools can therefore be restored before recompilation without copying encounter-local clocks. Changed definitions and cross-character snapshots fail closed.

An optional `reset_source` contains exactly a source name and SHA-256 receipt. The compiler rejects malformed receipts and receipts without an explicit cadence. The generated [character inventory](CHARACTER_INVENTORY.md) distinguishes:

- `verified`: cadence plus a validated source receipt;
- `declared; source open`: cadence present but not yet tied to a receipt;
- `unresolved`: no cadence claim in the compiled sheet.

## Current measured fixtures

| Character | Verified | Declared, source open | Unresolved | Notes |
|---|---:|---:|---:|---|
| Arik | 21 | 0 | 0 | `souls` bound to "3 souls/day"; the 54-soul stock is recorded separately |
| Rilvyr | 3 | 0 | 0 | Three drow racial pools, once per day |

PR 89 binds 14 Arik clocks to exact claims on the dated level-20 page. They are listed in [arik-reset-sources.json](../examples/characters/arik-reset-sources.json). Each receipt is the SHA-256 of the claim text, and no page text is stored.

- **Per day:** Wholeness (22 HP), Legendary Resistance (4), Dream Knowledge calls (3), Balor Cadence (1), Cosmic Command (3), pact activations (2, shared across bodies), Balor wings (3), Pauldron wings (1) and Abyssal Sovereignty (1, sovereignty mode only).
- **Per round:** Retaliate (`return`, 1) and Sovereign points (4, shared).
- **Per encounter:** Afterimage (once per combat), Stormheart Detonation and Sovereign's Rend.
- **Ki:** the sheet's 10 Nov 2026 ruling makes ki at will, paid by the Node. The one-point per-turn clock is executable only because every ki consumer is a single one-point swift action. A test enforces that condition.

`surface.bind_resets` applies the table to whatever pools a mode compiles. A pool that already declares a different cadence fails the build.

`souls` is now bound to the sheet's Combat Techniques entry, "Dream Knowledge (3 souls/day)". The receipt hashes that entry as fetched, with its bold markup kept. The held stock is a separate fact: 54 souls in Tempest, per the "Soul Consumption" entry (receipt `fd9c0058c72e…`, the sentence alone). It is replenished by Soul Consumption, not by a reset. Within a day the 3/day spend and the daily `calls` limit of 3 bind long before the stock does. Persisting the stock across days still needs a non-renewing balance owned by campaign state.

The measured adaptive-both regression is unchanged at 164 Arik outcomes and 86 pending lethal resolutions (seeds 5000–5249), and the 210-configuration preparation audit is identical. The receipts change provenance, not behaviour.

## Next executable work

All of Arik's cadences are bound. The cross-day souls stock is a campaign-state item, not a cadence. Rilvyr's racial clocks, Luck Blade possession, Good Fortune, Immortal Essence and Death Throes are bound. Death Throes remains unavailable in a particular scene until the GM supplies its unstated save category and DC plus the affected target list. Do not add automatic day or rest recovery until campaign state has an explicit elapsed-time owner.
