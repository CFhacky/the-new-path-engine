# Phase 4 resource reset audit

Resource maximum, current balance and reset cadence are separate claims. A pool without a `reset` field does not acquire a cadence from its name or from an ability's prose label. The resolver preserves that balance for the encounter and the audit marks the cadence unresolved.

## Executable schema

`round` and `turn` are the only cadences reset automatically inside combat. `day` is a sourced cross-encounter cadence: it never resets during a combat. A sheet importer or campaign state owner must carry `current` forward and restore it when the relevant day/rest condition is actually satisfied. `manual` remains an explicit external reset. This change does not create a rest rule.

`scripts/resource_state.py` supplies that carry boundary. `export` emits only externally owned balances (`day`, `manual`, and pools with no resolved cadence); it excludes `round` and `turn`. `apply` checks the schema, actor, maximum, cadence and source receipt before placing balances back on a source sheet. Generated transcription pools can therefore be restored before recompilation without copying encounter-local clocks. Changed definitions and cross-character snapshots fail closed.

An optional `reset_source` contains exactly a source name and SHA-256 receipt. The compiler rejects malformed receipts and receipts without an explicit cadence. The generated [character inventory](CHARACTER_INVENTORY.md) distinguishes:

- `verified`: cadence plus a validated source receipt;
- `declared; source open`: cadence present but not yet tied to a receipt;
- `unresolved`: no cadence claim in the compiled sheet.

## Current measured fixtures

| Character | Verified | Declared, source open | Unresolved | Exact verified clocks |
|---|---:|---:|---:|---|
| Arik | 6 | 3 | 12 | Death Throes per day; Deflect Arrows per round; Good Fortune per day; Immortal Essence per day; Stunning Fist per day; Stunning Fist once per round |
| Rilvyr | 3 | 0 | 0 | Dancing Lights per day; Drow darkness per day; Faerie Fire per day |

The Stunning Fist adapter derives both clocks from the pinned SRD feat record. The Deflect Arrows pool uses the pinned feat receipt. Good Fortune, Immortal Essence and Death Throes bind their daily cadences to Arik's dated level-20 sheet. Controlled runtime coverage proves that a `day` pool initialized below maximum does not refill on a turn or round boundary; Immortal Essence and Death Throes each prove one automatic use and exhaustion.

Rilvyr's `Drow darkness`, `Dancing Lights` and `Faerie Fire` pools now bind to the pinned 3.5e drow racial rule. Each is once per day; none refills inside an encounter. Arik's `ki`, `return` and `sovereign` cadences remain declared fixture inputs without reset receipts. The Arik fixture explicitly calls the renewable defensive ki token a test assumption; repository search found no cadence text for `return` or `sovereign`. The other twelve Arik pools have no compiled cadence. These are Phase 4 gaps, not implicit manual or encounter resets.

## Next executable work

The three declared Arik cadences have no attachable repository receipt. Keep that blocker and proceed through the remaining item/grant reconciliation. Rilvyr's racial clocks, Luck Blade possession, Good Fortune, Immortal Essence and Death Throes are bound. Death Throes remains unavailable in a particular scene until the GM supplies its unstated save category and DC plus the affected target list. Do not add automatic day or rest recovery until campaign state has an explicit elapsed-time owner.
