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
from test_native_turn import refusal  # noqa: E402

WEARER = "examples/characters/controls/armour-wearer.json"
SAVED_SPELL_FAILURE = {
    "Astartes Power Armour": 35, "Augmetic Engine-Plate": 40, "Cameleoline Combat Armour": 25,
    "Holo-Armour": 10, "Hospitaller Carapace": 30, "Mecronid Armour": 0, "Obsidian Armour": 25,
    "Sanctif ed Chain Coat": 20, "Scale Armour": 20, "Shock Carapace": 35, "Talax Hide Armour": 15,
    "Volcanis Shroud": 20, "Wind Armour": 20,
    # Suits bound after the first thirteen (Power/Terminator, Synskin, WFRP hide).
    "Mantle of Hate": 35, "Power Armour": 35, "Terminator Armour": 45, "Synskin": 0, "Hide Armour": 20,
}


class TranslatedArmour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_thirteen_source_armour_chassis_replace_their_own_component(self):
        fitted = 0
        # A name printed in several books is chosen by its book-qualified selector.
        selectors = {row["receipt"]["source"]: selector for selector, row in fight.addable("tr-").items()
                     if row.get("armour")}
        for key, (identity, entry) in translated.table().items():
            if entry["kind"] != "armour":
                continue
            with self.subTest(source=identity):
                self.assertTrue(translated.source_matches(key))
                slug = selectors[identity]
                bare = "tr-" + translated.slug(identity.split("|")[2])
                self.assertIn(slug, (bare, f"{bare}-from-" + translated.slug(
                    "{1} {0}".format(*identity.split("|")))))
                report, _actor = fight.sheet(f"{WEARER}+{slug}", {})
                original_bonus = 4
                cap = entry["armour"]["max_dex"]
                d = min(3, cap) - 3 if cap is not None else 0
                expected_ac = 19 + entry["armour"]["ac"] - original_bonus + d
                self.assertEqual(report["card"]["ac"], expected_ac)
                self.assertEqual(report["card"]["touch"], 13 + d)
                self.assertEqual(report["card"]["armor_spell_failure"],
                                 SAVED_SPELL_FAILURE[identity.split("|")[2]])
                self.assertEqual(report["card"]["dr"], 0)
                delta = entry["armour"]["check_penalty"] + 2
                self.assertEqual(report["card"]["skills"]["Move Silently"], 1 + delta)
                self.assertEqual(report["card"]["skills"]["Swim"], -4 + 2 * delta)
                self.assertEqual(report["card"]["skills"]["Listen"], 2)
                fitted += 1
        self.assertGreaterEqual(fitted, 13)

    def test_hospitaller_resists_only_nonpenetrating_toxins_disease_and_olfactory_fear(self):
        for fitted in (False, True):
            for kind, save, contexts, bonus in (
                ("contact toxin", "fort", ["nonpenetrating_toxin_or_disease"], 2),
                ("inhaled disease", "fort", ["nonpenetrating_toxin_or_disease"], 2),
                ("penetrating toxin", "fort", ["injury_poison"], 0),
                ("ordinary illness save", "fort", [], 0),
                ("fear from a smell", "will", ["olfactory_fear"], 1),
                ("visual fear", "will", ["visual_fear"], 0),
            ):
                with self.subTest(fitted=fitted, kind=kind):
                    defender = WEARER + ("+tr-hospitaller-carapace" if fitted else "")
                    state, _ = fight.build(["hobgoblin"], [defender], 0)
                    state.update(order=[0, 1], tape=[[20, 11]], cursor=0)
                    base = state["sheets"][1]["card"]["saves"][save]
                    rule = dict(time="main", effects=[
                        dict(op="mod", stat="dazed", target="other", value=1,
                             save=save, dc=12 + base, contexts=contexts),
                    ])
                    fight._add_rule(state["sheets"][0], kind, rule, {})
                    plan = {"main": kind, "swift": "pass"}
                    expected, log = roster.step(copy.deepcopy(state), plan)
                    with bridge.native(self.exe, "replay"):
                        native, replay = bridge.turn(copy.deepcopy(state), plan)
                    self.assertEqual((native, replay), (expected, log))
                    event = next(e for e in replay["events"] if e.get("save") == save)
                    self.assertEqual((event["roll"], event["bonus"]), (11, base + (bonus if fitted else 0)))
                    dazed = any(m["stat"] == "dazed" for m in native["units"][1]["mods"])
                    self.assertEqual(dazed, not (fitted and bonus))

    def test_hospitaller_gurps_resistance_and_fright_cap(self):
        for fitted in (False, True):
            for context, skill, rolls, effective in (
                ("nonpenetrating_toxin_or_disease", 11, [4, 4, 4], 13 if fitted else 11),
                ("olfactory_fear", 12, [4, 4, 5], 13 if fitted else 12),
                ("olfactory_fear", 17, [4, 5, 5], 13),
                (None, 11, [4, 4, 4], 11),
            ):
                with self.subTest(fitted=fitted, context=context, skill=skill):
                    wearer = WEARER + ("+tr-hospitaller-carapace" if fitted else "")
                    state, _ = fight.build([wearer], ["hobgoblin"], 0)
                    state.update(order=[0, 1], tape=[[6, face] for face in rolls], cursor=0)
                    check = dict(op="native_check", skill=skill, effects=[])
                    if context is not None:
                        check["context"] = context
                    fight._add_rule(state["sheets"][0], "Check exposure",
                                    dict(time="main", effects=[check]), {})
                    plan = {"main": "Check exposure", "swift": "pass"}
                    expected = roster.step(copy.deepcopy(state), plan)
                    with bridge.native(self.exe, "replay"):
                        actual = bridge.turn(copy.deepcopy(state), plan)
                    self.assertEqual(actual, expected)
                    roll = next(e for e in actual[1]["events"] if e.get("system") == "GURPS")
                    self.assertEqual((roll["roll_3d6"], roll["effective_skill"]), (sum(rolls), effective))
                    self.assertEqual(roll["success"], sum(rolls) <= effective)

    def test_volcanis_photo_visor_and_existing_energy_resistance_are_separate(self):
        for fitted in (False, True):
            for lighting in (["dark"], ["dark", "light"]):
                with self.subTest(fitted=fitted, lighting=lighting):
                    wearer = WEARER + ("+tr-volcanis-shroud" if fitted else "")
                    state, _ = fight.build([wearer], ["hobgoblin"], 0, gap=30)
                    observer, target = state["actors"]
                    state.update(order=[0, 1], tape=[], cursor=0, zones=[
                        dict(min=[-1, -1, -1], max=[31, 1, 1], tags=lighting),
                    ])
                    state["fixes"] = {observer["id"]: {target["id"]: target["position"]}}
                    effects = [dict(op="mod", stat="ac", value=0, target="other")]
                    fight._add_rule(state["sheets"][0], "Read target",
                                    dict(time="main", needs_sight=True, effects=effects), {})
                    plan = {"main": "Read target", "swift": "pass", "target": target["id"]}
                    if fitted or "light" in lighting:
                        expected = roster.step(copy.deepcopy(state), plan)
                        with bridge.native(self.exe, "replay"):
                            actual = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(actual, expected)
                        self.assertIn("Read target", [e.get("ability") for e in actual[1]["events"]])
                    else:
                        with bridge.native(self.exe, "replay"):
                            failure, unchanged = refusal(bridge.turn, state, plan)
                        self.assertTrue(unchanged)
                        self.assertIn("requires sight of the target", failure)
                    skin = roster.Turn(copy.deepcopy(state))
                    self.assertEqual([skin.resistance(0, k) for k in ("fire", "acid", "cold")],
                                     [3, 3, 0] if fitted else [0, 0, 0])
                    self.assertFalse(skin.best_mod(0, "photon_flash_immune"))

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
                card["armor_category"] = "medium"
                card["armor_proficiency"] = {
                    "medium": {"trained": False, "source": "fixture: no Medium Armor Proficiency"},
                }
                fight.graft(report, "tr-" + item)
                self.assertEqual((card["ac"], card["touch"], card.get("max_dex")), (ac, touch, cap))
                self.assertEqual(card["armor_check_penalty"], 0)
                self.assertEqual(card["armor_nonproficiency"], 2)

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

    def test_sourced_armour_training_changes_attack_and_live_physical_skill(self):
        # SRD Wizard has no armour proficiency and can use a dagger. The
        # comparison uses identical constructed attack/skill totals with
        # sourced Fighter training or an older sheet's absent training data.
        authorities = {
            False: "D&D 3.5e SRD Wizard, Weapon and Armor Proficiency",
            True: "D&D 3.5e SRD Fighter, Weapon and Armor Proficiency",
        }
        hob, _ = fight.sheet("hobgoblin", {})
        for trained, attack in ((False, 2), (True, 3), (None, 3)):
            with self.subTest(trained=trained), tempfile.TemporaryDirectory() as folder:
                raw = json.loads((ROOT / WEARER).read_text(encoding="utf8"))
                raw.update(name="Dagger Wearer", source="Constructed SRD attack and skill fixture with no armor worn",
                           ac=13, touch=13, armor_bonus=0, armor_check_penalty=0,
                           skills={"Listen": 2, "Move Silently": 3, "Swim": 4, "Open Lock": 2})
                raw.pop("max_dex")
                raw["abilities"] = {"Dagger": {"time": "main", "effects": [
                    {"op": "profile", "accuracy": 3, "dice": "1d4", "bonus": 2, "power_category": "light"}
                ]}}
                if trained is not None:
                    raw["armor_proficiency"] = {
                        "light": {"trained": trained, "source": authorities[trained]}
                    }
                sheet = Path(folder) / "training.json"
                sheet.write_text(json.dumps(raw), encoding="utf8")
                wearer, _ = fight.sheet(f"{sheet}+tr-talax-hide-armour", {})
                self.assertEqual(wearer["card"]["skills"], {
                    "Listen": 2, "Move Silently": 2, "Swim": 2,
                    "Open Lock": 1 if trained is False else 2,
                })
                self.assertEqual(wearer["card"]["saves"]["ref"], 3)
                people = [
                    dict(id="Wearer", team="a", position=[0, 0, 0]),
                    dict(id="Listener", team="b", position=[5, 0, 0]),
                ]
                state = roster.start([wearer, hob], people, 0, scoped=True)
                state.update(order=[0, 1], tape=[[20, 10]], cursor=0)
                checks = roster.Turn(copy.deepcopy(state))
                self.assertEqual(checks.check_mod(0, "str"), attack - 3)
                self.assertEqual(checks.check_mod(0, "dex"), attack - 3)
                plan = {"main": "Dagger"}
                reference, log = roster.step(copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    native, native_log = bridge.turn(copy.deepcopy(state), plan)
                self.assertEqual(native, reference)
                self.assertEqual(native_log, log)
                strike = next(e for e in log["events"] if "attacker" in e)
                self.assertEqual(strike["to_hit_mod"], attack)

                people[0].update(position=[40, 0, 0], invisible=True, speed=30)
                people[1]["position"] = [0, 0, 0]
                listening = roster.start([wearer, hob], people, 0, scoped=True)
                listening.update(order=[0, 1], hearing=True, tape=[[20, 11], [20, 10]], cursor=0)
                move = {"main": "pass", "move": [30, 0, 0]}
                moved, reference_move = roster.step(copy.deepcopy(listening), move)
                heard, reference_listen = roster.step(moved, {"main": "pass"})
                with bridge.native(self.exe, "replay"):
                    native_move, native_move_log = bridge.turn(copy.deepcopy(listening), move)
                    native_heard, native_hearing_log = bridge.turn(native_move, {"main": "pass"})
                self.assertEqual(native_move_log, reference_move)
                self.assertEqual(native_heard, heard)
                self.assertEqual(native_hearing_log, reference_listen)
                logged = next(e for e in reference_listen["events"] if "move_silently" in e)
                self.assertEqual(logged["move_silently"]["bonus"], 2)

    def test_armour_nonproficiency_replacing_a_known_old_penalty(self):
        card = {
            "armor_category": "medium",
            "armor_check_penalty": -3,
            "armor_proficiency": {
                "light": {"trained": True, "source": "D&D 3.5e SRD Rogue Weapon and Armor Proficiency"},
                "medium": {"trained": False, "source": "D&D 3.5e SRD Rogue Weapon and Armor Proficiency"},
            },
        }
        new = {"category": "light", "check_penalty": -1}
        self.assertEqual(translated.armour_nonproficiency_change(card, new), 3)
        del card["armor_proficiency"]["medium"]
        self.assertIsNone(translated.armour_nonproficiency_change(card, new))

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
