"""Narrow kernel-turn refusals ported to the reference, and those kept.

Ported: native defender flags (critical_immune, all_out, the location
traits, is_mob and leader_down as pass-through) when they are booleans, card
traits, senses that sensing.validate_senses accepts, and energy cones
(roster.Turn.cone_effect and the eligibility check for a co-located aim).
Each replays ``roster.step`` on the kernel with the reference's dice retained.

Kept: a non-boolean native flag, negative nonlethal damage, a cone on an
effect other than energy, and senses the reference would not compile.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import combat_log as cl, combat_spells, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_characters import card  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402


def dumps(x):
    return json.dumps(x, sort_keys=True)


def setup(seed, **extra):
    return {**dict(fixture="pit", mode="measured", school="default", gap=5, seed=seed, adaptive=True,
                   trace=True), **extra}


@unittest.skipUnless(NATIVE, "native kernel not built")
class KernelNarrow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.sheets = pit.prepare("measured", "default")

    def replay(self, start, plans):
        """Python steps ``plans`` from ``start``; the kernel replays them on its dice."""
        python, dice = copy.deepcopy(start), []
        for plan in plans:
            python, log = r.step(python, plan)
            dice += log["dice"]
        taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
        native, kernel_logs = copy.deepcopy(taped), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                native, log = bridge.turn(native, plan)
                kernel_logs.append(log)
        reference, reference_logs = copy.deepcopy(taped), []
        for plan in plans:
            reference, log = r.step(reference, plan)
            reference_logs.append(log)
        self.assertEqual(dumps(reference_logs), dumps(kernel_logs))
        self.assertEqual(dumps(reference), dumps(native))
        return reference_logs, reference

    def replays(self, trace, state):
        with bridge.native(self.exe, "replay"):
            result = cl.replay(trace, state, step=bridge.turn)
        self.assertFalse(result["diverged"], result)
        return result

    # ------------------------------------------------------------ defender flags

    def cleave_state(self, seed):
        """test_qualification_tactics.cleave_fixture: critical-immune victims, All-Out."""
        cards = copy.deepcopy(self.sheets)
        actors = pit.actors(cards, 5)
        victim = cards[1]
        victim["card"].update(ac=1, dr=0, hp=1, max_hp=1, policy=[], traits={"critical_immune": True})
        actors[1]["position"] = [5, 0, 0]
        for name, pos in [("second", [0, 5, 0]), ("third", [-5, 0, 0])]:
            extra = copy.deepcopy(victim)
            cards.append(extra)
            actors.append(dict(actors[1], id=name, position=pos))
        state = r.start(cards, actors, seed, True)
        state["order"] = [0, 1, 2, 3]
        for u in state["units"][1:]:
            u["native"]["all_out"] = True
        return state

    def test_critical_immune_all_out_cleave_chain(self):
        plan = dict(target="Rilvyr", main="narrow routine", swift="pass", power_attack=2)
        for seed in range(6):
            with self.subTest(seed=seed):
                state = self.cleave_state(seed)
                self.assertTrue(state["units"][1]["native"]["critical_immune"])
                logs, after = self.replay(state, [plan])
                text = json.dumps(logs)
                self.assertIn("Rilvyr is All-Out this round \\u2014 no active defenses.", text)
                self.assertNotIn('"threatened": true', text)
                self.assertNotIn("crit_table", text)
                # The flags are written back unchanged.
                self.assertTrue(all(u["native"]["critical_immune"] for u in after["units"][1:]))

    def test_location_and_mob_flags_pass_through(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                options = setup(5000 + seed)
                state = cl.pit_state(options)
                for u in state["units"]:
                    u["native"].update(no_head=True, no_neck=True, no_brain=True, is_mob=True, leader_down=True)
                trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 8, {}), setup=options, step=cl.r.step)
                self.replays(trace, state)

    def inspection(self, change):
        # At 30 feet with an open first turn, revision-2 Arik spends the
        # swift action on Insightful Manipulator before closing.
        options = setup(5001, gap=30, revision=2)
        state = cl.pit_state(options)
        change(state)
        planner = cl.pit_planner("measured", 40, {0: [{}], 2: [{}]})
        trace, _, _ = cl.record(copy.deepcopy(state), planner, setup=options, step=cl.r.step)
        self.replays(trace, state)
        return [e["event"] for a in trace["attempts"] for e in a["events"] if "event" in e]

    def test_native_critical_immunity_is_assessed_and_withholds_stun(self):
        def native(state):
            state["units"][1]["native"]["critical_immune"] = True

        events = self.inspection(native)
        assessed = [e for e in events if "assessed" in e]
        self.assertTrue(assessed)
        self.assertTrue(assessed[0]["knowledge"]["critical"])
        self.assertTrue([e for e in events if e.get("reason") == "known immunity on this target"])
        self.assertFalse(any(e.get("ability") == "Stunning Fist" for e in events))

    # ------------------------------------------------------------ senses

    def test_published_and_sourced_senses(self):
        senses = [
            {"blindsight": {"range": 30}},
            {"tremorsense": {"range": 60, "source": "x", "hearing": False}},
            {"echo": {"range": 30, "source": "x", "determines": "presence"}},
            {"echo": {"range": 30.5, "source": "x", "determines": "direction", "line_of_effect": True}},
        ]
        for spec in senses:
            with self.subTest(senses=spec):
                options = setup(5002)
                state = cl.pit_state(options)
                state["sheets"][0]["card"]["senses"] = spec
                trace, _, _ = cl.record(copy.deepcopy(state), cl.pit_planner("measured", 6, {}), setup=options, step=cl.r.step)
                self.replays(trace, state)
                self.assertIn("activity", json.dumps(trace))

    # ------------------------------------------------------------ cones

    def cone_state(self, name, entries, seed=15):
        _, _, _, length = combat_spells.CONES[name]
        caster = card(
            "Caster", hp=300, pools={"slot": {"max": 1}},
            abilities={"Cast": dict(transcription=name, params=dict(
                level=30, spell_level=1, concentration=15, cost={"slot": 1}, dc=18))},
        )
        self.assertTrue(caster["ready"], caster["errors"])
        actors = [dict(id="Caster", team="a", position=[0, 0, 0])]
        reports = [caster]
        for actor, team, pos, save, sr, extra in entries:
            reports.append(card(actor, hp=300, saves={"ref": save}, sr=sr, **extra))
            actors.append(dict(id=actor, team=team, position=pos))
        state = r.start(reports, actors, seed, scoped=True)
        state["order"] = list(range(len(actors)))
        return state

    def test_cones_roll_once_then_check_every_creature(self):
        # tests/test_combat_spells.py without the wall the kernel refuses, in
        # rosters of four: Blocked is then inside the cone, allies are hit,
        # and the 45-degree edge pins the float comparison.
        for name, (kind, _, cap, length) in combat_spells.CONES.items():
            groups = [
                ([("Ally", "a", [5, 1, 0], 30, 0, {}), ("Resistant", "b", [5, -1, 0], -30, 100, {})],
                 ["Aim", "Ally", "Resistant"]),
                ([("Behind", "b", [-5, 0, 0], -30, 0, {}), ("Far", "b", [length + 1, 0, 0], -30, 0, {})],
                 ["Aim"]),
                ([("Blocked", "b", [8, 5, 0], -30, 0, {}), ("Edge", "b", [5, 5, 0], -30, 0, {})], None),
                ([("Edge2", "b", [5.0, -5.0, 0.0], -30, 0, {}),
                  ("Immune", "b", [6, 0, 0], -30, 0, {"effect_immunities": [kind]})], None),
            ]
            for extra, expected in groups:
                for seed in range(3):
                    with self.subTest(spell=name, group=[x[0] for x in extra], seed=seed):
                        entries = [("Aim", "b", [5, 0, 0], -30, 0, {})] + extra
                        logs, _ = self.replay(self.cone_state(name, entries, seed), [dict(main="Cast", target="Aim")])
                        events = logs[0]["events"]
                        cone = next(e for e in events if "cone" in e)
                        self.assertGreaterEqual(cone["damage_roll"], cap)
                        if expected:
                            self.assertEqual(cone["targets"], expected)
                        names = [x[0] for x in extra]
                        if "Blocked" in names:
                            self.assertIn("Blocked", cone["targets"])
                        if "Immune" in names:
                            self.assertIn("Immune", cone["targets"])
                            self.assertTrue(any(e.get("immune") == kind for e in events))

    def test_cone_from_fractional_positions(self):
        name = next(iter(combat_spells.CONES))
        entries = [
            ("Aim", "b", [3.3, 0.1, 0], -30, 0, {}),
            ("Near", "b", [2.2, 2.3, 0.7], -30, 0, {}),
            ("Wide", "b", [0.1, 4.9, 0], -30, 0, {}),
        ]
        state = self.cone_state(name, entries)
        state["actors"][0]["position"] = [0.1, 0.2, 0.0]
        self.replay(state, [dict(main="Cast", target="Aim")])

    def test_cone_requires_a_nonzero_direction(self):
        name = next(iter(combat_spells.CONES))
        state = self.cone_state(name, [("Aim", "b", [0.0, 0, 0], -30, 0, {})])
        state.update(tape=[], cursor=0)
        plan = dict(main="Cast", target="Aim")
        with self.assertRaises(ValueError) as python:
            r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe), self.assertRaises(ValueError) as native:
            bridge.turn(copy.deepcopy(state), plan)
        self.assertIn("cone requires a nonzero direction", str(python.exception))
        self.assertEqual(str(python.exception), str(native.exception))
        self.assertNotIsInstance(native.exception, bridge.Unsupported)

    # ------------------------------------------------------------ kept refusals

    def refused(self, state, why, plan=None):
        state = dict(copy.deepcopy(state), tape=[], cursor=0)
        with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, plan or {})
        self.assertEqual(str(caught.exception), why)

    def test_kept_refusals(self):
        base = cl.pit_state(setup(5000))
        for flag in ("all_out", "critical_immune", "no_head", "is_mob", "leader_down"):
            for value in (1, "yes", None):
                with self.subTest(flag=flag, value=value):
                    state = copy.deepcopy(base)
                    state["units"][1]["native"][flag] = value
                    self.refused(state, f"defender {flag}")
        state = copy.deepcopy(base)
        state["units"][1]["native"]["nonlethal"] = -1
        self.refused(state, "nonlethal damage")
        for traits in ({"critical_immune": 1}, {"winged": True}, []):
            with self.subTest(traits=traits):
                state = copy.deepcopy(base)
                state["sheets"][1]["card"]["traits"] = traits
                self.refused(state, "native traits")
        for senses in ({"scent": {"range": -1}}, {"scent": {"range": True}}, {"scent": {"range": 5, "x": 1}},
                       {"echo": {"range": 5, "determines": "presence"}},
                       {"echo": {"range": 5, "source": " ", "determines": "presence"}},
                       {"echo": {"range": 5, "source": "x", "determines": "smell"}},
                       {"echo": {"range": 5, "source": "x", "determines": "sight", "hearing": True}}, []):
            with self.subTest(senses=senses):
                state = copy.deepcopy(base)
                state["sheets"][0]["card"]["senses"] = senses
                self.refused(state, "card senses")
        state = copy.deepcopy(base)
        state["sheets"][1]["card"]["touch"] = "10"
        self.refused(state, "touch AC")


if __name__ == "__main__":
    unittest.main()
