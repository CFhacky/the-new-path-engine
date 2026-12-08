"""Reproduce a paired, hypothetical comparison of Stunning Fist timing.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

from pathlib import Path
from collections import Counter
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run():
    cards = pit.prepare("measured", "default")
    counts = [Counter(), Counter()]
    changes = Counter()
    flipped = []
    for seed in range(81000, 81250):
        winners = []
        for delay, total in enumerate(counts):
            state, logs = pit.fight(
                cards,
                "measured",
                "default",
                5,
                seed,
                adaptive=True,
                revision=2,
                delay_stun=bool(delay), kernel=False
            )
            total.update(pit.monk_audit(logs))
            winner = state["winner"] or "unresolved"
            winners.append(winner)
            total[winner] += 1
        changes[tuple(winners)] += 1
        if winners[0] != winners[1]:
            flipped.append(str(seed))
    print("# When should Arik declare Stunning Fist?\n")
    print(
        "Measured pit, default preparation, adaptive revision 2, five feet apart. Each policy uses seeds 81000–81249. The alternative waits within a routine until a Parry roll or the last equally accurate or better slot. Single attacks remain eligible immediately. Declaration precedes the attack roll. Later dice can diverge. These are hypothetical results.\n"
    )
    print("| Outcome | Immediate | Wait |\n|---|---:|---:|")
    for k in [
        "Arik",
        "Rilvyr",
        "unresolved",
        "Stunning Fist",
        "Stun no trigger",
        "Stun saved",
        "Stun applied",
        "Flurry damaging",
        "Dodge success",
    ]:
        print(f"| {k} | {counts[0][k]} | {counts[1][k]} |")
    print("\n## Winners by matched seed\n")
    for (first, second), n in sorted(changes.items()):
        print(f"- Immediate {first}, wait {second} — {n}")

    print("\nChanged winners on seeds " + ", ".join(flipped))


if __name__ == "__main__":
    run()
