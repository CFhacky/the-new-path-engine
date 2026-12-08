"""Damage over time on the reference turn and the kernel turn.

A ``dot`` op leaves a record on its target (abilities.Turn.afflict): ``value``
of ``kind`` dealt at the start of each of the target's turns for ``rounds``
turns, as the source's energy. The tick is OpenTemple's BeginRound, dispatched
when a creature's turn starts (Core/Systems/D20/Actions/D20ActionSystem.cs:
3505-3510), counted down like SpellModCountdownRemove
(Core/Systems/D20/Conditions/SpellEffectCallbacks.cs:4681); PRC8's Acid Arrow
deals its impact, then one packet a round while the target lives
(nwn/nwnprc/trunk/spells/nw_s0_acidarrow.nss:96-148). ``now`` deals a packet
on application, as Acid Arrow's condition does at ConditionAdd (OpenTemple
SpellEffects.cs:3249). ``saved_rounds`` is a partial save that shortens the
duration; ``ends`` is a save each tick, before the damage, that puts it out
(pcgen-rsrd psionics/rsrd_spells.lst:378, DC 15 Reflex). Without ``rounds``
only that save ends it.

Each scene records the fight on ``roster.step`` and replays it on the kernel
turn with the reference's dice (``combat_log.replay``: events, dice, rejected
declarations and the final state must match).
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "importers"), str(ROOT / "tests"),
                str(ROOT / "examples" / "characters"), str(ROOT / "examples" / "roster")]
import abilities as a, combat_log as cl, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SEEDS = range(8)
BURN = dict(op="dot", target="other", value="1d6", kind="acid", rounds=3, group="burn")


def duel(seed, effect, name="Burn"):
    """The pit duel; the second actor (acting first) has ``effect`` as rule
    ``name``."""
    good = pit.prepare("measured", "default")
    state = r.start(good, pit.actors(good, 5, None, False), seed, True)
    state["order"] = [1, 0]
    state["sheets"][1]["rules"][name] = {"time": "main", "effects": [effect]}
    state["sheets"][1]["card"]["policy"].append(name)
    return state


def planner(plans):
    def plan(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return (plans[done] if done < len(plans) else []) + [{}]
    return plan


def events(trace):
    return [x["event"] for e in trace["attempts"] if e["kind"] == "turn" for x in e["events"] if "event" in x]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class DamageOverTime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans, limit=14):
        trace, _, _ = cl.record(copy.deepcopy(state), planner(plans), limit=limit, step=r.step)
        with bridge.native(self.exe, "replay"):
            check = cl.replay(trace, copy.deepcopy(state), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        return events(trace)

    def test_validation(self):
        for e in (BURN, dict(BURN, now=True), dict(BURN, rounds=0),
                  dict(BURN, save="fort", dc=14, saved_rounds=0, sr=True, cl=5),
                  dict(op="dot", target="other", value=2, kind="fire", ends=dict(save="ref", dc=15))):
            a.validate_effect(e, {})
        for bad in (dict(BURN, target="self"), dict(BURN, half=True, save="ref", dc=10),
                    {k: v for k, v in BURN.items() if k != "rounds"},
                    dict(BURN, rounds=-1), dict(BURN, now=1), dict(BURN, saved_rounds=1),
                    dict(BURN, save="fort", dc=10, saved_rounds=4),
                    dict(BURN, ends=dict(save="luck", dc=15)), dict(BURN, ends=dict(save="ref")),
                    dict(BURN, kind=""), dict(BURN, group=""), dict(BURN, value="d")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.validate_effect(bad, {})

    def test_rounds(self):
        """Three ticks at the target's turn starts, then the record is gone."""
        for now in (False, True):
            for seed in SEEDS:
                with self.subTest(now=now, seed=seed):
                    seen = self.parity(duel(seed, dict(BURN, now=now)), [[{"main": "Burn"}]])
                    ticks = [e["left"] for e in seen if "dot" in e]
                    self.assertEqual(ticks, [2, 1, 0][:len(ticks)])
                    applied = [i for i, e in enumerate(seen) if e.get("effect") == "dot"]
                    self.assertEqual(len(applied), 1)
                    after = seen[applied[0] + 1]
                    self.assertEqual(after.get("effect") == "energy", now)

    def test_reapplied_replaces(self):
        """A second application of the same group restarts the count."""
        again = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                seen = self.parity(duel(seed, BURN), [[{"main": "Burn"}], [{}], [{"main": "Burn"}],
                                                      [{}], [{"main": "Burn"}]], limit=16)
                fresh, applied = False, 0
                for e in seen:
                    if e.get("effect") == "dot":
                        applied += 1
                        fresh = True
                    elif "dot" in e:
                        self.assertEqual(e["left"], 2 if fresh else e["left"])
                        fresh = False
                again += max(0, applied - 1)
        self.assertGreater(again, 0)

    def test_saved_rounds(self):
        """A partial save leaves saved_rounds; ``now`` still lands."""
        seen = set()
        again = [[{"main": "Burn"}], [{}]] * 6
        for seed in SEEDS:
            with self.subTest(seed=seed):
                effect = dict(BURN, save="fort", dc=60, saved_rounds=0, now=True)
                for e in self.parity(duel(seed, effect), again, limit=12):
                    if e.get("effect") == "dot":
                        seen.add(e["rounds"])
        self.assertEqual(seen, {0, 3})

    def test_ending_save(self):
        """No rounds: a DC 15 Reflex save each tick puts it out, before damage."""
        ended = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                effect = dict(op="dot", target="other", value="1d6", kind="acid",
                              ends=dict(save="ref", dc=15))
                seen = self.parity(duel(seed, effect), [[{"main": "Burn"}]], limit=20)
                for k, e in enumerate(seen):
                    if "dot" in e:
                        self.assertIsNone(e["left"])
                        self.assertEqual(seen[k - 1].get("save"), "ref")
                    if "dot_ended" in e:
                        ended += 1
                        self.assertFalse(any("dot" in x for x in seen[k:]))
        self.assertGreater(ended, 0)

    def test_on_hit(self):
        """Acid Arrow's shape: a touch attack whose hit leaves the acid."""
        profile = dict(op="profile", accuracy=40, dice="2d4", touch=True, fury=False,
                       damage_kind="acid", on_hit=[dict(BURN, value="2d4", rounds=2, group="acid arrow")])
        hits = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                seen = self.parity(duel(seed, profile, "Acid Arrow"), [[{"main": "Acid Arrow"}]])
                hits += sum(1 for e in seen if e.get("effect") == "dot")
        self.assertGreater(hits, 0)

    def test_kernel_refuses_malformed_records(self):
        state = duel(0, BURN)
        for bad in ([], [dict(group="x", kind="acid", left=0, source=1, value=2)],
                    [dict(group="x", kind="acid", left=2, source=1)],
                    [dict(group="x", kind="acid", left=2, source=1, value=2, ends=dict(save="ref"))]):
            held = copy.deepcopy(state)
            held["units"][0]["dots"] = bad
            with self.subTest(bad=bad), bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                bridge.turn(dict(held, tape=[], cursor=0), {})
            self.assertEqual(str(caught.exception), "damage over time record")


class Converters(unittest.TestCase):
    """Rows the converters now emit with damage over time."""

    def test_codex_spells(self):
        import codex_dnd35_spell as c
        cast = dict(spell_level=2, concentration=10, cost={"slot2": 1}, attack=8)
        rule, _ = c.compile_entry("Acid Arrow", 9, **cast)
        dot = rule["effects"][0]["on_hit"][0]
        self.assertEqual((dot["op"], dot["value"], dot["kind"], dot["rounds"]), ("dot", "2d4", "acid", 3))
        rule, _ = c.compile_entry("Acid Arrow", 2, **cast)
        self.assertEqual(rule["effects"][0]["on_hit"][0]["rounds"], 0)
        rule, _ = c.compile_entry("Acid Arrow", 20, **cast)
        self.assertEqual(rule["effects"][0]["on_hit"][0]["rounds"], 6)
        rule, _ = c.compile_entry("Ray Of Flame", 7, **dict(cast, spell_level=1, cost={"slot1": 1}, dc=14))
        dot = rule["effects"][0]["on_hit"][0]
        self.assertEqual(dot["ends"], dict(save="ref", dc=15))
        # SRD Catching on Fire: 1d6 when the target catches fire, then a save
        # each later round before another 1d6.
        self.assertEqual((dot["now"], dot["save"], dot["value"]), (True, "ref", "1d6"))
        self.assertNotIn("rounds", dot)
        rule, _ = c.compile_entry("Shroud Of Flame", 10, **dict(cast, spell_level=5, cost={"slot5": 1},
                                                                  attack=None))
        dot = rule["effects"][0]
        self.assertEqual((dot["rounds"], dot["now"], dot["value"]), (9, True, "2d6"))

    def test_lingering_inferno(self):
        from codex_dnd35_subsystems_lib import maneuvers
        rule = maneuvers.M["Lingering Inferno"]
        dots = [e for e in rule["effects"][0]["on_hit"] if e["op"] == "dot"]
        self.assertEqual([(d["value"], d["kind"], d["rounds"]) for d in dots], [("2d6", "fire", 3)])
        for e in dots:
            a.validate_effect(e, {})

if __name__ == "__main__":
    unittest.main()
