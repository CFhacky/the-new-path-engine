"""Damage reduction modifiers, on both engines.

An ``{op: "mod", stat: "dr", value: N}`` effect adds N to the unit's damage
reduction for its duration: the strike's armor step and physical ``energy``
both meet card DR plus every live ``dr`` mod. OpenTemple sums every DR entry a
critter carries, each reducing the damage by its own amount
(vendor/opentemple/Core/Systems/D20/Damage.cs:142-171 AddPhysicalDR/AddDR,
:345-360 CalcDamageModFromDR, :260-297 GetOverallDamageByType), so the mods
are untyped and add. An optional ``dr_bypass`` label names what overcomes the
mod (owner ruling 2026-12-09; tests/test_dr_bypass.py): the label is kept on
the unit's modifier record, and a strike without that property (these
Owlbears' natural attacks) meets the DR.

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
from test_native_turn import dumps, refusal  # noqa: E402

SEEDS = range(8)
SKIN = {"time": "initial", "effects": [
    {"op": "mod", "stat": "dr", "value": 10, "dr_bypass": "adamantine", "until": "encounter"}]}
WARD = {"time": "main", "effects": [
    {"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "magic", "until": "encounter"}]}
CRUSH = {"time": "main", "effects": [
    {"op": "energy", "kind": "physical", "value": "2d6", "target": "other"}]}


def strikes(log, defender):
    return [e for e in log["events"] if e.get("target") == defender and "dr_applied" in e]


class Shape(unittest.TestCase):
    def test_validation(self):
        a.validate_effect({"op": "mod", "stat": "dr", "value": 3, "until": "encounter"}, {})
        a.validate_effect({"op": "mod", "stat": "dr", "value": 3, "until": "encounter",
                           "dr_bypass": "cold iron"}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "dr", "value": -1, "until": "encounter"}, {})
        with self.assertRaisesRegex(ValueError, "invalid DR bypass label"):
            a.validate_effect({"op": "mod", "stat": "defense", "value": 1, "until": "encounter",
                               "dr_bypass": "silver"}, {})
        with self.assertRaisesRegex(ValueError, "invalid DR bypass label"):
            a.validate_effect({"op": "mod", "stat": "dr", "value": 1, "until": "encounter",
                               "dr_bypass": " "}, {})

    def test_label_is_kept_in_state(self):
        state = scene(0, owlbear({"Skin": SKIN}), owlbear(change=rename))
        mod = [m for m in state["units"][0]["mods"] if m["stat"] == "dr"]
        self.assertEqual([m["value"] for m in mod], [10])
        self.assertEqual(mod[0]["dr_bypass"], "adamantine")
        turn = r.Turn(copy.deepcopy(state))
        self.assertEqual(turn.dr(0), turn.d[0].dr + 10)
        self.assertEqual(turn.dr(1), turn.d[1].dr)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelDR(unittest.TestCase):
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

    def test_initial_dr_reduces_every_strike(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{}] * 30
                state = taped(scene(seed, owlbear({"Skin": SKIN}), owlbear(change=rename)), plans)
                for _, log in self.parity(state, plans):
                    seen += strikes(log, "Owlbear")
        hits = [e for e in seen if e.get("raw_damage_before_dr")]
        self.assertTrue(hits)
        self.assertTrue(all(e["dr_applied"] == min(10, e["raw_damage_before_dr"]) for e in hits),
                        [(e["raw_damage_before_dr"], e["dr_applied"]) for e in hits])

    def test_main_action_dr_and_physical_energy(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Ward"}, {"main": "Crush"}] + [{}] * 20
                first = owlbear({"Ward": WARD, "Crush": CRUSH})
                second = owlbear({"Ward": WARD, "Crush": CRUSH}, change=rename)
                state = taped(scene(seed, first, second), plans)
                played = self.parity(state, plans)
                self.assertEqual([m["stat"] for m in played[0][0]["units"][0]["mods"]], ["dr"])

    def test_negative_dr_refused_alike(self):
        # A state whose card DR plus "dr" mods is negative (validated rules
        # cannot write one) is refused by both engines at the first armor
        # step: transitions.rs ArmorDamage and fused_round.armor_damage. The
        # reference plays without the kernel's transitions behind it.
        state = taped(scene(0, owlbear(), owlbear(change=rename)), [{}] * 30)
        for unit in state["units"]:
            unit["mods"].append(dict(stat="dr", value=-50, group="x", until="encounter", expiry=0))

        def play(step):
            s, logs = copy.deepcopy(state), []
            for _ in range(30):
                reason = refusal(step, copy.deepcopy(s), {})
                if reason[0] is not None:
                    return logs, reason
                s, log = step(s, {})
                logs.append(dumps(log))
            return logs, None

        ref = play(r.step)
        with bridge.native(self.exe, "replay"):
            kern = play(bridge.turn)
        self.assertEqual(ref, kern)
        self.assertEqual(ref[1], ("invalid armor damage", True))


if __name__ == "__main__":
    unittest.main()
