"""Verify Sprint 5 promoted combat spells, psychic powers, psionics, and creatures in Python & Rust."""

import copy
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class Sprint5SpellsAndCreaturesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_promoted_5e_spell_and_ad2e_spell_and_psionic_match_between_python_and_rust(self):
        # 5e spell: Abyssal Grasp (Fort save vs DC 12, 1d6 negative)
        s_ag, _ = fight.build(["hobgoblin+tr-abyssal-grasp"], ["hobgoblin"], 1)
        s_ag.update(order=[0, 1], tape=[[20, 3], [6, 4]], cursor=0)
        ref_ag, log_ag = fight.r.step(copy.deepcopy(s_ag), {"main": "Abyssal Grasp"})
        nat_ag, nlog_ag = fight.kernel_bridge.default_step(copy.deepcopy(s_ag), {"main": "Abyssal Grasp"})
        self.assertEqual((nat_ag, nlog_ag), (ref_ag, log_ag))
        self.assertEqual(ref_ag["units"][1]["native"]["hp"], 2)

        # AD&D 2e High Magic spell: Sprites (Ref save vs DC 15 half, 8d4 force)
        s_sp, _ = fight.build(["hobgoblin+tr-sprites"], ["troll"], 1)
        s_sp.update(order=[0, 1], tape=[[20, 18]] + [[4, 2]] * 8, cursor=0)
        ref_sp, log_sp = fight.r.step(copy.deepcopy(s_sp), {"main": "Sprites"})
        nat_sp, nlog_sp = fight.kernel_bridge.default_step(copy.deepcopy(s_sp), {"main": "Sprites"})
        self.assertEqual((nat_sp, nlog_sp), (ref_sp, log_sp))
        # Saved for half of 16 -> 8 dmg on Troll (63 - 8 = 55)
        self.assertEqual(ref_sp["units"][1]["native"]["hp"], 55)

        # AD&D 2e Psionic: Detonate (PSP cost 18, Ref half, 1d10+4 fire) & Energy Containment (+10 resist.fire)
        s_ps, _ = fight.build(["hobgoblin+tr-detonate"], ["hobgoblin+tr-energy-containment"], 1)
        s_ps.update(index=1, order=[0, 1], tape=[], cursor=0)
        s_ps1, _ = fight.r.step(copy.deepcopy(s_ps), {"main": "Energy Containment"})
        nat_ps1, _ = fight.kernel_bridge.default_step(copy.deepcopy(s_ps), {"main": "Energy Containment"})
        self.assertEqual(nat_ps1, s_ps1)

        s_ps1.update(index=0, order=[0, 1], tape=[[20, 2], [10, 7]], cursor=0)
        ref_ps2, log_ps2 = fight.r.step(copy.deepcopy(s_ps1), {"main": "Detonate"})
        nat_ps2, nlog_ps2 = fight.kernel_bridge.default_step(copy.deepcopy(s_ps1), {"main": "Detonate"})
        self.assertEqual((nat_ps2, nlog_ps2), (ref_ps2, log_ps2))
        # 1d10(7)+4 = 11 fire vs 10 resist.fire -> 1 dmg (6 - 1 = 5 HP), spent 18 psp (40 - 18 = 22)
        self.assertEqual(ref_ps2["units"][1]["native"]["hp"], 5)
        self.assertEqual(ref_ps2["units"][0]["left"]["psp"], 22)

    def test_promoted_40k_psychic_power_and_adversary_weapon_match_python_and_rust(self):
        # DH 40K psychic power: Incinerate (power_roll 1d10+4 >= 19 -> skipped cleanly on roll 5, manifests on 15? Check!)
        # Wait: 1d10+4 <= 14 vs Threshold 19, let's verify power_roll matches Python & Rust on manifested threshold:
        # Check Mind Blast / Open Wounds or set threshold via Incinerate fail vs Open Wounds (Threshold 9 -> 1d10=7+4=11 >= 9!)
        s_ow, _ = fight.build(["hobgoblin+tr-open-wounds"], ["troll"], 1)
        s_ow.update(order=[0, 1], tape=[[10, 7], [5, 4]], cursor=0)
        ref_ow, log_ow = fight.r.step(copy.deepcopy(s_ow), {"main": "Open Wounds"})
        nat_ow, nlog_ow = fight.kernel_bridge.default_step(copy.deepcopy(s_ow), {"main": "Open Wounds"})
        self.assertEqual((nat_ow, nlog_ow), (ref_ow, log_ow))
        self.assertEqual(ref_ow["units"][1]["native"]["hp"], 59)

        # Upgraded 40K adversary: Heavy Gun Drone with real Twin-linked Burst Cannon + AP 5 armour
        s_gd, _ = fight.build(["heavy-gun-drone-tr"], ["troll"], 1)
        s_gd.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 4], [10, 5]], cursor=0)
        ref_gd, log_gd = fight.r.step(copy.deepcopy(s_gd), {"main": "Twin-linked Burst Cannon"})
        nat_gd, nlog_gd = fight.kernel_bridge.default_step(copy.deepcopy(s_gd), {"main": "Twin-linked Burst Cannon"})
        self.assertEqual((nat_gd, nlog_gd), (ref_gd, log_gd))
        # 2d10(4+5)+2 = 11 dmg -> Troll hp 63 - 11 = 52
        self.assertEqual(ref_gd["units"][1]["native"]["hp"], 52)

    def test_5e_spell_cli_fight(self):
        res = subprocess.run(
            [sys.executable, "fight.py", "hobgoblin+tr-abyssal-grasp", "hobgoblin", "--seed", "0"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Abyssal Grasp", res.stdout)


if __name__ == "__main__":
    unittest.main()
