"""Stateless playtest transport. A synthetic witness evaluator and a fixed blank record form."""
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import threading

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, PlainTextResponse
import uvicorn

LIMIT = 32 * 1024
PIN = "f6a890de77dff3ad67594588416b292659fa84ab"
BINARY = Path(os.environ.get("GM_SCENE_BIN", "/service/gm-scene")).resolve()
CAPACITY = threading.BoundedSemaphore(2)
EXTERNAL_HOST = os.environ.get("RENDER_EXTERNAL_HOSTNAME","")
HOSTS = ["localhost", "127.0.0.1"] + ([EXTERNAL_HOST] if EXTERNAL_HOST else [])
class Busy(Exception):
    pass

def verify(synthetic, packet):
    if synthetic is not True or not isinstance(packet,dict):
        raise ValueError("Use synthetic test evidence only")
    keys={"op","subject","at","topics","draft","episodes"}
    if set(packet)!=keys or packet["op"]!="witness_statement":
        raise ValueError("Only a read-only witness_statement packet is accepted")
    if not isinstance(packet["subject"],str) or not 0<len(packet["subject"])<=128:
        raise ValueError("Invalid synthetic witness")
    if type(packet["at"]) is not int or not 0<=packet["at"]<=1_000_000_000:
        raise ValueError("Invalid scene tick")
    if not isinstance(packet["draft"],str) or len(packet["draft"])>4096:
        raise ValueError("Invalid draft")
    if not isinstance(packet["topics"],list) or not 1<=len(packet["topics"])<=16:
        raise ValueError("Select one to sixteen topics")
    records=packet["episodes"]
    if not isinstance(records,list) or len(records)>32:
        raise ValueError("Too many witness records")
    ids=set()
    for row in records:
        if not isinstance(row,dict) or set(row)!={"kind","source","event_id","at","evidence"} or row["kind"]!="witness_evidence":
            raise ValueError("Only synthetic witness evidence is accepted")
        if not isinstance(row["source"],str) or not re.fullmatch(r"fixture:[a-zA-Z0-9._-]{1,100}",row["source"]):
            raise ValueError("Use a synthetic fixture label; private source links are not accepted")
        if not isinstance(row["event_id"],str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}",row["event_id"]) or row["event_id"] in ids:
            raise ValueError("Use distinct event IDs")
        ids.add(row["event_id"])
    data=(json.dumps(packet,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()
    if len(data)>LIMIT: raise ValueError("Packet too large")
    if not CAPACITY.acquire(blocking=False):raise Busy()
    try:
        run=subprocess.run([str(BINARY)],input=data,capture_output=True,timeout=4,check=True,
                           env={k:os.environ[k] for k in ("SystemRoot",) if k in os.environ})
    finally:
        CAPACITY.release()
    out=json.loads(run.stdout)
    if "error" in out:raise ValueError("The evaluator rejected the evidence: "+str(out["error"])[:200])
    return {"result":out,"receipt":{"operation":"witness_statement","engine_revision":PIN,
        "exit":run.returncode,"stdout_bytes":len(run.stdout),"stdout_sha256":hashlib.sha256(run.stdout).hexdigest()}}

mcp=FastMCP("New Path synthetic witness tests", host="127.0.0.1", stateless_http=True,
    json_response=True, transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,allowed_hosts=[v for h in HOSTS for v in (h,h+":*")],
        allowed_origins=["https://"+EXTERNAL_HOST] if EXTERNAL_HOST else []))

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False))
def inspect_synthetic_witness(synthetic:bool, packet:dict)->dict:
    """Check a fictional witness packet using Rust. No private or live data. Return the actual stdout receipt."""
    return verify(synthetic,packet)

RECORD_FORMAT_VERSION = "1.0.1"
ORDINARY_TEMPLATE = """## Scope and source
Record ID: [existing stable ID or Notion page URL]
Universe / lane / branch: [universe, lane, live or named synthetic branch]
As of: [established in-world date and clock, or Unknown]
Source: [stable URL or master file and exact heading, lines or event]

## Confirmed in play
- [What actually happened, who did or witnessed it, and existing tags.]
- [A report, if relevant: who told whom what; do not confirm the underlying assertion.]

## Pending and proposed
- Proposed — [offer or unbooked possibility]
- Pending — [what was accepted or submitted, who is responsible, and what is still missing]

## Authority and corrections
Controlling record: [canonical URL or uniquely resolvable record ID]
Effect receipt: None
Supersedes: None
Superseded by: None
"""
TEMPLATE_SHA256 = hashlib.sha256(ORDINARY_TEMPLATE.encode("utf-8")).hexdigest()

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False))
def get_gm_record_format()->dict:
    """Return the blank ordinary GM note in Markdown. Call with no arguments. Never send campaign data. Filing uses the private destination and its native template."""
    return {"standard_version": RECORD_FORMAT_VERSION, "record_type": "ordinary_note", "markdown": ORDINARY_TEMPLATE,
            "sha256": TEMPLATE_SHA256, "writes": 0}

@mcp.custom_route("/v1/ordinary-record.md",methods=["GET"])
async def ordinary_record_form(request):
    return PlainTextResponse(ORDINARY_TEMPLATE,headers={"X-Record-Format-Version": RECORD_FORMAT_VERSION,
            "ETag": '"'+TEMPLATE_SHA256+'"', "X-Content-Type-Options":"nosniff"})

@mcp.custom_route("/health",methods=["GET"])
async def health(request):
    return JSONResponse({"service":"synthetic-witness","ready":BINARY.is_file()},status_code=200 if BINARY.is_file() else 503)

@mcp.custom_route("/v1/witness",methods=["POST"])
async def witness(request):
    if request.headers.get("content-type","").split(";")[0].strip()!="application/json":
        return PlainTextResponse("Send application/json",status_code=415)
    try:
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={"synthetic","packet"}:raise ValueError("Expected synthetic and packet")
        return JSONResponse(await run_in_threadpool(verify,body["synthetic"],body["packet"]),headers={"Cache-Control":"no-store"})
    except (ValueError,TypeError,RecursionError) as exc:
        return JSONResponse({"error":str(exc)[:240]},status_code=400)
    except Busy:
        return PlainTextResponse("Try again later",status_code=429)
    except (OSError,subprocess.SubprocessError):
        return PlainTextResponse("Evaluator unavailable",status_code=503)

class BodyLimit:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope["method"]!="POST":
            return await self.app(scope,receive,send)
        data=bytearray()
        while True:
            msg=await receive()
            if msg["type"]=="http.disconnect":return
            data.extend(msg.get("body",b""))
            if len(data)>LIMIT:
                return await PlainTextResponse("Request too large",status_code=413)(scope,receive,send)
            if not msg.get("more_body",False):break
        if scope.get("path", "").rstrip("/") == "/mcp":
            try:
                message=json.loads(data)
            except (ValueError, RecursionError):
                message=None
            params=message.get("params") if isinstance(message,dict) else None
            if (isinstance(params,dict) and message.get("method")=="tools/call"
                    and params.get("name")=="get_gm_record_format" and params.get("arguments",{})!={}):
                error={"jsonrpc":"2.0","id":message.get("id"),"error":{"code":-32602,"message":"The blank form takes no arguments."}}
                return await JSONResponse(error)(scope,receive,send)
        used=False
        async def replay():
            nonlocal used
            if used:return await receive()
            used=True
            return {"type":"http.request","body":bytes(data),"more_body":False}
        return await self.app(scope,replay,send)

app=mcp.streamable_http_app()
app.add_middleware(BodyLimit)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=HOSTS)

if __name__=="__main__":
    public=os.environ.get("GM_PUBLIC_SYNTHETIC_ONLY")=="yes"
    if not BINARY.is_file():raise SystemExit("Build or supply the Rust gm-scene binary")
    logging.getLogger("mcp").setLevel(logging.WARNING)
    uvicorn.run(app,host="0.0.0.0" if public else "127.0.0.1",port=int(os.environ.get("PORT","8000")),
                access_log=False,log_level="warning",limit_concurrency=16,timeout_keep_alive=4,proxy_headers=False)
