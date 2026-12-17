"""Encounter handoff: committed results carried into the next encounter.

The records come from the committed ``migration/combat_log`` traces of the
control fixtures, rebuilt by replay. A recorded pit fight with Weapon Disarm
supplies the left-behind item. GM interventions stay separate entries, and no
record is canon.
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import combat_log as cl  # noqa: E402
import encounter_handoff as h  # noqa: E402
import roster as r  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
from unittest import mock  # noqa: E402
import native_gate  # noqa: E402

LOGS = ROOT / "migration" / "combat_log"
CONTROLS = ("duel-0", "duel-move-2", "duel-wounds-0", "interrupt-7", "opportunity-7", "passing-0")
RECORDS = {}


def trace(stem):
    return json.loads((LOGS / f"{stem}.trace.json").read_text(encoding="utf8"))


def record(stem):
    if stem not in RECORDS:
        t = trace(stem)
        initial, final = h.committed(t, step=h.r.step)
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
        rec, t, _ = record("duel-wounds-0")
        self.assertEqual(h.actors(rec)["H2"]["injury"]["nonlethal"], 22)
        # The knocked-out hobgoblin is still down when the next encounter opens.
        with self.assertRaisesRegex(ValueError, "encounter already over"):
            r.step(h.load(rec, fresh(t), authority="simulation"), {})
        r.step(fresh(t), {})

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
            h.committed(t, step=h.r.step)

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
                                              setup=setup, step=cl.r.step)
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


@unittest.skipUnless(native_gate.NATIVE, "Rust unavailable")
class KernelTurn(unittest.TestCase):
    """A following encounter recorded from a loaded opening replays on the kernel."""

    def test_loaded_state_replays_on_the_kernel(self):
        import kernel_bridge as bridge
        from test_native_combat import kernel

        exe = kernel()

        def planner(state, history):
            done = sum(1 for e in history if e["kind"] == "turn")
            return [dict(main="Magic Missile"), {}] if done < 6 else None

        for stem in ("opportunity-7", "interrupt-7"):
            with self.subTest(stem=stem):
                rec, t, _ = record(stem)
                opening = h.load(rec, fresh(t), authority="simulation")
                after, _, initial = cl.record(opening, planner, setup=dict(handoff=stem), step=cl.r.step)
                with bridge.native(exe, "replay"):
                    check = cl.replay(after, initial, bridge.turn)
                self.assertFalse(check["diverged"], check)
                if stem == "opportunity-7":
                    reasons = [a["reason"] for a in after["attempts"] if a["kind"] == "rejected"]
                    self.assertIn("illegal main action Magic Missile (insufficient resources)",
                                  reasons)

    def test_carried_anatomy_replays_on_the_kernel(self):
        """The injury fields no_brain, no_head and no_neck, as a record of
        creatures with those traits exports them, reach the next opening and
        replay with no Unsupported."""
        import kernel_bridge as bridge
        from test_native_combat import kernel

        exe = kernel()

        def planner(state, history):
            done = sum(1 for e in history if e["kind"] == "turn")
            return [dict(main="Magic Missile"), {}] if done < 6 else None

        for stem in ("opportunity-7", "interrupt-7"):
            with self.subTest(stem=stem):
                rec, t, _ = record(stem)
                for entry in rec["actors"]:
                    entry["injury"].update(no_brain=True, no_head=True, no_neck=True)
                opening = h.load(rec, fresh(t), authority="simulation")
                for unit in opening["units"]:
                    self.assertEqual([unit["native"][k] for k in ("no_brain", "no_head", "no_neck")],
                                     [True, True, True])
                after, _, initial = cl.record(opening, planner, setup=dict(handoff=stem), step=cl.r.step)
                with bridge.native(exe, "replay"):
                    check = cl.replay(after, initial, bridge.turn)
                self.assertFalse(check["diverged"], check)


class ReportAndJournal(unittest.TestCase):
    def test_report_and_journal_come_from_the_same_events(self):
        for stem in CONTROLS:
            with self.subTest(stem=stem):
                rec, t, _ = record(stem)
                h.intervene(rec, by="GM", kind="ruling", actor=rec["actors"][0]["id"],
                            note="a labelled ruling")
                text, entry = h.report(rec, t), h.journal(rec, t, date="2026-12-07")
                mark = f"`{h.events_sha256(t)[:12]}`"
                self.assertIn(mark, text)
                self.assertIn(mark, entry)
                lines = h.narrated(t)
                self.assertTrue(lines)
                for _, _, line in lines:
                    self.assertIn(line, text)
                    self.assertIn(line.rstrip("."), entry)
                self.assertIn("[gm: GM] ruling", text)
                self.assertIn("GM (GM, ruling): a labelled ruling", entry)
                self.assertIn("SIMULATION. Not campaign canon", text)
                self.assertIn("SIMULATION. Not campaign canon", entry)

    def test_report_shows_the_committed_result(self):
        rec, t, _ = record("opportunity-7")
        text = h.report(rec, t)
        self.assertIn("| Evoker | Evoker | HP 43/12 | slot1 3 |", text)
        rec, t, _ = record("duel-0")
        self.assertIn("crippled Leg", h.report(rec, t))
        self.assertIn("None awarded", h.report(rec, t))

    def test_actual_play_banner_and_mismatched_trace(self):
        rec, t, _ = record("duel-0")
        play = dict(rec, authority="actual-play")
        self.assertIn("Not canon until it is recorded there", h.report(play, t))
        with self.assertRaisesRegex(ValueError, "does not belong"):
            h.report(rec, trace("duel-move-2"))

    def test_committed_samples_are_current(self):
        # The sample replays on the kernel turn by default; the Python
        # rollback (committed's step=roster.step) must write the same files.
        sides = [("python", mock.patch.object(h.committed, "__defaults__", (None, r.step)))]
        if native_gate.NATIVE:
            from test_native_combat import kernel

            sides.append(("kernel", mock.patch.dict(os.environ, {bridge.KERNEL_ENV: str(kernel())})))
        for side, context in sides:
            for stem in h.SAMPLES:
                with self.subTest(side=side, stem=stem), context:
                    for name, text in h.sample(stem).items():
                        path = ROOT / "migration" / "handoff" / name
                        self.assertEqual(path.read_text(encoding="utf8"), text, name)
                saved = json.loads((ROOT / "migration" / "handoff" / f"{stem}.handoff.json")
                                   .read_text(encoding="utf8"))
                self.assertEqual(saved["authority"], "simulation")
                self.assertIs(saved["canon"], False)


class Rest(unittest.TestCase):
    def test_rest_heals_by_the_character_state_rule_and_restores_named_pools(self):
        rec, t, _ = record("duel-wounds-0")
        h.intervene(rec, by="GM", kind="rest", actor="H2", hours=8, level=1,
                    note="slept off the beating")
        h2 = h.actors(h.resolved(rec))["H2"]
        self.assertEqual(h2["injury"]["nonlethal"], 14)  # 22 - 1/hour/level x 8
        self.assertEqual(h2["rested_hours"], 8)
        state = h.load(rec, fresh(t), authority="simulation")
        state, _ = r.step(state, {})  # no longer over: H2 is awake

        rec, t, _ = record("opportunity-7")
        with self.assertRaisesRegex(ValueError, "restore names"):
            h.intervene(rec, by="GM", kind="rest", actor="Evoker", hours=8, level=3,
                        restore=["grit"], note="x")
        with self.assertRaisesRegex(ValueError, "character level"):
            h.intervene(rec, by="GM", kind="rest", actor="Evoker", hours=8, note="x")
        h.intervene(rec, by="GM", kind="rest", actor="Evoker", hours=8, level=3,
                    restore=["slot1"], note="a night's rest and preparation")
        evoker = h.actors(h.resolved(rec))["Evoker"]
        self.assertEqual(evoker["resources"]["pools"]["slot1"]["current"], 3)
        self.assertEqual(evoker["injury"]["hp"], 43)  # above the sheet maximum: unchanged
        state = h.load(rec, fresh(t), authority="simulation")
        state, _ = r.step(state, dict(main="pass"))
        r.step(state, dict(main="Magic Missile"))
        # Without a named pool the GM has not ruled it restored.
        rec, _, _ = record("opportunity-7")
        h.intervene(rec, by="GM", kind="rest", actor="Evoker", hours=8, level=3, note="no prep")
        self.assertEqual(h.actors(h.resolved(rec))["Evoker"]["resources"]["pools"]["slot1"]["current"], 0)

    def test_healing_rule_is_shared_with_character_state(self):
        import character_state as cs

        self.assertEqual(cs.natural_healing(2, 6, 1, 7, False), 2)
        self.assertEqual(cs.natural_healing(2, 6, 1, 8, False), 3)
        self.assertEqual(cs.natural_healing(2, 6, 3, 8, True), 6)
        self.assertEqual(cs.natural_healing(-1, 6, 1, 8, False), 0)
        self.assertEqual(cs.nonlethal_recovery(5, 2, 2), 1)
        self.assertEqual(cs.nonlethal_recovery(5, 2, 3), 0)


class Summons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def planner(state, history):
            return [{}] if sum(e["kind"] == "turn" for e in history) < 3 else None

        cls.trace, final, initial = cl.record(cl.summon_state(cl.SUMMON), planner,
                                              setup=dict(cl.SUMMON), step=cl.r.step)
        cls.record = h.export(cls.trace, initial, final, authority="simulation",
                              encounter="summon-4")

    def test_summons_need_a_ruling(self):
        rec = copy.deepcopy(self.record)
        self.assertEqual(h.actors(rec)["Rat"]["open_effects"],
                         [dict(kind="summon", name="summoned")])
        with self.assertRaisesRegex(ValueError, "rule on open effects"):
            h.load(rec, cl.summon_state(cl.SUMMON), authority="simulation")
        kept = copy.deepcopy(rec)
        h.intervene(kept, by="GM", kind="keep", actor="Rat", effect="summoned",
                    note="the spell is still running")
        state = h.load(kept, cl.summon_state(cl.SUMMON), authority="simulation")
        self.assertEqual(state["units"][1]["native"]["hp"], h.actors(rec)["Rat"]["injury"]["hp"])
        h.intervene(rec, by="GM", kind="expire", actor="Rat", effect="summoned",
                    note="the spell ended between fights")
        with self.assertRaisesRegex(ValueError, "expired summons Rat"):
            h.load(rec, cl.summon_state(cl.SUMMON), authority="simulation")


class Sheets(unittest.TestCase):
    def sheet(self, **extra):
        return dict(name="Hobgoblin Warrior", base=dict(hp_max=6, hp_cur=6),
                    cp=dict(unspent=0, log=[]), **extra)

    def test_actual_play_result_reaches_a_campaign_sheet_once(self):
        rec, _, _ = record("duel-0")
        play = dict(copy.deepcopy(rec), authority="actual-play")
        h.intervene(play, by="GM", kind="award", actor="H2", amount=3, unit="CP",
                    source="session log", note="survived")
        h.intervene(play, by="GM", kind="award", actor="H2", amount=50, source="session log",
                    note="survived")
        sheet = h.apply_to_sheet(play, "H2", self.sheet())
        self.assertEqual((sheet["base"]["hp_cur"], sheet["injuries"]), (-1, ["Leg"]))
        self.assertEqual(sheet["base"]["hp_max"], 6)
        self.assertEqual(sheet["cp"]["unspent"], 3)
        self.assertEqual(sheet["xp"]["total"], 50)
        self.assertIn("GM GM", sheet["xp"]["log"][0])
        with self.assertRaisesRegex(ValueError, "already applied"):
            h.apply_to_sheet(play, "H2", sheet)

    def test_simulation_never_reaches_a_campaign_sheet(self):
        rec, _, _ = record("duel-0")
        with self.assertRaisesRegex(ValueError, "cannot change a actual-play sheet"):
            h.apply_to_sheet(rec, "H2", self.sheet())
        test_sheet = h.apply_to_sheet(rec, "H2", self.sheet(authority="simulation"))
        self.assertEqual(test_sheet["base"]["hp_cur"], -1)

    def test_permanent_hp_loss_carries_and_only_new_loss_reaches_the_sheet(self):
        t = trace("duel-0")
        initial = fresh(t)
        final = copy.deepcopy(initial)
        # The resolver observed 2 permanent damage to a base maximum of 6,
        # with a temporary Constitution bonus adding 3 at the close.
        final["units"][1]["con_hp"] = 3
        final["units"][1]["native"].update(hp=7, max_hp=7)
        final["units"][1]["permanent_hp_loss"] = 2
        first = h.export(t, initial, final, authority="actual-play", encounter="first loss")
        entry = h.actors(first)["H2"]
        self.assertEqual(entry["permanent_hp_loss"], {"before": 0, "after": 2})
        self.assertIn("permanent maximum HP loss 2 this encounter (2 total)", h.injury_text(entry))

        sheet = h.apply_to_sheet(first, "H2", self.sheet())
        self.assertEqual((sheet["base"]["hp_max"], sheet["base"]["hp_cur"]), (4, 4))
        with self.assertRaisesRegex(ValueError, "already applied"):
            h.apply_to_sheet(first, "H2", sheet)

        next_initial = h.load(first, fresh(t), authority="actual-play")
        self.assertEqual(next_initial["units"][1]["permanent_hp_loss"], 2)
        self.assertEqual(next_initial["units"][1]["native"]["max_hp"], 7)
        next_final = copy.deepcopy(next_initial)
        next_final["units"][1]["native"].update(hp=3, max_hp=3)
        next_final["units"][1]["permanent_hp_loss"] = 3
        second = h.export(t, next_initial, next_final, authority="actual-play", encounter="second loss")
        self.assertEqual(h.actors(second)["H2"]["permanent_hp_loss"], {"before": 2, "after": 3})
        sheet = h.apply_to_sheet(second, "H2", sheet)
        self.assertEqual(sheet["base"]["hp_max"], 3)

        no_loss = h.export(t, next_final, next_final, authority="actual-play", encounter="no new loss")
        self.assertEqual(h.actors(no_loss)["H2"]["permanent_hp_loss"], {"before": 3, "after": 3})
        self.assertEqual(h.apply_to_sheet(no_loss, "H2", sheet)["base"]["hp_max"], 3)

    def test_permanent_hp_loss_at_zero_sheet_maximum_needs_a_ruling(self):
        t = trace("duel-0")
        initial = fresh(t)
        final = copy.deepcopy(initial)
        final["units"][1]["permanent_hp_loss"] = 6
        record = h.export(t, initial, final, authority="actual-play", encounter="zero maximum")
        sheet = self.sheet()
        with self.assertRaisesRegex(ValueError, "nonpositive sheet maximum needs a GM ruling"):
            h.apply_to_sheet(record, "H2", sheet)
        self.assertEqual(sheet, self.sheet())


@unittest.skipUnless(os.environ.get("NEW_PATH_RETSU_JOURNAL"),
                     "private Retsu rehearsal journal not supplied")
class PrivateReplay(unittest.TestCase):
    def test_retsu_playback_exports_as_replay_and_stays_out_of_git(self):
        trace, final, initial, _ = cl.retsu(os.environ["NEW_PATH_RETSU_JOURNAL"])
        rec = h.export(trace, initial, final, authority="replay", encounter="retsu-playback")
        self.assertTrue(rec["actors"])
        with self.assertRaisesRegex(ValueError, "stay out of the repository"):
            h.save(rec, ROOT / "migration" / "retsu.json")
        with self.assertRaisesRegex(ValueError, "cannot open a simulation"):
            h.load(rec, initial, authority="simulation")


class Authority(unittest.TestCase):
    def test_authorities_do_not_mix(self):
        rec, t, _ = record("duel-0")
        with self.assertRaisesRegex(ValueError, "cannot open a actual-play"):
            h.load(rec, fresh(t), authority="actual-play")
        rec["canon"] = True
        with self.assertRaisesRegex(ValueError, "never canon"):
            h.load(rec, fresh(t), authority="simulation")
        with self.assertRaisesRegex(ValueError, "authority must be"):
            h.export(t, *h.committed(t, step=h.r.step), authority="campaign", encounter="x")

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
