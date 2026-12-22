"""Record one roster execution as a replayable trace and a readable combat log.

``record`` steps a roster state through declared attempts. Every attempt runs
under ``event_trace.capture``. An accepted attempt commits its dice, events and
state changes. A rejected attempt is kept with its reason, the dice it drew in
the discarded copy, and a check that the committed state did not change.

``replay`` restarts from the same opening state with the recorded dice as a
retained tape (``state["tape"]``), re-declares every attempt, and compares each
event in order. It reports the first divergent event, the differing path and
the dice cursor at that event. Unused dice at the end are also a divergence.

Attempts run on the kernel turn by default (``kernel_bridge.default_step``
inside a ``kernel_bridge.session``), failing closed when there is no kernel
executable and raising ``kernel_bridge.Unsupported`` outside the kernel's
slice. ``step=roster.step`` (``--python`` on the command line) is the explicit
rollback to the Python roster resolver.

``markdown`` renders the trace as a combat log: one short line per action, with
a collapsible breakdown of dice, modifiers, thresholds, reactions, resource
costs and state changes.

Usage:
  python scripts/combat_log.py sample [--out-dir DIR] [--python]  # write the samples
  python scripts/combat_log.py verify TRACE.json [--python]       # replay a saved trace
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "scripts", ROOT / "examples" / "characters", ROOT / "migration"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import event_trace  # noqa: E402
import kernel_bridge as clock  # noqa: E402
import roster as r  # noqa: E402
from divergence import difference  # noqa: E402

FORMAT = "new-path-combat-trace/2"


class Rejected(ValueError):
    """No declaration the planner offered for a turn was legal: the fight
    cannot go on. The message names each rule's reason once."""
# Keys of a checkpoint state that are bookkeeping, not table state.
QUIET = {"cursor", "seed", "trace_choices", "adaptive", "tactics_revision", "caution", "index"}


# Raw input-file metadata on compiled sheets. These hashes cover file bytes,
# so the same sheet with LF or CRLF line endings hashes differently. They are
# provenance, kept in the trace, and are not part of the executable state.
PROVENANCE = ("inputs", "catalog_inputs", "overlay_input", "layout_input")


def executable(state):
    """The state the resolver runs on: no tape, cursor or raw file hashes."""
    clean = {k: v for k, v in state.items() if k not in ("tape", "cursor")}
    if "sheets" in clean:
        clean["sheets"] = [
            {k: v for k, v in sheet.items() if k not in PROVENANCE} for sheet in clean["sheets"]
        ]
    return clean


def provenance(state):
    return [
        {k: sheet[k] for k in PROVENANCE if k in sheet} for sheet in state.get("sheets", [])
    ]


def digest(state):
    """Executable fingerprint: canonical JSON of the compiled state."""
    text = json.dumps(event_trace.frozen(executable(state)), sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def mod_text(mod):
    rest = {k: v for k, v in mod.items() if k not in ("group", "stat", "value")}
    value = mod.get("value")
    head = f"{mod.get('stat')} {value:+d}" if type(value) is int else f"{mod.get('stat')} {value}"
    return head + "".join(f" {k}={v}" for k, v in rest.items())


def flatten(value, path=()):
    """Leaf paths of a checkpoint state. Scalar lists stay whole."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from flatten(v, path + (k,))
    elif isinstance(value, list) and any(isinstance(x, (dict, list)) for x in value):
        if value and all(isinstance(x, dict) and "group" in x for x in value):
            # Modifier lists: one leaf per entry, keyed by group, not position.
            seen = {}
            for x in value:
                key = x["group"]
                seen[key] = seen.get(key, 0) + 1
                if seen[key] > 1:
                    key = f"{key}#{seen[key]}"
                yield path + (key,), mod_text(x)
        else:
            for k, v in enumerate(value):
                yield from flatten(v, path + (k,))
    else:
        yield path, value


def changes(before, after, ids):
    def label(path):
        if len(path) > 1 and path[0] in ("units", "actors") and isinstance(path[1], int):
            rest = [p for p in path[2:] if p != "native"]
            return ".".join([ids[path[1]], *map(str, rest)])
        return ".".join(map(str, path))

    a = {p: v for p, v in flatten(before) if p[:1] and p[0] not in QUIET}
    b = {p: v for p, v in flatten(after) if p[:1] and p[0] not in QUIET}
    out = {}
    for p in dict.fromkeys([*a, *b]):
        if a.get(p, "<absent>") != b.get(p, "<absent>"):
            out[label(p)] = [a.get(p), b.get(p)]
    return out


def attempt(state, plan, cursor, step=None):
    """Run one declaration. Return (entry, new_state or None).

    ``step`` defaults to the kernel turn (``kernel_bridge.default_step``)."""
    step = step or clock.default_step
    before = digest(state)
    ids = [x["id"] for x in state["actors"]]
    with event_trace.capture() as trace:
        try:
            new, log = step(state, plan)
        except ValueError as exc:
            new, log, error = None, None, str(exc)
        else:
            error = None
    points = trace["checkpoints"]
    events, seen = [], 0
    for previous, point in zip(points, points[1:]):
        if point["kind"] == "exception":
            break
        dice = point["dice"][seen:]
        seen = len(point["dice"])
        entry = dict(
            cursor=cursor + seen - len(dice),
            dice=dice,
            changes=changes(previous["state"], point["state"], ids),
        )
        if point["kind"] == "event":
            entry["event"] = point["payload"]
        else:
            entry["end"] = True
        events.append(entry)
    if error is not None:
        drawn = points[-1]["dice"] if points else []
        spent = changes(points[0]["state"], points[-1]["state"], ids) if points else {}
        return (
            dict(
                kind="rejected",
                actor=ids[points[0]["local"]["i"]] if points else None,
                plan=event_trace.frozen(plan),
                reason=error,
                cursor=cursor,
                dice_drawn_in_discarded_copy=drawn,
                discarded_changes={
                    k: v for k, v in spent.items() if ".left." in k or k.endswith(".hp")
                },
                dice_consumed=0,
                committed_state_unchanged=digest(state) == before,
                discarded_events=events,
            ),
            None,
        )
    return (
        dict(
            kind="turn",
            actor=log["id"],
            round=log["round"],
            plan=event_trace.frozen(plan),
            skipped=log.get("skipped"),
            cursor=cursor,
            dice=log["dice"],
            events=events,
        ),
        new,
    )


def record(state, planner, *, setup=None, limit=200, step=None, retained=False):
    """``planner(state, history)`` returns the declarations to try, in order.

    The first accepted declaration ends the turn; earlier ones are recorded as
    rejected. Recording stops at a winner, at ``limit`` turns, or when the
    planner returns None. ``step`` defaults to the kernel turn, in one kernel
    session for the whole recording.
    """
    if step is None:
        with clock.session():
            return record(state, planner, setup=setup, limit=limit, step=clock.turn,
                          retained=retained)
    if ("tape" in state) != retained:
        raise ValueError("record from a live state, or pass retained=True with a tape")
    initial = deepcopy(state)
    start = state.get("cursor", 0)
    entries, cursor, turns = [], start, 0
    while state["winner"] is None and turns < limit:
        plans = planner(state, entries)
        if plans is None:
            break
        reasons = []
        for plan in plans:
            entry, new = attempt(state, plan, cursor, step)
            entries.append(entry)
            if new is not None:
                state, cursor, turns = new, cursor + len(entry["dice"]), turns + 1
                break
            reasons.append(str(entry.get("reason")))
        else:
            raise Rejected("every declaration was rejected: " + "; ".join(dict.fromkeys(reasons)))
    trace = dict(
        format=FORMAT,
        setup=setup,
        initial_sha256=digest(initial),
        provenance=event_trace.frozen(provenance(initial)),
        ids=[x["id"] for x in initial["actors"]],
        tape=[face for e in entries if e["kind"] == "turn" for face in e["dice"]],
        attempts=entries,
        final_sha256=digest(state),
        winner=state["winner"],
    )
    return trace, state, initial


def replay(trace, initial, step=None):
    """Re-declare every attempt against the retained dice and compare.

    ``step`` defaults to the kernel turn, in one kernel session for the
    whole replay."""
    if step is None:
        with clock.session("replay"):
            return replay(trace, initial, clock.turn)
    if digest(initial) != trace["initial_sha256"]:
        return dict(diverged=True, at="initial state", path=None, cursor=0)
    # Raw file hashes are reported, never compared as execution.
    raw = event_trace.frozen(provenance(initial)) != trace.get("provenance")
    state = deepcopy(initial)
    state.pop("tape", None)
    state["tape"], state["cursor"] = [list(f) for f in trace["tape"]], 0
    number = 0
    for k, expected in enumerate(trace["attempts"]):
        cursor = state["cursor"]
        if expected["kind"] == "rejected":
            # A rejected declaration replays on a copy against its own recorded
            # dice, which must be used up exactly. The committed tape cursor and
            # state must not move.
            probe = deepcopy(state)
            probe["tape"] = [list(f) for f in expected["dice_drawn_in_discarded_copy"]]
            probe["cursor"] = 0
            before = digest(state)
            actual, new = attempt(probe, expected["plan"], cursor, step)
            if new is not None:
                actual = dict(kind="turn")
            fields = ("kind", "reason", "dice_drawn_in_discarded_copy", "discarded_changes",
                      "committed_state_unchanged")
            a = {f: expected.get(f) for f in fields}
            b = {f: actual.get(f) for f in fields}
            b["committed_state_unchanged"] = (
                b.get("committed_state_unchanged") is True and digest(state) == before
                and state["cursor"] == cursor
            )
            path = difference(a, b)
            if path is not None:
                return dict(
                    diverged=True, attempt=k, event=number, cursor=cursor, path=list(path),
                    expected=a, actual=b,
                )
            continue
        try:
            actual, new = attempt(state, expected["plan"], cursor, step)
        except ValueError as exc:  # tape exhausted or a face of the wrong size
            return dict(diverged=True, attempt=k, event=number, cursor=cursor, error=str(exc))
        if actual["kind"] == "rejected":
            # Report the first record that differs before the failure, if any.
            for j, (x, y) in enumerate(zip(expected["events"], actual["discarded_events"])):
                path = difference(x, y)
                if path is not None:
                    return dict(
                        diverged=True, attempt=k, event=number + j, cursor=x["cursor"],
                        path=list(path), expected=x, actual=y, then=actual["reason"],
                    )
            return dict(
                diverged=True, attempt=k, event=number, cursor=cursor, path=["kind"],
                expected="accepted", actual=actual["reason"],
                failed_at_cursor=cursor + len(actual["dice_drawn_in_discarded_copy"]),
            )
        for j, (x, y) in enumerate(zip(expected["events"], actual["events"])):
            path = difference(x, y)
            if path is not None:
                return dict(
                    diverged=True, attempt=k, event=number + j, cursor=x["cursor"],
                    path=list(path), expected=x, actual=y,
                )
        if len(expected["events"]) != len(actual["events"]):
            j = min(len(expected["events"]), len(actual["events"]))
            return dict(
                diverged=True, attempt=k, event=number + j, cursor=state["cursor"],
                path=["events", j], expected=len(expected["events"]),
                actual=len(actual["events"]),
            )
        number += len(expected["events"])
        state = new
    try:
        clock.finish_tape(state)
    except ValueError as exc:
        return dict(diverged=True, at="end", cursor=state["cursor"], error=str(exc))
    if digest(state) != trace["final_sha256"]:
        return dict(diverged=True, at="final state", cursor=state["cursor"])
    result = dict(diverged=False, events=number, cursor=state["cursor"])
    if raw:
        result["raw_inputs_differ"] = True
    return result


# ---------------------------------------------------------------- rendering


def name(trace, k):
    return trace["ids"][k] if isinstance(k, int) and 0 <= k < len(trace["ids"]) else str(k)


def faces(dice):
    return ", ".join(f"d{n}={x}" for n, x in dice) or "none"


WINDOWS = {
    "main": "main action", "swift": "swift action", "before": "reaction to an attack roll",
    "miss": "reaction to a miss", "hurt": "reaction to being hurt", "hit": "after a hit",
    "parried": "after a Parry",
    "opponent_end": "at the opponent's turn end", "save": "on a save", "targeted": "when targeted",
}


SCORE_NAMES = dict(str="Strength", dex="Dexterity", con="Constitution", int="Intelligence",
                   wis="Wisdom", cha="Charisma")
ABILITY_LOSS = ("ability_damage", "ability_heal")


def ability_loss_text(trace, e):
    """Ability damage, drain and healing (abilities ABILITY_DAMAGE)."""
    target = name(trace, e["target"])
    if e["effect"] == "ability_heal":
        what = "every score" if e["stat"] == "all" else SCORE_NAMES[e["stat"]]
        return f"{target} heals {e['value']} ability damage ({what})"
    score = SCORE_NAMES[e["stat"]]
    kind = "drain" if e.get("drain") else "damage"
    if "immune" in e:
        why = {"immune": "immune", "nonability": f"no {score} score"}.get(e["immune"], e["immune"])
        return f"{target} takes no {score} {kind} ({why})"
    hp = f"; {e['hp']} HP" if "hp" in e else ""
    return f"{target} takes {e['value']} {score} {kind} ({score} now {e['score']}{hp})"


CHARACTERISTIC_NAMES = {"ws": "WS", "bs": "BS", "s": "S", "t": "T", "ag": "Ag", "int": "Int",
                        "per": "Per", "wp": "WP", "fel": "Fel"}


def lasting(rounds):
    if rounds == "snap":
        # 40K Fear: until a Willpower Test at the start of its Turn passes.
        return "until it snaps out of it"
    return "for the fight" if rounds == "fight" else f"for {rounds} round{'s' * (rounds != 1)}"


def critical_text(trace, e):
    """abilities 40K CRITICAL DAMAGE events, or None."""
    who = name(trace, e["actor"]) if "actor" in e else None
    if "critical_damage" in e:
        ignored = " (ignored: The Stuff of Nightmares)" if e.get("nightmare_ignored") else ""
        return (f"{name(trace, e['target'])} takes Critical Damage {e['critical_damage']} "
                f"({e['damage_type']}, {e['location']}): {e['critical_effect']}{ignored}")
    if "critical_death" in e:
        return f"{who} dies of Critical Damage"
    if "explodes_m" in e:
        hit = (f": {name(trace, e['target'])} is caught, {e['rolled']} Explosive, {e['damage']} "
               f"through armour" if "target" in e else ": no one in reach")
        return f"{who} explodes (2d10 m blast: {e['explodes_m']} m){hit}"
    if "immobile" in e:
        return f"{who} cannot drive {lasting(e['immobile'])}"
    if "speed_lost_m" in e:
        return (f"{who} loses {e['speed_lost_m']} m of Tactical Speed (speed {e['speed_left']} ft"
                + (", immobilised)" if not e["speed_left"] else ")"))
    if "weapon_destroyed" in e:
        if e["weapon_destroyed"] is None:
            return f"{who} has no weapon left to lose"
        cook = (f"; ammo cooks off: {e['cook_off']}, {e['damage']} through armour"
                if "cook_off" in e else "")
        return (f"{who} loses its {e['weapon_destroyed']} (cook-off d100 {e['cook_off_d100']} vs "
                f"25{cook})")
    if "armour_lost" in e:
        return f"{who} loses {e['armour_lost']} armour on the {e['location']}"
    if "critical_stunned" in e:
        return f"{who} is Stunned {lasting(e['critical_stunned'])}"
    if "knocked_back_m" in e:
        return f"{who} is thrown back {e['knocked_back_m']} m"
    if "knocked_prone" in e:
        return f"{who} is knocked prone"
    if "drops_weapon" in e:
        return f"{who} drops its weapon"
    for key, text in (("arm_useless", "a useless weapon arm"), ("leg_useless", "a useless leg"),
                      ("speed_halved", "half speed"), ("blinded", "blinded"),
                      ("half_actions", "only Half Actions")):
        if key in e:
            return f"{who}: {text} {lasting(e[key])}"
    if "critical_characteristic" in e:
        k = CHARACTERISTIC_NAMES.get(e["critical_characteristic"], e["critical_characteristic"])
        if "lost" in e:
            return f"{who} loses {e['lost']} {k}"
        if "halved" in e:
            return f"{who}'s {k} is halved {lasting(e['halved'])}"
        return f"{who}'s {k} {e['changed']:+d} {lasting(e['rounds'])}"
    if "test_penalty" in e:
        tests = {"all": "all", "ws_bs": "WS and BS", "bs": "BS"}.get(e["tests"], e["tests"])
        return f"{who} takes {e['test_penalty']:+d} on {tests} tests {lasting(e['rounds'])}"
    if "fatigue_gained" in e:
        return f"{who} gains {e['fatigue_gained']} Fatigue ({e['fatigue']} in all)"
    if "passes_through" in e:
        # abilities INCORPOREAL.
        if e["passes_through"] == "insubstantial target":
            return f"{who}'s blow passes through the insubstantial {name(trace, e['target'])}"
        return f"{who}, insubstantial, cannot touch the solid {name(trace, e['target'])}"
    if e.get("phase") in ("solid", "insubstantial"):
        # abilities PHASE.
        return f"{who} turns {e['phase']} (Phase, a Half Action)"
    if "khorne_ignores" in e:
        return f"{who} ignores {e['khorne_ignores']} (Blood for the Blood God)"
    if "blood_loss" in e:
        return f"{who} suffers Blood Loss (10% chance of death each round)"
    if "death_check" in e:
        outcome = "dies" if e.get("dies") else "lives"
        return f"{who} {e['death_check']}: d100 {e['roll']} vs {e['chance']}: {outcome}"
    if "wound_check" in e:
        hurt = f": {e['damage']} damage" if "damage" in e else ": nothing"
        return f"{who} open wound: d100 {e['roll']} vs {e['wound_check']}{hurt}"
    if "battle_brother_fear" in e:
        n = e["battle_brother_fear"]
        if not n:
            return f"{who} no longer faces Fear"
        return f"{who} faces Fear {n}: {-10 * n:+d} on Willpower tests while it stands"
    if e.get("reroll_miss"):
        # abilities REROLL_MISSES.
        return f"{who} re-rolls the miss: d20 {e['old_d20']} -> {e['d20']}"
    if "pain_tokens" in e:
        # abilities POWER THROUGH PAIN.
        return f"{who} feeds on the pain: Pain Token {e['pain_tokens']} of 8"
    if "pain_fate" in e:
        return f"{who} spends 8 Pain Tokens on a Fate Point"
    if e.get("instinct"):
        # abilities INSTINCTIVE BEHAVIOUR.
        if e.get("synapse"):
            return f"{who} is under Synapse control again"
        if e.get("flees"):
            return f"{who} flees for shelter (Instinctive Behaviour: Lurk)"
        return f"{who} is Frenzied (Instinctive Behaviour: Feed)"
    if e.get("flees"):
        return f"{who} flees the fight"
    if "warp_banished" in e:
        return f"{who} fails to hold its form: {e['warp_banished']} Damage casts it back into the warp"
    if "warp_damage" in e:
        return (f"{who} loses its hold on reality: {e['warp_damage']} Damage, {e['damage']} HP "
                f"({who} {e['hp']} HP)")
    if "fear_death" in e:
        return f"{who}'s heart stops: it dies of fright"
    if "shock" in e:
        return f"{who} rolls {e['shock']} on the Shock Table: {e['result']}"
    if "shocked" in e:
        text = {"no_actions": "can take no actions",
                "wild": "attacks the nearest creature of either side"}[e["shocked"]]
        return f"{who} {text} {lasting(e['rounds'])}"
    if e.get("unconscious") == "catatonic":
        return f"{who} falls catatonic, out of the fight"
    if "unconscious" in e and e.get("unconscious") == "fatigue":
        return f"{who} collapses unconscious ({e['fatigue']} levels of Fatigue)"
    return None


def line(trace, entry, bound=None):
    """The short line for one event, or None for bookkeeping events.

    ``bound`` is the (attacker id, target id) of the turn's last targeting
    record. It names the two sides of a strike between creatures from the same
    sheet, whose strike records carry only the sheet name."""
    e = entry.get("event")
    if e is None:
        return None
    if "attacker" in e:
        attacker, target = e["attacker"], e["target"]
        if attacker == target and bound:
            attacker, target = bound
        who = f"{attacker} → {target}: {e.get('label') or 'attack'}"
        roll = f"{e['d20_raw']}{e['to_hit_mod']:+d}={e['d20_total']} vs AC {e['target_ac']}"
        if not e.get("hit_chassis"):
            return f"{who} — {roll}: miss"
        if e.get("result") == "phase":
            # Hit the AC, then lost to the miss chance (concealment,
            # displacement): no defense or damage was rolled.
            return f"{who} — {roll}: hit, lost to the miss chance"
        bits = [f"{roll}: hit"]
        if e.get("confirmed_crit"):
            bits.append("critical")
        if e.get("defense_rolled"):
            bits.append(f"{e.get('active_defense') or 'defense'} {e['defense_total']} vs "
                        f"{e['defense_target']}: {'defended' if e.get('defended') else 'failed'}")
        if not e.get("defended") and e.get("armour"):
            # Armour Points at the hit (location, Pen and Primitive applied).
            a = e["armour"]
            where = f"hits {a['location']}, " if a.get("location") else ""
            bits.append(f"{where}armour {a['points']}{' (Warp Weapon)' if a.get('armour_bypassed') else ''}, DR {a['dr']}")
            if a.get("daemonic_toughness_bypassed"):
                bits.append(f"ignores {a['daemonic_toughness_bypassed']} Daemonic toughness")
        if not e.get("defended") and e.get("dr_overcome"):
            # DR the strike's properties overcome (abilities DR_BYPASS).
            bits.append("overcomes " + ", ".join(f"DR {x['dr']}/{x['bypass']}" for x in e["dr_overcome"]))
        if not e.get("defended") and e.get("armor_divisor") is not None:
            bits.append(f"armor divisor ({e['armor_divisor']})")
        if not e.get("defended") and e.get("aligned_dice"):
            # Extra dice against an alignment, before DR (abilities ALIGNED_DICE).
            bits.append(", ".join(f"+{x['value']} against {'/'.join(x['alignments'])} ({x['raw']})"
                                  for x in e["aligned_dice"]) + " before DR")
        if not e.get("defended") and e.get("extra_dice"):
            # Untyped extra dice, before DR (abilities EXTRA_DICE).
            bits.append(", ".join(f"+{x['value']} ({x['raw']})" for x in e["extra_dice"]) + " before DR")
        if not e.get("defended") and e.get("drained"):
            bits.append(f"wielder heals {e['drained']}")
        if e.get("killing_blow"):
            # abilities KILLING_BLOW: a confirmed natural 20 slays outright.
            bits.append("Killing Blow: slain")
        if e.get("deathblow"):
            # abilities DEATHBLOW: struck as the creature falls.
            bits.append("Deathblow as it falls")
        if not e.get("defended") and e.get("dropped_dice"):
            bits.append("dropped die " + ", ".join(map(str, e["dropped_dice"])))
        if not e.get("defended") and e.get("extra_hits"):
            # More hits of the same weapon (abilities EXTRA_HITS), each after DR.
            n = len(e["extra_hits"])
            bits.append(f"{n} extra hit{'s' if n > 1 else ''} ("
                        + ", ".join(str(h["damage"]) for h in e["extra_hits"]) + " after DR)")
        if e.get("defended") and "dodged_hits" in e:
            # abilities DODGE_BURST: the Dodge negates one hit a Degree; the
            # rest of the burst lands.
            landed = e.get("extra_hits", [])
            bits.append(f"{e['dodged_hits']} hit{'s' if e['dodged_hits'] > 1 else ''} dodged")
            if landed:
                bits.append(f"{len(landed)} still hit ("
                            + ", ".join(str(h["damage"]) for h in landed) + " after DR); "
                            f"{e['damage_dealt']} damage ({target} {e['target_hp_after']} HP)")
        if not e.get("defended") and e.get("result") == "negated after defense":
            # The strike hit and was then negated (a ray's spell resistance
            # held, abilities.Turn.profile after_defense): nothing lands, so
            # the event has no damage roll and no HP after it.
            bits.append("negated after defense")
        elif not e.get("defended"):
            bonus = (e.get("fury") or {}).get("bonus_damage", 0)
            subdued = f"{e['nonlethal_damage']} nonlethal; " if e.get("nonlethal_damage") else ""
            bits.append(f"{e['damage_dealt'] + bonus} damage ({subdued}{target} "
                        f"{e['target_hp_after']} HP)")
        return f"{who} — " + "; ".join(bits)
    if "force_field" in e:
        outcome = "stops the strike" if e["stopped"] else "lets the strike through"
        if e["overloaded"]:
            outcome += " and overloads"
        return (f"{name(trace, e['target'])}'s force field rolls {e['roll']} vs "
                f"{e['protection']}: {outcome}")
    if "ability" in e:
        cost = ", ".join(f"{k} {v}" for k, v in (e.get("cost") or {}).items())
        when = WINDOWS.get(e.get("time"), e.get("time"))
        return f"{name(trace, e['actor'])} uses {e['ability']} ({when}" + (
            f"; spends {cost})" if cost else ")"
        )
    if e.get("effect") in ABILITY_LOSS and "target" in e:
        return ability_loss_text(trace, e)
    if "ability_zero" in e:
        fate = "dead" if e.get("dead") else "helpless"
        return f"{name(trace, e['actor'])}'s {SCORE_NAMES[e['ability_zero']]} is 0: {fate}"
    if "effect" in e and "target" in e:
        return f"{name(trace, e['actor'])} → {name(trace, e['target'])}: {e['effect']} {e.get('value')}"
    if "retest_ended" in e and e.get("reason") == "lost sight":
        return f"{name(trace, e['actor'])} loses sight of the mutant and clears Unsettling"
    critical = critical_text(trace, e)
    if critical:
        return critical
    if "pinned_escaped" in e:
        # abilities PINNED: the creature is free to act normally.
        return f"{name(trace, e['actor'])} is no longer Pinned ({e['pinned_escaped']})"
    if "focus_hit" in e and "target" in e:
        # abilities.Turn.focus_hit_soak: a 40K hit without an attack roll (a
        # psychic power, a Flame weapon, Frag Assault Launchers) meets armour.
        where = f" to the {e['location']}" if e.get("location") else ""
        armour = f"armour {e['points']}, " if "points" in e else ""
        return (f"{name(trace, e['actor'])} → {name(trace, e['target'])}: {e['kind']} hit "
                f"{e['focus_hit']}{where}, Pen {e['pen']}; {armour}DR {e.get('dr', 0)}")
    if "power_field" in e and "roll" in e:
        # abilities POWER_FIELD: a parry with a power weapon.
        verdict = "destroys" if e["destroyed"] else "spares"
        return (f"{name(trace, e['actor'])}'s power field {verdict} {name(trace, e['target'])}'s "
                f"{e['power_field']} (d100 {e['roll']} vs 75)")
    if e.get("on_fire"):
        # abilities ON_FIRE: a burning creature's round.
        bits = [f"Fatigue {e['fatigue']}"] if "fatigue" in e else []
        if e.get("fights_on"):
            bits.append("fights on in its enclosed armour")
        return f"{name(trace, e['actor'])} is on fire" + (": " + ", ".join(bits) if bits else "")
    if "tester" in e and e.get("kind") == "fear" and e.get("result") in ("immune", "missing wp"):
        # abilities.Turn.fear_tests: a Fear test the creature does not roll.
        why = "is immune to Fear" if e["result"] == "immune" else "has no Willpower to test"
        return f"{name(trace, e['tester'])} faces Fear {e['fear']}: {why}"
    if "tester" in e and "dc" in e and "save" in e and "target_number" not in e:
        # A 40K test taken as a d20 save (abilities TEST_SAVE).
        what = e["test"].upper() + (f" ({e['kind']})" if e.get("kind") else "")
        verdict = "succeeds" if e.get("result") == "success" else "fails"
        return (f"{name(trace, e['tester'])} takes the {what} test as its {e['save']} save "
                f"vs DC {e['dc']}: {verdict}")
    if "tester" in e and "target_number" in e:
        # A d100 test (abilities D100_TEST) or its retest (RETEST).
        what = e["test"].upper() + (f" ({e['kind']})" if e.get("kind") else "")
        head = f"{name(trace, e['tester'])} {'retests' if 'retest' in e else 'tests'} {what}"
        if e.get("result") == "passed":
            return f"{head}: passes unrolled"
        reroll = f" (re-rolled {e['first_roll']}, {e['reroll']})" if "first_roll" in e else ""
        aura = f" (Daemonic Presence {e['daemonic_presence']})" if "daemonic_presence" in e else ""
        aura += f" (Mob Rule {e['mob_rule']:+d})" if "mob_rule" in e else ""
        aura += f" (gas protection {e['gas_protection']:+d})" if "gas_protection" in e else ""
        verdict = "succeeds" if e.get("result") == "success" else "fails"
        return f"{head} {e['roll']} vs {e['target_number']}{aura}{reroll}: {verdict}"
    if "save" in e and {"roll", "bonus", "dc"} <= e.keys():
        verdict = "succeeds" if e["roll"] + e["bonus"] >= e["dc"] else "fails"
        return (f"{name(trace, e['actor'])} {e['save']} save {e['roll']}{e['bonus']:+d}="
                f"{e['roll'] + e['bonus']} vs DC {e['dc']}: {verdict}")
    if "opening" in e:
        return f"{name(trace, e['actor'])} opening: {e['opening']}"
    if "decision" in e:
        return None
    if "target_id" in e:
        return None
    if "charge" in e:
        return f"{name(trace, e.get('actor'))} charges {e['charge']} ({e['attack_bonus']:+d} attack)"
    if "fate_recovery" in e:
        return (f"{name(trace, e.get('actor'))} spends 1 Fate point ({e['fate_left']} left), "
                f"rolls {e['wounds_roll']}+{e['toughness_bonus']} Wounds to recover, "
                f"and removes {e['fatigue_removed']} fatigue")
    if "origin" in e and "move" in e:
        return (f"{name(trace, e.get('actor'))} moves {e['origin']} → {e['move']} "
                f"({e.get('feet', 0):.1f} ft)")
    if "ready" in e and len(e) <= 2:
        return f"{name(trace, e.get('actor'))} readies {json.dumps(e['ready'], ensure_ascii=False)}"
    if "receipt" in e:
        hp = ", ".join(f"{who} {v}" for who, v in zip(trace["ids"], e.get("hp", [])))
        return f"Journal event {e['receipt']} resolves (HP: {hp})"
    if "interrupt" in e:
        x = e["interrupt"]
        trigger = "movement" if x.get("event") == "@move" else x.get("event")
        return f"{x.get('actor')}'s readied action interrupts {x.get('before')} (trigger: {trigger})"
    if "opportunity_attack" in e:
        return (f"{name(trace, e['actor'])} takes an attack of opportunity with "
                f"{e['opportunity_attack']} ({e.get('provoked_by')}: {e.get('provoked_by_action')})")
    if "concentration" in e:
        verdict = "keeps" if e["concentration"] >= e["dc"] else "loses"
        return (f"{name(trace, e.get('actor'))} Concentration {e['concentration']} vs DC {e['dc']}: "
                f"{verdict} {e.get('interrupted') or 'the casting'}")
    if "spell_failure" in e:
        outcome = "spell lost" if e["failed"] else "casting continues"
        return (f"{name(trace, e['actor'])} casts {e['spell_failure']} in armour. "
                f"Arcane spell failure roll {e['roll']} against {e['chance']}% ({outcome})")
    if "cancelled" in e:
        why = f" ({e['reason']})" if e.get("reason") else ""
        return f"{name(trace, e.get('actor'))}'s {e['cancelled']} is lost{why}"
    if "sr" in e and "roll" in e:
        pen = f"+{e['penetration']} (spell penetration)" if e.get("penetration") else ""
        verdict = {True: ": resisted", False: ": overcome"}.get(e.get("resisted"), "")
        return f"Spell resistance {e['sr']}: caster level check {e['roll']}+{e.get('cl')}{pen}{verdict}"
    if "temp_hp_absorbed" in e:
        return f"{name(trace, e.get('actor'))}'s temporary hit points absorb {e['temp_hp_absorbed']} damage"
    keys = [k for k in e if k not in ("actor",)]
    return f"{name(trace, e.get('actor'))}: " + ", ".join(f"{k} {e[k]}" for k in keys[:3])


# Turn bookkeeping kept in the trace but left out of the readable log.
BOOKKEEPING = ("own_turn_active", "own_turns_completed", "turns", "pressure", "saw_idle",
               "incoming", "committed")


def visible(change):
    return {k: v for k, v in change.items() if k.rsplit(".", 1)[-1] not in BOOKKEEPING}


def merge(into, more):
    for key, (a, b) in more.items():
        into[key] = [into[key][0] if key in into else a, b]
    return into


def actions(trace, attempt):
    """Group one turn's records into readable actions.

    Records without a line of their own (choices, targeting, end of turn) pass
    their dice and state changes to the next action, so no die and no change
    is dropped from the log. An effect record joins the ability that caused it.
    """
    out, dice, change, decision, bound = [], [], {}, None, None
    for entry in attempt["events"]:
        e = entry.get("event")
        dice += [[entry["cursor"] + k, *f] for k, f in enumerate(entry["dice"])]
        merge(change, entry["changes"])
        if e is not None and "decision" in e:
            decision = e
            continue
        if e is not None and "target_id" in e:
            bound = (name(trace, e.get("actor")), e["target_id"])
        text = line(trace, entry, bound)
        if text is None and not entry.get("end"):
            continue
        last = out[-1] if out else None
        if e is not None and e.get("effect") == "profile" and last:
            # The attack profile a strike resolved with: detail, not an action.
            last["records"].append(e)
            last["dice"] += dice
            merge(last["changes"], change)
            dice, change = [], {}
            continue
        # (A record without a target, such as a passed evasion, keeps its own line.)
        if (e is not None and "effect" in e and "target" in e and last and last["ability"] is not None
                and e["effect"] not in ABILITY_LOSS
                and last["ability"].get("actor") == e.get("actor")):
            last["text"] += f" → {name(trace, e['target'])}: {e['effect']} {e.get('value')}"
            last["records"].append(e)
            last["dice"] += dice
            merge(last["changes"], change)
            dice, change = [], {}
            continue
        if text is None:  # end of turn with nothing left to show
            if dice or visible(change):
                out.append(dict(text="End of turn", ability=None, records=[], dice=dice,
                                changes=change, decision=None))
            break
        out.append(dict(text=text, ability=e if "ability" in e else None, records=[e],
                        dice=dice, changes=change, decision=decision))
        dice, change, decision = [], {}, None
    return out


def details(trace, action):
    rows = []
    if action["dice"]:
        rows.append("- Dice drawn since the previous line: " + ", ".join(
            f"d{n}={x} (#{c})" for c, n, x in action["dice"]))
    for e in action["records"]:
        if "attacker" in e:
            rows.append(f"- To hit: d20 {e['d20_raw']} {e['to_hit_mod']:+d} = {e['d20_total']} "
                        f"against AC {e['target_ac']}"
                        + (f" (first d20 {e['initial_d20']})"
                           if e.get("initial_d20") not in (None, e["d20_raw"]) else "")
                        + (f"; threat, confirmation {e.get('confirm_raw')}"
                           f"{e.get('confirm_modifier') or 0:+d} = {e.get('confirm_total')}"
                           if e.get("threatened") else ""))
            if e.get("defense_options"):
                rows.append(f"- Defenses available: {e['defense_options']}")
            if e.get("defense_rolled"):
                rows.append(f"- Active defense: {e.get('defense_note')}")
            if e.get("dmg_rolls") is not None and not e.get("defended") and e.get("hit_chassis"):
                rolled = sum(e["dmg_rolls"])
                flat = (e.get("raw_damage_before_dr") or 0) - rolled
                source = f" ({e['multiplier_source']})" if e.get("multiplier_source") else ""
                rows.append(f"- Damage: dice {e['dmg_rolls']} = {rolled}, flat {flat:+d} → "
                            f"{e.get('raw_damage_before_dr')} before DR; DR {e.get('dr_applied')} "
                            f"leaves {e.get('damage_after_dr')}; ×{e.get('multiplier')}{source} "
                            f"= {e.get('damage_dealt')}")
            if e.get("dr_overcome") or e.get("armor_divisor") is not None:
                # abilities DR_BYPASS: DR the strike's properties overcome and
                # a GURPS armor divisor.
                parts = [f"overcomes DR {x['dr']}/{x['bypass']}" for x in e.get("dr_overcome") or []]
                if e.get("armor_divisor") is not None:
                    parts.append(f"armor divisor ({e['armor_divisor']})")
                rows.append("- DR bypass: " + "; ".join(parts))
            if e.get("aligned_dice"):
                x = e.get("extra_weapon_damage") or {}
                rows.append("- Aligned dice: " + ", ".join(
                    f"+{a['value']} against {'/'.join(a['alignments'])} = {a['raw']}" for a in e["aligned_dice"])
                    + f"; {x.get('raw')} extra, {x.get('applied')} after the DR left")
            if e.get("extra_dice"):
                x = e.get("extra_weapon_damage") or {}
                rows.append("- Extra dice: " + ", ".join(f"+{d['value']} = {d['raw']}" for d in e["extra_dice"])
                            + f"; {x.get('raw')} extra, {x.get('applied')} after the DR left"
                            + (f"; the wielder heals {e['drained']}" if e.get("drained") else ""))
            if e.get("fury"):
                rows.append(f"- Fury: `{json.dumps(e['fury'], sort_keys=True)}`")
            if e.get("crit_table"):
                rows.append(f"- Critical table: `{json.dumps(e['crit_table'], sort_keys=True)}`")
        elif "ability" in e:
            cost = ", ".join(f"{k} {v}" for k, v in (e.get("cost") or {}).items())
            rows.append(f"- Window: {e.get('time')}; cost: {cost or 'none'}")
        else:
            rows.append(f"- Record: `{json.dumps(e, sort_keys=True, ensure_ascii=False)}`")
    d = action["decision"]
    if d:
        legal = ", ".join(d.get("legal") or []) or "none"
        rows.append(f"- Legal at this window: {legal}")
        refused = {k: v for k, v in (d.get("rejected") or {}).items() if v != "wrong form"}
        if refused:
            rows.append("- Not available: " + "; ".join(f"{k} ({v})" for k, v in refused.items()))
    shown = visible(action["changes"])
    if shown:
        rows.append("- State: " + "; ".join(f"{k} {a} → {b}" for k, (a, b) in shown.items()))
    return rows or ["- No dice, costs or state changes."]


def markdown(trace, title, command=None):
    out = [f"# {title}", ""]
    if command:
        out += ["Verify by replaying the retained dice:", "", "```", command, "```", ""]
    out += [
        f"Trace format `{trace['format']}`. Opening state `{trace['initial_sha256'][:12]}`, "
        f"{len(trace['tape'])} retained dice, final state `{trace['final_sha256'][:12]}`. "
        "Each line opens to its breakdown; `#n` is the die's position on the tape.",
        "",
    ]
    for a in trace["attempts"]:
        if a["kind"] == "rejected":
            out += [
                f"<details><summary><b>Rejected</b> {a['actor']}: "
                f"<code>{json.dumps(a['plan'])}</code>: {a['reason']}</summary>",
                "",
                f"- Dice drawn in the discarded copy: {faces(a['dice_drawn_in_discarded_copy'])}",
                f"- Dice consumed from the tape: {a['dice_consumed']} (cursor stays at {a['cursor']})",
                f"- Resources and hit points changed in the discarded copy: "
                f"{a['discarded_changes'] or 'none'}",
                f"- Committed state unchanged: {a['committed_state_unchanged']}",
                "",
                "</details>",
                "",
            ]
            continue
        plan = f"<code>{json.dumps(a['plan'])}</code>" if a["plan"] else "scripted default"
        out += [f"### Round {a['round']}: {a['actor']}", "",
                f"Declared {plan}; dice #{a['cursor']} to #{a['cursor'] + len(a['dice']) - 1}"
                if a["dice"] else f"Declared {plan}; no dice", ""]
        for action in actions(trace, a):
            out += [f"<details><summary>{action['text']}</summary>", "",
                    *details(trace, action), "", "</details>", ""]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- pit sample

SAMPLE = dict(fixture="pit", mode="measured", school="default", gap=5, seed=5001,
              adaptive=True, trace=True)


def pit_state(setup):
    import pit

    options = dict(weapon_disarm=True) if setup.get("weapon_disarm") else {}
    reports = pit.prepare(setup["mode"], setup["school"], **options)
    state = pit.setup(reports, setup["gap"], setup["seed"], adaptive=setup["adaptive"],
                      trace=setup["trace"], revision=setup.get("revision", 1))
    if "stun_duration" in setup:
        state["stun_duration"] = setup["stun_duration"]
    return state


def pit_planner(mode, turns, extra=None):
    """Pit declarations for ``turns`` turns. ``extra[k]`` is tried first on turn k."""
    import pit

    def planner(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        if done >= turns:
            return None
        logs = [dict(events=[x["event"] for x in e["events"] if "event" in x])
                for e in history if e["kind"] == "turn"]
        plan = pit.choose(r.Turn(deepcopy(state)), mode, logs)
        return [*(extra or {}).get(done, []), plan]

    return planner


def sample(turns=6, extra=None, setup=SAMPLE, step=None):
    state = pit_state(setup)
    return record(state, pit_planner(setup["mode"], turns, extra), setup=dict(setup), step=step)


def retsu(path):
    """Record the scripted Retsu playback from its private journal.

    The journal's raw dice are the retained tape, so this records a playback,
    not a live fight. Returns (trace, final state, opening state, step).
    """
    sys.path.insert(0, str(ROOT / "examples" / "roster"))
    import rehearsal

    state, plans, _ = rehearsal.setup(Path(path))

    def step(s, plan):
        new = deepcopy(s)
        return new, rehearsal.Rehearsal(new).run(plan)

    def planner(s, history):
        return [rehearsal.declare(plans, rehearsal.Rehearsal(deepcopy(s)))]

    trace, final, initial = record(
        state, planner, setup=dict(fixture="retsu-rehearsal"), step=step, retained=True
    )
    return trace, final, initial, step


# ---------------------------------------------------------------- control sample

INTERRUPT = dict(fixture="controls-interrupt", seed=7)
# The hobgoblin readies its longsword against Magic Missile; the evoker first
# declares an impossible move, then steps in and casts; both then trade blows.
INTERRUPT_PLANS = [
    [dict(ready=dict(against="Evoker", when="Magic Missile", action="Longsword", within=5))],
    [dict(main="Magic Missile", move=[60, 0, 0]), dict(main="Magic Missile", move=[5, 0, 0])],
    [{}],
    # The hobgoblin's imported 3.5 sheet has no hybrid Dodge, so the ray is
    # refused rather than resolved against an invented zero.
    [dict(main="Ray of Frost"), dict(main="Quarterstaff")],
]


def control_state(setup, directory=None):
    import characters

    controls = Path(directory) if directory else ROOT / "examples" / "characters" / "controls"
    sheets = [characters.compile_files([controls / f"{n}.json"]) for n in ("evoker", "hobgoblin-warrior")]
    state = r.start(
        sheets,
        [dict(id="Evoker", team="a", position=setup.get("evoker", [0, 0, 0]), speed=30),
         dict(id="Hob", team="b", position=setup.get("hob", [10, 0, 0]), speed=30,
              standard=["Longsword"])],
        setup["seed"], scoped=True,
    )
    state["order"] = [1, 0]
    for u in state["units"]:
        u["native"]["hp"] = 60
    return state


SUMMON = dict(fixture="controls-summon", seed=4)


def summon_state(setup, directory=None):
    """The evoker with a declared Summon Monster I dire rat, against the hobgoblin."""
    import characters

    controls = Path(directory) if directory else ROOT / "examples" / "characters" / "controls"
    sheets = [characters.compile_files([controls / f"{n}.json"])
              for n in ("evoker", "dire-rat", "hobgoblin-warrior")]
    gap = setup.get("gap", 30)
    actors = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
              dict(id="Rat", team="a", position=[gap - 5, 0, 0], summoned_by="Evoker"),
              dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"])]
    if setup.get("opportunity"):
        actors[2]["opportunity"] = setup["opportunity"]
    if setup.get("rat_opportunity"):
        actors[1]["opportunity"] = setup["rat_opportunity"]
    state = r.start(sheets, actors, setup["seed"], scoped=True)
    state["order"] = [0, 1, 2]
    state["units"][2]["native"]["hp"] = setup.get("hob_hp", 60)
    # Test-only feat receipts (no source hash) for feats the control sheet lacks.
    for name in setup.get("hob_feats", []):
        state["sheets"][2].setdefault("feat_checks", []).append(
            dict(name=name, status="pass", sha256="test receipt"))
    return state


def interrupt_planner():
    def planner(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return INTERRUPT_PLANS[done] if done < len(INTERRUPT_PLANS) else None

    return planner


def interrupt_sample(step=None):
    return record(control_state(INTERRUPT), interrupt_planner(), setup=dict(INTERRUPT), step=step)


PASSING = dict(fixture="controls-interrupt", seed=0, evoker=[0, 4, 0], hob=[10, 0, 0])
# The hobgoblin readies against movement. The evoker's straight move ends
# 10.8 ft away but passes within 5 ft at x = 7, where the Ready fires.
PASSING_PLANS = [
    [dict(ready=dict(against="Evoker", when="@move", action="Longsword", within=5))],
    [dict(move=[20, 4, 0])],
]


def passing_sample(step=None):
    def planner(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return PASSING_PLANS[done] if done < len(PASSING_PLANS) else None

    return record(control_state(PASSING), planner, setup=dict(PASSING), step=step)


DUEL = dict(fixture="controls-duel", seed=0, trace_choices=True)


def duel_state(setup, directory=None):
    """Two hobgoblin warriors 5 ft apart: the kernel-owned control turn."""
    import characters

    controls = Path(directory) if directory else ROOT / "examples" / "characters" / "controls"
    hob = characters.compile_files([controls / "hobgoblin-warrior.json"])
    # Optional movement options, copied onto both hobgoblins.
    options = {k: deepcopy(setup[k]) for k in ("speed", "opportunity", "standard") if k in setup}
    state = r.start(
        [hob, deepcopy(hob)],
        [dict(id="H1", team="a", position=[0, 0, 0], **deepcopy(options)),
         dict(id="H2", team="b", position=[5, 0, 0], **deepcopy(options))],
        setup["seed"], scoped=True,
    )
    if setup.get("trace_choices"):
        state["trace_choices"] = True
    if setup.get("wounds"):
        wounds(state)
    return state


def wounds(state):
    """The duel with injury and expiry: H1 holds a recovering guard form, pays
    a round pool for each swing and strikes to subdue (nonlethal base and
    Fury); both carry short-lived test modifiers."""
    h1, h2 = state["units"]
    for unit in (h1, h2):
        unit["native"].update(hp=20, max_hp=20)
    card = state["sheets"][0]["card"]
    card["forms"] = {"guard": {"recovery": 2, "defense": 11}}
    card["initial_form"] = "guard"
    card["pools"] = {"grit": {"max": 1, "reset": "round"}}
    sword = state["sheets"][0]["rules"]["Longsword"]
    sword["cost"] = {"grit": 1}
    sword["effects"][0]["nonlethal_packets"] = ["base", "fury"]
    h1.update(form="guard", left={"grit": 1})
    h1["mods"] = [dict(stat="accuracy", value=1, group="test.aim", until="end", expiry=2)]
    h2["mods"] = [dict(stat="defense", value=-1, group="test.shaken", until="start", expiry=2)]


def duel_planner(state, history):
    """Refused declarations first, then each side's scripted default."""
    done = sum(1 for e in history if e["kind"] == "turn")
    actor = state["actors"][state["order"][state["index"] % len(state["order"])]]["id"]
    if done == 0:
        # A weapon the sheet does not have, then a feat it does not qualify for.
        return [dict(main="Javelin"), dict(power_attack=1), {}]
    if done == 1:
        return [dict(target=actor), {}]  # itself is not an opponent
    return [{}]


def duel_sample(step=None):
    return record(duel_state(DUEL), duel_planner, setup=dict(DUEL), step=step)


DUEL_WOUNDS = dict(fixture="controls-duel", seed=0, trace_choices=True, wounds=True)


def duel_wounds_sample(step=None):
    return record(duel_state(DUEL_WOUNDS), duel_planner, setup=dict(DUEL_WOUNDS), step=step)


DUEL_MOVE = dict(fixture="controls-duel", seed=2, trace_choices=True, speed=30, opportunity="auto")


def duel_move_planner(state, history):
    """The first hobgoblin retreats out of reach and takes the attack of
    opportunity; the other closes from outside reach (no attack)."""
    done = sum(1 for e in history if e["kind"] == "turn")
    i = state["order"][state["index"] % len(state["order"])]
    x = state["actors"][i]["position"]
    if done == 0:
        away = [x[0] - 20 if i == 0 else x[0] + 20, x[1], x[2]]
        # Flying without a fly speed, then a swing after the move, then the move.
        return [dict(move=[x[0], x[1], 5]), dict(move=away, main="Longsword"), dict(move=away)]
    if done == 1:
        foe = state["actors"][1 - i]["position"]
        step = 5 if foe[0] > x[0] else -5
        return [dict(move=[foe[0] - step, foe[1], foe[2]])]
    return [{}]


def duel_move_sample(step=None):
    return record(duel_state(DUEL_MOVE), duel_move_planner, setup=dict(DUEL_MOVE), step=step)


OPPORTUNITY = dict(fixture="controls-opportunity", seed=7, trace_choices=True)


def opportunity_state(setup, directory=None):
    """The evoker casting next to a hobgoblin that threatens it with its
    longsword (opportunity "auto"): the kernel-owned spell interruption."""
    import characters

    controls = Path(directory) if directory else ROOT / "examples" / "characters" / "controls"
    sheets = [characters.compile_files([controls / f"{n}.json"]) for n in ("evoker", "hobgoblin-warrior")]
    state = r.start(
        sheets,
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
              **({"tumble": setup["tumble"]} if "tumble" in setup else {})),
         dict(id="Hob", team="b", position=[setup.get("gap", 5), 0, 0], speed=30,
              standard=["Longsword"], opportunity="auto",
              **({"reach": setup["reach"]} if "reach" in setup else {}))],
        setup["seed"], scoped=True,
    )
    state["order"] = [1, 0]
    for u in state["units"]:
        u["native"]["hp"] = 60
    if setup.get("trace_choices"):
        state["trace_choices"] = True
    return state


def opportunity_planner(state, history):
    """The hobgoblin holds its first turn; the evoker then casts in reach."""
    done = sum(1 for e in history if e["kind"] == "turn")
    if done >= 8:
        return None
    actor = state["actors"][state["order"][state["index"] % len(state["order"])]]["id"]
    if done == 0:
        return [dict(main="pass")]
    if done == 1:
        # A spell the sheet lacks, itself as a target, an unqualified feat.
        return [dict(main="Fireball"), dict(main="Magic Missile", target="Evoker"),
                dict(power_attack=1), dict(main="Magic Missile")]
    return [dict(main="Magic Missile"), {}] if actor == "Evoker" else [{}]


def opportunity_sample(step=None):
    return record(opportunity_state(OPPORTUNITY), opportunity_planner, setup=dict(OPPORTUNITY),
                  step=step)


BUILDERS = {"pit": pit_state, "controls-interrupt": control_state, "controls-duel": duel_state,
            "controls-opportunity": opportunity_state}
SAMPLES = {
    "pit-5001": ("Arik and Rilvyr, measured pit, seed 5001",
                 lambda step=None: sample(extra=SAMPLE_REJECTIONS, step=step)),
    "interrupt-7": ("Readied attack interrupts a spell (control fixtures, seed 7)",
                    interrupt_sample),
    "passing-0": ("Readied attack against movement that passes within reach (control fixtures, seed 0)",
                  passing_sample),
    "duel-0": ("Hobgoblin duel: refused declarations, Parry and injury (control fixtures, seed 0)",
               duel_sample),
    "duel-wounds-0": ("Hobgoblin duel: modifiers expire, a guard form recovers, a subduing "
                      "blade knocks out (control fixtures, seed 0)", duel_wounds_sample),
    "duel-move-2": ("Hobgoblin duel: refused moves, attack of opportunity on retreat "
                    "(control fixtures, seed 2)", duel_move_sample),
    "opportunity-7": ("Attack of opportunity breaks a spell (control fixtures, seed 7)",
                      opportunity_sample),
}


def main(argv):
    import argparse

    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--out-dir", type=Path, default=ROOT / "migration" / "combat_log")
    v = sub.add_parser("verify")
    v.add_argument("trace", type=Path)
    for parser in (s, v):
        parser.add_argument("--python", action="store_true",
                            help="rollback: the Python roster resolver instead of the kernel turn")
    args = p.parse_args(argv)
    if args.python:
        return run_main(args, r.step)
    # Fails closed (KernelMissing) before anything is written.
    with clock.session("replay"):
        return run_main(args, clock.turn)


def run_main(args, step):
    if args.cmd == "sample":
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for stem, (title, build) in SAMPLES.items():
            trace, _, initial = build(step=step)
            check = replay(trace, initial, step)
            if check["diverged"]:
                raise SystemExit(f"{stem} does not replay: {check}")
            path = args.out_dir / f"{stem}.trace.json"
            path.write_text(json.dumps(trace, indent=1, ensure_ascii=False) + "\n",
                            encoding="utf8")
            shown = path.resolve()
            shown = shown.relative_to(ROOT) if shown.is_relative_to(ROOT) else shown
            command = f"python scripts/combat_log.py verify {shown.as_posix()}"
            (args.out_dir / f"{stem}.md").write_text(markdown(trace, title, command),
                                                     encoding="utf8")
            print(f"wrote {path}; replay {check}")
        return 0
    trace = json.loads(args.trace.read_text(encoding="utf8"))
    build = BUILDERS.get((trace.get("setup") or {}).get("fixture"))
    if trace.get("format") != FORMAT or build is None:
        raise SystemExit("this trace cannot be rebuilt from its setup")
    result = replay(trace, build(trace["setup"]), step)
    print(json.dumps(result, ensure_ascii=False, default=str)[:4000])
    return 1 if result["diverged"] else 0


# Demonstration rejections for the sample, keyed by turn number.
SAMPLE_REJECTIONS = {
    # Rend needs a held target. The first is refused before anything happens;
    # the second changes form first, which draws dice and spends pools in the
    # discarded copy before the refusal.
    0: [dict(main="Rend"), dict(form="storm", main="Rend")],
}


def live_seed():
    return secrets.randbits(53)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
