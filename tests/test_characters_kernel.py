"""The two-actor loop of ``characters.py`` (start, step, run) on the roster
and the kernel turn (owner ruling, 8 December 2026).

- ``start`` builds a two-actor roster with ``roster.start``;
- ``run`` and ``step`` run every turn on the kernel turn by default: kernel
  transitions are counted, the Python roster's turn is never called, and a
  missing kernel fails closed before anything is written;
- ``--python`` (``python=True``) is the explicit rollback to the Python roster
  reference and gives the identical result, byte for byte on the command line;
- duel behaviour the roster lacks (a score goal, a fixed duel distance, a
  duel-resolver checkpoint) is refused with an explicit reason;
- where both resolvers apply (an ordinary melee pair) the roster keeps the
  duel resolver's dice and winners;
- a mutual knockout (both sides down in one turn), which the duel resolver
  gave to the second sheet and the roster records as a draw, is flagged in
  ``run`` (``mutual_knockouts``, ``pending_ruling``) until the owner rules, and
  the kernel and ``--python`` record the same outcome.
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import abilities as a  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from test_characters import card  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
PAIR = [CONTROLS / "hobgoblin-warrior.json", CONTROLS / "dire-rat.json"]
MIXED = [CONTROLS / "hobgoblin-warrior.json", CONTROLS / "evoker.json"]


def dumps(x):
    return json.dumps(x, sort_keys=True)


def reports(paths):
    return [characters.load(p) for p in paths]


def kernel_at(path):
    return mock.patch.dict(os.environ, {bridge.KERNEL_ENV: str(path)})


def no_python_turn():
    """Spies: nothing may run the Python roster's turn in place of the kernel."""
    return (mock.patch.object(r, "step", side_effect=AssertionError("Python fallback")),
            mock.patch.object(r.Turn, "run", side_effect=AssertionError("Python fallback")))


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.folder, True)

    def spy(self):
        for patch in no_python_turn():
            patch.start()
            self.addCleanup(patch.stop)


class FailsClosed(Folder):
    """No kernel executable: run and step raise and write nothing."""

    def setUp(self):
        super().setUp()
        patch = kernel_at(self.folder / "no-such-kernel")
        patch.start()
        self.addCleanup(patch.stop)

    def missing(self):
        return self.assertRaisesRegex(bridge.KernelMissing, "--python")

    def test_run_and_step(self):
        state = characters.start_pair(reports(PAIR), 0, True)  # setup needs no kernel
        self.spy()
        with self.missing():
            characters.run_pair(reports(PAIR), 0, 1, 60)
        with self.missing():
            characters.step_checkpoint(state, {})
        out = self.folder / "out.json"
        with self.missing():
            characters.main(["run", *map(str, PAIR), "--scoped", "-o", str(out)])
        checkpoint = self.folder / "state.json"
        checkpoint.write_text(json.dumps(state), encoding="utf8")
        with self.missing():
            characters.main(["step", str(checkpoint), "-o", str(out)])
        self.assertFalse(out.exists())


class Refusals(Folder):
    """Duel behaviour the roster lacks is refused, never approximated."""

    def test_score_goal(self):
        with self.assertRaisesRegex(ValueError, "unsupported on the roster: a score goal"):
            characters.run_pair(reports(PAIR), 0, 1, 60, goal=1, python=True)
        with self.assertRaisesRegex(ValueError, "invalid limits"):
            characters.run_pair(reports(PAIR), 0, 1, 60, goal=-1, python=True)

    def test_duel_resolver_checkpoint(self):
        old = a.start(reports(PAIR), 0)
        for python in (True, False):
            with self.assertRaisesRegex(ValueError, "abilities.start.*8 December 2026"):
                characters.step_checkpoint(old, {}, python=python)

    def test_duel_only_state_keys(self):
        state = characters.start_pair(reports(PAIR), 0, True)
        for key, reason in characters.DUEL_ONLY.items():
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "unsupported on the roster"):
                characters.step_checkpoint(dict(state, **{key: 5}), {}, python=True)

    def test_pair_only(self):
        hob = reports(PAIR[:1])
        with self.assertRaisesRegex(ValueError, "duplicate participant"):
            characters.start_pair(hob + copy.deepcopy(hob), 0, True)

    def test_start_is_a_roster(self):
        state = characters.start_pair(reports(PAIR), 3, True)
        self.assertEqual(state["actors"], [
            dict(id="Hobgoblin Warrior", team="0", position=[0, 0, 0]),
            dict(id="Dire Rat", team="1", position=[5, 0, 0]),
        ])
        out = self.folder / "start.json"
        characters.main(["start", *map(str, PAIR), "--scoped", "--seed", "3", "-o", str(out)])
        self.assertEqual(out.read_text(encoding="utf8"),
                         json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelDefault(Folder):
    """The kernel present: kernel transitions, and the rollback's result."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def setUp(self):
        super().setUp()
        patch = kernel_at(self.exe)
        patch.start()
        self.addCleanup(patch.stop)

    def test_run(self):
        for paths in (PAIR, MIXED):
            for count in (1, 4):
                with self.subTest(pair=paths[1].stem, count=count):
                    with bridge.counting() as seen, no_python_turn()[0], no_python_turn()[1]:
                        native = characters.run_pair(reports(paths), 0, count, 60)
                    self.assertGreater(sum(seen.values()), 0, "no kernel transitions")
                    with bridge.counting() as seen:
                        python = characters.run_pair(reports(paths), 0, count, 60, python=True)
                    self.assertEqual(sum(seen.values()), 0)
                    self.assertEqual(dumps(native), dumps(python))

    def test_run_command_line(self):
        for count in ("1", "3"):
            outs = {}
            for side, extra in (("kernel", []), ("python", ["--python"])):
                outs[side] = self.folder / f"{side}-{count}.json"
                with bridge.counting() as seen:
                    characters.main(["run", *map(str, MIXED), "--scoped", "--seed", "2",
                                     "--count", count, "-o", str(outs[side]), *extra])
                # The CLI opens its own session in this process: counted here.
                self.assertEqual(sum(seen.values()) > 0, side == "kernel", side)
            self.assertEqual(outs["kernel"].read_bytes(), outs["python"].read_bytes())

    def test_step_command_line(self):
        start = self.folder / "s0.json"
        characters.main(["start", *map(str, PAIR), "--scoped", "--seed", "1", "-o", str(start)])
        current = {"kernel": start, "python": start}
        for n in range(1, 7):
            for side, extra in (("kernel", []), ("python", ["--python"])):
                out = self.folder / f"{side}-{n}.json"
                with bridge.counting() as seen:
                    characters.main(["step", str(current[side]), "-o", str(out), *extra])
                self.assertEqual(sum(seen.values()) > 0, side == "kernel", side)
                current[side] = out
            self.assertEqual(current["kernel"].read_bytes(), current["python"].read_bytes(), n)
        # A refused declaration is refused on both, before anything is written.
        for extra in ([], ["--python"]):
            out = self.folder / ("refused" + "".join(extra) + ".json")
            with self.assertRaisesRegex(ValueError, "illegal main action"):
                characters.main(["step", str(current["kernel"]), "--plan", '{"main": "Javelin"}',
                                 "-o", str(out), *extra])
            self.assertFalse(out.exists())

    def test_ordinary_pair_keeps_the_duel_outcome(self):
        # Hobgoblin and dire rat, melee only: the roster turn rolls the duel
        # resolver's dice and reaches its winner (as the side number).
        cards = reports(PAIR)
        for seed in range(6):
            with self.subTest(seed=seed):
                duel = a.start(cards, seed)
                duel_dice = []
                for _ in range(120):
                    duel_dice.append(a.Turn(duel).run({})["dice"])
                    if duel["winner"] is not None:
                        break
                result = characters.run_pair(cards, seed, 1, 60)
                self.assertEqual([e["dice"] for e in result["events"]], duel_dice)
                self.assertEqual(result["final"]["winner"],
                                 None if duel["winner"] is None else str(duel["winner"]))


def mutual_knockout_pair():
    """A constructed scene in which both sides go down in one turn.

    Test-only: a 5 HP source whose only action deals 500 force damage, against
    Arik's sheet. His Immortal Essence prevents the first lethal blow; the
    second triggers his Death Throes, which stabilises him and then bursts. The
    test's scene binding (not a ruling) lists Arik himself among the targets
    with an unreachable DC, so the burst drops both the source and Arik."""
    source = card("Lethal source", hp=5, saves={"fort": 0, "ref": 0, "will": 0}, abilities={
        "Lethal pulse": dict(time="main", effects=[
            dict(op="energy", target="other", kind="force", value=500)])})
    arik = characters.compile_files([ROOT / "examples" / "characters" / "arik.json"])
    binding = {"Death Throes": {"save": "fort", "dc": 100, "success": "half",
                                "odd_to": "fire", "targets": ["Lethal source", "Arik"]}}
    plain = characters.pair_actors

    def actors(reports):
        out = plain(reports)
        out[1]["lethal_bindings"] = binding
        return out

    return [source, arik], mock.patch.object(characters, "pair_actors", actors)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class MutualKnockout(Folder):
    """Both sides down in one turn: flagged, and the same on both paths."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def setUp(self):
        super().setUp()
        patch = kernel_at(self.exe)
        patch.start()
        self.addCleanup(patch.stop)

    def test_run_flags_and_agrees(self):
        cards, scene = mutual_knockout_pair()
        # Seed 12: the source acts first (seeds 11 and 13: Arik first, and he
        # wins before his Death Throes can fire).
        with scene:
            native = characters.run_pair(copy.deepcopy(cards), 12, 1, 10)
            python = characters.run_pair(copy.deepcopy(cards), 12, 1, 10, python=True)
            several = characters.run_pair(copy.deepcopy(cards), 11, 3, 10)
            several_python = characters.run_pair(copy.deepcopy(cards), 11, 3, 10, python=True)
        self.assertEqual(dumps(native), dumps(python))
        self.assertEqual(native["final"]["winner"], "draw")
        self.assertTrue(all(u["native"]["hp"] <= 0 for u in native["final"]["units"]))
        self.assertEqual(dict(native["results"]), {"draw": 1})
        self.assertEqual(native["mutual_knockouts"], 1)
        self.assertEqual(native["pending_ruling"], [characters.MUTUAL_KNOCKOUT])
        self.assertEqual(dumps(several), dumps(several_python))
        self.assertEqual(dict(several["results"]), {"1": 2, "draw": 1})
        self.assertEqual(several["mutual_knockouts"], 1)

    def test_step_agrees(self):
        cards, scene = mutual_knockout_pair()
        with scene:
            state = characters.start_pair(cards, 12, True)
        current = {"kernel": state, "python": state}
        for _ in range(10):
            for side in current:
                current[side], log = characters.step_checkpoint(
                    current[side], {}, python=side == "python")
            self.assertEqual(dumps(current["kernel"]), dumps(current["python"]))
            if current["kernel"]["winner"] is not None:
                break
        self.assertEqual(current["kernel"]["winner"], "draw")

    def test_ordinary_run_is_not_flagged(self):
        result = characters.run_pair(reports(PAIR), 0, 4, 60)
        self.assertNotIn("mutual_knockouts", result)
        self.assertNotIn("pending_ruling", result)


class RunsInCI(unittest.TestCase):
    """The Windows scheduler job runs on every pull request (the whole suite
    runs only for pull requests into main): it must run this file, after the
    kernel build, as it runs test_kernel_default.py."""

    def test_listed_in_windows_scheduler(self):
        steps = (ROOT / ".github" / "workflows" / "windows-scheduler.yml").read_text(encoding="utf8")
        line = "python -m unittest discover -s tests -p {} -v"
        build = steps.index("cargo build --locked --release")
        self.assertGreater(steps.index(line.format(Path(__file__).name)), build)
        self.assertGreater(steps.index(line.format("test_kernel_default.py")), build)


class RulingRecord(unittest.TestCase):
    """GM_RULINGS keeps the owner's ruling apart from the implementation's
    choices and from what is still with the owner."""

    def test_ruling_paragraph(self):
        text = (ROOT / "migration" / "GM_RULINGS_REQUIRED.md").read_text(encoding="utf8")
        entry = text.split("### Older combat runners on the roster and kernel turn (8 December 2026)")[1]
        entry = entry.split("\n## ")[0]
        ruling, rest = entry.split("Implementation notes", 1)
        notes, owner = rest.split("Still with the owner:", 1)
        self.assertIn("Owner ruling, 8 December 2026", ruling)
        for choice in ("5 ft", "Table 8-4", "--python", "draw", "No rule value changes"):
            self.assertNotIn(choice, ruling, choice)
        self.assertNotIn("No rule value changes", entry)
        self.assertIn("not owner rulings", notes)
        self.assertIn("PH 3.5 p.149, Table 8-4", notes)
        self.assertIn("scores as a draw (pending ruling", notes)
        self.assertIn("**Mutual knockout.**", owner)
        self.assertIn("**Score goal.**", owner)


if __name__ == "__main__":
    unittest.main()
