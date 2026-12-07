import json, tempfile, unittest
from pathlib import Path
from migration.divergence import compare, difference


class Evidence(unittest.TestCase):
    def test_first_event_and_private_record(self):
        a = dict(turns=[dict(dice=[[20, 4]]), dict(events=[dict(hit=True)])], hp=1)
        b = dict(turns=[a["turns"][0], dict(events=[dict(hit=1)])], hp=2)
        with tempfile.TemporaryDirectory() as folder:
            compare(a, a, {}, __file__, directory=folder)
            self.assertFalse(list(Path(folder).iterdir()))
            with self.assertRaisesRegex(ValueError, "Private replay"):
                compare(a, b, dict(seed=17), __file__, directory=folder)
            record = json.loads(next(Path(folder).iterdir()).read_text(encoding="utf8"))
            self.assertEqual(record["path"], ["turns", 1, "events", 0, "hit"])
            self.assertEqual(record["expected"]["logged_faces_before_turn"], 1)
            self.assertEqual(record["inputs"]["seed"], 17)
            self.assertIn("abilities.py", record["scripts"])

    def test_truncation_and_missing_key(self):
        self.assertEqual(difference([1], [1, 2]), (1,))
        self.assertEqual(difference({}, {"x": None}), ("x",))


class EventEvidence(unittest.TestCase):
    def paired_failure(self, fail=False):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from scripts import event_trace
        from migration.divergence import paired

        class Turn:
            def __init__(self):
                self.s = {"cursor": 17, "units": []}
                self.u, self.d, self.events, self.dice = [], [], [], []

            @event_trace.traced
            def run(self, plan):
                self.s["cursor"] += 1
                self.dice.append([20, 7])
                if fail:
                    raise RuntimeError("injected failure")
                self.s["temporary"] = plan_value.pop()
                self.events.append({"strike": 1})
                self.s.pop("temporary")
                return {"events": self.events}

        plan_value = [2, 1]
        engine = SimpleNamespace(
            event_trace=event_trace, clock=SimpleNamespace(native=lambda *_: nullcontext())
        )
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "Private replay"):
                paired(engine, lambda: Turn().run({}), {"seed": 11}, __file__, directory=folder)
            record = json.loads(next(Path(folder).iterdir()).read_text(encoding="utf8"))
            self.assertEqual(record["expected"]["history"]["initial"]["cursor"], 17)
            self.assertEqual(record["expected"]["cursor"], 18)
            self.assertEqual(record["actual"]["cursor"], 18)
            return record

    def test_transient_difference_survives_identical_endpoint(self):
        record = self.paired_failure()
        self.assertEqual(record["path"], ["turns", 1, "state", "temporary"])
        self.assertEqual(
            record["expected"]["history"]["result"], record["actual"]["history"]["result"]
        )

    def test_both_failures_preserve_cursor_and_traceback(self):
        record = self.paired_failure(True)
        for key in ("expected", "actual"):
            run = record[key]["history"]
            self.assertIn("injected failure", run["failure"]["traceback"])
            self.assertEqual(run["turns"][-1]["kind"], "exception")
