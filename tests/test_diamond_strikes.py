import os
from pathlib import Path
import unittest

from test_characters import a, card
from scripts import characters, codex_bindings, transcribed
import roster


class DiamondStrikes(unittest.TestCase):
    def step(self, strike, concentration=None, focus_face=None, hit_face=12, dr=0):
        params = dict(attack=12, dice="1d8", bonus=2)
        if concentration is not None:
            params["concentration"] = concentration
        attacker = card("Blade", abilities={"Strike": dict(transcription=strike, params=params)})
        self.assertTrue(attacker["ready"], attacker["errors"])
        defender = card(
            "Target", hp=200, ac=22, touch=10, dr=dr, attributes={"dex": 14}, dex_denial_loss=2
        )
        actors = [
            dict(id="Blade", team="a", position=[0, 0, 0]),
            dict(id="Target", team="b", position=[5, 0, 0]),
        ]
        state = roster.start([attacker, defender], actors, 23, scoped=True)
        state["units"][1]["native"]["all_out"] = True
        faces = [] if focus_face is None else [[20, focus_face]]
        faces.extend([[20, hit_face], [8, 4], [6, 3]])
        state.update(order=[0, 1], tape=faces)
        after, log = roster.step(state, dict(main="Strike"))
        attack = next(event for event in log["events"] if event.get("attacker") == "Blade")
        return after, log, attack

    def test_emerald_targets_touch_but_retains_hybrid_armor_dr(self):
        after, _, result = self.step("Emerald Razor", hit_face=3, dr=2)
        self.assertEqual((result["target_ac"], result["dr_applied"]), (10, 2))
        self.assertEqual(result["damage_dealt"], 4)
        self.assertEqual(after["units"][1]["native"]["hp"], 196)

    def test_nightmare_success_types_and_failure_attack_penalty(self):
        for name, multiplier, ac, damage in (
            ("Sapphire Nightmare Blade", 1, 20, 9),
            ("Ruby Nightmare Blade", 2, 22, 12),
            ("Diamond Nightmare Blade", 4, 22, 24),
        ):
            with self.subTest(strike=name):
                after, log, result = self.step(name, concentration=21, focus_face=1)
                check = next(e for e in log["events"] if e.get("check") == "Nightmare Blade")
                self.assertEqual((check["dc"], check["face"], check["success"]), (22, 1, True))
                self.assertEqual((result["target_ac"], result["multiplier"]), (ac, multiplier))
                self.assertEqual(result["damage_dealt"], damage)
                self.assertIn("Strike", after["units"][0]["spent"])
                self.assertEqual(after["units"][1]["native"]["hp"], 200 - damage)
                _, log, result = self.step(name, concentration=0, focus_face=20, hit_face=10)
                self.assertFalse(
                    next(e for e in log["events"] if e.get("check") == "Nightmare Blade")["success"]
                )
                self.assertEqual((result["target_ac"], result["to_hit_mod"]), (22, 10))
                self.assertFalse(result["hit_chassis"])

    def test_critical_and_maneuver_multipliers_add_instead_of_multiplying(self):
        weapon = a.f.Weapon("test", "1d8", 2, 20, 2)
        attacker = a.f.Attacker("Blade", bab=8, weapon=weapon)
        target = a.f.Defender("Target", hp=200, max_hp=200, ac=10, dr=2, all_out=True)
        hooks = a.f.StrikeHooks(natural_limits=True, strike_multiplier=4, fury=False)
        hooks.defer_injury = True
        faces = iter([20, 20, 4])
        with a.f.using_dice(lambda _: next(faces)):
            result = a.f.resolve_strike(
                attacker, target, a.f.Strike("Target", 20), a.f.STANCES["Guarded"], hooks
            )
        self.assertTrue(result["confirmed_crit"])
        self.assertEqual(result["multiplier"], 5)
        self.assertEqual(result["damage_dealt"], 20)

    @unittest.skipUnless(
        os.environ.get("NEW_PATH_CODEX_EXPORT"), "private Windows Codex unavailable"
    )
    def test_all_four_bind_from_existing_windows_codex(self):
        catalog = characters.open_references(Path(os.environ["NEW_PATH_CODEX_EXPORT"]))
        for name in sorted(transcribed.WEAPON_STRIKES):
            params = dict(attack=12, dice="1d8", bonus=2)
            if name in transcribed.NIGHTMARE_STRIKES:
                params["concentration"] = 15
            sheet = dict(system="35", features=[name], parameters={name: params})
            patch, receipts = codex_bindings.bind(sheet, {}, catalog)
            self.assertEqual(receipts[0]["evidence"], "text match")
            self.assertEqual(patch["abilities"][name]["transcription"], name)
