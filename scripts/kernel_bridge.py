"""Scoped scheduler selection for simulations and archived replays.

The kernel turn is the default step. ``session`` opens the release kernel
(``native/target/release/new-path-kernel[.exe]``, or the executable named by
``NEW_PATH_KERNEL``) and ``default_step`` runs one roster turn on it. Both
fail closed with ``KernelMissing`` when there is no executable: nothing falls
back to the Python roster silently. The Python roster (``roster.step``) stays
the reference, reached only by an explicit rollback (``--python`` on the
command lines, ``kernel=False`` or ``step=roster.step`` in code).
"""

from collections import Counter
import itertools
import json
import os
from pathlib import Path
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar

if __package__:
    from . import event_trace, fused_round, initiative
else:
    import event_trace, fused_round, initiative

start = initiative.start
_backend = ContextVar("scheduler", default=None)
# A Counter receiving the transitions of every kernel turn (``counting``).
_counting = ContextVar("kernel transition counts", default=None)

KERNEL_ENV = "NEW_PATH_KERNEL"
NATIVE = Path(__file__).resolve().parents[1] / "native"
RELEASE = NATIVE / "target" / "release" / ("new-path-kernel.exe" if os.name == "nt" else "new-path-kernel")
ROLLBACK = "pass --python (or step=roster.step) for the Python reference rollback"


class KernelMissing(FileNotFoundError):
    """No kernel executable where the default step looks for one.

    The default step fails closed: it never falls back to the Python roster."""


def executable(path=None, build=False):
    """The kernel executable: ``path``, else ``$NEW_PATH_KERNEL``, else the release build.

    With ``build`` a missing release build is built first
    (``cargo build --locked --release``). Raises ``KernelMissing`` when there
    is still no executable."""
    if path is not None:
        chosen = Path(path)
    elif os.environ.get(KERNEL_ENV):
        chosen = Path(os.environ[KERNEL_ENV])
    else:
        chosen = RELEASE
        if build and not chosen.is_file():
            subprocess.run(["cargo", "build", "--locked", "--release"], cwd=NATIVE, check=True)
    if not chosen.is_file():
        raise KernelMissing(
            f"no kernel executable at {chosen}: build it with "
            f"`cd native && cargo build --locked --release` or set {KERNEL_ENV}; {ROLLBACK}"
        )
    return chosen.resolve()


@contextmanager
def session(scope="simulation", path=None, build=False):
    """The kernel for the default step.

    Reuses the kernel already open in this context (``native``); otherwise
    opens ``executable(path, build)`` for the block. Fails closed with
    ``KernelMissing``."""
    if _backend.get() is not None and path is None:
        yield
        return
    with native(executable(path, build), scope):
        yield


def default_step(state, plan=None):
    """One roster turn on the kernel: ``roster.step``'s contract.

    Uses the open kernel session, or opens one for this turn alone. Raises
    ``KernelMissing`` without a kernel and ``Unsupported`` outside the
    kernel's slice; it never falls back to the Python roster."""
    with session():
        return turn(state, plan)


@contextmanager
def counting():
    """A Counter of the kernel transitions every kernel turn in the block used."""
    seen = Counter()
    token = _counting.set(seen)
    try:
        yield seen
    finally:
        _counting.reset(token)


@contextmanager
def native(executable, scope="simulation"):
    if scope not in ("simulation", "replay"):
        raise ValueError("unsupported scope")
    with subprocess.Popen(
        [str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8"
    ) as proc:
        _kept.pop(id(proc), None)
        token = _backend.set((proc, scope))
        transition_token = fused_round._transition_backend.set(_transition)
        critical_token = fused_round._critical_backend.set(_critical)
        try:
            yield
        finally:
            fused_round._transition_backend.reset(transition_token)
            fused_round._critical_backend.reset(critical_token)
            _backend.reset(token)
            _kept.pop(id(proc), None)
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


class Unsupported(NotImplementedError):
    """The kernel turn does not cover this state or declaration.

    Not a ValueError, so a combat log never records it as a rejected
    declaration and nothing falls back to the Python resolver."""


def _like(value, reference):
    """``value`` with its mapping keys in ``reference``'s order, new keys last."""
    if isinstance(value, dict) and isinstance(reference, dict):
        keys = [k for k in reference if k in value] + [k for k in value if k not in reference]
        return {k: _like(value[k], reference.get(k)) for k in keys}
    if isinstance(value, list) and isinstance(reference, list):
        return [_like(v, reference[i] if i < len(reference) else None) for i, v in enumerate(value)]
    return value


# Key order of records the kernel creates, as roster.py creates them.
_TIMELINE = dict.fromkeys(("order", "pending", "round", "ready", "opened"))
_READY = dict.fromkeys(("against", "when", "action", "within"))
_SUMMON = dict.fromkeys(("by", "state", "rule", "from", "duration", "until"))
_ACTIVITY = dict.fromkeys(("index", "feet", "speed", "combat", "speaking", "physical", "silent"))
# abilities.Turn appends every modifier in one key order.
_MOD = dict.fromkeys(("stat", "value", "group", "until", "expiry", "bonus"))
# combat_log prints a strike's defense options in the reference's order.
_DEFENSE = dict.fromkeys(("dodge", "parry", "prior_parries", "dodge_basis"))
# roster.Turn.begin_effects queues a sustained spell in one key order.
_ONGOING = dict.fromkeys(("name", "target", "left"))
# and records its spell resistance roll in one key order.
_SPELL = dict.fromkeys(("actor", "spell", "roll", "cl", "sr"))
# roster.Turn.lay_zone lays a field's zone (a persistent area's with its
# owner and effects) in one key order.
_ZONE = dict.fromkeys(("min", "max", "tags", "start", "end", "radius", "owner", "effects", "pulse", "enter",
                        "drift", "away", "seek"))
# abilities.Turn.fire builds a choice record (trace_choices) in this order.
_DECISION = dict.fromkeys(("decision", "actor", "legal", "rejected", "reasons", "preferred"))
_DOT_TICK = dict.fromkeys(("actor", "dot", "source", "left"))
_FORCED = ("critical_knockback", "thunder_push", "telekinetic_knockback")


class _Every(list):
    """A list template whose every index is ``item``."""

    def __init__(self, item):
        super().__init__()
        self.item = item

    def __len__(self):
        return 1 << 30

    def __getitem__(self, i):
        return self.item


class _Then(_Every):
    """A list template: ``head`` as it is, then ``item`` at every later index."""

    def __init__(self, head, item):
        super().__init__(item)
        self.head = head

    def __getitem__(self, i):
        return self.head[i] if i < len(self.head) else self.item


def _unit_reference(u, added, entangled_first=False, entangled_last=False):
    """A unit's key order after a turn. roster.Turn.start_effects pops the
    acting unit's ongoing spells and adds the survivors back last, after the
    keys it ``added`` (bind's dreams); ``added`` is None for any other unit,
    and for an actor that never reached it (absent). A unit the turn
    entangled before it had dreams (the kernel's "entangled_first": an area
    reached it unbound) holds the record before bind's keys. A unit whose
    entanglement ended and was laid again this turn (the kernel's
    "entangled_last") holds it after the keys it already had: end_entangle
    pops the record and Turn.entangle adds it back last."""
    if not isinstance(u, dict):
        return u
    if isinstance(u.get("mods"), list):
        u = dict(u, mods=_Every(_MOD))
    if entangled_first and "entangled" not in u:
        u = dict(u, entangled=None)
    elif entangled_last and "entangled" in u:
        u = {k: v for k, v in u.items() if k != "entangled"}
        u["entangled"] = None
    if added is not None:
        u = {k: v for k, v in u.items() if k != "ongoing"}
    # roster.Turn.bind creates dreams, then dream.
    u = dict(u, dreams=u.get("dreams"), dream=u.get("dream"))
    if added is not None:
        u.update((k, None) for k in added if k not in u)
    return dict(u, ongoing=_Every(_ONGOING))


def _key_order(state):
    """The mapping orders roster reads and the kernel's sorted maps lose.

    roster.Turn walks ``summons`` in insertion order (which pending creature
    a casting takes, arrivals, Concentration) and summons with the rule that
    fired (the sheet's first summoning rule when an effect does not name
    it). roster.Turn.notice walks each actor's senses in
    ``roster.Turn.senses`` order (the card's, then the scene actor's).
    None when the state has neither; the kernel checks what it is sent.
    """
    if not isinstance(state, dict):
        return None
    order = {}
    senses = _sense_order(state)
    if senses is not None:
        order["senses"] = senses
    if not isinstance(state.get("summons"), dict):
        return order or None
    order["summons"] = list(state["summons"])
    sheets = state.get("sheets")
    if isinstance(sheets, list) and all(
        isinstance(x, dict) and isinstance(x.get("rules"), dict) for x in sheets
    ):
        order["summon_rules"] = [
            [
                name for name, rule in x["rules"].items()
                if isinstance(rule, dict) and isinstance(rule.get("effects"), list)
                and any(isinstance(e, dict) and e.get("op") == "summon" for e in rule["effects"])
            ]
            for x in sheets
        ]
    return order


def _sense_order(state):
    """Each actor's sense names as roster.Turn.senses yields them, or None
    when no card or actor has a sense mapping (or the shapes are not the
    reference's, which the kernel refuses on its own)."""
    actors, sheets = state.get("actors"), state.get("sheets")
    if not (isinstance(actors, list) and isinstance(sheets, list) and len(actors) == len(sheets)):
        return None
    out, found = [], False
    for actor, sheet in zip(actors, sheets):
        card = sheet.get("card") if isinstance(sheet, dict) else None
        mine = actor.get("senses") if isinstance(actor, dict) else None
        theirs = card.get("senses") if isinstance(card, dict) else None
        names = list(theirs) if isinstance(theirs, dict) else []
        names += [k for k in mine if k not in names] if isinstance(mine, dict) else []
        found = found or bool(names)
        out.append(names)
    return out if found else None


def _reference(state, plan, started=None, entangled_first=(), entangled_last=()):
    """The input state, extended with templates for records a turn may add.
    ``started`` is the kernel's record of the turn-start effects, or None;
    ``entangled_first`` the kernel's units entangled before their dreams,
    ``entangled_last`` those entangled again after an entanglement ended."""
    ready = plan.get("ready") if isinstance(plan.get("ready"), dict) else _READY
    held = {x["id"]: ready for x in state.get("actors", []) if isinstance(x, dict) and "id" in x}
    held.update(state.get("held") or {})
    extra = {}
    if isinstance(state.get("summons"), dict):
        extra["summons"] = {k: _SUMMON for k in state["summons"]}
    ids = [x["id"] for x in state.get("actors", []) if isinstance(x, dict) and "id" in x]
    activity = {k: _ACTIVITY for k in ids}
    activity.update(state.get("activity") or {})
    units = state.get("units")
    if isinstance(units, list):
        actor = (started or {}).get("actor")
        extra["units"] = [_unit_reference(u, started.get("added", ()) if k == actor else None,
                                          k in entangled_first, k in entangled_last)
                          for k, u in enumerate(units)]
    out = dict(state, timeline=state.get("timeline") or _TIMELINE, held=held, activity=activity,
               **extra)
    # roster.Turn.begin_effects appends a field's zone. A scene without
    # zones gains the key mid-turn: after the turn-start timeline and held
    # actions, before the activity record_activity adds at the turn's end.
    zones = state.get("zones", [])
    if not isinstance(zones, list):
        return out
    if "zones" in state:
        out["zones"] = _Then(zones, _ZONE)
        return out
    keys = list(out)
    at = keys.index("activity") if "activity" not in state else len(keys)
    keys.insert(at, "zones")
    out["zones"] = _Then([], _ZONE)
    return {k: out[k] for k in keys}


def _events_like(value, plan, state=None):
    """Order each declared Ready inside events as the declaration orders it,
    each strike's defense options as the reference prints them, and each
    choice record (``trace_choices``) as ``abilities.Turn.fire`` builds it."""
    ready = plan.get("ready") if isinstance(plan.get("ready"), dict) else _READY
    if isinstance(value, dict):
        if isinstance(value.get("events"), list):
            value["events"] = [_events_like(e, plan, state) for e in value["events"]]
        if isinstance(value.get("ready"), dict):
            value["ready"] = _like(value["ready"], ready)
        if isinstance(value.get("created"), dict):
            value["created"] = _like(value["created"], _ZONE)
        _defense_like(value)
        value = _decision_like(value, state)
        if "spell" in value and "roll" in value:
            return _like(value, _SPELL)
        if "dot" in value and "source" in value:
            # abilities.Turn ticks a damage-over-time effect in this order.
            return _like(value, _DOT_TICK)
        forced = next((k for k in _FORCED if k in value), None)
        if forced and "origin" in value:
            # roster.Turn.displace_ground: actor, target, origin, the push's
            # own detail, then its outcome.
            return _like(value, dict.fromkeys(("actor", "target", "origin", forced, "reason",
                                               "destination")))
    return value


def _defense_like(event):
    """Put a fixture Dodge basis last in a strike's defense options."""
    options = event.get("defense_options")
    if isinstance(options, dict) and "dodge_basis" in options:
        event["defense_options"] = _like(options, _DEFENSE)


def _decision_like(event, state):
    """A choice record in the reference's order.

    ``abilities.Turn.fire`` lists ``rejected`` in the actor's policy order
    (the card's ``policy``, else the sheet's rule order) and ``reasons`` in
    ``legal`` order (``tactics.select`` ranks the legal choices in turn);
    ``combat_log.markdown`` prints ``rejected`` in that order."""
    if not (isinstance(event, dict) and "decision" in event and "legal" in event):
        return event
    event = _like(event, _DECISION)
    sheets = state.get("sheets") if isinstance(state, dict) else None
    actor = event.get("actor")
    sheet = (sheets[actor] if isinstance(sheets, list) and isinstance(actor, int)
             and 0 <= actor < len(sheets) and isinstance(sheets[actor], dict) else {})
    rules = sheet.get("rules") if isinstance(sheet.get("rules"), dict) else {}
    card = sheet.get("card") if isinstance(sheet.get("card"), dict) else {}
    policy = card.get("policy", list(rules))
    if isinstance(event.get("rejected"), dict) and isinstance(policy, list):
        event["rejected"] = _like(event["rejected"], dict.fromkeys(policy))
    if isinstance(event.get("reasons"), dict) and isinstance(event.get("legal"), list):
        event["reasons"] = _like(event["reasons"], dict.fromkeys(event["legal"]))
    return event


def turn(state, plan=None, counts=None, *, shared_sheets=False, ordered=True):
    """One roster turn executed by the kernel, with ``roster.step``'s contract.

    The kernel owns turn order, eligibility, costs, reaction ordering, effect
    execution and state changes. Returns ``(next_state, log)``. A refused
    declaration raises ValueError and leaves ``state`` untouched; a state or
    declaration outside the kernel's slice raises ``Unsupported``. Under an
    ``event_trace.capture`` the kernel's checkpoints are recorded, so
    ``combat_log`` records a kernel turn as it records a Python one.
    ``counts`` (a Counter) receives the kernel transitions the turn used.

    With ``shared_sheets`` the returned state holds the same ``sheets``
    object as ``state`` instead of a copy, and the kernel keeps the sheets it
    was last sent: while a caller steps the state it got back, the sheets
    cross the pipe once. The caller must not change those sheets in place.
    With ``ordered=False`` the returned state and log keep the kernel's key
    order (sorted) instead of Python's: equal as data, cheaper for a caller
    that feeds the state straight back in. The checkpoints a capture records
    keep the kernel's order too (modifier records excepted), so
    ``combat_log.changes`` lists changed paths in that order;
    ``combat_log.replay`` compares them as data.
    """
    if _backend.get() is None:
        raise RuntimeError("the kernel turn needs kernel_bridge.native")
    proc, scope = _backend.get()
    sink = event_trace._sink.get()
    # The kernel copies the state at every checkpoint; ask for them only
    # when a trace is being captured.
    # The turn never writes the static keys (sheets, tape, bundles): encode
    # each state key once, send the request, and decode the static ones from
    # that text instead of asking the kernel to echo them back.
    keep = None
    if shared_sheets and isinstance(state, dict) and "sheets" in state:
        # The kernel holds the sheets last sent with a token; ``snapshot`` is
        # a private copy of them. The same object is trusted (the caller does
        # not change shared sheets); another object must equal the copy.
        kept = _kept.get(id(proc))
        sheets = state["sheets"]
        if kept is not None and (kept[0] is sheets or kept[2] == sheets):
            _kept[id(proc)] = (sheets, kept[1], kept[2])
            keep = ', "kept_sheets": ' + json.dumps(kept[1])
        else:
            token = str(next(_tokens))
            _kept[id(proc)] = (sheets, token, None)
            keep = ', "keep_sheets": ' + json.dumps(token)
    texts = {k: json.dumps(v) for k, v in state.items()
             if not (keep and "kept_sheets" in keep and k == "sheets")} if isinstance(state, dict) else None
    order = _key_order(state)
    if texts is None or not all(isinstance(k, str) for k in texts):
        if keep:
            raise ValueError("shared_sheets needs a state mapping with string keys")
        request = dict(version=1, scope=scope,
                       turn=dict(state=state, plan=plan or {}, checkpoints=sink is not None,
                                 **({"key_order": order} if order else {})))
        line, texts = json.dumps(request), None
    else:
        line = "".join((
            '{"version": 1, "scope": ', json.dumps(scope), ', "turn": {"state": {',
            ", ".join(f"{json.dumps(k)}: {v}" for k, v in texts.items()),
            '}, "plan": ', json.dumps(plan or {}),
            ', "checkpoints": ', "true" if sink is not None else "false",
            ', "echo_static": false', keep or "",
            ', "key_order": ' + json.dumps(order) if order else "", '}}',
        ))
    print(line, file=proc.stdin, flush=True)
    reply = json.loads(proc.stdout.readline())
    if "error" in reply:
        raise RuntimeError("kernel turn protocol: " + reply["error"])
    if "unsupported" in reply:
        raise Unsupported(reply["unsupported"])
    if counts is not None:
        counts.update(reply.get("transitions", {}))
    if _counting.get() is not None:
        _counting.get().update(reply.get("transitions", {}))
    plan = plan or {}
    if sink is not None:
        if "initial" not in sink:
            sink["initial"] = event_trace.frozen(state)
        if ordered:
            # event_trace.Events.record snapshots the units last.
            # Checkpoints before start_effects keep the unit's ongoing key
            # where it was; from it on, the acting unit's ongoing is last.
            started = (reply.get("started") or {}).get("checkpoint")
            snapshots = []
            for begun in (None, reply.get("started")):
                reference = _reference(state, plan, begun, reply.get("entangled_first", ()),
                                       reply.get("entangled_last", ()))
                snapshot = {k: v for k, v in reference.items() if k != "units"}
                snapshot["units"] = reference.get("units")
                snapshots.append(snapshot)
            for n, point in enumerate(reply["checkpoints"]):
                after_start = started is not None and n >= started
                point["state"] = _like(point["state"], snapshots[after_start])
                point["payload"] = _events_like(point["payload"], plan, state)
        else:
            # combat_log.mod_text prints a modifier's keys in order, and
            # the defense options print as a mapping.
            for point in reply["checkpoints"]:
                payload = point.get("payload")
                if isinstance(payload, dict):
                    _defense_like(payload)
                    # combat_log.markdown prints the rejected choices in order.
                    point["payload"] = _decision_like(payload, state)
                for unit in point["state"].get("units") or ():
                    mods = unit.get("mods") if isinstance(unit, dict) else None
                    if isinstance(mods, list):
                        unit["mods"] = [_like(m, _MOD) for m in mods]
        sink["checkpoints"].extend(reply["checkpoints"])
    if "rejected" in reply:
        raise ValueError(reply["rejected"])
    if keep and "keep_sheets" in keep:
        sheets, token, _ = _kept[id(proc)]
        _kept[id(proc)] = (sheets, token, json.loads(texts["sheets"]))
    if not ordered:
        after = reply["state"]
        if texts is not None:
            for k in _STATIC:
                if k == "sheets" and keep:
                    after[k] = state["sheets"]
                elif k in texts:
                    after[k] = json.loads(texts[k])
        # The summons mapping's order is data to roster (which pending
        # creature a casting takes, arrivals, Concentration) and _key_order
        # sends it back on the next turn: keep the caller's order, not the
        # kernel's sorted echo. A turn never adds or removes a record.
        if (isinstance(state, dict) and isinstance(state.get("summons"), dict)
                and isinstance(after.get("summons"), dict)):
            echoed = after["summons"]
            after["summons"] = {k: echoed[k] for k in state["summons"] if k in echoed}
            after["summons"].update((k, v) for k, v in echoed.items() if k not in after["summons"])
        # Each actor's senses order is data too (roster.Turn.notice walks
        # them in order) and _sense_order sends it back on the next turn.
        if (isinstance(state, dict) and isinstance(state.get("actors"), list)
                and isinstance(after.get("actors"), list)):
            for mine, theirs in zip(state["actors"], after["actors"]):
                if not (isinstance(mine, dict) and isinstance(theirs, dict)):
                    continue
                before, echoed = mine.get("senses"), theirs.get("senses")
                if isinstance(before, dict) and isinstance(echoed, dict):
                    kept = {k: echoed[k] for k in before if k in echoed}
                    kept.update((k, v) for k, v in echoed.items() if k not in kept)
                    theirs["senses"] = kept
        for event in reply["log"].get("events") or ():
            if isinstance(event, dict):
                _defense_like(event)
        return after, reply["log"]
    reference = _reference(state, plan, reply.get("started"), reply.get("entangled_first", ()),
                           reply.get("entangled_last", ()))
    after = _like(reply["state"], reference)
    if texts is not None:
        static = {k: json.loads(texts[k]) for k in _STATIC if k in texts and not (keep and k == "sheets")}
        if keep:
            static["sheets"] = state["sheets"]
        after = {k: static[k] if k in static else after[k]
                 for k in [*reference, *after] if k in static or k in after}
    return after, _events_like(reply["log"], plan, state)


# The sheets each kernel process keeps (kernel_bridge.turn shared_sheets):
# id(process) -> (sheets object, token, private copy of what was sent).
_kept = {}
_tokens = itertools.count()

# State keys the kernel turn reads but never writes (turn.rs STATIC_KEYS).
_STATIC = ("sheets", "tape", "bundles")


def _critical(location, severity, packet, max_hp, no_brain):
    return _request(
        location=location, severity=severity, packet=packet, max_hp=max_hp, no_brain=no_brain
    )["result"]


def _transition(op, **values):
    return _request(transition=dict(op=op, **values))["result"]
