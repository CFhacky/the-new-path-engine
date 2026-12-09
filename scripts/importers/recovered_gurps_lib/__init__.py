"""Parsers for GURPS Codex rows whose text was recovered from the sourcebooks.

Used only by ``recovered_gurps.py --build EXPORT``: each function reads one
row's private full text and fields and returns the numbers the engine needs
(or raises Unsupported naming the gap). Nothing returned holds book prose:
only integers, GURPS trait names from a fixed table, damage kinds and gap
tags written here.

Idioms (code, applied to every row alike):

* GURPS 4e creature (gurps_creature): the stat block is the one whose
  ``ST n; DX n; IQ n; HT n`` line equals the Codex fields (asterisked values
  allowed). HP is the printed HP, else ST (B16). Dodge is the printed Dodge,
  else Basic Speed + 3 dropping fractions, +1 for Combat Reflexes (B17, B43).
  DR is the sum of unqualified ``DR n`` traits; qualified DR is listed as
  omitted. Attacks are natural-weapon traits that the GCS Basic Set library
  defines (damage from GCS arithmetic at ST plus an unqualified Striking ST),
  at Brawling skill or DX (B182), and unqualified innate attacks (B61: 1/2D 10,
  Max 100 yards) at Innate Attack skill or DX-4 (B201). Any attack trait with
  a modifier is omitted with its tag.
* GURPS 3e spell (gurps3e_spell): a Missile spell, or a Regular jet spell
  whose range in hexes equals its dice, with a cost range and a per-energy
  damage formula becomes a spell check firing a profile. The damage kind is
  the damage word stated with it, else lightning (electricity) or fire/flame
  (fire) in the text; with none stated the row is a gap. Every other spell is
  a gap named from its class, resistance, casting time or cost formula.
* GURPS 3e magic item (gurps3e_item): an item converts only when every
  component spell is a recovered spell that converts; otherwise the gap names
  the component that blocks it.
"""

import re

try:
    from ..codex_gurps3e_lib import translate
except ImportError:  # pragma: no cover - script use
    from codex_gurps3e_lib import translate

PHYSICAL_WORDS = ("crushing", "impaling", "cutting")
# Natural weapons as written in 4e stat blocks -> GCS Basic Set trait.
NATURAL = {
    "sharp claws": "Sharp Claws",
    "blunt claws": "Blunt Claws",
    "long talons": "Long Talons",
    "talons": "Talons",
    "sharp teeth": "Sharp Teeth",
    "fangs": "Fangs",
    "weak bite": "Weak Bite",
    "crushing striker": "Crushing Striker",
    "cutting striker": "Cutting Striker",
    "impaling striker": "Impaling Striker",
    "piercing striker": "Piercing Striker",
    "sharp beak": "Sharp Beak",
    "teeth (sharp)": "Sharp Teeth",
    "teeth (fangs)": "Fangs",
    # GCS Hooves: the Trample attack; its foot DR is listed as omitted
    # (gcs_gurps.dr_feature: the engine's DR is the torso's).
    "hooves": "Hooves",
}
NATURAL_UNSUPPORTED = {"horns": "source: Horns without a stated damage type",
                       "teeth": "source: Teeth without a stated type",
                       "claws": "source: Claws without a stated type",
                       "striker": "source: Striker without a stated damage type"}
INNATE = {"burning": "fire", "corrosion": "acid", "crushing": None, "cutting": None,
          "impaling": None, "piercing": None, "small piercing": None,
          "large piercing": None, "huge piercing": None}
INNATE_OTHER = {"toxic": "needs primitive: toxic damage",
                "fatigue": "needs primitive: fatigue damage"}
INNATE_RANGE_FT = 300  # B61: innate attacks default to 1/2D 10, Max 100 yards.


class Unsupported(Exception):
    def __init__(self, tag, detail=None):
        super().__init__(tag if detail is None else f"{tag} ({detail})")
        self.tag = tag
        self.detail = detail


def flat(text):
    """One line: line-break hyphens joined, whitespace collapsed."""
    t = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text or "")
    return " ".join(t.split())


def split_top(text, sep=";"):
    """Split at separators outside parentheses."""
    out, depth, cur = [], 0, []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur).strip())
    return [x for x in out if x]


def trait_label(head):
    """A trait name for the omitted list: a short name only, never prose."""
    if re.search(r"[:.!?]", head) or len(head.split()) > 4 or len(head) > 40:
        return "other trait or note"
    return head


def head_and_params(item):
    item = item.strip().rstrip(".").strip()
    i = item.find("(")
    if i < 0:
        return item, None
    return item[:i].strip(), item[i + 1:item.rfind(")")].strip() if ")" in item else item[i + 1:]


# ---------------------------------------------------------------------------
# GURPS 4e creatures
# ---------------------------------------------------------------------------

def _num(field):
    m = re.fullmatch(r"\s*\+?(-?\d+)\*?\s*", str(field or ""))
    return int(m[1]) if m else None


def _anchor(st, dx, iq, ht):
    v = r"\*?\s*(?:\[[^\]]*\])?\s*[;,.]?\s*"
    return re.compile(rf"\bST\s*{st}{v}DX\s*{dx}{v}IQ\s*{iq}{v}HT\s*{ht}\b\*?")


NEXT_BLOCK = re.compile(r"\bST\s*\d+\*?\s*(?:\[[^\]]*\])?\s*[;,]\s*DX\s*\d+")
SECTION_END = re.compile(r"\b(?:Skills|Notes|Class|Features|Emblematic Traits?|Spells)\s*:")


def creature(row):
    """Numbers for a GURPS 4e creature row; raises Unsupported."""
    f = row.get("f") or {}
    st, dx, iq, ht = (_num(f.get(k)) for k in ("ST", "DX", "IQ", "HT"))
    if None in (st, dx, iq, ht):
        raise Unsupported("source: Codex fields lack ST, DX, IQ or HT")
    text = flat(row.get("full"))
    m = _anchor(st, dx, iq, ht).search(text)
    if not m:
        raise Unsupported("source: no stat block in the text matches the Codex ST/DX/IQ/HT",
                          f"ST {st}, DX {dx}, IQ {iq}, HT {ht}")
    nxt = NEXT_BLOCK.search(text, m.end())
    block = text[m.start():nxt.start() if nxt else len(text)]
    if st < 1:
        raise Unsupported("source: ST 0")
    t = block.find("Traits:")
    attrs = block[:t if t >= 0 else len(block)]
    omitted = []
    hp = re.search(r"\bHP\s*(\d+)", attrs)
    hp = int(hp[1]) if hp else st
    hp_from = "printed" if re.search(r"\bHP\s*\d", attrs) else "ST (B16)"
    if t < 0:
        raise Unsupported("source: stat block has no Traits list")
    end = SECTION_END.search(block, t + 7)
    traits = split_top(block[t + 7:end.start() if end else len(block)])
    skills_m = re.search(r"Skills:(.*?)(?:\.\s|\.$|$)", block)
    skills = skills_m[1] if skills_m else ""

    def skill(pattern):
        found = sorted({int(x) for x in re.findall(pattern, skills)})
        return found

    brawling = skill(r"Brawling\s*-\s*(\d+)")
    innate_skill = skill(r"Innate Attack\s*(?:\([^)]*\))?\s*-\s*(\d+)")
    names = {head_and_params(x)[0].casefold() for x in traits}
    dodge_m = re.search(r"\bDodge:?\s*(\d+)", attrs)
    if dodge_m:
        dodge, dodge_from = int(dodge_m[1]), "printed"
        fd = _num(f.get("Dodge"))
        if fd is not None and fd != dodge:
            raise Unsupported("source: printed Dodge differs from the Codex field", f"{dodge} vs {fd}")
    else:
        sp = re.search(r"\bSpeed\s*(\d+)(?:\.\d+)?", attrs)
        if not sp:
            raise Unsupported("source: neither Dodge nor Basic Speed legible")
        dodge = int(sp[1]) + 3 + (1 if "combat reflexes" in names else 0)
        dodge_from = "Basic Speed + 3" + (" + Combat Reflexes" if "combat reflexes" in names else "")
    dr, striking, extra = 0, 0, 0
    attacks, blocked = [], []
    for item in traits:
        head, params = head_and_params(item)
        low = head.casefold()
        key = (low + (f" ({params.casefold()})" if params else "")).strip()
        m_dr = re.fullmatch(r"DR\s*\+?(\d+)", head)
        if m_dr:
            if params:
                omitted.append(f"DR {m_dr[1]} with a limitation (not applied)")
            else:
                dr += int(m_dr[1])
            continue
        m_ss = re.fullmatch(r"Striking ST\s*\+?(\d+)", head)
        if m_ss:
            if params:
                omitted.append(f"Striking ST {m_ss[1]} with a limitation (not applied)")
            else:
                striking += int(m_ss[1])
            continue
        m_ea = re.fullmatch(r"Extra Attacks?\s*(\d+)", head)
        if m_ea:
            if params:
                omitted.append("Extra Attack with a limitation (not applied)")
            else:
                extra += int(m_ea[1])
            continue
        if key in NATURAL or (low in NATURAL and not params):
            attacks.append(dict(trait=NATURAL.get(key) or NATURAL[low]))
            continue
        if low in NATURAL or low == "teeth" and params:
            blocked.append("needs primitive: natural weapon modifier")
            omitted.append(f"{trait_label(head)} with modifiers (not applied)")
            continue
        if low in NATURAL_UNSUPPORTED:
            blocked.append(NATURAL_UNSUPPORTED[low])
            omitted.append(f"{trait_label(head)}: {NATURAL_UNSUPPORTED[low]}")
            continue
        m_in = re.fullmatch(r"([A-Za-z ]+?) Attack\s+(\d+)d(?:\s*([+-])\s*(\d+))?", head)
        if m_in:
            kind = m_in[1].casefold()
            if kind in INNATE_OTHER:
                blocked.append(INNATE_OTHER[kind])
                omitted.append(f"{trait_label(head)}: {INNATE_OTHER[kind]}")
                continue
            if kind not in INNATE:
                blocked.append("innate attack idiom: " + kind)
                omitted.append(f"{trait_label(head)}: unrecognized damage type")
                continue
            if params and (re.search(r"[,;]", params) or not re.fullmatch(r"[A-Z][A-Za-z' ]+", params)
                           or params.casefold() in INNATE_MODIFIERS):
                blocked.append("needs primitive: innate attack modifier")
                omitted.append(f"{trait_label(head)} with modifiers (not applied)")
                continue
            adds = int(m_in[4] or 0) * (-1 if m_in[3] == "-" else 1)
            attacks.append(dict(innate=kind, dice=int(m_in[2]), adds=adds))
            continue
        omitted.append(trait_label(head))
    if not attacks:
        if blocked:
            raise Unsupported(sorted(blocked)[0], "; ".join(sorted(set(omitted))))
        if brawling:
            raise Unsupported("source: Brawling skill but no natural weapon trait "
                              "(punch or kick needs the body plan)")
        raise Unsupported("source: no natural weapon or innate attack trait in the stat block")
    for a in attacks:
        if "trait" in a:
            if brawling:
                a.update(skill=brawling[-1], skill_from="Brawling")
            else:
                a.update(skill=dx, skill_from="DX")
        else:
            if len(innate_skill) == 1:
                a.update(skill=innate_skill[0], skill_from="Innate Attack")
            else:
                a.update(skill=dx - 4, skill_from="DX-4 (Innate Attack default)")
    return dict(st=st, dx=dx, iq=iq, ht=ht, hp=hp, hp_from=hp_from, dodge=dodge,
                dodge_from=dodge_from, dr=dr, striking_st=striking, extra_attack=extra,
                attacks=attacks, omitted=sorted(set(omitted)))


# Single-word 4e attack modifiers that are not attack labels.
INNATE_MODIFIERS = {"aura", "cone", "jet", "malediction", "emanation", "melee attack",
                    "area effect", "explosion", "follow-up", "blood agent", "contact agent",
                    "cyclic", "homing", "overhead", "underwater", "always on", "nuisance effect"}


# ---------------------------------------------------------------------------
# GURPS 3e spells
# ---------------------------------------------------------------------------

DAMAGE = re.compile(
    r"\b(?:does|do)\s+\(?(\d+)\s*(?:d\b|die\b|dice\b)\s*(?:([+-])\s*(\d+))?\s*"
    r"(?:(crushing|impaling|cutting|burning)\s+)?damage\s+for\s+each\s+"
    r"(?:point(?:\s+of\s+energy)?|energy\s+point)\b", re.I)
COST = re.compile(r"Cost:\s*(?:Any amount\s+)?(?:from\s+)?(\d+)\s*(?:to|-)\s*(\d+)", re.I)
MAX = re.compile(r"\bMax\.?\s*(\d+)\b")
QUICK_CAST = ("1 to 3 seconds", "1 for each point of energy used", "1 second per energy point")


def _cast_time(f):
    t = (f.get("time_to_cast") or "").strip()
    return t


def spell(row):
    """Numbers for a GURPS 3e spell row; raises Unsupported."""
    f = row.get("f") or {}
    text = flat(row.get("full"))
    cls = (f.get("spell_class") or "").strip()
    resist = (f.get("resist") or "").strip().rstrip(".")
    cast = _cast_time(f)
    dmg = DAMAGE.search(text)
    jet = bool(re.search(r"range in hexes is equal to the (?:number of dice|energy)"
                         r"|Range is equal to the number of dice", text, re.I))
    if cls == "Missile" or (cls == "Regular" and jet):
        if re.search(r"\b(?:adjacent|nearby) hexes\b", text):
            raise Unsupported("needs primitive: explosion (damage in adjacent hexes)")
        if re.search(r"\bknockback\b", text, re.I):
            raise Unsupported("needs primitive: knockback-only damage")
        if re.search(r"\b(?:causes no injury|does no damage)\b", text, re.I):
            raise Unsupported("needs primitive: non-damaging jet or missile effect")
        if resist:
            raise Unsupported(translate.resisted_gap(row.get("name"), f), resist)
        if not dmg:
            raise Unsupported("source: damage formula is not dice per energy point",
                              f"{cls} spell")
        cost = COST.search(text)
        if not cost:
            raise Unsupported("source: no energy range in the cost")
        lo, hi = int(cost[1]), int(cost[2])
        if not 1 <= lo <= hi <= 10:
            raise Unsupported("source: energy range implausible", f"{lo}-{hi}")
        if cast and not any(cast.casefold().startswith(q.casefold()) for q in QUICK_CAST):
            # A fixed multi-second casting is in the engine (rule "seconds");
            # this parser has no jet or missile row that needs it yet.
            raise Unsupported(translate.casting_gap(cast.casefold()), cast.rstrip("."))
        word = (dmg[4] or "").casefold()
        explicit = re.search(r"\bdoes (crushing|impaling|cutting) damage\b", text, re.I)
        if word in PHYSICAL_WORDS or explicit:
            kind = None
            word = word or explicit[1].casefold()
        elif word == "burning":
            kind = "fire"
        elif re.search(r"\blightning\b", text, re.I):
            kind, word = "electricity", "lightning"
        elif re.search(r"\b(?:fire|flame)\b", text, re.I):
            kind, word = "fire", "fire"
        else:
            raise Unsupported("source: damage type not stated")
        adds = int(dmg[3] or 0) * (-1 if dmg[2] == "-" else 1)
        entry = dict(kind="jet" if jet and cls != "Missile" else "missile",
                     dice=int(dmg[1]), adds=adds, damage_kind=kind, damage_word=word,
                     energy=[lo, hi])
        if entry["kind"] == "missile":
            mx = MAX.search(text)
            if not mx:
                raise Unsupported("source: missile without a stated Max range")
            entry["max_range"] = int(mx[1]) * 3
            entry["cast"] = ("1 to 3 seconds" if not cast or cast.startswith("1 to 3")
                             else "1 second per energy point")
        else:
            entry["cast"] = "1 second"
        return entry
    if dmg:
        if resist:
            raise Unsupported(translate.resisted_gap(row.get("name"), f), resist)
        if re.search(r"\binanimate objects only\b", text, re.I):
            raise Unsupported("source: damages inanimate objects only")
        if re.search(r"\bdamage resistance protects\b|\bnor damage resistance\b", text, re.I):
            raise Unsupported("needs primitive: damage ignoring DR")
        raise Unsupported("needs primitive: touch or area damage spell", cls or "no class")
    if cls == "Information":
        raise Unsupported("needs primitive: information spell (no combat state)")
    if cls == "Enchantment":
        raise Unsupported("needs primitive: enchantment (item creation)")
    if cls == "Blocking":
        raise Unsupported("needs primitive: blocking spell (cast as an active defense)")
    if cls == "Special":
        raise Unsupported("source: Special spell class (effect only in description)")
    cost = (f.get("cost") or "")
    m = re.search(r"for (?:every|each) point of (ST|DX|IQ|HT)\b", cost)
    if m:
        raise Unsupported(translate.attribute_gap(m[1]))
    if re.search(r"\bfor (?:every|each) point of (?:increase|reduction)\b", cost):
        raise Unsupported("needs primitive: GURPS sense or attribute modifier")
    if cast and re.search(r"\b(minute|hour|day|week)s?\b", cast, re.I):
        raise Unsupported(translate.casting_gap(cast.casefold()), cast.rstrip("."))
    if resist:
        # The quick contest is in the engine: the tag names what the row
        # still needs (codex_gurps3e_lib/translate.resisted_gap).
        raise Unsupported(translate.resisted_gap(row.get("name"), f), resist)
    if cls == "Area":
        raise Unsupported(translate.AREA_GAP)
    if not cls:
        raise Unsupported("source: no spell class")
    raise Unsupported("source: effect only in description", f"{cls} spell, no damage or modifier formula")


# ---------------------------------------------------------------------------
# GURPS 3e magic items
# ---------------------------------------------------------------------------

UNKNOWN = re.compile(r"\b(?:unknown|un- known|secret|natural magic)\b", re.I)
KINDS = (
    (re.compile(r"\b(?:Accuracy|Puissance)\b"), "needs primitive: weapon enchantment without a structured base weapon"),
    (re.compile(r"\b(?:Deflect|Fortify|Shield|Armor)\b"), "needs primitive: PD/DR enchantment (bonus stated only in prose)"),
    (re.compile(r"\b(?:Might|Vigor|Dexterity|Wisdom|Lend ST|Lend Strength|Lend Health|Lend Skills?)\b"),
     "needs primitive: GURPS attribute or skill modifier (no approved conversion to the d20 "
     "ability-score or skill modifier)"),
    (re.compile(r"\bGolem\b"), "needs primitive: animated servant (Golem)"),
    (re.compile(r"\b(?:Power|Powerstone|Draw Power)\b"), "needs primitive: mana reserve (Power enchantment)"),
)


def components(field):
    text = flat(field).rstrip(".")
    return [c.strip().rstrip(".") for c in re.split(r"[,;]", text) if c.strip()]


def item(row, converted_spells):
    """Spell names an item casts, if every component converts; raises Unsupported."""
    f = row.get("f") or {}
    field = (f.get("component_spells") or "").strip()
    if not field:
        raise Unsupported("source: no component spells listed")
    if UNKNOWN.search(field):
        raise Unsupported("source: component spells unknown or secret")
    parts = components(field)
    if all(p in converted_spells for p in parts):
        return dict(casts=parts)
    if re.search(r"\b(?:variant|hypothetical|hy- pothetical)\b", field, re.I):
        raise Unsupported("source: variant or hypothetical component spell")
    for pattern, tag in KINDS:
        if pattern.search(field):
            raise Unsupported(tag)
    raise Unsupported("needs primitive: enchanted-item effect with no structured values",
                      ", ".join(p for p in parts[:3] if len(p) <= 40) or None)
