"""Exercise the private connector over MCP with disposable source fixtures."""

import asyncio
from importlib.util import find_spec
import json
from pathlib import Path
import socket
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import UUID

@unittest.skipUnless(all(find_spec(package) for package in ("mcp", "uvicorn", "httpx")),
                     "MCP transport dependencies required")
class PrivateGM(unittest.TestCase):
    def test_stale_live_continuity_source_fails_closed(self):
        from scripts.gm_hosted_private import create_server

        page_id = "f" * 32
        url = f"https://app.notion.com/p/{page_id}"
        record = {"url": url, "locator": "checkpoint", "last_edited_time": "revision-a"}
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "model.json"
            model.write_text(json.dumps({"scope": "Test", "sources": {"checkpoint": record}}), encoding="utf-8")
            calls = []

            def read_page(path):
                calls.append(path)
                return {"url": url, "last_edited_time": "revision-b"}

            server = create_server({"live": {"continuity": {
                "model_file": model, "clock": "hell", "lane": "Arik",
            }}}, b"fixture-preview-key", sheet_reader=read_page)
            tool = server._tool_manager.get_tool("preview_gm_continuity")
            result = tool.fn(scope="live", entity="Arik", place="Skyreach", start=0, end=1, clock="hell")
            self.assertEqual("unverified", result["status"])
            self.assertEqual(0, result["writes"])
            self.assertEqual([f"/pages/{UUID(page_id)}"], calls)

    def test_hosted_tool_boundary(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        import uvicorn
        from scripts.gm_hosted_private import authenticated, create_server, scoped_config

        page_id = "4" * 32
        source = {"url": "test://master", "locator": "appointment record"}
        model = {"scope": "Synthetic", "sources": {"record": source},
                 "continuity": [{"entity": "Mara", "place": "Quay", "clock": "surface",
                                 "start": 9, "end": 15, "kind": "assignment",
                                 "status": "confirmed", "source": "record"}]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.json"
            path.write_text(json.dumps({"scopes": {"test": {
                "sheets": {"Mara": page_id},
                "nemesis": {"campaign_id": "fixture", "npc_ids": ["mara"]},
                "continuity": {"model_file": "model.json", "clock": "surface", "lane": "Arik"},
            }}}), encoding="utf-8")
            path.with_name("model.json").write_text(json.dumps(model), encoding="utf-8")
            scopes = scoped_config(path)
            reads = []

            def read_sheet(path):
                reads.append(path)
                return {"url": "test://sheet", "last_edited_time": "fixture"}

            npc = {"status": "found", "campaign": {"clock_hours": 10}, "npc": {
                "npc_id": "mara", "hp": 7, "knowledge": [], "history": ["GM-only operational history"],
                "succession_evidence": [{"evidence_id": "read-by-mara"}],
            }}
            key = "test-bearer-" + "x" * 32
            with patch("scripts.gm_hosted_private.inspect_nemesis_npc", return_value=npc) as reader:
                mcp = create_server(scopes, b"fixture-preview-key", sheet_reader=read_sheet)
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 0))
                    port = listener.getsockname()[1]
                    service = uvicorn.Server(uvicorn.Config(authenticated(mcp.streamable_http_app(), key.encode()),
                                                           log_level="error", access_log=False))
                    thread = Thread(target=service.run, kwargs={"sockets": [listener]}, daemon=True)
                    thread.start()
                    try:
                        async with asyncio.timeout(8):
                            while not service.started:
                                await asyncio.sleep(.01)
                            await self.call_tools(port, key)
                    finally:
                        service.should_exit = True
                        thread.join(timeout=8)
                reader.assert_called_once_with("fixture", "mara")
                self.assertEqual(2, len(reads))
                self.assertTrue(all(path.replace("-", "").endswith(page_id) for path in reads))

    async def call_tools(self, port, key):
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        endpoint = f"http://127.0.0.1:{port}/mcp"
        async with httpx.AsyncClient(trust_env=False) as client:
            for headers in ({}, {"Authorization": "Bearer wrong"}):
                response = await client.post(endpoint, headers=headers, json={
                    "jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                self.assertEqual(401, response.status_code)
        client_options = {"headers": {"Authorization": f"Bearer {key}"}, "trust_env": False}
        async with (httpx.AsyncClient(**client_options) as client,
                    streamable_http_client(endpoint, http_client=client) as (read, write, _)):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                self.assertEqual({"preview_gm_rule", "read_gm_npc", "preview_gm_continuity"}, names)

                async def call(name, **args):
                    result = await session.call_tool(name, args)
                    self.assertFalse(result.isError, result)
                    return json.loads(result.content[0].text)

                rule = {"scope": "test", "request_id": "roll-1", "operation": "check_gurps",
                        "actor": "Mara", "label": "ledger check", "value": 13}
                result = await call("preview_gm_rule", **rule)
                self.assertEqual("replay", result["check"]["status"])
                self.assertEqual(3, len(result["check"]["dice"]))
                self.assertEqual(result, await call("preview_gm_rule", **rule))
                self.assertEqual("not_configured", (await call("preview_gm_rule", **(rule | {"scope": "other"})))["status"])
                self.assertEqual("not_configured", (await call("read_gm_npc", scope="test", npc_id="tor"))["status"])
                npc = await call("read_gm_npc", scope="test", npc_id="mara")
                self.assertEqual("read-by-mara", npc["npc"]["succession_evidence"][0]["evidence_id"])
                self.assertNotIn("history", npc["npc"])
                self.assertEqual(0, npc["writes"])
                continuity = await call("preview_gm_continuity", scope="test", entity="Mara", place="Mill",
                                        start=10, end=12, clock="surface")
                self.assertEqual("conflict", continuity["status"])
                self.assertEqual(0, continuity["writes"])
