"""The six scores of converted fighters come from the translator tables."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import translator_scores as ts  # noqa: E402


class Tables(unittest.TestCase):
    def test_percentile_rows(self):
        # wargame-profile-conversion.md, "WFRP PERCENTILE -> BOTH SYSTEMS".
        for value, low, high in ((20, 8, 8), (30, 10, 10), (31, 10, 10), (40, 12, 12), (45, 12, 14),
                                 (60, 16, 16), (70, 18, 18), (80, 22, 22), (90, 28, 28)):
            self.assertTrue(low <= ts.band(ts.PERCENTILE, value) <= high, value)
        self.assertGreater(ts.band(ts.PERCENTILE, 95), 28)
        self.assertLess(ts.band(ts.PERCENTILE, 10), 8)

    def test_gurps_rows(self):
        # exchange-rates.md, "3.5e Score -> GURPS Attribute", read backwards.
        for gurps, low, high in ((8, 8, 9), (10, 10, 11), (11, 12, 13), (12, 14, 15), (13, 16, 17),
                                 (14, 18, 19), (15, 20, 21), (16, 22, 23), (17, 24, 25), (18, 26, 27)):
            self.assertTrue(low <= ts.gurps_score(gurps) <= high, gurps)
        self.assertEqual(ts.gurps_score(19), 28)
        self.assertEqual(ts.gurps_score(5), 5)
        # Past the table, each +10 ST doubles what is lifted, as +5 Str does.
        self.assertTrue(48 <= ts.gurps_score(92) <= 54)

    def test_attack_totals_follow_the_ws_rows(self):
        # hybrid-35e-conversion, "Combat Conversion (BAB -> GURPS Weapon Skill)".
        for skill, low, high in ((10, 0, 1), (12, 2, 4), (14, 5, 7), (16, 8, 10), (18, 11, 14),
                                 (20, 15, 17), (22, 18, 20)):
            self.assertTrue(low <= ts.gurps_attack(skill) <= high, skill)
        # The file's anchors: State Trooper WS 31, Chaos Warrior 45, Bloodthirster 90.
        for ws, low, high in ((31, 3, 6), (45, 9, 12), (90, 26, 34)):
            self.assertTrue(low <= ts.percentile_attack(ws) <= high, ws)
        self.assertTrue(7 <= ts.hit_dice(10) <= 9 and 2 <= ts.hit_dice(4) <= 4)

    def test_wfb_rows(self):
        # "WFB PROFILE -> D&D 3.5e": S, T, I and Ld.
        got = ts.from_wfb({"s": 4, "t": 4, "i": 5, "ld": 8})
        self.assertTrue(16 <= got["str"] <= 18 and 14 <= got["con"] <= 16)
        self.assertTrue(14 <= got["dex"] <= 16 and 13 <= got["wis"] <= 15)

    def test_routing_and_missing_characteristics(self):
        got = ts.from_percentile({"s": 35, "t": 42, "ag": 32, "ws": 34})
        self.assertEqual(set(got), {"str", "con", "dex"})

    def test_apply_writes_scores_hit_dice_and_attack_scores(self):
        melee = {"op": "profile", "accuracy": 1, "dice": "1d8", "bonus": 0, "power_category": "two_hand"}
        shot = {"op": "profile", "accuracy": 1, "dice": "1d8", "bonus": 0, "ranged": True}
        report = {"card": {"hp": 45, "bab": 6, "characteristics": {"s": 35, "t": 42, "ag": 32, "int": 32, "wp": 35, "fel": 34},
                           "abilities": {}},
                  "rules": {"Axe": {"effects": [melee]}, "Bow": {"effects": [shot]}}}
        self.assertTrue(ts.apply(report))
        self.assertEqual(set(report["card"]["attributes"]), set(ts.SCORES))
        self.assertEqual(report["card"]["hd"], ts.hit_dice(6))
        self.assertEqual(melee["ability_terms"], {"attack": "str", "damage": "str", "halves": 3})
        self.assertEqual(shot["ability_terms"], {"attack": "dex", "damage": None})


class Fights(unittest.TestCase):
    def test_a_strength_and_constitution_buff_lands_on_converted_fighters(self):
        import fight
        for name in ("hobgoblin", "dire-rat"):
            report, _actor = fight.sheet(name, {})
            self.assertEqual(len(report["card"]["attributes"]), 6, name)
            self.assertEqual(report["card"]["hd"], 1)
        report, _actor = fight.sheet("evoker", {})
        self.assertEqual(report["card"]["attributes"]["int"], 16)


class GurpsCombat(unittest.TestCase):
    """Owner ruling, 17 December 2026: a GURPS creature fights with 3.5e hit
    points (Hit Dice x d8 + Constitution) and 3.5e damage (the weapon's or
    natural attack's die + Strength)."""

    def card(self, label, **effect):
        return {"bab": 8, "hp": 12, "native_attributes": dict(st=14, dx=12, iq=10, ht=12),
                "abilities": {label: dict(time="main", effects=[dict(op="profile", accuracy=8, dice="2d6",
                                                                     bonus=1, **effect)])}}

    def test_hit_points_and_weapon_damage(self):
        card = ts.gurps_d20(self.card("Broadsword (Swung)"))
        e = card["abilities"]["Broadsword (Swung)"]["effects"][0]
        # ST 14 is Strength 18 (+4), HT 12 Constitution 14 (+2): 8 x (4.5 + 2).
        self.assertEqual((card["hd"], card["hp"], card["native_hp"]), (8, 52, 12))
        # A broadsword is the Player's Handbook longsword: 1d8, 19-20/x2.
        self.assertEqual((e["accuracy"], e["dice"], e["bonus"], e["critical"]), (12, "1d8", 4, 19))

    def test_natural_attacks_scale_with_size(self):
        for sm, dice in ((0, "1d6"), (1, "1d8"), (2, "2d6"), (-2, "1d4")):
            card = ts.gurps_d20(self.card("Bite"), sm)
            self.assertEqual(card["abilities"]["Bite"]["effects"][0]["dice"], dice, sm)

    def test_energy_attacks_keep_their_dice(self):
        card = ts.gurps_d20(self.card("Innate Attack (Burn)", damage_kind="fire"))
        self.assertEqual(card["abilities"]["Innate Attack (Burn)"]["effects"][0]["dice"], "2d6")


if __name__ == "__main__":
    unittest.main()
