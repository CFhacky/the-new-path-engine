import copy
import unittest
from unittest.mock import Mock, patch

from scripts.gm_close import reconcile_session_close
from scripts.gm_close_delivery import deliver_close, NotionMarkdown, page_key
from scripts.gm_tools import ProviderError


URL = "https://app.notion.com/p/f102780c2b304e64a16a76f2065230ef"
OTHER = "https://app.notion.com/p/7820ef0828ce4d328a8b626734f0971f"
def req(n):
    h = f"Session {n} - Clerk {n}"
    return dict(session=f"clerk-{n}", heading=h, source="Synthetic master", played=True, reviewed=True,
                master_markdown=f"# {h}\nDay: {n}\n## Character development\n- [[CHAR:Sam]] inspected parcel {n}.\n"
                                f"## Future plans\n- Another delivery of parcel {n} is planned.",
                register_url=URL)


class Adapter:
    def __init__(self, behaviour="normal"):
        self.md, self.reads, self.edits = "U2 CLOSE CURSOR 000000", 0, []
        self.behaviour = behaviour
    def read(self, key):
        self.reads += 1
        if self.behaviour == "readback_failure" and self.reads == 2:
            raise ProviderError("temporary read failure")
        return dict(id=page_key(OTHER) if self.behaviour == "wrong_page" else key, markdown=self.md,
                    truncated=self.behaviour == "short", unknown_block_ids=[])
    def apply(self, key, edit):
        assert key == page_key(URL)
        self.edits.append(copy.deepcopy(edit))
        if self.behaviour != "no_save":
            self.md = self.md.replace(edit["old_str"], edit["new_str"])
        if self.behaviour == "bad_receipt":
            import re
            self.md = re.sub(r"(?m)^(U2R [0-9]{6} [0-9]{4}) .+$", r"\1 aGVsbG8=", self.md)
        if self.behaviour == "lost_ack":
            raise TimeoutError("lost acknowledgement")


class CloseDeliveryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"GM_TOOLS_SHARED_CLOSE_URL": URL})
        env.start()
        self.addCleanup(env.stop)
    def run_close(self, a, n, write=True):
        return deliver_close(req(n), register_url=URL, adapter=a, apply=write)
    def test_fifth_and_same_id_deliver_exact_native_object(self):
        a = Adapter()
        for n in range(1,6):
            native = reconcile_session_close(**dict(req(n),save=True,shared_register=a.md))
            r = self.run_close(a,n)
            self.assertEqual((r["status"], r["ordinal"], r["write_attempts"]), ("already_closed",n,1))
            self.assertEqual(a.edits[-1],native["content_update"])
        self.assertTrue(r["readable_milestone_verified"])
        self.assertIn("Verified U2-window-1 at close 5",r["delivery_note"])
        self.assertEqual((r["milestone_id"],len(a.edits)), ("U2-window-1",5))
        for write in (True, False):
            retry=self.run_close(a,5,write)
            self.assertEqual(retry["write_attempts"],0)
            self.assertEqual(retry["milestone_sha256"],r["milestone_sha256"])
        self.assertEqual(len(a.edits),5)
    def test_lost_ack_readback_success(self):
        a=Adapter("lost_ack")
        r=self.run_close(a,1)
        self.assertEqual((r["status"],r["write_attempts"],r["replay_writes"]),("already_closed",1,0))
        self.assertIn("acknowledgement",r)
        self.assertEqual(self.run_close(a,1)["write_attempts"],0)
        self.assertEqual(len(a.edits),1)
    def test_readback_unavailable_then_same_id_recovers(self):
        a=Adapter("readback_failure")
        self.assertEqual(self.run_close(a,1)["status"],"needs_reconciliation")
        self.assertEqual(self.run_close(a,1)["status"],"already_closed")
        self.assertEqual(len(a.edits),1)
    def test_wrong_targets_or_partial_results_cannot_write(self):
        a=Adapter()
        self.assertEqual(deliver_close(dict(req(1),register_url=OTHER),register_url=URL,adapter=a,apply=True)["status"],
                         "needs_reconciliation")
        self.assertEqual((a.reads, a.edits), (0, []))
        for bad in ("wrong_page","short"):
            a=Adapter(bad)
            self.assertEqual(self.run_close(a,1)["status"],"needs_reconciliation")
            self.assertEqual(len(a.edits),0)
    def test_shared_close_requires_the_matching_session_and_played_scope(self):
        cases = [
            ("Arik Session S076 — Recovered close", "", "S081", "S076"),
            ("Session 76", "Tags: [[SESSION:U2-076:1495-Hammer]]", "S081", "S076"),
            ("S076 — Synthetic rehearsal", "", "S076", "rehearsal material"),
            ("S076 — Recovered close", "**Mode:** synthetic", "S076", "synthetic scope"),
            ("S076 — Recovered close", "Universe / lane / branch: Universe 2 / Quay / `synthetic`", "S076", "synthetic scope"),
            ("S076 — Recovered close", "Universe / lane / branch: Universe 1 / Quay / live", "S076", "Universe 1 scope"),
            ("S076 — Recovered close", "Tags: [[SESSION:U1-076:1495]]", "S076", "Universe 1 session tag"),
        ]
        for heading, preamble, session, reason in cases:
            with self.subTest(heading=heading, preamble=preamble):
                close = req(1) | {"session": session, "heading": heading, "master_markdown":
                    f"# {heading}\n{preamble}\n## Character development\n- The clerk inspected the parcel."}
                adapter = Adapter()
                result = deliver_close(close, register_url=URL, adapter=adapter, apply=True)
                self.assertEqual((result["status"], result["write_attempts"], adapter.edits), ("needs_review", 0, []))
                self.assertIn(reason, result["engine"]["findings"][0])

    def test_matching_session_accepts_an_earlier_session_reference_in_prose(self):
        heading = "S076 — Recovered close"
        close = req(1) | {"session": "S076", "heading": heading, "master_markdown":
            f"# {heading}\nTags: [[SESSION:U2-076:1495-Hammer]]\n## Character development\n"
            "- The clerk inspected the parcel referenced in [[SESSION:U2-075:1495-Hammer]]."}
        adapter = Adapter()
        result = deliver_close(close, register_url=URL, adapter=adapter, apply=True)
        self.assertEqual((result["status"], result["session"], result["write_attempts"]), ("already_closed", "S076", 1))

    def test_invalid_or_unsaved_post_returns_no_false_success(self):
        for bad in ("bad_receipt","no_save"):
            a=Adapter(bad)
            self.assertEqual(self.run_close(a,1)["status"],"needs_reconciliation")
            self.assertEqual(len(a.edits),1)
    def test_conflicting_original_and_changed_visible_milestone_fail_closed(self):
        a=Adapter()
        for n in range(1,6):self.run_close(a,n)
        altered=dict(req(5),master_markdown=req(5)["master_markdown"].replace("inspected","opened"))
        self.assertEqual(deliver_close(altered,register_url=URL,adapter=a,apply=True)["status"],"conflict")
        a.md=a.md.replace("inspected parcel 1.","opened parcel 1.")
        self.assertEqual(self.run_close(a,5)["status"],"needs_reconciliation")
        self.assertEqual(len(a.edits),5)
    def test_read_only_does_not_apply_outstanding_close(self):
        a=Adapter()
        self.assertEqual(self.run_close(a,1,False)["status"],"not_closed")
        self.assertEqual((a.reads,len(a.edits)),(1,0))
    def test_rest_transport_preserves_exact_content_update(self):
        edit=dict(old_str="cursor",new_str="paragraph\n\nU2R 000001 0000 aa/+=\n[[CHAR:Sam]]")
        send=Mock()
        adapter=NotionMarkdown(token="test-token",send=send)
        key=page_key(URL)
        adapter.read(key)
        adapter.apply(key,edit)
        get,update=send.call_args_list
        self.assertEqual(get.kwargs["method"],"GET")
        self.assertEqual(update.kwargs["method"],"PATCH")
        self.assertEqual(update.args[0],f"https://api.notion.com/v1/pages/{key}/markdown")
        self.assertIs(update.args[2]["update_content"]["content_updates"][0],edit)
        self.assertFalse(update.args[2]["allow_async"])
