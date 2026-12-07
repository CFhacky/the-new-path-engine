"""Check acquisition history independently of the current preparation."""

import re
from copy import deepcopy
from functools import lru_cache

if __package__:
    from . import fused_round, sheets, transcribed as t
else:
    import fused_round, sheets, transcribed as t


def acquisition(step):
    source = t.sources().get(step["learn"])
    if source is None:
        raise ValueError("no source record for " + step["learn"])
    row = source["record"]
    if not row.get("discipline"):
        raise ValueError("expected a maneuver or stance")
    rank = re.search(r"warblade (\d+)", row["level"], re.I)
    prerequisite = None
    if row["prerequisite"]:
        match = re.fullmatch(r"(One|Two|Three) (.+) maneuvers?", row["prerequisite"])
        if not match:
            raise ValueError("unmapped prerequisite " + step["learn"])
        prerequisite = (("One", "Two", "Three").index(match[1]) + 1, match[2])
    return dict(level=t.number(step["level"]), learn=step["learn"], replace=step.get("replace"),
                rank=int(rank[1]) if rank else None, discipline=row["discipline"],
                stance=row["type"] == "Stance", prerequisite=prerequisite)


def warblade(classes, history, prepared, limit):
    # Class table through Warblade 8, inclusive. Only Fighter multiclassing covered.
    if set(classes) - {"fighter", "warblade"} or not 1 <= classes.get("warblade", 0) <= 8:
        raise ValueError("unsupported Warblade progression")
    t.number(classes["warblade"])
    t.number(limit)
    fighter = t.number(classes.get("fighter", 0))
    if fighter < 0:
        raise ValueError("negative Fighter level")
    entries = [acquisition(step) for step in history]
    backend = fused_round._transition_backend.get()
    if backend:
        result = backend("warblade_preparation", fighter=fighter, warblade=classes["warblade"],
                         history=entries, readied=prepared, limit=limit)
        result["checks"] = [dict(step, **check, source=t.evidence(step["learn"]))
                            for step, check in zip(history, result["checks"])]
        return result
    known = set()
    stances = set()
    checks = []
    last = 0
    for step, entry in zip(history, entries):
        level = entry["level"]
        if not last <= level <= classes["warblade"] or level < 1:
            raise ValueError("acquisition order")
        last = level
        name = step["learn"]
        if name in known | stances:
            raise ValueError("duplicate acquisition " + name)
        rank = entry["rank"]
        il = level + fighter // 2
        if rank is None or rank > (il + 1) // 2:
            raise ValueError("initiator level too low for " + name)
        stance = entry["stance"]
        if stance and not stances and rank != 1:
            raise ValueError("first stance must be level one")
        if "replace" in step:
            if (
                stance
                or level not in (4, 6, 8)
                or step["replace"] not in known
                or any(x["level"] == level and "replace" in x for x in checks)
            ):
                raise ValueError("illegal exchange")
            known.remove(step["replace"])
        required = 0
        support = []
        if entry["prerequisite"]:
            required, discipline = entry["prerequisite"]
            support = sorted(
                n for n in known | stances if t.sources()[n]["record"]["discipline"] == discipline
            )
            if len(support) < required:
                raise ValueError("discipline prerequisite " + name)
        (stances if stance else known).add(name)
        if len(known) > [0, 3, 4, 5, 5, 6, 6, 7, 7][level] or len(stances) > (
            1 if level < 4 else 2
        ):
            raise ValueError("too many acquisitions")
        checks.append(
            dict(**step, initiator=il, required=required, support=support, source=t.evidence(name))
        )
    if (
        len(prepared) != len(set(prepared))
        or set(prepared) - known
        or len(prepared) > min(limit, 3 if classes["warblade"] < 5 else 4)
    ):
        raise ValueError("illegal preparation")
    return dict(known=sorted(known), stances=sorted(stances), checks=checks)


def prepare_repertoire(card, selection):
    """Bind an explicit selection to the acquired Warblade ledger and pinned adapters."""
    if card.get("system") not in ("35", "hybrid"):
        raise ValueError("Warblade preparation requires a 3.5 or hybrid sheet")
    if not isinstance(selection, dict) or set(selection) != {"readied", "stance", "parameters"}:
        raise ValueError("expected readied maneuvers, starting stance and parameters")
    readied = selection["readied"]
    if not isinstance(readied, list) or any(not isinstance(name, str) for name in readied):
        raise ValueError("expected a list of readied maneuver names")
    ledger = warblade(card["classes"], card["training"], readied, card["prepared_limit"])
    stance = selection["stance"]
    if stance not in ledger["stances"]:
        raise ValueError("unlearned starting stance")
    params = selection["parameters"]
    if not isinstance(params, dict) or set(params) - set(ledger["known"]):
        raise ValueError("parameters require a currently known maneuver")
    mapped = {name: t.maneuver(name, **params.get(name, {})) for name in readied}
    mapped[stance] = t.maneuver(stance)
    if set(ledger["stances"]) == {"Pearl of Black Doubt", "Punishing Stance"}:
        t.stance_options(mapped)
    rules = card["abilities"]
    for name in ledger["known"] + ledger["stances"]:
        if name not in mapped:
            rules.pop(name, None)
    rules.update(mapped)
    if "policy" in card:
        card["policy"] = [n for n in card["policy"] if n in rules]
        card["policy"].extend(n for n in rules if n not in card["policy"])
    return [t.evidence(n) for n in dict.fromkeys([*readied, *ledger["stances"]])]


def passive(card):
    """Apply only explicitly uncounted bonuses to supplied base totals."""
    grants = card.get("passive_feats", {})
    if not grants:
        return []
    if card.get("system") not in ("35", "hybrid") or not isinstance(grants, dict):
        raise ValueError("expected native passive feat map")
    updated = deepcopy(card)
    receipts = []
    for name, mode in grants.items():
        row = t.sources()[name]
        if mode not in ("included", "add") or row["record"].get("prerequisite"):
            raise ValueError("unsupported passive grant " + name)
        line = (row["full"] or "").partition("\n")[0]
        m = re.fullmatch(r"\*\*Benefit:\*\* You get a \+(\d+) bonus on (.+)\.", line)
        if not m:
            raise ValueError("unsupported passive wording " + name)
        amount = int(m[1])
        target = m[2]
        if target == "initiative checks":
            fields = [(None, "initiative")]
        elif target.endswith(" saving throws"):
            fields = [
                (
                    "saves",
                    {
                        "all Will saving throws": "will",
                        "all Reflex saving throws": "ref",
                        "all Fortitude saving throws": "fort",
                    }[target],
                )
            ]
        else:
            pair = re.fullmatch(r"all (.+) checks and (.+) checks", target)
            if not pair:
                raise ValueError("unsupported skill bonus")
            fields = [("skills", x) for x in pair.groups()]
        changes = []
        for group, key in fields:
            totals = updated[group] if group else updated
            matches = [k for k in totals if k.casefold() == key.casefold()]
            if len(matches) != 1:
                raise ValueError("supply unique base total for " + key)
            k = matches[0]
            old = t.number(totals[k])
            totals[k] = old + (amount if mode == "add" else 0)
            changes.append(dict(field=key, before=old, after=totals[k], bonus=amount))
        receipts.append(dict(**t.evidence(name), mode=mode, changes=changes))
    card.update(updated)
    card["passive_feats"] = {n: "included" for n in grants}
    return receipts


@lru_cache(maxsize=1)
def feat_index():
    return {
        r["name"].casefold(): r
        for r in t.registry()
        if r["fam"] == "feat" and r["book"] == "SRD 3.5" and r.get("full")
    }


def feat_evidence(name):
    """Return the exact bundled SRD receipt for one named feat."""
    row = feat_index().get(name.casefold()) if isinstance(name, str) else None
    if not row:
        raise ValueError("missing exact SRD feat " + str(name))
    return {"name": row["name"], "sha256": t.digest(row)}


def selected_feats(card):
    """Check current qualification within each named selection, without adding bonuses."""
    index = feat_index()
    entries = card.get("feat_selections", [])
    sources = card.get("proficiencies", {})
    if not isinstance(entries, list) or not isinstance(sources, dict):
        raise ValueError("invalid selected feat inputs")
    if any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
        for k, v in sources.items()
    ):
        raise ValueError("proficiencies require named evidence")
    known = {k.strip().casefold(): v for k, v in sources.items()}
    if len(known) != len(sources):
        raise ValueError("duplicate proficiency")
    nodes = {}
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"name", "choice"}
            or any(not isinstance(v, str) or not v.strip() for v in entry.values())
        ):
            raise ValueError("expected named feat and choice")
        key = tuple(entry[k].strip().casefold() for k in ("name", "choice"))
        if key in nodes:
            raise ValueError("duplicate selected feat")
        nodes[key] = entry
    supported = {
        "weapon focus",
        "greater weapon focus",
        "weapon specialization",
        "greater weapon specialization",
        "improved critical",
        "skill focus",
        "exotic weapon proficiency",
    }
    cache = {}

    def check(key):
        if key in cache:
            return cache[key]
        name, choice = key
        row = index.get(name)
        if name not in supported or not row:
            raise ValueError("unsupported selected feat " + name)
        checks = []

        def minimum(label, actual, need):
            checks.append(
                dict(
                    requirement=label,
                    actual=actual,
                    status=(
                        "review" if type(actual) != int else "pass" if actual >= need else "fail"
                    ),
                )
            )

        text = row["record"].get("prerequisite") or ""
        for clause in filter(None, re.split(r",\s*", text.rstrip("."))):
            part = clause.casefold()
            if part in ("proficiency with selected weapon", "proficient with weapon"):
                grant = ("exotic weapon proficiency", choice)
                if grant in nodes:
                    status = check(grant)["status"]
                    evidence = nodes[grant]["name"]
                else:
                    evidence = known.get(choice)
                    status = "pass" if evidence else "review"
                checks.append(dict(requirement=clause, evidence=evidence, status=status))
            elif part.endswith(" with selected weapon"):
                dep = (part.removesuffix(" with selected weapon"), choice)
                checks.append(
                    dict(
                        requirement=clause, status=check(dep)["status"] if dep in nodes else "fail"
                    )
                )
            elif m := re.fullmatch(r"fighter level (\d+)(?:st|nd|rd|th)", part):
                minimum(clause, card.get("classes", {}).get("fighter", 0), int(m[1]))
            elif m := re.fullmatch(r"base attack bonus \+(\d+)", part):
                minimum(clause, card.get("bab"), int(m[1]))
            elif (
                name == "exotic weapon proficiency"
                and part == "base attack bonus +1 (plus str 13 for bastard sword or dwarven waraxe)"
            ):
                minimum("BAB +1", card.get("bab"), 1)
                if choice in ("bastard sword", "dwarven waraxe"):
                    minimum("Str 13", card.get("attributes", {}).get("str"), 13)
                else:
                    checks.append(dict(requirement="verify selected category", status="review"))
            else:
                checks.append(dict(requirement=clause, status="review"))
        status = next(
            (v for v in ("fail", "review") if any(r["status"] == v for r in checks)), "pass"
        )
        entry = nodes[key]
        result = dict(
            name=entry["name"] + " (" + entry["choice"] + ")",
            status=status,
            checks=checks,
            sha256=t.digest(row),
        )
        cache[key] = result
        return result

    return [check(key) for key in nodes]


def fighter_history(card):
    """Check a Fighter-first selection ledger at purchase time, not just final level."""
    history = card.get("fighter_first_selections", [])
    if not isinstance(history, list):
        raise ValueError("expected Fighter selection history")
    owned = card.get("feat_selections", [])
    previous = 0
    slots = set()
    acquired = []
    ordinary = []
    results = []
    for step in history:
        if not isinstance(step, dict) or set(step) != {"level", "name", "choice"}:
            raise ValueError("invalid Fighter selection")
        level = t.number(step["level"])
        if (
            level < previous
            or level < 1
            or level > card.get("classes", {}).get("fighter", 0)
            or (level != 1 and level % 2)
            or level in slots
        ):
            raise ValueError("invalid Fighter bonus slot")
        snapshot = dict(card, bab=level, classes={"fighter": level}, feat_selections=acquired)
        if step["choice"] is None:
            name = step["name"]
            if (
                name not in ("Combat Expertise", "Improved Disarm")
                or name not in card.get("audit_feats", [])
                or name in ordinary
            ):
                raise ValueError("unsupported or repeated Fighter bonus feat")
            ordinary.append(name)
            check = feat_audit(snapshot, ordinary)[-1]
        else:
            entry = dict(name=step["name"], choice=step["choice"])
            if entry not in owned or entry in acquired:
                raise ValueError("selection absent or repeated")
            if entry["name"].casefold() not in (
                "weapon focus",
                "weapon specialization",
                "greater weapon focus",
                "greater weapon specialization",
                "improved critical",
                "exotic weapon proficiency",
            ):
                raise ValueError("unsupported Fighter bonus selection")
            acquired.append(entry)
            check = selected_feats(snapshot)[-1]
        if check["status"] != "pass":
            raise ValueError(f"Fighter {level} cannot certify {step['name']}")
        results.append(dict(level=level, **check))
        previous = level
        slots.add(level)
    return results


def feat_audit(card, names):
    """Current qualification only. Unknown clauses always require review."""
    if card.get("system") not in ("35", "hybrid"):
        raise ValueError("expected native feat sheet")
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError("expected feat list")
    index = feat_index()
    ranks = sheets.skill_ranks(card)
    owned = {s.casefold() for s in names}
    result = []
    for name in names:
        row = index.get(name.casefold())
        if not row:
            result.append(
                dict(
                    name=name,
                    status="review",
                    checks=[dict(requirement="missing exact SRD feat", status="review")],
                )
            )
            continue
        text = row["record"].get("prerequisite") or ""
        checks = []
        if not text and re.search(r"\*\*Prerequisites?:", row["full"], re.I):
            checks.append(dict(requirement="unindexed prerequisite", status="review"))
        for part in filter(None, re.split(r",\s*", text.rstrip("."))):
            m = re.fullmatch(r"(Str|Dex|Con|Int|Wis|Cha|base attack bonus) \+?(\d+)", part, re.I)
            if m:
                k = m[1].lower()
                actual = (
                    card.get("bab")
                    if k == "base attack bonus"
                    else card.get("attributes", {}).get(k)
                )
                status = (
                    "review" if type(actual) != int else "pass" if actual >= int(m[2]) else "fail"
                )
            elif rank := re.fullmatch(r"([A-Za-z][A-Za-z '()-]*?) (\d+) ranks?", part, re.I):
                actual = ranks.get(rank[1].casefold())
                minimum = int(rank[2])
                status = "review" if actual is None else "pass" if actual >= minimum else "fail"
                checks.append(dict(requirement=part, status=status, ranks=actual, minimum=minimum))
                continue
            elif part.casefold() in index:
                status = "pass" if part.casefold() in owned else "fail"
            else:
                status = "review"
            checks.append(dict(requirement=part, status=status))
        status = next(
            (v for v in ("fail", "review") if any(x["status"] == v for x in checks)), "pass"
        )
        result.append(dict(name=name, status=status, checks=checks, sha256=t.digest(row)))
    # A dependent feat cannot certify while its supporting feat is unresolved.
    changed = True
    while changed:
        changed = False
        states = {x["name"].casefold(): x["status"] for x in result}
        for item in result:
            for check in item["checks"]:
                dep = states.get(check["requirement"].casefold())
                if dep in ("fail", "review"):
                    check["status"] = dep
            statuses = {check["status"] for check in item["checks"]}
            status = "fail" if "fail" in statuses else "review" if "review" in statuses else "pass"
            if status != item["status"]:
                item["status"] = status
                changed = True
    return result


def monk_progression(level, rules):
    """3.5 class thresholds only. Separate grants must be evaluated independently."""
    if t.number(level) < 0:
        raise ValueError("negative Monk level")
    slots = max(
        (len(e.get("flurry_slots", [])) for rule in rules.values() for e in rule["effects"]),
        default=0,
    )
    return [
        dict(
            feature=name,
            required=minimum,
            level=level,
            eligible=level >= minimum,
            levels_short=max(0, minimum - level),
            binding=binding,
        )
        for name, minimum, binding in [
            ("Flurry of Blows", 1, slots >= 1),
            ("Greater Flurry", 11, slots >= 2),
            ("Quivering Palm", 15, "Quivering Palm" in rules),
        ]
    ]
