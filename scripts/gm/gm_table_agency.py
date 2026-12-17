"""Read-only player agency checks governed by the Play Contract, §§2 and 5."""

import re

from .gm_table_evidence import evidence_digest, source_reference, validate_context


END_MARKS = ".!?;\n"
VERBS = "accept|ask|book|close|draw|enter|follow|give|hand|leave|look|offer|open|pay|put|read|send|sign|sit|stay|take|tell|turn|wait|walk|write"
SINGLE_ACTION = re.compile(rf"I ({VERBS})(?: ([^\r\n]+))?", re.IGNORECASE)
COMPOUND_MARKER = re.compile(
    r"\b(and|or|if|unless|then|until|while|after|before|except|without|but|maybe|perhaps|would|might|could|not|intend|plan)\b",
    re.IGNORECASE,
)
NESTED_ACTION = re.compile(rf"\b(?:I|he|she|they|we|you) (?:{VERBS})\b", re.IGNORECASE)
ABBREVIATIONS = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs."}
DIRECT_SPEECH = re.compile(r'I (?:ask|say|tell)(?: [\w -]+)? (?:(?:"[^"“”]+")|(?:“[^"“”]+”))', re.IGNORECASE)
BOOKING = re.compile(r"I accept and book it under [^.,;!?¿¡\r\n]+", re.IGNORECASE)
CONDITION = re.compile(r"If ([^,]+),\s*(.+)", re.IGNORECASE)
ONE_BERTH = {"exactly one is open", "exactly one berth is open", "exactly one cradle is open"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _name(value):
    return _text(value) and value == value.strip() and all(
        char.isalnum() or char in " -'’" for char in value
    )


def _fields(record, required, optional=()):
    fields = set(required)
    return isinstance(record, dict) and fields <= record.keys() <= fields.union(optional)


def _in_scope(record, context):
    return validate_context(record["context"]) == context


def _clauses(text):
    """Return exact half-open source spans, without splitting quoted speech."""
    start, quote = 0, None
    for index, char in enumerate(text):
        if quote:
            if char == quote:
                quote = None
        elif char in '"“':
            quote = '"' if char == '"' else '”'
        elif char in END_MARKS and (char != "." or _ends_sentence(text, start, index)):
            yield from _span(text, start, index + 1)
            start = index + 1
    yield from _span(text, start, len(text))


def _ends_sentence(text, start, index):
    if index == len(text) - 1:
        return True
    if not text[index + 1].isspace():
        return False
    tail = text[start:index + 1].rsplit(maxsplit=1)
    return bool(tail and tail[-1].lower() not in ABBREVIATIONS)


def _span(text, start, end):
    raw = text[start:end]
    leading = len(raw) - len(raw.lstrip())
    meaning = raw.strip()
    if meaning:
        yield start + leading, start + leading + len(meaning), meaning


def _invalid(error):
    return {"status": "invalid_request", "error": error, "writes": 0}


def _clock(value):
    return type(value) is int and value >= 0


def _literal_action(text):
    body = text.removesuffix(".").rstrip()
    if DIRECT_SPEECH.fullmatch(body):
        return True
    if BOOKING.fullmatch(body):
        name = body.split(" ", 6)[-1]
        return not COMPOUND_MARKER.search(name) and not any(c in name for c in '"“”')
    if any(c in body for c in END_MARKS + '"“”,:()') or COMPOUND_MARKER.search(body):
        return False
    match = SINGLE_ACTION.fullmatch(body)
    if not match:
        return False
    return (not NESTED_ACTION.search(match[2])) if match[2] else match[1].lower() in {"accept", "wait"}


def _condition_observations(evidence, sources, context, at):
    observations = {}
    for row in evidence:
        if not _fields(row, ("id", "context", "source", "at", "condition", "available_count", "complete")):
            raise ValueError("condition evidence requires an exact condition, count, completeness, and source")
        if (not _text(row["id"]) or not _text(row["condition"]) or not _clock(row["at"])
                or not _clock(row["available_count"]) or type(row["complete"]) is not bool):
            raise ValueError("condition evidence fields have invalid values")
        if not _in_scope(row, context) or row["at"] != at:
            continue
        proof = source_reference(sources, row["source"], context, require_context=True)
        record = (row["condition"], row["available_count"], row["complete"], proof)
        if row["id"] in observations and observations[row["id"]] != record:
            raise ValueError("condition evidence ID has conflicting contents")
        observations[row["id"]] = record
    return observations


def _apply_condition(condition, observations):
    if condition.casefold() not in ONE_BERTH:
        return "unverified_condition", []
    rows = [(identity, count, source) for identity, (text, count, complete, source) in observations.items()
            if complete and text == condition]
    counts = {count for _, count, _ in rows}
    receipts = [{"id": identity, "available_count": count, "source": source}
                for identity, count, source in sorted(rows)]
    if len(counts) > 1:
        return "conflicting_condition", receipts
    if not counts:
        return "unverified_condition", []
    return ("condition_met" if counts == {1} else "condition_false"), receipts


def gate_player_declaration(request: dict) -> dict:
    """Check exact player wording and a comparable checkpoint without authorizing execution."""
    required = ("context", "sources", "at", "declaration_id", "declaration", "declaration_source")
    if not _fields(request, required, ("evidence", "stop_after")):
        return _invalid("provide the sourced declaration, its ID, and the checkpoint")
    declaration, at = request["declaration"], request["at"]
    evidence, stop_after = request.get("evidence", []), request.get("stop_after")
    if (not _text(declaration) or not _text(request["declaration_id"]) or not _clock(at)
            or not isinstance(evidence, list) or (stop_after is not None and not _text(stop_after))):
        return _invalid("invalid declaration text, clock, evidence, or stop clause")
    try:
        context = validate_context(request["context"])
        source = source_reference(request["sources"], request["declaration_source"], context)
        if source["kind"] != "player_message":
            raise ValueError("a declaration requires the original player message")
        observations = _condition_observations(evidence, request["sources"], context, at)
    except ValueError as exc:
        return _invalid(str(exc))

    clauses = list(_clauses(declaration))
    if stop_after is not None and sum(text == stop_after for _, _, text in clauses) != 1:
        return _invalid("the stop clause must uniquely match a complete, exact declaration clause")
    declaration_sha = evidence_digest([context, request["declaration_id"], source, declaration, stop_after])
    steps, reason, stop_offset = [], "return_to_player", None
    for start, end, text in clauses:
        step = {"id": evidence_digest([context, request["declaration_id"], start, end, text]),
                "start": start, "end": end, "clause": text}
        if stop_offset is not None:
            step["status"] = "held_after_stop"
        else:
            match = CONDITION.fullmatch(text)
            if match and _literal_action(match[2]):
                finding, proofs = _apply_condition(match[1], observations)
                step.update(status="conditional", action=match[2], condition=match[1],
                            finding=finding, evidence=proofs)
                if finding != "condition_met":
                    stop_offset, reason = start, finding
            elif _literal_action(text):
                step.update(status="explicit", action=text)
            else:
                step["status"] = "held_unparsed"
                stop_offset, reason = start, "ambiguous_or_unparsed"
            if text == stop_after and stop_offset is None:
                stop_offset, reason = end, "requested_stop"
        steps.append(step)
    status = "ready" if reason in {"return_to_player", "requested_stop"} else "held"
    result = {"status": status, "writes": 0, "context": context, "at": at,
              "declaration_id": request["declaration_id"], "declaration_sha256": declaration_sha,
              "source": source, "steps": steps, "stop_reason": reason,
              "stop_offset": stop_offset if stop_offset is not None else len(declaration)}
    return result | {"receipt_sha256": evidence_digest(result)}


def _knowledge_records(evidence, sources, context, actor, at):
    records = {}
    for row in evidence:
        required = ("id", "context", "source", "acquired_at", "actor", "topic", "basis", "fact")
        if not _fields(row, required, ("informant",)):
            raise ValueError("knowledge evidence requires a dated actor, topic, basis, fact, and source")
        if row["actor"] != actor or row["basis"] == "gm_only" or not _in_scope(row, context):
            continue
        if not _clock(row["acquired_at"]):
            raise ValueError("knowledge acquisition time is invalid")
        if row["acquired_at"] > at:
            continue
        kind, informant = row["basis"], row.get("informant")
        if (kind not in ("firsthand", "report") or any(not _text(row[key]) for key in ("id", "topic", "fact"))
                or (kind == "report" and not _name(informant)) or (kind == "firsthand" and informant is not None)
                or any(char in row["fact"] for char in END_MARKS)):
            raise ValueError("knowledge evidence needs a single lexical fact and a valid basis")
        receipt = source_reference(sources, row["source"], context, require_context=True)
        wording = (f"{actor} observed {row['fact']}." if kind == "firsthand"
                   else f"{informant} told {actor} that {row['fact']}.")
        record = {"id": row["id"], "topic": row["topic"], "basis": kind, "fact": row["fact"],
                  "wording": wording, "acquired_at": row["acquired_at"], "source": receipt}
        if row["id"] in records and record != records[row["id"]]:
            raise ValueError("knowledge evidence ID has conflicting contents")
        records[row["id"]] = record
    return records


def check_player_knowledge(request: dict) -> dict:
    """Audit each sentence against demonstrated access, without returning withheld wording."""
    if not _fields(request, ("context", "sources", "at", "actor", "draft", "evidence")):
        return _invalid("provide the draft, actor, clock, and checkpoint evidence")
    actor, at, draft, evidence = (request[key] for key in ("actor", "at", "draft", "evidence"))
    if not _name(actor) or not _clock(at) or not _text(draft) or not isinstance(evidence, list):
        return _invalid("invalid viewpoint, clock, draft, or evidence")
    try:
        context = validate_context(request["context"])
        records = _knowledge_records(evidence, request["sources"], context, actor, at)
    except ValueError as exc:
        return _invalid(str(exc))

    claims, topics = {}, {}
    for record in records.values():
        claims.setdefault(record["wording"], []).append(record)
        topics.setdefault(record["topic"], set()).add(record["fact"])
    coverage = []
    for start, end, text in _clauses(draft):
        row = {"start": start, "end": end, "status": "unsupported"}
        matches = claims.get(text, [])
        if matches:
            conflict = any(len(topics[record["topic"]]) > 1 for record in matches)
            if conflict and any(record["basis"] == "firsthand" for record in matches):
                row["status"] = "conflict"
            else:
                row.update(status="supported", wording=text, disputed=conflict,
                           sources=[{key: record[key] for key in ("id", "basis", "acquired_at", "source")}
                                    for record in sorted(matches, key=lambda record: record["id"])])
        coverage.append(row)
    supported = all(row["status"] == "supported" for row in coverage)
    return {"status": "supported" if supported else "revise_draft", "writes": 0,
            "context": context, "at": at, "actor": actor, "coverage": coverage,
            "player_safe_draft": draft if supported else None}
