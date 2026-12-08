"""Receipts for the Player's Handbook summoning rules. No book text is committed.

Each receipt is the SHA-256 of a whitespace-normalised span of the local
PH 3.5 extraction (OCR, hashed as extracted), from a fixed opening phrase to
a fixed closing phrase, as in ``sensing_receipt``.
Usage: python scripts/summon_receipt.py [extraction.md]
"""

import hashlib
import json
import sys
from pathlib import Path

if __package__:
    from .sensing_receipt import span
else:
    from sensing_receipt import span

DEFAULT = Path(r"I:\Sourcebooks\_text\D&D 3.5e\Core\Players Handbook v3.5.md")
PINS = Path(__file__).with_name("summon_pins.json")
SPANS = {
    # PH p.176: dismissing a (D) spell is a standard action that does not
    # provoke; the caster must be within range of the spell's effect.
    "dismissible": ("(D) Dismissible: If the Duration line ends with", "stop concentrating on your turn."),
    # PH p.287: the Summon Monster 1st-level list, which names the fiendish
    # dire rat. The extraction reads "Ist Level".
    "summon monster i list": ("SUMMON MONSTER Ist Level Celestial dog", "Fiendish snake, Small viper"),
}


def receipts(path=DEFAULT):
    text = Path(path).read_text(encoding="utf8")
    return {k: hashlib.sha256(span(text, *v).encode()).hexdigest() for k, v in SPANS.items()}


def pins():
    return json.loads(PINS.read_text(encoding="utf8"))


if __name__ == "__main__":
    print(json.dumps(receipts(*(sys.argv[1:] or [DEFAULT])), indent=1))
