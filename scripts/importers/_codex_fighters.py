"""Fight any converted Codex 3.5 spell or feat (fight.py CONVERTED_FIGHTERS).

    python fight.py codex-spell-moonfire vs owlbear
    python fight.py codex-feat-empower-spell vs owlbear
    python fight.py codex-feat-spell-penetration vs <a creature with spell resistance>

Each fighter is the hobgoblin warrior control (longsword) given the row at
its fixture parameters, the way codex_dnd35_subsystems fields its rows:

* a spell (codex_dnd35_spell) is cast through the "codex_spell" sheet key at
  the lowest caster level for its spell level, first in the fighter's policy;
* a feat with a rule (codex_dnd35_feat) is opted in on the control;
* a metamagic or metapsionic feat alters a sample Codex spell or power that
  carries what the feat changes (codex_dnd35_feat.sample_spell), cast at
  the raised slot; metapsionic feats also get the psionic focus pool and the
  rule that regains it;
* a spellcasting modifier (Spell Penetration, Fey Power, ...) gets a sample
  Codex spell or power carrying the tag the modifier reads.
"""

import copy
import json
import re
import tempfile
from functools import lru_cache
from pathlib import Path

from . import codex_dnd35_feat as feats
from . import codex_dnd35_spell as spells
from . import codex_dnd35_subsystems as subsystems


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", feats.norm(name)).strip("-")


@lru_cache(maxsize=1)
def spell_index():
    """{"codex-spell-<name>": table key} for every row the Codex spell
    converter makes executable."""
    out = {}
    for k in sorted(spells.table()):
        family, book, name = k.split("|", 2)
        if spells.codex_converted("35", family, book, name):
            out.setdefault("codex-spell-" + slug(name), k)
    return out


def _fieldable(entry):
    """Whether the hobgoblin control can show the feat: it has no class
    pools (turn undead, power points) to lend, attacks with a longsword only,
    and a spellcasting modifier needs a sample spell with its tag."""
    if entry.get("needs"):
        return False
    if entry.get("scope") == "weapon" and entry.get("sample", {}).get("weapon") != "Longsword":
        return False
    if "rule" in entry:
        tag, casts, reading = _modifier_tag(entry["rule"])
        if casts and _tagged_sample(tag, reading) is None:
            return False
    return True


@lru_cache(maxsize=1)
def feat_index():
    out = {}
    for k in sorted(feats.table()):
        family, book, name = k.split("|", 2)
        if feats.codex_converted("35", family, book, name) and _fieldable(feats.table()[k]):
            out.setdefault("codex-feat-" + slug(name), k)
    return out


def names():
    return sorted(spell_index()) + sorted(feat_index())


def _report(card):
    characters = subsystems.engine_module("characters")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sheet.json"
        path.write_text(json.dumps(card), encoding="utf8")
        report = characters.compile_files([path])
    if report.get("errors"):
        raise SystemExit(f"{card['name']}: " + "; ".join(map(str, report["errors"])))
    return report


def _control(name):
    card = subsystems.control_sheet({})
    card["name"] = f"Hobgoblin Warrior with {name}"
    return card


def _spell_entry(k, metamagic=None, slot=None):
    """A "codex_spell" sheet entry for table key k at fixture parameters."""
    family, book, name = k.split("|", 2)
    params = spells.sample_params(k)
    params["cost"] = {"codex.spell_slot": 1}
    if slot is not None:
        params["spell_level"] = slot
    raw = {"codex_spell": name, "book": book, "family": family, "params": params}
    if metamagic:
        raw["metamagic"] = metamagic
    return name, raw


def _power_entry(k, metamagic=None):
    family, book, name = k.split("|", 2)
    entry = subsystems.table()[k]
    params = subsystems.sample_params(family, entry)
    raw = {"codex_subsystem": name, "family": family, "params": params}
    if metamagic:
        raw["metamagic"] = metamagic
    return name, raw


def _finish(card, first):
    """Pools for the costs the abilities name, and the policy: ``first``
    labels, then the rest."""
    card["pools"] = dict(card.get("pools") or {})
    card["policy"] = list(first) + [k for k in card["abilities"] if k not in first]
    return card


def spell_sheet(key):
    family, book, name = key.split("|", 2)
    label, raw = _spell_entry(key)
    card = _control(name)
    card["abilities"] = {label: raw, **card["abilities"]}
    card["pools"] = {"codex.spell_slot": {"max": 30, "reset": "day"}}
    card["scope"] += (f" Given the Codex {family} {name} ({book}) at fixture parameters "
                      + json.dumps(raw["params"], sort_keys=True) + ".")
    return _finish(card, [label])


# Sample rows for a spellcasting modifier's tag: a converted Codex spell, or a
# Codex power for psionic tags, whose effects carry the tag and a save DC or
# spell resistance check.
def _tagged_sample(tag, reading=("dc", "sr", "ray_cl")):
    def reads(rule):
        return any(set(reading) & {k for k, v in e.items() if v} for e in rule.get("effects", []))
    if tag in ("psionic", "compulsion"):
        for k, v in sorted(subsystems.table().items()):
            if k.startswith("power|") and reads(v["rule"]) and (
                    tag == "psionic" or tag in v.get("tags", [])):
                return "power", k
    for k in sorted(spell_index().values()):
        v = spells.table()[k]
        if reads(v["rule"]) and (tag is None or tag in v.get("tags", [])):
            return "spell", k
    return None


def _modifier_tag(rule):
    """(tag, True, what the sample must read) for a spellcasting modifier's
    first stat, else (None, False, ())."""
    for e in rule["effects"]:
        stat = str(e.get("stat", ""))
        if stat.startswith(("spell_dc", "spell_penetration")):
            reading = ("dc",) if stat.startswith("spell_dc") else ("sr", "ray_cl")
            return stat.partition(".")[2] or None, True, reading
    return None, False, ()


def feat_sheet(key):
    family, book, name = key.split("|", 2)
    entry = dict(feats.table()[key], _key=key)
    params = dict(entry.get("sample", {}))
    card = _control(name)
    first = []
    if "metamagic" in entry:
        alteration, slots, cost = feats.metamagic_entry(entry, params)
        spec = dict(feat=name, book=book, **params)
        if feats.FOCUS in cost:
            # A metapsionic feat: a Codex power that has what it alters.
            sample = next((k for k, v in sorted(subsystems.table().items())
                           if k.startswith("power|") and _alters(v, k, alteration)), None)
            if sample is None:
                raise SystemExit(f"no converted Codex power shows {name}")
            label, raw = _power_entry(sample, [spec])
            card["pools"] = {"pp": {"max": 99, "reset": "day"},
                             feats.FOCUS: {"max": 1, "reset": "day"}}
            card["abilities"]["Psionic Focus"] = feats.psionic_focus_rule(
                raw["params"].get("concentration", 8))
        else:
            sk = feats.SAMPLE_SPELL.get(alteration["op"], feats.SAMPLE_DEFAULT)
            base = spells.table()[sk]["spell_level"]
            raised = alteration.get("to", base) - base if alteration["op"] == "heighten" else 0
            label, raw = _spell_entry(sk, [spec], slot=base + slots + raised)
            card["pools"] = {"codex.spell_slot": {"max": 30, "reset": "day"}}
        for pool, spec_ in entry.get("pools", {}).items():
            card["pools"][pool] = dict(max=spec_["max"], reset=spec_["reset"])
        label = f"{label} ({name})"
        card["abilities"] = {label: raw, **card["abilities"]}
        first = [label]
        card["scope"] += f" Given the Codex {family} {name} ({book}) on a sample spell."
        return _finish(card, first)
    rule, _ = feats.compile_entry(entry, params)
    card = feats.opt_in(card, name, book=book, family=family, **params)
    card["name"] = f"Hobgoblin Warrior with {name}"
    tag, casts, reading = _modifier_tag(rule)
    if casts:
        found = _tagged_sample(tag, reading)
        if found is None:
            raise SystemExit(f"no converted Codex spell or power carries {tag}")
        kind, sample = found
        label, raw = _spell_entry(sample) if kind == "spell" else _power_entry(sample)
        card["abilities"] = {label: raw, **card["abilities"]}
        card.setdefault("pools", {}).update({"codex.spell_slot": {"max": 30, "reset": "day"},
                                             "pp": {"max": 99, "reset": "day"}})
        first = [label]
    card["scope"] += f" Given the Codex {family} {name} ({book}) at fixture parameters."
    return _finish(card, first)


def _alters(entry, key, alteration):
    family, _, name = key.split("|", 2)
    try:
        rule, _, _ = subsystems.compile_entry(family, name, **subsystems.sample_params(family, entry))
        if "effects" not in rule:
            return False
        feats._engine("metamagic").alter(rule, [alteration], spell_level=entry.get("spell_level", 1))
    except (ValueError, KeyError):
        return False
    return True


def fight_sheet(name):
    """(report, actor settings, notes) for fight.py, or None."""
    key = spell_index().get(name)
    if key is not None:
        card = spell_sheet(key)
        kind = "spell"
    else:
        key = feat_index().get(name)
        if key is None:
            return None
        card = feat_sheet(key)
        kind = "feat"
    report = _report(card)
    entry = (spells if kind == "spell" else feats).table()[key]
    notes = [f"Codex {key.split('|')[0]} {key.split('|', 2)[2]} on the hobgoblin control"]
    omits = entry.get("omits")
    notes += ["left out: " + x for x in ([omits] if isinstance(omits, str) else omits or [])]
    return report, {}, notes
