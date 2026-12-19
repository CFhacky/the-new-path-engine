"""``new-path-fight``: the Rust fight command prints what ``fight.py`` prints.

The oracle is ``python fight.py A B --seed N`` (turns on the kernel, setup and
log in Python). The Rust command reads fighter files written by
``python fight.py --export-fighters`` and must print the same text, byte for
byte, with no Python at run time. Skips without cargo; a pairing whose
fighters come from the private Codex export skips when that export is absent.
``A+spell`` additions, ``A+spell@creature`` summons, ``--list``, ``--markdown``
(the combat-log page with its dice breakdowns), ``--gm``, sheet .json paths
(``--export-fighters --sheet PATH``) and the names fight.py takes without
listing them are held to the same oracle.
"""

import contextlib
import io
import json
import os
import shutil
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
    # A 40K vehicle (owner ruling 2026-12-18): twin-linked extra hits and the
    # "40K" note line.
    "land-raider-40k space-marine-40k",
    # Toxic (one Toughness test a damaging hit), and a 40K test answered by a
    # D&D creature's save (abilities TEST_SAVE).
    "venom-40k space-marine-40k",
    "venom-40k stone-giant",
    # Two-weapon pairs, Frag Assault Launchers, Pinning and Power Field.
    "ironclad-dreadnought-40k space-marine-40k",
    "abyssal-drake-cx owlbear",
    "aasimar-ad2e hobgoblin",
    # A feat that changes initiative: the opening order must follow it.
    "codex-feat-superior-initiative hobgoblin",
    # Temporary hit points take a bite first (the "absorb" line), and a melee
    # touch spell is stopped by spell resistance another spell granted.
    "codex-vigor owlbear",
    "codex-spell-vampiric-touch owlbear",
    "codex-spell-shocking-grasp codex-spell-spell-resistance",
]
# ``+`` additions and ``@`` summons, two seeds each. Most additions convert
# from the private Codex export; a case whose files are absent is skipped.
ADDED_SEEDS = (0, 1)
RESISTED = "arik+psionic-energy-ray balor"
ADDED = [
    "arik+psionic-energy-ray troll",
    # A ray that hits and is then stopped by spell resistance.
    RESISTED,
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
    # A Strength change on Arik: applied to every attack by its score.
    "arik+prc8-towering-oak troll",
    # A Strength change on a Monster Manual sheet, and a ranged spell at a
    # sheet with no Dodge score: both were refused once and now run.
    "hobgoblin+prc8-fist-of-stone troll",
    "hobgoblin+5e-spell-acid-arrow dire-rat",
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
    "hobgoblin+table-no-such-entry troll",
]
# Creatures a summoning spell above brings by its own name.
BROUGHT = ["bearded-devil"]
# ``--markdown``: the full combat-log page (dice positions, breakdowns, state
# changes in fight.py's order, the state fingerprints), two seeds each. Every
# checkout builds these fifteen.
MARKDOWN_SEEDS = (0, 1)
MARKDOWN = [
    "hobgoblin dire-rat",
    "arik owlbear",
    "arik 5e-adult-red-dragon",
    "rilvyr vs hobgoblin dire-rat",
    "hobgoblin vs pf1-hobgoblin 5e-hobgoblin",
    "pf2-hobgoblin-soldier hobgoblin",
    "owlbear vs dire-rat dire-rat",
    "acid-spider-gcs hobgoblin",
    # A caster: spells, saves, a summoned creature.
    "evoker@dire-rat hobgoblin",
    # Forms, pools, reactions, regeneration, reach and flight.
    "arik retsu",
    "force-dragon arik",
    "arauthator rilvyr",
    "troll vs hobgoblin hobgoblin dire-rat",
    "rilvyr balor",
    "5e-lich hobgoblin",
]
# The same page for fights that read the private Codex export.
OVERCOMES = "raziel-the-crusader-cx barbed-devil"
MARKDOWN_PRIVATE = [
    "rilvyr abyssal-terror-whfb",
    "abomination-40k hobgoblin",
    "arik+psionic-energy-ray troll",
    RESISTED,
    "hobgoblin+5e-spell-cone-of-cold troll",
    "hobgoblin+codex-spell-summon-undead-i@dire-rat@owlbear troll",
    "troll vs hobgoblin+codex-spell-summon-undead-i@dire-rat dire-rat",
    "hobgoblin+table-incantifer troll",
    # Strikes that overcome a labelled DR and add dice against an alignment.
    OVERCOMES,
    "arik+codex-feat-holy-strike balor",
]
# Names fight.py takes and --list does not print: a D35E creature under its
# other name (an alias of the listed one), and one the import does not convert.
ALIAS = ("owlbear-d35e", "owlbear")
# A 40K tabletop unit name: the FFG roleplay stat block of the same unit.
TABLETOP = "termagant hobgoblin"
UNCONVERTED = "allip"
SHEET = ROOT / "examples" / "characters" / "retsu.json"
RESPIRATORY = "hobgoblin+tr-rebreather-from-only-war-core-rulebook-wh40krp-gear dire-rat"
TRANSLATED = [
    "arik+tr-power-sword-from-dark-heresy-core-rulebook-wh40krp-weapon troll",
    "hobgoblin troll+tr-refractor-field-from-only-war-core-rulebook-wh40krp-forcefield",
    "hobgoblin+tr-extra-fingers-or-toes troll",
    "hobgoblin+tr-berserk-charge-from-rogue-trader-core-rulebook-wh40krp-talent dire-rat",
    RESPIRATORY,
]


def python(words, seed, *options):
    """What ``python fight.py <words> --seed <seed> <options>`` prints."""
    fight.D35E_NOTES.clear()
    fight.NO_DODGE.clear()
    fight.LEFT_OUT.clear()
    out = fight._Quiet()  # a StringIO that scripts/skill_check.py can reconfigure
    with contextlib.redirect_stdout(out):
        fight.main([*words, "--seed", str(seed), *options])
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
        wanted = sorted({w for line in PUBLIC + PRIVATE + ADDED + STOPPED + MARKDOWN + MARKDOWN_PRIVATE + TRANSLATED
                         for w in line.split() if w != "vs"})
        cls.index = fight.export_fighters(cls.dir, wanted + BROUGHT + [UNCONVERTED] + TABLETOP.split())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rust(self, words, *options, typed=None):
        return subprocess.run([str(self.exe), "--fighters", str(self.dir), *words, *options],
                              capture_output=True, input=typed,
                              stdin=subprocess.DEVNULL if typed is None else None)

    def exported(self, line):
        """Whether the export wrote every file a fight line reads."""
        fighters, extras = parts(line)
        have = self.index["fighters"]
        return (all(f in have for f in fighters)
                and all(e in have or e in self.index["additions"] for e in extras))

    def compare(self, line, seeds=SEEDS, options=()):
        """The fight ``line`` (words, or a list of them) prints the same text
        from both commands for each seed; returns how many seeds ran on the kernel."""
        words = line.split() if isinstance(line, str) else list(line)
        ran = 0
        for seed in seeds:
            want = python(words, seed, *options)
            done = self.rust(words, "--seed", str(seed), *options)
            if "on the Python reference" in want:
                # fight.py fell back to its reference: the Rust command has
                # none, so it must say so and stop, never print another fight.
                self.assertEqual(done.returncode, 2, (line, seed))
                self.assertIn("refused", done.stderr.decode("utf8"), (line, seed))
                continue
            self.assertEqual(done.returncode, 0, (line, seed, done.stderr.decode("utf8", "replace")))
            self.assertEqual(done.stdout.decode("utf8"), want, (line, seed))
            self.assertIn("on the Rust kernel", want)
            ran += 1
        return ran

    def test_public_fights_print_what_fight_py_prints(self):
        self.assertEqual({k: v for k, v in self.index["failed"].items()
                          if any(k in line.split() for line in PUBLIC)}, {})
        for line in PUBLIC:
            with self.subTest(fight=line):
                self.compare(line)

    def test_translated_grafts_print_what_fight_py_prints(self):
        for line in TRANSLATED:
            options = ("--gap", "65") if "berserk-charge" in line else ()
            with self.subTest(line=line):
                self.assertTrue(self.exported(line), line)
                self.assertEqual(self.compare(line, seeds=(0,), options=options), 1)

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
        # A Monster Manual sheet has no Dodge score: AC alone against a shot.
        self.assertTrue(record["no_dodge"])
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

    def test_a_ray_stopped_by_spell_resistance_has_its_own_line(self):
        # The strike record of such a ray carries no damage or hit points:
        # fight.py used to stop on it with a KeyError and the Rust command
        # printed "None HP".
        if not self.exported(RESISTED):
            self.skipTest("the private Codex export is absent")
        for options in ((), ("--markdown",)):
            text = python(RESISTED.split(), 0, *options)
            self.assertIn(": hit; ", text)
            self.assertIn("; negated after defense", text)
            self.assertNotIn("None HP", text)
            self.assertEqual(self.compare(RESISTED, (0,), options), 1)

    def test_an_added_score_change_is_applied_not_left_out(self):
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
        self.assertNotIn("Left out: Towering Oak", want.getvalue())

    def test_translated_table_gear_reports_its_source_and_open_mechanics(self):
        self.assertTrue(self.exported(RESPIRATORY))
        stdout = python(RESPIRATORY.split(), 0)
        self.assertIn("Translated source: wh40krp_gear|Only War", stdout)
        self.assertIn("Left out: Rebreather: Automatic air-use countdown", stdout)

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
        text = out.getvalue()
        self.assertIn("hobgoblin vs dire-rat, seeds 0-1", text)
        for stale in ("a note from an earlier run", "another", "Nobody"):
            self.assertNotIn(stale, text)

    def test_markdown_prints_the_combat_log_page_fight_py_prints(self):
        self.assertEqual(len(MARKDOWN), 15)
        self.assertEqual({k: v for k, v in self.index["failed"].items()
                          if any(k in line.split() for line in MARKDOWN)}, {})
        ran = 0
        for line in MARKDOWN:
            with self.subTest(fight=line):
                ran += self.compare(line, MARKDOWN_SEEDS, ("--markdown",))
        # Every one of them on the kernel: thirty pages compared byte for byte.
        self.assertEqual(ran, len(MARKDOWN) * len(MARKDOWN_SEEDS))
        page = python(["hobgoblin", "dire-rat"], 0, "--markdown")
        for part in ("Trace format `new-path-combat-trace/2`. Opening state `", "retained dice, final state `",
                     "<details><summary>", "- Dice drawn since the previous line: d20=", "- To hit: d20 ",
                     "- State: "):
            self.assertIn(part, page)

    def test_markdown_for_private_codex_fights(self):
        ran = 0
        for line in MARKDOWN_PRIVATE:
            if not self.exported(line):
                continue  # the private Codex export is not on this machine
            with self.subTest(fight=line):
                ran += self.compare(line, MARKDOWN_SEEDS, ("--markdown",))
        if not ran:
            self.skipTest("the private Codex export is absent")

    def test_markdown_breaks_down_dr_bypass_and_aligned_dice(self):
        # combat_log.details' rows for a strike that overcomes a labelled DR
        # and one that adds dice against an alignment.
        if not self.exported(OVERCOMES):
            self.skipTest("the private Codex export is absent")
        page = python(OVERCOMES.split(), 0, "--markdown")
        self.assertIn("- DR bypass: overcomes DR ", page)
        self.assertIn("- Aligned dice: +", page)
        self.assertEqual(self.compare(OVERCOMES, (0,), ("--markdown",)), 1)

    def test_gm_changes_nothing_without_a_table_resolved_effect(self):
        self.assertEqual(self.compare("hobgoblin dire-rat", (0,), ("--gm",)), 1)
        self.assertEqual(self.compare("hobgoblin dire-rat", (0,), ("--gm", "--markdown")), 1)

    def test_gm_pauses_for_the_table_resolved_effects(self):
        line = "hobgoblin+table-incantifer troll"
        if not self.exported(line):
            self.skipTest("the private Codex export is absent")
        prompt = "Apply the table-resolved effects above, then press Enter for the fight log. "
        for options in (("--gm",), ("--gm", "--markdown")):
            words = [*line.split(), "--seed", "0", *options]
            want, keyboard = fight._Quiet(), sys.stdin
            sys.stdin = io.StringIO("\n")  # the GM presses Enter
            try:
                with contextlib.redirect_stdout(want):
                    fight.main(words)
            finally:
                sys.stdin = keyboard
            done = self.rust(words, typed=b"\n")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.decode("utf8"), want.getvalue())
            # The notes, then the prompt, then the fight.
            text = want.getvalue()
            self.assertLess(text.index("GM applies at the table: "), text.index(prompt))
            self.assertIn(prompt + line.replace(" ", " vs ") + ", seed 0, on the Rust kernel", text)
        # No Enter (input() raises EOFError in fight.py): the notes and the
        # prompt are printed and the fight log is not.
        done = self.rust([*line.split(), "--gm"], typed=b"")
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(done.stdout.decode("utf8").endswith(prompt), done.stdout)
        self.assertIn("EOFError", done.stderr.decode("utf8"))

    def test_a_sheet_file_fights_once_it_is_exported(self):
        sheet = str(SHEET)
        shutil.rmtree(self.dir / "sheets", ignore_errors=True)
        # Not exported: the Rust command names the exact command that writes it.
        done = self.rust([sheet, "hobgoblin"])
        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, b"")
        command = f"python fight.py --export-fighters {self.dir} --sheet {sheet}"
        self.assertIn(command, done.stderr.decode("utf8"))
        out = fight._Quiet()
        with contextlib.redirect_stdout(out):
            fight.main(["--export-fighters", str(self.dir), "--sheet", sheet])
        self.assertIn("written: ", out.getvalue())
        self.assertEqual(len(list((self.dir / "sheets").glob("*.json"))), 1)
        ran = self.compare([sheet, "hobgoblin"], ADDED_SEEDS)
        ran += self.compare(["hobgoblin", "dire-rat", "vs", sheet], ADDED_SEEDS, ("--markdown",))
        self.assertEqual(ran, 2 * len(ADDED_SEEDS))
        # The sheet edited since (any byte): refused by name, not fought as it was.
        (self.dir / "edited").mkdir(exist_ok=True)
        edited = self.dir / "edited" / "sheet.json"
        edited.write_bytes(SHEET.read_bytes() + b"\n")
        done = self.rust([str(edited), "hobgoblin"])
        self.assertEqual(done.returncode, 2)
        self.assertIn(f"--sheet {edited}", done.stderr.decode("utf8"))
        # A path that is no file: fight.py's own message.
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()):
            fight.main(["no-such-sheet.json", "hobgoblin"])
        done = self.rust(["no-such-sheet.json", "hobgoblin"])
        self.assertEqual(done.stderr.decode("utf8").strip(), str(stopped.exception))

    def test_a_sheet_file_takes_additions_like_a_named_fighter(self):
        line = "hobgoblin+prc8-heal troll"
        if not self.exported(line):
            self.skipTest("the private Codex export is absent")
        with contextlib.redirect_stdout(fight._Quiet()):
            fight.main(["--export-fighters", str(self.dir), "--sheet", str(SHEET)])
        self.assertEqual(self.compare([f"{SHEET}+prc8-heal", "troll"], (0,)), 1)

    def test_names_fight_py_takes_without_listing_them(self):
        alias, listed = ALIAS
        names, aliases = fight.unlisted()
        self.assertEqual(aliases[alias], listed)
        self.assertNotIn(alias, fight.every_name())
        # The export files the alias under the listed fighter, not twice.
        self.assertEqual(self.index["aliases"][alias], listed)
        self.assertFalse((self.dir / f"{alias}.json").exists())
        self.assertEqual(self.compare(f"{alias} hobgoblin", (0,)), 1)
        self.assertEqual(self.compare(f"hobgoblin {alias}", (0,), ("--markdown",)), 1)
        # No alias names anything --list prints or another alias's target twice.
        self.assertFalse(set(aliases) & set(fight.every_name()))
        tabletop = fight.codex_wh40krp.tabletop_aliases()
        self.assertTrue(set(aliases.values()) <= set(fight.d35e_names()))
        # A 40K tabletop unit name is the FFG roleplay fighter of the same
        # unit, exported under the tabletop name with its own note.
        self.assertTrue({"termagant", "great-harlequin", "n0b-wh40k"} <= set(names))
        self.assertNotIn("great harlequin", names)
        self.assertNotIn("termagant", fight.every_name())
        self.assertIn("fights as termagant-40k", python(TABLETOP.split(), 0))
        self.assertEqual(self.compare(TABLETOP, (0, 1)), 2)
        # A D35E creature the import does not convert: fight.py's reason.
        self.assertIn(UNCONVERTED, names)
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()):
            fight.main([UNCONVERTED, "hobgoblin"])
        done = self.rust([UNCONVERTED, "hobgoblin"])
        self.assertEqual(done.returncode, 2)
        self.assertIn(str(stopped.exception), done.stderr.decode("utf8"))

    def test_what_stays_with_python_is_refused_by_name(self):
        # Arik against Rilvyr, the scripted pit, runs here: tests/test_rust_pit.py.
        for words, said in ((["hobgoblin", "dire-rat", "--python"], "python fight.py"),
                            (["no-such-fighter", "hobgoblin"], "unknown fighter")):
            done = self.rust(words)
            self.assertEqual(done.returncode, 2, words)
            self.assertEqual(done.stdout, b"")
            self.assertIn(said, done.stderr.decode("utf8"), words)


class BreakdownRows(unittest.TestCase):
    """Every row combat_log.details can print has its counterpart in the Rust
    page: a row added to the Python log alone would make the two differ."""

    def test_every_details_row_is_in_the_rust_command(self):
        import re
        source = (ROOT / "scripts" / "combat_log.py").read_text(encoding="utf8")
        body = source[source.index("def details("):source.index("def markdown(")]
        titles = set(re.findall(r'"- ([A-Z][A-Za-z ]+?)[:.] ?', body))
        self.assertTrue({"To hit", "Damage", "DR bypass", "Aligned dice", "Extra dice", "State"} <= titles, titles)
        rust = (ROOT / "native" / "src" / "bin" / "fight.rs").read_text(encoding="utf8")
        rust = rust.replace('("fury", "Fury"), ("crit_table", "Critical table")', "- Fury: - Critical table:")
        self.assertEqual([t for t in sorted(titles) if f"- {t}" not in rust], [])


if __name__ == "__main__":
    unittest.main()
