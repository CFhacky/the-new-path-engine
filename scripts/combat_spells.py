"""Batch adapters for pinned SRD instant spells using the shared resolver."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path

if __package__:
    from . import field_spells, summon_receipt
else:
    import field_spells
    import summon_receipt


CURES = {
    "Cure Minor Wounds": (0, 0),
    "Cure Light Wounds": (1, 5),
    "Cure Moderate Wounds": (2, 10),
    "Cure Serious Wounds": (3, 15),
    "Cure Critical Wounds": (4, 20),
}
RAYS = {
    "Acid Splash": ("acid", 3, None, False),
    "Ray of Frost": ("cold", 3, None, True),
    "Polar Ray": ("cold", 6, 25, True),
}
VOLLEYS = {"Magic Missile"}
CONES = {
    "Burning Hands": ("fire", 4, 5, 15),
    "Cone of Cold": ("cold", 6, 15, 60),
}
# Summoning spells and their listed level (Sor/Wiz, Drd). From II on each
# "functions like" the first of its series (SRD text), so its casting time,
# duration, range and components are the first spell's: BASES.
NUMERALS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")
SUMMONS = {f"{series} {numeral}": level
           for series in ("Summon Monster", "Summon Nature's Ally")
           for level, numeral in enumerate(NUMERALS, 1)}
BASES = {name: name.rsplit(" ", 1)[0] + " I" for name in SUMMONS if not name.endswith(" I")}
SUPPORTED = CURES.keys() | RAYS.keys() | VOLLEYS | CONES.keys() | SUMMONS.keys()
DISMISSALS = {"Dismiss " + name: name for name in SUMMONS}


@lru_cache(maxsize=1)
def pins():
    return json.loads(Path(__file__).with_name("combat_spell_pins.json").read_text(encoding="utf8"))


def evidence(name):
    row = field_spells.records()[name.casefold()]
    digest = hashlib.sha256(row["text"].encode()).hexdigest()
    if row["name"] != name or row["source"] != "SRD 3.5" or pins().get(name) != digest:
        raise ValueError(f"changed combat spell source for {name}")
    return digest


def base_text(name):
    """The SRD text a summoning spell's header lines come from: its own, or,
    for a spell that "functions like" the first of its series, that one's."""
    base = BASES.get(name, name)
    if base != name:
        evidence(base)
        text = field_spells.records()[name.casefold()]["text"]
        if "functions like " + base.casefold() not in text.casefold():
            raise ValueError(f"{name} no longer functions like {base}")
    return field_spells.records()[base.casefold()]["text"]


def compile_spell(name, level, *, spell_level, concentration, cost, attack=None, dc=None,
                  count=None, caster_class=None):
    """Require explicit cast parameters and payment. Never infer spell ownership.

    ``count`` picks a summoning spell's lower-level option by its dice
    ("1d3" or "1d4+1"), which the spell's own SRD text must offer."""
    digest = evidence(name)
    if name in CURES:
        evidence("Cure Light Wounds")
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if type(spell_level) is not int or not 0 <= spell_level <= 9:
        raise ValueError("invalid effective spell level")
    if type(concentration) is not int:
        raise ValueError("explicit Concentration bonus required")
    if (
        not isinstance(cost, dict)
        or not cost
        or any(type(n) is not int or n < 1 for n in cost.values())
    ):
        raise ValueError("explicit positive casting cost required")
    if dc is not None and name not in CONES:
        raise ValueError("this spell does not accept a save DC")
    if count is not None and name not in BASES:
        raise ValueError("this spell has no lower-level summoning option")
    rule = dict(
        time="main",
        manual=True,
        verbal=True,
        cost=cost.copy(),
        provokes="cast a spell (1 action casting time)",
    )
    if name in CURES:
        if attack is not None:
            raise ValueError("self cure does not use an attack bonus")
        dice, cap = CURES[name]
        value = 1 if not dice else f"{dice}d8+{min(level, cap)}"
        effect = dict(op="heal", value=value)
        rule["living_self"] = True
        scope = "willing living caster only"
    elif name in CONES:
        if attack is not None or type(dc) is not int or dc < 0:
            raise ValueError("damage cone requires an explicit Reflex DC and no attack bonus")
        kind, sides, cap, reach = CONES[name]
        effect = dict(
            op="energy",
            value=f"{min(level, cap)}d{sides}",
            kind=kind,
            cone=reach,
            target="other",
            cl=level,
            sr=True,
            save="ref",
            dc=dc,
            half=True,
        )
        rule["needs_sight"] = True
        scope = "visible aim anchor with three-dimensional creature geometry"
    elif name in SUMMONS:
        if attack is not None:
            raise ValueError("a summoning spell does not use an attack bonus")
        if spell_level < SUMMONS[name]:
            raise ValueError("summoning spell below its listed level")
        import re

        text = base_text(name)
        if (re.search(r"^Casting Time: (.+)$", text, re.M)[1] != "1 round"
                or re.search(r"^Duration: (.+)$", text, re.M)[1] != "1 round/level (D)"):
            raise ValueError("unmapped casting time or duration for " + name)
        # Casting time 1 round is a full-round action that still provokes as
        # casting does. The creature appears at the start of the caster's next
        # turn, acts on that turn and lasts one round per caster level.
        effect = dict(op="summon", duration=level)
        rule["full_round"] = True
        scope = "one creature the encounter declares from the spell's list"
        if name in BASES:
            # "one creature from the Nth-level list, 1d3 creatures ... or
            # 1d4+1 creatures ...": each option is its own rule; ``count``
            # takes a lower-level one (SUMMON_COUNT).
            options = re.findall(r"\b(1d3|1d4\+1) (?:\w+-level )?creatures\b",
                                 field_spells.records()[name.casefold()]["text"])
            if count is None:
                scope = "one creature the encounter declares from the spell's own-level list"
            elif count in options:
                effect["count"] = count
                scope = (f"{count} creatures of one kind the encounter declares"
                         " from a lower-level list")
            else:
                raise ValueError(f"{name} offers no {count} option")
    elif name in VOLLEYS:
        if attack is not None:
            raise ValueError("Magic Missile does not use an attack bonus")
        effect = dict(
            op="energy",
            value="1d4+1",
            packets=min(5, 1 + (level - 1) // 2),
            max_range=100 + 10 * level,
            target="other",
            kind="force",
            cl=level,
            sr=True,
            condition="magic missile",
        )
        # SRD: the missile strikes unerringly unless the target has total
        # concealment, which an unseen, merely pinpointed creature has.
        rule["needs_sight"] = True
        scope = "all missiles to one visible enemy"
    else:
        if type(attack) is not int:
            raise ValueError("explicit ranged touch attack bonus required")
        kind, sides, cap, resistance = RAYS[name]
        dice = min(level, cap) if cap else 1
        effect = dict(
            op="profile",
            accuracy=attack,
            dice=f"{dice}d{sides}",
            damage_kind=kind,
            ranged=True,
            touch=True,
            fury=False,
            max_range=25 + 5 * (level // 2),
            shoot_into_melee=True,
        )
        if resistance:
            effect["ray_cl"] = level
        scope = "single enemy ranged touch"
    rule["effects"] = [effect]
    receipt = dict(
        name=name,
        level=level,
        rounds=0,
        source="scripts/spells_srd35.json",
        sha256=digest,
        activation="spell",
        spell_level=spell_level,
        concentration=concentration,
        scope=scope,
    )
    if caster_class is not None:
        text = field_spells.records()[name.casefold()]["text"]
        components_from = base_text(name)
        if name == "Cure Minor Wounds":
            components_from = field_spells.records()["cure light wounds"]["text"]
        receipt["armor_casting"] = field_spells.armour_casting(
            name, text, digest, caster_class, components_from)
    return rule, receipt


def compile_dismissal(name, level, *, rule):
    """Dismissing a "(D)" summoning (PH p.176): a standard action that does
    not provoke, by a caster within range of the spell's effect, with words of
    dismissal when the spell has a verbal component.

    ``rule`` is the sheet's label for the summoning ability it ends.
    """
    import re

    spell = DISMISSALS[name]
    digest = evidence(spell)
    text = base_text(spell)
    if type(level) is not int or level < 1:
        raise ValueError("invalid caster level")
    if not isinstance(rule, str) or not rule:
        raise ValueError("dismissal names the summoning rule it ends")
    if not re.search(r"^Duration: .*\(D\)$", text, re.M):
        raise ValueError(spell + " is not dismissible")
    if re.search(r"^Range: (.+)$", text, re.M)[1] != "Close (25 ft. + 5 ft./2 levels)":
        raise ValueError("unmapped range for " + spell)
    verbal = "V" in re.search(r"^Components: (.+)$", text, re.M)[1].replace(" ", "").split(",")
    effect = dict(op="dismiss", rule=rule, range=25 + 5 * (level // 2))
    out = dict(time="main", manual=True, effects=[effect])
    if verbal:
        out["verbal"] = True
    receipt = dict(
        name=name,
        level=level,
        rounds=0,
        source="scripts/spells_srd35.json; PH p.176 (D) Dismissible",
        sha256=digest,
        dismissible_sha256=summon_receipt.pins()["dismissible"],
        activation="dismissal",
        scope="ends the caster's active creature from the named summoning rule",
    )
    return out, receipt
