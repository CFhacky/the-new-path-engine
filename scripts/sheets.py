"""New Path sheet compiler. Conversion dictionary 3b7e821484b0812a84aec9dc36ae34cc.
Martial ruling 42ee821484b081bab0b3d0dddeb16aff. Native values always win.
"""

if __package__:
    from . import edition_import
else:
    import edition_import
import copy
import hashlib
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

try:
    from . import sensing
except ImportError:
    import sensing
try:
    from .importers import _alignment
except ImportError:
    from importers import _alignment

# abilities.ALIGNMENTS: the names a card's "alignment" takes.
CARD_ALIGNMENTS = ("lawful_good", "neutral_good", "chaotic_good", "lawful_neutral", "true_neutral",
                   "chaotic_neutral", "lawful_evil", "neutral_evil", "chaotic_evil", "unaligned")


def card_alignment(value):
    """A sheet's alignment field as a card alignment: an engine name as is,
    a stat block's code ("LE") or phrase ("lawful evil", "Always neutral"),
    or 5e "unaligned"; None when it names no single alignment."""
    if value in CARD_ALIGNMENTS:
        return value
    if not isinstance(value, str):
        return None
    if " ".join(value.split()).casefold() == "unaligned":
        return "unaligned"
    return _alignment.from_code(value.strip()) or _alignment.from_text(value)

SYSTEMS = "35 gurps4 hybrid 3e 5e 5e24 adnd1 adnd2 basic 4e pf1 pf2".split()
SKILL = [
    (0, 8),
    (3, 10),
    (6, 11),
    (9, 12),
    (12, 13),
    (15, 14),
    (18, 15),
    (21, 16),
    (25, 17),
    (29, 18),
    (33, 19),
]
MARTIAL = [(0, 10), (2, 12), (5, 14), (8, 16), (11, 18), (15, 20), (18, 22)]
SAVE = [(0, "none"), (3, "+3"), (6, "+5"), (9, "+8"), (12, "near immunity")]
ATTR = [(8, 8), (9, 9)] + [(i, 10 + (i - 10) // 2) for i in range(10, 27, 2)]
ABILITY = dict(str="st", dex="dx", con="ht", int="iq")
RATE = dict(
    fighter=4,
    warblade=4,
    monk=4,
    rogue=3,
    warlock=3,
    wizard=2,
    barbarian=4,
    paladin=4,
    ranger=4,
    cleric=3,
    druid=3,
    bard=3,
    sorcerer=2,
)
FLOOR = dict(established=0, veteran=80, master=90, exceptional=100)
# Quarters per level for a base attack kind, as RATE gives the base classes.
KIND_QUARTERS = dict(good=4, avg=3, poor=2)
_PRESTIGE = None


def _prestige_table_module():
    try:
        from .importers import codex_recovered_other
    except ImportError:
        from importers import codex_recovered_other
    return codex_recovered_other


def _prestige_rules():
    """{lower-case name: [distinct committed progression rules]} for every
    converted prestige class (scripts/importers/codex_recovered_other.py).
    Loaded on first use; empty where the table module cannot load."""
    global _PRESTIGE
    if _PRESTIGE is None:
        try:
            table = _prestige_table_module()
            found = {}
            for key, entry in sorted(table.table_cache().items()):
                family, _, name = key.split("#")[0].split("|", 2)
                if (family == "prestige_class" and entry.get("kind") == "class_progression"
                        and table.valid(key)):
                    rule = {k: entry["rule"][k] for k in ("bab", "fort", "ref", "will", "levels")}
                    rules = found.setdefault(name.strip().lower(), [])
                    if rule not in rules:
                        rules.append(rule)
            _PRESTIGE = found
        except Exception:
            _PRESTIGE = {}
    return _PRESTIGE


def prestige_class(name):
    """The committed progression rule (bab, fort, ref and will kinds and the
    class's levels) for a converted prestige class named exactly, any case,
    or None when the name is unknown or ambiguous."""
    rules = _prestige_rules().get(str(name).strip().lower())
    return rules[0] if rules and len(rules) == 1 else None
FIVE = {
    "acrobatics": "Tumble / Balance",
    "animal handling": "Handle Animal / Ride",
    "arcana": "Knowledge (arcana)",
    "athletics": "Climb / Jump / Swim",
    "deception": "Bluff",
    "history": "Knowledge (history)",
    "insight": "Sense Motive",
    "intimidation": "Intimidate",
    "investigation": "Search / Gather Information",
    "medicine": "Heal",
    "nature": "Knowledge (nature) / Survival",
    "perception": "Spot / Listen / Search",
    "performance": "Perform",
    "persuasion": "Diplomacy",
    "religion": "Knowledge (religion)",
    "sleight of hand": "Sleight of Hand",
    "stealth": "Hide / Move Silently",
    "survival": "Survival",
}
FIELDS = set(
    "fighter_first_selections feat_selections proficiencies warblade_features stunned_dex_loss cp_ledger per_swing_power_cap slow_fall_ft reference_pins audit_feats free_hand training warblade_preparation passive_feats grapple survival_pool lethal_triggers fatigue_attack_ladder effect_immunities displacement_protections attribute_adjustments dex_denial_loss natural_limits forms initial_form contests save_context name system source status scope class attributes skills skill_ranks classes mastery bab level cp hp max_hp ac dr defense dodge repeat initiative saves features omitted pools abilities policy reviewed notes touch sr reactions prepared_limit traits native_hp native_skills native_attributes equipment inventory library parameters resistance progression source_dc class_level hd max_dex armor_bonus armor_check_penalty armor_category armor_proficiency armor_nonproficiency equipped_armour spell_level stat_mod proficiency legacy_saves edition_data loadout thac0 descending_ac ac_base speed combat_reflexes enhanced_parry parry_skill senses type characteristics armour alignment noncombat dr_bypass wfb_profile vulnerable regeneration_bypass deathblow".split()
) | {"basic_move", "unnatural_toughness", "daemonic_toughness", "half_damage", "enclosed_armour", "power_field_parry",
                     "unnatural_multipliers", "damage_scale", "critical_damage",
                     "fear", "battle_brother", "warp_instability", "stuff_of_nightmares", "bestial", "daemonic_presence", "mob_rule", "crawler", "fate", "toxic_retaliation", "hover_ceiling", "tyranid", "synapse", "instinct", "power_through_pain", "non_living", "blood_for_the_blood_god", "incorporeal", "warp_creature"}


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate field " + k)
        out[k] = v
    return out


def decode(text):
    return json.loads(text, object_pairs_hook=unique)


def integer(x, low=-100000, high=100000):
    if type(x) is not int or not low <= x <= high:
        raise ValueError(f"expected integer {low}..{high}, got {x!r}")
    return x


def band(table, n):
    integer(n)
    return next((v for k, v in reversed(table) if n >= k), None)


def inverse(table, n, upper=None):
    for i, (k, v) in enumerate(table):
        if v == n:
            return [k, table[i + 1][0] - 1 if i + 1 < len(table) else upper]
    return None


def text_fields(text):
    """Conservative import. Preserve every unmatched line for review."""
    out = {"unparsed": []}
    aliases = {
        "hit points": "hp",
        "armor class": "ac",
        "base attack bonus": "bab",
        "initiative bonus": "initiative",
        "parry": "defense",
        "system id": "system",
        "character": "name",
        "character name": "name",
        "total points": "cp",
    }
    costs = False
    attr_header = None

    def record(key, value):
        root, _, sub = key.partition(".")
        dest = out.setdefault(root, {}) if sub else out
        if dest.get(sub or root, value) != value:
            raise ValueError("conflicting " + key + " (select one dated section)")
        dest[sub or root] = value

    for raw in text.splitlines():
        line = raw.strip(" |#*\t").replace("**", "").replace("−", "-")
        if not line or not line.strip("-| :"):
            continue
        if re.fullmatch(r"(?:[A-Za-z]{2,4} [+-]?\d+[,; ]*){2,}", line):
            pairs = re.findall(r"([A-Za-z]{2,4}) ([+-]?\d+)", line)
            if all(
                k.lower() in "str dex con int wis cha st dx iq ht will per".split()
                for k, _ in pairs
            ):
                for k, v in pairs:
                    record("attributes." + k.lower(), int(v))
                continue
        inventory = re.fullmatch(
            r"(?:feats|class features|features|advantages|maneuvers|manoeuvres)\s*[:|]\s*(.+)",
            line,
            re.I,
        )
        if inventory and re.search(r"[A-Za-z]", inventory[1]):
            text = inventory[1].strip()
            labels = decode(text) if text.startswith("[") else re.split(r"[,;](?![^()]*\))", text)
            if not isinstance(labels, list) or not all(
                isinstance(x, str) and x.strip() for x in labels
            ):
                raise ValueError("invalid feature list")
            out.setdefault("features", []).extend(x.strip() for x in labels)
            continue
        cells = [x.strip().lower() for x in line.split("|")]
        if len(cells) > 1 and cells[-1] in ("cp", "points", "cost", "cost (cp)"):
            costs = True
        elif len(cells) == 1 or cells[0] in (
            "ability",
            "str",
            "fighter bonus level",
            "warblade level",
            "choice",
        ):
            costs = False
        if costs:
            out["unparsed"].append(raw)
            continue
        if cells == ["str", "dex", "con", "int", "wis", "cha"]:
            attr_header = cells
            continue
        if attr_header and len(cells) == 6 and all(re.match(r"\d+", x) for x in cells):
            for k, v in zip(attr_header, cells):
                record("attributes." + k, int(re.match(r"\d+", v)[0]))
            attr_header = None
            continue
        long = {
            "strength": "str",
            "dexterity": "dex",
            "constitution": "con",
            "intelligence": "int",
            "wisdom": "wis",
            "charisma": "cha",
        }
        if cells[0] in long and len(cells) == 3 and cells[-1].isdigit():
            record("attributes." + long[cells[0]], int(cells[-1]))
            out["unparsed"].append(raw)
            continue
        found = False
        for key, pattern in [
            ("max_hp", r"^HP maximum\s*\|\s*(\d+)"),
            ("hp", r"^HP\s+(\d+)\b"),
            ("ac", r"^AC(?:\s*\|)?\s+(\d+)"),
            ("touch", r"\btouch (\d+)"),
            ("bab", r"^BAB\s+([+]?[0-9]+)"),
            ("initiative", r"\bInitiative ([+-]\d+)"),
            ("initiative", r"^Initiative / BAB / grapple\s*\|\s*([+-]\d+)"),
            ("bab", r"^Initiative / BAB / grapple\s*\|\s*[+-]\d+ / ([+-]\d+)"),
            ("sr", r"\bSR (\d+)\b"),
            ("dr", r"\bDR (\d+)/—"),
            ("saves.fort", r"\bFort(?:itude)? ([+-]\d+)"),
            ("saves.ref", r"\bRef(?:lex)? ([+-]\d+)"),
            ("saves.will", r"\bWill ([+-]\d+)"),
        ]:
            m = re.search(pattern, line)
            if m:
                record(key, int(m[1]))
                found = True
        if found:
            out["unparsed"].append(raw)
            continue
        match = re.fullmatch(r"([\w .-]+?)\s*(?:[:=|]|\s+(?=[+-]?\d+$))\s*(.+)", line)
        if not match:
            out["unparsed"].append(raw)
            continue
        key, val = match.groups()
        if key.lower().startswith("skill_ranks."):
            key = "skill_ranks." + key.split(".", 1)[1].strip()
        else:
            key = aliases.get(key.lower(), key.lower().replace(" ", "_"))
        if key in "str dex con int wis cha st dx iq ht will per".split():
            key = "attributes." + key
        if key in ("fort", "ref"):
            key = "saves." + key
        root, _, sub = key.partition(".")
        if root not in FIELDS:
            out["unparsed"].append(raw)
            continue
        try:
            value = decode(val)
        except ValueError:
            value = int(val) if re.fullmatch(r"[+-]?\d+", val) else val
        if (
            not sub
            and root
            in ("native_skills", "attributes", "skills", "skill_ranks", "classes", "abilities", "saves", "pools")
            and not isinstance(value, dict)
        ):
            out["unparsed"].append(raw)
            continue
        if key == "system" and value == 35:
            value = "35"
        record(key, value)
    return out


def read(path):
    path = Path(path)
    raw = path.read_bytes()
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > 16000000:
                raise ValueError("DOCX too large")
            root = ET.fromstring(z.read("word/document.xml"))
        lines = []
        for node in root.find("{*}body"):
            if node.tag.endswith("}tbl"):
                for row in node.findall("{*}tr"):
                    lines.append("|".join("".join(c.itertext()) for c in row.findall("{*}tc")))
            else:
                lines.append("".join(node.itertext()))
        obj = text_fields("\n".join(lines))
    else:
        text = raw.decode("utf-8-sig")
        if path.suffix.lower() == ".json" and text.lstrip().startswith("["):
            steps = decode(text)
            if not steps or not all(isinstance(step, dict) and set(step) in (
                {"level", "learn"}, {"level", "learn", "replace"}
            ) for step in steps):
                raise ValueError("expected a sheet object or Warblade acquisition ledger")
            obj = {"training": steps}
        else:
            obj = decode(text) if text.lstrip().startswith("{") else text_fields(text)
    if not isinstance(obj, dict):
        raise ValueError("expected a sheet object")
    return obj, dict(file=path.name, sha256=hashlib.sha256(raw).hexdigest())


def combine(inputs, overlay=None):
    out = {}
    history = []
    conflicts = set()

    def merge(dst, src, prefix, override):
        for k, v in src.items():
            path = prefix + k
            if path in ("features", "omitted"):
                if not isinstance(v, list):
                    raise ValueError(path + " must be a list")
                dst[k] = list(dict.fromkeys(dst.get(k, []) + v))
                continue
            if k == "unparsed":
                dst.setdefault(k, []).extend(v)
                continue
            if isinstance(v, dict) and isinstance(dst.get(k, {}), dict):
                merge(dst.setdefault(k, {}), v, path + ".", override)
                continue
            if k in dst and dst[k] != v:
                history.append(dict(field=path, old=dst[k], new=v, override=override))
                if not override:
                    conflicts.add(path)
                    continue
            dst[k] = copy.deepcopy(v)
            if override:
                conflicts.discard(path)

    for src in inputs:
        merge(out, src, "", False)
    if overlay:
        merge(out, overlay, "", True)
    return out, history, sorted(conflicts)


def skill_ranks(card):
    """Explicit purchased ranks only. Never infer ranks from a skill check total."""
    values = card.get("skill_ranks", {})
    if not isinstance(values, dict) or (values and card.get("system") not in ("35", "hybrid")):
        raise ValueError("skill_ranks requires a 3.5 or hybrid mapping")
    result = {}
    for name, value in values.items():
        if not isinstance(name, str) or not name.strip() or name.strip().casefold() in result:
            raise ValueError("empty or duplicate skill rank name")
        if type(value) not in (int, float) or value < 0 or (isinstance(value, float) and value % 0.5):
            raise ValueError("skill ranks must be nonnegative whole or half ranks")
        result[name.strip().casefold()] = value
    return result


def compile_sheet(source, overlay=None, *, catalog=None):
    if not isinstance(source, list):
        source = [source]
    parts = [edition_import.normalize(x) for x in source]
    systems = {p.get("system") for p in parts}
    if len(systems - {"35", "gurps4", "hybrid", None}) and len(systems - {None}) > 1:
        raise ValueError("translate each foreign edition separately before merging")
    if "gurps4" in systems and (
        systems.intersection({"35", "hybrid"}) or (overlay or {}).get("system") == "hybrid"
    ):
        for part in parts:
            if part.get("system") == "gurps4":
                for key in ("hp", "skills", "attributes"):
                    if key in part:
                        part["native_" + key] = part.pop(key)
                if "max_hp" in part:
                    part.setdefault("notes", []).append("Native max HP " + str(part.pop("max_hp")))
            if part.get("system") in ("35", "gurps4", "hybrid"):
                part["system"] = "hybrid"
    overlay = edition_import.normalize(edition_import.apply_recipe(overlay or {}, source))
    if overlay.get("system") in ("35", "hybrid") and systems - {"35", "gurps4", "hybrid", None}:
        raise ValueError("keep foreign system tag and supply target values separately")
    card, changes, conflicts = combine(parts, overlay)
    errors = ["conflicting " + x for x in conflicts]
    unread_alignment = None
    if "alignment" in card:
        # The sheet's own alignment field, read into the engine's names. One
        # that names no single alignment ("any alignment") leaves none: the
        # card is then neutral on both axes (abilities.ALIGNMENTS).
        alignment = card_alignment(card["alignment"])
        if alignment is None:
            unread_alignment = card.pop("alignment")
        else:
            card["alignment"] = alignment
    try:
        skill_ranks(card)
    except ValueError as exc:
        errors.append(str(exc))
    notes = []
    derived = {}
    suggest = {}
    ranges = {}
    system = card.get("system")
    notes.extend(edition_import.edition_notes(system, card))
    if unread_alignment is not None:
        notes.append(f"alignment {unread_alignment!r} names no single alignment")
    if system not in SYSTEMS:
        errors.append("declare system from " + ", ".join(SYSTEMS))
    if not isinstance(card.get("name"), str) or not card.get("name", "").strip():
        errors.append("missing name")
    unknown = set(card) - FIELDS - {"unparsed"}
    errors.extend("unrecognized field " + k for k in sorted(unknown))
    attrs = {**card.get("native_attributes", {}), **card.get("attributes", {})}
    native = system in ("35", "hybrid")
    # Foreign edition numbers stay source evidence until explicitly mapped.
    if system == "gurps4":
        for key in ("hp", "skills", "attributes"):
            if key in source[0]:
                card.setdefault("native_" + key, source[0][key])
        if "basic_move" in card:
            integer(card["basic_move"], 0)
    if (
        "gurps4" in systems
        and not systems.intersection({"35", "hybrid"})
        and overlay.get("system") == "35"
    ):
        errors.append("retain the gurps4 tag for a standalone native source")
    if not native:
        # Do not merge foreign and target saves or class levels field by field.
        for key in ("saves", "classes"):
            if key in overlay:
                card[key] = copy.deepcopy(overlay[key])
        for (
            key
        ) in "hp max_hp ac dr defense dodge initiative bab saves classes level repeat mastery touch sr".split():
            if key not in (overlay or {}) and key in card:
                suggest["source." + key] = card.pop(key)
        notes.append(
            "Foreign totals require an explicit fused overlay. Source HP is preserved separately."
        )
    if system in ("5e", "5e24"):
        suggest["skill_destinations"] = {
            k: FIVE.get(k.lower(), "review") for k in card.get("skills", {})
        }
        suggest["save_destinations"] = {
            "con": "Fort",
            "dex": "Ref",
            "wis/int/cha": "Will",
            "str": "by function",
        }
        notes.append(
            "Rebuild proficiency, class DCs, saves and ranks. Do not add proficiency to BAB."
        )
    if system in ("adnd1", "adnd2", "basic") and "ac_base" in card:
        if "descending_ac" in card:
            suggest["ascending_ac"] = card["ac_base"] - card["descending_ac"]
        if "thac0" in card:
            suggest["ascending_total"] = card["ac_base"] - card["thac0"]
        notes.append(
            "Equivalent roll thresholds only. The total cannot determine base progression."
        )
    if system in ("pf1", "pf2", "3e", "4e"):
        notes.append(
            "Review edition-specific progression, action costs, saves, skills and named powers before adoption."
        )
    if system in ("5e", "5e24") and "proficiency" in card:
        suggest["source.proficiency"] = card.pop("proficiency")
    prestige = {}
    if card.get("classes"):
        classes = card["classes"]
        level = sum(integer(x, 1) for x in classes.values())
        if "level" in card and card["level"] != level:
            errors.append("class levels disagree with level")
        card.setdefault("level", level)
        # A class that is not a base class may be a converted prestige class:
        # it adds quarters by its base attack kind like a base class with that
        # progression, and its levels are high for each good save.
        for k in classes:
            if k not in RATE:
                rule = prestige_class(k)
                if rule is not None:
                    prestige[k] = rule
        too_many = [k for k, r in prestige.items() if integer(classes[k], 1) > r["levels"]]
        for k in too_many:
            errors.append(f"{k} has {prestige[k]['levels']} levels; the sheet gives {classes[k]}")
        rate = dict(RATE, **{k: KIND_QUARTERS[r["bab"]] for k, r in prestige.items()})
        if too_many:
            prestige = {}
        elif set(classes) <= rate.keys() and level <= 20:
            q = sum(rate[k] * n for k, n in classes.items())
            tier = card.get("mastery", "established")
            if tier not in FLOOR:
                raise ValueError("unknown mastery")
            derived["class_quarters"] = q
            derived["bab"] = max(q // 4, level * FLOOR[tier] // 100)
            if "bab" in card and card["bab"] != derived["bab"]:
                notes.append("Explicit BAB overrides calculated progression")
            card.setdefault("bab", derived["bab"])
        else:
            notes.append("Unknown class or epic progression needs explicit BAB")
    if native and "classes" in card:
        # Fractional progression. A good base contributes its initial +2 once per save.
        good = {
            "fighter": "f",
            "warblade": "f",
            "monk": "frw",
            "rogue": "r",
            "warlock": "w",
            "wizard": "w",
            "barbarian": "f",
            "paladin": "f",
            "ranger": "fr",
            "cleric": "fw",
            "druid": "fw",
            "bard": "rw",
            "sorcerer": "w",
        }
        good.update({k: "".join(ch for ch, s in (("f", "fort"), ("r", "ref"), ("w", "will"))
                                if r[s] == "good") for k, r in prestige.items()})
        if set(card["classes"]) <= good.keys() and card["level"] <= 20:
            derived["base_saves"] = {}
            for key, ch in [("fort", "f"), ("ref", "r"), ("will", "w")]:
                high = sum(n for k, n in card["classes"].items() if ch in good[k])
                derived["base_saves"][key] = (2 if high else 0) + (
                    high * 3 + (card["level"] - high) * 2
                ) // 6
            if prestige:
                # The fight reads card saves as totals. A sheet with a prestige
                # class takes base save plus ability modifier for any save it
                # leaves out.
                mods = {k: (v - 10) // 2 for k, v in attrs.items()
                        if k in ("con", "dex", "wis") and type(v) is int}
                totals = {k: v + mods.get(a, 0) for (k, v), a
                          in zip(derived["base_saves"].items(), ("con", "dex", "wis"))}
                saves = card.setdefault("saves", {})
                if isinstance(saves, dict):
                    if any(saves.get(k, v) != v for k, v in totals.items()):
                        notes.append("Explicit saves override calculated progression")
                    for k, v in totals.items():
                        saves.setdefault(k, v)
    if system in ("5e", "5e24") and "stat_mod" in card:
        for key in ("spell_level", "hd", "class_level"):
            if key in card:
                suggest[key + "_dc"] = (
                    10 + card["stat_mod"] + card[key] // (1 if key == "spell_level" else 2)
                )
    if system == "pf1":
        suggest["skill_destinations"] = {
            k: {
                "perception": "Spot / Listen / Search",
                "stealth": "Hide / Move Silently",
                "linguistics": "Decipher Script / language review",
                "acrobatics": "Balance / Jump / Tumble",
                "diplomacy": "Diplomacy / Gather Information",
            }.get(k.lower(), "check equivalent")
            for k in card.get("skills", {})
        }
    if system in ("pf2", "4e"):
        notes.append(
            "Rebuild level-based totals and timed actions. Preserve source defenses separately."
        )
    if native and "dex" in attrs and "initiative" not in card:
        suggest["unmodified_initiative"] = (attrs["dex"] - 10) // 2
    if "cp_ledger" in card:
        ledger = card["cp_ledger"]
        try:
            if not isinstance(ledger, dict) or not ledger:
                raise ValueError("expected nonempty categories")
            totals = {}
            for group, entries in ledger.items():
                if (
                    not group.strip()
                    or not isinstance(entries, dict)
                    or not entries
                    or any(not k.strip() for k in entries)
                ):
                    raise ValueError("expected named entries")
                totals[group] = sum(integer(n) for n in entries.values())
            total = sum(totals.values())
            derived["cp_ledger"] = dict(categories=totals, total=total)
            if "cp" not in card:
                card["cp"] = total
            elif integer(card["cp"]) != total:
                errors.append(f"CP ledger totals {total}, sheet declares {card['cp']}")
        except ValueError as exc:
            errors.append("invalid CP ledger " + str(exc))
    if "cp" in card:
        derived["tier_by_points"] = band(
            [(0, 6), (100, 5), (150, 4), (250, 3), (400, 2), (600, 1), (1000, 0)], card["cp"]
        )
    if "level" in card:
        derived["tier_by_level"] = band(
            [(1, 5), (5, 4), (9, 3), (13, 2), (17, 1), (21, 0)], card["level"]
        )
    for k, g in ABILITY.items():
        if k in attrs and g not in attrs:
            suggest[g] = "18+" if attrs[k] >= 26 else band(ATTR, attrs[k])
        if g in attrs and k not in attrs:
            ranges[k] = inverse(ATTR, min(18, attrs[g]))
    if native:
        derived["ability_modifiers"] = {
            k: (v - 10) // 2
            for k, v in attrs.items()
            if k in ("str", "dex", "con", "int", "wis", "cha")
        }
        suggest["native_skills"] = {
            k: ("19+" if n >= 33 else band(SKILL, n)) for k, n in card.get("skills", {}).items()
        }
        suggest["resistance_bands"] = {k: band(SAVE, n) for k, n in card.get("saves", {}).items()}
    if system == "gurps4":
        ranges["d20_skill_totals"] = {
            k: inverse(SKILL, min(n, 19)) for k, n in card.get("skills", {}).items()
        }
    if "native_skills" in card:
        ranges["native_skill_totals"] = {
            k: inverse(SKILL, min(n, 19)) for k, n in card["native_skills"].items()
        }
    if "parry_skill" in card:
        ranges["martial_bab_reference_only"] = inverse(MARTIAL, card["parry_skill"], 20)
    if "bab" in card and type(card["bab"]) is int and 0 <= card["bab"] <= 20:
        derived["ordinary_iteratives"] = list(range(card["bab"], 0, -5)) or [0]
    if "bab" in card and card["bab"] <= 20:
        suggest["native_martial_skill"] = band(MARTIAL, card["bab"])
    reflex = integer(card.get("combat_reflexes", 0), 0, 1)
    declared_dodge = "dodge" in card
    if "speed" in card or {"dx", "ht"} <= attrs.keys():
        speed = card["speed"] if "speed" in card else (attrs["dx"] + attrs["ht"]) / 4
        derived["unencumbered_dodge"] = int(speed) + 3 + reflex
        card.setdefault("dodge", derived["unencumbered_dodge"])
    if "parry_skill" in card:
        derived["defense"] = (
            integer(card["parry_skill"]) // 2 + 3 + reflex + integer(card.get("enhanced_parry", 0))
        )
        card.setdefault("defense", derived["defense"])
    if card.get("level", 0) > 20:
        notes.append("Epic progression needs explicit totals and slot counts")
    if "defense" in card and "defense" in derived and card["defense"] != derived["defense"]:
        notes.append("Explicit active defense overrides derived native value")
    # Hybrid Dodge basis. A missing rating stays missing: it is never read as
    # zero. The resolver asks for it only when Dodge is the defense needed.
    if declared_dodge:
        derived["dodge_basis"] = "sheet"
    elif "dodge" in card:
        derived["dodge_basis"] = "native derivation"
    else:
        derived["dodge_basis"] = "unresolved"
        notes.append(
            "Hybrid Dodge unresolved: supply a sourced value, native inputs (speed or DX and HT) "
            "or a labelled fixture override where Dodge is needed"
        )
    if "senses" in card:
        try:
            sensing.validate_senses(card["senses"])
        except ValueError as exc:
            errors.append(str(exc))
    if "defense" not in card and "dodge" in card:
        card["defense"] = card["dodge"]
    if "hp" in card:
        card.setdefault("max_hp", card["hp"])
    for k in "hp max_hp ac dr defense initiative bab".split():
        if k not in card:
            errors.append("missing fused " + k)
        else:
            integer(card[k])
    if not 0 < card.get("hp", 1) <= card.get("max_hp", 1):
        errors.append("invalid current/max HP")
    if card.get("dr", 0) < 0:
        errors.append("negative DR")
    for k in ("features", "omitted", "unparsed"):
        if not isinstance(card.get(k, []), list):
            raise ValueError(k + " must be a list")
    excluded = set(card.get("omitted", []))
    if excluded and not card.get("scope"):
        errors.append("explicit exclusions require a named scope")
    if not native and not overlay:
        errors.append("supply a reviewed fused overlay for this edition")
    if card.get("unparsed") and not card.get("reviewed"):
        errors.append("review unparsed source lines")
    if card.get("unparsed") and not card.get("scope"):
        errors.append("name the scope when importing unparsed text")
    if "level" in card and card["level"] > 20 and "bab" not in overlay:
        notes.append("Verify epic progression against the dated card")
    if card.get("unparsed"):
        notes.append("Unparsed content retained in card.unparsed")
    if card.get("reviewed") is not True:
        errors.append("sheet coverage has not been reviewed")
    return dict(
        version=1,
        card=card,
        derived=derived,
        suggestions=suggest,
        inverse_ranges=ranges,
        changes=changes,
        notes=notes,
        errors=errors,
        sources=copy.deepcopy(source),
        **(
            {
                "source_evidence": [
                    catalog.evidence(part.get("system") or "unknown", name)
                    for part in parts
                    for name in dict.fromkeys(
                        [*part.get("features", []), *part.get("abilities", {})]
                    )
                    if isinstance(name, str)
                ]
            }
            if catalog is not None
            else {}
        ),
    )
