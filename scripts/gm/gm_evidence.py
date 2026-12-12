"""Canon and trigger evidence from the campaign's Notion authorities."""

import hashlib
import re
from urllib.parse import unquote, urlparse

from .gm_notion import page_id, page_text, properties, query_rows

CHANGE_LOG = "83d9b4a3-9489-46e0-b7d5-d17ba224ef68"
TRIGGERS = "ece641a7-526c-449d-ae2d-a6f1dc6f5d22"
TRIGGER_URL = "https://app.notion.com/p/dcf33370af614f7cb716118fb921e074"
KNOWLEDGE = {
    "pc": "3c2e8214-84b0-817a-8645-ed18cfc19bc7",
    "enemy": "3c2e8214-84b0-818f-acb1-f3ee64e4ed44",
}
ATIESH = "34ee8214-84b0-8177-90f7-d8d7f76f2d82"
CANDLEKEEP = "378e8214-84b0-8108-aad7-c0f0d8984b1b"
CLOCKS = {
    "Arik–Hell": "Hell Day", "Arik–Span": "Span hour", "Arik–surface": "DR date",
    "Shi'van": "Shi'van Day", "Jörmun": "DR date", "Drazekh": "Session count",
    "Menzoberranzan 1501": "DR date", "Matron 1570": "DR date",
    "Commission 1502": "Commission day", "Commission 1505": "Commission day",
}
QUESTION_WORDS = set("what whats is are was were the a an of in for how did do does who knows about when where why which canon ruling tell me has have had to on with this that".split())
MONTHS = (
    "Hammer", "Alturiak", "Ches", "Tarsakh", "Mirtul", "Kythorn",
    "Flamerule", "Eleasis", "Eleint", "Marpenoth", "Uktar", "Nightal",
)


def notion_id(value):
    if not value:
        return None
    try:
        return page_id(value)
    except ValueError:
        url = urlparse(value)
        if url.hostname not in {"notion.so", "www.notion.so", "app.notion.com"}:
            return None
        match = re.search(r"[a-f0-9]{32}$", unquote(url.path).rstrip("/"), re.I)
        return page_id(match[0]) if match else None


def date_key(value, clock):
    """Compare only exact dates on the same documented clock."""
    text = str(value or "").strip()
    if clock == "DR date":
        match = re.fullmatch(r"(\d{1,2})\s+(\w+)\s+(\d+)\s+DR", text, re.I)
        if match:
            day, month, year = match.groups()
            if 1 <= int(day) <= 30 and month.title() in MONTHS:
                return int(year), MONTHS.index(month.title()), int(day)
        return None
    clock_patterns = {
        "Hell Day": r"(?:Hell\s*)?(?:Day\s*)?(\d+)",
        "Shi'van Day": r"(?:Day\s*)?(\d+)",
        "Commission day": r"(?:Day\s*)?(\d+)",
        "Session count": r"(?:S|Session\s*)?(\d+)(?:\s+open)?",
        "Span hour": r"(?:Hour\s*)?(\d+)(?::([0-5]\d))?",
    }
    match = re.fullmatch(clock_patterns.get(clock, r"(\d+)"), text, re.I)
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def search_words(phrase):
    words = re.findall(r"[\w\u2019\u0027-]+", phrase.casefold())
    return list(dict.fromkeys(word.strip("\u2019\u0027-") for word in words
                              if word.strip("\u2019\u0027-") not in QUESTION_WORDS and len(word) >= 2))[:8]


def matching(blocks, phrase, actor=None):
    terms = set(search_words(phrase))
    if not terms:
        return []
    result = []
    for block in blocks:
        material = f"{block['heading'] or ''} {block['text']}".casefold()
        if terms <= set(re.findall(r"[\w\u2019\u0027-]+", material)) and (not actor or actor.casefold() in material):
            result.append(block)
    return result[:8]


def explicit_label(blocks, label):
    prefix = re.compile(rf"{re.escape(label)}\s*:\s*(.+)", re.I)
    values = {match[1].strip() for block in blocks if (match := prefix.fullmatch(block["text"].strip()))}
    return next(iter(values)) if len(values) == 1 else None


def canon_context(call, output, *, term, actor, governing_page, universe, in_world_date):
    """Resolve explicit supersession and present the actual Notion evidence."""
    from .gm_tools import ProviderError

    result = output | {"audience": "gm_only", "scope_requested": {
        "universe": universe, "in_world_date": in_world_date, "actor": actor,
    }}
    records = {row["page_id"]: row for row in output.get("records", [])}
    source_errors = []
    pending = [relation for item in records.values()
               for relation in item["properties"].get("Superseded By", {}).get("page_ids", [])]
    visited = set(records)
    while pending and len(visited) < len(output.get("records", [])) + 25:
        reference = pending.pop(0)
        related = notion_id(reference)
        if not related:
            source_errors.append({"page_id": reference, "error": "Invalid supersession target"})
            continue
        if related in visited:
            continue
        visited.add(related)
        try:
            page = call(f"/pages/{related}")
            fields = properties(page)
            records[related] = {"page_id": related, "url": page["url"], "properties": fields}
            pending.extend(fields.get("Superseded By", {}).get("page_ids", []))
        except (ProviderError, ValueError, TypeError, KeyError) as exc:
            source_errors.append({"page_id": related, "error": str(exc)})

    active, superseded = [], []
    for row in records.values():
        fields = row["properties"]
        relation = fields.get("Superseded By", {})
        (superseded if relation.get("page_ids") or relation.get("has_more") else active).append(row)
    result.update({"active_candidates": active, "superseded_records": superseded})

    explicit = notion_id(governing_page) if governing_page else None
    if governing_page and not explicit:
        return result | {"status": "invalid_request", "error": "Use a Notion page ID or URL"}
    if not explicit and len(active) == 1 and term.casefold().strip() == (
        active[0]["properties"].get("Change") or ""
    ).casefold().strip():
        explicit = notion_id(active[0]["properties"].get("Page URL"))
    ruling = None
    if explicit:
        try:
            page, fields, blocks, complete = page_text(call, explicit)
            passages = matching(blocks, term) if term else blocks[:8]
            recorded_universe = fields.get("Universe") or explicit_label(blocks, "Universe")
            recorded_date = fields.get("In-world Date") or explicit_label(blocks, "In-world Date")
            ruling = {
                "url": page["url"], "passages": passages, "recorded_universe": recorded_universe,
                "recorded_in_world_date": recorded_date, "complete": complete,
                "scope_matches": (not universe or universe == recorded_universe)
                and (not in_world_date or in_world_date == recorded_date),
            }
        except (ProviderError, KeyError, ValueError, TypeError) as exc:
            source_errors.append({"page_id": explicit, "error": str(exc)})

    knowledge, knowledge_errors = [], []
    if term:
        for realm, identifier in KNOWLEDGE.items():
            try:
                page, _, blocks, complete = page_text(call, identifier)
                knowledge.append({
                    "ledger": realm, "url": page["url"], "complete": complete,
                    "passages": matching(blocks, term, actor),
                })
            except (ProviderError, KeyError, ValueError, TypeError) as exc:
                knowledge_errors.append({"page_id": identifier, "error": str(exc)})
    unresolved = any(row["properties"].get("Superseded By", {}).get("has_more") for row in records.values())
    candidate = active[0] if len(active) == 1 else None
    is_exact = bool(candidate) and term.casefold().strip() == (
        candidate["properties"].get("Change") or ""
    ).casefold().strip()
    if ruling and not ruling["recorded_in_world_date"] and is_exact:
        ruling["recorded_in_world_date"] = candidate["properties"].get("In-world Date")
        ruling["scope_matches"] = (not universe or universe == ruling["recorded_universe"]) and (
            not in_world_date or in_world_date == ruling["recorded_in_world_date"])
    controlling = (
        ruling if is_exact and ruling and ruling["passages"] and ruling["complete"]
        and ruling["scope_matches"] and not unresolved and not source_errors and not pending
        and not output.get("has_more") and explicit == notion_id(candidate["properties"].get("Page URL"))
        and not candidate["properties"].get("Open Item") else None
    )
    return result | {
        "determination": "controlling_source" if controlling else (
            "competing_candidates" if len(active) > 1 else "insufficient_evidence"),
        "controlling_ruling": controlling, "governing_page_evidence": ruling,
        "knowledge": knowledge,
        "knowledge_status": "source_passages" if any(k["passages"] for k in knowledge) else (
            "unavailable" if knowledge_errors and not knowledge else "unconfirmed"),
        "knowledge_errors": knowledge_errors,
        "source_errors": source_errors, "supersession_complete": not pending and not unresolved and not source_errors,
    }


def trigger_receipt(row, lane, clock, at, phase, gates, evidence, hypothetical):
    fields = properties(row)
    aliases = set(fields.get("Arc", []))
    fired_lanes = fields.get("Fired in lanes", [])
    state = fields.get("Status")
    requirements = {
        key: fields.get(key) for key in (
            "Check At", "Earliest", "Fires When", "Roll", "Backstop", "Backstop Date", "Gated By"
        )
    }
    signature = hashlib.sha256(repr((lane, row["last_edited_time"], requirements)).encode()).hexdigest()
    return {
        "id": row["id"], "url": row["url"], "trigger": fields["Trigger"],
        "source": fields.get("Source"), "source_status": state, "outcome": fields.get("Then"),
        "clock": fields.get("Clock"), "requirements": requirements, "evidence_version": signature,
        "unlocks": fields.get("Unlocks", {}).get("page_ids", []),
    } | trigger_status(
        row["id"], fields, aliases, fired_lanes, lane, clock, at, phase, gates, evidence, signature, hypothetical
    )


def trigger_status(identifier, fields, aliases, fired_lanes, lane, clock, at, phase, gates,
                   evidence, signature, hypothetical):
    if fields.get("Status") == "Retired":
        return {"status": "retired"}
    if lane not in aliases and aliases != {"Cross-arc"}:
        return {"status": "read_only", "reason": "Trigger is assigned to another lane"}
    trigger_clock = fields.get("Clock")
    if trigger_clock not in {clock, "Session count"}:
        return {"status": "read_only", "reason": "Trigger uses a different clock"}
    if lane in fired_lanes or fields.get("Status") == "Fired":
        fired = str(fields.get("Fired log") or "")
        when, now = firing_key(fields, lane, clock), date_key(at, clock)
        return {"status": "firing_date_unconfirmed" if not when or not now else (
                    "recorded_fired" if when <= now else "firing_after_scene"),
                "fired_log": fired}
    if fields.get("Status") not in {"Armed", "Gated"}:
        return {"status": "needs_evidence", "reason": "Unrecognized trigger status"}
    if trigger_clock != clock:
        return {"status": "needs_evidence", "reason": "Supply the session-count clock separately"}
    relation = fields.get("Gated By", {})
    dependencies = relation.get("page_ids", [])
    missing = [dep for dep in dependencies if not gate_reached(gates.get(dep), lane, clock, at)]
    if missing or relation.get("has_more") or (fields.get("Status") == "Gated" and not dependencies):
        return {"status": "waiting", "reason": "Predecessors need same-lane, on-clock firing evidence",
                "waiting_on": missing, "dependencies_incomplete": relation.get("has_more", False)}
    if fields.get("Check At") and phase not in fields["Check At"]:
        return {"status": "waiting", "reason": "Outside the recorded check phase"}
    now = date_key(at, clock)
    boundary = fields.get("Earliest")
    earliest = date_key(boundary, clock)
    if earliest and now and now < earliest:
        return {"status": "waiting", "reason": "Before the earliest recorded date"}
    if boundary and (not now or not earliest):
        return {"status": "needs_evidence", "reason": "Earliest date needs clock reconciliation"}
    backstop = date_key(fields.get("Backstop Date"), clock)
    if now and backstop and now > backstop and fields.get("Backstop"):
        return {"status": "hypothetically_eligible" if hypothetical else "backstop_due",
                "basis": "dated backstop", "outcome": fields["Backstop"]}
    if fields.get("Backstop Date") and not backstop:
        unparsed_backstop = fields["Backstop Date"]
    else:
        unparsed_backstop = None
    scheduled = date_key(fields.get("Fires When"), clock) if fields.get("Kind") == "Date" else None
    if scheduled and now:
        if now >= scheduled:
            return {"status": "hypothetically_eligible" if hypothetical else "eligible", "basis": "exact date"}
        return {"status": "waiting", "reason": "Before the scheduled date"}
    votes = evidence.get(identifier, {})
    if votes.get("version") == signature and votes.get("satisfied") is True and (
        hypothetical or str(votes.get("source") or "").startswith("https://")
    ):
        return {"status": "hypothetically_eligible" if hypothetical else "eligible",
                "basis": "caller-attested condition, including any roll or choice",
                "condition_evidence": votes.get("source")}
    return {"status": "needs_evidence", "reason": "Supply evidence for the recorded condition and any roll or choice",
            "backstop_to_reconcile": unparsed_backstop}


def firing_key(fields, lane, clock):
    if not fields or fields.get("Clock") != clock:
        return None
    for line in str(fields.get("Fired log") or "").splitlines():
        parts = [part.strip() for part in line.split("·")]
        if len(parts) == 3 and parts[0] == lane:
            when = date_key(parts[2], clock)
            if when is not None:
                return when
    return None


def gate_reached(fields, lane, clock, at):
    when, now = firing_key(fields, lane, clock), date_key(at, clock)
    return when is not None and now is not None and when <= now


def check_triggers(call, lane, at, phase="On event", evidence=None, hypothetical=False, clock=None,
                   assumed_fired=None, event_query=None):
    from .gm_tools import ProviderError

    if lane not in CLOCKS or clock not in {None, "Session count", CLOCKS[lane]}:
        return {"status": "invalid_request", "error": "Choose a registered lane and its clock"}
    clock = clock or CLOCKS[lane]
    if date_key(at, clock) is None:
        return {"status": "invalid_request", "error": "Supply the exact scene date or integer clock value"}
    if assumed_fired and not hypothetical:
        return {"status": "invalid_request", "error": "Assumed firings require hypothetical mode"}
    if evidence is not None and any(not isinstance(vote, dict) for vote in evidence.values()):
        return {"status": "invalid_request", "error": "Evidence must be keyed by trigger page ID"}
    lanes = [lane, "Cross-arc"] + (["Arik"] if lane.startswith("Arik–") else [])
    scope = [{"property": "Arc", "multi_select": {"contains": value}} for value in lanes]
    try:
        rows, complete = query_rows(
            call, TRIGGERS, {"filter": {"and": [
                {"or": scope}, {"property": "Status", "select": {"does_not_equal": "Retired"}},
            ]}}
        )
        gates = {row["id"]: properties(row) for row in rows}
        required = {dep for field in gates.values() for dep in field.get("Gated By", {}).get("page_ids", [])}
        unread = []
        for dep in sorted(required - set(gates)):
            try:
                gates[dep] = properties(call(f"/pages/{page_id(dep)}"))
            except (ProviderError, ValueError, KeyError, TypeError):
                unread.append(dep)
        assumed = {page_id(identifier) for identifier in assumed_fired or []}
        if assumed - set(gates):
            raise ValueError("Supply only known trigger page IDs as hypothetical dependencies")
        gates.update({identifier: gates[identifier] | {"Clock": clock, "Fired log": f"{lane} · hypothetical · {at}"}
                      for identifier in assumed})
        if event_query:
            query_terms = set(re.findall(r"\w+", event_query.casefold()))
            rows = [row for row in rows if query_terms <= set(re.findall(
                r"\w+", " ".join(str(gates.get(row["id"], {}).get(key) or "") for key in
                                  ("Trigger", "Fires When", "Then", "Notes", "Backstop")).casefold()
            ))]
        reports = [trigger_receipt(row, lane, clock, at, phase, gates, evidence or {}, hypothetical)
                   for row in rows]
    except (ProviderError, ValueError, KeyError, TypeError) as exc:
        return {"status": "unavailable", "error": str(exc), "source": TRIGGER_URL}
    return {
        "status": "checked", "source": TRIGGER_URL, "lane": lane, "clock": clock, "at": at,
        "phase": phase, "hypothetical": hypothetical, "complete": complete and not unread,
        "event_query": event_query, "assumed_fired": sorted(assumed),
        "unread_dependencies": unread, "triggers": reports,
    }


def preview_atiesh(call, sockets, same_tenday=None):
    from .gm_tools import ProviderError

    allowed = {"major_arcane", "major_mind", "relic"}
    if set(sockets) - allowed:
        return {"status": "invalid_request", "allowed": sorted(allowed)}
    try:
        staff, _, passages, complete = page_text(call, ATIESH)
        book, _, candlekeep, prep_complete = page_text(call, CANDLEKEEP)
    except (ProviderError, ValueError, KeyError, TypeError) as exc:
        return {"status": "unavailable", "error": str(exc)}
    arcane = matching(passages, "Raven Form installation")
    mind = matching(candlekeep, "Major Mind Socket unlock")
    general = matching(passages, "one or more sockets")
    both = {"major_arcane", "major_mind"} <= set(sockets)
    return {
        "status": "hypothetical", "assumed_installed": sorted(set(sockets)),
        "assumed_same_tenday": same_tenday,
        "major_arcane": "assumed" if "major_arcane" in sockets else "requires Hall of Cinders channel-stone",
        "major_mind": "assumed" if "major_mind" in sockets else "requires Candlekeep Restricted Vault procedure",
        "raven_form": (
            "eligible" if "major_arcane" in sockets and arcane else
            "needs_ruling_on_single_socket" if sockets else "sealed"
        ),
        "paired_operation": (
            "waiting_on_both_major_sockets" if not both else
            "same_tenday_required" if same_tenday is not True else
            "eligible" if mind else "source_evidence_missing"
        ),
        "evidence": (arcane + general + mind)[:16],
        "sources": [staff["url"], book["url"]], "complete": complete and prep_complete,
    }
