"""Verify Sprint 2 conditions & frenzy primitives in Python and Rust (parity + fight.py)."""

import copy
import json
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
class Sprint2ConditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()
        os.environ.setdefault("NEW_PATH_KERNEL", str(cls.exe))

    def test_sound_constitution_raises_initial_hp_in_python_and_rust(self):
        sel = "hobgoblin+tr-sound-constitution-from-only-war-core-rulebook-wh40krp-talent"
        state, _ = fight.build([sel], ["hobgoblin"], 1)
        self.assertEqual(state["units"][0]["native"]["hp"], 11)
        self.assertEqual(state["units"][0]["native"]["max_hp"], 11)
        self.assertEqual(state["units"][0].get("con_hp"), 5)

        req = dict(
            version=1,
            scope="simulation",
            start=dict(reports=state["sheets"], actors=state["actors"], seed=1, scoped=True),
        )
        res = subprocess.run(
            [str(self.exe)],
            input=json.dumps(req) + "\n",
            text=True,
            encoding="utf8",
            capture_output=True,
            check=True,
        )
        rust_u0 = json.loads(res.stdout)["state"]["units"][0]
        self.assertEqual(rust_u0["native"]["hp"], 11)
        self.assertEqual(rust_u0["native"]["max_hp"], 11)
        self.assertEqual(rust_u0.get("con_hp"), 5)

    def test_iron_jaw_negates_stun_on_passed_toughness_test(self):
        atk = "hobgoblin+tr-shock-maul-from-black-crusade-core-rulebook-wh40krp-weapon"
        dfd = "troll+tr-iron-jaw-from-black-crusade-core-rulebook-wh40krp-talent"
        # Pass case: Shocking fails (90 > 40), Iron Jaw passes (15 <= 40) -> NOT stunned.
        s_pass, _ = fight.build([atk], [dfd], 1)
        s_pass["sheets"][1]["card"]["characteristics"] = {"t": 40, "ag": 35}
        s_pass.update(
            order=[0, 1],
            tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 4], [100, 90], [100, 15]],
            cursor=0,
        )
        ref_p, ref_p_log = fight.r.step(copy.deepcopy(s_pass), {"main": "Shock Maul"})
        nat_p, nat_p_log = fight.kernel_bridge.default_step(copy.deepcopy(s_pass), {"main": "Shock Maul"})
        self.assertEqual((nat_p, nat_p_log), (ref_p, ref_p_log))
        self.assertFalse(any(m["stat"] == "ffg_stunned" for m in ref_p["units"][1]["mods"]))

        # Fail case: Shocking fails (90 > 40), Iron Jaw fails (85 > 40) -> Stunned applied.
        s_fail, _ = fight.build([atk], [dfd], 1)
        s_fail["sheets"][1]["card"]["characteristics"] = {"t": 40, "ag": 35}
        s_fail.update(
            order=[0, 1],
            tape=[[20, 18], [6, 6], [6, 6], [6, 6], [10, 4], [100, 90], [100, 85]],
            cursor=0,
        )
        ref_f, ref_f_log = fight.r.step(copy.deepcopy(s_fail), {"main": "Shock Maul"})
        nat_f, nat_f_log = fight.kernel_bridge.default_step(copy.deepcopy(s_fail), {"main": "Shock Maul"})
        self.assertEqual((nat_f, nat_f_log), (ref_f, ref_f_log))
        self.assertTrue(any(m["stat"] == "ffg_stunned" for m in ref_f["units"][1]["mods"]))

    def test_frenzy_no_parry_and_battle_rage_restores_parry(self):
        sc = "+tr-sound-constitution-from-only-war-core-rulebook-wh40krp-talent"
        fr_only = f"hobgoblin{sc}+tr-frenzy-from-black-crusade-core-rulebook-wh40krp-talent"
        # Hobgoblin has no Dodge and loses Parry while Frenzied -> auto-hit without 3d6 defense roll!
        s1, _ = fight.build([fr_only], ["troll"], 1)
        # fight.build gives a Monster Manual sheet AC alone against a shot
        # (Dodge 0); this case is the sheet with no Dodge at all.
        s1["sheets"][0]["card"].pop("dodge", None)
        s1["units"][0]["mods"].append(
            {"stat": "frenzied_no_parry", "value": 1, "group": "tr.frenzy.no_parry", "until": "encounter", "expiry": 1}
        )
        s1.update(index=1, order=[0, 1], tape=[[20, 18], [6, 1]], cursor=0)
        ref1, log1 = fight.r.step(copy.deepcopy(s1), {"main": "Bite"})
        nat1, nlog1 = fight.kernel_bridge.default_step(copy.deepcopy(s1), {"main": "Bite"})
        self.assertEqual((nat1, nlog1), (ref1, log1))
        self.assertEqual(ref1["units"][0]["native"]["hp"], 4)

        # When defender has Dodge 7 and Parry 14, Frenzy forces Dodge (3d6=[3,3,3]=9 > 7 fails).
        s_dodge, _ = fight.build([fr_only], ["troll"], 1)
        s_dodge["sheets"][0]["card"]["dodge"] = 7
        s_dodge["sheets"][0]["card"]["defense"] = 14
        s_dodge["units"][0]["native"]["defense_value"] = 14
        s_dodge["units"][0]["mods"].append(
            {"stat": "frenzied_no_parry", "value": 1, "group": "tr.frenzy.no_parry", "until": "encounter", "expiry": 1}
        )
        s_dodge.update(index=1, order=[0, 1], tape=[[20, 15], [6, 3], [6, 3], [6, 3], [6, 1]], cursor=0)
        ref_d, log_d = fight.r.step(copy.deepcopy(s_dodge), {"main": "Bite"})
        nat_d, nlog_d = fight.kernel_bridge.default_step(copy.deepcopy(s_dodge), {"main": "Bite"})
        self.assertEqual((nat_d, nlog_d), (ref_d, log_d))
        self.assertEqual(ref_d["units"][0]["native"]["hp"], 4)

        # With Battle Rage, Parry 14 is restored (3d6=[3,3,3]=9 <= 14 -> Parried!).
        fr_br = (
            "hobgoblin+tr-frenzy-from-black-crusade-core-rulebook-wh40krp-talent"
            "+tr-battle-rage-from-black-crusade-core-rulebook-wh40krp-talent"
        )
        s2, _ = fight.build([fr_br], ["troll"], 1)
        s2["sheets"][0]["card"]["dodge"] = 7
        s2["sheets"][0]["card"]["defense"] = 14
        s2["units"][0]["native"]["defense_value"] = 14
        s2["units"][0]["mods"].append(
            {"stat": "frenzied_no_parry", "value": 1, "group": "tr.frenzy.no_parry", "until": "encounter", "expiry": 1}
        )
        s2.update(index=1, order=[0, 1], tape=[[20, 15], [6, 3], [6, 3], [6, 3]], cursor=0)
        ref2, log2 = fight.r.step(copy.deepcopy(s2), {"main": "Bite"})
        nat2, nlog2 = fight.kernel_bridge.default_step(copy.deepcopy(s2), {"main": "Bite"})
        self.assertEqual((nat2, nlog2), (ref2, log2))
        self.assertEqual(ref2["units"][0]["native"]["hp"], 6)

    def test_sound_constitution_fight_cli(self):
        res = subprocess.run(
            [
                sys.executable,
                "fight.py",
                "hobgoblin+tr-sound-constitution-from-only-war-core-rulebook-wh40krp-talent",
                "hobgoblin",
                "--seed",
                "0",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Sound Constitution", res.stdout)


if __name__ == "__main__":
    unittest.main()
