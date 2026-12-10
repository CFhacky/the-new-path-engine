"""Deterministic import of the vendored 5e SRD 5.1 database into engine rules.

vendor/5e-database holds the 2014 (SRD 5.1) English JSON of
https://github.com/5e-bits/5e-database at the commit pinned in
vendor/5e-database/UPSTREAM.json. This module reads those records and maps
their structured fields onto the engine, the way scripts/d35e_import.py does
for D35E:

* monsters become fight cards through the same edition-import path as the
  SRD 5.1 hobgoblin in fight.py (examples/characters/editions): the vendored
  record is the 5e source, examples/characters/editions/srd51-creature.layout.json
  maps it, and a generated fused overlay supplies the d20 totals and attacks;
* spells with structured damage or healing, a save or an attack roll become
  casting rules a sheet can carry;
* weapons become attack profiles for a wielder whose attack total and damage
  bonus the sheet supplies.

No prose is interpreted. The one piece of a description that is read is the
fixed stat-block header of an attack ("Melee Weapon Attack: +4 to hit, reach
5 ft." / "Ranged Weapon Attack: +4 to hit, range 80/320 ft."), parsed by one
anchored pattern and cross-checked against the structured ``attack_bonus``;
and the fixed area phrase "<N>-foot cone" of a save-based monster action. An
entry whose effect has no structured payload, or whose payload needs an engine
primitive that does not exist, raises Unsupported naming the gap.

The idiom mappings (all code, none per entry):

* attack totals: 3.5 BAB from the hit dice and the 5e type (TYPE_BAB) plus the
  ability modifier 5e used (5e attack bonus minus proficiency bonus). 5e
  proficiency is not added, as the compiler's 5e notes direct;
* saves: Fort from Con, Ref from Dex, Will from Wis (the compiler's 5e
  save_destinations); a listed 5e save proficiency is a good 3.5 save
  (2 + HD/2), otherwise poor (HD/3), plus the 3.5 modifier of the score;
* damage types: lightning is electricity, thunder is sonic; acid, cold, fire
  and force are themselves; necrotic, radiant, poison and psychic are carried
  under their 5e names (typed energy the target resists by that name);
* 5e damage immunity to a typed kind is the engine's "immune" resistance; 5e
  resistance (halving) and vulnerability to a typed kind are an initial rule
  of "halve.<kind>" / "vulnerable.<kind>" modifiers (abilities
  DAMAGE_RESPONSE); to physical damage they are listed as omitted.

Usage:
    python scripts/importers/dnd5e.py [--json | --markdown]
    python scripts/importers/dnd5e.py fight 5e-goblin vs 5e-owlbear
"""

import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

NAME = "dnd5e"
ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor" / "5e-database"
DATA = VENDOR / "src" / "2014" / "en"
SOURCE = "vendor/5e-database/src/2014/en/"
LAYOUT = ROOT / "examples" / "characters" / "editions" / "srd51-creature.layout.json"
# The engine requires a hybrid Parry. 5e has none and no sourced conversion is
# approved (GM_RULINGS_REQUIRED.md), so cards carry the same labelled fixture
# value fight.py gives D35E creatures.
DEFENSE = 10

if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

try:
    from . import _alignment as alignments
except ImportError:  # pragma: no cover - script use
    import _alignment as alignments


class Unsupported(ValueError):
    """A structured 5e field with no engine primitive. ``tag`` names it."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


PROSE = "source: effect only in description"
NO_SOURCE = "source: not in SRD 5.1 (no coded 5e record)"


# --------------------------------------------------------------------------
# Vendored records
# --------------------------------------------------------------------------

@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


@lru_cache(maxsize=None)
def table(name):
    """A vendored 5e-SRD-<name>.json, verified against its pinned digest."""
    rel = f"src/2014/en/5e-SRD-{name}.json"
    data = (VENDOR / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != upstream()["files"][rel]:
        raise ValueError("vendored file changed: " + rel)
    return tuple(json.loads(data.decode("utf8")))


def key(name):
    return " ".join(str(name).casefold().split())


@lru_cache(maxsize=None)
def records(name):
    out = {}
    for row in table(name):
        out.setdefault(key(row["name"]), row)
    return out


def record_digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def source_of(name, row):
    return SOURCE + f"5e-SRD-{name}.json@" + upstream()["commit"][:12] + " sha256 " + record_digest(row)


# --------------------------------------------------------------------------
# Shared idioms
# --------------------------------------------------------------------------

DICE = re.compile(r"([1-9][0-9]?)d([1-9][0-9]{0,3})(?:([+-])([0-9]{1,5}))?")
KIND = {"acid": "acid", "cold": "cold", "fire": "fire", "force": "force",
        "lightning": "electricity", "thunder": "sonic",
        "necrotic": "necrotic", "radiant": "radiant", "poison": "poison", "psychic": "psychic"}
PROFILE_KINDS = {"acid", "cold", "electricity", "fire", "force", "sonic", "necrotic", "radiant", "poison",
                 "psychic"}
PHYSICAL = {"bludgeoning", "piercing", "slashing"}


def damage_responses(resistances, vulnerabilities, gaps, omitted):
    """A 5e creature's resistances and vulnerabilities to typed kinds as one
    initial rule of "halve.<kind>" / "vulnerable.<kind>" modifiers for the
    encounter (abilities DAMAGE_RESPONSE: half, then double). An entry that
    names physical damage (bludgeoning, piercing, slashing, "from nonmagical
    attacks") is not a typed kind and stays omitted. Returns the rule or None."""
    effects = []
    for texts, response, tag, label in (
            (resistances, "halve", "needs primitive: halving physical damage resistance",
             "resists (half): "),
            (vulnerabilities, "vulnerable", "needs primitive: physical damage vulnerability",
             "vulnerable: ")):
        for text in texts:
            kind = KIND.get(key(text))
            if kind in PROFILE_KINDS:
                effects.append(dict(op="mod", stat=f"{response}.{kind}", value=1,
                                    group=f"5e.{response}.{kind}", until="encounter"))
            else:
                gaps[tag] += 1
                omitted.append(label + text)
    return dict(time="initial", effects=effects) if effects else None


SAVE = {"con": "fort", "dex": "ref", "wis": "will", "int": "will", "cha": "will"}


def mod(score):
    return (int(score) - 10) // 2


def split_dice(text):
    """'2d10 + 8' -> ('2d10', 8). Flat or compound dice are refused."""
    compact = re.sub(r"\s+", "", str(text))
    m = DICE.fullmatch(compact)
    if not m:
        if re.fullmatch(r"\d+", compact):
            raise Unsupported("needs primitive: flat damage without dice")
        raise Unsupported("dice formula", compact)
    bonus = int(m[4] or 0) * (-1 if m[3] == "-" else 1)
    return f"{m[1]}d{m[2]}", bonus


def dice_value(dice, bonus):
    """An engine amount: 'XdY', 'XdY+B' or 'XdY-B'."""
    if not bonus:
        return dice
    return f"{dice}{'+' if bonus > 0 else '-'}{abs(bonus)}"


def damage_kind(entry):
    raw = (entry.get("damage_type") or {}).get("index")
    if raw is None:
        raise Unsupported("source: damage without a type")
    if raw in PHYSICAL:
        return None
    if raw not in KIND:
        raise Unsupported("damage type " + raw)
    return KIND[raw]


def feet(text):
    m = re.fullmatch(r"(\d+) feet", str(text).strip())
    return int(m[1]) if m else None


# --------------------------------------------------------------------------
# Spells
# --------------------------------------------------------------------------

AREA_GAPS = {"cube": "needs primitive: cube area"}
# A line's width is printed only in its description ("a line 100 feet long and
# 5 feet wide", SRD 5.1 Lightning Bolt): abilities LINE_AREA "line_width".
LINE_WIDTH = re.compile(r"\b(\d+) (?:feet|ft\.) wide\b")
# Spells whose structured damage is one ray, beam or bolt of several: the count
# is only in the description. Converting one would understate the spell.
SEVERAL = {"scorching ray": "three rays", "eldritch blast": "beams by character level",
           "chain lightning": "three further targets"}


def spell_value(row, *, slot_level, level, mod_value, field):
    table_ = row.get(field) or {}
    if not table_:
        return None
    keys = sorted(int(k) for k in table_)
    if field == "damage_at_character_level":
        usable = [k for k in keys if k <= level]
        if not usable:
            raise ValueError("character level below the first damage step")
        text = table_[str(usable[-1])]
    else:
        if str(slot_level) not in table_:
            raise ValueError(f"no slot level {slot_level} entry for {row['name']}")
        text = table_[str(slot_level)]
    if "MOD" in text:
        if type(mod_value) is not int:
            raise ValueError("explicit spellcasting modifier (mod) required")
        text = text.replace("MOD", str(mod_value))
    compact = re.sub(r"\s+", "", text)
    m = re.fullmatch(r"(\d+d\d+)((?:[+-]-?\d+)*)", compact)
    if not m:
        raise Unsupported("dice formula", compact)
    bonus = sum(int(x) for x in re.findall(r"[+-]-?\d+", m[2].replace("+-", "-").replace("--", "+")))
    split_dice(m[1])
    return m[1], bonus


# Spells whose source text forbids an outcome the compiled rule would allow.
# Leaving the clause out would make the rule stronger than the spell, so they
# stay unconverted under a named engine gap.
FORBIDS = {
    "harm": "needs primitive: damage that cannot reduce below 1 hit point",
    "blight": "needs primitive: no effect on undead or constructs",
}

# Rules text each converted spell's compiled rule leaves out, read against
# the vendored description. A spell that compiles but is not listed here
# stays unconverted ("source: rules text not reviewed"), so an upstream bump
# cannot convert a spell whose riders nobody has read.
SPELL_OMITTED = {
    "acid arrow": ["2d4 acid at the end of the target's next turn (scales with slot)",
                   "half the initial damage on a miss"],
    "acid splash": ["optional second target within 5 feet of the first"],
    "burning hands": ["ignites unattended flammable objects"],
    "circle of death": [],
    "cone of cold": ["a creature killed becomes a frozen statue"],
    "cure wounds": ["healing another creature by touch (the rule heals the caster)",
                    "no effect on undead or constructs"],
    "finger of death": ["a humanoid killed rises as a zombie under the caster's command"],
    "fire bolt": ["ignites unattended flammable objects"],
    "fireball": ["spreads around corners", "ignites unattended flammable objects"],
    "freezing sphere": ["freezes water", "holding the globe to throw later"],
    "lightning bolt": ["ignites flammable objects that aren't worn or carried"],
    "poison spray": [],
    "ray of frost": ["speed reduced by 10 feet until the start of the caster's next turn"],
    "sacred flame": ["the target gains no benefit from cover"],
    "shatter": ["inorganic creatures save with disadvantage", "damages unattended objects"],
    "shocking grasp": ["advantage against a target in metal armour",
                       "the target can't take reactions until the start of its next turn"],
    "sunburst": ["blinded for 1 minute on a failed save (Constitution save ends it each turn)",
                 "undead and oozes save with disadvantage", "dispels magical darkness"],
    "vicious mockery": ["the target must hear the caster",
                        "disadvantage on the target's next attack roll before the end of its "
                        "next turn"],
}


def compile_spell(name, *, cost, slot_level=None, level=1, dc=None, attack=None, mod=None):
    """A 5e SRD spell as an engine casting rule. ``slot_level`` defaults to the
    spell's level; cantrips scale by character ``level``. The sheet supplies
    the save DC, the spell attack bonus and the spellcasting modifier."""
    row = records("Spells").get(key(name))
    if row is None:
        raise KeyError("no 5e SRD spell " + name)
    if not isinstance(cost, dict) or not cost or any(type(n) is not int or n < 1
                                                     for n in cost.values()):
        raise ValueError("explicit positive casting cost required")
    if type(level) is not int or level < 1:
        raise ValueError("invalid character level")
    base = int(row["level"])
    slot_level = base if slot_level is None else slot_level
    if type(slot_level) is not int or not base <= slot_level <= 9:
        raise ValueError("invalid slot level")
    damage = row.get("damage") or []
    heal = row.get("heal_at_slot_level")
    if not damage and not heal:
        raise Unsupported(PROSE)
    if key(row["name"]) in SEVERAL:
        raise Unsupported("needs primitive: several attacks or targets from one spell",
                          SEVERAL[key(row["name"])])
    if damage and not row.get("attack_type") and not row.get("dc"):
        # Neither an attack roll nor a save: whom the damage strikes (Magic
        # Missile's darts, Dimension Door's failed arrival) is only in prose.
        raise Unsupported("source: delivery only in description")
    if row["casting_time"] != "1 action":
        raise Unsupported("casting time " + row["casting_time"])
    if row["duration"] != "Instantaneous":
        raise Unsupported("damage over a duration" if damage else "healing over a duration")
    if key(row["name"]) in FORBIDS:
        raise Unsupported(FORBIDS[key(row["name"])])
    # 5e casting provokes no opportunity attack, so the rule names none.
    rule = dict(manual=True, cost=dict(cost), time="main")
    if "V" in row.get("components", []):
        rule["verbal"] = True
    area = row.get("area_of_effect") or {}
    reach = feet(row["range"])
    if heal:
        if damage:
            raise Unsupported("damage and healing in one spell")
        if area:
            raise Unsupported("area healing of allies")
        if row["range"] not in ("Touch", "Self"):
            raise Unsupported("ranged healing of allies")
        if attack is not None or dc is not None:
            raise ValueError("a healing spell takes no attack bonus or save DC")
        dice, bonus = spell_value(row, slot_level=slot_level, level=level, mod_value=mod,
                                  field="heal_at_slot_level")
        effects = [dict(op="heal", value=dice_value(dice, bonus))]
        rule["living_self"] = True
        scope = "willing living caster only"
    else:
        if len(damage) != 1:
            raise Unsupported("multiple damage parts")
        part = damage[0]
        field = ("damage_at_character_level" if "damage_at_character_level" in part
                 else "damage_at_slot_level")
        if field not in part:
            raise Unsupported("source: damage without dice")
        dice, bonus = spell_value(part, slot_level=slot_level, level=level, mod_value=mod,
                                  field=field)
        raw = (part.get("damage_type") or {}).get("index")
        if raw in PHYSICAL or raw is None:
            raise Unsupported("physical damage from a spell")
        kind = KIND.get(raw)
        if kind is None:
            raise Unsupported("damage type " + raw)
        attack_type = row.get("attack_type")
        save = row.get("dc")
        if attack_type and save:
            raise Unsupported("attack roll and save in one spell")
        if attack_type:
            if area:
                raise Unsupported("attack roll with an area")
            if kind not in PROFILE_KINDS:
                raise Unsupported("needs primitive: attack damage type " + kind)
            if type(attack) is not int:
                raise ValueError("explicit spell attack bonus required")
            if dc is not None:
                raise ValueError("this spell does not accept a save DC")
            effect = dict(op="profile", accuracy=attack, dice=dice, bonus=bonus,
                          damage_kind=kind, fury=False)
            if attack_type == "ranged":
                if reach is None:
                    raise Unsupported("ranged spell attack without range")
                effect.update(ranged=True, max_range=reach)
                scope = "single enemy, ranged spell attack against AC"
            else:
                scope = "single enemy, melee spell attack against AC"
            effects = [effect]
        else:
            if attack is not None:
                raise ValueError("this spell does not use an attack bonus")
            effect = dict(op="energy", value=dice_value(dice, bonus), kind=kind, target="other")
            if save:
                ability = save["dc_type"]["index"]
                if ability not in SAVE:
                    raise Unsupported("needs primitive: Strength saving throw")
                if save.get("dc_success") not in ("half", "none"):
                    raise Unsupported("source: save outcome only in description")
                if type(dc) is not int:
                    raise ValueError("saving throw spell requires an explicit save DC")
                effect.update(save=SAVE[ability], dc=dc)
                if save["dc_success"] == "half":
                    effect["half"] = True
            elif dc is not None:
                raise ValueError("this spell does not accept a save DC")
            rule["needs_sight"] = True
            shape, size = area.get("type"), area.get("size")
            if shape in AREA_GAPS:
                raise Unsupported(AREA_GAPS[shape])
            if shape == "cone":
                effect["cone"] = int(size)
                scope = "visible aim anchor, cone from the caster"
            elif shape == "line":
                widths = {int(w) for text in row["desc"] for w in LINE_WIDTH.findall(text)}
                if len(widths) != 1:
                    raise Unsupported("needs primitive: line area without a printed width")
                effect["line"] = int(size)
                width = widths.pop()
                if width != 5:
                    effect["line_width"] = width
                scope = "visible aim anchor, line from the caster"
            elif shape in ("sphere", "cylinder"):
                if row["range"] == "Self" or row["range"].startswith("Self"):
                    effect["radius"] = int(size)
                    scope = "burst centred on the caster"
                elif reach is not None:
                    effect.update(radius=int(size), center="other", max_range=reach)
                    scope = "burst centred on a visible enemy in range"
                else:
                    raise Unsupported("area at range " + row["range"])
            elif shape:
                raise Unsupported("area " + str(shape))
            elif reach is not None:
                effect["max_range"] = reach
                scope = "single visible enemy in range"
            elif row["range"] == "Touch":
                raise Unsupported("touch spell with a save and no attack roll")
            else:
                raise Unsupported("target at range " + row["range"])
            effects = [effect]
    rule["effects"] = effects
    if key(row["name"]) not in SPELL_OMITTED:
        raise Unsupported("source: rules text not reviewed")
    receipt = dict(name=row["name"], level=level, rounds=0,
                   source=SOURCE + "5e-SRD-Spells.json@" + upstream()["commit"][:12],
                   sha256=record_digest(row), activation="spell", spell_level=slot_level,
                   scope=scope, omitted=list(SPELL_OMITTED[key(row["name"])]))
    return rule, receipt


def sample_spell_params(row):
    """Representative cast parameters for the converter's own checks: the
    spell's own slot, character level 5, modifier +3, DC 13 and attack +5."""
    params = dict(cost={"slot1": 1}, level=5)
    if row.get("attack_type"):
        params["attack"] = 5
    if row.get("dc") and row.get("damage"):
        params["dc"] = 13
    if row.get("heal_at_slot_level"):
        params["mod"] = 3
    return params


def _validate(rule, pools=()):
    from abilities import validate_effect

    for e in rule["effects"]:
        validate_effect(e, set(pools))


def convert_spells():
    out = []
    for row in table("Spells"):
        name = row["name"]
        try:
            params = sample_spell_params(row)
            rule, receipt = compile_spell(name, **params)
            _validate(rule, {"slot1"})
            kind = rule["effects"][0]["op"]
            out.append(dict(name=name, status="converted", kind="spell", effect=kind,
                            params=params, rule=rule, receipt=receipt,
                            omitted=receipt["omitted"]))
        except Unsupported as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail))
    return out


# --------------------------------------------------------------------------
# Weapons, armour and magic items
# --------------------------------------------------------------------------

def compile_weapon(name, *, attack, damage_bonus, two_handed=False):
    """A 5e SRD weapon as an attack profile. The sheet supplies the wielder's
    attack total and damage bonus. ``two_handed`` takes versatile damage."""
    row = records("Equipment").get(key(name))
    if row is None:
        raise KeyError("no 5e SRD equipment " + name)
    if type(attack) is not int or type(damage_bonus) is not int:
        raise ValueError("explicit attack total and damage bonus required")
    category = row["equipment_category"]["index"]
    if category == "armor":
        raise Unsupported("needs primitive: worn armour item (AC, Dex cap)")
    if category != "weapon":
        raise Unsupported("source: not a combat rule (" + category + ")")
    props = {p["index"] for p in row.get("properties", [])}
    if "special" in props:
        raise Unsupported("special weapon property (rule only in description)")
    damage = row.get("two_handed_damage") if two_handed else row.get("damage")
    if two_handed and "versatile" not in props:
        raise ValueError(name + " is not versatile")
    if not damage:
        raise Unsupported("source: weapon without damage")
    dice, flat = split_dice(damage["damage_dice"])
    effect = dict(op="profile", accuracy=attack, dice=dice, bonus=damage_bonus + flat,
                  critical=20, multiplier=2)
    kind = damage_kind(damage)
    if kind:
        effect["damage_kind"] = kind
    if row["weapon_range"] == "Ranged":
        effect.update(ranged=True, max_range=int(row["range"]["normal"]))
        scope = "ranged, normal range only (no long-range disadvantage primitive)"
    else:
        if "light" in props:
            effect["power_category"] = "light"
        elif "two-handed" in props or two_handed:
            effect["power_category"] = "two_hand"
        else:
            effect["power_category"] = "one_hand"
        scope = "melee"
    rule = dict(time="main", effects=[effect])
    receipt = dict(name=row["name"], level=1, rounds=0,
                   source=SOURCE + "5e-SRD-Equipment.json@" + upstream()["commit"][:12],
                   sha256=record_digest(row), activation="attack",
                   scope=scope + "; sheet supplies the attack total and damage bonus")
    return rule, receipt


def convert_equipment():
    out = []
    for row in table("Equipment"):
        try:
            params = dict(attack=5, damage_bonus=2)
            rule, receipt = compile_weapon(row["name"], **params)
            _validate(rule)
            out.append(dict(name=row["name"], status="converted", kind="attack",
                            effect="ranged" if rule["effects"][0].get("ranged") else "melee",
                            params=params, rule=rule, receipt=receipt))
        except Unsupported as exc:
            out.append(dict(name=row["name"], status="unsupported", tag=exc.tag,
                            detail=exc.detail))
    return out


def convert_magic_items():
    """5e-database magic items carry only description, rarity and category:
    no structured effect to convert."""
    return [dict(name=row["name"], status="unsupported", tag=PROSE, detail="")
            for row in table("Magic-Items")]


# --------------------------------------------------------------------------
# Monsters
# --------------------------------------------------------------------------

# 3.5 base attack progression of the nearest 3.5 type (SRD 3.5 type table).
TYPE_BAB = {"aberration": (3, 4), "beast": (3, 4), "celestial": (1, 1), "construct": (3, 4),
            "dragon": (1, 1), "elemental": (3, 4), "fey": (1, 2), "fiend": (1, 1),
            "giant": (3, 4), "humanoid": (3, 4), "monstrosity": (1, 1), "ooze": (3, 4),
            "plant": (3, 4), "undead": (1, 2), "swarm of tiny beasts": (3, 4)}
HEADER = re.compile(r"^\s*(Melee|Ranged|Melee or Ranged) (Weapon|Spell) Attack: \+(\d+) to hit, "
                    r"(?:reach (\d+) ft\.(?: or range (\d+)/(\d+) ft\.)?|range (\d+)(?:/(\d+))? ft\.)")
NATURAL = {"bite", "claw", "claws", "tail", "horn", "horns", "gore", "hooves", "hoof", "slam",
           "sting", "tentacle", "tentacles", "talons", "beak", "fist", "tusk", "tusks", "ram",
           "pincer", "pincers", "wing", "wings", "tongue", "touch", "fists", "stinger", "head",
           "antlers", "pseudopod", "rend", "tail spike"}
CONE = re.compile(r"\bin an? (\d+)-foot cone\b")
LINE = re.compile(r"\bin an? (\d+)-foot line that is (\d+) (?:feet|ft\.) wide\b")


def hit_dice(row):
    m = re.fullmatch(r"(\d+)d(\d+)", row["hit_dice"].strip())
    if not m:
        raise Unsupported("source: hit dice " + row["hit_dice"])
    return int(m[1])


def base_attack(row):
    hd = hit_dice(row)
    kind = key(row["type"])
    num, den = TYPE_BAB.get(kind) or TYPE_BAB.get(kind.split()[0], (3, 4))
    return hd * num // den


def saves(row):
    hd = hit_dice(row)
    proficient = {p["proficiency"]["index"].removeprefix("saving-throw-")
                  for p in row.get("proficiencies", [])
                  if p["proficiency"]["index"].startswith("saving-throw-")}
    out = {}
    for save, ability, score in (("fort", "con", "constitution"), ("ref", "dex", "dexterity"),
                                 ("will", "wis", "wisdom")):
        base = 2 + hd // 2 if ability in proficient else hd // 3
        out[save] = base + mod(row[score])
    return out


def attack_profile(row, action, bab):
    """One 5e attack action as a profile effect, and its reach."""
    m = HEADER.match(action.get("desc", ""))
    if not m:
        raise Unsupported("source: attack header not in the stat-block form")
    if int(m[3]) != int(action["attack_bonus"]):
        raise Unsupported("source: attack header disagrees with attack_bonus")
    parts = action.get("damage") or []
    if not parts:
        raise Unsupported("source: attack without damage")
    omitted = []
    first = parts[0]
    if "choose" in first:
        options = (first.get("from") or {}).get("options") or []
        if not options or "damage_dice" not in options[0]:
            raise Unsupported("source: damage choice without dice")
        first = options[0]
        omitted.append(("damage option choice", f"{action['name']}: other damage options "
                        f"than \"{options[0].get('notes', 'the first')}\""))
    if "dc" in first:
        raise Unsupported("save-gated damage")
    dice, bonus = split_dice(first["damage_dice"])
    ability = int(action["attack_bonus"]) - int(row["proficiency_bonus"])
    effect = dict(op="profile", accuracy=bab + ability, dice=dice, bonus=bonus,
                  critical=20, multiplier=2)
    kind = damage_kind(first)
    if kind:
        if kind not in PROFILE_KINDS:
            raise Unsupported("needs primitive: attack damage type " + kind)
        effect["damage_kind"] = kind
    if m[2] == "Spell":
        effect["fury"] = False
    rest = parts[1:]
    if action.get("dc"):
        if rest:
            # Which of the later parts the save gates is only in the description.
            omitted.append(("save rider on an attack",
                            f"{action['name']}: {len(rest)} save-gated damage part(s)"))
        else:
            omitted.append(("save rider on an attack",
                            f"{action['name']}: DC {action['dc'].get('dc_value')} save rider"))
        rest = []
    riders = []
    for part in rest:
        if "choose" in part or "dc" in part:
            omitted.append(("conditional damage part", f"{action['name']}: conditional damage part"))
            continue
        try:
            rider_kind = damage_kind(part)
        except Unsupported as exc:
            omitted.append((exc.tag, f"{action['name']}: {exc}"))
            continue
        if rider_kind is None:
            omitted.append(("physical damage rider", f"{action['name']}: physical damage rider"))
            continue
        r_dice, r_bonus = split_dice(part["damage_dice"])
        riders.append(dict(kind=rider_kind, value=dice_value(r_dice, r_bonus)))
    if riders:
        effect["riders"] = riders
    reach = None
    if m[1] == "Ranged":
        effect.update(ranged=True, max_range=int(m[7]))
    else:
        reach = int(m[4])
        name = key(action["name"])
        weapon = records("Equipment").get(name)
        if weapon and weapon["equipment_category"]["index"] == "weapon":
            props = {p["index"] for p in weapon.get("properties", [])}
            effect["power_category"] = ("light" if "light" in props else
                                        "two_hand" if "two-handed" in props else "one_hand")
        elif name in NATURAL:
            effect["power_category"] = "natural"
    return effect, reach, omitted


def creature_overlay(name, *, reviewed=False):
    """The vendored 5e record and its generated fused overlay.

    Returns (record, overlay, gaps, actor settings). The overlay follows the
    reviewed SRD 5.1 hobgoblin overlay (examples/characters/editions): HP and
    AC from the export, touch 10 + Dex, initiative Dex, 3.5 BAB and saves,
    5e attack and damage dice without proficiency. Raises Unsupported when no
    main action converts."""
    row = records("Monsters").get(key(name))
    if row is None:
        raise KeyError("no 5e SRD monster " + name)
    return overlay_from_record(row, reviewed=reviewed, source=source_of("Monsters", row))


def recharge_on_roll(usage):
    """A 5e "Recharge X-6" usage ({"type": "recharge on roll", "dice": "1d6",
    "min_value": X}, the 5e-database record) as the engine's recharge rule
    (abilities.validate_recharge): emptied on use, regained at the start of
    an own turn on a roll of at least X."""
    return dict(roll=usage["dice"], min=int(usage["min_value"]))


def overlay_from_record(row, *, reviewed=False, source):
    """creature_overlay for a record in the 5e-database monster shape.
    ``source`` names where the record came from (vendored SRD file or another
    importer's parse); it heads the overlay's provenance note."""
    bab = base_attack(row)
    abilities, omitted, gaps, pools = {}, [], Counter(), {}
    profiles, reaches, attack_gaps = {}, [], Counter()
    for action in row.get("actions", []):
        label = action["name"]
        if "multiattack_type" in action:
            continue
        usage = action.get("usage") or {}
        cost = recharge = None
        if usage.get("type") == "recharge on roll":
            recharge = recharge_on_roll(usage)
        elif usage.get("type") == "per day":
            pool = "5e " + label
            pools[pool] = dict(max=int(usage["times"]), reset="day")
            cost = {pool: 1}
        elif usage.get("type") == "recharge after rest":
            pool = "5e " + label
            pools[pool] = dict(max=1, reset="manual")
            cost = {pool: 1}
        elif usage:
            gaps["usage " + str(usage.get("type"))] += 1
            omitted.append(f"{label}: usage {usage.get('type')}")
            continue
        try:
            if "attack_bonus" in action:
                effect, reach, notes = attack_profile(row, action, bab)
                for tag, text in notes:
                    gaps[tag] += 1
                    omitted.append(text)
                profiles[label] = effect
                if reach:
                    reaches.append(reach)
            elif action.get("dc") and action.get("damage"):
                effect = save_action(row, action)
            elif action.get("dc"):
                raise Unsupported("source: save effect only in description")
            else:
                raise Unsupported(PROSE)
        except Unsupported as exc:
            gaps[exc.tag] += 1
            attack_gaps[exc.tag] += 1
            omitted.append(f"{label}: {exc}")
            continue
        rule = dict(time="main", effects=[effect])
        if effect["op"] == "energy":
            rule["needs_sight"] = True
        if cost:
            rule["cost"] = cost
        if recharge:
            rule["recharge"] = recharge
        abilities[label] = rule
    for action in row.get("actions", []):
        if "multiattack_type" not in action:
            continue
        label = action["name"]
        try:
            rule = multiattack(action, profiles)
        except Unsupported as exc:
            gaps["multiattack: " + exc.tag] += 1
            omitted.append(f"{label}: {exc}")
            continue
        while label in abilities:
            label += " (again)"
        abilities[label] = rule
    if not abilities:
        tag = (sorted(attack_gaps.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
               if attack_gaps else "source: no actions")
        raise Unsupported(tag, ", ".join(sorted(gaps)))
    for group, tag in (("special_abilities", "special ability"),
                       ("legendary_actions", "legendary action"), ("reactions", "reaction")):
        for item in row.get(group) or []:
            gaps[tag] += 1
            omitted.append(f"{item['name']}: {tag}")
    resistance = {}
    for text in row.get("damage_immunities", []):
        kind = KIND.get(key(text))
        if kind:
            resistance[kind] = "immune"
        else:
            gaps["immunity to physical damage"] += 1
            omitted.append("immune: " + text)
    responses = damage_responses(row.get("damage_resistances", []),
                                 row.get("damage_vulnerabilities", []), gaps, omitted)
    if responses:
        abilities["Damage resistances and vulnerabilities"] = responses
    for item in row.get("condition_immunities", []):
        gaps["condition immunity"] += 1
        omitted.append("condition immunity: " + item["name"])
    speed = row.get("speed") or {}
    for mode in sorted(speed):
        if mode not in ("walk", "hover"):
            gaps["movement mode " + mode] += 1
            omitted.append(f"{mode} speed {speed[mode]}")
    dex = mod(row["dexterity"])
    ac = int(row["armor_class"][0]["value"])
    overlay = {
        "source": "Generated by scripts/importers/dnd5e.py from " + source
        + ". HP and AC are the 5e export's. Touch is 10 + Dex, initiative Dex. BAB is "
        f"{hit_dice(row)} HD at the 3.5 progression of a 5e {row['type']}; saves are 3.5 good "
        "(listed 5e save proficiency) or poor, plus the ability modifier. Attacks are BAB + the "
        "ability modifier 5e used (attack bonus minus proficiency) with the 5e damage dice. "
        f"Hybrid defense {DEFENSE} is a labelled fixture. Not an owner ruling.",
        "reviewed": bool(reviewed),
        "status": "5e SRD 5.1 conversion (5e-database)",
        "scope": "5e attack actions, multiattack, per-day and recharge actions only; everything "
        "else is listed under omitted.",
        "hp": int(row["hit_points"]),
        "max_hp": int(row["hit_points"]),
        "ac": ac,
        "touch": min(ac, 10 + dex),
        "dr": 0,
        "sr": 0,
        "defense": DEFENSE,
        "initiative": dex,
        "bab": bab,
        "hd": hit_dice(row),
        "saves": saves(row),
        "abilities": abilities,
        "omitted": omitted,
    }
    if pools:
        overlay["pools"] = pools
    if resistance:
        overlay["resistance"] = resistance
    # 5e-database "alignment" ("chaotic evil"); "unaligned", "any alignment"
    # and split alignments name none (scripts/importers/_alignment.py).
    alignment = alignments.from_text(row.get("alignment"))
    if alignment:
        overlay["alignment"] = alignment
    else:
        omitted.append("alignment: " + str(row.get("alignment") or "none given"))
    walk = re.match(r"(\d+)", str(speed.get("walk", "")))
    actor = dict(speed=int(walk[1]) if walk and int(walk[1]) else 30)
    if reaches:
        actor["reach"] = max(reaches)
    return row, overlay, gaps, actor


HALF_ON_SUCCESS = re.compile(r"half as much damage on a successful one")


def save_action(row, action):
    """A save-for-damage monster action with no attack roll."""
    save = action["dc"]
    ability = save["dc_type"]["index"]
    if ability not in SAVE:
        raise Unsupported("needs primitive: Strength saving throw")
    parts = action["damage"]
    if len(parts) != 1 or "choose" in parts[0]:
        raise Unsupported("multiple damage parts")
    kind = damage_kind(parts[0])
    if kind is None:
        raise Unsupported("physical damage from a save effect")
    dice, bonus = split_dice(parts[0]["damage_dice"])
    effect = dict(op="energy", value=dice_value(dice, bonus), kind=kind, target="other",
                  save=SAVE[ability], dc=int(save["dc_value"]))
    success = save.get("success_type")
    if success == "none" and HALF_ON_SUCCESS.search(action.get("desc", "")):
        # The export marks four save-for-half breaths "none" (Adult Red
        # Dragon, Ancient White Dragon, Green Dragon Wyrmling, Winter Wolf)
        # while their own description halves the damage on a success.
        success = "half"
    if success == "half":
        effect["half"] = True
    elif success != "none":
        raise Unsupported("source: save outcome only in description")
    m = CONE.search(action.get("desc", ""))
    line = LINE.search(action.get("desc", ""))
    if m:
        effect["cone"] = int(m[1])
    elif line:
        effect["line"] = int(line[1])
        if int(line[2]) != 5:
            effect["line_width"] = int(line[2])
    else:
        raise Unsupported("source: area or target only in description")
    return effect


def multiattack(action, profiles):
    if action.get("multiattack_type") != "actions":
        raise Unsupported("multiattack choice between options")
    effects = []
    for part in action.get("actions", []):
        if part.get("type") not in ("melee", "ranged"):
            continue
        effect = profiles.get(part["action_name"])
        if effect is None:
            raise Unsupported("names an unconverted action", part["action_name"])
        count = part.get("count") or 1
        if not str(count).isdigit():
            raise Unsupported("needs primitive: attack count from a variable", str(count))
        count = int(count)
        effects.append(dict(copy.deepcopy(effect), offsets=[0] * count))
    if not effects:
        raise Unsupported("source: multiattack lists no attacks")
    return dict(time="main", full_round=True, effects=effects)


def creature_report(name, *, reviewed=False):
    """Compile a 5e monster through the edition-import path (source record,
    srd51 layout, generated overlay), as fight.py compiles 5e-hobgoblin."""
    import characters

    row, overlay, _, _ = creature_overlay(name, reviewed=reviewed)
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "srd51-monster.json"
        over = Path(folder) / "srd51-monster.overlay.json"
        src.write_text(json.dumps(row), encoding="utf8")
        over.write_text(json.dumps(overlay), encoding="utf8")
        return characters.compile_files([src], over, LAYOUT)


def convert_monsters():
    out = []
    for row in table("Monsters"):
        name = row["name"]
        try:
            _, overlay, gaps, actor = creature_overlay(name, reviewed=True)
            for rule in overlay["abilities"].values():
                _validate(rule, overlay.get("pools", {}))
            report = creature_report(name, reviewed=True)
            if not report["ready"]:
                raise Unsupported("compile error", "; ".join(report["errors"]))
            out.append(dict(name=name, status="converted", kind="creature",
                            effect="multiattack" if any(r.get("full_round") for r in
                                                        overlay["abilities"].values())
                            else "single", params={}, rule=None,
                            receipt=dict(name=name, sha256=record_digest(row)),
                            omitted=dict(gaps)))
        except Unsupported as exc:
            out.append(dict(name=name, status="unsupported", tag=exc.tag, detail=exc.detail))
    return out


# --------------------------------------------------------------------------
# Codex rows
# --------------------------------------------------------------------------

FAMILIES = {"dnd5e_creature": ("Monsters", "creature"), "dnd5e_spell": ("Spells", "spell"),
            "dnd5e_item": (("Magic-Items", "Equipment"), "item")}
SCORES = (("STR", "strength"), ("DEX", "dexterity"), ("CON", "constitution"),
          ("INT", "intelligence"), ("WIS", "wisdom"), ("CHA", "charisma"))


@lru_cache(maxsize=1)
def _codex_rows():
    from scripts import rule_sources

    out = {}
    for row in rule_sources.registry():
        if row["fam"] in FAMILIES:
            out.setdefault((row["fam"], row.get("book"), key(row["name"])), row["record"])
    return out


def _same_stat_block(record, row):
    """The Codex row is the SRD creature when AC, HP and the six scores agree."""
    try:
        if int(record["ac"]) != int(row["armor_class"][0]["value"]):
            return f"AC {record['ac']} vs SRD {row['armor_class'][0]['value']}"
        if int(record["hp"]) != int(row["hit_points"]):
            return f"HP {record['hp']} vs SRD {row['hit_points']}"
        for short, long_ in SCORES:
            if int(record[short]) != int(row[long_]):
                return f"{short} {record[short]} vs SRD {row[long_]}"
    except (KeyError, TypeError, ValueError):
        return "row lacks AC, HP or ability scores"
    return None


@lru_cache(maxsize=None)
def _row_result(family, book, name):
    """(converted, gap) for one Codex row."""
    k = key(name)
    if family == "dnd5e_creature":
        row = records("Monsters").get(k)
        if row is None:
            return False, NO_SOURCE
        record = _codex_rows().get((family, book, k))
        differs = _same_stat_block(record or {}, row)
        if differs:
            return False, "source: SRD stat block differs from the row (" + differs + ")"
        try:
            report = creature_report(row["name"], reviewed=True)
        except Unsupported as exc:
            return False, exc.tag
        return (True, None) if report["ready"] else (False, "compile error")
    if family == "dnd5e_spell":
        row = records("Spells").get(k)
        if row is None:
            return False, NO_SOURCE
        try:
            rule, _ = compile_spell(row["name"], **sample_spell_params(row))
            _validate(rule, {"slot1"})
        except Unsupported as exc:
            return False, exc.tag
        return True, None
    if family == "dnd5e_item":
        if k in records("Equipment"):
            try:
                rule, _ = compile_weapon(records("Equipment")[k]["name"], attack=5,
                                         damage_bonus=2)
                _validate(rule)
            except Unsupported as exc:
                return False, exc.tag
            return True, None
        if k in records("Magic-Items"):
            return False, PROSE
        return False, NO_SOURCE
    return False, None


def codex_converted(edition, family, book, name):
    if edition != "5e" or family not in FAMILIES:
        return False
    return _row_result(family, book, name)[0]


def codex_gap(edition, family, book, name):
    if edition != "5e" or family not in FAMILIES:
        return None
    return _row_result(family, book, name)[1]


# --------------------------------------------------------------------------
# Reports and the fight wrapper
# --------------------------------------------------------------------------

CONVERTERS = {"monsters": convert_monsters, "spells": convert_spells,
              "equipment": convert_equipment, "magic-items": convert_magic_items}


def summary(results):
    tags = Counter(r["tag"] for r in results if r["status"] != "converted")
    return dict(total=len(results), converted=sum(r["status"] == "converted" for r in results),
                failures=dict(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))))


def markdown(all_results):
    """Generated tables for migration/IMPORT_dnd5e.md."""
    lines = ["| Table | Entries | Converted | Source gap | Engine gap |",
             "|---|---:|---:|---:|---:|"]
    engine, examples = Counter(), {}
    for name, results in all_results.items():
        s = summary(results)
        source = sum(n for t, n in s["failures"].items() if t.startswith("source:"))
        lines.append(f"| {name} | {s['total']} | {s['converted']} | {source} | "
                     f"{s['total'] - s['converted'] - source} |")
        for r in results:
            if r["status"] != "converted" and not r["tag"].startswith("source:"):
                engine[r["tag"]] += 1
                examples.setdefault(r["tag"], []).append(r["name"])
    lines += ["", "| Rank | Missing primitive or idiom | Entries blocked | Examples |",
              "|---:|---|---:|---|"]
    for k, (tag, n) in enumerate(sorted(engine.items(), key=lambda kv: (-kv[1], kv[0])), 1):
        lines.append(f"| {k} | {tag} | {n} | {'; '.join(sorted(examples[tag])[:4])} |")
    omitted = Counter()
    for r in all_results.get("monsters", []):
        for tag in r.get("omitted", {}):
            omitted[tag] += 1
    if omitted:
        lines += ["", "Features left out of converted monsters (each monster counted once per "
                  "feature, listed in its card's `omitted`):", "",
                  "| Rank | Left out | Monsters |", "|---:|---|---:|"]
        for k, (tag, n) in enumerate(sorted(omitted.items(), key=lambda kv: (-kv[1], kv[0])), 1):
            lines.append(f"| {k} | {tag} | {n} |")
    for name in ("spells", "equipment"):
        names = sorted(r["name"] for r in all_results.get(name, []) if r["status"] == "converted")
        lines += ["", f"Converted {name}: " + (", ".join(names) or "none") + "."]
    spells = sorted((r["name"], r["omitted"]) for r in all_results.get("spells", [])
                    if r["status"] == "converted" and r["omitted"])
    if spells:
        lines += ["", "Rules text left out of converted spells (in each receipt's `omitted`):",
                  "", "| Spell | Left out |", "|---|---|"]
        lines += [f"| {n} | {'; '.join(o)} |" for n, o in spells]
    return "\n".join(lines)


def fighter_names():
    """{fighter name: 5e monster name}: '5e-' plus the slug of the name."""
    import fight

    out = {}
    for item in convert_monsters():
        if item["status"] == "converted":
            out["5e-" + fight.slug(item["name"])] = item["name"]
    return out


def fight_main(argv):
    """fight.py with every converted 5e SRD monster available as 5e-<slug>.
    Names fight.py already knows keep their meaning."""
    import fight

    original = fight.sheet

    def sheet(name, pit_cards):
        if name.startswith("5e-") and name not in fight.EDITIONS:
            for row in table("Monsters"):
                if "5e-" + fight.slug(row["name"]) == name:
                    try:
                        report = creature_report(row["name"], reviewed=True)
                        _, _, _, actor = creature_overlay(row["name"], reviewed=True)
                    except Unsupported as exc:
                        raise SystemExit(f"5e {row['name']} does not convert: {exc}") from None
                    if not report["ready"]:
                        raise SystemExit(f"5e {row['name']}: {report['errors']}")
                    print(f"5e {row['name']}: hybrid defense {DEFENSE} (fixture); left out: "
                          + "; ".join(report["card"].get("omitted", [])))
                    return report, actor
        return original(name, pit_cards)

    fight.sheet = sheet
    if "--list" in argv:
        print("5e SRD monsters: " + ", ".join(sorted(fighter_names())))
    return fight.main(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["fight"]:
        return fight_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", choices=sorted(CONVERTERS))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args(argv)
    names = [args.table] if args.table else sorted(CONVERTERS)
    results = {name: CONVERTERS[name]() for name in names}
    if args.json:
        print(json.dumps(results, indent=1))
    elif args.markdown:
        print(markdown(results))
    else:
        print(json.dumps({n: summary(r) for n, r in results.items()}, indent=2))


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
