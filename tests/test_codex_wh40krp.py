"""40K Roleplay Codex rows made executable (scripts/importers/codex_wh40krp.py).

Runs without the private Codex export: the committed tables carry the parsed
stat-block numbers, the hand translations and a sha256 of each row's full
text. When the export is present (CODEX_EXPORT or the default private path),
the receipts and the stat-block parse are checked against it.
"""

import contextlib
import copy
import io
import json
import os
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

from scripts.importers import codex_wh40krp as c  # noqa: E402
from scripts.importers.codex_wh40krp_lib import hand, idioms, statblock, tabletop, translate, vehicles  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT", ROOT.parent / "private" / "codex-build" / "engine_data.json"))


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Idioms(unittest.TestCase):
    def test_hit_and_test_chances_match_the_d100_source(self):
        # WS and BS to the attack total by the translator's WS rows: a
        # Guardsman-grade 30 is +3 to +6, a 45 is +9 to +12.
        self.assertTrue(3 <= idioms.attack(30) <= 6 and 9 <= idioms.attack(45) <= 12)
        # A Challenging test at 50 succeeds 50%: d20 + 4 >= 15.
        self.assertEqual(idioms.save(50), 4)
        self.assertEqual((21 - (idioms.REFERENCE_DC - idioms.save(50))) * 5, 50)

    def test_scales(self):
        self.assertEqual(idioms.hp(12), 60)
        self.assertEqual(idioms.damage(1, 10, 3), ("2d10", 6))
        self.assertEqual(idioms.defense(50), 10)
        self.assertEqual(idioms.defense(0), 0)
        self.assertEqual(idioms.feet(100), 328)
        self.assertEqual(idioms.speed(6), 20)

    def test_power_roll_threshold(self):
        # Psy Rating 1, WP Bonus 3, Threshold 6: d10 >= 3 is 80%, 16/20 on d20.
        self.assertEqual(c.threshold(1, 3, 6), 16 - 6)
        self.assertEqual(c.focus(40, 3, 0), 55 // 5 - 6)


class StatBlock(unittest.TestCase):
    # A constructed block in the published layout (not book text).
    BLOCK = ("Test Trooper Profile\nMove: 3/6/9/18\nWounds: 12\n"
             "Skills: Awareness (Per), Dodge (Ag) +10.\nTalents: Swift Attack.\n"
             "Traits: Unnatural Toughness (x2).\n"
             "Armour: Flak armour (Body 4, Arms 3).\n"
             "Weapons: Lasgun (100m; S/3/–; 1d10+3 E; Pen 0; Clip 60; Reliable), "
             "knife (1d5+3† R; Primitive) or bolt pistol (30m; S/2/–; 1d10+5 X; Pen 4).\n"
             "Gear: Nothing.\n")

    def test_reads_every_field(self):
        fields = dict(ws="35", bs="40", s="30", t="35", ag="30", int="20", per="30", wp="30", fel="20")
        s = statblock.parse(fields, self.BLOCK)
        self.assertEqual(s["wounds"], 12)
        self.assertEqual(s["move"], [3.0, 6.0])
        self.assertEqual(s["armour"], 4)
        self.assertEqual(s["unnatural"]["t"], ("x", 2))
        self.assertEqual(s["dodge"], 10)
        self.assertTrue(s["swift_attack"])
        names = [w["name"] for w in s["weapons"]]
        self.assertEqual(names, ["Lasgun", "knife", "bolt pistol"])
        las, knife, bolt = s["weapons"]
        self.assertEqual((las["dice"], las["faces"], las["bonus"], las["range"], las["single"]),
                         (1, 10, 3, 100.0, True))
        self.assertTrue(knife["melee"])
        self.assertEqual(bolt["pen"], 4)

    def test_card(self):
        fields = dict(ws="35", bs="40", s="30", t="35", ag="30", int="20", per="30", wp="30", fel="20")
        entry = dict(name="Test Trooper", book="Dark Heresy: Constructed", page=1, sha256="0" * 64,
                     stats=json.loads(json.dumps(statblock.parse(fields, self.BLOCK))))
        card, actor = c.creature_card(entry)
        # 12 Wounds x 5, plus the ten Critical Damage levels (2 HP each).
        self.assertEqual(card["hp"], 60 + 20)
        self.assertEqual(card["critical_damage"], {"levels": 10, "hp_per_level": 2})
        self.assertEqual(card["dr"], 4 + 6)  # AP 4 + TB 3 x 2
        self.assertEqual(card["abilities"]["Lasgun"]["effects"][0],
                         dict(op="profile", accuracy=idioms.attack(40), dice="2d10", bonus=6,
                              damage_type="energy", requires_limb="Arm/Weapon Hand",
                              ranged=True, max_range=328, sb_damage=False))
        # Melee damage holds the Strength Bonus on the x2 scale; a ranged
        # weapon's does not.
        self.assertIs(card["abilities"]["Knife"]["effects"][0]["sb_damage"], True)
        self.assertEqual(card["damage_scale"], 2)
        self.assertEqual(card["abilities"]["Knife"]["effects"][0]["offsets"], [0, 0])
        # Pen 4 and the Flak armour's locations reach the card (test_warhammer_primitives).
        self.assertEqual(card["armour"], {"points": dict(head=0, arms=3, body=4, legs=0),
                                          "table": "40k"})
        self.assertFalse(any("Pen" in x for x in card["omitted"]))
        self.assertEqual(card["abilities"]["Bolt pistol"]["effects"][0]["pen"], 4)
        self.assertIs(card["abilities"]["Knife"]["effects"][0]["primitive"], True)
        # Only War and Black Crusade print Primitive (X), a damage die cap:
        # their Primitive weapons do not double Armour Points.
        other, _ = c.creature_card(dict(entry, book="Black Crusade: Constructed"))
        self.assertNotIn("primitive", other["abilities"]["Knife"]["effects"][0])
        self.assertIn("Knife: Primitive without its number in the block", other["omitted"])
        self.assertEqual(card["dodge"], idioms.defense(40))
        self.assertEqual(actor, dict(speed=20))

    def test_talents_take_their_lines_translated_rules(self):
        """Crushing Blow and Mighty Shot move every melee or ranged profile's
        damage by the block's own line's rule; Fearless and Resistance are
        initial modifiers; the rest are named."""
        fields = dict(ws="35", bs="40", s="30", t="35", ag="30", int="20", per="30", wp="30", fel="20")
        block = self.BLOCK.replace(
            "Talents: Swift Attack.",
            "Talents: Swift Attack, Crushing Blow, Mighty Shot, Fearless, Basic Weapon Training "
            "(Las), Resistance (Fear, Cold), Hatred (Orks).")
        stats = json.loads(json.dumps(statblock.parse(fields, block)))
        self.assertEqual(stats["talents"][-2:], ["Resistance (Fear, Cold)", "Hatred (Orks)"])
        plain = json.loads(json.dumps(statblock.parse(fields, self.BLOCK)))
        entry = dict(name="Test Trooper", book="Dark Heresy: Constructed", page=1, sha256="0" * 64)
        base, _ = c.creature_card(dict(entry, stats=plain))
        card, _ = c.creature_card(dict(entry, stats=stats))
        # Dark Heresy core: +2 damage each, x2 on the card.
        self.assertEqual(card["abilities"]["Knife"]["effects"][0]["bonus"],
                         base["abilities"]["Knife"]["effects"][0]["bonus"] + 4)
        self.assertEqual(card["abilities"]["Lasgun"]["effects"][0]["bonus"],
                         base["abilities"]["Lasgun"]["effects"][0]["bonus"] + 4)
        self.assertEqual(card["abilities"]["Fearless"]["effects"][1]["stat"], "test_pass.pinning")
        self.assertEqual(card["abilities"]["Resistance (Fear)"]["effects"][0]["stat"], "test.fear")
        self.assertEqual(card["abilities"]["Resistance (Cold)"]["effects"][0]["stat"], "test.cold")
        self.assertIn("talents not applied: Hatred (Orks)", card["omitted"])
        # Two-Weapon Wielder (Ballistic) with Ambidextrous: the best two
        # ranged weapons in one Full Action at -10 each; without it -20.
        duel = json.loads(json.dumps(stats))
        duel["talents"] = ["Two-Weapon Wielder (Ballistic)", "Ambidextrous", "Combat Master",
                           "Lightning Reflexes"]
        dw, _ = c.creature_card(dict(entry, book="Deathwatch: Constructed", stats=duel))
        pair = next(r for k, r in dw["abilities"].items() if r.get("full_round"))
        single = [dw["abilities"][k]["effects"][0]["accuracy"] for k in ("Lasgun", "Bolt pistol")]
        self.assertEqual(sorted(e["accuracy"] for e in pair["effects"]),
                         sorted(x + idioms.test_modifier(-10) for x in single))
        self.assertFalse(any("Ambidextrous" in x or "Two-Weapon" in x for x in dw["omitted"]))
        self.assertEqual(dw["abilities"]["Combat Master"]["effects"][0]["stat"], "cannot_be_flanked")
        # Deathwatch Lightning Reflexes: one more Agility Bonus (Ag 30: 3).
        self.assertEqual(dw["abilities"]["Lightning Reflexes"]["effects"][0]["value"], 3)
        duel["talents"] = ["Two-Weapon Wielder (Ballistic)", "Lightning Reflexes"]
        # Black Crusade: a Half Action, -20 each and, without Ambidextrous,
        # -20 more on the secondary hand's attack.
        bc2, _ = c.creature_card(dict(entry, book="Black Crusade: Constructed", stats=duel))
        pair = next(r for k, r in bc2["abilities"].items() if len(r["effects"]) == 2 and " and " in k)
        self.assertNotIn("full_round", pair)
        self.assertEqual([e["accuracy"] for e in pair["effects"]],
                         [single[0] + idioms.test_modifier(-20), single[1] + idioms.test_modifier(-40)])
        self.assertEqual(bc2["abilities"]["Lightning Reflexes"]["effects"][0]["stat"],
                         "initiative_roll_twice")
        # Black Crusade: half the Weapon Skill Bonus (3 // 2 = 1), x2.
        bc, _ = c.creature_card(dict(entry, book="Black Crusade: Constructed", stats=stats))
        bc_base, _ = c.creature_card(dict(entry, book="Black Crusade: Constructed", stats=plain))
        self.assertEqual(bc["abilities"]["Knife"]["effects"][0]["bonus"],
                         bc_base["abilities"]["Knife"]["effects"][0]["bonus"] + 2)

    def test_daemonic_tb_without_total_tb_line(self):
        block = self.BLOCK.replace("Traits: Unnatural Toughness (x2).", "Traits: Daemonic (TB 14), Fear 4.")
        fields = dict(ws="81", bs="42", s="65", t="72", ag="69", int="65", per="75", wp="75", fel="75")
        self.assertEqual(statblock.parse(fields, block)["total_tb"], 14)

    def test_split_characteristic_row_is_refused(self):
        # "22 2 3 24 ..." : a two-digit cell split in two shifts every later column.
        fields = dict(ws="22", bs="2", s="3", t="24", ag="34", int="26", per="29", wp="25", fel="22")
        s = statblock.parse(fields, self.BLOCK)
        self.assertEqual(s["split_cells"], ["bs", "s"])
        self.assertIsNone(s["characteristics"]["t"])
        entry = dict(name="Split", book="Constructed", page=1, sha256="0" * 64, stats=s)
        with self.assertRaises(c.Unsupported):
            c.creature_card(entry)
        # A split Fel cell (the last column) is blanked but does not block the card.
        fields.update(bs="23", s="24", t="34", fel="4")
        s = statblock.parse(fields, self.BLOCK)
        self.assertIsNone(s["characteristics"]["fel"])
        c.creature_card(dict(entry, stats=s))


class HandRead(unittest.TestCase):
    """Adversaries, weapons and powers read by hand (codex_wh40krp_lib/hand.py,
    WEAPON_HAND, translate.GAPS)."""

    def test_unarmed_only_block_fights_with_the_core_unarmed_attack(self):
        fields = dict(ws="30", bs="30", s="40", t="30", ag="30", int="30", per="30", wp="30", fel="30")
        stats = statblock.parse(fields, "Movement: 3/6/9/18\nWounds: 8\nWeapons: None.\n")
        entry = dict(name="Clerk", book="Dark Heresy: Constructed", page=1, sha256="0" * 64, stats=stats)
        with self.assertRaises(c.Unsupported):
            c.creature_card(entry)
        card, _ = c.creature_card(dict(entry, stats=dict(stats, unarmed_only=True),
                                       hand=dict(source="constructed", omitted=["x not applied"])))
        unarmed = card["abilities"]["Unarmed"]["effects"][0]
        self.assertEqual((unarmed["dice"], unarmed["bonus"], unarmed["primitive"]), ("2d5", 2, True))
        self.assertIn("x not applied", card["omitted"])

    def test_hand_entries_reach_the_committed_table(self):
        for key, item in hand.HAND.items():
            entry = c.adversaries()[key]
            self.assertEqual(entry["hand"]["source"], item["source"])
            for k, v in item["stats"].items():
                self.assertEqual(json.loads(json.dumps(entry["stats"][k])), json.loads(json.dumps(v)), key)
        self.assertTrue(c._result("wh40krp_adversary", "Only War: Enemies of the Imperium",
                                  "Adult Cuyavale Drakon")[0])
        self.assertEqual(c._result("wh40krp_adversary", "Deathwatch: The Jericho Reach", "Adept Bhrawk"),
                         (False, hand.BLOCKED["wh40krp_adversary|deathwatch the jericho reach|adept bhrawk"]))

    def test_source_pinned_chaos_space_marine_repair_needs_matching_bytes(self):
        key = "wh40krp_adversary|only war enemies of the imperium|chaos space marine"
        row = dict(fam="wh40krp_adversary", book="Only War: Enemies of the Imperium",
                   name="Chaos Space Marine", full="A different export row.\nWounds: 20\n")
        self.assertNotIn("hand", c.build_adversaries([row], repairs={})[key])
        self.assertEqual(c.adversaries()[key]["sha256"], hand.HAND[key]["row_sha256"])

    def test_thrown_range_and_single_shot_weapons(self):
        rule, _ = c.compile_weapon("Krak", characteristic=40, book="Rogue Trader — Core Rulebook",
                                   strength_bonus=3)
        self.assertEqual(rule["effects"][0]["max_range"], idioms.feet(9))
        with self.assertRaises(ValueError):
            c.compile_weapon("Krak", characteristic=40, book="Rogue Trader — Core Rulebook")
        rule, _ = c.compile_weapon("Digi-las", characteristic=40, book="Dark Heresy — Ascension")
        self.assertIs(rule["effects"][0]["once"], True)
        self.assertEqual(c._result("wh40krp_weapon", "Rogue Trader — Core Rulebook", "Frag")[1],
                         c.QUALITY_GAPS["blast"])

    def test_harrier_imps_is_a_focus_power_test(self):
        rule, receipt = c.compile_entry("wh40krp_psychic", "Harrier Imps",
                                        "Black Crusade — Tome of Fate (WH40K Roleplay)", pr=3)
        test = rule["effects"][0]
        self.assertEqual((test["op"], test["stat"], test["modifier"], test["dos"]),
                         ("test", "wp", 25, "plus_one"))
        self.assertEqual({e["stat"]: e["value"] for e in test["effects"]},
                         {"test.all": -10, "accuracy": -2, "defense": -1, "dodge": -1})
        self.assertTrue(receipt["omitted"])

    def test_verdicts_name_the_missing_mechanic(self):
        gap = translate.verdict("wh40krp_psychic", "Only War — Core Rulebook (WH40K Roleplay)", "Assail")
        self.assertEqual(gap, translate.PSY_PEN)
        self.assertTrue(translate.verdict("wh40krp_psychic", "Dark Heresy — Core Rulebook (WH40K Roleplay)",
                                          "Knack").startswith(translate.NO_FIGHT))

    def test_batch_two_rows(self):
        # Mind's Shadow: Psy Rating x 3, capped at +30, on Concealment and Silent Move.
        for pr, bonus in ((3, 9), (12, 30)):
            rule, _ = c.compile_entry("wh40krp_psychic", "Mind’s Shadow",
                                      "Rogue Trader — The Navis Primer (WH40K Roleplay)", pr=pr)
            test = rule["effects"][0]
            self.assertEqual((test["modifier"], test["dos"]), (5 * pr, "tens"))
            self.assertEqual({e["stat"]: e["value"] for e in test["effects"]},
                             {"test.concealment": bonus, "test.silent_move": bonus})
        # Flagellant is read from the OCR paragraph: the receipt pins it.
        rule, receipt = c.compile_entry("wh40krp_talent", "Flagellant", "Dark Heresy Core Rulebook")
        self.assertEqual({e["stat"] for e in rule["effects"]},
                         {"test.mind_control", "test.malignancy"})
        self.assertRegex(receipt["text_sha256"], r"^[0-9a-f]{64}$")
        rule, _ = c.compile_entry("wh40krp_talent", "Heightened Senses", "Only War Core Rulebook",
                                  sense="sound")
        self.assertEqual(rule["effects"][0]["stat"], "test.sound")
        self.assertEqual(translate.verdict("wh40krp_talent", "Only War Core Rulebook", "Gunslinger"),
                         translate.TWO_WEAPON)
        self.assertTrue(translate.verdict("wh40krp_talent", "Black Crusade Core Rulebook",
                                          "Ferric Summons").startswith(translate.NO_FIGHT))

    def test_batch_three_rows(self):
        # Unarmed Warrior: 1d10-3+SB, Primitive; Unarmed Master (OW, BC):
        # Deadly Natural Weapons, 1d10+SB without Primitive (OCR receipt).
        rule, _ = c.compile_entry("wh40krp_talent", "Unarmed Warrior", "Rogue Trader Core Rulebook",
                                  accuracy=3, sb=4)
        p = rule["effects"][0]
        self.assertEqual((p["dice"], p["bonus"], p.get("primitive")), ("2d10", 2, True))
        rule, receipt = c.compile_entry("wh40krp_talent", "Unarmed Master", "Only War Core Rulebook",
                                        accuracy=3, sb=4)
        p = rule["effects"][0]
        self.assertEqual((p["dice"], p["bonus"], p.get("primitive")), ("2d10", 8, None))
        self.assertRegex(receipt["text_sha256"], r"^[0-9a-f]{64}$")
        rule, _ = c.compile_entry("wh40krp_talent", "Rite of Pure Thought", "Deathwatch Core Rulebook")
        self.assertEqual({e["stat"] for e in rule["effects"]}, {"test_pass.fear", "test_pass.pinning"})
        rule, _ = c.compile_entry("wh40krp_talent", "Resistance", "Black Crusade Core Rulebook",
                                  kind="fear")
        self.assertEqual(rule["effects"][0]["stat"], "test.fear")
        self.assertTrue(translate.verdict("wh40krp_talent", "Only War Core Rulebook", "Sidearm")
                        .startswith("needs converter: Sidearm changes the two-weapon pair"))
        self.assertTrue(translate.verdict("wh40krp_talent", "Black Crusade Core Rulebook",
                                          "Weapon Training").startswith(translate.PROFICIENCY))
        # Unarmed Warrior (OW, BC): the Natural Weapon trait, 1d10+SB, Primitive (7).
        rule, receipt = c.compile_entry("wh40krp_talent", "Unarmed Warrior", "Only War Core Rulebook",
                                        accuracy=3, sb=4)
        p = rule["effects"][0]
        self.assertEqual((p["dice"], p["bonus"], p.get("primitive"), p["die_cap"]), ("2d10", 8, None, 7))
        self.assertRegex(receipt["text_sha256"], r"^[0-9a-f]{64}$")

    def test_batch_four_rows(self):
        # Bio-lightning: the Dark Heresy Power Roll (Psy Rating d10 + WP Bonus
        # against Threshold 14), 1d10 + WP Bonus Energy (doubled scale), one
        # more bolt per 10 points of Overbleed.
        rule, _ = c.compile_entry("wh40krp_psychic", "Bio-lightning", "Dark Heresy — Core Rulebook (WH40K Roleplay)",
                                  pr=3, wpb=4)
        roll = rule["effects"][0]
        self.assertEqual((roll["op"], roll["dice"], roll["bonus"], roll["threshold"], roll["step"]),
                         ("power_roll", "3d10", 4, 14, 10))
        self.assertEqual(roll["effects"][0]["value"], "2d10+8")
        self.assertEqual([t["effects"][0]["packets"] for t in roll["degrees"]], [1, 2])
        # Fire Bolt: each Overbleed bolt (per 5 points) makes its own
        # Willpower Test to strike.
        rule, _ = c.compile_entry("wh40krp_psychic", "Fire Bolt", "Dark Heresy — Core Rulebook (WH40K Roleplay)",
                                  pr=3, wpb=4)
        tiers = rule["effects"][0]["degrees"]
        self.assertEqual([len(t["effects"]) for t in tiers], [1, 2, 3, 4])
        self.assertTrue(all(e["op"] == "test" for t in tiers for e in t["effects"]))
        # Flesh Like Iron: TB +2, +1 per 5 Overbleed, at most double the bonus added.
        rule, _ = c.compile_entry("wh40krp_psychic", "Flesh Like Iron",
                                  "Dark Heresy — Disciples of the Dark Gods (WH40K Roleplay)", pr=3, wpb=4, tb=2)
        self.assertEqual([t["effects"][0]["value"] for t in rule["effects"][0]["degrees"]],
                         [2, 3, 4, 4])
        # Chaos Mind: an Opposed Willpower Test, damage ignoring Armour and TB.
        rule, _ = c.compile_entry("wh40krp_psychic", "Chaos Mind", "Rogue Trader — Into the Storm (WH40K Roleplay)",
                                  pr=2)
        test = rule["effects"][0]
        self.assertEqual(test["opposed"], {"stat": "wp"})
        self.assertNotEqual(test["effects"][0]["kind"], "physical")
        # Cursed Oracle: the split characteristic row read by hand.
        self.assertTrue(c._result("wh40krp_adversary", "Black Crusade: Core Rulebook",
                                  "Cursed Oracle")[0])
        self.assertEqual(translate.verdict("wh40krp_psychic", "Only War — Core Rulebook",
                                           "Dominate"), translate.CONTROL)
        self.assertTrue(translate.verdict("wh40krp_talent", "Dark Heresy Core Rulebook",
                                          "Psychic Power").startswith("no combat effect"))


    def test_batch_five_rows(self):
        dh = "Dark Heresy — Core Rulebook (WH40K Roleplay)"
        # Force Bolt: a Willpower Test hits for 1d10 + WP Bonus Impact
        # (doubled scale), +1 per 5 points of Overbleed; range 10 m x WPB.
        rule, _ = c.compile_entry("wh40krp_psychic", "Force Bolt", dh, pr=3, wpb=4)
        roll = rule["effects"][0]
        self.assertEqual((roll["threshold"], roll["step"]), (13, 5))
        self.assertEqual([t["effects"][0]["effects"][0]["value"] for t in roll["degrees"]],
                         ["2d10+8", "2d10+10", "2d10+12", "2d10+14", "2d10+16"])
        # Force Barrage: one bolt per WP Bonus, one more per 5 Overbleed.
        rule, _ = c.compile_entry("wh40krp_psychic", "Force Barrage", dh, pr=3, wpb=4)
        self.assertEqual([len(t["effects"]) for t in rule["effects"][0]["degrees"]], [4, 5, 6])
        # Psychic Crush: Opposed Willpower against Toughness, +2 per Degree.
        rule, _ = c.compile_entry("wh40krp_psychic", "Psychic Crush", dh, pr=3, wpb=4)
        test = rule["effects"][0]["effects"][0]
        self.assertEqual(test["opposed"], {"stat": "t"})
        self.assertEqual([t["effects"][0]["value"] for t in test["degrees"][:3]],
                         ["2d10+8", "2d10+12", "2d10+16"])
        # Inflict Pain: the target's failed Willpower Test, -10 to all Tests.
        rule, _ = c.compile_entry("wh40krp_psychic", "Inflict Pain", dh, pr=3, wpb=4)
        test = rule["effects"][0]["effects"][0]
        self.assertEqual((test["target"], test["stat"]), ("other", "wp"))
        self.assertEqual(test["fail"][0]["stat"], "test.all")
        # Iron Arm (Only War): Unnatural S and T of half Psy Rating, rounded up.
        rule, _ = c.compile_entry("wh40krp_psychic", "Iron Arm", "Only War — Core Rulebook (WH40K Roleplay)",
                                  pr=3)
        self.assertEqual([(e["stat"], e["value"]) for e in rule["effects"][0]["effects"]],
                         [("char.tb", 2), ("char.sb", 2), ("char.ag", -10)])
        # Might of Heroes: Strength + 5 x Psy Rating, at most 95.
        rule, _ = c.compile_entry("wh40krp_psychic", "Might of Heroes",
                                  "Deathwatch — Core Rulebook (WH40K Roleplay)", pr=8, s=70)
        self.assertEqual(rule["effects"][0]["effects"][0]["value"], 25)
        self.assertEqual(translate.verdict("wh40krp_psychic", "Rogue Trader — Core Rulebook",
                                           "Force Bolt"), translate.BOLT_DODGE
                         + "; knocked prone 1d5 m back on 3 Degrees")
        self.assertTrue(translate.verdict("wh40krp_psychic", "Deathwatch — Core Rulebook",
                                          "Mind Probe").startswith("source: no combat rule"))

    def test_batch_six_rows(self):
        dh = "Dark Heresy — Core Rulebook (WH40K Roleplay)"
        rt = "Rogue Trader — Core Rulebook (WH40K Roleplay)"
        # Seal Wounds: 1d10 + WP Bonus Damage removed (x 5 HP), another roll
        # per 5 points of Overbleed.
        rule, _ = c.compile_entry("wh40krp_psychic", "Seal Wounds", dh, pr=3, wpb=4)
        roll = rule["effects"][0]
        self.assertEqual((roll["threshold"], roll["step"]), (10, 5))
        self.assertEqual([t["effects"][0]["value"] for t in roll["degrees"][:3]],
                         ["5d10+20", "10d10+40", "15d10+60"])
        # Telekinetic Crush: Opposed Willpower against Toughness, 1d10 + 2 per
        # Psy Rating Impact (doubled), 10 m x Psy Rating.
        rule, receipt = c.compile_entry("wh40krp_psychic", "Telekinetic Crush", rt, pr=3)
        test = rule["effects"][0]
        self.assertEqual(test["opposed"], {"stat": "t"})
        self.assertEqual(test["effects"][0]["value"], "2d10+12")
        self.assertIn("grappling", receipt["omitted"][0])
        # Unnatural Healing: a Challenging Focus Power Test heals 1d10 + PR.
        rule, _ = c.compile_entry("wh40krp_psychic", "Unnatural Healing",
                                  "Black Crusade — Tome of Fate (WH40K Roleplay)", pr=4)
        self.assertEqual(rule["effects"][0]["modifier"], 20)
        self.assertEqual(rule["effects"][0]["effects"][0], {"op": "heal", "value": "5d10+20"})
        # Time Distortion: -20 to hit the sorcerer (+4 AC) and a 50% miss.
        rule, _ = c.compile_entry("wh40krp_psychic", "Time Distortion",
                                  "Dark Heresy — Disciples of the Dark Gods (WH40K Roleplay)",
                                  pr=3, wpb=4)
        self.assertEqual([(e["stat"], e["value"]) for e in rule["effects"][0]["effects"]],
                         [("ac", 4), ("concealment", 50)])
        # Walking the Path: +10 to WS and BS Tests (attacks and Parry).
        rule, _ = c.compile_entry("wh40krp_psychic", "Walking the Path", rt, pr=3)
        self.assertEqual([(e["stat"], e["value"]) for e in rule["effects"][0]["effects"]],
                         [("accuracy", 2), ("defense", 1)])
        self.assertTrue(translate.verdict("wh40krp_psychic", "Only War", "Shockwave")
                        .startswith(translate.BLAST_DODGE))
        self.assertTrue(translate.verdict("wh40krp_psychic", "Dark Heresy — Core Rulebook",
                                          "Torch").startswith("source: no combat rule"))

    def test_batch_seven_rows(self):
        # Combat Sense: Perception Bonus in place of Agility Bonus, only when higher.
        rule, _ = c.compile_entry("wh40krp_talent", "Combat Sense", "Rogue Trader Core Rulebook",
                                  agb=3, perb=5)
        self.assertEqual(rule["effects"][0]["stat"], "initiative")
        self.assertEqual(rule["effects"][0]["value"], 2)
        rule, _ = c.compile_entry("wh40krp_talent", "Combat Sense", "Only War Core Rulebook",
                                  agb=5, perb=3)
        self.assertEqual(rule["effects"][0]["value"], 0)
        # Combat Formation (OW): +1, and the Intelligence Bonus when higher.
        rule, receipt = c.compile_entry("wh40krp_talent", "Combat Formation",
                                        "Only War Core Rulebook", agb=3, intb=4)
        self.assertEqual(rule["effects"][0]["value"], 2)
        self.assertIn("allies", receipt["omitted"][0])
        # Consumed by Spite: +10 Fear and mind control, +30 Intimidation.
        rule, _ = c.compile_entry("wh40krp_talent", "Consumed by Spite",
                                  "Dark Heresy: Disciples of the Dark Gods")
        self.assertEqual({e["stat"]: e["value"] for e in rule["effects"]},
                         {"test.fear": 10, "test.mind_control": 10, "test.intimidation": 30})
        # Favoured by Fate: one more Fate Point.
        rule, _ = c.compile_entry("wh40krp_talent", "Favoured by Fate", "Dark Heresy: Ascension")
        self.assertEqual(rule["effects"][0], dict(op="mod", stat="fate", value=1,
                                                  until="encounter",
                                                  group="favoured-by-fate.fate"))
        self.assertTrue(translate.verdict("wh40krp_talent", "Rogue Trader Core Rulebook",
                                          "Berserk Charge").startswith("needs primitive: the 40K "
                                                                       "Charge action"))
        self.assertTrue(translate.verdict("wh40krp_talent", "Black Crusade Core Rulebook",
                                          "Cold Hearted").startswith("source: no combat rule"))


class Weapons(unittest.TestCase):
    def test_lasgun(self):
        rule, receipt = c.compile_weapon("Lasgun", characteristic=40, book="Dark Heresy — Core Rulebook")
        self.assertEqual(rule["effects"][0], dict(op="profile", accuracy=8, dice="2d10", bonus=6,
                                                  damage_type="energy",
                                                  requires_limb="Arm/Weapon Hand",
                                                  ranged=True, max_range=328))
        self.assertEqual(receipt["no_engine_effect"], ["reliable"])

    def test_pen_reaches_the_profile(self):
        rule, receipt = c.compile_weapon("Boltgun", characteristic=40)
        self.assertEqual(rule["effects"][0]["pen"], 4)
        self.assertNotIn("primitive", rule["effects"][0])


class Rows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counts, cls.gaps, _ = c.report()

    def test_counts(self):
        self.assertGreaterEqual(self.counts["wh40krp_adversary", True], 500)
        self.assertGreaterEqual(self.counts["wh40krp_weapon", True], 60)
        self.assertGreaterEqual(self.counts["wh40krp_talent", True], 25)
        self.assertGreaterEqual(self.counts["wh40krp_psychic", True], 3)

    def test_every_unconverted_row_names_a_gap(self):
        for family, book, name in c.codex_rows():
            ok, gap = c._result(family, book, name)
            self.assertTrue(ok or gap, (family, name))

    def test_registry_routes_to_this_converter(self):
        from scripts import importers
        # This converter claims the row; another converter that sorts first
        # (the recovered-text one) may take it in the registry instead.
        self.assertTrue(c.codex_converted("wh40k roleplay", "wh40krp_weapon",
                                          "Dark Heresy — Core Rulebook", "Lasgun"))
        self.assertTrue(importers.status("wh40k roleplay", "wh40krp_weapon",
                                         "Dark Heresy — Core Rulebook", "Lasgun")[0]
                        .endswith("_converted"))
        self.assertFalse(c.codex_converted("35", "creature", "SRD 3.5", "Owlbear"))

    def test_translated_rules_validate_and_have_receipts(self):
        for label, entry in c.rules_table().items():
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            if "rule" in entry:
                family, book, name = entry["label"].split("|", 2)
                rule, _ = c.compile_entry(family, name, book,
                                          **{p: c.SAMPLE[p] for p in entry["params"]})
                self.assertTrue(rule["effects"])
            elif entry.get("kind") in ("card", "melee profile", "all profiles"):
                # A trait row that sets card or profile keys (card_traits).
                keys = c.instantiate(entry.get("card") or entry["profile"],
                                     {p: c.SAMPLE[p] for p in entry["params"]})
                self.assertTrue(keys)
            else:
                self.assertTrue(entry["gap"])

    def test_fighter_names(self):
        names = c.creature_names()
        self.assertGreaterEqual(len(names), 500)
        self.assertIn("imperial-guardsman-40k", names)
        report, actor, notes = c.fight_sheet("imperial-guardsman-40k")
        self.assertTrue(report["ready"], report["errors"])
        self.assertIn(c.FIXTURE_LABEL, notes)


@unittest.skipUnless(EXPORT.is_file(), "private Codex export not present")
class PrivateExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts import rule_sources
        cls.rows = list(rule_sources.exported(EXPORT))

    def test_receipts_match_the_export(self):
        self.assertEqual(c.check_receipts(self.rows), [])

    def test_committed_parse_matches_the_export(self):
        built = json.loads(json.dumps(c.build_adversaries(self.rows)))
        want = c.adversaries()
        if not c._source_repair.load(c.NAME):  # the private repair store is not here
            built = {k: v for k, v in built.items() if "repair" not in want.get(k, {})}
            want = {k: v for k, v in want.items() if "repair" not in v}
        self.assertEqual(built, want)

    def test_committed_rules_match_the_translator(self):
        table = translate.build(self.rows, c.digest)
        self.assertEqual(json.loads(json.dumps(table)), json.loads(c.RULES.read_text(encoding="utf8")))


# Tabletop unit name -> the FFG roleplay fighter of the same unit.
TABLETOP_FIGHTERS = {
    "Space Marine": "space-marine-40k", "Servitor": "servitor-40k", "Ork": "ork-boy-40k",
    "N0b": "nob-40k", "Warboss": "warboss-40k", "Runtherd": "runtherd-40k",
    "Dire Avenger": "dire-avenger-40k", "SwoopingHwk": "swooping-hawk-40k",
    "Dark Reaper": "dark-reaper-40k", "Farseers": "eldar-farseer-40k",
    "Termagant": "termagant-40k", "Harlequ~n": "harlequin-40k", "Harlequin": "harlequin-40k",
    "Shadowseer": "shadowseer-40k", "Death Jester": "death-jester-40k",
    "Great Harlequin": "troupe-master-40k", "Gt Harlequin": "troupe-master-40k",
}


class TabletopUnits(unittest.TestCase):
    """A 40K tabletop unit name fights as the FFG stat block of the same unit;
    the tabletop profile itself is never converted."""

    @classmethod
    def setUpClass(cls):
        index = json.loads((ROOT / "reference" / "wh40k_wargame_index.json").read_text(encoding="utf8"))
        cls.names = {row["name"] for row in index["rows"]}

    def test_every_tabletop_name_is_listed_once(self):
        self.assertEqual(len(self.names), 106)
        self.assertEqual(set(tabletop.UNITS) | set(vehicles.UNITS) | set(tabletop.NOT_FOUND), self.names)
        self.assertFalse(set(tabletop.UNITS) & set(tabletop.NOT_FOUND))
        self.assertFalse(set(vehicles.UNITS) & (set(tabletop.UNITS) | set(tabletop.NOT_FOUND)))
        # 28 names fight as an FFG vehicle profile crewed by the Space Marine
        # (owner ruling 2026-12-18); 61 have no FFG stat block or profile.
        self.assertEqual(len(vehicles.UNITS), 28)
        self.assertEqual(len(tabletop.NOT_FOUND), 61)
        self.assertTrue({"Rhino", "Dreadnought", "Furioso", "Attack Bike", "Venom", "Predator",
                         "Harlequin Jetbike"} <= set(vehicles.UNITS))
        self.assertFalse(any("vehicle profile" in why or "walker chassis" in why
                             for why in tabletop.NOT_FOUND.values()))

    def test_units_with_an_ffg_block_name_its_fighter(self):
        units = c.tabletop_units()
        self.assertEqual({k: v["fighter"] for k, v in units.items() if "fighter" in v and not v.get("vehicle")},
                         TABLETOP_FIGHTERS)
        for unit, (book, block, _why) in tabletop.UNITS.items():
            entry = c.blocks()[c.row_key("wh40krp_adversary", book, block)]
            self.assertEqual((entry["book"], entry["name"].casefold()), (book, block.casefold()), unit)
        names = c.fighter_names()
        for form, fighter in c.tabletop_aliases().items():
            self.assertIn(fighter, names)
            self.assertNotIn(form, names)
        # The name as typed (fight.py lower-cases it), its slug, and the
        # tabletop rows' own -wh40k name.
        for form in ("great harlequin", "great-harlequin", "great-harlequin-wh40k"):
            self.assertEqual(c.tabletop_aliases()[form], "troupe-master-40k")
        self.assertEqual(c.tabletop_aliases()["n0b"], "nob-40k")

    def test_a_tabletop_name_builds_the_ffg_card(self):
        report, actor, notes = c.fight_sheet("ork")
        self.assertTrue(report["ready"], report["errors"])
        direct = c.fight_sheet("ork-boy-40k")
        self.assertEqual(dumps(report["card"]), dumps(direct[0]["card"]))
        self.assertEqual(actor, direct[1])
        said = [n for n in notes if "tabletop unit Ork fights as ork-boy-40k" in n]
        self.assertEqual(len(said), 1)
        self.assertIn("Dark Heresy: Creatures Anathema", said[0])
        self.assertIn("not a conversion source", said[0])
        self.assertEqual(set(notes) - set(direct[2]), set(said))
        self.assertIsNone(c.fight_sheet("no-such-unit"))

    def test_a_unit_without_an_ffg_block_has_a_reason_and_no_card(self):
        import fight
        from scripts.importers.codex_warhammer_other_lib import statblock as tabletop_profile
        for name, said in (("lord dante", "named Chapter character"), ("terminator", "Space Marine rank"),
                           ("solitaire", "Solitaire"), ("damned-legionnaire", "template"),
                           ("hybrid-wh40k", "Genestealer Hybrid")):
            self.assertTrue(c.is_tabletop_name(name), name)
            self.assertIsNone(c.fight_sheet(name), name)
            self.assertIn(said, c.tabletop_gap(name))
            with self.assertRaises(SystemExit) as stopped:
                fight.sheet(name, {})
            self.assertIn(said, str(stopped.exception))
            self.assertIn("not a conversion source", str(stopped.exception))
        self.assertIsNone(c.tabletop_gap("ork"))
        self.assertIsNone(c.tabletop_gap("hobgoblin"))
        self.assertFalse(c.is_tabletop_name("hobgoblin"))
        # The bestiary's beast keeps its name (the tabletop Predator is the
        # tank, predator-tank-40k); the tabletop converter still refuses
        # every 40K profile.
        self.assertIn("predator-40k", c.creature_names())
        self.assertEqual(c.tabletop_aliases()["predator"], "predator-tank-40k")
        row = dict(f=dict(profile="WS 4 BS 4 S 4 T 4 W 1 I 4 A 1 Ld 8 Sv 3+"), full="")
        with self.assertRaises(tabletop_profile.Unsupported):
            tabletop_profile.tabletop_card(row, "wh40k")

    def test_profile_box_characteristic_row(self):
        row = tabletop.characteristic_row
        self.assertEqual(row("Name (Troop)\nWS\nBS\nS\nT\nAg\nInt\nPer\nWP\nFel\n7\n15\n15\n50\n40\n"
                             "20\n10\n20\n30\n05\nMovement: 2/4/6/12\nWounds: 10"),
                         dict(ws="15", bs="15", s="50", t="40", ag="20", int="10", per="20", wp="30", fel="05"))
        got = row("S\nT\nag int Per WP fel\n(10)\n(10)\n30 33 32 30 40 10 40 30 \u2013\u2013\n\nWounds: 9")
        self.assertEqual((got["ws"], got["wp"], statblock.number(got["fel"])), ("30", "30", None))
        self.assertIsNone(row("WS BS S T Ag Int Per WP Fel\n30 33 32 30 40 10 40\nWounds: 9"))
        self.assertIsNone(row("Wounds: 9"))

    def test_blocks_read_from_the_books(self):
        blocks = c.book_blocks()
        self.assertEqual(set(blocks), set(tabletop.BOOK_BLOCKS))
        want = {
            "Termagant": (dict(ws=30, bs=33, s=32, t=30, ag=40, int=10, per=40, wp=30, fel=None),
                          9, [4.0, 8.0], 3, None, ["Fleshborer", "Teeth and Claws"]),
            "Servitor": (dict(ws=15, bs=15, s=50, t=40, ag=20, int=10, per=20, wp=30, fel=5),
                         10, [2.0, 4.0], 4, 4, ["Servo fist"]),
            "Eldar Farseer": (dict(ws=60, bs=45, s=32, t=30, ag=57, int=64, per=59, wp=59, fel=41),
                              30, [5.0, 10.0], 6, 3, ["Shuriken pistol", "witchblade", "singing spear"]),
        }
        for key, entry in blocks.items():
            spec = tabletop.BOOK_BLOCKS[key]
            s = entry["stats"]
            self.assertEqual((s["characteristics"], s["wounds"], s["move"], s["armour"], s["total_tb"],
                              [w["name"] for w in s["weapons"]]), want[entry["name"]], key)
            self.assertEqual((entry["name"], entry["book"], entry["page"]),
                             (spec["name"], spec["book"], spec["page"]))
            # Receipts only: the sha256 and page of the private text, no text.
            self.assertEqual(set(entry), {"name", "book", "page", "sha256", "stats", "repair"})
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertEqual(entry["repair"]["sha256"], entry["sha256"])
            self.assertIn(f"page {spec['pdf_page']} (text layer, profile box", entry["repair"]["source"])
            self.assertNotIn(key, c.adversaries())
            card, actor = c.creature_card(entry)
            self.assertEqual(card["hp"], 5 * s["wounds"] + 20)
            self.assertEqual(card["dr"], s["armour"] + (s["total_tb"] or s["characteristics"]["t"] // 10))
            self.assertEqual(actor["speed"], idioms.speed(s["move"][1]))
        self.assertIn("hand correction: Movement: 4/8/12/24",
                      blocks[tabletop.key("Deathwatch: Core Rulebook", "Termagant")]["repair"]["source"])
        # The Farseer's Unnatural Agility (x2) and Swift Attack are read.
        farseer = blocks[tabletop.key("Rogue Trader: The Navis Primer", "Eldar Farseer")]["stats"]
        self.assertEqual((farseer["unnatural"]["ag"], farseer["swift_attack"], farseer["dodge"]),
                         (["x", 2], True, 10))

    @unittest.skipUnless(c._source_repair.load(c.BOOKS), "private book-block text not present")
    def test_committed_book_blocks_match_the_private_text(self):
        self.assertEqual(json.loads(json.dumps(c.build_book_blocks())), c.book_blocks())

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_tabletop_names_fight_on_the_kernel(self):
        import fight
        kernel()
        for name, fighter in (("Ork", "Ork Boy"), ("Termagant", "Termagant"), ("Farseers", "Eldar Farseer"),
                              ("Servitor", "Servitor"), ("great-harlequin-wh40k", "Troupe Master")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                fight.main([name, "hobgoblin", "--seed", "2"])
            text = out.getvalue()
            with self.subTest(name=name):
                self.assertIn("on the Rust kernel", text)
                self.assertRegex(text, r"\nWinner: (Hobgoblin Warrior|" + fighter + r")\n")
                self.assertIn(f"fights as {c.tabletop_aliases()[name.casefold()]}", text)


def sheet_with(rule, label):
    base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
    # The control's longsword stays as the sheet's plain main action.
    base.update(name="40K Tester", hp=60, abilities={label: rule, **base["abilities"]}, omitted=[])
    base["pools"] = {k: {"max": 3, "reset": "day"} for k in rule.get("cost", {})}
    if any(e["op"] in ("test", "power_roll") for e in rule["effects"]):
        # A d100 test rolls against the tester's own characteristics.
        base["characteristics"] = {k: c.SAMPLE.get(k, 40) for k in statblock.CHARACTERISTICS}
    return base


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rows, spread over every effect kind, take the same first turn
    against the control hobgoblin on the Python reference and the kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        # An opposed d100 test rolls the opponent's own characteristic: the
        # same control hobgoblin, given the sample 40K characteristics.
        hob = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        hob["characteristics"] = {k: c.SAMPLE.get(k, 40) for k in statblock.CHARACTERISTICS}
        tmp = ROOT / "tests" / "_wh40krp_hob.json"
        try:
            tmp.write_text(json.dumps(hob), encoding="utf8")
            cls.hob_d100 = characters.compile_files([tmp])
        finally:
            tmp.unlink(missing_ok=True)

    def turn(self, report, plan, hurt=False, opponent=None):
        state = r.start(
            [report, copy.deepcopy(opponent or self.hob)],
            [dict(id="Tester", team="a", position=[0, 0, 0], speed=30, living=True),
             dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"],
                  dodge_override=dict(value=8, label="parity fixture"))],
            0, scoped=True,
        )
        state["order"] = [0, 1]
        state["units"][1]["native"]["hp"] = 200
        if hurt:
            state["units"][0]["native"]["hp"] = 10
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return la

    def compiled(self, card):
        tmp = ROOT / "tests" / "_wh40krp_sheet.json"
        try:
            card = dict(card, reviewed=True)
            tmp.write_text(json.dumps(card), encoding="utf8")
            report = characters.compile_files([tmp])
        finally:
            tmp.unlink(missing_ok=True)
        self.assertTrue(report["ready"], report["errors"])
        return report

    def test_converted_rows_match_on_the_kernel(self):
        kinds = Counter()
        # Every translated talent and psychic power.
        for entry in c.rules_table().values():
            if "rule" not in entry or entry["kind"] == "disarm":
                # Disarm runs only between sheets with weapon forms (the
                # roster's disarm_profiles); tests/test_weapon_disarm.py covers
                # the engine's disarm contest on both engines.
                continue
            family, book, name = entry["label"].split("|", 2)
            params = {p: c.SAMPLE[p] for p in entry["params"]}
            params["max_range"] = 30
            rule, _ = c.compile_entry(family, name, book, **params)
            report = self.compiled(sheet_with(rule, name))
            with self.subTest(row=entry["label"]):
                if rule["time"] in ("hit", "parried"):
                    # A free follow-up (Furious Assault, Counter Attack)
                    # waits in its window: the turn is the longsword's, and
                    # the follow-up fires after a hit or a Parry.
                    self.assertTrue(self.turn(report, {"main": "Longsword"})["events"])
                elif rule["time"] == "start":
                    # A trait that acts at the start of each turn
                    # (Regeneration) fires on its own in a plain turn.
                    self.assertTrue(self.turn(report, {}, hurt=True)["events"])
                elif rule["time"] == "initial":
                    # A passive talent applies at the start of the fight and
                    # is never fired: both engines take the same plain turn
                    # with it in force.
                    self.turn(report, {})
                else:
                    # An opposed test, or a test the opponent makes (a
                    # resisting Willpower Test), rolls its characteristics.
                    text = json.dumps(rule)
                    opposed = '"opposed"' in text or '"target": "other", "stat"' in text
                    log = self.turn(report, {"main" if rule["time"] == "main" else "swift": name},
                                    hurt=entry.get("kind") == "healing",
                                    opponent=self.hob_d100 if opposed else None)
                    self.assertTrue(log["events"])
            kinds[entry["kind"]] += 1
        # Every converted armoury weapon.
        for key, w in c.weapon_index().items():
            if not c._result("wh40krp_weapon", w["book"], w["name"])[0]:
                continue
            rule, _ = c.compile_weapon(w["name"], characteristic=40, book=w["book"],
                                       strength_bonus=c.SAMPLE["sb"])
            if rule["effects"][0].get("ranged"):
                rule["effects"][0]["max_range"] = max(rule["effects"][0]["max_range"], 5)
            with self.subTest(weapon=w["name"]):
                self.turn(self.compiled(sheet_with(rule, w["name"])), {"main": w["name"]})
            kinds["weapon " + ("ranged" if rule["effects"][0].get("ranged") else "melee")] += 1
        # A spread of adversary cards: each card's best attack.
        names = sorted(c.creature_names().items())
        for fighter, key in names[:: max(1, len(names) // 40)]:
            report, _ = c.creature_report(key, reviewed=True)
            label = next(iter(report["card"]["abilities"]))
            with self.subTest(adversary=fighter):
                self.turn(report, {"main": label})
            kinds["adversary card"] += 1
        self.assertGreaterEqual(sum(kinds.values()), 40)
        self.assertGreaterEqual(len(kinds), 8, kinds)


if __name__ == "__main__":
    unittest.main()


class Traits(unittest.TestCase):
    """Creature traits from the translator table (translate.py, family
    wh40krp_trait), applied by card_traits."""

    def card(self, fighter):
        return c.creature_card(c.blocks()[c.creature_names()[fighter]])[0]

    def test_size_flyer_and_immunities(self):
        lictor = self.card("lictor-2-40k")
        # Size (Hulking) is +10 to hit: AC -2. The second Size the block
        # prints (Enormous) is not applied.
        self.assertEqual(lictor["abilities"]["Size (Hulking)"]["effects"][0]["value"], -2)
        self.assertNotIn("Size (Enormous)", lictor["abilities"])
        # Tyranid: immune to pinning, poison, disease, mind-affecting powers.
        self.assertLessEqual({"pinning", "poison", "disease", "mind_affecting"},
                             set(lictor["effect_immunities"]))
        self.assertEqual(lictor["fear"], 3)
        flyer = next(k for k in self.card("avian-beast-40k")["abilities"] if k.startswith("Flyer"))
        self.assertTrue(flyer)

    def test_machine_and_from_beyond(self):
        cards = [self.card(n) for n in c.creature_names() if n.endswith("-40k")]
        machine = [k for k in cards if (k.get("resistance") or {}).get("fire")]
        beyond = [k for k in cards if "fear" in k.get("effect_immunities", [])]
        self.assertGreater(len(machine), 30)
        self.assertGreater(len(beyond), 100)

    def test_trait_number(self):
        self.assertEqual(c.trait_number("Hulking"), 5)
        self.assertEqual(c.trait_number("1d5+3"), 6)
        self.assertEqual(c.trait_number("100 meters"), 100)
        self.assertIsNone(c.trait_number("Lurk"))


class ConverterTraits(unittest.TestCase):
    """Traits creature_card applies itself: Natural Weapons, Multiple Arms,
    Strange Physiology; and Regeneration's start-of-turn test."""

    def card(self, fighter):
        return c.creature_card(c.blocks()[c.creature_names()[fighter]])[0]

    def test_natural_weapons_neither_parry_nor_escape_primitive(self):
        squig = self.card("attack-squig-2-40k")
        natural = [e for r in squig["abilities"].values() for e in r["effects"]
                   if e.get("power_category") == "natural"]
        self.assertTrue(natural and all(e.get("primitive") for e in natural))
        # Only natural melee weapons: the creature defends with its Dodge.
        self.assertEqual(squig["defense"], squig["dodge"])

    def test_multiple_arms_and_strange_physiology(self):
        lictor = self.card("lictor-2-40k")
        # Deathwatch: one more attack than Lightning Attack's three.
        self.assertEqual(lictor["abilities"]["Scything Talons"]["effects"][0]["offsets"], [0, 0, 0, 0])
        strange = [n for n in c.creature_names() if n.endswith("-40k")
                   and "critical_damage" not in self.card(n)]
        self.assertGreater(len(strange), 20)

    def test_regeneration_heals_on_a_toughness_test(self):
        rule = self.card("carnifex-40k")["abilities"]["Regeneration (5)"]
        self.assertEqual(rule["time"], "start")
        self.assertEqual(rule["effects"][0]["effects"], [{"op": "heal", "value": 10}])


class ChargeAndGrapple(unittest.TestCase):
    """Brutal Charge (charge_damage on the charge attack, and the fighter
    charges when it can) and Sturdy (grapple_defense)."""

    def test_brutal_charge_adds_its_damage_to_the_charge(self):
        bloodletter = c.creature_card(c.blocks()[c.creature_names()["bloodletter-2-40k"]])[0]
        rule = next(v for k, v in bloodletter["abilities"].items() if k.startswith("Brutal Charge"))
        self.assertEqual(rule["effects"][0]["stat"], "charge_damage")
        log = ""
        for seed in range(1, 6):
            log = run_fight(["--python", "bloodletter-2-40k", "space-marine-40k", "--seed", str(seed),
                             "--gap", "40"])
            if "charges" in log:
                break
        self.assertIn("Bloodletter charges Space Marine", log)

    def test_sturdy_resists_grapples(self):
        import abilities
        self.assertIn("grapple_defense", abilities.MODS)
        servitor = c.creature_card(c.blocks()[c.creature_names()["battle-servitor-40k"]])[0]
        self.assertEqual(servitor["abilities"]["Sturdy"]["effects"][0]["value"], 4)


class Fear(unittest.TestCase):
    """40K Fear (n): a Willpower Test at 0/-10/-20/-30 and the Shock Table
    (reference/wh40k_shock_table.json); the Battle-Brother's -10 per degree."""

    def card(self, name):
        return c.creature_card(c.blocks()[c.creature_names()[name]])[0]

    def test_fear_rating_from_each_printed_form(self):
        self.assertEqual(self.card("genestealer-40k")["fear"], 2)    # Fear 2 (Frightening)
        self.assertEqual(self.card("lictor-2-40k")["fear"], 3)       # Fear 3 (Horrifying)
        self.assertEqual(self.card("bloodthirster-40k")["fear"], 4)  # Fear (4)
        self.assertNotIn("fear", self.card("imperial-guardsman-40k"))

    def test_shock_table_covers_every_roll(self):
        import abilities
        rows = abilities.shock_table()
        for roll in range(1, 400):
            self.assertEqual(sum(r["min"] <= roll <= r["max"] for r in rows), 1, roll)

    def test_failed_fear_test_rolls_the_shock_table(self):
        log = ""
        for seed in range(1, 12):
            log = run_fight(["--python", "genestealer-40k", "imperial-guardsman-40k", "--seed", str(seed)])
            if "Shock Table" in log:
                break
        self.assertIn("tests WP (fear)", log)
        self.assertRegex(log, r"rolls \d+ on the Shock Table: ")

    def test_a_creature_without_characteristics_saves(self):
        log = run_fight(["--python", "genestealer-40k", "owlbear", "--seed", "1", "--gap", "60"])
        self.assertIn("takes the WP (fear) test as its will save", log)

    def test_warp_instability_banishes_a_daemon_that_cannot_strike_back(self):
        self.assertEqual(self.card("plaguebearer-40k")["warp_instability"], {"dice": "1d5"})  # Black Crusade
        self.assertEqual(self.card("daemonette-2-40k")["warp_instability"], {"dice": "1"})
        self.assertNotIn("warp_instability", self.card("imperial-guardsman-40k"))
        log = run_fight(["--python", "plaguebearer-40k", "grey-knight-space-marine-40k", "--seed", "6", "--gap", "90"])
        self.assertIn("Plaguebearer tests WP (warp_instability)", log)
        self.assertIn("casts it back into the warp", log)
        self.assertIn("Winner: Grey Knight Space Marine", log)

    def test_stuff_of_nightmares_takes_only_a_killing_critical(self):
        wraith = self.card("blood-wraith-40k")
        self.assertIs(wraith["stuff_of_nightmares"], True)
        self.assertLessEqual({"poison", "disease"}, set(wraith["effect_immunities"]))
        log = run_fight(["--python", "blood-wraith-40k", "space-marine-40k", "--seed", "3"])
        self.assertIn("Leg jerked painfully backwards: 1 Fatigue. (ignored: The Stuff of Nightmares)", log)
        self.assertNotIn("Blood Wraith gains", log)
        self.assertIn("Blood Wraith dies of Critical Damage", log)

    def test_a_force_weapon_lifts_the_stuff_of_nightmares(self):
        log = run_fight(["--python", "grey-knight-space-marine-40k", "blood-wraith-40k", "--seed", "1"])
        self.assertIn("Blood Wraith takes Critical Damage 3 (rending, leg): Length of flesh ripped from leg: "
                      "1 Fatigue, Blood Loss.\n", log)

    def test_a_bestial_creature_flees_when_hurt(self):
        self.assertIs(self.card("attack-squig-40k")["bestial"], True)
        log = run_fight(["--python", "attack-squig-40k", "space-marine-40k", "--seed", "3"])
        self.assertIn("Attack Squig tests WP (bestial) 10 vs 28: succeeds", log)
        self.assertIn("Attack Squig tests WP (bestial) 47 vs 28: fails\n"
                      "Round 3, Space Marine: Attack Squig flees the fight", log)
        self.assertIn("Winner: Space Marine", log)

    def test_daemonic_presence_reads_each_block(self):
        self.assertEqual(self.card("bloodletter-2-40k")["daemonic_presence"],
                         dict(range_ft=33, modifier=-10, tests=["wp"], enemies=True))
        self.assertEqual(self.card("bloodthirster-2-40k")["daemonic_presence"]["modifier"], -20)
        self.assertEqual(self.card("rakasya-40k")["daemonic_presence"]["range_ft"], 328)
        self.assertIsNone(self.card("sadu-sen-daemon-40k")["daemonic_presence"]["range_ft"])

    def test_footnotes_in_the_traits_line_give_their_traits(self):
        # "The Stuff of Nightmares. Daemonic Presence: All enemies within 20
        # metres ..." (Black Crusade core, Great Unclean One).
        guo = self.card("great-unclean-one-40k")
        self.assertIs(guo["stuff_of_nightmares"], True)
        self.assertEqual(guo["daemonic_presence"]["tests"], ["wp", "t"])
        self.assertIn("special rules not applied: Touched By Nurgle", guo["omitted"])

    def test_daemonic_presence_within_its_radius(self):
        near = run_fight(["--python", "bloodletter-2-40k", "imperial-guardsman-40k", "--seed", "2", "--gap", "20"])
        self.assertIn("Imperial Guardsman tests WP (fear) 67 vs 5 (Daemonic Presence -10): fails", near)
        far = run_fight(["--python", "bloodletter-2-40k", "imperial-guardsman-40k", "--seed", "2", "--gap", "40"])
        self.assertIn("Imperial Guardsman tests WP (fear) 67 vs 15: fails", far)

    def test_touched_by_the_fates_gives_fate_points(self):
        self.assertEqual(self.card("bloodthirster-40k")["fate"], 3)
        self.assertEqual(self.card("vaiuri-m-atua-40k")["fate"], 6)
        # Run into another talent: "Unshakeable Faith. Touched by the Fates
        # (2 Fate Points), Pure Faith, ...".
        card = self.card("legatine-sister-vespasia-40k")
        self.assertEqual(card["fate"], 2)
        self.assertFalse([o for o in card["omitted"] if "Touched" in o])
        log = run_fight(["--python", "legatine-sister-vespasia-40k", "vs", "bloodletter-2-40k", "--seed", "5"])
        self.assertIn("(re-rolled 38, fate): succeeds", log)

    def test_heavy_weapons_are_braced_unless_auto_stabilised(self):
        main = lambda n: {k: v.get("full_round", False) for k, v in self.card(n)["abilities"].items()}
        self.assertTrue(main("mekboy-40k")["Rokkit launcha"])
        # Auto-Stabilised: always counts as braced.
        self.assertFalse(main("destroyer-40k")["Heavy Gauss Cannon"])
        # A burst is a Full Action in Deathwatch, a Half Action in Black Crusade.
        self.assertTrue(main("redemption-servitor-40k")["Techxorcism Cannon and Plasma Cutters"])
        self.assertFalse(main("soul-grinder-40k")["Mawcannon spittle fire"])

    def test_toxic_trait_by_line(self):
        # Dark Heresy: a natural-weapon hit tests Toughness; 1d10 past armour, not TB.
        claws = self.card("lictor-40k")["abilities"]["Ripping claws"]["effects"][0]
        self.assertEqual(claws["toxic"], dict(per_point=0, scale=2, value="2d10", on_hit=True, soak="tb"))
        log = run_fight(["--python", "lictor-40k", "vs", "space-marine-40k", "--seed", "1"])
        self.assertIn("Space Marine tests T (toxic) 93 vs 55: fails\n"
                      "Round 1, Lictor: Lictor → Space Marine: impact hit 10 to the body, Pen 0; armour 0, DR 8", log)
        # Black Crusade Toxic (2): whoever damages it tests at -20.
        self.assertEqual(self.card("shade-mauler-40k")["toxic_retaliation"], dict(modifier=-20, value="2d10"))
        log = run_fight(["--python", "shade-mauler-40k", "vs", "space-marine-40k", "--seed", "1"])
        self.assertIn("Round 1, Space Marine: Space Marine tests T (toxic) 85 vs 15: fails", log)

    def test_synapse_and_instinctive_behaviour(self):
        self.assertEqual(self.card("zoanthrope-40k")["synapse"], dict(range_ft=197))
        self.assertEqual(self.card("ravener-40k")["instinct"], "feed")
        self.assertEqual(self.card("termagant-40k")["instinct"], "lurk")
        alone = run_fight(["--python", "ravener-40k", "vs", "space-marine-40k", "--seed", "1"])
        self.assertIn("Round 1, Ravener: Ravener is Frenzied (Instinctive Behaviour: Feed)", alone)
        led = run_fight(["--python", "ravener-40k", "zoanthrope-40k", "vs", "space-marine-40k", "--seed", "1"])
        self.assertNotIn("Frenzied", led)
        lurk = run_fight(["--python", "termagant-40k", "vs", "space-marine-40k", "--seed", "1"])
        self.assertIn("Round 1, Termagant: Termagant flees for shelter (Instinctive Behaviour: Lurk)", lurk)
        # Synapse: a Fearless Tyranid.
        fear = run_fight(["--python", "termagant-40k", "zoanthrope-40k", "vs", "bloodletter-2-40k",
                          "--seed", "1", "--gap", "300"])
        self.assertIn("Round 1, Termagant: Termagant tests WP (fear): passes unrolled", fear)

    def test_phase(self):
        import fight
        mandrake = self.card("mandrake-40k")
        self.assertEqual((mandrake["incorporeal"], mandrake["hover_ceiling"]), ("phase", 7))   # Black Crusade
        self.assertEqual(self.card("khymera-40k")["incorporeal"], "phase")
        self.assertTrue(self.card("bloodletter-2-40k")["warp_creature"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fight.main(["--python", "mandrake-40k", "vs", "space-marine-40k", "--seed", "1"])
        log = out.getvalue()
        for line in ("Round 1, Space Marine: Space Marine's blow passes through the insubstantial Mandrake",
                     "Round 1, Mandrake: Mandrake turns solid (Phase, a Half Action)",
                     "Round 2, Mandrake: Mandrake turns insubstantial (Phase, a Half Action)"):
            self.assertIn(line, log)
        # A daemon hurts the insubstantial: no blow passes through.
        state, _ = fight.build(["bloodletter-2-40k"], ["khymera-40k"], 2)
        state.update(order=[0, 1])
        self.assertFalse(state["units"][1].get("solid"))
        ref = r.step(copy.deepcopy(state), {})
        self.assertFalse([e for e in ref[1]["events"] if "passes_through" in e])
        self.assertTrue([e for e in ref[1]["events"] if e.get("attacker") == "Bloodletter" and e.get("damage_dealt")])
        state, _ = fight.build(["space-marine-40k"], ["mandrake-40k"], 1)
        state.update(order=[0, 1])
        ref = r.step(copy.deepcopy(state), {"main": "Astartes Combat Knife"})
        self.assertIn("insubstantial target", [e.get("passes_through") for e in ref[1]["events"]])
        if NATIVE:
            os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
            self.assertEqual(bridge.default_step(copy.deepcopy(state), {"main": "Astartes Combat Knife"}), ref)

    def test_incorporeal_attacks_hurt_the_solid(self):
        # Owner ruling 2026-12-21: an always-incorporeal creature's printed
        # attacks hurt solid targets; mundane blows pass through it.
        import fight
        reaper = self.card("the-alley-reaper-40k")
        self.assertEqual(reaper["incorporeal"], "always")
        self.assertTrue(reaper["abilities"]["Huge industrial shears"]["effects"][0]["material"])
        state, _ = fight.build(["the-alley-reaper-40k"], ["imperial-guardsman-40k"], 1)
        state.update(order=[0, 1])
        ref = r.step(copy.deepcopy(state), {"main": "Huge industrial shears"})
        self.assertFalse([e for e in ref[1]["events"] if "passes_through" in e])
        state, _ = fight.build(["imperial-guardsman-40k"], ["the-alley-reaper-40k"], 1)
        state.update(order=[0, 1])
        ref = r.step(copy.deepcopy(state), {})
        hits = [e for e in ref[1]["events"] if e.get("attacker") == "Imperial Guardsman"]
        self.assertTrue(all(not e.get("damage_dealt") for e in hits))
        if NATIVE:
            os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
            self.assertEqual(bridge.default_step(copy.deepcopy(state), {}), ref)

    def test_warp_weapon_ignores_armour(self):
        import fight
        claws = [e for r in self.card("bloodletter-2-40k")["abilities"].values() for e in r["effects"]
                 if e.get("op") == "profile" and e.get("ignore_armour") == "mundane"]
        self.assertTrue(claws)
        state, _ = fight.build(["bloodletter-2-40k"], ["space-marine-40k"], 1)
        state.update(order=[0, 1])
        ref = r.step(copy.deepcopy(state), {})
        hits = [e["armour"] for e in ref[1]["events"] if e.get("attacker") == "Bloodletter" and e.get("armour")]
        self.assertTrue(hits and all(a["points"] == 0 and a["armour_bypassed"] for a in hits))
        if NATIVE:
            os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
            self.assertEqual(bridge.default_step(copy.deepcopy(state), {}), ref)

    def test_blind_costs_weapon_skill_and_parry(self):
        import fight
        state, _ = fight.build(["space-marine-40k"], ["tyrant-guard-40k"], 1)
        self.assertIn("Blind", self.card("tyrant-guard-40k")["abilities"])
        seeing = copy.deepcopy(state)
        seeing["units"][1]["mods"] = [m for m in seeing["units"][1]["mods"] if m["stat"] != "blinded"]
        notes, to_hit = [], []
        for s in (state, seeing):
            s = copy.deepcopy(s)
            s.update(order=[0, 1])
            ref = r.step(copy.deepcopy(s), {"main": "Astartes Combat Knife"})
            notes += [e["defense_note"] for e in ref[1]["events"] if "defense_note" in e]
            if NATIVE:
                os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
                self.assertEqual(bridge.default_step(copy.deepcopy(s), {"main": "Astartes Combat Knife"}), ref)
            s.update(order=[1, 0])
            ref = r.step(copy.deepcopy(s), {})
            to_hit += [e["to_hit_mod"] for e in ref[1]["events"] if e.get("attacker") == "Tyrant Guard"][:1]
            if NATIVE:
                self.assertEqual(bridge.default_step(copy.deepcopy(s), {}), ref)
        # Parry 10 less 3 ties the Dodge of 7; -30 Weapon Skill is -6 to hit.
        self.assertEqual(notes, ["Dodge 7 (2+3+2) vs target 7 -> DEFENDED",
                                 "Parry 7 (2+3+2) vs target 10 -> DEFENDED"])
        self.assertEqual(to_hit, [10, 16])
        for name in ("voltrasse-40k", "beast-of-solomon-40k"):     # their own rules cancel it
            card = self.card(name)
            self.assertNotIn("Blind", card["abilities"])
            self.assertTrue([o for o in card["omitted"] if "cancels the Blind penalties" in o])

    def test_armoury_primitive_caps_each_damage_die(self):
        from scripts.importers import translated
        rule, _ = c.compile_weapon("Crossbow", characteristic=40, book="Only War — Core Rulebook")
        self.assertEqual(rule["effects"][0]["die_cap"], 7)
        rule, _ = c.compile_weapon("Armoured Gauntlet", characteristic=40, book="Black Crusade — Core Rulebook",
                                   strength_bonus=4)
        self.assertEqual(rule["effects"][0]["die_cap"], 6)
        catalog = json.loads((ROOT / "scripts/importers/data/translated/40k-weapons-batch1.json")
                             .read_text(encoding="utf8"))
        bow = catalog["wh40krp_weapon|Black Crusade — Core Rulebook|Crossbow"]
        self.assertEqual(translated.weapon_rule(bow, attack=5, strength_bonus=2)["effects"][0]["die_cap"], 7)
        self.assertFalse([o for o in bow["omitted"] if "die cap" in o])

    def test_primitive_caps_each_damage_die(self):
        import fight
        claw = self.card("daemonette-40k")["abilities"]["Pincer Claw"]["effects"][0]   # Natural Weapons
        self.assertEqual(claw["die_cap"], 7)
        barb = self.card("mutant-devotee-40k")["abilities"]["Venamous Barb"]["effects"][0]
        self.assertEqual(barb["die_cap"], 8)                    # "Primitive [8] Toxic", its own X
        self.assertNotIn("die_cap", self.card("bloodthirster-40k")["abilities"]["Axe of Khorne"]["effects"][0])
        seen = []
        for seed in range(1, 21):
            state, _ = fight.build(["daemonette-40k"], ["imperial-guardsman-40k"], seed)
            state.update(order=[0, 1])
            ref = r.step(copy.deepcopy(state), {"main": "Pincer Claw"})
            seen += [d for e in ref[1]["events"] if e.get("attacker") == "Daemonette" for d in e.get("dmg_rolls", [])]
            if NATIVE and seed <= 3:
                os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
                self.assertEqual(bridge.default_step(copy.deepcopy(state), {"main": "Pincer Claw"}), ref)
        self.assertTrue(seen and max(seen) == 7)

    def test_multiple_arms_with_two_weapon_wielder(self):
        def pairs(name):
            return {k: (v.get("full_round"), [(e["accuracy"], len(e.get("offsets", [0]))) for e in v["effects"]])
                    for k, v in self.card(name)["abilities"].items() if len(v["effects"]) > 1}
        # Black Crusade: a Half Action; four Lightning Attacks (Ambidextrous: -10 each).
        self.assertEqual(pairs("cackling-abomination-40k"),
                         {"Spindle Claws with both hands and 2 more arms": (None, [(12, 3)] * 4)})
        # No Ambidextrous: every attack after the first takes the secondary hand's -20 more.
        self.assertEqual(pairs("haemodryad-40k")["Thorns and branches with both hands and 2 more arms"],
                         (None, [(5, 3)] + [(1, 3)] * 3))
        # Six arms: three more; no Two-Weapon Wielder, no extra attacks.
        self.assertIn("Claws and Whip Coils and 3 more arms", pairs("canoptek-wraith-40k"))
        self.assertEqual(pairs("keeper-of-secrets-40k"), {})
        # A reaction (Furious Assault, Counter Attack) is never the second weapon.
        self.assertFalse([k for k in pairs("defiler-40k") if "Furious Assault" in k])
        log = run_fight(["--python", "cackling-abomination-40k", "vs", "space-marine-40k", "--seed", "1"])
        self.assertIn("Cackling Abomination uses Spindle Claws with both hands and 2 more arms (main action)", log)

    def test_mechanicus_respirator_against_airborne_toxins(self):
        import fight
        grenade = self.card("svartling-warrior-40k")["abilities"]["Dust grenades"]["effects"][0]
        self.assertTrue(grenade["toxic"]["airborne"])                       # Smoke + Toxic
        state, _ = fight.build(["svartling-warrior-40k"], ["magos-benezek-40k"], 1)
        state.update(order=[0, 1])
        plan = {"main": "Dust grenades"}
        ref = r.step(copy.deepcopy(state), plan)
        test = next(e for e in ref[1]["events"] if e.get("kind") == "toxic")
        self.assertEqual((test["modifier"], test["gas_protection"], test["target_number"]), (-20, 20, 43))
        if NATIVE:
            os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
            self.assertEqual(bridge.default_step(copy.deepcopy(state), plan), ref)

    def test_daemon_engine(self):
        card = self.card("defiler-40k")
        self.assertEqual(card["daemonic_toughness"]["bonus"], 6)
        self.assertTrue(card["stuff_of_nightmares"])
        self.assertTrue({"fear", "pinning", "stun", "poison"} <= set(card["effect_immunities"]))
        self.assertIn("Daemon Engine (7): the printed Total TB holds 6 of it", self.card("decimator-40k")["omitted"])
        log = run_fight(["--python", "defiler-40k", "vs", "bloodthirster-40k", "--seed", "1"])
        self.assertIn("armour 0 (Warp Weapon), DR 6; ignores 6 Daemonic toughness; 87 damage (Defiler 173 HP)", log)

    def test_power_through_pain(self):
        self.assertEqual(self.card("wych-2-40k")["power_through_pain"], dict(range_ft=13))   # PerB 4 m
        self.assertTrue(self.card("bloodletter-2-40k")["non_living"])                       # Daemonic
        log = run_fight(["--python", "wych-2-40k", "kabalite-warrior-2-40k", "vs", "imperial-guardsman-40k",
                         "imperial-guardsman-40k", "--seed", "1"])
        self.assertIn("Round 2, Wych: Wych feeds on the pain: Pain Token 1 of 8\n"
                      "Round 2, Wych: Kabalite Warrior feeds on the pain: Pain Token 1 of 8", log)
        log = run_fight(["--python", "wych-2-40k", "kabalite-warrior-2-40k", "hellion-2-40k", "vs"]
                        + ["imperial-guardsman-40k"] * 4 + ["--seed", "2"])
        self.assertIn("Round 9, Kabalite Warrior: Wych spends 8 Pain Tokens on a Fate Point", log)

    def test_mob_rule_counts_the_mob(self):
        self.assertEqual(self.card("ork-boy-2-40k")["mob_rule"], dict(kin="ork", range_ft=33, bonus=10))
        self.assertEqual(self.card("gretchin-40k")["mob_rule"]["kin"], "gretchin")
        log = run_fight(["--python", "ork-boy-2-40k", "ork-boy-2-40k", "ork-boy-2-40k", "vs", "bloodletter-2-40k",
                         "--seed", "1", "--gap", "30"])
        self.assertIn("Ork Boy 3 tests WP (fear) 38 vs 25 (Daemonic Presence -10) (Mob Rule +20): fails", log)
        self.assertIn("Ork Boy tests WP (fear) 8 vs 25 (Daemonic Presence -10) (Mob Rule +20): succeeds", log)

    def test_shock_rows_follow_the_book(self):
        import abilities
        rows = {r["min"]: r for r in abilities.shock_table()}
        # 81-100: prevented from fleeing, Half Actions only at -20.
        self.assertEqual((rows[81]["half_actions"], rows[81]["penalty"]["value"]), ("snap", -20))
        self.assertNotIn("no_actions", rows[81])

    def test_snapping_out_acts_that_turn(self):
        import re
        for seed in range(15, 25):
            log = run_fight(["--python", "genestealer-40k", "imperial-guardsman-40k", "--seed", str(seed),
                             "--gap", "30"])
            m = re.search(r"Round (\d+), Imperial Guardsman: Imperial Guardsman tests WP \(snap_out\)[^\n]*succeeds\n"
                          r"((?:Round \1, Imperial Guardsman: [^\n]*\n)*)", log)
            if m:
                self.assertRegex(m[2], r"uses |moves ")
                return
        self.fail("no snap-out passed in seeds 15-24")

    def test_a_wild_attacker_strikes_its_own_side(self):
        log = run_fight(["--python", "imperial-guardsman-40k", "imperial-guardsman-40k", "vs",
                         "lictor-2-40k", "--seed", "7", "--gap", "60"])
        self.assertIn("attacks the nearest creature of either side", log)
        self.assertRegex(log, r"Imperial Guardsman 2 → Imperial Guardsman: attack|"
                              r"Imperial Guardsman → Imperial Guardsman 2: attack")

    def test_battle_brother_takes_a_penalty_not_a_test(self):
        self.assertIs(self.card("watch-captain-andar-scarion-40k")["battle_brother"], True)
        log = run_fight(["--python", "watch-captain-andar-scarion-40k", "genestealer-40k", "--seed", "1"])
        self.assertIn("Watch Captain Andar Scarion faces Fear 2: -20 on Willpower tests", log)
        self.assertNotIn("Scarion tests WP (fear)", log)


class Daemonic(unittest.TestCase):
    """Daemonic: the added Toughness Bonus from each line's form, immunity to
    poison and disease, and force/holy weapons marked to ignore it."""

    def card(self, name):
        return c.creature_card(c.blocks()[c.creature_names()[name]])[0]

    def by_book(self, book, name):
        b = c.blocks()
        entry = next(e for e in b.values() if e["book"] == book and e["name"] == name)
        return c.creature_card(entry)[0]

    def test_bare_daemonic_doubles_the_toughness_bonus(self):
        # Mark of the Xenos prints the Lord of Change's T 65 as '(12)'.
        card = self.by_book("Deathwatch: Mark of the Xenos", "Lord Of Change")
        self.assertEqual(card["daemonic_toughness"]["bonus"], 6)

    def test_daemonic_stacks_on_unnatural_toughness(self):
        # Unnatural Toughness (x2) and Daemonic: x3 (DW core Unnatural
        # Characteristic stacking), TB 4 + 4 + 4.
        card = self.by_book("Deathwatch: Mark of the Xenos", "Possessed Chaos Marine")
        self.assertEqual(card["unnatural_toughness"]["bonus"], 4)
        self.assertEqual(card["daemonic_toughness"]["bonus"], 4)

    def test_printed_daemonic_tb_and_only_war_rank(self):
        self.assertEqual(self.by_book("Deathwatch: Mark of the Xenos", "Bloodletter")
                         ["daemonic_toughness"]["bonus"], 4)                  # Daemonic (TB 8), T 45
        self.assertEqual(self.by_book("Only War: Enemies of the Imperium", "Reaver")
                         ["daemonic_toughness"]["bonus"], 2)                  # Daemonic (2)

    def test_force_weapon_ignores_daemonic_toughness(self):
        knight = self.card("grey-knight-space-marine-40k")
        sword = next(v for k, v in knight["abilities"].items() if k.startswith("Nemesis Force Sword"))
        self.assertIs(sword["effects"][0]["daemonic_bane"], True)
        log = ""
        for seed in range(2, 10):
            log = run_fight(["--python", "grey-knight-space-marine-40k", "bloodletter-40k", "--seed", str(seed)])
            if "Daemonic toughness" in log:
                break
        self.assertIn("ignores 4 Daemonic toughness", log)

    def test_fear_five_counts(self):
        import abilities
        self.assertEqual(self.card("hierophant-40k")["fear"], 5)
        # The Jericho Reach: the Hierophant imposes -50.
        self.assertEqual([abilities.fear_modifier(n) for n in range(1, 6)], [0, -10, -20, -30, -50])

    def test_daemonic_on_unnatural_toughness_by_line(self):
        # Dark Heresy doubles the whole TB; a printed Daemonic (TB 12) with
        # Unnatural Toughness (x2) is the Daemonic doubling of TB 6.
        rakasya = self.by_book("Dark Heresy: Disciples of the Dark Gods", "Rakasya")
        self.assertEqual(rakasya["daemonic_toughness"]["bonus"], 12)
        thirster = self.by_book("Deathwatch: Mark of the Xenos", "Bloodthirster")
        self.assertEqual(thirster["daemonic_toughness"]["bonus"], 6)
        self.assertNotIn("unnatural_toughness", thirster)

    def test_repaired_blocks_carry_their_traits(self):
        # Dark Heresy core daemons: the Traits line is in the repaired text.
        card = self.by_book("Dark Heresy: Core Rulebook", "Bloodletters")
        self.assertEqual(card["fear"], 3)
        self.assertEqual(card["daemonic_toughness"]["bonus"], 4)

    def test_immune_to_poison_and_disease(self):
        card = self.by_book("Deathwatch: Mark of the Xenos", "Bloodletter")
        self.assertTrue({"poison", "disease"} <= set(card["effect_immunities"]))


def run_fight(args):
    import contextlib
    import io
    import fight
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fight.main(args)
    return out.getvalue()
