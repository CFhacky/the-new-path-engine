import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import gm_evidence, gm_recorder, gm_rules, gm_tools

SOURCE = "32e03cd9-3827-466f-8a65-6425a3bf3a3a"
SHEET = "1ee20cb5-7285-4fa5-9416-a5ca991a8b11"
GATE = "6f697b80-925a-43b3-855e-b1f9039ee071"
TRIGGER = "e07bdc9a-0e92-4559-ae70-36f9d6413b0f"


def notion_field(kind, value):
    if kind in {"title", "rich_text"}:
        value = [{"type": "text", "plain_text": value}]
    elif kind == "select":
        value = {"name": value}
    elif kind == "multi_select":
        value = [{"name": item} for item in value]
    elif kind == "relation":
        value = [{"id": item} for item in value]
    return {"type": kind, kind: value}


def page(identifier, fields):
    return {"id": identifier, "url": f"https://app.notion.com/p/{identifier.replace('-', '')}",
            "properties": fields, "last_edited_time": "2026-12-07T00:00:00Z"}


def row(identifier, name, fields):
    return page(identifier, {"Trigger": notion_field("title", name)} | fields)


def list_result(*records):
    return {"results": list(records), "has_more": False, "next_cursor": None}


class EvidenceTests(unittest.TestCase):
    def test_task_receipt_lists_packages_and_prevents_traversal(self):
        with patch.object(gm_tools, "github_file", return_value=("body", "blob", "sha")) as reader:
            receipt = gm_tools.load_gm_skill(task="session_open", arc="shivan-waterdeep")
            self.assertTrue(receipt["complete"])
            self.assertEqual(len(receipt["skills"]), 3)
            self.assertTrue(any("arc-shivan-waterdeep" in x.args[2] for x in reader.call_args_list))
            self.assertFalse(gm_tools.load_gm_skill(
                "loot-engine", references={"loot-engine": ["references/../../AUTHORITY.md"]}
            )["complete"])

    def test_exact_canon_returns_governing_page_and_knowledge_evidence(self):
        with patch.object(gm_tools, "notion_query", return_value=list_result(page(SOURCE, {
            "Change": notion_field("title", "Vault custody"),
            "Summary": notion_field("rich_text", "Custody ruling"),
            "Page URL": notion_field("url", f"https://app.notion.com/p/{SHEET.replace('-', '')}"),
            "In-world Date": notion_field("rich_text", "7 Hammer 1495 DR"),
        }))):
            passage = {"heading": "Arik", "text": "Arik regards vault custody as unknown", "url": "block"}
            source = page(SHEET, {})
            with patch.object(gm_evidence, "page_text", return_value=(
                source, {"Universe": "Universe 2"}, [passage], True,
            )):
                result = gm_tools.lookup_canon("Vault custody", actor="Arik", universe="Universe 2",
                                               in_world_date="7 Hammer 1495 DR")
                wrong = gm_tools.lookup_canon("Vault custody", universe="Universe 1")
        self.assertEqual(result["determination"], "controlling_source")
        self.assertEqual(result["knowledge"][0]["passages"], [passage])
        self.assertIsNone(wrong["controlling_ruling"])

    def test_trigger_waits_for_chronology_and_can_preview_a_dependency(self):
        base = {"Arc": notion_field("multi_select", ["Arik–surface"]), "Clock": notion_field("select", "DR date")}
        gate = row(GATE, "Recovered", base | {
            "Status": notion_field("select", "Fired"),
            "Fired log": notion_field("rich_text", "Arik–surface · S099 · 10 Hammer 1495 DR"),
        })
        dependent = row(TRIGGER, "Ritual", base | {
            "Status": notion_field("select", "Gated"), "Gated By": notion_field("relation", [GATE]),
            "Fires When": notion_field("rich_text", "Aid arrives"),
        })
        def call(path, body=None):
            return list_result(gate, dependent)

        result = gm_evidence.check_triggers(call, "Arik–surface", "9 Hammer 1495 DR")
        self.assertEqual([r["status"] for r in result["triggers"]], ["firing_after_scene", "waiting"])
        signature = result["triggers"][1]["evidence_version"]
        preview = gm_evidence.check_triggers(
            call, "Arik–surface", "9 Hammer 1495 DR",
            evidence={TRIGGER: {"version": signature, "satisfied": True}},
            hypothetical=True, assumed_fired=[GATE], event_query="aid",
        )
        self.assertEqual([r["status"] for r in preview["triggers"]], ["hypothetically_eligible"])

    def test_atiesh_cascade_and_paired_operation_have_distinct_requirements(self):
        passages = [
            {"heading": "Major Arcane", "text": "Raven Form: installation triggers cascade", "url": "arcane"},
            {"heading": "Raven Form", "text": "one or more sockets", "url": "general"},
            {"heading": "Candlekeep", "text": "Major Mind Socket unlock", "url": "mind"},
        ]
        with patch.object(gm_evidence, "page_text", return_value=(page(SOURCE, {}), {}, passages, True)):
            arcane = gm_evidence.preview_atiesh(None, ["major_arcane"])
            mind = gm_evidence.preview_atiesh(None, ["major_mind"])
            untimed = gm_evidence.preview_atiesh(None, ["major_arcane", "major_mind"])
            both = gm_evidence.preview_atiesh(None, ["major_arcane", "major_mind"], same_tenday=True)
        self.assertEqual(arcane["raven_form"], "eligible")
        self.assertEqual(arcane["paired_operation"], "waiting_on_both_major_sockets")
        self.assertEqual(mind["raven_form"], "needs_ruling_on_single_socket")
        self.assertEqual(untimed["paired_operation"], "same_tenday_required")
        self.assertEqual(both["paired_operation"], "eligible")


class RulesTests(unittest.TestCase):
    def test_real_hybrid_skill_check_discloses_dice_and_does_not_charge_resources(self):
        source = lambda path: page(SHEET, {})
        receipt = gm_rules.resolve_rule(source, "check_gurps", {
            "actor": "Arik", "label": "Check", "skill": 13, "modifiers": {"cover": -2},
        }, {"Arik": SHEET}, [{"actor": "Arik", "resource": "FP", "amount": 1, "source": SOURCE}], 27)
        self.assertEqual(receipt["status"], "replay")
        self.assertEqual(receipt["result"]["rolls"], [die["result"] for die in receipt["dice"]])
        self.assertEqual(receipt["result"]["effective_skill"], 11)
        self.assertEqual(receipt["costs_proposed"][0]["amount"], 1)

    def test_combat_adapter_returns_engine_state_and_unsupported_cannot_roll(self):
        source = lambda path: page(SHEET, {})
        target = lambda name: {"name": name, "ac": 10, "dr": 0, "hp": 10, "max_hp": 10,
                               "defense_value": 8, "defense_skill": "Dodge"}
        result = gm_rules.resolve_rule(source, "fused_round", {
            "attacker": {"name": "A", "bab": 4, "attack_bonus": 3, "stance": "Guarded",
                         "weapon": {"name": "Sword", "dice": "1d8", "bonus": 1, "threat_range": 19,
                                    "crit_mult": 2, "dmg_type": "slashing"}},
            "attacker_state": target("A"), "targets": [target("B")],
        }, {"A": SOURCE, "B": SHEET}, replay_seed=4)
        self.assertEqual(result["status"], "replay", result)
        self.assertIn("B", result["result"]["defenders"])
        self.assertTrue(result["dice"])
        self.assertEqual(gm_rules.resolve_rule(None, "unsupported", {}, {})["status"], "ruling_required")


class EventTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {
            "GM_TOOLS_EVENT_JOURNAL": str(Path(self.temp.name) / "events.sqlite"),
            "GM_TOOLS_WRITABLE_PAGES": SHEET,
        })
        env.start()
        self.addCleanup(env.stop)
        self.event = {
            "event_id": "test-U2-S999", "universe": "Universe 2", "arc": "Arik", "lane": "Arik–surface",
            "session": "S999", "in_world_date": "7 Hammer 1495 DR", "source": SOURCE, "summary": "Fixture", "played": True,
            "effects": [{"effect_id": "S999:Arik:quest-xp", "kind": "XP", "description": "Quest award",
                         "page_id": SHEET, "property": "XP", "before": 100, "after": 125}],
        }
        self.xp, self.log = 100, None
        self.patch_count, self.post_count = 0, 0
        self.disconnect_patch, self.disconnect_post = False, False

    def call(self, path, body=None, *, method=None):
        if path.endswith("/query"):
            return list_result(*([self.log] if self.log else []))
        if path == "/pages" and body:
            self.post_count += 1
            summary = body["properties"]["Summary"]["rich_text"][0]["text"]["content"]
            self.log = page(TRIGGER, {"Summary": notion_field("rich_text", summary)})
            if self.disconnect_post:
                raise gm_tools.ProviderError("Network request failed")
            return self.log
        if path.endswith(SOURCE):
            return page(SOURCE, {})
        if method == "PATCH":
            self.patch_count += 1
            self.xp = body["properties"]["XP"]["number"]
            if self.disconnect_patch:
                raise gm_tools.ProviderError("Network request failed")
        return page(SHEET, {"XP": notion_field("number", self.xp)})

    def rendered_post(self, path, body=None, *, method=None, mode="canonical"):
        raw = self.call(path, body, method=method)
        if path != "/pages":
            return raw
        response = copy.deepcopy(raw)
        part = response["properties"]["Summary"]["rich_text"][0]
        part["plain_text"] = part["plain_text"].replace("\n", "<br />", 1)
        response["url"] += "?pvs=204"
        if mode == "missing":
            self.log = None
        elif mode == "literal":
            self.log = copy.deepcopy(response)
        elif mode == "wrong_page":
            self.log = page(GATE, self.log["properties"])
        return response

    def test_rendered_post_queries_exact_plain_text_on_same_page_without_a_second_write(self):
        confirmation = gm_recorder.record_campaign_change(self.rendered_post, self.event)["confirmation"]
        first = gm_recorder.record_campaign_change(self.rendered_post, self.event, confirmation)
        second = gm_recorder.record_campaign_change(self.rendered_post, self.event, confirmation)
        self.assertEqual((first["status"], second["status"]), ("recorded", "already_recorded"))
        self.assertEqual(first["url"], self.log["url"])
        self.assertEqual((self.xp, self.patch_count, self.post_count), (125, 1, 1))

    def assert_unverified_rendered_post(self, mode):
        def call(path, body=None, *, method=None):
            return self.rendered_post(path, body, method=method, mode=mode)
        confirmation = gm_recorder.record_campaign_change(call, self.event)["confirmation"]
        result = gm_recorder.record_campaign_change(call, self.event, confirmation)
        self.assertNotIn(result["status"], ("recorded", "already_recorded"))
        self.assertEqual((self.xp, self.patch_count, self.post_count), (125, 1, 1))

    def test_rendered_post_with_no_canonical_row_needs_reconciliation(self):
        self.assert_unverified_rendered_post("missing")

    def test_rendered_post_with_literal_markup_is_not_an_authenticated_marker(self):
        self.assert_unverified_rendered_post("literal")

    def test_rendered_post_must_not_confirm_using_a_different_row(self):
        self.assert_unverified_rendered_post("wrong_page")

    def test_ambiguous_patch_and_post_recover_without_repeating_either_write(self):
        preview = gm_recorder.record_campaign_change(self.call, self.event)
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(self.patch_count + self.post_count, 0)
        self.disconnect_patch = self.disconnect_post = True
        confirm = preview["confirmation"]
        first = gm_recorder.record_campaign_change(self.call, self.event, confirm)
        second = gm_recorder.record_campaign_change(self.call, self.event, confirm)
        third = gm_recorder.record_campaign_change(self.call, self.event, confirm)
        fourth = gm_recorder.record_campaign_change(self.call, self.event, confirm)
        self.assertEqual([r["status"] for r in (first, second, third, fourth)],
                         ["incomplete", "incomplete", "recorded", "already_recorded"])
        self.assertEqual(first["writes"][0]["state"], "pending")
        self.assertEqual(third["writes"][0]["state"], "applied")
        self.assertEqual((self.xp, self.patch_count, self.post_count), (125, 1, 1))

    def test_edited_preview_and_unexpected_ledger_values_cannot_commit(self):
        preview = gm_recorder.record_campaign_change(self.call, self.event)
        changed = copy.deepcopy(self.event)
        changed["effects"][0]["after"] = 150
        self.assertEqual(gm_recorder.record_campaign_change(
            self.call, changed, preview["confirmation"],
        )["status"], "blocked")
        self.xp = 101
        self.assertEqual(gm_recorder.record_campaign_change(
            self.call, self.event, preview["confirmation"],
        )["status"], "blocked")
        self.assertEqual(self.patch_count + self.post_count, 0)
