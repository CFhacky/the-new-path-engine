"""Build scripts/importers/data/codex_dnd35_items/rules.json from the owner's
private Codex export:

    python -m scripts.importers.codex_dnd35_items_lib.build --export PATH

Every 3.5 magic_item and epic_item row is read once. Its full text goes
through the readers in parse.py and the hand translations in specs.py, and
the result is either a set of engine rules (validated against
scripts/abilities.py) or the gap that stops it. Only rules, parameters and a
sha256 of each row's full text are written; the text itself never is.
"""

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

from . import parse, specs, weapons

ROOT = Path(__file__).resolve().parents[3]
TABLE = ROOT / "scripts" / "importers" / "data" / "codex_dnd35_items" / "rules.json"
FAMILIES = ("magic_item", "epic_item")

WEAPON_DEFAULTS = dict(attack=5, damage_bonus=2)
PROPERTY_DEFAULTS = dict(attack=5, dice="1d8", damage_bonus=2, critical=19, multiplier=2,
                         ranged=False)
POWER_DEFAULTS = dict(touch_attack=3, ranged_touch_attack=3, attack=5, damage_bonus=2,
                      ranged_attack=5, ability=3)
ENERGY = ("acid", "cold", "electricity", "fire", "sonic")
SENTINEL_DC = 977
SENTINEL_ATTACK = 911


def key(row):
    return f"{row['fam']}|{row['book']}|{row['name']}"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.casefold()).strip("_")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Gap(Exception):
    pass


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------


def weapon_rule(reading, spec_weapon, omit):
    w = dict(reading or {})
    w.update(spec_weapon or {})
    base = w.get("base")
    if not base or base not in weapons.WEAPONS:
        raise Gap("source: base weapon not named")
    dice, threat, mult, category, increment = weapons.WEAPONS[base]
    if "dice" in w and w["dice"]:
        dice = w["dice"]
    else:
        dice = parse.scale(dice, w.get("size"))
        if dice is None:
            raise Gap(f"needs primitive: {w.get('size')} weapon damage scaling")
    if w.get("unknown"):
        raise Gap("needs primitive: weapon property " + " ".join(w["unknown"]))
    riders = [dict(kind=k, value=v) for k, v in w.get("riders", [])]
    crit_riders = []
    aligned, overcomes = [], []
    for prop in w.get("properties", []):
        if prop in parse.ALIGNED:
            against, counts_as = parse.ALIGNED[prop]
            aligned.append(dict(alignments=list(against), value="2d6"))
            if counts_as:
                overcomes.append(counts_as)
        elif prop in parse.RIDERS:
            kind, value = parse.RIDERS[prop]
            riders.append(dict(kind=kind, value=value))
        elif prop in parse.BURSTS:
            kind, value = parse.RIDERS[parse.BURSTS[prop]]
            riders.append(dict(kind=kind, value=value))
            if prop in parse.BURST_CRIT:
                kind, value = parse.BURST_CRIT[prop]
                crit_riders.append(dict(kind=kind, value=value, per_multiplier=True))
            else:
                omit.append(parse.OMIT[prop])
        elif prop == "keen":
            threat = 21 - 2 * (21 - threat)
        elif parse.OMIT.get(prop):
            omit.append(parse.OMIT[prop])
    effect = dict(op="profile", accuracy="$accuracy", dice=dice, bonus="$bonus",
                  critical=threat, multiplier=mult)
    if category == "ranged":
        effect.update(ranged=True, max_range=increment)
    else:
        effect["power_category"] = category
    if riders:
        effect["riders"] = riders
    if crit_riders:
        effect["crit_riders"] = crit_riders
    if aligned:
        effect["aligned_dice"] = aligned
    if overcomes:
        effect["overcomes"] = sorted(set(overcomes))
    if w.get("on_hit"):
        effect["on_hit"] = copy.deepcopy(w["on_hit"])
    label = f"+{w['enhancement']} {base}"
    return label, dict(time="main", effects=[effect]), w["enhancement"], base


def worn_rule(bonuses, group, variable=False):
    effects = []
    for stat, value, *kind in bonuses:
        effects.append(dict(op="mod", stat=stat, value="$bonus" if variable else value,
                            until="encounter", group=f"{group}.{stat}"))
        if kind:
            effects[-1]["bonus"] = kind[0]
    return dict(time="initial", effects=effects)


def property_rule(prop):
    effect = dict(op="profile", accuracy="$attack", dice="$dice", bonus="$damage_bonus",
                  critical="$critical", multiplier="$multiplier", ranged="$ranged")
    riders = [dict(kind=k, value=int(v) if v.isdigit() else v) for k, v in prop.get("riders", [])]
    if riders:
        effect["riders"] = riders
    # Critical-hit dice per step of the multiplier (abilities CRIT_RIDERS).
    crit = [dict(kind=k, value=v, per_multiplier=True) for k, v in prop.get("crit_riders", [])]
    if crit:
        effect["crit_riders"] = crit
    if prop.get("precision"):
        effect["precision"] = prop["precision"]
        effect["precision_when"] = "denied_or_flanked"
    if prop.get("on_hit"):
        effect["on_hit"] = copy.deepcopy(prop["on_hit"])
    if prop.get("unarmed"):
        effect.update(dice="$dice", power_category="unarmed")
        effect.pop("ranged")
    if prop.get("damage"):
        # A flat amount on every hit: the wielder's damage bonus plus it.
        effect["bonus"] = "$bonus"
    effect.update(copy.deepcopy(prop.get("profile", {})))
    return dict(time="main", effects=[effect])


def power_rule(power, pool):
    rule = dict(time=power.get("time", "main"), effects=copy.deepcopy(power["effects"]),
                cost={pool: power.get("cost", 1)}, manual=True, adaptive_use=True)
    if power.get("at_will"):
        del rule["cost"]
    if power.get("when"):
        rule["when"] = power["when"]
    return rule


# --------------------------------------------------------------------------
# Staffs: spells compiled by the existing spell converters
# --------------------------------------------------------------------------

STAFF_LINE = re.compile(
    r"([A-Z][A-Za-z' ]{2,40}?)\s*\((\d+)\.?\s*charges?(?:,\s*DC\s*(\d+))?\)")


def _replace(obj, old, new, field):
    if isinstance(obj, dict):
        return {k: (new if k == field and v == old else _replace(v, old, new, field))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace(v, old, new, field) for v in obj]
    return obj


def spell_rule(spell, cl, dc, pool, charges, cost=None):
    """(rule, spell level, converter) through D35E, then PRC8, then the
    Codex 3.5 spell table, or Gap. ``cost`` replaces {pool: charges}."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import d35e_import
    from scripts.importers import codex_dnd35_spell, prc8_spells

    gaps = []
    entry = d35e_import.records("spells").get(d35e_import.rule_key(spell))
    attempts = []
    if entry and entry.get("type") == "spell":
        level = int(entry["data"].get("level") or 0)
        attempts.append(("D35E spells.db", level, lambda **kw: d35e_import.compile_spell(
            spell, cl, spell_level=level, concentration=0, cost={pool: charges}, **kw)))
    for rid in prc8_spells.candidates(spell):
        level = prc8_spells.innate(rid)
        level = 0 if level is None else min(level, 9)
        attempts.append(("PRC8 spells.2da", level, lambda rid=rid, level=level, **kw:
                         prc8_spells.compile_row(rid, cl, spell_level=level, concentration=0,
                                                 cost={pool: charges}, name=spell, **kw)))
    try:
        k = codex_dnd35_spell.find(spell)
    except KeyError:
        k = None
    if k is not None and "rule" in codex_dnd35_spell.table()[k]:
        family, book, name = k.split("|", 2)
        level = min(codex_dnd35_spell.table()[k].get("spell_level", 1), 9)
        attempts.append(("Codex 3.5 spell table", level, lambda family=family, book=book, name=name,
                         level=level, **kw: codex_dnd35_spell.compile_entry(
                             name, cl, spell_level=level, concentration=0,
                             cost=cost or {pool: charges}, book=book, family=family, **kw)))
    if cost:
        attempts = [(via, level, (lambda fn=fn, **kw: fn(**kw)) if via.startswith("Codex") else
                     (lambda fn=fn, **kw: _recost(fn(**kw), cost)))
                    for via, level, fn in attempts]
    for via, level, fn in attempts:
        kwargs = {}
        for _ in range(3):
            try:
                rule, _receipt = fn(**kwargs)
                break
            except ValueError as exc:
                msg = str(exc)
                if "attack bonus required" in msg and "attack" not in kwargs:
                    kwargs["attack"] = SENTINEL_ATTACK
                elif ("save DC" in msg or "requires an explicit save DC" in msg) and "dc" not in kwargs:
                    kwargs["dc"] = dc or SENTINEL_DC
                elif "choose an energy type: " in msg and "energy" not in kwargs:
                    kwargs["energy"] = msg.split(": ", 1)[1].split(", ")[0]
                elif ("does not accept a save DC" in msg or "does not use a save DC" in msg)                         and "dc" in kwargs:
                    kwargs.pop("dc")
                else:
                    gaps.append(msg)
                    rule = None
                    break
            except Exception as exc:  # Unsupported from either converter
                gaps.append(getattr(exc, "tag", str(exc)))
                rule = None
                break
        else:
            rule = None
        if rule is None:
            continue
        rule = _replace(rule, SENTINEL_DC, f"$dc_{slug(spell)}", "dc")
        for e in rule["effects"]:
            if e.get("accuracy") == SENTINEL_ATTACK:
                e["accuracy"] = "$ranged_touch_attack" if e.get("ranged") else "$touch_attack"
        if "energy" in kwargs:
            # The energy type is the sheet's choice: param "kind".
            rule = _energy_kind(rule, kwargs["energy"])
        rule.pop("verbal", None)
        rule.pop("provokes", None)
        rule.pop("concentration", None)
        rule["adaptive_use"] = True
        return rule, level, via
    raise Gap(gaps[0] if gaps else "source: no converted spell record")


def _energy_kind(x, energy):
    """A spell rule compiled at one energy type, with that type replaced by
    "$kind" (resistance stats, energy kinds and spell tags)."""
    if isinstance(x, dict):
        out = {k: _energy_kind(v, energy) for k, v in x.items()}
        if out.get("stat") == "resist." + energy:
            out["stat"] = "resist.$kind"
        for k in ("kind", "damage_kind"):
            if out.get(k) == energy:
                out[k] = "$kind"
        return out
    if isinstance(x, list):
        return ["$kind" if v == energy else _energy_kind(v, energy) for v in x]
    return x


def _recost(result, cost):
    rule, receipt = result
    rule = dict(rule, cost=dict(cost))
    return rule, receipt


def staff_rules(text, name, omit):
    t = parse.clean(text)
    m = re.search(r"(?:CL|Caster Level:?)\s*(\d+)", t)
    if not m:
        raise Gap("source: staff caster level unreadable")
    cl = int(m.group(1))
    pool = "cx_" + slug(name)
    rules, derive, done = {}, {}, set()
    for spell, charges, dc in STAFF_LINE.findall(t):
        spell = " ".join(spell.split()).strip()
        if spell.casefold() in done:
            continue
        done.add(spell.casefold())
        charges = int(charges)
        if not 1 <= charges <= 5:
            omit.append(f"{spell}: charge count unreadable")
            continue
        try:
            rule, level, via = spell_rule(spell, cl, int(dc) if dc else None, pool, charges)
        except Gap as exc:
            omit.append(f"{spell} ({exc})")
            continue
        if not dc and any(e.get("dc") == f"$dc_{slug(spell)}" for e in rule["effects"]):
            derive[f"dc_{slug(spell)}"] = ("ability", 10 + level)
        rules[spell.title()] = dict(rule, source_via=via)
    if not rules:
        raise Gap("source: no listed staff spell converts" if done else
                  "source: staff spell list unreadable")
    for r in rules.values():
        r.pop("source_via")
    return rules, {pool: {"max": 50, "reset": "manual"}}, derive, cl


# --------------------------------------------------------------------------
# Gap triage for rows that produce no rule
# --------------------------------------------------------------------------

TRIAGE = [
    (r"\bProperty: (?:Armor|Shield)|\+\d (?:[a-z]+ )?(?:full plate|half-plate|banded mail|breastplate|chain ?mail|chain shirt|leather|studded leather|scale mail|splint mail|hide|buckler|(?:light|heavy|tower) (?:steel |wooden )?shield|small steel shield|mithral shirt)\b",
     "armor item (max Dex and check penalty)"),
    # Keyword triage only: critical-hit damage dice exist (abilities
    # CRIT_RIDERS, hand-translated in specs.py), so a row matched here has
    # not been read yet.
    (r"(?:burst|on a successful critical hit|critical multiplier)",
     "needs review: burst or critical-hit wording (keyword triage)"),
    (r"against (?:any )?(?:evil|good|lawful|chaotic|undead|living|outsider|dragon|aberration|giant|elf|orc|plant)", "needs primitive: modifier limited by target type or alignment"),
    (r"enhancement bonus to (?:your )?(?:Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma)", "needs primitive: ability score modifier"),
    (r"damage reduction|DR \d", "needs primitive: damage reduction modifier"),
    (r"spell resistance|\bSR \d", "needs review: spell resistance wording (keyword triage)"),
    (r"resistance to (?:acid|cold|electricity|fire|sonic)|energy resistance|resist energy", "needs primitive: energy resistance modifier"),
    (r"strikes you|struck by|that hits you|hit by an? ", "needs primitive: damage to a creature that strikes the wearer"),
    (r"\bline\b", "needs review: line wording (keyword triage)"),
    (r"paralyz|stunned|dazed|nauseated|blinded|panicked|frightened|shaken|entangled|prone", "needs primitive: condition on the target"),
    (r"summon|conjures? (?:a|an|forth)", "needs primitive: summoned creature"),
    (r"(?:land )?speed|feet per round", "needs primitive: speed modifier"),
    (r"Constitution damage|Strength damage|ability damage|negative level", "needs primitive: ability damage or drain"),
    (r"bonus on [A-Z][a-z]+(?: [A-Z][a-z]+)? checks|competence bonus on", "needs primitive: skill modifier"),
    (r"\bcast\b|as the spell|functions as (?:a|an|the) [a-z ]+ spell", "needs converter: spell effect not in a converted spell record"),
]


# What else an item can state besides a continuous skill bonus.
OTHER_EFFECTS = (r"per day|/day|\bactivat|\bcharges?\b|at will|\bcasts?\b|\bvision\b|\bscent\b|\bextra\b|"
                 r"\bdamage\b|\binstead\b|\bonly\b|effect of|\bif\b|\bbonus to\b|\bcommand\b|\bimmun|"
                 r"\bresist|\bspeed\b|\bfly\b|\bspell\b|\bpenalty\b|\bAC\b|\bsaves?\b|\battacks?\b")


def skill_only(text, sentences):
    """A row whose only reading is a skill bonus converts when its
    description states nothing else; another effect would be dropped
    without a word."""
    body = parse.clean(text)
    body = re.split(r"Prerequisites?:", body)[0]
    if re.search(r"Price \(Item Level\)", body):
        body = re.split(r"\bWeight: *[^ ]+(?: ?lbs?\.?)?", body, maxsplit=1)[-1]
    else:
        body = re.split(r"Caster Level:", body)[0]
    for sentence in sentences:
        body = body.replace(sentence, parse._SKILL_BONUS.sub(" ", sentence))
    m = re.search(OTHER_EFFECTS, body, re.I)
    if m:
        for pattern, tag in TRIAGE:
            if re.search(pattern, body, re.I) and "skill modifier" not in tag:
                raise Gap(tag)
        raise Gap("needs converter: item effects besides its skill bonus (" + m.group(0).casefold() + ")")


def triage(text):
    t = parse.clean(text)
    for pattern, tag in TRIAGE:
        if re.search(pattern, t, re.I):
            return tag
    if len(re.findall(r"[a-z]{3,}", t)) < 0.5 * len(t.split()):
        return specs.OCR
    return "source: no combat effect found (keyword triage)"


# --------------------------------------------------------------------------
# One row
# --------------------------------------------------------------------------


def is_property_row(text, spec):
    return bool(spec.get("property")) or bool(re.search(r"\bProperty:", text))


def compile_row(row, spec):
    """dict(rules, params, defaults, derive, pools, enhancement, omitted, kind)."""
    text = row["full"]
    name = row["name"]
    omit = list(spec.get("omit", []))
    if spec.get("gap"):
        raise Gap(spec["gap"])
    rules, params, derive, pools, kinds = {}, {}, {}, {}, []
    enhancement = None
    group = "cx." + slug(name)

    # Specific weapon.
    reading = None
    if spec.get("weapon") is not False and not is_property_row(text, spec):
        reading = parse.weapon(text)
    if reading or isinstance(spec.get("weapon"), dict) and spec["weapon"].get("base"):
        label, rule, enhancement, base = weapon_rule(reading, spec.get("weapon") or {}, omit)
        rules[name] = rule
        params.update(WEAPON_DEFAULTS)
        derive["accuracy"] = ("attack", enhancement)
        derive["bonus"] = ("damage_bonus", enhancement)
        kinds.append("weapon")
    elif isinstance(spec.get("weapon"), dict) and spec["weapon"].get("on_hit"):
        raise Gap("source: base weapon not named")

    # Weapon property on the wielder's own weapon.
    if spec.get("property"):
        prop = spec["property"]
        rules[name] = property_rule(prop)
        defaults = dict(PROPERTY_DEFAULTS)
        if prop.get("unarmed"):
            defaults = dict(attack=5, dice="1d3", damage_bonus=2, critical=20, multiplier=2)
        params.update(defaults)
        if prop.get("damage"):
            derive["bonus"] = ("damage_bonus", prop["damage"])
        if any(k == "$kind" for k, _ in prop.get("riders", [])):
            params["kind"] = "fire"
            for e in rules[name]["effects"]:
                for r in e.get("riders", []):
                    if r["kind"] == "$kind":
                        r["kind"] = "$kind"
        kinds.append("property")

    # Continuous worn bonuses.
    bonuses = spec.get("worn")
    if bonuses is None:
        found = parse.worn(text)
        bonuses = [(s, v) for s, v, _ in found]
        ranged = re.search(r"\+1 to ?\+(\d)", parse.clean(text))
        if found and ranged:
            order = ["ac", "accuracy", "fort", "ref", "will"]
            stats = sorted({s for s, _, _ in found}, key=lambda s: (order.index(s) if s in order else 9, s))
            rules[name + " (worn)" if rules else name] = worn_rule([(s, 0) for s in stats], group, True)
            params["bonus"] = 1
            spec = dict(spec, worn_range=(1, int(ranged.group(1))))
            kinds.append("worn")
            bonuses = None
    if bonuses and spec.get("worn") is None and all(st.startswith("skill.") for st, _ in bonuses):
        try:
            skill_only(text, [sentence for _, _, sentence in found])
        except Gap as exc:
            # A weapon whose text also states other effects keeps its
            # weapon rule; the skill bonus is not read alone.
            if not rules:
                raise
            omit.append("skill bonus (" + str(exc) + ")")
            bonuses = None
    if bonuses:
        seen, uniq = set(), []
        for s, v, *kind in bonuses:
            if s not in seen:
                seen.add(s)
                uniq.append((s, v, *kind))
        rules[name + " (worn)" if rules else name] = worn_rule(uniq, group)
        kinds.append("worn")

    # Continuous damage reduction with its bypass label (abilities DR_MOD and
    # DR_BYPASS): "dr": (value, label) while worn or carried.
    if spec.get("dr"):
        value, label = spec["dr"]
        effect = dict(op="mod", stat="dr", value=value, dr_bypass=label, until="encounter",
                      group=f"{group}.dr")
        worn = name + " (worn)" if rules and name + " (worn)" in rules or (rules and name in rules
                                                                         and rules[name]["time"] != "initial") else name
        rules.setdefault(worn, dict(time="initial", effects=[]))["effects"].append(effect)
        if "worn" not in kinds:
            kinds.append("worn")

    # Continuous energy resistance (abilities ENERGY_RESIST_MOD): "resist":
    # [(kind, value)] while worn or carried; kind "$kind" is the energy type
    # the sheet names (param "kind", default fire).
    if spec.get("resist"):
        worn = name + " (worn)" if rules and name + " (worn)" in rules or (rules and name in rules
                                                                         and rules[name]["time"] != "initial") else name
        for kind, value in spec["resist"]:
            if kind == "$kind":
                params.setdefault("kind", "fire")
            if value == "$resistance":
                params.setdefault("resistance", 10)
            effect = dict(op="mod", stat="resist." + kind, value=value, until="encounter",
                          group=f"{group}.resist.{kind.lstrip('$')}")
            rules.setdefault(worn, dict(time="initial", effects=[]))["effects"].append(effect)
        if "worn" not in kinds:
            kinds.append("worn")

    # Continuous spell resistance (abilities SR_MOD): "sr": N while worn or
    # carried; the highest of the wearer's SR applies.
    if spec.get("sr"):
        worn = name + " (worn)" if rules and name + " (worn)" in rules or (rules and name in rules
                                                                         and rules[name]["time"] != "initial") else name
        effect = dict(op="mod", stat="sr", value=spec["sr"], until="encounter", group=f"{group}.sr")
        rules.setdefault(worn, dict(time="initial", effects=[]))["effects"].append(effect)
        if "worn" not in kinds:
            kinds.append("worn")

    # Activated powers.
    shared = spec.get("pool")
    if spec.get("powers"):
        shared_name = "cx_" + slug(name)
        if shared:
            pools[shared_name] = ({"max": shared["uses"], "reset": "day"} if shared.get("uses")
                                  else {"max": shared["charges"], "reset": "manual"})
        for label, power in spec["powers"].items():
            if shared:
                pool = shared_name
            else:
                pool = "cx_" + slug(name if len(spec["powers"]) == 1 else f"{name} {label}")
                if not power.get("at_will"):
                    pools[pool] = ({"max": power["uses"], "reset": "day"} if power.get("uses")
                                   else {"max": power.get("charges") or 1, "reset": "manual"})
            rules[label] = power_rule(power, pool)
            for e in rules[label]["effects"]:
                for v in json.dumps(e).split('"'):
                    if v.startswith("$") and v[1:] in POWER_DEFAULTS:
                        params.setdefault(v[1:], POWER_DEFAULTS[v[1:]])
                    if v.endswith(".$kind"):
                        params.setdefault("kind", "fire")
        kinds.append("activated")
        for k, v in spec.get("derive", {}).items():
            derive[k] = tuple(v)

    # Staff spells.
    cl = None
    if spec.get("staff"):
        try:
            staff_text = text
            for wrong, right in spec.get("ocr", ()):
                staff_text = staff_text.replace(wrong, right)
            srules, spools, sderive, cl = staff_rules(staff_text, name, omit)
        except Gap as exc:
            if not rules:
                raise
            omit.append("staff spells (" + str(exc) + ")")
        else:
            rules.update(srules)
            pools.update(spools)
            derive.update(sderive)
            for r in srules.values():
                for e in r["effects"]:
                    for v in json.dumps(e).split('"'):
                        if v.startswith("$") and v[1:] in POWER_DEFAULTS:
                            params.setdefault(v[1:], POWER_DEFAULTS[v[1:]])
            if sderive:
                params.setdefault("ability", POWER_DEFAULTS["ability"])
            omit.append("staff charges: 50 (DMG staff rule); the sheet tracks recharging")
            omit.append("activating a staff provokes attacks of opportunity (the engine's "
                        "provoking-magic rule needs casting data a staff does not have)")
            kinds.append("staff")

    # Spells the item casts (spell-from-item): each compiled by the spell
    # converters at the item's caster level, or at the wielder's when the
    # text says so ("own": "own" or "max", the higher of the two).
    needs = []
    cast = {}
    if spec.get("spells"):
        row_cl = spec.get("cl") or _caster_level(text)
        if not row_cl:
            raise Gap("source: caster level unreadable")
        for label, sp in spec["spells"].items():
            if shared:
                pool = "cx_" + slug(name)
                pools.setdefault(pool, {"max": shared["uses"], "reset": "day"} if shared.get("uses")
                                 else {"max": shared["charges"], "reset": "manual"})
            else:
                pool = "cx_" + slug(name if len(spec["spells"]) == 1 else f"{name} {label}")
                pools[pool] = ({"max": sp["uses"], "reset": "day"} if sp.get("uses")
                               else {"max": sp.get("charges") or 1, "reset": "manual"})
            cost = {pool: sp.get("cost", 1)}
            try:
                rule, level = item_spell(sp, row_cl, cost)
            except Gap as exc:
                if spec.get("partial"):
                    omit.append(f"{sp['spell']} ({exc})")
                    pools.pop(pool, None) if not shared else None
                    continue
                raise Gap(f"spell {sp['spell']}: {exc}")
            if sp.get("slot"):
                # "expending a prepared spell or spell slot of the same level
                # or higher" (runestaffs: the spell's level, ``slot``: True),
                # or of a stated level: the sheet's pool for that level.
                slot = level if sp["slot"] is True else sp["slot"]
                rule["cost"][f"slot{slot}"] = 1
                needs.append(f"slot{slot}")
            if not sp.get("dc") and any(e.get("dc") == f"$dc_{slug(sp['spell'])}"
                                        for e in _effects_of(rule)):
                derive[f"dc_{slug(sp['spell'])}"] = ("ability", 10 + level)
                params.setdefault("ability", POWER_DEFAULTS["ability"])
            for e in rule["effects"]:
                for v in json.dumps(e).split('"'):
                    if v.startswith("$") and v[1:] in POWER_DEFAULTS:
                        params.setdefault(v[1:], POWER_DEFAULTS[v[1:]])
                    if v == "$kind" or v.endswith(".$kind"):
                        params.setdefault("kind", "fire")
            rules[label] = rule
            cast[label] = {k: v for k, v in sp.items() if k not in ("uses", "charges", "slot")}
            cast[label]["cl"] = row_cl
        if not rules:
            raise Gap("needs converter: none of the item's spells converts (" + omit[0] + ")")
        if any(c.get("own") for c in cast.values()):
            params["caster_level"] = row_cl
        kinds.append("spell")

    # A metamagic rod or item: an alteration a sheet names on a spell entry.
    metamagic = spec.get("metamagic")
    if metamagic:
        pool = "cx_" + slug(name)
        pools[pool] = {"max": metamagic["uses"], "reset": "day"}
        out = dict(metamagic=dict(op=metamagic["op"], max_level=metamagic["max_level"], pool=pool),
                   params={}, derive={}, pools=pools, kind="metamagic", omitted=omit)
        return out

    params.update(spec.get("params", {}))
    needs += spec.get("needs", [])
    if not rules:
        raise Gap(triage(text))
    out = dict(rules=rules, params=params, derive={k: list(v) for k, v in derive.items()},
               pools=pools, kind="+".join(kinds), omitted=omit)
    if enhancement is not None:
        out["enhancement"] = enhancement
    if spec.get("worn_range"):
        out["bonus_range"] = list(spec["worn_range"])
    if cl:
        out["caster_level"] = cl
    if needs:
        out["needs"] = sorted(set(needs))
    if cast and any(c.get("own") for c in cast.values()):
        out["cast"] = cast
    return out


def item_spell(sp, cl, cost):
    """(rule, spell level) for one spell an item casts at caster level cl:
    the spell converters' rule with the item's cost, an item's activation
    time (not the spell's casting time) and the spec's duration override."""
    rule, level, via = spell_rule(sp["spell"], cl, sp.get("dc"), None, 1, cost=dict(cost))
    for k in ("seconds", "cast_concentration", "full_round"):
        rule.pop(k, None)
    if sp.get("time"):
        rule["time"] = sp["time"]
    if sp.get("free"):
        # "As a free action": no action spent (abilities rule "free").
        rule["free"] = True
    if sp.get("rounds"):
        # "as the spell, but with a duration of N rounds"
        for e in rule["effects"]:
            if e["op"] == "area" and "rounds" in e:
                e["rounds"] = sp["rounds"]
            elif "turns" in e:
                e["turns"] = sp["rounds"]
    return rule, level


def _caster_level(text):
    m = re.search(r"(?:CL|Caster Level:?)\s*(\d+)", parse.clean(text))
    return int(m.group(1)) if m else None


def _effects_of(rule):
    for e in rule["effects"]:
        yield e
        for k in ("effects", "on_hit", "contact"):
            if isinstance(e.get(k), list):
                yield from _effects_of(dict(effects=e[k]))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--export", type=Path, required=True)
    args = p.parse_args(argv)
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    from scripts import rule_sources
    from scripts.importers import codex_dnd35_items as conv, other_editions

    rows = {}
    for row in rule_sources.exported(args.export):
        if row["fam"] in FAMILIES and rule_sources.edition(row["sys"]) == "35":
            rows.setdefault(key(row), []).append(row)
    table = {}
    for k, group in sorted(rows.items()):
        row = group[0]
        shas = sorted({digest(r.get("full") or "") for r in group})
        entry = dict(sha256=digest(row.get("full") or ""))
        others = [s for s in shas if s != entry["sha256"]]
        if others:
            entry["also_sha256"] = others
        if other_editions.codex_converted("35", row["fam"], row["book"], row["name"]):
            entry["owner"] = "other_editions"
            table[k] = entry
            continue
        spec = specs.SPECS.get(k, {})
        try:
            if not row.get("full"):
                raise Gap("source: no full text")
            compiled = compile_row(row, spec)
            entry.update(compiled)
            conv.check_entry(row["name"], entry)
        except Gap as exc:
            entry["gap"] = str(exc)
        except ValueError as exc:
            entry = dict(entry, gap="engine validation: " + str(exc))
            for f in ("rules", "params", "derive", "pools", "kind", "omitted", "enhancement",
                      "bonus_range", "caster_level", "needs", "metamagic"):
                entry.pop(f, None)
        table[k] = entry
    TABLE.parent.mkdir(parents=True, exist_ok=True)
    TABLE.write_text(json.dumps(table, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                     encoding="utf8")
    n = sum(1 for e in table.values() if "rules" in e)
    print(f"{len(table)} rows, {n} converted -> {TABLE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
