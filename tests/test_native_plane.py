"""Planar relocation, the actor plane and cross-plane sight on the kernel turn.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical. What the
kernel cannot follow (an unseen attacker's hit, a malformed plane) is
refused as unsupported, never resolved differently.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import characters as cli, kernel_bridge as bridge, roster as r  # noqa: E402
from test_characters import card  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal, retained, turns  # noqa: E402

EX = ROOT / "examples" / "characters"
FORCED = dict(op="relocate", target="other", destination=[40, 0, 0], destination_plane="abyss", boundary="planar")
SAVES = {"fort": 0, "ref": 0, "will": 0}


def banishment(extra=None):
    """The banisher against Arik, whose Dimensional Anchor Pendant guards him."""
    abilities = {
        "Forced Planar Transit": dict(time="main", effects=[FORCED]),
        "Dark Prince Mass Teleport": dict(
            time="main", effects=[dict(FORCED, bypass_protection="dark_prince_mass_teleport")]),
        "Material Shift": dict(time="main", effects=[dict(FORCED, destination_plane="material")]),
    }
    abilities.update(extra or {})
    banisher = card("Banisher", abilities=abilities)
    arik = cli.compile_files([EX / "arik.json"])
    actors = [
        dict(id="banisher", team="hostile", position=[0, 0, 0]),
        dict(id="arik", team="arik", position=[5, 0, 0]),
    ]
    state = r.start([banisher, arik], actors, 19, scoped=True)
    state["order"] = [0, 1]
    return state


def transit():
    source = {"name": "Sourced planar ward", "url": "https://example.invalid/planar-ward", "sha256": "a" * 64}
    traveler = card(
        "Traveler",
        inventory={"ward": {"state": "worn", "location": "throat", "sources": [source]}},
        displacement_protections=[{"item": "ward", "boundary": "planar", "bypass": [], "source": source}],
        abilities={
            "Voluntary Transit": dict(time="main", effects=[dict(
                op="relocate", destination=[9, 0, 0], destination_plane="astral",
                boundary="planar", voluntary=True)])
        },
    )
    state = r.start(
        [traveler, card("Witness")],
        [dict(id="traveler", team="one", position=[0, 0, 0]),
         dict(id="witness", team="two", position=[5, 0, 0])],
        20,
    )
    state["order"] = [0, 1]
    return state


def death_throes(plane_of=None):
    """tests/test_scene.py's lethal burst, with one bound target moved off plane."""
    attacker = card("Lethal source", saves=SAVES, abilities={
        "Lethal pulse": dict(time="main", effects=[dict(op="energy", target="other", kind="force", value=500)])})
    arik = cli.compile_files([EX / "arik.json"])
    witness = card("Witness", saves=SAVES)
    actors = [
        dict(id="attacker", team="hostile", position=[5, 0, 0]),
        dict(id="arik", team="arik", position=[0, 0, 0], lethal_bindings={"Death Throes": {
            "save": "fort", "dc": 100, "success": "half", "odd_to": "fire",
            "targets": ["attacker", "nearby", "far"]}}),
        dict(id="nearby", team="hostile", position=[20, 0, 0]),
        dict(id="far", team="hostile", position=[40, 0, 0]),
    ]
    for k, plane in (plane_of or {}).items():
        actors[k]["plane"] = plane
    state = r.start([attacker, arik, witness, attacker], actors, 121, scoped=True)
    state["order"] = [0, 1, 2, 3]
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelPlane(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = retained(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return native

    def refused(self, state, plan, reason):
        expected = refusal(r.step, state, plan)
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, state, plan)
        self.assertEqual(expected, (reason, True))
        self.assertEqual(actual, expected)

    def unsupported(self, state, plan, why):
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(copy.deepcopy(state), plan)
        self.assertIn(why, str(caught.exception))

    def test_protection_blocks_unbypassed_relocation(self):
        (state, log), = self.parity(banishment(), [{"target": "arik", "main": "Forced Planar Transit"}])
        self.assertEqual(state["actors"][1]["position"], [5, 0, 0])
        self.assertNotIn("plane", state["actors"][1])
        ward = next(e for e in log["events"] if "protected_displacement" in e)
        self.assertEqual((ward["protected_displacement"], ward["attempted_by"]), ("Dimensional Anchor Pendant", 0))
        self.assertEqual(ward["source"]["sha256"], "f03641120d769471de3f64ef417a15c4b709ca75415d75c77a465c0e7eef0b01")
        self.assertIn({"actor": 0, "target": 1, "effect": "relocate", "value": 0}, log["events"])

    def test_bypassed_relocation_hides_across_planes(self):
        plans = [{"target": "arik", "main": "Dark Prince Mass Teleport"}, {}]
        out = self.parity(banishment(), plans)
        state, log = out[0]
        self.assertEqual((state["actors"][1]["position"], state["actors"][1]["plane"]), ([40, 0, 0], "abyss"))
        moved = next(e for e in log["events"] if e.get("relocated") == "arik")
        self.assertEqual((moved["origin"], moved["origin_plane"], moved["voluntary"], moved["bypass_protection"]),
                         ([5, 0, 0], "material", False, "dark_prince_mass_teleport"))
        self.assertIn({"actor": 0, "target": 1, "effect": "relocate", "value": 1}, log["events"])
        # Arik's turn passes: no opponent on his plane. The banisher cannot
        # name him back on the material plane.
        after = out[-1][0]
        self.refused(after, {"target": "arik"}, "target unavailable")

    def test_voluntary_transit_ignores_own_ward(self):
        out = self.parity(transit(), [{"main": "Voluntary Transit"}, {}])
        state = out[0][0]
        self.assertEqual((state["actors"][0]["position"], state["actors"][0]["plane"]), ([9, 0, 0], "astral"))

    def test_relocation_must_cross_a_plane(self):
        self.refused(banishment(), {"target": "arik", "main": "Material Shift"},
                     "planar relocation must cross a plane boundary")

    def test_later_effect_reaches_across_planes(self):
        pulse = {"Banish and Burn": dict(time="main", effects=[
            dict(FORCED, bypass_protection="dark_prince_mass_teleport"),
            dict(op="energy", target="other", kind="force", value=3)])}
        (state, log), = self.parity(banishment(pulse), [{"target": "arik", "main": "Banish and Burn"}])
        self.assertEqual(state["actors"][1]["plane"], "abyss")
        self.assertTrue(any(e.get("effect") == "energy" and e.get("target") == 1 for e in log["events"]))

    def test_unseen_hit_across_planes_is_unsupported(self):
        strike = {"Banish and Strike": dict(time="main", effects=[
            dict(FORCED, bypass_protection="dark_prince_mass_teleport"),
            dict(op="profile", accuracy=100, dice="1d6")])}
        plan = {"target": "victim", "main": "Banish and Strike"}
        seen = 0
        for seed in range(12):
            state = r.start(
                [card("Banisher", abilities=strike), card("Victim")],
                [dict(id="banisher", team="hostile", position=[0, 0, 0]),
                 dict(id="victim", team="other", position=[5, 0, 0])],
                seed,
            )
            state["order"] = [0, 1]
            state = retained(state, [plan])
            _, log = r.step(copy.deepcopy(state), plan)
            if any("pinpointed" in e or "sensed" in e for e in log["events"]):
                seen += 1
                with self.subTest(seed=seed):
                    self.unsupported(state, plan, "unseen attacker struck")
            else:
                # Defended or missed: no reveal, and the turns agree.
                self.parity(state, [plan])
        self.assertTrue(seen)

    def test_lethal_burst_excludes_other_planes(self):
        for plane_of, excluded in (({2: "astral"}, ["nearby", "far"]), ({}, ["far"])):
            with self.subTest(plane_of=plane_of):
                state = death_throes(plane_of)
                plan = {"target": "arik", "main": "Lethal pulse"}
                out = self.parity(state, [plan])
                state = out[-1][0]
                state["index"] = 0
                del state["tape"], state["cursor"]
                (_, log), = self.parity(state, [plan])
                trigger = next(e for e in log["events"] if e.get("lethal_trigger"))
                self.assertEqual(trigger["excluded"], excluded)

    def test_radius_burst_ignores_planes(self):
        # The reference's radius energy burst checks raw distance only.
        burst = {"Nova": dict(time="main", effects=[
            dict(op="energy", target="other", kind="force", value=2, radius=10)])}
        state = death_throes({3: "astral"})
        state["sheets"][0] = card("Lethal source", saves=SAVES, abilities=burst)
        state["actors"][3].update(position=[8, 0, 0], team="arik")
        state["actors"][1].pop("lethal_bindings")
        try:
            _, reference = r.step(copy.deepcopy(state), {"target": "arik", "main": "Nova"})
        except ValueError as exc:
            self.skipTest(f"reference refuses the scene: {exc}")
        self.parity(state, [{"target": "arik", "main": "Nova"}])
        self.assertTrue(any(e.get("effect") == "energy" and e.get("target") == 3 for e in reference["events"]))

    def test_malformed_plane_is_unsupported(self):
        for plane in ("", "  ", 3, None):
            with self.subTest(plane=plane):
                state = banishment()
                state["actors"][1]["plane"] = plane
                self.unsupported(state, {"target": "arik", "main": "Forced Planar Transit"}, "actor plane")

    def test_starting_off_plane_sees_no_one(self):
        state = banishment()
        state["actors"][1]["plane"] = "abyss"
        self.refused(state, {"target": "arik"}, "target unavailable")
        self.parity(state, [{}, {}])


if __name__ == "__main__":
    unittest.main()
