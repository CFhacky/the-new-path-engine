"""40K CRITICAL DAMAGE (abilities.Turn.forty_k_critical): owner ruling
2026-12-19, a 40K creature fights on past 0 Wounds until a Critical Effect
(DEATHWATCH core pp. 250-256) kills it."""

import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

FIELDS = {"dies", "test", "stunned", "fatigue", "prone", "drop_weapon", "arm_useless",
          "leg_useless", "speed_half", "blinded", "bleeding", "catch_fire",
          "characteristic_damage", "characteristic_halved", "characteristic_mod",
          "test_penalty", "half_actions", "death_chance", "wound_chance", "unarmoured",
          "armoured", "armour_loss", "knockback", "fatigue_per_metre", "summary", "source"}
PAIRS = (("genestealer-40k", "space-marine-40k"), ("space-marine-40k", "genestealer-40k"))


def run(args):
    import fight
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fight.main(args)
    return out.getvalue()


def body(text):
    """The fight itself, without the line naming the engine."""
    return [line for line in text.splitlines() if " vs " not in line or "Round" in line]


class Table(unittest.TestCase):
    def test_every_type_location_and_level(self):
        table = abilities.critical_table()
        self.assertEqual(set(table), set(abilities.CRITICAL_TYPES))
        for kind, locations in table.items():
            self.assertEqual(set(locations), {"arm", "body", "head", "leg"})
            for location, rows in locations.items():
                with self.subTest(kind=kind, location=location):
                    self.assertEqual(len(rows), 10)
                    # Critical Damage 10 kills on every table, so HP 0 (past
                    # level 10) is death as before.
                    self.assertTrue(rows[9].get("dies"))
                    for row in rows:
                        self.assertLessEqual(set(row), FIELDS)
                        self.assertTrue(row["summary"])

    def test_damage_type_validation(self):
        with self.assertRaises(ValueError):
            abilities.validate_effect(dict(op="profile", accuracy=1, dice="1d6",
                                           damage_type="blunt"), {})
        abilities.validate_effect(dict(op="profile", accuracy=1, dice="1d6",
                                       damage_type="rending"), {})


class Fights(unittest.TestCase):
    def test_creatures_fight_on_past_their_wounds(self):
        seen = 0
        for a, b in PAIRS:
            for seed in range(1, 16):
                text = run(["--python", a, b, "--seed", str(seed)])
                lines = text.splitlines()
                hits = [n for n, line in enumerate(lines) if "takes Critical Damage" in line]
                if not hits:
                    continue
                seen += 1
                victim = lines[hits[0]].split(": ", 1)[1].split(" takes Critical Damage")[0]
                # A creature in Critical Damage that survives the hit acts again.
                later = lines[hits[0] + 1:]
                if not any("dies of Critical Damage" in line or "HP)" in line and "-" in line
                           for line in later[:3]):
                    self.assertTrue(any(line.split(": ", 1)[0].endswith(victim) for line in later)
                                    or "Winner" in text, (a, b, seed))
        self.assertGreater(seen, 3)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """The same fights, line for line, on the Python reference and the kernel."""

    @classmethod
    def setUpClass(cls):
        kernel()

    def test_logs_match(self):
        for a, b in PAIRS:
            for seed in range(1, 9):
                with self.subTest(a=a, b=b, seed=seed):
                    self.assertEqual(body(run(["--python", a, b, "--seed", str(seed)])),
                                     body(run([a, b, "--seed", str(seed)])))


if __name__ == "__main__":
    unittest.main()
