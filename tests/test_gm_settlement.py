"""Regression tests through the existing scene adapter and real Rust subprocess."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import gm_scene as gm


@unittest.skipUnless(shutil.which("cargo") or os.environ.get("GM_SCENE_BIN"), "Rust binary required")
class SettlementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("GM_SCENE_BIN"):
            subprocess.run(["cargo", "build", "--locked", "--release", "--manifest-path",
                            str(gm.ROOT / "native/Cargo.toml"), "--bin", "gm-scene"], check=True)

    def setUp(self):
        path = gm.ROOT / "examples/gm_tools/settled_service.json"
        self.f = json.loads(path.read_text(encoding="utf-8"))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal = Path(tmp.name) / "not-created.sqlite3"
        patcher = patch.dict(os.environ, {"GM_SCENE_JOURNAL": str(self.journal)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def preview(self):
        r = gm.run_gm_procedure("local_market", "fixture", "clerk", 14, self.f)
        self.assertFalse(self.journal.exists())
        return r

    def test_late_condition_does_not_block_or_become_a_term(self):
        r = self.preview()
        self.assertEqual(r["status"], "receipt_ready")
        self.assertEqual(r["excluded_new_conditions"], ["registry_name"])
        self.assertEqual(r["missing_agreed_conditions"], [])

    def test_commission_and_rebate_do_not_rewrite_actual_payment(self):
        r = self.preview()
        self.assertEqual((r["receipt"]["gross_paid"], r["receipt"]["agreed_rebate"]), (3, 1))
        self.assertEqual(r["receipt"]["payment_source"], "fixture:payment")
        self.assertIsNone(r["handed_over"])
        self.assertIsNone(r["rebate_transferred"])
        self.assertIsNone(r["goods_received"])
        self.assertIs(r["committed"], False)
        self.f["offer"]["rebate"] = 0
        self.assertEqual(self.preview()["receipt"]["gross_paid"], 3)

    def test_agreed_condition_waits_until_evidenced(self):
        self.f["offer"]["receipt_requires"] = ["registry_name"]
        self.assertEqual(self.preview()["status"], "await_agreed_condition")
        self.assertIsNone(self.preview()["receipt"])
        self.f["fulfilled"] = [{"term":"registry_name", "source":"fixture:name", "at":14, "offer_id":"service-1"}]
        self.assertEqual(self.preview()["status"], "receipt_ready")

    def test_unusable_evidence_and_invalid_deals(self):
        for section, key, bad in [("payment","currency","gold"), ("payment","payer","Other"),
                                  ("payment","payee","Other"), ("payment","offer_id","other"),
                                  ("acceptance","offer_id","other"), ("payment","source"," "),
                                  ("offer","at",13), ("payment","at",15),
                                  ("offer","rebate",2), ("offer","commission",4)]:
            with self.subTest(section=section,key=key), patch.dict(self.f[section],{key:bad}):
                self.assertEqual(self.preview()["status"], "needs_evidence")

    def test_under_and_overpayment_require_review(self):
        for amount in (2,4):
            with self.subTest(amount=amount), patch.dict(self.f["payment"], {"amount":amount}):
                r = self.preview()
                self.assertEqual(r["status"], "review_payment")
                self.assertIsNone(r["receipt"])

    def test_invented_or_misdated_fulfillment_is_rejected(self):
        proof = {"term":"registry_name", "source":"fixture:name", "at":14, "offer_id":"service-1"}
        self.f["fulfilled"] = [proof]
        self.assertEqual(self.preview()["status"], "needs_evidence")
        self.f["offer"]["receipt_requires"] = ["registry_name"]
        for key, bad in [("source",""), ("at",15), ("at",9), ("offer_id","other")]:
            with self.subTest(key=key), patch.dict(proof,{key:bad}):
                self.assertEqual(self.preview()["status"], "needs_evidence")
