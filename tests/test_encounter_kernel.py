"""The live-play resolver (encounter.py, fused_round.py's command line) runs on
the shared roster and the kernel turn (owner ruling, 8 December 2026).

- Without a kernel executable every default entry point fails closed with
  ``kernel_bridge.KernelMissing`` and never runs the Python roster instead.
- With the kernel, turns run on it (non-zero kernel transition counts) and the
  explicit rollback (``python=True``, ``--python``) gives identical results,
  compared with sort_keys.
- The roster turn reproduces fused_round's own round on the dice it consumed.
- Declarations the roster turn lacks are refused with a named
  ``kernel_bridge.Unsupported`` reason on both paths.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import encounter  # noqa: E402
import fused_round as f  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

WEAPON = dict(name="axe", dice="2d6+1", bonus=2, threat_range=19, crit_mult=3)
TURNS = [
    dict(round_number=1, attacker=dict(name="a", bab=11, attack_bonus=4, weapon=WEAPON), targets=["b"]),
    dict(round_number=1, attacker=dict(name="b", bab=6, haste=True), targets=["a", "c"]),
    dict(round_number=2, attacker=dict(name="a", strikes=[
        dict(target="b", iterative_bonus=12, deceptive=-4),
        dict(target="b", iterative_bonus=7, deceptive=-4)]), targets=["b"]),
    dict(round_number=2, attacker=dict(name="c", bab=8, whirlwind=True), targets=["a"]),
    dict(round_number=2, attacker=dict(name="b", bab=6), targets=["c"]),
]
STATE = [
    dict(name="a", hp=120, ac=14, dr=1, defense_value=11, no_head=True),
    dict(name="b", hp=150, max_hp=160, ac=13, defense_skill="Parry", defense_value=12,
         multi_threat_count=2, crippled=["Leg"], incapacitated=True),
    dict(name="c", hp=90, ac=12, defense_value=9, stance="Defensive", stance_defense_delta=2,
         nonlethal=4, no_brain=True),
]


def dumps(x):
    return json.dumps(x, sort_keys=True)


def data(seed, turns=TURNS):
    return dict(seed=seed, state=json.loads(json.dumps(STATE)), turns=turns)


def kernel_at(path):
    return mock.patch.dict(os.environ, {bridge.KERNEL_ENV: str(path)})


class FailsClosed(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, folder, True)
        self.folder = Path(folder)
        for patch in (kernel_at(self.folder / "no-such-kernel"),
                      mock.patch.object(r, "step", side_effect=AssertionError("Python fallback")),
                      mock.patch.object(r.Turn, "run", side_effect=AssertionError("Python fallback"))):
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_entry_point(self):
        missing = lambda: self.assertRaisesRegex(bridge.KernelMissing, "--python")
        with missing():
            encounter.resolve_encounter(data(1))
        with missing():
            encounter.resolve_round(dict(attacker=dict(name="x"), targets=[dict(name="y")]))
        path = self.folder / "input.json"
        path.write_text(json.dumps(data(1)), encoding="utf8")
        out = io.StringIO()
        with missing(), contextlib.redirect_stdout(out):
            encounter.main([str(path)])
        with missing(), contextlib.redirect_stdout(out):
            f.main(["--attacker", "x", "--target", "y", "--seed", "1"])
        self.assertEqual(out.getvalue(), "")


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelDefault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def setUp(self):
        patch = kernel_at(self.exe)
        patch.start()
        self.addCleanup(patch.stop)

    def both(self, payload, **kw):
        with bridge.counting() as seen:
            native = encounter.resolve_encounter(json.loads(json.dumps(payload)), **kw)
        self.assertGreater(sum(seen.values()), 0, "no kernel transitions")
        with bridge.counting() as seen, \
                mock.patch.object(bridge, "turn", side_effect=AssertionError("kernel turn")):
            python = encounter.resolve_encounter(json.loads(json.dumps(payload)), python=True, **kw)
        self.assertEqual(sum(seen.values()), 0)
        self.assertEqual(dumps(native), dumps(python))
        return native

    def test_kernel_default_and_rollback_identical(self):
        outcomes = set()
        for seed in range(12):
            result = self.both(data(seed))
            self.assertEqual(result["offset"], len(TURNS))
            self.assertTrue(result["events"][1]["turn_skipped"])
            self.assertEqual(result["events"][1]["dice"], [])
            for event in result["events"]:
                self.assertEqual(event["roster"]["dice"], event["dice"])
                outcomes.update(s["result"] for s in event["strike_log"])
                outcomes.update(s["crit_table"]["consequence"]["effect"]
                                for s in event["strike_log"] if "crit_table" in s)
        # The scenes reach the contest, the crit table and a lost turn.
        self.assertTrue({"MISS (chassis)", "DEFENDED (GURPS contest)", "HIT — damage dealt"} <= outcomes)
        self.assertIn("wound", outcomes)

    def test_resume_split_on_the_kernel(self):
        whole = self.both(data(17))
        first = self.both(data(17, TURNS[:2]))
        rest = self.both(dict(json.loads(json.dumps(first)), turns=TURNS[2:]))
        self.assertEqual(dumps(whole["events"]), dumps(first["events"] + rest["events"]))
        self.assertEqual(dumps(whole["state"]), dumps(rest["state"]))

    def test_roster_turn_reproduces_fused_round(self):
        """fused_round.resolve_round on the dice the kernel turn consumed gives
        the same strikes and records. The one difference is the stance label:
        Defender.declare_stance writes "Guarded"; the roster declares none."""
        keys = ("target to_hit_mod d20_raw d20_total hit_chassis threatened confirm_raw "
                "confirm_total confirmed_crit defense_rolls defense_target defended dmg_rolls "
                "dr_applied multiplier damage_dealt target_hp_after crit_table fury result").split()
        for seed in range(16):
            actor = dict(name="a", hp=100, incapacitated=seed % 7 == 0)
            target = dict(name="b", hp=400, dr=seed % 4, multi_threat_count=seed % 3,
                          no_head=seed % 2 == 0, defense_value=9 + seed % 5,
                          defense_skill="Parry" if seed % 2 else "Dodge")
            att = dict(name="a", bab=6 + seed % 12, attack_bonus=seed % 9, haste=seed % 5 == 0,
                       weapon=dict(dice="2d6+1", bonus=2, threat_range=17 + seed % 4,
                                   crit_mult=2 + seed % 3))
            if seed % 3 == 0:
                att["strikes"] = [dict(target="b", iterative_bonus=12, deceptive=-4),
                                  dict(target="b", iterative_bonus=7, deceptive=-4)]
            event = self.both(dict(seed=seed, state=[actor, target],
                                   turns=[dict(attacker=att, targets=["b"])]))["events"][0]
            faces = iter(v for _, v in event["dice"])
            with f.using_dice(lambda sides: next(faces)):
                old = f.resolve_round(dict(attacker=att, attacker_state=actor, targets=[target]))
            self.assertIsNone(next(faces, None))
            self.assertEqual([{k: s.get(k) for k in keys} for s in event["strike_log"]],
                             [{k: s.get(k) for k in keys} for s in old["strike_log"]])
            self.assertEqual(event["defenders"], old["defenders"])
            self.assertEqual(event["attacker_state"],
                             dict(old["attacker_state"], stance=None))

    @contextlib.contextmanager
    def routed(self, extra):
        """The default command line runs on the kernel turn; ``--python`` runs
        no kernel transition and never calls the kernel turn."""
        if not extra:
            with bridge.counting() as seen:
                yield
            self.assertGreater(sum(seen.values()), 0, "no kernel transitions")
            return
        with bridge.counting() as seen,                 mock.patch.object(bridge, "turn", side_effect=AssertionError("kernel turn")):
            yield
        self.assertEqual(sum(seen.values()), 0)

    def test_routine_stops_once_the_target_drops(self):
        """The roster ends an iterative routine at the strike that drops the
        struck participant; the remaining iteratives are never rolled. Kernel
        and rollback agree."""
        full = [16, 16, 11, 6, 1]  # bab 16 with haste: the hasted strike, then +16/+11/+6/+1
        stopped = 0
        for seed in range(30):
            event = self.both(dict(seed=seed, state=[dict(name="a", hp=100), dict(name="b", hp=6)],
                                   turns=[dict(attacker=dict(name="a", bab=16, haste=True),
                                               targets=["b"])]))["events"][0]
            log = event["strike_log"]
            mods = [s["to_hit_mod"] for s in log]
            self.assertEqual(mods, full[:len(mods)])
            hp = [s.get("target_hp_after") for s in log]
            drop = next((i for i, v in enumerate(hp) if v is not None and v <= 0), None)
            if drop is None:
                self.assertEqual(len(log), len(full))
                continue
            self.assertEqual(len(log), drop + 1, "strikes after the target dropped")
            self.assertLessEqual(event["defenders"]["b"]["hp"], 0)
            stopped += drop + 1 < len(full)
        self.assertGreater(stopped, 0, "no seed dropped the target mid-routine")

    def test_seed_stream_is_pinned(self):
        """Seeds name the roster stream: sha256("{seed}/{index}")[:6] per turn.
        Seeds recorded before the roster runner do not reproduce (COMBAT.md);
        this pins the current stream so a further change is not silent."""
        self.assertEqual([encounter.scene_seed(5, 0), encounter.scene_seed(5, 1)],
                         [96028789071284, 203251805812082])
        event = self.both(dict(seed=5, state=[dict(name="a"), dict(name="b", hp=200)],
                               turns=[dict(attacker=dict(name="a", bab=11), targets=["b"])]))
        self.assertEqual(event["events"][0]["dice"],
                         [[20, 10], [6, 3], [6, 2], [6, 3], [20, 4], [6, 2], [6, 6], [6, 2],
                          [20, 13], [6, 2], [6, 3], [6, 5]])

    def test_command_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(data(5)), encoding="utf8")
            outs = []
            for extra in ([], ["--python"]):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.routed(extra):
                    self.assertEqual(encounter.main([str(path), *extra]), 0)
                outs.append(json.loads(out.getvalue()))
            self.assertEqual(dumps(outs[0]), dumps(outs[1]))
            self.assertEqual(dumps(outs[0]), dumps(encounter.resolve_encounter(data(5), python=True)))
        rounds = []
        for extra in ([], ["--python"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.routed(extra):
                f.main(["--attacker", "K", "--bab", "16", "--weapon-dice", "1d10", "--weapon-bonus", "8",
                        "--target", "G", "--target-ac", "15", "--target-defense-value", "11",
                        "--target-dr", "1", "--target-hp", "40", "--seed", "3", "--json-output", *extra])
            rounds.append(json.loads(out.getvalue()))
        self.assertEqual(dumps(rounds[0]), dumps(rounds[1]))
        self.assertEqual(rounds[0]["seed"], 3)
        self.assertIsNone(rounds[0]["attacker_state"])
        self.assertEqual(len(rounds[0]["strike_log"]), 4)  # +16/+11/+6/+1
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f.main(["--attacker", "K", "--target", "G", "--seed", "3"])
        self.assertIn("HP AFTER ROUND:", out.getvalue())

    def test_refusals_are_named_on_both_paths(self):
        state = [dict(name="a"), dict(name="b"), dict(name="c")]
        cases = {
            "stance All-Out": dict(attacker=dict(name="a", stance="All-Out"), targets=["b"]),
            "talent Strike to Injure": dict(attacker=dict(name="a", talents=["Strike to Injure"]),
                                            targets=["b"]),
            "ignores_armor": dict(attacker=dict(name="a", weapon=dict(ignores_armor=True)),
                                  targets=["b"]),
            "targeted strikes": dict(attacker=dict(name="a", strikes=[dict(target="b", targeted="vitals")]),
                                     targets=["b"]),
            "several participants": dict(attacker=dict(name="a", whirlwind=True, strikes=[
                dict(target="b"), dict(target="c")]), targets=["b", "c"]),
            "mixed Deceptive": dict(attacker=dict(name="a", strikes=[
                dict(target="b", deceptive=-4), dict(target="b")]), targets=["b"]),
        }
        special = {
            "defense Block": (dict(name="b", defense_skill="Block"), ["b"]),
            "morale": (dict(name="b", is_mob=True, mob_count=4, mob_starting_count=20), ["b"]),
            "is down": (dict(name="b", hp=0), ["b"]),
        }
        payloads = {}
        # A staggered actor (nonlethal equal to hp) gets one standard action on
        # the roster turn; the declared full routine is refused, not a ValueError.
        payloads["a is staggered"] = dict(
            seed=1, state=[dict(name="a", hp=20, nonlethal=20), dict(name="b", hp=50)],
            turns=[dict(attacker=dict(name="a", bab=11), targets=["b"])])
        payloads.update({k: dict(seed=1, state=state, turns=[t]) for k, t in cases.items()})
        for k, (record, targets) in special.items():
            payloads[k] = dict(seed=1, state=[dict(name="a"), record],
                               turns=[dict(attacker=dict(name="a"), targets=targets)])
        for reason, payload in payloads.items():
            for python in (False, True):
                with self.subTest(reason=reason, python=python), bridge.counting() as seen:
                    with self.assertRaisesRegex(bridge.Unsupported, reason):
                        encounter.resolve_encounter(json.loads(json.dumps(payload)), python=python)
                    self.assertEqual(sum(seen.values()), 0)
        # A mob below every threshold still runs (no morale test is due).
        self.both(dict(seed=1, state=[dict(name="a"), dict(name="b", is_mob=True, mob_count=19,
                                                           mob_starting_count=20)],
                       turns=[dict(attacker=dict(name="a"), targets=["b"])]))
        # A staggered participant can still be struck.
        self.both(dict(seed=1, state=[dict(name="a"), dict(name="b", hp=20, nonlethal=20)],
                       turns=[dict(attacker=dict(name="a"), targets=["b"])]))


if __name__ == "__main__":
    unittest.main()
