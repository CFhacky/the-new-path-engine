"""Deterministic priorities based on the acting character's state and legal actions."""


def select(turn, i, window, legal):
    rules = turn.rules[i]
    u = turn.u[i]
    hp = turn.d[i].hp
    maximum = turn.d[i].max_hp
    reasons = {}
    # The revision is global (1 or 2) or one entry per actor, and the
    # caution step is one entry per actor: 0 neutral, -1 slightly lower
    # (owner rulings, 7 December 2026).
    revision = turn.s.get("tactics_revision", 1)
    cautious = (revision[i] if isinstance(revision, list) else revision) == 2
    caution = turn.s.get("caution", [0] * len(turn.u))[i]
    target = turn.other(i)
    known = u.get("assessed", {}).get(str(target))

    def rank(name):
        rule = rules[name]
        effects = rule["effects"]

        def score(value, why):
            reasons[name] = why
            return value

        if any(e["op"] == "inspect_resistance" for e in effects):
            if not cautious or known is not None:
                return score(-1, "inspection unavailable by policy or already complete")
            return score(
                15 if turn.distance(i) > 5 else -1,
                "inspect at distance and reserve the swift action up close",
            )
        if known and any(
            (e.get("sr") or "ray_cl" in e) and e.get("cl", e.get("ray_cl", 0)) + 20 < known["sr"]
            for e in effects
        ):
            return score(-1, "observed spell resistance exceeds maximum check")
        if (
            window == "before"
            and not rule.get("free")
            and u["reactions"] == 1
            and i in turn.s.get("reserve_save", [])
            and any(
                r["time"] == "save"
                and n in turn.c[i].get("policy", rules)
                and not r.get("free")
                and any(e["op"] == "reroll" for e in r["effects"])
                and turn.eligible(i, n)
                for n, r in rules.items()
            )
        ):
            return score(-1, "reserve last reaction for a save reroll")
        if rule.get("deflect"):
            return score(100, "free eligible deflection")
        if window == "swift":
            if rule.get("lock_prepared"):
                ready = any(
                    r.get("prepared") and r["time"] == "main" and turn.eligible(i, n)
                    for n, r in rules.items()
                )
                if ready:
                    return score(-1, "retain a legal prepared main action")
                return score(70, "recover expended options while an ordinary action is legal")
            if rule.get("stance_change"):
                want_guard = hp * 2 <= maximum or bool(u.get("pressure"))
                unseen = cautious and not u.get("saw_idle")
                if unseen and not want_guard and caution < 0:
                    # Slightly lower caution drops only the guard for an
                    # opponent not yet seen idle; health and pressure still count.
                    return score(
                        -1 if rule["stance_change"] == "guard" else 45,
                        "press before seeing the opponent idle (lower caution)",
                    )
                want_guard = want_guard or unseen
                if (rule["stance_change"] == "guard") == want_guard:
                    return score(
                        45,
                        "guard under pressure" if want_guard else "increase damage while healthy",
                    )
                return score(-1, "keep current stance")
        if window == "main":
            if any(e["op"] == "release" for e in effects):
                return score(95, "escape restraint")
            if any(e["op"] == "purge" for e in effects):
                return score(85, "remove ongoing impairment")
            if any(e["op"] == "heal" for e in effects):
                if cautious and hp * 3 > maximum and not u.get("saw_idle"):
                    return score(-1, "preserve main action under pressure")
                return score(
                    75 if hp * 4 <= maximum else -1, "reserve healing until quarter health"
                )
            if rule.get("opening"):
                return score(60, "test the observed opening")
            if rule.get("prepared") and any(e.get("scale", 1) > 1 for e in effects):
                return score(55, "use stronger prepared check")
            if rule.get("prepared"):
                return score(50, "use prepared action before recovery")
        return score(0, "sheet priority")

    scores = {n: rank(n) for n in legal}
    ranked = sorted((n for n in legal if scores[n] >= 0), key=lambda n: -scores[n])
    return ranked, reasons
