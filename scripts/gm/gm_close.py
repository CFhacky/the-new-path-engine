"""Reconcile a played session against its Markdown section and write five-close indexes."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

TAG = re.compile(r"\[\[[^\]\n]+\]\]")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
GLOBAL_HEADING_ID = re.compile(r"(?:^#{1,6}\s+\[?|\bsession\s+)(S[0-9]+(?:\.[0-9]+)?)\b", re.I)
GLOBAL_SESSION_TAG = re.compile(r"\[\[SESSION:U2-([0-9]+)(?::[^\]\n]*)?\]\]", re.I)
UNPLAYED_HEADING = re.compile(r"\b(?:prep|preparation|unplayed|hypothetical|rehearsal|synthetic|playtest)\b", re.I)
REHEARSAL_SCOPE = re.compile(r"(?:rehearsal|synthetic|playtest)\b", re.I)
PENDING = re.compile(r"\b(plans? to|planning|propos(?:ed|al)|will|might|scheduled|not yet|would|intends? to)\b", re.I)
SIGNALS = {
    "XP": re.compile(r"\b(?:gained|earned|awarded|received)\b.{0,45}\bXP\b|\b\d[\d,]*\s+XP\b", re.I),
    "RESOURCE": re.compile(r"\b(?:spent|paid|expended|consumed)\b", re.I),
    "KNOWLEDGE": re.compile(r"\b(?:learned|was told|informed|discovered that)\b", re.I),
}
AREAS = ("Character", "Faction", "Infrastructure", "Other")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def session_section(markdown, heading):
    lines = markdown.splitlines()
    starts = [(i, m) for i, line in enumerate(lines)
              if (m := HEADING.match(line)) and m[2].strip() == heading.strip().lstrip("#").strip()]
    if len(starts) != 1:
        raise ValueError("The requested session heading must occur exactly once in the master log")
    first, match = starts[0]
    if not re.search(r"\b(?:session\b|S[0-9]{2,}\b)", match[2], re.I):
        raise ValueError("Select the session's heading, including its session number or tag")
    stop = next((i for i in range(first + 1, len(lines))
                 if (other := HEADING.match(lines[i])) and len(other[1]) <= len(match[1])), len(lines))
    section = lines[first:stop]
    while len(section) > 1 and (not section[-1].strip() or section[-1].strip() in {"---", "***", "___"}):
        section.pop()
    return first, section


def shared_close_source_issue(lines, session):
    """Identify a wrong session or an explicitly non-live original section."""
    if UNPLAYED_HEADING.search(lines[0]):
        return "The selected source heading identifies unplayed or rehearsal material"
    markers = set(GLOBAL_HEADING_ID.findall(lines[0]))
    markers.update("S" + number for number in GLOBAL_SESSION_TAG.findall(lines[0]))
    for line in lines[1:]:
        if HEADING.match(line):
            break
        field, _, value = line.partition(":")
        label = field.strip(" *_").casefold()
        if label in {"mode", "scope", "branch", "universe", "universe / lane / branch"}:
            parts = [part.strip(" *_`") for part in value.split("/")]
            if label in {"scope", "universe", "universe / lane / branch"} and re.fullmatch(r"(?:universe\s*1|u1)", parts[0], re.I):
                return "The selected source declares Universe 1 scope"
            if REHEARSAL_SCOPE.match(parts[-1]):
                return "The selected source declares a rehearsal or synthetic scope"
        tag_line = value.strip(" *_") if label == "tags" else line.strip()
        if tag_line and not TAG.sub("", tag_line).strip():
            if re.search(r"\[\[SESSION:U1-", tag_line, re.I):
                return "The selected source carries a Universe 1 session tag"
            markers.update("S" + number for number in GLOBAL_SESSION_TAG.findall(tag_line))

    def canonical(marker):
        return f"S{int(marker[1:]):03d}" if re.fullmatch(r"S[0-9]+", marker, re.I) else marker.casefold()

    original = {canonical(marker) for marker in markers}
    if original and original != {canonical(session)}:
        return f"Original session markers {', '.join(sorted(original))} must match requested session {session}"
    return None


def candidate_lines(lines, first):
    category, plan_level = "Other", None
    candidates = []
    for index, line in enumerate(lines[1:], first + 2):
        heading = HEADING.match(line)
        if heading:
            level, title = len(heading[1]), heading[2].casefold()
            if plan_level and level <= plan_level:
                plan_level = None
            if re.search(r"\b(plans?|prep|proposed|future|unplayed)\b", title):
                plan_level = level
            if level <= 2:
                category = next((a for a in AREAS[:3] if a.lower() in title), "Other")
            continue
        if line.strip() and (line.lstrip().startswith(("- ", "* ")) or
                             any(p.search(line) for p in SIGNALS.values())):
            candidates.append({"line": index, "text": line.strip(), "area": category,
                               "possible_plan": bool(plan_level or PENDING.search(line)),
                               "check": [kind for kind, p in SIGNALS.items() if p.search(line)]})
    return candidates


def compact_session_clock(lines, first, session):
    """Find the session's exact clock in its preamble, never in narrative or prep."""
    for number, line in enumerate(lines[1:], first + 2):
        if HEADING.match(line):
            break
        fields = [field.strip() for field in line.strip().split("·")]
        if (len(fields) >= 3 and fields[0].casefold() == session.casefold()
                and fields[1].casefold() == "universe 2"
                and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d(?: [\w-]+)* clock", fields[-1], re.I)):
            return {"line": number, "excerpt": line.strip()}
    return None


def same_review(prior, current):
    # A legacy receipt lacks derived clock metadata. Its fingerprint and all
    # reviewed fields must still match. Never amend the original receipt.
    if "session_clock" not in prior and "session_clock" in current:
        current = {k: v for k, v in current.items() if k != "session_clock"}
    return prior == current


def receipt_data(changes, rolls, findings, session):
    writes, dice = {}, {}
    for entry in changes:
        receipt = entry.get("receipt", entry)
        if entry.get("session", session) != session:
            findings.append("Change receipt belongs to a different session")
            continue
        if receipt.get("status") not in {"recorded", "already_recorded"}:
            findings.append("Change receipt has no confirmed write")
            continue
        for write in receipt.get("writes", []):
            key = write.get("effect_id")
            if not key or key in writes or write.get("state") not in {"applied", "journaled"}:
                findings.append(f"Duplicate, incomplete or unidentified write: {key}")
            else:
                writes[key] = write
        for effect in entry.get("effects", []):
            key = effect["effect_id"]
            if key in writes:
                writes[key] = writes[key] | {"before": effect.get("before"), "after": effect.get("after")}
    for entry in rolls:
        key = entry.get("id")
        result = entry.get("receipt", {})
        if not key or key in dice or result.get("status") != "resolved" or entry.get("session", session) != session:
            findings.append(f"Duplicate, unplayed or unidentified dice receipt: {key}")
        else:
            dice[key] = result
    return writes, dice


def inspect_close(lines, first, claims, changes, rolls, session):
    findings, entries, used_effects, used_rolls = [], [], set(), set()
    candidates = candidate_lines(lines, first)
    writes, dice = receipt_data(changes, rolls, findings, session)
    by_line = {item["line"]: item for item in candidates}
    covered = set()
    for claim in claims:
        excerpt, area, status = claim["excerpt"], claim["area"], claim["status"]
        if not isinstance(excerpt, str) or not excerpt.strip() or area not in AREAS or status not in {"confirmed", "plan"}:
            raise ValueError("A claim needs a literal excerpt, area and confirmed/plan status")
        matches = [i for i, line in enumerate(lines[1:], first+2) if excerpt in line and
                   ("line" not in claim or i == claim["line"])]
        if len(matches) != 1:
            findings.append(f"Excerpt needs one source line: {excerpt}")
            continue
        line = matches[0]
        if any(item["line"] == line and item["excerpt"] == excerpt for item in entries):
            findings.append(f"Repeated prose claim at line {line}")
        covered.add(line)
        kind, effect, roll = claim.get("kind"), claim.get("effect_id"), claim.get("roll_id")
        if status == "confirmed" and by_line.get(line, {}).get("possible_plan") and not claim.get("confirmation_source"):
            findings.append(f"Line {line} contains potential prep. Supply confirming play evidence or mark it as a plan")
        if status == "plan" and (effect or roll):
            findings.append(f"Line {line} is prep with a played receipt")
        if status == "confirmed" and kind in SIGNALS and not effect:
            findings.append(f"Line {line} lacks a change receipt for {kind}")
        if effect:
            if effect in used_effects or effect not in writes:
                findings.append(f"Duplicate or missing effect {effect} on line {line}")
            used_effects.add(effect)
            if "amount" in claim:
                write = writes.get(effect, {})
                before, after = write.get("before"), write.get("after")
                if type(before) not in (int, float) or type(after) not in (int, float) or after-before != claim["amount"]:
                    findings.append(f"Amount mismatch or missing before/after values for {effect}")
        if "success" in claim and not roll:
            findings.append(f"Line {line} needs the dice receipt for its claimed roll outcome")
        if roll:
            if roll in used_rolls or roll not in dice:
                findings.append(f"Duplicate or missing dice receipt {roll}")
            elif "success" in claim and dice[roll].get("result", {}).get("success") != claim["success"]:
                findings.append(f"Dice outcome differs for {roll}")
            used_rolls.add(roll)
        entries.append({"line": line, "excerpt": excerpt, "area": area, "status": status,
                        "confirmation_source": claim.get("confirmation_source")})
    for item in candidates:
        if not item["possible_plan"] and item["check"] and item["line"] not in covered:
            findings.append(f"Review {', '.join(item['check'])} in prose at line {item['line']}")
        elif item["line"] in covered and not item["possible_plan"] and item["check"]:
            kinds = {c.get("kind") for c in claims if c.get("excerpt") and c["excerpt"] in item["text"]}
            if not set(item["check"]) <= kinds and not any(
                c.get("review_note") and c.get("excerpt") and c["excerpt"] in item["text"] for c in claims
            ):
                findings.append(f"Prose signal on line {item['line']} needs a matching kind or review_note")
    findings.extend(f"Receipt absent from prose claims: {key}" for key in sorted((writes.keys()-used_effects) | (dice.keys()-used_rolls)))
    return entries, findings, candidates, used_effects


def milestone(window, rows):
    parts = [f"# Universe 2 milestone index — window {window}", ""]
    for key, data in rows:
        clock = data.get("session_clock")
        clock_line = [f"L{clock['line']} · {clock['excerpt']}"] if clock else []
        parts.extend([f"## {key} — {data['heading']}", "",
                      f"{data['source']} · lines {data['range'][0]}–{data['range'][1]}", "",
                      *data.get("chronology", []), *clock_line, " ".join(data["tags"]), ""])
        for status, heading in (("confirmed", "Confirmed in play"), ("plan", "Future plans")):
            parts.extend([f"### {heading}", ""])
            group = [e for e in data["entries"] if e["status"] == status
                     and not (clock and e["line"] == clock["line"])]
            for entry in group:
                parts.append(f"- **{entry['area']}** · L{entry['line']} · {entry['excerpt']}")
                if entry.get("confirmation_source"):
                    parts.append(f"  Confirmation — {entry['confirmation_source']}")
            if not group:
                parts.append("No entries selected.")
            parts.append("")
    return "\n".join(parts)


def publish_markdown(target, markdown):
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = markdown.encode("utf-8")
    if target.exists() and target.read_bytes() == payload:
        return
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        temporary = Path(temp.name)
        try:
            temp.write(payload)
            temp.flush()
            os.fsync(temp.fileno())
        except BaseException:
            temp.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(temporary, target)
        except FileExistsError:
            if target.read_bytes() != payload:
                raise ValueError(f"Existing milestone file has different content: {target}") from None
    finally:
        temporary.unlink(missing_ok=True)


def save_close(key, record, effects):
    target = os.getenv("GM_TOOLS_CLOSE_JOURNAL")
    if not target or not Path(target).is_absolute():
        raise ValueError("Configure GM_TOOLS_CLOSE_JOURNAL as an absolute SQLite path before saving")
    body = json.dumps(record, ensure_ascii=False, sort_keys=True)
    with closing(sqlite3.connect(target, timeout=15)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS closes (
                seq INTEGER PRIMARY KEY, session TEXT UNIQUE, fingerprint TEXT UNIQUE, record TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS accounted (effect TEXT PRIMARY KEY, session TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS milestones (window INTEGER PRIMARY KEY, markdown TEXT NOT NULL);
        """)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT seq, record FROM closes WHERE session=?", (key,)).fetchone()
        if row and not same_review(json.loads(row[1]), record):
            return {"status": "conflict", "error": "This session already has a different close; review the prior receipt"}
        if row:
            seq, status = row[0], "already_closed"
        else:
            prior = db.execute(
                "SELECT session FROM closes WHERE json_extract(record,'$.source')=? "
                "AND json_extract(record,'$.heading')=?", (record["source"], record["heading"])
            ).fetchone()
            if prior:
                return {"status": "conflict", "error": f"This source section was already closed as {prior[0]}"}
            try:
                seq = db.execute("INSERT INTO closes(session,fingerprint,record) VALUES(?,?,?)",
                                 (key, record["fingerprint"], body)).lastrowid
                db.executemany("INSERT INTO accounted VALUES (?,?)", [(effect, key) for effect in effects])
            except sqlite3.IntegrityError:
                return {"status": "conflict", "error": "This session text or an effect ID was already counted"}
            status = "closed"
        index = None
        if seq % 5 == 0:
            window = seq // 5
            found = db.execute("SELECT markdown FROM milestones WHERE window=?", (window,)).fetchone()
            if found:
                index = found[0]
            else:
                rows = db.execute("SELECT session,record FROM closes WHERE seq BETWEEN ? AND ? ORDER BY seq",
                                  (seq-4, seq)).fetchall()
                index = milestone(window, [(name, json.loads(content)) for name, content in rows])
                db.execute("INSERT INTO milestones VALUES (?,?)", (window, index))
        db.commit()
    result = {"status": status, "session": key, "ordinal": seq, "until_next_milestone": 5-seq%5,
              "milestone_id": f"U2-window-{seq//5}" if index else None, "milestone_markdown": index}
    if index:
        directory = Path(os.getenv("GM_TOOLS_MILESTONE_DIR") or Path(target).with_suffix(".milestones"))
        destination = directory / f"Universe_2_Milestones_{seq-4:04d}-{seq:04d}.md"
        try:
            publish_markdown(destination, index)
        except (OSError, ValueError) as exc:
            return result | {"status": "artifact_pending", "error": str(exc)}
        result["milestone_file"] = str(destination)
    return result


def reconcile_session_close(session: str, heading: str, source: str, claims: list[dict] | None = None,
                            changes: list[dict] | None = None, rolls: list[dict] | None = None,
                            master_markdown: str | None = None, played: bool = False, save: bool = False,
                            universe: str = "Universe 2", reviewed: bool = False,
                            shared_register: str | None = None, register_url: str | None = None) -> dict:
    """Compare the master-log section, claims and receipts. Save a reviewed U2 close once."""
    if universe != "Universe 2":
        return {"status": "out_of_scope", "universe": universe}
    if not re.fullmatch(r"[\w:-]+", session) or not source.strip():
        raise ValueError("Supply a stable session ID (not a scene suffix) and source name")
    session = session.casefold()
    if re.fullmatch(r"s\d+", session):
        session = f"S{int(session[1:]):03d}"
    if master_markdown is None:
        path = os.getenv("GM_TOOLS_MASTER_LOG")
        if not path:
            raise ValueError("Pass master_markdown or configure GM_TOOLS_MASTER_LOG")
        master_markdown = Path(path).read_text(encoding="utf-8-sig")
        source = str(Path(path).resolve())
    first, lines = session_section(master_markdown, heading)
    if re.search(r"\buniverse\s*1\b|\bSESSION:U1-", lines[0], re.I):
        return {"status": "out_of_scope", "universe": "Universe 1"}
    common = os.getenv("GM_TOOLS_SHARED_CLOSE_URL") or register_url
    if save and common and (issue := shared_close_source_issue(lines, session)):
        return {"status": "needs_review", "session": session, "findings": [issue], "writes": 0}
    if save and re.search(r"\b(?:prep|preparation|unplayed|hypothetical)\b", lines[0], re.I):
        return {"status": "needs_review", "findings": ["The selected source heading identifies unplayed material"]}
    if claims is None:
        # Scoop up explicitly categorized master-log bullets. The GM can amend these
        # proposed excerpts in preview before recording a played close.
        claims = [{"excerpt": item["text"], "line": item["line"], "area": item["area"],
                   "status": "plan" if item["possible_plan"] else "confirmed"}
                  for item in candidate_lines(lines, first) if item["area"] != "Other" or item["possible_plan"]]
    entries, findings, candidates, effects = inspect_close(lines, first, claims, changes or [], rolls or [], session)
    record = {"heading": heading, "source": source, "range": [first+1, first+len(lines)],
              "tags": list(dict.fromkeys(TAG.findall("\n".join(lines)))), "entries": entries,
              "fingerprint": digest("\n".join(line.rstrip() for line in lines[1:]).strip()),
              "chronology": [line.strip() for line in lines if re.match(
                  r"^\s*\**(?:in-world date|timeline|day|date|phase)\**:", line, re.I)][:12],
              "effect_ids": sorted(effects)}
    clock = compact_session_clock(lines, first, session)
    if clock:
        record["session_clock"] = clock
    if not save:
        return {"status": "review" if findings else "preview", "session": session, "record": record,
                "findings": findings, "candidates": candidates}
    if findings or not played or not reviewed or not any(line.strip() for line in lines[1:]):
        return {"status": "needs_review", "session": session, "findings": findings,
                "requires": "Confirmed played session with reviewed prose and reconciled receipts"}
    if common:
        from .gm_shared_close import plan
        if register_url and register_url != common:
            raise ValueError("Reply came from a different close register")
        return plan(common, shared_register, session, record)
    if shared_register is not None:
        raise ValueError("Identify the shared register before using it")
    return save_close(session, record, effects)
