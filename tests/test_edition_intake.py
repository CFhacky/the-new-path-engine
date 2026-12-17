"""Real harvested rows of later editions through intake and readiness (Milestone 5).

The reference layer already indexes real stat blocks for D&D 5e (517
monsters), GURPS 4e (472 creatures) and AD&D 2e (96 monsters). Each row goes
through its committed layout under ``examples/characters/editions`` and the
ordinary compiler. No row is ready on its own: the index carries no attacks
and no fused d20 values, and a reviewed overlay is an owner decision. The
conversion report must account for every field of every row. With a labelled
test-only fused overlay, one row per edition reaches a first roster turn, so
the path itself is exercised. Those values are not a conversion.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import characters, conversion, kernel_bridge as bridge, roster as r  # noqa: E402
from scripts.harvest import dnd4e_creature_harvest  # noqa: E402
import test_native_translation as nt  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

EX = ROOT / "examples" / "characters"
HOB = characters.compile_files([EX / "controls" / "hobgoblin-warrior.json"])
ACTORS = [
    dict(id="X", team="a", position=[0, 0, 0]),
    dict(id="H", team="b", position=[5, 0, 0]),
]
COUNTS = {"5e": 517, "gurps4": 472, "adnd2": 96, "4e": 64}
TEST_ONLY_FUSED = dict(
    reviewed=True,
    scope="Test-only fused values. Not a conversion and not a ruling.",
    hp=30, max_hp=30, ac=14, touch=11, dr=0, sr=0, defense=10, initiative=1, bab=3,
    saves=dict(fort=3, ref=3, will=3),
    abilities=dict(Strike=dict(time="main", effects=[dict(op="profile", accuracy=5, dice="1d6", bonus=2)])),
)


class EditionIntake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {e: conversion.index_rows(e) for e in COUNTS}
        cls.compiled = {
            e: [conversion.compile_row(e, row) for row in rows] for e, rows in cls.rows.items()
        }

    def test_every_indexed_row_is_read(self):
        for edition, count in COUNTS.items():
            self.assertEqual(len(self.rows[edition]), count, edition)
            for row, compiled in zip(self.rows[edition], self.compiled[edition]):
                self.assertEqual(compiled["card"]["system"], edition, row["name"])
                self.assertEqual(compiled["card"]["name"], row["name"])

    def test_no_row_is_ready_without_a_reviewed_fused_overlay(self):
        for edition, compiled in self.compiled.items():
            for c in compiled:
                self.assertFalse(c["ready"], c["card"]["name"])
                self.assertIn("supply a reviewed fused overlay for this edition", c["errors"])
                self.assertIn("no executable main action", c["errors"])
                for key in ("hp", "ac", "bab", "initiative"):
                    self.assertIn("missing fused " + key, c["errors"])
                with self.assertRaisesRegex(ValueError, "unresolved sheet"):
                    conversion.first_turn([c, HOB], ACTORS, step=r.step)

    def test_report_accounts_for_every_field_of_every_row(self):
        for edition, compiled in self.compiled.items():
            read = {p[0] for p in compiled[0]["layout"]["fields"].values()}
            for row, c in zip(self.rows[edition], compiled):
                report = conversion.report(c)
                unread = {f["field"] for f in report["fields"] if f.get("stage") == "export"}
                self.assertEqual(unread, set(row) - read, row["name"])
                # A mapped field the harvest left empty is a listed review note.
                for dest, path in c["layout"]["fields"].items():
                    if row.get(path[0]) is None:
                        self.assertIn("source row has no value for " + dest, c["notes"])
                blocking = {u["item"] for u in report["unresolved"] if u["kind"] == "blocking"}
                self.assertEqual(blocking, set(c["errors"]))
                # Foreign totals stay source evidence, never fused values.
                for f in report["fields"]:
                    if f["field"] in ("hp", "ac", "dr", "dodge", "defense") and "stage" not in f:
                        self.assertEqual(f["disposition"], "unresolved", (row["name"], f))

    def test_gurps_attributes_give_candidate_ranges_only(self):
        for row, c in zip(self.rows["gurps4"], self.compiled["gurps4"]):
            if isinstance(row.get("DX"), str) and row["DX"].isdigit():
                self.assertIn("dex", c["inverse_ranges"], row["name"])
            self.assertNotIn("bab", c["card"])

    def test_a_reviewed_overlay_reaches_a_first_turn(self):
        for edition, rows in self.rows.items():
            c = conversion.compile_row(edition, rows[0], copy.deepcopy(TEST_ONLY_FUSED))
            self.assertTrue(c["ready"], (edition, c["errors"]))
            self.assertEqual(c["card"]["system"], edition)
            for seed in range(4):
                _, _, log = conversion.first_turn([c, HOB], ACTORS, seed, step=r.step)
                self.assertFalse(log["skipped"])
                used = {e["ability"] for e in log["events"] if "ability" in e}
                self.assertTrue(used & ({"Strike"} if log["actor"] == 0 else {"Longsword"}), used)

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_kernel_takes_the_same_first_turn(self):
        # Foreign record-only card keys reach the kernel since #143.
        exe = kernel()
        for edition, rows in self.rows.items():
            c = conversion.compile_row(edition, rows[0], copy.deepcopy(TEST_ONLY_FUSED))
            for seed in range(4):
                state, _, log = conversion.first_turn([c, HOB], ACTORS, seed, step=r.step)
                s = nt.taped(state, log)
                reference = r.step(copy.deepcopy(s), {})
                with bridge.native(exe, "replay"):
                    native = bridge.turn(copy.deepcopy(s), {})
                self.assertEqual(nt.dumps(native), nt.dumps(reference), (edition, seed))

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_kernel_takes_record_only_card_keys(self):
        # conversion.RECORD_ONLY keeps these on the card (a PF2 export put its
        # ability modifiers in edition_data); no turn reads them.
        extra = {"edition_data": {"ability_modifiers": {"str": 3, "dex": 1}},
                 "progression": "medium", "source_dc": 15}
        self.assertLessEqual(set(extra), conversion.RECORD_ONLY)
        exe = kernel()
        for edition, rows in self.rows.items():
            c = conversion.compile_row(edition, rows[0], copy.deepcopy(TEST_ONLY_FUSED))
            c["card"].update(copy.deepcopy(extra))
            for seed in range(2):
                state, _, log = conversion.first_turn([c, HOB], ACTORS, seed, step=r.step)
                s = nt.taped(state, log)
                reference = r.step(copy.deepcopy(s), {})
                with bridge.native(exe, "replay"):
                    native = bridge.turn(copy.deepcopy(s), {})
                self.assertEqual(nt.dumps(native), nt.dumps(reference), (edition, seed))


class FourthEditionKobold(unittest.TestCase):
    """One 4e creature from the harvested index to a first kernel turn (line 98)."""

    @classmethod
    def setUpClass(cls):
        rows = conversion.index_rows("4e")
        cls.row = next(x for x in rows if x["name"] == "Kobold Dragonshield")
        overlay = json.loads((EX / "editions" / "dnd4e-kobold-dragonshield.overlay.json").read_text(encoding="utf8"))
        cls.compiled = conversion.compile_row("4e", cls.row, overlay)
        cls.report = conversion.report(cls.compiled)
        cls.turns = {seed: nt.until_first_turn(cls.compiled, seed) for seed in nt.SEEDS}

    def test_compiles_ready_with_half_level_separated(self):
        self.assertTrue(self.compiled["ready"], self.compiled["errors"])
        card = self.compiled["card"]
        self.assertEqual([card[k] for k in ("hp", "ac", "touch", "bab", "initiative")], [14, 17, 11, 1, 1])
        self.assertEqual(card["saves"], dict(fort=3, ref=2, will=2))
        self.assertEqual(card["abilities"]["Short Sword"]["effects"][0]["accuracy"], 3)
        self.assertIn(self.row["span_sha256"], card["source"])

    def test_report_lists_unread_and_omitted_fields(self):
        unread = {f["field"] for f in self.report["fields"] if f.get("stage") == "export"}
        self.assertLessEqual({"melee_power", "melee_dice", "bloodied", "role", "xp"}, unread)
        self.assertIn("Mob Attack", json.dumps(self.report["unresolved"]))

    def test_first_turn_is_a_declared_action(self):
        reached = 0
        for seed, turns in self.turns.items():
            *_, (_, after, log) = turns
            if log["actor"] != 0:
                self.assertEqual(after["winner"], "b", seed)
                continue
            reached += 1
            self.assertFalse(log["skipped"], seed)
            used = {e["ability"] for e in log["events"] if "ability" in e}
            self.assertIn("Short Sword", used, seed)
        self.assertGreaterEqual(reached, len(nt.SEEDS) - 2)

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_kernel_takes_the_same_first_turn(self):
        exe = kernel()
        for seed, turns in self.turns.items():
            for state, _, log in turns:
                s = nt.taped(state, log)
                reference = r.step(copy.deepcopy(s), {})
                with bridge.native(exe, "replay"):
                    native = bridge.turn(copy.deepcopy(s), {})
                self.assertEqual(nt.dumps(native), nt.dumps(reference), seed)

    @unittest.skipUnless(dnd4e_creature_harvest.CORPUS.exists(), "private 4e text not on this machine")
    def test_index_matches_a_fresh_harvest_of_the_private_text(self):
        committed = json.loads((ROOT / "reference" / "dnd4e_creature_index.json").read_text(encoding="utf8"))
        self.assertEqual(committed["sources"], dnd4e_creature_harvest.harvest())


if __name__ == "__main__":
    unittest.main()
