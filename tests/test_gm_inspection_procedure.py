from hashlib import sha256
import json
import unittest

from scripts.gm_inspection_procedure import EFFECTS, GATES, inspect_pre_response_procedure
from scripts.gm_table_evidence import evidence_digest


class ProcedureTests(unittest.TestCase):
    @staticmethod
    def store_receipt(request, evidence):
        receipt = request["response"]["tool_receipts"][0]
        report = receipt["report"]
        report.pop("receipt_sha256", None)
        report["receipt_sha256"] = evidence_digest(report)
        evidence["opened_sources"][receipt["source"]] = json.dumps(report)

    def fixture(self):
        context = {"universe": "Universe 2", "lane": "Arik–Hell", "id": "S076"}
        procedure_text = "\n".join(f"Check {gate} before responding." for gate in GATES)
        skill = {"skill": "campaign-session-protocol", "path": "SKILL.md",
                 "sha256": sha256(procedure_text.encode()).hexdigest()}
        rules = {gate: f"Check {gate} before responding." for gate in GATES}
        tool = "inspect_npc_identity"
        report = {"context": context, "inspection": tool, "status": "inspected", "operation_status": "resolved",
                  "result": {"context": context, "status": "resolved"}, **EFFECTS}
        knowledge = {"context": context, "id": "seen-gate", "actor": "Arik", "at": 4,
                     "source": "checkpoint", "topic": "gate", "basis": "firsthand", "fact": "the open gate"}
        knowledge["acquired_at"] = knowledge.pop("at")
        request = {"context": context, "sources": {
                       "checkpoint": {"kind": "canon", "url": "fixture:/lane", "locator": "boundary", "context": context},
                       "receipt": {"kind": "receipt", "url": "fixture:/receipt", "locator": "run", "context": context}},
                   "procedure": skill | {"rules": rules, "required_sources": ["checkpoint"],
                                         "required_tools": [tool]},
                   "response": {"actor": "Arik", "at": 9, "public_draft": "Arik observed the open gate.",
                                "knowledge_evidence": [knowledge],
                                "tool_receipts": [{"source": "receipt", "tool": tool, "report": report}],
                                "choice": {"source": "checkpoint", "statement": "Decide whether to approach the gate",
                                           "resolved": False, "player_action": None},
                                "stop": {"source": "checkpoint", "anchor": "At the gate", "at": 9, "reached": True}}}
        opened = {"checkpoint": "S076. At the gate. Tick 9. Decide whether to approach the gate. "
                                "seen-gate Arik saw the open gate at tick 4."}
        evidence = {"prepared_skill_files": [(skill, procedure_text)], "opened_sources": opened,
                    "trusted_policy": {"operation": tool, "source_urls": ["fixture:/lane"], "opened_urls": ["fixture:/lane"]}}
        self.store_receipt(request, evidence)
        return request, evidence

    def test_checks_each_procedure_gate_with_bound_evidence(self):
        request, evidence = self.fixture()
        result = inspect_pre_response_procedure(request, **evidence)
        self.assertEqual(result["status"], "checked", result)
        self.assertEqual([item["test"] for item in result["checks"]], ["task_policy", "skill_procedure", *GATES])
        self.assertTrue(result["draft_authorized_for_review"])
        self.assertEqual({key: result[key] for key in EFFECTS}, EFFECTS)

    def test_digest_alone_never_verifies_tool_or_skill_application(self):
        request, evidence = self.fixture()
        missing = inspect_pre_response_procedure(request)
        self.assertFalse(missing["draft_authorized_for_review"])
        response = request["response"]
        response["tool_receipts"][0]["report"]["writes"] = 1
        response["choice"]["player_action"] = "Approached the gate"
        response["public_draft"] = "A private ambush is waiting."
        response["stop"]["at"] += 1
        result = inspect_pre_response_procedure(request, **evidence)
        failed = [row["test"] for row in result["checks"] if not row["passed"]]
        self.assertEqual(failed, ["tool_calls", "knowledge", "player_choice", "stopping_point"])
        self.assertNotIn("ambush", repr(result))

    def test_valid_digest_cannot_turn_a_continuation_into_a_finished_check(self):
        for pending in ({"status": "inputs_required"},
                        {"operation_status": "evidence_required", "result": {"status": "evidence_required"}},
                        {"operation_status": "made_up_status", "result": {"status": "made_up_status"}},
                        {"next_call": {"tool": "route_campaign_inspection"}}):
            with self.subTest(pending=pending):
                request, evidence = self.fixture()
                report = request["response"]["tool_receipts"][0]["report"]
                report.update(pending)
                self.store_receipt(request, evidence)
                result = inspect_pre_response_procedure(request, **evidence)
                self.assertEqual(result["status"], "hold")
                self.assertFalse(result["draft_authorized_for_review"])
                self.assertFalse(next(row for row in result["checks"] if row["test"] == "tool_calls")["passed"])

    def test_receipt_cannot_be_renamed_or_replaced_by_a_matching_citation(self):
        request, evidence = self.fixture()
        receipt = request["response"]["tool_receipts"][0]
        evidence["opened_sources"]["receipt"] = f"inspect_npc_identity {receipt['report']['receipt_sha256']}"
        self.assertEqual(inspect_pre_response_procedure(request, **evidence)["status"], "hold")
        receipt["report"]["inspection"] = "inspect_multi_lane_resume"
        self.store_receipt(request, evidence)
        self.assertEqual(inspect_pre_response_procedure(request, **evidence)["status"], "hold")

    def test_caller_cannot_remove_the_task_tool_or_its_source_requirement(self):
        request, evidence = self.fixture()
        request["procedure"]["required_tools"] = ["inspect_artifact_custody"]
        receipt = request["response"]["tool_receipts"][0]
        receipt["tool"] = receipt["report"]["inspection"] = "inspect_artifact_custody"
        receipt["report"].update(operation_status="verified", result={"status": "verified"})
        evidence["trusted_policy"]["source_urls"].append("fixture:/canonical-roster")
        self.store_receipt(request, evidence)
        result = inspect_pre_response_procedure(request, **evidence)
        checks = {row["test"]: row for row in result["checks"]}
        self.assertEqual(result["status"], "hold")
        self.assertEqual(checks["tool_calls"]["missing"], ["inspect_npc_identity"])
        self.assertEqual(checks["source_opens"]["missing"], ["fixture:/canonical-roster"])

    def test_exact_receipt_and_caller_rubric_alone_cannot_replace_the_active_task(self):
        request, evidence = self.fixture()
        evidence.pop("trusted_policy")
        result = inspect_pre_response_procedure(request, **evidence)
        self.assertEqual(result["status"], "hold")
        self.assertFalse(result["checks"][0]["passed"])

    def test_complete_standalone_comparison_requires_an_original_named_envelope(self):
        request, evidence = self.fixture()
        tool = "compare_hypothetical_branches"
        request["procedure"]["required_tools"] = [tool]
        evidence["trusted_policy"]["operation"] = tool
        report = {"context": request["context"], "status": "prepared", **EFFECTS}
        receipt = request["response"]["tool_receipts"][0]
        receipt.update(tool=tool, report=report)
        self.store_receipt(request, evidence)
        self.assertEqual(inspect_pre_response_procedure(request, **evidence)["status"], "hold")
        evidence["opened_sources"]["receipt"] = json.dumps({"tool": tool, "report": report})
        self.assertEqual(inspect_pre_response_procedure(request, **evidence)["status"], "checked")
