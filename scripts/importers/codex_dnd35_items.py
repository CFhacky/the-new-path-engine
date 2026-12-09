"""Converter for the Codex's D&D 3.5 magic items (families magic_item and
epic_item: Magic Item Compendium, Dungeon Master's Guide, Arms and Equipment
Guide, Epic Level Handbook).

The rules come from a committed table, data/codex_dnd35_items/rules.json,
built from the owner's private full-text export by
codex_dnd35_items_lib/build.py: deterministic readers for specific weapons
("+1 flaming burst longsword") and worn bonuses ("+1 deflection bonus to AC"),
hand translations for activated and charged powers and weapon properties, and
staff spell lists compiled through the D35E and PRC8 spell converters. The
table holds rules, parameters and a sha256 of each row's full text, never the
text. Rows other_editions already converts stay with it.

A sheet equips an item by name, with the wielder's own numbers as params:

    "Flame Tongue": {"codex_item": "Flame Tongue",
                     "params": {"attack": 6, "damage_bonus": 3}}
    "Corrosive":    {"codex_item": "Corrosive",
                     "params": {"attack": 6, "dice": "1d8", "damage_bonus": 3,
                                "critical": 19, "multiplier": 2}}

compile_item returns ({label: rule}, receipt); receipt["pools"] lists the
use pools a charged item needs on the sheet. Run a fight with an item:

    python scripts/importers/codex_dnd35_items.py fight hobgoblin \
        --item "Flame Tongue" vs owlbear
"""

from functools import lru_cache
import copy
import hashlib
import json
from pathlib import Path
import re
import sys

NAME = "codex_dnd35_items"
SHEET_KEY = "codex_item"
ROOT = Path(__file__).resolve().parents[2]
TABLE = Path(__file__).resolve().parent / "data" / "codex_dnd35_items" / "rules.json"
FAMILIES = ("magic_item", "epic_item")


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


@lru_cache(maxsize=1)
def table():
    return json.loads(TABLE.read_text(encoding="utf8"))


def key(family, book, name):
    return f"{family}|{book}|{name}"


def _fold(name):
    return " ".join(str(name).replace("’", "'").casefold().split())


@lru_cache(maxsize=1)
def by_name():
    out = {}
    for k, entry in table().items():
        family, book, name = k.split("|", 2)
        out.setdefault(_fold(name), []).append((k, entry))
    return out


def verify(export):
    """{key: reason} for table rows whose export text no longer matches the
    translated text (sha256 receipt), given the private export path."""
    sys.path.insert(0, str(ROOT))
    from scripts import rule_sources

    seen, stale = {}, {}
    for row in rule_sources.exported(export):
        if row["fam"] not in FAMILIES:
            continue
        k = key(row["fam"], row["book"], row["name"])
        seen.setdefault(k, set()).add(hashlib.sha256((row.get("full") or "").encode()).hexdigest())
    for k, entry in table().items():
        known = {entry["sha256"], *entry.get("also_sha256", [])}
        if k not in seen:
            stale[k] = "row missing from the export"
        elif not seen[k] <= known:
            stale[k] = "row text changed since translation"
    return stale


# --------------------------------------------------------------------------
# Compile
# --------------------------------------------------------------------------


def _bind(value, params):
    if isinstance(value, dict):
        return {k: _bind(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [_bind(v, params) for v in value]
    if isinstance(value, str) and value.startswith("$"):
        return params[value[1:]]
    if isinstance(value, str) and ".$" in value:
        # "resist.$kind": a stat naming the energy type the sheet picks.
        head, _, name = value.partition(".$")
        return f"{head}.{params[name]}"
    return value


def resolve(entry, params):
    """The entry's parameters: defaults, overridden by the sheet, then the
    derived values (attack plus the item's enhancement, staff DCs)."""
    unknown = set(params) - set(entry.get("params", {}))
    if unknown:
        raise ValueError("unexpected item params: " + ", ".join(sorted(unknown)))
    values = dict(entry.get("params", {}))
    values.update(params)
    for name, value in values.items():
        default = entry["params"][name]
        if isinstance(default, bool):
            if type(value) is not bool:
                raise ValueError(f"param {name} must be true or false")
        elif isinstance(default, int) and type(value) is not int:
            raise ValueError(f"param {name} must be an integer")
    if "kind" in values and values["kind"] not in ("acid", "cold", "electricity", "fire", "sonic"):
        raise ValueError("kind must be acid, cold, electricity, fire or sonic")
    if "bonus_range" in entry:
        low, high = entry["bonus_range"]
        if not low <= values["bonus"] <= high:
            raise ValueError(f"bonus must be {low} to {high}")
    for name, (base, add) in entry.get("derive", {}).items():
        values[name] = values[base] + add
    return values


def compile_entry(label, entry, params=None):
    if "metamagic" in entry:
        raise Unsupported("metamagic item: name it under a spell's \"metamagic\" list as "
                          "{\"rod\": \"" + label + "\"}")
    if "rules" not in entry:
        raise Unsupported(entry.get("gap") or "owned by " + entry.get("owner", "?"))
    values = resolve(entry, params or {})
    rules = copy.deepcopy(entry["rules"])
    for sub, spec in entry.get("cast", {}).items():
        # A spell cast at the wielder's caster level ("own"), or the higher
        # of the wielder's and the item's ("max"), is compiled again when it
        # differs from the item's.
        level = values["caster_level"]
        if type(level) is not int or level < 1:
            raise ValueError("caster_level must be a positive integer")
        cl = max(level, spec["cl"]) if spec.get("own") == "max" else level
        if cl != spec["cl"]:
            from .codex_dnd35_items_lib import build
            try:
                rule, _ = build.item_spell(spec, cl, rules[sub]["cost"])
            except build.Gap as exc:
                raise Unsupported(f"spell {spec['spell']} at caster level {cl}: {exc}")
            rules[sub] = dict(rule, cost=rules[sub]["cost"])
    return {sub: _bind(rule, values) for sub, rule in rules.items()}


def _pick(name, book=None, family=None):
    hits = by_name().get(_fold(name), [])
    if book:
        hits = [h for h in hits if h[0].split("|")[1] == book]
    if family:
        hits = [h for h in hits if h[0].split("|")[0] == family]
    if not hits:
        raise KeyError("no Codex 3.5 item " + name)
    good = [h for h in hits if "rules" in h[1]]
    return (good or hits)[0]


def compile_item(name, *, book=None, family=None, **params):
    """({label: rule}, receipt) for a Codex 3.5 item row."""
    k, entry = _pick(name, book, family)
    rules = compile_entry(k.split("|", 2)[2], entry, params)
    receipt = dict(name=k.split("|", 2)[2], book=k.split("|")[1], family=k.split("|")[0],
                   source="Codex export row (private); sha256 of its full text",
                   sha256=entry["sha256"], kind=entry["kind"],
                   pools=copy.deepcopy(entry.get("pools", {})),
                   omitted=list(entry.get("omitted", [])),
                   activation="see rules", converter=NAME)
    if "enhancement" in entry:
        receipt["enhancement"] = entry["enhancement"]
    if "caster_level" in entry:
        receipt["caster_level"] = entry["caster_level"]
    if entry.get("needs"):
        values = resolve(entry, params)
        receipt["needs"] = [_bind(n, values) for n in entry["needs"]]
    return rules, receipt


# SRD 3.5 Rods, "Metamagic": normal metamagic rods can be used with spells of
# 6th level or lower, lesser rods with spells of 3rd level or lower and
# greater rods with spells of 9th level or lower; a rod does not change the
# spell slot. The Codex rows name the rod ("Metamagic, Empower, Lesser").
def metamagic(name, book=None, family=None):
    """(alteration, max spell level, {pool: 1}, pools) for a metamagic item."""
    k, entry = _pick(name, book, family)
    if "metamagic" not in entry:
        raise ValueError(f"{name} is not a metamagic item")
    spec = entry["metamagic"]
    return (dict(op=spec["op"]), spec["max_level"], {spec["pool"]: 1},
            copy.deepcopy(entry["pools"]))


def check_metamagic(entry):
    """The alteration applied to the Codex sample spell for its op."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import metamagic as mm
    from . import codex_dnd35_feat

    op = entry["metamagic"]["op"]
    rule, receipt = codex_dnd35_feat.sample_spell(op)
    altered, _ = mm.alter(rule, [dict(op=op)], spell_level=receipt["spell_level"])
    altered["cost"] = dict(altered["cost"], **{entry["metamagic"]["pool"]: 1})
    pools = dict(entry["pools"], **{k: {"max": 9, "reset": "day"} for k in altered["cost"]
                                    if k not in entry["pools"]})
    validate_rule(altered, pools)
    return altered


def validate_rule(rule, pools):
    sys.path.insert(0, str(ROOT / "scripts"))
    import abilities

    if set(rule) - abilities.KEYS:
        raise ValueError("unknown rule keys " + str(set(rule) - abilities.KEYS))
    if rule["time"] not in abilities.TIMES:
        raise ValueError("unknown time " + rule["time"])
    for pool, n in rule.get("cost", {}).items():
        if pool not in pools or type(n) is not int or n < 1:
            raise ValueError("cost names a missing pool " + pool)
    for effect in rule["effects"]:
        abilities.validate_effect(effect, set(pools))


def check_entry(label, entry):
    """Raise ValueError unless every rule of the entry validates at its
    default parameters."""
    if "metamagic" in entry:
        return {label: check_metamagic(entry)}
    rules = compile_entry(label, entry)
    pools = dict(entry.get("pools", {}))
    values = resolve(entry, {})
    for need in entry.get("needs", []):
        pools.setdefault(_bind(need, values), {"max": 9, "reset": "day"})
    for rule in rules.values():
        validate_rule(rule, pools)
    return rules


def sheet_entry(name, params, raw):
    """The SHEET_KEYS hook (scripts/importers/__init__.py on wire-converters):
    returns (rules, receipt, casting)."""
    rules, receipt = compile_item(name, book=raw.get("book"), family=raw.get("family"),
                                  **params)
    return rules, receipt, None


# --------------------------------------------------------------------------
# Plug-in contract
# --------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _other_editions(family, book, name):
    from . import other_editions
    return other_editions.codex_converted("35", family, book, name)


def _status(edition, family, book, name):
    if edition != "35" or family not in FAMILIES:
        return False, None
    entry = table().get(key(family, book, name))
    if entry is None:
        return False, "source: row not in the translated table"
    if entry.get("owner"):
        return False, None
    if "rules" in entry or "metamagic" in entry:
        if _other_editions(family, book, name):
            return False, None
        return True, None
    return False, entry.get("gap")


def codex_converted(edition, family, book, name):
    return _status(edition, family, book, name)[0]


def codex_gap(edition, family, book, name):
    return _status(edition, family, book, name)[1]


# --------------------------------------------------------------------------
# Equipping a fighter and running a fight
# --------------------------------------------------------------------------


def _weapon(card):
    for label, rule in card.get("abilities", {}).items():
        if isinstance(rule, dict) and rule.get("time") == "main":
            for e in rule.get("effects", []):
                if e.get("op") == "profile" and isinstance(e.get("accuracy"), int):
                    return label, e
    return None, None


def equip(card, name, book=None):
    """Add a Codex item to a sheet or creature card (dict), taking the
    wielder's numbers from its first weapon. A weapon or weapon property
    replaces that weapon."""
    k, entry = _pick(name, book)
    if "rules" not in entry:
        raise Unsupported(entry.get("gap") or "owned by " + entry.get("owner", "?"))
    label, weapon = _weapon(card)
    params = {}
    kind = entry["kind"]
    if weapon:
        enh = entry.get("enhancement", 0)
        if "weapon" in kind:
            params.update(attack=weapon["accuracy"], damage_bonus=weapon.get("bonus", 0))
        if "property" in kind:
            params.update(attack=weapon["accuracy"], damage_bonus=weapon.get("bonus", 0),
                          dice=weapon["dice"], critical=weapon.get("critical", 20),
                          multiplier=weapon.get("multiplier", 2))
            if "ranged" in entry["params"]:
                params["ranged"] = bool(weapon.get("ranged"))
        for p in ("attack", "touch_attack", "ranged_touch_attack", "ranged_attack"):
            if p in entry["params"] and p not in params:
                params[p] = weapon["accuracy"] if p in ("attack", "ranged_attack") else card.get("bab", 0)
        if "damage_bonus" in entry["params"]:
            params.setdefault("damage_bonus", weapon.get("bonus", 0))
        del enh
    rules, receipt = compile_item(name, book=book, **{k2: v for k2, v in params.items()
                                                      if k2 in entry["params"]})
    missing = [n for n in receipt.get("needs", []) if n not in card.get("pools", {})]
    if missing:
        raise ValueError(f"{receipt['name']} spends a spell slot the sheet lacks: "
                         + ", ".join(missing))
    card = copy.deepcopy(card)
    if label and ("weapon" in kind or "property" in kind):
        card["abilities"].pop(label)
    for sub, rule in rules.items():
        card["abilities"][sub] = rule
    for pool, spec in receipt["pools"].items():
        card.setdefault("pools", {})[pool] = dict(spec)
    card.setdefault("omitted", []).extend(f"{receipt['name']}: {x}" for x in receipt["omitted"])
    return card, receipt


def _fighter_card(name):
    """(card dict, actor settings) for a fight.py fighter name: a control
    sheet or any D35E creature."""
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    import fight
    import d35e_import

    if name in fight.FILES:
        files, settings = fight.FILES[name]
        return json.loads(Path(files[0]).read_text(encoding="utf8")), dict(settings)
    found = fight.d35e_lookup(name)
    if found:
        pack, real = found
        card, _ = d35e_import.creature_card(real, defense=fight.D35E_DEFENSE, pack_name=pack)
        card["reviewed"] = True
        speed = d35e_import.creatures(pack)[d35e_import.rule_key(real)]["data"]["attributes"]["speed"]
        land = int((speed.get("land") or {}).get("total") or 0)
        return card, dict(speed=land or 30)
    raise SystemExit(f"{name}: use a control sheet ({', '.join(fight.FILES)}) or a D35E "
                     "creature to equip an item")


def fight_main(argv):
    import argparse
    import tempfile

    p = argparse.ArgumentParser(prog="codex_dnd35_items.py fight")
    p.add_argument("fighters", nargs="+")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--gap", type=int, default=5)
    args, rest = p.parse_known_args(argv)
    # --item applies to the fighter named just before it.
    tokens, items, last = [], {}, None
    it = iter(argv)
    for tok in it:
        if tok == "--item":
            items.setdefault(last, []).append(next(it))
        elif tok in ("--seed", "--count", "--gap"):
            next(it)
        else:
            tokens.append(tok.lower())
            if tok != "vs":
                last = tok.lower()
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "examples" / "characters"),
                    str(ROOT / "examples" / "roster")]
    import characters
    import fight
    import roster as r

    original, plan = fight.sheet, fight.approach
    folder = tempfile.TemporaryDirectory()
    fallback = {}

    def approach(state, history):
        # A charged power the target cannot answer (a ray against a sheet
        # with no Dodge) is rejected; the wielder then uses its weapon.
        plans = plan(state, history)
        t = r.Turn(copy.deepcopy(state))
        label = fallback.get(t.people[t.i]["id"])
        if label:
            plans = plans + [dict(p, main=label) for p in plans if "main" not in p]
        return plans

    def sheet(name, pit_cards):
        if name not in items:
            return original(name, pit_cards)
        card, actor = _fighter_card(name)
        for item in items[name]:
            card, receipt = equip(card, item)
            print(f"{card['name']} equips {receipt['name']} ({receipt['book']}): "
                  + ", ".join(sorted(k for k in card["abilities"])))
            for line in receipt["omitted"]:
                print("  left out: " + line)
        label = next((k for k, rule in card["abilities"].items()
                      if isinstance(rule, dict) and rule.get("time") == "main"
                      and not rule.get("cost")
                      and any(e.get("op") == "profile" and not e.get("touch")
                              and not e.get("ranged") for e in rule.get("effects", []))), None)
        if label:
            fallback[card["name"]] = label
        path = Path(folder.name) / f"{name}.json"
        path.write_text(json.dumps(card), encoding="utf8")
        report = characters.compile_files([path])
        if report["errors"]:
            raise SystemExit("sheet errors: " + "; ".join(report["errors"]))
        return report, actor

    fight.sheet, fight.approach = sheet, approach
    try:
        side_a, side_b = fight.teams(tokens)
        title = " and ".join(side_a) + " vs " + " and ".join(side_b)
        if args.count == 1:
            trace, final, skipped, engine = fight.run(side_a, side_b, args.seed, gap=args.gap)
            print(f"{title}, seed {args.seed}, on the {engine}\n")
            print(fight.prose(trace))
            print(f"\nWinner: {fight.winner(trace, final)}")
        else:
            from collections import Counter
            wins = Counter()
            for seed in range(args.seed, args.seed + args.count):
                trace, final, _, engine = fight.run(side_a, side_b, seed, gap=args.gap)
                wins[fight.winner(trace, final)] += 1
            print(f"{title}, seeds {args.seed}-{args.seed + args.count - 1}")
            for who, n in wins.most_common():
                print(f"  {who}: {n}")
    finally:
        fight.sheet, fight.approach = original, plan
        folder.cleanup()
    return 0


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def summary():
    from collections import Counter

    counts, gaps, kinds = Counter(), Counter(), Counter()
    for k, entry in table().items():
        family = k.split("|")[0]
        counts[family, "rows"] += 1
        if entry.get("owner"):
            counts[family, "owned"] += 1
        elif "rules" in entry or "metamagic" in entry:
            counts[family, "converted"] += 1
            for part in entry["kind"].split("+"):
                kinds[part] += 1
        else:
            gaps[entry["gap"]] += 1
    return counts, gaps, kinds


def markdown(limit=25):
    counts, gaps, kinds = summary()
    lines = ["| Family | Distinct rows | Converted here | Kept by other_editions | Gap named |",
             "|---|---:|---:|---:|---:|"]
    for family in FAMILIES:
        n, c, o = (counts[family, x] for x in ("rows", "converted", "owned"))
        lines.append(f"| {family} | {n} | {c} | {o} | {n - c - o} |")
    lines += ["", "| Rule kind | Rows |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))]
    lines += ["", "| Gap | Rows |", "|---|---:|"]
    lines += [f"| {g} | {n} |" for g, n in gaps.most_common(limit)]
    return "\n".join(lines)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "fight":
        return fight_main(argv[1:])
    if argv and argv[0] == "--verify":
        stale = verify(argv[1])
        for k, why in sorted(stale.items()):
            print(f"{k}: {why}")
        print(f"{len(stale)} stale rows")
        return 1 if stale else 0
    if argv and argv[0] == "--list":
        for k, entry in sorted(table().items()):
            if "rules" in entry:
                print(f"{k.split('|', 2)[2]} ({k.split('|')[1]}): {', '.join(entry['rules'])}")
        return 0
    print(markdown())
    return 0


if __name__ == "__main__":
    if __package__ in (None, ""):
        sys.path.insert(0, str(ROOT))
        from scripts.importers import codex_dnd35_items as _self
        raise SystemExit(_self.main())
    raise SystemExit(main())
