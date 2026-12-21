"""Terrain and concealment on the kernel turn: the ``zones`` state key, the
``occupied_half`` actor key, ``fixes`` and ``preserve_concealment``.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical. Declarations
the reference refuses are refused the same way and spend nothing. Shapes the
kernel does not resolve raise ``Unsupported`` with a named reason.
"""

import collections
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import TUMBLER, aloft, dumps, refusal, turns, with_tape  # noqa: E402

SEEDS = range(16)


def box(lo, hi, *tags, **extra):
    return dict(min=list(lo), max=list(hi), tags=list(tags), **extra)


def zoned(*zones):
    def change(state):
        state["zones"] = [copy.deepcopy(z) for z in zones]
    return change


def opening(seed, change=None, setup=TUMBLER):
    """The evoker beside the threatening hobgoblin, changed by ``change``."""
    state = cl.opportunity_state(dict(setup, seed=seed))
    if change:
        change(state)
    return state


def at_evoker(seed, change=None, setup=TUMBLER, first=None):
    """The evoker to act, after the hobgoblin's first turn, with no dice left."""
    state, _ = r.step(opening(seed, change, setup), first or {"main": "pass"})
    state["tape"], state["cursor"] = [], 0
    return state


DARK = zoned(box([-50, -50, -5], [50, 50, 5], "dark"))


def dark_hob(state):
    DARK(state)
    state["actors"][1]["darkvision"] = 60




@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelZones(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = with_tape(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def refused(self, state, plan, reason=None):
        expected = refusal(r.step, copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, copy.deepcopy(state), plan)
        self.assertEqual(actual, expected, plan)
        if reason is not None:
            self.assertEqual(expected, (reason, True), plan)
        return expected[0]

    def events(self, logs):
        return [e for _, log in logs for e in log["events"]]

    def test_tumble_surface_raises_the_dc(self):
        change = zoned(box([-16, -1, -1], [-14, 1, 1], "lightly_obstructed", "severely_slippery", "sloped"))
        plans = [{"main": "pass"}, {"move": [-15, 0, 0], "tumble": True}, {}, {}, {}]
        rolled = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(opening(seed, change), plans)
                for e in self.events(logs):
                    if "speed_penalty" in e:
                        rolled += 1
                        self.assertEqual(e["surface"], {"lightly_obstructed": 2, "severely_slippery": 5, "sloped": 2})
                        self.assertEqual(e["dc"], 24)
        self.assertGreater(rolled, 0)
        bog = zoned(box([-10, -1, -1], [-8, 1, 1], "deep_bog"))
        self.refused(at_evoker(0, bog), {"move": [-15, 0, 0], "tumble": True}, "cannot Tumble in deep bog")

    def test_rough_ground_and_walls(self):
        rough = zoned(box([-10, -1, -1], [-5, 1, 1], "rough"))
        moved = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(opening(seed, rough), [{"main": "pass"}, {"move": [-15, 0, 0]}, {}] + [{}, {}])
                feet = [e["feet"] for e in self.events(logs) if "feet" in e and "move" in e]
                moved += bool(feet)
                self.assertTrue(all(f == 20.0 for f in feet), feet)
        self.assertGreater(moved, 0)
        state = at_evoker(0, rough)
        # 25 ft costs 30 (5 rough): within speed, so the move goes on to the
        # opportunity attack, which needs dice the empty tape lacks.
        self.assertEqual(self.refused(state, {"move": [-25, 0, 0]}), "retained dice exhausted at 0")
        self.refused(state, {"move": [-26, 0, 0]}, "movement exceeds speed")
        wall = zoned(box([-11, -1, -1], [-9, 1, 1], "solid"))
        self.refused(at_evoker(0, wall), {"move": [-15, 0, 0]}, "blocked segment")
        self.refused(at_evoker(0, wall), {"path": [[-5, 0, 0], [-15, 0, 0]]}, "blocked segment")

    def test_a_crawler_ignores_rough_ground(self):
        # 40K Crawler: "not penalised for difficult terrain" (DW core
        # 13513-13517): the same 15 ft through 5 ft of rough costs 15.
        rough = zoned(box([-10, -1, -1], [-5, 1, 1], "rough"))

        def crawling(state):
            rough(state)
            for sheet in state["sheets"]:
                sheet["card"]["crawler"] = True
        moved = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(opening(seed, crawling), [{"main": "pass"}, {"move": [-15, 0, 0]}, {}] + [{}, {}])
                feet = [e["feet"] for e in self.events(logs) if "feet" in e and "move" in e]
                moved += bool(feet)
                self.assertTrue(all(f == 15.0 for f in feet), feet)
        self.assertGreater(moved, 0)

    def test_a_hoverer_stays_under_its_ceiling(self):
        # 40K Hoverer: flight only up to 2 metres (7 ft) above the ground.
        def hovering(state):
            for sheet in state["sheets"]:
                sheet["card"]["hover_ceiling"] = 7
        state = at_evoker(0, hovering)
        for plan in ({"move": [-15, 0, 10]}, {"path": [[-5, 0, 5], [-15, 0, 10]]}, {"toward": [-15, 0, 10]}):
            self.refused(state, plan, "a hoverer flies no higher than its ceiling")

    def test_occupied_passage(self):
        def occupied(state):
            state["actors"][1]["occupied_half"] = [2.5, 2.5, 2.5]

        outcomes = collections.Counter()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(opening(seed, occupied),
                                   [{"main": "pass"}, {"move": [10, 0, 0], "tumble": True}, {}, {}])
                events = self.events(logs)
                rolls = [e for e in events if "speed_penalty" in e]
                self.assertEqual([(e["dc"], e["base_dc"], e["origin"]) for e in rolls[:1]], [(25, 25, [2.5, 0.0, 0.0])])
                stopped = [e for e in events if "passage_stopped" in e]
                outcomes[bool(stopped)] += 1
                if stopped:
                    attack = next(e for e in events if e.get("provoked_by_action") == "failed occupied Tumble")
                    self.assertEqual(attack["action_source"], "PH p.85")
        self.assertEqual(set(outcomes), {True, False})
        state = at_evoker(0, occupied)
        self.refused(state, {"move": [5, 0, 0], "tumble": True}, "cannot end inside enemy space")
        self.refused(state, {"move": [10, 0, 0]}, "occupied enemy passage requires Tumble")

    def test_occupied_passage_on_a_short_route(self):
        """A five-foot route through occupied space still rolls (entries alone)."""
        def occupied(state):
            state["actors"][1]["occupied_half"] = [1, 1, 1]

        rolled = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(opening(seed, occupied, dict(TUMBLER, gap=3)),
                                   [{"main": "pass"}, {"move": [5, 0, 0], "tumble": True}, {}, {}])
                rolled += any(e.get("base_dc") == 25 for e in self.events(logs))
        self.assertGreater(rolled, 0)

    def test_dark_fix_and_concealment(self):
        fixed = concealed = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                after, log = r.step(opening(seed, dark_hob), {})
                pinned = "Hob" in after.get("fixes", {}).get("Evoker", {})
                if pinned:
                    fixed += 1
                    self.assertIn({"actor": 0, "pinpointed": "Hob", "position": [5, 0, 0],
                                   "source": r.SENSING_SOURCE}, log["events"])
                    state = copy.deepcopy(after)
                    state["tape"], state["cursor"] = [], 0
                    self.refused(state, {"main": "Magic Missile", "target": "Hob"}, "illegal main action Magic Missile (requires sight of the target)")
                else:
                    state = copy.deepcopy(after)
                    state["tape"], state["cursor"] = [], 0
                    self.refused(state, {"main": "Quarterstaff", "target": "Hob"}, "target unavailable")
                second = {"main": "Quarterstaff", "target": "Hob"} if pinned else {}
                logs = self.parity(opening(seed, dark_hob), [{}, second, {}, {}, {}])
                concealed += any(e.get("concealment") == 50 for e in self.events(logs))
        self.assertGreater(fixed, 0)
        self.assertGreater(concealed, 0)

    def test_shadowy_and_outlined(self):
        shadowy = zoned(box([-50, -50, -5], [50, 50, 5], "shadowy"))

        def outlined(state):
            shadowy(state)
            state["units"][1]["mods"].append(dict(stat="ac", value=-1, group="faerie fire", until="end", expiry=99))

        seen = collections.Counter()
        for label, change in (("shadowy", shadowy), ("outlined", outlined)):
            for seed in range(8):
                with self.subTest(change=label, seed=seed):
                    logs = self.parity(opening(seed, change), [{}] * 8)
                    for e in self.events(logs):
                        if "concealment" in e:
                            seen[(label, e["actor"])] += 1
                            self.assertEqual(e["concealment"], 20)
        # Both blows can miss in shadow; the outlined hobgoblin is never concealed.
        self.assertGreater(seen[("shadowy", 0)], 0)
        self.assertGreater(seen[("shadowy", 1)], 0)
        self.assertGreater(seen[("outlined", 1)], 0)
        self.assertEqual(seen[("outlined", 0)], 0)

    def test_sight_blocked_both_ways(self):
        wall = zoned(box([2, -5, -5], [3, 5, 5], "solid"))
        state = at_evoker(0, wall, first={})
        self.refused(state, {"main": "Quarterstaff", "target": "Hob"}, "target unavailable")
        for seed in range(4):
            with self.subTest(seed=seed):
                logs = self.parity(opening(seed, wall), [{}, {}, {}])
                self.assertFalse([e for e in self.events(logs) if "target_id" in e])

    def test_inert_keys_replay_identically(self):
        def preserve(state):
            state["preserve_concealment"] = ["Evoker"]
            state["zones"] = []
            state["fixes"] = {"Evoker": {"Hob": [0, 0, 0]}}
            state["actors"][0]["known"] = ["Hob"]

        for seed in range(6):
            with self.subTest(seed=seed):
                self.parity(opening(seed, preserve),
                            [{"main": "pass"}, {"move": [-15, 0, 0], "tumble": True}, {}] + [{}, {}])

    def test_landing_over_terrain(self):
        state = aloft(35, "safe")
        state["zones"] = [box([-1, -1, 5], [1, 1, 10], "solid")]
        state = with_tape(state, [])
        self.refused(state, {}, "flight lost above an obstruction; resolve landing surface")
        state = aloft(60, "physical_d6")
        state["zones"] = [box([-1, -1, 0], [1, 1, 60], "wall_contact")]
        state["sheets"][2]["card"]["slow_fall_ft"] = 50
        logs = self.parity(state, [{}])
        fall = next(e for e in self.events(logs) if "fall" in e)
        self.assertEqual((fall["slow_fall"], fall["effective_drop"], fall["dice"]), (50, 10, 1))

    def test_unsupported_shapes_are_explicit(self):
        base = with_tape(opening(0), [])
        scent = {"scent": {"range": 30}}
        cases = [
            (lambda s: s.__setitem__("zones", {}), "zone record"),
            (lambda s: s.__setitem__("zones", [box([0, 0, 0], [1, 1, 1], radius=1)]), "zone record"),
            (lambda s: s.__setitem__("zones", [box([0, 0, 0], [1, 1, 1], start=True)]), "zone record"),
            (lambda s: s.__setitem__("zones", [box([0, 0, 0], [1, 1, 1], start=1.5)]), "zone record"),
            (lambda s: s.__setitem__("zones", [box([1, 0, 0], [0, 1, 1])]), "zone record"),
            (lambda s: s.__setitem__("zones", [dict(min=[0, 0, 0], max=[1, 1, 1])]), "zone record"),
            (lambda s: s.__setitem__("fixes", {"Evoker": [0, 0, 0]}), "fixes"),
            (lambda s: s.__setitem__("preserve_concealment", "Evoker"), "preserve_concealment actors"),
            (lambda s: s["actors"][1].__setitem__("occupied_half", [0, 1, 1]), "occupied half extents"),
            (lambda s: s["actors"][1].__setitem__("occupied_half", [True, 1, 1]), "occupied half extents"),
            (lambda s: s["actors"][0].__setitem__("known", "Hob"), "actor known identities"),
            (lambda s: s.__setitem__("heard", {"Evoker": None}), "heard record"),
        ]
        for change, reason in cases:
            with self.subTest(reason=reason), bridge.native(self.exe, "replay"):
                s = copy.deepcopy(base)
                change(s)
                with self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(s, {"main": "pass"})
                self.assertEqual(str(caught.exception), reason)
        # Scent and hearing with zones, hiding or not, replay identically
        # (sight-blocking zones with senses were refused before the
        # invisibility port; tests/test_native_invisibility.py covers more).
        s = opening(0, zoned(box([-50, -50, -5], [50, 50, 5], "rough")))
        s["sheets"][0]["card"]["senses"] = scent
        self.parity(s, [{"main": "pass"}, {"move": [-10, 0, 0]}, {}])
        # An AC modifier in the "invisibility" group is just an AC modifier:
        # an attack ends only the group's invisible stat.
        for change in (lambda s: (DARK(s), s["sheets"][0]["card"].__setitem__("senses", scent)),
                       lambda s: (DARK(s), s.__setitem__("hearing", True)),
                       lambda s: s["units"][1]["mods"].append(
                           dict(stat="ac", value=-1, group="invisibility", until="end", expiry=0))):
            for seed in range(4):
                with self.subTest(seed=seed):
                    self.parity(opening(seed, change), [{"main": "pass"}, {"move": [-10, 0, 0]}, {}, {}, {}])


if __name__ == "__main__":
    unittest.main()
