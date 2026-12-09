# Hosted campaign recovery

The private `route_campaign_recovery` tool recovers the held Arik checkpoint
from live Notion and supplies the actual pinned campaign skill files. Its
output is GM preparation. It does not play a scene, roll, write a campaign
record, or advance any clock.

## Authority and activation

Follow `AUTHORITY.md`: the user's instruction and current Notion override
skill orientation and repository code. The resume card identifies the recovery
boot and recovered session close; neither a cached boot nor a later session
may silently replace that source chain.

The recovery tool requires an explicit `"s076_recovery": true` opt-in under
`universe-2-readonly`. A normal server reads that opt-in from its private policy.
The deployed side-by-side `hosted/s076/s076_hosted_wrapper.py` supplies the same
opt-in through `LIVE_SCOPES`, leaving the installed base policy unchanged.
The default server and isolated fixture retain their existing three tools.
A fixture credential must neither discover nor invoke the campaign recovery tool.

Do not copy live source readback, policy values, credentials, session text, or
NPC state into this repository. Runtime recovery reads source pages afresh.
The tests use disposable synthetic source packets.

## Complete the source read in the same turn

1. Pass the player's ordinary wording and `scope: "universe-2-readonly"`.
2. The service attempts the live source chain through its read-only Notion
   provider. A POST to a data-source query is a read; all other writes are
   rejected by the recovery provider.
3. When the service cannot complete those reads, it returns `collecting_sources`,
   an opaque `recovery_id`, and `next_reads`, normally two independent sources.
   Use the project's authenticated Notion connector for those page fetches or
   SQL queries, then submit their complete original results together inside
   `source_readback`, alongside the same `recovery_id`. Pages use
   `pages: {exact_url: original_fetch, ...}`; a query uses
   `triggers: original_result` or `deferred: original_result`, as `submit_as`
   specifies. Keep the original scope and request unchanged.
4. Continue the returned `next_reads` in the same turn. The service retains
   previously accepted parts in private memory, so the GM never has to copy all
   eight pages and both queries into one large tool call. Preserve the original
   page identity, body, metadata and links and every SQL row and completeness
   field. Original `content` and `structuredContent` envelopes are accepted;
   their unmodified `structuredContent` is also accepted. Never shorten pages,
   reconstruct excerpts, or drop rows to fit a call.
   One original result per call remains supported. A batch accepts at most three
   parts, 100,000 serialized characters and 128,000 UTF-8 bytes. Split oversized
   batches using the original results already fetched; do not shorten or refetch
   them to fit. Both original SQL results may share the final batch.
   Query tasks include exact `tool_arguments.data` with `mode`, `query`,
   `params` and `data_source_urls`. Complete the connector's required schema
   fetch first, and await the finished query result before submitting it.
   Query arguments, schema responses and in-progress jobs are not query results.
5. A malformed part returns `repair_required` with its source, expected shape
   and safe structural diagnostics. Missing-link errors identify the source
   paragraph and missing target. Batches are atomic: an invalid part rejects the
   entire new batch, while previously accepted sources remain available. The
   response identifies the failed part and lists the rejected batch. Correct
   that original part and resubmit the rejected originals when requested with
   the same token. Do not manufacture missing evidence.
   `collecting_sources` is not complete source-chain validation. The service
   validates source preparation only after all ten parts pass the complete chain,
   query, state and skill checks. It then automatically returns the first original
   skill-text tranche as `reading_skills`; this is not a completed workflow.
   Report a blocker only if the actual fetch remains
   unavailable or the complete original source still fails validation.
   A token-only poll retains `last_error` so a failed submission remains
   diagnosable after the initial response. This is capped at 8 KiB of safe
   structural diagnostics and source identifiers, never the raw failed part or
   provider exception text. A successful committed batch or expiry clears it.
6. Read every returned skill-text segment in full and execute its exact `next_call`
   in this turn while `workflow_complete` is false. Only the final tranche returns
   `prepared`, full delivery coverage and the bounded terminal report. File names
   and hashes establish provenance; they do not replace the instructions.

The external tool signature is unchanged. `source_readback: {start_collection:
true}` explicitly starts a collection; `{recovery_id: token}` polls or retries
the current one. A token is bound to its exact request and live scope. Each
server allows at most eight collections, each holding at most 1,048,576 bytes
of serialized source data for twenty minutes without extending that deadline
on use. A timer clears expired entries. On success, source inputs are discarded
and the bounded prepared receipt remains available for at most ten minutes,
within the original deadline. An identical final submission can continue delivery
without repeating skill loading; different submissions cannot alter a
completed collection. No collection is written to disk or to campaign records.

### Read the completed report and full skill instructions

The final source submission automatically returns the first original skill-text
tranche, eliminating a separate report request and an oversized full-result reply.
The ordinary staged workflow uses `reading_skills` with
`source_preparation_status: prepared` and `workflow_complete: false` until all
original text has been delivered. Read each segment in full and execute its exact
`next_call`. Each reply contains at most 18,000 original characters, packed across
file boundaries. Every segment identifies its skill, path, URL, original file
hashes and exact character offsets. No separator or newline is inserted into
file content. Reassembling segments by their file offsets reconstructs all seven
originals. A 128,882-character set takes eight emissions: the final source
submission and seven subsequent calls.

When using `functions.exec`, display only one skill-text reply per execution,
including the automatic first page. Decode its connector envelope once and emit
every original segment unchanged, with file/offset and continuation metadata.
Do not echo both the raw envelope and decoded content or combine full replies
in one output. No large output-budget override or persistent local storage is
required. Read every segment before following the next call; retry the explicit
cursor if display truncates. Other hosts may use their own complete-file
reading facilities.

The final tranche has `status: prepared`, `workflow_complete: true`, and `report`:
a bounded source-backed projection with the seven-file manifest and canonical
`prepared_receipt_sha256`. It retains the freeze, character knowledge, NPC roles
and first-scene requirements and labels omitted detail. No terminal report is
returned before full unique delivery. The original full receipt is unchanged.
Server-side loading and delivery do not certify that the host read or applied
the instructions.

The collection tracks unique delivered intervals. `delivered_characters` and
`all_text_delivered` reflect that coverage; requesting the last page first does
not claim full delivery, and repeating a page does not increase coverage.
`next_cursor` points to the first missing page. Delivery still does not certify
reading or application. A token-only request or `read_prepared_report: true`
continues the first missing tranche while delivery is pending. An explicit
`skill_cursor` retries that exact original slice; if a response was truncated or
lost, retry its cursor instead of treating the service's emitted coverage as
proof of reading. After delivery, token-only requests return the compact terminal
report. `read_full_prepared: true` is an explicit diagnostic or legacy read of the
unchanged canonical object; it does not advance delivery or replace the normal
reading workflow. Reader replies have separate receipt hashes and reference the
canonical prepared hash. These reads neither reload skills nor extend the
completed cache's deadline.

Authenticated Notion fetch variants may identify a page with a UUID, echo its
URL in `id`, or omit `id`. If omitted, the original outer URL, title, metadata
and complete matching embedded `<page url>` body must establish identity.
Explicit null, empty or mismatched identifiers still fail. The adapter normalizes
only a private parser copy; callers must not invent identifiers or rewrite the
original object. Staged submissions reject the `complete_section` excerpt flag.

The previous one-shot `source_readback: {pages, triggers, deferred}` form remains
compatible for callers that already possess a complete structured packet.

The readback path uses the project's authorized Notion connection when the
service's independently scoped integration cannot read a source. It never
grants the service a broader token or treats a failed read as permission.

## Interpreting a prepared receipt

The receipt contains the source chain, held boundary, first-scene requirements,
recorded events, NPC roles, character knowledge boundary, trigger dispositions,
deferred records, storage routes, skill instructions and content hashes.

Eligibility in a lane is not authority to execute. A held Mode A continuation
does not rerun Phase 0 or settle an overdue event. Results from other checkpoints
remain context only unless the current lane authority explicitly authorizes a
carryover. Existing recorded firings remain recorded.
An NPC knows what the source establishes they witnessed or received; the GM
reading a page does not deliver its information to the character.

Storage destinations and formats come from live procedure pages. Where the
current lane router explicitly supersedes older field names, preserve that
precedence in the routing receipt. Recovery itself performs no filing.

## Hosted project instruction

Each private project must select recovery from ordinary questions about the
held checkpoint, next beat, relevant people, received information, or due and
held events. It must complete the authenticated readback without requiring the
user to name a tool, supply the source URLs again, or issue another instruction.

Preserve the project's existing campaign instructions when adding this route.
After changing instructions, reopen the editor and compare the saved contents.
Verify in a fresh project conversation using ordinary wording with no tool
name, connector mention, or corrective follow-up.

## Transport and release verification

The relay allows up to 1,048,576 bytes for authenticated live recovery requests
and their corresponding worker results, so source readback and full skill
instructions survive transport. Ordinary tools and fixture clients retain the
128,000-byte limit. The larger limit grants no new tool or scope access.

Test discovery and authorization, separate MCP calls sharing one collection,
atomic batches and rejected-batch rollback, interleaved request isolation,
expiry and byte limits, original fetch variants with and without `id`,
envelopes, targeted same-request repair of missing authoritative links,
malformed/partial sources, actual skill contents and hashes,
cross-lane isolation, and the absence of mutation paths. Then exercise both
actual hosted projects. A passing local test or direct connector call does not
establish that the hosted GM selects and completes the workflow automatically.

Record the actual deployed commit, installation file hashes, project test URLs,
source counts, and final receipts in the private delivery evidence. Report
backend validation and hosted automatic routing separately.
