"""Converter sweep onto the engine primitives already on main.

After the skill, ability-score, persistent-area, damage-over-time, summon,
recharge and DR-modifier primitives landed, the later converters still tagged
some rows with those primitives as missing. This sweep converts the rows the
primitives cover and gives the others the reason they actually stay gaps:

* DMG armour Shadow, Silent Moves and Slick (codex_recovered_other): a +5
  competence bonus on Hide, Move Silently or Escape Artist, an initial
  ``skill.<name>`` modifier for the encounter.
* WFRP Spit Acid (codex_recovered_warhammer): a natural ranged attack taking
  a full action, locked for a rolled number of rounds after each use (the
  engine's recharge ``{"rounds": dice}``).
* AD&D 2e Biofeedback (codex_other_editions): a ``dr`` modifier of 2 and AC 1
  better for the round and the next.
* GURPS rows (codex_gurps3e, recovered_gurps, gcs_gurps): attribute and skill
  modifiers stay gaps, because the d20 ability-score and skill modifiers have
  no approved GURPS conversion; Area-class spells stay gaps for want of a
  GURPS second to engine turn mapping, not for want of persistent areas.

Every string below is invented for the parsers; no book text is here. The
kernel tests replay each turn on the Python reference and the Rust kernel
from the same dice and require identical logs and states.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import abilities  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import codex_gurps3e  # noqa: E402
from importers import codex_other_editions as oe  # noqa: E402
from importers import codex_recovered_other as c  # noqa: E402
from importers import codex_recovered_warhammer as w  # noqa: E402
from importers import gcs_gurps  # noqa: E402
from importers.codex_gurps3e_lib import translate  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
DMG = ("terms_and_affixes", "Dungeon Masters Guide v3.5")
PSI = "Complete Psionics Handbook (2e)"
FIXTURE = dict(attack=5, strength_bonus=3)  # labelled fixture wielder: attack +5, SB 3


def dumps(x):
    return json.dumps(x, sort_keys=True)


def invented_mutation(effect):
    return dict(fam="wfrp_mutation", book="Invented", page="0", name="Test Spitter",
                f=dict(effect=effect, fear="0"), full="Description: " + effect)


SPITTER = ("A sac of bile swells under the tongue. As a full action, you may hurl a gob of it "
           "at an opponent up to 8 yards (4 squares) away. Use Ballistic Skill to resolve the "
           "attack. On a successful hit, you deal a Damage 3 hit. You must wait 1d4 rounds "
           "before you can hurl another gob.")


class SkillAffixes(unittest.TestCase):
    def test_invented_text_gives_the_base_bonus(self):
        text = ("Slick: the plates feel waxed, giving a +5 competence bonus on its wearer's "
                "Escape Artist checks. Slick, Improved: As slick, but a +10 competence bonus "
                "on Escape Artist checks.")
        patch, kind = c.dmg_affix("Slick", text)
        self.assertEqual((patch, kind), ({"skills": {"escape_artist": 5}}, "armor"))
        c.validate_patch(kind, patch)
        with self.assertRaises(c.Unsupported) as ctx:
            c.dmg_affix("Shadow", "Shadow: the armour is dark.")
        self.assertEqual(ctx.exception.tag, "source: skill bonus unreadable in the recovered text")

    def test_committed_rows_convert(self):
        for name, skill in (("Shadow", "hide"), ("Silent Moves", "move_silently"),
                            ("Slick", "escape_artist")):
            self.assertEqual(c.affix(*DMG, name), ("armor", {"skills": {skill: 5}}))
            self.assertTrue(c.codex_converted("35", *DMG, name))
            self.assertIsNone(c.codex_gap("35", *DMG, name))

    def test_patch_is_an_initial_skill_modifier(self):
        card = c.apply_armor({"resistance": {"fire": 10}}, {"skills": {"hide": 5}})
        self.assertEqual(card["resistance"], {"fire": 10})
        rule = card["abilities"]["Armor special ability (hide)"]
        self.assertEqual(rule, dict(time="initial", effects=[dict(
            op="mod", stat="skill.hide", value=5, bonus="competence", until="encounter",
            group="armor.skill.hide")]))
        for e in rule["effects"]:
            abilities.validate_effect(e, set())
        with self.assertRaises(ValueError):
            c.validate_patch("armor", {"skills": {"basket_weaving": 5}})


class SpitAttack(unittest.TestCase):
    def test_ranged_full_action_with_a_rolled_lock(self):
        row = invented_mutation(SPITTER)
        parsed = w.parse_mutation(row)
        self.assertEqual(parsed["attack"], dict(strength_bonus=False, bonus=3, per_gain=0,
                                                range_feet=24, full_round=True, recharge="1d4"))
        fragment, receipt = w.compile_row(row, **FIXTURE)
        rule = fragment["abilities"]["Test Spitter"]
        self.assertEqual(rule, dict(
            time="main", full_round=True, recharge=dict(rounds="1d4"),
            effects=[dict(op="profile", accuracy=5, dice="1d10", bonus=3, multiplier=1,
                          sb_damage=False, ranged=True, max_range=24)]))
        self.assertIn("range-band test modifiers", receipt["omitted"])

    def test_ballistic_skill_without_a_stated_range_stays_a_gap(self):
        row = invented_mutation("You may spit at foes. Use Ballistic Skill to resolve the attack. "
                                "On a successful hit, you deal a Damage 3 hit.")
        with self.assertRaises(w.Unsupported) as ctx:
            w.parse_mutation(row)
        self.assertEqual(ctx.exception.tag, "needs converter: natural ranged attack")

    def test_armour_bypass_is_named(self):
        row = invented_mutation("You may make attacks with your tail. A successful hit deals SB "
                                "Damage. Damage dealt this way bypasses armour.")
        with self.assertRaises(w.Unsupported) as ctx:
            w.parse_mutation(row)
        self.assertEqual(ctx.exception.tag, "needs primitive: damage that ignores Armour Points")


class Biofeedback(unittest.TestCase):
    def test_rule(self):
        rule, receipt = oe.compile_entry("ad2e_psionic", PSI, "Biofeedback", power_score=14)
        self.assertEqual(rule["cost"], {"psp": 9})
        check, = rule["effects"]
        self.assertEqual((check["op"], check["modifier"], check["dc"]), ("check", 14, 21))
        self.assertEqual([(e["stat"], e["value"], e["turns"]) for e in check["effects"]],
                         [("dr", 2, 2), ("ac", 1, 2)])
        self.assertNotIn("dr_bypass", check["effects"][0])
        self.assertTrue(oe.codex_converted("ad&d 2e", "ad2e_psionic", PSI, "Biofeedback"))


class GurpsGaps(unittest.TestCase):
    """GURPS rows keep precise reasons: the d20 primitives do not cover them."""

    STALE = ("needs primitive: skill modifier", "needs primitive: persistent area of effect")

    def test_attribute_and_skill_tags(self):
        self.assertIn("no approved conversion to the d20 ability-score modifier",
                      translate.attribute_gap("ST"))
        self.assertEqual(translate.ITEM_GAPS["Pugilist's Gloves"], translate.SKILL_GAP)
        with self.assertRaises(gcs_gurps.Unsupported) as ctx:
            gcs_gurps.feature_effects(
                {"features": [{"type": "attribute_bonus", "attribute": "st", "amount": 2}]},
                1, "test")
        self.assertEqual(ctx.exception.tag, translate.attribute_gap("st"))
        self.assertIn(("skill bonus", translate.SKILL_GAP), gcs_gurps.WANTS)

    def test_area_spells_name_the_turn_mapping(self):
        self.assertEqual(translate.spell_gap("Invented Area", {"spell_class": "Area"}),
                         translate.AREA_GAP)
        self.assertEqual(translate.resisted_gap("Invented Area", {
            "spell_class": "Area", "resist": "Resisted by HT"}), translate.AREA_GAP)

    def test_no_stale_tags_in_the_committed_tables(self):
        _, rules = codex_gurps3e.tables()
        self.assertTrue(rules)
        text = (ROOT / "scripts" / "importers" / "data" / "recovered_gurps.json").read_text(
            encoding="utf8") + dumps(rules)
        for stale in self.STALE:
            self.assertNotIn('"' + stale + '"', text)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.evoker_sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        cls.hob_sheet = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))

    def compile_sheet(self, sheet):
        tmp = ROOT / "tests" / "_skill_sweep_sheet.json"
        try:
            tmp.write_text(json.dumps(sheet), encoding="utf8")
            report = characters.compile_files([tmp])
        finally:
            tmp.unlink(missing_ok=True)
        self.assertTrue(report["ready"], report["errors"])
        return report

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

    def start(self, reports, gap, seed, order):
        state = r.start(
            reports,
            [dict(id="A", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="B", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"],
                  living=True, dodge_override=dict(value=0, label="fixture: no Dodge"))],
            seed, scoped=True,
        )
        state["order"] = order
        for u in state["units"]:
            u["native"]["hp"] = 80
        return state

    def test_skill_armor_in_force_from_the_start(self):
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        for name, skill in (("Shadow", "hide"), ("Silent Moves", "move_silently"),
                            ("Slick", "escape_artist")):
            _, patch = c.affix(*DMG, name)
            wearer = self.compile_sheet(c.apply_armor(self.evoker_sheet, patch))
            for seed in range(2):
                with self.subTest(affix=name, seed=seed):
                    state = self.start([wearer, copy.deepcopy(hob)], 5, seed, [1, 0])
                    after, _ = self.same_turn(state, {"main": "Longsword"})
                    # The unit's initial modifiers carry stat and value
                    # (abilities.py initial mods keep no bonus type).
                    mods = after["units"][0].get("mods", [])
                    self.assertIn(("skill." + skill, 5), [(m["stat"], m["value"]) for m in mods])

    def test_spit_attack_and_its_lock(self):
        fragment, _ = w.compile_row(invented_mutation(SPITTER), **FIXTURE)
        sheet = copy.deepcopy(self.hob_sheet)
        sheet = w.apply_fragment(sheet, fragment)
        spitter = self.compile_sheet(sheet)
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        locked = 0
        for seed in range(4):
            with self.subTest(seed=seed):
                state = self.start([evoker, spitter], 20, seed, [1, 0])
                after, log = self.same_turn(state, {"main": "Test Spitter"})
                self.assertTrue(any(e.get("ability") == "Test Spitter" for e in log["events"]))
                rolled = [e for e in log["events"] if e.get("recharge") == "Test Spitter"]
                self.assertEqual(len(rolled), 1)
                self.assertTrue(1 <= rolled[0]["rounds"] <= 4)
                locked += after["units"][1]["cool"]["Test Spitter"] > after["units"][1]["turns"]
        self.assertGreater(locked, 0)

    def test_biofeedback_raises_dr(self):
        rule, _ = oe.compile_entry("ad2e_psionic", PSI, "Biofeedback", power_score=20)
        pools = oe.pools_for("ad2e_psionic", PSI, "Biofeedback")
        sheet = copy.deepcopy(self.evoker_sheet)
        sheet["abilities"]["Biofeedback"] = rule
        sheet.setdefault("pools", {}).update(pools)
        holder = self.compile_sheet(sheet)
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        raised = 0
        for seed in range(4):
            with self.subTest(seed=seed):
                state = self.start([holder, copy.deepcopy(hob)], 5, seed, [0, 1])
                after, log = self.same_turn(state, {"main": "Biofeedback"})
                self.assertTrue(any(e.get("ability") == "Biofeedback" for e in log["events"]))
                stats = {m["stat"]: m["value"] for m in after["units"][0].get("mods", [])}
                if "dr" in stats:
                    self.assertEqual((stats["dr"], stats["ac"]), (2, 1))
                    raised += 1
                    self.same_turn(after, {"main": "Longsword"})
        self.assertGreater(raised, 0)


if __name__ == "__main__":
    unittest.main()
