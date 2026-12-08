"""Shared combat kernel: the same fights resolve identically in Python and Rust.

The attack roll (natural limits, threat), the d20 test used for confirmation,
saves and spell resistance, effect saves (evasion), healing, damage after DR and the multiplier, and typed
damage after resistance are kernel transitions alongside the scheduler,
retained dice, defense choice and contest, critical location and injury
packets. Each test runs the Python reference first; with a Rust toolchain the
same fights then run with every transition answered by the native kernel.
"""

import collections
import contextlib
import copy
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]
import abilities, combat_log as cl, fused_round as f, kernel_bridge as bridge, roster as r  # noqa: E402
from test_control_fixtures import HOB  # noqa: E402

NATIVE = shutil.which("cargo")
SUITES = [
    "test_control_fixtures.Ordinary",
    "test_control_fixtures.Caster",
    "test_control_fixtures.Summon",
    "test_control_fixtures.Interruption",
    "test_control_fixtures.MovementTrigger",
    "test_control_fixtures.Sensing",
    "test_combat_spells",
    "test_sensing",
    "test_hybrid_dodge.Resolution",
    "test_combat_log.Replay",
    "test_pit",
    "test_roster",
    "test_scene",
    "test_arik_abilities_live",
    "test_rilvyr_repertoire_live",
    "test_quicksilver_equipment",
    "test_weapon_disarm",
    "test_qualification_tactics",
    "test_catalog",
]


def kernel():
    root = ROOT / "native"
    subprocess.run(["cargo", "build", "--locked"], cwd=root, check=True)
    return root / "target/debug" / ("new-path-kernel.exe" if os.name == "nt" else "new-path-kernel")


@contextlib.contextmanager
def counted(exe):
    """The native kernel, counting each transition it answers."""
    with bridge.native(exe):
        seen = collections.Counter()
        inner = f._transition_backend.get()

        def spy(op, **values):
            seen[op] += 1
            return inner(op, **values)

        token = f._transition_backend.set(spy)
        try:
            yield seen
        finally:
            f._transition_backend.reset(token)


def duel(seed):
    state = r.start(
        [HOB, copy.deepcopy(HOB)],
        [dict(id="H1", team="a", position=[0, 0, 0]), dict(id="H2", team="b", position=[5, 0, 0])],
        seed, scoped=True,
    )
    logs = []
    while state["winner"] is None and len(logs) < 200:
        state, log = r.step(state, {})
        logs.append(log)
    return logs, state


class Contract(unittest.TestCase):
    def check(self):
        for args, expected in (
            ((10, 5, 15, 19, False, False), (15, True, False)),
            ((19, 0, 25, 19, False, False), (19, False, True)),
            ((19, 0, 25, 19, True, False), (19, False, False)),
            ((20, -10, 25, 21, False, True), (10, True, False)),
            ((1, 30, 5, 20, False, True), (31, False, False)),
            ((20, -10, 25, 20, False, False), (10, False, True)),
        ):
            self.assertEqual(f.attack_roll(*args), expected, args)
        for args, expected in (
            ((20, 5, 30, True), True), ((20, 5, 30, False), False), ((1, 40, 10, True), False),
            ((1, 40, 10, False), True), ((10, 15, 15, False), True), ((10, 14, 15, True), False),
        ):
            self.assertEqual(f.d20_success(*args), expected, args)
        for args, expected in (((10, 3), 7), ((2, 5), 0), ((10, "immune"), 0), ((0, 0), 0)):
            self.assertEqual(f.typed_damage(*args), expected, args)
        for args, expected in (
            ((10, 3, False, 2), (3, 7, 14)), ((2, 5, False, 3), (2, 0, 0)),
            ((10, 3, True, 2), (0, 10, 20)), ((7, 0, False, 1), (0, 7, 7)),
        ):
            self.assertEqual(f.armor_damage(*args), expected, args)
        # Action economy: swift and reaction windows, the move/main trade.
        for args, expected in (
            (("swift", False, True, False, False, 1), "swift unavailable"),
            (("swift", False, True, True, False, 0), None),
            (("hurt", True, False, False, True, 0), None),
            (("hurt", False, False, True, True, 1), "swift debt"),
            (("miss", False, False, True, False, 0), "no reactions"),
            (("before", False, True, False, False, 1), "own swift spent"),
            (("before", False, True, True, False, 1), None),
            (("main", False, True, False, False, 0), None),
        ):
            self.assertEqual(abilities.action_window_blocker(*args), expected, args)
        for args, expected in (
            (("swift", False, True, True, False, 1), (False, False, 1)),
            (("hurt", False, True, True, False, 1), (False, False, 0)),
            (("hurt", False, False, True, False, 1), (True, True, 0)),
            (("hurt", False, False, True, False, 2), (True, False, 1)),
            (("hurt", True, False, True, False, 0), (True, False, 0)),
        ):
            self.assertEqual(abilities.spend_window(*args), expected, args)
        for args, expected in (
            (("move", False, False, False), (True, False)),
            (("move", False, True, False), (True, True)),
            (("main", False, True, False), (True, True)),
            (("move", True, False, False), (True, True)),
        ):
            self.assertEqual(abilities.pay_action(*args), expected, args)
        for args, message in (
            (("move", False, True, True), "transition actions unavailable"),
            (("main", False, False, True), "main already spent"),
            (("move", True, True, False), "staggered: equipment action unavailable"),
            (("free", False, False, False), "unsupported transition action"),
        ):
            with self.assertRaisesRegex(ValueError, message):
                abilities.pay_action(*args)
        with self.assertRaisesRegex(ValueError, "no reactions"):
            abilities.spend_window("hurt", False, False, True, False, 0)
        # Upkeep and expiry.
        mods = [dict(until="start", expiry=3), dict(until="start", expiry=4),
                dict(until="end", expiry=1), dict(until="encounter", expiry=0)]
        self.assertEqual(abilities.expiry_mask("start", 3, mods), [False, True, True, True])
        self.assertEqual(abilities.expiry_mask("end", 3, mods), [True, True, False, True])
        self.assertEqual(abilities.mod_expiry(4, 2, "end", True), 5)
        self.assertEqual(abilities.mod_expiry(4, 2, "end", False), 6)
        self.assertEqual(abilities.mod_expiry(4, 1, "start", True), 5)
        self.assertEqual(
            abilities.turn_upkeep(2, True, [[0, 3, "turn", 0], [1, 5, "day", 2], [4, 5, "manual", 3]]),
            dict(turns=3, swift=False, swift_debt=False, pools=[3, 3, 5]))
        self.assertEqual(abilities.turn_upkeep(0, False, [])["swift"], True)
        self.assertEqual(
            abilities.round_upkeep(2, 1, 7, 10, 5, [[0, 2, "round"], [0, 2, "turn"]]),
            dict(reactions=2, opportunity_left=1, restored=3, pools=[2, 0]))
        self.assertEqual(abilities.round_upkeep(1, 1, 10, 10, 5, [])["restored"], 0)
        # Effect dispatch: save outcome, halving, healing and pool restoration.
        for args, expected in (
            ((True, False, False, False, False), "negated"),
            ((True, True, True, True, False), "evaded"),
            ((False, True, True, False, True), "half"),
            ((False, True, True, True, False), "full"),
            ((True, True, False, True, True), "half"),
            ((False, False, False, False, False), "full"),
        ):
            self.assertEqual(abilities.save_outcome(*args), expected, args)
        self.assertEqual(abilities.halve(7, True), 3)
        self.assertEqual(abilities.halve(7, False), 7)
        self.assertEqual(abilities.heal_amount(5, 10, 8), (10, None))
        self.assertEqual(abilities.heal_amount(5, 10, 8, 3), (8, 0))
        self.assertEqual(abilities.heal_amount(5, 10, 2, 9), (7, 7))
        self.assertEqual(abilities.restore_amount(2, 5, 9), 5)
        self.assertEqual(abilities.restore_amount(2, 5, 1), 3)
        # Reaction dispatch.
        entries = [["a", None], ["b", "range"], ["c", None]]
        self.assertEqual(abilities.window_choices("main", entries),
                         (["a", "c"], {"b": "range"}, None))
        self.assertEqual(abilities.window_choices("main", entries, "b")[2],
                         "illegal main action b (range)")
        self.assertEqual(abilities.window_choices("hurt", entries, "z")[2],
                         "illegal hurt action z (unavailable)")
        self.assertIsNone(abilities.window_choices("hurt", entries, "c")[2])
        self.assertEqual(abilities.hurt_split([["x", True], ["y", False], ["z", True]]),
                         ("y", ["x", "z"]))
        self.assertEqual(abilities.hurt_split([["x", True]]), (None, ["x"]))

    def test_reference(self):
        self.check()

    @unittest.skipUnless(NATIVE, "Rust unavailable")
    def test_native(self):
        with bridge.native(kernel()):
            self.check()
            for op, values in (
                ("typed_damage", dict(raw=-1, resistance=0, immune=False)),
                ("armor_damage", dict(raw=5, dr=0, ignores_armor=False, multiplier=0)),
            ):
                with self.assertRaises(ValueError):
                    bridge._transition(op, **values)
        self.assertIsNone(f._transition_backend.get())


@unittest.skipUnless(NATIVE, "Rust unavailable")
class FullCombat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_ordinary_duels_match_event_for_event(self):
        reference = [duel(seed) for seed in range(12)]
        with counted(self.exe) as seen:
            native = [duel(seed) for seed in range(12)]
        for seed, (a, b) in enumerate(zip(reference, native)):
            self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True), seed)
            self.assertIsNotNone(b[1]["winner"])
        for op in ("attack_roll", "armor_damage", "gate", "contest", "injury_packet"):
            self.assertGreater(seen[op], 0, op)

    def test_committed_traces_replay_on_the_kernel(self):
        for name in cl.SAMPLES:
            trace = json.loads((ROOT / "migration" / "combat_log" / f"{name}.trace.json")
                               .read_text(encoding="utf8"))
            build = cl.BUILDERS[trace["setup"]["fixture"]]
            with self.subTest(trace=name), counted(self.exe) as seen:
                result = cl.replay(trace, build(trace["setup"]), step=cl.r.step)
                self.assertFalse(result["diverged"], result)
                self.assertGreater(seen["attack_roll"], 0)

    def test_combat_suites_pass_on_the_kernel(self):
        suite = unittest.defaultTestLoader.loadTestsFromNames(SUITES)
        stream = open(os.devnull, "w")
        with counted(self.exe) as seen:
            result = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
        stream.close()
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)
        self.assertGreaterEqual(result.testsRun, 330)
        for op in ("attack_roll", "d20_check", "armor_damage", "typed_damage", "select",
                   "contest", "location", "injury_packet", "action_window", "spend_window",
                   "pay_action", "power_attack", "disarm_contest", "commit_ability", "expire",
                   "mod_expiry", "turn_upkeep", "round_upkeep", "save_outcome", "halve",
                   "heal", "restore", "window_choices", "hurt_split"):
            self.assertGreater(seen[op], 0, op)


if __name__ == "__main__":
    unittest.main()
