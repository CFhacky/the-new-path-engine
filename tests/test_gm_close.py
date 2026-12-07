import concurrent.futures
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.gm_close import reconcile_session_close


class CloseTests(unittest.TestCase):
    def test_close_preview_extracts_milestones_and_does_not_assume_receipts(self):
        req = self.args(1)
        del req["claims"]
        result = reconcile_session_close(**(req | {"save": False}))
        self.assertTrue(result["findings"])
        self.assertEqual([item["status"] for item in result["record"]["entries"]], ["confirmed", "plan"])
        self.assertIn("[[CHAR:Example]]", result["record"]["entries"][0]["excerpt"])

    def test_explicit_universe_one_and_unplayed_headings_never_increment_close_count(self):
        for heading, expected in [("Universe 1 Session 9", "out_of_scope"), ("Session 9 Prep", "needs_review")]:
            result = reconcile_session_close("S009", heading, "fixture", master_markdown=f"# {heading}\nA plan.",
                                             played=True, reviewed=True, save=True)
            self.assertEqual(result["status"], expected)
        self.assertFalse((self.root / "closes.sqlite").exists())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.master = self.root / "Master.md"
        sections = []
        for i in range(1, 7):
            sections.extend([
                f"# [[SESSION:U2-{i:03}:1495-Hammer]]", f"**Day:** {i}, Hammer 1495 DR", "",
                "## Character development", f"- [[CHAR:Example]] earned {i} XP.", "",
                "## Future plans", f"- Survey site {i}.",
            ])
        self.master.write_text("\n".join(sections), encoding="utf-8")
        env = patch.dict(os.environ, {"GM_TOOLS_MASTER_LOG": str(self.master),
                                     "GM_TOOLS_CLOSE_JOURNAL": str(self.root / "closes.sqlite"),
                                     "GM_TOOLS_MILESTONE_DIR": str(self.root / "indexes")})
        env.start()
        self.addCleanup(env.stop)

    def args(self, n):
        return {"session": f"S{n:03}", "source": "Master.md", "heading": f"[[SESSION:U2-{n:03}:1495-Hammer]]",
                "claims": [{"excerpt": f"[[CHAR:Example]] earned {n} XP.", "area": "Character",
                            "status": "confirmed", "kind": "XP", "effect_id": f"award-{n}", "amount": n},
                           {"excerpt": f"Survey site {n}.", "area": "Infrastructure", "status": "plan"}],
                "changes": [{"session": f"S{n:03}", "receipt": {"status": "recorded", "event_id": f"E{n}",
                              "writes": [{"effect_id": f"award-{n}", "state": "applied"}]},
                             "effects": [{"effect_id": f"award-{n}", "before": 0, "after": n}]}],
                "played": True, "reviewed": True, "save": True}

    def test_concurrent_fifth_close_creates_one_recoverable_markdown_file(self):
        original = self.master.read_bytes()
        for i in range(1, 5):
            self.assertIsNone(reconcile_session_close(**self.args(i))["milestone_id"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: reconcile_session_close(**self.args(5)), range(4)))
        self.assertEqual(sum(r["status"] == "closed" for r in results), 1)
        self.assertEqual({r["milestone_id"] for r in results}, {"U2-window-1"})
        files = list((self.root / "indexes").glob("*.md"))
        self.assertEqual(len(files), 1)
        index = files[0].read_text(encoding="utf-8")
        self.assertEqual(index.count("### Future plans"), 5)
        self.assertIn("[[SESSION:U2-005:1495-Hammer]]", index)
        self.assertIn("**Day:** 5, Hammer 1495 DR", index)
        self.assertEqual(self.master.read_bytes(), original)
        files[0].unlink()
        self.assertEqual(reconcile_session_close(**self.args(5))["status"], "already_closed")
        self.assertEqual(files[0].read_text(encoding="utf-8"), index)
        self.assertEqual(reconcile_session_close(**self.args(6))["ordinal"], 6)

    def test_missing_knowledge_spend_duplicate_award_and_failed_dice_match(self):
        req = self.args(1)
        req["master_markdown"] = self.master.read_text(encoding="utf-8").replace(
            "## Future plans", "- She learned the name.\n- She spent three coins.\n## Future plans", 1)
        req["claims"].append(dict(req["claims"][0], roll_id="r", success=True))
        req["rolls"] = [{"id": "r", "receipt": {"status": "resolved", "result": {"success": False}}}]
        result = reconcile_session_close(**req)
        self.assertEqual(result["status"], "needs_review")
        for expected in ("KNOWLEDGE", "RESOURCE", "Duplicate", "Dice outcome differs"):
            self.assertTrue(any(expected in finding for finding in result["findings"]))

    def test_receipt_and_session_identity_and_plans(self):
        req = self.args(1)
        req["claims"][0]["amount"] = 99
        self.assertEqual(reconcile_session_close(**req)["status"], "needs_review")
        req = self.args(1)
        req["claims"][1]["status"] = "confirmed"
        self.assertEqual(reconcile_session_close(**req)["status"], "needs_review")
        self.assertEqual(reconcile_session_close(**self.args(1))["status"], "closed")
        req = self.args(1) | {"session": "different", "changes": [self.args(1)["changes"][0] | {"session": "different"}]}
        self.assertEqual(reconcile_session_close(**req)["status"], "conflict")
        req = self.args(2)
        req["claims"][0]["effect_id"] = "award-1"
        req["changes"][0]["receipt"]["writes"][0]["effect_id"] = "award-1"
        req["changes"][0]["effects"][0]["effect_id"] = "award-1"
        self.assertEqual(reconcile_session_close(**req)["status"], "conflict")
        self.assertEqual(reconcile_session_close(**(self.args(2) | {"played": False}))["status"], "needs_review")

    def test_index_toc_does_not_count_as_session_or_overwrite_edited_artifact(self):
        req = self.args(1)
        req["master_markdown"] = "# Index\n- [[SESSION:U2-001:1495-Hammer]]\n\n" + self.master.read_text(encoding="utf-8")
        result = reconcile_session_close(**(req | {"save": False}))
        self.assertEqual(result["status"], "preview")
        for n in range(1, 6):
            final = reconcile_session_close(**self.args(n))
        target = Path(final["milestone_file"])
        target.write_text("manual changes")
        self.assertEqual(reconcile_session_close(**self.args(5))["status"], "artifact_pending")
        self.assertEqual(target.read_text(), "manual changes")
