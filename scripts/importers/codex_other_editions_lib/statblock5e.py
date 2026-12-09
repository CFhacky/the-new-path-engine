"""Deterministic reader for a 5e stat block in Codex full text.

The Codex text of a 5e creature is a PDF extraction of the book's stat block
(name, type line, Armor Class, Hit Points, Speed, the six scores, Saving
Throws, damage and condition lines, traits, then Actions, Reactions and
Legendary Actions), often followed by unrelated text from the next page. This
module reads only the fixed stat-block forms and returns a record shaped like
a vendor/5e-database monster (the subset scripts/importers/dnd5e.py reads),
built from numbers and action names. It never copies prose: each action's
``desc`` is the synthesized attack header, nothing else.

``parse(fields, text)`` returns (record, notes). ``fields`` is the Codex row's
structured ``f`` (ac, hp, speed, cr, type, size and the six scores).
"""

import re

NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
       "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twice": 2, "once": 1}
NUMS = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twice|once)"
SCORES = (("STR", "strength", "str"), ("DEX", "dexterity", "dex"),
          ("CON", "constitution", "con"), ("INT", "intelligence", "int"),
          ("WIS", "wisdom", "wis"), ("CHA", "charisma", "cha"))
SAVE_ABILITY = {"strength": "str", "dexterity": "dex", "constitution": "con",
                "intelligence": "int", "wisdom": "wis", "charisma": "cha"}
DAMAGE_TYPES = ("acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic",
                "piercing", "poison", "psychic", "radiant", "slashing", "thunder")
SECTIONS = ("Actions", "Bonus Actions", "Reactions", "Legendary Actions", "Lair Actions",
            "Mythic Actions", "Villain Actions")
DICE = r"\d+d\d+(?:\s*[+-]\s*\d+)?"
ATTACK = re.compile(
    r"(?P<kind>Melee or Ranged|Melee|Ranged)\s+(?P<wk>Weapon|Spell)\s+Attack"
    r"(?P<cond>\s*\([^)]{0,40}\))?\s*[:.]\s*\+\s?(?P<bonus>\d+)\s+to\s+hit\s*(?P<alt>\([^)]{0,60}\))?\s*,?(?P<rest>.*)",
    re.S)
HIT = re.compile(r"Hit\s*:?\s*(?P<avg>\d+)?\s*\((?P<dice>" + DICE + r")\)\s*(?P<type>[a-z]+)\s+damage",
                 re.S)
PLUS = re.compile(r"\s*,?\s*plus\s+(?P<avg>\d+)\s*\((?P<dice>" + DICE + r")\)\s*(?P<type>[a-z]+)"
                  r"\s+damage", re.S)
SAVE_DAMAGE = re.compile(
    r"DC\s*(?P<dc>\d+)\s+(?P<ability>Strength|Dexterity|Constitution|Intelligence|Wisdom|"
    r"Charisma)\s+saving\s+throw,?\s+taking\s+(?P<avg>\d+)\s*\((?P<dice>" + DICE + r")\)\s*"
    r"(?P<type>[a-z]+)\s+damage\s+on\s+a\s+failed\s+save(?P<half>,?\s*or\s+half\s+as\s+much"
    r"\s+damage\s+on\s+a\s+successful\s+one)?", re.S)
CR_PROF = ((4, 2), (8, 3), (12, 4), (16, 5), (20, 6), (24, 7), (28, 8), (30, 9))


def clean(text):
    # A soft hyphen at a line break joins the word.
    text = re.sub(r"\xad[ \t]*\n", "", text)
    text = (text.replace("�", "'").replace("’", "'").replace("‘", "'")
            .replace("\xad", "").replace("\xa0", " ").replace("−", "-")
            .replace("–", "-").replace("—", "-").replace("\t", " "))
    return re.sub(r"[ ]+", " ", text)


def flat(text):
    """Join PDF lines: hyphenated wraps stay joined, other breaks become spaces."""
    return re.sub(r"\s+", " ", re.sub(r"-\n(?=[a-z])", "-", text)).strip()


def proficiency(cr):
    try:
        value = eval_cr(cr)
    except ValueError:
        return None
    for top, prof in CR_PROF:
        if value <= top:
            return prof
    return 9


def eval_cr(cr):
    cr = str(cr).strip()
    m = re.fullmatch(r"(\d+)/(\d+)", cr)
    if m:
        return int(m[1]) / int(m[2])
    m = re.fullmatch(r"\d+", cr)
    if not m:
        raise ValueError(cr)
    return int(cr)


def block(text):
    """The stat block: from the start to the next creature's Armor Class line."""
    first = text.find("Armor Class")
    if first < 0:
        return None
    nxt = re.search(r"\nArmor Class \d", text[first + 10:])
    end = first + 10 + nxt.start() if nxt else len(text)
    return text[:end]


def sections(body):
    """{section name: text} for the action sections, split at header lines."""
    marks = []
    canon = {x.casefold(): x for x in SECTIONS}
    for m in re.finditer(r"(?mi)^[ ]*(" + "|".join(SECTIONS) + r")[ ]*$", body):
        marks.append((m.start(), m.end(), canon[m[1].casefold()]))
    out = {}
    for k, (start, end, name) in enumerate(marks):
        stop = marks[k + 1][0] if k + 1 < len(marks) else len(body)
        out.setdefault(name, body[end:stop])
    return out


ENTRY = re.compile(r"(?m)^\s*(?P<name>[A-Z][A-Za-z'\- ]{0,40}?)(?:\s*\((?P<usage>[^)\n]{1,40})\))?"
                   r"[.:]\s")


def entries(section):
    """[(name, usage, text)] for the entries of one section."""
    def starts(m):
        # A new entry follows the end of a sentence (or the section start);
        # a wrapped line inside an entry does not.
        before = section[:m.start()].rstrip()
        attack = re.match(r"\s*(Melee|Ranged)\b", section[m.end():])
        if m["name"].strip() in ("Hit", "Miss") or m["name"].rstrip().endswith("Attack"):
            return False
        return len(m["name"].split()) <= 6 and (not before or before[-1] in ".:)" or attack)
    found = [m for m in ENTRY.finditer(section) if starts(m)]
    out = []
    for k, m in enumerate(found):
        stop = found[k + 1].start() if k + 1 < len(found) else len(section)
        out.append((m["name"].strip(), (m["usage"] or "").strip(), section[m.end():stop]))
    return out


def damage_part(dice, kind):
    return {"damage_dice": re.sub(r"\s+", "", dice), "damage_type": {"index": kind}}


def usage_of(text):
    t = text.casefold().replace(" ", "")
    m = re.fullmatch(r"recharge(\d)(?:-6)?", t)
    if m:
        return {"type": "recharge on roll", "dice": "1d6", "min_value": int(m[1])}
    m = re.fullmatch(r"(\d)/day(?:each)?", t)
    if m:
        return {"type": "per day", "times": int(m[1])}
    m = re.fullmatch(r"rechargesafterashortorlongrest|recharges after a (?:short|long) rest", t)
    if m or "rest" in t:
        return {"type": "recharge after rest"}
    if t.startswith("costs"):
        return {"type": "legendary cost"}
    return None


def attack_action(name, usage, text):
    """A 5e-database attack action from one entry's text, or None."""
    body = flat(text)
    m = ATTACK.match(body)
    if not m:
        return None
    rest = m["rest"]
    reach = re.match(r"\s*reach\s+(\d+)\s*ft\.?(?:\s*or\s+range\s+(\d+)\s*/\s*(\d+)\s*ft\.?)?", rest)
    rng = re.match(r"\s*range\s+(\d+)\s*(?:/\s*(\d+))?\s*ft\.?", rest)
    if m["kind"] == "Ranged":
        if not rng:
            return {"name": name, "_gap": "source: ranged attack without a range"}
        header = (f"Ranged {m['wk']} Attack: +{m['bonus']} to hit, range {rng[1]}"
                  + (f"/{rng[2]}" if rng[2] else "") + " ft., one target.")
    else:
        if not reach:
            return {"name": name, "_gap": "source: melee attack without a reach"}
        header = f"{m['kind']} {m['wk']} Attack: +{m['bonus']} to hit, reach {reach[1]} ft."
        if reach[2]:
            header += f" or range {reach[2]}/{reach[3]} ft."
        header += ", one target."
    hit = HIT.search(rest)
    if not hit:
        return {"name": name, "_gap": "needs primitive: flat or unparsed hit damage"}
    parts = [damage_part(hit["dice"], hit["type"])]
    pos = hit.end()
    while True:
        p = PLUS.match(rest, pos)
        if not p:
            break
        parts.append(damage_part(p["dice"], p["type"]))
        pos = p.end()
    action = {"name": name, "desc": header, "attack_bonus": int(m["bonus"]), "damage": parts}
    dc = re.search(r"DC\s*(\d+)\s+(Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma)"
                   r"\s+saving\s+throw", rest[hit.end():])
    if dc:
        action["dc"] = {"dc_type": {"index": SAVE_ABILITY[dc[2].casefold()]},
                        "dc_value": int(dc[1]), "success_type": "none"}
    if m["cond"]:
        action["_note"] = f"{name}: attack is form-conditional"
    if m["alt"]:
        action["_note"] = f"{name}: alternative attack bonus {m['alt']} not applied"
    if usage:
        if usage_of(usage) is None:
            action["_note"] = f"{name}: qualifier ({usage}) not applied"
        else:
            action["usage"] = usage_of(usage)
    return action


def save_damage_action(name, usage, text):
    body = flat(text)
    m = SAVE_DAMAGE.search(body)
    if not m:
        return None
    action = {"name": name, "dc": {"dc_type": {"index": SAVE_ABILITY[m["ability"].casefold()]},
                                    "dc_value": int(m["dc"]),
                                    "success_type": "half" if m["half"] else "none"},
              "damage": [damage_part(m["dice"], m["type"])]}
    cone = re.search(r"\b(\d+)-foot[- ]cone\b", body)
    if cone:
        action["desc"] = f"in a {cone[1]}-foot cone"
    else:
        action["desc"] = ""
        line = re.search(r"\b(\d+)-foot[- ]line\b", body)
        action["_area"] = ("line" if line else "radius" if re.search(r"\b\d+-foot[- ]radius\b", body)
                           else "other")
    if usage and usage_of(usage):
        action["usage"] = usage_of(usage)
    return action


def multiattack_action(text, attacks):
    """A 5e-database multiattack from its sentence and the parsed attack names."""
    body = flat(text).casefold().replace("it's", "its")
    sentence = next((s for s in body.split(". ") if re.search(r"\bmakes?\b|\battacks\b", s)), "")
    if not sentence:
        return None, "source: multiattack text not in the stat-block form"
    if " in any combination" in sentence or "only one of which" in sentence:
        return None, "multiattack choice between options"
    sentence = re.split(r",\s*or\b|\bor (?=" + NUMS + r"\b|uses)", sentence)[0]
    names = {}
    for label in attacks:
        low = label.casefold()
        forms = {low, low.rstrip("s"), low + "s", low.split()[-1], low.split()[-1].rstrip("s")}
        names[label] = sorted({re.escape(f) for f in forms if len(f) > 2}, key=len, reverse=True)
    parts = []
    for label, forms in names.items():
        alt = "|".join(forms)
        count = 0
        for pat in (rf"\b({NUMS})\s+(?:attacks?\s+)?with\s+(?:its|his|her|their)\s+(?:{alt})s?\b",
                    rf"\b({NUMS})\s+(?:{alt})s?\s+attacks?\b",
                    rf"\b({NUMS})\s+(?:{alt})s?\b(?!\s+attacks?\s+with)"):
            found = re.findall(pat, sentence)
            if found:
                count = sum(int(x) if x.isdigit() else NUM[x] for x in found)
                break
        if count:
            parts.append((label, count))
    total = re.search(rf"makes?\s+(?:up\s+to\s+)?({NUMS})\s+(?:(melee|ranged|weapon)\b\s*)?(?:weapon\s+)?(?:at\s?tacks?|$)",
                      sentence)
    n = (int(total[1]) if total[1].isdigit() else NUM[total[1]]) if total else None
    note = None
    if not parts:
        if n is None:
            return None, "source: multiattack text not in the stat-block form"
        pool = [a for a, kind in attacks.items()
                if total[2] not in ("melee", "ranged") or kind == total[2]]
        if not pool:
            return None, "multiattack names no parsed attack"
        if len(pool) > 1:
            best = max(pool, key=lambda a: attacks_avg[a])
            note = f"Multiattack: {n} attacks, all as {best} (the text lets it choose)"
            pool = [best]
        parts = [(pool[0], n)]
    elif (n is not None and sum(c for _, c in parts) > n
          and re.match(r"\s*[:,]", sentence[total.end():])):
        return None, "multiattack choice between options"
    action = {"name": "Multiattack", "multiattack_type": "actions",
              "actions": [{"action_name": a, "count": c, "type": attacks[a]} for a, c in parts]}
    return action, note


attacks_avg = {}


SCORE = re.compile(r"(?<![\d+\-])(\d{1,2})\s*\(\s*([+\-#]?)\s*(\d{1,2})\s*\)")


def scores_after_header(body):
    """The six scores after the STR ... CHA header, one per line or several
    on one line ("11 (+0) 18 (+4) ..."). Each score whose printed modifier
    reads as a number must agree with it, so a stray "(...)" is not taken."""
    head = re.search(r"\bCHA\b(.*)", body, re.S)
    if not head:
        return []
    out = []
    for m in SCORE.finditer(head[1][:300]):
        score = int(m[1])
        if m[2] != "#" and (-1 if m[2] == "-" else 1) * int(m[3]) != (score - 10) // 2:
            out = None
            break
        out.append(score)
        if len(out) == 6:
            return out
    # Otherwise the earlier form: one score at the start of each line.
    return re.findall(r"(?m)^[ ]*(\d{1,2})[ ]*\(", head[1][:300])


def parse(fields, text):
    """(record, notes) for one Codex 5e creature row; record is None when the
    text holds no stat block."""
    notes = []
    text = clean(text)
    body = block(text)
    if body is None:
        return None, ["source: no stat block in the Codex text"]
    rec = {"name": None, "size": fields.get("size"), "type": (fields.get("type") or "").casefold()}
    if fields.get("alignment"):
        # The row's structured alignment, as 5e-database writes it ("neutral
        # evil", "unaligned"); creatures.overlay keeps a single one.
        rec["alignment"] = fields["alignment"]
    try:
        ac = int(re.match(r"\d+", str(fields["ac"]))[0])
        hp = int(re.match(r"\d+", str(fields["hp"]))[0])
    except (KeyError, TypeError):
        return None, ["source: AC or HP not in the row"]
    rec["armor_class"] = [{"type": "natural", "value": ac}]
    rec["hit_points"] = hp
    hd = re.search(r"Hit\s+Points[^(\n]{0,12}\(\s*(\d+)\s*d\s*(\d+)", body)
    if not hd:
        return None, ["source: hit dice not in the stat block"]
    rec["hit_dice"] = f"{hd[1]}d{hd[2]}"
    listed = scores_after_header(body)
    for k, (short, long_, _) in enumerate(SCORES):
        try:
            rec[long_] = int(fields[short])
        except (KeyError, TypeError, ValueError):
            if len(listed) < 6:
                return None, ["source: ability scores not in the row"]
            rec[long_] = int(listed[k])
    prof = proficiency(fields.get("cr"))
    if prof is None:
        return None, ["source: challenge rating not in the row"]
    rec["proficiency_bonus"] = prof
    rec["challenge_rating"] = fields.get("cr")
    speed = {}
    for part in str(fields.get("speed") or "").split(","):
        m = re.match(r"\s*(?:(walk|fly|swim|climb|burrow)\s+)?(\d+)\s*ft", part.strip())
        if m:
            speed.setdefault(m[1] or "walk", f"{m[2]} ft.")
    rec["speed"] = speed
    saves = re.search(r"Saving\s+Throws\s+(.*?)(?:\n(?:Skills|Damage|Condition|Senses|Languages)|$)",
                      body, re.S)
    rec["proficiencies"] = []
    if saves:
        for ab, val in re.findall(r"\b(Str|Dex|Con|Int|Wis|Cha)\s*\+\s*(\d+)", saves[1]):
            rec["proficiencies"].append({"proficiency": {"index": "saving-throw-" + ab.casefold()},
                                         "value": int(val)})
    for label, field in (("Damage Immunities", "damage_immunities"),
                         ("Damage Resistances", "damage_resistances"),
                         ("Damage Vulnerabilities", "damage_vulnerabilities"),
                         ("Damage Vulnerbilities", "damage_vulnerabilities")):
        m = re.search(label + r"\s+(.*?)(?:\n(?:Damage|Condition|Senses|Languages|Challenge)|$)",
                      body, re.S)
        if not m:
            rec.setdefault(field, [])
            continue
        line = flat(m[1]).casefold()
        out = []
        magical = re.search(r"(bludgeoning|piercing|slashing)[^;]*\b(nonmagical|that aren't|not made)",
                            line)
        for t in DAMAGE_TYPES:
            if re.search(r"\b" + t + r"\b", line):
                out.append(t if t not in ("bludgeoning", "piercing", "slashing") or not magical
                           else t + " from nonmagical attacks")
        rec[field] = sorted(set(rec.get(field, [])) | set(out))
    m = re.search(r"Condition\s+Immunities\s+(.*?)(?:\n(?:Senses|Languages|Challenge)|$)", body, re.S)
    rec["condition_immunities"] = [{"name": c.strip()} for c in flat(m[1]).split(",") if c.strip()
                                   ] if m else []
    found = sections(body)
    actions, attacks = [], {}
    global attacks_avg
    attacks_avg = {}
    multi_text = None
    for name, usage, etext in entries(found.get("Actions", "")):
        if name.casefold() == "multiattack":
            multi_text = etext
            continue
        act = attack_action(name, usage, etext)
        if act is None:
            act = save_damage_action(name, usage, etext)
            if act is None:
                notes.append(f"{name}: effect only in the action's prose")
                continue
        if "_gap" in act:
            notes.append(f"{name}: {act['_gap']}")
            continue
        if "_note" in act:
            notes.append(act.pop("_note"))
        if act.get("_area"):
            notes.append(f"{name}: needs primitive: save damage in a {act['_area']} area")
            continue
        if "attack_bonus" in act:
            kind = "ranged" if act["desc"].startswith("Ranged") else "melee"
            attacks[name] = kind
            d = act["damage"][0]["damage_dice"]
            n, rest = d.split("d", 1)
            size = int(re.match(r"\d+", rest)[0])
            bonus = int(re.search(r"([+-]\d+)$", rest)[1]) if re.search(r"[+-]\d+$", rest) else 0
            attacks_avg[name] = int(n) * (size + 1) / 2 + bonus
        actions.append(act)
    if multi_text is not None:
        multi, note = multiattack_action(multi_text, attacks)
        if multi:
            actions.append(multi)
            if note:
                notes.append(note)
        else:
            notes.append("Multiattack: " + note)
    if "Actions" not in found:
        notes.append("source: no Actions section in the Codex text")
    for section, tag in (("Legendary Actions", "legendary action"), ("Reactions", "reaction"),
                         ("Bonus Actions", "bonus action")):
        for name, _, _ in entries(found.get(section, "")):
            notes.append(f"{name}: {tag}")
    head = re.search(r"(?mi)^[ ]*actions[ ]*$", body)
    traits = body[:head.start()] if head else body
    for name, _, _ in entries(traits[re.search(r"Challenge|Proficiency Bonus", traits).end():]
                              if re.search(r"Challenge|Proficiency Bonus", traits) else ""):
        notes.append(f"{name}: special ability")
    rec["actions"] = actions
    return rec, notes
