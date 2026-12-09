"""Summons beyond one creature per casting, and concentration-duration summons.

Two keys on the ``summon`` effect (abilities.validate_effect):

- ``count`` (SUMMON_COUNT): an int or dice. The casting brings that many of
  the creatures the encounter declares for the caster (``summoned_by``), in
  the encounter's summons order; fewer when fewer are left. The dice are the
  D35E summoning roll tables' count formulas ("1d3", "1d4+1": the
  ``data.summon`` rows of vendor/d35e-community/packs/spells.db's Summon
  Monster and Summon Nature's Ally records) and the SRD texts' lower-level
  options. The converters write one rule per option: combat_spells
  ``count``, d35e_import ``summon_from``; the Codex's Spider Plague summons 5.
- ``concentration`` (SUMMON_CONCENTRATION): the duration is concentration,
  up to ``duration`` rounds, and the creatures stay ``concentration`` rounds
  after it stops ("Concentration, up to 1 round/level + 1 round"). OpenTemple's
  sp-Concentrating condition decides what stops it: its caster killed
  (SpellEffects.cs:68), an action that breaks concentration, which a cast
  spell or an attack is and a move is not (SpellEffectCallbacks2.cs:4369-4407,
  D20ActionDef.cs:842-849; here a main-time rule the caster fires), and a
  failed Concentration check against DC 10 + damage + spell level when it is
  hurt (SpellEffectCallbacks.cs:4047-4066).

The cast records the rule that fired, by name (roster.Turn.summon), so
one sheet can hold a spell's options side by side.

Each scene steps ``roster.step`` and ``kernel_bridge.turn`` on the
reference's retained dice and compares state and log turn by turn.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "characters"
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"), str(EX)]
import abilities as a, combat_spells as cs, d35e_import as d, kernel_bridge as bridge  # noqa: E402
import roster as r, sheets  # noqa: E402
from scripts.importers import codex_dnd35_spell as codex  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_summons_roster import acting, dumps, taped  # noqa: E402

CONTROLS = EX / "controls"


def params(level, spell_level, **extra):
    return dict(level=level, spell_level=spell_level, concentration=level + 3,
                cost={f"slot{spell_level}": 1}, **extra)


def caster(spells, spell_level):
    """The control evoker with ``spells`` ({label: (route, name, level, extra)})
    and its staff."""
    sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
    abilities = {"Quarterstaff": sheet["abilities"]["Quarterstaff"]}
    castings = {}
    for label, (route, name, level, extra) in spells.items():
        p = params(level, spell_level, **extra)
        if route == "codex":
            rule, receipt = codex.compile_entry(name, **p)
            abilities[label] = rule
            castings[label] = codex.casting(receipt)
        else:
            key = {"combat_spells": "transcription", "d35e": "d35e"}[route]
            abilities[label] = {key: name, "params": p}
    sheet["abilities"] = abilities
    sheet["pools"] = {f"slot{spell_level}": {"max": 3, "reset": "day"}}
    report = a.validate(sheets.compile_sheet([sheet]))
    assert not report["errors"], report["errors"]
    report.setdefault("castings", {}).update(castings)
    return report


def scene(report, seed, rats=1, gap=30, hob_hp=1000):
    """The caster and ``rats`` declared dire rats against a hobgoblin."""
    import characters

    rat, hob = (characters.compile_files([CONTROLS / f"{n}.json"])
                for n in ("dire-rat", "hobgoblin-warrior"))
    actors = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30)]
    actors += [dict(id=f"Rat{k}", team="a", position=[gap - 5, 5 * k, 0], summoned_by="Evoker")
               for k in range(1, rats + 1)]
    actors.append(dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"]))
    state = r.start([report] + [rat] * rats + [hob], actors, seed, scoped=True)
    state["units"][-1]["native"]["hp"] = hob_hp
    return state


def turns(state):
    k = [x["id"] for x in state["actors"]].index("Evoker")
    return state["units"][k]["turns"]


def cast_once(label, then=None):
    """Cast ``label`` on the caster's first turn; afterwards ``then``."""
    def choose(state):
        if acting(state) != "Evoker" or state["units"][0]["native"]["hp"] <= 0:
            return {}
        if turns(state) == 0:
            return {"main": label}
        return dict(then) if then else {}
    return choose


def run(state, choose, limit):
    events = []
    for _ in range(limit):
        if state["winner"] is not None:
            break
        state, log = r.step(state, choose(state))
        events += log["events"]
    return state, events


class Compile(unittest.TestCase):
    def test_summon_monster_options_from_the_srd_text(self):
        rule, receipt = cs.compile_spell("Summon Monster III", **params(5, 3, count="1d4+1"))
        self.assertEqual(rule["effects"], [dict(op="summon", duration=5, count="1d4+1")])
        self.assertIn("1d4+1 creatures", receipt["scope"])
        rule, _ = cs.compile_spell("Summon Nature's Ally II", **params(3, 2, count="1d3"))
        self.assertEqual(rule["effects"], [dict(op="summon", duration=3, count="1d3")])
        # Summon Monster II offers 1d3 from the 1st-level list only.
        with self.assertRaisesRegex(ValueError, "offers no 1d4\\+1 option"):
            cs.compile_spell("Summon Monster II", **params(3, 2, count="1d4+1"))
        with self.assertRaisesRegex(ValueError, "no lower-level summoning option"):
            cs.compile_spell("Summon Monster I", **params(3, 1, count="1d3"))
        rule, _ = cs.compile_spell("Summon Monster V", **params(9, 5))
        self.assertEqual(rule["effects"], [dict(op="summon", duration=9)])

    def test_d35e_roll_tables(self):
        rule, receipt = d.compile_spell("Summon Nature's Ally III",
                                        **params(5, 3, summon_from="Summon Nature's Ally I"))
        self.assertEqual(rule["effects"], [dict(op="summon", duration=5, count="1d4+1")])
        self.assertEqual(receipt["omitted"], [
            "1 creatures from the Summon Nature's Ally III table",
            "1d3 creatures from the Summon Nature's Ally II table"])
        with self.assertRaisesRegex(ValueError, "has no Summon Monster I roll table"):
            d.compile_spell("Summon Nature's Ally III", **params(5, 3, summon_from="Summon Monster I"))
        with self.assertRaisesRegex(ValueError, "needs a summoning spell"):
            d.compile_spell("Magic Missile", **params(5, 1, summon_from="Summon Monster I"))
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_spell("Summon Swarm", **params(3, 2))
        self.assertEqual(ctx.exception.tag, "summon: the caster has no control over the summoned swarm")

    def test_codex_rows(self):
        for name, sl, linger in (("Summon Hound Archon", 4, 1), ("Summon Babau Demon", 6, 1),
                                 ("Summon Elemental Monolith", 9, 0),
                                 ("Summon Aspect Of Bahamut", 7, 1)):
            with self.subTest(name=name):
                rule, receipt = codex.compile_entry(name, **params(13, sl))
                self.assertEqual(rule["effects"], [dict(op="summon", duration=13, concentration=linger)])
                self.assertTrue(rule["full_round"])
                self.assertIn("while the caster concentrates", receipt["scope"])
        rule, receipt = codex.compile_entry("Spider Plague", **params(11, 6))
        self.assertEqual(rule["effects"], [dict(op="summon", duration=11, count=5)])
        self.assertEqual(receipt["scope"], "5 creatures the encounter declares")
        for name, gap in (
            ("Phantom Wolf", "summon: the spell ends when the creature leaves the spell's range"),
            ("Vipergout", "summon: creatures released over later actions (spat vipers)"),
            ("Summon Swarm", "summon: the caster has no control over the summoned swarm"),
        ):
            with self.subTest(name=name), self.assertRaises(codex.Unsupported) as ctx:
                codex.compile_entry(name, **params(15, 8))
            self.assertEqual(str(ctx.exception), gap)

    def test_effect_validation(self):
        for e, ok in (({"count": 1}, True), ({"count": "1d4+1"}, True), ({"concentration": 0}, True),
                      ({"count": 0}, False), ({"count": "lots"}, False), ({"concentration": -1}, False),
                      ({"count": True}, False), ({"count": "1d4-5"}, False), ({"count": "2d4-1"}, True)):
            with self.subTest(e=e):
                effect = dict(op="summon", duration=3, **e)
                if ok:
                    a.validate_effect(effect, set())
                else:
                    with self.assertRaises(ValueError):
                        a.validate_effect(effect, set())


SM3 = {"Summon Monster III": ("combat_spells", "Summon Monster III", 5, {}),
       "Summon Monster III (1d4+1)": ("combat_spells", "Summon Monster III", 5, {"count": "1d4+1"})}
ARCHON = {"Summon Hound Archon": ("codex", "Summon Hound Archon", 7, {})}
MONOLITH = {"Summon Elemental Monolith": ("codex", "Summon Elemental Monolith", 17, {})}
SPIDERS = {"Spider Plague": ("codex", "Spider Plague", 11, {})}
SNA3 = {"SNA III (1d4+1)": ("d35e", "Summon Nature's Ally III", 5,
                            {"summon_from": "Summon Nature's Ally I"})}


PASS = {"main": "pass"}


def killed():
    """The archon held by an idle caster that then drops, at the next turn."""
    state, _ = run(scene(caster(ARCHON, 4), 1, gap=200), cast_once("Summon Hound Archon", PASS), 6)
    assert state["summons"]["Rat1"]["state"] == "active" and acting(state) == "Hob"
    state["units"][0]["native"]["hp"] = 0
    return state


class Reference(unittest.TestCase):
    def test_a_rolled_count_of_the_declared_creatures(self):
        report = caster(SM3, 3)
        counts = set()
        for seed in range(12):
            state, events = run(scene(report, seed, rats=6), cast_once("Summon Monster III (1d4+1)"), 2)
            n = next(e["summon_count"] for e in events if "summon_count" in e)
            counts.add(n)
            casting = [k for k, v in state["summons"].items() if v["state"] == "casting"]
            self.assertEqual(casting, [f"Rat{k}" for k in range(1, n + 1)])
            # The rule that fired is recorded by name, not the sheet's first.
            self.assertEqual({state["summons"][k]["rule"] for k in casting},
                             {"Summon Monster III (1d4+1)"})
        self.assertLessEqual(counts, {2, 3, 4, 5})
        self.assertGreater(len(counts), 1)

    def test_the_own_level_option_brings_one(self):
        state, events = run(scene(caster(SM3, 3), 0, rats=3), cast_once("Summon Monster III"), 2)
        self.assertFalse(any("summon_count" in e for e in events))
        self.assertEqual([v["state"] for v in state["summons"].values()], ["casting", "pending", "pending"])

    def test_fewer_left_than_the_count(self):
        state, events = run(scene(caster(SPIDERS, 6), 0, rats=3), cast_once("Spider Plague"), 6)
        self.assertIn(dict(actor=0, summon_count=5), events)
        self.assertEqual({v["state"] for v in state["summons"].values()}, {"active"})
        self.assertEqual({v["until"] for v in state["summons"].values()}, {2 + 11})

    def test_concentration_held_to_its_limit(self):
        # The caster stays idle, out of reach: the archon stays 7 rounds plus 1.
        state, events = run(scene(caster(ARCHON, 4), 1, gap=200), cast_once("Summon Hound Archon", PASS), 6)
        self.assertEqual(state["summons"]["Rat1"]["until"], 2 + 7 + 1)
        self.assertEqual(state["summons"]["Rat1"]["concentration"], 1)
        self.assertFalse(any("released" in e for e in events))

    def test_the_linger_rounds_are_not_held(self):
        # Past its 7-round limit nobody concentrates: in the archon's last
        # round (the +1) damage calls for no check and an action no release.
        state, _ = run(scene(caster(ARCHON, 4), 1, gap=200), cast_once("Summon Hound Archon", PASS), 6)
        self.assertEqual(state["summons"]["Rat1"]["until"], 2 + 7 + 1)
        turn = r.Turn(copy.deepcopy(state))
        for round_, held in ((2, True), (2 + 6, True), (2 + 7, False)):
            turn.round = round_
            self.assertEqual(turn.held("Rat1"), held, round_)

    def test_an_attack_breaks_concentration(self):
        state, events = run(scene(caster(ARCHON, 4), 1, gap=5),
                            cast_once("Summon Hound Archon", {"main": "Quarterstaff"}), 6)
        released = [e for e in events if "released" in e]
        self.assertEqual(released[0], dict(actor=0, released="Rat1", until=2 + 1, reason="action"))
        self.assertIsNone(state["summons"]["Rat1"]["concentration"])

    def test_without_linger_the_creature_leaves_at_once(self):
        state, events = run(scene(caster(MONOLITH, 9), 1, gap=5),
                            cast_once("Summon Elemental Monolith", {"main": "Quarterstaff"}), 6)
        self.assertIn(dict(actor=0, released="Rat1", until=2, reason="action"), events)
        # It never acts: released on its caster's round-2 turn, before its own.
        self.assertFalse(any(e.get("actor") == 1 and "ability" in e for e in events))

    def test_a_killed_caster_releases(self):
        state = killed()
        round_ = state["summons"]["Rat1"]["from"] + 1
        state, log = r.step(state, {})
        self.assertEqual(log["round"], round_)
        self.assertIn(dict(actor=0, released="Rat1", until=round_ + 1, reason="killed"), log["events"])

    def test_damage_calls_for_a_concentration_check(self):
        checks = 0
        for seed in range(8):
            _, events = run(scene(caster(ARCHON, 4), seed, gap=5),
                            cast_once("Summon Hound Archon", PASS), 14)
            for e in events:
                if "maintained" in e:
                    checks += 1
                    self.assertEqual(e["maintained"], "Summon Hound Archon")
        self.assertGreater(checks, 0)

    def test_a_failed_casting_loses_every_creature(self):
        report = caster(SM3, 3)
        lost = 0
        for seed in range(16):
            _, events = run(scene(report, seed, rats=6, gap=5),
                            cast_once("Summon Monster III (1d4+1)"), 10)
            failed = [e["summon_failed"] for e in events if "summon_failed" in e]
            started = [e["summoning"] for e in events if "summoning" in e]
            if failed:
                lost += 1
                self.assertEqual(failed, started)
        self.assertGreater(lost, 0)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, choose, limit):
        state = taped(state, choose, limit)
        a_, b_, events = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for _ in range(limit):
                if a_["winner"] is not None:
                    break
                plan = choose(a_)
                a_, la = r.step(a_, plan)
                b_, lb = bridge.turn(b_, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b_))
                events += la["events"]
        self.assertEqual(b_["cursor"], len(state["tape"]))
        return a_, events

    def test_scenes_match_turn_by_turn(self):
        seen = set()
        scenes = (
            (SM3, 3, "Summon Monster III (1d4+1)", None, 6, 30),
            (SM3, 3, "Summon Monster III (1d4+1)", None, 6, 5),
            (SM3, 3, "Summon Monster III", None, 2, 5),
            (SNA3, 3, "SNA III (1d4+1)", None, 4, 5),
            (SPIDERS, 6, "Spider Plague", None, 3, 5),
            (ARCHON, 4, "Summon Hound Archon", PASS, 1, 200),
            (ARCHON, 4, "Summon Hound Archon", PASS, 1, 5),
            (ARCHON, 4, "Summon Hound Archon", None, 1, 5),
            (ARCHON, 4, "Summon Hound Archon", {"main": "Quarterstaff"}, 1, 5),
            (MONOLITH, 9, "Summon Elemental Monolith", {"main": "Quarterstaff"}, 1, 5),
        )
        for spells, sl, label, then, rats, gap in scenes:
            report = caster(spells, sl)
            # Seed 7 loses the 1d4+1 casting to a failed Concentration check.
            for seed in (0, 1, 2, 7):
                with self.subTest(label=label, then=then, gap=gap, seed=seed):
                    _, events = self.parity(scene(report, seed, rats=rats, gap=gap),
                                            cast_once(label, then), limit=24)
                    seen |= {k for e in events for k in ("summon_count", "released", "maintained",
                                                          "summon_failed", "summoned") if k in e}
        self.assertEqual(seen, {"summon_count", "released", "maintained", "summon_failed", "summoned"})

    def test_a_killed_caster_releases_on_both(self):
        state = killed()
        state["tape"], state["cursor"] = [], 0
        python, la = r.step(copy.deepcopy(state), {})
        with bridge.native(self.exe, "replay"):
            native, lb = bridge.turn(copy.deepcopy(state), {})
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(python), dumps(native))

    def test_summon_effects_outside_the_shape_are_refused(self):
        state = scene(caster(SM3, 3), 0, rats=2)
        state["tape"], state["cursor"] = [], 0
        for bad in ({"count": 0}, {"count": "lots"}, {"count": "1d4-5"}, {"concentration": -1}, {"until": 3}):
            body = copy.deepcopy(state)
            body["sheets"][0]["rules"]["Summon Monster III"]["effects"][0].update(bad)
            with self.subTest(bad=bad), bridge.native(self.exe, "simulation"), \
                    self.assertRaises(bridge.Unsupported) as caught:
                bridge.turn(body, {"main": "Summon Monster III"})
            self.assertEqual(str(caught.exception), "summon record on Summon Monster III")


if __name__ == "__main__":
    unittest.main()
