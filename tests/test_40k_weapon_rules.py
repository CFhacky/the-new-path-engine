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


if __name__ == "__main__":
    unittest.main()
