import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "characters"))
import pit
import racial_traits


class Pit(unittest.TestCase):
    def test_daily_grants_reject_metadata_drift_and_isolate_cached_authority(self):
        import json
        from unittest.mock import patch

        rows = racial_traits.records()
        rows["drow"]["abilities"].append("Levitate")
        with self.assertRaises(ValueError):
            racial_traits.daily_pool("drow", "Levitate")
        clear = racial_traits._verified_records.cache_clear
        self.addCleanup(clear)
        for field, value in (
            ("source", "https://example.invalid/elf"),
            ("abilities", rows["drow"]["abilities"]),
            ("abilities", ["Darkness"]),
        ):
            changed = racial_traits.records()
            changed["drow"][field] = value
            clear()
            with self.subTest(field=field, value=value):
                with patch.object(Path, "read_text", return_value=json.dumps(changed)):
                    with self.assertRaises(ValueError):
                        racial_traits.daily_pool("drow", "Darkness")

    def test_rilvyr_racial_spell_like_cadence_is_source_bound(self):
        _, rilvyr = pit.prepare("measured", "default")
        for label in ("Drow darkness", "Dancing Lights", "Faerie Fire"):
            self.assertEqual(
                rilvyr["card"]["pools"][label],
                {
                    "max": 1,
                    "reset": "day",
                    "reset_source": {
                        "name": "Drow spell-like abilities once per day",
                        "sha256": "3afc652ddbfc6178c213054788b22771d44e1cbc938d32e0504301898dd7cd41",
                    },
                },
            )
        with self.assertRaisesRegex(ValueError, "unsupported racial ability"):
            racial_traits.daily_pool("drow", "Levitate")

    def test_pit_resolves_death_throes_by_ratified_default(self):
        import json
        import tempfile

        reports = pit.prepare("measured", "default")
        ruled = dict(save="ref", dc=26, targets="burst", success="half", odd_to="fire")
        self.assertEqual(pit.ratified_death_throes(reports[0]), ruled)
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            args = ("measured", "default", 5, 1, 0, None, out)
            default = pit.batch(*args, kernel=False)
            self.assertEqual(default["bouts_with_omission"], {})
            self.assertEqual(default["death_throes"], ruled)
            self.assertEqual(default["used"]["Death Throes"], 1)
            saved = json.loads((out / "measured-default-5.json").read_text())
            self.assertEqual(saved["actors"][0]["lethal_bindings"]["Death Throes"], ruled)
            logs = next(iter(saved["examples"].values()))["logs"]
            bursts = [e for t in logs for e in t["events"] if e.get("lethal_trigger")]
            self.assertEqual(len(bursts), 1)
            self.assertEqual(bursts[0]["stabilized"], 1)
            self.assertEqual(bursts[0]["affected"], ["Rilvyr"])
            # The comparison run before the ruling.
            omitted = pit.batch(*args, omit_death_throes=True, kernel=False)
            self.assertEqual(omitted["bouts_with_omission"], {"Death Throes": 1})
            self.assertEqual(
                omitted["outcomes_accounting_for_omissions"], {"pending_lethal_resolution": 1}
            )
            binding = dict(save="fort", dc=100, targets=["Rilvyr"], success="half", odd_to="fire")
            bound = pit.batch(*args, death_throes=binding, kernel=False)
            self.assertEqual(bound["bouts_with_omission"], {})
            self.assertEqual(bound["death_throes"], binding)
            with self.assertRaises(ValueError):
                pit.batch(*args, death_throes={"dc": 100}, kernel=False)

    def test_dated_pit_weapon_disarm_distinct_from_familiarity(self):
        baseline = pit.prepare("measured", "default")
        self.assertNotIn("Weapon Disarm", baseline[1]["rules"])
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        actors = pit.actors(cards, 5)
        self.assertEqual(actors[1]["disarm_profiles"]["widow"], {"attack": 30, "grip": "one_hand"})
        self.assertEqual(cards[1]["card"]["forms"]["widow"]["item"], "Widow's Allowance")
        self.assertEqual(actors[0]["disarm_profiles"]["Narrow both"]["grip"], "two_hand")
        for seed, success in ((0, False), (1, True)):
            _, logs = pit.fight(cards, "measured", "default", 5, seed, kernel=False)
            events = [e for turn in logs for e in turn["events"]]
            contests = [e for e in events if e.get("disarm") == "attempt"]
            self.assertEqual(len(contests), 1)
            self.assertEqual(contests[0]["success"], success)
            self.assertTrue(contests[0]["improved_disarm"])
            self.assertEqual(
                any(e.get("reason") == "disarmed" and e.get("actor") == 0 for e in events), success
            )

    def test_rilvyr_draws_reserve_and_can_make_one_standard_attack(self):
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        state = pit.r.start(cards, pit.actors(cards, 5), 46, scoped=True)
        state["order"] = [1, 0]
        turn = pit.r.Turn(state)
        turn.u[1]["statuses"].append("disarmed")
        turn.lost(1, "disarmed")
        self.assertEqual(turn.u[1]["form"], "empty")
        self.assertEqual(turn.form(1)["defense"], 0)
        with self.assertRaisesRegex(ValueError, "movement restriction"):
            pit.r.step(state, dict(form="reserve_sword", main="Reserve", swift="pass"))
        after, log = pit.r.step(state, dict(form="reserve_sword", main="Reserve single", swift="pass"))
        self.assertEqual(after["units"][1]["form"], "reserve_sword")
        self.assertEqual(pit.r.Turn(after).form(1)["defense"], 13)
        self.assertNotIn("disarmed", after["units"][1]["statuses"])
        self.assertIn("widow", after["dropped"]["Rilvyr"])
        transition = next(e for e in log["events"] if "equipment_transition" in e)
        self.assertEqual(transition["actions"][0]["action"], "move")
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
        self.assertEqual(sum(e.get("attacker") == "Rilvyr" for e in log["events"]), 1)

    def test_rilvyr_pit_policy_draws_reserve_from_empty(self):
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        cards[1]["card"]["initial_form"] = "empty"
        _, logs = pit.fight(cards, "measured", "default", 5, 0, kernel=False)
        events = [event for turn in logs for event in turn["events"]]
        self.assertTrue(any(e.get("equipment_transition") == "reserve_sword" for e in events))
        self.assertFalse(any(e.get("ability") == "Weapon Disarm" for e in events))

    def test_rilvyr_unarmed_strike_after_both_weapon_losses(self):
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        strike = {"main": "Unarmed strike (lethal)", "swift": "pass"}
        for seed in (0, 2):
            with self.subTest(seed=seed):
                state = pit.r.start(cards, pit.actors(cards, 5), seed, scoped=True)
                state["order"] = [1, 0]
                with self.assertRaisesRegex(ValueError, "wrong form"):
                    pit.r.step(state, strike)
                turn = pit.r.Turn(state)
                turn.u[1]["statuses"].append("disarmed")
                turn.lost(1, "disarmed")
                state, _ = pit.r.step(state, dict(form="reserve_sword", main="pass", swift="pass"))
                state["order"] = [0, 1]
                turn = pit.r.Turn(state)
                turn.u[1]["statuses"].append("disarmed")
                turn.lost(1, "disarmed")
                self.assertEqual(set(state["dropped"]["Rilvyr"]), {"widow", "reserve_sword"})
                self.assertEqual(turn.form(1)["defense"], 0)
                _, log = pit.r.step(state, strike)
                self.assertTrue(any(e.get("opportunity_exemption") == "Improved Unarmed Strike"
                                    for e in log["events"]))
                attack = next(e for e in log["events"] if e.get("attacker") == "Rilvyr")
                self.assertEqual(attack["to_hit_mod"], 26)  # +25 base, +1 from the fixture's haste.
                self.assertEqual(attack["damage_dealt"], 2 if seed == 0 else 0)
                if seed == 0:
                    after, pickup = pit.r.step(state, dict(retrieve="widow", main="Single", swift="pass"))
                    attack = next(e for e in pickup["events"] if e.get("attacker") == "Arik")
                    self.assertEqual((attack["active_defense"], attack["defense_target"]), ("Dodge", 12))
                    self.assertEqual(after["units"][1]["form"], "widow")
                    self.assertEqual(set(after["dropped"]["Rilvyr"]), {"reserve_sword"})

    def test_empty_hand_policy_can_win_by_restraint_and_can_declare_lethal(self):
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        state = pit.r.start(cards, pit.actors(cards, 5), 1, scoped=True)
        state["order"] = [1, 0]
        state["units"][1]["form"] = "empty"
        state["dropped"] = {"Rilvyr": {"widow": [5, 0, 0], "reserve_sword": [5, 0, 0]}}
        arik = state["units"][0]["native"]
        arik["nonlethal"] = arik["hp"] - 1
        after, log = pit.r.step(state, dict(main="auto", swift="pass"))
        attack = next(e for e in log["events"] if e.get("attacker") == "Rilvyr")
        self.assertEqual(attack["nonlethal_damage"], 3)
        self.assertEqual(after["units"][0]["native"]["hp"], arik["hp"])
        self.assertEqual(after["winner"], "Rilvyr")
        self.assertEqual(pit.r.Turn(after).d[0].nonlethal_condition(), "unconscious")
        self.assertFalse(any("Death Throes" in str(e) for e in log["events"]))
        arik["nonlethal"] = 0
        lethal, _ = pit.r.step(state, dict(main="Unarmed strike (lethal)", swift="pass"))
        self.assertEqual(lethal["units"][0]["native"]["nonlethal"], 0)
        self.assertLess(lethal["units"][0]["native"]["hp"], arik["hp"])

    def test_qualified_unarmed_opportunity_spends_budget_and_can_stop_movement(self):
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        state = pit.r.start(cards, pit.actors(cards, 5), 1, scoped=True)
        state["order"] = [0, 1]
        state["units"][1]["form"] = "empty"
        arik = state["units"][0]["native"]
        arik["nonlethal"] = arik["hp"] - 1
        plan = dict(move=[-10, 0, 0], main="pass", swift="pass")
        after, log = pit.r.step(state, plan)
        strikes = [e["opportunity_attack"] for e in log["events"] if "opportunity_attack" in e]
        self.assertEqual(strikes, ["Unarmed strike (restrained)"])
        self.assertEqual(after["winner"], "Rilvyr")
        self.assertEqual(after["actors"][0]["position"], [0, 0, 0])
        self.assertEqual(after["units"][1]["opportunity_left"], 7)
        state["sheets"][1]["feat_checks"] = [
            row for row in state["sheets"][1]["feat_checks"]
            if row["name"] != "Improved Unarmed Strike"
        ]
        after, log = pit.r.step(state, plan)
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
        self.assertEqual(after["actors"][0]["position"], [-10, 0, 0])

    def test_staggered_pit_actor_has_one_move_or_standard(self):
        cards = pit.prepare("measured", "default", weapon_disarm=True)
        state = pit.r.start(cards, pit.actors(cards, 5), 41, scoped=True)
        state["order"] = [1, 0]
        body = state["units"][1]["native"]
        body["nonlethal"] = body["hp"]
        for plan in (dict(main="Ordinary"), dict(move=[2, 5, 0], main="Single"),
                     dict(move=[15, 0, 0], withdraw=True)):
            with self.subTest(plan=plan), self.assertRaisesRegex(ValueError, "staggered"):
                pit.r.step(state, dict(plan, swift="pass"))
        after, log = pit.r.step(state, dict(main="Single", swift="pass"))
        self.assertTrue(any(e.get("ability") == "Single" for e in log["events"]))
        after, log = pit.r.step(state, dict(move=[2, 5, 0], main="pass", swift="pass"))
        self.assertEqual(after["actors"][1]["position"], [2, 5, 0])
        self.assertFalse(any(e.get("time") == "main" for e in log["events"]))

    def test_preparation(self):
        from itertools import combinations

        for keys in combinations(pit.MANEUVERS, 4):
            for stance in ("D", "P"):
                a, b = pit.prepare("open", stance + "-" + "".join(keys))
                self.assertEqual(
                    {n for n, x in b["rules"].items() if x.get("prepared")},
                    {pit.MANEUVERS[k] for k in keys},
                )
                self.assertEqual(a["coverage"], "scoped")
                self.assertEqual(b["coverage"], "scoped")

    def test_dropped_tempest(self):
        reports = pit.prepare("open", "P-FSMQ")
        s, logs = pit.fight(reports, "open", "P-FSMQ", 5, 1080, kernel=False)
        events = [e for turn in logs for e in turn["events"]]
        self.assertIn("storm talons", [e.get("transition") for e in events])
        self.assertIn("retrieved", [e.get("reason") for e in events])
        self.assertEqual(s["winner"], "Arik")

    def test_item_alias(self):
        reports = pit.prepare("open", "default")
        s = pit.r.start(reports, pit.actors(reports, 5), 0, True)
        t = pit.r.Turn(s)
        t.lost(0, "disarmed")
        self.assertEqual(t.u[0]["form"], "storm talons")
        self.assertTrue(t.form(0)["critical_immune"])
        self.assertNotIn("recovery", t.form(0))
        with self.assertRaises(ValueError):
            t.change(0, "tempest", "own turn")

    def test_scope(self):
        a, b = pit.prepare("bound", "mind")
        self.assertEqual(a["card"]["hp"], 312)
        self.assertEqual(a["card"]["survival_pool"], "essence")
        self.assertTrue(a["rules"]["narrow response"]["effects"][0]["best_pair"])
        self.assertEqual(b["rules"]["Moment of Perfect Mind"]["time"], "pre_save")

    def test_monk_telemetry(self):
        reports = pit.prepare("measured", "default")
        _, logs = pit.fight(reports, "measured", "default", 5, 2, kernel=False)
        counts = pit.monk_audit(logs)
        self.assertEqual(counts["Dodge"], 1)
        self.assertEqual(counts["Parry"], 3)
        self.assertEqual(counts["Flurry attacks"], 7)
        self.assertEqual(counts["Stunning Fist"], 4)
        self.assertEqual(counts["Stun saved"], 1)
        for turn in logs:
            for e in turn["events"]:
                if "active_defense" in e:
                    self.assertTrue(e["defense_note"].startswith(e["active_defense"]))

    def test_patient_defense_is_exclusive(self):
        for native, stat in ((False, "ac"), (True, "dodge")):
            a, _ = pit.prepare("unarmed", "default", native_patient=native)
            self.assertEqual([e["stat"] for e in a["rules"]["Patient Defense"]["effects"]], [stat])
