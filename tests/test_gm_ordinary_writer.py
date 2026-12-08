"""Private ordinary record delivery. Synthetic only."""
import copy
import hashlib
import os
import unittest
from unittest.mock import patch

from scripts.gm_ordinary_writer import AWAITING, deliver, keep_gm_record, key, plan_gm_record
from scripts.gm_tools import ProviderError

PAGE = "https://app.notion.com/p/" + "b"*32
SRC = "https://app.notion.com/p/" + "a"*32
ERR = "https://app.notion.com/p/" + "c"*32
FORM = f"""## Scope and source
Record ID: PORT-8
Universe / lane / branch: Universe 2 / Arik / synthetic
As of: 10:20
Source: {SRC}, section counter
## Confirmed in play
- Iva counted six lengths of linen.
## Pending and proposed
- Proposed - Hold the rail for two tokens.
## Authority and corrections
Controlling record: PORT-8
Effect receipt: None
Supersedes: None
Superseded by: None"""
FILE = dict(action="file",record_id="PORT-8",operation_id="F01",note_markdown=FORM,checks={"expected_source":SRC})
REC = dict(action="recover",record_id="PORT-8")
def correction(rev):
    reason = "The counterfoil corrects the checkpoint; no further time passed."
    return dict(action="amend",record_id="PORT-8",operation_id="E01",expected_revision=rev,
                note_markdown=FORM.replace("10:20","10:32")+f"\n\nCorrection: {reason} Source: {ERR}, section 1.",
                correction=reason,correction_source=ERR)

class Page:
    def __init__(self, initial="Unrelated scene framing.\n\nGM record slot PORT-8\n\nOutside note."):
        self.md, self.edits, self.reads = initial, [], 0
        self.hook = None
        self.lost = False
        self.short = False
    def read(self, k):
        self.reads += 1
        return dict(id=k,markdown=self.md,truncated=self.short,unknown_block_ids=[])
    def apply(self, k, edit):
        if self.hook:
            self.hook()
        if self.md.count(edit["old_str"]) != 1:
            raise ProviderError("Old content changed")
        self.md = self.md.replace(edit['old_str'],edit['new_str'])
        self.edits.append(copy.deepcopy(edit))
        if self.lost:
            raise TimeoutError("reply lost")
    def run(self, request, apply=True):
        return deliver(PAGE,request,adapter=self,allowed_pages=[PAGE],apply=apply)

class OrdinaryWriter(unittest.TestCase):
    def test_create_amend_replay_earlier_and_current(self):
        a=Page()
        self.assertEqual(a.run(FILE,False)["status"],"edit_ready")
        self.assertFalse(a.edits)
        first=a.run(FILE)
        amend=correction(first["revision"])
        self.assertEqual(a.run(amend)["write_attempts"],1)
        for req in (FILE,amend,FILE):
            r=a.run(req)
            self.assertEqual((r["status"],r["write_attempts"],r["gameplay_effects"]),("already_recorded",0,0))
            self.assertEqual(r["filing_ids"],["F01","E01"])
        result=a.run(REC)
        self.assertIn('As of: 10:32',result["note_markdown"])
        self.assertIn('Prior wording E01 | As of: 10:20',a.md)
        self.assertTrue(a.md.startswith("Unrelated scene framing."))
        self.assertTrue(a.md.endswith("Outside note."))
        self.assertEqual(len(a.edits),2)

    def test_changed_id_input_or_prior_clock_is_conflict(self):
        a=Page()
        first=a.run(FILE)
        self.assertEqual(a.run(dict(FILE,note_markdown=FORM.replace("six","eight")))["status"],"conflict")
        amend=correction(first["revision"])
        a.run(amend)
        self.assertEqual(a.run(dict(amend,operation_id="E02"))["status"],"conflict")
        self.assertEqual(len(a.edits),2)

    def test_competitor_changes_while_edit_in_flight(self):
        a=Page()
        first=a.run(FILE)
        req=correction(first["revision"])
        def concurrent():
            a.hook=None
            other=dict(req,operation_id="OTHER",note_markdown=req["note_markdown"].replace("10:32","10:35"))
            self.assertEqual(a.run(other)["status"],"already_recorded")
        a.hook=concurrent
        self.assertEqual(a.run(req)["status"],"needs_reconciliation")
        self.assertEqual(a.run(req)["status"],"conflict")
        self.assertIn("As of: 10:35",a.run(REC)["note_markdown"])
        self.assertEqual(len(a.edits),2)

    def test_verified_lost_ack_and_unsaved_ack(self):
        a=Page(); a.lost=True
        self.assertEqual((a.run(FILE)["status"],a.run(FILE)["write_attempts"]),("already_recorded",0))
        b=Page(); b.apply=lambda k,e: None
        self.assertEqual(b.run(FILE)["status"],"needs_reconciliation")

    def test_reject_scope_truncation_and_credentials_fail_closed(self):
        a=Page()
        self.assertEqual(deliver(PAGE,FILE,adapter=a,allowed_pages=[SRC],apply=True)["status"],"outside_scope")
        self.assertEqual(a.reads,0)
        a.short=True
        self.assertEqual(a.run(FILE)["status"],"conflict")
        self.assertFalse(a.edits)
        with patch.dict(os.environ, {"GM_TOOLS_RECORD_PAGES":"[]"}):
            self.assertEqual(keep_gm_record(PAGE,FILE,True)["status"],"outside_scope")

    def test_preserve_evidence_scope_and_plan_boundaries(self):
        a=Page()
        first=a.run(FILE)
        req=correction(first["revision"])
        for bad in [dict(req,correction=""),dict(req,correction_source=SRC+"bad"),dict(req,correction_source=SRC),
                    dict(req,note_markdown=req["note_markdown"].replace(" / Arik / "," / someone else / ")),
                    dict(req,note_markdown=req["note_markdown"].replace(SRC,ERR)),
                    dict(req,note_markdown=req["note_markdown"]+"\nGM record end PORT-8")]:
            self.assertNotEqual(a.run(bad)["status"],"already_recorded")
        self.assertEqual(len(a.edits),1)

    def test_independent_changed_text_blocks_stale_delivery_but_outside_text_survives(self):
        a=Page()
        a.run(FILE)
        a.md=a.md.replace("Outside note.","Fresh unrelated framing.")
        self.assertEqual(a.run(FILE)["status"],"already_recorded")
        a.md=a.md.replace("six lengths","seven lengths")
        self.assertEqual(a.run(FILE)["status"],"conflict")
        self.assertEqual(len(a.edits),1)

    def test_private_connector_roundtrip_and_wrong_page(self):
        a=Page()
        def connector(url):
            return dict(id=key(url),text=f'<page url="{url}"><content>\n{a.md}\n</content></page>',
                        metadata={"type":"page"})
        self.assertEqual(plan_gm_record(PAGE,connector(SRC),FILE)["status"],"conflict")
        initial=plan_gm_record(PAGE,connector(PAGE),FILE)
        a.apply(key(PAGE),initial["content_update"])
        self.assertEqual(plan_gm_record(PAGE,connector(PAGE),FILE)["status"],"already_recorded")
        bad=connector(PAGE); bad['metadata']['unknown_block_ids']=['X']
        self.assertEqual(plan_gm_record(PAGE,bad,FILE)["status"],"conflict")

    def test_no_invented_event_id_on_fresh_page(self):
        a=Page(AWAITING)
        q=dict(FILE,record_id=PAGE,note_markdown=FORM.replace("Record ID: PORT-8","Record ID: "+PAGE))
        self.assertEqual(a.run(q)["status"],"already_recorded")
        self.assertEqual(a.run(q)["write_attempts"],0)
        self.assertIn("GM record start "+"b"*32,a.md)
        self.assertFalse(Page("Existing prose. "+AWAITING).run(FILE).get("content_update"))

    def test_copied_notion_urls_rich_link_and_soft_breaks(self):
        a=Page()
        copied=PAGE+"?pvs=204"
        label="[Incoming note]("+SRC+"?pvs=204)"
        for soft in ("<br>","<br/>","<br />"):
            a=Page()
            req=dict(FILE,note_markdown=FORM.replace(SRC,label).replace("Record ID: PORT-8\nUniverse", "Record ID: PORT-8"+soft+"Universe"))
            before=a.read(key(PAGE))
            f=plan_gm_record(copied,before,req)
            self.assertEqual(f['status'],'edit_ready',f)
            a.apply(key(PAGE),f['content_update'])
            a.md=a.md.replace(label,f'<mention url="{SRC}">Actual Notion title</mention>').replace(soft,'<br />')
            self.assertEqual(a.run(req)['status'],'already_recorded')
            a.md=a.md.replace(SRC,ERR)
            self.assertEqual(a.run(req)['status'],'conflict')
        for url in (PAGE+"#block",PAGE+"?view=other",PAGE.replace("app.notion.com","notion.com.invalid")):
            self.assertRaises(ValueError,key,url)

    def test_adopt_existing_ordinary_note_preserves_wording_and_handles_retry(self):
        a=Page(FORM)
        current=a.run(REC)
        self.assertEqual(current["status"],"unmanaged_ordinary")
        req=dict(action="adopt",record_id="PORT-8",operation_id="ADOPT01",expected_revision=current["revision"])
        self.assertEqual(a.run(dict(req,expected_revision="wrong"))["status"],"conflict")
        self.assertEqual(a.run(FILE)["status"],"conflict")
        self.assertEqual(a.run(req)["write_attempts"],1)
        self.assertIn(FORM,a.md)
        self.assertEqual(a.run(req)["write_attempts"],0)
        self.assertEqual(a.run(correction(current["revision"]))["status"],"already_recorded")
        for md in ("# Session 12\n"+FORM,FORM+"\n"+FORM,FORM+"\n## Other"):
            self.assertEqual(Page(md).run(req)["status"],"conflict")

if __name__=="__main__":
    unittest.main()
