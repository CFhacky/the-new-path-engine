"""Test sourced 3.5e armour and spell activation through retained encounters."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from test_characters import card


CAST = {"main": "Cast", "swift": "pass", "target": "Guard"}


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class ArmourSpellFailure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, armour, tape, *, spell="Magic Missile", caster_class="wizard", **overrides):
        params = dict(level=1, spell_level=1, concentration=4, cost={"slot": 1})
        if caster_class is not None:
            params["caster_class"] = caster_class
        params.update(overrides)
        caster = card("Caster", hp=60, ac=12, touch=12, armor_bonus=0, armor_check_penalty=0,
                      attributes={"dex": 14}, pools={"slot": {"max": 1}},
                      abilities={"Cast": {"transcription": spell, "params": params}})
        self.assertTrue(caster["ready"], caster["errors"])
        fight.graft(caster, "tr-" + armour)
        guard, _ = fight.sheet("hobgoblin", {})
        people = [dict(id="Caster", team="a", position=[0, 0, 0], living=True),
                  dict(id="Guard", team="b", position=[30, 0, 0])]
        state = fight.r.start([caster, guard], people, 0, scoped=True)
        state["units"][0]["native"]["hp"] = 50
        state.update(order=[0, 1], tape=tape, cursor=0)
        return state

    def both(self, state):
        result = fight.kernel_bridge.default_step(copy.deepcopy(state), CAST)
        self.assertEqual(result, fight.r.step(copy.deepcopy(state), CAST))
        return result

    def test_thresholds_spend_the_action_and_slot_even_when_ruined(self):
        for armour, chance in (("talax-hide-armour", 15), ("holo-armour", 10)):
            for roll, failed in ((chance, True), (chance + 1, False)):
                with self.subTest(armour=armour, roll=roll):
                    tape = [[100, roll]] if failed else [[100, roll], [20, 10], [4, 2]]
                    state = self.fixture(armour, tape)
                    final, log = self.both(state)
                    event = next(e for e in log["events"] if "spell_failure" in e)
                    self.assertEqual((event["chance"], event["roll"], event["failed"]),
                                     (chance, roll, failed))
                    self.assertEqual(log["dice"], tape)
                    self.assertEqual(final["units"][0]["left"]["slot"], 0)
                    self.assertEqual(final["index"], 1)
                    self.assertEqual(final["units"][1]["native"]["hp"], 6 if failed else 3)

    def test_no_roll_without_somatic_component_or_for_exempt_casting(self):
        for name, caster_class, dice, hp, extras in (
            ("Magic Missile", None, [[20, 10], [4, 2]], 50, {}),
            ("Cure Light Wounds", "cleric", [[8, 4]], 55, {}),
            ("Cure Light Wounds", "bard", [[8, 4]], 55, {}),
            ("Darkness", "wizard", [], 50, {"activation": "spell", "spell_level": 2}),
        ):
            with self.subTest(name=name, caster_class=caster_class):
                state = self.fixture("talax-hide-armour", dice, spell=name,
                                     caster_class=caster_class, **extras)
                final, log = self.both(state)
                self.assertEqual(log["dice"], dice)
                self.assertFalse(any("spell_failure" in e for e in log["events"]))
                self.assertEqual(final["units"][0]["left"]["slot"], 0)
                self.assertEqual(final["units"][0]["native"]["hp"], hp)
                if name == "Darkness":
                    casting = state["actors"][0]["spells"]["Cast"]["armor_casting"]
                    self.assertFalse(casting["somatic"])
                    self.assertEqual(casting["tradition"], "arcane")
                    self.assertTrue(final["zones"])

    def test_bard_medium_armour_and_zero_failure_armour(self):
        state = self.fixture("cameleoline-combat-armour", [[100, 25]],
                             spell="Cure Light Wounds", caster_class="bard")
        final, log = self.both(state)
        self.assertTrue(next(e["failed"] for e in log["events"] if "spell_failure" in e))
        self.assertEqual(final["units"][0]["native"]["hp"], 50)
        state = self.fixture("mecronid-armour", [[20, 10], [4, 2]])
        final, log = self.both(state)
        self.assertEqual(state["sheets"][0]["card"]["armor_spell_failure"], 0)
        self.assertEqual(final["units"][1]["native"]["hp"], 3)
        self.assertEqual(log["dice"], [[20, 10], [4, 2]])

    def test_retained_failed_cast_replays_without_spell_effect(self):
        state = self.fixture("talax-hide-armour", [[100, 15]])
        trace, final, initial = fight.combat_log.record(state, lambda *_: [CAST],
                                                        limit=1, retained=True)
        events = [entry["event"] for entry in trace["attempts"][0]["events"] if "event" in entry]
        paid = next(i for i, e in enumerate(events) if e.get("ability") == "Cast")
        failed = next(i for i, e in enumerate(events) if e.get("spell_failure") == "Cast")
        self.assertLess(paid, failed)
        self.assertEqual(final["units"][0]["left"]["slot"], 0)
        self.assertEqual(final["units"][1]["native"]["hp"], 6)
        self.assertIn("roll 15 against 15% (spell lost)", fight.prose(trace))
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])
