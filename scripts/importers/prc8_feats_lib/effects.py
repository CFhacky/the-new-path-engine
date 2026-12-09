"""Find what PRC8's scripts do for a feat and map it onto engine effects.

Two script paths give a feat its effect:

* **Passive.** The PRC re-evaluates a character's feats through
  ``EvalPRCFeats`` (include/prc_inc_function.nss), which runs prc_feats.nss
  and other scripts. Every ``if`` whose condition tests ``GetHasFeat(FEAT_X)``
  in code reachable from there is a *site* for feat X, and the statements in
  its body are what the feat does.
* **Activated.** A feat.2da row with a SPELLID runs that spells.2da row's
  ImpactScript.

Each statement is mapped through the idiom tables below. They are hand-written
mappings of NWScript calls to engine operations (for example
``SetCompositeBonus(oSkin, tag, N, ITEM_PROPERTY_AC_BONUS)`` is an AC modifier
of N); they are code, not per-feat rules. A statement with no mapping is a gap
named after the call, primitive or idiom that is missing.
"""

from collections import defaultdict
from functools import lru_cache
import re

from . import nss, source

try:
    from .. import _skill_ids as skill_ids
except ImportError:
    import _skill_ids as skill_ids

ROOTS = (("include/prc_inc_function.nss", "EvalPRCFeats"),)
MAX_HOPS = 4

# --------------------------------------------------------------------------
# Idiom tables
# --------------------------------------------------------------------------

SAVE_BASE = {"IP_CONST_SAVEBASETYPE_FORTITUDE": ("fort",), "IP_CONST_SAVEBASETYPE_WILL": ("will",),
             "IP_CONST_SAVEBASETYPE_REFLEX": ("ref",)}
SAVE_UNIVERSAL = {"IP_CONST_SAVEVS_UNIVERSAL": ("fort", "ref", "will")}
SAVING_THROW = {"SAVING_THROW_ALL": ("fort", "ref", "will"), "SAVING_THROW_FORT": ("fort",),
                "SAVING_THROW_REFLEX": ("ref",), "SAVING_THROW_WILL": ("will",)}
SAVE_TYPE_ANY = {"SAVING_THROW_TYPE_ALL", "SAVING_THROW_TYPE_NONE"}
PHYSICAL = {"DAMAGE_TYPE_BLUDGEONING", "DAMAGE_TYPE_PIERCING", "DAMAGE_TYPE_SLASHING",
            "DAMAGE_TYPE_BASE_WEAPON"}

PRIM = "needs primitive: "
IP_GAPS = {
    "ITEM_PROPERTY_ABILITY_BONUS": PRIM + "ability-score modifier",
    "ITEM_PROPERTY_DECREASED_ABILITY_SCORE": PRIM + "ability-score modifier",
    "ITEM_PROPERTY_REGENERATION": PRIM + "fast healing",
    "ITEM_PROPERTY_TURN_RESISTANCE": PRIM + "turn resistance",
    "ITEM_PROPERTY_SPELL_RESISTANCE": PRIM + "spell resistance modifier",
    "ITEM_PROPERTY_DAMAGE_REDUCTION": PRIM + "damage reduction",
    "ITEM_PROPERTY_DAMAGE_RESISTANCE": PRIM + "energy resistance",
    "ITEM_PROPERTY_IMMUNITY_MISC": PRIM + "immunity",
    "ITEM_PROPERTY_IMMUNITY_DAMAGE_TYPE": PRIM + "damage immunity",
    "ITEM_PROPERTY_IMMUNITY_SPELL_SCHOOL": PRIM + "immunity",
    "ITEM_PROPERTY_ENHANCEMENT_BONUS": PRIM + "weapon enhancement",
    "ITEM_PROPERTY_ATTACK_BONUS_VS_RACIAL_GROUP": PRIM + "bonus against a creature type",
    "ITEM_PROPERTY_AC_BONUS_VS_RACIAL_GROUP": PRIM + "bonus against a creature type",
    "ITEM_PROPERTY_DAMAGE_BONUS": PRIM + "typed damage bonus",
    "ITEM_PROPERTY_ARCANE_SPELL_FAILURE": PRIM + "arcane spell failure",
    "ITEM_PROPERTY_BONUS_SPELL_SLOT_OF_LEVEL_N": PRIM + "spell slots",
}
EFFECT_GAPS = {
    "EffectAbilityIncrease": PRIM + "ability-score modifier",
    "EffectAbilityDecrease": PRIM + "ability-score modifier",
    "EffectMovementSpeedIncrease": PRIM + "speed modifier",
    "EffectMovementSpeedDecrease": PRIM + "speed modifier",
    "EffectImmunity": PRIM + "immunity",
    "EffectDamageResistance": PRIM + "energy resistance",
    "EffectDamageReduction": PRIM + "damage reduction",
    "EffectDamageImmunityIncrease": PRIM + "damage immunity",
    "EffectSpellResistanceIncrease": PRIM + "spell resistance modifier",
    "EffectRegenerate": PRIM + "fast healing",
    "EffectTemporaryHitpoints": PRIM + "temporary hit points",
    "EffectUltravision": PRIM + "senses",
    "EffectSeeInvisible": PRIM + "senses",
    "EffectTrueSeeing": PRIM + "senses",
    "EffectDarkVision": PRIM + "senses",
    "EffectSilence": PRIM + "silence",
    "EffectHaste": PRIM + "haste",
    "EffectInvisibility": PRIM + "invisibility",
    "EffectSanctuary": PRIM + "sanctuary",
    "EffectMissChance": PRIM + "miss chance",
    "EffectSpellImmunity": PRIM + "immunity",
    "EffectAreaOfEffect": PRIM + "area aura",
    "EffectHeal": PRIM + "healing",
    "EffectDamage": PRIM + "damage",
    "EffectDamageShield": PRIM + "damage shield",
    "EffectModifyAttacks": PRIM + "extra attacks",
    "EffectPolymorph": PRIM + "polymorph",
    "EffectSummonCreature": PRIM + "summon",
    "EffectTurnResistanceIncrease": PRIM + "turn resistance",
    "EffectSpellLevelAbsorption": PRIM + "spell absorption",
    "EffectBonusFeat": "needs idiom: bonus feat grant",
    "VersusAlignmentEffect": PRIM + "bonus only against an alignment",
    "VersusRacialTypeEffect": PRIM + "bonus only against a creature type",
    "VersusTrapEffect": PRIM + "bonus only against traps",
}
PASSTHROUGH = {"SupernaturalEffect", "ExtraordinaryEffect", "MagicalEffect", "TagEffect",
               "UnyieldingEffect", "EffectLinkEffects"}
NOOP_CALLS = {
    "FloatingTextStringOnCreature", "SendMessageToPC", "DoDebug", "SpeakString",
    "PrintString", "FloatingTextStrRefOnCreature", "SendMessageToPCByStrRef",
}
VALUE_GAPS = {
    "GetAbilityModifier": PRIM + "ability-score modifier value",
    "GetAbilityScore": PRIM + "ability-score modifier value",
    "GetLevelByClass": "needs idiom: class-level scaling",
    "GetHitDice": "needs idiom: character-level scaling",
    "GetCharacterLevel": "needs idiom: character-level scaling",
    "GetSkillRank": "needs idiom: skill-rank scaling",
    "GetLocalInt": "needs idiom: script state read elsewhere",
    "GetPersistantLocalInt": "needs idiom: script state read elsewhere",
}
CONDITION_GAPS = {
    "GetAlignmentGoodEvil": "alignment", "GetAlignmentLawChaos": "alignment",
    "GetItemInSlot": "equipment", "GetBaseItemType": "equipment", "GetBaseAC": "equipment",
    "GetRunningEvent": "event hook", "GetLevelByClass": "class level",
    "GetHitDice": "character level", "GetGender": "gender", "GetRacialType": "creature type",
    "GetSkillRank": "skill ranks", "GetAbilityModifier": "ability score",
    "GetIsObjectValid": "equipment", "GetLocalInt": "script state",
    "GetPersistantLocalInt": "script state", "GetPRCSwitch": "module switch",
}
DAMAGE_BONUS = {f"DAMAGE_BONUS_{n}": n for n in range(1, 21)}
DAMAGE_BONUS_DICE = {"DAMAGE_BONUS_1d4", "DAMAGE_BONUS_1d6", "DAMAGE_BONUS_1d8",
                     "DAMAGE_BONUS_1d10", "DAMAGE_BONUS_1d12", "DAMAGE_BONUS_2d4",
                     "DAMAGE_BONUS_2d6", "DAMAGE_BONUS_2d8", "DAMAGE_BONUS_2d10",
                     "DAMAGE_BONUS_2d12"}


class Gap(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag, self.detail = tag, detail


# --------------------------------------------------------------------------
# Script graph
# --------------------------------------------------------------------------


SCRIPT_DIRS = ("scripts", "spells", "newspellbook", "psionics", "epicspellscripts", "racescripts")


def script_rel(name):
    for folder in SCRIPT_DIRS:
        rel = folder + "/" + name.lower() + ".nss"
        if source.pinned(rel):
            return rel
    return None


@lru_cache(maxsize=1)
def references():
    """{name: [files]} for every GetHasFeat(name) in any vendored script."""
    out = defaultdict(list)
    for rel in sorted(source.upstream()["files"]):
        rel = rel.removeprefix(source.TRUNK_REL)
        if not rel.endswith(".nss") or rel.split("/")[0] not in SCRIPT_DIRS + ("include",):
            continue
        for name in dict.fromkeys(_FEAT.findall(source.script(rel))):
            out[name].append(rel)
    return out


_EXEC = re.compile(r'ExecuteScript\(\s*"(\w+)"')
_FEAT = re.compile(r"GetHasFeat\(\s*(FEAT_\w+|\w+)")


@lru_cache(maxsize=1)
def sites():
    """{feat constant: [site]} for feats tested on the passive path.

    A site is dict(file, function, conditions, body, own) where conditions
    are the enclosing conditions outside the feat test, and own is the feat
    test's condition text."""
    out = defaultdict(list)
    seen = set()
    queue = [(rel, fn, 0) for rel, fn in ROOTS]
    while queue:
        rel, fn, hops = queue.pop(0)
        if (rel, fn) in seen:
            continue
        seen.add((rel, fn))
        funcs = nss.functions(rel)
        if fn not in funcs:
            continue

        def walk(stmts, conds):
            for stmt in stmts:
                kind = stmt[0]
                text = stmt[1]
                if kind in ("simple", "if", "loop"):
                    for target in _EXEC.findall(text):
                        t = script_rel(target)
                        if t and hops < MAX_HOPS:
                            queue.append((t, "main", hops + 1))
                    for c in nss.calls_in(text):
                        if c in funcs and c != fn:
                            queue.append((rel, c, hops))
                if kind == "if":
                    feats = _FEAT.findall(text)
                    if feats and not text.lstrip().startswith("!"):
                        for feat in dict.fromkeys(feats):
                            out[feat].append(dict(file=rel, function=fn, conditions=list(conds),
                                                  own=text, body=stmt[2]))
                    walk(stmt[2], conds + [text])
                    walk(stmt[3], conds + ["!(" + text + ")"])
                elif kind == "loop":
                    walk(stmt[2], conds + [text])
                elif kind == "block":
                    walk(stmt[1], conds)

        walk(funcs[fn], [])
    return dict(out)


# --------------------------------------------------------------------------
# Conditions
# --------------------------------------------------------------------------


def _pure_feat_test(cond, feat):
    """True when the condition is only 'has feat X', in the forms the PRC
    uses (GetHasFeat, the Vow of Poverty local mirror), joined by ||."""
    rest = nss.strip_parens(cond)
    for part in re.split(r"\s*\|\|\s*", rest):
        part = nss.strip_parens(part)
        if re.fullmatch(r"GetHasFeat\(\s*" + feat + r"\s*(,\s*\w+\s*)?\)", part):
            continue
        if re.fullmatch(r'GetLocalInt\(\s*\w+\s*,\s*"VoPFeat"\s*\+\s*IntToString\(\s*' + feat +
                        r"\s*\)\s*\)", part):
            continue
        return False
    return True


def condition_gap(cond):
    for c in nss.calls_in(cond):
        if c in CONDITION_GAPS:
            return "needs idiom: condition on " + CONDITION_GAPS[c]
        if c not in ("GetHasFeat", "IntToString"):
            return "needs idiom: condition on " + c
    if "GetHasFeat" in cond:
        return "needs idiom: condition on another feat"
    if "ALIGNMENT_" in cond:
        return "needs idiom: condition on alignment"
    return "needs idiom: condition on a script variable"


# --------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------


def int_value(expr, env):
    expr = nss.strip_parens(expr)
    if re.fullmatch(r"-?\d+", expr):
        return int(expr)
    if re.fullmatch(r"-\s*\w+", expr):
        return -int_value(expr[1:], env)
    if expr in env:
        value = env[expr]
        if isinstance(value, Gap):
            raise value
        return value
    if expr in DAMAGE_BONUS:
        return DAMAGE_BONUS[expr]
    if expr in DAMAGE_BONUS_DICE:
        raise Gap(PRIM + "dice damage bonus", expr)
    consts = source.constants()
    if re.fullmatch(r"\w+", expr) and expr in consts:
        return consts[expr]
    for word in re.findall(r"[A-Za-z_]\w*", expr):
        if isinstance(env.get(word), Gap):
            raise env[word]
    for c in nss.calls_in(expr):
        if c in VALUE_GAPS:
            raise Gap(VALUE_GAPS[c], expr)
    called = nss.calls_in(expr)
    raise Gap("needs idiom: computed value" + (" (" + called[0] + ")" if called else ""), expr)


def rounds(expr, env):
    """Duration in rounds of an NWScript seconds expression."""
    found = nss.call(expr)
    if found and found[0] in ("RoundsToSeconds", "TurnsToSeconds", "HoursToSeconds"):
        n = int_value(found[1][0], env)
        return n * {"RoundsToSeconds": 1, "TurnsToSeconds": 10, "HoursToSeconds": 600}[found[0]]
    m = re.fullmatch(r"(\d+)\.0*f?", expr.strip())
    if m and int(m[1]) % 6 == 0:
        return int(m[1]) // 6
    raise Gap("needs idiom: computed duration", expr)


# --------------------------------------------------------------------------
# Effects
# --------------------------------------------------------------------------


def mods(stats, value):
    return [(s, value) for s in stats]


def skill_stats(text, env):
    """The engine skill stat of a skill argument: a SKILL_* constant or a
    skills.2da row (_skill_ids.prc8)."""
    text = (text or "").strip()
    try:
        skill = int_value(text, env) if not text.startswith("SKILL_") else text
        return (skill_ids.stat(skill_ids.prc8(skill)),)
    except skill_ids.UnknownSkill as exc:
        # An NWN-only skill (Lore, Persuade, ...) has no engine skill.
        raise Gap("needs primitive: " + exc.tag) from None


def effect_mods(expr, env):
    """[(stat, value)] for an effect expression, or Gap."""
    expr = nss.strip_parens(expr)
    if expr in env:
        value = env[expr]
        if isinstance(value, Gap):
            raise value
        return value
    found = nss.call(expr)
    if not found:
        raise Gap("needs idiom: effect expression", expr)
    name, args = found
    if name in PASSTHROUGH:
        if name == "EffectLinkEffects":
            return effect_mods(args[0], env) + effect_mods(args[1], env)
        return effect_mods(args[0], env)
    if name == "EffectVisualEffect":
        return []
    if name in ("EffectACIncrease", "EffectACDecrease"):
        v = int_value(args[0], env)
        return mods(("ac",), v if name.endswith("Increase") else -v)
    if name in ("EffectAttackIncrease", "EffectAttackDecrease"):
        v = int_value(args[0], env)
        return mods(("accuracy",), v if name.endswith("Increase") else -v)
    if name in ("EffectSavingThrowIncrease", "EffectSavingThrowDecrease"):
        stats = SAVING_THROW.get(args[0].strip())
        if stats is None:
            raise Gap("needs idiom: saving throw " + args[0].strip())
        if len(args) > 2 and args[2].strip() not in SAVE_TYPE_ANY:
            raise Gap(PRIM + "save bonus against a descriptor", args[2].strip())
        v = int_value(args[1], env)
        return mods(stats, v if name.endswith("Increase") else -v)
    if name in ("EffectSkillIncrease", "EffectSkillDecrease"):
        if len(args) < 2:
            raise Gap("needs idiom: skill modifier arguments", expr)
        v = int_value(args[1], env)
        return mods(skill_stats(args[0], env), v if name.endswith("Increase") else -v)
    if name in ("EffectDamageIncrease", "EffectDamageDecrease"):
        kind = args[1].strip() if len(args) > 1 else "DAMAGE_TYPE_BASE_WEAPON"
        if kind not in PHYSICAL:
            raise Gap(PRIM + "energy damage on every hit", kind)
        v = int_value(args[0], env)
        return mods(("bonus",), v if name.endswith("Increase") else -v)
    if name == "EffectConcealment":
        # A miss chance on the holder (prc_inc_effect.nss:414-418), the
        # engine's "concealment" modifier (abilities.CONCEALMENT_MOD).
        if len(args) > 1 and args[1].strip() not in ("MISS_CHANCE_TYPE_NORMAL", "0"):
            raise Gap(PRIM + "miss chance against one attack kind", args[1].strip())
        v = int_value(args[0], env)
        if not 1 <= v <= 100:
            raise Gap("source: concealment outside 1-100", str(v))
        return mods(("concealment",), v)
    if name in EFFECT_GAPS:
        raise Gap(EFFECT_GAPS[name])
    raise Gap("needs idiom: " + name)


def ip_mods(args, env):
    """SetCompositeBonus(oItem, tag, value, type[, subtype])."""
    if len(args) < 4:
        raise Gap("needs idiom: SetCompositeBonus arguments")
    kind = args[3].strip()
    sub = args[4].strip() if len(args) > 4 else None
    value = int_value(args[2], env)
    if value == 0:
        return []
    if kind == "ITEM_PROPERTY_AC_BONUS":
        return mods(("ac",), value)
    if kind == "ITEM_PROPERTY_DECREASED_AC":
        return mods(("ac",), -value)
    if kind == "ITEM_PROPERTY_ATTACK_BONUS":
        return mods(("accuracy",), value)
    if kind == "ITEM_PROPERTY_DECREASED_ATTACK_MODIFIER":
        return mods(("accuracy",), -value)
    if kind in ("ITEM_PROPERTY_SKILL_BONUS", "ITEM_PROPERTY_DECREASED_SKILL_MODIFIER"):
        # SetCompositeBonus(oSkin, tag, N, ITEM_PROPERTY_SKILL_BONUS, SKILL_X).
        return mods(skill_stats(sub, env), -value if "DECREASED" in kind else value)
    if kind in ("ITEM_PROPERTY_SAVING_THROW_BONUS_SPECIFIC", "ITEM_PROPERTY_DECREASED_SAVING_THROWS_SPECIFIC",
                "ITEM_PROPERTY_SAVING_THROW_BONUS", "ITEM_PROPERTY_DECREASED_SAVING_THROWS"):
        stats = SAVE_BASE.get(sub) or SAVE_UNIVERSAL.get(sub)
        if stats is None:
            raise Gap(PRIM + "save bonus against a descriptor", str(sub))
        return mods(stats, -value if "DECREASED" in kind else value)
    if kind in IP_GAPS:
        raise Gap(IP_GAPS[kind])
    if not kind.startswith("ITEM_PROPERTY_") and (sub or "").startswith("ITEM_PROPERTY_"):
        raise Gap("source: SetCompositeBonus type and subtype swapped", kind + ", " + sub)
    raise Gap("needs idiom: item property " + kind)


_DECL = re.compile(r"^(?:const\s+)?(int|effect|float|object|string|itemproperty)\s+(\w+)\s*(?:=\s*(.+))?$")
_ASSIGN = re.compile(r"^(\w+)\s*(=|\+=|-=)\s*(.+)$")


def body_effects(stmts, feat, env=None, hops=0, conditional=None):
    """Walk a site body. Returns (mods, gaps, durations) where mods is a list
    of (stat, value, rounds or None, target) and gaps a list of Gap."""
    env = dict(env or {})
    found, gaps = [], []
    for stmt in stmts:
        kind = stmt[0]
        if kind == "if":
            cond = stmt[1]
            if _pure_feat_test(cond, feat):
                sub, g = body_effects(stmt[2], feat, env, hops)
                found += sub
                gaps += g
                continue
            if re.search(r"\breturn\b", " ".join(s[1] for s in stmt[2] if s[0] == "simple")):
                # a guard that may end the script: what follows is conditional
                conditional = conditional or condition_gap(cond)
                continue
            sub, g = body_effects(stmt[2], feat, env, hops)
            sub2, g2 = body_effects(stmt[3], feat, env, hops)
            if sub or sub2:
                gaps.append(Gap(condition_gap(cond), cond))
            gaps += g + g2
            continue
        if kind == "loop":
            sub, g = body_effects(stmt[2], feat, env, hops)
            if sub:
                gaps.append(Gap("needs idiom: effect inside a loop", stmt[1]))
            gaps += g
            continue
        if kind == "block":
            sub, g = body_effects(stmt[1], feat, env, hops)
            found += sub
            gaps += g
            continue
        text = stmt[1]
        try:
            m = _DECL.match(text)
            if m:
                typ, var, expr = m.groups()
                if expr is None:
                    env[var] = Gap("needs idiom: unassigned variable", var)
                    continue
                try:
                    env[var] = (int_value(expr, env) if typ == "int" else
                                effect_mods(expr, env) if typ == "effect" else
                                Gap("needs idiom: " + typ + " variable", var))
                except Gap as exc:
                    env[var] = exc
                continue
            m = _ASSIGN.match(text)
            if m and nss.call(m[3]) and nss.call(m[3])[0] == "PRCFeat_LinkMagicalBonus":
                expr = nss.call(m[3])[1][1]
                found += [(s, v, None, "self") for s, v in effect_mods(expr, env)]
                continue
            if m and m[2] == "=":
                var, expr = m[1], m[3]
                if var in env and isinstance(env[var], list) or expr.startswith(("Effect", "Versus",
                                                                                  "Supernatural",
                                                                                  "Extraordinary")):
                    try:
                        env[var] = effect_mods(expr, env)
                    except Gap as exc:
                        env[var] = exc
                else:
                    try:
                        env[var] = int_value(expr, env)
                    except Gap as exc:
                        env[var] = exc
                continue
            if m:
                env[m[1]] = Gap("needs idiom: computed value", text)
                continue
            if text.startswith("return") or text in ("break", "continue"):
                continue
            c = nss.call(text)
            name, args = c if c else (None, [])
            if name in NOOP_CALLS or name and name.startswith("DoDebug"):
                continue
            if name == "SetCompositeBonus":
                found += [(s, v, None, "self") for s, v in ip_mods(args, env)]
                continue
            if name in ("ApplyEffectToObject", "SPApplyEffectToObject"):
                duration = args[0].strip()
                effect = effect_mods(args[1], env)
                if not effect:
                    continue
                target = args[2].strip()
                who = ("self" if target in ("OBJECT_SELF", "oPC", "oCaster", "oCreature")
                       else "other" if target in ("oTarget", "GetSpellTargetObject()") else None)
                if who is None:
                    raise Gap("needs idiom: effect target " + target)
                if duration == "DURATION_TYPE_PERMANENT":
                    turns = None
                elif duration == "DURATION_TYPE_TEMPORARY":
                    turns = rounds(args[3], env)
                else:
                    raise Gap("needs idiom: instant effect")
                found += [(s, v, turns, who) for s, v in effect]
                continue
            if name == "ExecuteScript" or (name == "DelayCommand" and "ExecuteScript" in text):
                target = _EXEC.search(text)
                rel = script_rel(target[1]) if target else None
                if not rel or hops >= MAX_HOPS:
                    raise Gap("needs idiom: script not followed", text)
                main = nss.functions(rel).get("main")
                if main is None:
                    raise Gap("needs idiom: script without main", rel)
                sub, g = body_effects(main, feat, {}, hops + 1)
                found += sub
                gaps += g
                continue
            if name in ("SetLocalInt", "SetPersistantLocalInt", "SetLocalFloat", "SetLocalString",
                        "SetLocalObject", "DeleteLocalInt"):
                raise Gap("needs idiom: script state read elsewhere", text)
            if name in ("AddSkinFeat", "IPSafeAddItemProperty", "AddItemProperty"):
                if "ItemPropertyBonusFeat" in text or name == "AddSkinFeat":
                    raise Gap("needs idiom: bonus feat grant", text)
                raise Gap("needs idiom: item property " + (nss.calls_in(text)[1] if len(nss.calls_in(text)) > 1 else name))
            if name in ("AddEventScript", "RemoveEventScript"):
                raise Gap("needs idiom: event hook", text)
            if name == "RemoveEffect" or name == "RemoveSpecificEffect" or name == "PRCRemoveEffectsFromSpell":
                continue
            if re.match(r"(case|default\s*:)", text):
                raise Gap("needs idiom: switch on a script value", text)
            if re.search(r"\+\+|--|\|=|&=", text):
                raise Gap("needs idiom: computed value", text)
            raise Gap("needs idiom: " + (name or "statement"), text)
        except Gap as exc:
            gaps.append(exc)
    if conditional and found:
        gaps.append(Gap(conditional))
    return found, gaps


def passive(feat):
    """(mods, gaps) from every passive site of a feat constant."""
    found, gaps = [], []
    for site in sites().get(feat, []):
        if site["conditions"]:
            sub, g = body_effects(site["body"], feat)
            if sub:
                gaps.append(Gap(condition_gap(" && ".join(site["conditions"])),
                                site["file"] + "::" + site["function"]))
            gaps += g
            continue
        if not _pure_feat_test(site["own"], feat):
            sub, g = body_effects(site["body"], feat)
            if sub:
                gaps.append(Gap(condition_gap(site["own"]), site["file"] + "::" + site["function"]))
            gaps += g
            continue
        sub, g = body_effects(site["body"], feat)
        found += sub
        gaps += g
    return found, gaps


def activated(spell_row):
    """(mods, gaps, script) from a spells.2da row's impact script."""
    row = source.table("spells").get(spell_row)
    if not row or not row.get("ImpactScript"):
        return [], [Gap("source: SPELLID without an impact script")], None
    rel = script_rel(row["ImpactScript"])
    if rel is None:
        return [], [Gap("source: impact script not vendored", row["ImpactScript"])], None
    main = nss.functions(rel).get("main")
    if main is None:
        return [], [Gap("needs idiom: impact script without main", rel)], rel
    found, gaps = body_effects(main, "FEAT_NONE")
    return found, gaps, rel


# --------------------------------------------------------------------------
# Feats tested inside rule code (hooks)
# --------------------------------------------------------------------------
#
# Most PRC feats are not applied as bonuses; rule code asks GetHasFeat while
# computing something (an attack roll, a grapple check, a spell DC) and adds
# to a local accumulator. An accumulator converts only when the function and
# variable are mapped to an engine stat below and the test is unconditional;
# otherwise the function's topic names the missing primitive.

ACCUMULATORS = {
    # GetAttackBonus is the PRC attack-roll bonus for every attack; iFeatBonus
    # is added to it unconditionally (line "iAttackBonus += iFeatBonus").
    ("include/prc_inc_combat.nss", "GetAttackBonus", "iFeatBonus"): "accuracy",
}
NOT_EFFECT = {
    # References that only enforce prerequisites, build menus or pick gear.
    "scripts/prc_enforce_feat.nss", "psionics/prc_enforce_psi.nss", "scripts/prc_prereq.nss",
    "scripts/prc_switchesc.nss", "include/inc_rand_equip.nss", "include/prc_inc_json.nss",
    "scripts/prc_debug_hfeatm.nss", "include/prc_nui_moi_pln.nss", "scripts/prc_levelup.nss",
}
ENFORCEMENT = "source: only prerequisite enforcement and menus test this feat"
TOPICS = (
    # (file prefix or file, function regex, gap)
    ("include/prc_inc_combmove.nss", r"Charge|Pounce", PRIM + "charge modifier"),
    ("include/prc_inc_combmove.nss", r"", PRIM + "combat-maneuver check modifier"),
    ("include/prc_add_spell_dc.nss", r"", PRIM + "save DC modifier for own spells"),
    ("include/prc_add_spl_pen.nss", r"", PRIM + "spell penetration modifier"),
    ("include/true_inc_trufunc.nss", r"Penetration", PRIM + "spell penetration modifier"),
    ("include/true_inc_", r"", PRIM + "truenaming"),
    ("include/moi_", r"", PRIM + "incarnum essentia"),
    ("include/bnd_", r"", PRIM + "binding (vestiges)"),
    ("include/x2_inc_spellhook.nss", r"", PRIM + "spellcasting hook (metamagic, components, failure)"),
    ("include/prc_inc_spells.nss", r"SavingThrow", PRIM + "saving-throw hook"),
    ("include/prc_inc_spells.nss", r"", PRIM + "spell damage or casting hook"),
    # CancelGreatFeats only subtracts the engine's own Great <Ability> bonus
    # when it scores Leadership; the feat itself is hard-coded in NWN.
    ("include/prc_inc_leadersh.nss", r"CancelGreatFeats",
     "source: effect hard-coded in the NWN engine (no script)"),
    ("include/prc_inc_leadersh.nss", r"", PRIM + "leadership and cohorts"),
    ("include/psi_", r"", PRIM + "psionic power modifier"),
    ("psionics/", r"", PRIM + "psionic power modifier"),
    ("include/prc_inc_combat.nss", r"OffHand", PRIM + "extra off-hand attacks"),
    ("include/prc_inc_combat.nss", r"FavoredEnemy", PRIM + "bonus only against a creature type"),
    ("include/prc_inc_combat.nss", r"", "needs idiom: conditional bonus inside the PRC attack round"),
    ("include/prc_inc_sneak.nss", r"", PRIM + "sneak attack or concealment hook"),
    ("include/prc_inc_unarmed.nss", r"", PRIM + "unarmed damage progression"),
    ("include/prc_weap_apt.nss", r"", PRIM + "weapon-choice feat"),
    ("include/prc_inc_skills.nss", r"", PRIM + "skill modifier"),
    ("include/prc_inc_function.nss", r"", PRIM + "class-feature uses or level"),
    ("include/shd_", r"", PRIM + "shadowcasting"),
    ("include/tob_", r"", PRIM + "martial maneuver hook"),
    ("newspellbook/tob_", r"", PRIM + "martial maneuver hook"),
    ("include/inv_", r"", PRIM + "invocation hook"),
    ("newspellbook/inv_", r"", PRIM + "invocation hook"),
    ("spells/nw_s1_barbrage", r"", PRIM + "rage"),
    ("spells/nw_s2_turndead", r"", PRIM + "turn undead"),
    ("spells/nw_s2_bardsong", r"", PRIM + "bardic music"),
    ("scripts/prc_crft", r"", "source: crafting (no combat effect)"),
    ("scripts/prc_craft", r"", "source: crafting (no combat effect)"),
    ("include/prc_x2_craft", r"", "source: crafting (no combat effect)"),
    ("include/prc_x2_itemprop", r"", "source: crafting (no combat effect)"),
    ("spells/", r"", "needs idiom: feat modifies a spell script"),
    ("newspellbook/", r"", "needs idiom: feat modifies a spell script"),
    ("epicspellscripts/", r"", PRIM + "epic spellcasting"),
    ("include/", r"", "needs idiom: feat tested inside rule code"),
    ("scripts/", r"", "needs idiom: feat tested inside an event or class script"),
    ("racescripts/", r"", "needs idiom: feat tested inside a racial script"),
)
_ACC = re.compile(r"^(\w+)\s*(\+=|-=)\s*(.+)$|^(\w+)\s*(\+\+|--)$")


def topic(rel, function):
    for prefix, pattern, gap in TOPICS:
        if rel.startswith(prefix) and re.search(pattern, function or ""):
            return gap
    return "needs idiom: feat tested inside rule code"


def _function_of(rel, constant):
    """Names of the functions in rel whose text tests the constant."""
    pattern = re.compile(r"GetHasFeat\(\s*" + constant + r"\b")
    found = []
    for name, stmts in nss.functions(rel).items():
        if pattern.search(repr(stmts)):
            found.append(name)
    return found


def _accumulations(stmts, constant):
    """[(variable, value, pure)] for 'if (has feat) VAR += N' in stmts,
    including the 'int b = GetHasFeat(C); ... if (b) VAR += N' form."""
    aliases, impure = set(), set()
    out = []

    def walk(block, conds):
        for s in block:
            if s[0] == "simple":
                m = re.match(r"^(?:int\s+)?(\w+)\s*=\s*GetHasFeat\(\s*" + constant + r"\b", s[1])
                if m:
                    # an alias assigned under a condition is itself conditional
                    (impure if conds or m[1] in aliases else aliases).add(m[1])
            elif s[0] == "if":
                cond = nss.strip_parens(s[1])
                tests = (re.search(r"GetHasFeat\(\s*" + constant + r"\b", cond)
                         or cond in aliases or cond in impure)
                if tests:
                    pure = (not conds) and cond not in impure and (
                        _pure_feat_test(cond, constant) or cond in aliases)
                    for b in s[2]:
                        m = b[0] == "simple" and _ACC.match(b[1])
                        if m:
                            var = m[1] or m[4]
                            if m[5]:
                                value = 1 if m[5] == "++" else -1
                            else:
                                try:
                                    value = int_value(m[3], {})
                                except Gap:
                                    value = None
                                if value is not None and m[2] == "-=":
                                    value = -value
                            out.append((var, value, pure))
                walk(s[2], conds + [cond])
                walk(s[3], conds + ["!" + cond])
            elif s[0] == "loop":
                walk(s[2], conds + [s[1]])
            elif s[0] == "block":
                walk(s[1], conds)

    walk(stmts, [])
    return out


def hooked(constants):
    """(mods, gap or None) for a feat only tested inside rule code."""
    refs = sorted({rel for c in constants for rel in references().get(c, [])})
    effective = [rel for rel in refs if rel not in NOT_EFFECT]
    if not effective:
        return [], Gap(ENFORCEMENT, ", ".join(refs[:3])) if refs else None
    found, gaps = [], []
    for rel in effective:
        for constant in constants:
            for fn in _function_of(rel, constant):
                accs = _accumulations(nss.functions(rel)[fn], constant)
                stat = None
                for var, value, pure in accs:
                    stat = ACCUMULATORS.get((rel, fn, var))
                    if stat and pure and value:
                        found.append((stat, value, None, "self"))
                    elif stat:
                        gaps.append(Gap("needs idiom: conditional bonus inside the PRC attack round",
                                        f"{rel}::{fn}"))
                if not any(ACCUMULATORS.get((rel, fn, v)) for v, _, _ in accs):
                    gaps.append(Gap(topic(rel, fn), f"{rel}::{fn}"))
    if not found and not gaps:
        gaps.append(Gap(topic(effective[0], ""), effective[0]))
    return found, gaps[0] if gaps else None
