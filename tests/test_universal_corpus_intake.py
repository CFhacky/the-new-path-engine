import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from dnd4e_portable_adapter import detect  # noqa: E402

HARVEST_SCRIPT = SCRIPTS_DIR / "harvest_universal.py"


class TestDnd4ePortableAdapter(unittest.TestCase):
    def test_mixed_delimiters_malformed_hp_and_span_boundaries(self):
        fixture = [
            "## [PDF page 1]",
            "A Test Creature",
            "Level 3 Minion",
            "Small natural beast",
            "HP1;",
            "AC 14; Fortitude 12, Reflex 15; Will 10",
            "Str12 (+1)",
            "Dex 15 (+2)",
            "Con 10 (+0)",
            "Int 8 (--1)",
            "Wis 10 (+0)",
            "Cha 10 (+0)",
            "Alignment Unaligned",
            "A Test Trap",
            "Level 4 Obstacle",
            "Trap",
            "## [PDF page 2]",
            "Second Test",
            "Level 6 Elite Soldier (Leader)",
            "Medium natural humanoid",
            "HP117x; Bloodied 59",
            "AC 20, Fortitude 18; Reflex 19, Will 16",
            "Str 16 (+3)",
        ]
        split_idx = fixture.index("## [PDF page 2]")
        page_map = [1] * split_idx + [2] * (len(fixture) - split_idx)
        rows = list(detect(fixture, page_map, "fixture"))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["name"], "A Test Creature")
        self.assertEqual(rows[0]["start"], 1)
        self.assertEqual(rows[0]["end"], 13)
        self.assertEqual(rows[0]["page"], 1)

        self.assertEqual(rows[1]["name"], "Second Test")
        self.assertEqual(rows[1]["page"], 2)
        self.assertEqual(rows[1]["hp"], 117)
        self.assertTrue(rows[1]["warnings"])


class TestHarvestUniversal(unittest.TestCase):
    def _invoke(self, *args, expect_ok=True):
        res = subprocess.run(
            [sys.executable, str(HARVEST_SCRIPT), *[str(a) for a in args]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if expect_ok and res.returncode != 0:
            self.fail(f"harvest_universal.py failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        return res

    def test_source_neutrality_receipts_resume_and_manifest_refusals(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            out = t / "out"
            src = t / "regional-lore.md"
            src.write_text(
                "# Region\n## [PDF page 7]\nA trade settlement stands beside the river.\n"
                "## [PDF page 8]\nThe merchant guild has three officers.\n",
                encoding="utf-8",
            )
            self._invoke(src, "--output", out, "--strict")
            reg = out / "intake_candidates.json"
            before = reg.read_bytes()
            rows = json.loads(before)
            self.assertEqual(len(rows), 2)
            self.assertEqual([x["source_page"] for x in rows], [7, 8])
            self.assertTrue(all(x["source_system"] == "unresolved" for x in rows))
            self.assertTrue(all(x["route"] == "semantic_read" for x in rows))
            self.assertTrue(
                all(hashlib.sha256(x["verbatim_block"].encode()).hexdigest() == x["block_sha256"] for x in rows)
            )

            # Byte-identical idempotent resume
            self._invoke(src, "--output", out, "--strict")
            self.assertEqual(before, reg.read_bytes())

            # Incremental second source with different system
            new_src = t / "another-system.txt"
            new_src.write_text("GURPS 4e\nAn institution hires guides.\fAnother section.", encoding="utf-8")
            self._invoke(new_src, "--output", out, "--semantic-only", "--strict")
            rows = json.loads(reg.read_bytes())
            self.assertEqual(len(rows), 4)
            self.assertEqual({x["source_system"] for x in rows}, {"unresolved", "GURPS 4e"})

            # Changed-source replacement
            src.write_text("## [PDF page 9]\nUpdated settlement evidence.\n", encoding="utf-8")
            self._invoke(src, "--output", out, "--strict")
            rows = json.loads(reg.read_bytes())
            self.assertEqual(len(rows), 3)
            self.assertEqual([x["source_page"] for x in rows if x["source_book"] == src.name], [9])

            # Manifest filtering, pending OCR refusal, missing source refusal, empty invocation refusal
            manifest = t / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "Selected.pdf": {"ocr_status": "done", "ocr_output_md": str(src)},
                        "Pending.pdf": {"ocr_status": "pending"},
                    }
                ),
                encoding="utf-8",
            )
            self._invoke("--manifest", manifest, "--match", "Selected", "--output", t / "selected", "--strict")
            self.assertEqual(len(json.loads((t / "selected" / "intake_candidates.json").read_bytes())), 1)
            self.assertNotEqual(
                self._invoke("--manifest", manifest, "--match", "Pending", "--output", t / "pending", "--strict", expect_ok=False).returncode,
                0,
            )
            self.assertNotEqual(
                self._invoke(t / "missing.pdf", "--output", t / "missing", "--strict", expect_ok=False).returncode,
                0,
            )
            self.assertNotEqual(self._invoke("--output", t / "noinputs", expect_ok=False).returncode, 0)


if __name__ == "__main__":
    unittest.main()
