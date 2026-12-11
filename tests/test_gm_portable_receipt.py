import copy
import json
import unittest
from unittest.mock import patch

from scripts.gm_close import reconcile_session_close
from scripts.gm_shared_close import state, PortableReceiptError


class PortableReceiptTests(unittest.TestCase):
    def setUp(self):
        self.req = dict(session="S001", source="fixture", heading="Session 1",
                        master_markdown="# Session 1\n- Clerk spent one token.\n- Clerk completed the test.",
                        universe="Universe 2", played=True, reviewed=True,
                        claims=[dict(excerpt="Clerk spent one token.", area="Other", status="confirmed",
                                     kind="RESOURCE", effect_id="token", amount=-1),
                                dict(excerpt="Clerk completed the test.", area="Character",
                                     status="confirmed", roll_id="r", success=True)],
                        changes=[dict(receipt=dict(status="recorded", writes=[
                            dict(effect_id="token", state="applied")]),
                            effects=[dict(effect_id="token", before=4, after=3)])],
                        rolls=[dict(id="r", receipt=dict(status="resolved", result=dict(success=True)))])

    def result(self, saved, req=None):
        register = "U2J 000001 " + json.dumps(saved) + "\nU2 CLOSE CURSOR 000001"
        with patch.dict("os.environ", {}, clear=True):
            return reconcile_session_close(**(req or self.req), save=True, shared_register=register,
                                           register_url="https://example.test/shared-register")

    def check_blocked(self, receipt, field):
        result = self.result(receipt)
        self.assertEqual((result["status"], result["writes"], result["receipt_ordinal"], result["field"]),
                         ("needs_reconciliation", 0, 1, field))
        self.assertIn(field, result["error"])
        self.assertTrue({"content_update", "ordinal", "milestone_id"}.isdisjoint(result))

    def test_effect_requires_its_own_id_even_if_the_change_has_it(self):
        bad = copy.deepcopy(self.req)
        del bad["changes"][0]["effects"][0]["effect_id"]
        bad["changes"][0]["effect_id"] = "token"
        self.check_blocked(bad, "changes[0].effects[0].effect_id")

    def test_success_must_be_nested_in_the_resolved_receipt(self):
        bad = copy.deepcopy(self.req)
        roll = bad["rolls"][0]
        roll["result"] = roll["receipt"].pop("result")
        self.check_blocked(bad, "rolls[0].receipt.result")
        for val in (None, "true", 1):
            roll["receipt"]["result"] = {"success": val}
            self.check_blocked(bad, "rolls[0].receipt.result.success")

    def test_report_the_first_fault_then_the_next_and_recover(self):
        fixed = copy.deepcopy(self.req)
        effect = fixed["changes"][0]["effects"][0]
        name = effect.pop("effect_id")
        roll = fixed["rolls"][0]["receipt"]
        result = roll.pop("result")
        self.check_blocked(fixed, "changes[0].effects[0].effect_id")
        effect["effect_id"] = name
        self.check_blocked(fixed, "rolls[0].receipt.result")
        roll["result"] = result
        for _ in range(2):
            replay = self.result(fixed)
            self.assertEqual((replay["status"], replay["writes"], replay["ordinal"]),
                             ("already_closed", 0, 1))

    def test_historic_fault_blocks_a_distinct_valid_new_session(self):
        bad = copy.deepcopy(self.req)
        bad["claims"] = {}
        new = self.req | dict(session="S002", heading="Session 2", claims=[], changes=[], rolls=[],
                              master_markdown="# Session 2\nOther distinct prose")
        result = self.result(bad, new)
        self.assertEqual((result["status"], result["field"], result["writes"]),
                         ("needs_reconciliation", "claims", 0))
        self.assertNotIn("content_update", result)

    def test_portable_register_rejects_a_different_original_id_or_synthetic_scope(self):
        for metadata in ("[[SESSION:U2-002:Fixture]]", "Universe / lane / branch: Universe 2 / Quay / synthetic"):
            with self.subTest(metadata=metadata):
                saved = self.req | {"master_markdown": self.req["master_markdown"].replace("# Session 1\n", f"# Session 1\n{metadata}\n")}
                self.check_blocked(saved, "master_markdown")

    def test_low_level_reader_still_raises_value_error_with_ordinal_and_path(self):
        with self.assertRaises(PortableReceiptError) as caught:
            state("U2J 000001 {\nU2 CLOSE CURSOR 000001")
        self.assertIsInstance(caught.exception, ValueError)
        self.assertEqual((caught.exception.ordinal, caught.exception.field), (1, "$"))
