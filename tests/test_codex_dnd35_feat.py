"""Codex 3.5 feats and epic feats (scripts/importers/codex_dnd35_feat.py):
the committed table, sheet opt-in, prerequisites, the Codex hook, and
Python-versus-kernel parity of every converted row.

Runs without the private Codex export: the receipts are checked against it
only when NPE_CODEX_EXPORT names it."""

import copy
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
import translator_scores  # noqa: E402
from importers import codex_dnd35_feat as c  # noqa: E402
from importers.codex_dnd35_feat_lib import build, translations  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
CLASS_POOLS = {"turn_undead": {"max": 3, "reset": "day"}, "spell_slots": {"max": 3, "reset": "day"},
               "power_points": {"max": 5, "reset": "day"}}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def control(name):
    return json.loads((CONTROLS / name).read_text(encoding="utf8"))


def converted():
    return sorted((k, v) for k, v in c.table().items() if "rule" in v)


def params_for(entry):
    p = dict(entry.get("sample", {}))
    if "weapon" in p:
        p["weapon"] = "Longsword"
    return p


# The SRD 3.5 hobgoblin warrior's scores and Hit Dice, for the rows that raise
# an ability score (Great Strength): a modifier needs the base score it
# changes (abilities.check_ability_mod).
HOBGOBLIN_SCORES = dict(attributes=dict(str=13, dex=13, con=14, int=10, wis=9, cha=8), hd=1)


def holder(key, entry, base=None):
    family, book, name = key.split("|", 2)
    card = copy.deepcopy(base or control("hobgoblin-warrior.json"))
    if any(e.get("stat") in ("str", "dex", "con", "int", "wis", "cha")
           for e in entry["rule"]["effects"]):
        card.update(copy.deepcopy(HOBGOBLIN_SCORES))
    card["pools"] = copy.deepcopy(CLASS_POOLS)
    return c.opt_in(card, name, book=book, family=family, **params_for(entry))


def hexer(save):
    """A fixture opponent whose only action forces a ``save`` at a DC the
    holder fails, so that save's windows open."""
    card = control("hobgoblin-warrior.json")
    card["name"] = "Hexer " + save
    effect = {"op": "mod", "stat": "ac", "value": -1, "target": "other", "save": save, "dc": 40,
              "until": "end", "group": "hexer." + save}
    if save == "ref":
        effect = {"op": "energy", "value": "1d4", "kind": "fire", "target": "other",
                  "save": "ref", "dc": 40, "half": True}
    card["abilities"] = {"Hex": {"time": "main", "effects": [effect]}}
    return card


def compile_card(card, tag):
    path = ROOT / "tests" / f"_codex_feat_{tag}.json"
    try:
        path.write_text(json.dumps(card), encoding="utf8")
        report = characters.compile_files([path])
        # As fight.py does for a sheet with its six scores: each attack
        # records the score that feeds it, so a Strength change reaches it.
        translator_scores.sheet_terms(report)
        return report
    finally:
        path.unlink(missing_ok=True)


class Table(unittest.TestCase):
    def test_every_row_has_a_receipt_and_a_rule_or_a_gap(self):
        table = c.table()
        self.assertGreater(len(table), 1300)
        for k, v in table.items():
            with self.subTest(row=k):
                self.assertEqual(k.split("|")[0] in c.FAMILIES, True)
                self.assertTrue(("rule" in v or "metamagic" in v) != ("gap" in v))
                if "metamagic" in v:
                    self.assertRegex(v["sha256"], r"^[0-9a-f]{64}$")
                    self.assertEqual(v["kind"], "metamagic")
                elif "rule" in v:
                    self.assertRegex(v["sha256"], r"^[0-9a-f]{64}$")
                    self.assertIn(v["kind"], ("modifier", "stance", "activated", "reaction"))
                else:
                    self.assertTrue(v["gap"].startswith(("needs ", "source: ", "out of combat",
                                                         "engine built-in", "covered elsewhere")))

    def test_table_matches_the_translations(self):
        for k, v in converted():
            with self.subTest(row=k):
                self.assertEqual(v["rule"], translations.T[k]["rule"])

    def test_no_source_text_in_the_table(self):
        # Receipts and engine rules only: no field longer than a short note.
        def strings(x):
            if isinstance(x, dict):
                for v in x.values():
                    yield from strings(v)
            elif isinstance(x, list):
                for v in x:
                    yield from strings(v)
            elif isinstance(x, str):
                yield x
        longest = max(len(s) for s in strings(c.table()))
        self.assertLess(longest, 120)

    @unittest.skipUnless(os.environ.get("NPE_CODEX_EXPORT"), "private Codex export not given")
    def test_receipts_match_the_export(self):
        self.assertEqual(c.verify(c.export_digests()), [])


class Compile(unittest.TestCase):
    def test_every_converted_row_validates_on_a_real_sheet(self):
        rows = converted()
        self.assertGreaterEqual(len(rows), 40)
        for k, v in rows:
            with self.subTest(row=k):
                report = compile_card(holder(k, v), "compile")
                self.assertTrue(report["ready"], report["errors"])

    def test_weapon_focus(self):
        rule, receipt = c.compile_feat("Weapon Focus", weapon="Longsword")
        self.assertEqual(rule, {"time": "initial", "effects": [
            {"op": "mod", "stat": "accuracy", "value": 1, "group": "codex.weapon_focus.accuracy",
             "until": "encounter"}]})
        self.assertEqual(receipt["scope"], "weapon")
        archer = control("hobgoblin-warrior.json")
        archer["abilities"]["Javelin"] = dict(archer["abilities"]["Longsword"])
        with self.assertRaises(ValueError):
            c.opt_in(archer, "Weapon Focus", weapon="Longsword")  # the javelin too

    def test_parameters_and_derived_values(self):
        rule, _ = c.compile_feat("Air Devotion", character_level=12)
        self.assertEqual(rule["effects"][0]["value"], 4)
        self.assertEqual(rule["cost"], {"codex.air_devotion": 1})
        rule, _ = c.compile_feat("Law Devotion", character_level=15, allocation="ac")
        self.assertEqual((rule["effects"][0]["stat"], rule["effects"][0]["value"]), ("ac", 7))
        rule, _ = c.compile_feat("Armor of God", base_will=6)
        self.assertEqual([e["value"] for e in rule["effects"]], [-6, 6])
        with self.assertRaises(KeyError):
            c.compile_feat("Divine Might")
        with self.assertRaises(ValueError):
            c.compile_feat("Unbelievable Luck", save="charisma")

    def test_scaled_dice(self):
        rule, receipt = c.compile_feat("Infernal Sorcerer Howl", spell_level=5, cha_mod=3)
        howl = rule["effects"][0]
        self.assertEqual((howl["value"], howl["dc"], howl["cone"]), ("5d6", 18, 30))
        self.assertEqual(receipt["needs"], ["spell_slots"])
        with self.assertRaises(ValueError):
            c.compile_feat("Infernal Sorcerer Howl", spell_level=0, cha_mod=3)

    def test_batch7_translations(self):
        rule, _ = c.compile_feat("Insightful Reflexes", int_mod=4, dex_mod=1)
        self.assertEqual(rule["effects"][0]["value"], 3)
        rule, _ = c.compile_feat("Magic Devotion", character_level=9, ranged_touch_attack=7)
        bolt = rule["effects"][0]
        self.assertEqual((bolt["dice"], bolt["max_range"], bolt["touch"]), ("4d6", 50, True))
        self.assertEqual(c.metamagic("Initiate of Garyx")[1:], (0, {"codex.initiate_of_garyx": 1}))

    def test_pools(self):
        card = c.opt_in(control("hobgoblin-warrior.json"), "Unbelievable Luck", save="will")
        card = c.opt_in(card, "Survivor's Luck")
        self.assertEqual(card["pools"]["codex.luck_reroll"]["max"], 3)
        with self.assertRaises(ValueError):
            c.opt_in(control("hobgoblin-warrior.json"), "Divine Might", cha_bonus=2)

    def test_gaps_are_named(self):
        with self.assertRaises(c.Unsupported) as ctx:
            c.compile_feat("Toughness")
        self.assertEqual(ctx.exception.tag, "needs primitive: hit point modifier")

    def test_sheet_entry_hook(self):
        rule, receipt, casting = c.sheet_entry("Mage Slayer", {}, {"codex_feat": "Mage Slayer"})
        self.assertTrue(rule["source"].startswith("Codex feat|Complete_Arcane|MAGE SLAYER"))
        self.assertIsNone(casting)


class Prerequisites(unittest.TestCase):
    def test_parser(self):
        names = {"dodge": "Dodge", "mobility": "Mobility"}
        text = "Prerequisites: Dex 13, Dodge, Mobility, base attack bonus +4, Tumble 5 ranks.\nBenefit: x"
        self.assertEqual(build.parse_prerequisites(text, names), {
            "abilities": {"dex": 13}, "feats": ["Dodge", "Mobility"], "bab": 4,
            "skills": {"Tumble": 5}})
        # OCR-damaged or open-ended skill names go to review, not to a skill
        # no sheet can have.
        text = "Prerequisites: Dodge, Fumble 20 ranks, Knowledge (any) 5 ranks, Spot 4 ranks.\nBenefit: x"
        self.assertEqual(build.parse_prerequisites(text, names), {
            "feats": ["Dodge"], "skills": {"Spot": 4}, "review": 2})

    def test_checks_against_a_sheet(self):
        entry = dict(c.table()["feat|SRD 3.5|Greater Weapon Focus"])
        prereq = entry.get("prerequisites") or {}
        checks = c.check_prerequisites("Greater Weapon Focus", {"bab": 1, "classes": {"Fighter": 1}},
                                       [], book="SRD 3.5")
        if prereq:
            self.assertTrue(any(ch["status"] == "fail" for ch in checks), checks)


class Codex(unittest.TestCase):
    def test_hook(self):
        self.assertTrue(c.codex_converted("35", "feat", "Complete_Arcane", "MAGE SLAYER"))
        self.assertFalse(c.codex_converted("35", "spell", "SRD 3.5", "Fireball"))
        self.assertIsNone(c.codex_gap("35", "spell", "SRD 3.5", "Fireball"))
        self.assertEqual(c.codex_gap("35", "feat", "SRD 3.5", "Toughness"),
                         "needs primitive: hit point modifier")

    def test_rows_other_converters_execute_stay_theirs(self):
        # D35E executes the SRD and ELH epic save feats; PRC8 Power Attack.
        self.assertFalse(c.codex_converted("35", "epic_feat", "Epic Level Handbook", "Armor Skin"))
        self.assertFalse(c.codex_converted("35", "feat", "SRD 3.5", "Power Attack"))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted row, in a fight on both engines: the Python reference
    and the Rust kernel replaying the same dice tape agree turn by turn."""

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
        a.pop("tape", None)
        a.pop("cursor", None)
        return a, la

    def start(self, cards, seed):
        reports = [compile_card(card, f"unit{k}") for k, card in enumerate(cards)]
        for report in reports:
            self.assertTrue(report["ready"], report["errors"])
        state = r.start(
            copy.deepcopy(reports),
            [dict(id="Holder", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="Foe", team="b", position=[5, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
            seed, scoped=True,
        )
        for u in state["units"]:
            u["native"]["hp"] = 80
        return state

    def test_converted_rows_match_on_the_kernel(self):
        rows = converted()
        self.assertGreaterEqual(len(rows), 40)
        kinds, fired = set(), set()
        for k, v in rows:
            kinds.add(v["kind"])
            label = "Codex " + k.split("|", 2)[2]
            for foe in (control("hobgoblin-warrior.json"), *(hexer(x) for x in ("fort", "ref", "will"))):
                for seed in range(2):
                    with self.subTest(row=k, foe=foe["name"], seed=seed):
                        state = self.start([holder(k, v), foe], seed)
                        holder_mods = [m for m in state["units"][0]["mods"]
                                       if m["group"].startswith("codex.")]
                        if v["kind"] == "modifier":
                            self.assertTrue(holder_mods, k)
                            fired.add(k)
                        for _ in range(6):
                            state, log = self.same_turn(state, {})
                            if label in json.dumps(log["events"], ensure_ascii=False):
                                fired.add(k)
                            if state.get("done") or log.get("done"):
                                break
        self.assertEqual(kinds, {"modifier", "stance", "activated", "reaction"})
        # Every row's rule ran in at least one of its fights.
        self.assertEqual(sorted(set(k for k, _ in rows) - fired), [])


if __name__ == "__main__":
    unittest.main()
