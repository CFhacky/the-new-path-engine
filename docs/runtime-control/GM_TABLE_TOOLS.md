# GM table tools

These twenty read-only tools are available through the private GM server and its CLI. Use the campaign’s published GM desk and the [skill routing index](GM_INDEX_INTEGRATION.md).

| No. | MCP tool | Input and result |
| --- | --- | --- |
| 1 | `gate_player_declaration` | Pass the original `declaration` with its stable `declaration_id`, `declaration_source`, and `at` clock. Optional `evidence` substantiates a condition, such as exactly one open berth. Optional `stop_after` quotes the intended boundary. Returns literal `steps`, stable IDs, and the first unresolved clause. Free-form, conditional, and compound text outside the supported grammar requires an explicit player step or ruling. |
| 2 | `resume_paused_encounter` | Use `operation: "prepare"` with the exact runner `state`, `encounter`, `driver`, `engine_revision`, and `source`. Attach any existing `banked_dice` and `pending` choice. Resume with the saved `packet`, its `source` carrying the readback SHA-256 and encounter ID, and `runtime_revision`. Supports `ordered_turns` and `roster` checkpoints. Returns the confirmed cursor and saved dice plus the pending player choice or continuation input. |
| 3 | `project_paper_doll` | Pass `actor` and `items`. Supply sourced `conditions`, armor `sets`, or `base` values as needed. `compare_items` previews a second set. Returns slot, layer, assignment and condition status, typed contributions, and localized defense. A forward projection from a character sheet uses `mode` set to `hypothetical`. |
| 4 | `preflight_turn_budget` | Pass `actor`, `budget`, `abilities`, and the ordered `declaration`. Attach `player_declaration` and `paper_doll` to verify player wording and sourced condition or form gates. Returns projected cost or the exact blocked step and holds later steps behind it. Uses the actual action rules and declared shared or independent pools. |
| 5 | `audit_resource_recovery` | Pass `actor`, `clock`, `start`, `at`, `pools`, `events`, and `windows`. Supply `coverage` for a verified closing balance. Returns verified values or named gaps, including interrupted recovery, duplicate IDs, or unconfirmed openings. |
| 6 | `review_unsupported_action` | Pass `source`, `objective`, a proposed `turn`, and the ordered encounter `state`. Optional `alternatives` must be explicit and each carries its own source and unchanged objective. Returns the underlying pre-roll refusal and any supplied alternatives that passed. Player authorization and any dice are handled by the normal encounter workflow. |
| 7 | `check_player_knowledge` | Pass `actor`, `at`, `draft`, and evidence of observation or witnessed reports. Returns clause-level coverage and `player_safe_draft` only when the whole draft is supported. Share that field when present. Treat the rest as a GM receipt. |
| 8 | `trace_dispatch_delivery` | Supply `clock`, `at`, `dispatch`, and `events` for one packet. Distinguishes sender dispatch, custody changes, arrival, delivery, opening, reading, and acknowledgment. With `viewer`, returns only their observed edges and contents they are recorded as having read. |
| 9 | `forecast_cross_lane_clocks` | Supply `advance` (a wait, rest, or crossing), `clocks`, and any attested `conversions` and due `events`. Returns exact preview ticks, newly crossed deadlines, and unresolved clocks. A conversion requires matched source and destination anchors and a fixed ratio. |
| 10 | `check_office_mandate` | Supply `clock`, `at`, `office`, `actor`, `action`, `target`, `rule`, and `events`. Optionally supply an `initial` officeholder or the exact `proceeding`. Checks appointment and action steps in order, including quorum and the current office term. |
| 11 | `check_crew_availability` | Supply `clock`, `at`, a staffing `request`, `members`, `commitments`, `travel`, and `coverage`. Returns an availability count or lower bound for the requested location, watch, role or unit. Counts relief only after the substitute can arrive and actually take the duty. |
| 12 | `forecast_route_supply` | Supply `clock`, `start`, `load_unit`, `carrier`, `stock`, `legs`, and `resupplies`. Calculates carrying limits, consumption in elapsed time, reserve, finite replenishment and the first unfunded point. |
| 13 | `audit_treasury_commitments` | Supply `account`, `currency`, `clock`, `start`, `at`, `opening`, and `entries`. Supply `coverage` for verified closing totals. Use integer amounts in the smallest unit of one currency. Each entry names the source balance and, where applicable, an obligation ID. Pledges, commitments, holds, cash paid, free cash and funding shortfalls are shown separately. |
| 14 | `forecast_project_critical_path` | Supply `project`, `clock`, `now`, `source`, and `tasks` with attested duration, dependencies, and gates. Optional `targets` limit the forecast. Returns earliest finish where supported, tied critical dependencies and the missing or blocked items preventing a finish estimate. |
| 15 | `preview_delegated_order` | Supply `clock`, `at`, `order`, and `grant`. Attach `mandate` for an office-gated action and `delivery` for an order tied to a dispatch. Returns an authorized brief and choices delegated to the subordinate, with reserved or unsupported decisions routed back to the issuer. |
| 16 | `preview_world_moves_while_waiting` | Supply the #9 clock data, a `viewpoint`, and `moves` with their current prerequisites and delivery routes. Include a sourced `description` for the GM view when available. Shows which recorded moves enter the proposed wait, which remain blocked, and how and when a viewpoint could learn them. |
| 17 | `compare_campaign_checkpoints` | Supply `before` and `after` accepted close receipts, the complete shared register `readback`, and its `source` with SHA-256 of the exact Markdown. Use the normalized newer session ID as `context.id`. Reports confirmed changes, earlier appearances, plans, effect IDs and intervening-close count. |
| 18 | `build_investigation_evidence_board` | Supply `clock`, `at`, `viewer`, `hypotheses`, `evidence`, `links`, and optional `discriminators`. Keeps attributed accounts and shared origins visible, groups evidence for and against each explanation, and gives a viewpoint view using separately attested access. |
| 19 | `preview_ruling_change` | Supply the check `operation`, `current` and `proposed` versions, `clock`, `effective_at`, and `cases`. Replays the same supplied dice through the existing 3.5e DC or GURPS skill check for prospective cases. Archived and resolved cases require their original receipt identity and digest. |
| 20 | `verify_cross_gm_receipt` | Supply `source`, `format`, `receipt`, and the independent evidence required by the native format. Supports `session_close`, `campaign_change`, `ordinary_record`, and `handoff`. For ordinary records use the native record ID as `context.id`. Distinguishes verified delivery, replay, pending proof, and a conflict or invalid packet. |

## Evidence and sequence

For campaign play with Arik or Shi’van, start with `run_gm_workflow`. It opens the campaign, lane, resume and operations authorities, reads the applicable recordkeeping procedure, and loads the matching master file, arc references and specialist packages through the pinned skill loader. Use the material it returns before preparing the individual checks. The table tools below can also run on their own for development and inspection.

Every request includes `context` with `universe`, `lane`, and the precise checkpoint `id`, plus a `sources` object keyed by the source IDs used in the body. A source carries `kind`, `url`, and `locator`. Supply the attested `context` on the source for checkpoint claims. The GM reads the actual linked page, message, ledger, or saved encounter before preparing this packet. The server checks the supplied evidence and receipts. Demo packets use synthetic evidence or explicitly hypothetical sheet state.

1. Gate the original declaration. Pass the stable step IDs and literal action text into turn preflight when checking action costs. Provide a sourced rule binding for each step. Pass the paper-doll request into preflight when equipped items, conditions, or form matter.
2. Use the existing encounter resolver after the player step and preflight are clear. On pause, prepare the exact packet. Preserve it through the approved [handoff workflow](GM_HANDOFF_FORMAT.md) when a campaign write is authorized. On readback, provide the packet, its recorded checksum, and the intended engine revision. Resume verifies them before returning the next input.
3. Use the recovery ledger for recorded cost and recovery intervals. Use unsupported-action review if a declaration cannot pass the resolver’s static checks. Check player-facing wording before exposing anything from the GM receipt.
4. For delegation, trace the dispatch, check the actual holder of the office and recorded authority, then preview the exact order. Use crew, supply, and treasury inputs for the same watch when a proposed operation competes for those resources.
5. For elapsed time, forecast the relevant clocks and then preview due world moves. Check the separately cited development and discovery channel before narrating what a character has learned. A project finish only accounts for shared-resource gates and dependencies in the supplied schedule.
6. For a GM handoff, compare the accepted close entries and verify the underlying receipt against its designated source. Preserve pending effects as pending. For a new ruling, compare prospective candidates at its stated effective tick while retaining the original archived receipts.

These tools do not roll, spend, restore, move, write campaign state, or advance a clock. On missing or contradictory evidence, use the returned ruling question before proceeding.

## Run locally

Start the [private MCP server](GM_TOOLS.md#connect-the-tools) and call a tool with `{"request": {...}}`. For the CLI, save that entire object, including the `request` key, as a JSON file. Use hyphens in the command name.

```sh
python scripts/gm_tools.py gate-player-declaration --input declaration.json
python scripts/gm_tools.py project-paper-doll --input loadout.json --html > paper-doll.html
python scripts/gm_tools.py preflight-turn-budget --input turn.json
python scripts/gm_tools.py forecast-cross-lane-clocks --input clocks.json
python scripts/gm_tools.py audit-treasury-commitments --input treasury.json
python scripts/gm_tools.py verify-cross-gm-receipt --input handoff-proof.json
python -m unittest discover -s tests -p 'test_gm_table_*.py'
```

The paper doll HTML opens offline. Keep it private when it contains campaign data. Run a synthetic forecast from the repository root with the same request used by the MCP transport test.

```sh
python -c 'import json, sys; sys.path.insert(0, "tests"); from test_gm_table_transport import public_test_cases; print(json.dumps({"request": public_test_cases()["forecast_cross_lane_clocks"][0]}))' | python scripts/gm_tools.py forecast-cross-lane-clocks
```

The [CLI and MCP tests](../../tests/test_gm_table_transport.py) link all twenty runnable synthetic packets. See also the focused [dispatch](../../tests/test_gm_table_dispatch.py), [clock and project](../../tests/test_gm_table_forecast.py), [logistics](../../tests/test_gm_table_logistics.py), [treasury and investigation](../../tests/test_gm_table_ledgers.py), and [receipt and ruling](../../tests/test_gm_table_audit.py) cases.
