"""Deterministic import of ToEE / TemplePlus spell code into engine rules.

Sources (all vendored, read through pinned SHA-256 digests, never edited):

- vendor/templeplus/tpdatasrc: TemplePlus spell scripts (scr/SpellNNN -
  Name.py), spell metadata (rules/spells/NNN - Name.txt) and condition
  modifiers (scr/tpModifiers/*.py).
- vendor/toee-sagenlicht/Spell Compendium: Sagenlicht's Spell Compendium
  scripts, metadata and modifiers.
- vendor/opentemple/Core/Systems/D20/Conditions: OpenTemple's C# port of the
  base-game spell conditions (sp-Daze, sp-Bless, ...).

A spell script is traced, not executed (templeplus_lib/interp.py): at the
cast's caster level and save DC it yields damage, healing and condition
events, with saves and touch attacks as forks. This module maps those events
and the metadata (range, area, casting time, spell resistance) onto the
effect vocabulary of scripts/abilities.py with a fixed table of idioms:

    damage, no save                       -> energy
    save: success halves the same damage  -> energy save=<s> half
    reflex_save_and_damage(..Half..)      -> energy save=ref half
    save: success does nothing            -> <effect> save=<s>
    perform_touch_attack & D20CAF_HIT     -> profile touch (ranged if not Touch)
    condition_add_with_args("sp-X", id, rounds, ...)
                                          -> mod effects lasting <rounds>
    heal                                  -> heal (caster only)

Anything else raises Unsupported with the idiom or the missing engine
primitive, and is counted per entry. No prose is read.

Sheets use a converted spell through ``compile_spell`` (same cast contract
as scripts/d35e_import.py: caster level, spell level, Concentration, slot
cost, and an attack bonus or save DC when the spell needs one):

    rule, receipt = templeplus.compile_spell("Orb of Fire", 9, spell_level=4,
        concentration=12, cost={"slot4": 1}, attack=6, dc=17)
    sheet["abilities"]["Orb of Fire"] = rule

Usage: python scripts/importers/templeplus.py [--markdown] [--json]
"""

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from .templeplus_lib import conditions, interp, sources
else:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts.importers.templeplus_lib import conditions, interp, sources

NAME = "templeplus"
Unsupported = interp.Unsupported

ENERGY = {
    "D20DT_FIRE": "fire", "D20DT_COLD": "cold", "D20DT_ACID": "acid",
    "D20DT_ELECTRICITY": "electricity", "D20DT_SONIC": "sonic", "D20DT_FORCE": "force",
    # OpenTemple DamageType PositiveEnergy / NegativeEnergy
    # (Core/Systems/D20/DamageType.cs:22,25): the engine's "positive" and
    # "negative" energy kinds.
    "D20DT_POSITIVE_ENERGY": "positive", "D20DT_NEGATIVE_ENERGY": "negative",
}
PHYSICAL = {"D20DT_BLUDGEONING", "D20DT_PIERCING", "D20DT_SLASHING",
            "D20DT_BLUDGEONING_AND_PIERCING", "D20DT_PIERCING_AND_SLASHING",
            "D20DT_SLASHING_AND_BLUDGEONING", "D20DT_SLASHING_AND_BLUDGEONING_AND_PIERCING"}
SAVES = {"D20_Save_Fortitude": "fort", "D20_Save_Reflex": "ref", "D20_Save_Will": "will"}
HALF = {"DAMAGE_REDUCTION_HALF", 50}


# --------------------------------------------------------------------------
# Metadata
# --------------------------------------------------------------------------


def _one(meta, key, default=None):
    values = meta.get(key) or []
    return values[0] if values else default


def spell_range(meta, level):
    """Feet, "touch" or "personal"."""
    raw = (_one(meta, "Range") or "").strip()
    folded = raw.casefold()
    if folded == "close":
        return 25 + 5 * (level // 2)
    if folded == "medium":
        return 100 + 10 * level
    if folded == "long":
        return 400 + 40 * level
    if folded == "touch":
        return "touch"
    if folded in ("personal", "0"):
        return "personal"
    m = re.fullmatch(r"specified\s+(\d+)", folded)
    if m:
        return int(m[1])
    raise Unsupported("range " + (raw or "blank"))


def _int(text, default=0):
    m = re.match(r"\s*(\d+)", text or "")
    return int(m[1]) if m else default


def targeting(meta, level):
    """dict(shape=self|touch|single|burst_self|burst|cone, range, radius)."""
    mode = (_one(meta, "mode_Target") or "").strip()
    reach = spell_range(meta, level)
    radius = _int(_one(meta, "radius_Target"))
    flags = set(meta.get("flags_Target") or [])
    excludes = set(meta.get("exc_flags_Target") or [])
    if mode == "Personal":
        if "Radius" in flags and radius > 0 and "Self" in excludes:
            return dict(shape="burst_self", range=None, radius=radius)
        if reach != "personal":
            raise Unsupported("idiom: personal target mode with range " + str(reach))
        return dict(shape="self", range=None, radius=0)
    if mode in ("Single", "Ray"):
        if reach == "touch":
            return dict(shape="touch", range=None, radius=0)
        if reach == "personal":
            raise Unsupported("idiom: single target at personal range")
        return dict(shape="single", range=reach, radius=0)
    if mode == "Area":
        if radius <= 0:
            raise Unsupported("idiom: area without radius")
        if reach == "personal":
            return dict(shape="burst_self", range=None, radius=radius)
        if reach == "touch":
            raise Unsupported("idiom: area at touch range")
        return dict(shape="burst", range=reach, radius=radius)
    if mode == "Cone":
        if not isinstance(reach, int):
            raise Unsupported("idiom: cone without length")
        return dict(shape="cone", range=reach, radius=0)
    raise Unsupported("needs primitive: several chosen targets (" + (mode or "no mode") + ")")


def casting_rule(meta, cost):
    raw = (_one(meta, "Casting Time") or "").strip().casefold()
    rule = dict(manual=True, cost=dict(cost))
    if raw == "1 action":
        rule.update(time="main", provokes="cast a spell (1 action casting time)")
    elif raw == "full round":
        rule.update(time="main", full_round=True, provokes="cast a spell (1 action casting time)")
    elif raw == "swift action":
        # Swift-action spells do not provoke (Spell Compendium, casting time).
        rule.update(time="swift")
    else:
        raise Unsupported("casting time " + (raw or "blank"))
    if "V" in (meta.get("Component") or []):
        rule["verbal"] = True
    return rule


def spell_resistance(meta):
    raw = (_one(meta, "Spell Resistance") or "").strip().casefold()
    if raw in ("yes", "in-code"):
        return raw == "yes"
    if raw == "no":
        return False
    raise Unsupported("spell resistance " + raw)


# --------------------------------------------------------------------------
# Trace -> engine effects
# --------------------------------------------------------------------------


def damage_kind(dtype):
    name = getattr(dtype, "name", str(dtype))
    if name in ENERGY:
        return ENERGY[name]
    if name in PHYSICAL:
        return "physical"
    raise Unsupported("damage type " + name.removeprefix("D20DT_").casefold().replace("_", " "))


def save_kind(save):
    name = getattr(save, "name", str(save))
    if name not in SAVES:
        raise Unsupported("idiom: saving throw " + name)
    return SAVES[name]


def _reduction(value):
    return getattr(value, "name", value)


class Atom:
    """One effect on the target before engine encoding."""

    def __init__(self, kind, **kw):
        self.kind = kind
        self.__dict__.update(kw)
        self.save = kw.get("save")  # (save, half) or None

    def __repr__(self):
        return f"Atom({self.kind}, {self.__dict__})"


def condition_atom(event):
    args = event["args"]
    try:
        mods, source = conditions.modifiers(event["name"])
        values = [(stat, conditions.resolve(v, args)) for stat, v in mods]
    except conditions.Gap as exc:
        raise Unsupported(exc.tag) from None
    rounds = args[1] if len(args) > 1 else None
    if rounds == 0 and event["who"] == "caster":
        rounds = 1  # ToEE duration 0: the current round, to the end of this turn
    if not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1:
        raise Unsupported("idiom: condition duration the tracer cannot compute")
    return Atom("mods", mods=values, rounds=rounds, condition=event["name"], source=source,
                who=event["who"])


def atoms(events):
    """Flatten a traced event list into Atoms, matching save and attack
    forks against the fixed patterns."""
    out = []
    for e in events:
        if e["event"] == "damage":
            if e.get("save"):
                save, _, reduction, _ = e["save"]
                reduction = _reduction(reduction)
                if reduction == "D20_Save_Reduction_Half":
                    out.append(Atom("damage", dice=e["dice"], dtype=e["type"], who=e["who"],
                                    save=("ref", True)))
                elif reduction == "D20_Save_Reduction_None":
                    out.append(Atom("damage", dice=e["dice"], dtype=e["type"], who=e["who"],
                                    save=("ref", False)))
                else:
                    raise Unsupported("idiom: reflex_save_and_damage " + str(reduction))
                continue
            if _reduction(e["reduction"]) not in (100, "DAMAGE_REDUCTION_FULL"):
                raise Unsupported("idiom: reduced damage outside a save")
            out.append(Atom("damage", dice=e["dice"], dtype=e["type"], who=e["who"]))
        elif e["event"] == "condition":
            out.append(condition_atom(e))
        elif e["event"] == "heal":
            if e["subdual"]:
                continue  # one engine hit point pool: nonlethal healing is folded in
            out.append(Atom("heal", dice=e["dice"], who=e["who"]))
        elif e["event"] == "fork" and e["kind"] == "save":
            roll = e["roll"]
            kind = save_kind(roll.save)
            yes, no = e["yes"], e["no"]
            failed = atoms(no)
            if (len(yes) == 1 and _half(yes[0]) and len(failed) == 1 and failed[0].kind == "damage"
                    and not failed[0].save and yes[0]["dice"] == failed[0].dice
                    and yes[0]["type"] == failed[0].dtype and yes[0]["who"] == failed[0].who):
                failed[0].save = (kind, True)
                out += failed
                continue
            if (len(yes) == 1 and _half(yes[0]) and failed and failed[0].kind == "damage"
                    and yes[0]["dice"] == failed[0].dice):
                raise Unsupported("needs primitive: one save for damage and a condition")
            if not yes:
                for a in failed:
                    if a.save:
                        raise Unsupported("idiom: nested saves")
                    a.save = (kind, False)
                out += failed
                continue
            saved = atoms(yes)
            if (len(saved) == len(failed) == 1 and saved[0].kind == failed[0].kind == "damage"
                    and saved[0].dice == failed[0].dice and saved[0].dtype == failed[0].dtype
                    and _half(yes[0])):
                failed[0].save = (kind, True)
                out += failed
                continue
            raise Unsupported("idiom: save with an effect on success")
        elif e["event"] == "fork" and e["kind"] == "type":
            if e["who"] == "caster":
                raise Unsupported("idiom: creature type test on the caster")
            out.append(Atom("type", match=e["match"], yes=atoms(e["yes"]), no=atoms(e["no"]),
                            who=e["who"]))
        elif e["event"] == "fork" and e["kind"] == "attack":
            if e["no"]:
                raise Unsupported("idiom: effect on a missed touch attack")
            out.append(_hoist(Atom("attack", hit=atoms(e["yes"]), who=e["roll"].who)))
        else:
            raise Unsupported("idiom: event " + e["event"])
    return out


def _hoist(attack):
    """A touch attack whose hit is decided by the target's creature type
    (Searing Light, Spell412): the type is a diceless choice, so it is made
    before the attack roll, one touch attack per branch. A branch that does
    nothing on a hit would skip the roll, so it stays a gap."""
    if len(attack.hit) != 1 or attack.hit[0].kind != "type":
        return attack
    t = attack.hit[0]
    if not t.yes or not t.no:
        raise Unsupported("idiom: creature type test after a touch attack")
    return Atom("type", match=t.match, who=t.who,
                yes=[_hoist(Atom("attack", hit=t.yes, who=attack.who))],
                no=[_hoist(Atom("attack", hit=t.no, who=attack.who))])


def _as_caster(events):
    """A personal spell's target 0 is the caster."""
    out = []
    for e in events:
        e = dict(e)
        if e.get("who") == 0:
            e["who"] = "caster"
        if e["event"] == "fork":
            e["yes"], e["no"] = _as_caster(e["yes"]), _as_caster(e["no"])
        out.append(e)
    return out


def _half(event):
    return event.get("event") == "damage" and _reduction(event.get("reduction")) in HALF


def _mod_effects(atom, target, group, *, save=None, dc=None, sr=None, cl=None):
    out = []
    for stat, value in atom.mods:
        effect = dict(op="mod", stat=stat, value=value, until="end", turns=atom.rounds,
                      group=f"{group}.{stat}")
        if target == "other":
            effect["target"] = "other"
        out.append(effect)
    shared = {}
    if save:
        shared.update(save=save, dc=dc)
    if sr:
        shared.update(sr=True, cl=cl)
    if shared:
        if len(out) != 1:
            raise Unsupported("needs primitive: one save or SR roll for several modifiers")
        out[0].update(shared)
    return out


# Keys an area carries that a by_type branch, which replaces the effect
# on one target already chosen, does not (abilities.validate_type_filters).
PLACEMENT = ("radius", "center", "secondary", "limit")


def type_branch(match, yes, no):
    """Engine effects for a branch on the target's creature type.

    Only the matching branch acts: the effect with ``only``; only the other
    branch acts: ``except``; both act: the other branch is the effect and the
    matching one its ``by_type`` replacement (scripts/abilities.py)."""
    if not yes and not no:
        return []
    if len(yes) > 1 or len(no) > 1:
        raise Unsupported("needs primitive: several effects under a creature type branch")
    if not no or not yes:
        effect, key = (yes[0], "only") if yes else (no[0], "except")
        if set(effect) & {"only", "except", "by_type"}:
            raise Unsupported("idiom: nested creature type filters")
        return [dict(effect, **{key: dict(match)})]
    base, alt = no[0], dict(yes[0])
    if "cone" in base:
        raise Unsupported("needs primitive: creature type branch on a cone")
    if (base["op"] == "profile") != (alt["op"] == "profile") or alt.get("target") != base.get("target"):
        raise Unsupported("needs primitive: creature type branch between unlike effects")
    if set(alt) & {"only", "except", "by_type"} or set(base) & {"only", "except"}:
        raise Unsupported("idiom: nested creature type filters")
    for k in PLACEMENT:
        alt.pop(k, None)
    return [dict(base, by_type=[dict(match, effect=alt)] + base.get("by_type", []))]


def encode(spell, meta, trace, *, level, dc, attack):
    """(effects, rule extras, scope, needs_attack, needs_dc, range)."""
    shape = targeting(meta, level)
    sr = spell_resistance(meta)
    events = trace["cast"]
    if shape["shape"] == "self":
        events = _as_caster(events)
    flat = atoms(events)
    if trace["round"]:
        raise Unsupported("needs primitive: effect repeated each round")
    if not flat:
        raise Unsupported("needs primitive: no damage, healing or modifier in the script")
    group = "templeplus." + " ".join(spell["name"].casefold().split())
    effects, extra = [], {}
    uses_attack = uses_dc = False
    ranges = None
    self_spell = shape["shape"] == "self"
    touch_self = shape["shape"] == "touch" and all(a.kind in ("mods", "heal") and not a.save
                                                   for a in flat)
    def encode_atoms(flat):
        nonlocal uses_attack, uses_dc, ranges
        effects = []
        for a in flat:
            if a.kind == "type":
                effects += type_branch(a.match, encode_atoms(a.yes), encode_atoms(a.no))
                continue
            effects += encode_atom(a)
        return effects

    def encode_atom(a):
        nonlocal uses_attack, uses_dc, ranges
        effects = []
        on_self = a.who == "caster" or self_spell or touch_self
        if a.kind == "heal":
            if not on_self:
                raise Unsupported("needs primitive: healing another creature")
            effects.append(dict(op="heal", value=a.dice))
            extra["living_self"] = True
            return effects
        if a.kind == "mods":
            if on_self:
                if a.save:
                    raise Unsupported("idiom: save against a spell on the caster")
                effects += _mod_effects(a, "self", group)
                return effects
            if shape["shape"] not in ("single", "touch"):
                raise Unsupported("needs primitive: area modifier (mod with radius or cone)")
            save = a.save[0] if a.save else None
            uses_dc |= bool(save)
            effects += _mod_effects(a, "other", group, save=save, dc=dc,
                                    sr=sr, cl=level)
            extra["needs_sight"] = shape["shape"] == "single"
            ranges = shape["range"] if shape["shape"] == "single" else 5
            return effects
        if a.kind == "damage":
            if on_self:
                raise Unsupported("idiom: damage to the caster")
            kind = damage_kind(a.dtype)
            effect = dict(op="energy", value=a.dice, kind=kind, target="other")
            if sr:
                effect.update(sr=True, cl=level)
            if a.save:
                uses_dc = True
                effect.update(save=a.save[0], dc=dc)
                if a.save[1]:
                    effect["half"] = True
            s = shape["shape"]
            if s == "single":
                effect["max_range"] = shape["range"]
            elif s == "burst":
                effect.update(radius=shape["radius"], center="other", max_range=shape["range"])
            elif s == "burst_self":
                effect["radius"] = shape["radius"]
            elif s == "cone":
                effect["cone"] = shape["range"]
            else:
                raise Unsupported("needs primitive: touch damage without an attack roll")
            extra["needs_sight"] = True
            effects.append(effect)
            return effects
        if a.kind == "attack":
            if shape["shape"] not in ("single", "touch"):
                raise Unsupported("idiom: touch attack with an area")
            hit = list(a.hit)
            if not hit or hit[0].kind != "damage" or hit[0].save:
                raise Unsupported("needs primitive: touch attack without damage")
            first = hit.pop(0)
            kind = damage_kind(first.dtype)
            if isinstance(first.dice, int):
                raise Unsupported("idiom: flat touch damage")
            profile = dict(op="profile", accuracy=attack, dice=first.dice, touch=True, fury=False)
            if kind != "physical":
                profile["damage_kind"] = kind
            on_hit = []
            for h in hit:
                if h.kind == "damage" and not h.save:
                    raise Unsupported("needs primitive: second damage packet on a touch attack")
                if h.kind == "damage":
                    effect = dict(op="energy", value=h.dice, kind=damage_kind(h.dtype),
                                  target="other", save=h.save[0], dc=dc)
                    if h.save[1]:
                        effect["half"] = True
                    uses_dc = True
                    on_hit.append(effect)
                elif h.kind == "mods":
                    save = h.save[0] if h.save else None
                    uses_dc |= bool(save)
                    on_hit += _mod_effects(h, "other", group, save=save, dc=dc)
                else:
                    raise Unsupported("idiom: " + h.kind + " on a touch attack")
            if on_hit:
                profile["on_hit"] = on_hit
            if shape["shape"] == "single":
                profile.update(ranged=True, max_range=shape["range"], shoot_into_melee=True)
                if sr:
                    profile["ray_cl"] = level
            elif sr:
                raise Unsupported("needs primitive: spell resistance on a melee touch attack")
            uses_attack = True
            effects.append(profile)
            return effects
        raise Unsupported("idiom: atom " + a.kind)

    effects = encode_atoms(flat)
    if touch_self:
        scope = "caster only (touch spell applied to the caster)"
    elif self_spell:
        scope = "caster only"
    else:
        scope = {"single": "single visible enemy in range", "touch": "single enemy by touch",
                 "burst": "burst centred on a visible enemy in range",
                 "burst_self": "burst centred on the caster",
                 "cone": "visible aim anchor, three-dimensional cone"}[shape["shape"]]
    return effects, extra, scope, uses_attack, uses_dc, ranges


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------


def key(name):
    """Codex-comparable identity: case, punctuation, apostrophes and word
    order ignored ("Lesser Orb of Acid" == "Orb Of Acid, Lesser",
    "Herald's Call" == "Heralds Call")."""
    text = re.sub(r"['’`�]", "", name.casefold())
    return " ".join(sorted(re.sub(r"[^0-9a-z]+", " ", text).split()))


@lru_cache(maxsize=1)
def by_key():
    out = {}
    for spell in sources.spells().values():
        out.setdefault(key(spell["name"]), spell)
    return out


def lookup(name):
    spell = by_key().get(key(name))
    if spell is None:
        raise KeyError("no TemplePlus spell " + name)
    return spell


def book(spell, meta):
    """The Codex book a spell stands for: the metadata's ``source`` line;
    base-game (PHB) spells are the SRD."""
    raw = (_one(meta or {}, "source") or "").strip()
    if raw == "PHB" or (not raw and spell["number"] < 1000):
        return "SRD 3.5"
    if raw == "Spell Compendium" or (not raw and spell["script"][0] == "sagenlicht") or (
            not raw and 1050 <= spell["number"] < 1300):
        return "Spell Compendium"
    return raw or None


# D35E community record fields standing in for the ToEE base-game spell
# metadata (rules/spells/*.txt of the original game is not vendored).
D35E_RANGE = {"close": "Close", "medium": "Medium", "long": "Long", "touch": "Touch",
              "personal": "Personal"}
D35E_ACTIVATION = {("standard", 1): "1 action", ("round", 1): "Full Round",
                   ("swift", 1): "Swift Action"}
MANY_TARGETS = re.compile(r"/\s*(?:level|lvl)|creatures|targets|allies", re.I)


def _d35e():
    try:
        from scripts import d35e_import
    except ImportError:
        import d35e_import
    return d35e_import


def d35e_metadata(spell):
    """txt-style metadata from the D35E community record of an SRD spell
    with the same name, or None. Returns (meta, receipt)."""
    d = _d35e()
    entry = d.spells().get(d.rule_key(spell["name"]))
    if entry is None or entry.get("type") != "spell":
        return None
    data = entry["data"]
    units = (data.get("range") or {}).get("units")
    template = data.get("measureTemplate") or {}
    shape, size = template.get("type") or "", template.get("size") or 0
    meta = {}
    if units in D35E_RANGE:
        meta["Range"] = [D35E_RANGE[units]]
    elif units == "ft":
        meta["Range"] = ["Specified " + str((data.get("range") or {}).get("value") or "")]
    else:
        meta["Range"] = [str(units)]
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = 0
    if shape == "circle":
        meta.update(mode_Target=["Area"], radius_Target=[str(size)])
    elif shape == "cone":
        meta.update(mode_Target=["Cone"], Range=["Specified " + str(size)])
    elif shape:
        meta["mode_Target"] = ["template " + shape]
    elif units == "personal":
        meta["mode_Target"] = ["Personal"]
    elif MANY_TARGETS.search((data.get("target") or {}).get("value") or ""):
        meta["mode_Target"] = ["Multi"]
    else:
        meta["mode_Target"] = ["Single"]
    act = data.get("activation") or {}
    meta["Casting Time"] = [D35E_ACTIVATION.get((act.get("type"), act.get("cost")),
                                                f"{act.get('cost')} {act.get('type')}")]
    meta["Spell Resistance"] = ["Yes" if data.get("sr") else "No"]
    if (data.get("components") or {}).get("verbal"):
        meta["Component"] = ["V"]
    meta["Level"] = ["Any " + str(data.get("level") or 0)]
    meta["source"] = ["PHB"]
    receipt = dict(source=d.SOURCE + "spells.db@" + d.upstream()["commit"][:12],
                   sha256=d.record_digest(entry),
                   fields="range, measureTemplate, target, activation, sr, components, level")
    return meta, receipt


def spell_metadata(spell):
    """(meta, receipt) from the vendored txt, else from the D35E record for
    a base-game (PHB) spell, else (None, None)."""
    meta = sources.metadata(spell)
    if meta is not None:
        _, mroot, mrel = spell["meta"]
        return meta, dict(source=f"vendor/{mroot.name}/{mrel}", sha256=sources.digest(mroot, mrel))
    if spell["number"] < 1000:
        found = d35e_metadata(spell)
        if found:
            return found
    return None, None


def compile_spell(name, level, *, spell_level, concentration, cost, attack=None, dc=None):
    """Same contract as scripts/d35e_import.compile_spell. Returns (rule,
    receipt). Raises Unsupported for gaps. A ranged spell that applies a
    modifier records its range in receipt["ranges"]; the roster enforces it
    through the unit's ``ranges`` entry."""
    spell = lookup(name)
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(spell_level) is not int or not 0 <= spell_level <= 9:
        raise ValueError("invalid effective spell level")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if not isinstance(cost, dict) or not cost or any(
        type(n) is not int or n < 1 for n in cost.values()
    ):
        raise ValueError("explicit positive casting cost required")
    meta, meta_receipt = spell_metadata(spell)
    if meta is None:
        raise Unsupported("source: no vendored spell metadata (range, area)")
    rule = casting_rule(meta, cost)
    # The first tree's script that converts; the first tree's gap otherwise.
    first_gap = None
    for script in [spell["script"], *spell["alternatives"]]:
        text = sources.script_text(spell, script)
        if "Projectile" in meta:
            projectile = (_one(meta, "Projectile") or "No").strip().casefold() == "yes"
        else:
            projectile = interp.has_body(text, "OnEndProjectile")
        try:
            trace = interp.trace(text, caster_level=level,
                                 dc=dc if dc is not None else 10 + spell_level,
                                 spell_level=spell_level, projectile=projectile,
                                 target_is_caster=targeting(meta, level)["shape"] == "self")
            effects, extra, scope, uses_attack, uses_dc, ranges = encode(
                spell, meta, trace, level=level, dc=dc, attack=attack)
            break
        except Unsupported as exc:
            first_gap = first_gap or exc
    else:
        raise first_gap
    if uses_attack and type(attack) is not int:
        raise ValueError("explicit touch attack bonus required")
    if not uses_attack and attack is not None:
        raise ValueError("this spell does not use an attack bonus")
    if uses_dc and type(dc) is not int:
        raise ValueError("saving throw spell requires an explicit save DC")
    if not uses_dc and dc is not None:
        raise ValueError("this spell does not accept a save DC")
    rule.update(extra)
    rule["effects"] = effects
    label, vroot, rel = script
    receipt = dict(
        name=spell["name"],
        number=spell["number"],
        level=level,
        source=f"vendor/{vroot.name}/{rel}@{sources.commit(vroot)[:12]}",
        sha256=sources.digest(vroot, rel),
        activation="spell",
        spell_level=spell_level,
        concentration=concentration,
        scope=scope,
    )
    receipt["metadata"] = meta_receipt
    if ranges:
        receipt["ranges"] = ranges
    return rule, receipt


def casting(receipt):
    """The report's casting record for a compiled spell (as abilities.py
    records for D35E spells)."""
    return dict(level=receipt["spell_level"], concentration=receipt["concentration"])


def sample_params(spell, meta, level=None):
    """Representative cast: caster level max(5, 2*spell level - 1), DC
    13 + spell level, touch attack level//2 + 2. Spell level is the lowest
    class level in the metadata."""
    levels = [int(v.split()[-1]) for v in (meta or {}).get("Level", [])
              if v.split() and v.split()[-1].isdigit() and int(v.split()[-1]) <= 9]
    spell_level = min(levels) if levels else 1
    level = level or max(5, 2 * spell_level - 1)
    return dict(level=level, spell_level=spell_level, concentration=level + 3,
                cost={"slot1": 1}, attack=level // 2 + 2, dc=13 + spell_level)


def _compile_sample(spell, meta, level=None):
    params = sample_params(spell, meta, level)
    for drop in ((), ("attack",), ("dc",), ("attack", "dc")):
        trial = {k: v for k, v in params.items() if k not in drop}
        try:
            rule, receipt = compile_spell(spell["name"], **trial)
            return trial, rule, receipt
        except ValueError as exc:
            if isinstance(exc, Unsupported):
                raise
            last = exc
    raise last


def _validate(rule):
    try:
        from scripts.abilities import validate_effect
    except ImportError:
        from abilities import validate_effect
    for e in rule["effects"]:
        validate_effect(e, {"slot1"})


@lru_cache(maxsize=None)
def convert_spells(level=None):
    """Every vendored spell: converted, or tagged with its gap."""
    out = []
    for number, spell in sorted(sources.spells().items()):
        entry = dict(name=spell["name"], number=number, tree=spell["script"][0])
        try:
            meta = spell_metadata(spell)[0]
            entry["book"] = book(spell, meta)
            params, rule, receipt = _compile_sample(spell, meta, level)
            _validate(rule)
            entry.update(status="converted", params=params, rule=rule, receipt=receipt)
        except Unsupported as exc:
            entry.update(status="unsupported", tag=exc.tag, detail=exc.detail)
        except ValueError as exc:
            entry.update(status="unsupported", tag="engine validation", detail=str(exc))
        out.append(entry)
    return tuple(out)


# --------------------------------------------------------------------------
# Codex binding
# --------------------------------------------------------------------------

SPELL_FAMILIES = {"spell"}


@lru_cache(maxsize=1)
def _index():
    """(book, key) -> entry for every vendored spell, converted or not."""
    out = {}
    for entry in convert_spells():
        out.setdefault((entry.get("book"), key(entry["name"])), entry)
    return out


def _covered_elsewhere(family, book_name, name):
    try:
        from scripts import d35e_import
    except ImportError:
        import d35e_import
    return d35e_import.codex_converted(family, book_name, name)


def codex_converted(edition, family, book_name, name):
    if edition != "35" or family not in SPELL_FAMILIES:
        return False
    entry = _index().get((book_name, key(name)))
    if not entry or entry["status"] != "converted":
        return False
    return not _covered_elsewhere(family, book_name, name)


def codex_gap(edition, family, book_name, name):
    if edition != "35" or family not in SPELL_FAMILIES:
        return None
    entry = _index().get((book_name, key(name)))
    if not entry or entry["status"] == "converted":
        return None
    return entry["tag"]


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def summary(results):
    counts = Counter(x["status"] for x in results)
    tags = Counter(x["tag"] for x in results if x["status"] != "converted")
    return counts, tags


def convert_conditions():
    return conditions.convert_all()


def compile_condition(name, *, args=(), rounds=None):
    """An ``initial`` rule holding a converted sp-* condition's modifiers,
    for a sheet whose creature starts the fight under it. ``args`` are the
    condition_add_with_args arguments (spell id, duration, value ...);
    ``rounds`` None lasts the encounter. Raises Unsupported."""
    try:
        mods, source = conditions.modifiers(name)
        values = [(stat, conditions.resolve(v, list(args))) for stat, v in mods]
    except conditions.Gap as exc:
        raise Unsupported(exc.tag) from None
    group = "templeplus." + " ".join(name.casefold().split())
    effects = []
    for stat, value in values:
        effect = dict(op="mod", stat=stat, value=value, group=f"{group}.{stat}")
        if rounds is None:
            effect["until"] = "encounter"
        else:
            effect.update(until="end", turns=rounds)
        effects.append(effect)
    tree, rel, digest = source
    root = sources.OPENTEMPLE if tree == "opentemple" else (
        sources.SAGENLICHT if tree == "sagenlicht" else sources.TEMPLEPLUS)
    receipt = dict(name=name, source=f"vendor/{root.name}/{rel}@{sources.commit(root)[:12]}",
                   sha256=digest, activation="condition")
    return dict(time="initial", effects=effects), receipt


def markdown():
    spells = convert_spells()
    conds = convert_conditions()
    counts, tags = summary(spells)
    ccounts, ctags = summary(conds)
    lines = ["| Source | Entries | Converted | Gap |", "|---|---:|---:|---:|"]
    for tree in [t[0] for t in sources.TREES]:
        rows = [x for x in spells if x["tree"] == tree]
        if rows:
            ok = sum(x["status"] == "converted" for x in rows)
            lines.append(f"| spells ({tree}) | {len(rows)} | {ok} | {len(rows) - ok} |")
    lines.append(f"| sp-* conditions | {len(conds)} | {ccounts['converted']} | "
                 f"{len(conds) - ccounts['converted']} |")
    lines += ["", "| Rank | Spell gap | Entries | Examples |", "|---:|---|---:|---|"]
    examples = {}
    for x in spells:
        if x["status"] != "converted":
            examples.setdefault(x["tag"], []).append(x["name"])
    for rank, (tag, n) in enumerate(tags.most_common(15), 1):
        lines.append(f"| {rank} | {tag} | {n} | {'; '.join(sorted(examples[tag])[:4])} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.markdown:
        print(markdown())
        return
    results = convert_spells()
    if args.json:
        print(json.dumps([{k: v for k, v in x.items() if k != "rule"} for x in results],
                         indent=1, default=str))
        return
    counts, tags = summary(results)
    print(dict(counts))
    for tag, n in tags.most_common(25):
        print(f"{n:4} {tag}")


if __name__ == "__main__":
    main()
