"""Recovered-text 40K Roleplay and WFRP rows: conversion, gaps and kernel parity.

The recovered book text lives only in the owner's private Codex export, outside
Git. Every test here skips, with the reason, when that export is absent (as on
CI). Nothing read from it is written to the repository.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import codex_recovered_warhammer as m  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
SKIP = (f"no private Codex export with recovered text at {m.export_path()} "
        "(set NEW_PATH_CODEX_EXPORT); book text is never in the repository")
GAP_PREFIXES = ("needs primitive: ", "needs converter: ", "source: ", "no combat rule: ")
FIXTURE = dict(attack=5, strength_bonus=3)  # labelled fixture wielder: attack +5, SB 3
# Labelled fixture d100 profile for a mutant: every characteristic 41 (bonus
# 4), so the least roll of any converted change keeps DR at or above 0.
CHARACTERISTICS = dict.fromkeys(("ws", "bs", "s", "t", "ag", "int", "wp", "fel"), 41)


def dumps(x):
    return json.dumps(x, sort_keys=True)


def least_rolls(row, gains=1):
    """The least legal roll of each characteristic change of a mutation."""
    ranges = m.characteristic_ranges(m.mutation_parsed(row), gains)
    return {k: least for k, (least, _) in ranges.items()}


def mutant(base, fragment):
    """The control sheet bearing a mutation: the fixture characteristics,
    DR 4 for the Toughness Bonus of T 41, and the sheet's own d20 attacks
    marked as adding no Strength Bonus."""
    sheet = copy.deepcopy(base)
    sheet["characteristics"] = dict(CHARACTERISTICS)
    sheet["dr"] = sheet.get("dr", 0) + 4
    for rule in sheet["abilities"].values():
        for e in rule.get("effects", []):
            if e.get("op") == "profile":
                e.setdefault("sb_damage", False)
    return m.apply_fragment(sheet, fragment)


def converted(kind):
    for row in m.rows():
        if m.kind(row) == kind and m.row_result(row)[0]:
            yield row


@unittest.skipUnless(m.available(), SKIP)
class Conversion(unittest.TestCase):
    def test_every_recovered_row_converts_or_names_its_gap(self):
        rows = m.rows()
        self.assertEqual(len(rows), 1934)
        for row in rows:
            ok, gap = m.row_result(row)
            if not ok:
                self.assertTrue(gap and gap.startswith(GAP_PREFIXES), (row["name"], gap))

    def test_primitive_follows_each_line_and_text_riders_gap(self):
        """Primitive doubles Armour Points only in Dark Heresy, Rogue Trader
        and Deathwatch; Only War and Black Crusade print Primitive (X), a
        damage die cap. A quality or rule in a weapon's full text but not its
        cells gaps it, in both 40K converters."""
        from importers import codex_wh40krp as c
        rows = {(r["book"], r["name"]): r for r in m.rows() if r["fam"] in ("wh40krp_weapon", "wh40krp_armour")}

        def result(book, name):
            return m.row_result(rows[book, name])

        self.assertEqual(result("Only War — Core Rulebook", "Spear"),
                         (False, "needs primitive: damage die cap (Primitive X)"))
        self.assertTrue(result("Rogue Trader — Core Rulebook", "Spear")[0])
        rule, _ = m.compile_row(rows["Only War — Core Rulebook", "Chainmail Suit"])
        self.assertNotIn("primitive", rule["armour"])
        rule, _ = m.compile_row(rows["Dark Heresy — The Inquisitor's Handbook", "Bone"])
        self.assertIs(rule["armour"]["primitive"], True)  # "(Primitive) Armour" table
        rule, _ = m.compile_row(rows["Dark Heresy — The Inquisitor's Handbook", "Bolo Knife"], **FIXTURE)
        self.assertNotIn("primitive", rule["effects"][0])  # "Class: Melee (Primitive)" is a group
        for book, name in (("Dark Heresy — The Radical's Handbook", "Mace of Judgement"),
                           ("Dark Heresy — Ascension", "Executor Pistol (Needle)"),
                           ("Dark Heresy — Ascension", "Neuro-Gauntlet"),
                           ("Black Crusade — Core Rulebook", "Hand Cannon")):
            with self.subTest(name=name):
                self.assertFalse(result(book, name)[0])
                self.assertFalse(c._result("wh40krp_weapon", book, name)[0])

    def test_converted_counts(self):
        counts, _, _ = m.report()
        self.assertEqual({f: c["converted"] for f, c in counts.items()}, {
            "wh40krp_weapon": 162, "wh40krp_armour": 119, "wfrp_gear": 54,
            "wh40krp_gear": 32, "wh40krp_forcefield": 0, "wfrp_mutation": 106})

    def test_only_recovered_rows_are_claimed(self):
        import rule_sources

        seen = 0
        for row in rule_sources.exported(m.export_path()):
            if row.get("fam") in m.FAMILIES and row.get("text_source") != "recovered":
                key = (row["fam"], m.fold(row.get("book")), m.fold(row["name"]))
                if key in m.recovered():
                    continue  # a recovered twin shares the identity
                edition = rule_sources.edition(row["sys"])
                self.assertFalse(m.codex_converted(edition, row["fam"], row["book"], row["name"]))
                self.assertIsNone(m.codex_gap(edition, row["fam"], row["book"], row["name"]))
                seen += 1
        self.assertGreater(seen, 50)

    def test_profiles_take_the_source_numbers(self):
        lasgun = next(x for x in m.rows() if x["name"] == "Lasgun"
                      and x["book"].startswith("Dark Heresy") and "Core" in x["book"])
        rule, receipt = m.compile_row(lasgun, **FIXTURE)
        self.assertEqual(rule["effects"], [dict(op="profile", accuracy=5, dice="1d10", bonus=3,
                                                multiplier=1, sb_damage=False, ranged=True,
                                                max_range=1312)])
        self.assertEqual(receipt["text_source"], "recovered")
        self.assertEqual(len(receipt["sha256"]), 64)
        hand = next(x for x in m.rows() if x["name"] == "Hand Weapon")
        rule, _ = m.compile_row(hand, **FIXTURE)
        self.assertEqual(rule["effects"], [dict(op="profile", accuracy=5, dice="1d10", bonus=3,
                                                multiplier=1, sb_damage=True)])
        plate = next(x for x in m.rows() if x["name"] == "Full Plate Armour")
        self.assertEqual(m.compile_row(plate)[0], {"dr": 5, "armour": {"points": 5}})

    def test_inert_gear_is_an_inert_item_record(self):
        # The row keeps its tag here; scripts/importers/inert_items.py
        # converts it into the record a sheet's inventory carries.
        inert = [x for x in m.rows() if x["fam"] == "wh40krp_gear"
                 and m.row_result(x) == (False, m.INERT_GAP)]
        self.assertGreater(len(inert), 200)
        for row in inert:
            item = m.inert_item(row)
            self.assertEqual(item["name"], row["name"])
            self.assertEqual(item["cost"], m.clean(row["f"]["cost"]) if row["f"].get("cost") else None)
            self.assertEqual(item["text"]["sha256"], m.digest(row["full"]))

    def test_converted_mutations_compile_on_a_sheet(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_recovered_mutant.json"
        rows = list(converted("mutation"))
        self.assertEqual(len(rows), 106)
        try:
            for row in rows:
                fragment, receipt = m.compile_row(row, **FIXTURE, rolls=least_rolls(row))
                sheet = mutant(base, fragment)
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (row["name"], report["errors"]))
                self.assertEqual(report["card"]["dr"], sheet["dr"])
                self.assertEqual(set(receipt["characteristics"]), set(least_rolls(row)))
        finally:
            tmp.unlink(missing_ok=True)

    def test_weapons_need_the_wielder(self):
        hand = next(x for x in m.rows() if x["name"] == "Hand Weapon")
        with self.assertRaises(ValueError):
            m.compile_row(hand)

    def test_converted_rows_compile_on_a_sheet(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_recovered_sheet.json"
        try:
            for kind in ("attack", "armour"):
                for row in converted(kind):
                    sheet = copy.deepcopy(base)
                    if kind == "attack":
                        rule, _ = m.compile_row(row, **FIXTURE)
                        sheet["abilities"]["Recovered " + row["name"]] = rule
                    else:
                        sheet.update(m.compile_row(row)[0])
                    tmp.write_text(json.dumps(sheet), encoding="utf8")
                    report = characters.compile_files([tmp])
                    self.assertTrue(report["ready"], (row["name"], report["errors"]))
        finally:
            tmp.unlink(missing_ok=True)

    def test_no_recovered_text_in_the_repository_files(self):
        """No 60-character run of any recovered text is in this converter's
        committed files."""
        files = [Path(m.__file__), Path(__file__), m.HAND,
                 ROOT / "migration" / "IMPORT_codex_recovered_warhammer.md"]
        committed = "\n".join(p.read_text(encoding="utf8") for p in files)
        squash = lambda s: " ".join(s.split())  # noqa: E731
        committed = squash(committed)
        for row in m.rows():
            text = squash(row["full"])
            for start in range(0, max(1, len(text) - 60), 30):
                self.assertNotIn(text[start:start + 60], committed, row["name"])

    def test_import_report_matches_the_converter(self):
        text = (ROOT / "migration" / "IMPORT_codex_recovered_warhammer.md").read_text(encoding="utf8")
        marker = "<!-- generated: python scripts/importers/codex_recovered_warhammer.py --markdown -->"
        start = text.index(marker)
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        self.assertEqual(body.rstrip("\n"), m.markdown())


class HandTable(unittest.TestCase):
    """data/codex_recovered_warhammer/rules.json: rows translated by hand
    from their text, committed as rules, numbers and sha256 receipts."""

    def test_entries_are_well_formed(self):
        table = m.hand_table()
        self.assertGreater(len(table), 90)
        for (family, _, name), entry in table.items():
            with self.subTest(name=name):
                self.assertIn(family, m.FAMILIES)
                self.assertTrue(all(len(h) == 64 for h in entry["sha256"]))
                if "gap" in entry:
                    self.assertTrue(entry["gap"].startswith(GAP_PREFIXES), entry["gap"])
                if "mutation" in entry:
                    self.assertEqual(family, "wfrp_mutation")

    @unittest.skipUnless(m.available(), SKIP)
    def test_every_entry_matches_rows_in_the_export(self):
        index = m.recovered()
        for key, entry in m.hand_table().items():
            with self.subTest(key=key):
                rows = index.get(key)
                self.assertTrue(rows, key)
                self.assertEqual(sorted({m.digest(r["full"]) for r in rows}), entry["sha256"])
                for row in rows:
                    ok, gap = m.row_result(row)
                    self.assertEqual(gap, entry.get("gap"))
                    self.assertEqual(ok, "gap" not in entry)

    @unittest.skipUnless(m.available(), SKIP)
    def test_a_changed_text_drops_the_hand_translation(self):
        row = next(r for r in m.rows() if r["name"] == "Immensity")
        changed = dict(row, full=row["full"] + " ")
        self.assertEqual(m.row_result(changed),
                         (False, "source: text changed since its hand translation"))

    @unittest.skipUnless(m.available(), SKIP)
    def test_hand_translations_take_the_source_numbers(self):
        rows = {(r["book"], r["name"]): r for r in m.rows()}
        tongue = rows["WFRP: Tome of Corruption", "Biting Tongue"]
        fragment, _ = m.compile_row(tongue, **FIXTURE, gains=2)
        self.assertEqual(fragment["abilities"]["Biting Tongue"]["effects"], [dict(
            op="profile", accuracy=5, dice="1d10", bonus=2, multiplier=1, sb_damage=False)])
        immensity = rows["WFRP: Tome of Corruption", "Immensity"]
        self.assertEqual(m.characteristic_ranges(m.mutation_parsed(immensity), 2),
                         {"t": (20, 20), "ag": (-20, -20)})
        eye = rows["Rogue Trader — Core Rulebook", "Baleful Eye"]
        rule, receipt = m.compile_row(eye, **FIXTURE)
        self.assertEqual(rule["effects"], [dict(op="profile", accuracy=5, dice="1d10", bonus=4,
                                                multiplier=1, sb_damage=False, pen=7,
                                                ranged=True, max_range=131)])
        self.assertTrue(receipt["hand"])
        sweep = rows["Black Crusade — Tome of Excess", "Sweep"]
        rule, receipt = m.compile_row(sweep)
        self.assertEqual(receipt["tests"], {"test.ag": -10, "test.per": -10})
        plate = rows["Dark Heresy — The Inquisitor's Handbook", "Heavy Plate"]
        self.assertEqual(m.compile_row(plate)[0], {"dr": 6, "armour": {"points": 6, "primitive": True}})
        glove = rows["Dark Heresy — The Inquisitor's Handbook", "Hardened Body Glove"]
        card, receipt = m.compile_row(glove)
        self.assertEqual(card, {"dr": 3, "armour": {"points": dict(head=0, arms=3, body=3, legs=3),
                                                     "table": "40k"}})
        self.assertTrue(receipt["hand"])
        # The export row carries the advanced kit's text; the Medikit's own
        # rule was read from the book and recorded as a repair.
        medikit = rows["Rogue Trader — Core Rulebook", "Medikit"]
        rule, receipt = m.compile_row(medikit)
        self.assertEqual(receipt["tests"], {"test.medicae": 20})
        self.assertIn("repair", m.hand_entry(medikit))
        # A drug's unconditional test bonuses convert; a gas mask's bonus
        # against one source names its primitive (rule repaired from OCR).
        satrophine = rows["Black Crusade — Tome of Excess", "Satrophine"]
        rule, receipt = m.compile_row(satrophine)
        self.assertEqual(receipt["tests"], {"test.ag": 30, "test.per": 30, "test.s": 30, "test.t": 30})
        mask = rows["Black Crusade — Core Rulebook", "Respirator/Gas Mask"]
        self.assertEqual(m.row_result(mask), (False, (
            "needs primitive: d100 test modifier against one source "
            "(Toughness Tests against gas, +30, failed results re-rolled)")))
        self.assertIn("repair", m.hand_entry(mask))
        # The export's next-section heading ("Melta Weapons") is not a
        # quality of the Exitus Rifle: its hand profile is its own table row.
        exitus = rows["Dark Heresy — Ascension", "Exitus Rifle"]
        rule, receipt = m.compile_row(exitus, attack=5, strength_bonus=3)
        self.assertEqual(receipt["kind"], "attack")
        self.assertEqual(receipt["no_engine_effect"], ["accurate"])
        # A Digi-melta's Special cell names no Melta rule: its gap is its reload.
        digi = rows["Rogue Trader — Core Rulebook", "Digi-melta"]
        self.assertEqual(m.row_result(digi),
                         (False, "needs primitive: reload taking a Full Action or more"))

    @unittest.skipUnless(m.available(), SKIP)
    def test_hand_translated_gear_compiles_on_a_sheet(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_recovered_hand.json"
        rows = [r for r in m.rows() if r["fam"] == "wh40krp_gear" and m.hand_entry(r)
                and m.row_result(r)[0]]
        self.assertEqual(len(rows), 20)
        try:
            for row in rows:
                sheet = copy.deepcopy(base)
                sheet["characteristics"] = dict(CHARACTERISTICS)
                rule, _ = m.compile_row(row, **FIXTURE)
                sheet["abilities"].update(rule if "time" not in rule else {"Recovered " + row["name"]: rule})
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (row["name"], report["errors"]))
        finally:
            tmp.unlink(missing_ok=True)


@unittest.skipUnless(m.available(), SKIP)
@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """A short fight per converted weapon and armour: identical on the Python
    reference and the Rust kernel. The wielder is the control hobgoblin with
    the labelled fixture attack +5 and Strength Bonus 3."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.evoker = characters.compile_files([CONTROLS / "evoker.json"])
        # The target of the weapon fights wears 40K location armour (labelled
        # fixture: Arms 3, Body 4, Legs 3), so Pen and Primitive act.
        sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        sheet.update(dr=sheet.get("dr", 0) + 4, armour=dict(
            points=dict(head=0, arms=3, body=4, legs=3), table="40k"))
        path = ROOT / "tests" / "_recovered_armoured.json"
        try:
            path.write_text(json.dumps(sheet), encoding="utf8")
            cls.armoured = characters.compile_files([path])
        finally:
            path.unlink(missing_ok=True)
        cls.base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))

    def fight(self, reports, plans, seed, rounds=3):
        """Alternate turns for ``rounds`` rounds, each turn replayed on both
        engines from the same dice; returns the logs of the turns played."""
        state = r.start(
            reports,
            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"])],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        for u in state["units"]:
            u["native"]["hp"] = 60
        played = []
        for turn in range(2 * rounds):
            plan = plans[turn % 2]
            _, live = r.step(copy.deepcopy(state), plan)
            state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
            a, la = r.step(copy.deepcopy(state), plan)
            with bridge.native(self.exe, "replay"):
                b, lb = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
            played.append(la)
            state = a
            state.pop("tape", None)
            state.pop("cursor", None)
            if any(u["native"]["hp"] <= 0 for u in state["units"]):
                break
        return played

    def test_converted_weapons_fight_identically(self):
        tmp = ROOT / "tests" / "_recovered_wielder.json"
        count = 0
        try:
            for row in converted("attack"):
                label = "Recovered " + row["name"]
                rule, _ = m.compile_row(row, **FIXTURE)
                sheet = copy.deepcopy(self.base)
                sheet["abilities"][label] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                hob = characters.compile_files([tmp])
                self.assertTrue(hob["ready"], hob["errors"])
                for seed in range(2):
                    with self.subTest(weapon=row["name"], book=row["book"], seed=seed):
                        logs = self.fight([copy.deepcopy(self.armoured), hob],
                                          [{"main": label}, {}], seed)
                        self.assertTrue(any(e.get("ability") == label
                                            for e in logs[0]["events"]), label)
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertEqual(count, 175)

    def test_converted_armour_fights_identically(self):
        """The evoker wears each armour (its DR) against the hobgoblin's
        longsword."""
        tmp = ROOT / "tests" / "_recovered_wearer.json"
        evoker = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        count = 0
        try:
            for row in converted("armour"):
                sheet = copy.deepcopy(evoker)
                sheet.update(m.compile_row(row)[0])
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                wearer = characters.compile_files([tmp])
                self.assertTrue(wearer["ready"], wearer["errors"])
                self.assertEqual(wearer["card"]["dr"], sheet["dr"])
                with self.subTest(armour=row["name"], book=row["book"]):
                    self.fight([wearer, copy.deepcopy(hob)], [{"main": "Longsword"}, {}], 0)
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertEqual(count, 160)

    def test_converted_mutations_fight_identically(self):
        """The hobgoblin bears each converted mutation: its natural attack is
        used, or its Armour Points stand against the evoker's attacks. The
        evoker carries the fixture characteristics, which a Fear points
        talent's Will Power test rolls against."""
        tmp = ROOT / "tests" / "_recovered_mutant.json"
        count = 0
        try:
            for row in converted("mutation"):
                fragment, _ = m.compile_row(row, **FIXTURE, rolls=least_rolls(row))
                sheet = mutant(self.base, fragment)
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                hob = characters.compile_files([tmp])
                self.assertTrue(hob["ready"], hob["errors"])
                label = next((k for k, rule in fragment.get("abilities", {}).items()
                              if rule["time"] == "main"), "Longsword")
                # A recharging attack is locked after its use: one round.
                rounds = 1 if fragment.get("abilities", {}).get(label, {}).get("recharge") else 3
                with self.subTest(mutation=row["name"], book=row["book"]):
                    evoker = copy.deepcopy(self.evoker)
                    evoker["card"]["characteristics"] = dict(CHARACTERISTICS)
                    logs = self.fight([evoker, hob], [{"main": label}, {}], 0, rounds=rounds)
                    self.assertTrue(any(e.get("ability") == label for e in logs[0]["events"]),
                                    label)
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertEqual(count, 106)


def invented(effect, fear="0"):
    """A mutation row with invented text (no book text), for the parser."""
    return dict(fam="wfrp_mutation", book="Invented", page="0", name="Test Growth",
                f=dict(effect=effect, fear=fear), full="Description: " + effect)


class MutationParser(unittest.TestCase):
    """Invented mutation texts: no export needed."""

    def test_natural_attack_with_strength_bonus(self):
        row = invented("A stubby horn of glass pokes out of the chin. You may make attacks with "
                       "this horn. A successful hit deals SB-2 Damage.")
        self.assertEqual(m.parse_mutation(row),
                         dict(dr=0, attack=dict(strength_bonus=True, bonus=-2, per_gain=0),
                              characteristics=[], fear=0))
        fragment, receipt = m.compile_row(row, **FIXTURE)
        self.assertEqual(fragment["abilities"]["Test Growth"]["effects"],
                         [dict(op="profile", accuracy=5, dice="1d10", bonus=1, multiplier=1,
                               sb_damage=True)])
        self.assertEqual(receipt["kind"], "mutation")
        with self.assertRaises(ValueError):
            m.compile_row(row, **FIXTURE, gains=2)

    def test_fixed_damage_scales_with_repeat_gains(self):
        row = invented("A coil of wire sprouts from one elbow. You can attack with it. A hit "
                       "deals a Damage 2 hit. Each time you gain this Gift, the coil's Damage "
                       "increases by +1.", fear=None)
        fragment, _ = m.compile_row(row, **FIXTURE, gains=3)
        self.assertEqual(fragment["abilities"]["Test Growth"]["effects"][0]["bonus"], 4)

    def test_armour_on_every_location_adds_to_dr(self):
        row = invented("Bark covers the shins and the brow. Gain 2 Armour Points to all locations.")
        fragment, _ = m.compile_row(row)
        self.assertEqual(fragment, {"dr": 2})
        self.assertEqual(m.apply_fragment({"dr": 3}, fragment), {"dr": 5})

    def test_anything_else_is_a_gap(self):
        cases = {
            "Gain 1 Armour Point to all locations.": ("5", "Fear and Terror tests"),
            "You may attack with this spur. It deals SB Damage and has the Precise Quality.":
                ("0", "critical value modifier (Precise)"),
            "Increase your Attacks Characteristic by +1.": ("0", "secondary characteristic"),
            "Permanently halve your Agility Characteristic.": ("0", "halved, averaged or set"),
            "Gain +1d10% to your Agility Characteristic.": ("10", "Fear and Terror tests"),
            "You gain the Natural Weapons Talent. Your claws deal SB-1 Damage.":
                ("0", "Natural Weapons talent with a stated damage"),
            "The ears turn a faint violet colour.": ("0", "descriptive"),
            "You may attack with this tongue.": ("0", "without a stated damage"),
            "Gain 1 Armour Point to all locations. You must pass a Toughness Test each dawn.":
                ("0", "test modifier"),
        }
        for effect, (fear, gap) in cases.items():
            with self.subTest(effect=effect):
                with self.assertRaises(m.Unsupported) as caught:
                    m.parse_mutation(invented(effect, fear))
                self.assertIn(gap, caught.exception.tag)

    def test_fear_points_join_the_fragment(self):
        # Tome of Corruption p.26: 1 Fear point, Menacing; 2, Unsettling.
        row = invented("The ears turn a faint violet colour.", fear="1")
        self.assertEqual(m.parse_mutation(row)["fear"], 1)
        fragment, receipt = m.compile_row(row)
        self.assertEqual(fragment, {"fear_points": 1})
        self.assertEqual(receipt["fear_points"], 1)
        sheet = m.apply_fragment({"abilities": {}}, fragment)
        self.assertEqual(list(sheet["abilities"]), ["Fear points 1: Menacing"])
        row = invented("Gain 1 Armour Point to all locations.", fear="2")
        sheet = m.apply_fragment(sheet, m.compile_row(row)[0])
        self.assertEqual(sorted(sheet["abilities"]), ["Fear points 3: Unsettling"])
        self.assertEqual(sheet["dr"], 1)

    def test_natural_weapons_talent_is_a_hand_weapon(self):
        # vendor/wfrp2e-foundry/packs/talents.db:108 and weapons.db:18: SB damage.
        row = invented("Talons grow from the knuckles. You gain the Natural Weapons Talent.")
        fragment, receipt = m.compile_row(row, **FIXTURE)
        self.assertEqual(fragment["abilities"]["Test Growth"]["effects"],
                         [dict(op="profile", accuracy=5, dice="1d10", bonus=3, multiplier=1,
                               sb_damage=True)])
        self.assertIn("natural weapons cannot parry or be disarmed (Natural Weapons talent)",
                      receipt["omitted"])

    def test_characteristic_changes_take_the_sheet_roll(self):
        row = invented("The spine hunches. Reduce your Weapon Skill, Ballistic Skill, and Strength "
                       "Characteristics by -1d10%, and your Fellowship Characteristic by -5%. "
                       "Gain +2d10% to your Toughness Characteristic each time you gain this "
                       "mutation.")
        parsed = m.parse_mutation(row)
        self.assertEqual(m.characteristic_ranges(parsed), {
            "ws": (-10, -1), "bs": (-10, -1), "s": (-10, -1), "fel": (-5, -5), "t": (2, 20)})
        self.assertEqual(m.characteristic_ranges(parsed, 3)["t"], (6, 60))
        rolls = dict(ws=-4, bs=-1, s=-10, t=13)
        fragment, receipt = m.compile_row(row, rolls=rolls)
        rule = fragment["abilities"]["Test Growth (characteristics)"]
        self.assertEqual(rule["time"], "initial")
        self.assertEqual([(e["stat"], e["value"]) for e in rule["effects"]],
                         [("char.ws", -4), ("char.bs", -1), ("char.s", -10), ("char.fel", -5),
                          ("char.t", 13)])
        self.assertEqual(receipt["characteristics"], dict(rolls, fel=-5))
        self.assertIn("d100 tests against the changed characteristics", receipt["omitted"])
        fragment, _ = m.compile_row(row, rolls=dict(rolls, t=40), gains=2)
        with self.assertRaisesRegex(ValueError, "roll for t"):
            m.compile_row(row, rolls=dict(rolls, t=21))
        with self.assertRaisesRegex(ValueError, "roll for ws"):
            m.compile_row(row, rolls=dict(t=5))
        with self.assertRaisesRegex(ValueError, "does not change"):
            m.compile_row(row, rolls=dict(rolls, ag=3))
        with self.assertRaisesRegex(m.Unsupported, "sign contradicts"):
            m.parse_mutation(invented("Reduce your Agility Characteristic by +1d10%."))


if __name__ == "__main__":
    unittest.main()
