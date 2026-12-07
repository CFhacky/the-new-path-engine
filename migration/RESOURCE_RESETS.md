# Phase 4 resource reset audit

Resource maximum, current balance and reset cadence are separate claims. A pool without a `reset` field does not acquire a cadence from its name or from an ability's prose label. The resolver preserves that balance for the encounter and the audit marks the cadence unresolved.

## Executable schema

`round` and `turn` are the only cadences reset automatically inside combat. `day` is a sourced cross-encounter cadence: it never resets during a combat. A sheet importer or campaign state owner must carry `current` forward and restore it when the relevant day/rest condition is actually satisfied. `manual` remains an explicit external reset. This change does not create a rest rule.

An optional `reset_source` contains exactly a source name and SHA-256 receipt. The compiler rejects malformed receipts and receipts without an explicit cadence. The generated [character inventory](CHARACTER_INVENTORY.md) distinguishes:

- `verified`: cadence plus a validated source receipt;
- `declared; source open`: cadence present but not yet tied to a receipt;
- `unresolved`: no cadence claim in the compiled sheet.

## Current measured fixtures

| Character | Verified | Declared, source open | Unresolved | Exact verified clocks |
|---|---:|---:|---:|---|
| Arik | 3 | 3 | 13 | Deflect Arrows per round; Stunning Fist per day; Stunning Fist once per round |
| Rilvyr | 0 | 0 | 3 | None |

The Stunning Fist adapter derives both clocks from the pinned SRD feat record. The Deflect Arrows pool uses the pinned feat receipt. Controlled runtime coverage proves that a `day` pool initialized below maximum does not refill on a turn or round boundary.

Rilvyr's `Drow darkness`, `Dancing Lights` and `Faerie Fire` pools remain unresolved. Existing notes call them daily, but no selected repository source currently pins the racial use cadence. Arik's `ki`, `return` and `sovereign` cadences are declared fixture inputs without reset receipts. The other thirteen Arik pools have no compiled cadence. These are Phase 4 gaps, not implicit manual or encounter resets.

## Next executable work

Trace the three declared Arik cadences to the dated sheet or item records and attach receipts only where the text supports them. If those records do not establish cadence, keep the blocker and proceed through the remaining item/grant reconciliation. Do not add automatic day or rest recovery until campaign state has an explicit elapsed-time owner.
