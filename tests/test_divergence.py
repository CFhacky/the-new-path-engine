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
