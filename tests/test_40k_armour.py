"""Source-qualified 40K suits replace worn armour in both resolver modes."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import fight  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster  # noqa: E402
from scripts.importers import translated  # noqa: E402
from native_gate import kernel  # noqa: E402

WEARER = "examples/characters/controls/armour-wearer.json"


class TranslatedArmour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_thirteen_source_armour_chassis_replace_their_own_component(self):
        fitted = 0
        for key, (identity, entry) in translated.table().items():
            if entry["kind"] != "armour":
                continue
            with self.subTest(source=identity):
                self.assertTrue(translated.source_matches(key))
                slug = "tr-" + translated.slug(identity.split("|")[2])
                report, _actor = fight.sheet(f"{WEARER}+{slug}", {})
                original_bonus = 4
                cap = entry["armour"]["max_dex"]
                d = min(3, cap) - 3 if cap is not None else 0
                expected_ac = 19 + entry["armour"]["ac"] - original_bonus + d
                self.assertEqual(report["card"]["ac"], expected_ac)
                self.assertEqual(report["card"]["touch"], 13 + d)
                self.assertEqual(report["card"]["dr"], 0)
                delta = entry["armour"]["check_penalty"] + 2
                self.assertEqual(report["card"]["skills"]["Move Silently"], 1 + delta)
                self.assertEqual(report["card"]["skills"]["Swim"], -4 + 2 * delta)
                self.assertEqual(report["card"]["skills"]["Listen"], 2)
                fitted += 1
        self.assertGreaterEqual(fitted, 13)

    def test_holo_and_mecronid_use_the_saved_distinct_dexterity_frames(self):
        for item, ac, touch, cap in (
            ("holo-armour", 22, 16, 6),
            ("mecronid-armour", 28, 19, None),
        ):
            with self.subTest(item=item):
                report, _ = fight.sheet(WEARER, {})
                card = report["card"]
                card["attributes"]["dex"] = 28
                card["max_dex"] = 3
                fight.graft(report, "tr-" + item)
                self.assertEqual((card["ac"], card["touch"], card.get("max_dex")), (ac, touch, cap))
                self.assertEqual(card["armor_check_penalty"], 0)

    def test_reject_legacy_aggregate_ac_and_two_suits(self):
        with self.assertRaisesRegex(SystemExit, "armour AC.*must be sourced"):
            fight.sheet("hobgoblin+tr-talax-hide-armour", {})
        with self.assertRaisesRegex(SystemExit, "already has a translated armour suit"):
            fight.sheet(f"{WEARER}+tr-talax-hide-armour+tr-scale-armour", {})

    def test_retained_native_hits_use_location_and_preserve_nonarmour_dr(self):
        attacker, _ = fight.sheet("hobgoblin", {})
        defender, _ = fight.sheet(WEARER, {})
        defender["card"].update(
            armour={"points": dict(head=2, arms=2, body=2, legs=2), "table": "40k"},
            dr=5,
        )
        fight.graft(defender, "tr-scale-armour")
        self.assertEqual(defender["card"]["ac"], 19)
        self.assertEqual(defender["card"]["dr"], 6)
        self.assertTrue(defender["card"]["armour"]["primitive"])
        self.assertEqual(defender["card"]["armour"]["points"], dict(head=0, arms=3, body=3, legs=3))

        people = [
            dict(id="Striker", team="a", position=[0, 0, 0]),
            dict(id="Wearer", team="b", position=[5, 0, 0]),
        ]
        for face, expected in ((8, dict(location="head", points=0, dr=3)),
                               (40, dict(location="body", points=2, dr=5))):
            with self.subTest(face=face):
                state = roster.start([attacker, defender], people, 0, scoped=True)
                state.update(order=[0, 1], tape=[[20, 17], [6, 6], [6, 6], [6, 6], [8, 2], [100, face]],
                             cursor=0)
                plan = {"main": "Longsword"}
                reference, log = roster.step(copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    native, native_log = bridge.turn(copy.deepcopy(state), plan)
                self.assertEqual(native, reference)
                self.assertEqual(json.dumps(native_log, sort_keys=True), json.dumps(log, sort_keys=True))
                hit = next(e["armour"] for e in log["events"] if "armour" in e)
                self.assertEqual(hit, dict(expected, location_d100=face))

    def test_talax_changes_only_the_tabled_two_handed_concussive_save(self):
        base, _ = fight.sheet(WEARER, {})
        # The attacker sets down the constructed fixture's shield.
        base["card"]["ac"] -= 2
        fight.graft(base, "tr-accursed-crozius")
        weapon = base["rules"]["Accursed Crozius"]["effects"][0]
        self.assertEqual(weapon["power_category"], "two_hand")
        self.assertEqual(weapon["contact"][0]["contexts"], ["concussive"])
        self.assertEqual(weapon["bonus"], 7)  # source frame +4, two-handed Strength +3

        people = [
            dict(id="Striker", team="a", position=[0, 0, 0]),
            dict(id="Wearer", team="b", position=[5, 0, 0]),
        ]
        for fitted, concussive, expected_bonus, stunned in (
            (False, True, 3, True),
            (True, True, 4, False),
            (True, False, 3, True),
        ):
            with self.subTest(fitted=fitted, concussive=concussive):
                attacker = copy.deepcopy(base)
                if not concussive:
                    # An unrelated Fortitude test on the same contact.
                    attacker["rules"]["Accursed Crozius"]["effects"][0]["contact"][0]["contexts"] = ["unrelated"]
                spec = f"{WEARER}+tr-talax-hide-armour" if fitted else WEARER
                defender, _ = fight.sheet(spec, {})
                state = roster.start([attacker, defender], people, 0, scoped=True)
                state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6],
                                                  [8, 3], [8, 3], [20, 11]], cursor=0)
                plan = {"main": "Accursed Crozius"}
                reference, log = roster.step(copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    native, native_log = bridge.turn(copy.deepcopy(state), plan)
                self.assertEqual(native, reference)
                self.assertEqual(json.dumps(native_log, sort_keys=True), json.dumps(log, sort_keys=True))
                self.assertEqual(reference["cursor"], 7)
                save = next(e for e in log["events"] if e.get("save") == "fort")
                self.assertEqual((save["roll"], save["bonus"], save["dc"]), (11, expected_bonus, 15))
                self.assertEqual(any(m["group"] == "stun.skip" for m in reference["units"][1]["mods"]), stunned)
                self.assertEqual(reference["units"][1]["native"]["hp"], 7)
                if stunned:
                    after, skipped = roster.step(reference, {})
                    self.assertTrue(skipped["skipped"])
                    self.assertFalse(any(m["group"] == "stun.skip" for m in after["units"][1]["mods"]))

    def test_normal_and_standalone_fights_agree_for_the_same_armoured_sheet(self):
        fitted = f"{WEARER}+tr-hospitaller-carapace"
        args = ["hobgoblin", fitted, "--seed", "0"]
        with tempfile.TemporaryDirectory() as folder:
            fight.export_fighters(folder, only=["hobgoblin", fitted])
            fight.export_sheets(folder, [WEARER])
            rust = self.exe.with_name("new-path-fight" + self.exe.suffix)
            native = subprocess.run([str(rust), "--fighters", folder, *args],
                                    cwd=ROOT, text=True, encoding="utf8", capture_output=True)
            python = subprocess.run([sys.executable, "fight.py", *args],
                                    cwd=ROOT, text=True, encoding="utf8", capture_output=True)
            self.assertEqual(native.returncode, 0, native.stderr)
            self.assertEqual(python.returncode, 0, python.stderr)
            self.assertIn("on the Rust kernel", native.stdout)
            self.assertIn("with Hospitaller Carapace", native.stdout)
            self.assertIn("vs AC 19", native.stdout)
            self.assertEqual(native.stdout, python.stdout)


if __name__ == "__main__":
    unittest.main()
