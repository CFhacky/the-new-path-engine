"""PRC8 invocations, shadow mysteries, truename utterances, soulmelds and
binding vestiges converted to engine rules (scripts/abilities.py).

Source: vendor/prc8/nwn/nwnprc/trunk (PRC8 for Neverwinter Nights, pinned in
vendor/prc8/UPSTREAM.json). The converter reads the class tables
(cls_myst_*, cls_true_utter, cls_inv_*, soulmelds, vestiges), follows each
entry to its spells.2da impact script, and traces that NWScript symbolically
(prc8_othersystems_lib/trace.py). What the script applies is mapped through
general idioms (prc8_othersystems_lib/idioms.py): EffectDamage under a touch
attack becomes a touch profile, EffectDamage of PRCGetReflexAdjustedDamage
becomes energy with Reflex half, EffectACIncrease becomes an ``ac``
modifier, and so on. Anything else is refused with the missing primitive
named. No prose is read and no entry has a hand-written rule.

Mysteries, utterances and invocations compile to an action rule a sheet
holds under abilities; soulmelds and vestiges compile to an ``initial``
rule of modifiers that last the encounter, the way the D35E converter
handles feats. Sheets embed the compiled rule:

    rule, receipt = compile_entry("utterance", "Defensive Edge", level=9,
                                  concentration=12, cost={"slot1": 1})
    sheet["abilities"]["Defensive Edge"] = rule
    actor["spells"]["Defensive Edge"] = receipt["casting"]   # roster option
"""

import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__:
    from .prc8_othersystems_lib import catalog, idioms, source, trace, world
else:  # pragma: no cover - direct script use
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from prc8_othersystems_lib import catalog, idioms, source, trace, world

NAME = "prc8_othersystems"
Unsupported = idioms.Unsupported

FAMILIES = ("mystery", "utterance", "soulmeld", "vestige", "invocation")
CODEX_FAMILIES = {"mystery", "utterance", "soulmeld", "vestige"}
PASSIVE = {"soulmeld", "vestige"}
PROVOKES = {
    "mystery": "cast a spell (1 action casting time)",
    "utterance": "use spell-like ability",
    "invocation": "use spell-like ability",
}
# Class constants whose level the traced script may read, by system, set to
# the explicit caster level (a vestige script asks for binder levels).
SYSTEM_CLASSES = {
    "vestige": ("CLASS_TYPE_BINDER",),
    "soulmeld": ("CLASS_TYPE_INCARNATE",),
}
SAMPLE = dict(level=10, dc=17, attack=8, essentia=1, cost={"slot1": 1}, concentration=12)
NO_ENTRY = "source: no PRC8 entry of this name"


def _check_cost(cost):
    if not isinstance(cost, dict) or not cost or any(
        type(n) is not int or n < 1 for n in cost.values()
    ):
        raise ValueError("explicit positive use cost required")


def _meta(family, variant, *, level, dc, attack, essentia):
    spell = variant["spell"] or {}
    target_type = spell.get("TargetType") or "0"
    try:
        bits = int(target_type, 16) if target_type.lower().startswith("0x") else int(target_type)
    except ValueError:
        bits = 0
    passive = family in PASSIVE
    w = world.World(
        system=family, spell_id=variant["spell_id"], level=level, dc=dc, essentia=essentia,
        self_cast=passive,
        class_levels={c: level for c in SYSTEM_CLASSES.get(family, ())},
        own_feats=variant.get("own_feats", ()),
        # A vestige is bound with a successful binding check (a good pact).
        locals_={"PactQuality": 1} if family == "vestige" else None,
    )
    w.hostile = spell.get("HostileSetting") == "1"
    return w, dict(
        world=w, spell=spell, level=level, attack=attack,
        hostile=spell.get("HostileSetting") == "1",
        self_target=bool(bits & 1),
        passive=passive,
        group="prc8." + family + "." + catalog.norm(variant["label"] or "").replace(" ", "_"),
    )


def trace_variant(family, variant, *, level, dc=None, essentia=0):
    w, _ = _meta(family, variant, level=level, dc=dc, attack=None, essentia=essentia)
    machine = trace.Machine(variant["script"], w, world.handlers(w))
    return machine.run()


def _entry(family, name):
    entry = catalog.lookup(family, name)
    if entry is None:
        raise KeyError(f"no PRC8 {family} named {name}")
    return entry


def compile_variant(family, variant, *, level, dc=None, attack=None, cost=None, essentia=0,
                    concentration=None, name=None):
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(essentia) is not int or essentia < 0:
        raise ValueError("invalid essentia")
    passive = family in PASSIVE
    if not passive:
        _check_cost(cost)
        if type(concentration) is not int:
            raise ValueError("explicit Concentration bonus required")
    w, meta = _meta(family, variant, level=level, dc=dc, attack=attack, essentia=essentia)
    t = trace.Machine(variant["script"], w, world.handlers(w)).run()
    effects, deliveries = idioms.compile_applications(t, meta)
    uses_attack = any(e["op"] == "profile" for e in effects)
    uses_save = any("save" in e for e in effects)
    if uses_attack and type(attack) is not int:
        raise ValueError("explicit touch attack bonus required")
    if uses_save and type(dc) is not int:
        raise ValueError("saving throw requires an explicit save DC")
    if passive:
        rule = dict(time="initial", effects=effects)
        scope = "modifiers while the " + family + " is bound (the encounter)"
    else:
        rule = dict(time="main", manual=True, cost=dict(cost), provokes=PROVOKES[family])
        if family == "utterance" or "v" in ((variant["spell"] or {}).get("VS") or ""):
            rule["verbal"] = True
        if deliveries & {"single", "area"}:
            rule["needs_sight"] = True
        rule["effects"] = effects
        if uses_attack:
            scope = "single enemy touch attack"
        elif "area" in deliveries:
            scope = "area around an aim point"
        elif "single" in deliveries:
            scope = "single visible enemy in range"
        elif any(e.get("target") == "other" for e in effects):
            scope = "single enemy"
        else:
            scope = "caster (the spell's own target, which may be the caster)"
    receipt = dict(
        name=name or variant["label"],
        family=family,
        variant=variant["label"],
        level=level,
        essentia=essentia,
        source=f"vendor/prc8/{variant['script']}@{source.commit()[:12]}",
        sha256=source.digest(variant["script"]),
        activation="passive" if passive else "active",
        scope=scope,
    )
    if not passive:
        # Concentration record the roster needs for a provoking use (the same
        # record D35E spells carry): the entry's level in its class table.
        receipt["casting"] = dict(level=variant.get("entry_level") or 0,
                                  concentration=concentration)
    return rule, receipt


def compile_entry(family, name, *, level, dc=None, attack=None, cost=None, essentia=0,
                  concentration=None, variant=None):
    """(rule, receipt) for one entry. ``variant`` picks a sub-radial by
    index or label (an utterance's reverse form, Flesh Fails: Dexterity);
    the first variant is the default."""
    entry = _entry(family, name)
    variants = entry["variants"]
    if not variants:
        raise Unsupported("source: no PRC8 script for this entry")
    if variant is None:
        chosen = variants[0]
    elif isinstance(variant, int):
        chosen = variants[variant]
    else:
        matches = [v for v in variants if v["label"] == variant]
        if not matches:
            raise KeyError(f"no variant {variant} of {name}")
        chosen = matches[0]
    return compile_variant(family, chosen, level=level, dc=dc, attack=attack, cost=cost,
                           essentia=essentia, concentration=concentration, name=entry["name"])


def all_gaps(family, variant, **params):
    """Every gap tag of one variant at the given parameters (empty when it
    converts), not just the first."""
    params = dict(SAMPLE, **params)
    w, meta = _meta(family, variant, level=params["level"], dc=params["dc"],
                    attack=params["attack"], essentia=params["essentia"])
    t = trace.Machine(variant["script"], w, world.handlers(w)).run()
    tags = []
    idioms.compile_applications(t, meta, collect=tags)
    return sorted(set(tags))


def _validate(rule):
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from abilities import validate_effect

    for e in rule["effects"]:
        validate_effect(e, {"slot1": {"max": 3}})


def _result(family, entry, variant):
    try:
        rule, receipt = compile_variant(family, variant, name=entry["name"], **SAMPLE)
        _validate(rule)
    except Unsupported as exc:
        return dict(status="unsupported", tag=exc.tag, detail=exc.detail)
    except ValueError as exc:
        return dict(status="unsupported", tag="engine validation", detail=str(exc))
    return dict(status="converted", rule=rule, receipt=receipt)


@lru_cache(maxsize=None)
def convert(family):
    """Every catalog entry of a family: converted (with the sample-parameter
    rule of each variant that compiles) or the first gap of its default."""
    out = []
    for key, entry in sorted(catalog.entries(family).items()):
        item = dict(name=entry["name"], family=family, key=key)
        if not entry["variants"]:
            item.update(status="unsupported", tag="source: no PRC8 script for this entry",
                        detail="")
            out.append(item)
            continue
        results = []
        for variant in entry["variants"]:
            r = _result(family, entry, variant)
            r["variant"] = variant["label"]
            results.append(r)
        good = [r for r in results if r["status"] == "converted"]
        if good:
            item.update(status="converted", variants=good,
                        params=dict(SAMPLE, variant=good[0]["variant"]),
                        rule=good[0]["rule"], receipt=good[0]["receipt"],
                        refused=[dict(variant=r["variant"], tag=r["tag"])
                                 for r in results if r["status"] != "converted"])
        else:
            item.update(status="unsupported", tag=results[0]["tag"],
                        detail=results[0]["detail"])
        out.append(item)
    return tuple(out)


@lru_cache(maxsize=None)
def _by_key(family):
    return {x["key"]: x for x in convert(family)}


def _codex_item(edition, family, name):
    if edition != "35" or family not in CODEX_FAMILIES:
        return None
    entry = catalog.lookup(family, name)
    if entry is None:
        return dict(status="unsupported", tag=NO_ENTRY, detail="")
    return _by_key(family)[catalog.norm(entry["name"])]


def _d35e_covers(family, book, name):
    try:
        root = Path(__file__).resolve().parents[1]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        import d35e_import

        return d35e_import.codex_converted(family, book, name)
    except Exception:
        return False


def codex_converted(edition, family, book, name):
    item = _codex_item(edition, family, name)
    if item is None or item["status"] != "converted":
        return False
    return not _d35e_covers(family, book, name)


def codex_gap(edition, family, book, name):
    item = _codex_item(edition, family, name)
    if item is None or item["status"] == "converted":
        return None
    return item["tag"]


def summary():
    rows = {}
    tags = Counter()
    for family in FAMILIES:
        results = convert(family)
        c = Counter(x["status"] for x in results)
        rows[family] = dict(entries=len(results), converted=c["converted"])
        for x in results:
            if x["status"] != "converted":
                tags[x["tag"]] += 1
    return rows, tags


def codex_rows():
    """(family, book, name) of every 3.5 Codex row in this converter's families."""
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from scripts import rule_sources

    return [(r["fam"], r.get("book"), r["name"]) for r in rule_sources.registry()
            if rule_sources.edition(r["sys"]) == "35" and r["fam"] in CODEX_FAMILIES]


def _fewest_gaps(family, entry):
    best = None
    for variant in entry["variants"]:
        gaps = all_gaps(family, variant)
        if best is None or len(gaps) < len(best):
            best = gaps
    return best or []


def _ranked(counter):
    ranked = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    lines = [f"| {tag} | {n} |" for tag, n in ranked if n >= 2]
    rest = [n for _, n in ranked if n < 2]
    if rest:
        lines.append(f"| other ({len(rest)} reasons, one row each) | {sum(rest)} |")
    return lines


def markdown(rows=None):
    """The generated tables in migration/IMPORT_prc8_othersystems.md."""
    rows = codex_rows() if rows is None else rows
    by_family = {f: Counter() for f in sorted(CODEX_FAMILIES)}
    first, sole = Counter(), Counter()
    for family, book, name in rows:
        c = by_family[family]
        c["rows"] += 1
        if codex_converted("35", family, book, name):
            c["converted"] += 1
            continue
        first[codex_gap("35", family, book, name)] += 1
        entry = catalog.lookup(family, name)
        if entry and entry["variants"]:
            gaps = _fewest_gaps(family, entry)
            if len(gaps) == 1:
                sole[gaps[0]] += 1
    out = ["| Codex family | Rows | Executable before | Executable now | PRC8 entries | "
           "PRC8 entries converted |", "|---|---:|---:|---:|---:|---:|"]
    for family, c in by_family.items():
        results = convert(family)
        out.append(f"| {family} | {c['rows']} | 0 | {c['converted']} | {len(results)} | "
                   f"{sum(x['status'] == 'converted' for x in results)} |")
    inv = convert("invocation")
    out.append(f"| (invocations, no Codex rows) | 0 | 0 | 0 | {len(inv)} | "
               f"{sum(x['status'] == 'converted' for x in inv)} |")
    out += ["", "First gap of each Codex row that does not convert:", "",
            "| Gap | Rows |", "|---|---:|"]
    out += _ranked(first)
    out += ["", "Rows whose only gap is this one (adding it would make them executable):",
            "", "| Sole gap | Rows |", "|---|---:|"]
    out += _ranked(sole)
    return "\n".join(out)


if __name__ == "__main__":
    if "--markdown" in sys.argv:
        print(markdown())
    else:
        rows, tags = summary()
        print(json.dumps(dict(families=rows, gaps=tags.most_common(25)), indent=2))
