"""A played reload spends stock only after its source-required actions."""

import copy
import os
import unittest

import fight
from native_gate import NATIVE, kernel
from scripts import encounter_handoff


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class RebreatherReload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def scenario(self, *, system="3.5e", quality="common", spares=1, book="only-war"):
        if book == "dark-heresy":
            gear, selector = "Re-Breather", "tr-re-breather"
        else:
            gear, selector = "Rebreather", f"tr-rebreather-from-{book}-core-rulebook-wh40krp-gear"
        user, actor = fight.sheet(f"hobgoblin+{selector}", {})
        other, foe = fight.sheet("dire-rat", {})
        action = fight.configure_rebreather(user, gear, system=system, quality=quality,
                                           spares=spares, air_remaining=0)
        actor.update(id="scout", team="a", position=[0, 0, 0])
        foe.update(id="rat", team="b", position=[10, 0, 0])
        state = fight.r.start([user, other], [actor, foe], 0, scoped=True)
        state["order"] = [0, 1]
        return state, action

    def step(self, state, main):
        plan = {"main": main, "swift": "pass"}
        reference = fight.r.step(copy.deepcopy(state), plan)
        native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(reference, native)
        return native

    def test_good_fitting_replaces_the_canister_with_its_two_hour_supply(self):
        for system in ("3.5e", "GURPS"):
            with self.subTest(system=system):
                state, action = self.scenario(system=system, quality="good")
                after, log = self.step(state, action)
                self.assertEqual(after["units"][0]["left"], {"rebreather.air": 7200, "rebreather.spares": 0})
                self.assertTrue(any(event.get("cost") == {"rebreather.spares": 1} for event in log["events"]))

    def test_poor_full_round_actions_protect_both_rounds_from_movement(self):
        state, action = self.scenario(quality="poor")
        for advance in (fight.r.step, fight.kernel_bridge.default_step):
            with self.assertRaisesRegex(ValueError, "full-round casting excludes movement"):
                advance(copy.deepcopy(state), {"main": action, "move": [5, 0, 0]})
        after, _ = self.step(state, action)
        self.assertEqual(after["units"][0]["left"], {"rebreather.air": 0, "rebreather.spares": 1})
        after, _ = self.step(after, "pass")
        for advance in (fight.r.step, fight.kernel_bridge.default_step):
            with self.assertRaisesRegex(ValueError, "full-round casting excludes movement"):
                advance(copy.deepcopy(after), {"main": "auto", "move": [5, 0, 0]})
        after, _ = self.step(after, "auto")
        self.assertEqual(after["units"][0]["left"], {"rebreather.air": 3600, "rebreather.spares": 0})

    def test_one_common_replacement_action_in_all_four_editions(self):
        for book in ("black-crusade", "dark-heresy", "only-war", "rogue-trader"):
            with self.subTest(book=book):
                before, action = self.scenario(book=book)
                after, _ = self.step(before, action)
                self.assertEqual(after["units"][0]["left"],
                                 {"rebreather.air": 3600, "rebreather.spares": 0})

    def test_a_pass_ends_an_unfinished_loading_sequence_without_spending_stock(self):
        state, action = self.scenario(system="GURPS", quality="poor")
        after, _ = self.step(state, action)
        after, _ = self.step(after, "pass")
        after, _ = self.step(after, "pass")
        self.assertEqual(after["units"][0]["left"], {"rebreather.air": 0, "rebreather.spares": 1})
        self.assertNotIn("casting", after["units"][0])

    def test_completed_reload_preserves_stock_in_the_encounter_handoff(self):
        original, action = self.scenario()
        trace, after, before = fight.combat_log.record(
            original, lambda *_: [{"main": action, "swift": "pass"}], limit=1,
        )
        receipt = encounter_handoff.export(
            trace, before, after, authority="simulation", encounter="Canister verification",
        )
        fresh, _ = self.scenario()
        restored = encounter_handoff.load(receipt, fresh, authority="simulation")
        self.assertEqual(restored["units"][0]["left"], {"rebreather.air": 3600, "rebreather.spares": 0})
