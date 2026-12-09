"""Abstract execution of one PRC8 spell script at a concrete caster level.

This is an idiom extractor, not a compiler. It walks the parsed script (and
the include functions it calls) with the caster level known and everything
about the world either fixed by a documented convention or left symbolic:

* metamagic is off (PRCGetMetaMagicFeat() == 0), local variables and PRC
  switches are unset, the caster has no extra feats or class levels;
* dice stay symbolic (d6(nDice) is "nDice d6"), so maximise/empower
  branches fall away and the damage formula survives as dice text;
* the spell's target is an opaque creature, the area loop
  (MyFirstObjectInShape ... MyNextObjectInShape) runs its body once for one
  opaque creature in the shape;
* the engine-relevant gates are recorded as assumptions on the branch that
  executes them: spell resistance (PRCDoResistSpell), saving throws
  (PRCMySavingThrow and the Reflex-adjusted damage helpers) and touch
  attacks (PRCDoRanged/MeleeTouchAttack). Any other condition the script
  cannot decide (the target's hit dice, creature type, alignment ...) becomes
  a named assumption too, and the emitter refuses effects that depend on it.

The output is a list of applications: which effect primitives were applied,
to which object, for how long, under which assumptions.

Two worlds are run. In the "enemy" world the spell's target is a hostile
creature. In the "self" world (used for touch and personal spells, the same
convention scripts/d35e_import.py uses for touch buffs) the target is the
caster.

A spell that lays an area of effect (EffectAreaOfEffect) is also run as its
area's scripts (``area_locals`` given): OBJECT_SELF is the area, the
entering creature (OnEnter) or the creature the heartbeat loop visits
(GetFirstInPersistentObject) is the opaque enemy target, the area's creator
is the caster, and GetLocalInt on the area reads what the spell script set
on it (SetLocalInt on the area object, which the cast sees as an opaque
handle).
"""

import math
import re

from . import nss, sources


class Budget(Exception):
    pass


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Break(Exception):
    pass


class Continue(Exception):
    pass


class Halt(Exception):
    """The script returned from main()."""


# ---------------------------------------------------------------------------
# Abstract values
# ---------------------------------------------------------------------------


class U:
    """Unknown value with the reason it is unknown."""

    __slots__ = ("why",)

    def __init__(self, why):
        self.why = why

    def __repr__(self):
        return f"U({self.why})"

    def __eq__(self, other):
        return isinstance(other, U) and other.why == self.why

    def __hash__(self):
        return hash(("U", self.why))


class Sym:
    """A named engine constant whose numeric value is not vendored."""

    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name

    def __eq__(self, other):
        return isinstance(other, Sym) and other.name == self.name

    def __hash__(self):
        return hash(("Sym", self.name))


class Dice:
    __slots__ = ("terms", "bonus")

    def __init__(self, terms, bonus=0):
        merged = {}
        for n, s in terms:
            merged[s] = merged.get(s, 0) + n
        self.terms = tuple(sorted((n, s) for s, n in merged.items() if n))
        self.bonus = bonus

    def __repr__(self):
        return self.text()

    def text(self):
        parts = "+".join(f"{n}d{s}" for n, s in self.terms)
        if self.bonus:
            parts += f"{self.bonus:+d}"
        return parts

    def __eq__(self, other):
        return isinstance(other, Dice) and (self.terms, self.bonus) == (other.terms, other.bonus)

    def __hash__(self):
        return hash((self.terms, self.bonus))


class Scaled:
    """A fraction of a rolled amount (nDamage / 2 after a successful save)."""

    __slots__ = ("base", "factor")

    def __init__(self, base, factor):
        self.base, self.factor = base, factor

    def __repr__(self):
        return f"{self.base}*{self.factor}"

    def __eq__(self, other):
        return isinstance(other, Scaled) and (self.base, self.factor) == (other.base, other.factor)

    def __hash__(self):
        return hash((self.base, self.factor))


class Obj:
    __slots__ = ("kind", "area")

    def __init__(self, kind, area=None):
        self.kind, self.area = kind, area

    def __repr__(self):
        return f"Obj({self.kind})"

    def __eq__(self, other):
        return isinstance(other, Obj) and (self.kind, self.area) == (other.kind, other.area)

    def __hash__(self):
        return hash(("Obj", self.kind))


class Loc:
    __slots__ = ("kind",)

    def __init__(self, kind):
        self.kind = kind

    def __repr__(self):
        return f"Loc({self.kind})"

    def __eq__(self, other):
        return isinstance(other, Loc) and other.kind == self.kind

    def __hash__(self):
        return hash(("Loc", self.kind))


class Eff:
    __slots__ = ("prims",)

    def __init__(self, prims):
        self.prims = tuple(prims)

    def __repr__(self):
        return f"Eff{list(self.prims)}"


class Gate:
    """The result of an engine check the emitter knows (SR, save, touch)."""

    __slots__ = ("kind", "detail")

    def __init__(self, kind, detail=()):
        self.kind, self.detail = kind, tuple(detail)

    def label(self):
        return (self.kind,) + self.detail

    def __repr__(self):
        return f"Gate{self.label()}"


class Saved:
    """Damage already adjusted by a Reflex save (PRCGetReflexAdjustedDamage)."""

    __slots__ = ("amount", "save", "dc", "mode")

    def __init__(self, amount, save, dc, mode="half"):
        self.amount, self.save, self.dc, self.mode = amount, save, dc, mode

    def __repr__(self):
        return f"Saved({self.amount},{self.save},{self.mode})"


class Atom:
    """An undecidable predicate the script branched on."""

    __slots__ = ("label",)

    def __init__(self, label):
        self.label = label

    def __repr__(self):
        return f"Atom({self.label})"


class PredVal:
    """A truth value the script computed from an undecidable predicate (a
    helper that returns TRUE under one branch and FALSE under the other)."""

    __slots__ = ("pred",)

    def __init__(self, pred):
        self.pred = pred

    def __repr__(self):
        return f"PredVal({self.pred})"


class Pred:
    """A branch predicate: a constant, or a conjunction/disjunction of
    literals (label, polarity)."""

    def __init__(self, const=None, lits=(), op="and"):
        self.const = const
        self.lits = tuple(lits)
        self.op = op

    @staticmethod
    def lit(label, positive=True):
        return Pred(lits=[(label, positive)], op="and")

    def negate(self):
        if self.const is not None:
            return Pred(const=not self.const)
        flipped = [(l, not p) for l, p in self.lits]
        return Pred(lits=flipped, op="or" if self.op == "and" else "and")

    def both(self, other, op):
        for a, b in ((self, other), (other, self)):
            if a.const is not None:
                if op == "and":
                    return b if a.const else Pred(const=False)
                return Pred(const=True) if a.const else b
        if (len(self.lits) == 1 or self.op == op) and (len(other.lits) == 1 or other.op == op):
            lits = tuple(dict.fromkeys(self.lits + other.lits))
            labels = {l for l, _ in lits}
            if len(labels) < len(lits):
                # x and not x / x or not x
                return Pred(const=(op == "or"))
            return Pred(lits=lits, op=op)
        return Pred(lits=[(("mixed condition",), True)], op="and")

    def assumptions(self):
        """Literals a branch taken under this predicate may assume, or None
        when the predicate is a disjunction (no single assumption holds)."""
        if self.const is not None:
            return ()
        if self.op == "and" or len(self.lits) == 1:
            return self.lits
        return None

    def __repr__(self):
        return f"Pred({self.const}, {self.lits}, {self.op})"


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Values from Bioware's nwscript.nss (not vendored). Only the numeric ones
# the spell idioms need; all other engine constants stay symbolic.
BASE_CONSTANTS = {
    "TRUE": 1, "FALSE": 0,
    "RADIUS_SIZE_SMALL": 1.67, "RADIUS_SIZE_MEDIUM": 3.33, "RADIUS_SIZE_LARGE": 5.0,
    "RADIUS_SIZE_HUGE": 6.67, "RADIUS_SIZE_GARGANTUAN": 8.33, "RADIUS_SIZE_COLOSSAL": 10.0,
    "METAMAGIC_NONE": 0, "METAMAGIC_EMPOWER": 1, "METAMAGIC_EXTEND": 2,
    "METAMAGIC_MAXIMIZE": 4, "METAMAGIC_QUICKEN": 8, "METAMAGIC_SILENT": 16,
    "METAMAGIC_STILL": 32, "METAMAGIC_ANY": 255,
    "OBJECT_INVALID": None,
}
DAMAGE_BONUS = {f"DAMAGE_BONUS_{n}": n for n in range(1, 21)}
DAMAGE_BONUS_DICE = {"DAMAGE_BONUS_1d4": "1d4", "DAMAGE_BONUS_1d6": "1d6",
                     "DAMAGE_BONUS_1d8": "1d8", "DAMAGE_BONUS_1d10": "1d10",
                     "DAMAGE_BONUS_2d6": "2d6", "DAMAGE_BONUS_2d8": "2d8",
                     "DAMAGE_BONUS_2d4": "2d4", "DAMAGE_BONUS_2d10": "2d10",
                     "DAMAGE_BONUS_1d12": "1d12", "DAMAGE_BONUS_2d12": "2d12"}

# Constant families kept by name even where an include defines a number, so
# the emitter can read them (DAMAGE_TYPE_FORCE, SAVING_THROW_WILL ...).
SYMBOLIC = ("DAMAGE_TYPE_", "SAVING_THROW_", "SPELL_TARGET_", "DAMAGE_BONUS_", "AC_",
            "RACIAL_TYPE_", "SHAPE_", "DURATION_TYPE_", "ATTACK_BONUS_", "DAMAGE_POWER_",
            "ALIGNMENT_", "IMMUNITY_TYPE_", "ABILITY_", "SKILL_", "OBJECT_TYPE_")

DIE_FUNCS = {f"d{s}": s for s in (2, 3, 4, 6, 8, 10, 12, 20, 100)}

# Engine functions with a fixed answer under the cast conventions above.
FIXED = {
    "X2PreSpellCastCode": 1, "PreSpellCastHook": 1, "PRCGetMetaMagicFeat": 0,
    "GetMetaMagicFeat": 0, "SPGetPenetr": 0, "SpellDamagePerDice": 0, "GetLocalInt": 0,
    "GetLocalFloat": 0.0, "GetLocalString": "", "GetPersistantLocalInt": 0, "GetPRCSwitch": 0,
    "GetHasFeat": 0, "GetHasSpellEffect": 0, "GetLevelByClass": 0, "GetIsImmune": 0,
    "PRCGetIsAliveCreature": 1, "GetIsDead": 0, "CheckMetaMagic": 0,
    "GetHasMettle": 0, "GetIsPC": 0, "GetIsDM": 0, "GetPlotFlag": 0, "PRCGetHasEffect": 0,
    "GetCanCastSpell": 1, "GetIsEffectValid": 0, "IsTouchSpell": 0, "GetSpellCastItem": None,
    "PRCGetSpellCastItem": None, "GetIsResting": 0, "PRCGetDelayedSpellEffectsExpired": 0,
    "GetHasSpell": 0, "GetPersistantLocalObject": None, "GetLocalObject": None,
    "GetCurrentAction": 0, "GetBreakConcentrationCheck": 0, "DeathlessFrenzyCheck": 0,
    "GetIsInCombat": 1, "PRCGetLastSpellCastClass": 255, "GetGameDifficulty": 3,
    "GetIsPossessedFamiliar": 0, "GetHasEffect": 0, "MyPRCResistSpell": 0,
    "GetSpellSchool": Sym("SCHOOL"), "PRCGetUserSpecifiedSpellLevel": U("spell level"),
}

# Engine functions that only produce visuals, messages or bookkeeping.
NOOP = {
    "PRCSetSchool", "SignalEvent", "EventSpellCastAt", "SetLocalInt", "DeleteLocalInt",
    "SetLocalFloat", "SetLocalObject", "SetLocalString", "DeleteLocalObject",
    "DeleteLocalString", "FloatingTextStringOnCreature", "FloatingTextStrRefOnCreature",
    "SendMessageToPC", "DoDebug", "PRCSignalSpellEvent", "PRCBonusDamage", "SetAllAoEInts",
    "SpeakString", "PlaySound", "ActionDoCommand", "ClearAllActions", "PlayAnimation",
    "ActionPlayAnimation", "SetLocalLocation", "PRCRemoveEffectsFromSpell", "RemoveEffect",
    "PRCRemoveSpellEffects", "SetPersistantLocalInt", "SPEvilShift", "SPGoodShift",
    "SPLawShift", "SPChaosShift", "DecrementSpellCharges", "SetLocalSpellVariables",
    "MoonSpellSignal", "DispelMonitor", "AddEventScript", "RemoveEventScript",
    "ActionCastFakeSpellAtObject", "ActionCastFakeSpellAtLocation", "SetCommandable",
    "FloatingTextStringOnCreatureNoLog", "PrintString", "WriteTimestampedLogEntry",
    "SetEffectCreator", "SetEffectCasterLevel", "SetEffectSpellId", "StoreSpellVariables",
    "PRCSetLastSpellCastClass", "MultisummonPreSummon", "SetPlotFlag",
}
VISUAL = {"EffectVisualEffect", "EffectBeam", "ItemPropertyVisualEffect"}
# Engine calls that put the spell's work outside an effect application.
NOTED = {
    "ActionStartConversation": "source: interactive conversation",
    "StartDynamicConversation": "source: interactive conversation",
    "ActionCastSpellAtObject": "source: casts another spell",
    "ActionCastSpellAtLocation": "source: casts another spell",
    "JumpToLocation": "needs primitive: teleport",
    "ActionJumpToLocation": "needs primitive: teleport",
    "CreateItemOnObject": "needs primitive: create an item",
    "ActionAttack": "needs primitive: forced attack",
}
WRAP = {"SupernaturalEffect", "ExtraordinaryEffect", "MagicalEffect", "TagEffect",
        "UnyieldingEffect", "SetEffectCreator", "SetEffectSpellId", "SetEffectCasterLevel",
        "IgnoreEffectImmunity"}
CASTER_LEVEL = {"PRCGetCasterLevel", "GetCasterLevel", "GetTotalCastingLevel",
                "GetInvokerLevel", "PRCGetLevelByClass_Caster", "GetLevelForSpell"}
SAVE_DC = {"PRCGetSaveDC", "PRCGetSpellSaveDC", "GetSpellSaveDC", "GetEpicSpellSaveDC",
           "GetInvocationSaveDC", "PRCGetSaveDCForSpell"}
SAVE_CALLS = {"PRCMySavingThrow": 0, "MySavingThrow": 0, "PRCSavingThrow": 0}
DIRECT_SAVES = {"ReflexSave": "SAVING_THROW_REFLEX", "FortitudeSave": "SAVING_THROW_FORT",
                "WillSave": "SAVING_THROW_WILL", "PRCReflexSave": "SAVING_THROW_REFLEX",
                "PRCFortitudeSave": "SAVING_THROW_FORT", "PRCWillSave": "SAVING_THROW_WILL"}
SR_CALLS = {"PRCDoResistSpell", "MyResistSpell", "ResistSpell", "PRCMyResistSpell",
            "DoResistSpell"}
TOUCH_CALLS = {"PRCDoRangedTouchAttack": True, "PRCDoMeleeTouchAttack": False,
               "TouchAttackRanged": True, "TouchAttackMelee": False,
               "PRCDoTouchAttack": None}
REFLEX_ADJUSTED = {"PRCGetReflexAdjustedDamage", "GetReflexAdjustedDamage",
                   "PRCGetReflexAdjustedDamageEx"}
APPLY = {"SPApplyEffectToObject", "ApplyEffectToObject", "PRCApplyEffectToObject"}
FIRST_IN_SHAPE = {"MyFirstObjectInShape", "GetFirstObjectInShape"}
NEXT_IN_SHAPE = {"MyNextObjectInShape", "GetNextObjectInShape"}
RACIAL = {"MyPRCGetRacialType", "GetRacialType", "PRCGetRacialType"}
TARGET_OBJECT = {"PRCGetSpellTargetObject", "GetSpellTargetObject"}
TARGET_LOCATION = {"PRCGetSpellTargetLocation", "GetSpellTargetLocation"}
FRIENDLY = {"GetIsReactionTypeFriendly", "GetIsFriend", "GetFactionEqual",
            "GetIsReactionTypeNeutral"}
HOSTILE = {"GetIsEnemy", "GetIsReactionTypeHostile"}
DURATION = {"RoundsToSeconds": 6.0, "TurnsToSeconds": 60.0, "MinutesToSeconds": 60.0,
            "HoursToSeconds": 3600.0}
# Target-world queries the script may branch on: each becomes an assumption.
TARGET_QUERIES = {
    "GetHitDice": "target hit dice", "GetAlignmentGoodEvil": "target alignment",
    "GetAlignmentLawChaos": "target alignment", "GetAbilityScore": "an ability score",
    "GetAbilityModifier": "an ability modifier", "GetCurrentHitPoints": "current hit points",
    "GetMaxHitPoints": "maximum hit points", "GetCreatureSize": "creature size",
    "PRCGetCreatureSize": "creature size", "GetDistanceBetween": "distance",
    "GetDistanceToObject": "distance", "GetDistanceBetweenLocations": "distance",
    "GetAppearanceType": "creature appearance", "GetGender": "creature gender",
    "GetSubRace": "creature subtype", "Random": "a random number",
    "GetIsPlayableRacialType": "creature type", "PRCAmIAHumanoid": "creature type",
    "GetHasSpellImmunity": "spell immunity", "GetSkillRank": "a skill rank",
    "GetBaseItemType": "item type",
    "GetItemInSlot": "equipped items", "GetIsDay": "time of day", "GetIsNight": "time of day",
    "GetIsAreaAboveGround": "area", "GetIsAreaInterior": "area", "GetTag": "object tag",
    "GetResRef": "object resref", "GetAC": "target AC", "GetLevelByPosition": "class levels",
    "GetClassByPosition": "class levels", "GetFortitudeSavingThrow": "a save bonus",
    "GetReflexSavingThrow": "a save bonus", "GetWillSavingThrow": "a save bonus",
}


# ---------------------------------------------------------------------------
# Interpreter
# ---------------------------------------------------------------------------


class Run:
    """One abstract execution of a script's main() at a caster level."""

    MAX_STEPS = 60000
    MAX_DEPTH = 24

    def __init__(self, path, level, spell_id, world, label_ids, area_locals=None):
        self.funcs, self.globs, self.files = sources.program(path)
        # An area script (None for a spell script): the locals its spell
        # set on the area object.
        self.area_locals = area_locals
        # SetLocalInt calls on an opaque object (the area handle) by the
        # spell script.
        self.locals_set = {}
        self.level = level
        self.spell_id = spell_id
        self.world = world
        self.label_ids = label_ids
        self.steps = 0
        self.depth = 0
        self.apps = []
        self.notes = set()
        self.assume = ()
        self.global_vals = {}
        self.called = set()
        self.returns = []
        self.stack = []
        self.later = False

    # -- entry -----------------------------------------------------------
    def main(self):
        if "main" not in self.funcs:
            raise KeyError("script has no main()")
        params, body = self.funcs["main"]
        frame = {}
        try:
            self.block(body, frame)
        except (Halt, Return):
            pass
        return self.apps

    # -- statements ------------------------------------------------------
    def tick(self):
        self.steps += 1
        if self.steps > self.MAX_STEPS:
            raise Budget("step budget")

    def block(self, stmt, frame):
        if stmt[0] == "block":
            for s in stmt[1]:
                self.stmt(s, frame)
            return
        self.stmt(stmt, frame)

    def stmt(self, s, frame):
        self.tick()
        kind = s[0]
        if kind == "block":
            self.block(s, frame)
        elif kind == "decl":
            for name, init in s[2]:
                frame[name] = self.default(s[1]) if init is None else self.eval(init, frame)
        elif kind == "expr":
            self.eval(s[1], frame)
        elif kind == "if":
            self.if_stmt(s, frame)
        elif kind == "while":
            self.loop(None, s[1], None, s[2], frame)
        elif kind == "for":
            if s[1] is not None:
                self.eval(s[1], frame)
            self.loop(None, s[2], s[3], s[4], frame)
        elif kind == "do":
            self.loop(s[1], s[2], None, s[1], frame, do=True)
        elif kind == "switch":
            self.switch(s, frame)
        elif kind == "return":
            raise Return(None if s[1] is None else self.eval(s[1], frame))
        elif kind == "break":
            raise Break()
        elif kind == "continue":
            raise Continue()
        elif kind in ("case", "default"):
            pass

    def default(self, typ):
        if typ == "int":
            return 0
        if typ == "float":
            return 0.0
        if typ == "string":
            return ""
        if typ == "effect":
            return Eff([])
        if typ == "object":
            return Obj("none")
        if typ.startswith("struct"):
            return {}
        return U("uninitialised " + typ)

    def if_stmt(self, s, frame):
        """Execute an if statement. On a predicate the script cannot decide,
        both branches run under their assumptions. When one branch leaves
        the function (an early return), the code after the if runs only
        under the other branch's assumptions, which then persist, and the
        function's result becomes conditional on the predicate."""
        _, cond, then, other = s
        pred = self.pred(cond, frame)
        if pred.const is not None:
            branch = then if pred.const else other
            if branch is not None:
                self.block(branch, frame)
            return
        outer = self.assume
        snapshot = dict(frame)
        stayed, returned, jumped = [], [], []
        for p, branch in ((pred, then), (pred.negate(), other)):
            lits = p.assumptions()
            local = dict(snapshot)
            if lits is None:
                heads = {str(l[0]) for l, _ in p.lits}
                label = (heads.pop() + " (one of several)",) if len(heads) == 1 else (
                    "disjunctive condition",)
                here = outer + ((label, True),)
            else:
                if any((l, not v) in outer for l, v in lits):
                    continue  # contradicts an assumption already made
                here = outer + tuple(x for x in lits if x not in outer)
            self.assume = here
            try:
                if branch is not None:
                    self.block(branch, local)
            except Return as r:
                returned.append((p, r.value))
                continue
            except Halt:
                returned.append((p, None))
                continue
            except (Break, Continue) as jump:
                jumped.append((here, local, jump))
                continue
            finally:
                self.assume = outer
            stayed.append((here, local))
        if jumped and not stayed and not returned:
            # Both branches leave the loop body the same way.
            kinds = {type(j) for _, _, j in jumped}
            frame.clear()
            frame.update(jumped[0][1])
            raise (Break() if Break in kinds else Continue())
        if jumped and not stayed:
            raise jumped[0][2]
        if not stayed:
            if self.depth == 0:
                raise Halt()
            if len(returned) == 2:
                raise Return(_choose(returned[0][0], returned[0][1], returned[1][1]))
            raise Return(returned[0][1] if returned else U("branching return"))
        if len(stayed) == 1:
            self.assume = stayed[0][0]
            if returned and self.returns:
                self.returns[-1].append(returned[0])
        results = [r for _, r in stayed]
        merged = {}
        for k in set().union(*results):
            vals = [r.get(k) for r in results]
            if all(_same(v, vals[0]) for v in vals):
                merged[k] = vals[0]
            elif len(stayed) == 2 and k in results[0] and k in results[1]:
                merged[k] = choice(pred, vals[0], vals[1])
            else:
                merged[k] = U("merged " + k)
        frame.clear()
        frame.update(merged)

    def loop(self, first, cond, step, body, frame, do=False):
        for i in range(200):
            if not (do and i == 0):
                if cond is None:
                    pred = Pred(const=True)
                else:
                    pred = self.pred(cond, frame)
                if pred.const is False:
                    return
                if pred.const is None:
                    # Unknown loop condition: one pass under the assumption.
                    lits = pred.assumptions()
                    outer = self.assume
                    self.assume = outer + (lits if lits is not None
                                           else ((("disjunctive condition",), True),))
                    try:
                        self.block(body, frame)
                    except (Break, Continue):
                        pass
                    finally:
                        self.assume = outer
                    return
            try:
                self.block(body, frame)
            except Break:
                return
            except Continue:
                pass
            if step is not None:
                self.eval(step, frame)
        self.notes.add("loop bound")

    def switch(self, s, frame):
        value = self.eval(s[1], frame)
        body = s[2]
        start = None
        if not isinstance(value, (U, Gate, Atom)):
            for i, st in enumerate(body):
                if st[0] == "case":
                    v = self.eval(st[1], frame)
                    if _same(v, value):
                        start = i
                        break
            if start is None:
                for i, st in enumerate(body):
                    if st[0] == "default":
                        start = i
                        break
            if start is None:
                return
            try:
                for st in body[start:]:
                    self.stmt(st, frame)
            except Break:
                pass
            return
        # Unknown scrutinee: every case under its own assumption.
        outer = self.assume
        for i, st in enumerate(body):
            if st[0] not in ("case", "default"):
                continue
            self.assume = outer + (((f"switch on {_why(value)}",), True),)
            local = dict(frame)
            try:
                for nxt in body[i + 1:]:
                    self.stmt(nxt, local)
            except Break:
                pass
            except Return:
                pass
            finally:
                self.assume = outer

    # -- predicates ------------------------------------------------------
    def pred(self, e, frame):
        kind = e[0]
        if kind == "un" and e[1] == "!":
            return self.pred(e[2], frame).negate()
        if kind == "bin" and e[1] in ("&&", "||"):
            a = self.pred(e[2], frame)
            if a.const is not None and ((e[1] == "&&") != a.const):
                return a  # short circuit
            b = self.pred(e[3], frame)
            return a.both(b, "and" if e[1] == "&&" else "or")
        if kind == "bin" and e[1] in ("==", "!=", ">", "<", ">=", "<="):
            a, b = self.eval(e[2], frame), self.eval(e[3], frame)
            p = self.compare(e[1], a, b)
            if p is not None:
                return p
            v = _cmp(e[1], a, b)
            return self.truth(v)
        return self.truth(self.eval(e, frame))

    def truth(self, v):
        if isinstance(v, bool):
            return Pred(const=v)
        if isinstance(v, (int, float)):
            return Pred(const=bool(v))
        if isinstance(v, str):
            return Pred(const=bool(v))
        if isinstance(v, Gate):
            return Pred.lit(v.label(), True)
        if isinstance(v, Atom):
            return Pred.lit(v.label, True)
        if isinstance(v, PredVal):
            return v.pred
        if isinstance(v, (Saved, Scaled)):
            return Pred(const=True)
        if isinstance(v, Choice):
            ta, tb = self.truth(v.a), self.truth(v.b)
            if ta.const is not None and ta.const == tb.const:
                return ta
            if ta.const is not None and tb.const is not None:
                return v.pred if ta.const else v.pred.negate()
            return Pred.lit(("unknown", "conditional value"), True)
        if isinstance(v, Obj):
            return Pred(const=v.kind != "none")
        if isinstance(v, Dice):
            return Pred(const=True)
        if isinstance(v, (Eff, Loc)):
            return Pred(const=True)
        if v is None:
            return Pred(const=False)
        if isinstance(v, U):
            return Pred.lit(("unknown", v.why), True)
        return Pred.lit(("unknown", type(v).__name__), True)

    def compare(self, op, a, b):
        """Predicates for comparisons involving gates and atoms."""
        if isinstance(b, PredVal) and not isinstance(a, PredVal):
            a, b = b, a
        if isinstance(a, PredVal) and isinstance(b, (int, float)) and b in (0, 1):
            positive = {("==", 1): True, ("!=", 0): True, (">", 0): True, (">=", 1): True,
                        ("==", 0): False, ("!=", 1): False, ("<", 1): False,
                        ("<=", 0): False}.get((op, b))
            if positive is not None:
                return a.pred if positive else a.pred.negate()
        if isinstance(b, (Gate, Atom)) and not isinstance(a, (Gate, Atom)):
            flip = {">": "<", "<": ">", ">=": "<=", "<=": ">="}
            a, b, op = b, a, flip.get(op, op)
        if isinstance(a, (Gate, Atom)) and isinstance(b, (int, float)):
            label = a.label() if isinstance(a, Gate) else a.label
            positive = {
                ("==", 0): False, ("!=", 0): True, (">", 0): True, ("<=", 0): False,
                (">=", 1): True, ("<", 1): False, ("==", 1): True, ("!=", 1): False,
                ("==", 2): None, (">", 1): None,
            }.get((op, b))
            if positive is None:
                return Pred.lit(label + (op, b), True)
            return Pred.lit(label, positive)
        if isinstance(a, RacialOf) or isinstance(b, RacialOf):
            r, other = (a, b) if isinstance(a, RacialOf) else (b, a)
            if self.world == "self" and r.obj.kind in ("target", "caster"):
                return Pred(const=op == "!=")
            name = other.name if isinstance(other, Sym) else str(other)
            p = Pred.lit(("target creature type", name), True)
            return p if op == "==" else p.negate() if op == "!=" else Pred.lit(
                ("target creature type", name, op), True)
        if isinstance(a, Obj) and isinstance(b, Obj) and op in ("==", "!="):
            eq = self.same_object(a, b)
            if eq is None:
                p = Pred.lit(("target is the caster",), True)
                return p if op == "==" else p.negate()
            return Pred(const=eq if op == "==" else not eq)
        return None

    def same_object(self, a, b):
        if a.kind == b.kind and a.kind != "area":
            return True
        kinds = {a.kind, b.kind}
        if "none" in kinds:
            return False
        if kinds == {"target", "caster"}:
            return True if self.world == "self" else False
        if "area" in kinds and "caster" in kinds:
            return False
        if kinds == {"area", "target"}:
            return False
        return None

    # -- expressions -----------------------------------------------------
    def eval(self, e, frame):
        self.tick()
        kind = e[0]
        if kind == "num":
            return e[1]
        if kind == "str":
            return e[1]
        if kind == "id":
            return self.lookup(e[1], frame)
        if kind == "call":
            return self.call(e[1], e[2], frame)
        if kind == "assign":
            return self.assign(e, frame)
        if kind == "bin":
            op = e[1]
            if op in ("&&", "||"):
                p = self.pred(e, frame)
                if p.const is not None:
                    return int(p.const)
                return _pred_value(p)
            a, b = self.eval(e[2], frame), self.eval(e[3], frame)
            if op in ("==", "!=", ">", "<", ">=", "<="):
                p = self.compare(op, a, b)
                if p is not None:
                    return int(p.const) if p.const is not None else _pred_value(p)
                return _cmp(op, a, b)
            return _arith(op, a, b)
        if kind == "un":
            v = self.eval(e[2], frame)
            if e[1] == "-":
                return _arith("*", v, -1)
            if e[1] == "+":
                return v
            if e[1] == "!":
                p = self.truth(v).negate()
                return int(p.const) if p.const is not None else _pred_value(p)
            if e[1] == "~":
                return ~v if isinstance(v, int) else U("bitwise not")
        if kind == "tern":
            p = self.pred(e[1], frame)
            if p.const is not None:
                return self.eval(e[2] if p.const else e[3], frame)
            a, b = self.eval(e[2], frame), self.eval(e[3], frame)
            return a if _same(a, b) else U("conditional value")
        if kind in ("post", "pre"):
            old = self.eval(e[2], frame)
            new = _arith("+" if e[1] == "++" else "-", old, 1)
            self.store(e[2], new, frame)
            return old if kind == "post" else new
        if kind == "member":
            base = self.eval(e[1], frame)
            if isinstance(base, dict):
                return base.get(e[2], U("struct field " + e[2]))
            if isinstance(base, (list, tuple)) and e[2] in ("x", "y", "z"):
                return base["xyz".index(e[2])]
            return U("member " + e[2])
        if kind == "seq":
            v = None
            for item in e[1]:
                v = self.eval(item, frame)
            return v
        if kind == "vec":
            return [self.eval(x, frame) for x in e[1]]
        return U("expression " + kind)

    def assign(self, e, frame):
        _, op, target, value = e
        v = self.eval(value, frame)
        if op != "=":
            v = _arith(op[:-1], self.eval(target, frame), v)
        self.store(target, v, frame)
        return v

    def store(self, target, v, frame):
        if target[0] == "id":
            name = target[1]
            if name in frame or name not in self.globs:
                frame[name] = v
            else:
                self.global_vals[name] = v
        elif target[0] == "member":
            base = self.eval(target[1], frame)
            if isinstance(base, dict):
                base[target[2]] = v

    def lookup(self, name, frame):
        if name in frame:
            return frame[name]
        if name.startswith(SYMBOLIC):
            return Sym(name)
        if name == "OBJECT_SELF":
            return Obj("caster") if self.area_locals is None else Obj("aoe object")
        if name == "OBJECT_INVALID":
            return Obj("none")
        if name in self.global_vals:
            return self.global_vals[name]
        if name in self.globs:
            init = self.globs[name]
            self.global_vals[name] = U("cycle " + name)
            val = 0 if init is None else self.eval(init, {})
            self.global_vals[name] = val
            return val
        if name in BASE_CONSTANTS:
            v = BASE_CONSTANTS[name]
            return Obj("none") if v is None else v
        if name.startswith("SPELL_") and name[6:] in self.label_ids:
            return self.label_ids[name[6:]]
        if name.isupper() or name[:1].isupper() and "_" in name:
            return Sym(name)
        return U("variable " + name)

    # -- calls -----------------------------------------------------------
    def args(self, args, frame):
        return [self.eval(a, frame) for a in args]

    def call(self, name, raw, frame):
        self.called.add(name)
        # Calls whose arguments are actions are evaluated as the action.
        if name == "DelayCommand":
            if len(raw) < 2:
                return None
            delay = self.eval(raw[0], frame)
            later = isinstance(delay, (int, float)) and delay >= 6.0
            outer = self.later
            self.later = outer or later
            try:
                return self.eval(raw[1], frame)
            finally:
                self.later = outer
        if name == "AssignCommand":
            return self.eval(raw[1], frame) if len(raw) > 1 else None
        handler = BUILTINS.get(name)
        if handler is not None:
            return handler(self, self.args(raw, frame))
        if name in CASTER_LEVEL:
            return self.level
        if name in FIXED:
            self.args(raw, frame)
            v = FIXED[name]
            return Obj("none") if v is None else v
        if name in NOOP:
            self.args(raw, frame)
            return 0
        if name in self.funcs and name != "main":
            return self.inline(name, raw, frame)
        if name.startswith(("Effect", "PRCEffect", "ItemProperty")):
            self.args(raw, frame)
            return Eff([dict(k="other", name=name)])
        if name in NOTED:
            self.args(raw, frame)
            self.notes.add(NOTED[name])
            return 0
        if name in TARGET_QUERIES:
            return Atom((TARGET_QUERIES[name],))
        self.args(raw, frame)
        return U("call " + name)

    def inline(self, name, raw, frame):
        params, body = self.funcs[name]
        if name in self.stack:
            self.args(raw, frame)
            if self.later:
                # A helper that re-schedules itself a round later (damage
                # over time): record that the spell acts on later rounds.
                self.apps.append(dict(dtype=None, prims=(dict(k="other", name=name),),
                                      obj=Obj("unknown"), duration=None, assume=self.assume,
                                      later=True))
            return U("recursive call " + name)
        if self.depth >= self.MAX_DEPTH:
            raise Budget("call depth")
        local = {}
        values = self.args(raw, frame)
        for i, (pname, default) in enumerate(params):
            if i < len(values):
                local[pname] = values[i]
            elif default is not None:
                local[pname] = self.eval(default, {})
            else:
                local[pname] = U("missing argument " + pname)
        self.depth += 1
        self.stack.append(name)
        outer = self.assume
        self.returns.append([])
        result = None
        try:
            self.block(body, local)
        except Return as r:
            result = r.value
        finally:
            self.depth -= 1
            self.stack.pop()
            self.assume = outer
            pending = self.returns.pop()
        for p, v in reversed(pending):
            result = _choose(p, v, result)
        return result

    # -- side effects ------------------------------------------------------
    def apply(self, dtype, eff, obj, duration, extra=()):
        for i, v in enumerate((dtype, eff, obj, duration)):
            if isinstance(v, Choice):
                # One application per arm, each under its branch's assumption.
                for p, arm in ((v.pred, v.a), (v.pred.negate(), v.b)):
                    args = [dtype, eff, obj, duration]
                    args[i] = arm
                    lits = p.assumptions()
                    lits = lits if lits is not None else ((("disjunctive condition",), True),)
                    outer = self.assume
                    if any((l, not x) in outer for l, x in lits):
                        continue
                    self.assume = outer + tuple(x for x in lits if x not in outer)
                    try:
                        self.apply(*args, extra=extra)
                    finally:
                        self.assume = outer
                return
        if not isinstance(eff, Eff):
            self.apps.append(dict(dtype=dtype, prims=(dict(k="unknown effect",
                                                           name=_why(eff)),),
                                  obj=obj, duration=duration, assume=self.assume + extra,
                                  later=self.later))
            return
        prims = tuple(p for p in eff.prims if p["k"] != "visual")
        if not prims:
            return
        assume = tuple(dict.fromkeys(self.assume + tuple(extra)))
        self.apps.append(dict(dtype=dtype, prims=prims, obj=obj, duration=duration,
                              assume=assume, later=self.later))


class Choice:
    """A value that differs between the two branches of an undecided
    predicate: ``pred ? a : b``. Arithmetic distributes over the arms."""

    __slots__ = ("pred", "a", "b")

    def __init__(self, pred, a, b):
        self.pred, self.a, self.b = pred, a, b

    def __repr__(self):
        return f"Choice({self.pred.lits}, {self.a}, {self.b})"

    def __eq__(self, other):
        return isinstance(other, Choice) and (self.pred.lits, self.pred.op, self.a, self.b) == (
            other.pred.lits, other.pred.op, other.a, other.b)

    def __hash__(self):
        return hash(("Choice", self.pred.lits))


def choice(pred, a, b):
    return a if _same(a, b) else Choice(pred, a, b)


class RacialOf:
    __slots__ = ("obj",)

    def __init__(self, obj):
        self.obj = obj

    def __repr__(self):
        return f"RacialOf({self.obj})"


def _why(v):
    if isinstance(v, U):
        return v.why
    if isinstance(v, Atom):
        return " ".join(map(str, v.label))
    return type(v).__name__


def _same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, (Eff,)):
        return a.prims == b.prims
    if isinstance(a, dict):
        return a is b or a == b
    try:
        return a == b
    except Exception:
        return False


def _pred_value(p):
    if p.const is not None:
        return int(p.const)
    return PredVal(p)


def _choose(p, a, b):
    """The value of "p ? a : b" for a predicate the script cannot decide."""
    if _same(a, b):
        return a
    if a == 1 and b == 0 and isinstance(a, int) and isinstance(b, int):
        return PredVal(p)
    if a == 0 and b == 1 and isinstance(a, int) and isinstance(b, int):
        return PredVal(p.negate())
    return U("conditional return")


def _cmp(op, a, b):
    if isinstance(a, Choice):
        x, y = _cmp(op, a.a, b), _cmp(op, a.b, b)
        if _same(x, y):
            return x
        if isinstance(x, int) and isinstance(y, int):
            return _pred_value(a.pred if x else a.pred.negate())
        return U("comparison of a conditional value")
    if isinstance(b, Choice):
        x, y = _cmp(op, a, b.a), _cmp(op, a, b.b)
        if _same(x, y):
            return x
        if isinstance(x, int) and isinstance(y, int):
            return _pred_value(b.pred if x else b.pred.negate())
        return U("comparison of a conditional value")
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return int({"==": a == b, "!=": a != b, ">": a > b, "<": a < b,
                    ">=": a >= b, "<=": a <= b}[op])
    if isinstance(a, str) and isinstance(b, str):
        return int({"==": a == b, "!=": a != b}.get(op, False))
    if isinstance(a, Sym) and isinstance(b, Sym) and op in ("==", "!="):
        return int((a == b) == (op == "=="))
    if isinstance(a, Obj) and isinstance(b, Obj) and op in ("==", "!="):
        return int((a.kind == b.kind) == (op == "=="))
    if isinstance(a, (Dice, Saved, Scaled)) and isinstance(b, (int, float)) and b <= 0 and op in (">", "!="):
        return 1  # rolled damage is positive
    if isinstance(a, Atom):
        return Atom(a.label + (op, str(b)))
    if isinstance(b, Atom):
        return Atom(b.label + (op, str(a)))
    return U(f"comparison {_why(a)} {op} {_why(b)}")


def _arith(op, a, b):
    if isinstance(a, Choice):
        return choice(a.pred, _arith(op, a.a, b), _arith(op, a.b, b))
    if isinstance(b, Choice):
        return choice(b.pred, _arith(op, a, b.a), _arith(op, a, b.b))
    num = (int, float)
    if isinstance(a, bool):
        a = int(a)
    if isinstance(b, bool):
        b = int(b)
    if isinstance(a, num) and isinstance(b, num):
        try:
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                if b == 0:
                    return U("division by zero")
                if isinstance(a, int) and isinstance(b, int):
                    return int(a / b)  # NWScript truncates toward zero
                return a / b
            if op == "%":
                return int(math.fmod(a, b)) if b else U("modulo by zero")
            if isinstance(a, int) and isinstance(b, int):
                if op == "&":
                    return a & b
                if op == "|":
                    return a | b
                if op == "^":
                    return a ^ b
                if op == "<<":
                    return a << b
                if op in (">>", ">>>"):
                    return a >> b
        except (OverflowError, ValueError):
            return U("arithmetic")
        return U("arithmetic " + op)
    if op == "&" and (a == 0 or b == 0) and not isinstance(a, (Dice, Saved)):
        return 0  # metamagic and flag tests against an unset value
    if isinstance(a, Dice) and isinstance(b, int):
        if op == "+":
            return Dice(a.terms, a.bonus + b)
        if op == "-":
            return Dice(a.terms, a.bonus - b)
        if op == "*" and b == 1:
            return a
        if op == "/" and b == 1:
            return a
        if op == "/" and b > 1:
            return Scaled(a, 1 / b)
        if op == "*" and b > 1:
            return Scaled(a, b)
    if isinstance(b, Dice) and isinstance(a, int) and op == "+":
        return Dice(b.terms, b.bonus + a)
    if isinstance(a, Dice) and isinstance(b, Dice) and op == "+":
        return Dice(a.terms + b.terms, a.bonus + b.bonus)
    if isinstance(a, Scaled) and isinstance(b, int) and op in ("+", "-") and b == 0:
        return a
    if isinstance(a, Saved) and isinstance(b, int) and op in ("+", "-") and b == 0:
        return a
    if isinstance(a, U):
        return a
    if isinstance(b, U):
        return b
    return U(f"arithmetic {_why(a)} {op} {_why(b)}")


def _int(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return None


# ---------------------------------------------------------------------------
# Builtins: the engine functions the idioms are built from
# ---------------------------------------------------------------------------

BUILTINS = {}


def builtin(*names):
    def wrap(fn):
        for n in names:
            BUILTINS[n] = fn
        return fn
    return wrap


def _arg(a, i, default=None):
    return a[i] if i < len(a) else default


for _die, _sides in DIE_FUNCS.items():
    def _roll(run, a, _s=_sides):
        n = _int(_arg(a, 0, 1))
        if n is None:
            return U("dice count")
        if n <= 0:
            return 0
        return Dice([(n, _s)])
    BUILTINS[_die] = _roll


@builtin("min", "PRCMin")
def _min(run, a):
    x, y = _arg(a, 0), _arg(a, 1)
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return min(x, y)
    return U("min of unknown")


@builtin("max", "PRCMax")
def _max(run, a):
    x, y = _arg(a, 0), _arg(a, 1)
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return max(x, y)
    return U("max of unknown")


@builtin("abs")
def _abs(run, a):
    x = _arg(a, 0)
    return abs(x) if isinstance(x, (int, float)) else U("abs")


@builtin("FloatToInt")
def _f2i(run, a):
    x = _arg(a, 0)
    return int(x) if isinstance(x, (int, float)) else U("FloatToInt")


@builtin("IntToFloat")
def _i2f(run, a):
    x = _arg(a, 0)
    return float(x) if isinstance(x, (int, float)) else U("IntToFloat")


@builtin("FeetToMeters")
def _f2m(run, a):
    x = _arg(a, 0)
    return x * 0.3048 if isinstance(x, (int, float)) else U("FeetToMeters")


@builtin("YardsToMeters")
def _y2m(run, a):
    x = _arg(a, 0)
    return x * 0.9144 if isinstance(x, (int, float)) else U("YardsToMeters")


for _fn, _factor in DURATION.items():
    def _dur(run, a, _f=_factor):
        x = _arg(a, 0)
        return float(x) * _f if isinstance(x, (int, float)) else U("duration")
    BUILTINS[_fn] = _dur


@builtin("PRCGetMetaMagicDuration", "PRCGetScaledDuration")
def _mmdur(run, a):
    return _arg(a, 0, U("duration"))


@builtin("PRCGetSpellId", "GetSpellId")
def _sid(run, a):
    return run.spell_id


@builtin(*TARGET_OBJECT)
def _target(run, a):
    return Obj("caster") if run.world == "self" else Obj("target")


@builtin(*TARGET_LOCATION)
def _tloc(run, a):
    return Loc("target")


@builtin("GetLocation")
def _loc(run, a):
    o = _arg(a, 0)
    if isinstance(o, Obj):
        return Loc(o.kind)
    return Loc("unknown")


@builtin("GetItemPossessor", "GetMaster", "PRCGetSpellCaster")
def _owner(run, a):
    return U("object owner")


@builtin("GetAreaOfEffectCreator")
def _area_creator(run, a):
    return U("object owner") if run.area_locals is None else Obj("caster")


@builtin("GetEnteringObject")
def _entering(run, a):
    return U("call GetEnteringObject") if run.area_locals is None else Obj("target")


@builtin("EffectAreaOfEffect")
def _area_effect(run, a):
    """The area's vfx_persistent.2da row (a constant name or a row number)
    and any OnEnter, heartbeat and OnExit scripts the call names."""
    args = tuple(v.name if isinstance(v, Sym) else v for v in a)
    return Eff([dict(k="other", name="EffectAreaOfEffect", args=args)])


@builtin("SetLocalInt")
def _set_local(run, a):
    o, name, value = _arg(a, 0), _arg(a, 1), _arg(a, 2)
    if isinstance(o, Obj) and o.kind == "none" and isinstance(name, str):
        run.locals_set[name] = value
    return 0


@builtin("GetLocalInt")
def _get_local(run, a):
    o, name = _arg(a, 0), _arg(a, 1)
    if run.area_locals is not None and isinstance(o, Obj) and o.kind == "aoe object":
        return run.area_locals.get(name, 0)
    return 0


@builtin(*FIRST_IN_SHAPE)
def _first(run, a):
    shape, size, loc = _arg(a, 0), _arg(a, 1), _arg(a, 2)
    return Obj("area", (shape, size, loc))


@builtin(*NEXT_IN_SHAPE)
def _next(run, a):
    return Obj("none")


@builtin("GetFirstInPersistentObject")
def _first_aoe(run, a):
    return Obj("aoe") if run.area_locals is None else Obj("target")


@builtin("GetNextInPersistentObject")
def _next_aoe(run, a):
    return Obj("none")


@builtin("GetObjectType")
def _object_type(run, a):
    o = _arg(a, 0)
    if isinstance(o, Obj) and o.kind in ("target", "area", "caster", "aoe"):
        return Sym("OBJECT_TYPE_CREATURE")
    return Atom(("object type",))


@builtin("GetIsObjectValid")
def _valid(run, a):
    o = _arg(a, 0)
    if isinstance(o, Obj):
        return int(o.kind != "none")
    return U("object validity")


@builtin(*SAVE_DC)
def _dc(run, a):
    return Sym("SPELL_DC")


@builtin(*SR_CALLS)
def _sr(run, a):
    return Gate("sr")


@builtin(*TOUCH_CALLS)
def _touch(run, a):
    return Gate("touch", ("ranged",))


BUILTINS["PRCDoMeleeTouchAttack"] = lambda run, a: Gate("touch", ("melee",))
BUILTINS["TouchAttackMelee"] = lambda run, a: Gate("touch", ("melee",))


def _save_type(v):
    if isinstance(v, Sym):
        return v.name
    return _why(v)


def _dc_label(v):
    if isinstance(v, Sym) and v.name == "SPELL_DC":
        return "spell"
    if isinstance(v, int):
        return f"fixed {v}"
    return "computed"


@builtin(*SAVE_CALLS)
def _save(run, a):
    kind, target, dc, descriptor = _arg(a, 0), _arg(a, 1), _arg(a, 2), _arg(a, 3)
    return Gate("save", (_save_type(kind), _dc_label(dc), _save_type(descriptor)
                         if descriptor is not None else "SAVING_THROW_TYPE_NONE"))


for _fn, _kind in DIRECT_SAVES.items():
    def _dsave(run, a, _k=_kind):
        return Gate("save", (_k, _dc_label(_arg(a, 1)), _save_type(_arg(a, 2))
                             if _arg(a, 2) is not None else "SAVING_THROW_TYPE_NONE"))
    BUILTINS[_fn] = _dsave


@builtin(*REFLEX_ADJUSTED)
def _reflex(run, a):
    amount, target, dc, descriptor = _arg(a, 0), _arg(a, 1), _arg(a, 2), _arg(a, 3)
    return Saved(amount, "SAVING_THROW_REFLEX", _dc_label(dc), "half")


@builtin("ChangedElementalDamage")
def _changed(run, a):
    return _arg(a, 1, U("damage type"))


@builtin("ChangedSaveType")
def _changed_save(run, a):
    return Sym("SAVING_THROW_TYPE_ELEMENT")


@builtin(*RACIAL)
def _racial(run, a):
    o = _arg(a, 0)
    return RacialOf(o if isinstance(o, Obj) else Obj("unknown"))


for _fn in FRIENDLY:
    def _friendly(run, a):
        o = _arg(a, 0)
        if isinstance(o, Obj) and o.kind == "caster":
            return 1
        if run.world == "self" and isinstance(o, Obj) and o.kind == "target":
            return 1
        return Atom(("target is an ally",))
    BUILTINS[_fn] = _friendly

for _fn in HOSTILE:
    def _hostile(run, a):
        o = _arg(a, 0)
        if isinstance(o, Obj) and o.kind == "caster":
            return 0
        return Atom(("target is an enemy",))
    BUILTINS[_fn] = _hostile


@builtin("spellsIsTarget")
def _is_target(run, a):
    o, kind = _arg(a, 0), _arg(a, 1)
    name = kind.name if isinstance(kind, Sym) else ""
    if isinstance(o, Obj) and o.kind == "caster":
        return int("ALLALLIES" in name or name.endswith("_ALL"))
    if "HOSTILE" in name:
        return Atom(("target is an enemy",))
    if "ALLIES" in name:
        return Atom(("target is an ally",))
    return Atom(("target filter", name))


@builtin("PRCGetRandomDelay", "GetRandomDelay", "PRCGetSpellEffectDelay")
def _delay(run, a):
    return 0.0


@builtin("EffectLinkEffects")
def _link(run, a):
    prims = []
    for v in a[:2]:
        if isinstance(v, Eff):
            prims.extend(v.prims)
        else:
            prims.append(dict(k="unknown effect", name=_why(v)))
    return Eff(prims)


for _fn in WRAP:
    def _wrap(run, a):
        v = _arg(a, 0)
        return v if isinstance(v, Eff) else Eff([dict(k="unknown effect", name=_why(v))])
    BUILTINS[_fn] = _wrap

for _fn in VISUAL:
    BUILTINS[_fn] = lambda run, a: Eff([dict(k="visual")])


@builtin("VersusRacialTypeEffect", "VersusAlignmentEffect", "VersusTrapEffect")
def _versus(run, a):
    v = _arg(a, 0)
    prims = v.prims if isinstance(v, Eff) else ()
    return Eff([dict(p, versus=True) if p["k"] != "visual" else p for p in prims])


def _amount(v):
    return v


@builtin("EffectDamage")
def _damage(run, a):
    return Eff([dict(k="damage", amount=_arg(a, 0), type=_arg(a, 1, Sym("DAMAGE_TYPE_MAGICAL")))])


@builtin("PRCEffectDamage")
def _prc_damage(run, a):
    return Eff([dict(k="damage", amount=_arg(a, 1), type=_arg(a, 2, Sym("DAMAGE_TYPE_MAGICAL")))])


@builtin("EffectHeal")
def _heal(run, a):
    return Eff([dict(k="heal", amount=_arg(a, 0))])


@builtin("PRCEffectHeal")
def _prc_heal(run, a):
    return Eff([dict(k="heal", amount=_arg(a, 0))])


def _mod(stat, sign, value_index, btype_index=None, which_index=None, desc_index=None):
    def fn(run, a):
        prim = dict(k="mod", stat=stat, sign=sign, value=_arg(a, value_index))
        if btype_index is not None:
            prim["btype"] = _arg(a, btype_index)
        if which_index is not None:
            prim["which"] = _arg(a, which_index, Sym("SAVING_THROW_ALL"))
        if desc_index is not None:
            prim["descriptor"] = _arg(a, desc_index, Sym("SAVING_THROW_TYPE_ALL"))
        return Eff([prim])
    return fn


BUILTINS["EffectACIncrease"] = _mod("ac", 1, 0, 1)
BUILTINS["EffectACDecrease"] = _mod("ac", -1, 0, 1)
BUILTINS["EffectAttackIncrease"] = _mod("accuracy", 1, 0, 1)
BUILTINS["EffectAttackDecrease"] = _mod("accuracy", -1, 0, 1)
BUILTINS["EffectSavingThrowIncrease"] = _mod("save", 1, 1, None, 0, 2)
BUILTINS["EffectSavingThrowDecrease"] = _mod("save", -1, 1, None, 0, 2)
BUILTINS["EffectDamageIncrease"] = _mod("bonus", 1, 0, 1)
BUILTINS["EffectDamageDecrease"] = _mod("bonus", -1, 0, 1)


@builtin("EffectDazed")
def _dazed(run, a):
    """EffectDazed(): no actions, no AC change (nwscript EffectDazed), the
    engine's "dazed" modifier (abilities.DAZED); emit.mod_effects writes it."""
    return Eff([dict(k="mod", stat="dazed", sign=1, value=1)])


@builtin("EffectConcealment")
def _concealment(run, a):
    """EffectConcealment(nPercentage, nMissType=MISS_CHANCE_TYPE_NORMAL): a
    miss chance on the holder (prc_inc_effect.nss:414-418), the engine's
    "concealment" modifier (abilities.CONCEALMENT_MOD). A miss type other
    than normal (vs ranged or vs melee) is kept for emit.mod_effects to refuse."""
    prim = dict(k="mod", stat="concealment", sign=1, value=_arg(a, 0))
    kind = _arg(a, 1)
    if kind is not None and not (kind == 0 or (isinstance(kind, Sym) and kind.name == "MISS_CHANCE_TYPE_NORMAL")):
        prim["miss_type"] = kind
    return Eff([prim])


def _skill_mod(sign):
    """EffectSkillIncrease/Decrease(nSkill, nValue): emit.mod_effects maps the
    skill (a skills.2da row or SKILL_* constant) to an engine skill."""
    def fn(run, a):
        return Eff([dict(k="mod", stat="skill", sign=sign, value=_arg(a, 1), which=_arg(a, 0))])
    return fn


BUILTINS["EffectSkillIncrease"] = _skill_mod(1)
BUILTINS["EffectSkillDecrease"] = _skill_mod(-1)
def _ability(sign):
    # nwscript.nss EffectAbilityIncrease(nAbility, nModifyBy): one score's
    # ability modifier (abilities.py ABILITIES); emit.mod_effects maps it.
    def fn(run, a):
        return Eff([dict(k="mod", stat="ability", sign=sign, value=_arg(a, 1), which=_arg(a, 0))])
    return fn


BUILTINS["EffectAbilityIncrease"] = _ability(1)
BUILTINS["EffectAbilityDecrease"] = _ability(-1)


@builtin(*APPLY)
def _apply(run, a):
    dtype, eff, obj, dur = _arg(a, 0), _arg(a, 1), _arg(a, 2), _arg(a, 3, 0.0)
    run.apply(dtype, eff, obj, dur)
    return 0


@builtin("ApplyEffectAtLocation")
def _apply_loc(run, a):
    dtype, eff, loc, dur = _arg(a, 0), _arg(a, 1), _arg(a, 2), _arg(a, 3, 0.0)
    run.apply(dtype, eff, ("location", loc), dur)
    return 0


@builtin("ApplyTouchAttackDamage")
def _touch_damage(run, a):
    caster, target, roll, amount, kind = (_arg(a, i) for i in range(5))
    extra = ()
    if isinstance(roll, Gate):
        extra = ((roll.label(), True),)
    run.apply(Sym("DURATION_TYPE_INSTANT"),
              Eff([dict(k="damage", amount=amount, type=kind)]), target, 0.0, extra)
    return 0


@builtin("PRCMaximizeOrEmpower")
def _max_or_emp(run, a):
    sides, count, meta, bonus = _arg(a, 0), _arg(a, 1), _arg(a, 2), _arg(a, 3, 0)
    s, n, b = _int(sides), _int(count), _int(bonus)
    if s is None or n is None or b is None:
        return U("PRCMaximizeOrEmpower arguments")
    return Dice([(n, s)], b)


@builtin("ApplyAbilityDamage")
def _ability_damage(run, a):
    run.apply(_arg(a, 3), Eff([dict(k="other", name="ApplyAbilityDamage")]), _arg(a, 0), 0.0)
    return 0


@builtin("CreateObject")
def _create(run, a):
    return Obj("created")


@builtin("GetPCSkin", "GetArea", "GetModule", "GetAreaOfEffectObject", "GetFirstEffect",
         "GetNextEffect", "GetObjectByTag", "GetAssociate", "GetFirstItemProperty",
         "GetNextItemProperty")
def _opaque(run, a):
    return Obj("none")


@builtin("IntToString", "FloatToString", "GetName", "GetStringByStrRef", "ObjectToString")
def _string(run, a):
    return ""


@builtin("GetAreaOfEffectTag")
def _aoe_tag(run, a):
    return ""


@builtin("Get2DACache", "Get2DAString")
def _twoda(run, a):
    """2DA reads come from the vendored 2das/ folder; "****" reads as ""."""
    name, column, row = _arg(a, 0), _arg(a, 1), _arg(a, 2)
    if not (isinstance(name, str) and isinstance(column, str) and isinstance(row, int)):
        return U("2da lookup")
    table = sources.twoda_table(name)
    if table is None:
        return U("2da lookup " + name)
    rec = table.get(row)
    if rec is None:
        return ""
    for k, v in rec.items():
        if k.casefold() == column.casefold():
            return "" if sources.blank(v) else v
    return ""


@builtin("StringToInt")
def _s2i(run, a):
    s = _arg(a, 0)
    if isinstance(s, str) and re.fullmatch(r"-?\d+", s.strip() or "x"):
        return int(s)
    return U("StringToInt")


@builtin("GetStringLeft", "GetStringRight", "GetSubString", "GetStringLowerCase",
         "GetStringUpperCase")
def _substr(run, a):
    return U("string operation")


@builtin("AddItemProperty", "IPSafeAddItemProperty")
def _add_ip(run, a):
    """Item properties (weapon or armour enchantments) have no engine form."""
    for v in (_arg(a, 0), _arg(a, 1)):
        if isinstance(v, Eff):
            for p in v.prims:
                if p["k"] == "other":
                    run.notes.add("needs primitive: " + p["name"])
    return 0


@builtin("ExecuteScript")
def _execute(run, a):
    run.notes.add("source: effect in another script")
    return 0


def execute(path, level, spell_id, world, label_ids, area_locals=None):
    run = Run(path, level, spell_id, world, label_ids, area_locals)
    run.main()
    return run
