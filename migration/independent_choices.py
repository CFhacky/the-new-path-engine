"""Audit Arik's and Rilvyr's adaptive choices across seeds, with no scripted declarations.

Each bout runs the pit with both actors adaptive and the choice trace on. The
audit then records the following for each actor:

* every plan the pit driver supplied (the only non-policy input);
* every decision window, with its legal options, refused options and their
  reasons, and the reason recorded for each legal option;
* the distinct main and swift choice sequences across seeds;
* the decisions where the policy overrode sheet order or declined a legal
  option;
* the reasons that rely on information the actor observed during the bout,
  such as the opponent's last turn or a recognized opening.

It never changes a sheet, a policy or a rule. Usage, from the repository root:

    python migration/independent_choices.py --count 24 --start 5000
"""

import argparse, collections, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/characters"))
import pit

ACTORS = ("Arik", "Rilvyr")
# Movement keys only. Any other key in a driver plan is a scripted declaration.
ROUTE = {"move", "path", "shadow", "stride"}
# Reasons that depend on what the actor has observed during the bout,
# as opposed to its own sheet, resources or health.
OBSERVED = {
    "preserve main action under pressure": "the opponent's turns since the actor's last turn",
    "test the observed opening": "an opening recognized in the opponent's defense",
    "observed spell resistance exceeds maximum check": "an inspected spell resistance",
}


def bout(cards, seed, *, gap=5, revision=2, mode="measured", school="default"):
    """One traced bout. Returns the final state, the turn logs and the driver plans."""
    s = pit.setup(cards, gap, seed, adaptive=[0, 1], trace=True, revision=revision)
    logs, plans = [], []
    while not s["winner"] and s["index"] < 120:
        t = pit.r.Turn(s)
        plan = pit.choose(t, mode, logs)
        plans.append((t.i, sorted(plan)))
        logs.append(t.run(plan))
    return s, logs, plans


def audit(count=24, start=5000, *, gap=5, revision=2, mode="measured", school="default"):
    cards = pit.prepare(mode, school)
    per = {
        name: dict(
            decisions=collections.Counter(),
            chosen=collections.Counter(),
            refused=collections.Counter(),
            declined=collections.Counter(),
            overrode_sheet_order=0,
            unexplained_legal=0,
            unexplained_refusal=0,
            observed=collections.Counter(),
            sequences=set(),
            driver_keys=collections.Counter(),
        )
        for name in ACTORS
    }
    winners = collections.Counter()
    for seed in range(start, start + count):
        state, logs, plans = bout(cards, seed, gap=gap, revision=revision, mode=mode, school=school)
        winners[state["winner"] or "unresolved"] += 1
        for i, keys in plans:
            for k in keys:
                per[ACTORS[i]]["driver_keys"][k] += 1
        sequence = {0: [], 1: []}
        for turn in logs:
            for e in turn["events"]:
                if "decision" not in e:
                    continue
                a = per[ACTORS[e["actor"]]]
                w = e["decision"]
                a["decisions"][w] += 1
                for name, why in e["rejected"].items():
                    a["refused"][why] += 1
                    if not why:
                        a["unexplained_refusal"] += 1
                if e["preferred"] is not None:
                    a["chosen"][f"{w}: {e['preferred']}"] += 1
                for name in e["legal"]:
                    if name not in e["reasons"] and w in ("main", "swift"):
                        a["unexplained_legal"] += 1
                    if name != e["preferred"]:
                        a["declined"][w] += 1
                if e["legal"] and e["preferred"] != e["legal"][0]:
                    a["overrode_sheet_order"] += 1
                for why in e["reasons"].values():
                    if why in OBSERVED:
                        a["observed"][why] += 1
                if w in ("main", "swift"):
                    sequence[e["actor"]].append([w, e["preferred"]])
        for i in (0, 1):
            per[ACTORS[i]]["sequences"].add(json.dumps(sequence[i]))
    report = dict(
        count=count, start=start, gap=gap, revision=revision, mode=mode, school=school,
        winners=dict(winners), actors={},
    )
    for name, a in per.items():
        report["actors"][name] = dict(
            decisions=dict(a["decisions"]),
            chosen=dict(sorted(a["chosen"].items())),
            refused=dict(sorted(a["refused"].items())),
            declined=dict(a["declined"]),
            overrode_sheet_order=a["overrode_sheet_order"],
            unexplained_legal=a["unexplained_legal"],
            unexplained_refusal=a["unexplained_refusal"],
            observed=dict(a["observed"]),
            distinct_sequences=len(a["sequences"]),
            driver_keys=dict(a["driver_keys"]),
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--start", type=int, default=5000)
    p.add_argument("--gap", type=int, default=5)
    p.add_argument("--revision", type=int, choices=(1, 2), default=2)
    p.add_argument("--school", default="default", choices=sorted(pit.SETS))
    a = p.parse_args()
    if a.count < 1:
        p.error("positive count required")
    print(json.dumps(audit(a.count, a.start, gap=a.gap, revision=a.revision, school=a.school), indent=2))
