"""Drift checks for docs/FIGHT_ENGINE_REFERENCE.md and CLI discovery tests."""

import contextlib
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import abilities  # noqa: E402
import fight  # noqa: E402
from importers import translated  # noqa: E402
import noncombat  # noqa: E402


REF_PATH = ROOT / "docs" / "FIGHT_ENGINE_REFERENCE.md"


class EngineReferenceDocTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = REF_PATH.read_text(encoding="utf8")

    def _assert_documented(self, label, tokens):
        missing = sorted(tok for tok in tokens if f"`{tok}`" not in self.doc)
        self.assertEqual(
            missing,
            [],
            f"docs/FIGHT_ENGINE_REFERENCE.md is missing {label} tokens: {missing}",
        )

    def test_abilities_schema_documented(self):
        self._assert_documented("abilities.TIMES", abilities.TIMES)
        self._assert_documented("abilities.KEYS", abilities.KEYS)
        self._assert_documented("abilities.COMMON", abilities.COMMON)
        self._assert_documented("abilities.EXTRA ops", abilities.EXTRA.keys())
        self._assert_documented("abilities.EXTRA['profile']", abilities.EXTRA["profile"])
        self._assert_documented("abilities.EXTRA['energy']", abilities.EXTRA["energy"])
        self._assert_documented("abilities.EXTRA['mod']", abilities.EXTRA["mod"])
        self._assert_documented("abilities.MODS", abilities.MODS)
        self._assert_documented("abilities.TEST_STATS", abilities.TEST_STATS)
        self._assert_documented("abilities.SPELL_STATS", abilities.SPELL_STATS)
        self._assert_documented("abilities.RESIST_ENERGIES", abilities.RESIST_ENERGIES)
        self._assert_documented("abilities.DR_PROPERTIES", abilities.DR_PROPERTIES)

    def test_translated_and_noncombat_schema_documented(self):
        self._assert_documented("translated.KINDS", translated.KINDS)
        self._assert_documented("translated.WEAPON_KEYS", translated.WEAPON_KEYS)
        self._assert_documented("noncombat.CATEGORIES", noncombat.CATEGORIES)
        self._assert_documented("noncombat.OPS", noncombat.OPS.keys())
        for op, fields in noncombat.OPS.items():
            self._assert_documented(f"noncombat.OPS[{op!r}] fields", fields)

    def test_entry_docs_link_reference(self):
        readme = (ROOT / "README.md").read_text(encoding="utf8")
        gm_tools = (ROOT / "docs" / "runtime-control" / "GM_TOOLS.md").read_text(encoding="utf8")
        self.assertIn("docs/FIGHT_ENGINE_REFERENCE.md", readme)
        self.assertIn("--search", readme)
        self.assertIn("--inspect", readme)
        self.assertIn("FIGHT_ENGINE_REFERENCE.md", gm_tools)


class FightDiscoveryCliTests(unittest.TestCase):
    def _run_cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fight.main(list(argv))
        return code, buf.getvalue()

    def test_search_shocking_tr(self):
        code, out = self._run_cli("--search", "shocking", "--source", "tr")
        self.assertEqual(code, 0)
        self.assertIn("Matches for 'shocking'", out)
        self.assertIn("stun_test(shocking)", out)

    def test_search_iron_jaw_tr(self):
        code, out = self._run_cli("--search", "iron-jaw", "--source", "tr")
        self.assertEqual(code, 0)
        self.assertIn("tr-iron-jaw-from-", out)
        self.assertIn("mod:stun_resist=1", out)

    def test_search_no_matches(self):
        code, out = self._run_cli("--search", "nonexistent-xyz-999", "--source", "tr")
        self.assertEqual(code, 0)
        self.assertIn("No matches for 'nonexistent-xyz-999'", out)

    def test_inspect_translated_weapon(self):
        code, out = self._run_cli("--inspect", "tr-cavalry-spear")
        self.assertEqual(code, 0)
        self.assertIn("Selector: tr-cavalry-spear", out)
        self.assertIn('"proven": 2', out)
        self.assertIn("Side rule (passive):", out)
        self.assertIn("Status: bound", out)

    def test_inspect_ambiguous_tr_lists_variants(self):
        code, out = self._run_cli("--inspect", "tr-iron-jaw")
        self.assertEqual(code, 0)
        self.assertIn("tr-iron-jaw matches multiple translated entries:", out)
        self.assertIn("tr-iron-jaw-from-", out)

    def test_inspect_translated_fighter(self):
        code, out = self._run_cli("--inspect", "abyssal-sorcerer-tr")
        self.assertEqual(code, 0)
        self.assertIn("Fighter: Abyssal Sorcerer", out)
        self.assertIn("Translated Abyssal Sorcerer: translated from", out)
        self.assertIn("Rules:", out)

    def test_inspect_fighter_with_addon(self):
        code, out = self._run_cli("--inspect", "hobgoblin+tr-cavalry-spear")
        self.assertEqual(code, 0)
        self.assertIn("Fighter: Hobgoblin Warrior with Cavalry Spear", out)
        self.assertIn('"proven": 2', out)
        self.assertIn("Cavalry Spear (passive)", out)


if __name__ == "__main__":
    unittest.main()
