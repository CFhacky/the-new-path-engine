"""Exercise an unscripted request over the normal MCP interface using disposable memory."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "native/target/release" / ("gm-scene.exe" if os.name == "nt" else "gm-scene")
FACT = "The porter switched the signed order"
QUESTION = "Would you tell the harbour master who switched those orders?"


def option(action, serves=(), conditions=(), conflicts=(), cost="none"):
    return dict(action=action, serves=list(serves), conflicts=list(conflicts), cost=cost,
                requires=[dict(fact=FACT, value=True, basis=basis) for basis in conditions])


async def exercise(command, args, directory, base_env=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    journal = Path(directory) / "witness.sqlite"
    env = dict(base_env or {}, GM_SCENE_JOURNAL=str(journal))
    if os.environ.get("GM_SCENE_BIN"):
        env["GM_SCENE_BIN"] = os.environ["GM_SCENE_BIN"]
    params = StdioServerParameters(command=command, args=args, env=env)
    area = json.loads((ROOT / "examples/gm_tools/wharf_area.json").read_text())
    base = dict(lane="U2/testing/days", subject="counter", at=0)
    motive = "keep promises"
    responses = [
        option("give an eyewitness account", [motive], ["firsthand"]),
        option("attribute the report to the person who brought it", [motive], ["hearsay"]),
        option("explain that I cannot identify the person"),
        option("abandon a promised delivery to investigate", [motive], conflicts=["ferry order"]),
    ]
    choices = []
    for stage in range(2):
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            welcome = await client.initialize()
            assert "decide_npc" in welcome.instructions

            async def call(tool, **kwargs):
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError, reply
                return json.loads(reply.content[0].text)

            async def record(eid, event):
                args = dict(base, event_id=eid, event=event)
                preview = await call("remember_scene", **args)
                receipt = await call("remember_scene", **args, confirm=preview["confirmation"])
                assert receipt["status"] == "recorded"

            async def decide(topic=QUESTION, alternatives=None, **scope):
                ask = dict(kind="request", topic=topic)
                if alternatives is not None:
                    ask["responses"] = alternatives
                return await call("decide_npc", **(base | scope), ask=ask)

            if stage == 0:
                profile = await call("engage_npc", **base, role="chandler", area=area)
                await record("meet", profile["proposed_event"])
                brief = await decide()
                assert brief["next_tool"] == "decide_npc" and FACT not in brief["beliefs"]
                assert brief["obligations"] == ["ferry order"]
                verdict = await decide(alternatives=responses)
                assert verdict["action"] == responses[2]["action"] and not verdict["committed"]
                assert verdict["assessed"][3]["conflicting_obligations"] == ["ferry order"]
                choices.append(verdict["action"])
                base["at"] = 1
                await record("report", dict(kind="belief", observer="counter", basis="hearsay",
                                             fact=FACT, value=True, source="the carter's report"))
            else:
                brief = await decide()
                assert brief["beliefs"][FACT]["event_id"] == "report"
                verdict = await decide(alternatives=responses)
                assert verdict["action"] == responses[1]["action"]
                choices.append(verdict["action"])
                base["at"] = 2
                await record("seen", dict(kind="belief", observer="counter", basis="firsthand",
                                           fact=FACT, value=True, source="at the counter on the second visit"))
                verdict = await decide(alternatives=responses)
                assert verdict["action"] == responses[0]["action"]
                assert verdict["assessed"][0]["evidence"][FACT]["event_id"] == "seen"
                choices.append(verdict["action"])
                past = await decide(alternatives=responses, at=1)
                assert past["action"] == responses[1]["action"]
                stranger = await decide(alternatives=responses, subject="other shop", role="chandler", area=area)
                assert stranger["action"] == responses[2]["action"]
                # A different kind of request uses the same evaluator.
                alternatives = [option("bring it myself", [motive], cost="substantial"),
                                option("let the clerk collect it here", [motive], cost="minor")]
                delivery = await decide("Could you get this parcel to the clerk?", alternatives)
                assert delivery["action"] == alternatives[1]["action"]
                alternatives[0]["cost"] = "minor"
                tied = await decide("Could you get this parcel to the clerk?", alternatives)
                assert tied["ruling_required"] and tied["action"] is None
                alternatives[0]["serves"] = ["invented motive"]
                invalid = await decide("Could you get this parcel to the clerk?", alternatives)
                assert "Unknown motive" in invalid["error"]
    return choices


@unittest.skipUnless(importlib.util.find_spec("mcp") and (BINARY.exists() or os.getenv("GM_SCENE_BIN")),
                     "MCP SDK and built scene binary required")
class UnanticipatedRequest(unittest.TestCase):
    def test_witness_and_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            asyncio.run(exercise(sys.executable, [str(ROOT / "scripts/gm_tools.py"), "serve"], directory))
