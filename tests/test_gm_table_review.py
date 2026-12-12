from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from scripts.gm_table_review import review_unsupported_action


CONTEXT = {"universe": "U2 test", "lane": "training-pit", "id": "gmr-01"}


def review_request():
    weapon = dict(name="Training sword", dice="1d8", bonus=1,
                  threat_range=19, crit_mult=2, dmg_type="slashing")
    attacker = dict(name="A", bab=6, attack_bonus=3, stance="Guarded", weapon=weapon)
    turn = dict(attacker=attacker | {"strikes": [{"target": "B"}, {"target": "C"}]}, targets=["B", "C"])
    state = [dict(name=name, hp=30, max_hp=30, ac=15, dr=0, defense_skill="Dodge",
                  defense_value=9, nonlethal=0) for name in "ABC"]
    objective = "Hold the doorway"
    alternative = {"id": "B-first", "objective": objective, "source": "checkpoint",
                   "turn": {"attacker": attacker | {"strikes": [{"target": "B"}]}, "targets": ["B"]}}
    return {"context": CONTEXT, "objective": objective, "turn": turn, "state": state,
            "source": "checkpoint", "sources": {"checkpoint": {"kind": "fixture",
                "url": "fixture:action-review", "locator": "turn after checkpoint", "context": CONTEXT}},
            "alternatives": [alternative]}


class UnsupportedActionReviewTests(TestCase):
    def test_exact_refusal_and_explicit_supported_option_without_dice(self):
        request = review_request()
        baseline = deepcopy(request)
        with patch("scripts.encounter.scene", side_effect=AssertionError("entered a turn")), \
                patch("scripts.fused_round.roll_die", side_effect=AssertionError("rolled dice")):
            result = review_unsupported_action(request)
        self.assertEqual(request, baseline)
        self.assertEqual(result, review_unsupported_action(request))
        self.assertEqual(result["status"], "needs_player_choice")
        self.assertEqual(result["blocker"], "several_targets")
        self.assertIn("several participants", result["original"]["reason"])
        self.assertEqual(result["alternatives"][0]["target"], "B")
        self.assertEqual(result["writes"], 0)

    def test_does_not_approve_unverified_staggered_conversion(self):
        request = review_request()
        request["turn"] = deepcopy(request["alternatives"][0]["turn"])
        request["state"][0]["nonlethal"] = 30
        result = review_unsupported_action(request)
        self.assertEqual(result["status"], "ruling_required")
        self.assertEqual(result["blocker"], "staggered")
        self.assertEqual(result["alternatives"][0]["status"], "unsupported")

    def test_screened_option_cannot_replace_the_player_or_checkpoint(self):
        request = review_request()
        request["alternatives"][0]["turn"]["attacker"]["name"] = "C"
        self.assertEqual(review_unsupported_action(request)["status"], "invalid_request")
        request = review_request()
        request["sources"]["checkpoint"]["context"] = CONTEXT | {"id": "different"}
        self.assertEqual(review_unsupported_action(request)["status"], "invalid_request")

    def test_supported_declaration_uses_only_static_checks(self):
        request = review_request()
        request["turn"] = request["alternatives"][0]["turn"]
        result = review_unsupported_action(request)
        self.assertEqual(result["status"], "no_static_refusal")
        self.assertEqual(result["alternatives"], [])
