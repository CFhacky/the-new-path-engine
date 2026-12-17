"""Exercise the sourced ammunition on a normal bow and one-arrow budget."""

import copy
import os
import unittest

from test_40k_psychic_focus import NATIVE, fight, kernel
from test_characters import card
from scripts import encounter_handoff
from scripts.importers import translated


BOOK = "Treasures of Avernus (5e, 3pp)"
SHOT = dict(main="Shot", swift="pass", target="Target")
WAIT = dict(main="pass", swift="pass")
OPENING = [[20, 11], [6, 3], [6, 3], [6, 3], [8, 5]]
WAILING = "Arrow of Hellish Wailing"


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class InfernalArrows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, name, tape, *, bow_enhancement=1, target_ac=10):
        key = translated.row_key("dnd5e_item", BOOK, name)
        source = dict(name=f"{BOOK}, {name}", sha256=translated.table()[key][1]["sha256"][0])
        archer = card("Archer", hp=45, saves={"fort": 0, "ref": 0, "will": 0},
                      initial_form="bow", forms={"bow": {"item": "Longbow"}},
                      pools={"arrow": dict(max=1, reset="manual", reset_source=source)}, abilities={"Shot": {
                          "translated_ammunition": name, "book": BOOK,
                          "params": dict(form="bow", bow="longbow", attack=11, damage_bonus=0,
                                         bow_enhancement=bow_enhancement, pool="arrow"),
                      }})
        self.assertTrue(archer["ready"], archer["errors"])
        bystanders = [card(name, hp=100, ac=target_ac if name == "Target" else 10, defense=0, dodge=0,
                           saves={"fort": fort, "ref": 0, "will": 0})
                      for name, fort in (("Target", 0), ("Ally", 15), ("Far", 0))]
        actors = [dict(id=name, team=team, position=[distance, 0, 0]) for name, team, distance in
                  (("Archer", "a", 0), ("Target", "b", 30), ("Ally", "a", 40), ("Far", "b", 45))]
        state = fight.r.start([archer, *bystanders], actors, 0, scoped=True)
        state.update(order=[0, 1, 2, 3], tape=tape, cursor=0)
        return state

    def both(self, state, plan=SHOT):
        result = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(result, fight.r.step(copy.deepcopy(state), plan))
        return result

    def test_hellfire_applies_2d8_and_only_the_greater_enhancement(self):
        for bow_bonus, attack, base_damage in ((1, 12, 6), (3, 14, 8)):
            with self.subTest(bow_bonus=bow_bonus):
                tape = OPENING + [[8, 5], [8, 8]]
                state = self.fixture("Arrow of Hellfire", tape, bow_enhancement=bow_bonus)
                after, log = self.both(state)
                strike = next(e for e in log["events"] if "damage_dealt" in e)
                self.assertEqual((strike["to_hit_mod"], strike["raw_damage_before_dr"]), (attack, base_damage))
                self.assertEqual(strike["riders"], [dict(kind="fire", raw=13, applied=13)])
                self.assertEqual(after["units"][1]["native"]["hp"], 100 - base_damage - 13)
                self.assertEqual(after["units"][0]["left"]["arrow"], 0)
                self.assertEqual(log["dice"], tape)

    def test_detonation_direct_hit_and_shared_burst_resolve_all_creatures_in_range(self):
        tape = OPENING + [[8, 5], [8, 8], [8, 8], [8, 8], [8, 7], [20, 8], [20, 14]]
        state = self.fixture("Arrow of Detonation", tape)
        after, log = self.both(state)
        strike = next(e for e in log["events"] if "damage_dealt" in e)
        self.assertEqual(strike["riders"], [dict(kind="sonic", raw=21, applied=21)])
        self.assertEqual(strike["damage_dealt"], 28)
        self.assertEqual([e["dc"] for e in log["events"] if e.get("save") == "fort"], [15, 15])
        self.assertEqual([x["native"]["hp"] for x in after["units"]], [45, 57, 93, 100])
        self.assertEqual(after["units"][0]["left"]["arrow"], 0)
        self.assertEqual(log["dice"], tape)
        saved, settled, initial = fight.combat_log.record(state, lambda *_: [SHOT], limit=1, retained=True)
        self.assertFalse(fight.combat_log.replay(saved, initial)["diverged"])
        handoff = encounter_handoff.export(saved, initial, settled, authority="simulation", encounter="Detonation")
        resumed = encounter_handoff.load(handoff, self.fixture("Arrow of Detonation", []), authority="simulation")
        self.assertEqual(resumed["units"][0]["left"]["arrow"], 0)

    def test_miss_spends_the_arrow_without_rolling_the_payload(self):
        for name in ("Arrow of Hellfire", "Arrow of Detonation", WAILING):
            with self.subTest(name=name):
                state = self.fixture(name, [[20, 11]], target_ac=50)
                after, log = self.both(state)
                self.assertEqual(log["dice"], [[20, 11]])
                self.assertEqual([x["native"]["hp"] for x in after["units"]], [45, 100, 100, 100])
                self.assertEqual(after["units"][0]["left"]["arrow"], 0)
                for _ in range(3):
                    after, _ = self.both(after, WAIT)
                for resolve in (fight.r.step, fight.kernel_bridge.default_step):
                    with self.assertRaisesRegex(ValueError, "illegal main action Shot"):
                        resolve(copy.deepcopy(after), SHOT)

    def test_wailing_uses_individual_saves_and_individual_expiry(self):
        tape = OPENING + [[20, 8], [20, 14], [20, 15], [6, 3], [6, 3], [6, 3], [6, 4]]
        state = self.fixture(WAILING, tape, bow_enhancement=2)
        state["actors"][1]["speed"] = 30
        after, log = self.both(state)
        saves = [e for e in log["events"] if e.get("save") == "will"]
        self.assertEqual([(e["actor"], e["dc"], e["roll"]) for e in saves], [(1, 15, 8), (2, 15, 14)])
        strikes = [e for e in log["events"] if "damage_dealt" in e]
        self.assertEqual([(e["to_hit_mod"], e["damage_dealt"]) for e in strikes], [(13, 7)])
        self.assertEqual(after["units"][0]["left"]["arrow"], 0)
        self.assertEqual([e["frightened"] for e in log["events"] if "frightened" in e], [1, 2])
        self.assertEqual([self.fear_sources(after, j) for j in range(4)], [[], [0], [0], []])

        routes = (dict(move=[25, 0, 0]), dict(path=[[30, 5, 0], [25, 5, 0]]))
        for route in routes:
            for resolve in (fight.r.step, fight.kernel_bridge.default_step):
                with self.assertRaisesRegex(ValueError, "frightened creature cannot move closer"):
                    resolve(copy.deepcopy(after), dict(WAIT, **route))
        reply = dict(time="main", effects=[dict(op="profile", accuracy=14, dice="1d6")])
        fight._add_rule(after["sheets"][1], "Reply", reply, {})
        away = dict(main="Reply", swift="pass", target="Ally", move=[35, 0, 0])
        after, log = self.both(after, away)
        self.assertEqual(after["actors"][1]["position"], [35, 0, 0])
        self.assertEqual(next(e["to_hit_mod"] for e in log["events"] if "to_hit_mod" in e), 12)
        self.assertEqual([self.fear_sources(after, j) for j in (1, 2)], [[], [0]])
        after, _ = self.both(after, WAIT)
        self.assertEqual([self.fear_sources(after, j) for j in (1, 2)], [[], []])

    def test_wailing_observes_fear_immunity_and_saved_bystanders(self):
        state = self.fixture(WAILING, OPENING + [[20, 15]])
        state["sheets"][1]["card"]["effect_immunities"] = ["fear"]
        after, log = self.both(state)
        self.assertIn({"actor": 1, "immune": "fear"}, log["events"])
        self.assertEqual([e["actor"] for e in log["events"] if e.get("save") == "will"], [2])
        self.assertEqual([self.fear_sources(after, j) for j in range(4)], [[], [], [], []])

    def test_wailing_caster_in_radius_expires_at_its_next_end(self):
        state = self.fixture(WAILING, OPENING + [[20, 19], [20, 3], [20, 19]])
        state["actors"][0]["position"] = [20, 0, 0]
        after, log = self.both(state)
        self.assertIn({"actor": 0, "frightened": 0, "expires_at_own_turn_end": 2}, log["events"])
        self.assertEqual(self.fear_sources(after, 0), [0])
        for _ in range(3):
            after, _ = self.both(after, WAIT)
            self.assertEqual(self.fear_sources(after, 0), [0])
        after, _ = self.both(after, WAIT)
        self.assertFalse(self.fear_sources(after, 0))

    def test_wailing_reaches_a_bystander_when_the_hit_ends_the_fight(self):
        state = self.fixture(WAILING, OPENING + [[20, 14]])
        state["units"][1]["native"].update(hp=2, critical_immune=True)
        state["units"][3]["native"]["hp"] = -15
        after, log = self.both(state)
        self.assertEqual(after["winner"], "a")
        self.assertEqual([e["actor"] for e in log["events"] if e.get("save") == "will"], [2])
        self.assertEqual(self.fear_sources(after, 2), [0])

    def fear_sources(self, state, target):
        return [m["value"] for m in state["units"][target]["mods"] if m["stat"] == "frightened_source"]
