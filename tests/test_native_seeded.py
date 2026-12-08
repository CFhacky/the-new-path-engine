"""Tape-less kernel turns: the reference's seeded dice, kept sheets, the pit.

Without a retained tape the reference rolls
``random.Random(f"{seed}/ability/{index}").randint(1, n)``; the kernel turn
rolls the same dice. A caller stepping one encounter can send its compiled
sheets once and name them afterwards. ``pit.fight(kernel=True)`` runs every
turn of a scripted pit fight on the kernel and must equal the Python fight.
"""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import combat_log as cl, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402


def dumps(x):
    return json.dumps(x, sort_keys=True)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class SeededKernelTurn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        cls.sheets = {mode: pit.prepare(mode, "default") for mode in ("measured", "open", "bound")}

    def test_pit_fights_match_the_reference(self):
        turns = 0
        for mode, sheets in self.sheets.items():
            for seed in range(5):
                with self.subTest(mode=mode, seed=seed):
                    python = pit.fight(sheets, mode, "default", 5, seed, kernel=False)
                    with bridge.native(self.exe):
                        native = pit.fight(sheets, mode, "default", 5, seed, kernel=True)
                    self.assertEqual(dumps(python), dumps(native))
                    turns += len(native[1])
        self.assertGreater(turns, 60)

    def opening(self, seed=3):
        sheets = self.sheets["measured"]
        return r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)

    def test_seed_forms(self):
        for seed in (3, "seven"):
            state = self.opening()
            state["seed"] = seed
            with self.subTest(seed=seed), bridge.native(self.exe):
                self.assertEqual(dumps(r.step(copy.deepcopy(state))), dumps(bridge.turn(copy.deepcopy(state))))
        state = self.opening()
        state["seed"] = 1.5
        with bridge.native(self.exe), self.assertRaisesRegex(bridge.Unsupported, "dice seed"):
            bridge.turn(state)

    def ask(self, *turns):
        lines = "".join(json.dumps(dict(version=1, scope="simulation", turn=t)) + "\n" for t in turns)
        proc = subprocess.run([str(self.exe)], input=lines, capture_output=True, text=True, check=True)
        return [json.loads(x) for x in proc.stdout.splitlines()]

    def test_kept_sheets_protocol(self):
        state = self.opening()
        slim = {k: v for k, v in state.items() if k != "sheets"}
        full, kept, echoed = self.ask(
            dict(state=state, plan={}, keep_sheets="a"),
            dict(state=slim, plan={}, kept_sheets="a"),
            dict(state=slim, plan={}, kept_sheets="a", echo_static=True),
        )
        self.assertEqual(full, kept)
        self.assertEqual(echoed["state"]["sheets"], json.loads(json.dumps(state["sheets"])))
        refused = self.ask(
            dict(state=slim, plan={}, kept_sheets="a"),
            dict(state=state, plan={}, keep_sheets="a"),
            dict(state=slim, plan={}, kept_sheets="b"),
            dict(state=state, plan={}, kept_sheets="a"),
            dict(state=state, plan={}, keep_sheets=1),
        )
        self.assertEqual(refused[0]["error"], "kept sheets not found")
        self.assertNotIn("error", refused[1])
        self.assertEqual(refused[2]["error"], "kept sheets not found")
        self.assertEqual(refused[3]["error"], "kept_sheets replaces the state's sheets")
        self.assertEqual(refused[4]["error"], "keep_sheets must be a string")

    def test_shared_and_unordered_bridge(self):
        state = self.opening()
        with bridge.native(self.exe):
            ordered = bridge.turn(copy.deepcopy(state))
            shared = bridge.turn(state, shared_sheets=True, ordered=False)
            again = bridge.turn(shared[0], shared_sheets=True, ordered=False)
            # An equal copy of the kept sheets is recognised, not resent.
            copied = bridge.turn(copy.deepcopy(shared[0]), shared_sheets=True)
        self.assertIs(shared[0]["sheets"], state["sheets"])
        self.assertIs(again[0]["sheets"], state["sheets"])
        self.assertEqual(dumps(ordered), dumps(shared))
        self.assertEqual(list(ordered[0]), list(r.step(copy.deepcopy(state))[0]))
        self.assertEqual(dumps(copied), dumps(r.step(copy.deepcopy(shared[0]))))

    def test_unordered_trace_replay(self):
        # Kernel-ordered checkpoints replay every committed trace: combat_log
        # compares them as data, and modifier records keep Python's order.
        step = lambda s, p: bridge.turn(s, p, shared_sheets=True, ordered=False)  # noqa: E731
        directory = ROOT / "migration" / "combat_log"
        names = sorted(p.name[:-len(".trace.json")] for p in directory.glob("*.trace.json"))
        self.assertIn("duel-wounds-0", names)
        replayed = 0
        with bridge.native(self.exe, "replay"):
            for name in names:
                trace = json.loads((directory / f"{name}.trace.json").read_text(encoding="utf8"))
                initial = cl.BUILDERS[trace["setup"]["fixture"]](trace["setup"])
                try:
                    check = cl.replay(trace, initial, step)
                except bridge.Unsupported:
                    continue
                with self.subTest(trace=name):
                    self.assertFalse(check["diverged"], check)
                replayed += 1
        self.assertGreaterEqual(replayed, 6)


if __name__ == "__main__":
    unittest.main()
