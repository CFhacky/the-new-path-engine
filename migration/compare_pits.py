"""Require complete Python/native equality for the scoped pit fixtures."""

import argparse, sys, json
from collections import Counter
from pathlib import Path

if __package__:
    from .divergence import paired
else:
    from divergence import paired

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run(exe, count, weapon_disarm=False):
    if count < 1:
        raise ValueError("positive count required")
    for mode in ("measured", "open", "bound"):
        cards = pit.prepare(mode, "default", weapon_disarm=weapon_disarm)

        def fight(seed):
            return pit.fight(cards, mode, "default", 5, seed)

        wins, monk = Counter(), Counter()
        checkpoints = 0
        for i in range(count):
            actual, n = paired(
                pit.r, lambda: fight(i), dict(mode=mode, school="default", gap=5, seed=i), exe
            )
            checkpoints += n
            wins[actual[0]["winner"] or "unresolved"] += 1
            monk.update(pit.monk_audit(actual[1]))
        print(
            json.dumps(
                dict(mode=mode, matched=count, checkpoints=checkpoints, winners=wins, monk=monk)
            )
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("exe", type=Path)
    p.add_argument("--count", type=int, default=100)
    p.add_argument("--weapon-disarm", action="store_true")
    a = p.parse_args()
    run(a.exe.resolve(), a.count, a.weapon_disarm)
