"""No-effect acceptance for advancement and frozen branch comparison."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from scripts.gm_inspection_planning import compare_hypothetical_branches, inspect_advancement
from scripts.gm_table_evidence import evidence_digest


CONTEXT = {"universe": "fixture", "lane": "Quay", "id": "Hold-42"}


def source(kind, locator, value=None):
    ref = {"kind": kind, "locator": locator, "url": "fixture:quay-42", "context": CONTEXT}
    return ref | ({"sha256": evidence_digest(value)} if value is not None else {})


def advancement_packet():
    ledger = source("ledger", "Quay advancement ledger")
    row = {"actor": "Iona", "clock": "day", "unit": "cp", "amount": 2, "source": "ledger"}
    entries = [
        row | {"id": "e-1", "grant_id": "grant-1", "at": 11, "order": 0, "status": "earned"},
        row | {"id": "e-2", "grant_id": "grant-1", "at": 12, "order": 0, "status": "awarded", "receipt_id": "close-11"},
        row | {"id": "e-3", "grant_id": "grant-1", "at": 12, "order": 1, "status": "applied",
               "receipt_id": "sheet-update-1", "effect_id": "cp-001"},
        row | {"id": "e-4", "grant_id": "grant-2", "at": 13, "order": 0, "status": "earned"},
        row | {"id": "e-5", "grant_id": "grant-3", "at": 13, "order": 1, "status": "earned", "unit": "xp", "amount": 100},
        row | {"id": "e-6", "grant_id": "grant-3", "at": 14, "order": 0, "status": "awarded", "unit": "xp",
               "amount": 100, "receipt_id": "close-12"},
        row | {"id": "e-7", "grant_id": "grant-3", "at": 15, "order": 0, "status": "applied", "unit": "xp",
               "amount": 100, "receipt_id": "sheet-update-2", "effect_id": "xp-001"},
    ]
    return {"context": CONTEXT, "actor": "Iona", "clock": "day", "at": 14,
            "sources": {"sheet": source("ratified_sheet", "Iona scholarship revision 3"), "ledger": ledger},
            "opening": {"source": "sheet", "revision": "v3", "actor": "Iona", "clock": "day", "at": 10,
                        "balances": {"cp": 15, "xp": 800}, "included_grants": ["earlier-grant"]},
            "coverage": {"source": "ledger", "actor": "Iona", "clock": "day", "start": 10, "through": 14,
                         "complete": True}, "entries": entries}


def branches_packet():
    low = {"actor": "Iona", "label": "Near dock", "dc": 11}
    high = {"actor": "Iona", "label": "Far dock", "dc": 17}
    freeze = {"id": CONTEXT["id"], "clock": "day", "at": 10, "revision": "v3",
              "clocks": {"clocks": {"day": {"now": 10, "source": "checkpoint"}},
                         "events": [{"id": "tide", "clock": "day", "at": 12, "source": "tide"}]}}
    return {"context": CONTEXT, "snapshot": {"source": "checkpoint", "record": freeze},
            "sources": {"checkpoint": source("checkpoint", "Holding point", freeze),
                        "player": source("player_message", "Comparison request"), "tide": source("ledger", "Tide"),
                        "roll": source("dice_receipt", "Captured fixture die", [14]),
                        "rule-a": source("rule", "Near dock DC", low), "rule-b": source("rule", "Far dock DC", high)},
            "dice": {"source": "roll", "operation": "check_35e", "values": [14]},
            "branches": [
                {"id": "near", "declaration": "I wait.", "source": "player",
                 "advance": {"clock": "day", "kind": "wait", "ticks": 1, "source": "player"},
                 "check": {"source": "rule-a", "arguments": low}},
                {"id": "far", "declaration": "I walk to the far dock.", "source": "player",
                 "advance": {"clock": "day", "kind": "wait", "ticks": 2, "source": "player"},
                 "check": {"source": "rule-b", "arguments": high}},
            ]}


class AdvancementInspectionTests(unittest.TestCase):
    def test_reconciles_only_applied_grants_and_preserves_future_entries(self):
        request = advancement_packet()
        untouched = deepcopy(request)
        result = inspect_advancement(request)
        self.assertEqual(result["status"], "verified", result)
        self.assertEqual(result["projected_sheet_totals"], {"cp": 17, "xp": 800})
        self.assertEqual(result["pending_formal_award"], ["grant-2"])
        self.assertEqual(result["formally_awarded_unapplied"], ["grant-3"])
        self.assertEqual(result["beyond_checkpoint"], ["e-7"])
        self.assertEqual(request, untouched)
        doubled = request | {"entries": request["entries"] + [request["entries"][2]]}
        self.assertEqual(inspect_advancement(doubled), result)
        self.assertEqual((result["writes"], result["rolls"], result["time_advanced"]), (0, 0, False))

    def test_partial_ledger_refuses_a_verified_balance_and_repeat_application_fails(self):
        request = advancement_packet()
        partial = inspect_advancement(request | {"coverage": None})
        self.assertEqual(partial["status"], "partial")
        self.assertIsNone(partial["projected_sheet_totals"])
        request["opening"]["included_grants"].append("grant-1")
        self.assertEqual(inspect_advancement(request)["status"], "invalid_request")


class BranchInspectionTests(unittest.TestCase):
    def test_same_snapshot_and_same_captured_die_diverge_without_roll_or_advance(self):
        request = branches_packet()
        original = deepcopy(request)
        with patch("scripts.gm_rules.randbelow", side_effect=AssertionError("fresh dice would change play")):
            result = compare_hypothetical_branches(request)
        self.assertEqual(result["status"], "prepared", result)
        near, far = (row["checks"] for row in result["branches"])
        self.assertEqual((near["clock"]["events"][0]["status"], far["clock"]["events"][0]["status"]),
                         ("future", "crossed"))
        self.assertTrue(near["captured_dice_replay"]["success"])
        self.assertFalse(far["captured_dice_replay"]["success"])
        self.assertEqual((result["writes"], result["rolls"], result["time_advanced"]), (0, 0, False))
        self.assertEqual(request, original)

    def test_ambiguous_action_stops_before_time_or_dice_projection(self):
        request = branches_packet()
        request["branches"][0]["declaration"] = "I might wait. I walk to the near dock."
        result = compare_hypothetical_branches(request)
        self.assertEqual(result["status"], "hold", result)
        self.assertEqual(list(result["branches"][0]["checks"]), ["declaration"])

    def test_changes_to_checkpoint_or_dice_require_original_receipts(self):
        request = branches_packet()
        request["snapshot"]["record"]["at"] = 11
        self.assertEqual(compare_hypothetical_branches(request)["status"], "invalid_request")
        request = branches_packet()
        request["dice"]["values"][0] = 16
        self.assertEqual(compare_hypothetical_branches(request)["status"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
