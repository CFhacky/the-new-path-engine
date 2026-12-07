# Campaign GM tools

The server exposes sixteen tools. See [on-demand NPC and DMG decisions](GM_SCENES.md)
for the five scene interfaces and twelve conditional procedures. See [adventure planning and session close](GM_PLANNING.md)
for the six planning and review tools, the Rust branch evaluator, and worked examples.
Run any tool through a local MCP client or the Python CLI. They use the
[Play Contract](https://app.notion.com/p/3c4e821484b0818f93c0df1da2e52043)
and the [engine authority order](../../AUTHORITY.md). The tools return GM-only
material, including private beliefs and unpublished adventure details.

| Tool | What the GM gets |
| --- | --- |
| `load_gm_skill` | The pinned GitHub revision, the actual files read, digests and specific missing files. Pass a skill or task such as `session_open`, `rules`, `construction`, `veil` or `translate`. The surface GM also needs its explicit arc. Use `references` for task-specific files inside the selected package. |
| `lookup_canon` | Notion Change Log matches, followed supersession links, governing-page passages and matching PC or adversary knowledge passages. The result includes recorded date and universe when they are available. A ruling is identified as controlling only when a unique exact entry links to the readable governing page and the requested scope can be verified. Multiple active candidates are preserved with their sources. |
| `check_triggers` | The live Trigger Register evaluated against the given lane, clock and phase. Returns prerequisites, sources, outcomes, evidence requirements and recorded firings that are later than the scene. Supports hypothetical predecessors and an Atiesh socket preview. |
| `resolve_rule` | Existing 3.5e and GURPS checks or a fused combat round, including source sheet links, supplied modifiers, raw dice, resulting state and proposed costs. Unsupported operations return a specific ruling question. |
| `record_campaign_change` | A read-only preview by default. Commit the exact approved event to the Canon Change Log and any allowlisted scalar fields. Returns stable event and effect IDs with a receipt for each write. |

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

## Verify locally

```powershell
python -m unittest discover -s tests -p test_gm*.py
```

Sources for API behavior are [GitHub contents](https://docs.github.com/en/rest/repos/contents#get-repository-content),
[Notion data source query](https://developers.notion.com/reference/query-a-data-source),
[Notion page creation](https://developers.notion.com/reference/create-a-page), and the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).
