"""Require complete Python/native equality for the scoped pit fixtures."""

import argparse, sys, json
from collections import Counter
from pathlib import Path

if __package__:
    from .divergence import compare
else:
    from divergence import compare

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run(exe, count):
    if count < 1:
        raise ValueError("positive count required")
    for mode in ("measured", "open", "bound"):
        cards = pit.prepare(mode, "default")

        def fight(seed):
            return pit.fight(cards, mode, "default", 5, seed)

        expected = [fight(i) for i in range(count)]
        wins, monk = Counter(), Counter()
        with pit.r.clock.native(exe):
            for i, ref in enumerate(expected):
                actual = fight(i)
                compare(
                    dict(turns=ref[1], state=ref[0]),
                    dict(turns=actual[1], state=actual[0]),
                    dict(mode=mode, school="default", gap=5, seed=i),
                    exe,
                )
                wins[actual[0]["winner"] or "unresolved"] += 1
                monk.update(pit.monk_audit(actual[1]))
        print(json.dumps(dict(mode=mode, matched=count, winners=wins, monk=monk)))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("exe", type=Path)
    p.add_argument("--count", type=int, default=100)
    a = p.parse_args()
    run(a.exe.resolve(), a.count)
