"""Scripted historical playback only. Declared statistics and GM decisions come from the journal."""

from pathlib import Path
import sys, json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay import card, roster
import replay_journal as journal
from replay_journal import check


class Rehearsal(roster.Turn):
    def effect(self, i, e):
        # The scenario replaces each carrier card's neutral effect with its declared event bundle.
        name = self.events[-1]["ability"]
        if name == "Heal":
            self.d[1].hp = min(295, self.d[1].hp + 150)
        for row in self.s["bundles"][name]:
            d = row["declaration"]
            key = d["event_id"]
            start = self.s.get("cursor", 0)
            amount = journal.resolve(d, row["result"])
            check(self.s["cursor"] - start == len(row["raw_dice"]), key)
            if d["kind"] == "strike":
                target = d["input"]["targets"][0]
                body = self.d[self.ids.index(target["name"])]
                check(body.hp == target["hp"], key + " incoming HP")
                body.hp -= amount
            elif key == "R05-Echo3-Overflow":
                self.d[1].hp -= amount
            self.events.append(dict(receipt=key, hp=[b.hp for b in self.d]))
            self.s["played"].append(key)


def setup(path):
    """Opening state, declarations keyed by (round, actor) and journal rows."""
    audit = journal.replay(path)
    check(
        audit["sha256"] == "295cfe6cf01efd7157bad961d2b808b254a675e955efc45453a665aa8f51d3c3"
        and not audit["errors"],
        "independent journal required",
    )
    rows = [
        x
        for x in map(json.loads, path.read_text(encoding="utf8").splitlines())
        if x["record_type"] == "resolved" and x["raw_dice"]
    ]
    bundles = {
        k: []
        for k in (
            "Return",
            "Receipt",
            "Air",
            "Activation",
            "Cuts",
            "Echo",
            "Sajo",
            "Narrow",
            "Cast",
            "Dream2",
            "Heal",
            "Dream3",
            "Second",
            "Volley",
        )
    }
    # Post-turn Sovereign strikes stay attached to the preceding declaration for playback.
    for x in rows:
        k = x["event_id"]
        if k.startswith("R04"):
            name = "Air"
        elif k.startswith("R05"):
            name = "Cuts" if "sword" in k or k.endswith("sovereign") else "Echo"
        elif k.startswith("R06"):
            name = "Sajo"
        elif k.startswith("R07"):
            name = "Narrow" if "readied" in k else "Cast"
        elif k.startswith("R08"):
            name = "Heal" if "SW" in k else "Dream2"
        elif "Aspect" in k:
            name = "Volley"
        else:
            name = "Second" if "SW" in k else "Dream3"
        bundles[name].append(x)

    def sheet(name, hp, names):
        return card(
            name,
            hp,
            295 if name == "Retsu" else 270,
            abilities={n: dict(time="main", effects=[dict(op="heal", value=0)]) for n in names},
        )

    state = roster.start(
        [
            sheet("Arik", 270, ["Return", "Activation", "Echo", "Narrow", "Dream2", "Dream3"]),
            sheet("Retsu", 224, ["Air", "Cuts", "Sajo", "Cast", "Heal", "Second"]),
            sheet("Aspect", 270, ["Receipt", "Volley"]),
        ],
        [
            dict(
                id="Arik",
                team="pair",
                position=[100, 105, 15],
                fly=120,
                standard=["Return", "Narrow"],
            ),
            dict(
                id="Retsu",
                team="other",
                position=[100, 80, 0],
                speed=60,
                fly=60,
                standard=["Air"],
                perceived=["Arik"],
                known=["Aspect"],
                regeneration=20,
                regen_start=4,
            ),
            dict(
                id="Aspect",
                team="pair",
                position=[55, 105, 30],
                fly=120,
                shared_hp="Arik",
                standard=["Receipt"],
            ),
        ],
        0,
        True,
    )
    state.update(
        index=6,
        order=[1, 2, 0],
        bundles=bundles,
        played=[],
        tape=[[v["sides"], v["raw"]] for x in rows for v in x["raw_dice"]],
    )
    plans = {
        (3, 1): dict(move=[105, 105, 0]),
        (3, 2): dict(ready=dict(against="Arik", when="Return", action="Receipt")),
        (3, 0): dict(main="Return", move=[60, 105, 30]),
        (4, 1): dict(main="Air", move=[65, 105, 30]),
        (4, 2): dict(move=[35, 115, 30]),
        (4, 0): dict(main="Activation"),
        (5, 1): dict(main="Cuts"),
        (5, 2): dict(move=[55, 105, 30]),
        (5, 0): dict(main="Echo"),
        (6, 1): dict(main="Sajo"),
        (6, 0): dict(ready=dict(against="Retsu", when="Cast", action="Narrow", within=5)),
        (7, 1): dict(main="Cast"),
        (8, 0): dict(main="Dream2"),
        (8, 1): dict(main="Heal"),
        (9, 0): dict(main="Dream3"),
        (9, 1): dict(main="Second"),
        (9, 2): dict(main="Volley", move=[55, 110, 30]),
    }
    return state, plans, rows


def declare(plans, t):
    plan = dict(plans.get((t.round, t.i), {}))
    if "ready" not in plan:
        plan.setdefault("main", "pass")
    return plan


def run(path):
    state, plans, rows = setup(path)
    history = []
    while not state["winner"]:
        t = Rehearsal(state)
        check(t.round <= 9, "no round ten")
        history.append(t.run(declare(plans, t)))
    check(
        [x["id"] for x in history if x["round"] == 7] == ["Retsu", "Aspect"], "extra ordinary turn"
    )
    check(
        [x["id"] for x in history if x["round"] == 8] == ["Arik", "Retsu", "Aspect"], "initiative"
    )
    check(
        [
            (x["round"], e["interrupt"]["actor"])
            for x in history
            for e in x["events"]
            if "interrupt" in e
        ]
        == [(3, "Aspect"), (7, "Arik")],
        "Ready timing",
    )
    check(state["played"] == [x["event_id"] for x in rows], "event order")
    hp = [u["native"]["hp"] for u in state["units"]]
    roster.clock.finish_tape(state)
    check(hp == [270, -2, 270] and state["cursor"] == 230, "endpoint")
    return dict(hp=hp, dice=state["cursor"], turns=history)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
