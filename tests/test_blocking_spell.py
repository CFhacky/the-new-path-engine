"""Blocking spells: a spell roll that cancels one attack, on the reference turn and the kernel turn.

GURPS Basic Set 3e (revised) p. 149 and 4e p. B241: a Blocking spell is cast
instantly as a defense against an attack about to land; only one may be cast
per turn, and its energy is paid whether or not it works. In the engine it is
a "before" rule whose only effect is a native_check (the spell roll) holding
{"op": "cancel"} (abilities.blocking_cancel): on a success the attack misses.
The rule spends the defender's reaction and pays its fatigue. A missile-only
spell (Deflect Missile) carries ranged_trigger; a parry (Iron Arm) carries
melee_trigger, which the before window now answers (melee_contact).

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

AUTO = {"main": "auto", "swift": "pass"}
CANCEL = {"op": "cancel"}


def block(skill=30, **extra):
    return dict(time="before", fatigue=2,
                effects=[dict(op="native_check", skill=skill, effects=[dict(CANCEL)])], **extra)


def dumps(x):
    return json.dumps(x, sort_keys=True)


def scene(spell, seed=0):
    """Arik (index 0) attacks Rilvyr (index 1), who holds the blocking spell "BS"."""
    sheets = pit.prepare("measured", "default")
    state = r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)
    state["order"] = [0, 1]
    state["sheets"][1]["rules"]["BS"] = spell
    state["sheets"][1]["card"]["policy"].insert(0, "BS")
    rules = state["sheets"][0]["rules"]
    state["sheets"][0]["card"]["policy"] = [n for n in state["sheets"][0]["card"]["policy"]
                                            if rules[n]["time"] == "main"]
    state["units"][1]["native"].update(hp=900, max_hp=999)
    state["units"][0]["native"].update(hp=999)
    return state


def events(log, key):
    return [e for e in log["events"] if key in e]


def fired(log):
    return [e for e in events(log, "ability") if e["actor"] == 1 and e["ability"] == "BS"]


def card(rule):
    """A minimal compiled card holding one rule, for the sheet validator."""
    return dict(rule=rule)


class Validation(unittest.TestCase):
    def test_shapes(self):
        rule = block()
        for e in rule["effects"]:
            a.validate_effect(e, {})
        self.assertTrue(a.blocking_rule(rule["effects"]))
        # A cancel nested anywhere but a spell roll stays refused.
        for bad in (dict(op="check", dc=10, effects=[dict(CANCEL)]),
                    dict(op="quick_contest", target="other", skill=12, resist="ht",
                         effects=[dict(CANCEL)]),
                    dict(op="native_check", skill=12, effects=[dict(CANCEL, target="self")])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.validate_effect(bad, {})
        self.assertFalse(a.blocking_rule([dict(op="native_check", skill=12,
                                               effects=[dict(CANCEL), dict(op="heal", value=1)])]))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class BlockingSpell(unittest.TestCase):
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

    def run_seeds(self, spell, seeds=range(12)):
        out = []
        for seed in seeds:
            with self.subTest(seed=seed):
                state, log = self.same(scene(spell, seed), AUTO)
                out.append((state, log))
        return out

    def test_a_made_spell_roll_cancels_the_attack(self):
        cancelled = 0
        for state, log in self.run_seeds(block(skill=30)):
            uses = fired(log)
            if not uses:
                continue
            self.assertEqual(uses[0]["time"], "before")
            checks = [e for e in log["events"] if e.get("system") == "GURPS"]
            self.assertTrue(checks)
            self.assertEqual(state["units"][1].get("fatigue"), 2 * len(uses))
            if checks[0]["success"]:
                cancelled += 1
                # The strike the spell answered misses (the cancel's "phase").
                at = next(k for k, e in enumerate(log["events"]) if e.get("effect") == "cancel")
                strike = next(e for e in log["events"][at:] if "attacker" in e)
                self.assertEqual((strike["result"], strike["damage_dealt"]), ("phase", 0))
        self.assertTrue(cancelled, "no seed brought the blocking spell up")

    def test_a_failed_spell_roll_still_costs(self):
        for state, log in self.run_seeds(block(skill=-20)):
            for e in log["events"]:
                if e.get("system") == "GURPS":
                    self.assertFalse(e["success"])
            self.assertEqual(state["units"][1].get("fatigue", 0), 2 * len(fired(log)))

    def test_missile_only_spells_ignore_melee(self):
        for _, log in self.run_seeds(block(ranged_trigger=True)):
            self.assertFalse(fired(log))

    def test_parrying_spells_answer_melee(self):
        seen = False
        for _, log in self.run_seeds(block(melee_trigger=True)):
            seen = seen or bool(fired(log))
        self.assertTrue(seen, "the melee-only blocking spell never answered a melee attack")

    def test_kernel_refuses_other_nestings(self):
        bad = dict(time="before", fatigue=1,
                   effects=[dict(op="check", dc=10, effects=[dict(CANCEL)])])
        state = scene(bad)
        with bridge.native(self.exe):
            with self.assertRaises(bridge.Unsupported) as refused:
                bridge.turn(copy.deepcopy(state), AUTO)
        self.assertEqual(str(refused.exception), "nested cancel on BS")


if __name__ == "__main__":
    unittest.main()
