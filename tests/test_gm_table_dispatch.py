import unittest

from scripts.gm_table_dispatch import check_office_mandate, preview_delegated_order, trace_dispatch_delivery


CONTEXT = {"universe": "demo", "lane": "Barrier ferry", "id": "east-lock-noon"}
EARLIER = {**CONTEXT, "id": "east-lock-dawn"}


def scope(at=20):
    keys = {"dispatch", "ledger", "charter", "voting-book", "order", "grant"}
    return {"context": CONTEXT.copy(), "clock": "ferry-clock", "at": at, "sources": {
        key: {"kind": "fixture", "url": "fixture:" + key, "locator": key,
              "context": (EARLIER if key == "charter" else CONTEXT).copy()} for key in keys
    }}


def dispatch_event(kind, at, actor, **details):
    return {"id": kind + str(at), "kind": kind, "actor": actor, "at": at, "source": "ledger", **details}


def dispatch_request():
    return {**scope(), "dispatch": {
        "id": "pouch-39", "document_id": "order-14", "sender": "Emel", "recipient": "Rin",
        "destination": "ferry-desk", "sealed": True, "content": "Audit three numbered slips.",
        "source": "dispatch",
    }, "events": [
        dispatch_event("dispatched", 2, "Emel"),
        dispatch_event("custody", 3, "Emel", to="Courier"),
        dispatch_event("arrived", 10, "Courier", place="ferry-desk"),
        dispatch_event("custody", 12, "Courier", to="Rin", witnesses=["Porter"]),
        dispatch_event("opened", 13, "Rin", witnesses=["Porter"]),
        dispatch_event("read", 14, "Rin"),
        dispatch_event("acknowledged", 16, "Rin"),
    ]}


def office_event(kind, at, actor, name, **details):
    return {"id": name, "kind": kind, "actor": actor, "at": at, "source": "voting-book", **details}


def office_request():
    return {**scope(), "office": "ferry-surveyor", "actor": "Emel", "action": "audit", "target": "slip-book",
            "rule": {"source": "charter", "appointment_steps": [
                {"id": "recorded-vote", "actors": ["Ark", "Bela", "Cime"], "quorum": 2},
                {"id": "enter-office-register", "actors": ["Clerk"]},
            ], "powers": [
                {"action": "audit", "targets": ["slip-book"], "steps": [], "delegable": True},
                {"action": "charter-revision", "targets": ["ferry-law"], "steps": [
                    {"id": "second-reading", "actors": ["Clerk"]},
                ], "delegable": False},
            ]}, "events": [
                office_event("appointment_step", 4, "Emel", "v4", proceeding="vote-1", step="recorded-vote",
                             actors=["Ark", "Bela"], outcome="passed"),
                office_event("appointment_step", 5, "Emel", "re5", proceeding="vote-1", step="enter-office-register",
                             actors=["Clerk"], outcome="passed"),
            ]}


def delegation_request():
    office = office_request()
    return {**scope(), "order": {
        "id": "order-14", "issuer": "Emel", "subordinate": "Rin", "objective": "Audit three numbered slips.",
        "source": "order", "starts_at": 15, "deadline": 24, "constraints": ["Leave the fort books sealed."],
        "required": [{"id": "count", "action": "audit", "target": "slip-book", "instruction": "Check slips 30–32."}],
        "discretionary": [{"id": "amend", "action": "charter-revision", "target": "ferry-law",
                           "instruction": "Amend the local charter."}],
    }, "grant": {
        "id": "standing-grant", "issuer": "Emel", "subordinate": "Rin", "starts_at": 1, "ends_at": 26,
        "allowed": [{"action": "audit", "target": "slip-book"}],
        "reserved": [{"action": "charter-revision", "target": "ferry-law"}], "source": "grant",
    }, "mandate": {key: office[key] for key in ("office", "rule", "events")}}


class DispatchLedgerTests(unittest.TestCase):
    def test_arrival_custody_opening_read_and_acknowledgment_are_separate(self):
        request = dispatch_request()
        findings = [trace_dispatch_delivery(request | {"at": time}) for time in (10, 12, 13, 14, 16)]
        self.assertEqual([False, True, True, True, True], [row["delivered"] for row in findings])
        self.assertEqual([False, False, True, True, True], [row["opened"] for row in findings])
        self.assertEqual([False, False, False, True, True], ["Rin" in row["readers"] for row in findings])
        self.assertEqual([False, False, False, False, True], [row["acknowledged"] for row in findings])
        self.assertEqual(["Courier", "Rin", "Rin", "Rin", "Rin"], [row["custodian"] for row in findings])
        self.assertEqual({0}, {row["writes"] for row in findings})

    def test_viewer_preserves_knowledge_cutoff_and_provenance(self):
        request = dispatch_request()
        porter = trace_dispatch_delivery(request | {"viewer": "Porter"})["knowledge"]
        self.assertEqual(["custody", "opened"], [row["kind"] for row in porter["observations"]])
        self.assertNotIn("content", porter)
        self.assertNotIn("content", trace_dispatch_delivery(request | {"viewer": "Rin", "at": 13})["knowledge"])
        recipient = trace_dispatch_delivery(request | {"viewer": "Rin"})["knowledge"]
        self.assertEqual(request["dispatch"]["content"], recipient["content"])
        self.assertEqual(14, recipient["read_receipt"]["at"])
        self.assertEqual([], trace_dispatch_delivery(request | {"viewer": "Outsider"})["knowledge"]["observations"])

    def test_repeat_safe_and_wrong_order_or_scope_refused(self):
        request = dispatch_request()
        expected = trace_dispatch_delivery(request)
        self.assertEqual(expected, trace_dispatch_delivery(request | {"events": request["events"] + request["events"]}))
        request["events"][5]["actor"] = "Courier"
        self.assertEqual("invalid_request", trace_dispatch_delivery(request)["status"])
        request = dispatch_request()
        request["events"][4]["at"] = 12
        self.assertIn("explicit order", trace_dispatch_delivery(request)["error"])
        request["events"][4]["order"] = 1
        self.assertEqual("traced", trace_dispatch_delivery(request)["status"])
        request["sources"]["ledger"]["context"]["lane"] = "elsewhere"
        self.assertEqual("invalid_request", trace_dispatch_delivery(request)["status"])

    def test_intermediate_arrival_needs_actual_destination_or_receipt(self):
        request = dispatch_request()
        del request["dispatch"]["destination"]
        request["events"].pop()
        self.assertFalse(trace_dispatch_delivery(request)["delivered"])
        request["events"].append(dispatch_event("received", 18, "Rin"))
        self.assertTrue(trace_dispatch_delivery(request)["delivered"])


class OfficeMandateTests(unittest.TestCase):
    def test_vote_is_not_appointment_until_last_required_step(self):
        request = office_request()
        vote_only = check_office_mandate(request | {"at": 4})
        self.assertEqual("unverified", vote_only["status"])
        self.assertEqual(["enter-office-register"], vote_only["appointment_proceedings"]["vote-1"]["pending"])
        appointed = check_office_mandate(request)
        self.assertEqual("authorized", appointed["status"])
        self.assertEqual("Emel", appointed["holder"]["actor"])
        self.assertEqual("east-lock-dawn", appointed["source"]["context"]["id"])
        self.assertEqual("not_authorized", check_office_mandate(request | {"target": "fort-book"})["status"])
        self.assertEqual("not_authorized", check_office_mandate(request | {"actor": "Porter"})["status"])

    def test_unauthorized_vote_actor_quorum_and_outcome(self):
        request = office_request()
        request["events"][0]["actors"] = ["Ark"]
        self.assertIn("quorum", check_office_mandate(request)["error"])
        request["events"][0]["actors"] = ["Ark", "Porter"]
        self.assertIn("unauthorized actor", check_office_mandate(request)["error"])
        request["events"] = [request["events"][0] | {"actors": ["Ark"], "outcome": "failed"}]
        failed = check_office_mandate(request)
        self.assertEqual("v4", failed["appointment_proceedings"]["vote-1"]["failure"]["id"])
        self.assertIsNone(failed["holder"])

    def test_current_holder_and_action_specific_procedure(self):
        request = office_request() | {"action": "charter-revision", "target": "ferry-law", "proceeding": "action-4"}
        request["events"].append(office_event("action_step", 8, "Emel", "a8", action="charter-revision",
            target="ferry-law", proceeding="action-4", actors=["Clerk"], step="second-reading", outcome="passed"))
        pending = check_office_mandate(request | {"at": 7})
        self.assertEqual("procedure_pending", pending["status"])
        self.assertEqual(["second-reading"], pending["pending_steps"])
        authorized = check_office_mandate(request)
        self.assertEqual("authorized", authorized["status"])
        self.assertFalse(authorized["delegable"])
        self.assertEqual("procedure_pending", check_office_mandate(request | {"proceeding": "other"})["status"])
        request["events"].append(office_event("suspended", 16, "Emel", "s16"))
        self.assertEqual("not_authorized", check_office_mandate(request)["status"])

    def test_later_term_does_not_borrow_an_old_terms_completed_action(self):
        request = office_request() | {"action": "charter-revision", "target": "ferry-law", "proceeding": "action-4"}
        former, new = request["events"][:], []
        new.append(office_event("action_step", 8, "Emel", "a8", action="charter-revision", target="ferry-law",
                                proceeding="action-4", actors=["Clerk"], step="second-reading", outcome="passed"))
        new.append(office_event("vacated", 9, "Emel", "v9"))
        new.extend(dict(event, id="new-" + event["id"], at=event["at"] + 6, proceeding="vote-2") for event in former)
        request["events"].extend(new)
        self.assertEqual("authorized", check_office_mandate(request | {"at": 8})["status"])
        self.assertEqual("procedure_pending", check_office_mandate(request)["status"])


class DelegatedOrderTests(unittest.TestCase):
    def test_grant_creates_brief_but_does_not_consume_the_reserved_decision(self):
        request = delegation_request()
        result = preview_delegated_order(request)
        self.assertEqual("ready", result["status"], result)
        self.assertTrue(result["required"][0]["authorized"])
        self.assertFalse(result["discretionary"][0]["authorized"])
        self.assertEqual("decision reserved to the principal", result["discretionary"][0]["reason"])
        self.assertEqual([], result["brief"]["discretionary"])
        self.assertEqual("authorized", result["delegable_power_receipts"]["count"]["status"])
        self.assertTrue(result["preview"])
        self.assertEqual(0, result["writes"])
        self.assertEqual(result, preview_delegated_order(request))

    def test_required_escalation_and_expiration_have_own_boundaries(self):
        request = delegation_request()
        self.assertEqual("awaiting_start", preview_delegated_order(request | {"at": 14})["status"])
        self.assertEqual("expired", preview_delegated_order(request | {"at": 24})["status"])
        request["grant"]["ends_at"] = 22
        self.assertEqual("escalation_required", preview_delegated_order(request)["status"])
        self.assertIsNone(preview_delegated_order(request)["brief"])
        request = delegation_request()
        request["mandate"]["rule"]["powers"][0]["delegable"] = False
        self.assertEqual("escalation_required", preview_delegated_order(request)["status"])

    def test_matching_delivery_receipt_requires_actual_read(self):
        request = delegation_request()
        dispatch = dispatch_request()
        request["order"]["starts_at"] = 10
        request["order"]["dispatch_id"] = dispatch["dispatch"]["id"]
        request["delivery"] = {key: dispatch[key] for key in ("dispatch", "events")}
        self.assertEqual("awaiting_delivery", preview_delegated_order(request | {"at": 13})["status"])
        checked = preview_delegated_order(request | {"at": 14})
        self.assertEqual("ready", checked["status"])
        self.assertEqual("read", checked["delivery"])
        self.assertEqual(64, len(checked["delivery_receipt_sha256"]))
        request["delivery"]["dispatch"]["document_id"] = "unrelated-document"
        self.assertEqual("invalid_request", preview_delegated_order(request)["status"])
