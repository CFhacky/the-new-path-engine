"""Bounded, short-lived in-memory source assembly for read-only recovery."""

from copy import deepcopy
import json
import re
import secrets
import threading
import time
from uuid import UUID

from .deferred_dice import DD_SOURCE
from .gm_evidence import TRIGGERS, TRIGGER_URL
from .gm_s076_sources import (
    SourceError, _label, _links, _needs_link, _original_page_id, _page_key, _project_page,
    _project_trigger_row, _recovery_scope, _sql_rows, _unwrap, required_s076_project_reads,
)
from .gm_table_evidence import evidence_digest
from .gm_workflow_sources import PAGES


LIVE_SCOPE = "universe-2-readonly"
PAGE_ROLES = ("campaign_router", "lane_router", "resume_router", "knowledge_propagation", "recordkeeping")
MAX_COLLECTIONS = 8
MAX_BYTES = 1_048_576
TTL_SECONDS = 20 * 60
COMPLETED_TTL_SECONDS = 5 * 60
BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False, "scope": "gm_only"}


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _receipt(value):
    result = value | BOUNDARY
    result.pop("receipt_sha256", None)
    return result | {"receipt_sha256": evidence_digest(result)}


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
        tasks.append({"role": role, "kind": "query", "submit_as": [field],
                      "query": contract[role], "preserve": "Send the complete original SQL result, including all rows and completeness fields."})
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
                entry["packet"] = entry["result"] = entry["request"] = None
            self._entries.clear()

    def _expire(self, token, entry):
        with self._lock:
            if self._entries.get(token) is entry:
                self._entries.pop(token)
                entry["packet"] = entry["result"] = entry["request"] = None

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
                entry["packet"] = entry["result"] = entry["request"] = None

    def _progress(self, token, entry):
        tasks, _ = _plan(entry["packet"])
        present = lambda task: (task["url"] in entry["packet"]["pages"] if task["kind"] == "page"
                                else task["submit_as"][0] in entry["packet"])
        remaining = [task for task in tasks if not present(task)]
        received = [{key: task[key] for key in ("role", "kind", "url") if key in task}
                    for task in tasks if present(task)]
        known_roles = {task["role"] for task in tasks}
        return _receipt({
            "status": "collecting_sources", "recovery_id": token, "complete": False,
            "received": received, "received_count": len(received), "required_count": 10,
            "remaining_reads": remaining, "next_read": remaining[0] if remaining else None,
            "pending_linked_roles": [role for role in ("avernus_card", "recovery_boot", "s076_record")
                                     if role not in known_roles],
            "source_bytes": entry["bytes"], "max_source_bytes": self.max_bytes,
            "expires_in_seconds": max(0, int(entry["expires"] - self.clock())),
            "submission": {"recovery_id": token,
                           "one_part": "Add exactly one pages:{exact_url:original_fetch} OR triggers:original_SQL "
                                       "OR deferred:original_SQL field inside source_readback."},
            "next_call": {"tool": "route_campaign_recovery",
                          "arguments": {"scope": entry["scope"], "request": entry["request"],
                                        "source_readback": {"recovery_id": token}},
                          "add_original_result_at": remaining[0]["submit_as"] if remaining else None},
            "next_step": "Read next_read now and submit only that one original result with recovery_id. "
                         "Do not copy previously collected sources again. Continue in this turn until prepared. "
                         "A collecting_sources receipt has not validated the complete source chain and authorizes no play.",
        })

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
                     "expires": self.clock() + self.ttl, "processing": False, "result": None}
            self._entries[token] = entry
            self._schedule(token, entry)
            return self._progress(token, entry)

    def _part_error(self, token, entry, task, value, exc, *, code="invalid_source_part"):
        result = self._progress(token, entry)
        result["next_call"]["add_original_result_at"] = task.get("submit_as")
        repair = {"action": "resubmit_one_original_result", "role": task.get("role", "source_part"),
                  "readback_path": task.get("submit_as"), "diagnostics": source_shape(value, exc),
                  "reason": str(exc) if isinstance(exc, SourceError) else "The original connector result does not match the required structure.",
                  "expected_shape": (
                      "Unmodified structuredContent when present, or the original {id,url,title,text,metadata} "
                      "fetch object. content[0].text must be the serialized complete JSON object, not only Markdown."
                      if task.get("kind") == "page" else
                      "The original SQL result or its unmodified structuredContent, containing the complete "
                      "results array, exact data_source_ids and has_more:false. Never shorten the rows.")}
        if task.get("url"):
            repair["source_url"] = task["url"]
        if isinstance(exc, SourceError) and exc.repair:
            repair.update(exc.repair)
        return _receipt(result | {"error": code, "repair_required": {
            "repairs": [repair],
            "retry": {"tool": "route_campaign_recovery", "scope": entry["scope"], "request": entry["request"],
                      "source_readback": {"recovery_id": token}, "same_turn": True},
            "preserve": "All previously accepted parts remain in private memory. Submit only the repaired original result.",
        }, "next_read": task,
            "next_step": "Fetch this named source again and submit its complete original result as the single "
                         "part with this recovery_id. Do not invent missing content or repeat accepted sources. "
                         "If the complete original source itself still fails validation, report that precise blocker."})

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
                try:
                    identical_retry = evidence_digest(submission) == entry.get("last_submission_digest")
                except (TypeError, ValueError, RecursionError):
                    identical_retry = False
                if set(submission) != {"recovery_id"} and not identical_retry:
                    return _receipt({"status": "invalid_request", "error": "completed_recovery_is_immutable",
                                     "next_step": "Retry with only recovery_id to receive the completed receipt, or start a new collection."})
                return json.loads(entry["result"])
            if entry["processing"]:
                return _receipt({"status": "collecting_sources", "recovery_id": token, "validation_pending": True,
                                 "next_step": "The complete source validation is in progress; retry this recovery_id without another part."})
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
            if len(fields) != 1 or not fields <= {"pages", "triggers", "deferred"}:
                return self._part_error(token, entry, default_task, submission, ValueError(), code="one_source_part_required")
            field = next(iter(fields))
            value = submission[field]
            if field == "pages":
                if not isinstance(value, dict) or len(value) != 1:
                    return self._part_error(token, entry, default_task, value, ValueError(), code="one_page_required")
                url, value = next(iter(value.items()))
                task = next((item for item in tasks if item["kind"] == "page" and _page_key(item["url"]) == _page_key(url)), None)
            else:
                task = next(item for item in tasks if item["submit_as"] == [field])
            if task is None:
                return self._part_error(token, entry, default_task, value, ValueError(), code="page_not_in_current_source_chain")
            candidate = deepcopy(entry["packet"])
            try:
                # JSON round-trip isolates memory from later caller mutation while
                # retaining the complete original connector object and text.
                original = json.loads(_encode(value))
                if field == "pages":
                    candidate["pages"][task["url"]] = original
                else:
                    candidate[field] = original
                size = len(_encode(candidate))
                if size > self.max_bytes:
                    return self._part_error(token, entry, task, value, ValueError(), code="recovery_byte_limit")
                if field == "pages":
                    doc = _unwrap(original)
                    if _original_page_id(doc.get("id")) != str(UUID(_page_key(task["url"]))):
                        raise SourceError("The original fetch page ID does not match the requested source page.")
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
                return self._part_error(token, entry, task, value, exc)
            entry["packet"], entry["bytes"] = candidate, size
            entry["last_part"] = task["submit_as"]
            entry["last_submission_digest"] = evidence_digest(submission)
            progress = self._progress(token, entry)
            if progress["remaining_reads"] or progress["pending_linked_roles"]:
                return progress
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
                entry["expires"] = min(entry["expires"], self.clock() + self.completed_ttl)
                self._schedule(token, entry)
                return deepcopy(result)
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
