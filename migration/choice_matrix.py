"""Validate Arik's and Rilvyr's independent choices across the Milestone 6 axes.

Every variant below changes one input from its base, with both fighters
adaptive and no driver declarations. The variants and their bases are fixed
here, before any run. Each runs the same seeds and reports:

* the audit of ``independent_choices.tally``: driver keys, decision windows,
  reasons, refusals, resolution, opening opportunities and Wall of Blades;
* the options each fighter was offered or refused, by name;
* the first decision per seed that differs from its base, with both runs'
  recorded reasons (``owner_settings.first_difference``);
* the winners, with a 95% Wilson interval.

Axes (rulings of 7 December 2026, ``GM_RULINGS_REQUIRED.md``):

* personality: combat caution. The ruled setup is Arik neutral and Rilvyr one
  step lower. ``neutral`` removes Rilvyr's step; ``arik_lower`` gives Arik one,
  which the rulings do not, so it is hypothetical.
* skill: the novice (sheet order), middle (plain ranking) and veteran
  (cautious ranking) tiers, per fighter, against the ruled veterans.
* training: Rilvyr's alternative preparations (``pit.SETS``).
* intelligence: Arik's card without the contest entry Rilvyr reads an opening
  from, so the opening Rilvyr tests is never there to find.
* familiarity: one or both fighters already knowing the other, at 30 feet,
  against no prior contact at 30 feet. The ruled default is none, so these are
  hypothetical.
* crossed: a skill tier with another preparation.

Reference run: the Python roster resolver, as in ``independent_choices``.
Usage, from the repository root:

    python migration/choice_matrix.py --count 24 --start 5000
"""

import argparse, collections, copy, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import independent_choices as ic
import owner_settings as osx

V, RULED = osx.VETERANS, osx.RULED
FAR = dict(RULED, gap=30)


def hidden_opening(cards):
    cards = copy.deepcopy(cards)
    for c in cards:
        c["card"].pop("contests", None)
    return cards


# name: (axis, base, settings, hypothetical). A base of None is the ruled setup.
VARIANTS = {
    "ruled": ("personality", None, RULED, False),
    "neutral": ("personality", "ruled", dict(skill=V), False),
    "arik_lower": ("personality", "ruled", dict(RULED, caution={"Arik": -1, "Rilvyr": -1}), True),
    "arik_novice": ("skill", "ruled", dict(RULED, skill=dict(V, Arik="novice")), False),
    "rilvyr_novice": ("skill", "ruled", dict(RULED, skill=dict(V, Rilvyr="novice")), False),
    "both_novice": ("skill", "ruled", dict(RULED, skill={"Arik": "novice", "Rilvyr": "novice"}), False),
    "arik_middle": ("skill", "ruled", dict(RULED, skill=dict(V, Arik="middle")), False),
    "rilvyr_middle": ("skill", "ruled", dict(RULED, skill=dict(V, Rilvyr="middle")), False),
    "both_middle": ("skill", "ruled", dict(RULED, skill={"Arik": "middle", "Rilvyr": "middle"}), False),
    "mind": ("training", "ruled", dict(RULED, school="mind"), False),
    "mobile": ("training", "ruled", dict(RULED, school="mobile"), False),
    "punishing": ("training", "ruled", dict(RULED, school="punishing"), False),
    "hidden_opening": ("intelligence", "ruled", dict(RULED, cards=hidden_opening), False),
    "far": ("familiarity", None, FAR, False),
    "arik_knows": ("familiarity", "far", dict(FAR, familiar={"Arik": ["Rilvyr"]}), True),
    "rilvyr_knows": ("familiarity", "far", dict(FAR, familiar={"Rilvyr": ["Arik"]}), True),
    "both_know": ("familiarity", "far", dict(FAR, familiar={"Arik": ["Rilvyr"], "Rilvyr": ["Arik"]}), True),
    "novice_punishing": ("crossed", "punishing", dict(RULED, school="punishing", skill=dict(V, Rilvyr="novice")), False),
    "middle_mind": ("crossed", "mind", dict(RULED, school="mind", skill=dict(V, Rilvyr="middle")), False),
}


def bouts(settings, seeds, mode="measured"):
    settings = dict(settings)
    school = settings.pop("school", "default")
    gap = settings.pop("gap", 5)
    cards = ic.pit.prepare(mode, school)
    cards = settings.pop("cards", lambda c: c)(cards)
    run = {seed: ic.bout(cards, seed, gap=gap, mode=mode, school=school, **settings) for seed in seeds}
    return run, dict(gap=gap, school=school, mode=mode)


def offered(run):
    """Option names each fighter had legal, and refused with each reason."""
    out = {name: dict(legal=collections.Counter(), refused=collections.Counter()) for name in ic.ACTORS}
    for _, logs, _ in run.values():
        for turn in logs:
            for e in turn["events"]:
                if "decision" not in e:
                    continue
                a = out[ic.ACTORS[e["actor"]]]
                for n in e["legal"]:
                    a["legal"][n] += 1
                for n, why in e["rejected"].items():
                    a["refused"][f"{n}: {why}"] += 1
    return {name: {k: dict(sorted(c.items())) for k, c in a.items()} for name, a in out.items()}


def reasons(run):
    out = {name: collections.Counter() for name in ic.ACTORS}
    for _, logs, _ in run.values():
        for d in osx.decisions(logs):
            for why in d["reasons"].values():
                out[ic.ACTORS[d["actor"]]][why] += 1
    return {name: dict(c) for name, c in out.items()}


def choices(bout):
    """What the fighters actually chose, in order: windows with no choice are left out."""
    return [(d["decision"], d["actor"], d["preferred"]) for d in osx.decisions(bout[1]) if d["preferred"] is not None]


def matrix(count=24, start=5000, names=None):
    """Every variant (or ``names`` and their bases) over the same seeds."""
    seeds = range(start, start + count)
    wanted = list(names or VARIANTS)
    for name in list(wanted):
        base = VARIANTS[name][1]
        while base and base not in wanted:
            wanted.insert(0, base)
            base = VARIANTS[base][1]
    runs, report = {}, {}
    for name in [n for n in VARIANTS if n in wanted]:
        axis, base, settings, hypothetical = VARIANTS[name]
        runs[name], how = bouts(settings, seeds)
        audit = ic.tally(runs[name], **how)
        differences = []
        if base:
            for seed in seeds:
                found = osx.first_difference(
                    osx.decisions(runs[base][seed][1]), osx.decisions(runs[name][seed][1])
                )
                if found:
                    k, x, y = found
                    differences.append(dict(seed=seed, index=k, base=x, variant=y))
        winners = collections.Counter(s["winner"] or "unresolved" for s, _, _ in runs[name].values())
        report[name] = dict(
            axis=axis,
            base=base,
            hypothetical=hypothetical,
            audit=audit,
            offered=offered(runs[name]),
            reasons=reasons(runs[name]),
            seeds_differing=len(differences),
            choices_differing=sum(
                1 for seed in seeds if choices(runs[name][seed]) != choices(runs[base][seed])
            ) if base else 0,
            first_differences=differences,
            wins={
                n: dict(wins=winners.get(n, 0), interval=osx.wilson(winners.get(n, 0), count))
                for n in ic.ACTORS
            },
        )
    return report


def summary(report):
    return {
        name: dict(
            axis=r["axis"], base=r["base"], hypothetical=r["hypothetical"],
            seeds_differing=r["seeds_differing"], choices_differing=r["choices_differing"],
            wins=r["wins"], openings=r["audit"]["openings"], wall=r["audit"]["wall"],
            resolution=r["audit"]["resolution"],
            first_differences=osx.summary(r)[:3],
        )
        for name, r in report.items()
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--start", type=int, default=5000)
    p.add_argument("--only", choices=sorted(VARIANTS), action="append")
    a = p.parse_args()
    if a.count < 1:
        p.error("positive count required")
    print(json.dumps(summary(matrix(a.count, a.start, a.only)), indent=2))
