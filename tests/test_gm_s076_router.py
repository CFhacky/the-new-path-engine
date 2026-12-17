import unittest

from scripts.gm_s076_router import CONTEXT, matches_s076_recovery, route_s076_recovery


CARD, BOOT, CLOSE = (
    f"https://app.notion.com/p/{number:032x}" for number in range(1, 4)
)


def fixture_page(url, title, text):
    return {"url": url, "title": title, "text": text}


def fixture_trigger(identifier, title, status="Armed", **changes):
    return {"id": f"TR-{identifier}", "page_id": f"register-{identifier}",
            "url": f"https://app.notion.com/p/{identifier:032x}", "Trigger": title, "Status": status,
            "Arc": [CONTEXT["lane"]], "Clock": "Session count", "Check At": ["Session open"],
            "Fired in lanes": [], **changes}


def fixture_bundle():
    return {"complete": True, "reads": [{"method": "Notion API", "url": CLOSE}],
            "pages": {
                "lane": fixture_page(CARD, "Arik — Avernus, Day 8 Hammer 1495 DR", "The team is inbound."),
                "snapshot_authority_1": fixture_page(BOOT, "ARIK — POST-S076 RECOVERY BOOT", """
## 2. Freeze before prose
### Exact scene boundary
- The team is inbound and has not landed in played text.
## 3. Safe continuation modes
### Mode A — Continue S076 before formal close
- Do not rerun Phase 0.
- Do not advance the date.
## 6. Prohibitions
- Keep the next decision in the player's hands.
"""),
                "snapshot_authority_2": fixture_page(CLOSE, "ARIK SESSION S076 — RECOVERED CANON CLOSE", """
## 4. Played events
### Testing the gorge
- The team found a spent blue torch.
## 5. Bound mechanical results
Test roll | held result | no reroll
## 6. Character, NPC, and organization deltas
### Arik
- Ordered the inquiry.
### Elio and Sera
- The two witnesses examined the torch.
### Regna / Courser force
- Regna prepared the landing grid.
### Malen / Fia
- Malen maintains the records.
- Fia coordinates the watch.
## 7. Knowledge and dramatic-irony state at the stop
### Arik knows
- The test expedition has departed.
### Arik does not yet know in played text
- A spent blue torch lay on the track.
### Investigation team knows
Elio and Sera examined the torch.
## 8. Threat and clock deltas
- Preserve the stopped clock.
## 11. Exact next opening state
Day 8 Hammer 1495 DR, midday Hell-cycle.
- The team remains inbound and has not yet landed in played text.
- No debrief has occurred.
"""),
            }, "trigger_rows": [
                fixture_trigger(11, "The test team lands and gives a debrief"),
                fixture_trigger(12, "A later reply", **{"Clock": "Hell Day", "Roll": "Each session open from Hell Day 25"}),
                fixture_trigger(13, "The old test roll (OVERDUE)", "Fired", **{
                    "Clock": "Hell Day", "Fired in lanes": [CONTEXT["lane"]],
                    "Fired log": "Arik–Hell · test session · Day 5"}),
                fixture_trigger(14, "An expected gate", "Gated", **{"Gated By": ["register-11"]}),
                fixture_trigger(15, "Bookkeeping", **{"Check At": ["Session close"]}),
                fixture_trigger(16, "Another lane's clock", **{"Arc": ["Arik–Span", "Cross-arc"], "Clock": "Span hour"}),
            ], "deferred_rows": [{"url": CLOSE, "Subject": "Seated test die", "Status": "Waiting"}]}


class S076RouterTests(unittest.TestCase):
    def route(self, message, bundle=None):
        self.calls = []

        def load_skill(**kwargs):
            self.calls.append(kwargs)
            skill = kwargs["skill"]
            return {"complete": True, "skill": skill, "revision": "pinned", "files": [{"path": "SKILL.md"}]}

        return route_s076_recovery(message, read_sources=lambda: bundle if bundle is not None else fixture_bundle(),
                                   load_skill=load_skill)

    def test_ordinary_language_reads_roles_and_preserves_the_freeze(self):
        report = self.route("Where did we stop? Get the scene ready and leave it frozen.")
        self.assertEqual(report["status"], "prepared", report)
        self.assertEqual(report["freeze"]["day"], 8)
        self.assertEqual(report["freeze"]["mode"], "A")
        self.assertEqual({"Arik", "Elio", "Sera", "Regna", "Malen", "Fia"},
                         {role["actor"] for role in report["npc_roles"]})
        records = {row["actor"]: row["recorded_role_and_state"] for row in report["npc_roles"]}
        self.assertEqual(records["Fia"], ["Fia coordinates the watch."])
        self.assertEqual(report["events_played"][0]["entries"], ["The team found a spent blue torch."])
        self.assertIsNone(report["knowledge"]["disclosure_audit"]["player_safe_draft"])
        self.assertEqual(report["knowledge"]["not_yet_delivered_to_arik"], ["A spent blue torch lay on the track."])
        self.assertEqual(report["knowledge"]["disclosure_audit"]["status"], "revise_draft")
        self.assertEqual(report["tools_run"], ["read_s076_sources", "load_gm_skill", "trigger_status", "check_player_knowledge"])
        self.assertEqual(self.calls[1], {"skill": "surface-campaign-master-gm", "arc": "arik-north"})
        self.assertEqual((report["writes"], report["rolls"], report["played"], report["time_advanced"]), (0, 0, False, False))
        self.assertRegex(report["receipt_sha256"], "^[0-9a-f]{64}$")

    def test_gated_and_resolved_rows_are_not_rerolled(self):
        report = self.route("Check Arik’s next beat.")
        queue = report["trigger_report"]
        self.assertEqual(queue["counts"], {"armed": 4, "may_fire": 3, "context_only": 1})
        self.assertEqual(queue["frozen_opening"]["id"], "TR-11")
        self.assertEqual(queue["groups"]["later_hell_day"][0]["earliest_day"], 25)
        self.assertEqual(queue["groups"]["recorded_in_lane"][0]["check"], "recorded_fired")
        self.assertEqual(queue["groups"]["gated"][0]["gated_by"], ["register-11"])
        self.assertEqual(queue["groups"]["at_lawful_close"][0]["id"], "TR-15")
        self.assertEqual(report["deferred_dice"][0]["Status"], "Waiting")
        self.assertNotIn("other_lane_or_clock", queue["groups"])

    def test_missing_or_stale_authority_holds_before_skill_reads(self):
        missing = self.route("Check the S076 recovery.", {"complete": False, "errors": ["missing"]})
        self.assertEqual(missing["status"], "source_required")
        self.assertEqual(missing["errors"], ["missing"])
        self.assertFalse(self.calls)
        changed = fixture_bundle()
        changed["pages"]["lane"]["title"] = changed["pages"]["lane"]["title"].replace("Day 8", "Day 9")
        self.assertEqual(self.route("Check Arik’s next beat.", changed)["status"], "source_required")
        self.assertFalse(self.calls)

    def test_explicit_other_lane_does_not_select_the_recovery(self):
        requests = ("Resume Shi’van’s scene.", "Resume Arik Span at the current decision.",
                    "Resume the Span ROC after the fall.", "Where did we leave off in Waterdeep?",
                    "Resume Arik on the surface.", "Resume Jörmun in Eastern Anauroch.",
                    "Where did we stop with Drazekh?", "For U1, where are we at Arik Hell?")
        for request in requests:
            with self.subTest(request=request):
                self.assertFalse(matches_s076_recovery(request))
        self.assertEqual(self.route("Resume Arik’s S081 encounter.")["status"], "outside_scope")
        self.assertFalse(self.calls)

    def test_generic_check_does_not_select_the_recovery(self):
        self.assertEqual(self.route("Check the weight of Arik's equipment.")["status"], "outside_scope")
        self.assertFalse(matches_s076_recovery("What was Arik’s base attack bonus in Avernus?"))
        self.assertFalse(matches_s076_recovery("Recap the economic project."))
        self.assertFalse(self.calls)

    def test_project_readback_is_not_attributed_to_the_service_credential(self):
        bundle = fixture_bundle()
        bundle["reads"] = [{"method": "Project Notion query", "url": CLOSE}]
        report = self.route("Check the next scene.", bundle)
        self.assertEqual(report["evidence_input"], "project_notion_readback")
        self.assertEqual(report["tools_run"][0], "validate_project_notion_readback")
        self.assertEqual(report["source_methods"], ["Project Notion query"])
