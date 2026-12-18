"""3.5 Codex creatures (families creature and epic_monster) as fight cards.

The committed table (scripts/importers/data/codex_dnd35_creature/) holds only
engine rules and a sha256 of each row's private full text. These tests run
from that table alone; when the private export is present (CODEX_EXPORT, or
the default private/codex-build path) its rows are also re-parsed and checked
against the committed cards and hashes.
"""

import copy
import json
import os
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
from importers import codex_dnd35_creature as cx  # noqa: E402
from importers.codex_dnd35_creature_lib import statblock  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT")
              or ROOT.parent / "private" / "codex-build" / "engine_data.json")


def dumps(x):
    return json.dumps(x, sort_keys=True)


def kinds(card):
    """The effect kinds a card exercises, for spreading the parity sample."""
    out = set()
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            out.add(e["op"] + (" full" if rule.get("full_round") else ""))
            for k in ("damage_kind", "riders", "touch", "nonlethal_packets", "cone", "ranged"):
                if k in e:
                    out.add(k)
            if e.get("critical", 20) < 20:
                out.add("threat range")
            if e.get("multiplier", 2) > 2:
                out.add("multiplier")
            if len(e.get("offsets", [0])) > 1:
                out.add("several swings")
    if card.get("resistance"):
        out.add("resistance")
    if card.get("sr"):
        out.add("sr")
    return out


def parity_sample(n_per_kind=12):
    """Row keys spread across effect kinds: up to n_per_kind rows per kind."""
    seen, picked = Counter(), []
    for key in sorted(cx.table()):
        ks = kinds(cx.table()[key]["rule"])
        if any(seen[k] < n_per_kind for k in ks):
            picked.append(key)
            seen.update(ks)
    return picked, seen


class Table(unittest.TestCase):
    def test_every_committed_rule_validates_and_compiles(self):
        self.assertGreater(len(cx.table()), 550)
        for key, entry in cx.table().items():
            with self.subTest(row=key):
                self.assertIn(set(entry), ({"sha256", "rule", "actor", "params"},
                                           {"sha256", "rule", "actor", "params", "repair"},
                                           {"sha256", "rule", "actor", "params", "repair", "row"}))
                self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
                if "repair" in entry:
                    # A clean scan's receipt: its hash and file/line (or, for a
                    # reading of the printed page, the PDF page), never its text.
                    self.assertLessEqual(set(entry["repair"]),
                                         {"sha256", "source", "confirmed", "base_attack"})
                    self.assertRegex(entry["repair"]["sha256"], r"^[0-9a-f]{64}$")
                    self.assertRegex(entry["repair"]["source"], r" (line|pdf index) \d+(-\d+)?$")
                    self.assertLessEqual(set(entry["repair"].get("confirmed", [])),
                                         set(statblock.CONFIRMABLE))
                    if "base_attack" in entry["repair"]:
                        # Stated by a hand reading for a 3.0 block of class
                        # Hit Dice: the card carries it and says so.
                        self.assertTrue(entry["repair"]["source"].startswith(cx.HAND))
                        self.assertEqual(entry["rule"]["bab"], entry["repair"]["base_attack"])
                        self.assertTrue(any("stated by the hand reading" in x
                                            for x in entry["rule"]["omitted"]))
                if "row" in entry:
                    # Another creature of a row's printed table: a hand reading,
                    # tied to that row, under a name no row has.
                    self.assertTrue(entry["repair"]["source"].startswith(cx.HAND))
                    self.assertNotEqual(entry["row"], key)
                    self.assertNotIn(key, cx.gaps())
                family, book, name = cx.base_key(key).split("|", 2)
                self.assertIn(family, cx.FAMILIES)
                pools = set(entry["rule"].get("pools", {}))
                self.assertTrue(entry["rule"]["abilities"])
                for rule in entry["rule"]["abilities"].values():
                    for e in rule["effects"]:
                        abilities.validate_effect(e, pools)
                # A row converts as a Codex identity only when every row
                # sharing its family, book and name converts.
                whole = cx.base_key(key) not in cx._partial()
                self.assertEqual(cx.codex_converted("35", family, book, name), whole)
                self.assertEqual(cx.codex_gap("35", family, book, name) is None, whole)

    def test_cards_compile_as_sheets(self):
        for key in sorted(cx.table())[::7]:
            with self.subTest(row=key):
                report = cx.creature_report(key)
                self.assertTrue(report["ready"], report["errors"])

    def test_no_private_text_is_committed(self):
        """Only rules, short feature labels and hashes: no string long enough
        to be rules prose."""
        def strings(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield k
                    yield from strings(v)
            elif isinstance(x, list):
                for v in x:
                    yield from strings(v)
            elif isinstance(x, str):
                yield x

        for path in (cx.RULES, cx.GAPS):
            data = json.loads(path.read_text(encoding="utf8"))
            longest = max(strings(data), key=len)
            self.assertLess(len(longest), 200, (path.name, longest[:80]))

    def test_rows_d35e_converts_stay_with_d35e(self):
        import d35e_import

        self.assertTrue(d35e_import.codex_converted("creature", "MM1", "Owlbear"))
        self.assertFalse(cx.codex_converted("35", "creature", "MM1", "Owlbear"))
        self.assertNotIn("creature|MM1|Owlbear", cx.table())
        for key in cx.table():
            self.assertFalse(d35e_import.codex_converted(*cx.base_key(key).split("|", 2)), key)

    def test_other_editions_and_families_are_not_claimed(self):
        key = next(iter(cx.table()))
        family, book, name = cx.base_key(key).split("|", 2)
        self.assertFalse(cx.codex_converted("5e", family, book, name))
        self.assertFalse(cx.codex_converted("35", "spell", book, name))

    def test_gaps_name_a_reason(self):
        self.assertGreater(len(cx.gaps()), 100)
        self.assertFalse(set(cx.gaps()) & set(cx.table()))
        for key, tag in cx.gaps().items():
            self.assertTrue(tag and isinstance(tag, str), key)

    def test_fighter_names(self):
        names = cx.creature_names()
        self.assertEqual(len(names), len(cx.table()))
        self.assertTrue(all(n.endswith("-cx") for n in names))
        report, actor, notes = cx.fight_sheet("storm-drake-cx")
        self.assertEqual(report["card"]["name"], "Storm Drake")
        self.assertEqual(actor, {"speed": 60, "reach": 15})
        self.assertIsNone(cx.fight_sheet("owlbear"))

    def test_hand_read_rows_and_table_mates_fight(self):
        """Rows read by hand from the printed page fight under the name the
        page prints; a creature printed beside a row, with no row of its own,
        is a fighter too."""
        names = cx.creature_names()
        # A row the Codex named by a subtype line, and one named by its type.
        self.assertEqual(names["fire-elemental-large-cx"], "creature|MM1|(Fire, Extraplanar)")
        self.assertEqual(names["boggle-cx"], "creature|MM2|Humanoid#2")
        # Table mates of the rows "Dread Linnorm" and "Ankylosaurus".
        self.assertEqual(cx.table()[names["gray-linnorm-cx"]]["row"], "creature|MM2|Dread Linnorm")
        self.assertIn("allosaurus-cx", names)
        # Racial plus class Hit Dice; a 3.0 block with no printed touch AC; a
        # printed base attack above the Hit Dice, confirmed on the page.
        card = cx.table()[names["bariaur-defender-of-ysgard-ranger-6-cx"]]["rule"]
        self.assertEqual((card["hd"], card["bab"]), (9, 9))
        card = cx.table()[names["primal-fire-elemental-cx"]]["rule"]
        self.assertTrue(any(x.startswith("touch AC 16 worked from") for x in card["omitted"]))
        entry = cx.table()[names["slinger-scorpion-cx"]]
        self.assertEqual(entry["repair"]["confirmed"], ["bab"])
        self.assertGreater(entry["rule"]["bab"], entry["rule"]["hd"])
        # MM2's sample half-golems are 1st-level fighters: base attack +1,
        # not the +0 of a 1 HD construct (a row and a table mate).
        for name in ("iron-half-golem-cx", "stone-half-golem-cx"):
            entry = cx.table()[names[name]]
            self.assertEqual((entry["rule"]["hd"], entry["rule"]["bab"]), (1, 1), name)
            self.assertEqual(entry["repair"]["base_attack"], 1)
        for name in ("gray-linnorm-cx", "fire-elemental-large-cx", "slinger-scorpion-cx"):
            report, actor, notes = cx.fight_sheet(name)
            self.assertTrue(report["ready"], name)
        self.assertEqual(cx.fight_sheet("gray-linnorm-cx")[0]["card"]["name"], "Gray Linnorm")
        self.assertIn("printed in the same table",
                      cx.fight_sheet("gray-linnorm-cx")[0]["card"]["source"])

    def test_recorded_gaps_keep_the_readers_reason(self):
        """Rows a reader checked against the page and could not recover carry
        that verdict, not the parser's first complaint."""
        hand = cx.hand_gaps()
        for key in ("creature|Draconomicon|Dragonnel", "epic_monster|Epic Level Handbook|Gloom",
                    "creature|MM1|Cryohydra", "creature|MM2|Construct"):
            self.assertEqual(cx.gaps()[key], hand[key]["gap"])
        for key, item in hand.items():
            self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
            self.assertLess(len(item["gap"]), 200, key)

    def test_fight_runs_a_codex_creature(self):
        import fight

        trace, final, skipped, engine = fight.run(["hobgoblin"], ["storm-drake-cx"], 3, True)
        self.assertIn(fight.winner(trace, final), ("Storm Drake", "Hobgoblin Warrior", "a", "b"))


class Parser(unittest.TestCase):
    """Synthetic stat blocks (no Codex text) in the two printed layouts."""

    OLD = "\n".join([
        "Test Beast",
        "Large Magical Beast",
        "Hit Dice: 6d10+18 (51 hp)",
        "Initiative: +2",
        "Speed: 40 ft. (8 squares), fly 60 ft. (poor)",
        "Armor Class: 17 (-1 size, +2 Dex, +6 natural), touch 11, flat-footed 15",
        "Base Attack/Grapple: +6/+15",
        "Attack: Bite +10 melee (2d6+5/19-20 plus 1d6 fire)",
        "Full Attack: Bite +10 melee (2d6+5/19-20 plus 1d6 fire) and 2 claws +5 melee",
        "(1d6+2)",
        "Space/Reach: 10 ft./10 ft.",
        "Special Attacks: Breath weapon, improved grab",
        "Special Qualities: Darkvision 60 ft., resistance to cold 10, spell resistance 15",
        "Saves: Fort +8, Ref +7, Will +3",
        "Abilities: Str 20, Dex 14, Con 16, Int 4, Wis 12, Cha 8",
        "Skills: Listen +6",
        "Breath Weapon (Su): 30-foot cone, once every 1d4 rounds, damage 6d6 fire,",
        "Reflex DC 16 half.",
        "Improved Grab (Ex): Text.",
    ])
    NEW = "\n".join([
        "Test Fiend",
        "CE Medium outsider (chaotic, evil, extraplanar)",
        "Init +7; Senses darkvision 60 ft.; Listen +9, Spot +9",
        "AC 22, touch 13, flat-footed 19",
        "(+3 Dex, +9 natural)",
        "hp 85 (10 HD); DR 10/good",
        "Immune electricity, poison",
        "Resist acid 10, cold 10, fire 10; SR 20",
        "Fort +10, Ref +10, Will +8",
        "Speed 30 ft. (6 squares)",
        "Melee +1 longsword +15/+10 (1d8+6/19-20) and",
        "bite +9 (1d6+2)",
        "Space 5 ft.; Reach 5 ft.",
        "Base Atk +10; Grp +14",
        "Abilities Str 18, Dex 17, Con 16, Int 10, Wis 12, Cha 14",
    ])

    def test_old_layout(self):
        card, actor, gaps = statblock.parse(self.OLD, "Test Beast")
        self.assertEqual((card["hp"], card["hd"], card["ac"], card["touch"], card["bab"],
                          card["initiative"], card["sr"]), (51, 6, 17, 11, 6, 2, 15))
        self.assertEqual(card["saves"], dict(fort=8, ref=7, will=3))
        self.assertEqual(card["resistance"], {"cold": 10})
        self.assertEqual(actor, {"speed": 40, "reach": 10})
        bite = card["abilities"]["Bite"]["effects"][0]
        self.assertEqual(bite, dict(op="profile", accuracy=10, dice="2d6", bonus=5, critical=19,
                                    multiplier=2, riders=[dict(kind="fire", value="1d6")],
                                    power_category="natural", offsets=[0]))
        full = card["abilities"]["Full Attack"]
        self.assertTrue(full["full_round"])
        self.assertEqual(full["effects"][1]["offsets"], [0, 0])
        self.assertEqual(full["effects"][1]["accuracy"], 5)
        breath = card["abilities"]["Breath weapon"]
        self.assertEqual(breath["effects"], [dict(op="energy", value="6d6", kind="fire",
                                                  target="other", save="ref", dc=16, half=True,
                                                  cone=30)])
        # "once every 1d4 rounds": the rolled lock, not a once-per-encounter pool.
        self.assertEqual(breath["recharge"], {"rounds": "1d4"})
        self.assertNotIn("cost", breath)
        self.assertNotIn("pools", card)
        self.assertTrue(any("improved grab" in x for x in card["omitted"]))

    def test_new_layout(self):
        card, actor, gaps = statblock.parse(self.NEW, "Test Fiend")
        self.assertEqual((card["hp"], card["hd"], card["ac"], card["bab"], card["sr"]),
                         (85, 10, 22, 10, 20))
        self.assertEqual(card["resistance"], {"acid": 10, "cold": 10, "electricity": "immune",
                                              "fire": 10})
        full = card["abilities"]["Full Attack"]["effects"]
        self.assertEqual(full[0]["offsets"], [0, -5])
        self.assertEqual((full[0]["dice"], full[0]["bonus"], full[0]["critical"]), ("1d8", 6, 19))
        self.assertIn("DR 10/good", card["omitted"])

    def old_block(self, **lines):
        """The OLD fixture with whole lines replaced by label."""
        out = []
        for line in self.OLD.split("\n"):
            label = line.split(":")[0]
            out.append(lines.pop(label, line))
        self.assertFalse(lines)
        return "\n".join(out)

    def test_racial_and_class_hit_dice_add_up(self):
        """"3d8+3 plus 6d8+6 (49 hp)" is 9 Hit Dice: a base attack of +9 is
        not above them."""
        self.assertEqual(statblock.hit_dice("3d8+3 plus 6d8+6 ("), 9)
        self.assertEqual(statblock.hit_dice("6d8+6d8+72 ("), 12)
        self.assertEqual(statblock.hit_dice("7d8 + 7d10 + 28 ("), 14)
        self.assertEqual(statblock.hit_dice("1/2 d8 ("), 1)
        text = self.old_block(**{"Hit Dice": "Hit Dice: 3d8+9 plus 6d8+18 (67 hp)",
                                 "Base Attack/Grapple": "Base Attack/Grapple: +9/+18"})
        card, _, _ = statblock.parse(text, "Test Beast")
        self.assertEqual((card["hd"], card["hp"], card["bab"]), (9, 67, 9))
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse(self.old_block(**{"Base Attack/Grapple": "Base Attack/Grapple: +9/+18"}),
                            "Test Beast")
        self.assertIn("base attack exceeds the Hit Dice", ctx.exception.tag)

    def test_3_0_armor_class_line_without_touch(self):
        """An Epic Level Handbook AC line prints the total and its parts only:
        touch AC is the total less armor, shield and natural armor."""
        bare = "Armor Class: 20 (-1 size, +2 Dex, +6 natural, +3 deflection)"
        card, _, _ = statblock.parse(self.old_block(**{"Armor Class": bare}), "Test Beast")
        self.assertEqual((card["ac"], card["touch"]), (20, 14))
        self.assertIn("touch AC 14 worked from the printed AC components (a 3.0 block prints no "
                      "touch AC)", card["omitted"])
        # Parts that do not reach the total are a misread, as on any AC line.
        wrong = "Armor Class: 22 (-1 size, +2 Dex, +6 natural, +3 deflection)"
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse(self.old_block(**{"Armor Class": wrong}), "Test Beast")
        self.assertIn("AC components disagree", ctx.exception.tag)
        # No parts at all: nothing to work the touch AC from.
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse(self.old_block(**{"Armor Class": "Armor Class: 20"}), "Test Beast")
        self.assertIn("armor class not in stat-block form", ctx.exception.tag)
        # A touch AC below 0 is still the engine's named gap.
        low = "Armor Class: 9 (-8 size, -3 Dex, +10 natural)"
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse(self.old_block(**{"Armor Class": low}), "Test Beast")
        self.assertEqual(ctx.exception.tag, "needs primitive: negative touch AC")

    def test_3_0_block_with_class_dice_needs_a_printed_base_attack(self):
        lines = [x for x in self.OLD.split("\n") if not x.startswith("Base Attack")]
        lines[2] = "Hit Dice: 6d10+18 plus 4d8+12 (81 hp)"
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse("\n".join(lines), "Test Beast")
        self.assertIn("no base attack printed for a 3.0 block with class Hit Dice",
                      ctx.exception.tag)
        lines[2] = "Hit Dice: 6d10+18 (51 hp)"
        card, _, _ = statblock.parse("\n".join(lines), "Test Beast")
        self.assertEqual(card["bab"], 6)  # magical beast: one per Hit Die

    def test_hand_confirmed_values_pass_their_guard(self):
        """A printed base attack above the Hit Dice is refused as a misread
        unless a hand reading of the page confirmed it."""
        text = self.old_block(**{"Base Attack/Grapple": "Base Attack/Grapple: +9/+18"})
        with self.assertRaises(statblock.Unsupported):
            statblock.parse(text, "Test Beast")
        card, _, _ = statblock.parse(text, "Test Beast", confirmed=("bab",))
        self.assertEqual(card["bab"], 9)
        self.assertIn("base attack +9 at 6 HD is as the page prints it (hand-checked)",
                      card["omitted"])
        high = self.old_block(Saves="Saves: Fort +28, Ref +7, Will +3")
        with self.assertRaises(statblock.Unsupported):
            statblock.parse(high, "Test Beast")
        card, _, _ = statblock.parse(high, "Test Beast", confirmed=("saves",))
        self.assertEqual(card["saves"]["fort"], 28)
        with self.assertRaises(ValueError):
            statblock.parse(text, "Test Beast", confirmed=("armor",))

    def test_a_hand_reading_states_the_base_attack_of_class_dice(self):
        """A 3.0 block prints no base attack; when its Hit Dice are class
        levels the type table is wrong, and a hand reading states the value."""
        lines = [x for x in self.OLD.split("\n") if not x.startswith("Base Attack")]
        text = "\n".join(lines)
        card, _, _ = statblock.parse(text, "Test Beast")
        self.assertEqual(card["bab"], 6)
        self.assertTrue(any("derived from 6 HD" in x for x in card["omitted"]))
        card, _, _ = statblock.parse(text, "Test Beast", base_attack=4)
        self.assertEqual(card["bab"], 4)
        self.assertIn("base attack +4 stated by the hand reading of the page (3.0 block prints "
                      "none; its 6 HD are class levels, which the type table does not cover)",
                      card["omitted"])
        self.assertFalse(any("derived from" in x for x in card["omitted"]))
        # Racial plus class dice are no longer refused once the value is stated.
        lines[2] = "Hit Dice: 6d10+18 plus 4d8+12 (81 hp)"
        card, _, _ = statblock.parse("\n".join(lines), "Test Beast", base_attack=9)
        self.assertEqual((card["hd"], card["bab"]), (10, 9))
        # A stated value is still held to the Hit Dice, and a block that
        # prints its own base attack refuses one.
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse(text, "Test Beast", base_attack=7)
        self.assertIn("base attack exceeds the Hit Dice", ctx.exception.tag)
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse(self.OLD, "Test Beast", base_attack=6)
        self.assertIn("states a base attack that the block prints itself", ctx.exception.tag)
        for bad in (-1, "1", True, 1.0):
            with self.assertRaises(ValueError):
                statblock.parse(text, "Test Beast", base_attack=bad)

    def test_vile_damage_is_hit_point_damage(self):
        text = self.old_block(**{
            "Attack": "Attack: Claw +10 melee (1d6 vile)",
            "Full Attack": "Full Attack: 2 claws +10 melee (1d6 vile)\n(skip)"})
        text = text.replace("\n(skip)\n(1d6+2)", "")
        card, _, _ = statblock.parse(text, "Test Beast")
        claw = card["abilities"]["Claw"]["effects"][0]
        self.assertEqual((claw["dice"], claw["bonus"]), ("1d6", 0))
        self.assertNotIn("damage_kind", claw)
        self.assertTrue(any("vile damage is dealt as ordinary damage" in x for x in card["omitted"]))

    def test_strength_bonus_stays_in_a_bow_s_name(self):
        """"longbow (+4 Str bonus) +11/+6 ranged" is one entry with two shots."""
        alts = statblock.alternatives(
            "2 claws +8 melee (1d4+1) or masterwork composite longbow (+4 Str bonus) +11/+6 "
            "ranged (1d8+4/x3)")
        self.assertEqual(len(alts), 2)
        item = statblock.parse_item(alts[1][0])
        self.assertEqual((item["bonuses"], item["mode"]), ([11, 6], "ranged"))
        # A size variant printed with no connector is still split.
        self.assertEqual(len(statblock.alternatives(
            "Greatclub +16 melee (2d8+10) Rock +8 ranged (2d6+7)")), 2)

    def test_unreadable_blocks_name_a_gap(self):
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse("Some prose with no stat block.", "X")
        self.assertTrue(ctx.exception.tag.startswith("source:"))


class HandReadings(unittest.TestCase):
    """The hand-correction path with synthetic rows and store entries (no
    Codex text, no private store)."""

    def setUp(self):
        from importers import _source_repair

        self.repairs = _source_repair
        self.clean = Parser.OLD
        # The row's own text: the same block with its labels lost.
        self.row = dict(fam="creature", book="Test Book", name="(Fire, Test)", sys="D&D 3.5e",
                        full="(Fire, Test)\n6d10+18 (51 hp)\n+2\n40 ft.")

    def entry(self, text=None, **more):
        return dict(self.repairs.entry(self.row["full"], text or self.clean,
                                       cx.HAND + " read from the printed page: Test.pdf pdf index 1"),
                    **more)

    def test_a_hand_reading_names_the_card(self):
        entry, gap = cx.convert_row(self.row, self.entry(creature="Test Beast, Large"))
        self.assertIsNone(gap)
        self.assertEqual(entry["rule"]["name"], "Test Beast, Large")
        self.assertEqual(entry["sha256"], cx.digest(self.row["full"]))
        self.assertEqual(set(entry["repair"]), {"sha256", "source"})
        # The fighter is named for the card, not for the row's stray line.
        table = {"creature|Test Book|(Fire, Test)": entry}
        self.assertEqual(cx.fighter_slugs(table),
                         {"test-beast-large-cx": "creature|Test Book|(Fire, Test)"})
        self.assertEqual(cx.fighter_slugs(list(table)),
                         {"fire-test-cx": "creature|Test Book|(Fire, Test)"})

    def test_a_reading_made_for_other_text_does_not_apply(self):
        other = dict(self.row, full=self.row["full"] + "\nchanged")
        entry, gap = cx.convert_row(other, self.entry())
        self.assertIsNone(entry)
        self.assertTrue(gap.startswith("source:"))

    def test_a_confirmed_guard_is_in_the_receipt(self):
        text = self.clean.replace("Base Attack/Grapple: +6/+15", "Base Attack/Grapple: +9/+18")
        entry, gap = cx.convert_row(self.row, self.entry(text))
        self.assertEqual(gap, "source: base attack exceeds the Hit Dice (OCR or misprint)")
        entry, gap = cx.convert_row(self.row, self.entry(text, confirmed=["bab"]))
        self.assertEqual(entry["rule"]["bab"], 9)
        self.assertEqual(entry["repair"]["confirmed"], ["bab"])
        # Only a hand reading can confirm: a found scan cannot.
        found = dict(self.entry(text, confirmed=["bab"]), source="_text/Test.md line 4")
        self.assertIsNone(cx.convert_row(self.row, found)[0])

    def test_a_stated_base_attack_is_in_the_receipt(self):
        text = "\n".join(x for x in self.clean.split("\n") if not x.startswith("Base Attack"))
        entry, gap = cx.convert_row(self.row, self.entry(text))
        self.assertEqual(entry["rule"]["bab"], 6)  # the type table
        self.assertEqual(set(entry["repair"]), {"sha256", "source"})
        entry, gap = cx.convert_row(self.row, self.entry(text, base_attack=4))
        self.assertEqual(entry["rule"]["bab"], 4)
        self.assertEqual(entry["repair"]["base_attack"], 4)
        # Only a hand reading can state it: a found scan keeps the type table.
        found = dict(self.entry(text, base_attack=4), source="_text/Test.md line 4")
        entry, gap = cx.convert_row(self.row, found)
        self.assertEqual(entry["rule"]["bab"], 6)
        self.assertNotIn("base_attack", entry["repair"])
        # A table mate carries it too.
        mate = self.entry(text, base_attack=4, row="creature|Test Book|(Fire, Test)")
        extra = cx._extras([self.row], {"creature|Test Book|Test Beast, Huge": mate},
                           set())["creature|Test Book|Test Beast, Huge"]
        self.assertEqual((extra["rule"]["bab"], extra["repair"]["base_attack"]), (4, 4))

    def test_a_clean_reading_that_needs_a_primitive_says_so(self):
        text = self.clean.replace("Space/Reach: 10 ft./10 ft.", "Space/Reach: 2.5 ft./0 ft.")
        entry, gap = cx.convert_row(self.row, self.entry(text))
        self.assertIsNone(entry)
        self.assertEqual(gap, "needs primitive: 0-ft reach (entering a foe's square)")

    def test_table_mates_become_cards_of_their_own(self):
        mate = self.entry(self.clean.replace("6d10+18 (51 hp)", "8d10+24 (68 hp)")
                          .replace("+6/+15", "+8/+17"), row="creature|Test Book|(Fire, Test)")
        store = {"creature|Test Book|(Fire, Test)": self.entry(creature="Test Beast, Large"),
                 "creature|Test Book|Test Beast, Huge": mate}
        rows = [self.row]
        # The entry for a table mate is not the row's own repair.
        self.assertEqual(cx.convert_row(self.row, mate)[0], None)
        extras = cx._extras(rows, store, {"creature|Test Book|(Fire, Test)"})
        self.assertEqual(list(extras), ["creature|Test Book|Test Beast, Huge"])
        extra = extras["creature|Test Book|Test Beast, Huge"]
        self.assertEqual((extra["rule"]["name"], extra["rule"]["hp"], extra["rule"]["hd"]),
                         ("Test Beast, Huge", 68, 8))
        self.assertEqual(extra["row"], "creature|Test Book|(Fire, Test)")
        self.assertEqual(extra["sha256"], cx.digest(self.row["full"]))
        # A name the Codex has a row for, or that D35E already fights, is left alone.
        named = dict(self.row, name="Test Beast, Huge", full="other text")
        self.assertEqual(cx._extras(rows + [named], store, set()), {})
        owl = {"creature|Test Book|Owlbear": mate}
        self.assertEqual(cx._extras(rows, owl, set()), {})
        # A reading whose row text has changed no longer applies.
        self.assertEqual(cx._extras([dict(self.row, full="new text")], store, set()), {})


@unittest.skipUnless(EXPORT.is_file(), "private Codex export not present")
class AgainstExport(unittest.TestCase):
    def test_committed_hashes_match_the_export(self):
        self.assertEqual(cx.verify(EXPORT), [])

    def test_committed_cards_are_the_parser_output(self):
        import rule_sources

        from importers import _source_repair

        repairs = _source_repair.load(cx.NAME)
        for key, row in cx._keyed(rule_sources.exported(EXPORT)):
            if key in cx.table() and cx.digest(row.get("full") or "") == cx.table()[key]["sha256"]:
                if "repair" in cx.table()[key] and key not in repairs:
                    continue  # the private clean scan is not on this machine
                entry, _ = cx.convert_row(row, repairs.get(key))
                self.assertEqual(dumps(entry["rule"]), dumps(cx.table()[key]["rule"]), key)
        if repairs:
            mates = {k: v for k, v in cx.table().items() if "row" in v}
            rows = set(cx.table()) | set(cx.gaps())
            built = cx._extras(rule_sources.exported(EXPORT), repairs, rows - set(mates))
            self.assertEqual(dumps(built), dumps(mates))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Parity(unittest.TestCase):
    """Converted creatures' rules against the control hobgoblin: identical on
    the Python reference and the Rust kernel on the same dice tape."""

    def test_converted_creatures_match_on_the_kernel(self):
        exe = kernel()
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        keys, seen = parity_sample()
        self.assertGreaterEqual(len(keys), 40)
        turns, rows = 0, set()
        with bridge.native(exe, "replay"):
            for key in keys:
                report = cx.creature_report(key)
                self.assertTrue(report["ready"], (key, report["errors"]))
                labels = list(report["card"]["abilities"])
                for label in labels:
                    with self.subTest(row=key, rule=label):
                        state = r.start(
                            [report, copy.deepcopy(hob)],
                            [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"],
                                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
                            0, scoped=True,
                        )
                        state["order"] = [0, 1]
                        state["units"][1]["native"]["hp"] = 400
                        plan = {"main": label}
                        if report["card"]["abilities"][label]["effects"][0]["op"] == "energy":
                            plan["target"] = "Hob"
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                        turns += 1
                        rows.add(key)
        self.assertGreaterEqual(len(rows), 40)
        for k in ("profile", "profile full", "riders", "threat range", "several swings",
                  "multiplier", "energy", "cone", "ranged", "resistance", "sr"):
            self.assertGreater(seen[k], 0, k)


if __name__ == "__main__":
    unittest.main()
