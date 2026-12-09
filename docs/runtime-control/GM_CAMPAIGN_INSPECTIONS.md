# Read-only campaign inspections

Use `route_campaign_inspection` in the private live Universe 2 GM connection. Pass the player's original wording. The route identifies the inspection, opens the established campaign lane and record authorities through the project's authenticated Notion connector, and delivers the pinned campaign instructions. The twelve typed evaluators also have individual MCP and CLI entry points in the private desktop toolkit.

The inspection never opens a new turn, rolls dice, moves a clock, applies an effect, files a close, charges a ledger, or makes a player choice. Hosting uses the existing live private scope. The public witness and synthetic acceptance clients have separate registration and transport authorization.

| Goal | Operation | Existing workflow |
| --- | --- | --- |
| Order a Ready, immediate, defense, or counter window | `inspect_reaction_windows` | Encounter, declaration gate, turn budget and fused defense |
| Track a sustained, suppressed or expiring effect | `inspect_persistent_effects` | Encounter and the named clock conversion |
| Recover the sheet and accepted state from a named checkpoint | `inspect_historical_state` | Resume and exact historical evidence |
| Recover an artifact's owner, holder or attunement | `inspect_artifact_custody` | Encounter and the Artifacts register |
| Check an intelligent item's intervention | `inspect_intelligent_item` | Encounter, ratified item record and native `item_conflict` |
| Compare a proposal to accepted agreement clauses | `inspect_oath_bargain` | Delegation, governing terms and Canon Change Log |
| Trace credit or blame to an audience | `inspect_attribution` | Investigation, Faction Beliefs and Knowledge Propagation |
| Inspect the site an expedition is returning to | `inspect_expedition_site` | Encounter, keyed site, locations and party ledger |
| Check entry permission and physical evidence | `inspect_access_permissions` | Delegation, exact location, credential and office mandate |
| Recover an interrupted close | `inspect_partial_close` | Handoff, Session-End, original review packet and shared close register |
| Reconcile earned, awarded or applied advancement | `inspect_advancement` | Resume, accepted grant ledger, close and Canon Change Log |
| Compare two counterfactual branches | `compare_hypothetical_branches` | Resume, existing declaration, budget, clock, treasury and knowledge checks |

## Hosted continuation

1. Call the route with `scope: "universe-2-readonly"` and the original wording. If context is unresolved, open the current lane router in the same project and pass the exact `source_readback.context` with `universe`, `lane` and checkpoint `id`. If the wording selects several inspections, choose the applicable `inspection` identified by the intent. Keep the same wording on subsequent calls.
2. Fetch the `next_reads` through the existing authenticated Notion connector. Send each complete original result as `source_readback.pages[exact_url]` under the returned `inspection_id`. Preserve page identity, metadata, Markdown, and original child links. Use a single call per large page. Leave a missing route or original source unresolved.
3. Read each `reading_skills` segment, then execute `next_call`. All segment bytes are from the pinned files. The receipt records delivery and hashes. A delivered skill does not certify that a client applied its procedure.
4. At `inputs_required`, use the returned `input_fields` and operation procedure to prepare the cited packet. For each operation source, pass its exact opened excerpt as `source_readback.bindings[source_id]`. Include the returned `preparation` digest. Fetch additional requested evidence in the project and submit the same packet and bindings again. The service checks the evidence binding. The operation reports unknown, unsupported, pending, conflict or complete coverage at the field or action level.
5. A configured Arik–Hell S076 historical route parses the exact ratified sheet, lane ruling, recovered close and resume card without asking the player to transcribe fields. It retains unknown current resources and full loadout gaps when those records do not establish them.

For an interrupted close, the original approved packet stored at the designated source must match the submitted packet. Reopen each exact reviewed destination. The resulting plan is advisory and carries no write authorization. Native recorder evidence, already-applied effects, and the milestone retain their original IDs and receipts.

At the verified S076 Hell Day 7 freeze, reaction inspection can return a sourced evidence hold when there is no exact pending event packet. Partial-close recovery reads the complete shared register and reports the current cursor and whether it contains an accepted S076 close receipt. This hold contains an empty resume plan and identifies the original review and readbacks needed for further inspection. Supplied typed inputs continue through the full evaluators.

The temporary readback collector accepts at most eight active sessions on one MCP process, up to 32 readback sources and 1 MiB per session, and expires them after twenty minutes. Completed sessions can be evicted for a new inspection. No campaign state or temporary source content is written to durable storage. Continue on the transport that issued the token.

## Private desktop use

Each operation accepts an existing typed `request` and returns a source-aware inspection receipt. Use the exact `context` and authoritative data produced by the established workflow. The CLI commands use hyphens, for example `python scripts/gm_tools.py inspect-reaction-windows --input request.json`. CLI fixtures and workflow tests are synthetic by default. A synthetic result exercises the software and supplies no campaign fact.

The hosted operation is additive to `route_campaign_recovery` and the existing rule, NPC, and continuity previews. Both native and relay transport retain their prior scopes and credentials. Deployment checks should separately record discovery, transport, source preparation, successful evaluator receipts and the actual in-project result.
