# Use the campaign skill and record routes

Use `run_gm_workflow` for a read-only table task in the Arik or Shi’van lanes. The existing [Campaign Router](https://app.notion.com/p/388e821484b081ad9acce6b3dd09f790), [Lane Router](https://app.notion.com/p/388e821484b081c38768c95147c11b31), [Resume Router](https://app.notion.com/p/3c4e821484b08106ae12f50082ed43ff), and [Session Operations Router](https://app.notion.com/p/388e821484b081bd8fe2dae92dc6ba28) govern selection. The matching arc can share skill files with another lane while keeping a separate clock and exact resume authority.

1. Pass `context` and the applicable `workflow`. `context.id` identifies the point being considered, not a substitute in-world date. Where the router requires a scope choice, use its exact matching `lane_source`. The source receipts show which pages were opened, how they were read, and whether a required page was unavailable. The private server uses its Notion connection, or the GM can supply the complete read from its own authenticated Notion connector as `source_reads` keyed by exact URL.
2. Read the returned skill files. They contain campaign dispatch, the active arc of the surface master, the shared session protocol, and routed specialists. Use the relevant references and the actual entity, sheet, governing module, saved ledger, or evidence indicated by the procedure. Templates and indexes are useful for finding the record. A blank template cannot establish played facts.
3. Send the same workflow with the returned `preparation` digest and `inputs` for the table checks. Input packets use the exact checkpoint returned by the route. The workflow reads and checks its authorities again, then runs the selected checks in dependency order. If the sources or skill files changed, it returns the new preparation before any table check runs. Keep the receipt with the GM work when needed.
4. Use the native record only when an actual played change warrants filing. The [Recordkeeping Standard](https://app.notion.com/p/430e821484b08148b6f0dc50ed9b7d00) routes session logs, prose, canonical changes, ordinary notes, and native registers. Use [the existing ordinary writer](GM_ORDINARY_DELIVERY.md), [the handoff contract](GM_HANDOFF_FORMAT.md), or the session-close procedure, as their scope applies. Reopen the record through its original ID and verify the destination readback. The workflow receipt itself is a zero-write preview.

| Workflow | Normal inputs |
| --- | --- |
| `encounter` | Player declaration, turn budget, any required paper-doll state, and a specific unsupported-action review when a turn is refused. |
| `resume` | Exact paused encounter packet or resource recovery ledger. |
| `npc_scene` | Existing civilian scene evaluator inputs and any player-knowledge check. |
| `investigation` | Investigation evidence board and any player-facing knowledge check. Choose the intelligence specialty for formal intelligence operations. |
| `dispatch` | Delivery ledger and, when the action requires it, the recorded office procedure. |
| `delegation` | Delegated order with mandate and delivery evidence as applicable. Crew, route supply, and treasury are additional checks when the order draws on them. |
| `downtime` | One clock forecast or world-move forecast. The world-move forecast includes the shared clock evaluation. |
| `logistics` | Crew or route supply inputs, or both. |
| `treasury` | Opening balance, transaction entries, and ledger coverage. Choose the actual account specialty if applicable. |
| `project` | Critical-path inputs for the designated project and its attested dependencies. |
| `ruling` | Prospective ruling comparison using the original archived receipts and supplied dice as applicable. |
| `handoff` | Cross-GM receipt verification and, where relevant, comparison of accepted close checkpoints. |

Tool inputs are keyed by the names in the [table tools reference](GM_TABLE_TOOLS.md). On the CLI pass a JSON object with a single `request` key to `python scripts/gm_tools.py run-gm-workflow --input request.json`. The private MCP operation takes the same envelope.

The receipt records the source access method, exact skill files, and actual tool runs. Some tools need typed inputs derived from the opened source, such as an item type, clock tick, or ledger amount. The GM attaches the supporting locator when binding those values. Follow the [Play Contract](PLAY_CONTRACT.md) when a ruling, a recovery prohibition, or an unresolved player choice controls the next action.

## Read-only campaign inspections

Use [the private inspection route](GM_CAMPAIGN_INSPECTIONS.md) for a question about a reaction window, historical state, partial close, or any of the other nine inspection operations. Pass the original wording and follow the returned source and skill continuations for the exact checkpoint. An evidence hold identifies what is missing and carries zero writes, rolls, or time advance.

## Held Arik recovery

For a question such as “What is next at Skyreach and who can speak for what?”, pass the player's wording to the local workflow as text. Use the same wording with the authenticated hosted `route_campaign_recovery` operation in the live read-only scope. The route resolves the named Avernus resume authority and its S076 recovery boundary, reads the applicable trigger and deferred records, checks named witness roles and player knowledge, and records the verified skill files and actual checks. The scope ends at the held landing. Reports carry zero writes, zero rolls and no time advance.

If the hosted service credential cannot read a governing page or register, the GM follows `required_live_reads` using the campaign project's existing authenticated Notion connector. The response specifies the four starting pages, the links to follow, the exact excerpts to keep, and the two register queries. Keep the actual linked markup inside each excerpt and pass both query results intact. Submit the resulting `source_readback` to the same operation in the same interaction. The player supplies only their ordinary request. The receipt distinguishes direct service reads from project Notion readback.
