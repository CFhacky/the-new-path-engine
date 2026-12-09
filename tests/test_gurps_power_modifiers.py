"""GURPS 4e power modifiers on attacks, and the GURPS 3e spells that multi-second
casting and persistent areas made convertible.

gcs_gurps.apply_power_modifiers changes an attack rule the way each Basic Set
modifier changes the attack in play (Takes Extra Time, Increased and Reduced
Range, Costs Fatigue, Reduced Fatigue Cost, Takes Recharge, Unreliable, Melee
Attack); the Codex terms_and_affixes rows for those modifiers convert through
gurps_power_modifiers. The rules are replayed on the kernel turn with the
reference's dice, as in tests/test_multi_second_casting.py.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters"),
                str(ROOT)]
import abilities as a  # noqa: E402
from importers import codex_gurps3e as g3, gcs_gurps as gcs, gurps_power_modifiers as pm  # noqa: E402
from importers import codex_recovered_other as cro  # noqa: E402
from test_multi_second_casting import AUTO, CAST, IDLE, MultiSecondCasting, events, scene  # noqa: E402
from test_native_combat import NATIVE  # noqa: E402

BURN = "Innate Attack (Burning)"
BOOK = "GURPS 4e - Basic Set - Characters"


def attack(*mods, level=2):
    rules, receipt = gcs.compile_trait(BURN, level=level, attack=5, modifiers=list(mods))
    (rule,) = rules.values()
    return rule, receipt


def profile(rule):
    e = rule["effects"][0]
    return e["effects"][0] if e["op"] == "native_check" else e


class PowerModifiers(unittest.TestCase):
    def test_plain_attack_is_unchanged(self):
        rules, _ = gcs.compile_trait(BURN, level=2, attack=5)
        self.assertEqual(attack()[0], next(iter(rules.values())))

    def test_takes_extra_time(self):
        for level, seconds in ((1, 2), (2, 3), (3, 5)):
            rule, _ = attack({"name": "Takes Extra Time", "level": level})
            self.assertEqual((rule["seconds"], rule["ready_time"]), (seconds, True))
            a.validate_seconds(rule)

    def test_range(self):
        base = profile(attack()[0])["max_range"]
        for level, factor in ((1, 2), (2, 5), (3, 10), (4, 20), (6, 100)):
            rule, _ = attack({"name": "Increased Range", "level": level})
            self.assertEqual(profile(rule)["max_range"], base * factor)
        for level, divisor in ((1, 2), (2, 5), (3, 10)):
            rule, _ = attack({"name": "Reduced Range", "level": level})
            self.assertEqual(profile(rule)["max_range"], base // divisor)
        with self.assertRaises(ValueError):
            attack({"name": "Reduced Range", "level": 4})

    def test_fatigue(self):
        rule, _ = attack({"name": "Costs Fatigue", "fp": 3})
        self.assertEqual(rule["fatigue"], 3)
        rule, _ = attack({"name": "Costs Fatigue", "fp": 3}, {"name": "Reduced Fatigue Cost", "level": 1})
        self.assertEqual(rule["fatigue"], 2)
        rule, _ = attack({"name": "Costs Fatigue", "fp": 1}, {"name": "Reduced Fatigue Cost", "level": 2})
        self.assertNotIn("fatigue", rule)
        with self.assertRaises(ValueError):
            attack({"name": "Reduced Fatigue Cost", "level": 1})

    def test_recharge(self):
        rule, _ = attack({"name": "Takes Recharge", "level": 1})
        self.assertEqual(rule["cooldown"], 4)  # usable again five seconds later
        rule, _ = attack({"name": "Takes Recharge", "level": 2})
        self.assertEqual(rule["cooldown"], 14)
        rule, _ = attack({"name": "Takes Extra Time", "level": 3}, {"name": "Takes Recharge", "level": 1})
        self.assertEqual(rule["cooldown"], 9)  # twice the 5 seconds the attack takes

    def test_unreliable_and_melee(self):
        rule, receipt = attack({"name": "Unreliable", "activation": 8})
        self.assertEqual((rule["effects"][0]["op"], rule["effects"][0]["skill"]), ("native_check", 8))
        self.assertEqual(receipt["modifiers"], [{"name": "Unreliable", "activation": 8}])
        rule, receipt = attack({"name": "Melee Attack", "reach": "C"})
        self.assertNotIn("ranged", profile(rule))
        self.assertNotIn("max_range", profile(rule))
        with self.assertRaises(ValueError):
            attack({"name": "Melee Attack", "reach": "1-4"})

    def test_refusals(self):
        # Armor Divisor on an energy-typed attack (Burning) is refused: its
        # damage packet skips DR.
        with self.assertRaises(gcs.Unsupported) as caught:
            attack({"name": "Armor Divisor", "divisor": 2})
        self.assertIn("energy-typed", caught.exception.tag)
        with self.assertRaises(ValueError):
            attack({"name": "Armor Divisor", "level": 2})
        with self.assertRaises(gcs.Unsupported):
            attack({"name": "Accurate", "level": 1})
        for bad in ([{"name": "Costs Fatigue", "fp": 1}, {"name": "Costs Fatigue", "fp": 2}],
                    [{"name": "Takes Extra Time", "level": 1, "fp": 2}],
                    [{"name": "Unreliable", "activation": 9}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                attack(*bad)
        with self.assertRaises(gcs.Unsupported):
            gcs.compile_trait("Combat Reflexes", modifiers=[{"name": "Costs Fatigue", "fp": 1}])

    def test_codex_rows(self):
        for name in gcs.POWER_MODIFIERS:
            with self.subTest(name=name):
                self.assertTrue(pm.codex_converted("gurps4", "terms_and_affixes", BOOK, name))
                self.assertTrue(pm.receipts(BOOK, name))
        self.assertFalse(pm.codex_converted("35", "terms_and_affixes", BOOK, "Unreliable"))
        self.assertNotIn("Armor Divisor", gcs.POWER_MODIFIER_GAPS)
        gap = cro.codex_gap("gurps4", "terms_and_affixes", BOOK, "Armor Divisor")
        self.assertIn("gurps_power_modifiers", gap)


class GurpsThirdEditionSpells(unittest.TestCase):
    def test_breath_jets(self):
        rules, _ = g3.compile_spell("Lightning Stare", skill=13, energy=3, attack=6)
        (rule,) = rules.values()
        (e,) = rule["effects"][0]["effects"]
        self.assertEqual((rule["seconds"], rule["fatigue"]), (2, 3))
        self.assertEqual((e["dice"], e["damage_kind"], e["max_range"]), ("3d6", "electricity", 18))
        rules, _ = g3.compile_spell("Breathe Fire", skill=13, energy=2, attack=6)
        (e,) = next(iter(rules.values()))["effects"][0]["effects"]
        self.assertEqual((e["dice"], e["bonus"], e["max_range"]), ("2d6", 2, 6))
        with self.assertRaises(g3.Unsupported):
            g3.compile_spell("Icy Breath", skill=13, energy=2)

    def test_frostbite_and_sickness(self):
        rules, _ = g3.compile_spell("Frostbite", skill=13, energy=2)
        (rule,) = rules.values()
        (qc,) = rule["effects"]
        self.assertEqual((rule["seconds"], qc["op"], qc["resist"]), (3, "quick_contest", "ht"))
        self.assertEqual(qc["effects"], [dict(op="energy", target="other", kind="cold", value="2d6")])
        rules, _ = g3.compile_spell("Sickness", skill=13)
        (rule,) = rules.values()
        self.assertEqual((rule["seconds"], rule["fatigue"]), (4, 3))
        self.assertEqual(rule["effects"][0]["effects"][0]["stat"], "forgo_turn")

    def test_rain_of_stones(self):
        rules, receipt = g3.compile_spell("Rain of Stones", skill=13, rings=3, level=2)
        (rule,) = rules.values()
        (area,) = rule["effects"][0]["effects"]
        self.assertEqual(rule["fatigue"], 6)
        self.assertEqual((area["radius"], area["rounds"], area["pulse"]), (6, 60, "occupant"))
        self.assertEqual(area["effects"], [dict(op="energy", target="other", kind="physical",
                                                value="2d6-2")])
        rules, _ = g3.compile_spell("Rain of Stones", skill=13, rings=1, level=1)
        self.assertEqual(next(iter(rules.values()))["fatigue"], 2)  # minimum cost 2
        with self.assertRaises(ValueError):
            g3.compile_spell("Rain of Stones", skill=13, rings=1, level=3)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(MultiSecondCasting):
    """The converted rules on both turns (the multi-second scene harness)."""

    def run_rule(self, rule, plans, attrs=None):
        state = scene(dict(rule, manual=True))
        state["sheets"][0]["card"]["native_attributes"] = attrs or {"ht": 11, "iq": 10}
        return self.walk(state, plans)

    def test_recharge_and_unreliable(self):
        rule, _ = attack({"name": "Takes Recharge", "level": 1}, {"name": "Unreliable", "activation": 14})
        state, logs = self.run_rule(rule, [CAST, IDLE, AUTO])
        self.assertEqual(state["units"][1]["cool"]["MS"], 1 + 4 + 1)
        fired = [[e for e in events(log, "ability") if e["actor"] == 1 and e["time"] == "main"]
                 for log in logs]
        self.assertEqual([e["ability"] for e in fired[0]], ["MS"])
        self.assertNotIn("MS", [e["ability"] for e in fired[2]])  # recharging

    def test_frostbite_sickness_and_rain(self):
        for name, params in (("Frostbite", dict(energy=3)), ("Sickness", {}),
                             ("Rain of Stones", dict(rings=2, level=1))):
            with self.subTest(name=name):
                rules, _ = g3.compile_spell(name, skill=15, **params)
                rule = next(iter(rules.values()))
                seconds = rule.get("seconds", 1)
                plans = [CAST] + [IDLE, AUTO] * (seconds - 1) + [IDLE, AUTO]
                state, logs = self.run_rule(rule, plans)
                fired = [e for log in logs for e in events(log, "ability")
                         if e["actor"] == 1 and e["time"] == "main"]
                self.assertEqual(fired[0]["ability"], "MS")

    # The inherited multi-second tests run once, in their own module.
    for _name in [n for n in dir(MultiSecondCasting) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


if __name__ == "__main__":
    unittest.main()
