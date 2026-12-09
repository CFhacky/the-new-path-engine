"""Building blocks for hand translations of Codex prose into engine rules.

A translation is an engine rule (scripts/abilities.py vocabulary) whose
numbers may be templates: "{expr}" is evaluated against the sheet's
parameters when the rule compiles (see expr.py). "{attack}" is the sheet's
melee attack bonus, "{dc}"-style sums such as "{13+str}" are the save DCs
the text states, and "{dice(1,6,level)}" writes a dice expression.

The functions below only assemble dictionaries; they read no source text.
"""

# The wielded weapon: the sheet's melee attack bonus, damage dice, damage
# bonus and critical profile (the same contract as prc8_tob).
WEAPON = dict(op="profile", accuracy="{attack}", dice="{dice}", bonus="{bonus}",
              critical="{critical}", multiplier="{multiplier}")
WEAPON_PARAMS = ["attack", "dice", "bonus", "critical", "multiplier"]


class Gap(str):
    """A row that does not translate: the reason, phrased like the other
    converters' gaps ("needs primitive: ...")."""


def gap(reason):
    return Gap(reason)


def _plus(template, n):
    if not n:
        return template
    inner = template[1:-1]
    return "{" + f"{inner}{'+' if n > 0 else '-'}{abs(n)}" + "}"


def hit(acc=0, extra=None, kind="physical", on_hit=(), bonus=0, touch=False, riders=(),
        offsets=None, ranged=False, max_range=None, damage_kind=None, confirm=0):
    """One attack with the wielded weapon. ``extra`` is extra damage of
    ``kind`` (a typed rider packet); ``on_hit`` effects follow a hit."""
    p = dict(WEAPON)
    p["accuracy"] = _plus(p["accuracy"], acc)
    p["bonus"] = _plus(p["bonus"], bonus)
    packets = list(riders)
    if extra is not None:
        packets.append(dict(kind=kind, value=extra))
    if packets:
        p["riders"] = packets
    if on_hit:
        p["on_hit"] = list(on_hit)
    if touch:
        p["touch"] = True
    if offsets is not None:
        p["offsets"] = offsets
    if ranged:
        p["ranged"] = True
    if max_range:
        p["max_range"] = max_range
    if damage_kind:
        p["damage_kind"] = damage_kind
    if confirm:
        p["confirm"] = confirm
    return p


def ray(dice, kind=None, attack="{ranged}", max_range=None, on_hit=(), sr=None, touch=True):
    """A ranged touch attack that deals ``dice`` (no weapon)."""
    p = dict(op="profile", accuracy=attack, dice=dice, bonus=0, ranged=True)
    if touch:
        p["touch"] = True
    if kind:
        p["damage_kind"] = kind
    if max_range:
        p["max_range"] = max_range
    if sr is not None:
        p["ray_cl"] = sr
        p["touch"] = True
    if on_hit:
        p["on_hit"] = list(on_hit)
    return p


def melee_touch(dice, kind=None, attack="{attack}", on_hit=()):
    p = dict(op="profile", accuracy=attack, dice=dice, bonus=0, touch=True)
    if kind:
        p["damage_kind"] = kind
    if on_hit:
        p["on_hit"] = list(on_hit)
    return p


def mod(stat, value, turns=1, until="start", other=False, save=None, dc=None, group=None,
        half=False, sr=None):
    e = dict(op="mod", stat=stat, value=value, until=until)
    if until != "encounter" and turns != 1:
        e["turns"] = turns
    if other:
        e["target"] = "other"
    if save:
        e.update(save=save, dc=dc)
        if half:
            e["half"] = True
    if sr is not None:
        e.update(sr=True, cl=sr)
    if group:
        e["group"] = group
    return e


def ability_damage(stat, value, save=None, dc=None, half=False):
    """Ability damage on the target (abilities.ABILITY_DAMAGE): stacks and
    lasts the encounter; a save may negate it or halve an even amount."""
    e = dict(op="mod", stat=stat, value=value, ability_damage=True, stack=True, until="encounter",
             target="other", group="ability_damage." + stat)
    if save:
        e.update(save=save, dc=dc)
        if half:
            e["half"] = True
    return e


def energy(value, kind="physical", save=None, dc=None, half=False, radius=None, cone=None,
           center="other", sr=None, max_range=None, packets=None):
    e = dict(op="energy", value=value, kind=kind, target="other")
    if save:
        e.update(save=save, dc=dc)
        if half:
            e["half"] = True
    if radius is not None:
        e.update(radius=radius, center=center)
    if cone:
        e["cone"] = cone
    if max_range and cone is None:
        e["max_range"] = max_range
    if packets:
        e["packets"] = packets
    if sr is not None:
        e.update(sr=True, cl=sr)
    return e


def dot(value, kind, rounds=None, group=None, save=None, dc=None, ends=None, now=False):
    """Damage over time on the target: ``value`` of ``kind`` at the start of
    each of its turns for ``rounds`` turns (abilities.validate_dot)."""
    e = dict(op="dot", target="other", value=value, kind=kind)
    if rounds is not None:
        e["rounds"] = rounds
    if save:
        e.update(save=save, dc=dc)
    if ends:
        e["ends"] = dict(ends)
    if now:
        e["now"] = True
    if group:
        e["group"] = group
    return e


def heal(value):
    return dict(op="heal", value=value)


def trip(bonus, follow):
    return dict(op="trip", bonus=bonus, target="other", follow=follow)


def check(dc, modifier, *effects):
    return dict(op="check", dc=dc, modifier=modifier, effects=list(effects))


# ---------------------------------------------------------------- conditions
# SRD 3.5 condition definitions, as modifiers. A condition with more than one
# modifier cannot share a single saving throw (each modifier would roll its
# own save), so the save-gated forms below are only the one-modifier ones.

def dazed(turns=1, save=None, dc=None, sr=None):
    # No actions, defenses kept (abilities.py DAZED).
    return mod("dazed", 1, turns=turns, until="end", other=True, save=save, dc=dc,
               group="daze.dazed", sr=sr)


def stunned(turns=1, save=None, dc=None, sr=None):
    # The engine's stun group: a stunned creature also loses its Dex bonus.
    return mod("skip", 1, turns=turns, until="end", other=True, save=save, dc=dc,
               group="stun.skip", sr=sr)


def dazzled(turns=10, save=None, dc=None, sr=None):
    return mod("accuracy", -1, turns=turns, until="end", other=True, save=save, dc=dc,
               group="dazzled.accuracy", sr=sr)


def shaken(turns=10):
    """No save: the two shaken penalties (attack, saves)."""
    out = [mod("accuracy", -2, turns=turns, until="end", other=True, group="shaken.accuracy")]
    out += [mod(s, -2, turns=turns, until="end", other=True, group="shaken." + s)
            for s in ("fort", "ref", "will")]
    return out


def sickened(turns=10):
    out = [mod("accuracy", -2, turns=turns, until="end", other=True, group="sickened.accuracy"),
           mod("bonus", -2, turns=turns, until="end", other=True, group="sickened.bonus")]
    out += [mod(s, -2, turns=turns, until="end", other=True, group="sickened." + s)
            for s in ("fort", "ref", "will")]
    return out


def self_mods(turns=1, until="start", **stats):
    return [mod(k, v, turns=turns, until=until) for k, v in stats.items()]


# ---------------------------------------------------------------- rule shapes

def strike(*effects, full_round=False, swift=False):
    rule = dict(time="swift" if swift else "main", prepared=True, effects=list(effects))
    if full_round:
        rule["full_round"] = True
    return rule


def boost(*effects):
    return dict(time="swift", prepared=True, effects=list(effects))


def stance(**stats):
    """A stance's fixed self modifiers, in force for the encounter."""
    return dict(time="initial", effects=[
        dict(op="mod", stat=k, value=v, until="encounter") for k, v in stats.items()])


def counter_ac(value):
    """Immediate action: a bonus to AC against an attack that would hit."""
    return dict(time="before", when="would_hit", prepared=True,
                effects=[dict(op="dodge_ac", value=value)])


def counter_replace_ac(value):
    """Immediate action: replace AC with a check result against one attack."""
    return dict(time="before", prepared=True, effects=[dict(op="replace_ac", value=value)])


def counter_save(value, save=None):
    rule = dict(time="pre_save", prepared=True, effects=[dict(op="save_bonus", value=value)])
    if save:
        rule["save_only"] = save
    return rule


def counter_reroll():
    return dict(time="save", prepared=True, effects=[dict(op="reroll")])


def action(time, *effects, cost=None, full_round=False, cooldown=None, provokes=None, **extra):
    """A manifested, spoken or invoked ability (powers, utterances,
    mysteries, vestige abilities)."""
    rule = dict(time=time, effects=list(effects))
    if cost:
        rule["cost"] = cost
    if full_round:
        rule["full_round"] = True
    if cooldown:
        rule["cooldown"] = cooldown
    if provokes:
        rule["provokes"] = provokes
    rule.update(extra)
    return rule


def passive(**stats):
    """Constant self modifiers (a shaped soulmeld, a bound vestige's passive
    benefit), in force for the encounter."""
    return stance(**stats)
