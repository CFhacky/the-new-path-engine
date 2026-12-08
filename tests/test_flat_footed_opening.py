"""Flat-footedness derived from initiative (PH p.137) instead of declared.

``roster.start(..., opening="initiative")`` makes every creature flat-footed
until its first regular turn; that turn clears it, as it clears a declared
flag. The exceptions stay sourced on the sheets: Combat Reflexes (a passing
feat receipt, ``opportunity_source``) lets a flat-footed creature make
attacks of opportunity, and a recorded ``dex_denial_loss`` of 0 (Uncanny
Dodge) keeps the dodge-type AC a flat-footed creature otherwise loses. The
rule's PH span is pinned in ``scripts/opening_pins.json``.

The kernel turn already carries the unit flag; each scene also runs on the
kernel on the reference's retained dice. Only encounter creation
(``roster.start``) derives the opening, so the native ``start`` request must
do the same.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import characters, opening_receipt, roster as r, summon_receipt  # noqa: E402
from test_characters import card  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_flat_footed import taped, warblade  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def hobgoblins(seed, opening="initiative", declare=False, change=None):
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    second = dict(id="H2", team="b", position=[5, 0, 0])
    if declare:
        second["flat_footed"] = True
    state = r.start([hob, copy.deepcopy(hob)], [dict(id="H1", team="a", position=[0, 0, 0]), second],
                    seed, scoped=True, opening=opening)
    state["order"] = [0, 1]
    if change:
        change(state)
    return state


def cunning(state):
    for sheet in state["sheets"]:
        warblade(sheet, "Battle Cunning")


def play(state, plans):
    out = []
    for plan in plans:
        if state["winner"] is not None:
            break
        state, log = r.step(state, plan)
        out.append((state, log))
    return out


class Opening(unittest.TestCase):
    def test_everyone_starts_flat_footed_until_their_own_first_turn(self):
        state = hobgoblins(3)
        self.assertEqual([u.get("flat_footed") for u in state["units"]], [True, True])
        after, _ = r.step(state, {})
        self.assertEqual([u.get("flat_footed") for u in after["units"]], [None, True])
        after, _ = r.step(after, {})
        self.assertEqual([u.get("flat_footed") for u in after["units"]], [None, None])

    def test_the_derived_opening_plays_as_the_declared_one(self):
        """Declaring only the creature that acts second is the same fight: the
        first actor's own flag clears before it does anything."""
        for seed in range(8):
            derived = play(hobgoblins(seed, change=cunning), [{}] * 40)
            declared = play(hobgoblins(seed, opening="declared", declare=True, change=cunning), [{}] * 40)
            self.assertEqual(dumps([log for _, log in derived]), dumps([log for _, log in declared]))
            final = copy.deepcopy(declared[-1][0])
            # The declaration stays in the actor record; nothing else differs.
            self.assertTrue(final["actors"][1].pop("flat_footed"))
            self.assertEqual(dumps(derived[-1][0]), dumps(final))
            first = [e for e in derived[0][1]["events"] if "attacker" in e]
            self.assertTrue(all(e.get("battle_cunning") == 3 for e in first))

    def test_a_flat_footed_threatener_does_not_provoke_until_it_acts(self):
        import test_control_fixtures as cf

        evoker, hob = cf.EVOKER, cf.HOB
        reached = set()
        for seed in range(10):
            state = r.start([evoker, hob],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"], opportunity="auto")],
                            seed, scoped=True, opening="initiative")
            state["order"] = [0, 1]
            for u in state["units"]:
                u["native"]["hp"] = 60
            state, log = r.step(state, dict(main="Magic Missile"))
            self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
            state, _ = r.step(state, dict(main="pass"))
            _, log = r.step(state, dict(main="Magic Missile"))
            reached.add(any("opportunity_attack" in e for e in log["events"]))
        self.assertEqual(reached, {True})

    def test_combat_reflexes_attacks_while_flat_footed(self):
        for sheets, plan, seed, attacks in combat_reflexes_cases():
            with self.subTest(seed=seed):
                (after, log), = play(reflexes_state(sheets, seed), [plan])
                events = [e for e in log["events"] if "opportunity_attack" in e]
                self.assertEqual(len(events), attacks)
                if attacks:
                    self.assertTrue(events[0]["source"])
                self.assertTrue(after["units"][0]["flat_footed"])

    def test_uncanny_dodge_keeps_the_dodge_ac(self):
        for loss, ac in ((None, 20), (0, 24)):
            with self.subTest(dex_denial_loss=loss):
                (after, log), = play(zephyr_state(loss), [dict(main="Strike")])
                event = next(e for e in log["events"] if e.get("attacker") == "Blade")
                self.assertEqual(event["target_ac"], ac)
                self.assertEqual("Zephyr Dance" in after["units"][1]["spent"], loss == 0)

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "flat_footed is derived from initiative"):
            hobgoblins(0, declare=True)
        with self.assertRaisesRegex(ValueError, "opening is declared or initiative"):
            hobgoblins(0, opening="surprise")


def combat_reflexes_cases():
    import pit

    reports = pit.prepare("measured", "default")
    no_reflexes = copy.deepcopy(reports)
    no_reflexes[0]["feat_checks"] = [x for x in no_reflexes[0]["feat_checks"]
                                     if x["name"] != "Combat Reflexes"]
    return [(reports, dict(path=[[10, 0, 0], [15, 0, 0]], main="pass", swift="pass"), 41, 1),
            (no_reflexes, dict(move=[15, 0, 0], main="pass", swift="pass"), 43, 0)]


def reflexes_state(sheets, seed):
    """Rilvyr moves through Arik's reach before Arik's first turn."""
    import pit

    actors = pit.actors(sheets, 5)
    actors[1]["position"] = [5, 0, 0]
    state = r.start(sheets, actors, seed, True, opening="initiative")
    state["order"] = [1, 0]
    return state


def zephyr_state(loss):
    attacker = card("Blade", abilities={
        "Strike": dict(time="main", effects=[dict(op="profile", accuracy=10, dice="1d8")])})
    extra = {} if loss is None else {"dex_denial_loss": loss}
    defender = card("Target", ac=20, **extra, abilities={
        "Zephyr Dance": dict(transcription="Zephyr Dance"),
        "Pass": dict(time="main", effects=[dict(op="heal", value=0)])})
    state = r.start([attacker, defender], [dict(id="Blade", team="a", position=[0, 0, 0]),
                                           dict(id="Target", team="b", position=[5, 0, 0])],
                    2, scoped=True, opening="initiative")
    state["order"] = [0, 1]
    return state


try:
    import kernel_bridge as bridge
except ImportError:  # pragma: no cover
    bridge = None


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    """The derived opening's scenes on the kernel turn, on the reference's dice."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = taped(state, plans)
        a, b = copy.deepcopy(state), copy.deepcopy(state)
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a["winner"] is not None:
                    break
                a, la = r.step(a, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(b["cursor"], len(state["tape"]))

    def test_scenes_match(self):
        for seed in range(6):
            with self.subTest(scene="duel", seed=seed):
                self.parity(hobgoblins(seed, change=cunning), [{}] * 40)
        for sheets, plan, seed, _ in combat_reflexes_cases():
            with self.subTest(scene="reflexes", seed=seed):
                self.parity(reflexes_state(sheets, seed), [plan])
        for loss in (None, 0):
            with self.subTest(scene="zephyr", loss=loss):
                self.parity(zephyr_state(loss), [dict(main="Strike")])


@unittest.skipUnless(summon_receipt.DEFAULT.exists(), "local PH extraction unavailable")
class Receipt(unittest.TestCase):
    def test_pinned_span_matches_the_local_extraction(self):
        self.assertEqual(opening_receipt.receipts(), opening_receipt.pins())


if __name__ == "__main__":
    unittest.main()
