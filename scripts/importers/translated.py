"""Converter for Codex rows of other systems translated into D&D 3.5e (and
GURPS 4e) by the owner's translator skills.

The campaign runs on D&D 3.5e and GURPS 4e. A Warhammer, 40K Roleplay, 5e or
AD&D row is not given an engine rule of its own system: the corpus-mass-
translator and system-translator skills (their exchange-rate tables are the
owner's rulings) convert it to a 3.5e stat block or rule and a GURPS 4e block,
and this converter runs the 3.5e result on the engine's existing 3.5 rules.

Tables: scripts/importers/data/translated/*.json, one file per lane, each a
JSON object keyed "family|book|name":

    {"sha256": [...],            # sha256 of the row's text in the private export
     "tier": 4,                  # six-tier scale, stated before any number
     "kind": "creature",         # or "rule"
     "sheet": {...},             # creature: a 3.5 sheet (examples/characters/controls)
     "rules": {label: rule},     # rule: abilities.py rules a fighter is given
     "weapon": {...},            # weapon: dice, bonus, attack, strength (1, 1.5 or 0), critical...
     "armour": {...},            # armour: replacement AC and skill chassis, and the source AP map
     "pools": {pool: {...}},     # rule: the pools its costs spend, when any
     "gurps": {...},             # the GURPS 4e block (ST, DX, IQ, HT, HP, DR, attacks, points)
     "basis": [...],             # the exchange-rate lines used
     "omitted": [...]}           # what the translation leaves to the GM

Only rules, numbers and digests are stored: no book text. The full
both-system write-up of each entity is in the translator's own output
(I:/Sourcebooks/_translated), which is private.

Usage:
    python scripts/importers/translated.py          # counts
"""

from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

NAME = "translated"
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data" / "translated"
KINDS = ("creature", "rule", "weapon", "armour", "noncombat", "weapon_boon", "mutation", "psychic_focus",
         "ammunition")
ENTRY_KEYS = {"sha256", "tier", "kind", "sheet", "rules", "pools", "weapon", "gurps", "basis", "omitted", "actor",
              "record", "armour", "boon", "focus", "ammunition"}
# A weapon entry: the 3.5e weapon. "attack" is its own attack modifier
# (enhancement, masterwork); the wielder supplies the rest (weapon_rule).
WEAPON_KEYS = {"dice", "bonus", "attack", "strength", "critical", "multiplier", "ranged", "max_range",
               "power_category", "enhancement", "overcomes", "aligned_dice", "extra_dice", "contact",
               "pen", "primitive", "primitive_pen_only", "drop_lowest", "proven", "die_cap", "stun_test",
               "snare"}


def _scripts(name):
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import importlib
    return importlib.import_module(name)


def fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).casefold()).strip("-")


def row_key(family, book, name):
    return f"{family}|{fold(book)}|{fold(name)}"


@lru_cache(maxsize=None)
def table():
    """{folded key: (written key, entry)} over every lane file."""
    out = {}
    for path in sorted(DATA.glob("*.json")):
        for key, entry in json.loads(path.read_text(encoding="utf8")).items():
            family, book, name = key.split("|", 2)
            identity = row_key(family, book, name)
            if identity in out:
                raise ValueError(f"duplicate translated row {key!r} in {path.name}")
            out[identity] = (key, entry)
    return out


def compile_sheet(sheet):
    characters = _scripts("characters")
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "translated-sheet.json"
        # The translator's tables are the review: the sheet's coverage is
        # what its scope and omitted lines state.
        p.write_text(json.dumps(dict(sheet, reviewed=True)), encoding="utf8")
        return characters.compile_files([p])


def validate_rule(rule, pools):
    abilities = _scripts("abilities")
    unknown = set(rule) - abilities.KEYS
    if unknown:
        raise ValueError("unknown ability field " + str(sorted(unknown)))
    if rule["time"] not in abilities.TIMES:
        raise ValueError("invalid window")
    if "seconds" in rule:
        abilities.validate_seconds(rule)
    for e in rule["effects"]:
        abilities.validate_effect(e, set(pools) | set(rule.get("cost", {})))


def boon_rule(entry, *, spell_level, cost, concentration=None):
    spec = entry["boon"]
    required = {"level", "damage_type", "die"}
    if not required <= set(spec) <= required | {"hit_effect"}:
        raise ValueError("a weapon boon needs its listed level and typed damage die")
    base = spec["level"]
    if (type(base) is not int or not 1 <= base <= 9 or type(spell_level) is not int
            or not base <= spell_level <= 9):
        raise ValueError("the declared slot must meet the weapon boon's listed level")
    if not isinstance(cost, dict) or len(cost) != 1 or any(type(n) is not int or n != 1 for n in cost.values()):
        raise ValueError("declare the single spell slot spent on the weapon boon")
    dice = 1 + (spell_level - base) // 2
    if spec["die"] not in (6, 8):
        raise ValueError("invalid weapon boon die")
    kind = spec["damage_type"]
    fixed_duration = kind in ("fire", "cold", "electricity")
    if not fixed_duration and concentration is None:
        raise ValueError("this weapon boon needs the caster's Concentration bonus")
    effect = dict(op="weapon_boon", kind=kind, value=f"{dice}d{spec['die']}",
                  rounds=10, level=spell_level, concentration=None if fixed_duration else concentration)
    if kind == "psychic":
        effect["mind_affecting"] = True
    if "hit_effect" in spec:
        effect["hit_effect"] = spec["hit_effect"]
    rule = dict(time="main", manual=True, verbal=True, cost=dict(cost), effects=[effect])
    validate_rule(rule, {})
    return rule


def compile_boon(name, *, book, spell_level, cost, concentration=None):
    key = row_key("dnd5e_spell", book, name)
    if not valid(key) or table()[key][1]["kind"] != "weapon_boon" or not source_matches(key):
        raise ValueError(f"unavailable source-bound weapon boon {name}")
    written, entry = table()[key]
    rule = boon_rule(entry, spell_level=spell_level, cost=cost, concentration=concentration)
    return rule, dict(name=written.split("|")[2], level=spell_level, rounds=10,
                      source=written, sha256=entry["sha256"][0],
                      omitted=entry["omitted"]), None


def ammunition_rule(entry, *, form, bow, attack, damage_bonus, bow_enhancement, pool):
    """Fire one source-bound magic arrow with a declared 3.5e bow setup."""
    medium_bows = {"longbow": ("1d8", 100), "shortbow": ("1d6", 60)}
    if bow not in medium_bows:
        raise ValueError("these arrows need a medium longbow or shortbow")
    if not all(isinstance(value, str) and value.strip() for value in (form, pool)):
        raise ValueError("declare the equipped bow form and its ammunition pool")
    if any(type(value) is not int for value in (attack, damage_bonus, bow_enhancement)) or bow_enhancement < 0:
        raise ValueError("declare whole bow totals before enhancement and a nonnegative bow enhancement")
    spec = entry["ammunition"]
    payload = set(spec) - {"enhancement"}
    if (payload not in ({"damage_type", "extra"}, {"damage_type", "extra", "burst"}, {"frighten"})
            or type(spec.get("enhancement")) is not int or spec["enhancement"] < 1):
        raise ValueError("invalid source ammunition enhancement and damage profile")
    bonus = max(bow_enhancement, spec["enhancement"])
    dice, reach = medium_bows[bow]
    profile = dict(op="profile", accuracy=attack + bonus, bonus=damage_bonus + bonus,
                   dice=dice, enhancement=bonus, multiplier=3, ranged=True, max_range=reach)
    if "extra" in spec:
        profile["riders"] = [dict(kind=spec["damage_type"], value=spec["extra"])]
    if "burst" in spec:
        burst = spec["burst"]
        if not isinstance(burst, dict) or set(burst) != {"feet", "damage", "fort_dc"}:
            raise ValueError("source ammunition burst needs radius, damage, and Fortitude DC")
        profile["contact"] = [dict(op="energy", target="other", center="other", kind=spec["damage_type"],
                                   radius=burst["feet"], value=burst["damage"], save="fort", dc=burst["fort_dc"],
                                   half=True, weapon_blast="shared")]
    if "frighten" in spec:
        fear = spec["frighten"]
        if not isinstance(fear, dict) or set(fear) != {"feet", "will_dc"}:
            raise ValueError("source ammunition fear needs radius and Will DC")
        profile["contact"] = [dict(op="frighten", target="other", radius=fear["feet"], save="will",
                                   dc=fear["will_dc"])]
    rule = dict(time="main", manual=True, forms=[form], cost={pool: 1}, effects=[profile])
    validate_rule(rule, {})
    return rule


def compile_ammunition(name, *, book, **params):
    key = row_key("dnd5e_item", book, name)
    if not valid(key) or table()[key][1]["kind"] != "ammunition" or not source_matches(key):
        raise ValueError(f"unavailable source-bound ammunition {name}")
    written, entry = table()[key]
    return ammunition_rule(entry, **params), dict(source=written, sha256=entry["sha256"][0],
                                                   omitted=entry["omitted"]), None


def focus_rule(entry, psy_rating):
    """Compile a Fettered attack with the source edition's focus and barrage arithmetic."""
    from scripts.importers.codex_wh40krp_lib.idioms import DAMAGE_SCALE, FEET_PER_METRE

    spec = entry["focus"]
    fields = {"dice_per_pr", "dice", "bonus_per_pr", "bonus", "minimum_rating", "reach_per_pr", "focus_modifier",
              "action", "dos", "shape", "damage_type", "pen", "fatigue_pen", "location"}
    if not fields <= set(spec) <= fields | {"opposed", "knockback", "felling_per_pr", "snare_half_pr", "ignore_armour", "shocking_at_pr", "concussive", "scream_stun_at_pr"}:
        raise ValueError("incomplete Focus Power source profile")
    if type(psy_rating) is not int or not spec["minimum_rating"] <= psy_rating:
        raise ValueError("Psy Rating does not meet the power's prerequisite")
    pr = (psy_rating + 1) // 2
    focus_modifier = spec["focus_modifier"] + 5 * pr
    if focus_modifier > 200:
        raise ValueError("Focus Power modifier exceeds the engine's characteristic check range")
    dice = DAMAGE_SCALE * (spec["dice"] + pr * spec["dice_per_pr"])
    bonus = DAMAGE_SCALE * (spec["bonus"] + pr * spec["bonus_per_pr"])
    hit = dict(pen=spec["pen"], location=spec["location"], psychic=True)
    if "ignore_armour" in spec:
        hit["ignore_armour"] = spec["ignore_armour"]
    for field, kind in (("shocking_at_pr", "shocking"), ("scream_stun_at_pr", "psychic_scream_stun")):
        if field in spec:
            if spec[field] is not True or "stun_test" in hit:
                raise ValueError("invalid or conflicting Psy Rating Stun quality")
            hit["stun_test"] = {"kind": kind, "modifier": -5 * pr}
    if "concussive" in spec:
        rating = spec["concussive"]
        if type(rating) is not int or not 0 <= rating <= 20 or "stun_test" in hit:
            raise ValueError("invalid Concussive rank or conflicting Stun quality")
        hit["stun_test"] = {"kind": "concussive", "modifier": -10 * rating}
    if spec["fatigue_pen"]:
        hit["fatigue_pen"] = True
    if "felling_per_pr" in spec:
        if spec["felling_per_pr"] is not True:
            raise ValueError("Felling must explicitly scale with effective Psy Rating")
        hit["felling"] = pr
    if "snare_half_pr" in spec:
        if spec["snare_half_pr"] is not True:
            raise ValueError("Snare must explicitly scale with half effective Psy Rating")
        hit["snare"] = pr // 2
    packet = dict(op="energy", target="other", kind=spec["damage_type"],
                  value=f"{dice}d10{bonus:+d}" if bonus else f"{dice}d10", ffg_hit=hit)
    focus = dict(op="test", kind="focus_power", stat="wp", modifier=focus_modifier, fail_on=91,
                 dos=spec["dos"], max_range=round(spec["reach_per_pr"] * pr * FEET_PER_METRE))
    if "opposed" in spec:
        focus["opposed"] = {"stat": spec["opposed"]}
    if spec["shape"] == "barrage":
        first = int(spec["dos"] == "plus_one")
        focus["degrees"] = [dict(min=first + 2 * (n - 1), effects=[dict(packet, packets=n) if n > 1 else packet])
                            for n in range(1, pr + 1)]
    elif spec["shape"] == "single":
        knockback = spec.get("knockback")
        if knockback is None:
            focus["effects"] = [packet]
        else:
            if (set(knockback) != {"degrees", "large_target_exception"}
                    or type(knockback["degrees"]) is not int or knockback["degrees"] < 1
                    or type(knockback["large_target_exception"]) is not bool):
                raise ValueError("invalid telekinetic knockback source profile")
            amplified = dict(packet, ffg_hit=dict(hit, knockback={
                "large_target_exception": knockback["large_target_exception"],
            }))
            focus["degrees"] = [dict(min=0, effects=[packet]), dict(min=knockback["degrees"], effects=[amplified])]
    else:
        raise ValueError("unsupported Focus Power attack shape")
    if spec["action"] not in ("half", "full"):
        raise ValueError("invalid Focus Power action")
    rule = dict(time="main", manual=True, needs_sight=True, effects=[focus])
    if spec["action"] == "full":
        rule["full_round"] = True
    validate_rule(rule, {})
    return rule


def native_focus_rule(entry, psy_rating, will):
    """Compile the adjudicated GURPS single-hit Fettered Focus route."""
    from scripts.importers.codex_wh40krp_lib.idioms import FEET_PER_METRE

    spec = entry["focus"]
    if spec["shape"] != "single" or spec["action"] != "half":
        raise ValueError("GURPS Focus barrage and longer concentration are open mechanics")
    if entry["gurps"].get("fight_binding") != "single-hit":
        raise ValueError("GURPS Focus is open for this source entry")
    if type(psy_rating) is not int or psy_rating < spec["minimum_rating"]:
        raise ValueError("Psy Rating does not meet the power's prerequisite")
    if type(will) is not int:
        raise ValueError("GURPS Focus needs the caster's Will or IQ on the sheet")
    pr = (psy_rating + 1) // 2
    dice = spec["dice"] + pr * spec["dice_per_pr"]
    bonus = 2 * dice + spec["bonus"] + pr * spec["bonus_per_pr"]
    packet = dict(op="energy", target="other", kind=spec["damage_type"], value=f"{dice}d6+{bonus}",
                  ffg_hit=dict(pen=spec["pen"], location="body"))
    focus = dict(op="native_check", skill=will, modifier=(spec["focus_modifier"] + 5 * pr) // 10,
                 max_range=round(spec["reach_per_pr"] * pr * FEET_PER_METRE), effects=[packet],
                 context="fettered_focus")
    if "opposed" in spec:
        if spec["opposed"] != "t":
            raise ValueError("GURPS Focus resistance lacks a source conversion")
        focus.pop("context")
        focus.update(op="quick_contest", target="other", resist="ht", resisted_ability=True)
    rule = dict(time="main", manual=True, needs_sight=True, full_round=True, effects=[focus])
    validate_rule(rule, {})
    return rule


def _focus_source(name, book):
    key = row_key("wh40krp_psychic", book, name)
    if not valid(key) or table()[key][1]["kind"] != "psychic_focus" or not source_matches(key):
        raise ValueError(f"unavailable source-bound Focus Power {name}")
    return table()[key]


def compile_focus(name, *, book, psy_rating):
    written, entry = _focus_source(name, book)
    rule = focus_rule(entry, psy_rating)
    return rule, dict(name=written.split("|")[2], level=(psy_rating + 1) // 2, rounds=0,
                      source=written, sha256=entry["sha256"][0], omitted=entry["omitted"]), None


def compile_native_focus(name, *, book, psy_rating, will):
    written, entry = _focus_source(name, book)
    rule = native_focus_rule(entry, psy_rating, will)
    omitted = [*entry["omitted"], "GURPS Concentrate Step and non-Body hit locations remain open."]
    return rule, dict(name=written.split("|")[2], level=(psy_rating + 1) // 2, rounds=0,
                      source=written, sha256=entry["sha256"][0], omitted=omitted), None


def weapon_rule(entry, *, attack, strength_bonus):
    """The attack rule of a translated weapon in a wielder's hands: the
    wielder's attack total and Strength bonus, plus the weapon's own."""
    w = entry.get("weapon")
    if not isinstance(w, dict) or set(w) - WEAPON_KEYS or not isinstance(w.get("dice"), str):
        raise ValueError("weapon needs dice and only weapon fields")
    strength = w.get("strength", 0 if w.get("ranged") else 1)
    if strength not in (0, 1, 1.5, 2):
        raise ValueError("strength must be 0, 1, 1.5 or 2")
    effect = dict(op="profile", accuracy=attack + int(w.get("attack", 0)), dice=w["dice"],
                  bonus=int(w.get("bonus", 0)) + int(strength_bonus * strength))
    for k in WEAPON_KEYS - {"dice", "bonus", "attack", "strength"}:
        if k in w:
            effect[k] = w[k]
    rule = dict(time="main", effects=[effect])
    validate_rule(rule, {})
    return rule


def gurps_weapon_rule(entry, *, st, skill):
    from . import gcs_gurps

    if type(skill) is not int or skill < 1 or type(st) is not int or st < 1:
        raise ValueError("GURPS weapon needs actual ST and a positive trained weapon skill")
    usage = entry["gurps"].get("usage")
    if not isinstance(usage, dict):
        raise ValueError("no runnable GURPS weapon profile for this entry")
    profile, omitted = gcs_gurps.weapon_effect(usage, st=st, attack=gcs_gurps.martial_band(skill))
    damage_type = usage["damage"]["type"]
    if damage_type == "cut":
        profile.update(cutting_wound=True, overcomes=["slashing"], multiplier=1)
    else:
        profile.update(overcomes=["bludgeoning"], multiplier=1)
    # The GCS helper warns that its generic profile leaves out wounding.
    # These cutting and crushing profiles carry their respective wound rates.
    omitted = [note for note in omitted if not note.startswith("GURPS wounding modifier")]
    if "armor_divisor" in entry["gurps"]:
        profile["armor_divisor"] = entry["gurps"]["armor_divisor"]
    rule = dict(time="main", effects=[profile])
    validate_rule(rule, {})
    return rule, omitted


def compile_gurps_weapon(name, *, book, st, skill):
    key = row_key("wh40krp_weapon", book, name)
    if not valid(key) or table()[key][1]["kind"] != "weapon" or not source_matches(key):
        raise ValueError(f"unavailable source-bound weapon {name}")
    written, entry = table()[key]
    rule, omitted = gurps_weapon_rule(entry, st=st, skill=skill)
    return rule, dict(name=written.split("|")[2], source=written, sha256=entry["sha256"][0],
                      omitted=[*entry["omitted"], *omitted]), None


ARMOUR_SKILLS = {"balance", "climb", "escape artist", "hide", "jump", "move silently",
                 "sleight of hand", "tumble", "swim"}
ARMOUR_CATEGORIES = {"light", "medium", "heavy"}
ADDITIONAL_NONPROFICIENT_SKILLS = {"open lock", "ride", "use rope"}


def armour_nonproficiency_change(card, armour):
    """Return the new minus old penalty, or None for an unresolved fitting.

    The source card's attack, check and skill totals include the old fit.
    Known zero ACP needs no old training declaration. An absent proficiency
    receipt never establishes nonproficiency.
    """
    receipts = card.get("armor_proficiency", {})
    new = receipts.get(armour.get("category"))
    old = receipts.get(card.get("armor_category"))
    penalty = card["armor_check_penalty"]
    new_penalty = armour["check_penalty"]
    if (new is None and new_penalty) or (old is None and penalty):
        return None
    old_extra = penalty if old and not old["trained"] else 0
    new_extra = new_penalty if new and not new["trained"] else 0
    return new_extra - old_extra


def check_armour(armour):
    """The 3.5e replacement chassis and native FFG hit-location values."""
    required = {"ac", "max_dex", "check_penalty", "points", "primitive"}
    if not isinstance(armour, dict) or not required <= set(armour) <= required | {"save_context", "category", "spell_failure"}:
        raise ValueError("armour needs an AC chassis and its FFG point map")
    if "category" in armour and armour["category"] not in ARMOUR_CATEGORIES:
        raise ValueError("unknown translated armour category")
    if "spell_failure" in armour:
        chance = armour["spell_failure"]
        if type(chance) is not int or not 0 <= chance <= 100 or "category" not in armour:
            raise ValueError("spell failure requires a percentage and an armour category")
    contexts = armour.get("save_context", {})
    if not isinstance(contexts, dict) or any(
        not isinstance(tag, str) or not re.fullmatch(r"[a-z][a-z_]*", tag)
        or not isinstance(saves, dict) or not saves or set(saves) - {"fort", "ref", "will"}
        or any(type(value) is not int for value in saves.values())
        for tag, saves in contexts.items()
    ):
        raise ValueError("armour save context needs names and integer save modifiers")
    for name in ("ac", "check_penalty"):
        if type(armour[name]) is not int:
            raise ValueError(f"invalid armour {name}")
    cap = armour["max_dex"]
    if cap is not None and (type(cap) is not int or cap < 0):
        raise ValueError("invalid armour max_dex")
    if armour["ac"] < 0 or armour["check_penalty"] > 0:
        raise ValueError("invalid armour chassis")
    points = armour["points"]
    if not isinstance(points, dict) or set(points) != {"head", "arms", "body", "legs"}:
        raise ValueError("translated armour needs four hit locations")
    _scripts("abilities").validate_armour({
        "armour": {"points": points, "table": "40k", "primitive": armour["primitive"]},
        "dr": points["body"],
    })


def apply_armour_service(card):
    """Credit a declared day's work to the wearer's currently fitted armour."""
    for record in card.get("noncombat", {}).values():
        fields = record["fields"]
        if "service_minutes" not in fields or "armour_service_bonus" not in fields or "service_applied" in fields:
            continue
        fields["service_applied"] = 0
        armour = card.get("armour")
        if not armour or fields["service_minutes"] < fields["daily_service_required"]:
            continue
        points = armour["points"]
        bonus = fields["armour_service_bonus"]
        if isinstance(points, dict):
            enhanced = {location: value + bonus if value else value for location, value in points.items()}
            body_change = enhanced["body"] - points["body"]
        else:
            body_change = bonus if points else 0
            enhanced = points + body_change
        card["armour"] = dict(armour, points=enhanced)
        card["dr"] += body_change
        fields["service_applied"] = bonus if enhanced != points else 0


def equip_armour(card, name, armour):
    """Replace one worn chassis, preserving non-armour AC and DR.

    A 3.5e sheet needs the worn armour component already included in its
    totals. A native FFG card already tracks armour points inside DR. Keep
    that mode instead of applying the 3.5e AC bonus a second time.
    """
    if card.get("equipped_armour"):
        raise ValueError(f"{card['name']} already has a translated armour suit")
    if any("ac" in form for form in card.get("forms", {}).values()):
        raise ValueError(f"{card['name']}: armour contribution to form AC is unresolved")
    old_armour = card.get("armour")
    if old_armour:
        old_points = old_armour["points"]
        old_body = old_points["body"] if isinstance(old_points, dict) else old_points
        new_points = armour["points"]
        card["dr"] += new_points["body"] - old_body
        armour_record = {"points": dict(new_points), "table": old_armour.get("table", "40k"),
                         "primitive": armour["primitive"]}
        if type(old_points) is int and len(set(new_points.values())) == 1:
            armour_record["points"] = new_points["body"]
            del armour_record["table"]
        card["armour"] = armour_record
    else:
        old_bonus = card.get("armor_bonus")
        old_penalty = card.get("armor_check_penalty")
        dex = (card.get("attributes") or {}).get("dex")
        if any(type(value) is not int for value in (old_bonus, old_penalty, dex, card.get("touch"))):
            raise ValueError(f"{card['name']}: armour AC, check penalty, Dexterity and touch AC must be sourced")
        dexterity = (dex - 10) // 2
        old_dex = min(dexterity, card.get("max_dex", dexterity))
        cap = armour["max_dex"]
        new_dex = min(dexterity, cap) if cap is not None else dexterity
        dex_change = new_dex - old_dex
        card["ac"] += armour["ac"] - old_bonus + dex_change
        card["touch"] += dex_change
        card["armor_bonus"] = armour["ac"]
        if cap is None:
            card.pop("max_dex", None)
        else:
            card["max_dex"] = cap
        # Preserve an explicit denial exception (for example Uncanny Dodge).
        old_loss = card.get("dex_denial_loss")
        if old_loss != 0:
            denied = (old_dex if old_loss is None else old_loss) + dex_change
            if denied > 0:
                card["dex_denial_loss"] = denied
            else:
                card.pop("dex_denial_loss", None)
        penalty_change = armour["check_penalty"] - old_penalty
        nonproficiency = armour_nonproficiency_change(card, armour)
        for skill, total in card.get("skills", {}).items():
            key = skill.casefold()
            if key in ARMOUR_SKILLS:
                change = penalty_change * (2 if key == "swim" else 1)
            elif key in ADDITIONAL_NONPROFICIENT_SKILLS and nonproficiency is not None:
                change = nonproficiency
            else:
                continue
            if type(total) is not int:
                raise ValueError(f"{card['name']}: unresolved {skill} total for armour replacement")
            card["skills"][skill] = total + change
        if nonproficiency:
            card["armor_nonproficiency"] = nonproficiency
        card["armor_check_penalty"] = armour["check_penalty"]
    if "category" in armour:
        card["armor_category"] = armour["category"]
    card.pop("armor_spell_failure", None)
    if "spell_failure" in armour:
        card["armor_spell_failure"] = armour["spell_failure"]
    for tag, changes in armour.get("save_context", {}).items():
        modifiers = card.setdefault("save_context", {}).setdefault(tag, {})
        for save, value in changes.items():
            modifiers[save] = modifiers.get(save, 0) + value
    card["equipped_armour"] = name


def check(entry):
    """Raise ValueError unless the entry is a complete, valid translation."""
    if not isinstance(entry, dict) or set(entry) - ENTRY_KEYS:
        raise ValueError("unknown entry field")
    if entry.get("kind") not in KINDS:
        raise ValueError("unknown translation kind")
    if type(entry.get("tier")) is not int or not 0 <= entry["tier"] <= 6:
        raise ValueError("tier 0-6 required")
    digests = entry.get("sha256")
    if not isinstance(digests, list) or not digests or not all(
            isinstance(d, str) and d != "0" * 64 and re.fullmatch(r"[0-9a-f]{64}", d) for d in digests):
        raise ValueError("sha256 list required")
    gurps = entry.get("gurps")
    if not isinstance(gurps, dict) or not gurps:
        raise ValueError("GURPS 4e block required (both systems are mandatory)")
    if entry["kind"] == "creature":
        report = compile_sheet(entry["sheet"])
        if not report.get("ready"):
            raise ValueError("sheet does not compile: " + "; ".join(report.get("errors", []))[:300])
    elif entry["kind"] == "weapon":
        weapon_rule(entry, attack=0, strength_bonus=0)
        if "usage" in gurps:
            gurps_weapon_rule(entry, st=10, skill=10)
        side_rule = entry.get("rules") or {}
        if len(side_rule) > 1:
            raise ValueError("weapon attaches at most one compiled side rule")
        for rule in side_rule.values():
            validate_rule(rule, entry.get("pools") or {})
    elif entry["kind"] == "armour":
        check_armour(entry["armour"])
        side_rule = entry.get("rules") or {}
        if len(side_rule) > 1:
            raise ValueError("armour attaches at most one compiled side rule")
        for rule in side_rule.values():
            validate_rule(rule, entry.get("pools") or {})
    elif entry["kind"] in ("noncombat", "mutation"):
        record = entry["record"]
        _scripts("noncombat").validate_record(record, record["name"])
        if record["text"]["sha256"] not in digests:
            raise ValueError("non-combat record has an unpinned source")
        if entry["kind"] == "mutation" and (
            record["family"] != "wfrp_mutation" or type(record["fields"].get("fear_points")) is not int
            or not 0 <= record["fields"]["fear_points"] <= 4
            or record["fields"].get("occurrence") not in ("single", "multiple")
            or record["effects"]
        ):
            raise ValueError("mutation needs a descriptive record with its Fear points and occurrence")
        if entry["kind"] == "mutation" and "movement_increase" in record["fields"]:
            increase = record["fields"]["movement_increase"]
            if type(increase) is not int or increase <= 0:
                raise ValueError("movement mutation needs a positive increase to WFRP Movement")
    elif entry["kind"] == "weapon_boon":
        boon_rule(entry, spell_level=entry["boon"]["level"], cost={"slot": 1}, concentration=0)
    elif entry["kind"] == "ammunition":
        ammunition_rule(entry, form="bow", bow="longbow", attack=0, damage_bonus=0, bow_enhancement=0, pool="arrow")
    elif entry["kind"] == "psychic_focus":
        focus_rule(entry, entry["focus"]["minimum_rating"])
    else:
        rules = entry.get("rules")
        if not isinstance(rules, dict) or not rules:
            raise ValueError("rules required")
        for rule in rules.values():
            validate_rule(rule, entry.get("pools") or {})


@lru_cache(maxsize=None)
def valid(key):
    found = table().get(key)
    if found is None:
        return False
    try:
        entry = found[1]
        check(entry)
        if entry["kind"] in ("noncombat", "mutation"):
            record = entry["record"]
            if row_key(record["family"], record["book"], record["name"]) != key:
                raise ValueError("non-combat record belongs to a different source row")
    except (ValueError, KeyError, TypeError):
        return False
    return True


@lru_cache(maxsize=None)
def _export_digests():
    """{folded key: set of text digests} from the private export, or None."""
    try:
        from . import noncombat
    except ImportError:  # pragma: no cover - script use
        import noncombat
    index = noncombat.index()
    if index is None:
        return None
    digests = {}
    for key in table():
        family, book, name = key.split("|", 2)
        rows = index.get((family, book, name), ())
        digests[key] = {hashlib.sha256(row["full"].encode("utf8")).hexdigest()
                        for row in rows if row.get("full")}
    return digests


def source_matches(key):
    digests = _export_digests()
    if digests is None:
        return True  # No private export in packaged builds or public CI.
    entry = table()[key][1]
    actual = digests.get(key, set())
    if entry["kind"] in ("noncombat", "mutation"):
        return entry["record"]["text"]["sha256"] in actual
    return bool(actual.intersection(entry["sha256"]))


def codex_converted(edition, family, book, name):
    key = row_key(family, book, name)
    return valid(key) and source_matches(key)


def codex_status(edition, family, book, name):
    key = row_key(family, book, name)
    found = table().get(key)
    if not found:
        return None
    entry = found[1]
    if omissions(entry):
        return "translated_partial"
    if entry["kind"] == "noncombat":
        return "translated_noncombat"
    return None


def omissions(entry):
    return [*entry.get("omitted", []), *entry.get("sheet", {}).get("omitted", [])]


def codex_gap(edition, family, book, name):
    key = row_key(family, book, name)
    if key in table():
        if not valid(key):
            return "translated entry does not validate"
        if not source_matches(key):
            return "translated entry source digest does not match the private export"
        gaps = omissions(table()[key][1])
        if gaps:
            return "; ".join(gaps)
    return None


def mutation_review(row, fear):
    """Return the descriptive receipt for this exact already-compiled source row."""
    key = row_key(row["fam"], row["book"], row["name"])
    found = table().get(key)
    if found is None or found[1]["kind"] != "mutation":
        return None
    source, entry = found
    digest = hashlib.sha256(row["full"].encode("utf8")).hexdigest()
    if not valid(key) or not source_matches(key) or digest not in entry["sha256"]:
        raise ValueError("mutation review does not match the retained source row")
    if entry["record"]["fields"]["fear_points"] != fear:
        raise ValueError("mutation review disagrees with the source Fear points")
    return entry["record"], dict(source=source, sha256=[digest], omitted=entry.get("omitted", []))


def mutation_chart(table, roll, sides):
    """Read a played face against the source receipt's ordered ranges."""
    if not re.fullmatch(r"[0-9]+", roll) or not 1 <= int(roll) <= sides:
        raise ValueError(f"appearance needs a played d{sides} face")
    face = int(roll)
    for row in table.rstrip(".").split(", "):
        numbers, result = row.split(" ", 1)
        first, _, last = numbers.partition("-")
        if int(first) <= face <= int(last or first):
            return result
    raise ValueError(f"appearance table does not define {face}")


def mutation_appearance(record, rolls):
    """Resolve a source chart from recorded acquisition dice without re-rolling."""
    fields, name = record["fields"], record["name"]
    if name == "Crown of Flesh":
        return mutation_chart(fields["crown"], rolls, 10)
    if name == "Rearranged Face":
        resolved = {}
        for entry in rolls.split(","):
            feature, _, faces = entry.partition(":")
            feature = " ".join(feature.casefold().split())
            if not re.fullmatch(r"[a-z][a-z -]{0,39}", feature) or feature in resolved:
                raise ValueError("declare each rearranged feature once")
            face, subroll, front = faces.partition("/")
            place = mutation_chart(fields["location"], face, 10)
            if place == "front":
                front_place = mutation_chart(fields["front"], front, 10)
                place = f"front ({front_place})"
            elif subroll:
                raise ValueError("a second d10 is only used on a front-face result")
            resolved[feature] = place
        return ", ".join(f"{feature} to {place}" for feature, place in resolved.items())
    if name == "Limb Transference":
        count, _, series = rolls.partition(":")
        pairs = series.split(",")
        if not re.fullmatch(r"[1-5]", count) or int(count) != len(pairs):
            raise ValueError("declare the resolved number of parts and one roll pair per part")
        resolved = []
        for pair in pairs:
            body, _, arrival = pair.partition("/")
            part = mutation_chart(fields["part"], body, 100)
            if part in ("undefined", "GM choice"):
                raise ValueError(f"body-part roll {body} needs a GM ruling")
            place = mutation_chart(fields["arrival"], arrival, 100)
            resolved.append(f"{part} to {place}")
        return ", ".join(resolved)
    raise ValueError("this mutation has no executable appearance chart")


# Fighters (fight.py CONVERTED_FIGHTERS) and rules to give with + (ADDABLE).

@lru_cache(maxsize=None)
def creature_names():
    candidates = []
    for key, (written, entry) in sorted(table().items()):
        if entry.get("kind") == "creature" and valid(key) and source_matches(key):
            family, book, name = written.split("|", 2)
            candidates.append((slug(name), slug(f"{book} {family}"), key))
    counts = Counter(name for name, _, _ in candidates)
    return {
        (name if counts[name] == 1 else f"{name}-from-{qualifier}") + "-tr": key
        for name, qualifier, key in candidates
    }


def fight_sheet(name):
    key = creature_names().get(name)
    if key is None:
        return None
    written, entry = table()[key]
    report = compile_sheet(entry["sheet"])
    _, book, title = written.split("|", 2)
    notes = [f"translated from {book}, {title} (tier {entry['tier']})"]
    notes += ["left out: " + x for x in entry.get("omitted", [])]
    return report, dict(entry.get("actor") or {}), notes


def convert_rules():
    """Rows for fight.py's ADDABLE: one per rule of every rule entry."""
    out = []
    for key, (written, entry) in sorted(table().items()):
        if (entry.get("kind") in ("creature", "weapon_boon", "mutation", "psychic_focus", "ammunition")
                or not valid(key) or not source_matches(key)):
            continue
        family, book, name = written.split("|", 2)
        receipt = dict(source=written, sha256=entry["sha256"], pools=entry.get("pools", {}),
                       omitted=entry.get("omitted", []))
        qualifier = f"{book} {family}"
        if entry["kind"] == "noncombat":
            record = entry["record"]
            out.append(dict(name=name, status="converted", table=record,
                            note=f"{name}: {record['verdict'][0]}", qualifier=qualifier,
                            receipt=receipt))
            continue
        if entry["kind"] == "weapon":
            side_rule = next(iter((entry.get("rules") or {}).values()), None)
            out.append(dict(name=name, status="converted", weapon=entry, rule={"weapon": True},
                            side_rule=side_rule, qualifier=qualifier, receipt=receipt))
            continue
        if entry["kind"] == "armour":
            out.append(dict(name=name, status="converted", armour=entry["armour"],
                            rule=next(iter((entry.get("rules") or {}).values()), None),
                            qualifier=qualifier, receipt=receipt))
            continue
        for label, rule in entry["rules"].items():
            shown = name if len(entry["rules"]) == 1 else f"{name} {label}"
            out.append(dict(name=shown, status="converted", rule=rule,
                            qualifier=qualifier, receipt=receipt))
    return out


def summary():
    counts = Counter()
    for key, (written, entry) in table().items():
        if not valid(key):
            status = "invalid"
        elif not source_matches(key):
            status = "source-mismatch"
        elif omissions(entry):
            status = "open-mechanics"
        else:
            status = "bound"
        counts[written.split("|", 1)[0], status] += 1
    return counts


def main():
    counts = summary()
    print(json.dumps({f"{f} {s}": n for (f, s), n in sorted(counts.items())}, indent=2))
    print("total bound:", sum(n for (_, s), n in counts.items() if s == "bound"))
    print("total with open mechanics:", sum(n for (_, s), n in counts.items() if s == "open-mechanics"))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from scripts.importers import translated as _module

    sys.exit(_module.main())
