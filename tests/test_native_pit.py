"""The Arik and Rilvyr pit on the kernel turn: a ratchet.

The committed pit trace replays on the kernel up to the first step it does
not resolve yet. Every attempt before that step must match the reference in
events, dice, costs, next state and cursor, and the step must stop with the
named unsupported reason pinned here. Widening the kernel moves the pin
forward; a regression moves it back and fails.
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

TRACE = ROOT / "migration" / "combat_log" / "pit-5001.trace.json"
# (attempts matched before the first unsupported step, its reason), or None
# once the whole pit replays on the kernel.
PIN = None


def prefix(trace, state):
    """Replay on the kernel. Return (attempts matched, unsupported reason or None, result)."""
    calls = []

    def step(s, plan):
        calls.append(plan)
        return bridge.turn(s, plan)

    try:
        result = cl.replay(trace, state, step=step)
    except bridge.Unsupported as exc:
        return len(calls) - 1, str(exc), None
    return len(calls), None, result


@unittest.skipUnless(NATIVE, "native kernel not built")
class KernelPit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_pit_replays_to_the_pinned_step(self):
        trace = json.loads(TRACE.read_text(encoding="utf-8"))
        with bridge.native(self.exe, "replay"):
            matched, reason, result = prefix(trace, cl.pit_state(trace["setup"]))
        if PIN is None:
            self.assertIsNone(reason, f"attempt {matched}")
        if reason is None:
            self.assertFalse(result["diverged"], result)
            self.assertEqual(matched, len(trace["attempts"]))
        else:
            self.assertEqual((matched, reason), PIN)


if __name__ == "__main__":
    unittest.main()
