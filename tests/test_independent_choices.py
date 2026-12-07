"""Milestone 6: Arik and Rilvyr choose independently, with recorded reasons and no scripted sequence."""

import json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "migration"))
sys.path.insert(0, str(ROOT / "scripts"))
import independent_choices as ic
import qualification

SEEDS = dict(count=24, start=5000)


class Audited(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adaptive = ic.audit(**SEEDS)
        cls.ordered_information = ic.audit(**SEEDS, revision=1)


class IndependentChoices(Audited):

    def test_no_driver_declaration_in_contact(self):
        # At the pit's five-foot gap the driver supplies nothing: every
        # declaration in every window comes from the actor's own policy.
        for name, a in self.adaptive["actors"].items():
            self.assertEqual(a["driver_keys"], {}, name)

    def test_driver_only_supplies_routes_at_range(self):
        report = ic.audit(count=8, start=5000, gap=40)
        for name, a in report["actors"].items():
            self.assertTrue(a["driver_keys"], name)
            self.assertLessEqual(set(a["driver_keys"]), ic.ROUTE, name)

    def test_every_legal_and_refused_option_has_a_reason(self):
        for name, a in self.adaptive["actors"].items():
            self.assertEqual(a["unexplained_legal"], 0, name)
            self.assertEqual(a["unexplained_refusal"], 0, name)
            self.assertGreater(sum(a["refused"].values()), 0, name)

    def test_each_actor_declines_legal_options(self):
        for name, a in self.adaptive["actors"].items():
            self.assertGreater(a["declined"].get("main", 0), 0, name)
            self.assertGreater(a["declined"].get("swift", 0), 0, name)
            # The policy, not sheet order, chose at least some actions.
            self.assertGreater(a["overrode_sheet_order"], 0, name)

    def test_choices_follow_the_fight_not_a_fixed_sequence(self):
        for name, a in self.adaptive["actors"].items():
            # Main and swift sequences differ across most seeds.
            self.assertGreaterEqual(a["distinct_sequences"], SEEDS["count"] * 3 // 4, name)
            mains = [k for k in a["chosen"] if k.startswith("main: ")]
            self.assertGreaterEqual(len(mains), 3, (name, mains))

    def test_refusals_are_the_engine_reasons(self):
        arik = self.adaptive["actors"]["Arik"]["refused"]
        rilvyr = self.adaptive["actors"]["Rilvyr"]["refused"]
        for reason in ("wrong form", "health threshold", "manual only"):
            self.assertIn(reason, arik)
        for reason in ("spent or cooling down", "opening unavailable", "recovery lock"):
            self.assertIn(reason, rilvyr)


class Intelligence(Audited):
    """Choices that use what the actor observed during the bout."""

    def test_observed_information_changes_choices(self):
        arik = self.adaptive["actors"]["Arik"]
        rilvyr = self.adaptive["actors"]["Rilvyr"]
        # Arik reads the opponent's last turns before spending a main action on healing.
        self.assertGreater(arik["observed"].get("preserve main action under pressure", 0), 0)
        # Rilvyr acts on an opening he recognized in Arik's defense.
        self.assertGreater(rilvyr["observed"].get("test the observed opening", 0), 0)
        self.assertGreater(rilvyr["chosen"].get("main: Combat Familiarity", 0), 0)

    def test_the_ordered_revision_ignores_the_opponent_history(self):
        # Same seeds, revision 1: Arik no longer conditions healing on the
        # opponent's recent turns, and never overrides sheet order.
        arik = self.ordered_information["actors"]["Arik"]
        self.assertNotIn("preserve main action under pressure", arik["observed"])
        self.assertEqual(arik["overrode_sheet_order"], 0)


class Training(unittest.TestCase):
    """Choices come only from what the character trained and prepared."""

    ledger = json.loads((ROOT / "examples/characters/rilvyr-training.json").read_text())
    classes = {"fighter": 12, "warblade": 8}

    def test_prepared_set_bounds_rilvyr_choices(self):
        for school in ("default", "punishing"):
            report = ic.audit(count=8, start=5000, school=school)
            chosen = {k.split(": ", 1)[1] for k in report["actors"]["Rilvyr"]["chosen"]}
            readied = {
                ic.pit.MANEUVERS[key] for key in ic.pit.SETS[school].split("-")[1]
            }
            maneuvers = set(ic.pit.MANEUVERS.values())
            self.assertLessEqual(chosen & maneuvers, readied, school)
        punishing = ic.audit(count=8, start=5000, school="punishing")["actors"]["Rilvyr"]["chosen"]
        default = ic.audit(count=8, start=5000)["actors"]["Rilvyr"]["chosen"]
        self.assertIn("main: Insightful Strike", punishing)
        self.assertNotIn("main: Insightful Strike", default)

    def test_untrained_maneuver_is_refused(self):
        readied = ["Wall of Blades", "Iron Heart Focus", "Greater Insightful Strike", "Iron Heart Surge"]
        self.assertTrue(qualification.warblade(self.classes, self.ledger, readied, 4)["known"])
        before = [s for s in self.ledger if s["level"] < 7]
        with self.assertRaisesRegex(ValueError, "illegal preparation"):
            qualification.warblade(self.classes, before, readied, 4)
        early = [dict(s, level=3) if s["learn"] == "Greater Insightful Strike" else s for s in self.ledger]
        early.sort(key=lambda s: s["level"])
        with self.assertRaisesRegex(ValueError, "initiator level too low"):
            qualification.warblade(self.classes, early, readied, 4)


if __name__ == "__main__":
    unittest.main()
