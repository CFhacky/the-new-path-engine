"""Route read-only New Path inspections through the established authorities."""

from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
import json
import re
import secrets
from threading import RLock, Timer
import time

from .gm_catalog import norm, open_source
from .gm_notion import page_id
from .gm_ordinary_writer import page_md
from .gm_s076_sources import _project_page, _recovery_scope, _unwrap
from .gm_table_evidence import evidence_digest, object_fields, require, text, validate_context
from .gm_workflow_skills import load_workflow_skills
from .gm_workflow_sources import PAGES, _page_key, notion, read_workflow_sources


LIVE_SCOPE = "universe-2-readonly"
TOOL = "route_campaign_inspection"
PAGE = 18_000
MAX_SOURCE_BYTES = 1_048_576
MAX_BATCH_BYTES = 100_000
MAX_SINGLE_PAGE_BYTES = 320_000
MAX_PAGES = 32
BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False,
            "writes_authorized": False}
READBACK_KEYS = {"inspection_id", "context", "pages", "skill_cursor", "preparation", "inputs", "bindings"}
LANES = {"arik hell": "arik-north", "arik surface": "arik-north", "arik span": "arik-north",
         "shivan": "shivan-waterdeep", "shivan waterdeep": "shivan-waterdeep"}


@dataclass(frozen=True)
class Inspection:
    module: str
    workflow: str
    wording: str
    purpose: str
    source_roles: tuple = ()


INSPECTIONS = {
    "inspect_reaction_windows": Inspection(
        "interrupts", "encounter", r"\b(?:interrupt\w*|reaction windows?|readied|immediate action|counterspell|active defen[cs]e)\b",
        "Order sourced reaction and Ready windows and stop at the first unresolved choice."),
    "inspect_persistent_effects": Inspection(
        "world", "encounter", r"\b(?:persistent effects?|concentration|effect duration|ward (?:surviv\w*|expir\w*)|stack(?:ing)? effects?)\b",
        "Check finite duration, suppression, stacking and removal on each effect's recorded clock."),
    "inspect_historical_state": Inspection(
        "historical", "resume", r"\b(?:historical (?:state|sheet|loadout)|reconstruct|repertoire (?:at|in)|what (?:was|could).*back then|as of s\d+)\b",
        "Recover only the sheet, gear, abilities and rulings supported at the named checkpoint."),
    "inspect_artifact_custody": Inspection(
        "objects", "encounter", r"\b(?:custody|attun\w*|who (?:has|holds|carri\w*)|loan(?:ed|s)?)\b",
        "Check exact artifact identity, owner, holder, custody transfers and attunement.", ("artifacts",)),
    "inspect_intelligent_item": Inspection(
        "objects", "encounter", r"\b(?:intelligent item|ego (?:contest|check)|(?:tempest|the blade) (?:object|interven|demand)\w*)\b",
        "Check the ratified item's intervention trigger and an already-bound result.", ("artifacts",)),
    "inspect_oath_bargain": Inspection(
        "objects", "delegation", r"\b(?:oath|bargain|non interference|breach|agreement terms)\b",
        "Check exact terms, parties, authority, fulfillment and expiry against the recorded agreement.",
        ("canon_change_log",)),
    "inspect_attribution": Inspection(
        "objects", "investigation", r"\b(?:reputation|credit|blame|attribution|credited|blamed)\b",
        "Check which named audiences could attribute a recorded event to whom and why.",
        ("faction_beliefs", "knowledge_propagation")),
    "inspect_expedition_site": Inspection(
        "world", "encounter", r"\b(?:expedition (?:site|state)|returning party|cleared rooms?|site (?:alarm|state)|dungeon revisits?)\b",
        "Recover keyed passage, alarm, occupants and supplies at an expedition site.", ("locations",)),
    "inspect_access_permissions": Inspection(
        "world", "delegation", r"\b(?:access permission|entry (?:permission|rights|pass)|(?:can|may) .* enter|permission to enter|valid invitation)\b",
        "Check an exact pass, invitation, office or other authority against the requested entry.", ("locations",)),
    "inspect_partial_close": Inspection(
        "close", "handoff", r"\b(?:partial(?:ly)? (?:filed )?(?:session )?close|close (?:failed|landed)|which .*already accepted|resume (?:the )?filing)\b",
        "Reconcile the original stable close and effect IDs across independently reopened destinations."),
    "inspect_advancement": Inspection(
        "planning", "resume", r"\b(?:advancement|xp|cp|earned (?:award|training)|training grant|award reconciliation)\b",
        "Reconcile earned, awarded and applied advancement against the ratified opening sheet.",
        ("canon_change_log",)),
    "compare_hypothetical_branches": Inspection(
        "planning", "resume", r"\b(?:hypothetical branch\w*|compare (?:both |these |two )?(?:options?|branches)|side by side|what if .* (?:versus|vs) )\b",
        "Compare two isolated proposals from the same saved checkpoint and common dice evidence."),
}

INPUT_FIELDS = {
    "inspect_reaction_windows": ("event", "order", "windows", "coverage"),
    "inspect_persistent_effects": ("actor", "clocks", "effects"),
    "inspect_historical_state": ("actor", "clock", "at", "records"),
    "inspect_artifact_custody": ("clock", "at", "artifact", "events"),
    "inspect_intelligent_item": ("clock", "at", "item", "action", "outcomes"),
    "inspect_oath_bargain": ("clock", "at", "agreement", "events"),
    "inspect_attribution": ("clock", "at", "incident", "claims", "deliveries"),
    "inspect_expedition_site": ("clock", "at", "site", "party", "key", "state", "expedition"),
    "inspect_access_permissions": ("clock", "at", "actor", "destination", "purpose", "policy", "evidence"),
    "inspect_partial_close": ("review", "readbacks"),
    "inspect_advancement": ("actor", "clock", "at", "opening", "entries"),
    "compare_hypothetical_branches": ("snapshot", "branches"),
}


def _receipt(result):
    output = result | BOUNDARY
    return output | {"receipt_sha256": evidence_digest(output)}


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))


def _original_page(url, raw):
    candidate = _unwrap(raw)
    # Some signed-in Notion variants forward a lone original text block. Read
    # its unchanged JSON, and bind the original identity to the requested page.
    if set(candidate) == {"text"}:
        candidate = json.loads(candidate["text"])
    require(isinstance(candidate, dict) and not candidate.get("isError"), "Use a successful original Notion fetch.")
    identifier = _page_key(url)
    require(identifier and _page_key(candidate.get("url", url)) == identifier
            and not any(candidate.get(flag) for flag in ("archived", "in_trash", "complete_section")),
            "Use the complete, active Notion page for the requested identity.")
    echo = candidate.get("id")
    if echo is not None:
        require(page_id(_page_key(echo) or echo) == page_id(identifier), "The original page ID does not match the request.")
    else:
        require(isinstance(candidate.get("metadata"), dict) and _page_key(candidate.get("url")) == identifier
                and isinstance(candidate.get("text"), str) and "markdown" not in candidate,
                "An original read without an ID needs its exact URL, metadata and complete page envelope.")
    metadata = candidate.get("metadata") or {}
    if metadata.get("type") == "database":
        body = candidate.get("text", "")
        anchor = re.fullmatch(r'<database\s+url="([^"]+)"[^>]*>[\s\S]+</database>', body.strip())
        require(anchor and _page_key(anchor[1]) == identifier
                and not any(doc.get(flag) for doc in (candidate, metadata)
                            for flag in ("truncated", "unknown_block_ids", "unknown_block_count")),
                "Use the complete original Notion database description.")
    else:
        body = page_md(url, candidate | {"id": page_id(identifier)})
    require(bool(body.strip()), "The requested Notion page is empty.")
    result = {"text": body, "complete": True, "title": candidate.get("title", "")}
    properties = re.search(r"<properties>\s*([\s\S]*?)\s*</properties>", candidate.get("text", ""))
    if properties:
        result["native_properties"] = properties[1]
    return result


def _find(request):
    wording = norm(request)
    return [name for name, inspection in INSPECTIONS.items() if re.search(inspection.wording, wording)]


def inspection_evaluator(name):
    spec = INSPECTIONS[name]
    return getattr(import_module(f".gm_inspection_{spec.module}", __package__), name)


def individual_inspection_tools():
    """Return the typed independent checks for the existing private desktop server."""
    def tool_for(name):
        evaluate = inspection_evaluator(name)

        def run(request: dict) -> dict:
            return evaluate(request)

        run.__name__, run.__doc__ = name, evaluate.__doc__
        return run

    return tuple(tool_for(name) for name in INSPECTIONS)


def _context_from(request):
    wording = norm(request)
    checkpoints = set(re.findall(r"\bs\d{3,}\b", wording))
    aliases = {"arik hell": "Arik–Hell", "arik avernus": "Arik–Hell", "arik span": "Arik–Span",
               "arik surface": "Arik Surface", "shivan": "Shi’van"}
    lanes = {value for label, value in aliases.items() if re.search(rf"\b{label}\b", wording)}
    if len(checkpoints) == len(lanes) == 1:
        return {"universe": "Universe 2", "lane": next(iter(lanes)), "id": next(iter(checkpoints)).upper()}
    return None


def _manifest(skills):
    metadata, files, offset = [], [], 0
    for skill in skills:
        for file in skill["files"]:
            body = file["content"]
            row = {key: file[key] for key in ("path", "url", "git_blob_sha", "sha256")}
            row.update(skill=skill["skill"], revision=skill["revision"], start=offset, end=offset + len(body))
            metadata.append(row)
            files.append(body)
            offset += len(body)
    return metadata, files, offset


def _s076_evidence_hold(name, context, authority, pages):
    if (name not in {"inspect_reaction_windows", "inspect_partial_close"}
            or norm(context["lane"]) != "arik hell" or context["id"].upper() != "S076"):
        return None

    from .gm_s076_router import _freeze

    def recovered_page(url):
        packet = pages[url]
        return _project_page(url, {"url": url, "title": packet["title"], "text": packet["text"],
                                   "complete_section": True})

    try:
        reads = {row["role"]: row for row in authority["reads"] if row["complete"]}
        card = recovered_page(reads["lane"]["url"])
        lane = recovered_page(reads["lane_router"]["url"])
        scope, links = _recovery_scope(lane, card)
        snapshots = {row["url"]: recovered_page(row["url"]) for role, row in reads.items()
                     if role.startswith("snapshot_authority_") and row["url"] in links}
        frozen, _, _ = _freeze({"pages": snapshots | {"lane": card}})
    except (KeyError, TypeError, ValueError):
        # An ordinary packet can still be inspected with exact operation
        # evidence when these sources no longer prove this particular freeze.
        return None

    evidence = {"mode": frozen["mode"], "at": frozen["at"], "opening_boundary": scope["boundary"],
                "debrief_occurred": False, "phase_zero_rerun_allowed": False,
                "date_advance_allowed": False, "sources": frozen["sources"]}
    if name == "inspect_reaction_windows":
        return {"status": "evidence_required", "freeze": evidence, "next_windows": [],
                "reason": "The verified freeze holds before landing and debrief. Its evidence supplies no pending combat event to inspect.",
                "missing": ["original pending event and current checkpoint", "ratified reaction order and initiative",
                            "complete Ready, immediate, defense, and counter window evidence"]}

    from .gm_shared_close import state as register_state

    register = reads.get("shared_close_register")
    if register is None or register["url"] != PAGES["shared_close_register"]:
        return None
    try:
        cursor, rows = register_state(pages[register["url"]]["text"])
    except (KeyError, TypeError, ValueError):
        return {"status": "coverage_needed", "freeze": evidence, "resume_plan": [],
                "reason": "The opened authoritative register does not yield a valid full cursor and receipt sequence.",
                "register": {"url": register["url"], "sha256": register["sha256"], "verified": False},
                "missing": ["complete valid shared close register", "original approved review and native readbacks"]}
    accepted = any(re.search(r"\bs0*76\b", norm(session)) for session, _ in rows)
    return {"status": "coverage_needed", "freeze": evidence, "resume_plan": [],
            "reason": ("The authoritative register contains an accepted S076 close. Supply the original approved review and reopen its exact destinations."
                       if accepted else "The authoritative register contains no accepted S076 close receipt. The held scene supplies no approved filing to resume."),
            "register": {"url": register["url"], "sha256": register["sha256"], "verified": True,
                         "cursor": cursor, "accepted_receipt_count": len(rows), "accepted_s076_close_receipt": accepted},
            "missing": ["original approved S076 review package and stable operation IDs",
                        "independent readbacks from its exact reviewed destinations"]}


class InspectionSessions:
    """Retain only bounded temporary readbacks for one authenticated inspection."""

    def __init__(self, *, skill_loader=None, historical_sheet_url=None, clock=time.monotonic):
        self.load_skill = skill_loader
        self.historical_sheet_url = historical_sheet_url
        self.clock = clock
        self.entries = OrderedDict()
        self.lock = RLock()

    def _prune(self):
        for token, entry in list(self.entries.items()):
            if entry["expires"] <= self.clock():
                self._expire(token)

    def _expire(self, token):
        with self.lock:
            entry = self.entries.pop(token, None)
            if entry:
                entry["timer"].cancel()

    def route(self, scope, request, inspection=None, source_readback=None):
        if scope != LIVE_SCOPE:
            return _receipt({"status": "not_configured"})
        try:
            require(text(request) and len(request) <= 2200, "Give the original inspection request.")
            readback = source_readback if source_readback is not None else {}
            require(isinstance(readback, dict), "source_readback must be an object.")
            unexpected = set(readback) - READBACK_KEYS
            if unexpected:
                names = ", ".join(sorted(str(key)[:40] for key in unexpected))[:100]
                raise ValueError(f"Unexpected source_readback keys {names}. Accepted keys: "
                                 "inspection_id, context, pages, skill_cursor, preparation, inputs, bindings.")
            limit = (MAX_SINGLE_PAGE_BYTES if isinstance(readback.get("pages"), dict)
                     and len(readback["pages"]) == 1 and set(readback) <= {"inspection_id", "pages"}
                     else MAX_BATCH_BYTES)
            require(_size(readback) <= limit, "Submit a smaller batch of original readbacks.")
            matches = [inspection] if inspection is not None else _find(request)
            if len(matches) != 1:
                return _receipt({"status": "inspection_required", "candidates": matches,
                                 "operations": {name: spec.purpose for name, spec in INSPECTIONS.items()}})
            name = matches[0]
            require(isinstance(name, str) and name in INSPECTIONS, "Choose a registered inspection.")
            with self.lock:
                self._prune()
                token = readback.get("inspection_id")
                if token is not None:
                    require(isinstance(token, str), "Use the exact inspection ID from the previous reply.")
                    entry = self.entries.get(token)
                    if entry is None:
                        return _receipt({"status": "inspection_expired", "inspection": name})
                    require((entry["request"], entry["inspection"]) == (request, name),
                            "This inspection ID belongs to a different request or operation.")
                    require("context" not in readback or validate_context(readback["context"]) == entry["context"],
                            "This inspection ID belongs to a different checkpoint.")
                else:
                    require(set(readback) <= {"context"}, "Start the inspection before submitting data.")
                    context = readback.get("context") or _context_from(request)
                    if context is None:
                        return _receipt({"status": "context_required", "inspection": name,
                                         "source": PAGES["lane_router"],
                                         "next_step": "Read the current lane and exact checkpoint from the authorized project. Pass that context with the original request."})
                    context = validate_context(context)
                    require(norm(context["universe"]) in {"u2", "universe 2"}
                            and norm(context["lane"]) in LANES, "Use a supported Universe 2 lane and exact checkpoint.")
                    inferred = _context_from(request)
                    if inferred:
                        require(norm(context["lane"]) == norm(inferred["lane"])
                                and context["id"].upper() == inferred["id"],
                                "The supplied context disagrees with the explicit request.")
                    if len(self.entries) >= 8:
                        completed = next((key for key, item in self.entries.items() if item.get("complete")), None)
                        if completed is not None:
                            self._expire(completed)
                    require(len(self.entries) < 8, "All temporary inspection slots are busy. Retry after an earlier inspection expires.")
                    token = secrets.token_urlsafe(24)
                    entry = {"request": request, "inspection": name, "context": context,
                             "pages": {}, "expected": set(), "delivered": set(), "expires": self.clock() + 1200}
                    timer = Timer(1200, self._expire, args=(token,))
                    timer.daemon = True
                    entry["timer"] = timer
                    self.entries[token] = entry
                    timer.start()
                return self._advance(token, entry, readback)
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            error = str(exc) if type(exc) is ValueError else "Malformed inspection packet."
            return _receipt({"status": "invalid_request", "error": error[:240]})

    def _advance(self, token, entry, readback):
        name, context = entry["inspection"], entry["context"]
        spec = INSPECTIONS[name]
        next_args = {"scope": LIVE_SCOPE, "request": entry["request"], "inspection": name}
        common = {"inspection_id": token, "inspection": name, "context": context, "purpose": spec.purpose}

        def continuation(**fields):
            return {"tool": TOOL, "arguments": next_args | {"source_readback": {"inspection_id": token, **fields}}}

        pages = readback.get("pages", {})
        require(isinstance(pages, dict) and len(pages) <= 3, "Submit at most three complete Notion fetches per call.")
        if pages:
            merged = dict(entry["pages"])
            for url, raw in pages.items():
                require(isinstance(url, str) and url in entry["expected"], "A submitted page was not requested for this inspection.")
                converted = _original_page(url, raw)
                require(url not in merged or merged[url] == converted, "A submitted governing source changed. Start a new inspection.")
                merged[url] = converted
            require(len(merged) <= MAX_PAGES and _size(merged) <= MAX_SOURCE_BYTES,
                    "The complete source collection exceeds this inspection's bounded capacity.")
            entry["pages"] = merged

        def opener(url, packets):
            # The host uses the existing signed-in Notion connector. This
            # router never asks the service token to open arbitrary inputs.
            if url not in packets:
                return "", {"url": url, "method": "project Notion fetch required", "complete": False}
            body, proof = open_source(url, packets)
            return body, proof | {"method": "project-supplied original Notion readback"}

        authority = read_workflow_sources(context, spec.workflow, source_reads=entry["pages"], opener=opener)
        historical = (name == "inspect_historical_state" and context["id"].upper() == "S076"
                      and norm(context["lane"]) == "arik hell" and _page_key(self.historical_sheet_url))
        missing = {item["url"]: item["role"] for item in authority["reads"] if not item["complete"]}
        missing.update({PAGES[role]: role for role in spec.source_roles if PAGES[role] not in entry["pages"]})
        if historical and self.historical_sheet_url not in entry["pages"]:
            missing[self.historical_sheet_url] = "historical_ratified_sheet"
        if missing:
            entry["expected"].update(missing)
            return _receipt(common | {"status": "collecting_sources", "next_call": continuation(),
                                     "next_reads": [{"url": url, "role": role} for url, role in list(missing.items())[:3]],
                                     "next_step": "Fetch the named pages through the authenticated project Notion connector. Submit complete original fetch objects under pages keyed by exact URL. Send large pages individually. Continue in this turn."})
        if not authority["complete"]:
            return _receipt(common | {"status": "source_required", "errors": authority["errors"]})

        for role in spec.source_roles:
            url = PAGES[role]
            if not any(row["url"] == url for row in authority["reads"]):
                _, proof = opener(url, entry["pages"])
                authority["reads"].append({"role": role, "url": url, "complete": True,
                                           "method": proof["method"], "sha256": proof["sha256"]})
        if historical:
            urls = {"sheet": self.historical_sheet_url, "lane_router": PAGES["lane_router"]}
            snapshots = [row["url"] for row in authority["reads"]
                         if row["role"].startswith("snapshot_authority_")]
            matching = [url for url in snapshots if "s076" in norm(entry["pages"][url]["title"])
                        and "recovered canon close" in norm(entry["pages"][url]["title"])]
            if len(matching) != 1:
                return _receipt(common | {"status": "source_required",
                                         "reason": "The selected S076 resume authority must identify one exact recovered close."})
            urls.update(resume_card=next(row["url"] for row in authority["reads"] if row["role"] == "lane"),
                        recovered_close=matching[0])
            _, proof = opener(self.historical_sheet_url, entry["pages"])
            authority["reads"].append({"role": "historical_ratified_sheet", "url": self.historical_sheet_url,
                                       "complete": True, "method": proof["method"], "sha256": proof["sha256"]})
        if "skills" not in entry:
            if self.load_skill is None:
                from .gm_tools import load_gm_skill
                loader = load_gm_skill
            else:
                loader = self.load_skill
            skills = load_workflow_skills(spec.workflow, "surface-campaign-master-gm", LANES[norm(context["lane"])], {}, loader)
            if not skills["complete"]:
                return _receipt(common | {"status": "skill_required", "errors": skills["errors"]})
            entry["skills"] = _manifest(skills["skills"])
        manifest, files, total = entry["skills"]
        preparation = evidence_digest({"inspection": name, "context": context, "authority": authority, "skills": manifest})
        required_cursor = next((i for i in range(0, total, PAGE) if i not in entry["delivered"]), None)
        cursor = readback.get("skill_cursor", required_cursor)
        if cursor is not None:
            require(type(cursor) is int and 0 <= cursor < total and cursor % PAGE == 0,
                    "Retry a skill page at an exact cursor returned by this inspection.")
            require(required_cursor is None or cursor <= required_cursor, "Deliver earlier skill pages before advancing the cursor.")
            end = min(cursor + PAGE, total)
            segments = []
            for row, content in zip(manifest, files, strict=True):
                first, last = max(row["start"], cursor), min(row["end"], end)
                if first < last:
                    segments.append(row | {"offset": first - row["start"], "content": content[first - row["start"]:last - row["start"]]})
            entry["delivered"].add(cursor)
            return _receipt(common | {"status": "reading_skills", "skill_cursor": cursor, "end_cursor": end,
                                     "skill_characters": total, "segments": segments, "next_call": continuation(),
                                     "next_step": "Read every original segment before continuing. File delivery does not attest to client reading or application."})
        if historical and "inputs" not in readback:
            from .gm_inspection_historical import inspect_s076_historical_state

            original = {role: {"url": url, "title": entry["pages"][url]["title"],
                               "text": entry["pages"][url]["text"].strip(), "complete_section": True}
                        for role, url in urls.items()}
            result = inspect_s076_historical_state(original, urls)
            entry["complete"] = True
            return _receipt(common | {"status": "inspected", "preparation": preparation,
                                     "authority": authority, "skill_manifest": manifest,
                                     "host_read_or_application_verified": False,
                                     "operation_status": result.get("status"), "result": result})
        if "inputs" not in readback:
            hold = _s076_evidence_hold(name, context, authority, entry["pages"])
            if hold is not None:
                entry["complete"] = True
                return _receipt(common | {"status": "inspected", "preparation": preparation,
                                         "authority": authority, "skill_manifest": manifest,
                                         "host_read_or_application_verified": False,
                                         "operation_status": hold["status"], "result": hold})
        if "inputs" not in readback or readback.get("preparation") != preparation:
            return _receipt(common | {"status": "inputs_required", "preparation": preparation, "authority": authority,
                                     "input_fields": ["context", "sources", *INPUT_FIELDS[name]],
                                     "input_procedure": inspection_evaluator(name).__doc__,
                                     "skill_manifest": manifest, "next_call": continuation(preparation=preparation),
                                     "next_step": "Use the complete delivered skills and the actual records. Supply the typed tool input and bindings keyed by its source IDs. Each binding is an exact excerpt from that source. Continue yourself. Leave unsupported fields unknown."})

        inputs = readback["inputs"]
        require(isinstance(inputs, dict) and validate_context(inputs.get("context")) == context,
                "The operation input must retain the inspected checkpoint exactly.")
        refs, bindings = inputs.get("sources"), readback.get("bindings")
        require(isinstance(refs, dict) and refs and isinstance(bindings, dict) and set(bindings) == set(refs),
                "Every operation source needs an exact excerpt binding.")
        extra, evidence = {}, []
        for key, ref in refs.items():
            require(isinstance(ref, dict) and text(bindings[key]) and len(bindings[key]) >= 12,
                    "Each source requires its exact identifying excerpt.")
            identifier = _page_key(ref.get("url"))
            require(identifier, "The hosted inspection verifies online evidence with the authorized Notion project.")
            url = notion(identifier)
            packet = entry["pages"].get(url)
            if packet is None:
                extra[url] = key
            else:
                require(bindings[key] in packet["text"] or bindings[key] in packet.get("native_properties", ""),
                        "A submitted binding is missing from its opened source.")
                evidence.append({"source_id": key, "url": url, "excerpt_sha256": sha256(bindings[key].encode()).hexdigest(),
                                 "source_sha256": sha256(packet["text"].encode()).hexdigest()})
        if extra:
            entry["expected"].update(extra)
            return _receipt(common | {"status": "evidence_required", "preparation": preparation,
                                     "next_reads": [{"url": url, "source_id": key} for url, key in list(extra.items())[:3]],
                                     "next_call": continuation(preparation=preparation),
                                     "next_step": "Fetch these exact input sources with the authorized project connector. Keep the submitted input and exact bindings for the next call."})

        if name == "inspect_partial_close":
            from .gm_inspection_close import attest_partial_close_inputs

            attest_partial_close_inputs(inputs, entry["pages"], bindings)
        evaluate = inspection_evaluator(name)
        result = evaluate(inputs)
        require(isinstance(result, dict) and all(result.get(key, expected) == expected for key, expected in BOUNDARY.items()),
                "The inspected operation failed its read-only result contract.")
        entry["complete"] = result.get("status") != "invalid_request"
        return _receipt(common | {"status": "inspected", "preparation": preparation,
                                 "authority": authority, "skill_manifest": manifest, "source_bindings": evidence,
                                 "host_read_or_application_verified": False, "operation_status": result.get("status"),
                                 "input_sha256": evidence_digest(inputs), "result": result})


DEFAULT_SESSIONS = InspectionSessions()


def route_campaign_inspection(scope: str, request: str, inspection: str | None = None,
                              source_readback: dict | None = None) -> dict:
    """Inspect Universe 2 reactions, effects, old sheets, artifacts, bargains, or witnesses.

    Also inspect expedition state, access, partially filed closes, advancement,
    or hypothetical branches. Pass the player's wording without renaming their
    intent. Select a suggested inspection only when the wording is ambiguous.
    Follow the returned source/skill/input continuation in this same turn.
    Preserve original Notion fetch objects, read every skill segment and keep
    the exact checkpoint and original request. This route only inspects. It
    performs no rolls, applications, writes, narrative play or time advance.
    """
    return DEFAULT_SESSIONS.route(scope, request, inspection, source_readback)


def add_campaign_inspection_tool(server, scopes, *, skill_loader=None):
    if scopes.get(LIVE_SCOPE, {}).get("campaign_inspections") is not True:
        return
    from mcp.types import ToolAnnotations

    sessions = InspectionSessions(skill_loader=skill_loader,
                                  historical_sheet_url=scopes[LIVE_SCOPE].get("historical_sheet_url"))

    def run(scope: str, request: str, inspection: str | None = None, source_readback: dict | None = None) -> dict:
        return sessions.route(scope, request, inspection, source_readback)

    server.add_tool(run, name=TOOL, description=route_campaign_inspection.__doc__,
                    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
