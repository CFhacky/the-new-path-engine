"""Translated force fields use one independent percentile roll on a hit."""

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import fight  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster  # noqa: E402
from native_gate import kernel  # noqa: E402


class ForceField(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_source_fields_stop_strikes_and_overload_at_the_recorded_boundaries(self):
        for name, protection, overload in (("iron-halo", 25, 1), ("refractor-field", 15, 5)):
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
                    elif name == "refractor-field":
                        self.assertTrue(any(m["stat"] == "skill.hide" and m["value"] == -1
                                            for m in reference["units"][1]["mods"]))

    def test_normal_fight_and_single_equipped_field(self):
        trace, _, _, engine = fight.run(["hobgoblin"], ["troll+tr-refractor-field"], 0)
        self.assertEqual(engine, "Rust kernel")
        self.assertIn("force field rolls", fight.prose(trace))
        with self.assertRaisesRegex(SystemExit, "Equip one field per fight"):
            fight.sheet("troll+tr-iron-halo+tr-refractor-field", {})


if __name__ == "__main__":
    unittest.main()
