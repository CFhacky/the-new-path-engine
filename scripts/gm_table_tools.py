"""Private table workflows exposed by the local GM tools server and CLI."""

from .gm_table_agency import check_player_knowledge, gate_player_declaration
from .gm_table_equipment import preflight_turn_budget, project_paper_doll
from .gm_table_recovery import audit_resource_recovery, resume_paused_encounter
from .gm_table_review import review_unsupported_action


TABLE_TOOLS = (
    gate_player_declaration, resume_paused_encounter, project_paper_doll,
    preflight_turn_budget, audit_resource_recovery, review_unsupported_action,
    check_player_knowledge,
)


def register_table_tools(server):
    from mcp.types import ToolAnnotations

    annotations = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    for tool in TABLE_TOOLS:
        server.add_tool(tool, annotations=annotations)
