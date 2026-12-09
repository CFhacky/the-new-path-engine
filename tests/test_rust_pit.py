"""``new-path-fight arik rilvyr``: the scripted pit with no Python at run time.

Two oracles. The command's output is ``python fight.py arik rilvyr --seed N``
byte for byte (the opening, combat_log.pit_state, and the planner,
combat_log.pit_planner over pit.choose, are Rust here). And because the
gap-5 measured pit never leaves reach, the Rust planner is also held to
pit.choose turn by turn on pits that close from a distance, shadow step, and
carry the Weapon Disarm rules (``new-path-fight --pit-plan``).

A handful of seeds run by default; ``NEW_PATH_PIT_SWEEP=1`` runs seeds 0-49.
Skips without cargo.
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import fight  # noqa: E402
import native_gate  # noqa: E402

sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters")]
import combat_log  # noqa: E402
import kernel_bridge  # noqa: E402
import pit  # noqa: E402
import roster as r  # noqa: E402

SEEDS = range(50) if os.environ.get("NEW_PATH_PIT_SWEEP") == "1" else (0, 1, 2, 3, 17)
# Pits whose scripted choices the gap-5 pit never reaches: (setup changes, seeds).
PLANNED = [
    (dict(gap=5), (0,)),
    (dict(gap=40), (0, 1)),
    (dict(gap=150), (0,)),
    (dict(gap=400), (0,)),
    (dict(gap=5, weapon_disarm=True), (0, 1)),
    (dict(gap=100, weapon_disarm=True), (0,)),
    # Quicksilver Motion on the closing move.
    (dict(gap=100, school="mobile"), (0,)),
    # Arik picks a dropped weapon back up.
    (dict(mode="recover", weapon_disarm=True), (1,)),
    (dict(mode="bound", weapon_disarm=True), (1,)),
]
# What no recorded pit reaches is asked of both planners on edited states.
EVERYWHERE = dict(min=[-1000, -50, -50], max=[1000, 50, 50])


def edited(case):
    """Variants of a recorded state: darkness to shadow step through, and
    Rilvyr empty-handed with the reserve sword still worn."""
    state, plan = case["state"], case["plan"]
    if "move" in plan:
        x, to = state["actors"][r.Turn(deepcopy(state)).i]["position"][0], plan["move"][0]
        middle = dict(min=[min(x, to) + 2, -50, -50], max=[min(x, to) + 4, 50, 50])
        for zones in (
            [dict(EVERYWHERE, tags=["dark"])],
            [dict(EVERYWHERE, max=[(x + to) / 2, 50, 50], tags=["dark"])],
            [dict(EVERYWHERE, tags=["dark"]), dict(middle, tags=["no_teleport"])],
            [dict(EVERYWHERE, tags=["dark", "barrier"])],
        ):
            yield dict(deepcopy(state), zones=zones)
    elif "Reserve single" in state["sheets"][1]["rules"] and r.Turn(deepcopy(state)).i == 1:
        empty = deepcopy(state)
        empty["units"][1]["form"] = "empty"
        yield empty
        staggered = deepcopy(empty)
        staggered["units"][1]["native"]["nonlethal"] = staggered["units"][1]["native"]["hp"]
        yield staggered
        lame = deepcopy(empty)
        lame["units"][1]["native"]["crippled"] = ["Arm/Weapon Hand"]
        yield lame
        lost = deepcopy(empty)
        lost.setdefault("dropped", {}).setdefault("Rilvyr", {})["reserve_sword"] = [5, 0, 0]
        yield lost


def python(words):
    """What ``python fight.py <words>`` prints."""
    fight.D35E_NOTES.clear()
    fight.NO_DODGE.clear()
    fight.LEFT_OUT.clear()
    out = fight._Quiet()
    with contextlib.redirect_stdout(out):
        fight.main(list(words))
    return out.getvalue()


def kind(plan):
    """A declaration's shape: its keys, and the main action it names."""
    return " ".join(sorted(plan)) + (": " + plan["main"] if "main" in plan else "")


def recorded(setup):
    """Every (state, mode, disarmed, plan) pit.choose answered in one pit."""
    cases, more = [], []

    def planner(state, history):
        logs = [dict(events=[x["event"] for x in e["events"] if "event" in x])
                for e in history if e["kind"] == "turn"]
        plan = pit.choose(r.Turn(deepcopy(state)), setup["mode"], logs)
        disarmed = any(e.get("ability") == "Weapon Disarm" for turn in logs for e in turn["events"])
        cases.append(dict(state=deepcopy(state), mode=setup["mode"], disarmed=disarmed, plan=plan))
        if len(cases) <= 6:
            for other in edited(cases[-1]):
                more.append(dict(state=other, mode=setup["mode"], disarmed=disarmed,
                                 plan=pit.choose(r.Turn(deepcopy(other)), setup["mode"], logs)))
        return [plan]

    state = combat_log.pit_state(setup)
    try:
        combat_log.record(deepcopy(state), planner, limit=60)
    except kernel_bridge.Unsupported:
        del cases[:], more[:]
        combat_log.record(state, planner, limit=60, step=r.step)
    return cases + more


@unittest.skipUnless(native_gate.NATIVE, "Rust unavailable")
class RustPit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kernel = native_gate.kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel))
        cls.exe = kernel.with_name("new-path-fight" + kernel.suffix)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.index = fight.export_fighters(cls.dir, ["arik", "rilvyr"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rust(self, *words):
        return subprocess.run([str(self.exe), "--fighters", str(self.dir), *words], capture_output=True)

    def test_the_pit_prints_what_fight_py_prints(self):
        self.assertEqual(self.index["failed"], {})
        for seed in SEEDS:
            with self.subTest(seed=seed):
                words = ["arik", "rilvyr", "--seed", str(seed)]
                want = python(words)
                done = self.rust(*words)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf8", "replace"))
                self.assertEqual(done.stdout.decode("utf8"), want)
                self.assertIn(f"arik vs rilvyr, seed {seed}, on the Rust kernel", want)

    def test_a_count_prints_the_pit_win_table(self):
        words = ["arik", "rilvyr", "--seed", "0", "--count", "3"]
        done = self.rust(*words)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf8", "replace"))
        cut = lambda t: t.split(" Time: ")[0]  # noqa: E731
        self.assertEqual(cut(done.stdout.decode("utf8")), cut(python(words)))

    def test_only_arik_first_is_the_scripted_pit(self):
        # fight.pit_pair: "rilvyr arik" is an ordinary fight with the approach planner.
        for seed in (0, 1):
            words = ["rilvyr", "arik", "--seed", str(seed)]
            done = self.rust(*words)
            want = python(words)
            if "on the Python reference" in want:
                self.assertEqual(done.returncode, 2, seed)
                continue
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf8", "replace"))
            self.assertEqual(done.stdout.decode("utf8"), want)

    def test_the_planner_declares_what_pit_choose_declares(self):
        seen = Counter()
        for changes, seeds in PLANNED:
            for seed in seeds:
                with self.subTest(setup=changes, seed=seed):
                    cases = recorded(dict(combat_log.SAMPLE, seed=seed, **changes))
                    self.assertTrue(cases)
                    path = self.dir / "cases.json"
                    path.write_text(json.dumps(dict(cases=[{k: c[k] for k in ("state", "mode", "disarmed")}
                                                           for c in cases])), encoding="utf8")
                    done = self.rust("--pit-plan", str(path))
                    self.assertEqual(done.returncode, 0, done.stderr.decode("utf8", "replace"))
                    got = json.loads(done.stdout.decode("utf8"))
                    self.assertEqual(len(got), len(cases))
                    for k, (case, plan) in enumerate(zip(cases, got)):
                        # The text, so that 5 and 5.0 differ.
                        self.assertEqual(json.dumps(plan, sort_keys=True),
                                         json.dumps(case["plan"], sort_keys=True), (changes, seed, k))
                        seen[kind(case["plan"])] += 1
        # The scripted choices these pits must reach.
        for wanted in ("", "move", "move stride", "shadow", "retrieve", "main retrieve: storm single",
                       "main target: Weapon Disarm", "form main target: Reserve single",
                       "form main target: pass"):
            self.assertIn(wanted, seen, dict(seen))
        self.__class__.seen = seen


if __name__ == "__main__":
    unittest.main()
