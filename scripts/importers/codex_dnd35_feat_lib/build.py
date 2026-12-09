"""Build scripts/importers/data/codex_dnd35_feat/rules.json from the private
Codex export.

    python -m scripts.importers.codex_dnd35_feat_lib.build PATH/engine_data.json

For every 3.5 ``feat`` and ``epic_feat`` row the table records the sha256 of
the row's full text (the receipt), the prerequisites parsed from the text's
prerequisite line, and either the hand translation from translations.py or
the reason the row does not convert. The text itself is never written out.

Gap reasons: a hand verdict from translations.G when one exists, otherwise a
keyword classification of the benefit text naming the engine piece the row
would need. The classifier only labels rows that have no translation; it
never produces a rule.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

if __package__:
    from . import translations
else:  # pragma: no cover
    import translations

ROOT = Path(__file__).resolve().parents[3]
TABLE = ROOT / "scripts" / "importers" / "data" / "codex_dnd35_feat" / "rules.json"
FAMILIES = ("feat", "epic_feat")


def row_key(family, book, name):
    return f"{family}|{book}|{name}"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ gaps
# (pattern over the benefit text, gap). First match wins; order puts the
# specific idioms before the general ones.
GAP_RULES = [
    (r"\[metamagic\]|metamagic|metapsionic", "needs primitive: metamagic or metapsionic alteration"),
    (r"item creation|\bcraft\b|scribe|brew|forge (a )?ring", "out of combat: item creation"),
    (r"psionic(ally)? focus", "needs primitive: psionic focus state"),
    (r"essentia|incarnum|soulmeld|chakra", "needs primitive: essentia investment"),
    (r"wild shape", "needs primitive: wild shape"),
    (r"turn or rebuke|turn undead|rebuke undead|turning", "needs primitive: turn or rebuke undead"),
    (r"bardic music|inspire courage|bardic", "needs primitive: bardic music"),
    (r"tactical maneuvers?|tactical options?|\[tactical\]", "needs primitive: tactical-feat trigger sequence"),
    (r"available to cast|\[reserve\]", "needs primitive: reserve feat (highest spell available)"),
    (r"\brage\b|frenzy", "needs primitive: rage state"),
    (r"\bstances?\b", "needs primitive: martial stance state"),
    (r"maneuvers?|initiator", "needs primitive: martial maneuver modification"),
    (r"familiar|animal companion|special mount|summon", "needs primitive: companion or summoned creature"),
    (r"team member|task leader|\[teamwork\]", "needs primitive: teamwork with allies"),
    (r"\bvestige|binder|binding|utterance|truename|mystery|mysteries|shadowcast",
     "needs primitive: binder, truenamer or shadowcaster magic"),
    (r"legacy", "needs primitive: weapon-of-legacy item"),
    (r"breath weapon|exhal", "needs primitive: breath weapon"),
    (r"smite", "needs primitive: smite modifier"),
    (r"sneak attack|skirmish|sudden strike|precision", "needs primitive: precision damage modifier"),
    (r"favored enemy|favored enemies", "needs primitive: favored-enemy condition"),
    (r"stunning (fist|attack)|ki (strike|power|pool)", "needs primitive: monk ki and stunning attack"),
    (r"attacks? of opportunity", "needs primitive: attack of opportunity trigger"),
    (r"\bcharg(e|es|ing)\b", "needs primitive: charge"),
    (r"mounted|\bmount\b|\bride\b", "needs primitive: mounted combat"),
    (r"grappl|\btrip\b|disarm|bull rush|sunder|overrun|feint", "needs primitive: combat maneuver modifier"),
    (r"flank", "needs primitive: flanking condition"),
    (r"two weapons|off-?hand|double weapon|multiweapon", "needs primitive: two-weapon fighting"),
    (r"\bcritical\b|threat range|confirm", "needs primitive: critical threat modifier"),
    (r"ranged|thrown|projectile|\barrows?\b|\bbow\b|crossbow", "needs primitive: ranged-only modifier"),
    (r"saves? against|saving throws? against|bonus on saves", "needs primitive: save bonus against a descriptor"),
    (r"spell resistance|caster level|save dc|difficulty class|\bdc\b|spell slot|spells? per day|"
     r"cast (a |the )?spells?|spellcasting|manifest|power points?",
     "needs primitive: spellcasting or manifesting modifier"),
    (r"hit points?|\bhp\b", "needs primitive: hit point modifier"),
    (r"initiative", "needs primitive: initiative modifier"),
    (r"damage reduction|\bdr\b", "needs primitive: damage reduction modifier"),
    (r"resistance to (acid|cold|fire|electricity|sonic)|energy resistance", "needs primitive: energy resistance modifier"),
    (r"\bspeed\b|\bmove\b|movement|\bfly|flying|climb|swim|jump|\bfeet\b", "needs primitive: movement"),
    (r"strength|dexterity|constitution|intelligence|wisdom|charisma",
     "needs primitive: ability score modifier"),
    (r"checks?\b|ranks?\b|class skill", "needs primitive: skill modifier"),
    (r"fighting defensively|total defense", "needs primitive: fighting defensively or total defense"),
    (r"full attack|full-round action", "needs primitive: full-attack-only option"),
    (r"\b(holy|unholy|axiomatic|anarchic|chaotic|lawful)\b|alignment", "needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling)"),
    (r"times per day|per day|additional (use|time)s?|extra .{0,20}per day", "needs primitive: extra daily uses of a class ability"),
    (r"language|speak|literate|knowledge|lore|follower|cohort|leadership|gold|gp\b|appraise",
     "out of combat: no fight effect"),
    (r"proficien|weapon group|make attack rolls with", "engine built-in: proficiency is a sheet total"),
]
_GAPS = [(re.compile(p, re.I), g) for p, g in GAP_RULES]


def benefit(text):
    m = re.search(r"Bene\W{0,2}(ﬁ|fi|f)\W{0,2}t[s]?\W{0,4}", text, re.I)
    body = text[m.end():] if m else text
    return re.split(r"\n\W{0,4}(Normal|Special)\W", body)[0]


def classify(text):
    if not text:
        return "source: no full text in the export"
    head = text[:300]
    if re.search(r"\[(metamagic|metapsionic)\]", head, re.I):
        return "needs primitive: metamagic or metapsionic alteration"
    if re.search(r"\[item creation\]", head, re.I):
        return "out of combat: item creation"
    body = benefit(text)
    for pattern, gap in _GAPS:
        if pattern.search(body):
            return gap
    return "needs review: no combat mechanic recognised"


# ------------------------------------------------------------------ prerequisites
ABILITIES = {"str": "str", "dex": "dex", "con": "con", "int": "int", "wis": "wis", "cha": "cha"}


def prerequisite_text(text):
    m = re.search(r"Prerequisites?\W{0,3}(.*?)(?:Bene\W{0,2}(?:ﬁ|fi|f)\W{0,2}t|\n\n|$)",
                  text or "", re.I | re.S)
    return " ".join(m.group(1).split()) if m else None


# 3.5 skills (PHB, Expanded Psionics Handbook, Tome of Magic). A ranks item
# naming anything else (OCR damage such as "Fumble", "Knowledge (any)", "X or
# Y") is left for review rather than recorded as a skill the sheet must have.
SKILLS = frozenset(s.casefold() for s in (
    "Appraise", "Autohypnosis", "Balance", "Bluff", "Climb", "Concentration", "Craft",
    "Decipher Script", "Diplomacy", "Disable Device", "Disguise", "Escape Artist", "Forgery",
    "Gather Information", "Handle Animal", "Heal", "Hide", "Intimidate", "Jump", "Knowledge",
    "Listen", "Move Silently", "Open Lock", "Perform", "Profession", "Psicraft", "Ride",
    "Search", "Sense Motive", "Sleight of Hand", "Speak Language", "Spellcraft", "Spot",
    "Survival", "Swim", "Truespeak", "Tumble", "Use Magic Device", "Use Psionic Device",
    "Use Rope"))


def skill_name_ok(name):
    m = re.fullmatch(r"([A-Za-z' ]+?)(?: \(([a-z' ]+)\))?", name)
    return bool(m) and m.group(1).casefold() in SKILLS and m.group(2) not in ("any",)


def parse_prerequisites(text, feat_names):
    """Machine-checkable prerequisites in prc8_feats.check_prerequisites form.
    Items that do not parse are counted under ``review``."""
    raw = prerequisite_text(text)
    if not raw:
        return None
    out, review = {}, 0
    for item in re.split(r",|;|\band\b", raw):
        item = item.strip(" .")
        if not item:
            continue
        m = re.fullmatch(r"(str|dex|con|int|wis|cha)\w*\s+(\d{1,2})", item, re.I)
        if m:
            out.setdefault("abilities", {})[ABILITIES[m.group(1).lower()]] = int(m.group(2))
            continue
        m = re.fullmatch(r"base attack bonus \+?(\d{1,2})", item, re.I)
        if m:
            out["bab"] = int(m.group(1))
            continue
        m = re.fullmatch(r"(?:character level|caster level|manifester level) (\d{1,2})\w*", item, re.I)
        if m and item.lower().startswith("character"):
            out["character_level"] = int(m.group(1))
            continue
        m = re.fullmatch(r"([A-Z][\w ()']+?) (\d{1,2}) ranks?", item)
        if m and skill_name_ok(m.group(1).strip()):
            out.setdefault("skills", {})[m.group(1).strip()] = int(m.group(2))
            continue
        m = re.fullmatch(r"(\w+) level (\d{1,2})\w*", item, re.I)
        if m and m.group(1).lower() not in ("character", "caster", "manifester", "spell"):
            out.setdefault("class_level", {})[m.group(1).capitalize()] = int(m.group(2))
            continue
        if item.casefold() in feat_names:
            out.setdefault("feats", []).append(feat_names[item.casefold()])
            continue
        review += 1
    if review:
        out["review"] = review
    return out


# ------------------------------------------------------------------ build
UA_SCAN = "_md/Unearthed_Arcana.md"


def repair(rows):
    """Private source repairs for translated rows the export has no text for:
    the trait's own section of the owner's Unearthed Arcana scan, from its
    heading line to the end of its Roleplaying Ideas paragraph."""
    sys.path.insert(0, str(ROOT / "scripts" / "importers"))
    import _source_repair

    path = _source_repair.SOURCEBOOKS / UA_SCAN
    text = path.read_text(encoding="utf8", errors="replace") if path.exists() else ""
    found = {}
    for r in rows:
        key = row_key(r.get("fam"), r.get("book"), r["name"])
        spec = translations.T.get(key)
        if r.get("fam") not in FAMILIES or r.get("full") or not spec or "heading" not in spec:
            continue
        m = re.search(rf"(?m)^{re.escape(spec['heading'])}\s*$", text)
        if not m:
            continue
        end = re.search(r"Roleplaying Ideas:.*?(?:\n\s*\n|\Z)", text[m.start():], re.S)
        section = text[m.start():m.start() + (end.end() if end else 1500)]
        if "Benefit:" not in section or "Drawback:" not in section:
            continue
        found[key] = _source_repair.entry("", section, f"{UA_SCAN} line "
                                          f"{_source_repair.line_of(text, m.start())}")
    # Rows whose own text is OCR-damaged: the same feat's section in a second
    # scan (translations.REPAIR names the file, heading line and line count).
    for r in rows:
        key = row_key(r.get("fam"), r.get("book"), r["name"])
        spec = translations.REPAIR.get(key)
        if not spec or not r.get("full"):
            continue
        scan = _source_repair.SOURCEBOOKS / spec["scan"]
        lines = scan.read_text(encoding="utf8", errors="replace").splitlines() if scan.exists() else []
        at = [i for i, line in enumerate(lines) if line.strip() == spec["heading"]]
        if len(at) != 1:
            continue
        section = "\n".join(lines[at[0]:at[0] + spec["lines"]])
        found[key] = _source_repair.entry(r["full"], section, f"{spec['scan']} line {at[0] + 1}")
    _source_repair.save("codex_dnd35_feat", found)
    return found


def build(rows, repairs=None):
    feat_names = {}
    srd = json.loads((ROOT / "scripts" / "feats_srd35.json").read_text(encoding="utf8"))
    for v in srd.values():
        feat_names[v["name"].casefold()] = v["name"]
    for r in rows:
        if r.get("fam") in FAMILIES and len(r["name"]) < 40 and r["name"] == r["name"].title():
            feat_names.setdefault(r["name"].casefold(), r["name"])
    table, seen = {}, {}
    for r in rows:
        if r.get("fam") not in FAMILIES:
            continue
        key = row_key(r["fam"], r.get("book"), r["name"])
        text = r.get("full") or ""
        seen[key] = seen.get(key, 0) + 1
        entry = dict(sha256=digest(text) if text else None)
        prereq = parse_prerequisites(text, feat_names) if text else None
        if prereq is not None:
            entry["prerequisites"] = prereq
        if r["fam"] == "epic_feat" and prereq is not None:
            prereq["epic"] = True
        if seen[key] > 1:
            table[key] = dict(sha256=None, gap="source: duplicate row title in the export")
            continue
        item = (repairs or {}).get(key)
        if key in translations.T and text:
            entry.update(translations.T[key])
            if key in translations.REPAIR:
                if not (item and item.get("row_sha256") == entry["sha256"]):
                    raise SystemExit(f"{key}: damaged row needs its repair (run with --repair)")
                # The row's text is damaged: the numbers were read against a
                # second scan, whose hash and place are the repair receipt.
                entry["repair"] = dict(sha256=digest(item["text"]), source=item["source"])
        elif key in translations.T and item and item.get("row_sha256") == digest(""):
            entry.update(translations.T[key])
            # The export row has no text: the receipt is the scan section's.
            entry["sha256"] = digest(item["text"])
            entry["repair"] = dict(sha256=entry["sha256"], source=item["source"])
        else:
            entry["gap"] = translations.G.get(key) or classify(text)
        table[key] = entry
    missing = set(translations.T) - set(table)
    if missing:
        raise SystemExit("translations for rows not in the export: " + ", ".join(sorted(missing)))
    return table


def write(table, path=TABLE):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(table, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                    encoding="utf8")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sys.path.insert(0, str(ROOT / "scripts"))
    import rule_sources

    sys.path.insert(0, str(ROOT / "scripts" / "importers"))
    import _source_repair

    rows = list(rule_sources.exported(argv[0]))
    if "--repair" in argv:
        print(f"repaired {len(repair(rows))}")
    table = build(rows, _source_repair.load("codex_dnd35_feat"))
    write(table)
    converted = sum(1 for v in table.values() if "rule" in v)
    print(f"{len(table)} rows, {converted} translated -> {TABLE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
