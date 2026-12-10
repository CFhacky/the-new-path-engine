"""Source checks and retained fights for three AD&D 2e melee routines."""

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT), str(ROOT / "tests")]
import fight  # noqa: E402
from importers import noncombat, translated  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
import roster  # noqa: E402


ARGENACH = "rilmani-argenach-tr"
AURUMACH = "rilmani-aurumach-tr"
TSO = "tso-tr"
BOOK = "Planescape Monstrous Compendium Appendix II"


class SourceRows(unittest.TestCase):
    def test_source_pins_and_chassis_match(self):
        cases = (
            (ARGENACH, "Rilmani, Argenach", ("-1", "9", "11", "15", "2 or 1",
              "1d20/1d20 (rays) or 1d8+10 (weapon +3, +7 damage) or 1d10 (bare fists)"), (40, 21, 9, 40), 315),
            (AURUMACH, "Rilmani, Aurumach", ("-3 (-7 in armor)", "12", "9", "15", "3",
              "1d10+11 (weapon +3, Strength bonus) or 2d8 (bare fists)"), (54, 27, 11, 40), 469),
            (TSO, "Tso", ("1 (0)", "7", "13", "9, Cl 3", "3 and 1", "1d4/1d4/1d8 and by weapon"),
             (31, 19, 7, 25), 242),
        )
        fields = ("armor_class", "hit_dice", "thac0", "movement", "no_of_attacks", "damage_attack")
        source = noncombat.index()
        for slug, title, source_values, chassis, gurps_points in cases:
            with self.subTest(slug=slug):
                key = translated.row_key("ad2e_monster", BOOK, title)
                self.assertTrue(translated.source_matches(key))
                if source is not None:
                    rows = source[tuple(key.split("|", 2))]
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(tuple(rows[0]["f"][field] for field in fields), source_values)
                report, actor, _notes = translated.fight_sheet(slug)
                card = report["card"]
                self.assertEqual((card["hp"], card["ac"], card["bab"], actor["speed"]), chassis)
                gurps = translated.table()[key][1]["gurps"]
                self.assertEqual(sum(gurps["costs"].values()), gurps_points)
                self.assertEqual(gurps["priced_subtotal"], gurps_points)


@unittest.skipUnless(NATIVE, "native toolchain unavailable")
class MeleeRoutines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def resolve(self, state, tape, action):
        state.update(order=[0, 1], cursor=0, tape=tape)
        plan = {"main": action, "target": state["actors"][1]["id"], "swift": "pass"}
        expected = roster.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = bridge.turn(state, plan)
        self.assertEqual(actual, expected)
        final, log = actual
        self.assertEqual(final["cursor"], len(tape))
        return final, log["events"]

    def strikes(self, attacker, action, dice):
        state, _ = fight.build([attacker], ["hobgoblin"], seed=0, gap=5)
        control = {"hp": 120, "max_hp": 120}
        state["sheets"][1]["card"].update(control)
        state["units"][1]["native"].update(control)
        hit = [[20, 17], [6, 6], [6, 6], [6, 6]]
        tape = [draw for strike in dice for draw in hit + strike]
        final, events = self.resolve(state, tape, action)
        strikes = [e for e in events if e.get("hit_chassis")]
        return ([(e["to_hit_mod"], e["raw_damage_before_dr"]) for e in strikes],
                final["units"][1]["native"]["hp"])

    def test_rilmani_keep_armed_and_bare_alternatives(self):
        cases = (
            (ARGENACH, "+3 Broad Sword", [[[8, 2]]], [(12, 12)]),
            (ARGENACH, "Bare Fist", [[[10, 4]]], [(12, 4)]),
            (AURUMACH, "+3 Great Sword full attack", [[[10, 2]]] * 3, [(17, 13)] * 3),
            (AURUMACH, "Bare Fist full attack", [[[8, 2], [8, 3]]] * 3, [(14, 5)] * 3),
            (AURUMACH, "+3 Great Sword", [[[10, 3]]], [(17, 14)]),
        )
        for fighter, action, dice, expected in cases:
            with self.subTest(fighter=fighter, action=action):
                strikes, hp = self.strikes(fighter, action, dice)
                self.assertEqual(strikes, expected)
                self.assertEqual(hp, 120 - sum(damage for _attack, damage in expected))

    def test_tso_mixed_routine_includes_two_claws_bite_and_weapon(self):
        dice = [[[4, 2]], [[4, 3]], [[8, 4]], [[6, 5]]]
        strikes, hp = self.strikes(TSO, "Claws, Bite and Quarterstaff", dice)
        self.assertEqual((strikes, hp), ([(7, 2), (7, 3), (7, 4), (7, 5)], 106))
        strikes, hp = self.strikes(TSO, "Claws and Bite", dice[:-1])
        self.assertEqual((strikes, hp), ([(7, 2), (7, 3), (7, 4)], 111))
        strikes, hp = self.strikes(TSO, "Quarterstaff", dice[-1:])
        self.assertEqual((strikes, hp), ([(7, 5)], 115))

    def test_inherited_electricity_immunity_is_specific(self):
        for defender, start, immune in ((ARGENACH, 40, True), (AURUMACH, 54, True), (TSO, 31, False)):
            with self.subTest(defender=defender):
                state, _ = fight.build(["hobgoblin"], [defender], seed=0, gap=30)
                effects = [{"op": "energy", "target": "other", "kind": kind, "value": 4}
                           for kind in ("electricity", "fire")]
                fight._add_rule(state["sheets"][0], "Energy control", {"time": "main", "effects": effects}, {})
                final, events = self.resolve(state, [], "Energy control")
                self.assertEqual([e["value"] for e in events if e.get("effect") == "energy"],
                                 [0 if immune else 4, 4])
                self.assertEqual(final["units"][1]["native"]["hp"], start - (4 if immune else 8))
