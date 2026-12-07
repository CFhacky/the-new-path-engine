"""Scoped scheduler selection for simulations and archived replays."""

import json
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar

if __package__:
    from . import fused_round, initiative
else:
    import fused_round, initiative

start = initiative.start
_backend = ContextVar("scheduler", default=None)


@contextmanager
def native(executable, scope="simulation"):
    if scope not in ("simulation", "replay"):
        raise ValueError("unsupported scope")
    with subprocess.Popen(
        [str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8"
    ) as proc:
        token = _backend.set((proc, scope))
        transition_token = fused_round._transition_backend.set(_transition)
        critical_token = fused_round._critical_backend.set(_critical)
        try:
            yield
        finally:
            fused_round._transition_backend.reset(transition_token)
            fused_round._critical_backend.reset(critical_token)
            _backend.reset(token)
            proc.stdin.close()


def _step(s, op, **args):
    if _backend.get() is None:
        return getattr(initiative, op)(s, **args)
    reply = _request(state=s, action=dict(op=op, **args))
    state, result = reply["state"], reply["result"]
    s.update(state)
    return result


def _request(**kwargs):
    proc, scope = _backend.get()
    request = dict(version=1, scope=scope, **kwargs)
    print(json.dumps(request), file=proc.stdin, flush=True)
    reply = json.loads(proc.stdout.readline())
    if "error" in reply:
        raise ValueError(reply["error"])
    return reply


def begin(s):
    return _step(s, "begin")


def finish(s, ready=None):
    return _step(s, "finish", ready=ready)


def interrupt(s, actor, event):
    return _step(s, "interrupt", actor=actor, event=event)


def draw(state, n):
    if type(n) is not int or not 0 < n < 2**64:
        raise ValueError("invalid die")
    return _tape(state, n)


def finish_tape(state):
    return _tape(state, None)


def _tape(state, n):
    tape = state["tape"]
    i = state.get("cursor", 0)
    if type(i) is not int or not 0 <= i <= len(tape):
        raise ValueError("invalid cursor")
    face = tape[i] if i < len(tape) else None
    if _backend.get() is not None:
        reply = _request(cursor=i, length=len(tape), face=face, requested=n)
        value = reply["value"]
        end = reply["cursor"]
    elif n is None:
        if i != len(tape):
            raise ValueError(f"unused dice at {i}")
        return None
    else:
        if i == len(tape):
            raise ValueError(f"retained dice exhausted at {i}")
        if (
            not isinstance(face, (tuple, list))
            or len(face) != 2
            or any(type(x) is not int for x in face)
            or face[0] != n
            or not 1 <= face[1] <= n
        ):
            raise ValueError(f"retained die mismatch at {i} requested d{n}, found {face}")
        value, end = face[1], i + 1
    if n is not None:
        state["cursor"] = end
    return value


def _critical(location, severity, packet, max_hp, no_brain):
    return _request(
        location=location, severity=severity, packet=packet, max_hp=max_hp, no_brain=no_brain
    )["result"]


def _transition(op, **values):
    return _request(transition=dict(op=op, **values))["result"]
