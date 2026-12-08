"""Milestone 6: independent Arik and Rilvyr choices across training,
intelligence, personality, familiarity and skill-level variants.

Each variant of ``migration/choice_matrix.py`` changes one input from a fixed
base on seeds 5000-5023, with both fighters adaptive and no driver
declarations. These tests check, for every variant, that no fixed sequence or
declaration drives the fighters, that every option has a recorded reason and
every choice resolves, that the opening opportunity counts and the effect of
each change on Arik hold together, and that Wall of Blades never lowers the AC
it guards. They then check what each axis changes, and how.
"""

import collections, copy, json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "migration"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import choice_matrix as cm
import kernel_bridge as bridge
from test_native_combat import NATIVE, kernel

ic, pit = cm.ic, cm.ic.pit
COUNT, START = 24, 5000
NOVICE = "sheet order (novice tier)"
CAUTION = "press before seeing the opponent idle (lower caution)"
UNINSPECTED = "inspection unavailable by policy or already complete"
# Variants whose kernel parity waits on a turn.rs port (main session).
AWAITING_PORT = {"hidden_opening"}


def readied(school):
    return {pit.MANEUVERS[k] for k in pit.SETS[school].split("-")[1]}


class Matrix(unittest.TestCase):
    report = None

    @classmethod
    def setUpClass(cls):
        if Matrix.report is None:
            Matrix.report = cm.matrix(COUNT, START)

    def each(self):
        for name, r in self.report.items():
            with self.subTest(variant=name):
                yield name, r


class EveryVariant(Matrix):
    def test_no_fixed_sequence_and_no_declaration(self):
        for name, r in self.each():
            for actor, a in r["audit"]["actors"].items():
                # In contact the driver declares nothing; at range only routes.
                self.assertLessEqual(set(a["driver_keys"]), ic.ROUTE, actor)
                if r["audit"]["gap"] == 5:
                    self.assertEqual(a["driver_keys"], {}, actor)
                # The fight, not a script, sets the order of choices.
                self.assertGreater(a["distinct_sequences"], COUNT // 2, actor)

    def test_every_option_has_a_reason_and_every_choice_resolves(self):
        for name, r in self.each():
            self.assertNotIn("unexplained", r["audit"]["resolution"])
            for actor, a in r["audit"]["actors"].items():
                self.assertEqual((a["unexplained_legal"], a["unexplained_refusal"]), (0, 0), actor)

    def test_opening_opportunity_counts_and_their_effect(self):
        for name, r in self.each():
            o = collections.Counter(r["audit"]["openings"])
            # Combat Familiarity: one check a bout, whatever the variant.
            self.assertEqual(o["checked"], COUNT)
            self.assertLessEqual(o["recognized"], o["checked"])
            self.assertLessEqual(o["read"], o["recognized"])
            self.assertLessEqual(o["opponent rerolled"], o["recognized"])
            self.assertLessEqual(o["changed"], o["read"])
            # An unread check costs nothing: the window chooses again.
            self.assertEqual(
                r["audit"]["resolution"]["opening not read, window chose again"], o["checked"] - o["read"]
            )
            # Every change disarms Arik out of his form, and his next main
            # decision refuses that form's options.
            self.assertEqual(o["changed"], o["opponent form changed"])
            self.assertEqual(o["changed"], o["opponent's next main decision"])
            self.assertEqual(o["changed"], o["opponent's next main refuses the lost form"])

    def test_wall_of_blades_never_lowers_the_guarded_ac(self):
        for name, r in self.each():
            w = r["audit"]["wall"]
            walls = r["audit"]["actors"]["Rilvyr"]["chosen"].get("before: Wall of Blades", 0)
            self.assertGreater(w["guarded attacks"], 0)
            self.assertLessEqual(w["guarded attacks"], walls)
            self.assertEqual(w["AC at least the replacement"], w["guarded attacks"])

    def test_win_rates_carry_their_interval(self):
        for name, r in self.each():
            for actor, w in r["wins"].items():
                low, high = w["interval"]
                self.assertLessEqual(low, w["wins"] / COUNT, actor)
                self.assertGreaterEqual(high, w["wins"] / COUNT, actor)

    def test_every_first_difference_records_both_sides(self):
        for name, r in self.each():
            if r["base"] is None:
                continue
            for d in r["first_differences"]:
                for side in (d["base"], d["variant"]):
                    if side is not None:
                        self.assertEqual(set(side["reasons"]), set(side["legal"]), d["seed"])
                        self.assertTrue(all(side["rejected"].values()), d["seed"])


class Personality(Matrix):
    def test_rilvyr_caution_changes_his_stance_choice(self):
        r = self.report["neutral"]
        self.assertGreater(r["choices_differing"], 0)
        for d in r["first_differences"]:
            base, variant = d["base"], d["variant"]
            self.assertEqual((base["actor"], base["decision"]), (1, "swift"), d["seed"])
            # Ruled: the stance he takes or declines carries the caution
            # reason; neutral, it is kept or guarded for another reason.
            self.assertIn(CAUTION, base["reasons"].values(), d["seed"])
            self.assertNotIn(CAUTION, variant["reasons"].values(), d["seed"])
            self.assertEqual(set(base["reasons"]), set(variant["reasons"]), d["seed"])
        self.assertNotIn(CAUTION, self.report["neutral"]["reasons"]["Rilvyr"])

    def test_arik_has_no_stance_for_caution_to_move(self):
        # Hypothetical: Arik is ruled neutral. Lowering it changes nothing,
        # because caution only acts on a stance choice and Arik has none.
        r = self.report["arik_lower"]
        self.assertTrue(r["hypothetical"])
        self.assertEqual(r["seeds_differing"], 0)
        self.assertFalse([n for n in r["offered"]["Arik"]["legal"] if n.startswith("Enter ")])


class SkillLevels(Matrix):
    def test_novice_takes_sheet_order(self):
        for name, novices in (("arik_novice", ["Arik"]), ("rilvyr_novice", ["Rilvyr"]),
                              ("both_novice", ["Arik", "Rilvyr"]), ("novice_punishing", ["Rilvyr"])):
            with self.subTest(variant=name):
                r = self.report[name]
                self.assertEqual(r["seeds_differing"], COUNT)
                self.assertGreater(r["choices_differing"], 0)
                for actor in novices:
                    a = r["audit"]["actors"][actor]
                    self.assertEqual(a["overrode_sheet_order"], 0, actor)
                    self.assertEqual(set(r["reasons"][actor]), {NOVICE}, actor)
                    self.assertEqual(a["observed"], {}, actor)

    def test_middle_tier_matches_the_veteran_under_the_ruled_caution(self):
        # The plain ranking has no guard for an unseen opponent, and Rilvyr's
        # ruled lower caution already drops it. Arik's cautious hold no longer
        # fires (heal cut-off, #161) and his inspection is a reason only. So
        # the middle tier records other reasons but makes the same choices.
        for name in ("arik_middle", "rilvyr_middle", "both_middle", "middle_mind"):
            with self.subTest(variant=name):
                r = self.report[name]
                self.assertGreater(r["seeds_differing"], 0)
                self.assertEqual(r["choices_differing"], 0)
        rilvyr = self.report["rilvyr_middle"]
        self.assertNotIn(CAUTION, rilvyr["reasons"]["Rilvyr"])
        self.assertIn(CAUTION, self.report["ruled"]["reasons"]["Rilvyr"])

    def test_tiers_shift_outcomes_only_through_choices(self):
        ruled = self.report["ruled"]["wins"]["Arik"]["wins"]
        for name in ("arik_middle", "rilvyr_middle", "both_middle"):
            self.assertEqual(self.report[name]["wins"]["Arik"]["wins"], ruled, name)
            self.assertEqual(self.report[name]["audit"]["openings"], self.report["ruled"]["audit"]["openings"])


class Training(Matrix):
    def test_choices_stay_inside_the_preparation(self):
        maneuvers = set(pit.MANEUVERS.values())
        for name, school in (("ruled", "default"), ("mind", "mind"), ("mobile", "mobile"),
                             ("punishing", "punishing"), ("novice_punishing", "punishing"),
                             ("middle_mind", "mind")):
            with self.subTest(variant=name):
                r = self.report[name]
                chosen = {k.split(": ", 1)[1] for k in r["audit"]["actors"]["Rilvyr"]["chosen"]}
                offered = set(r["offered"]["Rilvyr"]["legal"]) | {
                    k.split(": ", 1)[0] for k in r["offered"]["Rilvyr"]["refused"]
                }
                self.assertLessEqual(chosen & maneuvers, readied(school))
                self.assertLessEqual(offered & maneuvers, readied(school))

    def test_each_preparation_offers_its_own_maneuvers(self):
        refused = lambda name: self.report[name]["offered"]["Rilvyr"]["refused"]
        # Readied, considered and refused by the engine for its own reason.
        self.assertIn("Moment of Perfect Mind: not Will", refused("mind"))
        self.assertIn("Quicksilver Motion: movement declaration required", refused("mobile"))
        self.assertIn("Iron Heart Focus: no reactions", refused("ruled"))
        for name in ("ruled", "punishing"):
            self.assertFalse([k for k in refused(name) if k.startswith("Moment of Perfect Mind")], name)
        # Punishing readies Insightful Strike and he uses it on every seed.
        self.assertEqual(self.report["punishing"]["choices_differing"], COUNT)
        self.assertIn("main: Insightful Strike", self.report["punishing"]["audit"]["actors"]["Rilvyr"]["chosen"])
        self.assertNotIn("main: Insightful Strike", self.report["ruled"]["audit"]["actors"]["Rilvyr"]["chosen"])

    def test_a_maneuver_never_legal_leaves_the_choices_unchanged(self):
        # Mind and Mobile swap in maneuvers the fight never makes legal, so
        # Rilvyr records more refusals but chooses as before.
        for name in ("mind", "mobile"):
            self.assertEqual(self.report[name]["choices_differing"], 0, name)
            self.assertEqual(self.report[name]["wins"], self.report["ruled"]["wins"], name)


class Intelligence(Matrix):
    def test_rilvyr_tests_what_he_sees_not_the_sheet(self):
        # Without the contest entry on Arik's card Rilvyr still tests the
        # opening he thinks he sees; the check finds nothing and changes nothing.
        r = self.report["hidden_opening"]
        o = collections.Counter(r["audit"]["openings"])
        self.assertEqual((o["checked"], o["recognized"], o["read"], o["changed"]), (COUNT, 0, 0, 0))
        self.assertEqual(r["audit"]["actors"]["Rilvyr"]["observed"], {"test the observed opening": COUNT})
        self.assertGreater(r["choices_differing"], 0)
        ruled = collections.Counter(self.report["ruled"]["audit"]["openings"])
        self.assertGreater(ruled["changed"], 0)

    def test_the_novice_does_not_act_on_what_it_observed(self):
        self.assertEqual(self.report["rilvyr_novice"]["audit"]["actors"]["Rilvyr"]["observed"], {})
        self.assertEqual(
            self.report["ruled"]["audit"]["actors"]["Rilvyr"]["observed"], {"test the observed opening": COUNT}
        )


class Familiarity(Matrix):
    def test_knowing_rilvyr_only_spares_arik_the_inspection(self):
        # Hypothetical: the ruled default is no familiarity.
        for name in ("arik_knows", "both_know"):
            with self.subTest(variant=name):
                r = self.report[name]
                self.assertTrue(r["hypothetical"])
                self.assertEqual(r["choices_differing"], 0)
                for d in r["first_differences"]:
                    self.assertEqual(d["variant"]["actor"], 0, d["seed"])
                    self.assertEqual(d["variant"]["reasons"]["Insightful Manipulator"], UNINSPECTED)

    def test_rilvyr_has_nothing_that_reads_familiarity(self):
        r = self.report["rilvyr_knows"]
        self.assertTrue(r["hypothetical"])
        self.assertEqual(r["seeds_differing"], 0)
        self.assertEqual(r["wins"], self.report["far"]["wins"])


@unittest.skipUnless(NATIVE, "native kernel not built")
class KernelReplaysEveryVariant(unittest.TestCase):
    """The kernel turn takes the same choices with the same reasons as the
    Python reference for every variant, on the same dice."""

    def replay(self, names):
        exe = kernel()
        for name in names:
            settings = cm.VARIANTS[name][2]
            settings = dict(settings)
            school, gap = settings.pop("school", "default"), settings.pop("gap", 5)
            cards = settings.pop("cards", lambda c: c)(pit.prepare("measured", school))
            for seed in (START, START + 1):
                start = pit.setup(cards, gap, seed, adaptive=[0, 1], revision=2, trace=True, **settings)
                walk, plans, dice = copy.deepcopy(start), [], []
                while not walk["winner"] and walk["index"] < 60:
                    plan = pit.choose(pit.r.Turn(copy.deepcopy(walk)), "measured", [])
                    walk, log = pit.r.step(walk, plan)
                    plans.append(plan)
                    dice += log["dice"]
                taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
                python, native = copy.deepcopy(taped), copy.deepcopy(taped)
                with self.subTest(variant=name, seed=seed), bridge.native(exe, "replay"):
                    for plan in plans:
                        python, a = pit.r.step(python, plan)
                        native, b = bridge.turn(native, plan)
                        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
                        self.assertEqual(json.dumps(python, sort_keys=True), json.dumps(native, sort_keys=True))

    def test_each_variant_replays(self):
        self.replay([n for n in cm.VARIANTS if n not in AWAITING_PORT])

    @unittest.expectedFailure
    def test_hidden_opening_awaits_the_kernel_port(self):
        # Ruling 8 is in the Python reference only: the kernel still reads
        # Arik's contest entry to make the opening eligible. When the port
        # lands this test passes unexpectedly: move the variant back.
        self.replay(sorted(AWAITING_PORT))


if __name__ == "__main__":
    unittest.main()
