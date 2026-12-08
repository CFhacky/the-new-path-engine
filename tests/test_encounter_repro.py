"""Fresh Retsu encounter on the shared roster, measured against the archive
(Milestone 4). See migration/encounter_repro.py."""

import copy, json, os, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "migration"), str(ROOT / "scripts"), str(ROOT / "tests")]
import encounter_repro as er  # noqa: E402
import independent_choices as ic  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

COUNT, START = 24, 5000
JOURNAL = os.environ.get("NEW_PATH_RETSU_JOURNAL")


class FreshRetsu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = er.outcomes(COUNT, START)
        cls.reports = er.cards()

    def test_no_plan_comes_from_the_archive(self):
        # The pit driver supplies routes only; every action is the policy's.
        for seed in (START, START + 1, START + 2):
            s = er.setup(self.reports, seed)
            logs = []
            while not s["winner"] and s["index"] < 120:
                t = er.r.Turn(copy.deepcopy(s))
                plan = er.pit.choose(t, "bound", logs)
                self.assertLessEqual(set(plan), ic.ROUTE, seed)
                s, log = er.r.step(s, plan)
                logs.append(log)
            self.assertIsNotNone(s["winner"], seed)

    def test_starts_from_the_archived_round_three_entry(self):
        s = er.setup(self.reports, START)
        self.assertEqual(s["units"][1]["native"]["hp"], er.ARCHIVED["retsu_hp"][0])
        self.assertEqual(s["actors"][1]["regeneration"], 20)
        self.assertNotIn("bundles", s)
        self.assertNotIn("tape", s)

    def test_outcomes_against_the_archived_endpoint(self):
        rep = self.report
        self.assertEqual(rep["seeds"], COUNT)
        self.assertTrue(rep["omitted"])
        for key in ("retsu_defeated", "arik_untouched", "retsu_healed_once", "within_archived_rounds"):
            low, high = rep[key]["interval"]
            self.assertLessEqual(low, rep[key]["count"] / COUNT, key)
            self.assertGreaterEqual(high, rep[key]["count"] / COUNT, key)
        self.assertEqual(sum(rep["rounds"].values()), COUNT)
        for seed, row in rep["per_seed"].items():
            self.assertIn(row["winner"], ("Arik", "Retsu", None), seed)


class FreshForceDragon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = er.dragon_outcomes(COUNT, START)

    def test_outcomes_against_the_archived_f002_endpoint(self):
        rep = self.report
        self.assertTrue(rep["omitted"])
        self.assertEqual(rep["archived"]["winner"], "Arik")
        for key in ("arik_wins", "dragon_wins", "within_archived_rounds"):
            low, high = rep[key]["interval"]
            self.assertLessEqual(low, rep[key]["count"] / COUNT, key)
            self.assertGreaterEqual(high, rep[key]["count"] / COUNT, key)
        self.assertEqual(rep["arik_wins"]["count"] + rep["dragon_wins"]["count"]
                         + sum(x["winner"] is None for x in rep["per_seed"].values()), COUNT)
        self.assertEqual(len(rep["dragon_damage_taken"]), COUNT)


class FreshIntervention(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = er.intervention_outcomes(COUNT, START)

    def test_outcomes_against_the_archived_intervention(self):
        rep = self.report
        self.assertTrue(rep["omitted"])
        self.assertEqual(sum(rep["winners"].values()), COUNT)
        self.assertEqual(sum(rep["arauthator"].values()), COUNT)
        for key in ("dragon_falls", "arik_untouched", "arauthator_escapes"):
            low, high = rep[key]["interval"]
            self.assertLessEqual(low, rep[key]["count"] / COUNT, key)
            self.assertGreaterEqual(high, rep[key]["count"] / COUNT, key)

    def test_the_driver_supplies_routes_only(self):
        reports = er.cards("intervention")
        s = er.setup(reports, START, name="intervention")
        arrived = False
        while not s["winner"] and s["index"] < 240:
            t = er.r.Turn(copy.deepcopy(s))
            p = er.plan(t, "intervention", [])
            self.assertLessEqual(set(p), {"move"})
            arrived |= t.i == 2 and t.present(2)
            s, _ = er.r.step(s, p)
        self.assertTrue(arrived)


@unittest.skipUnless(NATIVE, "native kernel not built")
class FreshRunsOnTheKernel(unittest.TestCase):
    def test_kernel_turn_plays_the_same_fresh_bouts(self):
        exe = kernel()
        for name in sorted(er.ENCOUNTERS):
            reports = er.cards(name)
            for seed in (START, START + 1):
                start = er.setup(reports, seed, name=name)
                walk, plans, dice = copy.deepcopy(start), [], []
                while not walk["winner"] and walk["index"] < 240:
                    plan = er.plan(er.r.Turn(copy.deepcopy(walk)), name, [])
                    walk, log = er.r.step(walk, plan)
                    plans.append(plan)
                    dice += log["dice"]
                taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
                python, native = copy.deepcopy(taped), copy.deepcopy(taped)
                with self.subTest(encounter=name, seed=seed), bridge.native(exe, "replay"):
                    for plan in plans:
                        python, x = er.r.step(python, plan)
                        native, y = bridge.turn(native, plan)
                        self.assertEqual(json.dumps(x, sort_keys=True), json.dumps(y, sort_keys=True))
                        self.assertEqual(
                            json.dumps(python, sort_keys=True), json.dumps(native, sort_keys=True)
                        )


@unittest.skipUnless(JOURNAL, "private Retsu journal not supplied (NEW_PATH_RETSU_JOURNAL)")
class FreshRetsuOnTheArchivedDice(unittest.TestCase):
    def test_divergence_is_located_and_reported_as_counts(self):
        d = er.dice_divergence(JOURNAL)
        self.assertEqual(d["archived_faces"], er.ARCHIVED["dice"])
        self.assertLess(d["faces_used"], d["archived_faces"])
        self.assertEqual(d["stopped"], "die mismatch")
        self.assertFalse(d["finished"])
        self.assertTrue(all(isinstance(v, (int, str, bool)) for v in d.values()))


if __name__ == "__main__":
    unittest.main()
