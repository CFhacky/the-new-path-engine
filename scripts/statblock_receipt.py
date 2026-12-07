"""SHA-256 receipt for the combat lines of a local 3.5 stat block.

The bestiary extractions are private local text. Only the hash of a span is
stored, with book and page: the combat lines from "Hit Dice:" up to
"Abilities:", or the skill lines from "Skills:" up to "Feats:".

Usage: python scripts/statblock_receipt.py "Dire Rat" --book MM1
"""

import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import monster_lookup  # noqa: E402


SPANS = {"combat": r"Hit Dice:.*?(?=Abilities:)", "skills": r"Skills:.*?(?=Feats:)"}


def span(name, book, directory=monster_lookup.DEFAULT_BESTIARY, part="combat"):
    found = [
        (lines, b) for lines, b in monster_lookup.Bestiary(directory).find(name, book)
        if b.name.lower() == name.lower()
    ]
    if len(found) != 1:
        raise ValueError(f"expected one {name} block in {book}, found {len(found)}")
    lines, b = found[0]
    body = [ln for ln in lines[b.start:b.end] if not monster_lookup.PAGE.search(ln)]
    text = " ".join(" ".join(body).split())
    match = re.search(SPANS[part], text)
    if not match:
        raise ValueError(f"stat block lacks its {part} span")
    return b.page, match.group(0).strip()


def receipt(name, book, directory=monster_lookup.DEFAULT_BESTIARY, part="combat"):
    page, text = span(name, book, directory, part)
    return dict(name=name, book=book, page=page,
                sha256=hashlib.sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    book = sys.argv[sys.argv.index("--book") + 1] if "--book" in sys.argv else None
    part = sys.argv[sys.argv.index("--part") + 1] if "--part" in sys.argv else "combat"
    print(receipt(sys.argv[1], book, part=part))
