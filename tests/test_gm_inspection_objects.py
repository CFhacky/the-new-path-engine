import copy
import unittest

from scripts.gm_inspection_objects import (
    inspect_artifact_custody, inspect_attribution, inspect_intelligent_item, inspect_oath_bargain,
)


def scoped(**payload):
    context = {"universe": "test-universe", "lane": "test-harbor", "id": "S004"}
    sources = {key: {"kind": "fixture", "url": f"fixture:inspection/{key}", "locator": key,
                     "context": dict(context, id="S003")}
               for key in ("artifact", "event", "coverage", "item", "action", "perception", "oath", "clause")}
    return {"context": context, "clock": "harbor-watch", "at": 12, "sources": sources, **payload}


def coverage():
    return {"from": 0, "through": 12, "source": "coverage"}


def custody_event(kind, when, status="accepted", **facts):
    return {"id": f"artifact-{kind}-{when}", "at": when, "artifact": "copper-lens", "kind": kind,
            "source": "event", "status": status, **facts}


class InspectionTests(unittest.TestCase):
    def assert_read_only(self, result):
        self.assertEqual((result["writes"], result["rolls"], result["time_advanced"]), (0, 0, False))
        self.assertRegex(result["receipt_sha256"], "^[a-f0-9]{64}$")

    def test_artifact_loan_custody_and_attunement_follow_accepted_events(self):
        artifact = {"id": "copper-lens", "at": 1, "source": "artifact", "owner": "owner", "holder": "owner",
                    "container": None, "attuned_to": None, "attunement_required": True, "revision": "v1"}
        moves = [custody_event("assign", 2, to="bearer"),
                 custody_event("loan", 3, **{"from": "owner", "to": "bearer", "due_at": 8}),
                 custody_event("attune", 4, actor="bearer"),
                 custody_event("stow", 5, actor="bearer", container="strongbox", sealed=True),
                 custody_event("open", 6, actor="bearer", container="strongbox"),
                 custody_event("retrieve", 7, actor="bearer", container="strongbox"),
                 custody_event("equip", 8, actor="bearer"),
                 custody_event("alter", 9, actor="bearer", before="v1", after="v2"),
                 custody_event("return", 10, status="reported", **{"from": "bearer", "to": "owner",
                                                                     "loan_id": "artifact-loan-3"})]
        packet = scoped(artifact=artifact, events=moves, actor="bearer", coverage=coverage())
        result = inspect_artifact_custody(packet)
        self.assert_read_only(result)
        self.assertEqual(inspect_artifact_custody(packet), result)
        self.assertEqual(result["last_confirmed"]["owner"], "owner")
        self.assertEqual(result["last_confirmed"]["holder"], "bearer")
        self.assertEqual(result["last_confirmed"]["revision"], "v2")
        self.assertTrue(result["last_confirmed"]["loan"]["overdue"])
        self.assertTrue(result["custody_and_attunement_permit_use"])
        self.assertEqual(result["pending"][0]["status"], "reported")
        self.assertNotIn("overdue", artifact)
        self.assertIsNone(inspect_artifact_custody(packet | {"coverage": None})["custody_and_attunement_permit_use"])

    def test_assignment_does_not_establish_use_and_bad_retrieval_holds(self):
        artifact = {"id": "copper-lens", "at": 1, "source": "artifact", "attunement_required": False}
        packet = scoped(artifact=artifact, events=[custody_event("assign", 2, to="bearer")], actor="bearer",
                        coverage=coverage())
        actual = inspect_artifact_custody(packet)
        self.assertEqual(actual["last_confirmed"]["assigned_to"], "bearer")
        self.assertIsNone(actual["last_confirmed"]["holder"])
        self.assertIsNone(actual["custody_and_attunement_permit_use"])
        packet["artifact"] |= {"holder": "bearer", "container": "strongbox", "sealed": True}
        packet["events"].append(custody_event("retrieve", 3, actor="bearer", container="strongbox"))
        denied = inspect_artifact_custody(packet)
        self.assertEqual(denied["status"], "invalid_request")
        self.assertIn("open container", denied["reason"])

    def test_caller_cannot_infer_missing_artifact_container(self):
        packet = scoped(artifact={"id": "copper-lens", "at": 1, "source": "artifact", "holder": "bearer",
                                  "attunement_required": False}, events=[], actor="bearer", coverage=coverage())
        self.assertIsNone(inspect_artifact_custody(packet)["custody_and_attunement_permit_use"])
        packet["artifact"]["container"] = None
        self.assertTrue(inspect_artifact_custody(packet)["custody_and_attunement_permit_use"])

    def test_intelligent_item_reuses_existing_procedure_with_prior_binding(self):
        item = {"id": "bronze-sword", "revision": "v2", "ratified": True, "source": "item", "effective_at": 3,
                "triggers": ["sheathe"], "wielder_test": "Resolve", "item_test": "Ego", "duration_rule": "pinned-duration"}
        action = {"id": "act", "actor": "bearer", "wording": "sheathe", "source": "action", "perceived": True,
                  "perception_source": "perception"}
        prior = {"id": "original-result", "at": 2, "until": 13, "source": "event", "status": "accepted",
                 "item": "bronze-sword", "revision": "v1", "wielder": "bearer", "outcome": "hold"}

        checked = []

        def evaluate(procedure, *, at, facts, episodes):
            checked.append((procedure, at, facts, episodes))
            return {"status": "bound outcome", "outcome": "hold"}

        request = scoped(item=item, action=action, outcomes=[prior])
        result = inspect_intelligent_item(request, evaluator=evaluate)
        self.assert_read_only(result)
        self.assertEqual(result["status"], "bound outcome")
        self.assertEqual(result["binding_outcome"]["id"], "original-result")
        self.assertEqual(checked[0][0], "item_conflict")
        self.assertEqual(checked[0][2]["triggers"], ["sheathe"])
        self.assertEqual(checked[0][3][0]["kind"], "item_outcome")
        held = inspect_intelligent_item(request | {"outcomes": []}, evaluator=evaluate)
        self.assertEqual(held["status"], "outcome_history_required")
        self.assertEqual(len(checked), 1)
        action["perceived"] = None
        action.pop("perception_source")
        self.assertEqual(inspect_intelligent_item(request | {"outcomes": []}, evaluator=evaluate)["status"],
                         "perception_required")

    def test_oath_exact_terms_and_unsupported_breach(self):
        clause = {"id": "gate", "text": "Leave the west gate closed while the courier is away.", "actor": "keeper",
                  "beneficiary": "courier", "action": "open", "target": "west gate", "effect": "prohibited",
                  "source": "clause", "exceptions": {"flood": "Opening is permitted on a recorded flood alarm."}}
        contract = {"id": "contract", "parties": ["keeper", "courier"], "adjudicators": ["judge"], "accepted_at": 1,
                    "expires_at": 16, "ratified": True, "source": "oath", "clauses": [clause]}
        act = {"actor": "keeper", "action": "open", "target": "west gate", "source": "action"}
        pending = {"id": "claim", "at": 11, "agreement": "contract", "clause": "gate", "actor": "keeper",
                   "source": "event", "kind": "breach_recorded", "status": "reported"}
        packet = scoped(agreement=contract, events=[pending], proposed=act, coverage=coverage())
        result = inspect_oath_bargain(packet)
        self.assert_read_only(result)
        self.assertEqual(result["touched_clauses"][0]["text"], clause["text"])
        self.assertEqual(result["recorded_outcomes"], {})
        self.assertTrue(result["proposed_action_held"])
        pending["status"] = "accepted"
        self.assertEqual(inspect_oath_bargain(packet)["status"], "invalid_request")
        pending["actor"] = "judge"
        self.assertEqual(inspect_oath_bargain(packet)["clause_status"]["gate"], "breach_recorded")

    def test_attribution_requires_actual_delivery_and_separates_faction_view(self):
        incident = {"id": "lost-barge", "at": 2, "source": "artifact"}
        claims = [{"id": "claim-1", "incident": "lost-barge", "at": 3, "speaker": "shore-warden", "subject": "pilot",
                   "kind": "blame", "basis": "report", "statement": "The pilot let the rope go.", "source": "event"},
                  {"id": "claim-2", "incident": "lost-barge", "at": 4, "speaker": "rival", "subject": "crew",
                   "kind": "credit", "basis": "firsthand", "statement": "The crew rescued the ferryman.", "source": "event"}]
        receipts = [{"id": "send", "at": 6, "claim": "claim-1", "receiver": "guild", "method": "dispatch_only", "source": "event"},
                    {"id": "read", "at": 7, "claim": "claim-2", "receiver": "guild", "method": "read", "source": "event"},
                    {"id": "belief", "at": 8, "claim": "claim-1", "receiver": "council", "method": "recorded_belief",
                     "recorded_effect": "Public inquiry opened.", "source": "oath"}]
        packet = scoped(incident=incident, claims=claims, deliveries=receipts)
        guild = inspect_attribution(packet | {"audience": "guild"})
        self.assert_read_only(guild)
        self.assertIsNone(guild["claims"])
        self.assertEqual(set(guild["received"]), {"guild"})
        received = guild["received"]["guild"]
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["claim"]["subject"], "crew")
        self.assertFalse(received[0]["recorded_belief"])
        self.assertNotIn("Public inquiry opened.", str(guild))
        council = inspect_attribution(packet | {"audience": "council"})
        self.assertEqual(council["received"]["council"][0]["claim"]["basis"], "report")
        self.assertTrue(council["received"]["council"][0]["recorded_belief"])
        foreign = copy.deepcopy(packet)
        foreign["sources"]["oath"]["context"]["lane"] = "other-lane"
        self.assertEqual(inspect_attribution(foreign)["status"], "invalid_request")

    def test_distorted_report_only_exposes_the_received_version(self):
        incident = {"id": "amber-debt", "at": 2, "source": "artifact"}
        claim = {"id": "truth", "incident": "amber-debt", "at": 3, "speaker": "secret-liable", "subject": "nameless",
                 "kind": "credit", "basis": "firsthand", "statement": "Private evidence.", "source": "event"}
        delivery = {"id": "heard", "at": 4, "claim": "truth", "receiver": "guild", "method": "heard",
                    "accuracy": "distorted", "received_statement": "The courier ran.", "source": "event"}
        packet = scoped(incident=incident, claims=[claim], deliveries=[delivery], audience="guild")
        result = inspect_attribution(packet)
        self.assertEqual(result["received"]["guild"][0]["claim"]["statement"], "The courier ran.")
        self.assertNotIn("Private evidence.", str(result))
        self.assertNotIn("secret-liable", str(result))


if __name__ == "__main__":
    unittest.main()
