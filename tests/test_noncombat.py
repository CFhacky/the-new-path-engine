"""Non-combat effect records: rows with no fight rule, usable out of a fight.

scripts/importers/noncombat.py turns a Codex row every converter finds free of
combat rules into a record of scripts/noncombat.py (timing cells, stated check
and reaction modifiers, senses, movement, uses, charges, what a divination
reveals, proficiencies; or no effect at all for pure description), with a
sha256 pointer to the row's text in the private export. A sheet carries
records under ``noncombat``; the reference and kernel turns run the same fight
with and without them, the kernel refuses the same malformed records the
reference refuses, and the card comes back from the kernel unchanged.

A row the keyword screen holds may have been re-read in full by two readers
(scripts/importers/data/noncombat_reviewed.json): while its text is the text
they read, their verdict replaces the screen.

The unit and parity tests use invented rows (no book text). The export-backed
tests skip when the private export is absent (CI); nothing read from it is
written.
"""

import copy
import json
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities as a  # noqa: E402
import characters  # noqa: E402
import importers  # noqa: E402
import noncombat as nc  # noqa: E402
import rule_sources  # noqa: E402
import skill_check  # noqa: E402
from importers import noncombat as m  # noqa: E402
from importers import table_resolved  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
PAIR = ("hobgoblin-warrior.json", "dire-rat.json")
SKIP = (f"no private Codex export at {m.export_path()} (set NEW_PATH_CODEX_EXPORT); "
        "book text is never in the repository")
# Invented rows in the export's shape (no book text).
SPELL = dict(
    fam="spell", sys="D&D 3.5e", name="Test Lantern Sight", book="Invented Book", page=3,
    f=dict(school="Divination", level="Sor/Wiz 1"),
    full=("Divination\n\nLevel: Sor/Wiz 1\n\nCasting Time: 1 standard\naction\n\n"
          "Range: Personal\n\nDuration: 10 min./level\n\n"
          "You learn the direction and distance of the nearest door. You gain a +2 bonus "
          "on Search and Spot checks and darkvision out to 60 feet. You can use this once "
          "per day."))
TALENT = dict(
    fam="wh40krp_talent", sys="WH40K Roleplay", name="Test Courtier", book="Invented Book",
    page="9", f=dict(prerequisites="Fel 30", group=False),
    full="Test Courtier\nFel 30\nThe character gains a +10 bonus to all Fellowship Tests "
         "with nobles and a +10 to Charm Skill Tests.")
TRAIT = dict(
    fam="gurps_trait", sys="GURPS 4e", name="Test Manner", book="Invented Book", page="1",
    f=dict(cost="5"), full="Test Manner 5 points You get +2 on all reaction rolls.")
PLAIN = dict(
    fam="gurps3e_item", sys="GURPS 3e", name="Test Teacup", book="Invented Book", page="2",
    f=dict(asking_price="$5"), full="Test Teacup A painted cup that never chips.")
VERDICT = ["codex_dnd35_spell: no combat effect: divination"]


def dumps(x):
    return json.dumps(x, sort_keys=True)


def compile_sheet(sheet):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sheet.json"
        path.write_text(json.dumps(sheet), encoding="utf8")
        return characters.compile_files([path])


def records():
    return [m.record(SPELL, VERDICT),
            m.record(TALENT, ["codex_wh40krp: no combat effect: social, knowledge or technical test"]),
            m.record(TRAIT, ["codex_gurps4: no fight-turn effect (social, sensory, background or "
                             "self-control trait)"]),
            m.record(PLAIN, ["codex_gurps3e: source: no combat rule in the text (utility or plot item)"])]


def sheets(held=()):
    out = []
    for name in PAIR:
        sheet = json.loads((CONTROLS / name).read_text(encoding="utf8"))
        for record in held:
            nc.carry(sheet, copy.deepcopy(record))
        out.append(sheet)
    return out


class Record(unittest.TestCase):
    def test_spell_record_holds_what_the_text_states(self):
        r = m.record(SPELL, VERDICT)
        nc.validate_record(r, r["name"])
        self.assertEqual(set(r), nc.RECORD_KEYS)
        self.assertEqual(r["category"], "divination")
        self.assertEqual(r["timing"], {"casting_time": "1 standard action", "range": "Personal",
                                       "duration": "10 min./level"})
        ops = {e["op"]: e for e in r["effects"]}
        self.assertEqual([e for e in r["effects"] if e["op"] == "check_mod"], [
            dict(op="check_mod", check="Search", skill="search", value=2),
            dict(op="check_mod", check="Spot", skill="spot", value=2)])
        self.assertEqual(ops["sense"], dict(op="sense", sense="darkvision", range_ft=60))
        self.assertEqual(ops["uses"], dict(op="uses", count=1, per="day"))
        self.assertEqual(ops["information"], dict(op="information", reveals=["direction", "distance", "doors"]))
        self.assertEqual(r["text"], dict(export="codex", family="spell", book="Invented Book",
                                         name="Test Lantern Sight", sha256=m.digest(SPELL["full"])))
        self.assertNotIn("nearest door", json.dumps(r))  # a pointer, never the text

    def test_other_systems(self):
        talent, trait, plain = records()[1:]
        self.assertEqual(talent["category"], "social")
        self.assertEqual([(e["check"], e["skill"], e["value"]) for e in talent["effects"]],
                         [("Fellowship", None, 10), ("Charm", None, 10)])
        self.assertEqual(trait["effects"], [dict(op="reaction_mod", value=2)])
        self.assertEqual((plain["category"], plain["effects"]), ("item", []))  # pure description

    def test_proficiency(self):
        row = dict(TALENT, name="Test Pistol Training (Las)", full="Test Pistol Training (Las)")
        r = m.record(row, ["codex_wh40krp: no engine effect: weapon proficiency (x)"])
        self.assertEqual(r["effects"], [dict(op="proficiency", grant="Test Pistol Training (Las)")])

    def test_combat_text_is_screened(self):
        for text in ("It deals 2d6 points of damage.", "You gain a +2 bonus on attack rolls.",
                     "The target is stunned for 1 round.", "Raises the dead as zombies.",
                     "Gain +10 to Ballistic Skill Tests.", "1d+2 cut", "You gain blindsense 30 ft.",
                     "Grants a +1 enhancement bonus."):
            self.assertTrue(m.COMBAT.search(m.split(text)[1]), text)
        for text in ("The Explorer can pilot vehicles.", "A block of wax.",
                     "-10 to Charm Skill Tests.", "You need less sleep."):
            self.assertIsNone(m.COMBAT.search(text), text)

    def test_header_cells_are_not_body(self):
        timing, body = m.split("Saving Throw: Will negates\n\nSpell Resistance: Yes\n\nYou know.")
        self.assertEqual(timing, {"saving_throw": "Will negates", "spell_resistance": "Yes"})
        self.assertIsNone(m.COMBAT.search(body))

    def test_row_without_text_has_no_record(self):
        with self.assertRaisesRegex(ValueError, "needs the row's text"):
            m.record(dict(PLAIN, full=""), VERDICT)


# Invented rows the keyword screen holds ("damag", "attack"), and the re-read
# table two readers would have written for them.
MENDER = dict(PLAIN, name="Test Mending Thimble",
              full="Test Mending Thimble It repairs damage to cloth and leather goods.")
STINGER = dict(PLAIN, name="Test Wasp Thimble",
               full="Test Wasp Thimble The wearer's unarmed attack also stings for 1 point.")
REVISED = dict(PLAIN, name="Test Revised Thimble",
               full="Test Revised Thimble It repairs damage to cloth. New sentence.")
UNREAD = dict(PLAIN, name="Test Unread Thimble", full="Test Unread Thimble It repairs damage.")
ITEM_VERDICT = "source: no combat rule in the text (utility or plot item)"


def reread_table():
    def entry(row, verdict, why, primitive="", full=None):
        return (row["fam"], m.fold(row["book"]), m.fold(row["name"])), dict(
            sha256=[m.digest(full or row["full"])], verdict=verdict, why=why, primitive=primitive)

    return dict([
        entry(MENDER, "no_fight_effect", "Repairs cloth and leather goods only."),
        entry(STINGER, "fight_effect", "Unarmed attacks deal 1 extra point.", "unarmed damage bonus"),
        entry(REVISED, "no_fight_effect", "Repairs cloth only.",
              full="Test Revised Thimble It repairs damage to cloth.")])


class Reread(unittest.TestCase):
    """The readers' verdict replaces the keyword screen while the text is theirs."""

    def setUp(self):
        rows = (MENDER, STINGER, REVISED, UNREAD)
        index = {(r["fam"], m.fold(r["book"]), m.fold(r["name"])): [r] for r in rows}
        fight = types.SimpleNamespace(
            NAME="codex_test", codex_converted=lambda *a: False, codex_gap=lambda *a: ITEM_VERDICT)
        caches = (m.verdict, m._records, table_resolved.verdict, table_resolved._records)
        for patch in (mock.patch.object(m, "reviewed_table", reread_table),
                      mock.patch.object(m, "index", lambda: index),
                      mock.patch.object(importers, "converters", lambda: [fight, m, table_resolved])):
            patch.start()
            self.addCleanup(patch.stop)
        for cache in caches:
            cache.cache_clear()
            self.addCleanup(cache.cache_clear)

    def where(self, row):
        return "gurps 3e", row["fam"], row["book"], row["name"]

    def test_screen_reads_the_reviewed_table(self):
        def screen(row, **changed):
            return m.screen(row["fam"], row["book"], row["name"], [dict(row, **changed)])

        self.assertEqual(screen(PLAIN), (None, None))  # no combat word: no lookup
        self.assertEqual(screen(MENDER), ("re-read: Repairs cloth and leather goods only.", None))
        self.assertEqual(screen(STINGER), (None, "noncombat: re-read: fight effect: Unarmed attacks "
                                                 "deal 1 extra point. (needs primitive: unarmed damage bonus)"))
        keyword = (None, "noncombat: text states a combat effect (damag): re-check as a combat rule")
        self.assertEqual(screen(REVISED), keyword)  # the text changed since the re-read
        self.assertEqual(screen(MENDER, full=MENDER["full"] + " Now it also bites."), keyword)
        self.assertEqual(screen(UNREAD), keyword)  # never re-read
        # Every export copy must be the text the readers read.
        self.assertEqual(m.screen(MENDER["fam"], MENDER["book"], MENDER["name"], [MENDER, UNREAD]),
                         keyword)

    def test_reviewed_no_fight_row_is_a_noncombat_record(self):
        where = self.where(MENDER)
        self.assertEqual(m.verdict(*where), (
            ["codex_test: " + ITEM_VERDICT, "re-read: Repairs cloth and leather goods only."],
            "codex_test", None))
        self.assertTrue(m.codex_converted(*where))
        self.assertIsNone(m.codex_gap(*where))
        record, = m.records(*where)
        nc.validate_record(record, "x")
        self.assertEqual(record["category"], "item")  # the converter's call, not the readers' line
        self.assertEqual(record["verdict"][-1], "re-read: Repairs cloth and leather goods only.")
        self.assertEqual(record["text"]["sha256"], m.digest(MENDER["full"]))
        self.assertFalse(table_resolved.codex_converted(*where))
        self.assertEqual(importers.status(*where), ("codex_test_noncombat", None))

    def test_reviewed_fight_effect_row_names_the_mechanic(self):
        where = self.where(STINGER)
        gap = ("noncombat: re-read: fight effect: Unarmed attacks deal 1 extra point. "
               "(needs primitive: unarmed damage bonus)")
        self.assertEqual(m.verdict(*where), (None, None, gap))
        self.assertFalse(m.codex_converted(*where))
        self.assertEqual(m.codex_gap(*where), gap)
        self.assertEqual(importers.status(*where), ("codex_test_table", None))
        record, = table_resolved.records(*where)
        nc.validate_record(record, "x")
        self.assertEqual(record["verdict"], ["codex_test: " + ITEM_VERDICT, "noncombat: " + gap])

    def test_fight_lists_what_the_gm_applies(self):
        sys.path.insert(0, str(ROOT))
        import fight

        _, note = fight.table_entries("test-wasp-thimble")["test-wasp-thimble"]
        self.assertTrue(note.endswith(
            "Engine cannot apply it: fight effect: Unarmed attacks deal 1 extra point. "
            "(needs primitive: unarmed damage bonus)"), note)
        _, note = fight.table_entries("test-unread-thimble")["test-unread-thimble"]
        self.assertIn("text states a combat effect (damag)", note)

    def test_changed_text_falls_back_to_the_keyword_screen(self):
        for row in (REVISED, UNREAD):
            where = self.where(row)
            gap = "noncombat: text states a combat effect (damag): re-check as a combat rule"
            self.assertEqual(m.verdict(*where), (None, None, gap))
            self.assertEqual(m.codex_gap(*where), gap)
            self.assertEqual(importers.status(*where), ("codex_test_table", None))
            record, = table_resolved.records(*where)
            self.assertEqual(record["verdict"][-1], "noncombat: " + gap)


class ReviewedTable(unittest.TestCase):
    """The committed table: digests and the readers' own lines, no book text."""

    def test_entries_are_well_formed(self):
        table = json.loads(m.REVIEWED.read_text(encoding="utf8"))
        self.assertEqual(len(m.reviewed_table()), len(table))  # no two keys fold together
        self.assertEqual(list(table), sorted(table))
        for key, entry in table.items():
            with self.subTest(key=key):
                self.assertEqual(len(key.split("|", 2)), 3)
                self.assertEqual(set(entry), {"sha256", "verdict", "why", "primitive"})
                self.assertIn(entry["verdict"], m.REVIEWED_VERDICTS)
                self.assertTrue(entry["sha256"])
                self.assertEqual(entry["sha256"], sorted(entry["sha256"]))
                for value in entry["sha256"]:
                    self.assertRegex(value, r"^[0-9a-f]{64}$")
                # Gap strings are split on "; " and a verdict line holds 400 characters.
                self.assertNotIn(";", entry["why"] + entry["primitive"])
                self.assertTrue(entry["why"].strip())
                self.assertLessEqual(len(m.REVIEWED_GAP.format(entry["why"], entry["primitive"])),
                                     m.GAP_LIMIT)
                self.assertEqual(bool(entry["primitive"]), entry["verdict"] == "fight_effect")


class BuildReviewed(unittest.TestCase):
    """--reviewed writes digests and the readers' lines, and refuses a line
    the table-resolved record could not hold whole."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        twin = dict(STINGER, full=STINGER["full"] + " Second printing.")
        index = {(r["fam"], m.fold(r["book"]), m.fold(r["name"])): rows
                 for r, rows in ((MENDER, [MENDER]), (STINGER, [twin, STINGER]))}
        for patch in (mock.patch.object(m, "REVIEWED", self.folder / "table.json"),
                      mock.patch.object(m, "index", lambda: index)):
            patch.start()
            self.addCleanup(patch.stop)
        m.reviewed_table.cache_clear()
        self.addCleanup(m.reviewed_table.cache_clear)

    def verified(self, *items):
        path = self.folder / "verified.json"
        path.write_text(json.dumps([dict(family=row["fam"], book=row["book"], name=row["name"], **said)
                                    for row, said in items]), encoding="utf8")
        return [path]

    def test_table_holds_digests_and_the_readers_lines(self):
        paths = self.verified(
            (MENDER, dict(verdict="no_fight_effect", why="Repairs cloth; nothing else.", primitive="")),
            (STINGER, dict(verdict="fight_effect", why="Unarmed attacks deal 1 extra point.",
                           primitive="unarmed damage bonus")))
        self.assertEqual(m.build_reviewed(paths), {"no_fight_effect": 1, "fight_effect": 1})
        first = m.REVIEWED.read_bytes()
        table = json.loads(first)
        self.assertEqual(list(table), sorted(table))
        mender = table["|".join((MENDER["fam"], MENDER["book"], MENDER["name"]))]
        self.assertEqual(mender, dict(sha256=[m.digest(MENDER["full"])], verdict="no_fight_effect",
                                      why="Repairs cloth, nothing else.", primitive=""))
        stinger = table["|".join((STINGER["fam"], STINGER["book"], STINGER["name"]))]
        self.assertEqual(stinger["sha256"], sorted(
            m.digest(full) for full in (STINGER["full"], STINGER["full"] + " Second printing.")))
        self.assertNotIn(MENDER["full"], first.decode("utf8"))
        # The table is what screen() reads, and writing it again changes nothing.
        self.assertEqual(m.screen(MENDER["fam"], MENDER["book"], MENDER["name"], [MENDER]),
                         ("re-read: Repairs cloth, nothing else.", None))
        m.build_reviewed(paths)
        self.assertEqual(m.REVIEWED.read_bytes(), first)
        # A later verdict for the same row replaces the earlier one.
        m.build_reviewed(self.verified((MENDER, dict(
            verdict="fight_effect", why="Also mends a golem.", primitive="construct repair"))))
        self.assertEqual(len(json.loads(m.REVIEWED.read_bytes())), 2)
        self.assertEqual(m.screen(MENDER["fam"], MENDER["book"], MENDER["name"], [MENDER]), (
            None, "noncombat: re-read: fight effect: Also mends a golem. (needs primitive: construct repair)"))

    def test_lines_the_record_cannot_hold_are_refused(self):
        for said in (dict(verdict="fight_effect", why="Stings.", primitive=""),
                     dict(verdict="no_fight_effect", why="Mends.", primitive="mending"),
                     dict(verdict="no_fight_effect", why="", primitive=""),
                     dict(verdict="maybe", why="Mends.", primitive=""),
                     dict(verdict="fight_effect", why="x" * 290, primitive="y" * 80)):
            with self.subTest(said=said), self.assertRaises(SystemExit):
                m.build_reviewed(self.verified((MENDER, said)))
        with self.assertRaises(SystemExit):  # a row the export does not hold
            m.build_reviewed(self.verified((UNREAD, dict(verdict="no_fight_effect", why="x", primitive=""))))
        self.assertFalse(m.REVIEWED.exists())


def malformed():
    good = m.record(SPELL, VERDICT)
    bad = [dict(good, rules={}), {k: v for k, v in good.items() if k != "text"},
           dict(good, category="combat"), dict(good, verdict=[]), dict(good, name=" "),
           dict(good, fields={"x": [1]}), dict(good, timing={"speed": "30 ft."}),
           dict(good, timing={"range": "x" * 161}),
           dict(good, text=dict(good["text"], sha256="0" * 63)),
           dict(good, text=dict(good["text"], name="Other")),
           dict(good, effects=[dict(op="mod", target="self")]),
           dict(good, effects=[dict(op="check_mod", check="Spot", skill=None, value=0)]),
           dict(good, effects=[dict(op="check_mod", check="Spot", value=2)]),
           dict(good, effects=[dict(op="check_mod", check="Spot", skill=None, value=True)]),
           dict(good, effects=[dict(op="sense", sense="blindsight", range_ft=30)]),
           dict(good, effects=[dict(op="movement", mode="fly", speed_ft=0)]),
           dict(good, effects=[dict(op="uses", count=1, per="fortnight")]),
           dict(good, effects=[dict(op="information", reveals=["lies", "alignment"])]),
           dict(good, effects=[dict(op="information", reveals=[])]),
           dict(good, effects=[dict(op="proficiency", grant="")])]
    return good, bad


class Validation(unittest.TestCase):
    def test_sheet_carries_records_and_compiles_no_rule(self):
        report = compile_sheet(sheets(records())[0])
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["card"]["noncombat"]["Test Lantern Sight"], m.record(SPELL, VERDICT))
        self.assertEqual(set(report["card"]["abilities"]),
                         set(compile_sheet(sheets()[0])["card"]["abilities"]))

    def test_malformed_records_refused(self):
        good, bad = malformed()
        for record in bad:
            with self.subTest(record=dumps(record)[:120]), self.assertRaises(ValueError):
                nc.validate_noncombat({"x": record})
        nc.validate_noncombat({"x": good})
        report = compile_sheet(dict(sheets()[0], noncombat={"x": bad[0]}))
        self.assertFalse(report["ready"])
        self.assertTrue(any(e.startswith("noncombat:") for e in report["errors"]))

    def test_out_of_fight_check_uses_the_stated_modifiers(self):
        card = compile_sheet(sheets(records())[0])["card"]
        self.assertEqual(nc.modifier(card, "Spot"), (2, ["Test Lantern Sight"]))
        self.assertEqual(nc.modifier(card, "spot"), (2, ["Test Lantern Sight"]))
        self.assertEqual(nc.modifier(card, "reaction"), (2, ["Test Manner"]))
        self.assertEqual(nc.modifier(card, "Fellowship"), (10, ["Test Courtier"]))
        self.assertEqual(nc.modifier(card, "Climb"), (0, []))
        with skill_check.seeded(7):
            result = nc.check(card, "Spot", 15, base=3)
        self.assertEqual(result["modifier"], 5)
        self.assertEqual(result["noncombat_sources"], ["Test Lantern Sight"])
        with skill_check.seeded(7):
            gurps = nc.check(card, "reaction", 10, system="GURPS")
        self.assertEqual(gurps["effective_skill"], 12)
        # A modifier counts only in its own system's roll.
        self.assertEqual(nc.modifier(card, "Fellowship", "3.5e"), (0, []))
        self.assertEqual(nc.modifier(card, "reaction", "3.5e"), (0, []))
        with skill_check.seeded(7):
            d100 = nc.check(card, "Fellowship", 35, system="d100")
        self.assertEqual((d100["modifier"], d100["noncombat_sources"]), (10, ["Test Courtier"]))
        self.assertEqual(d100["success"], d100["roll_d100"] <= 45)
        with self.assertRaises(ValueError):
            nc.check(card, "Spot", 10, system="d6")
        self.assertEqual(nc.senses(card), {"darkvision": 60})
        self.assertEqual(nc.movement(card), {})

    def test_rust_vocabulary_matches(self):
        source = (ROOT / "native" / "src" / "turn.rs").read_text(encoding="utf8")
        for const, values in (("NONCOMBAT_RECORD_KEYS", nc.RECORD_KEYS),
                              ("NONCOMBAT_CATEGORIES", nc.CATEGORIES),
                              ("NONCOMBAT_TIMING", nc.TIMING), ("NONCOMBAT_SENSES", nc.SENSES),
                              ("NONCOMBAT_MODES", nc.MODES), ("NONCOMBAT_PERIODS", nc.PERIODS),
                              ("NONCOMBAT_REVEALS", nc.REVEALS)):
            body = re.search(r"const " + const + r": &\[&str\] = &\[(.*?)\];", source, re.S)[1]
            self.assertEqual(sorted(re.findall(r'"([^"]*)"', body)), sorted(values), const)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Parity(unittest.TestCase):
    """Both engines run the pair identically with and without records."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_records_change_no_event(self):
        import kernel_bridge as bridge

        bare = [compile_sheet(s) for s in sheets()]
        held = [compile_sheet(s) for s in sheets(records())]
        for report in held:
            self.assertTrue(report["ready"], report["errors"])
        runs = {}
        for label, reports in (("bare", bare), ("held", held)):
            for python in (True, False):
                if python:
                    result = characters.run_pair(reports, 0, 3, 40, python=True)
                else:
                    with bridge.native(self.exe), bridge.counting() as seen:
                        result = characters.run_pair(reports, 0, 3, 40)
                    self.assertGreater(sum(seen.values()), 0)  # the kernel turn ran
                runs[label, python] = {k: v for k, v in result.items() if k != "fingerprints"}
        self.assertEqual(dumps(runs["held", False]), dumps(runs["held", True]))
        self.assertEqual(dumps(runs["held", True]), dumps(runs["bare", True]))

    def test_kernel_echoes_the_card_and_refuses_what_python_refuses(self):
        import kernel_bridge as bridge

        held = [compile_sheet(s) for s in sheets(records())]
        state = characters.start_pair(held, 0, True)
        with bridge.native(self.exe):
            after, _ = bridge.turn(copy.deepcopy(state))
        for before, echoed in zip(state["sheets"], after["sheets"]):
            self.assertEqual(dumps(echoed["card"]["noncombat"]), dumps(before["card"]["noncombat"]))
        good, bad = malformed()
        for record in bad + [good]:
            tampered = copy.deepcopy(state)
            tampered["sheets"][0]["card"]["noncombat"] = {"x": record}
            try:
                nc.validate_noncombat({"x": record})
                python_ok = True
            except ValueError:
                python_ok = False
            with self.subTest(record=dumps(record)[:120]), bridge.native(self.exe):
                if python_ok:
                    bridge.turn(tampered)
                else:
                    with self.assertRaisesRegex(Exception, "card noncombat"):
                        bridge.turn(tampered)


@unittest.skipUnless(m.available(), SKIP)
class Export(unittest.TestCase):
    """The converted rows of the private export."""

    @classmethod
    def setUpClass(cls):
        cls.converted, cls.screened, cls.fight = {}, 0, {}
        for (family, _, _), rows in m.index().items():
            row = rows[0]
            edition = rule_sources.edition(row["sys"])
            if m.codex_converted(edition, family, row.get("book"), row["name"]):
                cls.converted.setdefault(family, []).append((edition, row))
            elif m.codex_gap(edition, family, row.get("book"), row["name"]):
                cls.screened += 1
                if m.reviewed(family, row.get("book"), row["name"], rows):
                    cls.fight[family, row.get("book"), row["name"]] = edition

    def test_counts(self):
        self.assertGreaterEqual(sum(len(v) for v in self.converted.values()), 1000)
        for family in ("spell", "magic_item", "gurps3e_item", "gurps_trait", "wh40krp_talent",
                       "wh40krp_gear", "gurps_spell"):
            self.assertGreaterEqual(len(self.converted.get(family, ())), 20, family)
        self.assertGreater(self.screened, 0)

    def test_every_record_validates_and_points_at_its_text(self):
        for family, rows in self.converted.items():
            for edition, row in rows:
                with self.subTest(family=family, name=row["name"]):
                    for record in m.records(edition, family, row.get("book"), row["name"]):
                        nc.validate_record(record, row["name"])
                        same = [r for r in m.index()[family, m.fold(row.get("book")), m.fold(row["name"])]
                                if m.digest(r["full"]) == record["text"]["sha256"]]
                        self.assertTrue(same)
                        # Only a re-read row passes with a combat word in its text.
                        if not any(v.startswith(m.REREAD) for v in record["verdict"]):
                            self.assertEqual(m.screened(same[0]["full"]), set())
                    status, gap = importers.status(edition, family, row.get("book"), row["name"])
                    self.assertTrue(status.endswith("_noncombat"), status)
                    self.assertIsNone(gap)

    def test_re_read_rows(self):
        """Rows two readers re-read: a no-fight row is a non-combat record, a
        fight-effect row a table-resolved record naming the mechanic."""
        passed = [(edition, row) for rows in self.converted.values() for edition, row in rows
                  if m.reviewed(row["fam"], row.get("book"), row["name"],
                                m.index()[row["fam"], m.fold(row.get("book")), m.fold(row["name"])])]
        self.assertGreaterEqual(len(passed), 300)
        for edition, row in passed:
            entry = m.reviewed_table()[row["fam"], m.fold(row.get("book")), m.fold(row["name"])]
            self.assertEqual(entry["verdict"], "no_fight_effect", row["name"])
            for record in m.records(edition, row["fam"], row.get("book"), row["name"]):
                self.assertIn(m.REREAD + entry["why"], record["verdict"])
        self.assertGreaterEqual(len(self.fight), 300)
        for (family, book, name), edition in self.fight.items():
            entry = m.reviewed_table()[family, m.fold(book), m.fold(name)]
            self.assertEqual(entry["verdict"], "fight_effect", name)
            status, gap = importers.status(edition, family, book, name)
            self.assertTrue(status.endswith("_table"), (name, status))
            reasons = table_resolved.verdict(edition, family, book, name)[0]
            self.assertIn("noncombat: " + m.REVIEWED_GAP.format(entry["why"], entry["primitive"]),
                          reasons)
        # Every re-read row whose text is still the text the readers read is
        # one or the other: none is lost between the two records.
        current = [key for key, entry in m.reviewed_table().items()
                   if key in m.index() and m.reviewed(*key, m.index()[key])]
        self.assertEqual(len(passed) + len(self.fight), len(current))

    def test_converted_rows_of_each_family_fight_on_both_engines(self):
        if not NATIVE:
            self.skipTest("Rust unavailable")
        import kernel_bridge as bridge

        exe = kernel()
        held = []
        for family, rows in sorted(self.converted.items()):
            edition, row = rows[0]
            for i, record in enumerate(m.records(edition, family, row.get("book"), row["name"])):
                held.append(record)
        reports = []
        for sheet in sheets():
            for i, record in enumerate(held):
                nc.carry(sheet, copy.deepcopy(record), label=f"{i} {record['name']}")
            reports.append(compile_sheet(sheet))
        for report in reports:
            self.assertTrue(report["ready"], report["errors"])
        python = characters.run_pair(reports, 1, 1, 40, python=True)
        with bridge.native(exe):
            native = characters.run_pair(reports, 1, 1, 40)
        self.assertEqual(dumps(python), dumps(native))


if __name__ == "__main__":
    unittest.main()
