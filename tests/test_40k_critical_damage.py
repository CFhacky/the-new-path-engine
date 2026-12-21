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
          "armoured", "armour_loss", "knockback", "fatigue_per_metre", "gore", "summary", "source"}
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


class ReactionTalents(unittest.TestCase):
    """Owner ruling 2026-12-19 (a): Furious Assault is a free extra melee
    attack after a hit, Counter Attack one after a Parry, each once a round."""

    def lines(self, a, b, seed):
        return run(["--python", a, b, "--seed", str(seed)]).splitlines()

    def test_furious_assault_once_a_round(self):
        seen = 0
        for seed in range(1, 6):
            rounds = [l.split(",")[0] for l in self.lines("ork-boy-40k", "space-marine-40k", seed)
                      if "uses Furious Assault (after a hit" in l]
            self.assertEqual(len(rounds), len(set(rounds)))
            seen += len(rounds)
        self.assertGreater(seen, 0)

    def test_counter_attack_after_parry(self):
        seen = 0
        for seed in range(1, 9):
            lines = self.lines("necron-lord-40k", "ork-boy-40k", seed)
            for k, l in enumerate(lines):
                if "uses Counter Attack (after a Parry" in l:
                    parry = next(x for x in reversed(lines[:k]) if " → " in x)
                    self.assertIn("Parry", parry)
                    self.assertIn("defended", parry)
                    seen += 1
        self.assertGreater(seen, 0)


class VehicleChart(unittest.TestCase):
    """DEATHWATCH Rites of Battle p. 170, Table 4-2."""

    def test_chart_rows(self):
        rows = abilities.vehicle_critical_table()
        self.assertEqual([r["result"] for r in rows], list(range(1, 11)))
        names = [r["name"] for r in rows]
        self.assertEqual(names, ["Jarring Blow"] * 2 + ["Staggered", "Weapon Destroyed", "Drive Damaged",
                                 "Penetrating Hit", "Fire"] + ["Destroyed"] * 2 + ["Explodes"])
        self.assertTrue(all(rows[k].get("dies") for k in (7, 8, 9)))

    def test_vehicles_take_the_chart(self):
        seen = 0
        for seed in range(1, 26):
            lines = run(["--python", "predator-tank-40k", "land-raider-40k", "--seed", str(seed)]).splitlines()
            hits = [l for l in lines if "takes Critical Damage" in l]
            for l in hits:
                self.assertIn(", hull)", l)
            seen += len(hits)
        self.assertGreater(seen, 0)

    def test_blood_for_the_blood_god(self):
        # Gore and blood (Black Crusade core 52041-52044, Dark Heresy: Creatures
        # Anathema 7891-7894): no Blood Loss, no blood in the eyes; a split
        # kneecap still fells it. Physical damage (Rogue Trader: The Koronus
        # Bestiary 12965-12968): no Blood Loss, no falling down from damage.
        import copy
        import os
        import fight
        import kernel_bridge as bridge
        import roster as r
        cases = (("flesh-hound-40k", 21, 14, "Blood Loss", None),
                 ("flesh-hound-40k", 40, 64, "blood in the eyes", None),
                 ("flesh-hound-40k", 40, 53, None, "knocked_prone"),
                 ("flesh-hound-of-khorne-40k", 40, 102, "being knocked down", None))
        for name, hp, seed, ignored, applied in cases:
            state, _ = fight.build(["space-marine-40k"], [name], seed)
            state["units"][1]["native"]["hp"] = hp
            state.update(order=[0, 1])
            ref = r.step(copy.deepcopy(state), {"main": "Astartes Combat Knife"})
            events = ref[1]["events"]
            self.assertTrue(any("critical_effect" in e for e in events), name)
            self.assertFalse([e for e in events if e.get("blood_loss") and e.get("actor") == 1])
            if ignored:
                self.assertIn(ignored, [e.get("khorne_ignores") for e in events], (name, seed))
            if applied:
                self.assertTrue([e for e in events if e.get(applied) and e.get("actor") == 1], (name, seed))
            if ignored == "being knocked down":
                self.assertFalse([e for e in events if e.get("knocked_prone") and e.get("actor") == 1])
            if NATIVE:
                os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
                self.assertEqual(bridge.default_step(copy.deepcopy(state), {"main": "Astartes Combat Knife"}), ref)
