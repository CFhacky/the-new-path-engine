"""Entry triggers and moving areas on the reference turn and the kernel turn.

A persistent area (abilities.validate_area, tests/test_persistent_area.py)
can also act on an enemy that its own movement carries into the sphere from
outside (``enter``: "each" entry, the OnEnter script of NWN areas, or the
5e "first time on a turn"), and can move at its owner's turn start before it
acts: ``drift`` feet farther along the ground from where its caster stood
(SRD Cloudkill, Incendiary Cloud), or up to ``seek`` feet toward the nearest
living creature when none is inside (Spell Compendium Fire Spiders, left
undirected).

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical, key order
included.
"""

import copy
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, kernel_bridge as bridge, roster as r, terrain  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, turns, with_tape  # noqa: E402
from test_persistent_area import ACID, FIRE_HALF, area, events, scene  # noqa: E402

SEEDS = range(10)
PASS = {"main": "pass"}


def living(state, *who):
    for k in who:
        state["actors"][k]["living"] = True
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class AreaEntry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = with_tape(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a_, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a_), dumps(b))
            self.assertEqual(json.dumps(a_), json.dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def entries(self, logs):
        return [(log["round"], e["area"], e["entered"]) for _, log in logs for e in log["events"]
                if "entered" in e]

    def test_each_entry(self):
        """enter "each": a hobgoblin that steps in, out and in again on one
        withdrawal takes the area twice; the zone records the mode."""
        rule = area(rounds=3, radius=10, enter="each")
        plans = [{"main": "Fog"}, PASS,
                 {"main": "pass", "withdraw": True, "path": [[28, 0, 0], [35, 0, 0], [28, 0, 0]]}, PASS]
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([20, 0, 0], [35, 0, 0])), plans)
                self.assertEqual(logs[0][0]["zones"][0]["enter"], "each")
                self.assertEqual(list(logs[0][0]["zones"][0]),
                                 ["min", "max", "tags", "start", "end", "radius", "owner", "effects", "enter"])
                self.assertEqual(self.entries(logs), [(1, 0, "Hob1"), (1, 0, "Hob1")])
                acid = [e for e in logs[2][1]["events"] if e.get("effect") == "energy" and e["target"] == 2]
                self.assertEqual(len(acid), 2)

    def test_first_entry_on_a_turn(self):
        """enter "turn": the same route takes the area once."""
        rule = area(rounds=3, radius=10, enter="turn", pulse="occupant")
        plans = [{"main": "Fog"}, PASS,
                 {"main": "pass", "withdraw": True, "path": [[28, 0, 0], [35, 0, 0], [28, 0, 0]]},
                 PASS, PASS, PASS]
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([20, 0, 0], [35, 0, 0])), plans)
                self.assertEqual(self.entries(logs), [(1, 0, "Hob1")])
                # Round 2: both start their turns inside.
                pulses = [(log["round"], e["targets"]) for _, log in logs for e in log["events"]
                          if "targets" in e]
                self.assertEqual(pulses, [(1, ["Hob0"]), (2, ["Hob0"]), (2, ["Hob1"])])

    def test_passing_through(self):
        """A route that crosses the sphere and ends outside it enters it."""
        rule = area(rounds=2, radius=10, enter="each", effects=(FIRE_HALF,))
        plans = [{"main": "Fog"}, PASS, {"main": "pass", "move": [24, -15, 0]}]
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([20, 0, 0], [24, 15, 0])), plans)
                self.assertEqual(self.entries(logs), [(1, 0, "Hob1")])
                self.assertEqual(logs[-1][0]["actors"][2]["position"], [24, -15, 0])

    def test_already_inside_and_allies(self):
        """A creature that starts the segment inside does not enter; the
        owner's own side never triggers it."""
        rule = area(rounds=2, radius=20, enter="each", center="self")
        plans = [{"main": "Fog", "move": [-5, 0, 0]}, {"main": "pass", "move": [10, 0, 0]}, PASS]
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([5, 0, 0], [40, 0, 0])), plans)
                self.assertEqual(self.entries(logs), [])

    def test_entry_kills_and_stops_the_route(self):
        """Entry damage that drops the mover stops its movement there."""
        stopped = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                state = scene(seed, area(rounds=2, radius=10, enter="each",
                                         effects=(dict(ACID, value="3d6"),)),
                              hobs=([20, 0, 0], [35, 0, 0]))
                state["units"][2]["native"]["hp"] = 4
                logs = self.parity(state, [{"main": "Fog"}, PASS,
                                           {"main": "pass", "path": [[28, 0, 0], [28, 10, 0]]}])
                if logs[-1][0]["actors"][2]["position"] == [28, 0, 0]:
                    stopped += 1
                    self.assertFalse(any("move" in e for e in logs[-1][1]["events"]))
        self.assertGreater(stopped, 0)

    def test_drift(self):
        """drift 10: the centre moves 10 ft a round along the ground, away
        from where the evoker stood, before each later pulse."""
        rule = area(rounds=3, radius=10, drift=10)
        plans = [{"main": "Fog"}, PASS, PASS] * 3
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([20, 0, 0], [40, 0, 0])), plans)
                self.assertEqual(logs[0][0]["zones"][0]["away"], [0, 0, 0])
                moved = [e["moved"] for e in events(logs) if "moved" in e and e["area"] == 0]
                self.assertEqual(moved, [[30.0, 0.0, 0.0], [40.0, 0.0, 0.0]])
                first = [(log["round"], e["targets"]) for _, log in logs for e in log["events"]
                         if e.get("area") == 0 and "targets" in e]
                self.assertEqual(first, [(1, ["Hob0"]), (2, ["Hob0", "Hob1"]), (3, ["Hob1"])])

    def test_diagonal_drift_and_movers(self):
        """A drift off the axes leaves float corners the kernel accepts on
        later turns; creatures walk in and out as it goes."""
        rule = area(rounds=4, radius=15, drift=10, enter="turn")
        plans = [{"main": "Fog"}, {"main": "pass", "move": [30, 10, 0]}, {"main": "pass", "move": [33, 33, 0]},
                 PASS, {"main": "pass", "move": [10, 7, 0]}, {"main": "pass", "move": [45, 40, 0]}] * 2
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([12, 9, 0], [50, 50, 0])), plans)
                moved = [e["moved"] for e in events(logs) if "moved" in e and e["area"] == 0]
                self.assertEqual(len(moved), 3)
                self.assertAlmostEqual(math.dist(moved[0], [12, 9, 0]), 10)
                terrain.validate(logs[-1][0]["zones"])

    def test_seek(self):
        """seek 15 with an occupant pulse: when no living creature is inside,
        the area moves up to 15 ft toward the nearest living one at the
        evoker's turn start, and stops on it."""
        rule = area(rounds=4, radius=10, seek=15, pulse="occupant")
        plans = [{"main": "Fog"}, {"main": "pass", "move": [45, 5, 0]}, PASS] * 4
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(living(scene(seed, rule, hobs=([20, 0, 0], [20, 40, 0])), 1, 2), plans)
                moved = [(log["round"], e["moved"]) for _, log in logs for e in log["events"] if "moved" in e]
                self.assertEqual([m[0] for m in moved], [2, 3])
                self.assertEqual(moved[-1][1], [45.0, 5.0, 0.0])
                pulses = [(log["round"], e["targets"]) for _, log in logs for e in log["events"]
                          if "targets" in e]
                self.assertEqual(pulses[0], (1, ["Hob0"]))
                self.assertIn((3, ["Hob0"]), pulses)

    def test_seek_without_living_creatures(self):
        """Nobody living on the field: the area stays put."""
        rule = area(rounds=2, radius=10, seek=15)
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([20, 0, 0],)),
                                   [{"main": "Fog"}, {"main": "pass", "move": [45, 0, 0]}, PASS])
                self.assertFalse(any("moved" in e for e in events(logs)))

    def test_converted_spells(self):
        """The converters' areas run alike on both turns: PRC8 Incendiary
        Cloud (OnEnter and heartbeat), Codex Lingering Flames (entry) and
        Fire Spiders (seeking, occupant pulse)."""
        from importers import codex_dnd35_spell as codex, prc8_spells

        cloud = prc8_spells.compile_entry("Incendiary Cloud", level=15, spell_level=8,
                                          concentration=18, cost={"slot8": 1}, dc=21)[0]
        flames = codex.compile_entry("Lingering Flames", 11, spell_level=6, concentration=14,
                                     cost={"slot6": 1}, dc=19)[0]
        spiders = codex.compile_entry("Fire Spiders", 11, spell_level=6, concentration=14,
                                      cost={"slot6": 1}, dc=19)[0]
        self.assertEqual(cloud["effects"][0]["enter"], "each")
        plans = [{"main": "Fog"}, PASS, {"main": "pass", "move": [24, 0, 0]}] * 3
        for name, rule in (("cloud", cloud), ("flames", flames), ("spiders", spiders)):
            for seed in range(4):
                with self.subTest(spell=name, seed=seed):
                    state = living(scene(seed, rule["effects"][0], hobs=([20, 0, 0], [45, 0, 0])), 1, 2)
                    for u in state["units"][1:]:
                        u["native"]["hp"] = 500
                    logs = self.parity(state, plans)
                    if name != "spiders":
                        self.assertEqual(self.entries(logs)[0], (1, 0, "Hob1"))

    def test_kernel_refuses_a_malformed_area(self):
        for broken in (dict(enter="always"), dict(drift=0), dict(seek=10, drift=10)):
            with self.subTest(broken=broken):
                state = with_tape(scene(1, area()), [])
                state["sheets"][0]["rules"]["Fog"]["effects"][0].update(broken)
                with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(copy.deepcopy(state), {"main": "Fog"})
                self.assertEqual(str(caught.exception), "area record on Fog")


class Validation(unittest.TestCase):
    def test_shapes(self):
        pools = {}
        for good in (area(enter="each"), area(enter="turn", pulse="occupant"), area(drift=10),
                     area(seek=15, center="self"), area(seek=15, enter="each")):
            a.validate_effect(good, pools)
        for bad in (area(enter="always"), area(enter=True), area(drift=0), area(drift=10.5),
                    area(drift=10, center="self"), area(seek=0), area(drift=10, seek=10)):
            with self.subTest(e=bad), self.assertRaises(ValueError):
                a.validate_effect(bad, pools)

    def test_zone_record(self):
        zone = dict(min=[-5, -5, -5], max=[5, 5, 5], tags=[], start=1, end=2, radius=5,
                    owner=0, effects=[ACID])
        for good in (dict(zone, enter="each"), dict(zone, enter="turn"), dict(zone, drift=10, away=[0, 0, 0]),
                     dict(zone, seek=15), dict(zone, min=[-4.9, -5, -5], max=[5.1, 5, 5])):
            terrain.validate([good])
        for broken in (dict(zone, enter="never"), dict(zone, drift=10), dict(zone, away=[0, 0, 0]),
                       dict(zone, drift=10, away=[0, 0]), dict(zone, seek=0),
                       dict(zone, seek=5, drift=5, away=[0, 0, 0]),
                       {k: v for k, v in dict(zone, enter="each").items() if k != "owner"},
                       dict(zone, min=[-4, -5, -5])):
            with self.subTest(zone=broken), self.assertRaises(ValueError):
                terrain.validate([broken])


if __name__ == "__main__":
    unittest.main()
