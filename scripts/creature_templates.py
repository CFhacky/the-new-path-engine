"""Inherited creature templates (MM1 Celestial and Fiendish) as data.

A template file in ``examples/characters/templates`` holds the template's
rules and a SHA-256 of its "Creating a ... creature" span in the local MM1
extraction. No book text is committed. ``apply`` builds a sheet overlay for a
base creature with declared Hit Dice, type and alignment, compiles it through
the shared sheet compiler and returns the report and the actor options the
template adds (darkvision).

What the encounter engine has no model for is refused or recorded, never
guessed:

- damage reduction "n/magic" (Hit Dice 4 and up) is refused, because a card's
  ``dr`` is a plain number with no bypass;
- Smite Good and Smite Evil are recorded as omitted, because no actor carries
  an alignment;
- the type change and the minimum Intelligence are recorded on the card's
  notes; the card has no type or Intelligence field the engine reads.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
import characters, monster_lookup, sheets  # noqa: E402

TEMPLATES = ROOT / "examples" / "characters" / "templates"


def load(name):
    return json.loads((TEMPLATES / f"{name.lower()}.json").read_text(encoding="utf8"))


def band(template, hd):
    if type(hd) is not int or hd < 1:
        raise ValueError("template needs whole Hit Dice of 1 or more")
    return [b for b in template["bands"] if hd >= b["min_hd"]][-1]


def overlay(template, base, *, hd, kind, alignment):
    """The sheet overlay ``template`` makes on ``base`` (a sheet dict)."""
    if kind not in template["base_types"]:
        raise ValueError(f"{template['name']} cannot apply to a {kind}")
    if alignment not in template["alignments"]:
        raise ValueError(f"{template['name']} cannot apply to a {alignment} creature")
    row = band(template, hd)
    if row["dr"] is not None:
        raise ValueError(f"damage reduction {row['dr']} is not modelled")
    # "If the base creature already has one or more of these special
    # qualities, use the better value."
    resistance = dict(base.get("resistance", {}))
    for k in template["resist"]:
        if resistance.get(k) != "immune":
            resistance[k] = max(resistance.get(k, 0), row["resistance"])
    sr = max(base.get("sr", 0), min(hd + template["sr"]["plus_hd"], template["sr"]["max"]))
    src = template["source"]
    receipt = f"{src['book']} p.{src['page']} {template['name']} template sha256 {src['sha256']}"
    smite = template["smite"]
    becomes = template["becomes"].get(kind, kind)
    return {
        "name": f"{template['name']} {base['name']}",
        "source": f"{base['source']}; {receipt}",
        "hd": hd,
        "sr": sr,
        "resistance": resistance,
        "notes": base.get("notes", []) + [
            f"{template['name']} template: type {becomes}, extraplanar on the Material Plane"
            f", Intelligence at least {template['int_minimum']}, darkvision {template['darkvision']} ft",
        ],
        "omitted": [
            f"{smite['name']} ({smite['per_day']}/day, +{min(hd, 20)} damage against a {smite['against']} foe):"
            " no actor carries an alignment",
        ],
    }


def apply(name, base_path, *, hd, kind, alignment):
    """Compile ``base_path`` under template ``name``.

    Returns ``(report, actor_options)``.
    """
    template = load(name)
    base, _ = sheets.read(base_path)
    patch = overlay(template, base, hd=hd, kind=kind, alignment=alignment)
    report = characters.engine.validate(sheets.compile_sheet([base], patch))
    report["template"] = dict(name=template["name"], source=template["source"])
    return report, {"darkvision": template["darkvision"]}


def span(template, directory=monster_lookup.DEFAULT_BESTIARY):
    """The template's span in the local extraction, whitespace-normalised."""
    src = template["source"]
    path = Path(directory) / f"{src['book']}.md"
    lines = [ln for ln in path.read_text(encoding="utf8").splitlines()
             if not monster_lookup.PAGE.search(ln)]
    text = " ".join(" ".join(lines).split())
    i = text.index(src["start"])
    return text[i:text.index(src["end"], i) + len(src["end"])]


def receipt(template, directory=monster_lookup.DEFAULT_BESTIARY):
    return hashlib.sha256(span(template, directory).encode()).hexdigest()


if __name__ == "__main__":
    for n in sys.argv[1:] or ["celestial", "fiendish"]:
        t = load(n)
        print(n, receipt(t), "pinned" if receipt(t) == t["source"]["sha256"] else "CHANGED")
