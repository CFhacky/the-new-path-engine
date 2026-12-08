"""Skill and ability-check modifiers on the reference turn and the kernel turn.

A ``mod`` op may name ``skill.<name>``, ``skill.*``, ``check.<ability>`` or
``check.*`` (abilities.SKILL_NAMES, D35E's skill labels). Wherever the turn
rolls a skill or an ability check the active modifiers apply: the named stat
plus the ``*`` stat, the way D35E adds every subtarget's change into one
changeBonus (module/actor/entity.js:3058-3059, 3100). Skill modifiers never
reach ability checks and check modifiers never reach skills
(rollAbilityTest, entity.js:5740).

Each scene gives the actors modifiers, records the fight on ``roster.step``
and replays it on the kernel turn with the reference's dice retained
(``combat_log.replay``: events, dice, rejected declarations and the final
state must match). An unknown skill or ability name is a ValueError
("unknown modifier") in both engines.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters"),
                str(ROOT / "examples" / "roster")]
import abilities as a, combat_log as cl, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
import test_native_invisibility as INV  # noqa: E402
import test_native_turn as NT  # noqa: E402

SEEDS = range(8)


def mod(stat, value, group=None):
    return dict(stat=stat, value=value, group=group or stat, until="start", expiry=999)


def given(state, who, *mods):
    """``mods`` on the actor named ``who`` for the whole fight."""
    k = [x["id"] for x in state["actors"]].index(who)
    state["units"][k]["mods"].extend(copy.deepcopy(list(mods)))
    return state


def alternatives(plans):
    """A planner over lists of alternatives; {} closes every list."""
    def planner(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return (plans[done] if done < len(plans) else []) + [{}]
    return planner


def events(trace):
    return [x["event"] for e in trace["attempts"] if e["kind"] == "turn" for x in e["events"] if "event" in x]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class SkillMods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, planner, limit=40):
        """The fight on roster.step, replayed on the kernel turn."""
        trace, _, _ = cl.record(copy.deepcopy(state), planner, limit=limit, step=r.step)
        with bridge.native(self.exe, "replay"):
            check = cl.replay(trace, copy.deepcopy(state), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        return events(trace)

    def test_validation(self):
        for stat in ("skill.listen", "skill.knowledge_arcana", "skill.truespeak", "skill.*",
                     "check.str", "check.*"):
            a.validate_effect(dict(op="mod", stat=stat, value=2), {})
        self.assertEqual(a.SKILL_NAMES["move_silently"], "Move Silently")
        self.assertEqual(a.SKILL_ABILITY["tumble"], "dex")

    def test_concentration(self):
        """Damage while casting: the Concentration check (roster.concentration_check)."""
        seen = set()
        for value in (6, -8):
            for seed in SEEDS:
                with self.subTest(value=value, seed=seed):
                    state = given(NT.caster_duel(seed), "Evoker", mod("skill.concentration", value),
                                  mod("skill.*", 1, "all"), mod("check.con", 50))
                    for e in self.parity(state, alternatives([[p] for p in NT.CASTING])):
                        if "concentration" in e and "interrupted" in e:
                            # check.con never reaches the skill.
                            self.assertEqual(e.get("skill_mod"), value + 1)
                            seen.add(value)
        self.assertEqual(seen, {6, -8})

    def test_casting_concentration(self):
        """Damage during a 1-round casting (roster.casting_concentration)."""
        seen = 0
        for seed in range(12):
            with self.subTest(seed=seed):
                state = given(cl.summon_state(dict(cl.SUMMON, seed=seed, gap=5)), "Evoker",
                              mod("skill.concentration", -4))
                plans = [[{"main": "Summon Monster I"}]] + [[]] * 6
                for e in self.parity(state, alternatives(plans), limit=8):
                    if "concentration" in e:
                        self.assertEqual(e["skill_mod"], -4)
                        seen += 1
        self.assertGreater(seen, 0)

    def test_tumble(self):
        seen = set()
        for scene in ("tumble", "tumble-fast", "tumble-past"):
            setup, plans = NT.SCENES[scene]
            for seed in SEEDS:
                with self.subTest(scene=scene, seed=seed):
                    state = NT.build(dict(setup, seed=seed))
                    for who in [x["id"] for x in state["actors"]]:
                        given(state, who, mod("skill.tumble", 3), mod("skill.*", -1, "all"),
                              mod("skill.listen", 40), mod("check.dex", 40))
                    for e in self.parity(state, alternatives(plans)):
                        if "tumble" in e:
                            self.assertEqual(e["skill_mod"], 2)
                            self.assertEqual(e["tumble"], e["face"] + e["bonus"] + 2 - e["speed_penalty"])
                            seen.add(e["success"])
        self.assertEqual(seen, {True, False})

    def test_hearing(self):
        first = dict(move=[30, 0, 0], main="pass")
        plans = [[first], [{}], [first], INV.ATTACK_HOB, [{}]]
        seen = set()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                state = INV.duel(seed, hob=dict(invisible=True))
                given(state, "Evoker", mod("skill.listen", 4), mod("skill.spot", 30))
                given(state, "Hob", mod("skill.move_silently", -3), mod("skill.*", 1, "all"))
                for e in self.parity(state, alternatives(plans), limit=8):
                    if "listen" in e and e.get("result") != "unresolved":
                        self.assertEqual(e["skill_mod"], 4)
                        if e["move_silently"]:
                            ms = e["move_silently"]
                            self.assertEqual(ms["skill_mod"], -2)
                            self.assertEqual(ms["total"], ms["face"] + ms["bonus"] - 2)
                        seen.add(e["result"])
        self.assertTrue(len(seen) >= 2, seen)

    def test_trip(self):
        tries = [{"main": "Trip", "power_attack": 2}, {"main": "Trip"}]
        seen = set()
        for seed in (1, 6, 8, 11):
            setup = dict(fixture="pit", mode="talons", school="default", gap=5, seed=seed, adaptive=True,
                         trace=True)
            state = cl.pit_state(setup)
            ids = [x["id"] for x in state["actors"]]
            given(state, ids[0], mod("check.str", 2), mod("check.*", 1, "all"), mod("skill.*", 30))
            given(state, ids[1], mod("check.dex", 3), mod("check.*", -1, "all"))
            with self.subTest(seed=seed):
                for e in self.parity(state, pit_planner("talons", 10, {k: tries for k in range(10)})):
                    if e.get("contest") == "trip":
                        self.assertEqual(e["check_mod"], 3)
                        self.assertIn("opposed_check_mod", e)
                        seen.add(e["total"] > e["opposed"])
        self.assertEqual(seen, {True, False})

    def test_release(self):
        seen = []
        for seed in (29, 30):
            setup = dict(fixture="pit", mode="control", school="default", gap=5, seed=seed, adaptive=True,
                         trace=True)
            state = cl.pit_state(setup)
            ids = [x["id"] for x in state["actors"]]
            for who in ids:
                given(state, who, mod("check.str", 2), mod("skill.escape_artist", 40))
            with self.subTest(seed=seed):
                for e in self.parity(state, pit_planner("control", 200), limit=200):
                    if "escape" in e:
                        self.assertEqual(e["check_mod"], 2)
                        seen.append(e["escape"] >= e["dc"])
                    if e.get("contest") == "hold":
                        self.assertNotIn("check_mod", e)  # a grapple check, not an ability check
        self.assertIn(True, seen)

    def test_insightful_strike(self):
        """Insightful Strike's damage is d20 + Concentration, with its modifiers."""
        tries = [{"main": "Insightful Strike"}]
        struck = 0
        for seed in range(6):
            setup = dict(fixture="pit", mode="measured", school="default", gap=5, seed=seed, adaptive=True,
                         trace=True)
            state = cl.pit_state(setup)
            for who in [x["id"] for x in state["actors"]]:
                given(state, who, mod("skill.concentration", 7), mod("check.wis", 40))
            with self.subTest(seed=seed):
                trace, _, _ = cl.record(copy.deepcopy(state), pit_planner("measured", 8, {k: tries for k in range(8)}),
                                        limit=40, step=r.step)
                with bridge.native(self.exe, "replay"):
                    check = cl.replay(trace, copy.deepcopy(state), step=bridge.turn)
                self.assertFalse(check["diverged"], check)
                struck += sum(1 for e in trace["attempts"] if e["kind"] == "turn" and e["plan"] == tries[0])
        self.assertGreater(struck, 0)

    def test_unknown_names_are_refused(self):
        for stat in ("skill.pick_pocket", "check.luck", "skill.", "check.", "skill.Listen"):
            effect = dict(op="mod", stat=stat, value=2)
            with self.subTest(stat=stat):
                with self.assertRaises(ValueError) as caught:
                    a.validate_effect(effect, {})
                self.assertEqual(str(caught.exception), "unknown modifier")
                # The kernel refuses the same rule, and the same stat on a state modifier.
                good = pit.prepare("measured", "default")
                state = r.start(good, pit.actors(good, 5, None, False), 0, True)
                state["order"] = [1, 0]
                carried = copy.deepcopy(state)
                carried["sheets"][1]["rules"]["Bad"] = {"time": "main", "effects": [effect]}
                carried["sheets"][1]["card"]["policy"].append("Bad")
                held = given(copy.deepcopy(state), state["actors"][1]["id"], mod(stat, 1))
                for s, plan in ((carried, {"main": "Bad"}), (held, {})):
                    s = dict(s, tape=[], cursor=0)
                    with bridge.native(self.exe), self.assertRaises(ValueError) as caught:
                        bridge.turn(s, plan)
                    self.assertNotIsInstance(caught.exception, bridge.Unsupported)
                    self.assertEqual(str(caught.exception), "unknown modifier")
        # Any other unread stat stays an explicit kernel refusal.
        state = r.start(pit.prepare("measured", "default"),
                        pit.actors(pit.prepare("measured", "default"), 5, None, False), 0, True)
        held = given(dict(state, tape=[], cursor=0), state["actors"][1]["id"], mod("speed", 1))
        with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(held, {})
        self.assertEqual(str(caught.exception), "modifier stat speed")


def pit_planner(mode, turns, extra=None):
    return cl.pit_planner(mode, turns, extra)


if __name__ == "__main__":
    unittest.main()
