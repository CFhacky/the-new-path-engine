"""A sheet that lists a converted prestige class gets its BAB and base saves
from the class's committed progression kinds (scripts/sheets.py)."""

from pathlib import Path
import json
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sheets as s  # noqa: E402

# Invented classes, one per progression shape, so CI needs no private files.
INVENTED = {
    "blade adept": [dict(bab="good", fort="good", ref="poor", will="poor", levels=10)],
    "lore keeper": [dict(bab="avg", fort="poor", ref="good", will="good", levels=10)],
    "storm scholar": [dict(bab="poor", fort="good", ref="poor", will="good", levels=5)],
    "twin name": [dict(bab="good", fort="good", ref="poor", will="poor", levels=10),
                  dict(bab="poor", fort="poor", ref="poor", will="good", levels=5)],
}


def sheet(classes, **extra):
    raw = dict(name="P", system="35", reviewed=True, hp=60, ac=18, dr=0, defense=10,
               initiative=1, classes=classes,
               attributes={"str": 14, "dex": 12, "con": 14, "wis": 10})
    raw.update(extra)
    return s.compile_sheet(raw)


class Invented(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(s, "_prestige_rules", return_value=INVENTED)
        patch.start()
        self.addCleanup(patch.stop)

    def test_each_progression_kind(self):
        # (classes, quarters, bab, base saves fort/ref/will)
        cases = [
            ({"fighter": 5, "Blade Adept": 10}, 60, 15, (9, 5, 5)),
            ({"fighter": 5, "Lore Keeper": 10}, 50, 12, (7, 8, 8)),
            ({"fighter": 5, "Storm Scholar": 5}, 30, 7, (7, 3, 6)),
            ({"wizard": 7, "storm scholar": 5}, 24, 6, (6, 4, 8)),
        ]
        for classes, quarters, bab, saves in cases:
            with self.subTest(classes=classes):
                r = sheet(classes)
                self.assertEqual(r["errors"], [])
                self.assertEqual(r["derived"]["class_quarters"], quarters)
                self.assertEqual(r["card"]["bab"], bab)
                base = dict(zip(("fort", "ref", "will"), saves))
                self.assertEqual(r["derived"]["base_saves"], base)
                # Card saves are fight totals: base + Con / Dex / Wis modifier.
                self.assertEqual(r["card"]["saves"], dict(fort=base["fort"] + 2,
                                                          ref=base["ref"] + 1, will=base["will"]))

    def test_explicit_values_win(self):
        r = sheet({"fighter": 5, "Blade Adept": 10}, bab=14, saves={"fort": 3})
        self.assertEqual(r["card"]["bab"], 14)
        self.assertEqual(r["card"]["saves"], dict(fort=3, ref=6, will=5))
        self.assertIn("Explicit BAB overrides calculated progression", r["notes"])
        self.assertIn("Explicit saves override calculated progression", r["notes"])

    def test_too_many_levels_refused(self):
        r = sheet({"fighter": 2, "Storm Scholar": 6})
        self.assertIn("storm scholar has 5 levels; the sheet gives 6", r["errors"])
        self.assertNotIn("bab", r["derived"])
        self.assertNotIn("saves", r["card"])

    def test_total_level_cap_stays(self):
        r = sheet({"fighter": 11, "Blade Adept": 10})
        self.assertIn("Unknown class or epic progression needs explicit BAB", r["notes"])
        self.assertNotIn("bab", r["derived"])

    def test_unknown_and_ambiguous_keep_the_note(self):
        for name in ("Nobody's Class", "Twin Name"):
            with self.subTest(name=name):
                r = sheet({"fighter": 2, name: 3})
                self.assertIn("Unknown class or epic progression needs explicit BAB", r["notes"])
                self.assertNotIn("bab", r["derived"])
                self.assertNotIn("base_saves", r["derived"])
                self.assertNotIn("saves", r["card"])


# compile_sheet output for this base-class sheet before prestige classes were
# read (origin/main f39bd2a0), compared byte for byte.
BASE_RAW = dict(name="B", system="35", reviewed=True, hp=40, ac=15, dr=0, defense=10,
                initiative=1, classes={"fighter": 5, "rogue": 3},
                attributes={"str": 14, "dex": 16, "con": 12, "wis": 10})
BASE_BEFORE = (
    '{"card": {"ac": 15, "attributes": {"con": 12, "dex": 16, "str": 14, "wis": 10}, "bab": 7, '
    '"classes": {"fighter": 5, "rogue": 3}, "defense": 10, "dr": 0, "hp": 40, "initiative": 1, '
    '"level": 8, "max_hp": 40, "name": "B", "reviewed": true, "system": "35"}, "changes": [], '
    '"derived": {"ability_modifiers": {"con": 1, "dex": 3, "str": 2, "wis": 0}, "bab": 7, '
    '"base_saves": {"fort": 5, "ref": 5, "will": 2}, "class_quarters": 29, '
    '"dodge_basis": "unresolved", "ordinary_iteratives": [7, 2], "tier_by_level": 4}, '
    '"errors": [], "inverse_ranges": {}, "notes": ["Hybrid Dodge unresolved: supply a sourced '
    'value, native inputs (speed or DX and HT) or a labelled fixture override where Dodge is '
    'needed"], "sources": [{"ac": 15, "attributes": {"con": 12, "dex": 16, "str": 14, '
    '"wis": 10}, "classes": {"fighter": 5, "rogue": 3}, "defense": 10, "dr": 0, "hp": 40, '
    '"initiative": 1, "name": "B", "reviewed": true, "system": "35"}], "suggestions": '
    '{"dx": 13, "ht": 11, "native_martial_skill": 14, "native_skills": {}, '
    '"resistance_bands": {}, "st": 12}, "version": 1}'
)


class BaseOnly(unittest.TestCase):
    def test_unchanged_and_table_never_loaded(self):
        with mock.patch.object(s, "_prestige_rules", side_effect=AssertionError("loaded")):
            r = s.compile_sheet(json.loads(json.dumps(BASE_RAW)))
        self.assertEqual(json.dumps(r, sort_keys=True), BASE_BEFORE)

    def test_unloadable_table_keeps_the_note(self):
        with mock.patch.object(s, "_PRESTIGE", None), \
                mock.patch.dict(sys.modules, {"importers.codex_recovered_other": None,
                                              "scripts.importers.codex_recovered_other": None}):
            r = sheet({"fighter": 2, "Knight of the Chase": 3})
            self.assertIn("Unknown class or epic progression needs explicit BAB", r["notes"])


class Committed(unittest.TestCase):
    """Two real names from the committed Dragon Magazine table."""

    def test_real_names(self):
        knight = s.prestige_class("knight of the chase")
        aero = s.prestige_class("AEROMANCER")
        if knight is None or aero is None:
            self.skipTest("committed prestige class table not loadable here")
        self.assertEqual((knight["bab"], knight["fort"], knight["ref"], knight["will"],
                          knight["levels"]), ("good", "good", "poor", "poor", 10))
        self.assertEqual((aero["bab"], aero["fort"], aero["ref"], aero["will"], aero["levels"]),
                         ("poor", "good", "poor", "good", 5))
        r = sheet({"fighter": 5, "Knight of the Chase": 10})
        self.assertEqual((r["card"]["bab"], r["derived"]["base_saves"]),
                         (15, dict(fort=9, ref=5, will=5)))
        r = sheet({"wizard": 7, "Aeromancer": 5})
        self.assertEqual((r["card"]["bab"], r["derived"]["base_saves"]),
                         (6, dict(fort=6, ref=4, will=8)))

    def test_example_sheets_compile(self):
        if s.prestige_class("knight of the chase") is None:
            self.skipTest("committed prestige class table not loadable here")
        for path, bab, saves in (
            ("knight-of-the-chase.json", 15, dict(fort=11, ref=6, will=5)),
            ("aeromancer.json", 6, dict(fort=7, ref=6, will=9)),
        ):
            with self.subTest(path=path):
                r = s.compile_sheet(json.loads(
                    (ROOT / "examples" / "characters" / "prestige" / path).read_text("utf8")))
                self.assertEqual(r["errors"], [])
                self.assertEqual((r["card"]["bab"], r["card"]["saves"]), (bab, saves))


if __name__ == "__main__":
    unittest.main()
