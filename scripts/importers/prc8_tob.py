"""Tome of Battle maneuvers from the vendored PRC8 NWScript sources.

vendor/prc8 holds PRC8 (github.com/Jaysyn904/PRC8) at the commit pinned in
vendor/prc8/UPSTREAM.json. Its maneuver tables (2das/cls_move_*.2da) list
each maneuver's level, discipline and type (stance, strike, counter, boost)
and point through spells.2da to the NWScript file that runs it
(newspellbook/tob_*.nss). This module parses those scripts
(prc8_tob_lib/nwscript.py), walks each one symbolically
(prc8_tob_lib/interpret.py) and emits engine rules in the effect vocabulary
of scripts/abilities.py. No prose is read. A script idiom with no engine
mapping is refused with the idiom named, and counted.

A sheet compiles a maneuver with explicit parameters, like the D35E spells:

    rule, receipt = prc8_tob.compile_maneuver(
        "Stone Bones", initiator_level=5, attack=7, dice="1d8", bonus=4,
        critical=19, multiplier=2, abilities={"str": 3, "dex": 1, "con": 2,
        "int": 0, "wis": 1, "cha": 0})

and places ``rule`` in its ``abilities``. ``blade_meditation`` (bool) adds
the +1 save DC PRC grants for Blade Meditation in the maneuver's discipline.

Usage:
    python scripts/importers/prc8_tob.py [--json | --markdown]
"""

import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from .prc8_tob_lib import nwscript
    from .prc8_tob_lib.interpret import Interpreter, Unsupported
else:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from prc8_tob_lib import nwscript
    from prc8_tob_lib.interpret import Interpreter, Unsupported

NAME = "prc8_tob"
ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor" / "prc8"
TRUNK = "nwn/nwnprc/trunk/"
CLASS_TABLES = ("cls_move_crusdr", "cls_move_swdsge", "cls_move_warbld")
TYPES = {"1": "stance", "2": "strike", "3": "counter", "4": "boost", "5": "maneuver"}
DISCIPLINES = {1: "Desert Wind", 2: "Devoted Spirit", 4: "Diamond Mind", 8: "Iron Heart",
               16: "Setting Sun", 32: "Shadow Hand", 64: "Stone Dragon", 128: "Tiger Claw",
               256: "White Raven"}
TLK_OFFSET = 16777216          # custom tlk string references start at 0x01000000
SOURCE_GAP = "source:"


class SourceChanged(ValueError):
    pass


def engine_module(name):
    """A module of scripts/, imported the way the caller imported this one."""
    import importlib
    if __package__ and __package__.startswith("scripts."):
        return importlib.import_module("scripts." + name)
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    return importlib.import_module(name)


# ---------------------------------------------------------------- vendor


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


@lru_cache(maxsize=None)
def vendored(rel):
    """Bytes of a vendored file, refused if they no longer match the pin."""
    path = TRUNK + rel
    expected = upstream()["files"].get(path)
    data = (VENDOR / path).read_bytes()
    if expected is None:
        raise SourceChanged("unpinned vendored file " + path)
    if hashlib.sha256(data).hexdigest() != expected:
        raise SourceChanged("vendored file changed " + path)
    return data


def exists(rel):
    return (TRUNK + rel) in upstream()["files"]


def twoda(rel):
    lines = vendored(rel).decode("latin-1").splitlines()
    header = lines[2].split()
    rows = {}
    for line in lines[3:]:
        if not line.strip():
            continue
        parts = re.findall(r'"[^"]*"|\S+', line)
        rows[parts[0]] = dict(zip(header, (p.strip('"') for p in parts[1:])))
    return rows


@lru_cache(maxsize=1)
def tlk():
    text = vendored("tlk/prc8_consortium.tlk.xml").decode("latin-1")
    return {int(m[1]): m[2] for m in re.finditer(r'<entry id="(\d+)"[^>]*>([^<]*)</entry>', text)}


def norm(name):
    """Codex rows and tlk names differ in apostrophes, hyphens and spacing."""
    return re.sub(r"[^a-z0-9]", "", name.casefold().replace("’", "'"))


@lru_cache(maxsize=1)
def index():
    """One record per maneuver: tlk name, level, discipline, type, script."""
    spells = twoda("2das/spells.2da")
    names = tlk()
    out = {}
    for table in CLASS_TABLES:
        for row_id, row in twoda(f"2das/{table}.2da").items():
            real = row.get("RealSpellID")
            if not real or real == "****" or real not in spells:
                continue
            spell = spells[real]
            ref = spell.get("Name", "****")
            name = names.get(int(ref) - TLK_OFFSET) if ref.isdigit() and int(ref) >= TLK_OFFSET else None
            name = name or spell["Label"]
            record = out.setdefault(norm(name), dict(
                name=name, spell_id=int(real), script=spell.get("ImpactScript"),
                type=TYPES.get(row.get("Type"), "unknown"),
                personal=spell.get("Range") == "P",
                level=int(row["Level"]) if row.get("Level", "").isdigit() else None,
                discipline=DISCIPLINES.get(int(row["Discipline"])) if row.get("Discipline", "").isdigit() else None,
                classes=[]))
            record["classes"].append(table[len("cls_move_"):])
    return out


@lru_cache(maxsize=None)
def program(script):
    rel = f"newspellbook/{script}.nss"
    if not script or script == "****" or not exists(rel):
        raise Unsupported(SOURCE_GAP + " impact script missing from the vendored tree", str(script))
    try:
        return nwscript.parse(vendored(rel).decode("latin-1"))
    except nwscript.ParseError as exc:
        raise Unsupported(SOURCE_GAP + " script does not parse", str(exc))


# Helper libraries the maneuver scripts call. Their functions are walked like
# the script itself when the interpreter has no mapping for them.
INCLUDES = ("tob_inc_tobfunc", "prc_inc_combmove")


@lru_cache(maxsize=1)
def includes():
    out = {}
    for name in INCLUDES:
        tree = nwscript.parse(vendored(f"include/{name}.nss").decode("latin-1"))
        for fn, body in tree["functions"].items():
            out.setdefault(fn, body)
    return out


def script_digest(script):
    return hashlib.sha256(vendored(f"newspellbook/{script}.nss")).hexdigest()


# ---------------------------------------------------------------- Codex


@lru_cache(maxsize=1)
def codex_rows():
    """Tome of Battle maneuver rows of the registry, keyed like index()."""
    rule_sources = engine_module("rule_sources")
    rows = {}
    for row in rule_sources.registry():
        if row["fam"] == "maneuver" and rule_sources.edition(row["sys"]) == "35":
            rows.setdefault(norm(row["name"]), row)
    return rows


def lookup(name):
    """The PRC8 record for a Codex maneuver name. A stance the Codex names
    "X Stance" is "X" in PRC8 (Absolute Steel)."""
    found = index().get(norm(name))
    if found is None and norm(name).endswith("stance"):
        found = index().get(norm(name)[:-len("stance")])
        if found is not None and found["type"] != "stance":
            found = None
    return found


@lru_cache(maxsize=1)
def adapted():
    """Maneuvers an existing adapter already covers keep priority."""
    transcribed = engine_module("transcribed")
    return {norm(n) for n in transcribed.sources()}


# ---------------------------------------------------------------- timing

ACTION = re.compile(r"1 (standard|full-round|swift|immediate|move) action", re.I)


def action_of(record, row):
    """The initiation action from the Codex metadata, else the PRC type."""
    raw = (row or {}).get("record", {}).get("initiation_action") or ""
    m = ACTION.search(raw)
    if m:
        return m[1].lower()
    return {"strike": "standard", "boost": "swift", "counter": "immediate",
            "stance": "swift"}.get(record["type"], "standard")


def duration_of(row):
    return ((row or {}).get("record", {}).get("duration") or "").strip().casefold()


def shape_rule(record, row, effects):
    """Wrap the script's effects in the engine timing for its maneuver type."""
    if not effects:
        raise Unsupported(SOURCE_GAP + " effect lives in another script keyed on the maneuver")
    kind = record["type"]
    action = action_of(record, row)
    if kind == "stance" or duration_of(row) == "stance":
        for e in effects:
            if not (e["op"] == "mod" and e.get("target", "self") == "self"
                    and type(e["value"]) is int and e.get("until") == "encounter"):
                raise Unsupported("needs primitive: stance effect beyond fixed self modifiers",
                                  e["op"] + ("" if e["op"] != "mod" else " " + e.get("until", "")))
        return dict(time="initial", effects=[
            {k: e[k] for k in ("op", "stat", "value", "until", "group") if k in e}
            for e in effects])
    if action == "immediate":
        return counter_rule(effects)
    if action == "move":
        raise Unsupported("needs primitive: move-action maneuver")
    rule = dict(time="swift" if action == "swift" else "main", prepared=True, effects=effects)
    if action == "full-round":
        rule["full_round"] = True
    if any(e["op"] == "profile" and e.get("offsets") == "iterative" for e in effects):
        rule["full_round"] = True
    if action == "swift" and duration_of(row) == "end of turn":
        # A boost lasts to the end of the initiator's turn (Codex duration).
        for e in effects:
            if e["op"] == "mod" and e.get("target", "self") == "self" and e.get("until") == "start":
                e["until"] = "end"
                e.pop("turns", None)
    return rule


def counter_rule(effects):
    """Immediate counters the engine has windows for: a short self AC bonus
    against an attack that would hit (before / would_hit, like Zephyr Dance)
    and an equal bonus to every save before the roll (pre_save)."""
    if all(e["op"] == "mod" and e.get("target", "self") == "self" for e in effects):
        stats = {e["stat"]: e["value"] for e in effects}
        if set(stats) == {"ac"} and len(effects) == 1 and stats["ac"] >= 1 and e_short(effects[0]):
            return dict(time="before", when="would_hit", prepared=True,
                        effects=[dict(op="dodge_ac", value=stats["ac"])])
        if set(stats) == {"fort", "ref", "will"} and len(set(stats.values())) == 1:
            return dict(time="pre_save", prepared=True,
                        effects=[dict(op="save_bonus", value=stats["fort"])])
    raise Unsupported("needs primitive: immediate-action trigger for this effect",
                      ", ".join(sorted({e["op"] + ("." + e["stat"] if "stat" in e else "")
                                        for e in effects})))


def e_short(e):
    return e.get("until") in ("start", "end") and e.get("turns", 1) == 1


# ---------------------------------------------------------------- compile


def group_effects(name, effects):
    key = norm(name)
    def name_group(e):
        if e["op"] != "mod":
            return
        group = e.get("group", e["stat"])
        # "=" marks an engine group the effect must keep (ordinary invisibility).
        e["group"] = group[1:] if group.startswith("=") else f"prc8.{key}.{group}"

    for e in effects:
        name_group(e)
        for sub in e.get("on_hit", []):
            name_group(sub)
    return effects


WEAPON = ("attack", "dice", "bonus")


def check_params(params):
    for k in WEAPON + ("initiator_level", "abilities"):
        if k not in params:
            raise ValueError("missing maneuver parameter " + k)
    if type(params["initiator_level"]) is not int or not 1 <= params["initiator_level"] <= 40:
        raise ValueError("invalid initiator level")
    if set(params["abilities"]) != {"str", "dex", "con", "int", "wis", "cha"}:
        raise ValueError("abilities needs all six modifiers")
    unknown = set(params) - set(WEAPON) - {"initiator_level", "abilities", "critical",
                                           "multiplier", "blade_meditation",
                                           "bloodclaw_master_4"}
    if unknown:
        raise ValueError("unexpected maneuver parameters " + str(sorted(unknown)))


def compile_maneuver(name, **params):
    """(rule, receipt) for one maneuver at the sheet's parameters."""
    record = lookup(name)
    if record is None:
        raise KeyError("no PRC8 maneuver " + name)
    check_params(params)
    if params["initiator_level"] < 2 * (record["level"] or 1) - 1:
        raise ValueError(f"{record['name']} needs initiator level {2 * record['level'] - 1}")
    tree = program(record["script"])
    effects = Interpreter(tree, params, includes(), personal=record["personal"]).run()
    row = codex_rows().get(norm(name)) or codex_rows().get(norm(record["name"]))
    rule = shape_rule(record, row, group_effects(record["name"], copy.deepcopy(effects)))
    receipt = dict(
        source="PRC8", commit=upstream()["commit"], name=record["name"],
        script=f"vendor/prc8/{TRUNK}newspellbook/{record['script']}.nss",
        sha256=script_digest(record["script"]), type=record["type"],
        level=record["level"], discipline=record["discipline"],
        action=action_of(record, row),
    )
    return rule, receipt


def sample_params(record):
    """Fixture parameters for coverage and parity: the lowest initiator level
    that can learn the maneuver and the hobgoblin control's longsword."""
    return dict(initiator_level=max(1, 2 * (record["level"] or 1) - 1), attack=2, dice="1d8",
                bonus=1, critical=19, multiplier=2,
                abilities=dict(str=1, dex=0, con=1, int=0, wis=0, cha=-1))


CONTROL = ROOT / "examples" / "characters" / "controls" / "hobgoblin-warrior.json"


def validate(label, rule):
    """Compile the rule onto the hobgoblin control sheet with the engine's own
    validator; raise on any error."""
    abilities, sheets = engine_module("abilities"), engine_module("sheets")
    card = json.loads(CONTROL.read_text(encoding="utf8"))
    card["abilities"][label] = copy.deepcopy(rule)
    report = abilities.validate(sheets.compile_sheet([card], {}))
    if not report["ready"]:
        raise ValueError("; ".join(report["errors"]))
    return report


def convert(name, record=None):
    record = record or lookup(name)
    params = sample_params(record)
    try:
        rule, receipt = compile_maneuver(record["name"], **params)
        validate("PRC8 " + record["name"], rule)
    except Unsupported as exc:
        return dict(name=record["name"], status="unsupported", type=record["type"],
                    tag=exc.category, detail=exc.detail)
    except ValueError as exc:
        return dict(name=record["name"], status="unsupported", type=record["type"],
                    tag="engine validation", detail=str(exc))
    kind = record["type"] if rule["time"] != "initial" else "stance"
    return dict(name=record["name"], status="converted", type=record["type"], kind=kind,
                params=params, rule=rule, receipt=receipt)


@lru_cache(maxsize=1)
def convert_all():
    return tuple(convert(r["name"], r) for r in sorted(index().values(), key=lambda r: r["name"]))


@lru_cache(maxsize=1)
def results_by_key():
    return {norm(r["name"]): r for r in convert_all()}


def result_for(name):
    record = lookup(name)
    if record is None:
        return None
    return results_by_key().get(norm(record["name"]))


# ---------------------------------------------------------------- plug-in


def _maneuver_row(edition, family):
    return edition == "35" and family == "maneuver"


def codex_converted(edition, family, book, name):
    if not _maneuver_row(edition, family) or book != "Tome of Battle":
        return False
    if norm(name) in adapted():
        return False
    result = result_for(name)
    return bool(result and result["status"] == "converted")


def codex_gap(edition, family, book, name):
    if not _maneuver_row(edition, family) or book != "Tome of Battle":
        return None
    if norm(name) in adapted():
        return None
    result = result_for(name)
    if result is None:
        return "source: no PRC8 maneuver of this name"
    if result["status"] == "converted":
        return None
    return result["tag"] + (f" ({result['detail']})" if result.get("detail") else "")


# ---------------------------------------------------------------- report


def codex_summary():
    """Per Codex row: converted, adapter, or the gap reason."""
    out = []
    for key, row in sorted(codex_rows().items()):
        if key in adapted():
            out.append(dict(name=row["name"], status="adapter"))
            continue
        result = result_for(row["name"])
        if result is None:
            out.append(dict(name=row["name"], status="unsupported",
                            tag="source: no PRC8 maneuver of this name", detail=""))
        else:
            out.append(dict(result, name=row["name"]))
    return out


def markdown():
    rows = codex_summary()
    counts = Counter(r["status"] for r in rows)
    lines = [
        "| Codex maneuver rows | Existing adapter | Converted | Source gap | Engine gap |",
        "|---:|---:|---:|---:|---:|",
    ]
    source = sum(1 for r in rows if r["status"] == "unsupported" and r["tag"].startswith("source:"))
    engine = counts["unsupported"] - source
    lines.append(f"| {len(rows)} | {counts['adapter']} | {counts['converted']} | {source} | {engine} |")
    by_type = Counter((r.get("type", "?"), r["status"]) for r in rows if r["status"] != "adapter")
    lines += ["", "| PRC8 type | Converted | Not converted |", "|---|---:|---:|"]
    for t in ("strike", "boost", "counter", "stance", "maneuver", "?"):
        c, u = by_type[(t, "converted")], by_type[(t, "unsupported")]
        if c or u:
            lines.append(f"| {t} | {c} | {u} |")
    tags = Counter(r["tag"] for r in rows if r["status"] == "unsupported")
    examples = {}
    for r in rows:
        if r["status"] == "unsupported":
            examples.setdefault(r["tag"], []).append(r["name"])
    lines += ["", "| Rank | Gap | Rows | Examples |", "|---:|---|---:|---|"]
    for k, (tag, n) in enumerate(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0])), 1):
        lines.append(f"| {k} | {tag} | {n} | {'; '.join(sorted(examples[tag])[:4])} |")
    names = sorted(r["name"] for r in rows if r["status"] == "converted")
    lines += ["", "Converted: " + ", ".join(names) + "."]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args()
    if args.json:
        print(json.dumps(list(convert_all()), indent=1))
    elif args.markdown:
        print(markdown())
    else:
        rows = codex_summary()
        print(json.dumps(dict(Counter(r["status"] for r in rows)), indent=1))
        print(json.dumps(Counter(r["tag"] for r in rows if r["status"] == "unsupported").most_common(), indent=1))


if __name__ == "__main__":
    main()
