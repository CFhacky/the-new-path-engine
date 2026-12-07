import unittest

from test_characters import card
import combat_spells
import roster


class CombatSpells(unittest.TestCase):
    def fight(self, name, *, level=25, spell_level=0, living=True, gap=5, zone=None, **target):
        params = dict(level=level, spell_level=spell_level, concentration=15, cost={"slot": 1})
        if name in combat_spells.RAYS:
            params["attack"] = 99
        caster = card("Caster", hp=300, pools={"slot": {"max": 1}}, abilities={
            "Cast": {"transcription": name, "params": params},
        })
        self.assertTrue(caster["ready"], caster["errors"])
        self.assertEqual(caster["castings"]["Cast"], dict(level=spell_level, concentration=15))
        enemy = card("Target", hp=300, touch=10, **target)
        actors = [
            dict(id="Caster", team="a", position=[0, 0, 0], living=living),
            dict(id="Target", team="b", position=[gap, 0, 0]),
        ]
        state = roster.start([caster, enemy], actors, 15, scoped=True, zones=[zone] if zone else [])
        state["order"] = [0, 1]
        state["units"][0]["native"]["hp"] = 100
        return state

    def test_coverage_distinguishes_real_spells_from_same_named_exports(self):
        from scripts import corpus_coverage, rule_sources

        ray = next(r for r in rule_sources.registry()
                   if r["fam"] == "spell" and r["name"] == "Ray of Frost")
        rows = [ray, dict(ray, full="private drift"), dict(ray, sys="Pathfinder 1e")]
        _, entries = corpus_coverage.coverage(rows)
        self.assertEqual([r["status"] for r in entries],
                         ["source_matches_adapter", "source_differs_from_adapter", "needs_adapter"])
        self.assertNotIn("private drift", str(entries))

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
        state = self.fight("Cure Light Wounds", zone=dict(
            min=[-1, -1, -1], max=[1, 1, 1], tags=["silent"]
        ))
        with self.assertRaisesRegex(ValueError, "verbal component"):
            roster.step(state, dict(main="Cast"))

    def test_typed_base_damage_and_spell_resistance(self):
        for name, kind, faces in (("Acid Splash", "acid", 1), ("Ray of Frost", "cold", 1),
                                  ("Polar Ray", "cold", 25)):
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
