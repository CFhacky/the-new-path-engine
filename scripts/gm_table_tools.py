"""Private table workflows exposed by the local GM tools server and CLI."""

from .gm_table_agency import check_player_knowledge, gate_player_declaration
from .gm_table_audit import compare_campaign_checkpoints, preview_ruling_change, verify_cross_gm_receipt
from .gm_table_dispatch import check_office_mandate, preview_delegated_order, trace_dispatch_delivery
from .gm_table_equipment import preflight_turn_budget, project_paper_doll
from .gm_table_forecast import (forecast_cross_lane_clocks, forecast_project_critical_path,
                                preview_world_moves_while_waiting)
from .gm_table_investigation import build_investigation_evidence_board
from .gm_table_logistics import check_crew_availability, forecast_route_supply
from .gm_table_recovery import audit_resource_recovery, resume_paused_encounter
from .gm_table_review import review_unsupported_action
from .gm_table_treasury import audit_treasury_commitments


TABLE_TOOLS = (
    gate_player_declaration, resume_paused_encounter, project_paper_doll,
    preflight_turn_budget, audit_resource_recovery, review_unsupported_action,
    check_player_knowledge, trace_dispatch_delivery, forecast_cross_lane_clocks,
    check_office_mandate, check_crew_availability, forecast_route_supply,
    audit_treasury_commitments, forecast_project_critical_path, preview_delegated_order,
    preview_world_moves_while_waiting, compare_campaign_checkpoints,
    build_investigation_evidence_board, preview_ruling_change, verify_cross_gm_receipt,
)


def register_table_tools(server):
    from mcp.types import ToolAnnotations

    annotations = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    for tool in TABLE_TOOLS:
        server.add_tool(tool, annotations=annotations)
