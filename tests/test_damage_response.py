"""Damage kinds and responses (abilities DAMAGE_RESPONSE), on both engines.

A weapon profile's base packet may carry the 5e kinds necrotic, radiant,
poison and psychic as well as the energies ("damage_kind"). An
``{op: "mod", stat: "<response>.<kind>", value: 1}`` effect changes how its
holder takes typed damage of one kind: ``immune`` blocks it, ``halve`` halves
it (rounded down, after numeric resistance) and ``vulnerable`` doubles it
(after halving). It acts on an ``energy`` effect, a weapon's riders and a
typed base packet alike.

Each scene plays two D35E bestiary Owlbears through ``roster.step`` and the
kernel turn on one retained tape and compares logs and states.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, kernel_bridge as bridge, roster as r  # noqa: E402
from test_ability_scores import owlbear, rename, scene, taped  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps  # noqa: E402

SEEDS = range(8)


def ward(stat):
    return {"time": "initial", "effects": [
        {"op": "mod", "stat": stat, "value": 1, "group": stat, "until": "encounter"}]}


BOLT = {"time": "main", "effects": [
    {"op": "energy", "kind": "fire", "value": "3d6", "target": "other"}]}


def typed(kind, riders=None):
    def change(card):
        rename(card)
        for rule in card["abilities"].values():
            for e in rule["effects"]:
                if e.get("op") == "profile":
                    if kind:
                        e["damage_kind"] = kind
                    if riders:
                        e["riders"] = [dict(kind=riders, value="1d6")]
    return change


class Shape(unittest.TestCase):
    def test_validation(self):
        for response in a.DAMAGE_RESPONSES:
            for kind in a.TYPED_KINDS:
                a.validate_effect({"op": "mod", "stat": f"{response}.{kind}", "value": 1,
                                   "until": "encounter"}, {})
        with self.assertRaisesRegex(ValueError, "unknown modifier"):
            a.validate_effect({"op": "mod", "stat": "halve.physical", "value": 1}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "halve.fire", "value": 2}, {})
        for kind in ("necrotic", "radiant", "poison", "psychic"):
            a.validate_effect({"op": "profile", "accuracy": 5, "dice": "1d8",
                               "damage_kind": kind}, {})
        with self.assertRaisesRegex(ValueError, "attack damage type"):
            a.validate_effect({"op": "profile", "accuracy": 5, "dice": "1d8",
                               "damage_kind": "slashing"}, {})

    def test_responses(self):
        state = scene(0, owlbear({"Halve": ward("halve.fire"), "Vuln": ward("vulnerable.fire"),
                                  "Immune": ward("immune.cold")}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        self.assertEqual(turn.resistance(0, "cold"), "immune")
        self.assertEqual(turn.resistance(0, "fire"), 0)
        self.assertEqual(turn.respond(0, "fire", 7), 6)  # 7 // 2 = 3, doubled
        self.assertEqual(turn.respond(0, "acid", 7), 7)
        self.assertEqual(turn.respond(1, "fire", 7), 7)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelResponse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        a_, b, out = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a_["winner"] is not None:
                    break
                a_, la = r.step(a_, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b))
                out.append((a_, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return out

    def test_energy_halved(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Bolt"}] * 8 + [{}] * 10
                first = owlbear({"Halve": ward("halve.fire"), "Bolt": BOLT})
                second = owlbear({"Bolt": BOLT}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    seen += [e["value"] for e in log["events"]
                             if e.get("effect") == "energy" and e["target"] == 0]
        # 3d6 fire halved is at most 9.
        self.assertTrue(seen)
        self.assertLessEqual(max(seen), 9)

    def test_typed_base_packet(self):
        packets = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{}] * 30
                state = taped(scene(seed, owlbear({"Vuln": ward("vulnerable.necrotic")}),
                                    owlbear(change=typed("necrotic"))), plans)
                for _, log in self.parity(state, plans):
                    for e in log["events"]:
                        if e.get("target") == "Owlbear" and "base_packet" in e:
                            packets.append(e["base_packet"])
        self.assertTrue(packets)
        self.assertTrue(all(p["kind"] == "necrotic" and p["applied"] == 2 * p["raw"]
                            for p in packets), packets)

    def test_riders_immune(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{}] * 30
                state = taped(scene(seed, owlbear({"Immune": ward("immune.radiant")}),
                                    owlbear(change=typed(None, "radiant"))), plans)
                for _, log in self.parity(state, plans):
                    for e in log["events"]:
                        if e.get("target") == "Owlbear":
                            seen += e.get("riders", [])
        self.assertTrue(seen)
        self.assertTrue(all(x["applied"] == 0 for x in seen), seen)


if __name__ == "__main__":
    unittest.main()
