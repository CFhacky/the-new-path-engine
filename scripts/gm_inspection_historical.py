"""Reconstruct a frozen campaign checkpoint from bounded, cited records."""

from collections import defaultdict
from hashlib import sha256
import html
import re

from .gm_ordinary_writer import key, page_md
from .gm_s076_router import CLOCK as S076_CLOCK, CONTEXT as S076_CONTEXT
from .gm_table_evidence import evidence_digest, integer, object_fields, require, source_reference, text, validate_context


SECTIONS = {
    "sheet": {"sheet", "ruling", "checkpoint", "receipt"},
    "loadout": {"checkpoint", "played_record", "receipt"},
    "abilities": {"sheet", "ruling", "checkpoint", "played_record", "receipt"},
    "rulings": {"rule", "ruling", "receipt"},
}
ACCEPTED = {"accepted", "ratified", "closed", "already_closed", "recorded", "already_recorded"}
UNRESOLVED = {"proposed", "pending", "provisional", "superseded", "disputed"}
BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False}
S076_ROLES = ("sheet", "lane_router", "resume_card", "recovered_close")
S076_FIELDS = (
    ("level", r"\bLevel\s+(\d+)\s*,\s*for sessions dated before the Span"),
    ("xp", r"\b([\d,]+)\s+XP,\s+Monk"),
    ("monk_level", r"\bMonk\s+(\d+)"),
    ("hp_max", r"\bHP\s+(\d+)"),
    ("bab", r"\bBAB\s+(\+?\d+)"),
    ("tempest_attack", r"\bTempest\s+(\+?\d+)"),
    ("stunning_fist_max", r"\bStunning Fist\s+(\d+)"),
    ("ki_max", r"\bki\s+(\d+)"),
    ("ac", r"\bAC\s+(\d+)"),
    ("will", r"\bWill\s+(\+?\d+)"),
)


def _field_names(value):
    require(isinstance(value, list) and 0 < len(value) <= 200 and all(text(name) for name in value)
            and len(set(value)) == len(value), "Use a bounded list of distinct field names")
    return value


def _wanted(request):
    fields = request.get("required_fields", {})
    require(isinstance(fields, dict) and fields.keys() <= SECTIONS.keys(), "Unknown historical section")
    return {section: _field_names(keys) for section, keys in fields.items()}


def _record(raw, context, sources):
    object_fields(raw, ("id", "source", "clock", "at", "actor", "version", "status", "fields"),
                  ("through", "supersedes"))
    require(all(text(raw[name]) for name in ("id", "clock", "actor", "version")),
            "Pin the record ID, actor, clock and version")
    require(integer(raw["at"]) and integer(raw.get("through", raw["at"]), raw["at"]),
            "Record coverage requires an exact start and end on its native clock")
    require(raw["status"] in ACCEPTED | UNRESOLVED, "Unknown historical record status")
    fields = raw["fields"]
    require(isinstance(fields, dict) and fields and fields.keys() <= SECTIONS.keys(), "Unknown historical section")
    ref = source_reference(sources, raw["source"], context, require_context=True)
    for section, values in fields.items():
        require(isinstance(values, dict) and 0 < len(values) <= 200 and all(text(name) for name in values)
                and all(value is not None for value in values.values()), "Supply actual named field values")
        require(ref["kind"] in SECTIONS[section] | {"fixture"}, "Source type does not establish " + section)
    digest = evidence_digest(raw)
    require(digest == sources[raw["source"]].get("sha256"), "Historical record differs from its pinned receipt")
    supersedes = _field_names(raw["supersedes"]) if "supersedes" in raw else []
    require(raw["id"] not in supersedes, "A record cannot supersede itself")
    return raw | {"proof": ref | {"sha256": digest}, "supersedes": supersedes}


def _field_projection(rows, section, name):
    replaced = {identifier for row in rows for identifier in row["supersedes"]}
    current = [row for row in rows if row["id"] not in replaced]
    values = {evidence_digest(row["fields"][section][name]) for row in current}
    if len(values) != 1:
        return {"status": "conflict", "candidates": [
            {"record": row["id"], "value": row["fields"][section][name], "source": row["proof"]}
            for row in (current or rows)
        ]}
    return {"status": "confirmed", "value": current[0]["fields"][section][name], "proof": [
        {"record": row["id"], "version": row["version"], "at": row["at"], "source": row["proof"]}
        for row in current
    ]}


def _check_supersession(rows):
    checked = set()

    def visit(identifier, seen):
        require(identifier not in seen, "Historical supersession contains a cycle")
        if identifier not in checked:
            for previous in rows[identifier]["supersedes"]:
                if previous in rows:
                    visit(previous, seen | {identifier})
            checked.add(identifier)

    for identifier in rows:
        visit(identifier, set())


def inspect_historical_state(request: dict) -> dict:
    """Project a historical actor state from pinned sheet and accepted checkpoint records.

    Each record digest covers its exact JSON. An earlier record covers only its
    recorded interval. Sources must bind the requested universe, lane and
    checkpoint. Supply explicit supersession for overlapping competing values.
    """
    try:
        object_fields(request, ("context", "actor", "clock", "at", "sources", "records"), ("required_fields",))
        context, actor, clock, at = (validate_context(request["context"]), request["actor"],
                                     request["clock"], request["at"])
        require(text(actor) and text(clock) and integer(at), "Identify the actor and exact native clock tick")
        require(isinstance(request["records"], list) and len(request["records"]) <= 256,
                "Supply a bounded historical record list")
        wanted = _wanted(request)
        records = [_record(row, context, request["sources"]) for row in request["records"]]
        by_id = {row["id"]: row for row in records}
        require(len(records) == len(by_id), "Duplicate historical record ID")
        candidates = defaultdict(list)
        admissible = {}
        excluded = []
        for row in records:
            reason = None
            if row["actor"] != actor or row["clock"] != clock:
                reason = "different_actor_or_clock"
            elif row["at"] > at:
                reason = "after_checkpoint"
            elif row["status"] not in ACCEPTED:
                reason = "unconfirmed_record"
            elif row.get("through", row["at"]) < at:
                reason = "coverage_ended"
            if reason:
                excluded.append({"record": row["id"], "reason": reason})
                continue
            for identifier in row["supersedes"]:
                prior = by_id.get(identifier)
                require(prior is not None and (prior["actor"], prior["clock"]) == (actor, clock)
                        and prior["at"] <= row["at"], "Invalid historical supersession")
            admissible[row["id"]] = row
            for section, values in row["fields"].items():
                for name in values:
                    candidates[section, name].append(row)

        _check_supersession(admissible)
        state = {name: {} for name in SECTIONS}
        for (section, name), proofs in candidates.items():
            state[section][name] = _field_projection(proofs, section, name)
        for section, names in wanted.items():
            for name in names:
                state[section].setdefault(name, {"status": "unknown"})
        conflict = any(item["status"] == "conflict" for section in state.values() for item in section.values())
        covered = bool(wanted) and all(state[section][name]["status"] == "confirmed"
                                      for section, names in wanted.items() for name in names)
        return {"status": "conflict" if conflict else "reconstructed" if covered else "partial",
                "context": context, "actor": actor, "clock": clock, "at": at, "state": state,
                "requested_fields_covered": covered, "excluded_records": excluded,
                "coverage": "Explicit field claims in cited input; missing fields remain unknown.", **BOUNDARY}
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError) as exc:
        return {"status": "invalid_request", "reason": str(exc), **BOUNDARY}


def _notion_excerpt(raw, url):
    """Accept the native page body or exact, identified Notion excerpts."""
    if isinstance(raw, dict) and raw.get("complete_section") is True:
        require(set(raw) == {"url", "title", "text", "complete_section"}
                and key(raw["url"]) == key(url) and text(raw["title"]) and text(raw["text"]),
                "Use exact Notion excerpts from the requested page")
        return raw["text"]
    # Only relevant paragraphs are emitted in the projection. Keeping the raw
    # fetch path lets an authenticated local provider consume a whole sheet.
    return page_md(url, raw)


def _plain(line):
    return html.unescape(re.sub(r"<[^>]+>", "", line))


def _one_row(body, predicate, label):
    rows = [line for line in map(_plain, body.splitlines()) if predicate(line)]
    require(len(rows) == 1, "Missing or ambiguous " + label)
    return rows[0]


def _one_value(pattern, line):
    values = re.findall(pattern, line, re.I)
    require(len(values) == 1, "A checkpoint field needs exactly one attested value")
    return int(values[0].replace(",", ""))


def _notion_proof(url, locator, excerpt):
    return {"kind": "notion_excerpt", "url": url, "locator": locator, "excerpt": excerpt,
            "sha256": sha256(excerpt.encode()).hexdigest()}


def inspect_s076_historical_state(readbacks: dict, source_urls: dict) -> dict:
    """Bind Arik's exact frozen S076 profile from four existing Notion records.

    Expected page identities come from the trusted deployment, never from the
    readback. The projection preserves the distinction between current
    ratified checkpoint numbers and a historical played roll's exact inputs.
    """
    try:
        object_fields(readbacks, S076_ROLES)
        object_fields(source_urls, S076_ROLES)
        bodies = {role: _notion_excerpt(readbacks[role], source_urls[role]) for role in S076_ROLES}
        card = bodies["resume_card"]
        close = bodies["recovered_close"]
        face = _one_row(card, lambda line: "EXACT LIVE FREEZE" in line, "Avernus freeze")
        opening = ("Day 7 Hammer 1495 DR, midday Hell-cycle." in close
                   and "has not yet landed in played text" in close and "No debrief has occurred." in close)
        require(opening and "has not landed in played text" in face and "Skyreach" in face,
                "The S076 card and recovered close do not establish the same held debrief")
        sheet = _one_row(bodies["sheet"], lambda line: "for sessions dated before the Span" in line
                         and "Hell Day 7" in line and "Hammer 1495" in line, "ratified frozen Arik profile")
        lane = _one_row(bodies["lane_router"], lambda line: line.startswith("| Arik (Surface empire)")
                        and "S076" in line and "Hell Day 7" in line and "R1" in line, "Arik S076 lane ruling")
        values = {field: _one_value(pattern, sheet) for field, pattern in S076_FIELDS}
        require(values["xp"] == _one_value(r"\b([\d,]+)\s+XP", lane)
                and values["level"] == _one_value(r"\blevel\s+(\d+)", lane),
                "The ratified Arik sheet and S076 lane ruling disagree")
        received = _one_row(close, lambda line: line.strip() == "- Arik received the twin seal-stone.",
                            "accepted twin seal-stone custody")
        sheet_ref = _notion_proof(source_urls["sheet"], "At the table · level 18 / Hell Day 7", sheet)
        lane_ref = _notion_proof(source_urls["lane_router"], "The Lanes · Arik · R1", lane)
        close_ref = _notion_proof(source_urls["recovered_close"], "Treasury and item state", received)
        sheet_fields = {name: {"status": "confirmed", "value": value,
                               "proof": [sheet_ref, lane_ref] if name in {"xp", "level"} else [sheet_ref]}
                        for name, value in values.items()}
        for name in ("hp_current", "ki_remaining", "stunning_fist_remaining"):
            sheet_fields[name] = {"status": "unknown"}
        return {"status": "partial", "context": dict(S076_CONTEXT), "actor": "Arik", "clock": S076_CLOCK,
                "day": 7, "checkpoint": "Midday Hell-cycle aboard Skyreach Castle",
                "state": {"sheet": sheet_fields,
                          "loadout": {"twin_seal_stone_received": {"status": "confirmed", "value": True,
                                                                 "proof": [close_ref]},
                                      "complete_worn_loadout": {"status": "unknown"}},
                          "abilities": {"complete_repertoire": {"status": "unknown"}},
                          "rulings": {"R1": {"status": "confirmed", "value": "Level and XP at the frozen checkpoint",
                                             "proof": [lane_ref]}}},
                "freeze_proof": _notion_proof(source_urls["resume_card"], "EXACT LIVE FREEZE", face),
                "coverage": "Current ratified S076 profile and one accepted item receipt. Replay original played rolls using their recorded inputs.",
                **BOUNDARY}
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError) as exc:
        return {"status": "source_required", "reason": str(exc), **BOUNDARY}
