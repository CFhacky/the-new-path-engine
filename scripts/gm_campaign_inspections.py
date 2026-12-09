"""Route read-only New Path inspections through the established authorities."""

from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import re
import secrets
from threading import RLock, Timer
import time

from .gm_catalog import norm, open_source
from .gm_notion import page_id
from .gm_ordinary_writer import page_md
from .gm_s076_sources import _project_page, _recovery_scope, _unwrap
from .gm_table_evidence import evidence_digest, object_fields, require, text, validate_context
from .gm_workflow_skills import load_hosted_inspection_skills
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
READBACK_KEYS = {"inspection_id", "context", "pages", "skill_cursor", "preparation", "inputs", "bindings",
                 "target_inspection"}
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
        "interrupts", "encounter", r"\b(?:interrupt\w*|reaction windows?|readied|ready actions?|immediate actions?|counterspell|active defen[cs]e)\b",
        "Order sourced reaction and Ready windows and stop at the first unresolved choice."),
    "inspect_persistent_effects": Inspection(
        "world", "encounter", r"\b(?:persistent effects?|concentration|effect duration|ward (?:surviv\w*|expir\w*|still (?:up|active))|(?:spells?|effects?|wards?)\b.{0,64}\b(?:rounds?|turns?) remain|stack(?:ing)? effects?)\b",
        "Check finite duration, suppression, stacking and removal on each effect's recorded clock."),
    "inspect_historical_state": Inspection(
        "historical", "resume", r"\b(?:historical (?:state|sheet|loadout)|reconstruct\b.{0,64}\b(?:state|sheet|loadout|gear|repertoire)|repertoire (?:at|in)|what (?:was|could).*back then|as of s\d+|(?:gear|abilities|inventory|equipment)\b.{0,64}\bdid\b.{0,64}\bhave\b.{0,64}\bs\d+)\b",
        "Recover only the sheet, gear, abilities and rulings supported at the named checkpoint."),
    "inspect_artifact_custody": Inspection(
        "objects", "encounter", r"\b(?:custody|attun\w*|who (?:is )?(?:has|holds|holding|carries|carrying)\b(?! (?:permission|authority|access|clearance|the right|responsibility|already|heard|seen|received)\b)|loan(?:ed|s)?)\b",
        "Check exact artifact identity, owner, holder, custody transfers and attunement.", ("artifacts",)),
    "inspect_intelligent_item": Inspection(
        "objects", "encounter", r"\b(?:intelligent item|ego (?:contest|check)|(?:tempest|the blade) (?:object|interven|demand)\w*)\b",
        "Check the ratified item's intervention trigger and an already-bound result.", ("artifacts",)),
    "inspect_oath_bargain": Inspection(
        "objects", "delegation", r"\b(?:oath|bargain|non interference|breach|agreement terms|(?:kept|broken|fulfilled|honored) (?:his |her |their |the |a )?promise)\b",
        "Check exact terms, parties, authority, fulfillment and expiry against the recorded agreement.",
        ("canon_change_log",)),
    "inspect_attribution": Inspection(
        "objects", "investigation", r"\b(?:reputation|credit|blame|attribution|credited|blamed|who (?:thinks|believes)\b.{0,64}\b(?:raised|sounded|set off) the alarm)\b",
        "Check which named audiences could attribute a recorded event to whom and why.",
        ("faction_beliefs", "knowledge_propagation")),
    "inspect_expedition_site": Inspection(
        "world", "encounter", r"\b(?:expedition (?:site|state)|returning party|cleared (?:rooms?|chambers?)|site (?:alarm|state)|dungeon revisits?|revisit (?:the |this )?(?:dungeon|expedition site))\b",
        "Recover keyed passage, alarm, occupants and supplies at an expedition site.", ("locations",)),
    "inspect_access_permissions": Inspection(
        "world", "delegation", r"\b(?:access permission|entry (?:permission|rights|pass)|(?:can|may) .* enter|permission to enter|valid invitation|(?:permission|right|authority) to (?:go through|pass through|enter))\b",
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

EXPANDED_INSPECTIONS = {
    "inspect_installed_capabilities": Inspection(
        "diagnostics", "resume", r"\b(?:capability manifest|installed capabilit\w*|installed (?:gm )?(?:tools|operations)|which (?:gm )?tools are (?:installed|wired|registered))\b",
        "Read the live installation's tool registry, governed scopes, release and verification receipt."),
    "inspect_multi_lane_resume": Inspection(
        "lane", "resume", r"\b(?:multi lane resume|resume (?:the )?(?:arik|shi van|shivan|jormun)|(?:pick up|where (?:do i|did we) (?:leave off|left off|stop)|resume|continue from)\b.{0,96}\b(?:span|avernus|hell|skyreach|surface|shivan|shi van|jormun))\b",
        "Recover the accepted checkpoint, roles, remaining events and read-only boundary from the live lane."),
    "inspect_source_bindings": Inspection(
        "diagnostics", "resume", r"\b(?:source bind\w*|source availability|source access report|which (?:governing |original )?sources (?:can|could) .*open)\b",
        "Probe which canonical pages, sheets, registers and save dependencies this installation can actually read."),
    "inspect_npc_identity": Inspection(
        "people", "npc_scene", r"\b(?:npc (?:identity|crosswalk|alias\w*)|identity crosswalk|(?:which|who is) dorn|(?:resolve|identify|match) dorn)\b",
        "Match exact character identity across the canonical roster, aliases and Nemesis save IDs.", ("npc_register",)),
    "compare_project_regression": Inspection(
        "diagnostics", "resume", r"\b(?:cross project regression|project regression|(?:same|compare)\b.{0,128}(?:\b(?:archivist|chatgpt)\b.{0,64}\bclaude|\bclaude\b.{0,64}\b(?:archivist|chatgpt)))\b",
        "Compare identical sourced reads and observed boundaries using separately attested project receipts."),
    "inspect_ability_bindings": Inspection(
        "combat_bindings", "encounter", r"\b(?:ability bind\w*|binding coverage|executable traits?|(?:sheet|ability) (?:mechanics )?coverage|which .* (?:traits|abilities) .* (?:execut\w*|translat\w*))\b",
        "Check whether a ratified character trait is translated, eligible and executable for the action.", ("conversion_dictionary",)),
    "compare_combat_parity": Inspection(
        "combat_bindings", "encounter", r"\b(?:combat parity|deterministic combat|python (?:and|vs|versus) rust|rust (?:and|vs|versus) python|compare .* python .* rust|rust replay\b.{0,64}\bpython replay|python replay\b.{0,64}\brust replay)\b",
        "Locate the first engine divergence using the same sourced combat ledger and dice."),
    "inspect_event_collisions": Inspection(
        "continuity", "downtime", r"\b(?:(?:clock|event) collisions?|overlapping events?|(?:events?|clocks?) (?:conflict|overlap)|collision scan|(?:watch|shift|departure|arrival|schedule)\b.{0,72}\b(?:overlap|clash|conflict))\b",
        "Check sourced events for conflicting people, places, travel and clock windows.", ("triggers", "consequences")),
    "inspect_deferred_check_queue": Inspection(
        "lane", "downtime", r"\b(?:deferred checks?|held checks?|(?:checks?|rolls?) (?:are )?(?:still )?(?:due|held|stale)|check queue|(?:pending|unresolved) (?:checks?|rolls?)\b.{0,64}\b(?:due|need|await|remain|still))\b",
        "Recover the existing trigger, actor and original eligibility for each deferred check.", ("triggers", "consequences")),
    "inspect_authority_discrepancies": Inspection(
        "continuity", "ruling", r"\b(?:(?:canon|authority) discrepanc\w*|conflicting (?:canon|authorit\w*|rulings?)|(?:sheet|trigger|resume card).*disagree|which (?:source|ruling|authority) controls)\b",
        "Report both exact conflicting claims, governing authority and what a ruling would affect.",
        ("canon_change_log", "triggers")),
    "inspect_npc_substitutions": Inspection(
        "people", "delegation", r"\b(?:npc (?:obligations?|substitut\w*)|substitution routing|(?:who|which npc) (?:can|could) (?:cover|substitute|stand in)|viable substitutes?|(?:find|assign) (?:someone|somebody|a substitute)\b.{0,64}\b(?:watch|shift|duty))\b",
        "Use named obligations, offices, commitments and crew availability to evaluate substitutes.",
        ("npc_register", "npc_realization", "faction_register")),
    "inspect_interrupted_handoff": Inspection(
        "lane", "handoff", r"\b(?:handoff (?:interrupt\w*|recover\w*)|interrupt\w* handoff|recover .* (?:handoff|disconnection|missed reply)|(?:disconnected gm|missed reply|partial delivery|lost (?:the )?(?:last )?reply)|reopen\b.{0,44}\baccepted cursor)\b",
        "Reopen the exact same-branch accepted handoff and identify the pending action or receipt."),
    "preview_debrief_delivery": Inspection(
        "lane", "dispatch", r"\b(?:debrief(?:ing)? (?:delivery|preview)|staged briefing|briefing from witness|(?:preview|stage)\b.{0,72}\b(?:debrief|briefing))\b",
        "Preview witness disclosure, its listener and the next delivery interruption."),
    "build_redacted_player_recap": Inspection(
        "people", "handoff", r"\b(?:(?:redacted|player|shareable) recap|recap .* (?:players|gm only)|recap .*share|summary\b.{0,72}\b(?:hand to|share with|give to) (?:the )?players?)\b",
        "Build a recap from actually played and delivered facts while withholding GM-only material.",
        ("knowledge_propagation",)),
    "inspect_retcon_impacts": Inspection(
        "continuity", "ruling", r"\b(?:retcon (?:impact\w*|walker)|(?:impact|affected|dependencies) .*retcon|what .*change if .*correct|if (?:i|we) correct\b.{0,96}\b(?:change|affected|dependencies|future scenes))\b",
        "Trace cited downstream dependencies for a proposed correction without applying it.",
        ("canon_change_log", "triggers", "consequences", "knowledge_propagation")),
    "inspect_adventure_itinerary": Inspection(
        "continuity", "downtime", r"\b(?:adventure (?:placement|itinerary)|rate .*adventures? .*route|adventures?\b.{0,96}\b(?:route legs?|itinerary|each stop)|placement .*itinerary)\b",
        "Check the governed adventure placements and exact entry, expiry and reveal gates on each leg.",
        ("locations", "triggers")),
    "inspect_atlas_geometry": Inspection(
        "combat_bindings", "logistics", r"\b(?:atlas geometry|geometry bind\w*|(?:sight|distance|range|visibility) .* (?:atlas|map) revision|(?:atlas|map) .* line of sight|(?:atlas|map) revision\b.{0,96}\b(?:see|sight|distance|range|visibility))\b",
        "Bind map revision and geometry to movement, distance, visibility or witness checks.", ("locations",)),
    "inspect_live_loadout": Inspection(
        "combat_bindings", "encounter", r"\b(?:paper doll|live loadout|(?:current|each) (?:equipment|gear) slots?|(?:inventory|loadout) .*defen[cs]e)\b",
        "Read the ratified inventory, loadout and conditions into the existing paper-doll calculator."),
    "inspect_pre_response_procedure": Inspection(
        "procedure", "resume", r"\b(?:pre response (?:procedure|check|audit)|procedure (?:check|audit)|audit .*draft .* (?:rules|procedure|choice)|audit\b.{0,64}\b(?:prepared response|draft response)\b.{0,64}\b(?:skill|rules|procedure|choice))\b",
        "Audit opened sources, actual tool receipts, player knowledge and the exact stopping point.",
        ("knowledge_propagation",)),
    "replay_npc_belief_corrections": Inspection(
        "people", "dispatch", r"\b(?:npc belief correction|belief correction replay|(?:trace|replay) .*corrected rumou?r|who .* (?:heard|received) .* correction|belief .*correction|who\b.{0,64}\b(?:believes|trusts)\b.{0,96}\bcorrected)\b",
        "Trace delivery of the original rumor and later correction to each individual listener.",
        ("npc_register", "faction_beliefs")),
}
INSPECTIONS.update(EXPANDED_INSPECTIONS)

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
    "inspect_installed_capabilities": (),
    "inspect_multi_lane_resume": (),
    "inspect_source_bindings": ("dependencies",),
    "inspect_npc_identity": ("query", "records", "coverage"),
    "compare_project_regression": ("case", "transcripts"),
    "inspect_ability_bindings": ("actor", "action", "sheet", "bindings", "turn"),
    "compare_combat_parity": ("ledger", "traces"),
    "inspect_event_collisions": ("forecast", "events", "routes"),
    "inspect_deferred_check_queue": ("clock", "at", "phase", "records"),
    "inspect_authority_discrepancies": ("claims", "precedence"),
    "inspect_npc_substitutions": ("clock", "at", "crew", "candidates"),
    "inspect_interrupted_handoff": ("branch", "handoffs"),
    "preview_debrief_delivery": ("clock", "at", "listener", "items"),
    "build_redacted_player_recap": ("clock", "at", "actor", "entries", "evidence", "dispatches"),
    "inspect_retcon_impacts": ("correction", "records", "coverage"),
    "inspect_adventure_itinerary": ("legs", "source_reads", "view"),
    "inspect_atlas_geometry": ("atlas", "check"),
    "inspect_live_loadout": ("actor", "sheet", "inventory", "loadout", "conditions", "render"),
    "inspect_pre_response_procedure": ("procedure", "response"),
    "replay_npc_belief_corrections": ("clock", "at", "actors", "topic", "dispatches", "claims"),
}

DIAGNOSTIC_MANIFEST = "inspect_installed_capabilities"
SOURCE_DIAGNOSTIC = "inspect_source_bindings"
PROJECT_DIAGNOSTIC = "compare_project_regression"
MULTI_LANE_RESUME = "inspect_multi_lane_resume"
PROCEDURE = "inspect_pre_response_procedure"
PROCEDURE_TARGETS = frozenset(INSPECTIONS) - {DIAGNOSTIC_MANIFEST, SOURCE_DIAGNOSTIC, PROJECT_DIAGNOSTIC, PROCEDURE}


def _receipt(result):
    output = result | BOUNDARY
    return output | {"receipt_sha256": evidence_digest(output)}


def _read_only_result(result):
    return isinstance(result, dict) and all(
        type(result.get(key, expected)) is type(expected) and result.get(key, expected) == expected
        for key, expected in BOUNDARY.items())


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
    envelope = candidate.get("text", "")
    properties = re.search(r"<properties>\s*([\s\S]*?)\s*</properties>", envelope)
    native = properties[1] if properties else ""
    if metadata.get("type") == "database":
        body = envelope
        anchor = re.fullmatch(r'<database\s+url="([^"]+)"[^>]*>[\s\S]+</database>', body.strip())
        require(anchor and _page_key(anchor[1]) == identifier
                and not any(doc.get(flag) for doc in (candidate, metadata)
                            for flag in ("truncated", "unknown_block_ids", "unknown_block_count")),
                "Use the complete original Notion database description.")
    else:
        opening = re.search(r'<page\s+url=', envelope)
        blank_page = re.match(r'^\s*<page\s+url="([^"]+)"[^>]*>\s*'
                              r'(?:<ancestor-path>[\s\S]*?</ancestor-path>\s*)?'
                              r'<properties>\s*([\s\S]*?)\s*</properties>\s*'
                              r'(?:<iconMetadata>[\s\S]*?</iconMetadata>\s*)?'
                              r'<blank-page>This page is blank and has no content\.</blank-page>\s*</page>',
                              envelope[opening.start():] if opening else "")
        if blank_page:
            require(_page_key(blank_page[1]) == identifier
                    and not any(doc.get(flag) for doc in (candidate, metadata)
                                for flag in ("truncated", "unknown_block_ids", "unknown_block_count")),
                    "Use the complete original Notion row for that identity.")
            native = blank_page[2]
            require(isinstance(json.loads(native), dict), "Use the original Notion row properties.")
            body = f"<properties>\n{native}\n</properties>"
        else:
            body = page_md(url, candidate | {"id": page_id(identifier)})
    require(bool(body.strip() or native.strip()), "The requested Notion page is empty.")
    result = {"text": body if body.strip() else native, "complete": True, "title": candidate.get("title", "")}
    if properties:
        result["native_properties"] = native
    ancestor = re.search(r"<ancestor-path>([\s\S]*?)</ancestor-path>", envelope)
    if ancestor:
        result["ancestor_page_ids"] = sorted({identifier for raw in re.findall(
            r'(?:url|href)="(https://[^"]+)"', ancestor[1]) if (identifier := _page_key(raw))})
    return result


def _find(request):
    wording = norm(request)
    matches = [name for name, inspection in INSPECTIONS.items() if re.search(inspection.wording, wording)]
    expanded = {name for name in matches if name in EXPANDED_INSPECTIONS}
    if not expanded:
        return matches
    # Keep an older route only when an independent clause names it. This lets
    # specialized comparisons still win over generic terms in the same clause.
    separate = set()
    for clause in re.split(r"\b(?:and|also|then)\b|[;\n]", request, flags=re.IGNORECASE):
        phrase = norm(clause)
        if not any(re.search(spec.wording, phrase) for spec in EXPANDED_INSPECTIONS.values()):
            separate.update(name for name in matches if re.search(INSPECTIONS[name].wording, phrase))
    return [name for name in matches if name in expanded or name in separate]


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


def _request_lanes(wording):
    aliases = {
        "Arik–Hell": (r"ariks? (?:in (?:the )?)?(?:hell|avernus)|(?:in|at|aboard) (?:the )?(?:hell|avernus|skyreach)"
                     r"|(?:resume|pick up) (?:the )?(?:hell|avernus)"),
        "Arik–Span": r"ariks? (?:in (?:the )?)?span|span roc|(?:resume|pick up) (?:in )?(?:the )?span",
        "Arik Surface": r"ariks? (?:on (?:the )?)?surface",
        "Shi’van": r"shi ?vans?",
        "Jörmun": r"jormuns?",
    }
    return {lane for lane, pattern in aliases.items() if re.search(rf"\b(?:{pattern})\b", wording)}


def _request_checkpoints(wording):
    return {"s" + number for number in re.findall(r"\bs\s*(\d{3,})\b", wording)}


def _context_from(request):
    wording = norm(request)
    checkpoints = _request_checkpoints(wording)
    lanes = _request_lanes(wording)
    if len(checkpoints) == len(lanes) == 1:
        return {"universe": "Universe 2", "lane": next(iter(lanes)), "id": next(iter(checkpoints)).upper()}
    return None


def _validate_requested_context(request, context):
    wording = norm(request)
    lanes = _request_lanes(wording)
    checkpoints = _request_checkpoints(wording)
    require(len(lanes) <= 1 and len(checkpoints) <= 1,
            "Separate explicitly different lanes or checkpoints into their own inspections.")
    require(len(lanes) != 1 or norm(context["lane"]) == norm(next(iter(lanes))),
            "The supplied lane disagrees with the explicit request.")
    require(len(checkpoints) != 1 or context["id"].casefold() in checkpoints,
            "The supplied checkpoint disagrees with the explicit request.")


def _manifest(skills):
    metadata, files, offset = [], [], 0
    for skill in skills:
        for file in skill["files"]:
            body = file["content"]
            row = {key: file[key] for key in ("path", "url", "git_blob_sha", "sha256")}
            row.update(skill=skill["skill"], revision=skill["revision"], start=offset, end=offset + len(body))
            if "skill_scope" in skill:
                row["skill_scope"] = skill["skill_scope"]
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

    def __init__(self, *, skill_loader=None, historical_sheet_url=None, registry_probe=None,
                 source_probe=None, source_inventory=None, project_replay=None, project_attest=None,
                 clock=time.monotonic):
        self.load_skill = skill_loader
        self.historical_sheet_url = historical_sheet_url
        self.registry_probe = registry_probe
        self.source_probe = source_probe
        self.source_inventory = source_inventory or {}
        self.project_replay = project_replay
        self.project_attest = project_attest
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
            wording = norm(request)
            require(not re.search(r"\b(?:u1|universe 1)\b", wording),
                    "This inspection route serves Universe 2. Specify a separate Universe 2 request.")
            require(not re.search(r"\b(?:in|for|resume|lane) (?:the )?(?:arik )?(?:drazekh|three teeth)\b", wording),
                    "This named lane is not configured for hosted campaign inspections.")
            readback = source_readback if source_readback is not None else {}
            require(isinstance(readback, dict), "source_readback must be an object.")
            unexpected = set(readback) - READBACK_KEYS
            if unexpected:
                names = ", ".join(sorted(str(key)[:40] for key in unexpected))[:100]
                raise ValueError(f"Unexpected source_readback keys {names}. Accepted keys: "
                                 "inspection_id, context, pages, skill_cursor, preparation, inputs, bindings, target_inspection.")
            limit = (MAX_SINGLE_PAGE_BYTES if isinstance(readback.get("pages"), dict)
                     and len(readback["pages"]) == 1 and set(readback) <= {"inspection_id", "pages", "preparation"}
                     else MAX_BATCH_BYTES)
            require(_size(readback) <= limit, "Submit a smaller batch of original readbacks.")
            matches = [inspection] if inspection is not None else _find(request)
            if len(matches) != 1:
                return _receipt({"status": "inspection_required", "candidates": matches,
                                 "operations": {name: spec.purpose for name, spec in INSPECTIONS.items()}})
            name = matches[0]
            require(isinstance(name, str) and name in INSPECTIONS, "Choose a registered inspection.")
            require("Jörmun" not in _request_lanes(wording) or name == MULTI_LANE_RESUME,
                    "Only an authority read is configured for Jörmun. Use the dedicated lane procedure for play.")
            require("target_inspection" not in readback or name == PROCEDURE,
                    "A target inspection is used only by the pre-response procedure check.")
            if name == DIAGNOSTIC_MANIFEST:
                require(not readback, "The installed manifest does not use campaign readbacks.")
                result = inspection_evaluator(name)({"scope": scope}, registry_probe=self.registry_probe)
                return _receipt({"status": "inspected", "inspection": name,
                                 "operation_status": result["status"], "result": result})
            if name in {SOURCE_DIAGNOSTIC, PROJECT_DIAGNOSTIC}:
                return self._diagnose(name, request, readback)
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
                    require("target_inspection" not in readback or readback["target_inspection"] == entry["target_inspection"],
                            "This procedure check belongs to a different target inspection.")
                else:
                    require(set(readback) <= {"context", "target_inspection"}, "Start the inspection before submitting data.")
                    context = readback.get("context") or _context_from(request)
                    auto_lane = None
                    if context is None:
                        lanes = _request_lanes(norm(request))
                        if name == MULTI_LANE_RESUME and len(lanes) == 1:
                            auto_lane = next(iter(lanes))
                        else:
                            return _receipt({"status": "context_required", "inspection": name,
                                             "source": PAGES["lane_router"],
                                             "next_step": "Read the current lane and exact checkpoint from the authorized project. Pass that context with the original request."})
                    else:
                        context = validate_context(context)
                        lane = norm(context["lane"])
                        require(norm(context["universe"]) in {"u2", "universe 2"}
                                and (lane in LANES or (lane == "jormun" and name == MULTI_LANE_RESUME)),
                                "Use a supported Universe 2 lane and exact checkpoint.")
                    if context is not None:
                        _validate_requested_context(request, context)
                    target = None
                    if name == PROCEDURE:
                        target = readback.get("target_inspection")
                        named = [operation for operation in _find(request) if operation in PROCEDURE_TARGETS]
                        if target is None and len(named) == 1:
                            target = named[0]
                        if target is None:
                            return _receipt({"status": "target_required", "inspection": name, "context": context,
                                             "next_step": "Supply the exact reviewed inspection as source_readback.target_inspection before applying its procedure.",
                                             "target_inspections": sorted(PROCEDURE_TARGETS)})
                        require(isinstance(target, str) and target in PROCEDURE_TARGETS,
                                "Choose an existing read-only campaign inspection with a governing skill and source workflow.")
                        require(not named or target in named, "The procedure target disagrees with the review request.")
                    if len(self.entries) >= 8:
                        completed = next((key for key, item in self.entries.items() if item.get("complete")), None)
                        if completed is not None:
                            self._expire(completed)
                    require(len(self.entries) < 8, "All temporary inspection slots are busy. Retry after an earlier inspection expires.")
                    token = secrets.token_urlsafe(24)
                    entry = {"request": request, "inspection": name, "context": context, "auto_lane": auto_lane,
                             "target_inspection": target,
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

    def _diagnose(self, name, request, readback):
        require(set(readback) <= {"context", "inputs"}, "Supply the formal diagnostic inputs without page or skill readbacks.")
        inferred = _context_from(request)
        context = readback.get("context") or inferred
        if context is None:
            return _receipt({"status": "context_required", "inspection": name, "source": PAGES["lane_router"],
                             "next_step": "Use the exact authorized campaign lane and checkpoint for this diagnostic."})
        context = validate_context(context)
        require(norm(context["universe"]) in {"u2", "universe 2"} and norm(context["lane"]) in LANES,
                "Use a supported Universe 2 lane and exact checkpoint.")
        _validate_requested_context(request, context)
        common = {"inspection": name, "context": context, "purpose": INSPECTIONS[name].purpose}
        inputs = readback.get("inputs")
        if inputs is None and name == SOURCE_DIAGNOSTIC and self.source_inventory:
            choices = {key: ref for key, ref in self.source_inventory.items()
                       if ref.get("context", context) == context}
            if choices:
                inputs = {"context": context,
                          "sources": {key: {field: ref[field] for field in ("kind", "url", "locator")} |
                                      {"context": context} for key, ref in choices.items()},
                          "dependencies": [{"id": key, "kind": ref["kind"], "source": key}
                                           for key, ref in choices.items()]}
        if inputs is None:
            fields = ["context", "sources", "dependencies"] if name == SOURCE_DIAGNOSTIC else ["context", "case", "transcripts"]
            return _receipt(common | {"status": "inputs_required", "input_fields": fields,
                                     "input_procedure": inspection_evaluator(name).__doc__,
                                     "next_call": {"tool": TOOL, "arguments": {"scope": LIVE_SCOPE, "request": request,
                                                   "inspection": name, "source_readback": {"context": context}}}})
        require(isinstance(inputs, dict) and validate_context(inputs.get("context")) == context,
                "The operation input must retain the inspected checkpoint exactly.")
        if name == SOURCE_DIAGNOSTIC:
            options = {"source_probe": self.source_probe}
        else:
            case = inputs.get("case")
            require(isinstance(case, dict) and case.get("operation") in (set(INSPECTIONS) |
                    {TOOL, "route_campaign_recovery", "preview_gm_rule", "read_gm_npc", "preview_gm_continuity"})
                    and case.get("operation") != PROJECT_DIAGNOSTIC,
                    "Choose a supported read-only regression target.")
            arguments = case.get("input")
            require(isinstance(arguments, dict) and arguments.get("scope", LIVE_SCOPE) == LIVE_SCOPE,
                    "Replay the operation in the exact live private scope.")
            options = {"replay": self.project_replay, "attest": self.project_attest}
        result = inspection_evaluator(name)(inputs, **options)
        require(_read_only_result(result), "The inspected operation failed its read-only result contract.")
        return _receipt(common | {"status": "inspected", "operation_status": result.get("status"), "result": result})

    def _advance(self, token, entry, readback):
        name, context = entry["inspection"], entry["context"]
        spec = INSPECTIONS[name]
        target = entry["target_inspection"]
        governed_name = target or name
        governed = INSPECTIONS[governed_name]
        source_roles = tuple(dict.fromkeys((*governed.source_roles, *spec.source_roles)))
        next_args = {"scope": LIVE_SCOPE, "request": entry["request"], "inspection": name}
        common = {"inspection_id": token, "inspection": name, "context": context, "purpose": spec.purpose}
        if target:
            common["target_inspection"] = target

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

        routed = context or {"universe": "Universe 2", "lane": entry["auto_lane"], "id": "not-yet-bound"}
        lane = norm(routed["lane"])
        authority = read_workflow_sources(routed, governed.workflow, source_reads=entry["pages"], opener=opener)
        resume_extras = {}
        if governed_name == MULTI_LANE_RESUME:
            from .gm_inspection_lane import resume_extra_sources

            resume_extras = resume_extra_sources(routed, authority, entry["pages"])
        known_xp = (governed_name == "inspect_authority_discrepancies"
                    and (re.search(r"\b(?:xp|advancement|experience)\b", norm(entry["request"]))
                         or re.search(r"\b(?:canon|authority) discrepanc\w* (?:at|for|in) ariks? (?:hell|avernus) s ?076$",
                                      norm(entry["request"]))))
        historical = ((governed_name == "inspect_historical_state" or known_xp) and context["id"].upper() == "S076"
                      and norm(context["lane"]) == "arik hell" and _page_key(self.historical_sheet_url))
        missing = {item["url"]: item["role"] for item in authority["reads"] if not item["complete"]}
        missing.update({PAGES[role]: role for role in source_roles if PAGES[role] not in entry["pages"]})
        missing.update({url: role for role, url in resume_extras.items() if url not in entry["pages"]})
        if historical and self.historical_sheet_url not in entry["pages"]:
            missing[self.historical_sheet_url] = "historical_ratified_sheet"
        if missing:
            entry["expected"].update(missing)
            return _receipt(common | {"status": "collecting_sources", "next_call": continuation(),
                                     "next_reads": [{"url": url, "role": role} for url, role in list(missing.items())[:3]],
                                     "next_step": "Fetch the named pages through the authenticated project Notion connector. Submit complete original fetch objects under pages keyed by exact URL. Send large pages individually. Continue in this turn."})
        lane_only_gap = (name == MULTI_LANE_RESUME and lane in {"shivan", "shivan waterdeep", "jormun"}
                         and all(row["role"] == "snapshot" for row in authority["errors"]))
        if not authority["complete"] and not lane_only_gap:
            return _receipt(common | {"status": "source_required", "errors": authority["errors"]})
        for role, url in resume_extras.items():
            _, proof = opener(url, entry["pages"])
            require(proof.get("complete") is True, "Open the complete linked resume authority.")
            authority["reads"].append({"role": role, "url": url, "complete": True,
                                       "method": proof["method"], "sha256": proof["sha256"]})
        if lane == "jormun" and name == MULTI_LANE_RESUME:
            require("inputs" not in readback, "Only the exact sourced Jörmun authority can be read here.")
            result = inspection_evaluator(name)({"context": routed, "scope": LIVE_SCOPE},
                                                authority=authority, pages=entry["pages"], skill_manifest=[])
            require(_read_only_result(result), "The inspected operation failed its read-only result contract.")
            entry["complete"] = True
            return _receipt(common | {"status": "inspected", "coverage": "authority_read_only",
                                     "authority": authority, "skill_manifest": [],
                                     "host_read_or_application_verified": False,
                                     "operation_status": result.get("status"), "result": result})
        if context is None:
            from .gm_inspection_lane import resolve_live_resume_context

            context = resolve_live_resume_context(entry["auto_lane"], authority, entry["pages"])
            if context is None:
                return _receipt(common | {"status": "source_required",
                                         "authority": authority,
                                         "reason": "The governing lane sources do not identify an exact accepted checkpoint."})
            entry["context"] = context
            common["context"] = context

        for role in source_roles:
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
        dorn = None
        if governed_name == "inspect_npc_identity" and (target or "inputs" not in readback):
            from .gm_inspection_people import s076_dorn_identity_source

            dorn = s076_dorn_identity_source(context, entry["request"], authority, entry["pages"])
            if dorn and dorn not in entry["pages"]:
                entry["expected"].add(dorn)
                return _receipt(common | {"status": "collecting_sources", "next_call": continuation(),
                                         "next_reads": [{"url": dorn, "role": "canonical_npc_identity"}],
                                         "next_step": "Fetch this exact canonical NPC record through the signed-in project Notion connector. Submit the original fetch and continue."})
            if dorn:
                _, proof = opener(dorn, entry["pages"])
                authority["reads"].append({"role": "canonical_npc_identity", "url": dorn,
                                           "complete": True, "method": proof["method"], "sha256": proof["sha256"]})
        if "skills" not in entry:
            if self.load_skill is None:
                from .gm_tools import load_gm_skill
                loader = load_gm_skill
            else:
                loader = self.load_skill
            skills = load_hosted_inspection_skills(governed_name, governed.workflow, "surface-campaign-master-gm",
                                                   LANES[norm(context["lane"])], loader, request=entry["request"])
            if not skills["complete"]:
                return _receipt(common | {"status": "skill_required", "errors": skills["errors"]})
            entry["skills"] = _manifest(skills["skills"])
        manifest, files, total = entry["skills"]
        preparation = evidence_digest({"inspection": name, "target_inspection": target,
                                       "context": context, "authority": authority, "skills": manifest})
        required_cursor = next((i for i in range(0, total, PAGE) if i not in entry["delivered"]), None)
        default_cursor = total if readback.get("preparation") == preparation else 0
        cursor = readback.get("skill_cursor", default_cursor)
        if type(cursor) is int and cursor == total:
            require(required_cursor is None, "Deliver all skill pages before evaluating the inspection.")
        else:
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
                                     "skill_characters": total, "segments": segments,
                                     "next_call": continuation(skill_cursor=end),
                                     "next_step": "Read every original segment before continuing. File delivery does not attest to client reading or application."})
        if historical and not target and "inputs" not in readback:
            original = {role: {"url": url, "title": entry["pages"][url]["title"],
                               "text": entry["pages"][url]["text"].strip(), "complete_section": True}
                        for role, url in urls.items()}
            if known_xp:
                from .gm_inspection_continuity import inspect_s076_authority_discrepancies

                result = inspect_s076_authority_discrepancies(original, urls)
            else:
                from .gm_inspection_historical import inspect_s076_historical_state

                result = inspect_s076_historical_state(original, urls)
            require(_read_only_result(result), "The inspected operation failed its read-only result contract.")
            entry["complete"] = True
            return _receipt(common | {"status": "inspected", "preparation": preparation,
                                     "authority": authority, "skill_manifest": manifest,
                                     "host_read_or_application_verified": False,
                                     "operation_status": result.get("status"), "result": result})
        if name == MULTI_LANE_RESUME:
            require("inputs" not in readback, "Resume from the governing lane records instead of submitting a checkpoint summary.")
            result = inspection_evaluator(name)({"context": context, "scope": LIVE_SCOPE},
                                                authority=authority, pages=entry["pages"], skill_manifest=manifest)
            require(_read_only_result(result), "The inspected operation failed its read-only result contract.")
            entry["complete"] = True
            return _receipt(common | {"status": "inspected", "preparation": preparation,
                                     "authority": authority, "skill_manifest": manifest,
                                     "host_read_or_application_verified": False,
                                     "operation_status": result.get("status"), "result": result})
        if dorn and not target:
            from .gm_inspection_people import resolve_s076_dorn_identity

            result = resolve_s076_dorn_identity(context, entry["request"], authority, entry["pages"])
            if result is not None:
                require(_read_only_result(result), "The inspected operation failed its read-only result contract.")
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

        from .gm_inspection_provenance import LEGACY_TYPED_MODULES, attest_legacy_inspection

        if spec.module in LEGACY_TYPED_MODULES and (unbound := attest_legacy_inspection(name, inputs, bindings)):
            result = {"status": "evidence_required", "missing_bindings": unbound, **BOUNDARY}
            return _receipt(common | {"status": "inspected", "preparation": preparation,
                                     "authority": authority, "skill_manifest": manifest, "source_bindings": evidence,
                                     "host_read_or_application_verified": False, "operation_status": "evidence_required",
                                     "input_sha256": evidence_digest(inputs), "result": result,
                                     "next_call": continuation(preparation=preparation)})
        if name == "inspect_partial_close":
            from .gm_inspection_close import attest_partial_close_inputs

            attest_partial_close_inputs(inputs, entry["pages"], bindings)
        elif spec.module == "continuity":
            from .gm_inspection_continuity import attest_continuity_inputs

            inputs = attest_continuity_inputs(name, inputs, bindings, entry["pages"])
        evaluate = inspection_evaluator(name)
        options = {}
        if name == PROCEDURE:
            required_urls = sorted({row["url"] for row in authority["reads"] if row["complete"]})
            options = {"prepared_skill_files": zip(manifest, files, strict=True), "opened_sources": bindings,
                       "trusted_policy": {"operation": target, "source_urls": required_urls,
                                          "opened_urls": sorted({*required_urls, *(row["url"] for row in evidence)})}}
        result = evaluate(inputs, **options)
        require(_read_only_result(result), "The inspected operation failed its read-only result contract.")
        if spec.module == "people" and result.get("status") != "invalid_request":
            from .gm_inspection_people import attest_people_inputs

            missing = attest_people_inputs(name, inputs, bindings)
            if missing:
                result = {"status": "needs_evidence", "missing_bindings": missing, **BOUNDARY}
        elif spec.module == "combat_bindings" and result.get("status") != "invalid_request":
            from .gm_inspection_combat_bindings import attest_combat_inputs

            missing = attest_combat_inputs(name, inputs, bindings)
            if missing:
                result = {"status": "needs_evidence", "missing_bindings": missing, **BOUNDARY}
        elif spec.module == "lane" and result.get("status") != "invalid_request":
            from .gm_inspection_lane import attest_lane_inputs

            missing = attest_lane_inputs(name, inputs, bindings)
            if missing:
                result = {"status": "needs_evidence", "missing_bindings": missing, **BOUNDARY}
        entry["complete"] = result.get("status") != "invalid_request"
        return _receipt(common | {"status": "inspected", "preparation": preparation,
                                 "authority": authority, "skill_manifest": manifest, "source_bindings": evidence,
                                 "host_read_or_application_verified": False, "operation_status": result.get("status"),
                                 "input_sha256": evidence_digest(inputs), "result": result})


DEFAULT_SESSIONS = InspectionSessions()


def route_campaign_inspection(scope: str, request: str, inspection: str | None = None,
                              source_readback: dict | None = None) -> dict:
    """Route a read-only Universe 2 question using the player's original wording.

    Resolve checkpoint resume and handoff, events and checks, NPC identity and
    decisions, witness and player knowledge, sheet and engine bindings, atlas
    and adventure routes, record discrepancies, procedure and installation
    diagnostics. Also handle reactions, persistent effects, historical sheets,
    artifact custody, intelligent items, oaths, attribution, expedition sites,
    access, partial closes, advancement and hypothetical branches.
    Select a suggested inspection only when wording is ambiguous. Follow
    returned source, skill and input continuations in the same turn. Keep the
    original Notion fetch objects and the exact checkpoint and request wording.
    This route performs no rolls, gameplay, campaign writes or time advance.
    """
    return DEFAULT_SESSIONS.route(scope, request, inspection, source_readback)


def _source_inventory(policy):
    from .gm_evidence import notion_id

    inventory = {
        f"sheet:{actor}": {"kind": "sheet", "url": notion(identifier.replace("-", "")), "locator": actor,
                           "route": "The installed scope's ratified sheet binding"}
        for actor, ref in policy.get("sheets", {}).items() if (identifier := notion_id(ref))
    }
    historical = _page_key(policy.get("historical_sheet_url"))
    if historical and not any(_page_key(ref["url"]) == historical for ref in inventory.values()):
        inventory["historical_sheet"] = {
            "kind": "sheet", "url": notion(historical), "locator": "historical ratified sheet",
            "route": "Historical inspection through the signed-in project Notion connector",
        }
    model = policy.get("continuity") or {}
    model_sources = {}
    if model.get("model_file"):
        try:
            model_sources = json.loads(Path(model["model_file"]).read_text(encoding="utf-8-sig")).get("sources", {})
        except (AttributeError, OSError, TypeError, ValueError):
            pass
    notion_mounts = (
        (f"rules:{key}", record, "Installed rules source")
        for key, record in policy.get("rule_sources", {}).items()
    )
    npc_mounts = (
        (f"npc:{key}:{index}", record, "Installed NPC canonical source")
        for key, npc in policy.get("canon_npcs", {}).items()
        for index, record in enumerate(npc.get("sources", ()), 1)
    )
    continuity_mounts = (
        (f"continuity:{key}", record, "Installed continuity source")
        for key, record in model_sources.items()
    )
    known = {_page_key(row["url"]) for row in inventory.values()}
    for key, record, route in (*notion_mounts, *npc_mounts, *continuity_mounts):
        if isinstance(record, dict) and (identifier := _page_key(record.get("url"))) and identifier not in known:
            locator = record.get("locator")
            inventory[key] = {"kind": "notion_page", "url": notion(identifier),
                              "locator": locator if text(locator) else key, "route": route}
            known.add(identifier)
    if policy.get("nemesis", {}).get("campaign_id"):
        inventory["nemesis_save"] = {
            "kind": "nemesis_save", "url": PAGES["npc_register"], "locator": "Configured Universe 2 Nemesis save",
            "route": "Read-only private Nemesis adapter; the linked Notion NPC register is the identity authority",
        }
    if policy.get("continuity", {}).get("model_file"):
        inventory["continuity_model"] = {
            "kind": "continuity_model", "url": PAGES["lane_router"], "locator": "Configured Universe 2 continuity model",
            "route": "Read-only installed continuity model; the linked Notion lane router is the route authority",
        }
    for key, binding in policy.get("source_bindings", {}).items():
        if text(key) and isinstance(binding, dict) and all(text(binding.get(field)) for field in ("kind", "url", "locator")):
            inventory[key] = binding
    return inventory


def _native_source_probe(policy):
    def probe(dependency, ref, context):
        if dependency["id"] == "nemesis_save" and dependency["kind"] == "nemesis_save":
            from .gm_nemesis import inspect_nemesis_npc

            source = policy.get("nemesis", {})
            npc = next(iter(source.get("npc_ids", ())), None)
            if npc is None or not source.get("campaign_id"):
                return {"state": "not_configured"}
            result = inspect_nemesis_npc(source["campaign_id"], npc)
            status = result.get("status")
            if status == "found":
                return {"state": "read", "source_sha256": evidence_digest(result)}
            if status == "not_found":
                if result.get("error") == "Campaign save not found":
                    return {"state": "not_found", "provider_state": "save_not_found"}
                return {"state": "not_accessible", "provider_state": "npc_not_found"}
            if status == "needs_migration":
                return {"state": "not_accessible", "provider_state": "needs_migration"}
            return {"state": "unavailable", "provider_state": "unavailable"}
        if dependency["id"] == "continuity_model" and dependency["kind"] == "continuity_model":
            from .gm_planning import material

            path = policy.get("continuity", {}).get("model_file")
            if not path:
                return {"state": "not_configured"}
            model = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            material(model)
            return {"state": "read", "source_sha256": evidence_digest(model)}
        return {"state": "unprobed"}

    return probe


def _tool_scope_policy(scopes):
    compiled = {}
    for scope, policy in scopes.items():
        for tool, binding in (("preview_gm_rule", "sheets"), ("read_gm_npc", "nemesis"),
                              ("preview_gm_continuity", "continuity"), ("route_campaign_recovery", "s076_recovery"),
                              (TOOL, "campaign_inspections")):
            if policy.get(binding):
                compiled.setdefault(tool, []).append(scope)
    return compiled


def _installed_backends():
    return tuple(name for name in INSPECTIONS if callable(inspection_evaluator(name)))


def add_campaign_inspection_tool(server, scopes, *, skill_loader=None, source_reader=None,
                                 verification=None, verification_key=None, project_replay=None,
                                 project_attest=None):
    if scopes.get(LIVE_SCOPE, {}).get("campaign_inspections") is not True:
        return
    from mcp.types import ToolAnnotations
    from .gm_inspection_diagnostics import make_notion_source_probe, mcp_registry_probe, mcp_verification_probe
    from .gm_tools import notion_call

    policy = scopes[LIVE_SCOPE]
    installation = policy.get("installation") or {}
    release = installation.get("release") or os.getenv("GM_INSPECTION_RELEASE") or None
    client = installation.get("client") or os.getenv("GM_INSPECTION_CLIENT") or None
    verification_path = installation.get("verification_path") or os.getenv("GM_INSPECTION_VERIFICATION_PATH")
    if verification is None and verification_path and isinstance(verification_key, bytes) and len(verification_key) >= 32:
        verification = mcp_verification_probe(verification_path, verification_key, release=release, client=client)

    installed = mcp_registry_probe(server, release, client, _tool_scope_policy(scopes), verification,
                                   backend_operations=_installed_backends)
    inventory = _source_inventory(policy)
    probe = make_notion_source_probe(inventory, source_reader or notion_call, native_probe=_native_source_probe(policy))
    sessions = InspectionSessions(skill_loader=skill_loader, historical_sheet_url=policy.get("historical_sheet_url"),
                                  registry_probe=installed, source_probe=probe, source_inventory=inventory,
                                  project_replay=project_replay, project_attest=project_attest)

    def run(scope: str, request: str, inspection: str | None = None, source_readback: dict | None = None) -> dict:
        return sessions.route(scope, request, inspection, source_readback)

    server.add_tool(run, name=TOOL, description=route_campaign_inspection.__doc__,
                    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
