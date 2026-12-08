# Adventure planning and session close

All six tools are available through the same MCP server and Python CLI as the
[original GM tools](GM_TOOLS.md). The four planning tools share a source model.
The impact report reads documents directly. Session close reads the master Markdown.

| MCP name | CLI subcommand | Result |
| --- | --- | --- |
| `check_adventure_branch` | `check-adventure-branch` | Available, blocked, conditional and reachable scenes, with prerequisite evidence, actors and authored alternatives |
| `check_continuity` | `check-continuity` | Overlapping commitments, custody conflicts, commissioning dates, travel gaps and unverified clocks |
| `npc_decision_brief` | `npc-decision-brief` | Sourced objectives, orders, means, beliefs, ranked moves, costs and abandonment conditions |
| `trace_information` | `trace-information` | Possible report paths from supplied witnesses, with earliest possible arrivals, distortions and blocked transmissions |
| `ruling_impact_report` | `ruling-impact-report` | Search hits with source locations and a reverse-link traversal of dependent documents |
| `reconcile_session_close` | `reconcile-session-close` | Prose, dice and change discrepancies, plus one durable Markdown index per five saved U2 sessions |

Pass a JSON file using `--input request.json`, or pipe JSON into the subcommand.
A GM-only MCP client can pass the same object as tool arguments.

## Candlekeep acceptance case

The [Candlekeep model](../../examples/gm_tools/candlekeep.json) is a dated
development example compiled from the locked party correction, LOG-1164 and
Ithric's proposed trail. Its source map gives the Notion URL and locator for
each record. The model distinguishes confirmed outcomes, fixed prep, proposals
and unknowns. Refresh source records before treating any dated example as
current. Supply another model with the `model` argument or configure
`GM_TOOLS_PLANNING_MODEL` as a JSON file or a Notion page URL. The Notion page
must hold one JSON model in a single code block. It is fetched when the tool runs.
An uncovered adventure or NPC needs
its relevant sources mapped before the tool can assess it.

```json
{"assumptions":{"vault_access":true}}
```

In the branch checker this leaves Frieren's reading available, the Ketil-dependent
pursuit blocked and the paired operation conditional on the Arcane installation.
An available predecessor still has to occur. Only explicitly completed scenes
satisfy completion requirements. An assumption applies to this preview only.

In the continuity checker try Lirien, place `Restricted Vault`, start 2, end 3,
clock `Hammer 1499 operation day`, and lane `proposed pursuit`. The periphery
assignment conflicts. Times use the same named clock and half-open intervals.
A route's minimum is directional and must have a source. Different clocks and
uncertain records are reported. Set `custodian` to check possession.

For an NPC brief use `{"actor":"Lirien"}`. Add `advance_brief` and `contact_occurs`
as true assumptions to test the observed approach. Moves, costs and abandonment
conditions are GM proposals. The tool ranks the authored options against the
actor's beliefs and circumstances.

For information propagation, supply `fact`, `witnesses`, `at`, and `clock`.
The reader can set `assumptions` and an optional `horizon`. Channels must carry
the given fact, or explicitly carry all facts. A missing delay stays unknown.
A possible delivery never updates the recipient's knowledge ledger.

## Rust transition

Build the new planning executable with the existing native package.

```sh
cargo build --locked --release --bin gm-plan --manifest-path native/Cargo.toml
```

The branch checker automatically selects the release binary if available. Set
`GM_TOOLS_PLANNING_BACKEND=rust` to require it or `python` to select the reference
implementation. An explicit executable path is supported with
`GM_TOOLS_PLANNING_BIN`. The receipt identifies the backend. Errors from a selected
native backend propagate to the caller. The existing combat executable remains
the default Cargo run target.

The Rust process accepts newline-delimited JSON with `version: 1`, `scope:
"preview"`, the scenario's three-valued facts, scene graph, and completed scene
IDs. It evaluates the full prerequisite graph and returns statuses and evidence
gaps. The Python adapter attaches references and suggested alternatives. The
other five new tools currently run in Python.

## Ruling impact reports

Provide `ruling`, `source` and a list of distinctive `terms`. All terms on one
line or Notion block produce a review hit. Optional `retired_wording` identifies
literal old formulations. Optional `dependencies` adds named records to the
backlink search. Findings are candidates for human review, including old wording
quoted correctly in a historical entry.

Set `GM_TOOLS_REVIEW_ROOTS` to campaign vaults, skill checkouts, or engine roots
using the host path separator. The default is this repository. Pass selected
Notion page IDs as `notion_pages` to include live pages using the existing Notion
connection. The report discloses skipped files, incomplete reads and limits.
Images, binary sheets and PDFs require text extraction before they can be searched.

## Closing a session

1. Set `GM_TOOLS_MASTER_LOG` to the master Markdown file or pass its text as
   `master_markdown`. Supply the exact session heading, source name and stable
   session ID. Prefer the canonical global ID when one exists. Disambiguate
   historical local numbering with a lane-qualified ID.
2. Preview the close. Omitting claims proposes categorized milestone bullets from
   the master, preserving their exact wording. Use the returned lines and candidate passages to
   prepare claims with literal `excerpt`, `area` (Character, Faction, Infrastructure,
   Other), and `status` (confirmed or plan). Optional `line` disambiguates repeated
   wording. The GM reviews the whole section for events a keyword scan can miss.
   A falsely flagged signal can carry a `review_note`. A future-looking line needs
   a `confirmation_source` to be included as confirmed.
3. For material XP, spend and knowledge changes, supply `kind` (XP, RESOURCE,
   KNOWLEDGE) and a stable `effect_id`. Pass confirmed recorder receipts under
   `changes`, optionally wrapped as `{"session":"S123","receipt":{...},"effects":[...]}`.
   Include before and after values from the event when checking a signed `amount`.
   For a rolled claim, use `roll_id` and optional boolean `success`, and pass the
   matching `{"id":"roll-1","receipt":{...}}` under `rolls`.
4. At session close, call with `played: true`, `reviewed: true`, and `save: true`
   after findings have been resolved. `GM_TOOLS_CLOSE_JOURNAL` must be an absolute
   SQLite file path in an existing directory shared by callers on one host.
   An existing backfill stays in place. Begin submitting newly completed sessions
   after that baseline. A preview or hypothetical never increments the count.

On closes 5, 10, 15 and so on, the same transaction saves the window, with the
original session tags, chronology, verbatim excerpts and source line numbers.
The tool exports it as a separate Markdown file beside the journal, or under
`GM_TOOLS_MILESTONE_DIR`. A retry returns the same window and repairs a missing
export. A manually edited export is preserved and reported. The prose and the
historical milestone index are never modified. Only saves through the close
tool feed its counter; it performs no daily polling.
