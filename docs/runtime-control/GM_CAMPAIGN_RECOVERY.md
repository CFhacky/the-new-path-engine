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
3. If the service returns `required_live_reads`, the hosted GM uses its own
   authenticated Notion connector. Follow the returned page links and query
   specifications. Preserve required headings, original link markup and full
   requested sections. SQL replies must retain their data-source identities,
   row arrays and pagination/completeness indicators.
4. Return that readback to the same tool and request. Repair actionable
   validation failures and continue until a prepared receipt or an actual
   unavailable source is established. `source_required` is an unfinished step.
5. Read and apply the returned skill contents. File names and hashes establish
   provenance; they do not replace the instructions inside those files.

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

Test discovery and authorization, large-packet round trips, malformed/partial
sources, missing authoritative links, actual skill contents and hashes,
cross-lane isolation, and the absence of mutation paths. Then exercise both
actual hosted projects. A passing local test or direct connector call does not
establish that the hosted GM selects and completes the workflow automatically.

Record the actual deployed commit, installation file hashes, project test URLs,
source counts, and final receipts in the private delivery evidence. Report
backend validation and hosted automatic routing separately.
