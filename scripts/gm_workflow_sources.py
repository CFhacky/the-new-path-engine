"""Read the existing New Path routing and recordkeeping authorities for a workflow."""

import re
from urllib.parse import urlsplit

from .gm_catalog import norm, open_source
from .gm_table_evidence import validate_context


def notion(page_id):
    return f"https://app.notion.com/p/{page_id}"


PAGES = {key: notion(identifier) for key, identifier in {
    "campaign_router": "388e821484b081ad9acce6b3dd09f790",
    "lane_router": "388e821484b081c38768c95147c11b31",
    "resume_router": "3c4e821484b08106ae12f50082ed43ff",
    "play_contract": "3c4e821484b0818f93c0df1da2e52043",
    "session_operations": "388e821484b081bd8fe2dae92dc6ba28",
    "recordkeeping": "430e821484b08148b6f0dc50ed9b7d00",
    "handoff_format": "430e821484b081069f11d7c27860a638",
    "session_end": "385e821484b081fa85a1c1dff8c9da56",
    "shared_close_register": "430e821484b081b4b823ef0dfdc1941d",
    "civilian_npcs": "42fe821484b081558626f244fa78ba3e",
    "npc_realization": "39ce821484b0813d8df6dfe514220159",
    "conversion_dictionary": "3b7e821484b0812a84aec9dc36ae34cc",
    "fused_chassis": "38fe821484b081b09b2be3ac1cfbd6fd",
    "talent_catalog": "37ce821484b081d3ab92fb245a10f9a1",
    "tinderbox_atlas": "396e821484b081f3a85ed13f2eafc928",
    "knowledge_propagation": "344e821484b081eba4a4c15f221789c5",
    "messaging_baselines": "344e821484b081bfb9fffd01fab6842b",
    "day_number_sync": "344e821484b08175a14fdb4b723167bf",
    "consequence_queue": "3c2e821484b081d9821ccefb6f8e5616",
    "empire_turn": "37de821484b0817b9dcce11f6432e8e1",
    "baen_finance_ledger": "341e821484b081a9b91be3e4102c6848",
    "esamt_finance_authority": "372e821484b08145a784ebd92a58e8a5",
    "session_logs": "f22e4fa410384d6cbf2f2339e7b9aed4",
    "session_prose": "470d0ccb2e0a40bf80664dcc65e4bbc5",
    "canon_change_log": "a0608e73cc4c4a6484ee783a69d93ee2",
    "npc_register": "992b250e9b6149f88704fc1f03af711a",
    "faction_register": "595b7b6320ca4df9939cc475e67e870d",
    "faction_beliefs": "a6a1f5c8fccc494ab898929a3ed591b2",
    "triggers": "dcf33370af614f7cb716118fb921e074",
    "consequences": "a258210ad479457c86202f04ffd6ee0b",
    "artifacts": "42ae280934254a639dd3c81e28396bf6",
    "locations": "3530d09ebe4242acb8e89252fc6ff9de",
    "business_registry": "8ba47f60efe14c839fe14561543e07d1",
    "gm_desk": "430e821484b081f5bb52ff685b650ca7",
    "shivan_adventure_index": "430e821484b081e68818d9d2b6cc2dd8",
}.items()}
BASE_ROLES = ("campaign_router", "lane_router", "resume_router", "play_contract", "session_operations", "recordkeeping")

WORKFLOW_PAGES = {
    "encounter": ("fused_chassis", "talent_catalog"),
    "resume": ("handoff_format",),
    "npc_scene": ("civilian_npcs", "npc_realization", "knowledge_propagation"),
    "investigation": ("knowledge_propagation",),
    "dispatch": ("knowledge_propagation", "messaging_baselines"),
    "delegation": ("knowledge_propagation", "messaging_baselines", "tinderbox_atlas"),
    "downtime": ("day_number_sync", "consequence_queue", "knowledge_propagation", "tinderbox_atlas"),
    "logistics": ("day_number_sync", "tinderbox_atlas"),
    "treasury": (),
    "project": ("tinderbox_atlas",),
    "ruling": ("conversion_dictionary",),
    "handoff": ("handoff_format", "session_end", "shared_close_register"),
}

RECORDS = {
    "encounter": ("artifacts",),
    "resume": (),
    "npc_scene": ("npc_register", "knowledge_propagation"),
    "investigation": ("knowledge_propagation", "faction_beliefs"),
    "dispatch": ("knowledge_propagation",),
    "delegation": ("faction_register", "faction_beliefs", "knowledge_propagation"),
    "downtime": ("triggers", "consequences", "knowledge_propagation"),
    "logistics": ("locations",),
    "treasury": ("canon_change_log",),
    "project": ("locations", "business_registry"),
    "ruling": ("canon_change_log",),
    "handoff": ("session_logs", "session_prose", "canon_change_log", "shared_close_register"),
}

# Exact lane families from the published routers. Resolve their current URL from the live link.
LANES = {
    "arik hell": "arik avernus",
    "arik surface": "arik surface",
    "arik three teeth skerry": "arik three teeth skerry",
    "shivan": "shivan waterdeep",
    "jormun": "jormun eastern anauroch",
}
LANE_ALIASES = {"arik avernus": "arik hell", "arik span roc": "arik span",
                "shivan waterdeep": "shivan", "jormun eastern anauroch": "jormun"}

_NOTION_ID = re.compile(r"(?i)(?<![a-f0-9])([a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$")
_FREEZE = re.compile(r"\b(?:exact (?:live freeze|resume point|scene boundary)|recovery boundary)\b", re.I)
_PHASE_ZERO = re.compile(r"\b(?:no (?:phase\s*0 rerun|rerun of phase\s*0)|(?:do not|never) rerun phase\s*0)\b", re.I)
_DATE = re.compile(r"\b(?:no date advance|do not advance (?:the )?date)\b", re.I)
_SESSION = re.compile(r"\bS[0-9]{3,}\b", re.I)
_RECOVERY_BOOT = re.compile(r"\bpost[ -](S[0-9]{3,})\s+recovery boot\b", re.I)
_RECOVERED_CLOSE = re.compile(r"\bsession (S[0-9]{3,})\s+recovered canon close\b", re.I)


def workflow_lane(value):
    lane = norm(value)
    return LANE_ALIASES.get(lane, lane)


def _page_key(url):
    if not isinstance(url, str):
        return None
    address = urlsplit(url)
    if address.scheme != "https" or address.hostname not in {"app.notion.com", "notion.so", "www.notion.so"} or address.username:
        return None
    match = _NOTION_ID.search(address.path.rstrip("/"))
    return match[1].replace("-", "").lower() if match else None


def _label(value):
    return norm(re.sub(r"<[^>]+>", "", value)) if isinstance(value, str) else ""


def _span_row(ref):
    first_cell = ref["line"].strip().lstrip("|").split("|", 1)[0]
    return (_label(first_cell) + " ").startswith("span roc ")


def _exact_lane(lane, labels):
    if lane == "arik span":
        return "lane_router", {ref["id"] for ref in labels.get("lane_router", ())
                               if _span_row(ref)
                               and re.match(r"s\d+\b", _label(ref["label"]))
                               and "span lane" in _label(ref["label"])}
    prefix = LANES.get(lane)
    return "resume_router", {ref["id"] for ref in labels.get("resume_router", ()) if prefix
                             and ref.get("kind") == "child_page" and (_label(ref["label"]) + " ").startswith(prefix + " ")}


def _snapshot_refs(lane, labels):
    if lane == "arik span":
        return [ref for ref in labels.get("lane_router", ())
                if _span_row(ref)
                and ("owner calls" in _label(ref["label"]) or _label(ref["label"]) == "rulings")]
    return [ref for ref in labels.get("lane", ()) if _label(ref["line"]).startswith("snapshot authority ")]


def _named_snapshot(body):
    lines = body.splitlines()
    for index, line in enumerate(lines):
        normalized = _label(line)
        if normalized == "snapshot authority":
            following = next((note.strip() for note in lines[index + 1:] if note.strip()), "")
            return following[:500]
        if normalized.startswith("snapshot authority "):
            return line.strip()[:500]
    return None


def _current_checkpoint(lane, expected_id, bodies, labels, *, phase_zero=None):
    """Derive a current checkpoint only from the controlling route or card."""
    if lane == "arik span":
        anchors = [item for item in labels["lane_router"]
                   if item["id"] == expected_id and _span_row(item)]
        ids = {found[0].upper() for item in anchors if (found := _SESSION.match(item["label"]))}
        source, locator = PAGES["lane_router"], "Span / ROC checkpoint link"
    elif lane == "arik hell":
        refs = _snapshot_refs(lane, labels)
        boots = {found[1].upper() for ref in refs if (found := _RECOVERY_BOOT.search(_label(ref["label"])))}
        closes = {found[1].upper() for ref in refs if (found := _RECOVERED_CLOSE.search(_label(ref["label"])))}
        ids = boots & closes if _FREEZE.search(bodies["lane"]) else set()
        source, locator = notion(expected_id), "Snapshot authority and Exact live freeze"
    elif lane == "shivan" and phase_zero and "shivan_phase_zero" in bodies:
        ids = {phase_zero["session"]}
        source, locator = PAGES["shivan_adventure_index"], "Nethpranter holding cellar Phase 0 link"
    else:
        exact = [line for line in bodies["lane"].splitlines()
                 if re.match(r"^[#* ]*exact (?:live freeze|resume point|scene boundary)\b", line, re.I)]
        ids = {found[0].upper() for line in exact for found in _SESSION.finditer(line)}
        source, locator = notion(expected_id), "Exact resume boundary"
    if len(ids) == 1:
        return {"id": next(iter(ids)), "source": source, "locator": locator}
    return None


def _shivan_phase_zero(labels, body):
    section = re.search(r"(?m)^## Nethpranter holding cellar\s*\n([\s\S]*?)(?=^## |\Z)", body)
    if not section:
        return None
    match = re.search(r"\bbinding (S[0-9]{3,}) Phase 0\b", section[1], re.I)
    if not match:
        return None
    session = match[1].upper()
    links = {row["id"] for row in labels if _label(row["label"]).startswith(f"{session.lower()} phase 0 ")
             and row["label"] in section[1] and "nethpranter cellar" in _label(row["label"])}
    if len(links) == 1:
        return {"session": session, "url": notion(next(iter(links)))}
    return None


def read_workflow_sources(context, workflow, *, lane_source=None, source_reads=None, options=None, opener=open_source):
    """Open the lane and its exact governing authorities without writing to them."""
    context = validate_context(context)
    if workflow not in WORKFLOW_PAGES:
        raise ValueError("Unknown New Path workflow")
    if norm(context["universe"]) not in {"u2", "universe 2", "the new path universe 2"}:
        raise ValueError("These runtime locations govern New Path Universe 2")
    if source_reads is not None and not isinstance(source_reads, dict):
        raise ValueError("Sources must be keyed by their canonical URL")
    if options is not None and not isinstance(options, dict):
        raise ValueError("Workflow options must be an object")
    packets = {}
    for ref, packet in (source_reads or {}).items():
        identifier = _page_key(ref)
        if identifier:
            canonical = notion(identifier)
            if canonical in packets and packets[canonical] != packet:
                raise ValueError("Conflicting reads for the same Notion page")
            packets[canonical] = packet
    lane = workflow_lane(context["lane"])
    reads, errors, bodies, edges, labels = [], [], {}, {}, {}

    def read(role, url):
        source = packets.get(url)
        original = isinstance(source, dict) and any(key in source for key in ("id", "markdown", "metadata", "content", "structuredContent"))
        try:
            if original:
                from .gm_campaign_inspections import _original_page

                body, proof = opener(url, packets | {url: _original_page(url, source)})
                if isinstance(proof, dict) and proof.get("method") == "host-supplied source read":
                    proof = proof | {"method": "host-supplied Notion readback"}
            else:
                body, proof = opener(url, packets)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            if not original:
                raise
            body, proof = "", {"method": "host-supplied Notion readback", "error": str(exc)}
        if (isinstance(body, str) and isinstance(proof, dict) and body.strip()
                and proof.get("complete") is True and proof.get("url") == url
                and re.fullmatch(r"[a-f0-9]{64}", str(proof.get("sha256")))):
            reads.append({"role": role, "url": url, "method": proof.get("method"), "sha256": proof.get("sha256"),
                          "complete": True})
            bodies[role] = body
            edges[role] = {_page_key(ref) for ref in proof.get("notion_links", ()) if ref is not None}
            labels[role] = [link | {"id": linked} for link in proof.get("notion_link_labels", ())
                            if isinstance(link, dict) and (linked := _page_key(link.get("url"))) in edges[role] and linked]
        else:
            reads.append({"role": role, "url": url, "complete": False,
                          "method": proof.get("method") if isinstance(proof, dict) else None})
            error = proof.get("error") if isinstance(proof, dict) else None
            errors.append({"role": role, "url": url, "reason": error or "Open the complete governing source."})

    for role in BASE_ROLES:
        read(role, PAGES[role])

    index_role, matches = _exact_lane(lane, labels)
    if len(matches) != 1:
        errors.append({"role": "lane", "url": PAGES[index_role],
                       "reason": "The live router does not identify one exact authority for this lane."})
    else:
        expected_id = next(iter(matches))
        if lane_source is not None and _page_key(lane_source) != expected_id:
            errors.append({"role": "lane", "url": PAGES[index_role],
                           "reason": "Requested page is outside the selected lane or is not its controlling card."})
        else:
            read("lane", notion(expected_id))

    snapshot_roles = []
    if "lane" in bodies:
        refs = {ref["id"]: ref for ref in _snapshot_refs(lane, labels) if ref["id"] != expected_id}
        if not refs:
            gap = {"role": "snapshot", "url": notion(expected_id),
                   "reason": "Read the exact named authorities in the selected lane's Snapshot authority. This route does not establish their identities."}
            if (named := _named_snapshot(bodies["lane"])):
                gap["required_references"] = named
            errors.append(gap)
        for i, identifier in enumerate(refs, 1):
            role = f"snapshot_authority_{i}"
            snapshot_roles.append(role)
            read(role, notion(identifier))

    phase_zero = None
    if lane == "shivan" and workflow == "resume" and "lane" in bodies:
        for parent, role in (("session_operations", "gm_desk"), ("gm_desk", "shivan_adventure_index")):
            if _page_key(PAGES[role]) in edges.get(parent, set()):
                read(role, PAGES[role])
        if "shivan_adventure_index" in bodies:
            phase_zero = _shivan_phase_zero(labels["shivan_adventure_index"], bodies["shivan_adventure_index"])
        if phase_zero:
            read("shivan_phase_zero", phase_zero["url"])

    workflow_pages = WORKFLOW_PAGES[workflow]
    if lane == "arik hell" and workflow in {"delegation", "project", "downtime"}:
        workflow_pages += ("empire_turn",)
    if workflow == "treasury":
        specialty = (options or {}).get("specialty")
        if specialty == "business":
            workflow_pages += ("baen_finance_ledger",)
        elif specialty == "esamt":
            workflow_pages += ("esamt_finance_authority",)
        else:
            errors.append({"role": "account_authority", "reason": "Name the business or ESAMT authority for this account."})
    for role in workflow_pages:
        read(role, PAGES[role])

    destinations = []
    for role in RECORDS[workflow]:
        url = PAGES[role]
        if _page_key(url) in edges.get("recordkeeping", set()):
            destinations.append({"role": role, "url": url, "authority": PAGES["recordkeeping"]})
        else:
            errors.append({"role": role, "url": url, "reason": "The current recordkeeping standard does not link this destination."})

    freeze = {"status": "unconfirmed", "prohibitions": [], "source": None}
    for role in ("lane", *snapshot_roles):
        body = bodies.get(role, "")
        if _FREEZE.search(body) and freeze["source"] is None:
            freeze.update(status="source_read", source=next(row["url"] for row in reads if row["role"] == role))
        for rule, pattern in (("phase_0_rerun", _PHASE_ZERO), ("date_advance", _DATE)):
            if pattern.search(body) and rule not in freeze["prohibitions"]:
                freeze["prohibitions"].append(rule)
    if lane == "arik span" and "lane" in bodies and freeze["status"] == "unconfirmed":
        freeze.update(status="accepted_close", source=notion(expected_id))
    result = {"complete": not errors, "reads": reads, "errors": errors, "destinations": destinations,
              "freeze": freeze, "writes": 0}
    if "lane" in bodies and (checkpoint := _current_checkpoint(lane, expected_id, bodies, labels,
                                                                phase_zero=phase_zero)):
        result["checkpoint"] = checkpoint
    return result
