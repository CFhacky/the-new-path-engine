"""The vendored 5e SRD 5.1 database and its deterministic conversion to engine rules."""

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from scripts import importers  # noqa: E402
from scripts.importers import dnd5e as d  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted(results):
    return [x for x in results if x["status"] == "converted"]


def spread(items, n):
    """At most n items, spread evenly over the list."""
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[int(k * step)] for k in range(n)]


class Vendor(unittest.TestCase):
    def test_every_file_matches_the_pinned_upstream(self):
        meta = d.upstream()
        self.assertEqual(meta["commit"], "a6212beb4b278917c2cff41c2b04c4ef4f3e0d6f")
        for rel, digest in meta["files"].items():
            self.assertEqual(hashlib.sha256((d.VENDOR / rel).read_bytes()).hexdigest(), digest,
                             rel)
        self.assertEqual(len(d.table("Monsters")), 334)
        self.assertEqual(len(d.table("Spells")), 319)
        self.assertEqual(len(d.table("Equipment")), 237)
        for name in ("Conditions", "Features", "Traits", "Magic-Items"):
            self.assertTrue(d.table(name), name)

    def test_registered_as_an_importer(self):
        self.assertIn(d, importers.converters())


class Spells(unittest.TestCase):
    def test_fireball_is_a_burst_at_range(self):
        rule, receipt = d.compile_spell("Fireball", cost={"slot1": 1}, dc=15)
        self.assertEqual(rule["effects"], [dict(op="energy", value="8d6", kind="fire",
                                                target="other", save="ref", dc=15, half=True,
                                                radius=20, center="other", max_range=150)])
        self.assertTrue(rule["verbal"])
        upcast, _ = d.compile_spell("Fireball", cost={"slot1": 1}, dc=15, slot_level=5)
        self.assertEqual(upcast["effects"][0]["value"], "10d6")
        self.assertEqual(receipt["source"],
                         "vendor/5e-database/src/2014/en/5e-SRD-Spells.json@a6212beb4b27")

    def test_cantrips_scale_by_character_level_and_heals_take_the_modifier(self):
        bolt, _ = d.compile_spell("Fire Bolt", cost={"slot1": 1}, attack=6, level=11)
        self.assertEqual(bolt["effects"], [dict(op="profile", accuracy=6, dice="3d10", bonus=0,
                                                damage_kind="fire", fury=False, ranged=True,
                                                max_range=120)])
        cure, _ = d.compile_spell("Cure Wounds", cost={"slot1": 1}, mod=3, slot_level=2)
        self.assertEqual(cure["effects"], [dict(op="heal", value="2d8+3")])
        with self.assertRaises(ValueError):
            d.compile_spell("Cure Wounds", cost={"slot1": 1})

    def test_line_spell_reads_its_width(self):
        row = d.records("Spells")[d.key("Lightning Bolt")]
        rule, receipt = d.compile_spell("Lightning Bolt", **d.sample_spell_params(row))
        (effect,) = rule["effects"]
        self.assertEqual((effect["line"], effect["kind"], effect["save"], effect.get("half")),
                         (100, "electricity", "ref", True))
        self.assertNotIn("line_width", effect)
        self.assertEqual(receipt["scope"], "visible aim anchor, line from the caster")

    def test_gaps_are_named(self):
        for name, tag in (("Thunderwave", "needs primitive: cube area"),
                          ("Inflict Wounds", "source: rules text not reviewed"),
                          ("Hellish Rebuke", "casting time 1 reaction"),
                          ("Magic Missile", "source: delivery only in description"),
                          ("Harm", "needs primitive: damage that cannot reduce below 1 hit point"),
                          ("Blight", "needs primitive: no effect on undead or constructs"),
                          ("Bless", d.PROSE)):
            with self.subTest(name=name), self.assertRaises(d.Unsupported) as ctx:
                row = d.records("Spells")[d.key(name)]
                d.compile_spell(name, **d.sample_spell_params(row))
            self.assertEqual(ctx.exception.tag, tag)

    def test_every_spell_converts_or_names_its_gap(self):
        results = d.convert_spells()
        self.assertEqual(len(results), 319)
        self.assertGreaterEqual(len(converted(results)), 17)
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_converted_spells_name_the_rules_text_they_leave_out(self):
        """Each converted spell was read against its description: the receipt
        lists every rider the rule does not execute. A save rider recorded in
        the structured data (Sunburst's blindness) must be among them."""
        rows = d.records("Spells")
        done = converted(d.convert_spells())
        self.assertEqual({d.key(x["name"]) for x in done}, set(d.SPELL_OMITTED))
        for x in done:
            with self.subTest(spell=x["name"]):
                self.assertEqual(x["receipt"]["omitted"], d.SPELL_OMITTED[d.key(x["name"])])
                rider = (rows[d.key(x["name"])].get("dc") or {}).get("desc")
                if rider:
                    self.assertTrue(x["omitted"], rider)
        self.assertIn("blinded", " ".join(d.compile_spell(
            "Sunburst", cost={"slot1": 1}, dc=15)[1]["omitted"]))


class Weapons(unittest.TestCase):
    def test_weapon_profiles(self):
        rule, _ = d.compile_weapon("Longsword", attack=5, damage_bonus=3, two_handed=True)
        self.assertEqual(rule["effects"], [dict(op="profile", accuracy=5, dice="1d10", bonus=3,
                                                critical=20, multiplier=2,
                                                power_category="two_hand")])
        bow, _ = d.compile_weapon("Longbow", attack=5, damage_bonus=0)
        self.assertEqual((bow["effects"][0]["ranged"], bow["effects"][0]["max_range"]),
                         (True, 150))
        with self.assertRaises(d.Unsupported) as ctx:
            d.compile_weapon("Chain Mail", attack=0, damage_bonus=0)
        self.assertEqual(ctx.exception.tag, "needs primitive: worn armour item (AC, Dex cap)")


class Monsters(unittest.TestCase):
    def test_hobgoblin_overlay_agrees_with_the_reviewed_one(self):
        """The generated overlay gives the reviewed SRD 5.1 hobgoblin overlay's
        totals and longsword numbers (its 3.5 threat range 19 aside)."""
        reviewed = characters.compile_files(
            [ROOT / "examples/characters/editions/srd51-hobgoblin.json"],
            ROOT / "examples/characters/editions/srd51-hobgoblin.overlay.json",
            d.LAYOUT)
        ours = d.creature_report("Hobgoblin", reviewed=True)
        self.assertTrue(ours["ready"], ours["errors"])
        a, b = reviewed["card"], ours["card"]
        for k in ("hp", "ac", "touch", "initiative", "bab", "saves", "dr", "sr", "defense"):
            self.assertEqual(a[k], b[k], k)
        x, y = a["abilities"]["Longsword"]["effects"][0], b["abilities"]["Longsword"]["effects"][0]
        for k in ("accuracy", "dice", "bonus", "power_category"):
            self.assertEqual(x[k], y[k], k)

    def test_dragon_card(self):
        row, overlay, gaps, actor = d.creature_overlay("Adult Red Dragon")
        self.assertFalse(overlay["reviewed"])
        self.assertEqual(overlay["bab"], 19)
        bite = overlay["abilities"]["Bite"]["effects"][0]
        self.assertEqual((bite["accuracy"], bite["dice"], bite["bonus"], bite["riders"],
                          bite["power_category"]),
                         (27, "2d10", 8, [dict(kind="fire", value="2d6")], "natural"))
        multi = overlay["abilities"]["Multiattack"]
        self.assertTrue(multi["full_round"])
        self.assertEqual([e["offsets"] for e in multi["effects"]], [[0], [0, 0]])
        self.assertEqual(overlay["resistance"], {"fire": "immune"})
        # Recharge 5-6 (5e-database usage) is the engine's recharge on roll.
        self.assertEqual(overlay["abilities"]["Fire Breath"]["recharge"], dict(roll="1d6", min=5))
        self.assertNotIn("needs primitive: recharge on roll", gaps)
        self.assertEqual(actor, dict(speed=40, reach=15))
        report = d.creature_report("Adult Red Dragon")
        self.assertIn("sheet coverage has not been reviewed", report["errors"])

    def test_every_monster_converts_or_names_its_gap(self):
        results = d.convert_monsters()
        self.assertEqual(len(results), 334)
        self.assertGreaterEqual(len(converted(results)), 300)
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])


class Codex(unittest.TestCase):
    def test_rows_convert_only_when_the_stat_block_is_the_srd_one(self):
        self.assertTrue(d.codex_converted("5e", "dnd5e_creature", "Diabolical Designs (5e, 3pp)",
                                          "Balor"))
        self.assertFalse(d.codex_converted("35", "dnd5e_creature",
                                           "Diabolical Designs (5e, 3pp)", "Balor"))
        self.assertEqual(d.codex_gap("5e", "dnd5e_spell", "Tasha's Cauldron of Everything (5e)",
                                     "Blade of Disaster"), d.NO_SOURCE)
        self.assertIsNotNone(d._same_stat_block({"ac": 19, "hp": 1}, d.records("Monsters")["balor"]))


def duel(sheet, seed, gap=10):
    report = characters.compile_files([sheet])
    assert report["ready"], report["errors"]
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    state = r.start(
        [report, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"],
              flat_footed=True,
              dodge_override=dict(value=0, label="spell fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    state["units"][0]["native"]["hp"] = 6
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted entries on a sheet: the first turn is identical on the Python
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

    def test_every_converted_spell_matches_on_the_kernel(self):
        """The evoker casts each converted spell, inlined as its compiled rule."""
        base = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_dnd5e_sheet.json"
        kinds, count = set(), 0
        try:
            for item in converted(d.convert_spells()):
                label = "5e " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = item["rule"]
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                for seed in range(3):
                    with self.subTest(spell=item["name"], seed=seed):
                        effect = item["rule"]["effects"][0]
                        gap = 5 if effect["op"] == "profile" and not effect.get("ranged") else 10
                        log = self.same_turn(duel(tmp, seed, gap), {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                kinds.add(item["effect"])
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 17)
        self.assertEqual(kinds, {"energy", "profile", "heal"})

    def test_every_converted_weapon_matches_on_the_kernel(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_dnd5e_wielder.json"
        count = 0
        try:
            for item in converted(d.convert_equipment()):
                label = "5e " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = item["rule"]
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], report["errors"])
                for seed in range(2):
                    with self.subTest(weapon=item["name"], seed=seed):
                        state = r.start(
                            [copy.deepcopy(evoker), copy.deepcopy(report)],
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
                        log = self.same_turn(state, {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 30)

    def test_converted_monsters_match_on_the_kernel(self):
        """Every action of every converted monster against the control
        hobgoblin. Defense 10 and the review flag are labelled
        fixtures."""
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        turns, monsters = 0, 0
        for item in converted(d.convert_monsters()):
            report = d.creature_report(item["name"], reviewed=True)
            self.assertTrue(report["ready"], (item["name"], report["errors"]))
            card = report["card"]
            # Main actions (the damage-response rule is initial).
            labels = [k for k, v in card["abilities"].items() if v.get("time") != "initial"]
            for label in labels:
                with self.subTest(monster=item["name"], action=label):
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
                    turns += 1
            monsters += 1
        self.assertGreaterEqual(monsters, 300)
        self.assertGreater(turns, 600)


class Report(unittest.TestCase):
    def test_import_report_matches_the_converter(self):
        text = (ROOT / "migration" / "IMPORT_dnd5e.md").read_text(encoding="utf8")
        start = text.index("<!-- generated: python scripts/importers/dnd5e.py --markdown -->")
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        expected = d.markdown({name: f() for name, f in sorted(d.CONVERTERS.items())})
        self.assertEqual(body.rstrip("\n"), expected)


if __name__ == "__main__":
    unittest.main()
