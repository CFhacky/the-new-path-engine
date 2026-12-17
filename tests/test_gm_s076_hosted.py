"""Exercise the recovery connection's private scope and read-only boundary."""

import json
import tempfile
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.gm_s076_hosted import LIVE_SCOPE, TOOL_NAME, add_s076_recovery_tool, read_only_notion, recover


class RecoveryBoundaryTests(unittest.TestCase):
    def test_scope_denial_does_not_open_notion_or_skills(self):
        def unexpected(*args, **kwargs):
            self.fail("Unauthorized recovery request reached the provider")

        self.assertEqual(recover("hosted-acceptance", "Resume Arik", notion_call=unexpected, skill_loader=unexpected),
                         {"status": "not_configured", "writes": 0, "rolls": 0, "time_advanced": False, "played": False})

    def test_notion_adapter_admits_get_and_query_only(self):
        calls = []
        read = read_only_notion(lambda path, body=None, *, method: calls.append((path, body, method)))
        identifier = "1" * 32
        read(f"/blocks/{identifier}/children?page_size=20")
        query = f"/data_sources/{identifier}/query"
        read(query, {"page_size": 20})
        for path, body, method in [(f"/pages/{identifier}", {}, "PATCH"), ("/pages", {}, "POST"),
                                   (f"https://example.com/pages/{identifier}", None, "GET"), (query, {}, "PUT")]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                read(path, body, method=method)
        self.assertEqual(["GET", "POST"], [method for _, _, method in calls])

    @unittest.skipUnless(find_spec("mcp"), "MCP SDK required")
    def test_only_enabled_live_scope_exposes_router(self):
        from mcp.server.fastmcp import FastMCP
        from scripts.gm_hosted_private import scoped_config

        server = FastMCP("test")
        add_s076_recovery_tool(server, {"hosted-acceptance": {"s076_recovery": True}})
        self.assertEqual([], server._tool_manager.list_tools())
        add_s076_recovery_tool(server, {LIVE_SCOPE: {"s076_recovery": True}})
        entry, = server._tool_manager.list_tools()
        self.assertEqual(TOOL_NAME, entry.name)
        self.assertTrue(entry.annotations.readOnlyHint)
        self.assertIn("source_readback", entry.parameters["properties"])

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.json"
            path.write_text(json.dumps({"scopes": {"hosted-acceptance": {"s076_recovery": True}}}))
            with self.assertRaisesRegex(ValueError, "private live scope"):
                scoped_config(path)

    def test_narrow_service_credential_requests_the_projects_live_reads(self):
        with patch("scripts.gm_s076_sources.read_s076_sources", return_value={"complete": False}), \
             patch("scripts.gm_s076_sources.read_s076_project_sources", return_value={"complete": False}) as bridge:
            initial = recover(LIVE_SCOPE, "What is Arik's next beat?", notion_call=None, skill_loader=None)
            self.assertEqual("source_required", initial["status"])
            reads = initial["required_live_reads"]
            self.assertTrue({"pages", "follow", "trigger_register", "deferred_dice"} <= reads.keys())
            self.assertEqual(0, initial["writes"])
            recover(LIVE_SCOPE, "What is Arik's next beat?", source_readback={"test": True}, notion_call=None,
                    skill_loader=None)
            bridge.assert_called_once_with({"test": True})


if __name__ == "__main__":
    unittest.main()
