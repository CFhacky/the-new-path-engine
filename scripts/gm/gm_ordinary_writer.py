"""Deliver an ordinary GM note in one designated Notion slot. No gameplay effects.

Agents with a Notion connection can plan the exact edit then verify the next fetch.
The optional local HTTP writer uses the same planner with an installation allowlist.
"""
import difflib
import hashlib
import html
import json
import os
import re
from copy import deepcopy
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

from .gm_record_check import HEADINGS, check


TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
RECEIPT = re.compile(r"GM filing ([A-Za-z0-9_.-]+) ([a-f0-9]{64}) ([a-f0-9]{64})\Z")
RESERVED = re.compile(r"(?mi)^\s*GM (?:filing|record (?:slot|start|history|end))\b")
HTTP_HOSTS = {"app.notion.com", "www.notion.so", "notion.so", "www.notion.com", "notion.com"}
AWAITING = "New Path ordinary record awaiting filing."


def key(url):
    p = urlsplit(url)
    presentation = parse_qsl(p.query, keep_blank_values=True)
    if (p.scheme != "https" or p.netloc not in HTTP_HOSTS or p.fragment or
            any(not (k == "pvs" and v.isdigit() or k == "source" and v == "copy_link") for k,v in presentation)):
        raise ValueError("Use the exact authorized Notion page URL")
    m = re.search(r"([0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$", p.path.rstrip("/"), re.I)
    if not m:
        raise ValueError("Missing Notion page ID")
    return str(UUID(m[1]))


def token(value, label):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError("Invalid " + label)
    return value


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def normalized(md):
    # Notion can change blank lines, rich-text link presentation and soft breaks.
    # Preserve wording, numbers, attribution, bullet order and source link targets.
    md = re.sub(r'<mention\b[^>]*?url="([^"]+)"[^>]*(?:/>|>[^<]*</mention>)', r"\1", md)
    def notion_href(m):
        try:
            return "https://app.notion.com/p/"+key(m[1]).replace("-","")
        except ValueError:
            return m[0]
    md = re.sub(r'\[[^]\n]+\]\((https://[^\s()<>"\]]+)\)', notion_href, md)
    md = re.sub(r'(https://(?:app\.notion\.com|(?:www\.)?notion\.(?:com|so))/[^\s()<>"\],;]+?)(?=[\s()<>"\],;]|$)',
                notion_href, md)
    md = re.sub(r'\[(https://[^\]\s]+)\]\(\1\)', r'\1', md)
    md = re.sub(r'<br\s*/?>', '\n', md, flags=re.I)
    md = html.unescape(md).replace('\r', '')
    return '\n'.join(s.strip().rstrip('\\').strip() for s in md.splitlines() if s.strip())


def page_md(url, doc):
    """Bind a complete private connector fetch or Notion API response to its page."""
    if not isinstance(doc, dict) or doc.get("isError"):
        raise ValueError("A successful private page fetch is required")
    if isinstance(doc.get("structuredContent"), dict) and doc["structuredContent"]:
        return page_md(url, doc["structuredContent"])
    if "id" not in doc and isinstance(doc.get("content"), list):
        return page_md(url, json.loads(doc["content"][0]["text"]))
    if any(obj.get(k) for obj in (doc, doc.get("metadata") or {}) for k in
           ("truncated", "unknown_block_ids", "unknown_block_count")):
        raise ValueError("Incomplete page fetched")
    expected = key(url)
    if str(UUID(doc["id"])) != expected:
        raise ValueError("Readback is for a different page")
    if "markdown" in doc:
        if doc.get("truncated") is not False or doc.get("unknown_block_ids") != []:
            raise ValueError("Private API must establish complete readback")
        return doc["markdown"]
    text = doc["text"]
    m = re.search(r'<page\s+url="([^"]+)"[^>]*>.*?<content>\s*([\s\S]*?)\s*</content>\s*</page>', text, re.S)
    if not m or key(m[1]) != expected:
        raise ValueError("Missing complete matching Notion page body")
    return m[2]


def _fail(reason, state="conflict"):
    return {"status": state, "reason": reason, "write_attempts": 0, "gameplay_effects": 0}


def get_slot(md, rid):
    tags = ["GM record " + kind + " " + rid for kind in ("slot", "start", "history", "end")]
    matches = [list(re.finditer(r'(?m)^' + re.escape(tag) + r'(?=\r?$)', md)) for tag in tags]
    counts = list(map(len, matches))
    if counts == [1, 0, 0, 0]:
        return tags, None, tags[0], "", {}
    if counts != [0, 1, 1, 1]:
        raise ValueError("Expected exactly one designated slot for this record")
    (a,), (b,), (c,) = matches[1:]
    if not a.end() < b.start() < c.start():
        raise ValueError("Corrupt record boundaries")
    note = md[a.end():b.start()].strip()
    history = md[b.end():c.start()].strip()
    seen = {}
    for line in normalized(history).splitlines():
        if line.startswith("GM filing "):
            r = RECEIPT.fullmatch(line)
            if not r or r[1] in seen:
                raise ValueError("Malformed or duplicate filing receipt")
            seen[r[1]] = (r[2], r[3])
        elif not line.startswith("Prior wording "):
            raise ValueError("Unexpected filing history content")
    if not seen or list(seen.values())[-1][1] != digest(normalized(note)):
        raise ValueError("Saved wording differs from the latest filing receipt; recover human edits first")
    return tags, note, md[a.start():c.end()], history, seen


def field(md, label):
    matches = re.findall(r'(?mi)^' + re.escape(label) + r':\s*(.+)$', normalized(md))
    if len(matches) != 1:
        raise ValueError("Missing or duplicated field " + label)
    return matches[0].strip()


def plan_gm_record(page_url: str, readback: dict, request: dict) -> dict:
    """Plan an ordinary filing against a private Notion fetch or recover by record_id.
    Apply only the returned single edit to page_url with the authenticated Notion tool,
    fetch it again, and replay the identical request. Only already_recorded verifies it.
    Request action is recover, file or amend. A new slot contains 'GM record slot ID'.
    """
    try:
        md = page_md(page_url, readback)
        rid = request["record_id"]
        if isinstance(rid,str) and rid.startswith("https://"):
            if key(rid) != key(page_url):
                raise ValueError("Use the assigned destination page URL as this record's identity")
            slot_id = key(rid).replace("-","")
            rid = "https://app.notion.com/p/"+slot_id
        else:
            slot_id = token(rid, "stable record ID")
        action = request["action"]
        # A signed-in agent may create a nominated ordinary page with the plain
        # bootstrap paragraph, before a page-based record ID is available.
        starter = md.strip() == AWAITING
        legacy = not RESERVED.search(md) and not starter and normalized(md).startswith("## "+HEADINGS[0]+"\n")
        inherited = None
        if legacy:
            if (re.findall(r"(?m)^#{1,6} .+$",normalized(md)) != ["## "+x for x in HEADINGS] or
                    check(md)["status"] != "valid_structure" or field(md,"Record ID") != rid):
                raise ValueError("Existing page is not exactly one ordinary note with this record ID")
            inherited = md.strip()
        tags, current, old, hist, seen = get_slot("GM record slot "+slot_id if starter or legacy else md,slot_id)
        if starter or legacy:
            old = md.strip()
        if current and (check(current)["status"] != "valid_structure" or field(current,"Record ID") != rid):
            raise ValueError("Existing managed ordinary note fails validation")
        result = dict(record_id=rid, page_url=page_url, revision=digest(normalized(current)) if current else None,
                      write_attempts=0, gameplay_effects=0)
        if action == "recover":
            if legacy:
                return dict(result,status="unmanaged_ordinary",revision=digest(normalized(inherited)),
                            note_markdown=inherited,filing_ids=[])
            return dict(result, status="recovered" if current else "empty_slot", note_markdown=current,
                        filing_ids=list(seen))
        if action not in ("file","amend","adopt") or (legacy and action != "adopt"):
            raise ValueError("Existing ordinary notes must be adopted at their exact revision")
        op = token(request["operation_id"], "stable filing operation ID")
        if action == "adopt":
            rev = request.get("expected_revision")
            sig = digest(json.dumps([key(page_url),rid,op,action,rev],separators=(',',':')))
            if op in seen:
                if seen[op] != (sig,rev):
                    raise ValueError("Conflicting adoption receipt")
                return dict(result,status="already_recorded",operation_id=op,applied_revision=rev,filing_ids=list(seen))
            if not legacy or rev != digest(normalized(inherited)) or set(request) != {"record_id","operation_id","action","expected_revision"}:
                raise ValueError("Adopt only the unedited existing ordinary note at the recovered revision")
            new = '\n\n'.join((tags[1],inherited,tags[2],f"GM filing {op} {sig} {rev}",tags[3]))
            return dict(result,status="edit_ready",operation_id=op,content_update={"old_str":old,"new_str":new})
        note = request["note_markdown"].strip()
        cleaned = normalized(note)
        if (not cleaned.startswith("## " + HEADINGS[0] + "\n") or RESERVED.search(cleaned) or
                re.findall(r"(?m)^#{1,6} .+$",cleaned) != ["## "+x for x in HEADINGS]):
            raise ValueError("The writer accepts exactly one four-section ordinary record")
        if any(t in cleaned for t in ('```', '~~~')) or re.search(r'<(?!/?mention\b)[A-Za-z/]', re.sub(r'<br\s*/?>','\n',note,flags=re.I)):
            raise ValueError("Unsupported embedded block in ordinary note")
        checks = request.get("checks",{})
        if not isinstance(checks,dict) or set(checks) - {"expected_source","proposed_only","superseded_receipts","unsettled_effects"}:
            raise ValueError("Invalid independent source checks")
        report = check(note, **checks)
        if report["status"] != "valid_structure" or field(note, "Record ID") != rid:
            return dict(result, status="invalid_record", validation=report)
        if action == "amend":
            reason = request.get("correction","").strip()
            source = normalized(request.get("correction_source","").strip())
            authority = cleaned.split("## "+HEADINGS[3])[-1]
            if not reason or not source or "\n" in reason+source or source not in authority or reason not in authority:
                raise ValueError("Include the correction and its source in Authority and corrections")
            if not (re.search(r'https://\S+', source) or re.search(r'\.md\b',source,re.I)):
                raise ValueError("Supply a stable correction source")
        else:
            reason = source = ""
        # Include the original base: a lost response replays the exact request after later corrections.
        sig = digest(json.dumps([key(page_url),rid,op,action,request.get("expected_revision"),cleaned,reason,source],
                                ensure_ascii=False, separators=(',',':')))
        if op in seen:
            if seen[op][0] != sig:
                return dict(result, status="conflict", reason="Filing ID already has a different request")
            return dict(result, status="already_recorded", operation_id=op, applied_revision=seen[op][1],
                        filing_ids=list(seen))
        if (action == "file" and (current is not None or request.get("expected_revision") is not None)) or (
                action == "amend" and (current is None or result["revision"] != request.get("expected_revision"))):
            return dict(result, status="conflict", reason="Record already exists or base revision no longer matches")
        if current is not None:
            for label in ("Universe / lane / branch","Source","Controlling record"):
                if field(note,label) != field(current,label):
                    raise ValueError("A correction must preserve the original " + label)
            if cleaned == normalized(current):
                raise ValueError("No change to record")
            removed = [s[2:] for s in difflib.ndiff(normalized(current).splitlines(),cleaned.splitlines()) if s.startswith('- ')]
            hist += ''.join('\n\nPrior wording ' + op + ' | ' + s for s in removed)
        rec = f"GM filing {op} {sig} {digest(cleaned)}"
        hist = (hist + '\n\n' + rec).strip()
        new = '\n\n'.join((tags[1],note,tags[2],hist,tags[3]))
        if md.count(old) != 1:
            raise ValueError("Prior content is not unique")
        return dict(result,status="edit_ready",operation_id=op,content_update={"old_str":old,"new_str":new})
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        return _fail(str(exc))


def deliver(page_url, request, *, adapter, allowed_pages, apply=False):
    """Attempt at most one targeted edit, even when the write reply is lost."""
    from .gm_tools import ProviderError
    attempts = 0
    try:
        k = key(page_url)
        if k not in {key(u) for u in allowed_pages}:
            return _fail("Page is outside the installation's ordinary-record allowlist","outside_scope")
        def plan():
            return plan_gm_record(page_url, adapter.read(k), request)
        first = plan()
        if not apply or first["status"] != "edit_ready":
            return first
        attempts = 1
        try:
            adapter.apply(k,deepcopy(first["content_update"]))
        except (ProviderError, OSError):
            pass  # May already have landed. Only a verified readback acknowledges it.
        after = plan()
        if after["status"] != "already_recorded":
            return dict(_fail("Readback did not verify this delivery","needs_reconciliation"),write_attempts=1)
        return dict(after,write_attempts=1)
    except (ValueError, KeyError, TypeError, ProviderError, OSError) as exc:
        return dict(_fail(str(exc),"needs_reconciliation"),write_attempts=attempts)


def keep_gm_record(page_url: str, request: dict, apply: bool = False) -> dict:
    """Read/preview, file, correct or recover an ordinary note on an allowlisted private page.
    Requires private Notion credentials. For a client with an existing Notion connector use
    plan_gm_record instead. Never applies game or account effects and never closes a session.
    """
    from .gm_close_delivery import NotionMarkdown
    try:
        pages = json.loads(os.environ.get("GM_TOOLS_RECORD_PAGES","[]"))
        if not isinstance(pages,list) or key(page_url) not in {key(u) for u in pages}:
            return _fail("Page is outside the installation's ordinary-record allowlist","outside_scope")
        return deliver(page_url,request,adapter=NotionMarkdown(),allowed_pages=pages,apply=apply)
    except (ValueError,TypeError,AttributeError) as exc:
        return _fail(str(exc),"configuration_required")
