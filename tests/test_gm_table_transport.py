"""Exercise all twenty read-only table tools through both private GM entry points."""

import asyncio
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_gm_table_agency
import test_gm_table_audit as audit
import test_gm_table_dispatch as dispatch
import test_gm_table_forecast as forecast
import test_gm_table_recovery
from test_gm_table_equipment import armor_request, budget_request
from test_gm_table_ledgers import investigation_request, treasury_request
from test_gm_table_logistics import crew_request, route_request
from test_gm_table_recovery import audit_request, operation, pause_request, window
from test_gm_table_review import review_request


ROOT = Path(__file__).resolve().parents[1]


def public_test_cases():
    declaration = test_gm_table_agency.DeclarationGateTests()
    declaration.setUp()
    encounter = test_gm_table_recovery.PausedEncounter()
    encounter.setUp()
    equipment = armor_request()
    equipment["compare_items"] = deepcopy(equipment["items"])
    equipment["compare_items"][0]["durability"] = 0
    budget = budget_request() | {"declaration": [{"ability": "longsword-routine"}]}
    resources = audit_request() | {"events": [operation("debit-9", 1, "spend", 2)], "windows": [window()]}
    knowledge = test_gm_table_agency.KnowledgeGateTests()
    knowledge.setUp()
    return {
        "gate_player_declaration": (declaration.request, "ready"),
        "resume_paused_encounter": (pause_request(encounter.paused), "ready"),
        "project_paper_doll": (equipment, "projected"),
        "preflight_turn_budget": (budget, "eligible"),
        "audit_resource_recovery": (resources, "verified"),
        "review_unsupported_action": (review_request(), "needs_player_choice"),
        "check_player_knowledge": (knowledge.original, "revise_draft"),
        "trace_dispatch_delivery": (dispatch.dispatch_request(), "traced"),
        "forecast_cross_lane_clocks": (forecast.clock_request(), "forecast"),
        "check_office_mandate": (dispatch.office_request(), "authorized"),
        "check_crew_availability": (crew_request(), "available"),
        "forecast_route_supply": (route_request(), "feasible"),
        "audit_treasury_commitments": (treasury_request(), "verified"),
        "forecast_project_critical_path": (forecast.project_request(), "forecast"),
        "preview_delegated_order": (dispatch.delegation_request(), "ready"),
        "preview_world_moves_while_waiting": (forecast.world_moves_request(), "forecast"),
        "compare_campaign_checkpoints": (audit.checkpoint_request(), "compared"),
        "build_investigation_evidence_board": (investigation_request(), "assembled"),
        "preview_ruling_change": (audit.ruling_request(), "preview"),
        "verify_cross_gm_receipt": (audit.change_request(), "verified_replay"),
    }


class TableTransportTests(unittest.TestCase):
    def cli(self, tool, request, *arguments):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/gm_tools.py"), tool.replace("_", "-"), *arguments],
            input=json.dumps({"request": request}), text=True, capture_output=True, cwd=ROOT,
            timeout=20,
        )

    def test_cli_displays_all_twenty_results(self):
        self.assertEqual(len(public_test_cases()), 20)
        for tool, (request, status) in public_test_cases().items():
            with self.subTest(tool=tool):
                result = self.cli(tool, request)
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(data["status"], status, data)
                self.assertEqual(data["writes"], 0)

    def test_cli_invalid_table_input_has_failure_exit_and_receipt(self):
        result = self.cli("gate_player_declaration", {})
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "invalid_request")

    def test_the_paper_doll_html_escapes_labels_and_keeps_comparison_visible(self):
        request, _ = public_test_cases()["project_paper_doll"]
        request["actor"] = "<script>alert(1)</script>"
        result = self.cli("project_paper_doll", request, "--html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Campaign Paper Doll", result.stdout)
        self.assertIn("Loadout preview", result.stdout)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", result.stdout)
        self.assertNotIn("<script", result.stdout)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP SDK required")
    def test_installed_schema_shape_over_real_stdio_and_repeat_without_writes(self):
        asyncio.run(self.check_mcp())

    async def check_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, GM_TOOLS_SETTINGS=str(Path(temp) / "no-settings.json"),
                       GM_SCENE_JOURNAL=str(Path(temp) / "scene.sqlite3"),
                       GM_TOOLS_EVENT_JOURNAL=str(Path(temp) / "events.sqlite3"))
            params = StdioServerParameters(command=sys.executable,
                args=[str(ROOT / "scripts/gm_tools.py"), "serve"], cwd=ROOT, env=env)
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                    self.assertIn("load_gm_skill", tools)
                    self.assertIn("record_campaign_change", tools)
                    self.assertEqual(len(public_test_cases()), 20)
                    for tool, (request, status) in public_test_cases().items():
                        with self.subTest(tool=tool):
                            self.assertTrue(tools[tool].annotations.readOnlyHint)
                            self.assertFalse(tools[tool].annotations.destructiveHint)
                            receipts = []
                            for _ in range(2):
                                result = await session.call_tool(tool, {"request": request})
                                self.assertFalse(result.isError, result)
                                receipts.append(json.loads(result.content[0].text))
                            self.assertEqual(receipts[0], receipts[1])
                            self.assertEqual(receipts[0]["status"], status, receipts[0])
                            self.assertEqual(receipts[0]["writes"], 0)
            self.assertEqual(list(Path(temp).iterdir()), [])
