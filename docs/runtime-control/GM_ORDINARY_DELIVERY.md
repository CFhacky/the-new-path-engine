# Keep an ordinary campaign record

The GM can take a single instruction such as “File what happened here and leave the next GM a handoff.” The GM identifies the record type, fetches the governing source, files in the established destination, verifies the saved record and gives the player its link. Use [the campaign standard](https://app.notion.com/p/430e821484b08148b6f0dc50ed9b7d00) for session logs, prose, resource receipts, hooks and other native records. Use these filing operations for ordinary notes. A filing changes no character balance, booking, clock or session count.

## With a signed-in Notion client

1. Use the authorized destination named by the user or campaign procedure. For a newly authorized ordinary page, the agent creates it through its private Notion connection with the single paragraph `New Path ordinary record awaiting filing.` The player does no setup. The assigned page URL works as the record ID if no prior ID exists. If the designated slot shares a page with other text, the agent may put a unique plain paragraph `GM record slot PORT-8` at the authorized location through the same private connection. On a retry, recover or locate the existing page before creating anything. If the creation reply is lost and the authorized destination cannot be uniquely recovered, stop before creating a duplicate.
2. Fetch the page. Call `plan_gm_record(page_url, readback, request)` with the private connector's complete fetch result or a complete Notion Markdown API response. Use the existing stable record ID. The operation ID is the administrative identity of this delivery and can be reused indefinitely. It confers no campaign event or session number.
3. Only on `edit_ready`, pass the returned single `content_update` verbatim to private Notion `update_content` on that page. Never use replace-all or replace the whole page. On an uncertain write reply, fetch the page first.
4. Fetch again and replay the identical request. `already_recorded` is a receipt. `edit_ready` is only a proposed edit. A conflict or unverified readback cannot acknowledge a save. Keep player-visible evidence distinct from confidential GM knowledge in the reply. Do not send any private note or token to the public witness endpoint.

### Operations

| Request | Fields and behavior |
| --- | --- |
| `recover` | Supply `action` and `record_id`. Returns the current ordinary note, its revision and filed operations. There are zero writes. |
| `file` | Add `operation_id` and the four-section `note_markdown`. Optional `checks` take the same independent evidence as `validate_gm_record`. Use `expected_source` for a known controlling Notion source. Only an empty designated slot may receive an initial filing. |
| `adopt` | On a whole-page existing ordinary note, recover first. If it reports `unmanaged_ordinary`, pass only `action`, `record_id`, a stable `operation_id` and that `expected_revision`. The exact original note is enclosed in delivery boundaries and a receipt is added. Duplicate headings, wrong identity and stale wording fail. A native database row stays in its own procedure. |
| `amend` | Recover first. Supply the stable record ID, a fresh correction operation ID, `expected_revision`, complete corrected `note_markdown`, one-line `correction` and `correction_source`. Put this reason and source under **Authority and corrections**. Keep the original source, lane and controlling record. The engine preserves prior changed wording and all earlier filing receipts. No further play is implied. |

Read the sources and authoritative account receipt independently. Structural verification alone cannot establish truth. Protect private evidence at the page's normal access level. A handoff is a separate document that references the controlling note under [the handoff format](GM_HANDOFF_FORMAT.md).

## With the local private server

`keep_gm_record(page_url, request, apply=false)` runs the same plan with a private Notion REST adapter. Set `apply=true` to perform one targeted write and a new verified read. The existing private environment must provide `GM_TOOLS_NOTION_TOKEN` and `GM_TOOLS_RECORD_PAGES`, a JSON array of explicit ordinary-note page URLs. No configured pages means no direct access. The caller cannot enlarge the allowlist through the tool. The same operations are available as `python scripts/gm_tools.py plan-gm-record` or `keep-gm-record` with a JSON request on standard input.

Old wording must match once for an edit to apply. The engine never uses a stale read as proof that a write landed. If another GM changes the managed wording outside this procedure, review the current page and sources with the native Notion procedure before resuming. A surrounding framing change does not invalidate the note. The provider exposes no cross-client lock here. Treat simultaneous conflicting write results as unverified until a fresh read and matching receipt identify what was actually stored. Never replay campaign effects when retrying a filing.
