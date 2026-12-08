"""Invoke all five scene tools over MCP stdio from a separate process."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
@unittest.skipUnless(importlib.util.find_spec("mcp") and (shutil.which("cargo") or os.getenv("GM_SCENE_BIN")),"MCP SDK and Rust required")
class SceneTransport(unittest.TestCase):
    def test_restart_and_discovery(self):
        if not os.getenv("GM_SCENE_BIN"):
            subprocess.run(["cargo","build","--locked","--release","--bin","gm-scene","--manifest-path",str(ROOT/"native/Cargo.toml")],check=True)
        asyncio.run(self.exercise())
    async def exercise(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        area=json.loads((ROOT/"examples/gm_tools/wharf_area.json").read_text())
        expected={"engage_npc","decide_npc","scene_tool_index","remember_scene","run_gm_procedure","prepare_witness_statement"}
        witness=json.loads((ROOT/"examples/gm_tools/witness_return.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            env=dict(os.environ,GM_SCENE_JOURNAL=str(Path(folder)/"events.sqlite3"))
            params=StdioServerParameters(command=sys.executable,args=[str(ROOT/"scripts/gm_tools.py"),"serve"],env=env)
            for phase in ("generate","restart"):
                async with stdio_client(params) as (read,write), ClientSession(read,write) as s:
                    await s.initialize()
                    self.assertTrue(expected<={t.name for t in (await s.list_tools()).tools})
                    async def call(name,args):
                        r=await s.call_tool(name,args);self.assertFalse(r.isError,r)
                        return json.loads(r.content[0].text)
                    base={"lane":"U2/test/days","subject":"dock chandler","at":1}
                    if phase=="generate":
                        index=await call("scene_tool_index",{});self.assertEqual(len(index["procedures"]),12)
                        for name,facts in index["synthetic_input_examples"].items():
                            result=await call("run_gm_procedure",dict(base,procedure=name,facts=facts))
                            self.assertNotIn("error",result,name)
                        sale=json.loads((ROOT/"examples/gm_tools/settled_service.json").read_text())
                        receipt=await call("run_gm_procedure",dict(base,at=14,procedure="local_market",facts=sale))
                        self.assertEqual(receipt["status"],"receipt_ready")
                        self.assertEqual(receipt["excluded_new_conditions"],["registry_name"])
                        self.assertIsNone(receipt["handed_over"])
                        for ev in witness["records"]:
                            args=dict(lane=witness["lane"],subject=witness["subject"],at=ev["at"],event_id=ev["event_id"],
                                      event={"kind":"witness_evidence","source":ev["source"],"evidence":ev["evidence"]})
                            preview=await call("remember_scene",args)
                            await call("remember_scene",dict(args,confirm=preview["confirmation"]))
                        npc=await call("engage_npc",dict(base,role="chandler",area=area))
                        for eid,event in [("meet",npc["proposed_event"]),("cart-return",dict(kind="observation",source="fixture:witness",actor="Arik",domain="cart",observer=base["subject"],basis="firsthand",voluntary=True,costly=True,helped=True))]:
                            args=dict(base,event_id=eid,event=event);prev=await call("remember_scene",args)
                            saved=await call("remember_scene",dict(args,confirm=prev["confirmation"]))
                            self.assertEqual(saved["status"],"recorded")
                    else:
                        w=await call("prepare_witness_statement",{k:witness[k] for k in ("lane","subject","at","topics","draft")})
                        self.assertEqual(w["status"],"revise_draft")
                        self.assertEqual(len(w["unverified_wording"]),2)
                        self.assertIn("I counted eight sacks off the cart on its return.",w["source_backed_wording"])
                        base["at"]=91
                        self.assertEqual((await call("engage_npc",base))["origin"],"remembered")
                        q=dict(kind="favor",job="cart",need_open=True,own_resources_suffice=False,within=60,routes={"Arik":dict(via="office",reachable=True,minutes=25),"carter":dict(via="stand",reachable=True,minutes=15)})
                        r=await call("decide_npc",dict(base,ask=q));self.assertEqual((r["who"],r["memory"]),("Arik","cart-return"))
