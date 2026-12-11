import json
import unittest

from scripts.gm_table_agency import check_player_knowledge, gate_player_declaration


HARBOR = {"universe": "fixture universe", "lane": "Harbor trial", "id": "berth-check"}
ARCHIVE = {"universe": "fixture universe", "lane": "Archive trial", "id": "archive-check"}


def source(context, locator, kind="played_record"):
    return dict(kind=kind, url="fixture:agency", locator=locator, context=context)


class DeclarationGateTests(unittest.TestCase):
    def setUp(self):
        self.condition = "exactly one is open"
        self.step = "If exactly one is open, I accept and book it under Mira Reed."
        self.evidence = {"id": "berth-count", "context": HARBOR, "source": "yard", "at": 3,
                         "condition": self.condition, "available_count": 1, "complete": True}
        self.request = {"context": HARBOR, "at": 3, "declaration_id": "hold-one-berth",
                        "declaration": self.step, "declaration_source": "player",
                        "sources": {"player": source(HARBOR, "Player turn 3", "player_message"),
                                    "yard": source(HARBOR, "Berth report 3")},
                        "evidence": [self.evidence]}

    def gate(self, **overrides):
        result = gate_player_declaration(self.request | overrides)
        self.assertEqual(result["writes"], 0)
        declaration = overrides.get("declaration", self.step)
        for step in result.get("steps", []):
            self.assertEqual(declaration[step["start"]:step["end"]], step["clause"])
        return result

    def test_one_berth_emits_the_literal_conditional_once_on_repeated_delivery(self):
        receipt = self.gate()
        self.assertEqual(receipt, self.gate(evidence=[self.evidence, dict(self.evidence)]))
        self.assertEqual(receipt["status"], "ready")
        self.assertEqual(len(receipt["steps"]), 1)
        step = receipt["steps"][0]
        self.assertEqual(step["action"], "I accept and book it under Mira Reed.")
        self.assertEqual(step["status"], "conditional")
        self.assertEqual(step["finding"], "condition_met")
        self.assertEqual(step["evidence"][0]["id"], self.evidence["id"])
        self.assertEqual(receipt["stop_reason"], "return_to_player")
        self.assertEqual(receipt["stop_offset"], len(self.step))

    def test_missing_partial_stale_wrong_scope_or_inexact_evidence_holds(self):
        for changes in ({"complete": False}, {"at": 2}, {"at": 4}, {"context": ARCHIVE},
                        {"condition": "someone found open berths"}):
            with self.subTest(changes=changes):
                held = self.gate(evidence=[self.evidence | changes])
                self.assertEqual(held["stop_reason"], "unverified_condition")
                self.assertEqual(held["stop_offset"], 0)
        self.assertEqual(self.gate(evidence=[])["status"], "held")

    def test_two_open_berths_and_conflicting_counts_do_not_authorize_bookings(self):
        two = self.evidence | {"available_count": 2}
        self.assertEqual(self.gate(evidence=[two])["stop_reason"], "condition_false")
        inconsistent = self.gate(evidence=[self.evidence, two | {"id": "second-report"}])
        self.assertEqual(inconsistent["stop_reason"], "conflicting_condition")
        self.assertEqual(self.gate(evidence=[self.evidence, two])["status"], "invalid_request")

    def test_stop_must_be_exact_and_holds_every_later_clause(self):
        literal = 'I ask “Can you hold one?”'
        request = f"{literal}\n{self.step} I pay three silver."
        stopped = self.gate(declaration=request, stop_after=literal)
        self.assertEqual([s["status"] for s in stopped["steps"]],
                         ["explicit", "held_after_stop", "held_after_stop"])
        self.assertEqual(stopped["stop_offset"], len(literal))
        self.assertEqual(self.gate(declaration=request, stop_after="hold one")["status"], "invalid_request")
        self.assertEqual(self.gate(declaration="I wait. I wait.", stop_after="I wait.")["status"],
                         "invalid_request")

    def test_non_declaration_blocks_later_choices_and_preserves_original_text(self):
        for text in ("I might pay three silver.", "I pay 3.5 coins.", "I accept or walk away.",
                     "I open the door I pay the fee.", "I plan to offer an alliance."):
            with self.subTest(text=text):
                result = self.gate(declaration=f"{text} {self.step}")
                self.assertEqual([s["status"] for s in result["steps"]],
                                 ["held_unparsed", "held_after_stop"])
                self.assertNotIn("action", result["steps"][0])

    def test_cannot_substitute_a_gm_source_for_the_player(self):
        self.assertEqual(self.gate(declaration_source="yard")["status"], "invalid_request")


class KnowledgeGateTests(unittest.TestCase):
    def setUp(self):
        self.fact = "a courier checking the archive lock"
        self.report = "a courier checked the archive lock"
        self.observation = dict(id="merel-observed", context=ARCHIVE, source="close", acquired_at=5,
                                actor="Merel", topic="courier", basis="firsthand", fact=self.fact)
        self.late = dict(id="late-report", context=ARCHIVE, source="dispatch", acquired_at=7,
                         actor="Iona", topic="courier", basis="report", informant="Merel", fact=self.report)
        self.gm_only = dict(id="gm-only", context=ARCHIVE, source="private", acquired_at=4,
                           actor="Iona", topic="identity", basis="gm_only", fact="the courier served the print guild")
        self.original = {"context": ARCHIVE, "at": 6, "actor": "Iona",
                         "draft": f"Iona observed {self.fact}.",
                         "sources": {"close": source(ARCHIVE, "Merel in the archive"),
                                     "dispatch": source(ARCHIVE, "Hypothetical later receipt"),
                                     "private": source(ARCHIVE, "GM-only content")},
                         "evidence": [self.observation, self.late, self.gm_only]}

    def check(self, **overrides):
        result = check_player_knowledge(self.original | overrides)
        self.assertEqual(result["writes"], 0)
        return result

    def test_player_and_witness_have_independent_access(self):
        blocked = self.check()
        self.assertEqual(blocked["status"], "revise_draft")
        self.assertNotIn("Merel", json.dumps(blocked))
        self.assertIsNone(blocked["player_safe_draft"])
        draft = f"Merel observed {self.fact}."
        result = self.check(actor="Merel", draft=draft)
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["player_safe_draft"], draft)
        self.assertEqual(result["coverage"][0]["sources"][0]["basis"], "firsthand")

    def test_late_report_remains_unusable_until_received_then_needs_attribution(self):
        draft = f"Merel told Iona that {self.report}."
        self.assertEqual(self.check(draft=draft)["status"], "revise_draft")
        received = self.check(at=7, draft=draft)
        self.assertEqual(received["status"], "supported")
        self.assertEqual(received["coverage"][0]["sources"][0]["basis"], "report")
        self.assertEqual(self.check(at=7, draft=f"Iona observed {self.fact}.")["status"], "revise_draft")
        self.assertEqual(self.check(at=7, draft=f"{self.report.capitalize()}.")["status"], "revise_draft")

    def test_every_sentence_must_be_supported_and_gm_only_is_never_echoed(self):
        good = f"Merel told Iona that {self.report}."
        secret = "Iona observed that the courier served the print guild."
        bad = self.check(at=7, draft=f"{good} {secret}")
        self.assertEqual([c["status"] for c in bad["coverage"]], ["supported", "unsupported"])
        self.assertEqual(bad["coverage"][1]["start"], len(good) + 1)
        self.assertIsNone(bad["player_safe_draft"])
        self.assertNotIn("the print guild", json.dumps(bad))
        self.assertNotIn("GM-only content", json.dumps(bad))
        self.assertEqual(self.check(at=7, draft=f"{good[:-1]} and stole the registry.")["status"], "revise_draft")

    def test_conflicting_reports_can_be_described_as_reports_but_not_promoted(self):
        other = self.late | {"id": "different-account", "informant": "Linn",
                             "fact": "there was no courier in the archive"}
        draft = f"Merel told Iona that {self.report}. Linn told Iona that {other['fact']}."
        result = self.check(at=7, draft=draft, evidence=[self.late, other])
        self.assertEqual(result["status"], "supported")
        self.assertTrue(all(c["disputed"] for c in result["coverage"]))
        disputed = self.check(at=7, evidence=[self.observation | {"actor": "Iona"}, other])
        self.assertEqual(disputed["coverage"][0]["status"], "conflict")

    def test_wrong_scope_evidence_and_conflicting_duplicate_id_fail_safely(self):
        draft = f"Merel told Iona that {self.report}."
        other = self.late | {"context": HARBOR}
        self.assertEqual(self.check(at=7, draft=draft, evidence=[other])["status"], "revise_draft")
        different = self.late | {"fact": "the archive was empty"}
        self.assertEqual(self.check(at=7, draft=draft, evidence=[self.late, different])["status"],
                         "invalid_request")


if __name__ == "__main__":
    unittest.main()
