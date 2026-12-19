"""WFRP 2e / 40K Roleplay characteristic modifiers, on both engines.

``{op: "mod", stat: "char.<k>", value: N}`` adds N to the d100
characteristic k (WS, BS, S, T, Ag, Int, WP, Fel) of a card that carries
``characteristics``; ``char.sb`` / ``char.tb`` add to the Strength or
Toughness Bonus itself. The bonus is the tens digit (vendor/deathwatch-
foundry/src/packs-source/enemies/chaos/apostate-paragon.json:134). The card
carries fused totals, so a profile marked ``sb_damage`` moves by the change
of the Strength Bonus and the card's DR by the change of the Toughness Bonus
(Wounds are lost after "deductions for Toughness Bonus or Armour Points").

Each scene plays D35E bestiary Owlbears given WFRP characteristics through
``roster.step`` and the kernel turn on one retained tape and compares logs
and states. No book text is read: the rules here are written by hand.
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
GORE = {"time": "main", "effects": [
    {"op": "profile", "accuracy": 5, "dice": "1d10", "bonus": 3, "multiplier": 1, "sb_damage": True}]}
STRONG = {"time": "initial", "effects": [
    {"op": "mod", "stat": "char.s", "value": 7, "group": "Strong: s", "until": "encounter"}]}
TOUGH = {"time": "initial", "effects": [
    {"op": "mod", "stat": "char.tb", "value": 1, "until": "encounter"}]}
WITHER = {"time": "main", "effects": [
    {"op": "mod", "stat": "char.t", "value": -15, "target": "other", "until": "encounter"}]}
SAP = {"time": "main", "effects": [
    {"op": "mod", "stat": "char.t", "value": -10, "target": "other", "until": "start", "turns": 1}]}


def wfrp(dr=6, **characteristics):
    """A card change: WFRP characteristics (S 38, T 41 unless given) and a DR
    that holds the Toughness Bonus and Armour Points."""
    def change(card):
        card["characteristics"] = dict(s=38, t=41, **characteristics)
        card["dr"] = dr
    return change


def no_sb(card):
    """The bestiary's d20 attacks say they add no Strength Bonus."""
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            if e["op"] == "profile" and "sb_damage" not in e:
                e["sb_damage"] = False


def both(*changes):
    def change(card):
        for c in changes:
            c(card)
    return change


class Derivation(unittest.TestCase):
    def test_bonus_is_the_tens_digit(self):
        card = {"characteristics": {"s": 38, "t": 41}}
        mod = lambda stat, value: dict(stat=stat, value=value, group=stat, until="encounter", expiry=1)  # noqa: E731
        self.assertEqual(a.characteristic_bonus_delta(card, [], "s"), 0)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.s", 1)], "s"), 0)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.s", 2)], "s"), 1)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.t", -2)], "t"), -1)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.tb", 2), mod("char.t", 9)], "t"), 3)
        # WS, BS, Ag, Int, WP and Fel move no derived value.
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.ws", 30)], "s"), 0)
        with self.assertRaisesRegex(ValueError, "missing base characteristic"):
            a.characteristic_bonus_delta({}, [mod("char.sb", 1)], "s")
        # Neither a characteristic nor its bonus goes below 0: T 15 less 20
        # is refused, not given a Toughness Bonus of -1.
        low = {"characteristics": {"t": 15}}
        self.assertEqual(a.characteristic_bonus_delta(low, [mod("char.t", -15)], "t"), -1)
        for mods in ([mod("char.t", -20)], [mod("char.tb", -2)]):
            with self.assertRaisesRegex(ValueError, "characteristic below 0"):
                a.characteristic_bonus_delta(low, mods, "t")

    def test_unnatural_multiplier_moves_the_bonus_by_n_per_ten(self):
        """Unnatural Strength (x2) doubles the Strength Bonus (DEATHWATCH
        core p. 136): S 45 -> 55 moves it 8 -> 10."""
        card = {"characteristics": {"s": 45, "t": 41}, "unnatural_multipliers": {"s": 2}}
        mod = lambda stat, value: dict(stat=stat, value=value, group=stat, until="encounter", expiry=1)  # noqa: E731
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.s", 10)], "s"), 2)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.s", -6)], "s"), -2)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.sb", 1)], "s"), 1)
        self.assertEqual(a.characteristic_bonus_delta(card, [mod("char.t", 10)], "t"), 1)
        for bad in ({"s": 1}, {"ag": 2}, {"t": "2"}, []):
            result = owlbear(change=lambda c, bad=bad: (wfrp()(c), c.update(unnatural_multipliers=bad)))
            self.assertFalse(result["ready"], bad)
        good = owlbear(change=lambda c: (wfrp()(c), c.update(unnatural_multipliers={"s": 2, "t": 3})))
        self.assertTrue(good["ready"], good["errors"])

    def test_stats_and_card_validation(self):
        for k in a.CHARACTERISTICS + ("sb", "tb"):
            self.assertTrue(a.modifier_stat("char." + k), k)
        for bad in ("char.a", "char.m", "char.w", "char.mag", "char.*", "char"):
            self.assertFalse(a.modifier_stat(bad), bad)
        a.validate_effect(GORE["effects"][0], {})
        with self.assertRaisesRegex(ValueError, "sb_damage"):
            a.validate_effect(dict(GORE["effects"][0], sb_damage=1), {})
        good = owlbear(change=wfrp())
        self.assertTrue(good["ready"], good["errors"])
        bad = owlbear(change=lambda card: card.update(characteristics={"s": 38, "mag": 1}))
        self.assertFalse(bad["ready"])
        self.assertTrue(any("characteristics" in e for e in bad["errors"]), bad["errors"])

    def test_initial_toughness_bonus_moves_dr(self):
        tough = owlbear({"Tough": TOUGH}, wfrp())
        unit = a.unit(tough)
        self.assertEqual(unit["native"]["dr"], 7)
        self.assertEqual(unit["tb_dr"], 1)
        plain = a.unit(owlbear(change=wfrp()))
        self.assertEqual(plain["native"]["dr"], 6)
        self.assertNotIn("tb_dr", plain)
        with self.assertRaisesRegex(ValueError, "missing base characteristic"):
            a.unit(owlbear({"Tough": TOUGH}))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelCharacteristics(unittest.TestCase):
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

    def play(self, seed, first, second, plans):
        state = taped(scene(seed, first, second), plans)
        return self.parity(state, plans)

    def test_strength_moves_sb_damage(self):
        """S 38 -> 45: the Strength Bonus 3 -> 4 adds 1 to Gore (1d10+3)."""
        raws = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                first = owlbear({"Gore": GORE, "Strong": STRONG}, wfrp())
                second = owlbear(change=both(rename, wfrp(dr=0)))
                played = self.play(seed, first, second, [{"main": "Gore"}, {}] * 6)
                turn = r.Turn(copy.deepcopy(played[0][0]))
                self.assertEqual(turn.characteristic_damage(0, GORE["effects"][0]), 1)
                self.assertEqual(turn.characteristic_damage(1, GORE["effects"][0]), 0)
                raws += [e["raw_damage_before_dr"] for _, log in played for e in log["events"]
                         if e.get("attacker") == "Owlbear" and e.get("to_hit_mod") == 5
                         and "raw_damage_before_dr" in e]
        self.assertTrue(raws and all(5 <= x <= 14 for x in raws), raws)

    def test_damage_scale_multiplies_the_strength_bonus_change(self):
        """A 40K card's damage is on a x2 scale: S 38 -> 45 moves the
        Strength Bonus 3 -> 4 and Gore's damage by 2, in both engines."""
        for seed in SEEDS:
            with self.subTest(seed=seed):
                first = owlbear({"Gore": GORE, "Strong": STRONG},
                                both(wfrp(), lambda c: c.update(damage_scale=2)))
                second = owlbear(change=both(rename, wfrp(dr=0)))
                played = self.play(seed, first, second, [{"main": "Gore"}, {}] * 4)
                turn = r.Turn(copy.deepcopy(played[0][0]))
                self.assertEqual(turn.characteristic_damage(0, GORE["effects"][0]), 2)

    def test_toughness_penalty_lowers_dr(self):
        """T 41 -> 26: the Toughness Bonus 4 -> 2 takes 2 from DR 6."""
        for seed in SEEDS:
            with self.subTest(seed=seed):
                first = owlbear({"Wither": WITHER}, wfrp())
                second = owlbear(change=both(rename, wfrp()))
                played = self.play(seed, first, second, [{"main": "Wither"}] + [{}] * 5)
                unit = played[0][0]["units"][1]
                self.assertEqual(unit["tb_dr"], -2)
                self.assertEqual(unit["native"]["dr"], 4)
                self.assertEqual(unit["mods"][-1]["stat"], "char.t")

    def test_unnatural_toughness_doubles_the_dr_change(self):
        """Unnatural Toughness (x2), T 41 -> 26: the Toughness Bonus 8 -> 4
        takes 4 from DR 10, in both engines."""
        for seed in SEEDS:
            with self.subTest(seed=seed):
                first = owlbear({"Wither": WITHER}, wfrp())
                second = owlbear(change=both(rename, wfrp(dr=10),
                                             lambda c: c.update(unnatural_multipliers={"t": 2})))
                played = self.play(seed, first, second, [{"main": "Wither"}] + [{}] * 5)
                unit = played[0][0]["units"][1]
                self.assertEqual(unit["tb_dr"], -4)
                self.assertEqual(unit["native"]["dr"], 6)

    def test_toughness_penalty_expires(self):
        seen = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                first = owlbear({"Sap": SAP}, wfrp())
                second = owlbear(change=both(rename, wfrp()))
                played = self.play(seed, first, second, [{"main": "Sap"}] + [{}] * 5)
                self.assertEqual(played[0][0]["units"][1]["native"]["dr"], 5)
                for state, _ in played[1:]:
                    unit = state["units"][1]
                    if "tb_dr" not in unit:
                        self.assertEqual(unit["native"]["dr"], 6)
                        seen += 1
                        break
        self.assertGreater(seen, 0)

    def test_initial_modifiers_parity(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                first = owlbear({"Gore": GORE, "Strong": STRONG, "Tough": TOUGH}, both(wfrp(), no_sb))
                second = owlbear(change=both(rename, wfrp()))
                state = taped(scene(seed, first, second), [{}] * 20)
                self.assertEqual(state["units"][0]["native"]["dr"], 7)
                self.parity(state, [{}] * 20)

    def refused(self, state, plan, reason):
        state = taped(state, [])
        ref = refusal(r.step, copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            kern = refusal(bridge.turn, copy.deepcopy(state), plan)
        self.assertEqual(ref, (reason, True))
        self.assertEqual(kern, ref)

    def test_refusals_alike(self):
        self.refused(scene(0, owlbear({"Wither": WITHER}, wfrp()), owlbear()), {"main": "Wither"},
                     "missing base characteristic")
        self.refused(scene(0, owlbear({"Wither": WITHER}, wfrp()), owlbear(change=wfrp(dr=1))),
                     {"main": "Wither"}, "damage reduction below 0")
        frail = lambda card: card.update(characteristics={"s": 38, "t": 12}, dr=6)  # noqa: E731
        self.refused(scene(0, owlbear({"Wither": WITHER}, wfrp()), owlbear(change=frail)),
                     {"main": "Wither"}, "characteristic below 0")
        # Bite says nothing of the Strength Bonus while Strength is changed.
        self.refused(scene(0, owlbear({"Strong": STRONG}, wfrp()), owlbear()), {"main": "Bite"},
                     "missing damage characteristic")


if __name__ == "__main__":
    unittest.main()
