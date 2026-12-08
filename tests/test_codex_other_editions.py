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
        self.assertGreaterEqual(s["dnd5e_creature"]["converted"], 370)
        self.assertGreaterEqual(s["dnd5e_item"]["converted"], 100)
        self.assertGreaterEqual(s["dnd5e_spell"]["converted"], 14)
        self.assertGreaterEqual(s["ad2e_psionic"]["converted"], 4)
        self.assertGreaterEqual(s["ad2e_spell"]["converted"], 3)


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

    def test_converted_creatures_compile(self):
        names = c.fighter_names()
        self.assertGreaterEqual(len(names), 370)
        for fighter, (book, name) in spread(sorted(names.items()), 25):
            with self.subTest(creature=name):
                report, actor = c.creature_report(book, name)
                self.assertTrue(report["ready"], report["errors"])
                self.assertTrue(report["card"]["abilities"])
                self.assertGreater(actor["speed"], 0)

    def test_multiattack_is_the_first_choice(self):
        """The automatic fighter takes the first usable main action, so a
        creature with Multiattack makes all its attacks when it stands still."""
        import fight
        import combat_log

        report, _ = c.creature_report(*c.fighter_names()["5e-brother-morax"])
        self.assertEqual(next(iter(report["card"]["abilities"])), "Multiattack")
        state, _ = fight.build(["5e-brother-morax"], ["hobgoblin"], 0)
        trace, _, _ = combat_log.record(copy.deepcopy(state), fight.approach, step=r.step)
        self.assertIn("Brother Morax uses Multiattack", fight.prose(trace))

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
            other = evoker if weapon else hob
            reaction = rule["time"] == "before"
            gap = 5 if weapon or reaction or (rule["effects"][0]["op"] == "check"
                                  and rule["effects"][0]["effects"][0]["op"] == "profile"
                                  and not rule["effects"][0]["effects"][0].get("ranged")) else 10
            state = r.start(
                [report, copy.deepcopy(other)],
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
            for label in list(report["card"]["abilities"])[:2]:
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
