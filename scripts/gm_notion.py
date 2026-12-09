"""Shared Notion API read operations used by the GM tools."""

from urllib.parse import urlencode
from uuid import UUID


def page_id(value):
    """Normalize a bare Notion UUID."""
    return str(UUID(value))


def plain(parts):
    return "".join(part.get("plain_text", part.get("text", {}).get("content", "")) for part in parts)


def properties(page):
    from .gm_tools import property_value

    return {key: property_value(value) for key, value in page["properties"].items()}


def query_rows(call, source, body, limit=300):
    """Return all rows up to a bound, with a completeness flag."""
    rows, cursor = [], None
    while len(rows) < limit:
        payload = body | {"page_size": min(100, limit - len(rows))}
        if cursor:
            payload["start_cursor"] = cursor
        result = call(f"/data_sources/{source}/query", payload)
        rows.extend(result["results"])
        if not result["has_more"]:
            return rows, True
        next_cursor = result["next_cursor"]
        if not next_cursor or next_cursor == cursor:
            raise ValueError("Notion returned an invalid continuation cursor")
        cursor = next_cursor
    return rows, False


def page_text(call, identifier, limit=600, *, include_structural_links=False):
    """Read nested authored blocks, retaining linkable block IDs."""
    page = call(f"/pages/{identifier}")
    blocks, pending, visited = [], [(identifier, None, None)], 0
    while pending and visited < limit:
        parent, cursor, heading = pending.pop()
        query = {"page_size": min(100, limit - visited)}
        if cursor:
            query["start_cursor"] = cursor
        response = call(f"/blocks/{parent}/children?{urlencode(query)}")
        visited += len(response["results"])
        children = []
        for block in response["results"]:
            kind, identifier = block["type"], block["id"]
            data = block[kind]
            parts = data.get("rich_text", data.get("caption", []))
            if kind == "table_row":
                text = " | ".join(plain(cell) for cell in data["cells"])
                if include_structural_links:
                    parts = [entry for cell in data["cells"] for entry in cell]
            else:
                text = plain(parts)
            links = [part["href"] for part in parts if part.get("href")]
            if include_structural_links:
                labeled = []
                for part in parts:
                    url = part.get("href") or (part.get("text", {}).get("link") or {}).get("url")
                    if not url and part.get("mention", {}).get("type") == "page":
                        url = f"https://app.notion.com/p/{part['mention']['page']['id'].replace('-', '')}"
                    if url:
                        labeled.append({"url": url, "label": plain([part]), "kind": "reference"})
                if kind == "child_page":
                    labeled.append({"url": f"https://app.notion.com/p/{identifier.replace('-', '')}",
                                    "label": data.get("title", ""), "kind": "child_page"})
                if kind == "link_to_page" and data.get("type") == "page_id":
                    labeled.append({"url": f"https://app.notion.com/p/{data['page_id'].replace('-', '')}",
                                    "label": "", "kind": "reference"})
                links = [link["url"] for link in labeled]
            if kind.startswith("heading_"):
                heading = text
            if text or (include_structural_links and links):
                passage = {
                    "heading": heading, "text": text, "url": f"{page['url'].split('?')[0]}#{identifier.replace('-', '')}",
                    "links": links,
                }
                if include_structural_links:
                    passage["link_labels"] = labeled
                    passage["block_type"] = kind
                    if kind == "code":
                        passage["language"] = data.get("language", "")
                blocks.append(passage)
            if block["has_children"] and kind not in {"child_page", "child_database"}:
                children.append((identifier, None, heading))
        if response["has_more"]:
            next_cursor = response["next_cursor"]
            if not next_cursor or next_cursor == cursor:
                raise ValueError("Notion returned an invalid block cursor")
            pending.append((parent, next_cursor, heading))
        pending.extend(reversed(children))
    return page, properties(page), blocks, not pending
