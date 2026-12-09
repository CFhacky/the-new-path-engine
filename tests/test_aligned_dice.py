"""Extra weapon damage dice against an alignment, on both engines (owner
ruling 2026-12-09, "added before DR (3.5 RAW)"; abilities ALIGNED_DICE).

A profile's "aligned_dice" ({"alignments": [...], "value": "2d6"}: holy,
unholy, axiomatic, anarchic) and a wielder's "aligned_d6.<alignment>"
modifiers (Holy Strike) add dice only against a target whose alignment sets a
listed flag. The dice join the weapon damage: DR subtracts once, the DR the
base damage left coming off the dice, and a critical hit does not multiply
them. Each scene plays two D35E bestiary Owlbears through ``roster.step`` and
the kernel turn on one retained tape and compares logs and states.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a  # noqa: E402
import combat_log  # noqa: E402
from test_ability_scores import owlbear, rename  # noqa: E402
from test_dr_bypass import KernelBypass, strikes_with  # noqa: E402
from test_native_combat import NATIVE  # noqa: E402

HOLY = [{"alignments": ["evil"], "value": "2d6"}]


def aligned(alignment, dr=0):
    def change(card):
        card["alignment"] = alignment
        if dr:
            card["dr"] = dr
    return change


def holy_strike(card):
    rename(card)
    card["abilities"]["Holy Strike"] = {"time": "initial", "effects": [
        {"op": "mod", "stat": "aligned_d6.evil", "value": 2, "until": "encounter", "group": "hs"}]}


class Validation(unittest.TestCase):
    def test_fields(self):
        a.validate_effect({"op": "profile", "accuracy": 3, "dice": "1d6", "aligned_dice": HOLY}, {})
        a.validate_effect({"op": "mod", "stat": "aligned_d6.good", "value": 2, "until": "end"}, {})
        for bad in ([], [{"alignments": ["neutral"], "value": "2d6"}],
                    [{"alignments": ["evil"], "value": 7}], [{"alignments": [], "value": "2d6"}],
                    [{"alignments": ["evil", "evil"], "value": "2d6"}],
                    [{"alignments": ["evil"], "value": "2d6", "kind": "holy"}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.validate_effect({"op": "profile", "accuracy": 3, "dice": "1d6", "aligned_dice": bad}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "profile", "accuracy": 3, "dice": "1d6", "aligned_dice": HOLY,
                               "damage_kind": "fire"}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "aligned_d6.neutral", "value": 2, "until": "end"}, {})

    def test_entries(self):
        mods = [{"stat": "aligned_d6.evil", "value": 2}, {"stat": "aligned_d6.evil", "value": 3},
                {"stat": "aligned_d6.lawful", "value": 1}]
        self.assertEqual(a.aligned_entries({}, mods), [{"alignments": ["lawful"], "value": "1d6"},
                                                      {"alignments": ["evil"], "value": "3d6"}])
        # A holy weapon and Holy Strike do not stack.
        self.assertEqual(a.aligned_entries({"aligned_dice": HOLY}, mods[:1]), HOLY)

    def test_log_line(self):
        e = {"target": "B", "attacker": "A", "d20_raw": 10, "to_hit_mod": 5, "d20_total": 15,
             "target_ac": 12, "hit_chassis": True, "defended": False, "damage_dealt": 9,
             "target_hp_after": 20, "aligned_dice": [{"alignments": ["evil"], "value": "2d6", "raw": 7}]}
        self.assertIn("+2d6 against evil (7) before DR", combat_log.line({}, {"event": e}))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelAligned(KernelBypass):
    def test_matching_alignment_adds_dice_before_dr(self):
        seen = self.play(owlbear(change=aligned("chaotic_evil", dr=10)),
                         owlbear(change=strikes_with(aligned_dice=HOLY)))
        for e in seen:
            (rolled,) = e["aligned_dice"]
            extra = e["extra_weapon_damage"]
            self.assertEqual((rolled["alignments"], rolled["value"]), (["evil"], "2d6"))
            self.assertTrue(2 <= rolled["raw"] <= 12)
            # One DR for the whole: what the base damage did not absorb comes
            # off the dice; the dice are never multiplied.
            left = 10 - e["dr_applied"]
            self.assertEqual(extra, {"raw": rolled["raw"], "applied": rolled["raw"] - min(rolled["raw"], left)})
            self.assertEqual(e["damage_dealt"], e["damage_after_dr"] * e["multiplier"] + extra["applied"])

    def test_other_alignments_take_no_dice(self):
        for alignment in ("lawful_good", "true_neutral", None):
            seen = self.play(owlbear(change=aligned(alignment)) if alignment else owlbear(),
                             owlbear(change=strikes_with(aligned_dice=HOLY)))
            self.assertFalse(any("aligned_dice" in e or "extra_weapon_damage" in e for e in seen))

    def test_wielder_modifier(self):
        seen = self.play(owlbear(change=aligned("neutral_evil")), owlbear(change=holy_strike))
        self.assertTrue(all(e["aligned_dice"][0]["value"] == "2d6" for e in seen))

        def both(card):
            holy_strike(card)
            strikes_with(aligned_dice=HOLY)(card)
        seen = self.play(owlbear(change=aligned("neutral_evil")), owlbear(change=both))
        self.assertTrue(all(len(e["aligned_dice"]) == 1 for e in seen))

    # Inherited DR-bypass scenes are covered by test_dr_bypass.
    test_matching_property_ignores_the_dr = None
    test_other_property_meets_the_dr = None
    test_enhancement_and_card_label = None
    test_aligned_by_modifier = None
    test_armor_divisor = None


del KernelBypass

if __name__ == "__main__":
    unittest.main()
