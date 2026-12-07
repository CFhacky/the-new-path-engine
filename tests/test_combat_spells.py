import unittest

from test_characters import card
import combat_spells
import roster


class CombatSpells(unittest.TestCase):
    def fight(self, name, *, level=25, spell_level=0, living=True, gap=5, zone=None, **target):
        params = dict(level=level, spell_level=spell_level, concentration=15, cost={"slot": 1})
        if name in combat_spells.RAYS:
            params["attack"] = 99
        caster = card(
            "Caster",
            hp=300,
            pools={"slot": {"max": 1}},
            abilities={
                "Cast": {"transcription": name, "params": params},
            },
        )
        self.assertTrue(caster["ready"], caster["errors"])
        self.assertEqual(caster["castings"]["Cast"], dict(level=spell_level, concentration=15))
        enemy = card("Target", hp=300, touch=10, **target)
        actors = [
            dict(id="Caster", team="a", position=[0, 0, 0], living=living),
            # The generic target sheet declares no hybrid Dodge. These tests
            # isolate spell damage and resistance, so the fixture says so.
            dict(id="Target", team="b", position=[gap, 0, 0],
                 dodge_override=dict(value=0, label="spell fixture: target has no Dodge")),
        ]
        state = roster.start([caster, enemy], actors, 15, scoped=True, zones=[zone] if zone else [])
        state["order"] = [0, 1]
        state["units"][0]["native"]["hp"] = 100
        return state

    def test_coverage_distinguishes_real_spells_from_same_named_exports(self):
        from scripts import corpus_coverage, rule_sources

        ray = next(
            r
            for r in rule_sources.registry()
            if r["fam"] == "spell" and r["name"] == "Ray of Frost"
        )
        rows = [ray, dict(ray, full="private drift"), dict(ray, sys="Pathfinder 1e")]
        _, entries = corpus_coverage.coverage(rows)
        self.assertEqual(
            [r["status"] for r in entries],
            ["source_matches_adapter", "source_differs_from_adapter", "needs_adapter"],
        )
        self.assertNotIn("private drift", str(entries))

    def test_exported_ocr_is_separate_from_a_pinned_maneuver_index(self):
        from scripts import corpus_coverage

        row = dict(sys="D&D 3.5e", fam="maneuver", name="Iron Heart Focus",
                   book="Tome of Battle", page="68", full="private OCR")
        _, results = corpus_coverage.coverage([row, dict(row, page="71")])
        self.assertEqual([r["status"] for r in results],
                         ["metadata_match_with_new_text", "needs_adapter"])
        self.assertNotIn("private OCR", str(results))

    def test_cure_family_casts_through_roster(self):
        for name, (dice, cap) in combat_spells.CURES.items():
            with self.subTest(name=name):
                state = self.fight(name, spell_level=dice)
                after, log = roster.step(state, dict(main="Cast"))
                restored = after["units"][0]["native"]["hp"] - 100
                floor, ceiling = (dice + cap, 8 * dice + cap) if dice else (1, 1)
                self.assertLessEqual(floor, restored)
                self.assertLessEqual(restored, ceiling)
                self.assertEqual(after["units"][0]["left"]["slot"], 0)
                self.assertTrue(any(e.get("effect") == "heal" for e in log["events"]))

    def test_cure_scope_silence_and_ray_range(self):
        state = self.fight("Cure Light Wounds", living=False)
        with self.assertRaisesRegex(ValueError, "requires a living caster"):
            roster.step(state, dict(main="Cast"))
        state = self.fight("Ray of Frost", level=1, gap=26)
        with self.assertRaisesRegex(ValueError, "profile range"):
            roster.step(state, dict(main="Cast"))
        state = self.fight(
            "Cure Light Wounds", zone=dict(min=[-1, -1, -1], max=[1, 1, 1], tags=["silent"])
        )
        with self.assertRaisesRegex(ValueError, "verbal component"):
            roster.step(state, dict(main="Cast"))

    def test_cones_roll_once_then_check_every_eligible_creature(self):
        for name, (kind, _, dice_cap, length) in combat_spells.CONES.items():
            with self.subTest(spell=name):
                caster = card(
                    "Caster",
                    hp=300,
                    pools={"slot": {"max": 1}},
                    abilities={
                        "Cast": dict(
                            transcription=name,
                            params=dict(
                                level=30, spell_level=1, concentration=15, cost={"slot": 1}, dc=18
                            ),
                        )
                    },
                )
                entries = [
                    ("Aim", "b", [5, 0, 0], -30, 0),
                    ("Ally", "a", [5, 1, 0], 30, 0),
                    ("Resistant", "b", [5, -1, 0], -30, 100),
                    ("Behind", "b", [-5, 0, 0], -30, 0),
                    ("Far", "b", [length + 1, 0, 0], -30, 0),
                    ("Blocked", "b", [8, 5, 0], -30, 0),
                ]
                actors = [dict(id="Caster", team="a", position=[0, 0, 0])]
                reports = [caster]
                for actor, team, pos, save, sr in entries:
                    reports.append(card(actor, hp=300, saves={"ref": save}, sr=sr))
                    actors.append(dict(id=actor, team=team, position=pos))
                wall = dict(min=[3, 2, -1], max=[5, 4, 1], tags=["solid"])
                state = roster.start(reports, actors, 15, scoped=True, zones=[wall])
                state["order"] = list(range(len(actors)))
                after, log = roster.step(state, dict(main="Cast", target="Aim"))
                cone = next(e for e in log["events"] if "cone" in e)
                self.assertEqual(cone["targets"], ["Aim", "Ally", "Resistant"])
                self.assertGreaterEqual(cone["damage_roll"], dice_cap)
                hp = [u["native"]["hp"] for u in after["units"]]
                self.assertEqual(
                    hp[1:3], [300 - cone["damage_roll"], 300 - cone["damage_roll"] // 2]
                )
                self.assertEqual(hp[3:], [300] * 4)
                self.assertEqual(sum("sr" in e for e in log["events"]), 3)
                self.assertEqual(sum(e.get("effect") == "energy" for e in log["events"]), 2)

    def test_magic_missile_rolls_packets_after_one_resistance_check(self):
        for level, count in ((1, 1), (5, 3), (20, 5)):
            state = self.fight("Magic Missile", level=level, spell_level=1, sr=0)
            after, log = roster.step(state, dict(main="Cast"))
            self.assertEqual(sum("sr" in e for e in log["events"]), 1)
            packets = [e["value"] for e in log["events"] if e.get("effect") == "energy"]
            self.assertEqual(len(packets), count)
            self.assertTrue(all(2 <= n <= 5 for n in packets))
            self.assertEqual(after["units"][1]["native"]["hp"], 300 - sum(packets))
        for spec in (dict(sr=99), dict(sr=0, effect_immunities=["magic missile"])):
            state = self.fight("Magic Missile", spell_level=1, **spec)
            after, _ = roster.step(state, dict(main="Cast"))
            self.assertEqual(after["units"][1]["native"]["hp"], 300)
            self.assertEqual(after["units"][0]["left"]["slot"], 0)
        state = self.fight("Magic Missile", level=1, gap=111, sr=0)
        with self.assertRaisesRegex(ValueError, "spell range"):
            roster.step(state, dict(main="Cast"))

    def test_typed_base_damage_and_spell_resistance(self):
        for name, kind, faces in (
            ("Acid Splash", "acid", 1),
            ("Ray of Frost", "cold", 1),
            ("Polar Ray", "cold", 25),
        ):
            with self.subTest(name=name):
                state = self.fight(name, level=30, dr=99, resistance={kind: 1})
                after, log = roster.step(state, dict(main="Cast"))
                strike = next(e for e in log["events"] if e.get("attacker") == "Caster")
                packet = strike["base_packet"]
                self.assertEqual((packet["kind"], len(strike["dmg_rolls"])), (kind, faces))
                self.assertEqual(packet["applied"], max(0, packet["raw"] - 1))
                self.assertEqual(after["units"][1]["native"]["hp"], 300 - packet["applied"])
        for name in ("Acid Splash", "Ray of Frost"):
            state = self.fight(name, sr=99)
            _, log = roster.step(state, dict(main="Cast"))
            self.assertEqual(any(e.get("resisted") for e in log["events"]), name == "Ray of Frost")
