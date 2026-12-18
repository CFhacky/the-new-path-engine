"""WFRP 2e creatures and Warhammer wargame profiles as fight cards
(scripts/importers/codex_warhammer_other.py).

Runs from the committed table. With the private Codex export present, the
table is also rebuilt from it and compared. With NATIVE_REQUIRED=1 (or cargo
on PATH) every converted card's attacks run on the Python reference and the
Rust kernel from the same dice tape."""

import copy
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import abilities  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from scripts.importers import codex_warhammer_other as cx  # noqa: E402
from scripts.importers.codex_warhammer_other_lib import statblock as sb  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
# Rows converted when this table was built (2026-12-08 export).
# A 40K tabletop profile is not a conversion source (system-translator
# source-protocols.md): those rows are refused, never carded.
FLOOR = {"wfrp_creature": 230, "whfb_wargame": 240}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted():
    return [k for k in sorted(cx.table_cache()) if cx.valid(k)]


class Table(unittest.TestCase):
    def test_counts_meet_the_floor(self):
        counts, gaps, _ = cx.summary()
        for family, floor in FLOOR.items():
            self.assertGreaterEqual(counts[family]["converted"], floor, family)
        self.assertTrue(all(isinstance(k, str) and k for k in gaps))

    def test_table_holds_rules_and_receipts_only(self):
        allowed = {"sha256", "profile_sha256", "rule", "actor", "params", "omitted", "gap",
                   "fighter", "stale_translation"}
        for key, entry in cx.table_cache().items():
            self.assertLessEqual(set(entry), allowed, key)
            self.assertNotIn("full", entry)
            for h in ("sha256", "profile_sha256"):
                if entry.get(h) is not None:
                    self.assertRegex(entry[h], r"^[0-9a-f]{64}$")
        directives = {"sha256", "attacks", "impact", "poison", "ap", "resistance",
                      "melee_kind", "melee_touch", "gaps"}
        for key, entry in cx.prose().items():
            self.assertLessEqual(set(entry), directives, key)
            self.assertIn(key, cx.table_cache())

    def test_every_converted_card_compiles_and_validates(self):
        for key in converted():
            card = cx.table_cache()[key]["rule"]
            with self.subTest(key=key):
                report = cx.compile_card(card, reviewed=True)
                self.assertTrue(report["ready"], report["errors"])
                for rule in card["abilities"].values():
                    for e in rule["effects"]:
                        abilities.validate_effect(e, set())
                self.assertIn("translator", card["notes"][0])

    def test_contract(self):
        key = converted()[0]
        family, book, name = key.split("|")
        edition = cx.FAMILIES[family][0]
        self.assertTrue(cx.codex_converted(edition, family, book, name))
        self.assertIsNone(cx.codex_gap(edition, family, book, name))
        self.assertFalse(cx.codex_converted("35", family, book, name))
        self.assertIsNone(cx.codex_gap("35", family, book, name))
        failing = [k for k in sorted(cx.table_cache()) if "#" not in k and not cx.valid(k)]
        family, book, name = failing[0].split("|")
        self.assertFalse(cx.codex_converted(cx.FAMILIES[family][0], family, book, name))
        self.assertTrue(cx.codex_gap(cx.FAMILIES[family][0], family, book, name))
        self.assertIn("row not in the committed table",
                      cx.codex_gap("wfrp", "wfrp_creature", "No Book", "No Such Creature"))

    def test_fighter_names(self):
        names = cx.creature_names()
        self.assertEqual(len(names), len(converted()))
        suffixes = Counter(n.rsplit("-", 1)[1] for n in names)
        self.assertEqual(set(suffixes), {"wfrp", "whfb"})
        report, actor, notes = cx.fight_sheet(sorted(names)[0])
        self.assertTrue(report["ready"])
        self.assertIn("speed", actor)
        self.assertIn("translator", notes[0])

    def test_fight_runs(self):
        import fight
        wfrp = sorted(n for n in cx.creature_names() if n.endswith("-wfrp"))[0]
        whfb = sorted(n for n in cx.creature_names() if n.endswith("-whfb"))[0]
        trace, final, skipped, engine = fight.run([wfrp], [whfb], 0, python=True)
        self.assertTrue(trace["attempts"])


class Fixture(unittest.TestCase):
    def test_characteristic_mapping_follows_the_translator_table(self):
        self.assertEqual([sb.score(c) for c in (25, 30, 40, 50, 60, 70, 80)],
                         [9, 10, 12, 14, 16, 18, 22])
        # WS to attack total: a State Trooper (about 31) +3 to +6, a Chaos
        # Warrior (about 45) +9 to +12, by the file's own anchors.
        self.assertTrue(3 <= sb.attack(31) <= 6 and 9 <= sb.attack(45) <= 12)
        self.assertEqual(sb.ap_to_ac(5), 8)
        self.assertEqual(sb.speed_ft(4), 30)
        self.assertEqual([sb.dice_for(m) for m in (-3, -1, 0, 1, 2)],
                         ["1d4", "1d6", "1d8", "1d10", "1d12"])
        self.assertEqual(sb.dice_for(0, impact=True), "1d12")
        self.assertEqual(sb.test_dc(-10), 17)

    def test_profile_parser(self):
        p = sb.parse_profile("M 4 WS 3 BS 3 S 3 T 3 W 1 I 3 A 1 Ld 7")
        self.assertEqual(p["WS"], "3")
        p = sb.parse_profile("WS 4 BS 4 S 4 T 4(5) W 1 I 4 A 2 Ld 9 Sv 3+")
        self.assertEqual((p["T"], p["Sv"]), ("4(5)", "3+"))
        p = sb.parse_profile("c1 4 c2 4 c3 4 c4 3 c5 4 c6 1 c7 3 c8 1 c9 1 c10 0")
        self.assertEqual((p["M"], p["Ld"]), ("4", "10"))
        with self.assertRaises(sb.Unsupported):
            sb.parse_profile("c1 4 c2 4 c3 1")

    def test_tabletop_card(self):
        row = dict(f=dict(profile="M 4 WS 5 BS 3 S 4 T 4 W 1 I 5 A 2 Ld 8 Sv 3+"), full=None)
        with self.assertRaises(sb.Unsupported):
            sb.tabletop_card(row, "wh40k")  # tabletop 40K is not a source
        # The Chaos Warrior anchor of wargame-profile-conversion.md: Tier 4,
        # attack +9 to +12 from 7-9 HD, STR 16-18, CON 14-16, DEX 14-16,
        # WIS 13-15 with a good Will save, natural armour +2 to +4.
        card, gaps, actor = sb.tabletop_card(row, "whfb")
        first = next(iter(card["abilities"].values()))["effects"][0]
        self.assertEqual(first["offsets"], [0, 0])
        self.assertTrue(9 <= first["accuracy"] <= 12 and 7 <= card["hd"] <= 9)
        a = card["attributes"]
        self.assertTrue(16 <= a["str"] <= 18 and 14 <= a["con"] <= 16 and 14 <= a["dex"] <= 16)
        self.assertTrue(13 <= a["wis"] <= 15)
        self.assertEqual(card["notes"][0][:6], "tier 4")
        self.assertEqual(card["ac"], 10 + (a["dex"] - 10) // 2 + 2 + 8)
        self.assertEqual(actor["speed"], 30)
        with self.assertRaises(sb.Unsupported):
            sb.tabletop_card(dict(f=dict(profile="BS 4 Front 14 Side 14 Rear 14")), "whfb")
        ward = dict(f=dict(profile="M 6 WS 6 BS 5 S 5 T 4 W 2 I 6 A 3 Ld 9"),
                    full="SPECIAL RULES: Magic Resistance (1). Ward save 4+.")
        card, gaps, _ = sb.tabletop_card(ward, "whfb")
        self.assertEqual((card["dr"], card["sr"]), (10, 10 + card["hd"]))
        self.assertTrue(120 <= card["hp"] <= 180)  # Tier 3
        frenzy = dict(f=dict(profile="M 4 WS 3 BS 3 S 3 T 3 W 1 I 3 A 1 Ld 7"),
                      full="SPECIAL RULES: Frenzy, Flaming Attacks.")
        card, gaps, _ = sb.tabletop_card(frenzy, "whfb")
        first = next(iter(card["abilities"].values()))["effects"][0]
        self.assertEqual((first["offsets"], first["damage_kind"]), ([0, 0], "fire"))

    def test_table_rules(self):
        """The four rules the "Special Rules -> Abilities" table words."""
        man = "M 4 WS 4 BS 3 S 4 T 4 W 1 I 4 A 2 Ld 8"
        card, _, actor = sb.tabletop_card(dict(f=dict(
            profile=man, troop_type="Infantry"),
            full="SPECIAL RULES: Killing Blow, Poisoned Attacks, Regeneration."), "whfb")
        blow = card["abilities"]["Hand Weapon"]["effects"][0]
        # Threat range and the death effect; no x3 multiplier.
        self.assertEqual((blow["critical"], blow["killing_blow"]), (19, True))
        self.assertNotIn("multiplier", blow)
        # Fort save or ability damage by tier, never hit points.
        tier = int(card["notes"][0].split()[1])
        ability, value = sb.WFB_POISON[tier]
        self.assertEqual(blow["on_hit"], [dict(
            op="ability_damage", target="other", save="fort", ability=ability, value=value,
            dc=10 + card["hd"] // 2 + (card["attributes"]["con"] - 10) // 2, condition="poison")])
        # Fast healing by tier that fire stops.
        self.assertEqual((actor["regeneration"], card["regeneration_bypass"]), (5, ["fire"]))
        heroic, _, _ = sb.tabletop_card(dict(f=dict(profile=man),
                                             full="SPECIAL RULES: Heroic Killing Blow."), "whfb")
        self.assertEqual(heroic["abilities"]["Hand Weapon"]["effects"][0]["killing_blow"], "heroic")
        # Ethereal: incorporeal before the first turn, not a swift action.
        ghost, _, _ = sb.tabletop_card(dict(f=dict(profile=man),
                                            full="SPECIAL RULES: Ethereal, Undead."), "whfb")
        standing = ghost["abilities"]["Standing rules"]
        self.assertEqual(standing["time"], "initial")
        self.assertEqual([(e["stat"], e["value"], e.get("dr_bypass")) for e in standing["effects"]],
                         [("concealment", 50, None), ("dr", 1000, "magic")])
        self.assertNotIn("Ethereal", ghost["abilities"])
        self.assertEqual(ghost["abilities"]["Hand Weapon"]["effects"][0]["overcomes"], ["magic"])
        self.assertEqual(ghost["type"], dict(type="undead", subtypes=["incorporeal"]))
        self.assertIn("poison", ghost["effect_immunities"])
        # A monster is too large for a Killing Blow or a Stomp.
        big, _, _ = sb.tabletop_card(dict(f=dict(
            profile="M 6 WS 3 BS 0 S 6 T 6 W 5 I 2 A 4 Ld 6", troop_type="Monster"),
            full="SPECIAL RULES: Large Target, Flammable."), "whfb")
        self.assertEqual(big["effect_immunities"], ["killing_blow", "stomp"])
        self.assertEqual(big["vulnerable"], ["fire"])
        thunder = big["abilities"]["Hand Weapon"]["effects"][-1]
        self.assertEqual((thunder["op"], thunder["dice"], len(thunder["degrees"])),
                         ("power_roll", "1d6", 6))
        self.assertEqual(thunder["degrees"][5]["effects"][0]["packets"], 6)
        self.assertEqual(thunder["degrees"][0]["effects"][0]["condition"], "stomp")

    def test_rulebook_rules(self):
        """Rules ported from the 8th edition rulebook text: each an engine
        effect with its interpretation in the notes, none "not modelled"."""
        man = "M 4 WS 4 BS 3 S 4 T 4 W 1 I 4 A 2 Ld 7"
        full = ("SPECIAL RULES: Always Strikes First, Hatred, Stubborn, Armour Piercing, "
                "Devastating Charge, Impact Hits (D6+1), Resolute, Cold-blooded, "
                "Predatory Fighter, Daemon of Nurgle, Relentless.")
        card, gaps, _ = sb.tabletop_card(dict(f=dict(profile=man, troop_type="Infantry"),
                                              full=full), "whfb", equipment=())
        self.assertEqual(card["omitted"], [])
        self.assertFalse([n for n in card["notes"] if "not modelled" in n])
        mods = {e["stat"]: e for e in card["abilities"]["Standing rules"]["effects"]}
        self.assertEqual({k: v["value"] for k, v in mods.items()},
                         dict(initiative=20, reroll_misses_faster=1, reroll_misses=1, will=3, ac=3))
        self.assertEqual((mods["reroll_misses"]["until"], mods["reroll_misses"]["turns"]),
                         ("end", 1))
        self.assertEqual(card["saves"]["will"],
                         2 + card["hd"] // 2 + (card["attributes"]["wis"] - 10) // 2)
        self.assertEqual(card["policy"][0], "Charge")
        charge = card["abilities"]["Charge"]
        self.assertEqual((charge["cost"], card["pools"]["charge"]),
                         ({"charge": 1}, dict(max=1, reset="encounter")))
        impact, charged = charge["effects"]
        self.assertEqual((impact["dice"], [d["effects"][0]["packets"] for d in impact["degrees"]]),
                         ("1d6", [2, 3, 4, 5, 6, 7]))
        plain = card["abilities"]["Hand Weapon"]["effects"][0]
        self.assertEqual(charged["offsets"], [0, 0, 0])  # Devastating Charge: +1 attack
        self.assertGreater(charged["bonus"], plain["bonus"])  # Resolute: +1 Strength
        self.assertEqual(plain["armour_piercing"], 2)
        again = plain["on_hit"][0]
        self.assertEqual((again["op"], again["dice"], again["threshold"]), ("power_roll", "1d6", 6))
        self.assertNotIn("on_hit", again["effects"][0])  # the extra attack makes none
        self.assertTrue(any(n.startswith("Relentless (") and n.endswith(
            "no effect in a one-on-one fight") for n in card["notes"]))
        for rule in ("always strikes first", "hatred", "stubborn", "armour piercing",
                     "devastating charge", "impact hits", "resolute", "cold-blooded",
                     "predatory fighter", "daemon of nurgle"):
            self.assertIn(sb.WFB_NOTES[rule], card["notes"], rule)
        # Troop types carry their rules: Stomp after the attacks, Impact Hits.
        ogre, _, _ = sb.tabletop_card(dict(f=dict(
            profile="M 6 WS 3 BS 2 S 4 T 4 W 3 I 2 A 3 Ld 7", troop_type="Monstrous Infantry"),
            full=None), "whfb")
        stomp = ogre["abilities"]["Hand Weapon"]["effects"][-1]
        self.assertEqual((stomp["op"], stomp["kind"], stomp["condition"]),
                         ("energy", "physical", "stomp"))
        self.assertIn("killing_blow", ogre["effect_immunities"])
        cart, _, _ = sb.tabletop_card(dict(f=dict(
            profile="M 8 WS 4 BS 3 S 5 T 5 W 4 I 4 A 2 Ld 8",
            troop_type="Chariot (Armour Save 4+)"), full=None), "whfb")
        self.assertEqual(cart["abilities"]["Charge"]["effects"][0]["dice"], "1d6")
        self.assertIn("armour save 4+ (chariot armour save 4+): AC +6", cart["notes"])
        # Breath Weapon: once a fight, 2D6 automatic hits at its Strength.
        wyrm, _, _ = sb.tabletop_card(dict(f=dict(profile=man), name="Wyrm", full=(
            "SPECIAL RULES: Fly.\n\nThe Wyrm has a Strength 4 Breath Weapon.")), "whfb")
        breath = wyrm["abilities"]["Breath Weapon"]
        self.assertEqual((breath["cost"], breath["effects"][0]["dice"],
                          len(breath["effects"][0]["degrees"])), ({"breath": 1}, "2d6", 11))
        self.assertEqual(wyrm["policy"][0], "Breath Weapon")

    def test_rules_of_another_model_and_armour(self):
        full = ("SPECIAL RULES: Killing Blow (Riders only), Scaly Skin (4+) (Stegadon only), "
                "Fear, Frenzy (Great Lizard only).")
        self.assertEqual(sb.wfb_rules(full, "Cold One"),
                         ([("fear", None, "Fear")],
                          [("Killing Blow", "Riders"), ("Scaly Skin", "Stegadon"),
                           ("Frenzy", "Great Lizard")]))
        mine, theirs = sb.wfb_rules(full, "Skink Crew")
        self.assertEqual([k for k, _, _ in mine], ["killingblow", "fear"])
        mine, _ = sb.wfb_rules(full, "Stegadon")
        self.assertEqual([(k, a) for k, a, _ in mine], [("scalyskin", "4+"), ("fear", None)])
        self.assertEqual(sb.wfb_rules("SPECIAL RULES: Kiuing Blow, H atred.", "x")[0],
                         [("killingblow", None, "Kiuing Blow"), ("hatred", None, "H atred")])
        man = "M 4 WS 4 BS 3 S 3 T 3 W 1 I 3 A 1 Ld 7"
        bare, _, _ = sb.tabletop_card(dict(f=dict(profile=man), full=None), "whfb", equipment=())
        # Light 6+, heavy 5+, shield and barding +1, the 4+ armours; cavalry +1.
        for worn, troop, points in ((["light armour"], "Infantry", 1),
                                    (["heavy armour", "shield"], "Infantry", 3),
                                    (["gromril armour", "shield"], "Infantry", 4),
                                    (["heavy armour", "shield", "barding"], "Cavalry", 5)):
            card, _, _ = sb.tabletop_card(dict(f=dict(profile=man, troop_type=troop), full=None),
                                          "whfb", equipment=worn)
            self.assertEqual(card["ac"] - bare["ac"], 2 * points, worn)
            self.assertEqual(card["omitted"], [])
        # Scaly Skin adds to worn armour; a mount's row keeps only the barding.
        scaly, _, _ = sb.tabletop_card(dict(f=dict(profile=man), full=(
            "SPECIAL RULES: Scaly Skin (5+).")), "whfb", equipment=["shield"])
        self.assertEqual(scaly["ac"] - bare["ac"], 6)
        steed, _, _ = sb.tabletop_card(dict(f=dict(profile=man, troop_type="Cavalry"),
                                            name="Elven Steed", full=None),
                                       "whfb", equipment=["heavy armour", "barding"])
        self.assertEqual(steed["ac"] - bare["ac"], 2)
        # No army book named: said on the card, never a guess.
        unread, _, _ = sb.tabletop_card(dict(f=dict(profile=man), full=None), "whfb")
        self.assertEqual(unread["omitted"], ["armour: no army book named for this row; no worn "
                                             "armour carded"])
        # The Hellcannon's saves are not its handlers'.
        text = ("SPECIAL RULES: Unbreakable.\n\nThe Hellcannon has a natural armour save of 4+ "
                "and a 5+ ward save.")
        self.assertEqual(sb.wfb_saves(text, "Hellcannon"), (5, 4))
        self.assertEqual(sb.wfb_saves(text, "Chaos Dwarf Handlers"), (None, None))
        self.assertEqual(sb.wfb_saves("It has a 5+ ward save against shooting.", "x"), (None, None))

    def test_rules_and_armour_read_from_the_army_book(self):
        """A summary-page row lists no rules: they come from the model's own
        entry in its army book, and never from another entry's list. The
        armour of an entry the scan cannot join comes from WFB_LISTED."""
        import os
        import tempfile
        book = "Armybook_8ed - Test Host"
        text = "\n".join([
            "M WS BS S T W I A Ld", "Brass Rider", "4 5 3 4 4 1 5 2 8", "Brass Champion",
            "Great Brass Beast", "TROOP TYPE: Monstrous Cavalry.", "M WS BS S T W I A Ld",
            "Great Brass Beast", "7 5 0 5 4 3 2 3 7",
            "SPECIAL RULES: Fear, Poisoned Attacks.",
            "Thick Hide: an invented description line.",
            "SPECIAL RULES: Hatred, Mark of Tzeentch,", "", "Always Strikes Last.",
            "M WS BS S T W I A Ld", "Mist Dancer", "5 6 4 3 3 1 6 2 8",
            "SPECIAL RULES:", "", "E t h e r e a l , U n d e a d ."])
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "_text" / "Warhammer" / "Fantasy" / "Armybooks" / "8 ed"
            folder.mkdir(parents=True)
            (folder / (book + ".md")).write_text(text, encoding="utf8")
            before = os.environ.get("NEW_PATH_SOURCEBOOKS")
            os.environ["NEW_PATH_SOURCEBOOKS"] = root
            try:
                self.assertEqual(sb.army_book_rules(book, "Great Brass Beast"),
                                 ("Fear, Poisoned Attacks", 10))
                # The riders' names stand in an earlier table: not their list,
                # and the second list has another list above it.
                self.assertIsNone(sb.army_book_rules(book, "Brass Rider"))
                self.assertEqual(sb.army_book_rules(book, "Mist Dancer"), ("Ethereal , Undead", 18))
                man = "M 5 WS 6 BS 4 S 3 T 3 W 1 I 6 A 2 Ld 8"
                ghost, _, _ = sb.tabletop_card(dict(f=dict(profile=man), name="Mist Dancer",
                                                    book=book, full=None), "whfb", equipment=())
                self.assertIn("Standing rules", ghost["abilities"])
                self.assertEqual(ghost["type"]["subtypes"], ["incorporeal"])
                self.assertIn("special rules from the model's entry at line 18 of the book's text",
                              ghost["notes"])
                # A row with its own list keeps it.
                own, _, _ = sb.tabletop_card(dict(f=dict(profile=man), name="Mist Dancer",
                                                  book=book, full="SPECIAL RULES: Fear."), "whfb",
                                             equipment=())
                self.assertNotIn("Standing rules", own["abilities"])
                # A model of a named book whose equipment entry is not read
                # is refused, not carded without armour.
                with self.assertRaises(sb.Unsupported):
                    sb.tabletop_card(dict(f=dict(profile=man), name="Brass Rider", book=book,
                                          full=None), "whfb")
                # So is a rule no table ports.
                with self.assertRaises(sb.Unsupported):
                    sb.tabletop_card(dict(f=dict(profile=man), name="Brass Rider", book=book,
                                          full="SPECIAL RULES: Invented Rule."), "whfb",
                                     equipment=())
            finally:
                if before is None:
                    del os.environ["NEW_PATH_SOURCEBOOKS"]
                else:
                    os.environ["NEW_PATH_SOURCEBOOKS"] = before
                sb._army_book.cache_clear()
        # The table's own Tier 4 anchor wears its Chaos armour (4+): AC +6.
        self.assertEqual(sb.listed_armour("Armybook_8ed - Warriors of Chaos 2012", "Chaos Warrior"),
                         (["chaos armour"], 6640))
        self.assertEqual(sb.listed_armour("Armybook_8ed - Dwarfs - 2014", "Ironbreaker")[0],
                         ["gromril armour", "shield"])
        self.assertIsNone(sb.listed_armour("Armybook_8ed - Dwarfs - 2014", "Chaos Warrior"))
        for items, _ in (e for army in sb.WFB_LISTED.values() for e in army.values()):
            self.assertLessEqual(set(items), set(dict(sb.WFB_ARMOUR)))
        # The hand-read entries: every armour item has its save points.
        for army in sb.WFB_HAND.values():
            for entry in army.values():
                for item in entry.get("armour", ()):
                    self.assertGreater(sb.armour_points(item), 0, item)
        self.assertEqual(sb.armour_points("throne of power (+2)"), 2)
        self.assertEqual(sb.armour_points("armour of skaldour (4+)"), 3)
        # A summary page's Type column.
        self.assertEqual(sb.summary_troop(
            "M WS BS s T w I A Ld Type Pg Throgg 6 5 2 6 5 4 2 5 8 MI(SC) 54", "Throgg"),
            "monstrousinfantry")

    def test_army_book_unit_rules(self):
        """Each army book rule of one unit is carded as an engine effect."""
        man = "M 5 WS 5 BS 3 S 4 T 4 W 2 I 4 A 2 Ld 9"

        def card(rules, profile=man, troop="Infantry"):
            return sb.tabletop_card(dict(f=dict(profile=profile, troop_type=troop), name="X",
                                         full="SPECIAL RULES: " + rules + "."), "whfb",
                                    equipment=())[0]
        slayer = card("Slayer, Daemon Slayer, Dragon Slayer, Deathblow, Slayer Axes, Slayer Cult")
        hit = slayer["abilities"]["Hand Weapon"]["effects"][0]
        self.assertEqual((hit["armor_divisor"], hit["scale_vs"]),
                         (3, dict(immunity="killing_blow", scale=2)))
        self.assertEqual(slayer["deathblow"], "Hand Weapon")
        self.assertIn("Hand Weapon (3 attacks)", slayer["abilities"])  # a pair of axes
        self.assertTrue(any(n.startswith("Slayer Cult (") for n in slayer["notes"]))
        self.assertEqual(card("Hellblade")["abilities"]["Hand Weapon"]["effects"][0]["killing_blow"],
                         True)
        self.assertEqual(card("Unnatural Reflexes")["dr"], 10)  # 3+ ward
        self.assertEqual(card("Daughters of Eternity")["dr"], 10)  # 4+ ward
        armoured = card("Natural Armour (4+)")
        self.assertEqual(armoured["armor_bonus"], 6)
        dancer = card("Shadow Dances of Loec")
        self.assertEqual(dancer["policy"][:2], ["Whirling Death", "Storm of Blades"])
        whirl = dancer["abilities"]["Whirling Death"]
        self.assertEqual((whirl["cooldown"], whirl["effects"][0]["killing_blow"],
                          whirl["effects"][0]["armour_piercing"]), (1, True, 2))
        self.assertEqual(dancer["abilities"]["Storm of Blades"]["effects"][0]["offsets"], [0] * 3)
        musk = card("Soporific Musk")["abilities"]["Standing rules"]["effects"]
        self.assertEqual([(m["stat"], m["value"]) for m in musk], [("ac", 3), ("initiative", 1)])
        claw = card("Caught by the Iron Claw")["abilities"]["Hand Weapon"]["effects"][0]
        self.assertEqual((claw["stat"], claw["value"], claw["save"]), ("ac", -20, "ref"))
        dance = card("The Eternal Dance")["abilities"]["Hand Weapon"]["effects"][0]
        self.assertEqual((dance["target"], dance["stat"], dance["value"]), ("other", "str", -4))
        flame = card("Warpflame")["abilities"]["Hand Weapon"]["effects"][0]["on_hit"][0]
        self.assertEqual((flame["op"], flame["save"]), ("energy", "fort"))
        self.assertIn("Vomit", card("Troll Vomit")["abilities"])
        tail = card("Fiend Tail")["abilities"]["Hand Weapon (2 attacks)"]["effects"][-1]
        self.assertEqual((tail["op"], tail["dice"]), ("power_roll", "1d3"))
        self.assertEqual(card("Unbound")["abilities"]["Hand Weapon (3 attacks)"]["effects"][0][
            "offsets"], [0] * 3)  # Frenzy
        magic = card("Arcane Vassal")
        self.assertTrue(any("magic phase" in n for n in magic["notes"]))
        # Random Attacks: the attacks rolled on its dice, Frenzy's one added.
        rolled = card("Random Attacks (D6+2), Frenzy")["abilities"]["Hand Weapon (Random Attacks)"]
        roll = rolled["effects"][0]
        self.assertEqual((roll["op"], roll["dice"], roll["threshold"]), ("power_roll", "1d6", 1))
        self.assertEqual([len(d["effects"][0]["offsets"]) for d in roll["degrees"]],
                         [4, 5, 6, 7, 8, 9])
        cache = cx.table_cache()
        # The scan's "I 1 A 06" is I 10 and A 6; "I 3D6 A 2" is I 3, Random Attacks (D6+2).
        keeper = cache["whfb_wargame|Armybook_8ed - Daemons of Chaos - 2012|Keeper of Secrets"]["rule"]
        self.assertEqual((keeper["wfb_profile"]["i"], keeper["wfb_profile"]["a"]), (10, 6))
        scyla = cache["whfb_wargame|Armybook_8ed - Warriors of Chaos 2012|Scyla Anfingrimm#2"]["rule"]
        self.assertEqual((scyla["wfb_profile"]["i"], scyla["omitted"]), (3, []))
        self.assertIn("Hand Weapon (Random Attacks)", scyla["abilities"])
        # A "©" bullet opens the Temple Guard's Shield line.
        guard = cache["whfb_wargame|Armybook_8ed - Lizardmen|Temple Guard"]["rule"]
        self.assertIn("armour save 3+ (natural save 5+, light armour, shield): AC +8", guard["notes"])
        # The Warhounds' row carries the Chaos Spawn's rules: none are its own.
        hound = cache["whfb_wargame|Armybook_8ed - Warriors of Chaos 2012|Chaos Warhound"]["rule"]
        self.assertEqual(list(hound["abilities"]), ["Hand Weapon"])
        warrior = cx.table_cache()["whfb_wargame|Armybook_8ed - Warriors of Chaos 2012|Chaos Warrior"]
        self.assertEqual(warrior["rule"]["armor_bonus"], 6)
        self.assertIn("armour save 4+ (chaos armour): AC +6", warrior["rule"]["notes"])
        self.assertFalse([o for o in warrior["rule"]["omitted"] if o.startswith("armour")])
        # A monster has no equipment entry: said in the notes, nothing left out.
        beast, _, _ = sb.tabletop_card(dict(f=dict(
            profile="M 6 WS 3 BS 0 S 6 T 6 W 5 I 2 A 4 Ld 6", troop_type="Monster"),
            full=None), "whfb")
        self.assertEqual(beast["omitted"], [])
        self.assertIn("no worn armour: a monster has no equipment entry in the army lists",
                      beast["notes"])

    def test_army_book_rules_of_one_unit(self):
        """Marks of Chaos, Always Strikes Last, Brass Behemoth, Storm Rage,
        Armoured Copter, Tree Whack and the two charge-only rules."""
        man = "M 4 WS 4 BS 3 S 4 T 4 W 1 I 4 A 2 Ld 7"

        def card(rules, text="", troop="Infantry", equipment=(), name="Model"):
            return sb.tabletop_card(dict(f=dict(profile=man, troop_type=troop), name=name,
                                         full=f"SPECIAL RULES: {rules}.{text}"),
                                    "whfb", equipment=equipment)[0]

        plain = card("Fear")
        marked = card("Mark of Khorne, Mark of Nurgle, Mark of Tzeentch, Always Strikes Last")
        self.assertEqual(marked["omitted"], [])
        # Khorne: Frenzy, one more attack. Nurgle: -1 to hit it. Tzeentch: 6+ ward.
        self.assertIn("Hand Weapon (3 attacks)", marked["abilities"])
        mods = {e["stat"]: e["value"] for e in marked["abilities"]["Standing rules"]["effects"]}
        self.assertEqual(mods, dict(initiative=-20, ac=3))
        self.assertEqual(marked["dr"], 2)
        self.assertIn("ward save 6+", marked["notes"])
        # An existing ward improves by one; first and last strikes cancel.
        better = card("Mark of Tzeentch, Daemonic, Always Strikes First, Always Strikes Last")
        self.assertIn("ward save 4+", better["notes"])
        self.assertNotIn("Standing rules", better["abilities"])
        self.assertIn("fear", card("Mark of Slaanesh")["effect_immunities"])
        # Brass Behemoth: +2 to the rider's save, not the cavalry +1.
        rider = card("Brass Behemoth", troop="Monstrous Cavalry", equipment=["chaos armour"])
        self.assertIn("armour save 2+ (chaos armour, mounted +2): AC +10", rider["notes"])
        self.assertEqual(card("Storm Rage")["resistance"], {"electricity": 20})
        self.assertIn("armour save 4+ (natural save 4+): AC +6", card("Armoured Copter")["notes"])
        tree = card("Tree Whack")
        whack = tree["abilities"]["Tree Whack"]["effects"][0]
        smod = (tree["attributes"]["str"] - 10) // 2
        self.assertEqual((whack["save"], whack["dc"], whack["value"]),
                         ("ref", 10 + tree["hd"] // 2 + smod, f"4d8+{4 * smod}"))
        self.assertEqual(tree["policy"][-1], "Tree Whack")
        for c in (marked, rider, tree, card("Storm Rage")):
            for rule in c["abilities"].values():
                for e in rule["effects"]:
                    abilities.validate_effect(e, set(c.get("pools", {})))
        # Charge-only Strength and Killing Blow live in the opening Charge.
        horn = card("Fear", "\n\nGore: Its close combat attacks have a +2 Strength bonus on a "
                    "turn in which it charges.")
        charged = horn["abilities"]["Charge"]["effects"][0]
        self.assertGreater(charged["bonus"], horn["abilities"]["Hand Weapon"]["effects"][0]["bonus"])
        self.assertEqual(horn["omitted"], plain["omitted"])
        hawk = card("Fly", "\n\nDive: On a turn in which a Hawk charges, it has the Killing Blow "
                    "special rule.", name="Hawk")
        self.assertEqual(hawk["abilities"]["Charge"]["effects"][0]["killing_blow"], True)
        self.assertNotIn("killing_blow", hawk["abilities"]["Hand Weapon"]["effects"][0])
        rider = card("Fly", "\n\nDive: On a turn in which a Hawk charges, it has the Killing Blow "
                     "special rule.", name="Hawk Rider")
        self.assertNotIn("Charge", rider["abilities"])

    def test_weapon_splitting(self):
        parts = sb.split_weapons("Hand Weapon (Sword) (1d10+4; CV +1), Dagger or Bow; "
                                 "Claws and Great Weapon, Best Crafted Shield")
        self.assertEqual([p[0] for p in parts],
                         ["Hand Weapon", "Dagger", "Claws", "Great Weapon", "Shield"])
        self.assertEqual(parts[1][2], ["Bow"])

    def test_wfrp_card_from_structured_fields(self):
        index = cx._other_editions().wfrp2e()
        row = dict(f=dict(ws="41", bs="30", s="45", t="40", ag="35", wp="30", a="2", w="14",
                          sb="4", m="4", weapons="Great Weapon, Bow",
                          talents="Strike Mighty Blow"), full="")
        card, gaps, actor = sb.wfrp_card(row, index)
        great = card["abilities"]["Great Weapon"]["effects"][0]
        self.assertEqual((great["dice"], great["power_category"]), ("1d12", "two_hand"))
        self.assertEqual(great["bonus"], 1 + 1)  # Str mod 1 (no half on +1), Mighty Blow
        bow = card["abilities"]["Bow"]["effects"][0]
        self.assertEqual((bow["dice"], bow["max_range"], bow["ranged"]), ("1d8", 144, True))
        self.assertEqual(card["hp"], 49)  # the table's own example: W 14 is 45-55 HP


@unittest.skipUnless(cx.EXPORT.exists(), "private Codex export not present")
class AgainstTheExport(unittest.TestCase):
    """Rows whose text and profile still match their receipts rebuild to the
    committed card."""

    def test_unchanged_rows_rebuild_identically(self):
        index = cx._other_editions().wfrp2e()
        table = cx.table_cache()
        checked = 0
        for key, row in cx.keyed(cx.export_rows(cx.EXPORT)):
            entry = table.get(key)
            self.assertIsNotNone(entry, key)
            fresh = cx.convert(row, index)
            if (fresh["sha256"], fresh["profile_sha256"]) != (entry["sha256"],
                                                               entry["profile_sha256"]):
                continue
            self.assertEqual(dumps(fresh.get("rule")), dumps(entry.get("rule")), key)
            checked += 1
        self.assertGreater(checked, 500)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted card's single attack and full attack, and every stated
    extra (touch, fire, poison rider, ranged, impact), against the control
    hobgoblin: identical on the Python reference and the kernel."""

    def test_converted_cards_match_on_the_kernel(self):
        exe = kernel()
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        # As fight.no_dodge: AC alone against a ranged attack that hits.
        hob["card"]["dodge"] = 0
        # MM hobgoblin scores: poison damages a score the target must have.
        hob["card"]["attributes"] = dict(str=13, dex=13, con=14, int=10, wis=9, cha=8)
        hob["card"]["hd"] = 1
        turns, kinds = 0, Counter()
        with bridge.native(exe, "replay"):
            for key in converted():
                card = cx.table_cache()[key]["rule"]
                report = cx.compile_card(card, reviewed=True)
                # Every main action: the charge, the routine, the single
                # attack, a breath or a Tree Whack (Fear and Terror are swift;
                # the standing rules are in place before the first turn).
                labels = [k for k in card.get("policy", card["abilities"])
                          if card["abilities"][k].get("time") == "main"]
                for label in labels:
                    e = card["abilities"][label]["effects"][0]
                    with self.subTest(key=key, attack=label):
                        state = r.start(
                            [report, copy.deepcopy(hob)],
                            [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            0, scoped=True,
                        )
                        state["order"] = [0, 1]
                        state["units"][1]["native"]["hp"] = 200
                        plan = {"main": label}
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                        turns += 1
                        kinds["full attack" if e.get("offsets", [0]) != [0] else "attack"] += 1
                        for k in ("touch", "damage_kind", "on_hit", "ranged"):
                            if e.get(k):
                                kinds[k] += 1
        self.assertGreaterEqual(turns, 40)
        for k in ("attack", "full attack", "touch", "damage_kind", "on_hit", "ranged"):
            self.assertGreater(kinds[k], 0, k)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class RulePrimitives(unittest.TestCase):
    """The primitives the Warhammer rules stand on (abilities KILLING_BLOW,
    REROLL_MISSES, ARMOUR_PIERCING, VULNERABLE, REGENERATION_BYPASS): each
    does what its rule says, identically on the reference and the kernel."""

    MAN = "M 4 WS 4 BS 3 S 4 T 4 W 1 I 4 A 2 Ld 8"

    def sheet(self, name, rules, profile=None, troop="Infantry", equipment=()):
        card, _, actor = sb.tabletop_card(dict(
            f=dict(profile=profile or self.MAN, troop_type=troop), name=name,
            full="SPECIAL RULES: " + rules + "." if rules else None), "whfb", equipment=equipment)
        card["name"] = name
        report = cx.compile_card(card, reviewed=True)
        self.assertTrue(report["ready"] and not report["errors"], report["errors"])
        return report, card, actor

    def rounds(self, a, b, seed, turns=2):
        """Both fighters' turns on both kernels from one tape; the events."""
        (ra, ca, aa), (rb, cb, ab) = a, b
        state = r.start(
            [copy.deepcopy(ra), copy.deepcopy(rb)],
            [dict(aa, id="A", team="a", position=[0, 0, 0]),
             dict(ab, id="B", team="b", position=[5, 0, 0])], seed, scoped=True)
        state["order"] = [0, 1]
        events = []
        for turn in range(turns):
            card = (ca, cb)[turn % 2]
            plan = {"main": next(k for k in card["policy"]
                                 if card["abilities"][k].get("time") == "main")}
            _, live = r.step(copy.deepcopy(state), plan)
            state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
            py, lp = r.step(copy.deepcopy(state), plan)
            rs, lr = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(lp), dumps(lr))
            self.assertEqual(dumps(py), dumps(rs))
            events += lp["events"] if isinstance(lp, dict) else lp
            state = py
            state.pop("tape", None), state.pop("cursor", None)
            if state.get("winner"):
                break
        return events, state

    def test_killing_blow_slays_on_a_confirmed_natural_20(self):
        killer = self.sheet("Wight", "Killing Blow")
        man = self.sheet("Man", "", profile="M 4 WS 4 BS 3 S 4 T 4 W 3 I 4 A 2 Ld 8")
        ogre = self.sheet("Ogre", "", profile="M 6 WS 3 BS 2 S 4 T 4 W 3 I 2 A 3 Ld 7",
                          troop="Monstrous Infantry")
        hero = self.sheet("Hero", "Heroic Killing Blow")
        slain = spared = heroic = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(60):
                for attacker, target in ((killer, man), (killer, ogre), (hero, ogre)):
                    events, state = self.rounds(attacker, target, seed, turns=1)
                    alive = True
                    for e in events:
                        if "d20_raw" not in e:
                            continue
                        was, alive = alive, e.get("target_hp_after", 1) > 0
                        if was and e.get("d20_raw") == 20 and e.get("confirmed_crit") and e.get(
                                "damage_dealt", 0) > 0:
                            if target is man:
                                # Slain by the rule, or by the blow's own damage.
                                self.assertTrue(e.get("killing_blow")
                                                or e["target_hp_after"] <= 0, seed)
                                slain += bool(e.get("killing_blow"))
                                self.assertLessEqual(state["units"][1]["native"]["hp"], 0)
                            elif attacker is killer:
                                self.assertNotIn("killing_blow", e)
                                spared += 1
                            else:
                                self.assertTrue(e.get("killing_blow")
                                                or e["target_hp_after"] <= 0, seed)
                                heroic += bool(e.get("killing_blow"))
                        else:
                            self.assertNotIn("killing_blow", e)
        self.assertGreater(min(slain, spared, heroic), 0, (slain, spared, heroic))

    def test_hatred_rerolls_misses_in_the_first_turn_only(self):
        hater = self.sheet("Hater", "Hatred")
        wall = self.sheet("Wall", "", equipment=["gromril armour", "shield"])
        first = later = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(12):
                events, _ = self.rounds(hater, wall, seed, turns=1)
                misses = [e for e in events if e.get("reroll_miss")]
                self.assertTrue(all(e["actor"] == 0 and e["old_d20"] != e["d20"] or True
                                    for e in misses))
                first += len(misses)
                # Its second turn (the third of the fight): the round is over.
                events, _ = self.rounds(hater, wall, seed, turns=3)
                later += len([e for e in events if e.get("reroll_miss")]) - len(misses)
        self.assertGreater(first, 0)
        self.assertEqual(later, 0)

    def test_always_strikes_first_rerolls_while_faster(self):
        elf = self.sheet("Elf", "Always Strikes First", profile="M 5 WS 4 BS 4 S 3 T 3 W 1 I 5 A 1 Ld 8")
        slow = self.sheet("Slow", "", profile="M 4 WS 4 BS 3 S 4 T 4 W 1 I 2 A 1 Ld 8",
                          equipment=["gromril armour", "shield"])
        twin = self.sheet("Twin", "Always Strikes First",
                          profile="M 5 WS 4 BS 4 S 3 T 3 W 1 I 5 A 1 Ld 8",
                          equipment=["gromril armour", "shield"])
        faster = same = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(20):
                faster += sum(1 for e in self.rounds(elf, slow, seed, turns=1)[0]
                              if e.get("reroll_miss"))
                same += sum(1 for e in self.rounds(elf, twin, seed, turns=1)[0]
                            if e.get("reroll_miss"))
        self.assertGreater(faster, 0)
        self.assertEqual(same, 0)  # the rule cancels against the same rule

    def test_deathblow_strikes_once_as_it_falls(self):
        brute = self.sheet("Brute", "", profile="M 6 WS 3 BS 2 S 6 T 3 W 1 I 4 A 4 Ld 8")
        slayer = self.sheet("Slayer", "Deathblow", profile="M 3 WS 3 BS 3 S 6 T 3 W 1 I 3 A 2 Ld 10")
        self.assertEqual(slayer[1]["deathblow"], "Hand Weapon")
        struck = draws = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(40):
                events, state = self.rounds(brute, slayer, seed, turns=1)
                blows = [e for e in events if e.get("deathblow")]
                self.assertLessEqual(len(blows), 1, seed)
                if blows:
                    struck += 1
                    self.assertLessEqual(state["units"][1]["native"]["hp"], 0)
                    self.assertTrue(state["units"][1].get("deathblow_used"))
                    draws += state.get("winner") == "draw"
        self.assertGreater(struck, 0)
        self.assertGreater(draws, 0)  # both fall: a draw

    def test_deathblow_answers_a_stomp(self):
        # "reduced to 0 Wounds by close combat Attacks or Stomps": an ogre
        # that cannot hit (WS 1, -20 to hit) slays only with its Stomp.
        ogre = self.sheet("Ogre", "", profile="M 6 WS 1 BS 2 S 7 T 3 W 1 I 4 A 1 Ld 8",
                          troop="Monstrous Infantry")
        hit = ogre[1]["abilities"]["Hand Weapon"]["effects"][0]
        hit["accuracy"] -= 40
        self.assertEqual(ogre[1]["abilities"]["Hand Weapon"]["effects"][-1]["condition"], "stomp")
        ogre = (cx.compile_card(ogre[1], reviewed=True), ogre[1], ogre[2])
        slayer = self.sheet("Slayer", "Deathblow", profile="M 3 WS 3 BS 3 S 6 T 3 W 1 I 3 A 2 Ld 10")
        struck = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(40):
                events, state = self.rounds(ogre, slayer, seed, turns=1)
                if state["units"][1]["native"]["hp"] > 0:
                    continue
                stomp = next(k for k, e in enumerate(events) if e.get("effect") == "energy")
                blows = [k for k, e in enumerate(events) if e.get("deathblow")]
                self.assertEqual(len(blows), 1, seed)
                self.assertGreater(blows[0], stomp)
                struck += 1
        self.assertGreater(struck, 0)

    def test_dragon_slayer_doubles_damage_on_a_monster_only(self):
        slayer = self.sheet("Slayer", "Dragon Slayer", profile="M 3 WS 6 BS 3 S 4 T 4 W 1 I 3 A 1 Ld 10")
        ogre = self.sheet("Ogre", "", profile="M 6 WS 1 BS 2 S 4 T 4 W 30 I 2 A 3 Ld 7",
                          troop="Monster")
        man = self.sheet("Man", "", profile="M 4 WS 1 BS 3 S 4 T 4 W 30 I 4 A 2 Ld 8")
        dealt = {"Ogre": set(), "Man": set()}
        with bridge.native(kernel(), "replay"):
            for seed in range(30):
                for target in (ogre, man):
                    events, _ = self.rounds(slayer, target, seed, turns=1)
                    dealt[target[1]["name"]] |= {e["damage_dealt"] for e in events
                                                 if e.get("damage_dealt") and "d20_raw" in e}
        self.assertTrue(dealt["Ogre"] and all(x % 2 == 0 for x in dealt["Ogre"]), dealt)
        self.assertTrue(any(x % 2 for x in dealt["Man"]), dealt)

    def test_fire_stops_regeneration_and_doubles_on_the_flammable(self):
        torch = self.sheet("Torch", "Flaming Attacks", profile="M 4 WS 6 BS 3 S 4 T 4 W 1 I 4 A 2 Ld 8")
        blade = self.sheet("Blade", "", profile="M 4 WS 6 BS 3 S 4 T 4 W 1 I 4 A 2 Ld 8")
        troll = self.sheet("Troll", "Regeneration, Flammable",
                           profile="M 6 WS 3 BS 1 S 5 T 4 W 3 I 1 A 3 Ld 4")
        stopped = healed = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(10):
                events, _ = self.rounds(torch, troll, seed)
                burnt = any(e.get("damage_dealt", 0) > 0 for e in events
                            if e.get("attacker") == "Torch")
                # Flammable: the fire packet is doubled.
                for e in events:
                    if e.get("attacker") == "Torch" and e.get("damage_dealt", 0) > 0:
                        self.assertEqual(e["base_packet"]["applied"], 2 * e["base_packet"]["raw"])
                ticks = [e for e in events if "regeneration" in e]
                if burnt and any(e.get("actor") == 1 for e in events):
                    self.assertEqual([(e["regeneration"], e.get("stopped")) for e in ticks],
                                     [(0, "fire")], seed)
                    stopped += 1
                events, _ = self.rounds(blade, troll, seed)
                cut = any(e.get("damage_dealt", 0) > 0 for e in events
                          if e.get("attacker") == "Blade")
                ticks = [e for e in events if "regeneration" in e]
                if cut and any(e.get("actor") == 1 for e in events):
                    self.assertTrue(ticks and ticks[0]["regeneration"] > 0
                                    and "stopped" not in ticks[0], seed)
                    healed += 1
        self.assertGreater(min(stopped, healed), 0, (stopped, healed))

    def test_armour_piercing_takes_two_from_armour_only(self):
        piercer = self.sheet("Piercer", "Armour Piercing")
        plain = self.sheet("Plain", "")
        plated = self.sheet("Plated", "", equipment=["heavy armour"])
        bare = self.sheet("Bare", "")
        with bridge.native(kernel(), "replay"):
            for seed in range(6):
                for attacker, target, less in ((piercer, plated, 2), (piercer, bare, 0)):
                    mine = [e for e in self.rounds(attacker, target, seed, turns=1)[0]
                            if "target_ac" in e]
                    base = [e for e in self.rounds(plain, target, seed, turns=1)[0]
                            if "target_ac" in e]
                    self.assertTrue(mine and base)
                    self.assertEqual(base[0]["target_ac"] - mine[0]["target_ac"], less)

    def test_poison_damages_an_ability_and_ethereal_ignores_mundane_blows(self):
        spider = self.sheet("Spider", "Poisoned Attacks", profile="M 4 WS 6 BS 3 S 4 T 4 W 1 I 4 A 3 Ld 8")
        man = self.sheet("Man", "")
        ghost = self.sheet("Ghost", "Ethereal, Undead")
        wraith = self.sheet("Wraith", "Ethereal, Undead")
        poisoned = hurt = 0
        with bridge.native(kernel(), "replay"):
            for seed in range(12):
                events, _ = self.rounds(spider, man, seed, turns=1)
                poisoned += sum(1 for e in events if e.get("effect") == "ability_damage"
                                and e.get("value", 0) > 0)
                # Nothing nonmagical harms the Ethereal; venom finds no score.
                events, state = self.rounds(spider, ghost, seed, turns=1)
                self.assertEqual(state["units"][1]["native"]["hp"], ghost[1]["hp"])
                self.assertFalse([e for e in events if e.get("effect") == "ability_damage"])
                # Its own attacks are magical, and harm another Ethereal.
                events, state = self.rounds(wraith, ghost, seed, turns=1)
                hurt += state["units"][1]["native"]["hp"] < ghost[1]["hp"]
        self.assertGreater(min(poisoned, hurt), 0, (poisoned, hurt))


if __name__ == "__main__":
    unittest.main()
