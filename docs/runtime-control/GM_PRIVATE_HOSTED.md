# The New Path private hosted GM connector

Use this connector in the private campaign projects. It exposes three operations
by default, with an optional live campaign recovery route.

| Tool | Result |
| --- | --- |
| `preview_gm_rule` | 3.5e or GURPS skill-check preview using an actor's configured sheet. Replay the same ID and inputs for the same dice. |
| `read_gm_npc` | One configured actor's saved condition, resources, equipment, own evidence and return eligibility. |
| `preview_gm_continuity` | Sourced conflicts and unknowns for a proposed interval on the configured lane and clock. |
| `route_campaign_recovery` (opt-in, live scope only) | Read the current held checkpoint, events, NPC roles, triggers, skill contents and storage routes. Complete required authenticated Notion readback in the same turn. |

See [Hosted campaign recovery](GM_CAMPAIGN_RECOVERY.md) for policy activation,
live source readback, automatic project routing and acceptance checks.

The adapter performs no campaign writes. It exposes no campaign recorder, generic
provider proxy, notes writer, private message sender or filesystem tool. A rules
result is a preview. Keep the rules receipt alongside the proposed action, and
use the established private GM workflow to adopt and record a played action.
Do not use correctness of a returned roll as authority for the caller's modifier
values. A changed payload produces a different request digest.

## Host configuration

Run from the repo root with the same Python/MCP environment as the private GM
launcher. Keep the policy, continuity model and credentials outside version
control. Use the exact current sheet pages and a reviewed continuity model for
the named lane. The fixture below illustrates structure only.

```json
{
  "scopes": {
    "test-lane": {
      "sheets": {"Example actor": "00000000-0000-0000-0000-000000000001"},
      "nemesis": {"campaign_id": "test-campaign", "npc_ids": ["test-npc"]},
      "continuity": {"model_file": "test-continuity.json", "lane": "Test lane", "clock": "surface"}
    }
  }
}
```

Supply a stable randomly generated `GM_HOSTED_PREVIEW_SECRET` in the host's secret
store to make identical previews reproducible. For sheet reads, provide
`GM_TOOLS_NOTION_TOKEN` for a read-only Notion integration shared with exactly
the designated sheets. Start the installed Nemesis Desk on loopback with the
designated save. Use `GM_TOOLS_NEMESIS_PORT` to select an existing alternative
local listener. The same authenticated connection can read the scopes in that
instance's policy. Use separate policies and instances when authorization differs.

## ChatGPT

Use [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
with the personal Platform organization and private ChatGPT workspace. Its
assigned runtime identity needs tunnel use permission. Point the local stdio
profile at:

```text
python -m scripts.gm_hosted_private --transport stdio --policy <private-policy>
```

Attach that tunnel to a private custom MCP connector. Do not attach the installed
21-command GM launcher. The tunnel should discover exactly the three listed
tools by default, or those three plus the explicitly enabled recovery route.
Keep the credential in the tunnel client's approved secret store.

## Claude

Run the HTTP transport on the same host. It binds only to loopback and requires a
separate randomly generated `GM_HOSTED_CLAUDE_BEARER`.

```text
python -m scripts.gm_hosted_private --transport http --policy <private-policy>
```

Use an authorized HTTPS reverse tunnel that forwards only `/mcp` to
`http://127.0.0.1:8789/mcp`. Preserve `Authorization` and use the local Host
header upstream. Do not expose the Desk's port. In the private Claude Web
connector, set its fixed Authorization request header via the client credential
field as described in the [Claude documentation](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).
Store no authorization header values in project instructions, diagnostics or
request logs.

## Delivery check

Verify all three calls in both actual private projects, using the same isolated
save, sheet and continuity model. Check that unauthorized Claude requests return
401, an NPC outside the configured scope stays unavailable, an NPC only receives
their own evidence, and retries leave the save unchanged. Keep live play in its
ordinary project and the isolated receipt in the playtest scope. A healthy local
service alone does not verify a hosted project.
