"""Source alignment text -> a card's "alignment" (abilities.ALIGNMENTS).

The engine's alignments are OpenTemple's Alignment enum names, lower-cased
(vendor/opentemple/Core/Systems/D20/Alignment.cs:14-22): lawful_good ...
chaotic_evil, and true_neutral. A card takes one only when its source names
exactly one:

- 3.5 stat blocks (D35E bestiary data.details.alignment, the Codex rows'
  "Alignment:" line): "Always chaotic evil", "Usually neutral", "Often lawful
  good". The qualifier is how likely a creature of the kind is to have the
  alignment (SRD 3.5 Monster Manual introduction, "Alignment"); the block's
  creature is given that alignment.
- 3.5 blocks in the later format open with the abbreviation, "CE Medium
  outsider (...)": LG NG CG LN N CN LE NE CE.
- 5e (vendor/5e-database monsters "alignment"): "chaotic evil", "neutral".

Anything else is no alignment, never a guess: "None", "Any", "Usually evil
(any)", "Lawful evil or chaotic evil", 5e "unaligned", "any alignment",
"neutral good (50%) or neutral evil (50%)". A target without one is neutral on
both axes to any alignment-keyed effect (abilities.Turn.creature_type_gate).
"""

import re

PHRASES = {
    "lawful good": "lawful_good", "neutral good": "neutral_good", "chaotic good": "chaotic_good",
    "lawful neutral": "lawful_neutral", "neutral": "true_neutral", "true neutral": "true_neutral",
    "chaotic neutral": "chaotic_neutral", "lawful evil": "lawful_evil",
    "neutral evil": "neutral_evil", "chaotic evil": "chaotic_evil",
}
CODES = {"LG": "lawful_good", "NG": "neutral_good", "CG": "chaotic_good",
         "LN": "lawful_neutral", "N": "true_neutral", "CN": "chaotic_neutral",
         "LE": "lawful_evil", "NE": "neutral_evil", "CE": "chaotic_evil"}
QUALIFIER = re.compile(r"^(?:always|usually|often)\s+")


def from_text(text):
    """The alignment a source line names, or None when it names no single one."""
    if not isinstance(text, str):
        return None
    low = " ".join(text.split()).casefold().strip(" .;,")
    low = QUALIFIER.sub("", low)
    return PHRASES.get(low)


def from_code(code):
    """The alignment of a later 3.5 block's abbreviation, or None."""
    return CODES.get(code)
