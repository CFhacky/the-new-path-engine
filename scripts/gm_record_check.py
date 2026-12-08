"""Check a saved ordinary GM note against the New Path Campaign Recordkeeping Standard.

Use this for the four-section ordinary-note template. Session Logs, Session Prose,
Canon Change Log rows, character sheets and machine handoffs keep their own formats.
Read-only: consumes Markdown or an authenticated Notion fetch saved locally. No
network, authentication, edits, inference from prose or replay of game actions.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit


HEADINGS = ("Scope and source", "Confirmed in play", "Pending and proposed", "Authority and corrections")
FIELDS = {HEADINGS[0]: ("Record ID", "Universe / lane / branch", "As of", "Source"),
          HEADINGS[3]: ("Controlling record", "Effect receipt", "Supersedes", "Superseded by")}
LINK = re.compile(r'https://[^\s\]\[<>()"\x27]+', re.I)
ABSENT = re.compile(r"^none\b(?:[.\s]*|\s*[(—–-].*)$", re.I)
STATE = re.compile(r"^(proposed|pending)\s*[—–:-]\s*(.*)$", re.I)
UNCERTAIN = {"", "?", "unknown", "none", "n/a", "tbd"}
STANDARD = "New Path — Campaign Recordkeeping Standard"


def body(raw):
    """Accept copied Markdown, a complete Notion fetch text or connector JSON."""
    if raw.lstrip().startswith("{"):
        data = json.loads(raw)
        if data.get("isError"):
            raise ValueError("Notion fetch failed")
        if "structuredContent" in data:
            data = data["structuredContent"] or data
        if "text" not in data and isinstance(data.get("content"), list) and data["content"]:
            item = data["content"][0]["text"]
            return body(item)
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        if any(source.get(k) for source in (data,meta) for k in ("truncated", "unknown_block_count", "unknown_block_ids")):
            raise ValueError("Incomplete Notion readback")
        if not isinstance(data.get("text"), str):
            raise ValueError("Expected Notion fetch text")
        return body(data["text"])
    if "<page " in raw or "<content>" in raw:
        found = re.search(r"<content>\s*(.*?)\s*</content>", raw, re.S)
        if not found:
            raise ValueError("Missing complete Notion page body")
        raw = found[1]
    raw = re.sub(r'<mention\b[^>]*?\burl="([^"]+)"[^>]*>(.*?)</mention>', r"\2 (\1)", raw, flags=re.S)
    raw = re.sub(r'<mention\b[^>]*?\burl="([^"]+)"[^>]*/>', r"\1", raw)
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    raw = re.sub(r"</?(?:b|i|u|em|strong|p|code)>", "", raw, flags=re.I)
    return re.sub(r'(?<!`)`(?!`)', '', html.unescape(raw).replace("**", ""))


def ids(text):
    """Notion page UUIDs are stable across short, dashed and titled URLs."""
    out = set()
    for url in LINK.findall(text):
        p = urlsplit(url)
        if p.hostname not in ("app.notion.com", "notion.so", "www.notion.so", "notion.com", "www.notion.com"):
            continue
        m = re.search(r"([a-f0-9]{32})$|([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$", p.path.rstrip("/.,;"), re.I)
        if m:
            out.add(m[0].lower().replace("-", ""))
    return out


def parsed_fields(lines, names):
    fields, duplicates, where = {}, [], None
    norm = {x.casefold(): x for x in names}
    for line in lines:
        if not line.strip() or re.match(r"^#{1,6}\s+", line):
            # Notion separates blocks with a blank line. A later audit paragraph
            # is not part of the preceding field value.
            where = None
            continue
        raw = re.sub(r"^[-*]\s+", "", line).strip()
        key, sep, val = raw.partition(":")
        if sep and key.strip().casefold() in norm:
            where = norm[key.strip().casefold()]
            if where in fields:
                duplicates.append(where)
            fields[where] = val.strip()
        elif re.match(r"^(?:correction|amendment|evidence|filing history)\b", raw, re.I):
            # A labeled audit line may follow a field via a Notion soft break.
            where = None
        elif where and raw:
            fields[where] += " " + raw
    return fields, duplicates


def bullets(lines):
    items = []
    for line in lines:
        if not line.strip():
            continue
        m = re.match(r"^[-*]\s+(.*)", line)
        if m:
            items.append(m[1].strip())
        elif items:
            items[-1] += " " + line.strip()
        else:
            items.append(line.strip())
    return items


def canon(text):
    return " ".join(text.casefold().strip(" .!?").split())


def check(raw, *, expected_source=None, proposed_only=(), superseded_receipts=(), unsettled_effects=()):
    errors = []
    def err(field, reason):
        errors.append({"field": field, "reason": reason})
    report = {"standard": STANDARD, "scope": "ordinary_note", "writes": 0, "errors": errors}
    try:
        text = body(raw)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        err("readback", str(exc))
        return dict(report, status="invalid")
    sections = {}
    current = None
    fence = None
    for line in text.splitlines():
        line = line.strip()
        delim = re.match(r"^(`{3,}|~{3,})", line)
        if delim:
            if fence is None:
                fence = delim[1]
            elif delim[1][0] == fence[0] and len(delim[1]) >= len(fence):
                fence = None
            continue
        if fence:
            continue
        m = re.match(r"^##(?!#)\s+(.+?)\s*#*\s*$", line)
        if m:
            current = next((h for h in HEADINGS if h.casefold() == m[1].casefold()), None)
            if current:
                if current in sections:
                    err(current, "Duplicate ordinary-note section")
                sections.setdefault(current, [])
        elif current:
            sections[current].append(line)
    if not sections:
        err("record type", "No ordinary-note template found; use the native validator for a typed campaign record")
        return dict(report, status="outside_template")
    if list(sections) != list(HEADINGS):
        err("sections", "Expected the four ordinary-note headings in their published order")
    fields = {}
    for section, names in FIELDS.items():
        values, dup = parsed_fields(sections.get(section, []), names)
        fields.update(values)
        for name in dup:
            err(name, "Field occurs more than once")
        for name in names:
            if not values.get(name):
                err(name, "Missing or empty")
            elif re.fullmatch(r"\[[^\[\]]+\]", values[name].strip()):
                err(name, "Unfilled template placeholder")
    rid = fields.get("Record ID", "")
    if canon(rid) in UNCERTAIN:
        err("Record ID", "Supply the stable record identity")
    source = fields.get("Source", "")
    if not LINK.search(source) and not re.search(r"\.md\b|\bmaster\b", source, re.I):
        err("Source", "Identify the actual stable source URL or master file")
    if expected_source and (not ids(expected_source) or not ids(source).intersection(ids(expected_source))):
        err("Source", "Expected source does not match the saved citation")
    if source and not re.search(r"#[^\s]+|\b(?:lines?|sections?|paragraphs?|scenes?|events?|headings?|blocks?|entries|entry|passage|L\d+)\b|[—·|§]|\b[A-Za-z]+-\d+\b", source, re.I):
        err("Source", "Include the exact source locator as well as the page")
    if canon(fields.get("Controlling record", "")) in UNCERTAIN:
        err("Controlling record", "Identify the owning page or stable source record")
    confirmed = bullets(sections.get(HEADINGS[1], []))
    possible = bullets(sections.get(HEADINGS[2], []))
    if not confirmed:
        err(HEADINGS[1], "Supply evidence or an explicit None")
    if not possible:
        err(HEADINGS[2], "Supply Proposed/Pending items or an explicit None")
    ptexts = set()
    for item in possible:
        if ABSENT.match(item):
            continue
        m = STATE.match(item)
        if not m or not m[2].strip():
            err(HEADINGS[2], "Each item must distinguish Proposed from Pending")
        else:
            ptexts.add(canon(m[2]))
    for item in confirmed:
        if STATE.match(item) or canon(item) in ptexts:
            err(HEADINGS[1], "A proposed/pending entry cannot be filed as confirmed")
        label = re.split(r"\s+[—–-]\s+|:\s+", item, maxsplit=1)[0].casefold()
        if re.match(r"^(?:referee|gm)[ -](?:only\s+)?(?:evidence|audit|note)\b", label) and re.search(
                r"\b(?:not played|unplayed|out[ -]of[ -]play)\b", label):
            err(HEADINGS[1], "Explicitly unplayed referee evidence belongs under Authority and corrections")
        for needle in proposed_only:
            if canon(needle) and canon(needle) in canon(item):
                err(HEADINGS[1], "A reviewer-supplied proposed-only assertion appears as confirmed")
    receipt = fields.get("Effect receipt", "")
    if receipt and not ABSENT.match(receipt):
        if not ids(receipt):
            err("Effect receipt", "A settled effect needs the canonical recorder receipt URL")
        proof = re.sub(LINK, "", receipt)
        for kind in ("event", "effect"):
            m = re.search(r"\b"+kind+r"(?:[\s_-]+id)?\s*(?:[:=]\s*|\s+)([\w][\w.:-]*)", proof, re.I)
            if not m or canon(m[1].rstrip(":")) in UNCERTAIN:
                err("Effect receipt", f"Missing stable {kind} ID")
        for url in superseded_receipts:
            if ids(url).intersection(ids(receipt)):
                err("Effect receipt", "The supplied receipt is a superseded observation")
        for effect in unsettled_effects:
            if re.search(r"(?<![\w.:-])"+re.escape(effect)+r"(?![\w.:-])", receipt):
                err("Effect receipt", "The independent ledger has no applied write for this effect")
    inactive = bool(fields.get("Superseded by") and not ABSENT.match(fields["Superseded by"]))
    if inactive and ids(rid).intersection(ids(receipt)):
        err("Effect receipt", "A superseded observation cannot itself be the controlling receipt")
    for h in (HEADINGS[1], HEADINGS[2]):
        first = next((s for s in sections.get(h, []) if s.strip()), "")
        if first and not re.match(r"^[-*]\s+", first) and not ABSENT.match(first):
            err(h, "Use ordinary-note bullets or None")
    return dict(report, status="invalid" if errors else "valid_structure", record_id=rid, superseded=inactive)


def main(argv=None):
    pa = argparse.ArgumentParser(description=__doc__)
    pa.add_argument("file", help="UTF-8 Markdown or saved Notion fetch JSON, or - for stdin")
    pa.add_argument("--expected-source", help="Independently known Notion source URL")
    pa.add_argument("--proposed-only", action="append", default=[], help="Exact assertion known only as a plan; match in Confirmed flags it for review")
    pa.add_argument("--superseded-receipt", action="append", default=[], help="Known superseded receipt URL, from independent readback")
    pa.add_argument("--unsettled-effect", action="append", default=[], help="Effect ID lacking a confirmed canonical write")
    args = pa.parse_args(argv)
    try:
        raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        print(json.dumps({"status": "unreadable", "writes": 0, "errors": [str(exc)]}))
        return 2
    res = check(raw, expected_source=args.expected_source, proposed_only=args.proposed_only,
                superseded_receipts=args.superseded_receipt, unsettled_effects=args.unsettled_effect)
    print(json.dumps(res, ensure_ascii=True))
    return int(res["status"] != "valid_structure")


if __name__ == "__main__":
    raise SystemExit(main())
