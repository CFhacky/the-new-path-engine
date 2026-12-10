"""Play the GURPS single-hit Focus conversions through normal sheets and turns."""

import copy
import os
import unittest

from test_40k_psychic_focus import BC, CAST, NAVIS, OW, RT, fight, kernel, NATIVE
from scripts import abilities, sheets
from scripts.importers import translated


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class GurpsFocus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, name, book, rating, tape, *, will=12, ht=10, gap=30):
        raw = dict(system="gurps4", name="Psyker", reviewed=True, attributes=dict(iq=12, will=will, dx=10, ht=10),
                   hp=60, abilities={"Cast": {"translated_focus": name, "book": book,
                                              "params": {"psy_rating": rating}}})
        overlay = dict(hp=60, ac=15, dr=0, initiative=2, defense=10, bab=5)
        caster = abilities.validate(sheets.compile_sheet(raw, overlay=overlay))
        self.assertTrue(caster["ready"], caster["errors"])
        guard, _ = fight.sheet("hobgoblin", {})
        guard["card"].update(hp=100, max_hp=100, native_attributes={"ht": ht}, dr=8,
                             armour={"points": dict(head=13, arms=9, body=5, legs=11), "table": "40k"})
        actors = [dict(id="Psyker", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[gap, 0, 0])]
        state = fight.r.start([caster, guard], actors, 0, scoped=True)
        state.update(order=[0, 1], tape=[[6, face] for face in tape], cursor=0)
        return state

    def both(self, state):
        result = fight.r.step(copy.deepcopy(state), CAST)
        self.assertEqual(result, fight.kernel_bridge.default_step(copy.deepcopy(state), CAST))
        return result

    def test_singles_read_will_convert_dice_and_only_reduce_worn_dr(self):
        cases = (
            ("Assail", OW, 5, 14, [5], 10, 2, 6, 96),
            ("Bolt of Change", BC, 5, 13, [4, 5, 6], 21, 9, 3, 82),
            ("Force Bolt", BC, 2, 13, [5], 11, 0, 8, 97),
            ("Force Bolt", RT, 2, 12, [5], 11, 0, 8, 97),
        )
        for name, book, rating, target, damage_rolls, raw, pen, dr, hp in cases:
            with self.subTest(name=name, book=book):
                state = self.fixture(name, book, rating, [4, 4, 4] + damage_rolls)
                final, log = self.both(state)
                check = next(e for e in log["events"] if e.get("label") == "Fettered Focus")
                hit = next(e for e in log["events"] if "focus_hit" in e)
                self.assertEqual(check["effective_skill"], target)
                self.assertEqual((hit["focus_hit"], hit["pen"], hit["location"], hit["dr"]), (raw, pen, "body", dr))
                self.assertEqual(final["units"][1]["native"]["hp"], hp)
                self.assertEqual(log["dice"], state["tape"])

    def test_crush_uses_resisted_ability_contest_even_on_a_critical_success(self):
        failed = self.fixture("Crush", OW, 5, [1, 1, 1, 1, 1, 1], ht=16)
        final, log = self.both(failed)
        self.assertEqual(next(e for e in log["events"] if "quick_contest" in e)["result"], "resisted")
        self.assertEqual(final["units"][1]["native"]["hp"], 100)
        success = self.fixture("Crush", OW, 5, [3, 3, 4, 4, 5, 5, 5])
        final, log = self.both(success)
        contest = next(e for e in log["events"] if "quick_contest" in e)
        self.assertEqual((contest["quick_contest"], contest["skill"], contest["resistance"], contest["result"]),
                         ("ht", 13, 10, "overcome"))
        self.assertEqual(final["units"][1]["native"]["hp"], 96)

    def test_seventeen_fails_and_range_barrier_and_move_gate_before_dice(self):
        for name in ("Assail", "Crush"):
            final, log = self.both(self.fixture(name, OW, 5, [5, 6, 6], will=20))
            self.assertFalse(any("focus_hit" in event for event in log["events"]))
            self.assertEqual(final["units"][1]["native"]["hp"], 100)
        for will, critical in ((13, True), (14, False)):
            _, log = self.both(self.fixture("Assail", OW, 5, [5, 6, 6], will=will))
            check = next(e for e in log["events"] if e.get("label") == "Fettered Focus")
            self.assertFalse(check["success"])
            self.assertEqual(check["critical_failure"], critical)
        too_far = self.fixture("Assail", OW, 5, [], gap=198)
        blocked = self.fixture("Crush", OW, 5, [])
        blocked["zones"] = [dict(min=[10, -2, 0], max=[11, 2, 2], tags=["barrier"])]
        moving = self.fixture("Assail", OW, 5, [])
        for state, plan, message in ((too_far, CAST, "range or blocked path"),
                                     (blocked, CAST, "barrier|range or blocked path"),
                                     (moving, dict(CAST, move=[5, 0, 0]), "full.round")):
            for resolve in (fight.r.step, fight.kernel_bridge.default_step):
                before = copy.deepcopy(state)
                with self.assertRaisesRegex(ValueError, message):
                    resolve(state, plan)
                self.assertEqual(state, before)

    def test_barrage_requires_another_gurps_binding(self):
        for name, book in (("Doombolt", BC), ("Breathstealing Barrage", NAVIS)):
            with self.assertRaisesRegex(ValueError, "GURPS Focus barrage"):
                translated.compile_native_focus(name, book=book, psy_rating=5, will=12)

    def test_new_psychic_bolts_keep_their_unsupported_gurps_binding_open(self):
        for name, book in (("Psychic Scream", BC), ("Psychic Scream", RT), ("Psychic Shriek", OW),
                           ("Spontaneous Combustion", OW)):
            with self.assertRaisesRegex(ValueError, "GURPS Focus is open"):
                translated.compile_native_focus(name, book=book, psy_rating=5, will=12)
