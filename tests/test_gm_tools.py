import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import gm_tools


class DesktopCliTests(unittest.TestCase):
    def invoke(self, command, payload, *, settings=None):
        env = dict(os.environ)
        if settings is not None:
            env["GM_TOOLS_SETTINGS"] = str(settings)
            for field in ("GM_TOOLS_ADVENTURE_INDEX", "GM_TOOLS_ROUTE_PROFILE"):
                env.pop(field, None)
        result = subprocess.run([sys.executable, "-m", "scripts.gm_tools", command],
                                cwd=Path(__file__).resolve().parents[1], env=env,
                                input=json.dumps(payload), text=True, capture_output=True, timeout=15)
        return result.returncode, json.loads(result.stdout)

    def test_typed_cli_accepts_bare_packet_and_wrapped_request(self):
        bare = self.invoke("inspect-installed-capabilities", {})
        wrapped = self.invoke("inspect-installed-capabilities", {"request": {}})
        self.assertEqual(bare, wrapped)
        self.assertEqual((bare[1]["status"], bare[1]["mcp_operation_count"]), ("unprobed", 0))

    def test_cli_loads_the_existing_desktop_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index, profile, settings = (root / name for name in ("index.md", "profile.json", "settings.json"))
            source = "https://app.notion.com/p/" + "b" * 32
            index.write_text(f"| Witness test | Day 1 | Gated | Check | Arik | [Source]({source}) |", encoding="utf-8")
            profile.write_text(json.dumps({"Witness test": {"lanes": ["Arik"], "places": ["Quay"], "skill": "world-texture-engine"}}), encoding="utf-8")
            settings.write_text(json.dumps({"GM_TOOLS_ADVENTURE_INDEX": str(index), "GM_TOOLS_ROUTE_PROFILE": str(profile)}), encoding="utf-8")
            code, response = self.invoke("check-adventure-branch", {"lane": "Arik", "location": "Quay", "clock": {},
                "load_skills": False, "source_reads": {source: {"text": "Test location", "complete": True}}}, settings=settings)
            self.assertEqual((code, response["index_entries"], response["matches"][0]["title"]), (0, 1, "Witness test"))


class SkillTests(unittest.TestCase):
    def test_surface_reads_only_the_selected_arc_and_reports_missing_reference(self):
        def file_at(_repo, revision, path):
            self.assertEqual(revision, gm_tools.VAULT_REV)
            self.assertNotIn("arc-shivan-waterdeep", path)
            if path.endswith("voice-corrections.md"):
                raise gm_tools.ProviderError("HTTP 404")
            return "content", "blob", "sha256"

        with patch.object(gm_tools, "github_file", side_effect=file_at) as reader:
            receipt = gm_tools.load_gm_skill(gm_tools.SURFACE_SKILL, "arik-north")
        self.assertFalse(receipt["complete"])
        self.assertEqual(reader.call_count, 5)
        self.assertTrue(receipt["files"][1]["path"].endswith("arc-arik-north.md"))
        self.assertTrue(receipt["errors"][0]["path"].endswith("voice-corrections.md"))

    def test_ambiguous_surface_skill_stops_before_retrieval(self):
        with patch.object(gm_tools, "github_file") as reader:
            self.assertFalse(gm_tools.load_gm_skill(gm_tools.SURFACE_SKILL)["complete"])
            reader.assert_not_called()

    def test_github_content_is_verified_against_blob(self):
        raw = "Rune: Máttarvegr\n".encode()
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        payload = {
            "encoding": "base64", "content": base64.encodebytes(raw).decode(),
            "path": "skills/test/SKILL.md", "sha": blob,
        }
        with patch.object(gm_tools, "request_json", return_value=payload) as request:
            content, actual_blob, digest = gm_tools.github_file("owner/repo", "pinned", payload["path"])
        self.assertIn("?ref=pinned", request.call_args.args[0])
        self.assertEqual(content.encode(), raw)
        self.assertEqual(actual_blob, blob)
        self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
        payload["sha"] = "wrong"
        with patch.object(gm_tools, "request_json", return_value=payload):
            with self.assertRaises(gm_tools.ProviderError):
                gm_tools.github_file("owner/repo", "pinned", payload["path"])


class CanonTests(unittest.TestCase):
    def test_scope_pagination_and_supersession_are_preserved(self):
        payload = {"results": [{
            "id": "record",
            "url": "https://www.notion.so/record",
            "last_edited_time": "2026-10-23T16:00:00.000Z",
            "properties": {
                "Change": {"type": "title", "title": [{"plain_text": "Critical hit ruling"}]},
                "In-world Date": {"type": "rich_text", "rich_text": [{"plain_text": "1495 DR"}]},
                "Page URL": {"type": "url", "url": "https://www.notion.so/governing-page"},
                "Campaign Arc": {"type": "multi_select", "multi_select": [{"name": "Arik"}]},
                "Superseded By": {"type": "relation", "relation": [{"id": "later"}], "has_more": True},
            },
        }], "has_more": True, "next_cursor": "next"}
        with patch.object(gm_tools, "notion_query", return_value=payload) as reader:
            result = gm_tools.lookup_canon("critical", "Arik", 2, "current")
        body = reader.call_args.args[0]
        self.assertEqual(body["start_cursor"], "current")
        self.assertEqual(body["page_size"], 2)
        text_filter, arc_filter = body["filter"]["and"]
        self.assertEqual({item["property"] for item in text_filter["or"]}, {"Change", "Summary"})
        self.assertEqual(arc_filter["multi_select"], {"contains": "Arik"})
        self.assertEqual(result["status"], "matches")
        self.assertEqual(result["next_cursor"], "next")
        self.assertEqual(result["records"][0]["properties"]["In-world Date"], "1495 DR")
        self.assertEqual(result["records"][0]["properties"]["Superseded By"],
                         {"page_ids": ["later"], "has_more": True})

    def test_distinguishes_empty_search_from_provider_failure(self):
        with patch.object(gm_tools, "notion_query") as reader:
            self.assertEqual(gm_tools.lookup_canon()["status"], "invalid_request")
            reader.assert_not_called()
            reader.return_value = {"results": [], "has_more": False, "next_cursor": None}
            self.assertEqual(gm_tools.lookup_canon("test")["status"], "no_matches")
            reader.side_effect = gm_tools.ProviderError("HTTP 403")
            self.assertEqual(gm_tools.lookup_canon("test")["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
