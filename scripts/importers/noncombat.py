"""Converter for Codex rows with no combat rule: a non-combat effect record.

The fight converters leave thousands of rows gapped because the row holds no
fight rule: utility and plot items, utility spells and powers, divinations
and information spells, social, knowledge and technical tests, sensory and
background traits, weapon proficiencies, and rows their keyword triage found
nothing in. Those rows are still usable at the table, out of a fight. This
converter turns each into a record of scripts/noncombat.py, holding only what
its text or structured fields state (timing cells, stated check and reaction
modifiers, senses, movement modes, uses and charges, what a divination
reveals, the proficiency granted). A row stating none of those is a record
with name, source, fields and the text's sha256: the inert item of #246
widened past gear.

Which rows. Every other converter that reads the row must either give a
no-combat verdict (NONCOMBAT) or say only that it has no record or could not
parse the row (NEUTRAL); one at least must give a no-combat verdict, and none
may convert it. A gap naming any other primitive leaves the row to that
primitive. Then the row's own text (its body, after the header cells) must
name no combat effect (COMBAT): the verdicts are partly keyword triage, and a
utility spell that stuns (Detect Evil), a talent that adds to Weapon Skill or
an item that deals damage is a fight rule a primitive may express. Such rows
stay gaps, tagged "noncombat: text states a combat effect (...)" for a
combat re-check, never recorded as non-combat (a dropped rule is silent).

The re-read. The screen is deliberately wide, so most rows it holds name a
combat word only in passing. data/noncombat_reviewed.json holds the verdict
of two readers who re-read such rows in full: keyed "family|book|name", with
the sha256 of every export copy they read, "no_fight_effect" or
"fight_effect", their one-line reason and, for a fight effect, the primitive
it needs. While the row's export copies still have those digests the re-read
replaces the keyword screen: a no-fight row becomes a non-combat record whose
verdict also carries "re-read: <reason>"; a fight-effect row stays a gap,
tagged "noncombat: re-read: fight effect: <reason> (needs primitive: ...)",
so its table-resolved record names the mechanic. A row whose text has changed
since the re-read is screened by keyword again. ``--reviewed`` writes the
readers' files into the table; it holds digests and their summaries only.

Status. A converted row reports "<module>_noncombat" (the converter whose
verdict found it free of combat rules), so corpus_coverage counts fight-ready
("_converted") and non-combat rows apart.

No book text is written: ``records()`` builds the record from the private
export at run time, and the record points at the text by digest.

Usage:
    python scripts/importers/noncombat.py            # counts and screened terms
    python scripts/importers/noncombat.py --show "Peer" --check Fellowship --dc 35 --system d100
    python scripts/importers/noncombat.py --reviewed verified_chunk_*.json   # record the readers' verdicts
"""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import sys

NAME = "noncombat"
SECONDARY = True
ROOT = Path(__file__).resolve().parents[2]
ENV = "NEW_PATH_CODEX_EXPORT"
DEFAULT_EXPORT = ROOT.parent / "private" / "codex-build" / "engine_data.json"

# A converter's verdict that the row holds no combat rule.
NONCOMBAT = re.compile(
    r"^(?:source: no combat rule in the text\b"
    r"|source: no combat effect\b"
    r"|source: no combat rule \("
    r"|source: information spell\b"
    r"|source: reaction rolls only\b"
    r"|source: acts on the caster's creations, no combat effect"
    r"|source: script applies no combat effect\b"
    r"|no fight-turn effect\b"
    r"|no combat rule: (?:inert item|descriptive or roleplaying effect)\b"
    r"|no combat effect\b"
    r"|no engine effect: weapon proficiency\b"
    r"|engine built-in: proficiency is a sheet total\b"
    r"|needs review: no combat mechanic recognised\b"
    r"|needs primitive: (?:utility effect with no combat mechanic"
    r"|divination or information|senses, climbing or non-combat movement"
    r"|skill, utility or out-of-combat benefit|information spell"
    r"|d100 ranged utility|disguised appearance|condition with no combat modifier"
    r"|d100 characteristic test modifier)\b)")
# A verdict that says only that a converter has no record of the row or did
# not parse it: it neither finds nor rules out a combat rule.
NEUTRAL = re.compile(
    r"^(?:source: no structured (?:public )?record\b"
    r"|source: no GCS record\b"
    r"|source: not in SRD 5\.1\b"
    r"|source: effect only in (?:description|summary prose)$"
    r"|source: (?:variant or hypothetical component spell|component spells unknown or secret"
    r"|no component spells listed)$"
    r"|source: no PRC8 (?:power script|entry of this name)\b"
    r"|needs primitive: enchanted-item effect with no structured values$)")

# A combat effect named in the row's body. Wide on purpose: a row it finds
# stays a gap (safe); a fight rule recorded as non-combat would be lost.
COMBAT = re.compile(
    r"\bdamag|\battack|\bto hit\b|armou?r class|\bAC\b|hit points|\bHP\b"
    r"|\b\d+d(?:[+-]\d+)?\s*(?:cr|cut|imp|pi\+*|burn|tox|cor|fat|crushing|cutting|impaling"
    r"|burning|toxic|corrosion)\b"
    r"|\bwounds?\b|\binjur|\bheal|\bcur(?:e|es|ed|ing)\b|saving throws?|\bsaves?\b"
    r"|\bdamage reduction\b|\bDR\b|\bPD\b|spell resistance|power resistance"
    r"|\bstun|\bparaly|\bdazed?\b|\bnause|\bfrighten|\bpanick|\bshaken\b|\bfear\b|\bterror"
    r"|\bunconscious|\bhelpless|\basleep\b|\b(?:put|puts|fall|falls) (?:to |into a )?sleep"
    r"|\bmagical sleep|\bgrappl|\bentangl|\bprone\b|\bblind(?!s)|\bdeafen"
    r"|\bcharmed\b|\bcharm (?:person|monster|animal|spell)|\bdominat|\bcompulsion|\bconfus"
    r"|\binvisib|\bconcealment|\bmiss chance"
    r"|\bpoison|\bdisease|\bpetrif|\bslay|\bdies\b"
    r"|\bimmun|\bresist|\bvulnerab|\benergy drain|\bnegative levels?|\bability (?:damage|drain)"
    r"|\binitiative|\bparry|\bdodge|\bweapon skill|\bballistic skill|\bmelee\b"
    r"|\branged\b|\bopponents?\b|\benem|\bfoes?\b|\bcombat\b|\bfight|\bsummon"
    r"|\bblindsight|\bblindsense|\btremorsense|\bscent\b|\bdispel|\bcounterspell"
    r"|\bexplosi|\bexplod|\bacid\b|\blightning|\bsonic\b|\belectric"
    r"|\bzombie|\bundead|\btruesight|\btrue seeing|\bcreatures? (?:you|it) controls?"
    r"|\bweapon (?:propert|special abilit)|\benhancement bonus"
    r"|\b(?:armor|shield|deflection|natural armor|dodge) bonus"
    r"|\bwalls? of (?:stone|fire|force|ice|iron)",
    re.I)
SCREEN_GAP = "noncombat: text states a combat effect ({}): re-check as a combat rule"
# The re-read of screened rows (module docstring).
REVIEWED = Path(__file__).resolve().parent / "data" / "noncombat_reviewed.json"
REVIEWED_VERDICTS = ("no_fight_effect", "fight_effect")
REREAD = "re-read: "
REVIEWED_GAP = "noncombat: re-read: fight effect: {} (needs primitive: {})"
GAPS = ("noncombat: text states", "noncombat: re-read: fight effect")
# table_resolved keeps 400 characters of "noncombat: <gap>": a longer line
# would lose the primitive at its end.
GAP_LIMIT = 370

# Header cells of 3.5 spells and powers, GURPS spells and 3.5 items.
HEADER = re.compile(
    r"^(Level|Components?|Casting Time|Manifesting Time|Range|Targets?|Area|Effect|Duration"
    r"|Saving Throw|Spell Resistance|Power Resistance|Display|Power Points|Discipline|Price"
    r"|Property|Caster Level|Aura|Activation|Weight|Body Slot|Cost|Prerequisites?|Benefit"
    r"|Descriptors?|Skill|Prerequisite|Time to cast|Duration|Item|Energy Cost|Base Cost)\s*:\s*(.*)$",
    re.I)
TIMING_CELL = {"casting time": "casting_time", "manifesting time": "casting_time",
               "time to cast": "casting_time", "range": "range", "area": "area",
               "target": "target", "targets": "target", "effect": "effect", "duration": "duration",
               "saving throw": "saving_throw", "spell resistance": "spell_resistance",
               "power resistance": "spell_resistance"}
TIMING_FIELD = {"casting_time": "casting_time", "manifesting_time": "casting_time",
                "time_to_cast": "casting_time", "range": "range", "area": "area",
                "target": "target", "targets": "target", "effect": "effect",
                "duration": "duration", "saving_throw": "saving_throw",
                "spell_resistance": "spell_resistance", "power_resistance": "spell_resistance"}

ITEM_FAMILIES = {"magic_item", "epic_item", "gurps3e_item", "dnd5e_item", "wh40krp_gear",
                 "wfrp_gear", "wh40krp_armour", "gurps_equipment"}
TRAIT_FAMILIES = {"gurps_trait", "wh40krp_talent", "feat", "epic_feat", "wfrp_mutation",
                  "wfrp_talent", "wh40krp_trait"}


def flat(text):
    joined = re.sub(r"(\w)[-\xad‐‑]\s+(\w)", r"\1\2", text or "")
    joined = joined.replace("−", "-").replace("–", "-").replace("—", "-")
    return " ".join(joined.split())


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def clean(value):
    if isinstance(value, str):
        text = value.replace("–", "-").replace("—", "-").replace("−", "-")
        return " ".join(text.split())
    return value


def split(full):
    """(timing cells from the header lines, body text) of a row."""
    timing, body, current = {}, [], None
    for line in (full or "").splitlines():
        m = HEADER.match(line.strip())
        if m:
            key = TIMING_CELL.get(m[1].casefold())
            current = key
            if key and m[2].strip():
                timing[key] = m[2].strip()
            continue
        if not line.strip():
            current = None
            body.append(line)
            continue
        if current and current in timing and re.fullmatch(r"[a-z(][^.]{0,30}", line.strip()):
            # A wrapped header cell ("1 standard" / "action").
            timing[current] += " " + line.strip()
            continue
        current = None
        body.append(line)
    return {k: clean(v)[:160] for k, v in timing.items() if clean(v)}, flat("\n".join(body))


def screened(full):
    """The combat terms in a row's body and its header cells (all but the
    saving throw and spell resistance cells, which name the save, not an
    effect)."""
    timing, body = split(full)
    text = " ".join([body] + [v for k, v in timing.items()
                              if k not in ("saving_throw", "spell_resistance")])
    return {m.group(0).casefold() for m in COMBAT.finditer(text)}


# --------------------------------------------------------------------------
# Effects read from the text
# --------------------------------------------------------------------------

# Systems whose checks are 3.5 skills (skill_check.SKILL_NAMES).
D20 = {"d&d 3.5e"}
NUMBER = {"once": 1, "one": 1, "twice": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
          "seven": 7, "eight": 8, "nine": 9, "ten": 10}
NAMEWORD = r"(?!(?:Tests?|Checks?|Rolls?|Skill)\b)[A-Z][\w'/-]*(?:\s*\([^)]{1,30}\))?"
NAMES = NAMEWORD + r"(?:(?:,\s*|\s+and\s+|\s+or\s+|,\s*and\s+|,\s*or\s+|\s+)" + NAMEWORD + r"){0,8}"
WHOSE = (r"(?:all\s+|any\s+|your\s+|its\s+|his\s+|her\s+|their\s+"
         r"|the (?:holder|wearer|user|subject|caster|bearer|character)['\u2019]s\s+)?")
END = r"\s+(?i:(?:skill\s+)?(?:checks?|tests?|rolls?)|skill)\b"
CHECK_PATTERNS = (
    # "+2 bonus on Hide and Move Silently checks", "-4 penalty to Spot checks"
    re.compile(r"([+-]\d{1,3})\s+(?:[a-z]+\s+)?(?:bonus|penalty)\s+(?:on|to)\s+" + WHOSE
               + r"(" + NAMES + r")" + END),
    # "+10 to all Fellowship Tests", "+4 to the holder's Bard skill", "-3 to HT rolls"
    re.compile(r"([+-]\d{1,3})\s+(?:on|to)\s+" + WHOSE + r"(" + NAMES + r")" + END),
    # "bonus of +2 on Search checks"
    re.compile(r"(?:bonus|penalty) of ([+-]\d{1,3})\s+(?:on|to)\s+" + WHOSE + r"(" + NAMES + r")"
               + END),
)
SKIP_CHECK = {"the", "a", "an", "all", "any", "your", "its", "this", "that", "these", "those"}
REACTION = re.compile(r"([+-]\d{1,2})\s+(?:\w+\s+)?(?:on|to)\s+(?:all\s+|any\s+|your\s+)?"
                      r"reaction rolls?|reaction (?:bonus|modifier|penalty) of ([+-]\d{1,2})", re.I)
RANGE = r"(?:\s+(?:out\s+)?(?:to|of|with a range of|at a range of|up to|within)\s+(\d{1,6})\s*(?:feet|ft\.?|')|\s*\(?(\d{1,6})\s*(?:feet|ft\.?)\)?)?"
SENSE_WORDS = {
    "darkvision": r"dark\s?vision", "low-light vision": r"low[- ]light vision",
    "see invisibility": r"see invisibility", "true seeing": r"true seeing",
    "see in darkness": r"see in darkness", "infravision": r"infravision",
    "ultravision": r"ultravision", "night vision": r"night vision", "dark sight": r"dark sight",
    "telescopic vision": r"telescopic vision", "microscopic vision": r"microscopic vision",
    "detect magic": r"detect magic", "lifesense": r"lifesense", "deathwatch": r"deathwatch",
    "x-ray vision": r"x-ray vision", "hyperspectral vision": r"hyperspectral vision",
    "peripheral vision": r"peripheral vision", "360 vision": r"360\W{0,3}\s?vision",
    "discriminatory smell": r"discriminatory smell", "acute hearing": r"acute hearing",
    "acute vision": r"acute vision", "acute taste and smell": r"acute taste and smell",
    "acute touch": r"acute touch", "parabolic hearing": r"parabolic hearing",
    "ultrahearing": r"ultrahearing", "subsonic hearing": r"subsonic hearing",
    "sonar": r"sonar", "radar": r"radar", "psychic sight": r"psychic sight",
    "witch sight": r"witch sight", "unnatural senses": r"unnatural senses",
    "danger sense": r"danger sense", "empathy": r"empathy", "mindsight": r"mindsight",
}
SENSE_RE = {k: re.compile(r"\b" + v + r"\b" + RANGE, re.I) for k, v in SENSE_WORDS.items()}
MOVE = (
    re.compile(r"\b(fly|swim|climb|burrow)(?:ing)? speed\s+(?:of\s+|equal to\s+)?(\d{1,4})\s*(?:feet|ft)", re.I),
    re.compile(r"\b(\d{1,4})\s*(?:feet|ft\.?)\s*\(?\s*(fly|swim|climb|burrow)\b", re.I),
    re.compile(r"\b(fly|swim|climb|burrow)(?:ing)? speed\b", re.I),
    re.compile(r"\b(?:can|to|may)\s+(fly|swim|climb|burrow|levitate|glide|teleport)\b", re.I),
    re.compile(r"\b(walk on water|water walking|spider climb|plane shift)\b", re.I),
)
MODE_OF = {"walk on water": "water walking"}
USES = re.compile(r"\b(\d{1,3}|once|twice|one|two|three|four|five|six|seven|eight|nine|ten)"
                  r"(?:\s+times?)?\s*(?:per|a|each|every|/)\s*(day|week|month|year|hour|session"
                  r"|encounter)\b", re.I)
CHARGES = re.compile(r"\b(\d{1,3})\s+charges\b", re.I)
REVEAL_RE = None


def _reveal_re():
    global REVEAL_RE
    if REVEAL_RE is None:
        import noncombat as nc
        REVEAL_RE = {w: re.compile(r"\b" + re.escape(w.rstrip("s")) + r"(?:s|es)?\b", re.I)
                     for w in nc.REVEALS}
    return REVEAL_RE


def _checks(body, d20=True):
    sys.path.insert(0, str(ROOT / "scripts"))
    import skill_check

    out, seen = [], set()
    for pattern in CHECK_PATTERNS:
        for m in pattern.finditer(body):
            value = int(m[1])
            if value == 0 or abs(value) > 100:
                continue
            names = re.split(r",\s*(?:and\s+|or\s+)?|\s+and\s+|\s+or\s+", m[2])
            for raw in names:
                label = raw.strip()
                if not label or label.casefold() in SKIP_CHECK or len(label) > 60:
                    continue
                key = (label.casefold(), value)
                if key in seen:
                    continue
                seen.add(key)
                out.append(dict(op="check_mod", check=label,
                                skill=skill_check.skill_of(label) if d20 else None,
                                value=value))
    return out


def effects(row, category, body):
    """The typed effects the row's body states (scripts/noncombat.py OPS)."""
    out = _checks(body, d20=str(row.get("sys", "")).casefold() in D20)
    for m in REACTION.finditer(body):
        value = int(m[1] or m[2])
        if value:
            out.append(dict(op="reaction_mod", value=value))
    for sense, pattern in SENSE_RE.items():
        ranges = [int(m[1] or m[2]) for m in pattern.finditer(body) if m[1] or m[2]]
        if pattern.search(body):
            out.append(dict(op="sense", sense=sense, range_ft=max(ranges) if ranges else None))
    modes = {}
    for i, pattern in enumerate(MOVE):
        for m in pattern.finditer(body):
            if i == 0:
                mode, speed = m[1].casefold(), int(m[2])
            elif i == 1:
                mode, speed = m[2].casefold(), int(m[1])
            else:
                mode, speed = m[1].casefold(), None
            mode = MODE_OF.get(mode, mode)
            if speed is not None or mode not in modes:
                modes[mode] = max(speed, modes.get(mode) or 0) if speed else modes.get(mode)
    out += [dict(op="movement", mode=k, speed_ft=v) for k, v in sorted(modes.items())]
    uses = {}
    for m in USES.finditer(body):
        n = int(m[1]) if m[1].isdigit() else NUMBER[m[1].casefold()]
        if 1 <= n <= 1000:
            uses.setdefault(m[2].casefold(), n)
    out += [dict(op="uses", count=n, per=p) for p, n in sorted(uses.items())]
    charges = [int(m[1]) for m in CHARGES.finditer(body) if 1 <= int(m[1]) <= 1000]
    if charges:
        out.append(dict(op="charges", count=max(charges)))
    if category in ("divination", "information"):
        reveals = sorted(w for w, p in _reveal_re().items() if p.search(body))
        if reveals:
            out.append(dict(op="information", reveals=reveals))
    if category == "proficiency":
        out.append(dict(op="proficiency", grant=row["name"]))
    return out


# --------------------------------------------------------------------------
# The private export
# --------------------------------------------------------------------------


def export_path():
    named = os.environ.get(ENV)
    return Path(named) if named else DEFAULT_EXPORT


@lru_cache(maxsize=None)
def _index(path):
    if not path.is_file():
        return None
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    index = defaultdict(list)
    for row in rule_sources.exported(path):
        index[row["fam"], fold(row.get("book")), fold(row["name"])].append(row)
    return dict(index)


def index():
    return _index(export_path())


def available():
    return bool(index())


# --------------------------------------------------------------------------
# The re-read of screened rows
# --------------------------------------------------------------------------


def _where(key):
    family, book, name = key.split("|", 2)
    return family, fold(book), fold(name)


@lru_cache(maxsize=None)
def reviewed_table():
    """{(family, folded book, folded name): entry} of the re-read rows."""
    if not REVIEWED.is_file():
        return {}
    return {_where(key): entry
            for key, entry in json.loads(REVIEWED.read_text(encoding="utf8")).items()}


def reviewed(family, book, name, rows):
    """The readers' entry for a row, while its export copies are the text
    they read (same digests); else None, and the keyword screen applies."""
    entry = reviewed_table().get((family, fold(book), fold(name)))
    if entry and sorted(digest(r["full"]) for r in rows) == entry["sha256"]:
        return entry
    return None


def screen(family, book, name, rows):
    """(extra verdict, gap) of a no-combat row's text: (None, None) when it
    names no combat effect; the readers' verdict when they re-read this text;
    else the keyword gap."""
    terms = set()
    for r in rows:
        terms |= screened(r["full"])
    if not terms:
        return None, None
    entry = reviewed(family, book, name, rows)
    if entry is None:
        return None, SCREEN_GAP.format(", ".join(sorted(terms)[:4]))
    if entry["verdict"] != "no_fight_effect":
        return None, REVIEWED_GAP.format(entry["why"], entry["primitive"])
    return REREAD + entry["why"], None


def build_reviewed(paths):
    """Write data/noncombat_reviewed.json from the readers' verified files
    (JSON lists of {family, book, name, verdict, why, primitive}) and the
    private export. Entries already in the table are kept unless re-read."""
    table = json.loads(REVIEWED.read_text(encoding="utf8")) if REVIEWED.is_file() else {}
    keys = {_where(key): key for key in table}
    for path in paths:
        for item in json.loads(Path(path).read_text(encoding="utf8")):
            family, book, name = item["family"], item["book"] or "", item["name"]
            where = (family, fold(book), fold(name))
            rows = index().get(where, [])
            if not rows or not all(r.get("full") for r in rows):
                raise SystemExit(f"{path}: no text in the export for {family} / {book} / {name}")
            if item["verdict"] not in REVIEWED_VERDICTS or "|" in family + book:
                raise SystemExit(f"{path}: cannot record {family} / {book} / {name}")
            # Gap strings are split on "; ": the readers' lines must not hold it.
            why, primitive = (" ".join(str(item.get(k) or "").replace(";", ",").split())
                              for k in ("why", "primitive"))
            if not why or len(why) > 300 or (item["verdict"] == "fight_effect") != bool(primitive):
                raise SystemExit(f"{path}: needs a reason (and a primitive only for a fight "
                                 f"effect): {family} / {book} / {name}")
            if len(REVIEWED_GAP.format(why, primitive)) > GAP_LIMIT:
                raise SystemExit(f"{path}: reason and primitive too long together "
                                 f"({GAP_LIMIT} characters): {family} / {book} / {name}")
            table.pop(keys.get(where), None)
            keys[where] = f"{family}|{book}|{name}"
            table[keys[where]] = dict(sha256=sorted(digest(r["full"]) for r in rows),
                                      verdict=item["verdict"], why=why, primitive=primitive)
    REVIEWED.write_text(json.dumps(dict(sorted(table.items())), indent=1, ensure_ascii=False) + "\n",
                        encoding="utf8", newline="\n")
    reviewed_table.cache_clear()
    return Counter(e["verdict"] for e in table.values())


# --------------------------------------------------------------------------
# Verdict and record
# --------------------------------------------------------------------------


def _parts(gap):
    return [p for p in str(gap or "").split("; ") if p]


def category(family, verdicts, fields):
    text = " ".join(verdicts).casefold()
    for key, cat in (("proficien", "proficiency"), ("divination", "divination"),
                     ("information", "information"), ("test modifier", "test_modifier"),
                     ("check modifier", "test_modifier"), ("social, knowledge or technical", "social"),
                     ("social, sensory, background", "background"), ("sensing", "sensory"),
                     ("senses", "sensory"), ("movement", "movement"),
                     ("descriptive or roleplaying", "descriptive"), ("disguise", "descriptive"),
                     ("plot item", "item"), ("inert item", "item"), ("utility", "utility")):
        if key in text:
            return cat
    school = str((fields or {}).get("school") or (fields or {}).get("discipline") or "").casefold()
    if "divination" in school or "clairsentience" in school:
        return "divination"
    if family in ITEM_FAMILIES:
        return "item"
    if family in TRAIT_FAMILIES:
        return "background"
    return "utility"


@lru_cache(maxsize=None)
def verdict(edition, family, book, name):
    """(list of no-combat verdicts, home module, None) when the row is a
    non-combat record, else (None, None, why)."""
    from . import converters, inert_items

    if inert_items.codex_converted(edition, family, book, name):
        return None, None, "inert_items converts the row"
    found, home = [], None
    for module in converters():
        if module.NAME in (NAME, inert_items.NAME) or getattr(module, "SECONDARY", False):
            continue
        if module.codex_converted(edition, family, book, name):
            return None, None, module.NAME + " converts the row"
        gap = getattr(module, "codex_gap", None)
        for part in _parts(gap(edition, family, book, name) if gap else None):
            if NONCOMBAT.match(part):
                found.append(f"{module.NAME}: {part}")
                home = home or module.NAME
            elif not NEUTRAL.match(part):
                return None, None, f"{module.NAME}: {part}"
    if not found:
        return None, None, "no converter finds the row free of combat rules"
    rows = (index() or {}).get((family, fold(book), fold(name)), [])
    if not rows or not all(r.get("full") for r in rows):
        return None, None, "noncombat: no text in the export"
    reread, gap = screen(family, book, name, rows)
    if gap:
        return None, None, gap
    return found + ([reread] if reread else []), home, None


def record(row, verdicts):
    """The non-combat record of one export row."""
    if not row.get("full"):
        raise ValueError("non-combat record needs the row's text in the export: " + row["name"])
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    f = {k: clean(v) for k, v in (row.get("f") or {}).items()
         if v is None or type(v) in (str, bool, int, float)}
    timing, body = split(row["full"])
    for k, v in f.items():
        key = TIMING_FIELD.get(k)
        if key and isinstance(v, str) and v.strip():
            timing[key] = v[:160]
    # The category is the converters' call; the readers' line only says why
    # the row passed the screen.
    cat = category(row["fam"], [v for v in verdicts if not v.startswith(REREAD)], f)
    page = row.get("page")
    return dict(
        name=row["name"], family=row["fam"], edition=rule_sources.edition(row["sys"]),
        book=row.get("book"), page=None if page in (None, "") else str(page),
        category=cat, verdict=list(verdicts), fields=f, timing=timing,
        effects=effects(row, cat, body),
        text=dict(export="codex", family=row["fam"], book=row.get("book"), name=row["name"],
                  sha256=digest(row["full"])),
    )


@lru_cache(maxsize=None)
def _records(edition, family, book, name):
    found, home, _ = verdict(edition, family, book, name)
    if not found:
        return None
    sys.path.insert(0, str(ROOT / "scripts"))
    import noncombat as nc

    out = []
    for row in index()[family, fold(book), fold(name)]:
        item = record(row, found)
        try:
            nc.validate_record(item, row["name"])
        except ValueError:
            return None
        out.append(item)
    return tuple(json.dumps(x, sort_keys=True) for x in out)


# --------------------------------------------------------------------------
# Plug-in contract (scripts/importers/__init__.py)
# --------------------------------------------------------------------------


def codex_converted(edition, family, book, name):
    if not available():
        return False
    return _records(edition, family, book, name) is not None


def codex_status(edition, family, book, name):
    found, home, _ = verdict(edition, family, book, name)
    return f"{home}_noncombat" if home else None


def codex_gap(edition, family, book, name):
    """The screen's tag for a no-combat row whose text names a combat effect,
    or the readers' fight effect for a row they re-read."""
    if not available():
        return None
    _, _, why = verdict(edition, family, book, name)
    return why if why and why.startswith(GAPS) else None


def records(edition, family, book, name):
    """The non-combat records of a converted row (one per export row)."""
    found = _records(edition, family, book, name)
    if found is None:
        raise LookupError("not a non-combat record: " + str(name))
    return [json.loads(x) for x in found]


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def report():
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    counts, ops, cats, screened = defaultdict(Counter), Counter(), Counter(), Counter()
    for (family, _, _), rows in sorted((index() or {}).items()):
        row = rows[0]
        edition = rule_sources.edition(row["sys"])
        if codex_converted(edition, family, row.get("book"), row["name"]):
            counts[family]["noncombat"] += len(rows)
            for item in records(edition, family, row.get("book"), row["name"]):
                if any(v.startswith(REREAD) for v in item["verdict"]):
                    counts[family]["reread_noncombat"] += 1
                cats[item["category"]] += 1
                ops.update(e["op"] for e in item["effects"])
                ops["(no effect: inert)"] += not item["effects"]
        else:
            gap = codex_gap(edition, family, row.get("book"), row["name"])
            if gap and gap.startswith(GAPS[1]):
                counts[family]["reread_fight_effect"] += len(rows)
            elif gap:
                counts[family]["screened"] += len(rows)
                screened.update(re.search(r"\((.*?)\)", gap)[1].split(", "))
    return counts, ops, cats, screened


def show(args):
    """Print the records of every row named ``args.show`` (or why a row is
    not one), and roll ``args.check`` with their stated modifiers."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import noncombat as nc
    import rule_sources

    card, found = {"noncombat": {}}, False
    for (family, _, name), rows in sorted(index().items()):
        if name != fold(args.show):
            continue
        found = True
        row = rows[0]
        edition = rule_sources.edition(row["sys"])
        if codex_converted(edition, family, row.get("book"), row["name"]):
            for item in records(edition, family, row.get("book"), row["name"]):
                print(json.dumps(item, indent=2, ensure_ascii=False))
                # The roll uses the first record shown: one row's own
                # modifiers, never the same entry summed across books.
                if not card["noncombat"]:
                    card["noncombat"][f"{family} / {item['book']} / {item['name']}"] = item
        else:
            why = verdict(edition, family, row.get("book"), row["name"])[2]
            print(f"{family} / {row.get('book')} / {row['name']}: not a non-combat record ({why})")
    if args.check and card["noncombat"]:
        result = nc.check(card, args.check, args.dc, system=args.system)
        print(result["header"])
        print("non-combat sources:", ", ".join(result["noncombat_sources"]) or "none")
    return 0 if found else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--show", metavar="NAME", help="print the record(s) of rows with this name")
    parser.add_argument("--check", metavar="CHECK", help="with --show: roll CHECK against --dc "
                        "with the records' stated modifiers")
    parser.add_argument("--dc", type=int, default=15, help="DC, effective skill (GURPS) or target number (d100)")
    parser.add_argument("--system", default="3.5e", choices=("3.5e", "5e", "GURPS", "d100"),
                        help="the roll: d20, 3d6 or d100; only that system's records count")
    parser.add_argument("--reviewed", metavar="FILE", nargs="+", help="write the readers' verified "
                        "files into the re-read table (data/noncombat_reviewed.json)")
    args = parser.parse_args(argv)
    if not available():
        print(f"no rows: private export missing at {export_path()}")
        return 1
    if args.reviewed:
        # PowerShell and cmd pass "verified_chunk_*.json" unexpanded.
        paths = [p for named in args.reviewed for p in (sorted(glob.glob(named)) or [named])]
        print(json.dumps(dict(build_reviewed(paths))))
        return 0
    if args.show:
        return show(args)
    counts, ops, cats, screened = report()
    print(json.dumps(dict(families={f: dict(c) for f, c in sorted(counts.items())},
                          categories=dict(cats.most_common()), effects=dict(ops.most_common()),
                          screened_terms=dict(screened.most_common(40))), indent=2))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from scripts.importers import noncombat as _module

    sys.exit(_module.main())
