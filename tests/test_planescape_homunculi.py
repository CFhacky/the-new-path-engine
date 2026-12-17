"""Source-qualified living gear and the real GM exposure schedule."""

import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fight
from scripts import gm_scene
from scripts.importers import translated


BOOK = "Planescape Monstrous Compendium Appendix III"


@unittest.skipUnless(shutil.which("cargo") or os.environ.get("GM_SCENE_BIN"), "Rust toolchain required")
class HomunculusExposure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("GM_SCENE_BIN"):
            from native_gate import cargo
            cargo("--release", "--bin", "gm-scene")

    def setUp(self):
        journal_dir = tempfile.TemporaryDirectory()
        self.addCleanup(journal_dir.cleanup)
        settings = patch.dict(os.environ, GM_SCENE_JOURNAL=str(Path(journal_dir.name) / "homunculi.sqlite3"))
        settings.start()
        self.addCleanup(settings.stop)

    def facts(self, kind, route, medium):
        name = f"Homunculus, Elemental ({kind})"
        key = translated.row_key("ad2e_monster", BOOK, name)
        self.assertTrue(translated.source_matches(key))
        report, _actor = fight.sheet(f"hobgoblin+tr-homunculus-elemental-{kind.lower()}", {})
        card = report["card"]
        self.assertEqual((card["ac"], card["dr"]), (15, 0))
        gear = dict(card=card, gear=name, route=route, medium=medium, active_from=3, active_until=12)
        return dict(actor="Traveller", hazard="elemental test hazard", clock="seconds", start=0,
                    interval=6, protected=[], check="exposure check", elemental_homunculus=gear,
                    source=f"{BOOK}, printed pp. 50-51")

    def expose(self, facts):
        original = copy.deepcopy(facts)
        reply = gm_scene.run_gm_procedure("exposure", "fixture/seconds", "Traveller", 18, facts)
        self.assertNotIn("error", reply)
        self.assertEqual(facts, original)
        return reply

    def test_ash_breather_protects_only_breathing_while_in_living_use(self):
        cases = (("breathing", "ash", [12, 18]), ("elemental_damage", "ash", [6, 12, 18]),
                 ("breathing", "vacuum", [6, 12, 18]))
        for route, medium, due in cases:
            with self.subTest(route=route, medium=medium):
                facts = self.facts("Breather", route, medium)
                result = self.expose(facts)
                self.assertEqual([check["at"] for check in result["due"]], due)
                windows = [{"from": 3, "until": 12}] if due == [12, 18] else []
                self.assertEqual(result["elemental_homunculus"]["windows"], windows)

    def test_fire_skin_protects_only_the_wearers_fire_exposure(self):
        cases = (("elemental_damage", "fire", [12, 18]), ("breathing", "fire", [6, 12, 18]),
                 ("elemental_damage", "cold", [6, 12, 18]))
        for route, medium, due in cases:
            with self.subTest(route=route, medium=medium):
                result = self.expose(self.facts("Skin", route, medium))
                self.assertEqual([check["at"] for check in result["due"]], due)
        facts = self.facts("Skin", "elemental_damage", "fire")
        facts["elemental_homunculus"].update(active_until=3)
        self.assertEqual([check["at"] for check in self.expose(facts)["due"]], [6, 12, 18])

    def test_continuing_use_preserves_other_protection_windows(self):
        facts = self.facts("Skin", "elemental_damage", "fire")
        facts["protected"] = [{"from": 0, "until": 7}]
        facts["elemental_homunculus"].update(active_from=7)
        facts["elemental_homunculus"].pop("active_until")
        result = self.expose(facts)
        self.assertFalse(result["due"])
        self.assertEqual(result["elemental_homunculus"]["windows"], [{"from": 7, "until": 19}])
