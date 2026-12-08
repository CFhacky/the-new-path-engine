"""Perception on the kernel turn: note_scent, audible, known, heard, hearing,
true_sight and scene senses.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical, and every
declaration the reference refuses is refused the same way and spends
nothing. These scenes keep every creature in plain sight, so
roster.Turn.notice and listen find no unseen enemy; what is observable is the
declaration check, the activity record and the pass-through of the
perception state. Unseen creatures (invisibility, sight limits, perceived
lists, darkness and fog) are in tests/test_native_invisibility.py.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import combat_log as cl, kernel_bridge as bridge, roster as r, sensing  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, opening, refusal  # noqa: E402

SUMMONING = dict(cl.SUMMON, hob_hp=1000)
NOTE = [{"note_scent": True, "move": [20, 0, 0]}, {"note_scent": True, "stride": True},
        {"note_scent": True, "path": [[5, 0, 0]]}, {"note_scent": "yes"}, {"note_scent": 1},
        {"note_scent": True}]
FALSY = [{"note_scent": False}, {"note_scent": 0}, {"note_scent": ""}, {"note_scent": None},
         {"note_scent": []}, {"note_scent": {}}]
BLINDSENSE = {"blindsense": {"range": 30}}
UNPUBLISHED = {"echo": {"range": 20, "source": "test receipt", "determines": "direction",
                        "line_of_effect": True}}


def summon(seed, change=None):
    state = cl.summon_state(dict(SUMMONING, seed=seed))
    if change:
        change(state)
    return state


def duel(seed, change=None):
    state = cl.duel_state(dict(seed=seed))
    if change:
        change(state)
    return state


def choose(step, state, alternatives):
    """The first alternative the step accepts, the refused ones before it."""
    refused = []
    for plan in alternatives:
        try:
            out = step(copy.deepcopy(state), plan)
        except ValueError:
            refused.append(plan)
            continue
        return refused, plan, out
    raise AssertionError("every alternative refused")


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelPerception(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def lockstep(self, state, turns, limit=None):
        """Retain the reference's dice, then run both resolvers turn by turn."""
        sim, dice = copy.deepcopy(state), []
        count = limit or len(turns)
        for t in range(count):
            if sim["winner"] is not None:
                break
            _, _, (sim, log) = choose(r.step, sim, turns[t] if t < len(turns) else [{}])
            dice += log["dice"]
        state = copy.deepcopy(state)
        state["tape"], state["cursor"] = [list(f) for f in dice], 0
        a, b, logs = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for t in range(count):
                if a["winner"] is not None:
                    break
                refused, plan, (a, la) = choose(r.step, a, turns[t] if t < len(turns) else [{}])
                for bad in refused:
                    expected = refusal(r.step, b, bad)
                    actual = refusal(bridge.turn, b, bad)
                    with self.subTest(turn=t, plan=bad):
                        self.assertEqual(expected, actual)
                        self.assertTrue(actual[1])
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb), (t, plan))
                self.assertEqual(dumps(a), dumps(b), (t, plan))
                logs.append((plan, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return logs, b

    def test_note_scent(self):
        # The rat (sheet scent) notes a scent's direction: a true flag and no
        # move action. Everyone else has no scent; any other truthy value is
        # refused, falsy values are dropped.
        turns = [[{"main": "Summon Monster I"}]] + [NOTE + FALSY[k % 6:] + [{}] for k in range(17)]
        for seed in range(4):
            with self.subTest(seed=seed):
                logs, _ = self.lockstep(summon(seed), turns)
                accepted = [p for p, _ in logs]
                self.assertIn({"note_scent": True}, accepted)
                for _, log in logs:
                    self.assertFalse([e for e in log["events"] if "sensed" in e or "direction" in e])

    def test_scene_scent(self):
        # A scene scent on the evoker lets it note a scent too; the hobgoblin's
        # blindsense and unpublished sense are inert in plain sight.
        def change(s):
            s["actors"][0]["senses"] = {"scent": {"range": 30, "source": "test receipt"}}
            s["actors"][2]["senses"] = dict(BLINDSENSE, **UNPUBLISHED)
        turns = [[{"main": "Summon Monster I", "note_scent": True}]] + [NOTE + [{}]] * 14
        for seed in range(3):
            with self.subTest(seed=seed):
                logs, final = self.lockstep(summon(seed, change), turns)
                self.assertEqual(logs[0][0], {"main": "Summon Monster I", "note_scent": True})
                self.assertIn("Evoker", final["activity"])

    def test_audible_false_is_silent(self):
        def change(s):
            s["actors"][0]["audible"] = False
            s["actors"][2]["audible"] = True
        for seed in range(3):
            with self.subTest(seed=seed):
                _, final = self.lockstep(summon(seed, change), [[{"main": "Summon Monster I"}]], limit=12)
                self.assertTrue(final["activity"]["Evoker"]["silent"])
                self.assertFalse(final["activity"]["Hob"]["silent"])

    def test_state_passes_through(self):
        heard = {"Rat": {"Hob": {"index": 0, "bearing": [1.0, 0.0, 0.0], "sense": "scent"}}}

        def change(s):
            s["actors"][1]["known"] = ["Hob"]
            s["actors"][2]["known"] = []
            s["actors"][2]["true_sight"] = 60
            s["actors"][0]["darkvision"] = 60
            s["heard"] = copy.deepcopy(heard)
        for seed in range(3):
            with self.subTest(seed=seed):
                _, final = self.lockstep(summon(seed, change), [[{"main": "Summon Monster I"}]], limit=12)
                self.assertEqual(final["heard"], heard)
                self.assertEqual(final["actors"][1]["known"], ["Hob"])

    def test_hearing_and_scene_senses_record_activity(self):
        # No senses on either duel sheet: hearing, or a sense in the scene,
        # turns on the activity record; listen finds no unseen enemy.
        changes = {
            "hearing": lambda s: s.update(hearing=True),
            "hearing-off": lambda s: s.update(hearing=0),
            "blindsense": lambda s: s["actors"][1].update(senses=BLINDSENSE),
            "empty": lambda s: s["actors"][1].update(senses={}),
        }
        for name, change in changes.items():
            for seed in range(4):
                with self.subTest(scene=name, seed=seed):
                    _, final = self.lockstep(duel(seed, change), [], limit=200)
                    self.assertEqual("activity" in final, name in ("hearing", "blindsense"))

    def test_note_scent_on_a_duel(self):
        # Hobgoblins without scent: refused before any dice; a falsy flag is
        # dropped and the turn runs.
        state = opening(1)
        for plan in [{"note_scent": True}, {"note_scent": True, "move": [5, 0, 0]}, {"note_scent": "x"}]:
            expected = refusal(r.step, state, plan)
            with bridge.native(self.exe, "replay"):
                actual = refusal(bridge.turn, state, plan)
            with self.subTest(plan=plan):
                self.assertEqual(expected, actual)
                self.assertEqual(expected[0], "no scent to note")
        a, la = r.step(copy.deepcopy(state), {"note_scent": False})
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), {"note_scent": False})
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))

    def test_unsupported_perception_is_explicit(self):
        state = opening(0)

        def actor(k, **kw):
            s = copy.deepcopy(state)
            s["actors"][k].update(kw)
            return s

        def card(senses):
            s = copy.deepcopy(state)
            s["sheets"][0]["card"]["senses"] = senses
            return s
        cases = [
            (actor(0, perceived=["Nobody"]), "actor perceived identities"),
            (actor(0, sight=-60), "actor record"),
            (dict(state, heard={"H1": 1}), "heard record"),
            (actor(0, plane=" "), "actor plane"),
            (dict(state, fixes=[]), "fixes"),
            (dict(state, preserve_concealment="H1"), "preserve_concealment actors"),
            (actor(0, known=["Nobody"]), "actor known identities"),
            (actor(0, known="H1"), "actor known identities"),
            (actor(0, audible=1), "actor record"),
            (actor(0, true_sight=True), "actor record"),
            (actor(0, true_sight=2.5), "actor record"),
            (actor(0, darkvision=-5), "actor record"),
            (actor(0, senses={"scent": {}}), "actor record"),
            (actor(0, senses={"scent": {"range": 5, "determines": "sight"}}), "actor record"),
            (actor(0, senses={"echo": {"range": 5, "determines": "sight"}}), "actor record"),
            (actor(0, senses={"echo": {"range": 5, "source": " ", "determines": "sight"}}), "actor record"),
            (actor(0, senses={"echo": {"range": 5, "source": "x", "determines": "taste"}}), "actor record"),
            (card({"scent": {"range": -1}}), "card senses"),
            (card([]), "card senses"),
        ]
        with bridge.native(self.exe, "replay"):
            for s, why in cases:
                with self.subTest(why=why, s=dumps(s["actors"])[:0]), \
                        self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), {}, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))

    def test_python_strip_set_blanks_a_source(self):
        """str.strip() removes U+001C..U+001F, which Rust's trim() keeps: a
        source of only those is unsourced on both sides."""
        state = opening(0)
        for ch in "\x1c\x1d\x1e\x1f":
            sense = {"echo": {"range": 30, "source": ch + " " + ch, "determines": "presence"}}
            a = copy.deepcopy(state)
            a["actors"][0]["senses"] = sense
            c = copy.deepcopy(state)
            c["sheets"][0]["card"]["senses"] = sense
            for s, why in ((a, "actor record"), (c, "card senses")):
                with self.subTest(ch=hex(ord(ch)), why=why):
                    with self.assertRaisesRegex(ValueError, "unsourced sense echo"):
                        sensing.validate_senses(copy.deepcopy(sense))
                    with bridge.native(self.exe, "replay"), \
                            self.assertRaises(bridge.Unsupported) as caught:
                        cl.attempt(copy.deepcopy(s), {}, 0, bridge.turn)
                    self.assertIn(why, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
