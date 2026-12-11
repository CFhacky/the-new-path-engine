import copy
import unittest

from scripts.gm_inspection_interrupts import inspect_reaction_windows
from scripts.gm_table_agency import gate_player_declaration


CONTEXT = {"universe": "fixture", "lane": "Winter staircase", "id": "sealed-door"}
SOURCES = {
    "checkpoint": {"kind": "checkpoint", "context": CONTEXT, "url": "fixture:winter-staircase",
                   "locator": "Paused turn and complete reaction candidates"},
    "rules": {"kind": "rule", "url": "fixture:ice-guard-rules", "locator": "Interrupt order and costs"},
    "player": {"kind": "player_message", "context": CONTEXT, "url": "fixture:ice-guard-turn-2",
               "locator": "Original declaration"},
}


def reaction_packet():
    return {
        "context": CONTEXT, "sources": SOURCES,
        "event": {"id": "door-1", "actor": "Ena", "kind": "open-door", "phase": "before_action",
                  "turn_index": 2, "status": "pending", "source": "checkpoint"},
        "order": {"source": "rules", "groups": [["ready"], ["immediate", "counter"], ["defense"]],
                  "initiative": ["Ila", "Meren", "Ena"], "initiative_source": "checkpoint"},
        "coverage": {"source": "checkpoint", "complete": True},
        "windows": [],
    }


def _window(identity, actor, kind="ready", control="player"):
    ability = {"ready": "borrowed-second", "immediate": "ice-shield", "counter": "turn-the-blade"}[kind]
    payment = {"ready": "ready_release", "immediate": "immediate", "counter": "reaction"}[kind]
    condition = {"status": "met", "source": "checkpoint"}
    step = {"ability": ability, "trigger": "door-1"}
    packet = {
        "context": CONTEXT, "actor": actor, "sources": SOURCES,
        "budget": {"source": "checkpoint", "own_turn": False, "staggered": False, "suppressed": False,
                   "turn_index": 2,
                   "windows": {"main": True, "move": True, "swift": True, "swift_debt": False, "reactions": 1},
                   "pools": {"focus": 3}, "limbs": {}},
        "triggers": {"door-1": {"kind": "open-door", "status": "open", "turn_index": 2,
                                "source": "checkpoint"}},
        "abilities": {ability: {"kind": payment, "source": "rules", "trigger_kind": "open-door",
                                "pools": {"focus": 1}}},
        "declaration": [step],
    }
    if kind == "ready":
        condition.update(perceives_trigger=True, in_range=True, present=True)
        step["ready_id"] = "reserve-door"
        packet["ready"] = {"reserve-door": {"source": "checkpoint", "ability": ability, "armed_turn": 1,
                                           "expires_after_turn": 2, "status": "armed", "trigger_kind": "open-door"}}
    return {"id": identity, "actor": actor, "kind": kind, "phase": "before_action", "trigger_kind": "open-door",
            "control": control, "source": "rules", "condition": condition, "ability": ability, "preflight": packet}


class ReactionInspectionTests(unittest.TestCase):
    def setUp(self):
        self.request = copy.deepcopy(reaction_packet())

    def verify_readonly(self, receipt):
        self.assertEqual((0, 0, False, False), (receipt["writes"], receipt["rolls"],
                                               receipt["time_advanced"], receipt["played"]))

    def test_ready_uses_initiative_while_leaving_all_windows_and_costs_unspent(self):
        self.request["windows"] = [_window("second", "Meren", control="gm"),
                                   _window("swift", "Meren", "immediate"), _window("first", "Ila")]
        before = copy.deepcopy(self.request)
        result = inspect_reaction_windows(self.request)
        self.assertEqual("player_choice", result["status"], result)
        self.assertEqual(["first"], [row["id"] for row in result["next_windows"]])
        self.assertEqual({"focus": 1}, result["next_windows"][0]["projected_pool_costs"])
        self.assertEqual("preflight_turn_budget", result["next_windows"][0]["tool"])
        self.assertEqual("pending", result["parent_action"])
        self.assertEqual(before, self.request)
        self.assertEqual(result, inspect_reaction_windows(self.request))
        self.verify_readonly(result)

    def test_expired_ready_makes_later_counter_available(self):
        ready = _window("ready", "Ila")
        ready["preflight"]["ready"]["reserve-door"]["expires_after_turn"] = 1
        self.request["windows"] = [ready, _window("counter", "Meren", "counter", "gm")]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("gm_window", result["status"], result)
        self.assertEqual(["counter"], [row["id"] for row in result["next_windows"]])
        self.assertEqual("closed", result["windows"][0]["status"])
        self.verify_readonly(result)

    def test_unknown_ready_visibility_holds_earlier_than_confirmed_immediate(self):
        ready = _window("ready", "Ila")
        ready["condition"].pop("perceives_trigger")
        self.request["windows"] = [ready, _window("immediate", "Ila", "immediate")]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("evidence_required", result["status"], result)
        self.assertEqual("ready_perception_range_or_presence_unverified", result["reason"])
        self.assertEqual(["ready"], [row["id"] for row in result["next_windows"]])

    def test_missing_preflight_does_not_skip_the_earliest_matching_candidate(self):
        ready = _window("ready", "Ila")
        ready.pop("preflight")
        self.request["windows"] = [ready, _window("immediate", "Ila", "immediate")]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("evidence_required", result["status"], result)
        self.assertEqual("turn_preflight_unavailable", result["reason"])

    def test_immediate_turn_budget_uses_real_spend_window_when_swift_debt_exists(self):
        immediate = _window("immediate", "Ila", "immediate")
        immediate["preflight"]["budget"]["windows"]["swift_debt"] = True
        self.request["windows"] = [immediate]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("no_open_window", result["status"], result)
        self.assertIn("swift", result["windows"][0]["reason"].lower())

    def test_unordered_immediate_and_counter_are_not_chosen_by_input_order(self):
        self.request["windows"] = [_window("immediate", "Ila", "immediate"),
                                   _window("counter", "Meren", "counter")]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("ruling_required", result["status"], result)
        self.assertEqual({"immediate", "counter"}, {row["id"] for row in result["next_windows"]})
        self.verify_readonly(result)

    def test_fused_critical_closes_active_defense_without_selecting_a_defense(self):
        self.request["event"].update(phase="active_defense", target="Ila")
        defense = {"source": "checkpoint", "would_hit": True, "confirmed_critical": True,
                   "suppressed": False, "all_out": False,
                   "options": [{"kind": "dodge", "status": "available", "source": "checkpoint"}]}
        self.request["windows"] = [{"id": "dodge", "actor": "Ila", "kind": "defense", "phase": "active_defense",
                                    "trigger_kind": "open-door", "control": "player", "source": "rules",
                                    "condition": {"status": "met", "source": "checkpoint"}, "defense": defense}]
        held = inspect_reaction_windows(self.request)
        self.assertEqual("no_open_window", held["status"], held)
        self.assertEqual("critical", held["windows"][0]["reason"])
        defense["confirmed_critical"] = False
        choice = inspect_reaction_windows(self.request)
        self.assertEqual("player_choice", choice["status"], choice)
        self.assertEqual("dodge", choice["next_windows"][0]["options"][0]["kind"])
        self.verify_readonly(choice)

    def test_settled_attack_never_opens_a_second_window(self):
        self.request["event"]["status"] = "resolved"
        self.request["windows"] = [_window("wait", "Ila")]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("event_already_closed", result["status"], result)
        self.assertEqual("resolved", result["parent_action"])
        self.assertEqual([], result["next_windows"])

    def test_declaration_gate_checks_exact_original_step(self):
        declaration = {"context": CONTEXT, "sources": SOURCES, "at": 24, "declaration_id": "decl-door",
                       "declaration": "I open the door.", "declaration_source": "player"}
        action = gate_player_declaration(declaration)["steps"][0]
        self.request["player_declaration"] = declaration
        self.request["event"].update(at=24, step_id=action["id"], action=action["action"])
        self.request["windows"] = [_window("wait", "Ila")]
        self.assertEqual("player_choice", inspect_reaction_windows(self.request)["status"])
        self.request["event"]["action"] = "I open the other door."
        held = inspect_reaction_windows(self.request)
        self.assertEqual("player_declaration_held", held["status"], held)
        self.assertEqual([], held["next_windows"])

    def test_incomplete_coverage_cannot_exclude_an_earlier_window(self):
        self.request["coverage"]["complete"] = False
        self.request["windows"] = [_window("wait", "Ila")]
        result = inspect_reaction_windows(self.request)
        self.assertEqual("evidence_required", result["status"], result)
        self.assertEqual("candidate_window_coverage_incomplete", result["reason"])
        self.assertEqual([], result["next_windows"])

    def test_wrong_checkpoint_and_cross_turn_trigger_fail_closed(self):
        other = self.request["sources"]["checkpoint"]["context"] | {"id": "wrong-checkpoint"}
        self.request["sources"]["checkpoint"]["context"] = other
        self.assertEqual("invalid_request", inspect_reaction_windows(self.request)["status"])
        self.request = copy.deepcopy(reaction_packet())
        window = _window("wait", "Ila")
        window["preflight"]["budget"]["turn_index"] = 3
        self.request["windows"] = [window]
        self.assertEqual("invalid_request", inspect_reaction_windows(self.request)["status"])


if __name__ == "__main__":
    unittest.main()
