"""Play source-bound Fettered powers through the roster resolver."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import codex_wh40krp, translated
from test_characters import card


OW = "Only War — Core Rulebook (WH40K Roleplay)"
BC = "Black Crusade — Core Rulebook (WH40K Roleplay)"
RT = "Rogue Trader — Core Rulebook (WH40K Roleplay)"
NAVIS = "Rogue Trader — The Navis Primer (WH40K Roleplay)"
CAST = {"main": "Cast", "swift": "pass", "target": "Guard"}


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class PsychicFocus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, name, book, rating, tape, *, armour=5, toughness=45, gap=30, fatigue=0, source_target=None,
                agility=None, warp_warded=False):
        caster = card("Psyker", hp=60, characteristics={"wp": 55}, abilities={
            "Cast": {"translated_focus": name, "book": book, "params": {"psy_rating": rating}},
        })
        self.assertTrue(caster["ready"], caster["errors"])
        expected = armour if type(armour) is int else armour["body"]
        suit = {"points": armour}
        if isinstance(armour, dict):
            suit["table"] = "40k"
        if warp_warded:
            suit["warp_warded"] = True
        if source_target is None:
            guard, _ = fight.sheet("hobgoblin", {})
            guard["card"].update(hp=100, max_hp=100, characteristics={"t": toughness},
                                 dr=expected + 3, armour=suit)
            if agility is not None:
                guard["card"]["characteristics"].update(ag=agility, s=50)
        else:
            guard, _ = codex_wh40krp.creature_report(source_target, reviewed=True)
            self.assertTrue(guard["ready"], guard["errors"])
            # The tapes script the psychic hit alone, not the caster's Fear
            # test (abilities.Turn.fear_upkeep).
            guard["card"].pop("fear", None)
        actors = [dict(id="Psyker", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[gap, 0, 0])]
        state = fight.r.start([caster, guard], actors, 0, scoped=True)
        state["units"][1]["fatigue"] = fatigue
        state.update(order=[0, 1], tape=tape, cursor=0)
        return state

    def both(self, state, plan=CAST):
        native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(native, fight.r.step(copy.deepcopy(state), plan))
        return native

    @staticmethod
    def observed(log):
        check = next(e for e in log["events"] if e.get("kind") == "focus_power")
        hits = [e for e in log["events"] if "focus_hit" in e]
        return check, hits

    def test_assail_and_two_force_bolt_editions_keep_their_distinct_focus_modifiers(self):
        for name, book, rating, face, target, raw, pen, dr, hp in (
            ("Assail", OW, 5, 61, 80, 12, 2, 6, 94),
            ("Force Bolt", BC, 2, 41, 70, 14, 0, 8, 94),
            ("Force Bolt", RT, 2, 32, 60, 14, 0, 8, 94),
        ):
            with self.subTest(name=name, book=book):
                rolls = [[100, face], [10, 2], [10, 4]]
                state = self.fixture(name, book, rating, rolls)
                final, log = self.both(state)
                check, [hit] = self.observed(log)
                self.assertEqual(check["target_number"], target)
                self.assertEqual((hit["focus_hit"], hit["kind"], hit["pen"], hit["dr"]), (raw, "impact", pen, dr))
                self.assertEqual(final["units"][1]["native"]["hp"], hp)
                self.assertEqual(log["dice"], rolls)
                self.assertFalse(final["units"][1].get("prone", False))

    def test_bolt_of_change_rolls_effective_rating_dice_and_leaves_non_armour_dr(self):
        tape = [[100, 31]] + [[10, n] for n in range(1, 7)]
        state = self.fixture("Bolt of Change", BC, 5, tape)
        final, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertEqual((hit["focus_hit"], hit["kind"], hit["pen"], hit["points"], hit["dr"]), (21, "energy", 9, 0, 3))
        self.assertTrue(hit["felling_unresolved"])
        self.assertEqual(final["units"][1]["native"]["hp"], 82)
        self.assertEqual(log["dice"], tape)

    def test_felling_is_capped_and_only_removes_sourced_unnatural_toughness(self):
        tape = [[100, 31]] + [[10, n] for n in range(1, 7)]
        cases = (("flayed one", 14, 4, 3, 5, 16), ("apostate paragon", 12, 1, 1, 4, 17))
        for name, record_dr, unnatural, removed, other_dr, damage in cases:
            with self.subTest(name=name):
                state = self.fixture("Bolt of Change", BC, 5, tape,
                                     source_target="wh40krp_adversary|black crusade core rulebook|" + name)
                card = state["sheets"][1]["card"]
                trait = card["unnatural_toughness"]
                self.assertEqual((card["dr"], trait["bonus"], trait["source"]), (record_dr, unnatural, card["source"]))
                original = state["units"][1]["native"]["hp"]
                final, log = self.both(state)
                _, [hit] = self.observed(log)
                self.assertEqual((hit["felling"], hit["unnatural_toughness_reduced"], hit["dr"]), (3, removed, other_dr))
                self.assertEqual(final["units"][1]["native"]["hp"], original - damage)
                self.assertEqual(final["sheets"][1]["card"]["dr"], record_dr)
                self.assertEqual(final["units"][1]["native"]["dr"], record_dr)

    def test_old_focus_packet_still_replays_with_unmodified_soak(self):
        tape = [[100, 31]] + [[10, n] for n in range(1, 7)]
        state = self.fixture("Bolt of Change", BC, 5, tape,
                             source_target="wh40krp_adversary|black crusade core rulebook|flayed one")
        packet = state["sheets"][0]["rules"]["Cast"]["effects"][0]["effects"][0]
        del packet["ffg_hit"]["felling"]
        del packet["ffg_hit"]["psychic"]
        trace, final, initial = fight.combat_log.record(state, lambda *_: [CAST], limit=1, retained=True)
        self.assertEqual(final["units"][1]["native"]["hp"], state["units"][1]["native"]["hp"] - 13)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_psychic_bypass_and_felling_are_separate_on_a_composite_target(self):
        source = "wh40krp_adversary|black crusade core rulebook|ax senaea"
        tape = [[100, 31]] + [[10, n] for n in range(1, 7)] + [[100, 55]]
        state = self.fixture("Bolt of Change", BC, 5, tape, source_target=source)
        card = state["sheets"][1]["card"]
        self.assertEqual((card["characteristics"]["t"], card["dr"]), (62, 22))
        self.assertEqual(card["armour"]["points"], dict(head=0, arms=8, body=8, legs=8))
        self.assertEqual(card["unnatural_toughness"], dict(bonus=5, source=card["source"]))
        self.assertEqual(card["daemonic_toughness"], dict(bonus=3, source=card["source"]))
        final, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertEqual((hit["focus_hit"], hit["location"], hit["points"], hit["dr"]), (21, "body", 0, 8))
        self.assertEqual((hit["daemonic_toughness_bypassed"], hit["unnatural_toughness_reduced"]), (3, 3))
        self.assertEqual(final["units"][1]["native"]["hp"], state["units"][1]["native"]["hp"] - 13)
        self.assertEqual(final["units"][1]["native"]["dr"], 22)

        packet = state["sheets"][0]["rules"]["Cast"]["effects"][0]["effects"][0]["ffg_hit"]
        del packet["psychic"]
        final, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertNotIn("daemonic_toughness_bypassed", hit)
        self.assertEqual(hit["dr"], 11)
        self.assertEqual(final["units"][1]["native"]["hp"], state["units"][1]["native"]["hp"] - 10)

    def test_psychic_bypass_keeps_worn_armour_on_a_hit_without_penetration(self):
        source = "wh40krp_adversary|black crusade core rulebook|ax senaea"
        for face, location, armour, dr in ((55, "body", 8, 19), (5, "head", 0, 11)):
            with self.subTest(location=location):
                tape = [[100, 61], [10, 6], [10, 7], [100, face]]
                state = self.fixture("Force Bolt", BC, 2, tape, source_target=source)
                final, log = self.both(state)
                _, [hit] = self.observed(log)
                self.assertEqual((hit["focus_hit"], hit["location"], hit["points"], hit["dr"]), (21, location, armour, dr))
                self.assertNotIn("unnatural_toughness_reduced", hit)
                self.assertEqual(final["units"][1]["native"]["hp"], state["units"][1]["native"]["hp"] - (21 - dr))

    def test_warp_talon_keeps_body_ap_after_pen_and_bypasses_only_daemonic_rank(self):
        source = "wh40krp_adversary|black crusade tome of excess|warp talon"
        tape = [[100, 31]] + [[10, n] for n in range(1, 7)] + [[100, 55]]
        state = self.fixture("Bolt of Change", BC, 5, tape, source_target=source)
        card = state["sheets"][1]["card"]
        self.assertEqual(card["armour"]["points"], dict(head=8, arms=8, body=10, legs=8))
        self.assertEqual(card["daemonic_toughness"]["bonus"], 2)
        self.assertEqual(card["dr"], 20)
        final, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertEqual((hit["points"], hit["dr"], hit["daemonic_toughness_bypassed"],
                          hit["unnatural_toughness_reduced"]), (1, 6, 2, 3))
        # Wounds x 5 + 20 (the Critical Damage band, owner ruling 2026-12-19).
        self.assertEqual(final["units"][1]["native"]["hp"], 115)

    def test_psychic_scream_editions_keep_distinct_damage_and_armour_bypass(self):
        armour = dict(head=8, arms=11, body=5, legs=9)
        for book, warded, number, raw, kind, dr in (
            (BC, False, 50, 20, "explosive", 3),
            (BC, True, 50, 20, "explosive", 11),
            (RT, True, 70, 14, "impact", 3),
        ):
            with self.subTest(book=book, warded=warded):
                tape = [[100, number], [10, 3], [10, 5]]
                tape.append([100, 30])
                state = self.fixture("Psychic Scream", book, 5, tape, armour=armour, warp_warded=warded)
                final, log = self.both(state)
                check, [hit] = self.observed(log)
                self.assertEqual(check["target_number"], number)
                self.assertEqual((hit["focus_hit"], hit["kind"], hit["dr"], hit["points"]), (raw, kind, dr, dr - 3))
                self.assertEqual(hit.get("location"), "head" if book == BC else None)
                self.assertEqual(hit.get("armour_bypassed", False), not warded or book == RT)
                self.assertEqual(final["units"][1]["native"]["hp"], 100 - raw + dr)
                self.assertEqual(log["dice"], tape)
                kind = "shocking" if book == BC else "psychic_scream_stun"
                stun = next(e for e in log["events"] if e.get("kind") == kind)
                self.assertEqual((stun["target_number"], stun["result"]), (30, "success"))
                self.assertFalse(any(m["stat"] == "ffg_stunned" for m in final["units"][1]["mods"]))

    def test_rogue_trader_scream_counts_full_tens_and_adds_one_stunned_turn(self):
        rest = {"main": "pass", "swift": "pass"}
        for face, degrees, rounds in ((31, 0, 1), (40, 1, 2)):
            with self.subTest(roll=face):
                tape = [[100, 70], [10, 3], [10, 5], [100, face]]
                state = self.fixture("Psychic Scream", RT, 5, tape)
                final, log = self.both(state)
                stun = next(e for e in log["events"] if e.get("kind") == "psychic_scream_stun")
                self.assertEqual((stun["target_number"], stun["degrees"], stun["stunned_rounds"]), (30, degrees, rounds))
                skipped = []
                for _ in range(2 * rounds + 1):
                    final, log = self.both(final, rest)
                    if log["actor"] == 1:
                        skipped.append(log["skipped"])
                self.assertEqual(skipped, [True] * rounds + [False])
                plans = (CAST,) + (rest,) * (2 * rounds + 1)
                trace, end, initial = fight.combat_log.record(
                    state, lambda view, *_: [plans[view["index"]]], limit=len(plans), retained=True)
                self.assertFalse(any(m["stat"] == "ffg_stunned" for m in end["units"][1]["mods"]))
                self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

        legacy = self.fixture("Psychic Scream", RT, 5, [[100, 70], [10, 3], [10, 5]])
        packet = legacy["sheets"][0]["rules"]["Cast"]["effects"][0]["effects"][0]
        del packet["ffg_hit"]["stun_test"]
        trace, final, initial = fight.combat_log.record(legacy, lambda *_: [CAST], limit=1, retained=True)
        self.assertEqual(final["units"][1]["native"]["hp"], 89)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_shocking_applies_on_zero_damage_and_skips_exactly_two_target_turns(self):
        tape = [[100, 50], [10, 3], [10, 5], [100, 44], [20, 12], [6, 4]]
        state = self.fixture("Psychic Scream", BC, 5, tape, armour=25, warp_warded=True, gap=5)
        state["sheets"][0]["rules"]["Strike"] = dict(time="main", cost={}, effects=[
            dict(op="profile", accuracy=12, dice="1d6", fury=False)])
        state["sheets"][0]["card"]["policy"].append("Strike")
        pass_turn = {"main": "pass", "swift": "pass"}
        guarded_action = {"main": "Longsword", "swift": "pass", "target": "Psyker"}
        tests = (CAST, guarded_action, dict(CAST, main="Strike"), guarded_action, pass_turn, pass_turn)
        current = state
        logs = []
        for plan in tests:
            current, log = self.both(current, plan)
            logs.append(log)
            if plan is CAST:
                self.assertFalse(fight.r.Turn(copy.deepcopy(current)).helpless(1))
        shock = next(e for e in logs[0]["events"] if e.get("kind") == "shocking")
        self.assertEqual((shock["target_number"], shock["roll"], shock["stunned_rounds"]), (30, 44, 2))
        self.assertTrue(logs[1]["skipped"])
        strike = next(e for e in logs[2]["events"] if "defense_note" in e)
        self.assertIn("Stunned", strike["defense_note"])
        self.assertFalse(strike["defense_rolled"])
        self.assertTrue(logs[3]["skipped"])
        self.assertFalse(logs[5]["skipped"])
        self.assertEqual(current["units"][1]["native"]["hp"], 100)
        self.assertFalse(any(m["stat"] == "ffg_stunned" for m in current["units"][1]["mods"]))
        trace, _, initial = fight.combat_log.record(
            state, lambda view, *_: [tests[view["index"]]], limit=len(tests), retained=True)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_shocking_on_a_creature_without_characteristics_is_its_fortitude_save(self):
        # Without 40K characteristics the Toughness test is the Fortitude save
        # against DC 15 less 2 per +10 (abilities TEST_SAVE); a natural 20.
        tape = [[100, 50], [10, 3], [10, 5], [20, 20]]
        state = self.fixture("Psychic Scream", BC, 5, tape)
        del state["sheets"][1]["card"]["characteristics"]["t"]
        final, log = self.both(state)
        shock = next(e for e in log["events"] if e.get("kind") == "shocking")
        self.assertEqual((shock["save"], shock["result"]), ("fort", "success"))
        self.assertEqual(shock["dc"], 15 - shock["modifier"] * 2 // 10)
        self.assertEqual(final["units"][1]["native"]["hp"], 83)
        self.assertEqual(log["dice"], tape)

    def test_only_war_shriek_and_combustion_retain_typed_damage_and_focus_difficulty(self):
        armour = dict(head=8, arms=11, body=5, legs=9)
        for name, face, number, kind, reach in (
            ("Psychic Shriek", 70, 70, "explosive", 98),
            ("Spontaneous Combustion", 75, 80, "energy", 197),
        ):
            with self.subTest(name=name):
                tape = [[100, face], [10, 3], [10, 5], [100, 55]]
                if name == "Psychic Shriek":
                    tape.append([100, 35])
                state = self.fixture(name, OW, 5, tape, armour=armour)
                rule = state["sheets"][0]["rules"]["Cast"]
                self.assertEqual((rule["time"], rule["effects"][0]["max_range"]), ("main", reach))
                final, log = self.both(state)
                check, [hit] = self.observed(log)
                self.assertEqual(check["target_number"], number)
                self.assertEqual((hit["focus_hit"], hit["kind"], hit["location"], hit["dr"]), (24, kind, "body", 8))
                self.assertEqual(final["units"][1]["native"]["hp"], 84)
                self.assertEqual(log["dice"], tape)
                if name == "Psychic Shriek":
                    concussive = next(e for e in log["events"] if e.get("kind") == "concussive")
                    self.assertEqual((concussive["modifier"], concussive["target_number"], concussive["result"]),
                                     (-10, 35, "success"))
        with self.assertRaisesRegex(ValueError, "Psy Rating does not meet"):
            translated.compile_focus("Psychic Shriek", book=OW, psy_rating=2)

    def test_only_war_concussive_failure_skips_two_turns_and_records_prone_gap(self):
        source = "wh40krp_adversary|only war enemies of the imperium|chaos space marine"
        tape = [[100, 70], [10, 3], [10, 5], [100, 55], [100, 57]]
        state = self.fixture("Psychic Shriek", OW, 5, tape, source_target=source)
        points = dict(head=8, arms=8, body=10, legs=8)
        card = state["sheets"][1]["card"]
        self.assertEqual(card["armour"], dict(points=points, table="40k"))
        self.assertEqual((card["dr"], state["units"][1]["native"]["dr"]), (18, 18))
        final, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertEqual((hit["location"], hit["points"], hit["dr"]), ("body", 10, 18))
        concussive = next(e for e in log["events"] if e.get("kind") == "concussive")
        self.assertEqual((concussive["characteristic"], concussive["target_number"],
                          concussive["roll"], concussive["stunned_rounds"]), (48, 38, 57, 2))
        self.assertTrue(concussive["prone_check_unresolved"])
        # Wounds x 5 + 20 (the Critical Damage band, owner ruling 2026-12-19).
        self.assertEqual(final["units"][1]["native"]["hp"], 159)
        rest = {"main": "pass", "swift": "pass"}
        plans = (CAST, rest, rest, rest, rest, rest)
        trace, _, initial = fight.combat_log.record(
            state, lambda view, *_: [plans[view["index"]]], limit=len(plans), retained=True)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])
        outcomes = []
        for _ in range(5):
            final, log = self.both(final, rest)
            if log["actor"] == 1:
                outcomes.append(log["skipped"])
        self.assertEqual(outcomes, [True, True, False])

    def test_imported_only_war_chaos_marine_uses_distinct_head_protection(self):
        source = "wh40krp_adversary|only war enemies of the imperium|chaos space marine"
        tape = [[100, 69], [10, 3], [10, 5], [100, 5], [100, 38]]
        state = self.fixture("Psychic Shriek", OW, 5, tape, source_target=source)
        final, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertEqual((hit["location"], hit["points"], hit["dr"]), ("head", 8, 16))
        # Wounds x 5 + 20 (the Critical Damage band, owner ruling 2026-12-19).
        self.assertEqual(final["units"][1]["native"]["hp"], 157)

    def test_black_crusade_scream_critical_retains_the_fixed_head_location(self):
        tape = [[100, 50], [10, 3], [10, 5], [6, 5]]
        state = self.fixture("Psychic Scream", BC, 5, tape)
        state["units"][1]["native"]["hp"] = 10
        final, log = self.both(state)
        crit = next(e for e in log["events"] if "consequence" in e)
        self.assertEqual((crit["location"], crit["severity"]), ("Head", 5))
        self.assertTrue(final["units"][1]["native"]["incapacitated"])
        self.assertEqual(log["dice"], tape)

    def test_crush_only_hits_after_opposed_toughness_and_targets_body_ap(self):
        suit = dict(head=13, arms=9, body=5, legs=11)
        state = self.fixture("Crush", OW, 5, [[100, 20], [100, 47], [10, 2], [10, 4]], armour=suit)
        final, log = self.both(state)
        check, [hit] = self.observed(log)
        self.assertEqual((check["opposed_target_number"], check["winner"]), (45, 0))
        self.assertEqual((hit["location"], hit["points"], hit["dr"]), ("body", 3, 6))
        self.assertEqual(final["units"][1]["native"]["hp"], 94)
        self.assertTrue(any(e.get("result") == "missing Agility" for e in log["events"]))
        lost = self.fixture("Crush", OW, 5, [[100, 50], [100, 10]], armour=suit)
        final, log = self.both(lost)
        check, hits = self.observed(log)
        self.assertEqual(check["winner"], 1)
        self.assertEqual(hits, [])
        self.assertEqual(final["units"][1]["native"]["hp"], 100)
        self.assertFalse(any(e.get("kind") == "snare_initial" for e in log["events"]))

    def test_crush_snare_uses_failed_agility_and_exclusive_choice_to_escape(self):
        tape = [[100, 20], [100, 49], [10, 2], [10, 4], [100, 38]]
        source = "wh40krp_adversary|only war enemies of the imperium|chaos space marine"
        state = self.fixture("Crush", OW, 5, tape, source_target=source)
        stats = state["sheets"][1]["card"]["characteristics"]
        self.assertEqual((stats["t"], stats["ag"], stats["s"]), (48, 45, 51))
        snared, log = self.both(state)
        self.assertEqual(snared["units"][1]["snare"], 1)
        check = next(e for e in log["events"] if e.get("kind") == "snare_initial")
        self.assertEqual((check["target_number"], check["roll"], check["result"]), (35, 38, "failure"))
        self.assertTrue(fight.r.Turn(copy.deepcopy(snared)).helpless(1))
        for step in (fight.r.step, fight.kernel_bridge.default_step):
            with self.assertRaisesRegex(ValueError, "Snare allows only an escape attempt"):
                step(copy.deepcopy(snared), {"move": 5, "escape_snare": "s"})
        snared["tape"] += [[100, 38], [100, 38]]
        still_snared, log = self.both(snared, {"escape_snare": "ag"})
        check = next(e for e in log["events"] if e.get("kind") == "snare_escape")
        self.assertEqual((check["test"], check["target_number"], check["result"]), ("ag", 35, "failure"))
        self.assertEqual(still_snared["units"][1]["snare"], 1)
        turn, _ = self.both(still_snared, {"main": "pass", "swift": "pass"})
        released, log = self.both(turn, {"escape_snare": "s"})
        check = next(e for e in log["events"] if e.get("kind") == "snare_escape")
        self.assertEqual((check["test"], check["target_number"], check["result"]), ("s", 41, "success"))
        self.assertNotIn("snare", released["units"][1])
        self.assertFalse(fight.r.Turn(copy.deepcopy(released)).helpless(1))
        self.assertEqual(released["actors"][1]["position"], [30, 0, 0])
        state["tape"] += [[100, 38], [100, 38]]
        plans = (CAST, {"escape_snare": "ag"}, {"main": "pass", "swift": "pass"}, {"escape_snare": "s"})
        trace, final, initial = fight.combat_log.record(
            state, lambda view, *_: [plans[view["index"]]], limit=4, retained=True)
        self.assertNotIn("snare", final["units"][1])
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_crush_snare_zero_rank_still_requires_its_initial_agility_test(self):
        state = self.fixture("Crush", OW, 2, [[100, 20], [100, 47], [10, 2], [10, 4], [100, 40]],
                             agility=40)
        final, log = self.both(state)
        check = next(e for e in log["events"] if e.get("kind") == "snare_initial")
        self.assertEqual((check["snare"], check["target_number"], check["result"]), (0, 40, "success"))
        self.assertNotIn("snare", final["units"][1])

    def test_doom_barrage_caps_hits_and_navis_uses_current_fatigue_for_pen(self):
        packet = [[10, 2], [10, 4]]
        cases = (("Doombolt", BC, 3, 5, 0, 8, 0, 14),
                 ("Breathstealing Barrage", NAVIS, 5, 49, 2, 6, 1, 16))
        for name, book, rating, face, fatigue, pen, ap, damage in cases:
            with self.subTest(name=name):
                state = self.fixture(name, book, rating, [[100, face]] + packet * 2, armour=7, fatigue=fatigue)
                final, log = self.both(state)
                _, hits = self.observed(log)
                self.assertEqual([(h["pen"], h["points"], h["dr"]) for h in hits], [(pen, ap, ap + 3)] * 2)
                self.assertEqual(final["units"][1]["native"]["hp"], 100 - damage)

    def test_fettered_automatic_failure_and_exact_compiled_range(self):
        accepted = self.fixture("Assail", OW, 14, [[100, 90], [10, 2], [10, 4]])
        final, log = self.both(accepted)
        check, hits = self.observed(log)
        self.assertEqual((check["result"], len(hits), final["units"][1]["native"]["hp"]), ("success", 1, 86))
        state = self.fixture("Assail", OW, 20, [[100, 91]])
        final, log = self.both(state)
        check, hits = self.observed(log)
        self.assertEqual((check["result"], hits, final["units"][1]["native"]["hp"]), ("failure", [], 100))
        too_far = self.fixture("Assail", OW, 5, [], gap=198)
        blocked = self.fixture("Assail", OW, 5, [])
        blocked["zones"] = [dict(min=[10, -2, 0], max=[11, 2, 2], tags=["barrier"])]
        for state in (too_far, blocked):
            for resolve in (fight.r.step, fight.kernel_bridge.default_step):
                before = copy.deepcopy(state)
                with self.assertRaisesRegex(ValueError, "range or blocked path"):
                    resolve(state, CAST)
                self.assertEqual(state, before)
        with self.assertRaisesRegex(ValueError, "prerequisite"):
            translated.compile_focus("Bolt of Change", book=BC, psy_rating=4)

    def test_navis_full_action_cannot_be_combined_with_a_move(self):
        state = self.fixture("Breathstealing Barrage", NAVIS, 5, [])
        plan = dict(CAST, move=[5, 0, 0])
        for resolve in (fight.r.step, fight.kernel_bridge.default_step):
            before = copy.deepcopy(state)
            with self.assertRaisesRegex(ValueError, "full.round"):
                resolve(state, plan)
            self.assertEqual(state, before)

    def test_retained_focus_replay_and_unsplit_protection_receipt(self):
        state = self.fixture("Assail", OW, 5, [[100, 61], [10, 2], [10, 4]])
        del state["sheets"][1]["card"]["armour"]
        after, log = self.both(state)
        _, [hit] = self.observed(log)
        self.assertTrue(hit["armour_unresolved"])
        self.assertEqual(after["units"][1]["native"]["hp"], 96)
        trace, final, initial = fight.combat_log.record(state, lambda *_: [CAST], limit=1, retained=True)
        self.assertEqual(final["units"][1]["native"]["hp"], 96)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_rolled_location_changes_armour_points_but_not_other_dr(self):
        armour = dict(head=1, arms=3, body=5, legs=7)
        tape = [[100, 61], [10, 2], [10, 4], [100, 5]]
        final, log = self.both(self.fixture("Assail", OW, 5, tape, armour=armour))
        _, [hit] = self.observed(log)
        self.assertEqual((hit["location"], hit["location_d100"], hit["points"], hit["dr"]), ("head", 5, 0, 3))
        self.assertEqual(final["units"][1]["native"]["hp"], 91)

    def test_assail_and_force_bolts_use_their_source_knockback_threshold(self):
        for name, book, rating, face, degrees in (
            ("Assail", OW, 5, 60, 3), ("Force Bolt", BC, 2, 40, 4), ("Force Bolt", RT, 2, 30, 3),
        ):
            with self.subTest(name=name, book=book):
                tape = [[100, face], [10, 2], [10, 4], [5, 3]]
                state = self.fixture(name, book, rating, tape)
                final, log = self.both(state)
                check, [_] = self.observed(log)
                self.assertEqual(check["degrees"], degrees)
                move = next(e for e in log["events"] if "telekinetic_knockback" in e)
                self.assertEqual((move["telekinetic_knockback"], move["origin"], move["destination"]),
                                 (3, [30, 0, 0], [39.84, 0, 0]))
                self.assertTrue(final["units"][1]["prone"])
                self.assertEqual(final["actors"][1]["position"], [39.84, 0, 0])
                self.assertEqual(log["dice"], tape)

    def test_declared_large_target_exception_and_blocked_route_are_separate(self):
        tape = [[100, 60], [10, 2], [10, 4]]
        immune = self.fixture("Assail", OW, 5, tape)
        immune["sheets"][1]["card"]["effect_immunities"] = ["telekinetic knockback"]
        blocked = self.fixture("Assail", OW, 5, tape + [[5, 3]])
        blocked["zones"] = [dict(min=[34, -2, 0], max=[35, 2, 2], tags=["barrier"])]
        for state, detail in ((immune, "immune"), (blocked, "blocked forced route")):
            with self.subTest(detail=detail):
                final, log = self.both(state)
                move = next(e for e in log["events"] if "telekinetic_knockback" in e)
                self.assertEqual(move.get("reason", move["telekinetic_knockback"]), detail)
                self.assertEqual(final["units"][1]["native"]["hp"], 94)
                self.assertFalse(final["units"][1].get("prone", False))
                self.assertEqual(final["actors"][1]["position"], [30, 0, 0])
