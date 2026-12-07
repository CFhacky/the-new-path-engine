# GM tools

These two read-only tools are available through the CLI or a local MCP server.
They follow the [repository authority order](../../AUTHORITY.md) and the
[Notion Play Contract](https://app.notion.com/p/3c4e821484b0818f93c0df1da2e52043).

| Tool | Input | Output |
| --- | --- | --- |
| `load_gm_skill` | Skill name and, for the surface master GM, the explicit `arik-north` or `shivan-waterdeep` arc | File contents, repository commit, source links, verified blob SHA, SHA-256 digest and missing-file errors |
| `lookup_canon` | Search phrase and/or an exact Canon Change Log arc such as `Arik`, with optional `page_size` and `cursor` | Matching live Notion entries with dates, governing page links where recorded, and supersession relations |

The initial allowlist covers `campaign-dispatch`, `campaign-session-protocol`, and
`surface-campaign-master-gm`. The surface load includes the chosen arc reference,
voice corrections, prose exemplars and continuation discipline. An incomplete
receipt means one or more required files could not be verified. A complete receipt
attests to retrieval and integrity. The GM still has to follow the contents and
load any additional references the situation calls for. Change the pins in
`scripts/gm_tools.py` when adopting reviewed skill revisions.

Canon lookup searches the Change and Summary fields in the
[Canon Change Log](https://app.notion.com/p/a0608e73cc4c4a6484ee783a69d93ee2).
Results are ordered by recorded change date, with a cursor for additional results.
Follow Page URL and any Superseded By relations before using a match as a ruling.
When a relation reports `has_more`, its IDs are partial. `no_matches` describes
this search only. `unavailable` means the source could not be queried reliably.

## Local use

Set `GM_TOOLS_GITHUB_TOKEN` for read access to the pinned repositories if
required. Set `GM_TOOLS_NOTION_TOKEN` to a Notion integration token with read
access to the Canon Change Log and visibility into its relation targets. Pass
credentials through the local environment.

```powershell
python scripts/gm_tools.py load-gm-skill surface-campaign-master-gm --arc arik-north
python scripts/gm_tools.py lookup-canon "critical" --campaign-arc Arik
python -m unittest discover -s tests -p test_gm_tools.py
```

The CLI uses the Python standard library. For MCP, install the Python `mcp`
package into the client’s selected interpreter. Configure a local stdio server
using that interpreter as the command and the following arguments.

```json
{ "args": ["<absolute-path-to-repo>/scripts/gm_tools.py", "serve"] }
```

Use a GM-only client context because the returned source text may contain spoilers.

API references: [GitHub contents](https://docs.github.com/en/rest/repos/contents#get-repository-content),
[Notion data source query](https://developers.notion.com/reference/query-a-data-source),
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).
