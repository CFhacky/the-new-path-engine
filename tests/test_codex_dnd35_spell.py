"""Codex 3.5 spells translated to engine rules (scripts/importers/codex_dnd35_spell.py).

Runs without the private Codex export: the committed rule table is the
source. With CODEX_EXPORT pointing at engine_data.json the digests are
checked against the export too. With cargo on PATH (or NATIVE_REQUIRED=1)
every converted row also runs its first turn on the Python reference and the
Rust kernel against the control hobgoblin, on the same dice tape.
"""

import copy
import json
import os
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities as a  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

from scripts.importers import codex_dnd35_spell as c  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = os.environ.get("CODEX_EXPORT") or str(
    ROOT.parent / "private" / "codex-build" / "engine_data.json")


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted():
    return sorted(k for k in c.table() if c.result(k)[0] == "converted")


def compiled(k):
    family, book, name = k.split("|", 2)
    return c.compile_entry(name, book=book, family=family, **c.sample_params(k))


class Table(unittest.TestCase):
    def test_table_shape(self):
        for k, e in c.table().items():
            with self.subTest(row=k):
                family, book, name = k.split("|", 2)
                self.assertIn(family, c.FAMILIES)
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(("rule" in e) != ("gap" in e))
                self.assertFalse(set(e) - {"sha256", "spell_level", "rule", "params", "gap", "choices",
                                           "tags", "omitted", "cast_rounds"})
                self.assertLessEqual(set(e.get("tags", [])), a.SPELL_TAGS)
                if "rule" in e:
                    self.assertLessEqual(set(e["params"]), set(c.PARAMS))
                if "omitted" in e:
                    self.assertIn("rule", e)
                    self.assertTrue(all(isinstance(x, str) and len(x) < 80 for x in e["omitted"]))

    def test_no_source_text_is_committed(self):
        # The table carries rules and digests only: no long prose strings.
        def strings(x):
            if isinstance(x, str):
                yield x
            elif isinstance(x, dict):
                for k, v in x.items():
                    yield k
                    yield from strings(v)
            elif isinstance(x, list):
                for v in x:
                    yield from strings(v)
        for k, e in c.table().items():
            for s in strings(e.get("rule", {})):
                self.assertLess(len(s), 80, (k, s))
            self.assertLess(len(e.get("gap", "")), 120, k)

    def test_converted_rules_validate(self):
        from abilities import validate_effect

        items = converted()
        self.assertGreaterEqual(len(items), 70)
        for k in items:
            with self.subTest(row=k):
                rule, receipt = compiled(k)
                c.validate_rule(rule, rule["cost"])
                for e in rule["effects"]:
                    validate_effect(e, set(rule["cost"]))
                self.assertEqual(receipt["sha256"], c.table()[k]["sha256"])

    def test_cast_contract(self):
        k = c.find("Freezing Sphere", "SRD 3.5")
        rule, receipt = c.compile_entry("Freezing Sphere", 11, spell_level=6, concentration=14,
                                        cost={"slot6": 1}, dc=19, book="SRD 3.5")
        e = rule["effects"][0]
        self.assertEqual((e["op"], e["kind"], e["value"], e["save"], e["dc"], e["half"]),
                         ("energy", "cold", "11d6", "ref", 19, True))
        self.assertEqual((e["radius"], e["max_range"], e["cl"]), (10, 840, 11))
        self.assertEqual(c.casting(receipt), dict(level=6, concentration=14))
        self.assertEqual(c.compile_entry("Freezing Sphere", 20, spell_level=6, concentration=14,
                                         cost={"slot6": 1}, dc=19)[0]["effects"][0]["value"],
                         "15d6")
        with self.assertRaises(ValueError):
            c.compile_entry("Freezing Sphere", 11, spell_level=6, concentration=14,
                            cost={"slot6": 1})
        with self.assertRaises(ValueError):
            c.compile_entry("Freezing Sphere", 11, spell_level=6, concentration=14,
                            cost={"slot6": 1}, dc=19, attack=5)
        with self.assertRaises(ValueError):
            c.compile_entry("Freezing Sphere", 11, spell_level=6, concentration=14, cost={}, dc=19)
        self.assertIn(k, converted())

    def test_reaction_and_scaled_buffs(self):
        rule, _ = c.compile_entry("Wings Of Cover", 3, spell_level=2, concentration=6,
                                  cost={"slot2": 1})
        self.assertEqual((rule["time"], rule["effects"]), ("before", [{"op": "cancel"}]))
        self.assertNotIn("provokes", rule)
        for level, ac in ((7, 3), (12, 4), (18, 5), (30, 5)):
            rule, _ = c.compile_entry("Shield Of Faith, Mass", level, spell_level=4,
                                      concentration=level + 3, cost={"slot4": 1})
            e = rule["effects"][0]
            self.assertEqual((e["stat"], e["value"], e["bonus"], e["turns"]),
                             ("ac", ac, "deflection", 10 * level))
        rule, receipt = c.compile_entry("Animate Fire", 5, spell_level=1, concentration=8,
                                        cost={"slot1": 1})
        self.assertEqual(rule["effects"][0], {"op": "summon", "duration": 5, "concentration": 0})
        self.assertTrue(rule["full_round"])
        self.assertIn("while the caster concentrates", receipt["scope"])

    def test_skill_buffs_and_saveless_curse(self):
        rule, receipt = c.compile_entry("Essence Of The Raptor", 8, spell_level=4,
                                        concentration=11, cost={"slot4": 1})
        self.assertEqual(sorted((e["stat"], e["value"], e["turns"]) for e in rule["effects"]),
                         [("skill." + s, 8, 80)
                          for s in ("hide", "jump", "listen", "spot", "survival")])
        self.assertIn("the scent ability", receipt["omitted"])
        rule, _ = c.compile_entry("Heart Of Water", 5, spell_level=3, concentration=8,
                                  cost={"slot3": 1})
        self.assertEqual({(e["stat"], e["bonus"], e["turns"]) for e in rule["effects"]},
                         {("skill.escape_artist", "enhancement", 3000),
                          ("skill.swim", "racial", 3000)})
        rule, _ = c.compile_entry("Curse Of Impending Blades, Mass", 7, spell_level=3,
                                  concentration=10, cost={"slot3": 1})
        e = rule["effects"][0]
        self.assertEqual((e["stat"], e["value"], e["target"], e["sr"], e["turns"]),
                         ("ac", -2, "other", True, 70))
        self.assertNotIn("save", e)
        self.assertEqual(c.result(c.by_name()[c.key("Curse Of Ill Fortune, Mass")][0])[1],
                         "needs primitive: one save or SR roll for several effects")

    def test_ability_buff_durations_follow_each_row(self):
        # Nixie's Grace lasts 10 minutes a level (100 rounds), Draconic Might
        # 1 minute a level, Divine Agility 1 round a level.
        name = next(k.split("|", 2)[2] for k in c.table() if k.endswith("S Grace")
                    and "Nixie" in k)
        for spell, level, rounds, stats in (
                (name, 16, 1600, {"dex": 6, "wis": 2, "cha": 8, "dr": 5}),
                ("Draconic Might", 9, 90, {"str": 4, "con": 4, "cha": 4, "ac": 4}),
                ("Divine Agility", 9, 9, {"dex": 10})):
            rule, _ = c.compile_entry(spell, level, spell_level=6, concentration=12,
                                      cost={"slot6": 1})
            self.assertEqual({e["stat"]: e["value"] for e in rule["effects"]}, stats, spell)
            self.assertEqual({e["turns"] for e in rule["effects"]}, {rounds}, spell)

    def test_mass_ability_buffs_and_created_skeletons(self):
        for name, stat in (("Bull's Strength, Mass", "str"), ("Cat's Grace, Mass", "dex"),
                           ("Eagle's Splendor, Mass", "cha"), ("Fox's Cunning, Mass", "int"),
                           ("Owl's Wisdom, Mass", "wis")):
            rule, receipt = c.compile_entry(name, 11, spell_level=6, concentration=14,
                                            cost={"slot6": 1})
            e, = rule["effects"]
            self.assertEqual((e["stat"], e["value"], e["bonus"], e["turns"]),
                             (stat, 4, "enhancement", 110))
            self.assertNotIn("target", e)
            self.assertTrue(any("other subjects" in o for o in receipt["omitted"]))
        rule, _ = c.compile_entry("Surefoot", 3, spell_level=1, concentration=6,
                                  cost={"slot1": 1})
        self.assertEqual(sorted(e["stat"] for e in rule["effects"]),
                         ["skill.balance", "skill.climb", "skill.jump", "skill.tumble"])
        rule, _ = c.compile_entry("Primal Speed", 11, spell_level=4, concentration=14,
                                  cost={"slot4": 1})
        self.assertEqual([(e["stat"], e["value"], e["bonus"], e["turns"]) for e in rule["effects"]],
                         [("ref", 5, "resistance", 14400)])
        rule, receipt = c.compile_entry("Skeletal Guard", 15, spell_level=8, concentration=18,
                                        cost={"slot8": 1})
        self.assertEqual((rule["effects"][0]["count"], rule["effects"][0]["duration"]),
                         (15, 100000))
        self.assertIn("15 creatures the encounter declares", receipt["scope"])
        self.assertTrue(c.result(c.by_name()[c.key("Power Word Nauseate")][0])[1].startswith(
            "needs primitive: effect gated by the target's current hit points"))

    def test_acid_fog_sticky_fingers_and_epic_casting_gaps(self):
        rule, receipt = c.compile_entry("Acid Fog", 11, spell_level=6, concentration=14,
                                        cost={"slot6": 1})
        area, = rule["effects"]
        self.assertEqual((area["radius"], area["rounds"], area["max_range"], area["tags"]),
                         (20, 11, 210, ["obscuring", "solid_fog"]))
        self.assertEqual([(e["op"], e["value"], e["kind"]) for e in area["effects"]],
                         [("energy", "2d6", "acid")])
        self.assertNotIn("save", area["effects"][0])
        self.assertTrue(any("-2 on melee" in o for o in receipt["omitted"]))
        rule, _ = c.compile_entry("Sticky Fingers", 1, spell_level=1, concentration=4,
                                  cost={"slot1": 1})
        self.assertEqual([(e["stat"], e["value"], e["turns"]) for e in rule["effects"]],
                         [("skill.sleight_of_hand", 10, 1)])
        self.assertNotIn("verbal", rule)
        self.assertTrue(c.result(c.find("Hellball", family="epic_spell"))[1].startswith(
            "needs primitive: epic spellcasting (Spellcraft DC 90)"))
        self.assertTrue(c.result(c.find("Slay", family="epic_spell"))[1].startswith(
            "epic seed spell: needs primitive: epic spell development"))
        # DR-bypass ruling (2026-12-09): Align Weapon grants overcome.<alignment>.
        rule, _ = c.compile_entry("Align Weapon", 5, spell_level=2, concentration=10,
                                  cost={"slot2": 1}, alignment="evil")
        self.assertEqual(rule["effects"][0]["stat"], "overcome.evil")

    def test_batch_five_rows(self):
        rule, _ = c.compile_entry("Black Tentacles", 7, spell_level=4, concentration=10,
                                  cost={"slot4": 1})
        area, = rule["effects"]
        hold, = area["effects"]
        self.assertEqual((area["radius"], area["rounds"], area["max_range"], area["enter"]),
                         (20, 7, 170, "each"))
        self.assertEqual((hold["op"], hold["grapple"], hold["pulse"]["value"], hold["pulse"]["kind"]),
                         ("entangle", 15, "1d6+4", "physical"))
        rule, _ = c.compile_entry("Aura Of Vitality", 13, spell_level=7, concentration=16,
                                  cost={"slot7": 1})
        self.assertEqual([(e["stat"], e["value"], e["bonus"], e["turns"]) for e in rule["effects"]],
                         [(s, 4, "morale", 13) for s in ("str", "dex", "con")])
        rule, _ = c.compile_entry("Blade Thirst", 5, spell_level=3, concentration=8,
                                  cost={"slot3": 1})
        self.assertEqual(rule["time"], "swift")
        self.assertNotIn("provokes", rule)
        rule, receipt = c.compile_entry("Burst Of Glacial Wrath", 30, spell_level=9, concentration=33,
                                        cost={"slot9": 1}, dc=22)
        self.assertEqual((rule["effects"][0]["value"], rule["effects"][0]["cone"]), ("25d6", 30))
        self.assertTrue(any("turns to ice" in o for o in receipt["omitted"]))
        rule, receipt = c.compile_entry("Changestaff", 13, spell_level=7, concentration=16,
                                        cost={"slot7": 1})
        self.assertTrue(rule["full_round"])
        self.assertEqual(rule["effects"][0]["duration"], 13 * 600)
        rule, _ = c.compile_entry("Caustic Smoke", 5, spell_level=3, concentration=8,
                                  cost={"slot3": 1})
        self.assertEqual(rule["effects"][0]["tags"], ["obscuring"])
        rule, _ = c.compile_entry("Blistering Radiance", 7, spell_level=4, concentration=10,
                                  cost={"slot4": 1}, dc=17)
        self.assertEqual(rule["effects"][0]["effects"][0]["save"], "fort")
        rule, _ = c.compile_entry("Blessing Of Bahamut", **c.sample_params(c.find("Blessing Of Bahamut")))
        self.assertEqual(rule["effects"][0]["dr_bypass"], "magic")
        self.assertTrue(c.result(c.find("Chain Of Eyes"))[1].startswith("no combat effect"))

    def test_gaps_are_named(self):
        gaps = Counter(c.result(k)[1] for k in c.table() if c.result(k)[0] == "gap")
        self.assertNotIn(None, gaps)
        self.assertFalse([g for g in gaps if g.startswith("rule does not compile")])
        self.assertNotIn("needs primitive: persistent area of effect", gaps)
        # Entry triggers and moving areas exist (abilities.validate_area).
        self.assertFalse([g for g in gaps if "entering creatures" in g or "moving area" in g])
        self.assertIn("needs primitive: hollow cylinder area", gaps)

    def test_area_entry_and_movement(self):
        """Lingering Flames acts on entry; Fire Spiders, left undirected,
        seek the nearest living creature."""
        rule, receipt = c.compile_entry("Lingering Flames", 11, spell_level=6, concentration=14,
                                        cost={"slot6": 1}, dc=19)
        area = rule["effects"][0]
        self.assertEqual((area["op"], area["enter"], area["radius"], area["rounds"], area["max_range"]),
                         ("area", "each", 20, 3, 210))
        self.assertEqual(area["effects"][0]["value"], "11d6")
        rule, receipt = c.compile_entry("Fire Spiders", 11, spell_level=6, concentration=14,
                                        cost={"slot6": 1}, dc=19)
        area = rule["effects"][0]
        self.assertEqual((area["pulse"], area["seek"], area["rounds"]), ("occupant", 15, 11))
        self.assertIn("toward the nearest living creature", receipt["scope"])

    def test_existing_adapters_keep_priority(self):
        # Rows D35E, PRC8, TemplePlus or the pinned SRD adapters convert are
        # not claimed here (and are not in the table).
        for name in ("Fireball", "Magic Missile", "Burning Hands", "Cure Light Wounds"):
            self.assertFalse(c.codex_converted("35", "spell", "SRD 3.5", name), name)
        for k in converted()[:50]:
            family, book, name = k.split("|", 2)
            self.assertFalse(c.covered_elsewhere(family, book, name), k)

    def test_plugin_reports_rows(self):
        k = c.find("Freezing Sphere", "SRD 3.5")
        family, book, name = k.split("|", 2)
        self.assertTrue(c.codex_converted("35", family, book, name))
        self.assertFalse(c.codex_converted("5e", family, book, name))
        gap = next(k for k in c.table() if "gap" in c.table()[k])
        family, book, name = gap.split("|", 2)
        self.assertFalse(c.codex_converted("35", family, book, name))
        self.assertEqual(c.codex_gap("35", family, book, name), c.table()[gap]["gap"])

    def test_report_matches_the_converter(self):
        doc = (ROOT / "migration" / "CODEX_dnd35_spell.md").read_text(encoding="utf8")
        start = doc.index("<!-- generated: python scripts/importers/codex_dnd35_spell.py --markdown -->")
        end = doc.index("<!-- end generated -->")
        self.assertEqual(doc[start:end].split("\n", 1)[1].strip(), c.markdown())

    def test_sheet_writer(self):
        sheet = c.sheet(["Freezing Sphere"], 11)
        self.assertIn("Freezing Sphere", sheet["abilities"])
        self.assertIn("slot6", sheet["pools"])

    @unittest.skipUnless(Path(EXPORT).exists(), "private Codex export not present")
    def test_digests_match_the_export(self):
        matched, differ, missing = c.check(EXPORT)
        self.assertEqual(differ, [])
        self.assertEqual(missing, [])
        self.assertEqual(matched, len(c.table()))


def duel(sheet, seed, label, receipt, scores=False):
    report = characters.compile_files([sheet])
    assert report["ready"], report["errors"]
    if scores:
        # An ability-score buff (Bull's Strength, Mass) needs the caster's
        # base score (abilities.check_ability_mod); the evoker control card
        # omits its scores, so the fixture gives it some.
        report["card"]["attributes"] = dict(str=10, dex=14, con=12, int=17, wis=12, cha=8)
        # A Constitution buff (Aura of Vitality) also needs Hit Dice
        # (abilities.con_hp): the evoker is a 3rd-level wizard.
        report["card"].setdefault("hd", 3)
    report.setdefault("castings", {})[label] = c.casting(receipt)
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    # The SRD hobgoblin's scores: an entanglement's Dexterity penalty needs a
    # base score (abilities.check_ability_mod), which the control card omits.
    hob["card"]["attributes"] = dict(str=13, dex=11, con=12, int=10, wis=9, cha=8)
    # Constitution damage (Blood to Water) also needs the target's Hit Dice
    # (abilities.con_hp): the SRD hobgoblin warrior has one.
    hob["card"].setdefault("hd", 1)
    # The SRD hobgoblin is a humanoid (goblinoid): a creature type filter
    # (Junglerazer's "only") reads it.
    hob["card"].setdefault("type", dict(type="humanoid", subtypes=["goblinoid"]))
    state = r.start(
        [report, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[10, 0, 0], speed=30, standard=["Longsword"],
              flat_footed=True,
              dodge_override=dict(value=0, label="spell fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    state["units"][0]["native"]["hp"] = 6
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted row compiles onto the evoker control sheet, and its
    first turn against the control hobgoblin is the same on the Python
    reference and the Rust kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same_turn(self, state, plan):
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return la

    def walk_casting(self, state, label, rounds):
        """The caster's first ``rounds`` rounds of a multi-round casting
        (abilities.validate_seconds), the hobgoblin standing idle between
        them and the caster too sturdy to be distracted; each turn is
        compared on both engines."""
        state["units"][0]["native"]["hp"] = 60
        for n in range(rounds):
            log = self.same_turn(copy.deepcopy(state), {"main": label})
            state = r.step(dict(copy.deepcopy(state), tape=[list(f) for f in log["dice"]], cursor=0),
                           {"main": label})[0]
            state.pop("tape", None)
            state.pop("cursor", None)
            self.assertEqual(state["units"][0]["casting"]["left"], rounds - n)
            state = r.step(state, {"main": "pass"})[0]
        return state

    def test_converted_spells_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_codex_spell_sheet.json"
        kinds = Counter()
        try:
            for k in converted():
                rule, receipt = compiled(k)
                label = "Codex " + receipt["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = rule
                for pool in rule["cost"]:
                    sheet["pools"].setdefault(pool, {"max": 3, "reset": "day"})
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                if any(e["op"] == "summon" for e in rule["effects"]):
                    # The duel declares no creature: both engines refuse the
                    # casting (tests/test_summon_converters.py fights them).
                    with self.subTest(row=k):
                        state = duel(tmp, 0, label, receipt)
                        if "seconds" in rule:
                            # A multi-round casting: the refusal comes when
                            # the last round completes it.
                            state = self.walk_casting(state, label, rule["seconds"] - 1)
                        state["tape"], state["cursor"] = [], 0
                        with self.assertRaisesRegex(ValueError, "no declared creature to summon"):
                            r.step(copy.deepcopy(state), {"main": label})
                        with bridge.native(self.exe, "replay"):
                            with self.assertRaisesRegex(ValueError, "no declared creature to summon"):
                                bridge.turn(copy.deepcopy(state), {"main": label})
                    kinds[c.effect_kind(rule["effects"][0])] += 1
                    continue
                if "seconds" in rule:
                    with self.subTest(row=k):
                        state = self.walk_casting(duel(tmp, 0, label, receipt), label,
                                                  rule["seconds"] - 1)
                        log = self.same_turn(state, {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]),
                                        (k, log["events"][:5]))
                    for e in rule["effects"]:
                        kinds[c.effect_kind(e)] += 1
                    continue
                if rule["time"] == "before":
                    # A reaction to an attack (Wings of Cover): the hobgoblin
                    # acts first and swings; the adaptive caster answers it.
                    sheet["abilities"][label]["adaptive_use"] = True
                    tmp.write_text(json.dumps(sheet), encoding="utf8")
                    # The engine's before window opens on a swing that would
                    # hit, so some seeds never call for the spell.
                    fired = 0
                    for seed in range(12):
                        with self.subTest(row=k, seed=seed):
                            state = duel(tmp, seed, label, receipt)
                            state["actors"][1]["position"] = [5, 0, 0]
                            state["order"], state["adaptive"] = [1, 0], [0]
                            log = self.same_turn(state, {})
                            fired += any(e.get("ability") == label for e in log["events"])
                    self.assertGreater(fired, 0, k)
                    kinds[c.effect_kind(rule["effects"][0])] += 1
                    continue
                for seed in range(2):
                    with self.subTest(row=k, seed=seed):
                        scores = any(e.get("stat") in ("str", "dex", "con", "int", "wis", "cha")
                                     for e in rule["effects"])
                        state = duel(tmp, seed, label, receipt, scores)
                        if any(e["op"] == "profile" and not e.get("ranged")
                               for e in rule["effects"]):
                            # A melee touch spell (Shocking Grasp, Vampiric
                            # Touch): the caster stands next to its target.
                            state["actors"][1]["position"] = [5, 0, 0]
                        log = self.same_turn(state, {"main": label}
                                             if rule["time"] == "main" else {"swift": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]),
                                        (k, log["events"][:5]))
                for e in rule["effects"]:
                    kinds[c.effect_kind(e)] += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(sum(kinds.values()), 40)
        self.assertGreaterEqual(len(kinds), 5)


if __name__ == "__main__":
    unittest.main()
