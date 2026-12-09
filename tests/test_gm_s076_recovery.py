"""S076 routing with synthetic text in the real Notion connector envelopes.

No campaign fetch, record, roll, or clock mutation is used by these tests.
"""

import asyncio
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from scripts.gm_evidence import TRIGGERS, TRIGGER_URL
from scripts.deferred_dice import DD_SOURCE
from scripts.gm_hosted_private import create_server, scoped_config
from scripts.gm_notion import page_text
from scripts.gm_s076_hosted import LIVE_SCOPE, TOOL_NAME, read_only_notion, recover
from scripts.gm_s076_sources import read_s076_project_sources, required_s076_project_reads
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_workflow_sources import PAGES, notion


CARD, BOOT, CLOSE = (notion(str(index) * 32) for index in (1, 2, 3))
TRIGGER, WAITING, FUTURE = (notion(str(index) * 32) for index in (4, 5, 6))
REQUEST = "Recover Arik's held Skyreach checkpoint and the next beat."


def excerpt(url, title, text):
    return {"url": url, "title": title, "text": text, "complete_section": True}


def fixtures():
    """Page addresses are routing locators; every fact here is synthetic."""
    pages = {
        PAGES["campaign_router"]: excerpt(PAGES["campaign_router"], "Campaign Router", (
            f'## The New Path\n[Campaign Lane Router]({PAGES["lane_router"]})\n')),
        PAGES["lane_router"]: excerpt(PAGES["lane_router"], "Campaign Lane Router", (
            f'[Trigger Register]({TRIGGER_URL})\n'
            'S076 — Hell Day 7 — Skyreach.\n'
            'Add the lane to Fired in lanes and a line to Fired log. '
            'Fired In and Fired At (in-world) are legacy fields: never write them (R11).\n'
            '| Span / ROC | S081 belongs to a later isolated lane; the main freeze is unchanged. |\n'
            f'## Exact-freeze resume surface\n[Campaign Resume Router]({PAGES["resume_router"]})\n')),
        PAGES["resume_router"]: excerpt(PAGES["resume_router"], "Campaign Resume Router", (
            f'## Current lanes\n<page url="{CARD}">Arik — Avernus, Day 7 Hammer 1495 DR</page>\n')),
        CARD: excerpt(CARD, "Arik — Avernus, Day 7 Hammer 1495 DR", (
            'EXACT LIVE FREEZE: Synthetic team inbound and not yet landed; the recovery boundary is unplayed.\n'
            f'Snapshot authority: [ARIK — POST-S076 RECOVERY BOOT]({BOOT}) + '
            f'[ARIK SESSION S076 — RECOVERED CANON CLOSE]({CLOSE})\n'
            'Do not rerun Phase 0. Do not advance the date.\n')),
        BOOT: excerpt(BOOT, "ARIK — POST-S076 RECOVERY BOOT", (
            '## 1. Exact scene boundary\nThe synthetic team is inbound and not yet landed.\n'
            '## 2. Mode A — Continue S076 before formal close\nDo not rerun Phase 0. Do not advance the date.\n'
            '## 5. First scene requirements\nShow a physical landing before evidence is delivered.\n'
            'Keep the player free to interrupt.\n'
            '## 6. Prohibitions\nNo automatic landing, debrief or knowledge transfer.\n')),
        CLOSE: excerpt(CLOSE, "ARIK SESSION S076 — RECOVERED CANON CLOSE", (
            '## 4. Played events\n### The synthetic count\nThe scout counted three crates.\n'
            '## 5. Bound mechanical results\nNo recovery check was rolled.\n'
            '## 6. Character, NPC, and organization deltas\n### Test scout\nTest scout holds the tally.\n'
            '## 7. Knowledge and dramatic-irony state at the stop\n'
            '### Arik knows\nThe team was sent out.\n'
            '### Arik does not yet know in played text\nThe tally lists three crates.\n'
            '### Test scout witnessed\nThe scout saw the three crates.\n'
            '## 8. Threat and clock deltas\nThe inspection remains held.\n'
            '## 11. Exact next opening state\nDay 7 Hammer 1495 DR, midday Hell-cycle; '
            'the team is inbound and not yet landed; no debrief has occurred.\n')),
        PAGES["knowledge_propagation"]: excerpt(PAGES["knowledge_propagation"], "Knowledge Propagation", (
            '## PURPOSE\nKeep each actor within their own established information.\n'
            '## WHEN TO CREATE A PROPAGATION ENTRY\nAfter a played delivery.\n'
            '## HOW TO READ (Session Open Protocol)\nRead current dated evidence.\n')),
    }
    storage = ['## When any agent keeps a campaign record', 'Use the existing native destination.',
               '## Standing rule for all interacting agents', 'References do not apply an effect twice.',
               '## Which record receives this information?', '| What changed | Destination and native shape |',
               '| --- | --- |']
    for role in ("session_logs", "session_prose", "canon_change_log", "handoff_format",
                 "shared_close_register", "knowledge_propagation", "triggers"):
        storage.append(f'| {role} | <mention url="{PAGES[role]}">{role}</mention> preserves its native fields. |')
    storage += ['## Copyable ordinary GM record', 'Preserve the original controlling record.',
                '```markdown', '## Scope and source', 'Record ID: [existing ID]',
                '## Confirmed in play', '- None', '## Pending and proposed', '- None',
                '## Authority and corrections', 'Effect receipt: None', '```',
                '## Before creating, updating or consuming a record', 'Read the current lane first.']
    pages[PAGES["recordkeeping"]] = excerpt(PAGES["recordkeeping"], "Campaign Recordkeeping Standard", '\n'.join(storage))
    trigger = {
        "url": TRIGGER, "id": 1, "Trigger": "Synthetic team lands — debrief", "Status": "Armed",
        "Arc": json.dumps(["Arik–Hell"]), "Clock": "Hell Day", "Check At": json.dumps(["On event"]),
        "Earliest": None, "Fires When": "The synthetic team lands", "Roll": None, "Backstop": None,
        "Backstop Date": None, "Fired in lanes": "[]", "Fired log": None, "Then": "Hold a debrief",
        "Gated By": "[]", "Unlocks": "[]", "Kind": "Event", "Source": CLOSE,
    }
    waiting = {"url": WAITING, "Subject": "Arik — synthetic quiet-study clock", "Status": "Waiting",
               "Trigger Condition": "When the declared study starts", "Roll Type": "fixture-only",
               "Result": None, "Session Resolved": None, "Related Event": None, "Related NPC": "Test scout"}
    return {"pages": pages,
            "triggers": {"results": [trigger], "data_source_ids": [TRIGGERS], "has_more": False},
            "deferred": {"results": [waiting], "data_source_ids": [DD_SOURCE], "has_more": False}}


def skill_loader(**request):
    skill = request["skill"]
    paths = ["SKILL.md"]
    if request.get("arc"):
        paths.extend(("references/arc-" + request["arc"] + ".md", "references/voice-corrections.md",
                      "references/prose-gold-standard.md", "references/continuation-discipline.md"))
    files = []
    for path in paths:
        raw = f'# {skill}\nSynthetic operative instruction for {path}: preserve the held checkpoint.\n'
        blob = raw.encode()
        files.append({"path": path, "url": f'https://github.com/example/fixtures/blob/{"a" * 40}/{skill}/{path}',
                      "content": raw, "sha256": hashlib.sha256(blob).hexdigest(),
                      "git_blob_sha": hashlib.sha1(b"blob " + str(len(blob)).encode() + b"\0" + blob,
                                                   usedforsecurity=False).hexdigest()})
    return {"complete": True, "skill": skill, "revision": "a" * 40, "files": files, "errors": []}


def original_fetch(page):
    identifier = page["url"].rsplit("/", 1)[1]
    return {"id": identifier, "url": page["url"], "title": page["title"],
            "page_last_edited_at": "2026-01-01T00:00:00Z", "metadata": {"truncated": False},
            "text": f'<page url="{page["url"]}"><content>\n{page["text"]}\n</content></page>'}


class Recovery(unittest.TestCase):
    def setUp(self):
        self.packet = fixtures()
        self.reader = Mock(side_effect=AssertionError("The supplied connector readback must not fetch or write"))
        self.loader = Mock(side_effect=skill_loader)

    def run_route(self, packet=None, **kwargs):
        return recover(LIVE_SCOPE, REQUEST, source_readback=self.packet if packet is None else packet,
                       notion_call=self.reader, skill_loader=self.loader, **kwargs)

    def test_prepared_reads_actual_skill_instructions_and_preserves_frozen_state(self):
        before = deepcopy(self.packet)
        result = self.run_route()
        self.assertEqual("prepared", result["status"], result)
        self.assertEqual(self.packet, before)
        self.reader.assert_not_called()
        self.assertEqual([call.kwargs["skill"] for call in self.loader.call_args_list],
                         ["campaign-dispatch", "surface-campaign-master-gm", "campaign-session-protocol"])
        self.assertEqual("arik-north", self.loader.call_args_list[1].kwargs["arc"])
        for skill in result["skills"]["skills"]:
            for file in skill["files"]:
                self.assertIn("Synthetic operative instruction", file["content"])
                self.assertEqual(hashlib.sha256(file["content"].encode()).hexdigest(), file["sha256"])
                self.assertEqual(40, len(file["git_blob_sha"]))
        self.assertEqual((0, 0, False, False), tuple(result[key] for key in ("writes", "rolls", "time_advanced", "played")))
        self.assertFalse(result["trigger_report"]["execute_authority"])
        self.assertEqual(1, result["trigger_report"]["counts"]["eligible_in_lane"])
        self.assertEqual(result["trigger_report"]["counts"]["eligible_in_lane"],
                         result["trigger_report"]["counts"]["may_fire"])
        self.assertIn("Keep the player free to interrupt.", result["first_scene_requirements"]["entries"])
        self.assertIsNone(result["knowledge"]["disclosure_audit"]["player_safe_draft"])
        self.assertEqual(["The team was sent out."], result["knowledge"]["arik_knows"])
        self.assertEqual(["The tally lists three crates."], result["knowledge"]["not_yet_delivered_to_arik"])
        self.assertEqual("Test scout", result["npc_roles"][0]["actor"])
        self.assertEqual("The synthetic count", result["events_played"][0]["heading"])
        expected = evidence_digest({key: value for key, value in result.items() if key != "receipt_sha256"})
        self.assertEqual(expected, result["receipt_sha256"])

    def test_actual_connector_fetch_and_wrapped_sql_envelopes(self):
        self.packet["pages"] = {url: {"content": [{"type": "text", "text": json.dumps(original_fetch(page))}]}
                                for url, page in self.packet["pages"].items()}
        self.packet["triggers"] = {"structuredContent": self.packet["triggers"]}
        self.packet["deferred"] = {"content": [{"type": "text", "text": json.dumps(self.packet["deferred"])}]}
        before = deepcopy(self.packet)
        result = self.run_route()
        self.assertEqual("prepared", result["status"], result)
        self.assertEqual(before, self.packet)
        self.assertEqual("project_notion_readback", result["evidence_input"])
        self.assertIn("Project Notion original readback", result["source_methods"])
        files = [file for skill in result["skills"]["skills"] for file in skill["files"]]
        self.assertEqual(7, len(files))
        self.assertTrue(all(file["content"] for file in files))
        self.assertNotIn("repair_required", result)
        self.reader.assert_not_called()

    def test_exact_text_only_sql_envelopes_preserve_complete_results(self):
        baseline = self.run_route()
        for field in ("triggers", "deferred"):
            self.packet[field] = {"text": json.dumps(self.packet[field], ensure_ascii=False)}
        before = deepcopy(self.packet)
        self.assertEqual(baseline, self.run_route())
        self.assertEqual(before, self.packet)

    def test_text_only_sql_requires_whole_object_and_original_completeness_fields(self):
        for field in ("triggers", "deferred"):
            original = self.packet[field]
            missing_ids = {key: value for key, value in original.items() if key != "data_source_ids"}
            variants = ["{", json.dumps(original) + " trailing prose", "```json\n" + json.dumps(original) + "\n```",
                        json.dumps("Not a result object"), json.dumps([]), json.dumps(missing_ids),
                        json.dumps(original | {"has_more": True}), json.dumps(original | {"data_source_ids": ["f" * 32]}),
                        json.dumps(original | {"isError": True}), json.dumps({"text": json.dumps(original)})]
            for text in variants:
                with self.subTest(field=field, variant=text[:30]):
                    packet = deepcopy(self.packet)
                    packet[field] = {"text": text}
                    self.assertEqual("source_required", self.run_route(packet)["status"])

    def test_direct_markdown_api_shape(self):
        self.packet["pages"] = {url: {"id": url.rsplit("/", 1)[1], "url": url, "title": page["title"],
                                      "markdown": page["text"], "truncated": False, "unknown_block_ids": []}
                                for url, page in self.packet["pages"].items()}
        self.assertEqual("prepared", self.run_route()["status"])

    def test_original_connector_url_identifier_is_normalized_without_rewriting_input(self):
        for url, page in list(self.packet["pages"].items()):
            doc = original_fetch(page)
            doc["id"] = url
            doc["url"] = url + "?pvs=204"
            self.packet["pages"][url] = {"structuredContent": doc,
                                         "content": [{"type": "text", "text": json.dumps(doc)}]}
        before = deepcopy(self.packet)
        result = self.run_route()
        self.assertEqual("prepared", result["status"], result)
        self.assertEqual(before, self.packet)
        self.packet["pages"][PAGES["campaign_router"]]["structuredContent"]["id"] = FUTURE
        self.assertEqual("source_required", self.run_route()["status"])

    def test_original_fetch_without_id_binds_outer_and_embedded_page_urls(self):
        for url, page in list(self.packet["pages"].items()):
            doc = original_fetch(page)
            doc.pop("id")
            doc["url"] = url + "?pvs=204"
            self.packet["pages"][url] = doc
        before = deepcopy(self.packet)
        self.assertEqual("prepared", self.run_route()["status"])
        self.assertEqual(before, self.packet)
        for change in ({"id": None}, {"id": ""}, {"url": FUTURE},
                       {"metadata": None}, {"markdown": "Unbound body"}):
            packet = deepcopy(before)
            packet["pages"][PAGES["campaign_router"]].update(change)
            self.assertEqual("source_required", self.run_route(packet)["status"])
        packet = deepcopy(before)
        page = packet["pages"][PAGES["campaign_router"]]
        page["text"] = page["text"].replace(PAGES["campaign_router"], FUTURE)
        self.assertEqual("source_required", self.run_route(packet)["status"])

    def test_missing_chain_link_cannot_be_replaced_by_outer_map_key(self):
        for role, target in (("campaign_router", PAGES["lane_router"]), ("lane_router", PAGES["resume_router"])):
            with self.subTest(role=role):
                packet = fixtures()
                packet["pages"][PAGES[role]]["text"] = packet["pages"][PAGES[role]]["text"].replace(target, "https://example.invalid/wrong")
                result = self.run_route(packet)
                self.assertEqual("source_required", result["status"])
                self.assertIn("required_live_reads", result)
                expected = evidence_digest({key: value for key, value in result.items() if key != "receipt_sha256"})
                self.assertEqual(expected, result["receipt_sha256"])

    def test_missing_resume_link_identifies_one_page_to_repair_and_retry_without_losing_other_sources(self):
        lane_url = PAGES["lane_router"]
        original = original_fetch(self.packet["pages"][lane_url])
        self.packet["pages"][lane_url]["text"] = self.packet["pages"][lane_url]["text"].split(
            "## Exact-freeze resume surface", 1)[0]
        damaged = deepcopy(self.packet)
        result = self.run_route()
        self.assertEqual("source_required", result["status"])
        self.assertEqual(damaged, self.packet)
        self.loader.assert_not_called()
        self.reader.assert_not_called()
        repair = result["repair_required"]
        self.assertEqual({"tool": TOOL_NAME, "scope": LIVE_SCOPE, "request": REQUEST, "same_turn": True},
                         repair["retry"])
        self.assertEqual(1, len(repair["repairs"]))
        target = repair["repairs"][0]
        self.assertEqual("lane_router", target["source_role"])
        self.assertEqual(lane_url, target["source_url"])
        self.assertEqual("Exact-freeze resume surface", target["locator"])
        self.assertEqual(PAGES["resume_router"], target["required_link_target"])
        self.assertEqual(["pages", lane_url], target["readback_path"])
        self.assertEqual("replace_page_with_original_fetch", target["action"])
        self.assertIn("do not manufacture", target["instruction"])
        self.assertEqual(target, result["errors"][0]["repair"])

        # Follow the returned repair instruction: replace only the named entry
        # with the actual connector fetch; preserve every other page and SQL reply.
        section, url = target["readback_path"]
        self.packet[section][url] = original
        repaired = self.run_route()
        self.assertEqual("prepared", repaired["status"], repaired)
        self.assertNotIn("repair_required", repaired)
        self.assertEqual(damaged["triggers"], self.packet["triggers"])
        self.assertEqual(damaged["deferred"], self.packet["deferred"])
        self.assertEqual({key: value for key, value in damaged["pages"].items() if key != lane_url},
                         {key: value for key, value in self.packet["pages"].items() if key != lane_url})
        self.assertEqual(7, sum(len(skill["files"]) for skill in repaired["skills"]["skills"]))
        self.assertEqual((0, 0, False, False), tuple(repaired[key] for key in
                                                  ("writes", "rolls", "time_advanced", "played")))
        self.reader.assert_not_called()

    def test_partial_or_wrong_sql_source_is_never_accepted(self):
        for field in ("triggers", "deferred"):
            for change in ({"has_more": True}, {"data_source_ids": ["7" * 32]}):
                with self.subTest(field=field, change=change):
                    packet = fixtures()
                    packet[field].update(change)
                    self.assertEqual("source_required", self.run_route(packet)["status"])

    def test_malformed_deferred_status_fails_closed(self):
        self.packet["deferred"]["results"][0]["Status"] = 3
        self.assertEqual("source_required", self.run_route()["status"])

    def test_error_truncated_and_mismatched_page_replies_are_not_authority(self):
        for change in ({"isError": True}, {"metadata": {"truncated": True}}, {"url": FUTURE}):
            with self.subTest(change=change):
                packet = fixtures()
                packet["pages"][CARD].update(change)
                self.assertEqual("source_required", self.run_route(packet)["status"])

    def test_later_s081_resolution_is_context_only_without_its_mechanical_result(self):
        future = deepcopy(self.packet["deferred"]["results"][0])
        future.update(url=FUTURE, Subject="Arik synthetic fatigue (S081)", Status="Resolved",
                      Result="LATER_FATIGUE_MUST_NOT_APPLY", **{"Session Resolved": "Ruled before S082"})
        self.packet["deferred"]["results"].append(future)
        result = self.run_route()
        self.assertEqual("prepared", result["status"])
        self.assertEqual(1, len(result["deferred_dice"]))
        self.assertEqual("later_checkpoint", result["deferred_context_only"][0]["reason"])
        self.assertFalse(result["deferred_context_only"][0]["result_applies"])
        self.assertNotIn("LATER_FATIGUE_MUST_NOT_APPLY", json.dumps(result))

    def test_other_lane_trigger_is_counted_but_not_exposed_as_actionable(self):
        row = deepcopy(self.packet["triggers"]["results"][0])
        row.update(url=FUTURE, id=2, Trigger="OTHER_LANE_TRIGGER", Arc='["Arik"]', Clock="DR date")
        self.packet["triggers"]["results"].append(row)
        result = self.run_route()
        self.assertEqual(1, result["trigger_report"]["counts"]["context_only"])
        self.assertNotIn("OTHER_LANE_TRIGGER", json.dumps(result["trigger_report"]))

    def test_storage_routes_and_newer_native_field_override_are_sourced(self):
        result = self.run_route()
        storage = result["storage_routes"]
        self.assertEqual(PAGES["recordkeeping"], storage["authority"])
        self.assertFalse(storage["writes_authorized"])
        self.assertEqual(["Fired in lanes", "Fired log"], storage["trigger_field_override"]["native_fields"])
        self.assertEqual(["Fired In", "Fired At (in-world)"], storage["trigger_field_override"]["legacy_fields_never_write"])
        self.assertEqual(PAGES["lane_router"], storage["trigger_field_override"]["source"])
        self.assertEqual(7, len(storage["routes"]))
        for heading in ("Scope and source", "Confirmed in play", "Pending and proposed", "Authority and corrections"):
            self.assertIn("## " + heading, storage["operative_instructions"])
        self.assertEqual(self.packet["pages"][PAGES["recordkeeping"]]["text"], storage["operative_instructions"])
        self.assertIn("explicitly authorized", result["source_authority"]["carryover_rule"])

    def test_missing_storage_or_boot_requirements_is_not_prepared(self):
        for url, phrase in ((PAGES["recordkeeping"], PAGES["canon_change_log"]), (BOOT, "First scene requirements")):
            with self.subTest(url=url):
                packet = fixtures()
                packet["pages"][url]["text"] = packet["pages"][url]["text"].replace(phrase, "missing")
                self.assertEqual("source_required", self.run_route(packet)["status"])

    def test_skill_hashes_without_instruction_content_cannot_pass(self):
        def empty(**kwargs):
            result = skill_loader(**kwargs)
            result["files"][0].pop("content")
            return result
        result = recover(LIVE_SCOPE, REQUEST, source_readback=self.packet, notion_call=self.reader, skill_loader=empty)
        self.assertEqual("skill_required", result["status"])

    def test_wrong_scope_and_other_checkpoint_do_not_read_or_load(self):
        for scope in ("hosted-acceptance", "synthetic", "universe-1", ""):
            result = recover(scope, REQUEST, source_readback=self.packet, notion_call=self.reader, skill_loader=self.loader)
            self.assertEqual("not_configured", result["status"])
        result = recover(LIVE_SCOPE, "Resume S081 in the Span lane", source_readback=self.packet,
                         notion_call=self.reader, skill_loader=self.loader)
        self.assertEqual("outside_scope", result["status"])
        self.reader.assert_not_called()
        self.loader.assert_not_called()


class HostedBoundary(unittest.TestCase):
    def test_opt_in_is_only_the_live_scope_and_default_discovery_is_unchanged(self):
        async def exercise():
            baseline = create_server({}, b"synthetic")
            self.assertEqual({"preview_gm_rule", "read_gm_npc", "preview_gm_continuity"},
                             {tool.name for tool in await baseline.list_tools()})
            reader = Mock(side_effect=AssertionError("No API access expected"))
            loader = Mock(side_effect=skill_loader)
            enabled = create_server({LIVE_SCOPE: {"s076_recovery": True}}, b"synthetic",
                                    recovery_reader=reader, skill_loader=loader)
            names = {tool.name for tool in await enabled.list_tools()}
            self.assertIn(TOOL_NAME, names)
            content = await enabled.call_tool(TOOL_NAME, {"scope": LIVE_SCOPE, "request": REQUEST,
                                                        "source_readback": fixtures()})
            if isinstance(content, tuple):
                content = content[0]
            self.assertEqual("prepared", json.loads(content[0].text)["status"])
            content = await enabled.call_tool(TOOL_NAME, {"scope": "hosted-acceptance", "request": REQUEST})
            if isinstance(content, tuple):
                content = content[0]
            self.assertEqual("not_configured", json.loads(content[0].text)["status"])
            reader.assert_not_called()
        asyncio.run(exercise())

    def test_policy_rejects_non_boolean_and_other_scope_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            policy = Path(directory) / "policy.json"
            for scope, value in ((LIVE_SCOPE, "true"), (LIVE_SCOPE, 1), ("hosted-acceptance", True)):
                with self.subTest(scope=scope, value=value):
                    policy.write_text(json.dumps({"scopes": {scope: {"s076_recovery": value}}}))
                    with self.assertRaises(ValueError):
                        scoped_config(policy)
            policy.write_text(json.dumps({"scopes": {LIVE_SCOPE: {"s076_recovery": True}}}))
            self.assertTrue(scoped_config(policy)[LIVE_SCOPE]["s076_recovery"])

    def test_read_only_provider_blocks_all_campaign_mutations(self):
        provider = Mock(return_value={"ok": True})
        read = read_only_notion(provider)
        identifier = "a" * 32
        read(f"/pages/{identifier}")
        read(f"/data_sources/{identifier}/query", {"page_size": 100})
        self.assertEqual(["GET", "POST"], [call.kwargs["method"] for call in provider.call_args_list])
        for path, body, method in ((f"/pages/{identifier}", {}, "PATCH"),
                                   (f"/blocks/{identifier}/children", {}, "PATCH"),
                                   ("/pages", {}, "POST"),
                                   (f"/pages/{identifier}", None, "DELETE"),
                                   (f"https://example.test/pages/{identifier}", None, "GET")):
            with self.subTest(method=method, path=path), self.assertRaises(ValueError):
                read(path, body, method=method)
        self.assertEqual(2, provider.call_count)

    def test_required_reads_include_the_live_storage_and_lane_override_contract(self):
        reads = required_s076_project_reads()
        contract = reads["readback_contract"]
        self.assertEqual(8, contract["page_count"])
        self.assertEqual("complete_original_notion_fetch", contract["page_content"])
        self.assertIn("COMPLETE ORIGINAL", reads["readback"])
        self.assertIn("Do not manually construct excerpts", reads["readback"])
        self.assertIn("Unmodified original", contract["shape"]["pages"]["values"])
        self.assertNotIn("page_excerpts", contract)
        self.assertEqual(PAGES["recordkeeping"], contract["page_requirements"]["recordkeeping"]["url"])
        self.assertTrue(any("R11" in text for text in contract["page_requirements"]["lane_router"]["must_contain"]))


class NotionBlocks(unittest.TestCase):
    def test_structural_reader_preserves_native_child_links_and_table_links(self):
        identifier = "a" * 32
        child = "b" * 32
        source = {"url": notion(identifier), "properties": {}}
        blocks = [
            {"id": "c" * 32, "type": "heading_2", "has_children": False,
             "heading_2": {"rich_text": [{"plain_text": "Native source"}]}},
            {"id": child, "type": "child_page", "has_children": False,
             "child_page": {"title": "Arik — Avernus"}},
            {"id": "d" * 32, "type": "table_row", "has_children": False,
             "table_row": {"cells": [[{"plain_text": "Destination", "text": {"link": None}}],
                                      [{"plain_text": "The child", "text": {"link": {"url": notion(child)}}}]]}},
            {"id": "e" * 32, "type": "code", "has_children": False,
             "code": {"language": "markdown", "rich_text": [{"plain_text": "## Scope and source\nRecord ID: fixture"}]}},
        ]
        calls = []

        def read(path):
            calls.append(path)
            if path.startswith("/pages/"):
                return source
            return {"results": blocks, "has_more": False, "next_cursor": None}

        _, _, passages, complete = page_text(read, identifier, include_structural_links=True)
        self.assertTrue(complete)
        self.assertEqual(notion(child), passages[1]["link_labels"][0]["url"])
        self.assertEqual("child_page", passages[1]["link_labels"][0]["kind"])
        self.assertEqual(notion(child), passages[2]["link_labels"][0]["url"])
        self.assertEqual("code", passages[3]["block_type"])
        self.assertIn("## Scope and source", passages[3]["text"])
        _, _, legacy, _ = page_text(read, identifier)
        self.assertTrue(all("link_labels" not in passage for passage in legacy))
        self.assertTrue(all(path.startswith(("/pages/", "/blocks/")) for path in calls))

    def test_block_pagination_reports_partial_at_bound_and_reads_next_cursor(self):
        identifier = "a" * 32

        def read(path):
            if path.startswith("/pages/"):
                return {"url": notion(identifier), "properties": {}}
            second = "start_cursor=next" in path
            return {"results": [{"id": ("c" if second else "b") * 32, "type": "paragraph", "has_children": False,
                                 "paragraph": {"rich_text": [{"plain_text": "Second" if second else "First"}]}}],
                    "has_more": not second, "next_cursor": None if second else "next"}

        self.assertFalse(page_text(read, identifier, limit=1, include_structural_links=True)[3])
        _, _, passages, complete = page_text(read, identifier, limit=2, include_structural_links=True)
        self.assertTrue(complete)
        self.assertEqual(["First", "Second"], [passage["text"] for passage in passages])


if __name__ == "__main__":
    unittest.main()
