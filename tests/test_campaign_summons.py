"""A Summon Monster I creature in the campaign pit fixture.

The control evoker joins Rilvyr's side of the dated pit (Arik against
Rilvyr, in the measured, open and bound modes) and summons the MM1 fiendish
dire rat on its first turn. The pit's cards, positions and controllers are
unchanged. Checked:

- the creature acts immediately after its caster in the order;
- it arrives at the start of the caster's next turn (round 2) and leaves
  after caster-level rounds (round 5), unless it falls first;
- while present it is a participant: it attacks Arik, and Arik takes the
  caster as a target; in the open and bound modes Arik disables the caster
  before the casting completes, so the summons fails;
- the kernel turn matches the Python roster turn by turn on the reference's
  retained dice.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import characters, creature_templates as ct, pit, roster as r  # noqa: E402
from test_native_summons_roster import acting, taped  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
MODES = ("measured", "open", "bound")
DODGE = dict(value=0, label="campaign summon fixture: the dire rat has no sourced hybrid Dodge")
LIMIT = 40


def state(mode, seed):
    reports = pit.prepare(mode, "default")
    actors = pit.actors(reports, 5)
    evoker = characters.compile_files([CONTROLS / "evoker.json"])
    rat, options = ct.apply("fiendish", CONTROLS / "dire-rat.json", hd=1, kind="animal", alignment="neutral")
    side = actors[1]["team"]
    actors += [dict(id="Evoker", team=side, position=[40, 0, 0],
                    dodge_override=dict(DODGE, label="campaign summon fixture: the evoker has no hybrid Dodge")),
               dict(id="Rat", team=side, position=[10, 5, 0], summoned_by="Evoker",
                    dodge_override=DODGE, **options)]
    return r.start(reports + [evoker, rat], actors, seed, True)


def choose(s):
    """The evoker casts on its first turn; everything else is the pit's own controller."""
    who = acting(s)
    k = [x["id"] for x in s["actors"]].index(who)
    return {"main": "Summon Monster I"} if who == "Evoker" and s["units"][k]["turns"] == 0 else {}


def fight(s, step=r.step):
    logs = []
    for _ in range(LIMIT):
        if s["winner"] is not None:
            break
        s, log = step(s, choose(s))
        logs.append(log)
    return s, logs


class CampaignSummons(unittest.TestCase):
    def test_order_arrival_and_duration_in_the_pit(self):
        targeted, states = set(), set()
        for mode in MODES:
            for seed in range(6):
                with self.subTest(mode=mode, seed=seed):
                    s = state(mode, seed)
                    ids = [x["id"] for x in s["actors"]]
                    order = [ids[k] for k in s["order"]]
                    self.assertEqual(order.index("Rat"), order.index("Evoker") + 1)
                    s, logs = fight(s)
                    cast = next(log for log in logs if log["id"] == "Evoker")
                    events = cast["events"]
                    if not any("summoning" in e for e in events):
                        # The caster fell or lost the spell before it began.
                        continue
                    record = s["summons"]["Rat"]
                    states.add(record["state"])
                    if record["state"] == "failed":
                        continue
                    self.assertEqual((record["from"], record["duration"], record["until"]), (2, 3, 5))
                    acted = {log["round"] for log in logs
                             if log["id"] == "Rat" and not log.get("absent")}
                    self.assertTrue(acted <= {2, 3, 4}, acted)
                    alive_at = [log["round"] for log in logs if log["id"] == "Rat"]
                    if 5 in alive_at:
                        self.assertTrue(all(log.get("absent") for log in logs
                                            if log["id"] == "Rat" and log["round"] >= 5))
                    for log in logs:
                        for e in log["events"]:
                            if "target_id" in e:
                                targeted.add((log["id"], e["target_id"]))
        # The summoned creature attacks a campaign actor, and Arik takes the
        # caster as a target of its own; the casting both completes and fails.
        self.assertTrue({("Rat", "Arik"), ("Arik", "Evoker")} <= targeted, targeted)
        self.assertEqual(states, {"active", "failed"})


try:
    import kernel_bridge as bridge
    from test_native_combat import NATIVE, kernel
except ImportError:  # pragma: no cover
    NATIVE = False


def dumps(x):
    return json.dumps(x, sort_keys=True)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    def test_the_kernel_turn_matches_in_every_pit_mode(self):
        exe = kernel()
        for mode in MODES:
            for seed in range(3):
                start = taped(state(mode, seed), choose, LIMIT)
                a, b = copy.deepcopy(start), copy.deepcopy(start)
                with bridge.native(exe, "replay"):
                    for _ in range(LIMIT):
                        if a["winner"] is not None:
                            break
                        plan = choose(a)
                        a, la = r.step(a, plan)
                        b, lb = bridge.turn(b, plan)
                        with self.subTest(mode=mode, seed=seed, turn=la["id"], round=la["round"]):
                            self.assertEqual(dumps(la), dumps(lb))
                            self.assertEqual(dumps(a), dumps(b))
                self.assertEqual(b["cursor"], len(start["tape"]), (mode, seed))


if __name__ == "__main__":
    unittest.main()
