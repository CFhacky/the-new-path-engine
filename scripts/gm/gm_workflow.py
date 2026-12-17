"""Run the table checks with the existing New Path skill and Notion authorities."""

from .gm_catalog import norm, open_source
from .gm_table_evidence import evidence_digest, object_fields, require, text, validate_context
from .gm_workflow_skills import WORKFLOW_SKILLS, load_workflow_skills
from .gm_workflow_sources import read_workflow_sources, workflow_lane
from .gm_workflow_steps import run_workflow_steps


SURFACE_MASTER = "surface-campaign-master-gm"
# These spellings identify distinct rows in the Campaign Lane Router. Skill
# selection is shared for the three Arik lanes, while state selection is exact.
LANE_SKILLS = {
    "arik hell": (SURFACE_MASTER, "arik-north"),
    "arik span": (SURFACE_MASTER, "arik-north"),
    "arik surface": (SURFACE_MASTER, "arik-north"),
    "shivan": (SURFACE_MASTER, "shivan-waterdeep"),
}


def _receipt(result):
    report = result | {"writes": 0}
    return report | {"receipt_sha256": evidence_digest(report)}


def execute_workflow(request, *, opener, load_skill):
    try:
        object_fields(request, {"context", "workflow"}, {"lane_source", "source_reads", "options", "inputs", "preparation"})
        context = validate_context(request["context"])
        workflow = request["workflow"]
        require(norm(context["universe"]) in {"u2", "universe 2"},
                "This workflow uses the Universe 2 campaign routers")
        lane = workflow_lane(context["lane"])
        require(lane in LANE_SKILLS, "Use the exact Arik or Shi’van lane in the Campaign Lane Router")
        require(text(workflow) and workflow in WORKFLOW_SKILLS, "Choose a registered GM workflow")
        require(isinstance(request.get("source_reads", {}), dict), "Source reads must be keyed by their exact URLs")
        require(isinstance(request.get("options", {}), dict), "Workflow options must be an object")
        require("inputs" not in request or isinstance(request["inputs"], dict), "Workflow inputs must be an object")
        master, arc = LANE_SKILLS[lane]
        receipt = {"context": context, "workflow": workflow, "master": master, "arc": arc,
                   "input_sha256": evidence_digest(request)}

        options = request.get("options", {})
        sources = read_workflow_sources(context, workflow, lane_source=request.get("lane_source"),
                                        source_reads=request.get("source_reads", {}), options=options, opener=opener)
        receipt["authority"] = sources
        if not sources["complete"]:
            return _receipt(receipt | {"status": "source_required", "results": {}})
        checkpoint = sources.get("checkpoint")
        if checkpoint and context["id"].casefold() != checkpoint["id"].casefold():
            return _receipt(receipt | {"status": "checkpoint_mismatch", "controlling_checkpoint": checkpoint,
                                       "results": {}})

        skills = load_workflow_skills(workflow, master, arc, options, load_skill)
        if not skills["complete"]:
            return _receipt(receipt | {"status": "skill_required", "skills": skills, "results": {}})
        skill_receipts = [skill | {"files": [{key: value for key, value in item.items() if key != "content"}
                                              for item in skill["files"]]} for skill in skills["skills"]]
        key = evidence_digest({"context": context, "workflow": workflow, "options": options,
                               "authority": sources, "skill_files": skill_receipts})
        receipt["preparation"] = key
        if "inputs" not in request or request.get("preparation") != key:
            # The GM reads the actual skill material before assembling inputs
            # from the records designated by the authenticated authority read.
            status = "preparation_required" if "inputs" in request else "sources_ready"
            return _receipt(receipt | {"status": status, "skills": skills, "results": {}})

        # Repeat the verified reads for execution. The result carries the exact
        # file receipts without copying all skill text into the GM table output.
        result = run_workflow_steps(workflow, context, request["inputs"])
        return _receipt(receipt | {"skills": {**skills, "skills": skill_receipts}, **result})
    except (KeyError, TypeError, ValueError) as exc:
        return _receipt({"status": "invalid_request", "reason": str(exc), "results": {}})


def run_gm_workflow(request: dict | str) -> dict:
    """Use the published Universe 2 routes and pinned skill stack for a read-only GM workflow.

    For the frozen Arik recovery, pass the player's ordinary wording. For other
    inspectable workflows, supply context and workflow. First omit inputs to receive the applicable
    skill files, exact Notion source receipts and established record destinations.
    Then pass its preparation digest and sourced inputs for that workflow. The server rechecks the sources
    and skill revisions before running its checks. Missing authority stops the run.
    """
    from .gm_tools import load_gm_skill

    if isinstance(request, str):
        from .gm_s076_hosted import LIVE_SCOPE, route_campaign_recovery

        return route_campaign_recovery(LIVE_SCOPE, request)
    return execute_workflow(request, opener=open_source, load_skill=load_gm_skill)
