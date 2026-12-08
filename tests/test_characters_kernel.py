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
  duel resolver's dice and winners.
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


if __name__ == "__main__":
    unittest.main()
