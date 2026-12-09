"""Map the applications a spell script makes (interp.py) onto engine rules in
the scripts/abilities.py effect vocabulary.

Every mapping here is a fixed idiom rule, for example "damage applied to an
area-loop creature, with PRCGetReflexAdjustedDamage, under PRCDoResistSpell
becomes energy with radius, save ref, half and sr". Anything else raises
Unsupported with the idiom or primitive it lacks.
"""

from . import interp, sources
from .interp import Dice, Loc, Obj, Saved, Scaled, Sym, U

try:
    from .. import _skill_ids as skill_ids
except ImportError:
    import _skill_ids as skill_ids


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag if not detail else f"{tag}: {detail}")
        self.tag = tag
        self.detail = detail


ENERGY = {
    "DAMAGE_TYPE_FIRE": "fire", "DAMAGE_TYPE_COLD": "cold", "DAMAGE_TYPE_ACID": "acid",
    "DAMAGE_TYPE_ELECTRICAL": "electricity", "DAMAGE_TYPE_SONIC": "sonic",
    "DAMAGE_TYPE_FORCE": "force",
    # Positive and negative energy: the engine's "positive" / "negative"
    # energy kinds (OpenTemple DamageType.cs:22,25 PositiveEnergy, NegativeEnergy).
    "DAMAGE_TYPE_POSITIVE": "positive", "DAMAGE_TYPE_NEGATIVE": "negative",
}
DAMAGE_GAPS = {
    "DAMAGE_TYPE_MAGICAL": "needs primitive: untyped magic damage",
    "DAMAGE_TYPE_DIVINE": "needs primitive: divine damage",
    "DAMAGE_TYPE_BLUDGEONING": "physical damage from a spell",
    "DAMAGE_TYPE_PIERCING": "physical damage from a spell",
    "DAMAGE_TYPE_SLASHING": "physical damage from a spell",
}
SAVES = {"SAVING_THROW_FORT": "fort", "SAVING_THROW_REFLEX": "ref", "SAVING_THROW_WILL": "will"}
SAVE_STATS = {"SAVING_THROW_ALL": ("fort", "ref", "will"), "SAVING_THROW_FORT": ("fort",),
              "SAVING_THROW_REFLEX": ("ref",), "SAVING_THROW_WILL": ("will",)}
# Bioware's RADIUS_SIZE_* constants stand for these SRD distances (1 m = 3 ft
# in Bioware's scale); any other size in metres converts at 0.3048 m per foot.
RADIUS_FEET = {1.67: 5, 3.33: 10, 5.0: 15, 6.67: 20, 8.33: 25, 10.0: 30}
CIRCLE = {"SHAPE_SPHERE"}
CONE = {"SHAPE_SPELLCONE", "SHAPE_CONE"}
SHAPE_GAPS = {"SHAPE_SPELLCYLINDER": "needs primitive: line area",
              "SHAPE_CUBE": "needs primitive: cube area"}
HARMLESS_PRIMS = {"EffectVisualEffect", "EffectBeam"}


def range_feet(code, level):
    """spells.2da Range letter: PRC uses the 3.5 range categories."""
    code = (code or "").upper()
    if code == "S":
        return 25 + 5 * (level // 2)
    if code == "M":
        return 100 + 10 * level
    if code == "L":
        return 400 + 40 * level
    if code in ("T", "P"):
        return None
    raise Unsupported("range code " + str(code))


def feet(metres):
    if not isinstance(metres, (int, float)):
        raise Unsupported("source: area size not resolved", interp._why(metres))
    for m, ft in RADIUS_FEET.items():
        if abs(metres - m) < 0.006:
            return ft
    ft = int(5 * round(metres / 0.3048 / 5))
    if ft < 5:
        raise Unsupported("area smaller than 5 ft")
    return ft


def dice_text(v):
    if isinstance(v, bool):
        v = int(v)
    if isinstance(v, int):
        if v < 1:
            raise Unsupported("source: non-positive amount")
        return v
    if isinstance(v, Dice):
        if len(v.terms) != 1:
            raise Unsupported("mixed dice pool")
        n, s = v.terms[0]
        if not 1 <= n <= 99:
            raise Unsupported("dice count out of engine range")
        return v.text()
    if isinstance(v, Scaled):
        raise Unsupported("scaled damage amount")
    if isinstance(v, U):
        raise Unsupported("source: amount not resolved", v.why)
    raise Unsupported("source: amount not resolved", type(v).__name__)


# --- conditional amounts ----------------------------------------------------


def _save_choice(v):
    """(success arm, failure arm, save label) for a value that differs only
    by the outcome of one saving throw, else None."""
    if not isinstance(v, interp.Choice) or len(v.pred.lits) != 1:
        return None
    label, positive = v.pred.lits[0]
    if label[0] != "save" or len(label) != 4:
        return None
    success, failure = (v.a, v.b) if positive else (v.b, v.a)
    return success, failure, label


def normalize(apps):
    """Rewrite damage whose amount depends on a saving throw (the script's
    "if (save) nDamage /= 2" or "if (save) nDamage = 0") as the engine's
    half or negating save."""
    out = []
    for a in apps:
        prims = []
        extra = []
        for p in a["prims"]:
            amount = p.get("amount")
            split = _save_choice(amount)
            if p["k"] == "damage" and split:
                success, failure, label = split
                if isinstance(success, Scaled) and success.factor == 0.5 and                         success.base == failure:
                    p = dict(p, amount=Saved(failure, label[1], label[2], "half"))
                elif success == 0:
                    p = dict(p, amount=failure)
                    extra.append((label, False))
                else:
                    raise Unsupported("partial save")
            elif isinstance(amount, interp.Choice):
                raise Unsupported("condition: " + _choice_label(amount))
            prims.append(p)
        b = dict(a, prims=tuple(prims))
        if extra:
            b["assume"] = tuple(a["assume"]) + tuple(extra)
        out.append(b)
    return out


def _choice_label(v):
    heads = {str(l[0]) for l, _ in v.pred.lits}
    return heads.pop() if len(heads) == 1 else "conditional amount"


# --- assumption reading ----------------------------------------------------


def literals(app):
    out = dict(sr=None, touch=None, save=None, ally=None, caster=None, other=[])
    for label, positive in app["assume"]:
        head = label[0]
        if head == "sr" and len(label) == 1:
            out["sr"] = positive
        elif head == "touch" and len(label) == 2:
            out["touch"] = (label[1], positive)
        elif head == "save" and len(label) == 4:
            out["save"] = (label[1:], positive)
        elif head == "target is an ally" and len(label) == 1:
            out["ally"] = positive
        elif head == "target is an enemy" and len(label) == 1:
            out["ally"] = not positive
        elif head == "target is the caster" and len(label) == 1:
            out["caster"] = positive
        else:
            out["other"].append((label, positive))
    return out


def live(app, lit):
    """False for applications on a branch the engine never plays: a resisted
    spell, a missed touch attack, a creature on the caster's side."""
    if lit["sr"] is True:
        return False
    if lit["touch"] and lit["touch"][1] is False:
        return False
    return True


def condition_gap(lit):
    label, positive = lit["other"][0]
    head = label[0]
    if head == "unknown":
        return "condition: " + str(label[1])
    if head == "switch on":
        return "condition: switch"
    return "condition: " + str(head)


def prim_kind(p):
    k = p["k"]
    if k == "mod":
        sign = p["sign"]
        value = p["value"]
        if isinstance(value, (int, float)) and value < 0:
            sign = -sign
        return "helpful" if sign > 0 else "harmful"
    if k == "heal":
        return "helpful"
    return "harmful"


def is_area(obj):
    return isinstance(obj, Obj) and obj.kind == "area"


def target_of(obj):
    if isinstance(obj, Obj):
        return obj.kind
    if isinstance(obj, tuple) and obj and obj[0] == "location":
        return "location"
    return "unknown"


# --- rounds -----------------------------------------------------------------


def rounds_of(app):
    dtype = app["dtype"]
    name = dtype.name if isinstance(dtype, Sym) else str(dtype)
    if name == "DURATION_TYPE_PERMANENT":
        return None
    if name == "DURATION_TYPE_INSTANT":
        raise Unsupported("instantaneous modifier")
    if name != "DURATION_TYPE_TEMPORARY":
        raise Unsupported("source: duration type not resolved", name)
    d = app["duration"]
    if not isinstance(d, (int, float)):
        raise Unsupported("source: duration not resolved", interp._why(d))
    r = int(round(d / 6.0))
    if r < 1:
        raise Unsupported("duration under one round")
    return r


# --- modifiers --------------------------------------------------------------


ABILITY_STATS = {"ABILITY_STRENGTH": "str", "ABILITY_DEXTERITY": "dex", "ABILITY_CONSTITUTION": "con",
                 "ABILITY_INTELLIGENCE": "int", "ABILITY_WISDOM": "wis", "ABILITY_CHARISMA": "cha"}


def mod_effects(prim, rounds, *, group, target):
    stat = prim["stat"]
    if prim.get("versus"):
        raise Unsupported("needs primitive: modifier against a creature type or alignment")
    if prim.get("miss_type") is not None:
        raise Unsupported("needs primitive: miss chance against one attack kind")
    value = prim["value"]
    if stat == "bonus":
        name = value.name if isinstance(value, Sym) else None
        btype = prim.get("btype")
        bname = btype.name if isinstance(btype, Sym) else None
        if name in interp.DAMAGE_BONUS_DICE:
            raise Unsupported("needs primitive: dice damage bonus")
        if name not in interp.DAMAGE_BONUS:
            raise Unsupported("source: damage bonus not resolved", interp._why(value))
        if bname in ENERGY or bname in ("DAMAGE_TYPE_DIVINE", "DAMAGE_TYPE_NEGATIVE",
                                         "DAMAGE_TYPE_POSITIVE"):
            raise Unsupported("needs primitive: typed energy damage bonus")
        value = interp.DAMAGE_BONUS[name]
        stats = ("bonus",)
    elif stat == "save":
        which = prim.get("which")
        wname = which.name if isinstance(which, Sym) else None
        desc = prim.get("descriptor")
        dname = desc.name if isinstance(desc, Sym) else None
        if wname not in SAVE_STATS:
            raise Unsupported("source: save not resolved", interp._why(which))
        if dname not in (None, "SAVING_THROW_TYPE_ALL", "SAVING_THROW_TYPE_NONE"):
            raise Unsupported("needs primitive: save bonus against a descriptor")
        stats = SAVE_STATS[wname]
    elif stat == "skill":
        which = prim.get("which")
        try:
            name = skill_ids.prc8(which.name if isinstance(which, Sym) else which)
        except skill_ids.UnknownSkill as exc:
            raise Unsupported(exc.tag) from None
        stats = (skill_ids.stat(name),)
    elif stat == "ability":
        which = prim.get("which")
        wname = which.name if isinstance(which, Sym) else None
        if wname not in ABILITY_STATS:
            raise Unsupported("source: ability not resolved", interp._why(which))
        stats = (ABILITY_STATS[wname],)
    else:
        stats = (stat,)
    if isinstance(value, bool) or not isinstance(value, int):
        raise Unsupported("source: modifier value not resolved", interp._why(value))
    if stat == "concealment" and not 1 <= value <= 100:
        raise Unsupported("source: concealment outside 1-100")
    value = abs(value) * prim["sign"]
    if value == 0:
        raise Unsupported("source: zero modifier")
    btype = prim.get("btype")
    suffix = "." + btype.name.casefold() if isinstance(btype, Sym) else ""
    out = []
    for s in stats:
        e = dict(op="mod", stat=s, value=value, group=f"{group}.{s}{suffix}")
        if rounds is None:
            e["until"] = "encounter"
        else:
            e.update(until="end", turns=rounds)
        if target == "other":
            e["target"] = "other"
        out.append(e)
    return out


# --- creature type ----------------------------------------------------------

TYPE_HEAD = "target creature type"
# OpenTemple's MonsterCategory names (Core/Systems/D20/MonsterCategory.cs:3-20),
# the engine card "type" vocabulary (scripts/abilities.py CREATURE_TYPES).
MONSTER_CATEGORIES = frozenset(
    "aberration animal beast construct dragon elemental fey giant humanoid magical_beast "
    "monstrous_humanoid ooze outsider plant shapechanger undead vermin".split())
# Keys an area carries that a by_type branch, which replaces the effect on one
# target already chosen, does not (abilities.validate_type_filters).
PLACEMENT = ("radius", "center", "secondary", "limit")


def engine_type(symbol):
    """The engine type a RACIAL_TYPE_<X> symbol names, or None.

    Only when <X> is, letter for letter, a row Label of PRC8's
    race2das/racialtypes.2da (Undead, Construct, Magical_Beast, ...) and an
    OpenTemple MonsterCategory name. The race rows (Dwarf, Human, ...) and
    the Humanoid_* rows carry no type in that table (it has no type column),
    so they are not mapped; the PRC racial type is the stored one
    (MyPRCGetRacialType, include/prc_inc_racial.nss:17-42, rewrites it by
    class level), never derived here."""
    if not isinstance(symbol, str) or not symbol.startswith("RACIAL_TYPE_"):
        return None
    label = symbol[len("RACIAL_TYPE_"):]
    labels = {r.get("Label", "").upper() for r in sources.twoda_table("racialtypes").values()}
    if label in labels and label.lower() in MONSTER_CATEGORIES:
        return label.lower()
    return None


def _type_literal(label):
    return label[0] == TYPE_HEAD and len(label) == 2


def typed(apps):
    """Whether any application depends on the target's creature type."""
    return any(_type_literal(label) for a in apps for label, _ in a["assume"])


def _heal_on_target(apps):
    """A class whose applications only heal the target: the engine heal on
    the opponent (Close Wounds heals what is not undead)."""
    out = []
    for a in apps:
        lit = literals(a)
        if lit["other"] or lit["save"] or lit["touch"] or lit["sr"] is not None or (
                target_of(a["obj"]) != "target"):
            raise Unsupported("healing an enemy")
        for p in a["prims"]:
            if p["k"] != "heal":
                raise Unsupported("healing an enemy")
            out.append(dict(op="heal", target="other", value=dice_text(p["amount"])))
    return out, dict(needs_sight=True), "single visible creature in range", set()


def harmful_by_type(apps, row, level, *, attack, dc, key):
    """Effects for applications that branch on the target's creature type
    (``MyPRCGetRacialType(oTarget) == RACIAL_TYPE_UNDEAD``): each type the
    script names, and every other type, is converted on its own, then joined
    with the engine's only / except / by_type (scripts/abilities.py)."""
    names = []
    for a in apps:
        for label, _ in a["assume"]:
            if _type_literal(label) and label[1] not in names:
                names.append(label[1])
    kinds = {n: engine_type(n) for n in names}
    if None in kinds.values():
        raise Unsupported("condition: target creature type")

    def holds(a, cls):
        return all((label[1] == cls) == positive for label, positive in a["assume"]
                   if _type_literal(label))

    results = {}
    for cls in names + [None]:
        sub = [dict(a, assume=tuple(x for x in a["assume"] if not _type_literal(x[0])))
               for a in apps if holds(a, cls)]
        if not sub:
            results[cls] = ([], {}, None, set())
        elif all(p["k"] == "heal" for a in sub for p in a["prims"]):
            results[cls] = _heal_on_target(sub)
        else:
            results[cls] = harmful(sub, row, level, attack=attack, dc=dc, key=key)
    base = results[None]
    branches, excluded = [], []
    for n in names:
        if results[n][0] == base[0]:
            continue
        if not results[n][0]:
            excluded.append(kinds[n])
        else:
            branches.append((kinds[n], results[n]))
    needs = set().union(*(r[3] for r in results.values()))
    for _, r in [(None, base)] + branches:
        if len(r[0]) > 1:
            raise Unsupported("needs primitive: several effects under a creature type branch")
    if base[0]:
        effect, extra, scope = dict(base[0][0]), base[1], base[2]
        if excluded:
            effect["except"] = dict(types=sorted(set(excluded)))
    else:
        if not branches:
            raise Unsupported("source: no combat effect in script")
        first = branches.pop(0)
        effect, extra, scope = dict(first[1][0][0]), first[1][1], first[1][2]
        effect["only"] = dict(types=sorted({first[0]} | {k for k, _ in branches}))
        branches = [(k, r) for k, r in branches if r[0][0] != first[1][0][0]]
    alts = []
    for kind, r in branches:
        alt = dict(r[0][0])
        if (alt["op"] == "profile") != (effect["op"] == "profile") or (
                alt.get("target") != effect.get("target")):
            raise Unsupported("needs primitive: creature type branch between unlike effects")
        if "cone" in effect:
            raise Unsupported("needs primitive: creature type branch on a cone")
        for k in PLACEMENT:
            alt.pop(k, None)
        alts.append(dict(types=[kind], effect=alt))
    if alts:
        effect["by_type"] = alts
    return [effect], extra, scope + " (by creature type)", needs


# --- harmful spells ---------------------------------------------------------


def harmful(apps, row, level, *, attack, dc, key):
    """Effects for applications on enemies. Returns (effects, extra, scope,
    needs) where needs lists the cast parameters the rule consumed."""
    if typed(apps):
        return harmful_by_type(apps, row, level, attack=attack, dc=dc, key=key)
    objs = {target_of(a["obj"]) for a in apps}
    if any(a.get("later") for a in apps):
        raise Unsupported("needs primitive: effect on a later round")
    apps = normalize(apps)
    if len(objs) > 1:
        raise Unsupported("effects on several target groups")
    where = objs.pop()
    if where == "location":
        names = {p.get("name") for a in apps for p in a["prims"]}
        if "EffectAreaOfEffect" in names:
            raise Unsupported("needs primitive: persistent area of effect")
        named = sorted(n for n in names if n)
        if named:
            raise Unsupported("needs primitive: " + named[0] + " at a location")
        raise Unsupported("effect placed at a location")
    if where not in ("target", "area"):
        raise Unsupported("source: target object not resolved", where)
    lits = [literals(a) for a in apps]
    for lit in lits:
        if lit["other"]:
            raise Unsupported(condition_gap(lit))
        if lit["caster"] is True:
            raise Unsupported("condition: target is the caster")
    for a in apps:
        for p in a["prims"]:
            if p["k"] == "other":
                raise Unsupported("needs primitive: " + p["name"])
            if p["k"] == "unknown effect":
                raise Unsupported("source: effect not resolved", p.get("name", ""))
            if p["k"] == "heal":
                raise Unsupported("healing an enemy")
    saves = {l["save"][0] for l in lits if l["save"]}
    if len(saves) > 1:
        raise Unsupported("several saving throws")
    touch = {l["touch"][0] for l in lits if l["touch"]}
    if len(touch) > 1:
        raise Unsupported("several touch attacks")
    sr = any(l["sr"] is False for l in lits)
    if sr and not all(l["sr"] is False for l in lits):
        raise Unsupported("spell resistance on part of the effect")
    failed = [a for a, l in zip(apps, lits) if not (l["save"] and l["save"][1])]
    passed = [a for a, l in zip(apps, lits) if l["save"] and l["save"][1]]
    save = None
    half = False
    if saves:
        stype, dc_kind, descriptor = saves.pop()
        if stype not in SAVES:
            raise Unsupported("source: save type not resolved", stype)
        save = (SAVES[stype], dc_kind)
        if passed:
            if len(passed) != len(failed) or not all(
                _halves(p, f) for p, f in zip(passed, failed)
            ):
                raise Unsupported("partial save")
            half = True
    damage, mods = [], []
    for a in failed:
        for p in a["prims"]:
            if p["k"] == "damage":
                damage.append((a, p))
            elif p["k"] == "mod":
                mods.append((a, p))
    saved_damage = [p for _, p in damage if isinstance(p["amount"], Saved)]
    if saved_damage:
        if save:
            raise Unsupported("several saving throws")
        kinds = {(p["amount"].save, p["amount"].dc) for p in saved_damage}
        if len(kinds) > 1 or len(saved_damage) != len(damage):
            raise Unsupported("partial save")
        stype, dc_kind = kinds.pop()
        save = (SAVES[stype], dc_kind)
        half = True
    effects = []
    needs = set()
    if save:
        if save[1] == "spell":
            needs.add("dc")
            if dc is None:
                raise ValueError("saving throw spell requires an explicit save DC")
            save_dc = dc
        elif save[1].startswith("fixed "):
            save_dc = int(save[1].split()[1])
        else:
            raise Unsupported("save DC computed outside the spell DC")
    reach = range_feet(row.get("Range"), level)
    area = None
    if where == "area":
        shapes = {a["obj"].area for a in apps}
        if len(shapes) != 1:
            raise Unsupported("several areas")
        area = shapes.pop()
    if damage:
        amounts = {(_unsaved(p["amount"]), _type_name(p["type"])) for _, p in damage}
        if len(amounts) > 1:
            raise Unsupported("damage of several amounts or types")
        amount, tname = amounts.pop()
        if tname not in ENERGY:
            raise Unsupported(DAMAGE_GAPS.get(tname, "damage type " + str(tname)))
        kind = ENERGY[tname]
        value = dice_text(amount)
        count = len(damage)
        if touch:
            how = touch.pop()
            if save:
                raise Unsupported("touch attack with a saving throw")
            if area:
                raise Unsupported("attack roll with an area")
            if mods:
                raise Unsupported("touch attack delivering a modifier")
            if not isinstance(value, str):
                raise Unsupported("flat touch damage")
            if type(attack) is not int:
                raise ValueError("explicit touch attack bonus required")
            needs.add("attack")
            profile = dict(op="profile", accuracy=attack, dice=value, damage_kind=kind,
                           touch=True, fury=False)
            if how == "ranged":
                if reach is None:
                    raise Unsupported("ranged touch without range")
                profile.update(ranged=True, max_range=reach, shoot_into_melee=True)
                if sr:
                    profile["ray_cl"] = level
                scope = "single enemy ranged touch"
            else:
                if sr:
                    raise Unsupported("spell resistance on a melee touch attack")
                scope = "single enemy melee touch"
            if count > 1:
                scope += f", {count} attacks"
            return [dict(profile) for _ in range(count)], {}, scope, needs
        effect = dict(op="energy", value=value, kind=kind, target="other")
        if sr:
            effect.update(sr=True, cl=level)
        if save:
            effect.update(save=save[0], dc=save_dc)
            if half:
                effect["half"] = True
        extra = dict(needs_sight=True)
        if area:
            if count > 1:
                raise Unsupported("repeated area damage")
            shape, size, loc = area
            sname = shape.name if isinstance(shape, Sym) else str(shape)
            ft = feet(size)
            if sname in CONE:
                effect["cone"] = ft
                scope = "visible aim anchor, three-dimensional cone"
            elif sname in CIRCLE:
                if isinstance(loc, Loc) and loc.kind == "caster":
                    effect["radius"] = ft
                    scope = "burst centred on the caster"
                elif isinstance(loc, Loc) and loc.kind == "target":
                    if reach is None:
                        effect["radius"] = ft
                        scope = "burst centred on the caster"
                    else:
                        effect.update(radius=ft, center="other", max_range=reach)
                        scope = "burst centred on a visible enemy in range"
                else:
                    raise Unsupported("source: area centre not resolved")
            else:
                raise Unsupported(SHAPE_GAPS.get(sname, "area shape " + sname))
        else:
            if reach is None:
                raise Unsupported("touch spell with no attack roll")
            effect["max_range"] = reach
            scope = "single visible enemy in range"
            if count > 1:
                if save:
                    raise Unsupported("repeated saving-throw damage")
                effect["packets"] = count
                scope = f"{count} packets to one visible enemy in range"
        effects.append(effect)
        if mods:
            raise Unsupported("damage with a modifier")
        return effects, extra, scope, needs
    if mods:
        if touch:
            raise Unsupported("touch attack delivering a modifier")
        if area:
            raise Unsupported("needs primitive: area modifier")
        if reach is None:
            raise Unsupported("touch spell with no attack roll")
        group = "prc8." + key
        for a, p in mods:
            rounds = rounds_of(a)
            for e in mod_effects(p, rounds, group=group, target="other"):
                if sr:
                    e.update(sr=True, cl=level)
                if save:
                    e.update(save=save[0], dc=save_dc)
                effects.append(e)
        return effects, dict(needs_sight=True), "single visible enemy in range", needs
    raise Unsupported("source: no combat effect in script")


def _unsaved(v):
    return v.amount if isinstance(v, Saved) else v


def _type_name(t):
    if isinstance(t, Sym):
        return t.name
    return interp._why(t) if isinstance(t, U) else str(t)


def _halves(passed, failed):
    pp = [p for p in passed["prims"] if p["k"] == "damage"]
    ff = [p for p in failed["prims"] if p["k"] == "damage"]
    if len(pp) != len(ff) or not ff or len(pp) != len(passed["prims"]):
        return False
    return all(
        isinstance(a["amount"], Scaled) and a["amount"].factor == 0.5
        and a["amount"].base == b["amount"] and a["type"] == b["type"]
        for a, b in zip(pp, ff)
    )


# --- helpful spells ---------------------------------------------------------


def helpful(apps, row, level, *, key):
    code = (row.get("Range") or "").upper()
    if any(a.get("later") for a in apps):
        raise Unsupported("needs primitive: effect on a later round")
    apps = normalize(apps)
    for a in apps:
        lit = literals(a)
        if lit["other"]:
            raise Unsupported(condition_gap(lit))
        where = target_of(a["obj"])
        if where == "area":
            raise Unsupported("area buff of allies")
        if where != "caster":
            raise Unsupported("buff on an ally at range" if where == "target"
                              else "source: buff target not resolved")
    if code not in ("T", "P"):
        raise Unsupported("buff on an ally at range")
    effects = []
    heal = False
    group = "prc8." + key
    for a in apps:
        for p in a["prims"]:
            if p["k"] == "other":
                raise Unsupported("needs primitive: " + p["name"])
            if p["k"] == "unknown effect":
                raise Unsupported("source: effect not resolved", p.get("name", ""))
            if p["k"] == "damage":
                raise Unsupported("damage to the caster")
            if p["k"] == "heal":
                effects.append(dict(op="heal", value=dice_text(p["amount"])))
                heal = True
            elif p["k"] == "mod":
                effects.extend(mod_effects(p, rounds_of(a), group=group, target="self"))
    if not effects:
        raise Unsupported("source: no combat effect in script")
    extra = dict(living_self=True) if heal else {}
    scope = "willing living caster only" if heal else \
        "caster only (touch buffs applied to the caster)"
    return effects, extra, scope


def classify(apps):
    """Split live applications into those on enemies and those on the
    caster's side."""
    out_h, out_s = [], []
    for a in apps:
        lit = literals(a)
        if not live(a, lit):
            continue
        where = target_of(a["obj"])
        kinds = {prim_kind(p) for p in a["prims"]}
        if where == "caster" or lit["ally"] is True:
            out_s.append(a)
        elif kinds == {"helpful"}:
            out_s.append(a)
        else:
            out_h.append(a)
    return out_h, out_s
