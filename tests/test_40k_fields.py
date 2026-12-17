"""Translated force fields use one independent percentile roll on a hit."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import combat_log as log_trace  # noqa: E402
import encounter_handoff as handoff  # noqa: E402
import fight  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster  # noqa: E402
from native_gate import kernel  # noqa: E402


OW_REFRACTOR = "refractor-field-from-only-war-core-rulebook-wh40krp-forcefield"
BC_REFRACTOR = "refractor-field-from-black-crusade-core-rulebook-wh40krp-forcefield"
OW_POWER_PERSONAL = "power-field-personal-from-only-war-core-rulebook-wh40krp-forcefield"
BC_POWER_PERSONAL = "power-field-personal-from-black-crusade-core-rulebook-wh40krp-forcefield"
OW_POWER_VEHICLE = "power-field-vehicle-emplacement-from-only-war-core-rulebook-wh40krp-forcefield"
BC_POWER_VEHICLE = "power-field-vehicle-emplacement-from-black-crusade-core-rulebook-wh40krp-forcefield"
OW_CONVERSION = "conversion-field-from-only-war-core-rulebook-wh40krp-forcefield"
BC_CONVERSION = "conversion-field-from-black-crusade-core-rulebook-wh40krp-forcefield"
OW_DISPLACER = "displacer-field-from-only-war-core-rulebook-wh40krp-forcefield"
BC_DISPLACER = "displacer-field-from-black-crusade-core-rulebook-wh40krp-forcefield"


class ForceField(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_source_fields_stop_strikes_and_overload_at_the_recorded_boundaries(self):
        cases = (
            ("iron-halo", 25, 1, None),
            (OW_REFRACTOR, 15, 5, -1),
            (BC_REFRACTOR, 15, 5, None),
            ("astartes-combat-shield", 12, 5, None),
            ("astartes-storm-shield", 27, 5, None),
            (BC_CONVERSION, 25, 5, None),
            (OW_CONVERSION, 25, 5, None),
            (BC_DISPLACER, 27, 5, None),
            (OW_DISPLACER, 27, 5, None),
        )
        for name, protection, overload, hide_mod in cases:
            for face, exhausted in ((protection, False), (overload, True)):
                with self.subTest(name=name, face=face):
                    state, _ = fight.build(["hobgoblin"], [f"troll+tr-{name}"], 0)
                    state.update(order=[0, 1], tape=[[20, 17], [100, face]], cursor=0)
                    # True sight suppresses concealment. It does not bypass a field.
                    state["actors"][0]["true_sight"] = 60
                    plan = {"main": "Longsword"}
                    reference, log = roster.step(copy.deepcopy(state), plan)
                    with bridge.native(self.exe, "replay"):
                        native, native_log = bridge.turn(copy.deepcopy(state), plan)
                    self.assertEqual(json.dumps(native_log, sort_keys=True), json.dumps(log, sort_keys=True))
                    self.assertEqual(native, reference)
                    field = next(event for event in log["events"] if "force_field" in event)
                    self.assertEqual((field["protection"], field["overload"], field["roll"]),
                                     (protection, overload, face))
                    self.assertTrue(field["stopped"])
                    self.assertEqual(field["overloaded"], exhausted)
                    self.assertEqual(reference["cursor"], 2)
                    self.assertEqual(reference["units"][1]["native"]["hp"],
                                     state["units"][1]["native"]["hp"])
                    if exhausted:
                        self.assertFalse([m for m in reference["units"][1]["mods"] if m["group"] == field["force_field"]])
                    elif hide_mod is not None:
                        self.assertTrue(any(m["stat"] == "skill.hide" and m["value"] == hide_mod
                                            for m in reference["units"][1]["mods"]))
                    else:
                        self.assertFalse(any(m["stat"] == "skill.hide" for m in reference["units"][1]["mods"]))

    def test_power_fields_ignore_melee_and_close_ranged_but_block_distant_ranged(self):
        shot = dict(time="main", effects=[dict(op="profile", accuracy=20, dice="1d8", bonus=2,
                                               ranged=True, max_range=100)])
        for name in (BC_POWER_PERSONAL, OW_POWER_PERSONAL, BC_POWER_VEHICLE, OW_POWER_VEHICLE):
            with self.subTest(name=name):
                # Melee strike at 5 ft: power field does not roll at all.
                melee, _ = fight.build(["hobgoblin"], [f"troll+tr-{name}"], 0)
                melee.update(order=[0, 1], tape=[[20, 17], [6, 6], [6, 6], [6, 6], [8, 4]], cursor=0)
                ref_m, log_m = roster.step(copy.deepcopy(melee), {"main": "Longsword"})
                with bridge.native(self.exe, "replay"):
                    nat_m, nat_log_m = bridge.turn(copy.deepcopy(melee), {"main": "Longsword"})
                self.assertEqual((nat_m, nat_log_m), (ref_m, log_m))
                self.assertFalse(any("force_field" in e for e in log_m["events"]))
                self.assertTrue(any(m["stat"] == "skill.hide" and m["value"] == -2
                                    for m in ref_m["units"][1]["mods"]))

                # Ranged strike within 1 metre (3 ft): power field does not roll.
                close, _ = fight.build(["hobgoblin"], [f"troll+tr-{name}"], 0)
                close["actors"][1]["position"] = [3, 0, 0]
                fight._add_rule(close["sheets"][0], "Shot", shot, {})
                close.update(order=[0, 1], tape=[[20, 17], [6, 6], [6, 6], [6, 6], [8, 4]], cursor=0)
                ref_c, log_c = roster.step(copy.deepcopy(close), {"main": "Shot"})
                with bridge.native(self.exe, "replay"):
                    nat_c, nat_log_c = bridge.turn(copy.deepcopy(close), {"main": "Shot"})
                self.assertEqual((nat_c, nat_log_c), (ref_c, log_c))
                self.assertFalse(any("force_field" in e for e in log_c["events"]))

                # Ranged strike beyond 1 metre (20 ft): field stops at 40 and overloads at 5.
                for face, overloaded in ((40, False), (5, True)):
                    distant, _ = fight.build(["hobgoblin"], [f"troll+tr-{name}"], 0)
                    distant["actors"][1]["position"] = [20, 0, 0]
                    fight._add_rule(distant["sheets"][0], "Shot", shot, {})
                    distant.update(order=[0, 1], tape=[[20, 17], [100, face]], cursor=0)
                    ref_d, log_d = roster.step(copy.deepcopy(distant), {"main": "Shot"})
                    with bridge.native(self.exe, "replay"):
                        nat_d, nat_log_d = bridge.turn(copy.deepcopy(distant), {"main": "Shot"})
                    self.assertEqual((nat_d, nat_log_d), (ref_d, log_d))
                    field = next(e for e in log_d["events"] if "force_field" in e)
                    self.assertEqual((field["protection"], field["overload"], field["stopped"], field["overloaded"]),
                                     (40, 5, True, overloaded))
                    if overloaded:
                        self.assertFalse(any(m["group"] == field["force_field"]
                                             for m in ref_d["units"][1]["mods"]))

    def test_source_blast_rolls_a_field_only_for_the_protected_creature(self):
        # Deathwatch core Blast rolls damage individually. Only War core Blast
        # rolls a single damage total for everyone hit. Each protected person
        # still rolls their own field before making any save.
        tapes = {
            "individual": [[100, 5], [20, 1], [8, 4], [8, 3], [20, 1], [8, 2], [8, 3]],
            "shared": [[100, 5], [8, 4], [8, 3], [20, 1], [20, 1]],
        }
        for mode, tape in tapes.items():
            with self.subTest(mode=mode):
                state, _ = fight.build(["hobgoblin", "hobgoblin"],
                                       [f"troll+tr-{OW_REFRACTOR}", "troll"], 0)
                state.update(order=[0, 1, 2, 3], tape=tape, cursor=0)
                for index, at in enumerate((0, 28, 25, 29)):
                    state["actors"][index]["position"] = [at, 0, 0]
                state["units"][1]["native"].update(hp=20, max_hp=20)
                effect = dict(op="energy", target="other", center="other", radius=10,
                              kind="physical", value="2d8", save="ref", dc=15, half=True,
                              weapon_blast=mode)
                fight._add_rule(state["sheets"][0], "Blast test", dict(time="main", effects=[effect]), {})
                plan = {"main": "Blast test", "target": state["actors"][2]["id"]}
                reference, log = roster.step(copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    native, native_log = bridge.turn(copy.deepcopy(state), plan)
                self.assertEqual(native, reference)
                self.assertEqual(json.dumps(native_log, sort_keys=True), json.dumps(log, sort_keys=True))
                self.assertEqual(reference["cursor"], len(tape))
                field = next(event for event in log["events"] if "force_field" in event)
                self.assertEqual(field["target"], 2)
                self.assertTrue(field["stopped"])
                self.assertTrue(field["overloaded"])
                self.assertEqual([e["actor"] for e in log["events"] if e.get("save") == "ref"], [1, 3])
                self.assertEqual(reference["units"][2]["native"]["hp"], state["units"][2]["native"]["hp"])
                self.assertEqual(state["units"][1]["native"]["hp"] - reference["units"][1]["native"]["hp"], 7)
                self.assertEqual(state["units"][3]["native"]["hp"] - reference["units"][3]["native"]["hp"],
                                 7 if mode == "shared" else 5)

    def test_unmarked_radius_spells_do_not_roll_a_field(self):
        state, _ = fight.build(["hobgoblin"], ["troll+tr-iron-halo"], 0)
        state.update(order=[0, 1], tape=[[20, 1], [8, 4]], cursor=0)
        spell = dict(op="energy", target="other", center="other", radius=10,
                     kind="fire", value="1d8", save="ref", dc=15, half=True)
        fight._add_rule(state["sheets"][0], "Spell test", dict(time="main", effects=[spell]), {})
        plan = {"main": "Spell test"}
        reference, log = roster.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            native, native_log = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(native, reference)
        self.assertEqual(json.dumps(native_log, sort_keys=True), json.dumps(log, sort_keys=True))
        self.assertFalse([e for e in log["events"] if "force_field" in e])
        self.assertEqual(state["units"][1]["native"]["hp"] - reference["units"][1]["native"]["hp"], 4)

    def test_overload_carries_through_a_committed_handoff(self):
        for name, group, overload, protection in (
            ("iron-halo", "tr.iron_halo", 1, 25),
            (OW_REFRACTOR, "tr.refractor_field", 5, 15),
        ):
            with self.subTest(name=name):
                state, _ = fight.build(["hobgoblin"], [f"troll+tr-{name}"], 0)
                state.update(order=[0, 1], tape=[[20, 17], [100, overload]], cursor=0)
                plan = {"main": "Longsword"}
                with bridge.native(self.exe, "replay"):
                    trace, final, initial = log_trace.record(
                        state, lambda _state, _history: [plan], limit=1,
                        step=bridge.turn, retained=True)
                    _, replayed = handoff.committed(trace, initial, bridge.turn)
                self.assertEqual(log_trace.digest(final), log_trace.digest(replayed))
                record = handoff.export(trace, initial, replayed,
                                        authority="simulation", encounter="field overload")
                actor = record["actors"][1]
                self.assertEqual(actor["resources"]["pools"][group]["current"], 0)
                self.assertEqual(actor["spent"]["external"], {group: 1})
                self.assertEqual(actor["resources"]["pools"][group]["reset"], "manual")

                opening, _ = fight.build(["hobgoblin"], [f"troll+tr-{name}"], 1)
                loaded = handoff.load(record, opening, authority="simulation")
                self.assertFalse(any(m["group"] == group for m in loaded["units"][1]["mods"]))
                loaded.update(order=[0, 1], tape=[[20, 17], [6, 6], [6, 6], [6, 6], [8, 2]], cursor=0)
                with bridge.native(self.exe, "replay"):
                    _, attack = bridge.turn(loaded, plan)
                self.assertFalse(any("force_field" in e for e in attack["events"]))
                self.assertTrue(any(e.get("damage_dealt", 0) > 0 for e in attack["events"]))

                with self.assertRaisesRegex(ValueError, "needs the source"):
                    handoff.intervene(record, by="Fixture GM", kind="restore",
                                      actor=actor["id"], pool=group, note="Recovered in fixture.")
                handoff.intervene(record, by="Fixture GM", kind="restore", actor=actor["id"],
                                  pool=group, source="Fixture repair receipt 1",
                                  note="Passed the sourced repair check before re-equipping.")
                reports = copy.deepcopy(opening["sheets"])
                reports[1]["card"]["pools"][group]["current"] = 0
                request = dict(version=1, scope="simulation", start=dict(
                    reports=reports, actors=opening["actors"], seed=1, scoped=True))
                response = subprocess.run([str(self.exe)], input=json.dumps(request) + "\n",
                                          text=True, encoding="utf8", capture_output=True, check=True)
                depleted = json.loads(response.stdout)["state"]
                self.assertEqual(depleted["units"][1]["left"][group], 0)
                self.assertFalse(any(m["group"] == group for m in depleted["units"][1]["mods"]))
                repaired = handoff.load(record, depleted, authority="simulation")
                self.assertEqual(repaired["units"][1]["left"][group], 1)
                self.assertEqual(actor["resources"]["pools"][group]["current"], 0)
                self.assertEqual(repaired["units"][1]["native"]["hp"], actor["injury"]["hp"])
                repaired.update(order=[0, 1], tape=[[20, 17], [100, protection]], cursor=0)
                with bridge.native(self.exe, "replay"):
                    _, defended = bridge.turn(repaired, plan)
                self.assertTrue(any(e.get("force_field") == group and e["stopped"]
                                    for e in defended["events"]))

    def test_normal_fight_and_single_equipped_field(self):
        trace, _, _, engine = fight.run(["hobgoblin"], [f"troll+tr-{OW_REFRACTOR}"], 0)
        self.assertEqual(engine, "Rust kernel")
        self.assertIn("force field rolls", fight.prose(trace))
        with self.assertRaisesRegex(SystemExit, "Equip one field per fight"):
            fight.sheet(f"troll+tr-iron-halo+tr-{OW_REFRACTOR}", {})


if __name__ == "__main__":
    unittest.main()
