# Private GM handoff

Use this format when one GM passes an open scene or an already-closed session to another agent. Use the [campaign recordkeeping standard](https://app.notion.com/p/430e821484b08148b6f0dc50ed9b7d00) to locate the governing records. Character sheets, faction and infrastructure entries, location and knowledge records, adventure plans, and the master narrative keep their own formats. A receiving agent can read those records without creating a handoff. During play, show the player only what the character can perceive.

The producing GM must emit one JSON object conforming to the [version 1 schema](../../schemas/gm-handoff/v1.schema.json). The [complete synthetic example](../../examples/gm_tools/gm-handoff-v1.json) demonstrates an accepted inspection whose payment is pending. When embedding the GM-only object in a Markdown record, put it in a single fenced JSON block. Extract the block interior for validation. Keep the source scene and close register intact. The packet indexes evidence. It grants no authority to write, book, settle, or close anything.

## What goes into the packet

| Field | Rule |
| --- | --- |
| `contract`, `version` | Use `new-path.gm-handoff` and `1.0.0`. Unknown versions or fields require reconciliation before use. |
| `campaign`, `session_id`, `handoff_id` | Supply the actual universe, lane, branch, and synthetic/live scope. Reuse the existing stable session ID. Give each distinct handoff its own ID, and reuse that ID on a delivery retry. |
| `sources` | List the private source references actually read. Each entry has a packet-local `id`, the canonical `ref`, and a `locator` such as the existing heading and original line range, block ID, ledger row, or named receipt field. In the other sections, `source` points to that entry's ID. A synthetic fixture ref is appropriate only in a rehearsal. |
| `clock` | Use the source's exact wording and identify its source. Use JSON null if no clock is established. A known hour with no known date stays exactly that. |
| `confirmed`, `plans` | Keep source text and existing Obsidian tags. `character` covers demonstrated lasting development, `faction` a change in standing or authority, `infrastructure` completed work or actual capacity, and `operational` other facts of play. A suggestion, unbooked visit or possible construction belongs in plans. |
| `custody`, `knowledge` | Separate owner, holder and physical location. An unknown detail is null. Record who personally saw, was told, or inferred each claim, and cite the source. Knowledge is scoped to that actor. A report does not establish the underlying event. |
| `rolls`, `effects` | Reference original roll IDs and receipts separately from state changes. The roll source is the stable stored evidence for sheet, modifiers, dice and result. Reuse it on retry. Never create a second roll or a replacement Change Log row. |
| `close`, `next_decision` | Leave ordinary scenes open. Record where player agency resumes, or null when no choice is established. Close only against the reviewed original Markdown and designated register. |

All top-level keys are present. Use empty arrays for sections with no supported entries. When an exchange has no new transaction, `effects` is empty. Preserve existing event and effect IDs exactly. Where play has assigned none to a possibility, record the possibility in `plans` without inventing permanent event identities.

## Settlement and replay

A quoted cost with existing IDs is `proposed`. An accepted request waiting on the writer is `pending`. For pending work, reference the exact reviewed request in `request_ref` and its original preview confirmation in `confirmation`. If either is unavailable, use null and recover it before asking the private writer to retry. A pending or proposed item can carry an independently observed `balance` and a `proposed_delta`. Keep the current account and the possible charge separate.

For `applied`, fetch the private recorder's returned URL. Confirm its exact Change title `GM event · <event_id>` and the original `GM receipt <digest>` line as described in [the writer procedure](GM_TOOLS.md#recover-a-pending-debit-across-gm-chats). Bind the same event ID, effect ID and URL to the original `recorded` or `already_recorded` response with a single matching applied write. Put that response under `receipt` and refer to the receipt page in `source`. A URL-only cold-replay response requires recovering the original per-effect proof. Until then keep it pending. A matching balance or a renamed observation is insufficient. A roll can authorize a proposed consequence without causing the corresponding debit.

For a verified Universe 2 close, read the designated register and use the [private close verifier](../../PRIVATE_CLOSE_DELIVERY.md). Copy its normalized session ID, ordinal and literal milestone ID. A successful retry has zero replay writes. Every fifth close carries the existing `U2-window-N` ID. Other ordinals use null. A preview or an issued edit awaiting verification is `pending`. This packet cannot substitute for the native U2R/U2J payload or its receipt. Preserve the original master, existing close cadence, and higher-authority rulings.

## Validation

```sh
python -m scripts.gm_handoff handoff.json
cargo test --locked --manifest-path native/Cargo.toml --bin gm-handoff
```

The Python command launches the Rust validator. Use `GM_HANDOFF_BIN` for a verified prebuilt copy. The binary accepts a filename or JSON on standard input, and can print its built-in schema and example with `--schema` and `--example`. Valid output reports zero writes and `evidence_verified: false`. Validation checks structure, source links inside the packet, settlement and close invariants. The receiving GM must still open the actual governing sources, verify their authority and privacy, and reconcile any conflict before relying on a claim. Do not send private handoffs to the public synthetic witness endpoint.

