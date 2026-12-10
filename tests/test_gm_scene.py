"""Live Rust process + SQLite integration. All data is synthetic and scoped to a temp dir."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from scripts import gm_scene as g

@unittest.skipUnless(shutil.which("cargo") or os.environ.get("GM_SCENE_BIN"),"Rust toolchain required")
class SceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("GM_SCENE_BIN"):
            subprocess.run(["cargo","build","--locked","--release","--manifest-path",str(g.ROOT/"native/Cargo.toml"),"--bin","gm-scene"],check=True)
        cls.area=json.loads((g.ROOT/"examples/gm_tools/wharf_area.json").read_text())
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"scene.sqlite3";p=patch.dict(os.environ,{"GM_SCENE_JOURNAL":str(self.path)})
        p.start();self.addCleanup(p.stop);self.l="U2/harbor/days";self.sub="dock chandler"
    def event(self,i,kind,at=1,**data):
        e=dict(kind=kind,source="fixture:played",**data)
        args=(self.l,self.sub,at,i,e);pre=g.remember_scene(*args)
        if pre["status"]=="recorded" or pre["status"]=="already_recorded":return pre
        return g.remember_scene(*args,confirm=pre["confirmation"])
    def profile(self,role="chandler"):
        p=g.engage_npc(self.l,self.sub,0,role,self.area)["proposed_event"]["profile"]
        self.event("id","profile",0,profile=p);return p
    def decide(self,q,at=91):
        return g.decide_npc(self.l,self.sub,at,q)
    def proc(self,op,at=10,**facts):
        r=g.run_gm_procedure(op,self.l,self.sub,at,dict(source="fixture:rule",**facts));self.assertNotIn("error",r);return r
    def test_area_and_persistence(self):
        a=g.engage_npc(self.l,self.sub,0,"chandler",self.area);self.assertEqual(a,g.engage_npc(self.l,self.sub,0,"chandler",self.area));self.assertFalse(self.path.exists())
        self.assertEqual(self.profile(),a["profile"]);self.assertEqual(g.engage_npc(self.l,self.sub,12)["origin"],"remembered")
        self.assertEqual(g.rows("U1/same",self.sub,10),[])
    def test_trade(self):
        self.profile();q={"kind":"trade","buyer":"Arik","good":"rope","quantity":6,"payment":"credit","inventory":{"stock":8,"reserved":4,"source":"fixture:stock"}}
        a=self.decide(q);self.assertEqual((a["available"],a["on_credit"],a["ask_supplier_for"]),(4,4,2))
        q["guarantee"]={"by":"purser","signed":False,"witnessed":True};self.assertEqual(a,self.decide(q))
        q["guarantee"]["signed"]=True;self.assertEqual(self.decide(q)["extra_terms"],"accepted guarantee if found")
        self.event("bill","invoice",actor="Arik",amount=4,good="rope",due=2);self.assertEqual(self.decide(q,2)["arrears"],0);self.assertEqual(self.decide(q)["on_credit"],0)
        self.event("paid","payment",92,actor="Arik",good="rope",invoice="bill");self.assertEqual(self.decide(q,93)["arrears"],0);self.assertEqual(self.decide(q,91)["arrears"],4)
    def test_registered_area_and_offline_return(self):
        root=Path(self.tmp.name);(root/"area.json").write_text(json.dumps(self.area))
        registry=root/"places.json";registry.write_text(json.dumps({"harbor":{"file":"area.json"}}))
        with patch.dict(os.environ,{"GM_SCENE_AREAS":str(registry)}):
            a=g.engage_npc(self.l,self.sub,0,role="porter",area_key="harbor")
            self.assertEqual(a["profile"]["work"],"porter");self.event("P","profile",0,profile=a["profile"])
            registry.unlink();self.assertEqual(g.engage_npc(self.l,self.sub,4,area_key="harbor")["origin"],"remembered")
    def test_notion_area_requires_one_complete_record(self):
        root=Path(self.tmp.name);registry=root/"places.json";registry.write_text(json.dumps({"harbor":{"notion_page":"32e03cd9-3827-466f-8a65-6425a3bf3a3a"}}))
        block={"text":json.dumps(self.area),"url":"https://example.invalid/source-block"}
        with patch.dict(os.environ,{"GM_SCENE_AREAS":str(registry)}),patch("scripts.gm_notion.page_text") as read:
            read.return_value=(None,{},[block],True);self.assertEqual(g.area_pack("harbor")["source"],block["url"])
            read.return_value=(None,{},[block],False)
            with self.assertRaisesRegex(ValueError,"one complete"):g.area_pack("harbor")
    def test_civilian_uses_own_beliefs(self):
        self.profile("porter");q={"kind":"request","topic":"look for a lost parcel"}
        a=self.decide(q);self.assertEqual(a["action"],"offer to check personally");self.assertIn("apprentice safe",a["waiting"][0]["missing"])
        self.event("safe","belief",observer=self.sub,fact="apprentice safe",value=True,basis="firsthand");self.assertIn("apprentice to check",self.decide(q)["action"])
    def test_favor(self):
        self.profile();route=lambda n:dict(via="known office",reachable=True,minutes=n)
        q=dict(kind="favor",need_open=True,own_resources_suffice=False,job="cart",within=60,routes={"Arik":route(25),"Nella":route(25),"carter":route(15)})
        obs=dict(observer=self.sub,domain="cart",voluntary=True,costly=True,helped=True)
        self.assertEqual(self.decide(q)["who"],"carter")
        self.event("rumor","observation",actor="Arik",basis="hearsay",**obs);self.assertEqual(self.decide(q)["who"],"carter")
        self.event("witness","observation",actor="Nella",basis="firsthand",**obs);self.assertEqual(self.decide(q)["who"],"Nella")
        q["within"]=20;self.assertEqual(self.decide(q)["who"],"carter");q["own_resources_suffice"]=True;self.assertEqual(self.decide(q)["action"],"use own resources")
        q["need_open"]=False;self.assertEqual(self.decide(q)["action"],"none")
    def test_retries_and_receipts(self):
        self.event("X","effect",key="hazard");self.assertEqual(self.event("X","effect",key="hazard")["status"],"already_recorded")
        with self.assertRaises(ValueError):self.event("X","effect",key="other")
        with self.assertRaises(ValueError):self.event("Y","effect",key="hazard")
        with self.assertRaises(ValueError):self.event("Z","observation",actor="A",observer="another",basis="firsthand",domain="cart",voluntary=True,costly=True,helped=True)
        ev=dict(source="fixture",kind="effect",key="unique");args=self.l,self.sub,2,"z",ev
        p=g.remember_scene(*args);self.event("W","effect",key="third")
        with self.assertRaises(ValueError):g.remember_scene(*args,confirm=p["confirmation"])
    def test_same_first_write_from_two_clients(self):
        from concurrent.futures import ThreadPoolExecutor
        e={"kind":"effect","key":"cold-10","source":"fixture"}
        args=(self.l,self.sub,10,"roll-10",e)
        t=g.remember_scene(*args)["confirmation"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b=list(pool.map(lambda _:g.remember_scene(*args,confirm=t)["status"],[1,2]))
        self.assertEqual(sorted([a,b]),["already_recorded","recorded"])
        self.assertEqual(len(g.rows(self.l,self.sub,10)),1)
    def test_same_witnessed_deed_follows_the_person_not_the_protagonist(self):
        q={"kind":"favor","need_open":True,"own_resources_suffice":False,"job":"cart","within":60,
           "routes":{w:{"via":"known route","reachable":True,"minutes":10} for w in ("Arik","Nella","carter")}}
        for person in ("Arik","Nella"):
            self.sub="shop-"+person;self.profile()
            base=dict(actor=person,observer=self.sub,domain="cart",voluntary=True,costly=True,helped=True,basis="firsthand")
            self.event("ordinary","observation",2,**(base|{"costly":False}))
            self.assertEqual(self.decide(q)["who"],"carter")
            self.event("return","observation",3,**base);self.assertEqual(self.decide(q)["who"],person)
            self.assertEqual(self.decide(q,2)["who"],"carter")
            rr=dict(q["routes"]);rr.pop(person);self.assertEqual(self.decide(q|{"routes":rr})["who"],"carter")
    def test_contact(self):
        a=dict(observer="Arik",target="hidden watcher",cues=[dict(resolution="perceived",percept="boot scrape",identifies=False,pinpoints=False)])
        b=dict(observer="watcher",target="Arik",perceived_identity="lantern bearer",location="doorway",cues=[dict(resolution="perceived",percept="lantern",identifies=True,pinpoints=True)])
        c=dict(observer="rear guard",target="watcher",cues=[dict(resolution="pending",check="Listen")])
        r=self.proc("first_contact",observations=[a,b,c]);self.assertNotIn("watcher",json.dumps(r["views"]["Arik"]));self.assertIsNone(r["views"]["Arik"][0]["location"]);self.assertEqual(r["opening_awareness"]["rear guard"],"pending check")
        a["location"]="alcove";a["cues"][0]["pinpoints"]=True;self.assertEqual(self.proc("first_contact",observations=[a])["views"]["Arik"][0]["location"],"alcove")
        c["cues"]=[];r=self.proc("first_contact",observations=[a,c],opening_rule="dmg35_surprise")
        self.assertTrue(r["surprise_round"]);self.assertEqual(r["aware_eligible_if_surprise_round"],["Arik"])
    def test_divination(self):
        q=dict(ability="consult",question="Who has the key?",answer_source="witness",reach="yes",ward="clear",knowledge="knows",permitted_answer="The keeper")
        self.assertEqual(self.proc("divination",**q)["player"]["answer"],"The keeper")
        q["knowledge"]="does_not_know";self.assertIsNone(self.proc("divination",**q)["player"]["answer"])
        q.update(knowledge="knows",ward="blocks",ward_source="fixture:ward");self.assertNotIn("keeper",json.dumps(self.proc("divination",**q)["player"]))
    def test_exposure(self):
        q=dict(actor="A",hazard="cold",clock="minutes",start=0,interval=5,protected=[{"from":0,"until":7}],check="cold check")
        a=self.proc("exposure",15,**q);self.assertEqual([v["at"] for v in a["due"]],[10,15])
        self.event("receipt","effect",10,key=a["due"][0]["key"]);self.assertEqual([v["at"] for v in self.proc("exposure",15,**q)["due"]],[15])
        q["actor"]="B";q["protected"]=[];self.assertEqual(len(self.proc("exposure",15,**q)["due"]),3);q["end"]=12;self.assertIsNone(self.proc("exposure",25,**q)["next_boundary"])
    def respiratory_facts(self, book, gear, **overrides):
        import fight
        from scripts.importers.translated import slug

        short_selector = "tr-" + slug(gear)
        selector = short_selector + "-from-" + book + "-wh40krp-gear"
        if selector not in fight.addable("tr-"):
            selector = short_selector
        report, _ = fight.sheet("hobgoblin+" + selector, {})
        self.assertEqual(slug(report["card"]["noncombat"][gear]["book"]), book)
        equipment = dict(card=report["card"], gear=gear, worn_from=0, route="inhaled_gas",
                         system="3.5e", target=16, base=4)
        equipment.update(overrides)
        return dict(actor="A", hazard="test exposure", clock="seconds", start=0, interval=6,
                    protected=[], check="resist exposure", respiratory=equipment)

    def test_respiratory_gear_preserves_edition_and_route(self):
        for book in ("black-crusade-core-rulebook", "dark-heresy-core-rulebook",
                     "only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(book=book):
                facts = self.respiratory_facts(book, "Filtration Plugs", quality="good")
                result = self.proc("exposure", 6, **facts)
                extended = book.startswith(("black-crusade", "only-war"))
                self.assertEqual(result["due"][0]["resistance_bonus"], 6 if extended else 4)
                facts["respiratory"]["system"] = "GURPS"
                result = self.proc("exposure", 6, **facts)
                self.assertEqual(result["due"][0]["resistance_bonus"], 3 if extended else 2)
                facts["respiratory"].update(quality="poor", prior_use_seconds=18000 - 7)
                result = self.proc("exposure", 12, **facts)
                self.assertEqual([check["resistance_bonus"] for check in result["due"]],
                                 [2, 0 if extended else 2])
                for route in ("contact", "injury", "ingested", "submersion"):
                    facts["respiratory"]["route"] = route
                    self.assertEqual(self.proc("exposure", 6, **facts)["due"][0]["resistance_bonus"], 0)

    def test_gas_mask_uses_failed_save_retry_and_respects_receipt(self):
        for book in ("black-crusade-core-rulebook", "only-war-core-rulebook",
                     "rogue-trader-core-rulebook"):
            with self.subTest(book=book):
                mask = self.respiratory_facts(book, "Respirator/Gas Mask", quality="good")
                check = self.proc("exposure", 6, **mask)["due"][0]
                extended = not book.startswith("rogue-trader")
                self.assertEqual((check["resistance_bonus"], check["may_reroll"]),
                                 (8 if extended else 6, True))
                mask["respiratory"].update(quality="poor", prior_use_seconds=36000 - 6)
                check = self.proc("exposure", 6, **mask)["due"][0]
                self.assertEqual((check["resistance_bonus"], check["may_reroll"]),
                                 (0, False) if extended else (6, True))
        facts = self.respiratory_facts("only-war-core-rulebook", "Respirator/Gas Mask",
                                       quality="good")
        before = self.proc("exposure", 6, **facts)
        self.assertEqual(before["rolls_made"], 0)
        key = before["due"][0]["key"]
        facts["respiratory"]["resolve_key"] = key
        with patch("scripts.skill_check.roll_d20", side_effect=[1, 4]) as dice:
            result = self.proc("exposure", 6, **facts)["resolved_check"]
        self.assertEqual(dice.call_count, 2)
        self.assertEqual([attempt["success"] for attempt in result["attempts"]], [False, True])
        self.assertEqual(result["attempts"][1]["modifier"], 12)
        facts["respiratory"].update(system="GURPS", target=15)
        with patch("scripts.skill_check.roll_3d6", side_effect=[(17, [5, 6, 6]), (10, [3, 3, 4])]):
            result = self.proc("exposure", 6, **facts)["resolved_check"]
        self.assertEqual([attempt["success"] for attempt in result["attempts"]], [False, True])
        self.assertEqual(result["attempts"][1]["effective_skill"], 19)
        facts["respiratory"].update(use_reroll=False)
        with patch("scripts.skill_check.roll_3d6", return_value=(18, [6, 6, 6])) as dice:
            self.assertFalse(self.proc("exposure", 6, **facts)["resolved_check"]["success"])
        dice.assert_called_once()
        self.event("gas-6", "effect", 6, key=key)
        with self.assertRaisesRegex(ValueError, "no longer due"):
            self.proc("exposure", 6, **facts)

    def test_rebreather_reload_opens_real_gaps(self):
        for book in ("black-crusade-core-rulebook", "dark-heresy-core-rulebook",
                     "only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(book=book):
                name = "Re-Breather" if book.startswith("dark-heresy") else "Rebreather"
                apparatus = self.respiratory_facts(book, name, prior_use_seconds=3594)
                check = self.proc("exposure", 6, **apparatus)
                self.assertEqual([item["at"] for item in check["due"]], [6])
                apparatus["respiratory"]["prior_use_seconds"] = 3593
                self.assertFalse(self.proc("exposure", 6, **apparatus)["due"])
        facts = self.respiratory_facts("black-crusade-core-rulebook", "Rebreather",
                                       quality="poor", prior_use_seconds=3594,
                                       spares=1, reload_starts=[6])
        result = self.proc("exposure", 18, **facts)
        self.assertEqual([item["at"] for item in result["due"]], [6, 12])
        self.assertEqual(result["respiratory"]["replacements"], [{"start": 6, "ready_at": 18, "actions": 2}])
        self.assertEqual(result["respiratory"]["spares_remaining"], 0)
        facts["respiratory"]["system"] = "GURPS"
        result = self.proc("exposure", 18, **facts)
        self.assertEqual([item["at"] for item in result["due"]], [6])
        self.assertEqual(result["respiratory"]["replacements"][0]["ready_at"], 8)
        facts["respiratory"].update(route="submersion", rated_depth=False)
        self.assertEqual(len(self.proc("exposure", 18, **facts)["due"]), 3)
        facts["respiratory"].update(rated_depth=True)
        self.assertEqual(len(self.proc("exposure", 18, **facts)["due"]), 1)
        facts["respiratory"].update(quality="good", prior_use_seconds=7194, reload_starts=[])
        self.assertEqual([item["at"] for item in self.proc("exposure", 6, **facts)["due"]], [6])
        facts["respiratory"].update(prior_use_seconds=7193)
        self.assertFalse(self.proc("exposure", 6, **facts)["due"])

    def test_implant_immunity_preserves_other_routes(self):
        for book in ("only-war-core-rulebook", "rogue-trader-core-rulebook"):
            with self.subTest(book=book):
                facts = self.respiratory_facts(book, "Respiratory Filter Implant")
                for route in ("inhaled_gas", "airborne_contaminant"):
                    facts["respiratory"]["route"] = route
                    result = self.proc("exposure", 6, **facts)
                    self.assertFalse(result["due"])
                    self.assertEqual(result["rolls_made"], 0)
                for route in ("contact", "injury", "ingested", "submersion"):
                    facts["respiratory"]["route"] = route
                    self.assertEqual(len(self.proc("exposure", 6, **facts)["due"]), 1)
    def test_bionic_lungs_apply_each_editions_backup_oxygen(self):
        from scripts import noncombat

        for book in ("black-crusade-core-rulebook", "dark-heresy-core-rulebook",
                     "deathwatch-core-rulebook", "only-war-core-rulebook",
                     "rogue-trader-core-rulebook"):
            with self.subTest(book=book):
                facts = self.respiratory_facts(book, "Bionic Respiratory System",
                                               route="airborne_contaminant")
                equipment = facts["respiratory"]
                deathwatch = book.startswith("deathwatch")
                self.assertEqual(self.proc("exposure", 6, **facts)["due"][0]["resistance_bonus"], 4)
                equipment.update(system="GURPS", quality="poor")
                self.assertEqual(self.proc("exposure", 6, **facts)["due"][0]["resistance_bonus"], 2)
                card = equipment["card"]
                with patch("scripts.skill_check.roll_3d6", return_value=(10, [3, 3, 4])):
                    check = noncombat.check(card, "Stealth", 12, "GURPS",
                                            bionic_lungs_quality="poor", strenuous=True)
                    self.assertEqual(check["effective_skill"], 12 if deathwatch else 9)
                with patch("scripts.skill_check.roll_d20", return_value=10):
                    check = noncombat.check(card, "Hide", 15, base=5, bionic_lungs_quality="poor")
                    self.assertEqual(check["total"], 11 if book.startswith("only-war") else 15)
                    check = noncombat.check(card, "Move Silently", 15, base=5,
                                            bionic_lungs_quality="poor", strenuous=True)
                    self.assertEqual(check["total"], 15 if deathwatch else 9)

                equipment.update(quality="exceptional" if deathwatch else "good",
                                 route="respiratory_failure")
                self.assertFalse(self.proc("exposure", 6, **facts)["due"])
                equipment["route"] = "armour_air_failure"
                self.assertEqual(len(self.proc("exposure", 6, **facts)["due"]), 0 if deathwatch else 1)
                equipment["route"] = "contact"
                self.assertEqual(len(self.proc("exposure", 6, **facts)["due"]), 1)
    def test_pursuit_and_planes(self):
        self.assertEqual(self.proc("pursuit",fleeing=True,pursuer_follows=False)["status"],"inactive")
        q=dict(fleeing=True,pursuer_follows=True,lead=4,elapsed=2,continuous_contact=False,last_known="fork",routes=["east","west"])
        self.assertIsNone(self.proc("pursuit",**q)["fixed_location"]);q.update(continuous_contact=True,fugitive_speed=2,pursuer_speed=4,unit="squares");self.assertEqual(self.proc("pursuit",**q)["gap"],0)
        p=dict(destination="test plane",crossing="forced",entry="allowed",displacement_result="blocked",requested_traits=["time","gravity"],destination_traits={"gravity":"light"})
        self.assertFalse(self.proc("planar_arrival",**p)["apply_traits"]);p["displacement_result"]="passed";r=self.proc("planar_arrival",**p);self.assertTrue(r["apply_traits"]);self.assertIsNone(r["traits"]["time"]);self.assertIsNone(r["return_route"])
    def test_trap_and_awards(self):
        q=dict(feature="bell",observer="scout",action="bypass",initial="armed",bypass_valid=True)
        self.assertEqual(self.proc("site_feature",**q)["now"],"armed");q.update(action="discover",successful=True)
        d=self.proc("site_feature",**q)["proposed_events"][0];self.event("saw",**d)
        q.update(observer="stranger",action="trigger",trigger_met=True,auto_reset=False,responders=[dict(name="distant",received=True,travel=4,elapsed=1)])
        r=self.proc("site_feature",**q);self.assertFalse(r["known_to_observer"]);self.assertEqual(r["responders_in_reach"],[]);self.event("spent",**r["proposed_events"][0]);self.assertEqual(self.proc("site_feature",**q)["was"],"spent")
        q=dict(stage="played",participants=["scout"],opposition=["trap"],objective="cross",overcome=True,encounter="E",per_participant={"scout":20})
        a=self.proc("encounter_review",**q)["recommended"][0];self.event("award-receipt","award",key=a["key"]);self.assertFalse(self.proc("encounter_review",**q)["recommended"])
    def test_tempest(self):
        q=dict(item="Tempest",wielder="Arik",action="draw",perceived=True,triggers=["spare foe"],wielder_test="Charisma",item_test="Ego",duration_rule="item sheet")
        self.assertEqual(self.proc("item_conflict",**q)["status"],"inactive");q["action"]="spare foe";self.assertEqual(self.proc("item_conflict",**q)["wielder_test"],"Charisma")
        self.event("prior","item_outcome",item="Tempest",wielder="Arik",until=15,outcome="Arik holds");self.assertEqual(self.proc("item_conflict",**q)["outcome"],"Arik holds");self.assertEqual(self.proc("item_conflict",15,**q)["status"],"contest due")
    def test_other_procedures(self):
        self.assertIsNone(self.proc("unusual_action",intent="open door",feasibility="certain")["check"])
        q=dict(quantity=5,stock=8,committed=4,unit_price=10,buyer_funds=20,deadline=2,suppliers=[dict(arrival=3,who="yard",quantity=3,source="fixture")])
        r=self.proc("local_market",**q);self.assertFalse(r["buyer_can_pay"]);self.assertEqual((r["available_now"],r["leads_by_deadline"]),(4,[]))
        self.event("learn","identification",item="ring",holder="A",property="glow")
        q=dict(action="examine",item="ring",holder="B",observed_clues=["warm"],properties=["glow"]);self.assertEqual(self.proc("item_work",**q)["player"]["identified"],[])
        q=dict(action="commission",item="ring",maker="smith",prerequisites={"lore":True},funded=True,worked=2,required=2,completion_verified=False,cost=30);self.assertEqual(self.proc("item_work",**q)["stage"],"funded order")
        self.assertFalse(self.proc("social_advancement",action="training",training_adopted=False)["grant"])
