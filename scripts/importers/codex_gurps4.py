"""GURPS 4e Codex rows the GCS importer leaves out, made executable.

Source: the owner's private full-text Codex build (engine_data.json, read with
scripts/rule_sources.py). Its text is never committed. This converter loads
the committed tables in scripts/importers/data/codex_gurps4/, which hold
engine rules and fight cards plus the sha256 of each row's full text as the
receipt (see codex_gurps4_lib/__init__.py):

* creatures (gurps_creature): every statblock is parsed by one deterministic
  parser (codex_gurps4_lib/statblock.py) into a fight card - HP, Dodge, Parry,
  DR and one attack profile per attack line, d20 values from the gcs_gurps
  labelled fixture. Each fights under ``<slug>-g4``::

      python fight.py troll-g4 vs dog-g4
      python scripts/importers/codex_gurps4.py fight bronze-spider-g4 vs hydras-g4

* prose rows (gurps_spell, gurps_trait, gurps_gear, gurps_technique,
  gurps_skill): hand translations (codex_gurps4_lib/translations.py) into
  rule templates with explicit parameters, e.g. a spell's skill ``level`` and
  ``energy``. A row counts as converted only when its rule, compiled at its
  sample parameters, validates in scripts/abilities.py.

Every other row of the six families carries a named gap (gaps.json). Rows the
GCS converter (gcs_gurps.py) already makes executable stay with it: this
module returns False for them.

With the export at hand, ``--verify EXPORT`` checks every committed receipt
against the export's text, and codex_gurps4_lib/build.py regenerates the
tables. Without it the committed tables are used as they are.

    python scripts/importers/codex_gurps4.py              # summary JSON
    python scripts/importers/codex_gurps4.py --markdown   # tables for the doc
    python scripts/importers/codex_gurps4.py --verify I:/.../engine_data.json
"""

import argparse
import copy
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__ in (None, ""):
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                    str(Path(__file__).resolve().parents[1])]
    __package__ = "scripts.importers"

from . import gcs_gurps
from .codex_gurps4_lib import (EDITION, FAMILIES, Unsupported, creatures_table, derived,
                               expand, gaps_table, key, rules_table, text_digest)

NAME = "codex_gurps4"
FIXTURE_LABEL = gcs_gurps.FIXTURE_LABEL


def _scripts(name):
    return gcs_gurps._scripts(name)


# ---------------------------------------------------------------------------
# Prose rules
# ---------------------------------------------------------------------------


def compile_item(item, params):
    """The rule of one table entry at the given parameters."""
    missing = [p for p in item["params"] if p not in params]
    if missing:
        raise ValueError("missing parameter " + ", ".join(missing))
    unexpected = set(params) - set(item["params"])
    if unexpected:
        raise ValueError("unexpected parameter " + ", ".join(sorted(unexpected)))
    for p, v in params.items():
        if type(v) is not int:
            raise ValueError(f"parameter {p} must be an integer")
    env = derived(params)
    for name, (lo, hi) in item.get("limits", {}).items():
        lo = expand("{" + lo + "}", env) if isinstance(lo, str) else lo
        hi = expand("{" + hi + "}", env) if isinstance(hi, str) else hi
        if not lo <= env[name] <= hi:
            raise ValueError(f"{name} {env[name]} outside {lo}..{hi}")
    rule = expand(copy.deepcopy(item["rule"]), env)
    validate(rule)
    return rule


def validate(rule):
    """Validate a compiled rule with scripts/abilities.py: every effect, and
    the window constraints compile_card applies to it."""
    abilities = _scripts("abilities")
    if rule.get("time") not in abilities.TIMES:
        raise ValueError("invalid window")
    for e in rule["effects"]:
        abilities.validate_effect(e, set())
    if "seconds" in rule:
        abilities.validate_seconds(rule)
    if rule["time"] == "before":
        if not abilities.blocking_rule(rule["effects"]):
            raise ValueError("a before rule here is a blocking spell")
    if type(rule.get("fatigue", 0)) is not int or rule.get("fatigue", 0) < 0:
        raise ValueError("fatigue must be a non-negative integer")
    if rule["time"] == "initial":
        for e in rule["effects"]:
            if not (e.get("op") == "mod" and type(e.get("value")) is int
                    and e.get("until") in ("end", "encounter")
                    and not set(e) - {"op", "stat", "value", "until", "turns", "group"}):
                raise ValueError("initial effects require fixed self modifiers")


@lru_cache(maxsize=1)
def _by_name():
    out = {}
    for k, item in rules_table().items():
        out.setdefault((item["family"], item["name"].casefold()), []).append(k)
    return out


def find(family, name, book=None):
    """(table key, entry) for a translated row; the Codex book picks among
    same-named rows."""
    keys = _by_name().get((family, name.casefold()), [])
    if book is not None:
        keys = [k for k in keys if rules_table()[k]["book"] == book] or keys
    if not keys:
        raise KeyError(f"no translated {family} {name}")
    return keys[0], rules_table()[keys[0]]


def compile_entry(family, name, *, book=None, **params):
    """({label: rule}, receipt) for one translated row at the given parameters."""
    k, item = find(family, name, book)
    rule = compile_item(item, params)
    receipt = dict(source="Codex export " + k, sha256=item["sha256"], name=item["name"],
                   converter=NAME, params=dict(params), omitted=list(item["omitted"]))
    return {item["name"]: rule}, receipt


def compile_spell(name, **params):
    return compile_entry("gurps_spell", name, **params)


def compile_trait(name, **params):
    return compile_entry("gurps_trait", name, **params)


def compile_gear(name, **params):
    return compile_entry("gurps_gear", name, **params)


def compile_skill(name, **params):
    return compile_entry("gurps_skill", name, **params)


def compile_technique(name, **params):
    return compile_entry("gurps_technique", name, **params)


# ---------------------------------------------------------------------------
# Creatures
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: table key} for every converted statblock."""
    return {item["fighter"]: k for k, item in sorted(creatures_table().items())}


def creature_card(fighter):
    """The fight card of a fighter name from creature_names()."""
    k = creature_names().get(fighter)
    if k is None:
        raise KeyError("no GURPS 4e Codex creature " + fighter)
    card = copy.deepcopy(creatures_table()[k]["card"])
    card["source"] += " sha256 " + creatures_table()[k]["sha256"]
    return card


def creature_report(fighter, *, reviewed=False):
    """Compile a creature card the way characters.compile_files compiles a sheet."""
    import tempfile
    characters = _scripts("characters")
    card = creature_card(fighter)
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "codex-g4-creature.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a fighter name, or None.
    fight.py calls this next to its other creature lookups."""
    if name not in creature_names():
        return None
    report = creature_report(name, reviewed=True)
    notes = [FIXTURE_LABEL] + ["left out: " + x for x in report["card"].get("omitted", [])]
    return report, {}, notes


# ---------------------------------------------------------------------------
# Codex rows
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _gcs_converted(family, book, name):
    return gcs_gurps.codex_converted(EDITION, family, book, name)


@lru_cache(maxsize=None)
def _result(family, book, name):
    k = key(family, book, name)
    if k in creatures_table():
        return dict(status="converted", kind="creature")
    item = rules_table().get(k)
    if item is not None:
        try:
            compile_item(item, item["sample"])
        except (ValueError, KeyError, TypeError) as exc:
            return dict(status="unsupported", tag="rule does not validate: " + str(exc))
        return dict(status="converted", kind=family)
    gap = gaps_table().get(k)
    return dict(status="unsupported", tag=gap) if gap else None


def codex_converted(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return False
    if _gcs_converted(family, book, name):
        return False
    result = _result(family, book, name)
    return bool(result) and result["status"] == "converted"


def codex_gap(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return None
    if _gcs_converted(family, book, name):
        return None
    result = _result(family, book, name)
    return None if result is None or result["status"] == "converted" else result["tag"]


def convert_codex():
    """[dict(family, book, name, status, tag?)] for every row in the tables."""
    out = []
    for table in (creatures_table(), rules_table(), gaps_table()):
        for k in table:
            family, book, name = k.split("|", 2)
            result = _result(family, book or None, name) or {}
            out.append(dict(family=family, book=book, name=name, **result))
    return out


def verify(export):
    """[(table key, problem)] for every receipt the export does not match."""
    rule_sources = _scripts("rule_sources")
    text = {}
    for row in rule_sources.exported(export):
        if row["fam"] in FAMILIES and rule_sources.edition(row["sys"]) == EDITION:
            text[key(row["fam"], row.get("book"), row["name"])] = row.get("full")
    problems = []
    for table in (creatures_table(), rules_table()):
        for k, item in table.items():
            if k not in text:
                problems.append((k, "row missing from the export"))
            elif text_digest(text[k]) != item["sha256"]:
                problems.append((k, "full text changed since translation"))
    return problems


def summary(results=None):
    results = convert_codex() if results is None else results
    counts = {}
    for r in results:
        counts.setdefault(r["family"], Counter())[r["status"]] += 1
    gaps = Counter(r["tag"] for r in results if r["status"] != "converted")
    return counts, gaps


def markdown(results=None):
    counts, gaps = summary(results)
    lines = ["| Codex family | Rows here | Converted |", "|---|---:|---:|"]
    for family in FAMILIES:
        c = counts.get(family, Counter())
        lines.append(f"| {family} | {sum(c.values())} | {c['converted']} |")
    lines += ["", "| Gap | Rows |", "|---|---:|"]
    for tag, n in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {tag} | {n} |")
    return "\n".join(lines)


def fight_main(argv):
    """python scripts/importers/codex_gurps4.py fight A vs B [--seed N]"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import fight
    return fight.main(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["fight"]:
        return fight_main(argv[1:])
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--markdown", action="store_true")
    p.add_argument("--verify", type=Path, help="the private Codex export")
    args = p.parse_args(argv)
    if args.verify:
        problems = verify(args.verify)
        for k, why in problems:
            print(f"{k}: {why}")
        print(f"{len(problems)} receipt problems")
        return 1 if problems else 0
    if args.markdown:
        print(markdown())
        return 0
    counts, gaps = summary()
    print(json.dumps(dict(counts={k: dict(v) for k, v in counts.items()},
                          gaps=dict(gaps.most_common(25)),
                          creatures=len(creature_names())), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
