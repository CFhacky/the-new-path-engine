"""Abstract interpreter for PRC8 power scripts.

It runs a script's main() for one manifestation (manifester level, chosen
spells.2da row, augmentation) with concrete numbers, and treats only the
target's dice-driven reactions as unknown: saving throws, touch attacks and
power resistance checks. Each unknown is a fork point; the interpreter replays
the script down every combination and records the effects each path applies.
Engine functions are modelled by name (BUILTINS); a call to anything else that
can change the outcome raises Unsupported naming the function.
"""

import math
import sys

from . import nwscript

FEET = 0.3048
# nwscript.nss engine constants the converter needs as numbers (feet for radii).
RADIUS_FEET = {"RADIUS_SIZE_SMALL": 5, "RADIUS_SIZE_MEDIUM": 10, "RADIUS_SIZE_LARGE": 15,
               "RADIUS_SIZE_HUGE": 20, "RADIUS_SIZE_GARGANTUAN": 25, "RADIUS_SIZE_COLOSSAL": 30,
               "RADIUS_SIZE_TINY": 2.5}
MAX_RUNS = 64
MAX_STEPS = 200000


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


# --------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------

class Sym:
    """An engine constant whose number the converter does not need."""
    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __eq__(self, other):
        return isinstance(other, Sym) and other.name == self.name

    def __hash__(self):
        return hash(self.name)

    def __repr__(self):
        return self.name


class Obj:
    __slots__ = ("name", "shape")

    def __init__(self, name, shape=None):
        self.name, self.shape = name, shape

    def __eq__(self, other):
        return isinstance(other, Obj) and (other.name, other.shape) == (self.name, self.shape)

    def __hash__(self):
        return hash((self.name, self.shape))

    def __repr__(self):
        return f"Obj({self.name})"


SELF, TARGET, INVALID = Obj("self"), Obj("target"), Obj("invalid")


class Loc:
    __slots__ = ("of",)

    def __init__(self, of):
        self.of = of

    def __eq__(self, other):
        return isinstance(other, Loc) and other.of == self.of

    def __hash__(self):
        return hash(self.of)


class Dice:
    """n d sides + bonus, as rolled by MetaPsionicsDamage or dN()."""
    __slots__ = ("n", "sides", "bonus", "halved")

    def __init__(self, n, sides, bonus=0, halved=False):
        self.n, self.sides, self.bonus, self.halved = n, sides, bonus, halved

    def key(self):
        return (self.n, self.sides, self.bonus, self.halved)

    def __eq__(self, other):
        return isinstance(other, Dice) and other.key() == self.key()

    def __hash__(self):
        return hash(self.key())

    def __repr__(self):
        return f"Dice({self.n}d{self.sides}{self.bonus:+d}{'/2' if self.halved else ''})"


class RefAdj:
    """PRCGetReflexAdjustedDamage: Reflex half, with Evasion."""
    __slots__ = ("value", "dc")

    def __init__(self, value, dc):
        self.value, self.dc = value, dc

    def __eq__(self, other):
        return isinstance(other, RefAdj) and (other.value, other.dc) == (self.value, self.dc)

    def __hash__(self):
        return hash((self.value, self.dc))


class Unknown:
    __slots__ = ("label",)

    def __init__(self, label):
        self.label = label

    def __repr__(self):
        return f"Unknown({self.label})"


class Eff:
    __slots__ = ("name", "args")

    def __init__(self, name, args):
        self.name, self.args = name, tuple(args)

    def __eq__(self, other):
        return isinstance(other, Eff) and (other.name, other.args) == (self.name, self.args)

    def __hash__(self):
        return hash((self.name, self.args))

    def __repr__(self):
        return f"{self.name}{self.args!r}"


class Struct(dict):
    def copy(self):
        return Struct(self)


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Break(Exception):
    pass


class Continue(Exception):
    pass


class Choice(Exception):
    """Raised to stop a run that reached an unexplored fork."""


def effects_of(value):
    """Flatten a linked effect to its parts."""
    if isinstance(value, Eff) and value.name == "LinkEffects":
        return [x for a in value.args for x in effects_of(a)]
    if isinstance(value, Eff):
        return [value]
    if isinstance(value, Unknown):
        raise Unsupported("idiom: unresolved effect", value.label)
    raise Unsupported("idiom: effect value", repr(value))


def truth(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, Obj):
        return value != INVALID
    if isinstance(value, (Dice, RefAdj)):
        return True
    if isinstance(value, str):
        return bool(value)
    return None


# --------------------------------------------------------------------------
# Interpreter
# --------------------------------------------------------------------------

INCLUDE_FUNCTIONS = {"EvaluateEnergy": "psi_inc_enrgypow.nss"}


class Run:
    def __init__(self, program, setup, choices):
        self.program = program
        self.setup = setup
        self.choices = list(choices)
        self.taken = []
        self.applied = []
        self.profile = None
        self.steps = 0
        self.globals = {}
        self.const_cache = {}
        self.unknown_calls = []
        self.later = 0
        self.locals = []

    # -- forks -------------------------------------------------------------
    def fork(self, label):
        k = len(self.taken)
        value = self.choices[k] if k < len(self.choices) else False
        self.taken.append((label, value))
        return value

    # -- names -------------------------------------------------------------
    def constant(self, name):
        if name in self.const_cache:
            return self.const_cache[name]
        if name == "TRUE":
            v = 1
        elif name in ("FALSE", "DEBUG"):
            v = 0
        elif name == "OBJECT_SELF":
            v = SELF
        elif name == "OBJECT_INVALID":
            v = INVALID
        elif name in RADIUS_FEET:
            v = RADIUS_FEET[name] * FEET
        elif name in self.program["consts"]:
            v = self.eval(self.program["consts"][name], [{}])
        elif name in nwscript.include_constants():
            text = nwscript.include_constants()[name]
            try:
                v = self.eval(nwscript.Parser(nwscript.lex(text)).expr(), [{}])
            except (nwscript.ParseError, Unsupported):
                v = Sym(name)
        elif name.isupper() or name.startswith(("VFX_", "SPELL_")):
            v = Sym(name)
        else:
            raise Unsupported("idiom: unknown name", name)
        self.const_cache[name] = v
        return v

    def lookup(self, scopes, name):
        for scope in reversed(scopes):
            if name in scope:
                return scope
        if name in self.globals:
            return self.globals
        return None

    # -- statements --------------------------------------------------------
    def tick(self):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise Unsupported("idiom: unbounded loop")

    def call_user(self, fn, args):
        rtype, params, body = fn
        scope = {}
        for k, (name, ptype, default) in enumerate(params):
            if k < len(args):
                value = args[k]
            elif default is not None:
                value = self.eval(default, [{}])
            else:
                raise Unsupported("idiom: missing argument", name)
            scope[name] = value.copy() if isinstance(value, Struct) else value
        try:
            self.execute(body, [scope])
        except Return as r:
            return r.value
        return None

    def execute(self, stmt, scopes):
        self.tick()
        kind = stmt[0]
        if kind == "block":
            scopes = scopes + [{}]
            for s in stmt[1]:
                self.execute(s, scopes)
        elif kind == "expr":
            self.eval(stmt[1], scopes)
        elif kind == "decl":
            dtype = stmt[1]
            for name, init in stmt[2]:
                if init is not None:
                    value = self.eval(init, scopes)
                    if isinstance(value, Struct):
                        value = value.copy()
                elif isinstance(dtype, tuple):
                    value = Struct()
                else:
                    value = {"int": 0, "float": 0.0, "string": "", "object": INVALID}.get(
                        dtype, None)
                scopes[-1][name] = value
        elif kind == "if":
            if self.test(stmt[1], scopes):
                self.execute(stmt[2], scopes)
            elif stmt[3] is not None:
                self.execute(stmt[3], scopes)
        elif kind == "while":
            while self.test(stmt[1], scopes):
                try:
                    self.execute(stmt[2], scopes)
                except Break:
                    break
                except Continue:
                    pass
        elif kind == "do":
            while True:
                try:
                    self.execute(stmt[1], scopes)
                except Break:
                    break
                except Continue:
                    pass
                if not self.test(stmt[2], scopes):
                    break
        elif kind == "for":
            scopes = scopes + [{}]
            if stmt[1] is not None:
                if stmt[1][0] == "decl":
                    self.execute(stmt[1], scopes)
                else:
                    self.eval(stmt[1][1], scopes)
            while stmt[2] is None or self.test(stmt[2], scopes):
                try:
                    self.execute(stmt[4], scopes)
                except Break:
                    break
                except Continue:
                    pass
                if stmt[3] is not None:
                    self.eval(stmt[3], scopes)
        elif kind == "switch":
            value = self.eval(stmt[1], scopes)
            matched = False
            try:
                for label, body in stmt[2]:
                    if not matched:
                        if label == "default":
                            matched = True
                        else:
                            matched = self.equal(value, self.eval(label, scopes), "switch")
                    if matched:
                        for s in body:
                            self.execute(s, scopes)
                if not matched:
                    for label, body in stmt[2]:
                        if label == "default":
                            matched = True
                        if matched:
                            for s in body:
                                self.execute(s, scopes)
            except Break:
                pass
        elif kind == "return":
            raise Return(None if stmt[1] is None else self.eval(stmt[1], scopes))
        elif kind == "break":
            raise Break()
        elif kind == "continue":
            raise Continue()
        else:
            raise Unsupported("idiom: statement", kind)

    def test(self, expr, scopes):
        value = self.eval(expr, scopes)
        t = truth(value)
        if t is None:
            label = value.label if isinstance(value, Unknown) else repr(value)
            return self.fork("unknown:" + label)
        return t

    def equal(self, a, b, where):
        if isinstance(a, Unknown) or isinstance(b, Unknown):
            label = (a if isinstance(a, Unknown) else b).label
            return self.fork("unknown:" + label)
        if type(a) in (int, float) and type(b) in (int, float):
            return a == b
        if isinstance(a, (Sym, Obj, Loc, str)) or isinstance(b, (Sym, Obj, Loc, str)):
            if isinstance(a, Sym) and isinstance(b, (int, float)) or \
                    isinstance(b, Sym) and isinstance(a, (int, float)):
                raise Unsupported("idiom: engine constant compared with a number",
                                  repr(a) + " " + repr(b))
            return a == b
        if isinstance(a, (Dice, RefAdj)) or isinstance(b, (Dice, RefAdj)):
            return self.fork("unknown:compare rolled damage")
        return a == b

    # -- expressions -------------------------------------------------------
    def eval(self, e, scopes):
        self.tick()
        kind = e[0]
        if kind == "lit":
            return e[1]
        if kind == "name":
            scope = self.lookup(scopes, e[1])
            if scope is not None:
                return scope[e[1]]
            return self.constant(e[1])
        if kind == "member":
            base = self.eval(e[1], scopes)
            if isinstance(base, Struct):
                return base.get(e[2], 0)
            if isinstance(base, Unknown):
                return base
            raise Unsupported("idiom: member of non-struct", e[2])
        if kind == "assign":
            return self.assign(e, scopes)
        if kind in ("pre", "post"):
            old = self.eval(e[2], scopes)
            new = self.arith("+" if e[1] == "++" else "-", old, 1)
            self.store(e[2], new, scopes)
            return new if kind == "pre" else old
        if kind == "comma":
            self.eval(e[1], scopes)
            return self.eval(e[2], scopes)
        if kind == "cond":
            return self.eval(e[2] if self.test(e[1], scopes) else e[3], scopes)
        if kind == "un":
            v = self.eval(e[2], scopes)
            if e[1] == "!":
                t = truth(v)
                if t is None:
                    return Unknown("not " + getattr(v, "label", repr(v)))
                return 0 if t else 1
            if e[1] == "-":
                return self.arith("-", 0, v)
            if e[1] == "+":
                return v
            if isinstance(v, int):
                return ~v
            return Unknown("~")
        if kind == "bin":
            op = e[1]
            if op == "&&":
                return 1 if self.test(e[2], scopes) and self.test(e[3], scopes) else 0
            if op == "||":
                return 1 if self.test(e[2], scopes) or self.test(e[3], scopes) else 0
            a, b = self.eval(e[2], scopes), self.eval(e[3], scopes)
            if op in ("==", "!="):
                same = self.equal(a, b, op)
                return int(same if op == "==" else not same)
            return self.arith(op, a, b)
        if kind == "call":
            return self.call(e[1], e[2], scopes)
        if kind == "vector":
            return Unknown("vector")
        if kind == "index":
            return Unknown("index")
        raise Unsupported("idiom: expression", kind)

    def arith(self, op, a, b):
        if isinstance(a, Unknown):
            return a
        if isinstance(b, Unknown):
            return b
        if isinstance(a, bool):
            a = int(a)
        if isinstance(b, bool):
            b = int(b)
        num = (int, float)
        if isinstance(a, num) and isinstance(b, num):
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                if b == 0:
                    raise Unsupported("idiom: division by zero")
                if isinstance(a, int) and isinstance(b, int):
                    return int(a / b)
                return a / b
            if op == "%":
                return int(math.fmod(a, b))
            if op in ("<", ">", "<=", ">="):
                return int({"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op])
            if isinstance(a, int) and isinstance(b, int):
                return {"&": a & b, "|": a | b, "^": a ^ b, "<<": a << b,
                        ">>": a >> b, ">>>": a >> b}[op]
        if isinstance(a, Dice) and isinstance(b, int) and not a.halved:
            if op == "+":
                return Dice(a.n, a.sides, a.bonus + b)
            if op == "-":
                return Dice(a.n, a.sides, a.bonus - b)
            if op == "/" and b == 2:
                return Dice(a.n, a.sides, a.bonus, True)
            if op in (">", ">=") and b <= 0:
                return 1
        if isinstance(a, RefAdj) and isinstance(b, int) and op in (">", ">=") and b <= 0:
            return 1
        if isinstance(a, Dice) and a.halved and op in (">", ">=") and isinstance(b, int) \
                and b <= 0:
            return 1
        if isinstance(a, (Sym,)) or isinstance(b, (Sym,)):
            if op in ("|", "&"):
                return Unknown("flags")
        return Unknown(f"arithmetic {op} on {type(a).__name__} and {type(b).__name__}")

    def store(self, target, value, scopes):
        if target[0] == "name":
            scope = self.lookup(scopes, target[1])
            if scope is None:
                raise Unsupported("idiom: assignment to undeclared", target[1])
            scope[target[1]] = value
        elif target[0] == "member":
            base = self.eval(target[1], scopes)
            if not isinstance(base, Struct):
                raise Unsupported("idiom: member store on non-struct", target[2])
            base[target[2]] = value
        else:
            raise Unsupported("idiom: assignment target", target[0])

    def assign(self, e, scopes):
        op, target, rhs = e[1], e[2], e[3]
        value = self.eval(rhs, scopes)
        if isinstance(value, Struct):
            value = value.copy()
        if op != "=":
            value = self.arith(op[:-1], self.eval(target, scopes), value)
        self.store(target, value, scopes)
        return value

    def call(self, name, args, scopes):
        if name in ("DelayCommand", "AssignCommand"):
            # The action argument runs now. A delay of a round or more into a
            # script function is a later-round beat: what it applies is marked.
            later = False
            if name == "DelayCommand":
                delay = self.eval(args[0], scopes)
                action = args[1]
                later = (isinstance(delay, (int, float)) and delay >= 6.0
                         and action[0] == "call" and action[1] in self.program["functions"])
            self.later += later
            try:
                return self.eval(args[1], scopes)
            finally:
                self.later -= later
        fn = self.program["functions"].get(name)
        if fn is None and name in INCLUDE_FUNCTIONS:
            fn = nwscript.include_function(name, INCLUDE_FUNCTIONS[name])
        values = [self.eval(a, scopes) for a in args]
        if fn is not None and name not in BUILTINS:
            return self.call_user(fn, values)
        builtin = BUILTINS.get(name)
        if builtin is not None:
            return builtin(self, values)
        if name.startswith("Effect"):
            return Eff(name[6:], values)
        if name in NO_OPS or name.startswith(NO_OP_PREFIXES):
            return 0
        self.unknown_calls.append(name)
        return Unknown("call " + name)


# --------------------------------------------------------------------------
# Engine and PRC library functions
# --------------------------------------------------------------------------

def _apply(run, values, *, at_location=False):
    duration_type, effect, where = values[0], values[1], values[2]
    seconds = values[3] if len(values) > 3 else 0.0
    parts = effects_of(effect)
    visible = [p for p in parts if p.name not in VISUAL]
    if visible:
        run.applied.append(dict(duration=getattr(duration_type, "name", duration_type),
                                effects=visible, target=where, seconds=seconds,
                                location=at_location, later=bool(run.later)))
    return 0


def _touch_damage(run, values):
    manifester, target, touch, damage, damage_type = values[:5]
    if not truth(touch):
        return 0
    run.applied.append(dict(duration="DURATION_TYPE_INSTANT",
                            effects=[Eff("Damage", (damage, damage_type))],
                            target=target, seconds=0.0, location=False, touch=True,
                            later=bool(run.later)))
    return 0


def _manifestation(run, values):
    profile = values[2]
    if not isinstance(profile, tuple):
        raise Unsupported("idiom: augmentation profile", repr(profile))
    run.profile = profile
    setup = run.setup
    generic, options = profile[0], profile[1:]
    used = []
    spent = 0
    for k in range(5):
        cost, cap = options[2 * k], options[2 * k + 1]
        n = setup["augment"][k] if k < len(setup["augment"]) else 0
        if n and not cap:
            raise ValueError(f"augmentation option {k + 1} does not exist for this power")
        if cap not in (0, -1) and n > cap:
            raise ValueError(f"augmentation option {k + 1} allows at most {cap} uses")
        used.append(n)
        spent += n * cost
    manif = Struct(
        oManifester=values[0], bCanManifest=1, nPPCost=setup["base_cost"] + spent,
        nPsiFocUsesRemain=0, nManifesterLevel=setup["level"], nSpellID=setup["spell_id"],
        nTimesGenericAugUsed=spent // generic if generic != -1 else 0,
    )
    for k in range(5):
        manif[f"nTimesAugOptUsed_{k + 1}"] = used[k]
    run.pp_cost = manif["nPPCost"]
    return manif


def _augment_profile(run, values):
    if len(values) > 11:
        raise Unsupported("idiom: augmentation profile arity")
    values = list(values) + [-1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0][len(values):]
    if any(not isinstance(v, int) for v in values):
        raise Unsupported("idiom: computed augmentation profile")
    if values[0] == 0:
        raise Unsupported("idiom: generic augmentation costing 0")
    return tuple(values)


def _shape(run, values):
    shape, size, where = values[0], values[1], values[2]
    if not isinstance(size, (int, float)):
        raise Unsupported("idiom: computed area size")
    return Obj("area", (getattr(shape, "name", repr(shape)), round(size / FEET, 1),
                        "self" if where == Loc("self") else "target"
                        if where == Loc("target") else repr(where)))


def _location(run, values):
    obj = values[0]
    if obj == SELF:
        return Loc("self")
    if obj == TARGET:
        return Loc("target")
    return Loc(repr(obj))


def _set_local(run, values):
    run.locals.append(values[1] if len(values) > 1 else "?")
    return 0


def _immune(run, values):
    kind = getattr(values[1], "name", repr(values[1])) if len(values) > 1 else "?"
    return 1 if run.fork("immune:" + kind) else 0


def _save(run, values):
    kind, who, dc = values[0], values[1], values[2]
    sub = getattr(values[3], "name", "") if len(values) > 3 else ""
    label = f"save:{getattr(kind, 'name', kind)}:{dc}:{sub}"
    return 1 if run.fork(label) else 0


def _resist(run, values):
    # True: the power gets through (target failed to resist).
    return 0 if run.fork(f"pr:{values[2]}") else 1


def _touch(ranged):
    def go(run, values):
        return 0 if run.fork("touch:" + ("ranged" if ranged else "melee")) else 1
    return go


def _meta_damage(run, values):
    manif, sides, n = values[0], values[1], values[2]
    bonus = values[3] if len(values) > 3 else 0
    per_die = values[4] if len(values) > 4 else 0
    if not all(isinstance(x, int) for x in (sides, n, bonus, per_die)):
        raise Unsupported("idiom: computed damage dice")
    if n <= 0:
        return 0
    return Dice(n, sides, bonus + n * per_die)


def _dn(sides):
    def go(run, values):
        n = values[0] if values else 1
        if not isinstance(n, int):
            raise Unsupported("idiom: computed dice count")
        return Dice(n, sides, 0)
    return go


def _num(fn):
    def go(run, values):
        if any(isinstance(v, Unknown) for v in values):
            return next(v for v in values if isinstance(v, Unknown))
        if not all(isinstance(v, (int, float)) for v in values):
            return Unknown("non-numeric " + fn.__name__)
        return fn(*values)
    return go


def _min(a, b):
    return min(a, b)


def _max(a, b):
    return max(a, b)


def _local_int(run, values):
    # A fresh manifestation: no held charge, no pending event, no stored state.
    if values[0] == SELF:
        return 0
    return Unknown("local variable on target")


def _ref_adjust(run, values):
    return RefAdj(values[0], values[2])


def _target_damage(run, values):
    return values[2]


VISUAL = {"VisualEffect", "Beam"}
NO_OPS = {"PRCSignalSpellEvent", "SignalEvent", "FloatingTextStringOnCreature",
          "FloatingTextStrRefOnCreature", "SendMessageToPC", "SendMessageToPCByStrRef",
          "DoDebug", "PlaySound", "ApplyEffectAtLocation_visual", "EvaluateChainPower",
          "DeleteLocalInt", "DeleteLocalObject", "DeleteLocalFloat", "DeleteLocalString",
          "PRCSetSchool", "SpeakString", "ActionCastFakeSpellAtObject", "PlayAnimation",
          "ActionPlayAnimation", "ClearAllActions", "PRCRemoveSpellEffects",
          "PRCRemoveAnySpellEffects", "SetLocalLocation", "DeleteLocalLocation",
          "DecrementSpellCharges", "SetLocalSpellVariables", "SetLocalManifestation",
          "SPSetSchool", "PRCSetUserSpecificSpellScript", "PRCUnsetUserSpecificSpellScript"}
NO_OP_PREFIXES = ("DoDebug", "FloatingText", "SendMessage")

BUILTINS = {
    "PsiPrePowerCastCode": lambda run, v: 1,
    "PRCGetSpellTargetObject": lambda run, v: TARGET,
    "GetSpellTargetObject": lambda run, v: TARGET,
    "PRCGetSpellTargetLocation": lambda run, v: Loc("target"),
    "GetSpellTargetLocation": lambda run, v: Loc("target"),
    "GetLocation": _location,
    "GetIsObjectValid": lambda run, v: int(truth(v[0]) is True),
    "EvaluateManifestation": _manifestation,
    "PowerAugmentationProfile": _augment_profile,
    "GetManifesterDC": lambda run, v: run.setup["dc"],
    "GetPsiPenetration": lambda run, v: run.setup["level"],
    "GetManifesterLevel": lambda run, v: run.setup["level"],
    "PRCGetSpellId": lambda run, v: run.setup["spell_id"],
    "GetSpellId": lambda run, v: run.setup["spell_id"],
    "PRCMySavingThrow": _save,
    "PRCMyResistPower": _resist,
    "PRCGetReflexAdjustedDamage": _ref_adjust,
    "PRCDoRangedTouchAttack": _touch(True),
    "PRCDoMeleeTouchAttack": _touch(False),
    "MetaPsionicsDamage": _meta_damage,
    "GetTargetSpecificChangesToDamage": _target_damage,
    "EffectLinkEffects": lambda run, v: Eff("LinkEffects", v),
    "SPApplyEffectToObject": _apply,
    "ApplyEffectToObject": _apply,
    "ApplyEffectAtLocation": lambda run, v: _apply(run, v, at_location=True),
    "ApplyTouchAttackDamage": _touch_damage,
    "MyFirstObjectInShape": _shape,
    "GetFirstObjectInShape": _shape,
    "MyNextObjectInShape": lambda run, v: INVALID,
    "GetNextObjectInShape": lambda run, v: INVALID,
    "spellsIsTarget": lambda run, v: 1,
    "GetSplitPsionicRayTarget": lambda run, v: INVALID,
    "EvaluateWidenPower": lambda run, v: v[1],
    "FeetToMeters": _num(lambda x: x * FEET),
    "RoundsToSeconds": _num(lambda n: 6.0 * n),
    "TurnsToSeconds": _num(lambda n: 60.0 * n),
    "HoursToSeconds": _num(lambda n: 3600.0 * n),
    "IntToFloat": _num(float),
    "FloatToInt": _num(int),
    "PRCMin": _num(_min),
    "PRCMax": _num(_max),
    "min": _num(_min),
    "max": _num(_max),
    "abs": _num(abs),
    "fabs": _num(abs),
    "GetLocalInt": _local_int,
    "GetLocalObject": lambda run, v: INVALID if v[0] == SELF else Unknown("local object"),
    "IntToString": lambda run, v: str(v[0]),
    "GetDistanceBetweenLocations": lambda run, v: 0.0,
    "GetDistanceBetween": lambda run, v: 0.0,
    "PRCGetRandomDelay": lambda run, v: 0.0,
    "GetRandomDelay": lambda run, v: 0.0,
    "GetHasMettle": lambda run, v: 0,
    "GetIsImmune": _immune,
    # Dispel-category and difficulty wrappers leave the effect itself unchanged.
    "ExtraordinaryEffect": lambda run, v: v[0],
    "SupernaturalEffect": lambda run, v: v[0],
    "MagicalEffect": lambda run, v: v[0],
    "PRCGetScaledEffect": lambda run, v: v[0],
    "PRCEffectConfused": lambda run, v: Eff("Confused", v),
    "SetLocalInt": _set_local, "SetLocalObject": _set_local, "SetLocalFloat": _set_local,
    "SetLocalString": _set_local, "SetLocalLocation": _set_local,
    # A recurring beat stops after its first scheduled repeat.
    "PRCGetDelayedSpellEffectsExpired": lambda run, v: 1,
    # Effects already on a creature: a fresh encounter has none, and the
    # engine replaces a modifier group when the same power is renewed.
    "GetFirstEffect": lambda run, v: Sym("EFFECT_INVALID"),
    "GetNextEffect": lambda run, v: Sym("EFFECT_INVALID"),
    "GetIsEffectValid": lambda run, v: 0,
    "GetIsEnemy": lambda run, v: 1,
    "GetIsReactionTypeFriendly": lambda run, v: 0,
    "GetIsReactionTypeHostile": lambda run, v: 1,
    "GetIsFriend": lambda run, v: 0,
    "array_get_size": lambda run, v: 0,
    "d2": _dn(2), "d3": _dn(3), "d4": _dn(4), "d6": _dn(6), "d8": _dn(8), "d10": _dn(10),
    "d12": _dn(12), "d20": _dn(20), "d100": _dn(100),
}


def explore(program, setup):
    """Run main() down every fork. Returns the list of runs (decisions and
    applications) and the augmentation profile."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    main = program["functions"].get("main")
    if main is None:
        raise Unsupported("idiom: no main()")
    runs, pending = [], [[]]
    while pending:
        prefix = pending.pop()
        run = Run(program, setup, prefix)
        for name, rtype, init in program["globals"]:
            run.globals[name] = None if init is None else run.eval(init, [{}])
        try:
            run.call_user(main, [])
        except (Break, Continue):
            raise Unsupported("idiom: stray break")
        runs.append(run)
        if len(runs) > MAX_RUNS:
            from collections import Counter
            labels = Counter(l for r in runs for l, _ in r.taken if l.startswith("unknown:"))
            if labels:
                raise Unsupported("idiom: branch on " + _tag(labels.most_common(1)[0][0][8:]))
            raise Unsupported("idiom: too many branches")
        # Siblings: flip each decision past the given prefix that took False.
        for k in range(len(prefix), len(run.taken)):
            if run.taken[k][1] is False:
                pending.append([v for _, v in run.taken[:k]] + [True])
    return runs


def _tag(label):
    import re
    m = re.match(r"(?:not )?call (\w+)", label)
    return "call " + m[1] if m else label
