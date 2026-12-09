"""Metamagic and metapsionic alteration of a compiled spell or power rule.

A metamagic feat changes a spell as it is cast; it is not a rule of its own.
``alter(rule, alterations, spell_level=...)`` takes a compiled rule (any
converter's: Codex, PRC8, TemplePlus, D35E) and returns the altered rule and
the slot-level increase. A sheet asks for it with ``"metamagic"`` on a
converter entry (scripts/importers/__init__.py):

    "Empowered Moonfire": {"codex_spell": "Moonfire", "metamagic": ["Empower Spell"],
                           "params": {"level": 17, "spell_level": 11, ...}}

``spell_level`` in the params is the slot the altered spell uses; the sheet
names it and its cost, and compile_sheet_entry checks that it equals the
spell's level plus the feats' increases.

Alterations, from the SRD 3.5 feat texts and the Expanded Psionics Handbook
metapsionic feats (rows in the Codex export; codex_dnd35_feat rules.json
records each feat's alteration and receipt):

    empower    variable numeric effects x1.5: "empower" on energy, heal and
               mod dice (abilities.effect_value; PRC8 PRCMaximizeOrEmpower
               empowers the dice, not the flat bonus)
    maximize   dice at their maximum (an integer); with empower, the maximum
               plus half the normally rolled dice (SRD 3.5 Empower Spell:
               "the separate benefits of each feat")
    extend     durations doubled ("turns" on mods, summon durations)
    enlarge    range doubled (max_range on energy and ranged profiles)
    widen      area doubled (radius, cone)
    quicken    cast as a swift action: no longer provokes, not full-round
    silent     no verbal component
    heighten   effective spell level raised: save DCs move by the difference
    energy     energy substitution: acid, cold, electricity, fire or sonic
               effects use the chosen energy; the descriptor tag follows
    twin       the power takes effect twice (each effect listed twice)
    dc         +N to the save DCs of one cast (Psionic Endowment)
    penetration
               +N on its caster level checks against spell resistance
               (Power Penetration): "cl" and "ray_cl" raised by N

An alteration that has nothing to act on (Extend on an instantaneous spell,
Empower with no dice, an attack-roll profile whose damage dice the engine
rolls in the strike) raises Unsupported: the engine does not fake it.
"""

import copy
import re

ENERGIES = ("acid", "cold", "electricity", "fire", "sonic")
DICE = re.compile(r"(-?)([1-9][0-9]?)d([1-9][0-9]{0,3})([+-][0-9]{1,5})?")
OPS = ("empower", "maximize", "extend", "enlarge", "widen", "quicken", "silent", "heighten",
       "energy", "twin", "dc", "penetration")
# Slot increase (spells) of each alteration; power point increases for
# metapsionic feats are recorded per feat in the feat table.
SLOTS = dict(empower=2, maximize=3, extend=1, enlarge=1, widen=3, quicken=4, silent=1, energy=0,
             twin=4)
VALUED = ("energy", "heal", "mod")


class Unsupported(ValueError):
    pass


def _dice_max(value):
    """The maximum of "[-]NdS+K"."""
    sign, n, sides, flat = DICE.fullmatch(value).groups()
    return (-1 if sign else 1) * (int(n) * int(sides) + int(flat or 0))


def _effects(rule):
    """Top-level effects and those nested in checks (same caster)."""
    stack = list(rule["effects"])
    while stack:
        e = stack.pop(0)
        yield e
        if e.get("op") in ("check", "native_check", "opposed"):
            stack.extend(e.get("effects", []))
        for k in ("on_hit", "contact"):
            stack.extend(e.get(k, []) if isinstance(e.get(k), list) else [])


def _variable(rule, what):
    found, blocked = [], False
    for e in _effects(rule):
        if e.get("op") in VALUED and isinstance(e.get("value"), str):
            found.append(e)
        elif e.get("op") == "profile":
            blocked = True
    if blocked:
        raise Unsupported(f"{what}: attack-roll damage dice are rolled in the strike")
    if not found:
        raise Unsupported(f"{what}: no variable numeric effect")
    return found


def alter(rule, alterations, spell_level=None):
    """(altered rule, slot increase). ``alterations`` is a list of dicts
    {"op": <OPS>, ...}: "energy" names the new energy, "heighten" the new
    level ("to") and needs the spell's ``spell_level``."""
    rule = copy.deepcopy(rule)
    ops = [a["op"] for a in alterations]
    if len(set(ops)) != len(ops):
        raise ValueError("an alteration applies once")
    unknown = set(ops) - set(OPS)
    if unknown:
        raise ValueError("unknown alteration " + ", ".join(sorted(unknown)))
    increase = 0
    for a in alterations:
        op = a["op"]
        increase += SLOTS.get(op, 0)
        if op == "maximize":
            for e in _variable(rule, "maximize"):
                if "empower" in ops:
                    # The maximum plus half the normally rolled result.
                    e.update(empower=True, maximize=True)
                else:
                    e["value"] = _dice_max(e["value"])
        elif op == "empower":
            if "maximize" in ops:
                continue
            for e in _variable(rule, "empower"):
                e["empower"] = True
        elif op == "extend":
            hit = False
            for e in _effects(rule):
                if e.get("op") == "mod" and isinstance(e.get("turns"), int) and e.get("until") != "encounter":
                    e["turns"] *= 2
                    hit = True
                elif e.get("op") == "summon":
                    e["duration"] *= 2
                    hit = True
            if not hit:
                raise Unsupported("extend: no duration in rounds")
        elif op == "enlarge":
            hit = False
            for e in _effects(rule):
                if "max_range" in e:
                    e["max_range"] *= 2
                    hit = True
            if not hit:
                raise Unsupported("enlarge: no close, medium or long range")
        elif op == "widen":
            hit = False
            for e in _effects(rule):
                for k in ("radius", "cone"):
                    if k in e:
                        e[k] *= 2
                        hit = True
            if not hit:
                raise Unsupported("widen: no burst, emanation, line or spread")
        elif op == "quicken":
            if rule.get("time") != "main":
                raise Unsupported("quicken: the casting time is not an action on the caster's turn")
            rule["time"] = "swift"
            for k in ("full_round", "provokes"):
                rule.pop(k, None)
        elif op == "silent":
            if not rule.pop("verbal", False):
                raise Unsupported("silent: no verbal component")
        elif op == "heighten":
            to = a.get("to")
            if type(spell_level) is not int or type(to) is not int or not spell_level < to <= 9:
                raise ValueError("heighten needs the spell's level and a higher level up to 9")
            raised = to - spell_level
            increase += raised
            hit = False
            for e in _effects(rule):
                if "dc" in e:
                    e["dc"] += raised
                    hit = True
            if not hit:
                raise Unsupported("heighten: no save DC depends on the spell's level")
        elif op == "energy":
            kind = a.get("energy")
            if kind not in ENERGIES:
                raise ValueError("energy substitution names acid, cold, electricity, fire or sonic")
            hit = False
            for e in _effects(rule):
                for field in ("kind", "damage_kind"):
                    if e.get(field) in ENERGIES:
                        old = e[field]
                        e[field] = kind
                        if old in e.get("spell", []):
                            e["spell"] = [kind if t == old else t for t in e["spell"]]
                        hit = True
            if not hit:
                raise Unsupported("energy substitution: no energy effect")
        elif op in ("dc", "penetration"):
            # Psionic Endowment: +N save DC; Power Penetration: +N on the
            # manifester level check against power resistance.
            value = a.get("value")
            if type(value) is not int or value < 1:
                raise ValueError(op + " needs a positive value")
            hit = False
            for e in _effects(rule):
                if op == "dc" and "dc" in e:
                    e["dc"] += value
                    hit = True
                if op == "penetration":
                    if e.get("sr"):
                        e["cl"] += value
                        hit = True
                    if "ray_cl" in e:
                        e["ray_cl"] += value
                        hit = True
            if not hit:
                raise Unsupported(op + ": no " + ("save DC" if op == "dc" else "spell resistance check"))
        elif op == "twin":
            rule["effects"] = rule["effects"] + copy.deepcopy(rule["effects"])
    return rule, increase
