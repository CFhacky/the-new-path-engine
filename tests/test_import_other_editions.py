"""scripts/importers/other_editions.py: vendored sources, conversion and gaps,
and Python-versus-kernel parity of every converted rule."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities as a_  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from scripts import importers, rule_sources  # noqa: E402
from scripts.importers import other_editions as oe  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted_rows():
    """(book, name, bonus) for every converted Codex row and +N variant."""
    out = []
    seen = set()
    for row in rule_sources.registry():
        if rule_sources.edition(row["sys"]) != "35" or row["fam"] not in oe.ITEM_FAMILIES:
            continue
        result = oe.item_result(row.get("book"), row["name"])
        if result["status"] != "converted" or (row.get("book"), row["name"]) in seen:
            continue
        seen.add((row.get("book"), row["name"]))
        for bonus in result["variants"]:
            out.append((row.get("book"), row["name"], bonus))
    return out


class Vendor(unittest.TestCase):
    def test_sources_match_their_pins(self):
        pins = {
            oe.TRICALC: ("https://github.com/ruoyichen2016/tricalculator",
                         "85c1a2245389653aeab675fa6cc14c1b673110bd"),
            oe.DEATHWATCH: ("https://github.com/cec-software/deathwatch_foundryvtt",
                            "81de1d69600dc5d9d86517485fa8ef4da283ade9"),
            oe.WFRP2E: ("https://github.com/moo-man/WFRP2e-FoundryVTT",
                        "e6de68dc1bc0938d6f0f33f4240754c79212e8ef"),
        }
        for folder, (url, commit) in pins.items():
            meta = oe.upstream(folder)
            self.assertEqual((meta["url"], meta["commit"]), (url, commit))
            on_disk = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
            self.assertEqual(on_disk - {"UPSTREAM.json"}, set(meta["files"]), folder.name)
        # The loaders read every pinned file and refuse a changed one.
        self.assertGreater(len(oe.tricalc()), 15000)
        self.assertGreater(len(oe.deathwatch()), 900)
        self.assertGreater(len(oe.wfrp2e()), 500)


class Conversion(unittest.TestCase):
    def test_typed_modifiers_map_to_engine_stats(self):
        def record(target, value=2, **extra):
            mod = dict(target=target, operation="add", value=dict(numerator=value, denominator=1),
                       bonus_type="Resistance", **extra)
            return {"effects": [dict(phase="equipment", action=dict(action="modify", modifier=mod))]}

        effects = oe.item_effects(record("SAVE.Fortitude,Reflex,Will"), "oe.x")
        self.assertEqual([(e["stat"], e["value"]) for e in effects],
                         [("fort", 2), ("ref", 2), ("will", 2)])
        self.assertEqual([e["stat"] for e in oe.item_effects(record("SAVE.ALL"), "g")],
                         ["fort", "ref", "will"])
        self.assertEqual(oe.item_effects(record("COMBAT.TOHIT", 3), "g")[0],
                         dict(op="mod", stat="accuracy", value=3, until="encounter",
                              group="g.accuracy", bonus="resist"))
        self.assertEqual(oe.item_effects(record("STAT.STR"), "g")[0],
                         dict(op="mod", stat="str", value=2, until="encounter", group="g.str",
                              bonus="resist"))
        cases = {
            "STAT.LUCK": "ability score modifier",
            "SKILL.Perform (Sing)": "unknown skill Perform (Sing)",
            "SKILL.TYPE=Knowledge": "skill group by PCGen type",
            "COMBAT.INITIATIVE": "initiative modifier",
            "MOVEADD.Fly": "speed modifier",
            "COMBAT.TOHIT.Melee": "attack modifier limited to melee or ranged",
        }
        self.assertEqual([(e["stat"], e["value"]) for e in oe.item_effects(record("SKILL.Move Silently"), "g")],
                         [("skill.move_silently", 2)])
        for target, tag in cases.items():
            with self.assertRaises(oe.Unsupported) as ctx:
                oe.item_effects(record(target), "g")
            self.assertEqual(ctx.exception.tag, tag, target)
        with self.assertRaises(oe.Unsupported) as ctx:
            oe.item_effects(record("COMBAT.AC", condition="vs. ranged"), "g")
        self.assertEqual(ctx.exception.tag, "conditional modifier")
        with self.assertRaises(oe.Unsupported) as ctx:
            oe.item_effects({"damage": "1d8", "summary": "+2 longsword"}, "g")
        self.assertIn("summary prose", ctx.exception.tag)

    def test_item_family_rows_take_a_bonus(self):
        rule, receipt = oe.compile_item("Protection", bonus=3, book="Dungeon Master's Guide v3.5")
        self.assertEqual(rule["time"], "initial")
        self.assertEqual([(e["stat"], e["value"]) for e in rule["effects"]], [("ac", 3)])
        self.assertTrue(receipt["source"].startswith("vendor/tricalc-35/data/books/dmg/"))
        with self.assertRaises(ValueError):
            oe.compile_item("Protection", book="Dungeon Master's Guide v3.5")
        rule, receipt = oe.compile_item("Cloak of Resistance", bonus=4)
        self.assertEqual({e["value"] for e in rule["effects"]}, {4})
        self.assertIn("D35E", receipt["via"])

    def test_damage_reduction_keeps_its_bypass_as_a_label(self):
        # DR.<bypass>: a dr modifier (abilities DR_MOD); the bypass is not read.
        rule, _ = oe.compile_item("Shirt of the Moon", book="Magic Item Compendium")
        self.assertEqual(rule["effects"], [dict(op="mod", stat="dr", value=3, until="encounter",
                                                group="oe.shirt of the moon.dr",
                                                dr_bypass="silver")])
        # Armor with DR is still refused for its max Dex and check penalty.
        self.assertIn("armor item", oe.item_result("Magic Item Compendium",
                                                    "Exoskeleton Armor")["tag"])

    def test_rows_bind_only_to_their_own_book(self):
        # Blade of Deception exists in tricalc only under Complete Adventurer,
        # so the Arms and Equipment Guide row does not take it.
        self.assertEqual(oe.item_result("Arms and Equipment Guide", "Blade of Deception")["status"],
                         "unsupported")

    def test_partial_items_are_refused(self):
        # Records whose structured modifiers are only part of the item: a
        # specific weapon's enhancement is not emitted, a curse switches on in
        # play, and a record whose summary states an AC bonus its effects omit.
        cases = [
            ("Dungeon Master's Guide v3.5", "Luck Blade", "specific weapon"),
            ("Epic Level Handbook", "Quarterstaff of alacrity", "specific weapon"),
            ("Arms and Equipment Guide", "Sword of the Diplomat", "specific weapon"),
            ("Magic Item Compendium", "Runestaff Of Power", "specific weapon"),
            ("Dungeon Master's Guide v3.5", "Bracers of Defenselessness", "conditional modifier"),
            ("Magic Item Compendium", "Parrying", "omit the AC bonus"),
        ]
        for book, name, tag in cases:
            result = oe.item_result(book, name)
            self.assertEqual(result["status"], "unsupported", name)
            self.assertIn(tag, result["tag"], name)
        # A typed armor bonus on a non-armor item is an AC modifier.
        rule, _ = oe.compile_item("Vest Of The Archmagi", book="Magic Item Compendium")
        self.assertEqual(sorted((e["stat"], e["value"]) for e in rule["effects"]),
                         [("ac", 8), ("fort", 5), ("ref", 5), ("will", 5)])

    def test_plug_in_contract(self):
        self.assertIn(oe, importers.converters())
        self.assertTrue(oe.codex_converted("35", "magic_item", "Dungeon Master's Guide v3.5",
                                           "Cloak of Resistance"))
        # Families outside this converter get neither a status nor a gap.
        self.assertFalse(oe.codex_converted("35", "spell", "SRD 3.5", "Fireball"))
        self.assertIsNone(oe.codex_gap("35", "spell", "SRD 3.5", "Fireball"))
        self.assertIsNone(oe.codex_gap("gurps4", "gurps_trait", "Basic Set", "Combat Reflexes"))

    def test_gaps_are_named(self):
        cases = [
            (("wh40k roleplay", "wh40krp_weapon", None, "Lasgun"), "d100 WS/BS test"),
            (("wh40k roleplay", "wh40krp_psychic", None, "Precognition"), "Focus Power"),
            (("wfrp", "wfrp_gear", None, "Dagger"), "Strength Bonus damage"),
            (("wfrp", "wfrp_mutation", None, "Beaked"), "no structured public record"),
            (("wh40k", "wh40k_wargame", None, "Lord Dante"), "BSData"),
            (("gurps 3e", "gurps3e_creature", None, "Alligator"), "no structured public record"),
            (("35", "creature", "MM3", "Ambush Drake"), "natural attacks only in summary prose"),
            (("35", "magic_item", "Magic Item Compendium", "Anstruth Harp"),
             "unknown skill Perform (String Instruments)"),
            # The orc-only Bluff and Intimidate bonus is an entry-level condition.
            (("35", "magic_item", "Magic Item Compendium", "Amulet Of Wordtwisting"), "conditional modifier"),
        ]
        # Skill modifiers convert (skill.<name>, D35E's skill labels).
        self.assertTrue(oe.codex_converted("35", "magic_item", "Magic Item Compendium", "Acrobat Boots"))
        for args, text in cases:
            self.assertFalse(oe.codex_converted(*args))
            self.assertIn(text, oe.codex_gap(*args), args)

    def test_converted_rows_compile_and_validate(self):
        rows = converted_rows()
        self.assertGreaterEqual(len({(b, n) for b, n, _ in rows}), 13)
        for book, name, bonus in rows:
            rule, receipt = oe.compile_item(name, bonus=bonus, book=book)
            oe._validate(rule)
            self.assertTrue(receipt["sha256"])


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted row, every +N variant, held by both the evoker and the
    hobgoblin: its modifiers bear on the hobgoblin's attack and the evoker's
    defense. The opening turn is identical on the Python reference and the
    kernel for three seeds."""

    def test_converted_items_match_on_the_kernel(self):
        exe = kernel()
        sheets = [json.loads((CONTROLS / n).read_text(encoding="utf8"))
                  for n in ("evoker.json", "hobgoblin-warrior.json")]
        tmp = [ROOT / "tests" / f"_oe_unit{k}.json" for k in range(2)]
        kinds = set()
        count = 0
        try:
            for book, name, bonus in converted_rows():
                rule, _ = oe.compile_item(name, bonus=bonus, book=book)
                kinds.update(e["stat"] for e in rule["effects"])
                label = f"OE {name}" + (f" +{bonus}" if bonus else "")
                for sheet, path in zip(sheets, tmp):
                    sheet = copy.deepcopy(sheet)
                    sheet["abilities"][label] = copy.deepcopy(rule)
                    path.write_text(json.dumps(sheet), encoding="utf8")
                reports = [characters.compile_files([p]) for p in tmp]
                for report in reports:
                    self.assertTrue(report["ready"], (name, report["errors"]))
                if any(e["stat"].removesuffix("_set") in a_.ABILITIES for e in rule["effects"]):
                    # The control sheets carry no base scores: refused, never defaulted
                    # (tests/test_ability_scores.py plays scores on bestiary cards).
                    with self.subTest(item=label), self.assertRaisesRegex(ValueError, "missing base score"):
                        r.start(copy.deepcopy(reports), [dict(id="Evoker", team="a", position=[0, 0, 0]),
                                                         dict(id="Hob", team="b", position=[5, 0, 0])], 0)
                    count += 1
                    continue
                for seed in range(3):
                    with self.subTest(item=label, seed=seed):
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
                            self.assertTrue(u["mods"], label)
                        plan = {}
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        with bridge.native(exe, "replay"):
                            b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                count += 1
        finally:
            for p in tmp:
                p.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 30)
        self.assertTrue({"ac", "fort", "ref", "will"} <= kinds)


if __name__ == "__main__":
    unittest.main()
