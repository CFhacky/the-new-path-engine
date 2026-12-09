"""DR bypass and GURPS armor divisors, on both engines (owner ruling
2026-12-09, "each system's own rule"; abilities DR_BYPASS).

D&D 3.5: a DR's label ("silver or magic", "cold iron and good", "—") names
what overcomes it; a strike whose properties (its profile's "overcomes", the
wielder's "overcome.<p>" modifiers, its enhancement: +1 magic, +3 cold iron
and silver, +4 adamantine, +5 every alignment, +6 epic) satisfy one
alternative ignores that DR. The card's own DR takes the card's
"dr_bypass"; each "dr" modifier its own. GURPS: "armor_divisor" divides the
DR the strike meets (Basic Set p. B378), and a fractional one multiplies it.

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

SEEDS = range(6)


def skin(value, label):
    return {"time": "initial", "effects": [
        {"op": "mod", "stat": "dr", "value": value, "dr_bypass": label, "until": "encounter"}]}


def strikes_with(**fields):
    """A card change: every profile of the card gains these fields."""
    def change(card):
        rename(card)
        for rule in card["abilities"].values():
            for e in rule["effects"]:
                if e.get("op") == "profile":
                    e.update(copy.deepcopy(fields))
    return change


def hits(log, defender):
    return [e for e in log["events"] if e.get("target") == defender and e.get("raw_damage_before_dr")]


class Labels(unittest.TestCase):
    def test_grammar(self):
        self.assertEqual(a.dr_label("silver or magic"), (("silver",), ("magic",)))
        self.assertEqual(a.dr_label("Cold Iron and good"), (("cold_iron", "good"),))
        self.assertEqual(a.dr_label("—"), ())
        self.assertEqual(a.dr_label("-"), ())
        with self.assertRaisesRegex(ValueError, "unknown DR bypass"):
            a.dr_label("psionics")
        self.assertTrue(a.dr_overcome("silver or magic", ["magic"]))
        self.assertFalse(a.dr_overcome("cold iron and good", ["cold_iron"]))
        self.assertTrue(a.dr_overcome("cold iron and good", ["cold_iron", "good"]))
        self.assertFalse(a.dr_overcome("—", list(a.DR_PROPERTIES)))

    def test_enhancement_ladder(self):
        props = lambda n: a.strike_properties({"enhancement": n}, [])  # noqa: E731
        self.assertEqual(props(0), [])
        self.assertEqual(props(1), ["magic"])
        self.assertEqual(props(3), ["cold_iron", "magic", "silver"])
        self.assertIn("adamantine", props(4))
        self.assertTrue({"good", "evil", "lawful", "chaotic"} <= set(props(5)))
        self.assertIn("epic", props(6))
        mods = [dict(stat="overcome.good", value=1, group="g", until="end", expiry=3),
                dict(stat="enhancement", value=2, bonus="enhancement", group="e", until="end", expiry=3)]
        self.assertEqual(a.strike_properties({"overcomes": ["slashing"]}, mods),
                         ["good", "magic", "slashing"])

    def test_divisor(self):
        self.assertEqual(a.divide_dr(7, 2), 3)
        self.assertEqual(a.divide_dr(7, 3), 2)
        self.assertEqual(a.divide_dr(0, 2), 0)
        self.assertEqual(a.divide_dr(3, 0.5), 6)
        self.assertEqual(a.divide_dr(0, 0.2), 5)
        self.assertEqual(a.divide_dr(4, None), 4)

    def test_validation(self):
        a.validate_effect({"op": "profile", "accuracy": 3, "dice": "1d6", "overcomes": ["silver", "good"],
                           "enhancement": 2, "armor_divisor": 2}, {})
        a.validate_effect({"op": "profile", "accuracy": 3, "dice": "1d6", "armor_divisor": 0.5}, {})
        a.validate_effect({"op": "mod", "stat": "overcome.cold_iron", "value": 1, "until": "end"}, {})
        for bad in ({"overcomes": ["mithral"]}, {"armor_divisor": 4}, {"armor_divisor": 2.0},
                    {"enhancement": -1}):
            with self.assertRaises(ValueError):
                a.validate_effect(dict({"op": "profile", "accuracy": 3, "dice": "1d6"}, **bad), {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "overcome.psionics", "value": 1, "until": "end"}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "dr", "value": 5, "dr_bypass": "glass",
                               "until": "end"}, {})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelBypass(unittest.TestCase):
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

    def play(self, first, second, plans=None):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plan = plans or [{}] * 30
                state = taped(scene(seed, first, second), plan)
                for _, log in self.parity(state, plan):
                    seen += hits(log, "Owlbear")
        self.assertTrue(seen)
        return seen

    def test_matching_property_ignores_the_dr(self):
        seen = self.play(owlbear({"Skin": skin(10, "silver or magic")}),
                         owlbear(change=strikes_with(overcomes=["silver"])))
        self.assertTrue(all(e["dr_applied"] == 0 for e in seen))
        self.assertTrue(all(e["dr_overcome"] == [{"dr": 10, "bypass": "silver or magic"}] for e in seen))

    def test_other_property_meets_the_dr(self):
        seen = self.play(owlbear({"Skin": skin(10, "cold iron and good")}),
                         owlbear(change=strikes_with(overcomes=["cold_iron"])))
        self.assertTrue(all(e["dr_applied"] == min(10, e["raw_damage_before_dr"]) for e in seen))
        self.assertFalse(any("dr_overcome" in e for e in seen))

    def test_enhancement_and_card_label(self):
        def guarded(card):
            card["dr"], card["dr_bypass"] = 5, "adamantine"
        seen = self.play(owlbear(change=guarded),
                         owlbear(change=strikes_with(enhancement=4)))
        self.assertTrue(all(e["dr_applied"] == 0 and e["dr_overcome"] == [{"dr": 5, "bypass": "adamantine"}]
                            for e in seen))

    def test_aligned_by_modifier(self):
        align = {"time": "main", "effects": [
            {"op": "mod", "stat": "overcome.good", "value": 1, "until": "encounter", "group": "align"}]}
        plans = [{}, {"main": "Align"}] + [{}] * 30

        def change(card):
            rename(card)
            card["abilities"]["Align"] = align
        seen = self.play(owlbear({"Skin": skin(10, "good")}), owlbear(change=change), plans)
        self.assertTrue(any(e.get("dr_overcome") for e in seen))

    def test_armor_divisor(self):
        def tough(card):
            card["dr"] = 6
        seen = self.play(owlbear(change=tough), owlbear(change=strikes_with(armor_divisor=2)))
        self.assertTrue(all(e["dr_applied"] == min(3, e["raw_damage_before_dr"])
                            and e["armor_divisor"] == 2 for e in seen))
        seen = self.play(owlbear(), owlbear(change=strikes_with(armor_divisor=0.5)))
        self.assertTrue(all(e["dr_applied"] == min(2, e["raw_damage_before_dr"]) for e in seen))


if __name__ == "__main__":
    unittest.main()
