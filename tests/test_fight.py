"""``fight.py``: the owner's one command for running and reading a fight."""

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import fight  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

# The cheap pairings run on the reference everywhere; the kernel test adds the
# long campaign fights.
QUICK = 3
PAIRS = [
    (["arik"], ["rilvyr"], 1, "Arik"),
    (["arik"], ["hobgoblin", "dire-rat"], 0, "Arik"),
    (["rilvyr"], ["pf2-hobgoblin-soldier"], 3, "Rilvyr"),
    (["arik"], ["retsu"], 0, "Retsu"),
    (["arik"], ["force-dragon", "arauthator"], 0, "Adult force dragon and Arauthator"),
]


def cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fight.main(list(argv))
    return out.getvalue()


class Fight(unittest.TestCase):
    def test_reference_fights_finish_with_a_winner(self):
        for side_a, side_b, seed, expected in PAIRS[:QUICK]:
            trace, final, skipped, engine = fight.run(side_a, side_b, seed, python=True)
            self.assertEqual(engine, "Python reference")
            self.assertEqual(skipped, [])
            self.assertEqual(fight.winner(trace, final), expected, (side_a, side_b))

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_kernel_is_the_default_and_matches_the_reference(self):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
        for side_a, side_b, seed, expected in PAIRS:
            native, final, _, engine = fight.run(side_a, side_b, seed)
            self.assertEqual(engine, "Rust kernel")
            self.assertEqual(fight.winner(native, final), expected)
            if (side_a, side_b, seed, expected) in PAIRS[:QUICK]:
                reference, _, _, _ = fight.run(side_a, side_b, seed, python=True)
                self.assertEqual(native["tape"], reference["tape"])
                self.assertEqual(native["final_sha256"], reference["final_sha256"])

    def test_one_fight_prints_rounds_and_the_winner(self):
        text = cli("arik", "hobgoblin", "--python")
        self.assertIn("Round 1, Arik: Arik → Hobgoblin Warrior: attack", text)
        self.assertTrue(text.rstrip().endswith("Winner: Arik"))

    def test_count_prints_a_win_table_and_timing(self):
        text = cli("hobgoblin", "vs", "pf1-hobgoblin", "--count", "4", "--python")
        self.assertIn("| Winner | Fights | Share |", text)
        self.assertIn("ms per fight", text)

    def test_duplicate_sheets_get_distinct_names(self):
        state, _ = fight.build(["hobgoblin"], ["hobgoblin", "pf1-hobgoblin", "5e-hobgoblin"], 0)
        ids = [a["id"] for a in state["actors"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_an_unbound_ratified_trigger_gets_the_ruled_terms(self):
        import pit

        reports = pit.prepare("measured", "default")
        original = fight.campaign
        try:
            def unbound():
                people = pit.actors(reports, 5)
                people[0].pop("lethal_bindings", None)
                return {"arik": (reports[0], people[0]), "rilvyr": (reports[1], people[1])}

            fight.campaign = unbound
            state, skipped = fight.build(["arik"], ["hobgoblin"], 0)
        finally:
            fight.campaign = original
        self.assertEqual(skipped, [])
        self.assertEqual(state["actors"][0]["lethal_bindings"]["Death Throes"]["dc"], 26)

    def test_an_unruled_trigger_is_skipped_not_fatal(self):
        import pit

        reports = pit.prepare("measured", "default")
        original = fight.campaign
        try:
            def unruled():
                card = reports[0]["card"]
                card["lethal_triggers"]["Unruled Burst"] = card["lethal_triggers"]["Death Throes"]
                people = pit.actors(reports, 5)
                return {"arik": (reports[0], people[0]), "rilvyr": (reports[1], people[1])}

            fight.campaign = unruled
            state, skipped = fight.build(["arik"], ["hobgoblin"], 0)
        finally:
            fight.campaign = original
        self.assertEqual(skipped, ["Arik: Unruled Burst"])
        self.assertIn("Unruled Burst", state["actors"][0]["omitted_lethal_triggers"])

    def test_retsu_carries_her_ruled_spiritual_sense(self):
        state, _ = fight.build(["arik"], ["retsu"], 0)
        retsu = next(a for a in state["actors"] if a["id"] == "Retsu")
        self.assertEqual(retsu["senses"]["spiritual"]["range"], 60)

    def test_any_converted_d35e_creature_fights(self):
        text = cli("arik", "owlbear", "--python")
        self.assertIn("D35E Owlbear: no hybrid parry (3.5 creature: AC only)", text)
        self.assertIn("Arik → Owlbear: attack", text)
        self.assertIn("Winner:", text)
        # A summon-pack creature, and a name a control sheet already takes.
        self.assertEqual(fight.d35e_lookup("fiendish-dire-rat"), ("summon", "Fiendish Dire Rat"))
        self.assertEqual(fight.d35e_lookup("dire-rat-d35e"), ("bestiary", "Dire Rat"))
        state, _ = fight.build(["hobgoblin"], ["barbed-devil"], 0)
        self.assertNotIn("left out: DR 10/good", fight.D35E_NOTES["Barbed Devil"])
        self.assertEqual((state["sheets"][1]["card"]["dr"], state["sheets"][1]["card"]["dr_bypass"]),
                         (10, "good"))
        self.assertEqual(state["actors"][1]["speed"], 30)

    def test_a_codex_spell_can_be_given_to_any_fighter(self):
        trace, final, _skipped, _engine = fight.run(
            ["arik+codex-spell-chain-lightning"], ["owlbear"], 0, python=True)
        text = fight.prose(trace)
        self.assertIn("uses Chain Lightning", text)
        self.assertEqual(fight.winner(trace, final), "Arik with Chain Lightning")
        report, _actor = fight.sheet("abomination-40k+codex-spell-fire-storm", {})
        self.assertEqual(report["card"]["policy"][0], "Fire Storm")
        self.assertIn("Fire Storm", report["rules"])
        self.assertIn("codex.spell_slot", report["card"]["pools"])

    def test_ranged_attacks_reach_creatures_without_a_dodge_score(self):
        # Acid Arrow is a ranged touch attack; the 5e dragon has no Dodge.
        trace, final, _skipped, _engine = fight.run(
            ["rilvyr+codex-spell-acid-arrow"], ["5e-adult-black-dragon"], 0, python=True)
        self.assertIn("uses Acid Arrow", fight.prose(trace))
        self.assertIsNotNone(fight.winner(trace, final))

    def test_a_strike_lost_to_concealment_prints(self):
        trace, final, _skipped, _engine = fight.run(
            ["arik+codex-spell-fog-cloud"], ["troll"], 0, python=True)
        self.assertIsNotNone(fight.winner(trace, final))
        fight.prose(trace)

    def test_summoning_brings_the_named_creature(self):
        trace, final, _skipped, _engine = fight.run(
            ["arik+codex-spell-summon-undead-i@dire-rat"], ["troll"], 0, python=True)
        self.assertIn("summoned Dire Rat", fight.prose(trace))
        self.assertEqual(fight.winner(trace, final), "Arik with Summon Undead I and Dire Rat")
        # A spell that names its creature brings it without @.
        trace, _final, _skipped, _engine = fight.run(
            ["codex-spell-summon-bearded-devil"], ["troll"], 0, python=True)
        self.assertIn("summoned Bearded Devil", fight.prose(trace))
        with self.assertRaises(SystemExit) as caught:
            fight.build(["arik+codex-spell-summon-undead-i"], ["troll"], 0)
        self.assertIn("@", str(caught.exception))

    def test_other_converters_spells_powers_and_maneuvers_can_be_given(self):
        for extra, used in (("prc8-heal", "Heal"), ("psionic-energy-ray", "Energy Ray"),
                            ("5e-spell-acid-arrow", "Acid Arrow")):
            report, _actor = fight.sheet("owlbear+" + extra, {})
            self.assertEqual(report["card"]["policy"][0], used)
            self.assertIn(used, report["rules"])
        trace, final, _skipped, _engine = fight.run(
            ["arik+psionic-energy-ray"], ["troll"], 0, python=True)
        self.assertIsNotNone(fight.winner(trace, final))

    def test_added_spells_are_cast_by_the_fighters_own_tactics(self):
        trace, _final, _skipped, _engine = fight.run(
            ["hobgoblin+5e-spell-acid-arrow"], ["troll"], 0, python=True)
        self.assertIn("uses Acid Arrow", fight.prose(trace))

    def test_a_ray_stopped_by_spell_resistance_reads_as_negated(self):
        # The ray hits, the caster level check fails: the strike event is
        # "negated after defense", with no damage roll and no HP after it.
        trace, _final, _skipped, _engine = fight.run(
            ["hobgoblin+prc8-ray-of-frost"], ["pseudodragon"], 0, python=True)
        strikes = [e.get("event", e) for a in trace["attempts"] for e in a.get("events", [])]
        negated = [e for e in strikes if e.get("result") == "negated after defense"]
        self.assertTrue(negated)
        self.assertTrue(all("target_hp_after" not in e for e in negated))
        self.assertIn("failed; negated after defense", fight.prose(trace))

    def test_score_changes_are_applied_never_left_out(self):
        fight.LEFT_OUT.clear()
        report, _actor = fight.sheet("arik+prc8-towering-oak", fight.campaign())
        stats = [e.get("stat") for e in report["rules"]["Towering Oak"]["effects"]]
        self.assertIn("str", stats)
        self.assertFalse(fight.LEFT_OUT)
        # No Weapon Finesse on the sheet: melee on Strength, the off hand at
        # half, two hands at one and a half, a ray on Dexterity.
        first, second = (e["ability_terms"] for e in report["rules"]["tempest Balor"]["effects"])
        self.assertEqual((first, second["halves"]), (dict(attack="str", damage="str", halves=3), 1))
        self.assertEqual(report["rules"]["Eldritch Blast"]["effects"][0]["ability_terms"],
                         dict(attack="dex", damage=None))
        report, _actor = fight.sheet("hobgoblin+prc8-fist-of-stone", {})
        self.assertIn("str", [e.get("stat") for e in report["rules"]["Fist Of Stone"]["effects"]])
        trace, final, skipped, engine = fight.run(["arik+codex-spell-bulls-strength-mass"], ["troll"], 3)
        self.assertTrue(trace["attempts"])

    def test_spells_slower_than_a_round_go_last(self):
        report, _actor = fight.sheet("hobgoblin+codex-spell-abyssal-army", {})
        self.assertEqual(report["card"]["policy"][-1], "Abyssal Army")

    def test_only_codex_entries_can_be_given(self):
        with self.assertRaises(SystemExit) as caught:
            fight.sheet("owlbear+troll", {})
        self.assertIn("cannot give", str(caught.exception))

    def test_unknown_names_list_the_choices(self):
        with self.assertRaises(SystemExit) as ctx:
            fight.build(["nobody"], ["hobgoblin"], 0)
        self.assertIn("hobgoblin", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
