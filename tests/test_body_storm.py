"""Owner ruling, 8 December 2026: Assertion, storm Balor and storm Wave come
from Arik's body, not the blade.

A disarm that drops Tempest leaves Storm Form (`storm talons`), and these
three abilities stay with it. Balor and Wave swing the Talons there, as the
`storm talons` routine, response and Sovereign already do. The reference
roster turn and the kernel turn resolve them identically on the same dice.
"""

import copy, json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("scripts", "examples/characters", "migration", "tests")]
import pit, surface  # noqa: E402
import independent_choices as ic  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

ARIK, RIL = 0, 1
BODY = {
    "measured": ["Assertion", "storm Balor"],
    "bound": ["Assertion", "storm Wave (one action)"],
}


def disarmed(mode, seed, dream=False):
    """A pit start with Arik in Storm Form, Tempest knocked away."""
    cards = pit.prepare(mode, "default")
    s = pit.r.start(cards, pit.actors(cards, 5), seed, True)
    s.update(order=[ARIK, RIL])
    t = pit.r.Turn(s)
    t.u[ARIK]["form"] = "storm"
    if dream:
        t.bind(ARIK, RIL)
        t.swift = True
        with pit.a.f.using_dice(t.die), pit.a.skill_check.using_dice(t.die):
            t.fire(ARIK, "swift", "Dream Knowledge")
        # roster pops the bound `dream` alias when a turn ends.
        for unit in t.u:
            unit.pop("dream", None)
    t.lost(ARIK, "disarmed")
    return cards, t


class BodySourced(unittest.TestCase):
    def test_disarm_keeps_body_abilities(self):
        for mode, names in BODY.items():
            cards, t = disarmed(mode, 0)
            rules = cards[ARIK]["rules"]
            self.assertEqual(t.u[ARIK]["form"], "storm talons")
            for name in names:
                talons = name.replace("storm ", "storm talons ", 1)
                with self.subTest(mode=mode, name=name):
                    # A rule with no forms runs in every form.
                    self.assertIn("storm talons", rules[talons].get("forms", ["storm talons"]))
                    if talons != name:
                        # Blade form keeps its own; the Talon copy is gated to the body form.
                        self.assertEqual(rules[name]["forms"], ["storm"])
                        self.assertEqual(rules[talons]["forms"], ["storm talons"])

    def test_layered_assertion_follows_the_body(self):
        rules = pit.prepare("layered", "default")[ARIK]["rules"]
        self.assertEqual(rules["Assertion"]["forms"], ["storm", "tempest", "storm talons"])

    def test_talon_copies_swing_the_talons(self):
        for mode, name in (("measured", "storm talons Balor"), ("bound", "storm talons Wave (one action)")):
            rules = pit.prepare(mode, "default")[ARIK]["rules"]
            with self.subTest(name=name):
                strikes = [e for e in rules[name]["effects"] if e.get("op") == "profile"]
                self.assertTrue(strikes)
                for e in strikes:
                    self.assertTrue(e["touch"])
                    self.assertIn({"kind": "electricity", "value": "6d6"}, e["riders"])
                    self.assertNotIn("primary", e)

    def test_surface_assertion_follows_the_body(self):
        cards = surface.build(
            *(json.loads((ROOT / "examples/characters" / (k + ".json")).read_text()) for k in ("arik", "rilvyr")),
            "command",
        )
        rules = cards[0]["abilities"]
        self.assertIn("storm talons", rules["Cosmic Assertion"]["forms"])
        self.assertEqual(rules["storm talons Balor"]["forms"], ["storm talons"])


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelMatchesBodySourced(unittest.TestCase):
    """The kernel resolves the Talon Balor and Wave exactly as the reference does."""

    def test_disarmed_body_abilities_replay(self):
        exe = kernel()
        fired = set()
        for mode, plan in (
            ("measured", {"main": "storm talons Balor", "swift": "pass"}),
            ("bound", {"main": "storm talons Wave (one action)", "swift": "pass"}),
        ):
            for seed in range(4):
                _, t = disarmed(mode, seed, dream=mode == "measured")
                start = copy.deepcopy(t.s)
                after, log = pit.r.step(copy.deepcopy(start), plan)
                fired |= {e.get("ability") for e in log["events"]}
                taped = dict(copy.deepcopy(start), tape=[list(d) for d in log["dice"]], cursor=0)
                with self.subTest(mode=mode, seed=seed), bridge.native(exe, "replay"):
                    python, a = pit.r.step(copy.deepcopy(taped), plan)
                    native, b = bridge.turn(copy.deepcopy(taped), plan)
                    self.assertEqual(ic.json.dumps(a, sort_keys=True), ic.json.dumps(b, sort_keys=True))
                    self.assertEqual(ic.json.dumps(python, sort_keys=True), ic.json.dumps(native, sort_keys=True))
        self.assertLessEqual({"storm talons Balor", "storm talons Wave (one action)"}, fired)


if __name__ == "__main__":
    unittest.main()
