import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "characters"))
import pit


class Pit(unittest.TestCase):
    def test_preparation(self):
        from itertools import combinations

        for keys in combinations(pit.MANEUVERS, 4):
            for stance in ("D", "P"):
                a, b = pit.prepare("open", stance + "-" + "".join(keys))
                self.assertEqual(
                    {n for n, x in b["rules"].items() if x.get("prepared")},
                    {pit.MANEUVERS[k] for k in keys},
                )
                self.assertEqual(a["coverage"], "scoped")
                self.assertEqual(b["coverage"], "scoped")

    def test_dropped_tempest(self):
        reports = pit.prepare("open", "P-FSMQ")
        s, logs = pit.fight(reports, "open", "P-FSMQ", 5, 1080)
        events = [e for turn in logs for e in turn["events"]]
        self.assertIn("storm talons", [e.get("transition") for e in events])
        self.assertIn("retrieved", [e.get("reason") for e in events])
        self.assertEqual(s["winner"], "Arik")

    def test_item_alias(self):
        reports = pit.prepare("open", "default")
        s = pit.r.start(reports, pit.actors(reports, 5), 0, True)
        t = pit.r.Turn(s)
        t.lost(0, "disarmed")
        self.assertEqual(t.u[0]["form"], "storm talons")
        self.assertTrue(t.form(0)["critical_immune"])
        self.assertNotIn("recovery", t.form(0))
        with self.assertRaises(ValueError):
            t.change(0, "tempest", "own turn")

    def test_scope(self):
        a, b = pit.prepare("bound", "mind")
        self.assertEqual(a["card"]["hp"], 312)
        self.assertEqual(a["card"]["survival_pool"], "essence")
        self.assertTrue(a["rules"]["narrow response"]["effects"][0]["best_pair"])
        self.assertEqual(b["rules"]["Moment of Perfect Mind"]["time"], "pre_save")
