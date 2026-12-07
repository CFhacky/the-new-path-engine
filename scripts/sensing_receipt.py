"""Receipts for the sourced sensing rules. No book text enters the repository.

Each receipt is the SHA-256 of a whitespace-normalised span of the local DMG
3.5 extraction, from a fixed opening phrase to a fixed closing phrase.
Usage: python scripts/sensing_receipt.py [extraction.md]
"""

import hashlib
import json
import sys
from pathlib import Path

DEFAULT = Path(r"I:\Sourcebooks\_text\D&D 3.5e\Core\Dungeon Masters Guide v3.5.md")
PINS = Path(__file__).with_name("sensing_pins.json")
SPANS = {
    # The creature struck knows the attacker's square until it moves; reach
    # over 5 ft gives only the general location.
    "struck": ("If an invisible creature strikes a character", "has not pinpointed the exact location."),
    # A pinpointed invisible creature keeps total concealment (50% miss chance).
    # The extraction reads "Ifa" here; the receipt hashes the text as extracted.
    "pinpointed attack": ("Ifa character tries to attack an invisible creature whose loca",
                          "(and thus a 50% miss chance)."),
}


def span(text, start, end):
    flat = " ".join(text.split())
    a = flat.index(start)
    b = flat.index(end, a) + len(end)
    if flat.find(start, a + 1) != -1:
        raise ValueError("ambiguous span " + start)
    return flat[a:b]


def receipts(path=DEFAULT):
    text = Path(path).read_text(encoding="utf8")
    return {k: hashlib.sha256(span(text, *v).encode()).hexdigest() for k, v in SPANS.items()}


if __name__ == "__main__":
    print(json.dumps(receipts(*(sys.argv[1:] or [DEFAULT])), indent=1))
