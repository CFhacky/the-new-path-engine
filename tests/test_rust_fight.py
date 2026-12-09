"""``new-path-fight``: the Rust fight command prints what ``fight.py`` prints.

The oracle is ``python fight.py A B --seed N`` (turns on the kernel, setup and
log in Python). The Rust command reads fighter files written by
``python fight.py --export-fighters`` and must print the same text, byte for
byte, with no Python at run time. Skips without cargo; a pairing whose
fighters come from the private Codex export skips when that export is absent.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import fight  # noqa: E402
import native_gate  # noqa: E402

SEEDS = (0, 1, 2)
# Fighters every checkout can build (sheets and vendored sources in Git).
PUBLIC = [
    "hobgoblin dire-rat",
    "arik owlbear",
    "arik 5e-adult-red-dragon",
    "rilvyr vs hobgoblin dire-rat",
    "hobgoblin vs pf1-hobgoblin 5e-hobgoblin",
    "pf2-hobgoblin-soldier hobgoblin",
    "owlbear vs dire-rat dire-rat",
    "acid-spider-gcs hobgoblin",
]
# Fighters converted from the private Codex export (outside Git).
PRIVATE = [
    "rilvyr abyssal-terror-whfb",
    "ahuizotl-g3 hobgoblin",
    "alligator-g4 hobgoblin",
    "abomination-40k hobgoblin",
    "abyssal-drake-cx owlbear",
    "aasimar-ad2e hobgoblin",
    # A feat that changes initiative: the opening order must follow it.
    "codex-feat-superior-initiative hobgoblin",
]


def python(words, seed):
    """What ``python fight.py <words> --seed <seed>`` prints, or None when it stops."""
    fight.D35E_NOTES.clear()
    fight.NO_DODGE.clear()
    fight.LEFT_OUT.clear()
    out = fight._Quiet()  # a StringIO that scripts/skill_check.py can reconfigure
    with contextlib.redirect_stdout(out):
        fight.main([*words, "--seed", str(seed)])
    return out.getvalue()


@unittest.skipUnless(native_gate.NATIVE, "Rust unavailable")
class RustFight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kernel = native_gate.kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel))
        cls.exe = kernel.with_name("new-path-fight" + kernel.suffix)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        wanted = sorted({w for line in PUBLIC + PRIVATE for w in line.split() if w != "vs"})
        cls.index = fight.export_fighters(cls.dir, wanted)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rust(self, words, *options):
        return subprocess.run([str(self.exe), "--fighters", str(self.dir), *words, *options],
                              capture_output=True)

    def compare(self, line):
        words = line.split()
        for seed in SEEDS:
            want = python(words, seed)
            done = self.rust(words, "--seed", str(seed))
            if "on the Python reference" in want:
                # fight.py fell back to its reference: the Rust command has
                # none, so it must say so and stop, never print another fight.
                self.assertEqual(done.returncode, 2, (line, seed))
                self.assertIn("refused", done.stderr.decode("utf8"), (line, seed))
                continue
            self.assertEqual(done.returncode, 0, (line, seed, done.stderr.decode("utf8", "replace")))
            self.assertEqual(done.stdout.decode("utf8"), want, (line, seed))
            self.assertIn("on the Rust kernel", want)

    def test_public_fights_print_what_fight_py_prints(self):
        self.assertEqual({k: v for k, v in self.index["failed"].items()
                          if any(k in line.split() for line in PUBLIC)}, {})
        for line in PUBLIC:
            with self.subTest(fight=line):
                self.compare(line)

    def test_private_codex_fights_print_what_fight_py_prints(self):
        ran = 0
        for line in PRIVATE:
            if any(w in self.index["failed"] for w in line.split()):
                continue  # the private Codex export is not on this machine
            ran += 1
            with self.subTest(fight=line):
                self.compare(line)
        if not ran:
            self.skipTest("the private Codex export is absent")

    def test_the_export_holds_what_sheet_returns(self):
        record = json.loads((self.dir / "hobgoblin.json").read_text(encoding="utf8"))
        report, actor = fight.sheet("hobgoblin", {})
        self.assertEqual(record["report"], json.loads(json.dumps(report)))
        self.assertEqual(record["actor"], actor)
        self.assertEqual(record["format"], fight.FIGHTER_FORMAT)
        self.assertFalse(record["no_dodge"])
        owlbear = json.loads((self.dir / "owlbear.json").read_text(encoding="utf8"))
        self.assertTrue(owlbear["no_dodge"])
        self.assertIn("Owlbear", owlbear["notes"])
        arik = json.loads((self.dir / "arik.json").read_text(encoding="utf8"))
        self.assertIn("Death Throes", arik["lethal_bindings"])
        self.assertEqual(sorted(self.index["fighters"]),
                         sorted(p.stem for p in self.dir.glob("*.json") if p.stem != "index"))

    def test_a_count_prints_the_win_table(self):
        done = self.rust(["hobgoblin", "dire-rat"], "--seed", "0", "--count", "4")
        self.assertEqual(done.returncode, 0, done.stderr)
        text = done.stdout.decode("utf8")
        want = io.StringIO()
        with contextlib.redirect_stdout(want):
            fight.main(["hobgoblin", "dire-rat", "--seed", "0", "--count", "4"])
        # Everything but the timing is the same text.
        cut = lambda t: t.split(" Time: ")[0]  # noqa: E731
        self.assertEqual(cut(text), cut(want.getvalue()))
        self.assertIn("ms per fight", text)

    def test_what_stays_with_python_is_refused_by_name(self):
        for words, said in ((["arik", "rilvyr"], "python fight.py arik rilvyr"),
                            (["arik+codex-spell-haste", "hobgoblin"], "name with +"),
                            (["evoker@dire-rat", "hobgoblin"], "name with @"),
                            (["no-such-fighter", "hobgoblin"], "unknown fighter")):
            done = self.rust(words)
            self.assertEqual(done.returncode, 2, words)
            self.assertEqual(done.stdout, b"")
            self.assertIn(said, done.stderr.decode("utf8"), words)


if __name__ == "__main__":
    unittest.main()
