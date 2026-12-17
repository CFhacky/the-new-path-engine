"""GURPS Codex rows whose text was recovered, converted to engine rules.

Scope: only the rows of gurps3e_item, gurps3e_spell and gurps_creature that
had no full text in the owner's Codex export and got it from the sourcebook
recovery (``"text_source": "recovered"`` in the private engine_data.json).
Rows that already had text are left to the other converters.

Source: the owner's private Codex export, read at build time only. Its text is
never committed. The committed table (data/recovered_gurps.json) holds, per
row, the sha256 of the recovered text and either the numbers the engine needs
or a named gap; see recovered_gurps_lib for the idioms that produce them:

* creatures (GURPS 4e): HP, Dodge, DR and attacks become a fight card in the
  hybrid GURPS shape of gcs_gurps.creature_card. Natural weapons take their
  damage from the vendored GCS Basic Set trait records (gcs_gurps.compile_trait
  at the creature's ST); innate attacks roll their stated dice at the default
  innate range. d20 values come from the labelled gcs_gurps.FIXTURE.
  Fighters are named ``<slug>-rec``.
* spells (GURPS 3e): missile and jet spells become a ``native_check`` against
  the spell skill whose success fires a profile of the stated dice per energy
  point, paying the energy as fatigue (the gcs_gurps.compile_spell shape).
* items (GURPS 3e): an item converts only when all its component spells are
  converted recovered spells.

    python scripts/importers/recovered_gurps.py                 # counts, gaps
    python scripts/importers/recovered_gurps.py --build EXPORT  # rebuild table
    python scripts/importers/recovered_gurps.py --verify EXPORT # check receipts
"""

import argparse
import copy
import hashlib
import json
import os
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import gcs_gurps
    from . import recovered_gurps_lib as lib
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
    import gcs_gurps
    import recovered_gurps_lib as lib

NAME = "recovered_gurps"
# Codex family -> (rule_sources edition label, kind).
FAMILIES = {"gurps3e_item": ("gurps 3e", "item"), "gurps3e_spell": ("gurps 3e", "spell"),
            "gurps_creature": ("gurps4", "creature")}
TABLE = Path(__file__).resolve().parent / "data" / "recovered_gurps.json"
REPO = Path(__file__).resolve().parents[2]
Unsupported = lib.Unsupported
FIXTURE = gcs_gurps.FIXTURE
FIXTURE_LABEL = gcs_gurps.FIXTURE_LABEL
SAMPLE = dict(level=12, attack=5)


def default_export():
    """The private export: CODEX_EXPORT, else private/codex-build/ beside the repo."""
    env = os.environ.get("CODEX_EXPORT")
    if env:
        return Path(env)
    return REPO.parent / "private" / "codex-build" / "engine_data.json"


def key(family, book, name):
    return f"{family}|{book}|{name}"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


# ---------------------------------------------------------------------------
# Table: built from the export, committed without text
# ---------------------------------------------------------------------------


def recovered_rows(export):
    rule_sources = gcs_gurps._scripts("rule_sources")
    return [r for r in rule_sources.exported(export)
            if r.get("fam") in FAMILIES and r.get("text_source") == "recovered" and r.get("full")]


def build(export):
    """{key: entry} for every recovered row of the three families."""
    rows = recovered_rows(export)
    table = {}

    def entry(row, fn, *args):
        e = dict(sha256=digest(row["full"]), page=str(row.get("page") or ""))
        try:
            e["spec"] = fn(row, *args)
        except Unsupported as exc:
            e["gap"] = exc.tag
            if exc.detail:
                e["detail"] = exc.detail
        return e

    for row in rows:
        kind = FAMILIES[row["fam"]][1]
        if kind == "creature":
            table[key(row["fam"], row["book"], row["name"])] = entry(row, lib.creature)
        elif kind == "spell":
            table[key(row["fam"], row["book"], row["name"])] = entry(row, lib.spell)
    spells = {k.split("|", 2)[2] for k, e in table.items()
              if k.startswith("gurps3e_spell|") and "spec" in e}
    for row in rows:
        if FAMILIES[row["fam"]][1] == "item":
            table[key(row["fam"], row["book"], row["name"])] = entry(row, lib.item, spells)
    # Every committed entry must compile, or carry the compile error as its gap.
    for k, e in table.items():
        if "spec" in e:
            try:
                _compile(k, e, table)
            except (Unsupported, KeyError, ValueError) as exc:
                e.pop("spec")
                e["gap"] = getattr(exc, "tag", "compile refused")
                e["detail"] = getattr(exc, "detail", None) or str(exc)
    return dict(sorted(table.items()))


@lru_cache(maxsize=1)
def table():
    return json.loads(TABLE.read_text(encoding="utf8"))


def verify(export):
    """Problems between the committed table and the export (empty when equal)."""
    problems = []
    fresh = build(export)
    committed = table()
    for k in sorted(set(fresh) | set(committed)):
        if fresh.get(k) != committed.get(k):
            problems.append(k)
    return problems


# ---------------------------------------------------------------------------
# Compile
# ---------------------------------------------------------------------------


def _validate(rules):
    validate_effect = gcs_gurps._scripts("abilities").validate_effect
    for rule in rules.values():
        for e in rule["effects"]:
            validate_effect(e, set())


def spell_rules(name, spec, *, level, energy, attack):
    """{name: rule}: a check against the spell skill firing the profile."""
    lo, hi = spec["energy"]
    if type(level) is not int or type(energy) is not int or not lo <= energy <= hi:
        raise ValueError(f"level and energy {lo}-{hi} required")
    n, adds = spec["dice"] * energy, spec["adds"] * energy
    if n > 99:
        raise Unsupported("more than 99 damage dice")
    profile = dict(op="profile", accuracy=attack, dice=f"{n}d6", bonus=adds, ranged=True,
                   max_range=spec["max_range"] if spec["kind"] == "missile" else 3 * n)
    if spec["damage_kind"]:
        profile["damage_kind"] = spec["damage_kind"]
    rule = dict(time="main", manual=True, fatigue=energy,
                effects=[dict(op="native_check", skill=level, effects=[profile])])
    rules = {name: rule}
    _validate(rules)
    return rules


def spell_omitted(spec):
    out = []
    if spec["damage_kind"] is None:
        out.append(f"GURPS wounding modifier for {spec['damage_word']} (the hybrid engine applies none)")
    if spec["kind"] == "missile":
        out.append("SS, Acc and 1/2D range")
        if spec["cast"] != "1 second":
            out.append("missile charged and thrown in one main action")
    else:
        out += ["jet maintained on later turns", "DX-4 / Magic Jet to-hit roll (sheet accuracy used)"]
    return out


def creature_card(name, book, *, fused=None):
    """(card, omitted) for a recovered creature row: GCS-shaped fight card."""
    fused = dict(FIXTURE) if fused is None else fused
    if not isinstance(fused, dict) or set(fused) != set(FIXTURE):
        raise ValueError("explicit fused d20 values required: " + ", ".join(sorted(FIXTURE)))
    k = key("gurps_creature", book, name)
    e = table().get(k)
    if not e or "spec" not in e:
        raise KeyError(k)
    return _card(k, e, fused)


def _card(k, e, fused):
    spec = e["spec"]
    family, book, name = k.split("|", 2)
    abilities, omitted, best = {}, list(spec["omitted"]), None
    for a in spec["attacks"]:
        acc = gcs_gurps.martial_band(a["skill"]) if fused["accuracy"] == "martial_band" \
            else int(fused["accuracy"])
        if "trait" in a:
            path, _ = gcs_gurps.find("trait", a["trait"], "Basic Set")
            if not path.startswith("Library/Basic Set/"):
                raise Unsupported("source: natural weapon not in the GCS Basic Set", a["trait"])
            rules, rec = gcs_gurps.compile_trait(a["trait"], st=spec["st"] + spec["striking_st"],
                                                 attack=acc, book="Basic Set")
            (label, rule), = rules.items()
            effect = rule["effects"][0]
            omitted += [f"{label}: {n}" for n in rec["omitted"]]
        else:
            effect = dict(op="profile", accuracy=acc, dice=f"{a['dice']}d6", bonus=a["adds"],
                          ranged=True, max_range=lib.INNATE_RANGE_FT)
            kind = lib.INNATE[a["innate"]]
            if kind:
                effect["damage_kind"] = kind
            label = a["innate"].title() + " Attack"
            omitted.append(f"{label}: half-damage range 10 yards")
        while label in abilities:
            label += " (again)"
        abilities[label] = dict(time="main", effects=[effect])
        if best is None or a["skill"] > best[0]:
            best = (a["skill"], label, effect)
    if spec["extra_attack"] and not best[2].get("ranged"):
        effect = dict(best[2], offsets=[0] * (spec["extra_attack"] + 1))
        abilities = {best[1] + f" (Extra Attack {spec['extra_attack']})":
                     dict(time="main", effects=[effect]), **abilities}
    _validate(abilities)
    card = {
        "name": name,
        "system": "35",
        "status": "Codex recovered-text conversion (GURPS 4e)",
        "source": f"Codex {book} p.{e['page']} sha256 {e['sha256']}",
        "scope": "HP, Dodge, DR and attacks from the stat block; natural-weapon damage from the "
        "GCS Basic Set records; d20 values supplied by the caller; everything else is listed "
        "under omitted.",
        "reviewed": False,
        "hp": spec["hp"],
        "ac": int(fused["ac"]),
        "touch": int(fused["touch"]),
        "dr": spec["dr"],
        "sr": 0,
        "defense": spec["dodge"],
        "dodge": spec["dodge"],
        "initiative": int(fused["initiative"]),
        "bab": max(r["effects"][0]["accuracy"] for r in abilities.values()),
        "saves": {kk: int(v) for kk, v in fused["saves"].items()},
        "abilities": abilities,
        "omitted": omitted,
        "notes": [f"GURPS ST {spec['st']}, DX {spec['dx']}, IQ {spec['iq']}, HT {spec['ht']}; "
                  f"HP from {spec['hp_from']}; Dodge from {spec['dodge_from']}",
                  "no parry derived: hybrid defense set to the Dodge"],
        "native_attributes": {k: spec[k] for k in ("st", "dx", "iq", "ht") if type(spec.get(k)) is int},
    }
    return gcs_gurps.d20(card), omitted


def _compile(k, e, entries=None):
    family, book, name = k.split("|", 2)
    kind = FAMILIES[family][1]
    spec = e["spec"]
    if kind == "creature":
        card, _ = _card(k, e, dict(FIXTURE))
        return card["abilities"]
    if kind == "spell":
        return spell_rules(name, spec, level=SAMPLE["level"], energy=spec["energy"][0],
                           attack=SAMPLE["attack"])
    rules = {}
    for s in spec["casts"]:
        se = table_entry("gurps3e_spell", s, entries)
        rules.update(spell_rules(f"{name}: {s}", se["spec"], level=SAMPLE["level"],
                                 energy=se["spec"]["energy"][0], attack=SAMPLE["attack"]))
    return rules


def table_entry(family, name, entries=None):
    for k, e in (table() if entries is None else entries).items():
        if k.startswith(family + "|") and k.split("|", 2)[2] == name and "spec" in e:
            return e
    raise KeyError(name)


# ---------------------------------------------------------------------------
# Codex rows
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _result(family, book, name):
    k = key(family, book, name)
    e = table().get(k)
    if e is None:
        return None
    kind = FAMILIES[family][1]
    if "gap" in e:
        return dict(status="unsupported", kind=kind, name=name, book=book, tag=e["gap"],
                    detail=e.get("detail"))
    try:
        rules = _compile(k, e)
    except (Unsupported, KeyError, ValueError) as exc:
        return dict(status="unsupported", kind=kind, name=name, book=book,
                    tag=getattr(exc, "tag", "compile refused"), detail=str(exc))
    params = dict(fused="FIXTURE") if kind == "creature" else dict(SAMPLE)
    return dict(status="converted", kind=kind, name=name, book=book, params=params, rules=rules)


def codex_converted(edition, family, book, name):
    if family not in FAMILIES or edition != FAMILIES[family][0]:
        return False
    result = _result(family, book, name)
    return bool(result) and result["status"] == "converted"


def codex_gap(edition, family, book, name):
    if family not in FAMILIES or edition != FAMILIES[family][0]:
        return None
    result = _result(family, book, name)
    return None if result is None or result["status"] == "converted" else result["tag"]


def convert_codex():
    out = []
    for k in table():
        family, book, name = k.split("|", 2)
        out.append(_result(family, book, name))
    return out


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: (Codex name, book)} for every converted recovered creature."""
    out = {}
    for x in convert_codex():
        if x["kind"] == "creature" and x["status"] == "converted":
            out.setdefault(slug(x["name"]) + "-rec", (x["name"], x["book"]))
    return out


def creature_report(name, book, *, fused=None, reviewed=False):
    import tempfile
    characters = gcs_gurps._scripts("characters")
    card, _ = creature_card(name, book, fused=fused)
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "recovered-gurps-creature.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a ``<slug>-rec`` fighter, or None."""
    found = creature_names().get(name)
    if found is None:
        return None
    report = creature_report(*found, reviewed=True)
    notes = [FIXTURE_LABEL] + ["left out: " + x for x in report["card"].get("omitted", [])]
    return report, {}, notes


def summary(results):
    counts = {}
    for r in results:
        counts.setdefault(r["kind"], Counter())[r["status"]] += 1
    gaps = Counter(r["tag"] for r in results if r["status"] != "converted")
    return counts, gaps


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--build", type=Path, metavar="EXPORT")
    p.add_argument("--verify", type=Path, metavar="EXPORT")
    args = p.parse_args(argv)
    if args.build:
        TABLE.parent.mkdir(parents=True, exist_ok=True)
        TABLE.write_text(json.dumps(build(args.build), indent=1, ensure_ascii=True) + "\n",
                         encoding="utf8")
        table.cache_clear()
    if args.verify:
        problems = verify(args.verify)
        print(json.dumps(dict(problems=problems), indent=2))
        if problems:
            raise SystemExit(1)
        return
    counts, gaps = summary(convert_codex())
    print(json.dumps(dict(counts={k: dict(v) for k, v in counts.items()},
                          gaps=dict(gaps.most_common(30)),
                          creatures=sorted(creature_names())), indent=2))


if __name__ == "__main__":
    main()
