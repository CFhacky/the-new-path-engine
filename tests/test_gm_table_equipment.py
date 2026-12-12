import copy
import unittest

from scripts.gm_table_agency import gate_player_declaration
from scripts.gm_table_equipment import preflight_turn_budget, project_paper_doll


TRIAL_CLOSE = {"universe": "demo", "lane": "Vault trial", "id": "vault-close"}
ARMOR_PROFILE = {"universe": "demo", "lane": "Oriel", "id": "regalia-profile"}
FENCER_TURN = {"universe": "demo", "lane": "Fencing trial", "id": "turn-budget-fixture"}
ARMOR_SHEET = "fixture:armor-profile"
CLOSE = "fixture:vault-close"
FENCER_SHEET = "fixture:fencer-profile"


def evidence(kind, url, locator, context=None):
    source = {"kind": kind, "url": url, "locator": locator}
    if context:
        source["context"] = context
    return source


def armor_request():
    durations = {"neck": 7, "right-shoulder": 11, "left-shoulder": 11, "right-forearm": 8,
                 "left-forearm": 8, "right-knee-shin": 10, "left-knee-shin": 10}
    items = []
    for zone, durability in durations.items():
        items.append({"id": zone, "name": f"Silverplate {zone}", "state": "worn", "slot": zone,
                      "layer": "silverplate", "coverage": [zone], "durability": durability,
                      "source": "profile", "effects": [{"system": "gurps", "target": "dr",
                          "type": "regalia", "combine": "exclusive", "amount": 3,
                          "regions": [zone], "source": "paper-doll-rule"}]})
    return {
        "context": ARMOR_PROFILE, "actor": "Oriel", "mode": "hypothetical", "items": items,
        "sources": {"profile": evidence("sheet", ARMOR_SHEET, "Default regalia", ARMOR_PROFILE),
                    "paper-doll-rule": evidence("rule", ARMOR_SHEET, "Regalia and local protection")},
        "base": {"source": "paper-doll-rule", "ac_35e": 20, "intrinsic_dr": 4},
        "sets": {"regalia": {"members": list(durations), "durability_required": True,
                            "source": "paper-doll-rule",
                            "tiers": [{"pieces": n, "armor_ac": ac}
                                      for n, ac in [(0, 0), (2, 1), (4, 2), (5, 3), (7, 4)]]}},
    }


def budget_request():
    return {
        "context": FENCER_TURN, "actor": "Iona", "mode": "hypothetical",
        "sources": {
            "frame": evidence("fixture", "fixture:fencer-turn-budget", "synthetic turn snapshot", FENCER_TURN),
            "card": evidence("sheet", FENCER_SHEET, "Shared round budget and intended routines"),
            "ready-rule": evidence("rule", "https://www.d20srd.org/srd/combat/specialInitiativeActions.htm",
                                   "Ready and Ready an Action"),
        },
        "budget": {
            "source": "frame", "own_turn": True, "staggered": False, "suppressed": False, "turn_index": 1,
            "windows": {"main": True, "move": True, "swift": True, "swift_debt": False, "reactions": 1},
            "pools": {"duel": 4, "riposte": 3}, "limbs": {"main-hand": "occupied", "off-hand": "free"},
        },
        "abilities": {
            "longsword-routine": {"kind": "full_round", "source": "card", "pools": {"duel": 1},
                                "limbs": {"main-hand": "longsword"}},
            "retaliate": {"kind": "reaction", "source": "card", "pools": {"duel": 1},
                          "trigger_kind": "eligible-miss"},
            "riposte": {"kind": "reaction", "source": "card", "pools": {"riposte": 1},
                       "trigger_kind": "eligible-riposte"},
            "guard": {"kind": "immediate", "source": "card", "trigger_kind": "eligible-guard"},
            "refocus": {"kind": "swift", "source": "card"},
            "ready": {"kind": "ready", "source": "ready-rule"},
            "release": {"kind": "ready_release", "source": "ready-rule", "trigger_kind": "eligible-ready"},
        },
        "triggers": {
            name: {"kind": kind, "status": "open", "turn_index": 1, "source": "frame"}
            for name, kind in {"miss-1": "eligible-miss", "miss-2": "eligible-miss", "miss-3": "eligible-miss",
                               "miss-4": "eligible-miss", "riposte-1": "eligible-riposte",
                               "guard-1": "eligible-guard", "ready-1": "eligible-ready"}.items()
        },
        "paper_doll": {
            "context": FENCER_TURN, "actor": "Iona", "mode": "hypothetical",
            "sources": {"frame": evidence("fixture", "fixture:fencer-turn-budget", "synthetic held grip",
                                          FENCER_TURN)},
            "items": [{"id": "longsword", "name": "the longsword", "state": "held", "slot": "main-hand",
                       "limbs": ["main-hand"], "source": "frame"}],
        },
    }


class PaperDollTests(unittest.TestCase):
    def test_regalia_profile_keeps_local_dr_and_broken_piece_changes_tier(self):
        request = armor_request()
        request["compare_items"] = copy.deepcopy(request["items"])
        request["compare_items"][0]["durability"] = 0
        before = copy.deepcopy(request)
        receipt = project_paper_doll(request)
        self.assertEqual("projected", receipt["status"], receipt)
        self.assertEqual(0, receipt["writes"])
        self.assertEqual(24, receipt["protection"]["ac_35e"])
        self.assertEqual(4, receipt["protection"]["intrinsic_dr"])
        self.assertEqual(7, receipt["protection"]["localized_dr"]["neck"])
        self.assertNotIn("thighs", receipt["protection"]["localized_dr"])
        changed = receipt["comparison"]
        self.assertEqual(23, changed["protection"]["ac_35e"])
        self.assertEqual(4, changed["protection"]["localized_dr"]["neck"])
        self.assertEqual(7, changed["protection"]["localized_dr"]["left-forearm"])
        self.assertEqual({("ac", -1), ("dr", -3)},
                         {(entry["target"], entry["delta"]) for entry in changed["effect_deltas"]})
        self.assertEqual(before, request)
        self.assertEqual(receipt["receipt_sha256"], project_paper_doll(request)["receipt_sha256"])

    def test_unplayed_profile_cannot_be_used_as_checkpoint_equipment(self):
        request = armor_request() | {"mode": "checkpoint"}
        self.assertEqual("invalid_request", project_paper_doll(request)["status"])
        request = armor_request()
        del request["items"][0]["durability"]
        receipt = project_paper_doll(request)
        self.assertEqual("ruling_required", receipt["status"])
        self.assertIsNone(receipt["protection"]["ac_35e"])
        self.assertNotIn("neck", receipt["protection"]["localized_dr"])

    def test_assigned_mail_grants_no_slots_or_bonuses(self):
        receipt = project_paper_doll({
            "actor": "Linn", "context": TRIAL_CLOSE,
            "sources": {"close": evidence("receipt", CLOSE, "Equipment assignment at trial close", TRIAL_CLOSE)},
            "items": [{"id": "travel-mail", "name": "Travel Mail", "state": "assigned", "slot": "body",
                       "source": "close"}],
        })
        self.assertEqual("projected", receipt["status"], receipt)
        self.assertEqual("assigned", receipt["items"][0]["state"])
        self.assertFalse(receipt["items"][0]["applies"])
        self.assertEqual({}, receipt["occupied_slots"])
        self.assertEqual([], receipt["typed_effects"])

    def test_active_fatigue_and_form_are_kept_separate_from_absent_effects(self):
        context = {"universe": "demo", "lane": "Bridge guard", "id": "west-bridge-close"}
        sources = {"span": evidence("checkpoint", FENCER_SHEET, "Bridge guard condition at close", context),
                   "sheet": evidence("sheet", FENCER_SHEET, "Rested and fatigued figures")}
        fatigue = {"system": "3.5e", "target": "ac", "type": "fatigue", "combine": "sum",
                   "amount": -1, "source": "sheet"}
        request = {
            "context": context, "actor": "Iona", "sources": sources, "items": [],
            "base": {"source": "sheet", "ac_35e": 18},
            "conditions": [{"id": "fatigued", "kind": "condition", "state": "active", "source": "span",
                            "effects": [fatigue]},
                           {"id": "default", "kind": "form", "state": "active", "source": "span"},
                           {"id": "other-condition", "kind": "condition", "state": "inactive", "source": "span"}],
        }
        result = project_paper_doll(request)
        self.assertEqual("projected", result["status"])
        self.assertEqual(17, result["protection"]["ac_35e"])
        self.assertEqual("default", result["active_form"]["id"])
        request["conditions"][0]["state"] = "unknown"
        result = project_paper_doll(request)
        self.assertEqual("ruling_required", result["status"])
        self.assertEqual([], result["typed_effects"])
        request["sources"]["span"]["context"] = TRIAL_CLOSE
        self.assertEqual("invalid_request", project_paper_doll(request)["status"])


class TurnBudgetTests(unittest.TestCase):
    def test_full_routine_and_triggered_reactions_share_duel_pool(self):
        request = budget_request()
        request["declaration"] = [
            {"ability": "longsword-routine"}, {"ability": "retaliate", "trigger": "miss-1"},
            {"ability": "retaliate", "trigger": "miss-2"}, {"ability": "retaliate", "trigger": "miss-3"},
            {"ability": "retaliate", "trigger": "miss-4"}, {"ability": "riposte", "trigger": "riposte-1"},
        ]
        before = copy.deepcopy(request)
        receipt = preflight_turn_budget(request)
        self.assertEqual("blocked", receipt["status"], receipt)
        self.assertEqual(["eligible"] * 4 + ["blocked", "eligible"], [step["status"] for step in receipt["steps"]])
        self.assertEqual("Insufficient pool duel", receipt["steps"][4]["reason"])
        self.assertEqual({"duel": 0, "riposte": 2}, receipt["remaining"]["pools"])
        self.assertFalse(receipt["remaining"]["windows"]["main"])
        self.assertEqual(before, request)
        self.assertEqual(0, receipt["writes"])

    def test_attested_ready_release_and_immediate_consume_correct_windows(self):
        request = budget_request()
        request["budget"]["own_turn"] = False
        request["ready"] = {"tape": {"ability": "release", "trigger_kind": "eligible-ready", "status": "armed",
                                     "source": "frame", "armed_turn": 0, "expires_after_turn": 1}}
        request["declaration"] = [
            {"ability": "release", "trigger": "ready-1", "ready_id": "tape"},
            {"ability": "release", "trigger": "ready-1", "ready_id": "tape"},
            {"ability": "guard", "trigger": "guard-1"},
            {"ability": "refocus"},
        ]
        receipt = preflight_turn_budget(request)
        self.assertEqual(["eligible", "blocked", "eligible", "blocked"], [step["status"] for step in receipt["steps"]])
        self.assertEqual(0, receipt["remaining"]["windows"]["reactions"])
        self.assertTrue(receipt["remaining"]["windows"]["swift_debt"])
        request["ready"]["tape"]["expires_after_turn"] = 0
        self.assertEqual("blocked", preflight_turn_budget(request)["steps"][0]["status"])

    def test_ready_spends_standard_and_proposed_ready_is_not_attested(self):
        request = budget_request()
        request["declaration"] = [
            {"ability": "ready", "reserve": {"id": "candidate", "ability": "release"}},
            {"ability": "release", "trigger": "ready-1", "ready_id": "candidate"},
            {"ability": "longsword-routine"},
        ]
        receipt = preflight_turn_budget(request)
        self.assertEqual("eligible", receipt["steps"][0]["status"])
        self.assertEqual("No attested Ready reservation", receipt["steps"][1]["reason"])
        self.assertEqual("blocked", receipt["steps"][2]["status"])
        self.assertFalse(receipt["remaining"]["windows"]["main"])
        self.assertEqual("release", receipt["proposed_ready"]["candidate"]["ability"])

    def test_occupied_limb_needs_matching_scope_and_attested_item(self):
        request = budget_request()
        request["declaration"] = [{"ability": "longsword-routine"}]
        request["paper_doll"]["items"][0]["state"] = "assigned"
        self.assertEqual("blocked", preflight_turn_budget(request)["status"])
        request["paper_doll"]["context"] = TRIAL_CLOSE
        self.assertEqual("invalid_request", preflight_turn_budget(request)["status"])

    def test_ability_prerequisites_reuse_the_scoped_conditions_and_form(self):
        request = budget_request()
        request["declaration"] = [{"ability": "longsword-routine"}]
        rule = request["abilities"]["longsword-routine"]
        rule["requires_form"] = "base"
        rule["condition_states"] = {"fatigued": "inactive"}
        self.assertEqual("blocked", preflight_turn_budget(request)["status"])
        request["paper_doll"]["conditions"] = [
            {"id": "base", "kind": "form", "state": "active", "source": "frame"},
            {"id": "fatigued", "kind": "condition", "state": "inactive", "source": "frame"},
        ]
        self.assertEqual("eligible", preflight_turn_budget(request)["status"])
        request["paper_doll"]["conditions"][1]["state"] = "active"
        receipt = preflight_turn_budget(request)
        self.assertEqual("blocked", receipt["status"])
        self.assertFalse(receipt["steps"][0].get("remaining"))
        self.assertEqual(4, receipt["remaining"]["pools"]["duel"])

    def test_recomputes_player_gate_and_rejects_unbound_or_held_action(self):
        request = budget_request()
        literal = "I draw the longsword."
        player = {
            "context": FENCER_TURN, "at": 1, "declaration_id": "turn-input",
            "declaration": literal + " I wait.", "declaration_source": "player",
            "sources": {"player": evidence("player_message", "fixture:fencer-turn-budget", "User declaration",
                                           FENCER_TURN)},
            "stop_after": literal,
        }
        gate = gate_player_declaration(player)
        good, withheld = gate["steps"]
        request["player_declaration"] = player
        request["abilities"]["draw"] = {"kind": "main", "source": "card", "player_actions": [literal]}
        request["declaration"] = [{"ability": "draw", "step_id": good["id"], "action": literal}]
        receipt = preflight_turn_budget(request)
        self.assertEqual("eligible", receipt["status"], receipt)
        self.assertEqual(player["declaration"], receipt["player_declaration"]["text"])
        self.assertEqual(gate, receipt["player_declaration"]["receipt"])
        self.assertEqual(literal, receipt["steps"][0]["clause"])
        request["declaration"][0]["action"] = "I wait."
        self.assertEqual("invalid_request", preflight_turn_budget(request)["status"])
        request["declaration"][0]["step_id"] = withheld["id"]
        self.assertEqual("invalid_request", preflight_turn_budget(request)["status"])
        request["declaration"][0]["step_id"] = good["id"]
        request["declaration"][0]["action"] = literal
        request["declaration"][0]["ability"] = "longsword-routine"
        self.assertEqual("invalid_request", preflight_turn_budget(request)["status"])


if __name__ == "__main__":
    unittest.main()
