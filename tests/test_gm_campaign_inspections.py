import base64
import hashlib
import json
import unittest
import zlib
from importlib.util import find_spec
from unittest.mock import patch

from scripts.gm_campaign_inspections import InspectionSessions, LIVE_SCOPE, _find, _native_source_probe, _original_page, add_campaign_inspection_tool, individual_inspection_tools
from scripts.gm_workflow_sources import PAGES
from test_gm_inspection_historical import EXCERPTS
from test_gm_inspection_interrupts import reaction_packet
from test_gm_workflow_sources import BOOT, CLOSE, CONTEXT, HELL_CARD, workflow_source_packets


SHEET = "https://app.notion.com/p/" + "8" * 32


def original(url, content, title="Synthetic authority", *, include_id=True):
    result = {"url": url, "title": title, "metadata": {"type": "page"},
              "text": f'<page url="{url}">\n<content>\n{content}\n</content>\n</page>'}
    if include_id:
        result["id"] = url.rsplit("/", 1)[1]
    return result


def skill_loader(*, skill, arc=None, references=None):
    body = (skill + " original instructions\n") * 350
    return {"skill": skill, "revision": "1" * 40, "complete": True, "files": [
        {"url": "https://example.com/skill", "path": f"{skill}/SKILL.md", "git_blob_sha": "f" * 40,
         "sha256": hashlib.sha256(body.encode()).hexdigest(), "content": body},
    ]}


class InspectionRouteTests(unittest.TestCase):
    def setUp(self):
        self.sessions = InspectionSessions(skill_loader=skill_loader, historical_sheet_url=SHEET)
        self.addCleanup(lambda: [self.sessions._expire(token) for token in list(self.sessions.entries)])

    def consume(self, result, bodies):
        delivered = []
        for _ in range(30):
            if result["status"] not in {"collecting_sources", "reading_skills"}:
                return result, delivered
            args = result["next_call"]["arguments"]
            if result["status"] == "collecting_sources":
                args["source_readback"]["pages"] = {row["url"]: bodies[row["url"]] for row in result["next_reads"]}
            else:
                delivered.extend(result["segments"])
            result = self.sessions.route(**args)
        self.fail("The read-only inspection did not finish.")

    def test_thirty_two_natural_selectors_and_cli_registration(self):
        prompts = {
            "Which readied response can interrupt Arik now?": "inspect_reaction_windows",
            "Does the ward survive this crossing?": "inspect_persistent_effects",
            "Reconstruct the historical state at Arik Hell S076": "inspect_historical_state",
            "Who has Latchmail?": "inspect_artifact_custody",
            "Check whether Tempest demands an Ego contest": "inspect_intelligent_item",
            "Does this breach Klauth's bargain?": "inspect_oath_bargain",
            "Who gets the credit from this dispatch?": "inspect_attribution",
            "What remains in the cleared rooms?": "inspect_expedition_site",
            "Can Arik enter the hall?": "inspect_access_permissions",
            "The close failed midway, which records already accepted it?": "inspect_partial_close",
            "Reconcile Arik's XP and CP": "inspect_advancement",
            "Compare these two branches side by side": "compare_hypothetical_branches",
            "Show the installed capability manifest": "inspect_installed_capabilities",
            "Resume Arik Span at the current decision": "inspect_multi_lane_resume",
            "Show the source-binding report for Arik Hell S076": "inspect_source_bindings",
            "Resolve Dorn across the live roster": "inspect_npc_identity",
            "Cross-project regression for Arik Hell S076": "compare_project_regression",
            "Check ability binding coverage for this action": "inspect_ability_bindings",
            "Check deterministic combat parity in Python and Rust": "compare_combat_parity",
            "Scan for clock collisions at Arik Hell S076": "inspect_event_collisions",
            "Check deferred checks due at Arik Hell S076": "inspect_deferred_check_queue",
            "Show the canon authority discrepancy": "inspect_authority_discrepancies",
            "Who can cover this watch?": "inspect_npc_substitutions",
            "Recover the interrupted handoff at Arik Hell S076": "inspect_interrupted_handoff",
            "Preview witness debrief delivery": "preview_debrief_delivery",
            "Prepare a redacted player recap": "build_redacted_player_recap",
            "Walk the retcon impacts": "inspect_retcon_impacts",
            "Check adventure placement across the route legs": "inspect_adventure_itinerary",
            "Bind the atlas geometry to this range": "inspect_atlas_geometry",
            "Show Arik's paper-doll loadout": "inspect_live_loadout",
            "Run a pre-response procedure check": "inspect_pre_response_procedure",
            "Replay the NPC belief correction": "replay_npc_belief_corrections",
        }
        for wording, tool in prompts.items():
            with self.subTest(wording=wording):
                self.assertEqual(_find(wording), [tool])
        self.assertEqual({tool.__name__ for tool in individual_inspection_tools()}, set(prompts.values()))

    def test_each_selector_accepts_independent_plain_language(self):
        prompts = {
            "Can Arik use a Ready action before the blow lands?": "inspect_reaction_windows",
            "Is the ward still up, and how many rounds remain?": "inspect_persistent_effects",
            "What gear and abilities did Arik have in Hell at S076?": "inspect_historical_state",
            "Who is holding Latchmail now?": "inspect_artifact_custody",
            "Will Tempest intervene if I pull it from its sheath?": "inspect_intelligent_item",
            "Has Arik kept his promise to Klauth?": "inspect_oath_bargain",
            "Who thinks Mara raised the alarm?": "inspect_attribution",
            "Can we revisit the dungeon and see which chambers have been cleared?": "inspect_expedition_site",
            "Do I have the right to go through the gate?": "inspect_access_permissions",
            "My session close failed midway. Which parts were recorded?": "inspect_partial_close",
            "How much XP did Arik actually receive?": "inspect_advancement",
            "What if Arik stays until noon versus leaving now?": "compare_hypothetical_branches",
            "Which GM tools are registered?": "inspect_installed_capabilities",
            "Pick up Arik in Avernus where we left off.": "inspect_multi_lane_resume",
            "Which original sources can this installation open?": "inspect_source_bindings",
            "Which Dorn is involved here?": "inspect_npc_identity",
            "Run the same test case in Claude and Archivist, then compare what each saw.": "compare_project_regression",
            "Which of Arik's listed abilities can the engine actually execute?": "inspect_ability_bindings",
            "Does the Rust replay match the Python replay with these dice?": "compare_combat_parity",
            "Will the garrison watch and ferry departure overlap for the same crew?": "inspect_event_collisions",
            "What unresolved rolls still need to be made?": "inspect_deferred_check_queue",
            "The resume card and character sheet disagree on Arik's XP. Which value governs?": "inspect_authority_discrepancies",
            "Find someone to take Halvard's watch.": "inspect_npc_substitutions",
            "We lost the last reply. Reopen the same accepted cursor.": "inspect_interrupted_handoff",
            "Stage Dorn's debrief for Arik and stop before the response.": "preview_debrief_delivery",
            "Write a summary I can hand to the players without exposing secrets.": "build_redacted_player_recap",
            "If I correct that fact, what future scenes need to change?": "inspect_retcon_impacts",
            "Which unplayed adventures can open at each stop on our itinerary?": "inspect_adventure_itinerary",
            "Using this map revision, could the porter see the ferry from his post?": "inspect_atlas_geometry",
            "What is Arik wearing in each equipment slot, and what defense does it grant?": "inspect_live_loadout",
            "Audit my prepared response against the selected skill and check that it stops before Arik decides.": "inspect_pre_response_procedure",
            "Who still believes the old report after Mara corrected it?": "replay_npc_belief_corrections",
        }
        for wording, operation in prompts.items():
            with self.subTest(wording=wording):
                self.assertEqual(_find(wording), [operation])
        self.assertEqual({tool.__name__ for tool in individual_inspection_tools()}, set(prompts.values()))

    def test_bare_resume_aliases_open_the_exact_labeled_lane(self):
        for wording in ("Where did we leave off in Hell?", "Pick up Arik in Avernus where we left off.",
                        "Resume Arik’s Hell scene.", "Where did we stop aboard Skyreach Castle?"):
            with self.subTest(wording=wording):
                result = self.sessions.route(LIVE_SCOPE, wording)
                self.assertEqual(result['status'], 'collecting_sources', result)
                self.assertEqual(self.sessions.entries[result['inspection_id']]['auto_lane'], 'Arik–Hell')

    def test_permission_request_does_not_select_custody(self):
        self.assertEqual(_find("Can I enter the hall and who has permission to enter it?"),
                         ["inspect_access_permissions"])

    def test_context_and_wrong_scope_stop_before_source_read(self):
        denied = self.sessions.route("hosted-acceptance", "Inspect the partially filed close")
        unresolved = self.sessions.route(LIVE_SCOPE, "Inspect the partially filed close")
        mismatch = self.sessions.route(LIVE_SCOPE, "Inspect the partially filed close for Arik Hell S076",
                                       source_readback={"context": CONTEXT | {"id": "S081"}})
        self.assertEqual([denied["status"], unresolved["status"], mismatch["status"]],
                         ["not_configured", "context_required", "invalid_request"])
        self.assertFalse(self.sessions.entries)

    def test_missing_lane_or_checkpoint_in_wording_cannot_hide_a_conflict(self):
        span = {"universe": "Universe 2", "lane": "Arik–Span", "id": "S081"}
        requests = (
            "Inspect the reaction window at S076.",
            "Show the canon authority discrepancy in Arik Hell.",
            "Show the source-binding report at S076.",
        )
        for request in requests:
            with self.subTest(request=request):
                response = self.sessions.route(LIVE_SCOPE, request, source_readback={"context": span})
                self.assertEqual(response["status"], "invalid_request", response)
        self.assertFalse(self.sessions.entries)

    def test_universe_one_wording_does_not_resolve_into_universe_two(self):
        for label in ("U1", "Universe 1"):
            with self.subTest(label=label):
                response = self.sessions.route(LIVE_SCOPE, f"For {label}, show the reaction window at Arik Hell S076.")
                self.assertEqual(response["status"], "invalid_request", response)
        self.assertFalse(self.sessions.entries)

    def test_unsupported_explicit_lanes_cannot_use_a_hell_context(self):
        for label in ("Arik Three Teeth Skerry", "Jörmun eastern Anauroch", "Drazekh"):
            with self.subTest(label=label):
                response = self.sessions.route(LIVE_SCOPE, f"Show the reaction window in {label}",
                                               source_readback={"context": CONTEXT})
                self.assertEqual(response["status"], "invalid_request", response)
        self.assertFalse(self.sessions.entries)

    def test_compound_inspection_keeps_both_route_groups(self):
        response = self.sessions.route(LIVE_SCOPE, "Show the reaction window and NPC obligations at Arik Hell S076")
        self.assertEqual(response["status"], "inspection_required")
        self.assertEqual(set(response["candidates"]), {"inspect_reaction_windows", "inspect_npc_substitutions"})
        self.assertEqual(_find("The resume card and character sheet disagree on Arik's XP. Which value governs?"),
                         ["inspect_authority_discrepancies"])

    def test_nemesis_probe_separates_provider_npc_and_save_failures(self):
        probe = _native_source_probe({"nemesis": {"campaign_id": "universe-2", "npc_ids": ["dorn"]}})
        outcomes = (
            ({"status": "unavailable"}, "unavailable", "unavailable"),
            ({"status": "needs_migration"}, "not_accessible", "needs_migration"),
            ({"status": "not_found", "error": "Campaign save not found"}, "not_found", "save_not_found"),
            ({"status": "not_found", "error": "NPC not found in this campaign save"}, "not_accessible", "npc_not_found"),
        )
        for response, state, provider_state in outcomes:
            with patch("scripts.gm_nemesis.inspect_nemesis_npc", return_value=response) as reader:
                self.assertEqual(probe({"id": "nemesis_save", "kind": "nemesis_save"}, {}, CONTEXT),
                                 {"state": state, "provider_state": provider_state})
                reader.assert_called_once_with("universe-2", "dorn")

    def test_lost_source_and_skill_responses_replay_the_same_segments(self):
        bodies = self.held_packets()
        result = self.sessions.route(LIVE_SCOPE, "Show the reaction window at Arik Hell S076")
        while result["status"] == "collecting_sources":
            args = result["next_call"]["arguments"]
            args["source_readback"]["pages"] = {row["url"]: bodies[row["url"]] for row in result["next_reads"]}
            result = self.sessions.route(**args)
        self.assertEqual(result["status"], "reading_skills", result)
        self.assertEqual(result["skill_cursor"], 0)
        self.assertEqual(self.sessions.route(**args), result)
        premature = result["next_call"]["arguments"]
        self.assertEqual(self.sessions.route(**(premature | {"source_readback":
                         premature["source_readback"] | {"skill_cursor": result["skill_characters"]}}))["status"],
                         "invalid_request")
        delivered = 0
        while result["status"] == "reading_skills":
            self.assertEqual(result["skill_cursor"], delivered)
            delivered = result["end_cursor"]
            args = result["next_call"]["arguments"]
            self.assertEqual(args["source_readback"]["skill_cursor"], delivered)
            result = self.sessions.route(**args)
            self.assertEqual(self.sessions.route(**args), result)
        self.assertEqual(result["status"], "inspected", result)
        self.assertEqual(result["operation_status"], "evidence_required")

    def test_original_page_and_database_identity_and_completeness(self):
        url = PAGES["artifacts"]
        obj = original(url, "Complete source", include_id=False)
        self.assertEqual(_original_page(url, obj)["text"], "Complete source")
        with self.assertRaises(ValueError):
            _original_page(url, obj | {"complete_section": True})
        with self.assertRaises(ValueError):
            _original_page(PAGES["locations"], obj)
        db = obj | {"metadata": {"type": "database"},
                    "text": f'<database url="{url}">Original database description</database>'}
        self.assertIn("Original database description", _original_page(url, db)["text"])
        with self.assertRaises(ValueError):
            _original_page(url, db | {"truncated": True})

    def test_property_only_notion_row_keeps_native_authority(self):
        url = PAGES["triggers"]
        row = original(url, "")
        row["text"] = (f'Here is the fetch:\n<page url="{url}">\n'
                       '<ancestor-path><parent>Trigger register</parent></ancestor-path>\n'
                       '<properties>{"Status":"Fired"}</properties><iconMetadata>null</iconMetadata>\n'
                       '<blank-page>This page is blank and has no content.</blank-page>\n</page>\n'
                       '<parent-data-source-schema>Schema</parent-data-source-schema>')
        opened = _original_page(url, row)
        self.assertIn('{"Status":"Fired"}', opened["text"])
        self.assertEqual(opened["native_properties"], '{"Status":"Fired"}')
        with self.assertRaises(ValueError):
            _original_page(url, row | {"archived": True})

    @unittest.skipUnless(find_spec("mcp"), "MCP SDK required")
    def test_installed_manifest_uses_actual_registry_and_has_no_fixture_scope(self):
        from mcp.server.fastmcp import FastMCP

        server = FastMCP("test-registry")
        calls = []

        def read_sheet(path, *, method):
            calls.append((path, method))
            return {"object": "page", "id": SHEET.rsplit("/", 1)[1]}

        scopes = {LIVE_SCOPE: {"campaign_inspections": True, "sheets": {"Arik": SHEET},
                               "installation": {"client": "test-client", "release": "test-release"}}}
        add_campaign_inspection_tool(server, scopes, source_reader=read_sheet)
        run = server._tool_manager.get_tool("route_campaign_inspection").fn
        result = run(LIVE_SCOPE, "Which GM tools are installed?")
        self.assertEqual(result["operation_status"], "listed")
        self.assertEqual(result["result"]["client"], "test-client")
        self.assertEqual(result["result"]["backend_operation_count"], 32)
        self.assertEqual(result["result"]["mcp_operation_count"], 1)
        self.assertIsNone(result["result"]["verification"])
        self.assertEqual(run("hosted-acceptance", "Installed capability manifest")["status"], "not_configured")
        source = run(LIVE_SCOPE, "Source-binding report for Arik Hell S076")
        self.assertEqual(source["operation_status"], "read", source)
        self.assertEqual(calls, [(f"/pages/{SHEET.rsplit('/', 1)[1]}", "GET")])
        self.assertEqual(source["result"]["dependencies"][0]["source"]["id"], "sheet:Arik")

    def test_project_comparison_cannot_replay_write_tools_or_invent_a_project_receipt(self):
        request = "Compare the same Arik Hell S076 read in Archivist and Claude"
        first = self.sessions.route(LIVE_SCOPE, request)
        self.assertEqual(first["status"], "inputs_required", first)
        args = first["next_call"]["arguments"]
        args["source_readback"]["inputs"] = {"context": first["context"],
             "case": {"operation": "record_campaign_change", "input": {}}}
        self.assertEqual(self.sessions.route(**args)["status"], "invalid_request")
        args["source_readback"]["inputs"]["case"]["operation"] = "read_gm_npc"
        args["source_readback"]["inputs"]["case"]["input"] = {"scope": "hosted-acceptance"}
        self.assertEqual(self.sessions.route(**args)["status"], "invalid_request")
        args["source_readback"]["inputs"]["case"]["input"] = {"scope": LIVE_SCOPE}
        result = self.sessions.route(**args)
        self.assertEqual(result["operation_status"], "evidence_required", result)
        self.assertFalse(result["result"]["actual_projects_verified"])

    def test_s076_natural_request_opens_authority_delivers_skills_then_reconstructs(self):
        packets = {url: original(url, packet["text"]) for url, packet in workflow_source_packets().items()}
        packets[PAGES["lane_router"]] = original(PAGES["lane_router"], EXCERPTS["lane_router"], "Lane Router")
        snapshot = f"\nSnapshot authority. Read [recorded close]({CLOSE})."
        packets[HELL_CARD] = original(HELL_CARD, EXCERPTS["resume_card"] + snapshot, "Arik — Avernus S076")
        packets[CLOSE] = original(CLOSE, EXCERPTS["recovered_close"], "Arik Session S076 Recovered Canon Close")
        packets[SHEET] = original(SHEET, EXCERPTS["sheet"], "Ratified Arik sheet")

        first = self.sessions.route(LIVE_SCOPE, "Reconstruct the historical state at Arik Hell S076")
        self.assertEqual(first["status"], "collecting_sources")
        changed = self.sessions.route(LIVE_SCOPE, "Reconstruct a different historical state at Arik Hell S076",
                                      source_readback={"inspection_id": first["inspection_id"]})
        self.assertEqual(changed["status"], "invalid_request")
        result, delivered = self.consume(first, packets)
        self.assertEqual(result["status"], "inspected", result)
        self.assertEqual(result["operation_status"], "partial", result)
        self.assertEqual(result["result"]["state"]["sheet"]["bab"]["value"], 14)
        self.assertEqual(result["result"]["state"]["sheet"]["hp_current"]["status"], "unknown")
        self.assertEqual((result["writes"], result["rolls"], result["time_advanced"], result["played"]), (0, 0, False, False))
        self.assertEqual({row["skill"] for row in delivered}, {
            "campaign-dispatch", "surface-campaign-master-gm", "campaign-session-protocol"})
        self.assertEqual(sum(len(row["content"]) for row in delivered),
                         max(row["end"] for row in result["skill_manifest"]))
        self.assertFalse(result["host_read_or_application_verified"])

    def test_typed_inputs_demand_opened_evidence_binding(self):
        bodies = {url: original(url, data["text"]) for url, data in workflow_source_packets().items()}
        name = "inspect_advancement"
        request = "Reconcile earned advancement"
        start = self.sessions.route(LIVE_SCOPE, request, inspection=name, source_readback={"context": CONTEXT})
        result, _ = self.consume(start, bodies)
        self.assertEqual(result["status"], "inputs_required", result)
        args = result["next_call"]["arguments"]
        args["source_readback"] |= {"inputs": {"context": CONTEXT, "sources": {
            "ghost": {"kind": "checkpoint", "url": CLOSE, "locator": "Old close"}}},
            "bindings": {"ghost": "No such statement appears in the original."}}
        refused = self.sessions.route(**args)
        self.assertEqual(refused["status"], "invalid_request", refused)
        self.assertIn("missing from its opened source", refused["error"])

    def held_packets(self, register="U2 CLOSE CURSOR 000000"):
        bodies = {url: original(url, packet["text"]) for url, packet in workflow_source_packets().items()}
        lane = PAGES["lane_router"]
        bodies[lane] = original(lane, EXCERPTS["lane_router"] + "\nS076 Hell Day 7 is held at Skyreach.", "Lane Router")
        card = (EXCERPTS["resume_card"] + f"\nSnapshot authority. Read [the S076 boot]({BOOT}) and [recovered close]({CLOSE})."
                "\nRun Mode A. Do not rerun Phase 0 and do not advance the date.")
        bodies[HELL_CARD] = original(HELL_CARD, card, "Arik — Avernus, Day 7 Hammer 1495 DR")
        bodies[BOOT] = original(BOOT, "## Exact scene boundary\nThe team is inbound and has not yet landed.\n"
                                "## Mode A — Continue S076 before formal close\nDo not rerun Phase 0. Do not advance the date.",
                                "Arik — Post-S076 Recovery Boot")
        bodies[CLOSE] = original(CLOSE, EXCERPTS["recovered_close"], "Arik Session S076 Recovered Canon Close")
        url = PAGES["shared_close_register"]
        bodies[url] = original(url, register, "Shared played close register")
        return bodies

    def test_held_s076_reactions_return_missing_evidence_receipt_without_fake_event(self):
        start = self.sessions.route(LIVE_SCOPE, "What can interrupt Arik Hell S076?")
        result, _ = self.consume(start, self.held_packets())
        self.assertEqual((result["status"], result["operation_status"]), ("inspected", "evidence_required"), result)
        self.assertEqual(result["result"]["next_windows"], [])
        self.assertFalse(result["result"]["freeze"]["debrief_occurred"])
        self.assertIn("original pending event", result["result"]["missing"][0])
        self.assertEqual((result["writes"], result["rolls"], result["time_advanced"]), (0, 0, False))

    def test_held_s076_partial_close_reopens_and_validates_register_before_claiming_absence(self):
        for cursor, verified in (("U2 CLOSE CURSOR 000000", True), ("U2 CLOSE CURSOR 000001", False)):
            with self.subTest(cursor=cursor):
                start = self.sessions.route(LIVE_SCOPE, "What is left in the partially filed close at Arik Hell S076?")
                result, _ = self.consume(start, self.held_packets(register=cursor))
                self.assertEqual((result["status"], result["operation_status"]), ("inspected", "coverage_needed"), result)
                self.assertEqual(result["result"]["resume_plan"], [])
                register = result["result"]["register"]
                self.assertEqual(register["verified"], verified)
                if verified:
                    self.assertEqual((register["cursor"], register["accepted_s076_close_receipt"]), (cursor, False))
                else:
                    self.assertNotIn("accepted_s076_close_receipt", register)
                self.assertEqual((result["writes"], result["rolls"], result["time_advanced"]), (0, 0, False))

    def test_hold_keeps_accepted_register_receipt_and_can_take_exact_reaction_input(self):
        registered = base64.b64encode(zlib.compress(json.dumps(["S076", {
            "source": CLOSE, "heading": "Synthetic accepted close", "fingerprint": "x", "effect_ids": [],
        }]).encode())).decode()
        register = f"U2R 000001 0000 {registered}\nU2 CLOSE CURSOR 000001"
        start = self.sessions.route(LIVE_SCOPE, "Check the partially filed close for Arik Hell S076")
        close, _ = self.consume(start, self.held_packets(register=register))
        self.assertTrue(close["result"]["register"]["accepted_s076_close_receipt"])
        self.assertEqual(close["result"]["resume_plan"], [])

        request = "Inspect reaction windows for Arik Hell S076"
        context = CONTEXT | {"id": "S076"}
        inputs = reaction_packet() | {"context": context, "sources": {
            "checkpoint": {"kind": "checkpoint", "context": context, "url": CLOSE, "locator": "Fixture"},
            "rules": {"kind": "rule", "url": PAGES["fused_chassis"], "locator": "Fixture rule"},
        }}
        original_evidence = json.dumps({"format": "gm-inspection-evidence-v1", "inspection": "inspect_reaction_windows",
                                        "context": context, "request": inputs}, ensure_ascii=False)
        bodies = self.held_packets()
        bodies[CLOSE] = original(CLOSE, EXCERPTS["recovered_close"] +
                                 "\n\n## Synthetic captured reaction evidence\n\n" + original_evidence,
                                 "Arik Session S076 Recovered Canon Close")
        start = self.sessions.route(LIVE_SCOPE, request)
        held, _ = self.consume(start, bodies)
        self.assertEqual(held["operation_status"], "evidence_required")
        readback = {"inspection_id": held["inspection_id"], "preparation": held["preparation"], "inputs": inputs,
                    "bindings": {"checkpoint": "- No debrief has occurred.", "rules": "Synthetic source for fused_chassis"}}
        unbound = self.sessions.route(LIVE_SCOPE, request, source_readback=readback)
        self.assertEqual(unbound["operation_status"], "evidence_required", unbound)
        self.assertEqual(unbound["result"]["missing_bindings"][0]["source_id"], "checkpoint")
        readback["bindings"]["checkpoint"] = original_evidence
        result = self.sessions.route(LIVE_SCOPE, request, source_readback=readback)
        self.assertEqual(result["operation_status"], "no_open_window", result)
        self.assertNotIn("freeze", result["result"])

    def test_procedure_uses_target_workflow_and_opens_its_sources(self):
        request = "Run a pre-response procedure check for the military watch at Arik Hell S076."
        missing = self.sessions.route(LIVE_SCOPE, request)
        self.assertEqual(missing["status"], "target_required", missing)
        start = self.sessions.route(LIVE_SCOPE, request, source_readback={"target_inspection": "inspect_npc_substitutions"})
        wrong = self.sessions.route(LIVE_SCOPE, request, source_readback={"inspection_id": start["inspection_id"],
                                    "target_inspection": "inspect_live_loadout"})
        self.assertEqual(wrong["status"], "invalid_request", wrong)
        prepared, _ = self.consume(start, self.held_packets())
        self.assertEqual(prepared["status"], "inputs_required", prepared)
        self.assertEqual(prepared["target_inspection"], "inspect_npc_substitutions")
        self.assertIn("hybrid-military-ops", {row["skill"] for row in prepared["skill_manifest"]})
        self.assertIn("npc_register", {row["role"] for row in prepared["authority"]["reads"]})

    def test_wrong_readback_keys_name_the_field_and_correct_shape(self):
        result = self.sessions.route(LIVE_SCOPE, "What can interrupt Arik Hell S076?",
                                     source_readback={"packet": {}, "submit": True})
        self.assertEqual(result["status"], "invalid_request")
        self.assertIn("Unexpected source_readback keys packet, submit", result["error"])
        self.assertIn("preparation, inputs, bindings", result["error"])
