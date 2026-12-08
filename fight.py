#!/usr/bin/env python3
"""Run a fight and read it.

    python fight.py arik rilvyr
    python fight.py arik hobgoblin --seed 7
    python fight.py rilvyr vs hobgoblin dire-rat --count 20

Names before ``vs`` fight names after it. Without ``vs`` the first name fights
the rest. ``python fight.py --list`` shows every name. Arik against Rilvyr is
the dated measured pit with its scripted choices; every other pairing uses
each sheet's own policy. Turns run on the Rust kernel; a state the kernel
refuses runs on the Python reference instead, and the output says so.

Ratified owner terms apply automatically (Death Throes at DC 26). An effect
that still needs a ruling is left out of the fight and listed on an
"unresolved, skipped:" line.

One fight prints a round-by-round log and the winner (``--markdown`` gives the
full combat-log page with dice breakdowns). ``--count N`` runs seeds
``seed`` to ``seed + N - 1`` and prints a win table with timing.
"""

import argparse
import copy
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for extra in (ROOT / "scripts", ROOT / "examples" / "characters", ROOT / "examples" / "roster"):
    sys.path.insert(0, str(extra))

import characters  # noqa: E402
import combat_log  # noqa: E402
import conversion  # noqa: E402
import kernel_bridge  # noqa: E402
import pit  # noqa: E402
import retsu_fresh  # noqa: E402
import roster as r  # noqa: E402

EX = ROOT / "examples" / "characters"
CAMPAIGN = ("arik", "rilvyr")
# name: (sheet files, actor settings). The campaign settings are the ones the
# fresh encounter reproductions use (migration/encounter_repro.py).
FILES = {
    "hobgoblin": ([EX / "controls" / "hobgoblin-warrior.json"], {}),
    "dire-rat": ([EX / "controls" / "dire-rat.json"], {}),
    "evoker": ([EX / "controls" / "evoker.json"], {}),
    "retsu": ([EX / "retsu.json"], dict(living=True, speed=40, regeneration=20, regen_start=2)),
    "force-dragon": ([EX / "force-dragon.json"], dict(living=True, speed=60, reach=15)),
    "arauthator": ([EX / "arauthator.json"], dict(living=True, speed=60, reach=10)),
}
EDITIONS = {
    "pf1-hobgoblin": ("editions/pf1-hobgoblin.json", "editions/pf1-hobgoblin.overlay.json", "editions/pf1-statblock.layout.json"),
    "5e-hobgoblin": ("editions/srd51-hobgoblin.json", "editions/srd51-hobgoblin.overlay.json", "editions/srd51-creature.layout.json"),
    "pf2-hobgoblin-soldier": ("editions/pf2-hobgoblin-soldier.json", "editions/pf2-hobgoblin-soldier.overlay.json", "editions/pf2-foundry-npc.layout.json"),
}
# Owner-ratified scene terms, applied when a sheet carries the trigger unbound.
RATIFIED = {"Death Throes": pit.ratified_death_throes}
UNRESOLVED = re.compile(r"lethal trigger requires (?:spatial )?scene binding: (.+)")


def names():
    return sorted([*CAMPAIGN, *FILES, *EDITIONS])


def campaign():
    reports = pit.prepare("measured", "default")
    people = pit.actors(reports, 5)
    return {"arik": (reports[0], people[0]), "rilvyr": (reports[1], people[1])}


def sheet(name, pit_cards):
    """(compiled report, actor template) for a fighter name."""
    if name in CAMPAIGN:
        report, actor = pit_cards[name]
        return copy.deepcopy(report), copy.deepcopy(actor)
    if name in FILES:
        files, settings = FILES[name]
        actor = copy.deepcopy(settings)
        if name == "retsu":
            # Her ruled spiritual sense for fresh runs (7 December 2026).
            actor["senses"] = retsu_fresh.spiritual_sense()
        return characters.compile_files(files), actor
    if name in EDITIONS:
        source, overlay, layout = (EX / p for p in EDITIONS[name])
        return characters.compile_files([source], overlay, layout), {}
    raise SystemExit(f"unknown fighter {name!r}; try: {', '.join(names())}")


def teams(fighters):
    if "vs" in fighters:
        k = fighters.index("vs")
        a, b = fighters[:k], fighters[k + 1:]
    else:
        a, b = fighters[:1], fighters[1:]
    if not a or not b:
        raise SystemExit("name at least one fighter on each side")
    return a, b


def build(side_a, side_b, seed, gap=5):
    """The opening state, and the effects left out for want of a ruling."""
    pit_cards = campaign() if set(side_a + side_b) & set(CAMPAIGN) else {}
    reports, people, seen = [], [], Counter()
    for team, side, x in (("a", side_a, 0), ("b", side_b, gap)):
        for row, name in enumerate(side):
            report, actor = sheet(name, pit_cards)
            base = report["card"]["name"]
            seen[base] += 1
            label = base + (f" {seen[base]}" if seen[base] > 1 else "")
            actor.update(id=label, team=team, position=[x, 5 * row, 0])
            actor.pop("dodge_target", None)  # the pit names its opponent
            actor.setdefault("speed", 30)
            reports.append(report)
            people.append(actor)
    skipped = []
    for report, actor in zip(reports, people):
        bound = actor.setdefault("lethal_bindings", {})
        omitted = actor.setdefault("omitted_lethal_triggers", {})
        for trigger in report["card"].get("lethal_triggers", {}):
            if trigger in bound or trigger in omitted:
                continue
            if trigger in RATIFIED:
                bound[trigger] = RATIFIED[trigger](report)
            else:
                omitted[trigger] = "needs an owner ruling"
                skipped.append(f"{actor['id']}: {trigger}")
    while True:
        try:
            state = r.start(copy.deepcopy(reports), copy.deepcopy(people), seed, True)
            # The pit's adaptive policy (revision 2) for every fighter.
            pit.settings(state, True, 2, None, None, None)
            return state, skipped
        except ValueError as exc:
            m = UNRESOLVED.search(str(exc))
            if not m:
                raise
            for trigger in m.group(1).split(", "):
                for i, report in enumerate(reports):
                    if trigger in report["card"].get("lethal_triggers", {}):
                        people[i].setdefault("omitted_lethal_triggers", {})[trigger] = "needs an owner ruling"
                        skipped.append(f"{people[i]['id']}: {trigger}")


def approach(state, history):
    """Each sheet's own policy, after stepping toward the nearest enemy it can see."""
    t = r.Turn(copy.deepcopy(state))
    i, people = t.i, t.people
    here = people[i]["position"]
    enemies = [
        j for j in range(len(people))
        if people[j]["team"] != people[i]["team"] and t.present(j) and t.sees(i, j)
    ]
    standing = [j for j in enemies if not t.disabled(j)] or enemies
    if not standing:
        return [{}]
    j = min(standing, key=lambda k: math.dist(here, people[k]["position"]))
    there, reach = people[j]["position"], people[i].get("reach", 5)
    target = dict(target=people[j]["id"])
    gap = math.dist(here, there)
    if gap <= reach + 1e-3:
        return [target, {}]
    # Stop a hair inside reach so rounding never leaves the fighter short.
    travel = min(gap - reach + 0.01, people[i].get("speed", 30))
    dest = [round(a + (b - a) * travel / gap, 3) for a, b in zip(here, there)]
    return [dict(target, move=dest), dict(move=dest), {}]


def pit_pair(side_a, side_b):
    return sorted(side_a + side_b) == ["arik", "rilvyr"] and side_a[0] == "arik"


def run(side_a, side_b, seed, python=False):
    """(trace, final state, unresolved list, engine used)."""
    if pit_pair(side_a, side_b):
        setup = dict(combat_log.SAMPLE, seed=seed)
        state, skipped = combat_log.pit_state(setup), []
        planner = combat_log.pit_planner(setup["mode"], 200)
    else:
        setup = None
        state, skipped = build(side_a, side_b, seed)
        planner = approach
    if python:
        trace, final, _ = combat_log.record(state, planner, setup=setup, step=r.step)
        return trace, final, skipped, "Python reference"
    try:
        trace, final, _ = combat_log.record(copy.deepcopy(state), planner, setup=setup)
        return trace, final, skipped, "Rust kernel"
    except kernel_bridge.Unsupported as exc:
        trace, final, _ = combat_log.record(state, planner, setup=setup, step=r.step)
        return trace, final, skipped, f"Python reference (the kernel refused: {exc})"


def winner(trace, final):
    team = trace["winner"]
    if team is None:
        return "no winner (turn limit)"
    alive = [a["id"] for a, u in zip(final["actors"], final["units"]) if a["team"] == team]
    return team if team not in ("a", "b") else " and ".join(alive)


def prose(trace):
    lines = []
    for a in trace["attempts"]:
        if a["kind"] == "rejected":
            continue
        for action in combat_log.actions(trace, a):
            lines.append(f"Round {a['round']}, {a['actor']}: {action['text']}")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("fighters", nargs="*")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--markdown", action="store_true", help="the full combat-log page")
    p.add_argument("--python", action="store_true", help="the Python reference instead of the kernel")
    p.add_argument("--list", action="store_true")
    args = p.parse_args(argv)
    if args.list or not args.fighters:
        print("Fighters: " + ", ".join(names()))
        return 0
    side_a, side_b = teams([x.lower() for x in args.fighters])
    title = " and ".join(side_a) + " vs " + " and ".join(side_b)
    if args.count == 1:
        trace, final, skipped, engine = run(side_a, side_b, args.seed, args.python)
        if skipped:
            print("unresolved, skipped: " + "; ".join(skipped))
        print(f"{title}, seed {args.seed}, on the {engine}\n")
        print(combat_log.markdown(trace, f"{title}, seed {args.seed}") if args.markdown else prose(trace))
        print(f"\nWinner: {winner(trace, final)}")
        return 0
    wins, seconds, engines, skipped = Counter(), [], Counter(), set()
    for seed in range(args.seed, args.seed + args.count):
        start = time.perf_counter()
        trace, final, unresolved, engine = run(side_a, side_b, seed, args.python)
        seconds.append(time.perf_counter() - start)
        wins[winner(trace, final)] += 1
        engines[engine.split(" (")[0]] += 1
        skipped.update(unresolved)
    if skipped:
        print("unresolved, skipped: " + "; ".join(sorted(skipped)))
    print(f"{title}, seeds {args.seed}-{args.seed + args.count - 1}\n")
    print("| Winner | Fights | Share |\n|---|---:|---:|")
    for name, n in wins.most_common():
        print(f"| {name} | {n} | {100 * n / args.count:.0f}% |")
    print(f"\nEngine: {', '.join(f'{k} {n}' for k, n in engines.items())}. "
          f"Time: {sum(seconds):.1f} s total, {1000 * sum(seconds) / len(seconds):.0f} ms per fight.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
