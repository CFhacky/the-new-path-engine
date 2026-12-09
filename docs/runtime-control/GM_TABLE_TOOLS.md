# GM table tools

These seven read-only tools are available through the private GM server and its CLI. Use the campaign’s published GM desk and the [skill routing index](GM_INDEX_INTEGRATION.md).

| No. | MCP tool | Input and result |
| --- | --- | --- |
| 1 | `gate_player_declaration` | Pass the original `declaration` with its stable `declaration_id`, `declaration_source`, and `at` clock. Optional `evidence` substantiates a condition, such as exactly one open berth. Optional `stop_after` quotes the intended boundary. Returns literal `steps`, stable IDs, and the first unresolved clause. Free-form, conditional, and compound text outside the supported grammar requires an explicit player step or ruling. |
| 2 | `resume_paused_encounter` | Use `operation: "prepare"` with the exact runner `state`, `encounter`, `driver`, `engine_revision`, and `source`. Attach any existing `banked_dice` and `pending` choice. Resume with the saved `packet`, its `source` carrying the readback SHA-256 and encounter ID, and `runtime_revision`. Supports `ordered_turns` and `roster` checkpoints. Returns the confirmed cursor and saved dice plus the pending player choice or continuation input. |
| 3 | `project_paper_doll` | Pass `actor` and `items`. Supply sourced `conditions`, armor `sets`, or `base` values as needed. `compare_items` previews a second set. Returns slot, layer, assignment and condition status, typed contributions, and localized defense. A forward projection from a character sheet uses `mode` set to `hypothetical`. |
| 4 | `preflight_turn_budget` | Pass `actor`, `budget`, `abilities`, and the ordered `declaration`. Attach `player_declaration` and `paper_doll` to verify player wording and sourced condition or form gates. Returns projected cost or the exact blocked step and holds later steps behind it. Uses the actual action rules and declared shared or independent pools. |
| 5 | `audit_resource_recovery` | Pass `actor`, `clock`, `start`, `at`, `pools`, `events`, and `windows`. Supply `coverage` for a verified closing balance. Returns verified values or named gaps, including interrupted recovery, duplicate IDs, or unconfirmed openings. |
| 6 | `review_unsupported_action` | Pass `source`, `objective`, a proposed `turn`, and the ordered encounter `state`. Optional `alternatives` must be explicit and each carries its own source and unchanged objective. Returns the underlying pre-roll refusal and any supplied alternatives that passed. Player authorization and any dice are handled by the normal encounter workflow. |
| 7 | `check_player_knowledge` | Pass `actor`, `at`, `draft`, and evidence of observation or witnessed reports. Returns clause-level coverage and `player_safe_draft` only when the whole draft is supported. Share that field when present. Treat the rest as a GM receipt. |

## Evidence and sequence

Every request includes `context` with `universe`, `lane`, and the precise checkpoint `id`, plus a `sources` object keyed by the source IDs used in the body. A source carries `kind`, `url`, and `locator`. Supply the attested `context` on the source for checkpoint claims. The GM reads the actual linked page, message, ledger, or saved encounter before preparing this packet. The server checks the supplied evidence and receipts. Demo packets use synthetic evidence or explicitly hypothetical sheet state.

1. Gate the original declaration. Pass the stable step IDs and literal action text into turn preflight when checking action costs. Provide a sourced rule binding for each step. Pass the paper-doll request into preflight when equipped items, conditions, or form matter.
2. Use the existing encounter resolver after the player step and preflight are clear. On pause, prepare the exact packet. Preserve it through the approved [handoff workflow](GM_HANDOFF_FORMAT.md) when a campaign write is authorized. On readback, provide the packet, its recorded checksum, and the intended engine revision. Resume verifies them before returning the next input.
3. Use the recovery ledger for recorded cost and recovery intervals. Use unsupported-action review if a declaration cannot pass the resolver’s static checks. Check player-facing wording before exposing anything from the GM receipt.

These tools do not roll, spend, restore, move, write campaign state, or advance a clock. On missing or contradictory evidence, use the returned ruling question before proceeding.

## Run locally

Start the [private MCP server](GM_TOOLS.md#connect-the-tools) and call a tool with `{"request": {...}}`. For the CLI, save that entire object, including the `request` key, as a JSON file. Use hyphens in the command name.

```sh
python scripts/gm_tools.py gate-player-declaration --input declaration.json
python scripts/gm_tools.py project-paper-doll --input loadout.json --html > paper-doll.html
python scripts/gm_tools.py preflight-turn-budget --input turn.json
python -m unittest discover -s tests -p 'test_gm_table_*.py'
```

The paper doll HTML opens offline. Keep it private when it contains campaign data. Example packets and transport checks are available in the [CLI and MCP tests](../../tests/test_gm_table_transport.py), [equipment tests](../../tests/test_gm_table_equipment.py), and [checkpoint and recovery tests](../../tests/test_gm_table_recovery.py).
