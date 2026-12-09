"""Speed modifiers (abilities.SPEED_MOD) on the reference and the kernel.

A "speed" modifier adds feet to the land speed a move, a toward advance and
the activity record read; "speed.fly" adds to a fly speed the creature
already has. Bonus types consolidate (mod_total), and haste's extra speed is
an enhancement bonus of up to +30 ft. Each case runs on ``roster.step`` and
on the kernel turn with the reference's dice retained; logs, checkpoints and
states must be identical.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import abilities as a, combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, drive, moving, scripted, taped  # noqa: E402


def sped(state, value, bonus="enhancement", stat="speed", group="cx.boots.speed"):
    state["units"][0]["mods"].append(
        dict(stat=stat, value=value, bonus=bonus, group=group, until="encounter", expiry=99))
    return state


def hasted(state):
    state["units"][0]["mods"].append(
        dict(stat="extra", value=1, group="haste.extra", until="end", expiry=99))
    return state


class SpeedReference(unittest.TestCase):
    def test_land_speed_consolidates(self):
        boots = dict(stat="speed", value=10, bonus="enhancement")
        dash = dict(stat="speed", value=5)
        haste = dict(stat="extra", value=1, group="haste.extra")
        self.assertEqual(a.land_speed(30, []), 30)
        self.assertEqual(a.land_speed(30, [boots]), 40)
        self.assertEqual(a.land_speed(30, [boots, dash]), 45)
        self.assertEqual(a.land_speed(30, [haste]), 60)
        self.assertEqual(a.land_speed(20, [haste]), 40)
        # Haste is itself an enhancement bonus: the boots do not add to it.
        self.assertEqual(a.land_speed(30, [haste, boots]), 60)
        self.assertEqual(a.land_speed(30, [haste, boots], haste=False), 40)
        self.assertEqual(a.land_speed(30, [haste, dash]), 65)
        self.assertEqual(a.land_speed(30, [dict(stat="speed", value=-40)]), 0)

    def test_fly_speed_needs_a_fly_speed(self):
        wings = dict(stat="speed.fly", value=30, bonus="enhancement")
        self.assertEqual(a.fly_speed(0, [wings]), 0)
        self.assertEqual(a.fly_speed(60, [wings]), 90)
        self.assertEqual(a.fly_speed(60, []), 60)

    def test_validation(self):
        a.validate_effect(dict(op="mod", stat="speed", value=10, bonus="enhancement"), {}, 0)
        a.validate_effect(dict(op="mod", stat="speed.fly", value=-10), {}, 0)
        with self.assertRaises(ValueError):
            a.validate_effect(dict(op="mod", stat="speed", value=7.5), {}, 0)
        self.assertTrue(a.modifier_stat("speed"))
        self.assertTrue(a.modifier_stat("speed.fly"))
        self.assertFalse(a.modifier_stat("speed.swim"))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSpeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def parity(self, state, plans, limit=4):
        choose = scripted(plans)
        state = taped(state, choose, limit)
        reference = drive(r.step, copy.deepcopy(state), choose, limit)
        with self.native():
            played = drive(bridge.turn, copy.deepcopy(state), choose, limit)
        self.assertEqual(len(reference), len(played))
        for (x, lx), (y, ly) in zip(reference, played):
            self.assertEqual(dumps(lx), dumps(ly))
            self.assertEqual(dumps(x), dumps(y))
        return reference

    def attempt(self, state, plan):
        expected = cl.attempt(copy.deepcopy(state), plan, 0, r.step)
        with self.native():
            actual = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
        self.assertEqual(dumps(expected[0]), dumps(actual[0]))
        self.assertEqual(dumps(expected[1]), dumps(actual[1]))
        return expected

    def moves(self, logs):
        return [e for e in logs[0][1]["events"] if "move" in e and "origin" in e]

    def test_boots_reach_forty_feet(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                logs = self.parity(sped(moving(seed), 10), [{"move": [-40, 0, 0]}])
                self.assertEqual(self.moves(logs)[0]["move"], [-40, 0, 0])

    def test_move_beyond_modified_speed_is_rejected(self):
        state = taped(sped(moving(2), 10), scripted([{}]), 1)
        entry, new = self.attempt(state, {"move": [-45, 0, 0]})
        self.assertIsNone(new)
        self.assertEqual(entry.get("reason"), "movement exceeds speed")
        state = taped(sped(moving(2), -10, bonus="penalty"), scripted([{}]), 1)
        entry, new = self.attempt(state, {"move": [-25, 0, 0]})
        self.assertIsNone(new)
        self.assertEqual(entry.get("reason"), "movement exceeds speed")

    def test_toward_stops_at_modified_speed(self):
        logs = self.parity(sped(moving(2), 10), [{"toward": [-60, 0, 0]}])
        self.assertAlmostEqual(self.moves(logs)[0]["move"][0], -40.0, places=6)

    def test_haste_and_enhancement_do_not_stack(self):
        logs = self.parity(sped(hasted(moving(2)), 10), [{"toward": [-80, 0, 0]}])
        self.assertAlmostEqual(self.moves(logs)[0]["move"][0], -60.0, places=6)
        logs = self.parity(sped(hasted(moving(2)), 10, bonus="untyped"), [{"toward": [-80, 0, 0]}])
        self.assertAlmostEqual(self.moves(logs)[0]["move"][0], -70.0, places=6)

    def test_activity_record_reads_the_modified_speed(self):
        state = sped(moving(2), 10)
        state["hearing"] = True
        logs = self.parity(state, [{"move": [-20, 0, 0]}])
        records = list(logs[0][0]["activity"].values())
        self.assertIn(40, [x["speed"] for x in records])


if __name__ == "__main__":
    unittest.main()
