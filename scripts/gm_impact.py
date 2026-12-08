"""Search a bounded campaign corpus for wording and downstream dependencies."""

import json
import os
import re
from pathlib import Path

from .gm_evidence import notion_id
from .gm_notion import page_text


EXTENSIONS = {".md", ".txt", ".json", ".yaml", ".yml", ".py", ".rs", ".toml"}
SKIP = {"node_modules", "__pycache__", "target", "build", "dist", "vendor"}
STEPPED = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]|\[[^\]]*\]\(([^)\s]+)\)")


def corpus(coverage):
    configured = os.getenv("GM_TOOLS_REVIEW_ROOTS")
    roots = configured.split(os.pathsep) if configured else [str(Path(__file__).resolve().parents[1])]
    scanned_bytes = 0
    for root_name in dict.fromkeys(roots):
        root = Path(root_name).resolve()
        if not root.is_dir():
            coverage["skipped"].append(str(root))
            continue
        for parent, dirs, files in os.walk(root, onerror=lambda e: coverage["skipped"].append(str(e.filename))):
            dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".")
                             and not (Path(parent)/d).is_symlink()
                             and not getattr(Path(parent)/d, "is_junction", lambda: False)())
            for name in sorted(files):
                path = Path(parent, name)
                if name.startswith(".") or path.is_symlink() or path.suffix.lower() not in EXTENSIONS:
                    continue
                if coverage["files"] >= 5000 or scanned_bytes >= 64 * 1024**2:
                    coverage["truncated"] = True
                    return
                try:
                    resolved = path.resolve()
                    if not resolved.is_relative_to(root) or path.stat().st_size > 2 * 1024**2:
                        coverage["skipped"].append(str(path))
                        continue
                    data = path.read_bytes()
                    scanned_bytes += len(data)
                    lines = data.decode("utf-8-sig").splitlines()
                except (OSError, UnicodeError):
                    coverage["skipped"].append(str(path))
                    continue
                coverage["files"] += 1
                yield str(path), path.stem, lines


def ruling_impact_report(ruling: str, source: str, terms: list[str], retired_wording: list[str] | None = None,
                         dependencies: list[str] | None = None, notion_pages: list[str] | None = None) -> dict:
    """Find retired text, related passages and links in configured roots and selected Notion pages."""
    from .gm_tools import ProviderError, notion_call

    if not ruling.strip() or not source.strip() or not terms or not all(word.strip() for word in terms):
        raise ValueError("Supply the new ruling, its source and distinctive search terms")
    needles = [word.casefold() for word in terms]
    old = [word.casefold() for word in retired_wording or [] if word.strip()]
    names = {name.casefold() for name in (dependencies or [])}
    names.add(source.casefold())
    coverage = {"files": 0, "notion_pages": 0, "skipped": [], "truncated": False}
    matches, backlinks, stems = [], [], {}
    matched_paths = set()

    def scan(file, line, body, target):
        folded = body.casefold()
        retired = next((word for word in old if word in folded), None)
        if retired or all(word in folded for word in needles):
            matched_paths.add(file)
            if len(matches) < 300:
                matches.append({"source": file, "location": target, "line": line, "excerpt": body.strip()[:900],
                                "kind": "retired_wording" if retired else "related_passage",
                                "matched_old_text": retired})
            else:
                coverage["truncated"] = True
        for match in STEPPED.finditer(body):
            if len(backlinks) >= 100000:
                coverage["truncated"] = True
                break
            backlinks.append((file, target, line, (match[1] or match[2]).split("#")[0]))

    for file, stem, lines in corpus(coverage):
        stems[file] = stem
        for number, line in enumerate(lines, 1):
            scan(file, number, line, f"{file}:{number}")
    for page in dict.fromkeys(notion_pages or []):
        identifier = notion_id(page)
        if not identifier:
            raise ValueError(f"Invalid Notion source {page}")
        try:
            record, fields, blocks, complete = page_text(notion_call, identifier)
            coverage["notion_pages"] += 1
            if not complete:
                coverage["truncated"] = True
            scan(record["url"], None, json.dumps(fields, ensure_ascii=False), record["url"])
            for block in blocks:
                scan(record["url"], None, block["text"], block["url"])
                backlinks.extend((record["url"], block["url"], None, link) for link in block["links"])
        except (ProviderError, ValueError, KeyError, TypeError) as exc:
            coverage["skipped"].append(f"{page}: {exc}")

    # Traverse reverse links. A link identifies a review candidate, never a proven contradiction.
    frontier = names | {path.casefold() for path in matched_paths}
    frontier.update(stems[path].casefold() for path in matched_paths if path in stems)
    seen = set(matched_paths)
    indirect = []
    while frontier:
        next_frontier = set()
        for file, target, line, linked in backlinks:
            if file in seen or not linked:
                continue
            aliases = {linked.casefold(), Path(linked).stem.casefold()}
            if aliases.isdisjoint(frontier):
                continue
            indirect.append({"source": file, "location": target, "line": line, "links_to": linked})
            seen.add(file)
            next_frontier.add(file.casefold())
            if file in stems:
                next_frontier.add(stems[file].casefold())
        frontier = next_frontier
    return {"ruling": ruling, "governing_source": source, "direct": matches, "dependent_records": indirect,
            "coverage": coverage, "complete": not coverage["skipped"] and not coverage["truncated"],
            "action": "Review each cited use in context before revising it"}
