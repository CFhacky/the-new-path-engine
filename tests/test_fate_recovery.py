"""Abiding Resilience spends the same finite Fate balance as rerolls."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts import encounter_handoff


PLAN = {"swift": "Abiding Resilience", "main": "pass"}
WAIT = {"swift": "pass", "main": "pass"}


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class FateRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, *, constitution=12, fate=2, hp=10, tape=()):
        scout, scout_actor = fight.sheet("hobgoblin+tr-abiding-resilience", {})
        foe, foe_actor = fight.sheet("dire-rat", {})
        if constitution is not None:
            scout["card"]["attributes"] = {"con": constitution}
        else:
            scout["card"].pop("attributes", None)
        scout["card"].update(hp=60, max_hp=60, fate=fate)
        scout_actor.update(id="Scout", team="a", position=[0, 0, 0])
        foe_actor.update(id="Rat", team="b", position=[5, 0, 0])
        state = fight.r.start([scout, foe], [scout_actor, foe_actor], 0, scoped=True)
        state["order"] = [0, 1]
        state["units"][0]["native"].update(hp=hp, crippled=["Arm/Weapon Hand"])
        state["units"][0]["fatigue"] = 2
        state.update(tape=list(tape), cursor=0)
        return state

    def both(self, state, plan):
        reference = fight.r.step(copy.deepcopy(state), plan)
        native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(native, reference)
        return native

    def test_recovery_spends_existing_points_and_keeps_critical_circumstances(self):
        state = self.fixture(tape=([5, 1], [5, 3]))
        after, log = self.both(state, PLAN)
        rec = next(event for event in log["events"] if event.get("fate_recovery"))
        self.assertEqual((rec["wounds_roll"], rec["toughness_bonus"], rec["fatigue_removed"], rec["fate_left"]),
                         (1, 4, 1, 1))
        unit = after["units"][0]
        self.assertEqual((unit["native"]["hp"], unit["fatigue"], unit["fate_spent"]), (30, 1, 1))
        self.assertEqual(unit["native"]["crippled"], ["Arm/Weapon Hand"])

        after, _ = self.both(after, WAIT)
        after, log = self.both(after, PLAN)
        unit = after["units"][0]
        self.assertEqual((unit["native"]["hp"], unit["fatigue"], unit["fate_spent"]), (58, 0, 2))
        self.assertEqual(log["dice"], [[5, 3]])
        after, _ = self.both(after, WAIT)
        for step in (fight.r.step, fight.kernel_bridge.default_step):
            before = copy.deepcopy(after)
            with self.assertRaisesRegex(ValueError, "no Fate point available"):
                step(after, PLAN)
            self.assertEqual(after, before)

    def test_uses_live_constitution_instead_of_a_fixed_heal(self):
        state = self.fixture(constitution=16, tape=([5, 1],))
        after, _ = self.both(state, PLAN)
        self.assertEqual(after["units"][0]["native"]["hp"], 38)

    def test_fate_spend_carries_between_encounters(self):
        state = self.fixture(fate=1, tape=([5, 1],))
        trace, after, initial = fight.combat_log.record(
            state, lambda *_: [PLAN], limit=1, retained=True)
        self.assertIn("spends 1 Fate point (0 left)", fight.prose(trace))
        record = encounter_handoff.export(trace, initial, after, authority="simulation",
                                          encounter="Fate recovery verification")
        opener = self.fixture(fate=1, tape=([5, 5],))
        next_state = encounter_handoff.load(record, opener, authority="simulation")
        self.assertEqual(next_state["units"][0]["fate_spent"], 1)
        self.assertEqual(next_state["units"][0]["native"]["hp"], 30)
        with self.assertRaisesRegex(ValueError, "no Fate point available"):
            fight.kernel_bridge.default_step(next_state, PLAN)

    def test_missing_stock_or_constitution_is_transactional(self):
        for state, reason in ((self.fixture(fate=0), "no Fate point available"),
                              (self.fixture(constitution=None), "missing Constitution for Fate recovery"),
                              (self.fixture(hp=60), "uninjured")):
            with self.subTest(reason=reason):
                for step in (fight.r.step, fight.kernel_bridge.default_step):
                    before = copy.deepcopy(state)
                    with self.assertRaisesRegex(ValueError, reason):
                        step(state, PLAN)
                    self.assertEqual(state, before)
