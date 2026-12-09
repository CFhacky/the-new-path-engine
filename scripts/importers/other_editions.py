"""Converter for Codex rows from editions and systems outside the SRD packs.

Reads three vendored public sources and nothing else (no prose, no LLM):

- ``vendor/tricalc-35/``: ruoyichen2016/tricalculator ``data/books``, PCGen-style
  TOML for 115 D&D 3.0/3.5 books (Magic Item Compendium, Arms and Equipment
  Guide, DMG, Epic Level Handbook, Monster Manual II-IV, Fiend Folio, ...).
  Items carry typed ``modify`` effects; creatures carry size, type, hit dice,
  ability adjustments and natural armor, but their attacks exist only in the
  ``summary`` prose.
- ``vendor/deathwatch-foundry/``: cec-software/deathwatch_foundryvtt
  ``src/packs-source``, Foundry JSON for Warhammer 40,000 Deathwatch weapons,
  armour, talents, psychic powers and enemies.
- ``vendor/wfrp2e-foundry/``: moo-man/WFRP2e-FoundryVTT ``packs``, Foundry NeDB
  for WFRP 2e weapons, armour, talents and spells.

A Codex row converts when its matched record compiles to an engine rule in the
scripts/abilities.py vocabulary. Today that is a D&D 3.5 item whose structured
modifiers are all attack, damage, AC or save bonuses (from the tricalc record,
or from the converted D35E magic-items record of the same name). Every other
matched row is given the first idiom the engine lacks, and every unmatched row
names the sources searched. A sheet opts in by pasting the compiled rule:

    rule, receipt = other_editions.compile_item("Cloak of Resistance", bonus=3)
    sheet["abilities"]["Cloak of Resistance +3"] = rule
"""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import tomllib

try:
    from . import _skill_ids as skill_ids
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _skill_ids as skill_ids

NAME = "other_editions"
ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor"
TRICALC = VENDOR / "tricalc-35"
DEATHWATCH = VENDOR / "deathwatch-foundry"
WFRP2E = VENDOR / "wfrp2e-foundry"
SEARCHED = "2026-12-08"


class Unsupported(ValueError):
    """A record that does not compile, with a tag naming the first gap."""

    def __init__(self, tag, detail=""):
        super().__init__(tag + (": " + detail if detail else ""))
        self.tag = tag
        self.detail = detail


def key(name):
    """Codex identity of a name: case- and space-folded, typographic
    apostrophes made plain."""
    return " ".join(str(name).replace("’", "'").replace("‘", "'").casefold().split())


# --------------------------------------------------------------------------
# Vendored sources, each checked against its pinned digests
# --------------------------------------------------------------------------


@lru_cache(maxsize=None)
def upstream(folder):
    return json.loads((folder / "UPSTREAM.json").read_text(encoding="utf8"))


def _read(folder, rel):
    data = (folder / rel).read_bytes()
    pinned = upstream(folder)["files"].get(rel)
    if pinned != hashlib.sha256(data).hexdigest():
        raise ValueError(f"vendored file differs from its pinned digest: {folder.name}/{rel}")
    return data


def digest(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@lru_cache(maxsize=1)
def tricalc():
    """{key(name): [(book_dir, file, section, record), ...]} over every book,
    in path order."""
    index = {}
    files = sorted(f for f in upstream(TRICALC)["files"] if f.endswith(".toml"))
    for rel in files:
        data = tomllib.loads(_read(TRICALC, rel).decode("utf8"))
        book = rel.split("/")[2]
        for section, rows in data.items():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("name"), str):
                    index.setdefault(key(row["name"]), []).append((book, rel, section, row))
    return index


@lru_cache(maxsize=1)
def deathwatch():
    index = {}
    for rel in sorted(upstream(DEATHWATCH)["files"]):
        if not rel.endswith(".json"):
            continue
        row = json.loads(_read(DEATHWATCH, rel).decode("utf8"))
        if isinstance(row, dict) and isinstance(row.get("name"), str) and row.get("type"):
            index.setdefault(key(row["name"]), []).append((rel, row))
    return index


@lru_cache(maxsize=1)
def wfrp2e():
    index = {}
    for rel in sorted(upstream(WFRP2E)["files"]):
        if not rel.endswith(".db"):
            continue
        for line in _read(WFRP2E, rel).decode("utf8").splitlines():
            if line.strip():
                row = json.loads(line)
                if isinstance(row.get("name"), str) and row.get("type"):
                    index.setdefault(key(row["name"]), []).append((rel, row))
    return index


# --------------------------------------------------------------------------
# D&D 3.5 items: tricalc typed modifiers -> engine mod effects
# --------------------------------------------------------------------------

# Codex book -> the tricalc book folder that authors it. A row binds only to a
# record in its own book's folder: a same-named item from another book may be
# a revised reprint, so it is not taken as the same statblock. A Codex book
# with no folder here binds to the first record of that name.
BOOKS = {
    "Magic Item Compendium": "magic_item_compendium",
    "Arms and Equipment Guide": "arms_and_equipment",
    "Dungeon Master's Guide v3.5": "dmg",
    "Epic Level Handbook": "epic_level_handbook",
    "Epic_Level_Handbook": "epic_level_handbook",
    "MM1": "mm",
    "MM2": "monster_manual_2",
    "MM3": "monster_manual_3",
    "MM4": "monster_manual_4",
    "Fiend_Folio": "fiend_folio",
    "Libris_Mortis": "libris_mortis",
    "Draconomicon": "draconomicon",
    "Lords_of_Madness": "lords_of_madness",
    "Book of Exalted Deeds": "book_of_exalted_deeds",
    "Book of Vile Darkness": "book_of_vile_darkness",
    "Deities and Demigods": "deites_and_demigods",
    "FC2": "fiendish_codex_ii",
}
ITEM_SECTIONS = ("equipment", "equipment_modifiers")
CREATURE_SECTIONS = ("races",)
SAVES = {"fortitude": "fort", "reflex": "ref", "will": "will"}
TARGETS = {"COMBAT.AC": ["ac"], "COMBAT.TOHIT": ["accuracy"], "COMBAT.DAMAGE": ["bonus"]}
# Target prefixes with no engine modifier, named like the D35E gaps so the
# two converters' ranked tables add up.
# tricalc score targets -> the engine's ability modifiers (abilities.ABILITIES).
STATS = {k.upper(): k for k in ("str", "dex", "con", "int", "wis", "cha")}
TARGET_GAPS = (
    ("STAT.", "ability score modifier"),
    ("MOVEADD.", "speed modifier"),
    ("MOVE.", "speed modifier"),
    ("COMBAT.INITIATIVE", "initiative modifier"),
    ("COMBAT.TOHIT.", "attack modifier limited to melee or ranged"),
    ("COMBAT.AC.", "AC modifier limited by attack type"),
    ("COMBAT.DAMAGE.", "damage modifier limited by attack type"),
    ("HP", "hit point or miscellaneous modifier"),
    ("CASTERLEVEL", "caster level modifier"),
    ("SPELLRES", "spell resistance modifier"),
)
ACTION_GAPS = {
    "grant_special_ability": "source: special ability named only (effect in summary prose)",
    "grant": "source: granted feature without modifiers",
    "grant_tag": "source: granted feature without modifiers",
    "define_variable": "variable formula",
    "declare_variable": "variable formula",
    "modify_variable": "variable formula",
    "modify_formula": "variable formula",
}
PROSE = "source: effect only in summary prose"
# tricalc bonus_type labels -> the engine's bonus types (abilities.mod_total):
# D35E's keys for its labels (D35E.bonusModifiers, module/config.js:607-628,
# Rughalt/D35E@54b36da4). A label D35E lacks (Armor, NaturalArmor, ...) is
# its own type, lower-cased: same-type bonuses do not stack. Untyped, Dodge,
# Penalty and a ".STACK" label add, so they carry none.
D35E_BONUS_KEYS = {
    "Base": "base", "Enhancement": "enh", "Inherent": "inherent", "Deflection": "deflection",
    "Morale": "morale", "Luck": "luck", "Sacred": "sacred", "Insight": "insight",
    "Resistance": "resist", "Profane": "profane", "Trait": "trait", "Racial": "racial",
    "Size": "size", "Competence": "competence", "Circumstance": "circumstance",
    "Alchemical": "alchemical",
}


def bonus_type(label):
    """The engine bonus type of a tricalc bonus_type label, None if it adds."""
    if label in (None, "Untyped", "Dodge", "Penalty") or str(label).endswith(".STACK"):
        return None
    if label in D35E_BONUS_KEYS:
        return D35E_BONUS_KEYS[label]
    if not re.fullmatch(r"[A-Z][A-Za-z]*", str(label)):
        raise Unsupported("bonus type", str(label))
    return str(label)[0].lower() + str(label)[1:]


def _stats(target):
    if target in TARGETS:
        return TARGETS[target]
    if target.startswith("STAT."):
        stats = [STATS.get(n.strip().upper()) for n in target[5:].split(",")]
        if all(stats):
            return stats
    if target.startswith("SAVE."):
        names = target[5:].split(",")
        if names == ["ALL"]:
            return ["fort", "ref", "will"]
        stats = [SAVES.get(n.strip().casefold()) for n in names]
        if all(stats):
            return stats
    if target.startswith("SKILL."):
        # PCGen-style skill names, which are D35E's skill labels
        # (skill_check.SKILL_NAMES); a subskill such as "Craft (Alchemy)" or
        # another edition's skill ("Perception") is refused by name.
        stats = []
        for label in target[len("SKILL."):].split(","):
            if label.strip().upper() == "LIST" or label.strip().upper().startswith("TYPE"):
                raise Unsupported("skill group by PCGen type", target)
            try:
                stats.append(skill_ids.stat(skill_ids.label(label)))
            except skill_ids.UnknownSkill as exc:
                raise Unsupported(exc.tag, target) from None
        return stats
    for prefix, tag in TARGET_GAPS:
        if target.startswith(prefix):
            raise Unsupported(tag, target)
    raise Unsupported("modifier target " + target.split(".")[0], target)


def item_effects(record, group):
    """Engine mod effects for a tricalc item's ``effects``; raises
    Unsupported with the first gap."""
    effects = []
    for entry in record.get("effects") or []:
        action = entry.get("action") or {}
        kind = action.get("action")
        if kind != "modify":
            raise Unsupported(ACTION_GAPS.get(kind, "effect action " + str(kind)), action.get("name", ""))
        if entry.get("phase") != "equipment":
            raise Unsupported("effect phase " + str(entry.get("phase")))
        if entry.get("condition"):
            # An entry-level condition (a race match, ...) switches the
            # modifier on only for some wearers.
            raise Unsupported("conditional modifier", ", ".join(sorted(entry["condition"])))
        mod = action["modifier"]
        extra = set(mod) - {"target", "operation", "value", "bonus_type", "source"}
        if extra:
            raise Unsupported("conditional modifier", ", ".join(sorted(extra)))
        if mod.get("operation") != "add":
            raise Unsupported("modifier operation " + str(mod.get("operation")))
        value = mod["value"]
        if not isinstance(value, dict) or value.get("denominator") != 1:
            raise Unsupported("fractional or formula modifier", str(value))
        amount = value["numerator"]
        if type(amount) is not int:
            raise Unsupported("fractional or formula modifier", str(value))
        bonus = bonus_type(mod.get("bonus_type"))
        if mod["target"].startswith("DR."):
            # "DR.<bypass>" grants damage reduction N/<bypass>: a "dr"
            # modifier (abilities DR_MOD) for the encounter whose label the
            # strike reads (abilities DR_BYPASS, owner ruling 2026-12-09);
            # "-" (nothing overcomes it) needs no label.
            if bonus is not None or amount < 0:
                raise Unsupported("damage reduction", mod["target"])
            effect = dict(op="mod", stat="dr", value=amount, until="encounter",
                          group=f"{group}.dr")
            bypass = mod["target"][len("DR."):].strip()
            if bypass not in ("", "-", "—"):
                effect["dr_bypass"] = bypass
            effects.append(effect)
            continue
        for stat in _stats(mod["target"]):
            same = sum(1 for e in effects if e["stat"] == stat)
            effect = dict(op="mod", stat=stat, value=amount, until="encounter",
                          group=f"{group}.{stat}" + (f".{same + 1}" if same else ""))
            if bonus is not None:
                effect["bonus"] = bonus
            effects.append(effect)
    if effects:
        _gate(record)
        if record.get("armor_check_penalty") is not None or "max_dex_bonus" in record:
            raise Unsupported("armor item (max Dex and check penalty)")
        if record.get("armor_bonus"):
            # A typed armor bonus on a non-armor item (Vest of the Archmagi):
            # a flat AC modifier, like the bracers of armor D35E converts.
            effects.append(dict(op="mod", stat="ac", value=int(record["armor_bonus"]),
                                until="encounter", group=f"{group}.ac"))
        summary = str(record.get("summary") or "")
        if re.search(r"\bto (AC|Armor Class)\b", summary) and not any(
                e["stat"] == "ac" for e in effects):
            raise Unsupported("source: structured effects omit the AC bonus its summary states",
                              record["name"])
        # The turn rolls ability checks (escape and trip read check.str and
        # check.dex): a summary stating an ability-check bonus that the
        # structured effects leave out (Armbands of Might, Stability Weights)
        # would convert without it.
        stated = ABILITY_CHECK.search(summary)
        if stated and not any(e["stat"].startswith("check.") for e in effects):
            raise Unsupported("source: structured effects omit the ability-check modifier its "
                              "summary states", stated.group(0))
        situation = _situational(record, effects, summary)
        if situation:
            raise Unsupported("conditional modifier", situation)
    if not effects:
        if record.get("damage"):
            raise Unsupported("source: specific weapon (enhancement and powers only in summary prose)")
        if record.get("armor_bonus") or record.get("armor_check_penalty") is not None:
            raise Unsupported("armor item (max Dex and check penalty)")
        if record.get("plus") is not None or record.get("item_types"):
            raise Unsupported("source: weapon or armor special ability (effect only in summary prose)")
        raise Unsupported(PROSE)
    if record.get("damage_reduction"):
        raise Unsupported("damage reduction", ", ".join(record["damage_reduction"]))
    if record.get("spell_resistance"):
        raise Unsupported("spell resistance modifier")
    return effects


# An ability-check statement in an item summary: "Strength checks",
# "Charisma-based checks", "ability checks" (not "Strength-based skill checks").
ABILITY_CHECK = re.compile(
    r"\b(?:Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma|ability)(?:-based)? checks?\b")
# Words that limit a skill bonus to a situation: "Climb checks on ice walls",
# "Ride checks made while riding that griffon", "Search checks ... within 1
# ft.", "Diplomacy checks vs. good/neutral creatures", "to stay in saddle".
SITUATION = re.compile(r"\b(?:on|in|at|while|when|whenever|within|vs\.?|versus|against|to|made|if|"
                       r"for|during|only|except|involving|related|from|under|after|before)\b",
                       re.IGNORECASE)
SKILL_CHECKS = re.compile(r"(?:(?:,|,? and|,? or) [A-Z][\w ()'-]*?)*?(?: skill)? checks?\b")
WHILE_WORN = re.compile(r"\bwhile (?:worn|wearing|wielded|held|carried)\b", re.IGNORECASE)


def _situational(record, effects, summary):
    """The situation a skill modifier is limited to: the words after a
    modified skill's checks in the summary or in a modifier's source reason
    ("Climb checks on ice walls"); None when unconditional."""
    texts = [summary] + [str(((entry.get("action") or {}).get("modifier") or {}).get("source", {})
                             .get("reason") or "") for entry in record.get("effects") or []]
    labels = {skill_ids.skill_check.SKILL_NAMES[e["stat"][len("skill."):]]
              for e in effects if e["stat"].startswith("skill.") and e["stat"] != "skill.*"}
    for text in texts:
        for name in sorted(labels):
            for m in re.finditer(rf"\b{re.escape(name)}\b", text):
                checks = SKILL_CHECKS.match(text[m.end():])
                if not checks:
                    continue
                fragment = re.split(r"[.;,()]| and | but ", text[m.end() + checks.end():], maxsplit=1,
                                    flags=re.IGNORECASE)[0]
                if SITUATION.search(WHILE_WORN.sub(" ", fragment)):
                    return (name + checks.group(0) + fragment).strip()
    return None


def _gate(record):
    """Records whose structured modifiers are not the whole item: a specific
    weapon (its enhancement and weapon powers are not item modifiers) and a
    cursed item (its effect switches on in play)."""
    if record.get("damage"):
        raise Unsupported("specific weapon (enhancement and weapon powers not emitted)",
                          record["name"])
    if "Cursed" in (record.get("type_tags") or ()):
        raise Unsupported("conditional modifier", "cursed item: its effect triggers in play")


PLUS = re.compile(r"^(.*?) \+(\d+)$")


def item_candidates(book, name):
    """Records a Codex item row names: [(bonus, (book, file, section,
    record))]. An exact name gives bonus None. A Codex row naming an item
    family (Cloak of Resistance; DMG ring rows such as Protection) takes every
    "<name> +N" (or "Ring of <name> +N") variant, and the sheet picks N."""
    index = tricalc()
    preferred = BOOKS.get(book)

    def pick(name_key):
        hits = [h for h in index.get(name_key, ()) if h[2] in ITEM_SECTIONS
                and (preferred is None or h[0] == preferred)]
        return hits[:1]

    exact = pick(key(name))
    if exact:
        return [(None, exact[0])]
    for prefix in ("", "ring of "):
        family = []
        for bonus in range(1, 21):
            hit = pick(f"{prefix}{key(name)} +{bonus}")
            if hit:
                family.append((bonus, hit[0]))
        if family:
            return family
    return []


@lru_cache(maxsize=1)
def _d35e():
    sys.path.insert(0, str(ROOT / "scripts"))
    import d35e_import  # noqa: E402

    return d35e_import


@lru_cache(maxsize=1)
def d35e_items():
    """Converted D35E magic-items records by name key: D35E's own vetted
    change mapping, used before tricalc when it has the item."""
    d = _d35e()
    return {key(x["name"]): x for x in d.convert_pack("magic-items") if x["status"] == "converted"}


def _d35e_family(name):
    items = d35e_items()
    if key(name) in items:
        return [(None, items[key(name)])]
    return [(n, items[f"{key(name)} +{n}"]) for n in range(1, 21) if f"{key(name)} +{n}" in items]


def compile_item(name, *, bonus=None, book=None):
    """An ``initial`` rule holding a 3.5 item's modifiers for the encounter.
    ``bonus`` picks the +N variant when the name is an item family."""
    family = _d35e_family(name)
    if family:
        chosen = _choose(family, bonus, name)
        d = _d35e()
        raw = d.records("magic-items")[d.rule_key(chosen["name"])]
        data = raw.get("data") or {}
        if raw.get("type") == "weapon" or data.get("weaponData") or data.get("enh"):
            raise Unsupported("specific weapon (enhancement and weapon powers not emitted)",
                              chosen["name"])
        for hit in tricalc().get(key(chosen["name"]), ()):
            if hit[2] in ITEM_SECTIONS:
                _gate(dict(hit[3], damage=None))
        rule, receipt = d.compile_modifier("magic-items", chosen["name"])
        receipt = dict(receipt, via="D35E magic-items record (scripts/d35e_import.py)")
        return rule, receipt
    family = item_candidates(book, name)
    if not family:
        raise KeyError("no vendored record for item " + name)
    book_dir, rel, section, record = _choose(family, bonus, name)
    effects = item_effects(record, "oe." + key(record["name"]))
    rule = dict(time="initial", effects=effects)
    receipt = dict(
        name=record["name"],
        source=f"vendor/tricalc-35/{rel}@{upstream(TRICALC)['commit'][:12]}",
        sha256=digest(record),
        activation="passive",
        scope="the record's structured modifiers for the whole encounter; properties stated "
        "only in its summary are not applied",
    )
    return rule, receipt


def _choose(family, bonus, name):
    if family[0][0] is None:
        if bonus is not None:
            raise ValueError(f"{name} has no +N variants")
        return family[0][1]
    variants = dict(family)
    if bonus is None:
        raise ValueError(f"{name} needs a bonus: one of {sorted(variants)}")
    if bonus not in variants:
        raise ValueError(f"{name} has no +{bonus} variant")
    return variants[bonus]


def _validate(rule):
    sys.path.insert(0, str(ROOT / "scripts"))
    from abilities import validate_effect

    for effect in rule["effects"]:
        validate_effect(effect, set())


@lru_cache(maxsize=None)
def item_result(book, name):
    """dict(status, tag, params, rule, receipt) for a 3.5 item row. A family
    row converts when every variant does; params pick its first variant."""
    family = _d35e_family(name) or item_candidates(book, name)
    if not family:
        return dict(status="unsupported",
                    tag="source: no structured record (tricalc 3.5 books, D35E, PCGen rsrd)")
    variants = [b for b, _ in family]
    try:
        for bonus in variants:
            rule, receipt = compile_item(name, bonus=bonus, book=book)
            _validate(rule)
        rule, receipt = compile_item(name, bonus=variants[0], book=book)
    except Unsupported as exc:
        return dict(status="unsupported", tag=exc.tag, detail=exc.detail)
    params = {} if variants[0] is None else dict(bonus=variants[0])
    return dict(status="converted", params=params, variants=variants, rule=rule, receipt=receipt)


# --------------------------------------------------------------------------
# D&D 3.5 creatures: tricalc races carry no structured attacks
# --------------------------------------------------------------------------


def creature_gap(book, name):
    hits = [h for h in tricalc().get(key(name), ()) if h[2] in CREATURE_SECTIONS]
    if not hits:
        return "source: no structured record (tricalc 3.5 books, D35E, PCGen rsrd)"
    own = [h for h in hits if BOOKS.get(book) in (None, h[0])]
    if not own:
        return "source: no structured record in this book's tricalc folder"
    record = own[0][3]
    if record.get("natural_attacks"):
        return "needs converter: tricalc race to creature card (BAB, hit points and saves by type)"
    return "source: natural attacks only in summary prose (tricalc race record)"


# --------------------------------------------------------------------------
# Warhammer roleplay and wargame rows: sources vendored, resolution missing
# --------------------------------------------------------------------------

# 40K roleplay and WFRP resolve every attack, talent and power as a d100 test
# against a characteristic. The engine resolves d20 attacks against AC and has
# no characteristic test, Penetration, per-location armour or Toughness Bonus
# soak, and no conversion of either system to d20 is an owner ruling. A matched
# record is tagged with the primitive its own fields need.
DW_PRIMITIVE = {
    "weapon": "needs primitive: d100 WS/BS test with damage, Penetration and rate of fire",
    "ammunition": "needs primitive: d100 WS/BS test with damage, Penetration and rate of fire",
    "armor": "needs primitive: per-location armour points",
    "talent": "needs primitive: d100 characteristic test modifier",
    "trait": "needs primitive: d100 characteristic test modifier",
    "psychic-power": "needs primitive: Focus Power test and Psy Rating",
    "enemy": "needs primitive: d100 characteristic profile (Toughness Bonus soak, wounds)",
    "horde": "needs primitive: d100 characteristic profile (Toughness Bonus soak, wounds)",
    "gear": "needs primitive: d100 characteristic test modifier",
    "cybernetic": "needs primitive: d100 characteristic test modifier",
    "implant": "needs primitive: d100 characteristic test modifier",
}
WFRP_PRIMITIVE = {
    "weapon": "needs primitive: d100 WS/BS test with Strength Bonus damage",
    "ammunition": "needs primitive: d100 WS/BS test with Strength Bonus damage",
    "armour": "needs primitive: per-location armour points",
    "talent": "needs primitive: d100 characteristic test modifier",
    "spell": "needs primitive: WFRP casting roll (Magic characteristic dice pool)",
}
NO_SOURCE = {
    "wh40krp": "source: no structured public record (Foundry deathwatch, dark-heresy, "
    f"rogue-trader systems searched {SEARCHED})",
    "wfrp": f"source: no structured public record (Foundry WFRP 2e systems searched {SEARCHED})",
    "wh40k_wargame": "source: no structured public record (BSData shows no public repositories "
    f"on {SEARCHED}; mirrors are empty)",
    "whfb_wargame": "source: no structured public record (BSData shows no public repositories "
    f"on {SEARCHED}; mirrors are empty)",
    "ad2e": f"source: no structured public record (GitHub searched {SEARCHED})",
    "gurps3e": f"source: no structured public record (GitHub searched {SEARCHED})",
    "dnd4e_creature": "source: no structured public record (Foundry dnd4e has no monster pack, "
    f"searched {SEARCHED})",
}
DW_TYPES = {
    "wh40krp_weapon": {"weapon", "ammunition"},
    "wh40krp_armour": {"armor"},
    "wh40krp_forcefield": {"gear"},
    "wh40krp_gear": {"gear", "cybernetic", "implant", "ammunition"},
    "wh40krp_talent": {"talent", "trait"},
    "wh40krp_psychic": {"psychic-power"},
    "wh40krp_adversary": {"enemy", "horde"},
}
WFRP_TYPES = {"wfrp_gear": {"weapon", "armour", "ammunition"}, "wfrp_creature": set(),
              "wfrp_mutation": set()}


def warhammer_gap(family, name):
    if family in DW_TYPES:
        for rel, row in deathwatch().get(key(name), ()):
            if row["type"] in DW_TYPES[family]:
                return DW_PRIMITIVE[row["type"]]
        return NO_SOURCE["wh40krp"]
    if family in WFRP_TYPES:
        for rel, row in wfrp2e().get(key(name), ()):
            if row["type"] in WFRP_TYPES[family]:
                return WFRP_PRIMITIVE[row["type"]]
        return NO_SOURCE["wfrp"]
    return NO_SOURCE.get(family) or NO_SOURCE[family.split("_")[0]]


# --------------------------------------------------------------------------
# Plug-in contract (scripts/importers/__init__.py)
# --------------------------------------------------------------------------

ITEM_FAMILIES = {"magic_item", "epic_item"}
CREATURE_FAMILIES = {"creature", "epic_monster"}
OTHER_FAMILIES = {
    ("wfrp", "wfrp_creature"), ("wfrp", "wfrp_gear"), ("wfrp", "wfrp_mutation"),
    ("wh40k", "wh40k_wargame"), ("whfb", "whfb_wargame"),
    ("ad&d 2e", "ad2e_monster"), ("ad&d 2e", "ad2e_psionic"), ("ad&d 2e", "ad2e_spell"),
    ("gurps 3e", "gurps3e_creature"), ("gurps 3e", "gurps3e_item"),
    ("gurps 3e", "gurps3e_spell"), ("4e", "dnd4e_creature"),
} | {("wh40k roleplay", f) for f in DW_TYPES}


@lru_cache(maxsize=None)
def _status(edition, family, book, name):
    if edition == "35" and family in ITEM_FAMILIES:
        result = item_result(book, name)
        return result["status"] == "converted", result.get("tag")
    if edition == "35" and family in CREATURE_FAMILIES:
        return False, creature_gap(book, name)
    if (edition, family) in OTHER_FAMILIES:
        return False, warhammer_gap(family, name)
    return False, None


def codex_converted(edition, family, book, name):
    return _status(edition, family, book, name)[0]


def codex_gap(edition, family, book, name):
    return _status(edition, family, book, name)[1]


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def report(rows=None):
    """Per-family counts and ranked gaps over the Codex rows this converter
    is asked about (needs_adapter or missing_full_text)."""
    from collections import Counter, defaultdict

    sys.path.insert(0, str(ROOT))
    from scripts import corpus_coverage, rule_sources

    rows = rows if rows is not None else list(rule_sources.registry())
    _, entries = corpus_coverage.coverage(rows)
    counts = defaultdict(Counter)
    gaps = Counter()
    examples = defaultdict(list)
    for e in entries:
        if e["status"] not in ("needs_adapter", "missing_full_text", NAME + "_converted"):
            continue
        converted, gap = _status(e["edition"], e["family"], e["book"], e["name"])
        if not converted and gap is None:
            continue
        counts[e["family"]]["converted" if converted else "gap"] += 1
        if gap:
            tag = gap
            gaps[tag] += 1
            if len(examples[tag]) < 3:
                examples[tag].append(e["name"])
    return counts, gaps, examples


def main():
    counts, gaps, examples = report()
    print("| Family | Rows asked | Converted |")
    print("|---|---:|---:|")
    for family in sorted(counts):
        c = counts[family]
        print(f"| {family} | {c['converted'] + c['gap']} | {c['converted']} |")
    print()
    print("| Rank | Gap | Rows | Examples |")
    print("|---:|---|---:|---|")
    for rank, (tag, n) in enumerate(gaps.most_common(), 1):
        print(f"| {rank} | {tag} | {n} | {'; '.join(examples[tag])} |")


if __name__ == "__main__":
    main()
