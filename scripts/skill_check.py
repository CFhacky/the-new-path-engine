#!/usr/bin/env python3
"""
skill_check.py -- non-combat skill/task resolution reference & roller
The New Path / Arik arc -- surface-campaign-master-gm skill

The third engine, sibling to fused_round.py (combat) and personality_roll.py
(social/personality drift). Those two own their domains; this owns
everything else a DM screen actually exists for -- the constant stream of
one-off skill checks (can she climb this, does the lock hold, does the bluff
land) that previously got a DC improvised in the moment instead of looked up.

SOURCE: D&D 3.5e DM Screen (Wizards of the Coast, 2003) and GURPS 4e GM's
Screen (Steve Jackson Games, 2005), both in I:\\Sourcebooks. Both are
scanned-image PDFs with no text layer -- OCR'd via tesseract on 2026-07-02.

CONFIDENCE, stated per the same discipline fused_round.py and
personality_roll.py use for invented numbers -- documented, not hidden:
  - The 3.5e tables below are transcribed directly from Players Handbook v3.5,
    Dungeon Masters Guide v3.5, and the 3.5e DM Screen (WotC, 2003) in
    I:\\Sourcebooks, at full confidence.
  - The GURPS 4e tables below are verified directly against GURPS 4e Basic Set:
    Characters and Basic Set: Campaigns (Steve Jackson Games) in I:\\Sourcebooks,
    at full confidence.

OUTPUT DISCIPLINE: unlike personality_roll.py, these rolls are VISIBLE,
Phase-0 style, same as combat. Chad's stated preference is mechanical
transparency for anything outside the backstage personality layer -- print
the DC, the roll, and the modifiers used, don't hide them.

TWO MODES:
    lookup   Look up a DC/modifier from the reference tables without rolling.
    check    Look up AND roll -- d20 + modifier vs DC for 3.5e, 3d6 vs skill
             (GURPS quick-check, margin of success) for GURPS.
"""

import argparse
import json
import re
import secrets

from contextlib import contextmanager
from contextvars import ContextVar
from random import Random

_roll_source = ContextVar("roll_source", default=None)


@contextmanager
def using_dice(source):
    """Bind a die(sides) callable locally. Nest safely, including on exceptions."""
    token = _roll_source.set(source)
    try:
        yield
    finally:
        _roll_source.reset(token)


@contextmanager
def seeded(seed):
    rng = Random(seed)
    with using_dice(lambda sides: rng.randint(1, sides)):
        yield


import sys
from typing import Any, Dict, Optional


# Skill names for skill modifiers (abilities.MODS): D35E's skills
# (Rughalt/D35E@54b36da4: module/config.js:765-815 keys, lang/en.json:227-271
# and 889-892 labels, template.json:608 Actor.templates.common.skills key
# abilities; Speak Languages has none), as (key, label, ability).
D35E_SKILLS = (
    ("apr", "Appraise", "int"), ("blc", "Balance", "dex"), ("blf", "Bluff", "cha"),
    ("clm", "Climb", "str"), ("coc", "Concentration", "con"), ("crf", "Craft", "int"),
    ("dsc", "Decipher Script", "int"), ("dip", "Diplomacy", "cha"),
    ("dev", "Disable Device", "int"), ("dis", "Disguise", "cha"), ("esc", "Escape Artist", "dex"),
    ("fog", "Forgery", "int"), ("gif", "Gather Information", "cha"),
    ("han", "Handle Animal", "cha"), ("hea", "Heal", "wis"), ("hid", "Hide", "dex"),
    ("int", "Intimidate", "cha"), ("jmp", "Jump", "str"),
    ("kar", "Knowledge (Arcana)", "int"), ("kdu", "Knowledge (Dungeoneering)", "int"),
    ("ken", "Knowledge (Engineering)", "int"), ("kge", "Knowledge (Geography)", "int"),
    ("khi", "Knowledge (History)", "int"), ("klo", "Knowledge (Local)", "int"),
    ("kna", "Knowledge (Nature)", "int"), ("kno", "Knowledge (Nobility)", "int"),
    ("kpl", "Knowledge (Planes)", "int"), ("kre", "Knowledge (Religion)", "int"),
    ("kps", "Knowledge (Psionics)", "int"), ("lis", "Listen", "wis"),
    ("mos", "Move Silently", "dex"), ("opl", "Open Lock", "dex"), ("prf", "Perform", "cha"),
    ("pro", "Profession", "wis"), ("rid", "Ride", "dex"), ("src", "Search", "int"),
    ("sen", "Sense Motive", "wis"), ("slt", "Sleight of Hand", "dex"),
    ("spk", "Speak Languages", ""), ("spl", "Spellcraft", "int"), ("spt", "Spot", "wis"),
    ("sur", "Survival", "wis"), ("swm", "Swim", "str"), ("tmb", "Tumble", "dex"),
    ("umd", "Use Magic Device", "cha"), ("uro", "Use Rope", "dex"),
    ("aut", "Autohypnosis", "wis"), ("psi", "Psicraft", "int"),
    ("upd", "Use Psionic Device", "cha"),
)
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")


def skill_name(label):
    """The modifier name of a skill label: "Knowledge (Arcana)" -> knowledge_arcana."""
    return re.sub(r"[ ()]+", "_", label.strip().casefold()).strip("_")


SKILL_NAMES = {skill_name(label): label for _, label, _ in D35E_SKILLS}
# PRC8 skills with no D35E key: skills.2da rows 29 and 31 (vendor/prc8/nwn/nwnprc/
# trunk/2das/skills.2da, include/prc_misc_const.nss:227, 229).
SKILL_NAMES.update(truespeak="Truespeak", martial_lore="Martial Lore")
SKILL_ABILITY = {skill_name(label): ability for _, label, ability in D35E_SKILLS}
D35E_SKILL_KEYS = {key: skill_name(label) for key, label, _ in D35E_SKILLS}


def skill_of(label):
    """The modifier name of a skill label, or None when the engine has no such skill."""
    name = skill_name(label)
    return name if name in SKILL_NAMES else None



# cp1252 consoles choke on box glyphs. A captured stdout (io.StringIO under
# contextlib.redirect_stdout) has no reconfigure and needs none.
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ============================================================================
# DICE ENGINE
# ============================================================================

def roll_die(sides: int) -> int:
    source = _roll_source.get()
    if source is None:
        return secrets.randbelow(sides) + 1
    value = source(sides)
    if not isinstance(value, int) or not 1 <= value <= sides:
        raise ValueError(f"Invalid d{sides} roll: {value}")
    return value

def roll_d20() -> int:
    return roll_die(20)

def roll_3d6():
    rolls = [roll_die(6) for _ in range(3)]
    return sum(rolls), rolls


# ============================================================================
# 3.5e REFERENCE TABLES -- transcribed from DM Screen (WotC 2003), full confidence
# ============================================================================

BALANCE_DCS = {
    "narrow_surface": {
        "2-6 inches wide": 15,
        "less than 2 inches wide": 20,
    },
    "difficult_surface": {
        "hewn stone floor": 10,
        "sloped or angled floor": 10,
    },
    "modifiers": {
        "lightly obstructed (scree, light rubble)": 2,
        "severely obstructed (natural cavern floor, dense rubble)": 5,
        "lightly slippery (wet floor)": 2,
        "severely slippery (ice sheet)": 5,
        "sloped or angled": 2,
    },
    "source": "PH p.67",
}

BLUFF_VS_SENSE_MOTIVE = {
    "target wants to believe you": -5,
    "bluff is believable and doesn't affect target much": 0,
    "bluff is a little hard to believe or puts target at some risk": 5,
    "bluff is hard to believe or puts target at significant risk": 10,
    "bluff is way out there, almost too incredible to consider": 20,
    "_note": "modifier applies to the base Sense Motive DC the target must beat",
    "source": "PH p.68 (Bluff) opposed by Sense Motive",
}

DISABLE_DEVICE = {
    "simple": {"time": "1 round", "dc": 10, "example": "jam a lock"},
    "tricky": {"time": "1d4 rounds", "dc": 15, "example": "sabotage a wagon wheel"},
    "difficult": {"time": "2d4 rounds", "dc": 20, "example": "disarm a trap, reset a trap"},
    "wicked": {"time": "2d4 rounds", "dc": 25,
               "example": "disarm a complex trap, cleverly sabotage a clockwork device"},
    "leave_no_trace_mod": 5,
    "source": "PH p.72-73",
}

USE_ROPE = {
    "tie a firm knot": 10,
    "secure a grappling hook": 10,
    "grapple_hook_per_10ft_thrown_mod": 2,
    "tie a special knot (slips, slides slowly, or loosens with a tug)": 15,
    "tie a rope around yourself one-handed": 15,
    "splice two ropes together": 15,
    "bind a character": "varies -- opposed by Escape Artist or Str check",
    "source": "PH p.86",
}

IMPERSONATE_SPECIFIC_INDIVIDUAL = {
    "recognizes on sight": 4,
    "friends or associates": 6,
    "close friends": 8,
    "_note": "modifier adds to the Sense Motive DC the observer must beat to see through the disguise",
    "source": "PH p.73",
}

TURN_UNDEAD_RESULT = {
    "0 or lower": "cleric's level - 4",
    "1-3": "cleric's level - 3",
    "4-6": "cleric's level - 2",
    "7-9": "cleric's level - 1",
    "10-12": "cleric's level",
    "13-15": "cleric's level + 1",
    "16-18": "cleric's level + 2",
    "19-21": "cleric's level + 3",
    "22 or higher": "cleric's level + 4",
    "turning_damage": "2d6 + cleric's level + Cha modifier (total HD affected)",
    "destroy_rule": "Destroy instead of turning if cleric has >= 2x undead Hit Dice",
    "times_per_day": "3 + Cha modifier",
    "range_ft": 60,
    "duration_rounds": 10,
    "source": "PH p.159 (Table 8-9: Turning Undead)",
}

PERFORM_DCS = {
    10: {"quality": "routine performance", "earnings": "1d6 sp/day (busking, trying to earn money by playing)"},
    15: {"quality": "enjoyable performance", "earnings": "1d10 sp/day in a prosperous city"},
    20: {"quality": "great performance", "earnings": "3d10 sp/day; may be invited to join a professional troupe, regional reputation"},
    25: {"quality": "memorable performance", "earnings": "1d6 gp/day; may draw noble patrons, national reputation"},
    30: {"quality": "extraordinary performance", "earnings": "3d6 gp/day; may draw distant or extraplanar patrons"},
    "source": "PH p.79",
}

RIDE_DCS = {
    5: ["guide with knees", "stay in saddle"],
    10: ["fight with warhorse"],
    15: ["cover", "soft fall", "leap", "spur mount"],
    20: ["control mount in battle", "fast mount or dismount (armor check penalty applies)"],
    "modifiers": {
        "ill-suited mount": -5,
        "bareback": -5,
        "military saddle (staying in saddle)": 2,
    },
    "source": "PH p.80",
}

SPOT_MODIFIERS = {
    "per 10 feet of distance": -1,
    "spotter distracted": -5,
    "source": "PH p.83",
}

SWIM_DCS = {
    "calm water": 10,
    "rough water": 15,
    "stormy water": 20,
    "source": "PH p.84",
}

SURVIVAL_DCS = {
    10: "get along in the wild -- move up to half overland speed while hunting/foraging, no food/water supplies needed",
    15: "gain +2 Fort vs severe weather while moving at half speed (+4 if stationary); grant same bonus to one ally per point the check exceeds 15",
    "15_alt": "keep from getting lost or avoid natural hazards (quicksand, etc.)",
    "15_weather": "predict weather up to 24 hours in advance; +1 additional day per 5 points the check exceeds 15",
    "varies": "follow tracks -- see Track feat, PH p.101",
    "source": "PH p.88-89",
}

TUMBLE_DCS = {
    15: "treat a fall as 10 feet shorter than it really is",
    "15_half_speed": "move at half speed as a full-round action without provoking AoO (+2 DC per enemy after the first)",
    25: "tumble through an enemy-occupied square without provoking (+2 DC per enemy after the first)",
    "modifiers": {
        "lightly obstructed (scree, light rubble, undergrowth)": 2,
        "severely obstructed (cavern floor, rubble, thick undergrowth)": 5,
        "lightly slippery (wet floor)": 2,
        "severely slippery (ice sheet)": 5,
        "sloped or angled": 2,
    },
    "source": "PH p.85",
}

# Action economy -- action type + whether it provokes an attack of opportunity.
# Transcribed in full; this is the table fused_round.py's non-combat-adjacent
# rulings (readying a shield, standing up, retrieving a stowed item mid-fight)
# should check instead of improvising.
ACTIONS_TABLE = {
    "attack (melee)": {"type": "standard", "provokes_aoo": False},
    "attack (ranged)": {"type": "standard", "provokes_aoo": True},
    "attack (unarmed)": {"type": "standard", "provokes_aoo": True},
    "activate ring, rod, staff, wand, or misc. item": {"type": "standard", "provokes_aoo": False},
    "aid another": {"type": "standard", "provokes_aoo": "maybe"},
    "bull rush": {"type": "standard", "provokes_aoo": False},
    "cast quickened spell": {"type": "free", "provokes_aoo": False},
    "cast a spell (1 action casting time)": {"type": "standard", "provokes_aoo": True},
    "cast a spell defensively (using concentrate)": {"type": "standard", "provokes_aoo": False},
    "cease concentration (on activated spell/ability)": {"type": "free", "provokes_aoo": False},
    "charge": {"type": "full or standard", "provokes_aoo": False},
    "concentrate on spell or special ability": {"type": "standard", "provokes_aoo": False},
    "control a frightened mount": {"type": "move", "provokes_aoo": True},
    "coup de grace attack": {"type": "full-round", "provokes_aoo": True},
    "delay action": {"type": "free", "provokes_aoo": False},
    "direct or redirect an active spell": {"type": "move", "provokes_aoo": False},
    "disarm foe": {"type": "varies", "provokes_aoo": True},
    "dismiss a spell": {"type": "standard", "provokes_aoo": False},
    "drink a potion": {"type": "standard", "provokes_aoo": True},
    "drop an item": {"type": "free", "provokes_aoo": False},
    "drop to prone": {"type": "free", "provokes_aoo": False},
    "escape a grapple": {"type": "standard", "provokes_aoo": False},
    "escape from entanglement": {"type": "full-round", "provokes_aoo": True},
    "extinguish flames": {"type": "full-round", "provokes_aoo": False},
    "feint (using bluff skill)": {"type": "standard", "provokes_aoo": False},
    "fight defensively": {"type": "free", "provokes_aoo": False},
    "five-foot step": {"type": "free", "provokes_aoo": False},
    "full attack (melee)": {"type": "full-round", "provokes_aoo": False},
    "full attack (ranged)": {"type": "full-round", "provokes_aoo": True},
    "full attack (unarmed)": {"type": "full-round", "provokes_aoo": True},
    "grapple foe (grab, grapple, damage, or pin)": {"type": "varies", "provokes_aoo": "varies"},
    "light a torch with flint and steel": {"type": "full-round", "provokes_aoo": True},
    "light a torch with a tindertwig": {"type": "standard", "provokes_aoo": True},
    "load light or hand crossbow": {"type": "move", "provokes_aoo": True},
    "load a heavy or repeating crossbow": {"type": "full-round", "provokes_aoo": True},
    "lock or unlock a weapon in a locked gauntlet": {"type": "full-round", "provokes_aoo": True},
    "lower spell resistance": {"type": "standard", "provokes_aoo": False},
    "mount a creature or dismount": {"type": "move", "provokes_aoo": True},
    "move a heavy object": {"type": "move", "provokes_aoo": True},
    "move more than 5 feet": {"type": "move", "provokes_aoo": True},
    "open or close a door": {"type": "move", "provokes_aoo": False},
    "overrun": {"type": "standard", "provokes_aoo": False},
    "pick up an item": {"type": "move", "provokes_aoo": True},
    "prepare material components to spell": {"type": "free", "provokes_aoo": False},
    "prepare oil for throwing": {"type": "full-round", "provokes_aoo": True},
    "quick draw weapon (with quick draw feat)": {"type": "free", "provokes_aoo": False},
    "read a scroll": {"type": "standard", "provokes_aoo": True},
    "ready a shield": {"type": "move", "provokes_aoo": False},
    "retrieve a stowed item": {"type": "move", "provokes_aoo": True},
    "run": {"type": "full-round", "provokes_aoo": True},
    "draw a weapon": {"type": "move", "provokes_aoo": False},
    "sheathe a weapon": {"type": "move", "provokes_aoo": True},
    "speak": {"type": "free", "provokes_aoo": False},
    "stabilize a dying creature (using heal skill)": {"type": "standard", "provokes_aoo": True},
    "stand up from prone": {"type": "move", "provokes_aoo": True},
    "stow item": {"type": "move", "provokes_aoo": True},
    "sunder a weapon (attack)": {"type": "standard", "provokes_aoo": True},
    "sunder an object (attack)": {"type": "standard", "provokes_aoo": "maybe"},
    "total defense": {"type": "standard", "provokes_aoo": False},
    "trip opponent": {"type": "varies", "provokes_aoo": False},
    "turn or rebuke undead": {"type": "standard", "provokes_aoo": False},
    "use extraordinary ability": {"type": "varies", "provokes_aoo": False},
    "use spell-like ability": {"type": "standard", "provokes_aoo": True},
    "use supernatural ability": {"type": "standard", "provokes_aoo": False},
    "use touch spell on up to six allies": {"type": "full-round", "provokes_aoo": True},
    "withdraw": {"type": "full-round", "provokes_aoo": False},
    "_source": "PH p.133-160",
}


# Additional D&D 3.5e DM Screen tables verified from PHB v3.5 and DMG v3.5.
DISGUISE_MODIFIERS = {
    "check_modifiers": {
        "minor details only": 5,
        "disguised as different gender (cumulative)": -2,
        "disguised as different race (cumulative)": -2,
        "disguised as different age category (cumulative, per step)": -2,
        "disguise kit": 2,
        "magic disguise (disguise self / alter self / polymorph / shapechange)": 10,
    },
    "familiarity_spot_bonus": {
        "recognizes on sight": 4,
        "friends or associates": 6,
        "close friends": 8,
        "intimate": 10,
    },
    "time": "1d3 x 10 minutes",
    "source": "PH p.73",
}

SEARCH_DCS = {
    "ransack a chest full of junk to find a certain item": 10,
    "notice a typical secret door or a simple trap": 20,
    "find a difficult nonmagical trap (rogue only; dwarves vs stone traps)": "21 or higher",
    "find a magic trap (rogue only)": "25 + level of spell used to create trap",
    "notice a well-hidden secret door": 30,
    "find a footprint": "varies (Track feat for following)",
    "action": "full-round action per 5-ft.-by-5-ft. area (within 10 ft.)",
    "source": "PH p.81",
}

COVER_AND_CONCEALMENT = {
    "cover": {
        "standard_cover": {"ac_bonus": 4, "reflex_bonus": 2, "note": "also blocks AoOs and allows Hide"},
        "soft_cover": {"ac_bonus": 4, "reflex_bonus": 0, "note": "from intervening creatures; no Hide or Reflex bonus"},
        "improved_cover": {"ac_bonus": 8, "reflex_bonus": 4, "evasion": "improved", "hide_bonus": 10, "example": "arrow slit"},
        "total_cover": {"attackable": False, "note": "no line of effect"},
    },
    "concealment": {
        "standard_concealment": {"miss_chance_pct": 20, "example": "fog, smoke, shadowy illumination, foliage"},
        "total_concealment": {"miss_chance_pct": 50, "attackable_square_guess": True, "no_aoo": True, "example": "total darkness, invisible, blinded attacker"},
    },
    "source": "PH p.150-152, DMG p.60",
}

LIGHT_AND_VISION = {
    "objects": {
        "candle": {"bright_ft": None, "shadowy_ft": 5, "duration": "1 hr."},
        "everburning torch": {"bright_ft": 20, "shadowy_ft": 40, "duration": "permanent"},
        "lamp, common": {"bright_ft": 15, "shadowy_ft": 30, "duration": "6 hr./pint"},
        "lantern, bullseye": {"bright_ft": "60-ft. cone", "shadowy_ft": "120-ft. cone", "duration": "6 hr./pint"},
        "lantern, hooded": {"bright_ft": 30, "shadowy_ft": 60, "duration": "6 hr./pint"},
        "sunrod": {"bright_ft": 30, "shadowy_ft": 60, "duration": "6 hr."},
        "torch": {"bright_ft": 20, "shadowy_ft": 40, "duration": "1 hr."},
    },
    "spells": {
        "continual flame": {"bright_ft": 20, "shadowy_ft": 40, "duration": "permanent"},
        "dancing lights (torches)": {"bright_ft": 20, "shadowy_ft": 40, "duration": "1 min."},
        "daylight": {"bright_ft": 60, "shadowy_ft": 120, "duration": "30 min."},
        "light": {"bright_ft": 20, "shadowy_ft": 40, "duration": "10 min."},
    },
    "vision_rules": {
        "low-light vision": "doubles radius of bright and shadowy illumination",
        "darkvision": "60 ft. (black and white; ignores shadowy illumination/darkness concealment within 60 ft.)",
    },
    "source": "PH p.165 (Table 9-7: Light Sources and Illumination)",
}

BREAKING_OBJECTS = {
    "substances": {
        "paper or cloth": {"hardness": 0, "hp_per_inch": 2},
        "rope": {"hardness": 0, "hp_per_inch": 2},
        "glass": {"hardness": 1, "hp_per_inch": 1},
        "ice": {"hardness": 0, "hp_per_inch": 3},
        "leather or hide": {"hardness": 2, "hp_per_inch": 5},
        "wood": {"hardness": 5, "hp_per_inch": 10},
        "stone": {"hardness": 8, "hp_per_inch": 15},
        "iron or steel": {"hardness": 10, "hp_per_inch": 30},
        "mithral": {"hardness": 15, "hp_per_inch": 30},
        "adamantine": {"hardness": 20, "hp_per_inch": 40},
    },
    "common_objects": {
        "rope (1 in. diam.)": {"hardness": 0, "hp": 2, "break_dc": 23},
        "simple wooden door": {"hardness": 5, "hp": 10, "break_dc": 13},
        "small chest": {"hardness": 5, "hp": 1, "break_dc": 17},
        "good wooden door": {"hardness": 5, "hp": 15, "break_dc": 18},
        "treasure chest": {"hardness": 5, "hp": 15, "break_dc": 23},
        "strong wooden door": {"hardness": 5, "hp": 20, "break_dc": 23},
        "masonry wall (1 ft. thick)": {"hardness": 8, "hp": 90, "break_dc": 35},
        "hewn stone (3 ft. thick)": {"hardness": 8, "hp": 540, "break_dc": 50},
        "chain": {"hardness": 10, "hp": 5, "break_dc": 26},
        "manacles": {"hardness": 10, "hp": 10, "break_dc": 26},
        "masterwork manacles": {"hardness": 10, "hp": 10, "break_dc": 28},
        "iron door (2 in. thick)": {"hardness": 10, "hp": 60, "break_dc": 28},
    },
    "break_dcs": {
        "break down simple door": 13,
        "break down good door": 18,
        "break down strong door": 23,
        "burst rope bonds": 23,
        "bend iron bars": 24,
        "break down barred door": 25,
        "burst chain bonds": 26,
        "break down iron door": 28,
        "hold portal adjustment": 5,
        "arcane lock adjustment": 10,
    },
    "damage_rules": "Energy/ranged: acid/sonic normal; fire/electricity/ranged 1/2 before hardness; cold 1/4 before hardness. Magic +1 = +2 hardness, +10 hp.",
    "source": "PH p.165-166 (Tables 9-8 through 9-12)",
}

FALLING_AND_HAZARDS = {
    "falling": {
        "damage": "1d6 per 10 ft. fallen (max 20d6)",
        "deliberate_jump": "first 1d6 is nonlethal; DC 15 Jump or Tumble avoids first 10 ft. and turns second 10 ft. to nonlethal",
        "yielding_surface": "converts first 1d6 to nonlethal (cumulative with jump)",
        "into_water": "water >= 10 ft. deep: first 20 ft. no damage, next 20 ft. 1d3 nonlethal/10 ft., beyond 1d6 lethal/10 ft. (DC 15 Swim/Tumble to dive, +5 DC/50 ft.)",
    },
    "suffocation_and_drowning": {
        "hold_breath_rounds": "2 x Constitution score",
        "con_check_each_round_after": "DC 10 (+1 per previous check)",
        "on_failure": "round 1: unconscious (0 hp); round 2: -1 hp and dying; round 3: suffocates/drowns",
        "slow_suffocation": "Medium creature: 6 hr. per 10x10x10-ft. volume (divided by Medium creatures + fires), then 1d6 nonlethal/15 min.",
    },
    "smoke": "Fortitude DC 15 (+1 per check) each round or spend round choking (2 consecutive rounds = 1d6 nonlethal); grants concealment (20%)",
    "catching_on_fire": "DC 15 Ref save or take 1d6 fire immediately and 1d6/round until saved (+4 to save by rolling/smothering)",
    "lava": "2d6 fire/round (20d6 total immersion), plus half damage for 1d3 rounds after",
    "source": "DMG p.303-305",
}

MARSH_AND_BOG = {
    "shallow_bog": {
        "movement_cost": "2 squares per square (1 ft. deep water/mud)",
        "tumble_dc_mod": "+2",
        "move_silently_dc_mod": "+2",
    },
    "deep_bog": {
        "movement_cost": "4 squares per square for Medium creatures (4 ft. deep); Small or smaller must swim",
        "tumble": "impossible",
        "cover_for_medium": "improved cover (+8 AC, +4 Ref) if crouching, or standard cover (+4 AC) in water",
    },
    "quicksand": {
        "spot_dc": "Survival DC 8 to spot (auto if moving at half speed or slower and probing); otherwise walk in",
        "swim_to_tread": "Swim DC 10 each round to tread water; fail by 5+ = sink below surface (drowning rules)",
        "swim_to_move": "Swim DC 15 to move 5 ft. toward solid ground",
        "pull_out_str_dc": "Str DC 15 (+5 if victim doesn't hold onto branch/rope); victim Swim DC 10 to keep head above",
    },
    "undergrowth": {
        "light": "2 squares movement, 20% concealment, +2 Tumble and Move Silently DC, +2 Hide",
        "heavy": "4 squares movement, 30% concealment, +5 Tumble and Move Silently DC, +5 Hide, no run/charge",
    },
    "hedgerows": {
        "narrow": "3 squares movement or Jump DC 10; 20% concealment",
        "wide": "requires Climb DC 10 or 4 squares movement; cover (+4 AC) and concealment",
    },
    "source": "DMG p.88 (Marsh Terrain)",
}

TREASURE_BY_EL = {
    "average_gp_by_el": {
        "1": 300, "2": 600, "3": 900, "4": 1200, "5": 1600,
        "6": 2000, "7": 2600, "8": 3400, "9": 4500, "10": 5800,
        "11": 7500, "12": 9800, "13": 13000, "14": 17000, "15": 22000,
        "16": 28000, "17": 36000, "18": 47000, "19": 61000, "20": 80000,
    },
    "guidelines": {
        "standard_split": "Roll Coins, Goods (gems/art), and Items separately per DMG Table 3-5 (p.52-55); intelligent bosses carry usable magic gear counted against their encounter treasure.",
        "npc_gear_rule": "Classed NPCs/bosses with gear equal to DMG Table 4-23 (p.127) drop that gear as their treasure; beasts/vermin hold incidental salvage or lair hoards.",
        "resale_value": "Standard arms/armor/magic items sell at 50% list; trade goods, coins, and gems at 100%.",
    },
    "source": "DMG p.51-55 (Table 3-3: Treasure Values per Encounter) & p.127",
}

XP_AND_EL = {
    "xp_award_before_dividing": {
        "cr_equals_party_level": "300 x character level (e.g., L8 vs CR 8 = 2,400 XP; L12 vs CR 12 = 3,600 XP; L13 vs CR 13 = 3,900 XP)",
        "cr_plus_1": "450 x character level (1.5x)",
        "cr_plus_2": "600 x character level (2x)",
        "cr_plus_3": "900 x character level (3x)",
        "cr_plus_4": "1,200 x character level (4x)",
        "cr_minus_1": "200 x character level (2/3x)",
        "cr_minus_2": "150 x character level (1/2x)",
        "cr_minus_3": "100 x character level (1/3x)",
        "cr_minus_4": "75 x character level (1/4x)",
        "cr_minus_5": "50 x character level (1/6x)",
        "cr_minus_6": "37.5 x character level (1/8x)",
        "cr_minus_7": "25 x character level (1/12x)",
        "cr_minus_8_or_lower": "Nothing",
        "party_size_rule": "Look up each defeated creature on each character's own level, then divide by the number of characters who took part. Do not multiply by 4 first. Example: two level-15 characters who beat a CR 12 get 1,500 / 2 = 750 XP each.",
        "low_levels": "Characters of level 1 to 3 all read the 3rd-level row.",
    },
    "el_pairing_rules": {
        "2_creatures": "CR + 2",
        "3_creatures": "CR + 3",
        "4_creatures": "CR + 4",
        "6_creatures": "CR + 5",
        "8_creatures": "CR + 6",
        "mixed_pairs": "Combine two equal ELs by adding +2 to EL.",
    },
    "encounter_difficulty_mix": {
        "easy (EL < party)": "10% of encounters",
        "challenging (EL = party)": "50% of encounters",
        "very_difficult (EL = party +1 to +4)": "15% of encounters",
        "overpowering (EL = party +5+)": "5% of encounters",
        "easy_if_handled_well": "20% of encounters",
    },
    "source": "DMG p.38 (Table 2-6: XP Awards) & p.49 (Table 3-1 & 3-2)",
}

WEALTH_BY_LEVEL = {
    "pc_expected_gp": {
        "1": 0, "2": 900, "3": 2700, "4": 5400, "5": 9000,
        "6": 13000, "7": 19000, "8": 27000, "9": 36000, "10": 49000,
        "11": 66000, "12": 88000, "13": 110000, "14": 150000, "15": 200000,
        "16": 260000, "17": 340000, "18": 440000, "19": 580000, "20": 760000,
    },
    "npc_gear_gp": {
        "1": 900, "2": 2000, "3": 2500, "4": 3300, "5": 4300,
        "6": 5600, "7": 7200, "8": 9400, "9": 12000, "10": 16000,
        "11": 21000, "12": 27000, "13": 35000, "14": 45000, "15": 59000,
        "16": 77000, "17": 100000, "18": 130000, "19": 170000, "20": 220000,
    },
    "source": "DMG p.135 (Table 5-1: Character Wealth by Level) & p.127 (Table 4-23: NPC Gear Value)",
}


# ============================================================================
# GURPS 4e REFERENCE -- verified from Basic Set: Characters and Campaigns.
# ============================================================================

GURPS_TASK_MODIFIERS = {
    "+10": "Automatic (waive roll except in extraordinary circumstances)",
    "+8 or +9": "Trivial",
    "+6 or +7": "Very Easy",
    "+4 or +5": "Easy",
    "+2 or +3": "Very Favorable",
    "+1": "Favorable",
    "0": "Average",
    "-1": "Unfavorable",
    "-2 or -3": "Very Unfavorable",
    "-4 or -5": "Hard",
    "-6 or -7": "Very Hard",
    "-8 or -9": "Dangerous",
    "-10": "Impossible",
    "time_spent": {
        "extra_time": {"2x": 1, "4x": 2, "8x": 3, "15x": 4, "30x": 5},
        "haste": "-1 per 10% less time taken (max -9 for 1/10 time; cinematic -10 instant)",
    },
    "_confidence": "VERIFIED -- Basic Set: Campaigns p. 345-346",
    "source": "GURPS 4e Basic Set: Campaigns p.345-346",
}

GURPS_FAMILIARITY_PENALTIES = {
    "unfamiliar equipment (general)": -2,
    "cultural unfamiliarity": -3,
    "equipment_quality": {
        "no equipment": {"technological": -10, "other": -5},
        "improvised equipment": {"technological": -5, "other": -2},
        "basic equipment": 0,
        "good quality (5x cost)": 1,
        "fine quality (20x cost)": 2,
        "best possible at TL": "+TL/2 (round down, min +2)",
        "missing important item": -1,
        "damaged equipment": "-1 to -3",
    },
    "non_iq_tech_skill_per_tl_diff": -1,
    "iq_tech_skill_vs_equipment_tl": {
        "TL+4 or more": "impossible",
        "TL+3": -15,
        "TL+2": -10,
        "TL+1": -5,
        "TL": 0,
        "TL-1": -1,
        "TL-2": -3,
        "TL-3": -5,
        "TL-4": -7,
        "per extra -1 TL": -2,
    },
    "_confidence": "VERIFIED -- Basic Set: Characters p. 23, 168-169 & Campaigns p. 345",
    "source": "GURPS 4e Basic Set: Characters p.168-169, Campaigns p.345",
}

GURPS_SIZE_SPEED_RANGE = {
    "rule": "SM is based on longest dimension (round up; +2 box/sphere, +1 elongated). Speed/Range sums range + speed in yd/sec (use higher entry; <=2 yd is 0; every 10x gives +6 SM or -6 Speed/Range).",
    "entries": [
        {"linear": "1/5 in.", "speed_range": 0, "sm": -15},
        {"linear": "1/3 in.", "speed_range": 0, "sm": -14},
        {"linear": "1/2 in.", "speed_range": 0, "sm": -13},
        {"linear": "2/3 in.", "speed_range": 0, "sm": -12},
        {"linear": "1 in.", "speed_range": 0, "sm": -11},
        {"linear": "1.5 in.", "speed_range": 0, "sm": -10},
        {"linear": "2 in.", "speed_range": 0, "sm": -9},
        {"linear": "3 in.", "speed_range": 0, "sm": -8},
        {"linear": "5 in.", "speed_range": 0, "sm": -7},
        {"linear": "8 in.", "speed_range": 0, "sm": -6},
        {"linear": "1 ft.", "speed_range": 0, "sm": -5},
        {"linear": "1.5 ft.", "speed_range": 0, "sm": -4},
        {"linear": "2 ft.", "speed_range": 0, "sm": -3},
        {"linear": "1 yd.", "speed_range": 0, "sm": -2},
        {"linear": "1.5 yd.", "speed_range": 0, "sm": -1},
        {"linear": "2 yd.", "speed_range": 0, "sm": 0},
        {"linear": "3 yd.", "speed_range": -1, "sm": 1},
        {"linear": "5 yd.", "speed_range": -2, "sm": 2},
        {"linear": "7 yd.", "speed_range": -3, "sm": 3},
        {"linear": "10 yd.", "speed_range": -4, "sm": 4},
        {"linear": "15 yd.", "speed_range": -5, "sm": 5},
        {"linear": "20 yd.", "speed_range": -6, "sm": 6},
        {"linear": "30 yd.", "speed_range": -7, "sm": 7},
        {"linear": "50 yd.", "speed_range": -8, "sm": 8},
        {"linear": "70 yd.", "speed_range": -9, "sm": 9},
        {"linear": "100 yd.", "speed_range": -10, "sm": 10},
        {"linear": "150 yd.", "speed_range": -11, "sm": 11},
        {"linear": "200 yd.", "speed_range": -12, "sm": 12},
        {"linear": "300 yd.", "speed_range": -13, "sm": 13},
        {"linear": "500 yd.", "speed_range": -14, "sm": 14},
        {"linear": "700 yd.", "speed_range": -15, "sm": 15},
        {"linear": "1,000 yd.", "speed_range": -16, "sm": 16},
        {"linear": "1,500 yd.", "speed_range": -17, "sm": 17},
        {"linear": "2,000 yd. (1 mi.)", "speed_range": -18, "sm": 18},
    ],
    "sense_rolls": "Subtract speed from range (minimum 0) instead of adding it.",
    "source": "GURPS 4e Basic Set: Campaigns p.550-551",
}

GURPS_HIT_LOCATIONS = {
    "humanoid": [
        {"roll": None, "location": "Eye", "penalty": -9, "note": "imp/pi/tight-beam burn front/side; >HP/10 blinds; else skull w/o extra DR"},
        {"roll": "3-4", "location": "Skull", "penalty": -7, "note": "extra DR 2; x4 wounding (non-toxic); knockdown -10"},
        {"roll": "5", "location": "Face", "penalty": -5, "note": "knockdown -5; behind hits skull; corr x1.5 (blinds on major wound)"},
        {"roll": "6-7", "location": "Right Leg", "penalty": -2, "note": "limb (pi/imp capped x1; >1/2 HP cripples)"},
        {"roll": "8", "location": "Right Arm", "penalty": -2, "note": "limb (-4 if holding shield)"},
        {"roll": "9-10", "location": "Torso", "penalty": 0, "note": "default hit location"},
        {"roll": "11", "location": "Groin", "penalty": -3, "note": "double shock from cr; knockdown -5 (males)"},
        {"roll": "12", "location": "Left Arm", "penalty": -2, "note": "limb (-4 if holding shield)"},
        {"roll": "13-14", "location": "Left Leg", "penalty": -2, "note": "limb"},
        {"roll": "15", "location": "Hand", "penalty": -4, "note": "extremity (>1/3 HP cripples; 1d 1-3 R / 4-6 L; -8 w/ shield)"},
        {"roll": "16", "location": "Foot", "penalty": -4, "note": "extremity (>1/3 HP cripples; 1d 1-3 R / 4-6 L)"},
        {"roll": "17-18", "location": "Neck", "penalty": -5, "note": "cr/corr x1.5; cut x2"},
        {"roll": None, "location": "Vitals", "penalty": -3, "note": "imp/pi x3; tight-beam burn x2"},
    ],
    "source": "GURPS 4e Basic Set: Campaigns p.552",
}

GURPS_POSTURE = {
    "standing": {"attack": 0, "defense": 0, "target_ranged": 0, "movement": "normal; may sprint"},
    "crouching": {"attack": -2, "defense": 0, "target_ranged": -2, "movement": "2/3"},
    "kneeling": {"attack": -2, "defense": -2, "target_ranged": -2, "movement": "1/3"},
    "crawling": {"attack": -4, "defense": -3, "target_ranged": -2, "movement": "1/3", "note": "only reach C melee"},
    "sitting": {"attack": -2, "defense": -2, "target_ranged": -2, "movement": "none"},
    "lying_down": {"attack": -4, "defense": -3, "target_ranged": -2, "movement": "1 yd/sec"},
    "source": "GURPS 4e Basic Set: Campaigns p.551",
}

GURPS_RANGED_MODIFIERS = {
    "visibility_cap": -10,
    "effective_skill_cap_when_blinded_or_unseen": 9,
    "attacker_maneuver": {
        "All-Out Attack (Determined)": 1,
        "Move and Attack": "-2 or -Bulk (whichever is worse)",
    },
    "attacker_situation": {
        "Bad footing": "-2 or more",
        "Close combat": "-Bulk of weapon",
        "Shock": "-HP lost last turn (max -4)",
        "ST below Min ST": "-1 per point of deficit",
    },
    "other_actions": {
        "Aim (1 turn)": "+Acc of weapon",
        "Extra Aim": "+1 (2s), +2 (3+s)",
        "Braced (stationary + Aim)": 1,
        "Pop-up attack": "-2 (no Aim)",
        "Rapid fire": "0 (2-4), +1 (5-8), +2 (9-12), +3 (13-16), +4 (17-24), +5 (25-49)",
    },
    "target_and_visibility": {
        "Light concealment / shooting through light cover": -2,
        "Target only partly exposed / crouching / kneeling / sitting / prone (torso/groin/legs)": -2,
        "Per intervening figure": -4,
        "Cannot see foe (known to 1 yd / unknown)": "-4* / -6*",
        "Blind, completely invisible, or total darkness": "-10*",
    },
    "source": "GURPS 4e Basic Set: Campaigns p.548",
}

GURPS_REACTION_TABLE = {
    "roll": "3d6 + modifiers (Appearance, Charisma, Voice, Status, Diplomacy/Fast-Talk 20+ gives +2, etc.)",
    "tiers": {
        "0 or less": "Disastrous (hates PCs, attacks viciously, denies aid, betrays)",
        "1 to 3": "Very Bad (dislikes PCs, attacks if possible, 3x/1/3x prices, malicious lies)",
        "4 to 6": "Bad (unhelpful, attacks unless outnumbered, 2x/0.5x prices, sluggish)",
        "7 to 9": "Poor (unimpressed, threats/insults, 120%/75% prices, re-roll aid -2)",
        "10 to 12": "Neutral (ignores PCs, fair prices, simple aid/info only)",
        "13 to 15": "Good (helpful, fair prices + extra info, flees if losing fight)",
        "16 to 18": "Very Good (friendly, grants most aid, volunteers info, flees/surrenders)",
        "19 or better": "Excellent (extremely friendly, goes out of way to help, loyal)",
    },
    "source": "GURPS 4e Basic Set: Campaigns p.560-561",
}

GURPS_FRIGHT_CHECK = {
    "roll": "Will (capped at 13 for the Rule of 14: 14+ always fails) + modifiers (Combat Reflexes +2, Heat of Battle +5, monster/horror penalty)",
    "on_failure": "Roll 3d6 + margin of failure:",
    "table_summary": {
        "4-5": "Stunned 1s, recover automatically",
        "6-7": "Stunned 1s; roll unmodified Will each second to recover",
        "8-9": "Stunned 1s; roll modified Will each second to recover",
        "10": "Stunned 1d s; roll modified Will each second to recover",
        "11": "Stunned 2d s; roll modified Will each second to recover",
        "12": "Retching for (25 - HT) seconds",
        "13": "Acquire a new mental quirk",
        "14-15": "Lose 1d FP and stunned 1d s (as 10)",
        "16": "Stunned 1d s (as 10) and acquire new quirk",
        "17-20": "Faint (1d to 4d min; 18-20 also injury/FP loss)",
        "21": "Panic for 1d min (Will/min to snap out)",
        "22-25": "Acquire -10 pt Delusion / Phobia / major physical effect (-15 pt)",
        "26-27": "Faint 1d min + -10 pt Delusion/Phobia",
        "28-30": "Light coma / Coma / Catatonia",
        "31-32": "Seizure (-1d FP, HT roll or 1d injury) / Stricken (2d injury)",
        "33": "Total panic (GM rolls 3d for uncontrollable reaction)",
        "34-39": "-15 pt Delusion/Phobia / severe physical effect (-20/-30 pt) / Coma + disadvantage",
        "40+": "As 39 plus permanent -1 IQ",
    },
    "source": "GURPS 4e Basic Set: Campaigns p.360-361",
}


# ============================================================================
# LOOKUP
# ============================================================================

_TABLES = {
    "balance": BALANCE_DCS,
    "bluff_vs_sense_motive": BLUFF_VS_SENSE_MOTIVE,
    "disable_device": DISABLE_DEVICE,
    "disguise": DISGUISE_MODIFIERS,
    "use_rope": USE_ROPE,
    "impersonate": IMPERSONATE_SPECIFIC_INDIVIDUAL,
    "turn_undead": TURN_UNDEAD_RESULT,
    "perform": PERFORM_DCS,
    "ride": RIDE_DCS,
    "search": SEARCH_DCS,
    "spot": SPOT_MODIFIERS,
    "swim": SWIM_DCS,
    "survival": SURVIVAL_DCS,
    "tumble": TUMBLE_DCS,
    "actions": ACTIONS_TABLE,
    "cover_and_concealment": COVER_AND_CONCEALMENT,
    "light_and_vision": LIGHT_AND_VISION,
    "breaking_objects": BREAKING_OBJECTS,
    "falling_and_hazards": FALLING_AND_HAZARDS,
    "marsh_and_bog": MARSH_AND_BOG,
    "treasure_by_el": TREASURE_BY_EL,
    "xp_and_el": XP_AND_EL,
    "wealth_by_level": WEALTH_BY_LEVEL,
    "gurps_task_modifiers": GURPS_TASK_MODIFIERS,
    "gurps_familiarity": GURPS_FAMILIARITY_PENALTIES,
    "gurps_size_speed_range": GURPS_SIZE_SPEED_RANGE,
    "gurps_hit_locations": GURPS_HIT_LOCATIONS,
    "gurps_posture": GURPS_POSTURE,
    "gurps_ranged_modifiers": GURPS_RANGED_MODIFIERS,
    "gurps_reaction": GURPS_REACTION_TABLE,
    "gurps_fright_check": GURPS_FRIGHT_CHECK,
}


def lookup(category: str) -> Dict[str, Any]:
    """Return a reference table by name, no roll. See _TABLES for valid categories."""
    if category not in _TABLES:
        raise ValueError(f"Unknown category {category!r}. Valid: {sorted(_TABLES)}")
    return {"category": category, "table": _TABLES[category]}


# ============================================================================
# CHECK -- roll and resolve, VISIBLE Phase-0-style output (not backstage)
# ============================================================================

def format_header(system: str, label: str, dc_or_target: int, modifier: int,
                   roll_result: int, total: int, success: bool, rolls=None) -> str:
    """Visible Phase-0-style header -- this belongs in prose, unlike
    personality_roll.py's backstage-only receipt. Mechanical transparency is
    the rule outside the personality layer."""
    lines = [f"═══ SKILL CHECK: {label} ({system}) ═══"]
    if system == "3.5e":
        lines.append(f"d20 roll: {roll_result} + modifier {modifier:+d} = {total}  vs DC {dc_or_target}")
    else:
        lines.append(f"3d6 roll: {rolls} = {roll_result}  vs target {dc_or_target} (skill {modifier:+d} applied)")
    lines.append(f"RESULT: {'SUCCESS' if success else 'FAILURE'}")
    return "\n".join(lines)


def check_35e(label: str, dc: int, modifier: int = 0) -> Dict[str, Any]:
    """d20 + modifier vs DC."""
    roll = roll_d20()
    total = roll + modifier
    success = total >= dc
    result = {
        "mode": "check",
        "system": "3.5e",
        "label": label,
        "dc": dc,
        "modifier": modifier,
        "roll_d20": roll,
        "total": total,
        "success": success,
        "critical": roll == 20,
        "fumble": roll == 1,
    }
    result["header"] = format_header("3.5e", label, dc, modifier, roll, total, success)
    return result


def check_gurps(label: str, skill: int, modifier: int = 0, *, apply_auto_results: bool = False) -> Dict[str, Any]:
    """GURPS quick check: roll 3d6, succeed if roll <= (skill + modifier),
    margin of success/failure = (skill + modifier) - roll."""
    total, rolls = roll_3d6()
    effective_skill = skill + modifier
    success = total <= effective_skill
    if apply_auto_results:
        success = total <= 4 or (total <= 16 and success)
    margin = effective_skill - total
    critical_on_17_at = 15 if apply_auto_results else 14
    result = {
        "mode": "check",
        "system": "GURPS",
        "label": label,
        "skill": skill,
        "modifier": modifier,
        "effective_skill": effective_skill,
        "roll_3d6": total,
        "rolls": rolls,
        "margin": margin,
        "success": success,
        "critical_success": total <= 4 or (total == 5 and effective_skill >= 15) or (total == 6 and effective_skill >= 16),
        "critical_failure": (total >= 18 or (total == 17 and effective_skill <= critical_on_17_at)
                             or (not success and margin <= -10)),
    }
    result["header"] = format_header("GURPS", label, effective_skill, modifier, total, total, success, rolls=rolls)
    return result


# ============================================================================
# SELFTEST
# ============================================================================

def selftest():
    print("### SELFTEST 1 -- lookup, Disable Device reference table ###")
    print(json.dumps(lookup("disable_device"), indent=2))

    print("\n### SELFTEST 2 -- lookup, GURPS task modifier ladder (flagged MEDIUM confidence) ###")
    print(json.dumps(lookup("gurps_task_modifiers"), indent=2))

    print("\n### SELFTEST 3 -- check, 3.5e, disarming a Wicked trap (DC 25, +8 Disable Device) ###")
    r = check_35e("Disarm a wicked trap", dc=25, modifier=8)
    print(json.dumps(r, indent=2))
    print(r["header"])

    print("\n### SELFTEST 4 -- check, GURPS, Vara talking her way past a checkpoint (skill 14, -2 unfamiliar jurisdiction) ###")
    r = check_gurps("Fast-Talk the checkpoint guard", skill=14, modifier=-2)
    print(json.dumps(r, indent=2))
    print(r["header"])

    print("\n### SELFTEST 5 -- check, 3.5e, Tumble through an enemy-occupied square, second enemy in the chain (DC 25 base +2) ###")
    r = check_35e("Tumble through enemy square (2nd enemy)", dc=27, modifier=12)
    print(json.dumps(r, indent=2))
    print(r["header"])


# ============================================================================
# CLI
# ============================================================================

def build_arg_parser():
    p = argparse.ArgumentParser(description="Non-combat skill/task reference & roller (companion to fused_round.py and personality_roll.py).")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--mode", choices=["lookup", "check-35e", "check-gurps"])
    p.add_argument("--json", help="Path to a JSON file with kwargs for the chosen mode.")
    p.add_argument("--json-string", help="Inline JSON with kwargs for the chosen mode.")
    return p


def main():
    p = build_arg_parser()
    args = p.parse_args()

    if args.selftest:
        selftest()
        return

    if not args.mode:
        print("Specify --mode {lookup,check-35e,check-gurps} with --json/--json-string, or use --selftest.",
              file=sys.stderr)
        sys.exit(1)

    if args.json:
        with open(args.json, "r", encoding="utf-8") as f:
            kwargs = json.load(f)
    elif args.json_string:
        kwargs = json.loads(args.json_string)
    else:
        print("Provide --json or --json-string with the mode's arguments.", file=sys.stderr)
        sys.exit(1)

    fn = {"lookup": lookup, "check-35e": check_35e, "check-gurps": check_gurps}[args.mode]
    result = fn(**kwargs)
    print(json.dumps(result, indent=2))
    if "header" in result:
        print("\n" + result["header"])


if __name__ == "__main__":
    main()
