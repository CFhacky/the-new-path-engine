"""Non-combat effect records: what an entry with no fight rule does outside a fight.

A Codex row that every converter finds free of combat rules (utility and
plot items, utility spells, divinations, social, knowledge and technical
tests, sensory and background traits, weapon proficiencies) converts to a
non-combat record (scripts/importers/noncombat.py). The record holds only
what the row's text or structured fields state:

* ``timing``: the row's own header cells (casting time, range, area, target,
  effect, duration, saving throw, spell resistance), verbatim and short;
* ``effects``: typed effects, each read from a sentence of the row:

  - ``check_mod``: ``{"check", "skill", "value"}``: a stated number added to
    a named check or test ("+2 bonus on Hide checks", "+10 to Awareness
    Tests", "+1 to Carousing"). ``skill`` is the engine skill name
    (skill_check.skill_of) when the check is a 3.5 skill, else None;
  - ``reaction_mod``: ``{"value"}``: a stated number on reaction rolls (GURPS);
  - ``sense``: ``{"sense", "range_ft"}``: a named sense and its stated range;
  - ``movement``: ``{"mode", "speed_ft"}``: a movement mode and stated speed;
  - ``uses``: ``{"count", "per"}``: stated uses per period;
  - ``charges``: ``{"count"}``: stated charges;
  - ``information``: ``{"reveals"}``: what a divination or information
    effect tells (fixed vocabulary, each word present in the row's text);
  - ``proficiency``: ``{"grant"}``: the proficiency the row is (its name);

* ``text``: a pointer to the row's text in the private export (sha256), as
  scripts/importers/inert_items.py does. No book text is written anywhere.

``verdict`` lists each converter's finding that the row holds no fight rule
and, for a row whose text names a combat word in passing, the line of the
readers who re-read it in full ("re-read: ...",
scripts/importers/data/noncombat_reviewed.json).

A row whose text states none of these is still a record (``effects`` empty):
name, source, fields and digest, the inert record of #246 widened to spells,
traits and talents.

A sheet carries records under ``noncombat`` (label -> record). They compile no
rule, pool or effect: the reference turn and the kernel turn run the same
fight with them and without them, and the kernel validates the same shape
(native/src/turn.rs valid_noncombat) and echoes the card unchanged.
Out of a fight ``check(card, label, ...)`` applies the stated check modifiers
to skill_check's d20 or 3d6 check.
"""

import re

RECORD_KEYS = {"name", "family", "edition", "book", "page", "category", "verdict", "fields",
               "timing", "effects", "text"}
TEXT_KEYS = {"export", "family", "book", "name", "sha256"}
CATEGORIES = ("utility", "divination", "information", "social", "knowledge", "technical",
              "test_modifier", "sensory", "movement", "proficiency", "background", "descriptive",
              "item", "table_resolved")
TIMING = ("casting_time", "range", "area", "target", "effect", "duration", "saving_throw",
          "spell_resistance")
SENSES = ("darkvision", "low-light vision", "see invisibility", "true seeing", "see in darkness",
          "infravision", "ultravision", "night vision", "dark sight", "telescopic vision",
          "microscopic vision", "detect magic", "lifesense", "deathwatch", "x-ray vision",
          "hyperspectral vision", "peripheral vision", "360 vision", "discriminatory smell",
          "acute hearing", "acute vision", "acute taste and smell", "acute touch", "parabolic hearing",
          "ultrahearing", "subsonic hearing", "sonar", "radar", "psychic sight", "witch sight",
          "unnatural senses", "danger sense", "empathy", "mindsight", "detect")
MODES = ("fly", "swim", "climb", "burrow", "walk", "glide", "jump", "teleport", "plane shift",
         "water walking", "spider climb", "levitate")
PERIODS = ("day", "week", "month", "year", "hour", "minute", "round", "session", "encounter",
           "use")
REVEALS = ("alignment", "aura", "magic", "location", "direction", "distance", "presence", "number",
           "strength", "school", "thoughts", "emotions", "intent", "lies", "truth", "answers",
           "questions", "names", "identity", "history", "past", "future", "omens", "properties",
           "creature type", "map", "path", "languages", "meaning", "secrets", "dreams", "events",
           "condition", "contents", "traps", "doors", "weather", "time", "illusions", "invisible",
           "life", "death", "mana", "enchantment", "spells", "owner", "origin", "value")
OPS = {
    "check_mod": {"check", "skill", "value"},
    "reaction_mod": {"value"},
    "sense": {"sense", "range_ft"},
    "movement": {"mode", "speed_ft"},
    "uses": {"count", "per"},
    "charges": {"count"},
    "information": {"reveals"},
    "proficiency": {"grant"},
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160


def _int(value, low, high):
    return type(value) is int and low <= value <= high


def validate_effect(effect, label):
    require(isinstance(effect, dict) and effect.get("op") in OPS
            and set(effect) == OPS[effect["op"]] | {"op"},
            "invalid non-combat effect " + label)
    op = effect["op"]
    bad = "invalid non-combat " + op + " " + label
    if op == "check_mod":
        require(_text(effect["check"]) and _int(effect["value"], -100, 100) and effect["value"] != 0
                and (effect["skill"] is None or _text(effect["skill"])), bad)
    elif op == "reaction_mod":
        require(_int(effect["value"], -100, 100) and effect["value"] != 0, bad)
    elif op == "sense":
        require(effect["sense"] in SENSES
                and (effect["range_ft"] is None or _int(effect["range_ft"], 1, 1000000)), bad)
    elif op == "movement":
        require(effect["mode"] in MODES
                and (effect["speed_ft"] is None or _int(effect["speed_ft"], 1, 100000)), bad)
    elif op == "uses":
        require(_int(effect["count"], 1, 1000) and effect["per"] in PERIODS, bad)
    elif op == "charges":
        require(_int(effect["count"], 1, 1000), bad)
    elif op == "information":
        reveals = effect["reveals"]
        require(isinstance(reveals, list) and reveals and all(r in REVEALS for r in reveals)
                and reveals == sorted(set(reveals)), bad)
    elif op == "proficiency":
        require(_text(effect["grant"]), bad)


def validate_record(record, label):
    """A non-combat record (module docstring). Raises ValueError."""
    require(isinstance(record, dict) and set(record) == RECORD_KEYS,
            "invalid non-combat record " + label)
    for key in ("name", "family", "edition"):
        require(isinstance(record[key], str) and bool(record[key].strip()),
                "invalid non-combat " + key + " " + label)
    for key in ("book", "page"):
        require(record[key] is None or isinstance(record[key], str),
                "invalid non-combat " + key + " " + label)
    require(record["category"] in CATEGORIES, "invalid non-combat category " + label)
    verdict = record["verdict"]
    require(isinstance(verdict, list) and verdict and all(
        isinstance(v, str) and bool(v.strip()) and len(v) <= 400 for v in verdict),
        "invalid non-combat verdict " + label)
    fields = record["fields"]
    require(isinstance(fields, dict) and all(
        isinstance(k, str) and (v is None or type(v) in (str, bool, int, float))
        for k, v in fields.items()), "invalid non-combat fields " + label)
    timing = record["timing"]
    require(isinstance(timing, dict) and set(timing) <= set(TIMING)
            and all(_text(v) for v in timing.values()), "invalid non-combat timing " + label)
    effects = record["effects"]
    require(isinstance(effects, list) and len(effects) <= 64, "invalid non-combat effects " + label)
    for effect in effects:
        validate_effect(effect, label)
    pointer = record["text"]
    require(
        isinstance(pointer, dict) and set(pointer) == TEXT_KEYS and pointer["export"] == "codex"
        and (pointer["family"], pointer["book"], pointer["name"])
        == (record["family"], record["book"], record["name"])
        and isinstance(pointer["sha256"], str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", pointer["sha256"])),
        "invalid non-combat text pointer " + label)


def validate_noncombat(records):
    """A card's ``noncombat`` mapping: label -> record."""
    require(isinstance(records, dict), "noncombat must be a named object")
    for label, record in records.items():
        require(isinstance(label, str) and bool(label.strip()), "invalid non-combat label")
        validate_record(record, label)


def carry(sheet, record, label=None):
    """Add a non-combat record to a sheet under its name (or ``label``)."""
    held = sheet.setdefault("noncombat", {})
    label = label or record["name"]
    if label in held:
        raise ValueError("sheet already holds non-combat " + label)
    validate_record(record, label)
    held[label] = record
    return sheet


def _fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text).casefold()).split())


# Each roll's system and the editions whose stated modifiers it takes. A
# modifier is never carried across systems (no exchange rate between d20,
# 3d6 and d100 is ratified).
SYSTEMS = {"3.5e": {"35"}, "5e": {"5e"}, "GURPS": {"gurps4", "gurps 3e"},
           "d100": {"wh40k roleplay", "wfrp"}}


def menacing_modifier(card, check, system):
    """Read the single cumulative Fear talent's actual skill modifiers."""
    if system not in ("3.5e", "GURPS"):
        return 0, None
    if system == "GURPS" and check == "intimidation":
        check = "intimidate"
    if check not in ("intimidate", "torture"):
        return 0, None
    try:
        from .importers import codex_recovered_warhammer as wfrp
        from .importers.codex_wh40krp_lib.idioms import D20_PER_10
    except ImportError:
        from importers import codex_recovered_warhammer as wfrp
        from importers.codex_wh40krp_lib.idioms import D20_PER_10
    active = card.get("abilities", {}).get(wfrp.MENACING, {})
    percent = sum(e["value"] for e in active.get("effects", [])
                  if e.get("stat") == "test." + check and e.get("op") == "mod")
    # migration/CODEX_wh40krp.md's provisional conversion for ordinary checks.
    return percent * (D20_PER_10 if system == "3.5e" else 1) // 10, wfrp.MENACING


def modifier(card, check, system=None):
    """The sum of the card's stated non-combat modifiers on a check (by name,
    case and punctuation folded, or by engine skill name), with the records
    that gave them; only records of ``system``'s editions when it is given.
    ``check`` "reaction" sums reaction-roll modifiers."""
    total, sources = 0, []
    want = _fold(check)
    editions = SYSTEMS[system] if system else None
    for label, record in (card.get("noncombat") or {}).items():
        if editions is not None and record["edition"] not in editions:
            continue
        for effect in record["effects"]:
            if effect["op"] == "check_mod" and want in (_fold(effect["check"]),
                                                         _fold(effect["skill"] or "")):
                total += effect["value"]
                sources.append(label)
            elif effect["op"] == "reaction_mod" and want == "reaction":
                total += effect["value"]
                sources.append(label)
    bonus, source = menacing_modifier(card, want, system)
    if bonus:
        total += bonus
        sources.append(source)
    return total, sources


def check(card, label, target, system="3.5e", base=0, *, bionic_lungs_quality="common",
          strenuous=False):
    """Roll an out-of-fight check with the card's non-combat modifiers of the
    same system: 3.5e and 5e d20 + base + modifiers against DC ``target``;
    GURPS 3d6 against ``target`` (effective skill) + modifiers; d100 (40K
    Roleplay, WFRP) a percentile roll at or under ``target`` (the
    characteristic or skill) + modifiers. Declare strenuous checks and any
    installed poor bionic lungs to apply their source-specific penalties."""
    try:
        from . import skill_check
    except ImportError:
        import skill_check

    if system not in SYSTEMS:
        raise ValueError("unknown check system " + str(system))
    mod, sources = modifier(card, label, system)
    implant = (card.get("noncombat") or {}).get("Bionic Respiratory System", {})
    profile = implant.get("fields", {})
    if profile.get("respiratory_mode") == "bionic" and bionic_lungs_quality == "poor":
        skill = _fold(label)
        penalty = 0
        prefix = {"3.5e": "d20", "GURPS": "3d6"}.get(system)
        if prefix is not None and strenuous:
            penalty += profile.get(f"poor_{prefix}_exertion", 0)
        if prefix is not None:
            stealth = {"move silently", "silent move"} if system == "3.5e" else {"stealth"}
            if profile.get("poor_general_stealth"):
                stealth.update(("hide", "stealth"))
            if skill in stealth:
                penalty += profile.get(f"poor_{prefix}_stealth", 0)
        if penalty:
            mod += penalty
            sources.append("Bionic Respiratory System")
    if system == "GURPS":
        result = skill_check.check_gurps(label, target, mod)
    elif system == "d100":
        roll = skill_check.roll_die(100)
        goal = target + mod
        result = dict(mode="check", system="d100", label=label, target=target, modifier=mod,
                      roll_d100=roll, success=roll <= goal,
                      degrees=(goal - roll) // 10 if roll <= goal else (roll - goal) // 10)
        result["header"] = (f"{label}: d100 {roll} vs {goal} ({target}{mod:+d}): "
                            + ("SUCCESS" if roll <= goal else "FAILURE"))
    else:
        result = skill_check.check_35e(label, target, base + mod)
        result["system"] = system
    result["noncombat_sources"] = sources
    return result


def command(card, skill, target, listeners, *, ability, base_range_ft,
            system="3.5e", base=0, social_conflict=False, squad_order=False):
    """Resolve one Air of Authority check against caller-supplied audience facts.

    Listeners are in the declared order of address. Each supplies its stable
    id, NPC/hostility status and distance. Own squad and present minions
    are explicit flags. Success establishes reach, without deciding obedience.
    """
    try:
        from . import skill_check
    except ImportError:
        import skill_check

    label = "Air of Authority"
    record = (card.get("noncombat") or {}).get(label)
    require(record is not None, "Air of Authority record required")
    fields = record["fields"]
    require(system in ("3.5e", "GURPS"), "command requires 3.5e or GURPS")
    gurps = system == "GURPS"
    require(_fold(skill) in (("leadership",) if gurps else ("diplomacy", "intimidate")),
            "command requires a skill for the selected rules")
    require(type(ability) is int and ability >= fields["minimum_ability"],
            "command requires the translated characteristic threshold")
    require(type(base_range_ft) is int and base_range_ft >= 0, "command requires an earshot range in feet")

    reach = base_range_ft + (fields["squad_extra_ft"] if squad_order else 0)
    seen, eligible, loyalty = set(), [], {}
    for listener in listeners:
        name = listener["id"]
        distance = listener["distance_ft"]
        require(isinstance(name, str) and name and name not in seen, "command listener IDs must be unique")
        require(type(distance) in (int, float) and distance >= 0, "command listener distance")
        seen.add(name)
        if listener["npc"] is not True or listener["hostile"] is not False:
            continue
        limit = reach if listener.get("own_squad") is True else base_range_ft
        if distance <= limit:
            eligible.append(name)
        if (listener.get("present") is True and listener.get("own_minion") is True
                and fields["loyalty_bonus"]):
            loyalty[name] = fields["loyalty_bonus"]
    bonus = fields["social_bonus"] if social_conflict else 0
    result = check(card, skill, target + bonus if gurps else target,
                   system, base if gurps else base + bonus)
    capacity, audience_roll = 0, None
    if result["success"]:
        characteristic_bonus = ability - 7 if gurps else (ability - 10) // 2 + 3
        capacity = fields["audience_multiplier"] * characteristic_bonus
        die = fields["audience_die_gurps"] if gurps else fields["audience_die_35"]
        if die:
            audience_roll = skill_check.roll_die(die)
            capacity += audience_roll + (fields["audience_add_gurps"] if gurps else 0)
    return dict(check=result, source=record["text"], reached=eligible[:capacity],
                capacity=capacity, audience_roll=audience_roll, social_bonus=bonus,
                range_ft=reach, loyalty_bonus=loyalty)


def senses(card):
    """{sense: longest stated range (None when unstated)} over the records."""
    out = {}
    for record in (card.get("noncombat") or {}).values():
        for effect in record["effects"]:
            if effect["op"] == "sense":
                old, new = out.get(effect["sense"]), effect["range_ft"]
                out[effect["sense"]] = new if old is None else (old if new is None else max(old, new))
    return out


def movement(card):
    """{mode: fastest stated speed (None when unstated)} over the records."""
    out = {}
    for record in (card.get("noncombat") or {}).values():
        for effect in record["effects"]:
            if effect["op"] == "movement":
                old, new = out.get(effect["mode"]), effect["speed_ft"]
                out[effect["mode"]] = new if old is None else (old if new is None else max(old, new))
    return out
