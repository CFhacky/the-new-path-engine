import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.gm_planning import check_adventure_branch, material


class BackendSelectionTests(unittest.TestCase):
    def test_explicit_native_request_reports_missing_binary(self):
        with patch.dict(os.environ, {"GM_TOOLS_PLANNING_BACKEND": "rust",
                                     "GM_TOOLS_PLANNING_BIN": str(Path.cwd() / "absent-gm-plan-bin")}):
            with self.assertRaisesRegex(ValueError, "unavailable"):
                check_adventure_branch()


@unittest.skipUnless(shutil.which("cargo"), "Native parity requires Cargo")
class NativePlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        subprocess.run(["cargo", "build", "--locked", "--release", "--bin", "gm-plan",
                        "--manifest-path", str(root / "native/Cargo.toml")], check=True)
        cls.binary = root / "native/target/release" / ("gm-plan.exe" if os.name == "nt" else "gm-plan")

    def test_native_matches_reference_for_four_distinct_branches(self):
        for facts, completed in [({}, []), ({"vault_access": True}, []), ({"ketil_present": True}, []),
                                 ({"vault_access": True, "arcane_installed_in_tenday": True}, ["vault"])]:
            with self.subTest(facts=facts):
                with patch.dict(os.environ, {"GM_TOOLS_PLANNING_BACKEND": "python"}):
                    reference = check_adventure_branch(facts, completed)
                with patch.dict(os.environ, {"GM_TOOLS_PLANNING_BACKEND": "rust",
                                             "GM_TOOLS_PLANNING_BIN": str(self.binary)}):
                    native = check_adventure_branch(facts, completed)
                self.assertEqual(native["backend"], "rust")
                self.assertEqual(native["scenes"], reference["scenes"])

    def test_native_refuses_cycle(self):
        model = material(None)
        model["scenes"]["vault"]["after"] = ["paired"]
        with patch.dict(os.environ, {"GM_TOOLS_PLANNING_BACKEND": "rust", "GM_TOOLS_PLANNING_BIN": str(self.binary)}):
            with self.assertRaisesRegex(ValueError, "circular"):
                check_adventure_branch(model=model)
