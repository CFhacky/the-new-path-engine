"""Deterministic import of PRC8's psionic power scripts into engine rules.

Source: vendor/prc8/nwn/nwnprc/trunk (PRC8 for Neverwinter Nights, pinned in
vendor/prc8/UPSTREAM.json). A power is a spells.2da row whose ImpactScript is a
psionics/psi_pow_*.nss script. The converter parses that NWScript and runs it
with an abstract interpreter (prc8_psionics_lib/interp.py) for one concrete
manifestation: manifester level, chosen row, augmentation. Saves, touch
attacks and power resistance checks are forks; every path is replayed and the
effects each path applies are compared. The paths then map onto the engine's
effect vocabulary (scripts/abilities.py) through fixed idiom rules:

- MetaPsionicsDamage(manif, S, N, bonus, perDie) -> dice "NdS+K"
- EffectDamage(x, DAMAGE_TYPE_T) -> energy of type T (physical types apply DR)
- PRCGetReflexAdjustedDamage, or a save path that halves the damage -> save half
- a save path that applies nothing -> save negates
- PRCMyResistPower -> SR check at the psionic penetration (manifester level)
- PRCDoRangedTouchAttack / PRCDoMeleeTouchAttack + ApplyTouchAttackDamage ->
  touch attack profile (a ranged touch with power resistance is a ray)
- MyFirstObjectInShape(SHAPE_SPHERE / SHAPE_SPELLCONE, size, location) -> burst
  or cone
- EffectACIncrease / AttackIncrease / SavingThrowIncrease / DamageIncrease with
  a duration -> timed modifiers on the manifester
- EffectHeal -> heal
- PowerAugmentationProfile + manif.nTimesAugOptUsed_N -> the "augment" param;
  the power point cost is 2 x power level - 1 plus each option's cost
  (psi_inc_psifunc.nss and psi_inc_augment.nss)

Anything else is reported per entry with the missing primitive or idiom. No
prose is read: the only header lines used are the structured "Level:" and
"Manifesting Time:" fields of the script's own doc comment.

Usage:
    python scripts/importers/prc8_psionics.py [--json] [--markdown]
    python scripts/importers/prc8_psionics.py --compile "Mind Thrust" \
        --params '{"level": 5, "power_level": 1, "concentration": 8, "dc": 14, "augment": [2]}'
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
    from .prc8_psionics_lib import interp, nwscript
    from . import _skill_ids as skill_ids
else:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from prc8_psionics_lib import interp, nwscript
    import _skill_ids as skill_ids

NAME = "prc8_psionics"
ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor" / "prc8"
TRUNK = nwscript.TRUNK
SOURCE = "vendor/prc8/nwn/nwnprc/trunk/psionics/"
Unsupported = interp.Unsupported
POOL = "pp"
BOOKS = {"Expanded Psionics Handbook", "Complete Psionic"}


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


def _verified(rel):
    """Bytes of a vendored file, refused when they differ from the pin."""
    expected = upstream()["files"].get(rel)
    if expected is None:
        raise ValueError("unpinned vendored file " + rel)
    data = (VENDOR / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("vendored file changed " + rel)
    return data


# --------------------------------------------------------------------------
# 2da and TLK
# --------------------------------------------------------------------------

def read_2da(rel):
    lines = _verified(rel).decode("latin-1").splitlines()
    cols = lines[2].split()
    rows = {}
    for line in lines[3:]:
        parts = re.findall(r'"[^"]*"|\S+', line)
        if parts:
            rows[int(parts[0])] = dict(zip(cols, [p.strip('"') for p in parts[1:]]))
    return rows


TLK = "nwn/nwnprc/trunk/tlk/prc8_consortium.tlk.xml"
TLK_OFFSET = 0x01000000


@lru_cache(maxsize=1)
def tlk_names():
    """Short TLK entries (names). Descriptions are never read."""
    text = _verified(TLK).decode("latin-1")
    out = {}
    for m in re.finditer(r'<entry id="(\d+)"[^>]*>([^<\n]{1,80})</entry>', text):
        out[int(m[1])] = m[2]
    return out


@lru_cache(maxsize=1)
def spells_2da():
    return read_2da("nwn/nwnprc/trunk/2das/spells.2da")


def row_name(row):
    try:
        ref = int(row["Name"])
    except (KeyError, ValueError):
        return None
    return tlk_names().get(ref - TLK_OFFSET) if ref >= TLK_OFFSET else None


def key(name):
    name = name.casefold().replace("armour", "armor")
    return re.sub(r"[^a-z0-9]", "", name)


def keys(name):
    """Name keys, with "Charm, Psionic" also read as "Psionic Charm"."""
    out = {key(name)}
    if name.count(",") == 1:
        a, b = (x.strip() for x in name.split(","))
        out.add(key(b + " " + a))
    return out


HEADER_NAME = re.compile(r"@file\s*\n\s*\n?\s*([^\n]+)")
LEVEL_LINE = re.compile(r"^\s*Level:\s*([^\n]+)", re.M)
TIME_LINE = re.compile(r"^\s*Manifesting Time:\s*([^\n]+)", re.M)


@lru_cache(maxsize=1)
def powers():
    """Power name key -> power record: script, display name, the spells.2da
    rows (variants) that run it, and the structured header fields."""
    by_script = {}
    for idx, row in sorted(spells_2da().items()):
        script = row.get("ImpactScript", "")
        if not script.startswith("psi_pow_"):
            continue
        by_script.setdefault(script, []).append((idx, row))
    out = {}
    for script, rows in sorted(by_script.items()):
        rel = f"nwn/nwnprc/trunk/psionics/{script}.nss"
        if rel not in upstream()["files"]:
            continue
        text = _verified(rel).decode("latin-1")
        m = HEADER_NAME.search(text)
        title = m[1].strip() if m else row_name(rows[0][1]) or script
        level = LEVEL_LINE.search(text)
        time = TIME_LINE.search(text)
        variants = [dict(id=idx, label=row["Label"], name=row_name(row) or row["Label"],
                         range=row.get("Range"), master=row.get("Master"))
                    for idx, row in rows]
        record = dict(name=title, script=script, rel=rel, variants=variants,
                      levels=sorted({int(x) for x in re.findall(r"\b(\d)\b", level[1])})
                      if level else [],
                      time=time[1].strip() if time else None,
                      sha256=hashlib.sha256(text.encode("latin-1")).hexdigest())
        names = {title} | {v["name"] for v in variants}
        if len(variants) > 1:
            names |= {v["name"].split(",")[0].strip() for v in variants}
        for n in names:
            for k in keys(n):
                out.setdefault(k, record)
    return out


def find(name):
    for k in keys(name):
        rec = powers().get(k)
        if rec:
            return rec
    return None


# --------------------------------------------------------------------------
# Path analysis -> engine effects
# --------------------------------------------------------------------------

ENERGY = {"DAMAGE_TYPE_FIRE": "fire", "DAMAGE_TYPE_COLD": "cold", "DAMAGE_TYPE_ACID": "acid",
          "DAMAGE_TYPE_ELECTRICAL": "electricity", "DAMAGE_TYPE_SONIC": "sonic"}
# NWN's DAMAGE_TYPE_MAGICAL is untyped damage: no energy resistance applies.
UNTYPED = {"DAMAGE_TYPE_MAGICAL": "untyped", "DAMAGE_TYPE_UNTYPED": "untyped"}
PHYSICAL = {"DAMAGE_TYPE_BLUDGEONING", "DAMAGE_TYPE_PIERCING", "DAMAGE_TYPE_SLASHING"}
SAVES = {"SAVING_THROW_FORT": "fort", "SAVING_THROW_REFLEX": "ref", "SAVING_THROW_WILL": "will"}
# EffectConcealment(nPercentage[, nMissType]) is a miss chance on the holder
# (prc_inc_effect.nss:414-418), the engine's "concealment" modifier
# (abilities.CONCEALMENT_MOD).
BUFF_STATS = {"ACIncrease": "ac", "AttackIncrease": "accuracy", "DamageIncrease": "bonus",
              "Concealment": "concealment"}
# nwscript.nss EffectAbilityIncrease(nAbility, nModifyBy): one score's
# ability modifier (abilities.py ABILITIES).
ABILITY_STATS = {"ABILITY_STRENGTH": "str", "ABILITY_DEXTERITY": "dex", "ABILITY_CONSTITUTION": "con",
                 "ABILITY_INTELLIGENCE": "int", "ABILITY_WISDOM": "wis", "ABILITY_CHARISMA": "cha"}
DAMAGE_BONUS = re.compile(r"DAMAGE_BONUS_(\d+)$")
# Effect constructors with no engine operation: the gap names the primitive.
PRIMITIVE = {
    "Immunity": "condition immunity", "DamageImmunityIncrease": "damage immunity percentage",
    "DamageResistance": "energy resistance buff", "DamageReduction": "damage reduction buff",
    "TemporaryHitpoints": "temporary hit points", "Stunned": "stun condition",
    "Knockdown": "knockdown (prone) on a failed save",
    "Paralyze": "paralysis condition", "CutsceneParalyze": "paralysis condition",
    "CutsceneImmobilize": "immobilization", "Entangle": "entangle condition",
    "Blindness": "blindness condition", "Deaf": "deafness condition",
    "Confused": "confusion condition", "Charmed": "charm condition",
    "Dominated": "domination", "CutsceneDominated": "domination", "Frightened": "fear condition",
    "Shaken": "shaken condition", "Slow": "slow condition", "Haste": "haste",
    "Death": "instant death", "NegativeLevel": "negative levels",
    "Concealment": "concealment miss chance", "Invisibility": "invisibility",
    "Ethereal": "ethereal state", "CutsceneGhost": "ethereal state",
    "SpellImmunity": "immunity to named powers", "SpellResistanceIncrease": "spell resistance modifier",
    "MovementSpeedIncrease": "speed modifier", "MovementSpeedDecrease": "speed modifier",
    "Ultravision": "senses", "TrueSeeing": "senses", "SeeInvisible": "senses",
    "SpellFailure": "spell failure chance", "AreaOfEffect": "persistent area",
    "Petrify": "petrification", "TimeStop": "time stop", "SummonCreature": "summoning",
    "Polymorph": "polymorph", "Sanctuary": "sanctuary", "Regenerate": "fast healing",
    "Silence": "silence", "Disease": "disease", "Poison": "poison",
    "ModifyAttacks": "extra attacks", "DamageShield": "damage shield", "Darkness": "darkness",
    "Sleep": "sleep condition", "Turned": "turned condition", "Pacify": "pacify condition",
    "MissChance": "miss chance", "ACDecrease": "debuff with range", "AttackDecrease":
    "debuff with range", "SavingThrowDecrease": "debuff with range",
    "DamageDecrease": "debuff with range", "SavingThrowIncrease_typed": "save modifier vs a type",
    "Heal_other": "healing an ally at range", "Resurrection": "resurrection",
    "Curse": "curse", "Swarm": "swarm", "Appear": "appear", "Disappear": "disappear",
    "Hitpoints": "hit point modifier", "MaxHitpoints": "hit point modifier",
}
# A save of these NWN types succeeds automatically against an immune creature;
# an IMMUNITY_TYPE_ gate does the same. Both become the engine's effect
# condition, checked against the target sheet's effect_immunities.
SAVE_IMMUNITY = {"SAVING_THROW_TYPE_MIND_SPELLS": "IMMUNITY_TYPE_MIND_SPELLS",
                 "SAVING_THROW_TYPE_DEATH": "IMMUNITY_TYPE_DEATH",
                 "SAVING_THROW_TYPE_FEAR": "IMMUNITY_TYPE_FEAR",
                 "SAVING_THROW_TYPE_POISON": "IMMUNITY_TYPE_POISON",
                 "SAVING_THROW_TYPE_DISEASE": "IMMUNITY_TYPE_DISEASE",
                 "SAVING_THROW_TYPE_PARALYSE": "IMMUNITY_TYPE_PARALYSIS"}
IMMUNITY = {"IMMUNITY_TYPE_MIND_SPELLS": "mind_affecting"}
ACTION_TIMES = {"1 standard action": dict(time="main"),
                "1 swift action": dict(time="swift"),
                "1 full-round action": dict(time="main", full_round=True),
                "1 round": dict(time="main", full_round=True)}


def range_feet(letter, level):
    if letter == "S":
        return 25 + 5 * (level // 2)
    if letter == "M":
        return 100 + 10 * level
    if letter == "L":
        return 400 + 40 * level
    if letter in ("T", "P"):
        return None
    raise Unsupported("range " + str(letter))


def dice_text(value):
    if isinstance(value, interp.Dice):
        if value.halved:
            raise Unsupported("idiom: halved damage without a save")
        if not 1 <= value.n <= 99:
            raise Unsupported("idiom: dice count out of engine range", str(value.n))
        text = f"{value.n}d{value.sides}"
        if value.bonus:
            text += f"{value.bonus:+d}"
        return text
    if isinstance(value, int) and value >= 0:
        return value
    raise Unsupported("idiom: damage value", repr(value))


def _signature(run):
    return repr([(a["duration"], a["effects"], a["target"], a["seconds"], a.get("touch"))
                 for a in run.applied])


def _paths(runs):
    """Representative run per combination of known outcomes; fails on a
    branch that depends on something about the target the engine cannot see."""
    labels = []
    for run in runs:
        for label, _ in run.taken:
            if label.startswith("unknown:") and label not in labels:
                labels.append(label)
    for label in labels:
        sides = {True: set(), False: set()}
        for run in runs:
            for l, v in run.taken:
                if l == label:
                    sides[v].add(_signature(run))
                    break
        if sides[True] != sides[False]:
            raise Unsupported("idiom: branch on " + _unknown_tag(label[8:]))
    groups = {}
    for run in runs:
        known = tuple((l, v) for l, v in run.taken if not l.startswith("unknown:"))
        sig = _signature(run)
        prev = groups.get(known)
        if prev is not None and _signature(prev) != sig:
            label = next((l for l, _ in run.taken if l.startswith("unknown:")), "unknown:?")
            raise Unsupported("idiom: branch on " + _unknown_tag(label[8:]))
        groups.setdefault(known, run)
    return groups


def _unknown_tag(label):
    m = re.match(r"(?:not )?call (\w+)", label)
    return "call " + m[1] if m else label


def _decisions(groups):
    labels = Counter()
    for known in groups:
        for label in dict(known):
            labels[label.split(":")[0] + ":" + label.split(":", 2)[1]] += 0
    return labels


def _best(groups):
    """The path where every target reaction favours the power."""
    def favourable(known):
        return all(v is False for _, v in known)
    full = [run for known, run in groups.items() if favourable(known)]
    return full[0]


def _flip(groups, prefix):
    """Paths where the first decision with this prefix goes against the
    power and every other decision is favourable."""
    out = []
    for known, run in groups.items():
        flips = [l for l, v in known if v is True]
        if len(flips) == 1 and flips[0].startswith(prefix):
            out.append((flips[0], run))
    return out


def analyse(record, setup):
    program = nwscript.parse_file(TRUNK / "psionics" / (record["script"] + ".nss"))
    runs = interp.explore(program, setup)
    groups = _paths(runs)
    best = _best(groups)
    if not best.applied:
        calls = [c for c in best.unknown_calls if not c.startswith(("Get", "PRCGet"))]
        if calls:
            raise Unsupported("idiom: unmodelled call " + calls[0])
        if best.locals:
            raise Unsupported("idiom: state kept in a local variable for other scripts")
        branches = [l for r in runs for l, _ in r.taken if l.startswith("unknown:")]
        if branches:
            raise Unsupported("idiom: branch on " + _unknown_tag(branches[0][8:]))
        if best.unknown_calls:
            raise Unsupported("idiom: unmodelled call " + best.unknown_calls[0])
        raise Unsupported("idiom: no effect applied to a creature")
    if any(a.get("later") for a in best.applied):
        raise Unsupported("needs primitive: effect repeating on later rounds")
    for prefix in ("pr:", "touch:", "immune:"):
        for label, run in _flip(groups, prefix):
            if run.applied:
                raise Unsupported("idiom: effect despite " + {
                    "pr:": "power resistance", "touch:": "a missed touch attack",
                    "immune:": "immunity"}[prefix])
    immune = sorted({l for k in groups for l, _ in k if l.startswith("immune:")})
    pr = sorted({l for k in groups for l, _ in k if l.startswith("pr:")})
    touch = sorted({l for k in groups for l, _ in k if l.startswith("touch:")})
    saves = sorted({l for k in groups for l, _ in k if l.startswith("save:")})
    if len(pr) > 1 or len(touch) > 1:
        raise Unsupported("idiom: more than one resistance check or touch attack")
    if len(saves) > 1:
        raise Unsupported("idiom: more than one saving throw")
    save = None
    if saves:
        flipped = _flip(groups, "save:")
        if not flipped:
            raise Unsupported("idiom: save with no separate outcome")
        _, saved = flipped[0]
        kind, dc, sub = saves[0].split(":")[1:]
        if sub in SAVE_IMMUNITY:
            immune.append("immune:" + SAVE_IMMUNITY[sub])
        if kind not in SAVES:
            raise Unsupported("idiom: saving throw " + kind)
        if not saved.applied:
            save = dict(save=SAVES[kind], dc=int(dc), half=False)
        elif _halved(best.applied) == _signature(saved):
            save = dict(save=SAVES[kind], dc=int(dc), half=True)
        elif _signature(saved) == _signature(best):
            save = None
        else:
            raise Unsupported("idiom: partial save (effect on a successful save)")
    conditions = sorted({IMMUNITY.get(l[7:], l[7:].removeprefix("IMMUNITY_TYPE_").lower())
                         for l in immune})
    if len(conditions) > 1:
        raise Unsupported("idiom: more than one immunity gate")
    return dict(condition=conditions[0] if conditions else None, applied=best.applied, pr=int(pr[0].split(":")[1]) if pr else None,
                touch=touch[0].split(":")[1] if touch else None, save=save,
                pp_cost=best.pp_cost,
                calls=[c for c in best.unknown_calls if not c.startswith(("Get", "PRCGet"))])


def _halved(applied):
    out = []
    for a in applied:
        effects = []
        for e in a["effects"]:
            if e.name == "Damage" and isinstance(e.args[0], interp.Dice):
                d = e.args[0]
                e = interp.Eff("Damage", (interp.Dice(d.n, d.sides, d.bonus, True),) + e.args[1:])
            effects.append(e)
        out.append(dict(a, effects=effects))
    class R:  # noqa: E306 - a stand-in run for _signature
        applied = out
    return _signature(R)


def _sym(x):
    return getattr(x, "name", repr(x))


def _skill_arg(x):
    """A skill argument as a SKILL_* constant name or a 2da row."""
    return x if isinstance(x, int) else _sym(x)


def _primitive(effect):
    return "needs primitive: " + PRIMITIVE.get(effect.name, "effect " + effect.name)


def compile_effects(record, variant, setup, attack, rule_name):
    path = analyse(record, setup)
    level = setup["level"]
    reach = range_feet(variant["range"], level)
    applied = path["applied"]
    names = [e.name for a in applied for e in a["effects"]]
    for a in applied:
        for e in a["effects"]:
            if e.name not in ("Damage", "Heal", "SavingThrowIncrease", "SkillIncrease", "SkillDecrease",
                              "AbilityIncrease", "AbilityDecrease", "Dazed") and e.name not in BUFF_STATS:
                raise Unsupported(_primitive(e))
    save, pr = path["save"], path["pr"]
    if "Dazed" in names:
        return _dazed(applied, names, path, attack, rule_name)
    if path["condition"] and not set(names) <= {"Damage"}:
        raise Unsupported("idiom: immunity gate on a beneficial power")
    if set(names) <= {"Damage"}:
        if len(applied) != 1 or len(applied[0]["effects"]) != 1:
            raise Unsupported("idiom: more than one damage packet")
        app = applied[0]
        value, dtype = app["effects"][0].args[:2]
        dtype = _sym(dtype)
        ref = None
        if isinstance(value, interp.RefAdj):
            ref = value
            value = value.value
            if save is not None:
                raise Unsupported("idiom: reflex adjustment under another save")
            save = dict(save="ref", dc=ref.dc, half=True)
        dice = dice_text(value)
        if dtype in ENERGY:
            kind = ENERGY[dtype]
        elif dtype in UNTYPED:
            kind = UNTYPED[dtype]
        elif dtype in PHYSICAL:
            kind = "physical"
        else:
            raise Unsupported("needs primitive: damage type " + dtype.removeprefix("DAMAGE_TYPE_")
                              .lower())
        if path["touch"]:
            if save is not None:
                raise Unsupported("idiom: touch attack with a saving throw")
            if path["condition"]:
                raise Unsupported("idiom: immunity gate on an attack profile")
            if not isinstance(dice, str):
                raise Unsupported("idiom: flat touch damage")
            if kind == "untyped":
                raise Unsupported("needs primitive: untyped damage on an attack profile")
            if type(attack) is not int:
                raise ValueError("explicit touch attack bonus required")
            effect = dict(op="profile", accuracy=attack, dice=dice, touch=True, fury=False)
            if kind != "physical":
                effect["damage_kind"] = kind
            if path["touch"] == "ranged":
                if reach is None:
                    raise Unsupported("idiom: ranged touch without range")
                effect.update(ranged=True, max_range=reach, shoot_into_melee=True)
                if pr is not None:
                    effect["ray_cl"] = pr
                return [effect], {}, "single enemy ranged touch"
            if pr is not None:
                raise Unsupported("idiom: power resistance on a melee touch attack")
            return [effect], {}, "single enemy melee touch"
        if attack is not None:
            raise ValueError("this power does not use an attack bonus")
        effect = dict(op="energy", value=dice, kind=kind, target="other")
        if path["condition"]:
            effect["condition"] = path["condition"]
        if pr is not None:
            effect.update(sr=True, cl=pr)
        if save:
            effect.update(save=save["save"], dc=save["dc"])
            if save["half"]:
                effect["half"] = True
        rule = dict(needs_sight=True)
        target = app["target"]
        if isinstance(target, interp.Obj) and target.name == "area":
            shape, feet, center = target.shape
            if shape == "SHAPE_SPELLCONE":
                effect["cone"] = int(feet)
                return [effect], rule, "visible aim anchor, three-dimensional cone"
            if shape != "SHAPE_SPHERE":
                raise Unsupported("needs primitive: area shape " + shape.removeprefix("SHAPE_")
                                  .lower())
            if feet != int(feet):
                raise Unsupported("idiom: fractional radius")
            if center == "self" or reach is None:
                effect["radius"] = int(feet)
                return [effect], rule, "burst centred on the manifester"
            effect.update(radius=int(feet), center="other", max_range=reach)
            return [effect], rule, "burst centred on a visible enemy in range"
        if target != interp.TARGET:
            raise Unsupported("idiom: damage target " + repr(target))
        if reach is None:
            raise Unsupported("idiom: touch power with a save and no attack roll")
        effect["max_range"] = reach
        return [effect], rule, "single visible enemy in range"
    if path["touch"] or pr is not None or save is not None:
        raise Unsupported("idiom: beneficial power with a save, touch or resistance check")
    if attack is not None:
        raise ValueError("this power does not use an attack bonus")
    on_self = all(a["target"] in (interp.SELF, interp.TARGET) for a in applied)
    if not on_self:
        raise Unsupported("idiom: effect target")
    if any(a["target"] == interp.TARGET for a in applied) and variant["range"] not in ("P", "T"):
        raise Unsupported("idiom: buff on an ally at range")
    if set(names) == {"Heal"}:
        if len(names) != 1 or applied[0]["duration"] != "DURATION_TYPE_INSTANT":
            raise Unsupported("idiom: healing shape")
        return ([dict(op="heal", value=dice_text(applied[0]["effects"][0].args[0]))],
                dict(living_self=True), "willing living manifester only")
    if "Heal" in names:
        raise Unsupported("idiom: healing with other effects")
    effects = []
    for a in applied:
        if a["duration"] != "DURATION_TYPE_TEMPORARY":
            raise Unsupported("idiom: buff duration " + str(a["duration"]).lower())
        seconds = a["seconds"]
        if not isinstance(seconds, (int, float)) or seconds <= 0 or seconds % 6:
            raise Unsupported("idiom: buff duration in seconds", repr(seconds))
        rounds = int(seconds // 6)
        for e in a["effects"]:
            if e.name == "SavingThrowIncrease":
                which, value = _sym(e.args[0]), e.args[1]
                if len(e.args) > 2 and _sym(e.args[2]) != "SAVING_THROW_TYPE_ALL":
                    raise Unsupported(_primitive(interp.Eff("SavingThrowIncrease_typed", ())))
                stats = (["fort", "ref", "will"] if which == "SAVING_THROW_ALL"
                         else [SAVES.get(which)])
                if None in stats:
                    raise Unsupported("idiom: save selector " + which)
            elif e.name in ("SkillIncrease", "SkillDecrease"):
                # EffectSkillIncrease/Decrease(nSkill, nValue): skills.2da row
                # or SKILL_* constant (_skill_ids.prc8).
                try:
                    stats = [skill_ids.stat(skill_ids.prc8(_skill_arg(e.args[0])))]
                except skill_ids.UnknownSkill as exc:
                    raise Unsupported(exc.tag) from None
                value = e.args[1] if len(e.args) > 1 else None
                if isinstance(value, int) and e.name == "SkillDecrease":
                    value = -value
            elif e.name in ("AbilityIncrease", "AbilityDecrease"):
                stats = [ABILITY_STATS.get(_sym(e.args[0]))]
                if None in stats:
                    raise Unsupported("idiom: ability selector " + str(_sym(e.args[0])))
                value = e.args[1] if e.name == "AbilityIncrease" else (
                    -e.args[1] if isinstance(e.args[1], int) else e.args[1])
            elif e.name == "DamageIncrease":
                m = DAMAGE_BONUS.match(_sym(e.args[0]))
                if not m:
                    raise Unsupported("needs primitive: dice damage bonus")
                value, stats = int(m[1]), ["bonus"]
            else:
                value, stats = e.args[0], [BUFF_STATS[e.name]]
                if e.name == "Concealment" and len(e.args) > 1 and e.args[1] != 0 and \
                        _sym(e.args[1]) != "MISS_CHANCE_TYPE_NORMAL":
                    raise Unsupported("needs primitive: miss chance against one attack kind")
                if e.name == "AttackIncrease" and len(e.args) > 1 and \
                        _sym(e.args[1]) != "ATTACK_BONUS_MISC":
                    raise Unsupported("idiom: attack bonus for one hand")
            if not isinstance(value, int):
                raise Unsupported("idiom: modifier value", repr(value))
            for stat in stats:
                effects.append(dict(op="mod", stat=stat, value=value, until="end",
                                    turns=rounds, group=f"prc8.{rule_name}.{stat}"))
    if not effects:
        raise Unsupported("idiom: no effect applied to a creature")
    groups = Counter(e["group"] for e in effects)
    if any(n > 1 for n in groups.values()):
        raise Unsupported("idiom: two modifiers to one statistic")
    return effects, {}, "manifester only (touch powers applied to the manifester)"


def _dazed(applied, names, path, attack, rule_name):
    """EffectDazed on the power's one target: no actions, no AC change
    (nwscript EffectDazed), the engine's "dazed" modifier (abilities.DAZED)
    for the stated rounds, behind the power's save, power resistance and
    immunity gate."""
    if set(names) != {"Dazed"}:
        raise Unsupported("idiom: dazed with other effects")
    if path["calls"]:
        # A call the tracer does not model may change the creature too
        # (Ego Whip's ApplyAbilityDamage): never convert around it.
        raise Unsupported("idiom: unmodelled call " + path["calls"][0])
    if attack is not None:
        raise ValueError("this power does not use an attack bonus")
    if path["touch"]:
        raise Unsupported("idiom: dazed delivered by a touch attack")
    if any(a["target"] != interp.TARGET for a in applied):
        raise Unsupported("needs primitive: modifier over an area")
    if len(applied) != 1 or applied[0]["duration"] != "DURATION_TYPE_TEMPORARY":
        raise Unsupported("idiom: dazed duration")
    seconds = applied[0]["seconds"]
    if not isinstance(seconds, (int, float)) or seconds <= 0 or seconds % 6:
        raise Unsupported("idiom: dazed duration in seconds", repr(seconds))
    effect = dict(op="mod", stat="dazed", value=1, target="other", until="end",
                  turns=int(seconds // 6), group=f"prc8.{rule_name}.dazed")
    if path["condition"]:
        effect["condition"] = path["condition"]
    if path["pr"] is not None:
        effect.update(sr=True, cl=path["pr"])
    save = path["save"]
    if save is not None:
        if save["half"]:
            raise Unsupported("idiom: halved dazed")
        effect.update(save=save["save"], dc=save["dc"])
    return [effect], dict(needs_sight=True), "single visible enemy"


# --------------------------------------------------------------------------
# Cast contract
# --------------------------------------------------------------------------

def _variant(record, variant):
    if variant is None:
        return record["variants"][0]
    for v in record["variants"]:
        if variant in (v["label"], v["name"], v["id"]):
            return v
    raise KeyError(f"{record['name']} has no variant {variant}")


def compile_power(name, level, *, power_level, concentration, augment=(), attack=None,
                  dc=None, variant=None, pool=POOL):
    """The D35E cast contract with a power point pool: explicit manifester
    level, power level (one of the levels the script lists), Concentration,
    augmentation uses per option, and an attack bonus or base save DC (10 +
    power level + key ability modifier) when the power needs one. The power
    point cost is computed from the script. Raises Unsupported for gaps."""
    record = find(name)
    if record is None:
        raise KeyError(f"no PRC8 power {name}")
    if type(level) is not int or level < 1:
        raise ValueError("invalid manifester level")
    if type(power_level) is not int or power_level not in record["levels"]:
        raise ValueError(f"power level must be one of {record['levels']}")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if isinstance(augment, int):
        augment = [augment]
    augment = list(augment)
    if len(augment) > 5 or any(type(n) is not int or n < 0 for n in augment):
        raise ValueError("augment is up to five non-negative use counts")
    if not isinstance(pool, str) or not pool:
        raise ValueError("pool names a power point pool")
    timing = ACTION_TIMES.get((record["time"] or "").casefold())
    if timing is None:
        raise Unsupported("manifesting time " + (record["time"] or "missing"))
    chosen = _variant(record, variant)
    base_cost = 2 * power_level - 1
    setup = dict(level=level, spell_id=chosen["id"], augment=augment, base_cost=base_cost,
                 dc=dc if type(dc) is int else 0)
    rule_name = " ".join(record["name"].casefold().split())
    effects, extra, scope = compile_effects(record, chosen, setup, attack, rule_name)
    uses_dc = any("save" in e for e in effects)
    if uses_dc and type(dc) is not int:
        raise ValueError("saving throw power requires an explicit base save DC")
    if not uses_dc and dc is not None:
        raise ValueError("this power does not accept a save DC")
    if uses_dc:
        # The DC was run through the script; re-run is unnecessary because the
        # setup carried the caller's DC. Integer check only.
        pass
    cost = base_cost + sum(n * c for n, c in zip(augment, _profile_costs(record, setup)))
    if cost > level:
        raise ValueError(f"power point cost {cost} exceeds manifester level {level}")
    rule = dict(manual=True, cost={pool: cost}, **timing)
    if timing["time"] == "main":
        rule["provokes"] = "cast a spell (1 action casting time)"
    rule.update(extra)
    rule["effects"] = effects
    receipt = dict(
        name=record["name"], variant=chosen["name"], level=level, power_level=power_level,
        augment=augment, pp=cost, rounds=max([e.get("turns", 0) for e in effects] or [0]),
        source=SOURCE + record["script"] + ".nss@" + upstream()["commit"][:12],
        sha256=record["sha256"], spells_2da_row=chosen["id"], activation="power",
        concentration=concentration, scope=scope,
    )
    return rule, receipt


def _profile_costs(record, setup):
    program = nwscript.parse_file(TRUNK / "psionics" / (record["script"] + ".nss"))
    run = interp.explore(program, dict(setup, augment=[]))[0]
    profile = run.profile or (0,) * 11
    return [profile[1 + 2 * k] for k in range(5)]


def casting(receipt):
    """The report's casting record (roster actor "spells") a provoking power
    needs for Concentration: power level and Concentration bonus."""
    return dict(level=receipt["power_level"], concentration=receipt["concentration"])


def expand(sheet):
    """Replace a sheet's {"prc8_psionics": name, "params": {...}} abilities
    with compiled rules, returning (sheet, receipts). The sheet must declare
    the power point pool. Put casting(receipt) for each label in the compiled
    report's "castings", as d35e spells do."""
    receipts = []
    out = json.loads(json.dumps(sheet))
    for label, raw in list(out.get("abilities", {}).items()):
        if not (isinstance(raw, dict) and "prc8_psionics" in raw):
            continue
        if set(raw) - {"prc8_psionics", "params"}:
            raise ValueError("unexpected PRC8 power override")
        params = dict(raw.get("params", {}))
        level = params.pop("level")
        rule, receipt = compile_power(raw["prc8_psionics"], level, **params)
        out["abilities"][label] = rule
        receipts.append(dict(receipt, label=label))
    return out, receipts


# --------------------------------------------------------------------------
# Bulk conversion and Codex binding
# --------------------------------------------------------------------------

def sample_params(record, variant, augment=()):
    """Lowest manifester level that pays for the lowest listed power level,
    at least 5, plus fixture DC and attack values."""
    power_level = record["levels"][0] if record["levels"] else 1
    level = max(5, 2 * power_level - 1)
    params = dict(level=level, power_level=power_level, concentration=level + 3,
                  augment=list(augment), variant=variant["label"])
    return params


def convert_one(record):
    """First variant that converts, else the first variant's gap."""
    if not record["levels"]:
        return dict(name=record["name"], status="unsupported", tag="source: no level line")
    first = None
    for variant in record["variants"]:
        params = sample_params(record, variant)
        for attempt in ({}, dict(dc=13 + params["power_level"]), dict(attack=params["level"] // 2 + 2)):
            try:
                rule, receipt = compile_power(record["name"], **params, **attempt)
                _validate(rule)
                return dict(name=record["name"], status="converted", params=dict(params, **attempt),
                            rule=rule, receipt=receipt, kind=_kind(rule))
            except Unsupported as exc:
                first = first or dict(name=record["name"], status="unsupported", tag=exc.tag,
                                      detail=exc.detail)
                break
            except ValueError as exc:
                if "required" in str(exc) or "requires" in str(exc):
                    continue
                first = first or dict(name=record["name"], status="unsupported",
                                      tag="contract: " + str(exc))
                break
            except (nwscript.ParseError, RecursionError) as exc:
                first = first or dict(name=record["name"], status="unsupported",
                                      tag="idiom: script syntax", detail=str(exc))
                break
    return first


def _kind(rule):
    ops = {e["op"] for e in rule["effects"]}
    e = rule["effects"][0]
    if "profile" in ops:
        return "ray" if e.get("ray_cl") else "touch"
    if "energy" in ops:
        if "cone" in e:
            return "cone"
        if "radius" in e:
            return "burst"
        return "save" if "save" in e else "bolt"
    return "heal" if "heal" in ops else "buff"


def _validate(rule):
    try:
        from scripts.abilities import validate_effect
    except ImportError:
        sys.path.insert(0, str(ROOT / "scripts"))
        from abilities import validate_effect
    for e in rule["effects"]:
        validate_effect(e, {POOL: {"max": 99}})


@lru_cache(maxsize=1)
def convert_all():
    seen, out = set(), []
    for record in powers().values():
        if record["script"] in seen:
            continue
        seen.add(record["script"])
        out.append(dict(convert_one(record), script=record["script"]))
    return out


@lru_cache(maxsize=1)
def _by_script():
    return {x["script"]: x for x in convert_all()}


def _row(edition, family, book, name):
    if edition != "35" or family != "power" or book not in BOOKS:
        return None
    record = find(name)
    return _by_script()[record["script"]] if record else None


def codex_converted(edition, family, book, name):
    row = _row(edition, family, book, name)
    return bool(row and row["status"] == "converted")


def codex_gap(edition, family, book, name):
    if edition != "35" or family != "power" or book not in BOOKS:
        return None
    row = _row(edition, family, book, name)
    if row is None:
        return "source: no PRC8 power script"
    if row["status"] == "converted":
        return None
    return row["tag"]


def summary(results):
    tags = Counter(x["tag"] for x in results if x["status"] != "converted")
    return dict(scripts=len(results), converted=sum(x["status"] == "converted" for x in results),
                gaps=tags.most_common())


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--json", action="store_true")
    p.add_argument("--compile")
    p.add_argument("--params", default="{}")
    args = p.parse_args()
    if args.compile:
        params = json.loads(args.params)
        level = params.pop("level")
        rule, receipt = compile_power(args.compile, level, **params)
        print(json.dumps(dict(rule=rule, receipt=receipt), indent=2))
        return
    results = convert_all()
    if args.json:
        print(json.dumps(results, indent=1, default=str))
    else:
        print(json.dumps(summary(results), indent=2))


if __name__ == "__main__":
    main()
