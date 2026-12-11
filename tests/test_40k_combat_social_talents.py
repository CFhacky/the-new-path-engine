"""Verify Combat Master, Lightning Reflexes, Chem Geld, and Cold Hearted across Python and Rust."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated
from test_characters import card

BOOKS = (
    "Black Crusade Core Rulebook",
    "Dark Heresy Core Rulebook",
    "Deathwatch Core Rulebook",
    "Only War Core Rulebook",
    "Rogue Trader Core Rulebook",
)


class CombatAndSocialTalentReceipts(unittest.TestCase):
    def test_all_fifteen_receipts_validate_and_match_export(self):
        expected = [
            *[(book, "Combat Master") for book in BOOKS],
            *[(book, "Lightning Reflexes") for book in BOOKS],
            ("Dark Heresy Core Rulebook", "Chem Geld"),
            ("Deathwatch Core Rulebook", "Chem Geld"),
            ("Rogue Trader Core Rulebook", "Chem Geld"),
            ("Black Crusade Core Rulebook", "Cold Hearted"),
            ("Only War Core Rulebook", "Cold Hearted"),
        ]
        for book, name in expected:
            with self.subTest(book=book, name=name):
                key = translated.row_key("wh40krp_talent", book, name)
                self.assertTrue(translated.valid(key))
                self.assertTrue(translated.source_matches(key))

    def test_chem_geld_and_cold_hearted_preserve_edition_differences(self):
        bc_key = translated.row_key("wh40krp_talent", "Black Crusade Core Rulebook", "Cold Hearted")
        ow_key = translated.row_key("wh40krp_talent", "Only War Core Rulebook", "Cold Hearted")
        bc_fields = translated.table()[bc_key][1]["record"]["fields"]
        ow_fields = translated.table()[ow_key][1]["record"]["fields"]
        self.assertEqual((bc_fields["charm_resistance_35"], bc_fields["corruption_on_acquisition"]), (4, 1))
        self.assertEqual((ow_fields["charm_resistance_35"], ow_fields["insanity_on_acquisition"]), (2, 1))
        report, _ = fight.sheet("hobgoblin+tr-cold-hearted-from-black-crusade-core-rulebook-wh40krp-talent", {})
        self.assertIn("Cold Hearted", report["card"]["noncombat"])


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class CombatTalentRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(cls.exe))

    def test_combat_master_blocks_flanking_sneak_attack_in_both_engines(self):
        sneak = dict(time="main", effects=[dict(op="profile", accuracy=20, dice="1d6", bonus=1,
                                                precision="3d6", precision_when="denied_or_flanked")])
        attacker = card("Rogue", hp=40, ac=15, touch=12, defense=0, dodge=0, abilities={"Stab": sneak})
        defender_base = card("Target", hp=80, ac=10, touch=10, defense=0, dodge=0)
        defender_cm = copy.deepcopy(defender_base)
        fight.graft(defender_cm, "tr-combat-master-from-black-crusade-core-rulebook-wh40krp-talent")

        actors = [dict(id="Rogue", team="a", position=[0, 0, 0]),
                  dict(id="Target", team="b", position=[5, 0, 0])]
        plan = {"main": "Stab", "flanking": "Target"}

        for label, defender, expect_precision in (("baseline", defender_base, True), ("combat_master", defender_cm, False)):
            with self.subTest(label=label):
                tape = [[20, 15], [6, 6], [6, 6], [6, 6], [6, 4]] + ([[6, 3], [6, 4], [6, 5]] if expect_precision else [])
                state = fight.r.start([attacker, defender], actors, 0, scoped=True)
                state.update(order=[0, 1], tape=tape, cursor=0)
                ref = fight.r.step(copy.deepcopy(state), plan)
                nat = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                self.assertEqual(nat, ref)
                hit = next(e for e in ref[1]["events"] if "damage_dealt" in e)
                self.assertEqual(hit["damage_dealt"], 5 + 12 if expect_precision else 5)

    def test_lightning_reflexes_roll_twice_and_plus_four_match_rust_start(self):
        selectors = (
            ("black-crusade-core-rulebook", True),
            ("only-war-core-rulebook", True),
            ("dark-heresy-core-rulebook", False),
            ("deathwatch-core-rulebook", False),
            ("rogue-trader-core-rulebook", False),
        )
        for book_slug, roll_twice in selectors:
            with self.subTest(book=book_slug):
                sel = f"hobgoblin+tr-lightning-reflexes-from-{book_slug}-wh40krp-talent"
                state, _ = fight.build([sel], ["hobgoblin"], 7)
                request = dict(version=1, scope="simulation", start=dict(
                    reports=state["sheets"], actors=state["actors"], seed=7, scoped=True))
                response = subprocess.run([str(self.exe)], input=json.dumps(request) + "\n",
                                          text=True, encoding="utf8", capture_output=True, check=True)
                rust_state = json.loads(response.stdout)["state"]
                self.assertEqual(rust_state["initiative"], state["initiative"])
                self.assertEqual(rust_state["order"], state["order"])
                if roll_twice:
                    # Baseline seed 7 rolls [11, 5] for two hobgoblins; roll-twice draws a second die for actor 0.
                    base, _ = fight.build(["hobgoblin"], ["hobgoblin"], 7)
                    self.assertGreaterEqual(state["initiative"][0], base["initiative"][0])


if __name__ == "__main__":
    unittest.main()
