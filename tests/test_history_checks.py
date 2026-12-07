import contextlib
import io
import subprocess
import unittest
from unittest.mock import patch

from migration import check_histories as histories


class HistoryChecks(unittest.TestCase):
    def test_failure_is_private_and_does_not_suppress_other_cases(self):
        items = list(histories.cases("a", "b", histories.ROOT, "kernel"))
        runs = [
            subprocess.CalledProcessError(1, ["SENSITIVE_FIXTURE"]),
            subprocess.CompletedProcess([], 0, '{"dice":1005,"events":["SENSITIVE_FIXTURE"]}'),
            subprocess.CompletedProcess([], 0, "SENSITIVE_FIXTURE"),
            subprocess.CompletedProcess([], 0, '{"mode":"replay","dice":382,"rounds":13}\n'
                                               '{"shared_strikes":17}'),
        ]
        output = io.StringIO()
        with patch.object(subprocess, "run", side_effect=runs) as run:
            with contextlib.redirect_stdout(output):
                self.assertEqual(histories.verify(items), 1)
        self.assertEqual(run.call_count, 4)
        self.assertIn("Bankai passed", output.getvalue())
        self.assertEqual(output.getvalue().count("FAILED"), 3)
        self.assertNotIn("SENSITIVE_FIXTURE", output.getvalue())
