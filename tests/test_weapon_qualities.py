"""Verify Sprint 1 weapon quality primitives in Python and Rust (parity + fight.py)."""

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


def _with_40k_stats(state: dict, target_idx: int = 1, *, ag: int = 35, t: int = 40, dr: int = 0) -> None:
    card = state["sheets"][target_idx]["card"]
    card["characteristics"] = {"ag": ag, "t": t, "s": 35}
    if dr:
        state["units"][target_idx]["mods"].append(
            {"stat": "dr", "value": dr, "group": "test.dr", "until": "encounter", "expiry": 0}
        )


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class WeaponQualityRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_proven_floors_low_damage_die_and_unbalanced_mod(self):
        sel = "hobgoblin+tr-cavalry-spear"
        state, _ = fight.build([sel], ["troll"], 1)
        mods0 = state["units"][0]["mods"]
        self.assertTrue(any(m["stat"] == "defense" and m["value"] == -1 for m in mods0))

        # Attack roll d20=18 (hit), 3d6 defense=[6,6,6], damage d10=1 -> Proven (2) floors die 1 -> 2.
        state.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 1]], cursor=0)
        plan = {"main": "Cavalry Spear"}
        ref_state, ref_log = fight.r.step(copy.deepcopy(state), plan)
        nat_state, nat_log = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual((nat_state, nat_log), (ref_state, ref_log))
        # One more than the die: the hobgoblin's Strength 13 (Monster Manual p.153).
        self.assertEqual(ref_state["units"][1]["native"]["hp"], 60)

    def test_lash_of_torment_drop_lowest_snare_and_concussive(self):
        sel = "hobgoblin+tr-lash-of-torment"
        state, _ = fight.build([sel], ["troll"], 1)
        _with_40k_stats(state, 1, ag=30, t=40, dr=0)
        # d20=18 hit; 3d6 defense=[6,6,6]; d10=2, drop_lowest d10=9 (drops 2, keeps 9, +3=12 dmg -> hp 51);
        # snare Ag test (-20 => target 10) rolls d100=85 (fail -> snared=2);
        # concussive T test (-20 => target 20) rolls d100=90 (fail -> stunned=7 rounds).
        state.update(
            order=[0, 1],
            tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 2], [10, 9], [100, 85], [100, 90]],
            cursor=0,
        )
        plan = {"main": "Lash of Torment"}
        ref_state, ref_log = fight.r.step(copy.deepcopy(state), plan)
        nat_state, nat_log = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual((nat_state, nat_log), (ref_state, ref_log))
        self.assertEqual(ref_state["units"][1]["native"]["hp"], 50)  # with Strength 13's +1
        self.assertEqual(ref_state["units"][1].get("snare"), 2)
        self.assertTrue(any(m["stat"] == "ffg_stunned" for m in ref_state["units"][1]["mods"]))

    def test_shocking_on_damage_vs_on_hit(self):
        # Only War Command Baton: shocking only if damage > 0
        ow = "hobgoblin+tr-command-baton"
        s_ow_zero, _ = fight.build([ow], ["troll"], 1)
        _with_40k_stats(s_ow_zero, 1, ag=30, t=40, dr=30)
        s_ow_zero.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 3]], cursor=0)
        ref0_state, ref0_log = fight.r.step(copy.deepcopy(s_ow_zero), {"main": "Command Baton"})
        nat0_state, nat0_log = fight.kernel_bridge.default_step(copy.deepcopy(s_ow_zero), {"main": "Command Baton"})
        self.assertEqual((nat0_state, nat0_log), (ref0_state, ref0_log))
        self.assertFalse(any(m["stat"] == "ffg_stunned" for m in ref0_state["units"][1]["mods"]))

        s_ow_hit, _ = fight.build([ow], ["troll"], 1)
        _with_40k_stats(s_ow_hit, 1, ag=30, t=40, dr=0)
        s_ow_hit.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 3], [100, 95]], cursor=0)
        ref1_state, ref1_log = fight.r.step(copy.deepcopy(s_ow_hit), {"main": "Command Baton"})
        nat1_state, nat1_log = fight.kernel_bridge.default_step(copy.deepcopy(s_ow_hit), {"main": "Command Baton"})
        self.assertEqual((nat1_state, nat1_log), (ref1_state, ref1_log))
        self.assertTrue(any(m["stat"] == "ffg_stunned" for m in ref1_state["units"][1]["mods"]))

        # Black Crusade Shock Maul: shocking on hit even if damage = 0
        bc = "hobgoblin+tr-shock-maul-from-black-crusade-core-rulebook-wh40krp-weapon"
        s_bc, _ = fight.build([bc], ["troll"], 1)
        _with_40k_stats(s_bc, 1, ag=30, t=40, dr=30)
        s_bc.update(order=[0, 1], tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 3], [100, 95]], cursor=0)
        ref_bc_state, ref_bc_log = fight.r.step(copy.deepcopy(s_bc), {"main": "Shock Maul"})
        nat_bc_state, nat_bc_log = fight.kernel_bridge.default_step(copy.deepcopy(s_bc), {"main": "Shock Maul"})
        self.assertEqual((nat_bc_state, nat_bc_log), (ref_bc_state, ref_bc_log))
        self.assertTrue(any(m["stat"] == "ffg_stunned" for m in ref_bc_state["units"][1]["mods"]))

    def test_wfrp_sword_defensive_side_rule_and_fight_cli(self):
        rep, _ = fight.sheet("hobgoblin+tr-sword-from-old-world-armoury-wfrp-gear", {})
        self.assertIn("Sword (passive)", rep["rules"])
        res = subprocess.run(
            [
                sys.executable,
                "fight.py",
                "hobgoblin+tr-cavalry-spear",
                "hobgoblin",
                "--seed",
                "0",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Cavalry Spear", res.stdout)


if __name__ == "__main__":
    unittest.main()
