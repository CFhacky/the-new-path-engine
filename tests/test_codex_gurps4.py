"""GURPS 4e Codex rows made executable (scripts/importers/codex_gurps4.py).

Runs without the private Codex export: the committed tables are the source.
With CODEX_EXPORT set to the export (engine_data.json), every receipt is also
checked against the export's text. With NATIVE_REQUIRED=1 and cargo on PATH
the Python-versus-kernel parity suites must run.
"""

import copy
import json
import os
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import codex_gurps4 as c  # noqa: E402
from importers import gcs_gurps as g  # noqa: E402
from importers.codex_gurps4_lib import (creatures_table, expand, gaps_table,  # noqa: E402
                                        rules_table, statblock)
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = os.environ.get("CODEX_EXPORT") or "I:/repos/New-Path_Engine/private/codex-build/engine_data.json"


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Tables(unittest.TestCase):
    def test_every_translation_validates_at_its_sample(self):
        self.assertGreaterEqual(len(rules_table()), 40)
        for k, item in rules_table().items():
            with self.subTest(row=k):
                self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                rule = c.compile_item(item, item["sample"])
                self.assertIn(rule["time"], ("main", "initial", "before"))

    def test_every_card_compiles(self):
        self.assertGreaterEqual(len(creatures_table()), 300)
        names = set()
        for k, item in creatures_table().items():
            with self.subTest(row=k):
                self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(item["fighter"].endswith("-g4"))
                names.add(item["fighter"])
        self.assertEqual(len(names), len(creatures_table()))
        for fighter in sorted(names)[::25]:
            report = c.creature_report(fighter, reviewed=True)
            self.assertTrue(report["ready"], (fighter, report["errors"]))

    def test_every_gap_is_named(self):
        for k, tag in gaps_table().items():
            self.assertTrue(tag, k)
        tags = Counter(gaps_table().values())
        # Persistent areas are in the engine: an area spell names its
        # untranslated effect instead (since corpus-translator batch 3 every
        # Area spell row carries a named verdict or a translation).
        self.assertNotIn("needs primitive: persistent area of effect", tags)
        self.assertNotIn("source: area spell effect only in the description (no hand "
                         "translation; persistent areas are supported)", tags)

    def test_no_row_is_in_two_tables(self):
        a, b, gaps = set(creatures_table()), set(rules_table()), set(gaps_table())
        self.assertFalse(a & b or a & gaps or b & gaps)

    def test_receipts_match_the_private_export(self):
        if not Path(EXPORT).is_file():
            self.skipTest("private Codex export not present; committed tables used")
        self.assertEqual(c.verify(EXPORT), [])


class Contract(unittest.TestCase):
    def test_plugin_contract(self):
        self.assertEqual(c.NAME, "codex_gurps4")
        self.assertTrue(c.codex_converted("gurps4", "gurps_spell", "GURPS Magic", "Minor Healing"))
        self.assertTrue(c.codex_converted("gurps4", "gurps_creature",
                                          "GURPS Dungeon Fantasy 5 - Allies", "Dog"))
        self.assertFalse(c.codex_converted("35", "gurps_spell", "GURPS Magic", "Minor Healing"))
        self.assertIsNone(c.codex_gap("gurps4", "gurps_spell", "GURPS Magic", "Minor Healing"))
        self.assertTrue(c.codex_converted("gurps4", "gurps_spell", "GURPS Magic", "Armor"))
        self.assertTrue(c.codex_converted("gurps4", "gurps_spell", "GURPS Magic", "Blink"))
        self.assertEqual(c.codex_gap("gurps4", "gurps_spell", "GURPS Magic", "Air Jet"),
                         "needs primitive: knockback-only damage (2d knockback per energy; "
                         "injury only to vaporous beings and swarms)")

    def test_gcs_rows_stay_with_the_gcs_converter(self):
        for family, book, name in (("gurps_spell", "GURPS Magic", "Fireball"),
                                   ("gurps_trait", "GURPS Basic Set: Characters",
                                    "Combat Reflexes"),
                                   ("gurps_creature", "GURPS Dungeon Fantasy Monsters 1",
                                    "Troll")):
            with self.subTest(name=name):
                if g.codex_converted("gurps4", family, book, name):
                    self.assertFalse(c.codex_converted("gurps4", family, book, name))
                    self.assertIsNone(c.codex_gap("gurps4", family, book, name))

    def test_spell_parameters_follow_the_text(self):
        rules, receipt = c.compile_spell("Major Healing", level=13, energy=3)
        (rule,) = rules.values()
        self.assertEqual(rule["fatigue"], 3)
        self.assertEqual(rule["effects"][0]["skill"], 13)
        self.assertEqual(rule["effects"][0]["effects"], [dict(op="heal", value=6)])
        with self.assertRaises(ValueError):
            c.compile_spell("Major Healing", level=13, energy=5)  # cost 1 to 4
        rules, _ = c.compile_spell("Explosive Fireball", level=14, energy=6, magery=2, attack=4)
        e = next(iter(rules.values()))["effects"][0]["effects"][0]
        self.assertEqual((e["dice"], e["damage_kind"], e["max_range"]), ("3d6", "fire", 150))
        with self.assertRaises(ValueError):
            c.compile_spell("Explosive Fireball", level=14, energy=13, magery=2, attack=4)
        self.assertTrue(receipt["sha256"])

    def test_trait_damage_follows_st(self):
        rules, _ = c.compile_trait("Teeth", st=20, attack=5)
        e = next(iter(rules.values()))["effects"][0]
        self.assertEqual((e["dice"], e["bonus"]), ("2d6", -2))  # thr 2d-1, then -1

    def test_template_expressions(self):
        self.assertEqual(expand("{energy//2}d6", dict(energy=5)), "2d6")
        self.assertEqual(expand("{-(energy//2)}", dict(energy=4)), -2)
        self.assertEqual(expand("{min(base+(-5)+max(0, points-1), base+(0))}",
                                dict(base=12, points=3)), 9)
        with self.assertRaises(ValueError):
            expand("{__import__('os')}", {})

    def test_combination_costs_a_point_per_attack(self):
        """Combinations pay one extra point per attack: default+1 is 4 points
        for two attacks, 5 for three, and the text's examples buy +6 for 9
        and 10 points."""
        table = {v["name"]: v["rule"]["effects"][0]["skill"] for v in rules_table().values()
                 if v["name"].startswith("Combination")}
        self.assertEqual(len(table), 4, table)
        two, three = table["Combination – 2 Attacks"], table["Combination – 3 Attacks"]
        self.assertEqual(expand(two, dict(base=16, points=3)), 10)
        self.assertEqual(expand(two, dict(base=16, points=4)), 11)
        self.assertEqual(expand(two, dict(base=16, points=9)), 16)
        self.assertEqual(expand(three, dict(base=26, points=5)), 15)
        self.assertEqual(expand(three, dict(base=26, points=10)), 20)

    def test_statblock_parser(self):
        self.assertEqual(statblock.parse_damage("1d-2 cr (Reach C)")[:3], (1, -2, "cr"))
        self.assertEqual(statblock.parse_damage("4d+1 cutting or 2d+2 impaling.")[:3],
                         (4, 1, "cut"))
        self.assertEqual(statblock.parse_damage("Crushing Attack 4d (Melee Attack)")[:3],
                         (4, 0, "cr"))
        with self.assertRaises(statblock.Unsupported):
            statblock.parse_damage("3d(2) imp")
        line = "Bite (14): 1d-2 cutting. Reach C."
        self.assertEqual(statblock.attacks("Dodge: 9\n" + line),
                         [("Bite", 14, "1d-2 cutting. Reach C.", False)])

    def test_hand_written_attack_lines(self):
        """translations.CREATURES: the rows' own attack lines, compiled; the
        damage is the 3.5e natural die for the creature's size + Strength
        (owner ruling, 17 December 2026)."""
        for fighter, dice, bonus, ranged in (("clatternorn-g4", "2d6", 14, False),
                                             ("rat-corpse-g4", "1d2", -5, False),
                                             ("salamander-g4", "1d3", -3, False),
                                             ("sylph-g4", "1d1", 0, True)):
            with self.subTest(fighter=fighter):
                card = c.creature_card(fighter)
                profile = next(iter(card["abilities"].values()))["effects"][0]
                self.assertEqual((profile["dice"], profile["bonus"]), (dice, bonus))
                self.assertEqual(profile.get("ranged", False), ranged)
                report = c.creature_report(fighter, reviewed=True)
                self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(c.creature_card("clatternorn-g4")["dr"], 5)
        sylph = c.creature_card("sylph-g4")  # 4 Hit Dice x (d8 + 2 Constitution)
        self.assertEqual((sylph["hp"], sylph["hd"], sylph["native_hp"]), (26, 4, 10))
        self.assertGreaterEqual(len(c.creature_card("hellsharks-g4")["abilities"]), 2)
        salamander = c.creature_card("salamander-g4")
        self.assertTrue(any("Flaming Aura" in o for o in salamander["omitted"]))

    def test_armor_materials_give_their_dr(self):
        rules, receipt = c.compile_gear("Plate, Heavy")
        effect = rules["Plate, Heavy"]["effects"][0]
        self.assertEqual((effect["stat"], effect["value"]), ("dr", 9))
        self.assertTrue(any("hit locations" in o for o in receipt["omitted"]))
        rules, receipt = c.compile_gear("Mail, Light")
        self.assertTrue(any("blunt trauma" in o for o in receipt["omitted"]))

    def test_geyser_and_plane_shift(self):
        """Corpus-translator batch 2: the rows' stated effects, compiled."""
        rules, receipt = c.compile_spell("Geyser", level=13, yards=2)
        rule = rules["Geyser"]
        self.assertEqual((rule["seconds"], rule["fatigue"]), (5, 10))
        area = rule["effects"][0]["effects"][0]
        self.assertEqual((area["op"], area["radius"], area["rounds"]), ("area", 3, 1))
        self.assertNotIn("pulse", area)
        self.assertEqual(area["effects"][0]["value"], "3d6")
        self.assertTrue(any("spray" in o for o in receipt["omitted"]))
        rules, _ = c.compile_spell("Plane Shift", level=12)
        rule = rules["Plane Shift"]
        self.assertEqual((rule["seconds"], rule["fatigue"]), (5, 20))
        move = rule["effects"][0]["effects"][0]
        self.assertEqual((move["op"], move["boundary"], move["voluntary"]),
                         ("relocate", "planar", True))

    def test_deflect(self):
        """Corpus-translator batch 3: Deflect's Defense Bonus, from the fight's start."""
        rules, receipt = c.compile_spell("Deflect", db=3)
        rule = rules["Deflect"]
        self.assertEqual(rule["time"], "initial")
        mod = rule["effects"][0]
        self.assertEqual((mod["op"], mod["stat"], mod["value"]), ("mod", "defense", 3))
        self.assertTrue(any("enchanting energy" in o for o in receipt["omitted"]))
        with self.assertRaises(Exception):
            c.compile_spell("Deflect", db=6)

    def test_fortify_and_puissance(self):
        """Corpus-translator batch 4: armor DR and weapon damage enchantments."""
        for name, param, stat, top in (("Fortify", "dr", "dr", 5), ("Puissance", "plus", "bonus", 3)):
            rules, receipt = c.compile_spell(name, **{param: 2})
            rule = rules[name]
            self.assertEqual(rule["time"], "initial")
            mod = rule["effects"][0]
            self.assertEqual((mod["op"], mod["stat"], mod["value"]), ("mod", stat, 2))
            self.assertTrue(any("enchanting energy" in o for o in receipt["omitted"]))
            with self.assertRaises(Exception):
                c.compile_spell(name, **{param: top + 1})

    def test_great_healing(self):
        """Corpus-translator batch 6: a minute's casting that restores every missing HP."""
        rules, receipt = c.compile_spell("Great Healing", level=13, hp=12)
        rule = rules["Great Healing"]
        self.assertEqual((rule["seconds"], rule["fatigue"]), (60, 20))
        heal = rule["effects"][0]["effects"][0]
        self.assertEqual((heal["op"], heal["value"]), ("heal", 12))
        self.assertTrue(any("once per day" in o for o in receipt["omitted"]))

    def test_healing_advantage(self):
        """Corpus-translator batch 7: an IQ roll that heals any HP at 1 FP per 2 HP."""
        from importers.codex_gurps4_lib import translations
        item = translations.OTHER[("gurps_trait", "Healing")]
        rule = c.compile_item(item, dict(iq=13, hp=5))
        self.assertEqual(rule["fatigue"], 3)
        check = rule["effects"][0]
        self.assertEqual((check["op"], check["skill"]), ("native_check", 13))
        self.assertEqual(check["effects"][0], dict(op="heal", value=5))

    def test_named_verdicts(self):
        from importers.codex_gurps4_lib import translations
        for (family, name), tag in translations.VERDICTS.items():
            with self.subTest(row=name):
                self.assertRegex(tag, r"^(no fight-turn effect: |needs primitive: |source: )")
                self.assertIn(tag, gaps_table().values())

    def test_fight_sheet_hook(self):
        report, actor, notes = c.fight_sheet("dog-g4")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(notes[0], c.FIXTURE_LABEL)
        self.assertIsNone(c.fight_sheet("no-such-creature-g4"))

    def test_fight_cli_runs_a_codex_creature(self):
        import contextlib
        import io
        import fight
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fight.main(["dog-g4", "vs", "giant-spider-g4", "--seed", "1"])
        self.assertIn("Winner:", out.getvalue())
        listing = io.StringIO()
        with contextlib.redirect_stdout(listing):
            fight.main(["--list"])
        self.assertIn(f"GURPS 4e Codex creatures ({len(c.creature_names())})",
                      listing.getvalue())
        self.assertIn("dog-g4", listing.getvalue())


def same_turn(test, exe, state, plan):
    _, live = r.step(copy.deepcopy(state), plan)
    state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
    a, la = r.step(copy.deepcopy(state), plan)
    with bridge.native(exe, "replay"):
        b, lb = bridge.turn(copy.deepcopy(state), plan)
    test.assertEqual(dumps(la), dumps(lb))
    test.assertEqual(dumps(a), dumps(b))
    return la


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rows produce identical logs and states on the Python reference
    and the Rust kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_translated_rows_match_on_the_kernel(self):
        """Every translated prose row, held and used by the control hobgoblin
        against the evoker."""
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_codex_g4_wielder.json"
        families, ops = Counter(), Counter()
        try:
            for k, item in sorted(rules_table().items()):
                rules, _ = c.compile_entry(item["family"], item["name"], book=item["book"],
                                           **item["sample"])
                sheet = copy.deepcopy(base)
                label, rule = next(iter(rules.items()))
                label = "G4 " + label
                sheet["abilities"][label] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (k, report["errors"]))
                # A blocking spell answers an attack on the holder: the evoker
                # acts first (tests/test_blocking_spell.py checks the firing).
                blocking = rule["time"] == "before"
                plan = {} if rule["time"] == "initial" or blocking else {"main": label}
                for seed in range(2):
                    with self.subTest(row=k, seed=seed):
                        state = r.start(
                            [copy.deepcopy(evoker), copy.deepcopy(report)],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [0, 1] if blocking else [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        state["units"][1]["native"]["hp"] = 40  # room to heal
                        log = same_turn(self, self.exe, state, plan)
                        if blocking:
                            continue
                        if plan:
                            # A multi-second spell starts its casting first.
                            key = "casting" if rule.get("seconds") else "ability"
                            self.assertTrue(any(e.get(key) == label for e in log["events"]))
                        else:
                            groups = {m["group"] for m in state["units"][1]["mods"]}
                            self.assertTrue(any(gr.startswith("g4.") for gr in groups))
                families[item["family"]] += 1
                ops.update(e["op"] for e in rule["effects"])
                ops.update(s["op"] for e in rule["effects"] for s in e.get("effects", []))
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(sum(families.values()), 40)
        self.assertTrue({"profile", "mod", "heal", "native_check"} <= set(ops), ops)

    def test_creature_cards_match_on_the_kernel(self):
        """Every converted statblock: its first attack, and its Extra Attack
        rule, against the control hobgoblin (fixture d20 values)."""
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        turns = 0
        for fighter in sorted(c.creature_names()):
            report = c.creature_report(fighter, reviewed=True)
            self.assertTrue(report["ready"], (fighter, report["errors"]))
            card = report["card"]
            labels = [k for k in card["abilities"] if "Extra Attack" not in k][:1] + [
                k for k in card["abilities"] if "Extra Attack" in k][:1]
            for label in labels:
                with self.subTest(creature=fighter, attack=label):
                    state = r.start(
                        [report, copy.deepcopy(hob)],
                        [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                         dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                              standard=["Longsword"],
                              dodge_override=dict(value=0, label="fixture: no Dodge"))],
                        0, scoped=True,
                    )
                    state["order"] = [0, 1]
                    state["units"][1]["native"]["hp"] = 200
                    log = same_turn(self, self.exe, state, {"main": label})
                    self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                    turns += 1
        self.assertGreater(turns, 300)


if __name__ == "__main__":
    unittest.main()
