"""ToEE spell conditions (``sp-*`` modifiers) read into engine modifiers.

Two codings exist:

- TemplePlus Python modifiers (``scr/tpModifiers/*.py``) in tpgamefiles and
  in Sagenlicht's Spell Compendium: ``PythonModifier("sp-X", n)`` or
  ``SpellPythonModifier("sp-X")`` plus ``AddHook(ET_..., EK_..., fn, params)``
  and the spell_utils helpers (AddAcBonus, AddSaveBonus, AddToHitBonus ...).
- Base-game conditions, which ToEE keeps in C++; OpenTemple's C# port
  (Core/Systems/D20/Conditions/*.cs) declares them as
  ``CreateSpellEffect("sp-X", ...)`` with ``.AddHandler(DispatcherType.T,
  Callback, data...)`` lines.

A condition becomes a list of ``(stat, value)`` modifiers where every hook
either maps onto an engine modifier stat or is bookkeeping (tooltips,
duration countdown, dispel checks, teleport, removal on death). A value is a
constant or a condition argument (``args.get_arg(n)``), resolved when a
spell script adds the condition with ``condition_add_with_args``. Any other
hook is reported with the missing primitive; partial conditions are refused.
"""

import ast
from functools import lru_cache
import re

from . import interp, sources

try:
    from .. import _skill_ids as skill_ids
except ImportError:
    import _skill_ids as skill_ids

SAVES = ("fort", "ref", "will")
# Python hook events that add to a bonus list the engine has a stat for.
BONUS_EVENTS = {
    ("ET_OnGetAC", "EK_NONE"): ("ac",),
    ("ET_OnToHitBonus2", "EK_NONE"): ("accuracy",),
    ("ET_OnSaveThrowLevel", "EK_NONE"): SAVES,
    ("ET_OnSaveThrowLevel", "EK_SAVE_FORTITUDE"): ("fort",),
    ("ET_OnSaveThrowLevel", "EK_SAVE_REFLEX"): ("ref",),
    ("ET_OnSaveThrowLevel", "EK_SAVE_WILL"): ("will",),
    ("ET_OnDealingDamage", "EK_NONE"): ("bonus",),
    ("ET_OnDealingDamage2", "EK_NONE"): ("bonus",),
    # Ability scores: abilities.py's ability modifiers, one key per score
    # (spell_utils.py:813-822 hooks EK_STAT_<score> = stat + 1).
    **{("ET_OnAbilityScoreLevel", "EK_STAT_" + name.upper()): (key,)
       for key, name in (("str", "strength"), ("dex", "dexterity"), ("con", "constitution"),
                         ("int", "intelligence"), ("wis", "wisdom"), ("cha", "charisma"))},
}
# Ability-check hook keys (EK_STAT_*, ability + 1) -> engine ability.
STAT_KEYS = {"EK_STAT_STRENGTH": "str", "EK_STAT_DEXTERITY": "dex", "EK_STAT_CONSTITUTION": "con",
             "EK_STAT_INTELLIGENCE": "int", "EK_STAT_WISDOM": "wis", "EK_STAT_CHARISMA": "cha"}


def skill_check_stats(event, key):
    """Engine stats of a skill or ability-check hook, None for other events.
    ET_OnGetSkillLevel with EK_NONE is every skill, EK_SKILL_<name> one
    skill, ("skills", ids) the skills AddSkillBonus names (spell_utils.py:
    805-812); ET_OnGetAbilityCheckModifier with EK_NONE every ability check
    (AddAbilityCheckBonus, :833-834), EK_STAT_<ability> one."""
    if event == "ET_OnGetSkillLevel":
        if key == "EK_NONE":
            return ("skill.*",)
        if isinstance(key, tuple) and key[:1] == ("skills",):
            names = key[1]
        elif isinstance(key, str) and key.startswith("EK_SKILL_"):
            names = (key[len("EK_SKILL_"):].casefold(),)
        else:
            raise Gap("idiom: skill hook key " + str(key))
        try:
            return tuple(skill_ids.stat(skill_ids.opentemple(n)) for n in names)
        except skill_ids.UnknownSkill as exc:
            raise Gap(exc.tag) from None
    if event == "ET_OnGetAbilityCheckModifier":
        if key == "EK_NONE":
            return ("check.*",)
        if key in STAT_KEYS:
            return ("check." + STAT_KEYS[key],)
        raise Gap("idiom: ability check hook key " + str(key))
    return None


# Hook events that only keep the condition's own bookkeeping.
BOOKKEEPING_EVENTS = {
    "ET_OnGetTooltip", "ET_OnGetEffectTooltip", "ET_OnNewDay", "ET_OnConditionAddPre",
    "ET_OnConditionAdd", "ET_OnConditionRemove", "ET_OnConditionRemove2", "ET_OnBeginRound",
}
BOOKKEEPING_KEYS = {
    ("ET_OnD20Query", "EK_Q_Critter_Has_Spell_Active"),
    ("ET_OnD20Query", "EK_Q_Critter_Has_Condition"),
    ("ET_OnD20Signal", "EK_S_Killed"),
    ("ET_OnD20Signal", "EK_S_Spell_End"),
    ("ET_OnD20Signal", "EK_S_Teleport_Prepare"),
    ("ET_OnD20Signal", "EK_S_Teleport_Reconnect"),
    ("ET_OnD20Signal", "EK_S_Dismiss_Spells"),
    ("ET_OnD20Signal", "EK_S_Concentration_Broken"),
    ("ET_OnD20Signal", "EK_S_Combat_End"),
    ("ET_OnD20Signal", "EK_S_Temporary_Hit_Points_Removed"),
}
# The missing primitive each unmapped event stands for.
EVENT_GAPS = {
    "ET_OnAbilityScoreLevel": "ability score modifier",
    "ET_OnGetMoveSpeed": "speed modifier",
    "ET_OnGetMoveSpeedBase": "speed modifier",
    "ET_OnTakingDamage": "damage reduction or energy resistance",
    "ET_OnTakingDamage2": "damage reduction or energy resistance",
    "ET_OnGetDefenderConcealmentMissChance": "concealment miss chance",
    "ET_OnGetAttackerConcealmentMissChance": "concealment miss chance",
    "ET_OnToHitBonusBase": "base attack bonus modifier",
    "ET_OnToHitBonusFromDefenderCondition": "attack bonus against a conditioned defender",
    "ET_OnGetAcModifierFromAttacker": "AC against a particular attacker",
    "ET_OnGetCriticalHitRange": "critical threat range modifier",
    "ET_OnConfirmCriticalBonus": "critical confirmation modifier",
    "ET_OnGetInitiativeMod": "initiative modifier",
    "ET_OnRangeIncrementBonus": "range increment modifier",
    "ET_OnBuildRadialMenuEntry": "granted action (radial menu)",
    "ET_OnD20PythonActionPerform": "granted action (radial menu)",
    "ET_OnD20PythonActionCheck": "granted action (radial menu)",
    "ET_OnGetBaseCasterLevel": "caster level modifier",
    "ET_OnGetCasterLevelMod": "caster level modifier",
    "ET_OnSpellImmunityCheck": "spell immunity",
    "ET_OnObjectEvent": "area that triggers on entry",
    "ET_OnTurnBasedStatusInit": "action restriction",
    "ET_OnGetSizeCategory": "size change",
    "ET_OnWeaponGlowType": "weapon enhancement",
    "ET_OnDealingDamageWeaponlikeSpell": "spell damage modifier",
    "ET_OnGetAbilityLoss": "ability damage",
    "ET_OnActionCostMod": "action cost change",
    "ET_OnGetArmorCheckPenalty": "armor check penalty",
    "ET_OnGetNumAttacksBase": "extra attacks",
    "ET_OnGetBonusAttacks": "extra attacks",
    "ET_OnGetExtraNaturalAttacks": "extra attacks",
    "ET_OnMetaMagicMod": "metamagic change",
    "ET_OnTargetSpellDCBonus": "spell DC modifier",
    "ET_OnSpellCasterGeneral": "caster level modifier",
    "ET_OnD20PythonQuery": "condition query",
    "ET_OnD20Query": "condition query",
    "ET_OnD20Signal": "condition signal",
    "ET_OnD20PythonSignal": "condition signal",
    "ET_OnD20ActionPerform": "action hook",
    "ET_OnD20ActionCheck": "action hook",
    "ET_OnD20ActionTurnBasedStatusCheck": "action hook",
}
# spell_utils helpers that add a bonus: value is param 0, else arg 2.
HELPER_BONUS = {"applyBonus": 1, "applyAttackPacketBonus": 1, "applySaveBonus": 1,
                "applyDamagePacketBonus": 1, "applyPenalty": -1}
HELPER_BOOKKEEPING = {
    "spellTooltip", "spellEffectTooltip", "queryActiveSpell", "spellKilled", "checkRemoveSpell",
    "replaceCondition", "removedByCheck", "dispelledByCheck", "addConcentration", "addDismiss",
    "countAfterConcentration", "querySpellCondition", "dispelledByDaylight", "dispelledByLight",
    "dispelledByDarkness", "dispelLight", "dispelDarkness", "countersongRemove", "touchTooltip",
    "touchEffectTooltip", "itemTooltip", "itemEffectTooltip", "End",
}
# helper methods of SpellFunctions (spell_utils) -> hook list.
HELPER_METHODS = {
    "AddAcBonus": [("ET_OnGetAC", "EK_NONE", "applyBonus")],
    "AddToHitBonus": [("ET_OnToHitBonus2", "EK_NONE", "applyAttackPacketBonus")],
    "AddSaveBonus": [("ET_OnSaveThrowLevel", "$key", "applySaveBonus")],
    "AddSkillBonus": [("ET_OnGetSkillLevel", "EK_NONE", "applyBonus")],
    "AddAbilityBonus": [("ET_OnAbilityScoreLevel", "EK_NONE", "applyBonus")],
    "AddAbilityPenalty": [("ET_OnAbilityScoreLevel", "EK_NONE", "applyPenalty")],
    "AddDamageReduction": [("ET_OnTakingDamage2", "EK_NONE", "applyDamageReduction")],
    "AddDamageResistance": [("ET_OnTakingDamage2", "EK_NONE", "applyDamageResistance")],
    "AddAbilityCheckBonus": [("ET_OnGetAbilityCheckModifier", "EK_NONE", "applyBonus")],
    "AddMovementBonus": [("ET_OnGetMoveSpeedBase", "EK_NONE", "applyBonus")],
    "AddTempHp": [("ET_OnConditionAdd", "EK_NONE", "applyTempHp")],
}
BOOKKEEPING_METHODS = {
    "AddSpellCountdownStandardHook", "AddSpellTeleportReconnectStandard",
    "AddSpellTeleportPrepareStandard", "AddSpellDispelCheckStandard", "AddSpellNoDuplicate",
    "AddSpellConcentration", "AddSpellDismissStandardHook", "AddSpellDismiss",
    "AddSpellDispellCheckHook", "AddAoESpellEndStandardHook", "AddDispelledBy", "AddRemovedBy",
    "AddSpellTooltips", "AddLightInteraction", "AddDarknessInteraction", "AddDispelledByLight",
    "AddItemForceRemoveHandler", "AddSpellDispelCheck", "AddSpellTeleport",
    "MapToFeat", "AddSpellCountdown",
}
# Calls a hook body may make without changing the fight.
INERT_CALLS = {
    "remove_spell", "remove_spell_mod", "set_arg", "get_arg", "get_param", "particles", "particles_end",
    "float_mesfile_line", "float_text_line", "sound", "is_modifier", "append", "condition_remove",
    "get_spell_packet", "spellName", "spellKeyName", "spellTime", "getSpellHelpTag", "get_mesline",
    "format", "spell_end", "float_line", "create_history_freeform", "partsys_id", "remove_list",
    "SpellPacket", "return_val",
}


class Gap(ValueError):
    def __init__(self, tag):
        super().__init__(tag)
        self.tag = tag


# --------------------------------------------------------------------------
# Python modifiers
# --------------------------------------------------------------------------


def _const(node, names):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _const(node.operand, names)
        return -v if isinstance(v, int) else None
    if isinstance(node, ast.Name):
        return names.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Tuple):
        return tuple(_const(e, names) for e in node.elts)
    return None


class Body:
    """Bonus-list additions of one hook function: (target, value) with
    target "bonus_list" or "damage_packet" and value an int, ("arg", n),
    ("param", n) or ("neg", value)."""

    def __init__(self, fn, module_names):
        self.fn = fn
        self.names = module_names
        self.adds = []
        self.tb_status = None
        self.local = {}
        params = [a.arg for a in fn.args.args]
        self.args_name = params[1] if len(params) > 1 else "args"
        self.evt_name = params[2] if len(params) > 2 else "evt_obj"
        self.walk(fn.body, conditional=False)

    def value(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return int(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            inner = self.value(node.operand)
            return -inner if isinstance(inner, int) else ("neg", inner)
        if isinstance(node, ast.Name):
            if node.id in self.local:
                # A local the tracer could not compute (sp-Sirines Grace's
                # Charisma-modifier deflection bonus) is no value.
                if self.local[node.id] is None:
                    raise Gap("idiom: computed bonus")
                return self.local[node.id]
            v = self.names.get(node.id)
            if isinstance(v, int):
                return v
            raise Gap("idiom: bonus from " + node.id)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == self.args_name
                and node.func.attr in ("get_arg", "get_param") and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant)):
            return ("arg" if node.func.attr == "get_arg" else "param", node.args[0].value)
        raise Gap("idiom: computed bonus")

    def walk(self, body, conditional):
        for s in body:
            if isinstance(s, (ast.Pass, ast.Return)) and (
                not isinstance(s, ast.Return) or s.value is None
                or isinstance(s.value, ast.Constant)
            ):
                continue
            if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant):
                continue
            if isinstance(s, ast.Assign) and len(s.targets) == 1:
                t = s.targets[0]
                if isinstance(t, ast.Name):
                    try:
                        self.local[t.id] = self.value(s.value)
                    except Gap:
                        self.local[t.id] = None
                        self.calls(s.value)
                    continue
                if (isinstance(t, ast.Attribute) and t.attr == "hourglass_state"
                        and isinstance(s.value, ast.Constant)):
                    if conditional:
                        raise Gap("idiom: conditional action restriction")
                    self.tb_status = s.value.value
                    continue
                raise Gap("idiom: hook assigns " + ast.unparse(t))
            if isinstance(s, ast.If):
                before = (len(self.adds), self.tb_status)
                self.calls(s.test)
                self.walk(s.body, True)
                self.walk(s.orelse, True)
                if (len(self.adds), self.tb_status) != before:
                    raise Gap("idiom: conditional bonus")
                continue
            if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call):
                call = s.value
                f = call.func
                if isinstance(f, ast.Attribute) and f.attr == "add" and isinstance(f.value, ast.Attribute) \
                        and f.value.attr == "bonus_list":
                    owner = f.value.value
                    where = "damage_packet" if (isinstance(owner, ast.Attribute)
                                                and owner.attr == "damage_packet") else "bonus_list"
                    if conditional:
                        raise Gap("idiom: conditional bonus")
                    if not call.args:
                        raise Gap("idiom: bonus with no value")
                    self.adds.append((where, self.value(call.args[0])))
                    continue
                self.calls(call)
                continue
            raise Gap("idiom: hook statement " + type(s).__name__)

    def calls(self, node):
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                f = sub.func
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "?")
                if name in INERT_CALLS or name in ("len", "int", "min", "max", "str", "range"):
                    continue
                if isinstance(f, ast.Attribute) and name.startswith(("get_", "is_", "d20_query",
                                                                     "stat_level", "obj_get",
                                                                     "has_")):
                    continue
                raise Gap("idiom: hook calls " + name)


def _modules():
    """(tree, rel, AST, module constants) for every condition module."""
    out = []
    for label, vroot, rel in sources.modifier_files():
        try:
            tree = interp.parse(sources.read_text(vroot, rel))
        except interp.Unsupported:
            continue
        names = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
                    node.targets[0], ast.Name) and isinstance(node.value, ast.Constant):
                names[node.targets[0].id] = node.value.value
        out.append((label, vroot, rel, tree, names))
    return out


def _python_specs():
    """name -> spec dict(source, hooks=[(event, key, fn_or_helper, params)], methods)."""
    specs = {}
    for label, vroot, rel, tree, names in _modules():
        functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        handles = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
                    node.targets[0], ast.Name) and isinstance(node.value, ast.Call):
                ctor = node.value.func
                ctor_name = ctor.attr if isinstance(ctor, ast.Attribute) else getattr(ctor, "id", "")
                if ctor_name in ("PythonModifier", "SpellPythonModifier", "SpellBasicPyMod",
                                 "BasicPyMod", "TouchModifier") and node.value.args:
                    cname = _const(node.value.args[0], names)
                    if isinstance(cname, str):
                        handles[node.targets[0].id] = cname
                        specs.setdefault(cname, dict(
                            name=cname, source=(label, rel, sources.digest(vroot, rel)),
                            hooks=[], extra=[], functions=functions, names=names,
                            ctor=ctor_name))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in handles):
                continue
            cname = handles[node.func.value.id]
            spec = specs[cname]
            if spec["source"][1] != rel:
                continue
            method = node.func.attr
            args = node.args
            if method == "AddHook" and len(args) >= 3:
                event = _const(args[0], names)
                key = _const(args[1], names)
                fn = args[2]
                if isinstance(fn, ast.Name):
                    fn_ref = ("local", fn.id)
                elif isinstance(fn, ast.Attribute):
                    fn_ref = ("helper", fn.attr)
                else:
                    fn_ref = ("unknown", ast.unparse(fn))
                params = _const(args[3], names) if len(args) > 3 else ()
                spec["hooks"].append((event, key, fn_ref, params if isinstance(params, tuple) else ()))
            elif method in HELPER_METHODS:
                values = [_const(a, names) for a in args]
                kw = {k.arg: _const(k.value, names) for k in node.keywords}
                for event, key, helper in HELPER_METHODS[method]:
                    if key == "$key":
                        key = kw.get("eventKey", values[3] if len(values) > 3 else "EK_NONE")
                        descriptor = kw.get("saveDescriptor", values[2] if len(values) > 2 else None)
                        if descriptor not in (None, 0, "D20STD_F_NONE"):
                            spec["extra"].append("save bonus against one descriptor")
                    if method == "AddToHitBonus":
                        flag = kw.get("flagRequirement", values[2] if len(values) > 2 else 0)
                        if flag not in (None, 0):
                            spec["extra"].append("attack bonus for one attack type")
                    if method in ("AddAbilityBonus", "AddAbilityPenalty"):
                        # spell_utils.py:813-822: one hook per listed score;
                        # a "soft" penalty keeps the score at 1 or more.
                        first = 2 if method == "AddAbilityBonus" else 3
                        if method == "AddAbilityPenalty" and (len(values) < 3 or values[2]):
                            spec["extra"].append("ability score floor of 1")
                        for stat in values[first:]:
                            name = str(stat).removeprefix("stat_").upper()
                            spec["hooks"].append((event, "EK_STAT_" + name, ("helper", helper),
                                                  tuple(values[:2])))
                        continue
                    if method == "AddSkillBonus" and len(values) > 2:
                        key = ("skills", tuple(values[2:]))
                    spec["hooks"].append((event, key, ("helper", helper),
                                          tuple(values[:2]) if values else ()))
            elif method in BOOKKEEPING_METHODS:
                continue
            else:
                spec["extra"].append("modifier method " + method)
    return specs


def _python_mods(spec):
    """[(stat, value)] or Gap."""
    mods, skip = [], False
    if spec["extra"]:
        raise Gap("needs primitive: " + spec["extra"][0])
    for event, key, fn_ref, params in spec["hooks"]:
        kind, fname = fn_ref
        if (event, key) in BOOKKEEPING_KEYS:
            continue
        if kind == "helper" and fname in HELPER_BOOKKEEPING:
            continue
        stats = BONUS_EVENTS.get((event, key)) or skill_check_stats(event, key)
        if kind == "helper":
            if fname in HELPER_BONUS and stats:
                value = params[0] if params and params[0] else ("arg", 2)
                if not isinstance(value, (int, tuple)):
                    raise Gap("idiom: bonus from " + str(value))
                if HELPER_BONUS[fname] < 0 and not isinstance(value, int):
                    # applyPenalty (spell_utils.py:685-692) adds a nonzero
                    # param as given and negates only condition arg 2.
                    value = ("neg", value)
                mods += [(s, value) for s in stats]
                continue
            if event in BOOKKEEPING_EVENTS:
                raise Gap(f"idiom: helper {fname} on {event}")
            raise Gap("needs primitive: " + EVENT_GAPS.get(event, event))
        if kind != "local" or fname not in spec["functions"]:
            raise Gap("idiom: hook function " + fname)
        if not (event in BOOKKEEPING_EVENTS or stats or event == "ET_OnTurnBasedStatusInit"):
            raise Gap("needs primitive: " + EVENT_GAPS.get(event, f"{event} {key}"))
        body = Body(spec["functions"][fname], spec["names"])
        if event in BOOKKEEPING_EVENTS or (event, key) in BOOKKEEPING_KEYS:
            if body.adds or body.tb_status is not None:
                raise Gap(f"idiom: bonus inside {event}")
            continue
        if event == "ET_OnTurnBasedStatusInit":
            if body.adds or body.tb_status != 0:
                raise Gap("needs primitive: action restriction")
            skip = True
            continue
        if not stats:
            raise Gap("needs primitive: " + EVENT_GAPS.get(event, f"{event} {key}"))
        wanted = "damage_packet" if "bonus" in stats else "bonus_list"
        if not body.adds or any(where != wanted for where, _ in body.adds):
            raise Gap(f"idiom: {event} hook without a plain bonus")
        for _, value in body.adds:
            mods += [(s, value) for s in stats]
    if skip:
        # An emptied turn with no other hook: no actions, defenses kept
        # (abilities.py DAZED). A condition that also makes its bearer
        # helpless or loses Dexterity to AC needs a hook this reader gaps.
        mods.append(("dazed", 1))
    if not mods:
        raise Gap("needs primitive: condition with no combat modifier")
    return mods


# --------------------------------------------------------------------------
# OpenTemple C# conditions (base-game spells)
# --------------------------------------------------------------------------

CS_DIR = "Core/Systems/D20/Conditions"
SPEC = re.compile(r'ConditionSpec\s+(\w+)\s*=\s*(?:CreateSpellEffect|ConditionSpec\.Create)\(\s*"([^"]+)"')
HANDLER = re.compile(r"\.(AddHandler|AddSignalHandler|AddQueryHandler|SetQueryResult)\(([^;]*?)\)\s*(?=\n\s*[.)]|\s*\)\s*;|\n)",
                     re.S)
CS_BOOKKEEPING = {
    "SpellModCountdownRemove", "DispelCheck", "EffectTooltip_Duration_Callback",
    "CommonConditionCallbacks.TooltipNoRepetitionCallback", "SpellRemovedBy",
    "RemoveSpellWhenPreAddThis", "CommonConditionCallbacks.ImmunityTriggerCallback",
    "d20_mods_spells__teleport_prepare", "DummyCallbacks.EmptyFunction", "Spell_remove_spell",
    "Spell_remove_mod", "SpellAddDismissCondition", "CommonConditionCallbacks.ConditionDurationTicker",
    "Tooltip2Callback", "RemoveSpellOnAdd", "AoESpellPreAddCheck", "HasConditionReturnSpellId",
    "CommonConditionCallbacks.QueryReturnSpellId", "SpellDismissSignalHandler",
}
CS_BOOKKEEPING_TYPES = {"EffectTooltip", "Tooltip", "DispelCheck", "ImmunityTrigger"}
CS_QUERY_INERT = {"QUE_Obj_Is_Blessed", "QUE_CannotCast", "QUE_AOOPossible", "QUE_AOOIncurs",
                  "QUE_Critter_Is_Afraid"}
CS_NO_ACTIONS = "CommonConditionCallbacks.turnBasedStatusInitNoActions"
COSMETIC_STMT = re.compile(
    r"^(?:GameSystems\.Spell\.FloatSpellLine|GameSystems\.ParticleSys\.\w+|GameSystems\.RollHistory\.\w+|"
    r"Logger\.\w+|GameSystems\.SoundGame\.\w+|GameSystems\.D20\.Combat\.FloatCombatLine|"
    r"return)\b"
)


@lru_cache(maxsize=1)
def _cs_files():
    root = sources.OPENTEMPLE
    pins = sources.upstream(root)["files"]
    out = {}
    for rel in sorted(pins):
        if rel.startswith(CS_DIR + "/") and rel.endswith(".cs"):
            out[rel] = sources.read_text(root, rel)
    return out


@lru_cache(maxsize=None)
def _cs_cosmetic(callback):
    """Whether a C# callback's body only floats text, plays particles or logs."""
    short = callback.rsplit(".", 1)[-1]
    pat = re.compile(r"static\s+void\s+" + re.escape(short) + r"\s*\(\s*in\s+DispatcherCallbackArgs\s+\w+\s*\)\s*\{")
    for text in _cs_files().values():
        m = pat.search(text)
        if not m:
            continue
        depth, i = 1, m.end()
        while depth and i < len(text):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        body = re.sub(r"//[^\n]*", "", text[m.end(): i - 1])
        stmts = [s.strip() for s in body.split(";") if s.strip()]
        return all(COSMETIC_STMT.match(s) for s in stmts)
    return False


@lru_cache(maxsize=1)
def _cs_specs():
    specs = {}
    for rel, text in _cs_files().items():
        starts = [(m.start(), m[2]) for m in SPEC.finditer(text)]
        for k, (pos, name) in enumerate(starts):
            end = starts[k + 1][0] if k + 1 < len(starts) else len(text)
            block = text[pos:end]
            block = block.split("[TempleDllLocation", 1)[0]
            handlers = []
            for m in re.finditer(r"\.(AddHandler|AddSignalHandler|AddQueryHandler|SetQueryResult)\(", block):
                depth, i = 1, m.end()
                while depth and i < len(block):
                    depth += {"(": 1, ")": -1}.get(block[i], 0)
                    i += 1
                args = [a.strip() for a in _split_args(block[m.end(): i - 1])]
                handlers.append((m[1], args))
            specs.setdefault(name, dict(name=name, source=(
                "opentemple", rel, sources.digest(sources.OPENTEMPLE, rel)), handlers=handlers))
    return specs


def _split_args(text):
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def _cs_mods(spec):
    mods = []
    for kind, args in spec["handlers"]:
        if kind == "SetQueryResult":
            key = args[0].rsplit(".", 1)[-1] if args else "?"
            if key in CS_QUERY_INERT:
                continue
            raise Gap("needs primitive: condition query " + key)
        dtype = args[0].rsplit(".", 1)[-1] if args else "?"
        callbacks = [a for a in args[1:] if not a.startswith("D20DispatcherKey.") and
                     not re.fullmatch(r"-?\d+|0x[0-9A-Fa-f]+", a)]
        callback = callbacks[0] if callbacks else "?"
        if kind == "AddSignalHandler":
            if callback in CS_BOOKKEEPING or _cs_cosmetic(callback):
                continue
            raise Gap("needs primitive: condition signal " + callback)
        if kind == "AddQueryHandler":
            if callback in CS_BOOKKEEPING:
                continue
            raise Gap("needs primitive: condition query " + callback)
        if dtype in CS_BOOKKEEPING_TYPES or callback in CS_BOOKKEEPING:
            continue
        if dtype in ("ConditionAdd", "ConditionRemove", "BeginRound") and _cs_cosmetic(callback):
            continue
        if dtype == "TurnBasedStatusInit" and callback == CS_NO_ACTIONS:
            # turnBasedStatusInitNoActions (CommonConditionCallbacks.cs:
            # 992-1000) empties the turn; QUE_Helpless and GetAC handlers gap
            # above, so what converts is abilities.py DAZED (sp-Daze,
            # SpellEffects.cs:1046-1063).
            mods.append(("dazed", 1))
            continue
        raise Gap(f"needs primitive: OpenTemple {dtype} callback {callback}")
    if not mods:
        raise Gap("needs primitive: condition with no combat modifier")
    return mods


# --------------------------------------------------------------------------
# Public
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def specs():
    """Condition name -> spec. Python modifiers (TemplePlus and Sagenlicht)
    take priority over OpenTemple's C# port of the base-game ones."""
    out = dict(_cs_specs())
    out.update(_python_specs())
    return out


@lru_cache(maxsize=None)
def modifiers(name):
    """(mods, source) for a condition: mods are (stat, value) with value an
    int or ("arg", n)/("neg", ...). Raises Gap."""
    spec = specs().get(name)
    if spec is None:
        raise Gap("source: condition not vendored (" + name + ")")
    if "hooks" in spec:
        return tuple(_python_mods(spec)), spec["source"]
    return tuple(_cs_mods(spec)), spec["source"]


def resolve(value, args):
    """A modifier value against condition_add_with_args arguments."""
    if isinstance(value, int):
        return value
    if isinstance(value, tuple) and value[0] == "neg":
        inner = resolve(value[1], args)
        return -inner
    if isinstance(value, tuple) and value[0] == "param":
        raise Gap("idiom: hook parameter bonus")
    if isinstance(value, tuple) and value[0] == "arg":
        n = value[1]
        if n >= len(args):
            raise Gap("idiom: condition argument not supplied")
        v = args[n]
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        raise Gap("idiom: condition argument the tracer cannot compute")
    raise Gap("idiom: modifier value " + str(value))


def convert_all():
    """Every sp-* condition: converted modifiers or its gap."""
    out = []
    for name in sorted(specs()):
        if not name.startswith("sp-"):
            continue
        try:
            mods, source = modifiers(name)
            out.append(dict(name=name, status="converted", mods=mods, source=source))
        except Gap as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, source=specs()[name]["source"]))
    return out
