"""Scoped scheduler selection for simulations and archived replays."""

import json
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar

if __package__:
    from . import initiative
else:
    import initiative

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
        try:
            yield
        finally:
            _backend.reset(token)
            proc.stdin.close()


def _step(s, op, **args):
    if _backend.get() is None:
        return getattr(initiative, op)(s, **args)
    proc, scope = _backend.get()
    request = dict(version=1, scope=scope, state=s, action=dict(op=op, **args))
    print(json.dumps(request), file=proc.stdin, flush=True)
    reply = json.loads(proc.stdout.readline())
    if "error" in reply:
        raise ValueError(reply["error"])
    state, result = reply["state"], reply["result"]
    s.update(state)
    return result


def begin(s):
    return _step(s, "begin")


def finish(s, ready=None):
    return _step(s, "finish", ready=ready)


def interrupt(s, actor, event):
    return _step(s, "interrupt", actor=actor, event=event)
