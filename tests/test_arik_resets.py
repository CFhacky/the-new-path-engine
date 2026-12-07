"""Sourced cadences for Arik's resource pools and the shared encounter cadence.

The receipts in ``examples/characters/arik-reset-sources.json`` hash exact claims
on the dated private level-20 page. No page text is stored in the repository.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "scripts"), str(ROOT / "examples/characters")]
from test_characters import a, card, setup  # noqa: E402
import pit, resource_state, roster as r, surface  # noqa: E402

TABLE = surface.arik_resets()
# Every pool is bound. Souls follow the sheet's "3 souls/day" for Dream
# Knowledge; the 54-soul stock in Tempest never binds within one day.
OPEN = set()


class EncounterCadence(unittest.TestCase):
    def test_encounter_pool_never_refills_and_stays_local(self):
        source = {"name": "Test encounter rule", "sha256": "c" * 64}
        x = card(
            pools={"burst": {"max": 1, "current": 0, "reset": "encounter", "reset_source": source}}
        )
        self.assertTrue(x["ready"], x["errors"])
        state = setup(x)
        for _ in range(6):
            state, _ = a.step(state, {"main": "pass"})
        self.assertEqual(state["units"][0]["left"]["burst"], 0)
        snapshot = resource_state.export(x, state["units"][0])
        self.assertNotIn("burst", snapshot["pools"])
        self.assertFalse(card(pools={"burst": {"max": 1, "reset": "weekly"}})["ready"])

    def test_binder_rejects_a_conflicting_declared_cadence(self):
        target = {"pools": {"return": {"max": 1, "reset": "turn"}}}
        with self.assertRaisesRegex(ValueError, "pool return declares turn, source says round"):
            surface.bind_resets(target, TABLE)
        target = {"pools": {"return": {"max": 1}}}
        surface.bind_resets(target, TABLE)
        self.assertEqual(target["pools"]["return"]["reset"], "round")


class ArikReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = pit.prepare("measured", "default")

    def test_every_renewing_pool_has_a_verified_cadence(self):
        pools = self.cards[0]["card"]["pools"]
        missing = sorted(k for k, v in pools.items() if "reset_source" not in v)
        self.assertEqual(missing, sorted(OPEN))
        for name, spec in TABLE["pools"].items():
            if name in pools:
                self.assertEqual(pools[name]["reset"], spec["reset"], name)
                self.assertEqual(pools[name]["reset_source"], spec["reset_source"], name)

    def test_ki_turn_clock_matches_the_at_will_ruling(self):
        # The Node pays ki at will. A one-point per-turn clock never binds while
        # every ki consumer is a single swift action costing one point.
        for mode in ("measured", "open"):
            for native in (False, True):
                rules = pit.prepare(mode, "default", native_patient=native)[0]["rules"]
                for name, rule in rules.items():
                    if "ki" in rule.get("cost", {}):
                        self.assertEqual((rule["time"], rule["cost"]["ki"]), ("swift", 1), name)

    def test_encounter_pools_do_not_refill_in_live_combat(self):
        cards = copy.deepcopy(self.cards)
        state = r.start(cards, pit.actors(cards, 5), 7, True)
        for pool in ("rend", "burst", "image", "sovereign"):
            state["units"][0]["left"][pool] = 0
        state["order"] = [1, 0]
        for _ in range(4):
            state, _ = r.step(state, dict(main="pass", swift="pass"))
        for pool in ("rend", "burst", "image"):
            self.assertEqual(state["units"][0]["left"][pool], 0, pool)
        # The round clock beside them does refill.
        self.assertGreater(state["units"][0]["left"]["sovereign"], 0)


if __name__ == "__main__":
    unittest.main()
