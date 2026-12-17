"""Regression checks for installed provenance and read-only source probes."""

from hashlib import sha256
from hmac import digest
from importlib.util import find_spec
from json import dumps
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.gm_inspection_diagnostics import (
    EFFECTS, LIVE_SCOPE, PROJECTS, compare_project_regression, inspect_installed_capabilities,
    inspect_source_bindings, make_notion_source_probe, mcp_registry_probe, mcp_verification_probe,
)
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_tools import ProviderError


CONTEXT = {"universe": "Universe 2", "lane": "fixture", "id": "fixture-freeze"}
PAGE = "a" * 32
URL = f"https://app.notion.com/p/{PAGE}"
RELEASE = "test-release"
CLIENT = "test-native-worker"
CASE = {"context": CONTEXT, "case": {"operation": "read_gm_npc", "input": {"npc_id": "fixture"},
                                      "release": RELEASE}}


def transcripts():
    case = compare_project_regression(CASE)["case"]
    rows = []
    for project in PROJECTS:
        result = {"status": "found", "fixture_private_condition": 7}
        receipt = {"project": project, "execution": "project", "operation": case["operation"],
                   "case_sha256": case["case_sha256"], "context": CONTEXT, "scope": LIVE_SCOPE,
                   "release": RELEASE, "authorship": {"client": project, "project_id": project + "-fixture",
                                                       "turn_id": project + "-test-turn"},
                   "controlling_sources": [{"id": "fixture-page", "kind": "notion_page", "url": URL,
                                            "locator": "fixture excerpt", "sha256": "a" * 64}],
                   "result": result, "visibility": {"private_result_sha256": evidence_digest(result),
                                                    "public_result": {"status": "found"},
                                                    "redacted_source_ids": ["fixture-page"]},
                   "effects": dict(zip(EFFECTS, (0, 0, False, False)))}
        rows.append(seal(receipt))
    return rows


def seal(receipt):
    native = {key: val for key, val in receipt.items() if key not in {"receipt_sha256", "attestation"}}
    return receipt | {"receipt_sha256": evidence_digest(native)}


class InstalledDiagnostics(unittest.TestCase):
    @unittest.skipUnless(find_spec("mcp"), "MCP transport dependencies required")
    def test_actual_registry_and_scope_current_receipt(self):
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations

        mcp = FastMCP("fixture server")
        grants = {"read_campaign": [LIVE_SCOPE], "read_fixture": ["hosted-acceptance"]}
        receipt = {"release": RELEASE, "client": CLIENT, "scope": LIVE_SCOPE, "project": PROJECTS[0],
                   "verified_at": "2026-12-09T12:00:00Z", "receipt_sha256": "c" * 64}
        call = mcp_registry_probe(mcp, RELEASE, CLIENT, grants, lambda: receipt, backend_operations=lambda: (
            "inspect_historical_state", "inspect_installed_capabilities",
        ))
        self.assertEqual(0, inspect_installed_capabilities({}, registry_probe=call)["mcp_operation_count"])
        mcp.add_tool(lambda: {}, name="read_campaign", annotations=ToolAnnotations(readOnlyHint=True))
        mcp.add_tool(lambda: {}, name="read_fixture", annotations=ToolAnnotations(readOnlyHint=True))
        result = inspect_installed_capabilities({}, registry_probe=call)
        self.assertEqual("listed", result["status"])
        self.assertEqual(["read_campaign"], [item["name"] for item in result["operations"]])
        self.assertEqual(2, result["backend_operation_count"])
        self.assertEqual(receipt, result["verification"])
        self.assertIsNone(inspect_installed_capabilities({"scope": "hosted-acceptance"},
                                                        registry_probe=call)["verification"])
        receipt["release"] = "stale-release"
        self.assertIsNone(inspect_installed_capabilities({}, registry_probe=call)["verification"])
        self.assertEqual("unprobed", inspect_installed_capabilities({})["status"])

    def test_sidecar_is_refreshed_and_authenticates_the_installation(self):
        key = b"fixture-key"
        receipt = {"release": RELEASE, "client": CLIENT, "scope": LIVE_SCOPE, "project": PROJECTS[0],
                   "verified_at": "2026-12-09T12:00:00Z", "receipt_sha256": "a" * 64}
        body = b"new-path-mcp-installation-verification-v1\x00" + bytes.fromhex(evidence_digest(receipt))
        envelope = {"receipt": receipt, "signature": digest(key, body, sha256).hex()}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.json"
            read = mcp_verification_probe(path, key, release=RELEASE, client=CLIENT)
            self.assertIsNone(read())
            path.write_text(dumps(envelope), encoding="utf-8")
            self.assertEqual(receipt, read())
            self.assertIsNone(mcp_verification_probe(path, key, release="different", client=CLIENT)())
            envelope["receipt"]["scope"] = "hosted-acceptance"
            path.write_text(dumps(envelope), encoding="utf-8")
            self.assertIsNone(read())


class SourceDiagnostics(unittest.TestCase):
    def fixture(self, url=URL, kind="sheet"):
        source = {"url": url, "kind": kind, "locator": "fixture excerpt", "context": CONTEXT}
        return {"context": CONTEXT, "sources": {"fixture": source},
                "dependencies": [{"id": "fixture-sheet", "source": "fixture", "kind": kind}]}

    def test_exact_authorized_get_and_source_digest(self):
        reads = []

        def notion(path, *, method):
            reads.append((path, method))
            return {"object": "page", "id": PAGE, "properties": {"private_value": "not reported"}}

        config = {"fixture-sheet": {"kind": "sheet", "url": URL, "locator": "fixture excerpt", "route": "private Notion"}}
        probe = make_notion_source_probe(config, notion)
        read = inspect_source_bindings(self.fixture(), source_probe=probe)
        self.assertEqual("read", read["status"])
        self.assertEqual("private Notion", read["dependencies"][0]["authorized_route"])
        self.assertNotIn("private_value", dumps(read))
        self.assertEqual([(f"/pages/{PAGE}", "GET")], reads)
        outside = self.fixture(f"https://example.org/p/{PAGE}")
        self.assertEqual("wrong_source", inspect_source_bindings(outside, source_probe=probe)["dependencies"][0]["state"])
        self.assertEqual(1, len(reads))

    def test_denied_source_keeps_grant_ambiguous_and_blocks_native_fallback(self):
        def notion(path, *, method):
            raise ProviderError("Sensitive error payload", 404)

        config = {"fixture-sheet": {"kind": "sheet", "url": URL, "locator": "fixture excerpt", "route": "private Notion"}}
        read = inspect_source_bindings(self.fixture(), source_probe=make_notion_source_probe(config, notion))
        self.assertEqual("dependencies_unresolved", read["status"])
        self.assertEqual("not_accessible", read["dependencies"][0]["state"])
        self.assertEqual(404, read["dependencies"][0]["provider_status"])
        self.assertNotIn("Sensitive", dumps(read))
        self.assertEqual("unprobed", inspect_source_bindings(self.fixture())["status"])

    def test_native_path_only_via_explicit_allowlisted_callback(self):
        request = self.fixture("fixture:save", "nemesis_save")
        config = {"fixture-sheet": {"kind": "nemesis_save", "url": "fixture:save", "locator": "fixture excerpt",
                                    "route": "local Nemesis read"}}
        probe = make_notion_source_probe(config, None, native_probe=lambda *_: {"state": "read", "source_sha256": "f" * 64})
        self.assertEqual("read", inspect_source_bindings(request, source_probe=probe)["status"])
        request["sources"]["fixture"]["url"] = "fixture:other-save"
        self.assertEqual("wrong_source", inspect_source_bindings(request, source_probe=probe)["dependencies"][0]["state"])

    def test_register_query_is_bounded_to_the_database_child(self):
        data_source = "b" * 32
        calls = []

        def notion(path, body=None, *, method):
            calls.append((path, body, method))
            if method == "GET":
                return {"object": "database", "id": PAGE, "data_sources": [{"id": data_source}]}
            return {"object": "list", "results": [], "has_more": False}

        record = {"kind": "notion_register", "url": URL, "locator": "fixture excerpt",
                  "route": "private Notion", "notion_object": "database", "query_data_source": data_source}
        probe = make_notion_source_probe({"fixture-sheet": record}, notion)
        request = self.fixture(kind="notion_register")
        report = inspect_source_bindings(request, source_probe=probe)
        self.assertEqual("notion_query", report["dependencies"][0]["read_kind"])
        self.assertEqual([(f"/databases/{PAGE}", None, "GET"),
                          (f"/data_sources/{data_source}/query", {"page_size": 1}, "POST")], calls)
        record["query_data_source"] = "c" * 32
        self.assertEqual("wrong_source", inspect_source_bindings(request, source_probe=probe)["dependencies"][0]["state"])
        self.assertEqual(3, len(calls))


class CrossProjectDiagnostics(unittest.TestCase):
    def test_plan_dispatches_exact_case_and_requires_external_project_attestation(self):
        plan = compare_project_regression(CASE)
        self.assertEqual("evidence_required", plan["status"])
        self.assertEqual(list(PROJECTS), [item["project"] for item in plan["captures"]])
        rows = transcripts()
        supplied = compare_project_regression(CASE | {"transcripts": rows})
        self.assertEqual("matched_unattested", supplied["status"])
        asked = []

        def adapter(project, case, context, scope):
            asked.append((project, case["case_sha256"], context, scope))
            return next(row for row in rows if row["project"] == project)

        result = compare_project_regression(CASE, replay=adapter, attest=lambda project, row: row in rows)
        self.assertEqual([(project, plan["case"]["case_sha256"], CONTEXT, LIVE_SCOPE) for project in PROJECTS], asked)
        self.assertEqual("verified", result["status"])
        self.assertTrue(result["actual_projects_verified"])
        self.assertNotIn("fixture_private_condition", dumps(result))

    def test_launcher_and_tampered_receipts_cannot_verify_actual_project(self):
        rows = transcripts()
        rows[1] = seal(rows[1] | {"execution": "launcher"})
        result = compare_project_regression(CASE | {"transcripts": rows}, attest=lambda *_: True)
        self.assertEqual("matched_unattested", result["status"])
        self.assertEqual("launcher_only", result["captures"][1]["state"])
        rows[0]["visibility"]["public_result"] = "tampered"
        rejected = compare_project_regression(CASE | {"transcripts": rows})
        self.assertEqual("evidence_required", rejected["status"])
        self.assertEqual("invalid_receipt", rejected["captures"][0]["state"])

    def test_visibility_sources_result_and_effect_differences_are_detected(self):
        base = transcripts()
        rows = transcripts()
        rows[1]["controlling_sources"][0]["sha256"] = "b" * 64
        rows[1]["result"]["fixture_private_condition"] = 1
        rows[1]["visibility"]["private_result_sha256"] = evidence_digest(rows[1]["result"])
        rows[1]["visibility"]["public_result"] = {"status": "unavailable"}
        rows[1]["effects"]["writes"] = 1
        rows[1] = seal(rows[1])
        diverged = compare_project_regression(CASE | {"transcripts": rows}, attest=lambda *_: True)
        self.assertEqual("regression", diverged["status"])
        self.assertEqual({"controlling_sources", "result", "visibility", "effects"}, set(diverged["differences"]))
        self.assertEqual([PROJECTS[1]], diverged["effect_violations"])
        self.assertFalse(diverged["actual_projects_verified"])
        self.assertEqual(0, diverged["writes"])
        self.assertEqual("evidence_required", compare_project_regression(
            CASE | {"case": CASE["case"] | {"release": "different"}, "transcripts": base})["status"])


if __name__ == "__main__":
    unittest.main()
