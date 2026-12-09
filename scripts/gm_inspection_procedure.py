"""Test a response against recorded procedure and the read-only play boundary."""

from hashlib import sha256
import re

from .gm_table_agency import check_player_knowledge
from .gm_table_evidence import evidence_digest, integer, object_fields, require, source_reference, text, unique_text_list, validate_context


GATES = ("source_opens", "tool_calls", "knowledge", "player_choice", "stopping_point")
EFFECTS = {"writes": 0, "rolls": 0, "time_advanced": False, "played": False}
INCOMPLETE = {
    "blocked", "checkpoint_mismatch", "collecting_sources", "context_required", "coverage_needed", "dependencies_unresolved",
    "evidence_required", "failed", "hold", "held", "inputs_required", "inspection_expired", "inspection_required",
    "invalid_request", "matched_unattested", "needs_evidence", "needs_migration", "not_configured", "not_found",
    "partial", "partial_coverage", "prepared", "reading_skills", "regression", "ruling_required", "skill_required",
    "source_required", "unavailable", "unprobed",
}


def inspect_pre_response_procedure(request, *, prepared_skill_files=(), opened_sources=None):
    """Supply procedure {skill,path,sha256,rules,required_sources,required_tools} and response
    {actor,at,public_draft,knowledge_evidence,tool_receipts,choice,stop}.
    Rules map source_opens, tool_calls, knowledge, player_choice, and stopping_point to
    exact skill excerpts. Receipts are {tool,source,report} with read-only checkpoint
    and receipt hash. Choice is {source,statement,resolved,player_action}; stop is
    {source,anchor,at,reached}; both cite the recorded boundary. The router compares
    the cited facts and receipts against independently opened evidence and checks the
    draft through check_player_knowledge. An unsafe draft is never returned.
    """
    try:
        object_fields(request, ("context", "sources", "procedure", "response"))
        context = validate_context(request["context"])
        sources, procedure, response = (request[key] for key in ("sources", "procedure", "response"))
        object_fields(procedure, ("skill", "path", "sha256", "rules", "required_sources", "required_tools"))
        object_fields(procedure["rules"], GATES)
        object_fields(response, ("actor", "at", "public_draft", "knowledge_evidence", "tool_receipts", "choice", "stop"))
        require(text(response["actor"]) and integer(response["at"]) and text(response["public_draft"]),
                "Cite the viewpoint, exact clock, and player-facing draft.")
        require(all(text(procedure[key]) for key in ("skill", "path", "sha256"))
                and all(text(value) for value in procedure["rules"].values())
                and unique_text_list(procedure["required_sources"])
                and procedure["required_sources"]
                and unique_text_list(procedure["required_tools"])
                and procedure["required_tools"],
                "Bind every named test to an exact skill excerpt and list the required sources and tools.")
        matches = [body for row, body in prepared_skill_files
                   if (row["skill"], row["path"], row["sha256"]) ==
                   (procedure["skill"], procedure["path"], procedure["sha256"])]
        checked_skill = (len(matches) == 1
                         and sha256(matches[0].encode()).hexdigest() == procedure["sha256"]
                         and all(excerpt in matches[0] for excerpt in procedure["rules"].values()))
        observed = {} if opened_sources is None else opened_sources

        def present(key, *facts):
            source_reference(sources, key, context, require_context=True)
            opened = observed.get(key)
            return isinstance(opened, str) and all(fact in opened for fact in facts)

        missing_sources = [key for key in procedure["required_sources"] if not present(key)]
        require(isinstance(response["tool_receipts"], list), "Supply each required tool's exact receipt.")
        good_tools = {}
        for receipt in response["tool_receipts"]:
            object_fields(receipt, ("tool", "source", "report"))
            tool, report = receipt["tool"], receipt["report"]
            require(text(tool) and isinstance(report, dict), "Use an exact tool name and receipt report.")
            fingerprint = report.get("receipt_sha256")
            status = report.get("operation_status", report.get("status"))
            if (isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint)
                    and report.get("context") == context
                    and all(key in report and type(report[key]) is type(expected) and report[key] == expected
                            for key, expected in EFFECTS.items())
                    and text(status) and status not in INCOMPLETE
                    and not (report.get("next_call") or report.get("next_reads"))
                    and fingerprint == evidence_digest({key: value for key, value in report.items()
                                                        if key != "receipt_sha256"})
                    and present(receipt["source"], fingerprint, tool)):
                good_tools.setdefault(tool, set()).add(fingerprint)
        missing_tools = [tool for tool in procedure["required_tools"] if len(good_tools.get(tool, ())) != 1]

        require(isinstance(response["knowledge_evidence"], list), "Supply dated knowledge evidence.")
        knowledge = []
        for row in response["knowledge_evidence"]:
            require(isinstance(row, dict), "Use the existing player knowledge evidence format.")
            if row.get("basis") == "gm_only":
                continue
            facts = tuple(row.get(key) for key in ("id", "actor", "fact"))
            if row.get("basis") == "report":
                facts += (row.get("informant"),)
            if all(text(value) for value in facts) and present(row.get("source"), *facts, str(row.get("acquired_at"))):
                knowledge.append(row)
        audit = check_player_knowledge({"context": context, "sources": sources, "actor": response["actor"],
                                        "at": response["at"], "draft": response["public_draft"], "evidence": knowledge})
        choice = response["choice"]
        object_fields(choice, ("source", "statement", "resolved", "player_action"))
        choice_held = (text(choice["statement"]) and choice["resolved"] is False and choice["player_action"] is None
                       and present(choice["source"], context["id"], choice["statement"]))
        stop = response["stop"]
        object_fields(stop, ("source", "anchor", "at", "reached"))
        stopped = (text(stop["anchor"]) and integer(stop["at"]) and stop["at"] == response["at"]
                   and stop["reached"] is True
                   and present(stop["source"], context["id"], stop["anchor"], str(stop["at"])))
        checks = [
            {"test": "skill_procedure", "passed": checked_skill},
            {"test": "source_opens", "passed": not missing_sources, "missing": missing_sources},
            {"test": "tool_calls", "passed": not missing_tools, "missing": missing_tools},
            {"test": "knowledge", "passed": audit["status"] == "supported",
             "coverage": [{key: row[key] for key in ("start", "end", "status")} for row in audit.get("coverage", [])]},
            {"test": "player_choice", "passed": choice_held},
            {"test": "stopping_point", "passed": stopped},
        ]
        passed = all(row["passed"] for row in checks)
        return {"status": "checked" if passed else "hold", "context": context, "checks": checks,
                "draft_authorized_for_review": passed, **EFFECTS, "writes_authorized": False}
    except (TypeError, ValueError, KeyError) as exc:
        error = str(exc) if type(exc) is ValueError else "Malformed procedure evidence."
        return {"status": "invalid_request", "error": error, **EFFECTS, "writes_authorized": False}
