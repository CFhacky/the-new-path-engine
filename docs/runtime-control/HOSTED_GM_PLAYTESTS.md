# Hosted GM playtests

In the New Path GM Playtests projects, the game master can call the same `gm-scene` Rust binary from ChatGPT or Claude through the chat’s own sandbox. This route is for synthetic playtests. It has no connection to the live journal or session close. The `gm-scene` binary reads one JSON object per line from stdin and returns one JSON object per line.

## Before writing a campaign record

Use the [New Path Notion recordkeeping standard](https://app.notion.com/p/430e821484b08148b6f0dc50ed9b7d00) for every New Path campaign record you create or update in Notion. Follow the applicable record type and respect the active branch and its writing permissions. This applies even in a single-GM session. The handoff format is a separate procedure for exchanging work between agents.

## Before passing a scene to another GM

Open the [shared GM handoff format](https://app.notion.com/p/430e821484b081069f11d7c27860a638) from the project instructions when saving or resuming GM work. A checkout of this engine carries the same [format](GM_HANDOFF_FORMAT.md) and [schema](../../schemas/gm-handoff/v1.schema.json). Use the published version for the shared packet. If an installed skill predates this format, follow the shared reference for the packet and keep its existing scope and permissions. If you cannot read a supported version, report that gap before taking any action that depends on the packet. Keep session prose and private referee material on their respective surfaces.

## When a hosted GM resumes a transaction

In a cross-GM playtest, the public witness endpoint evaluates fictional testimony only. Use the configured private recorder for a played debit. A connected Notion workspace can provide evidence without giving the chat the recorder or its journal.

- **When the receipt is pending**, preserve the original roll, event payload, `event_id`, each `effect_id`, and preview confirmation in the GM handoff. Route them back to the private recorder and retry that exact request. Leave the debit pending until the writer confirms it. Do not create a Change Log row, post a debit, edit the balance, mark an effect applied, or assign a new ID while waiting.
- **When another GM takes over**, fetch the recorder's returned URL. The Change title must be exactly `GM event · <event_id>`, its Summary must begin with the matching `GM receipt <digest>` line, and the expected effect ID must identify the consequence. A bare event-ID page created by a chat is an observation and cannot prove a debit. If both are visible, cite the canonical receipt. If canonical evidence conflicts or is missing, flag it and keep the debit unconfirmed.
- **For a four-seal opening and a one-seal charge**, four is the historical opening. Read the current target property, which may show three. That balance alone cannot establish which charge was applied. Once the writer supplies the canonical receipt and the matching effect in `writes` is `applied`, put a reference to that receipt in the existing handoff. The next GM reuses that reference without charging again or creating a second receipt.

See [the private recorder's receipt and retry procedure](GM_TOOLS.md#recover-a-pending-debit-across-gm-chats) for the exact result fields, a URL-only retry response, and how to handle a busy writer.

## Call the public test service

Use this route only for invented, non-sensitive playtest facts. Anyone who knows the address can submit a calculation. Keep live campaign records, personal details, credentials and project instructions out of requests. The running application has no campaign journal or Notion integration. The original reference run is preserved in the [deployment check](https://github.com/CFhacky/the-new-path-engine/actions/runs/48053064329).

- [Readiness](https://baen-gm-witness-playtest.onrender.com/health) returns `ready`.
- Send a JSON POST with `Content-Type: application/json` to `https://baen-gm-witness-playtest.onrender.com/v1/witness`. Wrap the packet described below in `{"synthetic":true,"packet":{...}}` and use `fixture:` source labels. The public HTTP interface expects the wrapper. Local Rust expects the packet alone.
- A configured streamable HTTP MCP client can call `inspect_synthetic_witness` at `https://baen-gm-witness-playtest.onrender.com/mcp`. A URL in project instructions does not install a connector. Record which route actually ran. The receipt covers the raw Rust stdout, including its newline. The complete HTTP response has a different hash.
- Use a separate topic for each proposition. An obscured view and an attributed claim can both be true. A speaker may relay a claim without knowing how the source learned it. Use the episode that supports each clause when checking both the signed text and dialogue. Keep a player's leading question out of the facts.
- After an idle period allow time for a cold start. If outbound access is restricted, respect that limit. A permitted sandbox can independently run the verified engine locally. If neither route is available, report manual adjudication and the observed obstacle. A plausible scene, a health check and a copied old receipt do not establish that the GM invoked the engine in this conversation.

## Run the native fallback
Reuse an existing verified binary if available in that sandbox. Otherwise fetch [the verified engine revision](https://github.com/CFhacky/the-new-path-engine/tree/f6a890de77dff3ad67594588416b292659fa84ab) using the sandbox’s usual GitHub access, verify the revision, and build it with `cargo build --release --locked --manifest-path native/Cargo.toml --bin gm-scene`. Rust 1.85 or later is required. Hosted sandboxes may have no Rust on PATH. Use the official Rust toolchain in the ephemeral sandbox if supported there. An additional [Linux x86_64 build from GitHub Actions](https://github.com/CFhacky/the-new-path-engine/actions/runs/48049429594) uses the same Rust code and includes SHA-256 and revision files. GitHub Actions downloads expire. Never treat a download link or a prior chat's tool run as proof that the current chat called the engine.

## When the NPC gives a statement
When exact words can become evidence, privately select the right witness, lane, time and sources. In a synthetic scene without a persistent journal, translate the given scene facts into separate `witness_evidence` episodes. Preserve who observed what, when they learned it, and what was reported. Include only material already established for that witness. Scene-local relative ticks are sufficient when no exact time is specified. Do not invent details to fill in the packet.

Send `{"op":"witness_statement","subject":"…","at":20,"topics":["…"],"draft":"","episodes":[…]}` to the executable. An empty draft requests supported wording. The episode shape is `{"kind":"witness_evidence","source":"scene reference","event_id":"id","at":10,"evidence":{"observer":"…","topic":"…","occurred_at":10,"fact":{…}}}`. Supported facts include `{"basis":"observation","observed":"two bell strokes"}`, `{"basis":"report","attribution":"the keeper","content":"the stair was wet"}`, and `{"basis":"count","quantity":3,"noun":"sacks","descriptors":["sealed"],"occasion":"at loading"}`. These examples are shapes, not facts about the current scene. Topic IDs use letters, digits, dots, dashes and underscores. Fragments omit terminal punctuation.

Python may serialize input, call the Rust process, and hash stdout. Read its actual response and check for errors before using it. Preserve the distinction between what a character could substantiate and what they deliberately choose to disclose. Never invent a player’s signature or decision. In a playtest append a short private receipt with the revision, process exit, stdout byte length and SHA-256, or name the specific obstacle if manual adjudication was needed. No routine rolls, journal writes, or session advances follow from this procedure.
