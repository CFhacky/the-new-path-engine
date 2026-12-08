import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import gm_impact, gm_planning as gm
from scripts.gm_notion import page_text


class PlanningTests(unittest.TestCase):
    def test_live_notion_model_is_selected_and_ambiguous_blocks_are_rejected(self):
        import json

        example = json.loads(gm.EXAMPLE.read_text(encoding="utf-8"))
        example["scope"] = "Model from test page"
        block = {"text": json.dumps(example)}
        url = "https://app.notion.com/p/378e821484b08108aad7c0f0d8984b1b"
        with patch.dict(os.environ, {"GM_TOOLS_PLANNING_MODEL": url}), patch(
            "scripts.gm_notion.page_text", autospec=page_text
        ) as read:
            read.return_value = ({}, {}, [block], True)
            self.assertEqual(gm.check_adventure_branch()["scope"], example["scope"])
            read.return_value = ({}, {}, [block, block], True)
            with self.assertRaisesRegex(ValueError, "exactly one"):
                gm.check_adventure_branch()

    def test_candlekeep_departure(self):
        result = gm.check_adventure_branch({"vault_access": True})
        scenes = result["scenes"]
        self.assertEqual(scenes["vault"]["status"], "available")
        self.assertEqual(scenes["pursuit"]["failed"], ["ketil_present"])
        self.assertTrue(scenes["pursuit"]["gm_decision"])
        self.assertEqual(scenes["paired"]["unverified"], ["arcane_installed_in_tenday"])
        self.assertIn("Lirien", scenes["watch"]["actors"])
        self.assertIn("vault_access", result["fact_sources"])

    def test_authored_fallback_and_cycles(self):
        model = gm.material(None)
        model["scenes"]["pursuit"]["alternatives"] = ["watch"]
        result = gm.check_adventure_branch({"advance_brief": True, "contact_occurs": True}, model=model)
        self.assertEqual(result["scenes"]["pursuit"]["alternatives"], {"watch": "available"})
        model["scenes"]["vault"]["after"] = ["paired"]
        with self.assertRaisesRegex(ValueError, "circular"):
            gm.check_adventure_branch(model=model)

    def test_attendance_custody_and_travel(self):
        clock = "Hammer 1499 operation day"
        attendance = gm.check_continuity("Lirien", "Restricted Vault", 2, 3, clock, "proposed pursuit")
        self.assertEqual(attendance["status"], "conflict")
        self.assertEqual(attendance["conflicts"][0]["record"]["lane"], "Candlekeep")
        self.assertEqual(gm.check_continuity("Atiesh", "Candlekeep", 2, 3, clock, "pursuit", "Ketil")["status"], "conflict")
        self.assertEqual(gm.check_continuity("Lirien", "periphery", 1, 2, "Hell Day", "Hell")["status"], "unverified")
        model = gm.material(None)
        model["continuity"][0]["assignment"] = "Watch the gate"
        overlap = gm.check_continuity("Lirien", "periphery", 2, 3, clock, "pursuit",
                                      model=model, assignment="Join the search party")
        self.assertEqual(overlap["conflicts"][0]["reason"], "Overlapping exclusive assignments")
        model["routes"] = [{"from": "periphery", "to": "elsewhere", "minimum": 3, "clock": clock,
                            "status": "confirmed", "source": "periphery"}]
        self.assertEqual(gm.check_continuity("Lirien", "elsewhere", 12, 13, clock, "other", model=model)
                         ["conflicts"][0]["reason"], "Insufficient travel time")

    def test_commission_and_custody_dispute(self):
        model = gm.material(None)
        model["continuity"] += [
            dict(model["continuity"][-1], holder="Other"),
            dict(model["continuity"][-1], kind="commission", start=5, entity="Facility"),
        ]
        clock = "Hammer 1499 operation day"
        self.assertEqual(gm.check_continuity("Atiesh", "Candlekeep", 2, 3, clock, "test", "Sigrún", model)
                         ["status"], "unverified")
        self.assertEqual(gm.check_continuity("Facility", "Candlekeep", 4, 5, clock, "test", model=model)
                         ["status"], "conflict")

    def test_npc_picks_only_available_action_and_cites_it(self):
        base = gm.npc_decision_brief("Lirien")
        self.assertIn("gate traffic", base["recommended"]["move"])
        briefed = gm.npc_decision_brief("Lirien", {"advance_brief": True, "contact_occurs": True})
        self.assertIn("Pattern-match", briefed["recommended"]["move"])
        self.assertTrue(all(briefed["recommended"][key] for key in ("cost", "abandon_if", "source")))
        self.assertEqual(gm.npc_decision_brief("unknown")["status"], "no_profile")

    def test_paths_retain_delay_distortion_and_missing_evidence(self):
        clock = "Hammer 1499 operation day"
        model = gm.material(None)
        edge = model["channels"][0]
        edge["minimum_delay"] = 2
        model["channels"] += [
            dict(edge, **{"from": edge["to"], "to": "second", "minimum_delay": 3, "distortion": "abridged"}),
            dict(edge, **{"from": "second", "to": edge["from"]}),
        ]
        args = ("Atiesh sighting", [edge["from"]], 1, clock)
        self.assertEqual(gm.trace_information(*args, model=model)["waiting"][0]["unverified"], ["trajectory_update"])
        trace = gm.trace_information(*args, {"trajectory_update": True}, model=model)
        self.assertEqual([r["earliest_possible"] for r in trace["possible_reports"]], [3, 6])
        self.assertEqual(len(trace["possible_reports"][-1]["distortions"]), 2)
        horizon = gm.trace_information(*args, {"trajectory_update": True}, 5, model)
        self.assertEqual(horizon["waiting"][-1]["reason"], "After horizon")

    def test_ruling_scan_follows_transitive_links_and_preserves_documents(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"GM_TOOLS_REVIEW_ROOTS": tmp}):
            root = Path(tmp)
            before = {"Old.md": "A limb critical removes the next turn.", "Sheet.md": "See [[Old]].",
                      "Encounter.md": "Use [the sheet](Sheet.md).", "Other.md": "Unrelated."}
            for name, content in before.items():
                (root / name).write_text(content, encoding="utf-8")
            result = gm_impact.ruling_impact_report("Apply confirmed ruling", "LOG-1",
                                                    ["limb", "critical"], ["limb critical removes the next turn"])
            self.assertEqual(result["direct"][0]["kind"], "retired_wording")
            self.assertEqual({Path(e["source"]).name for e in result["dependent_records"]}, {"Sheet.md", "Encounter.md"})
            self.assertTrue(result["complete"])
            for name, content in before.items():
                self.assertEqual((root / name).read_text(encoding="utf-8"), content)
