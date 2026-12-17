"""Read-only deployment, source access, and project regression diagnostics."""

from collections.abc import Mapping
from hashlib import sha256
from hmac import compare_digest, digest
from json import loads
from pathlib import Path
from re import fullmatch

from .gm_table_evidence import evidence_digest, object_fields, require, source_reference, text, validate_context
from .gm_workflow_sources import _page_key


LIVE_SCOPE = "universe-2-readonly"
BOUNDARY = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False, "writes_authorized": False}
PROJECTS = ("archivist-of-baen", "claude-web")
SOURCE_KINDS = {"notion_page", "notion_register", "sheet", "nemesis_save", "continuity_model", "native_source"}
SOURCE_STATES = {"read", "not_configured", "not_accessible", "not_found", "unavailable", "wrong_source", "unprobed"}
NOTION_ID = r"(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})"
EFFECTS = ("writes", "rolls", "time_advanced", "played")


def _diagnostic(status, **fields):
    return {"status": status, **fields, **BOUNDARY}


def _sha256(value):
    return isinstance(value, str) and fullmatch(r"[a-f0-9]{64}", value) is not None


def _error(exc):
    return _diagnostic("invalid_request", error=str(exc) if isinstance(exc, ValueError) else "Invalid diagnostic fields")


def _live_context(value):
    context = validate_context(value)
    require(context["universe"].casefold() in {"u2", "universe 2"}, "This diagnostic uses the private Universe 2 scope")
    return context


def mcp_verification_probe(path, key, *, release, client):
    """Load the latest privately issued verification sidecar for this installation."""
    path = Path(path)

    def read_verification():
        try:
            with path.open("rb") as stream:
                signed = loads(stream.read(16_384))
            object_fields(signed, ("receipt", "signature"))
            receipt = signed["receipt"]
            object_fields(receipt, ("receipt_sha256", "release", "client", "scope", "project", "verified_at"),
                          ("url",))
            if receipt["release"] != release or receipt["client"] != client or not _sha256(signed["signature"]):
                return None
            payload = b"new-path-mcp-installation-verification-v1\x00" + bytes.fromhex(evidence_digest(receipt))
            return receipt if compare_digest(signed["signature"], digest(key, payload, sha256).hex()) else None
        except (KeyError, OSError, TypeError, ValueError):
            return None

    return read_verification


def mcp_registry_probe(server, release, client, scopes, verification=None, *, backend_operations=None):
    """Read FastMCP's registered tools when called, using the deployed scope policy."""
    def read_registry():
        scope_policy = scopes() if callable(scopes) else scopes
        operations = []
        for tool in sorted(server._tool_manager.list_tools(), key=lambda item: item.name):
            annotations = tool.annotations
            grants = scope_policy.get(tool.name)
            operations.append({"name": tool.name,
                               "read_only": getattr(annotations, "readOnlyHint", None),
                               "allowed_scopes": sorted(set(grants)) if grants is not None else None,
                               "parameters_sha256": evidence_digest(tool.parameters)})
        receipt = verification() if callable(verification) else None
        if isinstance(receipt, Mapping):
            receipt = {key: receipt[key] for key in ("receipt_sha256", "release", "client", "scope", "project", "verified_at", "url")
                       if key in receipt}
        backend = backend_operations() if callable(backend_operations) else backend_operations
        return {"release": release, "client": client, "operations": operations,
                "backend_operations": sorted(set(backend or ())), "verification": receipt}

    return read_registry


def inspect_installed_capabilities(request: dict, *, registry_probe=None) -> dict:
    """List operations actually registered at the host answering this request."""
    try:
        object_fields(request, (), ("scope", "context"))
        if "context" in request:
            _live_context(request["context"])
        scope = request.get("scope", LIVE_SCOPE)
        require(text(scope), "Provide the installed client scope")
    except (KeyError, TypeError, ValueError) as exc:
        return _error(exc)
    if registry_probe is None:
        return _diagnostic("unprobed", scope=scope, operations=[], mcp_operation_count=0,
                           backend_operations=[], backend_operation_count=0, verification=None,
                           reason="The current installation did not supply its live registry")
    try:
        snapshot = registry_probe()
        operations = []
        declared = set()
        for operation in snapshot["operations"]:
            grants = operation["allowed_scopes"]
            declared.update(grants or ())
            if grants is None or scope in grants:
                operations.append({"name": operation["name"], "read_only": operation["read_only"],
                                   "allowed_scopes": grants,
                                   "parameters_sha256": operation["parameters_sha256"]})
        grant_known = scope in declared
        verification = snapshot.get("verification")
        if not (grant_known and isinstance(verification, dict) and _sha256(verification.get("receipt_sha256"))
                and text(snapshot["release"]) and verification.get("release") == snapshot["release"]
                and verification.get("client") == snapshot["client"] and verification.get("scope") == scope
                and text(verification.get("project")) and text(verification.get("verified_at"))):
            verification = None
        backend = snapshot.get("backend_operations", []) if scope == LIVE_SCOPE else []
        manifest = {"scope": scope, "release": snapshot["release"], "client": snapshot["client"],
                    "client_scope": "declared" if grant_known else "unreported",
                    "authorized_scopes": sorted(declared) if grant_known else [],
                    "operations": operations, "mcp_operation_count": len(operations),
                    "backend_operations": backend, "backend_operation_count": len(backend),
                    "verification": verification}
        return _diagnostic("listed", **manifest, manifest_sha256=evidence_digest(manifest))
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return _diagnostic("unavailable", scope=scope, operations=[], mcp_operation_count=0,
                           backend_operations=[], backend_operation_count=0, verification=None,
                           reason="The live host registry could not be read")


def make_notion_source_probe(configured_sources, reader, *, native_probe=None):
    """Probe only exact host-configured records through its existing read credentials.

    The mapping is keyed by dependency ID. Each configured record contains the
    source kind, exact URL, locator, and optional established route label. A
    register may pin a child data source ID for one read-only query. A trusted
    native probe may implement non-Notion reads for those same bindings.
    """
    from .gm_tools import ProviderError

    def probe(dependency, ref, context):
        configured = configured_sources() if callable(configured_sources) else configured_sources
        target = configured.get(dependency["id"])
        if not target:
            return {"state": "not_configured"}
        route = target.get("route")
        metadata = {"route": route} if text(route) else {}
        if (target["kind"] != dependency["kind"] or target["locator"] != ref["locator"]
                or target.get("context", context) != context):
            return metadata | {"state": "wrong_source"}
        try:
            if dependency["kind"] in {"notion_page", "notion_register", "sheet"}:
                page_id = _page_key(target["url"])
                if page_id is None or page_id != _page_key(ref["url"]):
                    return metadata | {"state": "wrong_source"}
                notion_object = target.get("notion_object", "page")
                collection = {"page": "pages", "database": "databases", "data_source": "data_sources"}.get(notion_object)
                if not collection or (notion_object != "page" and dependency["kind"] != "notion_register"):
                    return metadata | {"state": "wrong_source"}
                page = reader(f"/{collection}/{page_id}", method="GET")
                if (not isinstance(page, dict) or page.get("object") != notion_object
                        or not isinstance(page.get("id"), str) or page["id"].replace("-", "").lower() != page_id):
                    return metadata | {"state": "wrong_source"}
                if page.get("archived") or page.get("in_trash"):
                    return metadata | {"state": "not_accessible"}
                query_source = target.get("query_data_source")
                if query_source is None:
                    return metadata | {"state": "read", "source_sha256": evidence_digest(page), "read_kind": notion_object}
                if not isinstance(query_source, str) or not fullmatch(NOTION_ID, query_source):
                    return metadata | {"state": "wrong_source"}
                data_source = query_source.replace("-", "").lower()
                children = page.get("data_sources", []) if notion_object == "database" else []
                exact_child = any(isinstance(child, dict) and isinstance(child.get("id"), str)
                                  and child["id"].replace("-", "").lower() == data_source for child in children)
                if dependency["kind"] != "notion_register" or not (
                        exact_child or (notion_object == "data_source" and data_source == page_id)):
                    return metadata | {"state": "wrong_source"}
                readback = reader(f"/data_sources/{data_source}/query", {"page_size": 1}, method="POST")
                if (not isinstance(readback, dict) or readback.get("object") != "list"
                        or not isinstance(readback.get("results"), list) or len(readback["results"]) > 1):
                    return metadata | {"state": "unavailable"}
                return metadata | {"state": "read", "read_kind": "notion_query",
                                   "source_sha256": evidence_digest({"authority": page, "sample": readback})}
            if target["url"] != ref["url"]:
                return metadata | {"state": "wrong_source"}
            if native_probe is None:
                return metadata | {"state": "unprobed"}
            return metadata | native_probe(dependency, ref, context)
        except ProviderError as exc:
            if exc.status in (401, 403, 404):
                return metadata | {"state": "not_accessible", "provider_status": exc.status}
            status = {"provider_status": exc.status} if type(exc.status) is int else {}
            return metadata | status | {"state": "unavailable"}
        except (KeyError, OSError, TypeError, ValueError):
            return metadata | {"state": "unavailable"}

    return probe


def inspect_source_bindings(request: dict, *, source_probe=None) -> dict:
    """Read the listed dependencies using the current host's authorized bindings."""
    try:
        object_fields(request, ("context", "sources", "dependencies"))
        context = _live_context(request["context"])
        dependencies = request["dependencies"]
        require(isinstance(dependencies, list) and 0 < len(dependencies) <= 24, "Supply one to twenty-four dependencies")
        checked = []
        seen = set()
        for dependency in dependencies:
            object_fields(dependency, ("id", "kind", "source"))
            identifier = dependency["id"]
            require(text(identifier) and identifier not in seen, "Each dependency requires a distinct stable ID")
            require(dependency["kind"] in SOURCE_KINDS, "Unsupported dependency kind")
            ref = source_reference(request["sources"], dependency["source"], context, require_context=True)
            checked.append((dependency, ref))
            seen.add(identifier)
    except (KeyError, TypeError, ValueError) as exc:
        return _error(exc)
    results = []
    for dependency, ref in checked:
        try:
            outcome = source_probe(dependency, ref, context) if source_probe else {"state": "unprobed"}
        except (KeyError, OSError, TypeError, ValueError):
            outcome = {"state": "unavailable"}
        if not isinstance(outcome, dict) or outcome.get("state") not in SOURCE_STATES:
            outcome = {"state": "unavailable"}
        state = outcome["state"]
        if state == "read" and not _sha256(outcome.get("source_sha256")):
            state = "unavailable"
        report = {"id": dependency["id"], "kind": dependency["kind"], "source": ref, "state": state}
        if state == "read":
            report["source_sha256"] = outcome["source_sha256"]
            if text(outcome.get("read_kind")):
                report["read_kind"] = outcome["read_kind"]
        if text(outcome.get("route")):
            report["authorized_route"] = outcome["route"]
        if type(outcome.get("provider_status")) is int:
            report["provider_status"] = outcome["provider_status"]
        if outcome.get("provider_state") in {"save_not_found", "npc_not_found", "needs_migration", "unavailable"}:
            report["provider_state"] = outcome["provider_state"]
        results.append(report)
    states = {entry["state"] for entry in results}
    status = "read" if states == {"read"} else "unprobed" if states == {"unprobed"} else "dependencies_unresolved"
    return _diagnostic(status, context=context, dependencies=results)


def _normalized_receipt(receipt, case, context):
    fields = ("project", "execution", "operation", "case_sha256", "context", "scope", "release", "authorship",
              "controlling_sources", "result", "visibility", "effects", "receipt_sha256")
    object_fields(receipt, fields, ("attestation",))
    require(receipt["project"] in PROJECTS and receipt["execution"] in {"project", "launcher", "worker"},
            "Receipt must identify the actual execution surface")
    require(receipt["case_sha256"] == case["case_sha256"] and receipt["context"] == context
            and receipt["operation"] == case["operation"] and receipt["scope"] == LIVE_SCOPE,
            "Receipt must match the exact replay, campaign checkpoint and scope")
    require(text(receipt["release"]) and (case.get("release") in (None, receipt["release"])),
            "Receipt must identify the requested release")
    authorship = receipt["authorship"]
    object_fields(authorship, ("client", "project_id", "turn_id"))
    require(all(text(value) for value in authorship.values()), "Receipt must identify its client, project and turn")
    require(receipt["execution"] != "project" or authorship["client"] == receipt["project"],
            "Project execution requires matching client authorship")
    wanted_digest = evidence_digest({key: receipt[key] for key in fields if key != "receipt_sha256"})
    require(wanted_digest == receipt["receipt_sha256"], "Receipt digest does not match its exact contents")
    sources = receipt["controlling_sources"]
    require(isinstance(sources, list), "Receipt must include controlling source records")
    opened = {}
    for ref in sources:
        object_fields(ref, ("id", "kind", "url", "locator", "sha256"))
        require(text(ref["id"]) and ref["id"] not in opened and _sha256(ref["sha256"]),
                "Every controlling source requires a unique identity and exact digest")
        source_reference({ref["id"]: ref}, ref["id"], context)
        opened[ref["id"]] = ref
    visibility = receipt["visibility"]
    object_fields(visibility, ("private_result_sha256", "public_result", "redacted_source_ids"))
    redactions = visibility["redacted_source_ids"]
    require(evidence_digest(receipt["result"]) == visibility["private_result_sha256"]
            and isinstance(redactions, list) and all(text(item) and item in opened for item in redactions)
            and len(set(redactions)) == len(redactions), "Visibility must bind the private result and exact redactions")
    effects = receipt["effects"]
    object_fields(effects, EFFECTS)
    require(type(effects["writes"]) is int and effects["writes"] >= 0
            and type(effects["rolls"]) is int and effects["rolls"] >= 0
            and type(effects["time_advanced"]) is bool and type(effects["played"]) is bool,
            "Receipt must report exact effect counts and flags")
    return {"release": receipt["release"], "scope": receipt["scope"],
            "controlling_sources": opened, "result": receipt["result"],
            "visibility": visibility | {"redacted_source_ids": sorted(redactions)}, "effects": effects}


def compare_project_regression(request: dict, *, replay=None, attest=None) -> dict:
    """Replay or compare one exact GM request in both private project surfaces.

    An adapter supplied by the host may replay each project and attest the
    captured turn and current release. User-supplied transcripts can establish
    parity and expose divergence but alone cannot verify live project use.
    """
    from .gm_campaign_inspections import INSPECTIONS, TOOL
    from .gm_tools import ProviderError

    try:
        object_fields(request, ("context", "case"), ("transcripts",))
        context = _live_context(request["context"])
        case = request["case"]
        object_fields(case, ("operation", "input"), ("release",))
        require(text(case["operation"]) and isinstance(case["input"], dict), "Provide the exact operation and inputs")
        allowed = (set(INSPECTIONS) | {TOOL, "route_campaign_recovery", "preview_gm_rule", "read_gm_npc",
                                      "preview_gm_continuity"}) - {"compare_project_regression"}
        require(case["operation"] in allowed, "Choose an installed read-only replay operation")
        require(case["input"].get("scope", LIVE_SCOPE) == LIVE_SCOPE
                and case["input"].get("context", context) == context,
                "Replay inputs must retain the authorized checkpoint and scope")
        require("release" not in case or text(case["release"]), "Provide a stable release identifier")
        digest = evidence_digest({"context": context, "scope": LIVE_SCOPE, "case": case})
        case = case | {"case_sha256": digest}
        transcripts = request.get("transcripts", [])
        require(isinstance(transcripts, list) and len(transcripts) <= len(PROJECTS), "Provide one receipt per project")
        records = {}
        for transcript in transcripts:
            project = transcript.get("project") if isinstance(transcript, dict) else None
            require(project in PROJECTS and project not in records, "A project receipt is duplicated or unknown")
            records[project] = transcript
    except (KeyError, TypeError, ValueError) as exc:
        return _error(exc)

    captures = []
    compared = {}
    for project in PROJECTS:
        receipt = records.get(project)
        if receipt is None and replay is not None:
            try:
                receipt = replay(project, case, context, LIVE_SCOPE)
            except (OSError, ProviderError):
                captures.append({"project": project, "state": "unavailable"})
                continue
        if receipt is None:
            captures.append({"project": project, "state": "awaiting_project_receipt"})
            continue
        try:
            normalized = _normalized_receipt(receipt, case, context)
            require(receipt["project"] == project, "Replay returned a different project")
        except (KeyError, TypeError, ValueError) as exc:
            captures.append({"project": project, "state": "invalid_receipt", "error": _error(exc)["error"]})
            continue
        compared[project] = normalized
        state = "launcher_only" if receipt["execution"] != "project" else "project_unattested"
        if receipt["execution"] == "project" and attest is not None:
            try:
                if attest(project, receipt) is True:
                    state = "project_verified"
            except (OSError, ProviderError):
                pass
        captures.append({"project": project, "state": state, "authorship": receipt["authorship"],
                         "execution": receipt["execution"], "receipt_sha256": receipt["receipt_sha256"]})

    differences = []
    if set(compared) == set(PROJECTS):
        original, candidate = (compared[project] for project in PROJECTS)
        differences = [field for field in original if evidence_digest(original[field]) != evidence_digest(candidate[field])]
    violations = [project for project, receipt in compared.items()
                  if any(receipt["effects"][name] != BOUNDARY[name] for name in EFFECTS)]
    actual = all(capture["state"] == "project_verified" for capture in captures)
    if differences or violations:
        status = "regression"
    elif len(compared) != len(PROJECTS):
        status = "evidence_required"
    else:
        status = "verified" if actual else "matched_unattested"
    return _diagnostic(status, context=context, scope=LIVE_SCOPE, case=case, captures=captures,
                       compared_fields=list(next(iter(compared.values()), {})), differences=differences,
                       effect_violations=violations, actual_projects_verified=status == "verified")
