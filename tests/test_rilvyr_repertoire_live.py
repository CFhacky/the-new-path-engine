"""One legal and one rejected live use per entry of Rilvyr's compiled repertoire.

Every case starts from ``pit.prepare``, which compiles Rilvyr from his sheet,
acquisition ledger and preparation through the shared importer. A rejected
attempt must name its reason and leave the actor's resources, spent list,
modifiers and the open window unchanged. Coverage that already exists on the
same compiled card is listed in ``migration/RILVYR_REPERTOIRE.md``.
"""

import copy
from contextlib import contextmanager
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters")]
import pit, roster as r  # noqa: E402

RILVYR, ARIK = 1, 0
CARDS = {}


def cards(school):
    if school not in CARDS:
        CARDS[school] = pit.prepare("measured", school)
    return CARDS[school]


def turn(school, actor, seed=1, gap=5):
    c = cards(school)
    s = r.start(c, pit.actors(c, gap), seed, True)
    s.update(order=[actor, 1 - actor], adaptive=True, trace_choices=True)
    t = r.Turn(s)
    t.bind(actor, 1 - actor)
    t.swift = True
    t.moved = False
    return t


@contextmanager
def dice(t):
    """Draw from the turn's seeded stream, as roster.step does, not live dice."""
    with pit.a.f.using_dice(t.die), pit.a.skill_check.using_dice(t.die):
        yield


def snapshot(t):
    return copy.deepcopy((t.u[RILVYR], t.window, t.d[RILVYR].hp, t.d[ARIK].hp))


class Entries(unittest.TestCase):
    def assertRejected(self, t, window, name, reason):
        before = snapshot(t)
        t.rejection = None
        self.assertFalse(t.eligible(RILVYR, name))
        self.assertEqual(t.rejection, reason)
        with self.assertRaisesRegex(ValueError, f"illegal {window} action {name} \\({reason}\\)"):
            t.fire(RILVYR, window, name)
        self.assertEqual(snapshot(t), before)
        self.assertNotIn(dict(actor=RILVYR, ability=name, time=window, cost={}), t.events[-1:])

    def strike(self, school, name):
        """Fire a strike on Rilvyr's turn until one lands; return event and damage roll."""
        for seed in range(1, 60):
            t = turn(school, RILVYR, seed)
            rolls = []
            real = pit.a.f.roll_dice_expr

            def spy(expr, *args, **kwargs):
                out = real(expr, *args, **kwargs)
                rolls.append((expr, out))
                return out

            with patch.object(pit.a.f, "roll_dice_expr", side_effect=spy), dice(t):
                self.assertTrue(t.fire(RILVYR, "main", name))
            hit = next(
                (e for e in t.events if e.get("attacker") == "Rilvyr" and "raw_damage_before_dr" in e),
                None,
            )
            if hit:
                return t, hit, rolls
        self.fail("no landed strike in 59 seeds")

    # Wall of Blades: immediate counter against an attack that would hit.
    def test_wall_of_blades(self):
        t = turn("P-WFGS", ARIK)
        reactions = t.u[RILVYR]["reactions"]
        t.window = dict(would_hit=True, ac=10, melee_contact=True)
        self.assertTrue(t.fire(RILVYR, "before", "Wall of Blades"))
        self.assertTrue(31 <= t.window["ac"] <= 50)
        self.assertEqual(t.u[RILVYR]["reactions"], reactions - 1)
        self.assertIn("Wall of Blades", t.u[RILVYR]["spent"])
        # Spent until recovered.
        t.window = dict(would_hit=True, ac=10, melee_contact=True)
        t.u[RILVYR]["reactions"] = reactions
        self.assertRejected(t, "before", "Wall of Blades", "spent or cooling down")
        for window, reason in (
            (dict(ac=10, melee_contact=True), "no incoming hit"),
            (dict(would_hit=True, ac=10, loses_dodge=True), "Dexterity to AC denied"),
        ):
            t = turn("P-WFGS", ARIK)
            t.window = window
            self.assertRejected(t, "before", "Wall of Blades", reason)
        t = turn("P-WFGS", ARIK)
        t.window = dict(would_hit=True, ac=10)
        t.u[RILVYR]["reactions"] = 0
        self.assertRejected(t, "before", "Wall of Blades", "no reactions")

    # Iron Heart Focus: reroll a failed save, keeping the second result.
    def test_iron_heart_focus(self):
        t = turn("P-WFGS", ARIK)
        reactions = t.u[RILVYR]["reactions"]
        with patch.object(pit.a.f, "roll_d20", side_effect=[1, 20]):
            self.assertTrue(t.save(RILVYR, "fort", 30))
        self.assertIn("Iron Heart Focus", t.u[RILVYR]["spent"])
        self.assertEqual(t.u[RILVYR]["reactions"], reactions - 1)
        saves = [e for e in t.events if e.get("save") == "fort"]
        self.assertEqual([e["roll"] for e in saves], [1, 20])
        # A second failure gets no reroll once Focus is spent.
        with patch.object(pit.a.f, "roll_d20", side_effect=[1]):
            self.assertFalse(t.save(RILVYR, "fort", 30))
        t.window = {}
        self.assertRejected(t, "save", "Iron Heart Focus", "spent or cooling down")
        t = turn("P-WFGS", ARIK)
        t.window = {}
        t.u[RILVYR]["reactions"] = 0
        self.assertRejected(t, "save", "Iron Heart Focus", "no reactions")

    # Moment of Perfect Mind: Concentration +31 replaces a Will save only.
    def test_moment_of_perfect_mind(self):
        t = turn("P-WGSM", ARIK)
        reactions = t.u[RILVYR]["reactions"]
        with patch.object(pit.a.f, "roll_d20", side_effect=[5]):
            self.assertTrue(t.save(RILVYR, "will", 36))
        event = next(e for e in t.events if "substitute" in e)
        self.assertEqual((event["substitute"], event["roll"], event["bonus"]), ("will", 5, 31))
        self.assertIn("Moment of Perfect Mind", t.u[RILVYR]["spent"])
        self.assertEqual(t.u[RILVYR]["reactions"], reactions - 1)
        t = turn("P-WGSM", ARIK)
        t.window = dict(save_type="fort")
        self.assertRejected(t, "pre_save", "Moment of Perfect Mind", "not Will")
        with patch.object(pit.a.f, "roll_d20", side_effect=[5]):
            t.save(RILVYR, "fort", 10)
        self.assertNotIn("Moment of Perfect Mind", t.u[RILVYR]["spent"])

    # Insightful Strike: Concentration check replaces weapon damage, once per readying.
    def test_insightful_strike(self):
        t, hit, rolls = self.strike("D-QMIS", "Insightful Strike")
        face = sum(next(out for expr, out in rolls if expr == "1d20")[1])
        self.assertEqual(hit["raw_damage_before_dr"], face + 31)
        self.assertNotIn("riders", hit)  # Punishing adds nothing to the replaced damage.
        self.assertIn("Insightful Strike", t.u[RILVYR]["spent"])
        # Rejection on a fresh turn, independent of the strike's aftermath.
        t = turn("D-QMIS", RILVYR)
        t.u[RILVYR]["spent"].append("Insightful Strike")
        self.assertRejected(t, "main", "Insightful Strike", "spent or cooling down")
        t = turn("D-QMIS", RILVYR)
        t.lock = True
        self.assertRejected(t, "main", "Insightful Strike", "recovery lock")

    def test_insightful_critical_applies_once(self):
        """Owner ruling 2026-12-07: a confirmed critical on substituted damage
        still skips the defense, but the packet applies once."""
        for seed in range(1, 2000):
            t = turn("D-QMIS", RILVYR, seed)
            with dice(t):
                t.fire(RILVYR, "main", "Insightful Strike")
            crit = next((e for e in t.events if e.get("attacker") == "Rilvyr"
                         and str(e.get("multiplier_source", "")).startswith("confirmed crit")), None)
            if crit:
                self.assertEqual(crit["multiplier_source"], "confirmed crit x1")
                self.assertEqual(crit["multiplier"], 1)
                return
        self.fail("no confirmed critical in 1999 seeds")

    def test_greater_insightful_strike(self):
        t, hit, rolls = self.strike("P-WFGS", "Greater Insightful Strike")
        face = sum(next(out for expr, out in rolls if expr == "1d20")[1])
        self.assertEqual(hit["raw_damage_before_dr"], 2 * (face + 31))
        self.assertIn("Greater Insightful Strike", t.u[RILVYR]["spent"])
        # Rejection on a fresh turn, independent of the strike's aftermath.
        t = turn("P-WFGS", RILVYR)
        t.u[RILVYR]["spent"].append("Greater Insightful Strike")
        self.assertRejected(t, "main", "Greater Insightful Strike", "spent or cooling down")
        t = turn("P-WFGS", RILVYR)
        t.lock = True
        self.assertRejected(t, "main", "Greater Insightful Strike", "recovery lock")

    # Pearl of Black Doubt: free +2 AC per adjacent melee miss, stacking until next turn.
    def test_pearl_of_black_doubt(self):
        t = turn("P-WFGS", ARIK)
        reactions = t.u[RILVYR]["reactions"]
        ac = t.mod(RILVYR, "ac")
        for step in (1, 2):
            t.window = dict(melee_contact=True)
            self.assertTrue(t.fire(RILVYR, "miss", "Pearl of Black Doubt"))
            self.assertEqual(t.mod(RILVYR, "ac"), ac + 2 * step)
        self.assertEqual(t.u[RILVYR]["reactions"], reactions)
        self.assertNotIn("Pearl of Black Doubt", t.u[RILVYR]["spent"])
        t = turn("P-WFGS", ARIK)
        t.window = {}
        self.assertRejected(t, "miss", "Pearl of Black Doubt", "no eligible melee attack")
        t = turn("D-WFGI", ARIK)
        t.window = dict(melee_contact=True)
        self.assertRejected(t, "miss", "Pearl of Black Doubt", "effect already active")

    # Punishing Stance: -2 AC from the start and +1d6 physical on ordinary melee.
    def test_punishing_stance(self):
        guard, press = turn("P-WFGS", RILVYR), turn("D-WFGI", RILVYR)
        self.assertEqual(press.mod(RILVYR, "ac"), guard.mod(RILVYR, "ac") - 2)
        groups = [m["group"] for m in press.u[RILVYR]["mods"]]
        self.assertEqual(groups.count("punishing"), 1)
        for t, rider in ((press, True), (guard, False)):
            for seed in range(1, 60):
                t = turn("D-WFGI" if rider else "P-WFGS", RILVYR, seed)
                with dice(t):
                    t.fire(RILVYR, "main", "Ordinary")
                hits = [e for e in t.events if e.get("attacker") == "Rilvyr" and "raw_damage_before_dr" in e]
                if hits:
                    break
            riders = [p for e in hits for p in e.get("riders", [])]
            self.assertEqual(bool(riders), rider)
            for p in riders:
                self.assertEqual(p["kind"], "physical")
                self.assertTrue(1 <= p["raw"] <= 6)
        t = turn("D-WFGI", RILVYR)
        self.assertRejected(t, "swift", "Enter Punishing", "effect already active")


if __name__ == "__main__":
    unittest.main()
