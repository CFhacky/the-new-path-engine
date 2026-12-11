import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import gm_catalog, gm_planning, gm_tools, gm_shared_close
from scripts.gm_close import reconcile_session_close


class IndexedRouting(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.url="https://app.notion.com/p/"+"a"*32
        (root/"index.md").write_text("| The bridge | TEST • day 4 | Gated | Wait for permission | Test | [Source]("+self.url+") |",encoding="utf-8")
        (root/"profile.json").write_text(json.dumps({"The bridge":{"lanes":["Test"],"places":["Quay"],"clock":{"day":[4]},
             "requires":{"permit":True},"anchor":"A permit is required before crossing","skill":"world-texture-engine"}}))
        self.env=patch.dict(os.environ,{"GM_TOOLS_ADVENTURE_INDEX":str(root/"index.md"),"GM_TOOLS_ROUTE_PROFILE":str(root/"profile.json")})
        self.env.start()
        self.addCleanup(self.env.stop)
    def ask(self, **kw):
        args=dict(lane="Test",location="Lower Quay",clock={"day":4},load_skills=False,
                  source_reads={self.url:{"text":"A permit is required before crossing.","complete":True}})
        return gm_planning.check_adventure_branch(**(args|kw))
    def test_three_states(self):
        self.assertEqual(self.ask()["matches"][0]["status"],"uncertain")
        self.assertEqual(self.ask(route_facts={"permit":False})["matches"][0]["status"],"blocked")
        self.assertEqual(self.ask(route_facts={"permit":True})["matches"][0]["status"],"available")
    def test_clock_lane_location_and_missing_source(self):
        self.assertEqual(self.ask(clock={"day":5})["matches"][0]["status"],"blocked")
        for kw in (dict(location="Elsewhere"),dict(lane="Other")):
            self.assertFalse(self.ask(**kw)["matches"])
        self.assertEqual(self.ask(source_reads={self.url:{"text":"truncated","complete":False}},route_facts={"permit":True})["sources_to_open"],[self.url])
    def test_preferred_catalog_and_route_calls_loader(self):
        self.assertEqual(len(gm_tools.SKILLS),54)
        self.assertEqual(gm_tools.SKILLS["campaign-dispatch"][0],gm_tools.VAULT)
        with patch.object(gm_tools,"github_file",return_value=("actually read", "sha","digest")):
            result=self.ask(route_facts={"permit":True},load_skills=True)
        self.assertEqual(result["skills_opened"]["world-texture-engine"]["files"][0]["content"],"actually read")
    def test_changed_governing_wording_stops_automatic_result(self):
        self.assertEqual(self.ask(source_reads={self.url:{"text":"New ruling","complete":True}},route_facts={"permit":True})["matches"][0]["status"],"uncertain")

    def set_route_options(self, **options):
        path = Path(os.environ["GM_TOOLS_ROUTE_PROFILE"])
        profile = json.loads(path.read_text())
        profile["The bridge"].update(options)
        path.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")

    def test_scoped_arik_routes_legacy_profile_and_compares_native_clock(self):
        self.set_route_options(lanes=["Arik"], clock={"domain": ["hell"], "day": [7], "year": [1495]})
        hell_clock = {"day": 7, "year": 1495, "domain": "hell"}
        for lane in ("Arik", "Arik–Hell", "Arik Avernus"):
            with self.subTest(lane=lane):
                result = self.ask(lane=lane, clock=hell_clock, route_facts={"permit": True})
                self.assertEqual(result["matches"][0]["status"], "available")
                self.assertEqual((result["lane"], result["clock"]), (lane, hell_clock))
        span_clock = {"day": 7, "year": 1496, "domain": "span"}
        result = self.ask(lane="Arik–Span", clock=span_clock, route_facts={"permit": True})
        self.assertEqual(result["matches"][0]["status"], "blocked")
        self.assertEqual(set(result["matches"][0]["failed"]), {"clock.domain", "clock.year"})
        self.assertEqual(result["clock"], span_clock)

    def test_explicit_scope_constrains_legacy_family_fallback(self):
        self.set_route_options(lanes=["Arik", "Arik–Span"], clock={"domain": ["span"], "day": [4]})
        span_clock = {"domain": "span", "day": 4}
        for lane in ("Arik", "Arik–Span", "Arik Span ROC"):
            with self.subTest(lane=lane):
                result = self.ask(lane=lane, clock=span_clock, route_facts={"permit": True})
                self.assertEqual(result["matches"][0]["status"], "available")
        self.assertEqual(self.ask(lane="Arik–Hell", clock=span_clock)["matches"], [])
        self.assertEqual(self.ask(lane="Arik–surface", clock=span_clock)["matches"], [])
        self.set_route_options(lanes=["Arik–Span"])
        self.assertEqual(self.ask(lane="Arik", clock=span_clock)["matches"], [])

    def test_waterdeep_alias_loads_shivans_surface_arc(self):
        self.set_route_options(lanes=["Shi’van"], skill=gm_tools.SURFACE_SKILL)
        with patch.object(gm_tools, "load_gm_skill", return_value={"complete": True}) as loader:
            result = self.ask(lane="Shi’van Waterdeep", route_facts={"permit": True}, load_skills=True)
        self.assertEqual(result["matches"][0]["status"], "available")
        loader.assert_called_once_with(skill=gm_tools.SURFACE_SKILL, arc="shivan-waterdeep")


class SharedRegister(unittest.TestCase):
    def test_fifth_retry_and_conflicting_id(self):
        url="https://example.test/journal"
        state="U2 CLOSE CURSOR 000000"
        for i in range(1,6):
            h=f"Session {i}"
            req=dict(session=f"T{i}",heading=h,source="Test.md",master_markdown=f"# {h}\n## Character development\n- The clerk mastered tally {i}.\n## Future plans\n- Might open shed {i}.",
                     played=True,reviewed=True,save=True,register_url=url)
            plan=reconcile_session_close(**req,shared_register=state)
            self.assertEqual(plan["status"],"shared_edit_ready")
            self.assertEqual(bool(plan["milestone_id"]),i==5)
            edit=plan["content_update"]
            state=state.replace(edit["old_str"],edit["new_str"])
            self.assertEqual(reconcile_session_close(**req,shared_register=state)["status"],"already_closed")
        self.assertEqual(state.count("## Five-session milestone "),1)
        self.assertEqual(len(gm_shared_close.state(state)[1]),5)
        self.assertEqual(reconcile_session_close(**(req|{"master_markdown":"# Session 5\nA different event."}),shared_register=state)["status"],"conflict")

    def test_connector_only_close_can_be_replayed_by_mcp(self):
        req = dict(session="S021",source="fixture.md",heading="Session 21",master_markdown="# Session 21\n## Character development\n- Clerk mastered the book.",
                   played=True,reviewed=True,universe="Universe 2")
        raw="U2J 000001 "+json.dumps(req)+"\nU2 CLOSE CURSOR 000001"
        got=reconcile_session_close(**req,save=True,register_url="https://example.test/log",shared_register=raw)
        self.assertEqual((got["status"],got["ordinal"]),("already_closed",1))
        with self.assertRaises(ValueError):
            gm_shared_close.state(raw.replace('"played": true','"played": false'))
