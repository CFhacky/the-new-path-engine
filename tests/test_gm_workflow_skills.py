import unittest
from unittest.mock import patch

from scripts import gm_tools
from scripts.gm_workflow_skills import (
    SURFACE_MASTER, WORKFLOW_SKILLS, load_hosted_inspection_skills, load_workflow_skills,
)


class WorkflowSkillTests(unittest.TestCase):
    def test_investigation_uses_campaign_arc_knowledge_specialist_and_pinned_files(self):
        reads = []

        def fetch_file(repository, revision, path):
            reads.append((repository, revision, path))
            return "fixture procedure", "1" * 40, "2" * 64

        with patch.object(gm_tools, "github_file", side_effect=fetch_file):
            result = load_workflow_skills("investigation", SURFACE_MASTER, "shivan-waterdeep", {},
                                          gm_tools.load_gm_skill)
        self.assertTrue(result["complete"])
        self.assertEqual([entry["skill"] for entry in result["skills"]],
                         ["campaign-dispatch", SURFACE_MASTER, "campaign-session-protocol",
                          "hybrid-information-gathering"])
        files = [path for _, _, path in reads]
        self.assertIn("skills/surface-campaign-master-gm/references/arc-shivan-waterdeep.md", files)
        self.assertNotIn("skills/surface-campaign-master-gm/references/arc-arik-north.md", files)
        self.assertTrue(all(repository == "CFhacky/campaign-development-vault" and len(revision) == 40
                            for repository, revision, _ in reads))

    def test_veil_and_civic_investigation_use_distinct_procedures(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": True, "files": [kwargs]}

        result = load_workflow_skills("investigation", SURFACE_MASTER, "arik-north", {"specialty": "intelligence"}, read)
        skills = [entry["skill"] for entry in result["skills"]]
        self.assertEqual(skills[-1], "hybrid-intelligence-ops")
        self.assertNotIn("hybrid-information-gathering", skills)

    def test_construction_reference_is_opened_by_catalog(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": True, "files": [kwargs]}

        result = load_workflow_skills("project", SURFACE_MASTER, "arik-north", {"specialty": "construction"}, read)
        self.assertTrue(result["complete"])
        self.assertEqual(result["skills"][-1]["skill"], "organizational-operations")
        self.assertEqual(result["skills"][-2],
                         {"skill": "empire-operations-engine", "complete": True, "files": [
                             {"references": {"empire-operations-engine": ["references/construction-sub-routine.md"]}}
                         ]})

    def test_civilian_route_reads_world_lore_and_the_local_social_texture(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": True, "files": [kwargs]}

        result = load_workflow_skills("npc_scene", SURFACE_MASTER, "arik-north", {}, read)
        self.assertTrue(result["complete"])
        self.assertEqual(result["skills"][-2]["skill"], "world-lore-reference")
        self.assertEqual(result["skills"][-1]["files"], [
            {"references": {"world-texture-engine": ["references/social-texture.md"]}}
        ])

    def test_fused_combat_loads_its_master_without_generic_conversion(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": True, "files": [kwargs]}

        result = load_workflow_skills("encounter", SURFACE_MASTER, "arik-north", {}, read)
        self.assertTrue(result["complete"])
        self.assertEqual([entry["skill"] for entry in result["skills"]],
                         ["campaign-dispatch", SURFACE_MASTER, "campaign-session-protocol"])

    def test_incomplete_first_reference_prevents_specialist_dispatch(self):
        attempted = []

        def read(skill, **kwargs):
            attempted.append(skill)
            if skill == SURFACE_MASTER:
                return {"skill": skill, "complete": False, "files": [],
                        "errors": [{"path": "references/arc-arik-north.md", "error": "fixture unavailable"}]}
            return {"skill": skill, "complete": True, "files": [kwargs]}

        result = load_workflow_skills("treasury", SURFACE_MASTER, "arik-north", {"specialty": "business"}, read)
        self.assertFalse(result["complete"])
        self.assertEqual(attempted, ["campaign-dispatch", SURFACE_MASTER])
        self.assertEqual(result["errors"][0]["skill"], SURFACE_MASTER)

    def test_unknown_workflows_cross_campaign_and_unregistered_specialties_stop_before_reads(self):
        def read(**kwargs):
            self.fail("Invalid requests do not read a skill")

        for workflow, master, arc, options in [
            ("unknown", SURFACE_MASTER, "arik-north", {}),
            ("npc_scene", "drazekh-convergence", None, {}),
            ("resume", SURFACE_MASTER, "wrong-lane", {}),
            ("dispatch", SURFACE_MASTER, "arik-north", {"specialty": "construction"}),
            ("ruling", SURFACE_MASTER, "arik-north", 4),
        ]:
            with self.subTest(workflow=workflow, master=master):
                result = load_workflow_skills(workflow, master, arc, options, read)
                self.assertFalse(result["complete"])
                self.assertTrue(result["errors"])
        self.assertEqual(len(WORKFLOW_SKILLS), 12)

    def test_hosted_ability_routes_exact_combat_separately_from_out_of_combat_translation(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": True, "files": [kwargs]}

        cases = (
            ("Check executable traits against the current turn budget.", "run-source-backed-combat"),
            ("Check 3.5e to GURPS ability binding coverage outside combat.", "hybrid-35e-conversion"),
            ("Compare 3.5e to GURPS but check this on the active combat turn.", "run-source-backed-combat"),
            (None, "run-source-backed-combat"),
        )
        for wording, specialist in cases:
            with self.subTest(wording=wording):
                result = load_hosted_inspection_skills(
                    "inspect_ability_bindings", "encounter", SURFACE_MASTER, "arik-north", read, wording,
                )
                self.assertTrue(result["complete"])
                self.assertEqual([entry["skill"] for entry in result["skills"]],
                                 ["campaign-dispatch", SURFACE_MASTER, "campaign-session-protocol", specialist])

    def test_hosted_replay_reads_pinned_continuation_and_scopes_close_protocol(self):
        with patch.object(gm_tools, "github_file", return_value=("fixture procedure", "1" * 40, "2" * 64)):
            out = load_hosted_inspection_skills(
                "compare_combat_parity", "encounter", SURFACE_MASTER, "shivan-waterdeep", gm_tools.load_gm_skill,
            )
        self.assertTrue(out["complete"])
        selected = {item["skill"]: item for item in out["skills"]}
        replay = selected["run-source-backed-combat"]
        self.assertEqual(replay["skill_scope"], "inspection_reference")
        self.assertEqual(replay["revision"], gm_tools.SKILLS["run-source-backed-combat"][1])
        self.assertEqual([f["path"].split("run-source-backed-combat/")[1] for f in replay["files"]],
                         ["SKILL.md", "references/continuation-discipline.md"])
        self.assertEqual(selected["campaign-session-protocol"]["skill_scope"], "session_close_reference")
        self.assertEqual(selected[SURFACE_MASTER]["skill_scope"], "active_arc_procedure")
        self.assertEqual(selected[SURFACE_MASTER]["arc"], "shivan-waterdeep")

    def test_hosted_specialists_are_added_only_when_the_inspection_needs_them(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": True, "files": [kwargs]}

        cases = (
            ("inspect_advancement", "resume", "Audit the training award", "hybrid-downtime-training"),
            ("inspect_expedition_site", "encounter", "Recover cleared rooms in the dungeon", "dungeon-crawl-engine"),
            ("preview_debrief_delivery", "dispatch", "Preview the Veil's briefing delivery", "hybrid-intelligence-ops"),
            ("inspect_npc_substitutions", "delegation", "Who can cover the military watch?", "hybrid-military-ops"),
            ("inspect_npc_substitutions", "delegation", "Who can cover the harbor watch?", "organizational-operations"),
            ("inspect_attribution", "investigation", "Who claims credit at the docks?", "hybrid-information-gathering"),
        )
        for operation, workflow, wording, specialist in cases:
            with self.subTest(operation=operation):
                out = load_hosted_inspection_skills(operation, workflow, SURFACE_MASTER, "arik-north", read, wording)
                self.assertTrue(out["complete"])
                self.assertEqual(out["skills"][-1]["skill"], specialist)
        self.assertNotIn("hybrid-intelligence-ops", [entry["skill"] for entry in out["skills"]])
        itinerary = load_hosted_inspection_skills(
            "inspect_adventure_itinerary", "downtime", SURFACE_MASTER, "arik-north", read,
        )
        self.assertEqual(itinerary["skills"][-1]["files"], [
            {"references": {"world-texture-engine": ["references/travel-communication.md"]}},
        ])

    def test_hosted_missing_combat_reference_blocks_instead_of_falling_back(self):
        def read(skill, **kwargs):
            return {"skill": skill, "complete": "references" not in kwargs, "files": [kwargs]}

        out = load_hosted_inspection_skills(
            "compare_combat_parity", "encounter", SURFACE_MASTER, "arik-north", read,
        )
        self.assertFalse(out["complete"])
        self.assertEqual(out["errors"][0]["skill"], "run-source-backed-combat")


if __name__ == "__main__":
    unittest.main()
