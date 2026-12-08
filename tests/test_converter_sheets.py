"""Sheets name converted entries, and fight.py runs every converted creature.

A sheet ability {"prc8_spell": ...}, {"psionic": ...}, {"maneuver": ...},
{"templeplus": ...}, {"5e_spell": ...}, {"gurps_gear": ...} and the rest
(scripts/importers/__init__.py SHEET_KEYS) compiles through the converter at
load time, keeps its sheet position, and is usable by the automatic fighter.
"""

import copy
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
import fight  # noqa: E402
import characters  # noqa: E402
import combat_log  # noqa: E402
import roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

MIX = ROOT / "examples" / "characters" / "controls" / "converted-mix.json"
CONVERTED = ["Scintillating Sphere", "Orb of Fire", "Energy Ray", "Steely Strike"]


class ConverterSheets(unittest.TestCase):
    def test_sheet_compiles_every_converter_key_in_order(self):
        report = characters.compile_files([MIX])
        self.assertEqual(report["errors"], [])
        abilities = report["card"]["abilities"]
        self.assertEqual(list(abilities)[:4], CONVERTED)
        for name in CONVERTED:
            self.assertIn("effects", abilities[name])
        converters = sorted(x.get("converter") for x in report["spell_sources"])
        self.assertEqual(converters, ["maneuver", "prc8_spell", "psionic", "templeplus"])

    def test_unknown_entry_is_a_sheet_error(self):
        report = characters.compile_files([MIX])
        self.assertEqual(report["errors"], [])
        import json, tempfile
        data = json.loads(MIX.read_text(encoding="utf8"))
        data["abilities"]["Bogus"] = {"prc8_spell": "No Such Spell", "params": {}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.json"
            path.write_text(json.dumps(data), encoding="utf8")
            bad = characters.compile_files([path])
        self.assertTrue(any("Bogus" in str(e) for e in bad["errors"]), bad["errors"])

    def test_automatic_fighter_casts_converted_spells(self):
        trace, final, skipped, engine = fight.run([str(MIX)], ["hobgoblin"], 0, python=True)
        text = fight.prose(trace)
        self.assertIn("uses Scintillating Sphere", text)
        self.assertEqual(fight.winner(trace, final), "Converted Mix")

    @unittest.skipUnless(NATIVE, "Rust kernel unavailable")
    def test_kernel_matches_reference_with_converted_sheet(self):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
        for seed in (0, 1, 2):
            py = fight.run([str(MIX)], ["hobgoblin"], seed, python=True)
            rs = fight.run([str(MIX)], ["hobgoblin"], seed)
            self.assertEqual(rs[3], "Rust kernel")
            # Same events and outcome; the engines may order keys inside an event differently.
            import json
            norm = lambda trace: json.dumps(trace, sort_keys=True, default=str)
            self.assertEqual(norm(py[0]), norm(rs[0]), seed)
            self.assertEqual(fight.winner(*py[:2]), fight.winner(*rs[:2]), seed)

    def test_5e_and_gurps_creatures_fight(self):
        self.assertGreater(len(fight.dnd5e_names()), 250)
        trace, final, _, _ = fight.run(["5e-goblin"], ["hobgoblin"], 0, python=True)
        self.assertIn(fight.winner(trace, final), ("Goblin", "Hobgoblin Warrior"))
        from importers import gcs_gurps
        self.assertGreater(len(gcs_gurps.creature_names()), 100)
        trace, final, _, _ = fight.run(["arik"], ["troll-gcs"], 0, python=True)
        self.assertEqual(fight.winner(trace, final), "Arik")


if __name__ == "__main__":
    unittest.main()
