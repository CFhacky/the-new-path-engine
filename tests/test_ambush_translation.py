"""Ambush uses the weapon-hit margin and the target's own perception facts."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel


PLAN = {"main": "Longsword", "swift": "pass", "target": "Guard"}
WAIT = {"main": "pass", "swift": "pass"}


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class AmbushTranslation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, accuracy=12, *, perceived=(), trained=True, **guard_facts):
        scout, scout_actor = fight.sheet("hobgoblin+tr-ambush" if trained else "hobgoblin", {})
        guard, guard_actor = fight.sheet("hobgoblin", {})
        scout["rules"]["Longsword"]["effects"][0]["accuracy"] = accuracy
        guard["card"].update(hp=100, max_hp=100)
        scout_actor.update(id="Scout", team="a", position=[0, 0, 0])
        guard_actor.update(id="Guard", team="b", position=[5, 0, 0], **guard_facts)
        if perceived is not None:
            guard_actor["perceived"] = list(perceived)
        state = fight.r.start([scout, guard], [scout_actor, guard_actor], 0, scoped=True)
        state["order"] = [0, 1]
        state.update(tape=[[20, 13], [6, 6], [6, 6], [6, 6], [8, 4]] * 2, cursor=0)
        return state

    def both(self, state, plan=PLAN):
        native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(native, fight.r.step(copy.deepcopy(state), plan))
        return native

    @staticmethod
    def strike(log):
        return next(event for event in log["events"] if "damage_dealt" in event)

    def test_saved_margin_breakpoints_and_cap(self):
        for margin, bonus in ((5, 0), (6, 1), (9, 1), (10, 2), (14, 3), (18, 4), (26, 4)):
            with self.subTest(margin=margin):
                state = self.fixture(accuracy=margin + 2)
                after, log = self.both(state)
                hit = self.strike(log)
                self.assertEqual(hit["d20_total"] - hit["target_ac"], margin)
                self.assertEqual(hit.get("ambush_damage", 0), bonus)
                self.assertEqual(hit["damage_dealt"], 5 + bonus)
                self.assertEqual(after["units"][1]["native"]["hp"], 95 - bonus)

    def test_perception_checks_use_the_target_and_actual_attacker(self):
        for facts in ({"perceived": None}, {"perceived": ("Scout",)}, {"known": ["Scout"]},
                      {"senses": {"blindsight": {"range": 10, "source": "fixture"}}},
                      {"trained": False}):
            with self.subTest(facts=facts):
                _, log = self.both(self.fixture(**facts))
                self.assertEqual(self.strike(log)["damage_dealt"], 5)
                self.assertNotIn("ambush_damage", self.strike(log))

    def test_later_declared_ambush_then_observed_hit(self):
        state = self.fixture()
        state, _ = self.both(state, WAIT)
        state, _ = self.both(state, WAIT)
        state, log = self.both(state)
        self.assertEqual(log["round"], 2)
        self.assertEqual(self.strike(log)["ambush_damage"], 2)
        self.assertEqual(state["fixes"]["Guard"]["Scout"], [0, 0, 0])
        state, _ = self.both(state, WAIT)
        after, log = self.both(state)
        self.assertEqual(self.strike(log)["damage_dealt"], 5)
        self.assertEqual(after["units"][1]["native"]["hp"], 88)

    def test_ranged_weapon_damage_and_alert(self):
        state = self.fixture(dodge_override={"value": 10, "label": "ranged test fixture"})
        state["actors"][1]["position"] = [25, 0, 0]
        state["sheets"][0]["rules"]["Shortbow"] = {
            "time": "main",
            "effects": [{"op": "profile", "accuracy": 12, "dice": "1d6",
                         "ranged": True, "max_range": 60}],
        }
        state["sheets"][0]["card"]["policy"].append("Shortbow")
        state["tape"][4] = [6, 4]
        after, log = self.both(state, dict(PLAN, main="Shortbow"))
        hit = self.strike(log)
        self.assertEqual((hit["ambush_damage"], hit["damage_dealt"]), (2, 6))
        self.assertIn("Scout", after["actors"][1]["known"])

    def test_retained_roster_attack_records_margin_and_real_hp(self):
        trace, after, initial = fight.combat_log.record(self.fixture(), lambda *_: [PLAN],
                                                        limit=1, retained=True)
        events = (entry.get("event", {}) for entry in trace["attempts"][0]["events"])
        hit = next(event for event in events if "ambush_damage" in event)
        self.assertEqual((hit["ambush_damage"], hit["raw_damage_before_dr"]), (2, 7))
        self.assertIn("7 damage", fight.prose(trace))
        self.assertEqual(after["units"][1]["native"]["hp"], 93)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])
