"""5e-format stat blocks printed in a 3.5-labelled third-party book.

"Monsters of the Planes (3pp)" prints 5e blocks ("Armor Class 16", "Hit
Points 44 (8d8+8)", "Bite. Melee Weapon Attack: +5 to hit, reach 5 ft., one
target. Hit: 7 (1d8+3) piercing damage."). They are converted with the same
idioms as the 5e SRD import (scripts/importers/dnd5e.py, see its docstring):
3.5 BAB from the Hit Dice at the type's progression (dnd5e.TYPE_BAB); attack
accuracy is that BAB plus the ability modifier 5e used (the printed bonus
minus the proficiency bonus of the printed Challenge); saves are 3.5 good
(a listed 5e saving throw) or poor plus the modifier; touch AC is 10 + Dex,
initiative Dex; lightning is electricity, thunder sonic; necrotic, radiant,
poison and psychic riders keep their 5e names; damage immunity to an energy
type is "immune"; resistance and vulnerability to a typed kind are
"halve.<kind>" / "vulnerable.<kind>" modifiers (dnd5e.damage_responses). The Multiattack sentence is read only in its fixed forms
("makes two claw attacks", "one with its bite and two with its claws",
"attacks twice with its slam"); a choice ("or") is left out.
"""

from collections import Counter
import re

from .statblock import Unsupported, alignments

NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
       "seven": 7, "eight": 8, "twice": 2, "thrice": 3}
KIND = {"acid": "acid", "cold": "cold", "fire": "fire", "force": "force",
        "lightning": "electricity", "thunder": "sonic", "necrotic": "necrotic",
        "radiant": "radiant", "poison": "poison", "psychic": "psychic"}
PROFILE_KINDS = {"acid", "cold", "electricity", "fire", "force", "sonic", "necrotic", "radiant", "poison",
                 "psychic"}
PHYSICAL = {"bludgeoning", "piercing", "slashing"}
TYPES = ("aberration", "beast", "celestial", "construct", "dragon", "elemental", "fey",
         "fiend", "giant", "humanoid", "monstrosity", "ooze", "plant", "undead")
ACTION = re.compile(
    r"(?m)^(?P<name>[A-Z][A-Za-z' ()-]{1,40}?)\. (?P<kind>Melee|Ranged|Melee or Ranged) "
    r"(?P<what>Weapon|Spell) Attack: \+(?P<bonus>\d+) to hit,(?P<head>.*?)Hit: "
    r"(?P<hit>.*?)(?=\n[A-Z][A-Za-z' ()-]{1,40}\. |\Z)", re.S)
HITPART = re.compile(r"\d+ \((?P<n>[1-9]\d?)d(?P<s>\d+)(?:\s*(?P<sign>[+-])\s*(?P<b>\d+))?\)"
                     r" (?P<type>[a-z]+) damage")


def mod(score):
    return (int(score) - 10) // 2


def proficiency(cr):
    if cr < 5:
        return 2
    return 2 + (int(cr) - 1) // 4


def flat(text):
    return " ".join(re.sub(r"(\w)-\n(\w)", r"\1\2", text).split())


def body(text):
    """The first creature's block: up to the next block's Armor Class."""
    first = text.find("Armor Class")
    nxt = text.find("Armor Class", first + 10)
    return text[: nxt if nxt > 0 else len(text)]


def parse(text, name, dnd5e):
    t = body(text)
    head = re.search(r"\b(tiny|small|medium|large|huge|gargantuan)\s+(?:swarm of \w+ )?([a-z]+)",
                     t[:300], re.I)
    if not head:
        raise Unsupported("source: 5e block without a size and type line")
    kind = head[2].lower()
    ac = re.search(r"Armor Class (\d+)", t)
    hp = re.search(r"Hit Points (\d+) \((\d+)d(\d+)", t)
    cr = re.search(r"Challenge (\d+)(?:/(\d+))?", t)
    if not (ac and hp and cr):
        raise Unsupported("source: 5e block lacks AC, hit points or challenge")
    scores = re.findall(r"(\d+) \(([+-]\d+)\)", t[t.find("CHA"):] if "CHA" in t else "")
    if len(scores) < 6:
        raise Unsupported("source: 5e ability scores not in block form")
    attrs = dict(zip(("str", "dex", "con", "int", "wis", "cha"),
                     (int(s) for s, _ in scores[:6])))
    hd, hp_total = int(hp[2]), int(hp[1])
    num, den = dnd5e.TYPE_BAB.get(kind, (3, 4))
    bab = hd * num // den
    rating = int(cr[1]) / int(cr[2]) if cr[2] else int(cr[1])
    prof = proficiency(rating)
    saves_line = re.search(r"Saving Throws ([^\n]*)", t)
    proficient = {s.lower() for s in re.findall(r"\b(Con|Dex|Wis)\b",
                                                 saves_line[1] if saves_line else "")}
    saves = {}
    for save, ability in (("fort", "con"), ("ref", "dex"), ("will", "wis")):
        base = 2 + hd // 2 if ability in proficient else hd // 3
        saves[save] = base + mod(attrs[ability])
    omitted, gaps = [], Counter()
    resistance = {}
    imm = re.search(r"Damage Immunities ([^\n]*)", t)
    for word in re.findall(r"[a-z]+", (imm[1] if imm else "").split(";")[0].lower()):
        if KIND.get(word) in PROFILE_KINDS:
            resistance[KIND[word]] = "immune"
    listed = {}
    for label in ("Damage Resistances", "Damage Vulnerabilities"):
        # A plain list of typed kinds ("cold, fire") is one entry per kind;
        # any other segment ("bludgeoning ... from nonmagical attacks") is
        # one entry the response rule leaves omitted.
        m = re.search(label + r" ([^\n]*)", t)
        listed[label] = []
        for seg in (m[1].split(";") if m else ()):
            words = [w for w in re.findall(r"[a-z]+", seg.lower()) if w != "and"]
            if words and all(KIND.get(w) in PROFILE_KINDS for w in words):
                listed[label] += words
            elif seg.strip():
                listed[label].append(seg.strip()[:50])
    responses = dnd5e.damage_responses(listed["Damage Resistances"],
                                       listed["Damage Vulnerabilities"], gaps, omitted)
    m = re.search(r"Condition Immunities ([^\n]*)", t)
    if m:
        gaps["condition immunity"] += 1
        omitted.append(f"condition immunities: {m[1].strip()[:50]}")
    profiles, reaches, attack_gaps = {}, [], Counter()
    for m in ACTION.finditer(t):
        label = m["name"].strip()
        hit = flat(m["hit"])
        parts = list(HITPART.finditer(hit))
        try:
            if not parts:
                raise Unsupported("source: attack without damage dice")
            first = parts[0]
            if not hit.startswith(first.group(0)):
                raise Unsupported("source: attack damage only in text")
            dice = f"{first['n']}d{first['s']}"
            bonus = int(first["b"] or 0) * (-1 if first["sign"] == "-" else 1)
            effect = dict(op="profile", accuracy=bab + int(m["bonus"]) - prof, dice=dice,
                          bonus=bonus, critical=20, multiplier=2)
            dtype = first["type"]
            if dtype not in PHYSICAL:
                k = KIND.get(dtype)
                if k not in PROFILE_KINDS:
                    raise Unsupported("needs primitive: attack damage type " + dtype)
                effect["damage_kind"] = k
            if m["what"] == "Spell":
                effect["fury"] = False
            riders = []
            for extra in parts[1:]:
                between = hit[first.end():extra.start()]
                if re.search(r"saving throw|DC \d+|if |must ", between):
                    omitted.append(f"{label}: conditional damage part")
                    gaps["conditional damage part"] += 1
                    continue
                k = KIND.get(extra["type"])
                if k is None:
                    omitted.append(f"{label}: physical damage rider")
                    continue
                value = f"{extra['n']}d{extra['s']}"
                if extra["b"]:
                    value += extra["sign"] + extra["b"]
                riders.append(dict(kind=k, value=value))
            if riders:
                effect["riders"] = riders
            if re.search(r"saving throw", hit):
                omitted.append(f"{label}: save rider on the attack")
                gaps["save rider on an attack"] += 1
            headtext = flat(m["head"])
            if m["kind"] == "Ranged":
                rng = re.search(r"range (\d+)(?:/(\d+))? ft", headtext)
                if not rng:
                    raise Unsupported("source: ranged attack without a range")
                effect.update(ranged=True, max_range=int(rng[2] or rng[1]))
            else:
                reach = re.search(r"reach (\d+) ft", headtext)
                reaches.append(int(reach[1]) if reach else 5)
                low = label.lower()
                if low in dnd5e.NATURAL or low.split()[-1] in dnd5e.NATURAL:
                    effect["power_category"] = "natural"
        except Unsupported as exc:
            attack_gaps[exc.tag] += 1
            omitted.append(f"{label}: {exc.tag}")
            continue
        profiles[label] = effect
    abilities = {k: dict(time="main", effects=[v]) for k, v in profiles.items()}
    if responses and profiles:
        abilities["Damage resistances and vulnerabilities"] = responses
    # "Multattack" is a printed typo in one third-party book.
    multi = re.search(r"Multi?attack\. (.*?)(?:\.|\n[A-Z][a-z]+\. )", t, re.S)
    if multi and profiles:
        rule = multiattack(flat(multi[1]).lower(), profiles)
        if rule:
            abilities["Multiattack"] = rule
        else:
            gaps["multiattack: not in a fixed form"] += 1
            omitted.append("Multiattack: not in a fixed form (or a choice)")
    gaps.update(attack_gaps)
    if not abilities:
        tag = (sorted(attack_gaps.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
               if attack_gaps else "source: no attack action")
        raise Unsupported(tag)
    for m in re.finditer(r"(?m)^([A-Z][A-Za-z' ]{1,40}?)(?: \(([^)]{1,20})\))?\. (?!Melee|Ranged)",
                         t[t.find("Challenge"):]):
        if m[1] in ("Multiattack", "Multattack", "Actions", "Reactions", "Legendary Actions"):
            continue
        gaps["special ability"] += 1
        omitted.append("special ability: " + m[1])
    speed = re.search(r"Speed (\d+) ft", t)
    land = int(speed[1]) if speed else 0
    for mode in ("fly", "swim", "burrow", "climb"):
        mm = re.search(rf"\b{mode}\w* (\d+) ft", t[:t.find("STR")] if "STR" in t else t)
        if mm:
            gaps["movement mode " + mode] += 1
            omitted.append(f"{mode} speed {mm[1]} ft.")
            if not land:
                land = int(mm[1])
    if not land:
        raise Unsupported("needs primitive: immobile creature")
    dex = mod(attrs["dex"])
    acv = int(ac[1])
    card = {
        "name": name,
        "system": "35",
        "hp": hp_total,
        "ac": acv,
        "touch": min(acv, 10 + dex),
        "dr": 0,
        "sr": 0,
        "defense": 0,
        "initiative": dex,
        "bab": bab,
        "saves": saves,
        "attributes": attrs,
        "hd": hd,
        "abilities": abilities,
        "omitted": ["5e-format block: BAB, saves, touch AC and initiative follow the 5e "
                    "import's idioms (scripts/importers/dnd5e.py)"] + omitted,
    }
    if resistance:
        card["resistance"] = dict(sorted(resistance.items()))
    # The size and type line ends with the alignment: "Medium elemental,
    # neutral evil" (5e "unaligned" and "any alignment" name none).
    line = t[head.start():].split("\n", 1)[0]
    alignment = alignments.from_text(line.rsplit(",", 1)[1]) if "," in line else None
    if alignment:
        card["alignment"] = alignment
    else:
        card["omitted"].append("alignment: the block names no single alignment")
    actor = dict(speed=land)
    if reaches and max(reaches) != 5:
        actor["reach"] = max(reaches)
    return card, actor, gaps


def multiattack(text, profiles):
    """A full-round rule from the fixed Multiattack forms, or None."""
    if " or " in text or "and/or" in text:
        return None
    names = {k.lower(): k for k in profiles}

    def find(word):
        word = word.strip()
        for cand in (word, word.rstrip("s"), word[:-2] if word.endswith("es") else word):
            if cand in names:
                return names[cand]
            for k in names:
                if k.rstrip("s") == cand.rstrip("s"):
                    return names[k]
        return None

    wanted = []
    nums = "|".join(NUM)
    pairs = re.findall(rf"\b({nums}) with its ([a-z' -]+?)(?=,| and |$)", text)
    if not pairs:
        m = re.search(rf"attacks ({nums}|\w+ times) with its ([a-z' -]+?)$", text)
        if m:
            count = NUM.get(m[1]) or NUM.get(m[1].split()[0])
            pairs = [(str(count), m[2])] if count else []
    if not pairs:
        pairs = re.findall(rf"\b({nums}) ([a-z' -]+?) attacks?\b", text)
    for count, word in pairs:
        n = int(count) if count.isdigit() else NUM[count]
        target = find(word)
        if target is None:
            return None
        wanted.append((target, n))
    if not wanted:
        return None
    effects = []
    for target, n in wanted:
        effect = dict(profiles[target])
        effect["offsets"] = [0] * n
        effects.append(effect)
    return dict(time="main", full_round=True, effects=effects)
