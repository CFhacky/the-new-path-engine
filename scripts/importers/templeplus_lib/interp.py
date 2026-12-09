"""Deterministic tracer for ToEE spell scripts (Python 2, TemplePlus API).

A spell script is never executed. Its handlers are walked as an AST with the
cast's caster level and save DC as the only concrete inputs, and every call
the TemplePlus API offers is given a fixed meaning:

    dice_new("1d6"); d.number = min(spell.caster_level, 10)   -> dice "10d6"
    t.obj.spell_damage(caster, D20DT_FIRE, d, ...)            -> damage
    t.obj.spell_damage_with_reduction(..., DAMAGE_REDUCTION_HALF, ...)
    t.obj.spell_damage_weaponlike(..., attack_result, ...)    -> damage
    t.obj.reflex_save_and_damage(caster, dc, D20_Save_Reduction_Half, ...)
    if t.obj.saving_throw_spell(dc, D20_Save_Will, ...):      -> save fork
    if spell.caster.perform_touch_attack(t.obj) & D20CAF_HIT: -> attack fork
    t.obj.condition_add_with_args("sp-X", spell.id, duration, a, b)
    t.obj.heal(caster, dice, ...)

The result is a trace: a list of events, with ``fork`` events holding the two
branches of a save or attack roll. Cosmetic calls (particles, floating text,
target-list bookkeeping) are dropped. Anything else that could change the
game -- a call the tracer does not know, a branch on a value it cannot
compute, a loop over an unknown collection -- raises Unsupported naming the
idiom, so nothing is guessed.
"""

import ast
import copy
import re


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


# --------------------------------------------------------------------------
# Python 2 to a parseable Python 3 AST (text rewrite of statement forms only)
# --------------------------------------------------------------------------

PRINT_LINE = re.compile(r"^(\s*)print\b(?!\s*\()(.*)$")
PRINT_INLINE = re.compile(r"^(.*?:\s*)print\b(?!\s*\().*$")
EXCEPT_COMMA = re.compile(r"^(\s*except\s+[^,:]+),\s*(\w+)\s*:")


def py2_source(text):
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw.lstrip(" \t")
        indent = raw[: len(raw) - len(stripped)].expandtabs(8)
        line = indent + stripped
        m = PRINT_LINE.match(line)
        if m:
            line = m[1] + "pass"
        else:
            m = PRINT_INLINE.match(line)
            if m and not line.lstrip().startswith("#") and '"' not in m[1] and "'" not in m[1]:
                line = m[1] + "pass"
        line = EXCEPT_COMMA.sub(r"\1 as \2:", line)
        line = line.replace("<>", "!=")
        lines.append(line)
    return "\n".join(lines)


def parse(text):
    try:
        return ast.parse(py2_source(text))
    except SyntaxError as exc:
        raise Unsupported("source: script does not parse", f"line {exc.lineno}") from None


# --------------------------------------------------------------------------
# Symbolic values
# --------------------------------------------------------------------------


class Sym:
    desc = "?"

    def __repr__(self):
        return f"<{type(self).__name__} {self.desc}>"


class Unknown(Sym):
    def __init__(self, desc):
        self.desc = desc


class Enum(Sym):
    """A toee module constant (D20DT_FIRE, D20_Save_Will, ...)."""

    def __init__(self, name):
        self.name = self.desc = name

    def __eq__(self, other):
        return isinstance(other, Enum) and other.name == self.name

    def __hash__(self):
        return hash(self.name)


class Flags(Sym):
    """Bitwise combination of constants, kept as a set of names."""

    def __init__(self, names):
        self.names = frozenset(names)
        self.desc = "|".join(sorted(self.names))


class SpellSym(Sym):
    desc = "spell"


class CasterSym(Sym):
    desc = "spell.caster"


class TargetList(Sym):
    desc = "spell.target_list"


class Entry(Sym):
    def __init__(self, who):
        self.who = who
        self.desc = f"target entry {who}"


class Target(Sym):
    def __init__(self, who):
        self.who = who
        self.desc = f"target {who}"


class Dice(Sym):
    def __init__(self, number, size, bonus=0):
        self.number, self.size, self.bonus = number, size, bonus
        self.desc = self.text()

    def text(self):
        for v in (self.number, self.size, self.bonus):
            if not isinstance(v, int) or isinstance(v, bool):
                raise Unsupported("idiom: dice from a value the tracer cannot compute", str(v))
        if self.number <= 0:
            raise Unsupported("idiom: dice with no dice", f"{self.number}d{self.size}")
        b = self.bonus
        return f"{self.number}d{self.size}" + (f"{b:+d}" if b else "")


class SaveRoll(Sym):
    def __init__(self, save, dc, flags, who):
        self.save, self.dc, self.flags, self.who = save, dc, flags, who
        self.desc = f"save {save}"


class Negated(Sym):
    def __init__(self, inner):
        self.inner = inner
        self.desc = "not " + inner.desc


class AttackRoll(Sym):
    def __init__(self, who):
        self.who = who
        self.desc = f"touch attack on {who}"


class AttackHit(Sym):
    def __init__(self, roll):
        self.roll = roll
        self.desc = "attack hit"


class Friendly(Sym):
    def __init__(self, who):
        self.who = who
        self.desc = f"target {who} is friendly"


# OpenTemple MonsterCategory and MonsterSubtype names
# (vendor/opentemple/Core/Systems/D20/MonsterCategory.cs:3-20,
# MonsterSubtype.cs:6-35): ToEE's mc_type_* and mc_subtype_* constants.
MONSTER_CATEGORIES = frozenset(
    "aberration animal beast construct dragon elemental fey giant humanoid magical_beast "
    "monstrous_humanoid ooze outsider plant shapechanger undead vermin".split())
MONSTER_SUBTYPES = frozenset(
    "air aquatic extraplanar cold chaotic demon devil dwarf earth electricity elf evil fire formian "
    "gnoll gnome goblinoid good guardinal half_orc halfling human lawful incorporeal orc reptilian "
    "slaadi water".split())


TYPE_FACTS = "__creature_type_facts__"


class TypeTest(Sym):
    """is_category_type / is_category_subtype on one creature, or an any-of
    of them (spell_utils.checkCategoryType, scr/spell_utils.py:284)."""

    def __init__(self, who, types=(), subtypes=()):
        self.who, self.types, self.subtypes = who, tuple(types), tuple(subtypes)
        self.desc = f"creature type of {who}"

    def match(self):
        out = {}
        if self.types:
            out["types"] = sorted(set(self.types))
        if self.subtypes:
            out["subtypes"] = sorted(set(self.subtypes))
        return out


def type_test(who, kinds, prefix, names):
    """TypeTest from mc_type_* / mc_subtype_* constants, or None."""
    out = []
    for k in kinds:
        if not isinstance(k, Enum) or not k.name.startswith(prefix) or k.name[len(prefix):] not in names:
            return None
        out.append(k.name[len(prefix):])
    return out or None


class Added(Sym):
    """Result of condition_add*: taken as success (the target is not immune;
    immunity is the engine's own check)."""

    desc = "condition added"


class DamageSaved(Sym):
    desc = "reflex_save_and_damage result"


class Builtin(Sym):
    def __init__(self, name):
        self.name = self.desc = name


class Func(Sym):
    def __init__(self, node):
        self.node = node
        self.desc = "def " + node.name


class Method(Sym):
    def __init__(self, owner, name):
        self.owner, self.name = owner, name
        self.desc = f"{getattr(owner, 'desc', owner)}.{name}"


class ModuleSym(Sym):
    def __init__(self, name):
        self.name = self.desc = name


# Calls with no effect on the fight: presentation, logging, bookkeeping.
COSMETIC = {
    "particles", "particles_end", "particles_kill", "sound", "sound_local_obj", "float_mesfile_line",
    "float_text_line", "float_line", "spell_end", "remove_target", "remove_list", "remove_spell",
    "remove_spell_mod", "obj_set_int", "create_history_freeform", "create_history_from_id",
    "anim_goal_push", "anim_goal_interrupt", "fade", "shake", "append", "add_to_initiative",
    "spell_remove", "float_combat_line", "turn_towards",
}
# Pure reads: the value is unknown but asking has no effect.
PURE = {
    "stat_level_get", "is_category_type", "is_category_subtype", "d20_query", "d20_query_has_spell_condition",
    "d20_query_with_data", "obj_get_int", "obj_get_obj", "get_initiative", "distance_to", "has_feat",
    "leader_get", "is_friendly", "item_worn_at", "item_find", "has_los", "get_size", "get_category_type",
    "is_unconscious", "has_met", "critter_get_alignment", "saving_throw_spell_query", "spell_get_menu_arg",
    "get_base_attack_bonus", "skill_level_get", "group_list", "obj_get_spell", "is_active_combatant",
    "d20_query_test_data", "ability_score_get", "hit_dice_num",
}
DAMAGE = {"spell_damage", "spell_damage_with_reduction", "spell_damage_weaponlike", "damage",
          "damage_with_reduction"}
BUILTINS = {"min", "max", "int", "abs", "len", "range", "str", "float", "round", "list", "dice_new",
            "bool"}
NAMED_CONSTANTS = re.compile(r"^(?:[A-Z][A-Z0-9_]*|D20[A-Za-z0-9_]*|mc_[a-z_0-9]+|stat_[a-z_0-9]+|"
                             r"obj_f_[a-z_0-9]+|obj_t_[a-z_0-9]+|spell_[a-z_0-9]+|feat_[a-z_0-9]+|bonus_type_[a-z_]+|"
                             r"skill_[a-z_]+|ET_\w+|EK_\w+)$")


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Tracer:
    """Walks one script's handlers. ``inputs`` holds the cast's concrete
    values: caster_level, dc, spell_level."""

    def __init__(self, module, inputs):
        self.module = module
        self.inputs = inputs
        self.globals = {}
        self.functions = {}
        self.opaque = []
        self.depth = 0
        for node in module.body:
            if isinstance(node, ast.FunctionDef):
                self.functions[node.name] = node
            elif isinstance(node, ast.Assign):
                try:
                    value = self.eval(node.value, {})
                except Unsupported:
                    value = Unknown("module value")
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        self.globals[t.id] = value

    # -- entry -------------------------------------------------------------

    def handler(self, name, args):
        node = self.functions.get(name)
        if node is None:
            return None
        env = {"spell.duration": self.inputs.get("duration", 0)}
        params = [a.arg for a in node.args.args]
        for p, v in zip(params, args):
            env[p] = v
        trace = []
        try:
            self.block(node.body, env, trace)
        except Return:
            pass
        return trace, env

    # -- statements ----------------------------------------------------------

    def block(self, body, env, trace):
        for n, stmt in enumerate(body):
            if isinstance(stmt, ast.If) and self.type_branch(stmt, body[n + 1:], env, trace):
                return
            self.stmt(stmt, env, trace)

    @staticmethod
    def known_type(test, env):
        """True / False when the path's earlier type branches decide test."""
        for fact, outcome in env.get(TYPE_FACTS, ()):
            if fact.who != test.who:
                continue
            if fact.match() == test.match():
                return outcome
            # A creature has one type: a matched type-only test excludes
            # every other type-only test.
            if outcome and not fact.subtypes and not test.subtypes and not (
                    set(fact.types) & set(test.types)):
                return False
        return None

    def type_branch(self, s, rest, env, trace):
        """A branch on the target's creature type traces each side together
        with the rest of its block, on its own copy of the state: Searing
        Light (Spell412) sets the dice size on one side and rolls after the
        branch. True when it handled the statement and the rest."""
        names = {getattr(n, "attr", None) or getattr(n, "id", None) for n in ast.walk(s.test)}
        if not names & {"is_category_type", "is_category_subtype", "checkCategoryType",
                        "isLivingCreature"}:
            return False
        probe = []
        value = self.truth(s.test, env, probe)
        if probe:
            raise Unsupported("idiom: effect inside a creature type test")
        if not (isinstance(value, TypeTest) or (isinstance(value, Negated)
                                                and isinstance(value.inner, TypeTest))):
            return False
        matched, other = s.body, s.orelse
        if isinstance(value, Negated):
            matched, other = other, matched
            value = value.inner
        known = self.known_type(value, env)
        if known is not None:
            # Decided by an enclosing branch on this path.
            self.block(list(matched if known else other) + list(rest), env, trace)
            return True
        sides = []
        for body, outcome in ((matched, True), (other, False)):
            sub_env = {k: copy.copy(v) if isinstance(v, Dice) else v for k, v in env.items()}
            sub_env[TYPE_FACTS] = env.get(TYPE_FACTS, ()) + ((value, outcome),)
            sub = []
            try:
                self.block(list(body) + list(rest), sub_env, sub)
            except Return:
                raise Unsupported("idiom: return inside a creature type branch") from None
            sides.append((sub, sub_env))
        (a, env_a), (b, env_b) = sides
        trace.append(dict(event="fork", kind="type", who=value.who, match=value.match(), yes=a, no=b))
        # A name first bound on one side only (Searing Light's
        # undead_vulnerable) can be read later only on that side's path;
        # anywhere else the script would raise NameError.
        only_a = {k: v for k, v in env_a.items() if k not in env and k not in env_b}
        only_b = {k: v for k, v in env_b.items() if k not in env and k not in env_a}
        self.merge(env, env_a, env_b)
        env.update(only_a)
        env.update(only_b)
        return True

    def stmt(self, s, env, trace):
        if isinstance(s, (ast.Pass, ast.Import, ast.ImportFrom, ast.Global)):
            return
        if isinstance(s, ast.Expr):
            self.eval(s.value, env, trace)
            return
        if isinstance(s, ast.Assign):
            value = self.eval(s.value, env, trace)
            for t in s.targets:
                self.assign(t, value, env)
            return
        if isinstance(s, ast.AugAssign):
            cur = self.eval(s.target, env, trace)
            value = self.binop(s.op, cur, self.eval(s.value, env, trace))
            self.assign(s.target, value, env)
            return
        if isinstance(s, ast.If):
            self.branch(s, env, trace)
            return
        if isinstance(s, ast.For):
            self.loop(s, env, trace)
            return
        if isinstance(s, ast.Return):
            raise Return(self.eval(s.value, env, trace) if s.value is not None else None)
        if isinstance(s, ast.Try):
            self.block(s.body, env, trace)
            self.block(s.orelse, env, trace)
            self.block(s.finalbody, env, trace)
            return
        if isinstance(s, ast.FunctionDef):
            env[s.name] = Func(s)
            return
        if isinstance(s, ast.While):
            raise Unsupported("idiom: while loop")
        if isinstance(s, ast.Delete):
            return
        raise Unsupported("idiom: statement " + type(s).__name__)

    def assign(self, t, value, env):
        if isinstance(t, ast.Name):
            env[t.id] = value
            return
        if isinstance(t, ast.Attribute):
            owner = self.eval(t.value, env)
            if isinstance(owner, SpellSym):
                if t.attr == "duration":
                    env["spell.duration"] = value
                    return
                if t.attr in ("duration_remaining", "num_of_projectiles", "spell_radius"):
                    env["spell." + t.attr] = value
                    return
                raise Unsupported("idiom: set spell." + t.attr)
            if isinstance(owner, Dice):
                if t.attr in ("number", "num"):
                    owner.number = value
                elif t.attr in ("size", "sides"):
                    owner.size = value
                elif t.attr == "bonus":
                    owner.bonus = value
                else:
                    raise Unsupported("idiom: set dice." + t.attr)
                return
            if isinstance(owner, Entry) and t.attr in ("partsys_id",):
                return
            if isinstance(owner, Entry) and t.attr == "obj":
                raise Unsupported("idiom: retarget a spell target")
            raise Unsupported("idiom: set attribute " + t.attr)
        if isinstance(t, (ast.Tuple, ast.List)):
            if isinstance(value, (tuple, list)) and len(value) == len(t.elts):
                for sub, v in zip(t.elts, value):
                    self.assign(sub, v, env)
                return
            raise Unsupported("idiom: unpack an unknown value")
        if isinstance(t, ast.Subscript):
            return
        raise Unsupported("idiom: assignment target " + type(t).__name__)

    def truth(self, test, env, trace):
        value = self.eval(test, env, trace)
        return value

    def branch(self, s, env, trace):
        value = self.truth(s.test, env, trace)
        if isinstance(value, Added):
            value = True
        if isinstance(value, (SaveRoll, AttackHit)) or (
                isinstance(value, Negated) and isinstance(value.inner, (SaveRoll, AttackHit))):
            saved_or_hit, other = s.body, s.orelse
            if isinstance(value, Negated):
                saved_or_hit, other = other, saved_or_hit
                value = value.inner
            a = self.fork_branch(saved_or_hit, env)
            b = self.fork_branch(other, env)
            kind = "save" if isinstance(value, SaveRoll) else "attack"
            trace.append(dict(event="fork", kind=kind, roll=value if kind == "save" else value.roll,
                              yes=a[0], no=b[0]))
            self.merge(env, a[1], b[1])
            return
        if isinstance(value, Friendly) or (isinstance(value, Negated)
                                           and isinstance(value.inner, Friendly)):
            # The engine's targeted and area effects reach enemies only: the
            # friendly branch must do nothing, the other branch is the spell.
            friendly, hostile = s.body, s.orelse
            if isinstance(value, Negated):
                friendly, hostile = hostile, friendly
            a = self.fork_branch(friendly, env)
            if a[0]:
                raise Unsupported("needs primitive: buff on allies in an area")
            self.block(hostile, env, trace)
            return
        if isinstance(value, DamageSaved):
            a = self.fork_branch(s.body, env)
            b = self.fork_branch(s.orelse, env)
            if a[0] or b[0]:
                raise Unsupported("idiom: effects branch on a reflex_save_and_damage result")
            self.merge(env, a[1], b[1])
            return
        if isinstance(value, Sym) and not isinstance(value, (Enum, Dice, Flags, Builtin, Func)):
            if "is_category_type" in value.desc or "is_category_subtype" in value.desc or (
                    "checkCategoryType" in value.desc or "isLivingCreature" in value.desc
                    or "creature type of" in value.desc):
                raise Unsupported("needs primitive: creature-type target restriction")
            if "hit_dice_num" in value.desc:
                raise Unsupported("needs primitive: Hit Dice limit")
            if "item_worn_at" in value.desc or "item_find" in value.desc:
                raise Unsupported("needs primitive: equipped item check")
            if "spell_get_menu_arg" in value.desc:
                raise Unsupported("needs cast parameter: radial menu choice")
            raise Unsupported("idiom: branch on " + value.desc)
        self.block(s.body if value else s.orelse, env, trace)

    def fork_branch(self, body, env):
        sub_env = dict(env)
        sub = []
        try:
            self.block(body, sub_env, sub)
        except Return:
            raise Unsupported("idiom: return inside a save or attack branch") from None
        return sub, sub_env

    @staticmethod
    def merge(env, a, b):
        for k in set(a) | set(b):
            va, vb = a.get(k), b.get(k)
            if va is vb or (type(va) is type(vb) and not isinstance(va, Sym) and va == vb):
                env[k] = va
            else:
                env[k] = Unknown(f"{k} set differently by a save or attack branch")

    def loop(self, s, env, trace):
        it = self.eval(s.iter, env, trace)
        if isinstance(it, TargetList):
            self.assign(s.target, Entry("each"), env)
            self.block(s.body, env, trace)
            return
        if isinstance(it, (list, tuple, range)):
            items = list(it)
            if len(items) > 200:
                raise Unsupported("idiom: long loop")
            for v in items:
                self.assign(s.target, v, env)
                self.block(s.body, env, trace)
            return
        raise Unsupported("idiom: loop over " + getattr(it, "desc", type(it).__name__))

    # -- expressions -----------------------------------------------------------

    def eval(self, n, env, trace=None):
        if trace is None:
            trace = []
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            return self.name(n.id, env)
        if isinstance(n, ast.Attribute):
            return self.attr(self.eval(n.value, env, trace), n.attr, env)
        if isinstance(n, ast.BinOp):
            return self.binop(n.op, self.eval(n.left, env, trace), self.eval(n.right, env, trace))
        if isinstance(n, ast.UnaryOp):
            v = self.eval(n.operand, env, trace)
            if isinstance(n.op, ast.Not):
                if isinstance(v, (SaveRoll, AttackHit, Friendly, TypeTest)):
                    return Negated(v)
                if isinstance(v, Negated):
                    return v.inner
                if isinstance(v, Added):
                    return False
                if isinstance(v, Sym):
                    return Unknown("not " + v.desc)
                return not v
            if isinstance(v, Sym):
                return Unknown("unary " + v.desc)
            return -v if isinstance(n.op, ast.USub) else (+v if isinstance(n.op, ast.UAdd) else ~v)
        if isinstance(n, ast.BoolOp):
            values = []
            for v in n.values:
                value = self.eval(v, env, trace)
                values.append(value)
                if not isinstance(value, Sym) and (
                        (isinstance(n.op, ast.And) and not value)
                        or (isinstance(n.op, ast.Or) and value)):
                    if all(not isinstance(x, Sym) for x in values):
                        return value
                    break
            if any(isinstance(v, Sym) for v in values):
                syms = [v for v in values if isinstance(v, Sym)]
                if len(values) == 1:
                    return values[0]
                if isinstance(n.op, ast.Or) and len(values) == len(n.values) and all(
                        isinstance(v, TypeTest) and v.who == values[0].who for v in values):
                    # "undead or plant or ooze" (OpenTemple Sunburst.cs:60): any-of.
                    return TypeTest(values[0].who, [t for v in values for t in v.types],
                                    [t for v in values for t in v.subtypes])
                return Unknown("boolean of " + ", ".join(s.desc for s in syms))
            out = values[0]
            for v in values[1:]:
                out = (out and v) if isinstance(n.op, ast.And) else (out or v)
            return out
        if isinstance(n, ast.Compare):
            left = self.eval(n.left, env, trace)
            for op, right_node in zip(n.ops, n.comparators):
                right = self.eval(right_node, env, trace)
                if isinstance(left, Sym) or isinstance(right, Sym):
                    if (isinstance(left, Enum) and left.name in ("caster.name", "target.name")
                            and isinstance(right, int)) or (
                            isinstance(right, Enum) and right.name in ("caster.name", "target.name")
                            and isinstance(left, int)):
                        # A player character is never one of the named NPCs.
                        if not isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                            return Unknown("compare caster.name")
                        ok = isinstance(op, (ast.NotEq, ast.NotIn))
                    elif isinstance(left, Enum) and left.name in ("caster.name", "target.name") and isinstance(
                            right, (list, tuple)) and isinstance(op, (ast.In, ast.NotIn)):
                        ok = isinstance(op, ast.NotIn)
                    elif {type(left), type(right)} == {Target, CasterSym} or (
                            isinstance(left, Target) and isinstance(right, Target)):
                        same = self.same_creature(left, right)
                        if not isinstance(op, (ast.Eq, ast.NotEq, ast.Is, ast.IsNot)):
                            return Unknown("compare creatures")
                        ok = same if isinstance(op, (ast.Eq, ast.Is)) else not same
                    elif isinstance(left, Enum) and isinstance(right, Enum):
                        ok = (left == right) if isinstance(op, (ast.Eq, ast.Is)) else (
                            left != right) if isinstance(op, (ast.NotEq, ast.IsNot)) else None
                        if ok is None:
                            return Unknown("compare constants")
                    else:
                        sym = left if isinstance(left, Sym) else right
                        return Unknown("comparison with " + sym.desc)
                else:
                    ok = {
                        ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b,
                        ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b,
                        ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
                        ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
                        ast.Is: lambda a, b: a is b, ast.IsNot: lambda a, b: a is not b,
                    }[type(op)](left, right)
                if not ok:
                    return False
                left = right
            return True
        if isinstance(n, ast.Call):
            return self.call(n, env, trace)
        if isinstance(n, (ast.List, ast.Tuple)):
            vals = [self.eval(e, env, trace) for e in n.elts]
            return vals if isinstance(n, ast.List) else tuple(vals)
        if isinstance(n, ast.Dict):
            return {}
        if isinstance(n, ast.Subscript):
            base = self.eval(n.value, env, trace)
            index = self.eval(n.slice, env, trace)
            if isinstance(base, TargetList):
                if isinstance(index, int):
                    return Entry(index)
                raise Unsupported("idiom: target list index " + getattr(index, "desc", str(index)))
            if isinstance(base, (list, tuple, str)) and isinstance(index, int):
                try:
                    return base[index]
                except IndexError:
                    raise Unsupported("idiom: index out of range") from None
            return Unknown("subscript of " + getattr(base, "desc", type(base).__name__))
        if isinstance(n, ast.IfExp):
            test = self.eval(n.test, env, trace)
            if isinstance(test, Sym):
                raise Unsupported("idiom: conditional expression on " + test.desc)
            return self.eval(n.body if test else n.orelse, env, trace)
        if isinstance(n, ast.JoinedStr):
            return Unknown("formatted string")
        raise Unsupported("idiom: expression " + type(n).__name__)

    def same_creature(self, a, b):
        """Engine targeting: area and single-target effects reach enemies,
        never the caster; a personal spell's only target is the caster."""
        whos = {x.who if isinstance(x, Target) else "caster" for x in (a, b)}
        if len(whos) == 1:
            return True
        if "caster" in whos:
            return bool(self.inputs.get("target_is_caster")) and 0 in whos
        return False

    def name(self, ident, env):
        if ident in env:
            return env[ident]
        if ident in self.globals:
            return self.globals[ident]
        if ident in self.functions:
            return Func(self.functions[ident])
        if ident in ("True", "False", "None"):
            return {"True": True, "False": False, "None": None}[ident]
        if ident in BUILTINS:
            return Builtin(ident)
        if ident in ("game", "spell_utils", "tpdp", "utilities", "random", "math", "utils_toee"):
            return ModuleSym(ident)
        if ident == "OBJ_HANDLE_NULL":
            return None
        if NAMED_CONSTANTS.match(ident):
            return Enum(ident)
        return Unknown("name " + ident)

    def attr(self, owner, name, env):
        if isinstance(owner, SpellSym):
            if name == "caster_level":
                return self.inputs["caster_level"]
            if name == "dc":
                return self.inputs["dc"]
            if name == "spell_level":
                return self.inputs["spell_level"]
            if name == "caster":
                return CasterSym()
            if name == "target_list":
                return TargetList()
            if name == "duration":
                return env.get("spell.duration", 0)
            if name in ("id", "spell_id"):
                return Enum("spell.id")
            if name in ("target_loc", "target_loc_off_x", "target_loc_off_y", "target_loc_full"):
                return Unknown("spell." + name)
            if name in ("spell_end", "spell_remove", "spell_get_menu_arg", "summon_monsters",
                        "is_object_selected", "update_spell"):
                return Method(owner, name)
            return Unknown("spell." + name)
        if isinstance(owner, CasterSym) and name == "type":
            return Enum("obj_t_pc")
        if isinstance(owner, CasterSym) and name == "name":
            return Enum("caster.name")
        if isinstance(owner, Target) and name == "name":
            # A prototype number (Searing Light's undead_list, Spell412): the
            # engine's creatures are never one of ToEE's named prototypes.
            return Enum("target.name")
        if isinstance(owner, Entry):
            if name == "obj":
                return Target(owner.who)
            if name == "partsys_id":
                return Unknown("partsys")
            return Unknown("entry." + name)
        if isinstance(owner, (Target, CasterSym, TargetList, Dice, ModuleSym, Unknown)) or (
            isinstance(owner, list)
        ):
            if isinstance(owner, Dice) and name in ("number", "num", "size", "sides", "bonus"):
                return {"number": owner.number, "num": owner.number, "size": owner.size,
                        "sides": owner.size, "bonus": owner.bonus}[name]
            return Method(owner, name)
        if isinstance(owner, str):
            return Method(owner, name)
        if isinstance(owner, Enum):
            return Unknown(owner.name + "." + name)
        return Unknown("attribute " + name)

    def binop(self, op, a, b):
        if isinstance(op, ast.BitAnd):
            if isinstance(a, AttackRoll) and isinstance(b, Enum) and b.name == "D20CAF_HIT":
                return AttackHit(a)
            if isinstance(a, AttackRoll):
                raise Unsupported("idiom: attack result flag " + getattr(b, "desc", str(b)))
        if isinstance(op, ast.BitOr) and isinstance(a, (Enum, Flags)) and isinstance(b, (Enum, Flags)):
            names = (a.names if isinstance(a, Flags) else {a.name}) | (
                b.names if isinstance(b, Flags) else {b.name})
            return Flags(names)
        if isinstance(a, AttackRoll) and isinstance(op, ast.BitOr):
            return a
        if isinstance(a, Sym) or isinstance(b, Sym):
            sym = a if isinstance(a, Sym) else b
            return Unknown("arithmetic on " + sym.desc)
        if isinstance(op, ast.Add):
            return a + b
        if isinstance(op, ast.Sub):
            return a - b
        if isinstance(op, ast.Mult):
            return a * b
        if isinstance(op, ast.Div):
            # Python 2: integer division of ints floors.
            if isinstance(a, int) and isinstance(b, int):
                return a // b
            return a / b
        if isinstance(op, ast.FloorDiv):
            return a // b
        if isinstance(op, ast.Mod):
            if isinstance(a, str):
                return a % b
            return a % b
        if isinstance(op, ast.Pow):
            return a ** b
        if isinstance(op, ast.BitAnd):
            return a & b
        if isinstance(op, ast.BitOr):
            return a | b
        raise Unsupported("idiom: operator " + type(op).__name__)

    # -- calls -----------------------------------------------------------------

    def call(self, n, env, trace):
        fn = self.eval(n.func, env, trace)
        args = [self.eval(a, env, trace) for a in n.args]
        kwargs = {k.arg: self.eval(k.value, env, trace) for k in n.keywords}
        if isinstance(fn, Builtin):
            return self.builtin(fn.name, args)
        if isinstance(fn, Func):
            return self.inline(fn.node, args, env, trace)
        if isinstance(fn, Method):
            return self.method(fn.owner, fn.name, args, kwargs, env, trace)
        helper = fn.desc[5:] if isinstance(fn, Unknown) and fn.desc.startswith("name ") else (
            fn.name if isinstance(fn, Method) and isinstance(fn.owner, ModuleSym)
            and fn.owner.name == "spell_utils" else None)
        if helper in ("checkCategoryType", "isLivingCreature") and args and isinstance(
                args[0], (Target, CasterSym)):
            who = self.who(args[0])
            if helper == "isLivingCreature":
                # spell_utils.py:291-296: not a construct, not undead.
                return Negated(TypeTest(who, ["construct", "undead"]))
            kinds = type_test(who, args[1:], "mc_type_", MONSTER_CATEGORIES)
            if kinds:
                return TypeTest(who, kinds)
        if isinstance(fn, Unknown) and fn.desc == "name open":
            raise Unsupported("idiom: reads a data file (summon tables)")
        if isinstance(fn, Unknown) and fn.desc.startswith("name "):
            raise Unsupported("idiom: call to " + fn.desc[5:])
        raise Unsupported("idiom: call to " + getattr(fn, "desc", type(fn).__name__))

    def builtin(self, name, args):
        if name == "dice_new":
            text = args[0] if args else None
            if not isinstance(text, str):
                raise Unsupported("idiom: dice_new from a computed string")
            m = re.fullmatch(r"\s*(\d+)d(\d+)\s*(?:([+-])\s*(\d+))?\s*", text)
            if not m:
                raise Unsupported("idiom: dice text " + text)
            bonus = int(m[4] or 0) * (-1 if m[3] == "-" else 1)
            return Dice(int(m[1]), int(m[2]), bonus)
        if any(isinstance(a, Sym) for a in args):
            sym = next(a for a in args if isinstance(a, Sym))
            return Unknown(f"{name}() of {sym.desc}")
        fn = {"min": min, "max": max, "int": int, "abs": abs, "len": len, "range": range,
              "str": str, "float": float, "round": round, "list": list, "bool": bool}[name]
        return fn(*args)

    def inline(self, node, args, env, trace):
        if self.depth > 6:
            raise Unsupported("idiom: deep recursion")
        sub = dict(env)
        for p, v in zip([a.arg for a in node.args.args], args):
            sub[p] = v
        self.depth += 1
        try:
            self.block(node.body, sub, trace)
            result = None
        except Return as r:
            result = r.value
        finally:
            self.depth -= 1
        if "spell.duration" in sub:
            env["spell.duration"] = sub["spell.duration"]
        return result

    def who(self, obj):
        if isinstance(obj, Target):
            return obj.who
        if isinstance(obj, CasterSym):
            return "caster"
        raise Unsupported("idiom: effect on " + getattr(obj, "desc", type(obj).__name__))

    def method(self, owner, name, args, kwargs, env, trace):
        if isinstance(owner, str):
            if name == "format":
                return Unknown("formatted string")
            raise Unsupported("idiom: str." + name)
        if isinstance(owner, list):
            if name == "append":
                owner.append(args[0] if args else None)
                return None
            if name in ("remove", "extend", "insert"):
                return None
            raise Unsupported("idiom: list." + name)
        if isinstance(owner, ModuleSym):
            if owner.name == "game" and name in COSMETIC:
                return Unknown("partsys")
            if owner.name == "game" and name in ("random_range",):
                raise Unsupported("idiom: game.random_range")
            if owner.name == "game" and name in ("obj_create",):
                return Unknown("spell object from game.obj_create")
            if owner.name == "game" and name in ("get_obj_list_vicinity", "obj_list_vicinity",
                                                  "obj_list_range", "obj_list_cone"):
                return Unknown("game." + name)
            raise Unsupported(f"idiom: {owner.name}.{name}")
        if isinstance(owner, SpellSym):
            if name in ("spell_end", "spell_remove", "update_spell", "is_object_selected"):
                return None
            if name == "summon_monsters":
                raise Unsupported("idiom: summon_monsters")
            return Unknown("spell." + name + "()")
        if isinstance(owner, TargetList):
            if name in ("remove_target", "remove_list", "remove_list_by_obj"):
                return None
            if name in ("add_target", "add_list"):
                raise Unsupported("idiom: targets added by the script")
            return Unknown("target_list." + name + "()")
        if isinstance(owner, (Target, CasterSym)):
            return self.creature(owner, name, args, kwargs, env, trace)
        if isinstance(owner, Unknown):
            if name in COSMETIC:
                return None
            if name in PURE:
                return Unknown(f"{owner.desc}.{name}()")
            if name in DAMAGE or name.startswith("condition_add") or name in ("heal", "healsubdual"):
                raise Unsupported(f"idiom: {name} on {owner.desc}")
            raise Unsupported(f"idiom: {owner.desc}.{name}")
        if isinstance(owner, Dice):
            raise Unsupported("idiom: dice." + name)
        raise Unsupported("idiom: method " + name)

    def creature(self, owner, name, args, kwargs, env, trace):
        who = self.who(owner)
        if name in COSMETIC:
            return None
        if name == "is_friendly":
            return Friendly(who)
        if name in ("is_category_type", "is_category_subtype"):
            # OpenTemple ScriptExtensions.cs:1048-1058: the category is equal,
            # the subtype flag is set.
            subtype = name == "is_category_subtype"
            kinds = type_test(who, args[:1], "mc_subtype_" if subtype else "mc_type_",
                              MONSTER_SUBTYPES if subtype else MONSTER_CATEGORIES)
            if kinds:
                return TypeTest(who, *(([], kinds) if subtype else (kinds, [])))
        if name == "leader_get" and isinstance(owner, CasterSym):
            return None
        if name in PURE:
            return Unknown(f"{owner.desc}.{name}()")
        if name in ("saving_throw_spell", "saving_throw"):
            dc, save = args[0], args[1]
            flags = args[2] if len(args) > 2 else None
            return SaveRoll(save, dc, flags, who)
        if name == "perform_touch_attack":
            if not isinstance(owner, CasterSym):
                raise Unsupported("idiom: touch attack by a target")
            return AttackRoll(self.who(args[0]))
        if name == "reflex_save_and_damage":
            # (attacker, dc, reduction, descriptor flags, dice, damage type, power, action, id)
            dc, reduction, flags, dice, dtype = args[1], args[2], args[3], args[4], args[5]
            trace.append(dict(event="damage", who=who, dice=self.dice_text(dice), type=dtype,
                              save=("D20_Save_Reflex", dc, reduction, flags), reduction=100))
            return DamageSaved()
        if name in DAMAGE:
            if name in ("damage", "damage_with_reduction"):
                raise Unsupported("idiom: obj." + name + " (non-spell damage)")
            dtype, dice = args[1], args[2]
            reduction = 100
            attack = None
            if name == "spell_damage_with_reduction":
                reduction = args[4]
            elif name == "spell_damage_weaponlike":
                reduction = args[4]
                attack = args[7] if len(args) > 7 else None
            trace.append(dict(event="damage", who=who, dice=self.dice_text(dice), type=dtype,
                              reduction=reduction, weaponlike=name == "spell_damage_weaponlike"))
            return None
        if name in ("condition_add_with_args", "condition_add"):
            cname = args[0] if args else None
            if not isinstance(cname, str):
                raise Unsupported("idiom: condition name not a literal")
            trace.append(dict(event="condition", who=who, name=cname, args=list(args[1:])))
            return Added()
        if name in ("heal", "healsubdual"):
            dice = args[1] if len(args) > 1 else None
            trace.append(dict(event="heal", who=who, dice=self.dice_text(dice),
                              subdual=name == "healsubdual"))
            return None
        raise Unsupported(f"idiom: {owner.desc}.{name}")

    @staticmethod
    def dice_text(dice):
        if isinstance(dice, Dice):
            return dice.text()
        if isinstance(dice, int) and not isinstance(dice, bool):
            return dice
        raise Unsupported("idiom: damage amount not dice", getattr(dice, "desc", str(dice)))


def has_body(text, handler):
    """Whether a handler does more than pass (print lines are dropped)."""
    for node in parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name == handler:
            return any(not isinstance(s, ast.Pass) for s in node.body)
    return False


HANDLERS = ("OnBeginSpellCast", "OnSpellEffect", "OnBeginProjectile", "OnEndProjectile",
            "OnBeginRound", "OnEndSpellCast", "OnAreaOfEffectHit", "OnSpellStruck")


def trace(text, *, caster_level, dc, spell_level, projectile, target_is_caster=False):
    """Trace a spell script at one cast. Returns dict(cast=[...], round=[...],
    duration=rounds). ``cast`` holds OnSpellEffect then, for projectile
    spells, OnEndProjectile for the first target."""
    module = parse(text)
    inputs = dict(caster_level=caster_level, dc=dc, spell_level=spell_level,
                  target_is_caster=target_is_caster)
    t = Tracer(module, inputs)
    spell = SpellSym()
    events = []
    env = {"spell.duration": 0}
    result = t.handler("OnSpellEffect", [spell])
    if result:
        events += result[0]
        env = result[1]
    if projectile and "OnEndProjectile" in t.functions:
        t.inputs["duration"] = env.get("spell.duration", 0)
        result = t.handler("OnEndProjectile", [spell, Unknown("projectile"), 0])
        events += result[0]
        env = result[1]
    per_round = []
    for name in ("OnBeginRound", "OnAreaOfEffectHit", "OnSpellStruck"):
        result = t.handler(name, [spell])
        if result:
            per_round += result[0]
    return dict(cast=events, round=per_round, duration=env.get("spell.duration", 0),
                functions=sorted(t.functions))
