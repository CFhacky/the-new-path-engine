"""Fresh runs of the historical encounters on the shared roster, measured
against their archived replays (Milestone 4).

The archived replays (REPLAYS.md) reproduce what happened: neutral carrier
cards dispatch the journal's scripted bundles, and the frozen dragon
controllers decide everything. A fresh run keeps only the starting situation
the archive records and lets both sides' own sheets and adaptive policies
play it out on the shared roster, with no plan from the archive.

Retsu: Arik's compiled bound card (Abyssal Sovereignty, the dated level-20
sheet) against Retsu's own sheet (``examples/characters/retsu.json``, Key 2).
The starting situation is the archived round-three entry committed in
``examples/roster/rehearsal.py``: Retsu at 224 of 295 HP, her Bankai fast
healing 20 a round from her next turn, 25 feet apart. The Aspect and its
shared hit points, Retsu's Air Walk and Spiritual Weapon, flight and the
vertical offset are not in the fresh run; each is listed in ``OMITTED``.

Divergence from the archive is measured two ways:

* outcome: against the archived endpoint (Retsu at -2 in round nine, Arik
  untouched, one heal), per seed and as rates with a 95% Wilson interval;
* dice (only with the private journal, ``NEW_PATH_RETSU_JOURNAL``): the fresh
  run draws from the journal's retained faces in order, and the first face it
  cannot use is the point of divergence. Only counts leave this module.

Usage, from the repository root:

    python migration/encounter_repro.py retsu --count 24 --start 5000
    python migration/encounter_repro.py force_dragon --count 24 --start 5000
    python migration/encounter_repro.py intervention --count 24 --start 5000

Force dragon: Arik's compiled measured card against the published adult
force dragon (``examples/characters/force-dragon.json``) from the archived
F002 entry, fresh resources, 140 feet apart. ``DRAGON_OMITTED`` lists what the
fresh run lacks, beginning with every spell the archived dragon cast. The
archived dragon dice live in the frozen vault run, so only outcomes are
compared.

Intervention: the same opening with Arauthator (``examples/characters/
arauthator.json``, the archived test reconstruction) entering 360 feet off in
the archived arrival round. Three fighters, each its own team; the driver
(``route``) only closes each on its nearest visible enemy.
"""

import argparse, collections, copy, json, math, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters"), str(ROOT / "migration")]
import characters, pit, roster as r  # noqa: E402
import owner_settings as osx  # noqa: E402

RETSU_SHEET = ROOT / "examples/characters/retsu.json"
DRAGON_SHEET = ROOT / "examples/characters/force-dragon.json"
ARAUTHATOR_SHEET = ROOT / "examples/characters/arauthator.json"
# The archived Retsu rehearsal (REPLAYS.md; examples/roster/rehearsal.py).
ARCHIVED = dict(
    start_round=3,
    end_round=9,
    retsu_hp=[224, -2],
    arik_hp=[270, 270],
    retsu_heals=1,
    dice=230,
    journal_sha256="295cfe6cf01efd7157bad961d2b808b254a675e955efc45453a665aa8f51d3c3",
)
GAP = 25
OMITTED = [
    "the Aspect, its shared hit points and its round-nine volley (the archived defeating blow)",
    "Arik's 270-HP operation sheet: the fresh run uses the compiled bound card",
    "Retsu's Air Walk, Spiritual Weapon, Sajo Sabaku and Bankai end on a blow to -1",
    "flight and the 15-ft vertical offset; distance is along one line",
    "Dream adaptation, Echo, Tempest and the Narrow/Tempest handoff as scripted",
]


# The archived F002 force dragon run (REPLAYS.md): fresh resources, both
# airborne, 140 ft apart; Arik won in five rounds at 168/196, dragon -16/877.
DRAGON_ARCHIVED = dict(
    start_round=1, end_round=5, winner="Arik", arik_hp=[196, 168], dragon_hp=[877, -16], dice=371,
)
DRAGON_GAP = 140
DRAGON_OMITTED = [
    "the breath weapon's 1d4-round recharge (one breath per encounter), crush, tail sweep, frightful presence, spells (time stop, haste, mirror image, true seeing, spell turning, forcecage) and spell-like abilities",
    "Arik's 196-HP F002 sheet with Storm Form and Tempest drawn: the fresh run uses the compiled measured card",
    "flight, altitude, Hover and Flyby Attack; distance is along one line",
    "the archived adapter's defense bounds, reduced Dodge and deferred injury",
]
# The archived Intervention (REPLAYS.md): the F002 opening, with Arauthator
# entering in round seven 360 ft off; he escaped at 313 HP, the force dragon
# fell at -12 and Arik ended 196/196 in round thirteen.
INTERVENTION_ARCHIVED = dict(
    start_round=1, end_round=13, arrival=7, arik_hp=[196, 196], dragon_hp=[877, -12],
    arauthator_hp=[313, 313], arauthator="escaped", dice=382,
)
INTERVENTION_OMITTED = DRAGON_OMITTED + [
    "Arauthator's breath, crush, Snatch, spells, spell-like abilities, flight and burrow",
    "the archived controllers' knowledge rules and Arauthator's withdrawal to the north exit",
    "the archived arrival roll (2+1d6): the fresh run uses the archived round seven",
]
FORCE = dict(id="Force", team="Force", living=True, position=[DRAGON_GAP, 0, 0], speed=60, reach=15)
# name: (Arik's pit mode, [(opponent sheet, opponent actor)], archived HP entry or None).
ENCOUNTERS = {
    "retsu": ("bound", [(RETSU_SHEET, dict(
        id="Retsu", team="Retsu", living=True, position=[GAP, 0, 0], speed=40,
        regeneration=20, regen_start=2,
    ))], ARCHIVED["retsu_hp"][0]),
    "force_dragon": ("measured", [(DRAGON_SHEET, FORCE)], None),
    "intervention": ("measured", [(DRAGON_SHEET, FORCE), (ARAUTHATOR_SHEET, dict(
        id="Arauthator", team="Arauthator", living=True, position=[0, 360, 0], speed=60, reach=10,
        arrival=INTERVENTION_ARCHIVED["arrival"],
    ))], None),
}


def cards(name="retsu"):
    mode, others, _ = ENCOUNTERS[name]
    return [pit.prepare(mode, "default")[0]] + [characters.compile_files([x]) for x, _ in others]


def people(reports, name="retsu"):
    mode, others, _ = ENCOUNTERS[name]
    out = pit.actors([reports[0], pit.prepare(mode, "default")[1]], others[0][1]["position"][0])
    return out[:1] + [dict(x) for _, x in others]


def route(t):
    """Three or more fighters: close on the nearest visible enemy, nothing else.

    Like the pit driver this supplies only a route; every action is the
    fighter's own policy.
    """
    i = t.i
    if not t.present(i):
        return {}
    me = t.people[i]["position"]
    foes = [
        j for j in range(len(t.people))
        if j != i and t.alive(j) and t.present(j) and t.sees(i, j)
        and t.people[j]["team"] != t.people[i]["team"]
    ]
    if not foes:
        return {}
    j = min(foes, key=lambda j: math.dist(me, t.people[j]["position"]))
    reach, d = max(t.people[i].get("reach", 5), 5), math.dist(me, t.people[j]["position"])
    if d <= reach:
        return {}
    step = min(d - reach, t.people[i].get("speed", 30))
    return dict(move=[me[k] + (t.people[j]["position"][k] - me[k]) * step / d for k in range(3)])


def plan(t, name, logs):
    """The driver's route for the turn ``t`` is about to run."""
    if len(t.people) > 2:
        return route(t)
    return pit.choose(t, ENCOUNTERS[name][0], logs)


def setup(reports, seed, tape=None, name="retsu"):
    s = r.start(reports, people(reports, name), seed, True)
    entry = ENCOUNTERS[name][2]
    if entry is not None:
        s["units"][1]["native"]["hp"] = entry
    pit.settings(s, None, None, None, None, {x["id"]: "veteran" for x in s["actors"]})
    if tape is not None:
        s.update(tape=[list(f) for f in tape], cursor=0)
    return s


def bout(reports, seed, tape=None, limit=120, name="retsu"):
    """One fresh run: final state, turn logs and, on a tape, where it stopped."""
    s = setup(reports, seed, tape, name)
    logs, stopped = [], None
    while not s["winner"] and s["index"] < limit:
        t = r.Turn(copy.deepcopy(s))
        try:
            s, log = r.step(s, plan(t, name, logs))
        except ValueError as e:
            if tape is None or "retained di" not in str(e):
                raise
            stopped = str(e)
            break
        logs.append(log)
    return s, logs, stopped


def summary(state, logs, name="retsu"):
    rounds = 1 + max((l["round"] for l in logs), default=0) - 1
    used = collections.Counter(
        (e["actor"], e["ability"]) for l in logs for e in l["events"] if "ability" in e
    )
    return dict(
        winner=state["winner"],
        rounds=rounds,
        hp=[u["native"]["hp"] for u in state["units"]],
        retsu_heals=used[(1, "Kaido heal")] if name == "retsu" else None,
        arik_damaged=state["units"][0]["native"]["hp"] < state["units"][0]["native"].get("max_hp", 0)
        or any(e.get("actor") == 1 and e.get("damage_dealt", 0) > 0 for l in logs for e in l["events"]),
        abilities={f"{state['actors'][a]['id']}: {n}": k for (a, n), k in sorted(used.items())},
    )


def outcomes(count=24, start=5000):
    reports = cards()
    rows = {}
    for seed in range(start, start + count):
        state, logs, _ = bout(reports, seed)
        rows[seed] = summary(state, logs)
    n = len(rows)
    archived_rounds = ARCHIVED["end_round"] - ARCHIVED["start_round"] + 1
    rate = lambda k: dict(count=k, interval=osx.wilson(k, n))
    return dict(
        archived=ARCHIVED,
        omitted=OMITTED,
        seeds=n,
        retsu_defeated=rate(sum(x["winner"] == "Arik" for x in rows.values())),
        arik_untouched=rate(sum(not x["arik_damaged"] for x in rows.values())),
        retsu_healed_once=rate(sum(x["retsu_heals"] == ARCHIVED["retsu_heals"] for x in rows.values())),
        within_archived_rounds=rate(sum(x["rounds"] <= archived_rounds for x in rows.values())),
        rounds=dict(sorted(collections.Counter(x["rounds"] for x in rows.values()).items())),
        per_seed=rows,
    )


def dragon_outcomes(count=24, start=5000):
    reports = cards("force_dragon")
    rows = {}
    for seed in range(start, start + count):
        state, logs, _ = bout(reports, seed, name="force_dragon")
        rows[seed] = summary(state, logs, "force_dragon")
    n = len(rows)
    rate = lambda k: dict(count=k, interval=osx.wilson(k, n))
    return dict(
        archived=DRAGON_ARCHIVED,
        omitted=DRAGON_OMITTED,
        seeds=n,
        arik_wins=rate(sum(x["winner"] == "Arik" for x in rows.values())),
        dragon_wins=rate(sum(x["winner"] == "Force" for x in rows.values())),
        within_archived_rounds=rate(sum(x["rounds"] <= DRAGON_ARCHIVED["end_round"] for x in rows.values())),
        dragon_damage_taken=sorted(877 - x["hp"][1] for x in rows.values()),
        rounds=dict(sorted(collections.Counter(x["rounds"] for x in rows.values()).items())),
        per_seed=rows,
    )


def intervention_outcomes(count=24, start=5000):
    reports = cards("intervention")
    rows = {}
    for seed in range(start, start + count):
        state, logs, _ = bout(reports, seed, limit=240, name="intervention")
        row = summary(state, logs, "intervention")
        row["arauthator"] = (
            "escaped" if "Arauthator" in state["escaped"]
            else ("fell" if state["units"][2]["native"]["hp"] <= 0 else "standing")
        )
        rows[seed] = row
    n = len(rows)
    rate = lambda k: dict(count=k, interval=osx.wilson(k, n))
    return dict(
        archived=INTERVENTION_ARCHIVED,
        omitted=INTERVENTION_OMITTED,
        seeds=n,
        winners=dict(collections.Counter(x["winner"] or "unresolved" for x in rows.values())),
        dragon_falls=rate(sum(x["hp"][1] <= 0 for x in rows.values())),
        arik_untouched=rate(sum(x["hp"][0] >= INTERVENTION_ARCHIVED["arik_hp"][1] for x in rows.values())),
        arauthator=dict(collections.Counter(x["arauthator"] for x in rows.values())),
        arauthator_escapes=rate(sum(x["arauthator"] == "escaped" for x in rows.values())),
        rounds=dict(sorted(collections.Counter(x["rounds"] for x in rows.values()).items())),
        per_seed=rows,
    )


def journal_tape(path):
    """The journal's retained faces in order, checked against the archive's pin."""
    import replay_journal as journal
    audit = journal.replay(Path(path))
    if audit["sha256"] != ARCHIVED["journal_sha256"] or audit["errors"]:
        raise ValueError("independent journal required")
    rows = [json.loads(x) for x in Path(path).read_text(encoding="utf8").splitlines()]
    return [[v["sides"], v["raw"]] for x in rows if x["record_type"] == "resolved" for v in x["raw_dice"]]


def dice_divergence(path, seed=0):
    """How far a fresh run follows the archived faces. Counts only."""
    tape = journal_tape(path)
    state, logs, stopped = bout(cards(), seed, tape)
    return dict(
        archived_faces=len(tape),
        faces_used=state.get("cursor", 0),
        turns_completed=len(logs),
        stopped="die mismatch" if stopped and "mismatch" in stopped else ("exhausted" if stopped else None),
        finished=state["winner"] is not None,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("encounter", choices=sorted(ENCOUNTERS))
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--start", type=int, default=5000)
    a = p.parse_args()
    out = dict(retsu=outcomes, force_dragon=dragon_outcomes, intervention=intervention_outcomes)[
        a.encounter](a.count, a.start)
    out.pop("per_seed")
    journal = os.environ.get("NEW_PATH_RETSU_JOURNAL")
    if journal and a.encounter == "retsu":
        out["dice"] = dice_divergence(journal)
    print(json.dumps(out, indent=2))
