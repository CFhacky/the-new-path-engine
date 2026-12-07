"""Encounter handoff: committed results carried into the next encounter.

The records come from the committed ``migration/combat_log`` traces of the
control fixtures, rebuilt by replay. A recorded pit fight with Weapon Disarm
supplies the left-behind item. GM interventions stay separate entries, and no
record is canon.
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]
import combat_log as cl  # noqa: E402
import encounter_handoff as h  # noqa: E402
import roster as r  # noqa: E402

LOGS = ROOT / "migration" / "combat_log"
CONTROLS = ("duel-0", "duel-move-2", "duel-wounds-0", "interrupt-7", "opportunity-7", "passing-0")
RECORDS = {}


def trace(stem):
    return json.loads((LOGS / f"{stem}.trace.json").read_text(encoding="utf8"))


def record(stem):
    if stem not in RECORDS:
        t = trace(stem)
        initial, final = h.committed(t)
        RECORDS[stem] = (h.export(t, initial, final, authority="simulation", encounter=stem),
                         t, final)
    rec, t, final = RECORDS[stem]
    return copy.deepcopy(rec), t, final


def fresh(t):
    return cl.BUILDERS[t["setup"]["fixture"]](t["setup"])


class CommittedTraces(unittest.TestCase):
    def test_every_control_trace_exports_and_loads(self):
        for stem in CONTROLS:
            with self.subTest(stem=stem):
                rec, t, final = record(stem)
                self.assertEqual(rec["schema"], h.SCHEMA)
                self.assertIs(rec["canon"], False)
                self.assertEqual(rec["source"]["final_sha256"], t["final_sha256"])
                loaded = h.load(rec, fresh(t), authority="simulation")
                for entry, unit in zip(rec["actors"], loaded["units"]):
                    for k, v in entry["injury"].items():
                        self.assertEqual(unit["native"][k], v, (entry["id"], k))
                    for name, pool in entry["resources"]["pools"].items():
                        self.assertEqual(unit["left"][name], pool["current"])

    def test_injuries_carry(self):
        rec, _, _ = record("duel-0")
        h2 = h.actors(rec)["H2"]
        self.assertEqual((h2["injury"]["hp"], h2["injury"]["crippled"]), (-1, ["Leg"]))
        rec, _, _ = record("duel-wounds-0")
        self.assertEqual(h.actors(rec)["H2"]["injury"]["nonlethal"], 22)

    def test_daily_slots_carry_and_bind_the_next_encounter(self):
        rec, t, _ = record("opportunity-7")
        evoker = h.actors(rec)["Evoker"]
        self.assertEqual(evoker["resources"]["pools"]["slot1"]["current"], 0)
        self.assertEqual(evoker["spent"]["external"], {"slot1": 3})
        state = h.load(rec, fresh(t), authority="simulation")
        state, _ = r.step(state, dict(main="pass"))
        with self.assertRaisesRegex(ValueError, "insufficient resources"):
            r.step(state, dict(main="Magic Missile"))
        # The same opening without the handoff can still cast.
        state, _ = r.step(fresh(t), dict(main="pass"))
        r.step(state, dict(main="Magic Missile"))

    def test_encounter_local_pools_are_reported_not_carried(self):
        rec, t, final = record("duel-wounds-0")
        h1 = h.actors(rec)["H1"]
        self.assertEqual(h1["spent"]["encounter_local"], {"grit": 1})
        self.assertNotIn("grit", h1["resources"]["pools"])
        self.assertEqual(final["units"][0]["left"]["grit"], 0)
        loaded = h.load(rec, fresh(t), authority="simulation")
        self.assertEqual(loaded["units"][0]["left"]["grit"], 1)

    def test_changed_trace_is_refused(self):
        t = trace("duel-0")
        t["tape"][0] = [t["tape"][0][0], t["tape"][0][1] % t["tape"][0][0] + 1]
        with self.assertRaisesRegex(ValueError, "does not replay"):
            h.committed(t)

    def test_changed_sheet_is_refused(self):
        rec, t, _ = record("opportunity-7")
        state = fresh(t)
        state["sheets"][0]["card"]["pools"]["slot1"]["max"] = 4
        with self.assertRaisesRegex(ValueError, "changed pool definition"):
            h.load(rec, state, authority="simulation")
        state = fresh(t)
        state["sheets"][0]["card"]["name"] = "Another evoker"
        with self.assertRaisesRegex(ValueError, "different sheet"):
            h.load(rec, state, authority="simulation")


class OpenEffects(unittest.TestCase):
    def test_pit_effects_need_rulings(self):
        rec, t, _ = record("pit-5001")
        names = {e["name"] for e in h.actors(rec)["Rilvyr"]["open_effects"]}
        self.assertIn("haste.ac", names)
        # Modifiers that end with the encounter are not open.
        self.assertNotIn("extra", {e["name"] for e in h.actors(rec)["Arik"]["open_effects"]})
        with self.assertRaisesRegex(ValueError, "rule on open effects"):
            h.load(rec, fresh(t), authority="simulation")
        for entry in rec["actors"]:
            for e in entry["open_effects"]:
                kind = "keep" if e["name"] == "pearl" else "expire"
                h.intervene(rec, by="GM", kind=kind, actor=entry["id"], effect=e["name"],
                            note="test ruling")
        loaded = h.load(rec, fresh(t), authority="simulation")
        groups = [m["group"] for m in loaded["units"][1]["mods"]]
        self.assertEqual(groups.count("pearl"), 1)
        self.assertEqual(len(groups), len(set(groups)))


class LeftBehind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup = dict(cl.SAMPLE, seed=1, weapon_disarm=True)
        cls.trace, final, initial = cl.record(cl.pit_state(setup), cl.pit_planner("measured", 8),
                                              setup=setup)
        cls.record = h.export(cls.trace, initial, final, authority="simulation",
                              encounter="pit-disarm-1", field="pit")
        cls.setup = setup

    def rulings(self, rec):
        for entry in rec["actors"]:
            for e in entry["open_effects"]:
                if e["name"] != "disarmed":
                    h.intervene(rec, by="GM", kind="expire", actor=entry["id"],
                                effect=e["name"], note="test ruling")

    def test_dropped_weapon_stays_on_the_same_field(self):
        rec = copy.deepcopy(self.record)
        arik = h.actors(rec)["Arik"]
        self.assertEqual(arik["left_behind"], {"narrow": [0, 0, 0]})
        self.rulings(rec)
        h.intervene(rec, by="GM", kind="keep", actor="Arik", effect="disarmed", note="still empty")
        with self.assertRaisesRegex(ValueError, "left-behind items for a new field"):
            h.load(rec, cl.pit_state(self.setup), authority="simulation")
        state = h.load(rec, cl.pit_state(self.setup), authority="simulation", same_field=True)
        self.assertEqual(state["dropped"]["Arik"], {"narrow": [0, 0, 0]})
        self.assertIn("disarmed", state["units"][0]["statuses"])
        state["order"] = [0, 1]
        with self.assertRaisesRegex(ValueError, "retrieve"):
            r.step(state, dict(form="narrow", main="Single", swift="pass"))

    def test_recovered_and_lost_items(self):
        rec = copy.deepcopy(self.record)
        self.rulings(rec)
        h.intervene(rec, by="GM", kind="recover", actor="Arik", item="narrow",
                    note="picked up after the fight")
        done = h.resolved(rec)
        self.assertEqual(h.actors(done)["Arik"]["left_behind"], {})
        self.assertNotIn("disarmed", [e["name"] for e in h.actors(done)["Arik"]["open_effects"]])
        state = h.load(rec, cl.pit_state(self.setup), authority="simulation")
        self.assertNotIn("Arik", state.get("dropped", {}))
        rec = copy.deepcopy(self.record)
        self.rulings(rec)
        h.intervene(rec, by="GM", kind="lose", actor="Arik", item="narrow", note="fell in the river")
        with self.assertRaisesRegex(ValueError, "still lists lost narrow"):
            h.load(rec, cl.pit_state(self.setup), authority="simulation")


class Interventions(unittest.TestCase):
    def test_interventions_are_separate_and_labelled(self):
        rec, t, _ = record("duel-0")
        committed = copy.deepcopy(rec["actors"])
        h.intervene(rec, by="GM", kind="adjust", actor="H2", field="hp", value=1,
                    note="healed by a potion after the fight")
        h.intervene(rec, by="GM", kind="award", actor="H1", amount=150, source="session log",
                    note="victory")
        h.intervene(rec, by="GM", kind="ruling", actor="H2", note="leg splinted; no mechanics")
        self.assertEqual(rec["actors"], committed)
        self.assertTrue(all(x["authority"] == "gm" for x in rec["interventions"]))
        self.assertEqual(rec["progression"], [dict(actor="H1", amount=150, unit="XP",
                                                   source="session log", authority="gm", by="GM")])
        self.assertEqual(h.actors(h.resolved(rec))["H2"]["injury"]["hp"], 1)
        state = h.load(rec, fresh(t), authority="simulation")
        self.assertEqual(state["units"][1]["native"]["hp"], 1)

    def test_progression_needs_a_source(self):
        rec, _, _ = record("duel-0")
        self.assertEqual(rec["progression"], [])
        with self.assertRaisesRegex(ValueError, "needs its source"):
            h.intervene(rec, by="GM", kind="award", actor="H1", amount=100, note="win")
        for bad in (dict(kind="adjust", field="ac", value=1), dict(kind="recover", item="x"),
                    dict(kind="expire", effect="x"), dict(kind="invent")):
            with self.assertRaises(ValueError):
                h.intervene(rec, by="GM", actor="H1", note="x", **bad)
        with self.assertRaisesRegex(ValueError, "name the GM"):
            h.intervene(rec, by="", kind="ruling", actor="H1", note="x")


class Authority(unittest.TestCase):
    def test_authorities_do_not_mix(self):
        rec, t, _ = record("duel-0")
        with self.assertRaisesRegex(ValueError, "cannot open a actual-play"):
            h.load(rec, fresh(t), authority="actual-play")
        rec["canon"] = True
        with self.assertRaisesRegex(ValueError, "never canon"):
            h.load(rec, fresh(t), authority="simulation")
        with self.assertRaisesRegex(ValueError, "authority must be"):
            h.export(t, *h.committed(t), authority="campaign", encounter="x")

    def test_save_never_writes_canon_or_actual_play_into_git(self):
        rec, _, _ = record("duel-0")
        with self.assertRaisesRegex(ValueError, "not canon mirrors"):
            h.save(rec, ROOT / "mirrors" / "notion" / "x.json")
        with self.assertRaisesRegex(ValueError, "not canon mirrors"):
            h.save(rec, Path("I:/ARCHIVIST OF BAEN/Canon/x.json"))
        play = dict(rec, authority="actual-play")
        with self.assertRaisesRegex(ValueError, "belongs in Notion"):
            h.save(play, ROOT / "migration" / "x.json")
        with tempfile.TemporaryDirectory() as d:
            path = h.save(play, Path(d) / "play.json")
            self.assertEqual(json.loads(path.read_text(encoding="utf8")), play)

    def test_module_has_no_notion_client(self):
        text = (ROOT / "scripts" / "encounter_handoff.py").read_text(encoding="utf8")
        self.assertNotIn("import requests", text)
        self.assertNotIn("api.notion", text)


if __name__ == "__main__":
    unittest.main()
