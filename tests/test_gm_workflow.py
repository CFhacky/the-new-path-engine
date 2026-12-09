"""Verify that GM table work uses the read authority and skill revision it prepared."""

import asyncio
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.gm_workflow import execute_workflow
from scripts.gm_tools import SKILLS, SURFACE_ARCS, SURFACE_REFERENCES, SURFACE_SKILL
from test_gm_table_dispatch import dispatch_request
from test_gm_workflow_sources import workflow_source_packets


CONTEXT = {"universe": "U2", "lane": "Arik–Hell", "id": "synthetic-lock-ferry"}
AUTHORITY = {"complete": True, "reads": [{"role": "lane", "sha256": "a" * 64}],
             "destinations": [], "freeze": {"status": "source_read", "prohibitions": []},
             "errors": []}


def skill_loader(*, skill, arc=None, references=None):
    return {"skill": skill, "arc": arc, "complete": True, "revision": "1" * 40,
            "files": [{"path": skill + "/SKILL.md", "sha256": "b" * 64, "content": "Example procedure"}]}


class WorkflowTests(unittest.TestCase):
    def run_dispatch(self, **request):
        return execute_workflow({"context": CONTEXT, "workflow": "dispatch", **request},
                                opener=None, load_skill=skill_loader)

    @patch("scripts.gm_workflow.read_workflow_sources", return_value=AUTHORITY)
    def test_preparation_rechecks_sources_and_calls_the_registered_dispatch_ledger(self, authority):
        first = self.run_dispatch()
        self.assertEqual(first["status"], "sources_ready")
        self.assertEqual([skill["skill"] for skill in first["skills"]["skills"]],
                         ["campaign-dispatch", "surface-campaign-master-gm", "campaign-session-protocol"])
        self.assertEqual(first["skills"]["skills"][1]["arc"], "arik-north")
        self.assertEqual(first["skills"]["skills"][1]["files"][0]["content"], "Example procedure")

        packet = dispatch_request() | {"context": CONTEXT}
        packet["sources"] = {key: value | {"context": CONTEXT} for key, value in packet["sources"].items()}
        inputs = {"trace_dispatch_delivery": packet}
        premature = self.run_dispatch(inputs=inputs)
        self.assertEqual(premature["status"], "preparation_required")
        self.assertEqual(premature["results"], {})

        executed = self.run_dispatch(preparation=first["preparation"], inputs=inputs)
        self.assertEqual(executed["results"]["trace_dispatch_delivery"]["status"], "traced")
        self.assertEqual(executed["steps"][0]["tool"], "trace_dispatch_delivery")
        self.assertEqual(executed["writes"], 0)
        self.assertNotIn("content", executed["skills"]["skills"][1]["files"][0])
        self.assertEqual(executed, self.run_dispatch(preparation=first["preparation"], inputs=inputs))

        authority.return_value = AUTHORITY | {"reads": [{"role": "lane", "sha256": "c" * 64}]}
        changed = self.run_dispatch(preparation=first["preparation"], inputs=inputs)
        self.assertEqual(changed["status"], "preparation_required")
        self.assertNotEqual(changed["preparation"], first["preparation"])
        self.assertEqual(changed["results"], {})

    @patch("scripts.gm_workflow.read_workflow_sources", return_value=AUTHORITY | {"complete": False})
    def test_missing_routed_source_stops_before_loading_or_running_anything(self, authority):
        result = execute_workflow({"context": CONTEXT, "workflow": "dispatch", "inputs": {}}, opener=None,
                                  load_skill=lambda **kwargs: self.fail(f"Unexpected skill call {kwargs}"))
        self.assertEqual(result["status"], "source_required")
        self.assertEqual(result["results"], {})
        self.assertEqual(result["writes"], 0)
        authority.assert_called_once()

    @patch("scripts.gm_workflow.read_workflow_sources", return_value=AUTHORITY)
    def test_missing_skill_prevents_execution(self, _authority):
        result = execute_workflow({"context": CONTEXT, "workflow": "dispatch", "inputs": {}}, opener=None,
                                  load_skill=lambda **_: {"complete": False, "errors": ["missing installed file"]})
        self.assertEqual(result["status"], "skill_required")
        self.assertEqual(result["results"], {})

    def test_resume_holds_a_different_checkpoint_before_loading_skills(self):
        from scripts.gm_catalog import open_source

        context = {"universe": "Universe 2", "lane": "Arik–Span", "id": "S099"}
        result = execute_workflow({"context": context, "workflow": "resume", "source_reads": workflow_source_packets()},
                                  opener=open_source, load_skill=lambda **_: self.fail("Checkpoint must be matched first"))
        self.assertEqual((result["status"], result["controlling_checkpoint"]["id"], result["results"]),
                         ("checkpoint_mismatch", "S900", {}))

    @patch("scripts.gm_workflow.read_workflow_sources", return_value=AUTHORITY)
    def test_shivan_waterdeep_alias_uses_its_arc(self, _authority):
        result = execute_workflow({"context": CONTEXT | {"lane": "Shi’van Waterdeep"}, "workflow": "resume"},
                                  opener=None, load_skill=skill_loader)
        self.assertEqual((result["status"], result["arc"]), ("sources_ready", "shivan-waterdeep"))

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP SDK required")
    def test_host_readback_route_through_real_mcp_transport(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise(cache):
            params = StdioServerParameters(command=sys.executable, env={"GM_TOOLS_SKILL_CACHE": str(cache)},
                                          args=[str(Path(__file__).resolve().parents[1] / "scripts/gm_tools.py"), "serve"])
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool("run_gm_workflow", {"request": {
                        "workflow": "resume", "context": CONTEXT, "source_reads": workflow_source_packets()}})
                    self.assertFalse(result.isError)
                    receipt = json.loads(result.content[0].text)
                    self.assertEqual(receipt["status"], "sources_ready", receipt)
                    self.assertEqual(receipt["authority"]["freeze"]["prohibitions"], ["phase_0_rerun", "date_advance"])
                    self.assertEqual(sum(len(skill["files"]) for skill in receipt["skills"]["skills"]), 7)
                    self.assertEqual(receipt["writes"], 0)

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            manifest = {}
            for name in ("campaign-dispatch", SURFACE_SKILL, "campaign-session-protocol"):
                repo, revision, location = SKILLS[name]
                files = ["SKILL.md"]
                if name == SURFACE_SKILL:
                    files.extend((SURFACE_ARCS["arik-north"], *SURFACE_REFERENCES))
                for file in files:
                    content = f"Synthetic skill {name} / {file}".encode()
                    digest = hashlib.sha1(f"blob {len(content)}\0".encode() + content, usedforsecurity=False).hexdigest()
                    (cache / f"{digest}.b64").write_bytes(base64.b64encode(content))
                    manifest[f"https://github.com/{repo}/blob/{revision}/{location}/{file}"] = digest
            (cache / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            asyncio.run(exercise(cache))


if __name__ == "__main__":
    unittest.main()
