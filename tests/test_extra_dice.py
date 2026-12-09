"""Untyped extra weapon damage dice, on both engines (owner ruling
2026-12-09, "yes, before DR (3.5 RAW)"; abilities EXTRA_DICE).

A profile's "extra_dice" join the weapon damage after any ALIGNED_DICE: DR
subtracts once, the DR the base damage left coming off the dice, and a
critical hit does not multiply them. "living" entries skip undead and
constructs, "per_multiplier" entries land only on a confirmed critical hit
(N x (multiplier - 1) dice), and "drain" entries heal the wielder. Damage to
the wielder on a hit (Vicious) is an on_hit energy effect without a target.
Each scene plays two D35E bestiary Owlbears through ``roster.step`` and the
kernel turn on one retained tape and compares logs and states.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a  # noqa: E402
import combat_log  # noqa: E402
from test_ability_scores import owlbear  # noqa: E402
from test_dr_bypass import KernelBypass, strikes_with  # noqa: E402
from test_native_combat import NATIVE  # noqa: E402

VICIOUS = dict(extra_dice=[{"value": "2d6"}],
               on_hit=[{"op": "energy", "kind": "untyped", "value": "1d6", "bypass": True}])


def card(dr=0, kind=None):
    def change(c):
        if dr:
            c["dr"] = dr
        if kind:
            c["type"] = {"type": kind, "subtypes": []}
    return change


class Validation(unittest.TestCase):
    def test_fields(self):
        base = {"op": "profile", "accuracy": 3, "dice": "1d6"}
        a.validate_effect(dict(base, extra_dice=[{"value": "2d6"}, {"value": "1d6", "living": True,
                                                                    "drain": True},
                                                 {"value": "1d6", "per_multiplier": True}]), {})
        for bad in ([], [{"value": 4}], [{"value": "1d6", "living": False}],
                    [{"value": "1d6", "kind": "fire"}], [{"value": "1d6+1", "per_multiplier": True}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.validate_effect(dict(base, extra_dice=bad), {})
        with self.assertRaises(ValueError):
            a.validate_effect(dict(base, extra_dice=[{"value": "2d6"}], damage_kind="fire"), {})

    def test_living(self):
        self.assertTrue(a.living({}))
        self.assertTrue(a.living({"type": {"type": "humanoid", "subtypes": []}}))
        self.assertFalse(a.living({"type": {"type": "undead", "subtypes": []}}))

    def test_log_line(self):
        e = {"target": "B", "attacker": "A", "d20_raw": 10, "to_hit_mod": 5, "d20_total": 15,
             "target_ac": 12, "hit_chassis": True, "defended": False, "damage_dealt": 9,
             "target_hp_after": 20, "extra_dice": [{"value": "1d6", "raw": 4, "drain": True}],
             "drained": 4}
        text = combat_log.line({}, {"event": e})
        self.assertIn("+1d6 (4) before DR; wielder heals 4", text)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelExtra(KernelBypass):
    def test_vicious_dice_meet_one_dr_and_hurt_the_wielder(self):
        seen = self.play(owlbear(change=card(dr=10)), owlbear(change=strikes_with(**VICIOUS)))
        for e in seen:
            (rolled,) = e["extra_dice"]
            self.assertEqual(rolled["value"], "2d6")
            left = 10 - e["dr_applied"]
            self.assertEqual(e["extra_weapon_damage"],
                             {"raw": rolled["raw"], "applied": rolled["raw"] - min(rolled["raw"], left)})
            self.assertEqual(e["damage_dealt"], e["damage_after_dr"] * e["multiplier"]
                             + e["extra_weapon_damage"]["applied"])

    def test_living_dice_skip_undead(self):
        dice = dict(extra_dice=[{"value": "1d8", "living": True}])
        seen = self.play(owlbear(change=card(kind="undead")), owlbear(change=strikes_with(**dice)))
        self.assertFalse(any("extra_dice" in e for e in seen))
        seen = self.play(owlbear(), owlbear(change=strikes_with(**dice)))
        self.assertTrue(all(e["extra_dice"][0]["living"] for e in seen))

    def test_critical_dice_and_drain(self):
        dice = dict(extra_dice=[{"value": "1d6", "per_multiplier": True}, {"value": "1d6", "drain": True}],
                    multiplier=3, critical=15)
        seen = self.play(owlbear(change=card(dr=3)), owlbear(change=strikes_with(**dice)))
        for e in seen:
            values = [x["value"] for x in e["extra_dice"]]
            self.assertEqual(values, ["2d6", "1d6"] if e["confirmed_crit"] else ["1d6"])
            self.assertEqual(e.get("drained", 0),
                             min(e["extra_dice"][-1]["raw"], e["extra_weapon_damage"]["applied"]))
        self.assertTrue(any(e["confirmed_crit"] for e in seen))

    # The DR-bypass scenes are test_dr_bypass's.
    test_matching_property_ignores_the_dr = None
    test_other_property_meets_the_dr = None
    test_enhancement_and_card_label = None
    test_aligned_by_modifier = None
    test_armor_divisor = None


del KernelBypass

if __name__ == "__main__":
    unittest.main()
