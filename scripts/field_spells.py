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


@lru_cache(maxsize=1)
def records():
    return json.loads(Path(__file__).with_name("spells_srd35.json").read_text(encoding="utf8"))


def compile_spell(name, level, *, cost=None, rounds=None, activation=None, spell_level=None):
    if type(level) != int or level < 1:
        raise ValueError("invalid caster level")
    if name not in SUPPORTED:
        raise ValueError("unmapped spell")
    if activation is not None:
        if activation not in ("spell", "spell_like"):
            raise ValueError("unsupported activation")
        if type(spell_level) is not int or spell_level < 0:
            raise ValueError("activation requires spell level")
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
                "Darkness": ["dark", "shadowy"],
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
    return spec, field, receipt
