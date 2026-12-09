"""Bounded, short-lived in-memory source assembly for read-only recovery."""

from copy import deepcopy
import json
import re
import secrets
import threading
import time

from .deferred_dice import DD_SOURCE
from .gm_evidence import TRIGGERS, TRIGGER_URL
from .gm_s076_sources import (
    SourceError, _label, _links, _needs_link, _page_key, _project_page,
    _project_trigger_row, _recovery_scope, _sql_rows, _unwrap, required_s076_project_reads,
)
from .gm_table_evidence import evidence_digest
from .gm_workflow_sources import PAGES


LIVE_SCOPE = "universe-2-readonly"
PAGE_ROLES = ("campaign_router", "lane_router", "resume_router", "knowledge_propagation", "recordkeeping")
MAX_COLLECTIONS = 8
MAX_BYTES = 1_048_576
MAX_BATCH_PARTS = 3
MAX_BATCH_CHARACTERS = 100_000
MAX_BATCH_BYTES = 128_000
MAX_LAST_ERROR_BYTES = 8_192
TTL_SECONDS = 20 * 60
COMPLETED_TTL_SECONDS = 10 * 60
SKILL_PAGE_CHARACTERS = 18_000
REPORT_MAX_CHARACTERS = 18_000
BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False, "scope": "gm_only"}


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _receipt(value):
    result = value | BOUNDARY
    result.pop("receipt_sha256", None)
    return result | {"receipt_sha256": evidence_digest(result)}


def _skill_manifest(prepared):
    manifest, files, offset = [], [], 0
    for skill in prepared["skills"]["skills"]:
        for file in skill["files"]:
            content = file["content"]
            record = {key: file[key] for key in ("path", "url", "git_blob_sha", "sha256")}
            record.update(skill=skill["skill"], revision=skill.get("revision"), characters=len(content),
                          stream_start=offset, stream_end=offset + len(content))
            manifest.append(record)
            files.append(content)
            offset += len(content)
    return manifest, files, offset


def source_shape(value, exc=None):
    """Describe malformed connector envelopes without returning their private text."""
    result = {"input_type": type(value).__name__}
    if isinstance(value, dict):
        result["top_level_keys"] = [str(key)[:80] for key in list(value)[:24]]
        if "structuredContent" in value:
            result["structured_content_type"] = type(value["structuredContent"]).__name__
        if isinstance(value.get("text"), str):
            result["text_length"] = len(value["text"])
        if isinstance(value.get("content"), list):
            result["content_blocks"] = [{
                "type": (block.get("type") if isinstance(block.get("type"), str)
                         and block.get("type") in {"text", "image", "audio", "resource", "resource_link"}
                         else "unknown") if isinstance(block, dict) else type(block).__name__,
                "text_length": len(block.get("text", "")) if isinstance(block, dict)
                               and isinstance(block.get("text", ""), str) else None,
            } for block in value["content"][:12]]
    if exc is not None:
        result["error_class"] = type(exc).__name__
        if isinstance(exc, json.JSONDecodeError):
            result.update(json_line=exc.lineno, json_column=exc.colno)
    return result


def _page_task(role, url):
    return {"role": role, "kind": "page", "url": url,
            "read": "Fetch this one page with the project's authorized Notion connector.",
            "submit_as": ["pages", url],
            "preserve": "Send its complete original fetch object. Do not shorten or reconstruct it."}


def _plan(packet):
    tasks = [_page_task(role, PAGES[role]) for role in PAGE_ROLES]
    parsed = {url: _project_page(url, raw) for url, raw in packet["pages"].items()}
    resume = parsed.get(PAGES["resume_router"])
    card_url = None
    if resume:
        cards = _links(resume, lambda _block, item: item.get("kind") == "child_page"
                       and (_label(item.get("label")) + " ").startswith("arik avernus "))
        if len(cards) != 1:
            raise SourceError("The complete Resume Router must identify one Arik Avernus child.")
        card_url = next(iter(cards))
        tasks.append(_page_task("avernus_card", card_url))
    card = parsed.get(card_url)
    if card:
        snapshots = _links(card, lambda block, _item: _label(block["text"]).startswith("snapshot authority "))
        for role, marker in (("recovery_boot", "post s076 recovery boot"),
                             ("s076_record", "session s076")):
            matches = [url for url, item in snapshots.items() if marker in _label(item.get("label"))
                       and (role != "s076_record" or "recovered canon close" in _label(item.get("label")))]
            if len(matches) != 1:
                raise SourceError("The complete recovery card must identify its original boot and recovered close.")
            tasks.append(_page_task(role, matches[0]))
    contract = required_s076_project_reads()
    for field, role in (("triggers", "trigger_register"), ("deferred", "deferred_dice")):
        arguments = {key: contract[role][key] for key in ("mode", "query", "params", "data_source_urls")}
        tasks.append({"role": role, "kind": "query", "submit_as": [field],
                      "tool": "query_data_sources", "tool_arguments": {"data": arguments},
                      "read": "Complete any schema fetch required by the Notion connector, then call query_data_sources "
                              "with these exact tool_arguments. Await its completed result before forwarding it; "
                              "query arguments or an in-progress response are not source readback.",
                      "preserve": "Send the complete original SQL result, including all rows and completeness fields."})
    return tasks, parsed


class RecoveryCollections:
    """Opaque tokens bind one exact request to a bounded collection on one server."""

    def __init__(self, *, clock=time.monotonic, max_collections=MAX_COLLECTIONS,
                 max_bytes=MAX_BYTES, ttl=TTL_SECONDS, completed_ttl=COMPLETED_TTL_SECONDS):
        self.clock, self.max_collections, self.max_bytes = clock, max_collections, max_bytes
        self.ttl, self.completed_ttl = ttl, completed_ttl
        self._entries = {}
        self._lock = threading.RLock()

    def close(self):
        with self._lock:
            for entry in self._entries.values():
                entry["timer"].cancel()
                entry["packet"] = entry["result"] = entry["request"] = entry["last_error"] = None
                entry.get("delivered_pages", set()).clear()
            self._entries.clear()

    def _expire(self, token, entry):
        with self._lock:
            if self._entries.get(token) is entry:
                self._entries.pop(token)
                entry["packet"] = entry["result"] = entry["request"] = entry["last_error"] = None
                entry.get("delivered_pages", set()).clear()

    def _schedule(self, token, entry):
        if timer := entry.get("timer"):
            timer.cancel()
        timer = threading.Timer(max(0, entry["expires"] - self.clock()), self._expire, (token, entry))
        timer.daemon = True
        entry["timer"] = timer
        timer.start()

    def _prune(self):
        for token, entry in list(self._entries.items()):
            if entry["expires"] <= self.clock():
                entry["timer"].cancel()
                self._entries.pop(token)
                entry["packet"] = entry["result"] = entry["request"] = entry["last_error"] = None
                entry.get("delivered_pages", set()).clear()

    def _delivery(self, entry, total):
        delivered = entry.get("delivered_pages", set())
        count = sum(min(SKILL_PAGE_CHARACTERS, total - cursor) for cursor in delivered)
        missing = next((cursor for cursor in range(0, total, SKILL_PAGE_CHARACTERS) if cursor not in delivered), None)
        return {"total_characters": total, "delivered_characters": count,
                "all_text_delivered": count == total, "next_skill_cursor": missing,
                "host_read_or_application_verified": False}

    def _prepared_report(self, token, entry, prepared):
        manifest, _files, total = _skill_manifest(prepared)
        triggers = prepared["trigger_report"]
        report = {
            "status": "prepared_report", "preparation_status": "prepared",
            "prepared_receipt_sha256": prepared["receipt_sha256"],
            "projection": "Compact source-backed projection; the full canonical receipt is unchanged. "
                          "Skill bodies are loaded in the service, but delivery does not prove the host read or applied them.",
            "context": prepared["context"], "freeze": prepared["freeze"],
            "first_scene_requirements": prepared["first_scene_requirements"],
            "npc_roles": prepared["npc_roles"], "protections": prepared["protections"],
            "knowledge": {key: prepared["knowledge"][key] for key in
                          ("arik_knows", "not_yet_delivered_to_arik", "sources")},
            "events_played": [{"heading": section["heading"], "source": section["source"],
                               "entry_count": len(section["entries"])} for section in prepared["events_played"]],
            "bound_mechanics": prepared["bound_mechanics"],
            "trigger_report": {
                "counts": triggers["counts"], "count_semantics": triggers["count_semantics"],
                "execute_authority": False, "mode_a_frozen": True,
                "frozen_opening": triggers["frozen_opening"], "summary_groups": triggers["summary_groups"],
                "groups": {group: [{key: row[key] for key in
                                    ("id", "title", "url", "status", "earliest_day", "gated_by", "unlocks")
                                    if row.get(key) not in (None, [], "")}
                                   for row in rows] for group, rows in triggers["groups"].items()},
            },
            "deferred": {"held_count": len(prepared["deferred_dice"]),
                         "context_only": prepared["deferred_context_only"], "result_applies": False,
                         "source": next(row["url"] for row in prepared["reads"] if row["role"] == "deferred_dice")},
            "storage_routes": {"authority": prepared["storage_routes"]["authority"],
                               "routes": [{"record_kind": route["record_kind"],
                                           "destinations": [dest["url"] for dest in route["destinations"]]}
                                          for route in prepared["storage_routes"]["routes"]],
                               "trigger_field_override": prepared["storage_routes"]["trigger_field_override"],
                               "writes_authorized": False},
            "source_authority": {key: prepared["source_authority"][key] for key in ("precedence", "carryover_rule")},
            "source_reads": [{"role": row["role"], "url": row["url"]} for row in prepared["reads"]],
            "skill_manifest": manifest, "skill_bodies_loaded_in_service": True,
            "skill_delivery": self._delivery(entry, total), "next_skill_cursor": self._delivery(entry, total)["next_skill_cursor"],
            "next_call": {"tool": "route_campaign_recovery", "arguments": {
                "scope": entry["scope"], "request": entry["request"],
                "source_readback": {"recovery_id": token, "skill_cursor": self._delivery(entry, total)["next_skill_cursor"]},
            }} if self._delivery(entry, total)["next_skill_cursor"] is not None else None,
            "omitted_detail": ["Full source-page procedure bodies", "Played-event subsection bodies",
                               "Detailed deferred rows", "Skill content (available through skill_cursor)"],
            "next_step": "All original skill text has been delivered. Read every delivered content segment "
                         "in full, not only counts or hashes, and apply those original instructions before "
                         "using this preparation. Delivery does not certify reading or application. "
                         "This projection authorizes no campaign action.",
        }
        # Bound projection size without truncating a source sentence or pretending
        # that omitted detail is the complete canonical result.
        if len(_encode(_receipt(report)).decode("utf-8")) > REPORT_MAX_CHARACTERS:
            report["trigger_report"]["groups"] = {group: [{key: row[key] for key in
                                                  ("id", "title", "status", "gated_by", "unlocks")
                                                  if row.get(key) not in (None, [], "")} for row in rows]
                                                  for group, rows in triggers["groups"].items()}
            report["omitted_detail"].append("Secondary trigger dates and row URLs; names, dispositions and gates are retained")
        if len(_encode(_receipt(report)).decode("utf-8")) > REPORT_MAX_CHARACTERS:
            return _receipt({"status": "prepared_report", "preparation_status": "prepared",
                             "prepared_receipt_sha256": prepared["receipt_sha256"], "context": prepared["context"],
                             "freeze": prepared["freeze"], "knowledge": report["knowledge"],
                             "npc_roles": prepared["npc_roles"],
                             "first_scene_requirements": prepared["first_scene_requirements"],
                             "skill_manifest": manifest, "skill_delivery": self._delivery(entry, total),
                             "next_skill_cursor": self._delivery(entry, total)["next_skill_cursor"],
                             "source_reads": report["source_reads"],
                             "next_call": report["next_call"],
                             "projection": "This bounded index omits the large scene report. Original sources are linked; "
                                           "the unchanged full canonical receipt remains available for explicit diagnostic reading.",
                             "next_step": report["next_step"]})
        return _receipt(report)

    def _skill_text(self, token, entry, prepared, cursor=None, *, advance=False):
        manifest, files, total = _skill_manifest(prepared)
        if advance:
            cursor = self._delivery(entry, total)["next_skill_cursor"]
        if not (advance and cursor is None) and (
                not isinstance(cursor, int) or isinstance(cursor, bool) or cursor < 0 or cursor >= total
                or cursor % SKILL_PAGE_CHARACTERS):
            return _receipt({"status": "invalid_request", "error": "invalid_skill_cursor"})
        end = min(total, cursor + SKILL_PAGE_CHARACTERS) if cursor is not None else None
        segments = []
        if cursor is not None:
            for record, content in zip(manifest, files):
                first, last = max(cursor, record["stream_start"]), min(end, record["stream_end"])
                if first < last:
                    start_offset, end_offset = first - record["stream_start"], last - record["stream_start"]
                    segments.append(record | {"start_offset": start_offset, "end_offset": end_offset,
                                               "content": content[start_offset:end_offset]})
            entry.setdefault("delivered_pages", set()).add(cursor)
        delivery = self._delivery(entry, total)
        result = {"status": "prepared" if delivery["all_text_delivered"] else "reading_skills",
                  "source_preparation_status": "prepared", "workflow_complete": delivery["all_text_delivered"],
                  "recovery_id": token, "prepared_receipt_sha256": prepared["receipt_sha256"],
                  "cursor": cursor, "end_cursor": end, "characters": end - cursor if cursor is not None else 0,
                  "segments": segments, **delivery, "next_cursor": delivery["next_skill_cursor"],
                  "next_call": {"tool": "route_campaign_recovery", "arguments": {
                      "scope": entry["scope"], "request": entry["request"],
                      "source_readback": {"recovery_id": token, "skill_cursor": delivery["next_skill_cursor"]},
                  }} if delivery["next_skill_cursor"] is not None else None,
                  "next_step": "Read every content segment in this reply in full, not only counts or hashes. "
                               "Execute next_call in this turn while workflow_complete is false; source preparation "
                               "alone is not a completed workflow. Apply all original skill instructions before "
                               "using the terminal report. Delivery coverage does not certify host reading or application."}
        if delivery["all_text_delivered"]:
            result["report"] = self._prepared_report(token, entry, prepared)
        return _receipt(result)

    def _progress(self, token, entry):
        tasks, _ = _plan(entry["packet"])
        present = lambda task: (task["url"] in entry["packet"]["pages"] if task["kind"] == "page"
                                else task["submit_as"][0] in entry["packet"])
        remaining = [task for task in tasks if not present(task)]
        received = [{key: task[key] for key in ("role", "kind", "url") if key in task}
                    for task in tasks if present(task)]
        known_roles = {task["role"] for task in tasks}
        result = {
            "status": "collecting_sources", "recovery_id": token, "complete": False,
            "received": received, "received_count": len(received), "required_count": 10,
            "remaining_reads": remaining, "next_read": remaining[0] if remaining else None,
            "next_reads": remaining[:2],
            "pending_linked_roles": [role for role in ("avernus_card", "recovery_boot", "s076_record")
                                     if role not in known_roles],
            "source_bytes": entry["bytes"], "max_source_bytes": self.max_bytes,
            "batch_limits": {"parts": MAX_BATCH_PARTS, "characters": MAX_BATCH_CHARACTERS,
                             "utf8_bytes": MAX_BATCH_BYTES, "atomic": True},
            "code_mode_delivery": {
                "applies_if": "You call tools through functions.exec code mode.",
                "procedure": "Display only one skill-text reply per execution. Decode its connector envelope "
                             "once and emit every original segments[].content unchanged, with file/offset "
                             "and continuation metadata. Do not also print the raw envelope or combine full "
                             "replies in one output. The final source submission automatically includes the "
                             "first page, so use this handling for that call too. No large output-budget "
                             "override or persistent local storage is required.",
                "continue": "Read every segment in the current reply before executing its exact next_call. "
                            "If output truncates, retry its explicit skill_cursor; emitted coverage alone "
                            "does not prove the text was read.",
            },
            "expires_in_seconds": max(0, int(entry["expires"] - self.clock())),
            "submission": {"recovery_id": token,
                           "parts": "Add original results in pages:{exact_url:original_fetch,...}, triggers:original_SQL "
                                    "and/or deferred:original_SQL inside source_readback. At most three original parts per call."},
            "next_call": {"tool": "route_campaign_recovery",
                          "arguments": {"scope": entry["scope"], "request": entry["request"],
                                        "source_readback": {"recovery_id": token}},
                          "add_original_result_at": remaining[0]["submit_as"] if remaining else None,
                          "add_original_results_at": [task["submit_as"] for task in remaining[:2]]},
            "after_prepared": {"tool": "route_campaign_recovery", "arguments": {
                "scope": entry["scope"], "request": entry["request"],
                "source_readback": {"recovery_id": token},
            }, "purpose": "The final source submission automatically returns the first original skill-text tranche. "
                           "Read every segment in full and execute its next_call until workflow_complete is true. "
                           "Only the final tranche includes the terminal report. This token-only call continues "
                           "the first tranche not yet emitted; no separate compact-report call is needed. "
                           "If a reply was truncated or lost, retry its explicit skill_cursor instead of treating "
                           "service delivery coverage as reading. Source preparation alone does not complete the workflow."},
            "next_step": "Read next_reads now and submit their complete original results together with recovery_id. "
                         "One part also works. Stay within batch_limits; split oversized batches without shortening any source. "
                         "Do not copy previously collected sources again. Continue in this turn until prepared. "
                         "A collecting_sources receipt has not validated the complete source chain and authorizes no play.",
        }
        if entry.get("last_error"):
            result["last_error"] = deepcopy(entry["last_error"])
        return _receipt(result)

    def _remember_error(self, entry, error):
        encoded = _encode(error)
        if len(encoded) > MAX_LAST_ERROR_BYTES:
            error = {key: error[key] for key in ("error", "role", "source_url", "readback_path", "reason") if key in error}
            error["diagnostics_truncated"] = True
        entry["last_error"] = deepcopy(error)

    def start(self, scope, request):
        if scope != LIVE_SCOPE:
            return _receipt({"status": "not_configured"})
        with self._lock:
            self._prune()
            if len(self._entries) >= self.max_collections:
                return _receipt({"status": "source_required", "error": "recovery_collection_limit",
                                 "next_step": "Finish an existing collection or retry after its expiry; no campaign action is authorized."})
            token = secrets.token_urlsafe(32)
            packet = {"pages": {}}
            entry = {"scope": scope, "request": request, "packet": packet, "bytes": len(_encode(packet)),
                     "expires": self.clock() + self.ttl, "processing": False, "result": None, "last_error": None}
            self._entries[token] = entry
            self._schedule(token, entry)
            return self._progress(token, entry)

    def _part_error(self, token, entry, task, value, exc, *, code="invalid_source_part"):
        result = self._progress(token, entry)
        result["next_call"]["add_original_result_at"] = task.get("submit_as")
        result["next_call"]["add_original_results_at"] = [task.get("submit_as")]
        repair = {"action": "resubmit_one_original_result", "role": task.get("role", "source_part"),
                  "readback_path": task.get("submit_as"), "diagnostics": source_shape(value, exc),
                  "reason": str(exc) if isinstance(exc, SourceError) else "The original connector result does not match the required structure.",
                  "expected_shape": (
                      "Unmodified structuredContent when present, or the original {url,title,text,metadata} fetch. "
                      "id may be absent; if present it must match the page. The complete text must retain its "
                      "matching embedded <page url> body. content[0].text must be the serialized complete JSON "
                      "object, not only Markdown. Never add an invented id."
                      if task.get("kind") == "page" else
                      "The original SQL result or its unmodified structuredContent, containing the complete "
                      "results array, exact data_source_ids and has_more:false. Never shorten the rows.")}
        if task.get("url"):
            repair["source_url"] = task["url"]
        if isinstance(exc, SourceError) and exc.repair:
            repair.update(exc.repair)
        self._remember_error(entry, {"error": code, **{key: repair[key] for key in (
            "role", "source_role", "source_url", "readback_path", "locator", "required_link_target",
            "reason", "expected_shape", "diagnostics") if key in repair}})
        result["last_error"] = deepcopy(entry["last_error"])
        return _receipt(result | {"error": code, "batch_committed": False, "repair_required": {
            "repairs": [repair],
            "retry": {"tool": "route_campaign_recovery", "scope": entry["scope"], "request": entry["request"],
                      "source_readback": {"recovery_id": token}, "same_turn": True},
            "preserve": "All previously accepted parts remain in private memory. Submit only the repaired original result.",
        }, "next_read": task, "next_reads": [task],
            "next_step": "Fetch this named source again and submit its complete original result as the single "
                         "part with this recovery_id. Do not invent missing content or repeat accepted sources. "
                         "If the complete original source itself still fails validation, report that precise blocker."})

    def _batch_error(self, token, entry, parts, index, value, exc, *, code="invalid_source_part"):
        task = parts[index][1]
        result = self._part_error(token, entry, task, value, exc, code=code)
        result["failed_part_index"] = index + 1
        result["rejected_batch"] = [{"role": item[1]["role"], "readback_path": item[1]["submit_as"]}
                                    for item in parts]
        self._remember_error(entry, entry["last_error"] | {"failed_part_index": index + 1,
                                                          "rejected_batch": result["rejected_batch"]})
        result["last_error"] = deepcopy(entry["last_error"])
        result["repair_required"]["preserve"] = (
            "Previously accepted sources remain unchanged. This entire batch was rejected: none of its parts "
            "were retained. After correcting the bad part, resubmit the original parts from this batch when requested.")
        if code in {"batch_part_limit", "batch_size_limit"}:
            result["next_step"] = ("Split this batch into smaller groups of the existing original results. "
                                   "No part from this batch was accepted. Do not refetch, shorten, summarize, "
                                   "or drop source rows to fit the limit.")
        return _receipt(result)

    def submit(self, scope, request, submission, *, finish):
        if scope != LIVE_SCOPE:
            return _receipt({"status": "not_configured"})
        token = submission.get("recovery_id")
        if not isinstance(token, str) or not 20 <= len(token) <= 128:
            return _receipt({"status": "invalid_request", "error": "invalid_recovery_id"})
        with self._lock:
            self._prune()
            entry = self._entries.get(token)
            if entry is None:
                return _receipt({"status": "source_required", "error": "expired_or_unknown_recovery",
                                 "next_step": "Start a new collection with source_readback:{start_collection:true} and this same request."})
            if (entry["scope"], entry["request"]) != (scope, request):
                return _receipt({"status": "invalid_request", "error": "recovery_token_mismatch"})
            if entry["result"] is not None:
                if {"read_prepared_report", "skill_cursor", "read_full_prepared"} & submission.keys():
                    if set(submission) == {"recovery_id", "read_full_prepared"} and submission["read_full_prepared"] is True:
                        return json.loads(entry["result"])
                    if set(submission) == {"recovery_id", "read_prepared_report"} and submission["read_prepared_report"] is True:
                        return self._skill_text(token, entry, json.loads(entry["result"]), advance=True)
                    if set(submission) == {"recovery_id", "skill_cursor"}:
                        return self._skill_text(token, entry, json.loads(entry["result"]), submission["skill_cursor"])
                    return _receipt({"status": "invalid_request", "error": "invalid_prepared_read"})
                try:
                    identical_retry = evidence_digest(submission) == entry.get("last_submission_digest")
                except (TypeError, ValueError, RecursionError):
                    identical_retry = False
                if set(submission) != {"recovery_id"} and not identical_retry:
                    return _receipt({"status": "invalid_request", "error": "completed_recovery_is_immutable",
                                     "next_step": "Retry with only recovery_id to continue this workflow, or start a new collection."})
                return self._skill_text(token, entry, json.loads(entry["result"]), advance=True)
            if entry["processing"]:
                return _receipt({"status": "collecting_sources", "recovery_id": token, "validation_pending": True,
                                 "next_step": "The complete source validation is in progress; retry this recovery_id without another part."})
            if {"read_prepared_report", "skill_cursor", "read_full_prepared"} & submission.keys():
                return _receipt({"status": "invalid_request", "error": "prepared_report_not_ready"})
            fields = set(submission) - {"recovery_id"}
            if not fields:
                progress = self._progress(token, entry)
                if progress["remaining_reads"] or progress["pending_linked_roles"]:
                    return progress
                # A failed final source/skill validation retains the assembly.
                # A token-only retry can revalidate it without recopying sources.
                path = entry["last_part"]
                value = (entry["packet"]["pages"][path[1]] if path[0] == "pages"
                         else entry["packet"][path[0]])
                submission = {"recovery_id": token, path[0]: {path[1]: value} if path[0] == "pages" else value}
                fields = {path[0]}
            tasks, _ = _plan(entry["packet"])
            default_task = next((task for task in tasks if (task["kind"] == "page"
                                     and task["url"] not in entry["packet"]["pages"])
                                     or (task["kind"] == "query" and task["submit_as"][0] not in entry["packet"])), tasks[0])
            if not fields <= {"pages", "triggers", "deferred"}:
                return self._part_error(token, entry, default_task, submission, ValueError(), code="invalid_source_fields")
            parts, page_keys = [], set()
            if "pages" in fields:
                pages = submission["pages"]
                if not isinstance(pages, dict) or (not pages and not fields & {"triggers", "deferred"}):
                    return self._part_error(token, entry, default_task, pages, ValueError(), code="original_page_map_required")
                for url, value in pages.items():
                    key = _page_key(url)
                    if key in page_keys:
                        return self._part_error(token, entry, default_task, pages, ValueError(), code="duplicate_page_in_batch")
                    page_keys.add(key)
                    task = next((item for item in tasks if item["kind"] == "page" and _page_key(item["url"]) == key), None)
                    if task is None:
                        return self._part_error(token, entry, default_task, value, ValueError(), code="page_not_in_current_source_chain")
                    parts.append(("pages", task, value))
            for field in ("triggers", "deferred"):
                if field in fields:
                    parts.append((field, next(item for item in tasks if item["submit_as"] == [field]), submission[field]))
            if len(parts) > MAX_BATCH_PARTS:
                return self._batch_error(token, entry, parts, 0, submission, ValueError(), code="batch_part_limit")
            try:
                serialized = _encode(submission)
                if len(serialized) > MAX_BATCH_BYTES or len(serialized.decode("utf-8")) > MAX_BATCH_CHARACTERS:
                    return self._batch_error(token, entry, parts, 0, submission, ValueError(), code="batch_size_limit")
            except (ValueError, TypeError, RecursionError) as exc:
                return self._batch_error(token, entry, parts, 0, submission, exc)
            candidate = deepcopy(entry["packet"])
            for index, (field, task, value) in enumerate(parts):
                try:
                    # Commit no batch part until every original result validates.
                    original = json.loads(_encode(value))
                    if field == "pages":
                        candidate["pages"][task["url"]] = original
                    else:
                        candidate[field] = original
                    size = len(_encode(candidate))
                    if size > self.max_bytes:
                        return self._batch_error(token, entry, parts, index, value, ValueError(), code="recovery_byte_limit")
                    if field == "pages":
                        doc = _unwrap(original)
                        if "complete_section" in doc:
                            raise SourceError("Staged collection requires an original fetch, not a complete_section excerpt.")
                        page = _project_page(task["url"], original)
                        if task["role"] == "campaign_router":
                            _needs_link(page, PAGES["lane_router"], "Campaign Lane Router", locator="The New Path")
                        if task["role"] == "lane_router":
                            _needs_link(page, PAGES["resume_router"], "Campaign Resume Router", locator="Exact-freeze resume surface")
                            _needs_link(page, TRIGGER_URL, "Trigger Register", locator="Trigger Register")
                        _, parsed = _plan(candidate)
                        if task["role"] == "avernus_card" and PAGES["lane_router"] in parsed:
                            _recovery_scope(parsed[PAGES["lane_router"]], page)
                    elif field == "triggers":
                        rows = [_project_trigger_row(row) for row in _sql_rows(original, TRIGGERS)]
                        if not rows or len({row["id"] for row in rows}) != len(rows):
                            raise SourceError("The complete trigger query must contain unique rows.")
                    else:
                        rows = _sql_rows(original, DD_SOURCE)
                        if not rows or any(not _page_key(row.get("url")) or not isinstance(row.get("Status"), str)
                                           or not re.match(r"^arik\b", str(row.get("Subject", "")), re.I)
                                           for row in rows):
                            raise SourceError("The complete deferred query must contain identified rows with original status text.")
                        if len({_page_key(row["url"]) for row in rows}) != len(rows):
                            raise SourceError("The complete deferred query must contain unique rows.")
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
                    return self._batch_error(token, entry, parts, index, value, exc)
            entry["packet"], entry["bytes"] = candidate, size
            entry["last_error"] = None
            entry["last_part"] = task["submit_as"]
            entry["last_submission_digest"] = evidence_digest(submission)
            progress = self._progress(token, entry)
            if progress["remaining_reads"] or progress["pending_linked_roles"]:
                return _receipt(progress | {"batch_committed": True, "accepted_parts": len(parts)})
            entry["processing"] = True
            packet = deepcopy(candidate)

        # Skill loading may use authenticated network reads. Do not hold the
        # collection lock while validating/loading this independent request.
        try:
            result = finish(packet)
        except Exception:
            result = _receipt({"status": "source_required", "error": "recovery_validation_unavailable"})
        with self._lock:
            if self._entries.get(token) is not entry or entry["expires"] <= self.clock():
                return _receipt({"status": "source_required", "error": "recovery_expired_during_validation"})
            entry["processing"] = False
            if result.get("status") == "prepared":
                encoded = _encode(result)
                if len(encoded) > self.max_bytes:
                    return _receipt({"status": "source_required", "error": "recovery_result_byte_limit"})
                entry["packet"] = None
                entry["bytes"] = len(encoded)
                entry["result"] = encoded
                entry["delivered_pages"] = set()
                entry["expires"] = min(entry["expires"], self.clock() + self.completed_ttl)
                self._schedule(token, entry)
                return self._skill_text(token, entry, result, 0)
            # Keep accepted inputs for a targeted retry; never turn incomplete
            # validation or missing skill content into a prepared receipt.
            result = result | {"recovery_id": token,
                               "next_step": "The complete assembly did not validate. Preserve collected sources; "
                                            "submit only a specifically repaired original part with recovery_id. "
                                            "Do not play or treat this as prepared."}
            repair = result.get("repair_required")
            if isinstance(repair, dict) and isinstance(repair.get("retry"), dict):
                repair["retry"]["source_readback"] = {"recovery_id": token}
                repair["preserve"] = "All accepted parts remain in private memory; submit only the repaired part."
            return _receipt(result)


DEFAULT_COLLECTIONS = RecoveryCollections()
