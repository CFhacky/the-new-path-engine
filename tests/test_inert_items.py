"""Inert items: gear with no combat rule as a record a sheet carries.

scripts/importers/inert_items.py turns a Codex row that every converter finds
free of combat rules into a possession record (name, source, cost, weight,
availability, encumbrance, every structured field, and a sha256 pointer to the
text in the private export). abilities.validate_inventory accepts it under
``inventory.<name>.item``. Possession compiles no rule, so the reference turn
(roster) and the kernel turn run the same fight, event for event, with the
items carried and without them.

The parity and validation tests use an invented row. The export-backed tests
skip when the private export is absent (CI); nothing read from it is written.
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities as a  # noqa: E402
import characters  # noqa: E402
import importers  # noqa: E402
import rule_sources  # noqa: E402
from importers import inert_items as m  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
PAIR = ("hobgoblin-warrior.json", "dire-rat.json")
SKIP = (f"no private Codex export at {m.export_path()} (set NEW_PATH_CODEX_EXPORT); "
        "book text is never in the repository")
# An invented row in the export's shape (no book text).
ROW = dict(fam="wh40krp_gear", sys="WH40K Roleplay", name="Test Lamp", book="Invented Book",
           page=7, f=dict(category="Tools", line=1, weight="1 kg", cost="10",
                          availability="Common"),
           full="Invented description of a lamp with no rule.")
WFRP_ROW = dict(fam="wfrp_gear", sys="WFRP", name="Test Rope", book="Invented Book", page="12",
                f=dict(category="other", price="5 gc", encumbrance="20", availability="Plentiful"),
                full="Invented description of a rope.")


def dumps(x):
    return json.dumps(x, sort_keys=True)


def compile_sheet(sheet):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sheet.json"
        path.write_text(json.dumps(sheet), encoding="utf8")
        return characters.compile_files([path])


def sheets(items=()):
    out = []
    for name in PAIR:
        sheet = json.loads((CONTROLS / name).read_text(encoding="utf8"))
        for item in items:
            m.carry(sheet, copy.deepcopy(item))
        out.append(sheet)
    return out


class Record(unittest.TestCase):
    def test_record_carries_every_field(self):
        item = m.record(ROW)
        self.assertEqual(set(item), m.RECORD_KEYS)
        self.assertEqual((item["cost"], item["weight"], item["availability"], item["encumbrance"]),
                         ("10", "1 kg", "Common", None))
        self.assertEqual(item["page"], "7")
        self.assertEqual(item["edition"], "wh40k roleplay")
        self.assertEqual(item["fields"], ROW["f"])
        self.assertEqual(item["text"], dict(export="codex", family="wh40krp_gear", book="Invented Book",
                                            name="Test Lamp", sha256=m.digest(ROW["full"])))
        self.assertNotIn(ROW["full"], json.dumps(item))  # a pointer, never the text
        self.assertTrue(m.carries_all(ROW, item))
        rope = m.record(WFRP_ROW)
        self.assertEqual((rope["cost"], rope["encumbrance"], rope["weight"]), ("5 gc", "20", None))
        self.assertTrue(m.carries_all(WFRP_ROW, rope))

    def test_dropped_field_is_not_converted(self):
        item = m.record(ROW)
        for key in ("cost", "availability"):
            short = copy.deepcopy(item)
            short[key] = None
            self.assertFalse(m.carries_all(ROW, short), key)
        short = copy.deepcopy(item)
        del short["fields"]["weight"]
        self.assertFalse(m.carries_all(ROW, short))

    def test_row_without_text_has_no_record(self):
        with self.assertRaisesRegex(ValueError, "needs the row's text"):
            m.record(dict(ROW, full=""))


class Validation(unittest.TestCase):
    def check(self, record):
        a.validate_inventory({"x": dict(state="carried", location="pack", item=record)})

    def test_sheet_carries_the_record(self):
        report = compile_sheet(sheets([m.record(ROW), m.record(WFRP_ROW)])[0])
        self.assertTrue(report["ready"], report["errors"])
        held = report["card"]["inventory"]["Test Lamp"]
        self.assertEqual(held, dict(state="carried", location="pack", item=m.record(ROW)))
        self.assertEqual(set(report["card"]["abilities"]),
                         set(compile_sheet(sheets()[0])["card"]["abilities"]))

    def test_malformed_records_refused(self):
        good = m.record(ROW)
        bad = [dict(good, effects=[]), {k: v for k, v in good.items() if k != "text"},
               dict(good, text=dict(good["text"], sha256="0" * 63)),
               dict(good, text=dict(good["text"], name="Other")),
               dict(good, text=dict(good["text"], export="https://example.org")),
               dict(good, cost=10), dict(good, fields={"x": [1]}), dict(good, name=" ")]
        for record in bad:
            with self.subTest(record=sorted(record)), self.assertRaises(ValueError):
                self.check(record)
        self.check(good)

    def test_sources_still_required_without_an_item(self):
        with self.assertRaisesRegex(ValueError, "inventory sources required"):
            a.validate_inventory({"x": dict(state="carried", location="pack")})
        with self.assertRaisesRegex(ValueError, "duplicate|already holds"):
            m.carry(m.carry({}, m.record(ROW)), m.record(ROW))


class Plugin(unittest.TestCase):
    def test_registered(self):
        self.assertIn(m, importers.converters())

    def test_other_families_do_not_answer(self):
        self.assertFalse(m.codex_converted("35", "creature", "x", "y"))
        self.assertFalse(m.codex_converted("wfrp", "wh40krp_gear", "x", "y"))
        self.assertFalse(m.codex_converted("5e", "dnd5e_item", "No Such Book", "No Such Item"))

    def test_verdict_tags(self):
        for tag in ("source: no combat rule in the text (utility or plot item)",
                    "source: no combat effect", "source: no combat rule (opens locks)",
                    "no combat rule: inert item (name, weight, cost, availability)"):
            self.assertTrue(m.NO_COMBAT.match(tag), tag)
        for tag in ("source: no combat effect found (keyword triage)",
                    "no combat rule: descriptive or roleplaying effect",
                    "needs primitive: disguised appearance (no combat effect)"):
            self.assertFalse(m.NO_COMBAT.match(tag), tag)
        self.assertTrue(m.NO_RECORD.match("source: not in SRD 5.1 (no coded 5e record)"))
        self.assertFalse(m.NO_RECORD.match("source: summoned creature's stat block is not in the entry"))

    def test_text_screen(self):
        # Invented sentences of the kinds the converters' triage tags missed:
        # an ability score, granted resistances, raised zombies, a stun
        # attack, a +1 weapon, a flying speed, a split OCR word ("sum- mon").
        for text in ("Your Strength score is 20 while you wear it.",
                     "You gain those resistances until the creature dies.",
                     "Corpses within 30 feet are raised as zombies.",
                     "It swoops to strike with stunning discharges.",
                     "It turns into a +1 rapier.", "You have a flying speed.",
                     "You can sum- mon an arrow.", "They make good sling ammunition."):
            self.assertTrue(m.combat_terms(text), text)
        for text in ("A leather bag with shoulder straps.", "Rolled paper tubes.",
                     "Self-cleaning clothes. Component Spells: Clean."):
            self.assertEqual(m.combat_terms(text), [], text)
        self.assertEqual(m.prose("Table 1: Tools Name kg Availability Caltrop | 6 | 0.1kg | Rare"),
                         " Rare")


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Parity(unittest.TestCase):
    """Both engines run the pair identically with and without carried items."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def run_pair(self, reports, python):
        import kernel_bridge as bridge

        with bridge.native(self.exe), bridge.counting() as seen:
            result = characters.run_pair(reports, 0, 3, 40, python=python)
        self.assertEqual(sum(seen.values()) > 0, not python)  # the kernel turn ran
        return result

    def strip(self, result):
        # The sheets' digests differ by the inventory; nothing else may.
        return {k: v for k, v in result.items() if k != "fingerprints"}

    def test_carried_items_change_no_event(self):
        bare = [compile_sheet(s) for s in sheets()]
        carried = [compile_sheet(s) for s in sheets([m.record(ROW), m.record(WFRP_ROW)])]
        for report in carried:
            self.assertTrue(report["ready"], report["errors"])
            self.assertIn("Test Lamp", report["card"]["inventory"])
        runs = {}
        for label, reports in (("bare", bare), ("carried", carried)):
            for python in (True, False):
                runs[label, python] = self.strip(self.run_pair(reports, python))
        self.assertEqual(dumps(runs["carried", False]), dumps(runs["carried", True]))
        self.assertEqual(dumps(runs["carried", True]), dumps(runs["bare", True]))
        one = [characters.run_pair(carried, 4, 1, 40, python=True)]
        import kernel_bridge as bridge

        with bridge.native(self.exe):
            one.append(characters.run_pair(carried, 4, 1, 40))
        self.assertEqual(dumps(one[0]["events"]), dumps(one[1]["events"]))
        self.assertEqual(dumps(one[0]["final"]), dumps(one[1]["final"]))
        self.assertGreater(len(one[0]["events"]), 0)


@unittest.skipUnless(m.available(), SKIP)
class Export(unittest.TestCase):
    """The converted rows of the private export."""

    @classmethod
    def setUpClass(cls):
        cls.converted = {}
        for (family, _, _), rows in m.index().items():
            for row in rows:
                edition = rule_sources.edition(row["sys"])
                if m.codex_converted(edition, family, row.get("book"), row["name"]):
                    cls.converted.setdefault(family, []).append((edition, row))

    def test_counts(self):
        counts = {f: len(v) for f, v in self.converted.items()}
        self.assertGreaterEqual(counts.get("wh40krp_gear", 0), 30)
        self.assertGreaterEqual(counts.get("gurps3e_item", 0), 15)
        self.assertGreaterEqual(counts.get("dnd5e_item", 0), 15)
        # WFRP gear rows are all weapons or armour; no term is a definition.
        self.assertNotIn("wfrp_gear", counts)
        self.assertNotIn("terms_and_affixes", counts)

    def test_every_record_validates_and_points_at_its_text(self):
        for family, rows in self.converted.items():
            for edition, row in rows:
                with self.subTest(family=family, name=row["name"]):
                    item = m.record(row)
                    a.validate_inert_item(item, row["name"])
                    self.assertTrue(m.carries_all(row, item))
                    self.assertEqual(m.combat_terms(row["full"]), [])
                    self.assertGreaterEqual(len(m.prose(row["full"]).split()), m.PROSE_WORDS)
                    self.assertEqual(m.digest(m.text(item)), item["text"]["sha256"])
                    self.assertEqual(importers.status(edition, family, row.get("book"), row["name"]),
                                     ("inert_items_converted", None))

    def test_rows_with_a_combat_gap_stay_gaps(self):
        # A row any converter finds a primitive for is never inert.
        for (family, _, _), rows in m.index().items():
            for row in rows:
                edition = rule_sources.edition(row["sys"])
                if m.codex_converted(edition, family, row.get("book"), row["name"]):
                    continue
                verdict, why = m.verdict(edition, family, row.get("book"), row["name"])
                self.assertIsNone(verdict)
                self.assertTrue(why)

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_a_converted_row_of_each_family_fights_on_both_engines(self):
        import kernel_bridge as bridge

        exe = kernel()
        items = [m.record(rows[0][1]) for _, rows in sorted(self.converted.items())]
        reports = [compile_sheet(s) for s in sheets(items)]
        for report in reports:
            self.assertTrue(report["ready"], report["errors"])
        python = characters.run_pair(reports, 1, 1, 40, python=True)
        with bridge.native(exe):
            native = characters.run_pair(reports, 1, 1, 40)
        self.assertEqual(dumps(python), dumps(native))


if __name__ == "__main__":
    unittest.main()
