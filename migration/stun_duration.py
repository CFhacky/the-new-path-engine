"""Compare the ruled stun duration with the unratified alternative.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run():
    cards = pit.prepare("measured", "default")
    print("# Off-turn Stunning Fist duration\n")
    print(
        "Measured pit, default preparation, adaptive revision 2, seeds 5000–5249. next_target_end is the owner's ruling of 7 December 2026 (\"lasts through the targets next turn\") and the default: a mid-turn application lasts through the target's following turn. The unratified current option expires at the end of the affected turn, including one already underway. Both options use the same duration when applied outside the target's turn.\n"
    )
    print(
        "| Duration | Arik wins | Rilvyr wins | Applications | Turns suppressed by stun alone | Overlapping suppression |\n|---|---:|---:|---:|---:|---:|"
    )
    winners = []
    for mode in ("current", "next_target_end"):
        tally = Counter()
        outcomes = []
        for seed in range(5000, 5250):
            state, logs = pit.fight(
                cards,
                "measured",
                "default",
                5,
                seed,
                adaptive=True,
                trace=True,
                revision=2,
                stun_duration=mode, kernel=False
            )
            outcomes.append(state["winner"])
            tally[state["winner"]] += 1
            tally.update(pit.monk_audit(logs))
            for turn in logs:
                for event in turn["events"]:
                    causes = event.get("turn_suppression", [])
                    if "stun.skip" in causes:
                        tally["alone" if len(causes) == 1 else "overlap"] += 1
        winners.append(outcomes)
        print(
            f"| {mode} | {tally['Arik']} | {tally['Rilvyr']} | {tally['Stun applied']} | {tally['alone']} | {tally['overlap']} |"
        )
    changed = [str(i) for i, (a, b) in enumerate(zip(*winners), 5000) if a != b]
    print("\nSeeds with a different winner — " + (", ".join(changed) or "none") + ".")


if __name__ == "__main__":
    run()
