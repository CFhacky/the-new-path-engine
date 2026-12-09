# Read-only campaign inspections

Use `route_campaign_inspection` in the private live Universe 2 GM connection. Pass the player's original wording. The route identifies the inspection, opens the established campaign lane and record authorities through the project's authenticated Notion connector, and delivers the pinned campaign instructions. This checkout also registers the 32 typed evaluators as individual MCP and CLI entry points. Check the installed desktop launcher separately for its active revision and tool list.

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
| List actual installed operations, scope and verification | `inspect_installed_capabilities` | Installed FastMCP registry and release-matched verification receipt |
| Resume the current point of a named lane | `inspect_multi_lane_resume` | Campaign Lane Router, controlling card or close, and linked owner rulings |
| Test a route's source access | `inspect_source_bindings` | Authoritative deployment bindings, private Notion credential and native mounts |
| Resolve the exact NPC identity and aliases | `inspect_npc_identity` | Civilian NPC procedure, NPC register, canonical page and scoped Nemesis evidence |
| Compare the same private read in both actual projects | `compare_project_regression` | Same input digest, ruling sources, visibility, effects and approved project receipts |
| Inspect translation and executable ability binding | `inspect_ability_bindings` | Encounter procedure, fused chassis, Conversion Dictionary and ratified sheet |
| Replay a fixed combat ledger on both engines | `compare_combat_parity` | Fixed recorded dice, event costs and outcomes in Python and Rust |
| Find overlapping events or clock obligations | `inspect_event_collisions` | Downtime forecast, clock sync, trigger and consequence registers |
| Check deferred triggers and eligibility | `inspect_deferred_check_queue` | Trigger and consequence records, exact clock and authorized phase |
| Explain conflicting canon claims | `inspect_authority_discrepancies` | Ruling workflow, exact claim excerpts and authority order |
| Find a permitted substitute for an NPC's obligation | `inspect_npc_substitutions` | Delegation, organizational operations, NPC roles and crew availability |
| Recover the accepted handoff after an interruption | `inspect_interrupted_handoff` | Same branch, first pending choice and shared register receipts |
| Preview witness briefing delivery | `preview_debrief_delivery` | Dispatch, Knowledge Propagation and delivered witness evidence |
| Prepare a redacted player recap | `build_redacted_player_recap` | Played canon, disclosure receipts and knowledge audit |
| Walk dependencies of a proposed correction | `inspect_retcon_impacts` | Ruling, canon change records, Trigger register and knowledge evidence |
| Evaluate placements across itinerary legs | `inspect_adventure_itinerary` | Downtime and atlas authorities, clocks and the 94-entry adventure catalog |
| Bind scene geometry to a movement or witness check | `inspect_atlas_geometry` | Logistics, atlas revision, existing Locations register and scene geometry |
| Inspect a live paper-doll loadout | `inspect_live_loadout` | Ratified sheet, equipped inventory, recorded conditions and paper-doll calculator |
| Check a proposed response against governing procedure | `inspect_pre_response_procedure` | Pinned source excerpts, reopened receipts, knowledge, player choice and stop |
| Replay disclosure of a rumor and its correction | `replay_npc_belief_corrections` | Dispatch, NPC register, Knowledge Propagation and Faction Beliefs |

## Hosted continuation

1. Call the route with `scope: "universe-2-readonly"` and the original wording. The installed manifest works on the authenticated scope alone. A resume request with one named lane has the route resolve its checkpoint from the current authorities. For another request with unresolved context, open the current lane router in the same project and pass the exact `source_readback.context` with `universe`, `lane` and checkpoint `id`. If the wording selects several inspections, choose the applicable `inspection` identified by the intent. Keep the same wording on subsequent calls.
2. Fetch the `next_reads` through the existing authenticated Notion connector. Send each complete original result as `source_readback.pages[exact_url]` under the returned `inspection_id`. Preserve page identity, metadata, Markdown, and original child links. Use a single call per large page. Leave a missing route or original source unresolved.
3. Read each `reading_skills` segment, then execute the exact `next_call`, including `skill_cursor`. If a response is lost, retry the exact previous request. The cursor pins the page to replay while the same inspection process retains the token. All segment bytes are from the pinned files. The receipt records delivery and hashes. A delivered skill does not certify that a client applied its procedure.
4. At `inputs_required`, use the returned `input_fields` and procedure to prepare the cited packet. Pass each exact opened excerpt as `source_readback.bindings[source_id]` and include the returned `preparation` digest. Fetch any additional requested originals in the project and resubmit the same packet with their bindings. A hold identifies the missing evidence.
5. A configured Arik–Hell S076 historical route parses the exact ratified sheet, lane ruling, recovered close and resume card without asking the player to transcribe fields. It retains unknown current resources and full loadout gaps when those records do not establish them.

The source-binding report can diagnose an inaccessible dependency by name or authorized locator instead of making a successful project fetch a prerequisite. Results distinguish the credential used by the serving installation from the existing signed-in project Notion route. A Notion `read_kind` of `page` confirms metadata access. Complete page content and sheet-field bindings have their own source checks. A native save or model probe reports its configured source and digest without returning its contents.

The manifest distinguishes registered MCP actions from backend evaluators reachable through the router and labels the serving installation. A verification receipt must match the live release, scope and client. The cross-project runner keeps an absent project receipt pending and identifies supplied transcripts that have yet to be independently attested.

For an automatic lane resume, read the active lane card or accepted close and its exact linked rulings. The Arik–Span route recovers the accepted close, the linked trigger state and any pending decisions in the controlling record. Keep the lane's own clock and explicitly governed roles distinct from other Arik lanes.

### Exact evidence for typed inspections

The hosted reaction, world-state, artifact, agreement, attribution, advancement, historical state, and hypothetical-branch tools need more than an excerpt that happens to occur in an opened page. Give the exact structured inspection packet from a controlling source. Its JSON fields are `format` with value `gm-inspection-evidence-v1`, `inspection`, `context`, and either the complete typed `request` or its canonical `input_sha256`. The packet or digest must already occur in the designated governing record. Exact historical records can also be opened as their typed JSON or a marker with `format`, `inspection`, `context`, and the existing `record_sha256`. Do not generate a digest from a new packet and use that digest as its authority. A missing proof returns an evidence hold before the hosted evaluator runs. The existing automatic S076 and reviewed partial-close paths still read their own exact source sets. The standalone typed calculators still use the authorized inputs supplied by their caller.

The pre-response procedure check uses the inspection the draft is answering. Name it in the ordinary wording or supply `source_readback.target_inspection` at the start when the wording can refer to more than one. The router chooses the target workflow, its pinned skill files, and the required original source reads. The checklist can add requirements. The target and its required reads apply regardless of what the submitted checklist names. To count a successful operation, bind its exact routed JSON receipt or the recorded standalone JSON envelope containing `tool` and `report`. A hash and tool label alone are insufficient. The receipt must identify that operation, match the same checkpoint, have an accepted terminal result, and retain the read-only boundary. The check applies only to the supplied draft and the scope the evidence establishes.

For an interrupted close, the original approved packet stored at the designated source must match the submitted packet. Reopen each exact reviewed destination. The resulting plan is advisory and carries no write authorization. Native recorder evidence, already-applied effects, and the milestone retain their original IDs and receipts.

At the verified S076 Hell Day 7 freeze, reaction inspection can return a sourced evidence hold when there is no exact pending event packet. Partial-close recovery reads the complete shared register and reports the current cursor and whether it contains an accepted S076 close receipt. This hold contains an empty resume plan and identifies the original review and readbacks needed for further inspection. Supplied typed inputs continue through the full evaluators.

The temporary readback collector accepts at most eight active sessions on one MCP process, up to 32 readback sources and 1 MiB per session, and expires them after twenty minutes. Completed sessions can be evicted for a new inspection. No campaign state or temporary source content is written to durable storage. Continue on the transport that issued the token.

## Private desktop use

Each operation accepts an existing typed `request` and returns a source-aware inspection receipt. Use the exact `context` and authoritative data produced by the established workflow. The CLI commands use hyphens, for example `python scripts/gm_tools.py inspect-reaction-windows --input request.json`. Put the typed packet inside the outer `{"request": {...}}` envelope. Use the private routed operation for the installation manifest, native source probe, governed resume, and pre-response procedure evidence because their standalone wrappers lack those providers. CLI fixtures and workflow tests are synthetic by default. A synthetic result exercises the software and supplies no campaign fact.

The hosted operation is additive to `route_campaign_recovery` and the existing rule, NPC, and continuity previews. Both native and relay transport retain their prior scopes and credentials. Deployment checks should separately record discovery, transport, source preparation, successful evaluator receipts and the actual in-project result.
