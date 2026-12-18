"""GURPS 3e Codex rows converted to engine rules (scripts/importers/codex_gurps3e.py).

Runs from the committed tables. When the owner's private Codex export is on
this machine (CODEX_EXPORT, or the default private path), the sha256 receipts
and the stat-block parse are also checked against it.
"""

import copy
import json
import os
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import characters  # noqa: E402
import importers  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import codex_gurps3e as g  # noqa: E402
from importers.codex_gurps3e_lib import statblock  # noqa: E402
from importers.codex_gurps3e_lib import translate as t  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT",
                             ROOT.parent / "private" / "codex-build" / "engine_data.json"))
HAVE_EXPORT = EXPORT.is_file()


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted(kind=None):
    return [x for x in g.convert_codex()
            if x["status"] == "converted" and (kind is None or x["kind"] == kind)]


class Tables(unittest.TestCase):
    def test_tables_hold_numbers_and_receipts_only(self):
        creatures, rules = g.tables()
        self.assertEqual(len(creatures), 853)
        self.assertEqual(len(rules), 752 + 766)
        allowed = {"sha256", "page", "gap", "st", "dx", "iq", "ht", "hp", "move", "dodge", "pd",
                   "dr", "reach", "hp_from", "damage_from", "attacks", "filled_from_table",
                   "repair"}
        for k, e in creatures.items():
            self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$", k)
            self.assertLessEqual(set(e), allowed, k)
        for k, e in rules.items():
            self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$", k)
            self.assertLessEqual(set(e), {"sha256", "gap", "spell", "weapon", "casts", "defense",
                                          "armor", "heal", "params"}, k)
            self.assertTrue(("gap" in e) != bool({"spell", "weapon", "casts", "defense", "armor",
                                                  "heal"} & set(e)), k)

    @unittest.skipUnless(HAVE_EXPORT, "private Codex export not on this machine")
    def test_receipts_match_the_export(self):
        self.assertEqual(g.verify(EXPORT), [])

    @unittest.skipUnless(HAVE_EXPORT, "private Codex export not on this machine")
    def test_committed_tables_are_the_parser_output(self):
        import rule_sources
        creatures, rules = g.tables()
        repairs = g._source_repair.load(g.NAME)
        for row in rule_sources.exported(EXPORT):
            if row.get("fam") not in g.FAMILIES or not row.get("full"):
                continue
            k = g.key(row["fam"], row.get("book"), row["name"])
            build = g.creature_entry if row["fam"] == "gurps3e_creature" else g.rule_entry
            table = creatures if row["fam"] == "gurps3e_creature" else rules
            if "repair" in table[k] and k not in repairs:
                continue  # the private repair store is not on this machine
            args = (row, repairs.get(k)) if build is g.creature_entry else (row,)
            self.assertEqual(json.loads(json.dumps(build(*args))), table[k], k)


class StatBlock(unittest.TestCase):
    """The parser on constructed blocks in the two printed layouts."""

    def test_horizontal_layout(self):
        p = statblock.parse("Test Beast\n\nST: 20-26 Move/Dodge: 8/6 Size: 3\n\n"
                            "DX: 13 PD/DR: 2/3 Weight: 400 lbs.\n1Q: 4 Damage: ld+2 cut Origin: R\n\n"
                            "HT: 14/18-22 Reach: C, 1 Habitats: F\n")
        self.assertEqual((p["st"], p["dx"], p["ht"], p["hp"], p["dodge"], p["pd"], p["dr"]),
                         (20, 13, 14, 18, 6, 2, 3))
        self.assertEqual(p["attacks"], [dict(dice=1, adds=2, type="cut")])
        self.assertEqual(p["missing"], [])

    def test_vertical_layout_with_the_slash_read_as_one(self):
        p = statblock.parse("Test Flier\nST: 9\nSpeedIDodge: 1116\nSize: 1\nDX: 14\n"
                            "PDIDR: 312\nIQ: 4\nDamage: 2d-1 imp\nHT: 13150-60\nReach: C\n")
        self.assertEqual((p["move"], p["dodge"], p["pd"], p["dr"], p["ht"], p["hp"]),
                         (11, 6, 3, 2, 13, 50))

    def test_ambiguous_values_are_left_unread(self):
        self.assertIsNone(statblock.pair("1114", 30, 100000))  # 1/14 or 11/4
        self.assertEqual(statblock.pair("6118", 10, 100), (6, 18))

    def test_bare_ht_is_the_hit_points(self):
        p = statblock.parse("ST: 10 Move/Dodge: 7/6\nDX: 12 PD/DR: 1/1\nIQ: 5 Damage: 1d-1 cr\nHT: 12\n")
        self.assertEqual((p["ht"], p["hp"]), (12, 12))
        self.assertTrue(p["hp_from"].startswith("HT"))

    def test_damage_from_the_description_when_the_block_prints_none(self):
        p = statblock.parse("ST: 10 Move/Dodge: 7/6\nDX: 12 PD/DR: 1/1\nIQ: 5 Damage: *\nHT: 12\n"
                            "It bites for 2d-1 cutting damage.")
        self.assertEqual((p["attacks"], p["damage_from"]),
                         ([dict(dice=2, adds=-1, type="cut")], "description"))


class Conversion(unittest.TestCase):
    def test_counts(self):
        counts, gaps = g.summary(g.convert_codex())
        self.assertGreaterEqual(counts["gurps3e_creature"]["converted"], 600)
        self.assertGreaterEqual(counts["gurps3e_item"]["converted"], 30)
        self.assertGreaterEqual(counts["gurps3e_spell"]["converted"], 15)
        for x in g.convert_codex():
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_every_converted_rule_validates(self):
        for x in converted():
            for rule in x["rules"].values():
                with self.subTest(row=x["name"]):
                    g.validate_rule(rule)

    def test_creature_card(self):
        card = g.creature_card("Wolf", fused=g.FIXTURE, book="GURPS Bestiary (3e)")
        self.assertEqual((card["hp"], card["dr"], card["defense"], card["dodge"]), (38, 1, 8, 8))
        (rule,) = card["abilities"].values()
        self.assertEqual(rule["effects"], [dict(op="profile", accuracy=6, dice="1d6", bonus=-1,
                                                ability_terms=dict(attack="str", damage="str", halves=2))])
        # 7 Hit Dice x (d8 + 1 Constitution); a Medium bite is 1d6, Strength 8 is -1.
        self.assertEqual(card["native_hp"], 11)
        # Skill 14 is BAB +5 to +7 (hybrid-35e-conversion), less 1 for
        # Strength 8; DX 14 is Dex 18-19, so AC 14.
        self.assertEqual((card["bab"], card["hd"]), (7, 7))
        self.assertEqual((card["attributes"]["dex"], card["ac"], card["initiative"]), (18, 14, 4))

    def test_every_creature_card_compiles(self):
        tmp = ROOT / "tests" / "_g3_card.json"
        try:
            for name, book in sorted(set(g.creature_names().values()))[::7]:
                card = g.creature_card(name, fused=g.FIXTURE, book=book)
                card["reviewed"] = True
                tmp.write_text(json.dumps(card), encoding="utf8")
                with self.subTest(creature=name):
                    report = characters.compile_files([tmp])
                    self.assertTrue(report["ready"], report["errors"])
        finally:
            tmp.unlink(missing_ok=True)

    def test_resisted_spell(self):
        rules, rec = g.compile_spell("Agonize", skill=15)
        rule = rules["Agonize"]
        self.assertEqual(rule, dict(time="main", manual=True, fatigue=8, effects=[dict(
            op="quick_contest", target="other", skill=15, resist="ht",
            effects=[dict(op="mod", target="other", stat="skip", value=1, until="encounter",
                          group="g3.agonize.skip")])]))
        self.assertIn("critical failure (backfire)", rec["omitted"])
        rules, rec = g.compile_spell("Hinder", skill=13, energy=3)
        (qc,) = rules["Hinder"]["effects"]
        self.assertEqual((rules["Hinder"]["fatigue"], qc["resist"]), (3, "ht"))
        self.assertEqual(qc["effects"], [dict(op="mod", target="other", stat="dodge", value=-3,
                                              until="encounter", group="g3.hinder.dodge")])
        self.assertIn("Move reduced by 1 per point of energy (no Move modifier)", rec["omitted"])
        with self.assertRaises(ValueError):
            g.compile_spell("Hinder", skill=13, energy=5)

    def test_spells_scale_with_energy(self):
        rules, rec = g.compile_spell("Acid Jet", skill=14, energy=3, attack=4)
        rule = rules["Acid Jet"]
        self.assertEqual(rule["fatigue"], 3)
        check = rule["effects"][0]
        self.assertEqual((check["op"], check["skill"]), ("native_check", 14))
        self.assertEqual(check["effects"], [dict(op="profile", accuracy=4, dice="3d6", bonus=-3,
                                                 damage_kind="acid", ranged=True, max_range=9)])
        self.assertIn("knockback", rec["omitted"])
        with self.assertRaises(ValueError):
            g.compile_spell("Acid Jet", skill=14, energy=4)
        rules, _ = g.compile_spell("Reflexes", skill=12)
        self.assertEqual(rules["Reflexes"]["effects"][0]["effects"][0]["stat"], "defense")
        rules, _ = g.compile_spell("Major Healing", skill=13, energy=4)
        self.assertEqual(rules["Major Healing"]["effects"][0]["effects"], [dict(op="heal", value=8)])
        rules, _ = g.compile_spell("Shield", skill=13, level=3)
        rule = rules["Shield"]
        self.assertEqual((rule["fatigue"], rule["effects"][0]["effects"][0]["value"]), (6, 3))
        rules, rec = g.compile_item("Sun Staff", energy=3, attack=4)
        rule = rules["Sun Staff: Fireball"]
        self.assertEqual((rule["effects"][0]["skill"], rule["effects"][0]["effects"][0]["dice"]),
                         (16, "3d6"))

    def test_magic_weapon_adds_puissance_and_might(self):
        rules, rec = g.compile_item("Smiter", st=12, attack=6)
        self.assertEqual(rules["Smiter"]["effects"], [dict(op="profile", accuracy=6, dice="1d6",
                                                           bonus=6)])  # sw 1d+2, +1, +3
        rules, rec = g.compile_item("Titan", st=10, attack=6)
        self.assertEqual(rules["Titan"]["effects"][0]["dice"], "2d6")  # ST 15 sw 2d+1, +3, +3
        self.assertIn("Accuracy +3 to weapon skill (fold into attack)", rec["omitted"])

    def test_stated_damage_weapon_shield_and_staff(self):
        # Recovered-text Magic Items rows: damage stated as swing + adds, a
        # shield's PD, and an item casting a translated spell at a fixed skill.
        rules, rec = g.compile_item("Ogre Club", st=12, attack=6)
        self.assertEqual(rules["Ogre Club"]["effects"],
                         [dict(op="profile", accuracy=6, dice="1d6", bonus=6)])  # sw 1d+2, +4
        self.assertEqual(rec["base"], dict(stated="damage stated in the item text"))
        rules, _ = g.compile_item("Bishop's Smiter", st=12, attack=6, usage="Thrust")
        self.assertEqual(rules["Bishop's Smiter"]["effects"][0]["dice"], "1d6")
        self.assertEqual(rules["Bishop's Smiter"]["effects"][0]["bonus"], -2)  # thr 1d-1, -1
        rules, _ = g.compile_item("Assassin's Knives", st=10, attack=6)
        effect = rules["Assassin's Knives"]["effects"][0]
        self.assertEqual((effect["dice"], effect["bonus"], effect["ranged"]), ("1d6", 1, True))
        rules, rec = g.compile_item("Chainlash Shield")
        self.assertEqual(rules["Chainlash Shield"], dict(time="initial", effects=[dict(
            op="mod", stat="defense", value=3, until="encounter", group="g3.chainlash-shield.pd")]))
        self.assertEqual(rec["pd"], 3)
        rules, _ = g.compile_item("Kahlder's Staff", energy=2)
        rule = rules["Kahlder's Staff: Minor Healing"]
        self.assertEqual((rule["fatigue"], rule["effects"][0]["skill"]), (2, 16))
        self.assertEqual(rule["effects"][0]["effects"], [dict(op="heal", value=2)])

    def test_armor_spell_and_worn_armor_give_dr(self):
        # Armor: DR bonus = level at twice the level in fatigue (abilities DR_MOD).
        rules, _ = g.compile_spell("Armor", skill=13, level=3)
        rule = rules["Armor"]
        self.assertEqual(rule["fatigue"], 6)
        self.assertEqual(rule["effects"][0]["effects"], [dict(
            op="mod", stat="dr", value=3, until="encounter", group="g3.armor.dr")])
        rules, rec = g.compile_item("Fishscale Mail")
        self.assertEqual(rules["Fishscale Mail"], dict(time="initial", effects=[
            dict(op="mod", stat="defense", value=3, until="encounter",
                 group="g3.fishscale-mail.pd"),
            dict(op="mod", stat="dr", value=8, until="encounter", group="g3.fishscale-mail.dr")]))
        self.assertEqual((rec["pd"], rec["dr"]), (3, 8))
        rules, _ = g.compile_item("Shimmering Surcoat")
        self.assertEqual([e["stat"] for e in rules["Shimmering Surcoat"]["effects"]], ["dr"])

    def test_graded_armor_and_baton_stick(self):
        # Dragonhide: PD and DR by the source dragon's age (param grade).
        rules, rec = g.compile_item("Dragonhide")
        self.assertEqual((rec["grade"], rec["pd"], rec["dr"]), ("Hatchling", 1, 1))
        rules, rec = g.compile_item("Dragonhide", grade="Adult")
        self.assertEqual([(e["stat"], e["value"]) for e in rules["Dragonhide"]["effects"]],
                         [("defense", 4), ("dr", 6)])
        with self.assertRaises(ValueError):
            g.compile_item("Dragonhide", grade="Ancient")
        with self.assertRaises(ValueError):
            g.compile_item("Fishscale Mail", grade="Adult")
        # Mountebank's Stick: a baton (sw cr) with Puissance +2; ST 11 swings 1d+1.
        rules, rec = g.compile_item("Mountebank's Stick", st=11, attack=6)
        self.assertEqual(rules["Mountebank's Stick"]["effects"],
                         [dict(op="profile", accuracy=6, dice="1d6", bonus=3)])
        self.assertEqual((rec["base"]["name"], rec["puissance"]), ("Baton", 2))

    def test_batch1_verdicts(self):
        gap = lambda fam, book, name: g.codex_gap("gurps 3e", fam, book, name)  # noqa: E731
        self.assertEqual(gap("gurps3e_spell", "GURPS Magic (3e)", "Fear"),
                         "needs primitive: fright check")
        self.assertTrue(gap("gurps3e_spell", "GURPS Grimoire (3e)", "Cadence")
                        .startswith("source: no combat rule in the text ("))
        self.assertEqual(gap("gurps3e_item", "GURPS Magic Items 3 (3e)", "Hell Razor"),
                         "needs primitive: armor divisor (DR halved; base weapon varies)")

    def test_batch2_verdicts(self):
        gap = lambda fam, book, name: g.codex_gap("gurps 3e", fam, book, name)  # noqa: E731
        self.assertEqual(gap("gurps3e_spell", "GURPS Grimoire (3e)", "Slow Time"),
                         "needs primitive: time rate change in an area")
        self.assertEqual(gap("gurps3e_spell", "GURPS Magic (3e)", "Shapeshift Others"),
                         "needs primitive: alternate form")
        self.assertTrue(gap("gurps3e_spell", "GURPS Magic (3e)", "Odor")
                        .startswith("source: no combat rule in the text ("))
        self.assertTrue(gap("gurps3e_spell", "GURPS Grimoire (3e)", "Presence")
                        .startswith("source: reaction rolls only ("))

    def test_batch3_items(self):
        # Earthstaff: "+2 to normal staff damage" on a quarterstaff (sw cr).
        rules, rec = g.compile_item("Earthstaff", st=10)
        self.assertEqual(rules["Earthstaff"]["effects"][0]["bonus"], 4)  # sw 1d+2, +2
        self.assertEqual(rec["puissance"], 2)
        # Avalanche Sling: a stated 3d crushing missile out to 600 yards.
        rules, _ = g.compile_item("Avalanche Sling")
        eff = rules["Avalanche Sling"]["effects"][0]
        self.assertEqual((eff["dice"], eff["bonus"], eff["ranged"], eff["max_range"]),
                         ("3d6", 0, True, 1800))
        rules, rec = g.compile_item("Dwawen Mail")
        self.assertEqual([(e["stat"], e["value"]) for e in rules["Dwawen Mail"]["effects"]],
                         [("defense", 3), ("dr", 4)])
        gap = lambda fam, book, name: g.codex_gap("gurps 3e", fam, book, name)  # noqa: E731
        self.assertEqual(gap("gurps3e_item", "GURPS Magic Items 3 (3e)", "Endless Sixgun"),
                         "source: base firearm not in the GCS Basic Set records")
        self.assertTrue(gap("gurps3e_spell", "GURPS Grimoire (3e)", "Wizard Nose")
                        .startswith("source: no combat rule in the text ("))
        self.assertEqual(gap("gurps3e_spell", "GURPS Magic (3e)", "Weaken"),
                         "needs primitive: damage to objects (inanimate objects only)")

    def test_batch4_items(self):
        # Halitosis Tankard: "Swing+1 crushing damage" (sw 1d at ST 10).
        rules, rec = g.compile_item("Halitosis Tankard", st=10)
        eff = rules["Halitosis Tankard"]["effects"][0]
        self.assertEqual((eff["dice"], eff["bonus"]), ("1d6", 1))
        # Maelstrom: +3 to effective skill on a bastard sword, no damage bonus.
        _, rec = g.compile_item("Maelstrom", st=10)
        self.assertEqual(rec["puissance"], 0)
        self.assertIn("Accuracy +3 to weapon skill (fold into attack)", rec["omitted"])
        # Healing Grass heals 1d.
        rules, rec = g.compile_item("Healing Grass")
        self.assertEqual(rules["Healing Grass"]["effects"], [dict(op="heal", value="1d6")])
        gap = lambda name: g.codex_gap("gurps 3e", "gurps3e_item", "GURPS Magic Items 1 (3e)",  # noqa: E731
                                       name)
        self.assertTrue(gap("Goldbow").startswith("needs primitive: removal from the fight"))
        self.assertTrue(gap("Mapmaker").startswith("source: no combat rule in the text ("))

    def test_batch5_items(self):
        # Sirocco: thrusting broadsword, Puissance +3 and Accuracy +3.
        _, rec = g.compile_item("Sirocco", st=10)
        self.assertEqual(rec["puissance"], 3)
        self.assertIn("Accuracy +3 to weapon skill (fold into attack)", rec["omitted"])
        # Throne of Influence: PD 3, DR 20 for whoever sits in it.
        rules, _ = g.compile_item("Throne of Influence")
        effs = rules["Throne of Influence"]["effects"]
        self.assertEqual([(e["stat"], e["value"]) for e in effs], [("defense", 3), ("dr", 20)])
        gap = lambda name: g.codex_gap("gurps 3e", "gurps3e_item", "GURPS Magic Items 1 (3e)",  # noqa: E731
                                       name)
        self.assertTrue(gap("Penetrating Bow").startswith("needs primitive: armor divisor set by the archer's ST"))
        self.assertTrue(gap("Soul Orb").startswith("source: no combat rule in the text ("))

    def test_batch6_rows(self):
        # Visual Armor: an armorplast cuirass, PD 1, DR 8.
        rules, _ = g.compile_item("Visual Armor")
        effs = rules["Visual Armor"]["effects"]
        self.assertEqual([(e["stat"], e["value"]) for e in effs], [("defense", 1), ("dr", 8)])
        rules, _ = g.compile_item("Armor of the Grand Caliph")
        effs = rules["Armor of the Grand Caliph"]["effects"]
        self.assertEqual([(e["stat"], e["value"]) for e in effs], [("defense", 4), ("dr", 9)])
        spell = lambda name: g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Grimoire (3e)",  # noqa: E731
                                         name)
        self.assertTrue(spell("Resist Acid").startswith("needs primitive: granted damage-kind"))
        self.assertTrue(spell("Touch").startswith("source: no combat rule in the text ("))
        # A no-combat verdict holds no "; " (the non-combat converter splits on it).
        for gap in list(t.ITEM_GAPS.values()) + list(t.SPELL_GAPS.values()):
            if gap.startswith("source: no combat rule in the text ("):
                self.assertNotIn("; ", gap)

    def test_batch7_rows(self):
        # Worn protection with a stated PD and DR for the whole wearer.
        for name, pd, dr in (("Demon Armor", 5, 8), ("Equestrian Armor", 6, 12),
                             ("Nimble Plate", 4, 6), ("Strombolt’s Armor", 5, 12),
                             ("Wizardly Robe", 1, 6)):
            rules, receipt = g.compile_item(name)
            effs = rules[name]["effects"]
            self.assertEqual([(e["stat"], e["value"]) for e in effs], [("defense", pd), ("dr", dr)])
        _, receipt = g.compile_item("Demon Armor")
        self.assertTrue(any("GURPS attribute modifier" in o for o in receipt["omitted"]))
        self.assertTrue(t.item_gap("Superior Sledgehammer").startswith(
            "source: no combat rule in the text ("))
        self.assertEqual(t.item_gap("Sentry’s Helmet"),
                         "needs primitive: hit-location DR (head: DR 4)")
        self.assertTrue(t.item_gap("Nightwand").startswith("needs primitive: GURPS vision penalty"))

    def test_batch8_rows(self):
        def gap(name, book="GURPS Magic (3e)"):
            return g.codex_gap("gurps 3e", "gurps3e_spell", book, name)
        for name in ("Create Object", "Enchant", "Heat", "Lockmaster", "Limit"):
            self.assertTrue(gap(name).startswith("source: no combat rule in the text ("), name)
            self.assertNotIn("; ", gap(name))
        for name in ("Keen Ears", "Keen Eyes", "Keen Nose"):
            self.assertEqual(gap(name), "needs primitive: sense roll modifier")
        self.assertTrue(gap("Fortify").startswith("needs primitive: enchantment (item creation, "))
        self.assertTrue(gap("Lure", "GURPS Grimoire (3e)").startswith("needs primitive: forced movement toward a hex"))
        self.assertNotIn("HT roll", gap("Light Jet"))

    def test_gaps_are_named(self):
        with self.assertRaises(g.Unsupported) as ctx:
            g.compile_spell("Choke", skill=12)
        self.assertEqual(ctx.exception.tag, "needs primitive: suffocation")
        # Rows reviewed in wave 4 name what they still need.
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Magic (3e)", "Ward"),
                         "needs primitive: resistance by another spell's skill")
        # Resisted spells name what they need beyond the quick contest.
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Magic (3e)", "Stun"),
                         "needs primitive: GURPS stun (a roll each turn to recover)")
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Magic (3e)", "Sleep"),
                         "needs primitive: helplessness that ends when the subject is struck")
        for family, book, name in g.codex_rows():
            gap = g.codex_gap("gurps 3e", family, book, name) or ""
            self.assertNotIn("quick contest", gap)
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Grimoire (3e)", "Concussion"),
                         "needs primitive: thrown missile with an area burst")
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_item", "GURPS Magic Items 2 (3e)",
                                     "Medusa Helm"), "needs primitive: hit-location DR (head)")
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Magic (3e)", "Wisdom"),
                         "needs primitive: GURPS attribute modifier (IQ; no approved conversion to "
                         "the d20 ability-score modifier)")

    def test_plugin_contract(self):
        self.assertTrue(g.codex_converted("gurps 3e", "gurps3e_creature", "GURPS Bestiary (3e)", "Wolf"))
        self.assertFalse(g.codex_converted("gurps4", "gurps3e_creature", "GURPS Bestiary (3e)", "Wolf"))
        self.assertFalse(g.codex_converted("35", "creature", None, "Wolf"))
        self.assertEqual(importers.status("gurps 3e", "gurps3e_creature", "GURPS Bestiary (3e)", "Wolf"),
                         ("codex_gurps3e_converted", None))

    def test_existing_converters_keep_their_rows(self):
        # No earlier converter makes a GURPS 3e row executable, and this one
        # answers for no other edition's rows.
        for module in importers.converters():
            if module.NAME == g.NAME:
                continue
            self.assertFalse(module.codex_converted("gurps 3e", "gurps3e_creature",
                                                    "GURPS Bestiary (3e)", "Wolf"), module.NAME)
        self.assertFalse(g.codex_converted("gurps4", "gurps_gear", None, "Broadsword"))

    def test_fight_sheet_hook(self):
        report, actor, notes = g.fight_sheet("wolf-g3")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(notes[0], g.FIXTURE_LABEL)
        self.assertIsNone(g.fight_sheet("no-such-creature-g3"))
        self.assertIn("aurochs-dino-g3", g.creature_names())


def same_turn(test, exe, state, plan):
    _, live = r.step(copy.deepcopy(state), plan)
    state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
    a, la = r.step(copy.deepcopy(state), plan)
    with bridge.native(exe, "replay"):
        b, lb = bridge.turn(copy.deepcopy(state), plan)
    test.assertEqual(dumps(la), dumps(lb))
    test.assertEqual(dumps(a), dumps(b))
    return la


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rows on the Python reference and the Rust kernel: identical
    logs and states for the same dice tape."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_spells_and_items_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_g3_wielder.json"
        kinds, shapes = Counter(), Counter()
        try:
            for x in converted("spell") + converted("item"):
                sheet = copy.deepcopy(base)
                (label, rule), = x["rules"].items()
                sheet["abilities"]["G3 " + label] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (x["name"], report["errors"]))
                # A blocking spell answers an attack on the holder: the
                # evoker acts first and the rule may fire in its before window
                # (tests/test_blocking_spell.py checks that it does).
                passive = rule["time"] in ("initial", "before")
                plan = {} if passive else {"main": "G3 " + label}
                for seed in range(3):
                    with self.subTest(row=x["name"], seed=seed):
                        state = r.start(
                            [copy.deepcopy(evoker), copy.deepcopy(report)],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True, dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [0, 1] if rule["time"] == "before" else [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        # A resisted spell reads the subject's resisting attribute.
                        state["sheets"][0]["card"]["native_attributes"] = dict(ht=11, iq=12)
                        log = same_turn(self, self.exe, state, plan)
                        if not passive:
                            # A multi-second spell starts its casting on the
                            # first turn (abilities.validate_seconds).
                            key = "casting" if rule.get("seconds") else "ability"
                            self.assertTrue(any(e.get(key) == plan["main"]
                                                for e in log["events"]))
                kinds[x["kind"]] += 1
                inner = rule["effects"][0]
                inner = inner["effects"][0] if inner["op"] == "native_check" else inner
                shapes[(rule["effects"][0]["op"], inner["op"], bool(inner.get("ranged")),
                        inner.get("damage_kind"))] += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(sum(kinds.values()), 45)
        self.assertEqual(set(kinds), {"spell", "item"})
        self.assertGreaterEqual(len(shapes), 8)

    def test_creature_cards_match_on_the_kernel(self):
        """Every third converted creature's first attack against the control
        hobgoblin, and a full exchange back."""
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        tmp = ROOT / "tests" / "_g3_creature.json"
        turns = 0
        try:
            for name, book in sorted(set(g.creature_names().values()))[::3]:
                card = g.creature_card(name, fused=g.FIXTURE, book=book)
                card["reviewed"] = True
                tmp.write_text(json.dumps(card), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (name, report["errors"]))
                label = next(iter(card["abilities"]))
                with self.subTest(creature=name, book=book):
                    state = r.start(
                        [report, copy.deepcopy(hob)],
                        [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                         dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                              standard=["Longsword"])],
                        0, scoped=True,
                    )
                    state["order"] = [0, 1]
                    state["units"][1]["native"]["hp"] = 200
                    log = same_turn(self, self.exe, state, {"main": label})
                    self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                    turns += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreater(turns, 200)


if __name__ == "__main__":
    unittest.main()
