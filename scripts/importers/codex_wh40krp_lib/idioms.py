"""Converter-level idiom table: 40K Roleplay statistics to hybrid-engine values.

LABELLED FIXTURE AWAITING OWNER RULING (migration/CODEX_wh40krp.md). No
approved 40K Roleplay to hybrid conversion exists in the repository. The owner's
own exchange rates (system-translator skill, source-protocols.md and
exchange-rates.md, "Warhammer Fantasy / 40K") fix two anchors that are used
as written:

* Wounds x 4-6 = 3.5 HP. The midpoint, 5, is used.
* WS is the melee attack bonus, BS the ranged attack bonus; T, Ag and WP feed
  Fortitude, Reflex and Will through the 3.5 save structure.

Everything else below is a converter idiom chosen so that 40K-against-40K
fights keep the source's probabilities and lethality, and is a single
constant the owner can change.
"""

HP_PER_WOUND = 5
# 40K damage and soak are on the Wounds scale. With HP = 5 x Wounds and soak
# kept on its own scale (DR = AP + TB, the 40K rule), doubling damage dice and
# bonus gives the smallest error in hits-to-kill over a calibration grid of
# core weapons (lasgun, autogun, bolter, plasma, chainsword, heavy bolter,
# power sword) against core targets (guardsman, cultist, ganger, carapace
# veteran, Space Marine, ork): mean |log ratio| 0.48 against 0.94 undoubled.
DAMAGE_SCALE = 2
# 40K hit chance does not depend on the target, so every 40K creature has one
# armour class; a Standard Attack (+10) at characteristic C then hits AC 15
# with the source's chance C+10 per cent: d20 + (C//5 - 4) >= 15.
AC = 15
STANDARD_ATTACK = 10
# An unmodified (Challenging +0) test at characteristic C, as a d20 save
# against DC 15: d20 + (C//5 - 6) >= 15 succeeds C per cent of the time.
REFERENCE_DC = 15
FEET_PER_METRE = 3.28
# A d100 modifier of +10 is +2 on a d20 and +1 on the 3d6 defense roll.
D20_PER_10 = 2
DEFENSE_PER_10 = 1

# P(3d6 <= n) in per cent, for the hybrid defense roll.
_3D6 = {3: 0.5, 4: 1.9, 5: 4.6, 6: 9.3, 7: 16.2, 8: 25.9, 9: 37.5, 10: 50.0,
        11: 62.5, 12: 74.1, 13: 83.8, 14: 90.7, 15: 95.4, 16: 98.1, 17: 99.5}


def _tables():
    """scripts/translator_scores.py: the translator skill's tables."""
    import importlib
    import sys
    from pathlib import Path
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)
    return importlib.import_module("translator_scores")


def attack(characteristic):
    """The 3.5e attack total for a WS or BS value, by the translator's
    tables (translator_scores.percentile_attack)."""
    return _tables().percentile_attack(characteristic)


def save(characteristic):
    return characteristic // 5 - (21 - REFERENCE_DC)


def test_modifier(percent):
    """A d100 test modifier as a d20 modifier (+10 -> +2)."""
    return int(percent) * D20_PER_10 // 10


def defense(chance):
    """The 3d6 defense number whose success chance is closest to a d100
    reaction test at ``chance`` per cent; 0 (no active defense) below 3d6's 3."""
    if chance < 1:
        return 0
    return min(_3D6, key=lambda n: (abs(_3D6[n] - chance), n))


def hp(wounds):
    return HP_PER_WOUND * wounds


def damage(dice, faces, bonus):
    """(dice string, bonus) for a 40K damage roll."""
    return f"{DAMAGE_SCALE * dice}d{faces}", DAMAGE_SCALE * bonus


def feet(metres):
    return max(5, int(round(metres * FEET_PER_METRE)))


def speed(full_move_metres):
    """Hybrid speed (one move action) from the 40K Full Move, to 5 ft."""
    return max(5, int(round(full_move_metres * FEET_PER_METRE / 5)) * 5)
