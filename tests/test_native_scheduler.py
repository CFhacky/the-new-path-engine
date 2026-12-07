import copy, os, random, shutil, subprocess, unittest
from pathlib import Path
from scripts import initiative as py, kernel_bridge as bridge

root = Path(__file__).resolve().parents[1] / "native"


@unittest.skipUnless(shutil.which("cargo"), "optional Rust toolchain absent")
class Scheduler(unittest.TestCase):
    def test_transitions(self):
        subprocess.run(["cargo", "build", "--locked"], cwd=root, check=True)
        exe = (
            root
            / "target/debug"
            / ("new-path-kernel.exe" if os.name == "nt" else "new-path-kernel")
        )
        from itertools import product
        from scripts.fused_round import critical_consequence as critical

        cases = list(
            product(
                ["Head", "Neck", "Torso", "Arm/Weapon Hand", "Leg"],
                [4, 5, 6, 7],
                [4, 5, 6],
                [10, 11],
                [False, True],
            )
        )
        expected = [critical(*x) for x in cases]
        with bridge.native(exe):
            self.assertEqual(expected, [critical(*x) for x in cases])
        rng = random.Random(18)
        a = py.start(["Arik", "Aspect", "Retsu"])
        b = copy.deepcopy(a)

        def step(op, *args):
            self.assertEqual(getattr(py, op)(a, *args), getattr(bridge, op)(b, *args))
            self.assertEqual(a, b)

        with self.assertRaises(ValueError), bridge.native(exe, "live"):
            pass
        for _ in range(2):
            with bridge.native(exe, "replay"):
                from test_rule_sources import check_tape

                check_tape(self)
                for _ in range(100):
                    step("begin")
                    with self.assertRaises(ValueError):
                        bridge.interrupt(b, "Arik", "wrong")
                    self.assertEqual(a, b)
                    for actor in list(a["ready"]):
                        if rng.randrange(2):
                            step("interrupt", actor, "signal")
                    step("finish", rng.choice([None, "signal"]))
