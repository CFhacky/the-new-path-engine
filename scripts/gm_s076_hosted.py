"""Expose the S076 recovery route only in the authenticated live campaign scope."""

import re
from urllib.parse import urlsplit


LIVE_SCOPE = "universe-2-readonly"
TOOL_NAME = "route_campaign_recovery"
IDENTIFIER = r"[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"
NOTION_GET = re.compile(rf"/(?:pages|databases|data_sources)/(?:{IDENTIFIER})|"
                        rf"/blocks/(?:{IDENTIFIER})/children|/pages/(?:{IDENTIFIER})/markdown")
NOTION_READ_QUERY = re.compile(rf"/data_sources/(?:{IDENTIFIER})/query")


def read_only_notion(call):
    """Limit the recovery provider to reads, including POST-based data-source queries."""
    def read(path, body=None, *, method=None):
        address = urlsplit(path)
        if address.scheme or address.netloc or address.fragment:
            raise ValueError("Recovery only accepts Notion API paths")
        verb = (method or ("POST" if body is not None else "GET")).upper()
        if verb == "GET" and body is None and NOTION_GET.fullmatch(address.path):
            return call(path, method="GET")
        if verb == "POST" and isinstance(body, dict) and NOTION_READ_QUERY.fullmatch(address.path):
            return call(path, body, method="POST")
        raise ValueError("Recovery may only read campaign sources")

    return read


def route_campaign_recovery(scope: str, request: str, source_readback: dict | None = None) -> dict:
    """Inspect Arik's held campaign checkpoint with no rolls, writing, or play.

    Pass the player's ordinary wording. Select this for a question about the
    next beat, relevant people, received information, or due and held events at
    Skyreach. If the service needs the project's authenticated Notion connection,
    it returns collecting_sources, an opaque recovery_id and next_reads. Execute
    those two reads, then call this tool with the SAME scope and request and
    source_readback containing recovery_id plus original pages in
    pages:{exact_url:original_fetch,...} and/or original triggers/deferred SQL results.
    One part also works; batches allow at most three original parts and must fit
    the returned character/byte limits. Repeat next_reads in this turn until
    reading_skills or prepared. Previously accepted parts stay
    in private memory; never copy the whole source packet or shorten source text.
    repair_required identifies an invalid original result; a rejected batch retains
    none of its new parts. An authentic fetch may omit id; never invent one.
    A token-only
    source_readback polls this recovery. start_collection:true starts a fresh
    collection explicitly. Collections expire after 20 minutes. Complete this
    read-only workflow yourself before answering or playing any scene. The final
    source submission automatically returns the first original skill-text tranche.
    Read every segment in full and execute next_call in this turn while the status
    is reading_skills and workflow_complete is false. Each reply carries at most
    18,000 original characters. Only the final tranche includes the bounded report
    and prepared status. Service loading or delivery alone does not mean you read
    the instructions. Token-only or read_prepared_report:true continues the first
    missing tranche. skill_cursor explicitly retries an identified tranche without
    increasing duplicate coverage. The one-shot original readback path remains
    available; read_full_prepared:true is an explicit diagnostic read of the cached
    canonical result, not a substitute for completing skill-text reading.

    If using functions.exec code mode, display only one skill-text reply per
    execution, including the final source submission's automatic first page.
    Decode the envelope once and emit every original segments[].content unchanged,
    with file/offset and continuation metadata. Do not also print the raw envelope
    or combine full replies in one output. No large output-budget override or
    persistent local storage is required. Read every segment before its next_call;
    if output truncates, retry that explicit skill_cursor. Other hosts may use
    their own complete-file reading facilities.
    """
    from .gm_tools import load_gm_skill, notion_call

    return recover(scope, request, source_readback=source_readback, notion_call=notion_call, skill_loader=load_gm_skill)


def recover(scope, request, *, source_readback=None, notion_call, skill_loader, collection_store=None):
    boundary = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False}
    if scope != LIVE_SCOPE:
        return {"status": "not_configured", **boundary}
    if not isinstance(request, str) or not request.strip() or len(request) > 2200:
        return {"status": "invalid_request", **boundary}

    from .gm_s076_router import matches_s076_recovery, route_s076_recovery
    from .gm_s076_sources import read_s076_project_sources, read_s076_sources, required_s076_project_reads

    def collections():
        from .gm_s076_collection import DEFAULT_COLLECTIONS
        return collection_store if collection_store is not None else DEFAULT_COLLECTIONS

    if isinstance(source_readback, dict) and ({"start_collection", "recovery_id"} & source_readback.keys()):
        if not matches_s076_recovery(request):
            return {"status": "outside_scope", **boundary}
        if "start_collection" in source_readback:
            if set(source_readback) != {"start_collection"} or source_readback["start_collection"] is not True:
                return {"status": "invalid_request", "error": "invalid_collection_start", **boundary}
            return collections().start(scope, request)
        return collections().submit(scope, request, source_readback, finish=lambda packet: recover(
            scope, request, source_readback=packet, notion_call=notion_call,
            skill_loader=skill_loader, collection_store=collections()))

    def read_sources():
        if source_readback is not None:
            return read_s076_project_sources(source_readback)
        return read_s076_sources(read_only_notion(notion_call))

    result = route_s076_recovery(request, read_sources=read_sources, load_skill=skill_loader)
    if result.get("status") == "source_required":
        if source_readback is None:
            return collections().start(scope, request)
        result |= {"required_live_reads": required_s076_project_reads(),
                   "next_step": "Fetch the required sources with this project's authorized Notion tools. "
                                "Return complete original page fetch objects and complete SQL replies, "
                                "then retry this tool with the same scope and request in this turn."}
        if source_readback is not None:
            repairs = [error["repair"] for error in result.get("errors", []) if error.get("repair")]
            result["repair_required"] = {
                "repairs": repairs,
                "preserve": "Keep every supplied page and both SQL replies except the specifically repaired "
                            "entries. Preserve original connector objects; do not rebuild compact excerpts.",
                "retry": {"tool": TOOL_NAME, "scope": scope, "request": request, "same_turn": True},
                "completion": "A validation failure is not a completed recovery. Execute the indicated read "
                              "and retry now. Report a source blocker only if the actual required fetch "
                              "remains unavailable or the complete original source still fails validation.",
            }
            result["next_step"] = (
                ("Repair the named source entries now using complete original Notion fetch results. " if repairs else
                 "Repair the supplied readback using the returned validation errors and required_live_reads contract. ")
                + "Retain all other readback fields, and call route_campaign_recovery again with the same "
                  "scope and request in this turn.")
        from .gm_table_evidence import evidence_digest
        result.pop("receipt_sha256", None)
        result["receipt_sha256"] = evidence_digest(result)
    return result


def add_s076_recovery_tool(server, scopes, *, recovery_reader=None, skill_loader=None):
    if scopes.get(LIVE_SCOPE, {}).get("s076_recovery") is not True:
        return

    from mcp.types import ToolAnnotations

    from .gm_tools import load_gm_skill, notion_call
    from .gm_s076_collection import RecoveryCollections

    collection_store = RecoveryCollections()

    def run(scope: str, request: str, source_readback: dict | None = None) -> dict:
        return recover(scope, request, source_readback=source_readback, notion_call=recovery_reader or notion_call,
                       skill_loader=skill_loader or load_gm_skill, collection_store=collection_store)

    server.add_tool(run, name=TOOL_NAME, description=route_campaign_recovery.__doc__,
                    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
