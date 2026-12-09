"""Converted 5e Codex rows whose text was recovered from the sourcebooks.

Book text is private and is not in this repository. The parse tests below use
an invented stat block. The tests over the real rows read the owner's private
Codex export (NEW_PATH_CODEX_EXPORT, or private/codex-build beside the
checkout) and skip, saying why, where it is absent, as on CI.
"""

import copy
import json
import sys
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from abilities import validate_effect  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from scripts import importers  # noqa: E402
from scripts.importers import dnd5e_recovered as rec  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
PRIVATE = rec.export_path() is not None and bool(rec.recovered_rows())
NO_EXPORT = ("private Codex export with recovered text absent (set NEW_PATH_CODEX_EXPORT); "
             "book text is never committed, so these rows exist only on the owner's machine")

# An invented stat block in the printed 5e layout (not from any book).
BRUTE = {
    "fam": "dnd5e_creature", "name": "Test Brute", "sys": "D&D 5e", "book": "Invented",
    "text_source": "recovered",
    "f": {"size": "Medium", "type": "humanoid", "ac": "14", "hp": "45", "speed": "30 ft.",
          "cr": "3", "STR": "16", "DEX": "12", "CON": "14", "INT": "8", "WIS": "10",
          "CHA": "9"},
    "full": "\n".join([
        "Test Brute", "Medium humanoid, neutral", "Armor Class 14 (hide armor)",
        "Hit Points 45 (7d8 + 14)", "Speed 30 ft.", "Saving Throws Str +5, Con +4",
        "Damage Immunities fire", "Challenge 3 (700 XP)", "",
        "Thick Hide. The brute shrugs off small cuts.", "", "Actions", "",
        "Multiattack. The brute makes two greataxe attacks.", "",
        "Greataxe. Melee Weapon Attack: +5 to hit, reach 5 ft., one",
        "creature. Hit: 9 (1d12 + 3) slashing damage plus 3 (1d6) fire damage.", "",
        "Roar (Recharge 5-6). Each creature that can hear the brute is shaken.", "",
        "Javelin. Ranged Weapon Attack: +5 to hit, range 30/120 ft., one creature.",
        "Hit: 6 (1d6 + 3) piercing damage.", "",
        "Reactions", "", "Parry. The brute adds 2 to its AC against one melee attack.",
    ]),
}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted_rows(family):
    out = []
    for (fam, book, _), row in sorted(rec.recovered_rows().items(), key=lambda kv: str(kv[0])):
        if fam == family and rec._row_result(fam, book, row["name"])[0]:
            out.append(row)
    return out


def item_rule(row):
    """(rule, receipt, pools) of a converted recovered item: the reviewed
    table's rule, or the weapon idiom's."""
    if rec.row_key(row) in rec.reviewed().get("rules", {}):
        return rec.compile_reviewed(row, **rec.SAMPLE)
    rule, receipt = rec.compile_item(row, **rec.SAMPLE)
    return rule, receipt, {}


class Registration(unittest.TestCase):
    def test_registered_after_the_srd_converter(self):
        names = [m.NAME for m in importers.converters()]
        self.assertIn(rec.NAME, names)
        self.assertLess(names.index("dnd5e"), names.index(rec.NAME))

    def test_only_5e_families_answer(self):
        self.assertFalse(rec.codex_converted("35", "dnd5e_creature", "x", "y"))
        self.assertIsNone(rec.codex_gap("5e", "feat", "x", "y"))


class Parse(unittest.TestCase):
    """The stat-block parse on an invented block: values are read, averages
    are checked against their dice, and what is not executed is listed."""

    def test_invented_block_becomes_a_card(self):
        record, overlay, gaps, actor = rec.creature_overlay(copy.deepcopy(BRUTE))
        self.assertEqual((record["hit_dice"], record["proficiency_bonus"]), ("7d8", 2))
        axe = overlay["abilities"]["Greataxe"]["effects"][0]
        # 3.5 BAB 7 * 3/4 = 5, plus Str +3 (5e +5 to hit minus proficiency 2).
        self.assertEqual((axe["accuracy"], axe["dice"], axe["bonus"], axe["riders"],
                          axe["power_category"]),
                         (8, "1d12", 3, [dict(kind="fire", value="1d6")], "two_hand"))
        javelin = overlay["abilities"]["Javelin"]["effects"][0]
        self.assertEqual((javelin["ranged"], javelin["max_range"]), (True, 30))
        multi = overlay["abilities"]["Multiattack"]
        self.assertTrue(multi["full_round"])
        self.assertEqual(multi["effects"][0]["offsets"], [0, 0])
        self.assertEqual(overlay["resistance"], {"fire": "immune"})
        self.assertEqual(overlay["saves"]["fort"], 2 + 3 + 2)
        # Roar (Recharge 5-6) is read as a d6 recharge; its prose effect is the gap.
        roar = next(x for x in record["actions"] if x["name"] == "Roar")
        self.assertEqual(roar["usage"], dict(type="recharge on roll", dice="1d6", min_value=5))
        self.assertEqual(gaps["source: effect only in description"], 1)
        self.assertNotIn("needs primitive: recharge on roll", gaps)
        self.assertEqual((gaps["special ability"], gaps["reaction"]), (1, 1))
        self.assertEqual(actor, dict(speed=30, reach=5))
        report = rec.creature_report(copy.deepcopy(BRUTE))
        self.assertTrue(report["ready"], report["errors"])
        for rule in report["card"]["abilities"].values():
            for effect in rule["effects"]:
                validate_effect(effect, set())

    def test_refusals_are_named(self):
        cases = (
            ("Hit: 9 (1d12 + 3)", "Hit: 10 (1d12 + 3)",
             "source: damage average disagrees with its dice (OCR)"),
            ("Hit Points 45", "Hit Points 46", "source: Hit Points line not legible or "
             "disagrees with the row"),
            ("Melee Weapon Attack: +5 to hit, reach 5 ft.", "Melee Weapon Attack: +5 to hit, "
             "range 5 ft.", "source: attack header gives reach for a ranged or range for a "
             "melee attack"),
        )
        for old, new, tag in cases:
            row = copy.deepcopy(BRUTE)
            row["full"] = row["full"].replace(old, new)
            with self.subTest(tag=tag):
                try:
                    _, overlay, gaps, _ = rec.creature_overlay(row)
                except rec.Unsupported as exc:
                    self.assertEqual(exc.tag, tag)
                else:
                    self.assertIn(tag, gaps)
        row = copy.deepcopy(BRUTE)
        row["full"] = row["full"].replace("two greataxe attacks", "two greataxe or javelin "
                                          "attacks")
        _, overlay, gaps, _ = rec.creature_overlay(row)
        self.assertNotIn("Multiattack", overlay["abilities"])
        self.assertIn("multiattack: multiattack choice between options", gaps)

    def test_weapon_items(self):
        row = dict(fam="dnd5e_item", name="Test Blade", f=dict(item_type="Weapon",
                   subtype="(longsword)"),
                   full="Test Blade\nYou gain a +2 bonus to attack and damage rolls made "
                        "with this magic weapon.")
        rule, receipt = rec.compile_item(row, attack=5, damage_bonus=3)
        self.assertEqual(rule["effects"][0]["accuracy"], 7)
        self.assertEqual(rule["effects"][0]["bonus"], 5)
        self.assertEqual((receipt["base_weapon"], receipt["magic_bonus"]), ("Longsword", 2))
        for change, tag in (
                (dict(full=row["full"] + " It deals an extra 1d6 fire damage."),
                 "source: added or changed damage only in description"),
                (dict(full="Test Blade\nIt hums."),
                 "source: weapon effect only in description (no single +N to attack and "
                 "damage)"),
                (dict(f=dict(item_type="Weapon", subtype="(any sword)")),
                 "source: base weapon 'any sword' is not one SRD 5.1 weapon"),
                (dict(f=dict(item_type="Wondrous Item")),
                 "source: wondrous item effect only in description")):
            with self.subTest(tag=tag), self.assertRaises(rec.Unsupported) as ctx:
                rec.compile_item(dict(row, **change), attack=5, damage_bonus=3)
            self.assertEqual(ctx.exception.tag, tag)


class OcrReadings(unittest.TestCase):
    """Score and hit-dice readings through scan damage, on invented lines:
    a reading counts only when the stat block checks itself."""

    def scores(self, line):
        row = dict(f={})
        return rec.scores_from(row, "Speed 30 ft. STR DEX CON INT WIS CHA " + line
                               + " Skills Stealth +4")

    def test_scores_read_through_scan_damage(self):
        # '+' scanned as '4' or '#', '(' lost or read as '4', stray marks between.
        got = self.scores("16 (43) 12(#1) = 1442) 9 (-1) ~ 10(40) 1743)")
        self.assertEqual(list(got.values()), [16, 12, 14, 9, 10, 17])

    def test_scores_that_disagree_with_their_modifier_are_refused(self):
        for line in ("16 (+4) 12 (+1) 14 (+2) 9 (-1) 10 (+0) 17 (+3)",   # 16 is +3
                     "16 (+3) 12 (+1) 14 (+2) 9 (-1) 10 (+0) 17x(+3)",    # foreign mark
                     "16 (+3) 12 (+1) 14 (+2) 9 (-1) 10 (+0)"):           # five pairs
            with self.subTest(line=line), self.assertRaises(rec.Unsupported) as ctx:
                self.scores(line)
            self.assertEqual(ctx.exception.tag, "source: ability scores not legible (OCR)")

    def test_hit_dice_read_through_scan_damage(self):
        row = dict(f=dict(size="Large"))
        for shown in ("9d10 + 18", "9410 + 18", "9010 + 18", "9d 10 + 18"):
            with self.subTest(shown=shown):
                self.assertEqual(rec.hit_dice_from(row, f"Hit Points 67 ({shown}) Speed", 67),
                                 "9d10")
        for shown, tag in (
                ("9d10 + 17", "source: hit points disagree with the hit dice (OCR)"),
                ("9412 + 18", "source: Hit Points line not legible or disagrees with the row"),
                ("9418 + 18", "source: Hit Points line not legible or disagrees with the row")):
            with self.subTest(shown=shown), self.assertRaises(rec.Unsupported) as ctx:
                rec.hit_dice_from(row, f"Hit Points 67 ({shown}) Speed", 67)
            self.assertEqual(ctx.exception.tag, tag)


INVENTED_ITEM = dict(fam="dnd5e_item", book="Invented", name="Test Censer",
                     f=dict(item_type="Wondrous Item"),
                     full="Test Censer\nA made-up brass pot that coughs sparks when shaken.")


class ReviewedItems(unittest.TestCase):
    """The reviewed-item path on an invented row and an invented table entry."""

    def setUp(self):
        self.addCleanup(rec.reviewed.cache_clear)
        rec.reviewed.cache_clear()
        self.table = dict(rules={}, gaps={})
        self.patch = unittest.mock.patch.object(rec, "reviewed", lambda: self.table)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.key = rec.row_key(INVENTED_ITEM)
        self.sha = rec.text_digest(INVENTED_ITEM)

    def test_blast_rule_binds_and_validates(self):
        self.table["rules"][self.key] = dict(
            kind="rule", sha256=self.sha, activation="item", scope="cone", omitted=[],
            params=[dict(name="dc", input="dc")],
            pools={"Test Censer": dict(max=2, reset="day")},
            rule=dict(time="main", cost={"Test Censer": 1}, needs_sight=True, effects=[
                dict(op="energy", value="2d6", kind="fire", target="other", save="ref",
                     dc="$dc", half=True, cone=15)]))
        rule, receipt, pools = rec.compile_reviewed(INVENTED_ITEM, dc=14)
        self.assertEqual(rule["effects"][0]["dc"], 14)
        self.assertEqual(pools, {"Test Censer": dict(max=2, reset="day")})
        for effect in rule["effects"]:
            validate_effect(effect, set(pools))
        self.assertEqual(rec._item_result(INVENTED_ITEM), (True, None))

    def test_weapon_and_spell_kinds_reuse_the_srd_compilers(self):
        self.table["rules"][self.key] = dict(kind="weapon", sha256=self.sha, base="Longsword",
                                             bonus=1, omitted=["a glow"])
        rule, receipt, _ = rec.compile_reviewed(INVENTED_ITEM, attack=4, damage_bonus=2)
        self.assertEqual((rule["effects"][0]["accuracy"], rule["effects"][0]["bonus"],
                          receipt["base_weapon"]), (5, 3, "Longsword"))
        self.table["rules"][self.key] = dict(
            kind="spell", sha256=self.sha, spell="fireball", charges=2,
            pools={"Test Censer": dict(max=4, reset="day")}, omitted=[])
        rule, receipt, _ = rec.compile_reviewed(INVENTED_ITEM, dc=15)
        self.assertEqual((rule["cost"], rule["effects"][0]["dc"]), ({"Test Censer": 2}, 15))
        self.assertIn("spreads around corners", receipt["omitted"])
        self.table["rules"][self.key]["spell"] = "magic missile"
        with self.assertRaises(rec.Unsupported) as ctx:
            rec.compile_reviewed(INVENTED_ITEM)
        self.assertEqual(ctx.exception.tag,
                         "spell from the item: source: delivery only in description")

    def test_changed_text_and_reviewed_gaps(self):
        self.table["gaps"][self.key] = dict(gap="needs primitive: wall", sha256=self.sha)
        self.assertEqual(rec._item_result(INVENTED_ITEM), (False, "needs primitive: wall"))
        changed = dict(INVENTED_ITEM, full=INVENTED_ITEM["full"] + " Twice.")
        self.assertEqual(rec._item_result(changed), (False, rec.CHANGED))
        self.table["gaps"].clear()
        self.table["rules"][self.key] = dict(kind="weapon", sha256=self.sha, base="Club",
                                             bonus=1, omitted=[])
        with self.assertRaises(rec.Unsupported) as ctx:
            rec.compile_reviewed(changed)
        self.assertEqual(ctx.exception.tag, rec.CHANGED)

    def test_unreviewed_items_name_the_first_idiom(self):
        for text, gap in (
                ("It hums softly on a shelf.",
                 rec.NO_COMBAT),
                ("Holding it, you have resistance to cold damage.",
                 "needs converter: resistance granted by the item (abilities DAMAGE_RESPONSE "
                 "halve.<kind>)"),
                ("You can cast the fireball spell from it (save DC 15).",
                 "source: spell cast from the item not reviewed (fireball)"),
                ("You can cast the sleep spell from it; sleepers take no damage.",
                 "spell from the item: none is a compiled SRD 5.1 damage or healing spell"),
                ("It summons a helper that makes one attack.",
                 "source: summoned creature's stat block is not in the entry")):
            with self.subTest(gap=gap):
                self.assertEqual(rec.item_gap(dict(INVENTED_ITEM, full=text)), gap)


@unittest.skipUnless(PRIVATE, NO_EXPORT)
class PrivateRows(unittest.TestCase):
    def test_every_recovered_row_converts_or_names_its_gap(self):
        results = rec.results()
        summary = rec.summary(results)
        self.assertGreaterEqual(summary["dnd5e_creature"]["converted"], 74)
        self.assertGreaterEqual(summary["dnd5e_item"]["converted"], 14)
        for x in results:
            with self.subTest(name=x["name"]):
                self.assertTrue(x["converted"] or x["gap"])
                self.assertFalse(x["converted"] and x["gap"])

    def test_rows_that_already_had_text_are_left_alone(self):
        from scripts import rule_sources

        for row in rule_sources.exported(rec.export_path()):
            if row["fam"] in rec.FAMILIES and row.get("text_source") != "recovered":
                self.assertEqual(rec._row_result(row["fam"], row.get("book"), row["name"]),
                                 (False, None), row["name"])

    def test_converted_entries_validate(self):
        for row in converted_rows("dnd5e_creature"):
            report = rec.creature_report(row)
            self.assertTrue(report["ready"], (row["name"], report["errors"]))
            pools = set(report["card"].get("pools", {}))
            for rule in report["card"]["abilities"].values():
                for effect in rule["effects"]:
                    validate_effect(effect, pools)
        for row in converted_rows("dnd5e_item"):
            rule, receipt, pools = item_rule(row)
            self.assertTrue(receipt["omitted"] or receipt["activation"] != "attack", row["name"])
            for effect in rule["effects"]:
                validate_effect(effect, set(pools))

    def test_reviewed_rows_match_the_export(self):
        table = rec.reviewed()
        rows = {rec.row_key(r): r for r in rec.recovered_rows().values()}
        for part in ("rules", "gaps"):
            for k, entry in table[part].items():
                with self.subTest(row=k):
                    self.assertIn(k, rows)
                    self.assertEqual(entry["sha256"], rec.text_digest(rows[k]))


@unittest.skipUnless(PRIVATE, NO_EXPORT)
@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Each converted creature action and weapon in a fight against the control
    hobgoblin: the turns are identical on the Python reference and the Rust
    kernel for the same dice tape. Defense 10 is the labelled fixture."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])

    def same_turn(self, state, plan):
        # Roll the turn live, then replay its dice on both engines.
        state = {k: v for k, v in state.items() if k not in ("tape", "cursor")}
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return a, la

    def fight(self, report, label, gap, seed, rounds=3):
        """``rounds`` turns of the creature using ``label`` while the
        hobgoblin swings back, each turn compared on both engines."""
        state = r.start(
            [copy.deepcopy(report), copy.deepcopy(self.hob)],
            [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
             dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"],
                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
            seed, scoped=True,
        )
        state["order"] = [0, 1]
        state["units"][1]["native"]["hp"] = 400
        used = 0
        for _ in range(rounds * 2):
            _, actor = r.upcoming(state)
            plan = {"main": label} if actor == "Beast" else {}
            state, log = self.same_turn(state, plan)
            used += any(e.get("ability") == label for e in log["events"])
            if state["winner"] is not None:
                break
        return used

    def test_converted_creatures_fight_identically(self):
        monsters = turns = 0  # turns: creature actions fought
        for row in converted_rows("dnd5e_creature"):
            report = rec.creature_report(row)
            for label, rule in report["card"]["abilities"].items():
                if rule.get("time") == "initial":
                    continue  # the damage-response rule: no main action
                ranged = all(e.get("ranged") for e in rule["effects"])
                with self.subTest(monster=row["name"], action=label):
                    used = self.fight(report, label, 10 if ranged else 5, seed=monsters)
                    self.assertGreater(used, 0)
                    turns += 1
            monsters += 1
        self.assertGreaterEqual(monsters, 74)
        self.assertGreaterEqual(turns, 110)

    def test_converted_weapons_fight_identically(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_dnd5e_recovered_wielder.json"
        count = 0
        try:
            for row in converted_rows("dnd5e_item"):
                rule, _, pools = item_rule(row)
                if rule["time"] != "main":
                    continue  # a worn bonus: compiled in test_converted_entries_validate
                label = "5e recovered item"
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = rule
                sheet.setdefault("pools", {}).update(pools)
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], report["errors"])
                gap = 10 if rule["effects"][0].get("ranged") else 5
                if rule["effects"][0].get("op") == "energy":
                    gap = min(10, rule["effects"][0].get("cone", 10))
                for seed in range(2):
                    with self.subTest(weapon=row["name"], seed=seed):
                        state = r.start(
                            [copy.deepcopy(evoker), copy.deepcopy(report)],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[gap, 0, 0], speed=30,
                                  standard=["Longsword"],
                                  living=bool(rule.get("living_self")))],
                            seed, scoped=True,
                        )
                        state["order"] = [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        _, log = self.same_turn(state, {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 12)


if __name__ == "__main__":
    unittest.main()
