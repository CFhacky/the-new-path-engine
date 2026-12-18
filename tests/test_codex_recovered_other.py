"""Codex rows with recovered text (scripts/importers/codex_recovered_other.py).

Runs from the committed table. When the owner's private Codex export is on
this machine (CODEX_EXPORT, or the default private path), the sha256 receipts
and the conversion itself are also checked against it; without it those tests
skip. The strings below are made up for the parsers, not taken from any book.
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import abilities  # noqa: E402
import characters  # noqa: E402
import importers  # noqa: E402
from importers import table_resolved  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import codex_recovered_other as c  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT",
                             ROOT.parent / "private" / "codex-build" / "engine_data.json"))
HAVE_EXPORT = EXPORT.is_file()
NO_EXPORT = "private Codex export not on this machine (set CODEX_EXPORT to check it)"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted(kind):
    return [(k, e) for k, e in sorted(c.table_cache().items())
            if e.get("kind") == kind and c.valid(k)]


class Table(unittest.TestCase):
    def test_counts(self):
        counts, _ = c.summary()
        rows = {f: counts[f]["rows"] for f in counts}
        self.assertEqual(rows, {"ad2e_monster": 96, "prestige_class": 145,
                                "terms_and_affixes": 143, "teatd_realm": 55,
                                "whfb_wargame": 73, "wh40k_wargame": 18})
        done = {f: counts[f]["converted"] for f in counts}
        self.assertGreaterEqual(done["ad2e_monster"], 67)
        self.assertGreaterEqual(done["whfb_wargame"], 55)
        # A 40K tabletop profile is not a conversion source (system-translator
        # source-protocols.md: FFG sourcebooks only): none is carded.
        self.assertEqual(done.get("wh40k_wargame", 0), 0)
        self.assertGreaterEqual(done["terms_and_affixes"], 7)
        self.assertGreaterEqual(done["prestige_class"], 135)
        self.assertEqual(done.get("teatd_realm", 0), 0)

    def test_table_holds_engine_values_and_receipts_only(self):
        allowed = {"edition", "sha256", "fields_sha256", "kind", "rule", "gap", "actor",
                   "intake", "fighter", "repair"}
        for key, e in c.table_cache().items():
            self.assertLessEqual(set(e), allowed, key)
            if e["sha256"] is None:
                # A row with no export text converts only from a hand reading
                # bound to the row's fields (repair_applies).
                self.assertTrue(key.startswith("prestige_class|"), key)
                self.assertTrue(e.get("rule") is None or e["repair"]["source"].startswith(c.HAND),
                                key)
            else:
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$", key)
            if "repair" in e:
                self.assertEqual(set(e["repair"]), {"sha256", "source"}, key)
                self.assertRegex(e["repair"]["sha256"], r"^[0-9a-f]{64}$", key)
            self.assertTrue(e.get("rule") or e.get("gap"), key)
            if e.get("rule") is None:
                self.assertTrue(e["gap"].startswith(("needs primitive:", "source:",
                                                     "setting lore:")), key)
        # Reviewed reasons: tagged, and one reason each (table_resolved splits on ";").
        for key, reviewed in c.hand_gaps().items():
            self.assertTrue(reviewed["gap"].startswith(("needs primitive:", "source:")), key)
            self.assertNotIn(";", reviewed["gap"], key)
        # The only free text a card carries is the fixture label and scope.
        for key, e in converted("creature"):
            for note in e["rule"]["notes"]:
                self.assertLess(len(note), 200, key)

    def test_rows_that_already_had_text_are_left_out(self):
        self.assertEqual(c._table()["shared_with_texted_rows"],
                         ["whfb_wargame|Armybook_8ed - Vampire Counts|Spirit Horde"])
        self.assertIsNone(c.codex_gap("whfb", "whfb_wargame", "Armybook_8ed - Vampire Counts",
                                      "Spirit Horde"))

    @unittest.skipUnless(HAVE_EXPORT, NO_EXPORT)
    def test_receipts_match_the_export(self):
        self.assertEqual(c.check(EXPORT), [])

    @unittest.skipUnless(HAVE_EXPORT, NO_EXPORT)
    def test_committed_table_is_the_converter_output(self):
        rows, _ = c.recovered_rows(EXPORT)
        rows += c.texted_rows(EXPORT) + c.blank_rows(EXPORT)
        names = c.context(EXPORT)
        table = c.table_cache()
        from importers import _source_repair

        repairs = _source_repair.load(c.NAME)
        for key, row in rows:
            want = {k: v for k, v in table[key].items() if k != "fighter"}
            if "repair" in want and key not in repairs:
                continue  # the private repair store is not on this machine
            self.assertEqual(dumps(c.convert(row, names, repairs.get(key))), dumps(want), key)


class Parsers(unittest.TestCase):
    def test_adnd2_attack_routines(self):
        self.assertEqual(c.adnd2_attacks("3", "1d4/1d4/2d6+1")[0],
                         [("1d4", 0), ("1d4", 0), ("2d6", 1)])
        self.assertEqual(c.adnd2_attacks("2", "1d8")[0], [("1d8", 0), ("1d8", 0)])
        self.assertEqual(c.adnd2_attacks("5", "1d6 (x4)/2d6")[0],
                         [("1d6", 0)] * 4 + [("2d6", 0)])
        read, notes = c.adnd2_attacks("1 or 2", "By weapon or 1d10/1d10")
        self.assertEqual(read, [("1d10", 0), ("1d10", 0)])
        self.assertTrue(notes)
        with self.assertRaisesRegex(c.Unsupported, "wielded weapon"):
            c.adnd2_attacks("1", "By weapon")
        with self.assertRaisesRegex(c.Unsupported, "disagree"):
            c.adnd2_attacks("3", "1d4/1d6")

    def test_adnd2_hit_points_and_fused_values(self):
        self.assertEqual(c.adnd2_hp("3+3"), 16)
        self.assertEqual(c.adnd2_hp("90 hp"), 90)
        self.assertEqual(c.adnd2_hp("5"), 22)
        with self.assertRaises(c.Unsupported):
            c.adnd2_hp("3d10 to 8d10")
        overlay, actor = c.adnd2_overlay(dict(
            armor_class="-2", thac0="13", hit_dice="8+4", no_of_attacks="3",
            damage_attack="1d4+4/1d4+4/2d6", movement="18", special_attacks="Nil",
            special_defenses="Nil", magic_resistance="35%"))
        self.assertEqual((overlay["ac"], overlay["bab"], overlay["hp"]), (22, 7, 40))
        self.assertEqual(overlay["saves"], dict(fort=2, ref=2, will=2))
        self.assertEqual(actor, dict(speed=45))
        self.assertIn("magic resistance (2e MR is not 3.5 SR)", overlay["omitted"])
        full = overlay["abilities"]["Full attack (3 attacks)"]["effects"]
        self.assertEqual([(e["dice"], e["bonus"], e["accuracy"]) for e in full],
                         [("1d4", 4, 7), ("1d4", 4, 7), ("2d6", 0, 7)])

    def test_adnd2_qualified_values_and_size_variants(self):
        base = dict(armor_class="2", no_of_attacks="1", damage_attack="1d8", movement="12",
                    special_attacks="Nil", special_defenses="Nil", magic_resistance="Nil")
        overlay, _ = c.adnd2_overlay(dict(base, thac0="15 (made-up note)", hit_dice="5"))
        self.assertEqual(overlay["bab"], 5)
        self.assertIn("THAC0 qualifier in parentheses (described in the text) not carded",
                      overlay["omitted"])
        row = dict(base, thac0="17 (4 HD), 13 (8 HD)", hit_dice="4 or 8",
                   damage_attack="1d4 + 1 hp/HD")
        overlay, _ = c.adnd2_overlay(row)
        self.assertEqual((overlay["bab"], overlay["hp"]), (3, 18))
        attack = overlay["abilities"]["Attack"]["effects"][0]
        self.assertEqual((attack["dice"], attack["bonus"]), ("1d4", 4))
        self.assertEqual(c.adnd2_intake(row), dict(thac0="17", hit_dice="4"))
        overlay, _ = c.adnd2_overlay(dict(base, armor_class="5, tail 1", thac0="16",
                                          hit_dice="4"))
        self.assertEqual(overlay["ac"], 15)
        with self.assertRaisesRegex(c.Unsupported, "number of attacks"):
            c.adnd2_overlay(dict(base, thac0="16", hit_dice="4", no_of_attacks="Special"))
        with self.assertRaisesRegex(c.Unsupported, "THAC0 not a fixed value"):
            c.adnd2_overlay(dict(base, thac0="Varies (16)", hit_dice="4"))

    def test_prestige_markdown_table(self):
        text = ("Made-up prose.\nSkill Points at Each Additional Level: 4 + Int modifier.\n"
                "| Level | Base Attack Bonus | Fort. Save | Ref. Save | Will Save | Special |\n"
                "|---:|---:|---:|---:|---:|---|\n"
                "| 1st | +0 | +2 | +0 | +2 | Invented feature |\n"
                "| 2nd | +1 | +3 | +0 | +3 | |\n"
                "| 3rd | +2 | +3 | +1 | +3 | |\n"
                "| 4th | +3 | +4 | +1 | +4 | |\n\nMore prose.\n")
        f = {"hit_die": "d8"}
        rule = c.markdown_progression("Invented Class", f, text)
        self.assertEqual({k: rule[k] for k in ("hit_die", "bab", "fort", "ref", "will",
                                                "skill_points", "levels")},
                         dict(hit_die=8, bab="avg", fort="good", ref="poor", will="good",
                              skill_points=4, levels=4))
        c.validate_progression(rule)
        with self.assertRaisesRegex(c.Unsupported, "nonstandard"):
            c.markdown_progression("Invented Class", f,
                                   text.replace("| 3rd | +2 | +3 |", "| 3rd | +2 | +2 |"))
        with self.assertRaisesRegex(c.Unsupported, "run 1, 2, 3"):
            c.markdown_progression("Invented Class", f, text.replace("| 2nd |", "| 5th |"))
        with self.assertRaisesRegex(c.Unsupported, "no level table"):
            c.markdown_progression("Invented Class", f, "No table here.")
        with self.assertRaisesRegex(c.Unsupported, "base class"):
            c.markdown_progression("Invented Class", {"hit_die": "d12 (a) / d8 (b)"}, text)
        # A texted compendium row's chassis is in the table.
        dragon = ("prestige_class",
                  "Dragon Magazine Prestige Class Compendium (Issues 274-353)")
        self.assertEqual(c.progression(*dragon, "Bloodsister", 3),
                         dict(hit_die=10, skill_points=2, bab=3, fort=1, ref=3, will=1))

    def test_prestige_level_table(self):
        text = ("Invented heading line\nWARDEN OF NOWHERE\nClass Base Fort Ref Will\n"
                "1st +1 +2 +0 +0 Made-up feature\n2nd +2 #3 +0 +0\n3rd +3 +3 +] +1\n"
                "4th\nSth\nSkill Points at Each Level: 4 + Int modifier.\n")
        f = {"hit_die": "d10"}
        rule = c.prestige_progression("Warden of Nowhere", f, text, {"Warden of Nowhere"})
        self.assertEqual({k: rule[k] for k in ("hit_die", "bab", "fort", "ref", "will",
                                                "skill_points", "levels")},
                         dict(hit_die=10, bab="good", fort="good", ref="poor", will="poor",
                              skill_points=4, levels=5))
        c.validate_progression(rule)
        # A table under another class's heading is not this class's.
        other = text.replace("WARDEN OF NOWHERE\n", "WARDEN OF NOWHERE\nOTHER INVENTED PATH\n")
        with self.assertRaisesRegex(c.Unsupported, "level table unreadable"):
            c.prestige_progression("Warden of Nowhere", f, other,
                                   {"Warden of Nowhere", "Other Invented Path"})
        with self.assertRaisesRegex(c.Unsupported, "no heading"):
            c.prestige_progression("Some Other Class", f, text, {"Warden of Nowhere"})
        with self.assertRaisesRegex(c.Unsupported, "base class"):
            c.prestige_progression("Warden of Nowhere", {"hit_die": "d10 (a) / d6 (b)"}, text, ())
        bad = text.replace("3rd +3 +3", "3rd +3 +5")
        with self.assertRaisesRegex(c.Unsupported, "nonstandard"):
            c.prestige_progression("Warden of Nowhere", f, bad, {"Warden of Nowhere"})
        self.assertEqual(c.table_value("42", 3), 2)
        self.assertEqual(c.table_value("#3", 4), 3)
        self.assertIsNone(c.table_value("+9", 3))

    def test_wargame_profiles(self):
        profile = {"profile": "M 4 WS 5 BS 3 S 4 T 4 W 1 I 5 A 2 Ld 8 Sv 3+"}
        with self.assertRaisesRegex(c.Unsupported, "not a conversion source"):
            c.tabletop_card(profile, "wh40k")
        # The Chaos Warrior anchor: attack +9 to +12 from 7-9 HD, STR 16-18.
        card, actor = c.tabletop_card(profile, "whfb")
        attack = card["abilities"]["Hand Weapon"]["effects"][0]["accuracy"]
        self.assertTrue(9 <= attack <= 12 and 7 <= card["hd"] <= 9)
        self.assertTrue(16 <= card["attributes"]["str"] <= 18)
        self.assertEqual(actor, dict(speed=30))
        self.assertEqual(c.parse_profile("c1 4 c2 3 c3 3 c4 3 c5 3 c6 1 c7 3 c8 1 c9 7")["Ld"], "7")
        self.assertEqual(c.parse_profile(
            "c1 6 c2 5 c3 5 c4 3 c5 3 c6 1 c7 7 c8 1 c9 1 c10 0")["Ld"], "10")
        with self.assertRaisesRegex(c.Unsupported, "vehicle"):
            c.tabletop_card({"profile": "BS 4 Front 11 Side 11 Rear 10"}, "whfb")
        with self.assertRaisesRegex(c.Unsupported, "random or variable T"):
            c.tabletop_card({"profile": "M 6 WS 3 S 4 T D3 W 2 A 1"}, "whfb")
        with self.assertRaisesRegex(c.Unsupported, "random or variable T"):
            c.tabletop_card({"profile": "M - WS 4 S 3 T - W - I 4 A 1 Ld 7"}, "whfb")

    def test_affixes_read_their_number_or_name_their_gap(self):
        patch, kind = c.dmg_affix("Shock", "Made-up text: it deals an extra 2d4 points of "
                                  "electriciry damage.")
        self.assertEqual((kind, patch), ("weapon", {"riders": [{"kind": "electricity",
                                                                "value": "2d4"}]}))
        with self.assertRaisesRegex(c.Unsupported, "unreadable"):
            c.dmg_affix("Flaming", "deals an extra id6 points of fire damage")
        patch, kind = c.dmg_affix("Fire Resistance", "Made up. The armor absorbs the first 7 "
                                  "points of fire damage. Fire Resistance, Improved: absorbs "
                                  "the first 9 points of fire damage.")
        self.assertEqual((kind, patch), ("armor", {"resistance": {"fire": 7}}))
        with self.assertRaisesRegex(c.Unsupported, "unreadable"):
            c.dmg_affix("Acid Resistance", "Acid Resistance, Improved: absorbs the first 20 "
                        "points of acid damage.")
        with self.assertRaisesRegex(c.Unsupported, "unreadable"):
            c.dmg_affix("Holy", "")
        # ALIGNED_DICE (owner ruling 2026-12-09: added before DR).
        patch, kind = c.dmg_affix("Holy", "Made up: This power makes the weapon good-aligned and thus "
                                          "bypasses the corresponding damage reduction. It deals an "
                                          "extra 2d6 points of damage | .against all of evil alignment.")
        self.assertEqual((kind, patch), ("weapon", {"aligned_dice": [{"alignments": ["evil"], "value": "2d6"}],
                                                    "overcomes": ["good"]}))
        with self.assertRaisesRegex(c.Unsupported, "unreadable"):
            c.dmg_affix("Unholy", "It deals an extra 2d6 points of damage against all of evil alignment.")
        patch, kind = c.dmg_affix("Keen", "Made up: it doubles the threat range of a blade.")
        self.assertEqual((kind, patch), ("weapon", {"threat_multiplier": 2}))
        self.assertEqual(c.apply_weapon(c.REFERENCE_PROFILE, patch)["critical"], 17)
        self.assertEqual(c.apply_weapon(dict(c.REFERENCE_PROFILE, critical=20),
                                        patch)["critical"], 19)
        with self.assertRaisesRegex(c.Unsupported, "unreadable"):
            c.dmg_affix("Keen", "Made up: sharp.")
        self.assertIn("(+20%)", c.gurps_modifier_gap("Made Up", {"cost": "+20%"}))
        self.assertIn("limitation", c.gurps_modifier_gap("Made Up", {"cost": "-10%/level"}))
        # Modifiers the engine applies to attacks (Armor Divisor since the
        # DR-bypass ruling of 2026-12-09).
        self.assertIn("gurps_power_modifiers", c.gurps_modifier_gap("Takes Recharge", {}))
        self.assertIn("gurps_power_modifiers", c.gurps_modifier_gap("Armor Divisor", {}))


class Rules(unittest.TestCase):
    def test_every_converted_creature_compiles(self):
        families = Counter()
        for key, e in converted("creature"):
            report, actor = c.creature_report(key)
            self.assertTrue(report["ready"], (key, report["errors"]))
            self.assertGreaterEqual(actor["speed"], 5)
            for rule in report["card"]["abilities"].values():
                for effect in rule["effects"]:
                    abilities.validate_effect(effect, set())
            families[key.split("|")[0]] += 1
        self.assertEqual(set(families), {"ad2e_monster", "whfb_wargame"})

    def test_every_affix_validates_on_a_weapon_or_a_card(self):
        kinds = Counter()
        for key, e in converted("weapon") + converted("armor"):
            if e["kind"] == "weapon":
                abilities.validate_effect(c.apply_weapon(c.REFERENCE_PROFILE, e["rule"]), set())
            else:
                card = c.apply_armor({"resistance": {}}, e["rule"])
                self.assertTrue(all(v >= 1 for v in card["resistance"].values()))
            kinds[e["kind"]] += 1
        self.assertEqual(kinds, Counter(weapon=10, armor=8))

    def test_burst_affixes_add_critical_dice(self):
        bursts = {key.split("|")[2]: e["rule"] for key, e in converted("weapon")
                  if "crit_riders" in e["rule"]}
        self.assertEqual(bursts, {
            name: {"crit_riders": [{"kind": kind, "value": "1d10", "per_multiplier": True}]}
            for name, kind in (("Flaming Burst", "fire"), ("Icy Burst", "cold"),
                               ("Shocking Burst", "electricity"))})
        profile = c.apply_weapon(dict(c.REFERENCE_PROFILE, multiplier=3), bursts["Icy Burst"])
        self.assertEqual(abilities.crit_rider_parts(profile),
                         [dict(kind="cold", value="2d10", critical=True)])

    def test_prestige_progressions_give_level_values(self):
        rows = converted("class_progression")
        self.assertGreaterEqual(len(rows), 8)
        for key, e in rows:
            family, book, name = key.split("#")[0].split("|", 2)
            last = c.progression(family, book, name, e["rule"]["levels"])
            first = c.progression(family, book, name, 1)
            self.assertEqual(first["fort"], 2 if e["rule"]["fort"] == "good" else 0, key)
            self.assertGreaterEqual(last["bab"], first["bab"], key)
            with self.assertRaises(ValueError):
                c.progression(family, book, name, e["rule"]["levels"] + 1)
        dragon = ("prestige_class",
                  "Dragon Magazine Prestige Class Compendium (Issues 274-353)")
        self.assertEqual(c.progression(*dragon, "Sworn Slayer", 4),
                         dict(hit_die=10, skill_points=4, bab=4, fort=4, ref=1, will=1))
        self.assertIsNone(c.progression(*dragon, "No Such Class", 1))

    def test_plugin_contract(self):
        dmg = ("35", "terms_and_affixes", "Dungeon Masters Guide v3.5")
        self.assertTrue(c.codex_converted(*dmg, "Shock"))
        self.assertIsNone(c.codex_gap(*dmg, "Shock"))
        self.assertTrue(c.codex_converted(*dmg, "Holy"))
        self.assertEqual(c.affix(*dmg[1:], "Holy")[1]["overcomes"], ["good"])
        self.assertFalse(c.codex_converted("gurps4", *dmg[1:], "Shock"))
        self.assertIsNone(c.codex_gap("35", "terms_and_affixes", "No Book", "Shock"))
        self.assertIn(c, importers.converters())
        status, gap = importers.status(*dmg, "Fire Resistance")
        self.assertEqual((status, gap), ("codex_recovered_other_converted", None))
        self.assertEqual(c.affix(*dmg[1:], "Fire Resistance"),
                         ("armor", {"resistance": {"fire": 10}}))
        rager = ("ad&d 2e", "ad2e_monster", "Planescape Monstrous Compendium Appendix II", "Rager")
        # This converter still cannot read the Rager's armor class, but the row
        # now has a pinned translation with open mechanics (translated/
        # ad2e-planescape-monsters.json), and importers.status reports that
        # first; table_resolved leaves a translated row alone.
        self.assertFalse(c.codex_converted(*rager))
        self.assertEqual(c.codex_gap(*rager), "source: armor class not a fixed value")
        status, gap = importers.status(*rager)
        self.assertEqual(status, "translated_partial")
        self.assertIn("Rager", gap)
        self.assertEqual(table_resolved.verdict(*rager),
                         (None, None, "translated converts the row"))
        # A row this converter names a gap for and nothing translates is
        # table-resolved, homed here.
        dancer = ("35", "prestige_class",
                  "Dragon Magazine Prestige Class Compendium (Issues 274-353)", "Dancer of Sharess")
        status, gap = importers.status(*dancer)
        reason = "codex_recovered_other: " + c.hand_gaps()[c.row_key(*dancer[1:])]["gap"]
        self.assertIn("read by hand from the page", reason)
        if status is None:  # no private export: table_resolved cannot read the row
            self.assertIn(reason, gap)
        else:
            self.assertEqual(status, "codex_recovered_other_table")
            reasons, home, _ = table_resolved.verdict(*dancer)
            self.assertEqual(home, "codex_recovered_other")
            self.assertIn(reason, reasons)
        # A class whose table a person read from the page converts.
        lightbearer = ("35", "prestige_class",
                       "Dragon Magazine Prestige Class Compendium (Issues 274-353)", "Lightbearer")
        self.assertTrue(c.codex_converted(*lightbearer))

    def test_fight_sheet_hook(self):
        report, actor, notes = c.fight_sheet("guardinal-ursinal-ad2e")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["card"]["system"], "adnd2")
        self.assertEqual(notes[0], c.FIXTURE_ADND2_LABEL)
        self.assertIsNone(c.fight_sheet("no-such-creature-ad2e"))
        self.assertIn("daemon-prince-whfb", c.creature_names())


def same_turn(test, exe, state, plan):
    _, live = r.step(copy.deepcopy(state), plan)
    state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
    a, la = r.step(copy.deepcopy(state), plan)
    with bridge.native(exe, "replay"):
        b, lb = bridge.turn(copy.deepcopy(state), plan)
    test.assertEqual(dumps(la), dumps(lb))
    test.assertEqual(dumps(a), dumps(b))
    return la


INVENTED_BOOK = "Invented Compendium"
DAMAGED = "LANTERN WARDEN\nClass Base Fort Ref Will\n1st +1 +2 ~ ~ smudge\n"
READING = ("LANTERN WARDEN\nHit Die: d8\nSkill Points per Level: 4 + Int modifier\n"
           "1st +1 +2 +0 +0 -\n2nd +2 +3 +0 +0 -\n3rd +3 +3 +1 +1 -\n"
           "4th +4 +4 +1 +1 -\n5th +5 +4 +1 +1 -\n")


def invented_row(name="Lantern Warden", full=DAMAGED, hit_die="d8", **extra):
    row = dict(fam="prestige_class", sys="D&D 3.5e", book=INVENTED_BOOK, name=name,
               f=dict(hit_die=hit_die, **extra))
    if full is not None:
        row.update(full=full, text_source="recovered")
    return row


def hand_entry(row, text=READING):
    from importers import _source_repair
    e = _source_repair.entry(row.get("full") or "", text,
                             f"{c.HAND}: level table read from the page image, x.pdf pdf index 7")
    if not row.get("full"):
        e["fields_sha256"] = c.fields_sha(row["f"])
    return e


class HandReadings(unittest.TestCase):
    """Constructed classes (invented names and tables): no private store or export."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patcher = mock.patch.dict(os.environ, {"NEW_PATH_SOURCE_REPAIRS": self.folder.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        gaps = mock.patch.object(c, "HAND_GAPS", Path(self.folder.name) / "hand_gaps.json")
        gaps.start()
        self.addCleanup(gaps.stop)
        c.hand_gaps.cache_clear()
        self.addCleanup(c.hand_gaps.cache_clear)

    def test_reading_replaces_a_damaged_row(self):
        row = invented_row()
        self.assertTrue(c.convert(row, ())["gap"].startswith("source:"))
        entry = c.convert(row, (), hand_entry(row))
        self.assertEqual({k: entry["rule"][k] for k in ("hit_die", "bab", "fort", "ref", "will",
                                                         "skill_points", "levels")},
                         dict(hit_die=8, bab="good", fort="good", ref="poor", will="poor",
                              skill_points=4, levels=5))
        self.assertEqual(entry["repair"]["sha256"], c.sha(READING))
        self.assertTrue(entry["repair"]["source"].endswith("pdf index 7"))
        self.assertEqual(entry["sha256"], c.sha(DAMAGED))
        self.assertNotIn(READING, json.dumps(entry))

    def test_reading_applies_only_to_the_row_text_it_was_made_for(self):
        row = invented_row()
        e = hand_entry(row)
        changed = invented_row(full=DAMAGED + "another scan\n")
        self.assertFalse(c.repair_applies(e, changed))
        self.assertTrue(c.convert(changed, (), e)["gap"].startswith("source:"))
        self.assertNotIn("repair", c.convert(changed, (), e))
        # A row that converts from its own text keeps its own reading.
        own = invented_row(full=READING)
        self.assertNotIn("repair", c.convert(own, (), hand_entry(own, READING.replace("+5", "+4"))))

    def test_row_with_no_text_takes_a_reading_bound_to_its_fields(self):
        blank = invented_row(full=None, requirements="invented")
        self.assertIsNone(blank.get("full"))
        e = hand_entry(blank)
        entry = c.convert(blank, (), e)
        self.assertIsNone(entry["sha256"])
        self.assertEqual(entry["rule"]["bab"], "good")
        self.assertEqual(entry["repair"]["sha256"], c.sha(READING))
        # Every empty row hashes the same; the fields keep the reading on its row.
        other = invented_row(name="Lantern Warden", full=None, requirements="other")
        self.assertFalse(c.repair_applies(e, other))
        self.assertIn("gap", c.convert(other, (), e))
        unbound = {k: v for k, v in e.items() if k != "fields_sha256"}
        self.assertFalse(c.repair_applies(unbound, blank))
        # Once the export gains text the reading no longer applies to it.
        self.assertFalse(c.repair_applies(e, invented_row(full=DAMAGED, requirements="invented")))

    def test_hand_hit_die_must_match_the_export(self):
        row = invented_row(hit_die="d10")
        entry = c.convert(row, (), hand_entry(row))
        self.assertEqual(entry["gap"], "source: hit die read from the page differs from the "
                                       "export's field")

    def test_skill_line_wordings(self):
        self.assertEqual(c.skill_points("Skill Points at Each Level: 2 + Int")[1], "2")
        self.assertEqual(c.skill_points("Skill Points per Level: 6 + Int")[1], "6")
        self.assertEqual(c.skill_points("Skill Points at Each Additional Level: 4 + Int")[1], "4")
        both = "Skill Points per Level: 6 + Int\nSkill Points at Each Level: 2 + Int"
        self.assertEqual(c.skill_points(both)[1], "2")  # the first wording wins
        self.assertIsNone(c.skill_points("no skill line"))

    def test_skill_line_of_a_neighbouring_class_is_not_taken(self):
        # A recovered text that opens with another class's skill line.
        names = ("Lantern Warden", "Ember Path")
        table = READING.split("\n", 3)[3]
        full = ("Skill Points per Level: 2 + Int modifier\nEMBER PATH Advancement\n"
                "LANTERN WARDEN Advancement\n" + table
                + "Skill Points per Level: 4 + Int modifier\n")
        rule = c.prestige_progression("Lantern Warden", dict(hit_die="d8"), full, names)
        self.assertEqual(rule["skill_points"], 4)
        # With no line under its own heading, a lone line elsewhere is still read,
        # but of two such lines neither is taken.
        lone = "Skill Points per Level: 6 + Int\nLANTERN WARDEN\n" + table
        self.assertEqual(c.class_skill_points("Lantern Warden", lone, names)[1], "6")
        two = "Skill Points per Level: 6 + Int\nSkill Points per Level: 2 + Int\nLANTERN WARDEN\n"
        self.assertIsNone(c.class_skill_points("Lantern Warden", two + table, names))

    def test_reviewed_gap_wins(self):
        row = invented_row()
        key = c.row_key("prestige_class", INVENTED_BOOK, "Lantern Warden")
        c.HAND_GAPS.write_text(json.dumps({key: dict(
            sha256=c.sha(DAMAGED),
            gap="needs primitive: nonstandard save progression (invented; read by hand)")}),
            encoding="utf8")
        c.hand_gaps.cache_clear()
        entry = c.convert(row, (), hand_entry(row))
        self.assertIsNone(entry["rule"])
        self.assertTrue(entry["gap"].endswith("(invented; read by hand)"))
        self.assertNotIn("repair", entry)
        # The reason is for that row text only.
        other = invented_row(full=DAMAGED + "x\n")
        self.assertTrue(c.convert(other, ())["gap"].startswith("source: level table"))

    def test_loading_keeps_the_rest_of_the_store(self):
        from importers import _source_repair
        damaged, blank = invented_row(), invented_row(name="Ember Path", full=None)
        k1 = c.row_key("prestige_class", INVENTED_BOOK, "Lantern Warden")
        k2 = c.row_key("prestige_class", INVENTED_BOOK, "Ember Path")
        kept = {"prestige_class|Other|Older": dict(row_sha256="0" * 64, text="t", source="scan")}
        _source_repair.save(c.NAME, kept)
        staged = Path(self.folder.name) / "staged.json"
        staged.write_text(json.dumps([
            dict(family="prestige_class", book=INVENTED_BOOK, name="Lantern Warden",
                 status="recovered", pdf_index=[3, 4], text=READING),
            dict(family="prestige_class", book=INVENTED_BOOK, name="Ember Path",
                 status="recovered", pdf_index=[9], text=READING.replace("LANTERN WARDEN",
                                                                         "EMBER PATH")),
            dict(family="prestige_class", book=INVENTED_BOOK, name="Unread Path",
                 status="not_in_book", pdf_index=[5], text="")]), encoding="utf8")
        with mock.patch.object(c, "recovered_rows", lambda _: ([(k1, damaged)], [])), \
                mock.patch.object(c, "blank_rows", lambda _: [(k2, blank)]), \
                mock.patch.object(c, "texted_rows", lambda _: []):
            done = c.hand_repairs(Path("unused"), [staged])
        self.assertEqual(done, [k1, k2])
        store = _source_repair.load(c.NAME)
        self.assertEqual(store["prestige_class|Other|Older"], kept["prestige_class|Other|Older"])
        self.assertEqual(set(store), {k1, k2, "prestige_class|Other|Older"})
        self.assertTrue(store[k1]["source"].endswith("pdf index 3,4"))
        self.assertTrue(c.is_hand(store[k1]))
        self.assertNotIn("fields_sha256", store[k1])
        self.assertEqual(store[k2]["fields_sha256"], c.fields_sha(blank["f"]))
        self.assertEqual(c.convert(blank, (), store[k2])["rule"]["levels"], 5)
        self.assertEqual(c.convert(damaged, (), store[k1])["rule"]["skill_points"], 4)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rows on the Python reference and the Rust kernel: identical
    logs and states for the same dice tape."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_creature_cards_match_on_the_kernel(self):
        """Every ability of every converted creature against the control
        hobgoblin, for two seeds."""
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        # MM hobgoblin scores: a poison damages a score the target must have.
        hob["card"]["attributes"] = dict(str=13, dex=13, con=14, int=10, wis=9, cha=8)
        hob["card"]["hd"] = 1
        turns = Counter()
        for key, _ in converted("creature"):
            report, actor = c.creature_report(key)
            for label, rule in report["card"]["abilities"].items():
                # Standing rules are in place before the first turn (time
                # "initial"); Fear and Terror are swift actions.
                slot = rule.get("time", "main")
                if slot == "initial":
                    continue
                for seed in range(2):
                    with self.subTest(creature=key, ability=label, seed=seed):
                        state = r.start(
                            [copy.deepcopy(report), copy.deepcopy(hob)],
                            [dict(id="Beast", team="a", position=[0, 0, 0],
                                  speed=actor["speed"]),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [0, 1]
                        state["units"][1]["native"]["hp"] = 200
                        log = same_turn(self, self.exe, state, {slot: label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                turns[key.split("|")[0]] += 1
        self.assertEqual(set(turns), {"ad2e_monster", "whfb_wargame"})

    def test_affixes_match_on_the_kernel(self):
        """The Shock rider and the Keen threat range on the hobgoblin's
        longsword against an evoker who wears each resistance patch (plus a
        test-only 1d6 rider of the patch's energy, so every resistance meets
        damage of its kind)."""
        hob = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        (_, shock), = [x for x in converted("weapon") if "riders" in x[1]["rule"]]
        (_, keen), = [x for x in converted("weapon") if "threat_multiplier" in x[1]["rule"]]
        # Resistance patches; the skill patches (Shadow, Silent Moves, Slick)
        # are played in tests/test_skill_sweep.py.
        armors = [x for x in converted("armor") if "resistance" in x[1]["rule"]]
        tmp = [ROOT / "tests" / f"_rec_unit{k}.json" for k in range(2)]
        hits = Counter()
        try:
            for key, armor in [(None, None)] + armors:
                riders = [copy.deepcopy(shock["rule"]), copy.deepcopy(keen["rule"])]
                if armor:
                    (kind, _), = armor["rule"]["resistance"].items()
                    riders.append({"riders": [{"kind": kind, "value": "1d6"}]})
                weapon = copy.deepcopy(hob)
                profile = weapon["abilities"]["Longsword"]["effects"][0]
                for patch in riders:
                    profile = c.apply_weapon(profile, patch)
                weapon["abilities"]["Longsword"]["effects"][0] = profile
                wearer = c.apply_armor(evoker, armor["rule"]) if armor else copy.deepcopy(evoker)
                tmp[0].write_text(json.dumps(wearer), encoding="utf8")
                tmp[1].write_text(json.dumps(weapon), encoding="utf8")
                reports = [characters.compile_files([p]) for p in tmp]
                for report in reports:
                    self.assertTrue(report["ready"], (key, report["errors"]))
                for seed in range(4):
                    with self.subTest(armor=key, seed=seed):
                        state = r.start(
                            copy.deepcopy(reports),
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        log = same_turn(self, self.exe, state, {"main": "Longsword"})
                        hits[key] += "electricity" in dumps(log)
        finally:
            for p in tmp:
                p.unlink(missing_ok=True)
        self.assertGreater(sum(hits.values()), 0)


if __name__ == "__main__":
    unittest.main()
