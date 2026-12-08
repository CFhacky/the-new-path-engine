"""The vendored OpenTemple spell code and its deterministic conversion to
engine rules."""

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities as a_  # noqa: E402
import characters  # noqa: E402
import combat_spells  # noqa: E402
import d35e_import  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import opentemple_import as ot  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from test_native_turn import refusal  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Vendor(unittest.TestCase):
    def test_every_file_matches_the_pinned_upstream(self):
        meta = ot.upstream()
        self.assertEqual(meta["url"], "https://github.com/GrognardsFromHell/OpenTemple")
        self.assertEqual(meta["commit"], "07632977120a3c35dae0c3f8e755935112dc3eb8")
        on_disk = {p.relative_to(ot.VENDOR).as_posix() for p in ot.VENDOR.rglob("*")
                   if p.is_file() and p.name != "UPSTREAM.json"}
        self.assertEqual(on_disk, set(meta["files"]))
        for rel, digest in meta["files"].items():
            self.assertEqual(hashlib.sha256((ot.VENDOR / rel).read_bytes()).hexdigest(), digest,
                             rel)
        spells = [rel for rel in meta["files"] if rel.startswith("Scripts/Spells/")]
        self.assertEqual(len(spells), 399)
        self.assertEqual(len(ot.scripts()), 397)
        self.assertEqual(len(ot.specs()), 261)

    def test_reader_refuses_a_changed_file(self):
        rel = "Scripts/Spells/Fireball.cs"
        ot.read.cache_clear()
        original = ot.upstream()["files"][rel]
        try:
            ot.upstream()["files"][rel] = "0" * 64
            with self.assertRaises(ValueError):
                ot.read(rel)
        finally:
            ot.upstream()["files"][rel] = original
            ot.read.cache_clear()


class Parsing(unittest.TestCase):
    def test_dice_traced_through_locals_and_caster_level(self):
        w = ot.Walk()
        for line in ("var dam = Dice.D6;", "dam = dam.WithCount(Math.Min(10, spell.casterLevel));",
                     "var d2 = Dice.Parse(\"2d6\").WithModifier(spell.casterLevel / 2);",
                     "var d3 = Dice.D8; d3 = d3.WithCount(Math.Min(1 * (spell.casterLevel / 2), 20));"):
            tokens = ot.lex(line)
            j = 0
            while j < len(tokens):
                node, j = ot.parse_stmt(tokens, j)
                w.node(node, ())
        self.assertEqual(ot.dice_text(w.env["dam"], 7), "7d6")
        self.assertEqual(ot.dice_text(w.env["dam"], 14), "10d6")
        self.assertEqual(ot.dice_text(w.env["d2"], 9), "2d6+4")
        self.assertEqual(ot.dice_text(w.env["d3"], 9), "4d8")

    def test_script_side_rolls_are_refused(self):
        value = ot.Expr(ot.lex("Dice.Constant(0).WithModifier(dam.Roll() / 2)"),
                        {"dam": ("dice", ot.k(1), ot.k(6), ot.k(0))}).parse()
        self.assertEqual(value[0], "gap")
        self.assertEqual(value[1], "script-side roll")

    def test_co8_hacks_take_the_default_arm(self):
        """Fireball's elemental-node doubling and the Water Temple fizzle are
        module hacks: the default arm deals 10d6 Reflex half."""
        p = ot.analyse("fireball")
        self.assertEqual((p["kind"], p["save"], p["half"]), ("energy", "ref", True))
        self.assertEqual(ot.dice_text(p["dice"], 20), "10d6")
        self.assertEqual(p["damage_type"], ("sym", "DamageType.Fire"))

    def test_caster_level_ladders_scale(self):
        """Barkskin and Divine Favor set their bonus in an if/else-if ladder on
        the caster level; every rung is kept, not the last arm."""
        c = dict(spell_level=2, concentration=5, cost={"slot1": 1})
        for level, ac in ((3, 2), (6, 3), (9, 4), (12, 5), (20, 5)):
            rule, _ = ot.compile_spell("Barkskin", level, **c)
            self.assertEqual(rule["effects"][0]["value"], ac, level)
            rule, _ = ot.compile_condition("sp-Barkskin", level=level)
            self.assertEqual(rule["effects"][0]["value"], ac, level)
        for level, luck in ((1, 1), (6, 2), (9, 3), (12, 3)):
            rule, _ = ot.compile_spell("Divine Favor", level, **c)
            self.assertEqual([e["value"] for e in rule["effects"]], [luck, luck], level)
            rule, _ = ot.compile_condition("sp-Divine Favor", level=level)
            self.assertEqual([e["value"] for e in rule["effects"]], [luck, luck], level)

    def test_undecided_branch_values_are_never_picked_by_source_order(self):
        w = ot.Walk()
        w.run(ot.parse_block(ot.lex(
            "{ var x = 1; if (target.IsMonsterSubtype(MonsterSubtype.orc)) x = 2; else x = 3;"
            " var y = 1; if (spell.casterLevel >= 3 && spell.casterLevel <= 4) y = 2; }"), 0)[0])
        self.assertEqual(w.env["x"][:2], ("gap", "branch-dependent value"))
        self.assertEqual([ot.ival(w.env["y"], cl) for cl in (2, 3, 4, 5)], [1, 2, 2, 1])

    def test_decided_conjunct_short_circuits(self):
        """Greater Heroism's NPC potion fallback is false for a party caster
        even though ``spell.duration <= 0`` is unknown."""
        self.assertIs(ot.caster_truth(ot.lex(
            "npc.type != ObjectType.pc && npc.GetLeader() == null && spell.duration <= 0")), False)
        c = dict(spell_level=6, concentration=5, cost={"slot1": 1})
        for level in (11, 20):
            self.assertEqual(ot.compile_spell("Greater Heroism", level, **c)[1]["rounds"],
                             10 * level)

    def test_outdoor_arm_is_reported(self):
        for name, dice in (("Call Lightning", "3d6"), ("Call Lightning Storm", "5d6")):
            rule, receipt = ot.compile_spell(name, 15, spell_level=3, concentration=5,
                                             cost={"slot1": 1}, dc=15)
            self.assertEqual(rule["effects"][0]["value"], dice)
            self.assertTrue(any(o.startswith("outdoor arm") for o in receipt["omitted"]))

    def test_touch_gated_reflex_damage_is_refused(self):
        """Sunbeam's 4d6 Reflex half lands only on a touch hit."""
        with self.assertRaises(ot.Unsupported) as cm:
            ot.compile_spell("Sunbeam", 15, spell_level=7, concentration=5,
                             cost={"slot1": 1}, dc=20)
        self.assertEqual(cm.exception.tag, "touch attack with a saving throw")
        # Each creature-type arm (undead, plant, ooze, other) hits the same gap.
        plans = ot.analyse(ot.rule_key("Sunbeam"))["plans"]
        self.assertTrue(all(isinstance(plan, ot.Unsupported) for _, plan in plans))

    def test_cosmetic_handlers_are_not_gaps(self):
        """sp-Shield's TakingDamage callback only spawns a particle effect."""
        self.assertTrue(ot.cosmetic_callback("sub_100CA4A0"))
        self.assertEqual(ot.spec_analysis("sp-Shield")["gaps"], [])
        _, receipt = ot.compile_spell("Shield", 3, spell_level=1, concentration=5,
                                      cost={"slot1": 1})
        self.assertNotIn("omitted", receipt)

    def test_magic_missile_count_decodes_the_rules_override(self):
        self.assertEqual(ot.rules_override(288)["max_Target"], "-511")
        self.assertEqual([ot.max_targets(-511, cl) for cl in (1, 2, 3, 9, 20)], [1, 1, 2, 5, 5])

    def test_bonus_callback_table_matches_the_callback_bodies(self):
        """Each tabled callback's fixed bonus type appears in its AddBonus or
        AddDamageBonus call in the vendored source."""
        for name, row in ot.BONUS_CALLBACKS.items():
            body = ot.callback(name)
            self.assertIsNotNone(body, name)
            if row["type"] is not None:
                self.assertRegex(body["text"], rf"Add(?:Damage)?Bonus \( [^;]*, {row['type']} ,",
                                 name)


class Conversion(unittest.TestCase):
    def test_fireball_is_a_burst_at_range(self):
        rule, receipt = ot.compile_spell("Fireball", 12, spell_level=3, concentration=15,
                                         cost={"slot1": 1}, dc=16)
        self.assertEqual(
            rule["effects"],
            [dict(op="energy", value="10d6", kind="fire", target="other", sr=True, cl=12,
                  save="ref", dc=16, half=True, radius=20, center="other", max_range=880)],
        )
        self.assertEqual(receipt["source"],
                         "vendor/opentemple/Scripts/Spells/Fireball.cs@07632977120a")
        self.assertEqual(receipt["spell_id"], 171)
        self.assertEqual(receipt["rules"]["name"], "Fireball")

    def test_cast_contract(self):
        ok = dict(spell_level=3, concentration=8, cost={"slot1": 1}, dc=16)
        for bad in (dict(ok, cost={}), dict(ok, concentration=None), dict(ok, spell_level=10)):
            with self.assertRaises(ValueError):
                ot.compile_spell("Fireball", 5, **bad)
        with self.assertRaises(ValueError):
            ot.compile_spell("Fireball", 5, **dict(ok, dc=None))
        with self.assertRaises(ValueError):
            ot.compile_spell("Fireball", 5, **ok, attack=3)
        with self.assertRaises(ValueError):
            ot.compile_spell("Ray of Frost", 5, spell_level=0, concentration=8,
                             cost={"slot1": 1})

    def test_buff_takes_its_value_from_the_script_and_its_bonus_from_the_spec(self):
        rule, receipt = ot.compile_spell("Mage Armor", 3, spell_level=1, concentration=6,
                                         cost={"slot1": 1})
        self.assertEqual(rule["effects"], [dict(op="mod", stat="ac", value=4,
                                                group="opentemple.mage armor.ac", until="end",
                                                turns=1800)])
        self.assertIn("sp-Mage Armor", receipt["conditions"][0])

    def test_condition_modifier(self):
        rule, receipt = ot.compile_condition("sp-Shield of Faith", level=6)
        self.assertEqual(rule, dict(time="initial", effects=[
            dict(op="mod", stat="ac", value=3, group="opentemple.shield of faith.ac",
                 until="encounter")]))
        self.assertEqual(receipt["bonus_types"], {"ac": ["deflection"]})

    def test_every_entry_converts_or_names_its_gap(self):
        spells = ot.convert_spells()
        self.assertEqual(len(spells), 397)
        conditions = ot.convert_conditions()
        self.assertEqual(len(conditions), 261)
        for results, floor in ((spells, 25), (conditions, 25)):
            runnable = [x for x in results if x["status"] != "unsupported"]
            self.assertGreaterEqual(len(runnable), floor)
            for x in results:
                if x["status"] == "unsupported":
                    self.assertTrue(x["tag"], x["name"])
                elif x["status"] == "partial":
                    self.assertTrue(x["receipt"]["omitted"], x["name"])

    def test_cross_check_findings(self):
        """Fields OpenTemple's scripts decide, compared with the D35E
        conversion and scripts/combat_spells at caster levels 3, 9 and 17.
        These are findings, pinned so a change is noticed, not a ruling on
        which source is right."""
        self.assertEqual(ot.cross_check(), [
            "Burning Hands: OpenTemple's NPC branch sweeps a 150 degree arc, wider than a "
            "90 degree cone",
            "Magic Missile CL3: D35E refuses (source: delivery only in description); "
            "OpenTemple converts",
            "Magic Missile CL9: D35E refuses (source: delivery only in description); "
            "OpenTemple converts",
            "Magic Missile CL17: D35E refuses (source: delivery only in description); "
            "OpenTemple converts",
        ])

    def test_agrees_with_the_existing_adapters_on_shared_fields(self):
        for name in ("Burning Hands", "Cone of Cold", "Ray of Frost", "Cure Light Wounds",
                     "Magic Missile"):
            for level in (3, 9, 17):
                params = dict(level=level, spell_level=1, concentration=4, cost={"slot1": 1})
                if name in combat_spells.CONES:
                    params["dc"] = 15
                if name in combat_spells.RAYS:
                    params["attack"] = 5
                ours = ot.compile_spell(name, **params)[0]["effects"][0]
                theirs = combat_spells.compile_spell(name, **params)[0]["effects"][0]
                for key in ("op", "value", "kind", "cone", "save", "dc", "half", "sr", "cl",
                            "dice", "damage_kind", "max_range", "ray_cl", "touch", "ranged",
                            "packets", "condition"):
                    self.assertEqual(ours.get(key), theirs.get(key), (name, level, key))
        ours = ot.compile_spell("Fireball", 9, spell_level=3, concentration=12,
                                cost={"slot1": 1}, dc=16)[0]
        theirs = d35e_import.compile_spell("Fireball", 9, spell_level=3, concentration=12,
                                           cost={"slot1": 1}, dc=16)[0]
        self.assertEqual(ours["effects"], theirs["effects"])


# Creature types for the type-filtered spells (migration/CREATURE_TYPES.md).
# The hobgoblin is "Medium Humanoid (Goblinoid)" (MM1 p.154, the control
# sheet's source); the evoker is a constructed human. On odd seeds the target
# is an undead fixture so the undead-only and by_type branches run too.
EVOKER_TYPE = {"type": "humanoid", "subtypes": ["human"]}
HOB_TYPE = {"type": "humanoid", "subtypes": ["goblinoid"]}
UNDEAD_FIXTURE = {"type": "undead", "subtypes": []}


def set_types(state, seed):
    state["sheets"][0]["card"]["type"] = dict(EVOKER_TYPE)
    state["sheets"][1]["card"]["type"] = dict(UNDEAD_FIXTURE if seed % 2 else HOB_TYPE)


def duel(sheet, seed):
    report = characters.compile_files([sheet])
    assert report["ready"], report["errors"]
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    state = r.start(
        [report, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[10, 0, 0], speed=30, standard=["Longsword"],
              flat_footed=True,
              dodge_override=dict(value=0, label="spell fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    state["units"][0]["native"]["hp"] = 6
    set_types(state, seed)
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted spell compiles on the evoker control sheet and its first
    turn against the control hobgoblin is the same on the Python reference and
    the kernel."""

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

    def test_converted_spells_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_ot_sheet.json"
        count = 0
        try:
            for item in ot.convert_spells():
                if item["status"] == "unsupported":
                    continue
                label = "OT " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = {"opentemple": item["name"], "params": item["params"]}
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                if any(e.get("op") == "mod" and e["stat"].removesuffix("_set") in a_.ABILITIES
                       for e in item["rule"]["effects"]):
                    # The control sheets carry no base scores: both engines refuse,
                    # never default (tests/test_ability_scores.py plays scores on
                    # bestiary cards).
                    with self.subTest(spell=item["name"]):
                        state = duel(tmp, 0)
                        state["tape"], state["cursor"] = [], 0
                        ref = refusal(r.step, copy.deepcopy(state), {"main": label})
                        with bridge.native(self.exe, "replay"):
                            kern = refusal(bridge.turn, copy.deepcopy(state), {"main": label})
                        self.assertEqual(ref, ("missing base score", True))
                        self.assertEqual(kern, ref)
                    count += 1
                    continue
                if any(e["op"] == "summon" for e in item["rule"]["effects"]):
                    # The duel declares no creature: both engines refuse the
                    # casting (tests/test_summon_converters.py fights them).
                    with self.subTest(spell=item["name"]):
                        state = duel(tmp, 0)
                        state["tape"], state["cursor"] = [], 0
                        ref = refusal(r.step, copy.deepcopy(state), {"main": label})
                        with bridge.native(self.exe, "replay"):
                            kern = refusal(bridge.turn, copy.deepcopy(state), {"main": label})
                        self.assertEqual(ref, ("no declared creature to summon", True))
                        self.assertEqual(kern, ref)
                    continue
                for seed in range(3):
                    with self.subTest(spell=item["name"], seed=seed):
                        log = self.same_turn(duel(tmp, seed), {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 25)

    def test_condition_modifiers_match_on_the_kernel(self):
        """Each converted condition is held by both units: its modifiers bear
        on the hobgoblin's attack and the evoker's defense."""
        sheets = [json.loads((CONTROLS / n).read_text(encoding="utf8"))
                  for n in ("evoker.json", "hobgoblin-warrior.json")]
        tmp = [ROOT / "tests" / f"_ot_unit{k}.json" for k in range(2)]
        count = 0
        try:
            for item in ot.convert_conditions():
                if item["status"] == "unsupported":
                    continue
                for sheet, path in zip(sheets, tmp):
                    sheet = copy.deepcopy(sheet)
                    sheet["abilities"]["OT " + item["name"]] = {
                        "opentemple": item["name"], "params": item["params"]}
                    path.write_text(json.dumps(sheet), encoding="utf8")
                reports = [characters.compile_files([p]) for p in tmp]
                for report in reports:
                    self.assertTrue(report["ready"], report["errors"])
                if any(e.get("op") == "mod" and e["stat"].removesuffix("_set") in a_.ABILITIES
                       for e in item["rule"]["effects"]):
                    # No base scores on the control sheets: refused, never defaulted.
                    with self.subTest(condition=item["name"]),                             self.assertRaisesRegex(ValueError, "missing base score"):
                        r.start(copy.deepcopy(reports),
                                [dict(id="Evoker", team="a", position=[0, 0, 0]),
                                 dict(id="Hob", team="b", position=[5, 0, 0])], 0, scoped=True)
                    count += 1
                    continue
                for seed in range(3):
                    with self.subTest(condition=item["name"], seed=seed):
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
                            groups = {m["group"] for m in u["mods"]}
                            self.assertTrue(any(g.startswith("opentemple.") for g in groups))
                        self.same_turn(state, {})
                count += 1
        finally:
            for p in tmp:
                p.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 25)


class Report(unittest.TestCase):
    def test_import_report_matches_the_converter(self):
        text = (ROOT / "migration" / "OPENTEMPLE_IMPORT.md").read_text(encoding="utf8")
        start = text.index("<!-- generated: python scripts/opentemple_import.py --markdown -->")
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        expected = ot.markdown({name: f() for name, f in sorted(ot.CONVERTERS.items())})
        self.assertEqual(body.rstrip("\n"), expected)


if __name__ == "__main__":
    unittest.main()
