"""Ordinary turns and declared Ready windows. JSON state, no combat side effects."""


def start(order, number=1):
    if not order or len(set(order)) != len(order):
        raise ValueError("unique actors required")
    return dict(order=list(order), pending=list(order), round=number, ready={}, opened=False)


def begin(s):
    if s["opened"]:
        raise ValueError("turn already open")
    actor = s["pending"][0]
    s["ready"].pop(actor, None)
    s["opened"] = True
    return actor


def finish(s, ready=None):
    if not s["opened"]:
        raise ValueError("no ordinary turn")
    if ready is not None and (not isinstance(ready, str) or not ready):
        raise ValueError("expected declared trigger")
    actor = s["pending"].pop(0)
    if ready:
        s["ready"][actor] = ready
    s["opened"] = False
    if not s["pending"]:
        s["round"] += 1
        s["pending"] = s["order"].copy()


def interrupt(s, actor, event):
    """Call after referee confirms perception, payment and legality, before event resolves."""
    current = s["pending"][0]
    if not s["opened"] or actor == current or actor not in s["ready"] or s["ready"][actor] != event:
        raise ValueError("no matching Ready")
    del s["ready"][actor]
    s["order"].remove(actor)
    s["order"].insert(s["order"].index(current), actor)
    if actor in s["pending"]:
        s["pending"].remove(actor)
    return dict(actor=actor, before=current, event=event, ordinary=False)
