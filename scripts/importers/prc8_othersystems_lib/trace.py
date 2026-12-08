"""Abstract execution of one PRC8 script, recording what it applies.

The script's main() runs against a symbolic world: the caster, one target,
an explicit caster level, save DC and essentia, and no optional feats,
metamagic, held charges or local variables. Every call to an effect
constructor builds an effect value; every ApplyEffect* call records an
application together with the checks that guard it (touch attack, spell
resistance, saving throw, area loop). Branches whose condition cannot be
decided are run both ways and anything they apply is marked uncertain.

Nothing here maps to engine rules; idioms.py does that.
"""

from dataclasses import dataclass, field
from typing import Any

from . import nss


class Budget(Exception):
    pass


@dataclass(frozen=True)
class Unk:
    reason: str

    def __repr__(self):
        return f"Unk({self.reason})"


@dataclass(frozen=True)
class Sym:
    name: str


@dataclass(frozen=True)
class Obj:
    role: str  # caster, target, area, none, other
    info: Any = None


@dataclass(frozen=True)
class Loc:
    role: str


@dataclass(frozen=True)
class Dice:
    """Sum of dice plus a constant: ((sides, count), ...) and const."""
    dice: tuple
    const: int = 0

    def text(self):
        if len(self.dice) != 1:
            return None
        sides, count = self.dice[0]
        if count < 1 or count > 99:
            return None
        k = self.const
        return f"{count}d{sides}" + (f"+{k}" if k > 0 else f"{k}" if k < 0 else "")


@dataclass(frozen=True)
class Eff:
    atoms: tuple  # ((constructor, args), ...)
    guard: tuple = ()  # checks under which the effect was built


@dataclass(frozen=True)
class Halved:
    """A value divided by two (the saved-half branch of a damage roll)."""
    value: Any


@dataclass(frozen=True)
class SaveHalf:
    """Full damage on a failed save, half on a success."""
    value: Any
    check: Any


@dataclass(frozen=True)
class IP:
    ctor: str
    args: tuple


@dataclass(frozen=True)
class Check:
    kind: str  # save, sr, touch
    data: Any = None
    negated: bool = False

    def neg(self):
        return Check(self.kind, self.data, not self.negated)


@dataclass(frozen=True)
class Both:
    """Conjunction of checks (from &&)."""
    checks: tuple


class Struct(dict):
    pass


@dataclass
class Application:
    effect: Eff
    target: Any
    duration: Any  # ("instant",) ("temporary", seconds) ("permanent",)
    context: tuple
    via: str = "ApplyEffectToObject"


@dataclass
class Trace:
    applications: list = field(default_factory=list)
    gaps: list = field(default_factory=list)  # (tag, detail, context)
    calls: list = field(default_factory=list)


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


def _copy_scope(s):
    return {k: (Struct(v) if isinstance(v, Struct) else v) for k, v in s.items()}


def _same(a, b):
    if a is b:
        return True
    try:
        return type(a) is type(b) and bool(a == b)
    except Exception:
        return False


def _merge(va, vb, actx, bctx, reason):
    if isinstance(va, Eff) and isinstance(vb, Eff):
        if not vb.atoms and va.atoms:
            return Eff(va.atoms, va.guard + actx)
        if not va.atoms and vb.atoms:
            return Eff(vb.atoms, vb.guard + bctx)
    if len(actx) == 1 and actx[0].kind == "save":
        # if (save succeeds) value /= 2  -> full on failure, half on success
        check = actx[0]
        if isinstance(va, Halved) and _same(va.value, vb):
            if not check.negated:
                return SaveHalf(vb, check)
        if isinstance(vb, Halved) and _same(vb.value, va):
            if check.negated:
                return SaveHalf(va, check.neg())
    return Unk("depends on " + reason)


def is_num(x):
    return type(x) in (int, float)


def add(a, b, sign=1):
    if is_num(a) and is_num(b):
        return a + sign * b
    if isinstance(a, Dice) and type(b) is int:
        return Dice(a.dice, a.const + sign * b)
    if type(a) is int and isinstance(b, Dice) and sign == 1:
        return Dice(b.dice, b.const + a)
    if isinstance(a, Dice) and isinstance(b, Dice) and sign == 1:
        merged = dict(a.dice)
        for s, c in b.dice:
            merged[s] = merged.get(s, 0) + c
        return Dice(tuple(sorted(merged.items())), a.const + b.const)
    if isinstance(a, str) and isinstance(b, str) and sign == 1:
        return a + b
    return Unk(_why(a, b, "arithmetic"))


def _why(a, b, what):
    for x in (a, b):
        if isinstance(x, Unk):
            return x.reason
    return what + " on " + type(a).__name__ + "/" + type(b).__name__


def field_default(field_name):
    """NWScript's zero value for a struct field, by the PRC naming prefix."""
    prefix = field_name[:1]
    if prefix in ("n", "b", "i"):
        return 0
    if prefix == "f":
        return 0.0
    if prefix == "e":
        return Eff(())
    if prefix == "s":
        return ""
    if prefix == "o":
        return Obj("none")
    return Unk("field " + field_name)


class Machine:
    """Runs one script's main() under the given world."""

    MAX_STEPS = 60000
    MAX_DEPTH = 12

    def __init__(self, rel, world, handlers):
        self.functions, self.consts = nss.program(rel)
        self.world = world
        self.handlers = handlers
        self.trace = Trace()
        self.context = ()
        self.steps = 0
        self.depth = 0
        self.const_cache = {}
        self.area_iterated = set()

    # -- running
    def run(self):
        main = self.functions.get("main")
        if main is None:
            self.trace.gaps.append(("source: script has no main", "", ()))
            return self.trace
        try:
            self.call_user("main", [])
        except Budget:
            self.trace.gaps.append(("source: script too long to trace", "", ()))
        return self.trace

    def tick(self):
        self.steps += 1
        if self.steps > self.MAX_STEPS:
            raise Budget()

    def gap(self, tag, detail=""):
        self.trace.gaps.append((tag, detail, self.context))

    def call_user(self, name, args):
        fn = self.functions[name]
        if self.depth >= self.MAX_DEPTH:
            return Unk("recursion in " + name)
        scope = {}
        for i, (pname, default) in enumerate(fn["params"]):
            if i < len(args):
                scope[pname] = args[i]
            elif default is not None:
                scope[pname] = self.eval(default, [{}])
            else:
                scope[pname] = Unk("missing argument " + pname)
        self.depth += 1
        saved = self.context
        try:
            self.exec(fn["body"], [scope])
        except _Return as r:
            return r.value
        except (_Break, _Continue):
            pass
        finally:
            self.depth -= 1
            self.context = saved
        return None

    # -- names
    def lookup(self, name, scopes):
        for scope in reversed(scopes):
            if name in scope:
                return scope[name]
        if name in self.world.names:
            return self.world.names[name]
        if name in ("TRUE",):
            return 1
        if name in ("FALSE",):
            return 0
        if name == "OBJECT_SELF":
            return Obj("caster")
        if name == "OBJECT_INVALID":
            return Obj("none")
        if name in self.consts:
            if name not in self.const_cache:
                self.const_cache[name] = Unk("const cycle " + name)
                init = self.consts[name]
                if isinstance(init, tuple) and init and init[0] == "raw":
                    value = Sym(name)
                elif init is None:
                    value = 0
                else:
                    value = self.eval(init, [{}])
                self.const_cache[name] = value
            return self.const_cache[name]
        return Sym(name)

    def assign(self, target, value, scopes):
        if target[0] == "name":
            name = target[1]
            for scope in reversed(scopes):
                if name in scope:
                    scope[name] = value
                    return
            scopes[0][name] = value
            return
        if target[0] == "member":
            base = self.eval(target[1], scopes)
            if isinstance(base, Struct):
                base[target[2]] = value
            return
        # anything else (array index etc.) is ignored

    # -- statements
    def exec(self, node, scopes):
        self.tick()
        kind = node[0]
        if kind == "block":
            scopes.append({})
            try:
                for st in node[1]:
                    self.exec(st, scopes)
            finally:
                scopes.pop()
        elif kind == "decl":
            for name, init, typ in node[1]:
                if init is not None:
                    value = self.eval(init, scopes)
                else:
                    value = self.default(typ)
                scopes[-1][name] = value
        elif kind == "expr":
            self.eval(node[1], scopes, statement=True)
        elif kind == "if":
            self.exec_if(node, scopes)
        elif kind == "while":
            self.loop(node[1], node[2], None, scopes)
        elif kind == "for":
            scopes.append({})
            try:
                if node[1] is not None:
                    self.exec(node[1], scopes)
                self.loop(node[2], node[4], node[3], scopes)
            finally:
                scopes.pop()
        elif kind == "do":
            try:
                self.exec(node[1], scopes)
            except _Break:
                return
            except _Continue:
                pass
            self.loop(node[2], node[1], None, scopes)
        elif kind == "switch":
            self.exec_switch(node, scopes)
        elif kind == "return":
            raise _Return(None if node[1] is None else self.eval(node[1], scopes))
        elif kind == "break":
            raise _Break()
        elif kind == "continue":
            raise _Continue()

    def default(self, typ):
        if typ == "int":
            return 0
        if typ == "float":
            return 0.0
        if typ == "string":
            return ""
        if typ == "effect":
            return Eff(())
        if typ == "object":
            return Obj("none")
        if typ.startswith("struct"):
            return Struct()
        return Unk("uninitialised " + typ)

    def decide(self, value):
        """True, False, a tuple of checks, or an Unk."""
        if isinstance(value, Check):
            return (value,)
        if isinstance(value, Both):
            return value.checks
        if is_num(value):
            return bool(value)
        if isinstance(value, str):
            return bool(value)
        if isinstance(value, Obj):
            return value.role != "none"
        if isinstance(value, Unk):
            return value
        if isinstance(value, Sym):
            return Unk("engine constant " + value.name)
        if isinstance(value, Dice):
            return True
        return Unk("condition of type " + type(value).__name__)

    def exec_if(self, node, scopes):
        _, cond, then, other = node
        d = self.decide(self.eval(cond, scopes))
        if d is True:
            self.exec(then, scopes)
            return
        if d is False:
            if other is not None:
                self.exec(other, scopes)
            return
        if isinstance(d, tuple):
            then_ctx = d
            if len(d) == 1:
                else_ctx = (d[0].neg(),)
            else:
                else_ctx = (Check("not-all", d),)
        else:
            then_ctx = (Check("uncertain", d.reason),)
            else_ctx = (Check("uncertain", d.reason, True),)
        self.fork(then, then_ctx, other, else_ctx, scopes)

    def fork(self, a, actx, b, bctx, scopes):
        saved = self.context
        base = [_copy_scope(s) for s in scopes]
        returned = [False, False]
        for k, (branch, ctx) in enumerate(((a, actx), (b, bctx))):
            if k == 1:
                snap_a = [_copy_scope(s) for s in scopes]
                for s, orig in zip(scopes, base):
                    s.clear()
                    s.update(_copy_scope(orig))
            if branch is None:
                continue
            self.context = saved + ctx
            try:
                self.exec(branch, scopes)
            except _Return:
                returned[k] = True
            except (_Break, _Continue):
                pass
            finally:
                self.context = saved
        # Merge: values that differ between the branches become unknown,
        # except two idioms: an effect built in only one branch keeps that
        # branch's guard, and damage halved on a successful save.
        reason = self.describe(actx)
        for s, sa in zip(scopes, snap_a):
            for k in set(s) | set(sa):
                va, vb = sa.get(k, None), s.get(k, None)
                if _same(va, vb):
                    continue
                if isinstance(va, Struct) and isinstance(vb, Struct):
                    merged = Struct(vb)
                    for f in set(va) | set(vb):
                        fa = va[f] if f in va else field_default(f)
                        fb = vb[f] if f in vb else field_default(f)
                        if not _same(fa, fb):
                            merged[f] = _merge(fa, fb, actx, bctx, reason)
                        else:
                            merged[f] = fb
                    s[k] = merged
                else:
                    s[k] = _merge(va, vb, actx, bctx, reason)
        if returned[0] and returned[1]:
            raise _Return(Unk("return depends on " + reason))
        # Code after a branch that returned runs only in the other case.
        if returned[0]:
            self.context = self.context + bctx
        elif returned[1]:
            self.context = self.context + actx

    def describe(self, ctx):
        parts = []
        for c in ctx:
            if c.kind == "uncertain":
                parts.append(str(c.data))
            else:
                parts.append(c.kind)
        return ", ".join(parts)

    def loop(self, cond, body, step, scopes):
        for _ in range(64):
            d = True if cond is None else self.decide(self.eval(cond, scopes))
            if d is False:
                return
            if d is not True:
                # Undecidable loop: run the body once under that condition.
                ctx = d if isinstance(d, tuple) else (Check("uncertain", "loop: " + d.reason),)
                saved = self.context
                self.context = saved + ctx
                try:
                    self.exec(body, scopes)
                except (_Break, _Continue):
                    pass
                finally:
                    self.context = saved
                return
            try:
                self.exec(body, scopes)
            except _Break:
                return
            except _Continue:
                pass
            if step is not None:
                self.eval(step, scopes)
        self.gap("source: unbounded loop")

    def exec_switch(self, node, scopes):
        _, subject, cases = node
        value = self.eval(subject, scopes)
        matched = None
        if is_num(value):
            for i, (label, _) in enumerate(cases):
                if label == "default":
                    continue
                lv = self.eval(label, scopes)
                if lv == value:
                    matched = i
                    break
            if matched is None:
                for i, (label, _) in enumerate(cases):
                    if label == "default":
                        matched = i
        else:
            reason = value.reason if isinstance(value, Unk) else "switch on " + type(value).__name__
            saved = self.context
            self.context = saved + (Check("uncertain", reason),)
            try:
                for _, body in cases:
                    try:
                        for st in body:
                            self.exec(st, scopes)
                    except _Break:
                        pass
            finally:
                self.context = saved
            return
        if matched is None:
            return
        try:
            for _, body in cases[matched:]:
                for st in body:
                    self.exec(st, scopes)
        except _Break:
            pass

    # -- expressions
    def eval(self, node, scopes, statement=False):
        self.tick()
        kind = node[0]
        if kind == "num" or kind == "str":
            return node[1]
        if kind == "name":
            return self.lookup(node[1], scopes)
        if kind == "vector":
            return Unk("vector")
        if kind == "member":
            base = self.eval(node[1], scopes)
            if isinstance(base, Struct):
                if node[2] in base:
                    return base[node[2]]
                return self.struct_default(node[2])
            return Unk("member " + node[2])
        if kind == "call":
            return self.call(node[1], node[2], scopes, statement)
        if kind == "assign":
            op, target, value = node[1], node[2], node[3]
            v = self.eval(value, scopes)
            if op != "=":
                cur = self.eval(target, scopes)
                v = self.binop(op[:-1], cur, v)
            self.assign(target, v, scopes)
            return v
        if kind == "post":
            cur = self.eval(node[2], scopes)
            self.assign(node[2], self.binop(node[1][0], cur, 1), scopes)
            return cur
        if kind == "un":
            v = self.eval(node[2], scopes)
            op = node[1]
            if op == "!":
                if isinstance(v, Check):
                    return v.neg()
                d = self.decide(v)
                if d is True or d is False:
                    return int(not d)
                return Unk(d.reason if isinstance(d, Unk) else "negated conjunction")
            if op == "-":
                if is_num(v):
                    return -v
                return Unk("negation")
            if op == "+":
                return v
            if op == "~" and type(v) is int:
                return ~v
            return Unk("unary " + op)
        if kind == "cond":
            d = self.decide(self.eval(node[1], scopes))
            if d is True:
                return self.eval(node[2], scopes)
            if d is False:
                return self.eval(node[3], scopes)
            a, b = self.eval(node[2], scopes), self.eval(node[3], scopes)
            if a == b:
                return a
            return Unk("conditional value: " + (d.reason if isinstance(d, Unk) else "check"))
        if kind == "bin":
            op = node[1]
            if op in ("&&", "||"):
                return self.logic(op, node[2], node[3], scopes)
            return self.binop(op, self.eval(node[2], scopes), self.eval(node[3], scopes))
        return Unk("expression " + kind)

    def struct_default(self, field_name):
        return field_default(field_name)


    def logic(self, op, left, right, scopes):
        a = self.decide(self.eval(left, scopes))
        if op == "&&":
            if a is False:
                return 0
            b = self.decide(self.eval(right, scopes))
            if a is True:
                return self.undecide(b)
            if b is True:
                return self.undecide(a)
            if b is False:
                return 0
            if isinstance(a, tuple) and isinstance(b, tuple):
                return Both(a + b)
            return Unk(self.reason_of(a, b))
        if a is True:
            return 1
        b = self.decide(self.eval(right, scopes))
        if a is False:
            return self.undecide(b)
        if b is False:
            return self.undecide(a)
        if b is True:
            return 1
        return Unk("either of " + self.reason_of(a, b))

    def reason_of(self, a, b):
        for x in (a, b):
            if isinstance(x, Unk):
                return x.reason
        return "two checks"

    def undecide(self, d):
        if d is True:
            return 1
        if d is False:
            return 0
        if isinstance(d, tuple):
            return d[0] if len(d) == 1 else Both(d)
        return d

    def binop(self, op, a, b):
        if isinstance(a, Unk):
            return a
        if isinstance(b, Unk):
            return b
        if op == "+":
            return add(a, b)
        if op == "-":
            return add(a, b, -1)
        if op in ("==", "!="):
            if isinstance(a, Check) and b == 0:
                return a.neg() if op == "==" else a
            if isinstance(a, Check) and b in (1, True):
                return a if op == "==" else a.neg()
            if any(isinstance(x, Sym) and x.name.startswith("<") for x in (a, b)) and (
                    isinstance(a, (Sym, int)) and isinstance(b, (Sym, int))):
                # An ordinary-target sentinel differs from every named constant.
                return int((a == b) == (op == "=="))
            if isinstance(a, (Sym, Dice, Check)) or isinstance(b, (Sym, Dice, Check)):
                if a == b:
                    return int(op == "==")
                return Unk("comparison with " + (a.name if isinstance(a, Sym) else
                                                  b.name if isinstance(b, Sym) else "a roll"))
            if isinstance(a, Obj) and isinstance(b, Obj):
                if a.role == b.role and a.info == b.info:
                    return int(op == "==")
                roles = {a.role, b.role}
                if "none" in roles or roles == {"caster", "area"}:
                    # A creature in a hostile area loop is not the caster.
                    return int(op == "!=")
                if roles == {"caster", "target"}:
                    if getattr(self.world, "hostile", False):
                        return int(op == "!=")
                    return Unk("target is the caster")
                return Unk("object identity")
            try:
                return int((a == b) == (op == "=="))
            except Exception:
                return Unk("comparison")
        if op in ("<", ">", "<=", ">=") and type(b) is int and b == 0 and op in (">", ">=")                 and (isinstance(a, Dice) or type(a).__name__ == "Adjusted"):
            # "if (nDamage > 0)": zero damage is the engine's own outcome.
            return 1
        if op in ("<", ">", "<=", ">="):
            if isinstance(a, Check) and a.kind == "touch" and is_num(b):
                if (op, b) in ((">", 0), (">=", 1)):
                    return a
                if (op, b) in (("<", 1), ("<=", 0)):
                    return a.neg()
                return Unk("touch attack result compared with " + str(b))
            if is_num(a) and is_num(b):
                return int({"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op])
            return Unk(_why(a, b, "comparison"))
        if is_num(a) and is_num(b):
            try:
                if op == "*":
                    return a * b
                if op == "/":
                    if b == 0:
                        return Unk("division by zero")
                    if type(a) is int and type(b) is int:
                        q = abs(a) // abs(b)
                        return q if (a >= 0) == (b >= 0) else -q
                    return a / b
                if op == "%":
                    return a % b if b else Unk("modulo by zero")
                if type(a) is int and type(b) is int:
                    return {"|": a | b, "&": a & b, "^": a ^ b,
                            "<<": a << b, ">>": a >> b, ">>>": a >> b}[op]
            except (KeyError, TypeError, OverflowError):
                pass
            return Unk("operator " + op)
        if op == "|" and isinstance(a, Sym) and isinstance(b, Sym):
            return Sym(a.name + "|" + b.name)
        if op in ("&", "|") and (isinstance(a, Sym) or isinstance(b, Sym)):
            return Unk("flag constants")
        if op == "*" and isinstance(a, Dice) and b == 1:
            return a
        if op == "/" and b == 2 and isinstance(a, (Dice, int)):
            return Halved(a)
        return Unk(_why(a, b, "operator " + op))

    def call(self, name, arg_nodes, scopes, statement):
        handler = self.handlers.get(name)
        if handler is not None and not getattr(handler, "lazy", False):
            args = [self.eval(a, scopes) for a in arg_nodes]
            return handler(self, args)
        if handler is not None:
            return handler(self, arg_nodes, scopes)
        if name in self.functions:
            args = [self.eval(a, scopes) for a in arg_nodes]
            return self.call_user(name, args)
        args = [self.eval(a, scopes) for a in arg_nodes]
        self.trace.calls.append(name)
        return self.world.builtin(self, name, args, statement)
