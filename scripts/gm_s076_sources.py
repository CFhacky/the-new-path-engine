"""Read the authorized live Notion sources for the Arik recovery check."""

from concurrent.futures import ThreadPoolExecutor
import html
import json
import re
from time import sleep

from .deferred_dice import DD_SOURCE
from .gm_catalog import _markdown_link_labels, norm
from .gm_evidence import CLOCKS, TRIGGERS, TRIGGER_URL, notion_id
from .gm_notion import page_id, page_text, plain, properties, query_rows
from .gm_ordinary_writer import page_md
from .gm_table_evidence import evidence_digest
from .gm_workflow_sources import PAGES, _DATE, _FREEZE, _PHASE_ZERO, _label, _page_key, notion


LANE = "Arik–Hell"
CHECKPOINT = "S076"
_TRIGGER_FIELDS = (
    "Trigger", "Status", "Arc", "Clock", "Check At", "Earliest", "Fires When",
    "Roll", "Backstop", "Backstop Date", "Fired in lanes", "Fired log", "Then",
    "Gated By", "Unlocks", "Kind", "Source",
)
_DEFERRED_FIELDS = ("Subject", "Status", "Trigger Condition", "Roll Type", "Result", "Session Resolved",
                    "Related Event", "Related NPC")
_GET_PATH = re.compile(
    r"/(?:(?:pages|databases|data_sources)/[a-f0-9-]+|blocks/[a-f0-9-]+/children\?[^#\s]+)\Z",
    re.I,
)
_QUERY_PATH = re.compile(r"/data_sources/[a-f0-9-]+/query\Z", re.I)


class SourceError(ValueError):
    """Incomplete, changed, or unauthorized live campaign scope."""

    def __init__(self, message, *, repair=None):
        super().__init__(message)
        self.repair = repair


def _read_only(call):
    def read(path, body=None):
        if ((body is None and not _GET_PATH.fullmatch(path)) or
                (body is not None and not _QUERY_PATH.fullmatch(path))):
            raise SourceError("The recovery route only reads Notion pages and queries data sources.")
        for delay in (0.0, 0.5, 1.0):
            if delay:
                sleep(delay)
            try:
                return call(path) if body is None else call(path, body)
            except (RuntimeError, OSError) as exc:
                if getattr(exc, "status", None) != 429 or delay == 1.0:
                    raise
    return read


def _title(page, fields):
    for key, prop in page.get("properties", {}).items():
        if prop.get("type") == "title" and isinstance(fields.get(key), str):
            return fields[key]
    value = page.get("title", "")
    return plain(value) if isinstance(value, list) else str(value)


def _page(call, url):
    identifier = _page_key(url)
    if not identifier:
        raise SourceError("The governing source must be a Notion page.")
    page, fields, blocks, complete = page_text(call, page_id(identifier), include_structural_links=True)
    if (_page_key(page.get("url")) != identifier or not complete or not blocks
            or page.get("archived") or page.get("in_trash")):
        raise SourceError("Notion did not return the exact complete governing page.")
    if page.get("id") and page_id(page["id"]) != page_id(identifier):
        raise SourceError("Notion returned a different page ID.")
    source_lines = []
    for block in blocks:
        text, kind = block["text"], block.get("block_type", "")
        if kind.startswith("heading_"):
            source_lines.append("#" * int(kind[-1]) + " " + text)
        elif kind == "code":
            source_lines.append(f"```{block.get('language', '')}\n{text}\n```")
        else:
            source_lines.append(text)
    return {"url": notion(identifier), "title": _title(page, fields), "blocks": blocks,
            "text": "\n".join(block["text"] for block in blocks if block["text"]),
            "source_text": "\n".join(source_lines),
            "last_edited_time": page.get("last_edited_time")}


def _links(page, accepts):
    return {
        notion(identifier): item
        for block in page["blocks"]
        for item in block["link_labels"]
        if (identifier := _page_key(item.get("url"))) and accepts(block, item)
    }


def _needs_link(page, url, description, *, locator):
    if not _links(page, lambda _block, item: _page_key(item.get("url")) == _page_key(url)):
        raise SourceError(f"The current source does not link the {description}.", repair={
            "action": "replace_page_with_original_fetch",
            "source_url": page["url"], "source_title": page["title"],
            "source_role": next((role for role, ref in PAGES.items()
                                 if _page_key(ref) == _page_key(page["url"])), "governing_page"),
            "locator": locator, "required_link_target": url, "required_link_label": description,
            "readback_path": ["pages", page["url"]],
            "instruction": "Fetch this source page with the project's authorized Notion connector and replace only "
                           "its readback entry with the complete original fetch result. Preserve the original "
                           "paragraph and link markup; do not manufacture the missing link.",
        })


def _one_link(page, accepts, description):
    matches = _links(page, accepts)
    if len(matches) != 1:
        raise SourceError(f"The current source does not identify one {description}.")
    return next(iter(matches))


def _recovery_scope(lane, card):
    if not any(re.search(r"\bS076\b", block["text"], re.I)
               and "hell day" in norm(block["text"]) and "skyreach" in norm(block["text"])
               for block in lane["blocks"]):
        raise SourceError("The current lane does not establish the S076 Hell clock.")
    freeze = next((block for block in card["blocks"] if _FREEZE.search(block["text"])), None)
    if not freeze or not re.search(r"\b(?:unplayed|has not landed)\b", freeze["text"], re.I):
        raise SourceError("The current card does not establish the unplayed recovery boundary.")
    if not (_PHASE_ZERO.search(card["text"]) and _DATE.search(card["text"])):
        raise SourceError("The current card does not establish both recovery prohibitions.")
    refs = _links(card, lambda block, _item: _label(block["text"]).startswith("snapshot authority "))
    # Use the source order. A later timestamp or filename does not supersede the boot.
    if not 2 <= len(refs) <= 6:
        raise SourceError("The recovery card does not identify a bounded set of source authorities.")
    return {
        "status": "source_read", "source": card["url"], "boundary": freeze["text"],
        "prohibitions": ["phase_0_rerun", "date_advance"],
    }, refs


def _db_source(call, url, title):
    identifier = _page_key(url)
    doc = call(f"/databases/{page_id(identifier)}")
    if page_id(doc["id"]) != page_id(identifier):
        raise SourceError("Notion returned a different database ID.")
    sources = doc["data_sources"]
    matches = [source for source in sources if norm(source.get("name", "")) == norm(title)]
    if len(sources) == 1 and not matches:
        matches = sources if norm(_title(doc, {})) == norm(title) else []
    if len(matches) != 1:
        raise SourceError(f"The live database does not identify one {title} data source.")
    return page_id(matches[0]["id"])


def _source_ref(value):
    if isinstance(value, str):
        if (url := re.search(r"https://[^\s<>\])]+", value)):
            return notion_id(url[0])
        return notion_id(value)
    return None


def _row_reference(raw):
    identifier = page_id(raw["id"])
    if _page_key(raw.get("url")) != identifier.replace("-", ""):
        raise SourceError("A Notion row did not return its own canonical page URL.")
    return identifier, notion(identifier.replace("-", ""))


def _trigger_row(raw):
    fields = properties(raw)
    identifier, url = _row_reference(raw)
    unique = fields.get("ID", fields.get("userDefined:ID"))
    if unique is None:
        ids = [prop["unique_id"] for prop in raw["properties"].values() if prop["type"] == "unique_id"]
        if len(ids) == 1:
            unique = ids[0]
    if isinstance(unique, dict):
        unique = f"{unique['prefix'] or ''}-{unique['number']}".strip("-")
    if isinstance(unique, int):
        unique = f"TR-{unique}"
    if not isinstance(unique, str) or not re.fullmatch(r"TR-\d+", unique):
        raise SourceError("The Trigger Register row did not expose its unique ID.")
    arcs, clock = set(fields.get("Arc") or []), fields.get("Clock")
    may_fire = (LANE in arcs or arcs == {"Cross-arc"}) and clock in {CLOCKS[LANE], "Session count"}
    refs = {_source_ref(fields.get("Source"))}
    prop = raw["properties"].get("Source", {})
    if prop.get("type") in {"title", "rich_text"}:
        refs.update(_source_ref(part.get("href")) for part in prop[prop["type"]])
    return {field: fields.get(field) for field in _TRIGGER_FIELDS} | {
        "id": unique, "page_id": identifier, "url": url, "last_edited_time": raw.get("last_edited_time"),
        "scope": "lane_candidate" if may_fire else "read_only", "source_page_ids": sorted(refs - {None}),
    }


def _read_triggers(call, url):
    data_source = _db_source(call, url, "Trigger Register")
    rows, complete = query_rows(call, data_source, {"filter": {"and": [
        {"or": [{"property": "Arc", "multi_select": {"contains": arc}}
                for arc in (LANE, "Arik", "Cross-arc")]},
        {"property": "Status", "select": {"does_not_equal": "Retired"}},
    ]}}, limit=600)
    if not complete:
        raise SourceError("Notion returned a partial Trigger Register selection.")
    actual_rows = [_trigger_row(raw) for raw in rows]
    if any(not (set(row["Arc"] or []) & {LANE, "Arik", "Cross-arc"}) for row in actual_rows):
        raise SourceError("The Trigger Register returned a row outside the requested lane scope.")
    if len({row["id"] for row in actual_rows}) != len(actual_rows):
        raise SourceError("The Trigger Register returned a duplicate row ID.")
    return actual_rows, rows, data_source


def _read_deferred(call):
    # This existing canonical data source has no machine-readable lane field.
    # Keep the complete page set internal and expose only named or directly linked Arik rows.
    source = call(f"/data_sources/{page_id(DD_SOURCE)}")
    if page_id(source["id"]) != page_id(DD_SOURCE) or norm(_title(source, {})) != "deferred dice":
        raise SourceError("Notion did not confirm the canonical Deferred Dice data source.")
    db_url = notion(page_id(source["parent"]["database_id"]).replace("-", ""))
    rows, complete = query_rows(call, DD_SOURCE, {}, limit=450)
    if not complete:
        raise SourceError("Notion returned a partial Deferred Dice selection.")
    return rows, db_url


def _deferred_rows(raw_rows, triggers):
    linked = {identifier for trigger in triggers if trigger["scope"] == "lane_candidate"
              for identifier in trigger["source_page_ids"]}
    selected = []
    for raw in raw_rows:
        fields = properties(raw)
        identifier, url = _row_reference(raw)
        if identifier in linked or re.match(r"^arik\b", str(fields.get("Subject", "")), re.I):
            selected.append({field: fields.get(field) for field in _DEFERRED_FIELDS} | {
                "id": identifier, "url": url, "last_edited_time": raw.get("last_edited_time"),
            })
    return selected


def _receipt(role, url, content):
    return {"role": role, "url": url, "method": content.get("method", "Notion API") if isinstance(content, dict)
            else "Notion API",
            "sha256": evidence_digest(content), "complete": True}


def _empty():
    return {"complete": False, "reads": [], "errors": [], "pages": {}, "freeze": None,
            "trigger_rows": [], "trigger_api_rows": [], "deferred_rows": [],
            "triggers_complete": False, "deferred_complete": False, "writes": 0, "advances_time": False}


def read_s076_sources(call, *, profile=None):
    """Resolve the live S076 recovery chain and collect current scoped records, read only."""
    call = _read_only(call)
    out = _empty()
    if profile not in (None, {}):
        raise SourceError("The Arik S076 route uses the existing campaign authorities.")

    def remember(role, url, content):
        out["reads"].append(_receipt(role, url, content))

    def put_page(role, page):
        out["pages"][role] = page
        remember(role, page["url"], page)
        if role.startswith("snapshot_authority_"):
            title = norm(page["title"])
            if "post s076 recovery boot" in title:
                out["pages"]["recovery_boot"] = page
            if "session s076" in title and "recovered canon close" in title:
                out["pages"]["s076_record"] = page

    def failed(role, exc):
        # Provider responses may include credential or session details. Retain only structured status.
        reason = str(exc) if isinstance(exc, SourceError) else "The live Notion read could not be verified."
        failure = {"role": role, "reason": reason}
        if (status := getattr(exc, "status", None)) is not None:
            failure["http_status"] = status
        if isinstance(exc, SourceError) and exc.repair:
            failure["repair"] = exc.repair
        out["errors"].append(failure)

    def collect(tasks):
        for role, future in tasks.items():
            try:
                put_page(role, future.result())
            except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
                failed(role, exc)

    with ThreadPoolExecutor(max_workers=4) as jobs:
        roles = ("campaign_router", "lane_router", "resume_router", "knowledge_propagation", "recordkeeping")
        collect({role: jobs.submit(_page, call, PAGES[role]) for role in roles})
        if out["errors"]:
            return out
        try:
            campaign, lane, resume = (out["pages"][role] for role in roles[:3])
            _needs_link(campaign, lane["url"], "Campaign Lane Router", locator="The New Path")
            _needs_link(lane, resume["url"], "Campaign Resume Router", locator="Exact-freeze resume surface")
            trigger_url = _one_link(lane, lambda _block, item: "trigger register" == _label(item.get("label")),
                                    "Trigger Register")
            card_url = _one_link(resume, lambda _block, item: (
                item.get("kind") == "child_page" and (_label(item.get("label")) + " ").startswith("arik avernus ")
            ), "Arik Avernus recovery card")
            card = _page(call, card_url)
            put_page("lane", card)
            out["freeze"], refs = _recovery_scope(lane, card)
            out["snapshot_references"] = [dict(item, url=url) for url, item in refs.items()]
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            failed("s076_scope", exc)
            return out
        triggers = jobs.submit(_read_triggers, call, trigger_url)
        deferred = jobs.submit(_read_deferred, call)
        collect({f"snapshot_authority_{index}": jobs.submit(_page, call, url)
                 for index, url in enumerate(refs, 1)})
        try:
            actual_rows, raw_rows, data_source = triggers.result()
            remember("trigger_register", trigger_url, {"data_source": data_source, "rows": actual_rows})
            out.update(trigger_rows=actual_rows, trigger_api_rows=raw_rows, trigger_data_source=data_source,
                       triggers_complete=True)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            failed("trigger_register", exc)
        try:
            rows, db_url = deferred.result()
            selected = _deferred_rows(rows, out["trigger_rows"])
            remember("deferred_dice", db_url, selected)
            out.update(deferred_rows=selected, deferred_complete=True)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            failed("deferred_dice", exc)

    if not {"recovery_boot", "s076_record"} <= out["pages"].keys():
        failed("s076_scope", SourceError("The current card must link the S076 recovery boot and record."))
    out["complete"] = not out["errors"]
    return out


def _select_fields(names):
    return ", ".join(f'"{name}"' for name in names)


def required_s076_project_reads():
    """Describe private Notion reads for a host whose service credential is more narrowly scoped."""
    authority_roles = ("campaign_router", "lane_router", "resume_router", "knowledge_propagation", "recordkeeping")
    return {
        "pages": {role: PAGES[role] for role in authority_roles},
        "follow": ("Use the Resume Router's linked Arik — Avernus child. From that card's original "
                   "Snapshot authority paragraph, open the two named S076 sources."),
        "readback": ("Use this project's private Notion fetch and query_data_sources tools. Return the "
                     "COMPLETE ORIGINAL fetch result for each of the eight pages and both complete SQL replies "
                     "together as source_readback. Do not manually construct excerpts, summarize, strip links "
                     "or headings, or rewrite connector objects. The authenticated live transport supports "
                     "these full results. The locators below are validation checks, not an extraction recipe."),
        "readback_contract": {
            "page_count": 8,
            "page_content": "complete_original_notion_fetch",
            "shape": {
                "pages": {
                    "keys": "Exact URLs of the eight fetched pages",
                    "values": "Unmodified original Notion fetch objects, retaining id, url, title, full text "
                              "and metadata. Original MCP content or structuredContent wrappers are accepted.",
                },
                "triggers": "Entire trigger_register SQL result, including results, data_source_ids and has_more",
                "deferred": "Entire deferred_dice SQL result, including results, data_source_ids and has_more",
            },
            "repair": "If validation reports a missing source link or section, fetch the named source page "
                      "again and replace only that page with its full original result. Keep every other page "
                      "and both SQL results unchanged; retry this tool with the same scope and request in "
                      "this turn. Report a source blocker only when the actual fetch remains unavailable or "
                      "the complete original source still fails validation, not because a manually shortened "
                      "packet omitted evidence.",
            "page_requirements": {
                "campaign_router": {
                    "url": PAGES["campaign_router"],
                    "must_contain": ["The paragraph under The New Path containing the Campaign Lane Router link."],
                    "link_targets": [PAGES["lane_router"]],
                },
                "lane_router": {
                    "url": PAGES["lane_router"],
                    "must_contain": ["The Trigger Register link paragraph", "The S076 Hell Day Skyreach row",
                             "The complete Span / ROC row separating its later checkpoint from the main freeze",
                             "The complete register-step paragraph with the R11 firing-field override",
                             "The Exact-freeze resume surface paragraph containing the Campaign Resume Router link"],
                    "link_targets": [TRIGGER_URL, PAGES["resume_router"]],
                },
                "resume_router": {
                    "url": PAGES["resume_router"],
                    "must_contain": ["The complete literal <page url=...>Arik — Avernus ...</page> child under Current lanes."],
                    "child_label_prefix": "Arik — Avernus",
                },
                "avernus_card": {
                    "from": {"role": "resume_router", "child_label_prefix": "Arik — Avernus"},
                    "must_contain": ["EXACT LIVE FREEZE", "Snapshot authority including both S076 links",
                             "Run Arik, Mode A resume, including the Phase 0 and date prohibitions"],
                    "link_targets_from_source": ["POST-S076 RECOVERY BOOT", "S076 — RECOVERED CANON CLOSE"],
                },
                "recovery_boot": {
                    "from": {"role": "avernus_card", "link_label_contains": "POST-S076 RECOVERY BOOT"},
                    "must_contain": ["Exact scene boundary", "Mode A — Continue S076 before formal close",
                             "First scene requirements", "Prohibitions"],
                },
                "s076_record": {
                    "from": {"role": "avernus_card", "link_label_contains": "S076 — RECOVERED CANON CLOSE"},
                    "must_contain": ["4. Played events", "5. Bound mechanical results",
                             "6. Character, NPC, and organization deltas",
                             "7. Knowledge and dramatic-irony state at the stop", "8. Threat and clock deltas",
                             "11. Exact next opening state"],
                    "include": "All subsections and their bodies for these numbered sections.",
                },
                "knowledge_propagation": {
                    "url": PAGES["knowledge_propagation"],
                    "must_contain": ["PURPOSE", "WHEN TO CREATE A PROPAGATION ENTRY", "HOW TO READ (Session Open Protocol)"],
                },
                "recordkeeping": {
                    "url": PAGES["recordkeeping"],
                    "must_contain": ["When any agent keeps a campaign record", "Standing rule for all interacting agents",
                             "Which record receives this information?", "Copyable ordinary GM record",
                             "Before creating, updating or consuming a record"],
                    "include": "All table rows and link markup, preserving native field names and the ordinary note template.",
                },
            },
        },
        "trigger_register": {
            "url": TRIGGER_URL, "mode": "sql", "data_source_urls": [f"collection://{TRIGGERS}"],
            "query": (
                'SELECT url, "userDefined:ID" AS id, ' + _select_fields(_TRIGGER_FIELDS)
                + f' FROM "collection://{TRIGGERS}"'
                + ''' WHERE "Status" <> 'Retired' AND
                  ("Arc" LIKE ?1 OR "Arc" LIKE ?2 OR "Arc" LIKE ?3)
                  ORDER BY "userDefined:ID"'''
            ),
            "params": ['%"Arik–Hell"%', '%"Arik"%', '%"Cross-arc"%'],
        },
        "deferred_dice": {
            "mode": "sql", "data_source_urls": [f"collection://{DD_SOURCE}"],
            "query": (
                "SELECT url, " + _select_fields(_DEFERRED_FIELDS)
                + f' FROM "collection://{DD_SOURCE}"'
                + ''' WHERE "Subject" LIKE ?1 ORDER BY "Subject"'''
            ),
            "params": ["Arik%"],
        },
    }


def _unwrap(raw):
    if isinstance(raw, dict) and raw.get("isError"):
        raise SourceError("The project Notion tool reported a failed read.")
    if isinstance(raw, dict) and isinstance(raw.get("structuredContent"), dict):
        return raw["structuredContent"]
    if isinstance(raw, dict) and isinstance(raw.get("content"), list):
        raw = raw["content"]
    if isinstance(raw, list) and len(raw) == 1 and isinstance(raw[0], dict) and raw[0].get("type") == "text":
        raw = json.loads(raw[0]["text"])
    if isinstance(raw, dict) and set(raw) == {"text"}:
        # Some hosted clients forward the original text content block without
        # its type key. Decode the entire unchanged JSON string exactly once.
        # Never strip prose/fences, recursively guess envelopes, or invent fields.
        if not isinstance(raw["text"], str) or len(raw["text"].encode("utf-8")) > 1_048_576:
            raise SourceError("The original text-only result must contain a bounded JSON object.")
        raw = json.loads(raw["text"])
        if not isinstance(raw, dict) or raw.get("isError"):
            raise SourceError("The original text-only result must decode to one successful complete JSON object.")
    if not isinstance(raw, dict):
        raise SourceError("Use the original structured project Notion result.")
    return raw


def _original_page_id(value):
    """The connector echoes either a UUID or its exact Notion URL as id."""
    if not isinstance(value, str) or not value:
        raise SourceError("The original page fetch must retain its page identifier.")
    try:
        return page_id(_page_key(value) or value)
    except (ValueError, TypeError, AttributeError):
        raise SourceError("The original page identifier must be a Notion page UUID or matching Notion URL.") from None


def _excerpt_body(url, raw):
    if _page_key(raw.get("url")) != _page_key(url):
        raise SourceError("The project Notion readback belongs to a different page.")
    if not isinstance(raw.get("title"), str) or not raw["title"].strip():
        raise SourceError("The project Notion readback must retain its source title.")
    if raw.get("archived") or raw.get("in_trash"):
        raise SourceError("An archived source cannot authorize this recovery.")
    if any(item.get(key) for item in (raw, raw.get("metadata") or {})
           for key in ("truncated", "unknown_block_ids", "unknown_block_count")):
        raise SourceError("A truncated or incomplete project Notion result cannot authorize this check.")
    if raw.get("complete_section") is True and isinstance(raw.get("text"), str) and "id" not in raw:
        return raw["text"], "Project Notion excerpts"
    if "id" in raw:
        identifier = _original_page_id(raw["id"])
    else:
        # Some authenticated connector variants omit id entirely. Their outer
        # URL and complete embedded page envelope still bind the identity.
        # A markdown-only object or caller-built excerpt cannot use this path.
        if not isinstance(raw.get("metadata"), dict) or not isinstance(raw.get("text"), str) or "markdown" in raw:
            raise SourceError("An original fetch without id must retain metadata and its complete embedded Notion page body.")
        identifier = page_id(_page_key(raw["url"]))
    if identifier != page_id(_page_key(url)):
        raise SourceError("The original fetch page ID does not match the requested source page.")
    # Notion may echo a URL in id or omit id. Normalize only this local adapter
    # copy; page_md still verifies the embedded URL and full page body.
    return page_md(url, raw | {"id": identifier}), "Project Notion original readback"


def _project_page(url, raw):
    raw = _unwrap(raw)
    body, method = _excerpt_body(url, raw)
    if not body.strip():
        raise SourceError("Project Notion returned no source text.")
    labels = _markdown_link_labels(body)
    by_line = {}
    for label in labels:
        by_line.setdefault(label["line"], []).append({key: label[key] for key in ("url", "label", "kind")})
    blocks, heading = [], None
    for index, line in enumerate(body.splitlines(), 1):
        match = re.match(r"^#{1,6}\s+(.+)", line)
        text = html.unescape(re.sub(r"<[^>]+>", "", match[1] if match else line)).strip()
        if match:
            heading = text
        links = by_line.pop(line, [])
        if text or links:
            blocks.append({"text": text, "heading": heading, "url": url, "line": index,
                           "links": [item["url"] for item in links], "link_labels": links})
    for line, links in by_line.items():
        blocks.append({"text": line, "heading": None, "url": url, "links": [item["url"] for item in links],
                       "link_labels": links})
    return {"url": url, "title": raw["title"], "blocks": blocks,
            "text": "\n".join(block["text"] for block in blocks),
            "source_text": body,
            "last_edited_time": raw.get("page_last_edited_at"), "method": method}


def _sql_array(value):
    if value is None or value == "":
        return []
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SourceError("A project Notion query did not preserve its list fields.")
    return value


def _project_trigger_row(raw):
    key = _page_key(raw.get("url"))
    tag = raw.get("id", raw.get("userDefined:ID"))
    if isinstance(tag, int) and not isinstance(tag, bool):
        tag = f"TR-{tag}"
    if not key or not isinstance(tag, str) or not re.fullmatch(r"TR-\d+", tag):
        raise SourceError("The project trigger row lacks its Notion URL or unique ID.")
    fields = {field: raw.get(field) for field in _TRIGGER_FIELDS}
    for name in ("Arc", "Check At", "Fired in lanes"):
        fields[name] = _sql_array(fields[name])
    for name in ("Gated By", "Unlocks"):
        ids = [notion_id(identifier) for identifier in _sql_array(fields[name])]
        if None in ids:
            raise SourceError("A project trigger row has an invalid linked record ID.")
        fields[name] = {"page_ids": ids, "has_more": False}
    arcs = set(fields["Arc"])
    if fields["Status"] not in {"Armed", "Gated", "Fired"} or not (arcs & {LANE, "Arik", "Cross-arc"}):
        raise SourceError("The project trigger query returned an inapplicable row.")
    eligible = (LANE in arcs or arcs == {"Cross-arc"}) and fields["Clock"] in {CLOCKS[LANE], "Session count"}
    source = _source_ref(fields["Source"])
    return fields | {"id": tag, "page_id": page_id(key), "url": notion(key),
                     "scope": "lane_candidate" if eligible else "read_only",
                     "source_page_ids": [source] if source else [], "last_edited_time": None}


def _sql_rows(raw, source):
    doc = _unwrap(raw)
    if doc.get("has_more") is not False or {page_id(identifier) for identifier in doc["data_source_ids"]} != {source}:
        raise SourceError("Use a complete project Notion query against the exact governing data source.")
    rows = doc.get("results")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise SourceError("The project Notion query did not return structured rows.")
    return rows


def read_s076_project_sources(readback):
    """Check a project's own readback against the live reference chain and frozen scope."""
    out = _empty()
    role = "project_notion"
    try:
        if not isinstance(readback, dict) or set(readback) != {"pages", "triggers", "deferred"}:
            raise SourceError("Supply pages, triggers and deferred from the project's private Notion connection.")
        if not isinstance(readback["pages"], dict) or not 8 <= len(readback["pages"]) <= 20:
            raise SourceError("Supply the scoped governing project Notion pages keyed by exact URL.")
        indexed = {}
        for ref, raw in readback["pages"].items():
            key = _page_key(ref)
            if not key or key in indexed:
                raise SourceError("The project readback contains an invalid or duplicate Notion page reference.")
            indexed[key] = raw

        def put(name, url):
            identifier = _page_key(url)
            if identifier not in indexed:
                raise SourceError(f"The project did not return the linked {name.replace('_', ' ')}.")
            page = _project_page(url, indexed[identifier])
            out["pages"][name] = page
            out["reads"].append(_receipt(name, url, page))
            return page

        roles = ("campaign_router", "lane_router", "resume_router", "knowledge_propagation", "recordkeeping")
        for role in roles:
            put(role, PAGES[role])
        campaign, lane, resume = (out["pages"][name] for name in roles[:3])
        role = "s076_scope"
        _needs_link(campaign, lane["url"], "Campaign Lane Router", locator="The New Path")
        _needs_link(lane, resume["url"], "Campaign Resume Router", locator="Exact-freeze resume surface")
        _needs_link(lane, TRIGGER_URL, "Trigger Register", locator="Trigger Register")
        card_url = _one_link(resume, lambda _block, item: (
            item.get("kind") == "child_page" and (_label(item.get("label")) + " ").startswith("arik avernus ")
        ), "Arik Avernus recovery card")
        card = put("lane", card_url)
        out["freeze"], refs = _recovery_scope(lane, card)
        out["snapshot_references"] = [dict(item, url=url) for url, item in refs.items()]
        for index, (url, item) in enumerate(refs.items(), 1):
            label = _label(item.get("label"))
            is_boot = "post s076 recovery boot" in label
            is_record = "session s076" in label and "recovered canon close" in label
            if _page_key(url) not in indexed and not (is_boot or is_record):
                continue
            page = put(f"snapshot_authority_{index}", url)
            title = norm(page["title"])
            if is_boot and "post s076 recovery boot" in title:
                out["pages"]["recovery_boot"] = page
            if is_record and "session s076" in title and "recovered canon close" in title:
                out["pages"]["s076_record"] = page
        if not {"recovery_boot", "s076_record"} <= out["pages"].keys():
            raise SourceError("The current card must identify the S076 recovery boot and record by title and link.")

        role = "trigger_register"
        triggers = [_project_trigger_row(row) for row in _sql_rows(readback["triggers"], TRIGGERS)]
        if not triggers or len({row["id"] for row in triggers}) != len(triggers):
            raise SourceError("The project trigger result is empty or contains repeated IDs.")
        out["reads"].append(_receipt(role, TRIGGER_URL, {"method": "Project Notion query", "rows": triggers}))
        out.update(trigger_rows=triggers, trigger_data_source=TRIGGERS, triggers_complete=True)

        role = "deferred_dice"
        deferred = []
        for row in _sql_rows(readback["deferred"], DD_SOURCE):
            key = _page_key(row.get("url"))
            if not key or not re.match(r"^arik\b", str(row.get("Subject", "")), re.I):
                raise SourceError("The deferred-dice query returned a row outside the scoped Arik selection.")
            deferred.append({name: row.get(name) for name in _DEFERRED_FIELDS}
                            | {"id": page_id(key), "url": notion(key)})
        if not deferred or len({row["id"] for row in deferred}) != len(deferred):
            raise SourceError("The project deferred-dice result is empty or contains repeated IDs.")
        out["reads"].append(_receipt(role, f"collection://{DD_SOURCE}",
                                     {"method": "Project Notion query", "rows": deferred}))
        out.update(deferred_rows=deferred, deferred_complete=True, complete=True)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        reason = str(exc) if isinstance(exc, SourceError) else "The structured project Notion readback is invalid."
        failure = {"role": role, "reason": reason}
        if isinstance(exc, SourceError) and exc.repair:
            failure["repair"] = exc.repair
        out["errors"].append(failure)
    return out
