"""Other-system Codex rows translated to 3.5e (and GURPS 4e) by the owner's
translator skills: scripts/importers/translated.py runs the 3.5e result.

Every table entry must be complete (tier, digest, both systems) and valid on
the engine's existing 3.5 rules; every translated creature fights the same
fight on the Python reference and the Rust kernel."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight  # noqa: E402
import noncombat  # noqa: E402
import skill_check  # noqa: E402
from importers import translated as t  # noqa: E402
from importers import status as coverage_status  # noqa: E402
from native_gate import kernel  # noqa: E402


class Table(unittest.TestCase):
    def test_every_entry_is_complete_and_valid(self):
        self.assertTrue(t.table())
        for key, (written, entry) in t.table().items():
            with self.subTest(entry=written):
                t.check(entry)
                self.assertTrue(entry["gurps"], "both systems are mandatory")
                self.assertNotIn('"full":', json.dumps(entry))

    def test_incomplete_entries_are_refused(self):
        _, good = next(iter(t.table().values()))
        for bad in (dict(good, tier=9), dict(good, gurps={}), dict(good, kind="spell"),
                    dict(good, sha256=["abc"]), dict(good, sha256=["0" * 64]),
                    dict(good, text="book text")):
            with self.assertRaises(ValueError):
                t.check(bad)

    def test_conflicting_lane_keys_are_refused(self):
        written, entry = next(iter(t.table().values()))
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "first.json").write_text(json.dumps({written: entry}), encoding="utf8")
            (data / "second.json").write_text(json.dumps({written.lower(): entry}), encoding="utf8")
            with patch.object(t, "DATA", data), self.assertRaisesRegex(ValueError, "duplicate translated row"):
                t.table.__wrapped__()

    def test_private_source_pins_all_runtime_lookups(self):
        with patch.object(t, "_export_digests", return_value={}):
            self.assertFalse(t.creature_names.__wrapped__())
            self.assertFalse(t.convert_rules())
            self.assertTrue(t.summary())
            self.assertTrue(all(status == "source-mismatch" for _, status in t.summary()))

    def test_summary_keeps_partial_translations_open(self):
        counts = t.summary()
        self.assertGreaterEqual(counts["wfrp_creature", "open-mechanics"], 1)
        self.assertGreaterEqual(counts["wh40krp_weapon", "open-mechanics"], 1)
        self.assertEqual(counts["wfrp_mutation", "bound"], 10)
        self.assertGreaterEqual(counts["wfrp_mutation", "open-mechanics"], 2)

    def test_corpus_coverage_reports_runnable_rows_with_their_open_mechanics(self):
        book = next(written.split("|", 2)[1] for written, _ in t.table().values()
                    if written.endswith("|Rebreather") and "Only War" in written)
        status, gap = coverage_status("wh40k roleplay", "wh40krp_gear", book, "Rebreather")
        self.assertEqual(status, "translated_partial")
        self.assertIn("Automatic air-use countdown", gap)
        status, gap = coverage_status(
            "wh40k roleplay", "wh40krp_gear", book, "Filtration Plugs",
        )
        self.assertEqual(status, "translated_noncombat")
        self.assertIsNone(gap)
        status, gap = coverage_status("wfrp", "wfrp_mutation", "WFRP: Tome of Corruption", "Transparent Skin")
        self.assertEqual(status, "translated_partial")
        self.assertIn("First actual sight", gap)

    def test_same_name_rules_require_source_choice(self):
        rows = [
            dict(name="Shared Talent", status="converted", rule={"edition": n}, qualifier=f"Book {n}")
            for n in ("A", "B")
        ]
        with patch.object(fight, "ADDABLE", [("tr-", "Test", lambda: rows)]), patch.object(fight, "_ADDABLE", {}):
            choices = fight.addable("tr-")
            self.assertEqual(choices, {
                "tr-shared-talent-from-book-a": rows[0],
                "tr-shared-talent-from-book-b": rows[1],
            })
            with self.assertRaisesRegex(SystemExit, "multiple source entries"):
                fight.graft({}, "tr-shared-talent")


class Command(unittest.TestCase):
    @staticmethod
    def card(book):
        selector = f"tr-air-of-authority-from-{book}-wh40krp-talent"
        report, _ = fight.sheet("hobgoblin+" + selector, {})
        return report["card"]

    def test_command_uses_edition_scope_and_nonhostile_npc_boundary(self):
        listeners = [
            dict(id="guard", npc=True, hostile=False, distance_ft=10,
                 own_minion=True, present=True),
            dict(id="squad", npc=True, hostile=False, distance_ft=350, own_squad=True),
            dict(id="outsider", npc=True, hostile=False, distance_ft=350),
            dict(id="enemy", npc=True, hostile=True, distance_ft=10),
            dict(id="player", npc=False, hostile=False, distance_ft=10),
        ]
        with skill_check.using_dice(lambda _: 15):
            only_war = noncombat.command(self.card("only-war-core-rulebook"), "Diplomacy",
                                        15, listeners, ability=10, base_range_ft=20, squad_order=True)
            black_crusade = noncombat.command(self.card("black-crusade-core-rulebook"), "Intimidate",
                                             15, listeners, ability=10, base_range_ft=20)
        self.assertEqual((only_war["range_ft"], only_war["capacity"], only_war["reached"]),
                         (350, 300, ["guard", "squad"]))
        self.assertEqual((black_crusade["capacity"], black_crusade["reached"],
                          black_crusade["loyalty_bonus"]), (30, ["guard"], {"guard": 1}))

    def test_social_context_and_rogue_trader_audience_dice(self):
        tome = self.card("black-crusade-tome-of-excess")
        with skill_check.using_dice(lambda _: 14):
            normal = noncombat.command(tome, "Diplomacy", 15, [], ability=10, base_range_ft=20)
            social = noncombat.command(tome, "Diplomacy", 15, [], ability=10,
                                       base_range_ft=20, social_conflict=True)
            ordinary_skill = noncombat.check(tome, "Diplomacy", 15)
        self.assertFalse(normal["check"]["success"])
        self.assertFalse(ordinary_skill["success"])
        self.assertTrue(social["check"]["success"])
        self.assertEqual(social["social_bonus"], 1)

        rogue_trader = self.card("rogue-trader-core-rulebook")
        with skill_check.using_dice(lambda sides: 15 if sides == 20 else 4):
            d20 = noncombat.command(rogue_trader, "Diplomacy", 15, [], ability=10, base_range_ft=20)
            gurps = noncombat.command(rogue_trader, "Leadership", 13, [], ability=10,
                                      base_range_ft=20, system="GURPS")
        self.assertEqual((d20["capacity"], d20["audience_roll"]), (7, 4))
        self.assertEqual((gurps["capacity"], gurps["audience_roll"]), (9, 4))


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_johann_uses_both_source_attacks_on_the_kernel(self):
        trace, _, _, engine = fight.run(["johann-schmidt-tr"], ["hobgoblin"], 1)
        self.assertEqual(engine, "Rust kernel")

        # Old World Bestiary p. 79: Current A 2, Current W 13.
        actor = "Johann Schmidt, Typical Soldier"
        turn = next(attempt for attempt in trace["attempts"] if attempt["actor"] == actor)
        events = [step.get("event", {}) for step in turn["events"]]
        self.assertIn("Great weapon full attack", [event.get("ability") for event in events])
        strikes = [event for event in events if event.get("attacker") == actor]
        self.assertEqual([event["to_hit_mod"] for event in strikes], [4, 4])
        report, _, _ = t.fight_sheet("johann-schmidt-tr")
        self.assertEqual(report["card"]["hp"], 39)
        self.assertEqual(
            report["card"]["attributes"],
            dict(str=10, dex=11, con=11, int=10, wis=11, cha=10),
        )

    def test_wfrp_cosmetic_batch_keeps_traits_without_changing_the_fight(self):
        variants = ("bizarre-coloration", "brightly-patterned-skin",
                    "extra-fingers-or-toes", "feathered-hide", "fur", "head-crest",
                    "minor-cosmetic-change", "uncanny-resemblance")
        selector = "+".join("tr-" + name for name in variants)
        fighter = "hobgoblin+" + selector
        report, _ = fight.sheet(fighter, {})
        records = report["card"]["noncombat"]
        self.assertEqual(len(records), len(variants))
        self.assertTrue(all(not record["effects"] for record in records.values()))
        self.assertEqual(records["Extra Fingers or Toes"]["fields"]["digits_per_extremity"], "1d10")
        self.assertEqual(records["Minor Cosmetic Change"]["fields"]["occurrence"], "multiple")
        baseline, _, _, _ = fight.run(["hobgoblin"], ["troll"], 2)
        translated, _, _, engine = fight.run([fighter], ["troll"], 2)
        self.assertEqual(engine, "Rust kernel")
        for key in ("ids", "attempts", "tape"):
            self.assertEqual(translated[key], baseline[key])

    def test_translated_creatures_fight_identically(self):
        names = sorted(t.creature_names())
        self.assertTrue(names)
        names = names[::max(1, len(names) // 40)]  # a spread of at most ~40
        for name in names:
            with self.subTest(fighter=name):
                kernel_trace, _, _, engine = fight.run([name], ["hobgoblin"], 1)
                python_trace, _, _, _ = fight.run([name], ["hobgoblin"], 1, python=True)
                self.assertEqual(engine, "Rust kernel")
                self.assertEqual(json.dumps(kernel_trace, sort_keys=True),
                                 json.dumps(python_trace, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
