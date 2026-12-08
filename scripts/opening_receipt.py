"""Receipt for the Player's Handbook flat-footed rule (PH p.137). No book text is committed.

The SHA-256 of a whitespace-normalised span of the local PH 3.5 extraction
(OCR, hashed as extracted), as in ``sensing_receipt``.
Usage: python scripts/opening_receipt.py [extraction.md]
"""

import hashlib
import json
import sys
from pathlib import Path

if __package__:
    from .sensing_receipt import span
    from .summon_receipt import DEFAULT
else:
    from sensing_receipt import span
    from summon_receipt import DEFAULT

PINS = Path(__file__).with_name("opening_pins.json")
SPANS = {
    # Flat-footed before your first regular turn in the initiative order; no
    # Dexterity bonus to AC; uncanny dodge avoids the loss; no attacks of
    # opportunity. The extraction reads "baule" and "flar-foored".
    "flat-footed": ("Flat-Footed: At the start of a baule", "cant make attacks of opportunity."),
}


def receipts(path=DEFAULT):
    text = Path(path).read_text(encoding="utf8")
    return {k: hashlib.sha256(span(text, *v).encode()).hexdigest() for k, v in SPANS.items()}


def pins():
    return json.loads(PINS.read_text(encoding="utf8"))


if __name__ == "__main__":
    print(json.dumps(receipts(*(sys.argv[1:] or [DEFAULT])), indent=1))
