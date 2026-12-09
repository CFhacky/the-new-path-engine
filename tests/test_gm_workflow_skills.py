import unittest
from unittest.mock import patch

from scripts import gm_tools
from scripts.gm_workflow_skills import SURFACE_MASTER, WORKFLOW_SKILLS, load_workflow_skills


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


if __name__ == "__main__":
    unittest.main()
