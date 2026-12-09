"""Ability damage and drain (abilities ABILITY_DAMAGE) on both engines.

``{op: "mod", stat: <ability>, value: <negative>, ability_damage: true,
stack: true, until: "encounter"}`` lowers a score and never below 0 (SRD 3.5
"Ability Score Loss"). A score at 0 under ability damage leaves the creature
helpless; Constitution 0 is death. A score the card lists as a nonability
takes no damage; any other missing score is refused.

Each scene plays D35E owlbears (Str 21, Dex 12, Con 21, Int 2, Wis 12,
Cha 10) through ``roster.step`` and the kernel turn on one retained tape and
compares logs and states. No book text is needed.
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


def damage(stat, value, **extra):
    return {"time": "main", "effects": [dict(
        op="mod", target="other", stat=stat, value=value, ability_damage=True, stack=True,
        until="encounter", group="drain." + stat, **extra)]}


def nonability_con(card):
    rename(card)
    del card["attributes"]["con"]
    card.setdefault("omitted", []).append("no Con score (nonability)")


def no_con(card):
    rename(card)
    del card["attributes"]["con"]


class Validation(unittest.TestCase):
    def test_shape(self):
        for rule in (damage("str", "-1d6"), damage("con", -2), damage("int", "-1d4+1", save="fort", dc=14),
                     damage("str", -4, save="fort", dc=14, half=True)):
            a.validate_effect(rule["effects"][0], {})
        good = damage("str", "-1d6")["effects"][0]
        for bad in (dict(good, stat="ac"), dict(good, stat="str_set"), dict(good, value=2),
                    dict(good, value="1d6"), dict(good, stack=False), dict(good, until="start"),
                    dict(good, bonus="penalty"), dict(good, ability_damage=1),
                    dict(good, value=-3, half=True, save="fort", dc=12),
                    dict(good, half=True, save="fort", dc=12)):
            with self.assertRaises(ValueError, msg=bad):
                a.validate_effect(bad, {})

    def test_zero_scores_and_nonability(self):
        card = {"attributes": {"str": 3, "con": 5}, "omitted": ["no Int score (nonability)"]}
        mods = [dict(stat="str", value=-3, group="x", until="encounter", expiry=0, damage=True),
                dict(stat="con", value=-5, group="y", until="encounter", expiry=0)]
        # Only ability damage counts: the Constitution penalty is not damage.
        self.assertEqual(a.zero_scores(card, mods), ["str"])
        self.assertTrue(a.nonability(card, "int"))
        self.assertFalse(a.nonability(card, "wis"))
        self.assertFalse(a.nonability(card, "str"))


class Reference(unittest.TestCase):
    def test_strength_zero_is_helpless_and_damage_stops_at_zero(self):
        state = scene(3, owlbear({"Drain": damage("str", -30)}), owlbear(change=rename))
        after, log = r.step(state, {"main": "Drain"})
        mod = after["units"][1]["mods"][-1]
        self.assertEqual((mod["stat"], mod["value"], mod["damage"]), ("str", -21, True))
        self.assertIn(dict(actor=0, target=1, ability_zero="str"), log["events"])
        turn = r.Turn(copy.deepcopy(after))
        self.assertTrue(turn.helpless(1))
        self.assertTrue(turn.alive(1))

    def test_constitution_zero_is_death(self):
        state = scene(3, owlbear({"Drain": damage("con", -30)}), owlbear(change=rename))
        after, log = r.step(state, {"main": "Drain"})
        self.assertIn(dict(actor=0, target=1, ability_zero="con"), log["events"])
        self.assertEqual(after["winner"], "a")

    def test_nonability_takes_none_and_missing_score_is_refused(self):
        state = scene(3, owlbear({"Drain": damage("con", -30)}), owlbear(change=nonability_con))
        after, log = r.step(state, {"main": "Drain"})
        self.assertIn(dict(actor=0, target=1, ability_damage="con", immune="nonability"), log["events"])
        self.assertIsNone(after["winner"])
        state = scene(3, owlbear({"Drain": damage("con", -30)}), owlbear(change=no_con))
        with self.assertRaisesRegex(ValueError, "missing base score"):
            r.step(state, {"main": "Drain"})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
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

    def play(self, seed, rule, change=rename, plans=None):
        plans = plans or [{"main": "Drain"}] + [{}] * 30
        state = taped(scene(seed, owlbear({"Drain": rule}), owlbear(change=change)), plans)
        return self.parity(state, plans)

    def test_rolled_damage_matches(self):
        zero = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, damage("int", "-1d4"),
                                   plans=[{"main": "Drain"}, {}, {"main": "Drain"}] + [{}] * 30)
                zero += any(e.get("ability_zero") == "int" for _, log in played for e in log["events"])
        self.assertGreater(zero, 0)

    def test_strength_zero_and_constitution_death_match(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, damage("str", -30))
                self.assertEqual(played[0][0]["units"][1]["mods"][-1]["value"], -21)
                played = self.play(seed, damage("con", "-10d6"))
                self.assertEqual(played[0][0]["winner"], "a")

    def test_saved_half_matches(self):
        seen = set()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                played = self.play(seed, damage("str", -4, save="fort", dc=14, half=True))
                seen.add(played[0][0]["units"][1]["mods"][-1]["value"])
        self.assertEqual(seen, {-4, -2})

    def test_nonability_and_refusal_match(self):
        played = self.play(2, damage("con", -30), change=nonability_con)
        self.assertTrue(any(e.get("immune") == "nonability" for e in played[0][1]["events"]))
        state = scene(2, owlbear({"Drain": damage("con", -30)}), owlbear(change=no_con))
        with bridge.native(self.exe, "replay"):
            with self.assertRaisesRegex(ValueError, "missing base score"):
                bridge.turn(taped(state, []), {"main": "Drain"})


if __name__ == "__main__":
    unittest.main()
