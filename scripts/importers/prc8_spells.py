"""Convert PRC8's NWScript spell scripts into engine rules.

Source: vendor/prc8/nwn/nwnprc/trunk (Jaysyn904/PRC8, pinned in
vendor/prc8/UPSTREAM.json): 2das/spells.2da and the cls_spell_*.2da class
tables name the spells and their scripts, tlk/prc8_consortium.tlk.xml holds
the PRC row names, and spells/, newspellbook/ and epicspellscripts/ hold the
scripts, which #include the helpers in include/.

The converter parses each script (prc8_spells_lib/nss.py), executes main()
abstractly at the cast's caster level (prc8_spells_lib/interp.py) and maps
the effects it applies onto the scripts/abilities.py vocabulary
(prc8_spells_lib/emit.py). It never reads prose. Rules use the cast contract
of scripts/d35e_import.py: explicit caster level, spell level,
Concentration, a slot cost, and an attack bonus or save DC when needed.

    python scripts/importers/prc8_spells.py            # summary JSON
    python scripts/importers/prc8_spells.py --markdown # tables for the doc
    python scripts/importers/prc8_spells.py --write    # refresh data/prc8_spells/
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.importers"

from .prc8_spells_lib import emit, interp, names, nss, sources  # noqa: E402
from .prc8_spells_lib.emit import Unsupported  # noqa: E402

NAME = "prc8_spells"
FAMILIES = ("spell", "epic_spell")
DATA = Path(__file__).resolve().parent / "data" / "prc8_spells"
INDEX = DATA / "codex_index.json"
EPIC_LEVEL = 21


def rule_key(name):
    return " ".join(name.casefold().split())


@lru_cache(maxsize=1)
def label_ids():
    """Bioware's SPELL_<LABEL> constants are the spells.2da row ids."""
    out = {}
    for rid, row in sorted(sources.spells_2da().items(), reverse=True):
        label = row.get("Label") or ""
        if not sources.blank(label):
            out[label.upper()] = rid
    return out


def row_name(rid):
    row = sources.spells_2da()[rid]
    return sources.tlk_name(row) or row.get("Label", "").replace("_", " ")


def innate(rid):
    v = sources.spells_2da()[rid].get("Innate")
    return int(v) if v and v.isdigit() else None


@lru_cache(maxsize=4096)
def _run(rid, level, world):
    real, path = names.script_rows()[rid]
    try:
        run = interp.execute(path, level, real, world, label_ids())
    except nss.ParseError as exc:
        raise Unsupported("source: script does not parse", str(exc)) from None
    except interp.Budget as exc:
        raise Unsupported("source: script exceeds the extractor budget", str(exc)) from None
    except RecursionError:
        raise Unsupported("source: script exceeds the extractor budget", "recursion") from None
    return run


@lru_cache(maxsize=4096)
def _run_area(name, level, rid, local_items):
    """An area's script (OnEnter or heartbeat) run for one creature, with the
    locals its spell set on the area (interp.Run area_locals)."""
    path = sources.script_index().get(name.casefold())
    if path is None:
        raise Unsupported("source: area script missing", name)
    try:
        return interp.execute(path, level, rid, "enemy", label_ids(), dict(local_items))
    except nss.ParseError as exc:
        raise Unsupported("source: script does not parse", str(exc)) from None
    except (interp.Budget, RecursionError) as exc:
        raise Unsupported("source: script exceeds the extractor budget", str(exc)) from None


def area_app(apps):
    """The application that lays an area of effect at the spell's location,
    or None."""
    for a in apps:
        if emit.target_of(a["obj"]) == "location" and any(
                p.get("name") == "EffectAreaOfEffect" and "args" in p for p in a["prims"]):
            return a
    return None


@lru_cache(maxsize=1)
def _persistent_rows():
    table = sources.twoda_table("vfx_persistent") or {}
    return table, {(r.get("LABEL") or "").upper(): r for r in table.values()}


def _occupant(app, radius):
    """A heartbeat that loops over a sphere centred on the area itself
    (MyFirstObjectInShape(SHAPE_SPHERE, <the area's radius>,
    GetLocation(OBJECT_SELF))) visits the area's occupants: one enemy
    inside, as the OnEnter script's entering creature is."""
    obj = app["obj"]
    if not emit.is_area(obj):
        return app
    shape, size, loc = obj.area
    if not (isinstance(loc, interp.Loc) and loc.kind == "aoe object"):
        raise Unsupported("needs primitive: burst inside a persistent area")
    name = shape.name if isinstance(shape, interp.Sym) else str(shape)
    if name not in emit.CIRCLE or emit.feet(size) != radius:
        raise Unsupported("needs primitive: area of another size inside a persistent area")
    return dict(app, obj=interp.Obj("target"))


def persistent_area(rid, row, level, run, apps, *, attack, dc, key):
    """A spell whose effect is an area of effect at its target location
    (EffectAreaOfEffect) as an abilities "area" effect, from the area's
    vfx_persistent.2da row and scripts (vendor/prc8 .../2das/vfx_persistent.2da:
    SHAPE, RADIUS in metres, ONENTER, HEARTBEAT, ONEXIT; script names passed
    to EffectAreaOfEffect replace the row's). The OnEnter script (NWN runs it
    for each creature the area holds when laid and each that enters it later)
    and the heartbeat script (each round, for each creature inside) are each
    run for one enemy; damage that both apply alike converts to an area that
    acts when cast, at each of the caster's turn starts and on each entry
    (pulse "owner", enter "each"); a heartbeat alone gives no entry.
    Returns (effects, extra, scope, needs) like emit.harmful."""
    app = area_app(apps)
    if any(a is not app for a in apps):
        raise Unsupported("needs primitive: persistent area with another effect on casting")
    args = next(p["args"] for p in app["prims"] if p.get("name") == "EffectAreaOfEffect")
    table, labels = _persistent_rows()
    which = args[0] if args else None
    if type(which) is int:
        area = table.get(which)
    elif isinstance(which, str) and which.startswith("AOE_PER_"):
        area = labels.get("VFX_PER_" + which[len("AOE_PER_"):])
    else:
        area = None
    if area is None:
        raise Unsupported("source: area of effect row not resolved", str(which))
    if area.get("SHAPE") != "C":
        raise Unsupported("needs primitive: wall (persistent area of effect)")
    rounds = emit.rounds_of(app)
    if rounds is None:
        raise Unsupported("needs primitive: permanent area of effect")
    try:
        metres = float(area.get("RADIUS"))
    except (TypeError, ValueError):
        raise Unsupported("source: area size not resolved", area.get("RADIUS")) from None
    radius = emit.feet(metres)
    scripts = {}
    for slot, column in ((1, "ONENTER"), (2, "HEARTBEAT"), (3, "ONEXIT")):
        named = args[slot] if len(args) > slot else ""
        name = named if isinstance(named, str) and named else area.get(column)
        scripts[column] = None if sources.blank(name) else name
    local_items = tuple(sorted(run.locals_set.items(), key=lambda kv: kv[0]))
    found, needs, everyone = {}, set(), False
    for column in ("ONENTER", "HEARTBEAT"):
        if scripts[column] is None:
            continue
        on_enemy, on_side = emit.classify(_run_area(scripts[column], level, rid, local_items).apps)
        if not on_enemy:
            everyone |= bool(on_side)
            continue
        on_enemy = [_occupant(a, radius) for a in on_enemy]
        effects, _, _, used = emit.harmful(on_enemy, row, level, attack=attack, dc=dc, key=key)
        needs |= used
        for e in effects:
            if set(e) & {"radius", "cone", "packets"}:
                raise Unsupported("needs primitive: burst inside a persistent area")
        found[column] = effects
    if not found and everyone:
        # Fog Cloud and Obscuring Mist: concealment on every creature inside,
        # allies included (the engine's cloud is a zone, not an effect).
        raise Unsupported("needs primitive: area script effect on every creature inside")
    if not found:
        raise Unsupported("source: no combat effect in area scripts")
    if "HEARTBEAT" not in found:
        raise Unsupported("needs primitive: area that acts only on entry")
    if "ONENTER" in found and found["ONENTER"] != found["HEARTBEAT"]:
        raise Unsupported("needs primitive: area whose entry effect differs from its pulse")
    inner = [dict(e) for e in found["HEARTBEAT"]]
    if scripts["ONEXIT"] is not None and any(e["op"] == "mod" for e in inner):
        raise Unsupported("needs primitive: modifier removed on leaving an area")
    reach = {e.pop("max_range", None) for e in inner}
    if len(reach) != 1:
        raise Unsupported("several ranges in one area")
    reach = reach.pop()
    effect = dict(op="area", target="other", center="other", radius=radius, rounds=rounds,
                  effects=inner)
    if reach is not None:
        effect["max_range"] = reach
    entry = "ONENTER" in found
    if entry:
        effect["enter"] = "each"
    scope = (f"{radius}-ft. area on an enemy for {rounds} rounds: each enemy inside when cast, "
             "at each of the caster's turn starts" + (" and on entering" if entry else ""))
    return [effect], dict(needs_sight=True), scope, needs


def _other_prims(apps):
    out = []
    for a in apps:
        for p in a["prims"]:
            if p["k"] == "other":
                out.append(p["name"])
    return out


def casting_rule(row, cost):
    rule = dict(manual=True, cost=dict(cost), time="main",
                provokes="cast a spell (1 action casting time)")
    if "v" in (row.get("VS") or "").casefold():
        rule["verbal"] = True
    return rule


def compile_row(rid, level, *, spell_level, concentration, cost, attack=None, dc=None,
                name=None):
    """Compile spells.2da row ``rid`` (a row carrying its own script) at a
    caster level. Raises Unsupported with the idiom or primitive it lacks."""
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(spell_level) is not int or not 0 <= spell_level <= 10:
        raise ValueError("invalid effective spell level")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if not isinstance(cost, dict) or not cost or any(
        type(n) is not int or n < 1 for n in cost.values()
    ):
        raise ValueError("explicit positive casting cost required")
    if rid not in names.script_rows():
        raise KeyError(f"spells.2da row {rid} has no vendored script")
    row = sources.spells_2da()[rid]
    real, path = names.script_rows()[rid]
    key = rule_key(name or row_name(rid))
    enemy = _run(rid, level, "enemy")
    on_enemy, on_side = emit.classify(enemy.apps)
    if emit.typed(on_enemy):
        # A spell that branches on the target's creature type (Close Wounds
        # harms undead and heals the rest): its branches on the same target
        # convert together.
        moved = [a for a in on_side if emit.target_of(a["obj"]) == "target" and emit.typed([a])
                 and emit.literals(a)["ally"] is not True]
        on_enemy = on_enemy + moved
        on_side = [a for a in on_side if a not in moved]
    needs = set()
    code = (row.get("Range") or "").upper()
    harm_gap = None
    if on_enemy:
        try:
            if area_app(on_enemy) is not None:
                effects, extra, scope, needs = persistent_area(rid, row, level, enemy, on_enemy,
                                                               attack=attack, dc=dc, key=key)
            else:
                effects, extra, scope, needs = emit.harmful(on_enemy, row, level, attack=attack,
                                                            dc=dc, key=key)
            if any(emit.target_of(a["obj"]) == "caster" for a in on_side):
                raise Unsupported("effect on the caster as well as the enemy")
            world = "enemy"
        except Unsupported as exc:
            if code not in ("T", "P"):
                raise
            harm_gap = exc
    if not on_enemy or harm_gap is not None:
        # A touch or personal spell with nothing unconditional to do to an
        # enemy is cast on the caster (the D35E convention for touch buffs and
        # cures): the "self" world, where the spell's target is the caster.
        world = "self"
        if code in ("T", "P"):
            mine = _run(rid, level, "self")
            _, on_side = emit.classify(mine.apps)
            apps = mine.apps
        else:
            apps = enemy.apps
        if not on_side:
            if harm_gap is not None:
                raise harm_gap
            missing = _other_prims(apps) or _other_prims(enemy.apps)
            if missing:
                raise Unsupported("needs primitive: " + missing[0])
            if any(emit.target_of(a["obj"]) == "location" for a in apps):
                raise Unsupported("effect placed at a location")
            notes = sorted(enemy.notes - {"loop bound"})
            if notes:
                raise Unsupported(notes[0])
            raise Unsupported("source: no combat effect in script")
        try:
            effects, extra, scope = emit.helpful(on_side, row, level, key=key)
        except Unsupported:
            if harm_gap is not None:
                raise harm_gap
            raise
        if harm_gap is not None:
            scope += "; the effect on an enemy is not converted (" + harm_gap.tag + ")"
    if "attack" not in needs and attack is not None:
        raise ValueError("this spell does not use an attack bonus")
    if "dc" not in needs and dc is not None:
        raise ValueError("this spell does not accept a save DC")
    rule = casting_rule(row, cost)
    rule.update(extra)
    rule["effects"] = effects
    rounds = max([e.get("turns", 0) for e in effects] + [0])
    files = enemy_files(rid)
    receipt = dict(
        name=name or row_name(rid),
        level=level,
        rounds=rounds,
        source=sources.relpath(path) + "@" + sources.upstream()["commit"][:12],
        sha256=sources.digest(path),
        program_sha256=program_digest(rid),
        spells_2da_row=rid if rid == real else real,
        include_files=len(files) - 1,
        activation="spell",
        spell_level=spell_level,
        concentration=concentration,
        scope=scope,
        world=world,
    )
    return rule, receipt


@lru_cache(maxsize=None)
def enemy_files(rid):
    return tuple(sources.program(names.script_rows()[rid][1])[2])


@lru_cache(maxsize=None)
def program_digest(rid):
    h = hashlib.sha256()
    for p in enemy_files(rid):
        h.update(sources.relpath(p).encode())
        h.update(bytes.fromhex(sources.digest(p)))
    return h.hexdigest()


def sample_params(rid, family="spell"):
    """The cast the converter checks itself with: the lowest caster level that
    can cast the spell (at least 5 so caps show; 21 for epic spells), a slot
    cost, and, when the rule uses them, an attack bonus of level/2 + 2 and a
    DC of 13 + spell level."""
    sl = innate(rid)
    sl = 0 if sl is None else min(sl, 9)
    level = EPIC_LEVEL if family == "epic_spell" else max(5, 2 * sl - 1)
    return dict(level=level, spell_level=sl, concentration=level + 3, cost={"slot1": 1})


def compile_sample(rid, family="spell", name=None):
    params = sample_params(rid, family)
    try:
        rule, receipt = compile_row(rid, name=name, **params)
    except ValueError as exc:
        msg = str(exc)
        if "attack bonus required" in msg:
            params["attack"] = params["level"] // 2 + 2
        elif "save DC" in msg and "requires" in msg:
            params["dc"] = 13 + params["spell_level"]
        else:
            raise
        try:
            rule, receipt = compile_row(rid, name=name, **params)
        except ValueError as exc2:
            if "attack bonus required" in str(exc2):
                params["attack"] = params["level"] // 2 + 2
            elif "save DC" in str(exc2) and "requires" in str(exc2):
                params["dc"] = 13 + params["spell_level"]
            else:
                raise
            rule, receipt = compile_row(rid, name=name, **params)
    return rule, receipt, params


# --- Codex binding ----------------------------------------------------------


def codex_rows():
    if __package__:
        from .. import rule_sources
    for row in rule_sources.registry():
        if rule_sources.edition(row["sys"]) == "35" and row["fam"] in FAMILIES:
            yield row


def _validate(rule):
    if __package__:
        from ..abilities import validate_effect
    pools = set(rule["cost"])
    for e in rule["effects"]:
        validate_effect(e, pools)


SPELL_DIRS = ("spells", "newspellbook", "epicspellscripts")


def candidates(name):
    """spells.2da rows a Codex name may compile from: the best-ranked row,
    then other same-named rows whose scripts sit in the spell folders
    (another implementation of the same spell, e.g. a class or racial
    version)."""
    hits = names.lookup(name)
    if not hits:
        return ()
    rest = tuple(h for h in hits[1:] if names.script_rows()[h][1].parent.name in SPELL_DIRS)
    return (hits[0],) + rest


def convert_name(name, family):
    """Convert the spells.2da row a Codex name stands for at its sample cast.
    Candidate rows are tried in rank order; the first gap is reported when
    none converts."""
    rows = candidates(name)
    if not rows:
        return dict(name=name, family=family, status="unmatched",
                    tag="source: no PRC8 spells.2da row of this name", detail="")
    first = None
    for rid in rows:
        try:
            rule, receipt, params = compile_sample(rid, family, name=name)
            _validate(rule)
        except Unsupported as exc:
            first = first or dict(name=name, family=family, status="unsupported", row=rid,
                                  tag=exc.tag, detail=exc.detail)
            continue
        except (ValueError, KeyError, TypeError) as exc:
            first = first or dict(name=name, family=family, status="unsupported", row=rid,
                                  tag="engine validation", detail=str(exc))
            continue
        return dict(name=name, family=family, status="converted", row=rid, params=params,
                    rule=rule, receipt=receipt, kind=_kind(rule))
    return first


def _kind(rule):
    ops = sorted({e["op"] for e in rule["effects"]})
    e = rule["effects"][0]
    if e["op"] == "energy":
        shape = "cone" if "cone" in e else "burst" if "radius" in e else \
            "packets" if "packets" in e else "single"
        return f"energy {shape}" + (" save" if "save" in e else "")
    if e["op"] == "profile":
        return "ranged touch" if e.get("ranged") else "melee touch"
    if e["op"] == "mod":
        return "debuff" if e.get("target") == "other" else "buff"
    return "+".join(ops)


@lru_cache(maxsize=1)
def convert_codex():
    """Every distinct (family, name) Codex spell row: converted or gapped."""
    seen = {}
    for row in codex_rows():
        k = (row["fam"], rule_key(row["name"]))
        if k not in seen:
            seen[k] = convert_name(row["name"], row["fam"])
    return seen


def covered_elsewhere(family, name):
    """Rows an existing adapter or the D35E converter already makes
    executable: they keep priority, so this converter never claims them."""
    if __package__:
        from .. import combat_spells, d35e_import, field_spells
    key = rule_key(name)
    if family == "spell" and (
        key in {rule_key(n) for n in combat_spells.SUPPORTED}
        or key in {rule_key(n) for n in field_spells.SUPPORTED}
    ):
        return True
    return any(d35e_import.codex_converted(family, book, name)
               for book in ("SRD 3.5", "Epic Level Handbook"))


def build_index():
    """The data/prc8_spells/codex_index.json payload: per Codex name, the
    status, spells.2da row and gap, with the upstream commit it came from."""
    entries = {}
    for (family, key), r in sorted(convert_codex().items()):
        status = r["status"]
        if status == "converted" and covered_elsewhere(family, r["name"]):
            status = "covered_elsewhere"
        entries[f"{family}|{key}"] = dict(
            status=status, row=r.get("row"),
            kind=r.get("kind"),
            gap=r["tag"] if r["status"] in ("unsupported", "unmatched") else None,
        )
    return dict(upstream=sources.upstream()["commit"], entries=entries)


@lru_cache(maxsize=1)
def index():
    if INDEX.is_file():
        return json.loads(INDEX.read_text(encoding="utf8"))
    return build_index()


def _entry(edition, family, name):
    if edition != "35" or family not in FAMILIES:
        return None
    return index()["entries"].get(f"{family}|{rule_key(name)}")


def codex_converted(edition, family, book, name):
    """True when the Codex row's PRC8 spell compiles to a validated rule.
    corpus_coverage.py asks only for rows no adapter or D35E record covers."""
    e = _entry(edition, family, name)
    return bool(e and e["status"] == "converted")


def codex_gap(edition, family, book, name):
    e = _entry(edition, family, name)
    if not e or e["status"] == "unmatched" or e["status"] == "converted":
        return None
    return e["gap"]


def compile_entry(name, family="spell", **params):
    """A sheet's {"prc8_spell": name, "params": {...}} request: (rule,
    receipt, casting record)."""
    entry = index()["entries"].get(f"{family}|{rule_key(name)}")
    rows = candidates(name)
    if not rows:
        raise KeyError(f"no PRC8 spell {name}")
    rid = entry["row"] if entry and entry.get("row") in rows else rows[0]
    rule, receipt = compile_row(rid, name=name, **params)
    return rule, receipt, dict(level=receipt["spell_level"],
                               concentration=receipt["concentration"])


# --- report -------------------------------------------------------------------


def summary():
    results = list(convert_codex().values())
    out = {}
    for fam in FAMILIES:
        rows = [r for r in results if r["family"] == fam]
        out[fam] = Counter(r["status"] for r in rows)
    gaps = Counter(r["tag"] for r in results if r["status"] == "unsupported")
    return out, gaps


def markdown(limit=15):
    """The generated tables of migration/IMPORT_prc8_spells.md."""
    results = list(convert_codex().values())
    lines = ["| Family | Distinct Codex names | Matched to a PRC8 row | Converted | Gap named | No PRC8 row |",
             "|---|---:|---:|---:|---:|---:|"]
    for fam in FAMILIES:
        rows = [r for r in results if r["family"] == fam]
        c = Counter(r["status"] for r in rows)
        lines.append(f"| {fam} | {len(rows)} | {len(rows) - c['unmatched']} | {c['converted']} "
                     f"| {c['unsupported']} | {c['unmatched']} |")
    kinds = Counter(r["kind"] for r in results if r["status"] == "converted")
    lines += ["", "| Converted rule kind | Names |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))]
    gaps = {}
    for r in results:
        if r["status"] == "unsupported":
            gaps.setdefault(r["tag"], []).append(r["name"])
    lines += ["", "| Rank | Gap | Names blocked | Examples |", "|---:|---|---:|---|"]
    ranked = sorted(gaps.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for i, (tag, items) in enumerate(ranked[:limit], 1):
        lines.append(f"| {i} | {tag} | {len(items)} | {'; '.join(sorted(items)[:4])} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args()
    if args.write:
        DATA.mkdir(parents=True, exist_ok=True)
        INDEX.write_text(json.dumps(build_index(), indent=1, sort_keys=True) + "\n",
                         encoding="utf8")
    if args.markdown:
        print(markdown())
        return
    counts, gaps = summary()
    print(json.dumps(dict(counts=counts, gaps=gaps.most_common()), indent=1))


if __name__ == "__main__":
    main()
