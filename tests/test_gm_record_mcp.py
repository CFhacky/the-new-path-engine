"""Discover and invoke the ordinary-record checker through the real private stdio server."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP SDK required")
class PrivateRecordTransport(unittest.TestCase):
    def test_private_discovery_and_saved_page_validation(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        root = Path(__file__).resolve().parents[1]
        source = "https://app.notion.com/p/" + "a" * 32
        md = (f"## Scope and source\nRecord ID: TEST-8\nUniverse / lane / branch: U2 / test / synthetic\n"
              f"As of: Unknown\nSource: {source}, lines 1–2\n## Confirmed in play\n"
              f"- Mara said a porter reported a late boat.\n## Pending and proposed\nNone\n"
              f"## Authority and corrections\nControlling record: TEST-8\nEffect receipt: None\n"
              f"Supersedes: None\nSuperseded by: None\n")
        params = StdioServerParameters(command=sys.executable, args=[str(root/"scripts/gm_tools.py"), "serve"],
                                       env={k:v for k,v in os.environ.items() if k not in
                                            {"GM_TOOLS_NOTION_TOKEN","GM_TOOLS_GITHUB_TOKEN"}})
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = {f.name for f in (await session.list_tools()).tools}
            self.assertIn("validate_gm_record", tools)
            self.assertTrue({"plan_gm_record","keep_gm_record"} <= tools)
            page = "https://app.notion.com/p/" + "b" * 32
            request = {"record_id":"TEST-8","operation_id":"TEST-8-F1","action":"file","note_markdown":md}
            saved = {"id":"b"*32,"markdown":"New Path ordinary record awaiting filing.",
                     "truncated":False,"unknown_block_ids":[]}
            async def plan(doc):
                r = await session.call_tool("plan_gm_record", {"page_url":page,"readback":doc,"request":request})
                self.assertFalse(r.isError,r)
                return json.loads(r.content[0].text)
            first = await plan(saved)
            self.assertEqual(first["status"],"edit_ready")
            saved["markdown"] = first["content_update"]["new_str"]
            retry = await plan(saved)
            self.assertEqual((retry["status"],retry["write_attempts"]),("already_recorded",0))
            async def check(value):
                result = await session.call_tool("validate_gm_record", {"readback":value, "expected_source":source})
                self.assertFalse(result.isError, result)
                return json.loads(result.content[0].text)
            valid = await check({"text":f'<page url="{source}"><content>{md}</content></page>'})
            self.assertEqual((valid["status"], valid["writes"]), ("valid_structure", 0))
            bad = await check(md.replace("Mara said a porter reported a late boat.",
                                         "Referee evidence (GM-only, not played) — A later clerk found no order."))
            self.assertEqual((bad["status"], bad["writes"], bad["errors"][0]["field"]),
                             ("invalid", 0, "Confirmed in play"))


if __name__ == "__main__":
    unittest.main()
