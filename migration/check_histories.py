"""Run all four private regressions independently. Only emit aggregate receipts."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def cases(retsu, bankai, dragons, kernel):
    yield "Retsu", ["migration/compare_rehearsal.py", retsu, kernel], (230, 132)
    yield "Bankai", ["examples/roster/bankai.py", bankai], (1005,)
    for name, path, dice, rounds in (
        ("F002", dragons, 371, 5),
        ("Intervention", dragons / "intervention", 382, 13),
    ):
        yield name, ["scripts/replay_dragon.py", path], (dice, rounds, 18)


def receipt(name, output):
    if name == "Retsu":
        match = re.fullmatch(r"Matched (\d+) faces \[[^\n]*\] (\d+) checkpoints", output.strip())
        if not match:
            raise ValueError("missing paired result")
        return tuple(map(int, match.groups()))
    if name == "Bankai":
        return (json.loads(output)["dice"],)
    result, shared = map(json.loads, output.splitlines())
    if result["mode"] != "replay":
        raise ValueError("expected archive replay")
    return result["dice"], result["rounds"], shared["shared_strikes"]


def verify(items):
    failed = False
    for name, args, expected in items:
        try:
            run = subprocess.run(
                [sys.executable, *args], cwd=ROOT, capture_output=True, check=True, text=True
            )
            actual = receipt(name, run.stdout)
            if actual != expected:
                raise ValueError("unexpected counts")
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError):
            print(name, "FAILED. Run the individual command privately for details.")
            failed = True
        else:
            print(name, "passed", *actual)
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("retsu", "bankai", "dragons", "kernel"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    sys.exit(verify(cases(*(p.resolve() for p in vars(args).values()))))
