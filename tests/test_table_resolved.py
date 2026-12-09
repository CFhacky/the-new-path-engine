"""Table-resolved records: Codex rows the engine cannot automate yet.

scripts/importers/table_resolved.py turns every row no fight converter and no
non-combat verdict covers into a non-combat record with category
"table_resolved", whose verdict names why the engine cannot apply it. Both
turn engines validate and echo it and run the same fight with and without it;
fight.py lists it for the GM. Invented rows only; export tests skip in CI.
"""

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import noncombat as nc  # noqa: E402
from importers import table_resolved as t  # noqa: E402
from native_gate import kernel  # noqa: E402
import test_noncombat as base  # noqa: E402

ROW = dict(
    fam="wfrp_mutation", sys="WFRP", name="Test Horn Crown", book="Invented Book", page="4",
    f=dict(), full="Test Horn Crown\nYou cause Fear. You may use this once per day.")
WHY = ["codex_recovered_warhammer: needs primitive: Fear points toward Fear and Terror (mutation)"]


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Record(unittest.TestCase):
    def test_record_is_a_valid_table_resolved_record(self):
        item = t.record(ROW, WHY)
        nc.validate_record(item, "x")
        self.assertEqual(item["category"], "table_resolved")
        self.assertEqual(item["verdict"], WHY)
        self.assertIn(dict(op="uses", count=1, per="day"), item["effects"])
        self.assertNotIn("full", json.dumps(item["text"]))

    def test_no_row_waits_on_the_dr_bypass_ruling(self):
        # Owner ruling 2026-12-09: the rows that waited on it are translated
        # (abilities DR_BYPASS) or name the primitive they still need.
        self.assertFalse(hasattr(t, "PENDING"))
        from importers import noncombat as nc_import
        if not nc_import.available():
            self.skipTest("private export missing")
        reasons, home, why = t.verdict("35", "feat", "Complete_Mage", "FEY SKIN")
        self.assertIsNone(why)
        self.assertEqual(home, "codex_dnd35_feat")
        self.assertIn("Fey Heritage", reasons[0])


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_both_engines_run_the_same_fight_and_echo_the_record(self):
        import kernel_bridge as bridge

        item = t.record(ROW, WHY)
        bare = [base.compile_sheet(s) for s in base.sheets()]
        held = [base.compile_sheet(s) for s in base.sheets([item])]
        for report in held:
            self.assertTrue(report["ready"], report["errors"])
        runs = {}
        for label, reports in (("bare", bare), ("held", held)):
            for python in (True, False):
                if python:
                    result = characters.run_pair(reports, 0, 3, 40, python=True)
                else:
                    with bridge.native(self.exe):
                        result = characters.run_pair(reports, 0, 3, 40)
                runs[label, python] = {k: v for k, v in result.items() if k != "fingerprints"}
        self.assertEqual(dumps(runs["held", False]), dumps(runs["held", True]))
        self.assertEqual(dumps(runs["held", True]), dumps(runs["bare", True]))
        state = characters.start_pair(held, 0, True)
        with bridge.native(self.exe):
            after, _ = bridge.turn(copy.deepcopy(state))
        for before, echoed in zip(state["sheets"], after["sheets"]):
            self.assertEqual(dumps(echoed["card"]["noncombat"]), dumps(before["card"]["noncombat"]))


if __name__ == "__main__":
    unittest.main()
