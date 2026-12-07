"""Check acquisition history independently of the current preparation."""

import re
from copy import deepcopy
from functools import lru_cache

if __package__:
    from . import transcribed as t
else:
    import transcribed as t


def warblade(classes, history, prepared, limit):
    # Class table through Warblade 8, inclusive. Only Fighter multiclassing covered.
    if set(classes) - {"fighter", "warblade"} or not 1 <= classes.get("warblade", 0) <= 8:
        raise ValueError("unsupported Warblade progression")
    t.number(classes["warblade"])
    t.number(limit)
    fighter = t.number(classes.get("fighter", 0))
    if fighter < 0:
        raise ValueError("negative Fighter level")
    known = set()
    stances = set()
    checks = []
    last = 0
    for step in history:
        level = t.number(step["level"])
        if not last <= level <= classes["warblade"] or level < 1:
            raise ValueError("acquisition order")
        last = level
        name = step["learn"]
        if name in known | stances:
            raise ValueError("duplicate acquisition " + name)
        rec = t.sources()[name]["record"]
        if not rec.get("discipline"):
            raise ValueError("expected a maneuver or stance")
        rank = re.search(r"warblade (\d+)", rec["level"], re.I)
        il = level + fighter // 2
        if not rank or int(rank[1]) > (il + 1) // 2:
            raise ValueError("initiator level too low for " + name)
        stance = rec["type"] == "Stance"
        if stance and not stances and int(rank[1]) != 1:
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
        if rec["prerequisite"]:
            match = re.fullmatch(r"(One|Two|Three) (.+) maneuvers?", rec["prerequisite"])
            if not match:
                raise ValueError("unmapped prerequisite " + name)
            required = ["", "One", "Two", "Three"].index(match[1])
            support = sorted(
                n for n in known | stances if t.sources()[n]["record"]["discipline"] == match[2]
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


def feat_audit(card, names):
    """Current qualification only. Unknown clauses always require review."""
    if card.get("system") not in ("35", "hybrid"):
        raise ValueError("expected native feat sheet")
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError("expected feat list")
    index = feat_index()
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
            if item["status"] != "pass":
                continue
            for check in item["checks"]:
                dep = states.get(check["requirement"].casefold())
                if dep in ("fail", "review"):
                    item["status"] = dep
                    check["status"] = dep
                    changed = True
                    break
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
