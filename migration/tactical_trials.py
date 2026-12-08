"""Paired simulation with per-actor policy switches and an optional full trace.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

import argparse, collections, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def compare(mode, school, count, start, revision):
    cards = pit.prepare(mode, school)
    baseline = {}
    for policy, actors in [("fixed", []), ("Arik", [0]), ("Rilvyr", [1]), ("both", [0, 1])]:
        wins = collections.Counter()
        changes = collections.Counter()
        actions = collections.Counter()
        monk = collections.Counter()
        for seed in range(start, start + count):
            state, logs = pit.fight(
                cards, mode, school, 5, seed, adaptive=actors, revision=revision, kernel=False
            )
            winner = state["winner"] or "unresolved"
            wins[winner] += 1
            baseline.setdefault(seed, winner)
            if baseline[seed] != winner:
                changes[winner] += 1
            monk.update(pit.monk_audit(logs))
            for turn in logs:
                for event in turn["events"]:
                    if "ability" in event:
                        actions[event["ability"]] += 1
        yield dict(
            start=start,
            revision=revision,
            mode=mode,
            school=school,
            policy=policy,
            count=count,
            wins=wins,
            changed_to=changes,
            actions=actions,
            monk=monk,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=100)
    p.add_argument("--modes", nargs="+", default=["measured", "open", "bound"])
    p.add_argument("--school", default="default")
    p.add_argument("--trace", type=int)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--revision", type=int, choices=[1, 2], default=1)
    a = p.parse_args()
    if a.count < 1:
        p.error("positive count required")
    for mode in a.modes:
        if a.trace is not None:
            cards = pit.prepare(mode, a.school)
            state, logs = pit.fight(
                cards, mode, a.school, 5, a.trace, adaptive=True, trace=True, revision=a.revision, kernel=False
            )
            print(json.dumps(dict(mode=mode, seed=a.trace, winner=state["winner"], logs=logs)))
        else:
            for row in compare(mode, a.school, a.count, a.start, a.revision):
                print(json.dumps(row), flush=True)
