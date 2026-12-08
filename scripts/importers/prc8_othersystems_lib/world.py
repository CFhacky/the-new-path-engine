"""The symbolic world a PRC8 script runs in, and the NWScript built-ins and
PRC include functions given a fixed meaning instead of being traced.

Assumptions, applied to every script alike:
- one caster and one target; the caster level, save DC and essentia are
  explicit parameters; no metamagic, no held charge, no optional feats, no
  local variables set (a fresh cast, a soulmeld bound to no chakra);
- target properties (race, feats, classes, active effects) grant no
  exception: target-specific immunities belong to the target's sheet;
- spellsIsTarget and reaction checks treat the target as an enemy.
"""

from dataclasses import dataclass
from typing import Any

from . import source
from .trace import Application, Check, Dice, Eff, IP, Loc, Obj, Struct, Sym, Unk, is_num


@dataclass(frozen=True)
class Adjusted:
    """PRCGetReflexAdjustedDamage(value, ...): Reflex half (with Evasion)."""
    value: Any
    dc: Any


ORDINARY = Sym("<ordinary target property>")

# Built-ins with no rule consequence in a duel (queries, bookkeeping, UI).
HARMLESS_PREFIXES = (
    "Get", "Is", "Signal", "EventSpellCastAt", "Floating", "Send", "Play", "Print",
    "Debug", "DoDebug", "IntTo", "FloatTo", "StringTo", "ObjectTo", "SetLocal",
    "DeleteLocal", "SetPersistant", "DeletePersistant", "SetCampaign", "Sound",
    "ClearAllActions", "Speak", "Feet", "Yards", "Abs", "fabs", "sqrt", "pow",
    "Vector", "Location", "Random", "Turn", "SetCommandable", "SetFacing",
    "PRCGet", "PRCSet", "MyPRC", "SetSpell", "IncrementRemaining", "DecrementRemaining",
    "Store", "array_", "persistant_array", "GetPC", "SPGet", "ExecuteScript",
    "StringTo", "Str", "Find", "SubString", "TestString", "Upper", "Lower",
    "SetLocalInt", "BlackScreen", "FadeFrom", "FadeTo", "SetCustomToken", "Sql",
    "NWNX", "Json",
)
# Calls with game consequences the converter does not model: each one named
# is a gap when executed as a statement.
SIDE_EFFECTS = (
    "ApplyAbilityDamage", "CreateObject", "ActionCastSpell", "ActionAttack",
    "AddNaturalPrimaryWeapon", "AddNaturalSecondaryWeapon", "IPSafeAddItemProperty",
    "AddItemProperty", "SetBaseAttackBonus", "ExecuteScript", "DestroyObject",
    "ActionJumpToLocation", "JumpToLocation", "ActionUseFeat", "ActionUseSkill",
    "SetIsTemporaryEnemy", "ChangeToStandardFaction", "SetCreatureAppearanceType",
    "AddHenchman", "ActionEquipItem", "ActionUnequipItem", "CopyObject",
    "ApplyEffectAtLocation", "DelayCommand", "AssignCommand", "TakeGoldFromCreature",
    "ForceRest", "SetCommandable", "DoDisarm", "PRCDoMeleeTouchAttack",
    "PRCDoRangedTouchAttack",
)

LEVEL_FUNCTIONS = {
    "PRCGetCasterLevel", "GetInvokerLevel", "GetShadowcasterLevel", "GetTruespeakerLevel",
    "GetMeldshaperLevel", "GetBinderLevel", "GetCasterLevel", "PRCGetLevelByClass_",
}
DC_FUNCTIONS = {
    "GetShadowcasterDC", "GetInvocationSaveDC", "PRCGetSaveDC", "GetTrueSpeakerDC",
    "GetTruespeakerDC", "GetMeldshaperDC", "GetBinderDC", "GetSpellSaveDC", "GetUtteranceDC",
    "GetMeldshapeDC", "GetVestigeDC",
}


class World:
    def __init__(self, *, system, spell_id, level, dc, essentia=0, self_cast=False,
                 class_levels=None, own_feats=None, locals_=None):
        self.system = system
        self.spell_id = spell_id
        self.level = level
        self.dc = dc
        self.essentia = essentia
        self.self_cast = self_cast
        self.class_levels = class_levels or {}
        self.own_feats = set(own_feats or ())
        self.locals = dict(locals_ or {})
        self.marker_feat = False
        self.hostile = False
        self.names = {}

    def target(self):
        return Obj("caster") if self.self_cast else Obj("target")

    # Unresolved built-in: a query yields an unknown value; an unmodelled
    # state change executed as a statement is recorded as a gap.
    def builtin(self, m, name, args, statement):
        if name.startswith("Effect") and name != "EffectLinkEffects":
            return Eff(((name, tuple(args)),))
        if name.startswith("ItemProperty"):
            return IP(name, tuple(args))
        if statement and name.startswith(SIDE_EFFECTS):
            m.gap("unmodelled call " + name)
            return Unk("call " + name)
        if statement and not name.startswith(HARMLESS_PREFIXES):
            m.gap("unmodelled call " + name)
        return Unk("call " + name)


def _dice(sides):
    def handler(m, args):
        n = args[0] if args else 1
        if type(n) is int:
            if n < 1:
                return 0
            return Dice(((sides, n),))
        return Unk(f"d{sides} count: " + (n.reason if isinstance(n, Unk) else "non-integer"))
    return handler


def _random(m, args):
    # Random(n) is 0..n-1, so Random(n) + 1 is one n-sided die.
    n = args[0] if args else None
    if type(n) is int and n >= 1:
        return Dice(((n, 1),), -1)
    return Unk("call Random")


def _const(value):
    return lambda m, args: value


def _first_in_shape(m, args):
    shape = args[0] if args else None
    size = args[1] if len(args) > 1 else None
    loc = args[2] if len(args) > 2 else None
    origin = args[5] if len(args) > 5 else None
    key = (shape, size, loc, origin)
    return Obj("area", key)


def _apply_to_object(m, args):
    dur, eff, obj = args[0], args[1], args[2]
    seconds = args[3] if len(args) > 3 else 0.0
    _record(m, dur, eff, obj, seconds, "ApplyEffectToObject")
    return None


def _record(m, dur, eff, obj, seconds, via):
    if isinstance(eff, Eff) and eff.guard:
        saved = m.context
        m.context = m.context + tuple(c for c in eff.guard if c not in m.context)
        try:
            return _record(m, dur, Eff(eff.atoms), obj, seconds, via)
        finally:
            m.context = saved
    if isinstance(eff, Unk):
        m.gap("effect value: " + eff.reason)
        return
    if not isinstance(eff, Eff):
        m.gap("effect value of type " + type(eff).__name__)
        return
    if not eff.atoms:
        return
    if isinstance(dur, Sym):
        kind = {"DURATION_TYPE_INSTANT": "instant", "DURATION_TYPE_TEMPORARY": "temporary",
                "DURATION_TYPE_PERMANENT": "permanent"}.get(dur.name)
    else:
        kind = {0: "instant", 1: "temporary", 2: "permanent"}.get(dur)
    if kind is None:
        m.gap("effect duration type: " + str(dur))
        return
    duration = (kind, seconds) if kind == "temporary" else (kind,)
    m.trace.applications.append(Application(eff, obj, duration, m.context, via))


def _apply_at_location(m, args):
    dur, eff, loc = args[0], args[1], args[2]
    if isinstance(eff, Eff) and any(c == "EffectAreaOfEffect" for c, _ in eff.atoms):
        m.gap("persistent area effect")
        return
    seconds = args[3] if len(args) > 3 else 0.0
    _record(m, dur, eff, loc if isinstance(loc, Loc) else Loc("unknown"), seconds,
            "ApplyEffectAtLocation")


def _touch_damage(m, args):
    # ApplyTouchAttackDamage(caster, target, nAttack, nDamage, nDamageType, ...)
    target, attack, damage = args[1], args[2], args[3]
    dtype = args[4] if len(args) > 4 else Sym("DAMAGE_TYPE_MAGICAL")
    saved = m.context
    if isinstance(attack, Check) and attack.kind == "touch" and attack not in m.context:
        m.context = m.context + (attack,)
    try:
        _record(m, Sym("DURATION_TYPE_INSTANT"), Eff((("EffectDamage", (damage, dtype)),)),
                target, 0.0, "ApplyTouchAttackDamage")
    finally:
        m.context = saved


def _link(m, args):
    atoms, guards = (), set()
    for a in args[:2]:
        if isinstance(a, Eff):
            atoms += a.atoms
            if a.guard:
                guards.add(a.guard)
        elif isinstance(a, Unk):
            return a
    if len(guards) > 1:
        return Unk("effects linked under different checks")
    return Eff(atoms, guards.pop() if guards else ())


def _passthrough(m, args):
    return args[0] if args else Unk("missing effect")


def _save(m, args):
    which = args[0] if args else None
    target = args[1] if len(args) > 1 else None
    dc = args[2] if len(args) > 2 else None
    kind = args[3] if len(args) > 3 else Sym("SAVING_THROW_TYPE_NONE")
    return Check("save", (which, kind, dc, target))


def _fixed_save(which):
    def handler(m, args):
        target = args[0] if args else None
        dc = args[1] if len(args) > 1 else None
        kind = args[2] if len(args) > 2 else Sym("SAVING_THROW_TYPE_NONE")
        return Check("save", (Sym(which), kind, dc, target))
    return handler


def _resist(m, args):
    return Check("sr", args[1] if len(args) > 1 else None)


def _touch(kind):
    return lambda m, args: Check("touch", kind)


def _reflex_adjusted(m, args):
    return Adjusted(args[0], args[2] if len(args) > 2 else None)


def _is_target(m, args):
    obj = args[0] if args else None
    kind = args[1] if len(args) > 1 else None
    if isinstance(obj, Obj) and obj.role == "caster":
        return 0
    name = kind.name if isinstance(kind, Sym) else ""
    # SPELL_TARGET_STANDARDHOSTILE = 2, SPELL_TARGET_SELECTIVEHOSTILE = 3
    if "HOSTILE" in name or kind in (2, 3):
        return 1
    return Unk("ally or self selection " + (name or str(kind)))


def _evaluate(fields):
    def handler(m, args):
        w = m.world
        s = Struct()
        for k, v in fields.items():
            s[k] = {"$level": w.level, "$id": w.spell_id, "$dc": w.dc}.get(v, v) if isinstance(v, str) else v
        return s
    return handler


def _seconds(scale):
    def handler(m, args):
        n = args[0] if args else 0
        if is_num(n):
            return float(n) * scale
        return Unk("duration: " + (n.reason if isinstance(n, Unk) else "symbolic"))
    return handler


def _valid(m, args):
    obj = args[0] if args else None
    if isinstance(obj, Obj):
        if obj.role == "area":
            if obj.info in m.area_iterated:
                return 0
            m.area_iterated.add(obj.info)
            return 1
        return int(obj.role != "none")
    return Unk("object validity")


def _min(m, args):
    if all(is_num(a) for a in args[:2]) and len(args) >= 2:
        return min(args[0], args[1])
    return Unk("min of non-constants")


def _max(m, args):
    if all(is_num(a) for a in args[:2]) and len(args) >= 2:
        return max(args[0], args[1])
    return Unk("max of non-constants")


def _ip_add(m, args):
    ip = args[1] if len(args) > 1 else None
    if isinstance(ip, IP):
        if ip.ctor == "ItemPropertyBonusFeat":
            arg = ip.args[0] if ip.args else None
            if arg in m.world.own_feats:
                m.world.marker_feat = True
                return  # the entry's own marker feat (meld shaped, mystery known)
            row = source.twoda("iprp_feats").get(arg) if type(arg) is int else None
            feat = source.twoda("feat").get(int(row["FeatIndex"])) if row and row.get(
                "FeatIndex") else None
            label = (feat or {}).get("LABEL") or str(arg)
            if feat and feat.get("SPELLID"):
                m.gap("grants an activated ability (separate script)", label)
            else:
                m.gap("grants a feat", label)
        else:
            m.gap("item property " + ip.ctor[len("ItemProperty"):])
    else:
        m.gap("item property")


def _ip_add_nwn(m, args):
    _ip_add(m, [None, args[1] if len(args) > 1 else None])


def _feet(m, args):
    x = args[0] if args else None
    if is_num(x) and float(x).is_integer():
        return Sym(f"FEET:{int(x)}")
    return Unk("distance")


def _local_int(m, args):
    key = args[1] if len(args) > 1 else None
    if isinstance(key, str):
        for prefix, value in m.world.locals.items():
            if key.startswith(prefix):
                return value
    return 0


def _versus(kind):
    def handler(m, args):
        m.gap("modifier against one " + kind)
        return Eff(())
    return handler


def _twoda(m, args):
    table, column, row = (list(args) + [None, None, None])[:3]
    if not (isinstance(table, str) and isinstance(column, str) and type(row) is int):
        return Unk("2da lookup")
    try:
        rows = source.twoda(table.casefold())
    except source.SourceError:
        return Unk("2da " + table)
    record = rows.get(row) or {}
    for key, value in record.items():
        if key.casefold() == column.casefold():
            return value or ""
    return ""


def _string_to_int(m, args):
    s = args[0] if args else None
    if isinstance(s, str):
        import re
        match = re.match(r"\s*(-?\d+)", s)
        return int(match[1]) if match else 0
    return Unk("string to int")


def _str_fn(fn):
    def handler(m, args):
        if args and all(isinstance(a, (str, int, float)) for a in args):
            try:
                return fn(*args)
            except Exception:
                return Unk("string function")
        return Unk("string function")
    return handler


def _delay(m, nodes, scopes):
    """DelayCommand(fDelay, action): within the round, the action happens
    now; a delay of a round or more is a later-round effect."""
    delay = m.eval(nodes[0], scopes) if nodes else 0.0
    if len(nodes) < 2:
        return None
    staggered = isinstance(delay, Unk) and "GetDistanceBetween" in delay.reason
    if (is_num(delay) and delay < 6.0) or staggered:
        # Sub-round delays (including NWN's distance/20 stagger) are visual.
        m.eval(nodes[1], scopes)
        return None
    saved = m.context
    m.context = saved + (Check("later", delay),)
    try:
        m.eval(nodes[1], scopes)
    finally:
        m.context = saved
    return None


_delay.lazy = True


def _level(m, args):
    return m.world.level


def _dc(m, args):
    return m.world.dc


def _spell_target(m, args):
    return m.world.target()


def handlers(world):
    h = {
        "PRCGetSpellId": lambda m, a: m.world.spell_id,
        "GetSpellId": lambda m, a: m.world.spell_id,
        "PRCGetSpellTargetObject": _spell_target,
        "GetSpellTargetObject": _spell_target,
        "PRCGetSpellTargetLocation": lambda m, a: Loc("target"),
        "GetSpellTargetLocation": lambda m, a: Loc("target"),
        "GetLocation": lambda m, a: Loc(a[0].role if a and isinstance(a[0], Obj) else "unknown"),
        "GetEssentiaInvested": lambda m, a: m.world.essentia,
        "GetTotalEssentiaInvested": lambda m, a: m.world.essentia,
        "GetIsMeldBound": _const(0),
        "GetIsVestigeExploited": _const(0),
        "GetLocalInt": _local_int,
        "GetLocalFloat": _const(0.0),
        "GetLocalString": _const(""),
        "GetLocalObject": _const(Obj("none")),
        "GetHasFeat": _const(0),
        "GetIsImmune": _const(0),
        "GetObjectType": _const(Sym("OBJECT_TYPE_CREATURE")),
        "VersusRacialTypeEffect": _versus("creature type"),
        "VersusAlignmentEffect": _versus("alignment"),
        "VersusTrapEffect": _versus("trap"),
        "PRCGetIsImmune": _const(0),
        "GetFirstEffect": _const(Eff(())),
        "GetNextEffect": _const(Eff(())),
        "GetIsEffectValid": _const(0),
        "GetHasSpellEffect": _const(0),
        "PRCGetHasEffect": _const(0),
        "GetHasEffect": _const(0),
        "GetRacialType": _const(ORDINARY),
        "MyPRCGetRacialType": _const(ORDINARY),
        "GetIsReactionTypeFriendly": _const(0),
        "GetIsReactionTypeHostile": _const(1),
        "GetIsEnemy": _const(1),
        "GetIsFriend": _const(0),
        "spellsIsTarget": _is_target,
        "GetLevelByClass": lambda m, a: m.world.class_levels.get(
            a[0].name if a and isinstance(a[0], Sym) else None, 0),
        "PreInvocationCastCode": _const(1),
        "ShadPreMystCastCode": _const(1),
        "TruePreUtterCastCode": _const(1),
        "X2PreSpellCastCode": _const(1),
        "PRCDoResistSpell": _resist,
        "MyResistSpell": _resist,
        "PRCMySavingThrow": _save,
        "MySavingThrow": _save,
        "PRCMyFortitudeSave": _fixed_save("SAVING_THROW_FORT"),
        "PRCMyReflexSave": _fixed_save("SAVING_THROW_REFLEX"),
        "PRCMyWillSave": _fixed_save("SAVING_THROW_WILL"),
        "PRCGetReflexAdjustedDamage": _reflex_adjusted,
        "GetReflexAdjustedDamage": _reflex_adjusted,
        "PRCDoMeleeTouchAttack": _touch("melee"),
        "PRCDoRangedTouchAttack": _touch("ranged"),
        "TouchAttackMelee": _touch("melee"),
        "TouchAttackRanged": _touch("ranged"),
        "ApplyTouchAttackDamage": _touch_damage,
        "ApplyEffectToObject": _apply_to_object,
        "SPApplyEffectToObject": _apply_to_object,
        "ApplyEffectAtLocation": _apply_at_location,
        "EffectLinkEffects": _link,
        "SupernaturalEffect": _passthrough,
        "ExtraordinaryEffect": _passthrough,
        "MagicalEffect": _passthrough,
        "TagEffect": _passthrough,
        "UnyieldingEffect": _passthrough,
        "HideEffectIcon": _passthrough,
        "IgnoreEffectImmunity": _passthrough,
        "EffectVisualEffect": lambda m, a: Eff(()),
        "EffectBeam": lambda m, a: Eff(()),
        "EffectIcon": lambda m, a: Eff(()),
        "RoundsToSeconds": _seconds(6.0),
        "TurnsToSeconds": _seconds(60.0),
        "HoursToSeconds": _seconds(3600.0),
        "MyFirstObjectInShape": _first_in_shape,
        "GetFirstObjectInShape": _first_in_shape,
        "MyNextObjectInShape": _const(Obj("none")),
        "GetNextObjectInShape": _const(Obj("none")),
        "GetIsObjectValid": _valid,
        "FeetToMeters": _feet,
        "Get2DACache": _twoda,
        "Get2DAString": _twoda,
        "StringToInt": _string_to_int,
        "IntToString": _str_fn(lambda n: str(n)),
        "FloatToInt": _str_fn(lambda x: int(x)),
        "IntToFloat": _str_fn(lambda n: float(n)),
        "GetStringLowerCase": _str_fn(lambda s: s.lower()),
        "GetStringUpperCase": _str_fn(lambda s: s.upper()),
        "GetStringLength": _str_fn(lambda s: len(s)),
        "Random": _random,
        "PRCMin": _min, "min": _min, "PRCMax": _max, "max": _max,
        "IPSafeAddItemProperty": _ip_add,
        "AddItemProperty": _ip_add_nwn,
        "EvaluateMystery": _evaluate(dict(bCanMyst=1, nShadowcasterLevel="$level",
                                          nMystId="$id", nSaveDC="$dc")),
        "EvaluateUtterance": _evaluate(dict(bCanUtter=1, nTruespeakerLevel="$level",
                                            nSpellId="$id", nSaveDC="$dc")),
        "EvaluateInvocation": _evaluate(dict(bCanInvoke=1, nInvokerLevel="$level",
                                             nInvocationId="$id", nSaveDC="$dc")),
        "GetPCSkin": _const(Obj("item")),
        "GetItemInSlot": _const(Obj("item")),
        "DelayCommand": _delay,
        "GetIsDead": _const(0),
        "AssignCommand": lambda m, a: None,
        "d2": _dice(2), "d3": _dice(3), "d4": _dice(4), "d6": _dice(6), "d8": _dice(8),
        "d10": _dice(10), "d12": _dice(12), "d20": _dice(20), "d100": _dice(100),
    }
    for name in LEVEL_FUNCTIONS:
        h[name] = _level
    for name in DC_FUNCTIONS:
        h[name] = _dc
    return h
