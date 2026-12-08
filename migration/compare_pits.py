"""Require complete Python/native equality for the scoped pit fixtures.

A transition-level check: each fight runs on the Python roster resolver
(``pit.fight(kernel=False)``, the reference), once alone and once with its
scheduler and critical transitions answered by the kernel, and the two must be
equal. Whole kernel turns (the default step) are compared with the reference by
``migration/release_check.py`` and ``tests/test_native_seeded.py``.
"""

import argparse, sys, json
from collections import Counter
from pathlib import Path

if __package__:
    from .divergence import paired
else:
    from divergence import paired

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def compare_restraint(exe):
    """Cross-check a knockout on the normal turn and on a movement opportunity."""
    cards = pit.prepare("measured", "default", weapon_disarm=True)
    for window in ("main", "opportunity"):
        def resolve():
            state = pit.r.start(cards, pit.actors(cards, 5), 1, scoped=True)
            state["units"][1]["form"] = "empty"
            state["dropped"] = {"Rilvyr": {"widow": [5, 0, 0], "reserve_sword": [5, 0, 0]}}
            arik = state["units"][0]["native"]
            arik["nonlethal"] = arik["hp"] - 1
            if window == "main":
                state["order"] = [1, 0]
                plan = dict(main="auto", swift="pass")
            else:
                state["order"] = [0, 1]
                plan = dict(move=[-10, 0, 0], main="pass", swift="pass")
            return pit.r.step(state, plan)

        (result, _), n = paired(pit.r, resolve, dict(window=window, seed=1), exe)
        arik = result["units"][0]["native"]
        if result["winner"] != "Rilvyr" or arik["nonlethal"] <= arik["hp"] or arik["hp"] <= 0:
            raise ValueError("expected a living, unconscious target")
        print(json.dumps(dict(restraint=window, checkpoints=n, winner=result["winner"])))


def run(exe, count, weapon_disarm=False):
    if weapon_disarm:
        compare_restraint(exe)
    if count < 1:
        raise ValueError("positive count required")
    for mode in ("measured", "open", "bound"):
        cards = pit.prepare(mode, "default", weapon_disarm=weapon_disarm)

        def fight(seed):
            return pit.fight(cards, mode, "default", 5, seed, kernel=False)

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
