"""Paired comparisons for the Milestone 6 policy settings ruled on 7 December 2026.

Each comparison runs the same seeds twice, changing one setting, with both
fighters adaptive and no driver declarations. A changed choice changes which
dice are drawn afterwards, so the comparison reports the first decision that
differs on each seed, with the reasons both runs recorded for it, and not
whole-bout totals alone. Win rates carry a 95% Wilson interval.

The settings and their values are fixed here, before any run:

* ``caution``: Rilvyr at slightly lower caution (-1) against neutral (0).
* ``arik_novice`` and ``rilvyr_novice``: one fighter at the novice tier
  (sheet order) against veteran (cautious ranking); the other stays veteran.
* ``rilvyr_middle``: Rilvyr at the middle tier (plain ranking) against veteran.
* ``familiarity``: Arik already knowing Rilvyr against no prior contact, at
  30 feet, where inspecting is worth a swift action. The ruled default is no
  familiarity for either fighter, so this run only shows the setting works;
  it is a hypothetical and is not a campaign result.

``RULED`` is the setup the rulings give: both veteran, Arik neutral, Rilvyr
slightly lower caution, no familiarity. Usage, from the repository root:

    python migration/owner_settings.py --count 24 --start 5000
"""

import argparse, collections, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import independent_choices as ic

VETERANS = {"Arik": "veteran", "Rilvyr": "veteran"}
RULED = dict(skill=VETERANS, caution={"Rilvyr": -1})
COMPARISONS = {
    "caution": (dict(skill=VETERANS), dict(skill=VETERANS, caution={"Rilvyr": -1})),
    "arik_novice": (dict(skill=VETERANS), dict(skill=dict(VETERANS, Arik="novice"))),
    "rilvyr_novice": (dict(skill=VETERANS), dict(skill=dict(VETERANS, Rilvyr="novice"))),
    "rilvyr_middle": (dict(skill=VETERANS), dict(skill=dict(VETERANS, Rilvyr="middle"))),
    "familiarity": (
        dict(skill=VETERANS, gap=30),
        dict(skill=VETERANS, gap=30, familiar={"Arik": ["Rilvyr"]}),
    ),
}
HYPOTHETICAL = {"familiarity"}


def wilson(wins, n, z=1.96):
    """95% Wilson score interval for a win proportion."""
    if n == 0:
        return (0.0, 1.0)
    p = wins / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def decisions(logs):
    return [e for turn in logs for e in turn["events"] if "decision" in e]


def key(e):
    return (e["decision"], e["actor"], e["legal"], e["preferred"], e["reasons"], e["rejected"])


def first_difference(a, b):
    """Index and both records of the first decision that differs, or None."""
    for k, (x, y) in enumerate(zip(a, b)):
        if key(x) != key(y):
            return k, x, y
    if len(a) != len(b):
        k = min(len(a), len(b))
        return k, (a[k] if k < len(a) else None), (b[k] if k < len(b) else None)
    return None


def run(settings, seeds, cards):
    settings = dict(settings)
    gap = settings.pop("gap", 5)
    return {seed: ic.bout(cards, seed, gap=gap, **settings) for seed in seeds}


def compare(name, count=24, start=5000):
    """One pre-registered comparison over ``count`` seeds."""
    base, variant = COMPARISONS[name]
    cards = ic.pit.prepare("measured", "default")
    seeds = range(start, start + count)
    runs = [run(base, seeds, cards), run(variant, seeds, cards)]
    differences, unresolved = [], 0
    for seed in seeds:
        found = first_difference(decisions(runs[0][seed][1]), decisions(runs[1][seed][1]))
        if found is None:
            continue
        k, x, y = found
        differences.append(dict(seed=seed, index=k, base=x, variant=y))
    results = {}
    for label, r in zip(("base", "variant"), runs):
        winners = collections.Counter(s["winner"] or "unresolved" for s, _, _ in r.values())
        results[label] = {
            name: dict(wins=winners.get(name, 0), interval=wilson(winners.get(name, 0), count))
            for name in ic.ACTORS
        }
        results[label]["unresolved"] = winners.get("unresolved", 0)
    return dict(
        comparison=name,
        hypothetical=name in HYPOTHETICAL,
        count=count,
        start=start,
        seeds_differing=len(differences),
        first_differences=differences,
        wins=results,
    )


def summary(report):
    """The first differing decision per seed, reduced to what changed."""
    rows = []
    for d in report["first_differences"]:
        x, y = d["base"] or {}, d["variant"] or {}
        rows.append(dict(
            seed=d["seed"],
            actor=ic.ACTORS[(x or y)["actor"]],
            window=(x or y)["decision"],
            base=[x.get("preferred"), x.get("reasons", {}).get(x.get("preferred"))],
            variant=[y.get("preferred"), y.get("reasons", {}).get(y.get("preferred"))],
            changed_reasons={
                n: [x.get("reasons", {}).get(n), y.get("reasons", {}).get(n)]
                for n in set(x.get("reasons", {})) | set(y.get("reasons", {}))
                if x.get("reasons", {}).get(n) != y.get("reasons", {}).get(n)
            },
        ))
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--start", type=int, default=5000)
    p.add_argument("--only", choices=sorted(COMPARISONS))
    a = p.parse_args()
    if a.count < 1:
        p.error("positive count required")
    out = {}
    for name in [a.only] if a.only else COMPARISONS:
        r = compare(name, a.count, a.start)
        out[name] = dict(
            hypothetical=r["hypothetical"], seeds_differing=r["seeds_differing"],
            wins=r["wins"], first_differences=summary(r),
        )
    print(json.dumps(out, indent=2))
