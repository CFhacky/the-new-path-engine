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


def page_text(call, identifier, limit=600):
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
            else:
                text = plain(parts)
            if kind.startswith("heading_"):
                heading = text
            if text:
                blocks.append({
                    "heading": heading, "text": text, "url": f"{page['url'].split('?')[0]}#{identifier.replace('-', '')}",
                    "links": [part["href"] for part in parts if part.get("href")],
                })
            if block["has_children"] and kind not in {"child_page", "child_database"}:
                children.append((identifier, None, heading))
        if response["has_more"]:
            next_cursor = response["next_cursor"]
            if not next_cursor or next_cursor == cursor:
                raise ValueError("Notion returned an invalid block cursor")
            pending.append((parent, next_cursor, heading))
        pending.extend(reversed(children))
    return page, properties(page), blocks, not pending
