"""Read the current Arik recovery checkpoint and prepare its GM-only debrief."""

from collections import Counter
from html import unescape
import re

from .gm_catalog import norm
from .gm_evidence import date_key, trigger_status
from .gm_table_agency import check_player_knowledge
from .gm_table_evidence import evidence_digest
from .gm_workflow_skills import SURFACE_MASTER, load_workflow_skills


CONTEXT = {"universe": "Universe 2", "lane": "Arik–Hell", "id": "S076"}
CLOCK = "Hell Day"
OPEN_PHASE = "Session open"
AT_CHECKPOINT = re.compile(r"\b(?:s\s*076|skyreach|avernus|arik hell)\b")
RECOVERY_INTENT = re.compile(
    r"\b(?:resume|recover(?:y)?|recap|debrief|next\s+(?:scene|beat)|where\s+(?:are|were|did)\s+we)\b",
)
ARIK_RECOVERY = re.compile(r"\b(?:held|checkpoint|triggers?|can speak for|landing)\b", re.I)
OTHER_LANE = re.compile(r"\b(?:s\s*(?!076\b)\d{3}|shi\s*van|span\s+(?:lane|roc)|"
                        r"arik\s+(?:(?:in|on)\s+)?(?:the\s+)?(?:span|surface)|"
                        r"jormun|drazekh|three\s+teeth|u1|universe\s+1)\b")
LOCAL_RESUME = re.compile(r"\b(?:next\s+(?:scene|beat)|where\s+(?:are|were|did)\s+we)\b")
MARKUP = re.compile(r"<[^>]+>")
NUMBERED = re.compile(r"^(?:\d+[.)]\s+|[-*]\s+)")
FUTURE_ROLL = re.compile(r"\bfrom\s+Hell\s+Day\s+(\d+)\b", re.I)
DEFERRED_RECEIPT_FIELDS = ("Subject", "Status", "Trigger Condition", "Result", "Session Resolved", "url")


def matches_s076_recovery(request: str) -> bool:
    """Recognize a request about the recovery without a tool name or a task ID."""
    if not isinstance(request, str) or not request.strip() or len(request) > 4000:
        return False
    wording = norm(request)
    if OTHER_LANE.search(wording):
        return False
    if AT_CHECKPOINT.search(wording):
        return bool(RECOVERY_INTENT.search(wording) or ARIK_RECOVERY.search(wording))
    if re.search(r"\bwaterdeep\b", wording):
        return False
    return bool(LOCAL_RESUME.search(wording)
                or (re.search(r"\barik\b", wording) and (RECOVERY_INTENT.search(wording) or ARIK_RECOVERY.search(wording))))


def _plain(value):
    return unescape(MARKUP.sub("", value)).strip() if isinstance(value, str) else ""


def _label(value):
    return norm(NUMBERED.sub("", _plain(value).lstrip("# ")))


def _sections(page):
    """Keep authoritative headings and the exact text of their ordered blocks."""
    if page.get("blocks"):
        rows = ((_plain(block.get("heading")), _plain(block.get("text")), block.get("url") or page["url"])
                for block in page["blocks"])
    else:
        heading = ""
        parsed = []
        for line in page.get("text", "").splitlines():
            body = _plain(line)
            if re.match(r"^#{1,6}\s+", body):
                heading = body.lstrip("# ")
                body = heading
            parsed.append((heading, body, page["url"]))
        rows = iter(parsed)
    sections = {}
    for heading, body, source in rows:
        if not body:
            continue
        section = sections.setdefault(heading, {"heading": heading, "label": _label(heading),
                                               "source": source, "entries": []})
        if body != heading:
            section["entries"].append(NUMBERED.sub("", body))
    return list(sections.values())


def _section(sections, label):
    return next((section for section in sections if section["label"] == label), None)


def _only_page(pages, predicate, purpose):
    matches = {page["url"]: page for page in pages.values() if predicate(_label(page.get("title")))}
    if len(matches) != 1:
        raise ValueError(f"The current resume route does not identify one {purpose}.")
    return next(iter(matches.values()))


def _freeze(bundle):
    pages = bundle["pages"]
    card = pages.get("lane") or _only_page(pages, lambda title: title.startswith("arik avernus "), "Avernus card")
    boot = _only_page(pages, lambda title: "post s076 recovery boot" in title, "S076 recovery boot")
    close = _only_page(pages, lambda title: "arik session s076 recovered canon close" in title, "S076 recovered close")
    boot_sections, close_sections = _sections(boot), _sections(close)
    opening = _section(close_sections, "exact next opening state")
    mode = _section(boot_sections, "mode a continue s076 before formal close")
    boundary = _section(boot_sections, "exact scene boundary")
    if not opening or not mode or not boundary:
        raise ValueError("The recovered close and boot no longer establish the Mode A boundary.")
    card_text = _plain(card.get("text")) or "\n".join(_plain(block.get("text")) for block in card.get("blocks", []))
    recorded = " ".join(opening["entries"])
    scoped = " ".join([card_text, *opening["entries"], *boundary["entries"]])
    day = re.search(r"\bDay\s+(\d+)\s+(\w+\s+\d{4}\s+DR)\s*,\s*([^.;\n]+)", recorded, re.I)
    card_day = re.search(r"\bDay\s+(\d+)\s+(\w+\s+\d{4}\s+DR)\b", _plain(card.get("title")), re.I)
    mode_text = " ".join(mode["entries"])
    if (not day or not card_day or [x.casefold() for x in day.groups()[:2]] != [x.casefold() for x in card_day.groups()]
            or not re.search(r"\binbound\b.*?\bnot\s+(?:yet\s+)?landed\b", scoped, re.I | re.S)
            or not re.search(r"\bno\s+debrief\s+has\s+occurred\b", recorded, re.I)
            or not re.search(r"\bdo not rerun phase 0\b", mode_text, re.I)
            or not re.search(r"\bdo not advance the date\b", mode_text, re.I)):
        raise ValueError("The live card and recovered opening no longer agree on the frozen S076 state.")
    return {"status": "frozen", "mode": "A", "day": int(day[1]), "clock": CLOCK,
            "at": day.group(0), "opening_state": opening["entries"], "boundary": boundary["entries"],
            "phase_zero_rerun": False, "time_advance": False,
            "sources": {"resume_card": card["url"], "recovery_boot": boot["url"], "recovered_close": close["url"]}}, boot_sections, close_sections


def _between(sections, start, stop):
    lower = next((i for i, section in enumerate(sections) if section["label"] == start), None)
    upper = next((i for i, section in enumerate(sections) if section["label"] == stop), None)
    if lower is None or upper is None or upper <= lower + 1:
        raise ValueError(f"The recovered close has no usable {start}.")
    return sections[lower + 1:upper]


def _roles(sections):
    rows = _between(sections, "character npc and organization deltas", "knowledge and dramatic irony state at the stop")
    roles = []
    for row in rows:
        if not row["entries"]:
            continue
        actors = [name for name in re.split(r"\s+(?:and|/)\s+", row["heading"])
                  if name and not name.casefold().endswith(" force")]
        prefixes = tuple(_label(actor) + " " for actor in actors)
        shared = [entry for entry in row["entries"] if not _label(entry).startswith(prefixes)]
        for actor in actors:
            own = [entry for entry in row["entries"] if _label(entry).startswith(_label(actor) + " ")]
            roles.append({"actor": actor, "role_heading": row["heading"],
                          "recorded_role_and_state": own + shared, "source": row["source"]})
    return roles


def _knowledge(sections, close_url, day):
    rows = _between(sections, "knowledge and dramatic irony state at the stop", "threat and clock deltas")
    entries = {row["label"]: row for row in rows}
    known = entries.get("arik knows")
    withheld = entries.get("arik does not yet know in played text")
    if not known or not withheld or not known["entries"] or not withheld["entries"]:
        raise ValueError("The recovered close does not separate witnessed scene material from Arik's knowledge.")
    if set(map(_label, known["entries"])) & set(map(_label, withheld["entries"])):
        raise ValueError("The recovered close gives conflicting knowledge boundaries.")

    # Audit disclosure of the exact held propositions with the installed checker.
    # Reading a GM source supplies no in-world access or delivery to the character.
    audit = check_player_knowledge({"context": CONTEXT, "sources": {"close": {
        "kind": "checkpoint", "url": close_url, "locator": withheld["heading"], "context": CONTEXT,
    }}, "actor": "Arik", "at": day,
        "draft": "\n".join(f"Arik observed {item.rstrip('.!?;')}." for item in withheld["entries"]),
        "evidence": [],
    })
    if audit["status"] != "revise_draft" or audit["player_safe_draft"] is not None:
        raise ValueError("Player knowledge boundaries could not be verified.")
    return {"arik_knows": known["entries"], "not_yet_delivered_to_arik": withheld["entries"],
            "witness_records": [row for row in rows if row is not known and row is not withheld],
            "sources": {"known": known["source"], "withheld": withheld["source"]},
            "disclosure_audit": audit}


def _trigger_fields(row):
    # Provider-derived rows use full Notion field labels. Relation adapters may
    # expose plain lists or the native page_ids/read-completeness envelope.
    fields = dict(row)
    for key in ("Gated By", "Unlocks"):
        if isinstance(fields.get(key), list):
            fields[key] = {"page_ids": fields[key], "has_more": False}
    return fields


def _trigger_day(fields):
    explicit = date_key(fields.get("Earliest"), CLOCK)
    if explicit:
        return explicit[0]
    if match := FUTURE_ROLL.search(_plain(fields.get("Roll"))):
        return int(match[1])
    fires_when = _plain(fields.get("Fires When"))
    if match := re.match(r"(?:about\s+)?Hell\s+Day\s+(\d+)\b", fires_when, re.I):
        return int(match[1])
    return None


def _triggers(rows, day):
    lane = CONTEXT["lane"]
    gates = {row.get("page_id", row["id"]): _trigger_fields(row) for row in rows}
    groups, counts = {}, Counter()
    for row in rows:
        page_id = row.get("page_id", row["id"])
        fields = gates[page_id]
        aliases = set(fields.get("Arc") or [])
        fired_lanes = fields.get("Fired in lanes") or []
        source_status = fields.get("Status")
        clock = fields.get("Clock")
        scope = (lane in aliases or aliases == {"Cross-arc"}) and clock in {CLOCK, "Session count"}
        if source_status == "Armed" and lane not in fired_lanes:
            counts["armed"] += 1
            counts["may_fire" if scope else "context_only"] += 1
        phase = OPEN_PHASE
        verdict = trigger_status(page_id, fields, aliases, fired_lanes, lane, CLOCK, day, phase, gates, {}, None, False)
        title = _plain(fields["Trigger"])
        title_key = _label(title)
        earliest_day = _trigger_day(fields) if clock == CLOCK else None
        if not scope:
            group = "other_lane_or_clock"
        elif lane in fired_lanes:
            group = "recorded_in_lane"
        elif source_status == "Gated":
            group = "gated"
        elif source_status == "Armed" and re.search(r"\blands?\b", title_key) and "debrief" in title_key:
            group = "frozen_opening"
        elif source_status == "Armed" and earliest_day is not None and earliest_day > day:
            group = "later_hell_day"
        elif source_status == "Armed" and "Session close" in (fields.get("Check At") or []):
            group = "at_lawful_close"
        elif source_status == "Armed" and "overdue" in title_key:
            group = "held_for_lawful_open"
        elif source_status == "Armed" and OPEN_PHASE in (fields.get("Check At") or []):
            group = "review_at_lawful_open"
        else:
            group = "condition_pending"
        report = {"id": fields.get("userDefined:ID") or fields.get("ID") or row["id"],
                  "title": title, "url": row["url"], "status": source_status, "clock": clock,
                  "condition": fields.get("Fires When"), "check_at": fields.get("Check At"),
                  "earliest_day": earliest_day, "backstop": fields.get("Backstop Date"),
                  "recorded_firing": fields.get("Fired log") if lane in fired_lanes else None,
                  "gated_by": (fields.get("Gated By") or {}).get("page_ids", []),
                  "unlocks": (fields.get("Unlocks") or {}).get("page_ids", []), "check": verdict["status"]}
        if group != "other_lane_or_clock":
            groups.setdefault(group, []).append(report)
    if len(groups.get("frozen_opening", ())) != 1:
        raise ValueError("The live Trigger Register does not show one armed landing and debrief boundary.")
    # Rows that cannot alter this recovery beat remain accounted for without
    # flooding the GM transcript with every other pending condition.
    summary_groups = ("condition_pending", "review_at_lawful_open")
    summarized = {name: {"count": len(reports), "ids": [report["id"] for report in reports]}
                  for name in summary_groups if (reports := groups.pop(name, []))}
    opening = groups.pop("frozen_opening")[0]
    return {"counts": {name: counts[name] for name in ("armed", "may_fire", "context_only")},
            "frozen_opening": opening, "groups": groups, "summary_groups": summarized}


def _skill_receipt(load_skill):
    selected = load_workflow_skills("resume", SURFACE_MASTER, "arik-north", {}, load_skill)
    files = [{"skill": skill["skill"], "revision": skill.get("revision"), "files": [
        {key: file[key] for key in ("path", "url", "sha256") if key in file} for file in skill.get("files", [])
    ]} for skill in selected["skills"] if isinstance(skill, dict) and skill.get("skill")]
    return {"complete": selected["complete"], "skills": files, "errors": selected["errors"]}


def _receipt(result):
    frozen = {"writes": 0, "time_advanced": False, "rolls": 0, "played": False, "scope": "gm_only"}
    report = result | frozen
    return report | {"receipt_sha256": evidence_digest(report)}


def _source_method(reads):
    methods = sorted({row["method"] for row in reads if row.get("method")})
    if any(method.startswith("Project Notion") for method in methods):
        return "project_notion_readback", methods, "validate_project_notion_readback"
    if methods == ["Notion API"]:
        return "service_notion_api", methods, "read_s076_sources"
    return "provider_readback", methods, "read_s076_sources"


def route_s076_recovery(request: str, *, read_sources, load_skill) -> dict:
    """Pull and check the live recovery record without playing or assigning anything."""
    if not matches_s076_recovery(request):
        return _receipt({"status": "outside_scope", "reason": "The request does not identify an Arik recovery check."})
    try:
        live = read_sources()
        if not live.get("complete"):
            return _receipt({"status": "source_required", "context": CONTEXT,
                             "reads": live.get("reads", []), "errors": live.get("errors", [])})
        freeze, boot, close = _freeze(live)
        skills = _skill_receipt(load_skill)
        if not skills["complete"]:
            return _receipt({"status": "skill_required", "context": CONTEXT, "freeze": freeze, "skills": skills})
        trigger_report = _triggers(live["trigger_rows"], freeze["day"])
        roles = _roles(close)
        knowledge = _knowledge(close, freeze["sources"]["recovered_close"], freeze["day"])
        scenes = _between(close, "played events", "bound mechanical results")
        checks = _section(close, "bound mechanical results")
        protections = _section(boot, "prohibitions")
        reads = live.get("reads", [])
        evidence_input, source_methods, read_tool = _source_method(reads)
        # The recovery preserves deferred inputs and settled results. Formulae
        # for future rolls stay in their linked ledger until a lawful check.
        deferred = [{key: row[key] for key in DEFERRED_RECEIPT_FIELDS if row.get(key) is not None}
                    for row in live.get("deferred_rows", [])]
        return _receipt({
            "status": "prepared", "context": CONTEXT, "freeze": freeze, "skills": skills,
            "reads": reads, "evidence_input": evidence_input, "source_methods": source_methods,
            "trigger_report": trigger_report,
            "deferred_dice": deferred, "npc_roles": roles,
            "events_played": scenes, "bound_mechanics": checks, "knowledge": knowledge,
            "protections": protections["entries"] if protections else [],
            "tools_run": [read_tool, "load_gm_skill", "trigger_status", "check_player_knowledge"],
            "next_action": "Prepare the landing and debrief from these records. Keep this request read-only.",
        })
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt({"status": "source_required", "context": CONTEXT, "reason": str(exc)})
