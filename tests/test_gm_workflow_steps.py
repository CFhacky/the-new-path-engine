"""Check sequencing of the real table tools using synthetic checkpoint packets."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from scripts.gm_table_agency import gate_player_declaration
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_workflow_steps import run_workflow_steps

from test_gm_table_dispatch import delegation_request, dispatch_request
from test_gm_table_equipment import budget_request, evidence
from test_gm_table_forecast import clock_request, world_moves_request


def encounter_inputs():
    budget = deepcopy(budget_request())
    literal = "I draw the longsword."
    context = budget["context"]
    gate = {"context": context, "at": 1, "declaration_id": "draw-1", "declaration": literal,
            "declaration_source": "player",
            "sources": {"player": evidence("player_message", "fixture:fencer-turn", "Draw", context)}}
    step_id = gate_player_declaration(gate)["steps"][0]["id"]
    budget["abilities"]["draw"] = {"kind": "main", "source": "card", "player_actions": [literal]}
    budget["declaration"] = [{"ability": "draw", "step_id": step_id, "action": literal}]
    return context, {"preflight_turn_budget": budget, "gate_player_declaration": gate}


class WorkflowStepsTests(unittest.TestCase):
    def test_encounter_uses_one_player_gate_one_paper_doll_and_one_budget(self):
        context, inputs = encounter_inputs()
        receipt = run_workflow_steps("encounter", context, inputs)
        self.assertEqual(receipt["status"], "completed", receipt)
        expected = ["gate_player_declaration", "project_paper_doll", "preflight_turn_budget"]
        self.assertEqual([step["tool"] for step in receipt["steps"]], expected)
        budget = receipt["results"]["preflight_turn_budget"]
        self.assertEqual(budget["player_declaration"]["receipt"], receipt["results"][expected[0]])
        self.assertEqual(budget["paper_doll_receipt_sha256"], receipt["results"][expected[1]]["receipt_sha256"])
        self.assertEqual(receipt["steps"][0]["input_sha256"], evidence_digest(inputs[expected[0]]))
        self.assertEqual(receipt["steps"][-1]["result_sha256"], evidence_digest(budget))
        self.assertEqual(receipt["writes"], 0)

    def test_unsupported_player_language_holds_before_equipment_and_budget(self):
        context, inputs = encounter_inputs()
        inputs["gate_player_declaration"]["declaration"] = "I maybe do something with the blade."
        receipt = run_workflow_steps("encounter", context, inputs)
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(receipt["blocked_at"], "gate_player_declaration")
        self.assertEqual([step["tool"] for step in receipt["steps"]], ["gate_player_declaration"])

    def test_route_rejects_different_checkpoint_even_for_nested_evidence(self):
        context, inputs = encounter_inputs()
        inputs["preflight_turn_budget"]["paper_doll"]["context"] = context | {"id": "yesterday"}
        receipt = run_workflow_steps("encounter", context, inputs)
        self.assertEqual(receipt["status"], "invalid_request")
        self.assertEqual(receipt["steps"], [])

    def test_delegation_records_real_mandate_and_delivery_subcalls(self):
        order, delivery = delegation_request(), dispatch_request()
        order["order"]["dispatch_id"] = "pouch-39"
        order["delivery"] = {key: delivery[key] for key in ("dispatch", "events")}
        receipt = run_workflow_steps("delegation", order["context"], {"preview_delegated_order": order})
        self.assertEqual(receipt["status"], "completed", receipt)
        self.assertEqual([step["tool"] for step in receipt["steps"]],
                         ["check_office_mandate", "trace_dispatch_delivery", "preview_delegated_order"])
        self.assertEqual(receipt["results"]["preview_delegated_order"]["delivery_receipt_sha256"],
                         receipt["results"]["trace_dispatch_delivery"]["receipt_sha256"])
        # The same packet is at the desk but unread at this cutoff.
        order["at"] = 12
        receipt = run_workflow_steps("delegation", order["context"], {"preview_delegated_order": order})
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(receipt["tool_status"], "awaiting_delivery")

    def test_downtime_selects_one_evaluator_for_the_clock_forecast(self):
        movement, elapsed = world_moves_request(), clock_request()
        context = movement["context"]
        receipt = run_workflow_steps("downtime", context, {"preview_world_moves_while_waiting": movement})
        self.assertEqual(receipt["status"], "completed")
        self.assertEqual(receipt["results"]["preview_world_moves_while_waiting"]["clocks"]["harbor"]["to"], 7)
        mixed = run_workflow_steps("downtime", context,
                                  {"forecast_cross_lane_clocks": elapsed, "preview_world_moves_while_waiting": movement})
        self.assertEqual(mixed["status"], "invalid_request")
        self.assertEqual(mixed["steps"], [])

    def test_civilian_request_continues_at_same_cutoff_with_same_profile(self):
        context = {"universe": "example", "lane": "middle pier", "id": "midday"}
        base = {"context": context, "lane": "example/middle pier/bell", "subject": "clerk-2", "at": 12}
        packet = {"engage_npc": base, "decide_npc": base | {"ask": {"kind": "request", "topic": "What now?"}}}
        profile = {"name": "Arden"}
        awaiting = {"status": "consider_responses", "committed": False}
        decision = {"status": "decided", "action": "Offer directions", "committed": False}
        with patch("scripts.gm_workflow_steps.engage_npc", return_value={"profile": profile}) as engage, \
             patch("scripts.gm_workflow_steps.decide_engaged_npc", return_value=awaiting) as decide:
            result = run_workflow_steps("npc_scene", context, packet)
            self.assertEqual(result["status"], "needs_input")
            self.assertEqual(result["required_inputs"], ["decide_npc.ask.responses"])
            engage.assert_called_once()
            decide.assert_called_once_with(base["lane"], base["subject"], base["at"], profile,
                                           packet["decide_npc"]["ask"])
        packet["decide_npc"]["ask"]["responses"] = [{"action": "Offer directions"}, {"action": "Decline"}]
        with patch("scripts.gm_workflow_steps.engage_npc", return_value={"profile": profile}) as engage, \
             patch("scripts.gm_workflow_steps.decide_engaged_npc", side_effect=[awaiting, decision]) as decide:
            result = run_workflow_steps("npc_scene", context, packet)
            self.assertEqual(result["status"], "completed")
            engage.assert_called_once()
            self.assertEqual(decide.call_count, 2)
            self.assertEqual([step["status"] for step in result["steps"]], ["engaged", "consider_responses", "decided"])
            self.assertEqual(result["earlier_results"]["decide_npc"][0]["status"], "consider_responses")

    def test_civilian_journal_key_must_belong_to_the_workflow_scope(self):
        context = {"universe": "Universe 2", "lane": "Arik–Hell", "id": "S076"}
        base = {"context": context, "subject": "clerk-2", "at": 12}
        with patch("scripts.gm_workflow_steps.engage_npc", return_value={"profile": {"name": "Test clerk"}}) as engine:
            for lane in ("U2/Shi’van/clock", "U1/Arik–Hell/day", "U2/Arik–Hell/foreign-branch/day"):
                with self.subTest(lane=lane):
                    result = run_workflow_steps("npc_scene", context, {"engage_npc": base | {"lane": lane}})
                    self.assertEqual((result["status"], result["steps"]), ("invalid_request", []))
            engine.assert_not_called()
            result = run_workflow_steps("npc_scene", context, {"engage_npc": base | {"lane": "U2/Arik/Hell/day"}})
            self.assertEqual(result["status"], "completed")
            engine.assert_called_once()


if __name__ == "__main__":
    unittest.main()
