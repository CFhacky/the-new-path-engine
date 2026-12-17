import unittest

from scripts.gm_table_investigation import build_investigation_evidence_board
from scripts.gm_table_treasury import audit_treasury_commitments


CONTEXT = {"universe": "demo", "lane": "Borough hall", "id": "ledger-close"}
CLOCK = "Borough watch"


def sources(*keys):
    return {key: {"kind": "fixture", "url": f"fixture:{key}", "locator": key, "context": CONTEXT.copy()}
            for key in keys}


def entry(key, amount, kind, origin, *, obligation=None, at=2, order=0):
    row = {"id": key, "at": at, "order": order, "amount": amount, "kind": kind, "from": origin,
           "source": "transaction-ledger"}
    return row | {"obligation": obligation} if obligation else row


def treasury_request():
    return {"context": CONTEXT.copy(), "account": "works", "currency": "copper pennies", "clock": CLOCK,
            "start": 1, "at": 9, "sources": sources("opening", "transaction-ledger", "coverage"),
            "opening": {"cash": 100, "obligations": {}, "source": "opening"},
            "entries": [entry("pledge", 40, "pledge", "free", obligation="pier"),
                        entry("commit", 30, "commit", "pledged", obligation="pier", at=3),
                        entry("hold", 18, "hold", "committed", obligation="pier", at=4),
                        entry("pay", 4, "spend", "held", obligation="pier", at=5)],
            "coverage": {"account": "works", "currency": "copper pennies", "clock": CLOCK,
                         "start": 1, "through": 9, "complete": True, "source": "coverage"}}


class TreasuryTests(unittest.TestCase):
    def test_pledge_is_separate_and_hold_and_spend_transfer_the_previous_balance(self):
        request = treasury_request()
        request["entries"].extend([request["entries"][-1], entry("later", 5, "spend", "free", at=10)])
        result = audit_treasury_commitments(request)
        self.assertEqual(result["status"], "verified", result)
        self.assertEqual(result["totals"], {"pledged": 10, "committed": 12, "held": 14, "cash_on_hand": 96,
                                            "available": 70, "shortfall": 0, "spent_in_window": 4,
                                            "credited_in_window": 0})
        self.assertEqual(result["duplicate_entries"], ["pay"])
        self.assertEqual(result["writes"], 0)
        self.assertEqual(audit_treasury_commitments(request), result)

    def test_incomplete_or_cross_currency_coverage_keeps_closing_balance_unknown(self):
        request = treasury_request()
        request["coverage"]["through"] = 8
        result = audit_treasury_commitments(request)
        self.assertEqual(result["status"], "unverified")
        self.assertIsNone(result["totals"])
        request["coverage"]["currency"] = "silver pennies"
        self.assertEqual(audit_treasury_commitments(request)["status"], "invalid_request")

    def test_shortfall_is_visible_and_free_payment_cannot_consume_a_hold(self):
        request = treasury_request()
        request["entries"] = [entry("reserve", 130, "hold", "free", obligation="mill")]
        self.assertEqual(audit_treasury_commitments(request)["totals"]["shortfall"], 30)
        request["entries"].append(entry("unrelated", 1, "spend", "free", at=3))
        result = audit_treasury_commitments(request)
        self.assertEqual(result["status"], "needs_reconciliation")
        self.assertEqual(result["blocked_entry"], "unrelated")
        self.assertIsNone(result["totals"])

    def test_conflicting_replay_and_ambiguous_same_tick_order_are_rejected(self):
        request = treasury_request()
        request["entries"].append(request["entries"][-1] | {"amount": 3})
        self.assertEqual(audit_treasury_commitments(request)["status"], "invalid_request")
        request["entries"][-1]["id"] = "another"
        self.assertEqual(audit_treasury_commitments(request)["status"], "invalid_request")
        request["entries"][-1]["order"] = 1
        self.assertEqual(audit_treasury_commitments(request)["totals"]["spent_in_window"], 7)


def access(at):
    return {"actor": "Edra", "at": at, "clock": CLOCK, "source": "access"}


def investigation_request():
    return {
        "context": CONTEXT.copy(), "viewer": "Edra", "clock": CLOCK, "at": 9,
        "sources": sources("board", "access", "register"),
        "hypotheses": [{"id": "error", "statement": "The clerk entered the wrong chest number.",
                        "source": "board", "access": [access(5)]},
                       {"id": "switch", "statement": "The porter switched the chest after signing.",
                        "source": "board"}],
        "evidence": [{"id": "seal", "statement": "The wax was intact.", "basis": "observation",
                      "origin": "inspection", "at": 3, "source": "register", "access": [access(3)]},
                     {"id": "account", "statement": "The keys never left the office.", "basis": "report",
                      "informant": "Joren", "origin": "interview-1", "at": 6, "source": "register",
                      "access": [access(8)]},
                     {"id": "repeat", "statement": "The keys were kept upstairs.", "basis": "report",
                      "informant": "Mitta", "origin": "interview-1", "at": 7, "source": "register"},
                     {"id": "inventory", "statement": "A later inventory shows a difference.", "basis": "document",
                      "origin": "new-inventory", "at": 10, "source": "register", "access": [access(10)]}],
        "links": [{"id": "seal-for-error", "hypothesis": "error", "evidence": "seal", "effect": "supports",
                   "reason": "The seal survived transit.", "source": "board", "access": [access(4)]},
                  {"id": "account-against-error", "hypothesis": "error", "evidence": "account", "effect": "undermines",
                   "reason": "Joren placed the handover at the office.", "source": "board", "access": [access(8)]},
                  {"id": "repeat-account", "hypothesis": "error", "evidence": "repeat", "effect": "undermines",
                   "reason": "Mitta repeated the same account.", "source": "board"},
                  {"id": "inventory-for-switch", "hypothesis": "switch", "evidence": "inventory", "effect": "supports",
                   "reason": "The later count put a second chest on the register.", "source": "board"}],
        "discriminators": [{"id": "counterfoil", "statement": "Compare the counterfoil with the chest seal.",
                            "hypotheses": ["error", "switch"], "source": "board", "access": [access(8)]}],
    }


class InvestigationTests(unittest.TestCase):
    def test_keeps_separate_hypotheses_and_reports_shared_origin_once(self):
        result = build_investigation_evidence_board(investigation_request())
        self.assertEqual(result["status"], "assembled", result)
        gm = result["gm_board"]
        assessment = gm["assessment"][0]
        self.assertEqual(assessment["status"], "mixed_evidence")
        self.assertEqual(assessment["independent_origin_ids"], ["inspection", "interview-1"])
        self.assertEqual(gm["evidence"][1]["basis"], "report")
        self.assertEqual(gm["evidence"][1]["informant"], "Joren")
        self.assertEqual(gm["assessment"][1]["status"], "unassessed")
        self.assertEqual(result["writes"], 0)

    def test_viewpoint_cutoff_withholds_unreceived_report_private_hypothesis_and_lead(self):
        request = investigation_request() | {"at": 6}
        board = build_investigation_evidence_board(request)["player_board"]
        self.assertEqual([row["id"] for row in board["evidence"]], ["seal"])
        self.assertEqual([row["id"] for row in board["hypotheses"]], ["error"])
        self.assertEqual(board["links"][0]["known_at"], 5)
        self.assertEqual(board["discriminators"], [])

    def test_receipt_before_evidence_cannot_make_it_visible(self):
        request = investigation_request()
        request["evidence"][1]["access"] = [access(1), access(8)]
        board = build_investigation_evidence_board(request)["player_board"]
        self.assertEqual(board["evidence"][1]["known_at"], 8)
        request["evidence"][1]["access"].pop()
        board = build_investigation_evidence_board(request)["player_board"]
        self.assertEqual([row["id"] for row in board["evidence"]], ["seal"])


if __name__ == "__main__":
    unittest.main()
