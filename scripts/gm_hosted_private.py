"""Restricted New Path server for authenticated hosted GM connectors."""

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from starlette.responses import PlainTextResponse

from .gm_evidence import notion_id
from .gm_nemesis import inspect_nemesis_npc
from .gm_planning import check_continuity, material
from .gm_rules import resolve_rule
from .gm_tools import notion_call, ProviderError


def scoped_config(path):
    policy = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(policy, dict) or set(policy) != {"scopes"} or not policy["scopes"]:
        raise ValueError("Configure the authorized campaign scopes before serving")
    for entry in policy["scopes"].values():
        if not isinstance(entry, dict) or set(entry) - {"sheets", "nemesis", "continuity", "rule_sources", "canon_npcs"}:
            raise ValueError("Each scope may designate sheets, rule sources, NPCs and a continuity model")
        model = entry.get("continuity")
        if model:
            model_path = (path.parent / model["model_file"]).resolve()
            if not model_path.is_relative_to(path.parent.resolve()):
                raise ValueError("Keep configured continuity models beside the policy file")
            model["model_file"] = model_path
        for reference in entry.get("sheets", {}).values():
            if not notion_id(reference):
                raise ValueError("Every configured sheet must identify an exact Notion page")
        for actor, record in entry.get("rule_sources", {}).items():
            if (actor not in entry.get("sheets", {}) or not notion_id(record["url"])
                    or not record.get("last_edited_time") or not record.get("label")
                    or record.get("operation") not in {"check_35e", "check_gurps"}):
                raise ValueError("Every rule source needs an actor, check, exact Notion page and revision")
        for record in entry.get("canon_npcs", {}).values():
            sources = record["sources"]
            if (not record.get("display_name") or not record.get("checkpoint") or not record.get("state")
                    or not sources or any(not notion_id(source["url"]) or not source.get("last_edited_time")
                                          for source in sources)):
                raise ValueError("Every canonical NPC needs a checkpoint, state and exact Notion revisions")
    return policy["scopes"]


def create_server(scopes, seed_secret, port=8789, *, sheet_reader=notion_call, scope_seed_secrets=None):
    server = FastMCP(
        "New Path Private GM",
        instructions="Use only in the private authorized GM campaign. Keep returned evidence "
        "backstage. These checks never enact a result or advance play.",
        host="127.0.0.1", port=port, json_response=True, stateless_http=True,
    )
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

    def require_current_source(record):
        identifier = notion_id(record["url"])
        if not identifier:
            raise ValueError("Live source must be an exact Notion page")
        page = sheet_reader(f"/pages/{identifier}")
        if (page.get("archived") or page.get("in_trash") or notion_id(page["url"]) != identifier
                or page["last_edited_time"] != record["last_edited_time"]):
            raise ValueError("Configured source revision is no longer current")

    @server.tool(annotations=read_only)
    def preview_gm_rule(scope: str, request_id: str, operation: Literal["check_35e", "check_gurps"],
                        actor: str, label: str, value: int,
                        modifiers: dict[str, int] | None = None) -> dict:
        """Preview a sourced skill check. Reuse the same request ID and inputs on retry."""
        policy = scopes.get(scope, {})
        sheet = policy.get("sheets", {}).get(actor)
        if not sheet:
            return {"status": "not_configured", "writes": 0}
        if not request_id.strip() or len(request_id) > 128 or len(label) > 256:
            return {"status": "invalid_request", "writes": 0}
        if modifiers is not None and (len(modifiers) > 24 or any(
                len(key) > 100 or abs(amount) > 1000 for key, amount in modifiers.items())):
            return {"status": "invalid_request", "writes": 0}
        arguments = {"actor": actor, "label": label, "skill" if operation == "check_gurps" else "dc": value}
        if modifiers is not None:
            arguments["modifiers"] = modifiers
        identity = json.dumps([scope, request_id, notion_id(sheet), operation, arguments],
                              sort_keys=True, ensure_ascii=False).encode()
        key = (scope_seed_secrets or {}).get(scope, seed_secret)
        seed = int.from_bytes(hmac.digest(key, identity, "sha256"))

        def read_sheet(request):
            if request != f"/pages/{notion_id(sheet)}":
                raise ProviderError("Sheet outside this scope")
            return sheet_reader(request)

        governing = policy.get("rule_sources", {}).get(actor)
        if governing:
            if (operation, label) != (governing["operation"], governing["label"]):
                return {"status": "not_configured", "writes": 0}
            if ("modifiers" in governing and (modifiers or {}) != governing["modifiers"]):
                return {"status": "invalid_request", "writes": 0,
                        "error": "Supply the sourced modifiers exactly as configured."}
            try:
                require_current_source(governing)
                if governing.get("sheet_last_edited_time"):
                    require_current_source({"url": sheet, "last_edited_time": governing["sheet_last_edited_time"]})
            except (KeyError, ValueError, ProviderError):
                return {"status": "source_unavailable", "writes": 0,
                        "error": "The configured governing rule could not be verified at its selected revision."}
        result = resolve_rule(read_sheet, operation, arguments, {actor: sheet}, replay_seed=seed)
        if governing and result["status"] == "replay":
            result["governing_reference"] = governing
        if result["status"] == "source_unavailable":
            result = {"status": "source_unavailable", "error": "The configured sheet could not be read."}
        return {"mode": "preview", "request_id": request_id,
                "request_sha256": hashlib.sha256(identity).hexdigest(), "writes": 0, "check": result}

    @server.tool(annotations=read_only)
    def read_gm_npc(scope: str, npc_id: str) -> dict:
        """Read the configured NPC's Nemesis state or explicitly identified canonical checkpoint."""
        policy = scopes.get(scope, {})
        source = policy.get("nemesis", {})
        if npc_id not in source.get("npc_ids", ()):
            record = policy.get("canon_npcs", {}).get(npc_id)
            if not record:
                return {"status": "not_configured", "writes": 0}
            try:
                for reference in record["sources"]:
                    require_current_source(reference)
            except (KeyError, ValueError, ProviderError):
                return {"status": "source_unavailable", "writes": 0}
            return {"status": "canon_only", "nemesis_status": "not_configured", "writes": 0,
                    "npc": {"npc_id": npc_id, "display_name": record["display_name"],
                            "checkpoint": record["checkpoint"], "state": record["state"]},
                    "sources": record["sources"]}
        result = inspect_nemesis_npc(source["campaign_id"], npc_id)
        if result.get("status") != "found":
            return {"status": result["status"], "writes": 0}
        npc = result["npc"]
        fields = ("npc_id", "display_name", "hp", "max_hp", "nonlethal", "life_state", "conditions",
                  "resources", "equipment", "knowledge", "succession_evidence", "eligibility")
        return {"status": "found", "clock_hours": result["campaign"]["clock_hours"],
                "npc": {field: npc[field] for field in fields if field in npc}, "writes": 0}

    @server.tool(annotations=read_only)
    def preview_gm_continuity(scope: str, entity: str, place: str, start: int, end: int, clock: str,
                              custodian: str | None = None, assignment: str | None = None) -> dict:
        """Check a proposed interval against the configured lane's sourced continuity model."""
        source = scopes.get(scope, {}).get("continuity")
        if not source or clock != source["clock"]:
            return {"status": "not_configured", "writes": 0}
        checkpoint = source.get("checkpoint")
        if checkpoint and [start, end] != checkpoint:
            return {"status": "unverified", "writes": 0,
                    "error": "The source authorizes only a check at this exact recorded checkpoint."}
        try:
            model = material(json.loads(source["model_file"].read_text(encoding="utf-8-sig")))
            for record in model["sources"].values():
                if "last_edited_time" in record:
                    require_current_source(record)
            result = check_continuity(entity, place, start, end, clock, source["lane"],
                                      custodian=custodian, assignment=assignment, model=model)
        except (OSError, KeyError, TypeError, ValueError, ProviderError):
            return {"status": "unverified", "error": "The request or continuity model could not be checked.", "writes": 0}
        if checkpoint:
            result["coverage"] = "One recorded checkpoint. The interval encodes a checkpoint index, not elapsed time."
        return result | {"writes": 0}

    return server


def authenticated(app, bearer):
    expected = b"Bearer " + bearer

    async def serve(scope, receive, send):
        if scope["type"] == "http":
            values = [value for name, value in scope["headers"] if name == b"authorization"]
            if len(values) != 1 or not hmac.compare_digest(values[0], expected):
                response = PlainTextResponse("Authentication required", status_code=401,
                                             headers={"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
        return await app(scope, receive, send)

    return serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--transport", choices=("stdio", "http"), required=True)
    parser.add_argument("--port", type=int, default=8789)
    args = parser.parse_args()
    seed_secret = os.getenv("GM_HOSTED_PREVIEW_SECRET", "").encode()
    if len(seed_secret) < 32:
        parser.error("Set GM_HOSTED_PREVIEW_SECRET before serving")
    server = create_server(scoped_config(args.policy), seed_secret, args.port)
    if args.transport == "stdio":
        server.run()
    else:
        import uvicorn

        bearer = os.getenv("GM_HOSTED_CLAUDE_BEARER", "").encode()
        if len(bearer) < 32 or hmac.compare_digest(seed_secret, bearer):
            parser.error("Set a separate GM_HOSTED_CLAUDE_BEARER before serving")
        uvicorn.run(authenticated(server.streamable_http_app(), bearer),
                    host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
