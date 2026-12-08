"""The vendored ToEE / TemplePlus spell code and its deterministic conversion
to engine rules (scripts/importers/templeplus.py)."""

import copy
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
from scripts.importers import templeplus as tp  # noqa: E402
from scripts.importers.templeplus_lib import conditions, interp, sources  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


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


class Vendor(unittest.TestCase):
    def test_sources_are_pinned(self):
        self.assertEqual(sources.commit(sources.TEMPLEPLUS), "d3edcf22dffac09f1b67bfc3cecf4d3a911872fd")
        self.assertEqual(sources.commit(sources.SAGENLICHT), "77a0deb081dd41b97754465addb2006e3e8997e6")
        spells = sources.spells()
        self.assertEqual(len(spells), 316)
        for spell in spells.values():
            sources.script_text(spell)  # raises when a byte differs from the pin
        with self.assertRaises(sources.SourceChanged):
            sources.read_pinned(sources.TEMPLEPLUS, "tpdatasrc/not-vendored.py")

    def test_names_come_from_the_spell_enum(self):
        self.assertEqual(sources.spells()[794]["name"], "Vigor, Lesser")
        self.assertEqual(tp.key("Orb Of Acid, Lesser"), tp.key("Lesser Orb of Acid"))
        self.assertEqual(tp.key("Herald�S Call"), tp.key("Heralds Call"))


class Tracer(unittest.TestCase):
    SCRIPT = (
        "from toee import *\n"
        "def OnSpellEffect(spell):\n"
        "    print \"py2 print\"\n"
        "    dice = dice_new('1d6')\n"
        "    dice.number = min(spell.caster_level / 2, 5)\n"
        "    for t in spell.target_list:\n"
        "        if t.obj.saving_throw_spell(spell.dc, D20_Save_Reflex, D20STD_F_NONE, spell.caster, spell.id):\n"
        "            t.obj.spell_damage_with_reduction(spell.caster, D20DT_FIRE, dice, D20DAP_UNSPECIFIED, DAMAGE_REDUCTION_HALF, D20A_CAST_SPELL, spell.id)\n"
        "        else:\n"
        "            t.obj.spell_damage(spell.caster, D20DT_FIRE, dice, D20DAP_UNSPECIFIED, D20A_CAST_SPELL, spell.id)\n"
        "    spell.spell_end(spell.id)\n"
    )

    def test_python2_script_traces_to_a_save_fork(self):
        out = interp.trace(self.SCRIPT, caster_level=9, dc=15, spell_level=3, projectile=False)
        fork = out["cast"][0]
        self.assertEqual(fork["kind"], "save")
        self.assertEqual(fork["no"][0]["dice"], "4d6")  # Python 2 integer division
        atoms = tp.atoms(out["cast"])
        self.assertEqual(len(atoms), 1)
        self.assertEqual((atoms[0].dice, atoms[0].save), ("4d6", ("ref", True)))

    def test_unknown_calls_and_branches_are_refused(self):
        for body, tag in (
            ("    spell.caster.teleport_somewhere()\n", "idiom: spell.caster.teleport_somewhere"),
            ("    while True:\n        pass\n", "idiom: while loop"),
        ):
            with self.assertRaises(interp.Unsupported) as ctx:
                interp.trace("def OnSpellEffect(spell):\n" + body, caster_level=5, dc=12,
                             spell_level=1, projectile=False)
            self.assertEqual(ctx.exception.tag, tag)

    def test_creature_type_test_forks_the_trace(self):
        out = interp.trace("def OnSpellEffect(spell):\n"
                           "    if spell.target_list[0].obj.is_category_type(mc_type_undead):\n"
                           "        pass\n", caster_level=5, dc=12, spell_level=1, projectile=False)
        self.assertEqual(out["cast"], [dict(event="fork", kind="type", who=0,
                                            match={"types": ["undead"]}, yes=[], no=[])])
        with self.assertRaises(interp.Unsupported) as ctx:
            tp.atoms(interp.trace("def OnSpellEffect(spell):\n"
                                  "    if spell.caster.is_category_type(mc_type_undead):\n"
                                  "        pass\n", caster_level=5, dc=12, spell_level=1,
                                  projectile=False)["cast"])
        self.assertEqual(ctx.exception.tag, "idiom: creature type test on the caster")


class Conversion(unittest.TestCase):
    def test_sound_lance_is_a_ranged_fortitude_half(self):
        rule, receipt = tp.compile_spell("Sound Lance", 12, spell_level=3, concentration=15,
                                         cost={"slot3": 1}, dc=16)
        self.assertEqual(rule["effects"], [dict(op="energy", value="10d8", kind="sonic",
                                                target="other", sr=True, cl=12, save="fort",
                                                dc=16, half=True, max_range=220)])
        self.assertTrue(receipt["source"].startswith("vendor/templeplus/tpdatasrc/tpgamefiles/scr/"))

    def test_orb_of_fire_is_a_ranged_touch_with_a_daze_rider(self):
        rule, _ = tp.compile_spell("Orb of Fire", 20, spell_level=4, concentration=23,
                                   cost={"slot4": 1}, attack=12, dc=18)
        profile = rule["effects"][0]
        self.assertEqual((profile["dice"], profile["damage_kind"], profile["ranged"]),
                         ("15d6", "fire", True))
        self.assertEqual(profile["on_hit"], [dict(op="mod", stat="dazed", value=1, until="end",
                                                  turns=1, group="templeplus.orb of fire.dazed",
                                                  target="other", save="fort", dc=18)])

    def test_cast_contract_is_enforced(self):
        with self.assertRaises(ValueError):
            tp.compile_spell("Sound Lance", 5, spell_level=3, concentration=8, cost={"slot3": 1})
        with self.assertRaises(ValueError):
            tp.compile_spell("Fireburst", 5, spell_level=2, concentration=8, cost={"slot2": 1},
                             dc=14, attack=3)

    def test_every_spell_converts_or_names_its_gap(self):
        results = tp.convert_spells()
        self.assertEqual(len(results), 316)
        converted = [x for x in results if x["status"] == "converted"]
        self.assertGreaterEqual(len(converted), 20)
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_conditions_convert_or_name_their_gap(self):
        results = conditions.convert_all()
        ok = {x["name"]: x["mods"] for x in results if x["status"] == "converted"}
        self.assertEqual(ok["sp-Daze"], (("dazed", 1),))
        self.assertEqual(ok["sp-Divine Protection"],
                         (("ac", 1), ("fort", 1), ("ref", 1), ("will", 1)))
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_codex_rows(self):
        self.assertTrue(tp.codex_converted("35", "spell", "Spell Compendium", "Orb Of Fire, Lesser"))
        self.assertFalse(tp.codex_converted("35", "spell", "SRD 3.5", "Orb Of Fire, Lesser"))
        self.assertFalse(tp.codex_converted("35", "feat", "Spell Compendium", "Orb Of Fire, Lesser"))
        # Existing adapters and D35E keep priority.
        self.assertFalse(tp.codex_converted("35", "spell", "SRD 3.5", "Ray of Frost"))
        self.assertEqual(tp.codex_gap("35", "spell", "Spell Compendium", "Vigor, Lesser"),
                         "idiom: hook statement Assign")

    def test_report_matches_the_converter(self):
        text = (ROOT / "migration" / "IMPORT_templeplus.md").read_text(encoding="utf8")
        start = text.index("<!-- generated: python scripts/importers/templeplus.py --markdown -->")
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        self.assertEqual(body.rstrip("\n"), tp.markdown())


def levels(item):
    """The sample cast and two higher caster levels, to cross caps."""
    base = item["params"]["level"]
    return sorted({base, min(20, base + 4), 20})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted spell, cast by the evoker at the hobgoblin at three
    caster levels and three seeds, and every converted condition held by the
    hobgoblin: identical logs and states on the Python reference and the
    kernel."""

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
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        tmp = ROOT / "tests" / "_templeplus_sheet.json"
        kinds, count = set(), 0
        try:
            for item in tp.convert_spells():
                if item["status"] != "converted":
                    continue
                for level in levels(item):
                    params = dict(item["params"], level=level, concentration=level + 3)
                    if "attack" in params:
                        params["attack"] = level // 2 + 2
                    rule, receipt = tp.compile_spell(item["name"], **params)
                    label = "TemplePlus " + item["name"]
                    sheet = copy.deepcopy(base)
                    sheet["abilities"][label] = rule
                    tmp.write_text(json.dumps(sheet), encoding="utf8")
                    report = characters.compile_files([tmp])
                    self.assertTrue(report["ready"], report["errors"])
                    report.setdefault("castings", {})[label] = tp.casting(receipt)
                    evoker = dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True)
                    if "ranges" in receipt:
                        evoker["ranges"] = {label: receipt["ranges"]}
                    for seed in range(3):
                        with self.subTest(spell=item["name"], level=level, seed=seed):
                            state = r.start(
                                [copy.deepcopy(report), copy.deepcopy(hob)],
                                [dict(evoker),
                                 dict(id="Hob", team="b", position=[10, 0, 0], speed=30,
                                      standard=["Longsword"], flat_footed=True,
                                      dodge_override=dict(value=0, label="spell fixture: no Dodge"))],
                                seed, scoped=True,
                            )
                            state["order"] = [0, 1]
                            for u in state["units"]:
                                u["native"]["hp"] = 60
                            set_types(state, seed)
                            plan = {"swift" if rule["time"] == "swift" else "main": label}
                            log = self.same_turn(state, plan)
                            self.assertTrue(any(e.get("ability") == label for e in log["events"]),
                                            log["events"][:3])
                    kinds |= {e["op"] for e in rule["effects"]}
                    count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 30)
        self.assertLessEqual({"energy", "profile", "mod"}, kinds)

    def test_converted_conditions_match_on_the_kernel(self):
        """The hobgoblin starts under each converted condition (value
        argument 2, ten rounds) and attacks the evoker."""
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_templeplus_condition.json"
        count = 0
        try:
            for item in conditions.convert_all():
                if item["status"] != "converted":
                    continue
                rule, _ = tp.compile_condition(item["name"], args=(0, 10, 2, 0), rounds=10)
                sheet = copy.deepcopy(base)
                sheet["abilities"]["TemplePlus " + item["name"]] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], report["errors"])
                for seed in range(3):
                    with self.subTest(condition=item["name"], seed=seed):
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
                        groups = {m["group"] for m in state["units"][1]["mods"]}
                        self.assertTrue(any(g.startswith("templeplus.") for g in groups))
                        self.same_turn(state, {})
                count += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 5)


if __name__ == "__main__":
    unittest.main()
