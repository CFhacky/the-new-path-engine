"""Recharge: an ability usable again only after a roll or a rolled lock.

A rule's ``recharge`` (abilities.validate_recharge) takes one of two shapes:

- ``{"roll": "1d6", "min": 5}``, 5e "Recharge 5-6" as the 5e SRD monster
  record carries it (usage "recharge on roll", dice, min_value;
  vendor/5e-database/src/2014/en/5e-SRD-Monsters.json:794-798). Using the
  ability empties it; at the start of each of the owner's turns the dice are
  rolled for it and a roll of at least ``min`` regains it.
- ``{"rounds": "1d4"}``, the 3.5 breath weapon lock: PRC8 rolls the lock when
  the breath is used and lifts it that many rounds later
  (vendor/prc8/nwn/nwnprc/trunk/include/prc_inc_breath.nss:233-243,
  spells/nw_s1_dragfire.nss:94-103).

Each scene records a fight on ``roster.step`` and replays it on the kernel
turn with the reference's dice retained (``combat_log.replay``: events, dice,
rejected declarations and the final state must match).
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import abilities as a, characters, combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
BREATH = {"op": "energy", "value": "2d6", "kind": "fire", "target": "other", "save": "ref",
          "dc": 12, "half": True}


def breather(recharge):
    """The hobgoblin control with a fire breath ahead of its longsword."""
    sheet = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
    sheet["abilities"] = {"Fire Breath": {"time": "main", "recharge": recharge,
                                          "effects": [copy.deepcopy(BREATH)]},
                          **sheet["abilities"]}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "breather.json"
        path.write_text(json.dumps(sheet), encoding="utf8")
        report = characters.compile_files([path])
    assert report["ready"], report["errors"]
    return report


def duel(seed, recharge):
    evoker = characters.compile_files([CONTROLS / "evoker.json"])
    state = r.start(
        [evoker, breather(recharge)],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
         dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"])],
        seed, scoped=True,
    )
    state["order"] = [1, 0]
    for u in state["units"]:
        u["native"]["hp"] = 400
    return state


def events(trace):
    return [x["event"] for e in trace["attempts"] if e["kind"] == "turn"
            for x in e["events"] if "event" in x]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Recharge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, limit=24):
        trace, _, _ = cl.record(copy.deepcopy(state), lambda s, h: [{}], limit=limit, step=r.step)
        with bridge.native(self.exe, "replay"):
            check = cl.replay(trace, copy.deepcopy(state), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        return events(trace)

    def test_validation(self):
        def compiles(recharge, **extra):
            card = dict(name="x", system="35", hp=5, ac=10, touch=10, dr=0, sr=0, defense=0,
                        initiative=0, bab=0, saves=dict(fort=0, ref=0, will=0),
                        abilities={"B": dict(time="main", recharge=recharge,
                                             effects=[copy.deepcopy(BREATH)], **extra)})
            report = dict(card=card, errors=[])
            a.validate(report)
            return report["errors"]

        self.assertEqual(compiles({"roll": "1d6", "min": 5}), [])
        self.assertEqual(compiles({"rounds": "1d4"}), [])
        for bad in ({"roll": "1d6"}, {"roll": "1d6", "min": 0}, {"roll": 6, "min": 5},
                    {"rounds": 3}, {"rounds": "1d4", "min": 2}, {}, "1d4"):
            with self.subTest(bad=bad):
                self.assertTrue(compiles(bad))
        self.assertTrue(compiles({"rounds": "1d4"}, cooldown=2))

    def test_recharge_on_roll(self):
        """5e: used, then a 1d6 at the start of each own turn; 5-6 regains it."""
        outcomes = set()
        for seed in range(6):
            with self.subTest(seed=seed):
                evs = self.parity(duel(seed, {"roll": "1d6", "min": 5}))
                charged, rolls = True, 0
                for e in evs:
                    if e.get("actor") != 1:
                        continue
                    if "roll" in e and e.get("recharge") == "Fire Breath":
                        self.assertFalse(charged)
                        self.assertEqual(e["recharged"], e["roll"] >= 5)
                        outcomes.add(e["recharged"])
                        charged = e["recharged"]
                        rolls += 1
                    if e.get("ability") == "Fire Breath":
                        self.assertTrue(charged, "breath used while empty")
                        charged = False
                    if e.get("ability") == "Longsword":
                        self.assertFalse(charged, "longsword while the breath was charged")
                self.assertGreater(rolls, 0)
        self.assertEqual(outcomes, {True, False})

    def test_rolled_lock(self):
        """3.5: the lock is rolled on use; usable again that many own turns later."""
        seen = set()
        for seed in range(6):
            with self.subTest(seed=seed):
                evs = self.parity(duel(seed, {"rounds": "1d4"}))
                turn, ready_at, rounds = 0, 0, None
                for e in evs:
                    if e.get("actor") != 1:
                        continue
                    # The lock is logged just before the use it follows.
                    if e.get("recharge") == "Fire Breath" and "rounds" in e:
                        self.assertIn(e["rounds"], range(1, 5))
                        seen.add(e["rounds"])
                        rounds = e["rounds"]
                    if e.get("ability") in ("Fire Breath", "Longsword"):
                        turn += 1
                        if e["ability"] == "Fire Breath":
                            self.assertGreaterEqual(turn, ready_at)
                            self.assertIsNotNone(rounds)
                            ready_at, rounds = turn + rounds, None
                        else:
                            self.assertLess(turn, ready_at, "longsword while the breath was ready")
        self.assertGreater(len(seen), 1)


if __name__ == "__main__":
    unittest.main()
