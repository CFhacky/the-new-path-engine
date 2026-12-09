import copy
import json
import unittest

from scripts.gm_campaign_inspections import INSPECTIONS
from scripts.gm_inspection_provenance import EVIDENCE_FORMAT, LEGACY_TYPED_MODULES, attest_legacy_inspection
from scripts.gm_table_evidence import evidence_digest
from test_gm_inspection_historical import packet, record
from test_gm_inspection_interrupts import reaction_packet


class HostedLegacyProvenanceTests(unittest.TestCase):
    def test_exact_case_evidence_and_provenance_links(self):
        name = "inspect_reaction_windows"
        request = reaction_packet()
        header = {"format": EVIDENCE_FORMAT, "inspection": name, "context": request["context"]}
        packet_proof = json.dumps(header | {"request": request})
        digest_proof = json.dumps(header | {"input_sha256": evidence_digest(request)})
        self.assertEqual(attest_legacy_inspection(name, request, {"checkpoint": packet_proof}), [])
        self.assertEqual(attest_legacy_inspection(name, request, {"checkpoint": digest_proof}), [])
        self.assertEqual(attest_legacy_inspection(name, request, {"checkpoint": f"```json\n{packet_proof}\n```"}), [])
        for bindings in ({"checkpoint": "- No debrief has occurred."},
                         {"checkpoint": json.dumps(request)},
                         {"rules": packet_proof}):
            with self.subTest(bindings=bindings):
                self.assertEqual(attest_legacy_inspection(name, request, bindings)[0]["source_id"], "checkpoint")

        changed = copy.deepcopy(request)
        changed["coverage"]["complete"] = 1
        self.assertTrue(attest_legacy_inspection(name, changed, {"checkpoint": packet_proof}))
        changed = copy.deepcopy(request)
        changed["event"]["actor"] = "Unknown actor"
        self.assertTrue(attest_legacy_inspection(name, changed, {"checkpoint": digest_proof}))
        self.assertTrue(attest_legacy_inspection(name, request, {"checkpoint":
                        json.dumps(header | {"context": request["context"] | {"id": "other"}, "request": request})}))

    def test_historical_record_uses_its_existing_exact_readback_digest(self):
        facts = record("ratified", {"sheet": {"bab": 15}})
        request = packet([facts])
        name = "inspect_historical_state"
        source = facts["source"]
        self.assertEqual(attest_legacy_inspection(name, request, {source: json.dumps(facts)}), [])
        stale = copy.deepcopy(facts)
        stale["fields"]["sheet"]["bab"] = 16
        self.assertTrue(attest_legacy_inspection(name, request, {source: json.dumps(stale)}))

    def test_legacy_modules_leave_automatic_resume_and_reviewed_close_unchanged(self):
        guarded = {name for name, spec in INSPECTIONS.items() if spec.module in LEGACY_TYPED_MODULES}
        self.assertEqual(len(guarded), 11)
        self.assertIn("inspect_historical_state", guarded)
        self.assertNotIn("inspect_partial_close", guarded)
        self.assertNotIn("inspect_multi_lane_resume", guarded)
