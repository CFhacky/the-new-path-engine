"""Deterministic readers for the fixed phrasings of 3.5 magic-item entries.

Two layouts are read here, both stat-block-like:

* specific weapons: "+2 flaming longsword", "functions as a +1 heavy mace",
  "Large +5 unholy bastard sword". The enhancement, size, properties and the
  base weapon (weapons.py) give an attack profile.
* worn static bonuses: "+1 deflection bonus to AC", "+3 resistance bonus on
  Reflex saving throws", "+2 enhancement bonus to your existing natural armor".

Each reader returns None when the text does not have the phrasing, and the
build (build.py) lists a reviewed exclusion for every row whose phrasing is
present but does not describe the item itself (OCR run-ons from the next
entry, conditional bonuses). The full text is read, never stored.
"""

import re

from . import weapons

SIZE_UP = {"1d2": "1d3", "1d3": "1d4", "1d4": "1d6", "1d6": "1d8", "1d8": "2d6",
           "1d10": "2d8", "1d12": "3d6", "2d4": "2d6", "2d6": "3d6"}
SIZE_DOWN = {v: k for k, v in SIZE_UP.items() if k != "1d2"}
SIZE_DOWN["1d8"] = "1d6"
SIZE_DOWN["1d10"] = "1d8"
SIZE_DOWN["1d12"] = "1d10"

# Weapon properties whose whole effect is an unconditional typed rider.
RIDERS = {"flaming": ("fire", "1d6"), "frost": ("cold", "1d6"), "shock": ("electricity", "1d6"),
          "corrosive": ("acid", "1d6")}
# Properties that add a rider on every hit and more dice on a critical hit.
BURSTS = {"flaming burst": "flaming", "icy burst": "frost", "shocking burst": "shock",
          "corrosive burst": "corrosive", "acidic burst": "corrosive"}
# The burst properties whose critical-hit dice the engine adds (abilities
# CRIT_RIDERS): dice per step of the weapon's critical multiplier, as the
# property rows state them (DMG v3.5 Flaming, Icy and Shocking Burst: +1d10
# at x2, +2d10 at x3, +3d10 at x4; Arms and Equipment Guide and Magic Item
# Compendium Acidic Burst: the same in acid).
BURST_CRIT = {"flaming burst": ("fire", "1d10"), "icy burst": ("cold", "1d10"),
              "shocking burst": ("electricity", "1d10"), "acidic burst": ("acid", "1d10")}
# Properties and materials the engine leaves out, with the reason.
OMIT = {
    "holy": "holy: +2d6 against evil targets (needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling))",
    "unholy": "unholy: +2d6 against good targets (needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling))",
    "axiomatic": "axiomatic: +2d6 against chaotic targets (needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling))",
    "anarchic": "anarchic: +2d6 against lawful targets (needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling))",
    "lawful": "lawful: +2d6 against chaotic targets (needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling))",
    "bane": "bane: bonus against one creature type (needs primitive: modifier limited by target type)",
    "dragonbane": "bane: bonus against dragons (needs primitive: modifier limited by target type)",
    "wounding": "wounding: Constitution damage (needs primitive: ability damage)",
    "vorpal": "vorpal: severs the head on a natural 20 (needs primitive: critical-hit death effect)",
    "dancing": "dancing: fights on its own (needs primitive: animated weapon)",
    "defending": "defending: enhancement moved to AC (needs primitive: per-turn enhancement split)",
    "returning": "returning: comes back after a throw (no engine effect)",
    "speed": "speed: one extra attack in a full attack (needs primitive: extra attack from a single weapon)",
    "ghost touch": "ghost touch: hits incorporeal creatures normally (no incorporeal miss chance in the engine)",
    "brilliant energy": "brilliant energy: ignores armor and shields (needs primitive: AC split by source)",
    "seeking": "seeking: ignores concealment miss chance (needs primitive: concealment exemption)",
    "spell storing": "spell storing: casts a stored spell on a hit (needs primitive: stored spell on hit)",
    "disruption": "disruption: destroys undead (needs primitive: save-or-die limited by target type)",
    "keen": None,  # handled: doubled threat range
    "cold iron": "cold iron: material for overcoming damage reduction",
    "adamantine": "adamantine: material for overcoming damage reduction and hardness",
    "silver": "silver: material for overcoming damage reduction",
    "alchemical silver": "alchemical silver: material for overcoming damage reduction",
    "mithral": "mithral: material (weight)",
    "darkwood": "darkwood: material (weight)",
    "throwing": "throwing: may be thrown (no thrown profile emitted)",
    "mighty cleaving": "mighty cleaving: an extra cleave (needs primitive: Cleave feat on the wielder)",
    "thundering": "thundering: sonic damage and deafness on a critical hit (needs primitive: condition on a confirmed critical hit (deafened, Fortitude DC 14))",
    "merciful": "merciful: +1d6 and nonlethal damage (needs primitive: nonlethal rider)",
    "distance": "distance: doubled range increment (no range penalty in the engine)",
    "ki focus": "ki focus: channels ki attacks (needs primitive: ki attack delivery)",
    "buoyant": "buoyant: floats (no engine effect)",
    "composite": None,
    "masterwork": None,
    "mighty": "mighty: Strength bonus on bow damage (sheet supplies its damage bonus)",
}
# Every burst name stays a known property (weapon() reads it); only those
# outside BURST_CRIT list their critical dice as omitted.
for burst, base in BURSTS.items():
    OMIT[burst] = burst + ": extra dice on a critical hit (source: critical dice not read for this burst)"

OCR_WORDS = ((r"\bflam ?ing?\b", "flaming"), (r"\bfrest\b", "frost"))
OMIT.update({
    "chaotic": "chaotic: +2d6 against lawful targets (needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling))",
    "shadowstrike": "shadowstrike: extra reach once per day (needs primitive: reach change)",
    "eager": "eager: initiative and readiness benefits (needs primitive: initiative modifier)",
})

DIGITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def clean(text):
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.replace("’", "'").replace("‘", "'")


_WEAPON_NAMES = sorted(set(weapons.WEAPONS) | set(weapons.ALIASES), key=len, reverse=True)
_WEAPON = re.compile(
    r"(?:(Large|Small|Huge)\s+)?\+(\d)(?:\s*/\s*\+(\d))?\s+((?:[a-z][a-z-]*\s+){0,4}?)("
    + "|".join(re.escape(n) for n in _WEAPON_NAMES) + r")s?\b",
    re.I,
)


def weapon(text, window=700):
    """dict(enhancement, size, properties, base, phrase) for the first
    specific-weapon phrase in the opening of the text, else None."""
    t = clean(text)[:window]
    m = _WEAPON.search(t)
    if not m:
        return None
    size = (m.group(1) or "").casefold() or None
    words = " ".join(m.group(4).casefold().split())
    for wrong, right in OCR_WORDS:
        words = re.sub(wrong, right, words)
    base = weapons.find(m.group(5))
    props = []
    rest = words
    # Greedy multi-word property names first.
    names = sorted(OMIT, key=len, reverse=True)
    rest = " " + rest + " "
    for name in names + sorted(RIDERS, key=len, reverse=True):
        if f" {name} " in rest:
            props.append(name)
            rest = rest.replace(f" {name} ", " ")
    leftover = rest.split()
    # "+2 heavy" + "mace" style is handled by the weapon name itself.
    second = int(m.group(3)) if m.group(3) else None
    return dict(enhancement=int(m.group(2)), second=second, size=size, properties=props,
                unknown=leftover, base=base, phrase=m.group(0))


def scale(dice, size):
    if size == "large":
        return SIZE_UP.get(dice)
    if size == "small":
        return SIZE_DOWN.get(dice)
    if size is None:
        return dice
    return None


SAVES = {"fortitude": ["fort"], "reflex": ["ref"], "will": ["will"]}
CONDITIONAL = re.compile(
    r"\b(against|vs\.?|versus|if you|if the|when you|when activated|whenever|while (?:you are|raging|mounted)|"
    r"only|per day|/day|times? per|once|twice|for \d+ (?:rounds|minutes|hours)|until|chosen|"
    r"good|evil|lawful|chaotic|undead|aligned|essentia|ally|allies)\b",
    re.I,
)
_BONUS = [
    (re.compile(r"\+(\d+)\s+deflection bonus to (?:AC|Armor Class)", re.I), ["ac"]),
    (re.compile(r"deflection bonus (?:to (?:AC|Armor Class) )?of \+(\d+)", re.I), ["ac"]),
    (re.compile(r"\+(\d+)\s+(?:enhancement bonus to (?:your|the wearer's|his|her) existing natural armor|natural armor bonus)", re.I), ["ac"]),
    (re.compile(r"\+(\d+)\s+armor bonus to (?:AC|Armor Class)", re.I), ["ac"]),
    (re.compile(r"\+(\d+)\s+(?:insight|luck|sacred|profane|dodge) bonus to (?:AC|Armor Class)", re.I), ["ac"]),
    (re.compile(r"\+(\d+)\s+(?:resistance|luck|insight|sacred|profane|competence) bonus on (?:all )?saving throws", re.I), ["fort", "ref", "will"]),
    (re.compile(r"\+(\d+)\s+(?:resistance|luck|insight|competence) bonus on (Fortitude|Reflex|Will) sav", re.I), None),
    (re.compile(r"\+(\d+)\s+(?:insight|luck|competence) bonus on (?:all )?attack rolls(?! and)", re.I), ["accuracy"]),
]


# "+N [type] bonus on X[, Y] and Z checks": skill modifiers ("skill.<name>",
# skill_check.SKILL_NAMES). Every named skill must be one the engine knows,
# or the sentence is not read.
_SKILL_BONUS = re.compile(
    r"\+(\d+)\s+(?:(?:competence|enhancement|insight|luck|circumstance|morale|racial)\s+)?"
    r"bonus on (?:all )?((?:[A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*)?(?: \([A-Za-z ]+\))?(?:,\s*|,? and |,? or ))*"
    r"[A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*)?(?: \([A-Za-z ]+\))?) checks")


OTHERS = re.compile(r"\b(anyone|everyone|creatures?|followers?|following|targets?|opponents?|enem(?:y|ies))\b",
                    re.I)


def _skills(names):
    from .._skill_ids import skill_check

    out = []
    for label in re.split(r",\s*(?:and |or )?|,? and |,? or ", names):
        name = skill_check.skill_of(label.strip())
        if name is None:
            return None
        out.append("skill." + name)
    return out


def worn(text):
    """[(stat, value, sentence)] continuous bonuses stated without a
    condition, in the order the text states them."""
    out = []
    for sentence in re.split(r"(?<=[.;])\s+|\s+[*•·]\s+", clean(text)):
        for pattern, stats in _BONUS:
            for m in pattern.finditer(sentence):
                if CONDITIONAL.search(sentence):
                    continue
                these = stats or SAVES[m.group(2).casefold()]
                for stat in these:
                    out.append((stat, int(m.group(1)), sentence))
        for m in _SKILL_BONUS.finditer(sentence):
            # The bonus must be the bearer's and end the sentence: "checks
            # when training a mount", "checks made to track you", "anyone
            # following you gains" are not read.
            if (CONDITIONAL.search(sentence) or OTHERS.search(sentence)
                    or not re.fullmatch(r"\s*[.;]?\s*", sentence[m.end():])):
                continue
            for stat in _skills(m.group(2)) or []:
                out.append((stat, int(m.group(1)), sentence))
    return out
