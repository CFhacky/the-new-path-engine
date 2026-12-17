"""Preview and record approved campaign consequences with durable retry receipts."""

import hashlib
import json
import math
import os
import re
import sqlite3
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path

from .gm_evidence import CHANGE_LOG, notion_id
from .gm_notion import page_id, properties, query_rows

SECTIONS = {"XP", "RESOURCE", "TRIGGER", "STATE", "KNOWLEDGE", "FACTION", "INFRASTRUCTURE"}
ARCS = {"Arik", "Shi'van", "Jörmun", "Xarann", "Cross-arc", "System"}
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}")
WRITABLE_TYPES = {"number", "checkbox", "select", "multi_select", "rich_text", "url"}
EVENT_FIELDS = {"event_id", "universe", "arc", "lane", "session", "in_world_date", "source", "summary", "effects", "played"}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def text_property(value):
    return [] if not value else [{"type": "text", "text": {"content": value}}]


def normalize_event(event):
    """Validate an explicit, already played event and its absolute field replacements."""
    if set(event) != EVENT_FIELDS:
        raise ValueError(f"Event fields must be {', '.join(sorted(EVENT_FIELDS))}")
    event = dict(event)
    if event["played"] is not True:
        raise ValueError("Only confirmed played events may be recorded")
    for field in EVENT_FIELDS - {"effects", "played"}:
        value = event[field]
        if not isinstance(value, str) or not value.strip() or len(value) > (1800 if field == "summary" else 250):
            raise ValueError(f"Missing or overlong event field {field}")
        event[field] = value.strip()
    if not KEY.fullmatch(event["event_id"]) or event["arc"] not in ARCS:
        raise ValueError("An event needs a stable ID and a recognized Canon Change Log arc")
    if not notion_id(event["source"]):
        raise ValueError("Supply the Notion source for the played event")
    effects = event["effects"]
    if not isinstance(effects, list) or not 1 <= len(effects) <= 20:
        raise ValueError("Supply 1–20 consequences")
    seen_ids, seen_targets = set(), set()
    cleaned = []
    for effect in effects:
        if not isinstance(effect, dict) or set(effect) not in (
            {"effect_id", "kind", "description"},
            {"effect_id", "kind", "description", "page_id", "property", "before", "after"},
        ):
            raise ValueError("Effect needs effect_id, kind, description, and all four fields for a Notion change")
        key = effect["effect_id"]
        if not isinstance(key, str) or not KEY.fullmatch(key) or key in seen_ids:
            raise ValueError("Supply distinct stable effect IDs")
        if effect["kind"] not in SECTIONS:
            raise ValueError(f"Unrecognized effect kind {effect['kind']}")
        if not isinstance(effect["description"], str) or not effect["description"].strip() or len(effect["description"]) > 1800:
            raise ValueError("Each effect needs a description of up to 1800 characters")
        if effect["kind"] in {"XP", "RESOURCE", "TRIGGER"} and "page_id" not in effect:
            raise ValueError(f"{effect['kind']} needs an exact Notion property change")
        effect = dict(effect)
        if "page_id" in effect:
            effect["page_id"] = page_id(effect["page_id"])
            field = effect["property"]
            if not isinstance(field, str) or not field.strip() or len(field) > 200:
                raise ValueError("Invalid Notion property")
            target = effect["page_id"], field
            if target in seen_targets or canonical(effect["before"]) == canonical(effect["after"]):
                raise ValueError("Supply one changing replacement per Notion property")
            seen_targets.add(target)
        seen_ids.add(key)
        cleaned.append(effect)
    event["effects"] = cleaned
    return event


def encoded_field(kind, value):
    if kind not in WRITABLE_TYPES:
        raise ValueError(f"Unsupported property type {kind}")
    if kind == "number" and (value is None or (
        type(value) in {int, float} and math.isfinite(value) and abs(value) <= 2**53
    )):
        return {kind: value}
    if kind == "checkbox" and type(value) is bool:
        return {kind: value}
    if kind == "select" and (value is None or isinstance(value, str) and 0 < len(value) <= 100):
        return {kind: None if value is None else {"name": value}}
    if kind == "multi_select" and isinstance(value, list) and len(value) <= 100 and all(
        isinstance(item, str) and 0 < len(item) <= 100 for item in value
    ) and len(set(value)) == len(value):
        return {kind: [{"name": item} for item in value]}
    if kind == "rich_text" and isinstance(value, str) and len(value) <= 1800:
        return {kind: text_property(value)}
    if kind == "url" and (value is None or isinstance(value, str) and value.startswith("https://") and len(value) <= 1800):
        return {kind: value}
    raise ValueError(f"Invalid value for {kind}")


def field_matches(actual, expected, kind):
    if kind == "multi_select":
        return isinstance(expected, list) and set(actual) == set(expected)
    if kind == "number":
        return actual == expected
    return canonical(actual) == canonical(expected)


def simple_rich_text(parts):
    return all(
        part["type"] == "text" and not part.get("href") and
        not any(value for key, value in part.get("annotations", {}).items() if key != "color") and
        part.get("annotations", {}).get("color", "default") == "default"
        for part in parts
    )


def allowed_pages():
    return {page_id(value.strip()) for value in os.getenv("GM_TOOLS_WRITABLE_PAGES", "").split(",") if value.strip()}


def target_plan(call, event):
    allowlist = allowed_pages()
    pages, steps = {}, []
    for effect in event["effects"]:
        if "page_id" not in effect:
            continue
        identifier = effect["page_id"]
        if identifier not in allowlist:
            raise ValueError(f"Target page {identifier} is outside GM_TOOLS_WRITABLE_PAGES")
        if identifier not in pages:
            pages[identifier] = call(f"/pages/{identifier}")
        page = pages[identifier]
        if page.get("archived") or page.get("in_trash"):
            raise ValueError(f"Target page {identifier} is archived")
        field, kind = effect["property"], page["properties"][effect["property"]]["type"]
        current = properties(page)[field]
        encoded_field(kind, effect["before"])
        value = encoded_field(kind, effect["after"])
        if kind == "rich_text" and not simple_rich_text(page["properties"][field]["rich_text"]):
            raise ValueError(f"{field} is formatted or linked. Preserve it through a manual ruling.")
        if not field_matches(current, effect["before"], kind):
            raise ValueError(f"Conflict on {field} at {page['url']}: current value differs from the preview")
        steps.append(effect | {"kind_on_page": kind, "url": page["url"], "payload": {field: value}})
    return steps


def write_receipt(db, event_id, status, **extra):
    entries = db.execute(
        "SELECT effect_id, state FROM steps WHERE event_id = ? ORDER BY rowid", (event_id,)
    ).fetchall()
    return {"status": status, "event_id": event_id,
            "writes": [{"effect_id": key, "state": state} for key, state in entries]} | extra


def existing_log(call, event_id, digest):
    title = f"GM event · {event_id}"
    rows, complete = query_rows(call, CHANGE_LOG, {"filter": {"property": "Change", "title": {"equals": title}}}, 2)
    if not complete or len(rows) > 1:
        raise ValueError("More than one Notion receipt matches this event ID")
    if not rows:
        return None
    row = rows[0]
    if not str(properties(row).get("Summary") or "").startswith(f"GM receipt {digest}\n"):
        raise ValueError("The Notion event ID already belongs to a different payload")
    return row["url"]


def event_body(event, digest):
    summary = f"GM receipt {digest}\n{event['summary']}"
    details = {
        "Universe": event["universe"], "Lane": event["lane"], "Session": event["session"],
        "In-world Date": event["in_world_date"], "Played source": event["source"],
    }
    children = [
        {"type": "paragraph", "paragraph": {"rich_text": text_property(f"{key}: {value}")}}
        for key, value in details.items()
    ]
    for effect in event["effects"]:
        prefix = f"{effect['kind']} [{effect['effect_id']}] "
        pieces = [prefix + effect["description"]]
        if "page_id" in effect:
            pieces.append(f"https://app.notion.com/p/{effect['page_id'].replace('-', '')} · {effect['property']}")
            pieces.extend([f"Before: {canonical(effect['before'])}", f"After: {canonical(effect['after'])}"])
        rich = [element for piece in pieces for start in range(0, len(piece), 1800)
                for element in text_property(piece[start:start + 1800] + ("\n" if start + 1800 >= len(piece) else ""))]
        children.append({"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": rich}})
    return {
        "parent": {"type": "data_source_id", "data_source_id": CHANGE_LOG},
        "properties": {
            "Change": {"title": text_property(f"GM event · {event['event_id']}")},
            "Summary": {"rich_text": text_property(summary)},
            "Campaign Arc": {"multi_select": [{"name": event["arc"]}]},
            "Category": {"select": {"name": "Status Update"}},
            "Change Date": {"date": {"start": datetime.now(timezone.utc).isoformat()}},
            "In-world Date": {"rich_text": text_property(event["in_world_date"])},
            "Session": {"rich_text": text_property(event["session"])},
            "Page URL": {"url": f"https://app.notion.com/p/{notion_id(event['source']).replace('-', '')}"},
        },
        "children": children,
    }


def init_journal(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL, url TEXT, plan TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS steps (
            effect_id TEXT PRIMARY KEY, event_id TEXT NOT NULL, state TEXT NOT NULL
        );
    """)


def resume_event(db, call, event, digest, steps, state):
    from .gm_tools import ProviderError

    event_id = event["event_id"]
    if {step["page_id"] for step in steps} - allowed_pages():
        raise ValueError("A target page is no longer in GM_TOOLS_WRITABLE_PAGES")
    for step in steps:
        effect_id, field, kind = step["effect_id"], step["property"], step["kind_on_page"]
        step_state = db.execute("SELECT state FROM steps WHERE effect_id = ?", (effect_id,)).fetchone()[0]
        if step_state == "applied":
            continue
        path = f"/pages/{step['page_id']}"
        page = call(path)
        current = properties(page)[field]
        if page["properties"][field]["type"] != kind or page.get("archived") or page.get("in_trash"):
            raise ValueError(f"Target changed schema or was archived: {step['url']} · {field}")
        if kind == "rich_text" and not simple_rich_text(page["properties"][field]["rich_text"]):
            raise ValueError(f"Formatted or linked content now exists at {step['url']} · {field}")
        if step_state == "pending":
            if not field_matches(current, step["after"], kind):
                return write_receipt(db, event_id, "needs_reconciliation", blocked_effect=effect_id,
                                     error="The prior write outcome is uncertain; the requested value is not visible")
        else:
            if not field_matches(current, step["before"], kind):
                raise ValueError(f"Unexpected current value at {step['url']} · {field}")
            with db:
                db.execute("UPDATE steps SET state = 'pending' WHERE effect_id = ?", (effect_id,))
            try:
                saved = call(path, {"properties": step["payload"]}, method="PATCH")
            except ProviderError as exc:
                if exc.status in {400, 401, 403, 404, 429}:
                    with db:
                        db.execute("UPDATE steps SET state = 'planned' WHERE effect_id = ?", (effect_id,))
                raise
            if not field_matches(properties(saved)[field], step["after"], kind):
                return write_receipt(db, event_id, "needs_reconciliation", blocked_effect=effect_id,
                                     error="Notion returned a different value for the write")
        with db:
            db.execute("UPDATE steps SET state = 'applied' WHERE effect_id = ?", (effect_id,))

    url = existing_log(call, event_id, digest)
    if not url and state == "posting":
        return write_receipt(db, event_id, "needs_reconciliation",
                             error="A prior receipt submission is unresolved; the tool will only recheck")
    if not url:
        with db:
            db.execute("UPDATE events SET state = 'posting' WHERE id = ?", (event_id,))
        try:
            saved = call("/pages", event_body(event, digest))
        except ProviderError as exc:
            if exc.status in {400, 401, 403, 404, 429}:
                with db:
                    db.execute("UPDATE events SET state = 'working' WHERE id = ?", (event_id,))
            raise
        url = saved["url"]
        summary = str(properties(saved).get("Summary") or "")
        marker = f"GM receipt {digest}"
        if not summary.startswith(marker + "\n"):
            # A connector's page view may render a physical newline as HTML.
            # Confirm the exact plain-text marker on the same row independently.
            # A literal <br> must never count as proof of a committed event.
            rendered = summary.startswith(tuple(marker + br for br in ("<br>", "<br/>", "<br />")))
            saved_id = notion_id(url)
            verified = existing_log(call, event_id, digest) if rendered and saved_id else None
            if not verified or notion_id(verified) != saved_id:
                return write_receipt(db, event_id, "needs_reconciliation", error="Unexpected Notion receipt")
            url = verified
    with db:
        db.execute("UPDATE events SET state = 'recorded', url = ? WHERE id = ?", (url, event_id))
        db.execute("UPDATE steps SET state = 'journaled' WHERE event_id = ? AND state = 'ledger_only'", (event_id,))
    return write_receipt(db, event_id, "recorded", url=url)


def record_campaign_change(call, event, confirm=None):
    from .gm_tools import ProviderError

    try:
        event = normalize_event(event)
        digest = hashlib.sha256(canonical(event).encode()).hexdigest()
        event_id = event["event_id"]
        if confirm is None:
            prior = existing_log(call, event_id, digest)
            if prior:
                return {"status": "already_recorded", "event_id": event_id, "url": prior}
            source = call(f"/pages/{notion_id(event['source'])}")
            steps = target_plan(call, event)
            return {"status": "preview", "confirmation": digest, "source": source["url"],
                    "event": event, "writes": steps, "log": CHANGE_LOG}
        if confirm != digest:
            raise ValueError("Confirmation must match the preview of this exact event")
        journal = os.getenv("GM_TOOLS_EVENT_JOURNAL")
        if not journal or not Path(journal).is_absolute():
            raise ValueError("GM_TOOLS_EVENT_JOURNAL must point to an absolute shared local writer journal path")
        writer = Path(journal).with_suffix(Path(journal).suffix + ".writer")
        with closing(sqlite3.connect(writer, timeout=1)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            with closing(sqlite3.connect(journal, timeout=1)) as db:
                init_journal(db)
                existing = db.execute(
                    "SELECT digest, state, url, plan FROM events WHERE id = ?", (event_id,)
                ).fetchone()
                if existing:
                    previous, state, url, plan = existing
                    if previous != digest:
                        raise ValueError("This event ID already holds a different plan")
                    if state == "recorded":
                        return write_receipt(db, event_id, "already_recorded", url=url)
                    steps = json.loads(plan)
                else:
                    url = existing_log(call, event_id, digest)
                    if url:
                        return {"status": "already_recorded", "event_id": event_id, "url": url}
                    active = db.execute("SELECT id FROM events WHERE state <> 'recorded' LIMIT 1").fetchone()
                    if active:
                        return {"status": "writer_waiting", "event_id": event_id, "resume_event_id": active[0]}
                    call(f"/pages/{notion_id(event['source'])}")
                    steps, state = target_plan(call, event), "working"
                    event_body(event, digest)
                    with db:
                        db.execute("INSERT INTO events VALUES (?, ?, ?, NULL, ?)",
                                   (event_id, digest, state, canonical(steps)))
                        db.executemany("INSERT INTO steps VALUES (?, ?, ?)", [
                            (effect["effect_id"], event_id, "planned" if "page_id" in effect else "ledger_only")
                            for effect in event["effects"]
                        ])
                try:
                    return resume_event(db, call, event, digest, steps, state)
                except (ProviderError, ValueError, KeyError, TypeError) as exc:
                    return write_receipt(db, event_id, "incomplete", error=str(exc))
    except (ProviderError, ValueError, KeyError, TypeError, OverflowError, sqlite3.Error) as exc:
        return {"status": "blocked", "error": str(exc)}
