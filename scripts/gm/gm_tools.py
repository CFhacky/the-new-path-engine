"""The New Path GM tools. See docs/runtime-control/GM_TOOLS.md."""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.gm"
if __name__ == "__main__":
    sys.modules["scripts.gm.gm_tools"] = sys.modules[__name__]
sys.modules.setdefault("scripts.gm_tools", sys.modules[__name__])

from . import gm_evidence, gm_recorder, gm_rules
from .gm_dm_screen import DM_SCREEN_TOOLS, lookup_dm_table, open_dm_screen
from .gm_scene import SCENE_TOOLS
from .gm_table_tools import TABLE_TOOLS, register_table_tools
from .gm_close import reconcile_session_close
from .gm_nemesis import inspect_nemesis_npc
from .gm_ordinary_writer import keep_gm_record, plan_gm_record
from .gm_record_check import check as check_ordinary_record
from .gm_impact import ruling_impact_report
from .gm_planning import check_adventure_branch, check_continuity, npc_decision_brief, trace_information
from .gm_workflow import run_gm_workflow
from .gm_s076_hosted import route_campaign_recovery
from .gm_campaign_inspections import add_campaign_inspection_tool, individual_inspection_tools

PLANNING_TOOLS = (check_adventure_branch, check_continuity, npc_decision_brief,
                  trace_information, ruling_impact_report, reconcile_session_close)

VAULT = "CFhacky/campaign-development-vault"
VAULT_REV = "2ec811b93ca8c3af5192a79327a40a1deee9aa43"
ATLAS = "CFhacky/baen-campaign-atlas"
ATLAS_REV = "0ce1eb2203035a4bf862a6096c7b25a352466135"
CHANGE_LOG = "83d9b4a3-9489-46e0-b7d5-d17ba224ef68"
CHANGE_LOG_URL = "https://app.notion.com/p/a0608e73cc4c4a6484ee783a69d93ee2"
SURFACE_SKILL = "surface-campaign-master-gm"

from . import gm_catalog

# Private settings can be shared by installed clients launching this same checkout.
# Explicit host settings (including an isolated test register) always win.
def _desk_settings():
    p = Path(os.getenv("GM_TOOLS_SETTINGS") or (Path(__file__).resolve().parents[1] / "gm_desk.private.json"))
    if p.is_file() and (__name__ == "__main__" or sys.argv[1:2] == ["serve"] or os.environ.get("_GM_TOOLS_CLI") == "1"):
        allowed = {"GM_TOOLS_ADVENTURE_INDEX", "GM_TOOLS_ROUTE_PROFILE", "GM_TOOLS_SKILL_INDEX",
                   "GM_TOOLS_SKILL_CACHE", "GM_TOOLS_SHARED_CLOSE_URL", "GM_TOOLS_RECORD_PAGES"}
        for key, value in json.loads(p.read_text(encoding="utf-8-sig")).items():
            if key in allowed and isinstance(value,str):
                os.environ.setdefault(key,value)
_desk_settings()

SKILLS = gm_catalog.skills(os.getenv("GM_TOOLS_SKILL_INDEX") or
                           Path(__file__).resolve().parents[1] / "data/gm_skill_catalog.md")
TASKS = {
    "session_open": ("campaign-dispatch", SURFACE_SKILL, "campaign-session-protocol"),
    "session_close": ("campaign-session-protocol",),
    "rules": ("hybrid-35e-conversion",),
    "dungeon": ("dungeon-crawl-engine",),
    "lore": ("world-lore-reference",),
    "loot": ("loot-engine",),
    "domain": ("empire-operations-engine", "organizational-operations"),
    "veil": ("empire-operations-engine",),
    "construction": ("empire-operations-engine",),
    "translate": ("system-translator",),
    "magic_research": ("hybrid-magic-research",),
    "menzoberranzan_investigation": ("menzoberranzan-master-gm",),
}
TASK_REFERENCES = {
    ("domain", "empire-operations-engine"): (
        "references/neglect-mechanics.md", "references/competitor-actions.md",
    ),
    ("veil", "empire-operations-engine"): ("references/veil-discovery-system.md",),
    ("construction", "empire-operations-engine"): ("references/construction-sub-routine.md",),
    ("translate", "system-translator"): ("references/exchange-rates.md",),
    ("loot", "loot-engine"): ("references/proc-conventions.md", "references/unique-design.md"),
    ("menzoberranzan_investigation", "menzoberranzan-master-gm"): ("references/information-flow.md",),
}
SURFACE_ARCS = {
    "arik-north": "references/arc-arik-north.md",
    "shivan-waterdeep": "references/arc-shivan-waterdeep.md",
}
SURFACE_REFERENCES = (
    "references/voice-corrections.md",
    "references/prose-gold-standard.md",
    "references/continuation-discipline.md",
)


class ProviderError(RuntimeError):
    """A failure to read or verify source material."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def request_json(url, headers, body=None, *, method=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ProviderError(f"HTTP {exc.code}", exc.code) from None
    except (URLError, TimeoutError):
        raise ProviderError("Network request failed") from None
    except (UnicodeError, ValueError):
        raise ProviderError("Invalid JSON response") from None


def github_file(repo, revision, path):
    cache = os.getenv("GM_TOOLS_SKILL_CACHE")
    if cache and re.fullmatch("[a-f0-9]{40}", revision):
        try:
            hit = gm_catalog.cached_skill(cache, f"https://github.com/{repo}/blob/{revision}/{path}")
        except (OSError, ValueError) as exc:
            raise ProviderError(f"Cannot verify skill cache: {exc}") from None
        if hit is not None:
            return hit
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "new-path-gm-tools"}
    token = os.getenv("GM_TOOLS_GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    result = request_json(
        f"https://api.github.com/repos/{repo}/contents/{quote(path)}?ref={revision}",
        headers,
    )
    if not isinstance(result, dict) or result.get("encoding") != "base64":
        raise ProviderError("GitHub did not return an inline file")
    try:
        raw = base64.b64decode("".join(result["content"].split()), validate=True)
        content = raw.decode("utf-8")
    except (TypeError, AttributeError, KeyError, UnicodeError, binascii.Error):
        raise ProviderError("GitHub returned invalid UTF-8 file content") from None
    git_blob = f"blob {len(raw)}\0".encode() + raw
    blob_sha = hashlib.sha1(git_blob, usedforsecurity=False).hexdigest()
    if result.get("sha") != blob_sha or result.get("path") != path:
        raise ProviderError("GitHub content did not match its blob SHA or requested path")
    return content, blob_sha, hashlib.sha256(raw).hexdigest()


def _load_one(skill, arc, references):
    """Read and verify one known skill and its requested references."""
    if skill not in SKILLS:
        return {"complete": False, "error": "Unknown skill", "available_skills": list(SKILLS)}
    if skill == SURFACE_SKILL and arc not in SURFACE_ARCS:
        return {"complete": False, "error": "Choose a surface arc", "available_arcs": list(SURFACE_ARCS)}
    if skill != SURFACE_SKILL and arc is not None:
        return {"complete": False, "error": "This skill does not take a surface arc"}

    repo, revision, directory = SKILLS[skill]
    paths = ["SKILL.md"]
    if skill == SURFACE_SKILL:
        paths.extend((SURFACE_ARCS[arc], *SURFACE_REFERENCES))
    paths.extend(reference for reference in references if reference not in paths)
    files, errors = [], []
    for relative_path in paths:
        path = f"{directory}/{relative_path}"
        url = f"https://github.com/{repo}/blob/{revision}/{path}"
        try:
            content, blob_sha, sha256 = github_file(repo, revision, path)
        except ProviderError as exc:
            errors.append({"path": path, "url": url, "error": str(exc)})
            continue
        files.append({
            "path": path, "url": url, "git_blob_sha": blob_sha,
            "sha256": sha256, "content": content,
        })
    return {
        "complete": not errors, "skill": skill, "arc": arc, "repository": repo,
        "revision": revision, "files": files, "errors": errors,
    }


def load_gm_skill(
    skill: str | None = None, arc: str | None = None, task: str | None = None,
    references: dict[str, list[str]] | None = None,
) -> dict:
    """Read and verify the pinned skill(s) for an exact skill name or registered task."""
    if bool(skill) == bool(task) or (task and task not in TASKS):
        return {"complete": False, "error": "Choose a known skill or task",
                "available_skills": list(SKILLS), "available_tasks": list(TASKS)}
    names = TASKS[task] if task else (skill,)
    if arc and SURFACE_SKILL not in names:
        return {"complete": False, "error": "A surface arc only applies to the surface GM skill"}
    if SURFACE_SKILL in names and arc not in SURFACE_ARCS:
        return {"complete": False, "error": "Choose a surface arc", "available_arcs": list(SURFACE_ARCS)}
    references = references or {}
    if set(references) - set(names) or any(
        len(paths) > 12 or any(
            not re.fullmatch(r"(references|assets|scripts)/[\w./-]+", path) or
            any(part in {"", ".", ".."} for part in path.split("/")) for path in paths
        ) for paths in references.values()
    ):
        return {"complete": False, "error": "Supply paths confined to the selected skill package"}
    receipts = [
        _load_one(name, arc if name == SURFACE_SKILL else None, dict.fromkeys(
            (*TASK_REFERENCES.get((task, name), ()), *references.get(name, ()))
        ))
        for name in names
    ]
    if not task:
        return receipts[0]
    return {"complete": all(item["complete"] for item in receipts), "task": task, "skills": receipts}


def property_value(item):
    kind = item["type"]
    value = item[kind]
    if kind in {"title", "rich_text"}:
        return "".join(part["plain_text"] for part in value)
    if kind == "select":
        return value["name"] if value else None
    if kind == "multi_select":
        return [option["name"] for option in value]
    if kind == "relation":
        return {"page_ids": [row["id"] for row in value], "has_more": item.get("has_more", False)}
    return value


def notion_call(path, body=None, *, method=None):
    token = os.getenv("GM_TOOLS_NOTION_TOKEN")
    if not token:
        raise ProviderError("GM_TOOLS_NOTION_TOKEN is required")
    return request_json(
        f"https://api.notion.com/v1{path}",
        {
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2025-09-03",
            "Content-Type": "application/json",
        },
        body, method=method,
    )


def notion_query(body):
    return notion_call(f"/data_sources/{CHANGE_LOG}/query", body)


def lookup_canon(
    term: str = "", campaign_arc: str | None = None, page_size: int = 10,
    cursor: str | None = None, universe: str | None = None, in_world_date: str | None = None,
    actor: str | None = None, governing_page: str | None = None,
) -> dict:
    """Find Notion rulings, supersession, governing passages and in-world knowledge evidence."""
    filters = []
    if term.strip():
        def contains(text):
            return {"or": [
                {"property": "Change", "title": {"contains": text}},
                {"property": "Summary", "rich_text": {"contains": text}},
            ]}

        words = gm_evidence.search_words(term)
        if "?" in term and words:
            filters.extend(contains(word) for word in words)
        else:
            filters.append(contains(term.strip()))
    if campaign_arc:
        filters.append({"property": "Campaign Arc", "multi_select": {"contains": campaign_arc}})
    result = {
        "source": CHANGE_LOG_URL, "term": term.strip(), "campaign_arc": campaign_arc,
        "authority": "Canon Change Log evidence; follow linked pages and supersession records for a ruling.",
    }
    if not filters:
        if governing_page:
            return gm_evidence.canon_context(notion_call, result | {"status": "direct_lookup", "records": []},
                                             term=term, actor=actor, universe=universe,
                                             in_world_date=in_world_date, governing_page=governing_page)
        return result | {"status": "invalid_request", "error": "Supply a term, campaign arc or governing page"}
    if not 1 <= page_size <= 25:
        return result | {"status": "invalid_request", "error": "page_size must be between 1 and 25"}

    body = {
        "filter": filters[0] if len(filters) == 1 else {"and": filters},
        "sorts": [
            {"property": "Change Date", "direction": "descending"},
            {"timestamp": "created_time", "direction": "descending"},
        ],
        "page_size": page_size,
    }
    if cursor:
        body["start_cursor"] = cursor
    try:
        response = notion_query(body)
        records = [
            {
                "page_id": page["id"], "url": page["url"], "last_edited_time": page["last_edited_time"],
                "properties": {key: property_value(value) for key, value in page["properties"].items()
                               if key != "Source Chat"},
            }
            for page in response["results"]
        ]
        has_more, next_cursor = response["has_more"], response["next_cursor"]
        if has_more and not next_cursor:
            raise ValueError("Missing continuation cursor")
    except ProviderError as exc:
        if governing_page:
            return gm_evidence.canon_context(
                notion_call, result | {"status": "partial", "error": str(exc), "records": []},
                term=term, actor=actor, universe=universe, in_world_date=in_world_date,
                governing_page=governing_page,
            )
        return result | {"status": "unavailable", "error": str(exc)}
    except (AttributeError, KeyError, TypeError, ValueError):
        return result | {"status": "unavailable", "error": "Unexpected Notion query response"}
    output = result | {
        "status": "matches" if records else ("empty_page" if has_more else "no_matches"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "records": records, "has_more": has_more, "next_cursor": next_cursor,
    }

    return gm_evidence.canon_context(notion_call, output, term=term, actor=actor, universe=universe,
                                     in_world_date=in_world_date, governing_page=governing_page)


def check_triggers(
    lane: str = "", at: str = "", phase: str = "On event", evidence: dict | None = None,
    hypothetical: bool = False, clock: str | None = None, atiesh_sockets: list[str] | None = None,
    assumed_fired: list[str] | None = None, event_query: str | None = None,
    atiesh_same_tenday: bool | None = None,
) -> dict:
    """Check live trigger dependencies or preview an Atiesh socket scenario without writing state."""
    if atiesh_sockets is not None:
        return gm_evidence.preview_atiesh(notion_call, atiesh_sockets, atiesh_same_tenday)
    return gm_evidence.check_triggers(notion_call, lane, at, phase, evidence, hypothetical, clock,
                                      assumed_fired, event_query)


def resolve_rule(
    operation: str, arguments: dict, sheets: dict[str, str], costs: list[dict] | None = None,
    replay_seed: int | None = None,
) -> dict:
    """Resolve with an existing engine. Return raw dice and proposed costs and state changes."""
    return gm_rules.resolve_rule(notion_call, operation, arguments, sheets, costs, replay_seed)


def record_campaign_change(event: dict, confirm: str | None = None) -> dict:
    """Preview a played consequence, or commit the exact reviewed preview using its confirmation."""
    return gm_recorder.record_campaign_change(notion_call, event, confirm)


def validate_gm_record(readback: str | dict, expected_source: str | None = None,
                       proposed_only: list[str] | None = None,
                       superseded_receipts: list[str] | None = None,
                       unsettled_effects: list[str] | None = None) -> dict:
    """Check the ordinary Notion note after reading it back. Pass the saved Markdown
    or full fetch JSON, with independent source/receipt evidence when available.
    This private tool only checks supplied content and never reads a URL or writes.
    A valid structure does not prove a narrated event or an applied resource change.
    Specialized records and the handoff use their own formats.
    """
    raw = readback if isinstance(readback, str) else json.dumps(readback)
    return check_ordinary_record(raw, expected_source=expected_source,
                                 proposed_only=proposed_only or [],
                                 superseded_receipts=superseded_receipts or [],
                                 unsettled_effects=unsettled_effects or [])


def serve():
    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
    except ImportError:
        raise SystemExit("Install the Python mcp package to serve these tools.") from None
    server = FastMCP("new-path-gm-tools", instructions=(
        "Start a play turn or module-authoring pass with open_dm_screen(mode='play'|'author') "
        "to select the right tool, consult book-RAW tables via lookup_dm_table, and read active scene coherence. "
        "For Arik or Shi'van, use run_gm_workflow for table decisions. Start without inputs "
        "to read the matching campaign sources and skill files. Use that skill procedure "
        "and those records to prepare inputs. Follow the native record destination "
        "and its normal write and readback procedure for a played outcome. "
        "During campaign play, when the player engages a civilian, call engage_npc "
        "and use decide_npc for their decision. If it returns consider_responses, "
        "complete its follow-up yourself before narrating. Keep private evidence "
        "backstage. Use the table tools with the exact checkpoint, governing skill and "
        "evidence you actually opened. Gate the player's declaration before translating it "
        "into a turn. Review a refused action before proposing a different declaration. "
        "Audit player-facing factual clauses against the viewpoint's evidence. "
        "Trace dispatch delivery and test authority before using an order. Forecast elapsed time "
        "and world moves before advancing play. Check personnel, supplies and funds against "
        "their own registers. Reconcile the exact checkpoint and read back a prior GM's receipt "
        "before treating a transfer as settled. "
        "Use remember_scene for what was actually played. Before reporting "
        "an ordinary GM note verified, read the saved Notion page and call validate_gm_record. "
        "For an ordinary filing, use keep_gm_record on authorized slots or plan_gm_record with your private Notion connector. Replay the request on a fresh fetch before acknowledging it; check claims and receipts independently."
    ))
    server.add_tool(load_gm_skill)
    server.add_tool(lookup_canon)
    server.add_tool(check_triggers)
    server.add_tool(resolve_rule)
    server.add_tool(record_campaign_change)
    server.add_tool(validate_gm_record)
    server.add_tool(plan_gm_record)
    server.add_tool(keep_gm_record)
    server.add_tool(inspect_nemesis_npc)
    for tool in DM_SCREEN_TOOLS:
        server.add_tool(tool, annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    server.add_tool(run_gm_workflow, annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    server.add_tool(route_campaign_recovery, annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    add_campaign_inspection_tool(server, {"universe-2-readonly": {"campaign_inspections": True}})
    for tool in individual_inspection_tools():
        server.add_tool(tool, annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    for tool in (*PLANNING_TOOLS, *SCENE_TOOLS):
        server.add_tool(tool)
    register_table_tools(server)

    @server.resource("dm-screen://play", mime_type="application/json")
    def dm_screen_play_resource() -> str:
        return json.dumps(open_dm_screen(mode="play"), indent=2)

    @server.resource("dm-screen://author", mime_type="application/json")
    def dm_screen_author_resource() -> str:
        return json.dumps(open_dm_screen(mode="author"), indent=2)

    @server.resource("dm-screen://tables", mime_type="application/json")
    def dm_screen_tables_resource() -> str:
        return json.dumps(lookup_dm_table(), indent=2)

    server.run(transport="stdio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    skills = commands.add_parser("load-gm-skill")
    skills.add_argument("skill", nargs="?", choices=SKILLS)
    skills.add_argument("--task", choices=TASKS)
    skills.add_argument("--arc", choices=SURFACE_ARCS)
    canon = commands.add_parser("lookup-canon")
    canon.add_argument("term", nargs="?", default="")
    canon.add_argument("--campaign-arc")
    canon.add_argument("--page-size", type=int, default=10)
    canon.add_argument("--cursor")
    canon.add_argument("--universe")
    canon.add_argument("--in-world-date")
    canon.add_argument("--actor")
    canon.add_argument("--governing-page")
    inspections = {tool.__name__.replace("_", "-"): tool for tool in individual_inspection_tools()}
    extra = {
        "check-triggers": check_triggers,
        "resolve-rule": resolve_rule,
        "record-campaign-change": record_campaign_change,
        "validate-gm-record": validate_gm_record,
        "plan-gm-record": plan_gm_record,
        "keep-gm-record": keep_gm_record,
        "inspect-nemesis-npc": inspect_nemesis_npc,
        "run-gm-workflow": run_gm_workflow,
        "route-campaign-recovery": route_campaign_recovery,
        **{tool.__name__.replace("_", "-"): tool for tool in (
            *DM_SCREEN_TOOLS, *PLANNING_TOOLS, *SCENE_TOOLS, *TABLE_TOOLS,
        )},
        **inspections,
    }
    for name in extra:
        command = commands.add_parser(name)
        command.add_argument("--input", type=Path, help="JSON request file; defaults to stdin")
        if name == "project-paper-doll":
            command.add_argument("--html", action="store_true", help="render the read-only paper-doll view")
    commands.add_parser("serve")
    args = parser.parse_args()
    if args.command == "serve":
        serve()
        return 0
    if args.command == "scene-tool-index" and not args.input and sys.stdin.isatty():
        print(json.dumps(extra[args.command](), indent=2))
        return 0
    if args.command == "load-gm-skill":
        result = load_gm_skill(args.skill, args.arc, args.task)
    elif args.command == "lookup-canon":
        result = lookup_canon(args.term, args.campaign_arc, args.page_size, args.cursor,
                              args.universe, args.in_world_date, args.actor, args.governing_page)
    else:
        try:
            if args.input:
                raw = args.input.read_text(encoding="utf-8-sig")
            elif args.command in ("open-dm-screen", "lookup-dm-table"):
                raw = "" if sys.stdin.isatty() else sys.stdin.read()
                raw = raw.strip() or "{}"
            else:
                raw = sys.stdin.read()
            payload = json.loads(raw)
            if args.command in inspections:
                if not isinstance(payload, dict):
                    raise ValueError("Provide a typed inspection object or the existing request envelope")
                request = payload["request"] if set(payload) == {"request"} else payload
                result = inspections[args.command](request)
            else:
                result = extra[args.command](**payload)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            result = {"status": "invalid_request", "error": str(exc)}
            if isinstance(exc, TypeError) and args.command in extra:
                import inspect
                result["expected_params"] = list(inspect.signature(extra[args.command]).parameters)

    if getattr(args, "html", False) and result.get("status") in {"projected", "ruling_required"}:
        from .gm_paper_doll_view import render_paper_doll
        print(render_paper_doll(result))
    else:
        print(json.dumps(result, indent=2))
    if (extra.get(args.command) in TABLE_TOOLS or args.command in inspections or args.command == "run-gm-workflow"
            ) and result.get("status") == "invalid_request":
        return 1
    return 1 if result.get("complete") is False or "error" in result or result.get("status") in {
        "ruling_required", "writer_waiting", "blocked", "incomplete", "needs_reconciliation",
        "needs_review", "conflict", "artifact_pending", "checkpoint_mismatch",
    } else 0


if __name__ == "__main__":
    raise SystemExit(main())
