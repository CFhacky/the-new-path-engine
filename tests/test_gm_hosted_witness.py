"""Launch the transport on loopback and check both interfaces against real Rust stdout."""
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
HAVE_SDK=importlib.util.find_spec("mcp") is not None

def packet():
    return {"op":"witness_statement","subject":"Vela","at":23,"topics":["unload"],
            "draft":"I counted seven red jars at unloading.","episodes":[{
                "kind":"witness_evidence","source":"fixture:quay-a3f9","event_id":"witness-unload-60b7","at":19,
                "evidence":{"observer":"Vela","topic":"unload","occurred_at":18,"fact":{
                    "basis":"count","quantity":7,"noun":"jars","descriptors":[],"occasion":"at unloading"}}}]}

@unittest.skipUnless(HAVE_SDK and (os.getenv("GM_SCENE_BIN") or shutil.which("cargo")), "Rust binary and MCP SDK required")
class HostedWitness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name="gm-scene.exe" if os.name=="nt" else "gm-scene"
        cls.binary=Path(os.getenv("GM_SCENE_BIN") or ROOT/"native/target/release"/name).resolve()
        if not cls.binary.exists():subprocess.run(["cargo","build","--release","--locked","--manifest-path",str(ROOT/"native/Cargo.toml"),"--bin","gm-scene"],check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        cls.url=f"http://127.0.0.1:{port}"
        cls.service=subprocess.Popen([sys.executable,str(ROOT/"hosted/scene_service.py")],
            env=dict(os.environ,GM_SCENE_BIN=str(cls.binary),PORT=str(port),GM_PUBLIC_SYNTHETIC_ONLY="no"))
        cls.addClassCleanup(cls.stop)
        for _ in range(200):
            if cls.service.poll() is not None:raise RuntimeError("service exited")
            try:
                with urllib.request.urlopen(cls.url+"/health",timeout=.5) as response:
                    if json.load(response)["ready"]:break
            except OSError:pass
            time.sleep(.1)
        else:raise RuntimeError("service did not start")
    @classmethod
    def stop(cls):
        cls.service.terminate()
        try:cls.service.wait(timeout=5)
        except subprocess.TimeoutExpired:cls.service.kill();cls.service.wait()
    def post(self,data,path="/v1/witness",ctype="application/json"):
        return urllib.request.urlopen(urllib.request.Request(self.url+path,data=data,headers={"Content-Type":ctype}),timeout=8)
    def check_receipt(self,reply):
        raw=subprocess.run([str(self.binary)],input=(json.dumps(packet())+"\n").encode(),capture_output=True,check=True).stdout
        self.assertEqual(reply["result"],json.loads(raw))
        self.assertEqual(reply["receipt"]["stdout_sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(reply["receipt"]["stdout_bytes"],len(raw))
        self.assertEqual(reply["receipt"]["exit"],0)
    def test_http_invokes_the_binary(self):
        with self.post(json.dumps({"synthetic":True,"packet":packet()}).encode()) as r:self.check_receipt(json.load(r))
    def test_mcp_exposes_readonly_witness_and_identical_blank_format(self):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
        import httpx
        def local_client(**options):
            return httpx.AsyncClient(**options,trust_env=False)
        async def exercise():
            async with streamablehttp_client(self.url+"/mcp",httpx_client_factory=local_client) as (read,write,_), ClientSession(read,write) as c:
                await c.initialize()
                listing=(await c.list_tools()).tools
                self.assertEqual({t.name for t in listing},{"inspect_synthetic_witness","get_gm_record_format"})
                self.assertTrue(all(t.annotations.readOnlyHint for t in listing))
                fields=next(t.inputSchema for t in listing if t.name=="get_gm_record_format")
                self.assertEqual(fields.get("properties",{}),{})
                form=await c.call_tool("get_gm_record_format",{})
                self.assertFalse(form.isError,form)
                content=form.structuredContent or json.loads(form.content[0].text)
                with urllib.request.urlopen(self.url+"/v1/ordinary-record.md",timeout=4) as published:
                    self.assertEqual(published.headers["X-Record-Format-Version"],"1.0.1")
                    raw=published.read()
                self.assertEqual(content["record_type"],"ordinary_note")
                self.assertEqual(content["standard_version"],"1.0.1")
                self.assertEqual(content["writes"],0)
                self.assertEqual(raw.decode(),content["markdown"])
                self.assertEqual([line for line in content["markdown"].splitlines() if line.startswith("## ")],
                    ["## Scope and source","## Confirmed in play","## Pending and proposed","## Authority and corrections"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(),content["sha256"])
                self.assertNotIn("https://",content["markdown"])
                reply=await c.call_tool("inspect_synthetic_witness",{"synthetic":True,"packet":packet()})
                self.assertFalse(reply.isError,reply)
                self.check_receipt(reply.structuredContent or json.loads(reply.content[0].text))
        asyncio.run(exercise())
    def test_format_rejects_input(self):
        msg={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_gm_record_format","arguments":{"note":"synthetic unwanted input"}}}
        with self.post(json.dumps(msg).encode(),"/mcp") as response:
            rejection=json.load(response)
            self.assertEqual(rejection["error"]["code"],-32602)
            self.assertNotIn("synthetic unwanted input",json.dumps(rejection))
    def test_reject_wrong_scope_duplicate_records_and_private_source_links(self):
        a=packet();b=packet();b["episodes"]*=2
        c=packet();c["episodes"][0]["source"]="https://example.org/private"
        for body in ({"synthetic":False,"packet":a},{"synthetic":True,"packet":dict(a,op="remember_scene")},
                     {"synthetic":True,"packet":b},{"synthetic":True,"packet":c}):
            with self.subTest(body=body),self.assertRaises(urllib.error.HTTPError) as err:self.post(json.dumps(body).encode())
            self.assertEqual(err.exception.code,400)
    def test_reject_large_bodies_on_both_routes(self):
        for path in ("/v1/witness","/mcp"):
            with self.subTest(path=path),self.assertRaises(urllib.error.HTTPError) as err:self.post(b" "*33000,path)
            self.assertEqual(err.exception.code,413)
    def test_reject_non_json_rest_request(self):
        with self.assertRaises(urllib.error.HTTPError) as err:self.post(b"{}",ctype="text/plain")
        self.assertEqual(err.exception.code,415)
