import copy, json, sys, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters")]
import pit, qualification as q, transcribed as tr, roster as r, terrain


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = pit.prepare("measured", "default")

    def turn(self, i=0, gap=5):
        s = r.start(self.cards, pit.actors(self.cards, gap), 1, True)
        s.update(order=[i, 1 - i], adaptive=True, trace_choices=True)
        t = r.Turn(s)
        t.bind(i, 1 - i)
        t.swift = True
        t.moved = False
        return t

    def test_history(self):
        c = self.cards[1]["card"]
        history = c["training"]
        report = self.cards[1]["qualification"]
        self.assertEqual(len(report["known"]), 7)
        self.assertNotIn("Sapphire Nightmare Blade", report["known"])
        self.assertEqual(report["checks"][-1]["initiator"], 14)
        for classes, steps, prepared in [
            (dict(warblade=8), history, []),
            (c["classes"], history[2:], []),
            (c["classes"], history, ["Sapphire Nightmare Blade"]),
            (c["classes"], history, ["Iron Heart Focus"] * 2),
        ]:
            with self.assertRaises(ValueError):
                q.warblade(classes, steps, prepared, 4)

    def test_feat_chain(self):
        c = dict(system="35", attributes=dict(str=12), bab=20)
        checks = q.feat_audit(c, ["Great Cleave", "Cleave", "Power Attack", "Improved Critical"])
        self.assertEqual([x["status"] for x in checks], ["fail", "fail", "fail", "review"])
        c["attributes"]["str"] = 18
        self.assertTrue(
            all(
                x["status"] == "pass"
                for x in q.feat_audit(c, ["Great Cleave", "Cleave", "Power Attack"])
            )
        )

    def test_explicit_ranks_and_dependent_mounted_chain(self):
        names = ["Spirited Charge", "Ride-By Attack", "Mounted Combat", "Mounted Archery", "Trample"]
        card = dict(system="35", skills={"Ride": 30}, native_skills={"Riding": 20})
        self.assertEqual({x["status"] for x in q.feat_audit(card, names)}, {"review"})
        for value, expected in ((0, "fail"), (0.5, "fail"), (1, "pass")):
            card["skill_ranks"] = {"ride": value}
            checks = q.feat_audit(card, names)
            self.assertEqual({x["status"] for x in checks}, {expected})
            self.assertEqual(checks[2]["checks"][0]["ranks"], value)
        self.assertEqual(q.feat_audit(card, ["Spirited Charge"])[0]["status"], "fail")
        for ranks in ({"Ride": True}, {"Ride": -1}, {"Ride": 0.25}, {"Ride": 1, "ride": 2}):
            with self.assertRaises(ValueError):
                q.feat_audit(dict(card, skill_ranks=ranks), names)
        rilvyr = self.cards[1]["card"]
        self.assertEqual(sum(rilvyr["skill_ranks"].values()), 131)
        self.assertEqual(q.feat_audit(rilvyr, names)[2]["status"], "pass")
        self.assertNotIn("Mounted Combat", rilvyr.get("audit_feats", []))

    def test_text_rank_import_and_live_skill_lookup(self):
        import sheets

        raw = sheets.text_fields(
            "system: 35\nskill_ranks.Ride: 1\nskill_ranks.Martial Lore: 8\nskills.Tumble: 14"
        )
        self.assertEqual(raw["system"], "35")
        self.assertEqual(sheets.skill_ranks(raw), {"ride": 1, "martial lore": 8})
        self.assertEqual(q.feat_audit(raw, ["Mounted Combat"])[0]["status"], "pass")
        self.assertEqual(r.sheet_tumble(raw), 14)
        from test_characters import card

        runner = card("Runner", **raw)
        opponent = card("Opponent")
        actors = [
            dict(id="Runner", team="a", position=[0, 0, 0], speed=40),
            dict(id="Opponent", team="b", position=[0, 5, 0], opportunity="base"),
        ]
        state = r.start([runner, opponent], actors, 54, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(move=[15, 0, 0], tumble=True))
        check = next(e for e in log["events"] if "tumble" in e)
        self.assertEqual(check["tumble"], check["face"] + 14)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            r.sheet_tumble(dict(raw, skills={"Tumble": 14, "tumble": 13}))
        invalid = sheets.compile_sheet(dict(raw, skill_ranks={"Ride": True}))
        self.assertTrue(any("skill ranks" in error for error in invalid["errors"]))

    def test_all_passives(self):
        skills = "Jump|Tumble|Balance|Escape Artist|Listen|Spot|Handle Animal|Ride|Climb|Swim|Disguise|Forgery|Sleight of Hand|Use Rope|Appraise|Decipher Script|Gather Information|Search|Spellcraft|Use Magic Device|Diplomacy|Sense Motive|Disable Device|Open Lock|Bluff|Intimidate|Heal|Survival|Hide|Move Silently"
        grants = {
            n: "add"
            for n, row in tr.sources().items()
            if (row["full"] or "").startswith("**Benefit:**")
        }
        c = dict(
            system="35",
            passive_feats=grants,
            initiative=7,
            saves=dict(fort=2, ref=2, will=2),
            skills=dict.fromkeys(skills.lower().split("|"), 1),
        )
        self.assertEqual(len(q.passive(c)), 19)
        q.passive(c)
        self.assertEqual(c["initiative"], 11)
        self.assertEqual(set(c["skills"].values()), {3})
        self.assertEqual(set(c["saves"].values()), {4})

    def test_stances(self):
        t = self.turn(1)
        t.fire(1, "swift", "Enter Punishing")
        self.assertEqual(t.mod(1, "ac"), -1)
        self.assertFalse(t.eligible(1, "Enter Pearl"))
        t.swift = True
        t.fire(1, "swift", "Enter Pearl")
        self.assertEqual(t.mod(1, "ac"), 1)
        t.lock = True
        self.assertFalse(t.eligible(1, "Enter Punishing"))

    def test_deflect(self):
        t = self.turn(1)
        t.u[0]["form"] = "monk"
        t.window = dict(ranged=True, would_hit=True, deflectable=False)
        self.assertFalse(t.eligible(0, "Deflect"))
        t.window["deflectable"] = True
        self.assertTrue(t.fire(0, "before", "Deflect"))
        self.assertTrue(t.window["cancel"])
        self.assertFalse(t.eligible(0, "Deflect"))

    def test_silence(self):
        t = self.turn()
        t.fire(0, "main", "Shadow Arts silence")
        self.assertIn("silent", terrain.tags(t.zones, [20, 0, 0]))
        self.assertNotIn("silent", terrain.tags(t.zones, [18, 18, 0]))
        t.eligible(0, "Rebuke")
        self.assertEqual(t.rejection, "verbal component suppressed")

    def test_ray(self):
        for gap, bonus in [(30, 1), (31, 0)]:
            t = self.turn(gap=gap)
            with patch.object(
                pit.a.f, "resolve_strike", return_value=dict(hit_chassis=False, damage_dealt=0)
            ) as strike:
                t.fire(0, "main", "Eldritch Blast")
            actor, _, attack, _, hooks = strike.call_args.args
            self.assertTrue(actor.weapon.ignores_armor)
            self.assertEqual(attack.iterative_bonus, 22 + bonus + t.mod(0, "accuracy"))
            with patch.object(pit.a.f, "roll_d20", return_value=20):
                self.assertTrue(hooks.after_defense())

    def test_trace_preserves_dice(self):
        states = []
        for trace in (False, True):
            s, log = pit.fight(self.cards, "measured", "default", 5, 2, adaptive=True, trace=trace, kernel=False)
            states.append((s["winner"], [turn["dice"] for turn in log]))
        self.assertEqual(*states)
        events = [e for turn in log for e in turn["events"]]
        self.assertTrue(any(e.get("rejected") for e in events))
        self.assertTrue(any("defense_options" in e for e in events))

    def test_shadow(self):
        zones = [dict(min=[-5, -5, -5], max=[100, 5, 5], tags=["dark"])]
        for seed in range(20):
            s, log = pit.fight(
                self.cards, "measured", "default", 30, seed, adaptive=True, zones=zones, kernel=False
            )
            if any("shadow" in e for e in log[0]["events"]):
                return
        self.fail("no shadow movement")

    def test_reflection(self):
        t = self.turn(1)
        before = t.u[0]["reactions"]
        with patch.object(t, "save", return_value=False):
            t.effect(
                1,
                dict(
                    op="mod",
                    stat="forgo_turn",
                    value=1,
                    target="other",
                    until="end",
                    reflect_tag="command",
                    save="will",
                    dc=16,
                ),
            )
        self.assertEqual(t.mod(0, "forgo_turn"), 0)
        self.assertEqual(t.mod(1, "forgo_turn"), 1)
        self.assertEqual(t.u[0]["reactions"], before - 1)

    def test_inspection_and_command(self):
        t = self.turn()
        t.fire(0, "swift", "Insightful Manipulator")
        self.assertEqual(t.u[0]["assessed"]["1"]["sr"], 31)
        self.assertNotIn("assessed", t.u[1])
        t.people[1]["languages"] = []
        with self.assertRaises(ValueError):
            t.fire(0, "main", "Pact Command halt")
        self.assertEqual(t.u[0]["left"]["pact"], 2)

    def test_wings_and_passage(self):
        t = self.turn()
        t.fire(0, "main", "Balor wings")
        self.assertEqual(t.mod(0, "flight"), 60)
        self.assertEqual(t.u[0]["left"]["Balor wings"], 2)
        # This test checks flight movement independently of an opportunity attack.
        t.people[1]["position"] = [15, 0, 0]
        t.prepare_action(dict(move=[0, 0, 30]))
        self.assertEqual(t.people[0]["position"][2], 30)
        t = self.turn()
        t.fire(0, "main", "Shadow Arts passage")
        self.assertEqual(t.mod(0, "trackless"), 1)

    def test_light_and_outline(self):
        t = self.turn(1)
        # Keep this visibility test outside Arik's threatened reach.  The
        # separate spell-like opportunity tests own activation disruption;
        # allowing a live opportunity here made the field assertion depend on
        # unseeded attack, defense and Concentration rolls.
        t.people[0]["position"] = [15, 0, 0]
        t.fire(1, "main", "Drow darkness")
        self.assertEqual(t.concealment(1, 0), 20)
        self.assertEqual(t.u[1]["left"]["Drow darkness"], 0)
        t = self.turn(1)
        t.people[0]["position"] = [15, 0, 0]
        t.c[0]["sr"] = 0
        t.fire(1, "main", "Faerie Fire")
        t.people[0]["invisible"] = True
        self.assertTrue(t.sees(1, 0))

    def test_imported_spell(self):
        card = copy.deepcopy(self.cards[0]["sources"][0])
        card["abilities"]["Quiet"] = dict(transcription="Silence", params=dict(level=3))
        card["policy"].append("Quiet")
        report = pit.a.validate(pit.sheets.compile_sheet(card))
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["fields"]["Quiet"]["rounds"], 30)
        with self.assertRaisesRegex(ValueError, "use roster"):
            pit.a.start([report, self.cards[1]], 1)
        actors = pit.actors(self.cards, 5)
        state = r.start([report, self.cards[1]], actors, 1, True)
        self.assertEqual(state["actors"][0]["fields"]["Quiet"]["radius"], 20)

    def test_dated_modifiers(self):
        for mode, dc in [("measured", 24), ("bound", 26)]:
            card = pit.prepare(mode, "default")[0]
            self.assertEqual(card["rules"]["talons routine"]["effects"][0]["declare"]["dc"], dc)
            self.assertEqual(card["rules"]["Rebuke"]["effects"][0]["dc"], 16)
            self.assertFalse(card["rules"]["Patient Defense"]["cost"])

    def test_pit_fields_survive_recompile(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            loaded = []
            for i, report in enumerate(self.cards):
                path = Path(folder) / f"{i}.json"
                path.write_text(json.dumps(report), encoding="utf8")
                restored = r.cli.load(path)
                self.assertEqual(restored["fields"], report["fields"])
                self.assertEqual(restored["spell_sources"], report["spell_sources"])
                loaded.append(restored)
            actors = pit.actors(loaded, 5)
            for actor in actors:
                actor.pop("fields")
            state = r.start(loaded, actors, 1, True)
            state["order"] = [0, 1]
            state, _ = r.step(state, {"main": "Shadow Arts silence"})
            self.assertIn("silent", terrain.tags(state["zones"], [0, 0, 0]))

    def test_reloaded_evidence_and_drift(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sheet.json"
            for mode in ("measured", "bound"):
                for report in pit.prepare(mode, "P-FSMQ"):
                    path.write_text(json.dumps(report), encoding="utf8")
                    restored = r.cli.load(path)
                    self.assertEqual(report["transcriptions"], restored["transcriptions"])
                    altered = copy.deepcopy(report)
                    altered["transcriptions"][0]["sha256"] = "0" * 64
                    path.write_text(json.dumps(altered), encoding="utf8")
                    with self.assertRaisesRegex(ValueError, "stale"):
                        r.cli.load(path)
                    inputs = copy.deepcopy(report["sources"])
                    name = next(iter(inputs[0]["reference_pins"]))
                    inputs[0]["reference_pins"][name] = "0" * 64
                    invalid = pit.a.validate(pit.sheets.compile_sheet(inputs))
                    self.assertFalse(invalid["ready"])
                    self.assertTrue(any("changed source" in e for e in invalid["errors"]))

    def test_visibility_lifecycle(self):
        for spell in ("Invisibility", "Invisibility, Greater"):
            card = copy.deepcopy(self.cards[0]["sources"][0])
            card["abilities"]["Vanish"] = dict(transcription=spell, params=dict(level=2))
            card["policy"].append("Vanish")
            report = pit.a.validate(pit.sheets.compile_sheet(card))
            self.assertTrue(report["ready"], report["errors"])
            state = r.start([report, self.cards[1]], pit.actors(self.cards, 5), 1, True)
            state["order"] = [0, 1]
            state, _ = r.step(state, dict(main="Vanish", swift="pass"))
            self.assertNotIn("Arik", r.observation(state, "Rilvyr"))
            with self.assertRaises(ValueError):
                r.step(state, dict(target="Arik", main="Ordinary"))
            t = r.Turn(state)
            self.assertTrue(t.sees(0, 0))
            t.people[1]["true_sight"] = 5
            self.assertTrue(t.sees(1, 0))
            t.people[1]["true_sight"] = 4
            self.assertFalse(t.sees(1, 0))
            t.u[0]["mods"].append(
                dict(group="faerie fire", stat="ac", value=0, until="end", expiry=99)
            )
            self.assertTrue(t.sees(1, 0))
            t.u[0]["mods"].pop()
            t.u[0]["turns"] += 2 if spell.endswith("Greater") else 20
            t.expire(0, "start")
            self.assertTrue(t.sees(1, 0))
            fresh = copy.deepcopy(self.cards)
            fresh[0] = report
            state = r.start(fresh, pit.actors(fresh, 5), 1, True)
            state["order"] = [0, 1]
            state, _ = r.step(state, dict(main="Vanish", swift="pass"))
            state, _ = r.step(state, dict(main="pass", swift="pass"))
            state, _ = r.step(state, dict(main="narrow routine", swift="pass"))
            self.assertEqual("Arik" in r.observation(state, "Rilvyr"), spell == "Invisibility")

    def test_ready_vanish_invalidates_target(self):
        card = copy.deepcopy(self.cards[0]["sources"][0])
        card["abilities"]["Vanish"] = dict(transcription="Invisibility", params=dict(level=2))
        card["policy"].append("Vanish")
        reports = [pit.a.validate(pit.sheets.compile_sheet(card)), self.cards[1]]
        actors = pit.actors(reports, 5)
        actors[0]["standard"].append("Vanish")
        state = r.start(reports, actors, 1, True)
        state["order"] = [0, 1]
        state, _ = r.step(
            state, dict(swift="pass", ready=dict(against="Rilvyr", when="Single", action="Vanish"))
        )
        revealed, _ = r.step(copy.deepcopy(state), dict(swift="pass", main="Single"))
        self.assertIn("Arik", r.observation(revealed, "Rilvyr"))
        state["preserve_concealment"] = ["Arik"]
        remaining = state["units"][0]["left"]["sovereign"]
        state, log = r.step(state, dict(swift="pass", main="Single"))
        self.assertTrue(any(e.get("cancelled") == "Single" for e in log["events"]))
        self.assertNotIn("Arik", r.observation(state, "Rilvyr"))
        self.assertEqual(state["units"][0]["left"]["sovereign"], remaining)
        state, _ = r.step(state, dict(main="narrow routine", swift="pass"))
        self.assertIn("Arik", r.observation(state, "Rilvyr"))

    def airborne(self, height=30):
        t = self.turn()
        t.people[0]["position"] = [0, 0, height]
        t.u[0]["mods"].append(
            dict(stat="flight", group="temporary", value=60, until="end", expiry=0)
        )
        return t

    def test_flight_sources(self):
        t = self.airborne()
        t.people[0]["fly"] = 20
        t.u[0]["mods"].append(
            dict(stat="flight", group="second", value=40, until="start", expiry=0)
        )
        self.assertEqual(t.travel(0)["fly"], 60)
        t.expire(0, "end")
        self.assertEqual(t.travel(0)["fly"], 40)
        t.expire(0, "start")
        self.assertEqual(t.travel(0)["fly"], 20)
        self.assertEqual(t.people[0]["position"][2], 30)

    def test_landing_policy(self):
        t = self.airborne()
        with self.assertRaisesRegex(ValueError, "fall_policy"):
            t.expire(0, "end")
        t = self.airborne()
        t.s["fall_policy"] = "safe"
        t.expire(0, "end")
        self.assertEqual(t.people[0]["position"][2], 0)
        t = self.airborne()
        t.s["zones"] = [dict(min=[-1, -1, 5], max=[1, 1, 10], tags=["solid"])]
        with self.assertRaisesRegex(ValueError, "obstruction"):
            t.expire(0, "end")

    def test_fall_in_live_turn(self):
        for height, dice in [(5, 0), (31, 3), (250, 20)]:
            t = self.airborne(height)
            t.s["fall_policy"] = "physical_d6"
            state, log = r.step(t.s, dict(main="pass", swift="pass"))
            event = next(e for e in log["events"] if "fall" in e)
            self.assertEqual(event["dice"], dice)
            self.assertEqual(r.Turn(state).people[0]["position"][2], 0)

    def test_form_loss_and_replacement(self):
        t = self.turn()
        t.s["fall_policy"] = "safe"
        t.change(0, "storm", "fixture")
        t.people[0]["position"] = [0, 0, 30]
        t.change(0, "storm talons", "fixture")
        self.assertEqual(t.people[0]["position"][2], 30)
        t.change(0, "monk", "fixture")
        self.assertEqual(t.people[0]["position"][2], 0)

    def test_independent_concealment(self):
        t = self.turn()
        t.people[0]["invisible"] = True
        t.u[0]["mods"].append(
            dict(stat="invisible", group="invisibility", value=1, until="end", expiry=0)
        )
        t.expire(0, "end")
        self.assertFalse(t.sees(1, 0))
        t.people[0]["invisible"] = False
        self.assertTrue(t.sees(1, 0))

    def test_fall_retry_and_voluntary_landing(self):
        t = self.airborne()
        original = copy.deepcopy(t.s)
        with self.assertRaisesRegex(ValueError, "fall_policy"):
            r.step(t.s, dict(main="pass", swift="pass"))
        self.assertEqual(t.s, original)
        state, log = r.step(t.s, dict(move=[0, 0, 0], main="pass", swift="pass"))
        self.assertFalse(any("fall" in e for e in log["events"]))
        self.assertEqual(r.Turn(state).people[0]["position"][2], 0)

    def test_monk_class_thresholds_are_not_grants(self):
        rows = self.cards[0]["monk_progression"]
        self.assertTrue(rows[1]["binding"])
        self.assertTrue(rows[1]["eligible"])
        self.assertEqual(rows[2]["levels_short"], 4)
        self.assertFalse(rows[2]["binding"])
        self.assertFalse(q.monk_progression(10, {})[1]["eligible"])
        self.assertFalse(q.monk_progression(14, {})[2]["eligible"])
        palm = q.monk_progression(15, {})[2]
        self.assertTrue(palm["eligible"])
        self.assertFalse(palm["binding"])
        with self.assertRaises(ValueError):
            q.monk_progression(True, {})

    def test_declared_stun_has_outcome(self):
        _, log = pit.fight(
            self.cards, "measured", "default", 5, 5000, adaptive=True, trace=True, revision=2, kernel=False
        )
        attempts = [
            e for turn in log for e in turn["events"] if e.get("ability") == "Stunning Fist"
        ]
        self.assertTrue(any(e["result"] == "no trigger" for e in attempts))
        for event in attempts:
            self.assertEqual(bool(event.get("no_trigger_reason")), event["result"] == "no trigger")

    def test_delayed_stun_spends_only_on_declaration(self):
        for delay in (False, True):
            s, logs = pit.fight(
                self.cards,
                "measured",
                "default",
                5,
                81000,
                adaptive=True,
                revision=2,
                trace=True,
                delay_stun=delay, kernel=False
            )
            events = [e for turn in logs for e in turn["events"]]
            waits = [e for e in events if e.get("reason") == "later comparable attack"]
            self.assertEqual(bool(waits), delay)
            declarations = [e for e in events if e.get("ability") == "Stunning Fist"]
            self.assertTrue(declarations)
            initial = self.cards[0]["card"]["pools"]["stun_daily"]["max"]
            self.assertEqual(s["units"][0]["left"]["stun_daily"], initial - len(declarations))
            self.assertTrue(all(e["time"] == "declare" for e in declarations))

    def test_suppression_trace_preserves_overlapping_causes(self):
        t = self.turn()
        t.d[0].apply_critical_turn_loss()
        t.u[0]["mods"].append(dict(stat="skip", group="stun.skip", value=1, until="end", expiry=1))
        log = t.run({})
        self.assertTrue(log["skipped"])
        self.assertEqual(
            [e["turn_suppression"] for e in log["events"] if "turn_suppression" in e],
            [["incapacitated", "stun.skip"]],
        )

    def test_mid_turn_stun_duration_is_explicit(self):
        # Keep the target alive through the next scheduling boundary in both variants.
        cards = copy.deepcopy(self.cards)
        cards[1]["card"].update(hp=328, max_hp=328)
        for mode, expected in [("current", False), ("next_target_end", True)]:
            _, logs = pit.fight(
                cards,
                "measured",
                "default",
                5,
                5052,
                adaptive=True,
                trace=True,
                revision=2,
                stun_duration=mode, kernel=False
            )
            turn = next(t for t in logs if t["round"] == 9 and t["actor"] == 1)
            self.assertEqual(turn["skipped"], expected)
            self.assertEqual(
                any("stun.skip" in e.get("turn_suppression", []) for e in turn["events"]), expected
            )
        # Owner ruling 2026-12-07: next_target_end is the default.
        _, logs = pit.fight(cards, "measured", "default", 5, 5052, adaptive=True, trace=True, revision=2, kernel=False)
        self.assertTrue(next(t for t in logs if t["round"] == 9 and t["actor"] == 1)["skipped"])

    def test_save_reserve_obeys_availability_and_manual_choice(self):
        t = self.turn()
        t.s["reserve_save"] = [1]
        t.u[1]["reactions"] = 1
        t.window = {"would_hit": True, "ac": 30}

        def choices():
            return pit.a.tactics.select(t, 1, "before", ["Wall of Blades"])[0]

        self.assertEqual(choices(), [])
        t.u[1]["spent"].append("Iron Heart Focus")
        self.assertEqual(choices(), ["Wall of Blades"])
        t.u[1]["spent"].clear()
        t.u[1]["reactions"] = 2
        self.assertEqual(choices(), ["Wall of Blades"])
        t.u[1]["reactions"] = 1
        self.assertTrue(t.fire(1, "before", "Wall of Blades"))
        self.assertEqual(t.u[1]["reactions"], 0)

    def test_power_attack_live_exchange(self):
        state = r.start(self.cards, pit.actors(self.cards, 5), 9, True)
        state["order"] = [0, 1]

        def attack(amount):
            result, log = r.step(
                state, dict(main="narrow routine", swift="pass", power_attack=amount)
            )
            return result, next(e for e in log["events"] if e.get("attacker") == "Arik")

        _, base = attack(0)
        after, changed = attack(2)
        self.assertEqual(changed["to_hit_mod"], base["to_hit_mod"] - 2)
        self.assertEqual(changed["raw_damage_before_dr"], base["raw_damage_before_dr"] + 2)
        self.assertEqual(after["units"][0]["power_attack"], 2)
        after, _ = r.step(after, dict(main="pass", swift="pass"))
        after, _ = r.step(after, dict(main="pass", swift="pass"))
        self.assertNotIn("power_attack", after["units"][0])
        for illegal in (-1, True, 21):
            with self.assertRaises(ValueError):
                attack(illegal)
        state["order"] = [1, 0]
        with self.assertRaisesRegex(ValueError, "qualified Power Attack"):
            r.step(state, dict(main="Ordinary", power_attack=1))

    def test_mixed_power_preflight_and_live_zero_exchange(self):
        # The Talons are one-handed by owner ruling (7 December 2026); strip
        # the category from effect 2 to keep the unclassified blocker covered.
        t = self.turn()
        rule = t.rules[0]["Kicks and Talons"]
        rule["effects"][1].pop("power_category")
        count = len(t.profile_offsets(0, rule["effects"][0]))
        t.u[0]["power_attack"] = [1] * count + [2]
        before = copy.deepcopy(t.u[0])
        self.assertIn(f"swing {count + 1}", t.power_blocker(0, rule))
        self.assertEqual(t.u[0], before)

        def talons(cards):
            state = r.start(cards, pit.actors(cards, 5), 9, True)
            state["order"] = [0, 1]
            state["units"][0]["form"] = "talons"
            state["units"][1]["native"]["hp"] = 10000
            return state

        cards = copy.deepcopy(self.cards)
        cards[0]["rules"]["Kicks and Talons"]["effects"][1].pop("power_category")
        state = talons(cards)
        plan = dict(main="Kicks and Talons", swift="pass", power_attack=2)
        with self.assertRaisesRegex(ValueError, f"effect 2, swing {count + 1}"):
            r.step(state, plan)
        plan["power_attack"] = [1] * count
        _, log = r.step(state, plan)
        attacks = [e for e in log["events"] if e.get("attacker") == "Arik"]
        self.assertGreater(len(attacks), count)
        self.assertEqual(attacks[0]["power_attack"]["damage_bonus"], 1)
        self.assertNotIn("power_attack", attacks[count])
        # As ruled, every Talon swing takes the declared amount 1:1.
        _, log = r.step(talons(self.cards), dict(main="Kicks and Talons", swift="pass", power_attack=2))
        attacks = [e for e in log["events"] if e.get("attacker") == "Arik"]
        self.assertGreater(len(attacks), count)
        self.assertEqual(attacks[count]["power_attack"]["damage_bonus"], 2)

    def test_talon_guard_keeps_ac_when_power_exchange_blocks_reply(self):
        cases = (([2], None, False), ([0, 2], None, True), ([2, 2], "one_hand", True))
        for exchanges, category, expected_reply in cases:
            with self.subTest(exchanges=exchanges, category=category):
                t = self.turn(i=1)
                t.u[0]["form"] = "talons"
                t.u[0]["power_attack"] = exchanges.copy()
                guard = "talons Perfect Parry"
                t.c[0]["policy"] = [guard]
                reply_profile = t.rules[0][guard]["effects"][0]["reply"]
                if category:
                    # The ruled default (7 December 2026).
                    self.assertEqual(reply_profile["power_category"], category)
                else:
                    reply_profile.pop("power_category")
                attack = dict(op="profile", accuracy=23, dice="1d6")
                with pit.a.f.using_dice(lambda sides: min(10, sides)):
                    t.profile(1, attack)
                self.assertTrue(any(e.get("ability") == guard for e in t.events))
                incoming = next(e for e in t.events if e.get("attacker") == "Rilvyr")
                self.assertEqual(incoming["target_ac"], 37)
                self.assertFalse(incoming["hit_chassis"])
                reply = next((e for e in t.events if e.get("attacker") == "Arik"), None)
                self.assertEqual(reply is not None, expected_reply)
                if category:
                    self.assertEqual(reply["power_attack"]["damage_bonus"], 2)
                self.assertEqual(any("riposte_skipped" in e for e in t.events), not expected_reply)
                self.assertEqual(t.u[0]["power_attack"], [2])

    def test_trip_preserves_prone_when_exchange_blocks_follow_up(self):
        t = self.turn()
        t.u[0]["form"] = "talons"
        t.u[0]["power_attack"] = [2]
        trip = copy.deepcopy(t.rules[0]["Trip"]["effects"][0]["contact"][0])
        self.assertEqual(trip["follow"]["power_category"], "one_hand")
        trip["follow"].pop("power_category")
        with pit.a.f.using_dice(lambda sides: min(10, sides)):
            t.effect(0, trip)
        self.assertTrue(t.u[1]["prone"])
        self.assertEqual(t.u[0]["power_attack"], [2])
        self.assertTrue(any("trip_follow_up_skipped" in e for e in t.events))

    def test_unclassified_opportunity_does_not_abort_movement(self):
        cards = copy.deepcopy(self.cards)
        cards[0]["rules"]["talons single"]["effects"][0].pop("power_category")
        state = r.start(cards, pit.actors(cards, 5), 9, True)
        state["order"] = [1, 0]
        state["units"][0]["form"] = "talons"
        state["units"][0]["power_attack"] = [2]
        budget = state["units"][0]["opportunity_left"]
        after, log = r.step(state, dict(move=[20, 0, 0]))
        self.assertEqual(after["actors"][1]["position"], [20, 0, 0])
        self.assertEqual(after["units"][0]["power_attack"], [2])
        self.assertEqual(after["units"][0]["opportunity_left"], budget)
        self.assertTrue(any(e.get("opportunity_skipped") == "talons single" for e in log["events"]))

    def test_power_preview_tracks_shared_slots_without_spending(self):
        t = self.turn()
        t.u[0]["left"]["sample"] = 1
        known = dict(op="profile", paid_slot="sample", power_category="unarmed")
        rule = dict(effects=[dict(op="profile", ranged=True), known, known, dict(op="profile")])
        t.u[0]["power_attack"] = [1, 1, 1, 1]
        self.assertIn("effect 4, swing 4", t.power_blocker(0, rule))
        self.assertEqual(t.u[0]["left"]["sample"], 1)
        t.u[0]["power_attack"][-1] = 0
        self.assertIsNone(t.power_blocker(0, rule))

    def test_audit_leaves_only_the_trip_touch_unclassified(self):
        from migration.sheet_audit import missing_categories

        # The Talons are one-handed by owner ruling (7 December 2026); the
        # trip touch attack is not a Talon swing and stays unclassified.
        gaps = missing_categories(self.cards[0])
        self.assertEqual(gaps, [("Trip", "effects[0]")])
        self.assertNotIn(("storm Perfect Parry", "effects[0].reply"), gaps)
        self.assertNotIn(("Paired Narrow", "effects[1]"), gaps)
        self.assertNotIn(("Paired Narrow", "effects[0]"), gaps)
        self.assertNotIn(("Lightning Arsenal at 30 ft", "effects[0]"), gaps)

    def test_power_categories(self):
        for category, factor in [
            ("light", 0),
            ("unarmed", 1),
            ("natural", 1),
            ("one_hand", 1),
            ("two_hand", 2),
        ]:
            self.assertEqual(
                pit.a.power_exchange(3, dict(power_category=category)), (3, 3 * factor)
            )
        self.assertEqual(pit.a.power_exchange(3, dict(ranged=True)), (0, 0))
        with self.assertRaisesRegex(ValueError, "explicit melee category"):
            pit.a.power_exchange(3, {})

    def test_expertise_in_live_exchange(self):
        state = r.start(self.cards, pit.actors(self.cards, 5), 1, True)
        state["order"] = [1, 0]

        def attack(amount):
            result, log = r.step(state, dict(main="Ordinary", swift="pass", expertise=amount))
            attacks = [e for e in log["events"] if "attacker" in e]
            return result, attacks[0], next(e for e in attacks if e["attacker"] == "Arik")

        _, base, response = attack(0)
        result, changed, counter = attack(3)
        self.assertEqual(changed["to_hit_mod"], base["to_hit_mod"] - 3)
        self.assertEqual(counter["target_ac"], response["target_ac"] + 3)
        self.assertEqual(result["units"][1]["expertise"], 3)
        result, _ = r.step(result, dict(main="pass", swift="pass"))
        result, _ = r.step(result, dict(main="pass", swift="pass"))
        self.assertNotIn("expertise", result["units"][1])
        with self.assertRaises(ValueError):
            attack(6)
        with self.assertRaisesRegex(ValueError, "named melee"):
            r.step(state, dict(main="Greater Insightful Strike", expertise=2))

    def cleave_fixture(self):
        cards = copy.deepcopy(self.cards)
        actors = pit.actors(cards, 5)
        victim = cards[1]
        victim["card"].update(
            ac=1, dr=0, hp=1, max_hp=1, policy=[], traits={"critical_immune": True}
        )
        actors[1]["position"] = [5, 0, 0]
        for name, pos in [("second", [0, 5, 0]), ("third", [-5, 0, 0])]:
            cards.append(copy.deepcopy(victim))
            actors.append(dict(actors[1], id=name, position=pos))
        state = r.start(cards, actors, 9, True)
        state["order"] = [0, 1, 2, 3]
        for unit in state["units"][1:]:
            unit["native"]["all_out"] = True
        return state

    def test_cleave_chain_and_bonus(self):
        state = self.cleave_fixture()
        before = copy.deepcopy(state["actors"][0]["position"])
        result, log = r.step(
            state, dict(target="Rilvyr", main="narrow routine", swift="pass", power_attack=2)
        )
        chain = [e for e in log["events"] if "cleave" in e]
        self.assertEqual([e["cleave"] for e in chain], ["cleave", "great cleave"])
        self.assertEqual([e["next_target"] for e in chain], ["second", "third"])
        self.assertEqual(result["actors"][0]["position"], before)
        attacks = [e for e in log["events"] if e.get("attacker") == "Arik"]
        self.assertEqual([e["to_hit_mod"] for e in attacks], [29, 29, 29])
        self.assertEqual(result["winner"], state["actors"][0]["team"])

    def test_cleave_limits(self):
        for case, count in [
            ("ordinary", 1),
            ("declined", 0),
            ("hidden", 0),
            ("far", 0),
            ("barrier", 0),
            ("survival", 0),
        ]:
            s = self.cleave_fixture()
            if case == "ordinary":
                s["sheets"][0]["feat_checks"] = [
                    x for x in s["sheets"][0]["feat_checks"] if x["name"] != "Great Cleave"
                ]
            if case == "declined":
                s["decline_cleave"] = ["Arik"]
            if case == "hidden":
                for x in s["actors"][2:]:
                    x["invisible"] = True
                s["actors"][0].pop("true_sight", None)
            if case == "far":
                for x in s["actors"][2:]:
                    x["position"] = [30, 0, 0]
            if case == "barrier":
                s["zones"] = [dict(min=[-6, 1, -1], max=[1, 2, 1], tags=["barrier"])]
                s["actors"][3]["position"] = [30, 0, 0]
            if case == "survival":
                s["sheets"][1]["card"]["survival_pool"] = "test"
                s["units"][1]["left"]["test"] = 50
            _, log = r.step(s, dict(target="Rilvyr", main="narrow routine", swift="pass"))
            self.assertEqual(sum("cleave" in e for e in log["events"]), count, case)

    def test_surge_condition_and_recovery_gate(self):
        t = self.turn(1)
        with self.assertRaises(ValueError):
            t.fire(1, "main", "Iron Heart Surge")
        for group in ("slow", "blind"):
            t.u[1]["mods"].append(dict(group=group, stat="ac", value=-1, until="end", expiry=5))
        old = t.mod(1, "accuracy")
        t.fire(1, "main", "Iron Heart Surge")
        self.assertEqual(t.mod(1, "accuracy"), old + 2)
        groups = {m["group"] for m in t.u[1]["mods"]}
        self.assertNotIn("slow", groups)
        self.assertIn("blind", groups)
        with self.assertRaises(ValueError):
            t.fire(1, "main", "Iron Heart Surge")

    def test_surge_can_remove_a_declared_condition_without_removing_the_others(self):
        state = r.start(self.cards, pit.actors(self.cards, 5), 1, True)
        state["order"] = [1, 0]
        for group in ("slow", "blind"):
            state["units"][1]["mods"].append(
                dict(group=group, stat="ac", value=-1, until="end", expiry=5)
            )
        requested = dict(main="Iron Heart Surge", swift="pass", purge_group="blind")
        result, log = r.step(state, requested)
        groups = {m["group"] for m in result["units"][1]["mods"]}
        self.assertIn("slow", groups)
        self.assertNotIn("blind", groups)
        self.assertIn("Iron Heart Surge", result["units"][1]["spent"])
        self.assertEqual([e["removed"] for e in log["events"] if "removed" in e], ["blind"])
        self.assertEqual(r.Turn(result).mod(1, "accuracy") - r.Turn(state).mod(1, "accuracy"), 2)
        self.assertTrue(any(m["group"] == "surge" for m in result["units"][1]["mods"]))
        result, _ = r.step(result, dict(main="pass", swift="pass"))
        self.assertTrue(any(m["group"] == "surge" for m in result["units"][1]["mods"]))
        result, _ = r.step(result, dict(main="pass", swift="pass"))
        self.assertFalse(any(m["group"] == "surge" for m in result["units"][1]["mods"]))
        with self.assertRaisesRegex(ValueError, "no qualifying condition"):
            r.step(state, dict(requested, purge_group="silenced"))
        with self.assertRaisesRegex(ValueError, "supported condition"):
            r.step(state, dict(requested, purge_group="stun.skip"))
        with self.assertRaisesRegex(ValueError, "explicit main action"):
            r.step(state, dict(requested, main="auto"))

    def test_escape_requires_hold_and_checks_result(self):
        for roll, escaped in [(1, False), (20, True)]:
            t = self.turn(1)
            with self.assertRaises(ValueError):
                t.fire(1, "main", "Escape")
            t.u[0]["holding"] = dict(target=1, escape=18)
            t.u[1]["held_by"] = 0
            with patch.object(pit.a.f, "roll_d20", return_value=roll):
                t.fire(1, "main", "Escape")
            self.assertEqual("held_by" not in t.u[1], escaped)
            self.assertEqual("holding" not in t.u[0], escaped)

    def test_mobile_preparation_pays_for_extra_movement(self):
        cards = pit.prepare("measured", "mobile")
        s = r.start(cards, pit.actors(cards, 100), 3, True)
        s["order"] = [1, 0]
        plan = dict(move=[5, 0, 0], main="pass", swift="pass")
        with self.assertRaises(ValueError):
            r.step(s, plan)
        state, _ = r.step(s, dict(plan, stride="Quicksilver Motion"))
        self.assertEqual(state["actors"][1]["position"], [5, 0, 0])
        self.assertIn("Quicksilver Motion", state["units"][1]["spent"])
        with self.assertRaises(ValueError):
            r.step(s, dict(plan, stride="Quicksilver Motion", swift="Recover"))

    def test_reserve_single_and_range(self):
        for label in ("Reserve", "Single"):
            t = self.turn(1, 10)
            with self.assertRaises(ValueError):
                t.fire(1, "main", label)
            t = self.turn(1)
            with pit.a.f.using_dice(t.die):
                t.fire(1, "main", label)
            self.assertTrue(any(e.get("attacker") == "Rilvyr" for e in t.events))

    def test_racial_light_cost_and_expiry(self):
        t = self.turn(1)
        # This case isolates resource cost and field expiry. Keep Arik outside
        # his five-foot threat so the separate spell-like disruption test owns
        # the opportunity/concentration branch.
        t.people[0]["position"] = [15, 0, 0]
        t.fire(1, "main", "Dancing Lights")
        self.assertIn("light", terrain.tags(t.zones, t.people[1]["position"]))
        with self.assertRaises(ValueError):
            t.fire(1, "main", "Dancing Lights")
        t.round += 11
        self.assertNotIn("light", terrain.tags(t.zones, t.people[1]["position"]))

    def test_initial_speed_expires(self):
        t = self.turn(1)
        self.assertEqual(t.mod(1, "extra"), 1)
        t.u[1]["turns"] = 10
        t.expire(1, "end")
        self.assertEqual(t.mod(1, "extra"), 0)
        self.assertEqual(t.mod(1, "ref"), 0)
        cards = pit.prepare("measured", "punishing")
        s = r.start(cards, pit.actors(cards, 5), 1, True)
        self.assertTrue(any("punish" in m["group"].lower() for m in s["units"][1]["mods"]))

    def test_all_form_attack_and_guard_windows(self):
        for mode in ("measured", "open", "bound"):
            cards = pit.prepare(mode, "default")
            for label, rule in cards[0]["rules"].items():
                if not rule.get("forms") or rule["effects"][0]["op"] not in ("profile", "guard"):
                    continue
                with self.subTest(mode=mode, label=label):
                    s = r.start(cards, pit.actors(cards, 5), 17, True)
                    s["order"] = [0, 1] if rule["time"] == "main" else [1, 0]
                    t = r.Turn(s)
                    t.bind(t.i, 1 - t.i)
                    t.swift = True
                    t.moved = False
                    t.window = dict(ac=20, would_hit=True, melee_contact=True)
                    wrong = next(n for n in t.c[0]["forms"] if n not in rule["forms"])
                    t.u[0]["form"] = wrong
                    with self.assertRaises(ValueError):
                        t.fire(0, rule["time"], label)
                    t.u[0]["form"] = rule["forms"][0]
                    if rule.get("requires_effect") == "dream":
                        with self.assertRaises(ValueError):
                            t.fire(0, rule["time"], label)
                        # Dream Knowledge is cast from a blade form; a body
                        # Balor (storm talons, owner ruling 8 Dec 2026) uses
                        # the dream after a disarm.
                        dream_forms = cards[0]["rules"]["Dream Knowledge"].get("forms") or [rule["forms"][0]]
                        if rule["forms"][0] not in dream_forms:
                            t.u[0]["form"] = dream_forms[0]
                        t.fire(0, "swift", "Dream Knowledge")
                        t.u[0]["form"] = rule["forms"][0]
                    before = dict(t.u[0]["left"])
                    with pit.a.f.using_dice(t.die):
                        self.assertTrue(t.fire(0, rule["time"], label))
                    for key, cost in rule.get("cost", {}).items():
                        self.assertLessEqual(t.u[0]["left"][key], before[key] - cost)
                    if rule["effects"][0]["op"] == "guard":
                        self.assertGreater(t.window["ac"], 20)
                        self.assertIn("reply", t.window)
                    else:
                        self.assertTrue(any(e.get("attacker") == "Arik" for e in t.events))

    def test_wholeness_and_afterimage(self):
        t = self.turn()
        with self.assertRaises(ValueError):
            t.fire(0, "main", "Wholeness")
        t.d[0].hp = 10
        t.u[0]["left"]["healing"] = 7
        t.fire(0, "main", "Wholeness")
        self.assertEqual(t.d[0].hp, 17)
        self.assertEqual(t.u[0]["left"]["healing"], 0)
        with self.assertRaises(ValueError):
            t.fire(0, "main", "Wholeness")
        t = self.turn(1)
        t.fire(0, "hurt", "Afterimage")
        self.assertEqual(t.mod(0, "phase"), 50)
        with self.assertRaises(ValueError):
            t.fire(0, "hurt", "Afterimage")
        t.u[0]["turns"] += 1
        t.expire(0, "start")
        self.assertEqual(t.mod(0, "phase"), 0)

    def test_detonation_terrain_and_charge(self):
        t = self.turn()
        label = "Detonation on conductive ground"
        with self.assertRaises(ValueError):
            t.fire(0, "main", label)
        t.s["zones"] = [dict(min=[-10, -10, -1], max=[10, 10, 1], tags=["conductive"])]
        hp = t.d[1].hp
        with pit.a.f.using_dice(t.die):
            t.fire(0, "main", label)
        self.assertLess(t.d[1].hp, hp)
        self.assertEqual(t.u[0]["left"]["burst"], 0)
        with self.assertRaises(ValueError):
            t.fire(0, "main", label)

    def test_dated_power_dial(self):
        state = r.start(self.cards, pit.actors(self.cards, 5), 1, True)
        state["order"] = [0, 1]
        with self.assertRaises(ValueError):
            r.step(state, dict(main="narrow routine", power_attack=6))
        state["units"][0]["form"] = "tempest"
        state["units"][1]["native"]["hp"] = 10000
        plan = dict(main="tempest routine", swift="pass", power_attack=[5, 0, 3, 1])
        _, log = r.step(state, plan)
        attacks = [e for e in log["events"] if e.get("attacker") == "Arik"]
        self.assertEqual(
            [e.get("power_attack", {}).get("damage_bonus", 0) for e in attacks[:4]], [10, 0, 6, 2]
        )
        self.assertEqual(plan["power_attack"], [5, 0, 3, 1])
        self.assertEqual(
            next(
                e["power_attack_declaration"]
                for e in log["events"]
                if "power_attack_declaration" in e
            ),
            plan["power_attack"],
        )

    def test_slow_fall_needs_contact(self):
        t = self.airborne(60)
        t.s["zones"] = [dict(min=[-1, -1, 0], max=[1, 1, 60], tags=["wall_contact"])]
        t.s["fall_policy"] = "physical_d6"
        with pit.a.f.using_dice(t.die):
            t.expire(0, "end")
        event = next(e for e in t.events if "fall" in e)
        self.assertEqual((event["slow_fall"], event["dice"]), (50, 1))

    def test_proposed_cp_ledger(self):
        report = self.cards[1]
        ledger = report["derived"]["cp_ledger"]
        self.assertEqual(ledger["total"], 840)
        self.assertEqual(ledger["categories"]["Skills"], 256)
        sources = copy.deepcopy(report["sources"])
        native = next(x for x in sources if "cp_ledger" in x)
        native["cp_ledger"]["Purchases"]["duplicate"] = 10
        bad = pit.sheets.compile_sheet(sources)
        self.assertTrue(any("850" in e for e in bad["errors"]))

    def test_narrow_grips_share_item(self):
        state = r.start(self.cards, pit.actors(self.cards, 5), 9, True)
        state["order"] = [0, 1]

        def attack(form, label):
            result, log = r.step(state, dict(form=form, main=label, swift="pass", power_attack=[2]))
            return result, next(e for e in log["events"] if e.get("attacker") == "Arik")

        _, one = attack("narrow", "narrow routine")
        result, two = attack("Narrow both", "Narrow both routine")
        self.assertEqual(one["to_hit_mod"], two["to_hit_mod"])
        self.assertEqual(two["raw_damage_before_dr"], one["raw_damage_before_dr"] + 4)
        t = r.Turn(result)
        self.assertEqual(t.form(0)["defense"], 14)
        self.assertFalse(t.form(0)["unbalanced"])
        t.lost(0, "disarmed")
        with self.assertRaisesRegex(ValueError, "retrieve item"):
            t.change(0, "narrow", "fixture")

    def test_quick_draw_and_stow_use_live_action_economy(self):
        reports = pit.prepare("unarmed", "default")
        state = r.start(reports, pit.actors(reports, 5), 31, True)
        state["order"] = [0, 1]
        result, log = r.step(
            state, dict(form="tempest", main="tempest routine", swift="pass")
        )
        quick = next(e for e in log["events"] if "quick_draw" in e)
        self.assertEqual(quick["quick_draw"], "Tempest")
        self.assertEqual(quick["item_source"]["sha256"], pit.ITEM_SOURCES["Tempest"]["sha256"])
        self.assertEqual(quick["action_source"]["name"], "Quick Draw")
        self.assertEqual(result["units"][0]["form"], "tempest")
        self.assertFalse(any("equipment_transition" in e for e in log["events"]))
        self.assertTrue(any(e.get("ability") == "tempest routine" for e in log["events"]))

        no_quick = copy.deepcopy(reports)
        no_quick[0]["feat_checks"] = [
            x for x in no_quick[0]["feat_checks"] if x["name"] != "Quick Draw"
        ]
        state = r.start(no_quick, pit.actors(no_quick, 5), 31, True)
        state["order"] = [0, 1]
        before = copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError, "illegal main action"):
            r.step(state, dict(form="tempest", main="tempest routine", swift="pass"))
        self.assertEqual(state, before)
        _, log = r.step(
            state, dict(form="tempest", main="tempest single", swift="pass")
        )
        equipment = next(e for e in log["events"] if "equipment_transition" in e)
        self.assertEqual(
            [{k: x[k] for k in ("operation", "item", "action")} for x in equipment["actions"]],
            [dict(operation="draw", item="Tempest", action="move")],
        )
        self.assertEqual(equipment["actions"][0]["item_source"]["sha256"], pit.ITEM_SOURCES["Tempest"]["sha256"])
        self.assertEqual(equipment["actions"][0]["action_source"]["name"], "Quick Draw")

    def test_quick_draw_does_not_waive_stowing(self):
        reports = pit.prepare("measured", "default")
        state = r.start(reports, pit.actors(reports, 5), 32, True)
        state["order"] = [0, 1]
        _, log = r.step(
            state, dict(form="talons", main="talons single", swift="pass")
        )
        equipment = next(e for e in log["events"] if "equipment_transition" in e)
        self.assertEqual(
            [{k: x[k] for k in ("operation", "item", "action")} for x in equipment["actions"]],
            [dict(operation="stow", item="Narrow Measure", action="move")],
        )
        self.assertEqual(equipment["actions"][0]["item_source"]["sha256"], pit.ITEM_SOURCES["Narrow Measure"]["sha256"])
        self.assertEqual(equipment["actions"][0]["action_source"]["name"], "sheathe a weapon")
        self.assertFalse(any("quick_draw" in e for e in log["events"]))

    def test_equipment_transition_sources_survive_and_fail_closed(self):
        reports = pit.prepare("measured", "default")
        forms = json.loads(json.dumps(reports[0]["card"]["forms"]))
        self.assertEqual(forms["narrow"]["item_source"], forms["Narrow both"]["item_source"])
        self.assertEqual(forms["tempest"]["item_source"], forms["storm"]["item_source"])
        self.assertNotEqual(forms["narrow"]["item_source"], forms["tempest"]["item_source"])

        source = copy.deepcopy(reports[0]["card"])
        source["forms"]["narrow"]["draw_source"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "changed draw action source"):
            pit.a.validate(pit.sheets.compile_sheet([source]))

    def test_deliberate_drop_is_free_sourced_and_recoverable(self):
        reports = pit.prepare("measured", "default")
        state = r.start(reports, pit.actors(reports, 5), 33, True)
        state["order"] = [0, 1]
        result, log = r.step(
            state,
            dict(
                form="talons",
                drop_item=True,
                main="talons routine",
                swift="pass",
                power_attack=[0] * 10,
            ),
        )
        transition = next(e for e in log["events"] if "equipment_transition" in e)
        drop = transition["actions"][0]
        self.assertEqual((drop["operation"], drop["item"], drop["action"]), ("drop", "Narrow Measure", "free"))
        self.assertEqual(drop["action_source"]["name"], "drop an item")
        self.assertEqual(drop["item_source"]["sha256"], pit.ITEM_SOURCES["Narrow Measure"]["sha256"])
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
        self.assertTrue(any(e.get("ability") == "talons routine" for e in log["events"]))
        self.assertEqual(result["dropped"]["Arik"]["narrow"], [0, 0, 0])
        turn = r.Turn(result)
        with self.assertRaisesRegex(ValueError, "retrieve item before switching"):
            turn.change(0, "narrow", "fixture")

        result["order"] = [0, 1]
        result["index"] = 0
        recovered, recovery_log = r.step(
            result, dict(retrieve="narrow", main="pass", swift="pass")
        )
        self.assertEqual(recovered["units"][0]["form"], "narrow")
        self.assertNotIn("narrow", recovered["dropped"]["Arik"])
        self.assertTrue(any(e.get("reason") == "retrieved" for e in recovery_log["events"]))

    def test_combat_reflexes_opportunity_budget_and_movement(self):
        reports = pit.prepare("measured", "default")
        actors = pit.actors(reports, 5)
        actors[0]["flat_footed"] = True
        actors[1]["position"] = [5, 0, 0]
        state = r.start(reports, actors, 41, True)
        state["order"] = [1, 0]
        self.assertEqual(state["units"][0]["opportunity_max"], 8)
        _, log = r.step(
            state, dict(path=[[10, 0, 0], [15, 0, 0]], main="pass", swift="pass")
        )
        events = [e for e in log["events"] if "opportunity_attack" in e]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["opportunity_attack"], "narrow single")
        self.assertEqual(events[0]["remaining"], 7)
        self.assertTrue(events[0]["source"])

    def test_five_foot_step_and_flat_footed_limits(self):
        reports = pit.prepare("measured", "default")
        actors = pit.actors(reports, 5)
        state = r.start(reports, actors, 42, True)
        state["order"] = [1, 0]
        _, log = r.step(state, dict(move=[10, 0, 0], main="pass", swift="pass"))
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))

        no_reflexes = copy.deepcopy(reports)
        no_reflexes[0]["feat_checks"] = [
            x for x in no_reflexes[0]["feat_checks"] if x["name"] != "Combat Reflexes"
        ]
        actors = pit.actors(no_reflexes, 5)
        actors[0]["flat_footed"] = True
        state = r.start(no_reflexes, actors, 43, True)
        state["order"] = [1, 0]
        self.assertEqual(state["units"][0]["opportunity_max"], 1)
        _, log = r.step(state, dict(move=[15, 0, 0], main="pass", swift="pass"))
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))

    def test_opportunity_budget_resets_each_round(self):
        reports = pit.prepare("measured", "default")
        actors = pit.actors(reports, 5)
        state = r.start(reports, actors, 44, True)
        state["order"] = [0, 1]
        state["index"] = 1
        state["units"][0]["opportunity_left"] = 0
        _, log = r.step(state, dict(move=[15, 0, 0], main="pass", swift="pass"))
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
        state, _ = r.step(state, dict(main="pass", swift="pass"))
        state["actors"][1]["position"] = [5, 0, 0]
        _, log = r.step(state, dict(move=[15, 0, 0], main="pass", swift="pass"))
        self.assertTrue(any("opportunity_attack" in e for e in log["events"]))

    def test_mobility_applies_only_to_eligible_opportunity_ac(self):
        reports = pit.prepare("measured", "default")

        def target_ac(cards, stunned=False):
            cards = copy.deepcopy(cards)
            if stunned:
                cards[1]["card"]["dex_denial_loss"] = 7
            actors = pit.actors(cards, 5)
            state = r.start(cards, actors, 45, True)
            state["order"] = [1, 0]
            if stunned:
                state["units"][0]["dreams"] = {
                    "Rilvyr": dict(engaged=True, learned=True, used=1)
                }
            _, log = r.step(state, dict(move=[15, 0, 0], main="pass", swift="pass"))
            attack = next(e for e in log["events"] if e.get("attacker") == "Arik")
            return attack

        mobile = target_ac(reports)
        self.assertEqual(mobile["mobility"]["bonus"], 4)
        no_mobility = copy.deepcopy(reports)
        no_mobility[1]["feat_checks"] = [
            x for x in no_mobility[1]["feat_checks"] if x["name"] != "Mobility"
        ]
        ordinary = target_ac(no_mobility)
        self.assertEqual(mobile["target_ac"], ordinary["target_ac"] + 4)
        suppressed = target_ac(reports, stunned=True)
        self.assertNotIn("mobility", suppressed)

    def test_standing_and_retrieval_provoke_before_state_change(self):
        reports = pit.prepare("measured", "default")

        state = r.start(reports, pit.actors(reports, 5), 46, True)
        state["order"] = [0, 1]
        state["units"][0]["prone"] = True
        result, log = r.step(state, dict(main="pass", swift="pass"))
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(event["provoked_by_action"], "stand up from prone")
        self.assertEqual(event["action_source"], "PH p.133-160")
        attack = next(e for e in log["events"] if e.get("attacker") == "Rilvyr")
        self.assertEqual(attack["target_ac"], reports[0]["card"]["ac"] - 4)
        self.assertNotIn("prone", result["units"][0])

        state = r.start(reports, pit.actors(reports, 5), 47, True)
        state["order"] = [0, 1]
        turn = r.Turn(state)
        turn.lost(0, "disarmed")
        turn.u[0]["statuses"].append("disarmed")
        for body, unit in zip(turn.d, turn.u):
            unit["native"] = pit.a.asdict(body)
        state = turn.s
        result, log = r.step(
            state, dict(retrieve="narrow", main="pass", swift="pass")
        )
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(event["provoked_by_action"], "pick up an item")
        self.assertLess(log["events"].index(event), next(
            n for n, e in enumerate(log["events"]) if e.get("reason") == "retrieved"
        ))
        self.assertEqual(result["units"][0]["form"], "narrow")

    def test_stowing_provokes_but_quick_draw_does_not(self):
        reports = pit.prepare("measured", "default")
        state = r.start(reports, pit.actors(reports, 5), 48, True)
        state["order"] = [0, 1]
        result, log = r.step(
            state, dict(form="talons", main="talons single", swift="pass")
        )
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(event["provoked_by_action"], "sheathe a weapon")
        self.assertLess(log["events"].index(event), next(
            n for n, e in enumerate(log["events"]) if e.get("reason") == "own turn"
        ))
        self.assertEqual(result["units"][0]["form"], "talons")

        reports = pit.prepare("unarmed", "default")
        state = r.start(reports, pit.actors(reports, 5), 49, True)
        state["order"] = [0, 1]
        _, log = r.step(
            state, dict(form="tempest", main="tempest routine", swift="pass")
        )
        self.assertTrue(any("quick_draw" in e for e in log["events"]))
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))

    def test_opportunity_interrupt_cancels_the_provoking_transition(self):
        reports = pit.prepare("measured", "default")
        attack = reports[1]["rules"]["Single"]["effects"][0]
        attack.update(accuracy=100, bonus=500, dice="1d6")
        state = r.start(reports, pit.actors(reports, 5), 51, True)
        state["order"] = [0, 1]
        state["units"][0]["left"]["essence"] = 0
        state["units"][0]["left"]["death_throes"] = 0
        result, log = r.step(
            state, dict(form="talons", main="talons single", swift="pass")
        )
        self.assertLessEqual(result["units"][0]["native"]["hp"], 0)
        self.assertEqual(result["units"][0]["form"], "narrow")
        self.assertTrue(any(e.get("cancelled") == "sheathe a weapon" for e in log["events"]))

    def test_spell_like_opportunity_can_disrupt_rilvyr(self):
        reports = pit.prepare("measured", "default")
        for name in ("Drow darkness", "Dancing Lights", "Faerie Fire"):
            self.assertEqual(reports[1]["rules"][name]["provokes"], "use spell-like ability")
        incomplete = pit.actors(reports, 5)
        del incomplete[1]["spells"]["Drow darkness"]
        with self.assertRaisesRegex(ValueError, "requires concentration data"):
            r.start(reports, incomplete, 1, True)
        reports[0]["rules"]["narrow single"]["effects"][0].update(
            accuracy=100, bonus=20, dice="1d6"
        )
        actors = pit.actors(reports, 5)
        actors[1]["spells"]["Drow darkness"]["concentration"] = -100
        state = r.start(reports, actors, 1, True)
        state["order"] = [1, 0]
        result, log = r.step(state, dict(main="Drow darkness", swift="pass"))
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(event["provoked_by_action"], "use spell-like ability")
        self.assertTrue(any(e.get("reason") == "concentration" for e in log["events"]))
        self.assertFalse(any("created" in e for e in log["events"]))
        self.assertEqual(result["units"][1]["left"]["Drow darkness"], 0)

        actors = pit.actors(reports, 5)
        actors[1]["spells"]["Drow darkness"]["concentration"] = 100
        state = r.start(reports, actors, 1, True)
        state["order"] = [1, 0]
        _, log = r.step(state, dict(main="Drow darkness", swift="pass"))
        self.assertTrue(any("concentration" in e for e in log["events"]))
        self.assertTrue(any("created" in e for e in log["events"]))

    def test_declared_ranged_attack_provokes_without_magic_data(self):
        reports = pit.prepare("measured", "default")
        reports[0]["rules"]["Lightning Arsenal at 30 ft"]["provokes"] = "attack (ranged)"
        state = r.start(reports, pit.actors(reports, 5), 52, True)
        state["order"] = [0, 1]
        _, log = r.step(
            state, dict(main="Lightning Arsenal at 30 ft", swift="pass")
        )
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(event["provoked_by_action"], "attack (ranged)")

    def test_withdrawal_protects_only_the_starting_square(self):
        reports = pit.prepare("measured", "default")
        state = r.start(reports, pit.actors(reports, 5), 53, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(move=[20, 0, 0], withdraw=True))
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
        move = next(e for e in log["events"] if e.get("withdrawal"))
        self.assertTrue(move["spent_main"])

        state = r.start(reports, pit.actors(reports, 5), 53, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(path=[[10, 0, 0], [20, 0, 0]], withdraw=True))
        self.assertTrue(any("opportunity_attack" in e for e in log["events"]))

    def test_tumble_checks_each_opponent_once_in_declared_order(self):
        reports = list(self.cards)
        actors = pit.actors(reports, 5)
        actors[0]["tumble"] = 100
        actors[1]["position"] = [0, 5, 0]
        actors[1]["reach"] = 10
        actors.append(dict(actors[1], id="Second", position=[0, -5, 0]))
        reports.append(reports[1])
        state = r.start(reports, actors, 54, True)
        state["order"] = [0, 1, 2]
        plan = dict(path=[[5, 0, 0], [15, 0, 0]], tumble=True, tumble_order=["Second"])
        _, log = r.step(state, plan)
        checks = [e for e in log["events"] if "tumble" in e]
        self.assertEqual([(e["opponent"], e["dc"]) for e in checks],
                         [("Second", 15), ("Rilvyr", 17)])
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
        with self.assertRaisesRegex(ValueError, "tie order"):
            r.step(state, dict(plan, tumble_order=["Second", "Second"]))

        actors[0]["tumble"] = 9
        trial = r.start(reports, actors, 8, True)
        trial["order"] = [0, 1, 2]
        _, log = r.step(trial, plan)
        checks = [e["success"] for e in log["events"] if "tumble" in e]
        self.assertEqual(checks, [True, False])
        self.assertEqual([e["actor"] for e in log["events"] if "opportunity_attack" in e], [1])

        actors[0]["tumble"] = 100
        actors[2]["position"] = [15, 0, 0]
        actors[2]["reach"] = 5
        state = r.start(reports, actors, 54, True)
        state["order"] = [0, 1, 2]
        _, log = r.step(state, dict(plan, path=[[10, 0, 0], [10, 10, 0]]))
        checks = [e for e in log["events"] if "tumble" in e]
        self.assertEqual([(e["opponent"], e["dc"], e["origin"]) for e in checks],
                         [("Rilvyr", 15, [0, 0, 0]), ("Second", 17, [10, 0, 0])])

    def test_dated_tumble_flows_from_compilation_to_live_roll(self):
        actors = pit.actors(self.cards, 5)
        self.assertEqual(self.cards[0]["card"]["skills"]["Balance"], 14)
        self.assertEqual(r.sheet_tumble(self.cards[1]["card"]), 19)
        state = r.start(self.cards, actors, 54, True)
        state["order"] = [1, 0]
        _, log = r.step(state, dict(move=[10, 5, 0], tumble=True))
        check = next(e for e in log["events"] if "tumble" in e)
        self.assertEqual((check["bonus_source"], check["bonus"]), ("sheet", 19))
        self.assertIsNone(r.sheet_tumble(dict(system="gurps4", skills={"Tumble": 14})))
        self.assertIsNone(r.sheet_tumble(dict(system="35", native_skills={"Acrobatics": 13})))
        for override in (None, 0):
            if override is not None:
                actors[0]["tumble"] = override
            state = r.start(self.cards, actors, 54, True)
            state["order"] = [0, 1]
            _, log = r.step(state, dict(move=[20, 0, 0], tumble=True))
            event = next(e for e in log["events"] if "tumble" in e)
            self.assertEqual(event["sheet_bonus"], 14)
            self.assertEqual(event["bonus_source"], "sheet" if override is None else "scene")
            self.assertEqual(event["tumble"], event["face"] + (14 if override is None else override))

    def test_accelerated_tumble_and_destination_surface(self):
        actors = pit.actors(self.cards, 5)
        zone = dict(min=[39, -1, -1], max=[41, 1, 1], tags=["severely_slippery"])
        state = r.start(self.cards, actors, 54, True, zones=[zone])
        state["order"] = [0, 1]
        plan = dict(move=[40, 0, 0], tumble=True, accelerated_tumble=True)
        _, log = r.step(state, plan)
        check = next(e for e in log["events"] if "tumble" in e)
        self.assertEqual((check["dc"], check["speed_penalty"]), (20, 10))
        self.assertEqual(check["tumble"], check["face"] + 14 - 10)
        with self.assertRaisesRegex(ValueError, "exceeds speed"):
            r.step(state, dict(plan, accelerated_tumble=False))
        with self.assertRaisesRegex(ValueError, "exceeds speed"):
            r.step(state, dict(plan, move=[71, 0, 0]))
        zone.update(min=[15, -1, -1], max=[16, 1, 1], tags=["deep_bog"])
        state = r.start(self.cards, actors, 54, True, zones=[zone])
        state["order"] = [0, 1]
        with self.assertRaisesRegex(ValueError, "deep bog"):
            r.step(state, plan)

    def test_tumble_surface_reads_only_current_destination_modifiers(self):
        box = dict(min=[4, -1, -1], max=[6, 1, 1])
        zones = [
            dict(box, tags=["lightly_slippery", "lightly_obstructed", "sloped"]),
            dict(box, tags=["severely_slippery", "sloped"]),
        ]
        self.assertEqual(r.tumble_surface(zones, [0, 0, 0], [5, 0, 0]),
                         {"severely_slippery": 5, "lightly_obstructed": 2, "sloped": 2})
        self.assertEqual(r.tumble_surface(zones, [0, 0, 0], [10, 0, 0]), {})

    def test_long_segment_checks_interior_reach_at_exit(self):
        actors = pit.actors(self.cards, 15)
        actors[1]["position"] = [15, 3, 0]
        actors[0]["tumble"] = 100
        state = r.start(self.cards, actors, 54, True)
        state["order"] = [0, 1]
        end = [30, 0, 0]
        after, log = r.step(state, dict(move=end, tumble=True))
        checks = [e for e in log["events"] if "tumble" in e]
        self.assertEqual(len(checks), 1)
        self.assertAlmostEqual(checks[0]["origin"][0], 19)
        self.assertEqual(after["actors"][0]["position"], end)
        for withdraw in (False, True):
            _, log = r.step(state, dict(move=end, withdraw=withdraw))
            attacks = [e for e in log["events"] if "opportunity_attack" in e]
            self.assertEqual(len(attacks), 1)
            self.assertAlmostEqual(attacks[0]["origin"][0], 19)
        self.assertIsNone(terrain.crossed_reach_exit([0, 0, 0], end, [15, 5, 0], 5))
        self.assertIsNone(terrain.crossed_reach_exit([0, 0, 0], end, [30, 0, 0], 5))

    def test_interrupted_crossing_keeps_actual_position(self):
        actors = pit.actors(self.cards, 15)
        actors[0]["position"] = [15, 3, 0]
        actors[1]["position"] = [0, 0, 0]
        state = r.start(self.cards, actors, 1, True)
        state["order"] = [1, 0]
        state["units"][1]["native"]["hp"] = 1
        after, log = r.step(state, dict(move=[25, 0, 0]))
        self.assertLessEqual(after["units"][1]["native"]["hp"], 0)
        self.assertEqual(after["actors"][1]["position"], [19, 0, 0])
        self.assertEqual(sum("opportunity_attack" in e for e in log["events"]), 1)

    def test_crossed_threats_follow_geometry_before_tie_priority(self):
        actors = pit.actors(self.cards, 15)
        actors[0]["tumble"] = 100
        actors[1]["position"] = [22, 3, 0]
        actors.append(dict(actors[1], id="Near", position=[8, 3, 0]))
        state = r.start([*self.cards, self.cards[1]], actors, 54, True)
        state["order"] = [0, 1, 2]
        zone = dict(min=[11, -1, -1], max=[13, 1, 1], tags=["sloped"])
        state["zones"] = [zone]
        _, log = r.step(state, dict(move=[30, 0, 0], tumble=True, tumble_order=["Rilvyr"]))
        checks = [e for e in log["events"] if "tumble" in e]
        self.assertEqual([(e["opponent"], e["dc"]) for e in checks],
                         [("Near", 17), ("Rilvyr", 17)])

    def test_occupied_passage_stops_before_entry_or_continues(self):
        actors = pit.actors(self.cards, 15)
        actors[1].update(position=[15, 0, 0], occupied_half=[2.5, 2.5, 2.5])
        for bonus, success in ((100, True), (-100, False)):
            actors[0]["tumble"] = bonus
            state = r.start(self.cards, actors, 54, True)
            state["order"] = [0, 1]
            after, log = r.step(state, dict(path=[[10, 0, 0], [30, 0, 0]], tumble=True))
            checks = [e for e in log["events"] if "tumble" in e]
            self.assertEqual([(e["dc"], e["success"]) for e in checks], [(25, success)])
            self.assertEqual(after["actors"][0]["position"], [30 if success else 12.5, 0, 0])
            self.assertEqual(sum("opportunity_attack" in e for e in log["events"]), int(not success))
        with self.assertRaisesRegex(ValueError, "end inside"):
            r.step(state, dict(move=[15, 0, 0], tumble=True))
        with self.assertRaisesRegex(ValueError, "requires Tumble"):
            r.step(state, dict(move=[30, 0, 0]))
        _, log = r.step(state, dict(path=[[0, 2.5, 0], [30, 2.5, 0]], tumble=True))
        self.assertFalse(any(e.get("base_dc") == 25 for e in log["events"]))

    def test_occupied_check_counts_prior_opponent_even_without_available_response(self):
        actors = pit.actors(self.cards, 10)
        actors[0]["tumble"] = 100
        actors[1]["position"] = [7, 3, 0]
        actors.append(dict(actors[1], id="Blocker", position=[20, 0, 0],
                           occupied_half=[2.5, 2.5, 2.5]))
        state = r.start([*self.cards, self.cards[1]], actors, 54, True)
        state["order"] = [0, 1, 2]
        state["units"][2]["opportunity_left"] = 0
        _, log = r.step(state, dict(move=[30, 0, 0], tumble=True))
        self.assertEqual([(e["opponent"], e["dc"]) for e in log["events"] if "tumble" in e],
                         [("Rilvyr", 15), ("Blocker", 27)])

    def test_unthreatened_tumble_has_no_check(self):
        actors = pit.actors(self.cards, 40)
        actors[0]["tumble"] = 0
        state = r.start(self.cards, actors, 54, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(move=[0, 10, 0], tumble=True))
        self.assertFalse(any("tumble" in e for e in log["events"]))
        with self.assertRaisesRegex(ValueError, "tumbling route"):
            r.step(state, dict(tumble_order=["Rilvyr"]))

    def test_tumble_check_controls_movement_opportunity(self):
        reports = pit.prepare("measured", "default")
        actors = pit.actors(reports, 5)
        actors[0]["tumble"] = 100
        state = r.start(reports, actors, 54, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(move=[20, 0, 0], tumble=True))
        check = next(e for e in log["events"] if "tumble" in e)
        self.assertTrue(check["success"])
        self.assertEqual(check["source"], "PH p.85")
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))

        actors[0]["tumble"] = -100
        state = r.start(reports, actors, 54, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(move=[20, 0, 0], tumble=True))
        self.assertTrue(any("opportunity_attack" in e for e in log["events"]))

        actors[0]["tumble"] = 100
        state = r.start(reports, actors, 54, True)
        state["order"] = [0, 1]
        with self.assertRaisesRegex(ValueError, "movement exceeds speed"):
            r.step(state, dict(move=[40, 0, 0], tumble=True))

    def test_unarmed_and_grapple_feat_exemptions_are_live(self):
        reports = pit.prepare("measured", "default")
        state = r.start(reports, pit.actors(reports, 5), 55, True)
        state["order"] = [0, 1]
        state["units"][0]["form"] = "monk"
        _, log = r.step(state, dict(form="monk", main="monk single", swift="pass"))
        exempt = next(e for e in log["events"] if "opportunity_exemption" in e)
        self.assertEqual(exempt["opportunity_exemption"], "Improved Unarmed Strike")
        self.assertEqual(exempt["action"], "attack (unarmed)")
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))

        unqualified = copy.deepcopy(reports)
        unqualified[0]["feat_checks"] = [
            row
            for row in unqualified[0]["feat_checks"]
            if row["name"] != "Improved Unarmed Strike"
        ]
        state = r.start(unqualified, pit.actors(unqualified, 5), 55, True)
        state["order"] = [0, 1]
        state["units"][0]["form"] = "monk"
        _, log = r.step(state, dict(form="monk", main="monk single", swift="pass"))
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(event["provoked_by_action"], "attack (unarmed)")

        state = r.start(reports, pit.actors(reports, 5), 56, True)
        state["order"] = [0, 1]
        state["units"][0]["form"] = "talons"
        _, log = r.step(state, dict(main="Grasp", swift="pass"))
        exempt = next(e for e in log["events"] if "opportunity_exemption" in e)
        self.assertEqual(exempt["opportunity_exemption"], "Improved Grapple")
        self.assertEqual(
            exempt["action"], "grapple foe (grab, grapple, damage, or pin)"
        )

        unqualified = copy.deepcopy(reports)
        unqualified[0]["feat_checks"] = [
            row for row in unqualified[0]["feat_checks"] if row["name"] != "Improved Grapple"
        ]
        state = r.start(unqualified, pit.actors(unqualified, 5), 56, True)
        state["order"] = [0, 1]
        state["units"][0]["form"] = "talons"
        _, log = r.step(state, dict(main="Grasp", swift="pass"))
        event = next(e for e in log["events"] if "opportunity_attack" in e)
        self.assertEqual(
            event["provoked_by_action"], "grapple foe (grab, grapple, damage, or pin)"
        )

    def test_precise_shot_removes_only_a_declared_firing_into_melee_penalty(self):
        def attack(reports, gap):
            state = r.start(reports, pit.actors(reports, gap), 57, True)
            state["order"] = [0, 1]
            _, log = r.step(state, dict(main="Eldritch Blast", swift="pass"))
            return next(e for e in log["events"] if e.get("attacker") == "Arik")

        reports = pit.prepare("measured", "default")
        # Owner ruling 2026-12-07 binds Precise Shot to the blast by default.
        self.assertIs(reports[0]["rules"]["Eldritch Blast"]["effects"][0]["shoot_into_melee"], True)
        qualified = attack(reports, 5)
        self.assertEqual(qualified["firing_into_melee"]["penalty"], 0)
        self.assertTrue(qualified["firing_into_melee"]["precise_shot"])

        unqualified = copy.deepcopy(reports)
        unqualified[0]["feat_checks"] = [
            row for row in unqualified[0]["feat_checks"] if row["name"] != "Precise Shot"
        ]
        penalized = attack(unqualified, 5)
        self.assertEqual(penalized["firing_into_melee"]["penalty"], -4)
        self.assertEqual(qualified["to_hit_mod"] - penalized["to_hit_mod"], 4)

        clear = attack(unqualified, 10)
        self.assertNotIn("firing_into_melee", clear)
        self.assertEqual(clear["to_hit_mod"], qualified["to_hit_mod"])

    def test_lightning_arsenal_does_not_take_precise_shot(self):
        # Owner ruling 2026-12-07: "Lightning Arsenal no".
        reports = pit.prepare("measured", "default")
        state = r.start(reports, pit.actors(reports, 5), 57, True)
        state["order"] = [0, 1]
        _, log = r.step(state, dict(main="Lightning Arsenal at 30 ft", swift="pass"))
        shot = next(e for e in log["events"] if e.get("attacker") == "Arik")
        self.assertEqual(shot["firing_into_melee"], {"penalty": -4, "precise_shot": None})
        bad = dict(reports[0]["rules"]["Eldritch Blast"]["effects"][0], precise_shot=True)
        with self.assertRaisesRegex(ValueError, "withholds Precise Shot"):
            pit.a.validate_effect(bad, {})

    def test_designation_and_stun_are_distinct_from_native_dodge(self):
        def ac(designated, stunned):
            t = self.turn()
            t.c[1]["policy"] = []
            if not designated:
                t.u[1].pop("dodge_target")
            if stunned:
                for group, stat, value in [("stun.skip", "skip", 1), ("stun.ac", "ac", -2)]:
                    t.u[1]["mods"].append(
                        dict(group=group, stat=stat, value=value, until="end", expiry=1)
                    )
            with pit.a.f.using_dice(t.die):
                t.fire(0, "main", "narrow single")
            self.assertEqual(t.c[1]["dodge"], 12)
            return next(e["target_ac"] for e in t.events if e.get("attacker") == "Arik")

        self.assertEqual(ac(True, False), 36)
        self.assertEqual(ac(False, False), 35)
        self.assertEqual(ac(True, True), 25)
        self.assertEqual(ac(False, True), 25)

    def test_designate_another_opponent(self):
        cards = [*self.cards, self.cards[0]]
        people = pit.actors(self.cards, 5)
        people.append(dict(people[0], id="other", position=[5, 5, 0]))
        s = r.start(cards, people, 1, True)
        s["order"] = [1, 0, 2]
        with self.assertRaises(ValueError):
            r.step(s, dict(dodge_target="Rilvyr"))
        s, _ = r.step(s, dict(dodge_target="other", main="pass", swift="pass"))
        self.assertEqual(s["units"][1]["dodge_target"], 2)

    def test_warblade_conditions(self):
        t = self.turn()
        for flat, expected in [(False, 21), (True, 18)]:
            t.u[1]["flat_footed"] = flat
            with patch.object(pit.a.f, "roll_d20", return_value=12):
                t.save(1, "ref", 10)
            self.assertEqual(t.events[-1]["bonus"], expected)
        t.u[0]["flat_footed"] = True
        self.assertEqual(t.cunning(1, 0, {}), 3)
        self.assertEqual(t.cunning(1, 0, {"ranged": True}), 0)
        self.assertEqual(t.cunning(1, 0, {"check_bonus": 31}), 0)
        t.u[0]["flat_footed"] = False
        self.assertEqual(t.cunning(1, 0, {}), 0)
        t.flanking_pair = (1, 0)
        self.assertEqual(t.cunning(1, 0, {}), 3)

    def test_stun_can_end_encounter_before_next_turn(self):
        state, logs = pit.fight(
            self.cards,
            "measured",
            "default",
            5,
            5041,
            adaptive=True,
            trace=True,
            revision=2,
            stun_duration="next_target_end", kernel=False
        )
        self.assertEqual(state["winner"], "Arik")
        self.assertEqual(logs[-1]["round"], 14)
        self.assertTrue(any(e.get("target_ac") == 25 for e in logs[-1]["events"]))

    def test_flanking_damage_in_live_action(self):
        s = r.start(self.cards, pit.actors(self.cards, 5), 0, True)
        s["order"] = [1, 0]

        def attack(**extra):
            _, log = r.step(s, dict(main="Single", swift="pass", **extra))
            return next(e for e in log["events"] if e.get("attacker") == "Rilvyr")

        ordinary = attack()
        flank = attack(flanking="Arik")
        self.assertEqual(flank["battle_cunning"], 3)
        self.assertEqual(flank["raw_damage_before_dr"], ordinary["raw_damage_before_dr"] + 3)
        with self.assertRaises(ValueError):
            attack(flanking="Rilvyr")

    def test_selected_feat_chain(self):
        c = copy.deepcopy(self.cards[1]["card"])
        checks = q.selected_feats(c)
        self.assertEqual(len(checks), 6)
        self.assertTrue(all(x["status"] == "pass" for x in checks))
        c["classes"]["fighter"] = 7
        states = {r["name"]: r["status"] for r in q.selected_feats(c)}
        self.assertEqual(states["Greater Weapon Focus (primary)"], "fail")
        self.assertEqual(states["Greater Weapon Specialization (primary)"], "fail")
        c["classes"]["fighter"] = 12
        c["proficiencies"]["other"] = "fixture"
        c["feat_selections"][0]["choice"] = "other"
        states = {r["name"]: r["status"] for r in q.selected_feats(c)}
        self.assertEqual(states["Weapon Focus (other)"], "pass")
        self.assertEqual(states["Weapon Specialization (primary)"], "fail")
        self.assertEqual(states["Greater Weapon Specialization (primary)"], "fail")

    def test_qualified_grants_are_separate(self):
        c = copy.deepcopy(self.cards[0]["card"])
        c["attributes"]["str"] = 12
        c["proficiencies"].clear()
        states = {r["name"]: r["status"] for r in q.selected_feats(c)}
        self.assertEqual(states["Weapon Focus (bastard sword)"], "fail")
        self.assertEqual(states["Weapon Focus (Tempest)"], "review")
        self.assertEqual(states["Improved Critical (Tempest)"], "review")
        c["feat_selections"].append(copy.deepcopy(c["feat_selections"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            q.selected_feats(c)

    def test_fighter_history_uses_only_earlier_grants(self):
        c = copy.deepcopy(self.cards[1]["card"])
        self.assertEqual([x["level"] for x in q.fighter_history(c)], [1, 2, 4, 6, 8, 10, 12])
        history = c["fighter_first_selections"]
        history[1]["name"], history[3]["name"] = history[3]["name"], history[1]["name"]
        with self.assertRaisesRegex(ValueError, "Fighter 2"):
            q.fighter_history(c)
        history[1]["name"], history[3]["name"] = history[3]["name"], history[1]["name"]
        history[2]["level"] = 2
        with self.assertRaisesRegex(ValueError, "slot"):
            q.fighter_history(c)
