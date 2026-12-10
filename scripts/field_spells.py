"""Scoped SRD field and personal effects for roster encounters."""

import hashlib, json, re
from pathlib import Path
from functools import lru_cache

SUPPORTED = {
    "Invisibility",
    "Invisibility, Greater",
    "Darkness",
    "Silence",
    "Pass without Trace",
    "Faerie Fire",
    "Dancing Lights",
}

CASTING_CLASSES = {
    "bard": ("Brd", "bard"),
    "cleric": ("Clr", "divine"),
    "druid": ("Drd", "divine"),
    "paladin": ("Pal", "divine"),
    "ranger": ("Rgr", "divine"),
    "sorcerer": ("Sor", "arcane"),
    "wizard": ("Wiz", "arcane"),
}


@lru_cache(maxsize=1)
def records():
    return json.loads(Path(__file__).with_name("spells_srd35.json").read_text(encoding="utf8"))


def armour_casting(name, text, digest, caster_class, components_from=None):
    """Read components and validate the declared class against the SRD spell."""
    if not isinstance(caster_class, str) or caster_class not in CASTING_CLASSES:
        raise ValueError("unknown spellcasting class")
    abbreviation, tradition = CASTING_CLASSES[caster_class]
    levels = re.search(r"^Level: (.+)$", text, re.M)
    classes = set(re.split(r"[/, ]+", levels[1])) if levels else set()
    if abbreviation not in classes:
        raise ValueError(f"{name} is not listed for {caster_class}")
    components = re.search(r"^Components: (.+)$", components_from or text, re.M)
    if components is None:
        raise ValueError(f"unresolved components for {name}")
    return dict(tradition=tradition, somatic="S" in components[1].split(", "),
                source=f"SRD 3.5 {name}, {caster_class}, sha256 {digest}")


def compile_spell(name, level, *, cost=None, rounds=None, activation=None, spell_level=None,
                  caster_class=None, concentration=None):
    if type(level) != int or level < 1:
        raise ValueError("invalid caster level")
    if name not in SUPPORTED:
        raise ValueError("unmapped spell")
    if activation is not None:
        if activation not in ("spell", "spell_like"):
            raise ValueError("unsupported activation")
        if type(spell_level) is not int or spell_level < 0:
            raise ValueError("activation requires spell level")
    if caster_class is not None and (activation != "spell" or type(concentration) is not int):
        raise ValueError("a class-bound field spell needs spell activation and Concentration")
    row = records()[name.casefold()]
    text = row["text"]
    duration = re.search(r"^Duration: (.+)$", text, re.M)[1]
    if rounds is None:
        rates = {
            "1 round/level (D)": level,
            "1 min./level (D)": 10 * level,
            "10 min./level (D)": 100 * level,
            "1 hour/level (D)": 600 * level,
            "1 minute (D)": 10,
        }
        rounds = rates[duration]
    if type(rounds) != int or rounds < 1:
        raise ValueError("invalid duration")
    spec = dict(time="main", manual=True, cost=cost or {})
    if activation:
        spec["provokes"] = {
            "spell": "cast a spell (1 action casting time)",
            "spell_like": "use spell-like ability",
        }[activation]
    effect = dict(op="mod", stat="ac", value=0, group=name.casefold(), until="end", turns=rounds)
    field = None
    if name in ("Invisibility", "Invisibility, Greater"):
        effect.update(stat="invisible", value=1, until="start")
    elif name == "Faerie Fire":
        effect.update(target="other", sr=True, cl=level)
    elif name == "Pass without Trace":
        effect.update(stat="trackless", value=1)
    else:
        radius = {"Darkness": 20, "Silence": 20, "Dancing Lights": 20}[name]
        field = dict(
            half=[radius] * 3,
            rounds=rounds,
            radius=radius,
            tags={
                "Darkness": ["dark", "shadowy", "magical_darkness"],
                "Silence": ["silent"],
                "Dancing Lights": ["light"],
            }[name],
        )
        effect["turns"] = 1
    spec["effects"] = [effect]
    receipt = dict(
        name=name,
        level=level,
        rounds=rounds,
        source="scripts/spells_srd35.json",
        sha256=hashlib.sha256(text.encode()).hexdigest(),
    )
    if activation:
        receipt.update(activation=activation, spell_level=spell_level)
    if caster_class is not None:
        receipt["concentration"] = concentration
        receipt["armor_casting"] = armour_casting(name, text, receipt["sha256"], caster_class)
    return spec, field, receipt
