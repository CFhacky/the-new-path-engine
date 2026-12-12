"""Fictional Notion fixtures for the Arik S076 read-only recovery route."""

import copy
import json
import re
import unittest
from urllib.parse import urlsplit
from uuid import UUID

from scripts.gm_evidence import TRIGGERS, TRIGGER_URL
from scripts.gm_notion import page_id
from scripts.gm_s076_sources import (
    DD_SOURCE, LANE, _DEFERRED_FIELDS, _TRIGGER_FIELDS, read_s076_project_sources,
    read_s076_sources, required_s076_project_reads,
)
from scripts.gm_workflow_sources import PAGES, _page_key, notion


CARD, BOOT, CLOSE, OTHER, EVENT, UNRELATED, DEFERRED, WRONG_DEFERRED, DEFERRED_DB = [
    notion(UUID(int=100 + n).hex) for n in range(9)
]


def text(value, href=None):
    return {"type": "text", "plain_text": value, "href": href, "text": {"content": value}}


def block(identifier, *rich_text, kind="paragraph"):
    return {"id": str(UUID(int=identifier)), "type": kind, "has_children": False,
            kind: {"rich_text": list(rich_text)}}


def child(url, title):
    return {"id": page_id(_page_key(url)), "type": "child_page", "has_children": True,
            "child_page": {"title": title}}


def page(url, title, *blocks):
    return ({"id": page_id(_page_key(url)), "url": url,
             "properties": {"Name": {"type": "title", "title": [text(title)]}}}, blocks)


def row(url, fields):
    values = {}
    types = {"ID": "unique_id", "Arc": "multi_select", "Check At": "multi_select",
             "Fired in lanes": "multi_select", "Gated By": "relation", "Unlocks": "relation",
             "Status": "select", "Clock": "select", "Kind": "select", "Subject": "title", "Trigger": "title"}
    for key, value in fields.items():
        kind = types.get(key, "rich_text")
        if kind in {"rich_text", "title"}:
            value = [text(value)] if value else []
        if kind == "select":
            value = {"name": value} if value else None
        if kind == "multi_select":
            value = [{"name": entry} for entry in value]
        values[key] = {"type": kind, kind: value}
    return {"id": page_id(_page_key(url)), "url": url, "properties": values,
            "last_edited_time": "2026-01-01T12:00:00.000Z"}


def fixture_pages():
    return {
        PAGES["campaign_router"]: page(PAGES["campaign_router"], "Campaign Router",
            block(201, text("Campaign Lane Router", PAGES["lane_router"]))),
        PAGES["lane_router"]: page(PAGES["lane_router"], "Campaign Lane Router",
            block(202, text("Campaign Resume Router", PAGES["resume_router"])),
            block(203, text("Trigger Register", TRIGGER_URL)),
            block(204, text("S076 · Hell Day 7 · Skyreach"))),
        PAGES["resume_router"]: page(PAGES["resume_router"], "Campaign Resume Router",
            child(CARD, "Arik — Avernus, Recovery"), child(OTHER, "Arik — Span")),
        PAGES["knowledge_propagation"]: page(PAGES["knowledge_propagation"], "Knowledge Propagation",
            block(205, text("A witness report is heard when delivered."))),
        CARD: page(CARD, "Arik — Avernus, Recovery",
            block(206, text("Exact live freeze: The landing is unplayed.")),
            block(207, text("No Phase 0 rerun and no date advance.")),
            block(208, text("Snapshot authority. Read "), text("POST-S076 RECOVERY BOOT", BOOT),
                  text(" and "), text("ARIK SESSION S076 — RECOVERED CANON CLOSE", CLOSE))),
        BOOT: page(BOOT, "ARIK — POST-S076 RECOVERY BOOT",
            block(209, text("Exact scene boundary"), kind="heading_3"),
            block(210, text("The witness has yet to report."))),
        CLOSE: page(CLOSE, "ARIK SESSION S076 — RECOVERED CANON CLOSE",
            block(211, text("6. Character, NPC, and organization deltas"), kind="heading_2"),
            block(212, text("A witness delivered no testimony at the checkpoint."))),
    }


def trigger_fixture():
    primary = {field: None for field in _TRIGGER_FIELDS}
    primary.update({"url": EVENT, "id": 17, "Trigger": "A witness returns", "Status": "Armed",
                    "Arc": json.dumps([LANE]), "Clock": "Hell Day", "Check At": '["Session open"]',
                    "Fires When": "After the named condition", "Then": "Let the player respond",
                    "Kind": "Condition", "Source": DEFERRED})
    other = primary | {"id": 30, "url": UNRELATED, "Status": "Fired",
                       "Arc": '["Arik–surface","Cross-arc"]', "Clock": "DR date", "Source": None}
    return [primary, other]


def deferred_fixture():
    pending = {field: None for field in _DEFERRED_FIELDS}
    pending.update({"url": DEFERRED, "Subject": "ARIK — Check if a receipt arrives", "Status": "Waiting"})
    return [pending]


def project_fixture():
    result = {}
    for url, (doc, blocks) in fixture_pages().items():
        lines = []
        for entry in blocks:
            if entry["type"] == "child_page":
                dest = notion(UUID(entry["id"]).hex)
                lines.append(f'<page url="{dest}">{entry["child_page"]["title"]}</page>')
                continue
            parts = entry[entry["type"]]["rich_text"]
            line = "".join(
                f"[{p['plain_text']}]({p['href']})" if p["href"] else p["plain_text"] for p in parts
            )
            lines.append(line)
        result[url] = {"url": url, "title": doc["properties"]["Name"]["title"][0]["plain_text"],
                       "text": "\n".join(lines), "complete_section": True}
    return {"pages": result,
            "triggers": {"results": trigger_fixture(), "has_more": False, "data_source_ids": [TRIGGERS]},
            "deferred": {"results": deferred_fixture(), "has_more": False, "data_source_ids": [DD_SOURCE]}}


def direct_trigger(raw):
    fields = {k: v for k, v in raw.items() if k not in {"url", "id"}}
    for key in ("Arc", "Check At", "Fired in lanes"):
        fields[key] = json.loads(fields[key]) if fields[key] else []
    fields["ID"] = {"prefix": "TR", "number": raw["id"]}
    for key in ("Gated By", "Unlocks"):
        fields[key] = []
    return row(raw["url"], fields)


class FakeNotion:
    def __init__(self):
        self.calls = []
        documents = fixture_pages()
        self.pages = {doc["id"]: doc for doc, _ in documents.values()}
        self.children = {doc["id"]: list(contents) for doc, contents in documents.values()}
        self.fail_at = None

    def __call__(self, path, body=None):
        self.calls.append((path, body))
        route = urlsplit(path).path
        if route == self.fail_at:
            raise RuntimeError("internal secret must never be repeated")
        match = re.fullmatch(r"/pages/([a-z0-9-]+)", route)
        if match:
            return self.pages[match[1]]
        match = re.fullmatch(r"/blocks/([a-z0-9-]+)/children", route)
        if match:
            return {"results": self.children[match[1]], "has_more": False}
        if route == "/databases/" + page_id(_page_key(TRIGGER_URL)):
            return {"id": page_id(_page_key(TRIGGER_URL)), "data_sources": [{"id": TRIGGERS,
                                                                             "name": "Trigger Register"}]}
        if route == f"/data_sources/{DD_SOURCE}":
            return {"id": DD_SOURCE, "title": [text("Deferred Dice")],
                    "parent": {"database_id": page_id(_page_key(DEFERRED_DB))}}
        if route == f"/data_sources/{TRIGGERS}/query":
            return {"results": [direct_trigger(raw) for raw in trigger_fixture()], "has_more": False}
        if route == f"/data_sources/{DD_SOURCE}/query":
            pending = deferred_fixture()[0]
            fields = {k: v for k, v in pending.items() if k != "url"}
            return {"results": [row(DEFERRED, fields), row(WRONG_DEFERRED, fields | {"Subject": "OTHER — skip"})],
                    "has_more": False}
        raise AssertionError(f"Unexpected route {route}")


class S076SourcesTests(unittest.TestCase):
    def test_live_reader_uses_exact_recovery_chain_and_read_only_queries(self):
        connection = FakeNotion()
        bundle = read_s076_sources(connection)
        self.assertTrue(bundle["complete"], bundle["errors"])
        self.assertEqual(bundle["pages"]["s076_record"]["url"], CLOSE)
        self.assertEqual(bundle["pages"]["recovery_boot"]["url"], BOOT)
        self.assertEqual(bundle["freeze"]["prohibitions"], ["phase_0_rerun", "date_advance"])
        self.assertEqual([entry["scope"] for entry in bundle["trigger_rows"]], ["lane_candidate", "read_only"])
        self.assertEqual([entry["url"] for entry in bundle["deferred_rows"]], [DEFERRED])
        self.assertEqual(bundle["writes"], 0)
        self.assertFalse(bundle["advances_time"])
        self.assertTrue(all(path.endswith("/query") for path, body in connection.calls if body is not None))
        self.assertFalse(any(OTHER[OTHER.rfind("/") + 1:] in path.replace("-", "") for path, _ in connection.calls))

    def test_provider_failure_is_incomplete_and_redacts_transport_errors(self):
        connection = FakeNotion()
        connection.fail_at = f"/pages/{page_id(_page_key(CLOSE))}"
        bundle = read_s076_sources(connection)
        self.assertFalse(bundle["complete"])
        self.assertNotIn("internal secret", json.dumps(bundle))
        self.assertNotIn("s076_record", bundle["pages"])

    def test_project_accepts_exact_compact_notional_readbacks(self):
        bundle = read_s076_project_sources(project_fixture())
        self.assertTrue(bundle["complete"], bundle["errors"])
        self.assertEqual(bundle["pages"]["lane"]["url"], CARD)
        self.assertEqual(bundle["pages"]["s076_record"]["url"], CLOSE)
        self.assertEqual(bundle["reads"][0]["method"], "Project Notion excerpts")
        self.assertEqual(bundle["trigger_rows"][1]["scope"], "read_only")
        self.assertEqual(bundle["writes"], 0)
        self.assertFalse(bundle["advances_time"])

    def test_orphan_s076_page_changed_lane_and_partial_queries_fail_closed(self):
        fixture = project_fixture()
        orphan = copy.deepcopy(fixture)
        orphan["pages"][CARD]["text"] = orphan["pages"][CARD]["text"].replace(CLOSE, OTHER)
        changed = copy.deepcopy(fixture)
        changed["pages"][CARD]["text"] = changed["pages"][CARD]["text"].replace("unplayed", "finished")
        partial = copy.deepcopy(fixture)
        partial["triggers"]["has_more"] = True
        wrong_source = copy.deepcopy(fixture)
        wrong_source["deferred"]["data_source_ids"] = [TRIGGERS]
        for candidate in (orphan, changed, partial, wrong_source):
            with self.subTest(candidate=candidate["pages"][CARD]["text"]):
                out = read_s076_project_sources(candidate)
                self.assertFalse(out["complete"])
                self.assertEqual(out["writes"], 0)
                self.assertFalse(out["advances_time"])

    def test_page_payload_still_requires_literal_campaign_to_lane_link(self):
        fixture = project_fixture()
        lane_ref = PAGES["lane_router"]
        self.assertIn(f"]({lane_ref})", fixture["pages"][PAGES["campaign_router"]]["text"])
        fixture["pages"][PAGES["campaign_router"]]["text"] = "Campaign Lane Router is the source."
        self.assertIn(lane_ref, fixture["pages"])
        result = read_s076_project_sources(fixture)
        self.assertFalse(result["complete"])
        self.assertIn("does not link the Campaign Lane Router", result["errors"][0]["reason"])

    def test_public_plan_uses_only_reads_and_native_schemas(self):
        plan = required_s076_project_reads()
        self.assertEqual(plan["trigger_register"]["data_source_urls"], [f"collection://{TRIGGERS}"])
        self.assertEqual(plan["deferred_dice"]["data_source_urls"], [f"collection://{DD_SOURCE}"])
        self.assertTrue(plan["trigger_register"]["query"].startswith("SELECT "))
        self.assertTrue(plan["deferred_dice"]["query"].startswith("SELECT "))
        self.assertEqual(plan["readback_contract"]["page_count"], 7)
        self.assertEqual(set(plan["readback_contract"]["shape"]), {"pages", "triggers", "deferred"})
        excerpts = plan["readback_contract"]["page_excerpts"]
        self.assertEqual(len(excerpts), 7)
        self.assertEqual(excerpts["campaign_router"]["link_targets"], [PAGES["lane_router"]])
        self.assertEqual(excerpts["lane_router"]["link_targets"], [TRIGGER_URL, PAGES["resume_router"]])
        self.assertEqual(excerpts["avernus_card"]["from"], {"role": "resume_router",
                                                           "child_label_prefix": "Arik — Avernus"})
        self.assertEqual(excerpts["recovery_boot"]["from"]["role"], "avernus_card")
        self.assertEqual(excerpts["s076_record"]["from"]["role"], "avernus_card")
