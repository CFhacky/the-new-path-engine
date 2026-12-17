# Deliver a shared register close

Use the private command on a machine with the repository and its authorized Notion integration. It uses the existing `GM_TOOLS_NOTION_TOKEN` and requires `GM_TOOLS_SHARED_CLOSE_URL` to identify the allowed register independently of the request. Keep the token in the private client's environment. There is no server or public route.

Supply a JSON request for `reconcile_session_close` containing the original session ID, register URL, source Markdown, selected excerpts, played/reviewed flags and any required change and dice receipts. Omit `shared_register`. If using the configured master log, the command reads it once before planning so the same text is checked during replay.

```sh
python -m scripts.gm_close_delivery reviewed-close.json
python -m scripts.gm_close_delivery reviewed-close.json --apply
```

The first command reads the register. The second sends the exact native `content_update` once, then fetches the page again and replays the original request. Re-run either command with the same request after a network interruption. A fifth close is only verified when its readable index preserves the native index's ordered text, tags, citations, and split between confirmed events and future plans. The JSON receipt contains the stable milestone ID, its digest, the number of attempted writes and a short delivery note for the next GM. The delivery note does not change register content.

`already_closed` with `replay_writes: 0` is a verified outcome. `not_closed` means a read-only run found an outstanding close. `needs_reconciliation`, a conflicting source, or a mismatch in the visible index must be reviewed before counting it. A post-write problem can occur even if Notion saved the first write. The process performs no automatic second write or prose repair. Other tools and manual edits must respect the register's cursor; independently authored rows or hand-transcribed edits do not establish a successful close.

The Python function `deliver_close(request, register_url=..., adapter=..., apply=...)` supports an authenticated host connector through two methods. `read(page_uuid)` returns the UUID, Markdown and completeness fields. `apply(page_uuid, edit)` passes the two unmodified native search-and-replace strings to Notion. The default client uses Notion's [retrieve Markdown](https://developers.notion.com/reference/retrieve-page-markdown) and [update Markdown](https://developers.notion.com/reference/update-page-markdown) API.
