import copy
import unittest

from test_characters import EX, a, card, cli, setup
import resource_state


class ResourceState(unittest.TestCase):
    def setUp(self):
        self.source = {"name": "Daily source", "sha256": "b" * 64}
        self.report = card(
            pools={
                "daily": {
                    "max": 3,
                    "reset": "day",
                    "reset_source": self.source,
                },
                "round": {"max": 1, "reset": "round"},
                "unknown": {"max": 2},
            }
        )

    def test_external_balances_round_trip_without_local_clocks(self):
        state = setup(self.report)
        state["units"][0]["left"].update(daily=1, round=0, unknown=1)
        snapshot = resource_state.export(self.report, state["units"][0])
        self.assertEqual(set(snapshot["pools"]), {"daily", "unknown"})

        source_card = copy.deepcopy(self.report["card"])
        source_card["pools"]["daily"].pop("current", None)
        restored = resource_state.apply(source_card, snapshot)
        self.assertEqual(restored["pools"]["daily"]["current"], 1)
        self.assertEqual(restored["pools"]["unknown"]["current"], 1)
        self.assertNotIn("current", restored["pools"]["round"])
        recompiled = a.validate(__import__("sheets").compile_sheet(restored))
        self.assertTrue(recompiled["ready"], recompiled["errors"])
        self.assertEqual(a.unit(recompiled)["left"]["daily"], 1)

    def test_changed_definition_and_actor_are_rejected(self):
        state = setup(self.report)
        snapshot = resource_state.export(self.report, state["units"][0])
        changed = copy.deepcopy(self.report["card"])
        changed["pools"]["daily"]["max"] = 4
        with self.assertRaisesRegex(ValueError, "changed pool definition"):
            resource_state.apply(changed, snapshot)
        snapshot["actor"] = "Someone else"
        with self.assertRaisesRegex(ValueError, "invalid resource snapshot"):
            resource_state.apply(self.report["card"], snapshot)

    def test_protected_inventory_counter_is_not_a_resource_balance(self):
        report = cli.compile_files([EX / "arik.json"])
        snapshot = resource_state.export(report, a.unit(report))
        self.assertIn("luck", snapshot["pools"])
        self.assertNotIn("wishes", snapshot["pools"])
        self.assertEqual(
            report["card"]["inventory"]["Luck Blade"]["counters"]["wishes"]["current"],
            2,
        )


if __name__ == "__main__":
    unittest.main()
