"""Symbolic walk of one PRC8 maneuver script, producing engine effects.

The walk follows a single path through the script. Values are concrete
where the sheet's parameters make them so (initiator level, ability
modifiers, weapon) and symbolic where they are dice. Anything that depends
on state the engine cannot see (the target's alignment, hit points, size,
an attack roll as a number, a flag another script reads) becomes an
``Unknown`` carrying the reason. Using an Unknown to decide a branch, as
damage or as an effect raises ``Unsupported`` with that reason, so every
refusal names its idiom.

Idiom mappings (code, not per-entry rules) live in EFFECTS and in the
handlers below. The tables are documented in migration/IMPORT_prc8_tob.md.
"""

from dataclasses import dataclass, field
import math

try:
    from .. import _skill_ids as skill_ids
except ImportError:
    import _skill_ids as skill_ids


class Unsupported(ValueError):
    """A script idiom with no engine mapping. ``category`` groups the
    reason in the gap table; ``detail`` names the exact call or flag."""

    def __init__(self, category, detail=""):
        self.category = category
        self.detail = detail
        super().__init__(category + (f" ({detail})" if detail else ""))


# ---------------------------------------------------------------- values

@dataclass(frozen=True)
class Dice:
    n: int
    s: int
    k: int = 0

    def text(self):
        return f"{self.n}d{self.s}" + (f"{self.k:+d}" if self.k else "")


@dataclass(frozen=True)
class Unknown:
    category: str
    detail: str = ""

    def fail(self):
        raise Unsupported(self.category, self.detail)


@dataclass(frozen=True)
class Const:
    name: str


@dataclass(frozen=True)
class Obj:
    kind: str           # self, target, item:<slot>, invalid, area
    area: object = None


@dataclass(frozen=True)
class Area:
    shape: str
    feet: int
    center: str         # self or other


@dataclass(frozen=True)
class Location:
    of: str


@dataclass(frozen=True)
class Feet:
    feet: float


@dataclass(frozen=True)
class Saved:
    """Damage already passed through PRCGetReflexAdjustedDamage."""
    dice: object
    save: str
    dc: int


@dataclass(frozen=True)
class Marker:
    kind: str           # hit, savefail, savepass
    save: str = ""
    dc: int = 0
    who: object = None
    hit: bool = False   # a save that only happens when the attack hit


@dataclass
class Effects:
    atoms: list = field(default_factory=list)


class Move:
    pass


@dataclass
class Item:
    slot: str


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Break(Exception):
    pass


class Continue(Exception):
    pass


SELF, TARGET, INVALID = Obj("self"), Obj("target"), Obj("invalid")
SAVES = {"SAVING_THROW_FORT": "fort", "SAVING_THROW_REFLEX": "ref", "SAVING_THROW_WILL": "will"}
ABILITIES = {"ABILITY_STRENGTH": "str", "ABILITY_DEXTERITY": "dex", "ABILITY_CONSTITUTION": "con",
             "ABILITY_INTELLIGENCE": "int", "ABILITY_WISDOM": "wis", "ABILITY_CHARISMA": "cha"}
# DAMAGE_TYPE_* to engine damage kinds. Weapon types become one physical packet.
DAMAGE_KINDS = {
    "DAMAGE_TYPE_FIRE": "fire", "DAMAGE_TYPE_COLD": "cold", "DAMAGE_TYPE_ACID": "acid",
    "DAMAGE_TYPE_ELECTRICAL": "electricity", "DAMAGE_TYPE_SONIC": "sonic",
    "DAMAGE_TYPE_DIVINE": "divine", "DAMAGE_TYPE_MAGICAL": "magical",
    "DAMAGE_TYPE_NEGATIVE": "negative energy", "DAMAGE_TYPE_POSITIVE": "positive energy",
    "DAMAGE_TYPE_SLASHING": "physical", "DAMAGE_TYPE_PIERCING": "physical",
    "DAMAGE_TYPE_BLUDGEONING": "physical", "WEAPON": "physical",
}
# NWScript RADIUS_SIZE_* constants are metres on the game's 5 ft = 1.67 m grid.
RADIUS_FEET = {"RADIUS_SIZE_SMALL": 5, "RADIUS_SIZE_MEDIUM": 10, "RADIUS_SIZE_LARGE": 15,
               "RADIUS_SIZE_HUGE": 20, "RADIUS_SIZE_GARGANTUAN": 25, "RADIUS_SIZE_COLOSSAL": 30}
# SHAPE_SPELLCONE always starts at the caster; its location only aims it.
SHAPES = {"SHAPE_SPHERE": "sphere", "SHAPE_SPELLCONE": "cone", "SHAPE_SPELLCYLINDER": "sphere"}

# Calls with no game consequence the engine models: messages, visuals, events
# for other scripts' AI, debugging, the PRC caster bookkeeping.
NO_OP = {
    "DoDebug", "FloatingTextStringOnCreature", "FloatingTextStrRefOnCreature", "SignalEvent",
    "SendMessageToPC", "PlaySound", "DeleteLocalInt", "DeleteLocalObject", "DeleteLocalFloat",
    "DeleteLocalString", "ClearAllActions", "TakeSwiftAction", "SetLocalFloat",
    "DrawLineFromVectorToVector", "PlayVoiceChat", "PRCSignalSpellEvent", "SpeakString", "ActionPlayAnimation",
    "PlayAnimation", "DeletePersistantLocalInt", "SetCommandable",
}
# Pure helpers whose value only feeds messages or other no-ops.
PURE = {"IntToString", "FloatToString", "GetName", "DebugObject2Str", "GetStringByStrRef",
        "PRCGetSpellId", "GetSpellId", "EventSpellCastAt", "GetArea", "GetPosition",
        "GetPositionFromLocation", "ObjectToString", "GetTag", "GetResRef"}

# Effect constructors with an engine mapping. Each returns a list of
# (stat, value) modifier atoms, or a typed atom handled at application.
GAP_EFFECTS = {
    "EffectMovementSpeedIncrease": "speed modifier", "EffectMovementSpeedDecrease": "speed modifier",
    "EffectImmunity": "immunity grant", "EffectSpellImmunity": "immunity grant",
    "EffectDamageImmunityIncrease": "energy immunity grant",
    "EffectDamageResistance": "energy resistance grant", "EffectDamageReduction": "damage reduction grant",
    "EffectTemporaryHitpoints": "temporary hit points", "EffectKnockdown": "knock prone",
    "EffectParalyze": "paralysis", "EffectShaken": "condition shaken", "EffectDazzle": "condition dazzled",
    "EffectFrightened": "condition frightened", "EffectBlindness": "condition blinded",
    "EffectSlow": "condition slowed", "EffectEntangle": "condition entangled",
    "EffectDeaf": "condition deafened", "EffectConfused": "condition confused",
    "EffectSilence": "condition silenced", "EffectCutsceneParalyze": "paralysis",
    "EffectFatigue": "condition fatigued", "EffectExhausted": "condition exhausted",
    "EffectNauseated": "condition nauseated", "EffectSickened": "condition sickened",
    "EffectHaste": "haste", "EffectTimeStop": "time stop", "EffectEthereal": "ethereal state",
    "EffectSummonCreature": "summon", "EffectAreaOfEffect": "persistent area-of-effect script",
    "EffectDeath": "instant death", "EffectSanctuary": "sanctuary", "EffectEtherealness": "ethereal state",
    "EffectUltravision": "vision grant", "EffectSeeInvisible": "vision grant",
    "EffectTrueSeeing": "vision grant", "EffectRegenerate": "regeneration",
    "EffectBonusFeat": "feat grant", "EffectModifyAttacks": "extra attacks per round",
    "EffectSpellResistanceIncrease": "spell resistance modifier", "EffectPetrify": "petrification",
    "EffectNegativeLevel": "negative levels", "EffectCharmed": "condition charmed",
    "EffectDominated": "condition dominated", "EffectSleep": "condition asleep",
    "EffectDisease": "disease", "EffectPoison": "poison", "EffectAttackIncreaseVsAlignment": "conditional effect",
    "EffectConcealmentVs": "conditional effect", "EffectMissChance": "miss chance on own attacks",
    "EffectPolymorph": "polymorph", "EffectDispelMagicAll": "dispel", "EffectHitPointChangeWhenDying": "dying rules",
}


def _int(v, what="value"):
    if isinstance(v, Unknown):
        v.fail()
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return int(v)
    raise Unsupported("source: non-numeric " + what, type(v).__name__)


class Interpreter:
    def __init__(self, program, params, includes=None, personal=False):
        self.program = program
        # A personal-range maneuver (spells.2da Range "P") targets its
        # initiator: PRCGetSpellTargetObject() is the initiator.
        self.personal = personal
        self.params = params
        self.includes = includes or {}
        self.includes = self.includes  # name -> parsed include function
        self.flags = {}             # local ints this script sets
        self.read = set()           # local ints this script reads back
        self.out = []               # engine effects at top level
        self.context = []           # stack of (kind, payload)
        self.depth = 0
        self.notes = []

    # -------------------------------------------------------- entry points
    def run(self):
        main = self.program["functions"].get("main")
        if main is None:
            raise Unsupported("source: script has no main")
        self.call_user("main", main, [])
        for name in self.flags:
            if name not in self.read:
                raise Unsupported("source: flag read by another script", name)
        return self.out

    def call_user(self, name, fn, args):
        self.depth += 1
        if self.depth > 12:
            raise Unsupported("source: recursive repeat", name)
        env = {}
        for k, (ptype, pname, default) in enumerate(fn["params"]):
            if k < len(args):
                env[pname] = args[k]
            elif default is not None:
                env[pname] = self.expr(default, [{}])
            else:
                env[pname] = Unknown("source: missing argument", pname)
        scopes = [env]
        try:
            self.stmt(fn["body"], scopes)
        except Return as r:
            self.depth -= 1
            return r.value
        self.depth -= 1
        return None

    # ---------------------------------------------------------- statements
    def stmt(self, s, scopes):
        kind = s[0]
        if kind == "block":
            scopes.append({})
            try:
                for x in s[1]:
                    self.stmt(x, scopes)
            finally:
                scopes.pop()
        elif kind == "decl":
            for name, init in s[2]:
                if init is not None:
                    value = self.expr(init, scopes)
                elif s[1] in ("int",):
                    value = 0
                elif s[1] == "float":
                    value = 0.0
                elif s[1] == "effect":
                    value = Effects()
                elif s[1] == "string":
                    value = ""
                elif s[1].startswith("struct"):
                    value = Move()
                else:
                    value = INVALID
                scopes[-1][name] = value
        elif kind == "expr":
            self.expr(s[1], scopes, statement=True)
        elif kind == "if":
            self.branch(s, scopes)
        elif kind == "while":
            self.loop_while(s, scopes)
        elif kind == "for":
            self.loop_for(s, scopes)
        elif kind == "do":
            raise Unsupported("source: loop", "do-while")
        elif kind == "switch":
            self.switch(s, scopes)
        elif kind == "return":
            raise Return(None if s[1] is None else self.expr(s[1], scopes))
        elif kind == "break":
            raise Break()
        elif kind == "continue":
            raise Continue()

    def switch(self, s, scopes):
        subject = self.expr(s[1], scopes)
        matched = False
        try:
            for label, body in s[2]:
                if not matched:
                    if label is None:
                        matched = True
                    else:
                        matched = self.equal(subject, self.expr(label, scopes)) is True
                if matched:
                    for x in body:
                        self.stmt(x, scopes)
        except Break:
            pass

    def branch(self, s, scopes):
        _, cond, then, other = s
        value = self.expr(cond, scopes)
        if isinstance(value, Marker):
            if value.kind == "savepass":
                then, other = other, then
                value = Marker("savefail", value.save, value.dc, value.who, value.hit)
            # The true branch runs in the marker's context; the false branch
            # (a miss, or a successful save) must have no effect.
            if then is not None:
                if value.hit:
                    self.context.append(["hit", Marker("hit")])
                self.context.append([value.kind, value])
                try:
                    self.stmt(then, scopes)
                finally:
                    self.context.pop()
                    if value.hit:
                        self.context.pop()
            if other is not None:
                self.context.append(["discard", False])
                try:
                    self.stmt(other, scopes)
                finally:
                    sink = self.context.pop()
                if sink[1]:
                    raise Unsupported(
                        "needs primitive: effect on a miss" if value.kind == "hit"
                        else "needs primitive: effect on a successful save")
            return
        if self.truth(value):
            self.stmt(then, scopes)
        elif other is not None:
            self.stmt(other, scopes)

    def loop_while(self, s, scopes):
        _, cond, body = s
        value = self.expr(cond, scopes)
        if isinstance(value, Obj) and value.kind == "area":
            self.context.append(["area", value.area])
            try:
                self.stmt(body, scopes)
            except (Break, AreaDone):
                pass
            finally:
                self.context.pop()
            return
        if isinstance(value, Obj) and value.kind == "invalid" or value in (0, False):
            return
        raise Unsupported("source: loop", "while over runtime state")

    def loop_for(self, s, scopes):
        _, init, cond, step, body = s
        scopes.append({})
        try:
            if init is not None:
                self.stmt(init, scopes)
            for _ in range(41):
                if cond is not None and not self.truth(self.expr(cond, scopes)):
                    return
                try:
                    self.stmt(body, scopes)
                except Continue:
                    pass
                except Break:
                    return
                if step is not None:
                    self.expr(step, scopes)
            raise Unsupported("source: loop", "more than 40 iterations")
        finally:
            scopes.pop()

    # ---------------------------------------------------------- expressions
    def lookup(self, name, scopes):
        for scope in reversed(scopes):
            if name in scope:
                return scope[name]
        if name == "OBJECT_SELF":
            return SELF
        if name == "OBJECT_INVALID":
            return INVALID
        if name == "TRUE":
            return 1
        if name == "FALSE":
            return 0
        if name in ("DEBUG",):
            return 0
        if name in RADIUS_FEET:
            return Feet(RADIUS_FEET[name])
        if name in self.program["constants"]:
            return self.expr(self.program["constants"][name], [{}])
        return Const(name)

    def assign(self, target, value, scopes):
        if target[0] == "name":
            for scope in reversed(scopes):
                if target[1] in scope:
                    scope[target[1]] = value
                    return
            scopes[-1][target[1]] = value
            return
        if target[0] == "member":
            return
        raise Unsupported("source: assignment", str(target[0]))

    def expr(self, e, scopes, statement=False):
        kind = e[0]
        if kind == "num":
            return e[1]
        if kind == "str":
            return e[1]
        if kind == "name":
            return self.lookup(e[1], scopes)
        if kind == "vec":
            return Unknown("source: vector")
        if kind == "member":
            base = self.expr(e[1], scopes)
            if isinstance(base, Move):
                if e[2] == "bCanManeuver":
                    return 1
                if e[2] == "nInitiatorLevel":
                    return self.param("initiator_level")
                return Const("move." + e[2])
            return Unknown("source: struct field", e[2])
        if kind == "cond":
            return self.expr(e[2] if self.truth(self.expr(e[1], scopes)) else e[3], scopes)
        if kind == "assign":
            op, target, value = e[1], e[2], self.expr(e[3], scopes)
            if op != "=":
                value = self.arith(op[:-1], self.expr(target, scopes), value)
            if isinstance(value, Obj) and value.kind == "area" and target[0] == "name":
                current = self.lookup(target[1], scopes)
                if isinstance(current, Obj) and current.kind == "area" and self.in_area():
                    # MyNextObjectInShape: the loop body ran once for the area.
                    raise AreaDone()
            self.assign(target, value, scopes)
            return value
        if kind == "post" or (kind == "unary" and e[1] in ("++", "--")):
            target = e[2]
            old = self.expr(target, scopes)
            self.assign(target, self.arith("+" if e[1] == "++" else "-", old, 1), scopes)
            return old
        if kind == "unary":
            v = self.expr(e[2], scopes)
            if e[1] == "!":
                if isinstance(v, Marker):
                    if v.hit:
                        raise Unsupported("source: compound save condition")
                    if v.kind == "savefail":
                        return Marker("savepass", v.save, v.dc, v.who)
                    if v.kind == "savepass":
                        return Marker("savefail", v.save, v.dc, v.who)
                    raise Unsupported("needs primitive: effect on a miss")
                return int(not self.truth(v))
            if e[1] == "-":
                return self.arith("-", 0, v)
            if e[1] == "+":
                return v
            return Unknown("source: bitwise operator")
        if kind == "bin":
            op = e[1]
            if op == "&&":
                # A save gated by plain conditions ("not the initiator and
                # fails the save") keeps the save as the branch's marker.
                a = self.expr(e[2], scopes)
                if not isinstance(a, Marker) and not self.truth(a):
                    return 0
                b = self.expr(e[3], scopes)
                if isinstance(a, Marker) and isinstance(b, Marker):
                    if a.kind == "hit" and b.kind != "hit" and not b.hit:
                        return Marker(b.kind, b.save, b.dc, b.who, hit=True)
                    raise Unsupported("source: compound save condition")
                if isinstance(a, Marker):
                    return a if self.truth(b) else 0
                if isinstance(b, Marker):
                    return b
                return int(self.truth(b))
            if op == "||":
                a = self.expr(e[2], scopes)
                if isinstance(a, Marker):
                    raise Unsupported("source: compound save condition")
                if self.truth(a):
                    return 1
                return int(self.truth(self.expr(e[3], scopes)))
            a, b = self.expr(e[2], scopes), self.expr(e[3], scopes)
            if op in ("==", "!="):
                eq = self.equal(a, b)
                if isinstance(eq, Unknown):
                    return eq
                return int(eq if op == "==" else not eq)
            if op in ("<", ">", "<=", ">="):
                return self.compare(op, a, b)
            if op in ("|", "&", "^", "<<", ">>", ">>>"):
                if isinstance(a, int) and isinstance(b, int):
                    return {"|": a | b, "&": a & b, "^": a ^ b, "<<": a << b, ">>": a >> b,
                            ">>>": a >> b}[op]
                if op == "|" and isinstance(a, Const) and isinstance(b, Const):
                    return Const(a.name + "|" + b.name)
                return Unknown("source: bitwise operator")
            return self.arith(op, a, b)
        if kind == "call":
            return self.call(e[1], e[2], scopes, statement)
        raise Unsupported("source: expression", kind)

    def in_area(self):
        return any(k == "area" for k, _ in self.context)

    def truth(self, v):
        if isinstance(v, Unknown):
            v.fail()
        if isinstance(v, Marker):
            raise Unsupported("source: compound save condition")
        if isinstance(v, (int, float)):
            return bool(v)
        if isinstance(v, str):
            return bool(v)
        if isinstance(v, Obj):
            return v.kind != "invalid"
        if isinstance(v, (Dice, Saved)):
            return True
        raise Unsupported("source: condition on " + type(v).__name__)

    def equal(self, a, b):
        for v in (a, b):
            if isinstance(v, Unknown):
                return v
        if isinstance(a, Obj) and isinstance(b, Obj):
            if "area" in (a.kind, b.kind) and a.kind != b.kind:
                if "self" in (a.kind, b.kind):
                    # An area loop compares its member with the initiator:
                    # the enemy-area idiom excludes the initiator.
                    return False
                if "target" in (a.kind, b.kind):
                    return Unknown("needs primitive: area effect that excludes the primary target")
            return a == b
        if isinstance(a, Const) or isinstance(b, Const):
            if isinstance(a, Const) and isinstance(b, Const):
                return a.name == b.name
            return Unknown("source: compares an engine constant", getattr(a, "name", getattr(b, "name", "")))
        if isinstance(a, (int, float, str)) and isinstance(b, (int, float, str)):
            return a == b
        return Unknown("source: comparison", f"{type(a).__name__} {type(b).__name__}")

    def compare(self, op, a, b):
        for v in (a, b):
            if isinstance(v, Unknown):
                return v
        if isinstance(a, (Dice, Saved)) and b == 0 and op in (">", ">="):
            return 1      # dice are at least their count; saved damage is resolved by the engine
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return int({"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op])
        return Unknown("source: comparison", f"{type(a).__name__} {op} {type(b).__name__}")

    def arith(self, op, a, b):
        for v in (a, b):
            if isinstance(v, Unknown):
                return v
        if isinstance(a, Feet) and isinstance(b, (int, float)):
            return Unknown("source: arithmetic on a distance")
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                if b == 0:
                    return Unknown("source: division by zero")
                if isinstance(a, int) and isinstance(b, int):
                    return int(a / b)
                return a / b
            if op == "%":
                return int(math.fmod(a, b)) if b else Unknown("source: division by zero")
        if op in ("+", "-") and isinstance(a, Dice) and isinstance(b, int):
            return Dice(a.n, a.s, a.k + (b if op == "+" else -b))
        if op == "+" and isinstance(b, Dice) and isinstance(a, int):
            return Dice(b.n, b.s, b.k + a)
        if op == "+" and isinstance(a, Dice) and isinstance(b, Dice):
            if a.s == b.s:
                return Dice(a.n + b.n, a.s, a.k + b.k)
            return Unknown("source: mixed dice pool", f"{a.text()} + {b.text()}")
        if op == "+" and isinstance(a, str) and isinstance(b, str):
            return a + b
        if isinstance(a, str) or isinstance(b, str):
            return ""
        return Unknown("source: arithmetic", f"{type(a).__name__} {op} {type(b).__name__}")

    def param(self, name):
        if name not in self.params:
            raise ValueError("missing maneuver parameter " + name)
        return self.params[name]

    # ---------------------------------------------------------------- calls
    def call(self, name, raw_args, scopes, statement):
        fns = self.program["functions"]
        if name == "DelayCommand":
            delay = self.expr(raw_args[0], scopes)
            inner = raw_args[1]
            if inner[0] != "call":
                raise Unsupported("source: delayed expression")
            if inner[1] in NO_OP or inner[1] in ("RemoveEventScript", "RestoreBaseAttackBonus"):
                return None
            if isinstance(delay, (int, float)) and 0 <= delay < 6.0:
                # Within one six-second round a delay only staggers the
                # animation: the call happens as part of the same action.
                return self.expr(inner, scopes, statement=True)
            if inner[1] == "AssignCommand":
                return None
            raise Unsupported("source: delayed call", inner[1])
        if name == "AssignCommand":
            action = raw_args[1]
            if action[0] == "call" and action[1] in ("ClearAllActions",):
                return None
            if action[0] == "call" and action[1] in ("ActionAttack", "ActionMoveAwayFromObject",
                                                      "ActionMoveToObject", "JumpToLocation",
                                                      "ActionJumpToLocation", "ActionMoveToLocation"):
                raise Unsupported("needs primitive: forced action", action[1])
            raise Unsupported("source: assigned action", action[1] if action[0] == "call" else "")
        if name in fns:
            args = [self.expr(a, scopes) for a in raw_args]
            return self.call_user(name, fns[name], args)
        args = [self.expr(a, scopes) for a in raw_args]
        if name in self.NAMED:
            if statement:
                raise Unsupported(self.NAMED[name], name)
            return Unknown(self.NAMED[name], name)
        handler = getattr(self, "fn_" + name, None)
        if handler is not None:
            return handler(args)
        if name in self.includes:
            # A helper from the vendored PRC includes, walked like the script.
            return self.call_user(name, self.includes[name], args)
        if name.startswith("Effect"):
            return Effects([dict(name=name, args=args)])
        if name in NO_OP:
            return None
        if name in PURE:
            return ""
        if statement:
            raise Unsupported("source: calls " + name)
        return Unknown("source: calls " + name)

    # Conditions on the initiator's optional extras: the converted maneuver
    # is the base maneuver, so feats, PRC switches, other boosts' flags and
    # Blade Meditation default to absent unless the sheet says otherwise.
    def fn_PreManeuverCastCode(self, a):
        return 1

    def fn_EvaluateManeuver(self, a):
        return Move()

    def fn_GetPRCSwitch(self, a):
        return 0

    def fn_GetHasFeat(self, a):
        return 0

    def fn_HasBladeMeditationForDiscipline(self, a):
        return int(bool(self.params.get("blade_meditation", False)))

    def fn_GetDisciplineByManeuver(self, a):
        return Const("DISCIPLINE_OF_THIS_MANEUVER")

    def fn_GetHasDefensiveStance(self, a):
        return 0

    def fn_GetLocalInt(self, a):
        obj, key = a[0], a[1]
        if key == "PRCCombat_StruckByAttack":
            if obj == TARGET:
                return Marker("hit")
            return Unknown("needs primitive: reaction to being struck")
        if isinstance(key, str) and key in self.flags:
            self.read.add(key)
            return self.flags[key]
        return 0

    # Flags prc_inc_combat reads inside PerformAttack itself.
    COMBAT_FLAGS = {"MoveIgnoreDR": "needs primitive: rider that ignores damage reduction"}

    def fn_SetLocalInt(self, a):
        obj, key, value = a
        if not isinstance(key, str):
            raise Unsupported("source: computed flag name")
        if key in self.COMBAT_FLAGS:
            raise Unsupported(self.COMBAT_FLAGS[key], key)
        self.flags[key] = value
        return None

    def fn_SetLocalObject(self, a):
        raise Unsupported("source: flag read by another script", str(a[1]))

    def fn_SetPersistantLocalInt(self, a):
        raise Unsupported("source: flag read by another script", str(a[1]))

    def fn_GetInitiatorLevel(self, a):
        return self.param("initiator_level") if a and a[0] == SELF else Unknown(
            "needs primitive: another creature's initiator level")

    def fn_GetAbilityModifier(self, a):
        ability = a[0].name if isinstance(a[0], Const) else None
        who = a[1] if len(a) > 1 else SELF
        if ability not in ABILITIES:
            return Unknown("source: ability", str(a[0]))
        if who != SELF:
            return Unknown("needs primitive: opponent ability modifier")
        return self.param("abilities")[ABILITIES[ability]]

    def fn_GetItemInSlot(self, a):
        slot = a[0].name if isinstance(a[0], Const) else "?"
        if len(a) > 1 and a[1] != SELF:
            return Unknown("needs primitive: opponent's equipment")
        return Obj("item:" + slot)

    def fn_IPGetTargetedOrEquippedMeleeWeapon(self, a):
        return Obj("item:INVENTORY_SLOT_RIGHTHAND")

    def fn_GetIsObjectValid(self, a):
        o = a[0]
        if isinstance(o, Obj):
            if o.kind == "item:INVENTORY_SLOT_RIGHTHAND":
                return 1     # the sheet's weapon profile is the main-hand weapon
            if o.kind.startswith("item:"):
                return Unknown("needs sheet field: off-hand or other equipped item", o.kind[5:])
            if o.kind == "area":
                return o
            return int(o.kind != "invalid")
        return Unknown("source: validity of " + type(o).__name__)

    def fn_IPGetIsMeleeWeapon(self, a):
        o = a[0]
        if isinstance(o, Obj) and o.kind == "item:INVENTORY_SLOT_RIGHTHAND":
            return 1
        return Unknown("needs sheet field: off-hand or other equipped item")

    def fn_GetWeaponDamageType(self, a):
        return Const("WEAPON")

    def fn_RoundsToSeconds(self, a):
        return self.arith("*", a[0], 6.0)

    def fn_TurnsToSeconds(self, a):
        return self.arith("*", a[0], 60.0)

    def fn_FeetToMeters(self, a):
        if isinstance(a[0], (int, float)):
            return Feet(a[0])
        return Unknown("source: computed distance")

    def fn_IntToFloat(self, a):
        return float(a[0]) if isinstance(a[0], (int, float)) else a[0]

    def fn_FloatToInt(self, a):
        return int(a[0]) if isinstance(a[0], (int, float)) else a[0]

    def fn_PRCMin(self, a):
        return self.minmax(min, a)

    def fn_PRCMax(self, a):
        return self.minmax(max, a)

    fn_min = fn_PRCMin
    fn_max = fn_PRCMax

    def minmax(self, f, a):
        if all(isinstance(x, (int, float)) for x in a):
            return f(a)
        return Unknown("source: min or max of dice")

    def fn_GetLocation(self, a):
        o = a[0]
        if o == SELF:
            return Location("self")
        if o == TARGET:
            return Location("other")
        return Unknown("source: location of " + str(getattr(o, "kind", o)))

    def fn_PRCGetSpellTargetObject(self, a):
        return SELF if self.personal else TARGET

    fn_GetSpellTargetObject = fn_PRCGetSpellTargetObject

    def fn_PRCGetSpellTargetLocation(self, a):
        return Location("self" if self.personal else "other")

    def dice(self, sides, a):
        n = a[0] if a else 1
        if not isinstance(n, int) or n < 1:
            return Unknown("source: computed dice count")
        return Dice(n, sides)

    def fn_d2(self, a): return self.dice(2, a)
    def fn_d3(self, a): return self.dice(3, a)
    def fn_d4(self, a): return self.dice(4, a)
    def fn_d6(self, a): return self.dice(6, a)
    def fn_d8(self, a): return self.dice(8, a)
    def fn_d10(self, a): return self.dice(10, a)
    def fn_d12(self, a): return self.dice(12, a)
    def fn_d20(self, a): return self.dice(20, a)
    def fn_d100(self, a): return self.dice(100, a)

    def shape(self, a):
        shape = a[0].name if isinstance(a[0], Const) else None
        size, loc = a[1], a[2]
        if shape not in SHAPES:
            return Unknown("source: area shape", str(shape))
        if not isinstance(size, Feet) or not isinstance(loc, Location):
            return Unknown("source: area size or origin")
        return Obj("area", Area(SHAPES[shape], int(round(size.feet)), loc.of))

    def fn_MyFirstObjectInShape(self, a):
        return self.shape(a)

    fn_GetFirstObjectInShape = fn_MyFirstObjectInShape

    def fn_MyNextObjectInShape(self, a):
        return self.shape(a)

    fn_GetNextObjectInShape = fn_MyNextObjectInShape

    def area_member(self, o):
        return isinstance(o, Obj) and o.kind == "area"

    def fn_GetIsEnemy(self, a):
        if self.area_member(a[0]) and a[1] == SELF:
            return 1
        if a[0] == TARGET and a[1] == SELF:
            return 1
        return Unknown("needs primitive: effect on allies")

    def fn_GetIsReactionTypeFriendly(self, a):
        if self.area_member(a[0]) or a[0] == TARGET:
            return 0
        return Unknown("needs primitive: effect on allies")

    def fn_GetIsReactionTypeHostile(self, a):
        if self.area_member(a[0]) or a[0] == TARGET:
            return 1
        return Unknown("needs primitive: effect on allies")

    def fn_spellsIsTarget(self, a):
        if self.area_member(a[0]) and isinstance(a[1], Const) and "HOSTILE" in a[1].name:
            return 1
        return Unknown("needs primitive: effect on allies")

    def fn_GetIsFriend(self, a):
        return Unknown("needs primitive: effect on allies")

    def fn_PRCMySavingThrow(self, a):
        save = a[0].name if isinstance(a[0], Const) else None
        if save not in SAVES:
            return Unknown("source: saving throw", str(save))
        if len(a) > 3 and isinstance(a[3], Const) and a[3].name not in (
                "SAVING_THROW_TYPE_NONE", "SAVING_THROW_TYPE_ALL"):
            # A typed save (vs fear, fire, mind) only matters for typed bonuses.
            pass
        who = a[1]
        if not (who == TARGET or self.area_member(who)):
            return Unknown("needs primitive: save by a creature other than the target")
        # PRCMySavingThrow is true when the save succeeds.
        return Marker("savepass", SAVES[save], _int(a[2], "save DC"), who)

    def fn_PRCGetReflexAdjustedDamage(self, a):
        dmg, who, dc = a[0], a[1], a[2]
        if not isinstance(dmg, (Dice, int)):
            return Unknown("source: reflex damage of " + type(dmg).__name__)
        if not (who == TARGET or self.area_member(who)):
            return Unknown("needs primitive: save by a creature other than the target")
        return Saved(dmg, "ref", _int(dc, "save DC"))

    def fn_EffectLinkEffects(self, a):
        atoms = []
        for x in a:
            if isinstance(x, Unknown):
                x.fail()
            if not isinstance(x, Effects):
                raise Unsupported("source: links a non-effect")
            atoms += x.atoms
        return Effects(atoms)

    def passthrough(self, a):
        x = a[0]
        if isinstance(x, Unknown):
            x.fail()
        return x

    fn_ExtraordinaryEffect = fn_SupernaturalEffect = fn_MagicalEffect = passthrough

    def fn_TagEffect(self, a):
        return self.passthrough(a)

    def fn_EffectVisualEffect(self, a):
        return Effects([])

    fn_EffectBeam = fn_EffectVisualEffect

    def fn_ApplyEffectAtLocation(self, a):
        eff = a[1]
        if isinstance(eff, Effects) and not eff.atoms:
            return None
        raise Unsupported("needs primitive: effect placed at a location")

    def fn_SPApplyEffectToObject(self, a):
        return self.apply(a)

    fn_ApplyEffectToObject = fn_SPApplyEffectToObject

    def fn_ApplyAbilityDamage(self, a):
        raise Unsupported("needs primitive: ability damage")

    def fn_IPSafeAddItemProperty(self, a):
        raise Unsupported("source: effect lives in an on-hit or event script", "item property")

    fn_AddItemProperty = fn_IPSafeAddItemProperty

    def fn_AddEventScript(self, a):
        raise Unsupported("source: effect lives in an on-hit or event script", str(a[2]))

    def fn_ExecuteScript(self, a):
        raise Unsupported("source: effect lives in an on-hit or event script", str(a[0]))

    def fn_InitiatorMovementCheck(self, a):
        raise Unsupported("needs primitive: stance ends when the initiator moves")

    def fn_DoCharge(self, a):
        raise Unsupported("needs primitive: charge")

    def fn_PerformJump(self, a):
        raise Unsupported("needs primitive: jump or reposition")

    def fn_GetAttackRoll(self, a):
        return Unknown("needs primitive: attack roll as a value")

    def fn_GetDefenderAC(self, a):
        return Unknown("needs primitive: opponent AC as a value")

    def fn_GetIsSkillSuccessful(self, a):
        return Unknown("needs primitive: skill check against opponent AC")

    def fn_GetSkillRank(self, a):
        return Unknown("needs sheet field: skill ranks")

    def fn_GetAlignmentGoodEvil(self, a):
        return Unknown("needs primitive: alignment condition")

    fn_GetAlignmentLawChaos = fn_GetAlignmentGoodEvil

    def fn_GetCurrentHitPoints(self, a):
        return Unknown("needs primitive: hit point condition")

    fn_GetMaxHitPoints = fn_GetCurrentHitPoints

    def fn_PRCGetCreatureSize(self, a):
        return Unknown("needs primitive: creature size condition")

    def fn_MyPRCGetRacialType(self, a):
        return Unknown("needs primitive: creature type condition")

    fn_GetRacialType = fn_MyPRCGetRacialType

    def fn_GetHitDice(self, a):
        return Unknown("needs sheet field: hit dice")

    def fn_GetLevelByClass(self, a):
        return Unknown("needs sheet field: class level")

    def fn_GetPrimaryBladeMagicClass(self, a):
        return Unknown("needs sheet field: class level")

    def fn_GetDistanceBetween(self, a):
        return Unknown("needs primitive: distance condition")

    def fn_PRCGetHasEffect(self, a):
        return Unknown("needs primitive: condition on an active effect")

    def fn_GetHasSpellEffect(self, a):
        return Unknown("needs primitive: condition on an active effect")

    def fn_GetCrusaderHealTarget(self, a):
        return Unknown("needs primitive: heal the weakest ally")

    def fn_TOBSituationalAttackBonuses(self, a):
        # +1 Tiger Claw attack for Bloodclaw Master 4+, a prestige class
        # feature: off unless the sheet says so, like other optional extras.
        return int(bool(self.params.get("bloodclaw_master_4", False)))

    NAMED = {
        "DoTrip": "needs primitive: PRC trip (touch attack, counter-trip)",
        "DoDisarm": "needs primitive: PRC disarm attempt",
        "DoShieldBash": "needs primitive: shield bash",
        "_DoBullRushKnockBack": "needs primitive: bull rush",
        "DoGrapple": "needs primitive: PRC grapple",
        "GetIsCharging": "needs primitive: charge",
        "GetCanTeleport": "needs primitive: teleport or reposition",
        "JumpToLocation": "needs primitive: teleport or reposition",
        "PRCDoRangedTouchAttack": "needs primitive: touch attack roll as a value",
        "PRCDoMeleeTouchAttack": "needs primitive: touch attack roll as a value",
        "GetIsInMeleeRange": "needs primitive: attack every adjacent enemy",
        "GetItemPossessedBy": "needs sheet field: off-hand or other equipped item",
        "GetMainHandAttacks": "needs primitive: attack count as a value",
        "GetAttackBonus": "needs primitive: attack bonus as a value",
        "GetRunningEvent": "source: effect lives in an on-hit or event script",
        "EvalPRCFeats": "source: effect lives in an on-hit or event script",
        "DoDesertWindBoost": "source: effect lives in an on-hit or event script",
        "VersusSizeEffect": "needs primitive: effect against one creature size",
        "VersusAlignmentEffect": "needs primitive: alignment condition",
        "VersusRacialTypeEffect": "needs primitive: creature type condition",
        "SetIncorporeal": "needs primitive: incorporeal state",
        "GetIsImmune": "needs primitive: opponent immunity check",
        "PRCGetIsAliveCreature": "needs primitive: creature type condition",
        "GetIsFlanked": "needs primitive: flanking condition",
    }

    def fn_SetBaseAttackBonus(self, a):
        raise Unsupported("needs primitive: opposed attack roll")

    def fn_PerformAttack(self, a):
        return self.attack(a, full=False)

    def fn_PerformAttackRound(self, a):
        return self.attack(a, full=True)

    # ---------------------------------------------------------- attacks
    def attack(self, a, full):
        defender, attacker = a[0], a[1]
        if attacker != SELF:
            raise Unsupported("needs primitive: attack by another creature")
        if defender != TARGET:
            raise Unsupported("needs primitive: attack on a second creature")
        special = a[2] if len(a) > 2 else Effects()
        if full:
            names = ["dur", "ab", "dmg", "type", "all", "ok", "fail", "touch_all", "touch",
                     "instant", "flags"]
        else:
            names = ["dur", "ab", "dmg", "type", "ok", "fail", "touch", "right", "left", "hand", "flags"]
        args = dict(dur=0.0, ab=0, dmg=0, type=0, touch=0, right=INVALID, left=INVALID, hand=0,
                    flags=0, all=0, touch_all=0, instant=0)
        for k, v in zip(names, a[3:]):
            args[k] = v
        for k in ("ab", "dmg", "touch", "hand", "flags", "all", "touch_all"):
            if isinstance(args[k], Unknown):
                args[k].fail()
        if args["hand"]:
            raise Unsupported("needs sheet field: off-hand or other equipped item", "off-hand attack")
        if args["right"] != INVALID and getattr(args["right"], "kind", "") != "item:INVENTORY_SLOT_RIGHTHAND":
            raise Unsupported("needs sheet field: off-hand or other equipped item")
        if args["flags"]:
            raise Unsupported("source: combat mode flags")
        if args["touch"] or args["touch_all"]:
            raise Unsupported("needs primitive: weapon touch attack")
        p = self.params
        profile = dict(op="profile", accuracy=p["attack"] + _int(args["ab"], "attack bonus"),
                       dice=p["dice"], bonus=p["bonus"], critical=p.get("critical", 20),
                       multiplier=p.get("multiplier", 2))
        if full:
            profile["offsets"] = "iterative"
            profile["once"] = True
        dmg = args["dmg"]
        if full and dmg:
            raise Unsupported("source: DAMAGE_BONUS constant on a full attack")
        if isinstance(dmg, Dice) or (isinstance(dmg, int) and dmg):
            kind = self.damage_kind(args["type"])
            profile["riders"] = [dict(kind=kind, value=dmg.text() if isinstance(dmg, Dice) else dmg)]
        elif not isinstance(dmg, int):
            raise Unsupported("source: attack damage of " + type(dmg).__name__)
        if isinstance(special, Unknown):
            special.fail()
        if isinstance(special, Effects) and special.atoms:
            seconds = args["dur"]
            profile["on_hit"] = self.convert_atoms(special.atoms, "other", seconds, "temporary")
        self.emit(profile)
        self.last_profile = profile
        return None

    def damage_kind(self, t):
        if isinstance(t, Unknown):
            t.fail()
        name = t.name if isinstance(t, Const) else t
        if name in DAMAGE_KINDS:
            return DAMAGE_KINDS[name]
        raise Unsupported("source: bonus damage of unnamed type", str(name))

    # ---------------------------------------------------------- applying
    def emit(self, effect):
        """Place an effect in the innermost context."""
        save = None
        area = None
        for entry in reversed(self.context):
            kind, payload = entry
            if kind == "discard":
                entry[1] = True
                return
            if kind == "savefail" and save is None:
                save = payload
            if kind == "area" and area is None:
                area = payload
            if kind == "hit":
                break
        effect = self.decorate(effect, save, area)
        for kind, payload in reversed(self.context):
            if kind == "hit":
                profile = getattr(self, "last_profile", None)
                if profile is None:
                    raise Unsupported("source: hit check without an attack")
                if effect["op"] == "profile":
                    raise Unsupported("needs primitive: follow-up attack on a hit")
                profile.setdefault("on_hit", []).append(effect)
                return
        self.out.append(effect)

    def decorate(self, effect, save, area):
        if save is not None:
            if effect["op"] == "profile":
                raise Unsupported("needs primitive: attack gated by a save")
            if effect.get("target") != "other":
                raise Unsupported("needs primitive: effect on self gated by an opponent's save")
            if "save" in effect:
                raise Unsupported("source: two saves on one effect")
            effect = dict(effect, save=save.save, dc=save.dc)
        if area is not None:
            if effect["op"] != "energy":
                raise Unsupported("needs primitive: area modifier or condition")
            if area.shape == "cone":
                effect = dict(effect, cone=area.feet)
            else:
                effect = dict(effect, radius=area.feet, center=area.center)
        return effect

    def apply(self, a):
        duration, eff, who = a[0], a[1], a[2]
        seconds = a[3] if len(a) > 3 else 0.0
        if isinstance(eff, Unknown):
            eff.fail()
        if not isinstance(eff, Effects):
            raise Unsupported("source: applies a non-effect")
        if not eff.atoms:
            return None
        dname = duration.name if isinstance(duration, Const) else str(duration)
        mode = {"DURATION_TYPE_INSTANT": "instant", "DURATION_TYPE_TEMPORARY": "temporary",
                "DURATION_TYPE_PERMANENT": "permanent"}.get(dname)
        if mode is None:
            raise Unsupported("source: duration type", dname)
        if isinstance(who, Unknown):
            who.fail()
        if who == SELF:
            target = "self"
        elif who == TARGET or self.area_member(who):
            target = "other"
        else:
            raise Unsupported("needs primitive: effect on a third creature")
        if self.area_member(who) and not self.in_area():
            raise Unsupported("source: area member outside its loop")
        for effect in self.convert_atoms(eff.atoms, target, seconds, mode):
            self.emit(effect)
        return None

    def convert_atoms(self, atoms, target, seconds, mode):
        out = []
        for atom in atoms:
            out += self.convert_atom(atom, target, seconds, mode)
        return out

    def expiry(self, target, seconds, mode):
        if mode == "permanent":
            return dict(until="encounter")
        if mode == "instant":
            raise Unsupported("source: instant modifier")
        if isinstance(seconds, Unknown):
            seconds.fail()
        if not isinstance(seconds, (int, float)) or seconds <= 0:
            raise Unsupported("source: duration", str(seconds))
        rounds = max(1, int(math.ceil(seconds / 6.0 - 1e-9)))
        if seconds >= 9000:
            return dict(until="encounter")
        # A modifier on the initiator lasts to the start of its turn that many
        # rounds on; on the opponent, through the end of its next turns.
        return dict(until="start" if target == "self" else "end", turns=rounds)

    def mod(self, stat, value, target, seconds, mode):
        e = dict(op="mod", stat=stat, value=value, **self.expiry(target, seconds, mode))
        if target == "other":
            e["target"] = "other"
        if e.get("turns") == 1:
            del e["turns"]
        return e

    def convert_atom(self, atom, target, seconds, mode):
        name, args = atom["name"], atom["args"]
        for v in args:
            if isinstance(v, Unknown):
                v.fail()
        if name in GAP_EFFECTS:
            raise Unsupported("needs primitive: " + GAP_EFFECTS[name], name)
        if name in ("EffectSkillIncrease", "EffectSkillDecrease"):
            # EffectSkillIncrease/Decrease(nSkill, nValue) (_skill_ids.prc8).
            skill = args[0].name if isinstance(args[0], Const) else args[0]
            n = _int(args[1], "skill modifier")
            try:
                stat = skill_ids.stat(skill_ids.prc8(skill))
            except skill_ids.UnknownSkill as exc:
                raise Unsupported(exc.tag) from None
            return [self.mod(stat, n if name.endswith("Increase") else -n, target, seconds, mode)]
        if name in ("EffectAbilityIncrease", "EffectAbilityDecrease"):
            # nwscript.nss EffectAbilityIncrease(nAbility, nModifyBy): one
            # score's ability modifier (abilities.py ABILITIES).
            which = args[0].name if isinstance(args[0], Const) else None
            if which not in ABILITIES:
                raise Unsupported("source: ability", str(which))
            n = _int(args[1], "ability modifier")
            return [self.mod(ABILITIES[which], n if name.endswith("Increase") else -n,
                             target, seconds, mode)]
        if name == "EffectCurse":
            # nwscript.nss EffectCurse(nStr=1, nDex=1, nCon=1, nInt=1, nWis=1,
            # nCha=1): a decrease of each score.
            values = [_int(v, "curse") for v in args] + [1] * (6 - len(args))
            return [self.mod(k, -n, target, seconds, mode)
                    for k, n in zip(("str", "dex", "con", "int", "wis", "cha"), values) if n]
        if name in ("EffectAttackIncrease", "EffectAttackDecrease"):
            n = _int(args[0], "attack modifier")
            if len(args) > 1 and not (isinstance(args[1], Const) and args[1].name == "ATTACK_BONUS_MISC"):
                raise Unsupported("needs primitive: attack modifier for one hand")
            return [self.mod("accuracy", n if name.endswith("Increase") else -n, target, seconds, mode)]
        if name in ("EffectACIncrease", "EffectACDecrease"):
            n = _int(args[0], "AC modifier")
            if len(args) > 2:
                raise Unsupported("needs primitive: AC modifier against one damage type")
            return [self.mod("ac", n if name.endswith("Increase") else -n, target, seconds, mode)]
        if name in ("EffectSavingThrowIncrease", "EffectSavingThrowDecrease"):
            which = args[0].name if isinstance(args[0], Const) else None
            n = _int(args[1], "save modifier")
            if len(args) > 2 and not (isinstance(args[2], Const) and args[2].name in (
                    "SAVING_THROW_TYPE_ALL", "SAVING_THROW_TYPE_NONE")):
                raise Unsupported("needs primitive: save modifier against one descriptor",
                                  getattr(args[2], "name", ""))
            stats = {"SAVING_THROW_ALL": ("fort", "ref", "will"), "SAVING_THROW_FORT": ("fort",),
                     "SAVING_THROW_REFLEX": ("ref",), "SAVING_THROW_WILL": ("will",)}.get(which)
            if stats is None:
                raise Unsupported("source: saving throw", str(which))
            sign = 1 if name.endswith("Increase") else -1
            return [self.mod(s, sign * n, target, seconds, mode) for s in stats]
        if name in ("EffectDamageIncrease", "EffectDamageDecrease"):
            bonus = args[0].name if isinstance(args[0], Const) else args[0]
            kind = args[1].name if len(args) > 1 and isinstance(args[1], Const) else "DAMAGE_TYPE_MAGICAL"
            if isinstance(bonus, str) and bonus.startswith("DAMAGE_BONUS_"):
                tail = bonus[len("DAMAGE_BONUS_"):]
                if not tail.isdigit():
                    raise Unsupported("needs primitive: timed damage rider", bonus)
                n = int(tail)
            elif isinstance(bonus, int):
                n = bonus
            else:
                raise Unsupported("source: damage bonus", str(bonus))
            if DAMAGE_KINDS.get(kind) != "physical" and kind not in ("DAMAGE_TYPE_UNTYPED", "DAMAGE_TYPE_BASE_WEAPON"):
                raise Unsupported("needs primitive: timed damage rider", kind)
            return [self.mod("bonus", n if name.endswith("Increase") else -n, target, seconds, mode)]
        if name == "EffectConcealment":
            n = _int(args[0], "concealment")
            if len(args) > 1:
                raise Unsupported("needs primitive: concealment against one attack kind")
            # NWN concealment (prc_inc_effect.nss:414-418) is the engine's
            # "concealment" modifier (abilities.CONCEALMENT_MOD).
            return [self.mod("concealment", n, target, seconds, mode)]
        if name == "EffectInvisibility":
            kind = args[0].name if args and isinstance(args[0], Const) else None
            if target != "self":
                raise Unsupported("needs primitive: invisibility on the opponent")
            if kind == "INVISIBILITY_TYPE_NORMAL":
                # The engine ends group "invisibility" when its holder attacks.
                return [dict(self.mod("invisible", 1, target, seconds, mode), group="=invisibility")]
            if kind == "INVISIBILITY_TYPE_IMPROVED":
                return [self.mod("invisible", 1, target, seconds, mode)]
            raise Unsupported("needs primitive: invisibility of type " + str(kind))
        if name == "EffectStunned":
            return [dict(self.mod(stat, v, target, seconds, mode), group="stun." + stat)
                    for stat, v in (("skip", 1), ("ac", -2))]
        if name == "EffectDazed":
            # nwscript EffectDazed: no actions, no AC change (abilities.py DAZED).
            return [dict(self.mod("dazed", 1, target, seconds, mode), group="daze.dazed")]
        if name == "EffectHeal":
            if target != "self":
                raise Unsupported("needs primitive: heal the opponent")
            value = args[0]
            if isinstance(value, Dice):
                value = value.text()
            elif not isinstance(value, int):
                raise Unsupported("source: healing of " + type(value).__name__)
            return [dict(op="heal", value=value)]
        if name == "EffectDamage":
            if mode != "instant":
                raise Unsupported("source: damage with a duration")
            value = args[0]
            kind = self.damage_kind(args[1]) if len(args) > 1 else "magical"
            e = dict(op="energy", kind=kind, target=target)
            if isinstance(value, Saved):
                e.update(save=value.save, dc=value.dc, half=True)
                value = value.dice
            if isinstance(value, Dice):
                e["value"] = value.text()
            elif isinstance(value, int):
                e["value"] = value
            else:
                raise Unsupported("source: damage of " + type(value).__name__)
            if target == "self":
                raise Unsupported("needs primitive: damage to the initiator")
            return [e]
        raise Unsupported("needs primitive: " + name)


class AreaDone(Exception):
    pass
