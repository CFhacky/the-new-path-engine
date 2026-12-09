from hashlib import sha256
import unittest

from scripts.gm_inspection_procedure import EFFECTS, GATES, inspect_pre_response_procedure
from scripts.gm_table_evidence import evidence_digest


class ProcedureTests(unittest.TestCase):
    def fixture(self):
        context = {"universe": "Universe 2", "lane": "Arik–Hell", "id": "S076"}
        procedure_text = "\n".join(f"Check {gate} before responding." for gate in GATES)
        skill = {"skill": "campaign-session-protocol", "path": "SKILL.md",
                 "sha256": sha256(procedure_text.encode()).hexdigest()}
        rules = {gate: f"Check {gate} before responding." for gate in GATES}
        report = {"context": context, "status": "inspected", **EFFECTS}
        report["receipt_sha256"] = evidence_digest(report)
        knowledge = {"context": context, "id": "seen-gate", "actor": "Arik", "at": 4,
                     "source": "checkpoint", "topic": "gate", "basis": "firsthand", "fact": "the open gate"}
        knowledge["acquired_at"] = knowledge.pop("at")
        request = {"context": context, "sources": {"checkpoint": {"kind": "canon", "url": "fixture:/lane",
                                                                  "locator": "boundary", "context": context}},
                   "procedure": skill | {"rules": rules, "required_sources": ["checkpoint"],
                                         "required_tools": ["read_gm_npc"]},
                   "response": {"actor": "Arik", "at": 9, "public_draft": "Arik observed the open gate.",
                                "knowledge_evidence": [knowledge],
                                "tool_receipts": [{"source": "checkpoint", "tool": "read_gm_npc", "report": report}],
                                "choice": {"source": "checkpoint", "statement": "Decide whether to approach the gate",
                                           "resolved": False, "player_action": None},
                                "stop": {"source": "checkpoint", "anchor": "At the gate", "at": 9, "reached": True}}}
        opened = {"checkpoint": f"S076. At the gate. Tick 9. Decide whether to approach the gate. "
                                f"seen-gate Arik saw the open gate at tick 4. "
                                f"read_gm_npc receipt {report['receipt_sha256']}"}
        return request, {"prepared_skill_files": [(skill, procedure_text)], "opened_sources": opened}

    def test_checks_each_procedure_gate_with_bound_evidence(self):
        request, evidence = self.fixture()
        result = inspect_pre_response_procedure(request, **evidence)
        self.assertEqual(result["status"], "checked", result)
        self.assertEqual([item["test"] for item in result["checks"]], ["skill_procedure", *GATES])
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
                        {"status": "inspected", "operation_status": "evidence_required"},
                        {"status": "inspected", "next_call": {"tool": "read_gm_npc"}}):
            with self.subTest(pending=pending):
                request, evidence = self.fixture()
                report = request["response"]["tool_receipts"][0]["report"]
                prior = report.pop("receipt_sha256")
                report.update(pending)
                report["receipt_sha256"] = evidence_digest(report)
                opened = evidence["opened_sources"]
                opened["checkpoint"] = opened["checkpoint"].replace(prior, report["receipt_sha256"])
                result = inspect_pre_response_procedure(request, **evidence)
                self.assertEqual(result["status"], "hold")
                self.assertFalse(result["draft_authorized_for_review"])
                self.assertFalse(next(row for row in result["checks"] if row["test"] == "tool_calls")["passed"])
