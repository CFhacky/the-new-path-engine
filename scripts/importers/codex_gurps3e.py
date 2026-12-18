"""GURPS 3e Codex rows (creatures, magic items, spells) converted to engine rules.

Source: the owner's private full-text Codex export (engine_data.json, read
with scripts/rule_sources.exported). The text is never committed. What is
committed is engine data plus the sha256 of each row's full text:

* data/codex_gurps3e/creatures.json: each GURPS 3e creature stat block parsed
  by codex_gurps3e_lib/statblock.py (ST, DX, HT, hit points, Dodge, PD, DR,
  damage dice), or the reason it does not parse (OCR lost a value).
* data/codex_gurps3e/rules.json: spells and magic items, hand-translated
  from the text (codex_gurps3e_lib/translate.py), or a named gap. This
  includes the rows whose text was recovered from the sourcebooks
  (``"text_source": "recovered"``).

* data/codex_gurps3e/hand_gaps.json: hand-reviewed gap reasons for creature
  rows whose book entry was read on the page and still gives no fighter (no
  attack, damage with no figure, an attack the engine has no rule for).

``python scripts/importers/codex_gurps3e.py --build EXPORT`` regenerates
both tables from the export. Without the export every function runs from the
committed tables; ``--verify EXPORT`` checks each table entry's sha256
against the export.

A creature row whose Codex text is damaged (a lost label or digit, two
columns run together, two entries under one name) can be read by hand from
the book's page image. The reading is book text, so it stays in the private
source-repair store (_source_repair.py) under a source that begins with
HAND; ``--hand EXPORT FILE...`` loads staged readings into it. The build
parses such a reading with the same stat-block parser and commits the numbers
plus two receipts: the sha256 of the Codex row it replaces and the sha256 and
page of the reading.

Creatures become fight cards in the hybrid GURPS shape of
gcs_gurps.creature_card: hit points, Dodge and DR as printed, each damage
entry of the block as a profile. Two GURPS 3e rules apply to every creature
(B 3e; Bestiary 3e): a creature attacks at its DX (attack accuracy is the
sheets.MARTIAL reference band of DX, gcs_gurps.martial_band), and PD adds to
every active defense, so the hybrid defense is Dodge + PD. A creature has no
parry. The d20 values the hybrid engine also needs (AC, touch, initiative,
saves) use gcs_gurps.FIXTURE, labelled; no GURPS to d20 conversion is
approved (migration/GM_RULINGS_REQUIRED.md). Fighter names are the creature
slug plus "-g3".

    python scripts/importers/codex_gurps3e.py             # counts and gaps
    python scripts/importers/codex_gurps3e.py --markdown  # gap table
"""

import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import _source_repair, gcs_gurps
    from .codex_gurps3e_lib import statblock, translate
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
    import _source_repair
    import gcs_gurps
    from codex_gurps3e_lib import statblock, translate

NAME = "codex_gurps3e"
EDITION = "gurps 3e"
FAMILIES = {"gurps3e_creature": "creature", "gurps3e_item": "item", "gurps3e_spell": "spell"}
DATA = Path(__file__).resolve().parent / "data" / "codex_gurps3e"
CREATURES = DATA / "creatures.json"
RULES = DATA / "rules.json"
# Hand-reviewed gap reasons for creature rows read on the book page that still
# give no fighter. {row key: {"sha256": row text digest, "gap": reason}}; an
# entry applies only while the row's text still hashes to it.
HAND_GAPS = DATA / "hand_gaps.json"
# A stat block read by hand from the page image lives in the private repair
# store; its source begins with this (the same word codex_dnd35_creature uses).
HAND = "hand correction"
Unsupported = gcs_gurps.Unsupported
FIXTURE = gcs_gurps.FIXTURE
FIXTURE_LABEL = gcs_gurps.FIXTURE_LABEL
PHYSICAL = {"cut", "cr", "imp", None}
ENERGY_KIND = {"burn": "fire", "cor": "acid"}
# Plausibility limits for parsed blocks: a value outside them is OCR damage.
LIMITS = dict(dodge=15, pd=10, dr=100, dx=30, ht=30)


def key(family, book, name):
    return f"{family}|{book}|{name}"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def _scripts(name):
    return gcs_gurps._scripts(name)


# ---------------------------------------------------------------------------
# Building the tables from the private export
# ---------------------------------------------------------------------------


def is_hand(repair):
    """True for a private repair entry that is a hand reading of the page."""
    return bool(repair) and repair.get("source", "").startswith(HAND)


@lru_cache(maxsize=1)
def hand_gaps():
    """{row key: {"sha256", "gap"}} of hand-reviewed creature gap reasons."""
    if not HAND_GAPS.exists():
        return {}
    return json.loads(HAND_GAPS.read_text(encoding="utf8"))


def creature_entry(row, repair=None):
    """Committed creature record for one export row: numbers only. ``repair``
    is a private source-repair entry (_source_repair). A hand reading of the
    page (HAND) replaces the row's text and its Codex fields altogether: the
    fields of a damaged row hold wrong values that read without complaint.
    Any other entry is the creature's line in the book's own Creature Table,
    used to fill values the block's OCR lost."""
    full = row["full"]
    entry = dict(sha256=digest(full), page=row.get("page"))
    hand = is_hand(repair) and _source_repair.applies(repair, full)
    if hand:
        p = statblock.parse(repair["text"], None, printed=True)
        entry["repair"] = _source_repair.receipt(repair)
    else:
        p = statblock.parse(full, row.get("f"))
        if p["missing"] and _source_repair.applies(repair, full):
            filled = table_fill(p, repair["text"])
            if filled:
                entry["filled_from_table"] = filled
                entry["repair"] = _source_repair.receipt(repair)
    reviewed = hand_gaps().get(key(row["fam"], row.get("book"), row["name"]))
    if reviewed and reviewed["sha256"] == entry["sha256"]:
        entry["gap"] = reviewed["gap"]
        return entry
    if p["missing"]:
        entry["gap"] = "source: " + ", ".join(p["missing"]) + (
            " not printed in the stat block (read by hand from the page)" if hand
            else " not legible in the stat block (OCR)")
        return entry
    if not hand:
        # Plausibility limits guard against OCR digit runs; a hand reading of
        # the page is taken as printed (DR 120 and DR 400 in the Space Bestiary).
        for k, limit in LIMITS.items():
            if p[k] > limit:
                entry["gap"] = f"source: {k} {p[k]} implausible (OCR)"
                return entry
        if p["hp"] < 1 or p["hp"] > 10 * max(p["st"], 1) + 50:
            entry["gap"] = f"source: hit points {p['hp']} implausible for ST {p['st']} (OCR)"
            return entry
    if p["st"] < 1:
        entry["gap"] = "source: ST 0"
        return entry
    if p.get("basic"):
        # Damage by ST ("Thrust-1 imp"): the Basic Set's damage table at the
        # block's ST (the low end of a range), which GURPS 3e and 4e share
        # (Basic Set 3e revised p. 74; gcs_gurps reads it from GCS).
        basic = p["basic"]
        dice, adds = gcs_gurps.lib.basic_damage(p["st"], basic["mode"])
        p["attacks"] = [dict(dice=dice, adds=adds + basic["adds"], type=basic["type"])]
        p["damage_from"] = "%s%s at ST %d (Basic Set damage table)" % (
            dict(thr="thrust", sw="swing")[basic["mode"]],
            f"{basic['adds']:+d}" if basic["adds"] else "", p["st"])
    entry.update({k: p[k] for k in ("st", "dx", "iq", "ht", "hp", "move", "dodge", "pd", "dr",
                                    "reach", "hp_from", "damage_from")})
    entry["attacks"] = p["attacks"]
    return entry


def rule_entry(row):
    """Committed spell or item record for one export row."""
    family, name = row["fam"], row["name"]
    entry = dict(sha256=digest(row["full"]))
    if family == "gurps3e_spell":
        spec = translate.SPELLS.get(name)
        if spec:
            entry["spell"] = copy.deepcopy(spec)
            entry["params"] = dict(buff=["skill"], level_buff=["skill", "level"],
                                   heal=["skill", "energy"],
                                   area=["skill", "rings", "level"], blocking=["skill"],
                                   resisted=["skill", "energy"] if "energy" in spec
                                   else ["skill"]).get(spec["kind"],
                                                                 ["skill", "energy", "attack"])
        else:
            entry["gap"] = translate.spell_gap(name, row.get("f"))
    else:
        spec = translate.WEAPONS.get(name)
        if spec:
            entry["weapon"] = copy.deepcopy(spec)
            entry["params"] = ["st", "attack", "usage"]
        elif name in translate.SHIELDS:
            entry["defense"] = copy.deepcopy(translate.SHIELDS[name])
            entry["params"] = []
        elif name in translate.ARMOR:
            entry["armor"] = copy.deepcopy(translate.ARMOR[name])
            entry["params"] = ["grade"] if "grades" in entry["armor"] else []
        elif name in translate.HEALS:
            entry["heal"] = copy.deepcopy(translate.HEALS[name])
            entry["params"] = []
        elif name in translate.CASTS:
            entry["casts"] = copy.deepcopy(translate.CASTS[name])
            entry["casts"]["translation"] = copy.deepcopy(translate.SPELLS[entry["casts"]["spell"]])
            entry["params"] = ["energy", "attack"]
        else:
            entry["gap"] = translate.item_gap(name)
    return entry


# ---------------------------------------------------------------------------
# Source repair: the Space Bestiary's Creature Table (pp. 106-110)
# ---------------------------------------------------------------------------
#
# GURPS Space Bestiary prints every creature's numbers twice: in its block and
# in the Creature Table at the back (Page, Creature, ST, DX, IQ, HT,
# Speed/Dodge, PD/DR, Damage, Reach, Size). The scan of the PDF's text layer
# loses different characters in each ("HT: 1 I" in the block is "11" in the
# table). The table line is private book text: it is kept in the private
# source-repair store, and a creature's lost values are filled from it only
# when the table line is the same creature: its ST, DX and IQ equal every one
# of those the block itself reads, and the block reads at least two.

TABLE_PDF = _source_repair.SOURCEBOOKS / "GURPS" / "GURPS 3E" / "gurps 3e - space bestiary.pdf"
TABLE_BOOK = "GURPS Space Bestiary (3e)"
TABLE_FIELDS = ("st", "dx", "iq", "ht", "speed_dodge", "pd_dr", "damage", "reach", "size")


def _table_record(text):
    """{field: printed value} from a stored table line ("ST | DX | ... | Size")."""
    vals = [v.strip() for v in text.split("\n")]
    return dict(zip(TABLE_FIELDS, vals)) if len(vals) == len(TABLE_FIELDS) else None


def table_fill(p, text):
    """Fill p's missing values from a Creature Table line; the filled field
    names, or [] when the line is not provably the same creature."""
    rec = _table_record(text)
    if rec is None:
        return []
    ident = [k for k in ("st", "dx", "iq") if p.get(k) is not None]
    if len(ident) < 2 or any(statblock._first_int(rec[k]) != p[k] for k in ident):
        return []
    got = {}
    ht, hits = statblock._ht(rec["ht"])
    if ht is not None:
        got["ht"], got["hp"] = ht, hits if hits is not None else ht
    got["dx"] = statblock._first_int(rec["dx"]) if re.fullmatch(r"\d+", rec["dx"]) else None
    sd = statblock.pair(rec["speed_dodge"], 99, 15)
    if sd:
        got["move"], got["dodge"] = sd
    pd = statblock.pair(rec["pd_dr"], 10, 100)
    if pd:
        got["pd"], got["dr"] = pd
    attacks = statblock.damage_list(rec["damage"])
    filled = []
    for k in p["missing"]:
        if k == "damage" and attacks:
            p["attacks"] = [dict(dice=n, adds=a, type=t) for n, a, t in attacks]
            p["damage_from"] = "creature table"
            filled.append(k)
        elif k == "hp" and "hp" in got:
            p["hp"] = got["hp"]
            p["hp_from"] = "creature table"
            filled.append(k)
        elif k in got and got[k] is not None:
            p[k] = got[k]
            filled.append(k)
            if k == "dodge" and p.get("move") is None:
                p["move"] = got.get("move")
            if k == "pd" and "dr" in got and p.get("dr") is None:
                p["dr"] = got["dr"]
            if k == "dr" and "pd" in got and p.get("pd") is None:
                p["pd"] = got["pd"]
    p["missing"] = [k for k in p["missing"] if k not in filled and p.get(k) is None
                    and not (k == "damage" and p["attacks"])]
    return filled if not p["missing"] else []


def _table_lines():
    """[(line, pdf page)] of the Creature Table pages of the PDF's text layer."""
    import fitz  # PyMuPDF, only when building from the owner's sourcebooks

    out = []
    doc = fitz.open(str(TABLE_PDF))
    for i, page in enumerate(doc):
        text = page.get_text()
        if i > 10 and ("Creature Table" in text or "CREATURE TABLE" in text):
            out += [(ln.strip(), i + 1) for ln in text.split("\n")]
    return out


def repair(export):
    """Store each damaged Space Bestiary row's Creature Table line (private)."""
    rule_sources = _scripts("rule_sources")
    lines = _table_lines() if TABLE_PDF.exists() else []
    found = {}
    names = {}
    for n, (ln, _) in enumerate(lines):
        names.setdefault(re.sub(r"[^a-z0-9]+", " ", ln.casefold()).strip(), []).append(n)
    for row in rule_sources.exported(export):
        if row.get("fam") != "gurps3e_creature" or row.get("book") != TABLE_BOOK or not row.get("full"):
            continue
        p = statblock.parse(row["full"], row.get("f"))
        if not p["missing"]:
            continue
        hits = names.get(re.sub(r"[^a-z0-9]+", " ", row["name"].casefold()).strip(), [])
        for n in hits:
            vals = [ln for ln, _ in lines[n + 1:n + 1 + len(TABLE_FIELDS)]]
            item = _source_repair.entry(row["full"], "\n".join(vals),
                                        f"{_source_repair.relative(TABLE_PDF)} page {lines[n][1]} "
                                        "(Creature Table)")
            if table_fill(statblock.parse(row["full"], row.get("f")), item["text"]):
                found[key(row["fam"], row.get("book"), row["name"])] = item
                break
    # Entries this command did not make (hand readings, page re-reads) are
    # kept; a table line never replaces a hand reading.
    store = _source_repair.load(NAME)
    store.update({k: v for k, v in found.items() if not is_hand(store.get(k))})
    _source_repair.save(NAME, store)
    return found


_STAGED_SOURCE = re.compile(r"(.+?\.pdf)\b.*?pdf index (\d+(?:-\d+)?)\s*$", re.I)


def hand_repairs(export, files):
    """Load hand-read stat blocks into the private repair store. Each file is
    {any: {"family", "book", "name", "status", "text", "source"}}; an item
    with status "recovered" is stored against the export row of that name,
    under a HAND source naming the PDF and page index it was read from. Every
    other entry of the store is kept. Returns the keys stored."""
    rule_sources = _scripts("rule_sources")
    rows = {key(r["fam"], r.get("book"), r["name"]): r for r in rule_sources.exported(export)
            if r.get("fam") == "gurps3e_creature" and r.get("full")}
    store = _source_repair.load(NAME)
    done = []
    for file in files:
        for item in json.loads(Path(file).read_text(encoding="utf8")).values():
            if item.get("status") != "recovered":
                continue
            k = key(item["family"], item["book"], item["name"])
            if k not in rows:
                raise KeyError("no export row " + k)
            m = _STAGED_SOURCE.match(item["source"])
            if not m:
                raise ValueError("source names no PDF and pdf index: " + k)
            where = (f"{HAND}: stat block read from the page image, "
                     f"{_source_repair.relative(m[1])} pdf index {m[2]}")
            store[k] = _source_repair.entry(rows[k]["full"], item["text"], where)
            done.append(k)
    _source_repair.save(NAME, store)
    return done


def build(export):
    rule_sources = _scripts("rule_sources")
    creatures, rules = {}, {}
    repairs = _source_repair.load(NAME)
    hand_gaps.cache_clear()
    for row in rule_sources.exported(export):
        if row.get("fam") not in FAMILIES or not row.get("full"):
            continue
        k = key(row["fam"], row.get("book"), row["name"])
        if row["fam"] == "gurps3e_creature":
            creatures[k] = creature_entry(row, repairs.get(k))
        else:
            rules[k] = rule_entry(row)
    DATA.mkdir(parents=True, exist_ok=True)
    for path, table in ((CREATURES, creatures), (RULES, rules)):
        path.write_text(json.dumps(table, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                        encoding="utf8")
    tables.cache_clear()
    creature_names.cache_clear()
    _result.cache_clear()
    return len(creatures), len(rules)


def verify(export):
    """[(key, problem)] for every committed entry whose sha256 does not match
    the export's full text, or that the export lacks."""
    rule_sources = _scripts("rule_sources")
    seen = {}
    for row in rule_sources.exported(export):
        if row.get("fam") in FAMILIES and row.get("full"):
            seen[key(row["fam"], row.get("book"), row["name"])] = digest(row["full"])
    bad = []
    creatures, rules = tables()
    for k, entry in {**creatures, **rules}.items():
        if k not in seen:
            bad.append((k, "not in export"))
        elif seen[k] != entry["sha256"]:
            bad.append((k, "sha256 differs"))
    return bad


@lru_cache(maxsize=1)
def tables():
    load = lambda p: json.loads(p.read_text(encoding="utf8")) if p.exists() else {}  # noqa: E731
    return load(CREATURES), load(RULES)


# ---------------------------------------------------------------------------
# Creatures
# ---------------------------------------------------------------------------


def creature_record(name, book=None):
    """(key, entry) for a creature name (any book unless given)."""
    creatures, _ = tables()
    found = [(k, e) for k, e in creatures.items()
             if k.split("|", 2)[2].casefold() == name.casefold()
             and (book is None or k.split("|", 2)[1] == book)]
    if not found:
        raise KeyError("no GURPS 3e creature " + name)
    return sorted(found)[0]


def attack_label(attack):
    adds = attack["adds"]
    if not attack["dice"]:
        # Flat damage ("Damage: 2 hits"): dice 0, the points in adds.
        text = f"{adds} point" + ("s" if adds != 1 else "")
        return f"Attack ({text} {attack['type']})" if attack["type"] else f"Attack ({text})"
    text = f"{attack['dice']}d" + (f"{adds:+d}" if adds else "")
    return f"Attack ({text} {attack['type']})" if attack["type"] else f"Attack ({text})"


def creature_card(name, *, fused, book=None):
    """An engine sheet card for a GURPS 3e creature. ``fused`` supplies the
    d20 values (ac, touch, initiative, saves, accuracy); FIXTURE is the
    labelled fixture. Raises Unsupported with the gap when it does not parse."""
    if not isinstance(fused, dict) or set(fused) != set(FIXTURE):
        raise ValueError("explicit fused d20 values required: " + ", ".join(sorted(FIXTURE)))
    k, e = creature_record(name, book)
    if "gap" in e:
        raise Unsupported(e["gap"])
    accuracy = (gcs_gurps.martial_band(e["dx"]) if fused["accuracy"] == "martial_band"
                else int(fused["accuracy"]))
    abilities, omitted = {}, []
    for attack in e["attacks"]:
        effect = dict(op="profile", accuracy=accuracy, dice=f"{attack['dice']}d6",
                      bonus=attack["adds"])
        if not attack["dice"]:
            # Flat points: N one-sided dice. Every such die shows its maximum,
            # so the engine's Fury rule (a bonus die when all base dice are
            # maxed) is switched off; with it every hit of a printed "1 point"
            # did 2.
            effect.update(dice=f"{attack['adds']}d1", bonus=0, fury=False)
        if attack["type"] in ENERGY_KIND:
            effect["damage_kind"] = ENERGY_KIND[attack["type"]]
        label = attack_label(attack)
        while label in abilities:
            label += " (again)"
        abilities[label] = dict(time="main", effects=[effect])
        if attack["type"] in ("cut", "imp"):
            note = f"{label}: GURPS wounding modifier for {attack['type']} (the hybrid engine applies none)"
            if note not in omitted:
                omitted.append(note)
    if e["damage_from"] == "description":
        omitted.append("damage read from the description (the stat block prints none)")
    hand = is_hand(e.get("repair"))
    if hand and e.get("move") is None:
        omitted.append("Speed (the block prints a dash: a vacuum dweller)")
    if e["reach"] and e["reach"].replace(" ", "") not in ("C", "1", "C,1"):
        omitted.append("reach " + e["reach"])
    if any(a["dice"] == 1 and a["adds"] < -2 for a in e["attacks"]):
        omitted.append("GURPS minimum damage of 1 per hit for cutting and impaling")
    omitted.append("special abilities, poisons and behaviour in the description")
    defense = e["dodge"] + e["pd"]
    _, book_name, card_name = k.split("|", 2)
    if card_name.isupper():
        card_name = card_name.title()
    card = {
        "name": card_name,
        "system": "35",
        "status": "GURPS 3e stat block conversion",
        "source": f"{book_name} p. {e.get('page')} (Codex export sha256 {e['sha256']})" + (
            f"; {e['repair']['source']} (sha256 {e['repair']['sha256']})" if hand else ""),
        "scope": "GURPS 3e stat block: hit points, Dodge + PD, DR and printed damage; d20 "
        "values supplied by the caller; everything else is listed under omitted.",
        "reviewed": False,
        "hp": e["hp"],
        "ac": int(fused["ac"]),
        "touch": int(fused["touch"]),
        "dr": e["dr"],
        "sr": 0,
        "defense": defense,
        "dodge": defense,
        "initiative": int(fused["initiative"]),
        "bab": accuracy,
        "saves": {kk: int(v) for kk, v in fused["saves"].items()},
        "abilities": abilities,
        "omitted": omitted,
        # The resisting attributes of a resisted spell (abilities.Turn.quick_contest).
        "native_attributes": {k: e[k] for k in ("st", "dx", "iq", "ht") if type(e.get(k)) is int},
        "notes": [f"GURPS 3e ST {e['st']}, DX {e['dx']}, IQ {e.get('iq')}, HT {e['ht']}, "
                  f"hit points {e['hp']} ({e['hp_from']}), Move {e.get('move')}, "
                  f"Dodge {e['dodge']} + PD {e['pd']}, DR {e['dr']}",
                  "no parry (3e animal): hybrid defense is Dodge + PD",
                  "ranges printed in the block (ST 18-24) use the low end"],
    }
    if hand:
        card["notes"].append("the Codex text of this entry is damaged: the stat block was read by "
                             "hand from the book's page (where the block prints * for Damage, the "
                             "figure is the description's)")
    if e["damage_from"].startswith(("thrust", "swing")):
        card["notes"].append("damage by ST: " + e["damage_from"])
    return gcs_gurps.d20(card)


def creature_report(name, *, fused, reviewed=False, book=None):
    import tempfile
    characters = _scripts("characters")
    card = creature_card(name, fused=fused, book=book)
    card["reviewed"] = reviewed
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "g3-creature.json"
        p.write_text(json.dumps(card), encoding="utf8")
        return characters.compile_files([p])


BOOK_TAGS = {"GURPS Bestiary (3e)": "b", "GURPS Fantasy Bestiary (3e)": "fb",
             "GURPS Space Bestiary (3e)": "sb", "GURPS Dinosaurs (3e)": "dino"}


@lru_cache(maxsize=1)
def creature_names():
    """{fighter name: (creature name, book)} for every creature that converts.
    A name two books share goes to the first book in key order; the others get
    the book tag before -g3 (aurochs-g3, aurochs-dino-g3). Creatures read by
    hand from the page come after the rest, so a fighter name that already
    stood for another book's creature keeps it (leopard-g3 is the Dinosaurs
    leopard; the Bestiary's, read by hand later, is leopard-b-g3)."""
    creatures, _ = tables()
    out = {}
    for k in sorted(creatures, key=lambda k: (is_hand(creatures[k].get("repair")), k)):
        if "gap" in creatures[k]:
            continue
        _, book, name = k.split("|", 2)
        fighter = slug(name) + "-g3"
        if fighter in out:
            fighter = slug(name) + "-" + BOOK_TAGS.get(book, slug(book)) + "-g3"
        out.setdefault(fighter, (name, book))
    return out


def fight_sheet(name):
    """(compiled report, actor settings, notes) for a fighter name from
    creature_names(), or None. fight.py calls this next to gcs_gurps."""
    found = creature_names().get(name)
    if found is None:
        return None
    report = creature_report(found[0], book=found[1], fused=dict(FIXTURE), reviewed=True)
    notes = [FIXTURE_LABEL] + ["left out: " + x for x in report["card"].get("omitted", [])]
    return report, {}, notes


# ---------------------------------------------------------------------------
# Spells and items
# ---------------------------------------------------------------------------


def _rule_entry(family, name, book=None):
    _, rules = tables()
    found = [(k, e) for k, e in rules.items()
             if k.startswith(family + "|") and k.split("|", 2)[2].casefold() == name.casefold()
             and (book is None or k.split("|", 2)[1] == book)]
    if not found:
        raise KeyError(f"no {family} row {name}")
    return sorted(found)[0]


def validate_rule(rule):
    """The abilities.py checks a sheet ability gets: fields, window, effects."""
    abilities = _scripts("abilities")
    unknown = set(rule) - abilities.KEYS
    if unknown:
        raise ValueError("unknown ability field " + str(unknown))
    if rule["time"] not in abilities.TIMES:
        raise ValueError("invalid window")
    if "fatigue" in rule and (type(rule["fatigue"]) is not int or rule["fatigue"] < 0):
        raise ValueError("invalid fatigue")
    if "seconds" in rule:
        abilities.validate_seconds(rule)
    for e in rule["effects"]:
        abilities.validate_effect(e, set(rule.get("cost", {})))


def _timed(rule, spec):
    """A multi-second casting time on the rule (abilities.validate_seconds)."""
    if spec.get("seconds"):
        rule["seconds"] = spec["seconds"]
    validate_rule(rule)
    return rule


def area_rule(name, spec, *, skill, rings, level):
    """(rule, energy, omitted) for an area spell: a persistent area on the
    subject's hex dealing the stated damage to each creature in it at the
    start of its own turns, for the spell's duration in seconds."""
    if type(rings) is not int or not 1 <= rings <= 20:
        raise ValueError("rings must be 1 to 20")
    lo, hi = spec["intensity"]
    level = lo if level is None else level
    if type(level) is not int or not lo <= level <= hi:
        raise ValueError(f"level must be {lo} to {hi}")
    energy = max(spec["base"] * level * rings, spec["min_cost"])
    if "mods" in spec:
        # Modifiers on each creature that starts its turn in the area, held
        # until its next turn starts (when the area applies them again).
        inner = [dict(op="mod", target="other", stat=stat, value=value, until="start",
                      group=f"g3.{slug(name)}.{stat}") for stat, value in spec["mods"]]
    else:
        if "tiers" in spec:
            dice, adds = spec["tiers"][level - lo]
        else:
            dice, adds = spec["damage"][0] * level, spec["damage"][1] * level
        inner = [dict(op="energy", target="other", kind="physical",
                      value=f"{dice}d6{adds:+d}" if adds else f"{dice}d6")]
    area = dict(op="area", target="other", center="other", radius=max(1, 3 * (rings - 1)),
                rounds=spec["rounds"], pulse="occupant", effects=inner)
    rule = dict(time="main", manual=True, fatigue=energy,
                effects=[dict(op="native_check", skill=skill, effects=[area])])
    return _timed(rule, spec), energy, list(spec.get("omitted", [])) + [
        "skill -1 per hex of distance to the area (fold into skill)"]


def _lasting(spec):
    """The expiry fields of a spell's modifiers: ``turns`` seconds (one
    engine turn each) on the holder, else the whole encounter."""
    if spec.get("turns"):
        return dict(until="end", turns=spec["turns"])
    return dict(until="encounter")


def blocking_rule(name, spec, *, skill):
    """(rule, energy, omitted) for a Blocking spell: a before rule whose
    spell roll cancels the attack about to land (abilities.blocking_cancel)."""
    rule = dict(time="before", fatigue=spec["cost"],
                effects=[dict(op="native_check", skill=skill, effects=[dict(op="cancel")])])
    trigger = spec.get("trigger")
    if trigger == "ranged":
        rule["ranged_trigger"] = True
    elif trigger == "melee":
        rule["melee_trigger"] = True
    validate_rule(rule)
    return rule, spec["cost"], list(spec.get("omitted", [])) + [
        "one blocking spell per turn: the defender's reaction",
        "fatigue is counted, not limited (no FP pool)"]


def spell_rule(name, spec, *, skill, energy=None, level=None, attack=0, rings=None):
    """(rule, energy spent, omitted) for one translated spell spec."""
    if type(skill) is not int:
        raise ValueError("spell skill required")
    omitted = list(spec.get("omitted", []))
    kind = spec["kind"]
    if kind == "area":
        return area_rule(name, spec, skill=skill, rings=rings, level=level)
    if kind == "blocking":
        return blocking_rule(name, spec, skill=skill)
    if kind == "resisted":
        # The quick contest is the spell roll: skill against the subject's
        # resisting attribute (translate.py, Resisted Spells).
        scale = 1
        if "energy" in spec:
            lo, hi = spec["energy"]
            if type(energy) is not int or not lo <= energy <= hi:
                raise ValueError(f"energy must be {lo} to {hi}")
            scale = energy
        else:
            energy = spec["cost"]
        effects = [dict(op="mod", target="other", stat=stat, value=value * scale,
                        group=f"g3.{slug(name)}.{stat}", **_lasting(spec))
                   for stat, value in spec["effects"]]
        if "damage" in spec:
            dice, adds, dkind = spec["damage"]
            value = f"{dice * scale}d6" + (f"{adds * scale:+d}" if adds else "")
            effects.append(dict(op="energy", target="other", kind=dkind, value=value))
        rule = dict(time="main", manual=True, fatigue=energy,
                    effects=[dict(op="quick_contest", target="other", skill=skill,
                                  resist=spec["resist"], effects=effects)])
        return _timed(rule, spec), energy, omitted
    if kind == "buff":
        energy = spec["cost"]
        effects = [dict(op="mod", stat=stat, value=value, group=f"g3.{slug(name)}.{stat}",
                        **_lasting(spec)) for stat, value in spec["mods"]]
    elif kind == "level_buff":
        lo, hi = spec["levels"]
        if type(level) is not int or not lo <= level <= hi:
            raise ValueError(f"level must be {lo} to {hi}")
        energy = spec["cost_per_level"] * level
        effects = [dict(op="mod", stat=spec["stat"], value=level,
                        group=f"g3.{slug(name)}.{spec['stat']}", **_lasting(spec))]
    else:
        lo, hi = spec["energy"]
        if type(energy) is not int or not lo <= energy <= hi:
            raise ValueError(f"energy must be {lo} to {hi}")
        if kind == "heal":
            effects = [dict(op="heal", value=spec["per"] * energy)]
        else:
            dice, adds = spec["per"]
            effect = dict(op="profile", accuracy=int(attack), dice=f"{dice * energy}d6",
                          bonus=adds * energy)
            if spec.get("dtype"):
                effect["damage_kind"] = spec["dtype"]
            if kind == "jet":
                effect.update(ranged=True,
                              max_range=3 * spec.get("hexes_per", dice) * energy)
            elif kind == "missile":
                effect.update(ranged=True, max_range=3 * spec["max_yards"])
            effects = [effect]
    rule = dict(time="main", manual=True, fatigue=energy,
                effects=[dict(op="native_check", skill=skill, effects=effects)])
    return _timed(rule, spec), energy, omitted


def compile_spell(name, *, skill, energy=None, level=None, attack=0, rings=None, book=None):
    """({label: rule}, receipt) for a translated GURPS 3e spell: a 3d6 check
    against ``skill`` paying ``energy`` (or ``level`` for Shield) as fatigue."""
    k, entry = _rule_entry("gurps3e_spell", name, book)
    if "gap" in entry:
        raise Unsupported(entry["gap"])
    rule, energy, omitted = spell_rule(name, entry["spell"], skill=skill, energy=energy,
                                       level=level, attack=attack, rings=rings)
    _, book_name, row_name = k.split("|", 2)
    receipt = dict(source=f"{book_name} (Codex export sha256 {entry['sha256']})",
                   sha256=entry["sha256"], name=row_name, energy=energy, omitted=omitted)
    return {row_name: rule}, receipt


def compile_item(name, *, st=10, attack=0, usage=None, energy=None, grade=None, book=None):
    """({label: rule}, receipt) for a translated GURPS 3e magic item: a weapon
    (the base weapon's GCS damage, or the thrust/swing damage the text states,
    at the wielder's ST plus Might, plus Puissance), a shield's PD as a
    defense modifier for the encounter, a stated amount of healing, or a
    translated spell it casts."""
    k, entry = _rule_entry("gurps3e_item", name, book)
    if "gap" in entry:
        raise Unsupported(entry["gap"])
    _, book_name, row_name = k.split("|", 2)
    if "casts" in entry:
        cast = entry["casts"]
        lo = cast["translation"].get("energy", (1, 1))[0]
        rule, spent, omitted = spell_rule(cast["spell"], cast["translation"], skill=cast["skill"],
                                          energy=lo if energy is None else energy, attack=attack)
        receipt = dict(source=f"{book_name} (Codex export sha256 {entry['sha256']})",
                       sha256=entry["sha256"], name=row_name, casts=cast["spell"],
                       skill=cast["skill"], energy=spent,
                       omitted=list(cast.get("omitted", [])) + omitted)
        return {f"{row_name}: {cast['spell']}": rule}, receipt
    if "armor" in entry:
        # Worn armor: PD as the defense modifier, DR as a dr modifier. An armor
        # whose PD and DR the text gives by grade takes ``grade`` (default the
        # first listed).
        spec = dict(entry["armor"])
        if "grades" in spec:
            grades = {g: (pd, dr) for g, pd, dr in spec.pop("grades")}
            grade = next(iter(grades)) if grade is None else grade
            if grade not in grades:
                raise ValueError("grade must be one of " + ", ".join(grades))
            spec["pd"], spec["dr"] = grades[grade]
            spec["grade"] = grade
        elif grade is not None:
            raise ValueError(f"{name} has no grades")
        group = f"g3.{slug(row_name)}"
        effects = [dict(op="mod", stat="defense", value=spec["pd"], until="encounter",
                        group=group + ".pd")] if spec["pd"] else []
        effects.append(dict(op="mod", stat="dr", value=spec["dr"], until="encounter",
                            group=group + ".dr"))
        rule = dict(time="initial", effects=effects)
        validate_rule(rule)
        receipt = dict(source=f"{book_name} (Codex export sha256 {entry['sha256']})",
                       sha256=entry["sha256"], name=row_name, pd=spec["pd"], dr=spec["dr"],
                       omitted=list(spec.get("omitted", [])))
        if "grade" in spec:
            receipt["grade"] = spec["grade"]
        return {row_name: rule}, receipt
    if "heal" in entry:
        # An item that heals a stated amount: one heal effect, a main action.
        spec = entry["heal"]
        rule = dict(time="main", effects=[dict(op="heal", value=spec["value"])])
        validate_rule(rule)
        receipt = dict(source=f"{book_name} (Codex export sha256 {entry['sha256']})",
                       sha256=entry["sha256"], name=row_name, heal=spec["value"],
                       omitted=list(spec.get("omitted", [])))
        return {row_name: rule}, receipt
    if "defense" in entry:
        spec = entry["defense"]
        rule = dict(time="initial", effects=[dict(op="mod", stat="defense", value=spec["pd"],
                                                  until="encounter", group=f"g3.{slug(row_name)}.pd")])
        validate_rule(rule)
        receipt = dict(source=f"{book_name} (Codex export sha256 {entry['sha256']})",
                       sha256=entry["sha256"], name=row_name, pd=spec["pd"],
                       omitted=list(spec.get("omitted", []))
                       + ["shield PD counts only while the shield is ready"])
        return {row_name: rule}, receipt
    spec = entry["weapon"]
    if "modes" in spec:
        # Damage stated in the text: a GCS-shaped weapon record built from it.
        # A stated range ("600/600") and Acc make the mode a ranged profile.
        row = dict(weapons=[dict(usage=m["usage"], reach=m.get("reach"),
                                 strength=m.get("strength", ""), range=m.get("range"),
                                 accuracy=m.get("accuracy"),
                                 damage=dict(st=m["st"], base=m["base"], type=m["type"]))
                            for m in spec["modes"]])
        base = dict(stated="damage stated in the item text")
    else:
        path, row = gcs_gurps.find("gear", spec["base"], "GURPS Basic Set", strict_book=True)
        base = gcs_gurps.receipt(path, row)
    weapon = gcs_gurps.choose_weapon(row, usage if usage is not None else spec.get("usage"))
    strength = int(st) + spec.get("might", 0)
    effect, notes = gcs_gurps.weapon_effect(weapon, st=strength, attack=attack)
    effect["bonus"] = effect.get("bonus", 0) + spec["puissance"]
    rule = dict(time="main", effects=[effect])
    validate_rule(rule)
    omitted = list(spec.get("omitted", [])) + notes + gcs_gurps.other_modes(row, weapon)
    if spec.get("accuracy"):
        omitted.append(f"Accuracy +{spec['accuracy']} to weapon skill (fold into attack)")
    if spec.get("might"):
        omitted.append(f"Might +{spec['might']} applied to damage only (ST {st} -> {strength})")
    receipt = dict(source=f"{book_name} (Codex export sha256 {entry['sha256']})",
                   sha256=entry["sha256"], name=row_name, base=base,
                   puissance=spec["puissance"], omitted=omitted)
    return {row_name: rule}, receipt


# ---------------------------------------------------------------------------
# Codex rows (plug-in contract)
# ---------------------------------------------------------------------------

SAMPLE = dict(skill=12, energy=1, attack=5, st=10)


def convert_row(family, book, name):
    kind = FAMILIES.get(family)
    if kind is None:
        return None
    base = dict(family=family, kind=kind, name=name, book=book)
    try:
        if kind == "creature":
            card = creature_card(name, fused=FIXTURE, book=book)
            return dict(base, status="converted", rules=card["abilities"], card=card)
        if kind == "spell":
            rules, receipt = compile_spell(name, book=book, skill=SAMPLE["skill"],
                                           energy=_sample_energy(name, book), level=1,
                                           attack=SAMPLE["attack"], rings=1)
        else:
            rules, receipt = compile_item(name, book=book, st=SAMPLE["st"],
                                          attack=SAMPLE["attack"])
        return dict(base, status="converted", rules=rules, receipt=receipt)
    except KeyError:
        return dict(base, status="unsupported", tag="source: no full text in the Codex export")
    except Unsupported as exc:
        return dict(base, status="unsupported", tag=exc.tag)


def _sample_energy(name, book):
    _, entry = _rule_entry("gurps3e_spell", name, book)
    spec = entry.get("spell") or {}
    return spec["energy"][0] if "energy" in spec else None


@lru_cache(maxsize=None)
def _result(family, book, name):
    return convert_row(family, book, name)


def codex_converted(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return False
    result = _result(family, book, name)
    return bool(result) and result["status"] == "converted"


def codex_gap(edition, family, book, name):
    if edition != EDITION or family not in FAMILIES:
        return None
    result = _result(family, book, name)
    return None if result is None or result["status"] == "converted" else result["tag"]


def codex_rows():
    creatures, rules = tables()
    return tuple(tuple(k.split("|", 2)) for k in sorted({**creatures, **rules}))


def convert_codex():
    return [_result(f, b, n) for f, b, n in codex_rows()]


def summary(results):
    counts = {f: Counter() for f in FAMILIES}
    for r in results:
        counts[r["family"]][r["status"]] += 1
    gaps = Counter(r["tag"] for r in results if r["status"] != "converted")
    return counts, gaps


def markdown(results=None):
    results = convert_codex() if results is None else results
    counts, gaps = summary(results)
    lines = ["| Codex family | Rows with text | Converted |", "|---|---:|---:|"]
    for family in FAMILIES:
        c = counts[family]
        lines.append(f"| {family} | {sum(c.values())} | {c['converted']} |")
    lines += ["", "| Gap | Rows |", "|---|---:|"]
    for tag, n in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {tag} | {n} |")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--build", type=Path, metavar="EXPORT", help="regenerate the tables")
    p.add_argument("--repair", type=Path, metavar="EXPORT",
                   help="find Creature Table lines for damaged blocks (private store)")
    p.add_argument("--hand", nargs="+", type=Path, metavar=("EXPORT", "FILE"),
                   help="load hand-read stat blocks (staged JSON files) into the private store")
    p.add_argument("--verify", type=Path, metavar="EXPORT", help="check sha256 receipts")
    p.add_argument("--markdown", action="store_true")
    args = p.parse_args(argv)
    if args.repair:
        print(f"repaired {len(repair(args.repair))} (store {_source_repair.path(NAME)})")
    if args.hand:
        if len(args.hand) < 2:
            p.error("--hand needs the export and at least one staged file")
        done = hand_repairs(args.hand[0], args.hand[1:])
        print(f"{len(done)} hand readings stored (store {_source_repair.path(NAME)})")
    if args.build:
        print("creatures %d, spells and items %d" % build(args.build))
    if args.verify:
        bad = verify(args.verify)
        print(f"{len(bad)} entries differ from the export")
        for k, why in bad[:20]:
            print(f"  {k}: {why}")
        return 1 if bad else 0
    results = convert_codex()
    if args.markdown:
        print(markdown(results))
    else:
        counts, gaps = summary(results)
        print(json.dumps(dict(counts={k: dict(v) for k, v in counts.items()},
                              gaps=dict(gaps.most_common(25)),
                              fighters=len(creature_names())), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
