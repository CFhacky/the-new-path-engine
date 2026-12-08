"""The dazed condition on the reference turn and the kernel turn.

{op: "mod", stat: "dazed", value: 1} (abilities.py DAZED): the holder takes
no actions while the modifier lasts -- its own turn is lost, its abilities
and reactions are refused and it makes no attack of opportunity -- but,
unlike "skip", it keeps its defenses: no All-Out gate (its active defense
still rolls), no lost Dexterity bonus, and evasion still applies.

Sources: OpenTemple sp-Daze (vendor/opentemple/Core/Systems/D20/Conditions/
SpellEffects.cs:1046-1063: turnBasedStatusInitNoActions,
CommonConditionCallbacks.cs:992-1000; QUE_AOOPossible false; no GetAC
handler, no QUE_Helpless) against Stunned (StatusEffects.cs:559-573:
QUE_Helpless, AcBonusCapper); D35E's Dazed journal (vendor/d35e/packs/
conditions.db:35, "can take no actions, but has no penalty to AC").

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical, key order
included.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, characters, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal, turns, with_tape  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
SEEDS = range(10)


def condition(stat="dazed", turns_=1, **extra):
    return dict(op="mod", target="other", stat=stat, value=1, group="test." + stat,
                until="end", turns=turns_, **extra)


def scene(seed, rule, hob=(5, 0, 0), trace=True):
    """The evoker against a hobgoblin, with ``rule`` as its "Daze" ability."""
    sheets = [characters.compile_files([CONTROLS / "evoker.json"]),
              characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])]
    sheets[0]["rules"]["Daze"] = dict(time="main", manual=True, cost={}, effects=[rule])
    sheets[0]["card"]["policy"].append("Daze")
    people = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
              dict(id="Hob", team="b", position=list(hob), speed=30,
                   standard=["Longsword"], opportunity="auto")]
    state = r.start(sheets, people, seed, scoped=True)
    if trace:
        state["trace_choices"] = True
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 80
    return state


def events(logs):
    return [e for _, log in logs for e in log["events"]]


FIRE_HALF = dict(op="energy", target="other", kind="fire", value="3d6", save="ref", dc=40, half=True)


def with_burn(state):
    """A "Burn" ability (Reflex half fire) for the evoker and evasion for the
    hobgoblin, held all encounter."""
    state["sheets"][0]["rules"]["Burn"] = dict(time="main", manual=True, cost={}, effects=[FIRE_HALF])
    state["sheets"][0]["card"]["policy"].append("Burn")
    state["units"][1]["mods"].append(dict(stat="evasion", value=1, group="test.evasion",
                                          until="encounter", expiry=0))
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Dazed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = with_tape(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a_, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a_), dumps(b))
            self.assertEqual(json.dumps(a_), json.dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def test_lost_turn_then_acts_again(self):
        """Dazed for one turn: the hobgoblin's next turn is lost (traced to
        the daze group), the one after is its own."""
        plans = [{"main": "Daze"}, {"main": "Longsword"}, {"main": "pass"}, {"main": "Longsword"}]
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, condition()), plans)
                self.assertEqual(logs[1][1]["events"], [dict(actor=1, turn_suppression=["test.dazed"])])
                self.assertEqual(logs[1][0]["units"][1]["mods"], [])
                self.assertIn(dict(actor=1, ability="Longsword", time="main", cost={}),
                              logs[3][1]["events"])

    def test_defense_kept_unlike_skip(self):
        """A strike on a dazed hobgoblin meets its active defense; on a
        "skip" hobgoblin the All-Out gate removes it. AC is the same."""
        plans = [{"main": "Daze"}, {"main": "Longsword"}, {"main": "Quarterstaff"}]
        seen = {"dazed": 0, "skip": 0}
        for stat in seen:
            for seed in range(40):
                with self.subTest(stat=stat, seed=seed):
                    logs = self.parity(scene(seed, condition(stat, turns_=2)), plans)
                    strike = [e for e in logs[2][1]["events"] if e.get("attacker") == "Evoker"]
                    self.assertEqual(len(strike), 1)
                    self.assertEqual(strike[0]["target_ac"], 15)
                    if strike[0]["hit_chassis"] and not strike[0]["confirmed_crit"]:
                        seen[stat] += 1
                        self.assertEqual(strike[0].get("defense_rolled", False), stat == "dazed")
        self.assertGreater(seen["dazed"], 0)
        self.assertGreater(seen["skip"], 0)

    def test_no_attack_of_opportunity(self):
        """The evoker walks out of the dazed hobgoblin's reach: no attack of
        opportunity. Undazed, the same walk provokes one."""
        for stat, plans in (("dazed", [{"main": "Daze"}, {"main": "Longsword"},
                                       {"main": "pass", "move": [-30, 0, 0]}]),
                            (None, [{"main": "pass"}, {"main": "pass"},
                                    {"main": "pass", "move": [-30, 0, 0]}])):
            for seed in SEEDS:
                with self.subTest(stat=stat, seed=seed):
                    logs = self.parity(scene(seed, condition(turns_=2)), plans)
                    swings = [e for e in logs[2][1]["events"] if e.get("attacker") == "Hobgoblin Warrior"]
                    self.assertEqual(bool(swings), stat is None)

    def test_evasion_kept_unlike_skip(self):
        """A Reflex-half energy effect on a dazed hobgoblin with evasion: the
        evasion window stays open (a saved Reflex takes nothing); under
        "skip" it closes."""
        plans = [{"main": "Daze"}, {"main": "Longsword"}, {"main": "Burn"}]
        for stat in ("dazed", "skip"):
            for seed in SEEDS:
                with self.subTest(stat=stat, seed=seed):
                    state = with_burn(scene(seed, condition(stat, turns_=2)))
                    for rule in state["sheets"][0]["rules"]["Burn"]["effects"]:
                        rule["dc"] = 1
                    logs = self.parity(state, plans)
                    evaded = dict(actor=1, effect="evasion", value=0) in logs[2][1]["events"]
                    self.assertEqual(evaded, stat == "dazed")


class Validation(unittest.TestCase):
    def test_modifier_stat(self):
        self.assertTrue(a.modifier_stat("dazed"))
        a.validate_effect(condition(), {})
        a.validate_effect(condition(save="will", dc=14), {})
