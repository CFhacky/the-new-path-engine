"""Shared sensing rules from the D&D 3.5 SRD (Open Game License).

Source: the SRD "Special Abilities and Conditions" page, Invisibility,
Blindsight and Blindsense, Tremorsense and Scent. The page is mirrored at
SRD_URL. Only SHA-256 receipts of whitespace-normalised spans are committed
(``srd_sensing_pins.json``). Recompute them from a saved copy of the page with
``python scripts/sensing.py page.html``.

Four levels of knowledge stay distinct:

* aware: the observer knows the creature exists;
* direction: it heard or smelled the creature "over there somewhere" this round;
* pinpointed: it knows the creature's square, which a legal action may target,
  though an unseen creature keeps total concealment (50% miss chance);
* seen: it sees the creature (or has blindsight), which overcomes concealment.
"""

import hashlib
import html
import json
import math
import re
import sys
from pathlib import Path

SRD_URL = "https://srd.dndtools.org/srd/basic/abilitiesAndConditions.html"
PINS = Path(__file__).with_name("srd_sensing_pins.json")
SOURCE = "SRD 3.5 Special Abilities and Conditions; receipts in scripts/srd_sensing_pins.json"

SPANS = {
    "listen": ("A creature can use hearing to find an invisible creature.",
               "Behind an obstacle (stone wall) +15"),
    "blindsight and blindsense": ("Some creatures have blindsight,",
                                  "against attacks from creatures it cannot see."),
    "tremorsense": ("A creature with tremorsense automatically senses",
                    "for a creature with tremorsense to detect them."),
    "scent": ("A creature with the scent ability can detect opponents",
              "the creature can pinpoint that source."),
}

# Table: Listen Check DCs to Detect Invisible Creatures.
# A row's modifier applies to the invisible creature's Move Silently result.
# The table's own movement modifiers are used; the Move Silently skill's
# speed penalties are not added again.
ACTIVITY = {
    "combat": dict(row="in combat or speaking", fixed=0),
    "half": dict(row="moving at half speed", modifier=0),
    "full": dict(row="moving at full speed", modifier=-4),
    "run": dict(row="running or charging", modifier=-20),
}
DISTANCE_STEP = 10  # +1 per 10 feet
OBSTACLES = {"door": 5, "stone wall": 15}
PINPOINT_MARGIN = 20  # a Listen check that beats the DC by 20 pinpoints
SCENT_RANGE = 30  # "generally within 30 feet"; wind and strong odours not modelled
SCENT_PINPOINT = 5

PUBLISHED = {"blindsight", "blindsense", "tremorsense", "scent"}
DETERMINES = ("presence", "direction", "location", "sight")


def normalise(page):
    text = re.sub(r"<[^>]+>", " ", page)
    return " ".join(html.unescape(text).split())


def span(text, start, end):
    a = text.index(start)
    if text.find(start, a + 1) != -1:
        raise ValueError("ambiguous span " + start)
    b = text.index(end, a) + len(end)
    return text[a:b]


def receipts(page_path):
    text = normalise(Path(page_path).read_text(encoding="utf8"))
    return {k: hashlib.sha256(span(text, *v).encode()).hexdigest() for k, v in SPANS.items()}


def validate_senses(senses):
    """Published senses need a range. Any other sense needs a source and what it determines."""
    if not isinstance(senses, dict):
        raise ValueError("senses must be a mapping")
    for name, spec in senses.items():
        if not isinstance(spec, dict) or type(spec.get("range")) not in (int, float) or spec["range"] < 0:
            raise ValueError(f"sense {name} needs a range")
        if name in PUBLISHED:
            if set(spec) - {"range", "source", "hearing"}:
                raise ValueError(f"unknown field for {name}")
            continue
        if not str(spec.get("source", "")).strip():
            raise ValueError(f"unsourced sense {name}")
        if spec.get("determines") not in DETERMINES:
            raise ValueError(f"sense {name} must state what it determines: {', '.join(DETERMINES)}")
        if set(spec) - {"range", "source", "determines", "line_of_effect"}:
            raise ValueError(f"unknown field for {name}")


def activity_kind(record):
    """The table row for a creature's last turn, or None when it made no sound."""
    if record is None or record.get("silent"):
        return None
    if record.get("combat") or record.get("speaking"):
        return "combat"
    if record.get("running"):
        return "run"
    feet, speed = record.get("feet", 0), record.get("speed", 0)
    if not feet:
        return None  # holding still: the table gives no row, so it is not heard
    return "half" if speed and feet <= speed / 2 + 1e-9 else "full"


def listen_dc(kind, move_silently, distance, obstacles):
    """DC and its parts. ``obstacles`` lists obstacle tags crossed."""
    row = ACTIVITY[kind]
    base = row["fixed"] if "fixed" in row else move_silently + row["modifier"]
    distance_mod = int(distance // DISTANCE_STEP)
    obstacle_mod = sum(OBSTACLES[o] for o in obstacles)
    return dict(row=row["row"], base_dc=base, distance_mod=distance_mod,
                obstacle_mod=obstacle_mod, dc=base + distance_mod + obstacle_mod)


def bearing(a, b):
    v = [q - p for p, q in zip(a, b)]
    n = math.hypot(*v) or 1.0
    return [round(x / n, 3) for x in v]


if __name__ == "__main__":
    out = receipts(sys.argv[1])
    print(json.dumps(out, indent=2))
    if PINS.exists():
        print("matches pins:", out == json.loads(PINS.read_text(encoding="utf8")))
