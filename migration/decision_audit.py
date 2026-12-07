"""Count actual uses and reasons across the held-out duels, including zero-use rules."""

import collections, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run():
    cards = pit.prepare("measured", "default")
    stats = [{n: collections.Counter() for n in c["rules"]} for c in cards]
    openings = collections.Counter()
    failed = []
    wins = collections.Counter()
    for seed in range(5000, 5250):
        state, logs = pit.fight(
            cards, "measured", "default", 5, seed, adaptive=True, trace=True, revision=2
        )
        wins[state["winner"]] += 1
        for turn in logs:
            for e in turn["events"]:
                if "decision" in e:
                    actor = stats[e["actor"]]
                    for n in e["legal"]:
                        actor[n]["available"] += 1
                    for n, why in e["rejected"].items():
                        actor[n][why] += 1
                    if e["decision"] == "save" and e["actor"] == 1:
                        failed.append(
                            (
                                seed,
                                turn["round"],
                                e["rejected"].get("Iron Heart Focus", "available"),
                            )
                        )
                if "ability" in e and e["ability"] in stats[e["actor"]]:
                    stats[e["actor"]][e["ability"]]["used"] += 1
                if e.get("opening") == "disarmed":
                    openings["checked"] += 1
                    for k in ("recognized", "slot_spent", "changed"):
                        openings[k] += bool(e.get(k))
                    openings["Luck spent"] += int("replacement" in e)
    print("# What the combatants actually did\n")
    print(
        "Measured pit, cautious policy for both, seeds 5000–5249. These are hypothetical bouts.\n"
    )
    print(" | ".join(f"{k} won {v}" for k, v in wins.items()) + "\n")
    print("## Rilvyr's opening\n")
    for k, v in openings.items():
        label = {
            "checked": "Recognition checks",
            "recognized": "Recognized opportunities",
            "slot_spent": "Disarm contests",
            "changed": "Successful disarms",
            "Luck spent": "Luck rerolls",
        }.get(k, k)
        print(f"- {label} — {v}")
    print("\n## Failed saves and Iron Heart Focus\n")
    for seed, turn, why in failed:
        print(f"- Seed {seed}, round {turn} — {why}")
    print("\n## Decision counts\n")
    print(
        "Available counts policy evaluations, including repeated checks during reactions. Used counts executions. Initial passives are installed outside action selection. A zero can mean the window never arose. The last column gives the most frequent exclusion. Manual choices require an explicit declaration in this profile.\n"
    )
    for index, (card, actor) in enumerate(zip(cards, stats)):
        if index:
            print()
        print("### " + card["card"]["name"] + "\n")
        print(
            "| Ability | Window | Available | Used | Most frequent exclusion |\n|---|---|---:|---:|---|"
        )
        for n, c in sorted(actor.items()):
            a, b = c.pop("available", 0), c.pop("used", 0)
            reason = next((f"{k} ({v})" for k, v in c.most_common()), "")
            print(f"| {n} | {card['rules'][n]['time']} | {a} | {b} | {reason} |")


if __name__ == "__main__":
    run()
