"""Independent ordinary, caster and summon controls (roadmap Phase 6).

Each fixture compiles from its own sheet file under
``examples/characters/controls`` and fights in the shared roster without any
Arik, Rilvyr, Retsu or dragon code. The hobgoblin and dire rat sheets carry a
SHA-256 of the "Hit Dice" to "Saves" span of the local MM1 extraction. The
evoker is a constructed control, labelled as such on its sheet.
"""

import copy
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]
import characters, monster_lookup, roster as r  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def sheet(name):
    report = characters.compile_files([CONTROLS / f"{name}.json"])
    assert report["ready"], report["errors"]
    return report


HOB, RAT, EVOKER = sheet("hobgoblin-warrior"), sheet("dire-rat"), sheet("evoker")


def attacks(log):
    return [e for e in log["events"] if "attacker" in e]


class Ordinary(unittest.TestCase):
    def duel(self, seed):
        state = r.start(
            [HOB, copy.deepcopy(HOB)],
            [dict(id="H1", team="a", position=[0, 0, 0]), dict(id="H2", team="b", position=[5, 0, 0])],
            seed,
            scoped=True,
        )
        turns = 0
        while state["winner"] is None:
            self.assertLess(turns, 200)
            before = [u["native"]["hp"] for u in state["units"]]
            state, log = r.step(state, {})
            turns += 1
            swings = attacks(log)
            # One standard longsword attack per turn: +2 against AC 15.
            self.assertEqual(len(swings), 1)
            swing = swings[0]
            self.assertEqual((swing["to_hit_mod"], swing["target_ac"]), (2, 15))
            dealt = sum(b - u["native"]["hp"] for b, u in zip(before, state["units"]))
            if swing["damage_dealt"]:
                # 1d8+1, doubled on a confirmed 19-20; the hybrid Fury roll on
                # maxed base dice adds its own recorded bonus.
                self.assertTrue(2 <= swing["raw_damage_before_dr"] <= 9, swing)
                self.assertEqual(swing["multiplier"], 2 if swing["confirmed_crit"] else 1)
                fury = swing.get("fury", {}).get("bonus_damage", 0)
                self.assertEqual(dealt, swing["damage_dealt"] + fury)
            else:
                self.assertEqual(dealt, 0)
        loser = next(u for u in state["units"] if u["native"]["hp"] <= 0)
        self.assertLessEqual(loser["native"]["hp"], 0)
        return state["winner"]

    def test_symmetric_duels_end_and_both_sides_win(self):
        winners = [self.duel(seed) for seed in range(40)]
        self.assertEqual(set(winners), {"a", "b"})


class Caster(unittest.TestCase):
    def fight(self, gap=20, seed=4):
        state = r.start(
            [EVOKER, HOB],
            [dict(id="Evoker", team="a", position=[0, 0, 0]),
             dict(id="Hob", team="b", position=[gap, 0, 0])],
            seed,
            scoped=True,
        )
        state["order"] = [0, 1]
        state["units"][1]["native"]["hp"] = 1000
        return state

    def test_magic_missile_spends_a_slot_and_fires_two_missiles(self):
        state = self.fight()
        after, log = r.step(state, dict(main="Magic Missile"))
        missiles = [e["value"] for e in log["events"] if e.get("effect") == "energy"]
        self.assertEqual(len(missiles), 2)  # caster level 3
        self.assertTrue(all(2 <= v <= 5 for v in missiles), missiles)
        self.assertEqual(1000 - after["units"][1]["native"]["hp"], sum(missiles))
        self.assertEqual(after["units"][0]["left"]["slot1"], 2)

    def test_exhausted_slots_reject_without_changing_state(self):
        state = self.fight()
        state["units"][0]["left"]["slot1"] = 0
        frozen = copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError, "insufficient resources"):
            r.step(state, dict(main="Magic Missile"))
        self.assertEqual(state, frozen)

    def test_ray_of_frost_range_and_cantrip_pool(self):
        state = self.fight(gap=30)
        after, log = r.step(state, dict(main="Ray of Frost"))
        self.assertEqual(attacks(log)[0]["to_hit_mod"], 3)
        self.assertEqual(after["units"][0]["left"]["cantrip"], 3)
        state = self.fight(gap=31)
        with self.assertRaisesRegex(ValueError, "profile range"):
            r.step(state, dict(main="Ray of Frost"))


class Summon(unittest.TestCase):
    def encounter(self, seed=4, rat=True, gap=30):
        sheets = [EVOKER] + ([RAT] if rat else []) + [HOB]
        actors = [dict(id="Evoker", team="a", position=[0, 0, 0])]
        if rat:
            actors.append(dict(id="Rat", team="a", position=[gap - 5, 0, 0], summoned_by="Evoker"))
        actors.append(dict(id="Hob", team="b", position=[gap, 0, 0]))
        state = r.start(sheets, actors, seed, scoped=True)
        return state

    def test_summoned_creature_follows_its_caster_in_order(self):
        for seed in range(10):
            order = self.encounter(seed)["order"]
            self.assertEqual(order.index(1), order.index(0) + 1)

    def test_arrival_action_and_duration(self):
        state = self.encounter()
        state["order"] = [0, 1, 2]
        state["units"][2]["native"]["hp"] = 1000
        presence = {}
        for k in range(18):
            plan = dict(main="Summon Monster I") if k == 0 else {}
            state, log = r.step(state, plan)
            if log["id"] == "Rat":
                presence[log["round"]] = not log.get("absent") and len(attacks(log)) == 1
            if k == 0:
                self.assertEqual(state["units"][0]["left"]["slot1"], 2)
                self.assertIn(dict(actor=0, summoning="Rat", arrives=2), log["events"])
        # Casting time 1 round, 1 round per level at caster level 3.
        self.assertEqual(presence, {1: False, 2: True, 3: True, 4: True, 5: False, 6: False})
        self.assertEqual(state["summons"]["Rat"], {
            "by": "Evoker", "state": "active", "rule": "Summon Monster I", "from": 2,
            "duration": 3, "until": 5,
        })

    def test_expired_summon_does_not_keep_its_side_in_the_fight(self):
        state = self.encounter()
        state["order"] = [0, 1, 2]
        state["units"][2]["native"]["hp"] = 1000
        state, _ = r.step(state, dict(main="Summon Monster I"))
        for _ in range(3):
            state, _ = r.step(state, {})
        # Round 2: the casting completed on the evoker's turn. The caster then
        # falls; the active rat alone keeps side "a" in the encounter.
        self.assertEqual(state["summons"]["Rat"]["state"], "active")
        state["units"][0]["native"]["hp"] = -5
        rounds = []
        while state["winner"] is None:
            state, log = r.step(state, {})
            if log["id"] == "Rat" and not log.get("absent"):
                rounds.append(log["round"])
        self.assertEqual(rounds, [2, 3, 4])
        self.assertEqual(state["winner"], "b")

    def test_disabled_caster_loses_the_casting(self):
        state = self.encounter()
        state["order"] = [0, 1, 2]
        state, _ = r.step(state, dict(main="Summon Monster I"))
        state["units"][0]["mods"].append(
            dict(stat="skip", value=1, group="test.halt", until="end", expiry=99)
        )
        for _ in range(2):
            state, _ = r.step(state, {})
        state, log = r.step(state, {})
        self.assertIn(dict(actor=0, summon_failed="Rat"), log["events"])
        state, log = r.step(state, {})
        self.assertTrue(log.get("absent"))
        self.assertEqual(state["summons"]["Rat"]["state"], "failed")

    def wounded_casting(self, concentration):
        """Cast adjacent to the hobgoblin and let it attack before completion."""
        for seed in range(60):
            state = self.encounter(seed, gap=5)
            state["order"] = [0, 1, 2]
            state["actors"][0]["spells"]["Summon Monster I"]["concentration"] = concentration
            state["units"][0]["native"]["hp"] = 100
            state, _ = r.step(state, dict(main="Summon Monster I"))
            state, _ = r.step(state, {})
            state, log = r.step(state, {})
            checks = [e for e in log["events"] if "concentration" in e]
            if checks:
                return state, log, checks
        self.fail("no seed produced a hit during the casting")

    def test_damage_during_the_casting_needs_concentration(self):
        state, log, checks = self.wounded_casting(-100)
        damage = 100 - state["units"][0]["native"]["hp"]
        self.assertEqual(checks[0]["dc"], 10 + damage + 1)
        self.assertIn(dict(actor=0, summon_failed="Rat", reason="concentration"), log["events"])
        state, log = r.step(state, {})
        self.assertNotIn("summoned", str(log["events"]))
        self.assertEqual(state["summons"]["Rat"]["state"], "failed")
        self.assertEqual(state["units"][0]["left"]["slot1"], 2)  # the slot stays spent

        state, log, checks = self.wounded_casting(100)
        self.assertEqual(state["summons"]["Rat"]["state"], "casting")
        state, log = r.step(state, {})
        self.assertEqual(state["summons"]["Rat"]["state"], "active")

    def test_rejections_leave_state_unchanged(self):
        cases = [
            (self.encounter(), dict(main="Summon Monster I", move=[5, 0, 0]),
             "full-round casting excludes movement"),
            (self.encounter(rat=False), dict(main="Summon Monster I"),
             "no declared creature to summon"),
        ]
        used = self.encounter()
        used["order"] = [0, 1, 2]
        used, _ = r.step(used, dict(main="Summon Monster I"))
        used, _ = r.step(used, {})
        used, _ = r.step(used, {})
        cases.append((used, dict(main="Summon Monster I"), "no declared creature to summon"))
        for state, plan, reason in cases:
            with self.subTest(reason=reason):
                state["order"] = [0] + [k for k in state["order"] if k]
                state["index"] = state["index"] - state["index"] % len(state["order"])
                frozen = copy.deepcopy(state)
                with self.assertRaisesRegex(ValueError, re.escape(reason)):
                    r.step(state, plan)
                self.assertEqual(state, frozen)

    def test_start_rejects_invalid_summoners(self):
        actors = [
            dict(id="Hob", team="a", position=[0, 0, 0]),
            dict(id="Rat", team="a", position=[5, 0, 0], summoned_by="Hob"),
            dict(id="Foe", team="b", position=[20, 0, 0]),
        ]
        with self.assertRaisesRegex(ValueError, "summoner has no summoning rule"):
            r.start([HOB, RAT, copy.deepcopy(HOB)], actors, 1, scoped=True)
        actors[0]["id"], actors[1]["summoned_by"] = "Evoker", "Evoker"
        actors[2]["team"] = "a"
        actors.append(dict(id="Other", team="b", position=[40, 0, 0]))
        actors[1]["team"] = "b"
        with self.assertRaisesRegex(ValueError, "invalid summoner"):
            r.start([EVOKER, RAT, HOB, copy.deepcopy(HOB)], actors, 1, scoped=True)


class Interruption(unittest.TestCase):
    """Spell interruption by opportunity and by Ready (the Retsu round-seven
    exchange) on independent sheets, without scenario bundles."""

    def duel(self, seed, opportunity="auto", hob_first=True, gap=5):
        hob = dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"])
        if not hob_first:
            hob["flat_footed"] = True  # declared: it has not acted yet
        if opportunity:
            hob["opportunity"] = opportunity
        state = r.start(
            [EVOKER, HOB], [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30), hob],
            seed, scoped=True,
        )
        state["order"] = [1, 0] if hob_first else [0, 1]
        for u in state["units"]:
            u["native"]["hp"] = 60
        return state

    def cast(self, state, plan=None):
        before = state["units"][0]["native"]["hp"]
        state, log = r.step(state, plan or dict(main="Magic Missile"))
        checks = [e for e in log["events"] if "concentration" in e]
        missiles = [e["value"] for e in log["events"] if e.get("effect") == "energy"]
        return state, log, before - state["units"][0]["native"]["hp"], checks, missiles

    def test_automatic_profile_is_the_single_melee_weapon(self):
        self.assertEqual(self.duel(0)["actors"][1]["opportunity"], "Longsword")
        two = copy.deepcopy(HOB)
        two["rules"]["Spare"] = copy.deepcopy(two["rules"]["Longsword"])
        with self.assertRaisesRegex(ValueError, "exactly one ordinary melee profile"):
            r.start([EVOKER, two], [dict(id="E", team="a", position=[0, 0, 0]),
                                    dict(id="H", team="b", position=[5, 0, 0], opportunity="auto")],
                    0, scoped=True)

    def test_casting_in_a_threatened_square_risks_the_spell(self):
        outcomes = set()
        for seed in range(40):
            state, _ = r.step(self.duel(seed), dict(main="pass"))
            after, log, damage, checks, missiles = self.cast(state)
            self.assertEqual(log["events"][1]["opportunity_attack"], "Longsword")
            if dict(cancelled="Magic Missile", actor=0, reason="opportunity") in log["events"]:
                # A hybrid critical disabled the caster before the casting began.
                self.assertTrue(after["units"][0]["native"]["incapacitated"])
                self.assertEqual(after["units"][0]["left"]["slot1"], 3)
                continue
            self.assertEqual(after["units"][0]["left"]["slot1"], 2)  # spent either way
            if not damage:
                self.assertEqual((checks, len(missiles)), ([], 2))
                outcomes.add("unhurt")
                continue
            self.assertEqual(checks[0]["dc"], 10 + damage + 1)
            if checks[0]["concentration"] >= checks[0]["dc"]:
                self.assertEqual(len(missiles), 2)
                outcomes.add("kept")
            else:
                self.assertEqual(missiles, [])
                self.assertIn(dict(actor=0, cancelled="Magic Missile", reason="concentration"),
                              log["events"])
                self.assertEqual(after["units"][1]["native"]["hp"], 60)
                outcomes.add("lost")
        self.assertEqual(outcomes, {"unhurt", "kept", "lost"})

    def test_flat_footed_threat_and_undeclared_profile_do_not_provoke(self):
        for state in (self.duel(7, hob_first=False), self.duel(7, opportunity=None)):
            if state["order"] == [1, 0]:
                state, _ = r.step(state, dict(main="pass"))
            _, log, damage, checks, missiles = self.cast(state)
            self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
            self.assertEqual((damage, checks, len(missiles)), (0, [], 2))

    def test_readied_attack_interrupts_the_casting(self):
        outcomes = set()
        ready = dict(ready=dict(against="Evoker", when="Magic Missile", action="Longsword",
                                within=5))
        for seed in range(40):
            # Ten feet apart: no threat until the evoker's five-foot step.
            state, _ = r.step(self.duel(seed, opportunity=None, gap=10), ready)
            after, log, damage, checks, missiles = self.cast(
                state, dict(main="Magic Missile", move=[5, 0, 0]))
            interrupt = [e["interrupt"] for e in log["events"] if "interrupt" in e]
            self.assertEqual(interrupt[0]["before"], "Evoker")
            self.assertEqual(after["held"], {})
            if dict(cancelled="Magic Missile", actor=0) in log["events"]:
                self.assertTrue(after["units"][0]["native"]["incapacitated"])
                self.assertEqual(after["units"][0]["left"]["slot1"], 3)
                continue
            self.assertEqual(after["units"][0]["left"]["slot1"], 2)
            if damage and checks[0]["concentration"] < checks[0]["dc"]:
                self.assertEqual(missiles, [])
                outcomes.add("lost")
            else:
                self.assertEqual(len(missiles), 2)
                outcomes.add("kept" if damage else "unhurt")
        self.assertEqual(outcomes, {"unhurt", "kept", "lost"})


class MovementTrigger(unittest.TestCase):
    """Ready against movement fires where the mover first comes in range."""

    def held(self, seed, hp=60, within=5):
        state = r.start(
            [EVOKER, HOB],
            [dict(id="Evoker", team="a", position=[0, 4, 0], speed=30),
             dict(id="Hob", team="b", position=[10, 0, 0], speed=30, standard=["Longsword"])],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        state["units"][0]["native"]["hp"] = hp
        state, _ = r.step(state, dict(
            ready=dict(against="Evoker", when="@move", action="Longsword", within=within)))
        return state

    def test_passing_through_range_triggers_mid_segment(self):
        # The straight move ends 10.8 ft away, but crosses 5 ft at x = 7.
        for seed in range(10):
            state = self.held(seed)
            after, log = r.step(state, dict(move=[20, 4, 0]))
            interrupts = [e["interrupt"] for e in log["events"] if "interrupt" in e]
            self.assertEqual(interrupts, [dict(actor="Hob", before="Evoker", event="@move",
                                               ordinary=False)])
            self.assertEqual(len([e for e in log["events"] if "attacker" in e]), 1)
            self.assertEqual(after["held"], {})
            if after["units"][0]["native"]["hp"] > 0:
                self.assertEqual(after["actors"][0]["position"], [20, 4, 0])

    def test_out_of_range_path_does_not_trigger(self):
        state = self.held(0, within=5)
        state["actors"][0]["position"] = [0, 6, 0]
        after, log = r.step(state, dict(move=[20, 6, 0]))
        self.assertFalse(any("interrupt" in e for e in log["events"]))
        self.assertIn("Hob", after["held"])

    def test_disabled_mover_stops_where_it_was_struck(self):
        for seed in range(30):
            after, log = r.step(self.held(seed, hp=1), dict(move=[20, 4, 0]))
            if after["units"][0]["native"]["hp"] <= 0:
                self.assertEqual(after["actors"][0]["position"], [7.0, 4.0, 0.0])
                self.assertIn(dict(cancelled="@move", actor=0), log["events"])
                return
        self.fail("no seed dropped the mover")


class Sensing(unittest.TestCase):
    """Independent sensing of an unseen attacker (DMG 3.5 p.296), no referee
    edits to the perceived lists."""

    def unseen(self, seed, reach=5):
        state = r.start(
            [EVOKER, HOB],
            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
             dict(id="Hob", team="b", position=[5, 0, 0], speed=30, invisible=True, reach=reach)],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        for u in state["units"]:
            u["native"]["hp"] = 60
        return state

    def struck(self, reach=5):
        """(state after the hobgoblin's turn, its strike) for each seed."""
        for seed in range(40):
            state, log = r.step(self.unseen(seed, reach), {})
            yield state, log, next(e for e in log["events"] if "attacker" in e)

    def test_a_hit_pinpoints_the_attacker_and_a_miss_does_not(self):
        outcomes = set()
        for state, log, strike in self.struck():
            fixes = [e for e in log["events"] if "pinpointed" in e]
            if strike["hit_chassis"] and not strike.get("defended"):
                self.assertEqual(fixes[0]["position"], [5, 0, 0])
                self.assertEqual(r.awareness(state, "Evoker")["pinpointed"], {"Hob": [5, 0, 0]})
                outcomes.add("fixed")
            else:
                self.assertEqual(fixes, [])
                with self.assertRaisesRegex(ValueError, "target unavailable"):
                    r.step(state, dict(main="Quarterstaff", target="Hob"))
                outcomes.add("unfixed")
        self.assertEqual(outcomes, {"fixed", "unfixed"})

    def test_pinpointed_target_is_attacked_through_total_concealment(self):
        rolled = False
        for state, _, strike in self.struck():
            # A confirmed crit can cost the evoker its turn; skip those.
            if not strike["hit_chassis"] or strike.get("defended") or strike["confirmed_crit"]:
                continue
            # Never chosen automatically: an undeclared turn has no target.
            _, log = r.step(state, {})
            self.assertFalse(any("attacker" in e for e in log["events"]))
            _, log = r.step(state, dict(main="Quarterstaff", target="Hob"))
            swing = next(e for e in log["events"] if "attacker" in e)
            checks = [e for e in log["events"] if "concealment" in e]
            if swing["hit_chassis"]:
                self.assertEqual(checks[0]["concealment"], 50)
                rolled = True
            else:
                self.assertEqual(checks, [])
        self.assertTrue(rolled)

    def test_the_fix_ends_when_the_attacker_moves(self):
        for state, _, strike in self.struck():
            if strike["hit_chassis"] and not strike.get("defended") and not strike["confirmed_crit"]:
                break
        # Next round the hobgoblin steps away instead of attacking.
        state, _ = r.step(state, dict(main="pass"))
        state, _ = r.step(state, dict(move=[5, 5, 0], main="pass"))
        self.assertEqual(r.awareness(state, "Evoker")["pinpointed"], {})
        with self.assertRaisesRegex(ValueError, "target unavailable"):
            r.step(state, dict(main="Quarterstaff", target="Hob"))

    def test_reach_gives_only_the_general_location(self):
        for state, log, strike in self.struck(reach=10):
            if strike["hit_chassis"] and not strike.get("defended"):
                self.assertIn(dict(actor=0, sensed="Hob", located=False, source=r.SENSING_SOURCE),
                              log["events"])
                self.assertEqual(r.awareness(state, "Evoker"),
                                 dict(located={"Evoker": [0, 0, 0]}, pinpointed={},
                                      direction={}, unlocated=["Hob"]))
                return
        self.fail("no seed produced a hit")


import sensing_receipt  # noqa: E402


@unittest.skipUnless(sensing_receipt.DEFAULT.is_file(), "local DMG extraction not available")
class SensingReceipts(unittest.TestCase):
    def test_pinned_spans_match_the_local_extraction(self):
        import json

        pins = json.loads(sensing_receipt.PINS.read_text(encoding="utf8"))
        self.assertEqual(sensing_receipt.receipts(), pins)


@unittest.skipUnless(
    os.path.isdir(monster_lookup.DEFAULT_BESTIARY), "local MM1 extraction not available"
)
class StatBlockReceipts(unittest.TestCase):
    def test_sheet_receipts_match_the_local_extraction(self):
        import statblock_receipt

        for name, report, monster in (
            ("hobgoblin-warrior", HOB, "Hobgoblin, 1st-Level Warrior"),
            ("dire-rat", RAT, "Dire Rat"),
        ):
            for part in ("combat", "skills"):
                receipt = statblock_receipt.receipt(monster, "MM1", part=part)
                self.assertIn(f"p.{receipt['page']}", report["card"]["source"], name)
                self.assertIn(receipt["sha256"], report["card"]["source"], name)


if __name__ == "__main__":
    unittest.main()
