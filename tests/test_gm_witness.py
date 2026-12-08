"""Exercise the released Rust binary via the ordinary scene journal and adapter."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import gm_scene as gm


@unittest.skipUnless(os.environ.get("GM_SCENE_BIN") or shutil.which("cargo"), "Rust binary required")
class WitnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("GM_SCENE_BIN"):
            subprocess.run(["cargo","build","--locked","--release","--manifest-path",
                            str(gm.ROOT/"native/Cargo.toml"),"--bin","gm-scene"],check=True)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher=patch.dict(os.environ, {"GM_SCENE_JOURNAL":str(Path(tmp.name)/"test.sqlite3")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.load_fixture("return")

    def load_fixture(self,name):
        self.case=json.loads((gm.ROOT/f"examples/gm_tools/witness_{name}.json").read_text(encoding="utf-8"))
        for r in self.case["records"]:
            self.save(r)

    def save(self,r):
        args=dict(lane=self.case["lane"],subject=self.case["subject"],at=r["at"],event_id=r["event_id"],
                  event={"kind":"witness_evidence","source":r["source"],"evidence":r["evidence"]})
        p=gm.remember_scene(**args)
        if p["status"]=="already_recorded":return p
        return gm.remember_scene(**args,confirm=p["confirmation"])

    def view(self,**kw):
        args={k:self.case[k] for k in ("lane","subject","at","topics","draft")}
        return gm.prepare_witness_statement(**dict(args,**kw))

    def test_carryover_and_unfounded_accusation_do_not_pass(self):
        r=self.view()
        self.assertEqual(r["status"],"revise_draft")
        self.assertEqual(r["unverified_wording"],
                         ["I counted eight sealed sacks off the cart on its return.","The porter stole the sack."])
        self.assertIn("I counted eight sacks off the cart on its return.",r["source_backed_wording"])
        self.assertEqual([c["sources"][0]["event_id"] for c in r["clauses"]],
                         ["morning-count","return-count","shortage-claim"])

    def test_prepared_wording_is_reusable_and_never_issues_a_document(self):
        r=self.view(draft="")
        self.assertEqual(r["status"],"wording_prepared")
        self.assertEqual(self.view(draft=r["source_backed_wording"])["status"],"draft_supported")
        for k in ("committed","signature_recorded","handover_recorded"):self.assertIs(r[k],False)
        self.assertEqual(len(gm.rows(self.case["lane"],self.case["subject"],30)),3)

    def test_can_substate_a_count_without_making_up_a_new_adjective(self):
        self.assertEqual(self.view(draft="I counted nine sacks onto the cart that morning.")["status"],"draft_supported")
        self.assertEqual(self.view(draft="I counted nine dry sacks onto the cart that morning.")["status"],"revise_draft")

    def test_report_is_not_firsthand_or_a_verbatim_quote(self):
        r=self.view(topics=["claim"],draft="I observed the porter was the last person at the cart.")
        self.assertEqual(r["status"],"revise_draft")
        self.assertEqual(r["clauses"][0]["sources"][0]["basis"],"attributed_report")
        self.assertEqual(self.view(topics=["claim"],draft='"The porter was the last person at the cart."')["status"],"revise_draft")

    def test_same_topic_conflict_withholds_only_disputed_wording(self):
        original=self.case["records"][1]
        e=original["evidence"]
        self.save(dict(original,at=29,event_id="different-count",source="fixture:second-account",
                       evidence=dict(e,fact=dict(e["fact"],quantity=7))))
        r=self.view(draft="")
        self.assertEqual(r["status"],"evidence_incomplete")
        self.assertEqual([c["topic"] for c in r["conflicting_topics"]],["return"])
        self.assertNotIn("off the cart",r["source_backed_wording"])
        self.assertIn("nine sealed sacks",r["source_backed_wording"])

    def test_scope_and_time_prevent_disclosure(self):
        self.assertEqual(self.view(at=12,draft="")["missing_topics"],["return","claim"])
        for overrides in ({"subject":"Porter"},{"lane":"another universe"}):
            self.assertEqual(self.view(**overrides,draft="")["source_backed_wording"],"")
        self.assertNotIn("porter",self.view(topics=["load"],draft="")["source_backed_wording"])

    def test_topic_discovery_as_of_cutoff(self):
        self.assertEqual(self.view(at=12,topics=None,draft="")["topic_ids"],["load"])
        self.assertEqual(self.view(at=1,topics=None,draft="")["topic_ids"],[])
        with self.assertRaises(ValueError):self.view(topics=None)

    def test_refuses_other_observer_future_occurrence_and_extra_fields(self):
        r=self.case["records"][1]
        for change in ({"observer":"Porter"},{"occurred_at":50},{"signed":True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.save(dict(r,at=29,event_id="invalid",evidence=dict(r["evidence"],**change)))

    def test_replay_does_not_create_independent_corroboration(self):
        self.assertEqual(self.save(self.case["records"][0])["status"],"already_recorded")
        self.assertEqual(len(self.view()["clauses"][0]["sources"]),1)

    def test_unrelated_scene_preserves_hearing_report_and_inference(self):
        self.load_fixture("bell")
        r=self.view()
        self.assertEqual(r["unverified_wording"],["I observed smoke above the mill.","The mill was on fire."])
        self.assertIn("According to the roofer, smoke was visible above the mill.",r["source_backed_wording"])

    def test_withheld_then_new_firsthand_evidence_becomes_usable(self):
        r=self.case["records"][1]
        e=r["evidence"]
        self.save(dict(r,at=35,event_id="seal-inspection",source="fixture:later-inspection",
                       evidence=dict(e,occurred_at=33,topic="inspection",fact={"basis":"observation","observed":"seals on the eight sacks at the later inspection"})))
        self.assertEqual(self.view(at=34,topics=["inspection"],draft="")["status"],"evidence_incomplete")
        self.assertEqual(self.view(at=35,topics=["inspection"],draft="I observed seals on the eight sacks at the later inspection.")["status"],"draft_supported")
        self.assertEqual(self.view(at=35,draft="I counted eight sealed sacks off the cart on its return.")["status"],"revise_draft")

    def document(self,eid,at,**change):
        args=dict(lane=self.case["lane"],subject=self.case["subject"],at=at,event_id=eid,
                  event={"kind":"witness_document","source":"fixture:played-"+eid,
                         "document":{"id":"tally","signer":self.case["subject"],"change":change}})
        preview=gm.remember_scene(**args)
        return gm.remember_scene(**args,confirm=preview["confirmation"])

    def test_preserve_wrong_signed_original_until_an_actual_correction(self):
        bad=self.case["draft"]
        self.document("ink1",30,step="sign",wording=bad)
        r=self.view(draft="",document_id="tally")
        self.assertEqual(r["existing_document"]["wording"],bad)
        self.assertEqual(r["status"],"revise_draft")
        fixed=r["source_backed_wording"]
        p=self.view(draft=fixed,document_id="tally")
        self.assertEqual(p["status"],"amendment_required")
        self.assertEqual(p["existing_document"]["wording"],bad)
        self.document("ink2",31,step="amend",previous_event_id="ink1",wording=fixed)
        self.assertEqual(self.view(at=30,draft="",document_id="tally")["existing_document"]["wording"],bad)
        self.assertEqual(self.view(at=31,draft="",document_id="tally")["status"],"draft_supported")

    def test_no_amendment_in_another_persons_pocket(self):
        self.document("signed",30,step="sign",wording=self.case["draft"])
        self.document("passed",31,step="deliver",previous_event_id="signed",recipient="Traveler")
        r=self.view(at=31,draft="",document_id="tally")
        self.assertEqual(r["existing_document"]["holder"],"Traveler")
        for change in ({"step":"amend","wording":"Other."},{"step":"deliver","recipient":"Third party"},
                       {"step":"return","from":"Wrong person"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.document("invalid",32,previous_event_id="passed",**change)
        self.document("returned",32,step="return",previous_event_id="passed",**{"from":"Traveler"})
        with self.assertRaises(ValueError):
            self.document("stale",33,step="amend",previous_event_id="signed",wording="Other.")
        fixed=r["source_backed_wording"]
        self.document("revised",33,step="amend",previous_event_id="returned",wording=fixed)
        self.document("passed-again",34,step="deliver",previous_event_id="revised",recipient="Traveler")
        self.assertEqual(self.view(at=34,draft="",document_id="tally")["existing_document"]["holder"],"Traveler")

    def test_missing_signed_artifact_is_not_synthesized_or_shared(self):
        self.assertEqual(self.view(draft="",document_id="tally")["status"],"needs_evidence")
        self.document("ink",30,step="sign",wording="The ink is dry.")
        self.assertEqual(self.view(draft="",topics=None)["document_ids"],["tally"])
        self.assertEqual(self.view(at=29,draft="",topics=None)["document_ids"],[])
        self.assertEqual(self.view(subject="Another person",draft="",document_id="tally")["status"],"needs_evidence")
        with self.assertRaises(ValueError):
            self.document("duplicate-signature",31,step="sign",wording="Other.")
