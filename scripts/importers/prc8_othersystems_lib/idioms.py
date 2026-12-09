"""Idiom mappings from traced NWScript applications to engine effects
(scripts/abilities.py vocabulary). Each mapping is general code over a
constructor or guard, never a per-entry rule; anything without a mapping
raises Unsupported naming the missing primitive.
"""

from .trace import Dice, Loc, Obj, SaveHalf, Sym, Unk, is_num
from .world import Adjusted

try:
    from .. import _skill_ids as skill_ids
except ImportError:
    import _skill_ids as skill_ids


class Unsupported(ValueError):
    """A traced effect with no engine primitive. ``tag`` names it."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


ENERGY = {
    "DAMAGE_TYPE_FIRE": "fire",
    "DAMAGE_TYPE_COLD": "cold",
    "DAMAGE_TYPE_ACID": "acid",
    "DAMAGE_TYPE_ELECTRICAL": "electricity",
    "DAMAGE_TYPE_SONIC": "sonic",
    "DAMAGE_TYPE_DIVINE": "divine",
    # NWN "magical" damage is 3.5 untyped damage: no energy resistance or DR
    # applies, which is what an engine energy packet of an unresisted kind does.
    "DAMAGE_TYPE_MAGICAL": "untyped",
}
TOUCH_KINDS = {"acid", "cold", "electricity", "fire", "force", "sonic"}
PHYSICAL = {"DAMAGE_TYPE_BLUDGEONING", "DAMAGE_TYPE_PIERCING", "DAMAGE_TYPE_SLASHING"}
DAMAGE_TYPE_NAMES = {
    "DAMAGE_TYPE_NEGATIVE": "negative energy",
    "DAMAGE_TYPE_POSITIVE": "positive energy",
}
SAVES = {"SAVING_THROW_FORT": "fort", "SAVING_THROW_REFLEX": "ref", "SAVING_THROW_WILL": "will",
         1: "fort", 2: "ref", 3: "will"}
SAVE_GROUPS = {"SAVING_THROW_ALL": ("fort", "ref", "will"), 0: ("fort", "ref", "will")}
SAVE_GROUPS.update({k: (v,) for k, v in SAVES.items()})
# NWN radius constants (metres) at their 3.5 sizes.
RADIUS_FEET = {
    "RADIUS_SIZE_SMALL": 5, "RADIUS_SIZE_MEDIUM": 10, "RADIUS_SIZE_LARGE": 15,
    "RADIUS_SIZE_HUGE": 20, "RADIUS_SIZE_GARGANTUAN": 25, "RADIUS_SIZE_COLOSSAL": 30,
}
VISUAL = {"EffectVisualEffect", "EffectBeam", "EffectIcon"}
ABILITY_STATS = {"ABILITY_STRENGTH": "str", "ABILITY_DEXTERITY": "dex", "ABILITY_CONSTITUTION": "con",
                 "ABILITY_INTELLIGENCE": "int", "ABILITY_WISDOM": "wis", "ABILITY_CHARISMA": "cha",
                 0: "str", 1: "dex", 2: "con", 3: "int", 4: "wis", 5: "cha"}

# Constructors with no engine primitive, by the D35E converter's gap names
# where one exists.
GAP_TAGS = {
    "EffectMovementSpeedIncrease": "speed modifier",
    "EffectMovementSpeedDecrease": "speed modifier",
    "EffectTemporaryHitpoints": "temporary hit points",
    "EffectRegenerate": "fast healing",
    "EffectSpellResistanceIncrease": "spell resistance modifier",
    "EffectSpellResistanceDecrease": "spell resistance modifier",
    "EffectDamageResistance": "energy resistance",
    "EffectDamageReduction": "damage reduction",
    "EffectDamageImmunityIncrease": "damage immunity percentage",
    "EffectDamageImmunityDecrease": "damage vulnerability percentage",
    "EffectImmunity": "immunity",
    "EffectSpellImmunity": "spell immunity",
    "EffectSpellLevelAbsorption": "spell immunity",
    "EffectUltravision": "senses",
    "EffectDarkvision": "senses",
    "EffectSeeInvisible": "senses",
    "EffectTrueSeeing": "senses",
    "EffectInvisibility": "invisibility",
    "EffectSanctuary": "sanctuary",
    "EffectEthereal": "ethereal",
    "EffectCutsceneGhost": "pass through creatures",
    "EffectSummonCreature": "summon creature",
    "EffectAreaOfEffect": "persistent area effect",
    "EffectBonusFeat": "bonus feat ability",
    "EffectNegativeLevel": "negative levels",
    "EffectMissChance": "miss chance on own attacks",
    "EffectPolymorph": "shape change",
    "EffectSpellFailure": "spell failure",
    "EffectSilence": "condition silenced",
    "EffectHaste": "haste",
    "EffectSlow": "condition slowed",
    "EffectKnockdown": "condition knocked prone",
    "EffectDeath": "instant death",
    "EffectModifyAttacks": "extra attacks",
    "EffectDisease": "disease",
    "EffectPoison": "poison",
    "EffectDispelMagicAll": "dispel magic",
    "EffectDispelMagicBest": "dispel magic",
}
CONDITIONS = {
    "EffectStunned", "EffectParalyze", "EffectCutsceneParalyze", "EffectFrightened",
    "EffectBlindness", "EffectDeaf", "EffectConfused", "EffectCharmed", "EffectDominated",
    "EffectCutsceneDominated", "EffectSleep", "EffectEntangle", "EffectPetrify",
    "EffectCutsceneImmobilize", "EffectTurned", "EffectCurse",
}


def _name(x):
    return x.name if isinstance(x, Sym) else x


def _reason(x):
    return x.reason if isinstance(x, Unk) else type(x).__name__


def integer(x, what):
    if type(x) is int:
        return x
    if type(x) is float and x.is_integer():
        return int(x)
    raise Unsupported(what + " not a fixed number", _reason(x) if not is_num(x) else str(x))


def damage_bonus(x):
    name = _name(x)
    if type(name) is int and 1 <= name <= 5:
        return name
    if isinstance(name, str):
        tail = name.removeprefix("DAMAGE_BONUS_")
        if tail.isdigit():
            return int(tail)
        if name.startswith("DAMAGE_BONUS_"):
            raise Unsupported("dice damage modifier", name)
    if type(name) is int:
        raise Unsupported("damage bonus code", str(name))
    raise Unsupported("damage modifier not a fixed number", _reason(x))


def generic_damage_type(t):
    """True for an omitted, untyped or physical EffectDamageIncrease type."""
    if t is None:
        return True
    name = _name(t)
    if not isinstance(name, str):
        return False
    parts = set(name.split("|"))
    return parts <= PHYSICAL | {"DAMAGE_TYPE_MAGICAL", "DAMAGE_TYPE_BASE_WEAPON"}


def mods_of(ctor, args):
    """[(stat, value)] for a modifier constructor, or raise Unsupported."""
    def arg(i):
        return args[i] if len(args) > i else None

    if ctor in ("EffectACIncrease", "EffectACDecrease"):
        sign = 1 if ctor.endswith("Increase") else -1
        vs = _name(arg(2))
        if vs not in (None, "AC_VS_DAMAGE_TYPE_ALL"):
            raise Unsupported("AC modifier against one damage type", str(vs))
        return [("ac", sign * integer(arg(0), "AC modifier"))]
    if ctor in ("EffectAttackIncrease", "EffectAttackDecrease"):
        sign = 1 if ctor.endswith("Increase") else -1
        hand = _name(arg(1))
        if hand not in (None, "ATTACK_BONUS_MISC"):
            raise Unsupported("attack modifier for one hand", str(hand))
        return [("accuracy", sign * integer(arg(0), "attack modifier"))]
    if ctor in ("EffectDamageIncrease", "EffectDamageDecrease"):
        sign = 1 if ctor.endswith("Increase") else -1
        if not generic_damage_type(arg(1)):
            raise Unsupported("typed damage modifier on attacks", str(_name(arg(1))))
        value = damage_bonus(arg(0)) if ctor.endswith("Increase") else integer(
            arg(0), "damage modifier")
        return [("bonus", sign * value)]
    if ctor in ("EffectSavingThrowIncrease", "EffectSavingThrowDecrease"):
        sign = 1 if ctor.endswith("Increase") else -1
        versus = _name(arg(2))
        if versus not in (None, "SAVING_THROW_TYPE_ALL", "SAVING_THROW_TYPE_NONE"):
            raise Unsupported("save modifier against one effect type", str(versus))
        which = _name(arg(0))
        stats = SAVE_GROUPS.get(which)
        if stats is None:
            raise Unsupported("save modifier for save " + str(which))
        value = sign * integer(arg(1), "save modifier")
        return [(s, value) for s in stats]
    if ctor in ("EffectSkillIncrease", "EffectSkillDecrease"):
        # EffectSkillIncrease/Decrease(nSkill, nValue): a skills.2da row or
        # SKILL_* constant, SKILL_ALL_SKILLS for every skill (_skill_ids).
        sign = 1 if ctor.endswith("Increase") else -1
        try:
            name = skill_ids.prc8(_name(arg(0)))
        except skill_ids.UnknownSkill as exc:
            raise Unsupported(exc.tag) from None
        return [(skill_ids.stat(name), sign * integer(arg(1), "skill modifier"))]
    if ctor in ("EffectAbilityIncrease", "EffectAbilityDecrease"):
        # nwscript.nss EffectAbilityIncrease(nAbility, nModifyBy): one score's
        # ability modifier (abilities.py ABILITIES).
        sign = 1 if ctor.endswith("Increase") else -1
        stat = ABILITY_STATS.get(_name(arg(0)))
        if stat is None:
            raise Unsupported("ability score modifier", str(_name(arg(0))))
        return [(stat, sign * integer(arg(1), "ability modifier"))]
    if ctor == "EffectDazed":
        # nwscript EffectDazed: no actions, no AC change, the engine's
        # "dazed" modifier (abilities.DAZED).
        return [("dazed", 1)]
    if ctor == "EffectConcealment":
        miss = _name(arg(1))
        if miss not in (None, "MISS_CHANCE_TYPE_NORMAL"):
            raise Unsupported("concealment against one attack kind", str(miss))
        # A miss chance on the holder (prc_inc_effect.nss:414-418), the
        # engine's "concealment" modifier (abilities.CONCEALMENT_MOD).
        return [("concealment", integer(arg(0), "concealment"))]
    return None


def gap_for(ctor):
    if ctor in GAP_TAGS:
        return GAP_TAGS[ctor]
    if ctor in CONDITIONS:
        return "condition " + ctor[len("Effect"):].replace("Cutscene", "").lower()
    if ctor.startswith("Effect"):
        return "effect " + ctor[len("Effect"):]
    return "call " + ctor


def ranges(spell, level):
    """Feet for the spells.2da Range letter (PRC uses the 3.5 bands)."""
    letter = (spell or {}).get("Range")
    if letter == "S":
        return 25 + 5 * (level // 2)
    if letter == "M":
        return 100 + 10 * level
    if letter == "L":
        return 400 + 40 * level
    if letter in ("P", "T"):
        return None
    raise Unsupported("range " + str(letter))


def context_of(app):
    """Split an application's guards into touch, SR and save, or refuse."""
    touch = sr = save = None
    for c in app.context:
        if c.kind == "uncertain":
            raise Unsupported("unresolved condition", str(c.data))
        if c.kind == "later":
            raise Unsupported("effect repeated in later rounds")
        if c.kind == "not-all":
            raise Unsupported("effect when one of several checks fails")
        if c.kind == "touch":
            if c.negated:
                raise Unsupported("effect on a missed touch attack")
            touch = c.data
        elif c.kind == "sr":
            if not c.negated:
                raise Unsupported("effect when spell resistance stops the spell")
            sr = True
        elif c.kind == "save":
            if not c.negated:
                raise Unsupported("effect on a successful save")
            if save is not None:
                raise Unsupported("two saving throws against one effect")
            save = c.data
    return touch, sr, save


def save_fields(save):
    which, versus, dc, _ = save
    stat = SAVES.get(_name(which))
    if stat is None:
        raise Unsupported("saving throw " + str(_name(which)))
    return dict(save=stat, dc=integer(dc, "save DC"))


def duration_fields(app):
    kind = app.duration[0]
    if kind == "permanent":
        return dict(until="encounter")
    if kind == "instant":
        raise Unsupported("instant modifier")
    seconds = app.duration[1]
    if type(seconds) is float and seconds == 9999.0:
        # PRC's "until the soulmeld or pact ends" duration.
        return dict(until="encounter")
    if not is_num(seconds):
        raise Unsupported("duration not a fixed number", _reason(seconds))
    rounds = seconds / 6.0
    if not float(rounds).is_integer() or rounds < 1:
        raise Unsupported("duration not whole rounds", str(seconds))
    return dict(until="end", turns=int(rounds))


def target_of(app, meta):
    t = app.target
    if isinstance(t, Obj):
        if t.role == "caster":
            return "self", None
        if t.role == "target":
            # Hostile when spells.2da says so, or when the script itself
            # rolls an attack, SR or a save against the target.
            if meta["hostile"] or any(c.kind in ("touch", "sr", "save") for c in app.context):
                return "other", None
            if meta["self_target"]:
                return "self", None
            raise Unsupported("buff on another creature")
        if t.role == "area":
            return "other", t.info
        if t.role == "item":
            raise Unsupported("effect on an item")
    if isinstance(t, Loc):
        raise Unsupported("effect placed at a location")
    raise Unsupported("effect target " + _reason(t))


def area_fields(info, meta):
    shape, size, loc, _ = info
    shape = _name(shape)
    feet = RADIUS_FEET.get(_name(size))
    if feet is None and isinstance(_name(size), str) and _name(size).startswith("FEET:"):
        feet = int(_name(size)[5:])
    if feet is None:
        raise Unsupported("area size", str(_name(size)))
    center = loc.role if isinstance(loc, Loc) else None
    if shape == "SHAPE_SPHERE":
        if center == "caster":
            return dict(radius=feet)
        if center == "target":
            reach = ranges(meta["spell"], meta["level"])
            if reach is None:
                return dict(radius=feet)
            return dict(radius=feet, center="other", max_range=reach)
        raise Unsupported("area centre " + str(center))
    if shape in ("SHAPE_SPELLCONE", "SHAPE_CONE"):
        return dict(cone=feet)
    raise Unsupported("area shape " + str(shape))


def damage_effect(amount, dtype, touch, sr, save, area, meta):
    name = _name(dtype) if dtype is not None else "DAMAGE_TYPE_MAGICAL"
    if name in ENERGY:
        kind = ENERGY[name]
    elif name in PHYSICAL:
        kind = "physical"
    else:
        raise Unsupported("damage type " + DAMAGE_TYPE_NAMES.get(name, str(name)))
    half = False
    if isinstance(amount, Adjusted):
        if save is not None:
            raise Unsupported("two saving throws against one effect")
        half = True
        save = (Sym("SAVING_THROW_REFLEX"), None, amount.dc, None)
        amount = amount.value
    elif isinstance(amount, SaveHalf):
        if save is not None:
            raise Unsupported("two saving throws against one effect")
        half = True
        save = amount.check.data
        amount = amount.value
    if isinstance(amount, Dice):
        value = amount.text()
        if value is None:
            raise Unsupported("damage dice pool", repr(amount))
    elif type(amount) is int:
        value = amount
    else:
        raise Unsupported("damage amount", _reason(amount))
    level = meta["level"]
    if touch:
        if area:
            raise Unsupported("attack roll with an area")
        if save is not None:
            raise Unsupported("touch attack with a saving throw")
        if not isinstance(value, str):
            raise Unsupported("flat touch damage")
        e = dict(op="profile", accuracy=meta["attack"], dice=value, touch=True, fury=False)
        if kind != "physical":
            if kind not in TOUCH_KINDS:
                raise Unsupported(kind + " damage on a touch attack")
            e["damage_kind"] = kind
        if touch == "ranged":
            reach = ranges(meta["spell"], level)
            if reach is None:
                raise Unsupported("ranged touch without range")
            e.update(ranged=True, max_range=reach, shoot_into_melee=True)
            if sr:
                e["ray_cl"] = level
        elif sr:
            raise Unsupported("spell resistance on a melee touch attack")
        return e, "touch"
    e = dict(op="energy", value=value, kind=kind, target="other")
    if sr:
        e.update(sr=True, cl=level)
    if save is not None:
        e.update(save_fields(save))
        if half:
            e["half"] = True
    if area:
        e.update(area_fields(area, meta))
        return e, "area"
    reach = ranges(meta["spell"], level)
    if reach is None:
        raise Unsupported("touch spell with a save and no attack roll")
    e["max_range"] = reach
    return e, "single"


def cancel_pairs(atoms):
    """Drop XIncrease/XDecrease pairs with identical arguments (PRC links
    such a pair as a placeholder effect that changes nothing)."""
    out = list(atoms)
    changed = True
    while changed:
        changed = False
        for i, (c, a) in enumerate(out):
            if c.endswith("Increase"):
                twin = (c[: -len("Increase")] + "Decrease", a)
                if twin in out:
                    out.pop(i)
                    out.remove(twin)
                    changed = True
                    break
    return out


def _atom_effects(ctor, args, app, target, area, touch, sr, save, meta, index):
    """Engine effects for one traced effect constructor."""
    if ctor == "EffectDamage":
        if target == "self":
            raise Unsupported("damage to the caster")
        if app.duration[0] != "instant":
            raise Unsupported("damage over a duration")
        e, delivery = damage_effect(args[0] if args else None,
                                    args[1] if len(args) > 1 else None,
                                    touch, sr, save, area, meta)
        return [e], delivery
    if ctor == "EffectHeal":
        if target != "self":
            raise Unsupported("healing another creature")
        if area or touch or sr or save:
            raise Unsupported("healing with an attack, save or area")
        amount = args[0] if args else None
        value = amount.text() if isinstance(amount, Dice) else amount
        if not (isinstance(value, str) or type(value) is int):
            raise Unsupported("healing amount", _reason(amount))
        return [dict(op="heal", value=value)], None
    mods = mods_of(ctor, args)
    if mods is None:
        raise Unsupported(gap_for(ctor))
    if area:
        raise Unsupported("modifier over an area")
    if touch:
        raise Unsupported("modifier delivered by a touch attack")
    out = []
    for stat, value in mods:
        e = dict(op="mod", stat=stat, value=value,
                 group=f"{meta['group']}.{stat}.{index + len(out)}")
        e.update(duration_fields(app))
        if target == "other":
            e["target"] = "other"
        if sr:
            e.update(sr=True, cl=meta["level"])
        if save is not None:
            e.update(save_fields(save))
        out.append(e)
    return out, None


def compile_applications(trace, meta, collect=None):
    """Engine effects for a trace. ``meta``: world, spell (spells.2da row),
    level, attack, hostile, self_target, passive, group.

    Raises Unsupported at the first gap; with ``collect`` (a list) records
    every gap tag instead and keeps going, so a report can say which entries
    a single new primitive would unlock."""
    def fail(exc):
        if collect is None:
            raise exc
        collect.append(exc.tag)

    for tag, detail, _ in trace.gaps:
        fail(Unsupported(tag, detail))
    effects = []
    deliveries = set()
    for app in trace.applications:
        atoms = cancel_pairs([(c, a) for c, a in app.effect.atoms if c not in VISUAL])
        if not atoms:
            continue
        try:
            touch, sr, save = context_of(app)
            target, area = target_of(app, meta)
        except Unsupported as exc:
            fail(exc)
            continue
        for ctor, args in atoms:
            try:
                out, delivery = _atom_effects(ctor, args, app, target, area, touch, sr, save,
                                              meta, len(effects))
            except Unsupported as exc:
                fail(exc)
                continue
            if delivery:
                deliveries.add(delivery)
            effects.extend(out)
    checks = []
    if not effects and not (collect):
        if any(c.startswith(("SetLocal", "SetPersistant")) for c in trace.calls) or getattr(
                meta["world"], "marker_feat", False):
            checks.append("source: effect implemented in other scripts (state flag or feat)")
        else:
            checks.append("source: script applies no combat effect")
    if sum("save" in e for e in effects) > 1:
        checks.append("one saving throw shared by several effects")
    if sum(bool(e.get("sr")) for e in effects) > 1:
        checks.append("one spell resistance roll shared by several effects")
    if sum(e["op"] == "profile" for e in effects) > 1:
        checks.append("several attack rolls in one use")
    if meta["passive"] and any(e["op"] != "mod" or e.get("target") == "other" for e in effects):
        checks.append("bind-time effect that is not a modifier on the binder")
    for tag in checks:
        fail(Unsupported(tag))
    return effects, deliveries
