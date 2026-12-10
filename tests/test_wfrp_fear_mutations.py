"""Pinned appearance records and the existing cumulative Fear rules."""

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import fight
import kernel_bridge as bridge
import noncombat
import roster
import skill_check
from importers import codex_recovered_warhammer as wfrp, translated
from native_gate import NATIVE, kernel

BOOK = "WFRP: Tome of Corruption"
PASS = {"main": "pass", "swift": "pass"}


@unittest.skipUnless(wfrp.available(), "needs the private Codex export")
class MutationReviews(unittest.TestCase):
    def test_reviewed_appearance_uses_the_existing_mutation_graft(self):
        for name, fear, field in (
            ("Crown of Flesh", 1, "10 tentacles"),
            ("Limb Transference", 1, "36-44 undefined"),
            ("Rearranged Face", 1, "7-9 middle"),
            ("Transparent Skin", 3, "skeleton and organs"),
        ):
            with self.subTest(name=name):
                key = translated.row_key("wfrp_mutation", BOOK, name)
                self.assertTrue(translated.source_matches(key))
                self.assertEqual(len(translated.table()[key][1]["sha256"]), 2)
                slug = translated.slug(name)
                self.assertNotIn("tr-" + slug, fight.addable("tr-"))
                report, _ = fight.sheet("bandit-wfrp+mutation-" + slug, {})
                record = report["card"]["noncombat"][name]
                self.assertEqual(record["fields"]["fear_points"], fear)
                self.assertIn(field, str(record))
                self.assertIn(wfrp.fear_talent(fear)[0], report["rules"])

    def test_menacing_only_modifies_its_two_skills_at_fear_one(self):
        base = "bandit-wfrp"
        single = "+mutation-crown-of-flesh"
        pair = single + "+mutation-rearranged-face"
        for addons, active in (("", False), (single, True), (pair, False)):
            with self.subTest(addons=addons):
                report, _ = fight.sheet(base + addons, {})
                card = report["card"]
                for system, moves in (("3.5e", ("Intimidate", "Torture")), ("GURPS", ("Intimidation", "Torture"))):
                    for skill in moves:
                        with skill_check.using_dice(lambda sides: 12 if sides == 20 else 4):
                            target = 15 if system == "3.5e" else 11
                            roll = noncombat.check(card, skill, target, system=system, base=2)
                        self.assertEqual(roll["modifier"], (4 if active else 2) if system == "3.5e" else int(active))
                        self.assertEqual(roll["success"], active)
                        self.assertEqual(roll["noncombat_sources"], [wfrp.MENACING] if active else [])
                self.assertEqual(noncombat.modifier(card, "Diplomacy", "3.5e"), (0, []))
                self.assertEqual(noncombat.modifier(card, "Interrogation", "GURPS"), (0, []))
                if addons == pair:
                    self.assertNotIn(wfrp.MENACING, report["rules"])
                    self.assertIn("Fear points 2: Unsettling", report["rules"])

    def test_crown_is_repeatable_and_face_is_single(self):
        face = "+mutation-rearranged-face"
        spec = "bandit-wfrp+mutation-crown-of-flesh=1+mutation-crown-of-flesh=10"
        report, _ = fight.sheet(spec, {})
        self.assertIn("Fear points 2: Unsettling", report["rules"])
        records = report["card"]["noncombat"]
        self.assertEqual(list(records), ["Crown of Flesh", "Crown of Flesh (2)"])
        self.assertEqual([r["fields"]["appearance"] for r in records.values()], ["ears", "tentacles"])
        self.assertEqual([r["fields"]["appearance_rolls"] for r in records.values()], ["1", "10"])
        rebuilt, _ = fight.sheet(spec, {})
        self.assertEqual(rebuilt["card"]["noncombat"], records)
        with self.assertRaisesRegex(SystemExit, "Rearranged Face can occur only once"):
            fight.sheet("bandit-wfrp" + face * 2, {})

    def test_face_primary_and_front_rolls_are_resolved_independently(self):
        prefix = "bandit-wfrp+mutation-rearranged-face="
        roll = "left eye:1,right eye:2/9,nose:4/10,mouth:10"
        report, _ = fight.sheet(prefix + roll, {})
        receipt = report["card"]["noncombat"]["Rearranged Face"]["fields"]
        self.assertEqual(receipt["appearance_rolls"], roll)
        self.assertEqual(receipt["appearance"],
                         "left eye to top, right eye to front (middle), nose to front (normal), mouth to neck")
        for invalid in ("nose:2", "nose:1/9", "nose:2/11", "nose:10,nose:5", "nose:1/"):
            with self.subTest(invalid=invalid), self.assertRaises(SystemExit):
                fight.sheet(prefix + invalid, {})

    def test_limb_rolls_follow_the_printed_intervals_and_leave_undefined_faces_open(self):
        prefix = "bandit-wfrp+mutation-limb-transference="
        spec = "2:35/10,45/11"
        report, _ = fight.sheet(prefix + spec, {})
        receipt = report["card"]["noncombat"]["Limb Transference"]["fields"]
        self.assertEqual(receipt["appearance_rolls"], spec)
        self.assertEqual(receipt["appearance"], "left hand to head, right arm to chest")
        for face in (36, 44, 100):
            with self.subTest(face=face), self.assertRaisesRegex(SystemExit, "needs a GM ruling"):
                fight.sheet(prefix + f"1:{face}/20", {})
        with self.assertRaisesRegex(SystemExit, "resolved number of parts"):
            fight.sheet(prefix + "2:35/10", {})


@unittest.skipUnless(NATIVE and wfrp.available(), "needs Rust and the private Codex export")
class MutationTurns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def turn(self, state, plan):
        expected = roster.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(actual, expected)
        return actual

    def test_limb_and_crown_use_the_retained_menacing_modifier(self):
        for addon in ("", "+mutation-crown-of-flesh", "+mutation-limb-transference"):
            with self.subTest(addon=addon):
                state, _ = fight.build(["bandit-wfrp" + addon], ["bandit-wfrp"], 0)
                base = state["sheets"][0]["card"]["characteristics"]["fel"]
                state.update(order=[0, 1], tape=[[100, base + 5]], cursor=0)
                test = dict(op="test", stat="fel", kind="intimidate", effects=[])
                fight._add_rule(state["sheets"][0], "Intimidation test", dict(time="main", effects=[test]), {})
                _, log = self.turn(state, dict(PASS, main="Intimidation test"))
                event = next(e for e in log["events"] if e.get("kind") == "intimidate")
                self.assertEqual(event["target_number"], base + (10 if addon else 0))
                self.assertEqual(event["result"], "success" if addon else "failure")

    def test_transparent_skin_checks_only_the_selected_enemy_then_retests(self):
        state, _ = fight.build(["bandit-wfrp+mutation-transparent-skin"], ["bandit-wfrp", "ogre-wfrp"], 0)
        state.update(order=[0, 1, 2], tape=[[100, 97], [100, 12]], cursor=0)
        target = state["actors"][1]["id"]
        after, log = self.turn(state, dict(PASS, target=target))
        self.assertIn("Fear points 3: Unsettling", [e.get("ability") for e in log["events"]])
        event, = [e for e in log["events"] if e.get("kind") == "unsettling"]
        self.assertEqual((event["tester"], event["roll"], event["result"]), (1, 97, "failure"))
        self.assertEqual(
            {m["stat"]: m["value"] for m in after["units"][1]["mods"] if m["group"].startswith("unsettling.")},
            {"char.ws": -10, "char.bs": -10, "accuracy": -2, "defense": -1},
        )
        self.assertNotIn("retests", after["units"][2])
        done, log = self.turn(after, PASS)
        retest, = [e for e in log["events"] if e.get("retest")]
        self.assertEqual((retest["roll"], retest["result"]), (12, "success"))
        self.assertNotIn("retests", done["units"][1])
        self.assertEqual(done["cursor"], 2)

    def test_unsettling_requires_the_enemy_to_see_the_mutant(self):
        state, _ = fight.build(["bandit-wfrp+mutation-transparent-skin"], ["bandit-wfrp"], 0)
        state.update(order=[0, 1], tape=[], cursor=0)
        state["actors"][0]["invisible"] = True
        state["actors"][1]["senses"] = {"blindsight": {"range": 20, "source": "control sense"}}
        turn = roster.Turn(copy.deepcopy(state))
        self.assertTrue(turn.sees(1, 0))
        self.assertFalse(turn.sees(1, 0, visual_only=True))
        after, log = self.turn(state, dict(PASS, target=state["actors"][1]["id"]))
        self.assertFalse(any(e.get("kind") == "unsettling" for e in log["events"]))
        self.assertNotIn("retests", after["units"][1])
        self.assertEqual(after["cursor"], 0)

    def test_unsettling_ends_without_a_roll_if_the_enemy_loses_sight(self):
        state, _ = fight.build(["bandit-wfrp+mutation-transparent-skin"], ["bandit-wfrp"], 0)
        state.update(order=[0, 1], tape=[[100, 97]], cursor=0)
        after, _ = self.turn(state, dict(PASS, target=state["actors"][1]["id"]))
        self.assertIn("retests", after["units"][1])
        after["actors"][0]["invisible"] = True
        done, log = self.turn(after, PASS)
        event, = [e for e in log["events"] if e.get("retest_ended")]
        self.assertEqual(event["reason"], "lost sight")
        self.assertNotIn("retests", done["units"][1])
        self.assertFalse(any(m["group"].startswith("unsettling.") for m in done["units"][1]["mods"]))
        self.assertEqual(done["cursor"], 1)


if __name__ == "__main__":
    unittest.main()
