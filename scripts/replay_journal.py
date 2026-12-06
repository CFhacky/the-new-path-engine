"""Recalculate individual declarations. Automatic adjudications remain recorded inputs."""

import argparse, base64, gzip, json, hashlib
from pathlib import Path
from collections import Counter
from copy import deepcopy

if __package__:
    from . import fused_round as f
else:
    import fused_round as f


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


class Rules:
    natural_limits = True
    rating = None
    confirm = 0
    immune_base = False
    fury = True

    def __init__(self, d):
        self.d = d
        self.favored = d.get("roll_twice") == "higher"

    def before(self, x, target):
        return x

    def phase_miss(self):
        return False

    def after_defense(self):
        return any(
            self.d.get(k) and f.roll_die(100) <= 50 for k in ("incorporeal_50", "ranged_miss_50")
        ) or bool(self.d.get("damage_immunity_source"))

    def damage(self, total, rolls):
        self.base = total
        return total, rolls

    def riders(self):
        d = self.d
        armor = (
            0
            if d["input"]["attacker"]["weapon"].get("ignores_armor")
            else d["input"]["targets"][0]["dr"]
        )
        extra = f.roll_dice_expr(d["precision_dice"])[0] if d.get("precision_dice") else 0
        return [dict(applied=max(0, extra - max(0, armor - self.base)))] + [
            dict(applied=max(0, f.roll_dice_expr(e["dice"])[0] - e.get("reduction", 0)))
            for e in d.get("energy_riders", [])
        ]


def resolve(d, expected):
    k = d["kind"]
    if k == "automatic":
        check(d["effect"] == expected["effect"], "automatic text")
        return
    if k == "strike":
        data = deepcopy(d["input"])
        if d.get("critical_immunity_source"):
            data["targets"][0]["critical_immune"] = True
        actual = f.resolve_round(data, hooks=Rules(d))["strike_log"]
        for a, b in zip(actual, expected["strike_log"], strict=True):
            for (
                key
            ) in "d20_raw d20_total hit_chassis confirmed_crit defended damage_dealt target_hp_after".split():
                check(a.get(key) == b.get(key), f"{key} {a.get(key)} vs {b.get(key)}")
            for key in ("location_d10", "severity_d6"):
                check(a.get("crit_table", {}).get(key) == b.get("crit_table", {}).get(key), key)
            check(
                a.get("fury", {}).get("bonus_damage", 0)
                == b.get("fury", {}).get("bonus_damage", 0),
                "Fury",
            )
        return sum(a["damage_dealt"] + a.get("fury", {}).get("bonus_damage", 0) for a in actual)
    elif k == "dice":
        total = f.roll_dice_expr(d["dice"])[0]
        check(total == expected["total"], "dice total")
        return total
    elif k in ("check", "save"):
        x = f.roll_die(20)
        if d.get("roll_twice"):
            x = (max if d["roll_twice"] == "higher" else min)(x, f.roll_die(20))
        total = x + d["modifier"]
        ok = total >= d["dc"]
        if d.get("natural_1_20") and x in (1, 20):
            ok = x == 20
        check(total == expected["total"] and ok == expected["success"], "check result")
    else:
        raise ValueError(k)


def replay(path):
    raw = path.read_bytes()
    if path.suffix == ".b64":
        raw = gzip.decompress(base64.b64decode(raw))
    pending = {}
    counts = Counter()
    errors = []
    events = []
    seen = set()
    for row in map(json.loads, raw.splitlines()):
        key = row["event_id"]
        kind = row["record_type"]
        if kind == "recovered_original_receipt":
            counts["separate_receipt"] += 1
            check(key not in seen, "duplicate recovery")
            seen.add(key)
            original = row["original_input"]
            row = row["original_result"]
            check(row["event_id"] == key, "recovered identity")
            pending[key] = (original, row["raw_dice"])
            kind = row["record_type"]
        if kind == "declaration":
            check(key not in seen, "duplicate " + key)
            seen.add(key)
            pending[key] = (row["declaration"], [])
        elif kind == "die":
            pending[key][1].append({k: row[k] for k in ("index", "sides", "raw")})
        else:
            check(kind == "resolved", "unknown record")
            d, tape = pending.pop(key)
            check(d == row["declaration"] and tape == row["raw_dice"], "receipt " + key)
            counts[d["kind"]] += 1
            counts["dice_faces"] += len(tape)
            check([v["index"] for v in tape] == list(range(1, len(tape) + 1)), "die sequence")
            queue = list(reversed(tape))

            def die(n):
                check(bool(queue), "extra die")
                v = queue.pop()
                check(
                    v["sides"] == n and 1 <= v["raw"] <= n, f"expected d{v['sides']} requested d{n}"
                )
                return v["raw"]

            event = dict(
                id=key,
                kind=d["kind"],
                dice=len(tape),
                status="recorded" if d["kind"] == "automatic" else "matched",
            )
            try:
                with f.using_dice(die):
                    amount = resolve(d, row["result"])
                    if amount is not None:
                        event["amount"] = amount
                check(not queue, f"{len(queue)} unused")
            except (ValueError, KeyError, TypeError) as exc:
                event.update(status="different", reason=str(exc))
                errors.append(event)
            events.append(event)
    check(not pending and events, "incomplete journal")
    return dict(sha256=hashlib.sha256(raw).hexdigest(), counts=counts, errors=errors, events=events)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal", type=Path)
    report = replay(p.parse_args().journal)
    print(json.dumps(report, indent=2))
    raise SystemExit(bool(report["errors"]))
