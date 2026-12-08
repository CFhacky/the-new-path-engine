"""Read the one-paragraph NPC stat block (DMG, Draconomicon, Libris Mortis ...).

Adventure and sample-NPC entries print a creature as one run of
semicolon-separated fields:

    Munwithurix: Female young adult black dragon; CR 9; Large dragon (water);
    HD 16d12+48, hp 152; Init +0; Spd 60 ft., fly 150 ft. (poor); AC 24,
    touch 9, flat-footed 24; Base Atk +19; Grp +24; Atk +19 melee (2d6+4,
    bite); Full Atk +19 melee (2d6+4, bite), +17 melee (1d8+2, 2 claws);
    Space/Reach 10 ft./5 ft.; SA ...; SQ ...; AL CE; SV Fort +13, Ref +10,
    Will +11; Str 19, Dex 10, Con 17, Int 12, Wis 13, Cha 12.

``relabel`` rewrites the first such block in a row as a Monster Manual block
("Hit Dice: 16d12+48 (152 hp)", "Full Attack: Bite +19 melee (2d6+4) and 2
claws +17 melee (1d8+2)"), so the one stat-block parser reads every layout.
Attack entries are rewritten from "+17 melee (1d8+2, 2 claws)" (bonus first,
weapon last) to "2 claws +17 melee (1d8+2)". Nothing is inferred: a block
missing any of Hit Dice, hp, Init, Spd, AC, SV or the ability scores is not
rewritten.
"""

import re

from .statblock import _flat, split_top

KEYS = {
    "HD": "hd", "hp": "hp", "Init": "Initiative", "Spd": "Speed", "AC": "Armor Class",
    "Base Atk": "bab", "Grp": "grp", "Atk": "Attack", "Full Atk": "Full Attack",
    "Space/Reach": "Space/Reach", "Face/Reach": "Space/Reach", "SA": "Special Attacks",
    "SQ": "Special Qualities", "SV": "Saves", "AL": "al",
}


def _entry(text):
    """'+17 melee (1d8+2, 2 claws)' -> '2 claws +17 melee (1d8+2)'."""
    t = text.strip()
    m = re.match(r"^([+-]\d+(?:/[+-]\d+)*)\s+(melee|ranged)(\s+touch)?\s*\((.*)\)\s*$", t, re.S)
    if not m:
        return t
    inner = [p for _, p in split_top(m[4], (", ", None))]
    if len(inner) < 2:
        return t
    dmg, weapon = ", ".join(inner[:-1]), inner[-1]
    return f"{weapon} {m[1]} {m[2]}{m[3] or ''} ({dmg})"


def _attacks(text):
    parts = split_top(_flat(text), (", or ", " or ", ";", ", ", " and ", None))
    out = []
    for sep, part in parts:
        joint = {"or": " or ", ", or": " or ", ";": "; "}.get(sep, " and ")
        out.append(("" if not out else joint) + _entry(part))
    return "".join(out)


def relabel(text):
    """The first one-paragraph block rewritten as a labelled block, or None."""
    flat = _flat(text)
    m = re.search(r"\bHD\s+(\d+d\d+[^;,]*?)(?:,|;)\s*hp\s+(\d+)\s*;", flat)
    if not m:
        return None
    start = flat.rfind(".", 0, max(0, m.start() - 200))
    block = flat[m.start():]
    head = flat[max(0, start + 1):m.start()]
    cut = re.search(r"\bCha\s+(?:\d+|-|—)", block)
    if not cut:
        return None
    block = block[:cut.end()]
    fields = {}
    for _, part in split_top(block, (";", None)):
        part = part.strip()
        km = re.match(r"^(HD|hp|Init|Spd|AC|Base Atk|Grp|Atk|Full Atk|Space/Reach|Face/Reach|"
                      r"SA|SQ|AL|SV)\b\s*(.*)$", part, re.S)
        if km:
            fields.setdefault(KEYS[km[1]], km[2].strip())
        elif re.match(r"^Str\s+(?:\d+|-|—)", part):
            fields.setdefault("Abilities", part)
    hd_hp = re.match(r"^(\d+d\d+[^,]*?),\s*hp\s+(\d+)", m[1] + ", hp " + m[2])
    need = ("Initiative", "Speed", "Armor Class", "Saves", "Abilities")
    if not hd_hp or any(k not in fields for k in need):
        return None
    lines = [head.strip(), f"Hit Dice: {hd_hp[1].strip()} ({hd_hp[2]} hp)"]
    lines.append("Initiative: " + fields["Initiative"])
    lines.append("Speed: " + fields["Speed"])
    lines.append("Armor Class: " + fields["Armor Class"])
    if "bab" in fields:
        lines.append(f"Base Attack/Grapple: {fields['bab']}/{fields.get('grp', '+0')}")
    for k in ("Attack", "Full Attack"):
        if k in fields:
            lines.append(f"{k}: " + _attacks(fields[k]))
    for k in ("Space/Reach", "Special Attacks", "Special Qualities", "Saves", "Abilities"):
        if k in fields:
            lines.append(f"{k}: " + fields[k])
    tail = re.split(r"\bCha\s+(?:\d+|-|—)[.,]?", text, maxsplit=1)
    return "\n".join(lines) + "\n\n" + (tail[1] if len(tail) > 1 else "")
