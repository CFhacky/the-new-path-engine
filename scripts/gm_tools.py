"""Read-only GM tools for The New Path. See docs/runtime-control/GM_TOOLS.md."""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

VAULT = "CFhacky/campaign-development-vault"
VAULT_REV = "2ec811b93ca8c3af5192a79327a40a1deee9aa43"
ATLAS = "CFhacky/baen-campaign-atlas"
ATLAS_REV = "0ce1eb2203035a4bf862a6096c7b25a352466135"
CHANGE_LOG = "83d9b4a3-9489-46e0-b7d5-d17ba224ef68"
CHANGE_LOG_URL = "https://app.notion.com/p/a0608e73cc4c4a6484ee783a69d93ee2"
SURFACE_SKILL = "surface-campaign-master-gm"

SKILLS = {
    SURFACE_SKILL: (VAULT, VAULT_REV, f"skills/{SURFACE_SKILL}"),
    "campaign-session-protocol": (
        VAULT, VAULT_REV, "skills/campaign-session-protocol",
    ),
    "campaign-dispatch": (
        ATLAS, ATLAS_REV, "plugins/session-discipline/skills/campaign-dispatch",
    ),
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


def request_json(url, headers, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(url, data=data, headers=headers)
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ProviderError(f"HTTP {exc.code}") from None
    except (URLError, TimeoutError):
        raise ProviderError("Network request failed") from None
    except (UnicodeError, ValueError):
        raise ProviderError("Invalid JSON response") from None


def github_file(repo, revision, path):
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


def load_gm_skill(skill: str, arc: str | None = None) -> dict:
    """Read a pinned GitHub skill. For the surface skill supply arik-north or shivan-waterdeep."""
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


def notion_query(body):
    token = os.getenv("GM_TOOLS_NOTION_TOKEN")
    if not token:
        raise ProviderError("GM_TOOLS_NOTION_TOKEN is required")
    return request_json(
        f"https://api.notion.com/v1/data_sources/{CHANGE_LOG}/query",
        {
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2025-09-03",
            "Content-Type": "application/json",
        },
        body,
    )


def lookup_canon(
    term: str = "", campaign_arc: str | None = None, page_size: int = 10,
    cursor: str | None = None,
) -> dict:
    """Search titles and summaries in the live Notion Canon Change Log, optionally by campaign arc."""
    filters = []
    if term.strip():
        filters.append({"or": [
            {"property": "Change", "title": {"contains": term.strip()}},
            {"property": "Summary", "rich_text": {"contains": term.strip()}},
        ]})
    if campaign_arc:
        filters.append({"property": "Campaign Arc", "multi_select": {"contains": campaign_arc}})
    result = {
        "source": CHANGE_LOG_URL, "term": term.strip(), "campaign_arc": campaign_arc,
        "authority": "Canon Change Log evidence; follow linked pages and supersession records for a ruling.",
    }
    if not filters:
        return result | {"status": "invalid_request", "error": "Supply a term or campaign arc"}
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
        return result | {"status": "unavailable", "error": str(exc)}
    except (AttributeError, KeyError, TypeError, ValueError):
        return result | {"status": "unavailable", "error": "Unexpected Notion query response"}
    return result | {
        "status": "matches" if records else ("empty_page" if has_more else "no_matches"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "records": records, "has_more": has_more, "next_cursor": next_cursor,
    }


def serve():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        raise SystemExit("Install the Python mcp package to serve these tools.") from None
    server = FastMCP("new-path-gm-tools")
    server.add_tool(load_gm_skill)
    server.add_tool(lookup_canon)
    server.run(transport="stdio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    skills = commands.add_parser("load-gm-skill")
    skills.add_argument("skill", choices=SKILLS)
    skills.add_argument("--arc", choices=SURFACE_ARCS)
    canon = commands.add_parser("lookup-canon")
    canon.add_argument("term", nargs="?", default="")
    canon.add_argument("--campaign-arc")
    canon.add_argument("--page-size", type=int, default=10)
    canon.add_argument("--cursor")
    commands.add_parser("serve")
    args = parser.parse_args()
    if args.command == "serve":
        serve()
        return 0
    if args.command == "load-gm-skill":
        result = load_gm_skill(args.skill, args.arc)
    else:
        result = lookup_canon(args.term, args.campaign_arc, args.page_size, args.cursor)
    print(json.dumps(result, indent=2))
    return 1 if result.get("complete") is False or "error" in result else 0


if __name__ == "__main__":
    raise SystemExit(main())
