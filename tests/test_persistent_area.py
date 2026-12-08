"""Persistent areas of effect on the reference turn and the kernel turn.

An ``area`` effect (abilities.validate_area) lays a sphere zone where it is
cast, on its caster or on its target (``center: "other"``), from this round
for ``rounds`` rounds; the zone carries its ``owner`` and ``effects``. Each
enemy of the owner inside the sphere with a clear line from its centre takes
the effects when the area is cast and again at each of the owner's later
turn starts while the area lasts (SRD Acid Fog, "each round on your turn,
starting when you cast the spell"; NWN's area heartbeat, vendor/prc8
.../spells/nw_s0_acidfogc.nss). A creature that leaves the sphere is no
longer affected; one that enters it is affected from the next pulse.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical, key order
included.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, characters, kernel_bridge as bridge, roster as r, terrain  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal, turns, with_tape  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
SEEDS = range(10)

ACID = dict(op="energy", target="other", kind="acid", value="2d6")
FIRE_HALF = dict(op="energy", target="other", kind="fire", value="4d6", save="ref", dc=14, half=True)
SICKEN = dict(op="mod", target="other", stat="accuracy", value=-2, group="fog", until="start",
              save="fort", dc=14)


def area(rounds=3, radius=20, center="other", effects=(ACID,), **extra):
    return dict(op="area", target="other", radius=radius, rounds=rounds, center=center,
                effects=[dict(e) for e in effects], **extra)


def scene(seed, rule, hobs=([5, 0, 0], [15, 0, 0])):
    """The evoker against hobgoblins, with ``rule`` as its "Fog" ability."""
    sheets = [characters.compile_files([CONTROLS / "evoker.json"])]
    sheets[0]["rules"]["Fog"] = dict(time="main", manual=True, cost={}, effects=[rule])
    sheets[0]["card"]["policy"].append("Fog")
    people = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30)]
    for n, at in enumerate(hobs):
        sheets.append(characters.compile_files([CONTROLS / "hobgoblin-warrior.json"]))
        people.append(dict(id=f"Hob{n}", team="b", position=list(at), speed=30,
                           standard=["Longsword"], opportunity="auto"))
    state = r.start(sheets, people, seed, scoped=True)
    state["order"] = list(range(len(people)))
    for u in state["units"]:
        u["native"]["hp"] = 80
    return state


def events(logs):
    return [e for _, log in logs for e in log["events"]]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class PersistentArea(unittest.TestCase):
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
            # Key order too: the bridge restores roster's insertion order.
            self.assertEqual(json.dumps(a_), json.dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def test_pulses_each_round_on_the_casters_turn(self):
        """Cast in round 1 for three rounds: pulses in rounds 1, 2 and 3 on
        the evoker's turn, none in round 4; both hobgoblins are inside."""
        hold = [{"main": "pass"}] * 2
        plans = ([{"main": "Fog"}] + hold + [{"main": "pass"}] + hold) * 2 + [{"main": "pass"}] + hold
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, area()), plans)
                created = [e["created"] for e in events(logs) if "created" in e]
                self.assertEqual(len(created), 2)
                self.assertEqual(created[0], dict(min=[-15, -20, -20], max=[25, 20, 20], tags=[], start=1, end=3,
                                                  radius=20, owner=0,
                                                  effects=[dict(kind="acid", op="energy", target="other",
                                                                value="2d6")]))
                self.assertEqual(list(logs[0][0]["zones"][0]),
                                 ["min", "max", "tags", "start", "end", "radius", "owner", "effects"])
                pulses = [(log["round"], e["area"], e["targets"]) for _, log in logs for e in log["events"]
                          if "area" in e]
                first = [p for p in pulses if p[1] == 0]
                self.assertEqual([p[0] for p in first], [1, 2, 3])
                self.assertTrue(all(p[2] == ["Hob0", "Hob1"] for p in first))

    def test_leaving_and_entering(self):
        """A hobgoblin that walks out is spared the next pulse; one that walks
        in from outside takes it."""
        rule = area(rounds=3, radius=10)
        plans = [{"main": "Fog"}, {"main": "pass", "move": [35, 0, 0]}, {"main": "pass", "move": [8, 0, 0]},
                 {"main": "pass"}, {"main": "pass"}, {"main": "pass"}, {"main": "pass"}]
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([5, 0, 0], [30, 0, 0])), plans)
                pulses = [e["targets"] for e in events(logs) if "area" in e]
                self.assertEqual(pulses[0], ["Hob0"])
                self.assertEqual(pulses[1], ["Hob1"])

    def test_save_half_and_modifiers(self):
        """Saves ride each inner effect: half fire on a Reflex save, and a
        Fortitude-negated attack penalty."""
        rule = area(rounds=2, effects=(FIRE_HALF, SICKEN))
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule), [{"main": "Fog"}, {}, {}, {"main": "pass"}, {}, {}])
                saves = [e for e in events(logs) if e.get("save") in ("ref", "fort")]
                self.assertEqual(len(saves), 8)

    def test_centred_on_the_caster(self):
        """center "self": the sphere sits on the evoker's square and never
        affects the caster's own side."""
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, area(radius=10, center="self")),
                                   [{"main": "Fog"}, {}, {}, {"main": "pass"}])
                pulses = [e["targets"] for e in events(logs) if "area" in e]
                self.assertEqual(pulses[0], ["Hob0"])

    def test_pulse_kills(self):
        """Hobgoblins on their own 6 hit points: a pulse can drop one, the
        next pulse skips it, and the fight can end on the caster's turn start."""
        ended = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                state = scene(seed, area(rounds=4, effects=(dict(ACID, value="2d4"),)))
                for u in state["units"][1:]:
                    u["native"]["hp"] = 6
                logs = self.parity(state, [{"main": "Fog"}, {}, {}] * 4)
                ended += logs[-1][0]["winner"] == "a"
        self.assertGreater(ended, 0)

    def test_occupant_pulse(self):
        """pulse "occupant": nothing on the cast; each enemy that starts its
        own turn inside takes the effects then, until the area ends; one that
        starts outside does not."""
        rule = area(rounds=2, radius=10, pulse="occupant")
        plans = ([{"main": "Fog"}, {"main": "pass"}, {"main": "pass", "move": [10, 0, 0]}]
                 + [{"main": "pass"}] * 6)
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, rule, hobs=([5, 0, 0], [30, 0, 0])), plans)
                self.assertEqual(logs[0][0]["zones"][0]["pulse"], "occupant")
                pulses = [(log["round"], log["actor"], e["targets"]) for _, log in logs for e in log["events"]
                          if "area" in e]
                # Round 1: Hob0 (inside) at its turn start; Hob1 starts outside
                # and walks in. Round 2: both start inside. Round 3: ended.
                self.assertEqual(pulses, [(1, 1, ["Hob0"]), (2, 1, ["Hob0"]), (2, 2, ["Hob1"])])

    def test_kernel_refuses_a_malformed_area(self):
        state = with_tape(scene(1, area()), [])
        state["sheets"][0]["rules"]["Fog"]["effects"][0]["rounds"] = 0
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(copy.deepcopy(state), {"main": "Fog"})
        self.assertEqual(str(caught.exception), "area record on Fog")

    def test_out_of_range(self):
        rule = area(max_range=10)
        state = with_tape(scene(1, rule, hobs=([25, 0, 0],)), [])
        expected = refusal(r.step, copy.deepcopy(state), {"main": "Fog"})
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, copy.deepcopy(state), {"main": "Fog"})
        self.assertEqual(actual, expected)
        self.assertEqual(expected, ("illegal main action Fog (spell range or blocked path)", True))


class Validation(unittest.TestCase):
    def test_shapes(self):
        pools = {}
        a.validate_effect(area(), pools)
        a.validate_effect(area(effects=(FIRE_HALF, SICKEN), max_range=100, tags=["fog"]), pools)
        bad = [
            dict(area(), rounds=0),
            dict(area(), radius=0),
            dict(area(), target="self"),
            dict(area(), center="there"),
            dict(area(), save="ref", dc=10),
            dict(area(), effects=[]),
            dict(area(), effects=[dict(ACID, target="self")]),
            dict(area(), effects=[dict(ACID, radius=5)]),
            dict(area(), effects=[dict(op="heal", target="other", value=5)]),
            dict(area(), tags=[""]),
            dict(area(), pulse="entry"),
        ]
        for e in bad:
            with self.subTest(e=e), self.assertRaises(ValueError):
                a.validate_effect(e, pools)

    def test_zone_record(self):
        zone = dict(min=[-5, -5, -5], max=[5, 5, 5], tags=[], start=1, end=2, radius=5,
                    owner=0, effects=[ACID])
        terrain.validate([zone])
        terrain.validate([dict(zone, pulse="occupant")])
        for broken in (dict(zone, owner=-1), dict(zone, effects=[]), {k: v for k, v in zone.items() if k != "end"},
                       dict(zone, pulse="owner"), {k: v for k, v in dict(zone, pulse="occupant").items() if k != "owner"},
                       dict(zone, effects=[dict(op="heal", target="other", value=5)]),
                       dict(zone, effects=[dict(ACID, target="self")])):
            with self.subTest(zone=broken), self.assertRaises(ValueError):
                terrain.validate([broken])


if __name__ == "__main__":
    unittest.main()
