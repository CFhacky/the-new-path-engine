"""Staged recovery uses synthetic sources and never writes campaign state."""

from copy import deepcopy
import asyncio
import hashlib
import json
import unittest
from unittest.mock import Mock

from scripts.gm_s076_collection import RecoveryCollections, REPORT_MAX_CHARACTERS, SKILL_PAGE_CHARACTERS
from scripts.gm_s076_hosted import LIVE_SCOPE, recover
from scripts.gm_hosted_private import create_server
from scripts.gm_tools import ProviderError
from scripts.gm_workflow_sources import PAGES
from tests.test_gm_s076_recovery import CARD, CLOSE, REQUEST, fixtures, original_fetch, skill_loader


def full_length_skill_loader(**kwargs):
    """Seven synthetic originals exercise the 128,882-character delivery boundary."""
    lengths = {("campaign-dispatch", "SKILL.md"): 4635,
               ("surface-campaign-master-gm", "SKILL.md"): 50205,
               ("surface-campaign-master-gm", "references/arc-arik-north.md"): 10617,
               ("surface-campaign-master-gm", "references/voice-corrections.md"): 13531,
               ("surface-campaign-master-gm", "references/prose-gold-standard.md"): 9943,
               ("surface-campaign-master-gm", "references/continuation-discipline.md"): 5343,
               ("campaign-session-protocol", "SKILL.md"): 34608}
    result = skill_loader(**kwargs)
    for file in result["files"]:
        target = lengths[(kwargs["skill"], file["path"])]
        file["content"] = (file["content"] + "Synthetic operative instruction: preserve agency, \u03b1\u03b2\u03b3.\n" * target)[:target]
        raw = file["content"].encode()
        file["sha256"] = hashlib.sha256(raw).hexdigest()
        file["git_blob_sha"] = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw,
                                            usedforsecurity=False).hexdigest()
    return result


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

    def canonical(self, token, **kwargs):
        return self.call({"recovery_id": token, "read_full_prepared": True}, **kwargs)

    def part(self, progress, packet=None):
        packet = packet or self.packet
        path = progress["next_read"]["submit_as"]
        value = {path[1]: packet["pages"][path[1]]} if path[0] == "pages" else packet[path[0]]
        return {"recovery_id": progress["recovery_id"], path[0]: deepcopy(value)}

    def batch(self, progress, packet=None, tasks=None):
        packet = packet or self.packet
        payload = {"recovery_id": progress["recovery_id"]}
        for task in tasks or progress["next_reads"]:
            path = task["submit_as"]
            if path[0] == "pages":
                payload.setdefault("pages", {})[path[1]] = deepcopy(packet["pages"][path[1]])
            else:
                payload[path[0]] = deepcopy(packet[path[0]])
        return payload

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
        canonical = self.canonical(token)
        self.assertEqual(7, sum(len(skill["files"]) for skill in canonical["skills"]["skills"]))
        self.assertEqual(canonical["receipt_sha256"], progress["prepared_receipt_sha256"])
        self.assertTrue(progress["workflow_complete"])
        self.assertEqual(3, self.loader.call_count)
        self.assertEqual(canonical["receipt_sha256"], self.call({"recovery_id": token})["prepared_receipt_sha256"])
        self.assertEqual(self.call({"recovery_id": token}), self.call(last_submission))
        self.assertEqual(3, self.loader.call_count)
        altered = deepcopy(last_submission)
        altered["deferred"]["results"][0]["Subject"] += " changed"
        self.assertEqual("invalid_request", self.call(altered)["status"])
        self.assertEqual(before, self.packet)
        self.assertEqual(canonical, self.call(self.packet))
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
        self.assertIn("three crates", a["report"]["knowledge"]["not_yet_delivered_to_arik"][0])
        self.assertIn("seven crates", b["report"]["knowledge"]["not_yet_delivered_to_arik"][0])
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

    def test_unknown_fields_constructed_excerpts_and_unlinked_pages_are_rejected(self):
        progress = self.start()
        for extra in ({"start_collection": True}, {"unexpected": {}}):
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
        for identifier in (None, "", "f" * 32):
            with self.subTest(identifier=identifier):
                payload = self.part(progress)
                payload["pages"][PAGES["campaign_router"]]["id"] = identifier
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

    def test_missing_id_originals_finish_in_five_atomic_batches_and_equal_one_shot(self):
        for url, doc in self.packet["pages"].items():
            doc.pop("id")
            doc["url"] = url + "?pvs=204"
        before = deepcopy(self.packet)
        progress = self.start()
        token = progress["recovery_id"]
        for index in range(5):
            self.assertEqual(2, len(progress["next_reads"]))
            last = self.batch(progress)
            progress = self.call(last)
            if index < 4:
                self.assertTrue(progress["batch_committed"])
                self.assertEqual((index + 1) * 2, progress["received_count"])
                self.loader.assert_not_called()
        self.assertEqual("prepared", progress["status"])
        self.assertEqual(before, self.packet)
        self.assertEqual(self.call({"recovery_id": token}), self.call(last))
        self.assertEqual(progress["prepared_receipt_sha256"], self.canonical(token)["receipt_sha256"])
        self.assertEqual(self.canonical(token), self.call(self.packet))
        self.reader.assert_not_called()

    def test_invalid_second_page_rolls_back_entire_batch_and_targets_actual_failure(self):
        progress = self.call(self.part(self.start()))
        token = progress["recovery_id"]
        before = deepcopy(self.store._entries[token]["packet"])
        payload = self.batch(progress)
        second_url = progress["next_reads"][1]["url"]
        payload["pages"][second_url]["text"] = "PRIVATE_BAD_BODY_DO_NOT_ECHO"
        failed = self.call(payload)
        self.assertFalse(failed["batch_committed"])
        self.assertEqual(2, failed["failed_part_index"])
        self.assertEqual(second_url, failed["repair_required"]["repairs"][0]["source_url"])
        self.assertEqual(before, self.store._entries[token]["packet"])
        self.assertEqual(1, failed["received_count"])
        self.assertNotIn("PRIVATE_BAD_BODY", json.dumps(failed))
        self.assertIn("none of its parts", failed["repair_required"]["preserve"])
        repaired = self.call(self.batch(progress))
        self.assertEqual(3, repaired["received_count"])

    def test_batch_count_character_byte_and_duplicate_page_bounds(self):
        progress = self.start()
        too_many = self.batch(progress, tasks=progress["remaining_reads"][:4])
        self.assertEqual("batch_part_limit", self.call(too_many)["error"])
        duplicate = self.part(progress)
        url = progress["next_read"]["url"]
        duplicate["pages"][url + "?pvs=204"] = deepcopy(duplicate["pages"][url])
        self.assertEqual("duplicate_page_in_batch", self.call(duplicate)["error"])
        for padding in ("x" * 100_001, "\U0001f600" * 33_000):
            oversized = self.part(progress)
            oversized["pages"][url]["text"] += padding
            failed = self.call(oversized)
            self.assertEqual("batch_size_limit", failed["error"])
            self.assertFalse(failed["batch_committed"])
            self.assertEqual(0, failed["received_count"])
            self.assertIn("Split this batch", failed["next_step"])
            self.assertIn("Do not refetch", failed["next_step"])

    def test_final_query_batch_requires_both_complete_results_before_preparation(self):
        progress = self.start()
        for _ in range(4):
            progress = self.call(self.batch(progress))
        self.assertEqual(8, progress["received_count"])
        for task in progress["next_reads"]:
            self.assertEqual("query_data_sources", task["tool"])
            self.assertEqual({"data"}, set(task["tool_arguments"]))
            self.assertEqual({"mode", "query", "params", "data_source_urls"}, set(task["tool_arguments"]["data"]))
            self.assertIn("Await its completed result", task["read"])
        invalid = self.batch(progress)
        invalid["deferred"]["has_more"] = True
        failed = self.call(invalid)
        self.assertFalse(failed["batch_committed"])
        self.assertEqual(8, failed["received_count"])
        self.assertEqual(["deferred"], failed["next_call"]["add_original_result_at"])
        self.assertEqual(2, failed["failed_part_index"])
        self.loader.assert_not_called()
        self.assertEqual("prepared", self.call(self.batch(progress))["status"])

    def test_empty_page_map_with_complete_text_only_queries_prepares_but_empty_only_fails(self):
        progress = self.start()
        token = progress["recovery_id"]
        empty = self.call({"recovery_id": token, "pages": {}})
        self.assertEqual("original_page_map_required", empty["error"])
        self.assertEqual(0, empty["received_count"])
        for _ in range(4):
            progress = self.call(self.batch(progress))
        incomplete = self.call({"recovery_id": token, "pages": {}, "triggers": None})
        self.assertFalse(incomplete["batch_committed"])
        self.assertEqual(8, incomplete["received_count"])
        submission = {"recovery_id": token, "pages": {},
                      **{field: {"text": json.dumps(self.packet[field], ensure_ascii=False)}
                         for field in ("triggers", "deferred")}}
        before = deepcopy(submission)
        result = self.call(submission)
        self.assertEqual("prepared", result["status"])
        self.assertEqual(before, submission)
        self.assertEqual(result["prepared_receipt_sha256"], self.canonical(token)["receipt_sha256"])
        self.assertEqual(self.canonical(token), self.call(self.packet))

    def test_safe_last_error_survives_poll_then_clears_on_commit_and_expiry(self):
        progress = self.start()
        token = progress["recovery_id"]
        bad = self.part(progress)
        bad["pages"][PAGES["campaign_router"]] = {"content": [{"type": "text", "text": "PRIVATE_RAW_NOT_RETAINED"}]}
        failed = self.call(bad)
        saved = failed["last_error"]
        self.assertEqual(PAGES["campaign_router"], saved["source_url"])
        self.assertLessEqual(len(json.dumps(saved).encode()), 8192)
        self.assertNotIn("PRIVATE_RAW_NOT_RETAINED", json.dumps(saved))
        polled = self.call({"recovery_id": token})
        self.assertEqual(saved, polled["last_error"])
        self.assertEqual(0, polled["received_count"])
        self.assertEqual(progress["remaining_reads"], polled["remaining_reads"])
        denied = self.call({"recovery_id": token}, request=REQUEST + " Another wording.")
        self.assertNotIn("last_error", denied)
        accepted = self.call(self.batch(progress))
        self.assertNotIn("last_error", accepted)
        self.assertIsNone(self.store._entries[token]["last_error"])
        self.call(bad)
        entry = self.store._entries[token]
        self.assertIsNotNone(entry["last_error"])
        self.now[0] += 1201
        self.call({"recovery_id": token})
        self.assertIsNone(entry["last_error"])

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

    def test_completed_receipt_expires_after_ten_minutes(self):
        progress = self.start()
        token = progress["recovery_id"]
        self.finish(progress)
        self.now[0] += 601
        self.assertEqual("expired_or_unknown_recovery", self.call({"recovery_id": token})["error"])

    def test_bounded_skill_pages_reconstruct_seven_files_and_track_actual_coverage(self):
        self.loader.side_effect = full_length_skill_loader
        progress = self.start()
        token = progress["recovery_id"]
        self.assertEqual({"recovery_id": token},
                         progress["after_prepared"]["arguments"]["source_readback"])
        for _ in range(5):
            progress = self.call(self.batch(progress))
        self.assertEqual("reading_skills", progress["status"])
        self.assertFalse(progress["workflow_complete"])
        self.assertNotIn("report", progress)
        self.assertEqual((0, 18000, 18000), (progress["cursor"], progress["end_cursor"], progress["next_cursor"]))
        prepared = self.canonical(token)
        entry = self.store._entries[token]
        canonical_bytes = entry["result"]
        expires = entry["expires"]
        expected = {file["url"]: file for skill in prepared["skills"]["skills"] for file in skill["files"]}
        self.assertEqual(7, len(expected))
        total = sum(len(file["content"]) for file in expected.values())
        self.assertEqual(128882, total)
        slices = {url: {} for url in expected}
        response = progress
        emissions = 0
        while True:
            emissions += 1
            self.assertLessEqual(response["characters"], SKILL_PAGE_CHARACTERS)
            self.assertEqual(prepared["receipt_sha256"], response["prepared_receipt_sha256"])
            self.assertEqual((0, 0, False, False), tuple(response[key] for key in
                             ("writes", "rolls", "time_advanced", "played")))
            for segment in response["segments"]:
                self.assertEqual(segment["end_offset"] - segment["start_offset"], len(segment["content"]))
                self.assertEqual(expected[segment["url"]]["sha256"], segment["sha256"])
                slices[segment["url"]][segment["start_offset"]] = segment["content"]
            if response["next_cursor"] is None:
                break
            self.assertEqual("reading_skills", response["status"])
            self.assertNotIn("report", response)
            self.assertFalse(response["workflow_complete"])
            next_call = response["next_call"]["arguments"]
            self.assertEqual((LIVE_SCOPE, REQUEST), (next_call["scope"], next_call["request"]))
            response = self.call(next_call["source_readback"])
        self.assertEqual(8, emissions)
        self.assertEqual("prepared", response["status"])
        self.assertTrue(response["workflow_complete"])
        self.assertTrue(response["all_text_delivered"])
        self.assertEqual(total, response["delivered_characters"])
        self.assertIsNone(response["next_call"])
        report = response["report"]
        self.assertEqual(prepared["npc_roles"], report["npc_roles"])
        self.assertEqual(prepared["freeze"], report["freeze"])
        self.assertEqual(prepared["knowledge"]["arik_knows"], report["knowledge"]["arik_knows"])
        self.assertFalse(report["skill_delivery"]["host_read_or_application_verified"])
        self.assertTrue(all("content" not in file for file in report["skill_manifest"]))
        self.assertLessEqual(len(json.dumps(report, ensure_ascii=False, separators=(",", ":"))), REPORT_MAX_CHARACTERS)
        for url, offsets in slices.items():
            rebuilt = "".join(value for _, value in sorted(offsets.items()))
            self.assertEqual(expected[url]["content"], rebuilt)
            self.assertEqual(expected[url]["sha256"], hashlib.sha256(rebuilt.encode()).hexdigest())
        self.assertEqual(canonical_bytes, entry["result"])
        self.assertEqual(expires, entry["expires"])
        self.assertEqual(prepared, self.canonical(token))
        self.assertEqual(3, self.loader.call_count)
        self.reader.assert_not_called()

    def test_pending_report_poll_and_out_of_order_reads_cannot_skip_instruction_delivery(self):
        self.loader.side_effect = full_length_skill_loader
        progress = self.start()
        token = progress["recovery_id"]
        first = self.finish(progress)
        self.assertEqual("reading_skills", first["status"])
        tail = self.call({"recovery_id": token, "skill_cursor": 126000})
        self.assertEqual("reading_skills", tail["status"])
        self.assertFalse(tail["workflow_complete"])
        self.assertEqual(18000, tail["next_cursor"])
        self.assertEqual(20882, tail["delivered_characters"])
        self.assertNotIn("report", tail)
        self.assertEqual(tail, self.call({"recovery_id": token, "skill_cursor": 126000}))
        final = self.call({"recovery_id": token, "read_prepared_report": True})
        self.assertEqual(18000, final["cursor"])
        self.assertEqual("reading_skills", final["status"])
        self.assertFalse(final["workflow_complete"])
        self.assertNotIn("report", final)
        while final["next_call"]:
            final = self.call(final["next_call"]["arguments"]["source_readback"])
        self.assertEqual("prepared", final["status"])
        self.assertTrue(final["all_text_delivered"])
        self.assertEqual(128882, final["delivered_characters"])
        self.assertIn("report", final)
        self.assertEqual(3, self.loader.call_count)

        second = self.start()
        token2 = second["recovery_id"]
        self.finish(second)
        continued = self.call({"recovery_id": token2})
        self.assertEqual("reading_skills", continued["status"])
        self.assertEqual(18000, continued["cursor"])
        self.assertNotIn("report", continued)

    def test_prepared_read_controls_preserve_scope_cursor_and_expiry_boundaries(self):
        progress = self.start()
        token = progress["recovery_id"]
        self.assertEqual("prepared_report_not_ready", self.call({"recovery_id": token, "skill_cursor": 0})["error"])
        # Completion near the initial deadline cannot create another ten minutes.
        self.now[0] += 1190
        prepared = self.finish(progress)
        entry = self.store._entries[token]
        original = entry["result"]
        for cursor in (True, False, -1, 1, 0.5, "0", None, 10**9):
            self.assertEqual("invalid_skill_cursor", self.call({"recovery_id": token, "skill_cursor": cursor})["error"])
        for payload in ({"recovery_id": token, "read_prepared_report": False},
                        {"recovery_id": token, "read_prepared_report": True, "skill_cursor": 0},
                        {"recovery_id": token, "read_full_prepared": False},
                        {"recovery_id": token, "read_full_prepared": True, "skill_cursor": 0}):
            self.assertEqual("invalid_prepared_read", self.call(payload)["error"])
        self.assertEqual("not_configured", self.call({"recovery_id": token, "skill_cursor": 0}, scope="hosted-acceptance")["status"])
        self.assertEqual("recovery_token_mismatch", self.call({"recovery_id": token, "skill_cursor": 0},
                                                             request=REQUEST + " Changed.")["error"])
        self.assertEqual({0}, entry["delivered_pages"])
        self.assertEqual(original, entry["result"])
        self.assertEqual(prepared["prepared_receipt_sha256"], self.canonical(token)["receipt_sha256"])
        self.now[0] += 11
        self.assertEqual("expired_or_unknown_recovery", self.call({"recovery_id": token, "read_prepared_report": True})["error"])
        self.assertIsNone(entry["result"])
        self.assertEqual(set(), entry["delivered_pages"])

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
            self.assertEqual(progress["prepared_receipt_sha256"],
                             (await submit({"recovery_id": token, "read_full_prepared": True}))["receipt_sha256"])
            self.assertTrue((await submit({"recovery_id": token}))["workflow_complete"])
            self.assertEqual(3, self.loader.call_count)
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
