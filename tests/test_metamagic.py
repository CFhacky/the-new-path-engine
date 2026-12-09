"""Metamagic alteration, metamagic on a sheet entry, initiative modifiers and
the Codex spell and feat fighters (fight.py CONVERTED_FIGHTERS)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import abilities as a  # noqa: E402
import metamagic as m  # noqa: E402
from scripts import importers  # noqa: E402
from scripts.importers import _codex_fighters as fighters  # noqa: E402
from scripts.importers import codex_dnd35_spell as spells  # noqa: E402

BOLT = {"time": "main", "verbal": True, "provokes": True, "effects": [
    {"op": "energy", "target": "other", "kind": "fire", "value": "6d6", "radius": 20, "max_range": 400,
     "save": "ref", "dc": 14, "half": True, "sr": True, "cl": 6, "spell": ["arcane", "evocation", "fire"]}]}
BUFF = {"time": "main", "effects": [
    {"op": "mod", "target": "self", "stat": "accuracy", "value": 1, "turns": 3, "group": "x"}]}


class Alter(unittest.TestCase):
    def test_each_alteration(self):
        rule, up = m.alter(BOLT, [{"op": "empower"}])
        self.assertEqual((rule["effects"][0]["empower"], up), (True, 2))
        rule, up = m.alter(BOLT, [{"op": "maximize"}])
        self.assertEqual((rule["effects"][0]["value"], up), (36, 3))
        rule, up = m.alter(BOLT, [{"op": "maximize"}, {"op": "empower"}])
        e = rule["effects"][0]
        self.assertEqual((e["value"], e["empower"], e["maximize"], up), ("6d6", True, True, 5))
        a.validate_effect(e, {})
        rule, _ = m.alter(BOLT, [{"op": "widen"}, {"op": "enlarge"}])
        self.assertEqual((rule["effects"][0]["radius"], rule["effects"][0]["max_range"]), (40, 800))
        rule, up = m.alter(BOLT, [{"op": "quicken"}, {"op": "silent"}])
        self.assertEqual((rule["time"], "provokes" in rule, "verbal" in rule, up), ("swift", False, False, 5))
        rule, up = m.alter(BOLT, [{"op": "heighten", "to": 5}], spell_level=3)
        self.assertEqual((rule["effects"][0]["dc"], up), (16, 2))
        rule, _ = m.alter(BOLT, [{"op": "energy", "energy": "cold"}])
        self.assertEqual((rule["effects"][0]["kind"], rule["effects"][0]["spell"]),
                         ("cold", ["arcane", "evocation", "cold"]))
        rule, _ = m.alter(BOLT, [{"op": "penetration", "value": 4}])
        self.assertEqual(rule["effects"][0]["cl"], 10)
        rule, up = m.alter(BUFF, [{"op": "extend"}])
        self.assertEqual((rule["effects"][0]["turns"], up), (6, 1))
        self.assertEqual(BOLT["effects"][0]["value"], "6d6")

    def test_nothing_to_alter_is_refused(self):
        for rule, op in ((BUFF, "empower"), (BOLT, "extend"), (BUFF, "widen"), (BUFF, "silent")):
            with self.subTest(op=op), self.assertRaises(m.Unsupported):
                m.alter(rule, [{"op": op}])
        with self.assertRaises(ValueError):
            m.alter(BOLT, [{"op": "heighten", "to": 2}], spell_level=3)


class Sheet(unittest.TestCase):
    def test_metamagic_on_a_codex_spell(self):
        key = "spell|SRD 3.5|Delayed Blast Fireball"
        family, book, name = key.split("|", 2)
        base = spells.table()[key]["spell_level"]
        params = dict(spells.sample_params(key), spell_level=base + 2)
        raw = {"codex_spell": name, "book": book, "family": family, "params": params,
               "metamagic": [{"feat": "Empower Spell", "book": "SRD 3.5"}]}
        rules, receipt, casting = importers.compile_sheet_entry(name, raw, "35")
        effects = [e for r in rules.values() for e in r["effects"] if e.get("op") == "energy"]
        self.assertTrue(effects and all(e.get("empower") for e in effects))
        self.assertEqual(receipt["spell_level"], base + 2)
        with self.assertRaises(ValueError):
            importers.compile_sheet_entry(name, dict(raw, params=dict(params, spell_level=base + 1)), "35")

    def test_metamagic_rod_on_a_codex_spell(self):
        # A rod (DMG metamagic rods, codex_dnd35_items): no slot increase, one
        # of its three daily uses, spells of its level cap or lower.
        key = "spell|SRD 3.5|Delayed Blast Fireball"
        family, book, name = key.split("|", 2)
        base = spells.table()[key]["spell_level"]
        params = dict(spells.sample_params(key), spell_level=base)
        rod = {"rod": "Metamagic, Empower, Greater", "book": "Dungeon Master's Guide v3.5"}
        raw = {"codex_spell": name, "book": book, "family": family, "params": params,
               "metamagic": [rod]}
        rules, receipt, _ = importers.compile_sheet_entry(name, raw, "35")
        (rule,) = rules.values()
        self.assertTrue(all(e.get("empower") for e in rule["effects"] if e["op"] == "energy"))
        self.assertEqual(rule["cost"].get("cx_metamagic_empower_greater"), 1)
        self.assertEqual(receipt["spell_level"], base)
        with self.assertRaises(ValueError):   # a 7th-level spell is over the normal rod's 6th
            importers.compile_sheet_entry(name, dict(raw, metamagic=[dict(rod, rod="Metamagic, Empower")]), "35")


class FeatRows(unittest.TestCase):
    def test_greater_power_penetration_stacks_with_its_prerequisite(self):
        from scripts.importers import codex_dnd35_feat as feats
        alteration, slots, cost = feats.metamagic("GREATER POWER PENETRATION", "Expanded_Psionics_Handbook")
        self.assertEqual((alteration, slots, cost), ({"op": "penetration", "value": 8}, 0, {"psionic_focus": 1}))


class Initiative(unittest.TestCase):
    def test_initiative_mods_add_by_bonus_type(self):
        report = {"card": {"initiative": 3, "dex": 12}}
        unit = {"mods": [
            {"stat": "initiative", "value": 4, "group": "improved"},
            {"stat": "initiative", "value": 2, "group": "reconnoiter"},
            {"stat": "accuracy", "value": 5, "group": "other"}]}
        self.assertEqual(a.initiative(report, unit), 9)


class Fighters(unittest.TestCase):
    def test_every_listed_fighter_names_a_converted_row(self):
        names = fighters.names()
        self.assertGreater(len(names), 100)
        self.assertEqual(len(names), len(set(names)))
        for name in ("codex-spell-moonfire", "codex-feat-empower-spell", "codex-feat-improved-initiative"):
            self.assertIn(name, names)

    def test_fighters_compile(self):
        for name in ("codex-spell-moonfire", "codex-feat-empower-spell", "codex-feat-maximize-power",
                     "codex-feat-epic-power-penetration", "codex-feat-improved-initiative"):
            with self.subTest(name=name):
                report, settings, notes = fighters.fight_sheet(name)
                self.assertFalse(report.get("errors"))
                self.assertTrue(notes)


if __name__ == "__main__":
    unittest.main()
