"""Source values and encounter outcomes for the named Planescape weapon routines."""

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


SHIERE = "eladrin-shiere-lesser-tr"
LESSER = "salamander-lesser-tr"
NOBLE = "salamander-noble-tr"
SOURCES = (
    (SHIERE, "II", "Eladrin, Shiere (Lesser)", ("4 (-4)", "15, Fl 24 (A)", "8+12", "13", "2", "By weapon +6"),
     (48, 24, 40, 7), (10, "1d8", 9, 3)),
    (LESSER, "III", "Salamander, Lesser", ("8", "12", "2+2", "19", "1", "By weapon"),
     (11, 12, 30, 1), (1, "1d6", 0, None)),
    (NOBLE, "III", "Salamander, Noble", ("0", "18", "12", "9", "2", "By weapon +4, 2d8+4"),
     (54, 20, 45, 11), (13, "1d6", 6, 2)),
)


class NamedWeaponSource(unittest.TestCase):
    def test_chassis_and_weapon_values_match_the_adnd_combat_rows(self):
        fields = ("armor_class", "movement", "hit_dice", "thac0", "no_of_attacks", "damage_attack")
        for slug, appendix, name, original, chassis, weapon in SOURCES:
            with self.subTest(creature=slug):
                book = f"Planescape Monstrous Compendium Appendix {appendix}"
                key = translated.row_key("ad2e_monster", book, name)
                self.assertTrue(translated.source_matches(key))
                index = noncombat.index()
                if index is not None:
                    rows = index[tuple(key.split("|", 2))]
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(tuple(rows[0]["f"][field] for field in fields), original)
                report, actor, _notes = translated.fight_sheet(slug)
                sheet = report["card"]
                self.assertEqual((sheet["hp"], sheet["ac"], actor["speed"], sheet["bab"]), chassis)
                attack = sheet["abilities"][sheet["policy"][0]]["effects"][0]
                values = tuple(attack.get(k) for k in ("accuracy", "dice", "bonus", "enhancement"))
                self.assertEqual(values, weapon)


@unittest.skipUnless(NATIVE, "native toolchain unavailable")
class NamedWeaponFight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def attack(self, attacker, tape, defender="hobgoblin", dr=0, action=None, defender_hp=80):
        state, _ = fight.build([attacker], [defender], seed=0, gap=5)
        state.update(order=[0, 1], tape=tape, cursor=0)
        control = {"hp": defender_hp, "max_hp": defender_hp, "dr": dr}
        state["sheets"][1]["card"].update(control)
        state["units"][1]["native"].update(control)
        chosen = action or state["sheets"][0]["card"]["policy"][0]
        plan = {"main": chosen, "target": state["actors"][1]["id"], "swift": "pass"}
        expected = roster.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = bridge.turn(state, plan)
        self.assertEqual(actual, expected)
        outcome, record = actual
        self.assertEqual(outcome["cursor"], len(tape))
        events = record["events"]
        strikes = [e for e in events if "hit_chassis" in e]
        return strikes, outcome["units"][1]["native"]["hp"]

    def test_lesser_and_noble_spears_add_their_own_contact_fire(self):
        contact = [[20, 17], [6, 6], [6, 6], [6, 6], [6, 3]]
        cases = ((LESSER, contact, 1, 3, 2), (NOBLE, contact + [[6, 5]], 13, 9, 5))
        for attacker, tape, attack_bonus, physical, heat in cases:
            with self.subTest(attacker=attacker):
                strikes, hp = self.attack(attacker, tape)
                self.assertEqual([(e["to_hit_mod"], e["damage_after_dr"]) for e in strikes],
                                 [(attack_bonus, physical)])
                self.assertEqual(strikes[0]["riders"], [{"kind": "fire", "raw": heat, "applied": heat}])
                self.assertEqual(hp, 80 - physical - heat)
        strikes, hp = self.attack(LESSER, contact, dr=20)
        self.assertEqual((strikes[0]["damage_after_dr"], strikes[0]["damage_dealt"], hp), (0, 2, 78))

    def test_contact_fire_is_included_once_in_a_critical_or_ending_strike(self):
        critical = [[20, 20], [20, 17], [6, 3], [6, 5], [10, 5], [6, 2]]
        strikes, hp = self.attack(NOBLE, critical)
        strike = strikes[0]
        self.assertTrue(strike["confirmed_crit"])
        self.assertEqual((strike["damage_after_dr"], strike["multiplier"]), (9, 3))
        self.assertEqual((strike["damage_dealt"], hp), (32, 48))

        final = [[20, 17], [6, 6], [6, 6], [6, 6], [6, 3], [10, 5], [6, 2]]
        strikes, hp = self.attack(LESSER, final, defender_hp=2)
        self.assertEqual(strikes[0]["riders"], [{"kind": "fire", "raw": 2, "applied": 2}])
        self.assertEqual(hp, -3)

    def test_fire_immunity_miss_and_defense_are_distinct(self):
        contact = [[20, 19], [6, 6], [6, 6], [6, 6], [6, 3]]
        strikes, hp = self.attack(LESSER, contact, defender=NOBLE)
        self.assertEqual(strikes[0]["riders"], [{"kind": "fire", "raw": 2, "applied": 0}])
        self.assertEqual((strikes[0]["damage_dealt"], hp), (3, 77))
        strikes, hp = self.attack(LESSER, [[20, 2]])
        self.assertFalse(strikes[0]["hit_chassis"])
        self.assertNotIn("riders", strikes[0])
        self.assertEqual(hp, 80)
        strikes, hp = self.attack(LESSER, [[20, 17], [6, 2], [6, 2], [6, 2]])
        self.assertTrue(strikes[0]["defended"])
        self.assertNotIn("riders", strikes[0])
        self.assertEqual(hp, 80)

    def test_shiere_has_equal_full_attacks_and_one_standard_attack(self):
        contact = [[20, 17], [6, 6], [6, 6], [6, 6]]
        first, second = contact + [[8, 3]], contact + [[8, 4]]
        strikes, hp = self.attack(SHIERE, first + second)
        self.assertEqual([(e["to_hit_mod"], e["damage_dealt"]) for e in strikes], [(10, 12), (10, 13)])
        self.assertEqual(hp, 55)
        strikes, hp = self.attack(SHIERE, first, action="+3 Longsword")
        self.assertEqual(len(strikes), 1)
        self.assertEqual(hp, 68)

    def test_shiere_is_immune_to_magic_missile_but_takes_other_force(self):
        evoker, _ = fight.sheet("examples/characters/controls/evoker.json", {})
        cases = ((SHIERE, "Magic Missile", [], 48, True),
                 ("hobgoblin", "Magic Missile", [[20, 10], [4, 1], [4, 1]], 2, False),
                 (SHIERE, "Force damage control", [], 45, False))
        for defender, spell, tape, expected_hp, immune in cases:
            with self.subTest(defender=defender, spell=spell):
                caster = copy.deepcopy(evoker)
                target, actor = fight.sheet(defender, {})
                actor.update(id="Target", team="b", position=[30, 0, 0])
                if spell == "Force damage control":
                    force = {"op": "energy", "target": "other", "kind": "force", "value": 3}
                    fight._add_rule(caster, spell, {"time": "main", "effects": [force]}, {})
                people = [dict(id="Evoker", team="a", position=[0, 0, 0]), actor]
                state = roster.start([caster, target], people, 0, scoped=True)
                state.update(order=[0, 1], tape=tape, cursor=0)
                plan = {"main": spell, "target": "Target"}
                expected = roster.step(copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    actual = bridge.turn(state, plan)
                self.assertEqual(actual, expected)
                final, log = actual
                self.assertEqual(final["units"][1]["native"]["hp"], expected_hp)
                self.assertEqual({"actor": 1, "immune": "magic missile"} in log["events"], immune)
                self.assertEqual(final["cursor"], len(tape))
