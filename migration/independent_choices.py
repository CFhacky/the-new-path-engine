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
  such as the opponent's last turn or a recognized opening;
* how each preferred choice resolved: the ability that followed it, or the
  recorded opening check that sent the window back for another choice;
* opportunity counts for Rilvyr's opening checks, with the effect of each
  success on Arik's form and on Arik's next main decision;
* each Wall of Blades replacement against the AC of the attack it guarded.

It never changes a sheet, a policy or a rule. Reference run: the bouts step
the Python roster resolver (``roster.Turn.run``), the rollback reference, not
the default kernel turn. Usage, from the repository root:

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


def bout(cards, seed, *, gap=5, revision=2, mode="measured", school="default", **settings):
    """One traced bout. Returns the final state, the turn logs and the driver plans.

    ``settings`` are pit.setup's per-fighter caution, familiar and skill.
    """
    s = pit.setup(cards, gap, seed, adaptive=[0, 1], trace=True, revision=revision, **settings)
    logs, plans = [], []
    while not s["winner"] and s["index"] < 120:
        t = pit.r.Turn(s)
        plan = pit.choose(t, mode, logs)
        plans.append((t.i, sorted(plan)))
        logs.append(t.run(plan))
    return s, logs, plans


def resolve(flat, k, e, resolution, openings, wall):
    """Tally how one event's choice or effect resolved, using only later events."""
    later = flat[k + 1 :]
    if "decision" in e and e["preferred"] is not None and e["decision"] != "hurt":
        # Hurt windows record the primary and additional split twice; the
        # other windows resolve into the actor's next ability or opening event.
        nxt = next(
            (x for x in later if x.get("actor") == e["actor"] and ({"ability", "opening", "decision"} & set(x))),
            None,
        )
        if nxt and nxt.get("ability") == e["preferred"]:
            resolution["resolved"] += 1
        elif nxt and "opening" in nxt and not nxt["slot_spent"]:
            resolution["opening not read, window chose again"] += 1
        elif nxt and "opening" in nxt:
            resolution["resolved"] += 1
        else:
            resolution["unexplained"] += 1
    if "opening" in e:
        openings["checked"] += 1
        openings["recognized"] += bool(e["recognized"])
        openings["read"] += bool(e["slot_spent"])
        if "pool" in e:
            openings["opponent rerolled"] += 1
        if e.get("changed"):
            openings["changed"] += 1
            nxt = next((x for x in later if "transition" in x or "ability" in x), {})
            if nxt.get("actor") == 1 - e["actor"] and nxt.get("reason") == e["opening"]:
                openings["opponent form changed"] += 1
                previous = nxt["previous"]
                main = next(
                    (x for x in later if x.get("decision") == "main" and x["actor"] == 1 - e["actor"]),
                    None,
                )
                if main is not None:
                    gone = [n for n, why in main["rejected"].items() if n.startswith(previous + " ") and why == "wrong form"]
                    openings["opponent's next main refuses the lost form"] += bool(gone)
                    openings["opponent's next main decision"] += 1
    if e.get("effect") == "replace_ac":
        attack = next((x for x in later if "target_ac" in x), None)
        if attack is not None:
            wall["guarded attacks"] += 1
            wall["AC at least the replacement"] += attack["target_ac"] >= e["value"]
            wall["replacement became the AC"] += attack["target_ac"] == e["value"]


def audit(count=24, start=5000, *, gap=5, revision=2, mode="measured", school="default", **settings):
    cards = pit.prepare(mode, school)
    bouts = {
        seed: bout(cards, seed, gap=gap, revision=revision, mode=mode, school=school, **settings)
        for seed in range(start, start + count)
    }
    return tally(bouts, gap=gap, revision=revision, mode=mode, school=school)


def tally(bouts, *, gap=5, revision=2, mode="measured", school="default"):
    """The audit report for bouts already run, keyed by seed in seed order."""
    count, start = len(bouts), min(bouts)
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
    resolution = collections.Counter()
    openings = collections.Counter()
    wall = collections.Counter()
    for seed, (state, logs, plans) in bouts.items():
        winners[state["winner"] or "unresolved"] += 1
        for i, keys in plans:
            for k in keys:
                per[ACTORS[i]]["driver_keys"][k] += 1
        sequence = {0: [], 1: []}
        flat = [e for turn in logs for e in turn["events"]]
        for k, e in enumerate(flat):
            resolve(flat, k, e, resolution, openings, wall)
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
        winners=dict(winners), resolution=dict(resolution), openings=dict(openings),
        wall=dict(wall), actors={},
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
