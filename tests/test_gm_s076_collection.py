"""Staged recovery uses synthetic sources and never writes campaign state."""

from copy import deepcopy
import asyncio
import json
import unittest
from unittest.mock import Mock

from scripts.gm_s076_collection import RecoveryCollections
from scripts.gm_s076_hosted import LIVE_SCOPE, recover
from scripts.gm_hosted_private import create_server
from scripts.gm_tools import ProviderError
from scripts.gm_workflow_sources import PAGES
from tests.test_gm_s076_recovery import CARD, CLOSE, REQUEST, fixtures, original_fetch, skill_loader


class Collections(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.store = RecoveryCollections(clock=lambda: self.now[0])
        self.reader = Mock(side_effect=AssertionError("Staged original readback must not fetch or write"))
        self.loader = Mock(side_effect=skill_loader)
        self.packet = fixtures()
        self.packet["pages"] = {url: original_fetch(page) for url, page in self.packet["pages"].items()}

    def tearDown(self):
        self.store.close()

    def call(self, payload, *, request=REQUEST, scope=LIVE_SCOPE, store=None, reader=None):
        return recover(scope, request, source_readback=payload, notion_call=reader or self.reader,
                       skill_loader=self.loader, collection_store=store or self.store)

    def start(self, **kwargs):
        result = self.call({"start_collection": True}, **kwargs)
        self.assertEqual("collecting_sources", result["status"])
        self.assertEqual(0, result["received_count"])
        return result

    def part(self, progress, packet=None):
        packet = packet or self.packet
        path = progress["next_read"]["submit_as"]
        value = {path[1]: packet["pages"][path[1]]} if path[0] == "pages" else packet[path[0]]
        return {"recovery_id": progress["recovery_id"], path[0]: deepcopy(value)}

    def finish(self, progress, *, packet=None, request=REQUEST):
        calls = 0
        while progress["status"] == "collecting_sources":
            self.assertLess(calls, 10)
            payload = self.part(progress, packet)
            progress = self.call(payload, request=request)
            self.assertEqual((0, 0, False, False), tuple(progress[key] for key in
                             ("writes", "rolls", "time_advanced", "played")))
            calls += 1
        return progress

    def test_ten_original_parts_equal_one_shot_and_partial_never_loads_skills(self):
        before = deepcopy(self.packet)
        progress = self.start()
        token = progress["recovery_id"]
        for count in range(1, 11):
            last_submission = self.part(progress)
            progress = self.call(last_submission)
            if count < 10:
                self.assertEqual("collecting_sources", progress["status"])
                self.assertEqual(count, progress["received_count"])
                self.assertFalse(progress["complete"])
                self.loader.assert_not_called()
        self.assertEqual("prepared", progress["status"], progress)
        self.assertEqual(7, sum(len(skill["files"]) for skill in progress["skills"]["skills"]))
        self.assertEqual(3, self.loader.call_count)
        self.assertEqual(progress, self.call({"recovery_id": token}))
        self.assertEqual(progress, self.call(last_submission))
        self.assertEqual(3, self.loader.call_count)
        altered = deepcopy(last_submission)
        altered["deferred"]["results"][0]["Subject"] += " changed"
        self.assertEqual("invalid_request", self.call(altered)["status"])
        self.assertEqual(before, self.packet)
        self.assertEqual(progress, self.call(self.packet))
        self.reader.assert_not_called()
        self.assertIsNone(self.store._entries[token]["packet"])

    def test_interleaved_tokens_cannot_mix_requests_or_source_packets(self):
        other_request = "Who is involved at Skyreach, and what is next? Hold the scene."
        other_packet = deepcopy(self.packet)
        other_packet["pages"][CLOSE]["text"] = other_packet["pages"][CLOSE]["text"].replace("three crates", "seven crates")
        first, second = self.start(), self.start(request=other_request)
        self.assertNotEqual(first["recovery_id"], second["recovery_id"])
        mismatch = self.call(self.part(first), request=other_request)
        self.assertEqual("recovery_token_mismatch", mismatch["error"])
        self.assertEqual("not_configured", self.call({"recovery_id": first["recovery_id"]}, scope="hosted-acceptance")["status"])
        first = self.call(self.part(first))
        second = self.call(self.part(second, other_packet), request=other_request)
        a = self.finish(first)
        b = self.finish(second, packet=other_packet, request=other_request)
        self.assertIn("three crates", a["knowledge"]["not_yet_delivered_to_arik"][0])
        self.assertIn("seven crates", b["knowledge"]["not_yet_delivered_to_arik"][0])
        self.assertEqual(6, self.loader.call_count)

    def test_collection_expiry_and_capacity_are_bounded(self):
        store = RecoveryCollections(clock=lambda: self.now[0], max_collections=2)
        try:
            first = self.start(store=store)
            self.start(store=store)
            self.assertEqual("recovery_collection_limit", self.call({"start_collection": True}, store=store)["error"])
            self.now[0] += 1201
            self.assertEqual("expired_or_unknown_recovery", self.call({"recovery_id": first["recovery_id"]}, store=store)["error"])
            self.start(store=store)
            self.assertEqual(1, len(store._entries))
        finally:
            store.close()
        self.loader.assert_not_called()

    def test_byte_limit_rejects_part_without_retaining_it(self):
        store = RecoveryCollections(clock=lambda: self.now[0], max_bytes=64)
        try:
            progress = self.start(store=store)
            failed = self.call(self.part(progress), store=store)
            self.assertEqual("recovery_byte_limit", failed["error"])
            self.assertEqual(0, failed["received_count"])
            self.assertLessEqual(failed["source_bytes"], 64)
            self.assertEqual(["pages", PAGES["campaign_router"]], failed["repair_required"]["repairs"][0]["readback_path"])
        finally:
            store.close()

    def test_malformed_original_has_safe_shape_diagnostics_and_one_item_retry(self):
        progress = self.start()
        secret = "PRIVATE_BODY_MUST_NOT_APPEAR"
        payload = self.part(progress)
        payload["pages"][PAGES["campaign_router"]] = {"content": [{"type": "text", "text": secret}]}
        failed = self.call(payload)
        self.assertEqual("collecting_sources", failed["status"])
        self.assertEqual(0, failed["received_count"])
        self.assertNotIn(secret, json.dumps(failed))
        repair = failed["repair_required"]["repairs"][0]
        self.assertEqual(PAGES["campaign_router"], repair["source_url"])
        self.assertEqual("JSONDecodeError", repair["diagnostics"]["error_class"])
        self.assertEqual(1, repair["diagnostics"]["json_line"])
        self.assertEqual(len(secret), repair["diagnostics"]["content_blocks"][0]["text_length"])
        self.assertIn("not only Markdown", repair["expected_shape"])
        self.assertEqual("collecting_sources", self.call(self.part(progress))["status"])

    def test_out_of_order_query_failure_keeps_all_retry_targets_consistent(self):
        progress = self.start()
        invalid = deepcopy(self.packet["triggers"])
        invalid["has_more"] = True
        failed = self.call({"recovery_id": progress["recovery_id"], "triggers": invalid})
        self.assertEqual(["triggers"], failed["next_read"]["submit_as"])
        self.assertEqual(["triggers"], failed["next_call"]["add_original_result_at"])
        self.assertEqual(["triggers"], failed["repair_required"]["repairs"][0]["readback_path"])
        self.assertEqual(0, failed["received_count"])

    def test_missing_lane_link_retries_only_that_page_and_preserves_prior_parts(self):
        progress = self.call(self.part(self.start()))
        self.assertEqual("lane_router", progress["next_read"]["role"])
        bad = self.part(progress)
        url = PAGES["lane_router"]
        bad["pages"][url]["text"] = bad["pages"][url]["text"].replace(PAGES["resume_router"], "https://example.invalid/missing")
        failed = self.call(bad)
        self.assertEqual(1, failed["received_count"])
        repair = failed["repair_required"]["repairs"][0]
        self.assertEqual(url, repair["source_url"])
        self.assertEqual("Exact-freeze resume surface", repair["locator"])
        self.assertEqual(PAGES["resume_router"], repair["required_link_target"])
        repaired = self.call(self.part(progress))
        self.assertEqual(2, repaired["received_count"])
        self.assertEqual("prepared", self.finish(repaired)["status"])

    def test_mixed_parts_constructed_excerpts_and_unlinked_pages_are_rejected(self):
        progress = self.start()
        for extra in ({"start_collection": True}, {"triggers": self.packet["triggers"]}, {"unexpected": {}}):
            payload = self.part(progress) | extra
            self.assertIn(self.call(payload)["status"], {"invalid_request", "collecting_sources"})
            self.assertEqual(0, self.call({"recovery_id": progress["recovery_id"]})["received_count"])
        excerpt = self.part(progress)
        excerpt["pages"][PAGES["campaign_router"]] = fixtures()["pages"][PAGES["campaign_router"]]
        self.assertEqual("invalid_source_part", self.call(excerpt)["error"])
        unknown = {"recovery_id": progress["recovery_id"], "pages": {CARD: self.packet["pages"][CARD]}}
        self.assertEqual("page_not_in_current_source_chain", self.call(unknown)["error"])

    def test_page_id_must_match_even_when_url_and_body_match(self):
        progress = self.start()
        for identifier in ("", "f" * 32):
            with self.subTest(identifier=identifier):
                payload = self.part(progress)
                payload["pages"][PAGES["campaign_router"]]["id"] = identifier
                payload["pages"][PAGES["campaign_router"]]["complete_section"] = True
                result = self.call(payload)
                self.assertEqual("invalid_source_part", result["error"])
                self.assertEqual(0, result["received_count"])

    def test_original_url_identifiers_and_duplicate_connector_envelopes_are_preserved(self):
        for url, doc in list(self.packet["pages"].items()):
            doc["id"] = url
            doc["url"] = url + "?pvs=204"
            self.packet["pages"][url] = {"structuredContent": doc,
                                         "content": [{"type": "text", "text": json.dumps(doc)}]}
        before = deepcopy(self.packet)
        self.assertEqual("prepared", self.finish(self.start())["status"])
        self.assertEqual(before, self.packet)

    def test_native_failure_starts_staged_collection_without_loading_skills(self):
        reader = Mock(side_effect=ProviderError("Forbidden response may include private body", status=404))
        result = self.call(None, reader=reader)
        self.assertEqual("collecting_sources", result["status"])
        self.assertEqual("campaign_router", result["next_read"]["role"])
        self.assertNotIn("private body", json.dumps(result))
        self.loader.assert_not_called()

    def test_failed_final_validation_keeps_sources_for_token_only_retry(self):
        progress = self.start()
        for _ in range(9):
            progress = self.call(self.part(progress))
        token = progress["recovery_id"]
        self.loader.side_effect = lambda **kwargs: {"complete": False, "skill": kwargs["skill"], "files": [], "errors": ["fixture missing"]}
        failed = self.call(self.part(progress))
        self.assertEqual("skill_required", failed["status"])
        self.assertEqual(token, failed["recovery_id"])
        self.assertEqual(8, len(self.store._entries[token]["packet"]["pages"]))
        self.loader.side_effect = skill_loader
        self.assertEqual("prepared", self.call({"recovery_id": token})["status"])

    def test_completed_receipt_expires_after_five_minutes(self):
        progress = self.start()
        token = progress["recovery_id"]
        self.finish(progress)
        self.now[0] += 301
        self.assertEqual("expired_or_unknown_recovery", self.call({"recovery_id": token})["error"])

    def test_registered_mcp_tool_retains_collection_across_separate_calls(self):
        server = create_server({LIVE_SCOPE: {"s076_recovery": True}}, b"synthetic-collection-fixture",
                               recovery_reader=self.reader, skill_loader=self.loader)

        async def exercise():
            tools = {tool.name: tool for tool in await server.list_tools()}
            self.assertEqual({"scope", "request", "source_readback"},
                             set(tools["route_campaign_recovery"].inputSchema["properties"]))

            async def submit(payload):
                content = await server.call_tool("route_campaign_recovery", {
                    "scope": LIVE_SCOPE, "request": REQUEST, "source_readback": payload,
                })
                if isinstance(content, tuple):
                    content = content[0]
                return json.loads(content[0].text)

            progress = await submit({"start_collection": True})
            token = progress["recovery_id"]
            for count in range(1, 11):
                progress = await submit(self.part(progress))
                if count < 10:
                    self.assertEqual(token, progress["recovery_id"])
                    self.assertEqual(count, progress["received_count"])
            self.assertEqual("prepared", progress["status"])
            self.assertEqual(progress, await submit({"recovery_id": token}))
            self.assertEqual(3, self.loader.call_count)
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
