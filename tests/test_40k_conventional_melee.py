"""Check printed weapon conversions separately from the release fight behavior."""

import copy
import os
import unittest

from test_40k_psychic_focus import NATIVE, fight, kernel
from test_characters import card
from scripts import abilities, sheets
from scripts.importers import translated


DH = "Dark Heresy - Core Rulebook"
IH = "Dark Heresy - The Inquisitor's Handbook"
DW = "Deathwatch - Core Rulebook"
FF = "Deathwatch - First Founding"
HAMMER = "Only War - Hammer of the Emperor"
OW = "Only War - Core Rulebook"
RT = "Rogue Trader - Core Rulebook"
STRIKE = {"main": "Strike", "swift": "pass", "target": "Guard"}
CASES = (
    ("Axe", DH, 1, 0, True, 3), ("Axe", HAMMER, 1, 0, False, 3),
    ("Ceremonial Sword", DW, 3, 2, False, 4), ("Cutlass", IH, 0, 0, True, 1),
    ("Duelling Tulwar", FF, 2, 0, True, 3), ("Hammer", DH, 1, 0, True, 4),
    ("Long-Sabre", IH, 2, 2, True, 5), ("Ork Choppa", RT, 1, 2, False, 3),
    ("Sabre", IH, 0, 0, True, 1), ("Sword", DH, 0, 0, True, 1),
    ("Sword", OW, 0, 0, False, 1), ("Sword", RT, 0, 0, True, 1),
)


class ConventionalMeleeSource(unittest.TestCase):
    def test_printed_dice_pen_and_gurps_swing(self):
        for name, book, source_add, pen, primitive, swing in CASES:
            with self.subTest(name=name, book=book):
                key = translated.row_key("wh40krp_weapon", book, name)
                _, entry = translated.table()[key]
                self.assertTrue(translated.source_matches(key))
                profile = translated.weapon_rule(entry, attack=7, strength_bonus=3)["effects"][0]
                self.assertEqual((profile["dice"], profile["bonus"], profile["accuracy"], profile["multiplier"]),
                                 ("2d10", 2 * (source_add + 3), 7, 1))
                self.assertEqual((profile.get("pen", 0), profile.get("primitive", False)), (pen, primitive))
                self.assertEqual(profile.get("primitive_pen_only", False), name == "Long-Sabre")
                # B16 gives ST 12 a swing of 1d+2. B271/B274 adds the weapon term.
                rule, receipt, _ = translated.compile_gurps_weapon(name, book=book, st=12, skill=14)
                native = rule["effects"][0]
                self.assertEqual((native["dice"], native["bonus"], native["accuracy"], native["multiplier"]),
                                 ("1d6", 2 + swing, 9, 1))  # skill 14: the WS 5 row, +9 to +12
                self.assertEqual(native["overcomes"], ["bludgeoning" if name == "Hammer" else "slashing"])
                self.assertEqual(native.get("armor_divisor"), 2 if pen and not primitive else None)
                self.assertEqual(native.get("cutting_wound", False), name != "Hammer")
                self.assertTrue(receipt["omitted"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class ConventionalMeleeFight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def attack(self, attacker, *, primitive, seed=7, dr=7):
        guard = card("Guard", hp=100, dr=dr, ac=5, touch=5, defense=0, dodge=0,
                     armour={"points": 4, "primitive": primitive})
        actors = [dict(id="Striker", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[5, 0, 0])]
        state = fight.r.start([attacker, guard], actors, seed, scoped=True)
        state["order"] = [0, 1]
        final, log = fight.kernel_bridge.default_step(copy.deepcopy(state), STRIKE)
        self.assertEqual((final, log), fight.r.step(copy.deepcopy(state), STRIKE))
        event = next(e for e in log["events"] if "raw_damage_before_dr" in e)
        return final["units"][1]["native"]["hp"], event

    def test_each_hybrid_weapon_deals_its_printed_damage_and_pen(self):
        for name, book, source_add, pen, primitive, _ in CASES:
            with self.subTest(name=name, book=book):
                key = translated.row_key("wh40krp_weapon", book, name)
                profile = translated.weapon_rule(translated.table()[key][1], attack=10, strength_bonus=3)
                attacker = card("Striker", hp=60, abilities={"Strike": profile})
                hp, event = self.attack(attacker, primitive=False)
                ap = 8 if primitive else 4 - pen
                self.assertEqual(event["armour"]["points"], ap)
                self.assertEqual(len(event["dmg_rolls"]), 2)
                raw = sum(event["dmg_rolls"]) + 2 * (source_add + 3)
                self.assertEqual(event["raw_damage_before_dr"], raw)
                self.assertEqual(hp, 100 - max(0, raw - ap - 3))

    def test_handbook_primitive_pen_reads_target_armour_and_preserves_other_dr(self):
        selector = translated.row_key("wh40krp_weapon", IH, "Long-Sabre")
        profile = translated.weapon_rule(translated.table()[selector][1], attack=10, strength_bonus=3)
        attacker = card("Striker", hp=60, abilities={"Strike": profile})
        self.assertTrue(attacker["ready"], attacker["errors"])
        for primitive, ap in ((False, 8), (True, 2)):
            with self.subTest(primitive=primitive):
                hp, event = self.attack(attacker, primitive=primitive)
                self.assertEqual(event["armour"], {"points": ap, "dr": ap + 3})
                self.assertEqual(hp, 100 - max(0, event["raw_damage_before_dr"] - ap - 3))

    def test_gurps_sheet_uses_its_own_st_and_divides_dr(self):
        raw = dict(system="gurps4", name="Striker", reviewed=True, attributes=dict(st=12, dx=10, ht=10),
                   hp=60, abilities={"Strike": {"translated_gurps_weapon": "Ceremonial Sword", "book": DW,
                                               "params": {"skill": 14}}})
        overlay = dict(hp=60, ac=15, dr=0, initiative=2, defense=10, bab=5)
        attacker = abilities.validate(sheets.compile_sheet(raw, overlay=overlay))
        self.assertTrue(attacker["ready"], attacker["errors"])
        hp, event = self.attack(attacker, primitive=False)
        self.assertEqual(event["armor_divisor"], 2)
        self.assertEqual(event["armour"], {"points": 4, "dr": 3})
        penetrating = event["raw_damage_before_dr"] - 3
        injury = penetrating * 3 // 2
        self.assertEqual(event["base_packet"], {"kind": "cutting", "raw": penetrating, "applied": injury})
        self.assertEqual(hp, 100 - injury)
        hp, event = self.attack(attacker, primitive=False, dr=70)
        self.assertEqual(event["base_packet"], {"kind": "cutting", "raw": 0, "applied": 0})
        self.assertEqual(hp, 100)
