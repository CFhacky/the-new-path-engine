# Campaign GM tools

For ordinary New Path campaign records, follow the [New Path Notion recordkeeping standard](https://app.notion.com/p/430e821484b08148b6f0dc50ed9b7d00) before creating or updating a Notion entry. A handoff packet is needed when another agent will resume the work.

Before producing or consuming a GM handoff, load the [versioned format](GM_HANDOFF_FORMAT.md). Compare the packet’s format and version with the [schema](../../schemas/gm-handoff/v1.schema.json) you can actually read. If they differ, preserve the original packet and report the mismatch before acting on it. The [shared GM handoff format](https://app.notion.com/p/430e821484b081069f11d7c27860a638) gives a private route for clients without a Git checkout.

The private server includes record filing and recovery. See [ordinary note delivery](GM_ORDINARY_DELIVERY.md) and [on-demand NPC and DMG decisions](GM_SCENES.md)
for the six scene interfaces and twelve conditional procedures. See [adventure planning and session close](GM_PLANNING.md)
for the six planning and review tools, the Rust branch evaluator, and worked examples.
See the [twenty read-only table tools](GM_TABLE_TOOLS.md) for play and encounter checks,
dispatch and delegation, logistics, forecasts, investigations, and cross-GM receipts.
Use [the routed workflow](GM_WORKFLOW.md) in the private campaign client to bind
those table checks to the existing skill files and Notion authorities.
The [read-only campaign inspections](GM_CAMPAIGN_INSPECTIONS.md) include 32
evaluators. Each has a private desktop MCP and CLI entry point. Hosted clients
use `route_campaign_inspection` in the live private scope. An installed capability
manifest reports the active release, host, registered MCP actions, and verification
receipt. Use it to check client availability.
Run any tool through a local MCP client or the Python CLI. They use the
[Play Contract](https://app.notion.com/p/3c4e821484b0818f93c0df1da2e52043)
and the [engine authority order](../../AUTHORITY.md). The tools return GM-only
material, including private beliefs and unpublished adventure details.

For GM assistants, open the 4-panel [AI DM Screen](GM_DM_SCREEN.md) first (`open_dm_screen` / `lookup_dm_table`) to route situations, inspect verified 3.5e and GURPS 4e book tables, and read active scene coherence. For live combat abilities, conditions, weapons, spells, and the authoring schema, see [the fight engine reference](../FIGHT_ENGINE_REFERENCE.md) or query `python fight.py --search <term>` and `python fight.py --inspect <selector>`.

| Tool | What the GM gets |
| --- | --- |
| `load_gm_skill` | The pinned GitHub revision, the actual files read, digests and specific missing files. Pass a skill or task such as `session_open`, `rules`, `construction`, `veil` or `translate`. The surface GM also needs its explicit arc. Use `references` for task-specific files inside the selected package. |
| `lookup_canon` | Notion Change Log matches, followed supersession links, governing-page passages and matching PC or adversary knowledge passages. The result includes recorded date and universe when they are available. A ruling is identified as controlling only when a unique exact entry links to the readable governing page and the requested scope can be verified. Multiple active candidates are preserved with their sources. |
| `check_triggers` | The live Trigger Register evaluated against the given lane, clock and phase. Returns prerequisites, sources, outcomes, evidence requirements and recorded firings that are later than the scene. Supports hypothetical predecessors and an Atiesh socket preview. |
| `resolve_rule` | Existing 3.5e and GURPS checks or a fused combat round, including source sheet links, supplied modifiers, raw dice, resulting state and proposed costs. Unsupported operations return a specific ruling question. |
| `record_campaign_change` | A read-only preview by default. Commit the exact approved event to the Canon Change Log and any allowlisted scalar fields. Returns stable event and effect IDs with a receipt for each write. |
| `validate_gm_record` | Checks a saved ordinary GM note in the published Notion format. Pass the authenticated page readback as Markdown or fetch JSON. Supply the expected source, known unsettled effect IDs or superseded receipt URLs from independent reads when available. |
| `plan_gm_record` | Reads a private page fetch, prepares one exact edit and recognizes the same filing after readback. Works with an already signed-in Notion client. |
| `keep_gm_record` | Runs private read, targeted write and readback on an installation-designated ordinary-note page. Supports filing, amendment, recovery and adoption of an existing note. |
| `inspect_nemesis_npc` | Reads a single recurring NPC by exact campaign and NPC IDs from the local Nemesis Desk, including condition, equipment, resources, learned evidence and return eligibility. |

## Campaign inspection verification

| Surface | Verified behavior |
| --- | --- |
| Archivist of Baen | All twelve ordinary-language requests selected their intended operations. Three S076 inspections finished against live sources. Historical reconstruction returned the facts the records supported and identified missing fields. Reaction and partial-close inspection returned evidence holds with no action or write plan. |
| Claude worker and HTTPS relay | The worker passed all twelve routing probes, and the relay was deployed with private-scope enforcement. Execution inside the Claude Web project remains unverified because its usage was exhausted. |
| Automated validation | The GM suite passed 279 tests, with 49 environmental skips. All six relay tests passed. |

Routing confirmation identifies the selected inspection. The three S076 receipts also verify the live preparation and operation results. See the [inspection guide](GM_CAMPAIGN_INSPECTIONS.md) for continuations and limits.

Start the private Nemesis Desk with its existing save directory before calling
`inspect_nemesis_npc`. The Desk release must support
`GET /api/campaign/{id}/npc/{npc}`. The client connects only to 127.0.0.1 and
uses port 8774 unless `GM_TOOLS_NEMESIS_PORT` is set on its host. An older save
must be explicitly opened by the Desk to upgrade it. This lookup returns GM-only
state and leaves the save, campaign clock and succession unchanged. Use the
actor's evidence and cited sources before narrating what that actor knows.

Before reporting an ordinary GM record as verified, open the saved page through the approved Notion connection and pass that result to `validate_gm_record`. A result of `valid_structure` covers formatting and the explicit comparisons requested. Check the source and any authoritative receipts before certifying the facts or account balance. The private checker can also read a saved fetch via `python -m scripts.gm_record_check note.json`. It accepts no credentials, follows no links and performs no writes. Session Logs, Canon Change Log entries, other native records and handoff packets retain their own validation procedures.

## Connect the tools

Use Python 3.11 or newer. For MCP, install `mcp` in the interpreter selected by
the client. Run the repo script as a local stdio server. The CLI uses the standard
library and the existing resolver modules in this repo.

```json
{ "command": "python", "args": ["<absolute path>/scripts/gm_tools.py", "serve"] }
```

Provide `GM_TOOLS_GITHUB_TOKEN` if the pinned repositories require authentication.
Provide `GM_TOOLS_NOTION_TOKEN` with read access to the governing pages, Canon
Change Log, Trigger Register, and knowledge ledgers. These variables are for the
server process. A chat client's connected apps are a separate connection.

For recording, the Notion integration also needs insert access to the Canon
Change Log and update access to the target pages. Set `GM_TOOLS_WRITABLE_PAGES`
to a comma-separated list of the exact page UUIDs that the recorder may patch.
Set `GM_TOOLS_EVENT_JOURNAL` to an absolute SQLite file in an existing directory.
All clients that write must use the same writer host and journal. Keep the local
journal, including pending receipts, when restarting or upgrading the server.
Notion has no compare-and-swap on page properties. Coordinate external edits
to those properties with the GM writer so an external edit can't land between
its preflight read and its write.

## Typical calls

```powershell
python scripts/gm_tools.py load-gm-skill --task session_open --arc arik-north
python scripts/gm_tools.py lookup-canon "Vault custody" --campaign-arc Arik --actor Arik
python scripts/gm_tools.py check-triggers --input trigger.json
python scripts/gm_tools.py resolve-rule --input check.json
python scripts/gm_tools.py record-campaign-change --input event.json
```

For a source-specific canon query, supply `governing_page`, plus `universe` and
`in_world_date` when those constraints matter. `knowledge` is sourced GM evidence.
Check each cited passage for whether the actor knows, suspects, is mistaken, or
has yet to learn the fact. An empty result leaves knowledge unconfirmed.
Follow `next_cursor` and check completeness flags when a result is paginated.

Start a trigger check with a lane and its precise scene date or clock value. Use
`event_query` to restrict output to matching trigger text. The tool checks dates
it can parse and returns the authored text for compound or relative deadlines.
When the GM has checked a condition and any required choice or roll, pass
`evidence` keyed by trigger page ID with `version` copied from `evidence_version`,
`satisfied: true`, and a source link. `assumed_fired` and unsourced condition
evidence are available in `hypothetical` mode. Neither mode writes. For a specific
Atiesh scenario, call with `{"atiesh_sockets":["major_arcane"]}` or use
`major_mind` or `relic`. This compares the scenario to the staff and Candlekeep
records and surfaces uncertainty about the cascade for a single non-Arcane socket.
The paired unlock also requires both major sockets in the same tenday. Set
`atiesh_same_tenday: true` only when that is part of the hypothetical.

For a check, use this request shape. The governing sheet links are fetched live.
The GM supplies the exact sheet values and costs. A `replay_seed` makes an
explicit replay, while ordinary checks draw fresh dice.

```json
{
  "operation": "check_gurps",
  "arguments": {"actor": "Arik", "label": "Example check", "skill": 13, "modifiers": {"cover": -2}},
  "sheets": {"Arik": "<Notion sheet ID>"}
}
```

For `check_35e` use `dc` in place of `skill`. For `fused_round`, supply the
existing [round schema](../../scripts/fused_round.py), including attacker
state and a cited sheet for every participant. The adapter proposes the
resulting state and costs. Record them only once the event is played.

## Record a played event

Supply `{ "event": { … } }` with these fields.

| Field | Value |
| --- | --- |
| `event_id` | Stable key for the played event, such as `U2:S123:vault-custody` |
| `played` | `true` after the event is settled in play |
| `universe`, `arc`, `lane`, `session`, `in_world_date` | Scope of the played event |
| `source`, `summary` | Notion page ID or URL for the play record, and a short description |
| `effects` | An array of consequences with `effect_id`, `kind` and `description`. For property writes also supply `page_id`, `property`, `before`, and `after`. Use a stable effect ID for each award, spend or trigger firing. |

Effect kinds are `XP`, `RESOURCE`, `TRIGGER`, `STATE`, `KNOWLEDGE`, `FACTION`,
and `INFRASTRUCTURE`. The first three require exact property replacements. Use
absolute before and after values, such as XP 100 to 125. A replacement targets
one number, checkbox, select, multi-select, plain rich-text or URL property.
Formatted text is preserved by stopping for reconciliation. The Canon Change
Log receives a source-linked receipt and a consequence list.

Review the preview. With approval, submit the same event and its `confirmation`
digest as `confirm`. Keep the event and effect IDs fixed on retry. The journal
records each write before sending it. A retry checks whether the requested
value or receipt appeared before advancing. When the outcome of a write stays
uncertain, the recorder stops and reports the blocked effect. Reconcile the
reported Notion record before processing a later event.

## Recover a pending debit across GM chats

The private `record_campaign_change` writer owns the balance update and the Canon Change Log entry together. A chat may have a connected Notion workspace without access to that writer. In that case keep the debit pending in the session handoff and send the original request to the configured private writer when available. Continue any play that does not depend on the disputed balance. Never create a substitute Change Log row, adjust the balance, mark the effect applied, or generate another roll or ID to clear a pending item.

Keep these identifiers with the played source and original dice receipt.

| Part | How to use it |
| --- | --- |
| `event_id` | One key for the whole played action. The recorder queries the **Change** title for exact equality with `GM event · <event_id>`, including both spaces and the middle dot. A page titled with the bare ID does not match. |
| `effect_id` | One stable key for each consequence inside the event. The recorder writes it in the receipt's consequence list, with kind, target page, property, and approved before/after values for a property change. Use the same key for that consequence on every retry. |
| `confirmation` | SHA-256 digest from the preview of the exact normalized event. The receipt's **Summary** starts with `GM receipt <digest>` on its own line. Preserve the original payload and digest. |
| `url` and `writes` | The writer returns the canonical event page URL. For a completed debit, its per-write result contains the expected `effect_id` with `state` equal to `applied`. `journaled` is used for consequences without a target property. |

For example, a played survey might have event ID `U2:S005:survey` and effect ID `U2:S005:survey:seal`. A successful response from the writer's journal has this shape. The URL below is illustrative.

```json
{
  "status": "recorded",
  "event_id": "U2:S005:survey",
  "url": "https://example.test/recorder-page",
  "writes": [{"effect_id": "U2:S005:survey:seal", "state": "applied"}]
}
```

1. **Read the original evidence.** Open the played source and the exact target page and property. Keep a dated opening balance as historical evidence. For the amount currently available, read the designated current balance. The original effect's before/after values describe that one transaction. Later activity may have changed the current balance again. A balance that looks right does not identify which transaction changed it.
2. **Resume on the same private writer.** Submit the identical event and its original digest as `confirm`, using the existing writer journal. With `writer_waiting`, resume the outstanding `resume_event_id` from its own approved request before retrying the waiting event. With a timeout, `blocked`, `incomplete`, or `needs_reconciliation`, retain the writer's actual status, error and any per-effect states. Let the writer re-read its target and log on retry. An unknown outcome does not authorize a second charge.
3. **Verify what finished.** For `recorded` or `already_recorded`, open the returned canonical URL and match the exact title, digest and consequence to the approved event. An `already_recorded` lookup can return just `event_id` and `url`. If the per-effect proof is missing, retrieve the original writer receipt or replay with the original confirmation on its journal. Leave the debit pending for close if that evidence remains unavailable. A search hit on a bare ID, two exact matches, a different digest, or a conflicting target requires reconciliation. Do not choose a row by its title fragment, timestamp or position in search results.
4. **Hand off one reference.** In the existing session handoff or close, cite the same canonical URL, event ID and effect ID. Supply the original receipt and effects to `reconcile_session_close`. A reference carries the already-recorded change forward. It authorizes no new Change Log entry, balance update, or milestone entry for the same effect.

## Verify locally

```powershell
python -m unittest discover -s tests -p test_gm*.py
```

Sources for API behavior are [GitHub contents](https://docs.github.com/en/rest/repos/contents#get-repository-content),
[Notion data source query](https://developers.notion.com/reference/query-a-data-source),
[Notion page creation](https://developers.notion.com/reference/create-a-page), and the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).
