"""Warhammer primitives: Armour Points by hit location, Penetration, the
Primitive quality and dropped damage dice (Tearing, Impact).

A card's "armour" record (abilities.validate_armour) holds the Armour Points
its DR counts; a profile's "pen" and "primitive" act on them
(fused_round.location_armour, the kernel transition location_armour). Every
fight here runs on the Python reference and, replayed from the same dice, on
the Rust kernel, and must match event for event. No book text is needed.
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities  # noqa: E402
import characters  # noqa: E402
import fused_round as f  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
MAP = {"head": 2, "arms": 0, "body": 5, "legs": 3}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def compiled(sheet):
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "sheet.json"
        p.write_text(json.dumps(sheet), encoding="utf8")
        return characters.compile_files([p])


def wearer(armour, dr):
    sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
    sheet.update(armour=armour, dr=dr)
    return compiled(sheet)


def striker(**terms):
    sheet = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
    sheet["abilities"]["Test Blade"] = dict(time="main", effects=[dict(
        op="profile", accuracy=8, dice="2d10", bonus=4, multiplier=1, **terms)])
    return compiled(sheet)


class Transition(unittest.TestCase):
    CASES = (
        # (points, table, roll, pen, primitive weapon, primitive armour) -> result
        ((4, None, None, 0, False, False), (None, 4, 4)),
        ((4, None, None, 3, False, False), (None, 1, 4)),
        ((4, None, None, 9, False, False), (None, 0, 4)),
        ((4, None, None, 0, True, False), (None, 8, 4)),
        ((4, None, None, 3, True, False), (None, 5, 4)),
        ((5, None, None, 0, False, True), (None, 3, 5)),
        ((5, None, None, 0, True, True), (None, 5, 5)),
        ((MAP, "40k", 10, 0, False, False), ("head", 2, 5)),
        ((MAP, "40k", 11, 0, False, False), ("arms", 0, 5)),
        ((MAP, "40k", 31, 1, False, False), ("body", 4, 5)),
        ((MAP, "40k", 71, 0, True, False), ("legs", 6, 5)),
        ((MAP, "40k", 100, 0, False, False), ("legs", 3, 5)),
        ((MAP, "wfrp", 15, 0, False, False), ("head", 2, 5)),
        ((MAP, "wfrp", 55, 0, False, False), ("arms", 0, 5)),
        ((MAP, "wfrp", 56, 1, False, False), ("body", 4, 5)),
        ((MAP, "wfrp", 81, 0, False, False), ("legs", 3, 5)),
    )
    BAD = (
        (4, None, 50, 0, False, False),
        (MAP, None, 50, 0, False, False),
        (MAP, "40k", None, 0, False, False),
        (MAP, "40k", 101, 0, False, False),
        (dict(MAP, tail=1), "40k", 50, 0, False, False),
        (4, None, None, -1, False, False),
        (-1, None, None, 0, False, False),
    )

    def check(self):
        for args, expected in self.CASES:
            self.assertEqual(tuple(f.location_armour(*args)), expected, args)
        for args in self.BAD:
            with self.assertRaises(ValueError, msg=args):
                f.location_armour(*args)

    def test_reference(self):
        self.check()

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_native(self):
        with bridge.native(kernel()):
            self.check()


class Validation(unittest.TestCase):
    def test_cards(self):
        self.assertTrue(wearer({"points": 4}, 7)["ready"])
        self.assertTrue(wearer({"points": MAP, "table": "40k", "primitive": True}, 5)["ready"])
        for armour, dr in (({"points": MAP}, 5), ({"points": MAP, "table": "d6"}, 5),
                           ({"points": 4, "table": "40k"}, 4), ({"points": 4}, 3),
                           ({"points": {"body": 4}, "table": "wfrp"}, 4),
                           ({"points": 4, "primitive": 1}, 4), ({"points": 4, "ward": 1}, 4)):
            report = wearer(armour, dr)
            self.assertFalse(report["ready"], armour)
            self.assertTrue(any("armour" in str(e) for e in report["errors"]), report["errors"])

    def test_profiles(self):
        base = dict(op="profile", accuracy=1, dice="1d6")
        abilities.validate_effect(dict(base, pen=3, primitive=True), {})
        abilities.validate_effect(dict(base, drop_lowest=1), {})
        for bad in (dict(pen=-1), dict(pen="2"), dict(primitive="yes"), dict(drop_lowest=0),
                    dict(drop_lowest=True), dict(drop_lowest=1, best_pair=True),
                    dict(pen=1, damage_kind="fire"), dict(primitive=True, ray_cl=5, ranged=True,
                                                          touch=True)):
            with self.assertRaises(ValueError, msg=bad):
                abilities.validate_effect(dict(base, **bad), {})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Fights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def fight(self, reports, seed, rounds=4):
        state = r.start(
            reports,
            [dict(id="Wearer", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="Striker", team="b", position=[5, 0, 0], speed=30)],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        for u in state["units"]:
            u["native"]["hp"] = 200
        played = []
        plans = [{"main": "Test Blade"}, {}]
        for turn in range(2 * rounds):
            plan = plans[turn % 2]
            _, live = r.step(copy.deepcopy(state), plan)
            state["tape"], state["cursor"] = [list(x) for x in live["dice"]], 0
            a, la = r.step(copy.deepcopy(state), plan)
            with bridge.native(self.exe, "replay"):
                b, lb = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
            played.append(la)
            state = a
            state.pop("tape", None)
            state.pop("cursor", None)
        return played

    def hits(self, logs):
        return [e["armour"] for log in logs for e in log["events"] if "attacker" in e and "armour" in e]

    def test_location_armour_pen_and_primitive_match(self):
        cases = (
            (wearer({"points": MAP, "table": "40k"}, 5 + 3), striker(pen=2)),
            (wearer({"points": MAP, "table": "wfrp", "primitive": True}, 5), striker()),
            (wearer({"points": MAP, "table": "40k", "primitive": True}, 5), striker(primitive=True)),
            (wearer({"points": 4}, 4 + 4), striker(pen=3, primitive=True)),
        )
        seen = set()
        for n, (target, attacker) in enumerate(cases):
            self.assertTrue(target["ready"] and attacker["ready"], (target["errors"], attacker["errors"]))
            for seed in range(6):
                with self.subTest(case=n, seed=seed):
                    for hit in self.hits(self.fight([copy.deepcopy(target), copy.deepcopy(attacker)], seed)):
                        seen.add(hit.get("location"))
                        self.assertGreaterEqual(hit["dr"], 0)
        self.assertTrue({"head", "body", "legs", None} <= seen, seen)

    def test_pen_lowers_the_strike_dr(self):
        target = wearer({"points": 4}, 7)
        for terms, standing in ((dict(), 4), (dict(pen=3), 1), (dict(primitive=True), 8),
                                (dict(pen=9), 0)):
            hits = []
            for seed in range(8):
                hits += self.hits(self.fight([copy.deepcopy(target), striker(**terms)], seed, 2))
            self.assertTrue(hits, terms)
            for hit in hits:
                self.assertEqual((hit["points"], hit["dr"]), (standing, 3 + standing), terms)

    def test_dropped_dice_match(self):
        target = wearer({"points": 2}, 2)
        attacker = striker(drop_lowest=1, pen=1)
        seen = 0
        for seed in range(8):
            for log in self.fight([copy.deepcopy(target), copy.deepcopy(attacker)], seed, 2):
                for e in log["events"]:
                    if "dropped_dice" in e:
                        seen += 1
                        self.assertEqual(len(e["dropped_dice"]), 1)
                        self.assertEqual(len(e["dmg_rolls"]), 2)
                        self.assertLessEqual(e["dropped_dice"][0], min(e["dmg_rolls"]))
        self.assertGreater(seen, 0)


if __name__ == "__main__":
    unittest.main()
