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
("unknown modifier") when a sheet compiles (abilities.validate_effect); a
state that already carries one runs on the reference, and the kernel hands
it back (bridge.Unsupported) instead of raising.

Modifiers with a bonus type consolidate across sources the way D35E's
_parseChange does (module/actor/entity.js:338-346): untyped, dodge and
penalty add, any other type keeps its best bonus and worst penalty, and a
"<type>/<pool>" type consolidates apart.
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


def mod(stat, value, group=None, bonus=None):
    record = dict(stat=stat, value=value, group=group or stat, until="start", expiry=999)
    return dict(record, bonus=bonus) if bonus else record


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
                # A state that already carries the stat (a rule, or a unit
                # modifier) runs on the reference, which never reads it; the
                # kernel hands the turn back instead of raising.
                carried, held = self.carrying(effect, mod(stat, 1))
                for s, plan in ((carried, {"main": "Bad"}), (held, {})):
                    r.step(copy.deepcopy(s), plan)  # live dice: the reference runs the turn
                    with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                        bridge.turn(dict(copy.deepcopy(s), tape=[], cursor=0), plan)
                    self.assertEqual(str(caught.exception), "modifier stat " + stat)
        # Any other unread stat stays an explicit kernel refusal.
        state = r.start(pit.prepare("measured", "default"),
                        pit.actors(pit.prepare("measured", "default"), 5, None, False), 0, True)
        held = given(dict(state, tape=[], cursor=0), state["actors"][1]["id"], mod("speed.swim", 1))
        with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(held, {})
        self.assertEqual(str(caught.exception), "modifier stat speed.swim")


    def carrying(self, effect, unit_mod):
        """The pit duel with ``effect`` as the second actor's rule "Bad" and,
        separately, ``unit_mod`` on that actor."""
        good = pit.prepare("measured", "default")
        state = r.start(good, pit.actors(good, 5, None, False), 0, True)
        state["order"] = [1, 0]
        carried = copy.deepcopy(state)
        carried["sheets"][1]["rules"]["Bad"] = {"time": "main", "effects": [effect]}
        carried["sheets"][1]["card"]["policy"].append("Bad")
        held = given(copy.deepcopy(state), state["actors"][1]["id"], unit_mod)
        return carried, held

    def test_bonus_types(self):
        """Typed modifiers from different sources: Heroism (+2 morale) and
        Greater Heroism (+4 morale) give +4, as D35E gives; untyped adds."""
        for seed in SEEDS:
            with self.subTest(seed=seed):
                setup, plans = NT.SCENES["tumble"]
                state = NT.build(dict(setup, seed=seed))
                for who in [x["id"] for x in state["actors"]]:
                    given(state, who,
                          mod("skill.*", 2, "heroism", "morale"),
                          mod("skill.*", 4, "greater heroism", "morale"),
                          mod("skill.tumble", 1, "untyped"),
                          mod("skill.tumble", 2, "dex skills", "morale/dexSkills"),
                          mod("skill.tumble", 3, "luck a", "luck"),
                          mod("skill.tumble", 1, "luck b", "luck"),
                          mod("skill.tumble", -2, "luck c", "luck"),
                          mod("skill.tumble", -1, "luck d", "luck"))
                tumbles = [e for e in self.parity(state, alternatives(plans)) if "tumble" in e]
                self.assertTrue(tumbles)
                for e in tumbles:
                    # skill.*: 4; skill.tumble: 1 + 2 + (3 - 2)
                    self.assertEqual(e["skill_mod"], 8)
        self.assertEqual(a.mod_total([dict(value=2, bonus="morale"), dict(value=4, bonus="morale"),
                                      dict(value=1), dict(value=-1, bonus="penalty"),
                                      dict(value=-1, bonus="penalty")]), 3)

    def test_bonus_type_on_mod_op(self):
        """A mod op's bonus type reaches the unit's modifier in both engines."""
        effect = dict(op="mod", stat="skill.tumble", value=2, bonus="morale", until="encounter")
        a.validate_effect(effect, {})
        for bad in (3, "Morale", "morale/", ""):
            with self.subTest(bonus=bad), self.assertRaises(ValueError):
                a.validate_effect(dict(effect, bonus=bad), {})
        carried, _ = self.carrying(dict(effect, group="psych"), mod("skill.tumble", 1))
        state, _ = r.step(copy.deepcopy(carried), {"main": "Bad"})
        mods = [m for m in state["units"][1]["mods"] if m["group"] == "psych"]
        self.assertEqual([m.get("bonus") for m in mods], ["morale"])
        # The same turn on the kernel, with the reference's dice: events,
        # dice and the final state (the typed modifier record) match.
        for seed in SEEDS:
            with self.subTest(seed=seed):
                start = copy.deepcopy(carried)
                start["seed"] = seed
                self.parity(start, alternatives([[{"main": "Bad"}]]), limit=6)

class Converters(unittest.TestCase):
    """What the converters emit for skill and check sources."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "scripts" / "importers"))
        import d35e_import, other_editions
        cls.d, cls.oe = d35e_import, other_editions

    def test_condition_buffs_are_the_condition(self):
        """A commonbuff named after a condition compiles as the condition,
        or is refused with the condition's reason."""
        d = self.d
        buff, _, _ = d.compile_entry("commonbuffs", "Dazzled")
        condition, _ = d.compile_condition("Dazzled")
        key = lambda effects: sorted((e["stat"], e["value"]) for e in effects)  # noqa: E731
        self.assertEqual(key(buff["effects"]), key(condition["effects"]))
        self.assertIn(("accuracy", -1), key(buff["effects"]))
        with self.assertRaises(d.Unsupported) as as_condition:
            d.compile_condition("Blinded")
        with self.assertRaises(d.Unsupported) as as_buff:
            d.compile_entry("commonbuffs", "Blinded")
        self.assertEqual(as_buff.exception.tag, as_condition.exception.tag)
        with self.assertRaises(d.Unsupported) as stunned:
            d.compile_entry("commonbuffs", "Stunned")
        self.assertEqual(stunned.exception.tag, "source: condition bound to engine state")

    def test_d35e_bonus_types(self):
        heroism, _, _ = self.d.compile_entry("commonbuffs", "Heroism")
        greater, _, _ = self.d.compile_entry("commonbuffs", "Heroism, Greater")
        skills = [e for e in heroism["effects"] + greater["effects"] if e["stat"] == "skill.*"]
        self.assertEqual([(e["value"], e["bonus"]) for e in skills], [(2, "morale"), (4, "morale")])
        self.assertEqual(a.mod_total(skills), 4)
        saves = [e for e in heroism["effects"] if e["stat"] == "fort"]
        self.assertEqual(saves[0]["bonus"], "morale/allSavingThrows")

    def test_tricalc_summary_guards(self):
        oe = self.oe
        refused = {
            ("Armbands of Might", "Magic Item Compendium"):
                "source: structured effects omit the ability-check modifier its summary states",
            ("Stability Weights", None):
                "source: structured effects omit the ability-check modifier its summary states",
            ("Crampons", None): "conditional modifier",
            ("Bit and Bridle of Griffonriding", None): "conditional modifier",
            ("Goggles of Minute Seeing (3.0e)", None): "conditional modifier",
            ("Hideous", None): "conditional modifier",
            ("Military Saddle", None): "conditional modifier",
        }
        for (name, book), tag in refused.items():
            with self.subTest(name=name), self.assertRaises(oe.Unsupported) as caught:
                oe.compile_item(name, book=book)
            self.assertEqual(caught.exception.tag, tag)
        # Unconditional skill bonuses still convert, typed.
        for name, stat in (("Ring of Climbing", "skill.climb"), ("Ring of Jumping (3.0e)", "skill.jump"),
                           ("Clamp", "skill.concentration")):
            with self.subTest(name=name):
                rule, _ = oe.compile_item(name)
                self.assertEqual([e["stat"] for e in rule["effects"]], [stat])
        rule, _ = oe.compile_item("Ring of Climbing")
        self.assertEqual(rule["effects"][0]["bonus"], "competence")


def pit_planner(mode, turns, extra=None):
    return cl.pit_planner(mode, turns, extra)


if __name__ == "__main__":
    unittest.main()
