"""Require complete Python/native equality for the scoped pit fixtures."""

import argparse, sys, json
from collections import Counter
from pathlib import Path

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
                if actual != ref:
                    for j, (a, b) in enumerate(zip(actual[1], ref[1])):
                        if a != b:
                            raise ValueError((mode, i, "first different turn", j + 1))
                    raise ValueError((mode, i, "length or final state"))
                wins[actual[0]["winner"] or "unresolved"] += 1
                monk.update(pit.monk_audit(actual[1]))
        print(json.dumps(dict(mode=mode, matched=count, winners=wins, monk=monk)))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("exe", type=Path)
    p.add_argument("--count", type=int, default=100)
    a = p.parse_args()
    run(a.exe.resolve(), a.count)
