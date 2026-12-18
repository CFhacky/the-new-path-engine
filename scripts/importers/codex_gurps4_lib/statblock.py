"""Deterministic parser for GURPS 4e creature statblocks in the Codex export.

GURPS 4e statblocks share one layout across the books in the Codex: the
attribute block (``ST: 14`` or ``ST 14; DX 12; ...``), then ``Dodge``,
``Parry`` and ``DR``, then one line per attack in the fixed form

    <Attack name> (<skill>): <dice> <damage type> (<reach/range notes>)

followed by the trait and skill lists. The Codex export already carries the
attribute block as structured fields (row["f"]). This module reads those
fields and the attack lines of the row's own statblock (the text up to the
next statblock), and nothing else. It never stores the text: the card it
returns holds numbers and attack names only.

Idioms (code, applied to every row alike):

* HP, Dodge, Parry and DR are the statblock values. A dash or "n/a" is no
  value; DR with a location note ("4 (Skull only)") takes the number.
* An attack line becomes a ``profile``. Its dice are the printed damage
  (``1d-2``, ``3d+4``, ``sw 2d+2``, ``Crushing Attack 4d``). Only the first
  alternative of "A or B" is used. Damage types are the GURPS abbreviations or
  their full words; physical types carry no engine damage kind (the hybrid
  engine applies no GURPS wounding step), burning is fire and corrosion acid.
  A type with no engine primitive (toxic, fatigue, affliction) or an armor
  divisor leaves that attack out, named under ``omitted``.
* The d20 accuracy of each attack is the gcs_gurps martial band for its
  printed skill, and AC, touch AC, initiative and saves are the gcs_gurps
  FIXTURE: no GURPS-to-d20 conversion is approved
  (migration/GM_RULINGS_REQUIRED.md), the same labelled fixture the GCS
  sheets use.
* "Extra Attack N" in the statblock gives the best melee attack N extra
  swings, as gcs_gurps.creature_card does.
* A range "Range A/B" in an attack's notes makes it ranged to B yards.
"""

import re

PHYS_WORDS = (
    ("huge piercing", "pi++"),
    ("large piercing", "pi+"),
    ("small piercing", "pi-"),
    ("piercing", "pi"),
    ("crushing", "cr"),
    ("cutting", "cut"),
    ("impaling", "imp"),
    ("burning", "burn"),
    ("corrosion", "cor"),
    ("corrosive", "cor"),
    ("toxic", "tox"),
    ("fatigue", "fat"),
    ("affliction", "aff"),
)
TYPE_TOKEN = re.compile(
    r"^(pi\+\+|pi\+|pi-|pi|cr|cut|imp|burn|cor|tox|fat|aff|huge piercing|large piercing|"
    r"small piercing|piercing|crushing|cutting|impaling|burning|corrosion|corrosive|toxic|"
    r"fatigue|affliction)\b",
    re.I,
)
ATTACK_LINE = re.compile(
    r"^[^A-Za-z(]{0,3}([A-Za-z][^():\n]{0,48}?)\s*\((?:([A-Za-z][A-Za-z/ ]{0,20}?)\s*-\s*)?"
    r"(\d{1,2})(?:,[^)]*)?\)\s*:?\s*(.+)$")
HEADER = re.compile(r"^[^A-Za-z]{0,3}[A-Z][A-Za-z ]{1,30}:")
DICE = re.compile(r"^(?:(?:sw|thr)\s+)?(\d{1,2})d(?:\s*([+-])\s*(\d{1,3}))?(?:\s*x\s*\d+)?\s*")
INNATE = re.compile(
    r"^(Crushing|Cutting|Impaling|Burning|Corrosion|Corrosive|Piercing|Large Piercing|"
    r"Small Piercing|Huge Piercing|Toxic|Fatigue) Attack\s+(\d{1,2})d(?:\s*([+-])\s*(\d{1,3}))?",
    re.I,
)
DIVISOR = re.compile(r"^\((\d+(?:\.\d+)?|0\.\d+)\)\s*")
RANGE = re.compile(r"Range\s+([\d,]+)\s*/\s*([\d,]+)", re.I)
BLOCK_START = re.compile(r"^(?:ST:?\s*\d|Dodge)", re.M)
NEXT_BLOCK = re.compile(r"^ST:?\s*\d+", re.M)
EXTRA = re.compile(r"Extra Attacks?(?:\s+(\d+))?", re.I)


class Unsupported(ValueError):
    def __init__(self, tag, detail=None):
        super().__init__(tag if detail is None else f"{tag}: {detail}")
        self.tag = tag
        self.detail = detail


def number(text):
    """Leading integer of a statblock value, or None for a dash or n/a."""
    m = re.match(r"^\s*([+-]?\d+)", str(text or ""))
    return int(m[1]) if m else None


def _matches(segment, f):
    """Whether a statblock segment carries the row's own ST, DX and HT."""
    for attr in ("ST", "DX", "HT"):
        want = number(f.get(attr))
        if want is None:
            continue
        m = re.search(r"(?<![A-Za-z])" + attr + r":?\s*(\d+)", segment)
        if not m or int(m[1]) != want:
            return False
    return True


def own_block(full, f=None):
    """The row's own statblock: from its attribute block (the one whose ST,
    DX and HT are the row's structured values) to the next one."""
    starts = [m.start() for m in re.finditer(r"^ST:?\s*\d", full, re.M)]
    if not starts:
        start = BLOCK_START.search(full)
        return full[start.start():] if start else ""
    bounds = starts + [len(full)]
    segments = [full[bounds[i]:bounds[i + 1]] for i in range(len(starts))]
    if f:
        for segment in segments:
            if _matches(segment, f):
                return segment
    return segments[0]


def joined_lines(block):
    """Statblock lines with hyphenated and wrapped attack lines rejoined."""
    out = []
    for line in block.splitlines():
        line = line.strip()
        if not line:
            continue
        if out and out[-1].endswith("-") and not ATTACK_LINE.match(line):
            out[-1] = out[-1][:-1] + line
        elif (out and ATTACK_LINE.match(out[-1]) and not ATTACK_LINE.match(line)
              and not HEADER.match(line) and not line[:1] in "•*�"
              and len(out[-1]) < 400):
            # A wrapped attack line: its notes (range, modifiers) continue here.
            out[-1] = out[-1] + " " + line
        else:
            out.append(line)
    return out


def type_of(text):
    """(abbreviation, rest) of a damage type at the start of text."""
    m = TYPE_TOKEN.match(text)
    if not m:
        return None, text
    word = m[1].casefold()
    for long, short in PHYS_WORDS:
        if word == long:
            word = short
            break
    return word, text[m.end():]


def parse_damage(text):
    """(dice count, adds, type abbreviation, notes) of an attack's damage."""
    text = text.strip().replace("−", "-")
    m = INNATE.match(text)
    if m:
        kind, _ = type_of(m[1])
        adds = int(m[4]) * (-1 if m[3] == "-" else 1) if m[3] else 0
        return int(m[2]), adds, kind, text[m.end():]
    m = DICE.match(text)
    if not m:
        raise Unsupported("statblock: attack without damage dice")
    n = int(m[1])
    adds = int(m[3]) * (-1 if m[2] == "-" else 1) if m[2] else 0
    rest = text[m.end():]
    d = DIVISOR.match(rest)
    if d:
        raise Unsupported("needs primitive: armor divisor")
    kind, rest = type_of(rest)
    return n, adds, kind, rest


def attacks(block):
    """[(name, skill, damage text, innate)] for the attack lines of one statblock."""
    out = []
    for line in joined_lines(block):
        m = ATTACK_LINE.match(line)
        if not m:
            continue
        name = " ".join(m[1].split())
        if name.casefold().split()[0] in ("st", "dx", "iq", "ht", "will", "per", "hp", "fp",
                                         "dodge", "parry", "dr", "speed", "move", "sm",
                                         "skills", "traits", "advantages", "disadvantages",
                                         "notes", "class"):
            continue
        out.append((name, int(m[3]), m[4], bool(INNATE.match(m[4].strip()))))
    return out


def ascii_label(name):
    return re.sub(r"[^A-Za-z0-9 ,'&/+-]", "", name).strip() or "Attack"


def _gcs():
    from .. import gcs_gurps
    return gcs_gurps


AREA = re.compile(r"\b(Area Effect|Cone|Aura|Emanation|Explosion|Explosive)\b", re.I)
NOT_DAMAGE = re.compile(r"^(Affliction|Binding|Malediction|Resist|Quick Contest|See |As |No damage)",
                        re.I)
RANGE_ONE = re.compile(r"\bRange\s+([\d,]+)\b(?!\s*/)", re.I)
HALF_MAX = re.compile(r"1/2D\s*([\d,]+)\s*,?\s*Max\s*([\d,]+)", re.I)


def attack_effect(name, skill, text, *, st, innate=False):
    """(profile effect, omitted notes) for one attack line."""
    g = _gcs()
    text = text.strip()
    if NOT_DAMAGE.match(text.lstrip("\u2022*\ufffd ")):
        raise Unsupported("needs primitive: affliction, binding or contest attack")
    if AREA.search(text):
        raise Unsupported("needs primitive: area or aura innate attack")
    first = re.split(r"\s+or\s+|;\s*(?=sw|thr)", text, maxsplit=1)
    n, adds, kind, rest = parse_damage(first[0])
    notes = []
    if len(first) > 1:
        notes.append(f"{name}: alternative damage mode")
    if kind is None:
        engine_kind, note = None, "damage type not printed (physical damage)"
    else:
        try:
            engine_kind, note = g.damage_kind(kind)
        except g.Unsupported as exc:
            raise Unsupported(exc.tag) from None
    effect = dict(op="profile", accuracy=g.martial_band(skill), dice=f"{n}d6", bonus=adds)
    if engine_kind:
        effect["damage_kind"] = engine_kind
    if note:
        notes.append(f"{name}: {note}")
    far = None
    r = RANGE.search(text)
    h = HALF_MAX.search(text)
    one = RANGE_ONE.search(text)
    if r:
        far, half = int(r[2].replace(",", "")), r[1]
    elif h:
        far, half = int(h[2].replace(",", "")), h[1]
    elif one and not re.search(r"\bno range\b", text, re.I):
        far, half = int(one[1].replace(",", "")), None
    elif innate and not re.search(r"Melee Attack|Melee,|\bReach\b", text, re.I):
        raise Unsupported("statblock: ranged innate attack without a printed range")
    if far is not None:
        if far < 1:
            raise Unsupported("statblock: zero range")
        effect.update(ranged=True, max_range=far * 3)
        if half:
            notes.append(f"{name}: half-damage range {half} yards")
    low = rest.casefold()
    for word, label in (("follow-up", "follow-up damage"), ("venom", "venom"),
                        ("disease", "disease"), ("plus", "added effect"),
                        ("+ ", "added effect"), ("cannot parry", "cannot be parried")):
        if word in low:
            notes.append(f"{name}: {label} (not applied)")
            break
    return effect, notes


NATURAL = {
    "sharp teeth": "Sharp Teeth", "fangs": "Fangs", "sharp beak": "Sharp Beak",
    "weak bite": "Weak Bite", "striker": "Striker", "crushing striker": "Crushing Striker",
    "large piercing striker": "Large Piercing Striker", "sharp claws": "Sharp Claws",
    "blunt claws": "Blunt Claws", "talons": "Talons", "long talons": "Long Talons",
    "claws": "Claws", "teeth (sharp)": "Sharp Teeth", "teeth (fangs)": "Fangs",
    "teeth (sharp beak)": "Sharp Beak", "claws (sharp)": "Sharp Claws",
    "claws (talons)": "Talons", "claws (blunt)": "Blunt Claws",
    "claws (long talons)": "Long Talons",
}
TRAITS = re.compile(r"(?:Traits|Advantages|Combat Traits|Physical Traits):(.*?)(?:Skills:|$)",
                    re.S)
BRAWLING = re.compile(r"Brawling(?:\s*\([A-Z]\)\s*\S+\s*\[\d+\])?-(\d+)")


def trait_names(block):
    """Trait names of the statblock's trait lists, modifiers stripped."""
    out = []
    for m in TRAITS.finditer(re.sub(r"-\n", "", block)):
        text = " ".join(m[1].split())
        depth, cur = 0, ""
        for ch in text:
            depth += ch == "("
            depth -= ch == ")"
            if ch in ";." and depth == 0:
                out.append(cur.strip())
                cur = ""
            else:
                cur += ch
        out.append(cur.strip())
    return [t for t in out if t]


def natural_attacks(block, f, *, st):
    """[(label, profile, skill, notes)] from natural-weapon traits (Teeth,
    Claws, Strikers), compiled by gcs_gurps from the GCS library record at the
    creature's ST; the skill is the statblock's Brawling, else DX (B182)."""
    g = _gcs()
    m = BRAWLING.search(block)
    skill = int(m[1]) if m else number(f.get("DX"))
    if skill is None:
        return []
    out = []
    for trait in trait_names(block):
        low = trait.casefold()
        name = NATURAL.get(low) or NATURAL.get(re.sub(r"\s*\(.*$", "", low))
        if not name:
            continue
        try:
            rules, rec = g.compile_trait(name, st=st, attack=g.martial_band(skill))
        except (g.Unsupported, KeyError):
            continue
        for label, rule in rules.items():
            if rule["time"] != "main":
                continue
            label = ascii_label(re.sub(r"\s*\(.*$", "", trait))
            notes = [f"{label}: " + n for n in rec.get("omitted", [])]
            mods = re.search(r"\((.*)\)", trait)
            if mods:
                notes.append(f"{label}: trait modifiers not applied ({mods[1]})")
            out.append((label, rule["effects"][0], skill, notes))
    return out


def hand_effect(attack):
    """(profile effect, omitted notes) for one hand-written attack line
    (translations.CREATURES): the same profile attack_effect builds."""
    g = _gcs()
    label = attack["label"]
    if attack["dice"]:
        dice, bonus = f"{attack['dice']}d6", attack["adds"]
    else:
        # Fixed damage ("1 hp cut"): one die of one face plus the rest.
        dice, bonus = "1d1", attack["adds"] - 1
    try:
        engine_kind, note = g.damage_kind(attack["type"])
    except g.Unsupported as exc:
        raise Unsupported(exc.tag) from None
    effect = dict(op="profile", accuracy=g.martial_band(attack["skill"]), dice=dice,
                  bonus=bonus)
    if engine_kind:
        effect["damage_kind"] = engine_kind
    notes = [f"{label}: {n}" for n in [note] + attack.get("notes", []) if n]
    if attack.get("range"):
        effect.update(ranged=True, max_range=attack["range"] * 3)
    return effect, notes


def creature_card(row, *, slug_name, hand=None):
    """A fight card for one Codex statblock row, and its gap counter.
    Raises Unsupported when no attack converts. ``hand`` is the row's entry
    in translations.CREATURES: attack lines written out from its text."""
    g = _gcs()
    hand = hand or {}
    f = row.get("f") or {}
    full = row.get("full") or ""
    st = number(f.get("ST"))
    hp = hand.get("hp") or number(f.get("HP"))
    hp_note = None
    if hp is None and st:
        # B16: HP equal ST unless the statblock prints otherwise.
        hp, hp_note = st, "HP not printed: HP = ST (B16)"
    if (st is None or st < 1) and not hand.get("hp") or hp is None or hp < 1:
        raise Unsupported("statblock: no ST or HP")
    block = own_block(full, f)
    lines = [] if hand else attacks(block)
    abilities, omitted, best, natural = {}, [], None, []
    for attack in hand.get("attacks", []):
        effect, notes = hand_effect(attack)
        abilities[ascii_label(attack["label"])] = dict(time="main", effects=[effect])
        omitted += notes
        if best is None or attack["skill"] > best[0]:
            best = (attack["skill"], ascii_label(attack["label"]), effect)
    omitted += hand.get("omitted", [])
    if not lines and (not hand or hand.get("natural")):
        for label, effect, skill, notes in natural_attacks(block, f, st=st):
            while label in abilities:
                label += " (again)"
            abilities[label] = dict(time="main", effects=[effect])
            omitted += notes
            natural.append(f"{label}: natural weapon from the trait list (GCS record), "
                           f"skill {skill}")
            if best is None or skill > best[0]:
                best = (skill, label, effect)
        if not abilities:
            raise Unsupported("statblock: no attack line")
    parry = number(f.get("Parry"))
    dodge = number(f.get("Dodge"))
    for name, skill, text, innate in lines:
        label = ascii_label(name)
        try:
            effect, notes = attack_effect(label, skill, text, st=st, innate=innate)
        except Unsupported as exc:
            omitted.append(f"{label}: {exc.tag}")
            continue
        while label in abilities:
            label += " (again)"
        abilities[label] = dict(time="main", effects=[effect])
        omitted += notes
        if best is None or skill > best[0]:
            best = (skill, label, effect)
    if not abilities:
        tags = [o.split(": ", 1)[1] for o in omitted]
        raise Unsupported(sorted(tags, key=lambda t: (-tags.count(t), t))[0])
    extra = 0
    kept = "\n".join(line for line in block.splitlines() if not ATTACK_LINE.match(line.strip()))
    rest = " ".join(re.sub(r"-\n", "", kept).split())
    for m in EXTRA.finditer(rest):
        extra = max(extra, int(m[1] or 1))
    if extra and not best[2].get("ranged"):
        effect = dict(best[2], offsets=[0] * (extra + 1))
        abilities = {best[1] + f" (Extra Attack {extra})": dict(time="main", effects=[effect]),
                     **abilities}
    dr = hand.get("dr", number(f.get("DR")) or 0)
    fx = g.FIXTURE
    attrs = [f"{k} {f[k]}" for k in ("ST", "DX", "IQ", "HT", "Will", "Per", "Speed", "Move", "SM")
             if f.get(k) not in (None, "")]
    card = {
        "name": row["name"],
        "system": "35",
        "status": "Codex statblock conversion (GURPS 4e)",
        "source": f"Codex export row gurps_creature|{row.get('book')}|{row['name']} p. "
                  f"{row.get('page')}",
        "scope": "Statblock HP, Dodge, Parry, DR and attack lines; d20 values are the "
                 "gcs_gurps labelled fixture; everything else is listed under omitted.",
        "reviewed": False,
        "hp": hp,
        "ac": fx["ac"],
        "touch": fx["touch"],
        "dr": max(0, dr),
        "sr": 0,
        "defense": parry if parry is not None else (dodge or 0),
        "initiative": fx["initiative"],
        "bab": max(r["effects"][0]["accuracy"] for r in abilities.values()),
        "saves": dict(fx["saves"]),
        "abilities": abilities,
        "omitted": omitted + ["statblock traits, skills and special abilities other than "
                              "the attack lines (not applied)"],
        "notes": ["GURPS attributes " + ", ".join(attrs), "fighter name " + slug_name] + natural,
        "native_attributes": {k.lower(): v for k, v in ((k, number(f.get(k))) for k in
                              ("ST", "DX", "IQ", "HT", "Will", "Per")) if type(v) is int and v > 0},
    }
    if hand:
        card["notes"].append("attack lines written out from the row's text "
                             "(codex_gurps4_lib/translations.py CREATURES)")
    if dodge is not None:
        card["dodge"] = dodge
    if hp_note:
        card["notes"].append(hp_note)
    if parry is None:
        card["notes"].append("no Parry: hybrid defense set to the statblock Dodge")
    return g.d20(card, number(f.get("SM")) if type(number(f.get("SM"))) is int else None)
