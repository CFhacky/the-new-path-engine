"""Summoning spells from every converter, on the reference turn and the kernel turn.

The engine's summon effect is ``{"op": "summon", "duration": rounds}`` on a
1-round casting (``full_round``): the creature the encounter declares with
``summoned_by`` arrives at the start of the caster's next turn and leaves
``duration`` rounds later (roster Turn.summon / complete_summons). Each
converter now writes that effect from its own source:

- combat_spells: SRD text (scripts/spells_srd35.json), Summon Monster and
  Summon Nature's Ally I-IX; from II on the header lines are the first spell's
  ("functions like summon monster I");
- d35e_import: D35E records with actionType "summon" whose own roll table
  summons "1" creature (packs/spells.db:576, 585-593); Summon Monster II-IX
  (packs/spells.db:577-584) read "instantaneous" with blank components and
  stay a source gap;
- opentemple_import: SummonMonsterBase (Scripts/Spells/SummonMonsterBase.cs:32,
  one round per caster level; :44, one creature); its initiative step (:47)
  is listed as omitted;
- codex_dnd35_spell: Summon Undead I, II, III and V (Spell Compendium), which
  "function like summon monster I". The SRD rows of Summon Monster II-IX and
  Summon Nature's Ally I-IX left its table: combat_spells and D35E convert
  them (the table holds no row another adapter converts).

Every converter that converts a spell writes the same rule. Each scene casts
the spell from a sheet compiled through the converter's own route, steps
``roster.step`` and ``kernel_bridge.turn`` on the reference's retained dice
and compares state and log turn by turn.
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
import opentemple_import as ot, roster as r, sheets  # noqa: E402
from scripts.importers import codex_dnd35_spell as codex  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_summons_roster import acting, dumps, taped  # noqa: E402

CONTROLS = EX / "controls"
NUMERALS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")


def params(level, spell_level):
    return dict(level=level, spell_level=spell_level, concentration=level + 3,
                cost={f"slot{spell_level}": 1})


def expected(level):
    return dict(time="main", full_round=True, verbal=True, manual=True,
                provokes="cast a spell (1 action casting time)",
                effects=[dict(op="summon", duration=level)])


def compiled(route, name, level, spell_level):
    """(rule, receipt) of one converter."""
    p = params(level, spell_level)
    if route == "combat_spells":
        return cs.compile_spell(name, **p)
    if route == "d35e":
        return d.compile_spell(name, **p)
    if route == "opentemple":
        return ot.compile_spell(name.replace("Nature's", "Natures"), **p)
    return codex.compile_entry(name, **p)


def caster(route, name, level, spell_level):
    """The control evoker with one summoning spell and its staff."""
    sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
    staff = sheet["abilities"]["Quarterstaff"]
    p = params(level, spell_level)
    if route == "codex":
        rule, receipt = codex.compile_entry(name, **p)
        spell = rule
    else:
        key = {"combat_spells": "transcription", "d35e": "d35e", "opentemple": "opentemple"}[route]
        spell = {key: name.replace("Nature's", "Natures") if route == "opentemple" else name,
                 "params": p}
    sheet["abilities"] = {"Summon": spell, "Quarterstaff": staff}
    sheet["pools"] = {f"slot{spell_level}": {"max": 3, "reset": "day"}}
    report = a.validate(sheets.compile_sheet([sheet]))
    assert not report["errors"], report["errors"]
    if route == "codex":
        report["castings"] = {"Summon": codex.casting(receipt)}
    return report


def two_summons(level=5):
    """The control evoker with Summon Monster I and III (SRD route) and a
    dismissal of the second."""
    sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
    staff = sheet["abilities"]["Quarterstaff"]
    sheet["abilities"] = {
        "Summon I": {"transcription": "Summon Monster I", "params": params(level, 1)},
        "Summon III": {"transcription": "Summon Monster III", "params": params(level, 3)},
        "Dismiss III": {"transcription": "Dismiss Summon Monster III",
                        "params": dict(level=level, rule="Summon III")},
        "Quarterstaff": staff,
    }
    sheet["pools"] = {"slot1": {"max": 3, "reset": "day"}, "slot3": {"max": 3, "reset": "day"}}
    report = a.validate(sheets.compile_sheet([sheet]))
    assert not report["errors"], report["errors"]
    return report


def cast_second_then_dismiss(state):
    """Cast Summon III on the evoker's first turn and dismiss it on the
    first turn after the creature has arrived."""
    if acting(state) != "Evoker":
        return {}
    k = [x["id"] for x in state["actors"]].index("Evoker")
    if state["units"][k]["turns"] == 0:
        return {"main": "Summon III"}
    if state.get("summons", {}).get("Rat", {}).get("state") == "active":
        return {"main": "Dismiss III"}
    return {}


def scene(report, seed, gap=30):
    """The caster and a declared dire rat against a hobgoblin warrior."""
    import characters

    rat, hob = (characters.compile_files([CONTROLS / f"{n}.json"])
                for n in ("dire-rat", "hobgoblin-warrior"))
    actors = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
              dict(id="Rat", team="a", position=[gap - 5, 5, 0], summoned_by="Evoker"),
              dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"])]
    state = r.start([report, rat, hob], actors, seed, scoped=True)
    state["units"][2]["native"]["hp"] = 1000
    return state


def cast_once(state):
    if acting(state) != "Evoker":
        return {}
    k = [x["id"] for x in state["actors"]].index("Evoker")
    return {"main": "Summon"} if state["units"][k]["turns"] == 0 else {}


# (route, spell, caster level, spell level) cast in the fight scenes.
SCENES = (
    ("combat_spells", "Summon Monster III", 5, 3),
    ("combat_spells", "Summon Nature's Ally IV", 7, 4),
    ("d35e", "Summon Nature's Ally II", 3, 2),
    ("d35e", "Summon Monster I", 4, 1),
    ("opentemple", "Summon Nature's Ally I", 3, 1),
    ("codex", "Summon Undead Ii", 3, 2),
    ("codex", "Summon Undead V", 9, 5),
)


class ConvertersAgree(unittest.TestCase):
    def test_every_route_writes_the_same_summoning_rule(self):
        for numeral, sl in zip(NUMERALS, range(1, 10)):
            level = 2 * sl - 1
            for series in ("Summon Monster", "Summon Nature's Ally"):
                name = f"{series} {numeral}"
                routes = ["combat_spells"]
                if series == "Summon Nature's Ally" or numeral == "I":
                    routes += ["d35e", "opentemple"]
                for route in routes:
                    with self.subTest(name=name, route=route):
                        rule, receipt = compiled(route, name, level, sl)
                        rule = {k: v for k, v in rule.items() if k != "cost"}
                        self.assertEqual(rule, expected(level))
                        self.assertEqual(receipt["spell_level"], sl)

    def test_summon_undead_from_the_codex(self):
        for name, sl in (("Summon Undead I", 1), ("Summon Undead Ii", 2),
                         ("Summon Undead Iii", 3), ("Summon Undead V", 5)):
            with self.subTest(name=name):
                rule, receipt = compiled("codex", name, 9, sl)
                self.assertEqual({k: v for k, v in rule.items() if k != "cost"}, expected(9))
                # Summon Undead I caps a summoned undead's Hit Dice at caster
                # level + 1; II-V add their lower-level options.
                self.assertEqual(len(receipt["omitted"]), 1 if name == "Summon Undead I" else 2)
                self.assertIn("Hit Dice cap", receipt["omitted"][-1])

    def test_lower_level_options_are_listed_as_omitted(self):
        _, receipt = d.compile_spell("Summon Nature's Ally III", **params(5, 3))
        self.assertEqual(receipt["omitted"], [
            "1d4+1 creatures from the Summon Nature's Ally I table",
            "1d3 creatures from the Summon Nature's Ally II table"])
        _, receipt = ot.compile_spell("Summon Natures Ally I", **params(1, 1))
        self.assertIn("SummonMonsterBase.cs:47", receipt["omitted"][0])
        # The SRD route writes each lower-level option as its own rule
        # (tests/test_multi_summon.py).
        self.assertEqual(cs.compile_spell("Summon Monster V", **params(9, 5))[1]["scope"],
                         "one creature the encounter declares from the spell's own-level list")

    def test_named_refusals(self):
        for numeral in NUMERALS[1:]:
            name = "Summon Monster " + numeral
            with self.subTest(name=name):
                with self.assertRaises(d.Unsupported) as ctx:
                    d.compile_spell(name, **params(9, 5))
                self.assertEqual(ctx.exception.tag, "source: summoning record reads instantaneous")
                with self.assertRaises(ot.Unsupported) as ctx:
                    ot.compile_spell(name, **params(9, 5))
                self.assertIn(ctx.exception.tag, ("source: joined rules record lists no components",
                                                  "summon"))
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_spell("Summon Swarm", **params(3, 2))
        self.assertEqual(ctx.exception.tag, "summon: the caster has no control over the summoned swarm")
        for name, gap in (("Phantom Wolf", "summon: the spell ends when the creature leaves the spell's range"),
                          ("Insect Plague", "summon: swarms stay where they appear and do not pursue")):
            with self.assertRaises(codex.Unsupported) as ctx:
                codex.compile_entry(name, **params(9, 4))
            self.assertEqual(str(ctx.exception), gap)

    def test_dismissal_reads_the_first_spell_of_the_series(self):
        rule, receipt = cs.compile_dismissal("Dismiss Summon Nature's Ally VI", 11,
                                             rule="Summon Nature's Ally VI")
        self.assertEqual(rule["effects"], [dict(op="dismiss", rule="Summon Nature's Ally VI",
                                                range=25 + 5 * 5)])
        self.assertTrue(rule["verbal"])


class ReferenceSummons(unittest.TestCase):
    def test_arrival_and_duration_on_the_reference(self):
        for route, name, level, sl in SCENES:
            with self.subTest(route=route, name=name):
                state = scene(caster(route, name, level, sl), seed=1)
                for _ in range(8):
                    state, log = r.step(state, cast_once(state))
                    if any("summoning" in e for e in log["events"]):
                        break
                record = state["summons"]["Rat"]
                self.assertEqual(record["state"], "casting")
                self.assertEqual(record["duration"], level)
                self.assertEqual(record["rule"], "Summon")

    def test_the_rule_that_fired_owns_the_creature(self):
        # A sheet with two summoning spells: the record names the one cast,
        # so its spell level sets the Concentration DC and its dismissal ends it.
        state = scene(two_summons(), seed=1)
        events = []
        for _ in range(12):
            state, log = r.step(state, cast_second_then_dismiss(state))
            events += log["events"]
            if any("dismissed" in e for e in log["events"]):
                break
        record = state["summons"]["Rat"]
        self.assertEqual(record["rule"], "Summon III")
        self.assertEqual(record["duration"], 5)
        self.assertEqual(record["state"], "dismissed")
        self.assertTrue(any(e.get("dismissed") == "Rat" for e in events))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSummonParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, choose, limit=40):
        state = taped(state, choose, limit)
        a_, b_, events, turns = copy.deepcopy(state), copy.deepcopy(state), [], []
        with bridge.native(self.exe, "replay"):
            for _ in range(limit):
                if a_["winner"] is not None:
                    break
                plan = choose(a_)
                who, round_ = acting(a_), 1 + a_["index"] // len(a_["actors"])
                a_, la = r.step(a_, plan)
                b_, lb = bridge.turn(b_, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b_))
                events += la["events"]
                turns.append((who, round_, la["events"]))
        self.assertEqual(b_["cursor"], len(state["tape"]))
        return a_, events, turns

    def test_converted_summons_match_turn_by_turn(self):
        arrived = expired = 0
        for route, name, level, sl in SCENES:
            report = caster(route, name, level, sl)
            for seed in range(3):
                for gap in (30, 5):
                    with self.subTest(route=route, name=name, seed=seed, gap=gap):
                        # Long enough for the creature to arrive (round 2)
                        # and leave (round 2 + level): three actors a round.
                        final, events, turns = self.parity(
                            scene(report, seed, gap), cast_once, limit=3 * (level + 4))
                        done = [e for e in events if "summoned" in e]
                        for e in done:
                            start = next(x["arrives"] for x in events if "summoning" in x)
                            self.assertEqual(e["until"], start + level)
                            # The creature acts on no turn outside [arrival, until).
                            rat = [x["id"] for x in final["actors"]].index("Rat")
                            for who, round_, log in turns:
                                if round_ < start or round_ >= e["until"]:
                                    self.assertFalse(any(x.get("actor") == rat for x in log),
                                                     (who, round_, log))
                            if final["winner"] is None and turns[-1][1] > e["until"]:
                                self.assertFalse(r.Turn(copy.deepcopy(final)).alive(rat))
                                expired += 1
                        arrived += len(done)
        self.assertGreater(arrived, len(SCENES))
        self.assertGreater(expired, 0)

    def test_two_summoning_rules_match_turn_by_turn(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                final, events, _ = self.parity(scene(two_summons(), seed), cast_second_then_dismiss,
                                               limit=24)
                if any("summoned" in e for e in events):
                    self.assertEqual(final["summons"]["Rat"]["rule"], "Summon III")


if __name__ == "__main__":
    unittest.main()
