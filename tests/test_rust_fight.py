"""``new-path-fight``: the Rust fight command prints what ``fight.py`` prints.

The oracle is ``python fight.py A B --seed N`` (turns on the kernel, setup and
log in Python). The Rust command reads fighter files written by
``python fight.py --export-fighters`` and must print the same text, byte for
byte, with no Python at run time. Skips without cargo; a pairing whose
fighters come from the private Codex export skips when that export is absent.
``A+spell`` additions, ``A+spell@creature`` summons and ``--list`` are held to
the same oracle.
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
# ``+`` additions and ``@`` summons, two seeds each. Most additions convert
# from the private Codex export; a case whose files are absent is skipped.
ADDED_SEEDS = (0, 1)
ADDED = [
    "arik+psionic-energy-ray troll",
    "hobgoblin+5e-spell-cone-of-cold troll",
    "hobgoblin+5e-spell-acid-arrow troll",
    "owlbear+prc8-heal troll",
    "hobgoblin+templeplus-acid-splash troll",
    # A ray that hits and is then stopped by spell resistance: the strike
    # is "negated after defense" (fight.py used to stop with a KeyError).
    "hobgoblin+prc8-ray-of-frost pseudodragon",
    # Several chained, from different converters.
    "hobgoblin+prc8-heal+tob-steely-strike troll",
    "hobgoblin+codex-spell-haste+psionic-energy-ray troll",
    # A Strength change Arik's attacks cannot take: a "Left out:" line.
    "arik+prc8-towering-oak troll",
    # Slower than a round: last in the policy.
    "hobgoblin+codex-spell-abyssal-army@dire-rat troll",
    # Named summons, one and two groups, and on both sides.
    "arik+codex-spell-summon-undead-i@dire-rat troll",
    "hobgoblin+codex-spell-summon-undead-i@dire-rat@owlbear troll",
    "troll vs hobgoblin+codex-spell-summon-undead-i@dire-rat dire-rat",
    # A spell that names its creature brings it without @.
    "hobgoblin+codex-spell-summon-bearded-devil troll",
    # A table-resolved entry: the GM's note, the card's noncombat record.
    "hobgoblin+table-incantifer troll",
]
# Fights fight.py stops with a message: the Rust command stops with the same.
STOPPED = [
    "hobgoblin+codex-spell-summon-undead-i troll",
    "hobgoblin@dire-rat troll",
    "hobgoblin+owlbear troll",
    "hobgoblin+prc8-heal+prc8-heal troll",
    "hobgoblin+prc8-fist-of-stone troll",
    "hobgoblin+table-no-such-entry troll",
]
# Creatures a summoning spell above brings by its own name.
BROUGHT = ["bearded-devil"]


def python(words, seed):
    """What ``python fight.py <words> --seed <seed>`` prints, or None when it stops."""
    fight.D35E_NOTES.clear()
    fight.NO_DODGE.clear()
    fight.LEFT_OUT.clear()
    out = fight._Quiet()  # a StringIO that scripts/skill_check.py can reconfigure
    with contextlib.redirect_stdout(out):
        fight.main([*words, "--seed", str(seed)])
    return out.getvalue()


def parts(line):
    """(fighter names, + names) a fight line reads."""
    fighters, extras = set(), set()
    for word in line.split():
        if word != "vs":
            for part in word.split("@"):
                base, *more = part.split("+")
                fighters.add(base)
                extras.update(more)
    return fighters, extras


@unittest.skipUnless(native_gate.NATIVE, "Rust unavailable")
class RustFight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kernel = native_gate.kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel))
        cls.exe = kernel.with_name("new-path-fight" + kernel.suffix)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        wanted = sorted({w for line in PUBLIC + PRIVATE + ADDED + STOPPED for w in line.split() if w != "vs"})
        cls.index = fight.export_fighters(cls.dir, wanted + BROUGHT)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rust(self, words, *options):
        return subprocess.run([str(self.exe), "--fighters", str(self.dir), *words, *options],
                              capture_output=True)

    def exported(self, line):
        """Whether the export wrote every file a fight line reads."""
        fighters, extras = parts(line)
        have = self.index["fighters"]
        return (all(f in have for f in fighters)
                and all(e in have or e in self.index["additions"] for e in extras))

    def compare(self, line, seeds=SEEDS):
        words = line.split()
        for seed in seeds:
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

    def test_added_spells_and_named_summons_print_what_fight_py_prints(self):
        ran = 0
        for line in ADDED:
            if not self.exported(line) or not all(b in self.index["fighters"] for b in BROUGHT):
                continue  # the private Codex export is not on this machine
            ran += 1
            with self.subTest(fight=line):
                self.compare(line, ADDED_SEEDS)
        if not ran:
            self.skipTest("the private Codex export is absent")

    def test_an_added_fight_names_what_it_left_out_once_in_a_count(self):
        line = "arik+prc8-towering-oak hobgoblin"
        if "prc8-towering-oak" not in self.index["additions"]:
            self.skipTest("the private Codex export is absent")
        words = [*line.split(), "--seed", "0", "--count", "3"]
        done = self.rust(words)
        self.assertEqual(done.returncode, 0, done.stderr)
        want = fight._Quiet()
        with contextlib.redirect_stdout(want):
            fight.main(words)
        cut = lambda t: t.split(" Time: ")[0]  # noqa: E731
        self.assertEqual(cut(done.stdout.decode("utf8")), cut(want.getvalue()))
        self.assertEqual(want.getvalue().count("Left out: Towering Oak"), 1)

    def test_a_fight_fight_py_stops_is_stopped_with_the_same_message(self):
        ran = 0
        for line in STOPPED:
            fighters, extras = parts(line)
            if not all(e in self.index["additions"] or e in self.index["fighters"]
                       or e in ("owlbear", "table-no-such-entry") for e in extras):
                continue  # the private Codex export is not on this machine
            ran += 1
            with self.subTest(fight=line):
                with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()):
                    fight.main(line.split())
                done = self.rust(line.split())
                self.assertEqual(done.returncode, 2, line)
                self.assertEqual(done.stdout, b"")
                self.assertEqual(done.stderr.decode("utf8").strip(), str(stopped.exception))
        if not ran:
            self.skipTest("the private Codex export is absent")

    def test_list_prints_what_fight_py_lists(self):
        want = fight._Quiet()
        with contextlib.redirect_stdout(want):
            fight.main(["--list"])
        done = self.rust(["--list"])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.decode("utf8"), want.getvalue())
        self.assertIn("to add with +", want.getvalue())

    def test_notes_do_not_leak_from_one_run_into_the_next(self):
        # fight.py's notes are module globals: main() starts each run clean.
        fight.LEFT_OUT.append("a note from an earlier run")
        fight.TABLE_NOTES.append("another")
        fight.NO_DODGE.add("Nobody")
        fight.D35E_NOTES["Nobody"] = ["stale"]
        out = fight._Quiet()
        with contextlib.redirect_stdout(out):
            fight.main(["hobgoblin", "dire-rat", "--seed", "0", "--count", "2"])
        self.assertTrue(out.getvalue().startswith("hobgoblin vs dire-rat, seeds 0-1"), out.getvalue()[:200])

    def test_what_stays_with_python_is_refused_by_name(self):
        # Arik against Rilvyr, the scripted pit, runs here: tests/test_rust_pit.py.
        for words, said in ((["examples/characters/retsu.json", "hobgoblin"], "sheet .json path"),
                            (["hobgoblin", "dire-rat", "--markdown"], "python fight.py"),
                            (["no-such-fighter", "hobgoblin"], "unknown fighter")):
            done = self.rust(words)
            self.assertEqual(done.returncode, 2, words)
            self.assertEqual(done.stdout, b"")
            self.assertIn(said, done.stderr.decode("utf8"), words)


if __name__ == "__main__":
    unittest.main()
