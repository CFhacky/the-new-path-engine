# Universe 2 destination lookup and played closes

The GM's private Markdown and rule profiles stay outside this repository. The service reads them in place. No destination query writes a campaign event.

## Provision the GM client

Set these environment variables on the GM MCP service and restart its client.

| Variable | Value |
| --- | --- |
| GM_TOOLS_ADVENTURE_INDEX | Absolute path to the GM's six-column unplayed adventure Markdown. |
| GM_TOOLS_ROUTE_PROFILE | Private JSON object keyed by the exact adventure title. The GM-only runtime desk holds the mappings. Each row includes lanes, places and the preferred skill. Optional clock fields have lists of allowed values. Optional requires maps fact names to booleans, with an anchor drawn from the governing page. |
| GM_TOOLS_SKILL_INDEX | Optional full skills index. Without it the bundled preferred-entry table supplies the same 54 pinned paths. |
| GM_TOOLS_SKILL_CACHE | Optional local directory containing manifest.json keyed by exact pinned GitHub URL and Git blob ID, plus one base64 file per blob named SHA.b64. Each read verifies the bytes. Other files use the existing GitHub provider. |
| GM_TOOLS_SHARED_CLOSE_URL | The common GM-only Notion register. Set the same URL on every campaign client. A caller can also provide register_url. SQLite is for isolated or explicitly single-host use. |

## On a change of destination

Call check_adventure_branch with lane, location and clock (domain, year, month, day or night). Use an empty clock object where the clock is unknown. The primary source is opened for each location match. With a connected host, pass source_reads keyed by the exact indexed URL and containing the returned text and completeness flag. Request the full source, handle truncated responses, and open secondary authorities and current lane records whenever they affect eligibility. The response discloses how it obtained the source. The preview never asserts a trip happened.

route_facts are booleans scoped to a single query. Omit an unknown. A matching cited rule can return available, blocked or uncertain. For other hooks, the GM can supply gate_reviews keyed by title with source, an exact quote, state_evidence, checked_all_gates and status. This is a human/GM assessment. Its source and justification are returned. Titles alone cannot establish availability. Unmapped rows and unplaced leads remain visible. Only a confirmed in-session decision can advance play.

The same request runs load_gm_skill for the selected packages. Read its returned files, check complete/errors, and request any additional conditional references called for by the entry. The local civic/travel fallback can ground a location without inventing a prepared encounter.

## On a played close

If a filing may already have started, use the [read-only partial-close inspection](GM_CAMPAIGN_INSPECTIONS.md) to reopen the original review and its exact destinations. Its receipt shows the accepted evidence and any missing readbacks before a GM considers the existing filing procedure below.

Read the actual master Markdown, stable session ID, section heading and any change/dice receipts. Exclude historical sessions already in the backfill. Use reconcile_session_close for preview and resolve its findings. Send the same reviewed played request with save enabled, the designated register URL and its complete current Markdown. For shared_edit_ready the host applies the returned content_update with Notion update_content. Fetch the same page again and replay the request. Report success only on already_closed. Process one shared edit at a time. If the cursor changed or the response was lost, re-read and retry the original session ID. Never fall back to a new journal on an error. An incomplete register requires reconciliation.

Use the original session wording. Treat the source title, session clock, Obsidian tags and handoff footer as context. A compact header with the session ID, Universe 2 and an explicit local clock supplies chronology and a source line. A calendar date can stay unknown. Leave a possible return under future plans until play establishes it.

For explicit claims, use Character for a demonstrated lasting change to a character, Faction for a change in standing, allegiance, authority or relationships, and Infrastructure for completed work or a change in operational capacity. A routine skill check or a single consumable debit can be useful operational evidence under Other. Keep its roll_id or effect_id, the original excerpt, and any required kind or amount. An NPC enforcing an existing limit does not establish growth. Leave a category empty when nothing changed.

Every fifth receipt includes the milestone Markdown and adds it to the same register edit. Return that Markdown in the session-close interaction. If exporting a separate file, retrieve it by the same milestone ID on retry. Neither the historical backfill nor the master narrative is overwritten. The tool does not create a daily timer, authorize a new event, or hold credentials for the host's Notion workspace.

A launcher pointing to this checkout can inherit the same five GM settings from scripts/gm_desk.private.json. This private file is ignored by git. Values supplied by the client take precedence.

A Notion-only GM may use the U2J format documented on the shared register. Each code-block line is U2J, a six-digit ordinal, and the JSON input to reconcile_session_close, separated by spaces. New native U2J records include clock_metadata_version set to 1 so the clock is displayed as source metadata. Historical unversioned records retain their original rendering. Include played, reviewed, universe, the original source heading line in source_first_line, and only that exact section in master_markdown. Include any required claims and change or roll receipts. Add the readable excerpts and the fifth milestone in the same edit. Both forms are checked together on the next executable read. Use a lane-qualified stable session ID when an old bare session label has multiple meanings.
