"""Read PCGen LST data vendored in vendor/pcgen-rsrd (PCGen/pcgen 63468e8,
data/35e/wizards_of_the_coast/rsrd) and turn its typed bonuses into D35E-style
``changes`` rows, so d35e_import can use them where a D35E record has none.

An LST line is a name then tab-separated TOKEN:value fields. A line named
"X.MOD" adds its tokens to X, "X.FORGET" drops X, and "X.COPY=Y" starts Y as
a copy of X. Files are read in path order.

Only typed bonuses are read:
  spells  TEMPBONUS:<who>|<category>|<targets>|<value>[|TYPE=<type>][|PRE...]
  feats   BONUS:<category>|<targets>|<value>[|TYPE=<type>][|PRE...]
A bonus with a prerequisite, a choice, or a target the engine has no stat for
is returned as a gap tag; nothing is guessed.
"""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

try:
    from .skill_check import D35E_SKILLS
except ImportError:
    from skill_check import D35E_SKILLS

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "pcgen-rsrd"


@lru_cache(maxsize=1)
def upstream():
    return json.loads((VENDOR / "UPSTREAM.json").read_text(encoding="utf8"))


def _read(rel):
    data = (VENDOR / rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != upstream()["files"][rel]:
        raise ValueError("vendored PCGen file changed: " + rel)
    return data.decode("utf8")


def parse(texts):
    """Entries by name: a list of (token, value), base line first, then .MOD
    lines in file order."""
    out = {}
    for text in texts:
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            fields = line.split("\t")
            head = fields[0].strip()
            tokens = []
            for field in fields[1:]:
                field = field.strip()
                if field:
                    key, _, value = field.partition(":")
                    tokens.append((key, value))
            if head.endswith(".FORGET"):
                out.pop(head[: -len(".FORGET")], None)
            elif ".COPY=" in head:
                source, _, name = head.partition(".COPY=")
                out[name] = list(out.get(source, [])) + tokens
            elif head.endswith(".MOD"):
                out.setdefault(head[: -len(".MOD")], []).extend(tokens)
            elif ":" in head:
                continue  # a file-level directive such as SOURCELONG:
            else:
                out.setdefault(head, []).extend(tokens)
    return out


def _files(pattern):
    return sorted(p for p in upstream()["files"] if re.search(pattern, p))


@lru_cache(maxsize=None)
def entries(kind):
    """``spells`` or ``feats``: every rsrd file of that kind, merged."""
    pattern = {"spells": r"(^|/)[^/]*spells[^/]*\.lst$", "feats": r"(^|/)[^/]*feats[^/]*\.lst$"}[kind]
    return parse(_read(p) for p in _files(pattern))


def key(name):
    return " ".join(name.casefold().split())


@lru_cache(maxsize=None)
def by_key(kind):
    return {key(name): tokens for name, tokens in entries(kind).items()}


# PCGen bonus target -> D35E change (category, subtarget).
TARGETS = {
    ("COMBAT", "TOHIT"): ("attack", "attack"),
    ("COMBAT", "AC"): ("ac", "ac"),
    ("COMBAT", "DAMAGE"): ("damage", "damage"),
    ("COMBAT", "INITIATIVE"): ("misc", "init"),
    ("COMBAT", "TOHIT.GRAPPLE"): ("misc", "cmb"),
    ("SAVE", "ALL"): ("savingThrows", "allSavingThrows"),
    ("SAVE", "FORTITUDE"): ("savingThrows", "fort"),
    ("SAVE", "REFLEX"): ("savingThrows", "ref"),
    ("SAVE", "WILL"): ("savingThrows", "will"),
    ("HP", "CURRENTMAX"): ("misc", "mhp"),
    # Ability scores: D35E's ability changes (d35e_import.ability_change).
    **{("STAT", k.upper()): ("ability", k) for k in ("str", "dex", "con", "int", "wis", "cha")},
    # BONUS:DR|-|N, damage reduction N/- (epic Damage Reduction,
    # epic/rsrd_feats_epic.lst:14): the D35E damageReduction field with no
    # bypass, a "dr" modifier (abilities DR_MOD). Another bypass target
    # stays a gap: a PCGen change row carries no bypass label.
    ("DR", "-"): ("damageReduction", "-"),
}
CATEGORY_GAPS = {
    "STAT": "ability score modifier",
    "MOVEADD": "speed modifier",
    "POSTMOVEADD": "speed modifier",
    "MOVEMULT": "speed modifier",
    "SIZEMOD": "size change",
    "WEAPON": "weapon enhancement or extra damage",
    "CASTERLEVEL": "caster level modifier",
    "SPELLCAST": "spell slot modifier",
    "VAR": "PCGen variable bonus",
    "MISC": "hit point or miscellaneous modifier",
    "ABILITYPOOL": "feat or ability choice",
}


class Gap(Exception):
    def __init__(self, tag, detail=""):
        super().__init__(tag)
        self.tag, self.detail = tag, detail


def _value(text):
    """A PCGen bonus value as a D35E formula: integers, and CASTERLEVEL as @cl
    inside min/max/floor arithmetic. Anything else is a gap."""
    if "%" in text or re.search(r"[A-Z]{2,}", text.replace("CASTERLEVEL", "")):
        raise Gap("PCGen formula variable", text)
    return text.replace("CASTERLEVEL", "@cl").replace("MIN(", "min(").replace("MAX(", "max(")


# PCGen skill names are D35E's labels (lang/en.json:227-271, 889-892).
SKILL_KEYS = {label.casefold(): key for key, label, _ in D35E_SKILLS}


def skill_target(target):
    """The D35E change target of one PCGen BONUS:SKILL target."""
    if target.upper() == "LIST" or target.startswith("%"):
        raise Gap("feat or ability choice", target)
    if target.upper().startswith("TYPE"):
        raise Gap("skill group by PCGen type", target)
    if target.upper() == "ALL":
        return ("skills", "skills")
    found = SKILL_KEYS.get(" ".join(target.split()).casefold())
    if found is None:
        raise Gap("unknown skill", target)
    return ("skill", "skill." + found)


def changes(fields):
    """D35E change rows for one bonus, given its fields after any <who>
    field: [category, targets, value, (TYPE=..|PRE..)...]."""
    if len(fields) < 3:
        raise Gap("PCGen bonus syntax", "|".join(fields))
    category, targets, value = fields[0], fields[1], fields[2]
    bonus_type = "untyped"
    for extra in fields[3:]:
        if extra.startswith("TYPE="):
            bonus_type = extra[5:].split(".")[0].casefold() or "untyped"
        elif extra.startswith(("PRE", "!PRE")):
            raise Gap("conditional bonus", extra)
    rows = []
    formula = None
    damage = []
    for target in targets.split(","):
        upper = target.upper()
        if category == "COMBAT" and upper.startswith("DAMAGE"):
            damage.append(upper)
            continue
        mapped = TARGETS.get((category, upper))
        if category == "SKILL":
            mapped = skill_target(target)
        if mapped is None:
            raise Gap(CATEGORY_GAPS.get(category, f"modifier PCGen {category}.{target}"), target)
        formula = formula or _value(value)
        rows.append([formula, mapped[0], mapped[1], bonus_type])
    if damage:
        # Only a bonus to all damage maps to the engine's single damage bonus.
        if sorted(damage) not in (["DAMAGE"], ["DAMAGE.MELEE", "DAMAGE.RANGED"]):
            raise Gap("damage bonus for some attacks only", ",".join(damage))
        rows.append([_value(value), "damage", "damage", bonus_type])
    return rows


def spell_changes(name):
    """Changes from a spell's TEMPBONUS tokens, or None when PCGen has none."""
    tokens = by_key("spells").get(key(name))
    bonuses = [v for k, v in tokens or [] if k == "TEMPBONUS"]
    if not bonuses:
        return None
    rows = []
    for bonus in bonuses:
        fields = bonus.split("|")
        if fields[0] not in ("PC", "ANYPC"):
            raise Gap("weapon enhancement or extra damage" if fields[0] == "EQ" else "PCGen bonus target " + fields[0])
        rows += changes(fields[1:])
    return rows


def feat_changes(name):
    """Changes from a feat's BONUS tokens, or None when PCGen has none."""
    tokens = by_key("feats").get(key(name))
    bonuses = [v for k, v in tokens or [] if k == "BONUS"]
    if not bonuses:
        return None
    rows = []
    for bonus in bonuses:
        rows += changes(bonus.split("|"))
    return rows


def receipt(kind, name):
    tokens = by_key(kind)[key(name)]
    digest = hashlib.sha256(json.dumps(tokens, ensure_ascii=False).encode()).hexdigest()
    return dict(pcgen=f"vendor/pcgen-rsrd ({kind})@" + upstream()["commit"][:12], pcgen_sha256=digest)
