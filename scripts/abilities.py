"""Declarative tabletop abilities over fused_round. No evaluation of sheet code.
Authority: Talent Catalog 37ce821484b081d3ab92fb245a10f9a1. Definitions are inputs.
"""

from copy import deepcopy
from dataclasses import asdict
import random
import re
import secrets

if __package__:
    from . import fused_round as f, skill_check
    from .sheets import integer
else:
    import fused_round as f
    import skill_check
    from sheets import integer

TIMES = {
    "initial",
    "opponent_end",
    "main",
    "swift",
    "start",
    "before",
    "miss",
    "hurt",
    "end",
    "save",
}
MODS = {
    "evasion",
    "improved_evasion",
    "ac",
    "defense",
    "accuracy",
    "bonus",
    "confirm",
    "fort",
    "ref",
    "will",
    "skip",
    "phase",
    "extra",
}
DICE = re.compile(r"([1-9][0-9]?)d([1-9][0-9]{0,3})([+-][0-9]{1,5})?")
BUILTINS = {
    # Initial effects represent explicitly active conditions at initiative.
    "Haste (active)": dict(
        time="initial",
        effects=[
            dict(op="mod", stat=k, value=1, group="haste." + k, until="end", turns="$haste_turns")
            for k in ("accuracy", "ac", "ref", "extra")
        ],
    ),
    "Evasion": dict(
        time="initial", effects=[dict(op="mod", stat="evasion", value=1, until="encounter")]
    ),
    "Improved Evasion": dict(
        time="initial",
        effects=[dict(op="mod", stat="improved_evasion", value=1, until="encounter")],
    ),
    "Greater Flurry": dict(
        time="main",
        effects=[
            dict(
                op="profile",
                accuracy="$flurry_accuracy",
                dice="$flurry_dice",
                bonus="$flurry_bonus",
                critical="$flurry_critical",
                offsets="iterative",
                extra_slots=2,
            )
        ],
    ),
    "Wholeness of Body": dict(
        time="main",
        cost={"healing": 1},
        when="injured",
        effects=[dict(op="heal", value="$healing")],
    ),
    "Patient Defense": dict(
        time="swift", cost={"ki": 1}, effects=[dict(op="mod", stat="ac", value=4, until="start")]
    ),
    "Legendary Resistance": dict(time="save", cost={"resistance": 1}, effects=[dict(op="pass")]),
    "Iron Heart Focus": dict(time="save", prepared=True, effects=[dict(op="reroll")]),
    "Wall of Blades": dict(
        time="before", prepared=True, effects=[dict(op="replace_ac", value="$opposed_roll")]
    ),
    "Pearl of Black Doubt": dict(
        time="miss",
        free=True,
        effects=[dict(op="mod", stat="ac", value=2, until="start", stack=True)],
    ),
    "Afterimage": dict(
        time="hurt",
        cost={"image": 1},
        effects=[dict(op="mod", stat="phase", value=50, until="start")],
    ),
    "Recover": dict(time="swift", when="spent", lock_prepared=True, effects=[dict(op="recover")]),
    "Cosmic Assertion": dict(
        time="opponent_end",
        cost={"sovereign": 2, "command": 1},
        effects=[dict(op="concede", target="other", save="will", dc=20)],
    ),
    "Haste": dict(
        time="swift",
        cost={"haste": 1},
        effects=[
            dict(op="mod", stat=k, group="haste." + k, value=1, until="start")
            for k in ("ac", "accuracy", "ref", "extra")
        ],
    ),
    "Insightful Strike": dict(
        time="main",
        prepared=True,
        effects=[
            dict(
                op="profile",
                accuracy="$accuracy",
                dice="1d20",
                check_bonus="$concentration",
                fury=False,
            )
        ],
    ),
    "Greater Insightful Strike": dict(
        time="main",
        prepared=True,
        effects=[
            dict(
                op="profile",
                accuracy="$accuracy",
                dice="1d20",
                check_bonus="$concentration",
                scale=2,
                fury=False,
            )
        ],
    ),
}
KEYS = {
    "needs_status",
    "blocked_status",
    "opening",
    "max_current_hp",
    "time",
    "effects",
    "cost",
    "prepared",
    "free",
    "cooldown",
    "when",
    "requires",
    "source",
    "group",
    "requires_effect",
    "lock_prepared",
}
OPS = {
    "energy",
    "native_check",
    "opposed",
    "heal",
    "mod",
    "restore",
    "recover",
    "profile",
    "pass",
    "reroll",
    "replace_ac",
    "concede",
    "check",
    "cancel",
    "remove",
}
COMMON = {"contexts", "op", "target", "save", "dc", "half", "sr", "cl"}
EXTRA = {
    "energy": {"value", "kind", "bypass"},
    "native_check": {"skill", "modifier", "effects"},
    "opposed": {"modifier", "opponent", "effects"},
    "heal": {"value"},
    "mod": {"stat", "value", "until", "turns", "stack", "group"},
    "restore": {"pool", "value"},
    "profile": {
        "accuracy",
        "dice",
        "bonus",
        "critical",
        "multiplier",
        "offsets",
        "declare",
        "paid_slot",
        "extra_slots",
        "deceptive",
        "check_bonus",
        "scale",
        "fury",
        "on_hit",
        "touch",
        "confirm",
        "once",
        "requires_limb",
    },
    "replace_ac": {"value"},
    "check": {"modifier", "effects"},
    "remove": {"group"},
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def amount(x):
    if isinstance(x, int):
        return integer(x)
    require(isinstance(x, str) and DICE.fullmatch(x), "invalid dice " + str(x))
    return x


def validate_effect(e, pools, depth=0):
    require(depth < 5, "effects nested too deeply")
    op = e["op"]
    require(op in OPS, "unknown effect " + op)
    unknown = set(e) - COMMON - EXTRA.get(op, set())
    require(not unknown, "unknown effect fields " + str(unknown))
    require(e.get("target", "self") in ("self", "other"), "invalid target")
    if "contexts" in e:
        require(
            "save" in e
            and isinstance(e["contexts"], list)
            and all(isinstance(x, str) for x in e["contexts"]),
            "contexts require a save and tag list",
        )
    if "save" in e:
        require(e["save"] in ("fort", "ref", "will"), "invalid save")
        integer(e["dc"])
    if e.get("sr"):
        integer(e["cl"])
    if e.get("half"):
        require(
            "save" in e and op in ("heal", "mod", "restore", "energy"),
            "half requires a numeric saved effect",
        )
    if depth and op in ("pass", "reroll", "replace_ac", "cancel"):
        raise ValueError("window-only effect cannot be nested")
    if op == "profile":
        require(
            not set(e).intersection({"save", "sr", "target"}), "put target saves and SR on a rider"
        )
    if op in (
        "check",
        "native_check",
        "opposed",
        "pass",
        "reroll",
        "replace_ac",
        "cancel",
        "recover",
    ):
        require(e.get("target", "self") == "self", "self-only operation")
    if op == "restore":
        require(e.get("target", "self") == "self", "restore only supports own pools")
    if op in ("heal", "mod", "restore", "replace_ac", "energy"):
        amount(e["value"])
    if op == "energy":
        require(isinstance(e.get("kind"), str), "energy requires a type")
    if op == "restore":
        require(e["pool"] in pools, "missing pool " + e["pool"])
    if op == "remove":
        require(bool(e["group"]), "missing group")
    if op == "mod":
        require(e["stat"] in MODS, "unknown modifier")
        require(e.get("until", "start") in ("start", "end", "encounter"), "invalid expiry")
        integer(e.get("turns", 1), 1)
    if op in ("check", "opposed", "native_check"):
        integer(e.get("modifier", 0))
        if op == "check":
            integer(e["dc"])
        if op == "opposed":
            integer(e["opponent"])
        if op == "native_check":
            integer(e["skill"])
        for sub in e["effects"]:
            validate_effect(sub, pools, depth + 1)
    if op == "profile":
        integer(e["accuracy"])
        amount(e["dice"])
        require(isinstance(e["dice"], str), "profile needs dice")
        integer(e.get("critical", 20), 1, 20)
        integer(e.get("multiplier", 2), 1, 10)
        for k in ("bonus", "confirm", "check_bonus"):
            integer(e.get(k, 0))
        integer(e.get("scale", 1), 1, 10)
        require(e.get("deceptive", 0) <= 0 and e.get("deceptive", 0) % 4 == 0, "invalid exchange")
        offsets = e.get("offsets", [0])
        if "declare" in e:
            d = e["declare"]
            require(
                set(d) == {"name", "cost", "save", "dc", "effects"}
                and isinstance(d["name"], str)
                and d["name"],
                "invalid declaration",
            )
            require(
                d["save"] in ("fort", "ref", "will") and d["cost"] and d["effects"],
                "invalid declaration save or costs",
            )
            integer(d["dc"])
            for key, n in d["cost"].items():
                require(key in pools, "missing declaration pool " + key)
                integer(n, 1, pools[key]["max"])
            for sub in d["effects"]:
                require(
                    sub.get("op") == "mod"
                    and sub.get("target") == "other"
                    and "save" not in sub
                    and not sub.get("sr"),
                    "declaration effects share one save",
                )
                validate_effect(sub, pools, depth + 1)
        if "paid_slot" in e:
            require(
                offsets == "iterative" and e["paid_slot"] in pools,
                "paid slot requires iterative and pool",
            )
        integer(e.get("extra_slots", 0), 0, 16)
        require(
            not e.get("extra_slots") or offsets == "iterative",
            "extra slots require iterative routine",
        )
        if offsets != "iterative":
            require(isinstance(offsets, list) and 0 < len(offsets) <= 64, "invalid slots")
            for n in offsets:
                integer(n)
        for sub in e.get("on_hit", []):
            validate_effect(sub, pools, depth + 1)


def bind(value, params):
    if isinstance(value, dict):
        return {k: bind(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [bind(v, params) for v in value]
    if isinstance(value, str) and value.startswith("$"):
        return params[value[1:]]
    return value


def validate(report):
    c = report["card"]
    errors = report["errors"]
    rules = {}
    pools = c.get("pools", {})
    library = {**BUILTINS, **c.get("library", {})}
    if set(BUILTINS) & set(c.get("library", {})):
        errors.append("use distinct names for custom definitions")
    abilities = deepcopy(c.get("abilities", {}))
    for item in c.get("loadout", []):
        kit = c.get("equipment", {}).get(item)
        if not isinstance(kit, dict) or set(kit) - {"abilities", "pools", "source", "slot"}:
            errors.append("unknown or invalid equipment " + item)
            continue
        for dest, group in [(abilities, "abilities"), (pools, "pools")]:
            for key, value in kit.get(group, {}).items():
                if key in dest:
                    errors.append("duplicate equipped " + key)
                else:
                    dest[key] = deepcopy(value)
    c["pools"] = pools
    slots = [
        c["equipment"][k]["slot"]
        for k in c.get("loadout", [])
        if k in c.get("equipment", {}) and "slot" in c["equipment"][k]
    ]
    if len(slots) != len(set(slots)):
        errors.append("conflicting equipment slots")
    names = {}
    for label in library:
        names.setdefault(" ".join(label.casefold().split()), []).append(label)
    for k in c.get("features", []):
        matches = names.get(" ".join(k.casefold().split()), [])
        if (
            k not in library
            and len(matches) == 1
            and k not in c.get("omitted", [])
            and matches[0] not in abilities
            and matches[0] not in c["features"]
        ):
            abilities.setdefault(k, matches[0])
        if k in library and k not in c.get("omitted", []):
            abilities.setdefault(k, k)
    if set(c.get("traits", {})) - {"no_brain", "no_head", "no_neck", "critical_immune"}:
        errors.append("unsupported native traits")
    if any(type(x) is not bool for x in c.get("traits", {}).values()):
        errors.append("trait flags must be boolean")
    for k, p in pools.items():
        try:
            require(not set(p) - {"max", "current", "reset", "regen"}, "unknown pool field")
            integer(p["max"], 0)
            integer(p.get("current", p["max"]), 0, p["max"])
            integer(p.get("regen", 0), 0)
            require(p.get("reset", "manual") in ("round", "turn", "manual"), "unknown reset")
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"pool {k}: {exc}")
    for name, raw in abilities.items():
        try:
            if isinstance(raw, str):
                raw = {"template": raw}
            spec = deepcopy(library[raw["template"]]) if "template" in raw else {}
            spec.update({k: v for k, v in raw.items() if k not in ("template", "params")})
            spec = bind(spec, {**c.get("parameters", {}), **raw.get("params", {})})
            require(not set(spec) - KEYS, "unknown ability field " + str(set(spec) - KEYS))
            require(spec["time"] in TIMES, "invalid window")
            for key in ("needs_status", "blocked_status"):
                if key in spec:
                    require(isinstance(spec[key], str) and spec[key], "invalid status")
            if "opening" in spec:
                o = spec["opening"]
                require(
                    spec["time"] == "main"
                    and len(spec["effects"]) == 1
                    and spec["effects"][0].get("op") == "profile"
                    and spec["effects"][0].get("offsets") == "iterative"
                    and not spec.get("prepared"),
                    "opening replaces an ordinary iterative slot",
                )
                require(
                    set(o) == {"status", "dc", "notice", "contest", "after_rounds"}
                    and isinstance(o["status"], str)
                    and o["status"],
                    "invalid opening",
                )
                for k in ("dc", "notice", "contest"):
                    integer(o[k])
                integer(o["after_rounds"], 0)
            require(
                spec.get("when", "always")
                in ("always", "injured", "critical_hp", "spent", "would_hit", "first_turn"),
                "unknown condition",
            )
            integer(spec.get("cooldown", 0), 0)
            if "max_current_hp" in spec:
                integer(spec["max_current_hp"], 1)
            require(isinstance(spec["effects"], list) and spec["effects"], "empty effects")
            for k, n in spec.get("cost", {}).items():
                require(k in pools, "missing pool " + k)
                integer(n, 1, pools[k]["max"])
            if spec["time"] == "initial":
                require(
                    not set(spec) - {"time", "effects", "source"},
                    "initial effects cannot consume actions or resources",
                )
                for e in spec["effects"]:
                    require(
                        e.get("op") == "mod"
                        and not set(e) - {"op", "stat", "value", "until", "turns", "group"}
                        and type(e.get("value")) is int
                        and e.get("until") in ("end", "encounter"),
                        "initial effects require fixed self modifiers with explicit expiry",
                    )
            for e in spec["effects"]:
                validate_effect(e, pools)
                if e["op"] == "recover":
                    require(
                        spec["time"] == "swift" and spec.get("lock_prepared"),
                        "recovery requires swift and preparation lock",
                    )
                if e["op"] in ("pass", "reroll"):
                    require(spec["time"] == "save", "save window required")
                if e["op"] in ("replace_ac", "cancel"):
                    require(spec["time"] == "before", "before window required")
            if (
                spec.get("free")
                and spec.get("time") in ("before", "save", "hurt")
                and not (spec.get("cost") or spec.get("prepared") or spec.get("cooldown"))
            ):
                raise ValueError("free reactive effects need a limit")
            rules[name] = spec
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"{name}: {exc}")
    for status, defn in c.get("contests", {}).items():
        try:
            require(
                set(defn) in ({"attention", "defense"}, {"attention", "defense", "reroll_pool"}),
                "invalid contest fields",
            )
            integer(defn["attention"])
            integer(defn["defense"])
            if "reroll_pool" in defn:
                require(defn["reroll_pool"] in pools, "missing reroll pool")
        except (ValueError, TypeError, KeyError) as exc:
            errors.append(f"{status}: {exc}")
    for tag, values in c.get("save_context", {}).items():
        require(set(values) <= {"fort", "ref", "will"}, "invalid contextual save")
        for value in values.values():
            integer(value)
    policy = c.get("policy", list(rules))
    if not isinstance(policy, list) or len(policy) != len(set(policy)) or set(policy) != set(rules):
        errors.append("policy must order every enabled ability exactly once")
    for name in set(c.get("features", [])) - set(rules) - set(c.get("omitted", [])):
        errors.append("unmapped ability " + name)
    groups = [
        e.get("group", e["stat"])
        for rule in rules.values()
        if rule["time"] == "initial"
        for e in rule["effects"]
    ]
    if len(groups) != len(set(groups)):
        errors.append("duplicate initial modifier group")
    if set(rules) & set(c.get("omitted", [])):
        errors.append("enabled and excluded overlap")
    for name, a in rules.items():
        if a.get("when") == "would_hit" and a["time"] != "before":
            errors.append("would_hit requires before")
        for dep in a.get("requires", []):
            if dep not in rules:
                errors.append(name + " requires " + dep)
    for name, a in rules.items():
        if a.get("requires") and name in a["requires"]:
            errors.append("self prerequisite " + name)
        if a.get("group"):
            errors.append("use group on modifier effects only")
        if a["time"] == "before" and any(
            e["op"] not in ("replace_ac", "cancel") for e in a["effects"]
        ):
            errors.append("before window accepts only AC replacement or cancellation")

    def visit(name, seen):
        if name in seen:
            errors.append("cyclic prerequisites " + name)
            return
        for dep in rules.get(name, {}).get("requires", []):
            visit(dep, seen | {name})

    for name in rules:
        visit(name, set())
    if not any(a["time"] == "main" for a in rules.values()):
        errors.append("no executable main action")
    for key, value in c.get("resistance", {}).items():
        if value != "immune":
            integer(value, 0)
    for k in ("repeat", "dodge", "touch", "sr", "reactions", "prepared_limit"):
        if k in c:
            integer(c[k], 0)
    if sum(bool(a.get("prepared")) for a in rules.values()) > c.get("prepared_limit", 999):
        errors.append("prepared capacity exceeded")
    if not isinstance(c.get("saves", {}), dict):
        errors.append("invalid saves")
    else:
        for v in c.get("saves", {}).values():
            integer(v)
    if c.get("level", 0) > 20:
        for name, a in rules.items():
            if any(e.get("offsets") == "iterative" for e in a["effects"]):
                errors.append(name + " needs explicit epic slots")
    if "policy" not in c:
        c["policy"] = list(rules)
    report.update(
        rules=rules,
        ready=not errors,
        coverage=(
            "scoped" if c.get("omitted") or c.get("unparsed") or c.get("scope") else "declared"
        ),
    )
    return report


def unit(report):
    require(report["ready"], "unresolved sheet " + str(report["errors"]))
    c = report["card"]
    base = f.Defender(
        c["name"],
        ac=c["ac"],
        hp=c["hp"],
        max_hp=c["max_hp"],
        dr=c["dr"],
        defense_value=c["defense"],
        **c.get("traits", {}),
    )
    return dict(
        native=asdict(base),
        left={k: v.get("current", v["max"]) for k, v in c.get("pools", {}).items()},
        spent=[],
        cool={},
        mods=[
            dict(
                stat=e["stat"],
                value=e["value"],
                group=e.get("group", e["stat"]),
                until=e["until"],
                expiry=e.get("turns", 1),
            )
            for rule in report["rules"].values()
            if rule["time"] == "initial"
            for e in rule["effects"]
        ],
        swift_debt=False,
        reactions=c.get("reactions", 1),
        parries=0,
        statuses=[],
        observed=[],
        conceded=False,
        turns=0,
    )


def start(reports, seed=None):
    require(len(reports) == 2, "duel requires two sheets")
    names = [x["card"]["name"] for x in reports]
    require(len(set(names)) == 2, "duplicate participant")
    seed = secrets.randbits(53) if seed is None else seed
    rng = random.Random(f"{seed}/initiative")
    rolls = [rng.randint(1, 20) for _ in reports]
    order = sorted(
        range(2),
        key=lambda i: (
            rolls[i] + reports[i]["card"]["initiative"],
            reports[i]["card"]["initiative"],
            rng.random(),
        ),
        reverse=True,
    )
    return dict(
        seed=seed,
        index=0,
        initiative=rolls,
        order=order,
        units=[unit(x) for x in reports],
        sheets=deepcopy(reports),
        score=[0, 0],
        winner=None,
    )


def roll(x):
    return x if isinstance(x, int) else f.roll_dice_expr(x)[0]


class Turn:
    """One own turn. State is JSON-safe at every turn boundary."""

    def __init__(self, state, goal=0):
        self.s = state
        self.goal = goal
        self.i = state["order"][state["index"] % 2]
        self.u = state["units"]
        self.c = [x["card"] for x in state["sheets"]]
        self.rules = [x["rules"] for x in state["sheets"]]
        self.d = [f.Defender(**x["native"]) for x in self.u]
        self.events = []
        self.dice = []
        self.depth = 0
        self.swift = False
        self.lock = False
        self.pending_recovery = False
        self.window = {}
        self.rng = random.Random(f"{state['seed']}/ability/{state['index']}")

    def die(self, n):
        x = self.rng.randint(1, n)
        self.dice.append([n, x])
        return x

    def mod(self, i, k):
        return sum(m["value"] for m in self.u[i]["mods"] if m["stat"] == k)

    def disabled(self, i):
        return self.d[i].incapacitated or self.mod(i, "skip") > 0

    def done(self):
        for i in range(2):
            if (
                self.d[i].hp <= 0
                or self.u[i]["conceded"]
                or self.goal
                and self.s["score"][1 - i] >= self.goal
            ):
                self.s["winner"] = 1 - i
                return True
        return False

    def expire(self, i, at):
        u = self.u[i]
        u["mods"] = [m for m in u["mods"] if m["until"] != at or m["expiry"] > u["turns"]]

    def eligible(self, i, name):
        u = self.u[i]
        a = self.rules[i][name]
        w = a["time"]
        if self.disabled(i) or self.done():
            return False
        statuses = u.get("statuses", [])
        if ("needs_status" in a and a["needs_status"] not in statuses) or a.get(
            "blocked_status"
        ) in statuses:
            return False
        if "opening" in a:
            o = a["opening"]
            status = o["status"]
            j = 1 - i
            if (
                self.s["index"] // 2 < o["after_rounds"]
                or name in u.get("observed", [])
                or status not in self.c[j].get("contests", {})
                or status in self.u[j].get("statuses", [])
                or self.disabled(j)
            ):
                return False
        if any(e.get("requires_limb") in self.d[i].crippled for e in a["effects"]):
            return False
        if name in u["spent"] or u["cool"].get(name, 0) > u["turns"]:
            return False
        if any(u["left"][k] < n for k, n in a.get("cost", {}).items()):
            return False
        if a.get("lock_prepared") and (u["reactions"] < self.c[i].get("reactions", 1)):
            return False
        if a.get("requires_effect") and not any(
            m["group"] == a["requires_effect"] for m in u["mods"]
        ):
            return False
        if (
            self.lock
            and i == self.i
            and (a.get("prepared") or w in ("save", "hurt", "miss", "before"))
        ):
            return False
        if any(e.get("group", "").startswith("haste.") for e in a["effects"]) and any(
            m["group"].startswith("haste.") for m in u["mods"]
        ):
            return False
        if w == "swift" and not self.swift:
            return False
        if (
            w == "swift"
            and a.get("lock_prepared")
            and not any(
                r["time"] == "main" and not r.get("prepared") and self.eligible(i, n)
                for n, r in self.rules[i].items()
            )
        ):
            return False
        if w in ("before", "miss", "hurt", "save") and not a.get("free"):
            if u["swift_debt"] and u["reactions"] == 1:
                return False
            if not u["reactions"]:
                return False
            if i == self.i and u["reactions"] == 1 and not self.swift:
                return False
        if "max_current_hp" in a and self.d[i].hp > a["max_current_hp"]:
            return False
        when = a.get("when")
        if when == "critical_hp" and self.d[i].hp * 4 > self.d[i].max_hp:
            return False
        if when == "first_turn" and u["turns"] != 1:
            return False
        if when == "injured" and self.d[i].hp >= self.d[i].max_hp:
            return False
        if when == "spent" and not u["spent"]:
            return False
        if when == "would_hit" and not self.window.get("would_hit"):
            return False
        return True

    def fire(self, i, w, chosen=None):
        policy = self.c[i].get("policy", list(self.rules[i]))
        choices = [n for n in policy if self.rules[i][n]["time"] == w and self.eligible(i, n)]
        if chosen is not None:
            require(chosen in choices, f"illegal {w} action {chosen}")
            choices = [chosen]
        if not choices:
            return False
        require(self.depth < 12, "cyclic reaction chain")
        name = choices[0]
        a = self.rules[i][name]
        u = self.u[i]
        if "opening" in a:
            o = a["opening"]
            status = o["status"]
            j = 1 - i
            target = self.c[j]["contests"][status]
            u.setdefault("observed", []).append(name)
            notice = self.die(20) + o["notice"]
            seen = notice >= o["dc"]
            event = dict(actor=i, opening=status, notice=notice, recognized=seen)
            self.events.append(event)
            if seen:
                read = self.die(20) + o["notice"]
                attention = self.die(20) + target["attention"]
                event.update(read=read, attention=attention)
                seen = read > attention
            event["slot_spent"] = seen
            if not seen:
                return self.fire(i, w)
            score = self.die(20) + o["contest"] + self.mod(i, "accuracy")
            defense = self.die(20) + target["defense"]
            event.update(score=score, defense=defense)
            pool = target.get("reroll_pool")
            if score > defense and pool and self.u[j]["left"][pool]:
                self.u[j]["left"][pool] -= 1
                defense = self.die(20) + target["defense"]
                event.update(replacement=defense, pool=pool)
            event["changed"] = score > defense
            if score > defense:
                self.u[j].setdefault("statuses", []).append(status)
        if w == "swift":
            self.swift = False
        if w in ("before", "miss", "hurt", "save") and not a.get("free"):
            u["reactions"] -= 1
            if not u["reactions"]:
                if i == self.i:
                    self.swift = False
                else:
                    u["swift_debt"] = True
        for k, n in a.get("cost", {}).items():
            u["left"][k] -= n
        if a.get("prepared"):
            u["spent"].append(name)
        if a.get("cooldown"):
            u["cool"][name] = u["turns"] + a["cooldown"] + 1
        if a.get("lock_prepared"):
            self.lock = True
        self.events.append(dict(actor=i, ability=name, time=w, cost=a.get("cost", {})))
        self.depth += 1
        for e in a["effects"]:
            if self.done() or self.disabled(i):
                break
            self.effect(i, dict(e, _spent_slot=True) if "opening" in a else e)
        self.depth -= 1
        return True

    def save(self, j, k, dc, contexts=()):
        bonus = self.c[j]["saves"][k] + self.mod(j, k)

        bonus += sum(
            self.c[j].get("save_context", {}).get(tag, {}).get(k, 0) for tag in set(contexts)
        )

        def test():
            x = f.roll_d20()
            self.events.append(dict(actor=j, save=k, roll=x, bonus=bonus, dc=dc))
            return x == 20 or x != 1 and x + bonus >= dc

        if test():
            return True
        old = self.window
        self.window = {}
        self.fire(j, "save")
        result = self.window.get("pass", False) or self.window.get("reroll", False) and test()
        self.window = old
        return result

    def effect(self, i, e):
        op = e["op"]
        j = 1 - i if e.get("target") == "other" else i
        u = self.u[j]
        d = self.d[j]
        if e.get("sr"):
            x = f.roll_d20()
            sr = self.c[j].get("sr", 0)
            self.events.append(dict(sr=sr, roll=x, cl=e["cl"]))
            if x + e["cl"] < sr:
                return
        saved = "save" in e and self.save(j, e["save"], e["dc"], e.get("contexts", ()))
        if saved and not e.get("half"):
            return
        halve = saved
        if op == "energy" and e.get("half") and e.get("save") == "ref" and not self.disabled(j):
            improved = self.mod(j, "improved_evasion") > 0
            if saved and (improved or self.mod(j, "evasion") > 0):
                self.events.append(dict(actor=j, effect="evasion", value=0))
                return
            halve = saved or improved
        value = roll(e.get("value", 0)) // (2 if halve else 1)
        if op in ("heal", "restore", "energy"):
            require(value >= 0, "negative restoration")
        if op == "energy":
            resistance = 0 if e.get("bypass") else self.c[j].get("resistance", {}).get(e["kind"], 0)
            value = 0 if resistance == "immune" else max(0, value - resistance)
            d.hp -= value
            if value and j != i:
                self.s["score"][i] += 1
            if d.hp <= 0 and not d.critical_immune:
                while True:
                    loc = f.location_lookup(f.roll_die(10))
                    if not (loc == "Head" and d.no_head or loc == "Neck" and d.no_neck):
                        break
                severity = f.roll_die(6)
                self.events.append(
                    dict(
                        location=loc,
                        severity=severity,
                        consequence=f.critical_consequence(
                            loc, severity, value, d.max_hp, d.no_brain
                        ),
                    )
                )
        elif op == "heal":
            d.hp = min(d.max_hp, d.hp + value)
        elif op == "restore":
            k = e["pool"]
            u["left"][k] = min(self.c[j]["pools"][k]["max"], u["left"][k] + value)
        elif op == "recover":
            self.pending_recovery = True
        elif op in ("pass", "reroll", "cancel"):
            self.window[op] = True
        elif op == "replace_ac":
            self.window["ac"] = max(self.window["ac"], value)
        elif op == "concede":
            u["conceded"] = True
        elif op in ("check", "native_check", "opposed"):
            if op == "native_check":
                result = skill_check.check_gurps("ability", e["skill"], e.get("modifier", 0))
            else:
                dc = e["dc"] if op == "check" else f.roll_d20() + e["opponent"] + 1
                result = skill_check.check_35e("ability", dc, e.get("modifier", 0))
            self.events.append(result)
            if result["success"]:
                for sub in e["effects"]:
                    self.effect(i, sub)
        elif op == "profile":
            self.profile(i, e)
        elif op in ("mod", "remove"):
            group = e.get("group", e.get("stat"))
            if not e.get("stack"):
                u["mods"] = [m for m in u["mods"] if m["group"] != group]
            if op == "mod":
                until = e.get("until", "start")
                expiry = u["turns"] + e.get("turns", 1) - int(until == "end" and j == self.i)
                u["mods"].append(
                    dict(stat=e["stat"], value=value, group=group, until=until, expiry=expiry)
                )
        self.events.append(dict(actor=i, target=j, effect=op, value=value))

    def profile(self, i, e):
        j = 1 - i
        t = self.d[j]
        u = self.u[j]
        c = self.c[j]
        if e.get("requires_limb") in self.d[i].crippled:
            return
        offsets = e.get("offsets", [0])
        if offsets == "iterative":
            offsets = [0] * e.get("extra_slots", 0) + [
                b - self.c[i]["bab"]
                for b in f.bab_iteratives(self.c[i]["bab"], haste=self.mod(i, "extra") > 0)
            ]
        if e.get("_spent_slot"):
            offsets = offsets[1:]
        paid = e.get("paid_slot")
        if paid and self.u[i]["left"][paid] > 0:
            self.u[i]["left"][paid] -= 1
            offsets = [0] + offsets
            self.events.append(dict(actor=i, paid_slot=paid))
        applied = False
        for delta in offsets:
            if self.done() or self.disabled(i):
                break
            declaration = e.get("declare")
            declared = None
            if declaration and all(
                self.u[i]["left"][key] >= n for key, n in declaration["cost"].items()
            ):
                for key, n in declaration["cost"].items():
                    self.u[i]["left"][key] -= n
                declared = dict(
                    actor=i,
                    ability=declaration["name"],
                    time="declare",
                    cost=declaration["cost"],
                    result="no trigger",
                )
                self.events.append(declared)
            old = self.window
            base = c["touch"] if e.get("touch") else t.ac
            ac = base + self.mod(j, "ac")
            self.window = dict(ac=ac)

            def before(x, temp):
                self.window["would_hit"] = x + bonus + e.get("deceptive", 0) >= ac
                if self.window["would_hit"]:
                    self.fire(j, "before")
                temp.ac = self.window["ac"]
                return x

            def rating():
                best = t.defense_value - u["parries"] * c.get("repeat", 0)
                floor = c.get("dodge", 0)
                if best > floor:
                    u["parries"] += 1
                return max(floor, best) + self.mod(j, "defense")

            def damage(total, dice):
                return (total + e.get("check_bonus", 0)) * e.get("scale", 1), dice

            bonus = e["accuracy"] + delta + self.mod(i, "accuracy")
            hooks = f.StrikeHooks(
                before=before,
                confirm=e.get("confirm", 0) + self.mod(i, "confirm"),
                phase_miss=lambda: self.window.get("cancel", False)
                or bool(self.mod(j, "phase") and f.roll_die(100) <= self.mod(j, "phase")),
                rating=rating,
                damage=damage,
                fury=e.get("fury", True),
            )
            w = f.Weapon(
                "profile",
                e["dice"],
                e.get("bonus", 0) + self.mod(i, "bonus"),
                e.get("critical", 20),
                e.get("multiplier", 2),
            )
            actor = f.Attacker(self.d[i].name, bab=self.c[i]["bab"], weapon=w)
            was = t.all_out
            t.all_out = was or bool(self.mod(j, "skip"))
            event = f.resolve_strike(
                actor,
                t,
                f.Strike(t.name, bonus, e.get("deceptive", 0)),
                f.STANCES["Guarded"],
                hooks,
            )
            t.all_out = was
            self.window = old
            self.events.append(event)
            if event["damage_dealt"] + event.get("fury", {}).get("bonus_damage", 0) > 0:
                self.s["score"][i] += 1
                if self.done():
                    break
                if declared is not None:
                    saved = self.save(j, declaration["save"], declaration["dc"])
                    declared["result"] = "saved" if saved else "applied"
                    if not saved:
                        for sub in declaration["effects"]:
                            self.effect(i, sub)
                if not applied or not e.get("once"):
                    for sub in e.get("on_hit", []):
                        if not self.done():
                            self.effect(i, sub)
                    applied = True
                self.fire(j, "hurt")
            elif not event["hit_chassis"]:
                self.fire(j, "miss")

    def run(self, plan):
        i = self.i
        u = self.u[i]
        actor = self.d[i]
        require(not self.done(), "encounter already over")
        with f.using_dice(self.die), skill_check.using_dice(self.die):
            if self.s["index"] % 2 == 0:
                for j, unit_state in enumerate(self.u):
                    unit_state["reactions"] = self.c[j].get("reactions", 1)
                    for k, p in self.c[j].get("pools", {}).items():
                        if p.get("reset") == "round":
                            unit_state["left"][k] = p["max"]
            u["turns"] += 1
            u["parries"] = 0
            self.expire(i, "start")
            self.swift = not u["swift_debt"]
            u["swift_debt"] = False
            for k, p in self.c[i].get("pools", {}).items():
                u["left"][k] = (
                    p["max"]
                    if p.get("reset") == "turn"
                    else min(p["max"], u["left"][k] + p.get("regen", 0))
                )
            skipped = actor.begin_own_turn() or self.disabled(i)
            if not skipped:
                self.fire(i, "start")
                for w in ("swift", "main"):
                    if plan.get(w, "auto") != "pass" and not self.done() and not self.disabled(i):
                        self.fire(i, w, None if plan.get(w) == "auto" else plan.get(w))
                if self.pending_recovery and not self.disabled(i) and not self.done():
                    require(
                        any(e.get("time") == "main" and e.get("actor") == i for e in self.events),
                        "recovery requires a main action",
                    )
                    u["spent"].clear()
                self.fire(i, "end")
            self.fire(1 - i, "opponent_end")
            self.expire(i, "end")
            actor.end_own_turn()
        for d, u in zip(self.d, self.u):
            u["native"] = asdict(d)
        self.s["index"] += 1
        return dict(actor=i, skipped=skipped, dice=self.dice, events=self.events)


def step(state, plan=None):
    """Transactional. A rejected declaration leaves the input checkpoint intact."""
    require(not set(plan or {}) - {"swift", "main"}, "unknown action window")
    new = deepcopy(state)
    event = Turn(new, new.get("goal", 0)).run(plan or {})
    return new, event
