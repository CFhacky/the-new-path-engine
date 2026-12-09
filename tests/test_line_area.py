"""Line areas (abilities LINE_AREA): an energy effect with "line": N hits
every present creature but its user inside a 5-ft-wide line N feet long
toward its opponent (allies too), with one damage roll for them all, as a
cone does. Every fight runs on the Python reference and, replayed from the
same dice, on the Rust kernel, and must match event for event. No book text
is needed.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
import terrain  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from test_characters import card  # noqa: E402

BOLT = dict(op="energy", value="6d6", kind="electricity", target="other", save="ref", dc=15,
            half=True, line=30)


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Validation(unittest.TestCase):
    def test_effects(self):
        abilities.validate_effect(dict(BOLT), {})
        abilities.validate_effect(dict(BOLT, line=120, sr=True, cl=10), {})
        abilities.validate_effect(dict(BOLT, line_width=10), {})
        for bad in (dict(BOLT, line=0), dict(BOLT, line="30"), dict(BOLT, target="self"),
                    dict(BOLT, radius=10), dict(BOLT, max_range=30), dict(BOLT, cone=30),
                    dict(BOLT, packets=2), dict(BOLT, line_width=0),
                    dict({k: v for k, v in BOLT.items() if k != "line"}, line_width=10),
                    dict(BOLT, by_type=[dict(type="undead", effect=dict(op="energy", value=1,
                                                                         kind="fire"))])):
            with self.assertRaises(ValueError, msg=bad):
                abilities.validate_effect(bad, {})
        with self.assertRaises(ValueError):
            abilities.validate_effect(dict(op="mod", stat="ac", value=1, target="other", line=30), {})

    def test_geometry(self):
        o, aim = [0, 0, 0], [10, 0, 0]
        inside = ([5, 0, 0], [30, 0, 0], [20, 2.5, 0], [20, 0, -2.5], [1, 1, 0])
        outside = ([31, 0, 0], [20, 2.6, 0], [-1, 0, 0], [0, 3, 0])
        for p in inside:
            self.assertTrue(terrain.within_line(o, aim, p, 30), p)
        for p in outside:
            self.assertFalse(terrain.within_line(o, aim, p, 30), p)
        self.assertFalse(terrain.within_line(o, o, [1, 0, 0], 30))
        # Diagonal: the line follows the aim, not the grid.
        self.assertTrue(terrain.within_line(o, [3, 4, 0], [6, 8, 0], 10))
        self.assertFalse(terrain.within_line(o, [3, 4, 0], [8, 6, 0], 10))
        # A wider line (5e ancient dragons: 10 feet wide).
        self.assertTrue(terrain.within_line(o, aim, [20, 4.9, 0], 30, 10))
        self.assertFalse(terrain.within_line(o, aim, [20, 5.1, 0], 30, 10))


def caster_card(effect=BOLT):
    return card("Caster", hp=300, abilities={"Bolt": dict(time="main", effects=[effect])})


ENTRIES = [
    ("Aim", "b", [10, 0, 0], -30, 0),
    ("Ally", "a", [20, 2, 0], 30, 0),
    ("Resistant", "b", [25, -1, 0], -30, 100),
    ("Beside", "b", [10, 4, 0], -30, 0),
    ("Behind", "b", [-5, 0, 0], -30, 0),
    ("Far", "b", [31, 0, 0], -30, 0),
    ("Blocked", "b", [15, 5, 0], -30, 0),
]
WALL = dict(min=[13, 3, -1], max=[14, 7, 1], tags=["solid"])


def start(seed, effect=BOLT):
    reports = [caster_card(effect)]
    actors = [dict(id="Caster", team="a", position=[0, 0, 0])]
    for name, team, pos, save, sr in ENTRIES:
        reports.append(card(name, hp=300, saves={"ref": save}, sr=sr))
        actors.append(dict(id=name, team=team, position=pos))
    # Blocked sits on the line's axis only if aimed there; it is out of the
    # line, and the wall keeps it out of line of effect regardless.
    state = r.start(reports, actors, seed, scoped=True, zones=[WALL])
    state["order"] = list(range(len(actors)))
    return state


class Reference(unittest.TestCase):
    def test_line_rolls_once_then_checks_every_creature_in_it(self):
        after, log = r.step(start(15), dict(main="Bolt", target="Aim"))
        line = next(e for e in log["events"] if "line" in e)
        self.assertEqual(line["line"], 30)
        self.assertEqual(line["targets"], ["Aim", "Ally", "Resistant"])
        hp = [u["native"]["hp"] for u in after["units"]]
        self.assertEqual(hp[1:4], [300 - line["damage_roll"], 300 - line["damage_roll"] // 2,
                                   300 - line["damage_roll"]])
        self.assertEqual(hp[4:], [300] * 4)

    def test_wide_line_reaches_further_aside(self):
        _, log = r.step(start(15, dict(BOLT, line_width=10)), dict(main="Bolt", target="Aim"))
        line = next(e for e in log["events"] if "line" in e)
        self.assertEqual(line["targets"], ["Aim", "Ally", "Resistant", "Beside"])

    def test_line_needs_a_direction(self):
        state = start(15)
        state["actors"][1]["position"] = [0, 0, 0]
        with self.assertRaisesRegex(ValueError, "line requires a nonzero direction"):
            r.step(state, dict(main="Bolt", target="Aim"))

    def test_line_needs_the_roster(self):
        a, b = caster_card(), card("B", hp=300, saves={"ref": 0})
        state = abilities.start([a, b], 3)
        state["order"] = [0, 1]
        with self.assertRaisesRegex(ValueError, "use roster for area geometry"):
            abilities.step(state, dict(main="Bolt"))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def replay(self, state, plan):
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(x) for x in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return a, la

    def test_line_matches_the_kernel(self):
        for seed in range(8):
            for effect in (BOLT, dict(BOLT, line=12), dict(BOLT, save=None, half=None),
                           dict(BOLT, line_width=10), dict(BOLT, line_width=7)):
                effect = {k: v for k, v in effect.items() if v is not None}
                _, log = self.replay(start(seed, effect), dict(main="Bolt", target="Aim"))
                self.assertTrue(any("line" in e for e in log["events"]), log["events"])

    def test_diagonal_and_raised_lines_match(self):
        for seed in range(6):
            state = start(seed)
            state["actors"][1]["position"] = [7, 7, 0]
            state["actors"][2]["position"] = [14.1, 14.2, 0]
            state["actors"][3]["position"] = [3.3, 2.9, 1.5]
            _, log = self.replay(state, dict(main="Bolt", target="Aim"))
            line = next(e for e in log["events"] if "line" in e)
            self.assertIn("Ally", line["targets"])

    def test_direction_refusal_matches(self):
        state = start(15)
        state["actors"][1]["position"] = [0, 0, 0]
        with self.assertRaisesRegex(ValueError, "line requires a nonzero direction"):
            r.step(copy.deepcopy(state), dict(main="Bolt", target="Aim"))
        with bridge.native(self.exe, "replay"):
            with self.assertRaisesRegex(ValueError, "line requires a nonzero direction"):
                bridge.turn(copy.deepcopy(state), dict(main="Bolt", target="Aim"))


if __name__ == "__main__":
    unittest.main()
