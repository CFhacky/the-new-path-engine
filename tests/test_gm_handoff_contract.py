"""Integration with the versioned schema and the Rust GM-handoff consumer."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas/gm-handoff/v1.schema.json"
EXAMPLE = ROOT / "examples/gm_tools/gm-handoff-v1.json"
CMD = [sys.executable, "-m", "scripts.gm_handoff"]


class HandoffContractTests(unittest.TestCase):
    def test_published_json_is_a_conforming_draft_2020_document(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("Optional independent JSON Schema implementation not installed")
        sc = json.loads(SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(sc)
        v = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        draft = Draft202012Validator(sc)
        draft.validate(v)
        v["effects"][0]["receipt"] = {"status": "recorded"}
        self.assertFalse(draft.is_valid(v))

    def test_installed_rust_accepts_published_example_and_rejects_cross_source_claim(self):
        from scripts.gm_handoff import command
        try:
            command()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        def run(*args, raw=None):
            return subprocess.run([*CMD, *args], cwd=ROOT, input=raw, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        for opt, original in [("--schema", SCHEMA), ("--example", EXAMPLE)]:
            r = run(opt)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), json.loads(original.read_text(encoding="utf-8")))
        result = run(str(EXAMPLE))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["evidence_verified"], False)
        example["clock"]["source"] = "missing"
        result = run("-", raw=json.dumps(example))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("$/clock/source", json.loads(result.stdout)["error"])
        self.assertEqual(json.loads(result.stdout)["writes"], 0)

    def test_packaged_rust_cases(self):
        cargo = shutil.which("cargo")
        if not cargo:
            self.skipTest("Cargo not on PATH")
        result = subprocess.run([cargo, "test", "--locked", "--manifest-path", str(ROOT / "native/Cargo.toml"),
                                 "--bin", "gm-handoff"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

