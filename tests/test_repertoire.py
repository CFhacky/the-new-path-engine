"""Rilvyr's Warblade repertoire compiled from sheet data through the shared importer.

The ledger, starting stance and readied maneuvers come from the example sheet
files. No character-specific code selects maneuvers. Expectations for the
class checks derive from the Tome of Battle records bundled with the Codex
(rank, discipline, type and prerequisite) and the Warblade class table already
encoded in ``qualification.warblade``.
"""

import copy
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters")]
import characters, sheets, qualification as q, roster as r, pit  # noqa: E402
import fused_round, kernel_bridge as bridge  # noqa: E402

FOLDER = ROOT / "examples/characters"
STANCES = ("Pearl of Black Doubt", "Punishing Stance")


def read(name):
    return json.loads((FOLDER / (name + ".json")).read_text(encoding="utf8"))


LEDGER = read("rilvyr-training")
KNOWN = sorted(
    {s["learn"] for s in LEDGER if s["learn"] not in STANCES}
    - {s["replace"] for s in LEDGER if "replace" in s}
)
PARAMETERS = read("rilvyr-preparation")["warblade_preparation"]["parameters"]


def compile_with(selection=None, ledger=None, classes=None):
    parts = [read("rilvyr"), read("rilvyr-native"), {"training": ledger or LEDGER}]
    if classes:
        parts.append({"classes": classes})
    if selection is not None:
        parts.append({"warblade_preparation": selection})
    overlay = {"classes": classes} if classes else None
    return characters.engine.validate(sheets.compile_sheet(parts, overlay))


def selection(readied, stance="Pearl of Black Doubt", parameters=None):
    return dict(
        readied=list(readied),
        stance=stance,
        parameters=copy.deepcopy(PARAMETERS if parameters is None else parameters),
    )


# Each rejected ledger names the first rule it breaks.
REJECTED_LEDGERS = {
    "initiator level": (
        dict(fighter=1, warblade=8),
        LEDGER,
        "initiator level too low for Wall of Blades",
    ),
    "discipline prerequisite": (
        None,
        [s for s in LEDGER if s["learn"] not in ("Punishing Stance", "Wall of Blades")],
        "discipline prerequisite Iron Heart Surge",
    ),
    "first stance": (
        None,
        [dict(level=1, learn="Moment of Perfect Mind"), dict(level=1, learn="Pearl of Black Doubt")]
        + [s for s in LEDGER if s["learn"] not in ("Moment of Perfect Mind", "Pearl of Black Doubt")],
        "first stance must be level one",
    ),
    "odd-level exchange": (
        None,
        LEDGER[:-1] + [dict(LEDGER[-1], level=7)],
        "illegal exchange",
    ),
    "second exchange": (
        None,
        LEDGER + [dict(level=8, replace="Wall of Blades", learn="Emerald Razor")],
        "illegal exchange",
    ),
    "stance exchange": (
        None,
        LEDGER[:6]
        + [dict(level=4, replace="Sapphire Nightmare Blade", learn="Pearl of Black Doubt")]
        + LEDGER[7:-1],
        "illegal exchange",
    ),
    "unsourced entry": (
        None,
        LEDGER + [dict(level=8, learn="Stance of Clarity")],
        "no source record for Stance of Clarity",
    ),
    "too many": (
        None,
        LEDGER[:4] + [dict(level=1, learn="Emerald Razor")] + LEDGER[4:],
        "too many acquisitions",
    ),
    "duplicate": (
        None,
        LEDGER[:5] + [dict(level=2, learn="Wall of Blades")] + LEDGER[5:],
        "duplicate acquisition Wall of Blades",
    ),
    "order": (
        None,
        LEDGER[:5] + [LEDGER[6], LEDGER[5]] + LEDGER[7:],
        "acquisition order",
    ),
    "beyond class level": (
        dict(fighter=12, warblade=7),
        LEDGER,
        "acquisition order",
    ),
}

REJECTED_SELECTIONS = {
    "replaced maneuver": (selection(["Sapphire Nightmare Blade"]), "illegal preparation"),
    "never learned": (selection(["Emerald Razor"]), "illegal preparation"),
    "five readied": (selection(KNOWN[:5]), "illegal preparation"),
    "duplicate": (selection(["Wall of Blades"] * 2), "illegal preparation"),
    "stance as maneuver": (selection(["Punishing Stance"]), "illegal preparation"),
    "unlearned stance": (
        selection(["Wall of Blades"], stance="Stance of Clarity"),
        "unlearned starting stance",
    ),
    "maneuver as stance": (
        selection(["Wall of Blades"], stance="Iron Heart Surge"),
        "unlearned starting stance",
    ),
    "parameters for unknown": (
        selection(["Wall of Blades"], parameters={"Emerald Razor": {"attack": 30}}),
        "parameters require a currently known maneuver",
    ),
    "extra field": (
        dict(selection(["Wall of Blades"]), spare="Iron Heart Focus"),
        "expected readied maneuvers, starting stance and parameters",
    ),
    "not a list": (
        dict(selection([]), readied="Wall of Blades"),
        "expected a list of readied maneuver names",
    ),
}


class Repertoire(unittest.TestCase):
    def test_sheet_files_compile_the_proposed_repertoire(self):
        paths = [FOLDER / (n + ".json") for n in (
            "rilvyr", "rilvyr-native", "rilvyr-training", "rilvyr-preparation"
        )]
        report = characters.compile_files([str(p) for p in paths])
        self.assertTrue(report["ready"], report["errors"])
        ledger = report["qualification"]
        self.assertEqual(ledger["known"], KNOWN)
        self.assertEqual(len(ledger["known"]), 7)
        self.assertEqual(ledger["stances"], sorted(STANCES))
        self.assertNotIn("Sapphire Nightmare Blade", ledger["known"])
        rules = report["card"]["abilities"]
        readied = read("rilvyr-preparation")["warblade_preparation"]["readied"]
        evidence = {x["name"]: x for x in report["transcriptions"]}
        for name in readied:
            self.assertIn(name, rules)
            self.assertEqual(evidence[name]["book"], "Tome of Battle")
        for name in set(KNOWN) - set(readied):
            self.assertNotIn(name, rules)
        self.assertIn("Pearl of Black Doubt", rules)
        self.assertIn("Enter Punishing", rules)
        self.assertIn("Enter Pearl", rules)
        # The compiled file reloads with the same rules and evidence.
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "rilvyr.ready.json"
            out.write_text(json.dumps(report), encoding="utf8")
            again = characters.load(out)
        self.assertEqual(again["card"]["abilities"], rules)
        self.assertEqual(again["qualification"], ledger)

    def test_every_alternate_preparation_compiles_and_reloads(self):
        configurations = 0
        for stance in STANCES:
            for readied in itertools.combinations(KNOWN, 4):
                report = compile_with(selection(readied, stance))
                self.assertTrue(report["ready"], (readied, stance, report["errors"]))
                rules = report["card"]["abilities"]
                self.assertEqual(set(KNOWN) & set(rules), set(readied))
                # Both learned stances stay available through the swift changes.
                self.assertIn("Pearl of Black Doubt", rules)
                self.assertIn("Enter Pearl", rules)
                self.assertIn("Enter Punishing", rules)
                starts = rules.get("Punishing Stance", {}).get("time") == "initial"
                self.assertEqual(starts, stance == "Punishing Stance")
                evidence = {x["name"] for x in report["transcriptions"]}
                self.assertEqual(evidence & set(KNOWN), set(readied))
                self.assertLessEqual(set(STANCES), evidence)
                configurations += 1
        self.assertEqual(configurations, 70)
        for count in range(4):
            report = compile_with(selection(KNOWN[:count]))
            self.assertTrue(report["ready"], report["errors"])

    def test_rejected_preparations_are_reported_by_entry(self):
        for label, (choice, message) in REJECTED_SELECTIONS.items():
            with self.subTest(label):
                report = compile_with(choice)
                self.assertFalse(report["ready"])
                self.assertTrue(any(message in e for e in report["errors"]), report["errors"])

    def test_class_prerequisites_reject_illegal_ledgers(self):
        for label, (classes, ledger, message) in REJECTED_LEDGERS.items():
            with self.subTest(label):
                cls = classes or read("rilvyr")["classes"]
                with self.assertRaisesRegex(ValueError, "^" + message + "$"):
                    q.warblade(cls, ledger, [], 4)
                report = compile_with(selection(["Wall of Blades"]), ledger, classes)
                self.assertFalse(report["ready"])
                self.assertTrue(any(message in e for e in report["errors"]), report["errors"])
        for classes in (dict(fighter=12, warblade=8, monk=1), dict(fighter=12, warblade=9)):
            with self.assertRaisesRegex(ValueError, "unsupported Warblade progression"):
                q.warblade(classes, LEDGER, [], 4)
        # Readied limit from the class table: three below Warblade 5.
        early = [s for s in LEDGER if s["level"] <= 4]
        known = sorted(s["learn"] for s in early if s["learn"] not in STANCES)
        q.warblade(dict(fighter=12, warblade=4), early, known[:3], 4)
        with self.assertRaisesRegex(ValueError, "illegal preparation"):
            q.warblade(dict(fighter=12, warblade=4), early, known[:4], 4)
        with self.assertRaisesRegex(ValueError, "illegal preparation"):
            q.warblade(read("rilvyr")["classes"], LEDGER, KNOWN[:4], 3)

    def test_live_resolver_accepts_readied_and_rejects_unreadied(self):
        keys = {v: k for k, v in pit.MANEUVERS.items()}
        for stance in "PD":
            for readied in itertools.combinations(KNOWN, 4):
                school = stance + "-" + "".join(keys[n] for n in readied)
                cards = pit.prepare("measured", school)
                self.assertTrue(cards[1]["ready"], cards[1]["errors"])
                rules = cards[1]["rules"]
                for name in KNOWN:
                    self.assertEqual(name in rules, name in readied, (school, name))
                if "Quicksilver Motion" in readied:
                    continue
                s = r.start(cards, pit.actors(cards, 100), 3, True)
                s["order"] = [1, 0]
                with self.assertRaises(ValueError):
                    r.step(s, dict(move=[5, 0, 0], main="pass", swift="pass",
                                   stride="Quicksilver Motion"))
        cards = pit.prepare("measured", "P-QMIS")
        s = r.start(cards, pit.actors(cards, 100), 3, True)
        s["order"] = [1, 0]
        state, _ = r.step(s, dict(move=[5, 0, 0], main="pass", swift="pass",
                                  stride="Quicksilver Motion"))
        self.assertIn("Quicksilver Motion", state["units"][1]["spent"])


class NativeRepertoire(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cargo"), "Rust unavailable")
    def test_native_validator_matches_reference(self):
        root = ROOT / "native"
        subprocess.run(["cargo", "build", "--locked"], cwd=root, check=True)
        exe = root / "target/debug" / (
            "new-path-kernel.exe" if os.name == "nt" else "new-path-kernel"
        )
        classes = read("rilvyr")["classes"]
        cases = [(classes, LEDGER, list(p), 4) for p in itertools.combinations(KNOWN, 4)]
        cases += [(classes, LEDGER, ["Sapphire Nightmare Blade"], 4),
                  (classes, LEDGER, KNOWN[:5], 4),
                  (classes, LEDGER, ["Wall of Blades"] * 2, 4),
                  (classes, LEDGER, KNOWN[:4], 3)]
        cases += [(c or classes, ledger, [], 4) for c, ledger, _ in REJECTED_LEDGERS.values()]

        def outcome(args):
            try:
                result = q.warblade(*copy.deepcopy(args))
            except ValueError as exc:
                return "error", str(exc)
            return "ok", json.dumps(result, sort_keys=True)

        reference = [outcome(a) for a in cases]
        self.assertIsNone(fused_round._transition_backend.get())
        with bridge.native(exe):
            native = [outcome(a) for a in cases]
        self.assertEqual(native, reference)
        self.assertEqual(sum(x[0] == "ok" for x in native), 35)


if __name__ == "__main__":
    unittest.main()
