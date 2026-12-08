"""MM1 Celestial and Fiendish templates on a summoned creature.

The template files in ``examples/characters/templates`` carry a SHA-256 of
their "Creating a ... creature" span in the local MM1 extraction; the
fiendish file also pins MM1's sample Fiendish Dire Rat, which is the
Summon Monster I dire rat with the template applied. ``Receipts`` re-derives
both where the extraction exists and is skipped otherwise.

``Encounter`` summons the fiendish dire rat with the control evoker and has a
second evoker cast at it: rays and missiles roll against its spell
resistance 6, and its cold resistance 5 reduces each cold packet. The same
turns run on the kernel on the reference's dice where cargo is available.
"""

import copy
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import characters, creature_templates as ct, monster_lookup, roster as r  # noqa: E402
import statblock_receipt  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
RAT = CONTROLS / "dire-rat.json"
DODGE = dict(value=0, label="template fixture: the dire rat has no sourced hybrid Dodge")


def fiendish_rat():
    return ct.apply("fiendish", RAT, hd=1, kind="animal", alignment="neutral")


class Template(unittest.TestCase):
    def test_fiendish_dire_rat_matches_the_mm1_sample(self):
        report, options = fiendish_rat()
        self.assertTrue(report["ready"], report["errors"])
        card = report["card"]
        expected = ct.load("fiendish")["sample"]["expected"]
        self.assertEqual(options, {"darkvision": expected["darkvision"]})
        for key in ("hp", "ac", "touch", "sr", "resistance", "saves", "initiative"):
            self.assertEqual(card[key], expected[key], key)
        self.assertEqual(card["name"], "Fiendish Dire Rat")
        self.assertIn("ef8b31ed1453a759c9ad04fc7dce266432292c9840572f55c383660a348a9dec", card["source"])
        # The bite is the base creature's; nothing is recalculated.
        base = characters.compile_files([RAT])
        self.assertEqual(report["rules"]["Bite"], base["rules"]["Bite"])
        self.assertTrue(any(x.startswith("Smite Good (1/day, +1 damage") for x in card["omitted"]))

    def test_celestial_dire_rat(self):
        report, options = ct.apply("celestial", RAT, hd=1, kind="animal", alignment="neutral")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["card"]["resistance"], {"acid": 5, "cold": 5, "electricity": 5})
        self.assertEqual((report["card"]["sr"], options["darkvision"]), (6, 60))
        self.assertTrue(any(x.startswith("Smite Evil") for x in report["card"]["omitted"]))

    def test_better_existing_value_is_kept(self):
        t = ct.load("fiendish")
        base = dict(name="X", source="s", sr=12, resistance={"fire": "immune", "cold": 10, "acid": 3})
        patch = ct.overlay(t, base, hd=2, kind="humanoid", alignment="neutral evil")
        self.assertEqual(patch["sr"], 12)
        self.assertEqual(patch["resistance"], {"fire": "immune", "cold": 10, "acid": 3})
        self.assertEqual(ct.overlay(t, dict(name="X", source="s"), hd=3, kind="vermin",
                                    alignment="chaotic neutral")["sr"], 8)

    def test_refusals(self):
        t = ct.load("fiendish")
        base = dict(name="X", source="s")
        for kwargs, reason in [
            (dict(hd=4, kind="animal", alignment="neutral"), "damage reduction 5/magic is not modelled"),
            (dict(hd=12, kind="animal", alignment="neutral"), "damage reduction 10/magic is not modelled"),
            (dict(hd=0, kind="animal", alignment="neutral"), "whole Hit Dice"),
            (dict(hd=1, kind="undead", alignment="neutral"), "cannot apply to a undead"),
            (dict(hd=1, kind="animal", alignment="lawful good"), "cannot apply to a lawful good"),
        ]:
            with self.subTest(**kwargs), self.assertRaisesRegex(ValueError, reason):
                ct.overlay(t, base, **kwargs)
        with self.assertRaisesRegex(ValueError, "cannot apply to a ooze"):
            ct.overlay(ct.load("celestial"), base, hd=1, kind="ooze", alignment="neutral")
        with self.assertRaisesRegex(ValueError, "cannot apply to a chaotic evil"):
            ct.overlay(ct.load("celestial"), base, hd=1, kind="animal", alignment="chaotic evil")


def encounter(seed):
    evoker = characters.compile_files([CONTROLS / "evoker.json"])
    rat, options = fiendish_rat()
    state = r.start(
        [evoker, rat, copy.deepcopy(evoker)],
        [dict(id="Evoker", team="a", position=[0, 0, 0]),
         dict(id="Rat", team="a", position=[10, 0, 0], summoned_by="Evoker", dodge_override=DODGE, **options),
         dict(id="Foe", team="b", position=[30, 0, 0])],
        seed, scoped=True,
    )
    state["order"] = [0, 1, 2]
    state["units"][2]["native"]["hp"] = 1000
    return state


# The evoker summons; once the rat is present the foe rays it, then fires missiles.
PLANS = [dict(main="Summon Monster I"), {}, {}, {}, {},
         dict(main="Ray of Frost", target="Rat"), {}, {}, dict(main="Magic Missile", target="Rat")]


def play(state, step):
    logs = []
    for plan in PLANS:
        if state["winner"] is not None:
            break
        state, log = step(state, plan)
        logs.append(log)
    return state, logs


class Encounter(unittest.TestCase):
    def test_spell_resistance_and_cold_resistance_apply_to_the_summoned_rat(self):
        reached = set()
        for seed in range(40):
            state, logs = play(encounter(seed), r.step)
            self.assertEqual(state["summons"]["Rat"]["state"], "active")
            foe = [log for log in logs if log["id"] == "Foe" and log["round"] >= 2]
            for log in foe:
                checks = [e for e in log["events"] if "sr" in e]
                # A ray checks spell resistance only once it hits.
                missed = any(e.get("result") == "MISS (chassis)" for e in log["events"])
                self.assertEqual(len(checks), 0 if missed else 1)
                if missed:
                    reached.add("ray missed")
                    continue
                check = checks[0]
                self.assertEqual((check["sr"], check["cl"]), (6, 3))
                passed = check["roll"] + 3 >= 6
                reached.add(("sr", passed))
                hits = [e for e in log["events"] if e.get("base_packet", {}).get("kind") == "cold"]
                for hit in hits:
                    packet = hit["base_packet"]
                    self.assertEqual(packet["applied"], max(0, packet["raw"] - 5))
                    reached.add(("cold", packet["applied"] > 0))
                missiles = [e for e in log["events"] if e.get("effect") == "energy" and e.get("target") == 1]
                if log["round"] == 3:
                    self.assertEqual(len(missiles), 2 if passed else 0)
                elif not passed:
                    self.assertEqual(hits, [])
        self.assertIn(("sr", False), reached)
        self.assertIn(("sr", True), reached)
        self.assertIn(("cold", False), reached)


@unittest.skipUnless(os.path.isdir(monster_lookup.DEFAULT_BESTIARY), "local MM1 extraction unavailable")
class Receipts(unittest.TestCase):
    def test_template_spans_match_the_local_extraction(self):
        for name in ("celestial", "fiendish"):
            t = ct.load(name)
            with self.subTest(name):
                self.assertEqual(ct.receipt(t), t["source"]["sha256"])

    def test_sample_stat_block_matches(self):
        sample = ct.load("fiendish")["sample"]
        got = statblock_receipt.receipt(sample["name"], "MM1")
        self.assertEqual(got["sha256"], sample["combat_sha256"])


try:
    import kernel_bridge as bridge
    from test_native_combat import NATIVE, kernel
except ImportError:  # pragma: no cover
    NATIVE = False


def dumps(x):
    return json.dumps(x, sort_keys=True)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    def test_the_kernel_turn_matches_on_the_reference_dice(self):
        exe = kernel()
        for seed in range(8):
            reference, logs = play(encounter(seed), r.step)
            tape = [list(d) for log in logs for d in log["dice"]]
            a = encounter(seed)
            a["tape"], a["cursor"] = copy.deepcopy(tape), 0
            b = copy.deepcopy(a)
            with bridge.native(exe, "replay"):
                for plan in PLANS:
                    if a["winner"] is not None:
                        break
                    a, la = r.step(a, plan)
                    b, lb = bridge.turn(b, plan)
                    with self.subTest(seed=seed, turn=la["id"], round=la["round"]):
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
            self.assertEqual(b["cursor"], len(tape))


if __name__ == "__main__":
    unittest.main()
