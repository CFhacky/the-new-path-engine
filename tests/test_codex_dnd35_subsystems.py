"""Codex 3.5 subsystems converter: powers, maneuvers, mysteries, utterances,
soulmelds and vestiges translated from the Codex text into engine rules.

The private Codex export is not in the repository; the tests run on the
committed table. With the export present (CODEX_EXPORT), the row digests are
checked against it."""

import copy
import json
import os
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
import translator_scores  # noqa: E402
from importers import codex_dnd35_subsystems as c  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = os.environ.get("CODEX_EXPORT", str(ROOT.parent / "private" / "codex-build" / "engine_data.json"))


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Table(unittest.TestCase):
    def test_every_entry_validates_in_the_engine(self):
        for key, entry in c.table().items():
            with self.subTest(key=key):
                c.check_entry(c.family_of(key), entry)

    def test_entries_and_gaps_are_disjoint_and_pinned(self):
        self.assertFalse(set(c.table()) & set(c.gaps()))
        for key, entry in {**c.table(), **c.gaps()}.items():
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$", key)
            self.assertIn(c.family_of(key), c.FAMILIES)

    def test_no_source_text_is_committed(self):
        for path in c.DATA.iterdir():
            data = json.loads(path.read_text(encoding="utf8"))
            for entry in data.values():
                self.assertLessEqual(set(entry), {"sha256", "rule", "params", "omits",
                                                  "spell_level", "gap", "tags"})

    def test_every_family_converts_something(self):
        families = Counter(c.family_of(k) for k in c.table())
        for family in c.FAMILIES:
            self.assertGreater(families[family], 0, family)

    @unittest.skipUnless(Path(EXPORT).exists(), "private Codex export not present")
    def test_digests_match_the_export(self):
        self.assertEqual(c.verify(EXPORT), len(c.table()) + len(c.gaps()))


class Plugin(unittest.TestCase):
    def test_prc8_rows_stay_with_their_converters(self):
        for family, book, name in (("maneuver", "Tome of Battle", "Mountain Hammer"),
                                   ("power", "Expanded Psionics Handbook", "Energy Bolt")):
            self.assertTrue(c.codex_converted("35", family, book, name))
        for key in c.table():
            family, book, name = key.split("|", 2)
            self.assertFalse(c.prc8_owned("35", family, book, name), key)
        # PRC8-converted rows are theirs, not ours.
        for family, book, name in (("maneuver", "Tome of Battle", "Inferno Blast"),
                                   ("maneuver", "Tome of Battle", "Flashing Sun")):
            self.assertFalse(c.codex_converted("35", family, book, name))

    def test_gap_reason_reported(self):
        key = next(iter(c.gaps()))
        family, book, name = key.split("|", 2)
        self.assertFalse(c.codex_converted("35", family, book, name))
        self.assertEqual(c.codex_gap("35", family, book, name), c.gaps()[key]["gap"])

    def test_other_editions_are_not_claimed(self):
        self.assertFalse(c.codex_converted("5e", "maneuver", "Tome of Battle", "Mountain Hammer"))


class Compile(unittest.TestCase):
    def test_strike_renders_the_weapon(self):
        rule, receipt, casting = c.compile_entry(
            "maneuver", "Mountain Hammer", attack=7, dice="1d8", bonus=3, critical=19,
            multiplier=2)
        self.assertIsNone(casting)
        self.assertEqual(receipt["converter"], c.NAME)
        self.assertIn("1d8", dumps(rule))

    def test_power_casting_record_and_pool(self):
        entry = c.find("power", "Energy Bolt")[1]
        params = {k: 5 for k in entry["params"]}
        rule, receipt, casting = c.compile_entry("power", "Energy Bolt", concentration=9,
                                                 pool="psi", **params)
        self.assertEqual(casting, dict(level=entry["spell_level"], concentration=9))
        self.assertEqual(list(rule["cost"]), ["psi"])

    def test_powers_keep_their_discipline_and_descriptor_tags(self):
        # Spellcasting modifiers read them from the compiled effects; a
        # rebuild of the table once dropped every one.
        powers = {k: v for k, v in c.table().items() if c.family_of(k) == "power"}
        untagged = sorted(k for k, v in powers.items() if not v.get("tags"))
        self.assertEqual(untagged, [])
        entry = c.find("power", "Concussive Detonation")[1]
        self.assertEqual(entry["tags"], ["force", "psychokinesis"])
        rule, _, _ = c.compile_entry("power", "Concussive Detonation", concentration=9,
                                     pool="psi", **{k: 5 for k in entry["params"]})
        self.assertEqual(rule["effects"][0]["spell"], ["psionic", "force", "psychokinesis"])

    def test_vestige_compiles_to_several_abilities(self):
        rule, _, _ = c.compile_entry("vestige", "Balam", level=8, key=3)
        self.assertEqual(rule["Prescience"]["effects"][0]["value"], 2)
        self.assertIn("Icy Glare", rule)

    def test_soulmeld_scales_with_essentia(self):
        rule, _, _ = c.compile_entry("soulmeld", "Armguards of Disruption", essentia=3)
        self.assertEqual({e["value"] for e in rule["effects"]}, {3})

    def test_refusals(self):
        with self.assertRaises(KeyError):
            c.compile_entry("power", "Mind Thrust", level=5, key=3)
        with self.assertRaises(KeyError):
            c.compile_entry("soulmeld", "Armguards of Disruption")
        with self.assertRaises(ValueError):
            c.compile_entry("soulmeld", "Armguards of Disruption", essentia="3")
        with self.assertRaises(ValueError):
            c.compile_entry("soulmeld", "Armguards of Disruption", essentia=1, speed=30)

    def test_fight_sheets_are_ready(self):
        for name in ("codex-mountain-hammer", "codex-energy-bolt", "codex-killing-shadows",
                     "codex-strike-of-might", "codex-lightning-gauntlets", "codex-amon"):
            with self.subTest(name=name):
                report, actor, notes = c.fight_sheet(name)
                self.assertTrue(report["ready"], report["errors"])
                self.assertTrue(abilities.validate(report)["ready"])

    def test_report_matches_the_converter(self):
        text = (ROOT / "migration" / "CODEX_dnd35_subsystems.md").read_text(encoding="utf8")
        mark = "<!-- generated: python scripts/importers/codex_dnd35_subsystems.py --markdown -->"
        start = text.index(mark) + len(mark)
        end = text.index("<!-- end generated -->")
        self.assertEqual(text[start:end].strip(), c.markdown().strip())


def kind(rule):
    """Effect kinds a rule exercises, for the parity spread."""
    rules = rule.values() if "effects" not in rule else [rule]
    out = set()
    for sub in rules:
        for e in sub["effects"]:
            out.add(e["op"] + (":" + e["stat"] if e["op"] == "mod" else ""))
            if e["op"] == "profile" and e.get("on_hit"):
                out.add("on_hit")
            if e.get("save"):
                out.add("save")
    return out


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted row, compiled onto the hobgoblin control, plays its
    turn identically on the Python reference and the kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_converted_rows_match_on_the_kernel(self):
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_codex_dnd35_subsystems.json"
        ran, kinds = 0, set()
        try:
            for key in sorted(c.table()):
                card, receipt, castings = c.fighter_sheet(key)
                tmp.write_text(json.dumps(card), encoding="utf8")
                report = characters.compile_files([tmp])
                report.setdefault("castings", {}).update(castings)
                self.assertTrue(report["ready"], report["errors"])
                label = card["policy"][0]
                rule = report["rules"][label]
                time = rule["time"]
                plan = ({"main": label} if time == "main" else
                        {"swift": label, "main": "Longsword"} if time == "swift" else {})
                low = rule.get("when") == "critical_hp"
                target = copy.deepcopy(evoker)
                text = json.dumps(rule)
                if '"ability_damage"' in text:
                    # Ability damage needs the target's base score (and Hit
                    # Dice for Constitution): the evoker control's own.
                    translator_scores.control(target)
                if any(e.get("stat") in abilities.ABILITIES for e in rule["effects"]):
                    # A change to the manifester's own score: the hobgoblin
                    # control's scores, and the score in its longsword.
                    translator_scores.control(report)
                if any(e["op"] == "entangle" for e in rule["effects"]):
                    # Fixture scores: an entanglement's Dexterity penalty needs a
                    # base score (abilities.check_ability_mod); the control has none.
                    target["card"]["attributes"] = dict(str=10, dex=12, con=12, int=16, wis=10, cha=10)
                if '"only"' in json.dumps(rule) or '"except"' in json.dumps(rule):
                    # A creature type filter reads the target's type; the
                    # control records none (abilities.creature_type_gate).
                    target["card"]["type"] = dict(type="humanoid", subtypes=["human"])
                for seed in range(2):
                    with self.subTest(row=key, seed=seed):
                        state = r.start(
                            [copy.deepcopy(target), copy.deepcopy(report)],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True, flat_footed=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        if low:
                            state["units"][1]["native"]["hp"] = 1
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        with bridge.native(self.exe, "replay"):
                            b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                ran += 1
                kinds |= kind(c.table()[key]["rule"])
        finally:
            if tmp.exists():
                tmp.unlink()
        self.assertGreaterEqual(ran, 40)
        self.assertGreaterEqual(len(kinds), 8, kinds)


if __name__ == "__main__":
    unittest.main()
