"""Seeded multi-actor encounters on the shared character resolver."""

import argparse, json, math, random
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

if __package__:
    from . import abilities as a, characters as cli, initiative as clock
else:
    import abilities as a, characters as cli, initiative as clock
require = a.require


class Body(a.f.Defender):
    # Keep the common HP track live even inside nested callbacks.
    def __getattribute__(self, k):
        if k == "hp" and "track" in vars(self):
            return self.track[0]
        return super().__getattribute__(k)

    def __setattr__(self, k, v):
        if k == "hp" and "track" in vars(self):
            self.track[0] = v
        else:
            super().__setattr__(k, v)


class Pools(dict):
    def __getitem__(self, k):
        return self.shared[k][k] if k in self.shared else super().__getitem__(k)

    def __setitem__(self, k, v):
        if k in self.shared:
            self.shared[k][k] = v
        else:
            super().__setitem__(k, v)


def point(p):
    require(
        isinstance(p, list)
        and len(p) == 3
        and all(type(x) in (int, float) and math.isfinite(x) for x in p),
        "expected finite [x,y,z]",
    )
    return p


def start(reports, actors, seed=0, scoped=False):
    actors = deepcopy(actors)
    n = len(actors)
    require(n >= 2 and len(reports) == n, "one sheet per actor")
    names = [x["id"] for x in actors]
    require(
        len(set(names)) == n and all(isinstance(k, str) and k for k in names),
        "unique actor IDs required",
    )
    require(len({x["team"] for x in actors}) > 1, "need opposing teams")
    units = [a.unit(r) for r in reports]
    for i, x in enumerate(actors):
        require(scoped or reports[i]["coverage"] != "scoped", "use --scoped for restricted sheets")
        require(
            not set(x)
            - set(
                "id team sheet position speed fly reach arrival exit shared_hp shared_pools ranges standard perceived".split()
            ),
            "unknown actor option",
        )
        for field, allowed in (
            ("perceived", names),
            ("standard", [k for k, v in reports[i]["rules"].items() if v["time"] == "main"]),
        ):
            values = x.get(field, [])
            require(
                isinstance(values, list) and all(v in allowed for v in values), "invalid " + field
            )
        point(x["position"])
        if "exit" in x:
            point(x["exit"])
        a.integer(x.get("arrival", 1), 1)
        for k in ("speed", "fly", "reach"):
            a.integer(x.get(k, 0), 0)
        for name, radius in x.get("ranges", {}).items():
            require(name in reports[i]["rules"], "unknown ranged action")
            a.integer(radius, 0)
        if "shared_hp" in x:
            j = names.index(x["shared_hp"])
            require(
                j != i and actors[j]["team"] == x["team"] and "shared_hp" not in actors[j],
                "invalid HP owner",
            )
            for k in ("hp", "max_hp"):
                require(units[i]["native"][k] == units[j]["native"][k], "shared HP totals differ")
        for k, owner in x.get("shared_pools", {}).items():
            j = names.index(owner)
            require(
                j != i
                and actors[j]["team"] == x["team"]
                and k not in actors[j].get("shared_pools", {}),
                "invalid pool owner",
            )
            require(
                k in units[i]["left"]
                and k in units[j]["left"]
                and reports[i]["card"]["pools"][k] == reports[j]["card"]["pools"][k],
                "pool definitions differ",
            )
        for j, y in enumerate(actors):
            if y["team"] != x["team"]:
                cli.check_pair([reports[i], reports[j]], scoped)
    rng = random.Random(f"{seed}/initiative")
    rolls = [rng.randint(1, 20) for _ in actors]
    order = sorted(
        range(n),
        key=lambda i: (
            rolls[i] + reports[i]["card"]["initiative"],
            reports[i]["card"]["initiative"],
            rng.random(),
        ),
        reverse=True,
    )
    return dict(
        actors=actors,
        sheets=deepcopy(reports),
        units=units,
        seed=seed,
        index=0,
        score=[0] * n,
        initiative=rolls,
        order=order,
        winner=None,
        escaped=[],
    )


class Turn(a.Turn):
    def __init__(self, state):
        super().__init__(state)
        self.people = state["actors"]
        self.ids = [x["id"] for x in self.people]
        self.round = 1 + state["index"] // len(self.u)
        self.d = [Body(**u["native"]) for u in self.u]
        for d, u in zip(self.d, self.u):
            d.track = [d.hp]
            u["left"] = Pools(u["left"])
            u["left"].shared = {}
        for i, x in enumerate(self.people):
            if "shared_hp" in x:
                self.d[i].track = self.d[self.ids.index(x["shared_hp"])].track
            for k, owner in x.get("shared_pools", {}).items():
                self.u[i]["left"].shared[k] = self.u[self.ids.index(owner)]["left"]
        self.target = None
        self.timeline = state.get("timeline")
        self.declaration = None
        if self.timeline:
            self.round = self.timeline["round"]
            self.i = self.ids.index(self.timeline["pending"][0])

    def die(self, n):
        if "tape" not in self.s:
            return super().die(n)
        cursor = self.s.get("cursor", 0)
        require(cursor < len(self.s["tape"]), "retained dice exhausted")
        sides, value = self.s["tape"][cursor]
        require(
            sides == n and type(value) is int and 1 <= value <= n,
            "retained die mismatch at " + str(cursor),
        )
        self.s["cursor"] = cursor + 1
        self.dice.append([n, value])
        return value

    def owns_pool(self, i, key):
        return key not in self.people[i].get("shared_pools", {})

    def alive(self, i):
        return (
            self.d[i].hp > 0 and not self.u[i]["conceded"] and self.ids[i] not in self.s["escaped"]
        )

    def present(self, i):
        return self.alive(i) and self.people[i].get("arrival", 1) <= self.round

    def sees(self, i, j):
        return self.ids[j] in self.people[i].get("perceived", self.ids)

    def enemies(self, i):
        return [
            j
            for j in self.s["order"]
            if self.present(j) and self.people[j]["team"] != self.people[i]["team"]
        ]

    def done(self):
        teams = {x["team"] for i, x in enumerate(self.people) if self.alive(i)}
        if len(teams) > 1:
            return False
        self.s["winner"] = next(iter(teams), "draw")
        return True

    def other(self, i):
        return self.target if i == self.i else self.i

    def distance(self, i):
        return math.dist(self.people[i]["position"], self.people[self.other(i)]["position"])

    def learned_against(self, i, j, dream):
        # A target condition can persist for another actor. The caller's personal
        # counter suppression and precision packet remain on the caller alone.
        return any(
            d.get("engaged") and d.get("learned")
            for u in self.u
            for d in [u.get("dreams", {}).get(self.ids[j], {})]
        )

    def dream_rounds(self, i, j):
        owner = self.people[i].get("shared_hp", self.ids[i])
        return sum(
            self.u[k].get("dreams", {}).get(self.ids[j], {}).get("used", 0)
            for k, x in enumerate(self.people)
            if x.get("shared_hp", self.ids[k]) == owner
        )

    def profile(self, i, e):
        dream = self.u[i].get("dream", {})
        if not dream.get("engaged") and self.dream_rounds(i, self.other(i)) >= 3:
            dream["active"] = False
        return super().profile(i, e)

    def eligible(self, i, name):
        j = self.other(i)
        if not self.present(i) or j is None or not self.present(j) or not self.sees(i, j):
            return False
        x = self.people[i]
        r = self.rules[i][name]
        if (
            getattr(self, "moved", False)
            and i == self.i
            and r["time"] == "main"
            and name not in x.get("standard", [])
        ):
            return False
        if self.dream_rounds(i, j) >= 3 and any(e["op"] == "dream_call" for e in r["effects"]):
            return False
        if getattr(self, "moved", False) and i == self.i and r.get("lock_prepared"):
            return False
        dist = self.distance(i)
        limit = x.get("ranges", {}).get(name)
        if limit is not None and dist > limit:
            return False
        for e in r["effects"]:
            if e["op"] == "profile" and dist > e.get(
                "max_range", limit if limit is not None else x.get("reach", 5)
            ):
                return False
            if e["op"] == "guard" and dist > x.get("reach", 5):
                return False
        return super().eligible(i, name)

    def bind(self, i, j):
        self.target = j
        for actor, other in ((i, j), (j, i)):
            key = self.ids[other]
            self.u[actor]["dream"] = self.u[actor].setdefault("dreams", {}).setdefault(key, {})

    def prepare_action(self, plan):
        i = self.i
        x = self.people[i]
        spent = False
        if "move" in plan:
            dest = point(plan["move"])
            origin = x["position"]
            distance = math.dist(origin, dest)
            speed = x.get("fly", 0) if dest[2] != 0 or origin[2] != 0 else x.get("speed", 0)
            require(distance <= speed, "movement exceeds speed")
            spent = distance > 5
            self.moved = spent
            if spent:
                standard = x.get("standard", [])
                require(
                    plan.get("main", "pass") in ("pass", "auto", *standard),
                    "action requires stationary turn",
                )
                spent = not standard
            self.events.append(
                dict(actor=i, origin=origin, move=dest, feet=distance, spent_main=spent)
            )
            x["position"] = list(dest)
        if plan.get("exit"):
            require(
                not set(plan).intersection({"target", "form", "swift", "main"}),
                "exit ends this turn",
            )
            require(x.get("exit") == x["position"], "exit point not reached")
            self.s["escaped"].append(self.ids[i])
            self.events.append(dict(escaped=self.ids[i]))
            return True
        enemies = [j for j in self.enemies(i) if self.sees(i, j)]
        if "target" in plan:
            require(
                plan["target"] in self.ids and self.ids.index(plan["target"]) in enemies,
                "target unavailable",
            )
            j = self.ids.index(plan["target"])
        elif enemies:
            j = min(enemies, key=lambda k: math.dist(x["position"], self.people[k]["position"]))
        else:
            require(
                not set(plan).intersection({"target", "form", "swift", "main"}),
                "no opponent present",
            )
            return True
        self.bind(i, j)
        self.events.append(dict(actor=i, target_id=self.ids[j], distance=self.distance(i)))
        return spent

    def round_start(self):
        if self.timeline:
            return self.timeline["pending"] == self.timeline["order"]
        return super().round_start()

    def fire(self, i, w, chosen=None):
        if i == self.i and w == "main" and self.declaration:
            self.s["held"][self.ids[i]] = deepcopy(self.declaration)
            self.events.append(dict(actor=i, ready=self.declaration))
            return True
        return super().fire(i, w, chosen)

    def before_action(self, i, w, name):
        if not self.timeline or i != self.i or w not in ("main", "swift"):
            return True
        original = self.target
        for key in self.timeline["order"].copy():
            held = self.s["held"].get(key)
            if not held or held["against"] != self.ids[i] or held["when"] != name:
                continue
            j = self.ids.index(key)
            if not self.present(j) or self.disabled(j) or not self.sees(j, i):
                continue
            if math.dist(self.people[j]["position"], self.people[i]["position"]) > held.get(
                "within", math.inf
            ):
                continue
            self.bind(i, j)
            old = self.window, self.lock, self.pending_recovery
            self.window = {"manual": True}
            self.lock = self.pending_recovery = False
            try:
                action = held["action"]
                if not self.eligible(j, action):
                    continue
                self.events.append(dict(interrupt=clock.interrupt(self.timeline, key, name)))
                del self.s["held"][key]
                super().fire(j, "main", action)
            finally:
                self.window, self.lock, self.pending_recovery = old
                self.bind(i, original)
            if self.done() or not self.present(i) or self.disabled(i) or not self.present(original):
                self.events.append(dict(cancelled=name, actor=i))
                return False
            old_manual = self.window.get("manual", False)
            self.window["manual"] = True
            legal = self.eligible(i, name)
            self.window["manual"] = old_manual
            if not legal:
                self.events.append(dict(cancelled=name, actor=i))
                return False
        return True

    def opposing_windows(self, i):
        if not self.present(i):
            return
        for j in self.enemies(i):
            self.bind(i, j)
            self.fire(j, "opponent_end")

    def run(self, plan):
        require(
            not set(plan) - {"target", "move", "exit", "form", "main", "swift", "ready"},
            "unknown declaration",
        )
        i = self.i
        require(self.present(i) or not plan, "absent actor cannot declare actions")
        if "ready" in plan:
            r = plan["ready"]
            require(
                isinstance(r, dict)
                and set(r)
                in ({"against", "when", "action"}, {"against", "when", "action", "within"}),
                "bad Ready",
            )
            require("main" not in plan and not plan.get("exit"), "Ready spends main")
            require(r["against"] in self.ids, "unknown trigger actor")
            j = self.ids.index(r["against"])
            require(j != i and self.present(j) and self.sees(i, j), "unavailable trigger actor")
            require(
                self.rules[j].get(r["when"], {}).get("time") in ("main", "swift"), "invalid trigger"
            )
            require(
                r["action"] in self.people[i].get("standard", [])
                and r["action"] in self.c[i].get("policy", self.rules[i]),
                "Ready needs standard action",
            )
            if "within" in r:
                a.integer(r["within"], 0)
            self.declaration = r
            plan = dict(plan, main="auto")
            if not self.timeline:
                self.timeline = clock.start([self.ids[k] for k in self.s["order"]], self.round)
                self.timeline["pending"] = self.timeline["order"][self.s["index"] % len(self.ids) :]
                self.s.update(timeline=self.timeline, held={})
        if self.timeline:
            key = clock.begin(self.timeline)
            if self.s["held"].pop(key, None):
                self.events.append(dict(expired=key))
        for u in self.u:
            u.pop("dream", None)
        for dream in self.u[i].get("dreams", {}).values():
            if dream.get("engaged"):
                dream.update(
                    active=not dream["learned"] and dream["used"] < 3,
                    engaged=False,
                    precision=False,
                )
        log = super().run(plan)
        if self.timeline:
            held = self.s["held"].get(self.ids[i])
            require(
                not self.declaration or held or log.get("skipped") or self.done(),
                "Ready requires available main",
            )
            clock.finish(self.timeline, held["when"] if held else None)
            self.s["order"] = [self.ids.index(k) for k in self.timeline["order"]]
        balances = [{k: u["left"][k] for k in u["left"]} for u in self.u]
        for u, d, b in zip(self.u, self.d, balances):
            u.pop("dream", None)
            u["left"] = b
            u["native"] = asdict(d)
        self.done()
        log.update(round=self.round, id=self.ids[i])
        return log

    def effect(self, i, e):
        super().effect(i, e)
        if e["op"] == "dream_call":
            self.u[i]["dreams"][self.ids[self.other(i)]] = self.u[i]["dream"]


def observation(state, actor):
    """Public positions only. Never expose another sheet or future arrival."""
    t = Turn(deepcopy(state))
    i = t.ids.index(actor)
    require(t.present(i), "observer unavailable")
    return {
        t.ids[j]: list(x["position"])
        for j, x in enumerate(t.people)
        if t.present(j) and (i == j or t.sees(i, j))
    }


def step(state, plan=None):
    new = deepcopy(state)
    log = Turn(new).run(plan or {})
    return new, log


def run(path, rounds, seed, scoped):
    require(rounds > 0, "positive round limit required")
    data = json.loads(path.read_text(encoding="utf8"))
    actors = data["actors"]
    state = start([cli.load(path.parent / x["sheet"]) for x in actors], actors, seed, scoped)
    history = []
    plans = data.get("plans", {})
    for _ in range(rounds * len(actors)):
        turn = Turn(state)
        if turn.round > rounds:
            break
        plan = plans.get(str(turn.round), {}).get(turn.ids[turn.i], {})
        history.append(turn.run(plan))
        if state["winner"] is not None:
            break
    return dict(events=history, final=state)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--rounds", type=int, default=60)
    p.add_argument("--scoped", action="store_true")
    p.add_argument("-o", type=Path, required=True)
    args = p.parse_args()
    result = run(args.manifest, args.rounds, args.seed, args.scoped)
    with args.o.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
