"""Count actual uses and reasons across the held-out duels, including zero-use rules.

Reference run: the fights run on the Python roster resolver
(``pit.fight(kernel=False)``), the rollback reference, not on the default
kernel turn. The kernel's parity with it is checked by
``migration/compare_pits.py`` and ``migration/release_check.py``.
"""

import collections, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit


def run():
    cards = pit.prepare("measured", "default")
    stats = [{n: collections.Counter() for n in c["rules"]} for c in cards]
    openings = collections.Counter()
    failed = []
    applications = []
    reasons = collections.Counter()
    wins = collections.Counter()
    totals, bouts = collections.Counter(), collections.Counter()
    for seed in range(5000, 5250):
        state, logs = pit.fight(
            cards, "measured", "default", 5, seed, adaptive=True, trace=True, revision=2, kernel=False
        )
        wins[state["winner"]] += 1
        observations = pit.monk_audit(logs)
        totals.update(observations)
        bouts.update(k for k, v in observations.items() if v)
        for index, turn in enumerate(logs):
            if any(
                e.get("ability") == "Stunning Fist" and e.get("result") == "applied"
                for e in turn["events"]
            ):
                following = next((t for t in logs[index + 1 :] if t["actor"] == 1), None)
                outcome = "no subsequent Rilvyr turn"
                if following:
                    causes = [
                        reason
                        for event in following["events"]
                        for reason in event.get("turn_suppression", [])
                    ]
                    outcome = ", ".join(causes) or "next turn available"
                    if following["skipped"] and not causes:
                        raise ValueError("unexplained skipped turn")
                applications.append((seed, turn["round"], outcome))
            for e in turn["events"]:
                if e.get("ability") == "Stunning Fist" and e.get("result") == "no trigger":
                    reasons[e["no_trigger_reason"]] += 1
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
    print("## Arik’s Monk progression and actual use\n")
    print(
        "Class levels determine eligibility here. Binding checks the largest explicit Flurry slot list or an exact Quivering Palm rule name. Separate grants require their own evidence. A binding alone does not prove execution.\n"
    )
    print(
        "| Feature | Monk level | Required | Eligible by class | Binding detected |\n|---|---:|---:|---|---|"
    )
    for row in cards[0]["monk_progression"]:
        print("| {feature} | {level} | {required} | {eligible} | {binding} |".format(**row))
    print("\n| Event | Total | Bouts with event |\n|---|---:|---:|")
    for name in sorted(totals):
        print(f"| {name} | {totals[name]} | {bouts[name]} |")
    print(
        "\nFlurry counts extra attack rolls. Dodge and Parry count actual defense rolls. Stunning Fist declarations can fail to trigger a save. A successful application does not establish how many turns were lost. See [Monk evidence](../MONK.md).\n"
    )
    if sum(reasons.values()) != totals["Stun no trigger"]:
        raise ValueError("unexplained Stunning Fist declarations")
    print("## Why Stunning Fist did not trigger\n")
    for reason, count in reasons.most_common():
        print(f"- {reason} — {count}")
    print()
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
    if len(applications) != totals["Stun applied"]:
        raise ValueError("application count mismatch")
    print("\n## Rilvyr’s next scheduled turn after each stun\n")
    print(
        "Multiple causes can suppress the same turn. A fight that ends first provides no evidence of a lost subsequent turn.\n"
    )
    for seed, turn, outcome in applications:
        print(f"- Seed {seed}, application in round {turn} — {outcome}")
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
