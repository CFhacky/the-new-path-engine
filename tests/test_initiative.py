import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import initiative as t


class Ready(unittest.TestCase):
    def test_rehearsal(self):
        s = t.start(["Retsu", "Aspect", "primary"], 6)
        for trigger in [None, None, "adjacent casting"]:
            t.begin(s)
            t.finish(s, trigger)
        self.assertEqual(t.begin(s), "Retsu")
        with self.assertRaises(ValueError):
            t.interrupt(s, "primary", "movement")
        self.assertFalse(t.interrupt(s, "primary", "adjacent casting")["ordinary"])
        with self.assertRaises(ValueError):
            t.interrupt(s, "primary", "adjacent casting")
        t.finish(s)
        self.assertEqual(t.begin(s), "Aspect")
        t.finish(s)
        self.assertEqual(s["round"], 8)
        self.assertEqual(s["pending"], ["primary", "Retsu", "Aspect"])

    def test_expiry(self):
        s = t.start(["a", "b"])
        t.begin(s)
        t.finish(s, "unused")
        t.begin(s)
        t.finish(s)
        t.begin(s)
        self.assertFalse(s["ready"])
