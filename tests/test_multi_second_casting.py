"""Multi-second casting: a rule with ``"seconds": N`` on the reference turn and the kernel turn.

GURPS Basic Set 4e p. B236 (Time Required): a spell that takes more than one
second is cast with consecutive Concentrate maneuvers, and the skill roll is
made at the end of the last; an unfinished spell may be aborted at no penalty.
Concentrate (p. B366): an active defense, injury or other distraction before
the end calls for a Will-3 roll, and a failure loses the spell. In the engine
the first main action starts the casting (unit record ``casting``), each own
turn's main action continues it, and the Nth fires the rule with its costs,
fatigue and effects. Another declared main action aborts it, a passed or lost
turn breaks it, and injury or a rolled active defense since the last second
calls for the Will-3 roll.

Every scene is stepped with ``roster.step`` and replayed on the kernel turn
with the reference's dice retained: logs and states must be identical.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters"),
                str(ROOT)]
import abilities as a, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SLOW = {"op": "mod", "target": "other", "stat": "accuracy", "value": -2, "until": "encounter",
        "group": "ms.test"}
CAST = {"main": "MS", "swift": "pass"}
AUTO = {"main": "auto", "swift": "pass"}
IDLE = {"main": "pass", "swift": "pass"}


def rule(seconds=3, **extra):
    return dict(time="main", seconds=seconds, fatigue=2, effects=[copy.deepcopy(SLOW)], **extra)


def dumps(x):
    return json.dumps(x, sort_keys=True)


def scene(spell=None, seed=0, will=None):
    """Rilvyr (index 1, IQ 12) casts "MS" at Arik; Arik attacks when told."""
    sheets = pit.prepare("measured", "default")
    state = r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)
    state["order"] = [1, 0]
    state["sheets"][1]["rules"]["MS"] = spell or rule()
    state["sheets"][1]["card"]["policy"].insert(0, "MS")
    state["sheets"][1]["card"]["native_attributes"] = {"iq": 12} if will is None else will
    # Arik acts only on his own main action: no opponent_end or reaction
    # strikes interrupt the casting unless a scene asks him to attack.
    rules = state["sheets"][0]["rules"]
    state["sheets"][0]["card"]["policy"] = [n for n in state["sheets"][0]["card"]["policy"]
                                            if rules[n]["time"] == "main"]
    state["units"][1]["native"].update(hp=900, max_hp=999)
    state["units"][0]["native"].update(hp=999)
    return state


def events(log, key):
    return [e for e in log["events"] if key in e]


class Validation(unittest.TestCase):
    def test_shapes(self):
        card = dict(scene()["sheets"][1]["card"])
        for good in (rule(), rule(seconds=10, manual=True)):
            a.validate_seconds(good)
        for bad in (rule(seconds=1), rule(seconds="3"), rule(seconds=2.5),
                    dict(rule(), time="swift"), rule(full_round=True)):
            with self.subTest(bad=bad), self.assertRaises((ValueError, KeyError, TypeError)):
                a.validate_seconds(bad)
        self.assertIn("seconds", a.KEYS)
        del card


@unittest.skipUnless(NATIVE, "Rust unavailable")
class MultiSecondCasting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same(self, state, plan):
        """One reference step, then both turns over its retained dice."""
        dice = r.step(copy.deepcopy(state), plan)[1]["dice"]
        taped = dict(copy.deepcopy(state), tape=[list(d) for d in dice], cursor=0)
        python, log = r.step(copy.deepcopy(taped), plan)
        with bridge.native(self.exe, "replay"):
            native, other = bridge.turn(copy.deepcopy(taped), plan)
        self.assertEqual(dumps(log), dumps(other))
        self.assertEqual(dumps(python), dumps(native))
        python.pop("tape", None)
        python.pop("cursor", None)
        return python, log

    def walk(self, state, plans):
        logs = []
        for plan in plans:
            state, log = self.same(state, plan)
            logs.append(log)
        return state, logs

    def slowed(self, state):
        return any(m["group"] == "ms.test" for m in state["units"][0]["mods"])

    def test_three_seconds_then_the_rule_fires(self):
        state, logs = self.walk(scene(), [CAST, IDLE, AUTO, IDLE, AUTO])
        self.assertEqual(events(logs[0], "casting"), [dict(actor=1, casting="MS", seconds=3, left=2)])
        self.assertFalse([e for e in events(logs[0], "ability") if e["actor"] == 1 and e["time"] == "main"])
        self.assertEqual(events(logs[2], "concentrating"), [dict(actor=1, concentrating="MS", left=1)])
        self.assertEqual([e["ability"] for e in events(logs[4], "ability") if e["time"] == "main"], ["MS"])
        self.assertTrue(self.slowed(state))
        self.assertNotIn("casting", state["units"][1])
        self.assertEqual(state["units"][1].get("fatigue"), 2)

    def test_fatigue_and_effects_wait_for_the_last_second(self):
        state, _ = self.walk(scene(), [CAST, IDLE, AUTO])
        self.assertFalse(self.slowed(state))
        self.assertFalse(state["units"][1].get("fatigue"))
        self.assertEqual(state["units"][1]["casting"]["left"], 1)

    def test_another_action_aborts(self):
        other = next(n for n, x in scene()["sheets"][1]["rules"].items()
                     if x["time"] == "main" and n != "MS" and not x.get("manual"))
        state, logs = self.walk(scene(), [CAST, IDLE, {"main": other, "swift": "pass"}])
        self.assertEqual(events(logs[2], "casting_lost"),
                         [dict(actor=1, casting_lost="MS", reason="aborted")])
        self.assertNotIn("casting", state["units"][1])
        self.assertFalse(state["units"][1].get("fatigue"))

    def test_a_passed_turn_breaks_concentration(self):
        state, logs = self.walk(scene(), [CAST, IDLE, IDLE])
        self.assertEqual(events(logs[2], "casting_lost"),
                         [dict(actor=1, casting_lost="MS", reason="no concentration")])
        self.assertNotIn("casting", state["units"][1])

    def test_injury_or_defense_calls_for_will_minus_three(self):
        rolled = 0
        for seed in range(16):
            with self.subTest(seed=seed):
                state, _ = self.walk(scene(seed=seed), [CAST, AUTO])
                casting = state["units"][1].get("casting")
                if casting is None:
                    continue
                distracted = (casting.get("distracted", False)
                              or state["units"][1]["native"]["hp"] < casting["hp"])
                state, (log,) = self.walk(state, [AUTO])
                rolls = events(log, "concentration_roll")
                if any(e.get("reason") == "turn lost" for e in log["events"]):
                    self.assertFalse(rolls)
                    continue
                self.assertEqual(bool(rolls), distracted)
                if rolls:
                    rolled += 1
                    (roll,) = rolls
                    self.assertEqual(roll["will"], 9)
                    self.assertEqual(roll["kept"], a.gurps_success(sum(roll["rolls"]), 9)[0])
                    if not roll["kept"]:
                        self.assertNotIn("casting", state["units"][1])
                        self.assertEqual(events(log, "casting_lost")[0]["reason"], "concentration")
        self.assertTrue(rolled, "no seed attacked the caster")

    def test_will_is_its_own_score_when_the_card_has_one(self):
        for seed in range(16):
            state, logs = self.walk(scene(seed=seed, will={"iq": 12, "will": 15}), [CAST, AUTO, AUTO])
            rolls = events(logs[2], "concentration_roll")
            if rolls:
                self.assertEqual(rolls[0]["will"], 12)
                return
        self.skipTest("no seed attacked the caster")

    def test_missing_will_refused_alike(self):
        for seed in range(16):
            state, _ = self.walk(scene(seed=seed, will={}), [CAST, AUTO])
            casting = state["units"][1].get("casting")
            if not casting or not (casting.get("distracted")
                                   or state["units"][1]["native"]["hp"] < casting["hp"]):
                continue
            try:
                r.step(copy.deepcopy(state), AUTO)
                continue  # the caster lost the turn (and the casting) first
            except ValueError:
                pass
            with bridge.native(self.exe):
                with self.assertRaises(ValueError) as python:
                    r.step(copy.deepcopy(state), AUTO)
                with self.assertRaises(ValueError) as native:
                    bridge.turn(copy.deepcopy(state), AUTO)
            self.assertEqual(str(python.exception), str(native.exception))
            self.assertEqual(str(native.exception), "concentration needs the caster's Will")
            return
        self.skipTest("no seed attacked the caster")

    def test_kernel_refuses_bad_shapes(self):
        for spell in (rule(seconds=1), dict(rule(), time="swift"), rule(full_round=True),
                      rule(seconds="3"), rule(ready_time=1), rule(ready_time=0)):
            with self.subTest(spell=spell):
                state = dict(scene(spell), tape=[], cursor=0)
                with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(state, CAST)
                self.assertEqual(str(caught.exception), "multi-second casting on MS")

    def test_reference_refuses_a_non_flag_ready_time(self):
        """ready_time is a JSON boolean on both engines: 1 and 0 are refused
        by the reference validator as the kernel refuses them."""
        for value in (1, 0, "yes"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "ready_time"):
                a.validate_seconds(rule(ready_time=value))
        a.validate_seconds(rule(ready_time=True))

    def test_two_second_gurps_spell_converts(self):
        """A converted two-second GURPS 3e spell (Magic Breathe Fire)
        carries ``seconds`` and fires on the second main action on both turns."""
        from importers import codex_gurps3e as g
        rules, receipt = g.compile_spell("Breathe Fire", skill=14, energy=2, attack=8)
        (spell,) = rules.values()
        self.assertEqual(spell["seconds"], 2)
        self.assertEqual(spell["fatigue"], 2)
        state = scene(spell)
        state, logs = self.walk(state, [CAST, IDLE, AUTO])
        self.assertEqual(events(logs[0], "casting")[0]["seconds"], 2)
        self.assertEqual([e["ability"] for e in events(logs[2], "ability") if e["time"] == "main"], ["MS"])
        self.assertEqual(state["units"][1].get("fatigue"), 2)

    def test_ready_time_skips_the_will_roll(self):
        """A GURPS 4e attack with Takes Extra Time readies (no Concentrate):
        injury during the Ready calls for no Will-3 roll."""
        from importers import gcs_gurps
        rules, _ = gcs_gurps.compile_trait("Innate Attack (Burning)", level=2, attack=8,
                                           modifiers=[{"name": "Takes Extra Time", "level": 1}])
        (attack,) = rules.values()
        self.assertEqual((attack["seconds"], attack["ready_time"]), (2, True))
        hit = 0
        for seed in range(16):
            state, (_, log) = self.walk(scene(dict(attack, manual=True), seed=seed), [CAST, AUTO])
            casting = state["units"][1].get("casting")
            if not casting or not (casting.get("distracted")
                                   or state["units"][1]["native"]["hp"] < casting["hp"]):
                continue
            state, (log,) = self.walk(state, [AUTO])
            self.assertFalse(events(log, "concentration_roll"))
            hit += 1
        self.assertTrue(hit, "no seed attacked the readying attacker")


D20 = {"bonus": 6, "spell_level": 3}


def d20_rule(seconds=3, **extra):
    """A 3.5 spell with a casting time of ``seconds`` rounds."""
    return dict(time="main", seconds=seconds, cost={"Faerie Fire": 1},
                cast_concentration=dict(D20), effects=[copy.deepcopy(SLOW)], **extra)


class D20Validation(unittest.TestCase):
    def test_shapes(self):
        a.validate_seconds(d20_rule())
        for bad in ({"bonus": 6}, {"bonus": "6", "spell_level": 3},
                    {"bonus": 6, "spell_level": 11}, {"bonus": 6, "spell_level": 3, "x": 1}, 6):
            with self.subTest(bad=bad), self.assertRaises((ValueError, KeyError, TypeError)):
                a.validate_seconds(dict(d20_rule(), cast_concentration=bad))
        with self.assertRaises(ValueError):
            a.validate_seconds(d20_rule(ready_time=True))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class D20MultiRoundCasting(MultiSecondCasting):
    """A 3.5 spell of several rounds' casting time: the SRD 3.5
    Concentration check for damage while casting (DC 10 + damage + spell
    level) instead of GURPS Will-3; a failure loses the spell and its slot."""

    def test_rounds_then_the_rule_fires_and_pays(self):
        state, logs = self.walk(scene(d20_rule(), will={}), [CAST, IDLE, AUTO, IDLE, AUTO])
        self.assertTrue(self.slowed(state))
        self.assertEqual(state["units"][1]["left"]["Faerie Fire"], 0)
        self.assertFalse(any(events(log, "concentration_roll") for log in logs))

    def test_damage_calls_for_a_concentration_check(self):
        checked = lost = kept = 0
        for seed in range(24):
            with self.subTest(seed=seed):
                state, _ = self.walk(scene(d20_rule(), seed=seed, will={}), [CAST, AUTO])
                casting = state["units"][1].get("casting")
                if casting is None:
                    continue
                damage = casting["hp"] - state["units"][1]["native"]["hp"]
                state, (log,) = self.walk(state, [AUTO])
                if any(e.get("reason") == "turn lost" for e in log["events"]):
                    continue
                checks = [e for e in events(log, "concentration") if e.get("interrupted") == "MS"]
                self.assertFalse(events(log, "concentration_roll"))
                self.assertEqual(bool(checks), damage > 0)
                if not checks:
                    continue
                checked += 1
                (check,) = checks
                self.assertEqual(check["dc"], 10 + damage + 3)
                if check["concentration"] < check["dc"]:
                    lost += 1
                    self.assertNotIn("casting", state["units"][1])
                    self.assertEqual(state["units"][1]["left"]["Faerie Fire"], 0)
                    self.assertEqual(events(log, "casting_lost")[0]["reason"], "concentration")
                else:
                    kept += 1
                    self.assertEqual(state["units"][1]["left"]["Faerie Fire"], 1)
        self.assertTrue(checked, "no seed damaged the caster")

    def test_kernel_refuses_bad_d20_shapes(self):
        for bad in ({"bonus": 6}, {"bonus": 6, "spell_level": 11}):
            spell = dict(d20_rule(), cast_concentration=bad)
            state = dict(scene(spell, will={}), tape=[], cursor=0)
            with bridge.native(self.exe), self.assertRaises(bridge.Unsupported):
                bridge.turn(state, CAST)
        spell = dict(d20_rule())
        del spell["seconds"]
        state = dict(scene(spell, will={}), tape=[], cursor=0)
        with bridge.native(self.exe), self.assertRaises(bridge.Unsupported):
            bridge.turn(state, CAST)

    # The GURPS-only cases of the parent class are not rerun here.
    test_three_seconds_then_the_rule_fires = None
    test_fatigue_and_effects_wait_for_the_last_second = None
    test_injury_or_defense_calls_for_will_minus_three = None
    test_will_is_its_own_score_when_the_card_has_one = None
    test_missing_will_refused_alike = None
    test_kernel_refuses_bad_shapes = None
    test_reference_refuses_a_non_flag_ready_time = None
    test_two_second_gurps_spell_converts = None
    test_ready_time_skips_the_will_roll = None
    test_another_action_aborts = None
    test_a_passed_turn_breaks_concentration = None


if __name__ == "__main__":
    unittest.main()
