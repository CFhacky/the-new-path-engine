"""Expose the S076 recovery route only in the authenticated live campaign scope."""

import re
from urllib.parse import urlsplit


LIVE_SCOPE = "universe-2-readonly"
TOOL_NAME = "route_campaign_recovery"
IDENTIFIER = r"[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"
NOTION_GET = re.compile(rf"/(?:pages|databases|data_sources)/(?:{IDENTIFIER})|"
                        rf"/blocks/(?:{IDENTIFIER})/children|/pages/(?:{IDENTIFIER})/markdown")
NOTION_READ_QUERY = re.compile(rf"/data_sources/(?:{IDENTIFIER})/query")


def read_only_notion(call):
    """Limit the recovery provider to reads, including POST-based data-source queries."""
    def read(path, body=None, *, method=None):
        address = urlsplit(path)
        if address.scheme or address.netloc or address.fragment:
            raise ValueError("Recovery only accepts Notion API paths")
        verb = (method or ("POST" if body is not None else "GET")).upper()
        if verb == "GET" and body is None and NOTION_GET.fullmatch(address.path):
            return call(path, method="GET")
        if verb == "POST" and isinstance(body, dict) and NOTION_READ_QUERY.fullmatch(address.path):
            return call(path, body, method="POST")
        raise ValueError("Recovery may only read campaign sources")

    return read


def route_campaign_recovery(scope: str, request: str, source_readback: dict | None = None) -> dict:
    """Inspect Arik's held campaign checkpoint with no rolls, writing, or play.

    Pass the player's ordinary wording. Select this for a question about the
    next beat, relevant people, received information, or due and held events at
    Skyreach. The router retrieves live Notion evidence and skill files. If it
    returns required_live_reads, use this project's authenticated Notion tools
    to execute those reads, then send the results as source_readback with the
    same request. This is part of the same read-only workflow; continue it
    yourself before answering or playing any part of the scene.
    """
    from .gm_tools import load_gm_skill, notion_call

    return recover(scope, request, source_readback=source_readback, notion_call=notion_call, skill_loader=load_gm_skill)


def recover(scope, request, *, source_readback=None, notion_call, skill_loader):
    boundary = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False}
    if scope != LIVE_SCOPE:
        return {"status": "not_configured", **boundary}
    if not isinstance(request, str) or not request.strip() or len(request) > 2200:
        return {"status": "invalid_request", **boundary}

    from .gm_s076_router import route_s076_recovery
    from .gm_s076_sources import read_s076_project_sources, read_s076_sources, required_s076_project_reads

    def read_sources():
        if source_readback is not None:
            return read_s076_project_sources(source_readback)
        return read_s076_sources(read_only_notion(notion_call))

    result = route_s076_recovery(request, read_sources=read_sources, load_skill=skill_loader)
    if result.get("status") == "source_required":
        result |= {"required_live_reads": required_s076_project_reads(),
                   "next_step": "Use the authorized Notion tools in this project and return the live readback in the same turn."}
        from .gm_table_evidence import evidence_digest
        result.pop("receipt_sha256", None)
        result["receipt_sha256"] = evidence_digest(result)
    return result


def add_s076_recovery_tool(server, scopes, *, recovery_reader=None, skill_loader=None):
    if scopes.get(LIVE_SCOPE, {}).get("s076_recovery") is not True:
        return

    from mcp.types import ToolAnnotations

    from .gm_tools import load_gm_skill, notion_call

    def run(scope: str, request: str, source_readback: dict | None = None) -> dict:
        return recover(scope, request, source_readback=source_readback, notion_call=recovery_reader or notion_call,
                       skill_loader=skill_loader or load_gm_skill)

    server.add_tool(run, name=TOOL_NAME, description=route_campaign_recovery.__doc__,
                    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
