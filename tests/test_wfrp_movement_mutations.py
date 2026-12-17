"""Source-qualified WFRP Movement increases drive actual roster displacement."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import fight
import kernel_bridge as bridge
import roster
from importers import codex_recovered_warhammer as wfrp, codex_warhammer_other as creatures, translated
from native_gate import NATIVE, kernel
from test_native_turn import refusal

SOURCES = (
    ("Animalistic Legs", "animalistic-legs", 2),
    ("Fast", "fast", 0),
    ("Long Legs", "long-legs", 1),
)


@unittest.skipUnless(wfrp.available(), "needs the private Codex export")
class WFRPMovementReceipts(unittest.TestCase):
    def test_source_movement_and_fear_are_recorded(self):
        self.assertEqual(creatures.retained_movement("bandit-wfrp"), 4)
        self.assertEqual(creatures.retained_movement("ogre-wfrp"), 6)
        for label, slug, fear in SOURCES:
            with self.subTest(source=label):
                identity = translated.row_key("wfrp_mutation", "WFRP: Tome of Corruption", label)
                self.assertTrue(translated.source_matches(identity))
                report, actor = fight.sheet(f"bandit-wfrp+mutation-{slug}", {})
                fields = report["card"]["noncombat"][label]["fields"]
                self.assertEqual((fields["movement_before"], fields["movement_after"], actor["speed"]), (4, 5, 40))
                self.assertEqual(fields["fear_points"], fear)
                labels = [rule for rule in report["rules"] if wfrp.FEAR_LABEL.match(rule)]
                self.assertEqual(labels, [wfrp.fear_talent(fear)[0]] if fear else [])

    def test_repeated_fast_recomputes_from_the_source_stat(self):
        report, actor = fight.sheet("bandit-wfrp+mutation-fast+mutation-fast", {})
        fields = report["card"]["noncombat"]["Fast (2)"]["fields"]
        self.assertEqual((fields["movement_before"], fields["movement_after"], actor["speed"]), (5, 6, 45))
        _, ogre = fight.sheet("ogre-wfrp+mutation-fast", {})
        self.assertEqual(ogre["speed"], 55)
        for slug in ("long-legs", "animalistic-legs"):
            with self.subTest(slug=slug), self.assertRaisesRegex(SystemExit, "only once"):
                fight.sheet(f"bandit-wfrp+mutation-{slug}+mutation-{slug}", {})

    def test_an_unproved_or_overridden_base_does_not_get_a_guessed_speed(self):
        with self.assertRaisesRegex(SystemExit, "source-pinned WFRP fighter"):
            fight.sheet("hobgoblin+mutation-fast", {})
        report, actor = fight.sheet("bandit-wfrp", {})
        actor["speed"] = 35
        with self.assertRaisesRegex(SystemExit, "cannot reconcile"):
            fight.graft(report, "mutation-fast", actor=actor, base_fighter="bandit-wfrp")
        self.assertEqual(actor["speed"], 35)


@unittest.skipUnless(NATIVE and wfrp.available(), "needs Rust and the private Codex export")
class WFRPDisplacement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def fixture(self, additions="", tape=()):
        state, _ = fight.build(["bandit-wfrp" + additions], ["bandit-wfrp"], 0, gap=100)
        state.update(order=[0, 1], tape=list(tape), cursor=0)
        return state

    def test_each_source_increase_makes_a_previously_illegal_move_possible(self):
        plan = {"move": [35, 0, 0], "main": "pass", "swift": "pass"}
        baseline = self.fixture()
        prior = refusal(roster.step, baseline, plan)
        self.assertTrue(prior[0])
        with bridge.native(self.exe, "replay"):
            self.assertEqual(refusal(bridge.turn, baseline, plan), prior)
        for _label, slug, fear in SOURCES:
            with self.subTest(source=slug):
                state = self.fixture("+mutation-" + slug, [[100, 1]] if fear >= 2 else [])
                reference = roster.step(copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    after, trace = bridge.turn(copy.deepcopy(state), plan)
                self.assertEqual((after, trace), reference)
                self.assertEqual(after["actors"][0]["position"], [35, 0, 0])
                self.assertEqual(next(e["feet"] for e in trace["events"] if "move" in e), 35)

    def test_native_move_uses_the_recomputed_45_foot_cap(self):
        state = self.fixture("+mutation-fast+mutation-fast")
        wait = {"main": "pass", "swift": "pass"}
        with bridge.native(self.exe, "replay"):
            self.assertTrue(refusal(bridge.turn, state, dict(wait, move=[46, 0, 0]))[0])
            after, trace = bridge.turn(state, dict(wait, move=[45, 0, 0]))
        self.assertEqual(after["actors"][0]["position"], [45, 0, 0])
        self.assertEqual(next(e["feet"] for e in trace["events"] if "move" in e), 45)

    def test_compiled_gurps_fighter_uses_its_basic_move_and_existing_roll_scope(self):
        raw = dict(name="Native Runner", system="gurps4", reviewed=True, basic_move=5, hp=10,
                   attributes=dict(ht=10, dx=10, will=10),
                   abilities={"Strike": dict(time="main", effects=[dict(op="profile", accuracy=3, dice="1d6")])})
        overlay = dict(hp=25, ac=11, dr=0, initiative=2, defense=8, bab=2)
        with tempfile.TemporaryDirectory() as tmp:
            src, patch, compiled = [Path(tmp) / n for n in ("NativeSource.json", "Overlay.json", "NativeRunner.json")]
            src.write_text(json.dumps(raw), encoding="utf8")
            patch.write_text(json.dumps(overlay), encoding="utf8")
            saved = fight.characters.compile_files([src], patch)
            self.assertTrue(saved["ready"], saved["errors"])
            compiled.write_text(json.dumps(saved), encoding="utf8")
            name = str(compiled)
            baseline, _ = fight.build([name], ["hobgoblin"], 0, gap=100)
            self.assertEqual(baseline["actors"][0]["speed"], 15)
            plan = dict(move=[18, 0, 0], main="pass", swift="pass")
            for slug in ("fast", "long-legs"):
                gained, _ = fight.build([f"{name}+mutation-{slug}"], ["hobgoblin"], 0, gap=100)
                for state in (baseline, gained):
                    state.update(order=[0, 1], tape=[], cursor=0)
                self.assertTrue(refusal(roster.step, baseline, plan)[0])
                ref = roster.step(copy.deepcopy(gained), plan)
                with bridge.native(self.exe, "replay"):
                    after, log = bridge.turn(gained, plan)
                self.assertEqual((after, log), ref)
                self.assertEqual(after["actors"][0]["position"], [18, 0, 0])
                self.assertEqual(after["sheets"][0]["card"]["basic_move"], 6)
            with self.assertRaisesRegex(SystemExit, "GURPS Unsettling"):
                fight.sheet(f"{name}+mutation-animalistic-legs", {})


if __name__ == "__main__":
    unittest.main()
