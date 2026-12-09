"""Codex 3.5 magic items converted to engine rules
(scripts/importers/codex_dnd35_items.py). Runs without the private export:
the committed table is the source; the sha256 check runs only when the
export is present."""

import copy
import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

from scripts.importers import codex_dnd35_items as cx  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT",
                             ROOT.parent / "private" / "codex-build" / "engine_data.json"))
ALLOWED = {"sha256", "also_sha256", "owner", "gap", "rules", "params", "derive", "pools", "kind",
           "omitted", "enhancement", "bonus_range", "caster_level", "needs", "metamagic", "cast"}


def converted():
    return sorted((k, e) for k, e in cx.table().items() if "rules" in e)


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Table(unittest.TestCase):
    def test_every_converted_row_validates(self):
        rows = converted()
        self.assertGreaterEqual(len(rows), 250)
        for k, entry in rows:
            with self.subTest(row=k):
                cx.check_entry(k.split("|", 2)[2], entry)

    def test_rows_carry_a_receipt_and_no_text(self):
        for k, entry in cx.table().items():
            with self.subTest(row=k):
                self.assertFalse(set(entry) - ALLOWED)
                self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue("rules" in entry or "metamagic" in entry or entry.get("gap")
                                or entry.get("owner"))

    def test_kinds_and_families(self):
        kinds = Counter(p for _, e in converted() for p in e["kind"].split("+"))
        for kind in ("weapon", "worn", "activated", "property", "staff"):
            self.assertGreater(kinds[kind], 0, kind)
        families = Counter(k.split("|")[0] for k, _ in converted())
        self.assertGreater(families["magic_item"], 200)
        self.assertGreater(families["epic_item"], 0)

    def test_existing_converters_keep_their_rows(self):
        for book, name in (("Dungeon Master's Guide v3.5", "Cloak of Resistance"),
                           ("Dungeon Master's Guide v3.5", "Protection"),
                           ("Magic Item Compendium", "Vest Of The Archmagi")):
            self.assertFalse(cx.codex_converted("35", "magic_item", book, name), name)
            self.assertIsNone(cx.codex_gap("35", "magic_item", book, name), name)

    def test_contract(self):
        self.assertTrue(cx.codex_converted("35", "magic_item", "Dungeon Master's Guide v3.5",
                                           "Flame Tongue"))
        self.assertFalse(cx.codex_converted("5e", "magic_item", "Dungeon Master's Guide v3.5",
                                            "Flame Tongue"))
        gap = cx.codex_gap("35", "magic_item", "Dungeon Master's Guide v3.5",
                           "Javelin of Lightning")
        self.assertEqual(gap, "source: full text unreadable (OCR): the bolt's damage dice")

    def test_flame_tongue(self):
        rules, receipt = cx.compile_item("Flame Tongue", attack=6, damage_bonus=3)
        sword = rules["Flame Tongue"]["effects"][0]
        self.assertEqual((sword["accuracy"], sword["dice"], sword["bonus"], sword["critical"]),
                         (7, "1d8", 4, 19))
        self.assertEqual(sword["riders"], [dict(kind="fire", value="1d6")])
        ray = rules["Fiery Ray"]
        self.assertEqual(ray["cost"], {"cx_flame_tongue": 1})
        self.assertEqual(receipt["pools"], {"cx_flame_tongue": {"max": 1, "reset": "day"}})
        # Flaming burst: 1d10 fire per step of the x2 multiplier on a
        # confirmed critical (abilities CRIT_RIDERS); nothing is omitted.
        self.assertEqual(sword["crit_riders"],
                         [dict(kind="fire", value="1d10", per_multiplier=True)])
        self.assertEqual(receipt["omitted"], [])

    def test_burst_properties(self):
        for name, kind, rider, crit in (("Screaming Burst", "sonic", "1d4", "1d8"),
                                        ("Psychokinetic Burst", "force", "1d4", "1d6")):
            rules, receipt = cx.compile_item(name, attack=4, dice="1d8", damage_bonus=2,
                                             critical=20, multiplier=3)
            (e,) = rules[name]["effects"]
            self.assertEqual(e["riders"], [dict(kind=kind, value=rider)])
            self.assertEqual(e["crit_riders"], [dict(kind=kind, value=crit, per_multiplier=True)])
            self.assertEqual(e["multiplier"], 3)
            self.assertTrue(any("immune to critical hits" in x for x in receipt["omitted"]))

    def test_property_and_parameters(self):
        rules, _ = cx.compile_item("Energy Aura", attack=4, dice="2d6", damage_bonus=4,
                                   critical=19, multiplier=2, kind="cold")
        (e,) = rules["Energy Aura"]["effects"]
        self.assertEqual(e["riders"], [dict(kind="cold", value="1d6")])
        with self.assertRaises(ValueError):
            cx.compile_item("Energy Aura", kind="radiant")
        with self.assertRaises(ValueError):
            cx.compile_item("Flame Tongue", level=3)
        rules, _ = cx.compile_item("Vest Of Resistance", bonus=3)
        self.assertEqual({e["value"] for e in rules["Vest Of Resistance"]["effects"]}, {3})
        with self.assertRaises(ValueError):
            cx.compile_item("Vest Of Resistance", bonus=6)

    def test_flat_damage_and_profile_fields(self):
        rules, _ = cx.compile_item("Collision", attack=4, dice="1d8", damage_bonus=3,
                                   critical=19, multiplier=2)
        (e,) = rules["Collision"]["effects"]
        self.assertEqual(e["bonus"], 8)
        rules, _ = cx.compile_item("Precise", attack=4, dice="1d8", damage_bonus=0,
                                   critical=20, multiplier=3)
        (e,) = rules["Precise"]["effects"]
        self.assertIs(e["ranged"], True)
        self.assertIs(e["shoot_into_melee"], False)
        rules, _ = cx.compile_item("Impaling", attack=4, dice="1d8", damage_bonus=2,
                                   critical=20, multiplier=3)
        self.assertTrue(rules["Impaling Strike"]["effects"][0]["touch"])

    def test_staff_spells_come_from_the_spell_converters(self):
        rules, receipt = cx.compile_item("Cacophony", book="Arms and Equipment Guide")
        self.assertIn("Shatter", rules)
        self.assertEqual(rules["Shatter"]["cost"], {"cx_cacophony": 1})
        self.assertEqual(receipt["caster_level"], 10)

    def test_a_power_can_spend_several_charges(self):
        rules, receipt = cx.compile_item("Bag Of Boulders", book="Magic Item Compendium")
        self.assertEqual(rules["Boulder (3 charges)"]["cost"], {"cx_bag_of_boulders": 3})
        self.assertEqual(rules["Boulder (3 charges)"]["effects"][0]["dice"], "4d6")

    def test_skill_bonus_items_convert(self):
        # The skill-modifier sweep (specs BATCH6): skill.<name>, check.<ability>
        # and initiative modifiers the engine has had since #245.
        mods = lambda rule: [(e["stat"], e["value"], e.get("bonus")) for e in rule["effects"]]
        rules, _ = cx.compile_item("Warning", book="Magic Item Compendium")
        self.assertEqual(mods(rules["Warning"]), [("initiative", 5, "insight")])
        rules, _ = cx.compile_item("Armbands Of Might", book="Magic Item Compendium")
        self.assertEqual(mods(rules["Armbands Of Might"]),
                         [("check.str", 2, None), ("skill.climb", 2, None),
                          ("skill.jump", 2, None), ("skill.swim", 2, None)])
        rules, receipt = cx.compile_item("Brute Gauntlets", book="Magic Item Compendium")
        self.assertEqual(rules["3 Charges"]["cost"], {"cx_brute_gauntlets": 3})
        self.assertEqual(rules["3 Charges"]["time"], "swift")
        self.assertEqual(mods(rules["3 Charges"])[0], ("check.str", 4, "morale"))
        rules, _ = cx.compile_item("Elixir of Hiding", book="Dungeon Master's Guide v3.5")
        hide, = rules["Elixir of Hiding"]["effects"]
        self.assertEqual((hide["stat"], hide["value"], hide["turns"]), ("skill.hide", 10, 600))

    def test_no_stale_skill_modifier_tag(self):
        stale = [k for k, e in cx.table().items()
                 if e.get("gap") == "needs primitive: skill modifier"]
        self.assertEqual(stale, [])

    def test_report_matches_the_table(self):
        doc = (ROOT / "migration" / "CODEX_dnd35_items.md").read_text(encoding="utf8")
        start = doc.index("<!-- generated: python scripts/importers/codex_dnd35_items.py -->")
        end = doc.index("<!-- end generated -->")
        self.assertEqual(doc[start:end].split("\n", 1)[1].strip(), cx.markdown())

    @unittest.skipUnless(EXPORT.exists(), "private Codex export not present")
    def test_receipts_match_the_export(self):
        self.assertEqual(cx.verify(EXPORT), {})


def hobgoblin_with(name, book):
    card = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
    # The SRD hobgoblin's scores: an item that changes an ability score
    # (Warlord's breastplate, Foxhide Armor) needs the base score.
    card.setdefault("attributes", dict(str=13, dex=11, con=12, int=10, wis=9, cha=8))
    # A Constitution change (Crazed) moves hit points by HD: the SRD
    # hobgoblin is a 1st-level warrior.
    card.setdefault("hd", 1)
    # An item that changes Strength (Crazed, Robe of Powerlessness) moves the
    # longsword's totals by the delta, so the profile names the abilities its
    # totals fused, as a D35E import records them (d35e_import ability_terms).
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            if e["op"] == "profile":
                e.setdefault("ability_terms", dict(attack="str", damage="str", halves=2))
    # An item that spends the wielder's spell slots (a runestaff) needs them.
    _, entry = cx._pick(name, book)
    values = cx.resolve(entry, {})
    for need in entry.get("needs", []):
        card.setdefault("pools", {})[cx._bind(need, values)] = {"max": 2, "reset": "day"}
    card, receipt = cx.equip(card, name, book)
    return card, receipt


def duel(path, seed):
    report = characters.compile_files([path])
    assert report["ready"], report["errors"]
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    # The SRD hobgoblin's scores and type: an entanglement's Dexterity penalty
    # needs a base score, a creature-type filter (healing circle harms undead
    # only) the target's type; the control card records neither.
    hob["card"]["attributes"] = dict(str=13, dex=11, con=12, int=10, wis=9, cha=8)
    hob["card"]["type"] = {"type": "humanoid", "subtypes": ["goblinoid"]}
    state = r.start(
        [report, hob],
        [dict(id="Wielder", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"],
              living=True,
              dodge_override=dict(value=0, label="item fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    # Injured, so healing items are legal on the first turn.
    state["units"][0]["native"]["hp"] = 2
    return state


def plan_for(entry, rules):
    for label, rule in rules.items():
        if rule["time"] == "main":
            return label, {"main": label}
        if rule["time"] == "swift":
            return label, {"swift": label, "main": "pass"}
    return None, {"main": "Longsword"}


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted item equips the control hobgoblin, and its first turn
    against a second hobgoblin is the same on the Python reference and the
    Rust kernel."""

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

    def test_converted_items_match_on_the_kernel(self):
        kinds, rows = Counter(), 0
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wielder.json"
            for k, entry in converted():
                family, book, name = k.split("|", 2)
                with self.subTest(item=k):
                    card, _ = hobgoblin_with(name, book)
                    card["name"] = "Wielder"
                    path.write_text(json.dumps(card), encoding="utf8")
                    label, plan = plan_for(entry, {x: card["abilities"][x]
                                                   for x in entry["rules"]
                                                   if x in card["abilities"]})
                    log = self.same_turn(duel(path, rows % 3), plan)
                    if label:
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]),
                                        (label, log["events"][:4]))
                    rows += 1
                    for part in entry["kind"].split("+"):
                        kinds[part] += 1
        self.assertGreaterEqual(rows, 40)
        self.assertGreaterEqual(len(kinds), 5)


if __name__ == "__main__":
    unittest.main()
