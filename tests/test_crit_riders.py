"""Critical-hit damage riders (abilities CRIT_RIDERS): a profile's
"crit_riders" land only on a confirmed critical hit, after its other riders,
and a "per_multiplier" rider rolls its dice (multiplier - 1) times (the 3.5
burst properties). Every fight runs on the Python reference and, replayed
from the same dice, on the Rust kernel, and must match event for event. No
book text is needed.
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def compiled(sheet):
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "sheet.json"
        p.write_text(json.dumps(sheet), encoding="utf8")
        return characters.compile_files([p])


def target(**extra):
    sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
    sheet.update(extra)
    return compiled(sheet)


def striker(**terms):
    sheet = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
    sheet["abilities"]["Test Blade"] = dict(time="main", effects=[dict(
        op="profile", accuracy=12, dice="1d8", bonus=1, critical=2, **terms)])
    return compiled(sheet)


BURST = [dict(kind="fire", value="1d10", per_multiplier=True)]


class Validation(unittest.TestCase):
    def test_profiles(self):
        base = dict(op="profile", accuracy=1, dice="1d6")
        for good in (dict(crit_riders=[dict(kind="fire", value="1d10")]),
                     dict(crit_riders=BURST, multiplier=3),
                     dict(crit_riders=[dict(kind="sonic", value=4)])):
            abilities.validate_effect(dict(base, **good), {})
        for bad in (dict(crit_riders={"kind": "fire"}),
                    dict(crit_riders=[dict(kind="fire")]),
                    dict(crit_riders=[dict(kind="", value="1d6")]),
                    dict(crit_riders=[dict(kind="fire", value="1d6", when="x")]),
                    dict(crit_riders=[dict(kind="fire", value="1d6+1", per_multiplier=True)]),
                    dict(crit_riders=[dict(kind="fire", value=3, per_multiplier=True)]),
                    dict(crit_riders=[dict(kind="fire", value="1d6", per_multiplier=False)]),
                    dict(crit_riders=BURST, multiplier=1)):
            with self.assertRaises(ValueError, msg=bad):
                abilities.validate_effect(dict(base, **bad), {})

    def test_parts(self):
        self.assertEqual(abilities.crit_rider_parts(dict(crit_riders=BURST)),
                         [dict(kind="fire", value="1d10", critical=True)])
        self.assertEqual(abilities.crit_rider_parts(dict(crit_riders=BURST, multiplier=4)),
                         [dict(kind="fire", value="3d10", critical=True)])


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Fights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def fight(self, reports, seed, rounds=4):
        state = r.start(
            reports,
            [dict(id="Target", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="Striker", team="b", position=[5, 0, 0], speed=30)],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        for u in state["units"]:
            u["native"]["hp"] = 400
        played = []
        plans = [{"main": "Test Blade"}, {}]
        for turn in range(2 * rounds):
            plan = plans[turn % 2]
            _, live = r.step(copy.deepcopy(state), plan)
            state["tape"], state["cursor"] = [list(x) for x in live["dice"]], 0
            a, la = r.step(copy.deepcopy(state), plan)
            with bridge.native(self.exe, "replay"):
                b, lb = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
            played.append(la)
            state = a
            state.pop("tape", None)
            state.pop("cursor", None)
        return played

    def strikes(self, defender, attacker, seeds=10):
        self.assertTrue(defender["ready"] and attacker["ready"], (defender["errors"], attacker["errors"]))
        out = []
        for seed in range(seeds):
            for log in self.fight([copy.deepcopy(defender), copy.deepcopy(attacker)], seed):
                out += [e for e in log["events"] if "attacker" in e and "damage_dealt" in e]
        return out

    def test_burst_lands_only_on_a_confirmed_critical(self):
        for multiplier, low, high in ((2, 1, 10), (3, 2, 20), (4, 3, 30)):
            crits = plain = 0
            for e in self.strikes(target(), striker(multiplier=multiplier, crit_riders=BURST,
                                                    riders=[dict(kind="cold", value="1d6")])):
                burst = [p for p in e.get("riders", []) if p.get("critical")]
                if e["confirmed_crit"]:
                    crits += 1
                    self.assertEqual(len(burst), 1, e)
                    self.assertEqual(e["riders"][-1], burst[0])
                    self.assertTrue(low <= burst[0]["raw"] <= high, (multiplier, burst))
                    self.assertEqual(burst[0]["kind"], "fire")
                else:
                    plain += 1
                    self.assertEqual(burst, [], e)
                    if "riders" in e:
                        self.assertEqual([p["kind"] for p in e["riders"]], ["cold"])
            self.assertGreater(crits, 0, multiplier)
            self.assertGreater(plain, 0, multiplier)

    def test_flat_rider_without_other_riders(self):
        seen = 0
        for e in self.strikes(target(), striker(crit_riders=[dict(kind="sonic", value=5)])):
            if e["confirmed_crit"]:
                seen += 1
                self.assertEqual(e["riders"], [dict(kind="sonic", raw=5, applied=5, critical=True)])
            elif "riders" in e:
                self.assertEqual(e["riders"], [])
        self.assertGreater(seen, 0)

    def test_critical_immune_target_takes_none(self):
        defender = target()
        defender["card"]["traits"] = dict(defender["card"].get("traits", {}), critical_immune=True)
        for e in self.strikes(defender, striker(crit_riders=BURST), seeds=6):
            self.assertFalse(e["confirmed_crit"])
            self.assertFalse(any(p.get("critical") for p in e.get("riders", [])))


if __name__ == "__main__":
    unittest.main()
