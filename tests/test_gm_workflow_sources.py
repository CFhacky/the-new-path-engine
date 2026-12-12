import unittest

from scripts.gm_catalog import open_source
from scripts.gm_workflow_sources import PAGES, read_workflow_sources


HELL_CARD = "https://app.notion.com/p/" + "1" * 32
SURFACE_CARD = "https://app.notion.com/p/" + "2" * 32
BOOT = "https://app.notion.com/p/" + "3" * 32
CLOSE = "https://app.notion.com/p/" + "4" * 32
SPAN_CLOSE = "https://app.notion.com/p/" + "5" * 32
SPAN_CALLS = "https://app.notion.com/p/" + "6" * 32
CONTEXT = {"universe": "Universe 2", "lane": "Arik–Hell", "id": "test-checkpoint"}


def _packet(body):
    return {"text": body, "complete": True}


def workflow_source_packets():
    packets = {url: _packet(f"Synthetic source for {key}") for key, url in PAGES.items()}
    packets[PAGES["resume_router"]] = _packet(f"Current lane cards\n"
        f'<page url="{HELL_CARD}">\nArik — Avernus, fixture clock\n</page>\n'
        f'<page url="{SURFACE_CARD}">\nArik — surface, fixture clock\n</page>')
    packets[PAGES["lane_router"]] = _packet(f"Current state authorities\n"
        f"| Span / ROC | [S900 — Test conclusion (Arik, Span lane)]({SPAN_CLOSE})"
        f" | [Span owner calls]({SPAN_CALLS}) |")
    packets[PAGES["recordkeeping"]] = _packet("Existing recordkeeping destinations\n" + "\n".join(
        f"[{role}]({url})" for role, url in PAGES.items()))
    packets[HELL_CARD] = _packet(f"Exact live freeze: The next player decision has not occurred.\n"
                                f"Snapshot authority. Read [recovery boot]({BOOT}), then [reviewed close]({CLOSE}).")
    packets[SURFACE_CARD] = _packet(f"Exact resume point: The test courier waits at the desk.\n"
                                   f"Snapshot authority. Read [reviewed close]({CLOSE}).")
    packets[BOOT] = _packet("Exact scene boundary.\nDo not rerun Phase 0. Do not advance the date.")
    packets[CLOSE] = _packet("The synthetic preceding checkpoint and its preserved receipt.")
    packets[SPAN_CLOSE] = _packet("Exact scene boundary. The test demonstration ended.")
    packets[SPAN_CALLS] = _packet("Separate fixed choices for the test lane.")
    return packets


class WorkflowSourceTests(unittest.TestCase):
    def test_route_reads_actual_linked_snapshot_in_order_and_applies_freeze(self):
        result = read_workflow_sources(CONTEXT, "encounter", source_reads=workflow_source_packets())
        self.assertTrue(result["complete"], result["errors"])
        by_role = {row["role"]: row for row in result["reads"]}
        self.assertEqual(by_role["lane"]["url"], HELL_CARD)
        self.assertEqual(by_role["snapshot_authority_1"]["url"], BOOT)
        self.assertEqual(by_role["snapshot_authority_2"]["url"], CLOSE)
        self.assertEqual(by_role["snapshot_authority_1"]["method"], "host-supplied source read")
        self.assertEqual(len(by_role["snapshot_authority_1"]["sha256"]), 64)
        self.assertEqual(result["freeze"]["prohibitions"], ["phase_0_rerun", "date_advance"])
        self.assertEqual(result["writes"], 0)

    def test_explicit_unrelated_snapshot_never_changes_lane(self):
        result = read_workflow_sources(CONTEXT, "dispatch", lane_source=SURFACE_CARD,
                                       source_reads=workflow_source_packets())
        self.assertFalse(result["complete"])
        self.assertTrue(any(row["role"] == "lane" for row in result["errors"]))
        self.assertNotIn(SURFACE_CARD, [row["url"] for row in result["reads"]])

    def test_span_uses_its_own_current_close_in_the_lane_router(self):
        result = read_workflow_sources(CONTEXT | {"lane": "Arik–Span"}, "dispatch",
                                       source_reads=workflow_source_packets())
        self.assertTrue(result["complete"], result["errors"])
        self.assertIn(SPAN_CLOSE, [row["url"] for row in result["reads"]])
        self.assertIn(SPAN_CALLS, [row["url"] for row in result["reads"]])
        self.assertNotIn(HELL_CARD, [row["url"] for row in result["reads"]])

    def test_ambiguous_or_unlinked_lane_and_native_target_remain_unavailable(self):
        packets = workflow_source_packets()
        packets[PAGES["resume_router"]]["text"] += f'\n<page url="{BOOT}">Arik — Avernus candidate two</page>'
        packets[PAGES["recordkeeping"]] = _packet("No established destination links on this page.")
        result = read_workflow_sources(CONTEXT, "handoff", source_reads=packets)
        self.assertFalse(result["complete"])
        self.assertEqual(result["destinations"], [])
        self.assertIn("lane", [error["role"] for error in result["errors"]])

    def test_account_specialty_opens_the_native_finance_authority(self):
        packets = workflow_source_packets()
        for specialty, role in (("business", "baen_finance_ledger"), ("esamt", "esamt_finance_authority")):
            with self.subTest(specialty=specialty):
                result = read_workflow_sources(CONTEXT, "treasury", options={"specialty": specialty}, source_reads=packets)
                self.assertTrue(result["complete"], result["errors"])
                self.assertIn(role, [row["role"] for row in result["reads"]])
        self.assertFalse(read_workflow_sources(CONTEXT, "treasury", source_reads=packets)["complete"])

    def test_host_link_metadata_retains_line_and_child_roles(self):
        packets = workflow_source_packets()
        _, resume = open_source(PAGES["resume_router"], packets)
        _, lane = open_source(PAGES["lane_router"], packets)
        self.assertEqual(resume["notion_link_labels"][0]["kind"], "child_page")
        self.assertIn("Span / ROC", lane["notion_link_labels"][0]["line"])

    def test_accepts_complete_original_notion_readback_and_checks_provider_id(self):
        packets = workflow_source_packets()
        url = PAGES["play_contract"]
        body = packets[url]["text"]
        raw = {"id": url.rsplit("/", 1)[-1], "markdown": body, "truncated": False, "unknown_block_ids": []}
        packets[url] = raw
        result = read_workflow_sources(CONTEXT, "resume", source_reads=packets)
        self.assertTrue(result["complete"], result["errors"])
        receipt = next(row for row in result["reads"] if row["role"] == "play_contract")
        self.assertEqual(receipt["method"], "host-supplied Notion readback")

        for bad in (raw | {"id": "f" * 32}, raw | {"truncated": True, "complete": True}):
            with self.subTest(bad=bad):
                result = read_workflow_sources(CONTEXT, "resume", source_reads=packets | {url: bad})
                self.assertFalse(result["complete"])
                self.assertIn("play_contract", {row["role"] for row in result["errors"]})

    def test_shivan_resume_follows_the_linked_phase_zero_without_filling_the_old_snapshot_gap(self):
        card, phase, unrelated = ("https://app.notion.com/p/" + key * 32 for key in "789")
        packets = workflow_source_packets()
        packets[PAGES["resume_router"]] = _packet(f'<page url="{card}">Shi’van — Waterdeep fixture</page>')
        packets[card] = _packet("Snapshot authority\nThree older governing pages are named separately.")
        packets[PAGES["session_operations"]] = _packet(f'[GM Desk]({PAGES["gm_desk"]})')
        packets[PAGES["gm_desk"]] = _packet(f'[Shi’van adventures]({PAGES["shivan_adventure_index"]})')
        heading = "S082 — Phase 0 (Day 911, the Nethpranter cellar) [IN PROGRESS]"
        packets[PAGES["shivan_adventure_index"]] = _packet("## Nethpranter holding cellar\n"
            f'Resume from the binding S082 Phase 0. <mention url="{phase}">{heading}</mention>\n'
            f'## Unrelated test scene\n[Another phase-zero note]({unrelated})')
        packets[phase] = _packet("Synthetic fixture Phase 0 document")
        r = read_workflow_sources(CONTEXT | {"lane": "Shi’van Waterdeep", "id": "S082"}, "resume", source_reads=packets)
        opened = {row["role"]: row["url"] for row in r["reads"] if row["complete"]}
        self.assertEqual((opened["shivan_phase_zero"], r["checkpoint"]["id"]), (phase, "S082"))
        self.assertFalse(r["complete"])
        self.assertEqual([gap["role"] for gap in r["errors"]], ["snapshot"])
        self.assertNotIn(unrelated, opened.values())
