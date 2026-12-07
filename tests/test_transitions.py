"""Independent boundary expectations for both implementations."""

import shutil, subprocess, os, unittest
from unittest.mock import patch
from pathlib import Path
from scripts import abilities, fused_round as f, kernel_bridge as bridge


class Transitions(unittest.TestCase):
    def check_contract(self):
        for args, expected in [
            ((10, 14, None, 0, 4, 4), ("Parry", 14, 14, 1)),
            ((10, 14, None, 1, 4, 4), ("Dodge", 10, 10, 1)),
            ((10, None, 13, 1, 4, 2), ("Parry", 11, 11, 2)),
            ((10, None, 8, 0, 4, 2), ("Dodge", 8, 10, 0)),
            ((10, None, None, 2, 4, 2), ("Dodge", None, 10, 2)),
        ]:
            self.assertEqual(f.select_defense(*args), expected)
        for args, expected in [
            ((True, True, True), "critical"),
            ((False, True, True), "suppressed"),
            ((False, False, True), "all_out"),
            ((False, False, False), "roll"),
        ]:
            self.assertEqual(f.defense_gate(*args), expected)
        d = f.Defender("fixture", defense_value=14, multi_threat_count=9)
        self.assertEqual(d.effective_defense_target(2), 9)
        self.assertEqual(d.effective_defense_target(99), 0)
        for target, total, halve, limits, expected in [
            (13, 7, True, False, (7, True)),
            (13, 8, True, False, (7, False)),
            (0, 4, False, True, (0, True)),
            (0, 5, False, True, (0, False)),
            (22, 17, False, True, (22, False)),
            (22, 17, False, False, (22, True)),
            (16, 16, False, True, (16, True)),
        ]:
            self.assertEqual(f.defense_contest(target, total, halve, limits), expected)
        d.no_head = d.no_neck = True
        with patch.object(f, "roll_die", side_effect=[1, 4, 2, 3, 8]) as roll:
            self.assertEqual(f.draw_location(d), ("Arm/Weapon Hand", [1, 4, 2, 3, 8]))
            self.assertEqual(roll.call_count, 5)
        for face, loc in enumerate(
            ["Head"] * 2 + ["Neck"] * 2 + ["Torso"] * 2 + ["Arm/Weapon Hand"] * 2 + ["Leg"] * 2, 1
        ):
            with patch.object(f, "roll_die", return_value=face):
                self.assertEqual(f.draw_location(f.Defender("ordinary")), (loc, [face]))
        for loc in ["Arm/Weapon Hand", "Leg"]:
            for hp, below, threshold in [(10, 4, 5), (11, 5, 6)]:
                self.assertEqual(
                    f.critical_consequence(loc, 5, below, hp, False)["effect"], "wound"
                )
                self.assertEqual(
                    f.critical_consequence(loc, 6, threshold, hp, False)["effect"], "crippled"
                )
        self.assertEqual(f.critical_consequence("Head", 5, 20, 10, True)["effect"], "none")
        for category, bonus in (("light", 0), ("unarmed", 3), ("natural", 3),
                                ("one_hand", 3), ("two_hand", 6)):
            self.assertEqual(abilities.power_exchange(3, {"power_category": category}), (3, bonus))
        self.assertEqual(abilities.power_exchange(3, {"ranged": True}), (0, 0))
        rule = {"cost": {"pool": 2}, "lock_prepared": True}
        unit = {"spent": ["Strike"], "cool": {"Strike": 3}, "turns": 2,
                "left": {"pool": 1}, "reactions": 0}
        def blocker():
            return abilities.availability_blocker("Strike", rule, unit, {})
        self.assertEqual(blocker(), "spent or cooling down")
        unit["spent"].clear()
        self.assertEqual(blocker(), "spent or cooling down")
        unit["turns"] = 3
        self.assertEqual(blocker(), "insufficient resources")
        unit["left"]["pool"] = 2
        self.assertEqual(blocker(), "recovery reaction cost")
        unit["reactions"] = 1
        self.assertIsNone(blocker())
        rule.update(prepared=True, cooldown=2)
        abilities.commit_ability("Strike", rule, unit)
        self.assertEqual((unit["left"]["pool"], unit["spent"], unit["cool"]["Strike"]),
                         (0, ["Strike"], 6))
        with self.assertRaises(ValueError):
            abilities.commit_ability("Strike", rule, unit)
        self.assertEqual(unit["spent"], ["Strike"])
        self.assertIsNone(d.nonlethal_condition())
        d.take_mixed_packet(0, 10)
        self.assertEqual(d.nonlethal_condition(), "staggered")
        self.assertEqual((d.hp, d.nonlethal), (10, 10))
        d.take_mixed_packet(2, 3)
        self.assertEqual(d.nonlethal_condition(), "unconscious")
        self.assertEqual((d.hp, d.nonlethal), (8, 13))
        with self.assertRaises(ValueError):
            d.take_mixed_packet(3, -1)
        self.assertEqual((d.hp, d.nonlethal), (8, 13))
        d.take_packet(10)
        self.assertEqual(d.hp, -2)
        with self.assertRaises(ValueError):
            d.take_packet(-1)
        for loc in ["Leg", "Leg", "Arm/Weapon Hand"]:
            d.apply_consequence(f.critical_consequence(loc, 6, 5, 10, False))
        self.assertEqual(d.crippled, ["Leg", "Arm/Weapon Hand"])
        self.assertFalse(d.begin_own_turn())
        d.apply_critical_turn_loss()
        d.end_own_turn()
        self.assertTrue(d.incapacitated)
        self.assertTrue(d.begin_own_turn())
        d.apply_critical_turn_loss()
        d.end_own_turn()
        self.assertTrue(d.begin_own_turn())
        self.assertTrue(d.incapacitated)
        d.end_own_turn()
        self.assertFalse(d.incapacitated)
        d.apply_critical_turn_loss()
        d.apply_critical_turn_loss()
        self.assertTrue(d.begin_own_turn())
        d.end_own_turn()
        self.assertFalse(d.incapacitated)
        with self.assertRaises(ValueError):
            d.end_own_turn()

    def test_reference(self):
        self.check_contract()

    @unittest.skipUnless(shutil.which("cargo"), "Rust unavailable")
    def test_native(self):
        root = Path(__file__).resolve().parents[1] / "native"
        subprocess.run(["cargo", "build", "--locked"], cwd=root, check=True)
        exe = (
            root
            / "target/debug"
            / ("new-path-kernel.exe" if os.name == "nt" else "new-path-kernel")
        )
        with bridge.native(exe):
            self.check_contract()
            with self.assertRaises(ValueError):
                bridge._transition("location", face=11, no_head=False, no_neck=False)
        self.assertIsNone(f._transition_backend.get())
