"""Check whether holding the last reaction helps Rilvyr.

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
    print("# Should Rilvyr reserve his last reaction?\n")
    print(
        "Measured pit, five feet, default preparation, adaptive revision 2. Seeds 82000–82249 are paired. Reserve declines paid before-attack reactions when a paid save reroll is available and only one reaction remains. It cannot see future rolls. Counts are executions.\n"
    )
    print(
        "| Policy | Rilvyr wins | Arik wins | Wall of Blades | Iron Heart Focus | Recover | Stuns applied |\n|---|---:|---:|---:|---:|---:|---:|"
    )
    paired = [[], []]
    for reserve in (False, True):
        tally = Counter()
        for seed in range(82000, 82250):
            state, logs = pit.fight(
                cards,
                "measured",
                "default",
                5,
                seed,
                adaptive=True,
                trace=True,
                revision=2,
                reserve_save=reserve, kernel=False
            )
            paired[int(reserve)].append(state["winner"])
            tally[state["winner"]] += 1
            tally.update(pit.monk_audit(logs))
            tally.update(
                e["ability"]
                for t in logs
                for e in t["events"]
                if e.get("actor") == 1 and "ability" in e
            )
        print(
            "| "
            + " | ".join(
                map(
                    str,
                    ["Reserve" if reserve else "Default"]
                    + [
                        tally[k]
                        for k in [
                            "Rilvyr",
                            "Arik",
                            "Wall of Blades",
                            "Iron Heart Focus",
                            "Recover",
                            "Stun applied",
                        ]
                    ],
                )
            )
            + " |"
        )

    print("\n## Matched winners\n")
    for (a, b), n in sorted(Counter(zip(*paired)).items()):
        print(f"- Default {a}, reserve {b} — {n}")


if __name__ == "__main__":
    run()
