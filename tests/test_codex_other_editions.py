"""5e and AD&D 2e Codex rows (creatures, spells, items, psionics) as engine rules.

The committed tables hold engine rules, parsed stat-block numbers and the
sha256 of each row's private Codex text; these tests need no export. With the
owner's export present the receipts are checked against it as well.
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
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from scripts import importers  # noqa: E402
from scripts.importers import codex_other_editions as c  # noqa: E402
from scripts.importers import dnd5e as d  # noqa: E402
from scripts.importers.codex_other_editions_lib import statblock5e  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT", c.EXPORT))
DD = "Diabolical Designs (5e, 3pp)"
PSI = "Complete Psionics Handbook (2e)"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def spread(items, n):
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[int(k * step)] for k in range(n)]


def split(key):
    return key.split("|", 2)


def entry_cost(entry):
    return {"slot": 1} if entry.get("needs_cost") else None


class Tables(unittest.TestCase):
    def test_registered_as_an_importer(self):
        self.assertIn(c, importers.converters())
        self.assertEqual(c.NAME, "codex_other_editions")

    def test_every_row_has_a_receipt_and_one_status(self):
        rules, gaps, beasts = c.table("rules"), c.table("gaps"), c.table("creatures")
        self.assertFalse(set(rules) & set(gaps))
        for key, entry in {**rules, **gaps, **beasts}.items():
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$", key)
            self.assertIn(split(key)[0], c.EDITION)
        for key, entry in beasts.items():
            self.assertEqual("record" in entry, "gap" not in entry, key)
        for key, entry in gaps.items():
            self.assertTrue(entry["gap"].strip(), key)

    def test_committed_tables_carry_no_rules_text(self):
        """Only engine rules, numbers, names and short notes: no string in
        the data is long enough to be a passage of the private text."""
        for name in ("rules", "gaps", "creatures"):
            text = (c.DATA / (name + ".json")).read_text(encoding="utf8")
            for s in re.findall(r'"((?:[^"\\]|\\.)*)"', text):
                self.assertLess(len(s), 200, (name, s[:80]))

    def test_every_translated_rule_validates(self):
        for key in c.table("rules"):
            with self.subTest(row=key):
                self.assertIsNone(c._entry_valid(key))
        kinds = Counter()
        for key, entry in c.table("rules").items():
            family, book, name = split(key)
            rule, _ = c.compile_entry(family, book, name, cost=entry_cost(entry))
            for e in rule["effects"]:
                kinds[e["op"] if e["op"] != "check" else "check/" + e["effects"][0]["op"]] += 1
        for op in ("profile", "energy", "mod", "dodge_ac", "check/profile", "check/mod",
                   "check/heal"):
            self.assertIn(op, kinds)

    def test_counts(self):
        s = c.summary()
        self.assertGreaterEqual(s["dnd5e_creature"]["converted"], 452)
        self.assertGreaterEqual(s["dnd5e_item"]["converted"], 134)
        self.assertGreaterEqual(s["dnd5e_spell"]["converted"], 21)
        self.assertGreaterEqual(s["ad2e_psionic"]["converted"], 6)
        self.assertGreaterEqual(s["ad2e_spell"]["converted"], 5)


class Contract(unittest.TestCase):
    def test_converted_and_gap(self):
        self.assertTrue(c.codex_converted("5e", "dnd5e_spell", DD, "Abyssal Burst"))
        self.assertTrue(c.codex_converted("ad&d 2e", "ad2e_psionic", PSI, "Displacement"))
        self.assertFalse(c.codex_converted("5e", "dnd5e_spell", DD, "Abyssal Grasp"))
        self.assertEqual(c.codex_gap("5e", "dnd5e_spell", DD, "Abyssal Grasp"),
                         "needs primitive: Strength saving throw")
        self.assertFalse(c.codex_converted("ad&d 2e", "dnd5e_spell", DD, "Abyssal Burst"))
        self.assertEqual(c.codex_gap("4e", "dnd4e_creature", "Monster Manual", "Kobold Minion"),
                         c.NO_TEXT_4E)
        self.assertIsNone(c.codex_gap("5e", "dnd5e_item", "No Such Book", "No Such Item"))

    def test_rows_the_srd_importer_converts_are_left_to_it(self):
        """No committed creature is one dnd5e.py already converts, and a
        Codex SRD row (here the hobgoblin of the SRD) is not claimed."""
        srd = d.records("Monsters")
        for key in c.table("creatures"):
            _, book, name = split(key)
            if d.key(name) in srd:
                with self.subTest(row=key):
                    self.assertFalse(d.codex_converted("5e", "dnd5e_creature", book, name))
        self.assertFalse(c.codex_converted("5e", "dnd5e_creature", "SRD 5.1", "Hobgoblin"))

    def test_scores_on_one_line(self):
        """The six scores printed on one line after the header (tab or space
        separated) are read, and a printed modifier that disagrees with its
        score is not taken for one."""
        block = ("Armor Class 16 (studded leather armor)\nHit Points 91 (14d8 + 28)\n"
                 "STR\tDEX\tCON\tINT\tWIS\tCHA\n\t11 (+0)\t18 (+4)\t14 (+2)\t"
                 "11 (+0)\t12 (+1)\t15 (+2)\n")
        self.assertEqual(statblock5e.scores_after_header(block), [11, 18, 14, 11, 12, 15])
        self.assertEqual(statblock5e.scores_after_header(block.replace("18 (+4)", "18 (+7)")), [])

    def test_repaired_creatures_keep_only_receipts(self):
        """A creature parsed from a private source repair commits the repair's
        sha256 and place, never its text, and compiles as a fighter."""
        repaired = {k: e for k, e in c.table("creatures").items() if "repair" in e}
        self.assertGreaterEqual(len(repaired), 59)
        for key, entry in repaired.items():
            with self.subTest(row=key):
                self.assertEqual(set(entry["repair"]), {"sha256", "source"})
                self.assertRegex(entry["repair"]["sha256"], r"^[0-9a-f]{64}$")
        report, _ = c.creature_report("The Book of Many Things (5e)", "AunNozcr")
        self.assertTrue(report["ready"])
        self.assertIn("Heat Regeneration: special ability", report["card"]["omitted"])

    def test_fighter_names_are_stable(self):
        """Creatures converted before keep their fighter names when a row
        that sorts earlier (another book's Asmodeus or Bel) newly converts."""
        names = c.fighter_names()
        self.assertEqual(names["5e-asmodeus"],
                         ("Dante's Guide to Hell: Monster Manual (5e, 3pp)", "Asmodeus"))
        self.assertEqual(names["asmodeus-5ex"], ("Chains of Asmodeus (5e, 3pp)", "Asmodeus"))
        self.assertEqual(names["5e-bel"], ("Chains of Asmodeus (5e, 3pp)", "Bel"))
        self.assertEqual(names["bel-5ex"], ("Baldur's Gate: Descent into Avernus (5e)", "BEL"))

    def test_spell_dc_item(self):
        rule, receipt = c.compile_entry("dnd5e_item", DD, "Grimoire of Fiendish Power")
        self.assertEqual({(e["stat"], e["value"]) for e in rule["effects"]},
                         {("spell_dc", 2), ("fort", 1), ("ref", 1), ("will", 1)})
        self.assertTrue(any("spell attack" in o for o in receipt["omitted"]))
        self.assertTrue(c.codex_gap("5e", "dnd5e_item",
                                    "Mordenkainen's Tome of Marvelous Magic (5e, 3pp)",
                                    "Medallion of Gargoyles").startswith(
                                        "needs primitive: summoning from an item"))

    def test_converted_creatures_compile(self):
        names = c.fighter_names()
        self.assertGreaterEqual(len(names), 430)
        for fighter, (book, name) in spread(sorted(names.items()), 25):
            with self.subTest(creature=name):
                report, actor = c.creature_report(book, name)
                self.assertTrue(report["ready"], report["errors"])
                self.assertTrue(report["card"]["abilities"])
                self.assertGreater(actor["speed"], 0)

    def test_fighter_names_do_not_shadow_other_fighters(self):
        import fight

        names = c.fighter_names()
        self.assertFalse(set(names) & {*fight.CAMPAIGN, *fight.FILES, *fight.EDITIONS})
        self.assertFalse(set(names) & set(d.fighter_names()))
        for name in names:
            self.assertTrue(name.startswith("5e-") or re.search(r"-5ex(-\d+)?$", name), name)

    def test_fight_sheet_finds_codex_creatures(self):
        import fight

        report, actor = fight.sheet("5e-merregon", {})
        self.assertTrue(report["ready"])
        self.assertIn("Halberd", report["card"]["abilities"])
        self.assertIsNone(c.fighter("5e-no-such-thing"))

    def test_control_sheets_carry_translated_rows(self):
        report, _ = c.armed("evoker+blightfire+displacement")
        self.assertTrue(report["ready"], report["errors"])
        card = report["card"]
        self.assertEqual(list(card["abilities"])[:2], ["Codex Blightfire", "Codex Displacement"])
        self.assertTrue(card["abilities"]["Codex Blightfire"]["adaptive_use"])
        self.assertIn("psp", card["pools"])
        report, _ = c.armed("hobgoblin+hellforged-greatsword")
        (e,) = report["card"]["abilities"]["Codex Hellforged Greatsword"]["effects"]
        self.assertEqual(e["riders"], [{"kind": "fire", "value": "2d6"}])
        with self.assertRaises(SystemExit):
            c.armed("evoker+no-such-row")


class Parameters(unittest.TestCase):
    def test_cantrip_scales_by_character_level(self):
        got = [c.compile_entry("dnd5e_spell", DD, "Infernal Flame", cost={"cantrip": 1},
                               level=lv)[0]["effects"][0]["dice"] for lv in (1, 5, 11, 17)]
        self.assertEqual(got, ["1d6", "2d6", "3d6", "4d6"])

    def test_slot_level_scales_and_sheet_supplies_the_dc(self):
        rule, receipt = c.compile_entry("dnd5e_spell", DD, "Fel Explosion", cost={"slot8": 1},
                                        slot_level=9, dc=19)
        (e,) = rule["effects"]
        self.assertEqual((e["value"], e["dc"], e["radius"], e["save"]), ("12d10", 19, 50, "fort"))
        self.assertEqual(rule["cost"], {"slot8": 1})
        self.assertEqual(receipt["inputs"], {"dc": 19, "slot_level": 9})
        with self.assertRaises(ValueError):
            c.compile_entry("dnd5e_spell", DD, "Fel Explosion", cost={"slot8": 1}, slot_level=7)
        with self.assertRaises(ValueError):
            c.compile_entry("dnd5e_spell", DD, "Fel Explosion")

    def test_magic_weapon_adds_to_the_sheet_totals(self):
        rule, receipt = c.compile_entry("dnd5e_item", DD, "Hellforged Greatsword", attack=6,
                                        damage_bonus=4)
        (e,) = rule["effects"]
        self.assertEqual((e["accuracy"], e["bonus"], e["dice"]), (9, 7, "2d6"))
        self.assertEqual(e["riders"], [{"kind": "fire", "value": "2d6"}])
        self.assertEqual(receipt["base_weapon"], "Greatsword")

    def test_corpus_batch_two_items(self):
        mtmm = "Mordenkainen's Tome of Marvelous Magic (5e, 3pp)"
        rule, receipt = c.compile_entry("dnd5e_item", "Drizzt's Travelogue of Everything (5e, 3pp)",
                                        "Scimitar of the Arcanaweave", attack=5, damage_bonus=3)
        (e,) = rule["effects"]
        self.assertEqual((e["accuracy"], e["bonus"], e["dice"]), (7, 5, "2d4"))
        self.assertEqual(e["riders"], [{"kind": "necrotic", "value": "2d6"}])
        rule, _ = c.compile_entry("dnd5e_item", mtmm, "Screaming Lantern")
        (area,) = rule["effects"]
        self.assertEqual((area["op"], area["radius"], area["pulse"]), ("area", 20, "occupant"))
        self.assertEqual(area["effects"][0]["kind"], "sonic")
        rule, receipt = c.compile_entry("dnd5e_item", "Tasha's Cauldron of Everything (5e)",
                                        "BABA YAGA'S MORTAR AND PESTLE", attack=4, damage_bonus=2)
        self.assertEqual((rule["effects"][0]["accuracy"], rule["effects"][0]["bonus"]), (7, 5))
        self.assertEqual(receipt["base_weapon"], "Quarterstaff")
        self.assertTrue(c.codex_gap("5e", "dnd5e_item", mtmm, "Bone of Animation").startswith(
            "needs primitive: summoning from an item"))
        self.assertTrue(c.codex_gap("5e", "dnd5e_item", "Baldur's Gate: Descent into Avernus (5e)",
                                    "BATTLE STANDARD OF INFERNAL POWER").startswith(
                                        "needs primitive: 5e resistance and immunity to nonmagical weapon damage"))

    def test_corpus_batch_four_rows(self):
        dd = "Diabolical Designs (5e, 3pp)"
        dt = "Drizzt's Travelogue of Everything (5e, 3pp)"
        rule, _ = c.compile_entry("dnd5e_item", dd, "Infernal Pocket Watch")
        self.assertEqual((rule["time"], rule["effects"][0]["stat"], rule["effects"][0]["value"]),
                         ("initial", "initiative", 2))
        rule, _ = c.compile_entry("dnd5e_item", dt, "Kaleidoscope Shooter")
        (e,) = rule["effects"]
        self.assertEqual((e["value"], e["kind"], e["save"], e["dc"], e["half"]),
                         ("2d12", "psychic", "will", 15, True))
        rule, receipt = c.compile_entry("dnd5e_item", "Baldur's Gate: Descent into Avernus (5e)",
                                        "MATALOTOK", attack=6, damage_bonus=4)
        (e,) = rule["effects"]
        self.assertEqual((e["accuracy"], e["bonus"], e["dice"]), (6, 4, "1d8"))
        self.assertEqual((e["on_hit"][0]["value"], e["on_hit"][0]["kind"]), ("3d6", "cold"))
        self.assertEqual(receipt["base_weapon"], "Warhammer")
        rule, _ = c.compile_entry("dnd5e_item", "Tasha's Cauldron of Everything (5e)",
                                  "REVELER'S CONCERTINA")
        self.assertEqual((rule["effects"][0]["stat"], rule["effects"][0]["value"]), ("spell_dc", 2))
        rule, _ = c.compile_entry("dnd5e_item", dt, "Steelsilk Mantle")
        self.assertEqual((rule["when"], rule["effects"][0]), ("would_hit", {"op": "dodge_ac", "value": 2}))
        rule, _ = c.compile_entry("dnd5e_spell", dd, "Cursed Ground", cost={"slot": 1}, slot_level=4)
        (area,) = rule["effects"]
        self.assertEqual((area["pulse"], area["effects"][0]["value"]), ("occupant", "4d6"))
        mtmm = "Mordenkainen's Tome of Marvelous Magic (5e, 3pp)"
        self.assertEqual(c.codex_gap("5e", "dnd5e_item", mtmm, "Whistle of Stopping"),
                         "needs primitive: paralyzed condition")
        self.assertTrue(c.codex_gap("5e", "dnd5e_item", mtmm, "Wheel of Burning").startswith(
            "source: no saving throw DC stated"))

    def test_corpus_batch_six_rows(self):
        drow = "FOR2 Drow of the Underdark (2e)"
        rule, _ = c.compile_entry("ad2e_spell", drow, "Acid Bolt", cost={"slot": 1}, attack=6)
        (e,) = rule["effects"]
        self.assertEqual((e["op"], e["dice"], e["damage_kind"], e["ranged"], e["max_range"],
                          e["accuracy"]), ("profile", "4d4", "acid", True, 600, 6))
        rule, _ = c.compile_entry("ad2e_spell", drow, "Spellsong", cost={"slot": 1})
        self.assertEqual(rule["effects"], [{"op": "heal", "value": "1d4+1"}])
        rule, _ = c.compile_entry("ad2e_psionic", PSI, "Combat Mind")
        self.assertEqual(rule["time"], "initial")
        self.assertEqual((rule["effects"][0]["stat"], rule["effects"][0]["value"]), ("initiative", 1))
        self.assertEqual(c.codex_gap("ad&d 2e", "ad2e_psionic", PSI, "ESP"), "source: no combat effect")
        self.assertEqual(c.codex_gap("ad&d 2e", "ad2e_spell", "Menzoberranzan Boxed Set (2e)",
                                     "Cloak of Gaer"),
                         "needs primitive: contingent healing when hit points fall to 6 or less")

    def test_corpus_batch_five_rows(self):
        dd = "Diabolical Designs (5e, 3pp)"
        ma = "Mordenkainen's Almanac of Adventurers (5e, 3pp)"
        dh = "Darkhold: Secrets of the Zhentarim (5e, 3pp)"
        rule, _ = c.compile_entry("dnd5e_spell", dd, "Infernal Rebuke", cost={"slot": 1}, mod=3)
        (e,) = rule["effects"]
        self.assertEqual((rule["time"], e["value"], e["kind"], e["save"], e.get("half")),
                         ("hurt", 3, "fire", "ref", None))
        rule, _ = c.compile_entry("dnd5e_spell", ma, "Riposte", cost={"slot": 1}, slot_level=3)
        self.assertEqual((rule["time"], rule["effects"][0]["value"]), ("hurt", "11d4"))
        rule, _ = c.compile_entry("dnd5e_spell", dd, "Lesser Soul Leech", cost={"slot": 1},
                                  slot_level=4)
        self.assertEqual((rule["effects"][0]["value"], rule["effects"][0]["half"]), ("4d10", True))
        for slot, dice in ((5, "4d10"), (6, "4d10"), (7, "6d10"), (9, "6d10")):
            rule, _ = c.compile_entry("dnd5e_spell", dh, "Mystic Lash", cost={"slot": 1},
                                      slot_level=slot)
            self.assertEqual(rule["effects"][0]["dice"], dice)
        rule, _ = c.compile_entry("dnd5e_spell", dd, "Unholy Dominion", cost={"slot": 1})
        (area,) = rule["effects"]
        self.assertEqual((area["radius"], area["pulse"], area["effects"][0]["value"]),
                         (120, "occupant", "4d6"))
        self.assertEqual(c.codex_gap("5e", "dnd5e_spell", ma, "Saintly Aid"),
                         "source: the saintly avatar's stat block is not in the entry")
        for name in ("YEENOGHU", "KRULL", "a  — SEL", "ULDER RAVENGARD"):
            report, _ = c.creature_report("Baldur's Gate: Descent into Avernus (5e)", name)
            self.assertTrue(report["ready"], name)
        self.assertEqual(c.codex_gap("5e", "dnd5e_creature",
                                     "Baldur's Gate: Descent into Avernus (5e)", "TRESSYM"),
                         "source: no attack or save-damage action in the stat block")

    def test_corpus_batch_three_items(self):
        mtmm = "Mordenkainen's Tome of Marvelous Magic (5e, 3pp)"
        dd = "Diabolical Designs (5e, 3pp)"
        rule, _ = c.compile_entry("dnd5e_item", "Tasha's Cauldron of Everything (5e)", "BLOODWELL VIAL")
        self.assertEqual((rule["effects"][0]["stat"], rule["effects"][0]["value"]), ("spell_dc", 1))
        rule, _ = c.compile_entry("dnd5e_item", dd, "Infernal Flame Staff")
        self.assertEqual(rule["effects"][0]["value"], 2)
        rule, _ = c.compile_entry("dnd5e_item", "Drizzt's Travelogue of Everything (5e, 3pp)",
                                  "Backpack of Flying")
        self.assertEqual(rule["cost"], {"Backpack of Flying": 2})
        self.assertEqual((rule["effects"][0]["value"], rule["effects"][0]["radius"]), ("1d4+2", 5))
        rule, _ = c.compile_entry("dnd5e_item", mtmm, "Belt of Naked Invisibility")
        self.assertEqual((rule["effects"][0]["stat"], rule["effects"][0]["group"]),
                         ("invisible", "invisibility"))
        rule, _ = c.compile_entry("dnd5e_item", "Darkhold: Secrets of the Zhentarim (5e, 3pp)",
                                  "Booster Hook", attack=6, mod=3)
        (e,) = rule["effects"]
        self.assertEqual((e["accuracy"], e["dice"], e["bonus"], e["ranged"]), (6, "1d10", 3, True))
        rule, _ = c.compile_entry("dnd5e_item", mtmm, "Candle of Protection")
        (area,) = rule["effects"]
        self.assertEqual(area["effects"][0]["only"], {"types": ["undead"]})
        rule, _ = c.compile_entry("dnd5e_item", dd, "Infernal Amulet of Blood Pact")
        self.assertEqual({e["stat"] for e in rule["effects"]}, {"accuracy", "fort", "ref", "will"})
        self.assertTrue(c.codex_gap("5e", "dnd5e_item", mtmm, "Bagpipes of Droning").startswith(
            "needs primitive: hit-point pool effect"))

    def test_psionic_power_check(self):
        rule, _ = c.compile_entry("ad2e_psionic", PSI, "Displacement", power_score=14)
        (e,) = rule["effects"]
        self.assertEqual((e["op"], e["modifier"], e["dc"]), ("check", 14, 21))
        self.assertEqual(rule["cost"], {"psp": 9})
        with self.assertRaises(ValueError):
            c.compile_entry("ad2e_psionic", PSI, "Displacement", cost={"psp": 1})


@unittest.skipUnless(EXPORT.is_file(), "owner Codex export not present")
class Receipts(unittest.TestCase):
    def test_receipts_match_the_export(self):
        changed, missing = c.check(EXPORT)
        self.assertEqual(changed, [])
        self.assertEqual(missing, [])

    def test_no_row_an_earlier_converter_makes_executable(self):
        for row in c.export_rows(EXPORT):
            edition = c.EDITION[row["fam"]]
            if d.codex_converted(edition, row["fam"], row["book"], row["name"]):
                with self.subTest(row=row["name"]):
                    self.assertFalse(c.codex_converted(edition, row["fam"], row["book"],
                                                       row["name"]))


def sheet_with(base, label, rule, pools):
    out = copy.deepcopy(base)
    out["abilities"][label] = rule
    out.setdefault("pools", {}).update(copy.deepcopy(pools))
    return out


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rows on a sheet: the first turn is identical on the Python
    reference and the Rust kernel for the same dice tape."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same_turn(self, state, plan):
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return la

    def compile_sheet(self, sheet):
        tmp = ROOT / "tests" / "_codex_other_editions_sheet.json"
        try:
            tmp.write_text(json.dumps(sheet), encoding="utf8")
            report = characters.compile_files([tmp])
        finally:
            tmp.unlink(missing_ok=True)
        self.assertTrue(report["ready"], report["errors"])
        return report

    def test_rules_and_creatures_match_on_the_kernel(self):
        evoker_sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        hob_sheet = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        kinds, rows = Counter(), 0
        for key, entry in sorted(c.table("rules").items()):
            family, book, name = split(key)
            cost = entry_cost(entry)
            rule, _ = c.compile_entry(family, book, name, cost=cost)
            label = "codex " + name
            pools = c.pools_for(family, book, name, cost)
            weapon = entry["activation"] == "attack"
            base = hob_sheet if weapon else evoker_sheet
            report = self.compile_sheet(sheet_with(base, label, rule, pools))
            other = copy.deepcopy(evoker if weapon else hob)
            if '"alignments"' in json.dumps(rule):
                # Fixture: the control sheets name no alignment; an alignment-keyed
                # rule refuses an unaligned target, so the target is given one.
                other["card"]["alignment"] = "neutral_evil"
            reaction = rule["time"] in ("before", "hurt")
            first = rule["effects"][0]
            if first["op"] == "check":
                first = first["effects"][0]
            gap = 5 if weapon or reaction or (first["op"] == "profile"
                                              and not first.get("ranged")) else 10
            state = r.start(
                [report, other],
                [dict(id="Holder", team="a", position=[0, 0, 0], speed=30, living=True),
                 dict(id="Other", team="b", position=[gap, 0, 0], speed=30,
                      standard=["Longsword"] if not weapon else ["Quarterstaff"],
                      living=True, dodge_override=dict(value=0, label="fixture: no Dodge"))],
                0, scoped=True,
            )
            for u in state["units"]:
                u["native"]["hp"] = 60
            if reaction:
                # The holder is attacked: the prepared reaction is the rule under test.
                state["order"] = [1, 0]
                plan = {"main": "Longsword"}
            elif rule["time"] == "initial":
                # A worn item: in force from the start; the holder attacks.
                state["order"] = [0, 1]
                plan = None
            else:
                state["order"] = [0, 1]
                plan = {"main": label} if rule["time"] == "main" else {"swift": label}
            with self.subTest(row=key):
                log = self.same_turn(state, plan)
                if plan and label in plan.values():
                    self.assertTrue(any(e.get("ability") == label for e in log["events"]))
            op = rule["effects"][0]["op"]
            if op == "check":
                op += "/" + rule["effects"][0]["effects"][0]["op"]
            kinds[f"{entry['activation']}:{op}"] += 1
            rows += 1
        creatures = spread(sorted(c.fighter_names().items()), 40)
        for fighter, (book, name) in creatures:
            report, actor = c.creature_report(book, name)
            # The first two actions (an initial rule, the creature's damage
            # resistances and vulnerabilities, is no main action).
            for label in [k for k, v in report["card"]["abilities"].items()
                          if v.get("time") != "initial"][:2]:
                with self.subTest(creature=name, action=label):
                    state = r.start(
                        [copy.deepcopy(report), copy.deepcopy(hob)],
                        [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                         dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                              standard=["Longsword"],
                              dodge_override=dict(value=0, label="fixture: no Dodge"))],
                        0, scoped=True,
                    )
                    state["order"] = [0, 1]
                    state["units"][1]["native"]["hp"] = 400
                    self.same_turn(state, {"main": label})
            kinds["creature"] += 1
            rows += 1
        self.assertGreaterEqual(rows, 40)
        for kind in ("attack:profile", "spell:energy", "spell:profile", "spell:mod",
                     "spell:dodge_ac", "passive:mod", "item:energy", "item:mod",
                     "psionic:check/profile", "psionic:check/mod", "psionic:check/heal",
                     "creature"):
            self.assertIn(kind, kinds)


if __name__ == "__main__":
    unittest.main()
