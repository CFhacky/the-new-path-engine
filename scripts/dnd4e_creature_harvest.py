#!/usr/bin/env python3
"""dnd4e_creature_harvest.py - index D&D 4e monster stat blocks.

The 4e books sit on I:\\Sourcebooks only as page-order text: the Neverwinter
Campaign Setting and Dragon Magazine #364-#417. This builds the FOURTH-EDITION
creature index, stamped "system": "D&D 4e" and kept apart from the 3.5e
creature index. Each row holds names and numbers only: level, role, XP, HP,
initiative, the four defenses, the six ability scores and the first melee
attack's bonus, defense and damage. Its span sha256 is a receipt for the
source lines; no book text is copied.

    reference/dnd4e_creature_index.json
    reference/dnd4e_creature_index.md

A 4e block (MM3 format, 2010 onward) is a NAME line, "Level N Role", a size
and type line, "XP N", "HP N; Bloodied N", "Initiative +N" and "AC N,
Fortitude N, Reflex N, Will N". Detection anchors on the defense line and
walks up to the level line. A configured source whose file is missing prints
NO COVERAGE.

    python scripts/dnd4e_creature_harvest.py            # (re)build the index
    python scripts/dnd4e_creature_harvest.py --selftest
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

CORPUS = Path(r"I:\Sourcebooks\_text")
REPO = Path(__file__).resolve().parent.parent
OUT_JSON = REPO / "reference" / "dnd4e_creature_index.json"
OUT_MD = REPO / "reference" / "dnd4e_creature_index.md"
SYSTEM = "D&D 4e"

PAGE = re.compile(r"\[PDF page (\d+)\]")
LEVEL = re.compile(r"^Level (\d+) ((?:Elite |Solo )?(?:Soldier|Brute|Skirmisher|Lurker|Artillery|Controller)(?: Leader)?|Minion(?: \w+)?)\b")
DEFENSES = re.compile(r"^AC (\d+), Fortitude (\d+), Reflex (\d+), Will (\d+)")
XP = re.compile(r"^XP (\d[\d,]*)")
HP = re.compile(r"^HP (\d+); Bloodied (\d+)")
MINION_HP = re.compile(r"^HP 1;")
INIT = re.compile(r"^Initiative ([+\-]\d+)")
SCORE = re.compile(r"\b(Str|Con|Dex|Int|Wis|Cha) (\d+) \(([+\-]\d+)\)")
MELEE = re.compile(r"^Attack: Melee (\d+) \([^)]*\); ([+\-]\d+) vs\. (AC|Fortitude|Reflex|Will)")
HIT = re.compile(r"^Hit: (\d+d\d+)(?: \+ (\d+))? (?:\w+ )?damage")
FIELDS = (
    "name book page start end system level role type ac fortitude reflex will xp hp bloodied initiative "
    "str con dex int wis cha melee_power melee_reach melee_bonus melee_defense melee_dice melee_damage_bonus"
).split()
END = re.compile(r"^(Alignment|Languages|Equipment)\b")


def sources(base):
    out = [("ncs", "Neverwinter Campaign Setting (4e)",
            base / "Forgotten Realms" / "3e-3.5e Regional" / "Neverwinter Campaign Setting (4e).md")]
    for n in range(364, 418):
        out.append((f"dragon{n}", f"Dragon Magazine #{n}", base / "Dragon Magazine" / f"Dragon Magazine #{n}.md"))
    return out


def detect(lines, book):
    page, pages = 0, []
    for line in lines:
        m = PAGE.search(line)
        page = int(m.group(1)) if m else page
        pages.append(page)
    rows = []
    for i, line in enumerate(lines):
        d = DEFENSES.match(line.strip())
        if not d:
            continue
        level = next((j for j in range(i - 1, max(i - 8, -1), -1) if LEVEL.match(lines[j].strip())), None)
        if level is None or level == 0:
            continue
        lv = LEVEL.match(lines[level].strip())
        end = next((j for j in range(i, min(i + 120, len(lines))) if END.match(lines[j].strip())), None)
        if end is None:
            continue
        while end + 1 < len(lines) and END.match(lines[end + 1].strip()):
            end += 1
        start = level - 1
        body = [x.strip() for x in lines[start:end + 1]]
        row = dict.fromkeys(FIELDS)
        row.update(
            name=body[0], book=book, page=pages[start], start=start + 1, end=end + 1, system=SYSTEM,
            level=int(lv.group(1)), role=lv.group(2),
            type=body[2] if len(body) > 2 else None,
            ac=int(d.group(1)), fortitude=int(d.group(2)), reflex=int(d.group(3)), will=int(d.group(4)),
        )
        for x in body:
            if XP.match(x) and row["xp"] is None:
                row["xp"] = int(XP.match(x).group(1).replace(",", ""))
            if HP.match(x) and row["hp"] is None:
                row["hp"], row["bloodied"] = int(HP.match(x).group(1)), int(HP.match(x).group(2))
            if MINION_HP.match(x) and row["hp"] is None:
                row["hp"] = 1
            if INIT.match(x) and row["initiative"] is None:
                row["initiative"] = int(INIT.match(x).group(1))
            for name, score, _ in SCORE.findall(x):
                if row[name.lower()] is None:
                    row[name.lower()] = int(score)
        for k, x in enumerate(body):
            m = MELEE.match(x)
            h = m and next((HIT.match(y) for y in body[k + 1:k + 3] if HIT.match(y)), None)
            if h:
                power = re.sub(r"^\S\s+", "", body[k - 1])
                row.update(
                    melee_power=re.sub(r"\s+\S\s+(At-Will|Encounter|Daily|Recharge.*)$", "", power),
                    melee_reach=int(m.group(1)), melee_bonus=int(m.group(2)), melee_defense=m.group(3),
                    melee_dice=h.group(1), melee_damage_bonus=int(h.group(2) or 0),
                )
                break
        row["span_sha256"] = hashlib.sha256("\n".join(lines[start:end + 1]).encode("utf8")).hexdigest()
        rows.append(row)
    return rows


def harvest(base=CORPUS):
    out = []
    for key, book, path in sources(base):
        if not path.exists():
            out.append(dict(key=key, book=book, system=SYSTEM, coverage=f"NO COVERAGE - extraction missing: {path.name}", monsters=[]))
            continue
        raw = path.read_bytes()
        rows = detect(raw.decode("utf8", errors="replace").splitlines(), book)
        out.append(dict(key=key, book=book, system=SYSTEM, file_sha256=hashlib.sha256(raw).hexdigest(),
                        coverage=f"ok - {len(rows)} monsters from {path.name}", monsters=rows))
    return out


def write(groups):
    total = sum(len(g["monsters"]) for g in groups)
    OUT_JSON.write_text(json.dumps(dict(generated_by="scripts/dnd4e_creature_harvest.py", system=SYSTEM,
                                        corpus=str(CORPUS), total_monsters=total, sources=groups),
                                   indent=1, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")
    md = ["# D&D 4e creature index", "",
          "Generated by `scripts/dnd4e_creature_harvest.py`. Don't hand-edit; rerun the harvest. "
          "These are D&D 4th Edition monsters, source material for translation, not campaign rules. "
          "Rows hold names and numbers only, with a sha256 receipt of each block's source lines.", ""]
    for g in groups:
        if not g["monsters"]:
            continue
        md += [f"## {g['book']} - {len(g['monsters'])} monsters", "",
               "| Monster | Level | Role | HP | AC/Fort/Ref/Will | Melee | Page |", "|---|---|---|---|---|---|---|"]
        for m in g["monsters"]:
            melee = "-" if m["melee_bonus"] is None else (
                f"+{m['melee_bonus']} vs. {m['melee_defense']}, {m['melee_dice']}+{m['melee_damage_bonus']}")
            md.append(f"| {m['name']} | {m['level']} | {m['role']} | {m['hp'] if m['hp'] is not None else '-'} | "
                      f"{m['ac']}/{m['fortitude']}/{m['reflex']}/{m['will']} | {melee} | {m['page']} |")
        md.append("")
    OUT_MD.write_text("\n".join(md), encoding="utf8", newline="\n")
    return total


FIXTURE = """## [PDF page 7]
Sample Guard
Level 2 Soldier
Small natural humanoid
XP 125
HP 36; Bloodied 18
Initiative +4
AC 18, Fortitude 14, Reflex 13, Will 13
Standard Actions
m Short Sword (weapon) F At-Will
Attack: Melee 1 (one creature); +7 vs. AC
Hit: 1d6 + 3 damage.
Str 13 (+2) Dex 16 (+4) Wis 12 (+2)
Con 12 (+2) Int 9 (+0) Cha 10 (+1)
Alignment evil Languages Common
"""


def selftest():
    rows = detect(FIXTURE.splitlines(), "fixture")
    assert len(rows) == 1, rows
    r = rows[0]
    assert (r["name"], r["page"], r["level"], r["role"], r["hp"], r["xp"], r["initiative"]) == (
        "Sample Guard", 7, 2, "Soldier", 36, 125, 4), r
    assert (r["ac"], r["fortitude"], r["reflex"], r["will"], r["str"], r["dex"], r["cha"]) == (18, 14, 13, 13, 13, 16, 10), r
    melee = {k[6:]: r[k] for k in FIELDS if k.startswith("melee_")}
    assert melee == dict(power="Short Sword (weapon)", reach=1, bonus=7, defense="AC", dice="1d6", damage_bonus=3), r
    print("selftest ok")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    if ap.parse_args().selftest:
        sys.exit(selftest())
    print(write(harvest()), "monsters")
