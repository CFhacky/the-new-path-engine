"""Parse a 3.5 Monster Manual style stat block into an engine fight card.

Three printed layouts occur in the Codex creature rows:

* the MM1-MM3 / Fiend Folio / ELH block: "Hit Dice: 4d10 (22 hp)",
  "Armor Class: 19 (...), touch 12, flat-footed 18", "Full Attack: 2 claws +5
  melee (1d4+1) and bite +0 melee (1d6)", and in the 3.0 books a separate
  "Damage:" field naming each attack's dice and no base attack (derived from
  the Hit Dice and the type, 3.0 MM table 1-1, and listed under omitted);
* the MM4/MM5/Fiendish Codex block: "hp 60 (8 HD)", "AC 19, touch 12,
  flat-footed 17", "Melee mwk longsword +12/+7 (1d8+3/19-20)";
* a 5e-format block printed in a 3.5-labelled third-party book ("Hit Points
  44 (8d8+8)", "Melee Weapon Attack: +5 to hit"), converted by fifth.py with
  the 5e import's idioms when the caller passes that module.

Only stat-block fields are read. The card copies the printed totals: hit
points, AC, touch AC, initiative, base attack, saves, ability scores, spell
resistance, energy resistance and immunity from the stat-block lines, land
speed and reach. Attacks become ``profile`` effects with the printed attack
bonus (iteratives as offsets, "2 claws" as two swings), the printed damage
dice and bonus, threat range and multiplier, an energy damage type and energy
riders ("plus 1d6 fire"). The first melee "Attack" entry is a main-action
rule; the first melee "Full Attack" alternative is a full-round rule. A ranged
weapon attack becomes a ranged profile whose maximum range is ten range
increments (five if thrown) of the named weapon in the SRD weapon table the
caller passes (D35E's weapon records); a ranged attack naming no known weapon
is left out.

A breath weapon is read from its fixed phrase ("60-foot cone ... 12d6 fire
... Reflex DC 24 half"). A rolled recharge ("once every 1d4 rounds") is the
engine's rolled lock (rule "recharge": {"rounds": "1d4"}, abilities.
validate_recharge, after PRC8 prc_inc_breath.nss:233-243). Any other usage (a
fixed number of rounds, uses per day, or none printed) is spent from a
once-per-encounter pool, as on the reviewed force-dragon sheet, and the usage
is listed under omitted.

Scanned books misread digits. A block is refused (with a "source:" gap) when
its AC components do not sum to the total, a save is far above 2 + HD/2 plus
the best ability modifier, the base attack exceeds the Hit Dice, or two stat
columns are printed side by side; an attack whose bonus is far above base
attack plus the best modifier is left out.

Everything else in the block (special attacks and qualities, DR, spells,
non-energy riders) is listed under the card's ``omitted``.
"""

from collections import Counter
import re

from . import ocr
try:
    from .. import _alignment as alignments
except ImportError:  # pragma: no cover - script use
    import _alignment as alignments


class Unsupported(ValueError):
    def __init__(self, tag, detail=""):
        super().__init__(tag + (f": {detail}" if detail else ""))
        self.tag = tag
        self.detail = detail


# A DR value with its whole bypass: "5/cold iron", "10/magic and silver", "15/evil".
DR_VALUE = r"(\d+/[^\s;,]+(?:\s+iron)?(?:\s+(?:and|or)\s+[^\s;,]+(?:\s+iron)?)?)"
ENERGY = ("acid", "cold", "electricity", "fire", "sonic", "force")
ENERGY_ALIASES = {"electrical": "electricity", "lightning": "electricity", "electric": "electricity"}
# Damage dice against an alignment (abilities ALIGNED_DICE; owner ruling
# 2026-12-09, added before DR): the word names the damage, the dice land on
# the opposed alignment (DMG v3.5 p. 225: holy +2d6 against evil). A holy,
# unholy, axiomatic or anarchic weapon also counts as good, evil, lawful or
# chaotic against DR.
ALIGNED_AGAINST = {"holy": "evil", "good": "evil", "unholy": "good", "evil": "good",
                   "axiomatic": "chaotic", "lawful": "chaotic", "anarchic": "lawful",
                   "chaotic": "lawful"}
ALIGNED_COUNTS = {"holy": "good", "unholy": "evil", "axiomatic": "lawful", "anarchic": "chaotic"}
ALIGNED = set(ALIGNED_AGAINST)
ABILITY_WORDS = {"str", "dex", "con", "int", "wis", "cha", "strength", "dexterity",
                 "constitution", "intelligence", "wisdom", "charisma"}
NATURAL = {"bite", "claw", "slam", "gore", "sting", "tail", "tail slap", "tentacle", "wing",
           "hoof", "hooves", "talon", "rake", "pincer", "claw", "tusk", "horn", "butt", "kick",
           "stamp", "tongue", "arm", "fist", "head butt", "pseudopod", "hoof", "touch",
           "incorporeal touch", "tendril", "spike", "foreclaw", "pincers", "mandible",
           "stinger", "beak", "crush", "tail sweep", "punch", "headbutt", "tail lash", "lash",
           "feeler", "barb", "fin", "fang", "web", "whip"}
SCORES = ("str", "dex", "con", "int", "wis", "cha")
# Words after the dice that name hit point damage of no engine type: Book of
# Vile Darkness "vile" damage (ordinary damage that heals only by magic cast
# in a consecrated place) and the "corruption" of a ghost's corrupting touch
# (Draconomicon ghostly dragon). The dice are dealt as printed; what the word
# adds is listed under omitted.
PLAIN_DAMAGE = {
    "vile": "vile damage is dealt as ordinary damage (its limit on healing is not modelled)",
    "corruption": "corrupting touch damage is dealt as ordinary damage",
}
# Plausibility guards a hand-read page can answer (codex_dnd35_creature.py
# passes the names a private hand correction confirms): the printed value
# stands, and the card says so.
CONFIRMABLE = {
    "bab": "base attack above the Hit Dice",
    "saves": "save total above the usual ceiling for the Hit Dice",
}

OLD_LABELS = (
    "Hit Dice", "Initiative", "Speed", "Armor Class", "AC", "Base Attack/Grapple",
    "Base Attack/Crapple",
    "Base Attack", "Attack", "Attacks", "Full Attack", "Damage", "Space/Reach",
    "Face/Reach", "Special Attacks", "Special Qualities", "Saves", "Abilities", "Skills",
    "Feats", "Epic Feats", "Environment", "Climate/Terrain", "Organization",
    "Challenge Rating", "Treasure", "Alignment", "Advancement", "Level Adjustment",
)
NEW_LABELS = (
    "Init", "Languages", "AC", "hp", "Immune", "Resist", "SR", "Fort", "Weakness", "Speed",
    "Melee", "Ranged", "Space", "Base Atk", "Atk Options", "Special Actions",
    "Combat Gear", "Abilities", "SA", "SQ", "Feats", "Skills", "Possessions",
    "Advancement", "Spell-Like Abilities", "Spells Known", "Spells Prepared",
    "Power Points", "Psionic Powers", "Mount", "Hook",
)


# --------------------------------------------------------------------------
# Text normalisation and field extraction
# --------------------------------------------------------------------------

def normalise(text):
    text = text.replace("ﬁ", "fi").replace("ﬂ", "fl").replace(" ", " ")
    text = re.sub(r"<!--.*?-->", "\n", text)
    text = re.sub(r"(?m)^## \[PDF page \d+\].*$", "", text)
    # A dash before a digit is a minus sign; a lone em dash stays (a nonability).
    text = re.sub(r"[–—−‒](?=\s?\d)", "-", text)
    text = re.sub(r"-\s(?=\d)", "-", text)
    text = re.sub(r"\+ (?=\d)", "+", text)
    text = text.replace("×", "x").replace("’", "'")
    # A scanned "+" before a digit is often read as "«" (MM2, ELH scans).
    text = re.sub(r"«(?=\s?\d)", "+", text)
    # A broken fi/fl ligature leaves a space inside the word ("fl at-footed").
    text = re.sub(r"(?<=f[il]) (?=[a-z])", "", text)
    return text


def _flat(value):
    value = re.sub(r"(\w)-\n\s*(\w)", r"\1\2", value)
    return " ".join(value.split())


def fields(text, labels, colon):
    """{label: value} for the first occurrence of each label at a line start."""
    alt = "|".join(sorted((re.escape(x) for x in labels), key=len, reverse=True))
    sep = r":" if colon else r"(?=[\s:+(-])"
    pattern = re.compile(rf"(?m)^[ \t]*({alt}){sep}[ \t]*")
    hits = list(pattern.finditer(text))
    out = {}
    for k, m in enumerate(hits):
        end = hits[k + 1].start() if k + 1 < len(hits) else len(text)
        label = m.group(1)
        if label not in out:
            out[label] = clip(text[m.end():end])
    return out


def clip(value):
    """A field's value up to the first blank line after its content: a block
    whose next label is missing must not run on into the description."""
    m = re.search(r"\S[\s\S]*?(?=\n[ \t]*\n|\Z)", value)
    return m.group(0)[:600] if m else ""


# --------------------------------------------------------------------------
# Attacks
# --------------------------------------------------------------------------

def split_top(text, seps):
    """Split at any separator outside parentheses. Returns [(sep, part)]."""
    parts, depth, cur, i, prev = [], 0, [], 0, None
    low = text.lower()
    while i < len(text):
        ch = text[i]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
            if depth == 0:
                # ") Name +5" with no connector: a new size variant or option.
                rest = text[i + 1:]
                m = re.match(r"\*?\s+(?=(?:\d+\s+)?[A-Z+][^()]*?[+-]\d+)", rest)
                # "longbow (+1 Str bonus) +22/+17/+12 ranged": the parenthesis
                # is part of the weapon's name and its attack bonuses follow.
                if re.match(r"\s+[+-]\d+(?:\s*/\s*[+-]\d+)*\s+(?:melee|ranged)\b", rest):
                    m = None
                if m and "\n" not in m.group(0) and None in seps:
                    cur.append(ch)
                    parts.append((prev, "".join(cur)))
                    cur, prev = [], None
                    i += 1 + len(m.group(0))
                    continue
        if depth == 0:
            hit = None
            for sep in seps:
                if sep and low.startswith(sep, i):
                    hit = sep
                    break
            if hit:
                parts.append((prev, "".join(cur)))
                cur, prev = [], hit.strip() or hit
                i += len(hit)
                continue
        cur.append(ch)
        i += 1
    parts.append((prev, "".join(cur)))
    return [(s, p.strip(" ,;*")) for s, p in parts if p.strip(" ,;*")]


def alternatives(text):
    """The attack options in a Full Attack / Melee field: lists of attack
    items, split at "or", ";" and unseparated variants."""
    out, cur = [], []
    text = re.sub(r"(?:\s+(?:or|and)|[;,])\s*$", "", text.strip())
    for sep, part in split_top(text, (", or ", ", and ", " or ", ";", " and ", ", ", None)):
        if sep in ("or", ", or", ";", None) and cur:
            out.append(cur)
            cur = []
        cur.append(part)
    if cur:
        out.append(cur)
    return out


ITEM = re.compile(
    r"^(?:(?P<count>\d+)\s+)?(?P<name>.+?)\s+(?P<bonus>[+-]\d+(?:\s*/\s*[+-]\d+)*)"
    r"(?:\s+each)?(?:\s+(?P<mode>melee|ranged))?\*?(?:\s+(?P<touch>touch))?\*?\s*"
    r"(?:\((?P<dmg>.*)\))?\s*\*?$", re.I | re.S)


def parse_item(text, mode=None):
    text = text.strip()
    m = ITEM.match(text)
    if not m:
        if re.match(r"^swarm\b", text, re.I):
            raise Unsupported("swarm damage")
        if text in ("-", "") or text.startswith(("—", "None", "none")):
            raise Unsupported("source: no attack")
        raise Unsupported("source: attack entry not in stat-block form", text[:60])
    bonuses = [int(b) for b in re.split(r"\s*/\s*", m["bonus"])]
    return dict(count=int(m["count"] or 1), name=" ".join(m["name"].split()), bonuses=bonuses,
                mode=(m["mode"] or mode or "melee").lower(), touch=bool(m["touch"]),
                damage=m["dmg"])


def singular(name):
    n = name.lower().strip()
    n = re.sub(r"^(?:\+\d+\s+|mwk\s+|masterwork\s+)", "", n)
    if n.endswith("hooves"):
        return n[:-6] + "hoof"
    if n.endswith("ies"):
        return n[:-3] + "y"
    if n.endswith("es") and n[:-2].endswith(("ss", "sh", "ch", "x")):
        return n[:-2]
    if n.endswith("s") and not n.endswith("ss"):
        return n[:-1]
    return n


def damage_table(text):
    """{attack name: damage text} from a 3.0 "Damage:" field."""
    out = {}
    for _, part in split_top(_flat(text), (", ", ";", " and ")):
        m = re.match(r"^(.*?)\s+(\d+d\d+.*|\d+(?:\s.*)?)$", part)
        if m:
            out.setdefault(singular(m[1]), m[2])
    return out


DICE = re.compile(r"^(?P<n>[1-9]\d?)d(?P<s>[1-9]\d{0,3})(?P<b>[+-]\d+)?")


def energy_word(word):
    word = word.lower().strip(" .*")
    word = ENERGY_ALIASES.get(word, word)
    return word if word in ENERGY else None


def parse_damage(text, omitted, label):
    """(profile fields) from "1d8+3/19-20 plus 1d6 fire"."""
    raw = _flat(text).replace("—", "-")
    if re.search(r"see text|varies|special", raw, re.I) and not DICE.match(raw):
        raise Unsupported("source: damage only in text")
    pieces = [p.strip() for p in re.split(r"\s+(?:plus|and)\s+|,\s*", raw) if p.strip()]
    if not pieces:
        raise Unsupported("source: attack without damage")
    first = pieces[0]
    m = DICE.match(first)
    if not m:
        if re.match(r"^\d+\b", first):
            raise Unsupported("needs primitive: flat attack damage")
        raise Unsupported("source: damage only in text", first[:40])
    out = dict(dice=f"{m['n']}d{m['s']}", bonus=int(m["b"] or 0), critical=20, multiplier=2)
    rest = first[m.end():]
    crit = re.search(r"/\s*(\d+)\s*-\s*20", rest)
    if crit:
        out["critical"] = int(crit[1])
    mult = re.search(r"/\s*x\s*(\d)", rest, re.I)
    if mult:
        out["multiplier"] = int(mult[1])
    word = re.sub(r"/\s*(\d+\s*-\s*20|x\s*\d)", "", rest)
    word = re.sub(r"\((?:primary|secondary|off[- ]hand|each)\)|\bface/.*$", "", word,
                  flags=re.I).strip(" .*")
    if word:
        low = word.lower()
        if energy_word(low):
            out["damage_kind"] = energy_word(low)
        elif low in ("nonlethal", "subdual"):
            out["nonlethal_packets"] = ["base"]
        elif low.split()[0] in ABILITY_WORDS:
            raise Unsupported("needs primitive: natural attack that deals ability damage and no hit point damage")
        elif low.startswith(("negative", "positive")):
            raise Unsupported("needs primitive: attack damage type negative/positive energy")
        elif low in ("points", "damage", "pts.", "points of damage"):
            pass
        elif low in PLAIN_DAMAGE:
            omitted.append(f"{label}: {PLAIN_DAMAGE[low]}")
        else:
            raise Unsupported("attack damage type " + low.split()[0])
    riders, aligned, overcomes = [], [], []
    for piece in pieces[1:]:
        r = DICE.match(piece)
        word = piece[r.end():].strip(" .*").lower() if r else piece.lower()
        kind = energy_word(word.split()[0]) if r and word else None
        if r and kind:
            value = f"{r['n']}d{r['s']}" + (r["b"] or "")
            riders.append(dict(kind=kind, value=value))
        elif r and word.split()[:1] and word.split()[0] in ALIGNED:
            name = word.split()[0]
            aligned.append(dict(alignments=[ALIGNED_AGAINST[name]],
                                value=f"{r['n']}d{r['s']}" + (r["b"] or "")))
            if name in ALIGNED_COUNTS:
                overcomes.append(ALIGNED_COUNTS[name])
        elif r and word.split()[:1] and word.split()[0] in ABILITY_WORDS:
            omitted.append(f"{label}: {piece} (ability damage)")
        else:
            omitted.append(f"{label}: plus {piece}")
    if riders:
        out["riders"] = riders
    if aligned:
        if "damage_kind" in out:
            raise Unsupported("needs primitive: dice against an alignment on an energy attack")
        out["aligned_dice"] = aligned
    if overcomes:
        out["overcomes"] = sorted(set(overcomes))
    return out


WEAPON_WORDS = re.compile(
    r"\(\+\d+ str bonus\)|\+\d+|\b(?:mwk|masterwork|mighty|fine|diminutive|tiny|small|medium|"
    r"large|huge|gargantuan|colossal|flaming|frost|shock|icy|burst|seeking|distance|holy|"
    r"unholy|axiomatic|anarchic|keen|returning|thundering|bane|cold iron|silver(?:ed)?|"
    r"adamantine|darkwood)\b")


def weapon_range(name, ranges):
    """(max range in feet, increment) for a ranged weapon named in the block,
    from the SRD weapon table: ten increments for a projectile weapon, five
    for a thrown one."""
    base = " ".join(WEAPON_WORDS.sub(" ", name.lower()).split())
    base = singular(base) if base not in ranges else base
    for k in sorted(ranges, key=len, reverse=True):
        if base == k or base.endswith(" " + k):
            increment, thrown = ranges[k]
            if increment == STATED:
                return thrown, None
            return increment * (5 if thrown else 10), increment
    return None


STATED = "stated"
STATED_RANGE = re.compile(
    r"(?m)^([A-Z][A-Za-z' ]{2,30}?) \((?:Ex|Su|Sp)\):?([^\n]*(?:\n(?![A-Z][A-Za-z' ]{2,30} "
    r"\((?:Ex|Su|Sp)\))[^\n]*){0,3})")


def stated_ranges(text):
    """{attack name: (STATED, feet)} for a ranged natural attack whose ability
    paragraph states its range ("Light Ray (Ex): A lantern archon's light rays
    have a range of 30 feet.")."""
    out = {}
    for m in STATED_RANGE.finditer(text):
        r = re.search(r"\branges? of (\d+) (?:feet|ft\.?)", _flat(m[2]))
        if r:
            out[singular(m[1].strip().lower())] = (STATED, int(r[1]))
    return out


def profile(item, damage_text, omitted, ranges=None):
    label = item["name"]
    reach = None
    if item["mode"] != "melee":
        reach = weapon_range(label, ranges or {})
        if reach is None:
            raise Unsupported("ranged attack: weapon range not known")
    if damage_text is None:
        raise Unsupported("source: attack without damage")
    effect = dict(op="profile", accuracy=item["bonuses"][0])
    effect.update(parse_damage(damage_text, omitted, label))
    first = item["bonuses"][0]
    swings = [b - first for b in item["bonuses"]] * item["count"]
    if len(swings) > 64:
        raise Unsupported("more than 64 swings with one profile")
    effect["offsets"] = swings
    if item["touch"]:
        effect["touch"] = True
    base = singular(label)
    if reach is not None:
        effect.update(ranged=True, max_range=reach[0])
        note = (f"{label}: range increment {reach[1]} ft. penalties are not modelled"
                if reach[1] else f"{label}: range {reach[0]} ft. as its ability text states")
        if note not in omitted:
            omitted.append(note)
    elif base in NATURAL or base.split()[-1:] and base.split()[-1] in NATURAL:
        effect["power_category"] = "natural"
    order = ["op", "accuracy", "dice", "bonus", "critical", "multiplier", "damage_kind",
             "nonlethal_packets", "riders", "aligned_dice", "overcomes", "touch", "power_category",
             "ranged", "max_range",
             "offsets"]
    return {k: effect[k] for k in order if k in effect}


def attack_rule(items, damage, omitted, gaps, *, full, limit=None, ranges=None, mode=None):
    """A rule from one attack alternative, or None when nothing converts."""
    effects = []
    for item in items:
        try:
            parsed = parse_item(item, mode)
        except Unsupported as exc:
            gaps[exc.tag] += 1
            omitted.append(f"attack entry: {exc.tag}")
            continue
        dmg = parsed["damage"]
        if dmg is None and damage:
            dmg = damage.get(singular(parsed["name"]))
            if dmg is None:
                for k, v in damage.items():
                    if singular(parsed["name"]).endswith(k) or k.endswith(singular(parsed["name"])):
                        dmg = v
                        break
        try:
            effect = profile(parsed, dmg, omitted, ranges)
            if limit is not None and max(parsed["bonuses"]) > limit:
                raise Unsupported("source: implausible attack bonus (OCR)")
        except Unsupported as exc:
            gaps[exc.tag] += 1
            omitted.append(f"{parsed['name']}: {exc.tag}")
            continue
        if not full:
            effect["offsets"] = [0]
        effects.append((parsed["name"], effect))
    return effects


# --------------------------------------------------------------------------
# Defences and the rest of the block
# --------------------------------------------------------------------------

def resistances(text, resistance, omitted, gaps):
    t = _flat(text).lower()
    t = t.replace("electrical", "electricity")
    kinds = "|".join(ENERGY + ("lightning",))
    for m in re.finditer(rf"resistance to ((?:(?:{kinds}) \d+(?:,? and |, | )?)+)", t):
        for k, v in re.findall(rf"({kinds}) (\d+)", m[1]):
            resistance.setdefault(energy_word(k), int(v))
    for k, v in re.findall(rf"\b({kinds}) resistance (\d+)", t):
        resistance.setdefault(energy_word(k), int(v))
    for m in re.finditer(rf"immun(?:e|ity) to ((?:(?:{kinds})(?:,? and |, | )?)+)", t):
        for k in re.findall(rf"{kinds}", m[1]):
            resistance[energy_word(k)] = "immune"
    for k in re.findall(rf"\b({kinds}) immunity", t):
        resistance[energy_word(k)] = "immune"


def new_resists(resist, immune, resistance):
    kinds = "|".join(ENERGY + ("lightning",))
    for k, v in re.findall(rf"\b({kinds}) (\d+)", _flat(resist or "").lower()):
        resistance.setdefault(energy_word(k), int(v))
    for k in re.findall(rf"\b({kinds})\b", _flat(immune or "").lower()):
        resistance[energy_word(k)] = "immune"


def signed(pattern, text, what):
    m = re.search(pattern, text)
    if not m:
        raise Unsupported(f"source: {what} not in stat-block form")
    return int(m[1].replace(" ", ""))


def ability_scores(text):
    t = _flat(text)
    out, missing = {}, []
    for k in SCORES:
        m = re.search(rf"\b{k}\.?\s*(\d+|-|—|–)", t, re.I)
        if not m:
            raise Unsupported("source: ability scores not in stat-block form")
        if m[1].isdigit():
            out[k] = int(m[1])
        else:
            missing.append(k)
    return out, missing


# 3.0 base attack by type (3.0 MM table 1-1): full, three-quarters or half
# of the Hit Dice. A 3.0 block prints only attack totals.
TYPE_BAB = {"aberration": 3, "animal": 3, "beast": 3, "construct": 3, "dragon": 4,
            "elemental": 3, "fey": 2, "giant": 3, "humanoid": 3, "magical beast": 4,
            "monstrous humanoid": 4, "ooze": 3, "outsider": 4, "plant": 3,
            "shapechanger": 4, "undead": 2, "vermin": 3, "deathless": 3}
SIZES = r"(?:fine|diminutive|tiny|small|medium(?:-size)?|large|huge|gargantuan|colossal)"


def derived_bab(text, hd):
    types = "|".join(sorted(TYPE_BAB, key=len, reverse=True))
    m = re.search(rf"\b{SIZES}\s+({types})\b", text[:400], re.I)
    if not m:
        raise Unsupported("source: no base attack and no creature type in the stat block")
    return hd * TYPE_BAB[m[1].lower()] // 4


SPEED = re.compile(r"(\d+)\s*ft")


DICE_ROUNDS = re.compile(r"[1-9]d[1-9][0-9]?")


def breath_weapon(text, omitted, gaps):
    """An energy rule from the "Breath Weapon (Su)" paragraph, or None."""
    m = re.search(r"(?s)\bBreath Weapon \((?:Su|Ex)\):?(.{0,700}?)(?=\n[A-Z][A-Za-z' ]{2,40} "
                  r"\((?:Su|Ex|Sp)\)|\Z)", text)
    if not m:
        return None
    body = _flat(m[1])
    cone = re.search(r"(\d+)[- ](?:foot|ft\.?)[- ]cone", body)
    line = re.search(r"(\d+)[- ](?:foot|ft\.?)[- ]line", body)
    dmg = re.search(rf"(\d+d\d+(?:[+-]\d+)?)\s+(?:points of\s+)?({'|'.join(ENERGY)}|electrical|lightning)\b",
                    body, re.I)
    save = (re.search(r"(Reflex|Fortitude|Will)\s+(?:save\s+)?\(?DC (\d+)\)?\s*(half|negates)?", body)
            or re.search(r"DC (\d+)\)?\s+(Reflex|Fortitude|Will)\s+(half|negates)?", body))
    if not ((cone or line) and dmg and save):
        tag = "breath weapon: not a cone of energy damage"
        gaps[tag] += 1
        omitted.append("breath weapon: " + tag)
        return None
    if save.group(1).isdigit():
        dc, kind, outcome = int(save[1]), save[2], save[3]
    else:
        kind, dc, outcome = save[1], int(save[2]), save[3]
    if (outcome or "").lower() != "half":
        gaps["breath weapon: save outcome other than half"] += 1
        omitted.append("breath weapon: save outcome other than half")
        return None
    effect = dict(op="energy", value=dmg[1], kind=energy_word(dmg[2]), target="other",
                  save={"Reflex": "ref", "Fortitude": "fort", "Will": "will"}[kind], dc=dc,
                  half=True, **({"cone": int(cone[1])} if cone else {"line": int(line[1])}))
    rule = dict(time="main", needs_sight=True, cost={"breath": 1}, effects=[effect])
    usage = re.search(r"(?:once )?every (\d+d\d+|\d+) rounds?|(\d+)/day|once per day|"
                      r"(\d+) times per day", body)
    if usage and usage[1] and DICE_ROUNDS.fullmatch(usage[1]):
        del rule["cost"]
        rule["recharge"] = dict(rounds=usage[1])
        return rule
    omitted.append("breath weapon recharge "
                   + (usage[0] if usage else "(not stated)")
                   + " is not modelled; used at most once per encounter")
    gaps["breath weapon: no rolled recharge printed (spent once per encounter)"] += 1
    return rule


def special_list(text):
    t = _flat(text or "")
    if t in ("", "-", "—"):
        return []
    # Feature names only: an item long enough to be running text is not listed.
    return [p for _, p in split_top(t, (", ", ";"))
            if len(p) <= 45 and len(p.split()) <= 6 and ". " not in p]


def bare_armor_class(ac_text, kind):
    """(AC, touch AC) for a 3.0 "AC: 35 (-2 size, +4 Dex, +3 deflection, +20
    insight)" line, which prints the total and its components and no touch or
    flat-footed value (Epic Level Handbook, Deities and Demigods). Touch AC
    is the total less the armor, shield and natural armor components
    (columns.touch_of, the rule the column splitter checks printed touch
    values with). Read only when every component is signed and they sum to
    the total, so a misread digit cannot pass."""
    from . import columns
    m = re.match(r"(\d+)\s*\(([^)]*)\)\s*$", ac_text)
    if not m or kind != "old" or re.search(r"touch|flat", ac_text, re.I):
        raise Unsupported("source: armor class not in stat-block form")
    comps = [c.strip() for c in m[2].split(",") if c.strip()]
    values = [re.match(r"^([+-]\d+)\s+\S", c) for c in comps]
    touch = columns.touch_of(m[2])
    if not comps or not all(values) or touch is None:
        raise Unsupported("source: armor class not in stat-block form")
    if 10 + sum(int(v[1]) for v in values) != int(m[1]):
        raise Unsupported("source: AC components disagree with the total (OCR)")
    return int(m[1]), touch


# --------------------------------------------------------------------------
# The card
# --------------------------------------------------------------------------

def layout(text):
    if re.search(r"(?m)^\s*Hit Dice:", text):
        return "old"
    if re.search(r"(?m)^\s*hp \d+ \(\d+ HD\)", text):
        return "new"
    if re.search(r"Hit Points \d+ \(\d+d\d+", text) and "Weapon Attack:" in text:
        return "5e"
    return None


def mode_of(alt, mode=None):
    for item in alt:
        try:
            return parse_item(item, mode)["mode"]
        except Unsupported:
            continue
    return None


def block_alignment(text, f, kind):
    """The block's alignment (scripts/importers/_alignment.py): the old
    format's "Alignment:" line, or the abbreviation that opens the later
    format's type line ("Always CE Large outsider (chaotic, evil)"); None
    when the block names no single one."""
    if kind == "old":
        return alignments.from_text(_flat(f.get("Alignment", "")))
    found = {alignments.from_code(m[1]) for m in re.finditer(
        rf"(?m)^[ \t]*(?:(?:Always|Usually|Often)[ \t]+)?(LG|NG|CG|LN|N|CN|LE|NE|CE)"
        rf"[ \t]+(?i:{SIZES})\b", text)}
    return found.pop() if len(found) == 1 else None


def parse(text, name, dnd5e=None, ranges=None, confirmed=(), base_attack=None):
    """(card, actor settings, gap counter) for one Codex creature row. A
    5e-format block converts only when the 5e import module is passed. A
    block refused for a source defect is read once more with the checked
    sign-misread fixes of ocr.py. ``confirmed`` names the plausibility
    guards (CONFIRMABLE) a hand reading of the printed page has answered for
    this text: the printed value is kept and listed under omitted.
    ``base_attack`` is the base attack a hand reading works out from the
    page for a 3.0 block that prints none and whose Hit Dice are class
    levels, which the type table does not cover (MM2's sample half-golems
    are 1st-level fighters, Hit Dice and attacks "same as character": +1,
    where the table gives a 1 HD construct +0)."""
    unknown = set(confirmed) - set(CONFIRMABLE)
    if unknown:
        raise ValueError("unknown confirmed guard: " + ", ".join(sorted(unknown)))
    if base_attack is not None and (isinstance(base_attack, bool)
                                    or not isinstance(base_attack, int) or base_attack < 0):
        raise ValueError("base_attack must be a whole number from 0 up")
    try:
        return _parse(text, name, dnd5e, ranges, False, confirmed, base_attack)
    except Unsupported as exc:
        if not exc.tag.startswith("source:"):
            raise
        try:
            return _parse(text, name, dnd5e, ranges, True, confirmed, base_attack)
        except Unsupported:
            raise exc from None


def hit_dice(text):
    """The Hit Dice a "Hit Dice:" value counts: every dice group before the
    hit point total, so racial dice and class levels add up ("3d8+3 plus
    6d8+6 (49 hp)" is 9 HD, "6d8+6d8+72 (126 hp)" is 12). A fraction
    ("1/2 d8") counts as 1."""
    groups = re.findall(r"(\d+(?:/\d+)?)\s*d\s*\d+", text)
    return sum(1 if "/" in g else int(g) for g in groups)


def _parse(text, name, dnd5e, ranges, fix_ocr, confirmed=(), base_attack=None):
    if not text or not text.strip():
        raise Unsupported("source: no full text")
    text = normalise(text)
    stated = stated_ranges(text)
    if stated:
        ranges = dict(ranges or {}, **stated)
    kind = layout(text)
    if base_attack is not None and kind in ("5e", "new"):
        # Those layouts print their own base attack or need none.
        raise Unsupported("source: a hand reading states a base attack that the block "
                          "prints itself")
    if kind == "5e":
        if dnd5e is None:
            raise Unsupported("source: 5e-format stat block in a 3.5 book")
        from . import fifth
        return fifth.parse(text, name, dnd5e)
    omitted, gaps = [], Counter()
    fixes = []
    if kind is None:
        from . import inline, positional
        relabelled = positional.relabel(text)
        if relabelled is not None:
            omitted.append("stat-block labels restored by position (the scan lost the label "
                           "column); special attacks are read with the special qualities")
        else:
            relabelled = inline.relabel(text)
            if relabelled is None:
                raise Unsupported("source: stat-block labels unreadable (OCR or layout)")
            omitted.append("read from a one-paragraph NPC stat block (the first in the row)")
        text, kind = relabelled, "old"
    if kind == "old":
        from . import columns
        chosen = columns.choose(text, name)
        if chosen is not None:
            text, note = chosen
            omitted.append(note or "side-by-side block: the column the row's heading names")
        f = fields(text, OLD_LABELS, True)
        hd_m = re.search(r"(\d+(?:/\d+)?)\s*d\s*(\d+)[^(]*\(\s*(?:(\d+)\s*hp\b|hp\s+(\d+))",
                         _flat(f["Hit Dice"]))
        if not hd_m:
            raise Unsupported("source: hit dice not in stat-block form")
        if len(re.findall(r"\bhp\b", f["Hit Dice"])) > 1 or len(
                re.findall(r"\btouch\b", f.get("Armor Class", f.get("AC", "")))) > 1:
            raise Unsupported("source: side-by-side variant columns")
        hd = hit_dice(hd_m[0])
        hp = int(hd_m[3] or hd_m[4])
        init_text = _flat(f.get("Initiative", ""))
        if fix_ocr:
            init_text = ocr.initiative(init_text, f.get("Abilities", ""), fixes)
        init = signed(r"^\s*([+-]\s?\d+)", init_text, "initiative")
        ac_text = _flat(f.get("Armor Class", f.get("AC", "")))
        base = (f.get("Base Attack/Grapple") or f.get("Base Attack/Crapple")
                or f.get("Base Attack"))
        if base is not None and base_attack is not None:
            raise Unsupported("source: a hand reading states a base attack that the block "
                              "prints itself")
        if base is None and base_attack is not None:
            # The page, not its block, gives the base attack: the Hit Dice
            # are class levels (hand reading; see parse).
            bab = base_attack
            omitted.append("base attack +%d stated by the hand reading of the page (3.0 block "
                           "prints none; its %d HD are class levels, which the type table does "
                           "not cover)" % (bab, hd))
        elif base is None:
            if len(re.findall(r"\d\s*d\s*\d", hd_m[0])) > 1:
                # Racial dice plus class levels: the type table covers only the
                # first, and a 3.0 block does not name a base attack.
                raise Unsupported("source: no base attack printed for a 3.0 block with class "
                                  "Hit Dice (the type table gives racial Hit Dice only)")
            bab = derived_bab(text, hd)
            omitted.append("base attack +%d derived from %d HD and the creature type (3.0 block "
                           "prints none)" % (bab, hd))
        else:
            if fix_ocr:
                base = ocr.base_attack(_flat(base), fixes)
            bab = signed(r"^\s*([+-]\d+)", _flat(base), "base attack")
        attack_text = f.get("Attack") or f.get("Attacks") or ""
        ranged_text = ""
        full_text = f.get("Full Attack") or attack_text
        damage_field = f.get("Damage")
        if fix_ocr:
            attack_text = ocr.damage_dice(ocr.attack_bonuses(_flat(attack_text), fixes), fixes)
            full_text = ocr.damage_dice(ocr.attack_bonuses(_flat(full_text), fixes), fixes)
            if damage_field:
                damage_field = ocr.damage_dice(_flat(damage_field), fixes)
        damage = damage_table(damage_field) if damage_field else {}
        reach_text = _flat(f.get("Space/Reach") or f.get("Face/Reach") or "")
        rm = re.search(r"/\s*(\d+)\s*ft", reach_text)
        reach = int(rm[1]) if rm else 5
        saves_text = _flat(f.get("Saves", ""))
        scores, missing = ability_scores(f.get("Abilities", ""))
        speed_text = _flat(f.get("Speed", ""))
        sa, sq = f.get("Special Attacks", ""), f.get("Special Qualities", "")
        resistance = {}
        resistances(sq, resistance, omitted, gaps)
        sr_m = re.search(r"(?:spell resistance|\bSR)\s+(\d+)", _flat(sq), re.I)
        dr_m = re.findall(r"(?:damage reduction|\bDR)\s+" + DR_VALUE, _flat(sq), re.I)
    else:
        f = fields(text, NEW_LABELS, False)
        hpf = _flat(f["hp"])
        hp_m = re.match(r"(\d+) \((\d+) HD\)", hpf)
        hp, hd = int(hp_m[1]), int(hp_m[2])
        init = signed(r"^\s*([+-]\d+)", _flat(f.get("Init", "")), "initiative")
        ac_text = _flat(f.get("AC", ""))
        base = f.get("Base Atk")
        if base is None:
            raise Unsupported("source: no base attack in the stat block")
        bab = signed(r"^\s*([+-]\d+)", _flat(base), "base attack")
        attack_text = None
        full_text = f.get("Melee") or ""
        if not full_text and f.get("Ranged"):
            full_text = ""
        damage = {}
        rm = re.search(r"Reach (\d+) ft", _flat(f.get("Space", "")))
        reach = int(rm[1]) if rm else 5
        saves_text = _flat(f.get("Fort", "") and "Fort " + f["Fort"])
        scores, missing = ability_scores(f.get("Abilities", ""))
        speed_text = _flat(f.get("Speed", ""))
        sa = (f.get("SA") or "") + (", " + f["Atk Options"] if f.get("Atk Options") else "")
        sq = f.get("SQ", "")
        resistance = {}
        new_resists(f.get("Resist"), f.get("Immune"), resistance)
        defence = " ".join([hpf, _flat(f.get("Immune", "")), _flat(f.get("Resist", ""))]
                           + (["SR " + _flat(f["SR"])] if f.get("SR") else []))
        sr_m = re.search(r"\bSR\s+(\d+)", defence)
        dr_m = re.findall(r"\bDR\s+" + DR_VALUE, defence)
        ranged_text = _flat(f.get("Ranged") or "")
    # Touch AC can be negative (Colossal, Dex 4 animated object: "touch -1"),
    # which the engine cannot hold yet: such a block is a named gap.
    ac_m = re.match(r"(\d+)\b.*?touch\s+([-–—]?\d+).*?flat-?\s?footed\s+(\d+)",
                    ac_text, re.I)
    if ac_m:
        ac, touch = int(ac_m[1]), int(re.sub("[–—]", "-", ac_m[2]))
    else:
        ac, touch = bare_armor_class(ac_text, kind)
        omitted.append("touch AC %d worked from the printed AC components (a 3.0 block "
                       "prints no touch AC)" % touch)
    if touch < 0:
        # The engine's sheet validation takes AC totals from 0 up.
        raise Unsupported("needs primitive: negative touch AC")
    parts = re.search(r"^\d+\s*\(([^)]*)\)", ac_text)
    if parts:
        comps = [c.strip() for c in parts[1].split(",") if c.strip()]
        values = [re.match(r"^([+-]\d+)\b", c) for c in comps]
        if not (fix_ocr and ocr.ac_components(ac, comps, fixes)) and (
                all(values) and 10 + sum(int(v[1]) for v in values) != ac):
            raise Unsupported("source: AC components disagree with the total (OCR)")
    if fix_ocr:
        top = max([(v - 10) // 2 for v in scores.values()] or [0])
        saves_text = ocr.saves(saves_text, 2 + hd // 2 + top + 12, fixes)
    fort = signed(r"Fort\.?\s+([+-]\d+)", saves_text, "saves")
    ref = signed(r"Ref\.?\s+([+-]\d+)", saves_text, "saves")
    will = signed(r"Will\.?\s+([+-]\d+)", saves_text, "saves")
    if max(abs(fort), abs(ref), abs(will)) > hd + 40 or ac > 120 or hp > 10000:
        raise Unsupported("source: implausible totals (OCR)")
    # A good save is 2 + HD/2 plus its ability modifier; anything far above
    # that is a scanned digit ("+4" read as "41"), not a printed total.
    top_mod = max([(v - 10) // 2 for v in scores.values()] or [0])
    if max(fort, ref, will) > 2 + hd // 2 + top_mod + 12:
        if "saves" not in confirmed:
            raise Unsupported("source: implausible save total (OCR)")
        omitted.append("saves Fort %+d, Ref %+d, Will %+d at %d HD are as the page prints them "
                       "(hand-checked)" % (fort, ref, will, hd))
    if bab > hd:
        if "bab" not in confirmed:
            raise Unsupported("source: base attack exceeds the Hit Dice (OCR or misprint)")
        omitted.append("base attack %+d at %d HD is as the page prints it (hand-checked)"
                       % (bab, hd))
    # Base attack, the best ability modifier and a generous allowance for
    # size, enhancement and feats; a total above it is a scanned digit.
    limit = bab + top_mod + 15
    speeds = SPEED.findall(speed_text)
    if not speeds:
        raise Unsupported("source: speed not in stat-block form")
    land = int(speeds[0]) if not re.match(r"^\s*(fly|swim|burrow|climb)", speed_text, re.I) else 0
    for mode in ("fly", "swim", "burrow", "climb"):
        mm = re.search(rf"{mode}\s+(\d+)\s*ft", speed_text, re.I)
        if mm:
            gaps["movement mode " + mode] += 1
            omitted.append(f"{mode} speed {mm[1]} ft.")
    if not land:
        others = [int(x) for x in speeds if int(x)]
        if not others:
            raise Unsupported("needs primitive: immobile creature")
        land = others[0]
        omitted.append(f"no land speed: moves at its first listed speed, {land} ft.")
    if reach == 0:
        raise Unsupported("needs primitive: 0-ft reach (entering a foe's square)")

    abilities = {}
    attack_gaps = Counter()
    alts = alternatives(_flat(full_text)) if _flat(full_text) not in ("", "-") else []
    melee = [a for a in alts if mode_of(a) != "ranged"]
    ranged = [(a, None) for a in alts if mode_of(a) == "ranged"]
    if kind == "new" and ranged_text not in ("", "-"):
        ranged += [(a, "ranged") for a in alternatives(ranged_text)]
    if attack_text is not None and _flat(attack_text) not in ("", "-"):
        single = [a for a in alternatives(_flat(attack_text)) if mode_of(a) != "ranged"]
    else:
        single = melee[:1]
    single = single or melee[:1]
    full_effects = attack_rule(melee[0], damage, omitted, attack_gaps, full=True, limit=limit,
                               ranges=ranges) if melee else []
    for alt in melee[1:] + [a for a, _ in ranged[1:]]:
        omitted.append("alternative full attack: " + " and ".join(alt)[:60])
    one = attack_rule(single[0][:1], damage, [], Counter(), full=False, limit=limit,
                      ranges=ranges) if single else []
    if one:
        label, effect = one[0]
        abilities[label[:1].upper() + label[1:]] = dict(time="main", effects=[effect])
    if full_effects and (len(full_effects) > 1 or len(full_effects[0][1]["offsets"]) > 1):
        abilities["Full Attack"] = dict(time="main", full_round=True,
                                        effects=[e for _, e in full_effects])
    elif full_effects and not abilities:
        label, effect = full_effects[0]
        abilities[label[:1].upper() + label[1:]] = dict(time="main", effects=[effect])
    if ranged:
        alt, mode = ranged[0]
        shots = attack_rule(alt, damage, omitted, attack_gaps, full=True, limit=limit,
                            ranges=ranges, mode=mode)
        if shots:
            label, effect = shots[0]
            label = label[:1].upper() + label[1:] + " (ranged)"
            abilities[label] = dict(time="main", effects=[dict(effect, offsets=[0])])
            if len(shots) > 1 or len(effect["offsets"]) > 1:
                abilities["Full Attack (ranged)"] = dict(time="main", full_round=True,
                                                         effects=[e for _, e in shots])
    gaps.update(attack_gaps)
    if "*" in _flat(full_text) + _flat(attack_text or ""):
        omitted.append("attack totals marked * are printed with a feat adjustment applied "
                       "(usually Power Attack); used as printed")
    pools = {}
    breath = breath_weapon(text, omitted, gaps)
    if breath:
        abilities["Breath weapon"] = breath
        if "cost" in breath:
            pools["breath"] = dict(max=1, reset="encounter")
    if not abilities:
        if attack_gaps:
            tag = sorted(attack_gaps.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        else:
            tag = "source: no melee attack in the stat block"
        raise Unsupported(tag)
    for item in special_list(sa):
        if re.match(r"breath weapon", item, re.I) and breath:
            continue
        gaps["special attack"] += 1
        omitted.append("special attack: " + item)
    for item in special_list(sq):
        low = item.lower()
        if (re.match(r"(spell resistance|sr|dr|damage reduction)\b", low)
                or re.match(r"(resistance to|immunity to) (acid|cold|electricity|fire|sonic)", low)
                or re.match(r"(acid|cold|electricity|fire|sonic) (resistance|immunity)", low)):
            continue  # on the card as sr / resistance, or listed as DR below
        gaps["special quality"] += 1
        omitted.append("special quality: " + item)
    omitted += ["OCR sign misread fixed: " + x for x in fixes]
    for d in sorted({x.rstrip(".,") for x in dr_m}):
        gaps["damage reduction"] += 1
        omitted.append("DR " + d)
    card = {
        "name": name,
        "system": "35",
        "hp": hp,
        "ac": ac,
        "touch": touch,
        "dr": 0,
        "sr": int(sr_m[1]) if sr_m else 0,
        "defense": 0,
        "initiative": init,
        "bab": bab,
        "saves": dict(fort=fort, ref=ref, will=will),
        "attributes": scores,
        "hd": hd,
        "abilities": abilities,
        "omitted": omitted + ["no " + k.capitalize() + " score (nonability)" for k in missing],
    }
    if pools:
        card["pools"] = pools
    if resistance:
        card["resistance"] = dict(sorted(resistance.items()))
    alignment = block_alignment(text, f, kind)
    if alignment:
        card["alignment"] = alignment
    else:
        card["omitted"].append("alignment: the block names no single alignment")
    actor = dict(speed=land)
    if reach != 5:
        actor["reach"] = reach
    return card, actor, gaps
