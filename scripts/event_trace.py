"""Opt-in event snapshots. Ordinary runs retain their plain event lists."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict
from functools import wraps
import json

_sink = ContextVar("combat_trace", default=None)


@contextmanager
def capture():
    trace = dict(checkpoints=[])
    token = _sink.set(trace)
    try:
        yield trace
    finally:
        _sink.reset(token)


def frozen(value):
    return json.loads(
        json.dumps(value, default=lambda x: sorted(x) if isinstance(x, set) else str(x))
    )


class Events(list):
    def __init__(self, turn, trace):
        super().__init__(turn.events)
        self.turn = turn
        self.trace = trace
        self.base = trace["checkpoints"][-1]["cursor"] if trace["checkpoints"] else 0
        if "initial" not in trace:
            trace["initial"] = frozen(turn.s)

    def record(self, kind, payload):
        t = self.turn
        state = {k: v for k, v in t.s.items() if k not in ("sheets", "tape", "bundles", "units")}
        state["units"] = [
            dict(u, native=asdict(d), left={k: u["left"][k] for k in u["left"]})
            for u, d in zip(t.u, t.d)
        ]
        local = {
            k: getattr(t, k)
            for k in (
                "i",
                "swift",
                "lock",
                "pending_recovery",
                "window",
                "target",
                "pair",
                "moved",
                "timeline",
            )
            if hasattr(t, k)
        }
        self.trace["checkpoints"].append(
            frozen(
                dict(
                    kind=kind,
                    cursor=t.s.get("cursor", self.base + len(t.dice)),
                    dice=t.dice,
                    payload=payload,
                    state=state,
                    local=local,
                )
            )
        )

    def append(self, event):
        super().append(event)
        self.record("event", event)


def traced(run):
    @wraps(run)
    def wrapper(self, plan):
        trace = _sink.get()
        if trace is None or isinstance(self.events, Events):
            return run(self, plan)
        events = self.events = Events(self, trace)
        try:
            events.record("begin", plan)
            result = run(self, plan)
            events.record("end", result)
            return dict(result, events=list(events))
        except Exception as exc:
            events.record("exception", dict(type=type(exc).__name__, message=str(exc)))
            raise
        finally:
            self.events = list(events)

    return wrapper
