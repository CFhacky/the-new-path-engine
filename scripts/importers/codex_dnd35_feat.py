"""D&D 3.5 Codex feats and epic feats as engine rules, from the owner's Codex.

The rules live in a committed table, scripts/importers/data/codex_dnd35_feat/
rules.json, keyed ``family|book|name``. Each entry carries the sha256 of the
row's full text in the private Codex export (the receipt), the prerequisites
parsed from that text, and either a rule in scripts/abilities.py terms or the
reason the row does not convert. The text itself is never committed.

Feats are sheet opt-in only (they are never bound automatically: a sheet's
totals may already include them). A sheet opts in through:

* ``opt_in(card, name, book=..., **params)``: a copy of the card with the
  compiled rule under ``abilities`` and any pool the feat grants;
* the sheet key ``{"codex_feat": "Weapon Focus", "params": {"weapon": ...}}``
  once scripts/importers/__init__.py lists ``sheet_entry`` in SHEET_KEYS
  (see migration/CODEX_dnd35_feat.md);
* the command line:

      python scripts/importers/codex_dnd35_feat.py fight hobgoblin \\
          "Weapon Focus:weapon=Longsword" vs dire-rat --seed 3

A row other converters already make executable (D35E, PRC8) stays theirs:
``codex_converted`` is false for it. When ``NPE_CODEX_EXPORT`` names the
export, a row whose text no longer matches its receipt does not convert.
"""

from functools import lru_cache
import copy
import hashlib
import json
import os
import re
from pathlib import Path

NAME = "codex_dnd35_feat"
ENERGIES = ("acid", "cold", "electricity", "fire", "sonic")
FOCUS = "psionic_focus"
SCHOOLS = ("abjuration", "conjuration", "divination", "enchantment", "evocation", "illusion",
           "necromancy", "transmutation")
FAMILIES = ("feat", "epic_feat")
SHEET_KEY = "codex_feat"
TABLE = Path(__file__).resolve().parent / "data" / "codex_dnd35_feat" / "rules.json"


class Unsupported(ValueError):
    def __init__(self, tag):
        super().__init__(tag)
        self.tag = tag


def _engine(name):
    import importlib
    import sys

    for key in ("scripts." + name, name):
        if key in sys.modules:
            return sys.modules[key]
    try:
        return importlib.import_module("scripts." + name)
    except ImportError:
        return importlib.import_module(name)


@lru_cache(maxsize=1)
def table():
    return json.loads(TABLE.read_text(encoding="utf8"))


def key(family, book, name):
    return f"{family}|{book}|{name}"


def norm(name):
    text = name.casefold().replace("’", "'")
    return " ".join(re.sub(r"[^a-z0-9']+", " ", text).replace("'", "").split())


# ------------------------------------------------------------------ receipts
@lru_cache(maxsize=1)
def export_digests():
    """{key: sha256} from the export named by NPE_CODEX_EXPORT, or None."""
    path = os.environ.get("NPE_CODEX_EXPORT")
    if not path or not Path(path).is_file():
        return None
    rule_sources = _engine("rule_sources")
    out = {}
    for r in rule_sources.exported(path):
        if r.get("fam") in FAMILIES and r.get("full"):
            out[key(r["fam"], r.get("book"), r["name"])] = hashlib.sha256(
                r["full"].encode("utf-8")).hexdigest()
    return out


def verify(digests):
    """Keys whose committed receipt differs from the given {key: sha256}."""
    return sorted(k for k, v in table().items()
                  if "rule" in v and digests.get(k) not in (None, v["sha256"]))


# ------------------------------------------------------------------ compile
_FORMULA = re.compile(r"[\sa-z_0-9+\-*/(),<>=]*")


def derive(formula, params):
    """Evaluate a derive formula: integers, parameter names, + - * //,
    comparisons and min/max only."""
    if not _FORMULA.fullmatch(formula) or "__" in formula:
        raise ValueError("invalid formula " + formula)
    names = set(re.findall(r"[a-z_][a-z_0-9]*", formula)) - {"min", "max"}
    missing = names - set(params)
    if missing:
        raise KeyError("missing parameter " + ", ".join(sorted(missing)))
    value = eval(formula, {"__builtins__": {}, "min": min, "max": max},  # noqa: S307
                 {n: params[n] for n in names})
    return int(value)


def bound_params(entry, params):
    params = dict(params)
    missing = [p for p in entry.get("params", []) if p not in params]
    if missing:
        raise KeyError("missing parameter " + ", ".join(missing))
    for p in entry.get("params", []):
        if p in ("weapon", "save", "allocation", "energy", "skill", "school"):
            continue
        if type(params[p]) is not int:
            raise ValueError(f"parameter {p} must be an integer")
    if "save" in params and params["save"] not in ("fort", "ref", "will"):
        raise ValueError("save must be fort, ref or will")
    if "skill" in params:
        if params["skill"] not in _engine("abilities").SKILL_NAMES:
            raise ValueError("unknown skill " + str(params["skill"]))
        params["skill_stat"] = "skill." + params["skill"]
    if "energy" in params:
        choices = entry.get("metamagic", {}).get("choices", ENERGIES)
        if params["energy"] not in choices:
            raise ValueError("energy must be one of " + ", ".join(choices))
        params["energy_dc"] = "spell_dc." + params["energy"]
    if "school" in params:
        if params["school"] not in SCHOOLS:
            raise ValueError("school must be one of " + ", ".join(SCHOOLS))
        params["school_dc"] = "spell_dc." + params["school"]
    if "allocation" in params and params["allocation"] not in ("accuracy", "ac"):
        raise ValueError("allocation must be accuracy or ac")
    for name, formula in entry.get("derive", {}).items():
        params[name] = derive(formula, params)
    # Dice whose count scales with a parameter: {name: [count formula, sides]}
    # binds "<count>d<sides>" (Infernal Sorcerer Howl: 1d6 per slot level).
    for name, (count, sides) in entry.get("dice", {}).items():
        n = derive(count, params)
        if n < 1:
            raise ValueError(f"{name}: dice count must be at least 1")
        params[name] = f"{n}d{int(sides)}"
    return params


def pools_for(entry):
    """{pool: {"max", "reset"}} the rule spends: the feat's own and stand-ins
    for the class pools it needs (validation only)."""
    out = {k: dict(max=v["max"], reset=v["reset"]) for k, v in entry.get("pools", {}).items()}
    for k in entry.get("needs", []):
        out.setdefault(k, dict(max=99, reset="day"))
    return out


def validate_rule(rule, pools):
    """The checks scripts/abilities.py applies to a sheet ability, short of a
    whole sheet: fields, window, costs, effects and the initial contract."""
    ab = _engine("abilities")
    unknown = set(rule) - ab.KEYS
    if unknown:
        raise ValueError("unknown ability field " + str(unknown))
    if rule["time"] not in ab.TIMES:
        raise ValueError("invalid window")
    if not rule.get("effects"):
        raise ValueError("empty effects")
    for k, n in rule.get("cost", {}).items():
        if k not in pools:
            raise ValueError("missing pool " + k)
        _engine("sheets").integer(n, 1, pools[k]["max"])
    if rule.get("save_only") and (rule["time"] != "pre_save"
                                   or rule["save_only"] not in ("fort", "ref", "will")):
        raise ValueError("invalid save filter")
    if rule.get("when") == "would_hit" and rule["time"] != "before":
        raise ValueError("would_hit requires before")
    if (rule.get("free") and rule["time"] in ("before", "save", "hurt")
            and not (rule.get("cost") or rule.get("prepared") or rule.get("cooldown"))):
        raise ValueError("free reactive effects need a limit")
    for e in rule["effects"]:
        ab.validate_effect(e, pools)
        if rule["time"] == "initial":
            if set(rule) - {"time", "effects", "source"}:
                raise ValueError("initial effects cannot consume actions or resources")
            if not (e.get("op") == "mod" and not set(e) - {"op", "stat", "value", "until",
                                                           "turns", "group", "bonus"}
                    and type(e.get("value")) is int and e.get("until") in ("end", "encounter")):
                raise ValueError("initial effects require fixed self modifiers")
        if e["op"] in ("substitute", "save_bonus") and rule["time"] != "pre_save":
            raise ValueError("save modifier must precede the roll")
        if e["op"] in ("pass", "reroll") and rule["time"] != "save":
            raise ValueError("save window required")
        if e["op"] in ("replace_ac", "dodge_ac", "cancel", "guard") and rule["time"] != "before":
            raise ValueError("before window required")
    if rule["time"] == "before" and any(e["op"] not in ("replace_ac", "dodge_ac", "cancel",
                                                         "guard") for e in rule["effects"]):
        raise ValueError("before window accepts only AC replacement or cancellation")


def metamagic_entry(entry, params=None):
    """(alteration, slot increase, extra cost) for a metamagic table entry:
    what scripts/metamagic.alter applies to a spell cast with the feat."""
    spec = dict(entry["metamagic"])
    params = bound_params(entry, params or {})
    alteration = dict(op=spec["op"])
    for k in ("value",):
        if k in spec:
            alteration[k] = spec[k]
    for p in entry.get("params", []):
        alteration[p] = params[p]
    return alteration, spec["slots"], dict(spec.get("cost", {}))


def metamagic(name, book=None, **params):
    """The alteration a metamagic feat row makes (importers._metamagic)."""
    k, entry = find(name, book)
    if "metamagic" not in entry:
        raise ValueError(f"{name} is not a metamagic feat")
    return metamagic_entry(entry, params)


# A spell (or power) for each alteration to act on when a metamagic row is
# checked or fought: the Codex 3.5 rows below carry the effect it alters.
SAMPLE_SPELL = {"extend": "spell|SRD 3.5|Haste", "quicken": "spell|Spell Compendium|Acid Breath"}
SAMPLE_DEFAULT = "spell|SRD 3.5|Delayed Blast Fireball"


def sample_spell(op):
    """(rule, receipt) of the Codex spell a metamagic alteration is shown on."""
    from . import codex_dnd35_spell as spells

    k = SAMPLE_SPELL.get(op, SAMPLE_DEFAULT)
    family, book, name = k.split("|", 2)
    return spells.compile_entry(name, book=book, family=family, **spells.sample_params(k))


def check_metamagic(entry):
    alteration, _, cost = metamagic_entry(entry, entry.get("sample", {}))
    rule, receipt = sample_spell(alteration["op"])
    altered, _ = _engine("metamagic").alter(rule, [alteration], spell_level=receipt["spell_level"])
    altered["cost"] = dict(altered["cost"], **cost)
    pools = {k: dict(max=9, reset="day") for k in altered["cost"]}
    validate_rule(altered, pools)
    return altered


def psionic_focus_rule(concentration):
    """Regaining psionic focus (Expanded Psionics Handbook, Concentration):
    a full-round action and a DC 20 Concentration check. The sheet's pool
    "psionic_focus" (max 1) starts full: a manifester begins a fight focused."""
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    return dict(time="main", full_round=True, manual=True, adaptive_use=True,
                effects=[dict(op="check", dc=20, modifier=concentration,
                              effects=[dict(op="restore", pool=FOCUS, value=1)])])


def compile_entry(entry, params=None):
    """(rule, receipt) for a table entry and sheet parameters."""
    if "rule" not in entry and "metamagic" in entry:
        raise Unsupported("metamagic feat: name it under a spell's \"metamagic\" list")
    if "rule" not in entry:
        raise Unsupported(entry.get("gap", "source: no translation"))
    ab = _engine("abilities")
    params = bound_params(entry, params or {})
    rule = ab.bind(copy.deepcopy(entry["rule"]), params)
    validate_rule(rule, pools_for(entry))
    receipt = dict(
        source="Codex export row " + entry["_key"] if "_key" in entry else "Codex export row",
        sha256=entry["sha256"],
        kind=entry["kind"],
        scope=entry.get("scope", "always"),
        params={k: params[k] for k in entry.get("params", [])},
    )
    if entry.get("repair"):
        receipt["repair"] = entry["repair"]
    for k in ("omits", "needs", "prerequisites"):
        if entry.get(k):
            receipt[k] = entry[k]
    return rule, receipt


def entries(name, book=None, family=None):
    """[(key, entry)] whose name matches, optionally narrowed by book/family."""
    want = norm(name)
    out = []
    for k, v in table().items():
        fam, bk, nm = k.split("|", 2)
        if norm(nm) != want or (book and bk != book) or (family and fam != family):
            continue
        out.append((k, dict(v, _key=k)))
    return out


def find(name, book=None, family=None):
    """The converted entry for a feat name. Several books translating the same
    feat identically resolve to the first; differing ones need ``book``."""
    found = entries(name, book, family)
    if not found:
        raise KeyError(f"no Codex feat {name!r}" + (f" in {book}" if book else ""))
    converted = [(k, v) for k, v in found if "rule" in v or "metamagic" in v]
    if not converted:
        raise Unsupported(found[0][1]["gap"])
    rules = {json.dumps([v.get("rule"), v.get("metamagic"), v.get("params"), v.get("derive"), v.get("dice")],
                        sort_keys=True) for _, v in converted}
    if len(rules) > 1:
        raise ValueError(f"{name!r} differs between books; name one of: "
                         + ", ".join(k.split("|")[1] for k, _ in converted))
    return sorted(converted)[0]


def compile_feat(name, book=None, family=None, **params):
    k, entry = find(name, book, family)
    rule, receipt = compile_entry(entry, params)
    receipt["name"] = k.split("|", 2)[2]
    receipt["source"] = "Codex " + k
    return rule, receipt


def sheet_entry(name, params, raw):
    """SHEET_KEYS hook: ``{"codex_feat": name, "book": ..., "params": {...}}``."""
    rule, receipt = compile_feat(name, raw.get("book"), raw.get("family"), **params)
    rule = dict(rule, source=f"{receipt['source']} {receipt['sha256'][:16]}")
    return rule, receipt, None


# ------------------------------------------------------------------ prerequisites
def check_prerequisites(name, card, feats=(), book=None):
    """Prerequisite checks for a feat against a sheet card (pass/fail/review
    rows, as qualification.feat_audit and prc8_feats produce)."""
    _, entry = (find(name, book) if any("rule" in v for _, v in entries(name, book))
                else entries(name, book)[0])
    prereq = dict(entry.get("prerequisites") or {})
    review = prereq.pop("review", 0)
    from . import prc8_feats

    checks = prc8_feats.check_prerequisites(prereq, card, feats)
    if review:
        checks.append(dict(requirement=f"{review} prerequisite item(s) need reading",
                           status="review"))
    return checks


# ------------------------------------------------------------------ sheets
def _attacks(card):
    return [label for label, a in card.get("abilities", {}).items()
            if isinstance(a, dict) and a.get("time") == "main"
            and any(e.get("op") == "profile" for e in a.get("effects", []))]


def opt_in(card, name, *, book=None, family=None, label=None, **params):
    """A copy of a sheet card that uses a converted feat."""
    k, entry = find(name, book, family)
    rule, receipt = compile_entry(entry, params)
    if entry.get("scope") == "weapon":
        weapon = norm(params["weapon"])
        others = [a for a in _attacks(card) if weapon not in norm(a)]
        if others:
            raise ValueError(f"{receipt['kind']} {name} applies to the chosen weapon only; "
                             "this sheet also attacks with " + ", ".join(others))
    card = copy.deepcopy(card)
    pools = card.setdefault("pools", {})
    for pool in entry.get("needs", []):
        if pool not in pools:
            raise ValueError(f"{name} spends {pool}: add that pool to the sheet first")
    for pool, spec in entry.get("pools", {}).items():
        if pool in pools and spec.get("shared"):
            pools[pool]["max"] += spec["max"]
            pools[pool]["current"] = pools[pool]["max"]
        else:
            pools[pool] = dict(max=spec["max"], reset=spec["reset"])
    if not pools:
        del card["pools"]
    nm = k.split("|", 2)[2]
    rule = dict(rule, source=f"Codex {k} {entry['sha256'][:16]}")
    ability = label or "Codex " + nm
    if rule["time"] == "main":
        # A standard-action feat (Infernal Sorcerer Howl) goes first in the
        # sheet's order, so it is used while its pool lasts, then the attacks.
        card["abilities"] = {ability: rule, **card.get("abilities", {})}
        if "policy" in card:
            card["policy"] = [ability, *(p for p in card["policy"] if p != ability)]
    else:
        card.setdefault("abilities", {})[ability] = rule
    return card


# ------------------------------------------------------------------ Codex rows
def _covered_elsewhere(edition, family, book, name):
    if _engine("d35e_import").codex_converted(family, book, name):
        return True
    from . import converters

    for module in converters():
        if getattr(module, "SECONDARY", False):
            continue  # non-combat records convert only what no fight converter does
        if module.NAME != NAME and module.codex_converted(edition, family, book, name):
            return True
    return False


@lru_cache(maxsize=None)
def _result(family, book, name):
    entry = table().get(key(family, book, name))
    if entry is None:
        return dict(status="unmatched")
    if "rule" not in entry and "metamagic" not in entry:
        return dict(status="unsupported", tag=entry["gap"])
    digests = export_digests()
    if digests is not None and digests.get(key(family, book, name)) not in (None, entry["sha256"]):
        return dict(status="unsupported", tag="source: text changed since translation")
    try:
        if "metamagic" in entry:
            check_metamagic(entry)
        else:
            compile_entry(entry, entry.get("sample", {}))
    except (ValueError, KeyError, TypeError) as exc:
        return dict(status="unsupported", tag="invalid translation: " + str(exc))
    return dict(status="converted")


def codex_converted(edition, family, book, name):
    if edition != "35" or family not in FAMILIES:
        return False
    if _result(family, book, name)["status"] != "converted":
        return False
    return not _covered_elsewhere(edition, family, book, name)


def codex_gap(edition, family, book, name):
    if edition != "35" or family not in FAMILIES:
        return None
    result = _result(family, book, name)
    return result.get("tag")


def summary():
    """{"rows", "converted", "gaps": {tag: count}} over the committed table."""
    from collections import Counter

    gaps = Counter(v["gap"] for v in table().values() if "gap" in v)
    return dict(rows=len(table()), converted=sum("gap" not in v for v in table().values()),
                gaps=dict(gaps.most_common()))


# ------------------------------------------------------------------ command line
def _parse_feat(spec):
    """'Name[@Book][:k=v,k=v]' -> (name, book, params)."""
    name, _, args = spec.partition(":")
    name, _, book = name.partition("@")
    params = {}
    for item in filter(None, args.split(",")):
        k, _, v = item.partition("=")
        params[k.strip()] = int(v) if re.fullmatch(r"-?\d+", v.strip()) else v.strip()
    return name.strip(), (book.strip() or None), params


def main(argv=None):
    import argparse
    import sys
    import tempfile

    root = Path(__file__).resolve().parents[2]
    p = argparse.ArgumentParser(description="Codex 3.5 feats: list, opt a sheet in, or fight.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="every converted feat and its parameters")
    sub.add_parser("gaps", help="gap reasons with counts")
    o = sub.add_parser("opt-in", help="write a sheet that uses feats")
    o.add_argument("sheet")
    o.add_argument("feats", nargs="+", help='"Name[@Book][:k=v,...]"')
    o.add_argument("--out", required=True)
    f = sub.add_parser("fight", help="fight.py with a fighter that uses feats")
    f.add_argument("fighter", help="a fight.py name with a sheet file, or a sheet .json")
    f.add_argument("rest", nargs=argparse.REMAINDER,
                   help='feats ("Name:k=v"), then vs and opponents, then fight.py options')
    args = p.parse_args(argv)
    if args.cmd == "list":
        for k, v in sorted(table().items()):
            if "rule" in v:
                print(f"{k}  [{v['kind']}] params={v.get('params', [])} scope={v.get('scope', 'always')}")
        return 0
    if args.cmd == "gaps":
        s = summary()
        print(f"{s['converted']} of {s['rows']} rows convert")
        for tag, n in s["gaps"].items():
            print(f"{n:5}  {tag}")
        return 0
    sys.path[:0] = [str(root), str(root / "scripts")]
    if args.cmd == "opt-in":
        card = json.loads(Path(args.sheet).read_text(encoding="utf8"))
        for spec in args.feats:
            name, book, params = _parse_feat(spec)
            card = opt_in(card, name, book=book, **params)
        Path(args.out).write_text(json.dumps(card, indent=2), encoding="utf8")
        print("wrote " + args.out)
        return 0
    import combat_log
    import fight

    line = combat_log.line

    def tolerant_line(trace, entry, bound=None):
        # combat_log.line assumes a hit that is not parried deals damage; an
        # Epic Dodge cancellation or a concealment miss (Word Given Form)
        # records the hit with no damage. Print those as negated.
        e = entry.get("event") or {}
        if "attacker" in e and e.get("hit_chassis") and not e.get("defended") \
                and "target_hp_after" not in e:
            roll = f"{e['d20_raw']}{e['to_hit_mod']:+d}={e['d20_total']} vs AC {e['target_ac']}"
            return f"{e['attacker']} → {e['target']}: {e.get('label') or 'attack'} — {roll}: " \
                   "hit; negated (no damage)"
        return line(trace, entry, bound)

    combat_log.line = tolerant_line
    rest = list(args.rest)
    feats = []
    while rest and rest[0] != "vs" and not rest[0].startswith("-"):
        feats.append(rest.pop(0))
    if args.fighter in fight.FILES:
        files, settings = fight.FILES[args.fighter]
        base = json.loads(Path(files[0]).read_text(encoding="utf8"))
    else:
        settings, base = {}, json.loads(Path(args.fighter).read_text(encoding="utf8"))
    card = base
    names = []
    for spec in feats:
        name, book, params = _parse_feat(spec)
        card = opt_in(card, name, book=book, **params)
        names.append(name)
    card["name"] = base.get("name", args.fighter) + " (" + ", ".join(names) + ")"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fighter.json"
        path.write_text(json.dumps(card), encoding="utf8")
        alias = "codex-" + re.sub(r"[^a-z0-9]+", "-", args.fighter.casefold()).strip("-")
        fight.FILES[alias] = ([path], settings)
        return fight.main([alias, *rest])


if __name__ == "__main__":
    import sys

    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from scripts.importers import codex_dnd35_feat as _self

        raise SystemExit(_self.main())
    raise SystemExit(main())
