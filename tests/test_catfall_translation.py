"""Exercise the five FFG Catfall records through the roster landing resolver."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class CatfallTranslation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, edition, tape, *, trained=True, attributes=True):
        selector = ("tr-catfall-from-" + fight.slug(edition + " Core Rulebook") + "-wh40krp-talent"
                    if edition else None)
        supported_selector = selector in fight.addable("tr-")
        name = "hobgoblin+" + selector if supported_selector else "hobgoblin"
        scout, scout_actor = fight.sheet(name, {})
        foe, foe_actor = fight.sheet("dire-rat", {})
        if attributes:
            scout["card"]["attributes"] = {"dex": 12}
        else:
            scout["card"].pop("attributes", None)
        if trained:
            scout["card"]["skills"] = {"Tumble": 3}
        if edition and not supported_selector:
            key = translated.row_key("wh40krp_talent", edition + " Core Rulebook", "Catfall")
            _, data = translated.table()[key]
            for label, rule in data["rules"].items():
                fight._add_rule(scout, label, rule, {"omitted": []})
        scout_actor.update(id="Scout", team="a", position=[0, 0, 45], fly=0)
        foe_actor.update(id="Rat", team="b", position=[5, 0, 0])
        state = fight.r.start([scout, foe], [scout_actor, foe_actor], 1, scoped=True)
        state["order"] = [0, 1]
        state["fall_policy"] = "physical_d6"
        state["units"][0]["mods"].append(
            {"stat": "flight", "value": 30, "group": "borrowed wings", "until": "start", "expiry": 0})
        state.update(tape=tape, cursor=0)
        return state

    def land(self, edition, tape, **kwargs):
        state = self.fixture(edition, tape, **kwargs)
        plan = {"main": "pass", "swift": "pass"}
        native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        reference = fight.r.step(copy.deepcopy(state), plan)
        self.assertEqual(native, reference)
        final, log = native
        self.assertEqual(final["actors"][0]["position"], [0, 0, 0])
        self.assertEqual(final["cursor"], len(tape))
        return log["events"]

    def test_automatic_variants_and_landing_check(self):
        for edition in ("Black Crusade", "Only War"):
            with self.subTest(edition=edition):
                events = self.land(edition, [[20, 10], [6, 2], [6, 2]])
                landing = next(event for event in events if "fall" in event)
                skill = next(event for event in events if "catfall" in event)
                self.assertEqual((skill["automatic"], skill["total"], skill["reduction"]), (13, 15, 23))
                self.assertEqual((landing["effective_drop"], landing["dice"]), (22, 2))

                events = self.land(edition, [[6, 1], [6, 1], [6, 1]], trained=False)
                landing = next(event for event in events if "fall" in event)
                self.assertEqual((landing["effective_drop"], landing["dice"]), (32, 3))

    def test_degree_variants_succeed_and_fail(self):
        for edition in ("Dark Heresy", "Deathwatch", "Rogue Trader"):
            with self.subTest(edition=edition):
                events = self.land(edition, [[20, 18]])
                landing = next(event for event in events if "fall" in event)
                skill = next(event for event in events if "catfall" in event)
                self.assertEqual((skill["degrees"], skill["reduction"]), (3, 39))
                self.assertEqual((landing["effective_drop"], landing["dice"]), (6, 0))
                events = self.land(edition, [[20, 10], [6, 1], [6, 1], [6, 1], [6, 1]])
                landing = next(event for event in events if "fall" in event)
                self.assertEqual((landing["effective_drop"], landing["dice"]), (45, 4))

    def test_missing_dexterity_does_not_invent_a_score(self):
        state = self.fixture("Dark Heresy", [[20, 18]], attributes=False)
        before = copy.deepcopy(state)
        for step in (fight.r.step, fight.kernel_bridge.default_step):
            with self.subTest(step=step.__module__):
                with self.assertRaisesRegex(ValueError, "missing base score"):
                    step(state, {"main": "pass", "swift": "pass"})
                self.assertEqual(state, before)
