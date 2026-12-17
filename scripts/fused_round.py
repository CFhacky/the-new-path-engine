#!/usr/bin/env python3
"""
fused_round.py — FUSED combat engine resolver (see COMBAT.md for state and replay)
The New Path / Arik arc — surface-campaign-master-gm skill

Implements SKILL.md Section 3 ("Combat — THE FUSED ENGINE") and the full
protocol mirrored on the Notion Talent Catalog page (Part VII: The Fused
Resolution Protocol; Part VIII: The Numbers Standard), page ID
37ce8214-84b0-81d3-ab92-fb245a10f9a1.

ROUND ORDER (binding, do not reorder):
    stance (free)
      -> 3.5e action (choose attack sequence: iteratives / haste / whirlwind)
      -> per strike:
           d20 (spend Deceptive Attack / targeted-strike penalties)
           -> defender 3d6 (Parry/Block/Dodge contest; confirmed crits skip this)
           -> damage
           -> DR (before multipliers; "ignores armor" riders skip this step)
           -> multipliers (crit / targeted-strike)
           -> riders (Numbers Standard effect classes, if any)
           -> crit tables (confirmed threats, below-0 hits, targeted vitals/neck/limb)
           -> Fury (maxed base dice)
      -> enemy mirror (defender's own strikes, same procedure)
      -> morale (mob targets only, at configured thresholds)

THREE LAYERS, FUSED (not chosen between):
    Layer 1 (3.5e chassis)  — action economy, BAB iteratives, HP pools, d20 to-hit vs AC.
    Layer 2 (GURPS contest) — defender rolls 3d6 vs Parry/Block/Dodge (roll UNDER the
                               target number to defend). Deceptive Attack: -4 on the
                               attacker's d20 buys -2 on the defender's target number,
                               repeatable. Multi-threat: -1 per extra attacker, cap -3.
                               Targeted strikes: vitals -3/x3 (impaling weapons), neck -5,
                               limb -2. Armor = DR, subtracted before multipliers;
                               "ignores armor" riders skip DR.
    Layer 3 (WFRP grammar)  — stances (All-Out = +4 to-hit / NO active defenses that
                               round — the price is real), talents, location crit tables
                               on confirmed threats and on hits that drop a target to or
                               below 0 HP, Fury on maxed base damage dice, morale tests
                               for mob targets at casualty thresholds.

All dice are rolled with Python's `secrets` module (cryptographically-seeded, not
reproducible, no rerolls) and every raw die is shown in the output. This script does
not invent numbers outside what SKILL.md and the Talent Catalog specify; where the
source material is silent on an exact sub-rule (e.g. mob morale thresholds), the
ruling is called out explicitly in a comment and in the --selftest output so Chad can
override it.

USAGE
    python3 fused_round.py --json round.json
    python3 fused_round.py --json-string '{...}'
    python3 fused_round.py --selftest
    python3 fused_round.py --attacker "Korgan Bloodaxe" --bab 16 --weapon-dice 1d10 \
        --weapon-bonus 8 --target "Gnoll Skirmisher" --target-ac 15 \
        --target-defense-skill Dodge --target-defense-value 11 --target-dr 1 --target-hp 13

    (add --python to any of the round forms for the Python roster rollback)

The command line resolves a round as one roster turn on the Rust kernel turn
(encounter.resolve_round; owner ruling, 8 December 2026), failing closed
without a kernel executable. Declarations the roster turn lacks (non-Guarded
stances, the strike talents, targeted strikes, several struck targets, Block,
a due morale test) are refused with kernel_bridge.Unsupported. The functions
below stay the strike primitive the roster itself calls (resolve_strike) and
the reference resolve_round the selftest demonstrates.

Input JSON schema — see build_arg_parser() --json-schema for a printable copy, or
read SCHEMA_DOC below.
"""

import argparse
import json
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
import re
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):          # cp1252 consoles choke on box glyphs
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ============================================================================
# DICE ENGINE — secrets-backed, no rerolls, raw values always retained
# ============================================================================

def roll_die(sides: int) -> int:
    """Cryptographically-seeded 1..sides roll."""
    source = _roll_source.get()
    if source is None:
        return secrets.randbelow(sides) + 1
    value = source(sides)
    if not isinstance(value, int) or not 1 <= value <= sides:
        raise ValueError(f"Invalid d{sides} roll: {value}")
    return value


def roll_d20() -> int:
    return roll_die(20)


DICE_EXPR_RE = re.compile(r"^\s*(\d+)d(\d+)\s*([+-]\s*\d+)?\s*$", re.IGNORECASE)


def roll_dice_expr(expr: str):
    """Parse and roll a 'NdM+K' expression. Returns (total, [raw dice], mod)."""
    m = DICE_EXPR_RE.match(expr)
    if not m:
        raise ValueError(f"Bad dice expression: {expr!r} (expected e.g. '1d10+3')")
    n, sides, mod = int(m.group(1)), int(m.group(2)), m.group(3)
    mod = int(mod.replace(" ", "")) if mod else 0
    rolls = [roll_die(sides) for _ in range(n)]
    return sum(rolls) + mod, rolls, mod, sides


def roll_3d6():
    """GURPS-style contest roll: 3d6, roll UNDER the target number to succeed."""
    rolls = [roll_die(6) for _ in range(3)]
    return sum(rolls), rolls


# ============================================================================
# CONSTANTS — stance table, targeted-strike table, talent hooks, crit tables
# ============================================================================

# Stance modifiers. All-Out is the only one with an explicit number in SKILL.md
# (+4 to-hit / no active defenses). The others are a reasonable, symmetric WFRP-
# style spread consistent with "the price is real" — flag with --stance-table
# if Chad wants different numbers; nothing here is load-bearing outside this
# script (Notion Talent Catalog does not number Guarded/Aggressive/Defensive).
STANCES = {
    "Guarded":    {"to_hit": 0,  "defense_delta": 0,  "active_defense": True},
    "Aggressive": {"to_hit": 2,  "defense_delta": -2, "active_defense": True},
    "Defensive":  {"to_hit": -2, "defense_delta": 2,  "active_defense": True},
    "All-Out":    {"to_hit": 4,  "defense_delta": 0,  "active_defense": False},
}

# Targeted strikes (Notion Talent Catalog, Part VII).
TARGETED_STRIKES = {
    "vitals": {"to_hit": -3, "multiplier_if_impaling": 3, "forces_crit_table": True},
    "neck":   {"to_hit": -5, "multiplier_if_impaling": 1, "forces_crit_table": True},
    "limb":   {"to_hit": -2, "multiplier_if_impaling": 1, "forces_crit_table": True},
}

# Talent hooks actually mechanized by this script. The remaining ten of the
# fifteen (Wall of Steel, Shieldsman, Sure Shot, Quick Draw, Disarm Master,
# Street Fighting, Rapid Reload, Duellist's Eye, Mighty Shot) are positioning/
# ranged/social talents with no single-round-resolver hook — SKILL.md self-check
# says mechanics resolve on this engine but doesn't require every talent to have
# a numeric effect here; GM applies those narratively.
TALENT_STRIKE_MIGHTY_BLOW = "Strike Mighty Blow"     # +2 dmg, +1 per die in the roll
TALENT_STRIKE_TO_INJURE = "Strike to Injure"         # crit severity +1 on location tables
TALENT_LIGHTNING_PARRY = "Lightning Parry"           # +1 extra defense reaction/round
TALENT_BLOOD_RITE_FURY = "Blood-Rite Fury"           # widens Fury trigger to ANY die maxed

# Location crit table (d10) x severity (d6, +1 per Strike to Injure). This is the
# script's concrete implementation of "location crit tables on confirmed threats
# and below-0 hits" — SKILL.md names the trigger conditions but not a numbered
# table, so this is the ruling; override freely, it's isolated in one place.
LOCATION_TABLE = {
    (1, 2): "Head",
    (3, 4): "Neck",
    (5, 6): "Torso",
    (7, 8): "Arm/Weapon Hand",
    (9, 10): "Leg",
}

SEVERITY_TABLE = {
    1: "Light — no lasting effect, GM narrates the graze",
    2: "Light — no lasting effect, GM narrates the graze",
    3: "Serious — bleeding/penalty, GM narrates the wound",
    4: "Serious — bleeding/penalty, GM narrates the wound",
    5: "Critical — apply the location consequence",
    6: "Critical — apply the location consequence",
    7: "Lethal — instant severe consequence (Strike to Injure escalation)",
}


CRIT_TURN_LOCATIONS = ("Head", "Neck", "Torso")
CRIT_LIMB_LOCATIONS = ("Arm/Weapon Hand", "Leg")
CRIPPLE_EFFECTS = {
    "Leg": "crippled leg — half speed; no run, charge or withdraw; a flier cannot launch from the ground",
    "Arm/Weapon Hand": "crippled arm/claw/wing — no attacks or parries with it; anything held in it is dropped",
}


_transition_backend = ContextVar("transition_backend", default=None)
_critical_backend = ContextVar("critical_backend", default=None)


def critical_consequence(location: str, severity_total: int, packet: int,
                         max_hp: int, no_brain: bool) -> Dict[str, Any]:
    """Apply the Part IX amendment to one crit-table result. Pure function."""
    backend = _critical_backend.get()
    if backend is not None:
        return backend(location, severity_total, packet, max_hp, no_brain)
    if severity_total >= 7:
        return {"effect": "lethal", "note": "Lethal — instant severe consequence (unchanged)"}
    if severity_total < 5:
        return {"effect": "wound", "note": "no Critical result"}
    if location == "Head" and no_brain:
        return {"effect": "none", "note": "No Brain — head result treated as face, no effect"}
    if location in CRIT_TURN_LOCATIONS:
        return {"effect": "incapacitated",
                "note": f"Critical {location.lower()} — loses next own turn; no active defenses until it ends"}
    threshold = (max_hp + 1) // 2
    if packet >= threshold:
        return {"effect": "crippled", "limb": location, "threshold": threshold,
                "note": f"packet {packet} >= half max HP {threshold}: {CRIPPLE_EFFECTS[location]}"}
    return {"effect": "wound", "limb": location, "threshold": threshold,
            "note": f"limb Critical, packet {packet} < half max HP {threshold}: wound only, no lost turn, no cripple"}


def location_lookup(d10_roll: int) -> str:
    for (lo, hi), name in LOCATION_TABLE.items():
        if lo <= d10_roll <= hi:
            return name
    return "Torso"


def draw_location(defender):
    backend = _transition_backend.get()
    faces = []
    while True:
        face = roll_die(10)
        faces.append(face)
        if backend:
            loc = backend("location", face=face, no_head=defender.no_head, no_neck=defender.no_neck)
        else:
            loc = location_lookup(face)
            if (loc == "Head" and defender.no_head) or (loc == "Neck" and defender.no_neck):
                loc = None
        if loc is not None:
            return loc, faces


def select_defense(dodge, primary, spare, prior, repeat, spare_repeat):
    backend = _transition_backend.get()
    if backend:
        return tuple(backend("select", dodge=dodge, primary=primary, spare=spare,
                             prior=prior, repeat=repeat, spare_repeat=spare_repeat))
    best = max((base - prior * penalty for base, penalty in
                ((primary, repeat), (spare, spare_repeat)) if base is not None), default=None)
    if best is not None and best > dodge:
        return "Parry", best, best, prior + 1
    return "Dodge", best, dodge, prior


def defense_gate(confirmed, suppressed, all_out):
    backend = _transition_backend.get()
    if backend:
        return backend("gate", confirmed=confirmed, suppressed=suppressed, all_out=all_out)
    return "critical" if confirmed else "suppressed" if suppressed else "all_out" if all_out else "roll"


def defense_contest(target, total, halve, limits):
    backend = _transition_backend.get()
    if backend:
        return tuple(backend("contest", target=target, total=total, halve=halve, limits=limits))
    if halve:
        target = (target + 1) // 2
    success = total <= target
    if limits:
        success = total <= 4 or (total < 17 and success)
    return target, success


def d20_success(raw, total, target, natural):
    """A d20 test; natural limits make 20 succeed and 1 fail (Temple+ isMiss)."""
    backend = _transition_backend.get()
    if backend:
        return backend("d20_check", raw=raw, total=total, target=target, natural=natural)
    return raw == 20 or (raw != 1 and total >= target) if natural else total >= target


def attack_roll(raw, modifier, ac, threat_range, critical_immune, natural):
    """(total, hit, threatened) for one attack roll against AC."""
    backend = _transition_backend.get()
    if backend:
        r = backend("attack_roll", raw=raw, modifier=modifier, ac=ac, threat_range=threat_range,
                    critical_immune=critical_immune, natural=natural)
        return r["total"], r["hit"], r["threatened"]
    total = raw + modifier
    return total, d20_success(raw, total, ac, natural), not critical_immune and raw >= threat_range


def typed_damage(raw, resistance):
    """Apply flat resistance before a sourced half-damage rule. Immunity blocks the packet."""
    backend = _transition_backend.get()
    immune = resistance == "immune"
    half = isinstance(resistance, dict) and resistance["half"]
    flat = resistance["flat"] if half else (0 if immune else resistance)
    if backend:
        applied = backend("typed_damage", raw=raw, resistance=flat, immune=immune)
    else:
        applied = 0 if immune else max(0, raw - flat)
    return applied // 2 if half else applied


def armor_damage(raw, dr, ignores_armor, multiplier):
    """(DR applied, damage after DR, final damage after the multiplier)."""
    backend = _transition_backend.get()
    if backend:
        r = backend("armor_damage", raw=raw, dr=dr, ignores_armor=ignores_armor,
                    multiplier=multiplier)
        return r["dr_applied"], r["after_dr"], r["final"]
    # transitions.rs ArmorDamage refuses these: a negative DR (card DR plus
    # "dr" modifiers, abilities.Turn.dr) or a multiplier below 1.
    if dr < 0 or multiplier < 1:
        raise ValueError("invalid armor damage")
    if ignores_armor:
        return 0, raw, raw * multiplier
    after = max(0, raw - dr)
    return min(dr, raw), after, after * multiplier


# d100 hit locations as (location, highest roll). 40K Roleplay: Dark Heresy
# core rulebook Table 7-7 (01-10 head, 11-30 arms, 31-70 body, 71-00 legs);
# WFRP 2e: Old World Bestiary Table AP-1, the core biped table (01-15 head,
# 16-55 arms, 56-80 body, 81-00 legs). Right and left limbs share one entry:
# armour in both systems covers "arms" and "legs" together.
HIT_LOCATION_TABLES = {
    "40k": (("head", 10), ("arms", 30), ("body", 70), ("legs", 100)),
    "wfrp": (("head", 15), ("arms", 55), ("body", 80), ("legs", 100)),
}
ARMOUR_LOCATIONS = ("head", "arms", "body", "legs")


def location_armour(points, table, roll, pen, primitive_weapon, primitive_armour):
    """(location, Armour Points standing against the hit, reference points).

    ``points`` is one Armour Points value for every location or a map over
    ARMOUR_LOCATIONS; a map needs ``table`` and the hit's d100 ``roll``. The
    reference is what the card's DR already counts (the body's points).
    Primitive weapons double Armour Points unless the armour is Primitive too;
    Primitive armour gives half (round up) against other weapons (Dark Heresy
    core, weapon quality Primitive and "Primitive Armour"). Penetration then
    reduces the points, never below 0."""
    backend = _transition_backend.get()
    if backend:
        r = backend("location_armour", points=points, table=table, roll=roll, pen=pen,
                    primitive_weapon=primitive_weapon, primitive_armour=primitive_armour)
        return r["location"], r["points"], r["reference"]
    if type(pen) is not int or pen < 0:
        raise ValueError("invalid penetration")
    if isinstance(points, dict):
        if table not in HIT_LOCATION_TABLES or set(points) != set(ARMOUR_LOCATIONS):
            raise ValueError("invalid location armour")
        if type(roll) is not int or not 1 <= roll <= 100:
            raise ValueError("invalid hit location roll")
        location = next(name for name, top in HIT_LOCATION_TABLES[table] if roll <= top)
        ap, reference = points[location], points["body"]
    else:
        if roll is not None:
            raise ValueError("uniform armour takes no location roll")
        location, ap, reference = None, points, points
    if any(type(x) is not int or x < 0 for x in (ap, reference)):
        raise ValueError("invalid armour points")
    if primitive_weapon and not primitive_armour:
        ap *= 2
    elif primitive_armour and not primitive_weapon:
        ap = (ap + 1) // 2
    return location, max(0, ap - pen), reference


def severity_lookup(total: int) -> str:
    total = max(1, min(7, total))
    return SEVERITY_TABLE[total]


# ============================================================================
# BAB ITERATIVES (Layer 1, 3.5e chassis)
# ============================================================================

def bab_iteratives(bab: int, haste: bool = False) -> List[int]:
    """Standard 3.5e full-attack progression: BAB, BAB-5, BAB-10, ... down to >=1.
    Haste inserts one extra attack at the character's full (highest) bonus.
    Example: BAB 16 -> [16, 11, 6, 1]; SKILL.md's own worked example drops the
    trailing +1 for brevity ("+16/+11/+6") but the +1 iterative is real 3.5e RAW
    and included here — trim it in the JSON's "strikes" override if undesired.
    """
    bonuses = []
    b = bab
    while b >= 1:
        bonuses.append(b)
        b -= 5
    if not bonuses:
        bonuses = [bab]
    if haste:
        bonuses.insert(0, bab)
    return bonuses


# ============================================================================
# DATA MODEL
# ============================================================================

@dataclass
class Weapon:
    name: str = "weapon"
    dice: str = "1d8"
    bonus: int = 0
    threat_range: int = 20   # natural roll needed to threaten a crit
    crit_mult: int = 2
    dmg_type: str = "slashing"   # slashing | piercing | bludgeoning | impaling
    ignores_armor: bool = False


@dataclass
class Defender:
    name: str
    ac: int = 10
    dr: int = 0
    defense_skill: str = "Dodge"     # Parry | Block | Dodge
    defense_value: int = 10          # GURPS target number, roll 3d6 UNDER this to defend
    hp: int = 10
    all_out: bool = False            # in All-Out stance = no active defenses this round
    multi_threat_count: int = 0      # extra attackers already engaging this target this round
    is_mob: bool = False
    mob_count: int = 0
    mob_starting_count: int = 0
    leader_down: bool = False

    max_hp: Optional[int] = None     # defaults to starting hp; used for the limb-cripple threshold
    no_brain: bool = False           # GURPS No Brain (B60): head crit result has no effect
    incapacitated: bool = False      # Part IX amendment: no active defenses until its next turn ends
    crippled: List[str] = field(default_factory=list)
    no_head: bool = False            # absent anatomy rerolls; distinct from No Brain
    no_neck: bool = False
    own_turns_completed: int = 0
    own_turn_active: bool = False
    critical_expires_after_own_turn: Optional[int] = None
    # Stance price carried between own turns (Part IX stance table). The
    # delta is already folded into defense_value; begin_own_turn() unwinds it.
    stance: Optional[str] = None
    stance_defense_delta: int = 0
    critical_immune: bool = False
    nonlethal: int = 0

    def __post_init__(self):
        if self.max_hp is None:
            self.max_hp = self.hp
        # Old PR #345 saves have only the flag: migrate it to one pending own turn.
        if self.incapacitated and self.critical_expires_after_own_turn is None:
            self.critical_expires_after_own_turn = self.own_turns_completed + 1

    def nonlethal_condition(self):
        if not self.nonlethal:
            return None
        backend = _transition_backend.get()
        if backend:
            return backend("nonlethal_condition", hp=self.hp, nonlethal=self.nonlethal)
        if self.hp <= 0 or self.nonlethal < self.hp:
            return None
        return "staggered" if self.nonlethal == self.hp else "unconscious"

    def take_packet(self, amount):
        backend = _transition_backend.get()
        if type(amount) is not int or amount < 0:
            raise ValueError("expected nonnegative damage packet")
        self.hp = backend("damage", hp=self.hp, amount=amount) if backend else self.hp - amount

    def take_mixed_packet(self, lethal, nonlethal):
        if any(type(amount) is not int or amount < 0 for amount in (lethal, nonlethal)):
            raise ValueError("expected nonnegative damage packets")
        backend = _transition_backend.get()
        if backend:
            self.hp, self.nonlethal = backend(
                "injury_packet", hp=self.hp, nonlethal=self.nonlethal,
                lethal_damage=lethal, nonlethal_damage=nonlethal)
        else:
            self.hp -= lethal
            self.nonlethal += nonlethal

    def apply_consequence(self, consequence):
        if consequence["effect"] == "incapacitated":
            self.apply_critical_turn_loss()
        elif consequence["effect"] == "crippled":
            location = consequence["limb"]
            if location not in CRIT_LIMB_LOCATIONS:
                raise ValueError("unknown limb")
            backend = _transition_backend.get()
            if backend:
                self.crippled[:] = backend("cripple", limbs=self.crippled, location=location)
            elif location not in self.crippled:
                self.crippled.append(location)

    def apply_critical_turn_loss(self):
        backend = _transition_backend.get()
        expiry = (backend("apply", completed=self.own_turns_completed, active=self.own_turn_active)
                  if backend else self.own_turns_completed + (2 if self.own_turn_active else 1))
        self.incapacitated = True
        self.critical_expires_after_own_turn = expiry

    def begin_own_turn(self) -> bool:
        """Return whether this own turn is lost. Keep defenses off through its end."""
        if self.own_turn_active:
            raise ValueError(f"{self.name}: own turn already active")
        self.own_turn_active = True
        # A stance prices the whole turn, until the next own turn is declared.
        self.defense_value -= self.stance_defense_delta
        self.stance_defense_delta = 0
        self.stance = None
        self.all_out = False
        return self.incapacitated

    def declare_stance(self, stance: str):
        """Carry this turn's stance price on the saved state: All-Out = no active
        defenses until the next own turn; Aggressive/Defensive shift the GURPS
        defense target by the Part IX table."""
        mods = STANCES[stance]
        self.defense_value -= self.stance_defense_delta
        self.stance = stance
        self.stance_defense_delta = mods["defense_delta"]
        self.defense_value += self.stance_defense_delta
        self.all_out = not mods["active_defense"]

    def end_own_turn(self):
        """Only an explicitly begun OWN turn advances the Critical expiry clock."""
        if not self.own_turn_active:
            raise ValueError(f"{self.name}: no own turn active")
        backend = _transition_backend.get()
        if backend:
            self.own_turns_completed, self.incapacitated, self.critical_expires_after_own_turn = backend(
                "finish", completed=self.own_turns_completed, active=self.own_turn_active,
                expiry=self.critical_expires_after_own_turn, suppressed=self.incapacitated)
            self.own_turn_active = False
            return
        self.own_turns_completed += 1
        self.own_turn_active = False
        expiry = self.critical_expires_after_own_turn
        if expiry is not None and self.own_turns_completed >= expiry:
            self.incapacitated = False
            self.critical_expires_after_own_turn = None

    def effective_defense_target(self, deceptive_penalty: int) -> int:
        backend = _transition_backend.get()
        if backend:
            return backend("target", rating=self.defense_value, penalty=deceptive_penalty,
                           threats=self.multi_threat_count)
        mt_penalty = min(self.multi_threat_count, 3)  # cap -3
        target = self.defense_value - deceptive_penalty - mt_penalty
        return max(target, 0)


@dataclass
class Strike:
    target: str
    iterative_bonus: int = 0
    deceptive: int = 0             # e.g. -4, -8 ... (multiple of 4, on the d20)
    targeted: Optional[str] = None  # "vitals" | "neck" | "limb" | None
    label: str = ""                 # e.g. "Whirlwind vs Gnoll 3"


@dataclass
class Attacker:
    name: str
    bab: int = 1
    attack_bonus: int = 0            # flat bonus (Str/weapon/etc.) added to every iterative
    stance: str = "Guarded"
    haste: bool = False
    whirlwind: bool = False
    weapon: Weapon = field(default_factory=Weapon)
    talents: List[str] = field(default_factory=list)
    strikes: Optional[List[Strike]] = None   # explicit override; else auto-generated


# ============================================================================
# RESOLUTION
# ============================================================================

def build_strikes(attacker: Attacker, default_target: str) -> List[Strike]:
    """Auto-generate the strike list from BAB iteratives / haste / whirlwind if the
    caller didn't supply an explicit list."""
    if attacker.strikes:
        return attacker.strikes
    bonuses = bab_iteratives(attacker.bab, attacker.haste)
    if attacker.whirlwind:
        # Whirlwind = ONE full-bonus strike vs everyone in reach; caller is
        # expected to supply one Strike per target instead. Fallback: single
        # full-bonus strike at the default target.
        return [Strike(target=default_target, iterative_bonus=bonuses[0],
                        label="Whirlwind")]
    return [Strike(target=default_target, iterative_bonus=b,
                    label=f"Iterative @ +{b}") for b in bonuses]


@dataclass
class StrikeHooks:
    """Optional encounter callbacks. Keep character rules outside shared defaults."""
    before: Any = lambda roll, target: roll
    confirm: int = 0
    phase_miss: Any = lambda: False
    rating: Any = None
    damage: Any = lambda total, rolls: (total, rolls)
    fury: bool = True
    riders: Any = None
    natural_limits: bool = False
    favored: bool = False
    immune_base: bool = False
    base_packet: Any = None
    strike_multiplier: int = 1
    extra_weapon_damage: Any = None
    nonlethal_base: bool = False
    nonlethal_fury: bool = False
    # Lethal damage less what the defender's temporary hit points take
    # (abilities TEMP_HP).
    absorb: Any = None
    ambush: bool = False
    # Set by resolve_strike before the riders hook (abilities CRIT_RIDERS).
    confirmed_crit: bool = False


def resolve_strike(attacker: Attacker, defender: Defender, strike: Strike,
                    stance_mods: dict, hooks=None) -> Dict[str, Any]:
    """Resolve one strike through all three layers. Returns a structured log entry."""
    entry: Dict[str, Any] = {
        "attacker": attacker.name,
        "target": defender.name,
        "label": strike.label,
    }

    # ---- Layer 1 + 2 setup: to-hit modifiers ----
    to_hit_mod = attacker.attack_bonus + strike.iterative_bonus + stance_mods["to_hit"]
    deceptive_penalty_on_dhit = 0
    deceptive_bonus_vs_defense = 0
    if strike.deceptive:
        if strike.deceptive % 4 != 0 or strike.deceptive > 0:
            raise ValueError("deceptive must be a negative multiple of 4, e.g. -4, -8")
        steps = abs(strike.deceptive) // 4
        deceptive_penalty_on_dhit = strike.deceptive           # e.g. -4, -8
        deceptive_bonus_vs_defense = steps * 2                 # 2:1 payoff
    to_hit_mod += deceptive_penalty_on_dhit

    targeted_info = None
    if strike.targeted:
        targeted_info = TARGETED_STRIKES[strike.targeted]
        to_hit_mod += targeted_info["to_hit"]

    # ---- d20 attack roll vs AC ----
    d20_raw = roll_d20()
    if hooks and hooks.favored: d20_raw=max(d20_raw,roll_d20())
    if hooks:
        entry["initial_d20"] = d20_raw
        from copy import copy
        temporary = copy(defender)
        temporary.crippled = list(defender.crippled)
        d20_raw = hooks.before(d20_raw, temporary)
        ac = temporary.ac
    else:
        ac = defender.ac
    natural = bool(hooks and getattr(hooks, "natural_limits", False))
    d20_total, hit_chassis, threatened = attack_roll(
        d20_raw, to_hit_mod, ac, attacker.weapon.threat_range, bool(defender.critical_immune), natural)

    confirmed_crit = False
    confirm_raw = None
    confirm_total = None
    if threatened and hit_chassis:
        confirm_raw = roll_d20()
        if hooks and hooks.favored: confirm_raw=max(confirm_raw,roll_d20())
        confirm_total = confirm_raw + to_hit_mod + (hooks.confirm if hooks else 0)
        confirmed_crit = d20_success(confirm_raw, confirm_total, ac, natural)

    entry.update({
        "to_hit_mod": to_hit_mod,
        "d20_raw": d20_raw,
        "d20_total": d20_total,
        "target_ac": ac,
        "hit_chassis": hit_chassis,
        "deceptive_spend": strike.deceptive,
        "deceptive_bonus_vs_defense": deceptive_bonus_vs_defense,
        "targeted": strike.targeted,
        "threatened": threatened,
        "confirm_modifier": to_hit_mod + (hooks.confirm if hooks else 0),
        "confirm_raw": confirm_raw,
        "confirm_total": confirm_total,
        "confirmed_crit": confirmed_crit,
    })

    if not hit_chassis:
        entry["result"] = "MISS (chassis)"
        entry["damage_dealt"] = 0
        return entry

    # ---- Layer 2: GURPS defense contest (skipped on confirmed crit or All-Out defender) ----
    if hooks and hooks.phase_miss():
        return dict(entry,result="phase",damage_dealt=0)
    defense_rolled = False
    defense_total = None
    defense_rolls = None
    defense_target = None
    defended = False

    unconscious = defender.nonlethal_condition() == "unconscious"
    gate = defense_gate(bool(confirmed_crit), defender.incapacitated or unconscious, defender.all_out)
    if gate == "critical":
        entry["defense_note"] = "Confirmed crit — undefendable, no 3d6 rolled."
    elif gate == "suppressed":
        entry["defense_note"] = ("Unconscious from nonlethal damage." if unconscious else
                                 "Critical suppression through the next affected own turn.")
    elif gate == "all_out":
        entry["defense_note"] = f"{defender.name} is All-Out this round — no active defenses."
    else:
        rating_source = defender
        if hooks and hooks.rating is not None:
            temporary.defense_value = hooks.rating()
            rating_source = temporary
        defense_target = rating_source.effective_defense_target(deceptive_bonus_vs_defense)
        defense_total, defense_rolls = roll_3d6()
        defense_rolled = True
        defense_target, defended = defense_contest(
            defense_target, defense_total, bool(getattr(hooks, "halve_defense", False)),
            bool(getattr(hooks, "defense_limits", False)))
        entry["defense_note"] = (
            f"{defender.defense_skill} {defense_total} ({'+'.join(map(str, defense_rolls))}) "
            f"vs target {defense_target} -> {'DEFENDED' if defended else 'FAILED'}"
        )

    entry.update({
        "defense_rolled": defense_rolled,
        "defense_total": defense_total,
        "defense_rolls": defense_rolls,
        "defense_target": defense_target,
        "defended": defended,
    })

    if defended:
        entry["result"] = "DEFENDED (GURPS contest)"
        entry["damage_dealt"] = 0
        return entry

    if hooks and getattr(hooks, "after_defense", None) and hooks.after_defense():
        return dict(entry, result="negated after defense", damage_dealt=0)

    # ---- Damage ----
    dmg_total, dmg_rolls, dmg_mod, die_sides = roll_dice_expr(attacker.weapon.dice)
    dmg_total += attacker.weapon.bonus
    if hooks:
        dmg_total, dmg_rolls = hooks.damage(dmg_total, dmg_rolls)
        if dmg_total is None:
            return dict(entry,result="resisted",damage_dealt=0)
        if hooks.ambush:
            bonus = min(4, max(0, (d20_total - ac - 2) // 4))
            if bonus:
                entry["ambush_damage"] = bonus
                dmg_total += bonus

    mighty_blow = TALENT_STRIKE_MIGHTY_BLOW in attacker.talents
    if mighty_blow:
        dmg_total += 2 + len(dmg_rolls)  # "+2 melee damage / +1 per die swing"

    if hasattr(attacker.weapon, "base_damage_multiplier_num"):
        num = attacker.weapon.base_damage_multiplier_num
        den = attacker.weapon.base_damage_multiplier_den
        if min(num, den) < 1:
            raise ValueError("base damage multiplier must be positive")
        entry["base_damage_before_multiplier"] = dmg_total
        entry["base_damage_multiplier"] = [num, den]
        dmg_total = dmg_total * num // den
    raw_damage_before_dr = dmg_total

    # DR applies before the multiplier (ignores_armor riders skip it): armor_damage below.

    # ---- Multipliers: confirmed crit OR targeted-strike (impaling) — do not stack,
    # higher of the two applies (explicit ruling; source text doesn't say whether
    # they stack, and unbounded stacking breaks the calibrated temperature). ----
    multiplier = 1
    multiplier_source = None
    if confirmed_crit:
        multiplier = attacker.weapon.crit_mult
        multiplier_source = f"confirmed crit x{attacker.weapon.crit_mult}"
    if targeted_info and attacker.weapon.dmg_type in ("piercing", "impaling"):
        tmul = targeted_info["multiplier_if_impaling"]
        if tmul > multiplier:
            multiplier = tmul
            multiplier_source = f"targeted {strike.targeted} x{tmul} (impaling)"

    strike_multiplier = getattr(hooks, "strike_multiplier", 1)
    if strike_multiplier > 1:
        multiplier += strike_multiplier - 1
        entry["strike_multiplier"] = strike_multiplier
        multiplier_source = "maneuver" if multiplier_source is None else multiplier_source + " plus maneuver"

    immune_base = bool(hooks and hooks.immune_base)
    dr_applied, dmg_total, multiplied = armor_damage(
        dmg_total, defender.dr, bool(attacker.weapon.ignores_armor), multiplier)
    final_damage = 0 if immune_base else multiplied
    extra_weapon_damage = getattr(hooks, "extra_weapon_damage", None)
    if extra_weapon_damage is not None:
        # The extra dice may be critical-only (abilities EXTRA_DICE).
        hooks.confirmed_crit = bool(confirmed_crit)
        extra = extra_weapon_damage()
        extra_dr = 0 if attacker.weapon.ignores_armor else min(extra, max(0, defender.dr - dr_applied))
        entry["extra_weapon_damage"] = {"raw": extra, "applied": 0 if immune_base else extra - extra_dr}
        final_damage += entry["extra_weapon_damage"]["applied"]
    base_packet = getattr(hooks, "base_packet", None)
    if base_packet is not None:
        entry["base_packet"] = base_packet(final_damage)
        final_damage = entry["base_packet"]["applied"]
    base_nonlethal = final_damage if getattr(hooks, "nonlethal_base", False) else 0
    if hooks and getattr(hooks, "riders", None):
        hooks.confirmed_crit = bool(confirmed_crit)
        entry["riders"] = hooks.riders()
        final_damage += sum(x["applied"] for x in entry["riders"])
    absorb = getattr(hooks, "absorb", None)
    lethal = final_damage - base_nonlethal
    defender.take_mixed_packet(absorb(lethal) if absorb and lethal else lethal, base_nonlethal)
    if getattr(hooks, "nonlethal_base", False):
        entry["nonlethal_damage"] = base_nonlethal

    entry.update({
        "dmg_rolls": dmg_rolls,
        "dmg_mod": dmg_mod,
        "mighty_blow_applied": mighty_blow,
        "raw_damage_before_dr": raw_damage_before_dr,
        "dr_applied": dr_applied,
        "damage_after_dr": dmg_total,
        "multiplier": multiplier,
        "multiplier_source": multiplier_source,
        "damage_dealt": final_damage,
        "target_hp_after": defender.hp,
    })

    # ---- Crit / location table trigger ----
    goes_to_crit_table = confirmed_crit or defender.hp <= 0 or (
        targeted_info and targeted_info.get("forces_crit_table")
    )
    if goes_to_crit_table and not getattr(hooks, "defer_injury", False) and not defender.critical_immune and not (immune_base and not final_damage):
        location, locations = draw_location(defender)
        loc_raw = locations[-1]
        sev_raw = roll_die(6)
        sev_bonus = 1 if TALENT_STRIKE_TO_INJURE in attacker.talents else 0
        sev_total = sev_raw + sev_bonus
        severity = severity_lookup(sev_total)
        entry["crit_table"] = {
            "location_rolls_d10": locations,
            "location_d10": loc_raw,
            "location": location,
            "severity_d6": sev_raw,
            "strike_to_injure_bonus": sev_bonus,
            "severity_total": sev_total,
            "severity": severity,
        }

        consequence = critical_consequence(location, sev_total, final_damage,
                                           defender.max_hp, defender.no_brain)
        entry["crit_table"]["consequence"] = consequence
        defender.apply_consequence(consequence)

    # ---- Fury (maxed base dice) ----
    widened = TALENT_BLOOD_RITE_FURY in attacker.talents
    all_maxed = bool(dmg_rolls) and all(r == die_sides for r in dmg_rolls)
    any_maxed = any(r == die_sides for r in dmg_rolls)
    fury_triggered = any_maxed if widened else all_maxed
    if fury_triggered and not immune_base and (not hooks or hooks.fury):
        fury_total, fury_rolls, _, _ = roll_dice_expr(f"1d{die_sides}")
        if getattr(hooks, "nonlethal_fury", False):
            defender.take_mixed_packet(0, fury_total)
            entry["nonlethal_damage"] = entry.get("nonlethal_damage", 0) + fury_total
        else:
            defender.take_packet(absorb(fury_total) if absorb else fury_total)
        entry["fury"] = {
            "trigger_rule": "any single die maxed (Blood-Rite Fury)" if widened
                             else "all base dice maxed",
            "bonus_roll": fury_rolls[0],
            "bonus_damage": fury_total,
            "target_hp_after_fury": defender.hp,
        }

    entry["result"] = "HIT — damage dealt"
    return entry


def morale_trigger(defender: Defender) -> Optional[str]:
    """The threshold that makes check_morale test this defender, or None.
    Strikes never change mob_count or leader_down, so this is known before
    the round (encounter.py refuses a turn with a due test)."""
    if not defender.is_mob or defender.mob_starting_count <= 0:
        return None
    casualties = defender.mob_starting_count - defender.mob_count
    ratio = casualties / defender.mob_starting_count
    if defender.leader_down:
        return "leader down"
    if ratio >= 0.75:
        return ">=75% casualties"
    if ratio >= 0.5:
        return ">=50% casualties"
    return None


def check_morale(defender: Defender) -> Optional[Dict[str, Any]]:
    """Mob morale test. SKILL.md specifies the TRIGGER conditions (thresholds,
    leader death) but not a numbered test — this implements it as a GURPS-style
    2d6-vs-7 Will check, -2 if the mob's leader is down, consistent with 'leader
    death drops the rout target sharply.' Isolated here for easy override."""
    threshold_hit = morale_trigger(defender)
    if not threshold_hit:
        return None

    roll_total, rolls = 0, []
    for _ in range(2):
        r = roll_die(6)
        rolls.append(r)
        roll_total += r
    modifier = -2 if defender.leader_down else 0
    final = roll_total + modifier
    holds = final >= 7
    if not holds:
        routed = max(1, defender.mob_count // 2)
        defender.mob_count -= routed
    return {
        "mob": defender.name,
        "trigger": threshold_hit,
        "roll": rolls,
        "modifier": modifier,
        "total": final,
        "holds": holds,
        "routed_this_test": 0 if holds else routed,
        "mob_count_after": defender.mob_count,
    }


def resolve_round(data: Dict[str, Any], *, hooks=None) -> Dict[str, Any]:
    if data.get("seed") is not None:
        with seeded(data["seed"]):
            return dict(_resolve_round(data, hooks), seed=data["seed"])
    return _resolve_round(data, hooks)


def _resolve_round(data, hooks):
    round_number = data.get("round_number", 1)
    location = data.get("location", "")
    attacker_d = data["attacker"]
    weapon = Weapon(**attacker_d.get("weapon", {}))
    strikes_override = None
    if attacker_d.get("strikes"):
        strikes_override = [Strike(**s) for s in attacker_d["strikes"]]
    attacker = Attacker(
        name=attacker_d["name"],
        bab=attacker_d.get("bab", 1),
        attack_bonus=attacker_d.get("attack_bonus", 0),
        stance=attacker_d.get("stance", "Guarded"),
        haste=attacker_d.get("haste", False),
        whirlwind=attacker_d.get("whirlwind", False),
        weapon=weapon,
        talents=attacker_d.get("talents", []),
        strikes=strikes_override,
    )
    if attacker.stance not in STANCES:
        raise ValueError(f"Unknown stance {attacker.stance!r}; valid: {list(STANCES)}")
    stance_mods = STANCES[attacker.stance]

    defenders = {}
    for t in data["targets"]:
        if t["name"] in defenders:
            raise ValueError("Duplicate target name")
        defenders[t["name"]] = Defender(**t)

    actor = Defender(**data["attacker_state"]) if data.get("attacker_state") else None
    if actor and (actor.name != attacker.name or actor.name in defenders):
        raise ValueError("attacker_state must name the actor, separate from targets")
    skipped = actor.begin_own_turn() if actor else False
    if actor and not skipped:
        actor.declare_stance(attacker.stance)
    if not defenders and not skipped:
        raise ValueError("A non-skipped turn needs a target")
    default_target = next(iter(defenders), "")
    strikes = build_strikes(attacker, default_target)

    strike_log = []
    for s in ([] if skipped else strikes):
        defender = defenders[s.target]
        # All-Out attacker forgoes active defenses this round; note is emitted once.
        selected = hooks(attacker, defender, s) if callable(hooks) else hooks
        entry = resolve_strike(attacker, defender, s, stance_mods, selected)
        strike_log.append(entry)

    if actor:
        actor.end_own_turn()
    morale_log = []
    for defender in defenders.values():
        m = check_morale(defender)
        if m:
            morale_log.append(m)

    return {
        "round_number": round_number,
        "location": location,
        "attacker_state": asdict(actor) if actor else None,
        "turn_skipped": skipped,
        "attacker_name": attacker.name,
        "attacker_stance": attacker.stance,
        "stance_note": ("NO ACTIVE DEFENSES this round (All-Out)"
                         if not skipped and not stance_mods["active_defense"] else None),
        "weapon": weapon.name,
        "strike_log": strike_log,
        "defenders": {name: asdict(d) for name, d in defenders.items()},
        "morale_log": morale_log,
    }


# ============================================================================
# PHASE 0 HEADER FORMATTING
# ============================================================================

def format_header(result: Dict[str, Any]) -> str:
    lines = []
    lines.append("═" * 60)
    lines.append(f"PHASE 0 — COMBAT ROUND {result['round_number']}"
                  + (f" — {result['location']}" if result['location'] else ""))
    lines.append("═" * 60)
    lines.append(f"{result['attacker_name']} — stance: {result['attacker_stance']}"
                  + (f"  ({result['stance_note']})" if result['stance_note'] else "")
                  + f"  — weapon: {result['weapon']}")
    lines.append("-" * 60)

    if result.get("turn_skipped"):
        lines.append("Own turn lost to a Critical.")
    for i, e in enumerate(result["strike_log"], 1):
        lines.append(f"[{i}] {e.get('label') or 'Strike'} -> {e['target']}")
        d20_line = f"    d20 {e['d20_raw']} {'+' if e['to_hit_mod']>=0 else ''}{e['to_hit_mod']} = {e['d20_total']} vs AC {e['target_ac']}"
        if e["deceptive_spend"]:
            d20_line += f"  [Deceptive Attack {e['deceptive_spend']} -> -{e['deceptive_bonus_vs_defense']} target defense]"
        if e["targeted"]:
            d20_line += f"  [Targeted: {e['targeted']}]"
        lines.append(d20_line)

        if e["threatened"] and e["hit_chassis"]:
            conf = f"    Threat range! Confirm: d20 {e['confirm_raw']} + {e.get('confirm_modifier',e['to_hit_mod'])} = {e['confirm_total']} vs AC {e['target_ac']} -> "
            conf += "CONFIRMED CRIT (undefendable)" if e["confirmed_crit"] else "not confirmed"
            lines.append(conf)

        if not e["hit_chassis"]:
            lines.append(f"    RESULT: {e['result']}")
            lines.append("")
            continue

        if e.get("defense_note"):
            lines.append(f"    {e['defense_note']}")

        if e.get("defended") or "dmg_rolls" not in e:
            lines.append(f"    RESULT: {e['result']}")
            lines.append("")
            continue

        rolls_str = "+".join(str(r) for r in e["dmg_rolls"])
        dmg_line = f"    Damage: {rolls_str}"
        if e.get("dmg_mod"):
            dmg_line += f"{'+' if e['dmg_mod']>=0 else ''}{e['dmg_mod']}"
        if e.get("mighty_blow_applied"):
            dmg_line += " [+Strike Mighty Blow]"
        dmg_line += f" = {e['raw_damage_before_dr']} raw"
        if e.get("dr_applied"):
            dmg_line += f", -{e['dr_applied']} DR = {e['damage_after_dr']}"
        if e.get("multiplier", 1) > 1:
            dmg_line += f", x{e['multiplier']} ({e['multiplier_source']}) = {e['damage_dealt']}"
        else:
            dmg_line += f" = {e['damage_dealt']}"
        lines.append(dmg_line)
        lines.append(f"    {e['target']} HP -> {e['target_hp_after']}")

        if e.get("crit_table"):
            ct = e["crit_table"]
            if "consequence" in ct:
                lines.append(ct["consequence"]["note"])
            lines.append(f"    CRIT TABLE: location d10={ct['location_d10']} ({ct['location']}), "
                          f"severity d6={ct['severity_d6']}+{ct['strike_to_injure_bonus']}"
                          f"={ct['severity_total']} -> {ct['severity']}")

        if e.get("fury"):
            fu = e["fury"]
            lines.append(f"    FURY ({fu['trigger_rule']}): +1d roll {fu['bonus_roll']} = "
                          f"+{fu['bonus_damage']} dmg, HP -> {fu['target_hp_after_fury']}")

        lines.append(f"    RESULT: {e['result']}")
        lines.append("")

    lines.append("-" * 60)
    lines.append("HP AFTER ROUND:")
    for name, d in result["defenders"].items():
        hp_line = f"  {name}: {d['hp']} HP"
        if d.get("is_mob"):
            hp_line += f"  ({d['mob_count']}/{d['mob_starting_count']} remaining)"
        lines.append(hp_line)

    if result["morale_log"]:
        lines.append("-" * 60)
        lines.append("MORALE TESTS:")
        for m in result["morale_log"]:
            roll_str = "+".join(map(str, m["roll"]))
            outcome = "HOLDS" if m["holds"] else f"ROUTS ({m['routed_this_test']} flee)"
            lines.append(f"  {m['mob']} — trigger: {m['trigger']} — "
                          f"2d6 {roll_str}{m['modifier']:+d} = {m['total']} -> {outcome}")
    lines.append("═" * 60)
    return "\n".join(lines)


# ============================================================================
# SELFTEST — three worked rounds, real dice each run (no seeding, per Chad's
# "no rerolls, raw values shown" rule — this is a demonstration of mechanism,
# not a fixed-output regression test)
# ============================================================================

def selftest():
    print("### SELFTEST 1 — Solo duel, Deceptive Attack on the finishing iterative ###\n")
    round1 = {
        "round_number": 1,
        "location": "Forgedeep training yard",
        "attacker": {
            "name": "Korgan Bloodaxe",
            "bab": 16,
            "attack_bonus": 5,
            "stance": "Guarded",
            "weapon": {"name": "Blood-Drinker", "dice": "1d10", "bonus": 8,
                       "threat_range": 19, "crit_mult": 3, "dmg_type": "slashing"},
            "talents": ["Strike Mighty Blow", "Strike to Injure"],
            "strikes": [
                {"target": "Lieutenant Vrask", "iterative_bonus": 16, "label": "Iterative @ +16"},
                {"target": "Lieutenant Vrask", "iterative_bonus": 11, "label": "Iterative @ +11"},
                {"target": "Lieutenant Vrask", "iterative_bonus": 6, "deceptive": -4,
                 "label": "Iterative @ +6, Deceptive Attack"},
            ],
        },
        "targets": [
            {"name": "Lieutenant Vrask", "ac": 22, "dr": 3, "defense_skill": "Parry",
             "defense_value": 13, "hp": 58},
        ],
    }
    print(format_header(resolve_round(round1)))

    print("\n### SELFTEST 2 — Whirlwind Attack vs a gnoll mob, multi-threat + morale ###\n")
    round2 = {
        "round_number": 4,
        "location": "The Measured House calibration engagement",
        "attacker": {
            "name": "Korgan Bloodaxe",
            "bab": 16,
            "attack_bonus": 5,
            "stance": "Aggressive",
            "whirlwind": True,
            "weapon": {"name": "Blood-Drinker", "dice": "1d10", "bonus": 8,
                       "threat_range": 19, "crit_mult": 3, "dmg_type": "slashing"},
            "talents": ["Strike Mighty Blow"],
            "strikes": [
                {"target": "Gnoll Pack (mob)", "iterative_bonus": 16, "label": "Whirlwind swing"},
            ],
        },
        "targets": [
            {"name": "Gnoll Pack (mob)", "ac": 15, "dr": 1, "defense_skill": "Dodge",
             "defense_value": 11, "hp": 13, "multi_threat_count": 0,
             "is_mob": True, "mob_count": 9, "mob_starting_count": 20, "leader_down": True},
        ],
    }
    print(format_header(resolve_round(round2)))

    print("\n### SELFTEST 3 — All-Out targeted strike (vitals, impaling) vs an armored target ###\n")
    round3 = {
        "round_number": 2,
        "location": "The Aldric False Flag Operation — dockside ambush",
        "attacker": {
            "name": "Lirien Nightwalker",
            "bab": 12,
            "attack_bonus": 4,
            "stance": "All-Out",
            "weapon": {"name": "Duskrazor rapier", "dice": "1d6", "bonus": 6,
                       "threat_range": 18, "crit_mult": 2, "dmg_type": "impaling"},
            "talents": ["Strike to Injure"],
            "strikes": [
                {"target": "Aldric Enforcer", "iterative_bonus": 12, "targeted": "vitals",
                 "label": "All-Out lunge, targeted vitals"},
                {"target": "Aldric Enforcer", "iterative_bonus": 7,
                 "label": "Iterative @ +7"},
            ],
        },
        "targets": [
            {"name": "Aldric Enforcer", "ac": 19, "dr": 4, "defense_skill": "Parry",
             "defense_value": 12, "hp": 34, "all_out": False},
        ],
    }
    print(format_header(resolve_round(round3)))


# ============================================================================
# CLI
# ============================================================================

SCHEMA_DOC = """
JSON schema (top level):
{
  "round_number": int,
  "location": str,
  "attacker": {
    "name": str, "bab": int, "attack_bonus": int,
    "stance": "Guarded"|"Aggressive"|"Defensive"|"All-Out",
    "haste": bool, "whirlwind": bool,
    "weapon": {"name": str, "dice": "NdM+K", "bonus": int, "threat_range": int,
               "crit_mult": int, "dmg_type": "slashing"|"piercing"|"bludgeoning"|"impaling",
               "ignores_armor": bool},
    "talents": [str, ...],
    "strikes": [   // omit to auto-generate from bab/haste/whirlwind
      {"target": str, "iterative_bonus": int, "deceptive": int (negative multiple of 4),
       "targeted": "vitals"|"neck"|"limb"|null, "label": str}
    ]
  },
  "targets": [
    {"name": str, "ac": int, "dr": int, "defense_skill": "Parry"|"Block"|"Dodge",
     "defense_value": int, "hp": int, "all_out": bool, "multi_threat_count": int,
     "is_mob": bool, "mob_count": int, "mob_starting_count": int, "leader_down": bool}
  ]
}
"""


def build_arg_parser():
    p = argparse.ArgumentParser(
        description="FUSED combat engine round resolver (3.5e + GURPS + WFRP).")
    p.add_argument("--json", help="Path to a JSON file describing the round.")
    p.add_argument("--json-string", help="Inline JSON describing the round.")
    p.add_argument("--json-schema", action="store_true",
                    help="Print the input JSON schema and exit.")
    p.add_argument("--selftest", action="store_true",
                    help="Run three worked example rounds and exit.")

    simple = p.add_argument_group("simple single-attacker-vs-single-target round")
    simple.add_argument("--attacker")
    simple.add_argument("--bab", type=int, default=1)
    simple.add_argument("--attack-bonus", type=int, default=0)
    simple.add_argument("--stance", default="Guarded")
    simple.add_argument("--haste", action="store_true")
    simple.add_argument("--weapon-name", default="weapon")
    simple.add_argument("--weapon-dice", default="1d8")
    simple.add_argument("--weapon-bonus", type=int, default=0)
    simple.add_argument("--threat-range", type=int, default=20)
    simple.add_argument("--crit-mult", type=int, default=2)
    simple.add_argument("--dmg-type", default="slashing")
    simple.add_argument("--talent", action="append", default=[],
                         help="Repeatable, e.g. --talent 'Strike Mighty Blow'")
    simple.add_argument("--target")
    simple.add_argument("--target-ac", type=int, default=10)
    simple.add_argument("--target-dr", type=int, default=0)
    simple.add_argument("--target-defense-skill", default="Dodge")
    simple.add_argument("--target-defense-value", type=int, default=10)
    simple.add_argument("--target-hp", type=int, default=10)
    simple.add_argument("--round-number", type=int, default=1)
    simple.add_argument("--location", default="")
    return p


def simple_args_to_round(args) -> Dict[str, Any]:
    if not args.attacker or not args.target:
        raise SystemExit("Simple mode requires --attacker and --target "
                          "(or use --json / --json-string / --selftest).")
    return {
        "round_number": args.round_number,
        "location": args.location,
        "attacker": {
            "name": args.attacker,
            "bab": args.bab,
            "attack_bonus": args.attack_bonus,
            "stance": args.stance,
            "haste": args.haste,
            "weapon": {
                "name": args.weapon_name, "dice": args.weapon_dice,
                "bonus": args.weapon_bonus, "threat_range": args.threat_range,
                "crit_mult": args.crit_mult, "dmg_type": args.dmg_type,
            },
            "talents": args.talent,
        },
        "targets": [{
            "name": args.target, "ac": args.target_ac, "dr": args.target_dr,
            "defense_skill": args.target_defense_skill,
            "defense_value": args.target_defense_value, "hp": args.target_hp,
        }],
    }


def main(argv=None):
    """Resolve one declared round as one roster turn (encounter.resolve_round).

    Runs on the Rust kernel turn by default and fails closed without a kernel
    executable; --python is the explicit rollback to the Python roster
    reference (owner ruling, 8 December 2026). --selftest still demonstrates
    this module's own resolve_round, the strike primitive's reference."""
    p = build_arg_parser()
    p.add_argument("--seed", type=int, help="Reproduce a round with a private dice stream")
    p.add_argument("--json-output", action="store_true", help="Return reusable state and event records")
    p.add_argument("--python", action="store_true",
                   help="rollback: the Python roster resolver instead of the kernel turn")
    args = p.parse_args(argv)

    if args.json_schema:
        print(SCHEMA_DOC)
        print("Optional seed and attacker_state. Carry defenders and attacker_state between turns. See COMBAT.md.")
        return

    if args.selftest:
        selftest()
        return

    if args.json:
        with open(args.json, "r", encoding="utf-8") as f:
            data = json.load(f)
    elif args.json_string:
        data = json.loads(args.json_string)
    else:
        data = simple_args_to_round(args)

    if args.seed is not None:
        data["seed"] = args.seed
    if __package__:
        from . import encounter
    else:
        import encounter
    result = encounter.resolve_round(data, python=args.python)
    print(json.dumps(result, indent=2) if args.json_output else format_header(result))


if __name__ == "__main__":
    main()
