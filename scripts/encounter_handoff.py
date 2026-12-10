"""Carry one encounter's committed result into the next encounter.

``export`` reads a recorded encounter (a ``combat_log`` trace, its opening
state and its committed final state) and returns a handoff record: hit points,
nonlethal damage and injuries, externally owned resource balances, items left
on the field, and the effects still open at the close. Daily and manual pools
go through ``resource_state.export``; round, turn and encounter pools are
encounter-local and are only reported as spent.

GM interventions are separate entries with their own authority label. They
never edit the committed result: ``resolved`` applies them on a copy. XP and
other progression enter only as a sourced GM ``award``; the engine never
computes an award.

``load`` places a resolved record on a freshly started roster state for the
next encounter. It fails closed when the record has open effects, left-behind
items on a different field or lost items still on the sheet without a ruling.

Authority. ``simulation`` and ``replay`` records come from the engine's own
fixtures and archived playbacks; ``actual-play`` records come from a live
table. None is campaign canon: Notion is canon, and this module never reads
or writes it. An actual-play record is mutable session state, so ``save``
refuses to write it inside the repository, and a record of one authority
cannot be loaded into an encounter of another.

``report`` and ``journal`` render the readable encounter report and a journal
entry from the same trace events; both cite the same events fingerprint.

Usage:
  python scripts/encounter_handoff.py export TRACE.json [--out PATH]
  python scripts/encounter_handoff.py sample [--out-dir DIR]
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "scripts", ROOT / "examples" / "characters", ROOT / "migration"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import abilities as a  # noqa: E402
import combat_log as cl  # noqa: E402
import kernel_bridge as clock  # noqa: E402
import character_state  # noqa: E402
import resource_state  # noqa: E402
import roster as r  # noqa: E402

SCHEMA = "new-path-encounter-handoff/1"
AUTHORITIES = ("simulation", "replay", "actual-play")
KINDS = ("adjust", "award", "recover", "lose", "expire", "keep", "rest", "restore", "ruling")
# Native fields that persist after the encounter closes. Turn counters,
# stances and pending critical windows belong to the encounter.
INJURY = ("hp", "max_hp", "nonlethal", "crippled", "no_brain", "no_head", "no_neck")
ADJUSTABLE = {"hp", "nonlethal", "crippled", "fatigue", "fate_spent"}
# Paths a handoff may never be written to: dated Notion mirrors and the vault.
FORBIDDEN = ("mirrors/notion", "archivist of baen")


def require(ok, message):
    if not ok:
        raise ValueError(message)


# ---------------------------------------------------------------- committed state


def committed(trace, initial=None, step=clock.default_step):
    """Replay a saved trace and return ``(initial, final)``.

    ``step`` defaults to the kernel turn (fails closed without a kernel);
    ``step=roster.step`` is the explicit Python rollback.
    The trace must replay without divergence. The final state is rebuilt by
    re-declaring the accepted attempts against the retained dice and must
    match the trace's final digest.
    """
    if initial is None:
        build = cl.BUILDERS.get((trace.get("setup") or {}).get("fixture"))
        require(trace.get("format") == cl.FORMAT and build is not None,
                "this trace cannot be rebuilt from its setup")
        initial = build(trace["setup"])
    check = cl.replay(trace, initial, step)
    require(not check["diverged"], f"trace does not replay: {check}")
    state = deepcopy(initial)
    state["tape"], state["cursor"] = [list(f) for f in trace["tape"]], 0
    for entry in trace["attempts"]:
        if entry["kind"] == "turn":
            state, _ = step(state, entry["plan"])
    clock.finish_tape(state)
    state.pop("tape", None)
    state.pop("cursor", None)
    require(cl.digest(state) == trace["final_sha256"], "rebuilt state differs from the trace")
    return initial, state


# ---------------------------------------------------------------- export


def local_spent(report, before, after):
    pools = report["card"].get("pools", {})
    return {
        name: before["left"][name] - after["left"][name]
        for name, spec in sorted(pools.items())
        if spec.get("reset", "manual") in resource_state.ENCOUNTER_CADENCES
        and name in before["left"] and name in after["left"]
        and before["left"][name] != after["left"][name]
    }


def external_spent(snapshot, before):
    return {
        name: before["left"][name] - pool["current"]
        for name, pool in snapshot["pools"].items()
        if name in before["left"] and before["left"][name] != pool["current"]
    }


def regeneration_trait(report):
    """Fastest permanent regeneration grant and its source-qualified group."""
    return min(((a.integer(m["value"], 1), m["group"]) for m in a.initial_modifiers(report["rules"])
                if m["stat"] == "gurps_regeneration_interval"),
               default=(None, None))


def permanent_hp_loss(loss):
    """Validate the cumulative loss at both ends of an encounter."""
    require(isinstance(loss, dict) and set(loss) == {"before", "after"},
            "permanent HP loss needs before and after totals")
    before, after = loss["before"], loss["after"]
    require(type(before) is int and type(after) is int and 0 <= before <= after,
            "permanent HP loss totals must be nonnegative and cannot decrease")
    return before, after


def export(trace, initial, final, *, authority, encounter, field=None):
    """The committed result of one encounter as a handoff record."""
    require(authority in AUTHORITIES, "authority must be one of " + ", ".join(AUTHORITIES))
    require(isinstance(encounter, str) and encounter.strip(), "name the encounter")
    ids = [a["id"] for a in final["actors"]]
    require(ids == trace["ids"], "final state does not belong to this trace")
    actors = []
    for i, actor in enumerate(final["actors"]):
        report, unit, before = final["sheets"][i], final["units"][i], initial["units"][i]
        native = unit["native"]
        entry = dict(
            id=actor["id"],
            sheet=report["card"]["name"],
            team=actor["team"],
            injury={k: deepcopy(native[k]) for k in INJURY},
            fatigue=unit.get("fatigue", 0),
            form=unit.get("form"),
            resources=resource_state.export(report, unit),
        )
        if unit.get("fate_spent", 0):
            entry["fate_spent"] = unit["fate_spent"]
        if "permanent_hp_loss" in before or "permanent_hp_loss" in unit:
            loss = dict(before=before.get("permanent_hp_loss", 0),
                        after=unit.get("permanent_hp_loss", 0))
            _, total = permanent_hp_loss(loss)
            if total:
                entry["permanent_hp_loss"] = loss
        rate = max((m["value"] for m in unit.get("mods", []) if m["stat"] == "natural_healing_rate"), default=1)
        if rate > 1:
            entry["natural_healing_rate"] = rate
        interval, group = regeneration_trait(report)
        if interval is not None and "shared_hp" not in actor:
            progress = a.integer(unit.get("gurps_regeneration_hours", 0), 0, interval - 1)
            entry["gurps_regeneration"] = dict(
                group=group, interval_hours=interval,
                elapsed_hours=progress if native["hp"] < native["max_hp"] else 0,
            )
        entry["spent"] = dict(
            external=external_spent(entry["resources"], before),
            encounter_local=local_spent(report, before, unit),
        )
        entry["left_behind"] = {
            form: list(position)
            for form, position in sorted(final.get("dropped", {}).get(actor["id"], {}).items())
        }
        open_effects = [dict(kind="status", name=s) for s in unit.get("statuses", [])]
        # Modifiers that last "until the encounter ends" end here.
        open_effects += [dict(kind="modifier", name=m["group"], detail=deepcopy(m))
                         for m in unit.get("mods", []) if m.get("until") != "encounter"]
        if native.get("incapacitated"):
            open_effects.append(dict(kind="status", name="incapacitated"))
        entry["open_effects"] = open_effects
        if actor.get("summoned_by"):
            # How long a summons lasts past the close is the GM's ruling.
            entry["summoned_by"] = actor["summoned_by"]
            open_effects.append(dict(kind="summon", name="summoned"))
        actors.append(entry)
    return dict(
        schema=SCHEMA,
        authority=authority,
        canon=False,
        canon_owner="Notion",
        encounter=encounter,
        field=field,
        source=dict(
            trace_format=trace["format"],
            setup=deepcopy(trace.get("setup")),
            initial_sha256=trace["initial_sha256"],
            final_sha256=trace["final_sha256"],
            dice=len(trace["tape"]),
            turns=sum(1 for a in trace["attempts"] if a["kind"] == "turn"),
            rejected=sum(1 for a in trace["attempts"] if a["kind"] == "rejected"),
            winner=trace["winner"],
        ),
        actors=actors,
        interventions=[],
        progression=[],
    )


# ---------------------------------------------------------------- GM interventions


def check_regeneration_rest(entry, detail):
    require(not {"level", "bed", "restore"} & detail.keys(),
            "GURPS time does not take 3.5e rest fields")
    require(detail.get("viable") is True, "GURPS recovery needs confirmed viability")
    source = detail.get("source")
    require(isinstance(source, str) and source.strip(), "GURPS recovery needs an elapsed-time source")
    require("gurps_regeneration" in entry, "GURPS recovery needs the actor's regeneration trait")
    injury = entry["injury"]
    require(injury["hp"] > -5 * injury["max_hp"], "GURPS recovery cannot heal a dead actor")


def intervene(record, *, by, kind, actor, note, **detail):
    """Append one GM intervention. The committed result is not changed.

    ``adjust`` sets an injury field (``field``, ``value``); ``award`` records
    progression and needs ``amount`` and a ``source``; ``recover`` and
    ``lose`` rule on a left-behind ``item``; ``expire`` and ``keep`` rule on
    an open ``effect``; ``rest`` declares elapsed ``hours`` of rest for a
    character of ``level`` (``bed`` for complete bed rest) and names the
    daily or manual pools the GM rules restored (``restore``). With explicit
    ``system="GURPS"``, measured hours, ``viable=True`` and a ``source``,
    it advances only the actor's timed Regeneration. ``restore``
    records a separate repair or recharge of a manual pool, with its source;
    ``ruling`` records a decision with no state change.
    """
    require(kind in KINDS, "unknown intervention " + str(kind))
    require(isinstance(by, str) and by.strip(), "name the GM who made the intervention")
    require(isinstance(note, str) and note.strip(), "give the intervention a reason")
    ids = [a["id"] for a in record["actors"]]
    require(actor in ids, "unknown actor " + str(actor))
    entry = actors(record)[actor]
    if kind == "adjust":
        require(detail.get("field") in ADJUSTABLE, "adjust one of " + ", ".join(sorted(ADJUSTABLE)))
        require("value" in detail, "adjust needs a value")
        if detail["field"] == "fate_spent":
            a.integer(detail["value"], 0)
    elif kind == "award":
        require(type(detail.get("amount")) is int and detail["amount"] > 0, "award needs an amount")
        require(isinstance(detail.get("source"), str) and detail["source"].strip(),
                "an award needs its source")
        detail.setdefault("unit", "XP")
    elif kind in ("recover", "lose"):
        require(detail.get("item") in entry["left_behind"], "no such left-behind item")
    elif kind in ("expire", "keep"):
        require(detail.get("effect") in [e["name"] for e in entry["open_effects"]],
                "no such open effect")
    elif kind == "rest":
        require(type(detail.get("hours")) is int and detail["hours"] > 0, "rest needs hours")
        system = detail.get("system", "3.5e")
        require(system in ("3.5e", "GURPS"), "rest needs 3.5e or GURPS")
        if system == "GURPS":
            check_regeneration_rest(actors(resolved(record))[actor], detail)
        else:
            require(type(detail.get("level")) is int and detail["level"] > 0,
                    "rest needs the character level")
            require(isinstance(detail.setdefault("bed", False), bool), "bed is true or false")
            restore = detail.setdefault("restore", [])
            require(isinstance(restore, list)
                    and all(name in entry["resources"]["pools"] for name in restore),
                    "restore names daily or manual pools of this actor")
    elif kind == "restore":
        name = detail.get("pool")
        pool = entry["resources"]["pools"].get(name) if isinstance(name, str) else None
        require(pool is not None and pool.get("reset", "manual") == "manual",
                "restore needs a manual pool of this actor")
        require(isinstance(detail.get("source"), str) and detail["source"].strip(),
                "restore needs the source for the completed repair or recharge")
    item = dict(authority="gm", by=by, kind=kind, actor=actor, note=note, **deepcopy(detail))
    record["interventions"].append(item)
    if kind == "award":
        record["progression"].append(
            dict(actor=actor, amount=item["amount"], unit=item["unit"], source=item["source"],
                 authority="gm", by=by))
    return item


def actors(record):
    return {a["id"]: a for a in record["actors"]}


def resolved(record):
    """The record with every GM intervention applied, on a copy."""
    out = deepcopy(record)
    table = actors(out)
    for x in record["interventions"]:
        entry = table[x["actor"]]
        if x["kind"] == "adjust":
            if x["field"] in ("fatigue", "fate_spent"):
                entry[x["field"]] = x["value"]
            else:
                entry["injury"][x["field"]] = deepcopy(x["value"])
        elif x["kind"] in ("recover", "lose"):
            entry["left_behind"].pop(x["item"])
            if x["kind"] == "lose":
                entry.setdefault("lost", []).append(x["item"])
            entry["open_effects"] = [
                e for e in entry["open_effects"]
                if not (e["name"] == "disarmed" and not entry["left_behind"])
            ]
        elif x["kind"] == "expire":
            entry["open_effects"] = [e for e in entry["open_effects"] if e["name"] != x["effect"]]
        elif x["kind"] == "keep":
            for e in entry["open_effects"]:
                if e["name"] == x["effect"]:
                    e["kept"] = True
        elif x["kind"] == "rest":
            injury = entry["injury"]
            system = x.get("system", "3.5e")
            require(system in ("3.5e", "GURPS"), "rest needs 3.5e or GURPS")
            if system == "GURPS":
                check_regeneration_rest(entry, x)
                hours = a.integer(x.get("hours"), 1)
                regen = entry["gurps_regeneration"]
                interval = a.integer(regen["interval_hours"], 1)
                elapsed = a.integer(regen["elapsed_hours"], 0, interval - 1)
                healed, partial = divmod(elapsed + hours, interval)
                if injury["hp"] < injury["max_hp"]:
                    injury["hp"] = min(injury["max_hp"], injury["hp"] + healed)
                regen["elapsed_hours"] = partial if injury["hp"] < injury["max_hp"] else 0
                continue
            rate = a.integer(entry.get("natural_healing_rate", 1), 1)
            # Natural healing is proportional to level. Apply the recovery
            # rate to the HP calculation independently of the character sheet.
            injury["hp"] = character_state.natural_healing(
                injury["hp"], injury["max_hp"], x["level"] * rate, x["hours"], x["bed"])
            injury["nonlethal"] = character_state.nonlethal_recovery(
                injury["nonlethal"], x["level"], x["hours"])
            for name in x["restore"]:
                pool = entry["resources"]["pools"][name]
                pool["current"] = pool["max"]
            entry.setdefault("rested_hours", 0)
            entry["rested_hours"] += x["hours"]
        elif x["kind"] == "restore":
            pool = entry["resources"]["pools"][x["pool"]]
            pool["current"] = pool["max"]
        if "gurps_regeneration" in entry and entry["injury"]["hp"] >= entry["injury"]["max_hp"]:
            entry["gurps_regeneration"]["elapsed_hours"] = 0
    return out


# ---------------------------------------------------------------- load


def load(record, state, *, authority, same_field=False):
    """Place a record's resolved result on a new encounter's opening state.

    ``state`` comes from ``roster.start`` with the same actor IDs and sheets.
    Returns the new state; ``state`` is not changed.
    """
    require(record.get("schema") == SCHEMA, "not an encounter handoff record")
    require(record.get("canon") is False, "a handoff record is never canon")
    require(authority == record["authority"],
            f"a {record['authority']} record cannot open a {authority} encounter")
    done = resolved(record)
    out = deepcopy(state)
    ids = [a["id"] for a in out["actors"]]
    for entry in done["actors"]:
        if entry.get("summoned_by") and not any(e["name"] == "summoned"
                                                for e in entry["open_effects"]):
            require(entry["id"] not in ids, f"the expired summons {entry['id']} is in the next encounter")
            continue
        require(entry["id"] in ids, "next encounter is missing " + entry["id"])
        i = ids.index(entry["id"])
        report, unit = out["sheets"][i], out["units"][i]
        require(report["card"]["name"] == entry["sheet"], "different sheet for " + entry["id"])
        pending = [e["name"] for e in entry["open_effects"] if not e.get("kept")]
        require(not pending, f"{entry['id']}: rule on open effects first: {pending}")
        for name, x in ((e["name"], e) for e in entry["open_effects"]):
            if x["kind"] == "status" and name != "incapacitated":
                if name not in unit.setdefault("statuses", []):
                    unit["statuses"].append(name)
            elif x["kind"] == "modifier":
                # A kept modifier replaces the opening's copy of the same group.
                mods = [m for m in unit.get("mods", []) if m["group"] != name]
                unit["mods"] = mods + [deepcopy(x["detail"])]
        forms = report["card"].get("forms", {})
        for item in entry.get("lost", []):
            require(item not in forms, f"{entry['id']}: the sheet still lists lost {item}")
        if entry["left_behind"]:
            require(same_field, f"{entry['id']}: rule on left-behind items for a new field: "
                                f"{sorted(entry['left_behind'])}")
            out.setdefault("dropped", {})[entry["id"]] = deepcopy(entry["left_behind"])
        if entry["form"] is not None and entry["form"] in forms and entry["form"] not in entry["left_behind"]:
            unit["form"] = entry["form"]
        checked = resource_state.apply(report["card"], entry["resources"])
        for name in entry["resources"]["pools"]:
            unit["left"][name] = checked["pools"][name]["current"]
        # Sync a field's initial effects after restoring its manual balance.
        a.restore_field_modifiers(report, unit)
        if "gurps_regeneration" in entry:
            regen = entry["gurps_regeneration"]
            interval = a.integer(regen["interval_hours"], 1)
            require("shared_hp" not in out["actors"][i]
                    and regeneration_trait(report) == (interval, regen["group"]),
                    f"{entry['id']}: changed GURPS regeneration trait")
            elapsed = a.integer(regen["elapsed_hours"], 0, interval - 1)
            if elapsed:
                unit["gurps_regeneration_hours"] = elapsed
            else:
                unit.pop("gurps_regeneration_hours", None)
        unit["native"].update(deepcopy(entry["injury"]))
        unit["fatigue"] = entry["fatigue"]
        if "fate_spent" in entry:
            unit["fate_spent"] = a.integer(entry["fate_spent"], 0)
        if "permanent_hp_loss" in entry:
            # The copied injury snapshot already reflects the lower maximum.
            _, unit["permanent_hp_loss"] = permanent_hp_loss(entry["permanent_hp_loss"])
    return out


# ---------------------------------------------------------------- character sheets


def apply_to_sheet(record, actor, sheet):
    """Apply one actor's resolved result to a ``character_state`` sheet, on a copy.

    Sets current HP, nonlethal damage and crippled locations. The sheet's
    intrinsic maximum loses only the permanent injury incurred in this
    encounter. The encounter maximum can include temporary Constitution
    changes. Adds sourced ``CP`` awards to the sheet's CP ledger and other
    units to its ``xp`` ledger. A sheet without an ``authority`` field is a
    campaign sheet (``actual-play``); a simulation record never reaches one.
    A record is applied once per sheet.
    """
    require(record.get("schema") == SCHEMA and record.get("canon") is False,
            "not an encounter handoff record")
    require(sheet.get("authority", "actual-play") == record["authority"],
            f"a {record['authority']} record cannot change a "
            f"{sheet.get('authority', 'actual-play')} sheet")
    entry = actors(resolved(record)).get(actor)
    require(entry is not None, "unknown actor " + str(actor))
    key = f"{record['encounter']}:{record['source']['final_sha256'][:16]}:{actor}"
    out = deepcopy(sheet)
    applied = out.setdefault("handoffs", [])
    require(key not in applied, "this record is already applied to the sheet")
    injury = entry["injury"]
    base = out["base"]
    base["hp_cur"] = injury["hp"]
    if "permanent_hp_loss" in entry:
        before, after = permanent_hp_loss(entry["permanent_hp_loss"])
        if after > before:
            maximum = base.get("hp_max")
            require(type(maximum) is int, "applying permanent HP loss needs an intrinsic maximum")
            maximum -= after - before
            require(maximum > 0, "permanent HP loss to a nonpositive sheet maximum needs a GM ruling")
            base["hp_max"] = maximum
            base["hp_cur"] = min(base["hp_cur"], maximum)
    base["nonlethal"] = injury["nonlethal"]
    out["injuries"] = list(injury["crippled"])
    for award in record["progression"]:
        if award["actor"] != actor:
            continue
        note = f"{record['encounter']}: {award['source']} (GM {award['by']})"
        if award["unit"] == "CP":
            ledger = out.setdefault("cp", {"unspent": 0, "log": []})
            ledger["unspent"] += award["amount"]
        else:
            ledger = out.setdefault("xp", {"total": 0, "log": []})
            ledger["total"] += award["amount"]
        ledger["log"].append(f"+{award['amount']} {award['unit']} {note}")
    applied.append(key)
    return out


# ---------------------------------------------------------------- report and journal

BANNER = {
    "simulation": "SIMULATION. Not campaign canon; do not enter it in Notion.",
    "replay": "REPLAY of archived play. Evidence only; Notion holds the canon record.",
    "actual-play": "ACTUAL PLAY, proposed for the GM to record in Notion. "
                   "Not canon until it is recorded there.",
}


def narrated(trace):
    """Every committed action as ``(round, actor, text)``, from the trace events."""
    return [
        (a["round"], a["actor"], action["text"])
        for a in trace["attempts"] if a["kind"] == "turn"
        for action in cl.actions(trace, a)
        if action["text"] != "End of turn"
    ]


def events_sha256(trace):
    """Fingerprint of the committed events shared by the report and the journal."""
    events = [x for a in trace["attempts"] if a["kind"] == "turn" for x in a["events"]]
    text = json.dumps(events, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def check_pair(record, trace):
    require(record["source"]["final_sha256"] == trace["final_sha256"]
            and record["source"]["initial_sha256"] == trace["initial_sha256"],
            "the record does not belong to this trace")


def injury_text(entry):
    x = entry["injury"]
    parts = [f"HP {x['hp']}/{x['max_hp']}"]
    if "permanent_hp_loss" in entry:
        before, after = permanent_hp_loss(entry["permanent_hp_loss"])
        parts.append(f"permanent maximum HP loss {after - before} this encounter ({after} total)")
    if x["nonlethal"]:
        parts.append(f"nonlethal {x['nonlethal']}")
    if x["crippled"]:
        parts.append("crippled " + ", ".join(x["crippled"]))
    if entry["fatigue"]:
        parts.append(f"fatigue {entry['fatigue']}")
    if entry.get("fate_spent"):
        parts.append(f"Fate points spent {entry['fate_spent']}")
    regen = entry.get("gurps_regeneration", {})
    if regen.get("elapsed_hours"):
        parts.append(f"Regeneration {regen['elapsed_hours']}/{regen['interval_hours']} hours")
    return "; ".join(parts)


def spent_text(spent):
    return ", ".join(f"{k} {v}" for k, v in spent.items()) or "none"


def intervention_text(x):
    detail = {k: v for k, v in x.items() if k not in ("authority", "by", "kind", "actor", "note")}
    tail = " ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in detail.items())
    return f"[{x['authority']}: {x['by']}] {x['kind']} {x['actor']} {tail}".rstrip() + f": {x['note']}"


def report(record, trace):
    """The readable encounter report: outcome, end state, interventions, actions."""
    check_pair(record, trace)
    src = record["source"]
    out = [
        f"# Encounter report: {record['encounter']}",
        "",
        f"**Authority: {record['authority']}.** {BANNER[record['authority']]}",
        "",
        f"Trace `{src['initial_sha256'][:12]}` → `{src['final_sha256'][:12]}`; "
        f"events `{events_sha256(trace)[:12]}`; {src['turns']} turns, {src['rejected']} refused "
        f"declarations, {src['dice']} dice. Winning team: {src['winner'] or 'none'}.",
        "",
        "## Committed result",
        "",
        "| Actor | Sheet | Condition | Daily/manual spent | Encounter-local spent "
        "| Left behind | Open effects |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in record["actors"]:
        left = ", ".join(f"{k} at {v}" for k, v in e["left_behind"].items()) or "none"
        effects = ", ".join(x["name"] for x in e["open_effects"]) or "none"
        out.append(f"| {e['id']} | {e['sheet']} | {injury_text(e)} "
                   f"| {spent_text(e['spent']['external'])} "
                   f"| {spent_text(e['spent']['encounter_local'])} | {left} | {effects} |")
    out += ["", "## GM interventions", ""]
    out += [f"- {intervention_text(x)}" for x in record["interventions"]] or ["- None."]
    if record["interventions"]:
        out += ["", "After interventions:", ""]
        out += [f"- {e['id']}: {injury_text(e)}" for e in resolved(record)["actors"]]
    out += ["", "## Progression", ""]
    out += [f"- {p['actor']}: {p['amount']} {p['unit']} (source: {p['source']}; "
            f"{p['authority']}: {p['by']})" for p in record["progression"]] or [
        "- None awarded. The engine does not compute awards."]
    out += ["", "## Actions", ""]
    out += [f"- Round {rnd}, {actor}: {text}" for rnd, actor, text in narrated(trace)]
    return "\n".join(out) + "\n"


def journal(record, trace, *, date):
    """A journal entry written from the same events as the report."""
    check_pair(record, trace)
    out = [
        f"## {date}: {record['encounter']}",
        "",
        f"*{BANNER[record['authority']]}* Events `{events_sha256(trace)[:12]}`.",
        "",
    ]
    by_round = {}
    for rnd, _, text in narrated(trace):
        by_round.setdefault(rnd, []).append(text)
    for rnd, texts in by_round.items():
        out += [f"Round {rnd}. " + " ".join(t.rstrip(".") + "." for t in texts), ""]
    winner = record["source"]["winner"]
    out.append("The encounter closed " + (f"with team {winner} standing." if winner
                                          else "without a winner."))
    for e in resolved(record)["actors"]:
        line = f"{e['id']}: {injury_text(e)}"
        if e["spent"]["external"]:
            line += f"; spent {spent_text(e['spent']['external'])} until restored"
        if e["left_behind"]:
            line += "; left behind " + ", ".join(e["left_behind"])
        if e.get("lost"):
            line += "; lost " + ", ".join(e["lost"])
        out.append(f"- {line}.")
    out += [f"- GM ({x['by']}, {x['kind']}): {x['note']}" for x in record["interventions"]]
    out += [f"- {p['actor']} gains {p['amount']} {p['unit']} ({p['source']})."
            for p in record["progression"]]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- save


def save(record, path):
    """Write a record. Only simulation records may be written into the
    repository: actual play is session state and replays can carry private
    journal dice."""
    path = Path(path).resolve()
    text = path.as_posix().casefold()
    require(not any(f in text for f in FORBIDDEN), "handoff records are not canon mirrors")
    if record["authority"] != "simulation":
        require(not path.is_relative_to(ROOT.resolve()),
                f"{record['authority']} records stay out of the repository; "
                "actual-play state belongs in Notion")
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf8")
    return path


# Committed samples: simulation records of control traces, with labelled
# demonstration interventions. Nothing here is a campaign award or ruling.
SAMPLE_DATE = "2026-12-07"
SAMPLES = {
    "duel-0": [
        dict(by="fixture GM", kind="ruling", actor="H2",
             note="H2 is dying at -1 HP; no stabilization ruling is made here"),
        dict(by="fixture GM", kind="award", actor="H1", amount=100,
             source="control-fixture demonstration; not a campaign award",
             note="demonstration of a sourced award"),
    ],
    "opportunity-7": [
        dict(by="fixture GM", kind="ruling", actor="Evoker",
             note="no rest before the next encounter; spent slots stay spent"),
    ],
}


def sample(stem, out_dir=None, step=None):
    """The sample handoff, report and journal for a committed combat log.

    ``step`` replays the trace (``committed``'s default, the kernel turn,
    when None; ``roster.step`` is the Python rollback)."""
    path = ROOT / "migration" / "combat_log" / f"{stem}.trace.json"
    trace = json.loads(path.read_text(encoding="utf8"))
    replayed = committed(trace) if step is None else committed(trace, step=step)
    record = export(trace, *replayed, authority="simulation", encounter=stem)
    for item in SAMPLES[stem]:
        intervene(record, **item)
    texts = {
        f"{stem}.handoff.json": json.dumps(record, indent=1, ensure_ascii=False) + "\n",
        f"{stem}.report.md": report(record, trace),
        f"{stem}.journal.md": journal(record, trace, date=SAMPLE_DATE),
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, text in texts.items():
            (out_dir / name).write_text(text, encoding="utf8", newline="\n")
    return texts


def main(argv):
    import argparse

    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("trace", type=Path)
    e.add_argument("--out", type=Path)
    s = sub.add_parser("sample")
    s.add_argument("--out-dir", type=Path, default=ROOT / "migration" / "handoff")
    for parser in (e, s):
        parser.add_argument("--python", action="store_true",
                            help="rollback: the Python roster resolver instead of the kernel turn")
    args = p.parse_args(argv)
    if args.python:
        return run_main(args, r.step)
    # Fails closed (KernelMissing) before anything is written, and replays
    # every trace on one kernel process.
    with clock.session("replay"):
        return run_main(args, clock.turn)


def run_main(args, step):
    if args.cmd == "sample":
        for stem in SAMPLES:
            sample(stem, args.out_dir, step=step)
            print(f"wrote {stem} to {args.out_dir}")
        return 0
    trace = json.loads(args.trace.read_text(encoding="utf8"))
    record = export(trace, *committed(trace, step=step), authority="simulation",
                    encounter=args.trace.stem)
    if args.out:
        print(save(record, args.out))
    else:
        print(json.dumps(record, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
