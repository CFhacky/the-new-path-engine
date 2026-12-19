"""40K weapon rules on both engines: Toxic, Melta's Short Range dice and a
40K test taken by a creature without characteristics (abilities TOXIC,
EXTRA_DICE "within", TEST_SAVE)."""

import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import fight  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from test_characters import card  # noqa: E402

SHOOT = {"main": "Shoot", "swift": "pass", "target": "Guard"}
TOXIC = dict(per_point=-5, scale=2, value="2d10")


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class WeaponRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, profile, *, gap=30, characteristics=None, immunities=None, seed=0):
        shooter = card("Shooter", hp=60, abilities={"Shoot": dict(time="main", effects=[dict(
            op="profile", accuracy=40, dice="2d10", bonus=4, ranged=True, max_range=200, **profile)])})
        self.assertTrue(shooter["ready"], shooter["errors"])
        guard, _ = fight.sheet("hobgoblin", {})
        guard["card"].update(hp=400, max_hp=400, dr=2, dodge=3)
        if characteristics:
            guard["card"]["characteristics"] = dict(characteristics)
        if immunities:
            guard["card"]["effect_immunities"] = list(immunities)
        actors = [dict(id="Shooter", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[gap, 0, 0])]
        state = fight.r.start([shooter, guard], actors, seed, scoped=True)
        state.update(order=[0, 1])
        return state

    def both(self, state):
        native = fight.kernel_bridge.default_step(copy.deepcopy(state), SHOOT)
        self.assertEqual(native, fight.r.step(copy.deepcopy(state), SHOOT))
        return native

    @staticmethod
    def toxic_events(log):
        return [e for e in log["events"] if e.get("kind") == "toxic"]

    def strike(self, log):
        return next(e for e in log["events"] if "damage_dealt" in e)

    def test_toxic_tests_toughness_at_five_per_point_of_damage(self):
        for seed in range(6):
            _final, log = self.both(self.fixture(dict(toxic=TOXIC), characteristics={"t": 40}, seed=seed))
            hit = self.strike(log)
            tests = self.toxic_events(log)
            if hit["damage_dealt"] <= 0:
                self.assertEqual(tests, [])
                continue
            with self.subTest(seed=seed):
                self.assertEqual(len(tests), 1)
                points = -(-hit["damage_dealt"] // 2)
                self.assertEqual(tests[0]["modifier"], -5 * points)
                self.assertEqual(tests[0]["target_number"], 40 - 5 * points)

    def test_a_creature_without_characteristics_takes_the_test_as_its_fortitude_save(self):
        _final, log = self.both(self.fixture(dict(toxic=TOXIC)))
        test = self.toxic_events(log)[0]
        points = -(-self.strike(log)["damage_dealt"] // 2)
        self.assertEqual((test["save"], test["dc"]), ("fort", 15 + points))
        self.assertNotIn("target_number", test)
        save = next(e for e in log["events"] if e.get("save") == "fort")
        self.assertEqual(save["dc"], test["dc"])

    def test_poison_immunity_stops_toxic(self):
        _final, log = self.both(self.fixture(dict(toxic=TOXIC), immunities=["poison"]))
        self.assertEqual(self.toxic_events(log)[0]["result"], "immune")

    def test_a_failed_toxic_test_deals_its_dice_past_dr(self):
        for seed in range(12):
            final, log = self.both(self.fixture(dict(toxic=TOXIC), characteristics={"t": 1}, seed=seed))
            tests = self.toxic_events(log)
            if tests and tests[0]["result"] == "failure":
                after = self.strike(log)["target_hp_after"]
                self.assertLess(final["units"][1]["native"]["hp"], after)
                return
        self.fail("no failed Toxic test in 12 seeds")

    def test_melta_dice_only_within_short_range(self):
        melta = dict(extra_dice=[dict(value="2d10", within=10)])
        _final, close = self.both(self.fixture(melta, gap=5))
        _final, far = self.both(self.fixture(melta, gap=30))
        self.assertIn("extra_dice", self.strike(close))
        self.assertNotIn("extra_dice", self.strike(far))

    def flamer(self, *, characteristics=None, enclosed=False, seed=0, rounds=4, dr=2):
        from scripts.importers import codex_wh40krp
        flame = codex_wh40krp.flame_attack(dict(range=20, pen=2), "2d10", 8)
        shooter = card("Shooter", hp=60, abilities={"Flamer": dict(time="main", effects=[flame])})
        self.assertTrue(shooter["ready"], shooter["errors"])
        guard, _ = fight.sheet("hobgoblin", {})
        guard["card"].update(hp=600, max_hp=600, dr=dr, dodge=3)
        if characteristics:
            guard["card"]["characteristics"] = dict(characteristics)
        if enclosed:
            guard["card"]["enclosed_armour"] = True
        actors = [dict(id="Shooter", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[30, 0, 0])]
        state = fight.r.start([shooter, guard], actors, seed, scoped=True)
        state.update(order=[0, 1])
        events = []
        for turn in range(rounds * 2):
            plan = {"main": "Flamer", "swift": "pass", "target": "Guard"} if turn % 2 == 0 else \
                {"main": "pass", "swift": "pass"}
            native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
            self.assertEqual(native, fight.r.step(copy.deepcopy(state), plan))
            state, log = native
            events += log["events"]
            if state.get("winner") is not None:
                break
        return state, events

    def test_flame_is_an_agility_test_then_a_hit_that_can_set_the_target_alight(self):
        for seed in range(10):
            state, events = self.flamer(characteristics={"ag": 1, "wp": 99, "t": 30}, seed=seed)
            flames = [e for e in events if e.get("kind") == "flame"]
            self.assertTrue(flames)
            self.assertTrue(all(e["test"] == "ag" for e in flames))
            fires = [e for e in events if e.get("on_fire")]
            if fires:
                # Burning: fatigue each round, a Willpower test, then the
                # Hard (-20) Agility test to put it out.
                self.assertEqual(fires[0]["fatigue"], 1)
                self.assertTrue(any(e.get("kind") == "extinguish" and e["modifier"] == -20 for e in events))
                return
        self.fail("no target caught fire in 10 seeds")

    def test_enclosed_armour_fights_on_while_burning(self):
        for seed in range(10):
            state, events = self.flamer(characteristics={"ag": 1, "wp": 1, "t": 30}, enclosed=True, seed=seed)
            fires = [e for e in events if e.get("on_fire")]
            if fires:
                self.assertEqual(fires[0]["fights_on"], "enclosed armour")
                self.assertFalse(any(e.get("kind") in ("on_fire", "extinguish") for e in events))
                return
        self.fail("no target caught fire in 10 seeds")

    def test_a_creature_without_characteristics_answers_flame_with_its_reflex_save(self):
        state, events = self.flamer(rounds=3)
        flames = [e for e in events if e.get("kind") == "flame"]
        self.assertTrue(flames and all(e["save"] == "ref" and e["dc"] == 15 for e in flames))

    def test_a_power_field_parry_destroys_the_attackers_weapon_and_the_fight_goes_on(self):
        walker, _ = fight.sheet("adeptus-astartes-dreadnought-40k", {})
        self.assertTrue(walker["card"].get("power_field_parry"))
        guard, _ = fight.sheet("hobgoblin", {})
        guard["card"].update(hp=5000, max_hp=5000)
        for seed in range(40):
            actors = [dict(id="Guard", team="a", position=[0, 0, 0]),
                      dict(id="Walker", team="b", position=[5, 0, 0])]
            state = fight.r.start([guard, walker], actors, seed, scoped=True)
            state.update(order=[0, 1])
            events = []
            for _ in range(12):
                native = fight.kernel_bridge.default_step(copy.deepcopy(state), None)
                self.assertEqual(native, fight.r.step(copy.deepcopy(state), None))
                state, log = native
                events += log["events"]
                if state.get("winner") is not None:
                    break
            wrecked = [e for e in events if e.get("power_field") and e["destroyed"]]
            if wrecked:
                self.assertEqual(wrecked[0]["power_field"], "Longsword")
                later = events[events.index(wrecked[0]) + 1:]
                used = [e.get("ability") for e in later if e.get("actor") == 0 and "ability" in e]
                self.assertNotIn("Longsword", used)
                return
        self.fail("no weapon destroyed in 40 seeds")

    def test_a_dodge_against_a_burst_negates_one_hit_a_degree(self):
        burst = dict(extra_hits=dict(per=2, max=6, twin=False, storm=False))
        for seed in range(60):
            state = self.fixture(burst, seed=seed)
            state["sheets"][1]["card"]["dodge"] = 12
            _final, log = self.both(state)
            strike = self.strike(log)
            if strike.get("defended") and "dodged_hits" in strike:
                margin = strike["d20_total"] - strike["target_ac"]
                n = min(6, max(0, margin) // 2)
                degrees = strike["defense_target"] - strike["defense_total"]
                self.assertEqual(strike["dodged_hits"], min(n + 1, degrees + 1))
                self.assertEqual(len(strike.get("extra_hits", [])), max(0, n - degrees))
                if strike.get("extra_hits"):
                    self.assertEqual(strike["damage_dealt"], sum(h["damage"] for h in strike["extra_hits"]))
                    return
        self.fail("no dodged burst with hits left over in 60 seeds")


if __name__ == "__main__":
    unittest.main()
