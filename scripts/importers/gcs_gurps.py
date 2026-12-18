"""GURPS 4e rules from the GCS Master Library, converted to engine rules.

The GCS Master Library (vendor/gcs-library/, upstream commit pinned in its
UPSTREAM.json) stores GURPS traits, skills, techniques, spells, equipment and
finished character sheets as structured JSON: weapons with thrust/swing damage
and damage types, feature lists (attribute_bonus, dr_bonus, weapon_bonus,
skill_bonus, ...), skill difficulties and defaults, spell costs, and for every
sheet the values GCS itself computed (weapon skill levels, damage, Parry,
Dodge, hit points, DR by location). This module maps those fields onto the
effect vocabulary of scripts/abilities.py the way scripts/d35e_import.py does
for D35E. It reads no prose and makes no per-entry judgement: every rule comes
from one of the idiom mappings below, and a field no mapping covers raises
Unsupported with the missing primitive or idiom as its tag.

Idioms (all code, applied to every record alike):

* A weapon (on a trait, spell or equipment row) becomes a ``profile``. Damage
  ``thr``/``sw`` plus a base is GURPS basic damage at the wielder's ST
  (gcs_gurps_lib.basic_damage, GCS's own arithmetic); a leveled base is
  multiplied by the trait level. Physical damage types (cr, cut, imp, pi-, pi,
  pi+, pi++) carry no engine damage kind; their wounding multiplier is listed as
  omitted, because the hybrid engine applies no GURPS wounding step. ``burn``
  maps to fire and ``cor`` to acid. A range ``A/B`` (yards, or ``xN`` times ST)
  becomes a ranged profile with ``max_range`` B in feet. The d20 accuracy is
  the sheet's, as with D35E weapons (params ``attack``).
* attribute_bonus to dodge, parry and block by the same amount (Combat
  Reflexes, Enhanced Defenses (All)) becomes an encounter ``mod`` of
  ``defense``, which the engine adds to whichever active defense is chosen. A
  Dodge-only bonus becomes ``mod dodge``.
* dr_bonus on the torso (location ``torso`` or ``all``) against every damage
  type (no specialization, or ``all``) becomes an encounter ``mod`` of ``dr``
  (abilities DR_MOD), the amounts summed: the card's DR is GCS's torso
  ``calc.dr.all`` (creature_card), the value these features add up to. DR on
  other locations only is listed as omitted (the engine has no hit
  locations); DR against one damage type (``piercing and cutting``,
  ``frontal``) is a gap, since engine profiles carry no GURPS damage type.
* A skill or technique becomes a 3d6 ``native_check`` against its level
  (attribute + difficulty + points, GURPS B170; a technique from its default
  plus points, capped at its limit). It is a rollable check with no attached
  combat effect.
* A spell with a weapon (missile, jet and melee spells) becomes a
  ``native_check`` against the spell skill whose success fires the weapon's
  profile; its energy is paid as ``fatigue``. Damage given per point of energy
  is multiplied by the energy spent.
* A .gcs character sheet becomes a fight card (creature_card) from GCS's
  computed values. The d20 values the hybrid engine also needs (AC, touch AC,
  initiative, saves, attack bonus) have no approved GURPS conversion
  (migration/GM_RULINGS_REQUIRED.md), so the caller supplies them; FIXTURE is
  a labelled fixture for fights.

    python scripts/importers/gcs_gurps.py            # summary counts
    python scripts/importers/gcs_gurps.py --markdown # gap table
"""

import argparse
import copy
import importlib
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import gcs_gurps_lib as lib
    from .codex_gurps3e_lib import translate
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
    import gcs_gurps_lib as lib
    from codex_gurps3e_lib import translate


def _scripts(name):
    """A module of scripts/, under whichever name this module was loaded with."""
    if __package__ and __package__.startswith("scripts."):
        return importlib.import_module("scripts." + name)
    return importlib.import_module(name)

Unsupported = lib.Unsupported
NAME = "gcs_gurps"
EDITION = "gurps4"

# Codex family -> GCS record kind.
FAMILIES = {
    "gurps_trait": "trait",
    "gurps_skill": "skill",
    "gurps_technique": "technique",
    "gurps_spell": "spell",
    "gurps_gear": "gear",
    "gurps_creature": "creature",
}

# Codex book (substring) -> library folder whose records are the same
# statblocks. Used as a preference for list records and as a requirement for
# creatures, whose same-named statblocks differ between books.
BOOK_FOLDERS = (
    ("Dungeon Fantasy Monsters 1", "Library/Dungeon Fantasy/Dungeon Fantasy Monsters 1/"),
    ("Dungeon Fantasy 5", "Library/Dungeon Fantasy/Dungeon Fantasy 5/"),
    ("Dungeon Fantasy 9", "Library/Dungeon Fantasy/Dungeon Fantasy 9/"),
    ("Low-Tech", "Library/Low Tech/"),
    ("Ultra-Tech", "Library/Ultra Tech/"),
    ("Martial Arts", "Library/Martial Arts/"),
    ("Thaumatology", "Library/Thaumatology/"),
    ("Magic", "Library/Magic/"),
    ("Powers", "Library/Powers/"),
    ("Banestorm", "Library/Banestorm/"),
    ("Lands Out Of Time", "Library/Lands Out of Time/"),
    ("Basic Set", "Library/Basic Set/"),
)


def book_folder(book):
    book = book or ""
    for needle, folder in BOOK_FOLDERS:
        if needle.casefold() in book.casefold():
            return folder
    if book.strip().casefold() == "gurps fantasy":
        return "Library/Fantasy/"
    return None


# ---------------------------------------------------------------------------
# Indexes
# ---------------------------------------------------------------------------


def _kind_of(ext, row):
    if ext == "adq":
        return "trait"
    if ext == "spl":
        return "spell"
    if ext == "eqp":
        return "gear"
    if ext == "skl":
        # GCS marks a technique by its single default and a bare difficulty.
        technique = "default" in row and "/" not in (row.get("difficulty") or "/")
        return "technique" if technique else "skill"
    raise ValueError(ext)


@lru_cache(maxsize=1)
def index():
    """{kind: {name key: [(path, row)]}} plus base-name keys under kind+'~'."""
    out = {}
    for ext in ("adq", "skl", "spl", "eqp"):
        for path, row in lib.records(ext):
            kind = _kind_of(ext, row)
            out.setdefault(kind, {}).setdefault(lib.key(lib.row_name(row)), []).append((path, row))
            out.setdefault(kind + "~", {}).setdefault(lib.base(lib.row_name(row)), []).append(
                (path, row))
    for path, sheet in lib.sheets():
        name = (sheet.get("profile") or {}).get("name") or Path(path).stem
        out.setdefault("creature", {}).setdefault(lib.key(name), []).append((path, sheet))
    return out


def candidates(kind, name):
    """Records of one kind matching a name: exact key first, then base name."""
    idx = index()
    hits = idx.get(kind, {}).get(lib.key(name))
    if hits:
        return hits
    if kind == "creature":
        return []
    hits = idx.get(kind + "~", {}).get(lib.base(name))
    if hits:
        return hits
    # A generic name for specific variants: "Claws" for "Sharp Claws",
    # "Striker" for "Crushing Striker (@Body Part@)".
    tail = " " + lib.base(name)
    return [h for b, rows in sorted(idx.get(kind + "~", {}).items()) if b.endswith(tail)
            for h in rows] if lib.base(name) else []


def find(kind, name, book=None, *, strict_book=False):
    """(path, record) for a name. A record from the Codex book's own folder
    wins; otherwise the library preference order decides."""
    hits = candidates(kind, name)
    if not hits:
        raise KeyError(f"no GCS {kind} {name}")
    folder = book_folder(book)
    if kind == "creature" and strict_book and not folder:
        raise Unsupported("source: GCS statblock is from another book",
                          ", ".join(sorted({h[0].split("/")[1] for h in hits})))
    if folder:
        same = [h for h in hits if h[0].startswith(folder)]
        if same:
            return same[0]
        if strict_book:
            raise Unsupported("source: GCS statblock is from another book",
                              ", ".join(sorted({h[0].split("/")[1] for h in hits})))
    return hits[0]


def receipt(path, row, **extra):
    return dict(source=lib.SOURCE + path + "@" + lib.commit()[:12], sha256=lib.digest(row),
                name=lib.row_name(row) or (row.get("profile") or {}).get("name"), **extra)


# ---------------------------------------------------------------------------
# Weapons
# ---------------------------------------------------------------------------

PHYSICAL = {"cr", "cut", "imp", "pi-", "pi", "pi+", "pi++"}
ENERGY = {"burn": "fire", "cor": "acid"}
OTHER_TYPES = {"tox": "toxic damage", "fat": "fatigue damage", "aff": "affliction",
               "cr ex": "explosive damage", "burn ex": "explosive damage",
               "spec.": "special damage", "special": "special damage",
               "kb": "knockback-only damage", "freezing": "freezing damage"}
RANGE = re.compile(r"^(x?)([\d.,]+)/(x?)([\d.,]+)$|^(x?)([\d.,]+)$")


def damage_kind(text):
    """(engine damage kind or None, omitted note) for a GCS damage type."""
    t = " ".join((text or "").split()).casefold()
    if t in PHYSICAL:
        return None, f"GURPS wounding modifier for {t} (the hybrid engine applies none)"
    if t in ENERGY:
        return ENERGY[t], None
    if not t:
        raise Unsupported("source: weapon without damage type")
    label = OTHER_TYPES.get(t)
    if label is None:
        for prefix, name in OTHER_TYPES.items():
            if t.startswith(prefix + " ") or t.startswith(prefix + "/"):
                label = name
                break
    raise Unsupported("needs primitive: " + label if label else "damage type idiom: " + t)


def _yards(text, st):
    mult, number = text[0] == "x", float(text.lstrip("x").replace(",", ""))
    return number * st if mult else number


def weapon_range(text, st):
    """max_range in feet for a GCS range text (yards, or xN of ST)."""
    t = (text or "").replace(" ", "")
    m = RANGE.match(t)
    if not m:
        raise Unsupported("range idiom: " + t)
    far = (m[3] or "") + m[4] if m[4] else (m[5] or "") + m[6]
    feet = int(round(_yards(far, st) * 3))
    if feet < 1:
        raise Unsupported("source: zero range")
    return feet


def weapon_dice(damage, *, st, level=1):
    """(dice count, adds) of one GCS weapon damage block."""
    if damage.get("armor_divisor"):
        raise Unsupported("needs primitive: armor divisor")
    if damage.get("fragmentation"):
        raise Unsupported("needs primitive: fragmentation damage")
    n, adds = 0, 0
    mode = damage.get("st")
    if mode in ("thr", "sw"):
        n, adds = lib.basic_damage(st, mode)
    elif mode:
        raise Unsupported("needs primitive: damage from " + mode)
    if damage.get("base"):
        dn, da = lib.parse_dice(damage["base"])
        n, adds = n + dn, adds + da
    if damage.get("base_leveled"):
        dn, da = lib.parse_dice(damage["base_leveled"])
        n, adds = n + dn * level, adds + da * level
    if n < 1:
        raise Unsupported("source: weapon without damage dice")
    per_die = damage.get("modifier_per_die")
    if per_die:
        if type(per_die) is not int:
            raise Unsupported("fractional damage modifier per die")
        adds += per_die * n  # GCS: a flat modifier for every die rolled
    if n > 99:
        raise Unsupported("more than 99 damage dice")
    return n, adds


def weapon_effect(weapon, *, st, attack, level=1, energy=None):
    """A profile effect and the list of what it leaves out."""
    damage = dict(weapon.get("damage") or {})
    kind_text = damage.get("type") or ""
    per_point = re.fullmatch(r"(.*?)\s*/\s*point", kind_text.strip())
    if per_point:
        if energy is None:
            raise Unsupported("needs primitive: damage per point of energy")
        kind_text = per_point[1]
    kind, note = damage_kind(kind_text)
    n, adds = weapon_dice(damage, st=st, level=level)
    if per_point:
        n, adds = n * energy, adds * energy
        if n > 99:
            raise Unsupported("more than 99 damage dice")
    effect = dict(op="profile", accuracy=attack, dice=f"{n}d6", bonus=adds)
    if kind:
        effect["damage_kind"] = kind
    omitted = [note] if note else []
    if weapon.get("range"):
        effect["ranged"] = True
        effect["max_range"] = weapon_range(weapon["range"], st)
        omitted.append("half-damage range " + weapon["range"].split("/")[0])
        if weapon.get("accuracy"):
            omitted.append("GURPS Acc " + str(weapon["accuracy"]))
    elif weapon.get("reach") and weapon["reach"] not in ("C", "1", "C,1"):
        omitted.append("reach " + weapon["reach"])
    strength = str(weapon.get("strength") or "").strip()
    if strength and strength != "0":
        omitted.append("GURPS ST requirement " + strength + " (skill penalty below it, hands, readiness)")
    if "U" in str(weapon.get("parry") or ""):
        omitted.append("parry " + str(weapon["parry"]) + " (unbalanced)")
    return effect, omitted


def other_modes(row, chosen):
    """A note naming the record's other weapon modes, which the rule leaves out."""
    rest = [w.get("usage") or "unnamed" for w in row.get("weapons") or []
            if w is not chosen and not w.get("hide")]
    return ["other attack modes (usage=): " + ", ".join(rest)] if rest else []


def choose_weapon(row, usage=None):
    weapons = row.get("weapons") or []
    if usage is not None:
        found = [w for w in weapons if (w.get("usage") or "").casefold() == usage.casefold()]
        if not found:
            raise KeyError("no weapon usage " + usage)
        return found[0]
    shown = [w for w in weapons if not w.get("hide")]
    return (shown or weapons)[0]


def _attack_rule(effect):
    return dict(time="main", effects=[effect])


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------

DEFENSES = ("dodge", "parry", "block")
SENSES = {"fright_check", "vision", "hearing", "taste_smell", "touch", "per"}
OUT_OF_TURN = {
    "skill_bonus": "skill bonus (skill rolls are outside the fight turn)",
    "spell_bonus": "spell skill bonus",
    "reaction_bonus": "reaction modifier",
    "conditional_modifier": "situational modifier",
    "cost_reduction": "character-point cost reduction",
    "title_note": "title note",
    "contained_weight_reduction": "container weight",
    "skill_point_bonus": "skill point bonus",
}


# dr_bonus locations the card's torso DR includes (creature_card).
TORSO_DR = {"torso", "all"}
# DR a record's notes state against some damage types only, beyond its
# features: Reflex and Nanoweave "DR+8 vs. piercing and cutting", "12 DR
# against piercing and cutting attacks". The same gap as a specialized
# dr_bonus feature (Monocrys), so the record does not convert with it dropped.
DR_NOTE = re.compile(r"\bDR\b[^;]*?\b(?:vs\.?|against)\s", re.IGNORECASE)


def dr_note(row):
    """The notes' statement of DR against particular damage types, or None."""
    for field in ("notes", "local_notes"):
        text = str(row.get(field) or "")
        m = DR_NOTE.search(text)
        if m:
            return text.strip()
    return None


def dr_feature(feature, amount):
    """The torso DR one dr_bonus feature adds, or (None, omitted note)."""
    special = (feature.get("specialization") or "all").strip()
    if special.casefold() != "all":
        raise Unsupported("needs primitive: DR against one damage type", special)
    locations = feature.get("locations") or []
    if not locations:
        raise Unsupported("source: dr_bonus without a location")
    if TORSO_DR & {str(x).casefold() for x in locations}:
        return amount, None
    return None, f"DR {amount:+} on {', '.join(locations)} (the engine's DR is the torso's)"


def feature_effects(row, level, group):
    """Encounter modifiers for a record's features, and what is left out."""
    effects, omitted, defenses, dr = [], [], {}, 0
    for feature in row.get("features") or []:
        kind = feature.get("type")
        amount = feature.get("amount", 0)
        if feature.get("per_level"):
            amount = amount * level
        if kind == "attribute_bonus":
            attribute = feature.get("attribute")
            if feature.get("multiply"):
                raise Unsupported("needs primitive: multiplied attribute")
            if attribute in DEFENSES and not feature.get("limitation"):
                defenses[attribute] = defenses.get(attribute, 0) + amount
            elif attribute in SENSES:
                omitted.append(f"{attribute} {amount:+}")
            else:
                raise Unsupported(translate.attribute_gap(str(attribute)))
        elif kind == "dr_bonus":
            torso, note = dr_feature(feature, amount)
            if note:
                omitted.append(note)
            else:
                dr += torso
        elif kind in ("weapon_bonus", "weapon_parry_bonus", "weapon_min_st_bonus",
                      "weapon_block_bonus", "weapon_acc_bonus"):
            raise Unsupported("needs primitive: per-weapon modifier (" + kind + ")")
        elif kind in OUT_OF_TURN:
            omitted.append(OUT_OF_TURN[kind])
        else:
            raise Unsupported("feature idiom: " + str(kind))
    if defenses:
        values = set(defenses.values())
        if set(defenses) == set(DEFENSES) and len(values) == 1:
            stat, value = "defense", values.pop()
        elif set(defenses) == {"dodge"}:
            stat, value = "dodge", defenses["dodge"]
        else:
            raise Unsupported("needs primitive: modifier to one active defense (" +
                              "/".join(sorted(defenses)) + ")")
        if type(value) is not int:
            raise Unsupported("fractional defense modifier")
        effects.append(dict(op="mod", stat=stat, value=value, until="encounter",
                            group=f"{group}.{stat}"))
    if dr:
        if type(dr) is not int or dr < 0:
            raise Unsupported("source: fractional or negative DR", str(dr))
        note = dr_note(row)
        if note:
            raise Unsupported("needs primitive: DR against one damage type", note)
        effects.append(dict(op="mod", stat="dr", value=dr, until="encounter", group=f"{group}.dr"))
    return effects, omitted


# What a feature the fight turn does not use would need to matter there.
WANTS = (
    ("skill bonus", translate.SKILL_GAP),
    ("spell skill bonus", "needs primitive: spell skill modifier"),
    ("reaction modifier", "needs primitive: reaction modifier"),
    ("situational modifier", "needs primitive: situational modifier"),
)


def no_rule(row, omitted):
    """Raise the gap for a record that produced no rule."""
    for modifier in row.get("modifiers") or []:
        if any(f.get("type") == "dr_bonus" for f in modifier.get("features") or []):
            # Low-Tech armor by material: the DR sits on coverage options
            # (Torso, Arms, ...) the buyer picks; none is chosen in the record.
            raise Unsupported("source: DR only on optional coverage modifiers (no coverage chosen)")
    located = [o for o in omitted if o.startswith("DR ")]
    if located:
        raise Unsupported("needs primitive: hit-location DR", "; ".join(located))
    for prefix, tag in WANTS:
        if any(o.startswith(prefix) for o in omitted):
            raise Unsupported(tag, "; ".join(omitted))
    if omitted:
        raise Unsupported("needs primitive: sense or check modifier", "; ".join(omitted))
    raise Unsupported("source: effect only in description")


def _validate(rules):
    abilities = _scripts("abilities")
    for rule in rules.values():
        if "seconds" in rule:
            abilities.validate_seconds(rule)
        for e in rule["effects"]:
            abilities.validate_effect(e, set())


def _group(name):
    return "gcs." + lib.key(name)


# ---------------------------------------------------------------------------
# Compile functions. Each returns ({ability label: rule}, receipt).
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# GURPS 4e power modifiers on an attack (Basic Set: Characters pp. B101-B117)
# ---------------------------------------------------------------------------
#
# A sheet names them on a trait with an attack: params {"modifiers": [{"name":
# "Takes Extra Time", "level": 1}, ...]}. Each changes the attack rule the way
# its Basic Set entry changes the attack in play; a modifier's point cost is
# not modelled (the engine has no character-point builder). One engine turn
# of a GURPS fighter is one second (abilities.validate_seconds).
#
#   Takes Extra Time (B117)   level L: a Ready of 1 second, doubled for each
#                             level after the first, then the attack: rule
#                             "seconds" 2^(L-1) + 1 with "ready_time" (a Ready
#                             is not Concentrate: no Will-3 roll)
#   Increased Range (B106)    level L: Max x2, x5, x10, x20, ... (2-5-10)
#   Reduced Range (B117)      level 1-3: Max /2, /5, /10
#   Costs Fatigue (B113)      fp N: N fatigue every use of an instantaneous
#                             ability such as Innate Attack
#   Reduced Fatigue Cost (B110) level L: L fatigue less per use (not below 0)
#   Takes Recharge (B117)     level 1-3: unavailable for 5 s, 15 s or 1 hour
#                             between uses, or 2, 5 or 10 times the time the
#                             ability takes, if longer (rule "cooldown": the
#                             turns between uses less the turn of use)
#   Unreliable (B117)         activation 5, 8, 11 or 14: a 3d6 roll at or
#                             under it each use, else nothing happens
#   Melee Attack (B112)       reach "C", "1", "C, 1" or "1, 2": the attack is
#                             melee (no range); longer reaches are refused
RANGE_STEPS = (2, 5, 10)
RANGE_DIVISORS = {1: 2, 2: 5, 3: 10}
RECHARGE = {1: (5, 2), 2: (15, 5), 3: (3600, 10)}
ACTIVATION = (5, 8, 11, 14)
MELEE_REACH = {"C": "close combat", "1": "reach 1", "C, 1": "reach C or 1",
               "1, 2": "reach 1 or 2"}
POWER_MODIFIERS = ("Takes Extra Time", "Increased Range", "Reduced Range", "Costs Fatigue",
                   "Reduced Fatigue Cost", "Takes Recharge", "Unreliable", "Melee Attack",
                   "Armor Divisor")
# Armor Divisor (B102): (2), (3), (5), (10) enhancements, (0.5), (0.2), (0.1)
# limitations; the profile's armor_divisor (abilities DR_BYPASS, B378).
ARMOR_DIVISOR_LEVELS = (2, 3, 5, 10, 0.5, 0.2, 0.1)
# What each other modifier of the Basic Set lists would need (codex rows).
POWER_MODIFIER_GAPS = {
    "Accurate": "needs primitive: Aim maneuver (Accuracy adds only when aiming)",
    "Inaccurate": "needs primitive: Aim maneuver (Accuracy adds only when aiming)",
    "Area Effect": "needs primitive: area attack dodged by diving out (innate attack area)",
    "Cone": "needs primitive: cone attack dodged by diving out (innate attack area)",
    "Jet": "needs primitive: jet attack (range in yards set by damage, parryable)",
    "Aura": "needs primitive: damage aura on contact",
    "Emanation": "needs primitive: area attack centred on the user (innate attack area)",
    "Rapid Fire": "needs primitive: rate of fire (extra hits by margin of success)",
    "Follow-Up": "needs primitive: follow-up attack carried by another attack",
    "Limited Use": "needs primitive: uses per day as a card pool on a GCS trait",
    "Reduced Time": "source: not allowed on attack powers (halves an activation the "
                    "engine models as already active)",
    "Resistible": "needs primitive: resistance roll against a fixed attribute penalty",
}


def range_multiple(level):
    return RANGE_STEPS[(level - 1) % 3] * 10 ** ((level - 1) // 3)


def _level(m, low=1, high=99):
    level = m.get("level")
    if type(level) is not int or not low <= level <= high:
        raise ValueError(f"{m['name']} level must be {low} to {high}")
    return level


def apply_power_modifiers(rule, modifiers):
    """(rule, omitted) for an attack rule with GURPS 4e power modifiers."""
    if not isinstance(modifiers, list):
        raise ValueError("modifiers must be a list")
    rule = copy.deepcopy(rule)
    profiles = [e for e in rule.get("effects", []) if e.get("op") == "profile"]
    if rule.get("time") != "main" or len(profiles) != 1 or len(rule["effects"]) != 1:
        raise Unsupported("source: power modifiers apply to an attack (one main-action profile)")
    effect = profiles[0]
    omitted, unreliable = [], None
    names = [m.get("name") if isinstance(m, dict) else None for m in modifiers]
    if len(set(names)) != len(names):
        raise ValueError("a power modifier is named twice")
    for m in modifiers:
        if not isinstance(m, dict) or m.get("name") not in POWER_MODIFIERS:
            name = m.get("name") if isinstance(m, dict) else m
            raise Unsupported(POWER_MODIFIER_GAPS.get(name, "source: power modifier with no "
                                                      "rule for the fight turn"), str(name))
        name = m["name"]
        allowed = {"name", {"Costs Fatigue": "fp", "Unreliable": "activation",
                            "Melee Attack": "reach", "Armor Divisor": "divisor"}.get(name, "level")}
        if set(m) - allowed:
            raise ValueError(f"unexpected {name} field " + ", ".join(sorted(set(m) - allowed)))
        if name == "Takes Extra Time":
            level = _level(m, 1, 10)
            rule.update(seconds=2 ** (level - 1) + 1, ready_time=True)
        elif name in ("Increased Range", "Reduced Range"):
            if not effect.get("ranged"):
                raise ValueError(name + " needs a ranged attack")
            if name == "Increased Range":
                effect["max_range"] = effect["max_range"] * range_multiple(_level(m, 1, 12))
            else:
                effect["max_range"] = max(1, effect["max_range"] // RANGE_DIVISORS[_level(m, 1, 3)])
            omitted.append("1/2D range scales with Max (the engine keeps no 1/2D)")
        elif name == "Costs Fatigue":
            fp = m.get("fp")
            if type(fp) is not int or not 1 <= fp <= 20:
                raise ValueError("Costs Fatigue fp must be 1 to 20")
            rule["fatigue"] = rule.get("fatigue", 0) + fp
        elif name == "Reduced Fatigue Cost":
            rule["fatigue"] = max(0, rule.get("fatigue", 0) - _level(m, 1, 20))
        elif name == "Takes Recharge":
            least, times = RECHARGE[_level(m, 1, 3)]
            rule["cooldown"] = max(least, times * rule.get("seconds", 1)) - 1
        elif name == "Unreliable":
            unreliable = m.get("activation")
            if unreliable not in ACTIVATION:
                raise ValueError("Unreliable activation must be 5, 8, 11 or 14")
            omitted.append("a failed activation may be retried each second for 1 FP")
        elif name == "Armor Divisor":
            divisor = m.get("divisor")
            if divisor not in ARMOR_DIVISOR_LEVELS or type(divisor) not in (int, float) or (
                    type(divisor) is float and divisor >= 1):
                raise ValueError("Armor Divisor divisor must be 2, 3, 5, 10, 0.5, 0.2 or 0.1")
            if "damage_kind" in effect:
                raise Unsupported("needs primitive: DR against an energy-typed innate attack "
                                  "(the engine's typed packets skip DR)", effect["damage_kind"])
            effect["armor_divisor"] = divisor
        elif name == "Melee Attack":
            reach = m.get("reach")
            if reach not in MELEE_REACH:
                raise ValueError("Melee Attack reach must be " + ", ".join(MELEE_REACH))
            for k in ("ranged", "max_range", "close_range"):
                effect.pop(k, None)
            if reach != "C":
                omitted.append(f"{MELEE_REACH[reach]} (the engine uses the card's reach)")
            omitted.append("the attack may parry")
    if rule.get("fatigue") == 0:
        del rule["fatigue"]
    if unreliable is not None:
        rule["effects"] = [dict(op="native_check", skill=unreliable, effects=rule["effects"])]
    if "Reduced Fatigue Cost" in names and not rule.get("fatigue") and "Costs Fatigue" not in names:
        raise ValueError("Reduced Fatigue Cost needs an ability that costs FP")
    return rule, omitted


def compile_trait(name, *, level=None, st=10, attack=0, usage=None, book=None, modifiers=None):
    path, row = find("trait", name, book)
    if level is None:
        level = int(row.get("levels") or 1)
    if type(level) is not int or level < 1:
        raise ValueError("invalid level")
    label = lib.row_name(row)
    effects, omitted = feature_effects(row, level, _group(label))
    rules = {}
    if effects:
        rules[label] = dict(time="initial", effects=effects)
    if row.get("weapons"):
        weapon = choose_weapon(row, usage)
        effect, notes = weapon_effect(weapon, st=st, attack=attack, level=level)
        attack_rule = _attack_rule(effect)
        if modifiers:
            attack_rule, notes2 = apply_power_modifiers(attack_rule, modifiers)
            notes = notes + notes2
        rules[label + (" (attack)" if effects else "")] = attack_rule
        omitted += notes + other_modes(row, weapon)
    elif modifiers:
        raise Unsupported("source: power modifiers apply to an attack (one main-action profile)")
    if not rules:
        no_rule(row, omitted)
    _validate(rules)
    extra = dict(modifiers=copy.deepcopy(modifiers)) if modifiers else {}
    return rules, receipt(path, row, level=level, omitted=omitted, **extra)


def compile_gear(name, *, st=10, attack=0, usage=None, book=None):
    path, row = find("gear", name, book)
    label = lib.row_name(row)
    effects, omitted = [], []
    try:
        effects, omitted = feature_effects(row, 1, _group(label))
    except Unsupported as exc:
        if exc.tag != "needs primitive: DR against one damage type" or not row.get("weapons"):
            raise
        omitted.append("DR bonus against one damage type (" + str(exc.detail) + ")")
    rules = {}
    if effects:
        rules[label] = dict(time="initial", effects=effects)
    if row.get("weapons"):
        weapon = choose_weapon(row, usage)
        effect, notes = weapon_effect(weapon, st=st, attack=attack)
        rules[label + (" (attack)" if effects else "")] = _attack_rule(effect)
        omitted += notes + other_modes(row, weapon)
    if not rules:
        no_rule(row, omitted)
    _validate(rules)
    return rules, receipt(path, row, omitted=omitted)


DIFFICULTY = {"e": 0, "a": -1, "h": -2, "vh": -3}


def relative_level(difficulty, points):
    """Skill level relative to its attribute (B170)."""
    if difficulty not in DIFFICULTY:
        raise Unsupported("skill difficulty idiom: " + str(difficulty))
    if type(points) is not int or points < 1:
        raise ValueError("points must be a positive integer")
    step = 0 if points == 1 else 1 if points < 4 else 1 + points // 4
    return DIFFICULTY[difficulty] + step


def compile_skill(name, *, attribute, points=1, book=None):
    """A 3d6 check against the skill's level from its controlling attribute
    score (``attribute``) and points spent."""
    path, row = find("skill", name, book)
    if type(attribute) is not int or attribute < 1:
        raise ValueError("attribute score required")
    diff = (row.get("difficulty") or "").split("/")
    if len(diff) != 2:
        raise Unsupported("skill difficulty idiom: " + str(row.get("difficulty")))
    if diff[1] == "w":
        raise Unsupported("needs primitive: wildcard skill points")
    level = attribute + relative_level(diff[1], points)
    rule = dict(time="main", manual=True,
                effects=[dict(op="native_check", skill=level, effects=[])])
    rules = {lib.row_name(row): rule}
    _validate(rules)
    return rules, receipt(path, row, attribute=diff[0], level=level)


def compile_technique(name, *, base, points=0, book=None):
    """A 3d6 check against a technique: its default (``base`` is the level of
    the skill or defense it defaults to) plus points, capped at its limit."""
    path, row = find("technique", name, book)
    if type(base) is not int or type(points) is not int or points < 0:
        raise ValueError("base level and points required")
    default = row.get("default") or {}
    if not default:
        raise Unsupported("source: technique without default")
    modifier = int(default.get("modifier") or 0)
    difficulty = (row.get("difficulty") or "").lower()
    if difficulty not in ("a", "h"):
        raise Unsupported("technique difficulty idiom: " + difficulty)
    gain = points if difficulty == "a" else max(0, points - 1)
    level = base + modifier + gain
    if "limit" in row:
        level = min(level, base + int(row["limit"]))
    rule = dict(time="main", manual=True,
                effects=[dict(op="native_check", skill=level, effects=[])])
    rules = {lib.row_name(row): rule}
    _validate(rules)
    return rules, receipt(path, row, default=default, level=level)


COST_RANGE = re.compile(r"^(\d+)\s*-\s*(\d+|magery)$", re.I)
CAST_TIMES = {"1 sec", "1-3 sec"}
# A fixed casting time of two or more seconds: the rule's "seconds".
MULTI_SECOND = re.compile(r"([2-9]|[1-9]\d+) sec")
# What the GURPS Magic (4e) description of a multi-second attack spell states
# beyond its GCS weapon record, recorded on the receipt so a dropped rider is
# named (Magic pp. 78, 194, 200).
FACING = "the caster must face the target (no facing in the engine)"
JET_RANGE = "jet range in yards set by the energy (the GCS record is a reach weapon)"
SPELL_NOTES = {
    "Breathe Fire": [FACING, JET_RANGE, "cast without hand gestures"],
    "Breathe Steam": [FACING, JET_RANGE, "cast without hand gestures",
                      "knockback and blinding on a face hit (as Steam Jet)",
                      "double damage to creatures of flame or ice (as Steam Jet)"],
    "Spit Acid": [FACING, JET_RANGE, "cast without hand gestures",
                  "knockback and blinding on a face hit (as Acid Jet)",
                  "cannot be parried"],
    "Lightning Stare": [FACING, "range 2 yards per energy (the GCS record is a reach weapon)",
                        "cast without hand gestures"],
}


def compile_spell(name, *, level, energy=1, attack=0, magery=0, st=10, book=None):
    """A spell with a GCS weapon: a check against the spell skill (``level``)
    whose success fires the weapon, paying ``energy`` as fatigue."""
    path, row = find("spell", name, book)
    if not row.get("weapons"):
        raise Unsupported("source: effect only in description")
    if (row.get("casting_cost") or "").strip() in ("0", "-", ""):
        raise Unsupported("casting cost idiom: " + ((row.get("casting_cost") or "").strip() or "none"))
    if type(level) is not int or type(energy) is not int or energy < 1:
        raise ValueError("spell level and energy required")
    time = (row.get("casting_time") or "").strip().casefold()
    seconds = MULTI_SECOND.fullmatch(time)
    if time not in CAST_TIMES and not seconds:
        raise Unsupported("source: casting time " + time + " (not a fixed number of seconds)")
    cost = (row.get("casting_cost") or "").strip()
    m = COST_RANGE.match(cost)
    if m:
        top = magery if m[2].casefold() == "magery" else int(m[2])
        if not int(m[1]) <= energy <= top:
            raise ValueError(f"energy {energy} outside casting cost {cost}")
    elif cost.isdigit():
        if energy != int(cost):
            raise ValueError("energy must equal casting cost " + cost)
    else:
        raise Unsupported("casting cost idiom: " + cost)
    effect, omitted = weapon_effect(choose_weapon(row), st=st, attack=attack, energy=energy)
    rule = dict(time="main", manual=True, fatigue=energy,
                effects=[dict(op="native_check", skill=level, effects=[effect])])
    if seconds:
        # Multi-second casting (abilities.validate_seconds): one main action
        # per second of Concentrate, the roll at the end of the last.
        rule["seconds"] = int(seconds[1])
    if time == "1-3 sec":
        omitted.append("missile charged and thrown in one main action")
    omitted += [n for n in SPELL_NOTES.get(row.get("name"), []) if n not in omitted]
    rules = {lib.row_name(row): rule}
    _validate(rules)
    return rules, receipt(path, row, energy=energy, omitted=omitted)


# ---------------------------------------------------------------------------
# Creatures: .gcs sheets as fight cards.
# ---------------------------------------------------------------------------

# Labelled fixture for the d20 values no GURPS conversion is approved for
# (migration/GM_RULINGS_REQUIRED.md). ``accuracy: martial_band`` takes each
# weapon's attack bonus from the lower end of the d20 range that
# scripts/sheets.py MARTIAL pairs with the weapon's GCS skill level, the same
# reference-only band the sheet compiler reports as martial_bab_reference_only.
FIXTURE = dict(ac=10, touch=10, initiative=0, saves=dict(fort=0, ref=0, will=0),
               accuracy="martial_band")
FIXTURE_LABEL = ("d20 values from the translator tables: scores by exchange-rates.md "
                 "(3.5e score to GURPS attribute), AC 10 + Dex with DR kept, initiative Dex, "
                 "saves HD // 3 + Con/Dex/Wis, attack by wargame-profile-conversion.md "
                 "(GURPS skill to WS to 3.5e attack)")
MARTIAL = [(0, 10), (2, 12), (5, 14), (8, 16), (11, 18), (15, 20), (18, 22)]


def martial_band(skill):
    """The 3.5e attack total for a GURPS weapon skill, by the translator's
    tables (translator_scores.gurps_attack)."""
    return _scripts("translator_scores").gurps_attack(skill)


def d20(card, sm=None):
    """The card's 3.5e scores, AC, initiative, Hit Dice, hit points, damage
    and saves from its GURPS attributes, by the translator's tables."""
    return _scripts("translator_scores").gurps_d20(card, sm)


def _attr(sheet, key):
    for a in sheet.get("attributes") or []:
        if a.get("attr_id") == key:
            return (a.get("calc") or {}).get("value")
    return None


CALC_DAMAGE = re.compile(r"^(\d+)d([+-]\d+)?\s+(.+)$")


def _sheet_weapons(sheet):
    """(owner name, weapon) for every weapon on traits and carried equipment."""
    for row in lib.walk(sheet.get("traits")):
        if row.get("disabled"):
            continue
        for w in row.get("weapons") or []:
            yield lib.row_name(row), w
    for row in lib.walk(sheet.get("equipment")):
        if row.get("equipped") is False:
            continue
        for w in row.get("weapons") or []:
            yield lib.row_name(row), w


def card_weapon(owner, weapon, *, st, accuracy):
    calc = weapon.get("calc") or {}
    text = " ".join((calc.get("damage") or "").split())
    m = CALC_DAMAGE.match(text)
    if not m:
        raise Unsupported("damage formula " + (text or "(empty)"))
    if "(" in m[3]:
        raise Unsupported("needs primitive: armor divisor")
    level = calc.get("level")
    if type(level) is not int:
        raise Unsupported("source: weapon without skill level")
    kind, note = damage_kind(m[3])
    effect = dict(op="profile", accuracy=martial_band(level) if accuracy == "martial_band"
                  else int(accuracy), dice=f"{int(m[1])}d6", bonus=int(m[2] or 0))
    if kind:
        effect["damage_kind"] = kind
    omitted = [note] if note else []
    if weapon.get("range"):
        effect["ranged"] = True
        effect["max_range"] = weapon_range(weapon["range"], st)
    label = weapon.get("usage") or owner
    if weapon.get("usage") and owner and owner.casefold() not in ("natural attacks",):
        label = f"{owner} ({weapon['usage']})"
    return label, effect, level, omitted


def _sheet_record(name, book=None, *, strict_book=False):
    return find("creature", name, book, strict_book=strict_book)


def creature_card(name, *, fused, book=None, strict_book=False):
    """An engine sheet card for a GCS character sheet (.gcs): hit points,
    Dodge, Parry and torso DR as GCS computed them, and each weapon as a
    profile. ``fused`` supplies the d20 values (ac, touch, initiative, saves,
    accuracy); FIXTURE is the labelled fixture. Returns (card, gaps)."""
    if not isinstance(fused, dict) or set(fused) != set(FIXTURE):
        raise ValueError("explicit fused d20 values required: " + ", ".join(sorted(FIXTURE)))
    path, sheet = _sheet_record(name, book, strict_book=strict_book)
    st = _attr(sheet, "st")
    hp = _attr(sheet, "hp")
    if type(st) is not int or type(hp) is not int or hp < 1:
        raise Unsupported("source: sheet without ST or HP")
    abilities, omitted, gaps = {}, [], Counter()
    best, parry = None, None
    for owner, weapon in _sheet_weapons(sheet):
        try:
            label, effect, level, notes = card_weapon(owner, weapon, st=st,
                                                      accuracy=fused["accuracy"])
        except Unsupported as exc:
            gaps[exc.tag] += 1
            omitted.append(f"{owner} {weapon.get('usage') or ''}".strip() + f": {exc}")
            continue
        while label in abilities:
            label += " (again)"
        abilities[label] = _attack_rule(effect)
        omitted += [f"{label}: {n}" for n in notes if n not in omitted]
        p = str((weapon.get("calc") or {}).get("parry") or "")
        m = re.match(r"^(\d+)", p)
        if m and not weapon.get("range"):
            parry = max(parry or 0, int(m[1]))
        if best is None or level > best[0]:
            best = (level, label, effect)
    if not abilities:
        tag = sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if gaps else \
            "source: no weapons"
        raise Unsupported(tag)
    extra = 0
    for row in lib.walk(sheet.get("traits")):
        if lib.base(lib.row_name(row)) == "extra attack" and not row.get("disabled"):
            extra += int((row.get("calc") or {}).get("level") or row.get("levels") or 1)
    if extra and not best[2].get("ranged"):
        effect = dict(best[2], offsets=[0] * (extra + 1))
        # First, so a policy that takes the first attack uses every swing.
        abilities = {best[1] + f" (Extra Attack {extra})": _attack_rule(effect), **abilities}
    dodge = ((sheet.get("calc") or {}).get("dodge") or [None])[0]
    torso = [loc for loc in ((sheet.get("settings") or {}).get("body_type") or {}).get(
        "locations", []) if loc.get("id") == "torso"]
    dr = int(((torso[0].get("calc") or {}).get("dr") or {}).get("all", 0)) if torso else 0
    if not torso:
        gaps["source: no torso hit location"] += 1
        omitted.append("DR: no torso location, DR 0 used")
    for row in lib.walk(sheet.get("spells")):
        if row.get("children") is None:
            gaps["spells"] += 1
            omitted.append("spell " + lib.row_name(row))
    passive = sorted({lib.row_name(row) for row in lib.walk(sheet.get("traits"))
                      if row.get("children") is None and not row.get("weapons")
                      and not row.get("disabled") and lib.base(lib.row_name(row)) != "extra attack"})
    if passive:
        gaps["traits"] += len(passive)
        omitted.append("traits not applied: " + ", ".join(passive))
    attributes = {k: _attr(sheet, k) for k in ("st", "dx", "iq", "ht", "will", "per")}
    card = {
        "name": (sheet.get("profile") or {}).get("name") or Path(path).stem,
        "system": "35",
        "status": "GCS sheet conversion",
        "source": lib.SOURCE + path + "@" + lib.commit()[:12] + " sha256 " + lib.digest(sheet),
        "scope": "GCS computed HP, Dodge, Parry, torso DR and weapon damage; d20 values "
        "supplied by the caller; everything else is listed under omitted.",
        "reviewed": False,
        "hp": hp,
        "ac": int(fused["ac"]),
        "touch": int(fused["touch"]),
        "dr": dr,
        "sr": 0,
        "defense": parry if parry is not None else int(dodge or 0),
        "initiative": int(fused["initiative"]),
        "bab": max(e["effects"][0]["accuracy"] for e in abilities.values()),
        "saves": {k: int(v) for k, v in fused["saves"].items()},
        "abilities": abilities,
        "omitted": omitted,
        # The subject's resisting attributes for a resisted spell
        # (abilities.Turn.quick_contest), as GCS computed them.
        "native_attributes": {k: v for k, v in attributes.items() if type(v) is int},
        "notes": ["GURPS attributes " + ", ".join(f"{k.upper()} {v}" for k, v in attributes.items()
                                                    if v is not None)],
    }
    if dodge is not None:
        card["dodge"] = int(dodge)
    if parry is None:
        card["notes"].append("no parrying weapon: hybrid defense set to the GCS Dodge")
    sm = (sheet.get("profile") or {}).get("SM")
    return d20(card, sm if type(sm) is int else None), gaps


def creature_report(name, *, fused, reviewed=False, book=None):
    """Compile a GCS creature the way characters.compile_files compiles a
    sheet. Raises Unsupported when the creature does not convert."""
    import tempfile
    characters = _scripts("characters")
    card, _ = creature_card(name, fused=fused, book=book)
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "gcs-creature.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a fighter name from
    creature_names(), or None. The hook fight.py needs is one line in
    fight.sheet(): ``found = gcs_gurps.fight_sheet(name)``, returning
    ``found[:2]`` when it is not None."""
    sheet_name = creature_names().get(name)
    if sheet_name is None:
        return None
    report = creature_report(sheet_name, fused=dict(FIXTURE), reviewed=True)
    notes = [FIXTURE_LABEL] + ["left out: " + x for x in report["card"].get("omitted", [])]
    return report, {}, notes


@lru_cache(maxsize=1)
def creature_names():
    """{fighter slug: GCS sheet name} for every .gcs sheet that converts, the
    names fight.py could list (see migration/IMPORT_gcs_gurps.md)."""
    out = {}
    for key, hits in sorted(index().get("creature", {}).items()):
        name = (hits[0][1].get("profile") or {}).get("name") or Path(hits[0][0]).stem
        try:
            creature_card(name, fused=FIXTURE)
        except (Unsupported, ValueError):
            continue
        out.setdefault(re.sub(r"[^a-z0-9]+", "-", key).strip("-") + "-gcs", name)
    return out


# ---------------------------------------------------------------------------
# Codex rows
# ---------------------------------------------------------------------------

SAMPLE = dict(st=10, attack=5, attribute=10, points=1, base=12, level=12, energy=1, magery=3)


def sample_params(kind, row):
    if kind in ("trait", "gear"):
        return dict(st=SAMPLE["st"], attack=SAMPLE["attack"])
    if kind == "skill":
        return dict(attribute=SAMPLE["attribute"], points=SAMPLE["points"])
    if kind == "technique":
        return dict(base=SAMPLE["base"], points=SAMPLE["points"])
    if kind == "spell":
        cost = (row.get("casting_cost") or "").strip()
        m = COST_RANGE.match(cost)
        energy = int(cost) if cost.isdigit() else int(m[1]) if m else SAMPLE["energy"]
        return dict(level=SAMPLE["level"], energy=energy, magery=SAMPLE["magery"],
                    attack=SAMPLE["attack"])
    raise ValueError(kind)


COMPILE = dict(trait=compile_trait, gear=compile_gear, skill=compile_skill,
               technique=compile_technique, spell=compile_spell)


def convert_row(family, book, name):
    """dict(status, tag?, kind, params?, rules?, receipt?) for one Codex row."""
    kind = FAMILIES.get(family)
    if kind is None:
        return None
    try:
        if kind == "creature":
            card, gaps = creature_card(name, fused=FIXTURE, book=book, strict_book=True)
            return dict(status="converted", kind=kind, name=name, book=book,
                        params=dict(fused="FIXTURE"), rules=card["abilities"],
                        omitted=dict(gaps))
        path, row = find(kind, name, book)
        params = sample_params(kind, row)
        rules, rec = COMPILE[kind](name, book=book, **params)
        return dict(status="converted", kind=kind, name=name, book=book, params=params,
                    rules=rules, receipt=rec)
    except KeyError:
        return dict(status="unsupported", kind=kind, name=name, book=book,
                    tag="source: no GCS record of this name")
    except Unsupported as exc:
        return dict(status="unsupported", kind=kind, name=name, book=book, tag=exc.tag,
                    detail=exc.detail)
    except ValueError as exc:
        return dict(status="unsupported", kind=kind, name=name, book=book,
                    tag="sample parameters refused", detail=str(exc))


@lru_cache(maxsize=1)
def codex_rows():
    rule_sources = _scripts("rule_sources")
    return tuple((r["fam"], r.get("book"), r["name"]) for r in rule_sources.registry()
                 if r["fam"] in FAMILIES and rule_sources.edition(r["sys"]) == EDITION)


@lru_cache(maxsize=None)
def _result(family, book, name):
    return convert_row(family, book, name)


def codex_converted(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return False
    result = _result(family, book, name)
    return bool(result) and result["status"] == "converted"


def codex_gap(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return None
    result = _result(family, book, name)
    return None if result is None or result["status"] == "converted" else result["tag"]


def convert_codex():
    return [_result(f, b, n) for f, b, n in codex_rows()]


def summary(results):
    counts = {}
    for r in results:
        c = counts.setdefault(r["kind"], Counter())
        c[r["status"]] += 1
    gaps = Counter(r["tag"] for r in results if r["status"] != "converted")
    return counts, gaps


def markdown(results):
    counts, gaps = summary(results)
    lines = ["| Codex family | Rows | Converted |", "|---|---:|---:|"]
    for family, kind in FAMILIES.items():
        c = counts.get(kind, Counter())
        lines.append(f"| {family} | {sum(c.values())} | {c['converted']} |")
    lines += ["", "| Gap | Rows |", "|---|---:|"]
    for tag, n in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {tag} | {n} |")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--markdown", action="store_true")
    args = p.parse_args(argv)
    results = convert_codex()
    if args.markdown:
        print(markdown(results))
    else:
        counts, gaps = summary(results)
        print(json.dumps(dict(counts={k: dict(v) for k, v in counts.items()},
                              gaps=dict(gaps.most_common(25)),
                              creatures=len(creature_names())), indent=2))


if __name__ == "__main__":
    main()
