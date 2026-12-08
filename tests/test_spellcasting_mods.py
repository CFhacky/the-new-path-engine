"""Spellcasting modifiers, empowered dice and ability damage on both engines.

* A spell's effects carry ``"spell": [tags]``. The caster's ``spell_dc``
  modifiers add to their save DC and ``spell_penetration`` modifiers to the
  caster level check against spell resistance; ``<stat>.<tag>`` applies only
  to effects with that tag (migration/SPELLCASTING.md).
* ``"empower": true`` on an energy, heal or mod effect adds half the rolled
  dice, not the flat bonus (PRC8 PRCMaximizeOrEmpower).
* A ``mod`` value of ``"-NdS+K"`` rolls and lowers the stat by the total:
  ability damage and drain.

Each scene plays D35E owlbears through ``roster.step`` and the kernel turn on
one retained tape and compares logs and states.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, fused_round as f, kernel_bridge as bridge  # noqa: E402
from test_ability_scores import owlbear, rename, scene, taped  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps  # noqa: E402

SEEDS = range(8)
TAGS = ["arcane", "evocation", "fire"]
FOCUS = {"time": "initial", "effects": [
    {"op": "mod", "stat": "spell_dc", "value": 1, "group": "focus", "until": "encounter"},
    {"op": "mod", "stat": "spell_dc.evocation", "value": 1, "group": "focus.evo", "until": "encounter"},
    {"op": "mod", "stat": "spell_penetration", "value": 2, "group": "pen", "until": "encounter"},
    {"op": "mod", "stat": "spell_penetration.fire", "value": 2, "group": "pen.fire", "until": "encounter"},
    {"op": "mod", "stat": "spell_dc.cold", "value": 5, "group": "unrelated", "until": "encounter"}]}
BLAST = {"time": "main", "effects": [
    {"op": "energy", "target": "other", "kind": "fire", "value": "3d6+2", "empower": True,
     "save": "ref", "dc": 14, "half": True, "sr": True, "cl": 5, "spell": TAGS}]}
PLAIN = {"time": "main", "effects": [
    {"op": "energy", "target": "other", "kind": "fire", "value": "3d6+2",
     "save": "ref", "dc": 14, "half": True, "sr": True, "cl": 5}]}
CONE = {"time": "main", "effects": [
    {"op": "energy", "target": "other", "kind": "cold", "value": "4d6", "empower": True, "cone": 30,
     "save": "ref", "dc": 15, "half": True, "spell": ["arcane", "evocation", "cold"]}]}
BOTH = {"time": "main", "effects": [
    {"op": "energy", "target": "other", "kind": "fire", "value": "3d6+2", "empower": True,
     "maximize": True}]}
WEAKEN = {"time": "main", "effects": [
    {"op": "mod", "target": "other", "stat": "str", "value": "-1d6+1", "stack": True, "group": "ray",
     "bonus": "penalty", "until": "encounter", "save": "fort", "dc": 12, "spell": ["arcane", "necromancy"]}]}


def resistant(card):
    rename(card)
    card["sr"] = 17


class Validation(unittest.TestCase):
    def test_stats_and_tags(self):
        for stat in ("spell_dc", "spell_penetration", "spell_dc.evocation", "spell_penetration.fire",
                     "spell_dc.compulsion", "spell_dc.psionic"):
            self.assertTrue(a.modifier_stat(stat), stat)
        for stat in ("spell_dc.fireball", "spell_level", "spell_penetration.*"):
            self.assertFalse(a.modifier_stat(stat), stat)
        a.validate_effect(BLAST["effects"][0], {})
        with self.assertRaisesRegex(ValueError, "invalid spell tags"):
            a.validate_effect(dict(BLAST["effects"][0], spell=["fireball"]), {})
        with self.assertRaisesRegex(ValueError, "empower requires a dice value"):
            a.validate_effect(dict(BLAST["effects"][0], value=7), {})
        a.validate_effect(WEAKEN["effects"][0], {})
        with self.assertRaisesRegex(ValueError, "invalid dice"):
            a.validate_effect(dict(PLAIN["effects"][0], value="-1d6"), {})
        with self.assertRaisesRegex(ValueError, "half of a negative dice value"):
            a.validate_effect(dict(WEAKEN["effects"][0], half=True), {})

    def test_empower_adds_half_the_dice(self):
        with f.seeded(3):
            rolls = f.roll_dice_expr("3d6+2")[1]
        with f.seeded(3):
            self.assertEqual(a.effect_value({"value": "3d6+2", "empower": True}),
                             sum(rolls) + sum(rolls) // 2 + 2)
        with f.seeded(3):
            self.assertEqual(a.effect_value({"value": "-3d6+2"}), -(sum(rolls) + 2))
        # Maximized and empowered: the maximum plus half the rolled dice.
        with f.seeded(3):
            self.assertEqual(a.effect_value(BOTH["effects"][0]), 18 + sum(rolls) // 2 + 2)
        with self.assertRaisesRegex(ValueError, "without empower"):
            a.validate_effect(dict(PLAIN["effects"][0], maximize=True), {})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSpellcasting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        import roster as r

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

    def play(self, seed, first, second, opening):
        plans = [{"main": opening}, {}]
        state = taped(scene(seed, first, second), plans)
        return [e for _, log in self.parity(state, plans) for e in log["events"]]

    def test_dc_and_penetration_follow_tags(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                events = self.play(seed, owlbear({"Focus": FOCUS, "Blast": BLAST}),
                                   owlbear(change=resistant), "Blast")
                sr = [e for e in events if "sr" in e]
                self.assertEqual([(e["cl"], e["penetration"]) for e in sr], [(5, 4)])
                saves = [e for e in events if e.get("dc")]
                self.assertTrue(all(e["dc"] == 16 for e in saves), saves)
                plain = self.play(seed, owlbear({"Focus": FOCUS, "Plain": PLAIN}),
                                  owlbear(change=resistant), "Plain")
                self.assertTrue(all("penetration" not in e for e in plain))
                self.assertTrue(all(e["dc"] == 14 for e in plain if e.get("dc")))

    def test_empowered_cone(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                events = self.play(seed, owlbear({"Cone": CONE}), owlbear(change=rename), "Cone")
                cone = [e for e in events if "cone" in e]
                self.assertEqual(len(cone), 1)
                self.assertTrue(4 + 2 <= cone[0]["damage_roll"] <= 24 + 12)

    def test_maximized_empowered_bolt(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                events = self.play(seed, owlbear({"Both": BOTH}), owlbear(change=rename), "Both")
                hits = [e for e in events if e.get("effect") == "energy"]
                self.assertEqual(len(hits), 1)
                self.assertTrue(18 + 1 + 2 <= hits[0]["value"] <= 18 + 9 + 2, hits)

    def test_ability_damage(self):
        lowered = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                events = self.play(seed, owlbear({"Weaken": WEAKEN}), owlbear(change=rename), "Weaken")
                applied = [e for e in events if e.get("effect") == "mod"]
                for e in applied:
                    self.assertTrue(-7 <= e["value"] <= 0, e)
                    lowered += 1
        self.assertGreater(lowered, 0)


if __name__ == "__main__":
    unittest.main()
