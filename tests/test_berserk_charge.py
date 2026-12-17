"""Berserk Charge preserves the five FFG editions' conditional attack bonus."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fight
from scripts.importers import translated as t
from native_gate import NATIVE, kernel


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class BerserkCharge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
        qualified = "tr-berserk-charge-from-rogue-trader-core-rulebook-wh40krp-talent"
        selector = qualified if qualified in fight.addable("tr-") else "tr-berserk-charge"
        cls.fighter = "hobgoblin+" + selector

    def test_berserk_charge_matches_five_source_rows_and_resolves_in_combat(self):
        # All five book variants add ten WS points relative to their own charge.
        catalogue = [entry for key, (_, entry) in t.table().items()
                     if key.startswith("wh40krp_talent|") and key.endswith("|berserk charge")]
        self.assertEqual(len(catalogue), 5)
        self.assertEqual(len({entry["sha256"][0] for entry in catalogue}), 5)
        for entry in catalogue:
            self.assertEqual(entry["tier"], 5)
            self.assertEqual(entry["gurps"]["points"], 2)
            [effect] = entry["rules"]["Berserk Charge"]["effects"]
            self.assertEqual((effect["stat"], effect["value"]), ("charge_accuracy", 1))

        fighter = self.fighter
        far_trace, _, _, engine = fight.run([fighter], ["dire-rat"], 0, gap=65)
        self.assertEqual(engine, "Rust kernel")
        reference, _, _, _ = fight.run([fighter], ["dire-rat"], 0, python=True, gap=65)
        self.assertEqual(far_trace, reference)
        turns = [{**attempt, "events": [step["event"] for step in attempt["events"] if "event" in step]}
                 for attempt in far_trace["attempts"] if attempt["kind"] == "turn"]

        charger = "Hobgoblin Warrior with Berserk Charge"
        first = next(turn for turn in turns if turn["actor"] == charger)
        self.assertEqual([event["attack_bonus"] for event in first["events"] if "charge" in event], [3])
        self.assertEqual([event["to_hit_mod"] for event in first["events"]
                          if event.get("attacker") == charger], [5])
        self.assertTrue(any(event.get("feet", 0) >= 30 for event in first["events"]))
        self.assertEqual([event["target_ac"] for turn in turns for event in turn["events"]
                          if event.get("attacker") == "Dire Rat"][:2], [13, 15])

        near_trace, _, _, engine = fight.run([fighter], ["dire-rat"], 0)
        self.assertEqual(engine, "Rust kernel")
        strikes = [step["event"] for turn in near_trace["attempts"]
                   for step in turn.get("events", []) if step.get("event", {}).get("attacker") == charger]
        self.assertTrue(strikes)
        self.assertTrue(all(strike["to_hit_mod"] == 2 for strike in strikes))

    def test_charge_rejects_short_move_without_mutating_state(self):
        state, _ = fight.build([self.fighter], ["dire-rat"], 0, gap=14)
        state["order"] = [0, 1]
        plan = dict(target="Dire Rat", move=[9, 0, 0], main="Longsword", charge=True)
        before = copy.deepcopy(state)
        for step in (fight.r.step, fight.kernel_bridge.default_step):
            with self.subTest(step=step.__module__):
                with self.assertRaisesRegex(ValueError, "charge must move at least 10 feet"):
                    step(state, plan)
                self.assertEqual(state, before)
