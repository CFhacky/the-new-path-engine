"""Bind hosted legacy inspection inputs to original structured evidence."""

import json
import re

from .gm_table_evidence import evidence_digest


LEGACY_TYPED_MODULES = frozenset({"interrupts", "world", "objects", "planning", "historical"})
EVIDENCE_FORMAT = "gm-inspection-evidence-v1"
CONTROLLING_RECORDS = {
    "inspect_reaction_windows": "event",
    "inspect_artifact_custody": "artifact",
    "inspect_intelligent_item": "item",
    "inspect_oath_bargain": "agreement",
    "inspect_attribution": "incident",
    "inspect_expedition_site": "state",
    "inspect_access_permissions": "policy",
    "inspect_advancement": "opening",
    "compare_hypothetical_branches": "snapshot",
}


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Original evidence contains duplicate fields")
    return fields


def opened_json_record(excerpt):
    """Read one complete original JSON value with optional Markdown fencing."""
    if not isinstance(excerpt, str):
        return None
    body = excerpt.strip()
    block = re.fullmatch(r"```(?:json)?[ \t]*\n(.*)\n```", body, flags=re.DOTALL | re.IGNORECASE)
    try:
        return json.loads(block[1] if block else body, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        return None


def _matches_record(original, expected):
    # JSON types matter. Python equates false/0 and true/1.
    try:
        return evidence_digest(original) == evidence_digest(expected)
    except (ValueError, TypeError, RecursionError):
        return False


def _historical_records(inputs, bindings):
    records = inputs.get("records")
    sources = inputs["sources"]
    if (not isinstance(records, list) or not records
            or any(not isinstance(row, dict) or not isinstance(row.get("source"), str) for row in records)):
        return False
    if {row["source"] for row in records} != sources.keys():
        return False
    for row in records:
        source = row["source"]
        expected = evidence_digest(row)
        original = opened_json_record(bindings.get(source))
        stored_digest = {"format": EVIDENCE_FORMAT, "inspection": "inspect_historical_state",
                         "context": inputs["context"], "record_sha256": expected}
        if (sources[source].get("sha256") != expected
                or not (_matches_record(original, row) or _matches_record(original, stored_digest))):
            return False
    return True


def _controlling_sources(name, inputs):
    if name in CONTROLLING_RECORDS:
        record = inputs.get(CONTROLLING_RECORDS[name])
        rows = [record]
    elif name == "inspect_persistent_effects":
        clocks = inputs.get("clocks")
        rows = clocks.values() if isinstance(clocks, dict) else ()
    else:
        records = inputs.get("records")
        rows = records if isinstance(records, list) else ()
    return list(dict.fromkeys(row["source"] for row in rows
                             if isinstance(row, dict) and isinstance(row.get("source"), str)))


def attest_legacy_inspection(name, inputs, bindings):
    """Verify exact typed evidence against readbacks already accepted by the router.

    Historical state can use its existing individual record digests. The other
    legacy tools need a scoped request packet or its digest in a controlling
    source. A checkpoint record must identify its operation and facts. A
    matching phrase by itself does not prove the inputs or their coverage.
    """
    if name == "inspect_historical_state" and _historical_records(inputs, bindings):
        return []
    anchors = _controlling_sources(name, inputs)
    header = {"format": EVIDENCE_FORMAT, "inspection": name, "context": inputs["context"]}
    digest = header | {"input_sha256": evidence_digest(inputs)}
    packet = header | {"request": inputs}
    for source in anchors:
        original = opened_json_record(bindings.get(source))
        if _matches_record(original, digest) or _matches_record(original, packet):
            return []
    return [{"source_id": source, "binding": "Original typed inspection records or a scoped exact request digest"}
            for source in (anchors or [None])]
