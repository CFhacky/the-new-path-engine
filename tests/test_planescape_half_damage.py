"""Printed Planescape half-damage defenses through the three typed hit paths."""

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT), str(ROOT / "tests")]
import fight  # noqa: E402
from importers import translated  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
import roster  # noqa: E402


SHIERE = "eladrin-shiere-lesser-tr"
ARGENACH = "rilmani-argenach-tr"
AURUMACH = "rilmani-aurumach-tr"
CASES = ((SHIERE, "cold", 48, [4, 9, 9, 0]),
         (ARGENACH, "acid", 40, [9, 4, 9, 0]),
         (AURUMACH, "acid", 54, [9, 4, 9, 0]))


def energy(kind, value, **details):
    return {"op": "energy", "kind": kind, "target": "other", "value": value, **details}


class HalfDamageSource(unittest.TestCase):
    def test_family_table_marks_only_the_confirmed_damage_kind(self):
        for selector, damage_type, _hp, _values in CASES:
            with self.subTest(selector=selector):
                key = translated.creature_names()[selector]
                self.assertTrue(translated.source_matches(key))
                report, _actor, _notes = translated.fight_sheet(selector)
                self.assertEqual(report["card"]["half_damage"], [damage_type])
                self.assertEqual(report["card"]["resistance"], {"electricity": "immune"})


@unittest.skipUnless(NATIVE, "native toolchain unavailable")
class HalfDamageFight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def resolve(self, state, effects, tape):
        state.update(order=[0, 1], tape=tape, cursor=0)
        fight._add_rule(state["sheets"][0], "Test typed attack", {"time": "main", "effects": effects}, {})
        plan = {"main": "Test typed attack", "target": state["actors"][1]["id"]}
        expected = roster.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = bridge.turn(state, plan)
        self.assertEqual(actual, expected)
        final, log = actual
        self.assertEqual(final["cursor"], len(tape))
        return final["units"][1]["native"]["hp"], log["events"]

    def test_acid_and_cold_reductions_preserve_other_types_and_immunity(self):
        effects = [energy(kind, 9) for kind in ("cold", "acid", "fire", "electricity")]
        for defender, _damage_type, initial_hp, amounts in CASES:
            with self.subTest(defender=defender):
                state, _ = fight.build(["hobgoblin"], [defender], 0, gap=30)
                hp, events = self.resolve(state, effects, [])
                self.assertEqual([e["value"] for e in events if e.get("effect") == "energy"], amounts)
                self.assertEqual(hp, initial_hp - sum(amounts))

    def test_reflex_save_then_highest_flat_resistance_then_floor_halving(self):
        state, _ = fight.build(["hobgoblin"], [SHIERE], 0, gap=30)
        state["sheets"][1]["card"]["resistance"]["cold"] = 2
        state["units"][1]["mods"].append({"stat": "resist.cold", "value": 3,
                                          "group": "test ward", "until": "encounter", "expiry": 0})
        effects = [energy("cold", "3d6", save="ref", dc=17, half=True),
                   energy("cold", 1), energy("cold", 0)]
        hp, events = self.resolve(state, effects, [[20, 17], [6, 5], [6, 5], [6, 5]])
        self.assertTrue(any(e.get("save") == "ref" and e.get("roll") == 17 for e in events))
        self.assertEqual([e["value"] for e in events if e.get("effect") == "energy"], [2, 0, 0])
        self.assertEqual(hp, 46)

    def test_immunity_still_blocks_and_unresisted_one_can_round_to_zero(self):
        state, _ = fight.build(["hobgoblin"], [SHIERE], 0, gap=30)
        hp, events = self.resolve(state, [energy("cold", 1)], [])
        self.assertEqual((hp, [e["value"] for e in events if e.get("effect") == "energy"]), (48, [0]))
        state, _ = fight.build(["hobgoblin"], [SHIERE], 0, gap=30)
        state["sheets"][1]["card"]["resistance"]["cold"] = "immune"
        state["units"][1]["native"]["hp"] = 40
        hp, events = self.resolve(state, [energy("cold", 11)], [])
        self.assertEqual((hp, [e["value"] for e in events if e.get("effect") == "energy"]), (40, [0]))

    def test_weapon_rider_and_typed_base_also_halve(self):
        cases = ((SHIERE, {"riders": [{"kind": "cold", "value": 5}]}, "riders", "cold", 3, 5, 2),
                 (ARGENACH, {"damage_kind": "acid"}, "base_packet", "acid", 5, 5, 2))
        for defender, profile, trace_key, kind, face, raw, applied in cases:
            with self.subTest(defender=defender, path=trace_key):
                state, _ = fight.build(["hobgoblin"], [defender], 0)
                effect = {"op": "profile", "accuracy": 12, "dice": "1d6", **profile}
                tape = [[20, 17], [6, 6], [6, 6], [6, 6], [6, face]]
                hp, events = self.resolve(state, [effect], tape)
                packets = next(e[trace_key] for e in events if trace_key in e)
                packet = {"kind": kind, "raw": raw, "applied": applied}
                self.assertEqual(packets, [packet] if trace_key == "riders" else packet)
                self.assertEqual(hp, 43 if trace_key == "riders" else 38)
