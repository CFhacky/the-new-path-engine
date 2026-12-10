"""Other-system Codex rows translated to 3.5e (and GURPS 4e) by the owner's
translator skills: scripts/importers/translated.py runs the 3.5e result.

Every table entry must be complete (tier, digest, both systems) and valid on
the engine's existing 3.5 rules; every translated creature fights the same
fight on the Python reference and the Rust kernel."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight  # noqa: E402
from importers import translated as t  # noqa: E402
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
                    dict(good, sha256=["abc"]), dict(good, text="book text")):
            with self.assertRaises(ValueError):
                t.check(bad)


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
