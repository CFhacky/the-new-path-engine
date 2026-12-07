import os
from pathlib import Path
import unittest

from scripts import characters, codex_bindings
from test_characters import card
import roster


class ManeuverDamageAndDodge(unittest.TestCase):
    def state(self, reports, flat_footed=False):
        actors = [
            dict(id="Blade", team="a", position=[0, 0, 0]),
            dict(id="Target", team="b", position=[5, 0, 0], flat_footed=flat_footed),
        ]
        result = roster.start(reports, actors, 2, scoped=True)
        result["order"] = [0, 1]
        result["units"][1]["native"]["all_out"] = True
        return result

    def test_insightful_damage_uses_check_without_ordinary_weapon_bonuses(self):
        for name, scale in (("Insightful Strike", 1), ("Greater Insightful Strike", 2)):
            with self.subTest(name=name):
                attacker = card(
                    "Blade",
                    abilities={
                        "Prepared Strike": dict(
                            transcription=name, params=dict(attack=14, concentration=18)
                        ),
                        "Ordinary Damage Bonus": dict(
                            time="initial",
                            effects=[
                                dict(
                                    op="mod",
                                    stat="bonus",
                                    value=11,
                                    group="damage",
                                    until="encounter",
                                )
                            ],
                        ),
                    },
                )
                state = self.state([attacker, card("Target", hp=100)])
                state["tape"] = [[20, 12], [20, 7]]
                after, log = roster.step(state, dict(main="Prepared Strike"))
                event = next(e for e in log["events"] if e.get("attacker") == "Blade")
                self.assertEqual(event["damage_dealt"], 25 * scale)
                self.assertEqual(after["units"][1]["native"]["hp"], 100 - 25 * scale)
                self.assertEqual(after["cursor"], 2)

    def test_zephyr_dance_applies_once_and_requires_dodge_ac(self):
        attacker = card(
            "Blade",
            abilities={
                "Strike": dict(time="main", effects=[dict(op="profile", accuracy=10, dice="1d8")])
            },
        )
        defender = card(
            "Target",
            ac=20,
            abilities={
                "Zephyr Dance": dict(transcription="Zephyr Dance"),
                "Pass": dict(time="main", effects=[dict(op="heal", value=0)]),
            },
        )
        for flat_footed, ac, hit in ((False, 24, False), (True, 20, True)):
            state = self.state([attacker, defender], flat_footed)
            state["tape"] = [[20, 12], [8, 4]]
            after, log = roster.step(state, dict(main="Strike"))
            event = next(e for e in log["events"] if e.get("attacker") == "Blade")
            self.assertEqual((event["target_ac"], event["hit_chassis"]), (ac, hit))
            self.assertEqual("Zephyr Dance" in after["units"][1]["spent"], not flat_footed)

    @unittest.skipUnless(
        os.environ.get("NEW_PATH_CODEX_EXPORT"), "private Windows Codex unavailable"
    )
    def test_three_maneuvers_bind_from_existing_codex(self):
        source = characters.open_references(Path(os.environ["NEW_PATH_CODEX_EXPORT"]))
        for name, params in (
            ("Zephyr Dance", {}),
            ("Insightful Strike", {"attack": 14, "concentration": 18}),
            ("Greater Insightful Strike", {"attack": 14, "concentration": 18}),
        ):
            sheet = dict(system="35", features=[name], parameters={name: params})
            patch, receipts = codex_bindings.bind(sheet, {}, source)
            self.assertEqual(receipts[0]["evidence"], "text match")
            self.assertEqual(patch["abilities"][name]["transcription"], name)
